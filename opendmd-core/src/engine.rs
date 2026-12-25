//! The playlist engine: picks entries, opens them, advances frames, decides
//! when a GIF has had its turn.
//!
//! The engine never sleeps and never reads the clock. The caller (simulator or
//! firmware main loop) passes `now` into [`Engine::tick`] and owns the timing,
//! so the same code drives a 60 Hz desktop loop and a HUB75 refresh loop.
//!
//! `now` is a [`Duration`] since an epoch the *caller* chooses, not an
//! [`std::time::Instant`]: `Instant` has no clock on `wasm32-unknown-unknown`
//! and panics if constructed. The desktop simulator and the firmware pass
//! `boot.elapsed()`, the web app passes `performance.now()`. Only the
//! differences matter, so any fixed epoch works.
//!
//! **Transitions.** When a new file starts and something is already on
//! display, the engine's [`Compositor`] blends from that picture to the new
//! file's frames ([`Engine::set_transition`]; Dissolve over 400 ms by
//! default). The decoder keeps decoding into the caller's canvas exactly as
//! before — it is the file's state and is never drawn on — and while a
//! transition runs the picture to show is the compositor's output:
//! [`Engine::display`] / [`Engine::display_mut`] hand out whichever is
//! current, and [`TickOutcome::Frame::transitioning`] says which. Loops of
//! the same file never transition.
//!
//! **Virtual files and holding.** A path starting with `@` is drawn, not
//! read ([`crate::synth`]: the power-on effect, title cards); the engine
//! opens it itself, before asking its [`Source`]. And a caller that sequences
//! files one after another (the firmware's "Follow RePlayOS": power-on, logo,
//! title card) sets [`Engine::set_hold`]: a file whose dwell is over then
//! stays on its last frame ([`Engine::is_waiting`]) instead of the scheduler
//! moving on, until the caller plays the next one or releases the hold.
//!
//! **The next file, ahead of time.** A caller with time to spare between
//! frames (the firmware) can have the next file chosen and opened while the
//! current one plays, in steps it times itself: [`Engine::ahead_due`] says
//! which step is due, [`Engine::ahead_step`] does it — the pick (scheduler
//! and catalog), the open of its prepared copy ([`Source::open_ahead`]), and
//! the copy's header, palette and gifslim tables. When the file's turn comes
//! only its first frame is left. Only a prepared copy (gifslim at cap ≤ 9,
//! 128x32) is held ahead — its tables are 1.5 KB, never a second full LZW
//! state —; anything else keeps just the pick and opens when it plays.
//! Whatever changes what should come next lets it go
//! ([`Engine::drop_ahead`], [`Engine::release_ahead_file`]).
//!
//! **When.** The steps are due a little before the file on screen is
//! expected to end its turn ([`Engine::turn_end`]: once its first loop has
//! ended, the loop's length says which loop's end that is). A file whose
//! first loop ends its turn (a short `min`: most files play once) gives no
//! warning; a caller that takes the steps sets a linger
//! ([`Engine::set_ahead_linger`]) and the turn waits on its last frame for
//! them, a few ms. Until the steps are due the engine needs nothing of the
//! card ([`Engine::quiet_for`]): the firmware's FAT index build works then,
//! and asks for a window ([`Engine::set_quiet_wanted`]) when the turns have
//! given it none for a while.

use crate::canvas::Canvas;
use crate::compositor::{Compositor, Step, Transition, STEP};
use crate::filter::Filter;
use crate::manifest::{self, Entry};
use crate::overrides::{Dwell, Override, Overrides};
use crate::player::FrameSource;
use crate::resume;
use crate::scheduler::{Mode, Scheduler};
use crate::synth;
use std::io::{self, BufReader, Read, Seek, SeekFrom};
use std::time::Duration;

/// A playlist the engine can look entries up in by index.
///
/// The engine only ever asks for an entry when it is about to open the next
/// GIF, so an implementation is free to hold nothing but an index and go back
/// to the card for the rest — which is exactly what [`FileCatalog`] and
/// [`IndexedCatalog`](crate::index::IndexedCatalog) do.
pub trait Catalog {
    fn len(&self) -> usize;

    fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// The `i`-th entry, `i` in `0..len()`.
    fn entry(&mut self, i: usize) -> io::Result<Entry>;
}

/// A [`Catalog`] backed by a seekable `filelist.*`: a `u32` byte offset per
/// matching line, and the file handle to read them back through.
///
/// The index is 4 bytes per entry (~40 KB for the whole card) against the
/// ~590 bytes per entry a `Vec<Entry>` costs, and the only other live
/// allocation is one [`Entry`] at a time inside [`Engine::tick`]. On the ESP32
/// even that 40 KB (and the 64 KB block the `Vec` passes through while it
/// doubles) is too much, so the firmware keeps the same offsets in a file on
/// the card instead — [`IndexedCatalog`](crate::index::IndexedCatalog) — and
/// uses this only as a fallback when the card cannot be written.
///
/// `R` is `std::fs::File` in the simulator (and the firmware's fallback) and
/// `std::io::Cursor<Vec<u8>>` in tests.
pub struct FileCatalog<R: Read + Seek> {
    reader: BufReader<R>,
    offsets: Vec<u32>,
}

impl<R: Read + Seek> FileCatalog<R> {
    /// One streaming pass over the manifest, keeping the offsets of the lines
    /// that pass `filter` and the reader they came from.
    pub fn build(reader: R, filter: &Filter) -> io::Result<Self> {
        Self::build_with(reader, filter, |_, _| {})
    }

    /// [`build`](Self::build), reporting every entry it sees and whether the
    /// filter kept it, so a caller can compute a summary in the *same* pass
    /// rather than reading the card twice.
    pub fn build_with(
        reader: R,
        filter: &Filter,
        mut visit: impl FnMut(&Entry, bool),
    ) -> io::Result<Self> {
        // Small buffer on purpose: this runs on a part with ~120 KB of heap
        // once the HUB75 DMA buffers are allocated.
        let mut reader = BufReader::with_capacity(1024, reader);
        let mut offsets = Vec::new();
        manifest::scan(&mut reader, |offset, entry| {
            let matched = filter.matches(entry);
            if matched {
                offsets.push(offset);
            }
            visit(entry, matched);
        })?;
        offsets.shrink_to_fit();
        Ok(FileCatalog { reader, offsets })
    }

    /// Byte offsets of the matching lines, in manifest order. `4 *
    /// offsets().len()` is the playlist's entire memory cost.
    pub fn offsets(&self) -> &[u32] {
        &self.offsets
    }
}

impl<R: Read + Seek> Catalog for FileCatalog<R> {
    fn len(&self) -> usize {
        self.offsets.len()
    }

    fn entry(&mut self, i: usize) -> io::Result<Entry> {
        let offset = *self.offsets.get(i).ok_or_else(|| {
            io::Error::new(
                io::ErrorKind::InvalidInput,
                format!("catalog index {i} out of range"),
            )
        })?;
        manifest::entry_at(&mut self.reader, offset)
    }
}

/// A readable, seekable byte stream: what a [`Source`] hands out. `Seek` is
/// there so a finished file can be looped by rewinding it rather than opening
/// it again — on the ESP32 an open is a linear FAT directory scan, ~330 ms in
/// a 3,781-entry directory, while a seek to 0 costs nothing.
pub trait ReadSeek: Read + Seek {}

impl<T: Read + Seek + ?Sized> ReadSeek for T {}

/// Where GIF bytes come from. The firmware implements this over
/// `/sdcard`, the simulator over a directory. What `open` returns is sniffed
/// by [`FrameSource`], not judged by its extension. Manifest paths are
/// card-absolute (`/gifs/Consoles/X.gif`); joining them onto a root is the
/// source's job.
pub trait Source {
    fn open(&self, path: &str) -> io::Result<Box<dyn ReadSeek>>;

    /// Open `path`'s prepared copy now, for a play that comes later
    /// ([`Engine::ahead_step`]): `Ok(None)` if it has none (an original is
    /// opened when it plays, never ahead). An error is a failed open, the
    /// same as [`open`](Self::open)'s would be. The default opens nothing
    /// ahead.
    fn open_ahead(&self, path: &str) -> io::Result<Option<Box<dyn ReadSeek>>> {
        let _ = path;
        Ok(None)
    }

    /// A file [`open_ahead`](Self::open_ahead) opened is about to play: the
    /// moment [`open`](Self::open) would have been called.
    fn adopt(&self, path: &str) {
        let _ = path;
    }
}

/// What the engine plays: a decoder over whatever the source opened.
type Stream = FrameSource<Box<dyn ReadSeek>>;

/// What a path opened as ([`Engine::open_reader`]), before its decoder is
/// built ([`stream`](Self::stream)): a decoder on screen goes in between.
enum Opened<'a> {
    /// The source's file.
    File(Box<dyn ReadSeek>),
    /// A virtual file: its path is all there is of it.
    Virtual(&'a str),
    /// A card Formula's compiled file, read and closed, and its options.
    #[cfg(feature = "psi")]
    Formula(Vec<u8>, &'a str),
}

impl Opened<'_> {
    fn stream(self) -> io::Result<Stream> {
        Ok(Stream::drawn(match self {
            Opened::File(reader) => return Stream::open(reader),
            Opened::Virtual(path) => synth::SynthSource::open(path)?,
            #[cfg(feature = "psi")]
            Opened::Formula(psb, opts) => synth::SynthSource::from_psb(psb, opts)?,
        }))
    }
}

/// Whether an open failed only for want of memory for a Formula: its file's
/// bytes, its program, its working memory or its canvas.
fn short_of_memory(e: &io::Error) -> bool {
    #[cfg(feature = "psi")]
    return crate::fx_psi::is_no_memory(e) || crate::fx_psi::says(e, crate::fx_psi::NO_CANVAS);
    #[cfg(not(feature = "psi"))]
    {
        let _ = e;
        false
    }
}

/// `path` copied, or the error of a Formula with no memory: an inline
/// Formula's path is up to 6 KB.
fn copied(path: &str) -> io::Result<String> {
    let mut s = String::new();
    s.try_reserve_exact(path.len()).map_err(|_| {
        #[cfg(feature = "psi")]
        return crate::fx_psi::open_failed(io::ErrorKind::OutOfMemory.into());
        #[cfg(not(feature = "psi"))]
        io::Error::from(io::ErrorKind::OutOfMemory)
    })?;
    s.push_str(path);
    Ok(s)
}

/// A GIF gifslim could not play went to the `gif` crate: say so once (a
/// loop reopens it with the crate directly, see `restart_current`).
fn note_fallback(playing: &mut Playing) {
    if let Some(why) = playing.gif.take_fallback() {
        log::info!("{}: {why}; playing it with the gif crate", playing.path);
    }
}

/// One frame of `playing`, with gifslim's fallback to the `gif` crate
/// handled here rather than inside `FrameSource`: a transition that is
/// running has 24 KB of buffers out, and the crate's decoder wants
/// [`GIF_CRATE_BYTES`](crate::player::GIF_CRATE_BYTES) on top of what the
/// transition's gate already allowed for a gifslim file (nothing). So the
/// transition is finished first (the old picture stays up until the
/// crate's frame lands: a cut, for the few files this concerns) and the
/// fallback then asks the same gate for the crate's bytes. Found on a
/// test panel: `NES_Excitebike_02` (Previous disposal at frame 0) falling back
/// under a Dissolve took the heap to 1,124 B.
fn decode_frame(
    playing: &mut Playing,
    compositor: &mut Compositor,
    ahead: &mut Ahead,
    canvas: &mut Canvas,
) -> io::Result<Option<Duration>> {
    match playing.gif.try_frame(canvas) {
        Err(e) if crate::player::wants_fallback(&e) => {
            if compositor.is_active() {
                log::info!("{}: transition cut for the gif crate's heap", playing.path);
                compositor.finish(canvas);
            }
            // And the next file's copy, if one is held: the crate's 54 KB
            // come first.
            ahead.release_file();
            playing.gif.fall_back(canvas, e, compositor.gate())
        }
        r => r,
    }
}

/// What the decoder will still allocate before its first frame is on the
/// canvas (a transition's gate has to leave room for it): the `gif` crate's
/// LZW state. gifslim allocates everything when it opens, and a virtual
/// file nothing.
fn first_frame_heap(gif: &Stream) -> usize {
    if gif.kind() == "gif" && gif.frames_decoded() == 0 {
        crate::compositor::GIF_FIRST_FRAME_BYTES
    } else {
        0
    }
}

/// How long one file holds the display: a playlist's shortest (`min`) and
/// longest (`max`) times and its loops.
///
/// A file ends its turn at the end of the first loop that has looped
/// `min_loops` times *and* left `min` behind, or unconditionally at `max`
/// (mid-loop). Short loops therefore repeat rather than flickering past,
/// and a 10-minute GIF still yields. A `loop forever` Formula has no loop
/// to finish: it stays for `max` (`Playing::dwell`).
#[derive(Clone, Copy, Debug)]
pub struct DwellPolicy {
    pub min: Duration,
    pub max: Duration,
    pub min_loops: u32,
}

/// How long [`DwellPolicy::with_override`] lets a `loops` override run
/// before the hard cap still cuts it off, if the configured `max` is shorter.
pub const LOOPS_MAX: Duration = Duration::from_secs(600);

impl DwellPolicy {
    /// This policy as one entry's override bends it:
    ///
    /// - `dwell=<s>`: the entry holds the panel for `s` seconds — `min` is
    ///   `s`, and `max` is raised to `s` if it was shorter.
    /// - `dwell=<k>x`: `min` and `max` are both scaled by `k`.
    /// - `loops=<n>`: exactly `n` loops — `min_loops` is `n` and, unless a
    ///   `dwell` is also set, `min` is 0 so it moves on after the `n`th; `max`
    ///   is raised to [`LOOPS_MAX`] so a slow loop is not cut short.
    ///
    /// Weights are the scheduler's business and change nothing
    /// here.
    pub fn with_override(self, ov: &Override) -> DwellPolicy {
        let mut d = self;
        let scale = |t: Duration, k: f32| {
            Duration::try_from_secs_f64(t.as_secs_f64() * f64::from(k)).unwrap_or(Duration::MAX)
        };
        match ov.dwell {
            Some(Dwell::Secs(s)) => {
                let s = Duration::from_secs(u64::from(s));
                d.min = s;
                d.max = d.max.max(s);
            }
            Some(Dwell::Times(k)) => {
                d.min = scale(d.min, k);
                d.max = scale(d.max, k);
            }
            None => {}
        }
        if let Some(n) = ov.loops {
            d.min_loops = u32::from(n);
            if ov.dwell.is_none() {
                d.min = Duration::ZERO;
            }
            d.max = d.max.max(LOOPS_MAX);
        }
        d
    }
}

/// How long a file picked by hand stays on the panel (the web app's Play,
/// `/api/play` and `/api/play/formula`, Remote control's play and its sent
/// GIFs, the Formula editor's Show on panel): a GIF or a Formula, until
/// something else plays (another play, Next or Previous, a playlist
/// change), looping and animating all the while. Played as a one-off
/// override ([`Engine::play_now_with`]): `dwell` of `u32::MAX` s (~136
/// years), so the cap never comes.
pub fn hand_picked() -> Override {
    Override {
        dwell: Some(Dwell::Secs(u32::MAX)),
        ..Override::default()
    }
}

impl Default for DwellPolicy {
    fn default() -> Self {
        DwellPolicy {
            min: Duration::from_secs(1),
            max: Duration::from_secs(30),
            min_loops: 1,
        }
    }
}

/// A string shared by count: what [`NowPlaying`] carries, so the outcome of
/// every frame clones no string on the heap (the display loop takes no heap
/// lock a frame: CPU0 allocating would hold it). Reads as a `str`, compares
/// with `str`, `&str` and `String`. An `Arc<String>`, not an `Arc<str>`: a
/// `String` becomes one without its characters copied (an inline Formula's
/// path is up to 6 KB, and an `Arc<str>` can't be asked for fallibly).
#[derive(Clone, PartialEq, Eq, Hash, Default)]
pub struct SharedStr(std::sync::Arc<String>);

impl SharedStr {
    pub fn as_str(&self) -> &str {
        &self.0
    }
}

impl std::ops::Deref for SharedStr {
    type Target = str;
    fn deref(&self) -> &str {
        &self.0
    }
}

impl AsRef<str> for SharedStr {
    fn as_ref(&self) -> &str {
        &self.0
    }
}

impl std::borrow::Borrow<str> for SharedStr {
    fn borrow(&self) -> &str {
        &self.0
    }
}

impl From<String> for SharedStr {
    fn from(s: String) -> Self {
        SharedStr(std::sync::Arc::new(s))
    }
}

impl From<&str> for SharedStr {
    fn from(s: &str) -> Self {
        SharedStr(std::sync::Arc::new(s.to_string()))
    }
}

impl From<SharedStr> for String {
    fn from(s: SharedStr) -> String {
        std::sync::Arc::unwrap_or_clone(s.0)
    }
}

impl PartialEq<str> for SharedStr {
    fn eq(&self, o: &str) -> bool {
        self.as_str() == o
    }
}

impl PartialEq<&str> for SharedStr {
    fn eq(&self, o: &&str) -> bool {
        self.as_str() == *o
    }
}

impl PartialEq<String> for SharedStr {
    fn eq(&self, o: &String) -> bool {
        *self.0 == *o
    }
}

impl std::fmt::Debug for SharedStr {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        std::fmt::Debug::fmt(&*self.0, f)
    }
}

impl std::fmt::Display for SharedStr {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        std::fmt::Display::fmt(&*self.0, f)
    }
}

/// What is on screen right now.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct NowPlaying {
    /// Index into the engine's catalog, or [`OFF_PLAYLIST`] for a file
    /// started with [`Engine::play_now`].
    pub index: usize,
    /// (Shared with the engine: a frame's outcome carries these, and a
    /// clone is a count, not an allocation on the display path.)
    pub path: SharedStr,
    pub title: SharedStr,
    /// 1-based count of GIFs started since the engine was created.
    pub ordinal: u64,
    /// Where the frame on screen starts in the file's own timeline: the sum
    /// of the delays of every frame decoded before it since the file
    /// started, loops included (a 3-frame, 300 ms loop on its 5th frame is at
    /// 400 ms). This is *content* time, not `now - started_at`: the caller
    /// shows each frame for at least its delay and usually a little more
    /// (sleep granularity, decode and blit), so wall time since the start
    /// runs ahead of what is on screen. Two players showing the same file are
    /// in step when their positions agree, which is what the web app's
    /// preview syncs on ([`Engine::seek_elapsed`]).
    pub elapsed: Duration,
    /// Frames decoded in this file since it started, loops included; the one
    /// on screen is number `frame` (1-based).
    pub frame: u64,
    /// The frame on screen in its loop, from 0 (a GIF's own Formula's
    /// `gif.frame`).
    pub loop_frame: u32,
    /// Where its loop began in the file's timeline (as
    /// [`elapsed`](Self::elapsed)): `elapsed - loop_at` is the position in
    /// the loop (`gif.t`).
    pub loop_at: Duration,
    /// The loops played since the file came on (`gif.loop`; a turn that
    /// carries on counts on).
    pub laps: u32,
    /// The frame on screen's delay.
    pub delay: Duration,
}

/// [`NowPlaying::index`] of a file started by [`Engine::play_now`]: it did not
/// come from the catalog.
pub const OFF_PLAYLIST: usize = usize::MAX;

/// Result of one [`Engine::tick`].
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum TickOutcome {
    /// Nothing to do: paused, or the current frame's delay hasn't elapsed.
    /// The canvas was not touched.
    Idle,
    /// The picture changed: show [`Engine::display`] (the caller's canvas,
    /// or the compositor's output while a transition runs).
    Frame {
        playing: NowPlaying,
        /// True on the first frame of a newly started GIF.
        started: bool,
        /// When the caller should tick again: the file's next frame, or
        /// sooner while a transition runs — its next step,
        /// [`STEP`](crate::compositor::STEP) after the last, unless the
        /// file's next frame comes within half a step of it (that frame
        /// recomposites anyway).
        next_frame_at: Duration,
        /// A transition is running and [`Engine::display`] is its output,
        /// not the caller's canvas. False on the frame that ends it.
        transitioning: bool,
    },
    /// Nothing is playable — empty playlist, or every candidate failed to open.
    Exhausted,
}

/// How far [`Engine::seek_elapsed`] got.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct SeekTo {
    /// Frames decoded by this call (0: already there, nothing drawn).
    pub frames: u32,
    /// The on-screen frame's position afterwards ([`NowPlaying::elapsed`]).
    pub elapsed: Duration,
    /// Its delay: the frame covers `elapsed..elapsed + delay`.
    pub delay: Duration,
    /// False if the bound stopped it short of the target; call again (the
    /// next animation frame) to carry on.
    pub reached: bool,
}

/// [`Engine::seek_elapsed`] decodes at most this many frames per call...
pub const SEEK_MAX_FRAMES: u32 = 2_000;
/// ...or this much content, whichever comes first, so a seek into a long
/// file costs one bounded stall rather than an unbounded one.
pub const SEEK_MAX_CONTENT: Duration = Duration::from_secs(60);

/// A frame due within this of the tick is decoded at it, and timed from
/// when it was due. The firmware's sleep comes in whole 1 ms scheduler ticks
/// counted from wherever in the current one it began, so the wake for a
/// frame lands a few µs before it about once in 40 frames (the probe's
/// `early wakes`: 383 in 15,775 frames on a test board, 1-62 µs early). Judged
/// not due, that wake cost the frame the loop's 5 ms idle sleep, uncounted,
/// or, with a transition running, ran the step the frame was meant to carry
/// on its own and put the frame behind its work: counted as late, 0-1 ms
/// (a test panel's "transition" and "blit" misses; 54 of 55 misses on a test board
/// with skips every 2.5 s, none after).
pub const WAKE_SLACK: Duration = Duration::from_millis(1);

/// Effect frames whose tick came half a frame or more late, so the effect's
/// schedule was re-timed from the tick (since boot; not its first frame).
/// The firmware reports it as `/api/status` `scan` `retimed`.
pub static FX_RETIMED: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);

/// The next file is chosen and opened ahead ([`Engine::ahead_due`]) from
/// this long before the file on screen is expected to end its turn
/// ([`Engine::turn_end`]: its loop's length times the loops its dwell
/// still wants, or the dwell's `max`): long enough for the few steps to
/// find room between frames, short enough that a copy is not held for long.
/// Where the end cannot be told in time (a file's first loop, which ends
/// its turn under a short `min`), the caller's linger
/// ([`Engine::set_ahead_linger`]) takes the steps at the switch instead.
pub const AHEAD_LEAD: Duration = Duration::from_secs(1);
/// A file whose loop is shorter than [`AHEAD_LEAD`] has its next file
/// opened one loop before its turn ends, but never less than this before:
/// what is left of a short turn stays quiet for the FAT index's build.
pub const AHEAD_LEAD_MIN: Duration = Duration::from_millis(250);

/// The widest LZW cap a file held ahead may have: a prepared copy's
/// ([`PREPARED`](crate::gifslim::PREPARED)), whose tables are 1.5 KB. An
/// original at cap 12 (12 KB of tables) is never held beside the decoder
/// playing.
pub const AHEAD_MAX_CAP: u8 = crate::gifslim::PREPARED.cap;

/// The step [`Engine::ahead_step`] would take next.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AheadStage {
    /// Choose the next entry: the scheduler's draw and the catalog lookup.
    Pick,
    /// Open its prepared copy ([`Source::open_ahead`]).
    Open,
    /// Read the copy's header and palette; gifslim's tables are allocated
    /// (only once [`gifslim::probe`](crate::gifslim::probe) says the file
    /// can be held: else `Cold`, nothing allocated).
    Parse,
}

/// What one [`Engine::ahead_step`] did.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AheadOutcome {
    /// The next entry is chosen.
    Picked,
    /// Its prepared copy is open.
    Opened,
    /// The copy is ready: only its first frame is left.
    Ready,
    /// Not held ahead (no copy, a live item, a copy too big to hold): the
    /// pick is kept and the file opens when it plays.
    Cold,
    /// The lookup or the open failed: that entry is skipped, as a failed
    /// open at the switch would be, and nothing more is tried ahead this
    /// turn.
    Failed,
}

/// Counts since the engine was built ([`Engine::ahead_stats`]).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct AheadStats {
    /// Prepared copies made ready ahead.
    pub ready: u32,
    /// Of those, played when their turn came.
    pub used: u32,
    /// Let go unused: an open copy or a ready one dropped because something
    /// changed what comes next, or the heap or the card wanted it.
    pub dropped: u32,
    /// Picks made ahead that were played (ready or not).
    pub picks_used: u32,
}

/// What [`Ahead`] holds of the next file. `Ready` holds the decoder inline
/// (~560 B in the engine, which lives on the firmware's main stack) rather
/// than boxed: a box would be one more heap block per file, as in
/// `player::Dec`.
#[allow(clippy::large_enum_variant)]
enum AheadFile {
    /// Chosen; nothing opened.
    Picked,
    /// Its prepared copy's handle, no decoder yet.
    Opened(Box<dyn ReadSeek>),
    /// The copy's decoder, header read and tables allocated.
    Ready(Stream),
    /// Opened when it plays, not ahead.
    Cold,
}

/// The next file, chosen while the current one plays.
struct Next {
    index: usize,
    path: String,
    title: String,
    file: AheadFile,
}

/// The engine's next file, if one has been chosen, and the counts.
#[derive(Default)]
struct Ahead {
    next: Option<Next>,
    stats: AheadStats,
    /// Nothing more ahead until the next file starts: a step failed, or the
    /// file held was let go (the heap or the card wanted it).
    blocked: bool,
    /// The next file's decoder may be an original's (cap 12, no hint):
    /// [`Engine::set_ahead_wide`].
    wide: bool,
}

impl Ahead {
    /// Let go of the opened copy (its handle and decoder), keeping the pick:
    /// it opens when it plays. Nothing more is tried ahead this turn.
    fn release_file(&mut self) {
        self.blocked = true;
        self.let_go();
    }

    /// [`release_file`](Self::release_file) without the stop: the copy may
    /// be opened again this turn (after a pause).
    fn let_go(&mut self) {
        if let Some(n) = self.next.as_mut() {
            if matches!(n.file, AheadFile::Opened(_) | AheadFile::Ready(_)) {
                n.file = AheadFile::Picked;
                self.stats.dropped += 1;
            }
        }
    }

    /// Drop the pick and whatever was opened of it; the index it drew.
    fn take_pick(&mut self) -> Option<usize> {
        let n = self.next.take()?;
        if matches!(n.file, AheadFile::Opened(_) | AheadFile::Ready(_)) {
            self.stats.dropped += 1;
        }
        Some(n.index)
    }
}

/// Whether a decoder may be held ahead: gifslim at a prepared copy's cap,
/// drawing straight onto the canvas (no 12 KB screen of its own).
fn holdable(gif: &Stream, cap: u8) -> bool {
    gif.kind() == "slim"
        && gif.cap().is_some_and(|c| c <= cap)
        && gif.logical_size() == (crate::canvas::WIDTH, crate::canvas::HEIGHT)
}

/// [`holdable`] as far as the file's first bytes tell, before gifslim
/// allocates its tables at whatever cap they name (12 for a file with no
/// hint: a `/cache/` line played as it is, a copy some tool rewrote).
fn may_hold(p: &crate::gifslim::Probe, cap: u8) -> bool {
    // No hint: gifslim decodes at cap 12.
    p.hint.map_or(12, |h| h.cap) <= cap
        && (p.width, p.height) == (crate::canvas::WIDTH, crate::canvas::HEIGHT)
}

struct Playing {
    index: usize,
    /// This entry's override, if it bends the dwell (`dwell`/`loops`).
    timed: Option<Override>,
    path: SharedStr,
    title: SharedStr,
    ordinal: u64,
    gif: Stream,
    started_at: Duration,
    next_frame_at: Duration,
    loops: u32,
    first_frame: bool,
    /// Its dwell is over and the engine is holding ([`Engine::set_hold`]):
    /// nothing more is decoded, the last frame stays up.
    done: bool,
    /// Frames decoded in this file, across loops (the decoder's own count
    /// restarts with every loop).
    frames: u64,
    /// Content position of the last decoded frame, and its delay.
    frame_at: Duration,
    frame_delay: Duration,
    /// Where the loop on screen began (content time), and the loops
    /// played since the file came on ([`NowPlaying::loop_at`], `laps`).
    lap_at: Duration,
    laps: u32,
    /// The last whole loop's length (content time; zero until the first
    /// loop has ended), and when it ended (the engine's clock) and where
    /// (content time): what [`Engine::turn_end`] predicts from.
    loop_len: Duration,
    loop_at: Duration,
    loop_pos: Duration,
    /// The last two loops were the same length, and the file is not a
    /// virtual one (whose passes may vary): the next loop is taken to be
    /// as long ([`sure_end`](Self::sure_end)).
    loop_steady: bool,
    /// The least this turn lasts on top of its dwell's `min`, latched from
    /// [`Engine::set_quiet_wanted`] (zero: none).
    floor: Duration,
    /// Its turn is over and it stays on its last frame (until
    /// `next_frame_at`) while the next file is opened ahead
    /// ([`Engine::set_ahead_linger`]).
    linger: bool,
}

impl Playing {
    /// The dwell policy it plays under, of the configured `base`. A `loop
    /// forever` Formula has no loop to finish, so it stays for the longest
    /// time (`min` raised to `max`); an override's `dwell` bends that as
    /// any file's, and its `loops` (nothing to count) is left out.
    /// Anything else: `base` bent by its override.
    ///
    /// `dwell=<k>x` (Twice as long) is k times its usual turn in whole
    /// loops, once a loop's length is known: its usual loops (those that
    /// leave `min` behind, `min_loops` at least) times k, rounded up, with
    /// `max` scaled by k as the cap. (Before the first loop ends, `min` and
    /// `max` scaled by k.)
    fn dwell(&self, base: DwellPolicy) -> DwellPolicy {
        let endless = self.gif.endless();
        let base = if endless { DwellPolicy { min: base.max, ..base } } else { base };
        let Some(mut ov) = self.timed else {
            return base;
        };
        if endless {
            ov.loops = None;
        }
        let mut d = base.with_override(&ov);
        if let (Some(Dwell::Times(k)), None) = (ov.dwell, ov.loops) {
            if !self.loop_len.is_zero() {
                let usual = base.min.as_nanos().div_ceil(self.loop_len.as_nanos()).max(u128::from(base.min_loops)).max(1);
                let n = (usual as f64 * f64::from(k)).ceil();
                d.min_loops = if n >= f64::from(u32::MAX) { u32::MAX } else { (n as u32).max(1) };
                d.min = Duration::ZERO;
            }
        }
        d
    }

    /// A frame of `delay` was just decoded: move the file's position past
    /// the previous one.
    fn advance(&mut self, delay: Duration) {
        if self.frames > 0 {
            self.frame_at += self.frame_delay;
        }
        self.frame_delay = delay;
        self.frames += 1;
        // (The decoder's count starts again with each loop: its first
        // frame begins one.)
        if self.gif.frames_decoded() <= 1 {
            if self.frames > 1 {
                self.laps = self.laps.saturating_add(1);
            }
            self.lap_at = self.frame_at;
        }
    }

    fn now_playing(&self) -> NowPlaying {
        NowPlaying {
            index: self.index,
            path: self.path.clone(),
            title: self.title.clone(),
            ordinal: self.ordinal,
            elapsed: self.frame_at,
            frame: self.frames,
            loop_frame: self.gif.frames_decoded().saturating_sub(1).min(u64::from(u32::MAX)) as u32,
            loop_at: self.lap_at,
            laps: self.laps,
            delay: self.frame_delay,
        }
    }

