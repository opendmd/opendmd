//! Racing the beam's player side, hardware aside: a Formula's raced
//! frame planned ([`crate::scan::Beam`]), each pair written in its window
//! as the player draws it, and with `panel_split` its halves a refresh
//! apart ([`crate::scan::Split`]). The firmware's `panel::beam` hooks are
//! this over [`RaceIo`] (the scan position, the clock, the scheduler's
//! sleep and the DMA writers); the tests run it over a simulated scan.
//!
//! One instance, the main task's: no lock (the counters, [`BeamStats`],
//! are atomics, read by the status).

use crate::canvas::DirtyMap;
use crate::scan::{race_split, second_room, Beam, Lags, Pacing, Reading, Split, SplitRace, BURST_SLACK_US, PAIRS};
use std::sync::atomic::{AtomicU32, Ordering::Relaxed};

/// What the racer needs of the panel.
pub trait RaceIo {
    /// The scan position now (`None`: it can't be read).
    fn read_scan(&mut self) -> Option<Reading>;
    /// A microsecond clock (wrapping), the one the readings carry.
    fn now_us(&mut self) -> u32;
    /// Sleep `ticks` scheduler ticks of 1 ms: wakes between `ticks - 1`
    /// and `ticks` ms later (never sooner), plus the scheduler's latency.
    fn sleep_ticks(&mut self, ticks: u32);
    /// One turn of a busy wait.
    fn spin(&mut self);
    /// Write the pixels `dirty` marks of rows `p` and `p + 16` from
    /// `bytes` (the canvas, packed RGB888) to the panel.
    fn write_pair(&mut self, bytes: &[u8], dirty: &DirtyMap, p: usize);
    /// Write the pixels `dirty` marks of row `y` alone.
    fn write_row(&mut self, bytes: &[u8], dirty: &DirtyMap, y: usize);
}

/// A top row told ([`Racer::pair`]; `psi::BEAM_TOP`).
pub const BEAM_TOP: usize = 1 << 8;

/// What one pair's write is allowed in the plan at the default timing
/// (µs): ~74 measured for a full pair, plus the scan reading's error (a
/// descriptor, up to ~102 µs at 10 MHz). At another row time
/// [`crate::scan::Pacing::race_write_us`] (the error follows the row time).
pub const WRITE_US: u32 = 180;
pub const WRITE_US_TINTED: u32 = 330;
/// Kept from a slot's edges (the pacer's `SYNC_MARGIN_US`).
pub const MARGIN_US: u32 = 30;

/// [`Split::Second`]'s hysteresis: entered after this many frames in a
/// row with room for the pass ([`second_room`]), left on the first
/// without, and not entered again for [`SECOND_OUT`] frames: a Formula
/// near the line does not have its bottom half shown a refresh after its
/// top one frame and with it the next.
pub const SECOND_IN: u32 = 8;
pub const SECOND_OUT: u32 = 64;

/// How far past the scan's pace (µs of rows) the plan takes the measured
/// lags in full ([`Racer::lags_for`]; in proportion before).
pub const BLEND_US: u32 = 1_500;

/// At a fast refresh, a Formula's first raced frames run from cold caches
/// (its code and data just loaded): their timings are not learned
/// ([`Racer::fits`] would refuse it for slow rows it has not).
pub const LEARN_SKIP: u32 = 4;

/// Blitted frames before a Formula is raced again ([`Racer::fits`]).
pub const BLIT_DWELL: u32 = 128;

/// [`Racer::pass_step`] spins for a burst due within this (µs) rather
/// than have the loop sleep and wake for it.
pub const PASS_SPIN_US: u32 = 400;

/// A pair whose top row and waiting bottom row together mark this many
/// pixels or more goes up whole ([`Racer::pair`]): one
/// `hub75_draw_row_pair` (~74 µs) costs less than their spans (~0.5 µs a
/// pixel and ~1 µs a span).
pub const PAIR_PX: u32 = 150;

/// The counters since boot (`/api/status` `scan.beam`, [`BeamStats::json`]).
pub struct BeamStats {
    pub frames: AtomicU32,
    pub late_frames: AtomicU32,
    pub late_pairs: AtomicU32,
    pub late_starts: AtomicU32,
    pub retargets: AtomicU32,
    pub waits: AtomicU32,
    pub pair_waits: AtomicU32,
    pub wait_us: AtomicU32,
    pub write_us: AtomicU32,
    pub pair_us: AtomicU32,
    pub first_us: AtomicU32,
    pub last_us: AtomicU32,
    pub unread: AtomicU32,
    pub split_on: AtomicU32,
    pub carried: AtomicU32,
    pub second: AtomicU32,
    pub heavy: AtomicU32,
    pub whole_pairs: AtomicU32,
    pub bursts: AtomicU32,
    pub split_late: AtomicU32,
    pub pass_us: AtomicU32,
    pub pass_write_us: AtomicU32,
    pub spin_us: AtomicU32,
    pub flushes: AtomicU32,
    /// Bottom rows a second pass had not written when the next frame
    /// began (they went up with its pairs, a refresh or more late).
    pub pass_missed: AtomicU32,
    /// Frames sent whole for the loop's sake (a settings write, a turn's
    /// end coming: [`Racer::whole_next`]).
    pub whole_for_loop: AtomicU32,
    /// Starts past their window's late edge right after a pass step that
    /// ran past the loop's planned wake (what a pass running over causes;
    /// not a frame's own overrun).
    pub late_after_pass: AtomicU32,
    /// Second passes cut short by the scan lost (their rows written at
    /// once).
    pub pass_lost: AtomicU32,
    /// Frames the scan would have overtaken, drawn whole and blitted on
    /// the refresh grid instead of raced ([`Racer::fits`]).
    pub blitted: AtomicU32,
    /// Changes between raced and blitted frames ([`Racer::fits`]).
    pub mode_flips: AtomicU32,
    /// How the pairs lag the scan's pace ([`Lags`], the running means, µs;
    /// as `i32` bits).
    pub lag_lo: AtomicU32,
    pub lag_hi: AtomicU32,
    /// The interval between a Formula's frames as shown (raced: their
    /// target refreshes; blitted: their paced blit's), in tenths of a
    /// refresh: frames, sum, sum of squares (wrapping), and the longest
    /// since the last [`BeamStats::json`] ([`Racer::shown`]).
    pub iv_n: AtomicU32,
    pub iv_sum: AtomicU32,
    pub iv_sumsq: AtomicU32,
    pub iv_max: AtomicU32,
}

