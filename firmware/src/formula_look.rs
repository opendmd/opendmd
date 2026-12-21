//! The Formula look: a Psi formula drawn over whatever the player shows
//! (`opendmd_core::fx_psi::FormulaLook`), from two places —
//!
//! - the **Look setting's formula** (`look_formula` in `/api/config`, kept
//!   in NVS): over every GIF, transition and title card, until it is cleared;
//! - **Show on panel, over the GIF** from the Formulas editor (`POST
//!   /api/play` with `"over":true`): over the file on screen until the
//!   playlist moves on to another (the same lifetime as Show on panel),
//!   in place of the setting's meanwhile, followed by live edits;
//! - **a GIF's own Formula** (`/formulas/gifs/<folder>/<name>.psi` for
//!   `/gifs/<folder>/<name>.gif`, `opendmd_core::layout::gif_formula`):
//!   over that GIF whenever it plays, on the GIF's clock
//!   (`FormulaLook::for_gif`), in place of the setting's (whose program is
//!   let go meanwhile: no room for two on the classic ESP32; built again
//!   at the next file). Found in memory (`gif_formulas`), read from the
//!   card just after the GIF's first frame goes up (so that frame is never
//!   late for it): it joins at the GIF's position, in step. The editor's
//!   formula over the GIF wins over it. The same hold policy and floors.
//!
//! Where it goes in the frame: decode (or a transition's step) → **the
//! formula** → `Panel::blit` (the tint at the push, then the glow). Before
//! the tint because a formula wants the GIF's real colours (`ur ug ub`,
//! colour grades) and the tint is the panel's own colour filter; before the
//! glow because the glow models the LEDs fading from whatever was shown.
//! After the transition, so a look stays put while one file dissolves into
//! the next.
//!
//! **Heap.** The program (2.8-10 KB) is held while a formula is set; its
//! buffers (the VM's 8.5 KB, a `draw { }` canvas of 4 KB, 8 KB if it paints
//! and draws lines, and with the glow on a 12 KB picture of its own:
//! `FormulaLook::buffer_bytes`; without the glow its rows are streamed to
//! the panel a pair at a time, `Panel::streams`) are taken by need:
//! only with their bytes, the yield line ([`config::GLOW_YIELD_HEAP`]) and
//! [`config::LOOK_TAKE_MARGIN`] free when it draws (asked again a second
//! after a refusal, at each file, and between frames once it may). They
//! are given back for a cause, not for a passing dip
//! (`opendmd_core::heap_hold`, `config::HOLD_FLOOR` and after): an upload,
//! a request refused for heap, the free heap under the line with a
//! download under way or for half a second on end, or under the floor (after the glow's copy; never during a transition: the
//! transition gate counts the look instead, `config::LOOK_TRANSITION_MARGIN`,
//! and cuts the dissolve); and taken again 10 s after the last cause. They
//! also go in night mode's dark, for the panel test, while paused (the
//! panel keeps the last picture; taken again on resume) and while the
//! editor's formula replaces the setting's. Without them the picture goes
//! up as it is.
//!
//! **The glow** fades towards what the panel shows: [`Looks::shown`] (the
//! look's picture while it is held and drawn) is what every glow call gets.
//!
//! Built without the `psi` feature this is a stub that passes the picture
//! through.

use crate::config;
use crate::state::PlayError;
use opendmd_core::canvas::Canvas;
use std::sync::atomic::{AtomicBool, AtomicU8, Ordering};
use std::sync::Mutex;
use std::time::Duration;

/// What is drawn over the picture (`/api/status`, the still gate): 0
/// nothing, 1 the setting's formula, 2 the editor's (over the GIF), 3 the
/// GIF's own ([`GIF`]). A
/// saved formula that does not build (an `@fx:` value from before no-fx,
/// or one a later build refuses) is 0: nothing is drawn, so nothing holds
/// the heap or keeps a Formula from its still cache (consolea-a: such a
/// value on a test board cost Time gate its cache, 5.1 → 14.4 ms); its
/// reason is [`ERROR`].
pub static SOURCE: AtomicU8 = AtomicU8::new(0);

/// The look's buffers are held (`main::transition_gate` counts them).
pub static HELD: AtomicBool = AtomicBool::new(false);

/// The look's give-backs, its lowest free heap while held and its wait
/// (`/api/status` `formula_look.yielded`, `low`, `back_in_s`).
pub static NOTE: crate::state::HoldNote = crate::state::HoldNote::new();

/// Why the setting's formula is not drawn (it no longer compiles, e.g.
/// after a firmware change): `/api/status` `formula_look.error`.
pub static ERROR: Mutex<String> = Mutex::new(String::new());

