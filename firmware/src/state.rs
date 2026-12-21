//! What the display loop publishes, and what it accepts back.
//!
//! The HTTP handlers run on the httpd task (CPU0) and the player runs on the
//! main task (CPU1). They meet in exactly two places, and nowhere else:
//!
//! - [`Status`] behind an `Arc<Mutex<_>>`, written by the main loop (cheap
//!   fields once per frame, the rest at each heartbeat or GIF change) and only
//!   ever read by the handlers.
//! - [`Command`] over an `mpsc` channel, sent by the handlers and drained by
//!   the main loop at the top of every iteration. Anything that touches the
//!   engine, the panel or a file the player has open happens *there*, on the
//!   main task, between frames.
//!
//! Commands that need an answer carry their own reply channel, so the handler
//! blocks on the httpd task (which is allowed to wait) instead of the display
//! loop blocking on the handler (which is not).

use crate::chan as mpsc;
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU8, Ordering};
use std::time::Duration;

/// Which flash layout this build is for, compiled in by `build.rs`
/// (`/api/status` `variant`, the boot banner).
pub const FLASH_VARIANT: &str = env!("OPENDMD_FLASH_VARIANT");

/// The version of [`FLASH_VARIANT`]'s partition table this build is for
/// (`firmware/partitions*.csv`'s header; `opendmd_core::ota::LAYOUTS`):
/// `/api/status` and `GET /api/firmware` `layout`, the boot banner. A
/// bundle over WiFi must be for this table (`ota.rs`): only a USB install
/// changes it.
pub fn flash_layout() -> u8 {
    opendmd_core::ota::layout_of(FLASH_VARIANT).map_or(0, |l| l.table)
}

/// The optional components this build has (`/api/status` and
/// `GET /api/firmware` `features`, the boot banner): the Cargo features
/// a build may leave out (`FW_DISABLE`, opendmd-notes docs/notes/firmware-build.md
/// "Feature flags"). The web app hides what is missing.
pub const FEATURES: &[&str] = &[
    #[cfg(feature = "psi")] // (`formulas`, or a probe's `psi`)
    "formulas",
    #[cfg(feature = "jit")]
    "jit",
    #[cfg(feature = "connect")]
    "connect",
    #[cfg(feature = "connect-measure")]
    "connect-measure",
    #[cfg(feature = "connect-test")]
    "connect-test",
];

/// [`FEATURES`] as a JSON array.
pub fn features_json() -> String {
    format!("[{}]", FEATURES.iter().map(|f| format!("\"{f}\"")).collect::<Vec<_>>().join(","))
}

/// Whether this build plays Formulas (the `formulas` feature).
pub const FORMULAS: bool = cfg!(feature = "psi");

/// What a request for a Formula hears from a build without them
/// (`/api/play`'s 501, a `look_formula`'s 400, a Formula look's refusal).
pub const NO_FORMULAS: &str = "Formulas aren’t in this firmware build";

/// The firmware's version: **the one source of truth** for `/api/status`,
/// `GET /api/firmware`, the boot banner and the post-update check. It is
/// the app descriptor's (`"<version> <variant>"`, which the Makefile writes
/// from `FW_VERSION`, by default `Cargo.toml`'s), i.e. what a bundle for
/// this image carries in its header; [`BUILD_VERSION`] (the same
/// `FW_VERSION`, passed to `build.rs`) if the descriptor is in another form.
pub fn firmware_version() -> &'static str {
    static V: std::sync::OnceLock<String> = std::sync::OnceLock::new();
    V.get_or_init(|| {
        let desc = running_version();
        opendmd_core::ota::version_from_app_desc(&desc, FLASH_VARIANT)
            .unwrap_or(BUILD_VERSION)
            .to_string()
    })
}

/// The panel's stable ID (`opendmd_core::panel_id`: 12 characters hashed
/// from the eFuse base MAC, never the MAC itself), for `/api/status` `id`
/// and the `_opendmd._tcp` TXT record. Survives renames, updates and
/// erases. Read once; `None` when the MAC is unavailable (the eFuse read
/// failed, a bad CRC, or it read as zeros): status `id` is `null` then and
/// the TXT record has no `id`.
#[cfg_attr(target_arch = "xtensa", optimize(size))]
pub fn panel_id() -> Option<&'static str> {
    static ID: std::sync::OnceLock<Option<String>> = std::sync::OnceLock::new();
    ID.get_or_init(|| {
        let mut mac = [0u8; 6];
        // SAFETY: writes six bytes into `mac`.
        let r = unsafe { esp_idf_sys::esp_efuse_mac_get_default(mac.as_mut_ptr()) };
        if r != esp_idf_sys::ESP_OK {
            log::warn!("panel id: the eFuse base MAC did not read ({r})");
            return None;
        }
        opendmd_core::panel_id::from_mac(&mac)
    })
    .as_deref()
}

/// `FW_VERSION` at build time (`build.rs`: `OPENDMD_FW_VERSION`, else the
/// crate's version).
pub const BUILD_VERSION: &str = env!("OPENDMD_FW_VERSION");

/// The running firmware's version, as the bootloader records it in the app
/// descriptor (`"<version> 4mb"` for `make fw-release`, `git describe` for a
/// bench build).
pub fn running_version() -> String {
    // SAFETY: `esp_app_get_description` returns a pointer into the app image
    // header, which is mapped for the life of the program.
    unsafe {
        let desc = esp_idf_sys::esp_app_get_description();
        if desc.is_null() {
            return "unknown".to_string();
        }
        std::ffi::CStr::from_ptr((*desc).version.as_ptr())
            .to_string_lossy()
            .into_owned()
    }
}