impl Default for BeamStats {
    fn default() -> Self {
        Self::new()
    }
}

impl BeamStats {
    pub const fn new() -> Self {
        BeamStats {
            frames: AtomicU32::new(0),
            late_frames: AtomicU32::new(0),
            late_pairs: AtomicU32::new(0),
            late_starts: AtomicU32::new(0),
            retargets: AtomicU32::new(0),
            waits: AtomicU32::new(0),
            pair_waits: AtomicU32::new(0),
            wait_us: AtomicU32::new(0),
            write_us: AtomicU32::new(0),
            pair_us: AtomicU32::new(0),
            first_us: AtomicU32::new(0),
            last_us: AtomicU32::new(0),
            unread: AtomicU32::new(0),
            split_on: AtomicU32::new(0),
            carried: AtomicU32::new(0),
            second: AtomicU32::new(0),
            heavy: AtomicU32::new(0),
            whole_pairs: AtomicU32::new(0),
            bursts: AtomicU32::new(0),
            split_late: AtomicU32::new(0),
            pass_us: AtomicU32::new(0),
            pass_write_us: AtomicU32::new(0),
            spin_us: AtomicU32::new(0),
            flushes: AtomicU32::new(0),
            pass_missed: AtomicU32::new(0),
            whole_for_loop: AtomicU32::new(0),
            late_after_pass: AtomicU32::new(0),
            pass_lost: AtomicU32::new(0),
            blitted: AtomicU32::new(0),
            mode_flips: AtomicU32::new(0),
            lag_lo: AtomicU32::new(0),
            lag_hi: AtomicU32::new(0),
            iv_n: AtomicU32::new(0),
            iv_sum: AtomicU32::new(0),
            iv_sumsq: AtomicU32::new(0),
            iv_max: AtomicU32::new(0),
        }
    }

    /// `{"frames","late_frames","late_pairs","late_starts","retargets",
    /// "waits","pair_waits","wait_us","write_us","pair_us","first_us",
    /// "last_us","unread","split":{…},"blitted","mode_flips","lag_lo",
    /// "lag_hi","interval":{n,sum,sumsq,max}}` (docs/api.md `scan.beam`;
    /// `interval.max` since the last call).
    pub fn json(&self) -> String {
        let l = |a: &AtomicU32| a.load(Relaxed);
        format!(
            r#"{{"frames":{},"late_frames":{},"late_pairs":{},"late_starts":{},"retargets":{},"waits":{},"pair_waits":{},"wait_us":{},"write_us":{},"pair_us":{},"first_us":{},"last_us":{},"unread":{},"split":{{"on":{},"carried":{},"second":{},"heavy":{},"whole_pairs":{},"bursts":{},"late":{},"pass_us":{},"pass_write_us":{},"spin_us":{},"flushes":{},"pass_missed":{},"whole_for_loop":{},"late_after_pass":{},"pass_lost":{}}},"blitted":{},"mode_flips":{},"lag_lo":{},"lag_hi":{},"interval":{{"n":{},"sum":{},"sumsq":{},"max":{}}}}}"#,
            l(&self.frames),
            l(&self.late_frames),
            l(&self.late_pairs),
            l(&self.late_starts),
            l(&self.retargets),
            l(&self.waits),
            l(&self.pair_waits),
            l(&self.wait_us),
            l(&self.write_us),
            l(&self.pair_us),
            l(&self.first_us),
            l(&self.last_us),
            l(&self.unread),
            l(&self.split_on) != 0,
            l(&self.carried),
            l(&self.second),
            l(&self.heavy),
            l(&self.whole_pairs),
            l(&self.bursts),
            l(&self.split_late),
            l(&self.pass_us),
            l(&self.pass_write_us),
            l(&self.spin_us),
            l(&self.flushes),
            l(&self.pass_missed),
            l(&self.whole_for_loop),
            l(&self.late_after_pass),
            l(&self.pass_lost),
            l(&self.blitted),
            l(&self.mode_flips),
            l(&self.lag_lo) as i32,
            l(&self.lag_hi) as i32,
            l(&self.iv_n),
            l(&self.iv_sum),
            l(&self.iv_sumsq),
            self.iv_max.swap(0, Relaxed),
        )
    }
}

#[derive(Clone, Copy, Debug)]
struct Frame {
    beam: Beam,
    err: i32,
    /// The clock when drawing started (after any wait for the window).
    start: u32,
    /// µs waited for the scan: at the start, for pairs and in the pass.
    waited: u32,
    pair_waited: u32,
    first: u32,
    last: u32,
    /// It hitched (`Racer::end`'s fourth): its start was late for its
    /// window (moved to the next refresh with one to spare, else its first
    /// pairs at risk), or, at a fast refresh, it started a quarter refresh
    /// behind.
    hitch: bool,
    /// Its rows were expected slower than the scan: their lags are
    /// measured ([`Lags`]).
    slow: bool,
    /// How its pairs lagged the scan's pace ([`Lags`]: `ready - p R`).
    lag_lo: i32,
    lag_hi: i32,
    late: bool,
}

/// [`Split::Second`]'s hysteresis ([`SECOND_IN`], [`SECOND_OUT`]).
#[derive(Clone, Copy, Debug, Default)]
struct Hysteresis {
    run: u32,
    out: u32,
    on: bool,
}