/// [`SOURCE`] of a GIF's own Formula.
pub const GIF: u8 = 3;

/// Why the GIF on screen's own Formula is not drawn (it does not build:
/// not prepared, from another firmware, too heavy, covers the GIF): the
/// GIF plays plain; `/api/status` `formula_look.gif_error`. Empty when it
/// is drawn, or the GIF has none.
pub static GIF_ERROR: Mutex<String> = Mutex::new(String::new());

/// The card file the setting's formula names changed under it
/// ([`file_changed`], from the handlers on CPU0): the main loop builds the
/// look again ([`REBUILD`]: its `.psb` was written or removed) or takes it
/// off ([`GONE`]: its `.psi` was deleted, and `look_formula` with it). 0:
/// nothing to do. The larger value wins when both come before the loop
/// looks.
pub static CHANGED: AtomicU8 = AtomicU8::new(0);
pub const REBUILD: u8 = 1;
pub const GONE: u8 = 2;

/// The `.psi` a [`GONE`] was for: the main loop clears its look only if it
/// still names that file ([`gone_for`]; a config change may have picked
/// another look meanwhile).
static GONE_PATH: Mutex<String> = Mutex::new(String::new());

/// The Formula a [`GONE`] was for (taken: asked once), if `look` (a
/// `look_formula` value) still names it.
pub fn gone_for(look: &str) -> Option<String> {
    take_gone(&GONE_PATH, look)
}

/// The start-up show's Formula (`boot_formula`) was deleted ([`file_changed`]
/// cleared the shared copy and the card's): the main loop clears its own
/// and NVS's, if it still names [`boot_gone_for`]'s file. Nothing to
/// rebuild when its `.psb` is written: the show reads it at the next boot.
pub static BOOT_GONE: AtomicBool = AtomicBool::new(false);
static BOOT_GONE_PATH: Mutex<String> = Mutex::new(String::new());

/// The Formula a [`BOOT_GONE`] was for (taken), if `boot` (a
/// `boot_formula` value) still names it.
pub fn boot_gone_for(boot: &str) -> Option<String> {
    take_gone(&BOOT_GONE_PATH, boot)
}

fn take_gone(path: &Mutex<String>, value: &str) -> Option<String> {
    let gone = path.lock().map(|mut g| std::mem::take(&mut *g)).unwrap_or_default();
    names(value, &gone).then_some(gone)
}

/// Whether `look` (a `look_formula` value) names the card Formula `file`
/// (`/formulas/<stem>.psi`, as FAT compares names).
pub fn names(look: &str, file: &str) -> bool {
    !file.is_empty() && opendmd_core::synth::formula_file(look).is_some_and(|(f, _)| f.eq_ignore_ascii_case(file))
}

/// A handler wrote (`removed` false) or deleted the card file `card`
/// (card-absolute): if it is the setting's formula's — its `.psb` (what
/// the look is built from) or, deleted, its `.psi` (the Formula itself) —
/// tell the main loop ([`CHANGED`], woken from its frame's sleep). A
/// deleted `.psi` clears `look_formula` in the shared settings here (and
/// on the card, `settings_card`; the main loop clears its own and NVS):
/// the look goes with its Formula. The same for `boot_formula`, the
/// start-up show's Formula ([`BOOT_GONE`]): deleted, the show is the
/// wordmark again. Every writer of the file (the web
/// app's Save and Delete, the site's Open on my panel, the API) comes
/// through `PUT`/`DELETE /api/files`, so through here. (Those refuse an
/// 8.3 alias, `MYFORM~1.PSI`, with a 400: `files::card_path_for_write`;
/// so `card` is the long name the look names.)
pub fn file_changed(shared: &Mutex<crate::nvs_config::Settings>, card: &str, removed: bool) {
    use opendmd_core::synth::{file_change, FileChange};
    let (look, boot_gone) = {
        let Ok(mut s) = shared.lock() else { return };
        let look = file_change(&s.look_formula, card, removed);
        let boot_gone = file_change(&s.boot_formula, card, removed) == Some(FileChange::Gone);
        if look == Some(FileChange::Gone) {
            s.look_formula.clear();
        }
        if boot_gone {
            s.boot_formula.clear();
        }
        (look, boot_gone)
    };
    let look_gone = look == Some(FileChange::Gone);
    if look_gone {
        log::info!("formula look: its Formula was deleted, so the look is off: {}", crate::short(card));
        if let Ok(mut g) = GONE_PATH.lock() {
            card.clone_into(&mut g);
        }
    }
    if boot_gone {
        log::info!("start-up show: its Formula was deleted, so the show is the wordmark again: {}", crate::short(card));
        if let Ok(mut g) = BOOT_GONE_PATH.lock() {
            card.clone_into(&mut g);
        }
        BOOT_GONE.store(true, Ordering::Relaxed);
    }
    if look_gone || boot_gone {
        crate::settings_card::save_shared(shared);
    }
    if look.is_some() {
        CHANGED.fetch_max(if look_gone { GONE } else { REBUILD }, Ordering::Relaxed);
    }
    if look.is_some() || boot_gone {
        crate::wake::kick();
    }
}