/// Free byte-addressable heap, in bytes.
///
/// `esp_get_free_heap_size` is `MALLOC_CAP_DEFAULT`, so the 27 KB IRAM-only
/// region does not inflate it — this is memory a `Vec<u8>` could actually use.
/// Both the display loop and the HTTP handlers read it: the loop to report the
/// floor, the handlers to decide whether they can afford to serve at all.
#[cfg(not(esp32s3))]
pub fn free_heap() -> u32 {
    // SAFETY: an argument-free read of ESP-IDF's heap accounting.
    unsafe { esp_idf_sys::esp_get_free_heap_size() }
}

/// The S3's: internal RAM only. Its PSRAM is in the heap too
/// (`esp_get_free_heap_size` counts it), but `malloc` never takes it
/// (sdkconfig.s3, `CONFIG_SPIRAM_USE_CAPS_ALLOC`: a `Vec` is internal; only
/// IDF's own caps allocations and the WiFi driver's and lwIP's buffers,
/// `CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP`, land there), so the gates that
/// read this (transitions, the still cache, the 503s) must not count it.
/// It does count the ~7 KB of RTC fast memory in the heap, which `malloc`
/// takes but DMA cannot: the `s3mem` line has the DMA-capable figure, and
/// the card path needs none of it (`cardspeed`'s own bounce sector).
#[cfg(esp32s3)]
pub fn free_heap() -> u32 {
    // SAFETY: a read-only query with a capability mask argument.
    unsafe { esp_idf_sys::heap_caps_get_free_size(INTERNAL_8BIT) as u32 }
}

/// Internal, byte-addressable: what `malloc` takes on the S3.
#[cfg(esp32s3)]
const INTERNAL_8BIT: u32 = esp_idf_sys::MALLOC_CAP_INTERNAL | esp_idf_sys::MALLOC_CAP_8BIT;

/// A heap query's capabilities as the classic asks them, made internal-only
/// on the S3, where `MALLOC_CAP_8BIT` and `MALLOC_CAP_DEFAULT` take in the
/// PSRAM pool too (8 MB), which no gate or diagnostic means. The classic's
/// are returned as they are.
#[inline(always)]
#[allow(dead_code)] // (its callers are all behind features: psi, heapmap, emu-census)
pub const fn internal(caps: u32) -> u32 {
    #[cfg(esp32s3)]
    return caps | esp_idf_sys::MALLOC_CAP_INTERNAL;
    #[cfg(not(esp32s3))]
    caps
}

/// Lowest free heap since boot: IDF's sum of each region's own minimum on
/// the classic (`esp_get_minimum_free_heap_size`, as before), internal RAM
/// only on the S3 (that sum there takes in the PSRAM pool's 8 MB).
pub fn min_free_heap() -> u32 {
    #[cfg(not(esp32s3))]
    // SAFETY: an argument-free read of ESP-IDF's heap accounting.
    return unsafe { esp_idf_sys::esp_get_minimum_free_heap_size() };
    #[cfg(esp32s3)]
    // SAFETY: a read-only query with a capability mask argument.
    unsafe {
        esp_idf_sys::heap_caps_get_minimum_free_size(INTERNAL_8BIT) as u32
    }
}

/// Largest single allocation currently possible from byte-addressable heap
/// (internal only on the S3, as [`free_heap`]).
pub fn largest_free_block() -> usize {
    #[cfg(not(esp32s3))]
    let caps = esp_idf_sys::MALLOC_CAP_8BIT;
    #[cfg(esp32s3)]
    let caps = INTERNAL_8BIT;
    // SAFETY: a read-only query with a capability mask argument.
    unsafe { esp_idf_sys::heap_caps_get_largest_free_block(caps) }
}

/// The phosphor glow holds its 12 KB copy now (`/api/status` `glow_held`).
/// A flag the main loop sets rather than a [`Status`] field, so the looks
/// pass costs the status object no heap; `look` and `glow` are read from
/// the settings.
pub static GLOW_HELD: AtomicBool = AtomicBool::new(false);

/// What a held buffer's [`opendmd_core::heap_hold::Hold`] says, for
/// `/api/status` (written by the main loop, read by the handlers): its last
/// give-back (why, the free heap just before, when), how many, the lowest
/// free heap while held since the take, and when it may be taken again.
/// Times in ms since boot.
pub struct HoldNote {
    cause: AtomicU8,
    heap: AtomicU32,
    at_ms: AtomicU32,
    count: AtomicU32,
    low: AtomicU32,
    back_ms: AtomicU32,
}

impl HoldNote {
    pub const fn new() -> HoldNote {
        HoldNote {
            cause: AtomicU8::new(0),
            heap: AtomicU32::new(0),
            at_ms: AtomicU32::new(0),
            count: AtomicU32::new(0),
            low: AtomicU32::new(0),
            back_ms: AtomicU32::new(0),
        }
    }

    /// From `hold` at `now` (since boot).
    #[cfg_attr(not(feature = "psi"), allow(dead_code))] // (no look without Formulas)
    pub fn note(&self, hold: &opendmd_core::heap_hold::Hold, now: Duration) {
        use std::sync::atomic::Ordering::Relaxed;
        if let Some(y) = hold.last_yield() {
            self.cause.store(y.cause.as_u8(), Relaxed);
            self.heap.store(y.free, Relaxed);
            self.at_ms.store(y.at.as_millis() as u32, Relaxed);
        }
        self.count.store(hold.yields(), Relaxed);
        self.low.store(hold.low().unwrap_or(0), Relaxed);
        let back = hold.waiting(now).map_or(0, |w| (now + w).as_millis() as u32);
        self.back_ms.store(back, Relaxed);
    }