impl Hysteresis {
    fn next(&mut self, room: bool) -> bool {
        if !room {
            if self.on {
                self.out = SECOND_OUT;
            }
            self.on = false;
            self.run = 0;
            return false;
        }
        if self.out > 0 {
            self.out -= 1;
            return false;
        }
        self.run = self.run.saturating_add(1);
        self.on |= self.run >= SECOND_IN;
        self.on
    }
}

/// [`mean`] for a lag (µs, either sign).
fn mean_i(m: i32, v: i32) -> i32 {
    m - m / 4 + v / 4
}

fn mean(m: u32, v: u32) -> u32 {
    if m == 0 {
        v
    } else {
        m - m / 4 + v / 4
    }
}

/// The racer (see the module).
pub struct Racer {
    stats: &'static BeamStats,
    /// One row pair's scan time (0: the scan can't be read, nothing
    /// raced).
    row_us: u32,
    tinted: bool,
    frame: Option<Frame>,
    /// When the first and the last pair were written after a frame's
    /// start (µs, waits left out): running means, 1/4 a frame (0: none
    /// yet). What the plan aims the start with.
    first_us: u32,
    last_us: u32,
    /// How the pairs lagged the scan's pace ([`Lags`]): running means, 1/4
    /// a frame, and the unevenness they showed beyond an even pace from
    /// the first pair to the last (`None`: none yet).
    lags: Option<Lags>,
    /// The governor's estimate the frames measured above were planned
    /// with (a running mean): what [`Racer::fits`] scales them by.
    est_seen: u32,
    /// Frames sent through the blit in a row ([`Racer::fits`]; 0: raced).
    blitting: u32,
    /// How many blitted frames must pass before racing again: [`BLIT_DWELL`],
    /// doubled each time a raced frame with slow rows came late.
    dwell: u32,
    /// The last frame planned had rows slower than the scan, and a frame
    /// like it came late: blit the next ones.
    slow_now: bool,
    slow_late: bool,
    /// The last [`Racer::fits`] answer (for [`BeamStats::mode_flips`]).
    last_fit: bool,
    /// The frame this tick goes through the blit ([`Racer::take_blit_whole`]).
    blit_whole: bool,
    /// When the last frame was shown (µs clock; 0: none since the start).
    last_shown: u32,
    /// Frames raced since the Formula started ([`LEARN_SKIP`]).
    raced: u32,
    /// Frames raced since it last came back from the blit (`u32::MAX`:
    /// never blitted).
    raced_since_blit: u32,
    /// `panel_split` for raced frames: the halves a refresh apart, and
    /// the bottom rows still waiting.
    split: bool,
    race: SplitRace,
    hyst: Hysteresis,
    /// The clock when bottom rows were last left waiting (for the next
    /// frame, or the pass).
    kept_at: u32,
    /// The second pass still to run ([`Racer::pass_step`]): the frame's
    /// beam.
    pass: Option<Beam>,
    /// The last frame's second pass ran past the loop's planned wake
    /// ([`Racer::pass_overran`]).
    overran: bool,
    /// Frames still to send whole for the loop ([`Racer::whole_next`]).
    whole: u32,
    /// How late (µs) the loop's tick for the next frame is against its
    /// due time ([`Racer::set_behind`]; taken by its start).
    behind: u32,
}

impl Racer {
    pub const fn new(stats: &'static BeamStats) -> Self {
        Racer {
            stats,
            row_us: 0,
            tinted: false,
            frame: None,
            first_us: 0,
            last_us: 0,
            lags: None,
            est_seen: 0,
            blitting: 0,
            dwell: BLIT_DWELL,
            slow_now: false,
            slow_late: false,
            last_fit: true,
            blit_whole: false,
            last_shown: 0,
            raced: 0,
            raced_since_blit: u32::MAX,
            split: false,
            race: SplitRace::new(),
            hyst: Hysteresis { run: 0, out: 0, on: false },
            kept_at: 0,
            pass: None,
            overran: false,
            whole: 0,
            behind: 0,
        }
    }

    /// The panel's scan (row pair µs, 0: none) and look; forgets
    /// everything else but the split setting.
    pub fn set(&mut self, row_us: u32, tinted: bool) {
        self.row_us = row_us;
        self.tinted = tinted;
        self.frame = None;
        self.first_us = 0;
        self.last_us = 0;
        self.forget_formula();
        self.race = SplitRace::new();
        self.hyst = Hysteresis::default();
        self.pass = None;
        self.overran = false;
        self.whole = 0;
    }

    /// A new Formula (or another over it): what the racer learned of the
    /// last one's frames goes.
    fn forget_formula(&mut self) {
        self.first_us = 0;
        self.last_us = 0;
        self.lags = None;
        self.est_seen = 0;
        self.blitting = 0;
        self.dwell = BLIT_DWELL;
        self.slow_now = false;
        self.slow_late = false;
        self.last_fit = true;
        self.blit_whole = false;
        self.last_shown = 0;
        self.raced = 0;
        self.raced_since_blit = u32::MAX;
    }

    pub fn set_tinted(&mut self, tinted: bool) {
        self.tinted = tinted;
    }

    /// `panel_split` for raced frames (what still waits goes up with the
    /// next frame, whole, when it is turned off).
    pub fn set_split(&mut self, on: bool) {
        self.split = on;
        self.stats.split_on.store(u32::from(on), Relaxed);
    }

    fn cycle(&self) -> u32 {
        self.row_us * PAIRS as u32
    }

    fn write_budget(&self) -> u32 {
        Pacing::new(self.row_us).race_write_us(self.tinted)
    }

    /// The bottom rows waiting (bit `k` = pair `k`; tests).
    pub fn waiting(&self) -> u16 {
        self.race.bottoms.mask()
    }