#[cfg(feature = "psi")]
pub use with_psi::{stream_wait_us, Looks};
#[cfg(not(feature = "psi"))]
pub use without::Looks;

/// What the last `Looks::apply` waited for the scan (µs): none without
/// Formulas.
#[cfg(not(feature = "psi"))]
pub fn stream_wait_us() -> u32 {
    0
}

/// The `look_formula` value checked before it is saved: `""` (none) or a
/// formula's path that compiles, lets the GIF show through and fits over
/// GIFs. The error is the compiler's sentence.
pub fn check(path: &str) -> Result<(), String> {
    if path.is_empty() {
        return Ok(());
    }
    // (Held only while it is on the panel: a setting would outlive it.)
    if opendmd_core::synth::is_sent(path) {
        return Err("save the Formula first".into());
    }
    // (One on the card is read from it: not before the handover.)
    if on_card(path) && !crate::CARD_READY.load(Ordering::Relaxed) {
        return Err(crate::CARD_NOT_READY.to_string());
    }
    #[cfg(feature = "psi")]
    {
        build(path).map(drop).map_err(|e| e.msg)
    }
    #[cfg(not(feature = "psi"))]
    Err(crate::state::NO_FORMULAS.to_string())
}

/// The look a `look_formula` value names: inline (`@formula?psb=…`), a
/// bundled Formula by name (`@formula:<name>`) or the user's on the card
/// (`/formulas/<stem>.psi`, read here, on the main task, like any file the
/// player opens).
#[cfg(feature = "psi")]
pub fn build(path: &str) -> Result<opendmd_core::fx_psi::FormulaLook, opendmd_core::psi::Error> {
    use opendmd_core::fx_psi::FormulaLook;
    match opendmd_core::synth::formula_file(path) {
        Some((file, opts)) => FormulaLook::from_bytes(&crate::formulas::read_card(file)?, opts),
        None => FormulaLook::from_path(path),
    }
}

/// Whether a `look_formula` value is read from the card (built again once
/// the card is mounted: at boot the look is set before it is; and again
/// once its compiled file is prepared, `card_formulas` → [`file_changed`]).
pub fn on_card(path: &str) -> bool {
    opendmd_core::synth::formula_file(path).is_some()
}

#[cfg(feature = "psi")]
mod with_psi {
    use super::*;
    use crate::state::free_heap;
    use opendmd_core::fx_psi::FormulaLook;
    use opendmd_core::gif_formulas::Due;
    use opendmd_core::heap_hold::{Cause, Hold, Net};
    use std::time::Instant;

    /// A refused take is asked again no sooner than this.
    const RETRY: Duration = Duration::from_secs(1);

    /// The hold policy's clock: the time since boot.
    fn since_boot() -> Duration {
        Duration::from_micros(crate::uclock::now_us())
    }

    pub struct Looks {
        /// The setting's.
        saved: Option<FormulaLook>,
        /// The setting's `look_formula` (its program is let go while a
        /// GIF's own Formula plays, and built again after).
        saved_path: String,
        /// The setting's program was let go for a GIF's own Formula: built
        /// again at the next file without one.
        saved_off: bool,
        /// The GIF's own Formula, and the ordinal of the file it is the
        /// Formula of.
        gif: Option<(FormulaLook, u64)>,
        /// What is due after the frame ([`after_frame`](Self::after_frame)):
        /// the file on screen's Formula to read, or the setting's look back
        /// (`opendmd_core::gif_formulas::Slot`).
        slot: opendmd_core::gif_formulas::Slot,
        /// The path of the file on screen (whose Formula may be due).
        gif_path: String,
        /// The file on screen's last frame: its ordinal, its frame count,
        /// where it is, when it went up (a Formula read late joins it).
        last: Option<(u64, u64, opendmd_core::fx_psi::GifFrame, Duration)>,
        /// The editor's, and the ordinal of the file it was shown over.
        over: Option<(FormulaLook, u64)>,
        /// When the buffers were last refused (the heap short).
        refused: Option<Instant>,
        /// When they may be taken and when they go back for the network
        /// (`opendmd_core::heap_hold`: a cause, then 10 s; the three
        /// downloads at once that took and gave back the buffers in a loop
        /// on a test board keep it waiting).
        hold: Hold,
        /// When the setting's formula is built again after a build short
        /// of memory (`fx_psi::look_retry`; `None`: not waiting).
        retry_at: Option<Instant>,
    }