    fn new(
        index: usize,
        path: String,
        title: String,
        ordinal: u64,
        gif: Stream,
        at: Duration,
    ) -> Self {
        // A Formula's file says its name once it is read.
        let title = gif.formula_name().map_or(title, str::to_string);
        Playing {
            index,
            timed: None,
            path: path.into(),
            title: title.into(),
            ordinal,
            gif,
            started_at: at,
            next_frame_at: at,
            loops: 0,
            first_frame: true,
            done: false,
            frames: 0,
            frame_at: Duration::ZERO,
            frame_delay: Duration::ZERO,
            lap_at: Duration::ZERO,
            laps: 0,
            loop_len: Duration::ZERO,
            loop_at: Duration::ZERO,
            loop_pos: Duration::ZERO,
            loop_steady: false,
            floor: Duration::ZERO,
            linger: false,
        }
    }

    /// The same start from its first frame again, `gif` its file opened
    /// anew at `at` ([`Engine::put_back`]).
    fn start_over(&mut self, gif: Stream, at: Duration) {
        self.gif = gif;
        // (Done, it draws nothing more: where it ended stands.)
        if !self.done {
            self.frames = 0;
            self.frame_at = Duration::ZERO;
            self.frame_delay = Duration::ZERO;
            self.lap_at = Duration::ZERO;
            self.laps = 0;
        }
        self.loop_len = Duration::ZERO;
        self.loop_steady = false;
        self.loop_pos = self.frame_at + self.frame_delay;
        self.loop_at = at;
        self.linger = false;
    }

    /// A new turn from `now` for the file on screen, which carries on
    /// ([`runs_on`]).
    fn renew(&mut self, now: Duration) {
        self.started_at = now;
        self.loops = 0;
        self.floor = Duration::ZERO;
        self.linger = false;
    }

    /// A loop just ended at `now`: note its length.
    fn looped(&mut self, now: Duration) {
        let pos = self.frame_at + self.frame_delay;
        let len = pos.saturating_sub(self.loop_pos);
        self.loop_steady = !self.loop_len.is_zero() && len == self.loop_len && self.gif.kind() != "synth";
        self.loop_len = len;
        self.loop_pos = pos;
        self.loop_at = now;
    }

    /// How long before its turn's end the next file is opened ahead:
    /// [`AHEAD_LEAD`], or one loop of a shorter one ([`AHEAD_LEAD_MIN`] at
    /// least).
    fn ahead_lead(&self) -> Duration {
        if self.loop_len.is_zero() {
            AHEAD_LEAD
        } else {
            self.loop_len.clamp(AHEAD_LEAD_MIN, AHEAD_LEAD)
        }
    }

    /// When this turn is expected to end under `dwell` (its `min` raised
    /// to the floor): at the end of the first loop that leaves `min` behind
    /// with `min_loops` done, as the last loop's content length predicts,
    /// or at `max`. In the first loop only `max` is sure. Wall time runs
    /// behind content (late frames), so a loop may take longer than
    /// predicted, and a turn whose `min` a loop's end crosses then ends a
    /// loop sooner than predicted: early by up to one loop. Nothing that
    /// must not overlap the switch is timed off this: the steps ahead
    /// linger at an end that comes first, and the quiet window is timed
    /// off [`sure_end`](Self::sure_end).
    fn turn_end(&self, dwell: DwellPolicy) -> Duration {
        let cap = self.started_at.saturating_add(dwell.max);
        if self.loop_len.is_zero() {
            return cap;
        }
        let min = dwell.min.max(self.floor);
        // As the loop's end judges it (a frame up to `WAKE_SLACK` early).
        let need = self.started_at.saturating_add(min).saturating_sub(self.loop_at + WAKE_SLACK);
        let by_time = need.as_nanos().div_ceil(self.loop_len.as_nanos());
        let by_count = u128::from(dwell.min_loops.saturating_sub(self.loops));
        let n = u32::try_from(by_time.max(by_count).max(1)).unwrap_or(u32::MAX);
        self.loop_len
            .checked_mul(n)
            .and_then(|d| self.loop_at.checked_add(d))
            .map_or(cap, |end| end.min(cap))
    }

    /// The soonest this turn can end under `dwell`: not before `min` (the
    /// floor's) is up, nor before its next loop's end, which comes no
    /// sooner than the frame on screen's (the next frame due, the tick that
    /// sees the end), nor, once the last two loops were the same length
    /// (a GIF; not a virtual file, whose passes vary), before a loop's
    /// length on from the last loop's end (`min_loops` of them: wall time
    /// reaches content time no sooner); each less `WAKE_SLACK`; at `max`
    /// at the latest. (A first loop, a loop of another length than the one
    /// before — a fallback's restart —, a live retune: the frame on screen
    /// only.)
    fn sure_end(&self, dwell: DwellPolicy) -> Duration {
        let cap = self.started_at.saturating_add(dwell.max);
        let by_time = self.started_at.saturating_add(dwell.min.max(self.floor));
        let by_loop = if !self.loop_steady {
            self.next_frame_at
        } else {
            let n = dwell.min_loops.saturating_sub(self.loops).max(1);
            self.loop_len
                .checked_mul(n)
                .and_then(|d| self.loop_at.checked_add(d))
                .unwrap_or(Duration::MAX)
        };
        by_time.max(by_loop).saturating_sub(WAKE_SLACK).min(cap)
    }
}

/// Whether a turn that is over runs on instead: the playlist's only entry
/// (not one played by hand), a `loop forever` Formula, nothing holding the
/// sequence. Opening it again would only start it over with a new seed.
fn runs_on(entries: usize, hold: bool, p: &Playing) -> bool {
    entries == 1 && !hold && p.index != OFF_PLAYLIST && p.gif.endless()
}

/// Whether a turn that is over waits on its last frame for the next file
/// to be opened ahead: a linger is set, nothing holds the sequence, no
/// transition runs (the steps wait for its end), and the next file is not
/// as ready as it will get, nor stopped.
fn may_linger(linger: Duration, hold: bool, ahead: &Ahead, compositor: &Compositor) -> bool {
    !linger.is_zero()
        && !hold
        && !ahead.blocked
        && !compositor.is_active()
        && !matches!(
            ahead.next.as_ref().map(|n| &n.file),
            Some(AheadFile::Ready(_) | AheadFile::Cold)
        )
}

/// Drives a scheduled [`Catalog`] over a [`Source`].
///
/// The engine holds no entries: it asks the catalog for one only when it is
/// about to open the next GIF, and keeps just that GIF's path and title in
/// [`Playing`]. Playlist memory is therefore the catalog's index, nothing more.
pub struct Engine {
    catalog: Box<dyn Catalog>,
    scheduler: Scheduler,
    dwell: DwellPolicy,
    /// Per-entry dwell overrides, `(index, override)` sorted by index. Only
    /// the entries with a `dwell` or `loops`; weights live in the scheduler.
    timed: Vec<(u32, Override)>,
    source: Box<dyn Source>,
    current: Option<Playing>,
    paused_since: Option<Duration>,
    started_count: u64,
    /// The start (`ordinal`) the web app last put on screen
    /// ([`note_sent`](Self::note_sent), or a retune in place): a live edit
    /// changes only that one.
    #[cfg(feature = "psi")]
    sent: Option<u64>,
    skip_requested: bool,
    compositor: Compositor,
    /// Something is on display: a new file transitions from it rather than
    /// cutting in. False until the first frame (nothing to transition from
    /// at boot), unless [`Engine::carry_over`] says the caller's canvas
    /// already shows a picture.
    shown: bool,
    /// A file whose dwell is over waits on its last frame instead of the
    /// scheduler moving on ([`Engine::set_hold`]).
    hold: bool,
    /// The next file, chosen (and perhaps opened) ahead.
    ahead: Ahead,
    /// The file that started last came ready ahead.
    started_ahead: bool,
    /// How long a turn that is over may wait on its last frame for the
    /// next file's steps ahead ([`Engine::set_ahead_linger`]; zero: never).
    ahead_linger: Duration,
}

/// A µs clock the engine times its ticks by (the firmware's esp_timer;
/// none on the host): [`tick_split`].
static TICK_CLOCK: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
static TICK_SPLIT: [std::sync::atomic::AtomicU32; 2] = [const { std::sync::atomic::AtomicU32::new(0) }; 2];

/// Told when a card Formula's compiled file (`path`: its `/formulas/*.psi`
/// line) is refused for a reason a fresh compile cures (not a compiled
/// Formula, another version's, damaged): the firmware has the card's
/// Formulas prepared again at the next start (`card_formulas`). Called on
/// the playing task, rarely: it must not block.
pub type RefusedHook = fn(&str);
static REFUSED_HOOK: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);

/// Install the [`RefusedHook`].
pub fn set_formula_refused(hook: Option<RefusedHook>) {
    REFUSED_HOOK.store(hook.map_or(0, |f| f as usize), std::sync::atomic::Ordering::Relaxed);
}

/// Whether an open's error says the compiled file itself is at fault.
#[cfg(feature = "psi")]
pub fn compiled_file_refused(e: &io::Error) -> bool {
    use crate::psi::psb;
    if e.kind() != io::ErrorKind::InvalidInput {
        return false;
    }
    let m = e.to_string();
    m == psb::NOT_PSB || m == psb::OTHER_ABI || m == psb::DAMAGED
}

fn formula_refused(path: &str, e: &io::Error) {
    #[cfg(feature = "psi")]
    if synth::formula_file(path).is_some() && compiled_file_refused(e) {
        if let a @ 1.. = REFUSED_HOOK.load(std::sync::atomic::Ordering::Relaxed) {
            // SAFETY: only `set_formula_refused` stores, from a `RefusedHook`.
            let f = unsafe { std::mem::transmute::<usize, RefusedHook>(a) };
            f(path);
        }
    }
    #[cfg(not(feature = "psi"))]
    let _ = (path, e);
}

/// Install the clock ([`tick_split`]).
pub fn set_tick_clock(clock: Option<fn() -> u32>) {
    TICK_CLOCK.store(clock.map_or(0, |f| f as usize), std::sync::atomic::Ordering::Relaxed);
}

fn tick_clock() -> Option<fn() -> u32> {
    match TICK_CLOCK.load(std::sync::atomic::Ordering::Relaxed) {
        0 => None,
        // SAFETY: only `set_tick_clock` stores, from a `fn() -> u32`.
        f => Some(unsafe { std::mem::transmute::<usize, fn() -> u32>(f) }),
    }
}

/// The last tick's (advance µs: the file's frame, opening the next file at
/// a switch; step µs: the transition's compositing), with a clock installed.
pub fn tick_split() -> (u32, u32) {
    (
        TICK_SPLIT[0].load(std::sync::atomic::Ordering::Relaxed),
        TICK_SPLIT[1].load(std::sync::atomic::Ordering::Relaxed),
    )
}

impl Engine {
    /// `scheduler` should be built over `catalog.len()` — filtering happened
    /// when the catalog was built, and is never re-applied per tick.
    pub fn new(
        catalog: Box<dyn Catalog>,
        scheduler: Scheduler,
        dwell: DwellPolicy,
        source: Box<dyn Source>,
    ) -> Self {
        Engine {
            catalog,
            scheduler,
            dwell,
            timed: Vec::new(),
            source,
            current: None,
            paused_since: None,
            started_count: 0,
            #[cfg(feature = "psi")]
            sent: None,
            skip_requested: false,
            compositor: Compositor::default(),
            shown: false,
            hold: false,
            ahead: Ahead::default(),
            started_ahead: false,
            ahead_linger: Duration::ZERO,
        }
    }

    /// Hold (or stop holding) at the end of each file: with `hold` set, a
    /// file whose dwell is over stays on its last frame — nothing more is
    /// decoded, [`is_waiting`](Self::is_waiting) turns true — until the
    /// caller [`play_now`](Self::play_now)s another or clears the hold (the
    /// scheduler then moves on at the next tick). For a caller that plays a
    /// sequence of its own and must not let the playlist cut in between.
    pub fn set_hold(&mut self, hold: bool) {
        self.hold = hold;
    }

    /// The file on screen has finished its dwell and is being held.
    pub fn is_waiting(&self) -> bool {
        self.current.as_ref().is_some_and(|p| p.done)
    }

    /// Open `path` for playing: a virtual file ([`synth`]), else through
    /// the source.
    fn open_stream(&self, path: &str) -> io::Result<Stream> {
        self.open_reader(path).and_then(Opened::stream)
    }