    /// `null`, or `{"cause","heap","ago_s","count"}`: the last give-back.
    pub fn yielded_json(&self) -> String {
        use std::sync::atomic::Ordering::Relaxed;
        let Some(cause) = opendmd_core::heap_hold::Cause::from_u8(self.cause.load(Relaxed)) else {
            return "null".to_string();
        };
        let ago = now_ms().saturating_sub(self.at_ms.load(Relaxed)) / 1000;
        format!(
            r#"{{"cause":"{}","heap":{},"ago_s":{ago},"count":{}}}"#,
            cause.name(),
            self.heap.load(Relaxed),
            self.count.load(Relaxed)
        )
    }

    /// The lowest free heap while held since the take (0: not held).
    pub fn low(&self) -> u32 {
        self.low.load(std::sync::atomic::Ordering::Relaxed)
    }

    /// Seconds until it may be taken again (0: not waiting).
    pub fn back_in_s(&self) -> u32 {
        let back = self.back_ms.load(std::sync::atomic::Ordering::Relaxed);
        back.saturating_sub(now_ms()).div_ceil(1000)
    }
}

/// Milliseconds since boot (wraps after 49 days; the notes' ages are short).
fn now_ms() -> u32 {
    (crate::uclock::now_us() / 1000) as u32
}

/// The display loop's command handling (step 1: what the HTTP handlers
/// asked), timed: (loops that handled one, µs in all (wrapping), the
/// longest µs). It runs on CPU1 between frames, before the next frame's
/// start: a long one is a late start.
pub static CMD_LOOPS: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
pub static CMD_US: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
pub static CMD_MAX_US: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);

/// `display.commands`: `{n, us, max_us}` ([`CMD_LOOPS`]).
pub fn commands_json() -> String {
    use std::sync::atomic::Ordering::Relaxed;
    format!(
        r#"{{"n":{},"us":{},"max_us":{}}}"#,
        CMD_LOOPS.load(Relaxed),
        CMD_US.load(Relaxed),
        CMD_MAX_US.load(Relaxed)
    )
}

/// Frames whose status publish was skipped because `/api/status` held the
/// lock (the display never waits on CPU0): `display.publish_skipped`.
pub static PUBLISH_SKIPPED: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
/// The main task's stack high-water mark (bytes never used), for a probe
/// build's `/api/status` `heap.main_stack`.
/// Pixels pushed to the panel since boot (every push: frames, glow steps,
/// repaints), for a probe build's `/api/status` `heap.pushed`.
#[cfg(feature = "probe")]
pub static PIXELS_PUSHED: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
#[cfg(feature = "probe")]
pub static MAIN_STACK_UNUSED: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);

/// Safe start (`main.rs` `SafeStart`): the uptime second at which the
/// brightness ceiling lifts from `min(max_brightness, BRIGHTNESS_SAFE_MAX)`
/// to `max_brightness`, 0 once it has (`/api/status` `safe_start_until`).
pub static SAFE_START_UNTIL: AtomicU32 = AtomicU32::new(0);
/// The network worker has published an address (joined the WiFi, or raised
/// the setup AP): safe start's window is counted from here too.
pub static NET_UP: AtomicBool = AtomicBool::new(false);

/// A transition between GIFs is running (the main task's, once a tick):
/// for the restart record's activity word (`restarts::activity_now`).
pub static TRANSITIONING: AtomicBool = AtomicBool::new(false);
/// The playing playlist's index is in RAM (the card refused its `.idx`):
/// for the activity word too.
pub static INDEX_IN_RAM: AtomicBool = AtomicBool::new(false);

/// The prepared copy the player opened ahead for the next file
/// (`Engine::ahead_step`, `sd::SdSource::open_ahead`), as
/// `layout::prepared_key` of its card path (no mount point); 0 for none. Set
/// when the copy opens and cleared when that handle closes
/// (`frametime::Counted`), so it covers the copy while it waits and while it
/// plays. The handlers that replace or delete a file check it
/// (`http::release_for_write`), as they check the path on screen: FAT must not
/// have an open file replaced or unlinked. A key, not the path, so setting
/// it allocates nothing on the display loop.
///
/// `SeqCst` on both sides, with `cache_builder::busy()`'s count: a handler
/// takes `busy()` and then reads this, the open stores this and then reads
/// `transfer_in_flight()` (giving up if it is set), so either the handler
/// sees the key and asks for the copy back, or the open sees the transfer
/// and opens nothing.
pub static AHEAD_KEY: AtomicU32 = AtomicU32::new(0);

/// Whether `fs_path` (under the mount point) is the copy opened ahead, or
/// the GIF whose copy it is: a handler given a GIF's path that touches its
/// copy too (a delete, a `forget`, a move) must have both let go.
pub fn is_ahead(fs_path: &str) -> bool {
    use opendmd_core::layout::{cache_path, prepared_key};
    let key = AHEAD_KEY.load(Ordering::SeqCst);
    if key == 0 {
        return false;
    }
    let rel = fs_path
        .strip_prefix(crate::config::SD_MOUNT)
        .unwrap_or(fs_path);
    prepared_key(rel) == key || cache_path(rel).is_some_and(|c| prepared_key(&c) == key)
}