    /// What the last `Looks::apply` waited for the scan, streaming (µs).
    static WAITED_US: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);

    /// What the last `Looks::apply` waited for the scan (µs), streaming:
    /// part of its time, not the look's.
    pub fn stream_wait_us() -> u32 {
        WAITED_US.load(Ordering::Relaxed)
    }

    impl Looks {
        pub fn new() -> Looks {
            Looks {
                saved: None,
                saved_path: String::new(),
                saved_off: false,
                gif: None,
                slot: opendmd_core::gif_formulas::Slot::new(),
                gif_path: String::new(),
                last: None,
                over: None,
                refused: None,
                hold: Hold::new(config::hold_rules()),
                retry_at: None,
            }
        }

        fn publish(&self) {
            let s = if self.over.is_some() {
                2
            } else if self.gif.is_some() {
                GIF
            } else if self.saved.is_some() {
                1
            } else {
                0
            };
            SOURCE.store(s, Ordering::Relaxed);
            HELD.store(self.active_ref().is_some_and(FormulaLook::is_held), Ordering::Relaxed);
        }

        fn active(&mut self) -> Option<&mut FormulaLook> {
            match (&mut self.over, &mut self.gif) {
                (Some((l, _)), _) | (None, Some((l, _))) => Some(l),
                _ => self.saved.as_mut(),
            }
        }

        fn active_ref(&self) -> Option<&FormulaLook> {
            match (&self.over, &self.gif) {
                (Some((l, _)), _) | (None, Some((l, _))) => Some(l),
                _ => self.saved.as_ref(),
            }
        }

        /// The buffers may be asked for now: not held, no refusal in the
        /// last second, no cause to give them back in the last 10 s, and
        /// room for them by need (their bytes, the line, the margin).
        fn may_take(&self) -> bool {
            let Some(l) = self.active_ref().filter(|l| !l.is_held()) else {
                return false;
            };
            !self.refused.is_some_and(|t| t.elapsed() < RETRY)
                && self.hold.may_take(since_boot(), free_heap(), l.buffer_bytes() as u32)
        }

        /// The setting's formula (`""`: none). One that does not build
        /// (checked when saved, so a formula a later build refuses) is
        /// logged, left out, and its reason goes to the status; one only
        /// short of memory is built again a second later ([`retry_due`]).
        #[inline(never)]
        pub fn set_saved(&mut self, path: &str, display: &mut Canvas) {
            path.clone_into(&mut self.saved_path);
            self.build_saved(display, true);
        }

        /// The setting's look built from [`saved_path`](Self::saved_path)
        /// (`fresh`: a new setting, the hold's wait starts again; else the
        /// same look back after a GIF's own Formula, the wait kept).
        #[inline(never)]
        fn build_saved(&mut self, display: &mut Canvas, fresh: bool) {
            if let Some(mut l) = self.saved.take() {
                l.release(display);
            }
            let path = std::mem::take(&mut self.saved_path);
            let path = path.as_str();
            let mut why = String::new();
            self.retry_at = None;
            // (A GIF's own Formula on screen: built at the next file.)
            self.saved_off = self.gif.is_some() && !path.is_empty();
            if !path.is_empty() && !self.saved_off {
                match super::build(path) {
                    Ok(l) => self.saved = Some(l),
                    Err(e) => {
                        let retry = opendmd_core::fx_psi::look_retry(&e);
                        log::warn!(
                            "formula look: the saved look does not build, none drawn ({}{}): {}",
                            e.msg,
                            if retry.is_some() { "; again in a second" } else { "" },
                            crate::short(path)
                        );
                        self.retry_at = retry.map(|d| Instant::now() + d);
                        why = e.msg;
                    }
                }
            }
            if let Ok(mut e) = ERROR.lock() {
                *e = why;
            }
            path.clone_into(&mut self.saved_path);
            self.refused = None;
            if fresh {
                self.hold.reset();
            }
            display.dirty_mut().mark_all();
            self.publish();
        }

        /// The editor's formula over the file on screen (`ordinal`), or a
        /// live edit of it (`live`: [`PlayError::MovedOn`] once the
        /// playlist has moved on); `""` takes it off.
        #[inline(never)]
        pub fn show_over(
            &mut self,
            path: &str,
            live: bool,
            ordinal: Option<u64>,
            display: &mut Canvas,
        ) -> Result<(), PlayError> {
            if path.is_empty() {
                if let Some((mut l, _)) = self.over.take() {
                    l.release(display);
                }
                self.refused = None;
                self.hold.reset();
                self.publish();
                return Ok(());
            }
            let Some(ordinal) = ordinal else {
                return Err(PlayError::NoPlaylist);
            };
            let short = |e: &opendmd_core::psi::Error| e.msg == opendmd_core::psi::NO_MEMORY;
            // A live edit keeps the governor's level; another Formula sent
            // over the same GIF starts from its own estimate's.
            let how = if live {
                opendmd_core::fx_psi::Retune::Edit
            } else {
                opendmd_core::fx_psi::Retune::Play
            };
            // Retuned in place (`None`), or built anew: at once (`Some(false)`)
            // or after the live edit was short of memory (`Some(true)`).
            let fresh = match &mut self.over {
                Some((l, at)) if *at == ordinal => match l.retune(path, how) {
                    Err(e) if short(&e) => Some(true),
                    r => {
                        r.map_err(|e| PlayError::BadFormula(e.msg))?;
                        None
                    }
                },
                _ if live => return Err(PlayError::MovedOn),
                _ => Some(false),
            };
            if let Some(was_short) = fresh {
                // Short of memory beside the editor's formula on screen (a
                // live edit) or the one before: it goes, the setting's
                // buffers too, and the build is tried once more from there.
                // Refused again: no editor's formula (the setting's look,
                // if any, comes back) and the error.
                let first = if was_short { None } else { Some(super::build(path)) };
                let l = match first {
                    Some(Err(e))
                        if short(&e)
                            && (self.over.is_some() || self.saved.as_ref().is_some_and(FormulaLook::is_held)) =>
                    {
                        None
                    }
                    Some(r) => Some(r),
                    None => None,
                };
                let l = match l {
                    Some(r) => r,
                    None => {
                        log::info!("formula look: no room to compile beside the one drawn: letting it go, then again");
                        if let Some((mut old, _)) = self.over.take() {
                            old.release(display);
                        }
                        if let Some(s) = &mut self.saved {
                            s.release(display);
                        }
                        if let Some((g, _)) = &mut self.gif {
                            g.release(display);
                        }
                        self.publish();
                        super::build(path)
                    }
                }
                .map_err(|e| PlayError::BadFormula(e.msg))?;
                if let Some((mut old, _)) = self.over.take() {
                    old.release(display);
                }
                // Its buffers in place of the setting's (or the GIF's own).
                if let Some(s) = &mut self.saved {
                    s.release(display);
                }
                if let Some((g, _)) = &mut self.gif {
                    g.release(display);
                }
                self.over = Some((l, ordinal));
                self.refused = None;
                self.hold.reset();
            }
            self.publish();
            Ok(())
        }

        /// A file started (`ordinal`): the editor's formula goes once the
        /// playlist has moved on; the file's first frames do not steer the
        /// look's governor; buffers refused before are asked again.
        #[inline(never)]
        pub fn started(&mut self, ordinal: u64, path: &str, display: &mut Canvas) {
            if self.over.as_ref().is_some_and(|(_, at)| *at != ordinal) {
                if let Some((mut l, _)) = self.over.take() {
                    l.release(display);
                }
                log::info!("formula look: the editor's formula is off (the playlist moved on)");
            }
            // The file before's own Formula goes with it, whatever its
            // ordinal (they start again at 1 with every new engine). The
            // hold's wait carries over: the same heap, the same network.
            let has = crate::gif_formulas::has(path);
            if self.slot.started(ordinal, has, self.saved_off) || self.gif.is_some() {
                if let Some((mut l, _)) = self.gif.take() {
                    l.release(display);
                }
            }
            if let Ok(mut e) = GIF_ERROR.lock() {
                e.clear();
            }
            self.last = None;
            // (A Formula's path names no GIF, and inline is up to 6 KB.)
            if opendmd_core::synth::is_virtual(path) {
                self.gif_path = String::new();
            } else {
                path.clone_into(&mut self.gif_path);
            }
            // (Its Formula, or the setting's look back for a file without
            // one: both after the frame is up, `after_frame`, never here
            // in the frame's path.)
            if let Some(l) = self.active() {
                l.new_file();
            }
            self.refused = None;
            self.publish();
        }

        /// Something is due after the frame ([`after_frame`](Self::after_frame)):
        /// a GIF's own Formula to read, the setting's look back, or a
        /// GIF's Formula's files changed.
        pub fn gif_pending(&self) -> bool {
            self.slot.pending() || crate::gif_formulas::any_changed()
        }

        /// A frame of the file on screen went up at `now` (its own frame,
        /// not a transition's step): a GIF's own Formula follows it.
        pub fn frame(&mut self, p: &opendmd_core::engine::NowPlaying, now: Duration) {
            if self.last.is_some_and(|(o, f, ..)| o == p.ordinal && f == p.frame) {
                return;
            }
            let f = opendmd_core::fx_psi::GifFrame::of(p);
            self.last = Some((p.ordinal, p.frame, f, now));
            if let Some((l, at)) = &mut self.gif {
                if *at == p.ordinal {
                    l.gif_frame(f, now);
                }
            }
        }

        /// After the frame's blit, on the main task, as any file the
        /// player opens (never while a transition runs: all of it waits):
        /// the file on screen's own Formula read and built if due (or found
        /// again: its files changed over the API), in place of the
        /// setting's look, its clock set to the GIF's frame on screen; or
        /// the setting's look built again for a file without one. One that
        /// does not build leaves the GIF plain and says why
        /// ([`GIF_ERROR`]); the setting's look comes back then.
        #[inline(never)]
        pub fn after_frame(&mut self, playing: Option<u64>, transitioning: bool, display: &mut Canvas) {
            if transitioning {
                return;
            }
            let changed = crate::gif_formulas::changed(&self.gif_path);
            if let (true, Some(o)) = (changed, playing) {
                {
                    // (Gone or changed: let go, then found again.)
                    let has = crate::gif_formulas::has(&self.gif_path);
                    if self.slot.started(o, has, self.saved_off) || self.gif.is_some() {
                        if let Some((mut l, _)) = self.gif.take() {
                            l.release(display);
                        }
                    }
                    if let Ok(mut e) = GIF_ERROR.lock() {
                        e.clear();
                    }
                    self.publish();
                }
            }
            match self.slot.take(playing, false) {
                Due::None => {}
                Due::Saved => {
                    if self.saved_off {
                        self.build_saved(display, false);
                    }
                }
                Due::Formula(ordinal) => self.load_gif(ordinal, display),
            }
        }

        /// The file on screen's own Formula (`ordinal`): the setting's look
        /// let go first (its buffers and its program: the classic ESP32 has
        /// no room for both), then the `.psb` read and built.
        #[inline(never)]
        fn load_gif(&mut self, ordinal: u64, display: &mut Canvas) {
            let path = std::mem::take(&mut self.gif_path);
            let Some(file) = opendmd_core::layout::gif_formula(&path) else {
                self.gif_path = path;
                return;
            };
            if let Some(mut s) = self.saved.take() {
                s.release(display);
                self.saved_off = true;
            }
            let t = std::time::Instant::now();
            let built = crate::formulas::read_card(&file).and_then(|b| FormulaLook::for_gif(&b));
            let mut l = match built {
                Ok(l) => l,
                Err(e) => {
                    log::warn!("formula look: {}'s own Formula does not build, so it plays plain: {}", crate::short(&path), e.msg);
                    if let Ok(mut g) = GIF_ERROR.lock() {
                        *g = e.msg;
                    }
                    self.gif_path = path;
                    self.slot.failed(self.saved_off);
                    // (The setting's look back, now.)
                    if let Due::Saved = self.slot.take(Some(ordinal), false) {
                        self.build_saved(display, false);
                    }
                    self.publish();
                    return;
                }
            };
            if let Some((_, _, f, at)) = self.last.filter(|(o, ..)| *o == ordinal) {
                l.gif_frame(f, at);
            }
            log::info!(
                "formula look: {} has its own Formula ({} B, read in {} ms)",
                crate::short(&path),
                l.program_bytes(),
                t.elapsed().as_millis()
            );
            self.gif_path = path;
            self.gif = Some((l, ordinal));
            self.slot.loaded();
            self.refused = None;
            self.publish();
        }

        /// What the panel shows over `display` at `now` (see
        /// `FormulaLook::apply`): its buffers taken first if the heap has
        /// room. `decode_us`: the frame's decoding (not the file's open).
        /// Where the panel allows it (`Panel::streams`: no glow,
        /// single-buffered) the look holds no picture of its own: its rows
        /// go to `panel` a pair at a time as they are drawn, paced within
        /// `budget`, and `display` comes back clean (the blit after it has
        /// nothing to do); [`stream_wait_us`](Self::stream_wait_us) is what
        /// that waited for the scan.
        #[inline(never)]
        pub fn apply<'a>(
            &'a mut self,
            now: Duration,
            display: &'a mut Canvas,
            decode_us: u32,
            panel: &mut crate::panel::Panel,
            budget: opendmd_core::scan::Budget,
        ) -> &'a mut Canvas {
            WAITED_US.store(0, Ordering::Relaxed);
            let stream = panel.streams();
            if let Some(l) = self.active() {
                // (Every frame: cheap when nothing changes; logged only
                // when the mode does. A `rate` formula never streams.)
                let (was, held0) = (l.streams(), l.is_held());
                // The glow on with the look held: its picture of its own
                // (12 KB) only with that much room over the take's line,
                // else the look goes and is taken again by the rules.
                let room = config::GLOW_YIELD_HEAP + config::LOOK_TAKE_MARGIN + FormulaLook::BUFFER_BYTES
                    - FormulaLook::STREAM_BYTES;
                if held0 && was && !stream && (free_heap() as usize) < room {
                    l.release(display);
                    log::info!(
                        "formula look: the glow wants it to keep a picture of its own; {} B free, under {room}: given back, taken again with room",
                        free_heap()
                    );
                }
                let held = l.is_held();
                let kept = l.set_stream(stream, display);
                if held && l.streams() != was {
                    log::info!(
                        "formula look: {} ({} B now{})",
                        if l.streams() { "streamed to the panel, no picture of its own" } else { "a picture of its own again (the glow)" },
                        l.buffer_bytes(),
                        if kept { "" } else { "; no room for its picture, given back" }
                    );
                }
                if held0 != l.is_held() || !kept {
                    self.publish();
                }
            }
            if self.may_take() {
                let free = free_heap();
                let took = self.active().is_some_and(FormulaLook::take);
                if took {
                    self.hold.took();
                    log::info!(
                        "formula look: taken, {} B ({} B free before, {} B after)",
                        self.active_ref().map_or(0, FormulaLook::buffer_bytes),
                        free,
                        free_heap()
                    );
                } else {
                    self.refused = Some(Instant::now());
                    log::info!(
                        "formula look: no room for its {} B ({} B free); the picture goes up as it is",
                        self.active_ref()
                            .map_or(FormulaLook::BUFFER_BYTES, FormulaLook::buffer_bytes),
                        free_heap()
                    );
                }
                self.publish();
            }
            match self.active() {
                Some(l) if l.streams() && l.is_held() => {
                    let mut out = panel.stream(budget);
                    let shown = l.apply_to(now, display, decode_us, Some(&mut out));
                    WAITED_US.store(out.waited_us(), Ordering::Relaxed);
                    shown
                }
                Some(l) => l.apply(now, display, decode_us),
                None => display,
            }
        }


        /// What the panel shows over `display` now (for the glow): the
        /// look's picture while it is held and drawn, else `display`.
        pub fn shown<'a>(&'a self, display: &'a Canvas) -> &'a Canvas {
            self.active_ref().and_then(FormulaLook::shown).unwrap_or(display)
        }

        /// When the look must be drawn between the player's frames,
        /// whatever the picture does: its own frame; at once while its
        /// buffers can be taken (after a refusal or a yield, once the heap
        /// is back). Never while a transition runs (`transitioning`): its
        /// steps draw the look, its own frames included
        /// (`FormulaLook::due_between`).
        #[inline(never)]
        pub fn due(&self, transitioning: bool) -> Option<Duration> {
            if transitioning {
                return None;
            }
            if self.may_take() {
                return Some(Duration::ZERO);
            }
            self.active_ref().and_then(|l| l.due_between(transitioning))
        }

        /// The setting's formula is due to be built again: its last build
        /// was short of memory a second ago ([`set_saved`] again).
        pub fn retry_due(&self) -> bool {
            self.retry_at.is_some_and(|t| Instant::now() >= t)
        }

        /// Its mean render time, µs (0 with none).
        pub fn avg_us(&self) -> u32 {
            self.active_ref().map_or(0, FormulaLook::avg_us)
        }

        /// A look is set (the setting's or the editor's).
        pub fn is_on(&self) -> bool {
            self.active_ref().is_some()
        }

        /// The look is held and streamed to the panel (no picture of its
        /// own: `Panel::streams`), its rows paced to the scan as drawn.
        pub fn streamed(&self) -> bool {
            self.active_ref().is_some_and(|l| l.streams() && l.is_held())
        }

        /// Give the buffers back (night mode's dark panel, the panel
        /// test); taken again when it draws next.
        #[inline(never)]
        pub fn release(&mut self, display: &mut Canvas) {
            if let Some(l) = self.active().filter(|l| l.is_held()) {
                l.release(display);
            }
            // (Not a give-back: taken again at once when it draws next,
            // whatever caused the last one.)
            self.hold.reset();
            self.publish();
        }

        /// A Formula being played was refused for want of memory: the
        /// buffers go for it, back 10 s later as after any refusal
        /// ([`Cause::Refused`]). False if none were held.
        #[inline(never)]
        pub fn give_way(&mut self, display: &mut Canvas) -> bool {
            let Some(l) = self.active().filter(|l| l.is_held()) else {
                return false;
            };
            let bytes = l.buffer_bytes();
            let (now, free) = (since_boot(), free_heap());
            l.release(display);
            // (The step starts the wait.)
            let net = Net { refused: true, ..Net::default() };
            let cause = self.hold.step(now, free, bytes as u32, true, net).unwrap_or(Cause::Refused);
            self.hold.gave_back(now, cause, free);
            NOTE.note(&self.hold, now);
            self.publish();
            log::info!("formula look: its {bytes} B given back for the Formula being played ({free} B free before, {} B after); back 10 s after the last cause", free_heap());
            true
        }

        /// Paused (and the glow done fading): the buffers go, the panel
        /// keeps the look's last picture (nothing is pushed while paused);
        /// the next frame takes them again and draws every row.
        #[inline(never)]
        pub fn let_go(&mut self) {
            if let Some(l) = self.active().filter(|l| l.is_held()) {
                l.let_go();
                self.hold.reset();
                self.publish();
            }
        }

        /// The panel showed something else (a status card): every row is
        /// drawn again next time.
        pub fn redraw(&mut self) {
            if let Some(l) = self.active() {
                l.redraw();
            }
        }

        /// The pass's step of the hold policy (`net`: an upload in hand or
        /// a moment ago, a download under way, a refusal for heap a moment
        /// ago): for a cause, the buffers go back (not while a
        /// transition runs: during one, the gate counts the look instead).
        /// The cause, the free heap just before and the lowest free heap
        /// seen while they were held, if they went.
        #[inline(never)]
        pub fn yield_heap(
            &mut self,
            display: &mut Canvas,
            transitioning: bool,
            net: Net,
        ) -> Option<(Cause, u32, u32)> {
            let (need, held) = {
                let l = self.active_ref()?;
                (l.buffer_bytes() as u32, l.is_held())
            };
            let now = since_boot();
            let free = free_heap();
            let cause = self.hold.step(now, free, need, held, net);
            let gave = match cause {
                Some(c) if held && !transitioning => {
                    if let Some(l) = self.active() {
                        l.release(display);
                    }
                    let low = self.hold.low().unwrap_or(free);
                    self.hold.gave_back(now, c, free);
                    self.publish();
                    Some((c, free, low))
                }
                _ => None,
            };
            NOTE.note(&self.hold, now);
            gave
        }
    }
}