    /// The last frame's split (tests).
    pub fn mode(&self) -> Split {
        self.race.mode()
    }

    /// Bottom rows still waiting given back to `dirty` (the next blit
    /// writes them): `now`, or once their next frame is two refreshes
    /// overdue. True if any were.
    pub fn flush_into<I: RaceIo>(&mut self, io: &mut I, dirty: &mut DirtyMap, now: bool) -> bool {
        if self.race.bottoms.is_empty() {
            return false;
        }
        let overdue = io.now_us().wrapping_sub(self.kept_at) > 2 * self.cycle() + 1_000;
        if !now && !overdue {
            return false;
        }
        self.race.bottoms.give_all(dirty);
        self.pass = None;
        self.stats.flushes.fetch_add(1, Relaxed);
        true
    }

    /// The loop's tick for the coming frame is `us` late against its due
    /// time (the frame grid keeps its times: the next is due that much
    /// sooner after it).
    pub fn set_behind(&mut self, us: u32) {
        self.behind = us;
    }

    /// Bottom rows wait (for the next frame or the pass).
    pub fn waiting_any(&self) -> bool {
        !self.race.bottoms.is_empty()
    }

    /// Send the next `n` raced frames whole (nothing left waiting after
    /// them): the loop has work coming that a pass or rows carried to the
    /// next frame would collide with (a settings write, a turn's end).
    pub fn whole_next(&mut self, n: u32) {
        self.whole = self.whole.max(n);
    }

    /// `fx_psi::BeamHooks::begin`: can this frame be raced (the scan
    /// read)? The refresh (µs).
    pub fn begin<I: RaceIo>(&mut self, io: &mut I) -> Option<u32> {
        self.frame = None;
        // A pass not done by now: its rows go up with this frame's pairs.
        if self.pass.take().is_some() {
            self.stats.pass_missed.fetch_add(self.race.bottoms.mask().count_ones(), Relaxed);
        }
        // (Not split until `start` plans it: a frame that is not raced
        // after all sends its pairs whole, what waited with them.)
        self.race.begin(Split::Off);
        self.blit_whole = false;
        if self.row_us == 0 {
            return None;
        }
        if io.read_scan().is_none() {
            self.stats.unread.fetch_add(1, Relaxed);
            return None;
        }
        Some(self.cycle())
    }

    /// Wait `us`: whole ticks asleep while more than 1.5 ms is left, then
    /// a spin on the clock. Returns the µs waited.
    #[cold]
    #[inline(never)]
    fn wait_for<I: RaceIo>(io: &mut I, us: u32) -> u32 {
        let t = io.now_us();
        loop {
            let gone = io.now_us().wrapping_sub(t);
            if gone >= us {
                return gone;
            }
            if us - gone > 1_500 {
                io.sleep_ticks(1);
            } else {
                io.spin();
            }
        }
    }

    /// `fx_psi::BeamHooks::start`: the rows start (the frame's steps and
    /// draw stage done), the frame expected to take `est_us` and held
    /// `frames` refreshes, the loop's work before it `pre_us` on average
    /// (from its wake): the race planned from here, and the split. True
    /// when its pairs are to be told through [`Racer::pair_lags`] (rows
    /// that may be slower than the scan: their lags measured), else
    /// [`Racer::pair`].
    pub fn start<I: RaceIo>(&mut self, io: &mut I, est_us: u32, frames: u32, pre_us: u32) -> bool {
        let Some(now) = io.read_scan() else {
            self.stats.unread.fetch_add(1, Relaxed);
            return false;
        };
        let write = self.write_budget();
        self.est_seen = mean(self.est_seen, est_us);
        // Measured, else from the governor's mean (a frame's render is at
        // least its pairs' writes).
        let last = if self.last_us > 0 { self.last_us } else { est_us.max(PAIRS as u32 * write) };
        let first = if self.first_us > 0 { self.first_us } else { last / PAIRS as u32 };
        self.slow_now = Lags::slow(self.row_us, first, last);
        // At the default timing, rows at least as fast as the scan: the
        // code before fast refresh, apart, so the once-a-frame code a light
        // Formula runs from flash is no more than it was (fast refresh 1 on
        // the spare: f1.6's frame 2.8 % dearer at 125 Hz with the whole of
        // this inline, its rows' planning cold in the flash cache each
        // frame). The same plan as below (an even pace's lags), no hitch.
        if !self.slow_now && !Pacing::new(self.row_us).fast() {
            self.start_default(io, now, write, first, last, frames, pre_us);
            return false;
        }
        self.start_general(io, now, write, first, last, frames, pre_us)
    }

    /// [`Racer::start`] at the default timing with rows at least as fast as
    /// the scan: the plan before fast refresh ([`Beam::plan`]).
    #[inline(never)]
    #[allow(clippy::too_many_arguments)]
    fn start_default<I: RaceIo>(&mut self, io: &mut I, now: Reading, write: u32, first: u32, last: u32, frames: u32, pre_us: u32) {
        let plan = Beam::plan(self.row_us, now, first, last, write, MARGIN_US, frames >= 2);
        self.begin_frame(io, plan, frames, last, pre_us, false, false);
    }

    /// [`Racer::start`] at a fast refresh, or for rows slower than the
    /// scan: the general window, hitches, moved frames.
    #[inline(never)]
    #[allow(clippy::too_many_arguments)]
    fn start_general<I: RaceIo>(&mut self, io: &mut I, now: Reading, write: u32, first: u32, last: u32, frames: u32, pre_us: u32) -> bool {
        // At a fast refresh a frame every refresh has a refresh to spare
        // too: a start past its window waits for the next refresh (shown a
        // refresh late, the frame before held one more) rather than writing
        // its first pairs under the scan.
        let fast = Pacing::new(self.row_us).fast();
        let plan = Beam::plan_lags(self.row_us, now, self.lags_for(first, last), write, MARGIN_US, frames >= 2 || fast);
        let slow = self.slow_now || (fast && self.lags.is_none());
        self.begin_frame(io, plan, frames, last, pre_us, fast, slow);
        slow
    }

