//! `@formula?src=<formula>`: a Psi formula ([`opendmd_psi`]) as a live
//! effect. Behind the `psi` feature (spike; nothing user-facing yet).
//!
//! `@formula?src=<url-encoded source>[&a=0.5&b=..&c=..][&fps=50|100|25]`:
//! the formula compiled when the path is opened (an error makes the path
//! fail to open, as an unknown effect does); `a b c` are its sliders
//! (decimal, default 0); the frame rate is `fps=`, else the formula's
//! `fps N` line, else 50 (a look: `fps=`, else 50). A loop is the formula's `loop
//! N` seconds; `t` is the frame's time into it, so the loop is seamless
//! when everything the formula moves completes whole cycles in it. A
//! formula that never repeats (`loop forever`) is played in passes of
//! [`PASS_MS`] (the engine's loop: the dwell is looked at after each), its
//! `t` the time since it opened, going on across passes, and its `seed` a
//! new one at each open.
//!
//! **Memory.** The program (2,876 B) and the VM's working memory
//! ([`opendmd_psi::Scratch`], 8,204 B at 128 lanes) are one allocation made
//! when the path is opened, zeroed and filled in place (never built on the
//! main task's stack); a formula that draws (`draw { }`) also has its
//! canvas ([`opendmd_psi::Ink`], 4 KB), a second allocation made then. No
//! heap per frame, and [`Fx`](crate::fx::Fx) itself holds only the pointer. The sine and the palettes are lent from
//! [`crate::fx`] (`SIN`, `PALETTES`), so the device carries one copy.
//!
//! **Cost.** A formula whose estimated render time
//! ([`psi::Program::esp32_us`]) is over [`MAX_EST_US`] does not open. One
//! that opens is held to the effect budget by its [`Governor`] once a
//! [`set_clock`] is installed (the firmware): it shows every 2nd, 4th or
//! 8th frame of its own sequence, never a different picture, so a frame on
//! the panel is still the browser's frame for the same `t`.

use crate::canvas::{Canvas, Rgb, PIXELS};
use crate::fx::{Effect, PALETTES, SIN};
pub use alloc_box::PsiBox;
use opendmd_psi as psi;
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicUsize, Ordering};
use std::time::Duration;

/// The lane width: one panel row.
pub const LANES: usize = psi::LANES;

/// The compiled formula, its working memory and its options.
pub struct PsiFx {
    /// Its program, with the store its formula needs (none: a zeroed
    /// `PsiFx`'s, before its open).
    prog: ProgBox,
    scratch: psi::Scratch<LANES>,
    /// The draw stage's canvas (4 KB, 8 KB when it paints), held only
    /// while the formula draws (`draw { }`); `None` is all-zero, so the
    /// zeroed box is valid.
    ink: Option<Box<psi::Ink>>,
    /// When the canvas was last asked for and refused (the installed
    /// clock's µs; 0: not refused): asked again a second later (a clone
    /// made without one; see `frame`).
    ink_tried: u32,
    /// The still cache ([`psi::Still`]: 16 KB a value the formula works out
    /// from the pixel's position alone), taken in `frame` when the
    /// [`set_still_gate`] gate allows and let go when it says to: the same
    /// pictures either way, only faster. All-zero is none held.
    still: psi::Still,
    /// When the still cache was last refused (as `ink_tried`).
    still_tried: u32,
    /// The still cache has been held since the formula opened: until it
    /// has, it is asked for every frame (after a GIF -> Formula switch the
    /// transition's buffers hold the heap for a moment), then once a second
    /// after a refusal.
    still_once: bool,
    /// A `rate` formula's slow layers' picture ([`psi::Held`], ~12.6 KB),
    /// taken in `frame` when the still cache's gate allows (and when it was
    /// last refused, as `ink_tried`): without it each frame draws the slow
    /// layers from nothing (the same bytes, slower). `None` is all-zero.
    held: Option<Box<psi::Held>>,
    held_tried: u32,
    /// It reads the wall clock (`hour`, `minute`, `second`): only then is
    /// the clock read each frame (a `gettimeofday` and a `localtime_r` on
    /// the device).
    clock: bool,
    /// Frames in a row whose changes marked half the panel or more;
    /// from [`FULL_RUN`] on the frames are not compared (`mark_all`) but
    /// every [`RECHECK`]th, counted in `uncompared` (all-zero: compare).
    full: u8,
    uncompared: u8,
    delay_ms: u8,
    inputs: psi::Inputs,
    gov: Governor,
    /// The formula's own time since it opened (the frame times it
    /// returned): a `loop forever` formula's `t`, which a new pass (the
    /// engine's rewind) leaves running and a live edit keeps.
    played_ms: u64,
    /// The µs of `played_ms`'s next millisecond (a raced frame is 7,98x µs).
    played_us: u32,
    /// Frames drawn since the open: the first is never raced (the canvas
    /// may not be the panel's picture yet).
    drawn: u32,
    /// This frame is raced ([`set_beam`]): decided in `frame_inner`.
    racing: bool,
    /// The racer was told of this Formula ([`BeamHooks::fits`]'s `fresh`:
    /// false after the open and after a retune in place).
    beam_told: bool,
    /// The last frame went to the blit: the racer's `fits` is asked again
    /// (its dwell), whatever the frame's estimate.
    blitted_last: bool,
    /// This frame is under a streamed look ([`set_look_over`]): held on
    /// the refresh grid for the look's paced stream (`look_end`), its `t`
    /// the frame's own as a raced frame's. Decided in `frame_inner`.
    under_look: bool,
    /// Never on the JIT: `vm` on its options ([`jit_refusal`]).
    vm_only: bool,
    /// The JIT's kernel for the pixel stage (the ESP32 with `psi-jit`).
    #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
    jit: jit::Jit,
    /// A raced JIT trial frame's draw time, to be timed at its end less its
    /// waits for the scan (0: none), and whether the kernel drew it (any
    /// raced frame's: [`LateWatch`]).
    #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
    trial_us: u32,
    #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
    trial_kernel: bool,
    /// This frame was drawn by the VM only to compare it with the kernel
    /// (a trial's, the in-play check's): the governor not told
    /// ([`Choice::governs`]).
    gov_skip: bool,
    /// This raced frame's hold when the in-play check's VM drew it (0:
    /// the governor's; `hold_for`).
    hold_vm: u32,
    /// The formula's bytes' hash ([`jit_key`]): the key the in-play
    /// check remembers a kernel it dropped by.
    #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
    jit_key: u64,
}

/// A pass of a formula that never repeats (`loop forever`): what the engine
/// counts as its loop, so the dwell is looked at once a second (as a
/// clock's); its `t` goes on across them.
pub const PASS_MS: u32 = 1000;

/// A `seed` for a formula that never repeats, at each open: a hash of the
/// opens so far and the clock (the firmware's µs since boot), 0..1.
fn next_seed() -> i32 {
    static OPENS: AtomicU32 = AtomicU32::new(0);
    let n = OPENS.fetch_add(1, Ordering::Relaxed);
    let salt = clock().map_or(0, |c| c());
    (psi::fixed::mix32(n.wrapping_mul(0x9e37_79b9) ^ salt) >> 16) as i32
}

/// How long a formula that draws waits to ask for its canvas again after
/// the heap refused it (the look's `refused` convention).
const CANVAS_RETRY_US: u32 = 1_000_000;

/// May a formula's still cache take `bytes` more of the heap now (any
/// `bytes` above 0), or keep what it holds (0)? The firmware's keeps room
/// for a transition and gives way to a look ([`set_still_gate`]).
pub type StillGate = fn(usize) -> bool;

#[cfg(not(test))]
static STILL_GATE: AtomicUsize = AtomicUsize::new(0);
#[cfg(test)]
thread_local! {
    static STILL_GATE: AtomicUsize = const { AtomicUsize::new(0) };
}

/// The heap the playing formula's still cache holds (B), for status.
#[cfg(not(test))]
static STILL_HELD: AtomicU32 = AtomicU32::new(0);
// Tests run in parallel: each thread its own.
#[cfg(test)]
thread_local! {
    static STILL_HELD_T: AtomicU32 = const { AtomicU32::new(0) };
}

fn set_still_held(b: u32) {
    #[cfg(not(test))]
    STILL_HELD.store(b, Ordering::Relaxed);
    #[cfg(test)]
    STILL_HELD_T.with(|h| h.store(b, Ordering::Relaxed));
}

/// Install the gate a formula's still cache asks before it takes the heap
/// and every frame while it holds it (`None`: no gate — taken whenever
/// the allocation succeeds: the simulator, the browser, the tests).
pub fn set_still_gate(gate: Option<StillGate>) {
    let a = gate.map_or(0, |f| f as usize);
    #[cfg(not(test))]
    STILL_GATE.store(a, Ordering::Relaxed);
    #[cfg(test)]
    STILL_GATE.with(|g| g.store(a, Ordering::Relaxed));
}

/// May a formula's JIT kernel be built now, its lowering and code taking
/// about `bytes` of the heap for a moment ([`jit_build_bytes`])? The
/// firmware's says whether the heap has that and its floor besides; none
/// installed (the host): yes. Refused, the formula stays on the VM and asks
/// again a second later: the build's working memory is small allocations
/// that would abort the player, not refuse, on a short heap.
pub type JitGate = fn(usize) -> bool;

static JIT_GATE: AtomicUsize = AtomicUsize::new(0);

/// Install the [`JitGate`].
pub fn set_jit_gate(gate: Option<JitGate>) {
    JIT_GATE.store(gate.map_or(0, |f| f as usize), Ordering::Relaxed);
}

#[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
fn jit_build_allowed(bytes: usize) -> bool {
    match JIT_GATE.load(Ordering::Relaxed) {
        0 => true,
        // SAFETY: stored by `set_jit_gate` from a `JitGate` (a fn pointer,
        // never null, the size of a `usize`).
        a => {
            let gate = unsafe { std::mem::transmute::<usize, JitGate>(a) };
            gate(bytes)
        }
    }
}

/// What a kernel's build takes of the heap at its peak, about: the
/// lowering's tables (measured on the host at ~20 B a step with 64-bit
/// pointers, Endless road V2's 751 steps 14.7 KB; less on the ESP32) and
/// the code (a few KB).
pub fn jit_build_bytes(prog: &psi::Prog) -> usize {
    prog.len() * 16 + 6 * 1024
}

fn still_allowed(bytes: usize) -> bool {
    #[cfg(not(test))]
    let a = STILL_GATE.load(Ordering::Relaxed);
    #[cfg(test)]
    let a = STILL_GATE.with(|g| g.load(Ordering::Relaxed));
    match a {
        0 => true,
        // SAFETY: stored by `set_still_gate` from a `StillGate` (a fn
        // pointer, never null, the size of a `usize`).
        a => {
            let gate = unsafe { std::mem::transmute::<usize, StillGate>(a) };
            gate(bytes)
        }
    }
}

/// The heap the playing formula's still cache holds now, bytes (0: none,
/// or the formula has no values for one).
pub fn still_held() -> u32 {
    #[cfg(not(test))]
    return STILL_HELD.load(Ordering::Relaxed);
    #[cfg(test)]
    STILL_HELD_T.with(|h| h.load(Ordering::Relaxed))
}

/// A formula estimated to render slower than this (µs a frame on the
/// ESP32) is refused: ~3.5 × the ring clock sketch, ~5 × the heaviest
/// example. The [`Governor`]'s slowest step (8 frames held, 160 ms at
/// 50 fps) still keeps it under 40 % of the main core.
pub const MAX_EST_US: u32 = psi::PANEL_MAX_US;

/// How another program takes the place of the one a Formula plays
/// ([`PsiFx::retune_from`], [`FormulaLook::retune`]): what its
/// [`Governor`] keeps ([`Governor::retune`]).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Retune {
    /// A live edit of the Formula on screen (the editor's changes,
    /// `live=1` / `"live":true`): the level goes on, slower where the new
    /// estimate says so.
    Edit,
    /// A different Formula played over the one on screen (`/api/play`,
    /// "Show on panel"): it starts from its own estimate's level, slower
    /// or faster, as it would after a GIF.
    Play,
}

/// Keeps a formula inside the effect budget (CLAUDE.md, "Live effects":
/// ≤ 5 ms a frame at 100 fps, else ≤ 40 % of the frame — 8 ms at 50 fps)
/// by holding each frame for 1, 2, 4 or 8 of its frame times. Fed each
/// frame's measured render time; starts from the compiler's estimate, so a
/// heavy formula is slowed before its first frame can be late. Slows down
/// at once (the running mean over budget, or one frame longer than its
/// own slot); speeds up after [`Governor::CALM`] frames under 31/32 of the
/// faster step's budget. (Renders run ~3% slower while a transition or
/// heavy traffic shares the flash cache: on a test board a 7.7 ms formula
/// read 7.98 ms through a dissolve; a ¾ margin left one that crossed 8 ms
/// once at 25 fps for good.)
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Governor {
    /// Frames held: 1 << `level`.
    level: u8,
    calm: u16,
    /// Running mean of the render time, µs (1/8 per frame).
    avg_us: u32,
    /// Frames left out of the mean: the first after an open or a live
    /// edit runs from a cold flash cache (the compiler just ran).
    skip: u8,
    /// Racing the beam: late raced frames in the current window of
    /// [`Governor::LATE_WINDOW`] (and the frames seen in it); over
    /// [`Governor::LATE_MAX`] there, every 2nd refresh at least (`floor`)
    /// for [`Governor::LATE_HOLD`] frames, then tried again.
    late: u16,
    seen: u16,
    floor: u8,
    floor_left: u32,
    /// The floor is a hitch hold ([`Governor::note_hitch`]), not a late one.
    floor_hitch: bool,
    /// Raced frames after an open or a retune whose lateness is not
    /// counted ([`Governor::LATE_GRACE`]): they run from cold caches.
    grace: u8,
    /// At a fast refresh ([`crate::scan::Holds::fine`]): the refreshes a
    /// raced picture is held for, any whole number (0: not chosen yet,
    /// taken from the mean at the next frame), and the floor a late
    /// window put under it (0: none).
    hold: u8,
    floor_hold: u8,
    /// Frames held one refresh at a fast refresh that hitched, and those
    /// seen, in the current window ([`Governor::note_hitch`]).
    hitches: u16,
    hitch_seen: u16,
    /// Hitch holds in a row: each one's length doubles (the frames every
    /// refresh tried again in between hitched again, [`HITCH_RETRY`]).
    hitch_streak: u8,
    /// After a hitch hold: the retry's frames left to watch, and its
    /// hitches so far.
    retry_left: u16,
    retry_hitches: u16,
}

/// The frames every refresh watched after a hitch hold ends: this many
/// hitches among them ([`HITCH_RETRY_MAX`]) and the hold comes back at
/// once, twice as long; none of that and the next hold is the first's
/// length again.
pub const HITCH_RETRY: u16 = 256;
/// Hitches in [`HITCH_RETRY`] frames that send a retry back to the hold.
pub const HITCH_RETRY_MAX: u16 = 3;

impl Governor {
    pub const MAX_LEVEL: u8 = 3;
    pub const CALM: u16 = 100;
    pub const SKIP: u8 = 2;

    /// A live edit: the next frames run cold, leave them out.
    pub fn edited(&mut self) {
        self.skip = Self::SKIP;
    }

    /// Another program in place: `start`, its own governor
    /// ([`Governor::new`] from its estimate), and `how` it came.
    ///
    /// - [`Retune::Edit`], a live edit of the Formula on screen: the level
    ///   goes on (the frames measured are evidence for the edited program
    ///   too), but where `start` is slower it starts there (a heavier
    ///   formula starts at least as slow as its estimate says); it speeds up
    ///   after [`Governor::CALM`] calm frames as ever.
    /// - [`Retune::Play`], a different Formula played over the one on
    ///   screen: `start` entire, slower or faster. The old level described
    ///   another program's frames: kept, a light Formula (~1-2 ms a frame)
    ///   played over a `smooth` one with 9 noises (~35.5 ms, level 3)
    ///   kept its level, raced at every 8th refresh, then one level faster per
    ///   [`Governor::CALM`] frames: seconds at a fraction of its rate, often
    ///   its whole turn (1.1.0-beta.2), where after a GIF it opens at every
    ///   refresh.
    ///
    /// Either way the mean is the new program's estimate (the old one's
    /// mean was another program's frames), and the raced frames' record
    /// (late frames and the every-2nd-refresh hold they bring) starts
    /// again: it was the old program's against the scan. Kept, a hold one
    /// heavy Formula earned held every Formula played over it to half its
    /// frame rate for ~4,096 frames (on a test board after Endless road:
    /// Scanlines at 1.6 ms a frame on 32 ms frames).
    pub fn retune(&mut self, start: Governor, how: Retune) {
        if how == Retune::Play || start.level > self.level {
            *self = start;
        }
        self.avg_us = start.avg_us;
        (self.late, self.seen, self.floor, self.floor_left) = (0, 0, 0, 0);
        (self.floor_hitch, self.hitch_streak, self.retry_left, self.retry_hitches) = (false, 0, 0, 0);
        // (A fast refresh's hold is chosen again from the new mean.)
        (self.hold, self.floor_hold, self.hitches, self.hitch_seen) = (0, 0, 0, 0);
        self.grace = Self::LATE_GRACE;
        self.edited();
    }

    /// The budget at the slowest step on a `grid` ms grid: the heaviest
    /// formula the governor can hold.
    pub fn slowest_budget_us(grid: u32) -> u32 {
        Self::budget_us(grid << Self::MAX_LEVEL)
    }

    /// The render budget for a frame of `ms`.
    pub fn budget_us(ms: u32) -> u32 {
        if ms <= 10 {
            5_000
        } else {
            ms * 400
        }
    }

    /// Starting from an estimate of `est_us` a frame on a `grid` ms grid.
    pub fn new(est_us: u32, grid: u32) -> Governor {
        let mut g = Governor {
            level: 0,
            calm: 0,
            avg_us: est_us,
            skip: Self::SKIP,
            grace: Self::LATE_GRACE,
            ..Governor::default()
        };
        while g.level < Self::MAX_LEVEL && est_us > Self::budget_us(grid << g.level) {
            g.level += 1;
        }
        g
    }

    /// The frame time now, on a `grid` ms grid.
    pub fn delay_ms(&self, grid: u32) -> u32 {
        grid << self.level
    }

    pub fn avg_us(&self) -> u32 {
        self.avg_us
    }

    /// A render that does not steer it (a formula look's frame drawn for
    /// the picture under it): the mean only.
    pub fn note(&mut self, us: u32) {
        self.avg_us = self.avg_us - self.avg_us / 8 + us / 8;
    }

    /// One frame took `us` to render; `true` if the frame time changed.
    pub fn observe(&mut self, us: u32, grid: u32) -> bool {
        let ms = self.delay_ms(grid);
        if self.skip > 0 && us < ms * 1000 {
            self.skip -= 1;
            return false;
        }
        self.avg_us = self.avg_us - self.avg_us / 8 + us / 8;
        if self.level < Self::MAX_LEVEL && (self.avg_us > Self::budget_us(ms) || us >= ms * 1000) {
            self.level += 1;
            self.calm = 0;
            return true;
        }
        if self.level > 0 && self.avg_us < Self::budget_us(ms >> 1) / 32 * 31 {
            self.calm += 1;
            if self.calm >= Self::CALM {
                self.level -= 1;
                self.calm = 0;
                return true;
            }
        } else {
            self.calm = 0;
        }
        false
    }
}

/// What a raced frame may take (render and writes, µs) at a frame time
/// of `frame_us` on a refresh of `cycle_us`: a refresh less
/// [`BEAM_SLACK_US`] when every refresh is a frame (~6.5 ms at 125 Hz), else
/// half the frame (8 ms at 62.6 Hz, as 20 ms frames had 8), at least ~6.5
/// ms at a fast refresh ([`crate::scan::raced_budget_us`]).
pub fn beam_budget_us(frame_us: u32, cycle_us: u32) -> u32 {
    crate::scan::raced_budget_us(frame_us, cycle_us)
}

/// A raced frame's time left out of a refresh ([`crate::scan::BEAM_SLACK_US`]).
pub use crate::scan::BEAM_SLACK_US;

impl Governor {
    /// [`Governor::observe`] for a raced frame: `unit_us` the frame time
    /// its `fps` gets ([`crate::scan::beam_frames`] refreshes), each level
    /// doubling it; the budget [`beam_budget_us`].
    pub fn observe_beam(&mut self, us: u32, unit_us: u32, cycle_us: u32) -> bool {
        let frame = unit_us << self.level;
        if self.skip > 0 && us < frame {
            self.skip -= 1;
            return false;
        }
        self.avg_us = self.avg_us - self.avg_us / 8 + us / 8;
        if self.level < Self::MAX_LEVEL && (self.avg_us > beam_budget_us(frame, cycle_us) || us >= frame) {
            self.level += 1;
            self.calm = 0;
            return true;
        }
        if self.level > 0 && self.avg_us < beam_budget_us(frame >> 1, cycle_us) / 32 * 31 {
            self.calm += 1;
            if self.calm >= Self::CALM {
                self.level -= 1;
                self.calm = 0;
                return true;
            }
        } else {
            self.calm = 0;
        }
        false
    }

    /// Raced frames after an open or a retune left out of the late count:
    /// the first frames of a Formula run from cold caches (its code and
    /// data just loaded, the flash cache holding the last one's), and two
    /// late ones among them held a Formula that keeps every refresh after
    /// that to every 2nd for [`Governor::LATE_HOLD`] frames: Starfield,
    /// opened after a reboot or over Glitter, at 16 ms frames for a minute
    /// and over Old photo at 8 (psi-perf, 2026-11-02).
    pub const LATE_GRACE: u8 = 16;

    /// The frames (refreshes) a raced picture is held for, as before fast
    /// refresh: `unit` times 1, 2, 4 or 8.
    pub fn beam_frames(&self, unit: u32) -> u32 {
        unit << self.level.max(self.floor)
    }

    /// The refreshes a raced picture is held for ([`crate::scan::Holds`]):
    /// [`Governor::beam_frames`] at a refresh that is not fast; at a fast
    /// one any whole number from the Formula's rate to the slowest, at
    /// least the late floor.
    pub fn beam_hold(&self, h: &crate::scan::Holds) -> u32 {
        if !h.fine {
            return self.beam_frames(h.unit);
        }
        self.fine_hold(h).max(u32::from(self.floor_hold)).min(h.max)
    }

    /// The hold now at a fast refresh, the floor aside: the one chosen, or
    /// the first whose budget covers the mean.
    fn fine_hold(&self, h: &crate::scan::Holds) -> u32 {
        match self.hold {
            0 => (h.unit..=h.max).find(|&n| beam_budget_us(n * h.cycle, h.cycle) >= self.avg_us).unwrap_or(h.max),
            n => u32::from(n).clamp(h.unit, h.max),
        }
    }

    /// [`Governor::observe_beam`] on [`crate::scan::Holds`]: as before
    /// fast refresh at a refresh that is not fast. At a fast one: slower at
    /// once to the first hold whose budget ([`beam_budget_us`]) covers the
    /// mean and whose frame time covers the frame (the mean over the
    /// budget, or one frame longer than its own hold); a refresh faster
    /// after [`Governor::CALM`] frames under 31/32 of that one's budget.
    pub fn observe_beam_hold(&mut self, us: u32, h: &crate::scan::Holds) -> bool {
        if !h.fine {
            return self.observe_beam(us, h.unit * h.cycle, h.cycle);
        }
        let c = h.cycle;
        let n = self.fine_hold(h);
        self.hold = n as u8;
        let frame = n * c;
        if self.skip > 0 && us < frame {
            self.skip -= 1;
            return false;
        }
        self.avg_us = self.avg_us - self.avg_us / 8 + us / 8;
        if n < h.max && (self.avg_us > beam_budget_us(frame, c) || us >= frame) {
            let avg = self.avg_us;
            let m = (n + 1..=h.max).find(|&m| beam_budget_us(m * c, c) >= avg && m * c > us).unwrap_or(h.max);
            self.hold = m as u8;
            self.calm = 0;
            return true;
        }
        // The next faster hold that is a step: one with a sixteenth more
        // budget than the hold under it (at 250 Hz 3 refreshes give 16 µs
        // more than 2: from 4 straight to 2).
        let lower = (h.unit..n)
            .rev()
            .find(|&m| m == h.unit || u64::from(beam_budget_us(m * c, c)) * 16 > u64::from(beam_budget_us((m - 1) * c, c)) * 17);
        if let Some(lower) = lower.filter(|_| n > h.unit).filter(|&m| self.avg_us < beam_budget_us(m * c, c) / 32 * 31) {
            self.calm += 1;
            if self.calm >= Self::CALM {
                self.hold = lower as u8;
                self.calm = 0;
                return true;
            }
        } else {
            self.calm = 0;
        }
        false
    }

    /// More hitches than this in [`Governor::LATE_WINDOW`] frames held one
    /// refresh at a fast refresh (1 %) …
    pub const HITCH_MAX: u16 = 10;
    /// … hold every 2nd refresh for this many frames (~2 min at 125 fps),
    /// then try every refresh again; doubled for each hold in a row (a
    /// retry that hitches again at once, [`HITCH_RETRY`]), 16 times at most.
    pub const HITCH_HOLD: u32 = 16_384;

    /// A frame held one refresh at a fast refresh hitched (`hitch`: late,
    /// moved to the next refresh, or started a quarter refresh behind:
    /// shown a refresh late, or the loop behind its time). Over 1 % of them
    /// over the window and it is held every 2nd refresh instead (125.5 fps
    /// at 250 Hz, the rate it has at 125 Hz) for [`Governor::HITCH_HOLD`]
    /// frames: a light Formula at 250 frames a second that hitches several
    /// times a second looks worse than a clean 125 (the spare: ~3 moved
    /// frames and ~9 loop overruns a second at 250 Hz). `true` when that
    /// just happened. Nothing at a refresh that is not fast, or held more
    /// than one.
    pub fn note_hitch(&mut self, hitch: bool, h: &crate::scan::Holds) -> bool {
        if !h.fine || self.beam_hold(h) != 1 || self.grace > 0 {
            return false;
        }
        self.hitch_seen += 1;
        self.hitches += u16::from(hitch);
        // The first frames every refresh after a hitch hold: a few hitches
        // and it comes back at once, longer; clean, the streak is over.
        let retrying = self.retry_left > 0;
        if retrying {
            self.retry_left -= 1;
            self.retry_hitches += u16::from(hitch);
            if self.retry_left == 0 && self.retry_hitches < HITCH_RETRY_MAX {
                self.hitch_streak = 0;
            }
        }
        let back = retrying && self.retry_hitches >= HITCH_RETRY_MAX;
        if back || self.hitches > Self::HITCH_MAX {
            if back {
                self.hitch_streak = self.hitch_streak.saturating_add(1).min(4);
            }
            (self.hitches, self.hitch_seen, self.retry_left, self.retry_hitches) = (0, 0, 0, 0);
            self.floor = 1;
            self.floor_hitch = true;
            self.floor_left = Self::HITCH_HOLD << self.hitch_streak;
            self.floor_hold = 2;
            LATE_HOLDS.fetch_add(1, Ordering::Relaxed);
            return true;
        }
        if self.hitch_seen >= Self::LATE_WINDOW {
            (self.hitches, self.hitch_seen) = (0, 0);
        }
        false
    }

    /// Raced frames in a window (~8 s at 125 Hz).
    pub const LATE_WINDOW: u16 = 1024;
    /// More late frames than this in a window (over 0.1 %) …
    pub const LATE_MAX: u16 = 1;
    /// … hold every 2nd refresh for this many frames (~65 s), then try
    /// every refresh again. (Held for two, a start too late for its window
    /// waits for the next refresh instead: none are late.)
    pub const LATE_HOLD: u16 = 4096;

    /// A late frame counts towards the hold only while the formula's own
    /// mean render (render and writes, waits left out) is over this share
    /// of its frame's budget, %. Under it, a late frame is a stall from
    /// outside the formula: the loop's work before the tick, the wake, a
    /// flash write on CPU0 (which stops the flash cache on both cores),
    /// the web app's polls. A test board (psi-perf, 2026-11-02): Starfield at
    /// ~3,300 µs of a 6,468 µs budget had 1-2 late frames in ~200 while
    /// being measured over HTTP, ~1 in 1,000 in all (7 in 6,269 raced
    /// frames since boot), and was held to 50 fps for a minute or not by
    /// luck. The hold stays for a formula near the edge, where a late
    /// frame says its own time does not fit (console-lessons §8.11: it
    /// was the fallback for Starfield's narrow window, which `late_share`
    /// and `retarget` absorbed since).
    pub const LATE_NEAR_PCT: u32 = 75;

    /// A raced frame was (`late`) or wasn't late, `budget_us` its frame's
    /// render budget ([`beam_budget_us`]); `true` when that just moved the
    /// formula to every 2nd refresh.
    pub fn note_late(&mut self, late: bool, budget_us: u32) -> bool {
        let late = late && u64::from(self.avg_us) * 100 > u64::from(budget_us) * u64::from(Self::LATE_NEAR_PCT);
        if self.grace > 0 {
            self.grace -= 1;
            return false;
        }
        if self.floor > 0 {
            self.floor_left = self.floor_left.saturating_sub(1);
            if self.floor_left == 0 {
                self.floor = 0;
                self.floor_hold = 0;
                // (A hitch hold's end: its retry watched.)
                if std::mem::take(&mut self.floor_hitch) {
                    (self.retry_left, self.retry_hitches) = (HITCH_RETRY, 0);
                }
            }
            return false;
        }
        self.late += u16::from(late);
        self.seen += 1;
        if self.late > Self::LATE_MAX {
            (self.late, self.seen) = (0, 0);
            self.floor = 1;
            self.floor_hitch = false;
            self.floor_left = u32::from(Self::LATE_HOLD);
            LATE_HOLDS.fetch_add(1, Ordering::Relaxed);
            // (At a fast refresh: one refresh slower than the hold now.)
            if self.hold > 0 {
                self.floor_hold = self.hold.saturating_add(1);
            }
            return self.level == 0;
        }
        if self.seen >= Self::LATE_WINDOW {
            (self.late, self.seen) = (0, 0);
        }
        false
    }
}

/// A clock in µs (wrapping) the governor times frames with.
pub type Clock = fn() -> u32;

/// The installed [`Clock`] as an address (0: none, no governing — the
/// simulator, the browser and the tests play every frame). Per thread in
/// tests, so one test's fake clock does not govern another's formula.
#[cfg(not(test))]
static CLOCK: AtomicUsize = AtomicUsize::new(0);
#[cfg(test)]
thread_local! {
    static CLOCK: AtomicUsize = const { AtomicUsize::new(0) };
}
/// The formula on screen: its mean render time (µs), and its frame time
/// and the one it asked for (ms, high and low half).
#[cfg(not(test))]
static STATS: [AtomicU32; 3] = [AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0)];
// (Per thread in tests, as the clock: a raced test's frames are governed
// beside the governor's tests.)
#[cfg(test)]
thread_local! {
    static STATS_T: [AtomicU32; 3] = const { [AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0)] };
}

fn stat(i: usize) -> u32 {
    #[cfg(not(test))]
    return STATS[i].load(Ordering::Relaxed);
    #[cfg(test)]
    STATS_T.with(|s| s[i].load(Ordering::Relaxed))
}

fn set_stat(i: usize, v: u32) {
    #[cfg(not(test))]
    STATS[i].store(v, Ordering::Relaxed);
    #[cfg(test)]
    STATS_T.with(|s| s[i].store(v, Ordering::Relaxed));
}

// Tests: refuse the next N loads on this thread with [`psi::NO_MEMORY`]
// (the player's heap, without a heap to make short).
#[cfg(test)]
thread_local! {
    static REFUSE: std::cell::Cell<u32> = const { std::cell::Cell::new(0) };
}

/// Tests: the next `n` loads on this thread are refused for the heap.
#[cfg(test)]
pub(crate) fn refuse_loads(n: u32) {
    REFUSE.with(|r| r.set(n));
}

/// What a Formula on the card says when its compiled file is not there
/// (the display prepares a card's Formulas from their source when it
/// mounts the card: this one is missing, or did not compile).
pub const NOT_PREPARED: &str =
    "this Formula is not on the card, or could not be prepared for the panel";

/// What a Formula that reads the clock (`hour`, `minute`, `second`) says
/// when the display has no time and never will this boot ([`set_no_clock`]).
pub const NEEDS_TIME: &str =
    "this Formula shows the time, and the display has no clock with WiFi off";

/// The display has no clock this boot (WiFi off: no time sync), so a
/// Formula that reads it does not open ([`NEEDS_TIME`]): a playlist moves
/// past it, a look or start-up show of it falls back as for any Formula
/// that does not open. Per thread in tests.
#[cfg(not(test))]
static NO_CLOCK: AtomicBool = AtomicBool::new(false);
#[cfg(test)]
thread_local! {
    static NO_CLOCK: AtomicBool = const { AtomicBool::new(false) };
}

/// Whether the display has no clock this boot (the firmware sets it when
/// the network is off): Formulas that read the time are refused.
pub fn set_no_clock(none: bool) {
    #[cfg(not(test))]
    NO_CLOCK.store(none, Ordering::Relaxed);
    #[cfg(test)]
    NO_CLOCK.with(|c| c.store(none, Ordering::Relaxed));
}

fn no_clock() -> bool {
    #[cfg(not(test))]
    return NO_CLOCK.load(Ordering::Relaxed);
    #[cfg(test)]
    NO_CLOCK.with(|c| c.load(Ordering::Relaxed))
}

/// [`NEEDS_TIME`] for a program that reads the clock while there is none.
fn clock_check(prog: &psi::Prog) -> Result<(), psi::Error> {
    if no_clock() && reads_clock(prog) {
        return Err(psi::Error {
            start: 0,
            end: 0,
            msg: NEEDS_TIME.to_string(),
        });
    }
    Ok(())
}

/// A formula's program on the heap, with the store its formula needs
/// ([`psi::Prog`]: its tables and sprites, a power of two of numbers, 4 for
/// a formula with none), or none: an all-zero one (a zeroed [`PsiFx`]'s,
/// before its open gives it one; nothing reads it then). (No static empty
/// program to read instead: it would be 6.4 KB of the app's flash.)
pub struct ProgBox(Option<Box<psi::Prog>>);

impl ProgBox {
    /// A copy in a box of its own, or `None` when the heap has none.
    fn try_clone(&self) -> Option<ProgBox> {
        match &self.0 {
            Some(p) => Some(ProgBox(Some(p.try_boxed_copy()?))),
            None => Some(ProgBox(None)),
        }
    }

    /// The heap it holds (B).
    pub fn bytes(&self) -> usize {
        self.0.as_deref().map_or(0, std::mem::size_of_val)
    }
}

impl std::ops::Deref for ProgBox {
    type Target = psi::Prog;
    fn deref(&self) -> &psi::Prog {
        self.0.as_deref().expect("a formula's program, given at its open")
    }
}

impl std::fmt::Debug for ProgBox {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        (**self).fmt(f)
    }
}

impl PartialEq for ProgBox {
    fn eq(&self, o: &ProgBox) -> bool {
        **self == **o
    }
}

/// Load the compiled Formula `psb` (program `which`) into a program of the
/// store it needs: checked and finished for the player
/// ([`psi::psb::load_into`]).
fn load_boxed(psb: &[u8], which: psi::psb::Which) -> Result<ProgBox, psi::Error> {
    #[cfg(test)]
    if REFUSE.with(|r| r.replace(r.get().saturating_sub(1)) > 0) {
        return Err(no_memory());
    }
    let err = |m: &str| psi::Error {
        start: 0,
        end: 0,
        msg: m.to_string(),
    };
    let words = psi::psb::store_needed(psb, which).map_err(err)?;
    let mut p = hinted(ARENA_PROG, || psi::Prog::try_boxed(words)).ok_or_else(no_memory)?;
    psi::psb::load_into(psb, which, &mut p).map_err(err)?;
    Ok(ProgBox(Some(p)))
}

/// Install the clock that turns the governor on (the firmware's
/// `esp_timer`).
pub fn set_clock(clock: Option<Clock>) {
    let a = clock.map_or(0, |f| f as usize);
    #[cfg(not(test))]
    CLOCK.store(a, Ordering::Relaxed);
    #[cfg(test)]
    CLOCK.with(|c| c.store(a, Ordering::Relaxed));
}

fn clock() -> Option<Clock> {
    #[cfg(not(test))]
    let a = CLOCK.load(Ordering::Relaxed);
    #[cfg(test)]
    let a = CLOCK.with(|c| c.load(Ordering::Relaxed));
    match a {
        0 => None,
        // SAFETY: stored by `set_clock` from a `Clock` (a fn pointer, never
        // null, the size of a `usize`).
        a => Some(unsafe { std::mem::transmute::<usize, Clock>(a) }),
    }
}

/// Racing the beam (console-lessons §2.6, §8): the way Formulas play on the
/// panel; the player's side, installed by the firmware. A Formula's frame drawn in
/// the panel's pair order, each pair written to the panel as it is drawn
/// (`pair`), behind the scan, instead of a whole frame then a paced blit.
#[derive(Clone, Copy, Debug)]
pub struct BeamHooks {
    /// A frame is about to be raced: the refresh (µs), or `None` when it
    /// can't be raced now (the scan unreadable).
    pub begin: fn() -> Option<u32>,
    /// Its rows start (after the frame's steps and draw stage:
    /// [`psi::BEAM_START`]), the frame expected to take `est_us` (render
    /// and writes) and held for `frames` refreshes: plans the race from
    /// here (and may wait for its window; with two refreshes or more, a
    /// start too late for its window waits for the next refresh). True:
    /// tell this frame's pairs to `pair_lags`, not `pair` (rows that may
    /// be slower than the scan, their lags measured).
    pub start: fn(est_us: u32, frames: u32) -> bool,
    /// Pair `p` (rows `p`, `p + 16`) is drawn in `bytes` (the canvas, packed
    /// RGB888) and `dirty` marks what of it to write; the hook takes off
    /// `dirty` what it wrote or keeps for later (the player clears both
    /// rows after it). With the halves split ([`set_beam_split`]) it is
    /// told each top row first, `psi::BEAM_TOP | p`, the bottom row then
    /// still the frame before's and `dirty` marking the top row; it clears
    /// what it writes then (the player leaves the marks).
    pub pair: fn(p: usize, bytes: &[u8], dirty: &mut crate::canvas::DirtyMap),
    /// `pair` for a frame `start` said may have rows slower than the scan:
    /// the same, each pair's lag noted (apart, so `pair`, every other
    /// frame's, is the code it was before fast refresh).
    pub pair_lags: fn(p: usize, bytes: &[u8], dirty: &mut crate::canvas::DirtyMap),
    /// The frame is drawn (`bytes`, `dirty` as for `pair`: what it holds
    /// back of the bottom rows goes up now, in a second pass, or with the
    /// next frame): `(err, waited, late, hitch)` — how late (+) or early
    /// (−) its start was for its window (µs; the next delay corrects it),
    /// the µs it waited for the scan (left out of the governor's time),
    /// whether a pair was written past its window, and (at a fast refresh)
    /// whether it hitched: late, moved to the next refresh, or started a
    /// quarter refresh behind ([`Governor::note_hitch`]).
    pub end: fn(bytes: &[u8], dirty: &mut crate::canvas::DirtyMap) -> BeamEnd,
    /// Can a frame of `est_us` (render and writes) be raced, every pair in
    /// its window for one refresh (the scan would not overtake it)? False:
    /// it is drawn whole and blitted, paced to the scan, held a whole
    /// number of refreshes (asked after `begin`). `fresh`: the first such
    /// question for this Formula (after its open or a retune in place).
    pub fits: fn(est_us: u32, fresh: bool) -> bool,
    /// The scan's position in its refresh now (µs), if it can be read: a
    /// blitted frame's schedule locks onto it.
    pub scan_pos: fn() -> Option<u32>,
}

/// What [`BeamHooks::end`] says of a raced frame: `(err, waited, late,
/// hitch)`.
pub type BeamEnd = (i32, u32, bool, bool);

/// `panel_split` for raced frames (`crate::scan::Split`): each pair's top
/// row told to the hooks as soon as it is drawn. The firmware's, with the
/// setting.
#[cfg(not(test))]
static BEAM_SPLIT: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
#[cfg(test)]
thread_local! {
    static BEAM_SPLIT: std::sync::atomic::AtomicBool = const { std::sync::atomic::AtomicBool::new(false) };
}

/// Tell each raced pair's top row first (`panel_split` on): the firmware.
pub fn set_beam_split(on: bool) {
    #[cfg(not(test))]
    BEAM_SPLIT.store(on, Ordering::Relaxed);
    #[cfg(test)]
    BEAM_SPLIT.with(|a| a.store(on, Ordering::Relaxed));
}

fn beam_split() -> bool {
    #[cfg(not(test))]
    return BEAM_SPLIT.load(Ordering::Relaxed);
    #[cfg(test)]
    return BEAM_SPLIT.with(|a| a.load(Ordering::Relaxed));
}

#[cfg(not(test))]
static BEAM: std::sync::Mutex<Option<BeamHooks>> = std::sync::Mutex::new(None);
// (Per test thread, as the clock: one test's hooks never another's.)
#[cfg(test)]
thread_local! {
    static BEAM: std::cell::Cell<Option<BeamHooks>> = const { std::cell::Cell::new(None) };
}
#[cfg(not(test))]
static BEAM_ARMED: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
#[cfg(test)]
thread_local! {
    static BEAM_ARMED: std::sync::atomic::AtomicBool = const { std::sync::atomic::AtomicBool::new(false) };
}
/// The raced frame time (µs) of the formula on screen, 0 when not racing:
/// `/api/status` `now_playing.formula.beam_us`.
static BEAM_US: AtomicU32 = AtomicU32::new(0);

/// Install (or remove) the beam's hooks: the firmware, when the panel's
/// scan can be read (`Panel::new`, at boot: a panel timing tried or kept
/// restarts the device). A new scan, other frame times: the in-play
/// check's verdicts are forgotten ([`Dropped`]), should it ever be made
/// again without a restart.
pub fn set_beam(hooks: Option<BeamHooks>) {
    #[cfg(not(test))]
    {
        *BEAM.lock().unwrap() = hooks;
    }
    #[cfg(test)]
    BEAM.with(|b| b.set(hooks));
    if let Ok(mut d) = DROPPED.lock() {
        *d = Dropped::new();
    }
    if hooks.is_none() {
        BEAM_US.store(0, Ordering::Relaxed);
    }
}

/// The player's say for the next tick: a Formula's frame may be raced
/// (no glow, no formula look, no transition running).
pub fn arm_beam(on: bool) {
    #[cfg(not(test))]
    BEAM_ARMED.store(on, Ordering::Relaxed);
    #[cfg(test)]
    BEAM_ARMED.with(|a| a.store(on, Ordering::Relaxed));
}

fn beam_hooks() -> Option<BeamHooks> {
    #[cfg(not(test))]
    let armed = BEAM_ARMED.load(Ordering::Relaxed);
    #[cfg(test)]
    let armed = BEAM_ARMED.with(|a| a.load(Ordering::Relaxed));
    if !armed {
        return None;
    }
    beam_installed()
}

/// The beam's hooks whether or not this tick may race (a streamed look's
/// frames read the scan's position through them: [`set_look_over`]).
fn beam_installed() -> Option<BeamHooks> {
    #[cfg(not(test))]
    return *BEAM.lock().unwrap();
    #[cfg(test)]
    return BEAM.with(|b| b.get());
}

/// A formula look streamed to the panel over the Formula on screen
/// ([`set_look_over`]): the refresh (µs) and what the look's stream adds
/// to each of the Formula's frames (µs: its rows' drawing and writes); 0
/// and 0 with none.
#[cfg(not(test))]
static LOOK_OVER: [AtomicU32; 2] = [AtomicU32::new(0), AtomicU32::new(0)];
#[cfg(test)]
thread_local! {
    static LOOK_OVER: [AtomicU32; 2] = const { [AtomicU32::new(0), AtomicU32::new(0)] };
}

/// The player's say for the next tick: a formula look is streamed to the
/// panel over the Formula on screen, its rows paced to the scan as they
/// are drawn (firmware `Panel::stream`), on a refresh of `cycle_us`, each
/// of the Formula's frames costing the stream `extra_us` more (`0, 0`:
/// none). The Formula's frames are then held a whole number of refreshes
/// that leaves the stream its wait for the scan, as a blitted frame's are
/// ([`blit_hold`]), and locked onto the scan: before 1.1.0-cue.4 they
/// kept their own grid (every 10 ms for a `smooth` one), the stream found
/// no time to wait for the scan in most of them, gave up and wrote at
/// once, and ~45% of them tore (the rig: Lighthouse under a tint look).
pub fn set_look_over(cycle_us: u32, extra_us: u32) {
    let set = |l: &[AtomicU32; 2]| {
        l[0].store(cycle_us, Ordering::Relaxed);
        l[1].store(extra_us, Ordering::Relaxed);
    };
    #[cfg(not(test))]
    set(&LOOK_OVER);
    #[cfg(test)]
    LOOK_OVER.with(set);
}

/// The last frame drawn was held for a streamed look (`look_end`), and the
/// player has not yet taken it ([`take_look_held`]).
#[cfg(not(test))]
static LOOK_HELD: AtomicBool = AtomicBool::new(false);
#[cfg(test)]
thread_local! {
    static LOOK_HELD: AtomicBool = const { AtomicBool::new(false) };
}

fn set_look_held(on: bool) {
    #[cfg(not(test))]
    LOOK_HELD.store(on, Ordering::Relaxed);
    #[cfg(test)]
    LOOK_HELD.with(|a| a.store(on, Ordering::Relaxed));
}

/// Whether the frame this tick drew is a Formula's held on the refresh
/// grid for the streamed look over it ([`set_look_over`]): its stream may
/// then wait as long as it must (`scan::Budget::held`). Once a frame.
pub fn take_look_held() -> bool {
    #[cfg(not(test))]
    return LOOK_HELD.swap(false, Ordering::Relaxed);
    #[cfg(test)]
    return LOOK_HELD.with(|a| a.swap(false, Ordering::Relaxed));
}

/// [`set_look_over`]'s `(cycle_us, extra_us)`, if a look is over.
fn look_over() -> Option<(u32, u32)> {
    let get = |l: &[AtomicU32; 2]| (l[0].load(Ordering::Relaxed), l[1].load(Ordering::Relaxed));
    #[cfg(not(test))]
    let (c, e) = get(&LOOK_OVER);
    #[cfg(test)]
    let (c, e) = LOOK_OVER.with(get);
    (c > 0).then_some((c, e))
}

/// When the settings were last written to flash (the clock's µs | 1; 0
/// none): an NVS write stops the flash cache on both cores for
/// milliseconds, and the frames around it may hitch. Those are not the
/// Formula's: not counted towards a hitch hold ([`SETTINGS_WRITE_US`]).
static SETTINGS_WRITE_AT: AtomicU32 = AtomicU32::new(0);
/// A hitch this soon after a settings write is the write's.
pub const SETTINGS_WRITE_US: u32 = 250_000;

/// The settings were written to flash just now (the firmware, after an
/// NVS write while a Formula may play).
pub fn note_settings_write() {
    if let Some(c) = clock() {
        SETTINGS_WRITE_AT.store(c() | 1, Ordering::Relaxed);
    }
}

/// A frame's hitch, unless a settings write came within
/// [`SETTINGS_WRITE_US`] before `now_us`.
pub fn hitch_counts(hitch: bool, now_us: u32) -> bool {
    let at = SETTINGS_WRITE_AT.load(Ordering::Relaxed);
    hitch && (at == 0 || now_us.wrapping_sub(at) > SETTINGS_WRITE_US)
}

/// The governor's steps on raced and blitted frames since boot (a hold
/// slower or faster): `/api/status` `now_playing.formula.steps`.
static GOV_STEPS: AtomicU32 = AtomicU32::new(0);

/// [`GOV_STEPS`].
pub fn gov_steps() -> u32 {
    GOV_STEPS.load(Ordering::Relaxed)
}

/// The governor's late holds since boot (over 1 late raced frame in 1,024
/// near the budget: held a step slower for a while): `/api/status`
/// `now_playing.formula.late_holds`.
static LATE_HOLDS: AtomicU32 = AtomicU32::new(0);

/// [`LATE_HOLDS`].
pub fn late_holds() -> u32 {
    LATE_HOLDS.load(Ordering::Relaxed)
}

/// The raced frame time now (µs; 0: not racing).
pub fn beam_us() -> u32 {
    BEAM_US.load(Ordering::Relaxed)
}

/// The start of the last retune in place ([`PsiFx::retune_from`]): frame
/// ms << 16 | asked ms, 0 once taken. Main loop only: one thread retunes
/// (firmware `retune()` clears it, retunes, takes it).
static RETUNED: AtomicU32 = AtomicU32::new(0);

/// The frame time (ms) the last retune in place started at and the one
/// asked, once: the firmware's `play now` line (the emulator lane reads
/// it there). `None` when no retune went in place since the last take.
pub fn take_retuned() -> Option<(u32, u32)> {
    match RETUNED.swap(0, Ordering::Relaxed) {
        0 => None,
        v => Some((v >> 16, v & 0xffff)),
    }
}

/// Whether `prog` reads a built-in input (`daylight`, `since(night)` …).
fn reads_world(prog: &psi::Prog) -> bool {
    prog.inputs() & 128 != 0
}

/// The built-in inputs from the panel's table ([`crate::inputs`]): each
/// key's value, the one before and the seconds since it changed; a key
/// with no value its default (what previews show).
pub fn fill_world(world: &mut psi::World) {
    let (t, now) = crate::inputs::snapshot();
    for k in 1..psi::world::MAX_KEYS.min(crate::inputs::KEYS) {
        let r = t.read(k as u8, now);
        let def = psi::world::key_by_id(k as u8).map_or(0, |key| key.default);
        world.value[k] = r.value.unwrap_or(def);
        world.was[k] = r.was.unwrap_or(def);
        world.since[k] = r.since;
    }
}

/// Whether `prog` reads the wall clock (`hour`, `minute`, `second`).
fn reads_clock(prog: &psi::Prog) -> bool {
    prog.inputs() & 16 != 0
}

/// The playing formula's renders since boot: µs in all (wrapping) and how
/// many — what a measurement over a stretch of time averages
/// (`/api/status` `formula.render_us_total`, `renders`; the governor's
/// `frame_us` is a running mean of the last few frames).
static RENDER_US: AtomicU32 = AtomicU32::new(0);
static RENDERS: AtomicU32 = AtomicU32::new(0);

fn note_render(us: u32) {
    RENDER_US.fetch_add(us, Ordering::Relaxed);
    RENDERS.fetch_add(1, Ordering::Relaxed);
}

/// ([`RENDER_US`], [`RENDERS`]).
pub fn render_totals() -> (u32, u32) {
    (RENDER_US.load(Ordering::Relaxed), RENDERS.load(Ordering::Relaxed))
}

/// The last formula drawn: (mean render µs, frame time ms, asked ms, the
/// last compile's µs) — for `/api/status`. Zeros before any.
pub fn stats() -> (u32, u32, u32, u32) {
    let d = stat(1);
    (
        stat(0),
        d >> 16,
        d & 0xffff,
        stat(2),
    )
}

/// The tables Psi reads, lent from `fx` (the sine, the palettes) and
/// `text` (the fonts, for `digit` and `glyph`).
pub fn tables() -> psi::Tables<'static> {
    // `Rgb` is `#[repr(C)]` with three `u8` fields (asserted in `canvas`),
    // so a `[Rgb; 32]` is a `[[u8; 3]; 32]`.
    const _: () = assert!(std::mem::size_of::<[Rgb; 32]>() == 96);
    let pal = |i: usize| -> &'static [[u8; 3]; 32] {
        // SAFETY: same size and alignment 1, every bit pattern valid.
        unsafe { &*PALETTES[i].as_ptr().cast::<[[u8; 3]; 32]>() }
    };
    psi::Tables {
        sin: &SIN,
        palettes: [pal(0), pal(1), pal(2), pal(3), pal(4)],
        small: &crate::text::FONT_4X6,
        normal: &crate::text::FONT_5X7,
        bold: &crate::text::FONT_BOLD,
    }
}

/// The `@formula?psb=…` path for a compiled Formula, with `opts`
/// (`a=0.5&fps=100`) after it. May be longer than a virtual path may be
/// (512 B): check.
pub fn path_of(psb: &[u8], opts: &str) -> String {
    let mut p = format!("{}?psb={}", crate::synth::FORMULA, crate::synth::to_base64(psb));
    if !opts.is_empty() {
        p.push('&');
        p.push_str(opts);
    }
    p
}

/// The path for a formula's source, compiled here (the host's tools and
/// tests; the player never compiles): a source that does not compile gives
/// a path that does not open.
#[cfg(any(test, feature = "psi-compiler"))]
pub fn path(src: &str, opts: &str) -> String {
    path_of(&psi::build(src).unwrap_or_else(|_| b"not compiled".to_vec()), opts)
}

/// An `@formula` query: the compiled Formula, the frame time asked (`fps=`; `None`:
/// the formula's `fps N`, else 20 ms), the sliders (`None`: not on the
/// path, so the formula's declared default: `psi::Meta::values`).
struct Query<'a> {
    psb: std::borrow::Cow<'a, [u8]>,
    /// The sent Formula's bytes ([`crate::synth::SENT`]), in place of `psb`.
    held: Option<std::sync::Arc<Vec<u8>>>,
    delay_ms: Option<u8>,
    sliders: [Option<i32>; 3],
    /// `vm` on its options: drawn by the VM only, never the JIT (anyone
    /// may ask for it; nothing takes it off).
    vm_only: bool,
}

impl Query<'_> {
    fn bytes(&self) -> &[u8] {
        self.held.as_deref().map_or(&self.psb, |v| v)
    }
}

/// The sentence for `@formula:<name>` when no bundled Formula has that name
/// ([`io_error`] makes it `NotFound`: `/api/play` answers 404).
pub const NO_SUCH_FORMULA: &str = "there is no bundled Formula by that name";
/// The sentence for [`crate::synth::SENT`] once its Formula was let go
/// (`NotFound` too).
pub const SENT_GONE: &str = "that Formula is no longer on the panel: show it again";

/// What follows `@formula` on a path: `?psb=…&…` (or the query alone,
/// `psb=…`), or `:<name>?<opts>` for a bundled Formula (any `psb=` there is
/// ignored: the name says what plays).
fn resolve(rest: &str) -> Result<Query<'static>, psi::Error> {
    let Some(named) = rest.strip_prefix(':') else {
        return query(rest.trim_start_matches('?'));
    };
    let (name, opts) = named.split_once('?').unwrap_or((named, ""));
    let err = |msg: &str| psi::Error {
        start: 0,
        end: 0,
        msg: msg.to_string(),
    };
    if name == crate::synth::SENT_NAME {
        let mut q = query(opts)?;
        q.held = Some(crate::synth::sent().ok_or_else(|| err(SENT_GONE))?);
        return Ok(q);
    }
    let psb = crate::synth::valid_formula_name(name)
        .then(|| crate::synth::bundled(name))
        .flatten()
        .ok_or_else(|| err(NO_SUCH_FORMULA))?;
    let mut q = query(opts)?;
    q.psb = std::borrow::Cow::Borrowed(psb);
    Ok(q)
}

/// A compiled Formula (read from its file) with `opts`.
fn with_bytes<'a>(psb: impl Into<std::borrow::Cow<'a, [u8]>>, opts: &str) -> Result<Query<'a>, psi::Error> {
    let mut q = query(opts)?;
    q.psb = psb.into();
    Ok(q)
}

/// A compiled Formula's file (`.psb`), read whole into one block of its
/// size; `InvalidInput`: "too long for the panel" past
/// [`MAX_FORMULA_FILE`](crate::synth::MAX_FORMULA_FILE), or
/// [`psi::NO_MEMORY`] when the heap has no such block ([`is_no_memory`]).
pub fn read_psb<R: std::io::Read + std::io::Seek>(mut r: R) -> std::io::Result<Vec<u8>> {
    use std::io::{Read, SeekFrom};
    let len = r.seek(SeekFrom::End(0))?;
    if len > crate::synth::MAX_FORMULA_FILE as u64 {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidInput,
            "this Formula is too long for the panel",
        ));
    }
    r.seek(SeekFrom::Start(0))?;
    let mut b = Vec::new();
    b.try_reserve_exact(len as usize).map_err(|_| io_error(no_memory()))?;
    r.take(len).read_to_end(&mut b).map_err(open_failed)?;
    Ok(b)
}

/// Why a Formula's file did not open or read: short of memory for its
/// handle is said as any other want of it ([`is_no_memory`]).
pub fn open_failed(e: std::io::Error) -> std::io::Error {
    if e.kind() == std::io::ErrorKind::OutOfMemory {
        io_error(no_memory())
    } else {
        e
    }
}

fn query(query: &str) -> Result<Query<'static>, psi::Error> {
    let mut q = Query {
        psb: std::borrow::Cow::Borrowed(&[]),
        held: None,
        delay_ms: None,
        sliders: [None; 3],
        vm_only: false,
    };
    for kv in query.split('&') {
        let (k, v) = kv.split_once('=').unwrap_or((kv, ""));
        match k {
            "vm" => q.vm_only = true,
            "psb" => {
                let psb = crate::synth::try_from_base64(v.as_bytes()).map_err(|_| no_memory())?;
                q.psb = std::borrow::Cow::Owned(psb.unwrap_or_default());
            }
            "fps" => {
                q.delay_ms = match v {
                    "100" => Some(10),
                    "50" => Some(20),
                    "25" => Some(40),
                    _ => q.delay_ms,
                }
            }
            "a" | "b" | "c" => {
                // A number, maybe below zero (a control's range may be);
                // anything else — empty, junk, 32,768 or more — leaves the
                // slot unset: the formula's default (js/psikit.js `num`
                // reads a link the same way).
                let (neg, digits) = v.strip_prefix('-').map_or((false, v), |d| (true, d));
                if let Some(n) = psi::number(digits) {
                    q.sliders[usize::from(k.as_bytes()[0] - b'a')] = Some(if neg { -n } else { n });
                }
            }
            _ => {}
        }
    }
    Ok(q)
}

/// What the [`Governor`] can keep in budget at a frame time asked (ms):
/// [`MAX_EST_US`], and every refresh (grid 10 ms, slowest step 80 ms) 32
/// ms (`psi::tier_limit_us`).
fn tier_limit(delay_ms: u8) -> u32 {
    MAX_EST_US.min(Governor::slowest_budget_us(grid(delay_ms)))
}

/// The frame time a Formula of `est` µs asking for `delay_ms` opens at:
/// that, or 20 (every 2nd refresh) when it is too heavy to keep a faster
/// one but not that (`psi::opens_ms`): played, not refused. By the rate
/// it asks, not the glow's floor ([`grid`]): one opened under the glow
/// keeps a rate it can keep once the glow is off.
fn opens_at(delay_ms: u8, est: u32) -> u8 {
    let asked = MAX_EST_US.min(Governor::slowest_budget_us(u32::from(delay_ms)));
    if delay_ms < 20 && est > asked {
        20
    } else {
        delay_ms
    }
}

/// Load `q`'s program and hold it to what the [`Governor`] can keep in
/// budget ([`tier_limit`]) at the frame rate it opens at ([`opens_at`]).
/// The program, the estimate and that frame time (ms: the path's `fps=`,
/// else the formula's rate line, else 20; 20 for a fast one too heavy for it).
fn compile(q: &Query) -> Result<(ProgBox, u32, u8), psi::Error> {
    let t0 = clock().map(|c| (c, c()));
    let prog = load_boxed(q.bytes(), psi::psb::Which::Play)?;
    if let Some((c, t0)) = t0 {
        set_stat(2, c().wrapping_sub(t0));
    }
    let est = prog.esp32_us();
    let delay = q
        .delay_ms
        .or(prog.frame_ms().map(|ms| ms as u8))
        .unwrap_or(20);
    let delay = opens_at(delay, est);
    let limit = tier_limit(delay);
    if est > limit {
        return Err(psi::Error {
            start: 0,
            end: 0,
            msg: format!(
                "this formula is too heavy for the panel (about {} ms a frame; the limit is {} ms) — simplify it",
                est.div_ceil(1000),
                limit / 1000
            ),
        });
    }
    Ok((prog, est, delay))
}

/// The ms into its loop a frame at `ms` (the clock) draws `t` at. Raced,
/// the refresh's own time wrapped at exactly the loop's length (`loop
/// 4.85` at 4,850 ms, as the browser's preview does; a `loop forever`
/// one's passes, its `t` unread); else the frame of the grid at or before
/// it, the loop `n` whole frames of `grid` ms (held frames skip some,
/// never draw between them).
fn loop_ms_at(ms: u32, raced: bool, loop_ms: u32, n: u32, grid: u32) -> u32 {
    match (raced, loop_ms) {
        (true, 0) => ms % (n * grid),
        (true, lp) => ms % lp,
        (false, _) => ms / grid % n * grid,
    }
}

/// What the governor starts from: the estimate with the still cache when
/// the formula has values for one and the gate would let it take it now
/// (it is taken on the first frame, which the governor leaves out), else
/// `est` (every step every frame). The refusal limit is always held to
/// `est`: the cache may be refused or let go at any time.
fn start_estimate(prog: &psi::Prog, est: u32) -> u32 {
    let still = prog.still_lanes() > 0 && still_allowed(psi::Still::bytes_for(prog));
    match (still, jit_built()) {
        (true, true) => prog.esp32_us_jit_still(),
        (true, false) => prog.esp32_us_still(),
        (false, true) => est.min(prog.esp32_us_jit()),
        (false, false) => est,
    }
}

/// Whether formulas here may be drawn by the JIT (built for the ESP32 with
/// `psi-jit`, and the setting on): the governor starts from its estimate.
fn jit_built() -> bool {
    cfg!(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf")) && jit_allowed()
}

/// The frame grid for a frame time asked (ms), floored like [`PsiFx::ms`].
fn grid(delay_ms: u8) -> u32 {
    u32::from(delay_ms.max(crate::fx::floor()))
}

/// What a formula that draws gets when the heap hasn't its canvas (4 KB,
/// 8 KB for one that paints): as the compiler's own thread does when it
/// can't start.
pub const NO_CANVAS: &str = "the display is short of memory just now: try again in a moment";

/// The heap a canvas for `prog` takes ([`canvas_for`]): none for one that
/// doesn't draw, the ink plane for one that does, the paint plane too for
/// one that paints.
pub fn canvas_bytes(prog: &psi::Prog) -> usize {
    if !prog.draws() {
        return 0;
    }
    // (One that only paints paints into the ink plane: `psi::Ink`.)
    std::mem::size_of::<psi::Ink>()
        + if prog.paints() && !prog.paint_only() { std::mem::size_of::<psi::Plane>() } else { 0 }
}

/// A canvas for `prog` if it draws, with the planes it uses (taken from
/// the heap only if it may fail: `None` for one that doesn't draw, `Err`
/// when the heap hasn't them). `held`, the canvas on hand, is taken and
/// fitted (the paint plane taken or let go); refused, it is left as it was
/// for the program it serves.
fn canvas_for(
    prog: &psi::Prog,
    held: &mut Option<Box<psi::Ink>>,
) -> Result<Option<Box<psi::Ink>>, psi::Error> {
    if !prog.draws() {
        return Ok(None);
    }
    let fitted = hinted(ARENA_CANVAS, || match held.as_deref_mut() {
        Some(k) => k.try_fit(prog).then(|| held.take()).flatten(),
        None => psi::Ink::try_boxed_for(prog),
    });
    match fitted {
        Some(k) => Ok(Some(k)),
        None => Err(psi::Error {
            start: 0,
            end: 0,
            msg: NO_CANVAS.to_string(),
        }),
    }
}

/// A formula's compile error as an open error: `InvalidInput` with the
/// compiler's sentence (the firmware's `/api/play` makes it a 400; an
/// unknown `@` path is `InvalidData`, a 415).
pub fn io_error(e: psi::Error) -> std::io::Error {
    let kind = if e.msg == NO_SUCH_FORMULA || e.msg == SENT_GONE {
        std::io::ErrorKind::NotFound
    } else {
        std::io::ErrorKind::InvalidInput
    };
    std::io::Error::new(kind, e.msg)
}

/// Whether an open failed only for the heap ([`psi::NO_MEMORY`], as
/// [`io_error`] makes it): it may open once the memory something else holds
/// is let go (the Formula on screen, `Engine::retune`).
pub fn is_no_memory(e: &std::io::Error) -> bool {
    says(e, psi::NO_MEMORY)
}

/// Whether `e` is [`io_error`]'s of the sentence `what`, asked without a
/// copy of it: the heap is short when this is.
pub(crate) fn says(e: &std::io::Error, what: &str) -> bool {
    use std::fmt::Write;
    struct Rest<'a>(&'a str);
    impl Write for Rest<'_> {
        fn write_str(&mut self, s: &str) -> std::fmt::Result {
            self.0 = self.0.strip_prefix(s).ok_or(std::fmt::Error)?;
            Ok(())
        }
    }
    let mut rest = Rest(what);
    e.kind() == std::io::ErrorKind::InvalidInput && write!(rest, "{e}").is_ok() && rest.0.is_empty()
}

/// A zeroed `Box<T>`, or `None` when the heap has no block for it.
///
/// # Safety
/// All-zero must be a valid `T`.
unsafe fn try_zeroed<T>() -> Option<Box<T>> {
    let layout = std::alloc::Layout::new::<T>();
    // SAFETY: `T` is not zero-sized (the callers' are KBs); a non-null
    // block of `layout` from the global allocator is what `Box` frees.
    let p = unsafe { std::alloc::alloc_zeroed(layout) } as *mut T;
    (!p.is_null()).then(|| unsafe { Box::from_raw(p) })
}

/// `v` boxed, or `None` when the heap has no block for it.
fn try_boxed<T>(v: T) -> Option<Box<T>> {
    let layout = std::alloc::Layout::new::<T>();
    debug_assert!(layout.size() > 0);
    // SAFETY: `T` is not zero-sized (the caller's is 36 B); a non-null
    // block of `layout` from the global allocator, written with `v`
    // before the `Box` takes it, is what `Box` frees.
    let p = unsafe { std::alloc::alloc(layout) } as *mut T;
    if p.is_null() {
        return None;
    }
    unsafe { p.write(v) };
    Some(unsafe { Box::from_raw(p) })
}

/// The compile error for an open the heap can't hold just now.
fn no_memory() -> psi::Error {
    psi::Error {
        start: 0,
        end: 0,
        msg: psi::NO_MEMORY.to_string(),
    }
}

/// Why a formula's path does not open (`None` if it is not a formula, or
/// it does).
pub fn open_error(path: &str) -> Option<std::io::Error> {
    if !crate::synth::is_formula(path) {
        return None;
    }
    PsiFx::from_query(&path[crate::synth::FORMULA.len()..]).err().map(io_error)
}

impl PsiFx {
    /// The effect for what follows `@formula` on a path (`?src=…`, the
    /// query alone, or `:<name>?…` for a bundled one), or why not.
    pub fn from_query(q: &str) -> Result<PsiBox, psi::Error> {
        Self::open(resolve(q)?)
    }

    /// The effect for a compiled Formula (read from its file) with `opts`.
    pub fn from_bytes(psb: &[u8], opts: &str) -> Result<PsiBox, psi::Error> {
        Self::open(with_bytes(psb, opts)?)
    }

    /// [`from_bytes`](Self::from_bytes) of bytes that are done with once the
    /// program is loaded: they go before its canvas is asked for.
    pub fn from_vec(psb: Vec<u8>, opts: &str) -> Result<PsiBox, psi::Error> {
        Self::open(with_bytes(psb, opts)?)
    }

    fn open(q: Query) -> Result<PsiBox, psi::Error> {
        // (The box first, as before the store was sized per Formula: on a
        // short heap it is the one refused, before the load's own working
        // memory is asked for.)
        let mut fx = PsiBox::try_new().ok_or_else(no_memory)?;
        let (prog, est, delay) = compile(&q)?;
        clock_check(&prog)?;
        fx.vm_only = q.vm_only;
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        {
            fx.jit_key = jit_key(q.bytes());
        }
        let sliders = q.sliders;
        drop(q);
        fx.prog = prog;
        fx.ink = canvas_for(&fx.prog, &mut None)?;
        fx.clock = reads_clock(&fx.prog);
        fx.delay_ms = delay;
        let s = fx.prog.meta().values(sliders);
        fx.set_sliders(s);
        fx.inputs.seed = next_seed();
        fx.gov = Governor::new(start_estimate(&fx.prog, est), fx.ms());
        // Where its working memory landed (the scratch's lanes and the
        // canvas): a frame's cost can depend on which SRAM bank they share
        // with the panel's DMA (the firmware logs its rows' range at boot).
        log::info!(
            "formula: scratch at {:p}, canvas at {:?}",
            &fx.scratch as *const _,
            fx.ink.as_deref().map(|k| k as *const psi::Ink)
        );
        Ok(fx)
    }

    /// The `seed` a formula that never repeats plays with (a new one at
    /// each open): tests, and the simulator's `--seed`.
    pub fn set_seed(&mut self, seed: i32) {
        self.inputs.seed = seed;
    }

    /// The `seed` it plays with (Q16.16, 0..1): a preview given it draws a
    /// `loop forever` formula's picture as the panel does.
    pub fn seed(&self) -> i32 {
        self.inputs.seed
    }

    fn set_sliders(&mut self, s: [i32; 3]) {
        self.inputs.a = s[0];
        self.inputs.b = s[1];
        self.inputs.c = s[2];
    }

    /// Take another query's formula, sliders and frame rate in place (a
    /// live edit on the panel, [`Retune::Edit`], or `/api/play` of another
    /// Formula over this one, [`Retune::Play`]): the clock and the working
    /// memory stay. The governor's level goes on for an edit (a heavier
    /// formula starting at least as slow as its estimate says) and starts
    /// from the new estimate for a play; the raced frames' hold never stays
    /// ([`Governor::retune`]). Only a program's worth (3.4 KB) is
    /// allocated, and only while loading.
    pub fn retune_from(&mut self, q: &str, how: Retune) -> Result<(), psi::Error> {
        let q = resolve(q)?;
        let (prog, est, delay) = compile(&q)?;
        clock_check(&prog)?;
        self.vm_only = q.vm_only;
        // A formula that starts drawing takes its canvas here, between
        // frames (as an open does); one that stops gives it back.
        self.ink = canvas_for(&prog, &mut self.ink)?;
        // The still cache keeps its lanes for a formula with as many values
        // (the next full frame keeps the new formula's: it checks), else
        // lets them go and the next frame asks again.
        if self.still.held_bytes() != psi::Still::bytes_for(&prog) {
            self.still.release();
            set_still_held(0);
        }
        self.prog = prog;
        // Another program: its slow layers are drawn again (or their
        // picture let go).
        if self.prog.rate().is_none() {
            self.held = None;
        } else if let Some(h) = self.held.as_deref_mut() {
            h.forget();
        } else {
            self.held_tried = 0;
        }
        // Another program: its kernel (if any) is made once the edits pause
        // (`Jit::settling`), the VM drawing meanwhile.
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        {
            self.jit = jit::Jit::settling(0);
            self.jit_key = jit_key(q.bytes());
        }
        self.clock = reads_clock(&self.prog);
        self.full = 0;
        self.delay_ms = delay;
        let s = self.prog.meta().values(q.sliders);
        self.set_sliders(s);
        self.gov.retune(Governor::new(start_estimate(&self.prog, est), self.ms()), how);
        self.beam_told = false;
        RETUNED.store(self.gov.delay_ms(self.ms()) << 16 | self.ms(), Ordering::Relaxed);
        Ok(())
    }

    fn ms(&self) -> u32 {
        u32::from(self.delay_ms.max(crate::fx::floor()))
    }

    /// Tests: its governor (the level a retune left, and so on).
    #[cfg(test)]
    pub(crate) fn governor(&self) -> &Governor {
        &self.gov
    }

    /// The nominal frame time (the governor may hold frames longer).
    pub fn delay(&self) -> Duration {
        Duration::from_millis(u64::from(self.ms()))
    }

    /// The loop as played: raced (or under a streamed look), exactly its `loop` (`t` the refresh's
    /// time in it: [`loop_ms_at`]); else its frames on the nominal grid
    /// (and a `loop forever` one's passes).
    pub fn loop_time(&self) -> Duration {
        match self.prog.loop_ms() {
            lp if (self.racing || self.under_look) && lp > 0 => Duration::from_millis(u64::from(lp)),
            _ => Duration::from_millis(u64::from(self.loop_frames() * self.ms())),
        }
    }

    pub fn program(&self) -> &psi::Prog {
        &self.prog
    }

    /// The last frame's `t`, ms into the loop, and whether it was raced
    /// (tests).
    #[cfg(test)]
    fn last_t(&self) -> (u32, bool) {
        (((i64::from(self.inputs.t) * 1000 + 32_768) >> 16) as u32, self.racing)
    }
}

impl PsiFx {
    /// Before a frame: let the still cache go when the gate says (a
    /// transition or a look needs the heap), or take it when it allows (at
    /// most once a second after a refusal; every frame without a clock).
    fn still_step(&mut self, clocked: bool, now: u32) {
        let need = psi::Still::bytes_for(&self.prog);
        if need == 0 {
            return;
        }
        if self.still.is_held() {
            if !still_allowed(0) {
                self.still.release();
                set_still_held(0);
                log::info!("formula: still cache ({need} B) given back to the heap");
            }
            return;
        }
        let due = !clocked
            || !self.still_once
            || self.still_tried == 0
            || now.wrapping_sub(self.still_tried) >= CANVAS_RETRY_US;
        if !due {
            return;
        }
        if still_allowed(need) && self.still.take(&self.prog) {
            self.still_tried = 0;
            self.still_once = true;
            set_still_held(need as u32);
            // This frame keeps the values (every step runs): left out.
            self.gov.edited();
            log::info!("formula: still cache taken ({need} B)");
        } else {
            self.still_tried = now | 1;
        }
    }
}

impl PsiFx {
    /// Before a frame of a `rate` formula: take the held picture when the
    /// still cache's gate allows (at most once a second after a refusal;
    /// every frame without a clock), let it go when the gate says.
    fn held_step(&mut self, clocked: bool, now: u32) {
        if self.prog.rate().is_none() {
            return;
        }
        if self.held.is_some() {
            if !still_allowed(0) {
                self.held = None;
            }
            return;
        }
        let due = !clocked || self.held_tried == 0 || now.wrapping_sub(self.held_tried) >= CANVAS_RETRY_US;
        if !due {
            return;
        }
        if still_allowed(psi::Held::BYTES) {
            self.held = psi::Held::try_boxed();
        }
        if self.held.is_some() {
            self.held_tried = 0;
            // This frame draws every slow row: left out.
            self.gov.edited();
        } else {
            self.held_tried = now | 1;
        }
    }
}

/// Where the playing formula's working memory is (`display.buffers` in
/// the firmware's `/api/status`: which SRAM pool each landed in, against
/// CPU0's DMA traffic, display-isolation 2026-11-02): the formula's one
/// allocation (program and VM scratch), its ink plane, its paint plane and
/// its JIT kernel; 0 for none. Noted at each of its frames, cleared when
/// it goes.
pub static BUFFERS: [AtomicUsize; 4] = [const { AtomicUsize::new(0) }; 4];
/// [`BUFFERS`]' entries.
pub const BUF_FX: usize = 0;
pub const BUF_INK: usize = 1;
pub const BUF_PLANE: usize = 2;
pub const BUF_KERNEL: usize = 3;
/// Bytes of the formula's one allocation.
pub const FX_BYTES: usize = std::mem::size_of::<PsiFx>();
/// Bytes of an ink plane (with its paint plane's pointer), and of a paint
/// plane.
pub const INK_BYTES: usize = std::mem::size_of::<psi::Ink>();
pub const PLANE_BYTES: usize = std::mem::size_of::<psi::Plane>();

/// The firmware's `formula_arena` (a dev setting): while this names an
/// allocation the formula is about to make ([`ARENA_FX`], [`ARENA_CANVAS`]),
/// the firmware's allocator serves it from an arena it set aside at boot,
/// so the formula's memory lands in the same place every time. 0: none
/// (and nothing reads it off the device).
pub static ARENA_HINT: AtomicUsize = AtomicUsize::new(0);
pub const ARENA_FX: usize = 1;
pub const ARENA_CANVAS: usize = 2;
/// The formula's program (its store sized by the formula: the arena's slot
/// holds the biggest).
pub const ARENA_PROG: usize = 3;

/// Run `f` with [`ARENA_HINT`] at `hint`.
fn hinted<T>(hint: usize, f: impl FnOnce() -> T) -> T {
    ARENA_HINT.store(hint, Ordering::Relaxed);
    let r = f();
    ARENA_HINT.store(0, Ordering::Relaxed);
    r
}

impl PsiFx {
    /// Note where this formula's memory is ([`BUFFERS`]).
    fn note_buffers(&self) {
        BUFFERS[BUF_FX].store(self as *const PsiFx as usize, Ordering::Relaxed);
        let ink = self.ink.as_deref();
        BUFFERS[BUF_INK].store(ink.map_or(0, |k| k as *const psi::Ink as usize), Ordering::Relaxed);
        let plane = ink.and_then(|k| k.1.as_deref());
        BUFFERS[BUF_PLANE].store(plane.map_or(0, |p| p as *const psi::Plane as usize), Ordering::Relaxed);
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        BUFFERS[BUF_KERNEL].store(self.jit.kernel_addr(), Ordering::Relaxed);
    }
}

impl Drop for PsiFx {
    fn drop(&mut self) {
        if self.still.is_held() {
            set_still_held(0);
        }
        if BUFFERS[BUF_FX].load(Ordering::Relaxed) == self as *const PsiFx as usize {
            for b in &BUFFERS {
                b.store(0, Ordering::Relaxed);
            }
        }
    }
}

impl Effect for PsiFx {
    fn name(&self) -> &'static str {
        "psi"
    }

    fn loop_frames(&self) -> u32 {
        let lp = if self.prog.forever() {
            PASS_MS
        } else {
            self.prog.loop_ms()
        };
        (lp / self.ms()).max(1)
    }

    fn frame(&mut self, t: Duration, canvas: &mut Canvas) -> Duration {
        #[cfg(feature = "psi-stats")]
        psi::stats::stamp(0);
        let d = self.frame_inner(t, canvas);
        #[cfg(feature = "psi-stats")]
        psi::stats::stamp(4);
        d
    }
}

impl PsiFx {
    fn frame_inner(&mut self, t: Duration, canvas: &mut Canvas) -> Duration {
        let n = self.loop_frames();
        let grid = self.ms();
        let ms = (t.as_secs() as u32)
            .wrapping_mul(1000)
            .wrapping_add(t.subsec_millis());
        // The frame of the grid at or before `t`: held frames skip some, never
        // draw between them. A raced frame is on the panel's refresh grid
        // instead: its own `t` (one `t` a frame, the picture the browser
        // draws for it).
        // (Not a `rate` formula: on the refresh grid its held slow rows are
        // due 0, 1 or 2 bands a frame before its rows start, which moved
        // the start by milliseconds — Storm front raced went from 20 to
        // 32 ms frames with 213 misses a minute on a test board, beam-rate-fix.)
        // (A JIT trial's frames race too: the trial times the way the frames
        // will be drawn, the pair sink's calls and marks included.)
        self.racing = self.drawn > 0
            && self.prog.rate().is_none()
            && clock().is_some()
            && beam_hooks().is_some();
        self.under_look = !self.racing
            && self.drawn > 0
            && self.prog.rate().is_none()
            && clock().is_some()
            && look_over().is_some();
        set_look_held(false);
        let i = loop_ms_at(ms, self.racing || self.under_look, self.prog.loop_ms(), n, grid);
        self.inputs.t = psi::Inputs::at_ms(i);
        // (One that never repeats: its own time since it opened.)
        self.inputs.tw = psi::Inputs::wide_ms(self.played_ms);
        if let Some(now) = self.clock.then(crate::synth::wall_now).flatten() {
            self.inputs.hour = now.hour;
            self.inputs.minute = now.minute;
            self.inputs.second = now.second;
        }
        if reads_world(&self.prog) {
            fill_world(&mut self.inputs.world);
        }
        let d = self.render(canvas);
        self.drawn = self.drawn.saturating_add(1);
        let us = d.as_micros() as u64 + u64::from(self.played_us);
        self.played_ms += us / 1000;
        self.played_us = (us % 1000) as u32;
        d
    }

    /// Draw the frame of `self.inputs` and say how long it shows.
    fn render(&mut self, canvas: &mut Canvas) -> Duration {
        let grid = self.ms();
        let clock = clock();
        let t0 = clock.map_or(0, |c| c());
        // A formula that draws but has no canvas (a clone made when the heap
        // hadn't 4 KB) draws without it, `ink` 0, and asks again once a
        // second (every frame without a clock: the simulator, the tests).
        if self.prog.draws() && self.ink.is_none() {
            let due = clock.is_none()
                || self.ink_tried == 0
                || t0.wrapping_sub(self.ink_tried) >= CANVAS_RETRY_US;
            if due {
                self.ink = psi::Ink::try_boxed_for(&self.prog);
                self.ink_tried = if self.ink.is_some() { 0 } else { t0 | 1 };
            }
        }
        self.still_step(clock.is_some(), t0);
        self.held_step(clock.is_some(), t0);
        // Racing the beam: planned (any wait for its window left out of
        // the governor's time), else drawn as before.
        let hooks = beam_hooks().filter(|_| self.racing);
        let cycle = hooks.and_then(|h| (h.begin)());
        let est = self.gov.avg_us();
        let holds = crate::scan::beam_holds(grid * 1000, cycle.unwrap_or(0));
        let frames = self.gov.beam_hold(&holds);
        // The in-play check's VM frames are asked about, and held for,
        // the VM's time ([`hold_for`]), not the kernel's: a VM frame of 7 ms
        // in a kernel's 6.5 ms budget would be late, and one the scan would
        // overtake goes to the blit (where the kernel draws: the check
        // counts raced frames only). The governor is not told
        // (`Choice::governs`), so the hold after it is the kernel's again.
        let vm_hint: Option<u32> = {
            #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
            {
                self.jit.vm_hint()
            }
            #[cfg(not(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf")))]
            {
                None
            }
        };
        let est_frame = vm_hint.map_or(est, |v| est.max(v));
        // A frame the scan would overtake however it started: drawn whole
        // and blitted paced on the refresh grid (`blit_end`), never late.
        let fresh = hooks.is_some() && cycle.is_some() && !std::mem::replace(&mut self.beam_told, true);
        // (Asked at a fast refresh, for a frame whose rows may be slower
        // than the scan, and once a Formula: at 125 Hz a frame every refresh
        // does no more than before fast refresh.)
        // (And while the racer has the frames at the blit: its dwell decides
        // when they race again. Not asked then, a Formula whose rows hover
        // at the scan's pace, ~7.49 ms at 125 Hz, went raced, blitted,
        // raced frame by frame through the dwell.)
        let blitted_last = std::mem::take(&mut self.blitted_last);
        let ask = |c: u32| fresh || blitted_last || holds.fine || est_frame > 15 * (c / crate::scan::PAIRS as u32);
        let blit_cycle = match (hooks, cycle) {
            (Some(h), Some(c)) if ask(c) && !(h.fits)(est_frame, fresh) => Some((h, c)),
            _ => None,
        };
        self.blitted_last = blit_cycle.is_some();
        let hooks = hooks.filter(|_| cycle.is_some() && blit_cycle.is_none());
        let frames = match (hooks, cycle, vm_hint) {
            (Some(_), Some(c), Some(vm)) => {
                self.hold_vm = hold_for(frames, c, vm);
                self.hold_vm
            }
            _ => frames,
        };
        let t0 = match (hooks, clock) {
            (Some(_), Some(c)) => c(),
            _ => t0,
        };
        // With `panel_split`, each pair's top row told as it is drawn
        // (the hooks put its bottom row up a refresh later).
        self.scratch.set_beam_tops(hooks.is_some() && beam_split());
        let (bytes, dirty) = canvas.bytes_and_dirty_mut();
        // Only what changed is marked (the canvas holds the frame before:
        // the `Effect` contract; what differs from it is what the panel
        // lacks, the map marking the rest). A Formula that keeps changing
        // half the panel or more (Tunnel, Time gate, Plasma, Big clock) is
        // not compared, only checked again now and then: there the compare
        // costs more than the blit saves (`FULL_PX`). A kernel's frame
        // compares as the VM's does.
        let compare = !old() && (self.full < FULL_RUN || self.uncompared >= RECHECK);
        let mut changed = [0u32; psi::H];
        // A `rate` formula with its slow layers held: the slow rows due
        // first (the VM's, for the kernel's frames and the VM's alike).
        // Timed apart: the trial times the rest (the part kernel and VM
        // draw differently), and the governor counts slow rows beyond a
        // band's at a band's share — on a slower grid more bands are due a
        // frame, and that must not hold the formula there.
        let mut slow_us = 0u32;
        let mut slow_fair = 0u32;
        if let (Some(h), Some(band)) = (self.held.as_deref_mut(), self.prog.rate_rows()) {
            let ta = clock.map_or(0, |c| c());
            let rows = h.update::<LANES>(&self.prog, &mut self.scratch, &self.inputs, &tables());
            slow_us = clock.map_or(0, |c| c()).wrapping_sub(ta);
            slow_fair = if band > 0 && rows > band {
                (u64::from(slow_us) * u64::from(band) / u64::from(rows)) as u32
            } else {
                slow_us
            };
        }
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        let (trial, t1) = (self.jit.timing(), clock.map_or(0, |c| c()));
        let mut marked = 0u32;
        let drawn = match hooks {
            Some(h) => {
                // Racing the beam: each pair marked and written as it is
                // drawn, then forgotten: the blit after the tick finds
                // nothing (a mark from before, a new tint's, is written
                // with its pair).
                // (With the split, the top rows told first: `tops`.)
                let mut tops = 0u32;
                let mut pair = h.pair;
                let mut tell = |p: usize, out: &[u8], a: u32, b: u32| {
                    const HALF: usize = psi::H / 2;
                    if p == psi::BEAM_START {
                        if (h.start)(est_frame, frames) {
                            pair = h.pair_lags;
                        }
                        return;
                    }
                    let w = crate::canvas::WIDTH as u32;
                    if p & psi::BEAM_TOP != 0 {
                        // A top row, its bottom row still the frame
                        // before's: the hook clears what it writes.
                        let p = p & !psi::BEAM_TOP;
                        tops |= 1 << p;
                        marked += if compare {
                            mark_pair(dirty, p, a, 0)
                        } else {
                            dirty.mark_span(p, 0, crate::canvas::WIDTH);
                            w
                        };
                        return pair(psi::BEAM_TOP | p, out, dirty);
                    }
                    let top = tops & (1 << p) == 0;
                    marked += match (compare, top) {
                        (true, _) => mark_pair(dirty, p, if top { a } else { 0 }, b),
                        (false, true) => {
                            dirty.mark_span(p, 0, crate::canvas::WIDTH);
                            dirty.mark_span(p + HALF, 0, crate::canvas::WIDTH);
                            2 * w
                        }
                        (false, false) => {
                            dirty.mark_span(p + HALF, 0, crate::canvas::WIDTH);
                            w
                        }
                    };
                    pair(p, out, dirty);
                    dirty.clear_row(p);
                    dirty.clear_row(p + HALF);
                };
                self.draw(bytes, compare.then_some(&mut changed), Some(&mut tell))
            }
            None => {
                // (A frame blitted on the refresh grid keeps its hold: a
                // status read during its draw saw 0, "not on the grid".)
                if blit_cycle.is_none() {
                    BEAM_US.store(0, Ordering::Relaxed);
                }
                self.draw(bytes, compare.then_some(&mut changed), None)
            }
        };
        #[cfg(feature = "psi-stats")]
        if self.prog.rate().is_some() {
            let k = if self.held.is_none() { 2 } else { 0 };
            RATE_FRAMES[k].fetch_add(1, Ordering::Relaxed);
            if drawn {
                RATE_FRAMES[1].fetch_add(1, Ordering::Relaxed);
            }
        }
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        let t2 = clock.map_or(0, |c| c());
        if hooks.is_some() {
            self.counted(compare, marked);
        } else if compare {
            let marked = mark_changed(dirty, &changed);
            self.counted(true, marked);
        } else {
            dirty.mark_all();
            self.counted(false, 0);
        }
        // After a VM frame: a trial's frame is timed, else a kernel not yet
        // checked is checked against it; a kernel's trial frame is timed.
        // (A raced trial frame is timed at its end: `beam_end`; so are the
        // in-play check's, raced only.)
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        if hooks.is_some() {
            self.trial_kernel = drawn;
        }
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        if trial {
            if clock.is_some() {
                if hooks.is_some() {
                    // Raced: timed at the frame's end, less its waits for
                    // the scan (`beam_end`).
                    (self.trial_us, self.trial_kernel) = (t2.wrapping_sub(t1).max(1), drawn);
                } else {
                    self.jit.timed(0, drawn, t2.wrapping_sub(t1), false, self.prog.rate().is_none());
                }
            }
        } else if !drawn {
            self.jit_check(bytes);
        }
        // The governor learns neither from a VM frame drawn to compare nor
        // from one that built or checked the kernel too (a build and a
        // check are a frame's VM and a kernel's frame more: f4.5's ~12 ms
        // stepped it to every 4th refresh for its first seconds).
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        {
            self.gov_skip = !Choice::governs(trial, drawn) || self.jit.take_worked();
        }
        #[cfg(not(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf")))]
        let _ = drawn;
        if let Some(h) = hooks {
            return self.beam_end(h, bytes, dirty, cycle.unwrap_or(0), clock, t0, grid, holds);
        }
        let Some(c) = clock else {
            return self.delay();
        };
        let us = c().wrapping_sub(t0).wrapping_sub(slow_us).wrapping_add(slow_fair);
        if let Some((h, cycle)) = blit_cycle {
            return self.blit_end(h, us, cycle, grid, holds);
        }
        if let Some((cycle, extra)) = look_over().filter(|_| self.under_look) {
            return self.look_end(us, extra, cycle, grid);
        }
        note_render(us);
        if !std::mem::take(&mut self.gov_skip) && self.gov.observe(us, grid) {
            log::info!(
                "formula: {} us a frame -> {} ms frames (asked {grid})",
                self.gov.avg_us(),
                self.gov.delay_ms(grid)
            );
        }
        let ms = self.gov.delay_ms(grid);
        #[cfg(feature = "psi-stats")]
        if self.prog.rate().is_some() && ms > grid {
            RATE_FRAMES[3].fetch_add(1, Ordering::Relaxed);
        }
        set_stat(0, self.gov.avg_us());
        set_stat(1, ms << 16 | grid);
        Duration::from_millis(u64::from(ms))
    }

    /// Draw the frame of `self.inputs` into `bytes`, what changed into
    /// `changed` when given: the kernel if it draws this frame (`true`),
    /// else the VM — racing the beam with `sink`, over a `rate` formula's
    /// held slow rows, or whole. One call for every way (out of line:
    /// each way's ~10-argument call written once, not per path in
    /// `render`).
    #[inline(never)]
    fn draw(&mut self, bytes: &mut [u8], mut changed: Option<&mut [u32; psi::H]>, sink: Option<psi::PairSink<'_>>) -> bool {
        self.note_buffers();
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        let mut sink = sink;
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        if self.jit_render(bytes, changed.as_deref_mut(), sink.as_deref_mut().map(|s| s as psi::PairSink<'_>)) {
            return true;
        }
        let tables = tables();
        let ink = self.ink.as_deref_mut();
        let still = Some(&mut self.still);
        match (sink, self.held.as_deref().filter(|_| self.prog.rate().is_some())) {
            // (Never a `rate` formula's frame: see `frame_inner`.)
            (Some(s), _) => {
                psi::render_rows_beam::<LANES>(&self.prog, &mut self.scratch, ink, still, &self.inputs, &tables, None, bytes, changed, s)
            }
            // A `rate` formula: the rest over the slow rows held.
            (None, Some(h)) => psi::render_fast::<LANES>(
                &self.prog,
                &mut self.scratch,
                ink,
                still,
                &self.inputs,
                &tables,
                Some(h.picture()),
                u32::MAX,
                bytes,
                changed,
            ),
            (None, None) => match changed.take() {
                Some(c) => psi::render_rows_changed::<LANES>(
                    &self.prog,
                    &mut self.scratch,
                    ink,
                    still,
                    &self.inputs,
                    &tables,
                    None,
                    u32::MAX,
                    bytes,
                    c,
                ),
                None => psi::render_rows_still::<LANES>(
                    &self.prog,
                    &mut self.scratch,
                    ink,
                    still,
                    &self.inputs,
                    &tables,
                    None,
                    u32::MAX,
                    bytes,
                ),
            },
        }
        false
    }

    /// The compare's bookkeeping after a frame that marked `marked` pixels
    /// (`compare` false: not compared, all marked).
    fn counted(&mut self, compare: bool, marked: u32) {
        if compare {
            self.full = if marked >= FULL_PX {
                self.full.saturating_add(1)
            } else {
                0
            };
            self.uncompared = 0;
        } else {
            self.uncompared = self.uncompared.saturating_add(1);
        }
    }

    /// A raced frame written: the governor told its time (render and
    /// writes, less any wait for the scan) against its refresh grid, and
    /// the delay to the next, locked onto the scan
    /// ([`crate::scan::beam_delay_us`]).
    #[allow(clippy::too_many_arguments)]
    fn beam_end(
        &mut self,
        h: BeamHooks,
        bytes: &[u8],
        dirty: &mut crate::canvas::DirtyMap,
        cycle: u32,
        clock: Option<Clock>,
        t0: u32,
        grid: u32,
        holds: crate::scan::Holds,
    ) -> Duration {
        let (err, waited, late, hitch) = (h.end)(bytes, dirty);
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        if self.trial_us > 0 {
            let us = raced_trial_us(std::mem::take(&mut self.trial_us), waited);
            self.jit.timed(0, self.trial_kernel, us, true, self.prog.rate().is_none());
        } else {
            // (`hitch`: late, or its start late for its window.)
            self.jit.raced(0, self.trial_kernel, late || hitch, err, cycle);
        }
        // (`holds`: the frame's, worked out once in `render`.)
        // (An in-play check's VM frame: the hold it was given.)
        let held = match std::mem::take(&mut self.hold_vm) {
            0 => self.gov.beam_hold(&holds),
            f => f,
        };
        let budget = beam_budget_us(held * cycle, cycle);
        let govern = !std::mem::take(&mut self.gov_skip);
        // (Hitches are a fast refresh's: not asked at the default timing.)
        let hitch = hitch_counts(hitch, clock.map_or(0, |c| c()));
        if govern && holds.fine && self.gov.note_hitch(hitch, &holds) {
            log::info!("formula: over 1 in 100 frames every refresh hitched -> every 2nd refresh for a while");
        }
        if govern && self.gov.note_late(late, budget) {
            log::info!(
                "formula: over 1 in 1,000 raced frames late near its budget -> every {} refreshes for a while",
                self.gov.beam_hold(&holds)
            );
        }
        if let Some(c) = clock {
            let us = c().wrapping_sub(t0).saturating_sub(waited);
            note_render(us);
            // (At the default timing straight to the rule before fast
            // refresh: its once-a-frame code as it was.)
            let stepped = match holds.fine {
                false => govern && self.gov.observe_beam(us, holds.unit * holds.cycle, holds.cycle),
                true => govern && self.gov.observe_beam_hold(us, &holds),
            };
            if stepped {
                GOV_STEPS.fetch_add(1, Ordering::Relaxed);
                log::info!(
                    "formula: {} us a frame raced -> every {} refreshes (asked {grid} ms)",
                    self.gov.avg_us(),
                    self.gov.beam_hold(&holds)
                );
            }
        }
        let frames = held;
        let frame_us = frames * cycle;
        set_stat(0, self.gov.avg_us());
        set_stat(1, (((frame_us + 500) / 1000) << 16) | grid);
        BEAM_US.store(frame_us, Ordering::Relaxed);
        Duration::from_micros(u64::from(crate::scan::beam_delay_us(frames, cycle, err)))
    }
}

impl PsiFx {
    /// A frame the scan would have overtaken ([`BeamHooks::fits`]), drawn
    /// whole in `us`: the blit after the tick writes it paced to the scan
    /// (`panel_sync`), so its time is counted with the writes that blit
    /// makes (as a raced frame's are), and it is held on the refresh grid
    /// for the governor's hold or, if more, [`blit_hold`]: lateness becomes
    /// a lower frame rate, never a seam.
    fn blit_end(&mut self, h: BeamHooks, us: u32, cycle: u32, grid: u32, holds: crate::scan::Holds) -> Duration {
        note_render(us);
        let us = us.saturating_add(crate::scan::PAIRS as u32 * crate::scan::RACE_WRITE_BASE_US);
        // (A VM frame drawn to compare with the kernel: not the governor's,
        // `Choice::governs`.)
        let govern = !std::mem::take(&mut self.gov_skip);
        // (Not late, by construction: the late window and its hold age.)
        if govern {
            let _ = self.gov.note_late(false, beam_budget_us(self.gov.beam_hold(&holds) * cycle, cycle));
        }
        if govern && self.gov.observe_beam_hold(us, &holds) {
            GOV_STEPS.fetch_add(1, Ordering::Relaxed);
            log::info!(
                "formula: {} us a frame blitted -> every {} refreshes (asked {grid} ms)",
                self.gov.avg_us(),
                self.gov.beam_hold(&holds)
            );
        }
        let frames = self.gov.beam_hold(&holds).max(blit_hold(self.gov.avg_us(), cycle)).min(crate::scan::MAX_HOLD);
        let frame_us = frames * cycle;
        set_stat(0, self.gov.avg_us());
        set_stat(1, (((frame_us + 500) / 1000) << 16) | grid);
        BEAM_US.store(frame_us, Ordering::Relaxed);
        // Locked onto the scan: the blit (right after this) aimed at the
        // middle of a refresh, where the pacer's target is the next refresh
        // whatever the jitter (half a refresh either way), the error halved
        // into the next delay as a raced frame's is; not N refreshes of an
        // integer row time, whose drift brought the start to the wrap and
        // the target to alternating between two refreshes.
        let err = (h.scan_pos)().map_or(0, |pos| blit_phase_err(pos, cycle));
        Duration::from_micros(u64::from(crate::scan::beam_delay_us(frames, cycle, err)))
    }
}

impl PsiFx {
    /// A frame under a streamed look ([`set_look_over`]), drawn whole in
    /// `us`: the look streams it to the panel next, paced to the scan, its
    /// rows costing `extra_us` more. Held on the refresh grid (`cycle_us`)
    /// for the governor's hold or, if more, [`blit_hold`] of the frame and
    /// the look's rows together (a refresh's wait for the scan, the loop's
    /// slack and the work after it included), so the stream always has its
    /// wait, and aimed at the middle of a refresh as a blitted frame is:
    /// the stream's plan never gives up for want of time, and lateness
    /// becomes a lower frame rate, never a seam.
    fn look_end(&mut self, us: u32, extra_us: u32, cycle: u32, grid: u32) -> Duration {
        note_render(us);
        let holds = crate::scan::beam_holds(grid * 1000, cycle);
        let govern = !std::mem::take(&mut self.gov_skip);
        // (Not late, by construction, as a blitted frame: the late window
        // and its hold age, nothing stale carried back once the look goes.)
        if govern {
            let _ = self.gov.note_late(false, beam_budget_us(self.gov.beam_hold(&holds) * cycle, cycle));
        }
        // (The governor keeps the Formula's own time; the look's, measured
        // by the panel and steady, is added to it for the hold.)
        if govern && self.gov.observe_beam_hold(us, &holds) {
            GOV_STEPS.fetch_add(1, Ordering::Relaxed);
            log::info!(
                "formula: {} us a frame under a look -> every {} refreshes (asked {grid} ms)",
                self.gov.avg_us(),
                self.gov.beam_hold(&holds)
            );
        }
        let frames = look_hold(self.gov.beam_hold(&holds), self.gov.avg_us().saturating_add(extra_us), cycle);
        set_look_held(true);
        let frame_us = frames * cycle;
        set_stat(0, self.gov.avg_us());
        set_stat(1, (((frame_us + 500) / 1000) << 16) | grid);
        let err = beam_installed()
            .and_then(|h| (h.scan_pos)())
            .map_or(0, |pos| blit_phase_err(pos, cycle));
        Duration::from_micros(u64::from(crate::scan::beam_delay_us(frames, cycle, err)))
    }
}

/// The refreshes a Formula's frame under a streamed look is held for
/// ([`PsiFx`]'s `look_end`): the governor's `hold`, or if more what a
/// paced stream of a frame of `avg_us` (the Formula's and the look's rows
/// together) needs ([`blit_hold`]), at most [`crate::scan::MAX_HOLD`].
pub fn look_hold(hold: u32, avg_us: u32, cycle_us: u32) -> u32 {
    hold.max(blit_hold(avg_us, cycle_us)).min(crate::scan::MAX_HOLD)
}

/// How far ahead (µs) of a held Formula's next frame (`look_end`) the
/// look's own frame between them may start and still have its paced
/// stream's wait: the stream's `extra_us`, a refresh's wait for the scan,
/// the loop's slack and the work after it, as [`blit_hold`] counts a
/// frame. Nearer, the look's frame is left to ride on the Formula's (no
/// room to wait: it gave up and tore); further, as under a slow Formula
/// (`fps 10`), the look keeps its own rate between them.
pub fn look_room_us(extra_us: u32, cycle_us: u32) -> u32 {
    extra_us + cycle_us + crate::scan::BEAM_SLACK_US + crate::scan::POST_US
}

/// How far (µs) a blit starting with the scan at `pos` is after (+) or
/// before (−) the middle of its refresh, the aim of a blitted Formula
/// frame ([`PsiFx`]'s `blit_end`), wrapped to half a refresh either way.
pub fn blit_phase_err(pos: u32, cycle_us: u32) -> i32 {
    let c = cycle_us.max(1) as i64;
    let d = (i64::from(pos) - c / 2).rem_euclid(c);
    (if d > c / 2 { d - c } else { d }) as i32
}

pub use crate::scan::blit_hold;

/// psi-probe's counts of a `rate` formula's frames (feature `psi-stats`):
/// drawn with the held picture, drawn by the kernel, drawn without the
/// held picture (from nothing), held longer than the asked grid by the
/// governor.
#[cfg(feature = "psi-stats")]
pub static RATE_FRAMES: [std::sync::atomic::AtomicU32; 4] = [const { std::sync::atomic::AtomicU32::new(0) }; 4];

/// psi-probe's switch (feature `psi-stats`): a Formula's frames as before
/// console-a's Phase A (no compare; every pixel marked, a look's redrawn
/// rows whole), for A/B rows and play lines in one build. Not in a release.
#[cfg(feature = "psi-stats")]
pub static OLD: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// [`OLD`]'s state (false without `psi-stats`).
#[inline(always)]
fn old() -> bool {
    #[cfg(feature = "psi-stats")]
    return OLD.load(Ordering::Relaxed);
    #[cfg(not(feature = "psi-stats"))]
    false
}

/// A frame whose changes marked this many pixels for the blit (half the
/// panel) did not pay for its compare: consolea-b on a test board, per frame
/// (render + blit), Endless road −0.65 ms at ~570 px pushed, Starfield,
/// Glitter, Rotozoom floor −0.47..−0.51 ms at 290-400, Big clock +0.18 ms
/// at ~2,550 (the compare ~0.18 ms and the marking ~0.1, against ~0.23 µs
/// of blit a pixel not pushed). After [`FULL_RUN`] such frames in a row a
/// Formula's frames are not compared (all marked), but one in [`RECHECK`]
/// is (then compared again as soon as one marks less).
const FULL_PX: u32 = 2048;
const FULL_RUN: u8 = 4;
const RECHECK: u8 = 32;

/// What pushing the panel costs, in tenths of a µs (the firmware's blit:
/// `hub75_draw_span` ~0.45 µs a pixel and ~1 µs a call, rows y and y + 16
/// whole through `hub75_draw_row_pair` 74 µs: CLAUDE.md "Frame time: the
/// blit"): how [`mark_changed`] chooses between a row's spans, the whole
/// row and the whole pair. Only the cost moves with these; any choice
/// marks every pixel that changed.
const SPAN_PX: u32 = 5;
const SPAN_CALL: u32 = 10;
const PAIR: u32 = 740;

/// A row's push as spans of its changed groups (bit g: pixels 4g..4g + 4).
fn spans_cost(m: u32) -> u32 {
    let runs = (m & !(m << 1)).count_ones();
    SPAN_PX * 4 * m.count_ones() + SPAN_CALL * runs
}

/// Mark in `dirty` what `changed` says changed (`psi::render_rows_changed`:
/// a bit for each 4-pixel group of a row), as the blit pushes it cheapest:
/// a row's runs as spans, or the whole row when its spans would cost more,
/// or both rows of a pair whole when one pair write costs less than their
/// spans. Never less than what changed (a few pixels more, by the groups).
/// Returns the pixels it marked.
pub fn mark_changed(dirty: &mut crate::canvas::DirtyMap, changed: &[u32; psi::H]) -> u32 {
    const HALF: usize = psi::H / 2;
    let mut marked = 0;
    for p in 0..HALF {
        marked += mark_pair(dirty, p, changed[p], changed[p + HALF]);
    }
    marked
}

/// [`mark_changed`] for row pair `p` alone (rows `p` and `p + 16`, their
/// changed groups `a` and `b`): what racing the beam marks as each pair is
/// drawn. Returns the pixels it marked.
#[cfg_attr(all(target_os = "espidf", feature = "iram-lite"), link_section = ".iram1.lite")]
pub fn mark_pair(dirty: &mut crate::canvas::DirtyMap, p: usize, a: u32, b: u32) -> u32 {
    const HALF: usize = psi::H / 2;
    let whole = spans_cost(u32::MAX);
    let w = crate::canvas::WIDTH as u32;
    let row = |dirty: &mut crate::canvas::DirtyMap, y: usize, m: u32| -> u32 {
        if m == 0 {
            return 0;
        }
        if spans_cost(m) >= whole {
            dirty.mark_span(y, 0, crate::canvas::WIDTH);
            return w;
        }
        let px = 4 * m.count_ones();
        let mut m = m;
        while m != 0 {
            let g0 = m.trailing_zeros();
            let run = (!(m >> g0)).trailing_zeros();
            dirty.mark_span(y, 4 * g0 as usize, 4 * (g0 + run) as usize);
            m &= u32::MAX.checked_shl(g0 + run).unwrap_or(0);
        }
        px
    };
    if a != 0 && b != 0 && PAIR <= spans_cost(a).min(whole) + spans_cost(b).min(whole) {
        dirty.mark_span(p, 0, crate::canvas::WIDTH);
        dirty.mark_span(p + HALF, 0, crate::canvas::WIDTH);
        2 * w
    } else {
        row(dirty, p, a) + row(dirty, p + HALF, b)
    }
}

/// A formula estimated to take longer than this a frame (µs on the ESP32)
/// is not drawn over GIFs: it runs at the GIF's own frame rate whenever the
/// GIF changes (a governor can only slow its own animation), next to the
/// GIF's decoding (p90 ~4 ms) and the blit. 8 ms until any-look
/// (2026-10-26), on an estimate that read full-panel looks ~1.5× low; with
/// the estimate calibrated on the device, 12 ms: on a test board, looks of
/// 8.6 and 12.3 ms measured left the GIFs at 0 steady misses (the animated
/// one at 25 fps: over 8 ms its governor holds 40 ms frames).
pub const LOOK_MAX_EST_US: u32 = psi::LOOK_MAX_US;

/// Why a formula that never lets the picture under it show through (it
/// reads none of `ur ug ub ul`, and its bottom layer covers every pixel) is
/// not drawn over GIFs: the GIF would be hidden. Any Formula is a look once
/// the web app composes it with a blend or an amount under 100 %
/// (`psi::look`); this is the one choice left that hides the GIF.
pub const COVERS: &str =
    "this Formula covers the GIF entirely: choose a lower amount or another blend";

/// How soon a Formula look that would not build is tried again: a
/// moment later when it was only short of memory ([`psi::NO_MEMORY`]: the
/// heap comes back, as after a burst of uploads), never for a real error
/// (it doesn't compile, its file is missing or isn't a compiled Formula),
/// which stays until the look or its file changes.
pub fn look_retry(e: &psi::Error) -> Option<Duration> {
    (e.msg == psi::NO_MEMORY).then_some(LOOK_RETRY)
}

/// [`look_retry`]'s wait.
pub const LOOK_RETRY: Duration = Duration::from_secs(1);

/// A formula drawn over whatever the player shows — a GIF, a transition, a
/// live item: the Look setting's formula, or the editor's "over the GIF".
/// Its `ur ug ub ul` read the picture under it and its layers blend onto
/// it; the panel then shows [`FormulaLook::apply`]'s picture instead (the
/// tint and the glow still come after it, in `Panel::blit`).
///
/// **Memory.** The program (2.8 KB) is held from [`FormulaLook::from_path`];
/// the VM's working memory and the picture it makes (8 + 12 KB) only
/// between [`take`](FormulaLook::take) and [`release`](FormulaLook::release),
/// both fallible, so the firmware can hold them only while the heap has
/// room (as the glow's copy). Not held, [`apply`](FormulaLook::apply)
/// passes the picture through.
///
/// **Time.** A formula that reads `t` has frames of its own (on its grid,
/// `fps=`, held longer by its [`Governor`]); one that reads the clock but
/// not `t`, one a second; between them, only the rows the picture under it
/// changed are drawn again, with the same `t`. One that reads neither is
/// drawn only where the picture changes.
pub struct FormulaLook {
    prog: ProgBox,
    /// Boxed, so a `FormulaLook` (two of them in the firmware's main loop)
    /// is small on the main task's stack: the picture's dirty map alone is
    /// 516 B.
    held: Option<Box<LookBuffers>>,
    inputs: psi::Inputs,
    delay_ms: u8,
    gov: Governor,
    /// When its loop started (its first frame of its own).
    t0: Option<Duration>,
    /// When its next frame of its own is due (animated formulas).
    next: Option<Duration>,
    /// Draw every row at the next `apply` (just taken, or a new formula).
    fresh: bool,
    /// When the heap last refused the look's canvas (its `apply` time):
    /// asked again a second later, not every frame.
    ink_tried: Option<Duration>,
    /// Frames of its own still left out of the governor: the first after a
    /// take, a new formula or a new file (a cold flash cache, the file's
    /// open in the same tick).
    cold: u8,
    /// Never on the JIT (`vm` on its options), as [`PsiFx`]'s.
    vm_only: bool,
    /// Its compiled bytes' key ([`jit_key`]): the JIT's verdict for it is
    /// kept by this ([`look_verdict`]), so it is not tried again each time
    /// it comes on.
    key: u64,
    /// A GIF's own Formula ([`FormulaLook::for_gif`]): its clock is the
    /// GIF's, and the GIF's frame on screen (`None` until the first).
    gif: Option<Option<GifAt>>,
    /// A GIF's own Formula with cues (`cue strike = 4, 12`): when each
    /// last went up ([`psi::world::CueClock`], 36 B, only for one with
    /// cues).
    cue: Option<Box<psi::world::CueClock>>,
    /// Streamed ([`set_stream`](Self::set_stream)): no picture of its own;
    /// each pair of rows goes to the panel as it is drawn ([`PairOut`]).
    stream: bool,
    /// Streamed, its rows' mean time (µs) on a frame of every row, from
    /// the first pair's start (after its frame's steps and draw stage) to
    /// the last pair drawn, the panel's time left out: what
    /// [`PairOut::begin`] is told a pair takes. 0: not yet measured.
    rows_us: u32,
    /// The JIT's kernel for its pixel stage (the ESP32 with `psi-jit`).
    #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
    jit: jit::Jit,
}

/// The GIF under a GIF's own Formula as a frame of it goes up: where it is
/// in the file's own timeline and in its loop ([`crate::engine::NowPlaying`]).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct GifFrame {
    /// Where the frame starts in the file's timeline since the GIF came on
    /// (the sum of the delays before it, loops included).
    pub pos: Duration,
    /// Where its loop began (as `pos`).
    pub loop_at: Duration,
    /// The frame in its loop, from 0.
    pub frame: u32,
    /// The loops played since the GIF came on.
    pub laps: u32,
    /// The frame's delay.
    pub delay: Duration,
}

impl GifFrame {
    /// The frame a player's outcome says is on screen.
    pub fn of(p: &crate::engine::NowPlaying) -> GifFrame {
        GifFrame {
            pos: p.elapsed,
            loop_at: p.loop_at,
            frame: p.loop_frame,
            laps: p.laps,
            delay: p.delay,
        }
    }
}

/// A GIF's frame on screen under its Formula, and when it went up (the
/// look's clock).
#[derive(Clone, Copy, Debug)]
struct GifAt {
    f: GifFrame,
    at: Duration,
    /// The frame before it (`was(gif.frame)`).
    was: u32,
    /// It went up since the look's last frame of its own: the next is one.
    new: bool,
}

/// What a GIF's own Formula reads at `now` over the GIF frame `g` (which
/// went up at `at`): the time into the frame (held to its delay: a late
/// next frame does not run the Formula ahead of the GIF), the GIF's
/// position in its own timeline (`t`'s, ms), and the seconds into its loop
/// (`gif.t`, ms).
pub fn gif_clock(g: &GifFrame, at: Duration, now: Duration) -> (Duration, u64, u64) {
    let into = now.saturating_sub(at).min(g.delay);
    let pos = g.pos + into;
    (into, pos.as_millis() as u64, pos.saturating_sub(g.loop_at).as_millis() as u64)
}

struct LookBuffers {
    scratch: Box<psi::Scratch<LANES>>,
    /// Its picture; `None` streamed (the panel holds it).
    out: Option<Canvas>,
    /// Streamed: the pair of rows being drawn ([`psi::PAIR_BYTES`]).
    pair: [u8; psi::PAIR_BYTES],
    /// The draw stage's canvas, while the look draws.
    ink: Option<Box<psi::Ink>>,
}

/// Where a look streamed to the panel ([`FormulaLook::set_stream`]) sends
/// its rows: the panel's push, a pair at a time as they are drawn, paced
/// to the scan as a blit is. The firmware's panel; a test's picture.
pub trait PairOut {
    /// A frame's rows start: `pairs` (bit `p`: pair `p`, rows `p` and
    /// `p + 16`) will come, in order, each drawn in about `pair_us` (its
    /// rows' time only: the frame's steps and draw stage are done when a
    /// frame of every row begins). Once a frame, before its first pair;
    /// `whole`: a frame of every row (else the rows changed under it, a
    /// call a pair).
    fn begin(&mut self, pairs: u32, pair_us: u32, whole: bool);
    /// Pair `p` drawn: `bytes` ([`psi::PAIR_BYTES`]) its top row then its
    /// bottom row, each to be written if `top` / `bottom`. The µs it took
    /// (the wait for the scan and the write: the panel's time, not the
    /// look's, which its governor steers by).
    fn pair(&mut self, p: usize, bytes: &[u8], top: bool, bottom: bool) -> u32;
    /// The frame's last pair went.
    fn end(&mut self);
}

/// A streamed look's call a pair, beyond its rows' share of the frame
/// (µs, the pair's frame steps; [`PairOut::begin`]'s estimate).
const PAIR_CALL_US: u32 = 40;

/// The formula drawn over the GIFs: its mean render (µs), its frame time
/// (ms, 0: it has none of its own) and the heap it holds (B).
static LOOK_STATS: [AtomicU32; 3] = [AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0)];

/// [`FormulaLook`]'s numbers for `/api/status`: (mean render µs, its frame
/// time ms or 0, heap held B).
pub fn look_stats() -> (u32, u32, u32) {
    (
        LOOK_STATS[0].load(Ordering::Relaxed),
        LOOK_STATS[1].load(Ordering::Relaxed),
        LOOK_STATS[2].load(Ordering::Relaxed),
    )
}

impl FormulaLook {
    /// The heap [`take`](Self::take) asks for: the working memory and the
    /// picture.
    pub const BUFFER_BYTES: usize = std::mem::size_of::<psi::Scratch<LANES>>()
        + PIXELS * 3
        + std::mem::size_of::<LookBuffers>();

    /// [`BUFFER_BYTES`](Self::BUFFER_BYTES) streamed: no picture of its own.
    pub const STREAM_BYTES: usize = Self::BUFFER_BYTES - PIXELS * 3;

    /// What [`take`](Self::take) asks for this formula: [`BUFFER_BYTES`]
    /// and, when it draws, its canvas: the ink plane (4 KB), and the paint
    /// plane (4 KB more) when it paints too (one that only paints: one
    /// plane, `psi::Program::paint_only`).
    ///
    /// [`BUFFER_BYTES`]: Self::BUFFER_BYTES
    pub fn buffer_bytes(&self) -> usize {
        let base = if self.stream {
            Self::STREAM_BYTES
        } else {
            Self::BUFFER_BYTES
        };
        base + canvas_bytes(&self.prog)
    }

    /// Stream it to the panel (`on`), or draw into a picture of its own:
    /// streamed, it holds no picture (12 KB less: [`STREAM_BYTES`]) and
    /// [`apply_to`](Self::apply_to) writes each pair of rows to the panel
    /// as it is drawn ([`PairOut`]). The panel decides: not with the glow,
    /// which fades towards a whole picture, nor double-buffered. Never a
    /// `rate` formula (its slow layers' picture is a whole one). Held, it
    /// changes at once: the picture let go, or taken (if the heap has it;
    /// else the buffers go, `false`, `display` marked to be pushed again).
    ///
    /// [`STREAM_BYTES`]: Self::STREAM_BYTES
    pub fn set_stream(&mut self, on: bool, display: &mut Canvas) -> bool {
        let on = on && self.prog.rate().is_none();
        if on == self.stream {
            return true;
        }
        self.stream = on;
        let Some(b) = self.held.as_mut() else {
            return true;
        };
        if on {
            b.out = None;
        } else {
            let mut px: Vec<Rgb> = Vec::new();
            if px.try_reserve_exact(PIXELS).is_err() {
                self.release(display);
                return false;
            }
            px.resize(PIXELS, Rgb::BLACK);
            b.out = Some(Canvas::from_parts(px, crate::canvas::DirtyMap::default()));
        }
        // (Every row drawn again, into the picture or to the panel.)
        self.fresh = true;
        LOOK_STATS[2].store(self.buffer_bytes() as u32, Ordering::Relaxed);
        true
    }

    /// Whether it streams ([`set_stream`](Self::set_stream)).
    pub fn streams(&self) -> bool {
        self.stream
    }

    /// The look for a formula's `@formula?src=…` path (sliders and `fps=`
    /// as for the effect), or why not: it does not compile, or it is too
    /// heavy to draw over GIFs ([`LOOK_MAX_EST_US`]).
    pub fn from_path(path: &str) -> Result<FormulaLook, psi::Error> {
        Self::open(&resolve(Self::query_of(path))?)
    }

    /// The look for a compiled Formula (read from its `.psb` file) with
    /// `opts`.
    pub fn from_bytes(psb: &[u8], opts: &str) -> Result<FormulaLook, psi::Error> {
        Self::open(&with_bytes(psb, opts)?)
    }

    fn open(q: &Query) -> Result<FormulaLook, psi::Error> {
        let (prog, est) = Self::compile(q)?;
        let mut look = FormulaLook {
            prog,
            held: None,
            inputs: psi::Inputs::default(),
            delay_ms: Self::delay(q),
            gov: Governor::default(),
            t0: None,
            next: None,
            fresh: true,
            ink_tried: None,
            cold: Governor::SKIP,
            vm_only: q.vm_only,
            key: jit_key(q.bytes()),
            gif: None,
            cue: None,
            stream: false,
            rows_us: 0,
            #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
            jit: jit::Jit::default(),
        };
        look.inputs.seed = next_seed();
        look.set(q, est, Retune::Play);
        Ok(look)
    }

    fn query_of(path: &str) -> &str {
        path.strip_prefix(crate::synth::FORMULA).unwrap_or(path)
    }

    fn compile(q: &Query) -> Result<(ProgBox, u32), psi::Error> {
        // Its look program: its own `look screen 40` line composed in by
        // the compiler (else the program as it plays).
        let prog = load_boxed(q.bytes(), psi::psb::Which::Look)?;
        clock_check(&prog)?;
        if !prog.over() {
            return Err(psi::Error {
                start: 0,
                end: 0,
                msg: COVERS.to_string(),
            });
        }
        let est = prog.esp32_us();
        if est > LOOK_MAX_EST_US {
            return Err(psi::Error {
                start: 0,
                end: 0,
                msg: format!(
                    "this formula is too heavy to draw over GIFs (about {} ms a frame; the limit is {} ms) — simplify it",
                    est.div_ceil(1000),
                    LOOK_MAX_EST_US / 1000
                ),
            });
        }
        Ok((prog, est))
    }

    /// A look's frame time asked: its path's `fps=`, else 20 ms. A
    /// formula's own `fps N` is not followed over a GIF: the look is drawn
    /// at the GIF's frames, inside the GIF's budget ([`LOOK_MAX_EST_US`]).
    fn delay(q: &Query) -> u8 {
        q.delay_ms.unwrap_or(20)
    }

    fn set(&mut self, q: &Query, est: u32, how: Retune) {
        self.delay_ms = Self::delay(q);
        [self.inputs.a, self.inputs.b, self.inputs.c] = self.prog.meta().values(q.sliders);
        let est = if jit_built() { est.min(self.prog.esp32_us_jit()) } else { est };
        let g = Governor::new(est, self.ms());
        if g.level > self.gov.level || self.t0.is_none() || how == Retune::Play {
            self.gov = g;
        }
        self.gov.edited();
        self.cold = Governor::SKIP;
        self.fresh = true;
        self.next = None;
    }

    /// A new file is on screen: its first frames (its open in the same
    /// tick, a cold cache) do not steer the governor.
    pub fn new_file(&mut self) {
        self.cold = Governor::SKIP;
    }

    /// A GIF's own Formula (`layout::gif_formula`) for the GIF a compiled
    /// Formula file belongs to: as [`from_bytes`](Self::from_bytes), its
    /// clock the GIF's ([`gif_frame`](Self::gif_frame)): `t` is the GIF's
    /// position, 0 when frame 0 first goes up, counted in the GIF's own
    /// time (the frames shown, and the time into the one on screen),
    /// wrapped at the Formula's `loop`; `gif.frame`, `gif.t` and `gif.loop`
    /// read the GIF.
    pub fn for_gif(psb: &[u8]) -> Result<FormulaLook, psi::Error> {
        let mut l = Self::from_bytes(psb, "")?;
        l.gif = Some(None);
        if !l.prog.cues().is_empty() {
            // (Tried: short of 36 B, it waits for memory as any open does.)
            l.cue = Some(try_boxed(psi::world::CueClock::default()).ok_or_else(no_memory)?);
        }
        Ok(l)
    }

    /// It is a GIF's own Formula ([`for_gif`](Self::for_gif)).
    pub fn is_gifs(&self) -> bool {
        self.gif.is_some()
    }

    /// A frame of its GIF went up at `now` (a GIF's own Formula only): the
    /// next [`apply`](Self::apply) is a frame of its own at the GIF's
    /// position, and its own frames after it are timed from this one.
    pub fn gif_frame(&mut self, f: GifFrame, now: Duration) {
        let Some(g) = self.gif.as_mut() else { return };
        // (The same frame again, as a transition's steps report it: no new
        // frame, its time up kept.)
        if g.is_some_and(|a| a.f == f) {
            return;
        }
        let was = match g {
            Some(a) if a.f.frame != f.frame || a.f.laps != f.laps => a.f.frame,
            Some(a) => a.was,
            None => f.frame,
        };
        *g = Some(GifAt { f, at: now, was, new: true });
        // Its cues: a compare per cue frame, the frame's start its time.
        if let Some(c) = self.cue.as_mut() {
            let pos = f.pos.as_millis().min(u128::from(u32::MAX)) as u32;
            c.frame(self.prog.cues(), f.laps, f.frame, pos);
        }
    }

    /// The JIT's key for it ([`jit_key`] of its compiled bytes).
    pub fn key(&self) -> u64 {
        self.key
    }

    /// The heap its program holds (B).
    pub fn program_bytes(&self) -> usize {
        self.prog.bytes()
    }

    /// Its mean render time, µs (the governor's).
    pub fn avg_us(&self) -> u32 {
        self.gov.avg_us()
    }

    /// The picture the panel shows while it is held and drawn: its own;
    /// `None` when the panel shows the picture under it as it is.
    pub fn shown(&self) -> Option<&Canvas> {
        match &self.held {
            Some(b) if !self.fresh => b.out.as_ref(),
            _ => None,
        }
    }

    /// Let the buffers go without asking for a repaint: the panel keeps
    /// showing the look's last picture (paused: nothing is pushed until
    /// it plays again, and the next take draws every row).
    pub fn let_go(&mut self) {
        self.held = None;
        LOOK_STATS[2].store(0, Ordering::Relaxed);
    }

    /// Another formula in place (a live edit from the editor,
    /// [`Retune::Edit`], or another Formula sent over the same GIF,
    /// [`Retune::Play`]): the clock and the buffers stay; the governor's
    /// level goes on for an edit (slower where the new estimate says) and
    /// starts from the new estimate for a play. On an error nothing changes.
    pub fn retune(&mut self, path: &str, how: Retune) -> Result<(), psi::Error> {
        let q = resolve(Self::query_of(path))?;
        let (prog, est) = Self::compile(&q)?;
        self.vm_only = q.vm_only;
        self.key = jit_key(q.bytes());
        self.prog = prog;
        // Another program: its kernel (if any) is made once the edits pause.
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        {
            self.jit = jit::Jit::settling(1);
        }
        // Held: a look that starts drawing takes its canvas now (if the heap
        // hasn't it, `apply` asks again a second later and `ink` reads 0
        // till then); one that stops gives it back.
        self.ink_tried = None;
        if let Some(b) = self.held.as_mut() {
            b.ink = canvas_for(&self.prog, &mut b.ink).unwrap_or(None);
            let ink = b.ink.as_ref().map_or(0, |_| canvas_bytes(&self.prog));
            let base = if b.out.is_some() { Self::BUFFER_BYTES } else { Self::STREAM_BYTES };
            LOOK_STATS[2].store((base + ink) as u32, Ordering::Relaxed);
        }
        self.set(&q, est, how);
        Ok(())
    }

    pub fn program(&self) -> &psi::Prog {
        &self.prog
    }

    /// Whether it has frames of its own (it reads `t` or the clock).
    pub fn is_animated(&self) -> bool {
        // (`t`, the clock, or a built-in input: those move a second at most.)
        self.prog.inputs() & (24 | 128) != 0
    }

    /// Its own frames' grid (ms): its frame time if it reads `t`, a second
    /// if only the clock.
    fn own_grid(&self) -> u32 {
        if self.prog.inputs() & 8 != 0 {
            self.ms()
        } else {
            1000
        }
    }

    fn ms(&self) -> u32 {
        u32::from(self.delay_ms.max(crate::fx::floor()))
    }

    /// Take the working memory and the picture (8 + 12 KB), if the heap
    /// has them; true if held. The next [`apply`](Self::apply) draws every
    /// row.
    pub fn take(&mut self) -> bool {
        if self.held.is_some() {
            return true;
        }
        // (Streamed: no picture of its own.)
        let out = if self.stream {
            None
        } else {
            let mut px: Vec<Rgb> = Vec::new();
            if px.try_reserve_exact(PIXELS).is_err() {
                return false;
            }
            px.resize(PIXELS, Rgb::BLACK);
            Some(Canvas::from_parts(px, crate::canvas::DirtyMap::default()))
        };
        let Ok(ink) = canvas_for(&self.prog, &mut None) else {
            return false;
        };
        let layout = std::alloc::Layout::new::<psi::Scratch<LANES>>();
        // SAFETY: a non-zero-sized layout; `Scratch` is integers all the way
        // down, so the zeroed memory is a valid value (and `reset` fills in
        // its columns); the box frees it with the same layout.
        let scratch = unsafe {
            let p = std::alloc::alloc_zeroed(layout).cast::<psi::Scratch<LANES>>();
            if p.is_null() {
                return false;
            }
            Box::from_raw(p)
        };
        // The box itself, fallibly too (a full heap must not abort).
        let layout = std::alloc::Layout::new::<LookBuffers>();
        // SAFETY: a non-zero-sized layout; written before the box is made,
        // and the box frees it with the same layout.
        let mut b = unsafe {
            let p = std::alloc::alloc(layout).cast::<LookBuffers>();
            if p.is_null() {
                return false;
            }
            p.write(LookBuffers {
                scratch,
                out,
                pair: [0; psi::PAIR_BYTES],
                ink,
            });
            Box::from_raw(p)
        };
        b.scratch.reset();
        self.held = Some(b);
        self.fresh = true;
        self.cold = Governor::SKIP;
        LOOK_STATS[2].store(self.buffer_bytes() as u32, Ordering::Relaxed);
        true
    }

    /// Let the buffers go. `display` (the picture under the look, what the
    /// panel shows from now on) is marked to be pushed in full, since the
    /// panel still shows the look's picture.
    pub fn release(&mut self, display: &mut Canvas) {
        if self.held.take().is_some() {
            display.dirty_mut().mark_all();
        }
        LOOK_STATS[2].store(0, Ordering::Relaxed);
    }

    pub fn is_held(&self) -> bool {
        self.held.is_some()
    }

    /// The panel showed something else meanwhile (a status card, a test
    /// pattern): every row is drawn again at the next `apply`.
    pub fn redraw(&mut self) {
        self.fresh = true;
    }

    /// When it must be drawn again whatever the picture under it does: its
    /// next frame of its own, or at once after a take or a new formula;
    /// `None` while not held, or when it only follows the picture.
    pub fn due(&self) -> Option<Duration> {
        self.held.as_ref()?;
        if self.fresh {
            return Some(Duration::ZERO);
        }
        if self.is_animated() {
            self.next.or(Some(Duration::ZERO))
        } else {
            None
        }
    }

    /// When it must be drawn *between* the player's frames: [`due`](Self::due),
    /// unless a transition runs, and then never. A transition's steps come
    /// at least every [`STEP`](crate::compositor::STEP) and each goes
    /// through [`apply`](Self::apply), which draws the look's own frame
    /// when it is due (every row, its `t` on its grid): the look keeps
    /// moving over the transition at the steps' rate. Drawn between the
    /// steps as well, a dissolve (it changes pixels on every row) had the
    /// look draw all 32 rows twice within a few ms — its own frame, then
    /// the step's — and the second ran past the file's frame.
    pub fn due_between(&self, transitioning: bool) -> Option<Duration> {
        if transitioning {
            return None;
        }
        self.due()
    }

    /// The picture to show at `now` over `under` (what the player shows;
    /// its dirty map says what changed since the last call, and is cleared
    /// here): the rows `under` changed drawn again — every row on a frame of
    /// the look's own — into the look's picture, those rows marked in its
    /// dirty map. Not held: `under` itself. `extra_us`: what the frame's
    /// decoding took (µs), which the governor counts with the look's own
    /// time.
    pub fn apply<'a>(
        &'a mut self,
        now: Duration,
        under: &'a mut Canvas,
        extra_us: u32,
    ) -> &'a mut Canvas {
        self.apply_to(now, under, extra_us, None)
    }

    /// [`apply`](Self::apply), and streamed ([`set_stream`](Self::set_stream))
    /// the rows drawn written to `panel` a pair at a time as they are
    /// drawn: then `under` comes back, clean (the panel has what it needs).
    /// Streamed without a `panel` it draws nothing.
    pub fn apply_to<'a>(
        &'a mut self,
        now: Duration,
        under: &'a mut Canvas,
        extra_us: u32,
        panel: Option<&mut dyn PairOut>,
    ) -> &'a mut Canvas {
        let animated = self.is_animated();
        let grid = self.own_grid();
        // Only a formula that moves with `t` is governed.
        let governed = self.prog.inputs() & 8 != 0;
        let Some(b) = self.held.as_mut() else {
            return under;
        };
        let streamed = b.out.is_none();
        // No canvas yet (refused at a retune or a moment ago): asked again
        // once a second; when it comes, every row is drawn (the draw stage
        // runs only on a full render).
        if self.prog.draws()
            && b.ink.is_none()
            && self
                .ink_tried
                .is_none_or(|t| now >= t + Duration::from_micros(u64::from(CANVAS_RETRY_US)))
        {
            b.ink = psi::Ink::try_boxed_for(&self.prog);
            if b.ink.is_some() {
                self.ink_tried = None;
                self.fresh = true;
            } else {
                self.ink_tried = Some(now);
            }
        }
        // (A GIF's own Formula: a frame of its own at each of its GIF's.)
        let gif_new = matches!(self.gif, Some(Some(GifAt { new: true, .. })));
        let own = self.fresh || (animated && (gif_new || self.next.is_none_or(|n| now >= n)));
        let rows = if own {
            u32::MAX
        } else {
            under.dirty().row_mask()
        };
        if streamed && (rows == 0 || panel.is_none()) {
            return under;
        }
        if rows == 0 {
            return self.held.as_mut().and_then(|b| b.out.as_mut()).unwrap_or(under);
        }
        if own {
            let t0 = *self.t0.get_or_insert(now);
            let el = now.saturating_sub(t0);
            let el_ms = (el.as_secs() as u32)
                .wrapping_mul(1000)
                .wrapping_add(el.subsec_millis());
            // Over its GIF: the GIF's position, not the look's own clock.
            let gif = match &mut self.gif {
                Some(Some(g)) => {
                    g.new = false;
                    let (into, pos_ms, in_loop_ms) = gif_clock(&g.f, g.at, now);
                    Some((*g, into, pos_ms, in_loop_ms))
                }
                _ => None,
            };
            if let Some((_, _, pos_ms, _)) = gif {
                self.inputs.set_ms(&self.prog, pos_ms);
            } else {
                let n = (self.prog.loop_ms() / grid).max(1);
                self.inputs.t = psi::Inputs::at_ms(el_ms / grid % n * grid);
                // (One that never repeats: the time since it was taken on.)
                self.inputs.tw =
                    psi::Inputs::wide_ms(el.as_millis() as u64 / u64::from(grid) * u64::from(grid));
            }
            if let Some(w) = reads_clock(&self.prog)
                .then(crate::synth::wall_now)
                .flatten()
            {
                self.inputs.hour = w.hour;
                self.inputs.minute = w.minute;
                self.inputs.second = w.second;
            }
            if reads_world(&self.prog) {
                fill_world(&mut self.inputs.world);
                if let Some((g, into, _, in_loop_ms)) = gif {
                    let into_ms = into.as_millis().min(u128::from(u32::MAX)) as u32;
                    self.inputs.world.set_gif(
                        g.f.frame,
                        psi::Inputs::at_ms(in_loop_ms.min(u64::from(u32::MAX)) as u32),
                        g.f.laps,
                        psi::Inputs::at_ms(into_ms),
                        g.was,
                    );
                }
                if let (Some(c), Some((_, _, pos_ms, _))) = (self.cue.as_deref(), gif) {
                    c.write(self.prog.cues(), &mut self.inputs.world, pos_ms.min(u64::from(u32::MAX)) as u32);
                }
            }
            // The next frame of its own: on its grid, held as the governor
            // says, never in the past (over its GIF, the grid starts again
            // at each of the GIF's frames).
            let held = u64::from(if governed {
                self.gov.delay_ms(grid)
            } else {
                grid
            });
            let (base, since) = match gif {
                Some((g, ..)) => (g.at, now.saturating_sub(g.at)),
                None => (t0, el),
            };
            let k = since.as_millis() as u64 / held + 1;
            self.next = Some(base + Duration::from_millis(k * held));
        }
        let clock = clock();
        let t_start = clock.map_or(0, |c| c());
        // The µs the panel took while streamed (not its own).
        let mut waited = 0u32;
        if let (true, Some(o)) = (streamed, panel) {
            waited = self.stream_rows(rows, under.as_bytes(), o, clock, t_start);
        } else if let Some(b) = self.held.as_mut() {
        let Some(out) = b.out.as_mut() else { unreachable!() };
        let (bytes, dirty) = out.bytes_and_dirty_mut();
        let mut changed = [0u32; psi::H];
        // The kernel draws it when it is made, checked and (after the
        // trial, kernel and VM in turn, timed a row) the faster.
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        let trial = self.jit.trialing();
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        let drawn = match self.jit.kernel_for(1, &self.prog, self.vm_only, self.key, false) {
            // (False when the VM drew it: the inputs out of range.)
            Some(k) => k.render(
                &self.prog,
                &mut b.scratch,
                b.ink.as_deref_mut(),
                None,
                &self.inputs,
                &tables(),
                Some(under.as_bytes()),
                rows,
                bytes,
                Some(&mut changed),
            ),
            None => false,
        };
        #[cfg(not(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf")))]
        let drawn = false;
        if !drawn {
            psi::render_rows_changed::<LANES>(
                &self.prog,
                &mut b.scratch,
                b.ink.as_deref_mut(),
                None,
                &self.inputs,
                &tables(),
                Some(under.as_bytes()),
                rows,
                bytes,
                &mut changed,
            );
        }
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        {
            if trial {
                if let Some(c) = clock {
                    let us = c().wrapping_sub(t_start);
                    self.jit.timed(1, drawn, us / rows.count_ones().max(1), false, false);
                }
            } else if !drawn {
                self.jit.check(
                    1,
                    &self.prog,
                    &mut b.scratch,
                    b.ink.as_deref_mut(),
                    &self.inputs,
                    Some(under.as_bytes()),
                    bytes,
                );
            }
        }
        if old() {
            let mut r = rows;
            while r != 0 {
                let y = r.trailing_zeros() as usize;
                r &= r - 1;
                dirty.mark_span(y, 0, crate::canvas::WIDTH);
            }
        } else if self.fresh {
            // (Its picture is not what the panel shows: all of it.)
            dirty.mark_all();
        } else {
            // Its picture is what the panel shows but for its map: what the
            // rows drawn changed (a still look over a GIF: the GIF's
            // changed pixels, not their whole rows).
            mark_changed(dirty, &changed);
        }
        }
        under.dirty_mut().clear();
        self.fresh = false;
        // Timed when it drew every row: a frame of its own steers the
        // governor (with the decoding next to it); any other only the mean.
        if let (Some(c), true) = (clock, rows == u32::MAX) {
            let us = c().wrapping_sub(t_start).saturating_sub(waited).saturating_add(extra_us);
            if governed && own && self.cold > 0 {
                self.cold -= 1;
            } else if governed && own {
                if self.gov.observe(us, grid) {
                    log::info!(
                        "formula look: {} us a frame -> {} ms frames (asked {grid})",
                        self.gov.avg_us(),
                        self.gov.delay_ms(grid)
                    );
                }
            } else {
                self.gov.note(us);
            }
            LOOK_STATS[0].store(self.gov.avg_us(), Ordering::Relaxed);
            let ms = match (animated, governed) {
                (true, true) => self.gov.delay_ms(grid),
                (true, false) => grid,
                _ => 0,
            };
            LOOK_STATS[1].store(ms, Ordering::Relaxed);
        }
        if streamed {
            return under;
        }
        self.held.as_mut().and_then(|b| b.out.as_mut()).unwrap_or(under)
    }

    /// Streamed: the rows `rows` asks drawn into the pair's picture and
    /// written to `panel` a pair at a time (every row, racing the pairs in
    /// order: one call; some rows, a call a pair). The kernel draws when
    /// it may, the VM otherwise, as [`apply`](Self::apply); a kernel not
    /// yet checked is checked against the VM's [`psi::jit::CHECK_ROWS`],
    /// kept as they go by. The µs the panel took ([`PairOut::pair`]).
    #[allow(unused_variables)]
    fn stream_rows(
        &mut self,
        rows: u32,
        under: &[u8],
        panel: &mut dyn PairOut,
        clock: Option<fn() -> u32>,
        t_start: u32,
    ) -> u32 {
        const HALF: usize = psi::H / 2;
        let Some(b) = self.held.as_mut() else {
            return 0;
        };
        let LookBuffers { scratch, pair, ink, .. } = &mut **b;
        // (The rows changed under it between its frames: a call a pair,
        // never every row, which would run its draw stage again unseen by
        // its governor.)
        let pairs = (rows & 0xFFFF) | (rows >> HALF);
        // A pair's rows (the decoding and the panel's time left out).
        let rows_pair = match self.rows_us {
            0 => self.gov.avg_us(),
            r => r,
        } / HALF as u32;
        let mut waited = 0u32;
        let t = tables();
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        let trial = self.jit.trialing();
        // (A kernel made at this frame is checked at the next.)
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        let unchecked = self.jit.unchecked();
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        let mut kernel = self.jit.kernel_for(1, &self.prog, self.vm_only, self.key, false);
        #[cfg(not(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf")))]
        let kernel: Option<()> = None;
        let by_kernel = kernel.is_some();
        // (The VM's check rows, for a kernel not yet checked: a frame of
        // every row the VM drew.)
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        let mut kept: Vec<u8> = Vec::new();
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        let keep = !by_kernel
            && rows == u32::MAX
            && unchecked
            && kept.try_reserve_exact(psi::jit::CHECK_ROWS.len() * psi::W * 3).is_ok();
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        if keep {
            kept.resize(psi::jit::CHECK_ROWS.len() * psi::W * 3, 0);
        }
        #[allow(unused_mut)]
        let mut drawn = false;
        if rows == u32::MAX {
            // The panel plans its pacing as the rows start (`BEAM_START`:
            // the frame's steps and draw stage done), as the racer does.
            let mut started: Option<u32> = None;
            let mut tell = |q: usize, bytes: &[u8], _: u32, _: u32| {
                if started.is_none() {
                    started = Some(clock.map_or(0, |c| c()));
                    panel.begin(pairs, rows_pair, true);
                }
                if q == psi::BEAM_START || q & psi::BEAM_TOP != 0 {
                    return;
                }
                #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
                if keep {
                    let w = psi::W * 3;
                    for (j, &r) in psi::jit::CHECK_ROWS.iter().enumerate() {
                        if r % HALF == q {
                            let at = (r / HALF) * w;
                            kept[j * w..(j + 1) * w].copy_from_slice(&bytes[at..at + w]);
                        }
                    }
                }
                waited += panel.pair(q, bytes, true, true);
            };
            #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
            if let Some(k) = kernel.as_deref_mut() {
                // (False: the inputs out of range, the VM drew it, told.)
                drawn = k.render_beam(&self.prog, scratch, ink.as_deref_mut(), None, &self.inputs, &t, Some(under), pair, None, &mut tell);
            }
            if !by_kernel {
                psi::render_rows_beam::<LANES>(&self.prog, scratch, ink.as_deref_mut(), None, &self.inputs, &t, Some(under), pair, None, &mut tell);
            }
            // Its rows' time, the panel's left out.
            if let (Some(c), Some(s)) = (clock, started) {
                let us = c().wrapping_sub(s).saturating_sub(waited);
                self.rows_us = match self.rows_us {
                    0 => us,
                    m => m - m / 8 + us / 8,
                };
            }
        } else {
            panel.begin(pairs, rows_pair + PAIR_CALL_US, false);
            let mut r = pairs;
            while r != 0 {
                let q = r.trailing_zeros() as usize;
                r &= r - 1;
                let m = rows & ((1 << q) | (1 << (q + HALF)));
                #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
                if let Some(k) = kernel.as_deref_mut() {
                    drawn |= k.render(&self.prog, scratch, ink.as_deref_mut(), None, &self.inputs, &t, Some(under), m, pair, None);
                }
                if !by_kernel {
                    psi::render_rows_ink::<LANES>(&self.prog, scratch, ink.as_deref_mut(), &self.inputs, &t, Some(under), m, pair);
                }
                waited += panel.pair(q, pair, m & (1 << q) != 0, m & (1 << (q + HALF)) != 0);
            }
        }
        panel.end();
        #[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
        {
            if trial {
                if let Some(c) = clock {
                    let us = c().wrapping_sub(t_start).saturating_sub(waited);
                    self.jit.timed(1, drawn, us / rows.count_ones().max(1), false, false);
                }
            } else if keep {
                self.jit.check(1, &self.prog, scratch, ink.as_deref_mut(), &self.inputs, Some(under), &kept);
            }
        }
        let _ = drawn;
        waited
    }
}

impl Drop for FormulaLook {
    fn drop(&mut self) {
        // (The look's JIT status is its own: none once it goes.)
        set_jit_status(1, false, "no look", 0);
    }
}

impl std::fmt::Debug for FormulaLook {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "FormulaLook({:?}, held {})",
            self.prog,
            self.held.is_some()
        )
    }
}

/// Why the VM draws a program, before anything else is asked: its path
/// asked for the VM (`vm`).
pub const VM_ASKED_WHY: &str = "asked for the VM";

/// The JIT's first gate (its only caller is the kernel's build path,
/// `jit::Jit::kernel_for`, which asks it before anything else).
pub fn jit_refusal(vm_only: bool) -> Option<&'static str> {
    vm_only.then_some(VM_ASKED_WHY)
}

/// Whether the program this Formula draws is held to the VM.
impl PsiFx {
    pub fn vm_only(&self) -> bool {
        self.vm_only
    }
}

impl FormulaLook {
    pub fn vm_only(&self) -> bool {
        self.vm_only
    }
}

/// The kill switch (`/api/config` `formula_jit`): off, every formula plays
/// on the VM (a kernel held is let go at its next frame).
static JIT_ON: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(true);

/// Turn the JIT on or off (the firmware, from its settings).
pub fn set_jit(on: bool) {
    JIT_ON.store(on, Ordering::Relaxed);
}

/// Whether the JIT is allowed (the setting).
pub fn jit_allowed() -> bool {
    JIT_ON.load(Ordering::Relaxed)
}

/// What `/api/status` says of the formula on screen and the JIT: (a kernel
/// draws it, why not if not, the kernel's code bytes); `[1]` the look's.
static JIT_STATUS: [std::sync::Mutex<(bool, &'static str, u32)>; 2] = [
    std::sync::Mutex::new((false, "not built in", 0)),
    std::sync::Mutex::new((false, "not built in", 0)),
];

/// The refreshes a raced frame of `us` needs: `frames` (the governor's
/// hold), doubled (its tiers) until the budget covers it, 64 at most.
pub fn hold_for(frames: u32, cycle_us: u32, us: u32) -> u32 {
    let mut f = frames.max(1);
    while f < 64 && beam_budget_us(f * cycle_us, cycle_us) < us {
        f *= 2;
    }
    f
}

/// A raced trial frame's time: its draw (`drawn_us`, from before its rows'
/// draw to after the last pair, the pair writes in it) less the µs it waited
/// for the scan (at its start and for pairs' windows: not the kernel's or
/// the VM's work).
pub fn raced_trial_us(drawn_us: u32, waited_us: u32) -> u32 {
    drawn_us.saturating_sub(waited_us).max(1)
}

/// The in-play check: once the trial gives a Formula that can race (an
/// effect's, not a `rate` one's) to its kernel, its raced frames decide
/// again, once, however the trial's frames were drawn (a play's first
/// frames are drawn whole: its transition in, its first frame). The
/// trial's few frames sample a raced frame poorly: its time depends on
/// where the code it runs from flash sits against the rest of the image's
/// in the flash cache, which moves with any change anywhere (2026-12-01:
/// f1.6 at 50 fps, its kernel 1,482 to 2,253 µs a frame from one build to
/// another, the VM's 1,408 to 1,462; a trial of 1,014 against 1,075 drawn
/// whole). So [`IN_PLAY_VM`] raced VM frames, then [`IN_PLAY_KERNEL`]
/// raced kernel frames, each engine's first [`IN_PLAY_SKIP`] not counted
/// (the cache filling), all timed as the trial's raced frames are
/// ([`raced_trial_us`]); the kernel stays only if its median is at least
/// 5 % under the VM's ([`kernel_holds`]). Medians: one stalled frame (a
/// 30 ms flash write) must not decide. The VM's figure is timed again
/// here, not taken from the trial: the trial keeps each engine's best
/// frame of four, and the one pair of figures there is (the spare's f1.6:
/// the VM 1,075 µs in its trial, 1,612 a frame in play) says a trial's
/// figure is not a played frame's. Frames drawn whole meanwhile are the
/// kernel's and not counted (a Formula that never races keeps its trial's
/// verdict), and the governor learns nothing from the VM's frames
/// ([`Choice::governs`]).
pub const IN_PLAY_SKIP: u8 = 4;
/// The in-play check's VM frames timed (after its skipped ones).
pub const IN_PLAY_VM: u8 = 16;
/// The in-play check's kernel frames timed (after its skipped ones).
pub const IN_PLAY_KERNEL: u8 = 64;
/// The trial's frames, kernel and VM in turn.
pub const TRIAL_FRAMES: u8 = 8;

/// The in-play check's verdict: the kernel keeps drawing when its median
/// raced frame is at least 5 % under the VM's.
pub fn kernel_holds(kernel_us: u32, vm_us: u32) -> bool {
    u64::from(kernel_us) * 100 <= u64::from(vm_us) * 95
}

fn median(v: &mut [u32]) -> u32 {
    v.sort_unstable();
    let n = v.len();
    match n {
        0 => 0,
        _ if !n.is_multiple_of(2) => v[n / 2],
        _ => ((u64::from(v[n / 2 - 1]) + u64::from(v[n / 2])) / 2) as u32,
    }
}

/// The in-play check's frames ([`IN_PLAY_SKIP`]): seen, `[0]` the kernel's
/// and `[1]` the VM's, and the µs of those counted.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct InPlay {
    n: [u8; 2],
    /// Raced frames seen, counted or not ([`IN_PLAY_GIVE_UP`]).
    seen: u16,
    /// The last VM frame's µs, skipped ones too ([`Choice::vm_hint`]).
    vm_last: u32,
    kernel: [u32; IN_PLAY_KERNEL as usize],
    vm: [u32; IN_PLAY_VM as usize],
}

impl Default for InPlay {
    fn default() -> Self {
        InPlay { n: [0; 2], seen: 0, vm_last: 0, kernel: [0; IN_PLAY_KERNEL as usize], vm: [0; IN_PLAY_VM as usize] }
    }
}

/// What the in-play check decided: the kernel's and the VM's median µs.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum InPlayVerdict {
    Keep { kernel_us: u32, vm_us: u32 },
    Drop { kernel_us: u32, vm_us: u32 },
    /// [`IN_PLAY_GIVE_UP`] raced frames and no verdict: the kernel kept
    /// handing its frames to the VM (inputs out of its range). The VM.
    GaveUp,
}

/// The raced frames the in-play check waits for its verdict, at most (four
/// times the frames it counts): a kernel that hands every frame of its part
/// to the VM would hold the check, and the governor blind to the VM's
/// frames, for ever.
pub const IN_PLAY_GIVE_UP: u16 = 4 * (2 * IN_PLAY_SKIP as u16 + IN_PLAY_VM as u16 + IN_PLAY_KERNEL as u16);

impl InPlay {
    /// Whether the kernel draws the next raced frame (the VM's first).
    pub fn kernel_next(&self) -> bool {
        self.n[1] >= IN_PLAY_SKIP + IN_PLAY_VM
    }

    /// A raced frame drawn by the kernel (`kernel`) or the VM in `us`: the
    /// verdict after the last. A frame of the other engine than the one
    /// due (the kernel handing a frame to the VM: inputs out of its range)
    /// is not counted.
    pub fn timed(&mut self, kernel: bool, us: u32) -> Option<InPlayVerdict> {
        self.seen = self.seen.saturating_add(1);
        if self.seen > IN_PLAY_GIVE_UP {
            return Some(InPlayVerdict::GaveUp);
        }
        if kernel != self.kernel_next() {
            return None;
        }
        let i = usize::from(!kernel);
        self.n[i] = self.n[i].saturating_add(1);
        if !kernel {
            self.vm_last = us;
        }
        if self.n[i] <= IN_PLAY_SKIP {
            return None;
        }
        let k = usize::from(self.n[i] - IN_PLAY_SKIP - 1);
        if kernel {
            self.kernel[k] = us;
        } else {
            self.vm[k] = us;
            return None;
        }
        if self.n[0] < IN_PLAY_SKIP + IN_PLAY_KERNEL {
            return None;
        }
        let kernel_us = median(&mut self.kernel.clone());
        let vm_us = median(&mut self.vm.clone());
        Some(if kernel_holds(kernel_us, vm_us) {
            InPlayVerdict::Keep { kernel_us, vm_us }
        } else {
            InPlayVerdict::Drop { kernel_us, vm_us }
        })
    }
}

/// After the in-play check kept a kernel: its raced frames watched for
/// starts late for a window the VM's would have had (rows faster than the
/// scan start in a window from the last pair's lead to the first's: the
/// kernel's rows are faster and its first pair later, so its window is
/// narrower; f1.6 on the rig at 125 Hz: the VM's first and last pair ~100
/// and ~1,300 µs into its frame, the kernel's ~215 and ~1,175, a late side
/// of ~540 µs against ~725, and 25-60 late frames in 7,500 against 0-3).
/// For as long as the kernel draws, a frame late (a pair past its window)
/// or started late for its window (`Racer::end`'s `hitch`: the honest
/// signal, ~1.5 for each late frame on the spare, the VM's ~0) counts,
/// unless its start was after its aim by more than
/// [`crate::scan::BEAM_LATE_ROOM_US`] (`long`: a stall late on any
/// engine, a flash write), or on time (`inside`: a stall inside the rows),
/// or the frame before was late too (`run`: one stall's catch-up). Judged
/// in stretches of [`LATE_WATCH_SPAN`] frames, afresh each: at the end of
/// each window of [`Governor::LATE_WINDOW`] in one, at least
/// [`LATE_WATCH_MIN`] counted and over 1 in 1,000 of the stretch's frames
/// so far drop the kernel, if the VM's frames held it to the same
/// refreshes (its median from the check, [`hold_for`]): never a lower
/// frame rate for it. Once: the kernel is gone for the boot.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct LateWatch {
    /// The counts ([`LateWatch::counts`]).
    n: WatchCounts,
    /// What is judged: the frames watched and the late ones counted in
    /// this stretch of [`LATE_WATCH_SPAN`] (afresh after each, so a clean
    /// first minute does not dilute a later one's late frames).
    span_seen: u16,
    span_late: u16,
    last_late: bool,
    /// The check's medians (0: not watching).
    kernel_us: u32,
    vm_us: u32,
}

/// What a [`LateWatch`] saw: frames watched, late ones counted, and late
/// ones not counted by why (`/api/status` `now_playing.formula.jit.watch`).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct WatchCounts {
    pub watched: u32,
    pub counted: u32,
    pub long: u32,
    pub inside: u32,
    pub run: u32,
}

/// The fewest late frames [`LateWatch`] drops a kernel for.
pub const LATE_WATCH_MIN: u16 = 5;
/// The frames [`LateWatch`] judges together (~65 s at 125 fps), afresh
/// after each stretch of them.
pub const LATE_WATCH_SPAN: u16 = 8 * Governor::LATE_WINDOW;

impl LateWatch {
    /// The in-play check kept the kernel at `kernel_us` against the VM's
    /// `vm_us` (medians).
    pub fn new(kernel_us: u32, vm_us: u32) -> Self {
        LateWatch { n: WatchCounts::default(), span_seen: 0, span_late: 0, last_late: false, kernel_us, vm_us }
    }

    /// Watching (a kernel kept and not dropped).
    pub fn on(&self) -> bool {
        self.kernel_us > 0
    }

    /// A raced frame the kernel drew (`kernel`; the VM's, a frame it
    /// handed over, not counted) ended: `late`, a pair past its window or
    /// its start late for it; `err` its start against its aim (µs, +
    /// late); `cycle` the refresh. True: drop the kernel.
    pub fn raced(&mut self, kernel: bool, late: bool, err: i32, cycle: u32) -> bool {
        if !self.on() || !kernel {
            return false;
        }
        let n = &mut self.n;
        n.watched = n.watched.saturating_add(1);
        if late {
            let why = if self.last_late {
                &mut n.run
            } else if err > crate::scan::BEAM_LATE_ROOM_US as i32 {
                &mut n.long
            } else if err <= 0 {
                &mut n.inside
            } else {
                self.span_late += 1;
                &mut n.counted
            };
            *why = why.saturating_add(1);
        }
        self.last_late = late;
        self.span_seen += 1;
        // (Judged at each window's end, [`Governor::LATE_WINDOW`]: not
        // after every frame, where a run of luck would decide.)
        let drop = self.span_seen.is_multiple_of(Governor::LATE_WINDOW)
            && self.span_late >= LATE_WATCH_MIN
            && u32::from(self.span_late) * 1000 > u32::from(self.span_seen)
            && hold_for(1, cycle, self.vm_us) == hold_for(1, cycle, self.kernel_us);
        if self.span_seen >= LATE_WATCH_SPAN {
            (self.span_seen, self.span_late) = (0, 0);
        }
        if drop {
            self.kernel_us = 0;
        }
        drop
    }

    /// What it saw so far.
    pub fn counts(&self) -> WatchCounts {
        self.n
    }
}

/// The effect's [`LateWatch`] counts for `/api/status` (watched, counted,
/// long, inside, run), kept by the device's JIT as it watches.
static JIT_WATCH: [AtomicU32; 5] = [const { AtomicU32::new(0) }; 5];

/// [`JIT_WATCH`] (all 0: no watch since the kernel was built).
pub fn jit_watch() -> WatchCounts {
    let l = |i: usize| JIT_WATCH[i].load(Ordering::Relaxed);
    WatchCounts { watched: l(0), counted: l(1), long: l(2), inside: l(3), run: l(4) }
}

#[allow(dead_code)]
fn set_jit_watch(c: WatchCounts) {
    for (a, v) in JIT_WATCH.iter().zip([c.watched, c.counted, c.long, c.inside, c.run]) {
        a.store(v, Ordering::Relaxed);
    }
}

/// What a timed frame changed in the engine's choice ([`Choice::timed`]).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ChoiceEvent {
    /// The trial gave the kernel the frames (`kernel_us`, `vm_us`: each
    /// one's best); `checking`: an in-play check follows.
    TrialKernel { kernel_us: u32, vm_us: u32, checking: bool },
    /// The trial gave the VM the frames.
    TrialVm { kernel_us: u32, vm_us: u32 },
    /// The in-play check's first raced frame: the VM's frames now.
    InPlayVm,
    /// The in-play check's VM frames done: the kernel's now.
    InPlayKernel,
    /// The in-play check's verdict ([`InPlay`]).
    InPlay(InPlayVerdict),
}

/// Which engine draws a checked kernel's Formula, frame by frame: the
/// trial ([`TRIAL_FRAMES`]: kernel and VM in turn, the frames of one kind,
/// raced or whole: a change of kind starts it again, so a trial that
/// straddles a transition's end never mixes them), then for a Formula that
/// can race an in-play check ([`InPlay`]). The device's `jit::Jit` holds
/// the kernel and asks this; everything it decides is here, tested on
/// the host.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Choice {
    trial: u8,
    best: [u32; 2],
    /// The trial's frames so far raced (`Some(true)`) or drawn whole.
    raced: Option<bool>,
    decided: bool,
    /// (Boxed: its 80 frames' times stay out of the formula's own memory,
    /// `PsiFx`, the size it was before the check.)
    in_play: Option<Box<InPlay>>,
}

impl Default for Choice {
    fn default() -> Self {
        Choice { trial: 0, best: [u32::MAX; 2], raced: None, decided: false, in_play: None }
    }
}

impl Choice {
    /// Decided for the kernel with no trial (a look's kept verdict,
    /// [`Verdicts`]): it draws every frame.
    pub fn kernel_won() -> Self {
        Choice { decided: true, ..Choice::default() }
    }

    /// The trial is running.
    pub fn trialing(&self) -> bool {
        !self.decided
    }

    /// A frame now is timed (the trial's, or the in-play check's).
    pub fn timing(&self) -> bool {
        !self.decided || self.in_play.is_some()
    }

    /// The in-play check is running.
    pub fn checking(&self) -> bool {
        self.in_play.is_some()
    }

    /// The kernel draws the next frame (`raced`, or drawn whole): the
    /// trial's even frames; the in-play check's raced frames once its VM's
    /// are done; every frame after (or drawn whole during the check).
    pub fn kernel_draws(&self, raced: bool) -> bool {
        if !self.decided {
            return self.trial.is_multiple_of(2);
        }
        match &self.in_play {
            Some(p) if raced => p.kernel_next(),
            _ => true,
        }
    }

    /// During the in-play check's VM frames: what a VM frame takes (µs;
    /// the larger of the trial's best VM frame and the check's last), so
    /// such a frame is held for the refreshes the VM needs, not the
    /// kernel's ([`hold_for`]); `None` otherwise.
    pub fn vm_hint(&self) -> Option<u32> {
        let p = self.in_play.as_ref().filter(|p| !p.kernel_next())?;
        let trial = if self.best[1] == u32::MAX { 0 } else { self.best[1] };
        Some(p.vm_last.max(trial))
    }

    /// The governor learns from a frame the kernel did not draw only when
    /// nothing is timed: the trial's and the check's VM frames are drawn
    /// to compare, not to steer (the VM can be much slower: f4.5's 7,124
    /// µs raced against a 6,500 µs budget would hold it at every 2nd
    /// refresh for 100 frames, or after two late ones for 4,096).
    pub fn governs(timing: bool, kernel_drew: bool) -> bool {
        kernel_drew || !timing
    }

    /// A frame drawn by the kernel (`kernel`) or the VM in `us`, raced or
    /// whole; `can_race`: the Formula's frames race when the beam is armed
    /// (an effect's, not a `rate` one's), so a kernel it wins gets an
    /// in-play check. What it changed, if anything.
    pub fn timed(&mut self, kernel: bool, us: u32, raced: bool, can_race: bool) -> Option<ChoiceEvent> {
        if !self.decided {
            if self.raced.is_some_and(|r| r != raced) {
                *self = Choice::default();
            }
            self.raced = Some(raced);
            let b = &mut self.best[usize::from(!kernel)];
            *b = (*b).min(us);
            self.trial += 1;
            if self.trial < TRIAL_FRAMES {
                return None;
            }
            self.decided = true;
            let [kernel_us, vm_us] = self.best;
            if kernel_us >= vm_us {
                return Some(ChoiceEvent::TrialVm { kernel_us, vm_us });
            }
            if can_race {
                self.in_play = Some(Box::default());
            }
            return Some(ChoiceEvent::TrialKernel { kernel_us, vm_us, checking: can_race });
        }
        let p = self.in_play.as_mut().filter(|_| raced)?;
        let first = p.n == [0; 2];
        let vm_phase = !p.kernel_next();
        match p.timed(kernel, us) {
            Some(v) => {
                self.in_play = None;
                Some(ChoiceEvent::InPlay(v))
            }
            None if vm_phase && p.kernel_next() => Some(ChoiceEvent::InPlayKernel),
            None if first && p.n != [0; 2] => Some(ChoiceEvent::InPlayVm),
            None => None,
        }
    }
}

/// The key a Formula's in-play verdict is remembered by: its compiled
/// bytes' hash (a changed file is another key), never 0 (0: not kept).
pub fn jit_key(bytes: &[u8]) -> u64 {
    crate::sidecar::fnv1a64(crate::sidecar::FNV64_OFFSET, bytes) | 1
}

/// The Formulas whose kernel the in-play check dropped since boot (by
/// [`jit_key`]): played again, they go straight to the VM. A few, the
/// oldest forgotten first.
#[derive(Clone, Copy, Debug, Default)]
pub struct Dropped {
    keys: [u64; 8],
    next: u8,
}

impl Dropped {
    pub const fn new() -> Self {
        Dropped { keys: [0; 8], next: 0 }
    }

    pub fn has(&self, key: u64) -> bool {
        key != 0 && self.keys.contains(&key)
    }

    pub fn add(&mut self, key: u64) {
        if key == 0 || self.has(key) {
            return;
        }
        self.keys[usize::from(self.next) % self.keys.len()] = key;
        self.next = self.next.wrapping_add(1) % self.keys.len() as u8;
    }
}

static DROPPED: std::sync::Mutex<Dropped> = std::sync::Mutex::new(Dropped::new());

/// The JIT's verdict on the looks drawn since boot (by [`jit_key`]: the
/// kernel won its trial, or the VM did), so a look that comes on again (a
/// GIF's own Formula each time its GIF plays) starts on the winner, with
/// no trial: the VM's with no kernel built, the kernel's once it is built
/// and checked. A few, the oldest forgotten first.
#[derive(Clone, Copy, Debug, Default)]
pub struct Verdicts {
    keys: [u64; 16],
    /// Bit k: `keys[k]`'s kernel won.
    kernel: u16,
    next: u8,
}

impl Verdicts {
    pub const fn new() -> Self {
        Verdicts { keys: [0; 16], kernel: 0, next: 0 }
    }

    /// The verdict for `key`: `Some(true)` the kernel, `Some(false)` the
    /// VM, `None` not known (never for key 0).
    pub fn get(&self, key: u64) -> Option<bool> {
        let k = self.keys.iter().position(|&k| k == key && key != 0)?;
        Some(self.kernel & (1 << k) != 0)
    }

    pub fn set(&mut self, key: u64, kernel: bool) {
        if key == 0 {
            return;
        }
        let k = match self.keys.iter().position(|&k| k == key) {
            Some(k) => k,
            None => {
                let k = usize::from(self.next) % self.keys.len();
                self.next = self.next.wrapping_add(1) % self.keys.len() as u8;
                self.keys[k] = key;
                k
            }
        };
        if kernel {
            self.kernel |= 1 << k;
        } else {
            self.kernel &= !(1 << k);
        }
    }
}

static VERDICTS: std::sync::Mutex<Verdicts> = std::sync::Mutex::new(Verdicts::new());

/// The kept verdict for the look whose key is `key` ([`Verdicts`]).
pub fn look_verdict(key: u64) -> Option<bool> {
    VERDICTS.lock().ok().and_then(|v| v.get(key))
}

#[allow(dead_code)]
fn keep_look_verdict(key: u64, kernel: bool) {
    if let Ok(mut v) = VERDICTS.lock() {
        v.set(key, kernel);
    }
}

#[allow(dead_code)]
fn dropped_has(key: u64) -> bool {
    DROPPED.lock().is_ok_and(|d| d.has(key))
}

#[allow(dead_code)]
fn dropped_add(key: u64) {
    if let Ok(mut d) = DROPPED.lock() {
        d.add(key);
    }
}

/// The JIT's figures for the formula on screen (`[1]` the look's): the
/// trial's best frames and the in-play check's means, `[kernel, VM]` µs
/// each (0: not timed).
static JIT_FIGURES: [std::sync::Mutex<[[u32; 2]; 2]>; 2] = [
    std::sync::Mutex::new([[0; 2]; 2]),
    std::sync::Mutex::new([[0; 2]; 2]),
];

/// The playing formula's JIT figures: (the trial's `[kernel, VM]` best
/// µs, the in-play check's means), zeros where not timed.
pub fn jit_figures(which: usize) -> ([u32; 2], [u32; 2]) {
    JIT_FIGURES[which & 1].lock().map_or(([0; 2], [0; 2]), |f| (f[0], f[1]))
}

#[allow(dead_code)]
fn set_jit_figures(which: usize, k: usize, figures: [u32; 2]) {
    if let Ok(mut f) = JIT_FIGURES[which & 1].lock() {
        if k == 0 {
            *f = [[0; 2]; 2];
        }
        f[k & 1] = figures;
    }
}

/// The playing formula's JIT status: (on, why not, code bytes).
pub fn jit_status() -> (bool, &'static str, u32) {
    JIT_STATUS[0].lock().map_or((false, "", 0), |s| *s)
}

/// The formula look's JIT status, as [`jit_status`].
pub fn look_jit_status() -> (bool, &'static str, u32) {
    JIT_STATUS[1].lock().map_or((false, "", 0), |s| *s)
}

#[allow(dead_code)]
fn set_jit_status(which: usize, on: bool, why: &'static str, bytes: u32) {
    if let Ok(mut s) = JIT_STATUS[which & 1].lock() {
        *s = (on, why, bytes);
    }
}

#[cfg(all(feature = "psi-jit", target_arch = "xtensa", target_os = "espidf"))]
mod jit {
    use super::{psi, set_jit_figures, set_jit_status, set_jit_watch, tables, Choice, ChoiceEvent, InPlayVerdict, LateWatch, PsiFx};

    /// A formula's kernel: made at its first frame (never at open: the
    /// HTTP server's open check must not take executable heap), checked
    /// against the VM's frame, timed against it, then drawing if faster.
    /// All-zero is "not made yet". `which`: whose status it reports (0 the
    /// effect, 1 the look).
    #[derive(Default)]
    pub struct Jit {
        kernel: Option<Box<psi::jit::Kernel>>,
        checked: bool,
        /// Which engine draws, frame by frame, once checked: the trial,
        /// then the in-play check ([`super::Choice`]; set at the check:
        /// all-zero is not a valid one).
        choice: Choice,
        /// This frame built or checked the kernel ([`Jit::take_worked`]).
        worked: bool,
        /// What the status says during the in-play check: the VM's frames
        /// (`Some(true)`) or the kernel's.
        shown_vm: Option<bool>,
        /// The Formula's key ([`super::jit_key`]; 0 the look's: never
        /// remembered).
        key: u64,
        /// Why the VM draws this formula (`None`: not decided yet).
        why: Option<&'static str>,
        /// When the heap last had no room for the kernel's build (the
        /// clock's µs | 1; 0: not refused).
        gate_tried: u32,
        /// After the in-play check kept the kernel: its late frames
        /// watched ([`LateWatch`]; all-zero: not watching).
        watch: LateWatch,
    }

    /// Why, with the switch off.
    const OFF: &str = "off (setting)";
    /// Why, when the VM drew the formula faster in the trial.
    const SLOWER: &str = "the VM is faster for this formula";
    /// Why, when the VM drew it faster in play ([`super::InPlay`]).
    const SLOWER_IN_PLAY: &str = "the VM is faster for this formula (in play)";
    /// Why, when the kernel handed its in-play frames to the VM.
    const GAVE_UP: &str = "the kernel did not draw its frames in play";
    /// Why, when the kernel's frames came late in play ([`LateWatch`]).
    const LATE_IN_PLAY: &str = "the kernel's frames came late in play; the VM keeps its frame rate";
    /// Why, played again after either since boot.
    const SLOWER_BEFORE: &str = "the kernel lost to the VM for this formula in play (since boot)";
    /// How the kernel came to draw (`now_playing.formula.jit.why` with
    /// `on`): its trial won (an in-play check to come when its frames
    /// race, for an effect); the in-play check's kernel frames; the check
    /// kept it.
    const BY_TRIAL: &str = "trial";
    const BY_IN_PLAY: &str = "in-play";
    const BY_WON: &str = "won";
    /// Why, with `on` false, during the in-play check's VM frames.
    pub(super) const CHECKING: &str = "being checked in play (the VM's frames)";
    /// Why, for a `rate` formula as a look.
    const LOOK_RATE: &str = "a formula with `rate` as a look draws on the VM";
    /// Why, after a self-check found a difference.
    const DIFFERS: &str = "the kernel's bytes differed from the VM's (self-check)";
    /// Why, for a look whose trial the VM won before (since boot).
    const SLOWER_KEPT: &str = "the VM is faster for this formula (its trial before)";
    /// How the kernel came to draw a look: its trial before won.
    const BY_KEPT: &str = "kept";

    impl Jit {
        /// After a live edit: no kernel until the edits have paused for
        /// half a second (the short-heap gate's 1 s wait, started 0.5 s
        /// early), so a burst of edits makes and checks one kernel, not
        /// one per edit; the VM draws meanwhile.
        pub(super) fn settling(which: usize) -> Self {
            set_jit_status(which, false, "being checked", 0);
            let now = super::clock().map_or(0, |c| c());
            Jit {
                gate_tried: now.wrapping_sub(500_000) | 1,
                ..Jit::default()
            }
        }

        /// The kernel's block address, 0 for none (`BUFFERS`).
        pub(super) fn kernel_addr(&self) -> usize {
            self.kernel.as_ref().map_or(0, |k| k.addr())
        }

        /// The kernel, if it draws this frame (a trial's frames kernel and
        /// VM in turn). Not made yet: made now, and the VM draws this frame
        /// (the check reads its bytes).
        pub(super) fn kernel_for(
            &mut self,
            which: usize,
            prog: &psi::Prog,
            vm_only: bool,
            key: u64,
            raced: bool,
        ) -> Option<&mut psi::jit::Kernel> {
            // First, before any build: a program held to the VM never
            // reaches the JIT (`super::jit_refusal`).
            if let Some(why) = super::jit_refusal(vm_only) {
                if self.why != Some(why) || self.kernel.is_some() {
                    log::info!("formula: on the VM ({why})");
                    *self = Jit { why: Some(why), ..Jit::default() };
                    set_jit_status(which, false, why, 0);
                }
                return None;
            }
            if !super::jit_allowed() {
                if self.why != Some(OFF) {
                    *self = Jit { why: Some(OFF), ..Jit::default() };
                    set_jit_status(which, false, OFF, 0);
                }
                return None;
            }
            if self.why == Some(OFF) {
                *self = Jit::default();
            }
            // (A `rate` formula as a look draws its slow layers every frame,
            // on the VM: no held picture to draw the fast part over.)
            if which == 1 && prog.rate().is_some() && self.why.is_none() {
                self.why = Some(LOOK_RATE);
                set_jit_status(which, false, LOOK_RATE, 0);
            }
            // (Its kernel dropped in play since boot: the VM, no build.)
            if self.kernel.is_none() && self.why.is_none() && super::dropped_has(key) {
                log::info!("formula: on the VM ({SLOWER_BEFORE})");
                self.why = Some(SLOWER_BEFORE);
                set_jit_status(which, false, SLOWER_BEFORE, 0);
                return None;
            }
            self.key = key;
            // (A look whose trial the VM won before: the VM, no build.)
            if which == 1 && self.kernel.is_none() && self.why.is_none() && super::look_verdict(key) == Some(false) {
                log::info!("formula look: on the VM ({SLOWER_KEPT})");
                self.why = Some(SLOWER_KEPT);
                set_jit_status(which, false, SLOWER_KEPT, 0);
                return None;
            }
            if self.kernel.is_none() && self.why.is_none() {
                // (A short heap: on the VM for now, asked again a second
                // later.)
                let now = super::clock().map_or(0, |c| c());
                if self.gate_tried != 0 && now.wrapping_sub(self.gate_tried) < 1_000_000 {
                    return None;
                }
                if !super::jit_build_allowed(super::jit_build_bytes(prog)) {
                    self.gate_tried = now | 1;
                    return None;
                }
                self.gate_tried = 0;
                self.worked = true;
                match psi::jit::emit(prog) {
                    Ok(k) => {
                        log::info!("formula: kernel of {} B at {:#x}, to be checked", k.code_bytes(), k.addr());
                        set_jit_status(which, false, "being checked", k.code_bytes() as u32);
                        set_jit_figures(which, 0, [0; 2]);
                        if which == 0 {
                            set_jit_watch(super::WatchCounts::default());
                        }
                        self.kernel = Some(Box::new(k));
                        self.checked = false;
                    }
                    // A short or fragmented heap mid-build (the lowering
                    // takes its tables fallibly): on the VM for now, asked
                    // again a second later, as when the gate refuses.
                    Err(psi::jit::NO_MEMORY) => {
                        log::info!("formula: on the VM for now ({})", psi::jit::NO_MEMORY);
                        set_jit_status(which, false, psi::jit::NO_MEMORY, 0);
                        self.gate_tried = now | 1;
                    }
                    Err(why) => {
                        log::info!("formula: on the VM ({why})");
                        self.why = Some(why);
                        set_jit_status(which, false, why, 0);
                    }
                }
                return None;
            }
            // (The trial's odd frames are the VM's; so are the in-play
            // check's first raced ones.)
            let draws = self.checked && self.choice.kernel_draws(raced);
            // During the check the status says which draws, frame by frame
            // (its VM's frames only when raced: drawn whole meanwhile, or
            // blitted at a fast refresh, the kernel's).
            if self.kernel.is_some() && self.checked && self.choice.checking() && self.shown_vm != Some(!draws) {
                self.shown_vm = Some(!draws);
                let bytes = self.kernel.as_ref().map_or(0, |k| k.code_bytes() as u32);
                match draws {
                    false => set_jit_status(which, false, CHECKING, bytes),
                    true if self.choice.kernel_draws(true) => set_jit_status(which, true, BY_IN_PLAY, bytes),
                    true => set_jit_status(which, true, BY_TRIAL, bytes),
                }
            }
            match &mut self.kernel {
                Some(k) if draws => Some(&mut **k),
                _ => None,
            }
        }

        /// A kernel made and not yet checked against the VM's frame.
        pub(super) fn unchecked(&self) -> bool {
            self.kernel.is_some() && !self.checked
        }

        /// Whether a frame now is one of the trial's (kernel against VM).
        pub(super) fn trialing(&self) -> bool {
            super::jit_allowed() && self.kernel.is_some() && self.checked && self.choice.trialing()
        }

        /// Whether a frame now is timed: the trial's, or the in-play
        /// check's (raced frames only: [`Self::timed`]).
        pub(super) fn timing(&self) -> bool {
            super::jit_allowed() && self.kernel.is_some() && self.checked && self.choice.timing()
        }

        /// During the in-play check's VM frames: what one takes (µs,
        /// [`Choice::vm_hint`]).
        pub(super) fn vm_hint(&self) -> Option<u32> {
            self.choice.vm_hint().filter(|_| super::jit_allowed() && self.kernel.is_some() && self.checked)
        }

        /// This frame built or checked the kernel (then cleared).
        pub(super) fn take_worked(&mut self) -> bool {
            std::mem::take(&mut self.worked)
        }

        /// A trial frame took `us` (the kernel's or the VM's; a look's for
        /// a row, its frames drawing the rows its picture changed), `raced`
        /// or drawn whole: after [`TRIAL`] of them the kernel draws from
        /// then on if it is the faster ([`super::Choice`]), else the VM (a
        /// formula never gets slower with the JIT on). A raced Formula's
        /// win is checked again in play ([`super::InPlay`]): its frames
        /// come here too, the kernel dropped (and freed) if it loses.
        pub(super) fn timed(&mut self, which: usize, kernel: bool, us: u32, raced: bool, can_race: bool) {
            let Some(bytes) = self.kernel.as_ref().map(|k| k.code_bytes() as u32) else { return };
            let Some(event) = self.choice.timed(kernel, us, raced, can_race) else { return };
            match event {
                ChoiceEvent::TrialKernel { kernel_us, vm_us, checking } => {
                    log::info!(
                        "formula: kernel {kernel_us} us a frame against the VM's {vm_us}: the kernel draws{}",
                        if checking { " (checked again in play)" } else { "" }
                    );
                    set_jit_figures(which, 0, [kernel_us, vm_us]);
                    set_jit_status(which, true, BY_TRIAL, bytes);
                    if which == 1 {
                        super::keep_look_verdict(self.key, true);
                    }
                }
                ChoiceEvent::TrialVm { kernel_us, vm_us } => {
                    log::info!("formula: kernel {kernel_us} us a frame against the VM's {vm_us}: the VM draws");
                    set_jit_figures(which, 0, [kernel_us, vm_us]);
                    self.kernel = None;
                    self.why = Some(SLOWER);
                    set_jit_status(which, false, SLOWER, 0);
                    if which == 1 {
                        super::keep_look_verdict(self.key, false);
                    }
                }
                // (The check's status frame by frame: `kernel_for`.)
                ChoiceEvent::InPlayVm | ChoiceEvent::InPlayKernel => {}
                ChoiceEvent::InPlay(InPlayVerdict::Keep { kernel_us, vm_us }) => {
                    log::info!("formula: in play, kernel {kernel_us} us a frame against the VM's {vm_us}: the kernel draws");
                    set_jit_figures(which, 1, [kernel_us, vm_us]);
                    set_jit_status(which, true, BY_WON, bytes);
                    self.watch = LateWatch::new(kernel_us, vm_us);
                }
                ChoiceEvent::InPlay(InPlayVerdict::GaveUp) => {
                    log::info!("formula: in play, the kernel handed its frames to the VM: the VM draws");
                    self.kernel = None;
                    self.why = Some(GAVE_UP);
                    super::dropped_add(self.key);
                    set_jit_status(which, false, GAVE_UP, 0);
                }
                ChoiceEvent::InPlay(InPlayVerdict::Drop { kernel_us, vm_us }) => {
                    log::info!("formula: in play, kernel {kernel_us} us a frame against the VM's {vm_us}: the VM draws");
                    // (The kernel's executable memory freed now.)
                    self.kernel = None;
                    self.why = Some(SLOWER_IN_PLAY);
                    super::dropped_add(self.key);
                    set_jit_figures(which, 1, [kernel_us, vm_us]);
                    set_jit_status(which, false, SLOWER_IN_PLAY, 0);
                }
            }
        }

        /// A raced frame ended after the in-play check kept the kernel
        /// (`kernel`: it drew the frame; `late`, `err` as the racer told
        /// them; `cycle` the refresh): its late frames watched, the kernel
        /// dropped for good this boot if they say so ([`LateWatch`]).
        #[inline]
        pub(super) fn raced(&mut self, which: usize, kernel: bool, late: bool, err: i32, cycle: u32) {
            if !self.watch.on() {
                return;
            }
            let drop = self.watch.raced(kernel, late, err, cycle);
            // (The status's counts: the effect's, every 64 frames and at
            // each late one.)
            let c = self.watch.counts();
            if which == 0 && (late || c.watched.is_multiple_of(64) || drop) {
                set_jit_watch(c);
            }
            if drop {
                self.late_drop(which);
            }
        }

        #[cold]
        #[inline(never)]
        fn late_drop(&mut self, which: usize) {
            let c = self.watch.counts();
            log::info!(
                "formula: in play, the kernel's frames late {} times in {} (not counted: {} long, {} inside the rows, {} runs): the VM draws",
                c.counted,
                c.watched,
                c.long,
                c.inside,
                c.run
            );
            self.kernel = None;
            self.why = Some(LATE_IN_PLAY);
            super::dropped_add(self.key);
            set_jit_status(which, false, LATE_IN_PLAY, 0);
        }

        /// The program's listing (`Program::listing_line`) after a
        /// mismatch, for the bug report: a few lines to a log record (the
        /// firmware's log ring keeps a record whole up to 1,536 B, and
        /// holds 4 KB), with a pause after each for the console to drain
        /// it, so none is dropped. No listing of the whole on the heap: one
        /// record's lines at a time, taken fallibly (none: no listing).
        /// A mismatch is rare and the VM has the frames meanwhile.
        #[optimize(size)]
        #[inline(never)]
        fn log_listing(prog: &psi::Prog) {
            const RECORD: usize = 1024;
            let mut buf = String::new();
            if buf.try_reserve(RECORD + 128).is_err() {
                log::error!("formula: no memory for the listing");
                return;
            }
            let n = prog.len();
            for k in 0..n {
                let line = prog.listing_line(k);
                if buf.try_reserve(line.len()).is_err() {
                    log::error!("formula: no memory for the rest of the listing");
                    return;
                }
                buf.push_str(&line);
                if buf.len() >= RECORD || k + 1 == n {
                    log::error!("{}", buf.trim_end());
                    buf.clear();
                    std::thread::sleep(std::time::Duration::from_millis(20));
                }
            }
        }

        /// After a VM frame (`frame_bytes`, with `ink` and `under` as it had
        /// them; a look's rows not drawn are what it would draw now: the
        /// same inputs over the same rows of the picture): a kernel not yet
        /// checked is checked against it.
        #[allow(clippy::too_many_arguments)]
        pub(super) fn check(
            &mut self,
            which: usize,
            prog: &psi::Prog,
            scratch: &mut psi::Scratch<{ super::LANES }>,
            ink: Option<&mut psi::Ink>,
            inputs: &psi::Inputs,
            under: Option<&[u8]>,
            frame_bytes: &[u8],
        ) {
            let Some(k) = self.kernel.as_mut().filter(|_| !self.checked) else {
                return;
            };
            self.worked = true;
            match k.check(prog, scratch, ink, inputs, &tables(), under, frame_bytes) {
                Ok(true) if which == 1 && super::look_verdict(self.key) == Some(true) => {
                    // (Its trial before was the kernel's: no trial again.)
                    self.checked = true;
                    self.choice = Choice::kernel_won();
                    log::info!("formula look: kernel of {} B checked against the VM: the same bytes; it draws (its trial before)", k.code_bytes());
                    set_jit_status(which, true, BY_KEPT, k.code_bytes() as u32);
                }
                Ok(true) => {
                    self.checked = true;
                    self.choice = Choice::default();
                    log::info!("formula: kernel of {} B checked against the VM: the same bytes; timing it", k.code_bytes());
                    set_jit_status(which, false, "being timed against the VM", k.code_bytes() as u32);
                }
                Ok(false) => {} // a checked frame: next time
                Err((row, x)) => {
                    log::error!(
                        "formula: the kernel's row {row} differs from the VM's at x = {x}: playing on the VM; its {} steps:",
                        prog.steps()
                    );
                    Self::log_listing(prog);
                    self.kernel = None;
                    self.why = Some(DIFFERS);
                    set_jit_status(which, false, DIFFERS, 0);
                }
            }
        }
    }

    impl PsiFx {
        /// Draw the frame with the kernel if it draws this one (`true`),
        /// what changed into `changed` when given; else leave it to the VM.
        pub(super) fn jit_render(
            &mut self,
            bytes: &mut [u8],
            changed: Option<&mut [u32; psi::H]>,
            beam: Option<psi::PairSink<'_>>,
        ) -> bool {
            // (A `rate` formula's kernel draws its fast part over the held
            // slow layers: without them, the VM.)
            let rate = self.prog.rate().is_some();
            if rate && self.held.is_none() {
                return false;
            }
            let Some(k) = self.jit.kernel_for(0, &self.prog, self.vm_only, self.jit_key, beam.is_some()) else {
                return false;
            };
            // (Its slow rows are already brought up to date: `render`.)
            let under = self.held.as_deref().filter(|_| rate).map(|h| h.picture());
            // (False when the inputs were out of range and the VM drew it:
            // a trial frame counted as the VM's.)
            if let Some(sink) = beam {
                // (Racing the beam: never a `rate` formula's frame.)
                return k.render_beam(
                    &self.prog,
                    &mut self.scratch,
                    self.ink.as_deref_mut(),
                    Some(&mut self.still),
                    &self.inputs,
                    &tables(),
                    None,
                    bytes,
                    changed,
                    sink,
                );
            }
            k.render(
                &self.prog,
                &mut self.scratch,
                self.ink.as_deref_mut(),
                Some(&mut self.still),
                &self.inputs,
                &tables(),
                under,
                u32::MAX,
                bytes,
                changed,
            )
        }

        pub(super) fn jit_check(&mut self, bytes: &[u8]) {
            let rate = self.prog.rate().is_some();
            if rate && self.held.is_none() {
                return;
            }
            let under = self.held.as_deref().filter(|_| rate).map(|h| h.picture());
            self.jit.check(0, &self.prog, &mut self.scratch, self.ink.as_deref_mut(), &self.inputs, under, bytes);
        }
    }
}

mod alloc_box {
    use super::PsiFx;

    /// The one allocation: a `Box<PsiFx>` made zeroed (every field is
    /// integers, so zero is a valid value) and filled in place, so ~10
    /// KB never passes through the stack. `Clone` the same way.
    pub struct PsiBox(Box<PsiFx>);

    impl PsiBox {
        pub fn new() -> PsiBox {
            Self::try_new().unwrap_or_else(|| {
                std::alloc::handle_alloc_error(std::alloc::Layout::new::<PsiFx>())
            })
        }

        /// [`PsiBox::new`], or `None` when the heap has no block for it
        /// (an open refused, not the abort of an infallible `Box`).
        pub fn try_new() -> Option<PsiBox> {
            // SAFETY: `PsiFx` is integers and arrays of integers all the
            // way down (`Program`, `Scratch`, `Inputs`, `u8`) but for its
            // canvas, an `Option<Box<_>>`, whose all-zero value is `None`:
            // all-zero is a valid value of it.
            let mut b = PsiBox(super::hinted(super::ARENA_FX, || unsafe { super::try_zeroed::<PsiFx>() })?);
            b.0.scratch.reset();
            b.0.delay_ms = 20;
            b.0.gov = super::Governor::default();
            Some(b)
        }
    }

    impl Default for PsiBox {
        fn default() -> PsiBox {
            PsiBox::new()
        }
    }

    impl std::ops::Deref for PsiBox {
        type Target = PsiFx;
        fn deref(&self) -> &PsiFx {
            &self.0
        }
    }

    impl std::ops::DerefMut for PsiBox {
        fn deref_mut(&mut self) -> &mut PsiFx {
            &mut self.0
        }
    }

    impl Clone for PsiBox {
        fn clone(&self) -> PsiBox {
            let mut b = PsiBox::new();
            // (As `new`: the heap's refusal is an abort.)
            b.0.prog = self.0.prog.try_clone().unwrap_or_else(|| {
                std::alloc::handle_alloc_error(opendmd_psi::Prog::layout(self.0.prog.store_len()))
            });
            // (A clone that can't have its canvas draws nothing: `ink` 0.)
            b.0.ink = super::canvas_for(&b.0.prog, &mut None).unwrap_or(None);
            b.0.clock = self.0.clock;
            b.0.delay_ms = self.0.delay_ms;
            b.0.inputs = self.0.inputs;
            b.0.gov = self.0.gov;
            b.0.played_ms = self.0.played_ms;
            b.0.played_us = self.0.played_us;
            // (A clone of a program held to the VM is held too.)
            b.0.vm_only = self.0.vm_only;
            b
        }
    }

    impl PartialEq for PsiBox {
        fn eq(&self, o: &PsiBox) -> bool {
            self.0.prog == o.0.prog
                && self.0.delay_ms == o.0.delay_ms
                && self.0.inputs == o.0.inputs
        }
    }

    impl Eq for PsiBox {}

    impl std::fmt::Debug for PsiBox {
        fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            write!(f, "Psi({:?}, {} ms)", self.0.prog, self.0.delay_ms)
        }
    }
}

#[cfg(test)]
mod tests {

    /// Tripwire: the JIT is built in one place in the core,
    /// `jit::Jit::kernel_for`, after its first gate `jit_refusal(vm_only)`;
    /// both its callers pass their `vm_only`; and in the firmware only the
    /// measuring probes (never a release) call it.
    #[test]
    fn the_jit_is_built_in_one_place_behind_the_vm_gate() {
        fn code(path: &std::path::Path) -> String {
            std::fs::read_to_string(path).unwrap().lines().filter(|l| !l.trim_start().starts_with("//")).collect::<Vec<_>>().join("\n")
        }
        fn rs(dir: &std::path::Path, out: &mut Vec<std::path::PathBuf>) {
            for e in std::fs::read_dir(dir).unwrap().flatten() {
                let p = e.path();
                if p.is_dir() {
                    rs(&p, out);
                } else if p.extension().is_some_and(|x| x == "rs") {
                    out.push(p);
                }
            }
        }
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let emit = concat!("jit::", "emit(");
        let mut files = Vec::new();
        rs(&root.join("src"), &mut files);
        rs(&root.join("../firmware/src"), &mut files);
        let callers: Vec<String> = files
            .iter()
            .filter(|p| code(p).contains(emit))
            .map(|p| p.file_name().unwrap().to_string_lossy().into_owned())
            .collect();
        let mut callers = callers;
        callers.sort();
        assert_eq!(callers, ["fx_psi.rs", "paint_probe.rs", "psi_probe.rs"], "who builds a kernel");
        let fx = code(&root.join("src/fx_psi.rs"));
        assert_eq!(fx.matches(emit).count(), 1, "one build in the core");
        let k = fx.find(concat!("fn kernel_", "for(")).unwrap();
        let g = fx[k..].find(concat!("super::jit_refusal", "(vm_only)")).map(|x| x + k).expect("the gate in kernel_for");
        let e = fx.find(emit).unwrap();
        assert!(k < g && g < e, "the gate before the build");
        // (The effect, the look into its picture, the look streamed.)
        assert_eq!(fx.matches(concat!(".kernel_", "for(")).count(), 3, "three callers");
        assert_eq!(fx.matches(concat!(", self.vm_", "only, ")).count(), 3, "each passes vm_only");
        for p in ["psi_probe.rs", "paint_probe.rs"] {
            let main = code(&root.join("../firmware/src/main.rs"));
            let module = p.trim_end_matches(".rs");
            assert!(main.contains(&format!("#[cfg(feature = \"{}\")]\nmod {module};", module.replace('_', "-"))), "{p}: a probe feature's only");
        }
    }

    /// `vm` on a path holds a program to the VM (the JIT's first gate,
    /// `jit_refusal`, refuses it) as an effect, a look, a clone and after a
    /// retune that asks for it; the same bytes without it pass the gate.
    #[test]
    fn vm_on_a_path_holds_it_to_the_vm() {
        let prog = psi::build("name \"Held\"\ngray(x * 0.37 + t)").unwrap();
        let look = psi::build("name \"Held look\"\nlook screen 40\ngray(x * 0.37 + t)").unwrap();
        let fx = PsiFx::from_bytes(&prog, "a=0.5&vm=1").unwrap();
        assert!(fx.vm_only() && jit_refusal(fx.vm_only()) == Some(VM_ASKED_WHY), "an effect asked for the VM");
        let fx2 = fx.clone();
        assert!(fx2.vm_only() && jit_refusal(fx2.vm_only()).is_some(), "its clone");
        let free = PsiFx::from_bytes(&prog, "a=0.5").unwrap();
        assert!(!free.vm_only() && jit_refusal(free.vm_only()).is_none(), "the same bytes without vm");
        assert!(FormulaLook::from_bytes(&look, "vm=1").unwrap().vm_only(), "a look asked for the VM");
        let mut fx3 = PsiFx::from_bytes(&prog, "vm=1").unwrap();
        fx3.retune_from(&path_of(&prog, "")[crate::synth::FORMULA.len()..], Retune::Edit).unwrap();
        assert!(!fx3.vm_only(), "a retune decides by its own path");
        let mut fx4 = PsiFx::from_bytes(&prog, "").unwrap();
        fx4.retune_from(&format!("{}&vm=1", &path_of(&prog, "")[crate::synth::FORMULA.len()..]), Retune::Edit).unwrap();
        assert!(fx4.vm_only(), "vm on a retune's path holds it");
    }

    use super::*;
    use crate::fx::Fx;

    /// Where a formula path's query starts (after `@formula?`).
    const Q: usize = crate::synth::FORMULA.len() + 1;

    fn path(src: &str) -> String {
        super::path(src, "")
    }

    #[test]
    fn with_no_clock_a_formula_that_reads_the_time_does_not_open() {
        let clock = psi::build("gray(minute/60)").unwrap();
        let plain = psi::build("gray(x)").unwrap();
        // The clock known (or coming): both open.
        set_no_clock(false);
        assert!(PsiFx::from_bytes(&clock, "").is_ok());
        // No clock this boot: the one that reads the time is refused with
        // the sentence the playlist's skip logs; the other still opens.
        set_no_clock(true);
        let e = PsiFx::from_bytes(&clock, "").expect_err("refused");
        assert_eq!(e.msg, NEEDS_TIME);
        assert!(PsiFx::from_bytes(&plain, "").is_ok());
        // As a path too (what a playlist's `@formula…` line opens), and in
        // place (`retune_from`): the playing formula stays.
        let mut fx = PsiFx::from_bytes(&plain, "").unwrap();
        assert_eq!(fx.retune_from(&path("gray(second/60)")[Q..], Retune::Edit).err().map(|e| e.msg), Some(NEEDS_TIME.to_string()));
        assert!(fx.retune_from(&path("gray(y)")[Q..], Retune::Edit).is_ok());
        assert!(Fx::parse(&path("gray(hour/24)")).is_none());
        // A look of it likewise.
        let look = psi::build("look screen 40\ngray(minute/60)").unwrap();
        assert_eq!(FormulaLook::from_bytes(&look, "").err().map(|e| e.msg), Some(NEEDS_TIME.to_string()));
        set_no_clock(false);
        assert!(FormulaLook::from_bytes(&look, "").is_ok());
    }

    #[test]
    fn core_lends_the_same_tables_psi_has() {
        let t = tables();
        assert_eq!(t.sin, &psi::SIN);
        for (i, p) in t.palettes.iter().enumerate().take(5) {
            assert_eq!(*p, &psi::PALETTES[i], "palette {i}");
        }
        // The very tables `text` draws with (Psi's own copy is the same
        // file, `include!`d).
        assert!(std::ptr::eq(t.small, &crate::text::FONT_4X6));
        assert!(std::ptr::eq(t.normal, &crate::text::FONT_5X7));
        assert_eq!(t.small, &psi::FONT_4X6);
        assert_eq!(t.normal, &psi::FONT_5X7);
        assert_eq!(t.bold, &psi::FONT_BOLD);
    }

    /// A formula that never repeats plays in passes of a second (the
    /// engine looks at the dwell after each), its `t` going on across them
    /// as the frame times it returned add up, the VM's frame at that `t`
    /// and the open's `seed`; a live edit keeps the time.
    #[test]
    fn a_formula_that_never_repeats_goes_on_across_passes() {
        let src = "loop forever\nu = t*0.15 + seed*100\ngray(noise(u + x*4, y*2, 0) * frac(t*3))";
        let mut fx = Fx::parse(&path(src)).unwrap();
        let Fx::Psi(b) = &mut fx;
        b.set_seed(12_345);
        assert_eq!(fx.loop_frames(), PASS_MS / 20);
        assert_eq!(fx.loop_time(), Duration::from_millis(u64::from(PASS_MS)));
        let prog = psi::compile(src).unwrap();
        let (mut c, mut want) = (Canvas::new(), vec![0u8; psi::W * psi::H * 3]);
        let mut s = psi::Scratch::<128>::new();
        let mut played = 0u64;
        // Three and a half passes, as SynthSource plays them: each pass's
        // time from 0 (its rewind), the formula's own going on.
        for _pass in 0..3 {
            let mut el = Duration::ZERO;
            while el < fx.loop_time() {
                let d = fx.frame(el, &mut c);
                let inputs = psi::Inputs {
                    tw: psi::Inputs::wide_ms(played),
                    seed: 12_345,
                    ..Default::default()
                };
                psi::render(&prog, &mut s, &inputs, &psi::OWN, &mut want);
                assert!(c.as_bytes() == want.as_slice(), "at {played} ms");
                el += d;
                played += d.as_millis() as u64;
            }
        }
        assert_eq!(played, 3000);
        // A live edit: the time goes on.
        let Fx::Psi(b) = &mut fx;
        b.retune_from(&path("loop forever\ngray(frac(t/10))")[crate::synth::FORMULA.len() + 1..], Retune::Edit)
            .unwrap();
        fx.frame(Duration::ZERO, &mut c);
        assert_eq!(
            c.as_bytes()[0],
            psi::fixed::chan(psi::fixed::w_frac(psi::fixed::w_div(
                psi::Inputs::wide_ms(3000),
                10 << 16
            )))
        );
        // A new open is a new seed.
        let mut seeds = std::collections::HashSet::new();
        for _ in 0..8 {
            let Some(Fx::Psi(b)) = Fx::parse(&path(src)) else {
                panic!()
            };
            seeds.insert(b.inputs.seed);
            assert!((0..psi::Q16_ONE).contains(&b.inputs.seed));
        }
        assert!(seeds.len() >= 7, "{seeds:?}");
    }

    /// `mark_changed` marks every pixel of every changed group, whatever
    /// it chooses (spans, a whole row, a whole pair), and nothing in a row
    /// or pair that did not change.
    #[test]
    fn marking_what_changed_covers_it() {
        let mut x = 0x9e37_79b9_7f4a_7c15u64;
        let mut next = || {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            x
        };
        for k in 0..4000 {
            let mut ch = [0u32; psi::H];
            for (y, m) in ch.iter_mut().enumerate() {
                let r = next();
                *m = match (r % 7, k % 3) {
                    (0, _) => 0,
                    (1, _) => u32::MAX,
                    (2, _) => (r >> 8) as u32 & (r >> 40) as u32,
                    (3, _) => 1 << ((r >> 8) % 32),
                    (_, 0) => (r >> 8) as u32,
                    _ => ((r >> 8) as u32).rotate_left(y as u32) & 0x00ff_ff00,
                };
            }
            let mut d = crate::canvas::DirtyMap::default();
            mark_changed(&mut d, &ch);
            for y in 0..psi::H {
                let pair = ch[y % 16] | ch[y % 16 + 16];
                for x in 0..psi::W {
                    if ch[y] & (1 << (x / 4)) != 0 {
                        assert!(d.is_dirty(x, y), "case {k}: ({x}, {y}) changed, not marked");
                    }
                }
                if ch[y] == 0 && pair == 0 {
                    assert!(d.row_spans(y).next().is_none(), "case {k}: row {y} marked");
                }
            }
        }
        // A whole pair through one write; a few pixels as one span.
        let mut ch = [0u32; psi::H];
        ch[2] = u32::MAX;
        ch[18] = u32::MAX >> 4;
        ch[5] = 0b110;
        let mut d = crate::canvas::DirtyMap::default();
        mark_changed(&mut d, &ch);
        assert_eq!(d.row_spans(18).collect::<Vec<_>>(), [(0, 128)]);
        assert_eq!(d.row_spans(5).collect::<Vec<_>>(), [(4, 12)]);
        assert_eq!(d.count(), 256 + 8);
    }

    /// Racing the beam: over one late frame in a window of 1,024, every 2nd
    /// refresh for 4,096 frames, then every refresh again — for a formula
    /// near its budget (here a mean of 1,000 µs against 1,200).
    #[test]
    fn late_raced_frames_hold_every_second_refresh_for_a_while() {
        const NEAR: u32 = 1_200;
        let mut g = Governor::new(1_000, 10);
        assert_eq!(g.beam_frames(1), 1);
        // The first frames after an open are cold: late or not, not counted.
        for _ in 0..Governor::LATE_GRACE {
            assert!(!g.note_late(true, NEAR));
        }
        assert_eq!(g.beam_frames(1), 1);
        // One late frame a window: fine.
        for k in 0..3 * Governor::LATE_WINDOW {
            assert!(!g.note_late(k % Governor::LATE_WINDOW == 7, NEAR));
        }
        assert_eq!(g.beam_frames(1), 1);
        assert!(!g.note_late(true, NEAR));
        assert!(g.note_late(true, NEAR), "two in a window");
        assert_eq!(g.beam_frames(1), 2);
        for _ in 0..Governor::LATE_HOLD {
            assert_eq!(g.beam_frames(1), 2);
            g.note_late(false, NEAR);
        }
        assert_eq!(g.beam_frames(1), 1, "tried again");
    }

    /// A formula well under its budget keeps every refresh through late
    /// frames that come from outside it (a stall: a flash write on CPU0,
    /// the loop's work before the tick), however they bunch; one near its
    /// budget is still held by two in a window. A test board's numbers:
    /// Starfield ~3,300 µs of a 6,468 µs budget; a formula at 5,500.
    #[test]
    fn only_a_formula_near_its_budget_is_held_for_late_frames() {
        const BUDGET: u32 = 6_468;
        let mut light = Governor::new(3_300, 10);
        for k in 0..20 * Governor::LATE_WINDOW as u32 {
            // Two late in a row every 300 frames: 0.7 %, seven times the
            // test board's rate under its measurement's HTTP.
            assert!(!light.note_late(k % 300 < 2, BUDGET), "frame {k}");
        }
        assert_eq!(light.beam_frames(1), 1, "light: every refresh");
        let mut near = Governor::new(5_500, 20);
        for _ in 0..Governor::LATE_GRACE {
            near.note_late(false, BUDGET);
        }
        assert!(!near.note_late(true, BUDGET));
        assert!(near.note_late(true, BUDGET), "near its budget: held");
        assert_eq!(near.beam_frames(1), 2);
        // The edge: three quarters of the budget.
        assert_eq!(Governor::LATE_NEAR_PCT, 75);
        let mut at = Governor::new(BUDGET * 3 / 4, 10);
        for _ in 0..Governor::LATE_GRACE + 2 {
            at.note_late(true, BUDGET);
        }
        assert_eq!(at.beam_frames(1), 1, "at three quarters: not yet");
    }

    /// A Formula played over one whose raced frames were held to every 2nd
    /// refresh (late frames) starts on its own grid: `/api/play` of a
    /// Formula over a Formula is a retune, and the hold was the old one's.
    /// A heavier one still starts at its own (slower) level.
    #[test]
    fn a_formula_played_over_a_held_one_starts_on_its_own_grid() {
        // (A `smooth` one of ~4.6 ms by the VM's estimate: near a 5 ms
        // budget, yet every refresh from the start on the host, which has
        // no JIT. Endless road was this test's until its VM estimate
        // counted its row steps as the board does, 5.1 ms: every 2nd from
        // the start.)
        const ROAD: &str = "loop 4\nsmooth\ngray(noise(x, y, t))";
        const SCAN: &str = include_str!("../../opendmd-web/formulas/scanlines.psi");
        let mut fx = PsiFx::from_query(&super::path(ROAD, "")[Q..]).unwrap();
        // (Its first frames are the grace's: cold, not counted. A budget
        // it is near: late frames count.)
        const NEAR: u32 = 5_000;
        for _ in 0..Governor::LATE_GRACE {
            assert!(!fx.gov.note_late(true, NEAR));
        }
        assert_eq!(fx.gov.beam_frames(1), 1, "late in its grace: not held");
        assert!(!fx.gov.note_late(true, NEAR));
        assert!(fx.gov.note_late(true, NEAR));
        assert_eq!(fx.gov.beam_frames(1), 2, "held");
        fx.retune_from(&super::path(SCAN, "")[Q..], Retune::Play).unwrap();
        assert_eq!((fx.ms(), fx.gov.delay_ms(fx.ms())), (20, 20));
        assert_eq!(fx.gov.beam_frames(2), 2, "every 2nd refresh: its 50 fps, not 25");
        // One late frame after the retune is not two in a window.
        assert!(!fx.gov.note_late(true, NEAR));
        assert_eq!(fx.gov.beam_frames(2), 2);
        // Heavier: its own start (about 9 ms, two noises: 40 ms frames).
        let heavy = "loop 4\ngray(noise(x*8, y*4, t) + noise(x*3, y*9, t*2))";
        fx.retune_from(&super::path(heavy, "")[Q..], Retune::Play).unwrap();
        assert_eq!(fx.gov.delay_ms(fx.ms()), 40);
    }

    /// The bug (1.1.0-beta.2, on a test panel): a light `smooth` Formula
    /// (~1-2 ms a frame) played with `/api/play` over a heavy one on screen
    /// (`smooth`, 9 noises, ~35.5 ms: level 3) kept level 3, every 8th
    /// refresh, then sped up one level per [`Governor::CALM`] frames:
    /// seconds at a fraction of its rate. Played over another Formula it
    /// starts from its own estimate, as after a GIF, both ways.
    #[test]
    fn a_formula_played_over_another_starts_from_its_own_estimate() {
        let heavy = Governor::new(35_500, 10);
        let light = Governor::new(1_500, 10);
        assert_eq!((heavy.delay_ms(10), heavy.beam_frames(1)), (80, 8));
        assert_eq!((light.delay_ms(10), light.beam_frames(1)), (10, 1));
        // Heavy, then light played over it: every refresh at once.
        let mut g = heavy;
        g.retune(light, Retune::Play);
        assert_eq!((g.delay_ms(10), g.beam_frames(1)), (10, 1));
        assert_eq!(g, light, "its own start entire");
        // Light, then heavy: slow from its first frame.
        let mut g = light;
        g.retune(heavy, Retune::Play);
        assert_eq!((g.delay_ms(10), g.beam_frames(1)), (80, 8));
        // A step between: 40 ms frames on screen, a 6 ms one played over
        // it takes its own 20, not the old level's 40.
        let mut g = Governor::new(9_000, 10);
        assert_eq!(g.delay_ms(10), 40);
        g.retune(Governor::new(6_000, 10), Retune::Play);
        assert_eq!(g.delay_ms(10), 20);
    }

    /// The raced governor as it was before fast refresh (1.1.0-beta.5),
    /// frozen: its unit (`scan::beam_frames`), its budget and its levels.
    #[derive(Clone, Copy, Debug)]
    struct OldGov {
        level: u8,
        calm: u16,
        avg_us: u32,
        skip: u8,
    }

    impl OldGov {
        fn budget(frame_us: u32, cycle_us: u32) -> u32 {
            if frame_us <= cycle_us {
                cycle_us.saturating_sub(1_500)
            } else {
                frame_us / 2
            }
        }

        fn unit(grid_us: u32, cycle_us: u32) -> u32 {
            let mut n = 1;
            while cycle_us > 0 && 2 * n * cycle_us <= grid_us && n < 64 {
                n *= 2;
            }
            n
        }

        fn observe(&mut self, us: u32, unit_us: u32, cycle_us: u32) -> bool {
            let frame = unit_us << self.level;
            if self.skip > 0 && us < frame {
                self.skip -= 1;
                return false;
            }
            self.avg_us = self.avg_us - self.avg_us / 8 + us / 8;
            if self.level < 3 && (self.avg_us > Self::budget(frame, cycle_us) || us >= frame) {
                self.level += 1;
                self.calm = 0;
                return true;
            }
            if self.level > 0 && self.avg_us < Self::budget(frame >> 1, cycle_us) / 32 * 31 {
                self.calm += 1;
                if self.calm >= 100 {
                    self.level -= 1;
                    self.calm = 0;
                    return true;
                }
            } else {
                self.calm = 0;
            }
            false
        }
    }

    /// Fast refresh stage 1: at the default timing (and every refresh that
    /// is not fast: 137 Hz, the slow 68.8 and 72.3 Hz) every raced
    /// decision is the one before it — the unit a frame time asked gets,
    /// each frame's hold, the budget, when it steps — for light, heavy,
    /// spiky and drifting Formulas at every rate the editor can ask.
    #[test]
    fn raced_holds_at_the_default_timing_are_todays() {
        let mut checked = 0;
        for cycle in [7_984, 7_984 + 16, 7_984 - 16, 7_264, 13_824, 14_496] {
            for grid_ms in [10u32, 12, 16, 20, 25, 33, 40, 50, 100, 200, 255] {
                let grid_us = grid_ms * 1000;
                let holds = crate::scan::beam_holds(grid_us, cycle);
                assert!(!holds.fine);
                assert_eq!(holds.unit, OldGov::unit(grid_us, cycle), "{cycle} {grid_ms}");
                for k in 1..40u32 {
                    let frame = k * cycle;
                    assert_eq!(beam_budget_us(frame, cycle), OldGov::budget(frame, cycle), "budget {cycle} {k}");
                }
                for (seed, base, spread) in [(1u64, 900, 300), (2, 4_000, 2_500), (3, 6_300, 400), (4, 12_000, 6_000), (5, 30_000, 9_000), (6, 2_000, 7_000)] {
                    let est = base + spread / 2;
                    let mut new = Governor::new(est, grid_ms);
                    let mut old = OldGov { level: new.level, calm: 0, avg_us: est, skip: Governor::SKIP };
                    let mut rng = seed * 0x9E37_79B9;
                    for f in 0..3_000u32 {
                        rng ^= rng << 13;
                        rng ^= rng >> 7;
                        rng ^= rng << 17;
                        // (A slow drift down and up, and a spike now and then.)
                        let drift = (f % 1_000) * base / 2_000;
                        let spike = if rng % 97 == 0 { 3 * cycle } else { 0 };
                        let us = base - drift.min(base / 2) + (rng % u64::from(spread + 1)) as u32 + spike;
                        let a = new.observe_beam_hold(us, &holds);
                        let b = old.observe(us, holds.unit * cycle, cycle);
                        assert_eq!(a, b, "{cycle} {grid_ms} ms seed {seed} frame {f}: stepped");
                        assert_eq!(new.beam_hold(&holds), holds.unit << old.level, "{cycle} {grid_ms} ms seed {seed} frame {f}: the hold");
                        checked += 1;
                    }
                }
            }
        }
        assert!(checked > 1_000_000, "{checked}");
    }

    /// What a Formula of `frame_us` a frame (render and writes, steady)
    /// asking `grid_ms` gets on a refresh of `row * 16` µs: the hold, raced
    /// (true) or blitted on the refresh grid ([`crate::racer::Racer::fits`]
    /// with an even pace, the first pair ~1/16 of the frame in), and
    /// whether the hold settles (false: it moves between two).
    fn decide(frame_us: u32, row: u32, grid_ms: u32) -> (u32, bool, bool) {
        let cycle = row * 16;
        let (lo, hi) = steady_hold(frame_us, grid_ms, cycle);
        let stats: &'static crate::racer::BeamStats = Box::leak(Box::new(crate::racer::BeamStats::new()));
        let mut racer = crate::racer::Racer::new(stats);
        racer.set(row, false);
        if racer.fits(frame_us, true) {
            (hi, true, lo == hi)
        } else {
            (hi.max(blit_hold(frame_us, cycle)).min(crate::scan::MAX_HOLD), false, lo == hi)
        }
    }

    /// Fast refresh stage 1's decision table: a Formula's frame time
    /// (render and writes) × the refresh × the rate it asks → the hold, raced
    /// or blitted, frames a second. At 125 Hz every hold is what 1.1.0-beta.5
    /// chose (the frozen governor: [`raced_holds_at_the_default_timing_are_todays`]);
    /// 12 ms frames (rows slower than the scan) are raced behind the scan
    /// now (before, started just before the refresh and overtaken: torn
    /// every frame), 30 ms ones, past any window, blitted at the same hold.
    /// At 250 Hz no Formula is slower than at 125 Hz (light ones twice as
    /// fast, 1.6 ms at 251 fps; 3-6.3 ms every 2nd refresh, 125 fps where
    /// 125 Hz gives 6.3 ms 62.6) and none is raced where the scan would
    /// overtake it. 425 Hz is not a goal: light ones 212 fps, 4.5 ms and
    /// over blitted at 85-106 fps.
    #[test]
    fn the_decision_table() {
        // (frame µs, row µs, asked ms) → (hold, raced)
        #[rustfmt::skip]
        let table: &[(u32, u32, u32, u32, bool)] = &[
            // 125 Hz, `smooth`
            (1_600, 499, 10, 1, true), (3_000, 499, 10, 1, true), (3_900, 499, 10, 1, true),
            (4_500, 499, 10, 1, true), (5_500, 499, 10, 1, true), (6_300, 499, 10, 2, true),
            (7_000, 499, 10, 2, true), (12_000, 499, 10, 4, true), (30_000, 499, 10, 8, false),
            // 125 Hz, 50 fps (the default)
            (1_600, 499, 20, 2, true), (5_500, 499, 20, 2, true), (6_300, 499, 20, 2, true),
            (7_000, 499, 20, 2, true), (12_000, 499, 20, 4, true), (30_000, 499, 20, 8, false),
            // 250 Hz, `smooth`
            (1_600, 249, 10, 1, true), (3_000, 249, 10, 2, true), (3_900, 249, 10, 2, true),
            (4_500, 249, 10, 2, true), (5_500, 249, 10, 2, true), (6_300, 249, 10, 2, true),
            (7_000, 249, 10, 4, false), (12_000, 249, 10, 7, false), (30_000, 249, 10, 16, false),
            // 250 Hz, 50 fps
            (1_600, 249, 20, 4, true), (5_500, 249, 20, 4, true), (6_300, 249, 20, 4, true),
            (7_000, 249, 20, 4, false), (12_000, 249, 20, 7, false), (30_000, 249, 20, 16, false),
            // 425 Hz, `smooth` (not a goal: what it does)
            (1_600, 147, 10, 2, true), (3_000, 147, 10, 2, true), (3_900, 147, 10, 4, false),
            (4_500, 147, 10, 4, false), (5_500, 147, 10, 5, false), (6_300, 147, 10, 5, false),
            (7_000, 147, 10, 7, false), (12_000, 147, 10, 11, false), (30_000, 147, 10, 26, false),
            // 425 Hz, 50 fps
            (1_600, 147, 20, 7, true), (6_300, 147, 20, 7, false),
        ];
        let mut out = String::new();
        let mut bad = Vec::new();
        for &(us, row, grid, n, raced) in table {
            let (got_n, got_raced, settled) = decide(us, row, grid);
            let fps = 1e6 / f64::from(got_n * row * 16);
            out += &format!("{us:>6} us, {:>3} Hz, asks {grid} ms: every {got_n} ({fps:.1} fps), {}{}\n", 1_000_000 / (row * 16), if got_raced { "raced" } else { "blitted" }, if settled { "" } else { ", between two holds" });
            if (got_n, got_raced) != (n, raced) {
                bad.push(format!("{us} us {row} us/pair {grid} ms: got every {got_n} {got_raced}, want every {n} {raced}"));
            }
        }
        println!("{out}");
        assert!(bad.is_empty(), "{bad:#?}\n{out}");
    }

    /// A light Formula every refresh at 250 Hz that hitches over 1 % of
    /// its frames goes to every 2nd refresh for HITCH_HOLD frames, then
    /// back; under 1 % it stays; at 125 Hz nothing changes.
    #[test]
    fn hitches_every_refresh_at_a_fast_refresh_hold_it_at_every_second() {
        let fast = crate::scan::beam_holds(10_000, 3_984);
        let mut g = Governor::new(1_700, 10);
        let mut at2 = 0u32;
        for f in 0..40_000u32 {
            let n = g.beam_hold(&fast);
            g.note_hitch(f % 50 == 0, &fast); // 2 %
            let budget = beam_budget_us(n * 3_984, 3_984);
            g.note_late(false, budget);
            g.observe_beam_hold(1_700, &fast);
            at2 += u32::from(g.beam_hold(&fast) == 2);
        }
        assert!(at2 > 30_000, "held 2 for {at2} of 40,000 frames");
        let mut g = Governor::new(1_700, 10);
        for f in 0..40_000u32 {
            let n = g.beam_hold(&fast);
            g.note_hitch(f % 200 == 0, &fast); // 0.5 %
            g.note_late(false, beam_budget_us(n * 3_984, 3_984));
            g.observe_beam_hold(1_700, &fast);
            assert_eq!(g.beam_hold(&fast), 1, "frame {f}");
        }
        let slow = crate::scan::beam_holds(10_000, 7_984);
        let mut g = Governor::new(1_700, 10);
        for _ in 0..5_000 {
            assert!(!g.note_hitch(true, &slow));
            g.observe_beam_hold(1_700, &slow);
        }
        assert_eq!(g.beam_hold(&slow), 1);
    }

    /// A hitch hold that comes back at once (3 hitches in the retry's first
    /// 256 frames) is twice as long each time, 16 times at most; a clean
    /// retry ends the streak, and the next hold is the first's length.
    #[test]
    fn a_hitch_hold_that_comes_back_at_once_is_longer_each_time() {
        let fast = crate::scan::beam_holds(10_000, 3_984);
        let mut g = Governor::new(1_700, 10);
        // Frames at a hold, the hold's frames counted by `note_late`.
        let run = |g: &mut Governor, hitchy: &dyn Fn(u32) -> bool, frames: u32| -> (u32, Vec<u32>) {
            let (mut at2, mut lengths, mut cur) = (0, vec![], 0u32);
            for f in 0..frames {
                let n = g.beam_hold(&fast);
                if g.note_hitch(hitchy(f), &fast) {
                    lengths.push(cur);
                    cur = 0;
                }
                g.note_late(false, beam_budget_us(n * 3_984, 3_984));
                g.observe_beam_hold(1_700, &fast);
                let held = g.beam_hold(&fast) == 2;
                at2 += u32::from(held);
                cur += u32::from(held);
            }
            (at2, lengths)
        };
        // Always 2 % hitchy: each hold's retry hitches again at once.
        let (_, starts) = run(&mut g, &|f| f % 50 == 0, 600_000);
        assert!(starts.len() >= 4, "{starts:?}");
        // The lengths between the holds' starts: about 16,384, then twice.
        let held: Vec<u32> = starts.iter().skip(1).copied().collect();
        assert!(held[0] + 1 >= Governor::HITCH_HOLD && held[0] < Governor::HITCH_HOLD + 300, "{held:?}");
        assert!(held[1] + 1 >= 2 * Governor::HITCH_HOLD && held[1] < 2 * Governor::HITCH_HOLD + 300, "{held:?}");
        assert!(held[2] + 1 >= 4 * Governor::HITCH_HOLD, "{held:?}");
        // A clean retry: the streak ends.
        let mut g = Governor::new(1_700, 10);
        let (_, starts) = run(&mut g, &|f| f < 1_100 && f % 50 == 0, 40_000);
        assert_eq!(starts.len(), 1, "one hold, then clean: {starts:?}");
        assert_eq!(g.hitch_streak, 0);
    }

    /// A hitch right after a settings write is the write's, not counted.
    #[test]
    fn a_settings_write_does_not_count_as_a_hitch() {
        SETTINGS_WRITE_AT.store(1_000_001, Ordering::Relaxed);
        assert!(!hitch_counts(true, 1_100_000));
        assert!(hitch_counts(true, 1_000_001 + SETTINGS_WRITE_US + 1));
        assert!(!hitch_counts(false, 5_000_000));
        SETTINGS_WRITE_AT.store(0, Ordering::Relaxed);
        assert!(hitch_counts(true, 0));
    }

    /// A hold that gives no more budget is not a step: at 250 Hz a 7 ms
    /// Formula (every 4th refresh) that becomes a 3 ms one goes from 4
    /// straight to 2, never 3 (3 refreshes have 2's 6.5 ms).
    #[test]
    fn a_faster_hold_skips_holds_whose_budget_does_not_grow() {
        let holds = crate::scan::beam_holds(10_000, 3_984);
        let mut g = Governor::new(7_000, 10);
        for _ in 0..200 {
            g.observe_beam_hold(7_000, &holds);
        }
        assert_eq!(g.beam_hold(&holds), 4);
        let mut seen = vec![];
        for _ in 0..1_000 {
            g.observe_beam_hold(3_000, &holds);
            let n = g.beam_hold(&holds);
            if seen.last() != Some(&n) {
                seen.push(n);
            }
        }
        assert_eq!(seen, [4, 2], "the holds it went through");
    }

    /// A blitted frame's schedule locks onto the scan: frames held 4 of a
    /// 3,984.6 µs refresh timed on the 3,984 µs the panel measured (the
    /// drift that walked the start to the wrap), a start 0-700 µs late:
    /// after a few frames every blit starts within a quarter refresh of the
    /// middle of one (the pacer's target the next refresh every time).
    #[test]
    fn a_blitted_frame_locks_onto_the_scan() {
        assert_eq!(blit_phase_err(1_992, 3_984), 0);
        assert_eq!(blit_phase_err(3_000, 3_984), 1_008);
        assert_eq!(blit_phase_err(100, 3_984), -1_892);
        assert_eq!(blit_phase_err(3_983, 3_984), 1_991);
        let real = 3_984.6f64;
        let (mut due, mut rng) = (0f64, 7u64);
        for f in 0..2_000 {
            rng ^= rng << 13;
            rng ^= rng >> 7;
            rng ^= rng << 17;
            let start = due + (rng % 700) as f64 + 5_000.0; // the wake and the render
            let pos = (start % real) as u32;
            let err = blit_phase_err(pos, 3_984);
            if f > 20 {
                assert!(err.abs() < 3_984 / 4, "frame {f}: {err} us off the middle");
            }
            due += f64::from(crate::scan::beam_delay_us(4, 3_984, err));
        }
    }

    /// A raced Formula of `us` a frame (±2 %) asking `grid_ms`, governed on
    /// a refresh of `cycle` µs for 3,000 frames: the holds of its last
    /// 1,000 (fewest, most).
    pub(crate) fn steady_hold(us: u32, grid_ms: u32, cycle: u32) -> (u32, u32) {
        let holds = crate::scan::beam_holds(grid_ms * 1000, cycle);
        let mut g = Governor::new(us, grid_ms);
        let (mut lo, mut hi) = (u32::MAX, 0);
        let mut rng = 0x2545_F491u64;
        for f in 0..3_000 {
            rng ^= rng << 13;
            rng ^= rng >> 7;
            rng ^= rng << 17;
            let j = (rng % u64::from(us / 25 + 1)) as u32;
            g.observe_beam_hold(us - us / 50 + j, &holds);
            if f >= 2_000 {
                let n = g.beam_hold(&holds);
                (lo, hi) = (lo.min(n), hi.max(n));
            }
        }
        (lo, hi)
    }

    /// At a fast refresh a raced Formula is held any whole number of
    /// refreshes: the first whose budget covers its frames. 250 Hz: 1.7 ms
    /// every refresh (250 fps), 3.9 and 5.5 ms every 2nd (125, the 6.5 ms
    /// floor; every 3rd gives no more), 7 ms every 4th, 12 ms every 7th
    /// (35.9 fps, where 125 Hz holds 4 of its refreshes, 31.3); 425 Hz:
    /// 1.7 ms every 2nd, 3.9 ms every 3rd
    /// (142 fps, where only 2 or 4 were possible). A Formula that asks a
    /// rate keeps it: the default 50 fps every 4th refresh at 250 Hz (62.7,
    /// as at 125 Hz), `fps 25` every 8th.
    #[test]
    fn fast_refresh_holds_any_whole_number_of_refreshes() {
        for (us, grid, cycle, want) in [
            (1_700, 10, 3_984, 1),
            (3_900, 10, 3_984, 2),
            (5_500, 10, 3_984, 2),
            (7_000, 10, 3_984, 4),
            (12_000, 10, 3_984, 7),
            (30_000, 10, 3_984, 16),
            (1_700, 20, 3_984, 4),
            (6_300, 20, 3_984, 4),
            (12_000, 20, 3_984, 7),
            (1_700, 40, 3_984, 8),
            (1_700, 10, 2_352, 2),
            (3_900, 10, 2_352, 3),
            (5_500, 10, 2_352, 3),
            (1_700, 20, 2_352, 7),
        ] {
            assert_eq!(steady_hold(us, grid, cycle), (want, want), "{us} us asking {grid} ms on {cycle} us refreshes");
        }
    }

    /// A live edit is the same Formula's frames: the level goes on (slower
    /// at once where the new estimate says so) and speeds up a level per
    /// [`Governor::CALM`] calm frames, as before.
    #[test]
    fn a_live_edit_keeps_the_governors_level() {
        let heavy = Governor::new(35_500, 10);
        let light = Governor::new(1_500, 10);
        let mut g = heavy;
        g.retune(light, Retune::Edit);
        assert_eq!(
            (g.delay_ms(10), g.beam_frames(1)),
            (80, 8),
            "the level goes on"
        );
        assert_eq!(g.avg_us(), 1_500, "the mean is the new estimate's");
        // Its cold frames left out, then one level per CALM calm frames.
        for _ in 0..Governor::SKIP {
            assert!(!g.observe(1_500, 10));
        }
        for level in (0..Governor::MAX_LEVEL).rev() {
            for k in 1..=Governor::CALM {
                let changed = g.observe(1_500, 10);
                assert_eq!(changed, k == Governor::CALM, "level {level}, frame {k}");
            }
            assert_eq!(g.delay_ms(10), 10 << level);
        }
        // Edited heavier: slower at once.
        let mut g = light;
        g.retune(heavy, Retune::Edit);
        assert_eq!(g.delay_ms(10), 80);
    }

    /// The same through [`PsiFx::retune_from`]: a heavy `smooth` Formula
    /// (9 moving noises) on screen, a light `smooth` one played over it
    /// races every refresh at once; the other way round, slow at once; a
    /// live edit of the heavy one to the light one keeps the heavy one's
    /// level.
    #[test]
    fn a_light_formula_played_over_a_heavy_one_races_every_refresh() {
        let noises = (1..=9)
            .map(|k| format!("noise(x*{k}, y*{}, t*{k})", 10 - k))
            .collect::<Vec<_>>()
            .join(" + ");
        let heavy = format!("smooth\nloop 4\ngray(({noises}) / 9)");
        let light = "smooth\nloop 1\ngray(abs(x - phase) < 0.02)";
        let open = |src: &str| PsiFx::from_query(&super::path(src, "")[Q..]).unwrap();
        // (Its frame time asked, the governor's, and the refreshes a raced
        // picture is held for on a test panel's 8 ms refresh: `refreshes`.)
        const CYCLE: u32 = 8_000;
        let level = |fx: &PsiFx| {
            let unit = crate::scan::beam_frames(fx.ms() * 1000, CYCLE);
            (
                fx.ms(),
                fx.governor().delay_ms(fx.ms()),
                fx.governor().beam_frames(unit),
            )
        };
        let est = open(&heavy).governor().avg_us();
        assert!(est > Governor::budget_us(80), "heavy: {est} us");
        // (Past 32 ms a `smooth` one asks every 2nd refresh: 20 ms frames,
        // held to 8 of them, every 16th refresh, as on the panel.)
        assert_eq!(level(&open(&heavy)), (20, 160, 16));
        assert_eq!(level(&open(light)), (10, 10, 1));
        // Played over: its own start.
        let mut fx = open(&heavy);
        fx.retune_from(&super::path(light, "")[Q..], Retune::Play)
            .unwrap();
        assert_eq!(level(&fx), (10, 10, 1), "every refresh, as after a GIF");
        let mut fx = open(light);
        fx.retune_from(&super::path(&heavy, "")[Q..], Retune::Play)
            .unwrap();
        assert_eq!(level(&fx), (20, 160, 16), "slow from its first frame");
        // A live edit of the heavy one to the light one: the level goes on.
        let mut fx = open(&heavy);
        fx.retune_from(&super::path(light, "")[Q..], Retune::Edit)
            .unwrap();
        assert_eq!(
            level(&fx),
            (10, 80, 8),
            "the level goes on: every 8th refresh"
        );
    }

    thread_local! {
        static PANEL: std::cell::RefCell<Vec<u8>> = std::cell::RefCell::new(vec![0; psi::W * psi::H * 3]);
        static TOLD: std::cell::RefCell<Vec<usize>> = const { std::cell::RefCell::new(Vec::new()) };
        static SLOW: std::cell::Cell<u32> = const { std::cell::Cell::new(0) };
        static STARTS: std::cell::Cell<u32> = const { std::cell::Cell::new(0) };
    }

    fn slow_clock() -> u32 {
        SLOW.with(|n| {
            n.set(n.get().wrapping_add(100));
            n.get()
        })
    }

    fn beam_begin() -> Option<u32> {
        Some(7_980)
    }

    fn beam_start(_est: u32, _frames: u32) -> bool {
        TOLD.with(|t| assert!(t.borrow().is_empty(), "the start after a pair"));
        STARTS.with(|n| n.set(n.get() + 1));
        false
    }

    /// The panel's side: the marked pixels of rows p and p + 16 copied.
    fn beam_pair(p: usize, bytes: &[u8], dirty: &mut crate::canvas::DirtyMap) {
        TOLD.with(|t| t.borrow_mut().push(p));
        PANEL.with(|pn| {
            let mut pn = pn.borrow_mut();
            for y in [p, p + psi::H / 2] {
                for (x0, x1) in dirty.row_spans(y) {
                    let r = (y * psi::W + x0) * 3..(y * psi::W + x1) * 3;
                    pn[r.clone()].copy_from_slice(&bytes[r]);
                }
            }
        });
    }

    fn beam_end(_: &[u8], _: &mut crate::canvas::DirtyMap) -> (i32, u32, bool, bool) {
        (0, 0, false, false)
    }

    /// Every frame races (the tests' panel is a 125 Hz one).
    fn beam_fits(_: u32, _: bool) -> bool {
        true
    }

    /// A 250 Hz panel (where every frame's way is asked).
    fn beam_begin_fast() -> Option<u32> {
        Some(3_984)
    }

    /// Its scan in the middle of its refresh.
    fn beam_pos_fast() -> Option<u32> {
        Some(3_984 / 2)
    }

    /// No frame can be raced (the scan would overtake every one).
    fn beam_never_fits(_: u32, _: bool) -> bool {
        false
    }

    thread_local! {
        static ASKS: std::cell::Cell<u32> = const { std::cell::Cell::new(0) };
    }

    /// The racer's dwell: its first three answers no, then yes.
    fn beam_fits_after_three(_: u32, _: bool) -> bool {
        ASKS.with(|n| {
            n.set(n.get() + 1);
            n.get() > 3
        })
    }

    /// At 125 Hz a light Formula's frames are asked about only once (its
    /// first) unless the last went to the blit: then each is asked while
    /// the racer's dwell holds them there, so they never alternate raced
    /// and blitted; once it says yes, raced and not asked again.
    #[test]
    fn the_blit_is_asked_again_while_it_has_the_frames() {
        set_clock(Some(slow_clock));
        set_beam(Some(BeamHooks { begin: beam_begin, start: beam_start, pair: beam_pair, pair_lags: beam_pair, end: beam_end, fits: beam_fits_after_three, scan_pos: beam_pos }));
        ASKS.with(|n| n.set(0));
        let mut fx = Fx::parse(&path("smooth\nloop 1\ngray(abs(x - phase) < 0.1)")).unwrap();
        let mut c = Canvas::new();
        let mut raced = Vec::new();
        for k in 0..10u32 {
            arm_beam(true);
            STARTS.with(|n| n.set(0));
            TOLD.with(|t| t.borrow_mut().clear());
            fx.frame(Duration::from_millis(u64::from(k) * 8), &mut c);
            c.dirty_mut().clear();
            raced.push(STARTS.with(|n| n.get()) > 0);
        }
        arm_beam(false);
        set_beam(None);
        set_clock(None);
        // Frame 0 is never raced (the canvas may not be the panel's yet);
        // 1-3 blitted (the dwell's noes), 4 on raced, asked 4 times in all.
        assert_eq!(raced, [false, false, false, false, true, true, true, true, true, true]);
        assert_eq!(ASKS.with(|n| n.get()), 4, "asked while blitted, not after");
    }

    /// The scan in the middle of its refresh (a blitted frame on its aim).
    fn beam_pos() -> Option<u32> {
        Some(7_980 / 2)
    }

    /// A frame the scan would overtake is not raced: nothing is told to
    /// the pair hook or started, the frame is drawn whole into the canvas
    /// for the blit (its changes marked), and it is held a whole number of
    /// refreshes, at least what a paced blit needs ([`blit_hold`]), on the
    /// refresh grid; the bytes are the plain frame's.
    #[test]
    fn a_frame_the_scan_would_overtake_is_blitted_on_the_refresh_grid() {
        set_clock(Some(slow_clock));
        set_beam(Some(BeamHooks { begin: beam_begin_fast, start: beam_start, pair: beam_pair, pair_lags: beam_pair, end: beam_end, fits: beam_never_fits, scan_pos: beam_pos_fast }));
        let src = "smooth\nloop 1\ngray(abs(x - phase) < 0.1)";
        let mut fx = Fx::parse(&path(src)).unwrap();
        let mut plain = Fx::parse(&path(src)).unwrap();
        let (mut c, mut want) = (Canvas::new(), Canvas::new());
        for k in 0..20u32 {
            let t = Duration::from_millis(u64::from(k) * 16);
            arm_beam(false);
            plain.frame(t, &mut want);
            want.dirty_mut().clear();
            arm_beam(true);
            TOLD.with(|t| t.borrow_mut().clear());
            let d = fx.frame(t, &mut c);
            if k == 0 {
                c.dirty_mut().clear();
                continue;
            }
            assert!(TOLD.with(|t| t.borrow().is_empty()), "frame {k}: told the pair hook");
            assert_eq!(STARTS.with(|n| n.replace(0)), 0, "frame {k}: started");
            assert!(!c.dirty().is_clean(), "frame {k}: nothing left for the blit");
            c.dirty_mut().clear();
            let us = d.as_micros() as u32;
            assert_eq!(us % 3_984, 0, "frame {k}: {us} us, not on the refresh grid");
            assert!(us / 3_984 >= 2, "frame {k}: held {} refreshes, under a paced blit's need", us / 3_984);
            // (`beam_us()` is a process-wide static the other tests' set_beam clears: not checked here.)
        }
        arm_beam(false);
        set_beam(None);
        set_clock(None);
        // A frame's need: its time, a refresh's wait and the slack.
        assert_eq!(blit_hold(1_700, 3_984), 3);
        assert_eq!(blit_hold(5_500 + 1_248, 3_984), 4);
        assert_eq!(blit_hold(5_500 + 1_248, 2_352), 5);
    }

    /// Under a streamed look (`set_look_over`, the beam not armed): from
    /// the second frame each is drawn whole into the canvas for the look
    /// (nothing told to the pair hook), held a whole number of refreshes,
    /// at least what the look's paced stream of it needs, its `t` its own
    /// (as a raced frame's, not the 10 ms grid's), and said held
    /// (`take_look_held`, once); with the look gone, its own grid again.
    #[test]
    fn a_frame_under_a_streamed_look_is_held_for_the_stream() {
        set_clock(Some(slow_clock));
        set_beam(Some(BeamHooks { begin: beam_begin, start: beam_start, pair: beam_pair, pair_lags: beam_pair, end: beam_end, fits: beam_fits, scan_pos: beam_pos }));
        arm_beam(false);
        // The rig's stream: 16 pairs at 373 µs.
        let extra = 16 * 373;
        set_look_over(7_980, extra);
        let src = "smooth\nloop 1\ngray(abs(x - phase) < 0.1)";
        let mut fx = Fx::parse(&path(src)).unwrap();
        let mut c = Canvas::new();
        for k in 0..12u32 {
            TOLD.with(|t| t.borrow_mut().clear());
            let d = fx.frame(Duration::from_millis(u64::from(k) * 24 + 3), &mut c);
            let held = take_look_held();
            assert!(!take_look_held(), "frame {k}: said twice");
            if k == 0 {
                // (The first frame: never held, as never raced.)
                assert!(!held);
                c.dirty_mut().clear();
                continue;
            }
            assert!(held, "frame {k}: not held for the look");
            assert!(TOLD.with(|t| t.borrow().is_empty()), "frame {k}: told the pair hook");
            assert!(!c.dirty().is_clean(), "frame {k}: nothing drawn for the look");
            c.dirty_mut().clear();
            let us = d.as_micros() as u32;
            assert_eq!(us % 7_980, 0, "frame {k}: {us} us, not on the refresh grid");
            let n = us / 7_980;
            // Its render is ~1 ms on the tests' clock: with the stream's
            // 6 ms, a refresh's wait and the slack, three refreshes.
            assert!(n >= look_hold(1, extra, 7_980), "frame {k}: held {n} refreshes");
            let Fx::Psi(p) = &fx;
            assert_eq!(p.last_t(), ((k * 24 + 3) % 1_000, false), "frame {k}: its own t");
        }
        // The look gone: the formula's own 10 ms grid.
        set_look_over(0, 0);
        let d = fx.frame(Duration::from_millis(400), &mut c);
        assert!(!take_look_held());
        assert_eq!(d, Duration::from_millis(10));
        set_beam(None);
        set_clock(None);
        assert_eq!(look_hold(1, 3_900 + 16 * 373, 7_984), 3);
        assert_eq!(look_hold(4, 3_900 + 16 * 373, 7_984), 4, "the governor's hold if more");
        assert_eq!(look_hold(1, 900, 7_984), 2);
    }

    /// The display loop over a Formula item under a streamed look,
    /// simulated (the rig's numbers, 1.1.0-cue.3: Lighthouse, ~3.9 ms a
    /// frame by the JIT, `smooth`, under a setting look that only tints;
    /// the stream's pairs 373 µs mean, 499 at worst, planned at 495; the
    /// default 125 Hz scan, 499 µs a row pair): each frame rendered, then
    /// streamed a pair at a time, each pair drawn then waited for as its
    /// pacer says ([`crate::scan::Pacer::plan_room`], the firmware's
    /// `Stream`), its write judged against the scan.
    ///
    /// Before: the Formula's own 10 ms grid; the stream's budget what the
    /// frame left (`Budget::frame`) — most frames found no room to wait,
    /// gave up and wrote at once, and tore (the rig: 57% gave up, 41%
    /// torn). Now (`look_end`): held on the refresh grid for the stream,
    /// aimed at the middle of a refresh, the stream's budget held
    /// (`Budget::held`): none gives up, none tears, none is late.
    #[test]
    fn a_formula_under_a_streamed_look_never_tears() {
        use crate::scan::{beam_delay_us, stream_fit_us, Budget, Judge, Pacer, Reading, PAIRS};
        #[derive(Debug, Default)]
        struct St {
            frames: u32,
            torn: u32,
            gave_up: u32,
            misses: u32,
            span_us: u32,
        }
        fn run(now: bool, frames: u32) -> St {
            const ROW: u32 = 499;
            const CYCLE: u32 = ROW * PAIRS as u32;
            const WRITE: u32 = 74;
            const PLANNED: u32 = 495;
            let mut seed = 0x2545_F491u32;
            let mut rnd = |n: u32| {
                seed ^= seed << 13;
                seed ^= seed >> 17;
                seed ^= seed << 5;
                seed % n.max(1)
            };
            let p0 = 1234;
            let read = |t: u32| Reading { pos: (p0 + t) % CYCLE, at: t };
            let mut st = St::default();
            let (mut due, mut free) = (10_000u32, 0u32);
            let first = due;
            for _ in 0..frames {
                // Woken up to 1 ms late; an effect's schedule kept unless
                // a tick is half a frame late (the engine's).
                let start = free.max(due + rnd(1_000));
                let render = 3_600 + rnd(600);
                let mut t = start + render;
                // The stream's mean cost a pair, its drawing and write.
                let extra = PAIRS as u32 * 373;
                let delay = if now {
                    let hold = look_hold(1, render + extra, CYCLE);
                    beam_delay_us(hold, CYCLE, blit_phase_err(read(t).pos, CYCLE))
                } else {
                    10_000
                };
                let keep = start.saturating_sub(due) < delay / 2;
                let next = if keep { due + delay } else { start + delay };
                let left = next.saturating_sub(t);
                let budget = if now { Budget::held(left) } else { Budget::frame(left) };
                let fit = stream_fit_us(budget, PLANNED, ROW);
                let plan = (fit > 0)
                    .then(|| Pacer::plan_room(ROW, read(t), 0xFFFF, PLANNED, 30, ROW, fit))
                    .flatten()
                    .map(|(p, _)| p);
                st.gave_up += u32::from(plan.is_none());
                let mut judge = plan.map_or(Judge::new(ROW), |p| Judge::with_clock(p.clock()));
                for k in 0..PAIRS {
                    // The pair drawn (300 µs mean, a slow one now and then).
                    t += 260 + rnd(80) + if rnd(50) == 0 { 125 } else { 0 };
                    if let Some(p) = &plan {
                        t += p.wait(k, read(t));
                    }
                    let b = read(t);
                    t += WRITE;
                    judge.pair(k, b, read(t));
                }
                // The loop's work after it.
                t += 200 + rnd(500);
                st.frames += 1;
                st.torn += u32::from(judge.straddled);
                if t > next {
                    st.misses += 1;
                    free = t + 1_000;
                } else {
                    free = t;
                }
                due = next;
            }
            st.span_us = due - first;
            st
        }
        // The stream's fit: what the frame leaves; held, two refreshes at
        // least whatever is left (late, never unpaced).
        assert_eq!(stream_fit_us(Budget::frame(5_000), 495, 499), 3_505);
        assert_eq!(stream_fit_us(Budget::frame(1_200), 495, 499), 0);
        assert_eq!(stream_fit_us(Budget::held(1_200), 495, 499), 2 * 7_984 + 1);
        assert_eq!(stream_fit_us(Budget::held(30_000), 495, 499), 28_505);
        assert_eq!(stream_fit_us(Budget::NONE, 0, 499), 0, "no sync: written at once");
        let old = run(false, 3_000);
        let new = run(true, 3_000);
        println!("before: {old:?}\nnow: {new:?}");
        // The rig's failure, reproduced: most frames give up, many tear.
        assert!(old.gave_up * 100 / old.frames >= 30, "{old:?}");
        assert!(old.torn * 100 / old.frames >= 20, "{old:?}");
        assert_eq!((new.gave_up, new.torn, new.misses), (0, 0, 0), "{new:?}");
        // Honest: three refreshes a frame (~42 fps at 125 Hz), every one
        // paced, where before ~100 a second were asked and few landed whole.
        let fps = new.frames as u64 * 1_000_000 / u64::from(new.span_us);
        assert!((40..=43).contains(&fps), "{fps} fps");
    }

    /// The display loop over a Formula item under a streamed look, the
    /// look's own frames included (the firmware's idle path, `look_over`
    /// in main.rs): the look's frame due between the Formula's is drawn
    /// and streamed if it may start [`look_room_us`] or more before the
    /// Formula's next frame (its budget `Budget::frame`, what is left until
    /// then), else it rides on the Formula's next frame. The rig's numbers
    /// as [`a_formula_under_a_streamed_look_never_tears`], the look `smooth`
    /// (10 ms).
    ///
    /// A slow Formula (`fps 10`, its render short or longer than a
    /// refresh): the look keeps its own rate between the Formula's frames
    /// (before, riding on them only: ~10 fps). A fast one (`smooth`, the
    /// Lighthouse case): the look's frames ride on the Formula's. Either
    /// way none gives up, none tears, no Formula frame is late.
    #[test]
    fn a_streamed_look_keeps_its_rate_over_a_slow_formula() {
        use crate::scan::{beam_delay_us, stream_fit_us, Budget, Judge, Pacer, Reading, PAIRS};
        #[derive(Debug, Default)]
        struct St {
            formula: u32,
            own: u32,
            torn: u32,
            gave_up: u32,
            misses: u32,
            span_us: u32,
        }
        const ROW: u32 = 499;
        const CYCLE: u32 = ROW * PAIRS as u32;
        const WRITE: u32 = 74;
        const PLANNED: u32 = 495;
        const LOOK_MS: u32 = 10;
        // `between`: the look's own frames drawn between the Formula's
        // when they fit (now); else only riding on them (dfdf2e7).
        fn run(grid_ms: u32, render: (u32, u32), between: bool, span_us: u32) -> St {
            let mut seed = 0x9E37_79B9u32;
            let mut rnd = |n: u32| {
                seed ^= seed << 13;
                seed ^= seed >> 17;
                seed ^= seed << 5;
                seed % n.max(1)
            };
            let p0 = 777;
            let read = |t: u32| Reading { pos: (p0 + t) % CYCLE, at: t };
            let extra = PAIRS as u32 * 373;
            let room = look_room_us(extra, CYCLE);
            let gov_hold = (grid_ms * 1000).div_ceil(CYCLE);
            let mut st = St::default();
            // A frame's stream from `t` within `budget`: when it ends.
            let stream = |mut t: u32, budget: Budget, st: &mut St, rnd: &mut dyn FnMut(u32) -> u32| {
                let fit = stream_fit_us(budget, PLANNED, ROW);
                let plan = (fit > 0)
                    .then(|| Pacer::plan_room(ROW, read(t), 0xFFFF, PLANNED, 30, ROW, fit))
                    .flatten()
                    .map(|(p, _)| p);
                st.gave_up += u32::from(plan.is_none());
                let mut judge = plan.map_or(Judge::new(ROW), |p| Judge::with_clock(p.clock()));
                for k in 0..PAIRS {
                    t += 260 + rnd(80) + if rnd(50) == 0 { 125 } else { 0 };
                    if let Some(p) = &plan {
                        t += p.wait(k, read(t));
                    }
                    let b = read(t);
                    t += WRITE;
                    judge.pair(k, b, read(t));
                }
                st.torn += u32::from(judge.straddled);
                // The loop's work after it.
                t + 200 + rnd(500)
            };
            let (mut t, mut due, mut look_due) = (0u32, 10_000u32, 10_000u32);
            let first = due;
            while due < first + span_us {
                // The look's own frame, if it may start with room before
                // the Formula's next (`look_fits`, `file_soon`).
                let at = look_due.max(t);
                if between && look_due < due && due.saturating_sub(at) >= room {
                    let at = at + rnd(1_000);
                    if due.saturating_sub(at) >= room {
                        t = stream(at, Budget::frame(due - at), &mut st, &mut rnd);
                        st.own += 1;
                        look_due += LOOK_MS * 1000;
                        if look_due + LOOK_MS * 500 < t {
                            look_due = t;
                        }
                        continue;
                    }
                }
                // The Formula's frame (the look drawn on it), held
                // (`look_end`).
                let start = t.max(due + rnd(1_000));
                let mut t1 = start + render.0 + rnd(render.1 - render.0);
                let hold = look_hold(gov_hold, (t1 - start) + extra, CYCLE);
                let delay = beam_delay_us(hold, CYCLE, blit_phase_err(read(t1).pos, CYCLE));
                let keep = start.saturating_sub(due) < delay / 2;
                let next = if keep { due + delay } else { start + delay };
                t1 = stream(t1, Budget::held(next.saturating_sub(t1)), &mut st, &mut rnd);
                st.formula += 1;
                if t1 > next {
                    st.misses += 1;
                }
                t = t1;
                due = next;
                look_due = start + LOOK_MS * 1000;
            }
            st.span_us = due - first;
            st
        }
        let fps = |n: u32, st: &St| u64::from(n) * 1_000_000 / u64::from(st.span_us);
        for (name, grid, render) in [
            ("fps 10", 100, (3_600, 4_200)),
            ("fps 10, a render longer than a refresh", 100, (9_000, 11_000)),
        ] {
            let old = run(grid, render, false, 20_000_000);
            let new = run(grid, render, true, 20_000_000);
            println!("{name}: before {old:?}\n{name}: now {new:?}");
            assert_eq!((new.gave_up, new.torn, new.misses), (0, 0, 0), "{name}: {new:?}");
            // Before: the look at the Formula's ~10 fps; now its own frames
            // between them, several a Formula frame.
            assert!(fps(old.formula + old.own, &old) <= 11, "{name}: {old:?}");
            let look = fps(new.formula + new.own, &new);
            assert!(look >= 50, "{name}: the look at {look} fps: {new:?}");
            assert!((9..=10).contains(&fps(new.formula, &new)), "{name}: {new:?}");
        }
        // A fast one (Lighthouse, `smooth`): no room between its held
        // frames, the look rides on them, untorn.
        let fast = run(10, (3_600, 4_200), true, 20_000_000);
        println!("smooth: {fast:?}");
        assert_eq!((fast.gave_up, fast.torn, fast.misses, fast.own), (0, 0, 0, 0), "{fast:?}");
        // Render over a refresh at `smooth`: held longer, still untorn.
        let slow = run(10, (9_000, 11_000), true, 20_000_000);
        println!("smooth, a render over a refresh: {slow:?}");
        assert_eq!((slow.gave_up, slow.torn, slow.misses), (0, 0, 0), "{slow:?}");
        assert_eq!(look_room_us(16 * 373, 7_984), 5_968 + 7_984 + 2_500);
    }

    /// What [`look_loop`] counted: file frames (a GIF's or a `rate`
    /// Formula's), transition steps and the look's own frames streamed;
    /// of all of them torn and given up; file frames and steps whose
    /// stream ended past their next frame's time, how late they started
    /// (µs in all; the first after an open left out: the card's), the
    /// longest from one file frame's start to the next (µs); the span.
    #[derive(Debug, Default)]
    struct LookSt {
        file: u32,
        steps: u32,
        own: u32,
        torn: u32,
        gave_up: u32,
        misses: u32,
        late_us: u32,
        gap_max_us: u32,
        span_us: u32,
    }

    impl LookSt {
        /// Torn, ‰ of the streamed frames.
        fn torn_pm(&self) -> u32 {
            self.torn * 1000 / (self.file + self.steps + self.own).max(1)
        }

        /// A file frame's (or step's) mean lateness at its start, µs.
        fn late(&self) -> u32 {
            self.late_us / (self.file + self.steps).max(1)
        }
    }

    /// A run of [`look_loop`].
    #[derive(Clone, Copy)]
    struct LookLoop {
        /// The scan's row pair, µs (499: 125 Hz; 456: 137 Hz).
        row: u32,
        /// The idle path's room for the look's own frame is
        /// [`look_room_us`] (else its render and a blit, before 1.1.0-tear.1).
        room: bool,
        /// A file frame's stream budget is `Budget::held` (else
        /// `Budget::frame`, before 1.1.0-tear.1).
        held: bool,
        /// Frame times (ms) the files are shuffled among, each switch the
        /// card's open and half of them a transition; one alone: that
        /// file played steadily, never switched.
        delays: &'static [u32],
        /// A file frame's work before its stream (decode, render), µs.
        work: (u32, u32),
        /// One file frame in `.0` stalls (a card read) `.1..2` µs more
        /// (0: none).
        stall: (u32, u32, u32),
        /// A transition step's compose, µs.
        step: (u32, u32),
        seed: u32,
        span_us: u32,
    }

    const LOOK_WRITE: u32 = 74;
    const LOOK_PLANNED: u32 = 495;
    const LOOK_MS: u32 = 20;
    const LOOK_AVG: u32 = 1_000;

    /// A streamed look's frame from `t` within `budget` on a scan of
    /// `row` µs pairs (as `a_formula_under_a_streamed_look_never_tears`,
    /// the firmware's `Stream`): counted in `st`; when it ends.
    fn look_stream(row: u32, p0: u32, mut t: u32, budget: crate::scan::Budget, st: &mut LookSt, rnd: &mut dyn FnMut(u32) -> u32) -> u32 {
        use crate::scan::{stream_fit_us, Judge, Pacer, Reading, PAIRS};
        let cycle = row * PAIRS as u32;
        let read = |t: u32| Reading { pos: (p0 + t) % cycle, at: t };
        let fit = stream_fit_us(budget, LOOK_PLANNED, row);
        let plan = (fit > 0)
            .then(|| Pacer::plan_room(row, read(t), 0xFFFF, LOOK_PLANNED, 30, row, fit))
            .flatten()
            .map(|(p, _)| p);
        st.gave_up += u32::from(plan.is_none());
        let mut judge = plan.map_or(Judge::new(row), |p| Judge::with_clock(p.clock()));
        for k in 0..PAIRS {
            t += 260 + rnd(80) + if rnd(50) == 0 { 125 } else { 0 };
            if let Some(p) = &plan {
                t += p.wait(k, read(t));
            }
            let b = read(t);
            t += LOOK_WRITE;
            judge.pair(k, b, read(t));
        }
        st.torn += u32::from(judge.straddled);
        t + 200 + rnd(500)
    }

    /// The display loop over file frames under a streamed look,
    /// simulated (the firmware's main.rs: a file frame's `look_budget`,
    /// the idle path's `file_soon` room): each file frame (or transition
    /// step, 20 ms apart) its work then the look drawn on it and streamed,
    /// its schedule kept unless it starts half a frame late (the
    /// engine's); the look `fps 50` with frames of its own between the
    /// file's when there is room, else riding on them.
    fn look_loop(c: LookLoop) -> LookSt {
        use crate::scan::{Budget, PAIRS};
        let mut seed = c.seed;
        let mut rnd = move |n: u32| {
            seed ^= seed << 13;
            seed ^= seed >> 17;
            seed ^= seed << 5;
            seed % n.max(1)
        };
        let cycle = c.row * PAIRS as u32;
        let p0 = 4_321 % cycle;
        let extra = PAIRS as u32 * 373;
        let blit_room = LOOK_AVG + 2_000;
        let room = if c.room { look_room_us(extra.max(LOOK_AVG), cycle).max(blit_room) } else { blit_room };
        let shuffle = c.delays.len() > 1;
        let mut st = LookSt::default();
        let (mut t, mut due, mut look_due) = (0u32, 10_000u32, 10_000u32);
        let (mut delay, mut frames_left, mut steps_left) = (c.delays[0] * 1000, if shuffle { 0 } else { u32::MAX }, 0u32);
        let first = due;
        let (mut opened, mut last_start) = (false, None::<u32>);
        while due < first + c.span_us {
            if shuffle && frames_left == 0 {
                // The next file: its frame time, its length, the card's
                // open (the loop stalls), a transition half the time.
                delay = c.delays[rnd(c.delays.len() as u32) as usize] * 1000;
                frames_left = 10 + rnd(50);
                let open = 3_000 + rnd(25_000) + if rnd(20) == 0 { 250_000 } else { 0 };
                t = t.max(due) + open;
                opened = true;
                last_start = None;
                steps_left = if rnd(2) == 0 { 25 } else { 0 };
            }
            let transitioning = steps_left > 0;
            // The look's own frame (not while a transition runs), if the
            // file's next frame is `room` or more away when the loop wakes
            // for it (`file_soon`); its budget what is left until then.
            let at = look_due.max(t) + rnd(1_000);
            if !transitioning && look_due < due && due.saturating_sub(at) >= room {
                t = look_stream(c.row, p0, at, Budget::frame(due - at), &mut st, &mut rnd);
                st.own += 1;
                look_due += LOOK_MS * 1000;
                if look_due + LOOK_MS * 500 < t {
                    look_due = t;
                }
                continue;
            }
            // The file's frame or the transition's step, the look drawn on
            // it and streamed.
            let start = t.max(due + rnd(1_000));
            let (work, period) = if transitioning {
                (c.step.0 + rnd(c.step.1 - c.step.0), 20_000)
            } else {
                let stall = if c.stall.0 > 0 && rnd(c.stall.0) == 0 { c.stall.1 + rnd(c.stall.2 - c.stall.1) } else { 0 };
                (c.work.0 + rnd(c.work.1 - c.work.0) + stall, delay)
            };
            let t1 = start + work;
            let keep = start - due < period / 2;
            let next = if keep { due + period } else { start + period };
            let left = next.saturating_sub(t1);
            let budget = if c.held { Budget::held(left) } else { Budget::frame(left) };
            t = look_stream(c.row, p0, t1, budget, &mut st, &mut rnd);
            if transitioning {
                steps_left -= 1;
                st.steps += 1;
            } else {
                frames_left = frames_left.saturating_sub(1);
                st.file += 1;
                if let Some(s) = last_start {
                    st.gap_max_us = st.gap_max_us.max(start - s);
                }
                last_start = Some(start);
            }
            st.misses += u32::from(t > next);
            if !std::mem::take(&mut opened) {
                st.late_us += start - due;
            }
            due = next;
            look_due = start + LOOK_MS * 1000;
        }
        st.span_us = due - first;
        st
    }

    /// The rows of the default timing (125 Hz) and of 137 Hz.
    const LOOK_ROWS: [u32; 2] = [499, 456];
    const LOOK_SEEDS: [u32; 6] = [0x1B87_3593, 7, 0xDEAD_BEEF, 0x2545_F491, 0x9E37_79B9, 12_345];
    /// A shuffled pack's frame times (ms).
    const PACK_DELAYS: [u32; 10] = [20, 30, 40, 40, 50, 60, 70, 80, 100, 150];

    /// A shuffled GIF pack under a streamed look ([`look_loop`]): each
    /// GIF its own frame time (20-150 ms), switches with the card's open
    /// (now and then a 250 ms one) and half of them a transition (steps
    /// 3-8 ms to compose), now and then a 15 ms card read.
    ///
    /// Before (1.1.0-cue.5): a GIF frame's stream had what its frame left
    /// (`Budget::frame`), and the look's own frame was drawn if it could
    /// start its render and a blit (~3 ms) before the GIF's next frame — a
    /// paced stream also needs its wait for the scan (up to about a
    /// refresh), so a look frame that started a few ms before the GIF's
    /// found no time, gave up and wrote at once (torn). The device: 1-2%
    /// of streamed frames torn while shuffling, 0 over one steady GIF;
    /// `late_pairs` 0 (every paced frame landed whole: the torn ones are
    /// the unpaced ones). Now (1.1.0-tear.1: 0 torn, 0 given up on the
    /// spare and the rig): the look's own frame only with
    /// [`look_room_us`] before the GIF's next (else it rides on it), and
    /// the file's frame held (`Budget::held`: its waits may run to two
    /// refreshes, late, never a seam;
    /// [`a_late_gif_frame_under_a_streamed_look_is_held_not_torn`]).
    #[test]
    fn gifs_under_a_streamed_look_never_tear() {
        let pack = |row, room, held, seed| {
            look_loop(LookLoop { row, room, held, delays: &PACK_DELAYS, work: (1_000, 4_000), stall: (100, 15_000, 15_001), step: (3_000, 8_000), seed, span_us: 120_000_000 })
        };
        for row in LOOK_ROWS {
            for seed in LOOK_SEEDS {
                let old = pack(row, false, false, seed);
                let room_only = pack(row, true, false, seed);
                let new = pack(row, true, true, seed);
                println!("{row} us rows, shuffle {seed:#x}: before {old:?} ({}‰ torn)", old.torn_pm());
                println!("{row} us rows, shuffle {seed:#x}: the room only {room_only:?}");
                println!("{row} us rows, shuffle {seed:#x}: now {new:?}");
                // The device's failure, reproduced: 0.1-1.5% of the
                // shuffle's streamed frames give up and tear.
                assert!(old.torn >= 10 && old.gave_up >= old.torn, "{row} {seed:#x}: {old:?}");
                // The room alone takes nearly all of it (the look's own
                // frames).
                assert!(room_only.torn * 5 <= old.torn, "{row} {seed:#x}: {room_only:?}");
                assert_eq!((new.gave_up, new.torn), (0, 0), "{row} {seed:#x}: {new:?}");
                // The look keeps frames of its own between slow GIFs, and
                // the GIFs' timing is about what it was.
                assert!(new.own * 2 >= old.own, "{row} {seed:#x}: {new:?} vs {old:?}");
                assert!(new.late() <= old.late() + 500, "{row} {seed:#x}: {new:?} vs {old:?}");
            }
            // One steady GIF (Blacksmith, 80 ms): untorn before and now, as
            // on the device.
            let steady = |room, held| {
                look_loop(LookLoop { row, room, held, delays: &[80], work: (1_000, 4_000), stall: (100, 15_000, 15_001), step: (3_000, 8_000), seed: LOOK_SEEDS[0], span_us: 120_000_000 })
            };
            let (old, new) = (steady(false, false), steady(true, true));
            println!("{row} us rows, steady: before {old:?}\n{row} us rows, steady: now {new:?}");
            assert_eq!((old.gave_up, old.torn), (0, 0), "{row}: {old:?}");
            assert_eq!((new.gave_up, new.torn, new.misses), (0, 0, 0), "{row}: {new:?}");
        }
    }

    /// The `held` half of 1.1.0-tear.1: a GIF frame (or a transition's
    /// step) that starts late — a card read stalling it, a slow dissolve
    /// step — has little of its frame left for the stream's wait.
    ///
    /// One frame at a time: with `Budget::frame` most such frames give up
    /// and many tear; held, none does, and the stream ends within two
    /// refreshes and its own pairs' time (late, never a stall). In the
    /// loop ([`look_loop`], 20-30 ms GIFs, one frame in eight a 5-9 ms card
    /// read, transitions' steps 10-17 ms to compose): with the room but
    /// `Budget::frame` they tear; held, none.
    #[test]
    fn a_late_gif_frame_under_a_streamed_look_is_held_not_torn() {
        use crate::scan::{Budget, PAIRS};
        for row in LOOK_ROWS {
            let cycle = row * PAIRS as u32;
            for seed in LOOK_SEEDS {
                let mut s = seed;
                let mut rnd = move |n: u32| {
                    s ^= s << 13;
                    s ^= s >> 17;
                    s ^= s << 5;
                    s % n.max(1)
                };
                let (mut frame, mut held) = (LookSt::default(), LookSt::default());
                const N: u32 = 2_000;
                let mut longest = 0;
                for _ in 0..N {
                    // Up to 6 ms left of the frame, anywhere in the scan.
                    let (left, t) = (rnd(6_000), rnd(cycle));
                    look_stream(row, 0, t, Budget::frame(left), &mut frame, &mut rnd);
                    let end = look_stream(row, 0, t, Budget::held(left), &mut held, &mut rnd);
                    longest = longest.max(end - t);
                }
                println!("{row} us rows, {seed:#x}: {N} late frames: Budget::frame {frame:?}; held {held:?}, the longest {longest} us");
                assert!(frame.gave_up * 2 >= N, "{row} {seed:#x}: {frame:?}");
                assert!(frame.torn * 5 >= N, "{row} {seed:#x}: {frame:?}");
                assert_eq!((held.gave_up, held.torn), (0, 0), "{row} {seed:#x}: {held:?}");
                // Two refreshes' wait at most, then its pairs (16 at most
                // 545 µs) and the work after (700 µs).
                assert!(longest <= 2 * cycle + 16 * 545 + 700, "{row} {seed:#x}: {longest} us");
                let late = |held| {
                    look_loop(LookLoop { row, room: true, held, delays: &[20, 30], work: (1_000, 4_000), stall: (8, 5_000, 9_000), step: (10_000, 17_000), seed, span_us: 60_000_000 })
                };
                let (frame, held) = (late(false), late(true));
                println!("{row} us rows, {seed:#x}: stalls and slow steps: Budget::frame {frame:?}; held {held:?}");
                assert!(frame.gave_up >= 20 && frame.torn >= 5, "{row} {seed:#x}: {frame:?}");
                assert_eq!((held.gave_up, held.torn), (0, 0), "{row} {seed:#x}: {held:?}");
                // Late, not stalled: about the frames, the longest gap
                // between them under 100 ms (the 20-30 ms GIFs' frame
                // and a slow one's stall and wait).
                assert!(held.file * 10 >= frame.file * 9, "{row} {seed:#x}: {held:?} vs {frame:?}");
                assert!(held.gap_max_us < 100_000, "{row} {seed:#x}: {held:?}");
            }
        }
    }

    /// A `rate` Formula under a streamed look: not held on the refresh
    /// grid for it (`under_look` leaves it its own grid, 20 ms for Storm
    /// front), so before 1.1.0-tear.1 its stream had what its frame left;
    /// now held, and the look's own frames between with
    /// [`look_room_us`]. Renders of 3-10 ms: none torn or given up, and it
    /// degrades to late frames (a lower rate), never a stall.
    #[test]
    fn a_rate_formula_under_a_streamed_look_is_late_never_torn() {
        for row in LOOK_ROWS {
            for seed in LOOK_SEEDS {
                let rate = |room, held| {
                    look_loop(LookLoop { row, room, held, delays: &[20], work: (3_000, 10_000), stall: (0, 0, 0), step: (0, 1), seed, span_us: 60_000_000 })
                };
                let (old, new) = (rate(false, false), rate(true, true));
                println!("{row} us rows, {seed:#x}: rate 20 ms: before {old:?}; now {new:?}");
                assert_eq!((new.gave_up, new.torn), (0, 0), "{row} {seed:#x}: {new:?}");
                // A frame every 20-25 ms (40-50 fps), the longest gap
                // under 40 ms.
                let fps = u64::from(new.file) * 1_000_000 / u64::from(new.span_us);
                assert!((40..=50).contains(&fps), "{row} {seed:#x}: {fps} fps: {new:?}");
                assert!(new.gap_max_us < 40_000, "{row} {seed:#x}: {new:?}");
            }
        }
    }

    /// Racing the beam: from the second frame each pair is written as it
    /// is drawn, in the panel's order, and what was written makes the
    /// panel the canvas; nothing is left for the blit; the frames are the
    /// ones drawn at once (on the grid's times), and the delay is the
    /// refresh.
    #[test]
    fn a_raced_formula_writes_each_pair_as_it_is_drawn() {
        const ROAD: &str = include_str!("../../opendmd-web/formulas/endless-road.psi");
        const STARS: &str = include_str!("../../opendmd-web/formulas/starfield.psi");
        const GATE: &str = include_str!("../../opendmd-web/formulas/time-gate.psi");
        set_clock(Some(slow_clock));
        set_beam(Some(BeamHooks { begin: beam_begin, start: beam_start, pair: beam_pair, pair_lags: beam_pair, end: beam_end, fits: beam_fits, scan_pos: beam_pos }));
        for (name, src) in psi::sketches::ALL.iter().copied().chain([
            ("Endless road", ROAD),
            ("Starfield", STARS),
            ("Time gate", GATE),
        ]) {
            let mut raced = Fx::parse(&path(src)).unwrap_or_else(|| panic!("{name}"));
            let mut plain = Fx::parse(&path(src)).unwrap();
            let (Fx::Psi(a), Fx::Psi(b)) = (&mut raced, &mut plain);
            a.set_seed(12_345);
            b.set_seed(12_345);
            // (One that never repeats has its own time, `tw`: the frame
            // times it returned, 7.98 ms raced; its bytes are the psi
            // tests'.)
            let forever = a.program().forever();
            let (mut c, mut want) = (Canvas::new(), Canvas::new());
            for k in 0..30u32 {
                let t = plain.delay() * k;
                arm_beam(false);
                plain.frame(t, &mut want);
                want.dirty_mut().clear();
                arm_beam(true);
                TOLD.with(|t| t.borrow_mut().clear());
                let d = raced.frame(t, &mut c);
                assert!(forever || c.as_bytes() == want.as_bytes(), "{name} frame {k}: the bytes");
                if k == 0 {
                    // Not raced: the blit's.
                    assert!(TOLD.with(|t| t.borrow().is_empty()));
                    PANEL.with(|p| p.borrow_mut().copy_from_slice(c.as_bytes()));
                    c.dirty_mut().clear();
                    continue;
                }
                assert_eq!(TOLD.with(|t| t.borrow().clone()), (0..16).collect::<Vec<_>>(), "{name} frame {k}");
                assert_eq!(STARTS.with(|n| n.replace(0)), 1, "{name} frame {k}: started once");
                assert!(c.dirty().is_clean(), "{name} frame {k}: left for the blit");
                assert!(PANEL.with(|p| p.borrow().as_slice() == c.as_bytes()), "{name} frame {k}: the panel");
                assert_eq!(d, Duration::from_micros(7_980 << raced_level(&raced)), "{name} frame {k}");
            }
        }
        a_rate_formula_is_not_raced_and_keeps_its_grid();
        starfields_grid_does_not_depend_on_what_played_before();
        raced_loops_wrap_at_their_length_through_the_engine();
        a_raced_formula_split_carries_its_bottom_rows_a_frame();
        arm_beam(false);
        set_beam(None);
        set_clock(None);
    }

    thread_local! {
        static SPLIT: std::cell::RefCell<crate::scan::SplitRace> = const { std::cell::RefCell::new(crate::scan::SplitRace::new()) };
    }

    /// The panel's side with the halves split (`crate::scan::SplitRace`,
    /// as the firmware's hooks): every refresh carried, the second pass
    /// written at the end at once.
    fn split_start(_est: u32, frames: u32) -> bool {
        STARTS.with(|n| n.set(n.get() + 1));
        let mode = crate::scan::race_split(true, frames, crate::scan::second_room(frames, 1_600, 0, 7_980), 7_980);
        SPLIT.with(|s| s.borrow_mut().begin(mode));
        false
    }

    fn copy_rows(rows: &[usize], bytes: &[u8], dirty: &mut crate::canvas::DirtyMap) {
        PANEL.with(|pn| {
            let mut pn = pn.borrow_mut();
            for &y in rows {
                for (x0, x1) in dirty.row_spans(y) {
                    let r = (y * psi::W + x0) * 3..(y * psi::W + x1) * 3;
                    pn[r.clone()].copy_from_slice(&bytes[r]);
                }
                dirty.clear_row(y);
            }
        });
    }

    fn split_pair(p: usize, bytes: &[u8], dirty: &mut crate::canvas::DirtyMap) {
        TOLD.with(|t| t.borrow_mut().push(p));
        let (k, top) = (p & !psi::BEAM_TOP, p & psi::BEAM_TOP != 0);
        let write = SPLIT.with(|s| {
            let mut s = s.borrow_mut();
            if top { s.top(k, dirty) } else { s.pair(k, dirty) }
        });
        if write {
            copy_rows(&[k, k + psi::H / 2], bytes, dirty);
        }
    }

    fn split_end(bytes: &[u8], dirty: &mut crate::canvas::DirtyMap) -> (i32, u32, bool, bool) {
        SPLIT.with(|s| {
            let mut s = s.borrow_mut();
            if s.second_pass() {
                for k in 0..psi::H / 2 {
                    s.bottoms.give(k, dirty);
                    copy_rows(&[k + psi::H / 2], bytes, dirty);
                }
            }
        });
        (0, 0, false, false)
    }

    /// Racing with the halves a refresh apart (`set_beam_split`): each
    /// pair's top row is told as soon as it is drawn, then the pair; a
    /// frame every refresh leaves the panel's bottom half the frame
    /// before's (the next frame's top rows carry it up), every 2nd the
    /// second pass puts it up; nothing is left for the blit but what still
    /// waits, which the next blit's map takes; the bytes are the frames
    /// drawn at once. (Called by
    /// `a_raced_formula_writes_each_pair_as_it_is_drawn`: the hooks are
    /// the process's.)
    fn a_raced_formula_split_carries_its_bottom_rows_a_frame() {
        const ROAD: &str = include_str!("../../opendmd-web/formulas/endless-road.psi");
        set_clock(Some(slow_clock));
        set_beam(Some(BeamHooks { begin: beam_begin, start: split_start, pair: split_pair, pair_lags: split_pair, end: split_end, fits: beam_fits, scan_pos: beam_pos }));
        set_beam_split(true);
        let half = psi::W * psi::H / 2 * 3;
        for (name, src, carry) in [
            ("Fast sweep", "smooth\nloop 1\ngray(abs(x - phase) < 0.02)", true),
            ("Fast sweep, every 2nd", "loop 1\ngray(abs(x - phase) < 0.02)", false),
            ("Endless road", ROAD, false),
        ] {
            let mut raced = Fx::parse(&path(src)).unwrap_or_else(|| panic!("{name}"));
            let mut plain = Fx::parse(&path(src)).unwrap();
            let (Fx::Psi(a), Fx::Psi(b)) = (&mut raced, &mut plain);
            a.set_seed(12_345);
            b.set_seed(12_345);
            // (One that never repeats: its own time; its bytes are the
            // psi tests'.)
            let forever = a.program().forever();
            let (mut c, mut want) = (Canvas::new(), Canvas::new());
            let mut before = Vec::new();
            SPLIT.with(|s| *s.borrow_mut() = crate::scan::SplitRace::new());
            for k in 0..20u32 {
                let t = plain.delay() * k;
                arm_beam(false);
                plain.frame(t, &mut want);
                want.dirty_mut().clear();
                arm_beam(true);
                TOLD.with(|t| t.borrow_mut().clear());
                raced.frame(t, &mut c);
                assert!(forever || c.as_bytes() == want.as_bytes(), "{name} frame {k}: the bytes");
                if k == 0 {
                    PANEL.with(|p| p.borrow_mut().copy_from_slice(c.as_bytes()));
                    c.dirty_mut().clear();
                    before = c.as_bytes().to_vec();
                    continue;
                }
                let told: Vec<usize> = (0..16).flat_map(|p| [psi::BEAM_TOP | p, p]).collect();
                assert_eq!(TOLD.with(|t| t.borrow().clone()), told, "{name} frame {k}: the rows told");
                assert!(c.dirty().is_clean(), "{name} frame {k}: left for the blit");
                let carried = SPLIT.with(|s| s.borrow().mode()) == crate::scan::Split::Carry;
                assert_eq!(carried, carry, "{name} frame {k}: carried");
                PANEL.with(|p| {
                    let p = p.borrow();
                    assert!(p[..half] == c.as_bytes()[..half], "{name} frame {k}: the top half");
                    let bottom = if carried { &before[half..] } else { &c.as_bytes()[half..] };
                    assert!(p[half..] == *bottom, "{name} frame {k}: the bottom half");
                });
                before = c.as_bytes().to_vec();
            }
            // Stopped: what still waits goes to the next blit's map.
            SPLIT.with(|s| s.borrow_mut().bottoms.give_all(c.dirty_mut()));
            let (bytes, dirty) = c.bytes_and_dirty_mut();
            copy_rows(&(0..psi::H).collect::<Vec<_>>(), bytes, dirty);
            assert!(PANEL.with(|p| p.borrow().as_slice() == c.as_bytes()), "{name}: the panel after the stop");
        }
        set_beam_split(false);
    }

    fn raced_level(fx: &Fx) -> u32 {
        let _ = fx;
        u32::from(stats().1 > 12)
    }

    thread_local! {
        static COLD: std::cell::Cell<u32> = const { std::cell::Cell::new(0) };
    }

    /// The panel's end of a raced frame whose first frames after an open
    /// come in late (cold caches): `COLD` of them.
    fn beam_end_cold(_: &[u8], _: &mut crate::canvas::DirtyMap) -> (i32, u32, bool, bool) {
        let late = COLD.with(|c| {
            let n = c.get();
            c.set(n.saturating_sub(1));
            n > 0
        });
        (0, 0, late, false)
    }

    /// Starfield (100 fps) plays every refresh whether it opens fresh or is
    /// played over Glitter or Old photo (a retune), even when its first
    /// raced frames run late from cold caches. (They counted: two of them
    /// held it to every 2nd refresh for a minute — a test board after a reboot
    /// and over Glitter, not over Old photo.)
    /// (Called from `a_raced_formula_writes_each_pair_as_it_is_drawn`: the
    /// hooks are the process's.)
    fn starfields_grid_does_not_depend_on_what_played_before() {
        const STARS: &str = include_str!("../../opendmd-web/formulas/starfield.psi");
        const GLITTER: &str = include_str!("../../opendmd-web/formulas/glitter.psi");
        const PHOTO: &str = include_str!("../../opendmd-web/formulas/old-photo.psi");
        set_beam(Some(BeamHooks { begin: beam_begin, start: beam_start, pair: beam_pair, pair_lags: beam_pair, end: beam_end_cold, fits: beam_fits, scan_pos: beam_pos }));
        let run = |fx: &mut Fx, from: u32| -> Vec<Duration> {
            let mut c = Canvas::new();
            arm_beam(true);
            (from..from + 60)
                .map(|k| {
                    TOLD.with(|t| t.borrow_mut().clear());
                    STARTS.with(|n| n.set(0));
                    fx.frame(Duration::from_millis(u64::from(k) * 8), &mut c)
                })
                .collect()
        };
        let mut grids = Vec::new();
        for before in [None, Some(GLITTER), Some(PHOTO)] {
            let mut fx = Fx::parse(&path(before.unwrap_or(STARS))).unwrap();
            let mut from = 0;
            if before.is_some() {
                run(&mut fx, 0);
                from = 60;
                let Fx::Psi(b) = &mut fx;
                b.retune_from(&super::path(STARS, "")[Q..], Retune::Play).unwrap();
            }
            COLD.with(|c| c.set(3));
            run(&mut fx, from);
            // Then two late frames well after its grace, a frame apart
            // (a stall from outside: Starfield is far under its budget).
            COLD.with(|c| c.set(2));
            let d = run(&mut fx, from + 60);
            grids.push(*d.last().unwrap());
        }
        assert_eq!(grids, [Duration::from_micros(7_980); 3], "fresh, over Glitter, over Old photo");
        COLD.with(|c| c.set(0));
        set_beam(Some(BeamHooks { begin: beam_begin, start: beam_start, pair: beam_pair, pair_lags: beam_pair, end: beam_end, fits: beam_fits, scan_pos: beam_pos }));
    }

    /// A `rate` formula with the beam's hooks armed is not raced: its
    /// frames go up whole through the blit on its own grid (Storm front's
    /// 20 ms), as without the hooks. (Raced, beam-on held it to 16 or 32
    /// ms frames on the refresh grid and its starts slipped: a test board's
    /// 213 misses a minute.)
    /// (Called from `a_raced_formula_writes_each_pair_as_it_is_drawn`, with
    /// its clock and hooks: they are the process's, so one test.)
    fn a_rate_formula_is_not_raced_and_keeps_its_grid() {
        const STORM: &str = include_str!("../../opendmd-web/formulas/storm-front.psi");
        let mut raced = Fx::parse(&path(STORM)).unwrap();
        let mut plain = Fx::parse(&path(STORM)).unwrap();
        let (Fx::Psi(a), Fx::Psi(b)) = (&mut raced, &mut plain);
        assert!(a.program().rate().is_some());
        a.set_seed(7);
        b.set_seed(7);
        let (mut c, mut want) = (Canvas::new(), Canvas::new());
        for k in 0..30u32 {
            let t = plain.delay() * k;
            arm_beam(false);
            let dw = plain.frame(t, &mut want);
            arm_beam(true);
            TOLD.with(|t| t.borrow_mut().clear());
            let d = raced.frame(t, &mut c);
            assert!(TOLD.with(|t| t.borrow().is_empty()), "frame {k}: raced");
            assert_eq!(STARTS.with(|n| n.replace(0)), 0, "frame {k}: started");
            assert_eq!(c.as_bytes(), want.as_bytes(), "frame {k}: the bytes");
            assert!(k == 0 || !c.dirty().is_clean(), "frame {k}: nothing left for the blit");
            assert_eq!((d, dw), (Duration::from_millis(20), Duration::from_millis(20)), "frame {k}: its grid");
            c.dirty_mut().clear();
            want.dirty_mut().clear();
        }
    }

    /// A Formula played as an effect marks every pixel its frame changed
    /// (what the canvas held before is what the panel shows, but for the
    /// map), and a frame that changes little marks little.
    #[test]
    fn a_formula_marks_what_its_frame_changed() {
        const STARS: &str = include_str!("../../opendmd-web/formulas/starfield.psi");
        const ROAD: &str = include_str!("../../opendmd-web/formulas/endless-road.psi");
        const CLOCK: &str = include_str!("../../opendmd-web/formulas/big-clock.psi");
        const GLITTER: &str = include_str!("../../opendmd-web/formulas/glitter.psi");
        let mut few = 0;
        for (name, src) in psi::sketches::ALL.iter().copied().chain([
            ("Starfield", STARS),
            ("Endless road", ROAD),
            ("Big clock", CLOCK),
            ("Glitter", GLITTER),
        ]) {
            let mut fx = Fx::parse(&path(src)).unwrap_or_else(|| panic!("{name}"));
            let mut c = Canvas::new();
            let delay = fx.delay();
            let mut marked = 0;
            for k in 0..24u32 {
                let before = c.as_bytes().to_vec();
                c.dirty_mut().clear();
                fx.frame(delay * k, &mut c);
                let now = c.as_bytes();
                for y in 0..psi::H {
                    for x in 0..psi::W {
                        let o = (y * psi::W + x) * 3;
                        if before[o..o + 3] != now[o..o + 3] {
                            assert!(
                                c.dirty().is_dirty(x, y),
                                "{name} frame {k}: ({x}, {y}) not marked"
                            );
                        }
                    }
                }
                marked += c.dirty().count();
            }
            if marked < 24 * 4096 / 2 {
                few += 1;
            }
            eprintln!("{name}: {} px marked a frame", marked / 24);
        }
        assert!(few >= 3, "only {few} formulas marked under half the panel");
    }

    /// A `rate` formula plays with its slow layers held: every frame the
    /// bytes drawn from nothing, what changed marked, frames skipped too.
    #[test]
    fn a_rate_formula_plays_its_slow_layers_held() {
        let src = "loop 2\nlayer rate 4 { hsv(x + t/3, 1, frac(y + t)) }\nlayer add { gray(px == floor(t*60) % 128) }";
        let mut fx = PsiFx::from_query(&path(src)[Q..]).unwrap();
        let mut c = Canvas::new();
        let mut ms = 0u64;
        for k in 0..60u64 {
            ms += 20 * (1 + u64::from(k % 13 == 5) * 3);
            let before = c.as_bytes().to_vec();
            c.dirty_mut().clear();
            fx.frame(Duration::from_millis(ms), &mut c);
            assert!(fx.held.is_some(), "frame {k}: no held picture");
            let mut want = vec![0u8; psi::W * psi::H * 3];
            psi::render_rows::<LANES>(&fx.prog, &mut psi::Scratch::new(), &fx.inputs, &tables(), None, u32::MAX, &mut want);
            assert_eq!(c.as_bytes(), &want[..], "frame {k} at {ms} ms");
            for y in 0..psi::H {
                for x in 0..psi::W {
                    let o = (y * psi::W + x) * 3;
                    if before[o..o + 3] != want[o..o + 3] {
                        assert!(c.dirty().is_dirty(x, y), "frame {k}: ({x}, {y}) not marked");
                    }
                }
            }
        }
    }

    /// A raced trial frame is timed less its waits for the scan.
    #[test]
    fn a_raced_trial_frame_is_timed_without_its_waits() {
        assert_eq!(raced_trial_us(3_000, 1_200), 1_800);
        assert_eq!(raced_trial_us(3_000, 0), 3_000);
        assert_eq!(raced_trial_us(1_000, 1_500), 1, "never 0 (0 is no trial frame)");
    }

    /// [`LateWatch`] over `frames` raced kernel frames at 125 Hz, the
    /// first `quiet` of them never late, then a late frame with
    /// probability `per_million` / 1e6, its start `err` µs after its aim
    /// (`err_of` from a random draw), each followed by `run - 1` more (one
    /// stall's catch-up). The frame it dropped at, if, and its counts.
    #[allow(clippy::too_many_arguments)]
    fn watch_from(kernel_us: u32, vm_us: u32, quiet: u32, frames: u32, per_million: u32, run: u32, seed: u64, err_of: fn(u32) -> i32) -> (Option<u32>, WatchCounts) {
        let mut w = LateWatch::new(kernel_us, vm_us);
        let mut x = seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1;
        let mut rnd = || {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            (x >> 32) as u32
        };
        let mut left = 0;
        for n in 1..=frames {
            let r = rnd();
            if n > quiet && left == 0 && r % 1_000_000 < per_million {
                left = run;
            }
            let late = left > 0;
            left = left.saturating_sub(1);
            let err = if late { err_of(rnd()) } else { -((rnd() % 400) as i32) };
            if w.raced(true, late, err, 7_984) {
                return (Some(n), w.counts());
            }
        }
        (None, w.counts())
    }

    fn watch(kernel_us: u32, vm_us: u32, frames: u32, per_million: u32, run: u32, seed: u64, err_of: fn(u32) -> i32) -> Option<u32> {
        watch_from(kernel_us, vm_us, 0, frames, per_million, run, seed, err_of).0
    }

    /// Starts late by a little: past a light kernel's late side (~540 µs)
    /// but inside the VM's (~725), up to a few hundred µs past it.
    fn near(r: u32) -> i32 {
        540 + (r % 600) as i32
    }

    /// ~65 s at 125 fps.
    const F: u32 = 8_192;

    /// The rig's f1.6 at 125 Hz (2026-12-03): the kernel kept by the
    /// in-play check (1,379 against 1,504 µs) and late 8 times in 5,020
    /// frames, its starts just past its narrower window, while the VM is
    /// late ~1 in 5,000: the watch drops the kernel (~93 % of runs within
    /// ~65 s at that rate, the lowest seen; every run at the sweeps' 3-8
    /// in 1,000), and a kernel late as rarely as the VM is kept.
    #[test]
    fn a_kernel_late_more_often_than_the_vm_is_dropped_in_play() {
        let missed = (1..=200).filter(|&seed| watch(1_379, 1_504, F, 1_600, 1, seed, near).is_none()).count();
        assert!(missed <= 25, "the rig's rate (1.6 in 1,000) dropped in all but {missed} of 200");
        for seed in 1..=200 {
            assert!(watch(1_379, 1_504, F, 3_300, 1, seed, near).is_some(), "the sweeps' 25 in 7,500");
        }
        let kept = (1..=200).filter(|&seed| watch(1_379, 1_504, F, 200, 1, seed, near).is_none()).count();
        assert!(kept >= 198, "late as rarely as the VM (1 in 5,000): kept {kept} of 200");
        let kept = (1..=200).filter(|&seed| watch(1_379, 1_504, F, 500, 1, seed, near).is_none()).count();
        assert!(kept >= 180, "late 1 in 2,000 (half the line): kept {kept} of 200");
        let kept = (1..=200).filter(|&seed| watch(1_379, 1_504, F, 0, 1, seed, near).is_none()).count();
        assert_eq!(kept, 200, "never late: kept");
    }

    /// The spare's "B one bar" (2026-12-03, run 1): kept by the check,
    /// then 12 late frames and 18 late starts in 10,773 (~1.7 frames in
    /// 1,000 late or started late) and still on after 86 s. Watched for as
    /// long as the kernel draws: dropped however late in the play its
    /// late frames come (none in its first 65 s, then the spare's rate),
    /// and at the spare's rate within its 86 s in ~97 % of runs, all within
    /// 4 minutes; a kernel as clean as the VM played for 13 minutes
    /// (100,000 frames) is kept in ~98 % (a drop then costs no frame
    /// rate: the same-hold guard).
    #[test]
    fn a_kernel_late_after_a_minute_is_dropped_too() {
        for seed in 1..=100 {
            let (at, _) = watch_from(1_379, 1_504, F, 3 * F, 1_700, 1, seed, near);
            assert!(at.is_some_and(|n| n > F), "late only after the first 65 s: dropped later");
        }
        let in_86_s = (1..=200).filter(|&seed| watch(1_379, 1_504, 10_773, 1_700, 1, seed, near).is_some()).count();
        assert!(in_86_s >= 180, "the spare's rate: dropped within 86 s in {in_86_s} of 200");
        let in_4_min = (1..=200).filter(|&seed| watch(1_379, 1_504, 30_000, 1_700, 1, seed, near).is_some()).count();
        assert!(in_4_min >= 196, "within 4 minutes in {in_4_min} of 200");
        let kept = (1..=100).filter(|&seed| watch(1_379, 1_504, 100_000, 200, 1, seed, near).is_none()).count();
        assert!(kept >= 96, "as clean as the VM for 13 minutes: kept {kept} of 100");
    }

    /// Late frames from outside the Formula never drop its kernel: a
    /// stall past any window (a flash write: the start late by more than
    /// [`crate::scan::BEAM_LATE_ROOM_US`]), a pair late in a frame started
    /// on time (a stall inside the rows), however often, over 4 minutes;
    /// one stall's run of late frames counted at most once (bursts of 5,
    /// 1 in 1,000 frames, their starts mostly past any window). The counts
    /// say why each was not counted.
    #[test]
    fn late_frames_from_outside_keep_the_kernel() {
        for seed in 1..=30 {
            let (at, c) = watch_from(1_379, 1_504, 0, 30_000, 20_000, 1, seed, |r| 1_501 + (r % 30_000) as i32);
            assert_eq!(at, None, "long stalls");
            assert!(c.long > 300 && c.counted == 0 && c.inside == 0 && c.watched == 30_000, "{c:?}");
            let (at, c) = watch_from(1_379, 1_504, 0, 30_000, 20_000, 1, seed, |r| -((r % 800) as i32));
            assert_eq!(at, None, "late inside the rows");
            assert!(c.inside > 300 && c.counted == 0 && c.long == 0, "{c:?}");
            let (at, c) = watch_from(1_379, 1_504, 0, 30_000, 1_000, 5, seed, |r| if r % 5 == 0 { near(r) } else { 1_501 + (r % 30_000) as i32 });
            assert_eq!(at, None, "bursts");
            assert!(c.run >= 4 * (c.counted + c.long + c.inside) - 4 && c.run > 0, "{c:?}");
        }
    }

    /// The counts, frame by frame: watched (the kernel's frames only),
    /// counted, and not counted as `long`, `inside` or `run`.
    #[test]
    fn the_late_watch_counts_why() {
        let mut w = LateWatch::new(1_379, 1_504);
        assert!(!w.raced(false, true, 600, 7_984), "the VM's frame");
        for (late, err) in [(false, -50), (true, 600), (true, 700), (false, 0), (true, 1_501), (false, 0), (true, 0), (false, 10), (true, 1_500)] {
            assert!(!w.raced(true, late, err, 7_984));
        }
        assert_eq!(w.counts(), WatchCounts { watched: 9, counted: 2, long: 1, inside: 1, run: 1 });
    }

    /// The kernel stays whatever its late frames when the VM's frames
    /// would hold the Formula to more refreshes (f4.5 at 125 Hz: the
    /// kernel 5,500 µs a frame, every refresh, the VM 7,124, every 2nd):
    /// never a lower frame rate. Frames the VM drew (handed over) are not
    /// counted; it is off until the check keeps a kernel, and after it
    /// dropped one (once).
    #[test]
    fn the_late_watch_never_costs_frame_rate_and_drops_once() {
        for seed in 1..=20 {
            assert_eq!(watch(5_500, 7_124, 4 * F, 5_000, 1, seed, near), None, "f4.5");
            assert!(watch(5_500, 5_900, F, 5_000, 1, seed, near).is_some(), "the same hold: dropped");
        }
        let mut w = LateWatch::new(1_379, 1_504);
        for _ in 0..100 {
            assert!(!w.raced(false, true, 600, 7_984), "the VM's frames");
        }
        assert_eq!(w.counts(), WatchCounts::default());
        let mut off = LateWatch::default();
        assert!(!off.on());
        for _ in 0..2_000 {
            assert!(!off.raced(true, true, 600, 7_984), "no check kept a kernel");
            assert!(!off.raced(true, false, 0, 7_984));
        }
        let mut drops = 0;
        for n in 0..20_000 {
            drops += u32::from(w.raced(true, n % 100 == 0, 600, 7_984));
            drops += u32::from(w.raced(true, false, 0, 7_984));
        }
        assert_eq!(drops, 1);
        assert!(!w.on());
    }

    /// Tripwire for the device's wiring (`jit::Jit`, built for the ESP32
    /// only): the check's `Keep` starts the watch, every raced frame not
    /// a trial's is told to it (late, or started late: `hitch`) with
    /// whether the kernel drew it, the status's counts are kept and reset
    /// with a new kernel, and its drop goes in the per-boot table with its
    /// sentence.
    #[test]
    fn the_late_watch_is_wired_to_the_kernel() {
        let all = std::fs::read_to_string(std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("src/fx_psi.rs")).unwrap();
        // (The code, not these tests' own strings.)
        let src = &all[..all.rfind("#[cfg(test)]\nmod tests {").unwrap()];
        let keep = src.find("InPlay(InPlayVerdict::Keep").unwrap();
        let gave_up = src.find("InPlay(InPlayVerdict::GaveUp)").unwrap();
        assert!(src[keep..gave_up].contains("self.watch = LateWatch::new(kernel_us, vm_us);"), "Keep starts the watch");
        assert!(src.contains("self.jit.raced(0, self.trial_kernel, late || hitch, err, cycle);"), "raced frames told");
        assert!(src.contains("if hooks.is_some() {\n            self.trial_kernel = drawn;"), "who drew each raced frame");
        let raced = src.find("pub(super) fn raced(").unwrap();
        assert!(src[raced..raced + 800].contains("set_jit_watch(c);"), "the status's counts");
        let built = src.find("set_jit_figures(which, 0, [0; 2]);").unwrap();
        assert!(src[built..built + 200].contains("set_jit_watch(super::WatchCounts::default());"), "reset with a new kernel");
        let drop = src.find("fn late_drop(").unwrap();
        let body = &src[drop..drop + 900];
        assert!(body.contains("super::dropped_add(self.key);") && body.contains("Some(LATE_IN_PLAY)") && body.contains("self.kernel = None;"));
    }

    /// Plays the in-play check: the VM's frames at `vm_us`, the kernel's at
    /// `kernel_us`, each engine's first [`IN_PLAY_SKIP`] at `cold_us`; the
    /// verdict and the frames it took.
    fn in_play(vm_us: u32, kernel_us: u32, cold_us: u32) -> (InPlayVerdict, u32) {
        let mut p = InPlay::default();
        let mut seen = [0u8; 2];
        for n in 1..=1_000u32 {
            let k = p.kernel_next();
            let i = usize::from(!k);
            seen[i] += 1;
            let us = if seen[i] <= IN_PLAY_SKIP { cold_us } else if k { kernel_us } else { vm_us };
            if let Some(v) = p.timed(k, us) {
                return (v, n);
            }
        }
        panic!("no verdict");
    }

    #[test]
    fn the_in_play_check_keeps_a_kernel_only_a_twentieth_faster() {
        assert!(kernel_holds(950, 1_000));
        assert!(!kernel_holds(951, 1_000));
        assert!(!kernel_holds(1_000, 1_000));
        assert!(!kernel_holds(u32::MAX, u32::MAX));
        // The rig's f4.5 (2026-12-01): the kernel ~4,250 µs, the VM ~6,125.
        let (v, n) = in_play(6_125, 4_250, 9_000);
        assert_eq!(v, InPlayVerdict::Keep { kernel_us: 4_250, vm_us: 6_125 });
        assert_eq!(n, u32::from(2 * IN_PLAY_SKIP + IN_PLAY_VM + IN_PLAY_KERNEL), "decided once, at the last kernel frame");
        // f1.6 at 50 fps, every build: the kernel slower in play.
        for k in [1_482, 1_625, 1_850, 2_253] {
            assert!(matches!(in_play(1_410, k, 5_000).0, InPlayVerdict::Drop { .. }), "f1.6's kernel at {k} µs");
        }
        // Blue/red at the line: 5 % under holds, a hair over does not.
        assert!(matches!(in_play(2_000, 1_900, 0).0, InPlayVerdict::Keep { .. }));
        assert!(matches!(in_play(2_000, 1_901, 0).0, InPlayVerdict::Drop { .. }));
    }

    #[test]
    fn the_in_play_check_does_not_count_its_cold_frames_or_the_wrong_engine() {
        // The skipped frames' cost never reaches the means, however large.
        let (v, _) = in_play(2_000, 1_000, u32::MAX);
        assert_eq!(v, InPlayVerdict::Keep { kernel_us: 1_000, vm_us: 2_000 });
        // The VM's frames come first; a kernel frame then (or a VM frame in
        // the kernel's part: its inputs out of range) is not counted.
        let mut p = InPlay::default();
        assert!(!p.kernel_next());
        assert_eq!(p.timed(true, 1), None);
        assert_eq!(p.n, [0; 2], "a kernel frame in the VM's part: nothing counted");
        for _ in 0..IN_PLAY_SKIP + IN_PLAY_VM {
            assert_eq!(p.timed(false, 1_000), None);
        }
        assert!(p.kernel_next());
        let before = p;
        assert_eq!(p.timed(false, 1), None);
        assert_eq!((p.n, p.kernel, p.vm), (before.n, before.kernel, before.vm), "a VM frame in the kernel's part: nothing counted");
    }

    #[test]
    fn one_stalled_frame_does_not_drop_a_kernel() {
        // A light kernel 6 % under the VM; one of its 64 frames a 30 ms stall.
        let mut p = InPlay::default();
        let mut v = None;
        let mut n = 0u32;
        while v.is_none() {
            let k = p.kernel_next();
            n += 1;
            let us = if !k { 1_000 } else if n == 40 { 30_000 } else { 940 };
            v = p.timed(k, us);
        }
        assert_eq!(v, Some(InPlayVerdict::Keep { kernel_us: 940, vm_us: 1_000 }));
    }

    /// A trial and an in-play check, frame by frame: `raced(n)` says
    /// whether frame `n` races; the kernel's frames take `k` µs, the VM's
    /// `v`. The events, and the frames to the last.
    fn play(c: &mut Choice, can_race: bool, raced: impl Fn(u32) -> bool, k: u32, v: u32, frames: u32) -> Vec<(u32, ChoiceEvent)> {
        let mut out = Vec::new();
        for n in 0..frames {
            let r = raced(n);
            let kernel = c.kernel_draws(r);
            if let Some(e) = c.timed(kernel, if kernel { k } else { v }, r, can_race) {
                out.push((n, e));
            }
        }
        out
    }

    #[test]
    fn a_trial_drawn_whole_in_a_transition_still_gets_its_check_in_play() {
        // The play's first 30 frames whole (its transition in), then raced:
        // the trial (whole) gives f1.6-smooth the kernel, the faster by 3 %
        // (the rig, 2026-12-01: 1,050 against 1,080); the raced frames then
        // check it, VM first, and drop it: 3 % is not 5 %.
        let mut c = Choice::default();
        let ev = play(&mut c, true, |n| n >= 30, 1_625, 1_410, 400);
        assert_eq!(ev, vec![(7, ChoiceEvent::TrialVm { kernel_us: 1_625, vm_us: 1_410 })], "slower whole: the VM, at once");
        let mut c = Choice::default();
        let ev = play(&mut c, true, |n| n >= 30, 1_050, 1_080, 400);
        let kinds: Vec<_> = ev.iter().map(|(n, e)| (*n, *e)).collect();
        assert_eq!(kinds[0], (7, ChoiceEvent::TrialKernel { kernel_us: 1_050, vm_us: 1_080, checking: true }), "the trial whole: the faster");
        assert_eq!(kinds[1], (30, ChoiceEvent::InPlayVm), "the first raced frame: the check's VM frames");
        assert_eq!(kinds[2].1, ChoiceEvent::InPlayKernel);
        assert_eq!(kinds[3].1, ChoiceEvent::InPlay(InPlayVerdict::Drop { kernel_us: 1_050, vm_us: 1_080 }), "3 % is not 5 %");
        assert_eq!(kinds.len(), 4);
        assert!(!c.timing() && c.kernel_draws(true), "decided: nothing timed after");
    }

    #[test]
    fn whole_frames_in_the_check_are_the_kernels_and_not_counted() {
        let mut c = Choice::default();
        // Raced from the start: the trial raced, f4.5's kernel a third faster.
        let ev = play(&mut c, true, |_| true, 4_250, 6_125, 8);
        assert_eq!(ev, vec![(7, ChoiceEvent::TrialKernel { kernel_us: 4_250, vm_us: 6_125, checking: true })]);
        // Into the check's VM frames, then the beam disarmed (a look on):
        // the kernel draws the whole frames, the check waits.
        play(&mut c, true, |_| true, 4_250, 6_125, 10);
        assert!(!c.kernel_draws(true) && c.kernel_draws(false));
        let before = c.clone();
        assert_eq!(play(&mut c, true, |_| false, 4_250, 6_125, 1_000), vec![]);
        assert_eq!(c, before, "1,000 frames drawn whole: nothing counted, nothing decided");
        // Racing again: the check goes on and keeps it.
        let ev = play(&mut c, true, |_| true, 4_250, 6_125, 200);
        assert_eq!(ev.last().unwrap().1, ChoiceEvent::InPlay(InPlayVerdict::Keep { kernel_us: 4_250, vm_us: 6_125 }));
    }

    #[test]
    fn a_trial_straddling_the_transitions_end_starts_again_raced() {
        // Three whole frames (the kernel's fast, the VM's slow), then raced
        // ones: the bests are the raced frames' alone, under the 10 % rule.
        let mut c = Choice::default();
        let mut ev = Vec::new();
        for n in 0..20u32 {
            let r = n >= 3;
            let k = c.kernel_draws(r);
            let us = match (r, k) {
                (false, true) => 500,
                (false, false) => 5_000,
                (true, true) => 1_000,
                (true, false) => 1_050,
            };
            if let Some(e) = c.timed(k, us, r, true) {
                ev.push((n, e));
            }
        }
        assert_eq!(ev[0], (10, ChoiceEvent::TrialKernel { kernel_us: 1_000, vm_us: 1_050, checking: true }), "{ev:?}");
    }

    #[test]
    fn the_faster_in_the_trial_goes_on_to_the_check_in_play() {
        // f3-smooth on the rig (hot4): a raced trial of 3,953 against 4,253
        // (7 %) was refused under a tenth; the kernel draws it in ~2,700.
        let mut c = Choice::default();
        let ev = play(&mut c, true, |_| true, 3_953, 4_253, 8);
        assert_eq!(ev, vec![(7, ChoiceEvent::TrialKernel { kernel_us: 3_953, vm_us: 4_253, checking: true })]);
        assert!(c.checking());
        let mut c = Choice::default();
        let ev = play(&mut c, true, |_| true, 1_075, 1_075, 8);
        assert_eq!(ev, vec![(7, ChoiceEvent::TrialVm { kernel_us: 1_075, vm_us: 1_075 })], "a tie: the VM");
    }

    #[test]
    fn the_checks_vm_frames_are_held_for_the_vm() {
        let mut c = Choice::default();
        assert_eq!(c.vm_hint(), None);
        play(&mut c, true, |_| true, 4_250, 6_125, 8);
        assert_eq!(c.vm_hint(), Some(6_125), "the check's VM frames to come: the trial's VM");
        play(&mut c, true, |_| true, 4_250, 7_200, 3);
        assert_eq!(c.vm_hint(), Some(7_200), "then the last VM frame's, if more");
        play(&mut c, true, |_| true, 4_250, 7_200, 20);
        assert_eq!(c.vm_hint(), None, "the kernel's frames: the governor's hold");
        // f4.5 at 125 Hz: held 2 by the kernel (budget 7,980); the VM's
        // 7,200 µs fits it. At 250 Hz (3,990 µs refreshes) held 2 it needs 4.
        assert_eq!(hold_for(2, 7_980, 7_200), 2);
        assert_eq!(hold_for(2, 3_990, 7_200), 4);
        assert_eq!(hold_for(1, 7_980, 7_200), 2, "every refresh: 6,480 µs; two: 7,980");
        assert_eq!(hold_for(1, 7_980, u32::MAX), 64, "never past 64");
    }

    #[test]
    fn a_formula_that_cannot_race_keeps_its_trials_verdict() {
        // A `rate` Formula, a look: drawn whole, no check in play.
        let mut c = Choice::default();
        let ev = play(&mut c, false, |_| false, 1_050, 1_080, 8);
        assert_eq!(ev, vec![(7, ChoiceEvent::TrialKernel { kernel_us: 1_050, vm_us: 1_080, checking: false })]);
        assert!(!c.timing() && !c.checking() && c.kernel_draws(true));
    }

    #[test]
    fn the_governor_learns_only_from_the_frames_kept() {
        assert!(Choice::governs(false, false), "nothing timed: the VM's frames as ever");
        assert!(Choice::governs(true, true), "the kernel's trial and check frames");
        assert!(!Choice::governs(true, false), "the VM's frames drawn to compare");
    }

    #[test]
    fn a_check_whose_kernel_never_draws_gives_up() {
        // The VM's frames counted, then every kernel frame handed to the VM.
        let mut p = InPlay::default();
        let mut v = None;
        let mut n = 0u32;
        while v.is_none() && n < 10_000 {
            v = p.timed(false, 1_000);
            n += 1;
        }
        assert_eq!(v, Some(InPlayVerdict::GaveUp));
        assert_eq!(n, u32::from(IN_PLAY_GIVE_UP) + 1, "bounded");
    }

    #[test]
    fn a_dropped_kernel_is_remembered_by_the_formulas_bytes() {
        let mut d = Dropped::new();
        let (a, b) = (jit_key(b"loop 1\ngray(x)"), jit_key(b"loop 1\ngray(y)"));
        assert_ne!(a, b, "another file, another key");
        assert_ne!(jit_key(b""), 0, "never 0");
        assert!(!d.has(a));
        d.add(a);
        assert!(d.has(a) && !d.has(b));
        d.add(a);
        d.add(0);
        assert!(!d.has(0), "0 is never kept");
        // Bounded: the oldest forgotten first.
        for k in 0..8u64 {
            d.add(jit_key(&k.to_le_bytes()));
        }
        assert!(!d.has(a), "eight more: the first forgotten");
        assert!(d.has(jit_key(&7u64.to_le_bytes())));
    }

    /// A Formula that changes every pixel stops being compared after
    /// `FULL_RUN` frames (marks all, checked again every `RECHECK`th), and
    /// one that changes little is always compared.
    #[test]
    fn a_formula_that_changes_everything_is_not_compared() {
        let mut fx = Fx::parse(&path("loop 1\nrgb(frac(t*7 + x), frac(y - t*3), 0.5)")).unwrap();
        let mut c = Canvas::new();
        let mut counts = Vec::new();
        for k in 0..80u32 {
            c.dirty_mut().clear();
            fx.frame(Duration::from_millis(u64::from(k) * 20), &mut c);
            counts.push(c.dirty().count());
        }
        assert!(counts.iter().all(|&n| n == 4096), "{counts:?}");
        let Fx::Psi(p) = &fx;
        assert!(p.full >= FULL_RUN && p.uncompared < RECHECK);
        // A still one: every frame compared, nothing marked after the first.
        let mut fx = Fx::parse(&path("gray(x)")).unwrap();
        fx.frame(Duration::ZERO, &mut c);
        for k in 1..40u32 {
            c.dirty_mut().clear();
            fx.frame(Duration::from_millis(u64::from(k) * 20), &mut c);
            assert!(c.dirty().is_clean(), "frame {k}");
        }
    }

    #[test]
    fn a_formula_plays_as_an_effect() {
        for (name, src) in psi::sketches::ALL {
            let mut fx = Fx::parse(&path(src)).unwrap_or_else(|| panic!("{name}"));
            assert_eq!(fx.name(), "psi");
            let prog = psi::compile(src).unwrap();
            assert_eq!(fx.loop_frames(), prog.loop_ms() / 20);
            let mut c = Canvas::new();
            // Frame 7 at 50 fps: t = 140 ms; no wall clock in tests.
            fx.frame(Duration::from_millis(140), &mut c);
            let mut want = vec![0u8; psi::W * psi::H * 3];
            let mut s = psi::Scratch::<128>::new();
            let inputs = psi::Inputs {
                t: psi::Inputs::at_ms(140),
                ..Default::default()
            };
            psi::render(&prog, &mut s, &inputs, &psi::OWN, &mut want);
            assert!(c.as_bytes() == want.as_slice(), "{name}");
        }
    }

    #[test]
    fn options_and_errors() {
        let p = super::path("rgb(a, b, c)", "a=0.5&b=1&c=.25&fps=100");
        let Some(Fx::Psi(fx)) = Fx::parse(&p) else {
            panic!("{p}")
        };
        assert_eq!(fx.inputs.a, 1 << 15);
        assert_eq!(fx.inputs.b, 1 << 16);
        assert_eq!(fx.inputs.c, 1 << 14);
        assert_eq!(fx.delay(), Duration::from_millis(10));
        assert!(Fx::parse(&path("gray(tme)")).is_none());
        assert!(Fx::parse("@formula").is_none());
        assert!(Fx::parse("@fx:psi?src=gray(x)").is_none());
        assert!(Fx::parse(&path("loop 2\ngray(x)")).is_some());
        assert_eq!(
            PsiFx::from_query("src=gray(tme)").unwrap_err().msg,
            psi::psb::NOT_PSB
        );
        // A clone is equal and renders the same.
        let a = Fx::parse(&path(psi::sketches::PLASMA)).unwrap();
        assert_eq!(a.delay(), Duration::from_millis(20), "50 fps by default");
        assert_eq!(a.clone(), a);
    }

    #[test]
    fn the_formulas_fps_line_sets_its_grid_and_the_path_wins() {
        let delay = |src: &str, opts: &str| {
            let Some(Fx::Psi(fx)) = Fx::parse(&super::path(src, opts)) else {
                panic!("{src}")
            };
            (fx.delay(), fx.loop_time())
        };
        const F: &str = "fps 100\nloop 2\nhsv(x + t/2, 1, 1)";
        let ms = Duration::from_millis;
        assert_eq!(delay(F, ""), (ms(10), ms(2000)), "`fps 100`: a 10 ms grid");
        assert_eq!(delay(F, "a=0.5"), (ms(10), ms(2000)));
        assert_eq!(delay(F, "fps=50").0, ms(20), "the path's `fps=` wins");
        assert_eq!(delay(F, "fps=25").0, ms(40));
        assert_eq!(delay("fps 25\ngray(x)", "").0, ms(40));
        assert_eq!(delay("fps 50\ngray(x)", "fps=100").0, ms(10));
        // A frame on the 10 ms grid is the VM's frame at that time.
        let Some(Fx::Psi(mut fx)) = Fx::parse(&super::path(F, "")) else {
            panic!()
        };
        assert_eq!(fx.loop_frames(), 200);
        let mut c = Canvas::new();
        fx.frame(Duration::from_millis(130), &mut c);
        let prog = psi::compile(F).unwrap();
        let mut want = vec![0u8; psi::W * psi::H * 3];
        let inputs = psi::Inputs {
            t: psi::Inputs::at_ms(130),
            ..Default::default()
        };
        psi::render(
            &prog,
            &mut psi::Scratch::<128>::new(),
            &inputs,
            &psi::OWN,
            &mut want,
        );
        assert!(c.as_bytes() == want.as_slice());
        // Too heavy for the governor every refresh (over 32 ms) but not
        // every 2nd: opened at every 2nd (20 ms), as with `fps=50`, not
        // refused; the same `fps=100`. Past 40 ms: refused at any rate.
        let mid = (0..9)
            .map(|k| format!("noise(x*{k}, y, t)"))
            .collect::<Vec<_>>()
            .join(" + ");
        let mid = format!("smooth\ngray({mid})");
        for opts in ["", "fps=100", "fps=50"] {
            let fx = PsiFx::from_query(&super::path(&mid, opts)[Q..]).unwrap();
            assert_eq!(fx.ms(), 20, "{opts:?}");
        }
        // The same under the glow (its 20 ms floor): it opens at 20 by its
        // own rate, so it keeps it when the glow goes off.
        crate::fx::set_frame_floor(20);
        let fx = PsiFx::from_query(&super::path(&mid, "")[Q..]).unwrap();
        assert_eq!(fx.delay_ms, 20, "under the glow");
        crate::fx::set_frame_floor(0);
        assert_eq!(fx.ms(), 20, "the glow off");
        let big = (0..12)
            .map(|k| format!("noise(x*{k}, y, t)"))
            .collect::<Vec<_>>()
            .join(" + ");
        assert!(PsiFx::from_query(&super::path(&format!("smooth\ngray({big})"), "")[Q..])
            .unwrap_err()
            .msg
            .ends_with("the limit is 40 ms) — simplify it"));
        // Over its 5 ms budget, `fps 100` starts from the estimate: two
        // moving noises (~9.1 ms) at 40 ms frames before its first; a
        // tunnel of noise from its estimate with the still cache (~6.8 ms,
        // 15.9 without) at 20, and at 40 when the gate would refuse the
        // cache. (The ring clock was this one until psi-speed: 4.x ms now.)
        let heavy = "fps 100\nloop 4\ngray(noise(x*8, y*4, t) + noise(x*3, y*9, t*2))";
        let fx = PsiFx::from_query(&super::path(heavy, "")[Q..]).unwrap();
        assert_eq!((fx.ms(), fx.gov.delay_ms(fx.ms())), (10, 40));
        let ring = "fps 100\nloop 4\nd = 1/len(px - 63.5, (15.5 - py)*2)\nr = atan2(15.5 - py, px - 63.5)\ngray(noise(d*8 + t, r*4, t) + sin(d*3 - t)*0.2)";
        let fx = PsiFx::from_query(&super::path(ring, "")[Q..]).unwrap();
        assert_eq!((fx.ms(), fx.gov.delay_ms(fx.ms())), (10, 20));
        set_still_gate(Some(|_| false));
        let fx = PsiFx::from_query(&super::path(ring, "")[Q..]).unwrap();
        assert_eq!((fx.ms(), fx.gov.delay_ms(fx.ms())), (10, 40));
        set_still_gate(None);
        // Over a GIF, a look follows its path's `fps=` (else 50), never the
        // formula's line: it is drawn at the GIF's frames.
        let look = "fps 100\nloop 4\nlayer screen { gray(x + t/4, 0.4) }";
        assert_eq!(
            FormulaLook::from_path(&super::path(look, "")).unwrap().ms(),
            20
        );
        assert_eq!(
            FormulaLook::from_path(&super::path(look, "fps=100"))
                .unwrap()
                .ms(),
            10
        );
    }

    #[test]
    fn a_sent_formula_plays_whatever_its_length() {
        // Endless road V2 (22 KB of text): its compiled form is past any
        // path, so it is held in memory and named `@formula:~sent`.
        const V2: &str = include_str!("../../opendmd-web/experiments/road-v2/road-v2.psi");
        let psb = psi::build(V2).unwrap();
        assert!(path_of(&psb, "").len() > crate::synth::MAX_FORMULA_PATH);
        crate::synth::set_sent(Some((psb.clone(), 1)));
        assert_eq!(crate::synth::sent_crc(), Some(1));
        let rest = &crate::synth::SENT[crate::synth::FORMULA.len()..];
        let q = resolve(&format!("{rest}?a=0.5&fps=25")).unwrap();
        assert_eq!(q.bytes(), &psb[..]);
        assert_eq!((q.sliders[0], q.delay_ms), (Some(1 << 15), Some(40)));
        let mut fx = PsiFx::from_query(rest).unwrap();
        // A live edit: in place, from the bytes held now.
        crate::synth::set_sent(Some((psi::build("gray(px / 128)").unwrap(), 2)));
        fx.retune_from(rest, Retune::Edit).unwrap();
        assert!(crate::synth::title(crate::synth::SENT).is_some());
        assert!(
            crate::synth::is_sent("@formula:~sent?a=1")
                && !crate::synth::is_sent("@formula:~sentx")
        );
        // Let go once the panel moves on: a 404 that says so.
        assert_eq!(crate::synth::sent_crc(), Some(2));
        crate::synth::set_sent(None);
        assert_eq!(crate::synth::sent_crc(), None);
        let e = io_error(PsiFx::from_query(rest).err().unwrap());
        assert_eq!(
            (e.kind(), e.to_string()),
            (std::io::ErrorKind::NotFound, SENT_GONE.to_string())
        );
        assert_eq!(
            crate::synth::title(crate::synth::SENT).as_deref(),
            Some("Formula")
        );
    }

    #[test]
    fn every_sketch_fits_a_path() {
        for (name, src) in psi::sketches::ALL {
            let p = path(src);
            assert!(p.len() <= crate::synth::MAX_PATH, "{name}: {} B", p.len());
        }
        // The compiled Formula comes back as it went.
        let src = "k = ' ' + '+' + '%' + '#' + '&' + '?' + ';' + '=' -- c\ngray(glyph(k, px % 5, 31 - py))";
        let q = query(path(src).strip_prefix("@formula?").unwrap());
        assert_eq!(&*q.unwrap().psb, &psi::build(src).unwrap()[..]);
    }

    #[test]
    fn the_governor_holds_a_formula_to_the_budget() {
        // From the estimate: 11.4 ms (the ring clock) at 50 fps is held to
        // 40 ms frames before it has drawn anything; light ones are not.
        assert_eq!(Governor::new(11_400, 20).delay_ms(20), 40);
        assert_eq!(Governor::new(7_000, 20).delay_ms(20), 20);
        assert_eq!(
            Governor::new(6_000, 10).delay_ms(10),
            20,
            "over 5 ms: no 100 fps"
        );
        assert_eq!(Governor::new(MAX_EST_US, 20).delay_ms(20), 160);
        assert_eq!(
            Governor::new(u32::MAX / 2, 20).delay_ms(20),
            160,
            "8 frames at most"
        );
        // At 100 fps the slowest step is 80 ms: 32 ms is the most it can
        // hold, so a heavier formula asking for 100 fps does not open.
        let g = Governor::new(40_000, 10);
        assert_eq!(g.delay_ms(10), 80);
        assert!(40_000 > Governor::budget_us(g.delay_ms(10)));
        assert_eq!(Governor::slowest_budget_us(10), 32_000);
        assert_eq!(Governor::slowest_budget_us(20), 64_000);
        // A steady 12 ms a frame from a light estimate: slowed within a few
        // frames, then stays put.
        let mut g = Governor::new(5_000, 20);
        let mut changes = 0;
        for _ in 0..500 {
            changes += g.observe(12_000, 20) as u32;
        }
        assert_eq!((g.delay_ms(20), changes), (40, 1));
        assert!(g.avg_us().abs_diff(12_000) < 100);
        // Lighter again: back to 50 fps only after CALM calm frames.
        for k in 0..Governor::CALM * 2 {
            if g.observe(3_000, 20) {
                assert!(k >= Governor::CALM, "{k}");
                break;
            }
        }
        assert_eq!(g.delay_ms(20), 20);
        // One frame longer than its whole slot: slowed at once.
        assert!(g.observe(21_000, 20));
        assert_eq!(g.delay_ms(20), 40);
        // Hovering around the budget does not flap: never faster while the
        // mean is over 31/32 of the faster step's budget.
        let mut g = Governor::new(9_000, 20);
        let mut changes = 0;
        for k in 0..1000u32 {
            changes += g.observe(if k % 2 == 0 { 6_500 } else { 9_500 }, 20) as u32;
        }
        assert_eq!((g.delay_ms(20), changes), (40, 0));
        // The frames just after an open or a live edit run cold and are
        // left out — unless one takes its whole slot.
        let mut g = Governor::new(7_000, 20);
        for _ in 0..Governor::SKIP {
            assert!(!g.observe(15_000, 20));
        }
        assert_eq!((g.avg_us(), g.delay_ms(20)), (7_000, 20));
        g.edited();
        assert!(g.observe(25_000, 20), "a whole slot counts even then");
        // A test board's Matrix: 7.7 ms, pushed over 8 ms through a transition,
        // back at 50 fps once it settles.
        let mut g = Governor::new(7_700, 20);
        for _ in 0..40 {
            g.observe(8_400, 20);
        }
        assert_eq!(g.delay_ms(20), 40);
        for _ in 0..Governor::CALM + 40 {
            g.observe(7_730, 20);
        }
        assert_eq!(g.delay_ms(20), 20);
    }

    thread_local! {
        static NOW: std::cell::Cell<u32> = const { std::cell::Cell::new(0) };
    }
    /// A clock that moves 7.5 ms per read: read before and after a render,
    /// every render "takes" 7.5 ms.
    fn fake_clock() -> u32 {
        NOW.with(|n| {
            n.set(n.get().wrapping_add(7_500));
            n.get()
        })
    }

    #[test]
    fn a_governed_formula_holds_frames_of_its_own_sequence() {
        // Each render takes 7.5 ms on the fake clock against a 5 ms budget
        // at 100 fps: the governor moves to 20 ms frames, and every frame
        // drawn is exactly the VM's frame at its time — the frames the
        // browser draws, some held.
        // The same with the formula's own `fps 100` line.
        for (f, opts) in [
            ("loop 4\nhsv(x + t / 4, 1, y)", "fps=100"),
            ("fps 100\nloop 4\nhsv(x + t / 4, 1, y)", ""),
        ] {
            governed(f, opts);
        }
    }

    fn governed(f: &str, opts: &str) {
        set_clock(Some(fake_clock));
        let p = super::path(f, opts);
        let mut src = crate::synth::SynthSource::open(&p).unwrap();
        let prog = psi::compile(f).unwrap();
        assert!(prog.esp32_us() < 5_000);
        let mut s = psi::Scratch::<128>::new();
        let mut want = vec![0u8; psi::W * psi::H * 3];
        let (mut c, mut t, mut delays) = (Canvas::new(), 0u32, Vec::new());
        while let Some(d) = src.next_frame(&mut c).unwrap() {
            let inputs = psi::Inputs {
                t: psi::Inputs::at_ms(t),
                ..Default::default()
            };
            psi::render(&prog, &mut s, &inputs, &psi::OWN, &mut want);
            assert!(c.as_bytes() == want.as_slice(), "t = {t} ms");
            let d = d.as_millis() as u32;
            delays.push(d);
            t += d;
        }
        set_clock(None);
        assert!(delays.iter().all(|&d| d == 10 || d == 20), "{delays:?}");
        assert!(delays[..3].contains(&10), "starts as asked: {delays:?}");
        assert!(delays[delays.len() / 2..].iter().all(|&d| d == 20));
        assert_eq!(t, 4000, "one loop, all of it");
        let st = stats();
        assert_eq!((st.1, st.2), (20, 10));
        assert!(st.0.abs_diff(7_500) < 200, "{st:?}");
        assert_eq!(st.3, 7_500, "the compile, on the fake clock");
    }

    #[test]
    fn a_live_edit_keeps_the_clock_and_refuses_what_does_not_compile() {
        use std::io::ErrorKind;
        let a = super::path("rgb(a, x, t / 4)", "a=0.25");
        let b = super::path("rgb(b, y, t / 4)", "b=1");
        let mut src = crate::synth::SynthSource::open(&a).unwrap();
        let mut c = Canvas::new();
        for _ in 0..10 {
            src.next_frame(&mut c).unwrap();
        }
        src.retune(&b, Retune::Edit).unwrap().unwrap();
        src.next_frame(&mut c).unwrap();
        // Frame 11 of the loop (t = 200 ms) of the new formula.
        let prog = psi::compile("rgb(b, y, t / 4)").unwrap();
        let mut want = vec![0u8; psi::W * psi::H * 3];
        let inputs = psi::Inputs {
            t: psi::Inputs::at_ms(200),
            b: 1 << 16,
            ..Default::default()
        };
        psi::render(
            &prog,
            &mut psi::Scratch::<128>::new(),
            &inputs,
            &psi::OWN,
            &mut want,
        );
        assert!(c.as_bytes() == want.as_slice());
        let e = src
            .retune(&super::path("gray(tme)", ""), Retune::Edit)
            .unwrap()
            .unwrap_err();
        assert_eq!(e.kind(), ErrorKind::InvalidInput);
        assert_eq!(e.to_string(), psi::psb::NOT_PSB);
        assert!(src.retune("@power-on", Retune::Edit).is_none());
        assert!(src.retune("@formulas", Retune::Edit).is_none());
        let mut clock =
            crate::synth::SynthSource::open("@power-on").unwrap();
        assert!(
            clock.retune(&b, Retune::Edit).is_none(),
            "a formula only replaces a formula"
        );
    }

    /// `n` waves a pixel, each moving every frame: the JIT draws them ~4.5×
    /// faster than the VM, so the two estimates can fall either side of a
    /// limit (built and checked with `psi check`).
    fn waves(n: usize) -> String {
        let terms: Vec<String> = (1..=n)
            .map(|k| format!("step(0.5, frac(x*{} + y*{} + t*{}))*{}", k + 2, (k * 7) % 13 + 1, k % 5 + 1, k % 3 + 1))
            .collect();
        format!("loop 4\ng = {}\npal(rainbow, frac(g/40))", terms.join(" + "))
    }

    /// The panel refuses by the VM's estimate, never the JIT's or the still
    /// cache's (the panel may draw any Formula on the VM: the JIT off, its
    /// kernel not made yet or refused for memory, a failed self-check, the
    /// cache refused or let go); `psi::Program::panel_refusal` (what the
    /// editor, `psi check` and the gallery warn by) is the same rule, so a
    /// Formula the editor calls light or heavy but the panel refuses says
    /// so there. The cases: JIT and VM, and still cache and VM, either side
    /// of a limit.
    /// A look short of memory is tried again a second later; one that
    /// doesn't compile, or isn't a compiled Formula, is final.
    #[test]
    fn a_look_short_of_memory_is_tried_again() {
        let look = super::path("look\nlayer multiply { gray(x) }", "");
        refuse_loads(1);
        let e = FormulaLook::from_path(&look).expect_err("refused for the heap");
        assert_eq!((e.msg.as_str(), look_retry(&e)), (psi::NO_MEMORY, Some(LOOK_RETRY)));
        assert!(FormulaLook::from_path(&look).is_ok(), "the heap back: it builds");
        let e = FormulaLook::from_bytes(b"not a compiled Formula", "").expect_err("not a psb");
        assert_eq!(look_retry(&e), None, "{}", e.msg);
        let e = FormulaLook::from_path(&super::path("gray(x)", "")).expect_err("covers the GIF");
        assert_eq!(look_retry(&e), None, "{}", e.msg);
    }

    /// Phase 2 B2 through the engine's loop (`SynthSource`'s frames and
    /// its rewind): raced, `loop 4.85` draws `t` in its last 10 ms
    /// (4,840-4,850, past the 20 ms grid's 242 frames) and wraps at 4,850,
    /// the time past it carried into the next loop; an on-grid `loop 4`
    /// carries its remainder too (it restarted up to a frame late). A grid
    /// frame (not raced: the first, a `rate` one) in that last
    /// partial frame draws `t` = 0, once.
    /// (Called from `a_raced_formula_writes_each_pair_as_it_is_drawn`: the
    /// hooks are the process's.)
    fn raced_loops_wrap_at_their_length_through_the_engine() {
        arm_beam(true);
        for (lp, src) in [(4_850u32, "loop 4.85\ngray(frac(x + t/4.85))"), (4_000, "loop 4\ngray(frac(x + t/4))")] {
            let p = path(src);
            let mut s = crate::synth::SynthSource::open(&p).unwrap();
            let mut c = Canvas::new();
            let (mut ts, mut wraps, mut clock_us) = (Vec::new(), 0, 0u64);
            while wraps < 2 {
                TOLD.with(|t| t.borrow_mut().clear());
                STARTS.with(|n| n.set(0));
                match s.next_frame(&mut c).unwrap() {
                    Some(d) => {
                        let Some(Fx::Psi(fx)) = s.fx_mut() else { unreachable!() };
                        ts.push((fx.last_t(), clock_us));
                        clock_us += d.as_micros() as u64;
                    }
                    None => {
                        wraps += 1;
                        s.rewind();
                    }
                }
                c.dirty_mut().clear();
            }
            // Every raced frame's `t` is the clock's time mod the loop (to
            // the ms), across both wraps: nothing dropped at the rewind.
            let raced: Vec<_> = ts.iter().skip(1).filter(|((_, r), _)| *r).collect();
            assert!(raced.len() >= 450, "{src}: {} raced", raced.len());
            for &&((t, _), us) in &raced {
                let want = (us / 1000) as u32 % lp;
                assert!(t.abs_diff(want) <= 1, "{src}: t {t} ms at {us} us, want {want}");
            }
            if lp == 4_850 {
                assert!(raced.iter().any(|((t, _), _)| (4_840..4_850).contains(t)), "{src}: no t in its last 10 ms");
            }
            // The wrap: the first `t` after it is under a frame (2 refreshes).
            let after: Vec<_> = raced.windows(2).filter(|w| w[1].0 .0 < w[0].0 .0).map(|w| w[1].0 .0).collect();
            assert!(!after.is_empty() && after.iter().all(|&t| t < 16), "{src}: after the wraps {after:?}");
        }
        // A grid frame in the last partial grid frame: t = 0 (once).
        let Fx::Psi(mut fx) = Fx::parse(&path("loop 4.85\ngray(frac(x + t/4.85))")).unwrap();
        arm_beam(false);
        let mut c = Canvas::new();
        fx.frame(Duration::from_millis(4_845), &mut c);
        assert_eq!(fx.last_t(), (0, false));
    }

    /// Phase 2 B2: raced, `t` wraps at exactly the loop's length (not at
    /// the whole frames of its grid under it); on the grid, at its frames.
    #[test]
    fn raced_t_wraps_at_the_loop() {
        // `loop 4.85` at 20 ms: 242 frames, 4,840 ms of grid.
        assert_eq!(loop_ms_at(4_845, true, 4_850, 242, 20), 4_845);
        assert_eq!(loop_ms_at(4_851, true, 4_850, 242, 20), 1);
        assert_eq!(loop_ms_at(4_845, false, 4_850, 242, 20), 0);
        assert_eq!(loop_ms_at(4_839, false, 4_850, 242, 20), 4_820);
        // A loop forever one: its passes (its `t` is not read).
        assert_eq!(loop_ms_at(1_005, true, 0, 50, 20), 5);
    }

    #[test]
    fn the_panel_and_psi_refuse_by_the_same_figure() {
        for grid in [10, 20, 40] {
            assert_eq!(MAX_EST_US.min(Governor::slowest_budget_us(grid)), psi::tier_limit_us(grid), "{grid} ms");
            assert_eq!(tier_limit(grid as u8), psi::tier_limit_us(grid), "{grid} ms");
            for est in [1_000, 31_000, 33_000, 39_000, 41_000] {
                assert_eq!(u32::from(opens_at(grid as u8, est)), psi::opens_ms(grid, est), "{grid} ms, {est} us");
            }
        }
        assert_eq!(LOOK_MAX_EST_US, psi::LOOK_MAX_US);
        let open =
            |p: &str| crate::synth::SynthSource::open(p).map(|_| ());
        // ~11 ms a frame with the JIT, ~52 without.
        let jit_side = waves(48);
        // ~1 ms with the still cache and the JIT, ~64 without either.
        let still_side = format!(
            "loop 4\ng = {}\npal(rainbow, frac(g - t/4))",
            (1..=16).map(|k| format!("noise(x*{}, y*{}, 0)/{}", k * 5 + 3, (k * 11) % 37 + 3, 1 << (k % 4))).collect::<Vec<_>>().join(" + ")
                + " + atan2(y - 0.5, x - 0.5) + atan2(y - 0.2, x - 0.8) + atan2(y - 0.9, x - 0.1) + sqrt(len(x - 0.3, y - 0.6))"
        );
        for (what, src) in [("jit", &jit_side), ("still", &still_side)] {
            let prog = psi::compile(src).unwrap();
            let (tier, vm) = (prog.tier_us(false), prog.esp32_us());
            assert!(tier < MAX_EST_US / 2 && vm > MAX_EST_US, "{what}: tier {tier}, VM {vm}");
            assert_eq!(prog.panel_refusal(false), Some((vm, MAX_EST_US)), "{what}");
            let e = open(&super::path(src, "")).unwrap_err();
            assert!(e.to_string().starts_with("this formula is too heavy for the panel"), "{what}: {e}");
        }
        assert!(psi::compile(&jit_side).unwrap().jit_takes());
        assert!(psi::compile(&still_side).unwrap().still_lanes() > 0);
        // A look: ~5 ms with the JIT, ~18 without.
        let look = format!("look\nlayer multiply {{\n{}\n}}", waves(14).replace("loop 4\n", "").replace("pal(rainbow, frac(g/40))", "gray(frac(g/40))"));
        let prog = psi::compile(&look).unwrap();
        let (tier, vm) = (prog.tier_us(true), prog.esp32_us());
        assert!(tier < LOOK_MAX_EST_US && vm > LOOK_MAX_EST_US, "look: tier {tier}, VM {vm}");
        assert_eq!(prog.panel_refusal(true), Some((vm, LOOK_MAX_EST_US)));
        let e = FormulaLook::from_path(&super::path(&look, "")).unwrap_err();
        assert!(e.msg.starts_with("this formula is too heavy to draw over GIFs"), "{}", e.msg);
        // Under the limits, each opens (a lighter count of the same waves).
        let fine = waves(30);
        assert_eq!(psi::compile(&fine).unwrap().panel_refusal(false), None);
        open(&super::path(&fine, "")).unwrap();
    }

    #[test]
    fn opening_reports_why_and_holds_the_limits() {
        use std::io::ErrorKind;
        let open =
            |p: &str| crate::synth::SynthSource::open(p).map(|_| ());
        let e = open(&super::path("gray(tme)", "")).unwrap_err();
        assert_eq!(
            (e.kind(), e.to_string().as_str()),
            (
                ErrorKind::InvalidInput,
                psi::psb::NOT_PSB
            )
        );
        // Too heavy: ~48 ms a frame estimated.
        let heavy = (0..11)
            .map(|k| format!("noise(x*{k}, y, t)"))
            .collect::<Vec<_>>()
            .join(" + ");
        let heavy = format!("gray({heavy})");
        assert!(psi::compile(&heavy).unwrap().esp32_us() > MAX_EST_US);
        let e = open(&super::path(&heavy, "")).unwrap_err();
        assert_eq!(e.kind(), ErrorKind::InvalidInput);
        assert!(
            e.to_string()
                .starts_with("this formula is too heavy for the panel (about 4"),
            "{e}"
        );
        // 32-40 ms: fine every 2nd refresh, too heavy for the governor
        // every refresh: `fps=100` opens it every 2nd, not refused.
        let mid = (0..9)
            .map(|k| format!("noise(x*{k}, y, t)"))
            .collect::<Vec<_>>()
            .join(" + ");
        let mid = format!("gray({mid})");
        let est = psi::compile(&mid).unwrap().esp32_us();
        assert!((32_001..=MAX_EST_US).contains(&est), "{est}");
        open(&super::path(&mid, "")).unwrap();
        open(&super::path(&mid, "fps=100")).unwrap();
        // An unknown live item, or a retired effect: InvalidData (a 415).
        for p in ["@fx:nonsense", "@fx:tunnel", "@fx:psi?src=gray(x)"] {
            assert_eq!(open(p).unwrap_err().kind(), ErrorKind::InvalidData);
        }
        // A formula may be longer than other virtual paths, up to its limit.
        let terms: Vec<String> = (0..40).map(|k| format!("sin(x*{k}.125 + y)")).collect();
        let src = format!("loop 8\ngray(frac({}))", terms.join(" + "));
        let p = super::path(&src, "");
        assert!(
            p.len() > crate::synth::MAX_PATH && p.len() <= crate::synth::MAX_FORMULA_PATH,
            "{}",
            p.len()
        );
        open(&p).unwrap();
        let text = format!("@card:{}", "x".repeat(600));
        assert_eq!(open(&text).unwrap_err().kind(), ErrorKind::InvalidData);
    }

    /// The golden frames' formulas sent as the panel's path (compacted,
    /// encoded, sliders after) compile to exactly the program their source
    /// does: the frames the device draws are the golden frames.
    #[test]
    fn golden_formulas_through_the_path_are_the_same_programs() {
        for &(name, src, _, _) in psi::golden::FRAMES {
            let p = super::path(src, "a=0.5&b=0.25&c=0.75");
            let Some(Fx::Psi(fx)) = Fx::parse(&p) else {
                panic!("{name}: {p}")
            };
            assert!(*fx.program() == *psi::compile(src).unwrap(), "{name}");
            let g = psi::golden::inputs(0);
            assert_eq!(
                (fx.inputs.a, fx.inputs.b, fx.inputs.c),
                (g.a, g.b, g.c),
                "{name}"
            );
        }
    }

    #[test]
    fn plays_through_the_synth_source() {
        let p = path(psi::sketches::FIRE);
        assert!(p.len() < crate::synth::MAX_PATH);
        assert_eq!(crate::synth::title(&p).as_deref(), Some("Formula"));
        assert_eq!(
            crate::synth::title("@formula?src=gray(nope)").as_deref(),
            Some("Formula")
        );
        let mut src = crate::synth::SynthSource::open(&p).unwrap();
        let mut c = Canvas::new();
        let mut frames = 0;
        while src.next_frame(&mut c).unwrap().is_some() {
            frames += 1;
        }
        assert_eq!(frames, 4000 / 20);
    }

    // --- The formula look ------------------------------------------------------

    fn picture() -> Canvas {
        let mut c = Canvas::new();
        psi::golden::picture(c.as_mut_bytes());
        c.dirty_mut().mark_all();
        c
    }

    /// The VM's frame of `src` at `ms` over `under`.
    fn over(src: &str, ms: u32, under: &Canvas) -> Vec<u8> {
        over_prog(&psi::compile(src).unwrap(), ms, under)
    }

    /// `src` with its look line set to `blend` at `k` %.
    fn as_look(src: &str, blend: &str, k: u8) -> String {
        psi::look::set(src, blend, k).unwrap()
    }

    fn over_prog(prog: &psi::Prog, ms: u32, under: &Canvas) -> Vec<u8> {
        let mut want = vec![0u8; psi::W * psi::H * 3];
        let inputs = psi::Inputs {
            t: psi::Inputs::at_ms(ms),
            ..Default::default()
        };
        psi::render_rows_ink(
            prog,
            &mut psi::Scratch::<128>::new(),
            Some(&mut psi::Ink::boxed()),
            &inputs,
            &psi::OWN,
            Some(under.as_bytes()),
            u32::MAX,
            &mut want,
        );
        want
    }

    #[test]
    fn a_look_draws_over_the_picture_and_follows_what_changes() {
        const F: &str = "rgb(1 - ur, ug*0.5, ub)\n";
        let mut look = FormulaLook::from_path(&super::path(F, "")).unwrap();
        assert!(!look.is_animated());
        let mut under = picture();
        // Not held: the picture itself.
        let p = &under as *const Canvas;
        assert!(std::ptr::eq(look.apply(Duration::ZERO, &mut under, 0), p));
        assert_eq!(look.due(), None);
        assert!(look.take());
        assert_eq!(look.due(), Some(Duration::ZERO), "drawn at once");
        let want = over(F, 0, &under);
        let out = look.apply(Duration::ZERO, &mut under, 0);
        assert!(out.as_bytes() == want.as_slice());
        assert_eq!(out.dirty().count(), 4096);
        out.dirty_mut().clear();
        assert!(under.dirty().is_clean(), "the look took what changed");
        assert_eq!(look.due(), None, "it only follows the picture");
        // Two rows change: only they are drawn again and marked.
        under.set(3, 5, Rgb::new(10, 200, 30));
        under.set(100, 20, Rgb::new(255, 255, 255));
        let want = over(F, 0, &under);
        let out = look.apply(Duration::from_millis(40), &mut under, 0);
        assert_eq!(out.dirty().row_mask(), (1 << 5) | (1 << 20));
        assert!(out.as_bytes() == want.as_slice());
        out.dirty_mut().clear();
        // Nothing changed: nothing drawn, nothing to push.
        assert!(look
            .apply(Duration::from_millis(60), &mut under, 0)
            .dirty()
            .is_clean());
        // Let go: the picture under it goes up in full.
        look.release(&mut under);
        assert!(!look.is_held());
        assert_eq!(under.dirty().count(), 4096);
    }

    /// A test's panel for a streamed look: the picture its pairs make,
    /// and which rows came.
    struct Panel {
        px: Vec<u8>,
        rows: u32,
        frames: u32,
        /// The pairs the frame's `begin` announced, while it runs.
        begun: Option<u32>,
    }

    impl Panel {
        fn new(under: &Canvas) -> Panel {
            Panel { px: under.as_bytes().to_vec(), rows: 0, frames: 0, begun: None }
        }
    }

    impl PairOut for Panel {
        fn begin(&mut self, pairs: u32, pair_us: u32, _: bool) {
            assert!(pairs != 0 && pairs >> 16 == 0);
            assert!(self.begun.is_none(), "begun once a frame");
            assert!(pair_us > 0);
            self.begun = Some(pairs);
            self.rows = 0;
        }
        fn pair(&mut self, p: usize, bytes: &[u8], top: bool, bottom: bool) -> u32 {
            let pairs = self.begun.expect("a pair before its frame's begin");
            assert!(pairs & (1 << p) != 0, "pair {p} announced");
            let w = psi::W * 3;
            assert_eq!(bytes.len(), 2 * w);
            for (y, on, at) in [(p, top, 0), (p + psi::H / 2, bottom, w)] {
                if on {
                    assert!(self.rows & (1 << y) == 0, "row {y} twice");
                    self.rows |= 1 << y;
                    self.px[y * w..(y + 1) * w].copy_from_slice(&bytes[at..at + w]);
                }
            }
            7
        }
        fn end(&mut self) {
            assert!(self.begun.take().is_some());
            self.frames += 1;
        }
    }

    /// Streamed, a look holds no picture (12 KB less) and its rows go to
    /// the panel a pair at a time: the panel's picture is the one it drew
    /// into its own, its own frames every row, the rows the picture under
    /// it changed between them; the glow's way back (a picture of its own
    /// again) at once, every row drawn.
    #[test]
    fn a_streamed_look_draws_the_same_picture_a_pair_at_a_time() {
        const F: &str = "loop 2\ndraw { circfill(64, 16, 4 + t*3, #f80) }\nlayer add { gray(sin(t/2)*0.5 + 0.5, 0.3) }\n";
        let mut look = FormulaLook::from_path(&super::path(F, "fps=25")).unwrap();
        let mut under = picture();
        assert_eq!(look.buffer_bytes(), FormulaLook::BUFFER_BYTES + canvas_bytes(look.program()));
        assert!(look.set_stream(true, &mut under));
        assert_eq!(look.buffer_bytes(), FormulaLook::STREAM_BYTES + canvas_bytes(look.program()));
        assert_eq!(FormulaLook::BUFFER_BYTES - FormulaLook::STREAM_BYTES, 12_288);
        assert!(look.take());
        assert!(look.shown().is_none());
        let mut panel = Panel::new(&under);
        let ms = Duration::from_millis;
        let back = look.apply_to(ms(1000), &mut under, 0, Some(&mut panel));
        assert!(back.dirty().is_clean(), "the panel has it");
        assert_eq!((panel.rows, panel.frames), (u32::MAX, 1));
        assert!(panel.px == over(F, 0, &under), "its first frame");
        // Between its frames: only the rows changed under it, the same `t`.
        under.set(5, 20, Rgb::new(1, 2, 3));
        look.apply_to(ms(1030), &mut under, 0, Some(&mut panel));
        assert_eq!(panel.rows, 1 << 20);
        assert!(panel.px == over(F, 0, &under));
        // Nothing changed: nothing written.
        look.apply_to(ms(1031), &mut under, 0, Some(&mut panel));
        assert_eq!(panel.frames, 2);
        // Changes in many pairs: still those rows alone (every row would
        // run its draw stage again), the same picture.
        let mut want = 0u32;
        for y in 0..10 {
            under.set(9, y * 3, Rgb::new(y as u8, 9, 9));
            want |= 1 << (y * 3);
        }
        look.apply_to(ms(1032), &mut under, 0, Some(&mut panel));
        assert_eq!((panel.rows, panel.frames), (want, 3));
        assert!(panel.px == over(F, 0, &under));
        // Its next frame: every row.
        panel.frames = 2;
        look.apply_to(ms(1041), &mut under, 0, Some(&mut panel));
        assert_eq!((panel.rows, panel.frames), (u32::MAX, 3));
        assert!(panel.px == over(F, 40, &under));
        // Back to a picture of its own (the glow on): every row, into it.
        assert!(look.set_stream(false, &mut under));
        let want = over(F, 40, &under);
        let out = look.apply_to(ms(1050), &mut under, 0, Some(&mut panel));
        assert_eq!(out.dirty().count(), 4096);
        assert!(out.as_bytes() == want.as_slice());
        assert_eq!(panel.frames, 3, "nothing to the panel");
        // And streamed again: the picture let go, every row to the panel.
        assert!(look.set_stream(true, &mut under));
        assert!(look.held.as_ref().unwrap().out.is_none());
        look.apply_to(ms(1060), &mut under, 0, Some(&mut panel));
        assert_eq!(panel.rows, u32::MAX);
        assert!(panel.px == over(F, 40, &under));
    }

    #[test]
    fn an_animated_look_has_frames_of_its_own_on_its_grid() {
        const F: &str = "loop 2\nlayer add { gray(sin(t/2)*0.5 + 0.5, 0.3) }\n";
        let mut look = FormulaLook::from_path(&super::path(F, "fps=25")).unwrap();
        assert!(look.is_animated() && look.program().over());
        assert!(look.take());
        let mut under = picture();
        let ms = Duration::from_millis;
        look.apply(ms(1000), &mut under, 0).dirty_mut().clear();
        assert_eq!(look.due(), Some(ms(1040)), "40 ms frames from its start");
        // Before it: nothing changed, nothing drawn.
        assert!(look.apply(ms(1030), &mut under, 0).dirty().is_clean());
        // The picture changes between its frames: those rows, the same `t`.
        under.set(0, 0, Rgb::new(1, 2, 3));
        let want = over(F, 0, &under);
        let out = look.apply(ms(1035), &mut under, 0);
        assert_eq!(out.dirty().row_mask(), 1);
        assert!(out.as_bytes() == want.as_slice());
        out.dirty_mut().clear();
        // Its frame, late: every row, at the grid frame it is in (2 x 40 ms).
        let want = over(F, 80, &under);
        let out = look.apply(ms(1093), &mut under, 0);
        assert_eq!(out.dirty().count(), 4096);
        assert!(out.as_bytes() == want.as_slice());
        assert_eq!(look.due(), Some(ms(1120)));
        // Its loop: 2 s, then t starts again.
        look.apply(ms(3000), &mut under, 0);
        assert!(look.held.as_ref().unwrap().out.as_ref().unwrap().as_bytes() == over(F, 0, &under).as_slice());
        // A live edit: the buffers and the clock stay, drawn at once.
        look.retune(
            &super::path("loop 2\nlayer multiply { gray(1 - t/4) }", "fps=25"),
            Retune::Edit,
        )
        .unwrap();
        assert!(look.is_held());
        assert_eq!(look.due(), Some(Duration::ZERO));
        let want = over("loop 2\nlayer multiply { gray(1 - t/4) }", 0, &under);
        let out = look.apply(ms(3010), &mut under, 0);
        assert!(out.as_bytes() == want.as_slice());
        // A bad edit changes nothing.
        assert!(look.retune(&super::path("gray(tme)", ""), Retune::Edit).is_err());
        assert!(look.is_animated());
    }

    /// A slot the path leaves unset plays at the formula's declared
    /// default (formula-apps F1); a value on the path wins, even outside
    /// the range (the formula holds it to its range itself).
    #[test]
    fn an_unset_control_plays_at_its_default() {
        let src = "control zoom 1..4 = 2.5\ncontrol mode = calm, wild\ngray(zoom/4 + mode*0.1 + c)";
        let Some(Fx::Psi(fx)) = Fx::parse(&path(src)) else {
            panic!()
        };
        assert_eq!((fx.inputs.a, fx.inputs.b, fx.inputs.c), (5 << 15, 0, 0));
        let Some(Fx::Psi(fx)) = Fx::parse(&super::path(src, "a=9&b=1&c=0.5")) else {
            panic!()
        };
        assert_eq!(
            (fx.inputs.a, fx.inputs.b, fx.inputs.c),
            (9 << 16, 1 << 16, 1 << 15)
        );
        // Below zero is a value; empty, junk and out of range are unset.
        let Some(Fx::Psi(fx)) = Fx::parse(&super::path(src, "a=-0.5&b=&c=40000")) else {
            panic!()
        };
        assert_eq!((fx.inputs.a, fx.inputs.b, fx.inputs.c), (-(1 << 15), 0, 0));
        let Some(Fx::Psi(fx)) = Fx::parse(&super::path(src, "a=x&a=32768")) else {
            panic!()
        };
        assert_eq!(fx.inputs.a, 5 << 15);
        // A live edit takes the new formula's defaults.
        let Some(Fx::Psi(mut fx)) = Fx::parse(&path("gray(a)")) else {
            panic!()
        };
        assert_eq!(fx.inputs.a, 0);
        fx.retune_from(&super::path(src, "")[Q..], Retune::Edit).unwrap();
        assert_eq!(fx.inputs.a, 5 << 15);
        // And a look.
        let look = FormulaLook::from_path(&super::path(
            "control k 0..1 = 0.75\nlayer multiply { gray(k) }",
            "",
        ))
        .unwrap();
        assert_eq!(look.inputs.a, 3 << 14);
    }

    /// A formula's own `look screen 40` line: the player draws the
    /// composition it asks for, the program `look::compose` gives.
    #[test]
    fn a_formulas_look_line_is_its_look() {
        let body = "control k 0..1 = 0.5\nhsv(x, 1, k)";
        let mine =
            FormulaLook::from_path(&super::path(&format!("look screen 40\n{body}"), "")).unwrap();
        let theirs = psi::look::compose(body, "screen", 40).unwrap();
        assert!(*mine.prog == *theirs);
        assert_eq!(mine.inputs.a, 1 << 15);
        // `look` alone is the formula itself: one that covers the GIF is
        // still no look.
        assert_eq!(
            FormulaLook::from_path(&super::path(&format!("look\n{body}"), ""))
                .unwrap_err()
                .msg,
            COVERS
        );
        // Played on its own the line is ignored.
        let Some(Fx::Psi(fx)) = Fx::parse(&path(&format!("look screen 40\n{body}"))) else {
            panic!()
        };
        assert!(!fx.prog.over());
    }

    #[test]
    fn a_look_is_held_to_what_fits_over_a_gif() {
        // One that hides the GIF is no look.
        let e = FormulaLook::from_path(&super::path("hsv(x, 1, 1)", "")).unwrap_err();
        assert_eq!(e.msg, COVERS);
        assert!(FormulaLook::from_path(&super::path(
            "layer { hsv(x, 1, 1) }\nlayer add { gray(0.1) }",
            ""
        ))
        .is_err());
        // Composed with a blend or a lower amount (Settings' choices), it is.
        let under = picture();
        for (b, k) in [("screen", 40), ("over", 30), ("multiply", 100), ("max", 50)] {
            let src = as_look("hsv(x, 1, 1)", b, k);
            let mut look = FormulaLook::from_path(&super::path(&src, "")).unwrap();
            assert!(look.take());
            let mut c = picture();
            let out = look.apply(Duration::ZERO, &mut c, 0);
            assert!(
                out.as_bytes() == over_prog(&psi::look::compose("hsv(x, 1, 1)", b, k).unwrap(), 0, &under).as_slice(),
                "{b} {k}"
            );
            assert!(out.as_bytes() != under.as_bytes(), "{b} {k}: drawn");
        }
        let e = FormulaLook::from_path(&super::path("layer multiply { gray(noise(x*8, y, t) + noise(x, y*8, t) + len(x, y) + len(y, x) + atan2(x, y) + sqrt(x) + noise(y, x, t)) }", "")).unwrap_err();
        assert!(
            e.msg
                .starts_with("this formula is too heavy to draw over GIFs (about "),
            "{}",
            e.msg
        );
        assert!(
            e.msg.ends_with("the limit is 12 ms) — simplify it"),
            "{}",
            e.msg
        );
        assert_eq!(
            FormulaLook::from_path("@formula?src=gray(tme)")
                .unwrap_err()
                .msg,
            psi::psb::NOT_PSB
        );
        assert_eq!(
            FormulaLook::BUFFER_BYTES,
            // (The scratch: 8.5 KB, its scalar slots 256 since psi-p0, and
            // racing the beam's three words.)
            8704 + 3 * std::mem::size_of::<usize>() + 12288 + std::mem::size_of::<LookBuffers>()
        );
    }

    #[test]
    fn a_look_over_an_effect_is_the_vm_over_its_frames() {
        // A live effect underneath (as a GIF would be): every frame the
        // panel would show is the VM's frame over the effect's.
        const F: &str =
            "layer multiply { gray(py % 2 ? 1 : 0.5) }\nlayer screen { rgb(0, 0, 0.1) }";
        let mut look = FormulaLook::from_path(&super::path(F, "")).unwrap();
        assert!(look.take());
        let mut src =
            crate::synth::SynthSource::open(&super::path(STARS, ""))
                .unwrap();
        let mut c = Canvas::new();
        let mut t = Duration::ZERO;
        for _ in 0..30 {
            let d = src.next_frame(&mut c).unwrap().unwrap();
            let snap = c.clone();
            let out = look.apply(t, &mut c, 0);
            assert!(out.as_bytes() == over(F, 0, &snap).as_slice());
            out.dirty_mut().clear();
            t += d;
        }
    }

    #[test]
    fn a_clock_look_redraws_once_a_second_and_a_heavy_one_is_slowed() {
        let ms = Duration::from_millis;
        let mut under = picture();
        let mut look = FormulaLook::from_path(&super::path(
            "m = minute / 60\nlayer { gray(1, step(px, m*128) * 0.3) }",
            "",
        ))
        .unwrap();
        assert!(look.is_animated() && look.take());
        look.apply(ms(500), &mut under, 0);
        assert_eq!(
            look.due(),
            Some(ms(1500)),
            "the clock alone: a frame a second"
        );
        // 7.5 ms a render (the fake clock) at 100 fps (5 ms): 20 ms frames.
        set_clock(Some(fake_clock));
        let mut look = FormulaLook::from_path(&super::path(
            "loop 4\nlayer add { gray(t/4, 0.2) }",
            "fps=100",
        ))
        .unwrap();
        assert!(look.take());
        let mut t = ms(0);
        for _ in 0..20 {
            look.apply(t, &mut under, 0);
            t = look.due().unwrap();
        }
        set_clock(None);
        assert_eq!(look.gov.delay_ms(10), 20, "100 fps asked, 20 ms frames");
    }

    #[test]
    fn the_glow_fades_towards_the_looks_picture() {
        use crate::canvas::DirtyMap;
        use crate::look::{Glow, GlowLevel};
        // Pixel (0, 0) after a look blit, a darker GIF frame on its row (so
        // the row fades) and one glow step towards `to_look`'s target.
        let run = |to_look: bool| {
            let mut look =
                FormulaLook::from_path(&super::path("layer add { gray(0.25) }", "")).unwrap();
            assert!(look.take());
            let mut under = Canvas::new();
            under.set(0, 0, Rgb::new(40, 40, 40));
            under.set(1, 0, Rgb::new(200, 200, 200));
            under.dirty_mut().mark_all();
            let mut glow = Glow::new(GlowLevel::Long);
            let mut push = DirtyMap::default();
            let out = look.apply(Duration::ZERO, &mut under, 0);
            assert!(glow.frame(out, &mut push));
            out.dirty_mut().clear();
            let lit = look.shown().unwrap().get(0, 0);
            under.set(1, 0, Rgb::new(0, 0, 0));
            let out = look.apply(Duration::from_millis(20), &mut under, 0);
            glow.frame(out, &mut push);
            out.dirty_mut().clear();
            match to_look {
                true => glow.step(look.shown().unwrap(), &mut push),
                false => glow.step(&under, &mut push),
            }
            (lit, glow.shown().unwrap()[0])
        };
        let (lit, kept) = run(true);
        assert_eq!(lit, Rgb::new(104, 104, 104), "the look brightened it");
        assert_eq!(kept, lit, "towards the look's picture it stays");
        let (_, faded) = run(false);
        assert!(
            faded.r < lit.r,
            "towards the GIF alone it fades: the step ran"
        );
    }

    /// Over a GIF too: another Formula sent over the same GIF starts from
    /// its own estimate, a live edit keeps the look's level.
    #[test]
    fn a_look_sent_over_a_look_starts_from_its_own_estimate() {
        let heavy = "loop 4\nlayer add { gray(noise(x*8, y*4, t) + noise(x*3, y*9, t*2), 0.2) }";
        let light = "loop 4\nlayer add { gray(t/4, 0.2) }";
        let open = |src: &str| FormulaLook::from_path(&super::path(src, "")).unwrap();
        assert_eq!(open(heavy).gov.delay_ms(20), 40, "heavy: from its estimate");
        assert_eq!(open(light).gov.delay_ms(20), 20);
        for (how, want) in [(Retune::Play, 20), (Retune::Edit, 40)] {
            let mut look = open(heavy);
            // (Drawing: a look not yet drawn takes any start.)
            look.t0 = Some(Duration::ZERO);
            look.retune(&super::path(light, ""), how).unwrap();
            assert_eq!(look.gov.delay_ms(20), want, "{how:?}");
        }
    }

    #[test]
    fn a_new_files_open_does_not_steer_the_look() {
        let ms = Duration::from_millis;
        set_clock(Some(fake_clock));
        let mut look =
            FormulaLook::from_path(&super::path("loop 4\nlayer add { gray(t/4, 0.2) }", ""))
                .unwrap();
        assert!(look.take());
        let mut under = picture();
        let mut t = ms(0);
        for _ in 0..10 {
            look.apply(t, &mut under, 0);
            t = look.due().unwrap();
        }
        assert_eq!(look.gov.delay_ms(20), 20, "7.5 ms a frame fits 50 fps");
        // A new file: its open (300 ms in the same tick) is left out.
        look.new_file();
        look.apply(t, &mut under, 300_000);
        t = look.due().unwrap();
        look.apply(t, &mut under, 300_000);
        assert_eq!(look.gov.delay_ms(20), 20, "the level is unchanged");
        // Later, a frame that really takes 300 ms slows it.
        t = look.due().unwrap();
        look.apply(t, &mut under, 300_000);
        set_clock(None);
        assert!(look.gov.delay_ms(20) > 20);
    }

    #[test]
    fn over_a_transition_only_its_steps_draw_the_look() {
        // The firmware's loop, a tick a millisecond through a dissolve: a
        // step draws the look (every row the dissolve changed, its own
        // frame when that is due); between steps nothing does. Before
        // `due_between`, the look's own frames were drawn between the
        // steps as well, and the step after one drew every row again.
        use crate::compositor::{Compositor, Kind, Step, Transition, STEP};
        const F: &str = "loop 4\nlayer add { gray(t/4, 0.2) }";
        let ms = Duration::from_millis;
        let mut look = FormulaLook::from_path(&super::path(F, "fps=50")).unwrap();
        assert!(look.take());
        let mut canvas = picture();
        let first = look.apply(ms(990), &mut canvas, 0);
        first.dirty_mut().clear();
        // The look's picture as last drawn (what the panel shows).
        let mut shown = first.as_bytes().to_vec();
        assert_eq!(
            look.due_between(false),
            Some(ms(1010)),
            "its own frames between the file's"
        );
        assert_eq!(look.due_between(true), None);
        let mut c = Compositor::new(Transition::new(Kind::Dissolve, ms(400)));
        c.begin(&canvas, 0);
        // The new file's first frame.
        for p in canvas.as_mut_slice() {
            *p = Rgb::new(255 - p.r, p.g / 2, 255 - p.b);
        }
        canvas.dirty_mut().mark_all();
        c.frame_decoded();
        let (mut steps, mut own, mut between) = (0, 0, 0);
        let mut last_step = None;
        let mut now = ms(1000);
        while c.is_active() {
            if c.step(now, &mut canvas) == Step::Composited {
                if let Some(l) = last_step {
                    assert!(now - l <= STEP, "a step at least every {STEP:?}");
                }
                last_step = Some(now);
                steps += 1;
                let due = look.due();
                let under = c.output_mut().unwrap();
                let snap = under.clone();
                let out = look.apply(now, under, 0);
                if due.is_some_and(|d| d <= now) {
                    // Its own frame, at the grid frame the step is in.
                    own += 1;
                    let t = (now - ms(990)).as_millis() as u32 / 20 * 20;
                    assert!(out.as_bytes() == over(F, t, &snap).as_slice(), "t {t}");
                }
                // Whatever it drew, what changed is marked.
                for (k, (a, b)) in shown.chunks(3).zip(out.as_bytes().chunks(3)).enumerate() {
                    if a != b {
                        assert!(
                            out.dirty().is_dirty(k % 128, k / 128),
                            "pixel {k} not marked"
                        );
                    }
                }
                shown.copy_from_slice(out.as_bytes());
                out.dirty_mut().clear();
            } else if c.is_active() && look.due_between(true).is_some_and(|d| d <= now) {
                between += 1;
            }
            now += ms(1);
        }
        assert_eq!(between, 0, "nothing drawn between the steps");
        assert!(steps >= 19, "{steps} steps");
        assert_eq!(
            own,
            steps - 1,
            "every step but the first (t = 0) is a frame of its own"
        );
        // After it, its own frames between the file's again.
        assert!(look.due_between(c.is_active()).is_some());
    }

    /// The VM's frame of a formula that draws, alone (the effect's case).
    fn drawn(src: &str, ms: u32) -> Vec<u8> {
        let prog = psi::compile(src).unwrap();
        let mut want = vec![0u8; psi::W * psi::H * 3];
        let inputs = psi::Inputs {
            t: psi::Inputs::at_ms(ms),
            ..Default::default()
        };
        psi::render_rows_ink(
            &prog,
            &mut psi::Scratch::<128>::new(),
            Some(&mut psi::Ink::boxed()),
            &inputs,
            &psi::OWN,
            None,
            u32::MAX,
            &mut want,
        );
        want
    }

    const STARS: &str = "loop 2\ndraw { for k < 64 { z = frac(hash(k, 1) - t/2)\nline(64 + (hash(k, 2) - 0.5)*200*z, 16 + (hash(k, 3) - 0.5)*60*z, 64 + (hash(k, 2) - 0.5)*220*z, 16 + (hash(k, 3) - 0.5)*66*z, 0.2, z) } }\npal(ice, ink)";

    #[test]
    fn a_formula_that_draws_plays_as_an_effect_and_retunes() {
        let mut fx = Fx::parse(&path(STARS)).unwrap();
        let mut c = Canvas::new();
        fx.frame(Duration::from_millis(140), &mut c);
        assert_eq!(c.as_bytes(), drawn(STARS, 140).as_slice());
        assert!(c.as_bytes().iter().any(|&b| b > 0), "it draws");
        let Fx::Psi(p) = &mut fx;
        assert!(p.ink.is_some());
        // To one that doesn't draw: the canvas goes; back: it comes again.
        let q = |src: &str| super::path(src, "")[Q..].to_string();
        p.retune_from(&q("gray(x)"), Retune::Edit).unwrap();
        assert!(p.ink.is_none());
        let src = "draw { dot(10, 10) }\ngray(ink)";
        p.retune_from(&q(src), Retune::Edit).unwrap();
        assert!(p.ink.is_some());
        fx.frame(Duration::from_millis(0), &mut c);
        assert_eq!(c.as_bytes(), drawn(src, 0).as_slice());
        // A clone draws the same.
        let mut d = fx.clone();
        let mut c2 = Canvas::new();
        d.frame(Duration::from_millis(0), &mut c2);
        assert_eq!(c.as_bytes(), c2.as_bytes());
    }

    /// A GIF's own Formula reads its GIF: `t` and `gif.t` the GIF's
    /// position (0 at frame 0, counted in the GIF's own time, the time into
    /// the frame on screen held to its delay), `gif.frame`, `gif.loop`,
    /// `since(gif.frame)`. Each frame against the same Formula with those
    /// values written in (a GIF of 4 frames of 250 ms, so every time here
    /// is exact in Q16.16).
    #[test]
    fn a_gifs_own_formula_follows_its_gif() {
        const F: &str = "loop 1\nrgb(ur*0.25 + gif.frame/8, t*0.5 + gif.t*0.25, gif.loop/8 + min(since(gif.frame), 1)*0.5)\n";
        let lit = |frame: &str, t: &str, laps: &str, since: &str| {
            format!("loop 1\nrgb(ur*0.25 + {frame}/8, {t}*0.5 + {t}*0.25, {laps}/8 + min({since}, 1)*0.5)\n")
        };
        let psb = psi::build(F).unwrap();
        let mut look = FormulaLook::for_gif(&psb).unwrap();
        assert!(look.is_gifs() && look.is_animated());
        assert!(look.take());
        let ms = Duration::from_millis;
        let d = ms(250);
        let frame = |pos: u64, loop_at: u64, frame: u32, laps: u32| GifFrame { pos: ms(pos), loop_at: ms(loop_at), frame, laps, delay: d };
        let s10 = Duration::from_secs(10);
        // (when the GIF frame goes up, the frame, when the look draws, what it reads)
        type Step<'a> = (Option<(Duration, GifFrame)>, Duration, [&'a str; 4]);
        let steps: [Step; 5] = [
            (Some((s10, frame(0, 0, 0, 0))), s10, ["0", "0", "0", "0"]),
            (Some((s10 + ms(500), frame(500, 0, 2, 0))), s10 + ms(625), ["2", "0.625", "0", "0.125"]),
            (Some((s10 + ms(1250), frame(1250, 1000, 1, 1))), s10 + ms(1375), ["1", "0.375", "1", "0.125"]),
            // A late next frame: held at the frame's end, never ahead of the GIF.
            (None, s10 + ms(1250) + ms(400), ["1", "0.5", "1", "0.25"]),
            // Frame 0 of the third loop: t starts the loop again.
            (Some((s10 + ms(2250), frame(2000, 2000, 0, 2))), s10 + ms(2250), ["0", "0", "2", "0"]),
        ];
        for (k, (up, at, [f, t, l, since])) in steps.into_iter().enumerate() {
            if let Some((when, g)) = up {
                look.gif_frame(g, when);
            }
            let mut under = picture();
            let got = look.apply(at, &mut under, 0).as_bytes().to_vec();
            assert_eq!(got, over(&lit(f, t, l, since), 0, &picture()), "step {k}");
        }
        // The same Formula as a look (not its GIF's): gif.t is t, gif.frame 0.
        let mut plain = FormulaLook::from_bytes(&psb, "").unwrap();
        assert!(plain.take());
        let mut under = picture();
        let got = plain.apply(Duration::ZERO, &mut under, 0).as_bytes().to_vec();
        assert_eq!(got, over(&lit("0", "0", "0", "32767"), 0, &picture()));
    }

    /// A painting Formula over its GIF (sparks thrown at a frame, by
    /// `since(gif.frame)` and `gif.loop`): one canvas plane, the frames
    /// the VM draws with the GIF's values at set positions, pinned.
    #[test]
    fn a_gifs_own_painting_formula_golden() {
        const F: &str = "loop 1.28\ndraw {\n  age = since(gif.frame)\n  for k < 7 {\n    a = 0.04 + hash(k, gif.loop)*0.4\n    v = 30 + hash(k, 3)*14\n    pset(57 + cos(a)*v*age, 17 - sin(a)*v*age + 60*age*age, pal(fire, 1 - age*3))\n  }\n}\nrgb(ur*(1 + 0.2*sin(t*5)), ug, ub*(1 - 0.2*sin(t*5)))\n";
        let psb = psi::build(F).unwrap();
        let prog = psi::compile(F).unwrap();
        assert!(prog.paint_only());
        let mut look = FormulaLook::for_gif(&psb).unwrap();
        assert_eq!(look.buffer_bytes(), FormulaLook::BUFFER_BYTES + core::mem::size_of::<psi::Ink>());
        assert!(look.take());
        let ms = Duration::from_millis;
        let d = ms(80);
        let mut hashes = Vec::new();
        // Frame 4 of loop 0 and of loop 3, at the blow and 20, 40 and 60 ms on.
        for (laps, base) in [(0u32, 0u64), (3, 3840)] {
            let pos = base + 320;
            let up = Duration::from_secs(5) + ms(pos);
            look.gif_frame(GifFrame { pos: ms(pos), loop_at: ms(base), frame: 4, laps, delay: d }, up);
            for into in [0u64, 20, 40, 60] {
                let mut under = picture();
                let got = look.apply(up + ms(into), &mut under, 0).as_bytes().to_vec();
                let mut inputs = psi::Inputs::default();
                inputs.set_ms(&prog, pos + into);
                inputs.world.set_gif(4, psi::Inputs::at_ms(320 + into as u32), laps, psi::Inputs::at_ms(into as u32), 3);
                let mut want = vec![0u8; psi::W * psi::H * 3];
                psi::render_rows_ink(&prog, &mut psi::Scratch::<128>::new(), Some(&mut psi::Ink::boxed()), &inputs, &psi::OWN, Some(picture().as_bytes()), u32::MAX, &mut want);
                assert_eq!(got, want, "loop {laps}, {into} ms into frame 4");
                hashes.push(crate::sidecar::fnv1a64(crate::sidecar::FNV64_OFFSET, &got));
            }
        }
        // Sparks move with the frame's age, and differ by loop.
        assert!(hashes.windows(2).all(|w| w[0] != w[1]), "{hashes:x?}");
        // (At the blow, age 0, every loop's sparks are at the anvil.)
        assert_eq!(hashes[0], hashes[4]);
        assert_eq!(
            hashes,
            [
                0x40433ea3d137d211,
                0xa6c917b04e0b9b4c,
                0x3827c91c0be26666,
                0xc1f40b5d44e384dc,
                0x40433ea3d137d211,
                0x5f4ffdb5b459a3f1,
                0x68b669599c4f1d12,
                0x5372b67fd6897be5,
            ],
            "{hashes:#x?}"
        );
    }

    /// The verdicts kept for looks: by key, the oldest forgotten first, a
    /// later verdict for the same key in its place; none for key 0.
    #[test]
    fn a_looks_jit_verdict_is_kept() {
        let mut v = Verdicts::new();
        assert_eq!(v.get(5), None);
        v.set(5, true);
        v.set(7, false);
        assert_eq!((v.get(5), v.get(7)), (Some(true), Some(false)));
        v.set(5, false);
        assert_eq!(v.get(5), Some(false));
        v.set(0, true);
        assert_eq!(v.get(0), None);
        for k in 100..116 {
            v.set(k, true);
        }
        assert_eq!((v.get(5), v.get(7)), (None, None), "forgotten");
        assert_eq!(v.get(115), Some(true));
        assert!(!Choice::kernel_won().trialing() && Choice::kernel_won().kernel_draws(false));
        // A look's key is its compiled bytes'.
        let psb = psi::build("loop 1\nrgb(ur, ug, gif.t)").unwrap();
        assert_eq!(FormulaLook::for_gif(&psb).unwrap().key(), jit_key(&psb));
    }

    #[test]
    fn a_look_that_draws_takes_its_canvas() {
        let under = picture();
        let src = as_look(STARS, "screen", 60);
        let mut look = FormulaLook::from_path(&super::path(&src, "")).unwrap();
        assert_eq!(look.buffer_bytes(), FormulaLook::BUFFER_BYTES + core::mem::size_of::<psi::Ink>());
        assert!(look.take());
        let mut c = picture();
        let out = look.apply(Duration::ZERO, &mut c, 0);
        assert_eq!(out.as_bytes(), over_prog(&psi::look::compose(STARS, "screen", 60).unwrap(), 0, &under).as_slice());
        // Retuned to a look that doesn't draw: the canvas goes.
        let plain = as_look("gray(x)", "screen", 40);
        look.retune(&super::path(&plain, ""), Retune::Edit).unwrap();
        assert_eq!(look.buffer_bytes(), FormulaLook::BUFFER_BYTES);
        assert!(look.held.as_ref().unwrap().ink.is_none());
        look.retune(&super::path(&src, ""), Retune::Edit).unwrap();
        assert!(look.held.as_ref().unwrap().ink.is_some());
        // One that paints and draws lines counts its paint plane too (the
        // take by need, `heap_hold`): what it holds is what it says.
        let painter = as_look("draw { circfill(64, 16, 10, #f00)\n  line(0, 0, 9, 9, 1) }\nrgb(ur + ink, ug, ub)", "screen", 60);
        let mut p = FormulaLook::from_path(&super::path(&painter, "")).unwrap();
        let both = FormulaLook::BUFFER_BYTES + core::mem::size_of::<psi::Ink>() + core::mem::size_of::<psi::Plane>();
        assert_eq!(p.buffer_bytes(), both);
        assert!(p.take());
        assert!(p.held.as_ref().unwrap().ink.as_ref().unwrap().1.is_some());
        // One that only paints: one plane, 4 KB less.
        let sparks = as_look("draw { circfill(64, 16, 10, #f00) }\nrgb(ur, ug, ub)", "screen", 60);
        let mut s = FormulaLook::from_path(&super::path(&sparks, "")).unwrap();
        assert_eq!(s.buffer_bytes(), both - core::mem::size_of::<psi::Plane>());
        assert!(s.take());
        assert!(s.held.as_ref().unwrap().ink.as_ref().unwrap().1.is_none());
    }

    /// The built-in effects' rasteriser, from before they were Formulas
    /// (`fx::line`, 2026-10-27): Bresenham, the brightness in 16.16 and
    /// eight steps, clipped, writing only pixels that differ.
    fn reference_line(canvas: &mut Canvas, a: (i32, i32, i32), b: (i32, i32, i32), c: Rgb) {
        use crate::canvas::{HEIGHT, WIDTH};
        let (x1, y1) = (b.0, b.1);
        let (dx, dy) = ((x1 - a.0).abs(), -(y1 - a.1).abs());
        let (sx, sy) = (if a.0 < x1 { 1 } else { -1 }, if a.1 < y1 { 1 } else { -1 });
        let steps = dx.max(-dy).max(1);
        let (mut x, mut y, mut err) = (a.0, a.1, dx + dy);
        let mut shades = [Rgb::BLACK; 8];
        for (i, s) in shades.iter_mut().enumerate() {
            *s = crate::fx::scale(c, 32 * i as u32 + 32);
        }
        let mut k = a.2.clamp(0, 255) << 16;
        let dk = ((b.2.clamp(0, 255) << 16) - k) / steps;
        for _ in 0..1024 {
            if (0..WIDTH as i32).contains(&x) && (0..HEIGHT as i32).contains(&y) {
                let (ux, uy) = (x as usize, y as usize);
                let col = shades[(k >> 21) as usize & 7];
                if canvas.get(ux, uy) != col {
                    canvas.set(ux, uy, col);
                }
            }
            if x == x1 && y == y1 {
                break;
            }
            k += dk;
            let e2 = 2 * err;
            if e2 >= dy {
                err += dy;
                x += sx;
            }
            if e2 <= dx {
                err += dx;
                y += sy;
            }
        }
    }

    /// Psi's `line` is the built-in effects' rasteriser: the same pixels
    /// for any two ends (both count rows down from the top), off the
    /// panel too.
    #[test]
    fn psi_lines_are_the_effects_lines() {
        let mut r = 0x9e37_79b9u32;
        for _ in 0..400 {
            let mut n = |lo: i32, hi: i32| {
                r ^= r << 13;
                r ^= r >> 17;
                r ^= r << 5;
                lo + (r % (hi - lo + 1) as u32) as i32
            };
            let (x0, y0, x1, y1) = (n(-40, 170), n(-20, 50), n(-40, 170), n(-20, 50));
            let mut c = Canvas::new();
            reference_line(
                &mut c,
                (x0, y0, 255),
                (x1, y1, 255),
                Rgb::new(255, 255, 255),
            );
            let src = format!("draw {{ line({x0}, {y0}, {x1}, {y1}) }}\ngray(ink)");
            let want = drawn(&src, 0);
            for (k, (a, b)) in c.as_bytes().chunks(3).zip(want.chunks(3)).enumerate() {
                assert_eq!(a[0] > 0, b[0] > 0, "{x0},{y0} -> {x1},{y1}: pixel {k}");
            }
        }
    }

    /// A formula that draws but lost its canvas (a clone made when the heap
    /// hadn't 4 KB) asks for it again in `frame` and then draws as it
    /// should; with a clock, once a second, not every frame.
    /// The still cache through the effect: taken on the first frame, the
    /// same frames as without it, let go when the gate says, asked again
    /// once a second when refused (every frame without a clock).
    #[test]
    fn a_formulas_still_cache_changes_no_frame_and_gives_way() {
        let src =
            "loop 2\nd = 1/len(px - 63.5, (15.5 - py)*2)\ngray(frac(d*8 + t/2) * step(0.02, d))";
        let mut fx = PsiFx::from_query(&path(src)[Q..]).unwrap();
        assert_eq!(fx.prog.still_lanes(), 1);
        assert!(!fx.still.is_held(), "nothing taken at open");
        let mut c = Canvas::new();
        let want = |ms: u32| {
            let mut out = vec![0u8; PIXELS * 3];
            let p = psi::compile_plain(src).unwrap();
            let inputs = psi::Inputs {
                t: psi::Inputs::at_ms(ms),
                ..Default::default()
            };
            psi::render(
                &p,
                &mut psi::Scratch::<128>::new(),
                &inputs,
                &psi::OWN,
                &mut out,
            );
            out
        };
        for (k, ms) in [0u32, 20, 40, 1000, 1980].into_iter().enumerate() {
            fx.frame(Duration::from_millis(ms.into()), &mut c);
            assert!(fx.still.is_held() && still_held() == 16384, "frame {k}");
            assert!(c.as_bytes() == want(ms).as_slice(), "frame {k} at {ms} ms");
        }
        // The gate says no: given back at the next frame, drawn the same.
        set_still_gate(Some(|_| false));
        fx.frame(Duration::from_millis(60), &mut c);
        assert!(!fx.still.is_held() && still_held() == 0);
        assert!(c.as_bytes() == want(60).as_slice());
        // Yes again: taken (no clock here, so at once).
        set_still_gate(Some(|_| true));
        fx.frame(Duration::from_millis(80), &mut c);
        assert!(fx.still.is_held());
        assert!(c.as_bytes() == want(80).as_slice());
        // A live edit to another formula with one value keeps the lanes and
        // draws the new one (the cache checks whose values it holds).
        let other = "loop 2\nd = 1/len(px - 60, (15.5 - py)*3)\ngray(frac(d*8 - t/2))";
        fx.retune_from(&path(other)[Q..], Retune::Edit).unwrap();
        assert!(fx.still.is_held());
        fx.frame(Duration::from_millis(100), &mut c);
        let mut out = vec![0u8; PIXELS * 3];
        let inputs = psi::Inputs {
            t: psi::Inputs::at_ms(100),
            ..Default::default()
        };
        psi::render(
            &psi::compile_plain(other).unwrap(),
            &mut psi::Scratch::<128>::new(),
            &inputs,
            &psi::OWN,
            &mut out,
        );
        assert!(c.as_bytes() == out.as_slice());
        // A live edit of a table's entries only (the same steps): the
        // lanes stay, the values are kept again, never drawn stale.
        let ta = "loop 4\ntable T = 0.1, 0.5, 0.9, 0.3\nk = T[floor(len(px - 63.5, (15.5 - py)*2)/8)]\ngray(frac(k + t/4))";
        let tb = "loop 4\ntable T = 0.9, 0.2, 0.1, 0.6\nk = T[floor(len(px - 63.5, (15.5 - py)*2)/8)]\ngray(frac(k + t/4))";
        fx.retune_from(&path(ta)[Q..], Retune::Edit).unwrap();
        fx.frame(Duration::from_millis(120), &mut c);
        fx.frame(Duration::from_millis(140), &mut c);
        assert!(fx.still.is_held());
        fx.retune_from(&path(tb)[Q..], Retune::Edit).unwrap();
        assert!(fx.still.is_held());
        fx.frame(Duration::from_millis(160), &mut c);
        let inputs = psi::Inputs {
            t: psi::Inputs::at_ms(160),
            ..Default::default()
        };
        psi::render(
            &psi::compile_plain(tb).unwrap(),
            &mut psi::Scratch::<128>::new(),
            &inputs,
            &psi::OWN,
            &mut out,
        );
        assert!(
            c.as_bytes() == out.as_slice(),
            "a table-only edit drew stale values"
        );
        // One without values lets them go.
        fx.retune_from(&path("gray(x)")[Q..], Retune::Edit).unwrap();
        assert!(!fx.still.is_held());
        set_still_gate(None);
        drop(fx);
        assert_eq!(still_held(), 0);
    }

    #[test]
    fn a_formula_without_its_canvas_asks_again() {
        let mut fx = Fx::parse(&path(STARS)).unwrap();
        let Fx::Psi(p) = &mut fx;
        p.ink = None;
        let mut c = Canvas::new();
        fx.frame(Duration::from_millis(140), &mut c);
        assert_eq!(c.as_bytes(), drawn(STARS, 140).as_slice());
        // With a clock: refused just now (a fake: a time 0.5 s after it),
        // not asked again until a second has passed.
        fn half() -> u32 {
            1_500_000
        }
        set_clock(Some(half));
        let Fx::Psi(p) = &mut fx;
        p.ink = None;
        p.ink_tried = 1_000_001;
        fx.frame(Duration::from_millis(140), &mut c);
        let Fx::Psi(p) = &mut fx;
        assert!(p.ink.is_none(), "asked again within the second");
        p.ink_tried = 400_001;
        fx.frame(Duration::from_millis(140), &mut c);
        set_clock(None);
        let Fx::Psi(p) = &fx;
        assert!(p.ink.is_some(), "asked again after it");
    }

    /// A look's partial redraws (the rows its GIF changed) don't run the
    /// draw stage: its time is the rows', not the lines'.
    #[test]
    fn a_looks_partial_redraw_does_not_draw_again() {
        let src = as_look(STARS, "screen", 60);
        let mut look = FormulaLook::from_path(&super::path(&src, "")).unwrap();
        assert!(look.take());
        let mut c = picture();
        look.apply(Duration::ZERO, &mut c, 0);
        let before = look.held.as_ref().unwrap().ink.as_ref().unwrap().0;
        // Poison the canvas: a partial redraw shows the poison (not drawn
        // again), the next frame of its own draws it fresh.
        look.held.as_mut().unwrap().ink.as_mut().unwrap().0.fill(0);
        let mut c = picture();
        c.dirty_mut().clear();
        c.dirty_mut().mark_span(5, 0, crate::canvas::WIDTH);
        let _ = look.apply(Duration::from_millis(1), &mut c, 0);
        assert!(look
            .held
            .as_ref()
            .unwrap()
            .ink
            .as_ref()
            .unwrap()
            .0
            .iter()
            .all(|&b| b == 0));
        look.redraw();
        let mut c = picture();
        let _ = look.apply(Duration::from_millis(2), &mut c, 0);
        assert_eq!(look.held.as_ref().unwrap().ink.as_ref().unwrap().0, before);
    }

}