#[cfg(not(feature = "psi"))]
mod without {
    use super::*;

    #[derive(Default)]
    pub struct Looks;

    impl Looks {
        pub fn new() -> Looks {
            Looks
        }
        pub fn set_saved(&mut self, _: &str, _: &mut Canvas) {}
        pub fn show_over(
            &mut self,
            _: &str,
            _: bool,
            _: Option<u64>,
            _: &mut Canvas,
        ) -> Result<(), PlayError> {
            Err(PlayError::Unplayable(crate::state::NO_FORMULAS.into()))
        }
        pub fn started(&mut self, _: u64, _: &str, _: &mut Canvas) {}
        pub fn frame(&mut self, _: &opendmd_core::engine::NowPlaying, _: Duration) {}
        pub fn after_frame(&mut self, _: Option<u64>, _: bool, _: &mut Canvas) {
            let _ = (&GIF_ERROR, GIF);
        }
        pub fn gif_pending(&self) -> bool {
            false
        }
        pub fn apply<'a>(
            &'a mut self,
            _: Duration,
            display: &'a mut Canvas,
            _: u32,
            _: &mut crate::panel::Panel,
            _: opendmd_core::scan::Budget,
        ) -> &'a mut Canvas {
            display
        }

        pub fn shown<'a>(&'a self, display: &'a Canvas) -> &'a Canvas {
            display
        }
        pub fn due(&self, _: bool) -> Option<Duration> {
            None
        }
        pub fn avg_us(&self) -> u32 {
            0
        }
        pub fn retry_due(&self) -> bool {
            false
        }
        #[allow(dead_code)]
        pub fn is_on(&self) -> bool {
            false
        }
        #[allow(dead_code)]
        pub fn streamed(&self) -> bool {
            false
        }
        pub fn release(&mut self, _: &mut Canvas) {}
        pub fn give_way(&mut self, _: &mut Canvas) -> bool {
            false
        }
        pub fn let_go(&mut self) {}
        pub fn redraw(&mut self) {}
        pub fn yield_heap(
            &mut self,
            _: &mut Canvas,
            _: bool,
            _: opendmd_core::heap_hold::Net,
        ) -> Option<(opendmd_core::heap_hold::Cause, u32, u32)> {
            let _ = (config::GLOW_YIELD_HEAP, &SOURCE, &HELD, &ERROR, &NOTE, Ordering::Relaxed);
            None
        }
    }
}