    /// The frame planned (`plan`): its split, its wait, its record. `fast`:
    /// a fast refresh's (hitches, moved frames); `slow`: its pairs' lags
    /// noted ([`Racer::pair_lags`]).
    #[inline(always)]
    #[allow(clippy::too_many_arguments)]
    fn begin_frame<I: RaceIo>(&mut self, io: &mut I, plan: crate::scan::BeamPlan, frames: u32, last: u32, pre_us: u32, fast: bool, slow: bool) {
        // The second pass only with room for it and the next frame's
        // start, steadily (`Hysteresis`), and never for a frame moved to
        // the next refresh (its start was late: the next one's may be too).
        // (The hysteresis judges the Formula's own room; a start late for
        // its window, the loop behind after a stall of its own, sends this
        // frame whole without counting against it: no pass to run over the
        // catch-up, and the split back with the next frame on time.)
        // This frame's own room for the pass is less when the loop is
        // behind: a start after its aim brings the next frame forward by
        // half the error (`beam_delay_us`), and a tick late for its due
        // time keeps the grid (the next is due that much sooner).
        let behind = std::mem::take(&mut self.behind);
        let catch_up = (plan.err.max(0) as u32).min(self.cycle() / 2) / 2 + behind;
        // A hitch at a fast refresh: the frame went up a refresh late, or the
        // loop came to it a quarter refresh or more behind its due time.
        let hitch = fast && (plan.retarget || behind > self.cycle() / 4);
        let room = frames >= 2 && second_room(frames, last, pre_us, self.cycle());
        let now_room = second_room(frames, last, pre_us + catch_up, self.cycle());
        let on_time = plan.late_by == 0 && !plan.retarget && now_room;
        let second = frames >= 2 && self.split && self.hyst.next(room) && on_time;
        let mut mode = race_split(self.split, frames, second, self.cycle());
        // Sent whole for the loop's work coming (it would have split).
        let forced = self.whole > 0 && matches!(mode, Split::Carry | Split::Second);
        self.whole = self.whole.saturating_sub(1);
        if forced {
            self.stats.whole_for_loop.fetch_add(1, Relaxed);
            mode = Split::Heavy;
        }
        if plan.late_by > 0 && self.overran {
            self.stats.late_after_pass.fetch_add(1, Relaxed);
        }
        self.overran = false;
        self.race.begin(mode);
        let count = match mode {
            Split::Carry => Some(&self.stats.carried),
            Split::Second => Some(&self.stats.second),
            Split::Heavy if !forced => Some(&self.stats.heavy),
            _ => None,
        };
        if let Some(c) = count {
            c.fetch_add(1, Relaxed);
        }
        if plan.late_by > 0 {
            self.stats.late_starts.fetch_add(1, Relaxed);
        }
        let mut waited = 0;
        if plan.wait_us > 0 {
            waited = Self::wait_for(io, plan.wait_us);
            if plan.retarget {
                self.stats.retargets.fetch_add(1, Relaxed);
            } else {
                self.stats.waits.fetch_add(1, Relaxed);
            }
            self.stats.wait_us.fetch_add(waited, Relaxed);
        }
        self.frame = Some(Frame {
            beam: plan.beam,
            // A frame moved to the next refresh went up a refresh later than
            // planned: the next frame comes that much later in full
            // (`scan::moved_err`). Counted against the old target the next
            // frame came sooner while this one went up a refresh later: at
            // 250 Hz it was due before this one ended, a deadline miss and a
            // late start again (the spare's sweeps: bursts of retargets and
            // misses, f1.6 every refresh 510 misses a minute). As before at
            // a refresh that is not fast.
            err: if plan.retarget && fast { crate::scan::moved_err(plan.err, self.cycle()) } else { plan.err },
            start: io.now_us(),
            waited,
            pair_waited: 0,
            first: 0,
            last: 0,
            // (At a fast refresh a late start always moves: `hitch` has it.)
            hitch: hitch || plan.late_by > 0,
            slow,
            lag_lo: i32::MAX,
            lag_hi: i32::MIN,
            late: false,
        });
    }

    /// The lags a frame whose first and last pairs are expected `first`
    /// and `last` after its start is planned with: an even pace between
    /// them while the rows are at least as fast as the scan (the window
    /// and the aim exactly as before fast refresh: the default timing's
    /// every-refresh frames, ~6.5 ms at most, always are); for rows slower
    /// than the scan, widened towards what the measured pairs lagged (an
    /// uneven pace: a stretch of rows slower than the rest), fully once the
    /// rows are [`BLEND_US`] past the scan's pace and in proportion before
    /// it, so a Formula whose rows hover at the crossing (rows of ~7.5 ms
    /// at 125 Hz) is not planned by one model one frame and the other the
    /// next.
    fn lags_for(&self, first: u32, last: u32) -> Lags {
        let even = Lags::even(self.row_us, first, last);
        let excess = last.saturating_sub(first).saturating_sub(15 * self.row_us);
        match self.lags {
            Some(m) if excess > 0 => {
                let w = i64::from(excess.min(BLEND_US));
                let toward = |from: i32, to: i32| (i64::from(from) + (i64::from(to) - i64::from(from)) * w / i64::from(BLEND_US)) as i32;
                Lags { lo: toward(even.lo, even.lo.min(m.lo)), hi: toward(even.hi, even.hi.max(m.hi)) }
            }
            _ => even,
        }
    }