/// The player's health and what it is doing, as `/api/status` reports it.
#[derive(Clone, Debug)]
pub struct Status {
    pub version: &'static str,
    pub uptime_secs: u64,
    pub ip: String,
    pub wifi: &'static str,
    pub hostname: String,
    /// The name mDNS actually answers to (`net_worker`): `hostname` unless
    /// another device had it first and mDNS took `<hostname>-2`; "" while
    /// mDNS is not running.
    pub mdns: String,
    // Now playing
    pub ordinal: u64,
    /// The engine's own string, shared (an inline Formula's is up to 6 KB).
    pub path: opendmd_core::SharedStr,
    pub title: String,
    /// What plays next, once the engine has picked it (`Engine::ahead_path`;
    /// empty until then).
    pub next: String,
    /// A GIF or Formula played by hand and kept on the panel until
    /// something else plays (`opendmd_core::hand_picked`): its start and
    /// path (`opendmd_core::keep`, the rule). Reported only while that
    /// start is on screen.
    pub kept: Option<opendmd_core::keep::Kept>,
    /// A kept start the last rebuild of the same playlist let go, to play
    /// again, kept, before the new engine's first tick (`rebuild`).
    pub carry: Option<opendmd_core::SharedStr>,
    /// The `seed` the Formula on screen opened with (Q16.16, 0..1), set
    /// at each start (`Engine::seed`); `None` for anything else.
    pub seed: Option<i32>,
    /// The Formula sent to the panel (`@formula:~sent`): the ordinal of
    /// the start that plays it and the CRC-32 of its compiled bytes (a
    /// live edit: the same start, the edit's bytes). Reported only while
    /// that start is on screen.
    pub sent: Option<(u64, u32)>,
    pub paused: bool,
    /// The main loop's clock (`Duration`s below are since this); a handler
    /// reads it to stamp `t_ms` and to extrapolate the position.
    pub epoch: crate::uclock::Epoch,
    /// The frame on the glass: where it starts in the file's timeline
    /// (`NowPlaying::elapsed`, loops included), its 1-based number in the
    /// file, when it went up (after the blit) and when the next one is due.
    /// Written by the display loop with the other per-frame fields, from
    /// values it already holds; `/api/status` turns them into `elapsed_ms`
    /// as of the moment it is built, so the loop does no extra work for it.
    pub frame_elapsed: Duration,
    pub frame: u64,
    pub frame_shown_at: Duration,
    pub frame_due_at: Duration,
    /// When the pause began (valid while `paused`): the position is frozen
    /// there.
    pub paused_at: Duration,
    pub entries: usize,
    /// The manifest actually in play (filesystem path), as of the last
    /// playlist build: `/sdcard/filelist.txt` for `set` = `""`. Always a list
    /// of GIF paths; prepared copies are resolved per file by `SdSource`.
    pub manifest: String,
    /// `"building"` while the main task is (re)building the playlist index —
    /// several seconds for the stock card, during which a config PUT or a
    /// manifest install is waiting for its reply — `"ready"` once an engine is
    /// playing, `"unavailable"` if the last build failed (no card, no
    /// manifest, nothing matched) and the loop is retrying.
    pub index_state: &'static str,
    // Heap: `floor` is our own sampled low-water mark, which is the one to
    // trust; `idf_min` is esp_get_minimum_free_heap_size(), printed only so the
    // discrepancy stays visible (it is the sum of each region's own minimum).
    pub heap_free: u32,
    pub heap_floor: u32,
    pub heap_idf_min: u32,
    /// Who was running on each core, and the largest free block, when
    /// `heap_floor` was reached — a hint (`frametime::FloorAt`).
    pub heap_floor_at: Option<crate::frametime::FloorAt>,
    // The display's health. These three are the acceptance metrics for the
    // networking phase: if serving files costs the panel anything, it shows up
    // here first.
    pub refresh_hz: u8,
    pub deadline_misses: u64,
    pub worst_lateness_ms: u64,
    /// The misses by cause and by lateness (`frametime`).
    pub misses: crate::frametime::Misses,
    pub gifs_started: u64,
    pub sd_mounted: bool,
    /// The mounted card's filesystem answered the boot task's probe (a
    /// `read_dir` of the root). False with `sd_mounted` true: a card that
    /// mounts at the SD level whose filesystem cannot be read (exFAT, a
    /// 64 GB card as sold), which is never handed to the player.
    pub sd_readable: bool,
    pub sd_capacity_bytes: u64,
    /// Which card this is (`opendmd_core::card::identity`: CID serial,
    /// volume serial and label, size), for off-card stores (the web app's
    /// thumbnails) to keep one card's things from another's. `None` with no
    /// readable card.
    pub sd_card_id: Option<String>,
    /// Why the card is not mounted (the last attempt's error), why a
    /// mounted one cannot be read, or why it stopped (a card failure).
    pub sd_error: Option<String>,
    /// Mount attempts so far (1 on a normal boot).
    pub sd_attempts: u32,
    /// A format of the unreadable card is asked for or running (`POST
    /// /api/card/format` sets it, the boot task clears it when done).
    pub sd_formatting: bool,
    /// Why the last format failed, until the next one is asked for.
    pub sd_format_error: Option<String>,
    /// Why the chip last reset (`esp_reset_reason`), e.g. `panic`, `poweron`.
    pub reset_reason: &'static str,
    /// The playlist's resolved overrides (`.meta`).
    pub overrides: usize,
    // The schedule, as last applied by the main loop.
    /// `"normal"`, `"dim"` or `"off"` (night mode).
    pub mode: &'static str,
    /// When night mode ends, `"HH:MM"` local.
    pub mode_until: Option<String>,
    /// The rule in force (by position), the playlist it chose (`None`: the
    /// saved one) and when it ends.
    pub rule: Option<usize>,
    pub rule_set: Option<String>,
    pub rule_until: Option<String>,
    /// While a manual wake has the schedule suspended: until when, `"HH:MM"`.
    pub wake_until: Option<String>,