    /// What `path` is: a virtual file, a Formula's `.psi` path played from
    /// the compiled `.psb` beside it (read through the source, then closed:
    /// [`crate::fx_psi::read_psb`]), else the source's file.
    fn open_reader<'a>(&self, path: &'a str) -> io::Result<Opened<'a>> {
        if synth::is_virtual(path) {
            return Ok(Opened::Virtual(path));
        }
        if let Some((file, opts)) = synth::formula_file(path) {
            #[cfg(feature = "psi")]
            {
                let f = self.source.open(&synth::compiled_path(file)).map_err(|e| {
                    if e.kind() == io::ErrorKind::NotFound {
                        io::Error::new(io::ErrorKind::NotFound, crate::fx_psi::NOT_PREPARED)
                    } else {
                        crate::fx_psi::open_failed(e)
                    }
                })?;
                return Ok(Opened::Formula(crate::fx_psi::read_psb(f)?, opts));
            }
            #[cfg(not(feature = "psi"))]
            {
                let _ = (file, opts);
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "Formulas are not in this build",
                ));
            }
        }
        self.source.open(path).map(Opened::File)
    }

    /// What was on screen again, let go (still [`current`](Self::current))
    /// for a play that then had no memory:
    /// opened anew, the start it was (its ordinal, its dwell so far, whether
    /// it was kept), from its first frame, its position from zero (a
    /// Formula has a new seed too: the caller reports both again). Not the Formula the editor sent
    /// when the play that failed was another one sent: its bytes went as
    /// those came ([`synth::set_sent`]). One that will not open leaves the
    /// screen to the playlist at the next tick.
    #[inline(never)]
    fn put_back(&mut self, failed: &str, at: Duration) {
        let Some(path) = self.current.as_ref().map(|p| p.path.clone()) else { return };
        if synth::is_sent(&path) && synth::is_sent(failed) {
            self.current = None;
            return;
        }
        match self.open_stream(&path) {
            Ok(gif) => {
                log::info!("no memory for the new one: what was playing starts over");
                if let Some(p) = &mut self.current {
                    p.start_over(gif, at);
                }
            }
            Err(e) => {
                log::warn!("no memory for the new one, and what was playing does not open again: {e}");
                self.current = None;
            }
        }
    }

    /// How new files come in (default [`Transition::DEFAULT`], Dissolve over
    /// 400 ms). Takes effect from the next file; a transition already running
    /// finishes as it began.
    pub fn set_transition(&mut self, transition: Transition) {
        self.compositor.set_transition(transition);
    }

    pub fn transition(&self) -> Transition {
        self.compositor.transition()
    }

    /// Asked before each transition takes its 24 KB (see
    /// [`Gate`](crate::compositor::Gate)); refused, the file cuts in.
    pub fn set_transition_gate(&mut self, gate: Option<crate::compositor::Gate>) {
        self.compositor.set_gate(gate);
    }

    /// The caller's canvas already shows a picture — the last frame of an
    /// engine this one replaces (a playlist change, the web preview's next
    /// file) — so the first file transitions from it instead of cutting in.
    pub fn carry_over(&mut self) {
        self.shown = true;
    }

    /// A transition is running: [`display`](Self::display) is its output.
    pub fn is_transitioning(&self) -> bool {
        self.compositor.is_active()
    }

    /// What to show after a tick: the compositor's output while a
    /// transition runs, else `canvas` (the decoder's, as passed to
    /// [`tick`](Self::tick)). The firmware blits `display_mut`, which also
    /// lets the blit clear the dirty map of whichever it is.
    pub fn display<'a>(&'a self, canvas: &'a Canvas) -> &'a Canvas {
        self.compositor.output().unwrap_or(canvas)
    }

    /// [`display`](Self::display), mutably.
    pub fn display_mut<'a>(&'a mut self, canvas: &'a mut Canvas) -> &'a mut Canvas {
        match self.compositor.output_mut() {
            Some(out) => out,
            None => canvas,
        }
    }

    /// End a running transition at once (the new file's frame goes on
    /// display, `canvas`'s dirty map set to what the panel needs to get
    /// there). For a caller about to drop this engine while `canvas` lives
    /// on — the next engine's [`carry_over`](Self::carry_over) then starts
    /// from a picture that is really on the panel.
    pub fn finish_transition(&mut self, canvas: &mut Canvas) {
        self.compositor.finish(canvas);
    }

    /// Step a running transition at `now` if a step is due or the file
    /// underneath drew since the last one; true if the picture to show
    /// changed (a step, or the end). [`tick`](Self::tick) does this itself;
    /// a caller that moves the file with [`seek_elapsed`](Self::seek_elapsed)
    /// instead calls it after each seek. Nothing while paused.
    pub fn step_transition(&mut self, now: Duration, canvas: &mut Canvas) -> bool {
        if self.is_paused() {
            return false;
        }
        self.compositor.step(now, canvas) != Step::Idle
    }

    /// How many entries survived the filter, i.e. the playlist length.
    pub fn catalog_len(&self) -> usize {
        self.catalog.len()
    }

    /// Change the dwell policy of a running engine.
    ///
    /// It takes effect on the GIF already playing — `min`/`max` are measured
    /// against its `started_at`, which is untouched — so a caller can apply a
    /// dwell change live instead of paying for a rebuild of the catalog just to
    /// swap two `Duration`s. The firmware's `PUT /api/config` is why this
    /// exists.
    pub fn set_dwell(&mut self, dwell: DwellPolicy) {
        self.dwell = dwell;
    }

    /// Apply a playlist's resolved overrides: `w` becomes the scheduler's
    /// sparse weights, `dwell` and `loops` are
    /// kept here and bend the [`DwellPolicy`] of that entry when it plays
    /// ([`DwellPolicy::with_override`]). Takes effect from the next entry
    /// opened. The indices are the catalog's, as the index build resolved
    /// them.
    pub fn set_overrides(&mut self, overrides: &Overrides) {
        // The weights may change what comes next.
        self.drop_ahead();
        self.timed.clear();
        for (index, ov) in overrides.iter() {
            if let Some(w) = ov.weight {
                self.scheduler.set_weight(*index as usize, w);
            }
            if ov.affects_dwell() {
                self.timed.push((*index, *ov));
            }
        }
        self.timed.shrink_to_fit();
    }

    /// The override that bends entry `index`'s dwell, if any.
    fn timed_for(&self, index: usize) -> Option<Override> {
        let index = u32::try_from(index).ok()?;
        self.timed
            .binary_search_by_key(&index, |(i, _)| *i)
            .ok()
            .map(|k| self.timed[k].1)
    }

    /// The decoder of the file on screen (`slim`, `gif`, `synth`: a Formula
    /// or a virtual file), `none` between files.
    pub fn playing_kind(&self) -> &'static str {
        self.current.as_ref().map_or("none", |p| p.gif.kind())
    }

    /// The dwell policy the file on screen plays under: the configured one,
    /// bent by its override (`Playing::dwell`).
    pub fn current_dwell(&self) -> DwellPolicy {
        self.current.as_ref().map_or(self.dwell, |p| p.dwell(self.dwell))
    }

    /// Reseed and rewind the scheduler, dropping whatever is on screen.
    ///
    /// The catalog is untouched, so recovering from [`TickOutcome::Exhausted`]
    /// costs no re-read of the card.
    pub fn reset(&mut self, seed: u64) {
        self.scheduler.reset(seed);
        self.current = None;
        self.skip_requested = false;
        // The new order starts afresh: nothing to give back.
        self.ahead.take_pick();
        self.ahead.blocked = false;
    }

    /// Continue an in-order playlist where `mark` says it left off
    /// ([`crate::resume`]): the scheduler's next draw is `step` on from the
    /// mark's entry, looked for within [`resume::WINDOW`] of its old index
    /// (at most `2 * WINDOW + 1` catalog reads, none after one that fails),
    /// else at the mark's old position, or the top when the catalog no
    /// longer reaches it. A pick made ahead is dropped. Nothing for a
    /// shuffle or an empty catalog.
    pub fn resume_at(&mut self, mark: &resume::Mark, step: resume::Step) -> Option<resume::Located> {
        if self.scheduler.mode() != Mode::Sequential {
            return None;
        }
        let at = resume::locate(&mut *self.catalog, mark, resume::WINDOW, step)?;
        // A pick made ahead came from the old cursor.
        self.ahead.take_pick();
        self.scheduler.start_at(at.next);
        Some(at)
    }

    /// Whether the order is the playlist's own (not a shuffle): only then
    /// is a start the playlist's place ([`crate::resume`]).
    pub fn in_order(&self) -> bool {
        self.scheduler.mode() == Mode::Sequential
    }

    /// Drop the file on screen now — its decoder, buffers and handle — and
    /// leave the scheduler where it is: the next [`tick`](Self::tick) opens
    /// the next entry (after a pause, once resumed). For a caller that wants
    /// the heap back while nothing is shown (the firmware's night mode, which
    /// lends it to the cache builder). A running transition is ended first,
    /// so `canvas` holds what the panel was last sent.
    pub fn drop_current(&mut self, canvas: &mut Canvas) {
        self.compositor.finish(canvas);
        self.current = None;
        self.skip_requested = false;
        // The next file's copy too; its pick is still what plays next.
        self.ahead.release_file();
    }

    pub fn now_playing(&self) -> Option<NowPlaying> {
        self.current.as_ref().map(Playing::now_playing)
    }

    /// [`now_playing`](Self::now_playing)'s ordinal alone (nothing copied).
    pub fn ordinal(&self) -> Option<u64> {
        self.current.as_ref().map(|p| p.ordinal)
    }

    /// The `seed` the Formula on screen was opened with (Q16.16, 0..1;
    /// `None`: no Formula on screen): `/api/status`' `now_playing.seed`.
    /// A live edit keeps it; a new start has its own.
    #[cfg(feature = "psi")]
    pub fn seed(&self) -> Option<i32> {
        self.current.as_ref().and_then(|p| p.gif.seed())
    }

    /// Play `path` next, now, ahead of the schedule.
    ///
    /// The file is opened straight away through the [`Source`] (so an open
    /// failure is reported to the caller and what is on screen keeps
    /// playing), then the current GIF is dropped *before* the new decoder is
    /// built — never two decoders at once — and the file takes the screen at
    /// the next [`tick`](Engine::tick) with a fresh dwell: it plays under the
    /// same [`DwellPolicy`] as any entry, after which the scheduler resumes
    /// where it was. The scheduler is not advanced and the file need not be in
    /// the catalog; it is reported with [`OFF_PLAYLIST`] as its index. A
    /// pending [`skip`](Engine::skip) is cancelled, and a paused engine stays
    /// paused (the file starts on resume). Its tags come from
    /// [`Entry::from_path`], exactly as if a manifest had named it.
    ///
    /// Errors: the open failed (the current GIF is untouched), or the file
    /// opened but is not a GIF (the current GIF is gone
    /// and the scheduler picks the next entry at the next tick). A Formula
    /// short of memory ([`fx_psi::is_no_memory`](crate::fx_psi::is_no_memory))
    /// is tried once more if there was something to let go
    /// ([`play_making_room`](Self::play_making_room)); what was on screen
    /// starts over if it fails for good.
    pub fn play_now(&mut self, path: &str, now: Duration) -> io::Result<()> {
        self.play_now_with(path, now, None)
    }

    /// [`play_now_with`](Self::play_now_with) as a file picked by hand
    /// plays: kept until something else plays ([`hand_picked`]).
    pub fn play_by_hand(&mut self, path: &str, now: Duration) -> io::Result<()> {
        self.play_now_with(path, now, Some(hand_picked()))
    }

    /// [`play_now`](Self::play_now), with `ov` bending this one play's
    /// dwell (`loops=1`: exactly one pass, however short — how the firmware
    /// plays the power-on effect and a title card). The title reported for
    /// a virtual file is what it shows.
    pub fn play_now_with(
        &mut self,
        path: &str,
        now: Duration,
        ov: Option<Override>,
    ) -> io::Result<()> {
        self.play_making_room(path, now, ov, &mut || false)
    }

    /// [`play_now_with`](Self::play_now_with), where a Formula short of
    /// memory may have more: `room` lets go of what the caller can spare (a
    /// look's buffers) and says whether there was any. It is called once at
    /// most, and only for such a refusal. Each open may take 330 ms (an
    /// original in a big folder) with the display waiting, so a refusal is
    /// one let-go, one more try and one [`put_back`](Self::put_back) at
    /// most: a file that does not fit beside what is on screen is read again
    /// once both that and `room` have let go, one that was read and does not
    /// load once `room` has.
    pub fn play_making_room(
        &mut self,
        path: &str,
        now: Duration,
        ov: Option<Override>,
        room: &mut dyn FnMut() -> bool,
    ) -> io::Result<()> {
        // (An inline Formula's path is long: copied before anything goes.)
        let mut named = copied(path)?;
        let opened = match self.open_reader(path) {
            Err(e) if !short_of_memory(&e) => return Err(e),
            r => r,
        };
        // (No room for its file beside what is on screen: that alone, let
        // go, is worth the second try.)
        let beside = opened.is_err() && self.current.is_some();
        // (Let go where it is: it is put back there, or the new one goes
        // over it. A `Playing` or a `Stream` held here by value, a few
        // hundred bytes each, would be stack under the whole load.)
        if let Some(p) = &mut self.current {
            p.gif.let_go();
        }
        self.skip_requested = false;
        // The pick is still what comes after this file; a copy held for it
        // is let go, as this file's decoder may be an original's.
        self.ahead.release_file();
        self.ahead.blocked = false;
        self.started_ahead = false;
        // A paused engine has not run its clock; `resume` shifts these by the
        // pause, so start them at the pause instant rather than `now`.
        let at = self.paused_since.unwrap_or(now);
        let timed = ov.filter(Override::affects_dwell);
        let mut again = false;
        let mut r = match opened {
            Ok(o) => self.start_by_hand(o, path, &mut named, at, timed),
            Err(e) => Err(e),
        };
        if r.as_ref().is_err_and(short_of_memory) {
            again = room() || beside;
            if again {
                r = match self.open_reader(path) {
                    Ok(o) => self.start_by_hand(o, path, &mut named, at, timed),
                    Err(e) => Err(e),
                };
            }
        }
        if let Err(e) = &r {
            formula_refused(path, e);
            if again || short_of_memory(e) {
                self.put_back(path, at);
            } else {
                self.current = None;
            }
        }
        r
    }

    /// `opened` built and on screen as a new start, `named` its path (taken).
    /// An error leaves [`current`](Self::current) as it was. Its own
    /// function, not inlined: the built decoder is on its stack alone.
    #[inline(never)]
    fn start_by_hand(
        &mut self,
        opened: Opened<'_>,
        path: &str,
        named: &mut String,
        at: Duration,
        timed: Option<Override>,
    ) -> io::Result<()> {
        let gif = opened.stream()?;
        self.show_by_hand(gif, path, std::mem::take(named), at, timed);
        Ok(())
    }

    #[inline(never)]
    fn show_by_hand(&mut self, gif: Stream, path: &str, named: String, at: Duration, timed: Option<Override>) {
        self.started_count += 1;
        let title = synth::title(path).unwrap_or_else(|| Entry::from_path(path).title);
        let mut playing = Playing::new(OFF_PLAYLIST, named, title, self.started_count, gif, at);
        playing.timed = timed;
        self.current = Some(playing);
    }

    /// A formula on screen takes `path`'s formula in place (no transition,
    /// its clock and memory kept) with a fresh dwell, as
    /// [`play_now`](Self::play_now) would give it. `how`: a live edit from
    /// the web app ([`Retune::Edit`](crate::fx_psi::Retune::Edit), the
    /// governor's level goes on) or another Formula played over it
    /// ([`Retune::Play`](crate::fx_psi::Retune::Play), its own estimate's
    /// level, as after a GIF):
    /// [`Governor::retune`](crate::fx_psi::Governor::retune). `None` if
    /// what is on screen or `path` is not a formula (the caller plays it as
    /// usual), or for a live edit when what is on screen is not the start
    /// the web app sent ([`note_sent`](Self::note_sent)): the playlist
    /// moved on, maybe to another Formula, which an edit must not retune
    /// (it would keep that one's governor level; the caller answers 409);
    /// `Some(Err)` if it does not compile — what is on screen
    /// carries on. `ov` bends the fresh dwell as in
    /// [`play_now_with`](Self::play_now_with) (a kept Formula stays kept).
    ///
    /// **Short of memory** ([`fx_psi::is_no_memory`](crate::fx_psi::is_no_memory)):
    /// the formula on screen holds its program, canvas, still cache, slow
    /// layers and kernel through the compile, which a heavy formula can't
    /// share the heap with (Time gate on screen, Endless road sent). It is
    /// let go and `path` is played from nothing instead, once
    /// ([`play_now_with`](Self::play_now_with) with `ov`: a new start, its
    /// clock from zero). Refused again: the error is returned, and the
    /// formula let go starts over, or the playlist goes on at the next tick
    /// when it can't ([`put_back`](Self::put_back)).
    #[cfg(feature = "psi")]
    pub fn retune(
        &mut self,
        path: &str,
        now: Duration,
        ov: Option<Override>,
        how: crate::fx_psi::Retune,
    ) -> Option<io::Result<()>> {
        self.retune_making_room(path, now, ov, how, &mut || false)
    }

    /// [`retune`](Self::retune) with `room` as
    /// [`play_making_room`](Self::play_making_room) has it: called once at
    /// most, before the one other try (in place again when only the new
    /// canvas had no room, as the formula on screen is whole then).
    #[cfg(feature = "psi")]
    pub fn retune_making_room(
        &mut self,
        path: &str,
        now: Duration,
        ov: Option<Override>,
        how: crate::fx_psi::Retune,
        room: &mut dyn FnMut() -> bool,
    ) -> Option<io::Result<()>> {
        let at = self.paused_since.unwrap_or(now);
        // (Not a formula: played as usual, with a copy of its own there.)
        if !synth::is_formula(path) {
            return None;
        }
        let p = self.current.as_mut()?;
        if how == crate::fx_psi::Retune::Edit && self.sent != Some(p.ordinal) {
            return None;
        }
        let s = p.gif.synth_mut()?;
        // (Its path, up to 6 KB inline, copied before anything changes.)
        let named = match copied(path) {
            Ok(n) => n,
            Err(e) => return Some(Err(e)),
        };
        let mut r = s.retune(path, how)?;
        if let Err(e) = &r {
            if crate::fx_psi::is_no_memory(e) {
                drop(named);
                room();
                log::info!("formula: no room to compile beside the one on screen: letting it go, then again");
                let r = self.play_now_with(path, now, ov);
                if r.is_ok() {
                    self.note_sent();
                }
                return Some(r);
            }
            if short_of_memory(e) && room() {
                r = s.retune(path, how)?;
            }
        }
        if r.is_ok() {
            self.sent = Some(p.ordinal);
            // The new formula's own name (`&name=`), as `play_now` would
            // report it: `now_playing.title` follows what is on the panel.
            p.title = synth::title(path).unwrap_or_else(|| Entry::from_path(path).title).into();
            p.path = named.into();
            p.started_at = at;
            p.loops = 0;
            p.loop_len = Duration::ZERO;
            p.loop_steady = false;
            p.loop_pos = p.frame_at + p.frame_delay;
            p.loop_at = at;
            p.linger = false;
            p.timed = ov.filter(Override::affects_dwell);
            p.done = false;
            self.skip_requested = false;
            // As `play_now`: what comes next is picked again from here.
            self.ahead.let_go();
        }
        Some(r)
    }

    /// What is on screen now is what the web app sent (a play that was not
    /// a live edit, `/api/play` or Show on panel): the start later live
    /// edits may change ([`retune`](Self::retune) with
    /// [`Retune::Edit`](crate::fx_psi::Retune::Edit)). Anything that starts
    /// after it (the playlist, Next, a follow) is not.
    pub fn note_sent(&mut self) {
        #[cfg(feature = "psi")]
        {
            self.sent = self.current.as_ref().map(|p| p.ordinal);
        }
    }

    /// Finish the current GIF at the next tick.
    pub fn skip(&mut self) {
        self.skip_requested = true;
    }

    pub fn is_paused(&self) -> bool {
        self.paused_since.is_some()
    }

    /// Freeze the file on screen. The next file's copy held ahead is let go
    /// (its pick kept): a pause may last all night (the firmware's night
    /// mode keeps the file on screen when nothing wants its heap), and an
    /// open file is one a handler has to ask for. It is opened again once
    /// resumed, if there is still time before the switch.
    pub fn pause(&mut self, now: Duration) {
        if self.paused_since.is_none() {
            self.paused_since = Some(now);
        }
        self.ahead.let_go();
    }

    /// Resuming shifts the current GIF's clocks forward by the paused duration,
    /// so a pause doesn't eat its dwell time.
    pub fn resume(&mut self, now: Duration) {
        if let Some(since) = self.paused_since.take() {
            let paused_for = now.saturating_sub(since);
            if let Some(p) = &mut self.current {
                p.started_at += paused_for;
                p.next_frame_at += paused_for;
                p.loop_at += paused_for;
            }
            self.compositor.shift(paused_for);
        }
    }

    pub fn toggle_pause(&mut self, now: Duration) {
        if self.is_paused() {
            self.resume(now);
        } else {
            self.pause(now);
        }
    }

    /// Advance playback: decode the next frame into `canvas` when it is
    /// due, and step a running transition. Returns whether the picture to
    /// show ([`display`](Self::display)) changed, and what is playing.
    pub fn tick(&mut self, now: Duration, canvas: &mut Canvas) -> io::Result<TickOutcome> {
        if self.is_paused() {
            return Ok(TickOutcome::Idle);
        }
        let clock = tick_clock();
        let t0 = clock.map_or(0, |c| c());
        let decoded = self.advance(now, canvas)?;
        let t1 = clock.map_or(0, |c| c());
        // A step on its own only when the file's next frame is not about to
        // carry it (the same rule as the wake time below). The loop also
        // wakes for other things — a glow step, a formula look's frame —
        // and such a wake used to run the step the frame was meant to
        // carry, whose work (with a look: every row drawn again) then made
        // the frame late.
        let carried = !matches!(decoded, TickOutcome::Frame { .. })
            && self.compositor.step_at().is_some_and(|step| {
                self.current
                    .as_ref()
                    .is_some_and(|p| now < p.next_frame_at && step + STEP / 2 >= p.next_frame_at)
            });
        let stepped = !carried && self.compositor.step(now, canvas) != Step::Idle;
        if let Some(c) = clock {
            // The tick's split, for a late frame's record (the firmware's
            // misses log): the file's advance (opening the next one at a
            // switch, decoding) and the transition's step.
            TICK_SPLIT[0].store(t1.wrapping_sub(t0), std::sync::atomic::Ordering::Relaxed);
            TICK_SPLIT[1].store(c().wrapping_sub(t1), std::sync::atomic::Ordering::Relaxed);
        }
        let (playing, started) = match decoded {
            TickOutcome::Frame {
                playing, started, ..
            } => (playing, started),
            TickOutcome::Idle if stepped => match &self.current {
                Some(p) => (p.now_playing(), false),
                None => return Ok(TickOutcome::Idle),
            },
            other => return Ok(other),
        };
        self.shown = true;
        let due = self.current.as_ref().map_or(now, |p| p.next_frame_at);
        // A step of its own only when the file's next frame is not about to
        // do it anyway: two ticks a few ms apart would make the first one
        // late by the second's work, for no visible gain.
        let next_frame_at = match self.compositor.step_at() {
            Some(step) if step + STEP / 2 < due => step,
            _ => due,
        };
        Ok(TickOutcome::Frame {
            playing,
            started,
            next_frame_at,
            transitioning: self.compositor.is_active(),
        })
    }

    /// When the file on screen is expected to end its turn: once its loop's
    /// length is known (its first loop has ended), at the end of the loop
    /// that leaves its dwell's `min` (raised by
    /// [`set_quiet_wanted`](Self::set_quiet_wanted)) and `min_loops`
    /// behind; else, or sooner, at its dwell's `max`. Under a short `min`
    /// a file plays once, so in its first loop this is only the cap: the
    /// end comes with the loop's, which nothing tells in advance.
    pub fn turn_end(&self) -> Option<Duration> {
        self.current.as_ref().map(|p| p.turn_end(self.current_dwell()))
    }

    /// When the steps ahead start for the file on screen: [`AHEAD_LEAD`]
    /// (or one shorter loop, [`AHEAD_LEAD_MIN`] at least) before its
    /// [`turn_end`](Self::turn_end), or at once while it lingers.
    fn ahead_from(&self, p: &Playing) -> Duration {
        if p.linger {
            return Duration::ZERO;
        }
        p.turn_end(self.current_dwell()).saturating_sub(p.ahead_lead())
    }

    /// How long from `now` the engine surely needs nothing of the card or
    /// the heap beyond what it holds: until the steps ahead are due
    /// ([`ahead_due`](Self::ahead_due), [`AHEAD_LEAD`] or a shorter loop
    /// before the [`turn_end`](Self::turn_end)), and no later than the
    /// soonest the turn can end (its `min`, its next loop's end at content
    /// speed): a switch never comes inside it, unless asked for (a skip, a
    /// play). For work that cannot stop at once (the FAT index's directory
    /// walk). Zero while a transition runs, before the file's first frame
    /// is up, once it is done or lingering, while a skip is asked for or a
    /// caller's sequence holds it. Paused: a minute (nothing switches).
    pub fn quiet_for(&self, now: Duration) -> Duration {
        self.quiet(now, true)
    }

    /// [`quiet_for`](Self::quiet_for), but up to the steps ahead even where
    /// the turn may end sooner: in a file's first loop, whose end under a
    /// short `min` ends the turn unannounced, that is up to its `max`. The
    /// tick that sees the loop's end closes it (the caller asks each tick;
    /// with a linger, the switch's card work waits a tick or more). For
    /// work that stops at its next read once told (the index's passes).
    pub fn quiet_loose_for(&self, now: Duration) -> Duration {
        self.quiet(now, false)
    }

    fn quiet(&self, now: Duration, sure: bool) -> Duration {
        if self.compositor.is_active() || self.skip_requested || self.hold {
            return Duration::ZERO;
        }
        if self.is_paused() {
            return Duration::from_secs(60);
        }
        let Some(p) = self.current.as_ref() else { return Duration::ZERO };
        if p.done || p.first_frame || p.linger {
            return Duration::ZERO;
        }
        let mut until = self.ahead_from(p);
        if sure {
            until = until.min(p.sure_end(self.current_dwell()));
        }
        until.saturating_sub(now)
    }

    /// When the file on screen's next frame is due (its own timing, which a
    /// transition's steps do not change).
    pub fn frame_due(&self) -> Option<Duration> {
        self.current.as_ref().map(|p| p.next_frame_at)
    }

    /// The step [`ahead_step`](Self::ahead_step) would take now, if one is
    /// due: from [`AHEAD_LEAD`] (or a shorter loop) before the file on
    /// screen is expected to end its turn ([`turn_end`](Self::turn_end)),
    /// or while it lingers at its end; once its first frame is up and no
    /// transition runs, unless the engine is paused, holding (a caller's
    /// sequence: what comes next is the caller's), about to skip, or done
    /// for this turn. `None` once the next file is as ready as it will
    /// get. The caller decides whether it has the time (and the heap) for
    /// that step before the next frame.
    pub fn ahead_due(&self, now: Duration) -> Option<AheadStage> {
        if self.ahead.blocked
            || self.hold
            || self.skip_requested
            || self.is_paused()
            || self.compositor.is_active()
        {
            return None;
        }
        let p = self.current.as_ref()?;
        if p.done || p.first_frame || now < self.ahead_from(p) {
            return None;
        }
        match self.ahead.next.as_ref().map(|n| &n.file) {
            None => Some(AheadStage::Pick),
            Some(AheadFile::Picked) => Some(AheadStage::Open),
            Some(AheadFile::Opened(_)) => Some(AheadStage::Parse),
            Some(AheadFile::Ready(_) | AheadFile::Cold) => None,
        }
    }

    /// Let a turn that is over wait on its last frame, up to `linger`, for
    /// the next file's steps ahead when they were not done in time (a
    /// file's first loop ends its turn without warning under a short
    /// `min`): the engine moves on as soon as the next file is as ready as
    /// it will get, or the steps stop ([`stop_ahead`](Self::stop_ahead),
    /// a refused or failed step), or `linger` is up. Meanwhile
    /// [`ahead_due`](Self::ahead_due) says what is due and
    /// [`frame_due`](Self::frame_due) is the linger's end. Zero (the
    /// default): a turn moves on at once and opens what is left then. For a
    /// caller that takes the steps (the firmware).
    pub fn set_ahead_linger(&mut self, linger: Duration) {
        self.ahead_linger = linger;
    }

    /// The file on screen's turn is over and it waits for the next file's
    /// steps ahead ([`set_ahead_linger`](Self::set_ahead_linger)).
    pub fn is_lingering(&self) -> bool {
        self.current.as_ref().is_some_and(|p| p.linger)
    }

    /// No more steps ahead this turn, but what was opened is kept (the
    /// caller cannot take them now: a transfer on the card); a linger ends
    /// at the next tick.
    pub fn stop_ahead(&mut self) {
        self.ahead.blocked = true;
    }

    /// Ask for a quiet window ([`quiet_for`](Self::quiet_for)) of at least
    /// `want` in each turn (zero: nothing asked). The file on screen, if it
    /// is a playlist entry with no dwell of its own (no `dwell`/`loops`
    /// override, not played directly) and has not been given a floor yet,
    /// keeps the panel for at least its
    /// transition, `want` and [`AHEAD_LEAD`] (looping as it would under a
    /// longer `min`); latched for the turn, so the window is not cut short
    /// when the caller stops asking half way, and only before the next
    /// file is chosen ahead (else its copy would wait through it). The
    /// firmware asks while the FAT index's build has had no slice for a
    /// while (short GIFs that play once give none).
    pub fn set_quiet_wanted(&mut self, want: Duration) {
        if want.is_zero() || self.hold {
            return;
        }
        let floor = self.compositor.transition().duration + want + AHEAD_LEAD;
        // Not once the next file is chosen: its copy would be held through
        // the longer turn (the next turn takes the floor from its start).
        if self.ahead.next.is_some() {
            return;
        }
        if let Some(p) = self.current.as_mut() {
            // Only a playlist turn under the configured dwell: never an
            // entry's own `dwell`/`loops`, nor a file played directly (a
            // send, a Formula kept, a caller's sequence).
            let plain = p.timed.is_none() && p.index != OFF_PLAYLIST;
            if plain && p.floor.is_zero() && !p.done && !p.linger {
                p.floor = floor;
            }
        }
    }

    /// Take the next step towards having the next file ready (see
    /// [`ahead_due`](Self::ahead_due), which says which and when): choose
    /// it, open its prepared copy, or read the copy's header. The card work
    /// is exactly what [`tick`](Self::tick) would do at the switch, moved
    /// here; a lookup or open that fails skips that entry as it would have
    /// there. `None` if nothing was left to do.
    pub fn ahead_step(&mut self) -> Option<AheadOutcome> {
        let cap = if self.ahead.wide { 12 } else { AHEAD_MAX_CAP };
        let Some(next) = self.ahead.next.as_mut() else {
            let Some(index) = self.scheduler.next_index() else {
                self.ahead.blocked = true;
                return None;
            };
            let entry = match self.catalog.entry(index) {
                Ok(entry) => entry,
                Err(e) => {
                    log::warn!("catalog entry {index} unreadable: {e}");
                    self.ahead.blocked = true;
                    return Some(AheadOutcome::Failed);
                }
            };
            let (path, title) = (entry.path, entry.title);
            let title = synth::title(&path).unwrap_or(title);
            // A live item is drawn, not read: nothing to open ahead.
            let file = if synth::is_virtual(&path) || synth::formula_file(&path).is_some() {
                AheadFile::Cold
            } else {
                AheadFile::Picked
            };
            let cold = matches!(file, AheadFile::Cold);
            self.ahead.next = Some(Next {
                index,
                path,
                title,
                file,
            });
            return Some(if cold {
                AheadOutcome::Cold
            } else {
                AheadOutcome::Picked
            });
        };
        match std::mem::replace(&mut next.file, AheadFile::Cold) {
            AheadFile::Picked => match self.source.open_ahead(&next.path) {
                Ok(Some(reader)) => {
                    next.file = AheadFile::Opened(reader);
                    Some(AheadOutcome::Opened)
                }
                Ok(None) => Some(AheadOutcome::Cold),
                Err(e) => {
                    log::warn!("skipping {}: {e}", next.path);
                    self.ahead.next = None;
                    self.ahead.blocked = true;
                    Some(AheadOutcome::Failed)
                }
            },
            // The header is probed first: gifslim allocates its tables (and
            // a screen of its own for a stray) as it opens, at the cap the
            // hint names or 12, so a file that could not be held is never
            // opened beside the playing decoder, even for a moment.
            AheadFile::Opened(mut reader) => match crate::gifslim::probe(&mut reader)
                .and_then(|p| if may_hold(&p, cap) { Stream::open(reader).map(Some) } else { Ok(None) })
            {
                Ok(Some(gif)) if holdable(&gif, cap) => {
                    next.file = AheadFile::Ready(gif);
                    self.ahead.stats.ready += 1;
                    Some(AheadOutcome::Ready)
                }
                // A copy too big to hold beside the playing decoder (no
                // hint, a wider cap, a stray wider than the panel): opened
                // again when it plays.
                Ok(_) => Some(AheadOutcome::Cold),
                Err(e) => {
                    log::warn!("skipping {}: {e}", next.path);
                    self.ahead.next = None;
                    self.ahead.blocked = true;
                    Some(AheadOutcome::Failed)
                }
            },
            done @ (AheadFile::Ready(_) | AheadFile::Cold) => {
                next.file = done;
                None
            }
        }
    }

    /// Whether the next file's decoder may be held ahead at cap 12 (an
    /// original's: ~11 KB more than a copy's) rather than only at a
    /// prepared copy's [`AHEAD_MAX_CAP`]. The caller decides by its heap,
    /// before the step that reads the header.
    pub fn set_ahead_wide(&mut self, wide: bool) {
        self.ahead.wide = wide;
    }

    /// Something changed what should come next (the weights, the order):
    /// give the pick back to the scheduler — the next draw is made afresh —
    /// and drop whatever was opened of it.
    pub fn drop_ahead(&mut self) {
        if let Some(index) = self.ahead.take_pick() {
            self.scheduler.give_back(index);
        }
    }

    /// Let go of the next file's opened copy — its handle, tables and buffer
    /// — but keep the pick, which still plays next and is opened when it
    /// does: for a caller that wants the heap back, or whose card failed, or
    /// that is about to replace or delete that file. Nothing more is opened
    /// ahead this turn (also when nothing was open: a caller that refuses a
    /// step for its heap stops the steps with this).
    pub fn release_ahead_file(&mut self) {
        self.ahead.release_file();
    }

    /// The next file's path, if it has been chosen, and whether its copy is
    /// open (a handle, or ready to play).
    pub fn ahead_path(&self) -> Option<(&str, bool)> {
        self.ahead.next.as_ref().map(|n| {
            (
                n.path.as_str(),
                matches!(n.file, AheadFile::Opened(_) | AheadFile::Ready(_)),
            )
        })
    }

    /// The next file's decoder is ready (its header read, its tables
    /// allocated: the most a step ahead holds).
    pub fn ahead_ready(&self) -> bool {
        self.ahead.next.as_ref().is_some_and(|n| matches!(n.file, AheadFile::Ready(_)))
    }

    /// Counts of the files made ready ahead, used and dropped.
    pub fn ahead_stats(&self) -> AheadStats {
        self.ahead.stats
    }

    /// The file that started last had been made ready ahead: its tick only
    /// decoded its first frame.
    pub fn started_ahead(&self) -> bool {
        self.started_ahead
    }

    /// The decoding half of [`tick`](Self::tick): open, loop and move on as
    /// the dwell says, decode the next frame when it is due, and start a
    /// transition in front of a new file's first frame.
    fn advance(&mut self, now: Duration, canvas: &mut Canvas) -> io::Result<TickOutcome> {
        if self.skip_requested {
            self.skip_requested = false;
            self.current = None;
        }

        if self.current.is_none() && !self.open_next(now) {
            return Ok(TickOutcome::Exhausted);
        }

        loop {
            let Some(playing) = &mut self.current else {
                return Ok(TickOutcome::Exhausted);
            };
            if playing.done {
                if self.hold {
                    return Ok(TickOutcome::Idle);
                }
                // Released: move on as the dwell said to.
                self.current = None;
                if !self.open_next(now) {
                    return Ok(TickOutcome::Exhausted);
                }
                continue;
            }
            if playing.linger {
                // A caller's sequence took over meanwhile: hold, as at the
                // turn's end.
                if self.hold {
                    playing.linger = false;
                    playing.done = true;
                    return Ok(TickOutcome::Idle);
                }
                // The turn is over: move on once the next file is as ready
                // as it gets, the steps stopped, or the linger is up.
                let waiting = may_linger(self.ahead_linger, self.hold, &self.ahead, &self.compositor);
                if waiting && now + WAKE_SLACK < playing.next_frame_at {
                    return Ok(TickOutcome::Idle);
                }
                self.current = None;
                if !self.open_next(now) {
                    return Ok(TickOutcome::Exhausted);
                }
                continue;
            }
            if now + WAKE_SLACK < playing.next_frame_at {
                return Ok(TickOutcome::Idle);
            }

            let dwell = playing.dwell(self.dwell);
            // Hard cap: never let one GIF hold the panel past `max`.
            if now.saturating_sub(playing.started_at) >= dwell.max {
                if runs_on(self.catalog.len(), self.hold, playing) {
                    // The only entry, a `loop forever` Formula: it runs on
                    // (its clock, its seed), a new turn, nothing opened.
                    playing.renew(now);
                    if let Some(index) = self.ahead.take_pick() {
                        self.scheduler.give_back(index);
                    }
                    continue;
                }
                if self.hold {
                    playing.done = true;
                    return Ok(TickOutcome::Idle);
                }
                if may_linger(self.ahead_linger, self.hold, &self.ahead, &self.compositor) {
                    playing.linger = true;
                    playing.next_frame_at = now + self.ahead_linger;
                    return Ok(TickOutcome::Idle);
                }
                self.current = None;
                if !self.open_next(now) {
                    return Ok(TickOutcome::Exhausted);
                }
                continue;
            }

            if playing.first_frame && self.shown {
                // The canvas still holds the old picture: transition from it.
                self.compositor
                    .begin(canvas, first_frame_heap(&playing.gif));
            }
            let frame = decode_frame(playing, &mut self.compositor, &mut self.ahead, canvas);
            note_fallback(playing);
            let frame = match frame {
                Ok(f) => f,
                Err(e) => {
                    log::warn!("decode failed for {}: {e}", playing.path);
                    self.current = None;
                    if !self.open_next(now) {
                        return Ok(TickOutcome::Exhausted);
                    }
                    continue;
                }
            };

            match frame {
                Some(delay) => {
                    let started = playing.first_frame;
                    playing.first_frame = false;
                    // A file's next frame is timed from this tick. A live
                    // effect (10 ms frames) keeps its own schedule when the
                    // tick came within half a frame of it: timed from the
                    // tick, the sleep's rounding (~0.9 ms a frame on a test panel)
                    // played 100 fps effects at 0.91x.
                    // A tick inside `WAKE_SLACK` before the frame times
                    // the next one from when this one was due.
                    let due = playing.next_frame_at;
                    let fx = crate::synth::is_formula(&playing.path);
                    playing.next_frame_at = if fx && now.saturating_sub(due) < delay / 2 {
                        due + delay
                    } else {
                        if fx && !started {
                            FX_RETIMED.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                        }
                        now.max(due) + delay
                    };
                    playing.advance(delay);
                    self.compositor.frame_decoded();
                    return Ok(TickOutcome::Frame {
                        playing: playing.now_playing(),
                        started,
                        next_frame_at: playing.next_frame_at,
                        transitioning: false,
                    });
                }
                None => {
                    // End of stream with nothing drawn: a header-only or
                    // truncated file. Looping it would spin until `min`.
                    if playing.gif.frames_decoded() == 0 {
                        log::warn!("no frames in {}, skipping", playing.path);
                        self.current = None;
                        if !self.open_next(now) {
                            return Ok(TickOutcome::Exhausted);
                        }
                        continue;
                    }
                    // End of stream: loop the same file or move on.
                    playing.loops += 1;
                    playing.looped(now);
                    // (Its loop's length is known now: `dwell=<k>x` counts loops.)
                    let dwell = playing.dwell(self.dwell);
                    let elapsed = now.saturating_sub(playing.started_at);
                    // (A loop's last frame may be decoded up to
                    // `WAKE_SLACK` early: a loop of exactly `min` is enough.)
                    let done = playing.loops >= dwell.min_loops
                        && elapsed + WAKE_SLACK >= dwell.min.max(playing.floor);
                    if done && runs_on(self.catalog.len(), self.hold, playing) {
                        playing.renew(now);
                        if let Some(index) = self.ahead.take_pick() {
                            self.scheduler.give_back(index);
                        }
                        if !self.restart_current() {
                            self.current = None;
                            if !self.open_next(now) {
                                return Ok(TickOutcome::Exhausted);
                            }
                        }
                        continue;
                    }
                    if done && self.hold {
                        // Hold the last frame; the reader stays open (it
                        // would be rewound if the file were played again).
                        playing.done = true;
                        return Ok(TickOutcome::Idle);
                    }
                    if done && may_linger(self.ahead_linger, self.hold, &self.ahead, &self.compositor) {
                        // The next file was not opened ahead in time (this
                        // loop's end could not be told): its steps now,
                        // between this frame and the switch.
                        playing.linger = true;
                        playing.next_frame_at = now + self.ahead_linger;
                        return Ok(TickOutcome::Idle);
                    }
                    if done || !self.restart_current() {
                        self.current = None;
                        if !self.open_next(now) {
                            return Ok(TickOutcome::Exhausted);
                        }
                    }
                    continue;
                }
            }
        }
    }

    /// Fast-forward the current file until the frame on the canvas is the
    /// one that covers `target` in the file's own timeline (see
    /// [`NowPlaying::elapsed`]): decode frames into `canvas` — the decoders
    /// are deltas, so every frame is decoded, but the caller renders only the
    /// last — rewinding at the end of the file exactly as a loop does.
    ///
    /// This is how a second player follows the first: the web app's preview
    /// is told where the panel is and seeks there instead of keeping its own
    /// clock. Nothing here reads `now`; the dwell policy is not applied (the
    /// caller that follows another player learns about file changes from it),
    /// and a pause does not stop it. Only forward: a `target` at or before
    /// the frame on screen decodes nothing — to go back, start the file again
    /// and seek from zero.
    ///
    /// Opens the next entry first if nothing is playing (its first frame is
    /// decoded even for a zero `target`). Bounded by [`SEEK_MAX_FRAMES`] and
    /// [`SEEK_MAX_CONTENT`] per call; [`SeekTo::reached`] says whether it got
    /// there. An error means the file is gone (unreadable, or no frames).
    pub fn seek_elapsed(&mut self, target: Duration, canvas: &mut Canvas) -> io::Result<SeekTo> {
        if self.current.is_none() && !self.open_next(Duration::ZERO) {
            return Err(io::Error::new(io::ErrorKind::NotFound, "nothing to play"));
        }
        let mut frames = 0u32;
        let mut content = Duration::ZERO;
        loop {
            let Some(playing) = self.current.as_mut() else {
                return Err(io::Error::new(io::ErrorKind::NotFound, "file gone"));
            };
            let due = playing.frames == 0 || playing.frame_at + playing.frame_delay <= target;
            if !due || frames >= SEEK_MAX_FRAMES || content >= SEEK_MAX_CONTENT {
                return Ok(SeekTo {
                    frames,
                    elapsed: playing.frame_at,
                    delay: playing.frame_delay,
                    reached: !due,
                });
            }
            if playing.first_frame && self.shown {
                self.compositor
                    .begin(canvas, first_frame_heap(&playing.gif));
            }
            let frame = decode_frame(playing, &mut self.compositor, &mut self.ahead, canvas);
            note_fallback(playing);
            match frame? {
                Some(delay) => {
                    playing.first_frame = false;
                    playing.advance(delay);
                    self.compositor.frame_decoded();
                    self.shown = true;
                    frames += 1;
                    content += delay;
                }
                None if playing.gif.frames_decoded() == 0 => {
                    let path = std::mem::take(&mut playing.path);
                    self.current = None;
                    return Err(io::Error::new(
                        io::ErrorKind::InvalidData,
                        format!("no frames in {path}"),
                    ));
                }
                None => {
                    playing.loops += 1;
                    if !self.restart_current() {
                        return Err(io::Error::other("rewind failed"));
                    }
                }
            }
        }
    }

    /// Rewind the current file and start a fresh decoder over the same
    /// handle — no second open, so no second directory scan on a FAT card.
    /// False if the rewind or the header fails, in which case `current` is
    /// left empty and the caller moves on.
    fn restart_current(&mut self) -> bool {
        // The finished decoder is dropped (by `into_inner`) *before* the new
        // one is built. A GifSource owns the LZW state plus its buffers;
        // holding two at once is the difference between a ~17 KB and a
        // ~47 KB free-heap floor on the ESP32.
        // A virtual file loops in place: a clock's second or a text's pass.
        if let Some(p) = self.current.as_mut() {
            if p.gif.rewind_virtual() {
                return true;
            }
        }
        let Some(playing) = self.current.take() else {
            return false;
        };
        let Playing {
            index,
            timed,
            path,
            title,
            ordinal,
            gif,
            started_at,
            next_frame_at,
            loops,
            first_frame,
            done,
            frames,
            frame_at,
            frame_delay,
            lap_at,
            laps,
            loop_len,
            loop_at,
            loop_pos,
            loop_steady,
            floor,
            linger,
        } = playing;
        // A file that fell back to the `gif` crate loops with it directly.
        let full = gif.kind() == "gif";
        let Some(mut reader) = gif.into_inner() else {
            log::warn!("rewind failed for {path}: the file was lost in a fallback");
            return false;
        };
        match reader.seek(SeekFrom::Start(0)).and_then(|_| {
            if full {
                Stream::open_full(reader)
            } else {
                Stream::open(reader)
            }
        }) {
            Ok(gif) => {
                self.current = Some(Playing {
                    index,
                    timed,
                    path,
                    title,
                    ordinal,
                    gif,
                    started_at,
                    next_frame_at,
                    loops,
                    first_frame,
                    done,
                    frames,
                    frame_at,
                    frame_delay,
                    lap_at,
                    laps,
                    loop_len,
                    loop_at,
                    loop_pos,
                    loop_steady,
                    floor,
                    linger,
                });
                true
            }
            Err(e) => {
                log::warn!("rewind failed for {path}: {e}");
                false
            }
        }
    }

    /// Pull entries from the scheduler until one opens. A GIF that won't open
    /// or won't decode its header is logged and skipped, never fatal.
    fn open_next(&mut self, now: Duration) -> bool {
        self.started_ahead = false;
        self.ahead.blocked = false;
        // The pick made ahead plays first, with whatever was opened of it.
        let held = |f: &AheadFile| matches!(f, AheadFile::Opened(_) | AheadFile::Ready(_));
        let pick = self.ahead.next.as_mut().map(|n| {
            (n.index, std::mem::take(&mut n.path), std::mem::take(&mut n.title), held(&n.file))
        });
        if let Some((index, mut path, mut title, held)) = pick {
            let r = if held {
                self.start_held(index, &mut path, &mut title, now)
            } else {
                self.ahead.next = None;
                self.start_entry(index, &mut path, &mut title, now)
            };
            match r {
                Ok(()) => {
                    self.ahead.stats.picks_used += 1;
                    return true;
                }
                Err(e) => {
                    self.started_ahead = false;
                    log::warn!("skipping {path}: {e}");
                    formula_refused(&path, &e);
                }
            }
        }
        let budget = self.scheduler.len().saturating_mul(2).max(32);
        // The first failure of this pass is logged, the rest counted: a
        // pass where every entry fails (a one-entry playlist while a write
        // holds its file) would log a line per attempt, every retry, from
        // the display core.
        let mut failed = 0u32;
        let mut note = |what: std::fmt::Arguments<'_>| {
            if failed == 0 {
                log::warn!("{what}");
            }
            failed += 1;
        };
        for _ in 0..budget {
            let Some(index) = self.scheduler.next_index() else {
                if failed > 1 {
                    log::warn!("... and {} more not opened", failed - 1);
                }
                return false;
            };
            let (mut path, mut title) = match self.entry_names(index) {
                Ok(names) => names,
                Err(e) => {
                    note(format_args!("catalog entry {index} unreadable: {e}"));
                    continue;
                }
            };
            match self.start_entry(index, &mut path, &mut title, now) {
                Ok(()) => return true,
                Err(e) => {
                    formula_refused(&path, &e);
                    note(format_args!("skipping {path}: {e}"))
                }
            }
        }
        log::error!("no playable entries after {budget} attempts ({failed} not opened; the first is above)");
        false
    }

    // The parts of [`open_next`](Self::open_next), each a function of its own
    // and not inlined: a `Stream`, a `Playing`, a `Next` or an `Entry` held by
    // value there would be main task stack under a whole load.

    /// Catalog entry `index`'s path and the title it plays under.
    #[inline(never)]
    fn entry_names(&mut self, index: usize) -> io::Result<(String, String)> {
        let entry = self.catalog.entry(index)?;
        let title = synth::title(&entry.path).unwrap_or(entry.title);
        Ok((entry.path, title))
    }

    /// Entry `index` opened and on screen as a new start (`path` and `title` taken, not copied: an
    /// inline Formula's path is long). An
    /// error leaves [`current`](Self::current) as it was.
    #[inline(never)]
    fn start_entry(&mut self, index: usize, path: &mut String, title: &mut String, now: Duration) -> io::Result<()> {
        let opened = self.open_reader(path)?;
        let gif = opened.stream()?;
        self.show_entry(index, std::mem::take(path), std::mem::take(title), gif, now);
        Ok(())
    }

    /// [`start_entry`](Self::start_entry) with what was opened of the pick
    /// made ahead, which is taken.
    #[inline(never)]
    fn start_held(&mut self, index: usize, path: &mut String, title: &mut String, now: Duration) -> io::Result<()> {
        let gif = match self.ahead.next.take().map(|n| n.file) {
            Some(AheadFile::Ready(gif)) => {
                self.source.adopt(path);
                self.ahead.stats.used += 1;
                self.started_ahead = true;
                gif
            }
            Some(AheadFile::Opened(reader)) => {
                self.source.adopt(path);
                Stream::open(reader)?
            }
            _ => self.open_stream(path)?,
        };
        self.show_entry(index, std::mem::take(path), std::mem::take(title), gif, now);
        Ok(())
    }

    #[inline(never)]
    fn show_entry(&mut self, index: usize, path: String, title: String, gif: Stream, now: Duration) {
        self.started_count += 1;
        let mut playing = Playing::new(index, path, title, self.started_count, gif, now);
        playing.timed = self.timed_for(index);
        self.current = Some(playing);
    }
}

#[cfg(test)]
mod timing_tests;