    /// `fx_psi::BeamHooks::fits`: can a frame of `est_us` (render and
    /// writes, the governor's mean) be raced, every pair in its window
    /// for one refresh? (`fresh`: the first frame of a Formula, or of
    /// another played over it: what was learned of the last one goes.)
    /// Rows at least as fast as the scan always can (the pairs wait for
    /// their windows): every frame at the default timing held one refresh.
    /// Rows slower than the scan can while the general window
    /// ([`Lags::room`]) keeps a quarter of a refresh after what their pairs
    /// lag beyond an even pace (measured, else none): three quarters of it
    /// (`late_share`, ~750 µs at 250 Hz) for a start or rows later than
    /// their means. Back from the blit only with three eighths and after
    /// [`BLIT_DWELL`] blitted frames; a raced frame with slow rows that
    /// comes late anyway sends the next ones to the blit (the dwell
    /// doubling each time, up to 4,096 frames). False: the frame is drawn
    /// whole and blitted paced, held on the refresh grid (counted,
    /// `blitted`; [`Racer::take_blit_whole`]).
    pub fn fits(&mut self, est_us: u32, fresh: bool) -> bool {
        if fresh {
            self.forget_formula();
        }
        if self.row_us == 0 {
            return true;
        }
        let (r, c) = (self.row_us, self.cycle());
        // (Most frames: rows that cannot be slower than the scan.)
        if self.blitting == 0 && !self.slow_late && est_us <= 15 * r {
            if !self.last_fit {
                self.stats.mode_flips.fetch_add(1, Relaxed);
            }
            self.last_fit = true;
            return true;
        }
        // The dwell over: what was measured is a while old (and may have
        // been cold): judged on an even pace again, and measured anew if
        // it races.
        if self.blitting >= self.dwell {
            self.lags = None;
            self.first_us = 0;
            self.last_us = 0;
        }
        // The measured frames scaled to this estimate, else an even pace.
        let (first, last, uneven) = match self.lags {
            Some(m) if self.last_us > 0 && self.est_seen > 0 => {
                let scale = |v: u32| (u64::from(v) * u64::from(est_us) / u64::from(self.est_seen)).min(u64::from(u32::MAX)) as u32;
                let even = Lags::even(r, self.first_us, self.last_us);
                let uneven = (i64::from(m.hi) - i64::from(m.lo)) - (i64::from(even.hi) - i64::from(even.lo));
                (scale(self.first_us), scale(self.last_us), uneven.max(0))
            }
            _ => (est_us / PAIRS as u32, est_us, 0),
        };
        let window = !Lags::slow(r, first, last) || {
            let even = Lags::even(r, first, last);
            let keep = if self.blitting > 0 { c * 3 / 8 } else { c / 4 };
            even.room(r, self.write_budget() + 2 * MARGIN_US) - uneven >= i64::from(keep)
        };
        let fits = window && !self.slow_late && !(self.blitting > 0 && self.blitting < self.dwell);
        if fits {
            if self.blitting > 0 {
                self.raced_since_blit = 0;
            }
            self.blitting = 0;
        } else {
            if self.blitting == 0 && (self.slow_late || self.raced_since_blit < BLIT_DWELL) {
                // (A late raced frame sent it here, or it was back from the
                // blit only a short while: longer before trying again, so a
                // Formula near the line does not flap between the ways; the
                // spare at 250 Hz: 6.3 ms, six changes a minute, each back to
                // racing a burst of late starts.)
                self.dwell = (self.dwell * 2).min(4_096);
            }
            self.slow_late = false;
            self.blitting = self.blitting.saturating_add(1);
            self.stats.blitted.fetch_add(1, Relaxed);
        }
        if fits != self.last_fit {
            self.stats.mode_flips.fetch_add(1, Relaxed);
        }
        self.last_fit = fits;
        self.blit_whole = !fits;
        fits
    }

    /// This tick's Formula frame goes through the blit ([`Racer::fits`]
    /// said so): whole, no GIF split (raced frames that slow go whole too,
    /// so the lean does not change with the way), and its paced blit's
    /// refresh noted ([`Racer::shown`]). Once.
    pub fn take_blit_whole(&mut self) -> bool {
        std::mem::take(&mut self.blit_whole)
    }

    /// A Formula's frame was first shown by the refresh starting at `at`
    /// (µs clock): the interval since the last one, in tenths of a refresh
    /// ([`BeamStats::iv_n`]). A gap over twice the longest hold (a pause, a
    /// GIF between) starts again.
    pub fn shown(&mut self, at: u32) {
        let c = self.cycle();
        if c == 0 {
            return;
        }
        let last = std::mem::replace(&mut self.last_shown, at | 1);
        if last == 0 {
            return;
        }
        let iv = at.wrapping_sub(last);
        let tenths = ((u64::from(iv) * 10 + u64::from(c) / 2) / u64::from(c)) as u32;
        if tenths == 0 || tenths > 20 * crate::scan::MAX_HOLD {
            return;
        }
        self.stats.iv_n.fetch_add(1, Relaxed);
        self.stats.iv_sum.fetch_add(tenths, Relaxed);
        self.stats.iv_sumsq.fetch_add(tenths * tenths, Relaxed);
        self.stats.iv_max.fetch_max(tenths, Relaxed);
    }

    /// `fx_psi::BeamHooks::pair`: pair `p` drawn (`p | BEAM_TOP`: its top
    /// row alone, its bottom row still the frame before's), `dirty`
    /// marking what of it to write. One scan reading before (is its
    /// window open?) and one after (did the write end inside it?). With
    /// the split the pair goes up at its top row's tell, the new top row
    /// and the frame before's bottom row, and its new bottom row waits
    /// ([`SplitRace`]). Inlined into the firmware's IRAM hook.
    #[inline(always)]
    pub fn pair<I: RaceIo>(&mut self, io: &mut I, p: usize, bytes: &[u8], dirty: &mut DirtyMap) {
        self.pair_as::<I, false>(io, p, bytes, dirty);
    }