    /// The zone's display name (`Europe/Dublin`).
    pub tz_name: String,
    /// The panel timing: saved, running, a trial and its deadline, a staged
    /// trial (`/api/config` `panel*`), published by the main task.
    pub panel: opendmd_core::panel_timing::Tuner,
    /// Recently played (`opendmd_core::history`): the main loop records each
    /// start with the path above; `/api/status?recent=1` lists it and
    /// [`Command::Back`] steps through it. ~16 B here, 640 B of text from the
    /// first start.
    pub recent: opendmd_core::history::History,
}

impl Status {
    pub fn new(version: &'static str, hostname: String, epoch: crate::uclock::Epoch) -> Self {
        Status {
            version,
            uptime_secs: 0,
            ip: String::new(),
            wifi: "disconnected",
            hostname,
            mdns: String::new(),
            ordinal: 0,
            path: Default::default(),
            title: String::new(),
            next: String::new(),
            kept: None,
            carry: None,
            seed: None,
            sent: None,
            paused: false,
            epoch,
            frame_elapsed: Duration::ZERO,
            frame: 0,
            frame_shown_at: Duration::ZERO,
            frame_due_at: Duration::ZERO,
            paused_at: Duration::ZERO,
            entries: 0,
            manifest: String::new(),
            index_state: "building",
            heap_free: 0,
            heap_floor: 0,
            heap_idf_min: 0,
            heap_floor_at: None,
            refresh_hz: 0,
            deadline_misses: 0,
            worst_lateness_ms: 0,
            misses: Default::default(),
            gifs_started: 0,
            sd_mounted: false,
            sd_readable: false,
            sd_capacity_bytes: 0,
            sd_card_id: None,
            sd_error: None,
            sd_attempts: 0,
            sd_formatting: false,
            sd_format_error: None,
            reset_reason: "unknown",
            overrides: 0,
            mode: "normal",
            mode_until: None,
            rule: None,
            rule_set: None,
            rule_until: None,
            wake_until: None,
            tz_name: String::new(),
            panel: opendmd_core::panel_timing::Tuner::boot(None, None),
            recent: opendmd_core::history::History::new(),
        }
    }
}

impl Status {
    /// A card the device can use: mounted, and its filesystem readable.
    pub fn sd_usable(&self) -> bool {
        self.sd_mounted && self.sd_readable
    }

    /// Where the file on screen is, in its own timeline, at `t` (since
    /// `epoch`): the frame's start plus the time it has been up, but never
    /// past its hold — a frame that is late (a deadline miss) is still the
    /// one on the glass, so the position waits with it. Frozen while paused.
    pub fn position_at(&self, t: Duration) -> Duration {
        if self.frame == 0 {
            return Duration::ZERO;
        }
        let at = if self.paused { self.paused_at } else { t };
        let hold = self.frame_due_at.saturating_sub(self.frame_shown_at);
        self.frame_elapsed + at.saturating_sub(self.frame_shown_at).min(hold)
    }
}

/// Where the playlist index a command ended up with came from.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum IndexSource {
    /// `<manifest>.idx` was already on the card and current for this manifest
    /// length and filter; nothing was rebuilt.
    Loaded,
    /// A fresh `<manifest>.idx` was written (one streaming pass over the
    /// manifest) and renamed into place.
    Built,
    /// The card would not take the `.idx` (read-only, full), so the offsets are
    /// held in RAM as before — ~40 KB for the stock card.
    InRam,
}

impl IndexSource {
    pub fn as_str(self) -> &'static str {
        match self {
            IndexSource::Loaded => "loaded",
            IndexSource::Built => "built",
            IndexSource::InRam => "in-ram",
        }
    }
}

/// What came of a command that changes the playlist.
///
/// Every playlist change is applied in place now: the index lives on the card
/// (`<manifest>.idx`), so rebuilding it needs a 1 KB read buffer and a 2 KB
/// write buffer rather than the ~64 KB contiguous block the old in-RAM index
/// passed through — which is what used to force a reboot once WiFi was up.
/// `index` and `index_ms` say how the catalog was obtained and how long the
/// display was held for it.
#[derive(Clone, Copy, Debug)]
pub struct Applied {
    pub entries: usize,
    pub index: Option<IndexSource>,
    pub index_ms: u64,
    /// Overrides resolved into the playlist (its `.meta`), when rebuilt.
    pub overrides: usize,
    /// A `Command::ApplyConfig`'s application by the main task, in order
    /// ([`next_apply_seq`]; 0 for anything else): its handler's
    /// `http::commit_config` takes its brightness and playlist only if
    /// nothing applied later already went into the shared copy.
    pub seq: u32,
}

impl Applied {
    /// Nothing was rebuilt; `entries` is what the running engine already had.
    pub fn unchanged(entries: usize) -> Self {
        Applied {
            entries,
            index: None,
            index_ms: 0,
            overrides: 0,
            seq: 0,
        }
    }
}