#[cfg(test)]
mod tests {
    use super::*;
    use crate::canvas::Rgb;
    use crate::scheduler::Mode;
    use gif::{DisposalMethod, Encoder, Frame, Repeat};
    use std::borrow::Cow;
    use std::collections::HashMap;
    use std::io::Cursor;

    /// A one-frame 128x32 GIF with a single pixel of the given palette colour.
    fn one_pixel_gif(r: u8, g: u8, b: u8) -> Vec<u8> {
        let mut out = Vec::new();
        {
            let mut enc = Encoder::new(&mut out, 128, 32, &[]).unwrap();
            enc.set_repeat(Repeat::Infinite).unwrap();
            let mut f = Frame {
                left: 0,
                top: 0,
                width: 1,
                height: 1,
                buffer: Cow::Owned(vec![1u8]),
                dispose: DisposalMethod::Keep,
                delay: 5,
                ..Default::default()
            };
            f.palette = Some(vec![0, 0, 0, r, g, b]);
            enc.write_frame(&f).unwrap();
        }
        out
    }

    struct MemSource(HashMap<String, Vec<u8>>);

    impl Source for MemSource {
        fn open(&self, path: &str) -> io::Result<Box<dyn ReadSeek>> {
            match self.0.get(path) {
                Some(bytes) => Ok(Box::new(Cursor::new(bytes.clone()))),
                None => Err(io::Error::new(io::ErrorKind::NotFound, path.to_string())),
            }
        }
    }

    fn catalog(manifest: &str, filter: &Filter) -> FileCatalog<Cursor<Vec<u8>>> {
        FileCatalog::build(Cursor::new(manifest.as_bytes().to_vec()), filter).unwrap()
    }

    fn engine_with(files: &[(&str, Vec<u8>)], manifest: &str, dwell: DwellPolicy) -> Engine {
        let cat = catalog(manifest, &Filter::new());
        let sched = Scheduler::new(cat.len(), Mode::Sequential, 0);
        let src = MemSource(
            files
                .iter()
                .map(|(p, b)| ((*p).to_string(), b.clone()))
                .collect(),
        );
        Engine::new(Box::new(cat), sched, dwell, Box::new(src))
    }

    #[test]
    fn set_dwell_applies_to_the_gif_already_playing() {
        // A 30 s cap, then tightened to 0 s while the first GIF is on screen:
        // the next tick past the new cap must move on, without the catalog
        // being rebuilt.
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            DwellPolicy {
                min: Duration::from_secs(3),
                max: Duration::from_secs(30),
                min_loops: 1,
            },
        );
        let mut canvas = Canvas::new();
        let first = e.tick(Duration::ZERO, &mut canvas).unwrap();
        let TickOutcome::Frame { playing, .. } = first else {
            panic!("expected a frame, got {first:?}");
        };
        assert_eq!(playing.path, "/gifs/Consoles/NES_A_01.gif");