    /// [`Racer::pair`] for a frame whose rows may be slower than the scan
    /// ([`Racer::start`] said so): each pair's lag on the scan's pace noted
    /// too, for the next frames' plan. Apart, so the pair hook every other
    /// frame runs is the code it was before fast refresh (`pair`, in IRAM;
    /// this one from flash, a frame at a fast refresh's).
    pub fn pair_lags<I: RaceIo>(&mut self, io: &mut I, p: usize, bytes: &[u8], dirty: &mut DirtyMap) {
        self.pair_as::<I, true>(io, p, bytes, dirty);
    }

    #[inline(always)]
    fn pair_as<I: RaceIo, const LAGS: bool>(&mut self, io: &mut I, p: usize, bytes: &[u8], dirty: &mut DirtyMap) {
        let t = io.now_us();
        let top = p & BEAM_TOP != 0;
        let p = p & !BEAM_TOP;
        let Racer { frame, race, stats, row_us, .. } = self;
        let stats: &BeamStats = stats;
        let Some(f) = frame.as_mut() else {
            if !top {
                race.bottoms.give(p, dirty);
                io.write_pair(bytes, dirty, p);
            }
            return;
        };
        let write = if top {
            race.top(p, dirty)
        } else {
            let whole = race.pair(p, dirty);
            if whole && matches!(race.mode(), Split::Carry | Split::Second) {
                stats.whole_pairs.fetch_add(1, Relaxed);
            }
            whole
        };
        if !write {
            return;
        }
        let ready = t.wrapping_sub(f.start).saturating_sub(f.pair_waited);
        if p == 0 {
            f.first = ready;
        } else if p == PAIRS - 1 {
            f.last = ready;
        }
        // (Only for rows slower than the scan, the one plan that uses them:
        // nothing more a pair than before fast refresh for the rest.)
        if LAGS && f.slow {
            let g = (ready as i32).wrapping_sub((p as u32 * *row_us) as i32);
            f.lag_lo = f.lag_lo.min(g);
            f.lag_hi = f.lag_hi.max(g);
        }
        if dirty.row_mask() & ((1u32 << p) | (1 << (p + PAIRS))) == 0 {
            return;
        }
        if top {
            whole_if_cheaper(dirty, p);
        }
        if let Some(w) = io.read_scan().map(|r| f.beam.wait(p, r)).filter(|&w| w > 0) {
            let waited = wait_window(stats, io, &f.beam, p, w);
            f.waited += waited;
            f.pair_waited += waited;
        }
        let w0 = io.now_us();
        io.write_pair(bytes, dirty, p);
        let w1 = io.now_us();
        stats.write_us.fetch_add(w1.wrapping_sub(w0), Relaxed);
        if io.read_scan().is_some_and(|a| f.beam.late(p, a)) {
            f.late = true;
            stats.late_pairs.fetch_add(1, Relaxed);
        }
        if top {
            // (Written: the player leaves a top row's marks to the hook.)
            dirty.clear_row(p);
            dirty.clear_row(p + PAIRS);
        }
        stats.pair_us.fetch_add(io.now_us().wrapping_sub(t), Relaxed);
    }

    /// The loop ran a pass step past its planned wake (the frame after
    /// may start late for it: [`BeamStats::late_after_pass`]).
    pub fn pass_overran(&mut self) {
        self.overran = true;
    }

    /// The second pass is still to run ([`Racer::pass_step`]).
    pub fn pass_pending(&self) -> bool {
        self.pass.is_some()
    }

    /// [`Split::Second`]: the frame's bottom rows, a refresh after its top
    /// rows, in bursts as the scan leaves their pairs in the frame's
    /// refresh ([`Beam::burst`]). Run by the loop while it sleeps between
    /// frames, never inside a frame: writes the bursts due now (a spin of
    /// up to [`PASS_SPIN_US`] for one about to be) and says how long until
    /// the next (µs; `None`: the pass is done, or there is none). The
    /// next frame's start ends it ([`Racer::begin`]): what is left goes up
    /// with that frame's pairs.
    pub fn pass_step<I: RaceIo>(&mut self, io: &mut I, bytes: &[u8], dirty: &mut DirtyMap) -> Option<u32> {
        let beam = self.pass?;
        let t0 = io.now_us();
        let next = beam.next();
        let write = self.write_budget();
        let mut out = None;
        while !self.race.bottoms.is_empty() {
            let Some(now) = io.read_scan() else {
                // (The scan lost: the rest at once, as an unsynchronised
                // blit would, rather than left marked for a blit that may
                // not come before the next frame.)
                for k in 0..PAIRS {
                    if self.race.bottoms.mask() & (1 << k) != 0 {
                        self.race.bottoms.give(k, dirty);
                        io.write_row(bytes, dirty, k + PAIRS);
                        dirty.clear_row(k + PAIRS);
                    }
                }
                self.stats.pass_lost.fetch_add(1, Relaxed);
                break;
            };
            let (w, group) = beam.burst(self.race.bottoms.mask(), write, BURST_SLACK_US, now);
            if group == 0 {
                break;
            }
            if w > PASS_SPIN_US {
                out = Some(w);
                break;
            }
            let last = 15 - group.leading_zeros() as usize;
            let s0 = io.now_us();
            while io.read_scan().is_some_and(|r| next.wait(last, r) > 0) && io.now_us().wrapping_sub(s0) < w + 1_000 {
                io.spin();
            }
            let s1 = io.now_us();
            self.stats.spin_us.fetch_add(s1.wrapping_sub(s0), Relaxed);
            self.stats.bursts.fetch_add(1, Relaxed);
            for k in (0..PAIRS).filter(|k| group & (1 << k) != 0) {
                self.race.bottoms.give(k, dirty);
                io.write_row(bytes, dirty, k + PAIRS);
                dirty.clear_row(k + PAIRS);
                if io.read_scan().is_some_and(|a| next.late(k, a)) {
                    self.stats.split_late.fetch_add(1, Relaxed);
                }
            }
            self.stats.pass_write_us.fetch_add(io.now_us().wrapping_sub(s1), Relaxed);
        }
        self.stats.pass_us.fetch_add(io.now_us().wrapping_sub(t0), Relaxed);
        if out.is_none() {
            self.pass = None;
        }
        out
    }