/// The main task's settings applications that may change the brightness or
/// the playlist (`ApplyConfig`, `RemoteConfig`, a playlist healed), counted
/// in the order it applies them.
static APPLY_SEQ: AtomicU32 = AtomicU32::new(0);
/// The application whose brightness, and whose playlist, the shared copy
/// holds (written under the shared settings' lock).
static SHARED_SEQ_BRIGHTNESS: AtomicU32 = AtomicU32::new(0);
static SHARED_SEQ_SET: AtomicU32 = AtomicU32::new(0);
/// A value [`share_applied`] put in the shared copy and the card's copy not
/// scheduled for it yet: 1 a brightness (saved once commands stop), 2 a
/// playlist (saved at once). Taken by Remote control's turn
/// ([`take_card_due`]), so the card's copy never depends on a command's
/// answer reaching its handler (withdrawn, waited out, or an error after
/// the settings were applied).
static SHARED_CARD_DUE: std::sync::atomic::AtomicU8 = std::sync::atomic::AtomicU8::new(0);

/// Remote control's turn: how soon the card's copy is due for values
/// [`share_applied`] put in the shared copy since the last call, if any.
#[cfg(feature = "connect")]
pub fn take_card_due() -> Option<Duration> {
    match SHARED_CARD_DUE.swap(0, Ordering::Relaxed) {
        0 => None,
        1 => Some(crate::config::REMOTE_SAVE_AFTER),
        _ => Some(Duration::ZERO),
    }
}

/// The emulator's Connect image only: the main task's next loop holds its
/// commands this long (ms) before taking them (`POST
/// /api/test/clock?main_hold=N`): a command waiting past its answer window.
#[cfg(feature = "connect-test")]
pub static MAIN_HOLD_MS: AtomicU32 = AtomicU32::new(0);

/// The main task: the next application's number.
pub fn next_apply_seq() -> u32 {
    APPLY_SEQ.fetch_add(1, Ordering::Relaxed).wrapping_add(1)
}

/// The main task: a brightness or playlist it has just applied by itself
/// (Remote control's, or the saved playlist healed), into the shared copy
/// at once, so `GET /api/config`, Remote control's status and a LAN `PUT`
/// copied from it see the value in force, and only that: a remote value
/// the player refused (or has not taken yet) is never in the shared copy,
/// so never saved to the card. (One short lock, on Remote control's
/// commands and a heal only: a LAN `PUT` takes none on the display core.)
pub fn share_applied(shared: &std::sync::Mutex<crate::nvs_config::Settings>, seq: u32, brightness: Option<u8>, set: Option<&str>) {
    let mut s = shared.lock().unwrap_or_else(|p| p.into_inner());
    if let Some(v) = brightness {
        s.brightness = v;
        SHARED_SEQ_BRIGHTNESS.store(seq, Ordering::Relaxed);
        SHARED_CARD_DUE.fetch_max(1, Ordering::Relaxed);
    }
    if let Some(x) = set {
        if s.set != x {
            s.set.clear();
            s.set.push_str(x);
        }
        SHARED_SEQ_SET.store(seq, Ordering::Relaxed);
        SHARED_CARD_DUE.fetch_max(2, Ordering::Relaxed);
    }
}

/// `http::commit_config`, under the shared settings' lock (`live`): the
/// request's brightness and playlist (`next`, applied as `seq`) go in only
/// if it named them and nothing applied after it is in the shared copy
/// already; otherwise the shared copy's, which are the ones in force.
pub fn commit_applied(next: &mut crate::nvs_config::Settings, live: &crate::nvs_config::Settings, named: Named, seq: u32) {
    // (Sequence order, wrapping: `seq` is newer if it is ahead.)
    let newer = |have: u32| (seq.wrapping_sub(have) as i32) > 0;
    if named.has(Named::BRIGHTNESS) && newer(SHARED_SEQ_BRIGHTNESS.load(Ordering::Relaxed)) {
        SHARED_SEQ_BRIGHTNESS.store(seq, Ordering::Relaxed);
    } else {
        next.brightness = live.brightness.min(next.max_brightness);
    }
    if named.has(Named::SET) && newer(SHARED_SEQ_SET.load(Ordering::Relaxed)) {
        SHARED_SEQ_SET.store(seq, Ordering::Relaxed);
    } else if next.set != live.set {
        next.set.clone_from(&live.set);
    }
}

/// The reply channel every command that changes state carries.
pub type Reply = mpsc::Sender<Result<Applied, String>>;

/// The settings a [`Command::ApplyConfig`] left behind (the ones it
/// replaced, or the request's own when refused), handed back for the
/// handler to drop on CPU0 ([`drop_spent`]): a PUT frees nothing on the
/// display core.
static SPENT: std::sync::atomic::AtomicPtr<crate::nvs_config::Settings> =
    std::sync::atomic::AtomicPtr::new(std::ptr::null_mut());

/// The main task: leave `spent` for the handler (one left uncollected is
/// dropped here).
pub fn spend(spent: Box<crate::nvs_config::Settings>) {
    let prev = SPENT.swap(Box::into_raw(spent), Ordering::AcqRel);
    if !prev.is_null() {
        // SAFETY: only `spend` stores, always from `Box::into_raw`; the
        // swap took it out, so nothing else holds it.
        drop(unsafe { Box::from_raw(prev) });
    }
}