        e.set_dwell(DwellPolicy {
            min: Duration::ZERO,
            max: Duration::from_millis(1),
            min_loops: 1,
        });
        let next = e.tick(Duration::from_millis(500), &mut canvas).unwrap();
        let TickOutcome::Frame { playing, .. } = next else {
            panic!("expected a frame, got {next:?}");
        };
        assert_eq!(playing.path, "/gifs/Consoles/NES_B_01.gif");
        assert_eq!(e.catalog_len(), 2);
    }

    /// A live edit of a formula on screen: no transition, a fresh dwell,
    /// the new path reported; a broken one leaves it playing; a GIF on
    /// screen is not a formula's to replace.
    #[cfg(feature = "psi")]
    #[test]
    fn fx_psi_live_edit_replaces_the_formula_in_place() {
        let mut e = engine_with(
            &[("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0))],
            "/gifs/Consoles/NES_A_01.gif",
            DwellPolicy {
                min: Duration::from_secs(10),
                max: Duration::from_secs(10),
                min_loops: 0,
            },
        );
        let mut c = Canvas::new();
        e.tick(Duration::ZERO, &mut c).unwrap();
        let a = crate::fx_psi::path("rgb(a, x, 0)", "a=0.5");
        let b = crate::fx_psi::path("rgb(a, y, 0)", "a=1");
        assert!(e.retune(&a, Duration::ZERO, None, crate::fx_psi::Retune::Edit).is_none(), "a GIF on screen");
        e.play_now(&a, Duration::from_millis(100)).unwrap();
        e.note_sent();
        let mut t = 100;
        while t < 9_000 {
            e.tick(Duration::from_millis(t), &mut c).unwrap();
            t += 20;
        }
        assert!(!e.is_transitioning());
        e.retune(&b, Duration::from_millis(t), None, crate::fx_psi::Retune::Edit).unwrap().unwrap();
        assert!(!e.is_transitioning());
        let bad = crate::fx_psi::path("gray(nope)", "");
        assert!(e.retune(&bad, Duration::from_millis(t), None, crate::fx_psi::Retune::Edit).unwrap().is_err());
        // The fresh dwell: still on at t + 9 s (past the first one's 10 s).
        let end = t + 9_000;
        while t < end {
            e.tick(Duration::from_millis(t), &mut c).unwrap();
            assert!(!e.is_transitioning(), "{t}");
            t += 20;
        }
        assert_eq!(e.now_playing().unwrap().path, b);
        assert_eq!(c.get(0, 0).r, 255, "the new sliders");
    }

    /// A Formula picked by hand ([`hand_picked`]): it outlives the
    /// configured dwell and keeps animating (never held on a last frame),
    /// through a live edit; Next ends it. A Formula played with no
    /// override gets one turn.
    #[cfg(feature = "psi")]
    #[test]
    fn a_kept_formula_outlives_the_dwell_and_keeps_animating() {
        let gif = "/gifs/Consoles/NES_A_01.gif";
        let mut e = engine_with(
            &[(gif, one_pixel_gif(255, 0, 0))],
            gif,
            DwellPolicy {
                min: Duration::from_secs(3),
                max: Duration::from_secs(10),
                min_loops: 1,
            },
        );
        let mut c = Canvas::new();
        // Runs the engine from `*t` to `end`: how many frames it drew, and
        // whether `path` was on screen all the while.
        let mut run = |e: &mut Engine, t: &mut u64, end: u64, path: &str| {
            let mut frames = 0;
            let mut stayed = true;
            while *t < end {
                if let TickOutcome::Frame { .. } = e.tick(Duration::from_millis(*t), &mut c).unwrap() {
                    frames += 1;
                }
                stayed &= e.now_playing().is_some_and(|p| p.path == path);
                assert!(!e.is_waiting(), "never held on a last frame ({t})");
                *t += 50;
            }
            (frames, stayed)
        };
        let a = crate::fx_psi::path("gray(t)", "");
        let b = crate::fx_psi::path("rgb(t, 0, 0)", "");

        // On after twenty minutes, through a live edit, still drawing; Next ends it.
        let mut t = 0;
        e.play_by_hand(&a, Duration::ZERO).unwrap();
        e.note_sent();
        let (frames, stayed) = run(&mut e, &mut t, 30_000, &a);
        assert!(stayed && frames > 100, "{frames}");
        e.retune(&b, Duration::from_millis(t), Some(hand_picked()), crate::fx_psi::Retune::Edit).unwrap().unwrap();
        let end = t + 20 * 60_000;
        let (frames, stayed) = run(&mut e, &mut t, end, &b);
        assert!(stayed && frames > 1000, "kept through the live edit: {frames}");
        e.skip();
        run(&mut e, &mut t, end + 100, "");
        assert_eq!(e.now_playing().unwrap().path, gif, "the playlist again");

        // Without an override a Formula gets one turn (the hard cap, 10 s).
        e.play_now(&a, Duration::from_millis(t)).unwrap();
        let start = t;
        run(&mut e, &mut t, start + 11_000, "");
        assert_eq!(e.now_playing().unwrap().path, gif);
    }

    /// Formulas by reference: a bundled one by name and the user's `.psi`
    /// file on the card, from a playlist and from `play_now`, with their
    /// controls and their names; a name not bundled and a file not there
    /// are `NotFound` (the firmware's 404), and the playlist skips them.
    #[cfg(feature = "psi")]
    #[test]
    fn formulas_play_by_name_and_from_their_files() {
        crate::synth::install_test_bundled();
        let mine = "-- author: me\n-- a comment\nname \"Mine\"\ncontrol k = 0\n\n  rgb(0, k, 0)   -- green\n";
        let mut e = engine_with(
            &[
                ("/formulas/mine.psi", mine.as_bytes().to_vec()),
                ("/formulas/mine.psb", crate::synth::psi_build(mine)),
            ],
            "@formula:nope\n/formulas/gone.psi\n@formula:red\n/formulas/mine.psi?a=1\n",
            DwellPolicy {
                min: Duration::from_secs(1),
                max: Duration::from_secs(1),
                min_loops: 0,
            },
        );
        let mut c = Canvas::new();
        e.tick(Duration::ZERO, &mut c).unwrap();
        let now = e.now_playing().unwrap();
        assert_eq!((now.path.as_str(), now.title.as_str()), ("@formula:red", "Red one"));
        assert_eq!((c.get(0, 0).r, c.get(0, 0).g), (255, 0));
        let mut t = 0;
        while e.now_playing().unwrap().path == "@formula:red" {
            t += 20;
            e.tick(Duration::from_millis(t), &mut c).unwrap();
            assert!(t < 5_000);
        }
        for _ in 0..40 {
            t += 20;
            e.tick(Duration::from_millis(t), &mut c).unwrap();
        }
        let now = e.now_playing().unwrap();
        assert_eq!((now.path.as_str(), now.title.as_str()), ("/formulas/mine.psi?a=1", "Mine"));
        assert_eq!((c.get(5, 5).r, c.get(5, 5).g), (0, 255), "its control from the path");
        // By hand: the bundled one's control, then the errors.
        e.play_now("@formula:slider?a=1", Duration::from_millis(t)).unwrap();
        assert_eq!(e.now_playing().unwrap().title, "Slider");
        for (p, kind) in [
            ("@formula:nope", io::ErrorKind::NotFound),
            ("@formula:../x", io::ErrorKind::NotFound),
            ("/formulas/gone.psi", io::ErrorKind::NotFound),
        ] {
            assert_eq!(e.play_now(p, Duration::from_millis(t)).unwrap_err().kind(), kind, "{p}");
        }
    }

    /// A compiled Formula's file over [`MAX_FORMULA_FILE`](crate::synth::MAX_FORMULA_FILE)
    /// is refused with a sentence, never cut.
    #[cfg(feature = "psi")]
    #[test]
    fn a_formula_file_too_long_is_refused() {
        let long = vec![b'P'; crate::synth::MAX_FORMULA_FILE + 1];
        let mut e = engine_with(
            &[("/formulas/long.psi", b"gray(x)".to_vec()), ("/formulas/long.psb", long)],
            "/formulas/long.psi",
            DwellPolicy::default(),
        );
        let err = e.play_now("/formulas/long.psi", Duration::ZERO).unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::InvalidInput);
        assert!(err.to_string().contains("too long"), "{err}");
    }

    /// A card Formula's compiled file that is not one, played by hand
    /// (`/api/play`) as from the playlist, reaches the refused hook: the
    /// firmware prepares it again at the next start.
    #[cfg(feature = "psi")]
    #[test]
    fn a_damaged_compiled_file_played_by_hand_is_noted() {
        static SEEN: std::sync::Mutex<Vec<String>> = std::sync::Mutex::new(Vec::new());
        set_formula_refused(Some(|p| SEEN.lock().unwrap().push(p.to_string())));
        let mut e = engine_with(
            &[("/formulas/cut.psi", b"gray(x)".to_vec()), ("/formulas/cut.psb", b"{\"error\":1}".to_vec())],
            "/formulas/cut.psi",
            DwellPolicy::default(),
        );
        let err = e.play_now("/formulas/cut.psi", Duration::ZERO).unwrap_err();
        assert_eq!(err.to_string(), crate::psi::psb::NOT_PSB);
        assert!(SEEN.lock().unwrap().iter().any(|p| p == "/formulas/cut.psi"));
    }

    /// A formula played over a formula is retuned in place, and the title
    /// follows it: each one's `&name=` (the bug: the first one's name
    /// stayed through every later switch); no name is "Formula"; a refused
    /// one keeps the name on screen.
    #[cfg(feature = "psi")]
    #[test]
    fn fx_psi_retune_reports_the_new_formulas_name() {
        let mut e = engine_with(
            &[("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0))],
            "/gifs/Consoles/NES_A_01.gif",
            DwellPolicy {
                min: Duration::from_secs(10),
                max: Duration::from_secs(10),
                min_loops: 0,
            },
        );
        let mut c = Canvas::new();
        e.tick(Duration::ZERO, &mut c).unwrap();
        let cube = crate::fx_psi::path("rgb(x, y, 0)", "name=Wireframe+cube");
        let tunnel = crate::fx_psi::path("rgb(y, x, 0)", "name=Tunnel");
        let star = crate::fx_psi::path("gray(x)", "a=0.5&name=Starfield");
        let plain = crate::fx_psi::path("gray(y)", "");
        e.play_now(&cube, Duration::from_millis(100)).unwrap();
        e.tick(Duration::from_millis(120), &mut c).unwrap();
        assert_eq!(e.now_playing().unwrap().title, "Wireframe cube");
        let ordinal = e.now_playing().unwrap().ordinal;
        let mut t = 140;
        for (path, name) in [(&tunnel, "Tunnel"), (&star, "Starfield"), (&plain, "Formula"), (&tunnel, "Tunnel")] {
            e.retune(path, Duration::from_millis(t), None, crate::fx_psi::Retune::Play).unwrap().unwrap();
            e.tick(Duration::from_millis(t + 20), &mut c).unwrap();
            let np = e.now_playing().unwrap();
            assert_eq!((np.path.as_str(), np.title.as_str()), (path.as_str(), name));
            assert_eq!(np.ordinal, ordinal, "in place: no new start");
            t += 40;
        }
        let bad = crate::fx_psi::path("gray(nope)", "name=Broken");
        assert!(e.retune(&bad, Duration::from_millis(t), None, crate::fx_psi::Retune::Play).unwrap().is_err());
        assert_eq!(e.now_playing().unwrap().title, "Tunnel");
    }

    /// `/api/play` of a light Formula over a heavy one on screen starts
    /// from the light one's own estimate (every refresh), and a heavy one
    /// over a light one slow; a live edit keeps the level on screen and
    /// speeds up a level per `Governor::CALM` frames. (1.1.0-beta.2: the
    /// light one kept the heavy one's level 3, every 8th refresh.)
    #[cfg(feature = "psi")]
    #[test]
    fn a_formula_played_over_a_formula_takes_its_own_rate() {
        use crate::fx_psi::Retune;
        let gif = "/gifs/Consoles/NES_A_01.gif";
        let mut e = engine_with(
            &[(gif, one_pixel_gif(255, 0, 0))],
            gif,
            DwellPolicy {
                min: Duration::from_secs(60),
                max: Duration::from_secs(60),
                min_loops: 0,
            },
        );
        let mut c = Canvas::new();
        e.tick(Duration::ZERO, &mut c).unwrap();
        let noises = (1..=9)
            .map(|k| format!("noise(x*{k}, y*{}, t*{k})", 10 - k))
            .collect::<Vec<_>>()
            .join(" + ");
        let heavy = crate::fx_psi::path(
            &format!("smooth\nloop 4\ngray(({noises}) / 9)"),
            "name=Heavy",
        );
        let light =
            crate::fx_psi::path("smooth\nloop 1\ngray(abs(x - phase) < 0.02)", "name=Light");
        // The formula on screen's governor: (frame time asked, its frame
        // time now) in ms.
        fn rate(e: &mut Engine) -> (u32, u32) {
            let p = e.current.as_mut().unwrap();
            let Some(crate::fx::Fx::Psi(b)) = p.gif.synth_mut().unwrap().fx_mut() else {
                panic!("not a formula");
            };
            let ms = b.delay().as_millis() as u32;
            (ms, b.governor().delay_ms(ms))
        }
        let mut t = 100;
        let mut run = |e: &mut Engine, t: &mut u64, ms: u64| {
            let end = *t + ms;
            while *t < end {
                *t += 10;
                e.tick(Duration::from_millis(*t), &mut c).unwrap();
            }
        };
        // Heavy on screen, light played over it: its own rate at once.
        e.play_now(&heavy, Duration::from_millis(t)).unwrap();
        e.note_sent();
        run(&mut e, &mut t, 1_000);
        assert_eq!(rate(&mut e), (20, 160), "heavy: held to 8 frames");
        e.retune(&light, Duration::from_millis(t), None, Retune::Play)
            .unwrap()
            .unwrap();
        assert_eq!(e.now_playing().unwrap().title, "Light");
        assert_eq!(rate(&mut e), (10, 10), "light over heavy: every refresh");
        run(&mut e, &mut t, 200);
        assert_eq!(rate(&mut e), (10, 10));
        // Heavy played over light: slow from its first frame.
        e.retune(&heavy, Duration::from_millis(t), None, Retune::Play)
            .unwrap()
            .unwrap();
        assert_eq!(rate(&mut e), (20, 160), "heavy over light: slow at once");
        // A live edit of the heavy one to a light one: the level goes on.
        e.retune(&light, Duration::from_millis(t), None, Retune::Edit)
            .unwrap()
            .unwrap();
        assert_eq!(rate(&mut e), (10, 80), "a live edit keeps the level");
        // (Its steps up after, a level per CALM calm frames, are
        // `fx_psi::tests::a_live_edit_keeps_the_governors_level`'s.)
    }

    /// `now_playing.seed` (`Engine::seed`): none for a GIF; the seed the
    /// Formula on screen opened with, in 0..1 (Q16.16), kept through a live
    /// edit and another Formula played in place (no new start), so a
    /// preview given it draws the panel's picture.
    #[cfg(feature = "psi")]
    #[test]
    fn the_seed_on_screen_is_the_one_its_formula_opened_with() {
        use crate::fx_psi::Retune;
        let gif = "/gifs/Consoles/NES_A_01.gif";
        let mut e = engine_with(
            &[(gif, one_pixel_gif(255, 0, 0))],
            gif,
            DwellPolicy {
                min: Duration::from_secs(60),
                max: Duration::from_secs(60),
                min_loops: 0,
            },
        );
        let mut c = Canvas::new();
        e.tick(Duration::ZERO, &mut c).unwrap();
        assert_eq!(e.seed(), None, "a GIF has none");
        let a = crate::fx_psi::path("loop forever\ngray(frac(x + t/5 + seed))", "name=A");
        let b = crate::fx_psi::path("loop forever\ngray(frac(y + t/5 + seed))", "name=B");
        e.play_now(&a, Duration::from_millis(100)).unwrap();
        e.note_sent();
        let mut t = 100;
        for _ in 0..5 {
            t += 20;
            e.tick(Duration::from_millis(t), &mut c).unwrap();
        }
        let s = e.seed().expect("a Formula on screen has its seed");
        assert!((0..65_536).contains(&s), "0..1 in Q16.16: {s}");
        let p = e.current.as_mut().unwrap();
        let Some(crate::fx::Fx::Psi(f)) = p.gif.synth_mut().unwrap().fx_mut() else {
            panic!("not a formula");
        };
        assert_eq!(f.seed(), s, "the one it draws with");
        e.retune(&b, Duration::from_millis(t), None, Retune::Play).unwrap().unwrap();
        assert_eq!(e.seed(), Some(s), "another Formula in place keeps it");
        e.retune(&a, Duration::from_millis(t), None, Retune::Edit).unwrap().unwrap();
        assert_eq!(e.seed(), Some(s), "a live edit keeps it");
        e.play_now(gif, Duration::from_millis(t)).unwrap();
        e.tick(Duration::from_millis(t + 20), &mut c).unwrap();
        assert_eq!(e.seed(), None, "a GIF again");
    }

    /// A live edit that comes after the playlist moved on to another
    /// Formula (an `@formula` line) changes nothing: `None`, which the
    /// firmware answers 409. (It retuned that Formula in place, keeping its
    /// governor level: a light edit over a heavy playlist Formula kept its
    /// slow rate.) Another Formula played over it is still in place.
    #[cfg(feature = "psi")]
    #[test]
    fn a_live_edit_after_the_playlist_moved_on_changes_nothing() {
        use crate::fx_psi::Retune;
        let noises = (1..=9)
            .map(|k| format!("noise(x*{k}, y*{}, t*{k})", 10 - k))
            .collect::<Vec<_>>()
            .join(" + ");
        let heavy = crate::fx_psi::path(&format!("smooth\nloop 4\ngray(({noises}) / 9)"), "name=Heavy");
        let light = crate::fx_psi::path("smooth\nloop 1\ngray(abs(x - phase) < 0.02)", "name=Light");
        let edit = crate::fx_psi::path("smooth\nloop 1\ngray(abs(y - phase) < 0.02)", "name=Edited");
        let mut e = engine_with(
            &[],
            &format!("{heavy}\n"),
            DwellPolicy {
                min: Duration::from_secs(1),
                max: Duration::from_secs(1),
                min_loops: 0,
            },
        );
        let mut c = Canvas::new();
        let mut t = 0;
        e.tick(Duration::ZERO, &mut c).unwrap();
        // The web app's Formula on screen: its live edits change it.
        e.play_now(&light, Duration::from_millis(100)).unwrap();
        e.note_sent();
        let sent = e.now_playing().unwrap().ordinal;
        e.retune(&edit, Duration::from_millis(120), None, Retune::Edit)
            .unwrap()
            .unwrap();
        assert_eq!(e.now_playing().unwrap().title, "Edited");
        // Its turn over, the playlist's heavy Formula comes on.
        while e.now_playing().is_none_or(|p| p.ordinal == sent) && t < 10_000 {
            t += 20;
            e.tick(Duration::from_millis(t), &mut c).unwrap();
        }
        let np = e.now_playing().unwrap();
        assert_eq!(np.title, "Heavy", "the playlist moved on ({t} ms)");
        let on = np.ordinal;
        // A late live edit: refused, the heavy one stays as it was.
        assert!(e.retune(&light, Duration::from_millis(t), None, Retune::Edit).is_none());
        let np = e.now_playing().unwrap();
        assert_eq!((np.title.as_str(), np.ordinal), ("Heavy", on));
        // Played over it (not an edit): in place, and live edits follow.
        e.retune(&light, Duration::from_millis(t), None, Retune::Play)
            .unwrap()
            .unwrap();
        assert_eq!(e.now_playing().unwrap().ordinal, on);
        e.retune(&edit, Duration::from_millis(t), None, Retune::Edit)
            .unwrap()
            .unwrap();
        assert_eq!(e.now_playing().unwrap().title, "Edited");
    }

    /// A formula sent over a formula when the heap can't hold its compile
    /// beside the one on screen (Time gate, then Endless road: refused
    /// until a GIF or a light formula had played): the one on screen is let
    /// go and the new one played from nothing, with the keep asked; refused
    /// again, the one let go starts over, still kept, and with no memory
    /// for that either the playlist goes on.
    #[cfg(feature = "psi")]
    #[test]
    fn a_formula_short_of_memory_beside_another_lets_it_go_and_tries_again() {
        let gif = "/gifs/Consoles/NES_A_01.gif";
        let mut e = engine_with(
            &[(gif, one_pixel_gif(255, 0, 0))],
            gif,
            DwellPolicy {
                min: Duration::from_secs(10),
                max: Duration::from_secs(10),
                min_loops: 0,
            },
        );
        let mut c = Canvas::new();
        e.tick(Duration::ZERO, &mut c).unwrap();
        let gate = crate::fx_psi::path("rgb(x, y, 0)", "name=Time+gate");
        let road = crate::fx_psi::path("rgb(y, x, 0)", "name=Endless+road");
        let keep = Some(hand_picked());
        e.play_now_with(&gate, Duration::from_millis(100), keep)
            .unwrap();
        let mut t = 100;
        while t < 1_000 {
            t += 20;
            e.tick(Duration::from_millis(t), &mut c).unwrap();
        }
        let first = e.now_playing().unwrap().ordinal;

        // In place it is refused; after the one on screen goes, it compiles.
        crate::fx_psi::refuse_loads(1);
        e.retune(&road, Duration::from_millis(t), keep, crate::fx_psi::Retune::Play)
            .unwrap()
            .unwrap();
        let np = e.now_playing().unwrap();
        assert_eq!(
            (np.path.as_str(), np.title.as_str()),
            (road.as_str(), "Endless road")
        );
        assert!(np.ordinal > first, "a new start, not in place");
        let start = t;
        while t < start + 30_000 {
            t += 50;
            e.tick(Duration::from_millis(t), &mut c).unwrap();
            assert_eq!(
                e.now_playing().unwrap().path,
                road,
                "kept past the 10 s dwell ({t})"
            );
        }
        let px = c.get(3, 24);
        assert!(
            px.r > 100 && px.g < 20,
            "the road's picture (red from y), not the gate's: {px:?}"
        );

        // Refused before and after: the error, and the road over again.
        let on = e.now_playing().unwrap().ordinal;
        crate::fx_psi::refuse_loads(2);
        let err = e
            .retune(&gate, Duration::from_millis(t), keep, crate::fx_psi::Retune::Play)
            .unwrap()
            .unwrap_err();
        assert!(crate::fx_psi::is_no_memory(&err), "{err}");
        let start = t;
        while t < start + 30_000 {
            t += 50;
            e.tick(Duration::from_millis(t), &mut c).unwrap();
            let np = e.now_playing().unwrap();
            assert_eq!((np.path.as_str(), np.ordinal), (road.as_str(), on), "the same start, kept ({t})");
        }

        // No memory for the road either: nothing on screen, then the playlist.
        crate::fx_psi::refuse_loads(u32::MAX);
        let err = e
            .retune(&gate, Duration::from_millis(t), keep, crate::fx_psi::Retune::Play)
            .unwrap()
            .unwrap_err();
        crate::fx_psi::refuse_loads(0);
        assert!(crate::fx_psi::is_no_memory(&err), "{err}");
        assert!(e.now_playing().is_none(), "the one on screen was let go");
        t += 20;
        e.tick(Duration::from_millis(t), &mut c).unwrap();
        assert_eq!(e.now_playing().unwrap().path, gif, "the playlist goes on");

        // Any other compile error still leaves the formula on screen alone.
        e.play_now(&gate, Duration::from_millis(t)).unwrap();
        e.tick(Duration::from_millis(t + 20), &mut c).unwrap();
        let on = e.now_playing().unwrap().ordinal;
        let bad = crate::fx_psi::path("gray(nope)", "");
        let err = e
            .retune(&bad, Duration::from_millis(t + 40), None, crate::fx_psi::Retune::Play)
            .unwrap()
            .unwrap_err();
        assert!(!crate::fx_psi::is_no_memory(&err));
        assert_eq!(e.now_playing().unwrap().ordinal, on);
    }

    /// A GIF of the playlist let go for a Formula refused, once while
    /// paused and once playing: back at the same start, paused still, for
    /// what was left of its turn and no more.
    #[cfg(feature = "psi")]
    #[test]
    fn what_a_refused_formula_let_go_keeps_its_turn() {
        let (a, b) = ("/gifs/Consoles/NES_A_01.gif", "/gifs/Consoles/NES_B_01.gif");
        let mut e = engine_with(
            &[(a, one_pixel_gif(255, 0, 0)), (b, one_pixel_gif(0, 255, 0))],
            &format!("{a}\n{b}"),
            DwellPolicy {
                min: Duration::from_secs(10),
                max: Duration::from_secs(10),
                min_loops: 0,
            },
        );
        let ms = Duration::from_millis;
        let mut c = Canvas::new();
        e.tick(Duration::ZERO, &mut c).unwrap();
        let (first, on) = e.now_playing().map(|p| (p.path, p.ordinal)).unwrap();
        let formula = crate::fx_psi::path("rgb(x, y, 0)", "");
        e.pause(ms(4_000));
        crate::fx_psi::refuse_loads(1);
        assert!(crate::fx_psi::is_no_memory(&e.play_now(&formula, ms(5_000)).unwrap_err()));
        assert!(e.is_paused());
        // From its first frame, and says so: the status is told again.
        let np = e.now_playing().unwrap();
        assert_eq!((np.ordinal, np.elapsed, np.frame, np.laps), (on, Duration::ZERO, 0, 0));
        e.resume(ms(6_000));
        // (2 s paused: its turn ends at 12 s.)
        let mut left = None;
        for t in (6_000..20_000).step_by(20) {
            if t == 8_000 {
                crate::fx_psi::refuse_loads(1);
                e.play_now(&formula, ms(t)).unwrap_err();
            }
            e.tick(ms(t), &mut c).unwrap();
            if e.now_playing().is_some_and(|p| p.path != first) {
                left = Some(t);
                break;
            }
        }
        let left = left.expect("its turn ends");
        assert!((11_900..=12_500).contains(&left), "{left} ms");
    }

    #[test]
    fn play_now_jumps_the_queue_then_the_schedule_resumes() {
        let dwell = DwellPolicy {
            min: Duration::ZERO,
            max: Duration::from_secs(30),
            min_loops: 1,
        };
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
                ("/gifs/Other/SNES_Preview_01.gif", one_pixel_gif(0, 0, 255)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            dwell,
        );
        let mut canvas = Canvas::new();
        let TickOutcome::Frame { playing, .. } = e.tick(Duration::ZERO, &mut canvas).unwrap()
        else {
            panic!("expected A");
        };
        assert_eq!(playing.title, "A");

        // A missing file is an error and leaves A on screen.
        assert!(e
            .play_now("/gifs/nope.gif", Duration::from_millis(10))
            .is_err());
        assert_eq!(e.now_playing().unwrap().title, "A");

        // Mid-frame: the preview takes the screen at the very next tick, not
        // after A's delay.
        e.play_now("/gifs/Other/SNES_Preview_01.gif", Duration::from_millis(10))
            .unwrap();
        let t = Duration::from_millis(10);
        match e.tick(t, &mut canvas).unwrap() {
            TickOutcome::Frame {
                playing, started, ..
            } => {
                assert!(started);
                assert_eq!(playing.index, OFF_PLAYLIST);
                assert_eq!(playing.path, "/gifs/Other/SNES_Preview_01.gif");
                assert_eq!(playing.title, "Preview");
                assert_eq!(playing.ordinal, 2);
            }
            other => panic!("expected the preview, got {other:?}"),
        }
        assert_eq!(canvas.get(0, 0), Rgb::new(0, 0, 255));

        // Once its dwell is spent the schedule carries on with B — A's turn
        // was used, the scheduler was not advanced by the preview.
        match e.tick(t + Duration::from_millis(100), &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => assert_eq!(playing.title, "B"),
            other => panic!("expected B, got {other:?}"),
        }
    }

    #[test]
    fn plays_and_advances_through_the_playlist() {
        let dwell = DwellPolicy {
            min: Duration::from_millis(0),
            max: Duration::from_secs(30),
            min_loops: 1,
        };
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            dwell,
        );
        assert_eq!(e.catalog_len(), 2);

        let t0 = Duration::ZERO;
        let mut canvas = Canvas::new();
        let out = e.tick(t0, &mut canvas).unwrap();
        match out {
            TickOutcome::Frame {
                playing, started, ..
            } => {
                assert!(started);
                assert_eq!(playing.title, "A");
                assert_eq!(playing.ordinal, 1);
            }
            other => panic!("expected a frame, got {other:?}"),
        }
        assert_eq!(canvas.get(0, 0), Rgb::new(255, 0, 0));

        // Before the frame delay elapses, nothing happens.
        assert_eq!(e.tick(t0, &mut canvas).unwrap(), TickOutcome::Idle);

        // After it, the single-frame GIF hits EOF, min_loops is satisfied and
        // min dwell is zero, so we move to the next entry.
        let t1 = t0 + Duration::from_millis(100);
        match e.tick(t1, &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => assert_eq!(playing.title, "B"),
            other => panic!("expected B, got {other:?}"),
        }
        assert_eq!(canvas.get(0, 0), Rgb::new(0, 255, 0));
    }

    #[test]
    fn prepared_copies_play_through_the_same_engine() {
        let mut copy = Vec::new();
        crate::gifslim::recode_gif(
            &one_pixel_gif(0, 0, 255)[..],
            &mut copy,
            &crate::gifslim::PREPARED,
        )
        .unwrap();
        let dwell = DwellPolicy {
            min: Duration::ZERO,
            max: Duration::from_secs(30),
            min_loops: 1,
        };
        let mut e = engine_with(
            &[
                ("/cache/Consoles/6c/NES_A_01.gif", copy),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
            ],
            "/cache/Consoles/6c/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            dwell,
        );
        let mut canvas = Canvas::new();
        match e.tick(Duration::ZERO, &mut canvas).unwrap() {
            TickOutcome::Frame {
                playing,
                next_frame_at,
                ..
            } => {
                assert_eq!(playing.title, "A");
                assert_eq!(next_frame_at, Duration::from_millis(50));
            }
            other => panic!("expected A, got {other:?}"),
        }
        assert_eq!(canvas.get(0, 0), Rgb::new(0, 0, 255));
        // It loops and hands over exactly as the GIF path does.
        match e.tick(Duration::from_millis(100), &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => assert_eq!(playing.title, "B"),
            other => panic!("expected B, got {other:?}"),
        }
        assert_eq!(canvas.get(0, 0), Rgb::new(0, 255, 0));
    }

    #[test]
    fn short_gifs_loop_until_min_dwell() {
        let dwell = DwellPolicy {
            min: Duration::from_secs(3),
            max: Duration::from_secs(30),
            min_loops: 1,
        };
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            dwell,
        );
        let t0 = Duration::ZERO;
        let mut canvas = Canvas::new();
        e.tick(t0, &mut canvas).unwrap();
        // 1 s in: looped, but min dwell not reached -> still A.
        match e.tick(t0 + Duration::from_secs(1), &mut canvas).unwrap() {
            TickOutcome::Frame {
                playing, started, ..
            } => {
                assert_eq!(playing.title, "A");
                assert!(!started);
            }
            other => panic!("expected A again, got {other:?}"),
        }
        // Past min dwell -> B.
        match e.tick(t0 + Duration::from_secs(4), &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => assert_eq!(playing.title, "B"),
            other => panic!("expected B, got {other:?}"),
        }
    }

    /// A two-frame GIF: a red pixel at (0,0), then a green one at (1,0).
    fn two_frame_gif() -> Vec<u8> {
        let mut out = Vec::new();
        {
            let mut enc = Encoder::new(&mut out, 128, 32, &[]).unwrap();
            for (x, colour) in [(0u16, [255, 0, 0]), (1, [0, 255, 0])] {
                let mut f = Frame {
                    left: x,
                    width: 1,
                    height: 1,
                    buffer: Cow::Owned(vec![1u8]),
                    dispose: DisposalMethod::Keep,
                    delay: 5,
                    ..Default::default()
                };
                f.palette = Some([&[0, 0, 0][..], &colour[..]].concat());
                enc.write_frame(&f).unwrap();
            }
        }
        out
    }

    /// What a GIF's own Formula reads of its GIF (`NowPlaying`): the frame
    /// in its loop from 0, where the loop began and the loops so far,
    /// across loops (a rewind) and a turn that carries on.
    #[test]
    fn now_playing_says_where_the_gif_is_in_its_loop() {
        let dwell = DwellPolicy { min: Duration::from_secs(30), max: Duration::from_secs(60), min_loops: 1 };
        let mut e = engine_with(&[("/gifs/Consoles/NES_A_01.gif", two_frame_gif())], "/gifs/Consoles/NES_A_01.gif", dwell);
        let mut canvas = Canvas::new();
        let mut seen = Vec::new();
        let mut t = Duration::ZERO;
        while seen.len() < 6 {
            if let TickOutcome::Frame { playing, .. } = e.tick(t, &mut canvas).unwrap() {
                seen.push((playing.loop_frame, playing.loop_at.as_millis(), playing.laps, playing.elapsed.as_millis(), playing.delay.as_millis()));
            }
            t += Duration::from_millis(10);
        }
        assert_eq!(
            seen,
            [(0, 0, 0, 0, 50), (1, 0, 0, 50, 50), (0, 100, 1, 100, 50), (1, 100, 1, 150, 50), (0, 200, 2, 200, 50), (1, 200, 2, 250, 50)]
        );
    }

    /// Counts opens, so a loop can be shown not to open the file again.
    struct CountingSource(MemSource, std::rc::Rc<std::cell::Cell<u32>>);

    impl Source for CountingSource {
        fn open(&self, path: &str) -> io::Result<Box<dyn ReadSeek>> {
            self.1.set(self.1.get() + 1);
            self.0.open(path)
        }
    }

    #[test]
    fn looping_rewinds_instead_of_reopening() {
        let mut copy = Vec::new();
        crate::gifslim::recode_gif(&two_frame_gif()[..], &mut copy, &crate::gifslim::PREPARED)
            .unwrap();
        for (path, bytes) in [
            ("/gifs/Consoles/NES_A_01.gif", two_frame_gif()),
            ("/cache/Consoles/6c/NES_A_01.gif", copy),
        ] {
            let opens = std::rc::Rc::new(std::cell::Cell::new(0));
            let cat = catalog(path, &Filter::new());
            let sched = Scheduler::new(cat.len(), Mode::Sequential, 0);
            let src = CountingSource(
                MemSource([(path.to_string(), bytes)].into_iter().collect()),
                opens.clone(),
            );
            let dwell = DwellPolicy {
                min: Duration::from_secs(10),
                max: Duration::from_secs(30),
                min_loops: 1,
            };
            let mut e = Engine::new(Box::new(cat), sched, dwell, Box::new(src));
            let mut canvas = Canvas::new();
            // Five loops of two frames: every loop starts from a cleared
            // canvas (red only) and ends with red and green, and the frames
            // of the first loop repeat exactly.
            for i in 0..10u64 {
                let t = Duration::from_millis(50 * i);
                let TickOutcome::Frame { started, .. } = e.tick(t, &mut canvas).unwrap() else {
                    panic!("{path}: expected a frame at {t:?}");
                };
                assert_eq!(started, i == 0);
                assert_eq!(canvas.get(0, 0), Rgb::new(255, 0, 0), "{path} tick {i}");
                let second = if i % 2 == 0 {
                    Rgb::BLACK
                } else {
                    Rgb::new(0, 255, 0)
                };
                assert_eq!(canvas.get(1, 0), second, "{path} tick {i}");
            }
            assert_eq!(opens.get(), 1, "{path}: looping opened the file again");
            assert_eq!(e.now_playing().unwrap().ordinal, 1);
        }
    }

    /// Three frames of 100, 200 and 300 ms: a red, a green and a blue pixel
    /// at (0,0), so the canvas says which frame is up. One loop is 600 ms.
    fn three_frame_gif() -> Vec<u8> {
        let mut out = Vec::new();
        {
            let mut enc = Encoder::new(&mut out, 128, 32, &[]).unwrap();
            enc.set_repeat(Repeat::Infinite).unwrap();
            for (delay, colour) in [(10u16, [255, 0, 0]), (20, [0, 255, 0]), (30, [0, 0, 255])] {
                let mut f = Frame {
                    width: 1,
                    height: 1,
                    buffer: Cow::Owned(vec![1u8]),
                    dispose: DisposalMethod::Keep,
                    delay,
                    ..Default::default()
                };
                f.palette = Some([&[0, 0, 0][..], &colour[..]].concat());
                enc.write_frame(&f).unwrap();
            }
        }
        out
    }

    #[test]
    fn seek_elapsed_lands_on_the_frame_and_loop_that_cover_the_target() {
        const RED: Rgb = Rgb::new(255, 0, 0);
        const GREEN: Rgb = Rgb::new(0, 255, 0);
        const BLUE: Rgb = Rgb::new(0, 0, 255);
        let file = "/gifs/Consoles/NES_Three_01.gif";
        let mut copy = Vec::new();
        crate::gifslim::recode_gif(&three_frame_gif()[..], &mut copy, &crate::gifslim::PREPARED)
            .unwrap();
        for (path, bytes) in [
            (file, three_frame_gif()),
            ("/cache/Consoles/00/NES_Three_01.gif", copy),
        ] {
            let mut e = engine_with(&[(path, bytes)], path, DwellPolicy::default());
            let mut canvas = Canvas::new();
            let seek = |e: &mut Engine, canvas: &mut Canvas, ms| {
                e.seek_elapsed(Duration::from_millis(ms), canvas).unwrap()
            };

            // Nothing open yet: the first frame is decoded even for zero.
            let s = seek(&mut e, &mut canvas, 0);
            assert_eq!(
                (s.frames, s.elapsed, s.delay, s.reached),
                (1, Duration::ZERO, Duration::from_millis(100), true),
                "{path}"
            );
            assert_eq!(canvas.get(0, 0), RED);
            // Inside frame 2 (100..300).
            let s = seek(&mut e, &mut canvas, 150);
            assert_eq!(
                (s.frames, s.elapsed),
                (1, Duration::from_millis(100)),
                "{path}"
            );
            assert_eq!(canvas.get(0, 0), GREEN);
            // Third loop (1200..1800), frame 2 of it (1300..1500): the 8th frame.
            let s = seek(&mut e, &mut canvas, 1350);
            assert_eq!(
                (s.frames, s.elapsed, s.reached),
                (6, Duration::from_millis(1300), true),
                "{path}"
            );
            assert_eq!(canvas.get(0, 0), GREEN);
            let np = e.now_playing().unwrap();
            assert_eq!(
                (np.frame, np.elapsed, np.ordinal),
                (8, Duration::from_millis(1300), 1)
            );
            // Exactly on a boundary is the new frame; backwards decodes nothing.
            assert_eq!(
                seek(&mut e, &mut canvas, 1500).elapsed,
                Duration::from_millis(1500)
            );
            assert_eq!(canvas.get(0, 0), BLUE);
            assert_eq!(seek(&mut e, &mut canvas, 200).frames, 0);
            assert_eq!(canvas.get(0, 0), BLUE);

            // Ten minutes in is past the per-call bound: it stops after 60 s
            // of content and says so; calling again carries on from there.
            let s = seek(&mut e, &mut canvas, 600_000);
            assert!(!s.reached && s.elapsed >= Duration::from_secs(60), "{s:?}");
            let mut calls = 1;
            while !seek(&mut e, &mut canvas, 600_000).reached {
                calls += 1;
            }
            // ~598.5 s of content at <= 60 s a call: ten calls in all.
            assert_eq!(calls + 1, 10);
            // 600 s is the start of the 1001st loop: frame 3001, red.
            let np = e.now_playing().unwrap();
            assert_eq!((np.frame, np.elapsed), (3001, Duration::from_secs(600)));
            assert_eq!(canvas.get(0, 0), RED);
        }
    }

    #[test]
    fn tick_reports_the_content_position_not_the_wall_clock() {
        let path = "/gifs/Consoles/NES_Three_01.gif";
        let mut e = engine_with(&[(path, three_frame_gif())], path, DwellPolicy::default());
        let mut canvas = Canvas::new();
        // Every frame is ticked 7 ms late: wall time runs ahead, the
        // position does not.
        let mut now = Duration::ZERO;
        let mut seen = Vec::new();
        for _ in 0..5 {
            let TickOutcome::Frame {
                playing,
                next_frame_at,
                ..
            } = e.tick(now, &mut canvas).unwrap()
            else {
                panic!("expected a frame at {now:?}");
            };
            seen.push((playing.frame, playing.elapsed.as_millis()));
            now = next_frame_at + Duration::from_millis(7);
        }
        assert_eq!(seen, [(1, 0), (2, 100), (3, 300), (4, 600), (5, 700)]);
    }

    #[test]
    fn max_dwell_cuts_a_long_gif_off() {
        let dwell = DwellPolicy {
            min: Duration::from_secs(3),
            max: Duration::from_secs(5),
            min_loops: 100,
        };
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            dwell,
        );
        let t0 = Duration::ZERO;
        let mut canvas = Canvas::new();
        e.tick(t0, &mut canvas).unwrap();
        match e.tick(t0 + Duration::from_secs(6), &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => assert_eq!(playing.title, "B"),
            other => panic!("expected B, got {other:?}"),
        }
    }

    fn three_entries(dwell: DwellPolicy) -> Engine {
        engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
                ("/gifs/Consoles/NES_C_01.gif", one_pixel_gif(0, 0, 255)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif\n/gifs/Consoles/NES_C_01.gif",
            dwell,
        )
    }

    fn title_at(e: &mut Engine, t: Duration, canvas: &mut Canvas) -> String {
        match e.tick(t, canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => playing.title.into(),
            other => panic!("expected a frame at {t:?}, got {other:?}"),
        }
    }

    #[test]
    fn a_zero_weight_entry_is_never_opened() {
        let dwell = DwellPolicy {
            min: Duration::ZERO,
            max: Duration::from_secs(30),
            min_loops: 1,
        };
        let mut e = three_entries(dwell);
        let mut ov = Overrides::new();
        ov.push(
            1,
            Override {
                weight: Some(0.0),
                ..Default::default()
            },
        );
        e.set_overrides(&ov);
        let mut canvas = Canvas::new();
        let titles: Vec<String> = (0..6)
            .map(|k| title_at(&mut e, Duration::from_millis(100 * k), &mut canvas))
            .collect();
        assert_eq!(titles, ["A", "C", "A", "C", "A", "C"]);
    }

    #[test]
    fn dwell_and_loops_overrides_bend_that_entry_only() {
        let dwell = DwellPolicy {
            min: Duration::from_secs(3),
            max: Duration::from_secs(30),
            min_loops: 1,
        };
        let mut e = three_entries(dwell);
        let mut ov = Overrides::new();
        // A: exactly 2 loops (its loop is 50 ms), not 3 s.
        ov.push(
            0,
            Override {
                loops: Some(2),
                ..Default::default()
            },
        );
        // B: 10 s instead of 3.
        ov.push(
            1,
            Override {
                dwell: Some(crate::overrides::Dwell::Secs(10)),
                ..Default::default()
            },
        );
        e.set_overrides(&ov);
        let mut canvas = Canvas::new();
        let ms = Duration::from_millis;
        assert_eq!(title_at(&mut e, ms(0), &mut canvas), "A");
        assert_eq!(e.current_dwell().min_loops, 2);
        assert_eq!(
            title_at(&mut e, ms(50), &mut canvas),
            "A",
            "first loop done, one to go"
        );
        assert_eq!(
            title_at(&mut e, ms(100), &mut canvas),
            "B",
            "two loops, then on"
        );
        assert_eq!(e.current_dwell().min, Duration::from_secs(10));
        assert_eq!(
            title_at(&mut e, ms(5_100), &mut canvas),
            "B",
            "past 3 s, not past 10"
        );
        assert_eq!(title_at(&mut e, ms(10_200), &mut canvas), "C");
        assert_eq!(
            e.current_dwell().min,
            Duration::from_secs(3),
            "C is as configured"
        );
    }

    #[test]
    fn with_override_scales_raises_and_caps() {
        let base = DwellPolicy {
            min: Duration::from_secs(3),
            max: Duration::from_secs(30),
            min_loops: 1,
        };
        let twice = base.with_override(&Override {
            dwell: Some(crate::overrides::Dwell::Times(2.0)),
            ..Default::default()
        });
        assert_eq!(
            (twice.min, twice.max),
            (Duration::from_secs(6), Duration::from_secs(60))
        );
        let long = base.with_override(&Override {
            dwell: Some(crate::overrides::Dwell::Secs(45)),
            ..Default::default()
        });
        assert_eq!(
            (long.min, long.max),
            (Duration::from_secs(45), Duration::from_secs(45))
        );
        let looped = base.with_override(&Override {
            loops: Some(3),
            ..Default::default()
        });
        assert_eq!(
            (looped.min, looped.min_loops, looped.max),
            (Duration::ZERO, 3, LOOPS_MAX)
        );
        // The web preview's "forever" does not overflow.
        let forever = DwellPolicy {
            min: Duration::MAX,
            max: Duration::MAX,
            min_loops: u32::MAX,
        };
        assert_eq!(forever.with_override(&twice_ov()).max, Duration::MAX);
        // Weights change nothing here.
        let fav = Override {
            weight: Some(3.0),
            ..Default::default()
        };
        assert_eq!(base.with_override(&fav).min, base.min);
    }

    /// How a Formula's turn is timed, as a table: (what the Formula's loop
    /// is × the playlist's shortest and longest times × the entry's
    /// override × in a playlist or picked by hand) → the time it stays on
    /// screen, in ms. The engine ticks every 10 ms, so a turn ends up to a
    /// tick after its time; a hand-picked one is looked at 6 minutes on.
    #[cfg(feature = "psi")]
    mod time_on_screen {
        use super::*;
        use crate::overrides::Dwell;

        pub(super) const F: &str = "/formulas/f.psi";
        const GIF: &str = "/gifs/Consoles/NES_A_01.gif";
        /// Past this, a turn is reported as lasting "for good" (`u64::MAX`).
        const LOOK: u64 = 6 * 60_000;

        /// (what, a Formula's source or a GIF's bytes, a GIF, the dwell,
        /// how it plays, the ms wanted).
        pub(super) type Row<'a> = (&'a str, &'a [u8], bool, DwellPolicy, How, u64);

        pub(super) enum How {
            Playlist(Option<Override>),
            ByHand,
        }

        /// The ms `first` (a Formula's source, or a GIF's bytes with
        /// `gif`) stays on screen.
        pub(super) fn on_screen(first: &[u8], gif: bool, dwell: DwellPolicy, how: How) -> u64 {
            let path = if gif { "/gifs/Consoles/NES_F_01.gif" } else { F };
            let mut files = vec![(path, first.to_vec()), (GIF, one_pixel_gif(255, 0, 0))];
            if !gif {
                files.push(("/formulas/f.psb", crate::synth::psi_build(std::str::from_utf8(first).unwrap())));
            }
            let mut e = engine_with(
                &files,
                &format!("{GIF}\n{path}\n"),
                dwell,
            );
            e.set_transition(Transition::NONE);
            let mut c = Canvas::new();
            // The GIF first, then `path` from 1 s.
            let t0: u64 = 1_000;
            let mut t = 0;
            while t < t0 {
                e.tick(Duration::from_millis(t), &mut c).unwrap();
                t += 10;
            }
            match how {
                How::Playlist(ov) => {
                    if let Some(ov) = ov {
                        let mut o = Overrides::new();
                        o.push(1, ov);
                        e.set_overrides(&o);
                    }
                    e.skip();
                }
                How::ByHand => e.play_by_hand(path, Duration::from_millis(t0)).unwrap(),
            }
            // Its start: the first tick that shows it (its ordinal, as
            // the same file may come up again next).
            let mut start = None;
            loop {
                e.tick(Duration::from_millis(t), &mut c).unwrap();
                let np = e.now_playing();
                if start.is_none() {
                    start = np.as_ref().filter(|p| p.path == path).map(|p| p.ordinal);
                }
                let on = start.is_some() && np.map(|p| p.ordinal) == start;
                if t > t0 + 20 && !on {
                    return t - t0;
                }
                if t - t0 > LOOK {
                    return u64::MAX;
                }
                // A minute on, a coarser step (a turn is cut at its longest
                // within it; one picked by hand is only looked at).
                t += if t - t0 > 65_000 { 250 } else { 10 };
            }
        }

        pub(super) fn secs(s: u32) -> Option<Override> {
            Some(Override { dwell: Some(Dwell::Secs(s)), ..Override::default() })
        }
        pub(super) fn times(k: f32) -> Option<Override> {
            Some(Override { dwell: Some(Dwell::Times(k)), ..Override::default() })
        }
        pub(super) fn loops(n: u16) -> Option<Override> {
            Some(Override { loops: Some(n), ..Override::default() })
        }
    }

    #[cfg(feature = "psi")]
    #[test]
    fn a_formulas_time_on_screen() {
        use time_on_screen::*;
        let d = |min: u64, max: u64| DwellPolicy {
            min: Duration::from_secs(min),
            max: Duration::from_secs(max),
            min_loops: 1,
        };
        const FOREVER: &str = "loop forever\ngray(frac(t))";
        const L4: &str = "loop 4\ngray(frac(t/4))";
        const L04: &str = "loop 0.4\ngray(frac(t/0.4))";
        const L60: &str = "loop 60\ngray(frac(t/60))";
        const NONE: &str = "gray(frac(t/8))";
        let gif4 = frames_gif(40, 10); // 4 s
        let gif05 = frames_gif(5, 10); // 0.5 s
        const FOR_GOOD: u64 = u64::MAX;
        // (what, source, GIF, dwell, how, wanted ms)
        let rows: Vec<Row> = vec![
            ("forever", FOREVER.as_bytes(), false, d(1, 30), How::Playlist(None), 30_000),
            ("loop 4", L4.as_bytes(), false, d(1, 30), How::Playlist(None), 4_000),
            ("loop 0.4", L04.as_bytes(), false, d(1, 30), How::Playlist(None), 1_200),
            ("loop 60", L60.as_bytes(), false, d(1, 30), How::Playlist(None), 30_000),
            ("no loop line", NONE.as_bytes(), false, d(1, 30), How::Playlist(None), 8_000),
            ("forever, 5..20", FOREVER.as_bytes(), false, d(5, 20), How::Playlist(None), 20_000),
            ("loop 4, 5..20", L4.as_bytes(), false, d(5, 20), How::Playlist(None), 8_000),
            ("loop 60, 5..20", L60.as_bytes(), false, d(5, 20), How::Playlist(None), 20_000),
            ("forever dwell=10", FOREVER.as_bytes(), false, d(1, 30), How::Playlist(secs(10)), 10_000),
            ("forever dwell=45", FOREVER.as_bytes(), false, d(1, 30), How::Playlist(secs(45)), 45_000),
            ("forever dwell=2x", FOREVER.as_bytes(), false, d(1, 30), How::Playlist(times(2.0)), 60_000),
            ("forever loops=3", FOREVER.as_bytes(), false, d(1, 30), How::Playlist(loops(3)), 30_000),
            ("loop 4 dwell=10", L4.as_bytes(), false, d(1, 30), How::Playlist(secs(10)), 12_000),
            ("loop 4 loops=3", L4.as_bytes(), false, d(1, 30), How::Playlist(loops(3)), 12_000),
            ("loop 4 dwell=2x", L4.as_bytes(), false, d(1, 30), How::Playlist(times(2.0)), 8_000),
            ("loop 0.4 dwell=2x", L04.as_bytes(), false, d(1, 30), How::Playlist(times(2.0)), 2_400),
            ("GIF 4 s dwell=2x", &gif4, true, d(1, 30), How::Playlist(times(2.0)), 8_000),
            ("GIF 0.5 s dwell=2x", &gif05, true, d(1, 30), How::Playlist(times(2.0)), 2_000),
            ("loop 60 dwell=2x", L60.as_bytes(), false, d(1, 30), How::Playlist(times(2.0)), 60_000),
            ("GIF 4 s", &gif4, true, d(1, 30), How::Playlist(None), 4_000),
            ("GIF 0.5 s", &gif05, true, d(1, 30), How::Playlist(None), 1_000),
            ("by hand: forever", FOREVER.as_bytes(), false, d(1, 30), How::ByHand, FOR_GOOD),
            ("by hand: loop 4", L4.as_bytes(), false, d(1, 30), How::ByHand, FOR_GOOD),
            ("by hand: loop 60", L60.as_bytes(), false, d(1, 30), How::ByHand, FOR_GOOD),
            ("by hand: GIF 4 s", &gif4, true, d(1, 30), How::ByHand, FOR_GOOD),
            ("by hand: GIF 0.5 s", &gif05, true, d(1, 30), How::ByHand, FOR_GOOD),
        ];
        let mut bad = Vec::new();
        for (what, src, gif, dwell, how, want) in rows {
            let got = on_screen(src, gif, dwell, how);
            let show = |v: u64| if v == FOR_GOOD { "for good".to_string() } else { format!("{v} ms") };
            eprintln!("{what:>20}: {:>10}  (wanted {})", show(got), show(want));
            // Up to a tick or two late (and a 250 ms step past a minute).
            let slack = if want > 65_000 { 260 } else { 40 };
            if !(got >= want && got <= want.saturating_add(slack)) {
                bad.push(format!("{what}: {} (wanted {})", show(got), show(want)));
            }
        }
        assert!(bad.is_empty(), "{bad:#?}");
    }

    /// A playlist of one `loop forever` Formula runs on: one start, one
    /// seed, past several of its turns; a `loop 4` one alone starts again
    /// each turn as any file.
    #[cfg(feature = "psi")]
    #[test]
    fn a_lone_endless_formula_runs_on() {
        let one = |src: &str| {
            let mut e = engine_with(
                &[(time_on_screen::F, src.as_bytes().to_vec()), ("/formulas/f.psb", crate::synth::psi_build(src))],
                &format!("{}\n", time_on_screen::F),
                DwellPolicy { min: Duration::from_secs(1), max: Duration::from_secs(10), min_loops: 1 },
            );
            e.set_transition(Transition::NONE);
            let mut c = Canvas::new();
            let mut starts = std::collections::BTreeSet::new();
            let mut seeds = std::collections::BTreeSet::new();
            let mut t = 0;
            while t < 35_000 {
                e.tick(Duration::from_millis(t), &mut c).unwrap();
                if let Some(p) = e.now_playing() {
                    starts.insert(p.ordinal);
                }
                seeds.extend(e.seed());
                t += 20;
            }
            (starts.len(), seeds.len())
        };
        assert_eq!(one("loop forever\ngray(frac(t + seed))"), (1, 1), "one start, one seed over 35 s of 10 s turns");
        let (starts, _) = one("loop 4\ngray(frac(t/4))");
        assert!(starts >= 8, "a loop 4 Formula alone: a start a turn ({starts})");
    }

    fn twice_ov() -> Override {
        Override {
            dwell: Some(crate::overrides::Dwell::Times(2.0)),
            ..Default::default()
        }
    }

    #[test]
    fn favourites_are_drawn_more_often() {
        let dwell = DwellPolicy {
            min: Duration::ZERO,
            max: Duration::from_secs(30),
            min_loops: 1,
        };
        let cat = catalog(
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif\n/gifs/Consoles/NES_C_01.gif",
            &Filter::new(),
        );
        let sched = Scheduler::new(cat.len(), Mode::Shuffle, 11);
        let src = MemSource(
            [("A", (255, 0, 0)), ("B", (0, 255, 0)), ("C", (0, 0, 255))]
                .iter()
                .map(|(t, (r, g, b))| {
                    (
                        format!("/gifs/Consoles/NES_{t}_01.gif"),
                        one_pixel_gif(*r, *g, *b),
                    )
                })
                .collect(),
        );
        let mut e = Engine::new(Box::new(cat), sched, dwell, Box::new(src));
        let mut ov = Overrides::new();
        ov.push(
            2,
            Override {
                weight: Some(3.0),
                ..Default::default()
            },
        );
        e.set_overrides(&ov);
        let mut canvas = Canvas::new();
        let mut c = 0;
        for k in 0..600 {
            if title_at(&mut e, Duration::from_millis(100 * k), &mut canvas) == "C" {
                c += 1;
            }
        }
        // Expected share 3/5 = 360 of 600.
        assert!((300..420).contains(&c), "favourite drawn {c}/600");
    }

    /// Valid header and trailer, zero image frames.
    fn zero_frame_gif() -> Vec<u8> {
        let mut out = Vec::new();
        Encoder::new(&mut out, 128, 32, &[]).unwrap();
        out
    }

    #[test]
    fn a_zero_frame_gif_is_skipped_not_spun_on() {
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_Empty_01.gif", zero_frame_gif()),
                ("/gifs/Consoles/NES_Good_01.gif", one_pixel_gif(0, 255, 0)),
            ],
            "/gifs/Consoles/NES_Empty_01.gif\n/gifs/Consoles/NES_Good_01.gif",
            DwellPolicy::default(),
        );
        let mut canvas = Canvas::new();
        // The engine clock is a caller-chosen Duration; "did it spin?" is a
        // question about wall time, so that one assertion uses a real clock.
        let wall = std::time::Instant::now();
        match e.tick(Duration::ZERO, &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => assert_eq!(playing.title, "Good"),
            other => panic!("expected Good, got {other:?}"),
        }
        assert!(
            wall.elapsed() < Duration::from_secs(1),
            "engine spun on the empty GIF"
        );
    }

    #[test]
    fn a_broken_gif_is_skipped_not_fatal() {
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_Bad_01.gif", b"junk".to_vec()),
                ("/gifs/Consoles/NES_Good_01.gif", one_pixel_gif(0, 0, 255)),
            ],
            "/gifs/Consoles/NES_Bad_01.gif\n\
             /gifs/Consoles/NES_Missing_01.gif\n\
             /gifs/Consoles/NES_Good_01.gif",
            DwellPolicy::default(),
        );
        let mut canvas = Canvas::new();
        match e.tick(Duration::ZERO, &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => assert_eq!(playing.title, "Good"),
            other => panic!("expected Good, got {other:?}"),
        }
    }

    #[test]
    fn nothing_playable_is_reported_not_looped_forever() {
        let mut e = engine_with(
            &[],
            "/gifs/Consoles/NES_Missing_01.gif",
            DwellPolicy::default(),
        );
        let mut canvas = Canvas::new();
        assert_eq!(
            e.tick(Duration::ZERO, &mut canvas).unwrap(),
            TickOutcome::Exhausted
        );
    }

    #[test]
    fn skip_pause_and_resume() {
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            DwellPolicy::default(),
        );
        let t0 = Duration::ZERO;
        let mut canvas = Canvas::new();
        e.tick(t0, &mut canvas).unwrap();
        assert_eq!(e.now_playing().unwrap().title, "A");

        e.skip();
        e.tick(t0, &mut canvas).unwrap();
        assert_eq!(e.now_playing().unwrap().title, "B");

        e.pause(t0);
        assert!(e.is_paused());
        assert_eq!(
            e.tick(t0 + Duration::from_secs(60), &mut canvas).unwrap(),
            TickOutcome::Idle
        );
        // The paused minute did not count against the dwell.
        e.resume(t0 + Duration::from_secs(60));
        assert!(!e.is_paused());
        assert_eq!(e.now_playing().unwrap().title, "B");
    }

    #[test]
    fn drop_current_frees_the_file_and_the_next_tick_opens_the_next() {
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            DwellPolicy::default(),
        );
        let t0 = Duration::ZERO;
        let mut canvas = Canvas::new();
        e.tick(t0, &mut canvas).unwrap();
        assert_eq!(e.now_playing().unwrap().title, "A");
        // Night mode: paused, then the file let go of.
        e.pause(t0);
        e.drop_current(&mut canvas);
        assert!(e.now_playing().is_none());
        assert!(e.is_paused());
        assert_eq!(e.tick(t0, &mut canvas).unwrap(), TickOutcome::Idle);
        e.resume(t0 + Duration::from_secs(60));
        e.tick(t0 + Duration::from_secs(60), &mut canvas).unwrap();
        let now = e.now_playing().unwrap();
        assert_eq!((now.title.as_str(), now.ordinal), ("B", 2));
    }

    /// A full-screen one-frame GIF of one colour, so a transition changes
    /// every pixel.
    fn solid_gif(r: u8, g: u8, b: u8) -> Vec<u8> {
        let mut out = Vec::new();
        {
            let mut enc = Encoder::new(&mut out, 128, 32, &[]).unwrap();
            enc.set_repeat(Repeat::Infinite).unwrap();
            let mut f = Frame {
                width: 128,
                height: 32,
                buffer: Cow::Owned(vec![1u8; 128 * 32]),
                dispose: DisposalMethod::Keep,
                delay: 5,
                ..Default::default()
            };
            f.palette = Some(vec![0, 0, 0, r, g, b]);
            enc.write_frame(&f).unwrap();
        }
        out
    }

    fn two_solids(transition: Transition) -> Engine {
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", solid_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", solid_gif(0, 0, 255)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            DwellPolicy {
                min: Duration::from_secs(1),
                max: Duration::from_secs(30),
                min_loops: 1,
            },
        );
        e.set_transition(transition);
        e
    }

    #[test]
    fn a_fallback_under_a_running_transition_cuts_it_first() {
        use crate::compositor::Kind;
        const RED: Rgb = Rgb::new(255, 0, 0);
        const BLUE: Rgb = Rgb::new(0, 0, 255);
        let ms = Duration::from_millis;
        // B needs the gif crate from frame 0: Previous disposal.
        let mut b = Vec::new();
        {
            let mut enc = Encoder::new(&mut b, 128, 32, &[]).unwrap();
            enc.set_repeat(Repeat::Infinite).unwrap();
            for _ in 0..2 {
                let mut f = Frame {
                    width: 128,
                    height: 32,
                    buffer: Cow::Owned(vec![1u8; 128 * 32]),
                    dispose: DisposalMethod::Previous,
                    delay: 5,
                    ..Default::default()
                };
                f.palette = Some(vec![0, 0, 0, 0, 0, 255]);
                enc.write_frame(&f).unwrap();
            }
        }
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", solid_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", b),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            DwellPolicy {
                min: Duration::from_secs(1),
                max: Duration::from_secs(30),
                min_loops: 1,
            },
        );
        e.set_transition(Transition::new(Kind::Dissolve, ms(400)));
        // The gate sees every request: the transition's first, then the
        // fallback asking for the crate's bytes once the transition is over.
        static ASKED: std::sync::Mutex<Vec<usize>> = std::sync::Mutex::new(Vec::new());
        ASKED.lock().unwrap().clear();
        e.set_transition_gate(Some(|n| {
            ASKED.lock().unwrap().push(n);
            true
        }));
        let mut canvas = Canvas::new();
        e.tick(ms(0), &mut canvas).unwrap();
        assert_eq!(e.display(&canvas).get(5, 5), RED);
        // Past A's dwell: B starts under a Dissolve, and falls back at once.
        let TickOutcome::Frame {
            playing,
            transitioning,
            ..
        } = e.tick(ms(1000), &mut canvas).unwrap()
        else {
            panic!("expected B's first frame");
        };
        assert_eq!(playing.title, "B");
        assert!(
            !transitioning && !e.is_transitioning(),
            "the transition was cut first"
        );
        assert!(canvas.as_slice().iter().all(|p| *p == BLUE));
        assert_eq!(e.display(&canvas).get(5, 5), BLUE);
        let asked = ASKED.lock().unwrap().clone();
        assert_eq!(
            asked,
            vec![
                crate::compositor::BUFFER_BYTES,
                crate::player::GIF_CRATE_BYTES
            ],
            "{asked:?}"
        );
        // And it carries on with the crate.
        e.tick(ms(1100), &mut canvas).unwrap();
        assert_eq!(e.current.as_ref().unwrap().gif.kind(), "gif");
    }

    #[test]
    fn a_new_file_transitions_in_and_ends_on_its_own_frame() {
        use crate::compositor::{Kind, STEP};
        const RED: Rgb = Rgb::new(255, 0, 0);
        const BLUE: Rgb = Rgb::new(0, 0, 255);
        let ms = Duration::from_millis;
        let mut e = two_solids(Transition::new(Kind::WipeRight, ms(400)));
        let mut canvas = Canvas::new();
        // The first file after boot cuts in: nothing to transition from.
        let TickOutcome::Frame { transitioning, .. } = e.tick(ms(0), &mut canvas).unwrap() else {
            panic!("A");
        };
        assert!(!transitioning && !e.is_transitioning());
        assert_eq!(e.display(&canvas).get(5, 5), RED);
        // A loops (a rewind, not a new file): no transition.
        let TickOutcome::Frame { transitioning, .. } = e.tick(ms(50), &mut canvas).unwrap() else {
            panic!("A again");
        };
        assert!(!transitioning);
        // Past A's dwell: B starts, and the picture wipes from red to blue.
        let t0 = ms(1000);
        let mut t = t0;
        let mut steps = 0;
        loop {
            let TickOutcome::Frame {
                playing,
                started,
                next_frame_at,
                transitioning,
            } = e.tick(t, &mut canvas).unwrap()
            else {
                panic!("expected a frame at {t:?}");
            };
            assert_eq!(playing.title, "B");
            assert_eq!(started, steps == 0);
            // The decoder's canvas is B's frame throughout; never drawn on.
            assert!(canvas.as_slice().iter().all(|p| *p == BLUE));
            let shown = e.display(&canvas);
            if !transitioning {
                assert_eq!(t - t0, ms(400), "ends exactly at the duration");
                assert!(shown.as_slice().iter().all(|p| *p == BLUE));
                assert!(!e.is_transitioning());
                break;
            }
            steps += 1;
            let blue = shown.as_slice().iter().filter(|p| **p == BLUE).count();
            let red = shown.as_slice().iter().filter(|p| **p == RED).count();
            // The wipe's front moves right, never back.
            assert!(
                red + blue >= 4096 - 2 * 32,
                "{red} red {blue} blue at {:?}",
                t - t0
            );
            assert_eq!(shown.get(0, 3) == BLUE, t > t0, "{:?}", t - t0);
            // A step 20 ms on (the last at the end), or B's own next frame
            // (50 ms) when that comes within half a step of it.
            let step = (t + STEP).min(t0 + ms(400));
            let due = e.frame_due().unwrap();
            let want = if step + STEP / 2 < due { step } else { due };
            assert_eq!(next_frame_at, want, "at {:?}", t - t0);
            assert!(next_frame_at - t <= ms(30));
            t = next_frame_at;
        }
        // Every 20-30 ms: at 0, 20, 50, 70, 100, ... 370 (B's frames at 50k).
        assert_eq!(steps, 16);
        // Afterwards B's own timing again (50 ms frames, looping).
        let TickOutcome::Frame { next_frame_at, .. } = e.tick(ms(1450), &mut canvas).unwrap()
        else {
            panic!("B loops");
        };
        assert_eq!(next_frame_at, ms(1500));
    }

    /// A wake a few µs before the frame (the sleep's 1 ms tick rounding) is
    /// the frame's: decoded at it and timed from when it was due — in steady
    /// play and under a transition, where it used to run the step the frame
    /// was to carry on its own and leave the frame for the next tick.
    #[test]
    fn a_wake_just_before_the_frame_decodes_it() {
        use crate::compositor::Kind;
        let ms = Duration::from_millis;
        let early = Duration::from_micros(30);
        let mut e = two_solids(Transition::new(Kind::Dissolve, ms(400)));
        let mut canvas = Canvas::new();
        assert!(matches!(
            e.tick(ms(0), &mut canvas).unwrap(),
            TickOutcome::Frame { .. }
        ));
        assert_eq!(e.frame_due(), Some(ms(50)));
        // More than the slack early: not yet.
        assert!(matches!(
            e.tick(ms(50) - WAKE_SLACK - early, &mut canvas).unwrap(),
            TickOutcome::Idle
        ));
        // Inside it: the frame, the next one 50 ms after this one was due.
        let TickOutcome::Frame { next_frame_at, .. } = e.tick(ms(50) - early, &mut canvas).unwrap()
        else {
            panic!("A's second frame");
        };
        assert_eq!((next_frame_at, e.frame_due()), (ms(100), Some(ms(100))));

        // B comes in at 1000 with its transition: steps at 1000 and 1020,
        // and the one at 1040 is left to B's frame at 1050.
        let TickOutcome::Frame { next_frame_at, .. } = e.tick(ms(1000), &mut canvas).unwrap()
        else {
            panic!("B");
        };
        assert_eq!(next_frame_at, ms(1020));
        let TickOutcome::Frame { next_frame_at, .. } = e.tick(ms(1020), &mut canvas).unwrap()
        else {
            panic!("a step");
        };
        assert_eq!((next_frame_at, e.frame_due()), (ms(1050), Some(ms(1050))));
        // The wake for 1050 comes 30 µs early: B's frame is decoded (and
        // composited) at it, not a step without it.
        let TickOutcome::Frame {
            next_frame_at,
            transitioning,
            ..
        } = e.tick(ms(1050) - early, &mut canvas).unwrap()
        else {
            panic!("B's second frame");
        };
        assert!(transitioning);
        assert_eq!(e.frame_due(), Some(ms(1100)));
        assert_eq!(next_frame_at, ms(1050) - early + crate::compositor::STEP);
    }

    /// A wake for something else (a glow step, a formula look's frame)
    /// between a transition's steps does not run a step the file's next
    /// frame is to carry: that step's work would make the frame late.
    #[test]
    fn a_wake_between_steps_leaves_the_frames_step_to_the_frame() {
        use crate::compositor::Kind;
        let ms = Duration::from_millis;
        let mut e = two_solids(Transition::new(Kind::Dissolve, ms(400)));
        let mut canvas = Canvas::new();
        e.tick(ms(0), &mut canvas).unwrap();
        // B at 1000 (frames every 50 ms): steps at 1000 and 1020; the one
        // due at 1040 is within half a step of B's frame at 1050.
        e.tick(ms(1000), &mut canvas).unwrap();
        let TickOutcome::Frame { next_frame_at, .. } = e.tick(ms(1020), &mut canvas).unwrap()
        else {
            panic!("a step");
        };
        assert_eq!(next_frame_at, ms(1050));
        let before = e.display(&canvas).as_slice().to_vec();
        e.display_mut(&mut canvas).dirty_mut().clear();
        // A wake at 1042 and at 1048: nothing to show, nothing composited.
        for t in [1042, 1048] {
            assert!(
                matches!(e.tick(ms(t), &mut canvas).unwrap(), TickOutcome::Idle),
                "at {t}"
            );
        }
        assert!(e.display(&canvas).as_slice() == before.as_slice());
        assert!(e.display(&canvas).dirty().is_clean());
        // B's frame carries it.
        let TickOutcome::Frame { transitioning, .. } = e.tick(ms(1050), &mut canvas).unwrap()
        else {
            panic!("B's frame");
        };
        assert!(transitioning);
        assert!(e.display(&canvas).as_slice() != before.as_slice());
        // A step that is its own (20 ms on, B's next frame 30 ms after it)
        // still runs at a wake on time.
        assert!(matches!(
            e.tick(ms(1070), &mut canvas).unwrap(),
            TickOutcome::Frame { .. }
        ));
    }

    /// A one-frame solid GIF whose frame is `cs` hundredths of a second.
    fn solid_gif_every(r: u8, g: u8, b: u8, cs: u16) -> Vec<u8> {
        let mut out = Vec::new();
        {
            let mut enc = Encoder::new(&mut out, 128, 32, &[]).unwrap();
            enc.set_repeat(Repeat::Infinite).unwrap();
            let mut f = Frame {
                width: 128,
                height: 32,
                buffer: Cow::Owned(vec![1u8; 128 * 32]),
                dispose: DisposalMethod::Keep,
                delay: cs,
                ..Default::default()
            };
            f.palette = Some(vec![0, 0, 0, r, g, b]);
            enc.write_frame(&f).unwrap();
        }
        out
    }

    /// The firmware's loop with something (a glow) waking it every 1 ms,
    /// through a Dissolve 400 into a file with `delay` frames, from the
    /// tick B started at (`t0`, already ticked): an Idle tick changes
    /// nothing on display, steps are at most 30 ms apart, the transition
    /// ends 400-410 ms in, and with 20 ms frames every step is a frame's.
    fn tick_through_a_dissolve(e: &mut Engine, canvas: &mut Canvas, t0: Duration, delay: u32) {
        let ms = Duration::from_millis;
        e.display_mut(canvas).dirty_mut().clear();
        let mut last = t0;
        let mut t = t0;
        loop {
            t += ms(1);
            assert!(t < t0 + ms(600), "{delay} ms: the transition never ended");
            let before = e.display(canvas).as_slice().to_vec();
            let due = e.frame_due();
            match e.tick(t, canvas).unwrap() {
                TickOutcome::Idle => {
                    let shown = e.display(canvas);
                    assert!(
                        shown.as_slice() == before.as_slice() && shown.dirty().is_clean(),
                        "{delay} ms: an Idle tick at {:?} changed the picture",
                        t - t0
                    );
                }
                TickOutcome::Frame { transitioning, .. } => {
                    assert!(
                        t - last <= ms(30),
                        "{delay} ms: {:?} between steps at {:?}",
                        t - last,
                        t - t0
                    );
                    last = t;
                    if !transitioning {
                        assert!(
                            (ms(400)..=ms(410)).contains(&(t - t0)),
                            "{delay} ms: ended {:?} in",
                            t - t0
                        );
                        return;
                    }
                    // A step without a frame only when the frame is more
                    // than half a step away (at 30 ms frames, the step 20 ms
                    // after one is exactly half a step before the next:
                    // carried by it). So at 20 ms, every step is a frame's.
                    if e.frame_due() == due {
                        let left = due.unwrap() - t;
                        assert!(
                            delay != 20 && left > STEP / 2,
                            "{delay} ms: a step at {:?} without a frame, the frame {left:?} on",
                            t - t0
                        );
                    }
                    // The blit.
                    e.display_mut(canvas).dirty_mut().clear();
                }
                other => panic!("{delay} ms: {other:?}"),
            }
        }
    }

    /// Ticks every 1 ms (a glow's wakes) through dissolves into files with
    /// 20, 30 and 50 ms frames, and into a 10 ms live effect. 30 ms pins
    /// the boundary: the step 20 ms after a frame is exactly half a step
    /// before the next (`step + 10 == due`), so the frame carries it.
    #[test]
    fn a_dissolve_under_1_ms_wakes_steps_on_its_cadence_and_ends_on_time() {
        use crate::compositor::Kind;
        let ms = Duration::from_millis;
        let dissolve = Transition::new(Kind::Dissolve, ms(400));
        for delay in [20u32, 30, 50] {
            let mut e = engine_with(
                &[
                    ("/gifs/Consoles/NES_A_01.gif", solid_gif(255, 0, 0)),
                    (
                        "/gifs/Consoles/NES_B_01.gif",
                        solid_gif_every(0, 0, 255, (delay / 10) as u16),
                    ),
                ],
                "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
                DwellPolicy {
                    min: Duration::from_secs(1),
                    max: Duration::from_secs(30),
                    min_loops: 1,
                },
            );
            e.set_transition(dissolve);
            let mut canvas = Canvas::new();
            let mut t = ms(0);
            let t0 = loop {
                if let TickOutcome::Frame {
                    playing, started, ..
                } = e.tick(t, &mut canvas).unwrap()
                {
                    if started && playing.title == "B" {
                        break t;
                    }
                }
                t += ms(1);
                assert!(t < ms(3000), "B never started");
            };
            assert!(e.is_transitioning());
            tick_through_a_dissolve(&mut e, &mut canvas, t0, delay);
        }
        // A formula at 100 fps.
        #[cfg(feature = "psi")]
        {
            let mut e = two_solids(dissolve);
            let mut canvas = Canvas::new();
            e.tick(ms(0), &mut canvas).unwrap();
            e.tick(ms(50), &mut canvas).unwrap();
            let f = crate::fx_psi::path("loop 2.4\nfps 100\ngray(frac(x + t/2.4))", "");
            e.play_now(&f, ms(60)).unwrap();
            let TickOutcome::Frame { started, .. } = e.tick(ms(60), &mut canvas).unwrap() else {
                panic!("the formula");
            };
            assert!(started && e.is_transitioning());
            assert_eq!(e.frame_due(), Some(ms(70)), "10 ms frames");
            tick_through_a_dissolve(&mut e, &mut canvas, ms(60), 10);
        }
    }

    /// The firmware's pause: paused, then the file let go of (its decoder's
    /// heap lent out). Resuming opens the next entry, transitioning from the
    /// frame the canvas still holds — the paused file does not carry on.
    #[test]
    fn a_pause_that_drops_the_file_resumes_into_the_next_with_a_transition() {
        use crate::compositor::Kind;
        const RED: Rgb = Rgb::new(255, 0, 0);
        let ms = Duration::from_millis;
        let mut e = two_solids(Transition::new(Kind::Dissolve, ms(200)));
        let mut canvas = Canvas::new();
        e.tick(ms(0), &mut canvas).unwrap();
        assert_eq!(e.now_playing().unwrap().title, "A");
        e.pause(ms(10));
        e.drop_current(&mut canvas);
        assert!(e.now_playing().is_none());
        assert_eq!(e.tick(ms(5_000), &mut canvas).unwrap(), TickOutcome::Idle);
        // The canvas (and so the panel) still shows A's frame.
        assert!(canvas.as_slice().iter().all(|p| *p == RED));
        e.resume(ms(60_000));
        let TickOutcome::Frame {
            playing,
            started,
            transitioning,
            ..
        } = e.tick(ms(60_000), &mut canvas).unwrap()
        else {
            panic!("B");
        };
        assert_eq!(playing.title, "B");
        assert!(started && transitioning && e.is_transitioning());
        assert_eq!(e.display(&canvas).get(0, 0), RED, "from A's frame");
    }

    #[test]
    fn carry_over_skip_mid_transition_pause_and_none() {
        use crate::compositor::Kind;
        let ms = Duration::from_millis;
        // A replacement engine whose canvas already shows something.
        let mut e = two_solids(Transition::new(Kind::Dissolve, ms(200)));
        let mut canvas = Canvas::new();
        canvas.fill(Rgb::new(9, 9, 9));
        e.carry_over();
        let TickOutcome::Frame { transitioning, .. } = e.tick(ms(0), &mut canvas).unwrap() else {
            panic!("A");
        };
        assert!(
            transitioning,
            "the first file transitions from the carried-over picture"
        );
        assert_eq!(e.display(&canvas).get(0, 0), Rgb::new(9, 9, 9));
        // Paused halfway for a minute: nothing moves, and it resumes where it was.
        e.tick(ms(100), &mut canvas).unwrap();
        let half = e.display(&canvas).clone();
        e.pause(ms(100));
        assert_eq!(e.tick(ms(30_000), &mut canvas).unwrap(), TickOutcome::Idle);
        e.resume(ms(60_100));
        let TickOutcome::Frame { transitioning, .. } = e.tick(ms(60_150), &mut canvas).unwrap()
        else {
            panic!("resumed");
        };
        assert!(transitioning);
        let later = e.display(&canvas).clone();
        let moved = later
            .as_slice()
            .iter()
            .zip(half.as_slice())
            .filter(|(a, b)| a != b)
            .count();
        assert!(
            (600..2000).contains(&moved),
            "{moved} px moved in 50 ms of a 200 ms dissolve"
        );
        // Skip halfway: B starts from the half-dissolved picture.
        e.skip();
        e.tick(ms(60_160), &mut canvas).unwrap();
        assert!(e.is_transitioning());
        assert_eq!(e.display(&canvas), &later);
        // finish_transition hands the canvas back with what the panel owes.
        canvas.dirty_mut().clear();
        e.finish_transition(&mut canvas);
        assert!(!e.is_transitioning());
        assert!(canvas.dirty().count() > 2000);
        assert_eq!(e.display(&canvas), &canvas);

        // None: straight cuts, no extra frames.
        let mut e = two_solids(Transition::NONE);
        let mut canvas = Canvas::new();
        e.tick(ms(0), &mut canvas).unwrap();
        let TickOutcome::Frame {
            playing,
            transitioning,
            next_frame_at,
            ..
        } = e.tick(ms(1000), &mut canvas).unwrap()
        else {
            panic!("B");
        };
        assert_eq!((playing.title.as_str(), transitioning), ("B", false));
        assert_eq!(next_frame_at, ms(1050));
        assert_eq!(e.display(&canvas).get(0, 0), Rgb::new(0, 0, 255));
    }

    #[test]
    fn a_seek_starts_the_transition_and_step_transition_runs_it() {
        use crate::compositor::Kind;
        let ms = Duration::from_millis;
        let path = "/gifs/Consoles/NES_Three_01.gif";
        let mut e = engine_with(&[(path, three_frame_gif())], path, DwellPolicy::default());
        e.set_transition(Transition::new(Kind::Fade, ms(100)));
        e.carry_over();
        let mut canvas = Canvas::new();
        canvas.fill(Rgb::new(200, 200, 200));
        e.seek_elapsed(ms(150), &mut canvas).unwrap();
        assert!(e.is_transitioning());
        // Not shown yet: its clock starts at the first step.
        assert!(e.step_transition(ms(5000), &mut canvas));
        assert_eq!(e.display(&canvas).get(9, 9), Rgb::new(200, 200, 200));
        assert!(!e.step_transition(ms(5010), &mut canvas), "not due");
        assert!(e.step_transition(ms(5025), &mut canvas));
        assert!(e.step_transition(ms(5050), &mut canvas));
        assert_eq!(e.display(&canvas).get(9, 9), Rgb::BLACK, "the dip");
        assert!(e.step_transition(ms(5090), &mut canvas));
        assert!(e.is_transitioning());
        assert!(e.step_transition(ms(5100), &mut canvas));
        assert!(!e.is_transitioning());
        assert_eq!(e.display(&canvas).get(0, 0), Rgb::new(0, 255, 0));
    }

    const MANIFEST: &str = "/gifs/Consoles/SNES_Plok_08.gif\n\
                            \n\
                            /gifs/Arcade/ARCADE_Pac-Man_01.gif\r\n\
                            /gifs/Consoles/MD_Sonic3_spritefox11.gif\n";

    #[test]
    fn file_catalog_indexes_and_reads_back() {
        let mut cat = catalog(MANIFEST, &Filter::new());
        assert_eq!(cat.len(), 3);
        assert_eq!(cat.offsets().len(), 3);
        assert_eq!(cat.entry(0).unwrap().title, "Plok");
        assert_eq!(cat.entry(2).unwrap().title, "Sonic3");
        // Out of order and repeated: the reader is seeked, not consumed.
        assert_eq!(cat.entry(1).unwrap().platform.as_deref(), Some("ARCADE"));
        assert_eq!(
            cat.entry(0).unwrap().path,
            "/gifs/Consoles/SNES_Plok_08.gif"
        );
        assert!(cat.entry(3).is_err());
    }

    #[test]
    fn file_catalog_applies_the_filter_and_reports_the_pass() {
        let filter = Filter::new().platforms(["SNES", "MD"]);
        let (mut total, mut kept) = (0usize, 0usize);
        let mut cat = FileCatalog::build_with(
            Cursor::new(MANIFEST.as_bytes().to_vec()),
            &filter,
            |_, matched| {
                total += 1;
                kept += usize::from(matched);
            },
        )
        .unwrap();
        assert_eq!((total, kept), (3, 2));
        assert_eq!(cat.len(), 2);
        assert_eq!(cat.entry(0).unwrap().title, "Plok");
        assert_eq!(cat.entry(1).unwrap().title, "Sonic3");
    }

    #[test]
    fn reset_reseeds_without_touching_the_catalog() {
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            DwellPolicy::default(),
        );
        let t0 = Duration::ZERO;
        let mut canvas = Canvas::new();
        e.tick(t0, &mut canvas).unwrap();
        e.skip();
        e.tick(t0, &mut canvas).unwrap();
        assert_eq!(e.now_playing().unwrap().title, "B");

        e.reset(0);
        assert!(e.now_playing().is_none());
        assert_eq!(e.catalog_len(), 2);
        // Sequential + rewound cursor: back to the top of the playlist.
        e.tick(t0, &mut canvas).unwrap();
        assert_eq!(e.now_playing().unwrap().title, "A");
    }

    #[test]
    fn virtual_files_play_without_the_source() {
        let dwell = DwellPolicy {
            min: Duration::from_secs(3),
            max: Duration::from_secs(30),
            min_loops: 1,
        };
        let mut e = engine_with(
            &[("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0))],
            "/gifs/Consoles/NES_A_01.gif",
            dwell,
        );
        let mut canvas = Canvas::new();
        e.tick(Duration::ZERO, &mut canvas).unwrap();
        let once = Override {
            loops: Some(1),
            ..Override::default()
        };
        let card = synth::card_path("Sonic the Hedgehog 3", "Mega Drive");
        e.play_now_with(&card, Duration::from_millis(10), Some(once))
            .unwrap();
        let TickOutcome::Frame { playing, .. } =
            e.tick(Duration::from_millis(10), &mut canvas).unwrap()
        else {
            panic!("expected the card");
        };
        assert_eq!(playing.title, "Sonic the Hedgehog 3");
        assert_eq!(playing.path, card);
        // `loops=1`: one pass of its 3 s frame, then the playlist (not the
        // configured 3 s minimum *after* it).
        let t = Duration::from_millis(10) + synth::CARD_DWELL;
        match e.tick(t, &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => assert_eq!(playing.title, "A"),
            other => panic!("expected A, got {other:?}"),
        }
        // The power-on effect: 35 frames, then the playlist.
        e.play_now_with(synth::POWER_ON, t, Some(once)).unwrap();
        let mut frames = 0;
        let mut now = t;
        loop {
            match e.tick(now, &mut canvas).unwrap() {
                TickOutcome::Frame { playing, .. } if playing.path == synth::POWER_ON => {
                    frames += 1
                }
                TickOutcome::Frame { .. } => break,
                _ => {}
            }
            now += Duration::from_millis(5);
        }
        assert_eq!(frames, synth::POWER_ON_FRAMES);
        assert!(now - t >= Duration::from_millis(700) && now - t < Duration::from_millis(760));
    }

    #[test]
    fn hold_keeps_the_last_frame_until_released_or_replaced() {
        let dwell = DwellPolicy {
            min: Duration::ZERO,
            max: Duration::from_secs(30),
            min_loops: 1,
        };
        let mut e = engine_with(
            &[
                ("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0)),
                ("/gifs/Consoles/NES_B_01.gif", one_pixel_gif(0, 255, 0)),
            ],
            "/gifs/Consoles/NES_A_01.gif\n/gifs/Consoles/NES_B_01.gif",
            dwell,
        );
        let mut canvas = Canvas::new();
        e.set_hold(true);
        e.tick(Duration::ZERO, &mut canvas).unwrap();
        assert_eq!(e.now_playing().unwrap().title, "A");
        assert!(!e.is_waiting());
        // A's 50 ms loop is its whole dwell: held, not B.
        for ms in [50, 60, 500, 5_000] {
            assert_eq!(
                e.tick(Duration::from_millis(ms), &mut canvas).unwrap(),
                TickOutcome::Idle
            );
            assert!(e.is_waiting());
            assert_eq!(e.now_playing().unwrap().title, "A");
        }
        assert_eq!(canvas.get(0, 0), Rgb::new(255, 0, 0));
        // Replaced: the next file plays, and is held in its turn.
        let once = Override {
            loops: Some(1),
            ..Override::default()
        };
        e.play_now_with(synth::POWER_ON, Duration::from_millis(5_000), Some(once))
            .unwrap();
        assert!(!e.is_waiting());
        let mut now = Duration::from_millis(5_000);
        while !e.is_waiting() {
            e.tick(now, &mut canvas).unwrap();
            now += Duration::from_millis(20);
            assert!(now < Duration::from_secs(10));
        }
        assert_eq!(e.now_playing().unwrap().path, synth::POWER_ON);
        // Released: the scheduler moves on (to B: A's turn was used).
        e.set_hold(false);
        match e.tick(now, &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => assert_eq!(playing.title, "B"),
            other => panic!("expected B, got {other:?}"),
        }
        // The hard cap holds too.
        e.set_hold(true);
        let mut e2 = engine_with(
            &[("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0))],
            "/gifs/Consoles/NES_A_01.gif",
            DwellPolicy {
                min: Duration::from_secs(60),
                max: Duration::from_secs(1),
                min_loops: 1,
            },
        );
        e2.set_hold(true);
        e2.tick(Duration::ZERO, &mut canvas).unwrap();
        e2.tick(Duration::from_millis(1_100), &mut canvas).unwrap();
        assert!(e2.is_waiting());
    }

    /// A source with prepared copies: `open_ahead` hands out a path's copy
    /// (keyed by its GIF path), `open` the GIF itself; both counted.
    struct CopySource {
        gifs: HashMap<String, Vec<u8>>,
        copies: HashMap<String, Vec<u8>>,
        opens: std::rc::Rc<std::cell::Cell<u32>>,
        adopted: std::rc::Rc<std::cell::Cell<u32>>,
    }

    impl Source for CopySource {
        fn open(&self, path: &str) -> io::Result<Box<dyn ReadSeek>> {
            self.opens.set(self.opens.get() + 1);
            let bytes = self.copies.get(path).or_else(|| self.gifs.get(path));
            match bytes {
                Some(b) => Ok(Box::new(Cursor::new(b.clone()))),
                None => Err(io::Error::new(io::ErrorKind::NotFound, path.to_string())),
            }
        }

        fn open_ahead(&self, path: &str) -> io::Result<Option<Box<dyn ReadSeek>>> {
            if let Some(b) = self.copies.get(path) {
                return Ok(Some(Box::new(Cursor::new(b.clone()))));
            }
            if self.gifs.contains_key(path) {
                Ok(None)
            } else {
                Err(io::Error::new(io::ErrorKind::NotFound, path.to_string()))
            }
        }

        fn adopt(&self, _path: &str) {
            self.adopted.set(self.adopted.get() + 1);
        }
    }

    fn prepared(gif: &[u8]) -> Vec<u8> {
        let mut copy = Vec::new();
        crate::gifslim::recode_gif(gif, &mut copy, &crate::gifslim::PREPARED).unwrap();
        copy
    }

    struct AheadRig {
        e: Engine,
        opens: std::rc::Rc<std::cell::Cell<u32>>,
        adopted: std::rc::Rc<std::cell::Cell<u32>>,
    }

    const A: &str = "/gifs/Consoles/NES_A_01.gif";
    const B: &str = "/gifs/Consoles/NES_B_01.gif";
    const C: &str = "/gifs/Consoles/NES_C_01.gif";

    /// A, B, C in order (1.25 s minimum dwell, one-frame 50 ms GIFs), each
    /// with a prepared copy unless named in `originals`, none in `missing`.
    /// [`start_a`] plays A's first loop, after which its turn's end
    /// (1.25 s) is known and the steps ahead are due from 1 s (a loop
    /// before, at least [`AHEAD_LEAD_MIN`]).
    fn ahead_rig(originals: &[&str], missing: &[&str]) -> AheadRig {
        let (gifs, copies) = ahead_files(originals, missing);
        ahead_rig_with(gifs, copies)
    }

    type Files = HashMap<String, Vec<u8>>;

    /// [`ahead_rig`]'s GIFs and copies, for a test to change a file's bytes.
    fn ahead_files(originals: &[&str], missing: &[&str]) -> (Files, Files) {
        let mut gifs = HashMap::new();
        let mut copies = HashMap::new();
        for (path, rgb) in [(A, (255, 0, 0)), (B, (0, 255, 0)), (C, (0, 0, 255))] {
            if missing.contains(&path) {
                continue;
            }
            let gif = solid_gif(rgb.0, rgb.1, rgb.2);
            if !originals.contains(&path) {
                copies.insert(path.to_string(), prepared(&gif));
            }
            gifs.insert(path.to_string(), gif);
        }
        (gifs, copies)
    }

    fn ahead_rig_with(gifs: Files, copies: Files) -> AheadRig {
        let opens = std::rc::Rc::new(std::cell::Cell::new(0));
        let adopted = std::rc::Rc::new(std::cell::Cell::new(0));
        let src = CopySource {
            gifs,
            copies,
            opens: opens.clone(),
            adopted: adopted.clone(),
        };
        let manifest = format!("{A}\n{B}\n{C}\n");
        let cat = catalog(&manifest, &Filter::new());
        let sched = Scheduler::new(cat.len(), Mode::Sequential, 0);
        let e = Engine::new(
            Box::new(cat),
            sched,
            DwellPolicy {
                min: Duration::from_millis(1250),
                max: Duration::from_secs(30),
                min_loops: 1,
            },
            Box::new(src),
        );
        // Cuts: a transition would hold the steps off until it ends.
        let mut e = e;
        e.set_transition(Transition::NONE);
        AheadRig { e, opens, adopted }
    }

    /// Every step ahead that is due at `now`, and what each did.
    fn run_ahead(e: &mut Engine, now: Duration) -> Vec<AheadOutcome> {
        let mut done = Vec::new();
        while e.ahead_due(now).is_some() {
            done.push(e.ahead_step().expect("a due step does something"));
        }
        done
    }

    /// A's first frame at 0 and its first loop's end at 50 ms (its turn's
    /// end known from then).
    fn start_a(e: &mut Engine, canvas: &mut Canvas) -> NowPlaying {
        let a = started(e, Duration::ZERO, canvas);
        assert!(matches!(
            e.tick(Duration::from_millis(50), canvas).unwrap(),
            TickOutcome::Frame { started: false, .. }
        ));
        a
    }

    fn started(e: &mut Engine, t: Duration, canvas: &mut Canvas) -> NowPlaying {
        match e.tick(t, canvas).unwrap() {
            TickOutcome::Frame {
                playing,
                started: true,
                ..
            } => playing,
            other => panic!("expected a new file at {t:?}, got {other:?}"),
        }
    }

    #[test]
    fn the_quiet_window_ends_where_the_next_file_is_opened_ahead() {
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        // Nothing playing yet: not quiet.
        assert_eq!(r.e.quiet_for(ms(0)), Duration::ZERO);
        assert_eq!(start_a(&mut r.e, &mut canvas).path, A);
        r.e.tick(ms(100), &mut canvas).unwrap();
        // A's turn ends at 1.25 s (its loop is 50 ms), the lead is
        // AHEAD_LEAD_MIN: quiet until 1 s, as ahead_due.
        assert_eq!(r.e.quiet_for(ms(200)), ms(800));
        assert_eq!(r.e.ahead_due(ms(999)), None);
        assert_eq!(r.e.quiet_for(ms(1000)), Duration::ZERO);
        assert!(r.e.ahead_due(ms(1000)).is_some());
        r.e.skip();
        assert_eq!(r.e.quiet_for(ms(200)), Duration::ZERO);
    }

    #[test]
    fn the_next_copy_is_opened_ahead_in_steps_and_plays_without_an_open() {
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        assert_eq!(start_a(&mut r.e, &mut canvas).path, A);
        assert_eq!(r.opens.get(), 1);
        // Too early: more than the lead before A's turn ends (1.25 s).
        assert_eq!(r.e.ahead_due(ms(500)), None);
        assert_eq!(r.e.ahead_due(ms(1000)), Some(AheadStage::Pick));
        assert_eq!(r.e.ahead_step(), Some(AheadOutcome::Picked));
        assert_eq!(r.e.ahead_path(), Some((B, false)));
        assert_eq!(r.e.ahead_due(ms(1000)), Some(AheadStage::Open));
        assert_eq!(r.e.ahead_step(), Some(AheadOutcome::Opened));
        assert_eq!(r.e.ahead_due(ms(1000)), Some(AheadStage::Parse));
        assert_eq!(r.e.ahead_step(), Some(AheadOutcome::Ready));
        assert_eq!(r.e.ahead_path(), Some((B, true)));
        assert_eq!(r.e.ahead_due(ms(1000)), None);
        assert_eq!(r.e.ahead_step(), None);
        // A plays on (loops) meanwhile.
        assert!(matches!(
            r.e.tick(ms(1050), &mut canvas).unwrap(),
            TickOutcome::Frame { started: false, .. }
        ));
        // Its turn over, B starts: no open, no catalog lookup — adopted.
        let b = started(&mut r.e, ms(3000), &mut canvas);
        assert_eq!((b.path.as_str(), b.title.as_str(), b.index), (B, "B", 1));
        assert_eq!(canvas.get(0, 0), Rgb::new(0, 255, 0));
        assert_eq!((r.opens.get(), r.adopted.get()), (1, 1));
        assert!(r.e.started_ahead());
        let st = r.e.ahead_stats();
        assert_eq!((st.ready, st.used, st.dropped, st.picks_used), (1, 1, 0, 1));
        // And the order carries on: C is next, once B's first loop has
        // told when its turn ends.
        assert_eq!(run_ahead(&mut r.e, ms(4000)).len(), 0);
        r.e.tick(ms(3050), &mut canvas).unwrap();
        assert_eq!(run_ahead(&mut r.e, ms(4050)).len(), 3);
        assert_eq!(r.e.ahead_path(), Some((C, true)));
    }

    #[test]
    fn an_original_keeps_only_the_pick_and_opens_at_its_turn() {
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[B], &[]);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        assert_eq!(
            run_ahead(&mut r.e, ms(1000)),
            vec![AheadOutcome::Picked, AheadOutcome::Cold]
        );
        assert_eq!(r.e.ahead_path(), Some((B, false)));
        let b = started(&mut r.e, ms(3000), &mut canvas);
        assert_eq!(b.path, B);
        assert!(!r.e.started_ahead());
        assert_eq!((r.opens.get(), r.adopted.get()), (2, 0));
        assert_eq!(r.e.ahead_stats().picks_used, 1);
        assert_eq!(r.e.ahead_stats().ready, 0);
    }

    #[test]
    fn a_copy_that_is_not_a_prepared_copy_is_not_held() {
        // The "copy" is the original GIF: gifslim would play it at cap 12,
        // whose 12 KB of tables are never held beside the playing decoder.
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        // Replace B's copy with the original's bytes.
        let gif = solid_gif(0, 255, 0);
        let mut copies = HashMap::new();
        copies.insert(B.to_string(), gif.clone());
        let mut gifs = HashMap::new();
        gifs.insert(A.to_string(), solid_gif(255, 0, 0));
        gifs.insert(B.to_string(), gif);
        let manifest = format!("{A}\n{B}\n");
        let cat = catalog(&manifest, &Filter::new());
        r.e = Engine::new(
            Box::new(cat),
            Scheduler::new(2, Mode::Sequential, 0),
            DwellPolicy::default(),
            Box::new(CopySource {
                gifs,
                copies,
                opens: r.opens.clone(),
                adopted: r.adopted.clone(),
            }),
        );
        start_a(&mut r.e, &mut canvas);
        assert_eq!(
            run_ahead(&mut r.e, ms(1000)),
            vec![
                AheadOutcome::Picked,
                AheadOutcome::Opened,
                AheadOutcome::Cold
            ]
        );
        assert_eq!(r.e.ahead_path(), Some((B, false)));
        assert_eq!(started(&mut r.e, ms(3000), &mut canvas).path, B);
        assert!(!r.e.started_ahead());
    }

    #[test]
    fn an_original_is_held_ahead_when_the_caller_allows_cap_12() {
        // As above, but the caller has the heap for an original's decoder
        // (the firmware opened it through the FAT index).
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        let gif = solid_gif(0, 255, 0);
        let mut copies = HashMap::new();
        copies.insert(B.to_string(), gif.clone());
        let mut gifs = HashMap::new();
        gifs.insert(A.to_string(), solid_gif(255, 0, 0));
        gifs.insert(B.to_string(), gif);
        let manifest = format!("{A}\n{B}\n");
        let cat = catalog(&manifest, &Filter::new());
        r.e = Engine::new(
            Box::new(cat),
            Scheduler::new(2, Mode::Sequential, 0),
            DwellPolicy::default(),
            Box::new(CopySource {
                gifs,
                copies,
                opens: r.opens.clone(),
                adopted: r.adopted.clone(),
            }),
        );
        r.e.set_ahead_wide(true);
        start_a(&mut r.e, &mut canvas);
        assert_eq!(
            run_ahead(&mut r.e, ms(1000)),
            vec![AheadOutcome::Picked, AheadOutcome::Opened, AheadOutcome::Ready]
        );
        assert_eq!(r.e.ahead_path(), Some((B, true)));
        assert_eq!(started(&mut r.e, ms(3000), &mut canvas).path, B);
        assert!(r.e.started_ahead());
    }

    #[test]
    fn a_skip_plays_the_ready_file_at_once() {
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        run_ahead(&mut r.e, ms(1000));
        r.e.skip();
        // Nothing more ahead while a skip is pending.
        assert_eq!(r.e.ahead_due(ms(1001)), None);
        let b = started(&mut r.e, ms(1001), &mut canvas);
        assert_eq!(b.path, B);
        assert!(r.e.started_ahead());
        assert_eq!(r.opens.get(), 1);
    }

    #[test]
    fn drop_ahead_gives_the_pick_back_and_new_weights_redraw_it() {
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        run_ahead(&mut r.e, ms(1000));
        // Given back: the same entry is drawn again (a sequential order
        // loses nothing).
        r.e.drop_ahead();
        assert_eq!(r.e.ahead_path(), None);
        assert_eq!(r.e.ahead_stats().dropped, 1);
        assert_eq!(run_ahead(&mut r.e, ms(1100)).len(), 3);
        assert_eq!(r.e.ahead_path(), Some((B, true)));
        // Overrides that give B no weight: the pick is redrawn under them.
        let mut ov = Overrides::default();
        ov.push(
            1,
            Override {
                weight: Some(0.0),
                ..Override::default()
            },
        );
        r.e.set_overrides(&ov);
        assert_eq!(r.e.ahead_path(), None);
        assert_eq!(r.e.ahead_stats().dropped, 2);
        run_ahead(&mut r.e, ms(1200));
        assert_eq!(r.e.ahead_path(), Some((C, true)));
        assert_eq!(started(&mut r.e, ms(3000), &mut canvas).path, C);
        assert!(r.e.started_ahead());
    }

    #[test]
    fn play_now_and_drop_current_let_the_copy_go_but_keep_the_pick() {
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        run_ahead(&mut r.e, ms(1000));
        r.e.play_now(C, ms(1100)).unwrap();
        assert_eq!(r.e.ahead_path(), Some((B, false)));
        assert_eq!(r.e.ahead_stats().dropped, 1);
        assert_eq!(started(&mut r.e, ms(1100), &mut canvas).path, C);
        r.e.tick(ms(1150), &mut canvas).unwrap();
        // C's turn may open B again; after C, B (the pick) plays.
        assert_eq!(
            run_ahead(&mut r.e, ms(2200)),
            vec![AheadOutcome::Opened, AheadOutcome::Ready]
        );
        r.e.drop_current(&mut canvas);
        assert_eq!(r.e.ahead_path(), Some((B, false)));
        assert_eq!(r.e.ahead_due(ms(2300)), None);
        let b = started(&mut r.e, ms(2300), &mut canvas);
        assert_eq!(b.path, B);
        assert!(!r.e.started_ahead());
        assert_eq!(r.e.ahead_stats().dropped, 2);
        assert_eq!(r.e.ahead_stats().used, 0);
    }

    #[test]
    fn release_keeps_the_pick_and_stops_for_the_turn() {
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        assert_eq!(r.e.ahead_step(), Some(AheadOutcome::Picked));
        assert_eq!(r.e.ahead_step(), Some(AheadOutcome::Opened));
        r.e.release_ahead_file();
        assert_eq!(r.e.ahead_path(), Some((B, false)));
        assert_eq!(r.e.ahead_due(ms(1500)), None);
        assert_eq!(started(&mut r.e, ms(3000), &mut canvas).path, B);
        assert_eq!(r.opens.get(), 2);
        // A new turn may open ahead again (once its first loop is over).
        r.e.tick(ms(3050), &mut canvas).unwrap();
        assert_eq!(r.e.ahead_due(ms(4050)), Some(AheadStage::Pick));
    }

    #[test]
    fn a_pause_lets_the_copy_go_and_a_resume_opens_it_again() {
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        run_ahead(&mut r.e, ms(1000));
        assert_eq!(r.e.ahead_path(), Some((B, true)));
        // Paused with the file still on screen (night mode, nothing
        // wanting its heap): the handle goes, the pick stays.
        r.e.pause(ms(1100));
        assert_eq!(r.e.ahead_path(), Some((B, false)));
        assert_eq!(r.e.ahead_stats().dropped, 1);
        assert_eq!(r.e.ahead_due(ms(1100)), None);
        r.e.resume(ms(60_000));
        assert_eq!(
            run_ahead(&mut r.e, ms(60_000)),
            vec![AheadOutcome::Opened, AheadOutcome::Ready]
        );
        let b = started(&mut r.e, ms(62_000), &mut canvas);
        assert_eq!(b.path, B);
        assert!(r.e.started_ahead());
        assert_eq!(r.opens.get(), 1);
        let st = r.e.ahead_stats();
        assert_eq!((st.ready, st.used, st.dropped, st.picks_used), (2, 1, 1, 1));
    }

    #[test]
    fn a_corrupt_copy_fails_at_parse_and_that_entry_is_skipped() {
        let ms = Duration::from_millis;
        let (gifs, mut copies) = ahead_files(&[], &[]);
        copies.insert(B.to_string(), b"GIF8zz not a header".to_vec());
        let mut r = ahead_rig_with(gifs, copies);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        assert_eq!(
            run_ahead(&mut r.e, ms(1000)),
            vec![
                AheadOutcome::Picked,
                AheadOutcome::Opened,
                AheadOutcome::Failed
            ]
        );
        assert_eq!(r.e.ahead_path(), None);
        assert_eq!(r.e.ahead_due(ms(1500)), None);
        assert_eq!(started(&mut r.e, ms(3000), &mut canvas).path, C);
        let st = r.e.ahead_stats();
        assert_eq!((st.ready, st.dropped, st.picks_used), (0, 0, 0));
    }

    #[test]
    fn a_pick_that_fails_at_its_turn_is_not_counted_as_used() {
        let ms = Duration::from_millis;
        // B has no copy, and its original is not a GIF: kept as a pick
        // (Cold), it fails when it opens and C plays instead.
        let (mut gifs, copies) = ahead_files(&[B], &[]);
        gifs.insert(B.to_string(), b"GIF8zz not a header".to_vec());
        let mut r = ahead_rig_with(gifs, copies);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        assert_eq!(
            run_ahead(&mut r.e, ms(1000)),
            vec![AheadOutcome::Picked, AheadOutcome::Cold]
        );
        assert_eq!(started(&mut r.e, ms(3000), &mut canvas).path, C);
        assert_eq!(r.e.ahead_stats().picks_used, 0);
    }

    #[test]
    fn an_exhausted_order_has_nothing_to_pick() {
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        // Everything weighted 0 while A plays on: no draw to make.
        let mut ov = Overrides::default();
        for i in 0..3 {
            ov.push(
                i,
                Override {
                    weight: Some(0.0),
                    ..Override::default()
                },
            );
        }
        r.e.set_overrides(&ov);
        assert_eq!(r.e.ahead_due(ms(1000)), Some(AheadStage::Pick));
        assert_eq!(r.e.ahead_step(), None);
        assert_eq!(r.e.ahead_path(), None);
        assert_eq!(r.e.ahead_due(ms(1000)), None);
    }

    #[test]
    fn reset_drops_the_pick_and_the_new_order_starts_afresh() {
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        run_ahead(&mut r.e, ms(1000));
        assert_eq!(r.e.ahead_path(), Some((B, true)));
        r.e.reset(7);
        assert_eq!(r.e.ahead_path(), None);
        assert_eq!(r.e.ahead_stats().dropped, 1);
        // The rewound order's first entry plays, opened at its turn.
        let first = started(&mut r.e, ms(1100), &mut canvas);
        assert_eq!(first.path, A);
        assert!(!r.e.started_ahead());
        assert_eq!(r.opens.get(), 2);
        r.e.tick(ms(1150), &mut canvas).unwrap();
        assert_eq!(r.e.ahead_due(ms(2150)), Some(AheadStage::Pick));
    }

    #[test]
    fn a_failed_open_ahead_skips_that_entry_as_the_switch_would() {
        let ms = Duration::from_millis;
        // B is in the playlist but not on the card.
        let mut r = ahead_rig(&[], &[B]);
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        assert_eq!(
            run_ahead(&mut r.e, ms(1000)),
            vec![AheadOutcome::Picked, AheadOutcome::Failed]
        );
        // Nothing more this turn; at the switch, C (B was used up).
        assert_eq!(r.e.ahead_due(ms(1500)), None);
        assert_eq!(r.e.ahead_path(), None);
        assert_eq!(started(&mut r.e, ms(3000), &mut canvas).path, C);
    }

    #[test]
    fn nothing_is_opened_ahead_while_holding_paused_or_transitioning() {
        use crate::compositor::Kind;
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        let mut canvas = Canvas::new();
        // The first frame has to be up.
        assert_eq!(r.e.ahead_due(ms(5000)), None);
        start_a(&mut r.e, &mut canvas);
        r.e.set_hold(true);
        assert_eq!(r.e.ahead_due(ms(1000)), None);
        r.e.set_hold(false);
        r.e.pause(ms(1000));
        assert_eq!(r.e.ahead_due(ms(1000)), None);
        r.e.resume(ms(1000));
        assert_eq!(r.e.ahead_due(ms(1000)), Some(AheadStage::Pick));
        // A transition in progress: after it.
        r.e.set_transition(Transition::new(Kind::Dissolve, ms(400)));
        let b = started(&mut r.e, ms(3000), &mut canvas);
        assert_eq!(b.path, B);
        assert!(r.e.is_transitioning());
        assert_eq!(r.e.ahead_due(ms(4500)), None);
    }

    static GATE_NEED: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);

    #[test]
    fn a_ready_copy_asks_the_transition_gate_for_the_transition_alone() {
        // Its tables are already allocated (counted in the heap the gate
        // reads), so the gate is asked for the transition's buffers only.
        use crate::compositor::{Kind, BUFFER_BYTES};
        use std::sync::atomic::Ordering::Relaxed;
        let ms = Duration::from_millis;
        let mut r = ahead_rig(&[], &[]);
        r.e.set_transition(Transition::new(Kind::Dissolve, ms(400)));
        r.e.set_transition_gate(Some(|need| {
            GATE_NEED.store(need, Relaxed);
            true
        }));
        let mut canvas = Canvas::new();
        start_a(&mut r.e, &mut canvas);
        run_ahead(&mut r.e, ms(1000));
        started(&mut r.e, ms(3000), &mut canvas);
        assert!(r.e.started_ahead() && r.e.is_transitioning());
        assert_eq!(GATE_NEED.load(Relaxed), BUFFER_BYTES);
    }

    // ---- the turn's end, the quiet window and the steps ahead, timed ----

    /// A 128x32 GIF of `n` frames of `cs` hundredths each (each frame a
    /// different colour, so each is decoded and drawn).
    fn frames_gif(n: u8, cs: u16) -> Vec<u8> {
        let mut out = Vec::new();
        {
            let mut enc = Encoder::new(&mut out, 128, 32, &[]).unwrap();
            enc.set_repeat(Repeat::Infinite).unwrap();
            for i in 0..n {
                let mut f = Frame {
                    width: 128,
                    height: 32,
                    buffer: Cow::Owned(vec![1u8; 128 * 32]),
                    dispose: DisposalMethod::Keep,
                    delay: cs,
                    ..Default::default()
                };
                f.palette = Some(vec![0, 0, 0, i.wrapping_mul(37), 255 - i, i]);
                enc.write_frame(&f).unwrap();
            }
        }
        out
    }

    /// `n` files, all of `gif`, each with a prepared copy, played in order
    /// under `dwell` with the default transition, a firmware's linger.
    fn timed_rig(n: usize, gif: &[u8], dwell: DwellPolicy) -> Engine {
        let mut gifs = HashMap::new();
        let mut copies = HashMap::new();
        let mut manifest = String::new();
        for i in 0..n {
            let path = format!("/gifs/Consoles/NES_T{i:03}_01.gif");
            copies.insert(path.clone(), prepared(gif));
            gifs.insert(path.clone(), gif.to_vec());
            manifest += &path;
            manifest.push('\n');
        }
        let cat = catalog(&manifest, &Filter::new());
        let sched = Scheduler::new(cat.len(), Mode::Sequential, 0);
        let src = CopySource {
            gifs,
            copies,
            opens: Default::default(),
            adopted: Default::default(),
        };
        let mut e = Engine::new(Box::new(cat), sched, dwell, Box::new(src));
        e.set_ahead_linger(LINGER);
        e
    }

    /// The firmware's linger (`config::AHEAD_LINGER`), and its FAT index
    /// build's rules (`config::FATIDX_SLICE_MS`, `_SLICE_MIN_MS`,
    /// `_WALK_MIN_MS`, `_STARVED_MS`, `_STARVED_LOOKS`, `_QUIET_WANT`; the
    /// network worker looks at it up to a second apart).
    const LINGER: Duration = Duration::from_millis(80);
    const SLICE: Duration = Duration::from_millis(250);
    const SLICE_MIN: Duration = Duration::from_millis(120);
    const WALK_MIN: Duration = Duration::from_millis(600);
    const STARVED_MS: u32 = 8_000;
    const STARVED_LOOKS: u32 = 6;
    const WANT: Duration = Duration::from_secs(3);
    /// The worker's looks: 600..1000 ms apart, pseudo-random (a fixed
    /// period beats against the files' turns, landing on the same moment).
    fn next_poll(seed: &mut u32) -> Duration {
        *seed = seed.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
        Duration::from_millis(600 + u64::from(*seed >> 16) % 400)
    }

    fn ms32(d: Duration) -> u32 {
        d.as_millis() as u32
    }

    /// What a build's slice is doing on the card.
    #[derive(Clone, Copy, Debug, PartialEq, Eq)]
    enum Unit {
        /// One directory's walk: it cannot stop half way.
        Dir,
        /// One read of a pass (the pass is made again from its start if
        /// the slice stops before it is whole; its group is held meanwhile).
        Read,
        /// The trailer: one go.
        Trailer,
    }

    /// The firmware's FAT index build (`fatidx.rs`) as the card sees it:
    /// the walk's directories (a test panel's: one of ~0.5 s, a few of
    /// 0.16 and 0.08 s, many small, ~1.9 s), ten passes of 0.1 s in 2 ms
    /// reads, a 0.1 s trailer. A slice starts at a look with its window
    /// (the walk and the trailer the sure one, with `WALK_MIN` left; the
    /// passes the loose one) and decides at each unit's end whether to go
    /// on, with the windows as the main loop last set them.
    #[derive(Debug)]
    struct Build {
        dirs: Vec<u64>,
        next_dir: usize,
        passes: u32,
        pass_at: u64,
        trailer: bool,
        slice: Option<(Duration, Duration)>,
        unit: Option<(Unit, Duration)>,
        done_at: Option<Duration>,
        /// Every slice stops at once for the heap.
        heap_short: bool,
        fed_slices: u32,
        cut: u32,
        last_fed: Duration,
        fed_gap: Duration,
    }

    const PASS_MS: u64 = 100;

    impl Build {
        fn rig() -> Build {
            let mut dirs = vec![490, 160, 160, 160, 80, 80, 80, 80, 80];
            dirs.extend([20; 25]);
            dirs.extend([3; 200]);
            Build {
                dirs,
                next_dir: 0,
                passes: 10,
                pass_at: 0,
                trailer: true,
                slice: None,
                unit: None,
                done_at: None,
                heap_short: false,
                fed_slices: 0,
                cut: 0,
                last_fed: Duration::ZERO,
                fed_gap: Duration::ZERO,
            }
        }

        fn done(&self) -> bool {
            self.next_dir >= self.dirs.len() && self.passes == 0 && !self.trailer
        }

        fn busy(&self) -> bool {
            self.unit.is_some()
        }

        fn needs_sure(&self) -> bool {
            self.next_dir < self.dirs.len() || self.passes == 0
        }

        /// The slice's next unit, if its windows allow; else it ends.
        fn next_unit(&mut self, now: Duration, sure: Duration, loose: Duration, h: &crate::fatdir::Hunger) {
            let Some((from, until)) = self.slice else { return };
            let in_time = now < until;
            let sure_ok = in_time && sure.saturating_sub(now) >= WALK_MIN;
            let unit = if self.done() {
                None
            } else if self.next_dir < self.dirs.len() {
                sure_ok.then(|| (Unit::Dir, now + Duration::from_millis(self.dirs[self.next_dir])))
            } else if self.passes > 0 {
                (in_time && loose > now).then(|| (Unit::Read, now + Duration::from_millis(2)))
            } else {
                sure_ok.then(|| (Unit::Trailer, now + Duration::from_millis(100)))
            };
            if unit.is_some() {
                self.unit = unit;
                return;
            }
            // The slice ends: a pass cut short is made again.
            self.pass_at = 0;
            self.slice = None;
            let ran = now - from;
            let end = if self.done() {
                self.done_at = Some(now);
                crate::fatdir::SliceEnd::Done
            } else {
                crate::fatdir::SliceEnd::Ran(ms32(ran))
            };
            if ran >= SLICE_MIN || self.done() {
                self.fed_slices += 1;
                self.fed_gap = self.fed_gap.max(from - self.last_fed);
                self.last_fed = from;
            } else {
                self.cut += 1;
            }
            h.slice_ended(ms32(from), end, ms32(SLICE_MIN));
        }

        fn step(&mut self, now: Duration, sure: Duration, loose: Duration, h: &crate::fatdir::Hunger) {
            let Some((unit, ends)) = self.unit else { return };
            if now < ends {
                return;
            }
            self.unit = None;
            match unit {
                Unit::Dir => self.next_dir += 1,
                Unit::Read => {
                    self.pass_at += 2;
                    if self.pass_at >= PASS_MS {
                        self.passes -= 1;
                        self.pass_at = 0;
                    }
                }
                Unit::Trailer => self.trailer = false,
            }
            self.next_unit(now, sure, loose, h);
        }

        /// The worker's look.
        fn look(&mut self, now: Duration, sure: Duration, loose: Duration, h: &crate::fatdir::Hunger) {
            if self.slice.is_some() || self.done() {
                return;
            }
            // Short of the heap its next work needs: fed (a longer turn
            // would not help), whatever the window.
            if self.heap_short {
                h.slice_ended(ms32(now), crate::fatdir::SliceEnd::HeapShort, ms32(SLICE_MIN));
                return;
            }
            let (left, need) = if self.needs_sure() {
                (sure.saturating_sub(now), WALK_MIN)
            } else {
                (loose.saturating_sub(now), SLICE_MIN)
            };
            if left < need {
                h.no_window();
                return;
            }
            self.slice = Some((now, now + left.min(SLICE)));
            self.next_unit(now, sure, loose, h);
        }
    }

    /// What a run of [`drive`] saw.
    #[derive(Debug, Default)]
    struct Timeline {
        /// Files started: when, and whether ready ahead.
        starts: Vec<(Duration, bool)>,
        /// For each switch, how long the next file's copy had been held.
        held: Vec<Duration>,
        /// The longest a held copy waited, as a share of its turn.
        held_share: f64,
        /// Switches (a new file's first frame: its open, its transition's
        /// 24 KB) and steps ahead made while the build was on the card.
        switch_overlaps: u32,
        step_overlaps: u32,
        /// Switches made from a linger, and the longest linger.
        lingered: u32,
        linger_max: Duration,
        /// Ticks the starvation ask was on.
        asked: u32,
        /// When the build finished, its slices that were fed and cut short,
        /// and the longest gap between two fed ones.
        done_at: Option<Duration>,
        fed_slices: u32,
        cut: u32,
        fed_gap: Duration,
    }

    /// The firmware's two loops in 1 ms steps for `secs`, on `build`: the
    /// main loop's tick, its windows handed to the build, the steps ahead
    /// (between frames, no transition; while lingering, once the build's
    /// slice is off the card), and (`ask`) the starvation ask; the network
    /// worker's looks and slices as [`Build`] says.
    fn drive_build(e: &mut Engine, secs: u64, ask: bool, mut build: Build) -> Timeline {
        let hunger = crate::fatdir::Hunger::new();
        hunger.fed(0);
        let mut canvas = Canvas::new();
        let mut t = Timeline::default();
        let mut ready_since: Option<Duration> = None;
        let mut turn_start = Duration::ZERO;
        let mut linger_from: Option<Duration> = None;
        let (mut seed, mut poll_at) = (7u32, Duration::from_millis(500));
        let end = Duration::from_secs(secs);
        let mut now = Duration::ZERO;
        while now < end {
            let out = e.tick(now, &mut canvas).unwrap();
            if let TickOutcome::Frame { started: true, .. } = out {
                if build.busy() && !t.starts.is_empty() {
                    t.switch_overlaps += 1;
                }
                if let Some(at) = linger_from.take() {
                    t.lingered += 1;
                    t.linger_max = t.linger_max.max(now - at);
                }
                if let Some(since) = ready_since.take() {
                    let held = now - since;
                    t.held.push(held);
                    let turn = now.saturating_sub(turn_start).max(Duration::from_millis(1));
                    t.held_share = t.held_share.max(held.as_secs_f64() / turn.as_secs_f64());
                }
                t.starts.push((now, e.started_ahead()));
                turn_start = now;
            }
            if e.is_lingering() && linger_from.is_none() {
                linger_from = Some(now);
            }
            // The windows, as the main loop hands them on after the tick.
            let sure = now + e.quiet_for(now);
            let loose = sure.max(now + e.quiet_loose_for(now));
            let between = matches!(out, TickOutcome::Frame { transitioning: false, .. });
            // (While a slice is on the card the steps wait: it stops at its
            // next read, the window closed.)
            if (between || e.is_lingering()) && !build.busy() {
                while e.ahead_due(now).is_some() {
                    if build.busy() {
                        t.step_overlaps += 1;
                    }
                    e.ahead_step();
                }
            }
            if ready_since.is_none() && e.ahead_path().is_some_and(|(_, open)| open) {
                ready_since = Some(now);
            }
            build.step(now, sure, loose, &hunger);
            if now >= poll_at {
                poll_at = now + next_poll(&mut seed);
                build.look(now, sure, loose, &hunger);
            }
            if ask {
                let starved = hunger.starved(ms32(now), !build.done(), STARVED_MS, STARVED_LOOKS);
                t.asked += u32::from(starved);
                e.set_quiet_wanted(if starved { WANT } else { Duration::ZERO });
            }
            now += Duration::from_millis(1);
        }
        t.done_at = build.done_at;
        t.fed_slices = build.fed_slices;
        t.cut = build.cut;
        t.fed_gap = build.fed_gap.max(now - build.last_fed);
        t
    }

    fn drive(e: &mut Engine, secs: u64) -> Timeline {
        drive_build(e, secs, true, Build::rig())
    }

    fn turns(t: &Timeline) -> Vec<Duration> {
        t.starts.windows(2).map(|w| w[1].0 - w[0].0).collect()
    }

    /// No card work of the build's ran into a switch or a step ahead, and
    /// every file after the first came ready ahead.
    fn clean(t: &Timeline, what: &str) {
        assert_eq!((t.switch_overlaps, t.step_overlaps), (0, 0), "{what}: {t:?}");
        assert!(t.starts[1..].iter().all(|&(_, ahead)| ahead), "{what}: {t:?}");
        assert!(t.linger_max <= LINGER, "{what}: {t:?}");
    }

    #[test]
    fn the_build_model_counts_an_overlap_when_the_windows_ignore_the_switch() {
        // The red half: the same build, its windows held open past every
        // switch (what a window up to the cap would do with a walk that
        // stops only between directories). The overlaps show.
        let mut e = timed_rig(4, &frames_gif(15, 10), DwellPolicy::default());
        let hunger = crate::fatdir::Hunger::new();
        let mut build = Build::rig();
        let mut canvas = Canvas::new();
        let (mut overlaps, mut seed, mut poll_at) = (0, 7u32, Duration::ZERO);
        let mut now = Duration::ZERO;
        while now < Duration::from_secs(30) {
            if let TickOutcome::Frame { started: true, .. } = e.tick(now, &mut canvas).unwrap() {
                overlaps += u32::from(build.busy());
            }
            let open = now + Duration::from_secs(29);
            build.step(now, open, open, &hunger);
            if now >= poll_at {
                poll_at = now + next_poll(&mut seed);
                build.look(now, open, open, &hunger);
            }
            now += Duration::from_millis(1);
        }
        assert!(overlaps > 0);
    }

    #[test]
    fn the_turn_end_is_the_cap_in_the_first_loop_and_predicted_after() {
        let ms = Duration::from_millis;
        // 5 frames of 100 ms: a 0.5 s loop, under a 2.2 s minimum.
        let dwell = DwellPolicy {
            min: ms(2200),
            ..DwellPolicy::default()
        };
        let mut e = timed_rig(2, &frames_gif(5, 10), dwell);
        e.set_transition(Transition::NONE);
        let mut canvas = Canvas::new();
        assert_eq!(e.turn_end(), None);
        e.tick(ms(0), &mut canvas).unwrap();
        // Only the cap is sure until the loop has ended once.
        assert_eq!(e.turn_end(), Some(ms(30_000)));
        for t in (100..=500).step_by(100) {
            e.tick(ms(t), &mut canvas).unwrap();
        }
        // Looped at 500 ms: the fifth loop's end is the first past 2.2 s,
        // the next file is opened one loop (0.5 s) before it.
        assert_eq!(e.turn_end(), Some(ms(2500)));
        assert_eq!(e.quiet_for(ms(600)), ms(1400));
        assert_eq!(e.ahead_due(ms(1999)), None);
        assert_eq!(e.ahead_due(ms(2000)), Some(AheadStage::Pick));
        // `min_loops` past the time: a seventh loop.
        e.set_dwell(DwellPolicy { min: ms(2200), min_loops: 7, ..DwellPolicy::default() });
        assert_eq!(e.turn_end(), Some(ms(3500)));
        // And the cap still wins.
        e.set_dwell(DwellPolicy { min: ms(2200), max: ms(3000), min_loops: 7 });
        assert_eq!(e.turn_end(), Some(ms(3000)));
    }

    #[test]
    fn a_long_gif_that_plays_once_lets_the_build_finish_without_running_into_a_switch() {
        // A 10 s GIF (100 frames of 100 ms) under the default dwell: one
        // play each, a dissolve in front of each. The walk has no sure
        // window in a first loop (the loop's end may come any time): the
        // ask gives it one, the turn no longer (10 s is past the floor).
        let mut e = timed_rig(3, &frames_gif(100, 10), DwellPolicy::default());
        let t = drive(&mut e, 90);
        clean(&t, "10 s");
        assert!(t.done_at.is_some_and(|d| d < Duration::from_secs(60)), "{t:?}");
        assert!(turns(&t).iter().all(|&g| g.abs_diff(Duration::from_secs(10)) < Duration::from_millis(20)), "{:?}", turns(&t));
        // The next copy is opened in a linger at the loop's end: held a ms.
        assert!(t.held.iter().all(|&h| h <= Duration::from_millis(10)), "{t:?}");
        assert!(t.lingered as usize >= t.starts.len() - 2, "{t:?}");
    }

    #[test]
    fn a_long_gif_that_loops_holds_its_next_copy_only_for_the_lead() {
        // The same 10 s GIF kept 25 s (`min`): it loops three times, its
        // end known after the first. The copy is opened 1 s before; the
        // sure window is long, nothing is asked for.
        let mut e = timed_rig(
            3,
            &frames_gif(100, 10),
            DwellPolicy { min: Duration::from_secs(25), ..DwellPolicy::default() },
        );
        let t = drive(&mut e, 70);
        clean(&t, "10 s x3");
        assert!(t.starts.len() >= 3, "{t:?}");
        assert_eq!((t.lingered, t.asked), (0, 0), "{t:?}");
        assert!(t.done_at.is_some(), "{t:?}");
        for &h in &t.held {
            assert!(h <= AHEAD_LEAD + Duration::from_millis(50), "held {h:?}: {t:?}");
        }
        assert!(t.held_share < 0.1, "{t:?}");
    }

    #[test]
    fn short_and_mid_gifs_finish_the_build_without_running_into_a_switch() {
        // 1.5 s and 1.0 s (play once), 0.3 s (four times), 0.5 s (twice):
        // the passes in the loose windows, the walk in the sure ones (a
        // short loop's known end) or in the turns asked for.
        for (frames, cs) in [(15u8, 10u16), (10, 10), (3, 10), (5, 10)] {
            let what = format!("{frames}x{cs}");
            let mut e = timed_rig(4, &frames_gif(frames, cs), DwellPolicy::default());
            let t = drive(&mut e, 150);
            clean(&t, &what);
            assert!(t.done_at.is_some_and(|d| d < Duration::from_secs(120)), "{what}: {t:?}");
            assert!(t.held_share <= 0.6, "{what}: {t:?}");
            // Most turns are their own length: the ask lengthens a few.
            let g = turns(&t);
            let long = g.iter().filter(|&&d| d > Duration::from_millis(2000)).count();
            assert!(long * 5 < g.len(), "{what}: {g:?}");
        }
    }

    #[test]
    fn short_gifs_that_play_once_cannot_starve_the_index_build() {
        // 0.5 s GIFs: a 1 s turn (two loops), a 0.4 s dissolve, the next
        // file opened a loop before the end: no window of their own.
        let gif = frames_gif(5, 10);
        let mut e = timed_rig(6, &gif, DwellPolicy::default());
        let alone = drive_build(&mut e, 120, false, Build::rig());
        assert!(alone.done_at.is_none(), "{alone:?}");
        assert!(alone.fed_gap >= Duration::from_secs(60), "{alone:?}");
        // Asked for once the build has gone 8 s (and six looks) without:
        // a turn long enough for 3 s of sure quiet, then short ones again.
        let mut e = timed_rig(6, &gif, DwellPolicy::default());
        let t = drive_build(&mut e, 120, true, Build::rig());
        clean(&t, "0.5 s");
        assert!(t.done_at.is_some(), "{t:?}");
        let g = turns(&t);
        let short = g.iter().filter(|&&d| d < Duration::from_millis(1500)).count();
        assert!(short * 4 > g.len() * 3, "{g:?}");
    }

    #[test]
    fn a_build_short_of_heap_does_not_lengthen_the_turns() {
        // Every slice stops at once for the heap (a free heap between the
        // slice's floor and its buffers'): fed, not starved, nothing asked.
        let mut e = timed_rig(6, &frames_gif(5, 10), DwellPolicy::default());
        let mut build = Build::rig();
        build.heap_short = true;
        let t = drive_build(&mut e, 60, true, build);
        assert_eq!(t.asked, 0, "{t:?}");
        assert!(turns(&t).iter().all(|&d| d < Duration::from_millis(1100)), "{:?}", turns(&t));
    }

    #[test]
    fn the_ask_never_lengthens_an_entry_with_its_own_dwell_or_a_file_played_directly() {
        let ms = Duration::from_millis;
        let mut e = timed_rig(3, &frames_gif(5, 10), DwellPolicy::default());
        e.set_transition(Transition::NONE);
        e.set_ahead_linger(Duration::ZERO);
        // Entry 0: `loops=1` (one 0.5 s pass); entry 1 plain.
        let mut ov = Overrides::default();
        ov.push(0, Override { loops: Some(1), ..Override::default() });
        e.set_overrides(&ov);
        let mut canvas = Canvas::new();
        let mut now = ms(0);
        let mut starts = Vec::new();
        while now < ms(12_000) {
            if let TickOutcome::Frame { started: true, playing, .. } = e.tick(now, &mut canvas).unwrap() {
                starts.push((now, playing.index));
                // A send at 8 s: played directly, under the default dwell.
                if starts.len() == 3 {
                    e.play_now("/gifs/Consoles/NES_T002_01.gif", now).unwrap();
                }
            }
            e.set_quiet_wanted(WANT);
            now += ms(1);
        }
        let gaps: Vec<_> = starts.windows(2).map(|w| (w[0].1, w[1].0 - w[0].0)).collect();
        // The `loops=1` entry: one pass, asked or not.
        assert!(gaps[0].0 == 0 && gaps[0].1.abs_diff(ms(500)) <= WAKE_SLACK, "{starts:?}");
        // The plain entry: lengthened to the transition, 3 s and the lead.
        assert!(gaps[1].0 == 1 && gaps[1].1 >= ms(4000), "{starts:?}");
        // The file played directly (the third start, replaced at once by
        // the play): its own 1 s.
        let played = gaps.iter().find(|&&(i, _)| i == OFF_PLAYLIST).expect("the play");
        assert!(played.1 <= ms(1001), "{starts:?}");
    }

    /// Ticks `e` every `period` (frames late by up to that) from `from` to
    /// `to`, pausing over `pause` if given; at each tick, the sure window's
    /// end it promises, and at each new file, when. Returns the switches
    /// and, for each turn, the latest sure end promised and the prediction
    /// made once its first loop had ended, with that loop's length.
    #[allow(clippy::type_complexity)]
    fn ticked(
        e: &mut Engine,
        period: Duration,
        to: Duration,
        pause: Option<(Duration, Duration)>,
    ) -> Vec<(Duration, Duration, Option<(Duration, Duration)>)> {
        // No steps ahead taken here: no linger either.
        e.set_ahead_linger(Duration::ZERO);
        let mut canvas = Canvas::new();
        let mut out = Vec::new();
        let (mut promised, mut predicted) = (Duration::ZERO, None);
        let mut now = Duration::ZERO;
        while now < to {
            if let Some((p0, p1)) = pause {
                if now >= p0 && now < p1 {
                    if !e.is_paused() {
                        e.pause(now);
                    }
                    now += period;
                    continue;
                }
                if now >= p1 && e.is_paused() {
                    e.resume(now);
                    // A pause moves what was promised with it.
                    promised += p1 - p0;
                }
            }
            if let TickOutcome::Frame { started: true, .. } = e.tick(now, &mut canvas).unwrap() {
                out.push((now, promised, predicted.take()));
                promised = Duration::ZERO;
            }
            let q = e.quiet_for(now);
            if !q.is_zero() {
                promised = promised.max(now + q);
            }
            if predicted.is_none() {
                if let Some(p) = e.current.as_ref().filter(|p| !p.loop_len.is_zero()) {
                    predicted = Some((p.turn_end(e.current_dwell()), p.loop_len));
                }
            }
            now += period;
        }
        out
    }

    #[test]
    fn late_frames_end_a_turn_no_sooner_than_the_sure_window_promised() {
        // A 0.3 s GIF ticked every 7 ms (each frame up to 7 ms late), and
        // a 0.25 s one ticked every 45 ms (frames 50 ms, badly late: a loop
        // takes ~0.45 s of wall time): the prediction may be late or early,
        // early by less than a loop; the sure window never reaches past
        // the switch.
        for (frames, cs, period) in [(3u8, 10u16, 7u64), (5, 5, 45), (7, 3, 13)] {
            let mut e = timed_rig(3, &frames_gif(frames, cs), DwellPolicy::default());
            let runs = ticked(&mut e, Duration::from_millis(period), Duration::from_secs(20), None);
            assert!(runs.len() > 8, "{runs:?}");
            for &(at, promised, predicted) in &runs[1..] {
                assert!(promised <= at, "{frames}x{cs}/{period}: promised {promised:?}, switched {at:?}");
                if let Some((end, loop_len)) = predicted {
                    assert!(at + loop_len + Duration::from_millis(period) >= end, "{at:?} vs {end:?}");
                }
            }
        }
    }

    #[test]
    fn variable_frame_delays_are_predicted_from_the_loop_not_the_frame() {
        // Frames of 20, 30, ... ms (a 0.35 s loop of uneven delays) under a
        // 2 s minimum, ticked on time: the prediction is the switch.
        let mut out = Vec::new();
        {
            let mut enc = Encoder::new(&mut out, 128, 32, &[]).unwrap();
            enc.set_repeat(Repeat::Infinite).unwrap();
            for (i, cs) in [2u16, 3, 5, 8, 13, 4].iter().enumerate() {
                let mut f = Frame {
                    width: 128,
                    height: 32,
                    buffer: Cow::Owned(vec![1u8; 128 * 32]),
                    delay: *cs,
                    ..Default::default()
                };
                f.palette = Some(vec![0, 0, 0, i as u8 * 40, 0, 0]);
                enc.write_frame(&f).unwrap();
            }
        }
        let dwell = DwellPolicy { min: Duration::from_secs(2), ..DwellPolicy::default() };
        let mut e = timed_rig(3, &out, dwell);
        let runs = ticked(&mut e, Duration::from_millis(1), Duration::from_secs(10), None);
        for &(at, promised, predicted) in &runs[1..] {
            let (end, _) = predicted.expect("a prediction");
            assert!(at.abs_diff(end) <= Duration::from_millis(2), "{at:?} vs {end:?}");
            assert!(promised <= at);
        }
    }

    #[test]
    fn a_pause_mid_turn_moves_the_prediction_and_the_window_with_it() {
        // A 0.5 s GIF under a 3 s minimum, paused from 1.2 s to 6.2 s: the
        // turn ends 5 s later than it would have, as predicted.
        let dwell = DwellPolicy { min: Duration::from_secs(3), ..DwellPolicy::default() };
        let mut e = timed_rig(3, &frames_gif(5, 10), dwell);
        let ms = Duration::from_millis;
        let runs = ticked(&mut e, ms(1), ms(9_000), Some((ms(1200), ms(6200))));
        // The first switch: 3 s of play plus the 5 s pause.
        let (at, promised, predicted) = runs[1];
        assert!(at.abs_diff(ms(8000)) <= ms(2), "{runs:?}");
        assert!(promised <= at, "{runs:?}");
        let (end, _) = predicted.unwrap();
        // Predicted before the pause (3 s): the pause moved the turn on.
        assert!(end.abs_diff(ms(3000)) <= ms(2), "{runs:?}");
        assert_eq!(e.turn_end().map(|t| t > ms(8000)), Some(true));
    }

    #[test]
    fn without_a_linger_a_first_loop_end_switches_at_once() {
        // The simulator and the web app take no steps ahead: nothing waits.
        let mut e = timed_rig(2, &frames_gif(15, 10), DwellPolicy::default());
        e.set_ahead_linger(Duration::ZERO);
        e.set_transition(Transition::NONE);
        let mut canvas = Canvas::new();
        let ms = Duration::from_millis;
        e.tick(ms(0), &mut canvas).unwrap();
        for t in (100..1500).step_by(100) {
            e.tick(ms(t), &mut canvas).unwrap();
        }
        let b = started(&mut e, ms(1500), &mut canvas);
        assert_eq!(b.index, 1);
        assert!(!e.is_lingering());
    }

    #[test]
    fn a_linger_ends_when_the_steps_stop_or_its_time_is_up() {
        let ms = Duration::from_millis;
        let mut e = timed_rig(3, &frames_gif(15, 10), DwellPolicy::default());
        e.set_transition(Transition::NONE);
        let mut canvas = Canvas::new();
        e.tick(ms(0), &mut canvas).unwrap();
        for t in (100..1500).step_by(100) {
            e.tick(ms(t), &mut canvas).unwrap();
        }
        // The loop's end: the turn is over, nothing was opened ahead.
        assert_eq!(e.tick(ms(1500), &mut canvas).unwrap(), TickOutcome::Idle);
        assert!(e.is_lingering());
        assert_eq!(e.quiet_for(ms(1500)), Duration::ZERO);
        assert_eq!(e.frame_due(), Some(ms(1500) + LINGER));
        assert_eq!(e.ahead_due(ms(1501)), Some(AheadStage::Pick));
        // Nothing taken: it waits, then moves on at the linger's end.
        assert_eq!(e.tick(ms(1550), &mut canvas).unwrap(), TickOutcome::Idle);
        assert_eq!(started(&mut e, ms(1580), &mut canvas).index, 1);
        assert!(!e.started_ahead());
        // The next one's end: the caller cannot take the steps (a transfer).
        for t in (1680..3080).step_by(100) {
            e.tick(ms(t), &mut canvas).unwrap();
        }
        assert_eq!(e.tick(ms(3080), &mut canvas).unwrap(), TickOutcome::Idle);
        assert!(e.is_lingering());
        e.stop_ahead();
        assert_eq!(started(&mut e, ms(3081), &mut canvas).index, 2);
        // A sequence that holds, set while it lingers: held, not moved on.
        for t in (3181..4581).step_by(100) {
            e.tick(ms(t), &mut canvas).unwrap();
        }
        assert_eq!(e.tick(ms(4581), &mut canvas).unwrap(), TickOutcome::Idle);
        assert!(e.is_lingering());
        e.set_hold(true);
        assert_eq!(e.tick(ms(4700), &mut canvas).unwrap(), TickOutcome::Idle);
        assert!(e.is_waiting() && !e.is_lingering());
        assert_eq!(e.now_playing().unwrap().index, 2);
    }

    #[test]
    fn a_formula_kept_on_screen_is_quiet_until_near_its_cap() {
        // A file that never ends a loop (a Formula, a long GIF): only the
        // cap is known.
        let ms = Duration::from_millis;
        let mut e = timed_rig(2, &frames_gif(200, 50), DwellPolicy::default());
        e.set_transition(Transition::NONE);
        let mut canvas = Canvas::new();
        e.tick(ms(0), &mut canvas).unwrap();
        e.tick(ms(500), &mut canvas).unwrap();
        // The loose window to the lead before the cap; the sure one only to
        // the soonest the turn could end (its frame on screen, 0.5 s).
        assert_eq!(e.quiet_loose_for(ms(600)), ms(30_000) - AHEAD_LEAD - ms(600));
        assert_eq!(e.quiet_for(ms(600)), ms(1000) - WAKE_SLACK - ms(600));
        assert_eq!(e.ahead_due(ms(28_999)), None);
        assert_eq!(e.ahead_due(ms(29_000)), Some(AheadStage::Pick));
    }

    #[test]
    fn the_sure_window_trusts_a_loop_only_after_two_of_the_same_length() {
        // A 0.5 s GIF under a 0.6 s minimum with `min_loops` 4: once two
        // loops have matched, the sure end is the fourth loop's; a loop
        // that comes out shorter (a fallback's restart, a pass of another
        // length) drops it back to the frame on screen.
        let ms = Duration::from_millis;
        let dwell = DwellPolicy { min: ms(600), max: ms(30_000), min_loops: 4 };
        let mut e = timed_rig(2, &frames_gif(5, 10), dwell);
        e.set_transition(Transition::NONE);
        e.set_ahead_linger(Duration::ZERO);
        let mut canvas = Canvas::new();
        for t in (0..=1000).step_by(100) {
            e.tick(ms(t), &mut canvas).unwrap();
        }
        let p = e.current.as_ref().unwrap();
        assert_eq!((p.loops, p.loop_len, p.loop_steady), (2, ms(500), true));
        // Two loops to go, 0.5 s each, from the last at 1 s.
        assert_eq!(p.sure_end(dwell), ms(2000) - WAKE_SLACK);
        // A first loop only: the frame on screen (the next is due at 1.1 s)
        // or `min`, whichever is later.
        let p = e.current.as_mut().unwrap();
        p.loop_steady = false;
        assert_eq!(p.sure_end(dwell), ms(1100) - WAKE_SLACK);
        // A loop shorter than the last: not steady.
        p.loop_steady = true;
        p.frame_at += ms(300);
        p.looped(ms(1300));
        assert!(!p.loop_steady && p.loop_len < ms(500));
        assert_eq!(p.sure_end(dwell), p.next_frame_at - WAKE_SLACK);
        assert!(e.quiet_for(ms(1050)) <= ms(1100) - ms(1050));
    }

    #[cfg(feature = "psi")]
    #[test]
    fn a_live_retune_keeps_the_sure_window_to_the_frame_on_screen() {
        // A Formula played for 9 s (under a 10 s minimum), then edited
        // live: its clock starts again, its frames' position does not.
        // Under no minimum from then, the sure window is the frame on
        // screen's, not 9 s on.
        let ms = Duration::from_millis;
        let mut e = engine_with(
            &[("/gifs/Consoles/NES_A_01.gif", one_pixel_gif(255, 0, 0))],
            "/gifs/Consoles/NES_A_01.gif",
            DwellPolicy { min: Duration::from_secs(10), max: Duration::from_secs(30), min_loops: 1 },
        );
        e.set_transition(Transition::NONE);
        let mut c = Canvas::new();
        let a = crate::fx_psi::path("rgb(a, x, 0)", "a=0.5");
        let b = crate::fx_psi::path("rgb(a, y, 0)", "a=1");
        e.play_now(&a, ms(0)).unwrap();
        e.note_sent();
        let mut t = 0;
        while t < 9_000 {
            e.tick(ms(t), &mut c).unwrap();
            t += 20;
        }
        e.retune(&b, ms(t), None, crate::fx_psi::Retune::Edit).unwrap().unwrap();
        e.set_dwell(DwellPolicy { min: Duration::ZERO, max: Duration::from_secs(30), min_loops: 0 });
        e.tick(ms(t), &mut c).unwrap();
        let due = e.frame_due().unwrap();
        let sure = ms(t) + e.quiet_for(ms(t));
        assert!(sure <= due, "sure to {sure:?}, frame due {due:?}, retuned at {t} ms");
        let p = e.current.as_ref().unwrap();
        assert!(p.frame_at > ms(8_000), "the position runs on: {:?}", p.frame_at);
    }

    // -- resuming an in-order playlist (crate::resume) -------------------------

    use resume::Step::Next;

    fn gif_list(n: usize) -> Vec<String> {
        (0..n).map(|i| format!("/gifs/T/T_G{i}_01.gif")).collect()
    }

    /// An in-order engine over `paths` (every one a playable GIF), as the
    /// firmware's `engine_over` builds it: one second a turn.
    fn in_order(paths: &[String], mode: Mode) -> Engine {
        let cat = catalog(&paths.join("\n"), &Filter::new());
        let sched = Scheduler::new(cat.len(), mode, 5).with_no_repeat(32);
        let gif = one_pixel_gif(9, 9, 9);
        let src = MemSource(paths.iter().map(|p| (p.clone(), gif.clone())).collect());
        let dwell = DwellPolicy {
            min: Duration::from_secs(1),
            max: Duration::from_secs(1),
            min_loops: 0,
        };
        Engine::new(Box::new(cat), sched, dwell, Box::new(src))
    }

    /// The paths of the next `n` files the engine starts.
    fn starts(e: &mut Engine, n: usize) -> Vec<String> {
        let mut canvas = Canvas::new();
        let mut out = Vec::new();
        let mut t = Duration::ZERO;
        while out.len() < n && t < Duration::from_secs(600) {
            if let TickOutcome::Frame { playing, started: true, .. } = e.tick(t, &mut canvas).unwrap() {
                out.push(playing.path.to_string());
            }
            t += Duration::from_millis(50);
        }
        out
    }

    /// The firmware's mark at a start: the playlist entry on screen.
    fn mark_of(e: &Engine) -> resume::Mark {
        let np = e.now_playing().unwrap();
        resume::Mark {
            list: resume::path_hash("/filelist.txt"),
            index: np.index as u32,
            entry: resume::path_hash(&np.path),
        }
    }

    #[test]
    fn a_rebuild_over_the_same_list_continues_after_the_entry() {
        let paths = gif_list(10);
        let mut e = in_order(&paths, Mode::Sequential);
        assert_eq!(starts(&mut e, 4), paths[..4]);
        let m = mark_of(&e);
        let mut e = in_order(&paths, Mode::Sequential);
        let at = e.resume_at(&m, Next).unwrap();
        assert_eq!((at.found, at.probes), (Some(3), 1));
        assert_eq!(starts(&mut e, 3), paths[4..7]);
        // `ordinal` keeps its meaning: starts since this engine was built.
        assert_eq!(e.now_playing().unwrap().ordinal, 3);
        // Wrapping at the end.
        let mut e = in_order(&paths, Mode::Sequential);
        e.resume_at(&resume::Mark { index: 9, entry: resume::path_hash(&paths[9]), ..m }, Next);
        assert_eq!(starts(&mut e, 2), [paths[0].clone(), paths[1].clone()]);
    }

    #[test]
    fn an_upload_before_the_position_is_followed() {
        let paths = gif_list(10);
        let mut e = in_order(&paths, Mode::Sequential);
        starts(&mut e, 6);
        let m = mark_of(&e);
        // Two new entries near the start, as an upload into the list.
        let mut grown = paths.clone();
        grown.insert(1, "/gifs/T/T_New_01.gif".into());
        grown.insert(1, "/gifs/T/T_New_02.gif".into());
        let mut e = in_order(&grown, Mode::Sequential);
        assert_eq!(e.resume_at(&m, Next).unwrap().found, Some(7));
        assert_eq!(starts(&mut e, 2), paths[6..8]);
        // And two appended at the end (adding to a playlist): not moved.
        let mut grown = paths.clone();
        grown.extend(["/gifs/T/T_New_01.gif".into(), "/gifs/T/T_New_02.gif".into()]);
        let mut e = in_order(&grown, Mode::Sequential);
        assert_eq!(e.resume_at(&m, Next).unwrap().probes, 1);
        assert_eq!(starts(&mut e, 1), paths[6..7]);
    }

    #[test]
    fn the_entry_at_the_position_removed_continues_with_its_successor() {
        let paths = gif_list(10);
        let mut e = in_order(&paths, Mode::Sequential);
        starts(&mut e, 5);
        let m = mark_of(&e);
        assert_eq!(m.index, 4);
        let mut fewer = paths.clone();
        fewer.remove(4);
        let mut e = in_order(&fewer, Mode::Sequential);
        assert_eq!(e.resume_at(&m, Next).unwrap().found, None);
        assert_eq!(starts(&mut e, 2), paths[5..7]);
    }

    #[test]
    fn a_list_shrunk_below_the_position_starts_at_the_top() {
        let paths = gif_list(10);
        let mut e = in_order(&paths, Mode::Sequential);
        starts(&mut e, 9);
        let m = mark_of(&e);
        let other = gif_list(20)[12..15].to_vec();
        let mut e = in_order(&other, Mode::Sequential);
        assert_eq!(e.resume_at(&m, Next).unwrap().next, 0);
        assert_eq!(starts(&mut e, 2), other[..2], "not the last entry again");
        // One entry, and none.
        let one = gif_list(1);
        let mut e = in_order(&one, Mode::Sequential);
        assert_eq!(e.resume_at(&m, Next).unwrap().next, 0);
        assert_eq!(starts(&mut e, 2), [one[0].clone(), one[0].clone()]);
        let mut e = in_order(&[], Mode::Sequential);
        assert_eq!(e.resume_at(&m, Next), None);
    }

    #[test]
    fn switching_away_and_back_resumes_the_first_list() {
        let (a, b) = (gif_list(10), gif_list(30)[20..].to_vec());
        let (ka, kb) = (resume::path_hash("/filelist.txt"), resume::path_hash("/sets/Night.txt"));
        let mut marks = resume::Marks::default();
        let note = |marks: &mut resume::Marks, e: &Engine, list| marks.note(resume::Mark { list, ..mark_of(e) });
        let mut e = in_order(&a, Mode::Sequential);
        starts(&mut e, 3);
        note(&mut marks, &e, ka);
        // A schedule rule (or Follow's attract playlist) switches to B...
        let mut e = in_order(&b, Mode::Sequential);
        assert!(marks.get(kb).is_none(), "B was never played: from its start");
        assert_eq!(starts(&mut e, 4), b[..4]);
        note(&mut marks, &e, kb);
        // ...and back: A goes on after its third, B is remembered too.
        let mut e = in_order(&a, Mode::Sequential);
        e.resume_at(&marks.get(ka).unwrap(), Next);
        assert_eq!(starts(&mut e, 2), a[3..5]);
        let mut e = in_order(&b, Mode::Sequential);
        e.resume_at(&marks.get(kb).unwrap(), Next);
        assert_eq!(starts(&mut e, 1), b[4..5]);
    }

    #[test]
    fn a_restart_record_resumes_only_when_it_is_valid() {
        let paths = gif_list(10);
        let key = resume::path_hash("/filelist.txt");
        let mut e = in_order(&paths, Mode::Sequential);
        starts(&mut e, 7);
        let mut marks = resume::Marks::default();
        marks.note(mark_of(&e));
        // What RTC memory keeps across a software restart.
        let words = marks.encode();
        let back = resume::Marks::decode(&words);
        let mut e = in_order(&paths, Mode::Sequential);
        e.resume_at(&back.get(key).unwrap(), Next);
        assert_eq!(starts(&mut e, 1), paths[7..8]);
        // A torn record: a reset in the middle of rewriting the slot for a
        // later start (its first two words the new mark's, the rest the
        // old one's). Decoded as the firmware does at boot: no mark, the
        // list starts at the top.
        let mut later = resume::Marks::default();
        later.note(resume::Mark { index: 8, entry: resume::path_hash(&paths[8]), ..mark_of(&e) });
        let new_words = later.encode();
        let mut torn = words;
        torn[0][..2].copy_from_slice(&new_words[0][..2]);
        assert_ne!(torn, words);
        assert_ne!(torn, new_words);
        let mut e = in_order(&paths, Mode::Sequential);
        if let Some(m) = resume::Marks::decode(&torn).get(key) {
            e.resume_at(&m, Next);
        }
        assert_eq!(starts(&mut e, 1), paths[..1]);
        // Replayed, and stepped over, from a good one.
        for (step, want) in [(resume::Step::Replay, 6), (resume::Step::Over, 8)] {
            let mut e = in_order(&paths, Mode::Sequential);
            e.resume_at(&back.get(key).unwrap(), step);
            assert_eq!(starts(&mut e, 1), paths[want..want + 1], "{step:?}");
        }
    }

    #[test]
    fn a_resume_leaves_shuffle_skips_and_give_back_alone() {
        let paths = gif_list(10);
        let m = resume::Mark {
            list: 1,
            index: 4,
            entry: resume::path_hash(&paths[4]),
        };
        // Shuffle: no resume, the seed's order.
        let mut s = in_order(&paths, Mode::Shuffle);
        let plain = starts(&mut s, 5);
        let mut s = in_order(&paths, Mode::Shuffle);
        assert_eq!(s.resume_at(&m, Next), None);
        assert_eq!(starts(&mut s, 5), plain);
        // In order: the pick made ahead, given back, is drawn again; a skip
        // moves on in order from there.
        let mut e = in_order(&paths, Mode::Sequential);
        e.resume_at(&m, Next);
        assert_eq!(e.ahead_step(), Some(AheadOutcome::Picked));
        assert_eq!(e.ahead_path().map(|(p, _)| p.to_string()), Some(paths[5].clone()));
        e.drop_ahead();
        assert_eq!(starts(&mut e, 1), paths[5..6]);
        e.skip();
        assert_eq!(starts(&mut e, 1), paths[6..7]);
        // A pick already made ahead when the place is set: dropped, the
        // place plays, not the pick.
        let mut e = in_order(&paths, Mode::Sequential);
        assert_eq!(e.ahead_step(), Some(AheadOutcome::Picked));
        assert_eq!(e.ahead_path().map(|(p, _)| p.to_string()), Some(paths[0].clone()));
        e.resume_at(&m, Next);
        assert_eq!(e.ahead_path(), None);
        assert_eq!(starts(&mut e, 2), paths[5..7]);
        assert!(e.in_order());
        assert!(!in_order(&paths, Mode::Shuffle).in_order());
    }
}