    /// `fx_psi::BeamHooks::end`: the frame drawn; its second pass if it
    /// has one. `(err, waited, late, hitch)`: `hitch` late, or its start
    /// late for its window (moved to the next refresh with one to spare),
    /// or at a fast refresh started a quarter refresh behind. (At the
    /// default timing only the JIT's late watch reads it:
    /// `fx_psi::LateWatch`.)
    pub fn end<I: RaceIo>(&mut self, io: &mut I, _bytes: &[u8], _dirty: &mut DirtyMap) -> (i32, u32, bool, bool) {
        let Some(f) = self.frame.take() else {
            return (0, 0, false, false);
        };
        // (At the default timing, rows at least as fast as the scan: the
        // code before fast refresh, as `start`.)
        if !f.slow && !Pacing::new(self.row_us).fast() {
            return self.end_default(io, f);
        }
        self.end_general(io, f)
    }

    /// [`Racer::end`] for a frame [`Racer::start_default`] planned.
    #[inline(never)]
    fn end_default<I: RaceIo>(&mut self, io: &mut I, f: Frame) -> (i32, u32, bool, bool) {
        if self.race.second_pass() {
            self.pass = Some(f.beam);
        }
        if !self.race.bottoms.is_empty() {
            self.kept_at = io.now_us();
        }
        self.raced = self.raced.saturating_add(1);
        self.raced_since_blit = self.raced_since_blit.saturating_add(1);
        if f.last > 0 {
            self.first_us = mean(self.first_us, f.first);
            self.last_us = mean(self.last_us, f.last);
            self.stats.first_us.store(self.first_us, Relaxed);
            self.stats.last_us.store(self.last_us, Relaxed);
        }
        self.stats.frames.fetch_add(1, Relaxed);
        self.stats.late_frames.fetch_add(u32::from(f.late), Relaxed);
        (f.err, f.waited, f.late, f.hitch || f.late)
    }

    /// [`Racer::end`] for a frame [`Racer::start_general`] planned.
    #[inline(never)]
    fn end_general<I: RaceIo>(&mut self, io: &mut I, f: Frame) -> (i32, u32, bool, bool) {
        // (The pass runs between frames: `pass_step`.)
        if self.race.second_pass() {
            self.pass = Some(f.beam);
        }
        if !self.race.bottoms.is_empty() {
            self.kept_at = io.now_us();
        }
        if f.late && self.slow_now {
            self.slow_late = true;
        }
        if Pacing::new(self.row_us).fast() {
            self.shown(f.beam.shown_at());
        }
        self.raced = self.raced.saturating_add(1);
        self.raced_since_blit = self.raced_since_blit.saturating_add(1);
        if f.last > 0 && (self.raced > LEARN_SKIP || !Pacing::new(self.row_us).fast()) {
            if f.lag_lo <= f.lag_hi {
                let m = self.lags.unwrap_or(Lags { lo: f.lag_lo, hi: f.lag_hi });
                let m = Lags { lo: mean_i(m.lo, f.lag_lo), hi: mean_i(m.hi, f.lag_hi) };
                self.lags = Some(m);
                self.stats.lag_lo.store(m.lo as u32, Relaxed);
                self.stats.lag_hi.store(m.hi as u32, Relaxed);
            }
            self.first_us = mean(self.first_us, f.first);
            self.last_us = mean(self.last_us, f.last);
            self.stats.first_us.store(self.first_us, Relaxed);
            self.stats.last_us.store(self.last_us, Relaxed);
        }
        self.stats.frames.fetch_add(1, Relaxed);
        self.stats.late_frames.fetch_add(u32::from(f.late), Relaxed);
        (f.err, f.waited, f.late, f.hitch || f.late)
    }
}

/// A pair early for its window: spin on the scan until it opens.
/// Returns the µs waited.
#[cold]
#[inline(never)]
#[cfg_attr(all(target_os = "espidf", feature = "iram-lite"), link_section = ".iram1.lite")]
fn wait_window<I: RaceIo>(stats: &BeamStats, io: &mut I, beam: &Beam, p: usize, w: u32) -> u32 {
    let t = io.now_us();
    while io.read_scan().is_some_and(|r| beam.wait(p, r) > 0) && io.now_us().wrapping_sub(t) < w + 1_000 {
        io.spin();
    }
    let waited = io.now_us().wrapping_sub(t);
    stats.pair_waits.fetch_add(1, Relaxed);
    stats.wait_us.fetch_add(waited, Relaxed);
    waited
}

/// A split pair about to go up at its top row's tell: both rows marked
/// end to end when their spans would cost more than one pair write
/// ([`PAIR_PX`]). The bottom row then written whole is the frame before's
/// as the canvas still holds it: over-marking, always safe.
/// Out of line, in flash: the classic's IRAM has ~150 B to spare with
/// the rest of the pair hook inlined there.
#[inline(never)]
#[cfg_attr(all(target_os = "espidf", feature = "iram-lite"), link_section = ".iram1.lite")]
fn whole_if_cheaper(dirty: &mut DirtyMap, p: usize) {
    let (a, b) = (dirty.row_bits(p), dirty.row_bits(p + PAIRS));
    let n = |r: &crate::canvas::RowBits| r.iter().map(|w| w.count_ones()).sum::<u32>();
    let (na, nb) = (n(&a), n(&b));
    if na > 0 && nb > 0 && na + nb >= PAIR_PX && !(dirty.row_full(p) && dirty.row_full(p + PAIRS)) {
        dirty.mark_span(p, 0, crate::canvas::WIDTH);
        dirty.mark_span(p + PAIRS, 0, crate::canvas::WIDTH);
    }
}

#[cfg(test)]
mod tests;