/// The handler, once replied to: drop what the main task left.
pub fn drop_spent() {
    let p = SPENT.swap(std::ptr::null_mut(), Ordering::AcqRel);
    if !p.is_null() {
        // SAFETY: as in `spend`.
        drop(unsafe { Box::from_raw(p) });
    }
}

/// The error [`Command::ApplyConfig`] replies with when the requested set's
/// manifest does not open; the handler turns exactly this into a 404.
pub const SET_NOT_FOUND: &str = "set not found";

/// How [`Command::ApplyConfig`]'s reply starts when a platform filter would
/// leave the playlist empty (the filter follows; nothing was saved): the
/// handler turns it into a 400.
pub const FILTER_EMPTY: &str = "no GIFs in the playlist match the platform filter";

/// How [`Command::ApplyConfig`]'s reply starts when `look_formula` does
/// not compile or is too heavy to draw over GIFs (then the compiler's
/// sentence; nothing was saved): the handler turns it into a 400.
pub const LOOK_FORMULA_BAD: &str = "look_formula: ";

/// The same for `boot_formula`: it does not build as the start-up show.
pub const BOOT_FORMULA_BAD: &str = "boot_formula: ";

/// Why [`Command::PlayNow`] did not start the file. Each carries the message.
#[derive(Debug)]
pub enum PlayError {
    /// The file did not open (404); what was on screen keeps playing.
    NotFound(String),
    /// It opened but is not a GIF (415); the schedule moves on.
    Unplayable(String),
    /// There is no playlist running to interrupt (503).
    NoPlaylist,
    /// A formula that does not compile, or is too heavy (400): the
    /// compiler's sentence.
    BadFormula(String),
    /// A live edit (`"live":true`) found no formula on screen any more: the
    /// schedule moved on (409); nothing was played.
    MovedOn,
}

/// Work for the main task. Everything the web API can change goes through here.
pub enum Command {
    /// End the current GIF at the next tick.
    Skip,
    /// Let go of the copy opened ahead and, with `screen`, of the file on
    /// screen (a handler is about to replace, rename or delete one:
    /// `http::release_for_write`, whose write intents keep them from being
    /// opened again meanwhile): the picture stays, and the next tick opens
    /// the next file (the pick opened ahead stays the pick). Answered once
    /// the handles are closed; the sender wakes the loop from its frame's
    /// sleep (`wake::kick`), so a long frame delay is not waited out.
    Release { screen: bool, reply: mpsc::Sender<()> },
    /// Toggle pause and report the resulting state.
    TogglePause(mpsc::Sender<bool>),
    /// Play this card-absolute path (`/gifs/…`; its prepared copy if there is
    /// one, exactly as for a playlist entry) now, then carry on
    /// with the schedule (`Engine::play_now`). The open happens on the main
    /// task, between frames; the reply is `Err` if it failed, in which case
    /// what was on screen keeps playing.
    PlayNow {
        path: String,
        /// Only change a formula already on screen (a live edit), else
        /// [`PlayError::MovedOn`].
        live: bool,
        /// Draw the formula over the file on screen instead of playing it
        /// (`formula_look::Looks::show_over`; `""` takes it off).
        over: bool,
        /// The editor's Formula, compiled (`POST /api/play/formula`), and
        /// its CRC-32 (made by the handler, on CPU0): held as the sent one
        /// (`synth::set_sent`) before `path` (`@formula:~sent?…`) plays;
        /// the CRC is `now_playing.sent` while it is on screen.
        psb: Option<(Vec<u8>, u32)>,
        reply: mpsc::Sender<Result<(), PlayError>>,
    },
    /// Previous: play the entry of Recently played one older than the one on
    /// screen (`History::back`), like `PlayNow`; `NotFound` if there is none.
    Back(mpsc::Sender<Result<(), PlayError>>),
    /// Persist a new configuration and apply what can be applied live.
    ///
    /// NVS is owned by the main task, so the handler cannot write it itself.
    /// Brightness is one FFI call and dwell is a setter on the running engine;
    /// a change of platform filter, active set or shuffle mode rebuilds the
    /// engine, and a change of WiFi credentials only takes effect at the next
    /// boot. Replies `Ok(entries)` or `Err(message)`.
    ///
    /// A set change is checked **before anything is saved**: the new manifest
    /// is opened first and, if it will not open, the reply is
    /// [`SET_NOT_FOUND`] with NVS and the running engine untouched. (Saving
    /// first used to leave the board with no playlist, retrying forever,
    /// across reboots.) So is a platform filter that would leave the
    /// playlist empty: built first, and if it matches nothing the previous
    /// playlist is rebuilt and the reply is [`FILTER_EMPTY`], nothing saved.
    ///
    /// `panel` is the request's panel-timing operation (`panel`,
    /// `panel_confirm`), carried out after the save (`Tuner::apply`); a
    /// confirm with no trial running is refused first with
    /// [`opendmd_core::panel_timing::NO_TRIAL`], nothing saved.
    ApplyConfig {
        settings: Box<crate::nvs_config::Settings>,
        panel: Option<opendmd_core::panel_timing::PanelOp>,
        /// The fields the request named ([`Named`]). Each one it did not
        /// name is the main task's own ([`keep_unnamed`]): `settings` is
        /// its sender's copy, which may be stale.
        named: Named,
        /// Only `settings.set` is asked (Remote control's playlist): the
        /// rest is this task's own settings as they are when it is taken,
        /// so nothing queued before it is overwritten.
        only_set: bool,
        reply: Reply,
    },
    /// Rebuild the engine and its on-card index — a fresh streaming pass over
    /// the manifest even if the `.idx` looks current, done between GIFs and
    /// never on the httpd task.
    Reindex(Reply),
    /// Swap an uploaded manifest into place and reindex.
    ///
    /// The engine holds `dest` (and `dest.idx`) open, so the httpd task must
    /// not touch them: it streams the upload to `temp` and hands the swap over
    /// here, where the engine is dropped first, the stale `.idx` is deleted,
    /// and only then is the manifest replaced. Replies `Ok(entries)` or
    /// `Err(message)`.
    InstallManifest {
        temp: String,
        dest: String,
        reply: Reply,
    },
    /// Put a playlist's overrides file (`.meta`) in place — `temp` renamed
    /// over `dest` — or remove it (`temp: None`), then reindex if it belongs
    /// to the playlist in play. Exactly the manifest install's sequence
    /// (engine dropped, `.idx` removed first), because the index carries the
    /// resolved overrides and a fingerprint of this file.
    InstallMeta {
        temp: Option<String>,
        dest: String,
        reply: Reply,
    },
    /// Store a new schedule (validated JSON, `""` = none) in NVS and
    /// evaluate it at once.
    ///
    /// (Every reply here is a [`Reply`]: each distinct channel type costs
    /// several KB of code, and the image is close to its slot.)
    /// The schedule, parsed by the handler (CPU0): the main task takes it
    /// as it is.
    SetSchedule {
        json: String,
        parsed: Box<opendmd_core::schedule::Schedule>,
        reply: Reply,
    },
    /// Suspend the schedule for this many minutes (0 resumes it now). The
    /// local `"HH:MM"` it lasts until is in `Status::wake_until` by the time
    /// the reply is sent.
    Wake { minutes: u32, reply: Reply },
    /// `POST /api/panel/test`: start (or restart) the panel-timing test of
    /// this setting, or end it (`None`), putting back what ran before
    /// (`opendmd_core::panel_test`). Refused during a panel trial
    /// ([`opendmd_core::panel_test::TRIAL_RUNNING`]) or with the panel off
    /// for the night ([`opendmd_core::panel_test::PANEL_OFF`]).
    PanelTest {
        setting: Option<opendmd_core::panel_test::Setting>,
        reply: Reply,
    },
    /// Follow RePlayOS: what the network worker's poller decided (attract,
    /// a game started, its context index is ready, back to normal). No
    /// reply; see `follow::Runner`.
    Follow(crate::follow::Event),
    /// Remote control's flash write (the switch, the identity, the
    /// controller list, the name: `connect::Store`), made here because
    /// NVS is the main task's. Answered `Ok` once written.
    #[cfg(feature = "connect")]
    ConnectStore { what: Box<crate::connect::Store>, reply: Reply },
    /// Remote control's brightness: only that field, applied onto this
    /// task's own settings (never a copy of all of them, which a LAN change
    /// made meanwhile would lose); live at once, saved once commands stop
    /// (`REMOTE_SAVE_AFTER`). (A playlist is `ApplyConfig` with `only_set`.)
    #[cfg(feature = "connect")]
    RemoteConfig { brightness: u8, reply: Reply },
    /// Remote control's screen (the pairing QR code, "Remote control
    /// added"), made on CPU0 by the network worker, drawn instead of
    /// playing while it is up; `None` takes it down. No reply.
    #[cfg(feature = "connect")]
    ConnectScreen(Option<Box<crate::connect::Screen>>),
}

/// The settings fields a configuration request named (`Command::ApplyConfig`,
/// `http::commit_config`). A field it did not name keeps the value in force
/// when it is applied ([`keep_unnamed`]): the request's copy of it may be
/// stale. The look's and the start-up show's Formula (deleted since the copy
/// was taken: `formula_look::file_changed`); Remote control's brightness and
/// playlist (applied by the main task after the request's copy was taken: a
/// LAN change of another field must not undo them; and a named one is
/// committed only if nothing applied after it is in the shared copy,
/// [`commit_applied`]).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Named(u8);

impl Named {
    pub const NONE: Named = Named(0);
    pub const LOOK: Named = Named(1);
    pub const BOOT: Named = Named(2);
    /// The brightness itself (a new ceiling alone keeps the brightness in
    /// force, under it).
    pub const BRIGHTNESS: Named = Named(4);
    pub const SET: Named = Named(8);

    pub fn has(self, f: Named) -> bool {
        self.0 & f.0 != 0
    }

    #[must_use]
    pub fn with(self, f: Named, on: bool) -> Named {
        if on {
            Named(self.0 | f.0)
        } else {
            self
        }
    }
}

/// `next`'s fields `named` does not name, taken from `own` (the settings in
/// force).
pub fn keep_unnamed(next: &mut crate::nvs_config::Settings, own: &crate::nvs_config::Settings, named: Named) {
    if !named.has(Named::LOOK) && next.look_formula != own.look_formula {
        next.look_formula.clone_from(&own.look_formula);
    }
    if !named.has(Named::BOOT) && next.boot_formula != own.boot_formula {
        next.boot_formula.clone_from(&own.boot_formula);
    }
    if !named.has(Named::BRIGHTNESS) {
        next.brightness = own.brightness.min(next.max_brightness);
    }
    if !named.has(Named::SET) && next.set != own.set {
        next.set.clone_from(&own.set);
    }
}
