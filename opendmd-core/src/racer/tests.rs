//! The racer over a simulated scan: the firmware's hooks' own code
//! (`Racer`), the player's calls in its order (`fx_psi`'s `tell`), a
//! panel of frame numbers.

use super::*;
use crate::canvas::{HEIGHT, WIDTH};
use crate::scan::beam_delay_us;

thread_local! {
    /// The scan's row-pair time for this test's thread (µs): 499 (125 Hz,
    /// the default) unless a test runs at another refresh ([`at_row`]).
    static ROW: std::cell::Cell<u32> = const { std::cell::Cell::new(499) };
}

/// One row pair's slot (µs).
#[allow(non_snake_case)]
fn R() -> u32 {
    ROW.with(|r| r.get())
}

/// A refresh (µs).
#[allow(non_snake_case)]
fn C() -> u32 {
    R() * PAIRS as u32
}

/// This thread's tests at a row time of `row` µs.
fn at_row(row: u32) {
    ROW.with(|r| r.set(row));
}

/// A pixel's bytes for frame `n` (24 bits of it).
fn px(n: u32) -> [u8; 3] {
    [n as u8, (n >> 8) as u8, (n >> 16) as u8]
}

fn id(b: &[u8]) -> u32 {
    u32::from(b[0]) | u32::from(b[1]) << 8 | u32::from(b[2]) << 16
}

/// One write of the racer's: row, its frame numbers by pixel (`None`
/// where not written), and when.
struct Write {
    y: usize,
    t0: u64,
    t1: u64,
}

struct Sim {
    t: u64,
    rng: u64,
    /// A sleep's wake: up to this late (µs).
    jitter: u32,
    /// The panel: each pixel's frame number.
    panel: Vec<u32>,
    /// Each pixel's writes' frame numbers went backwards.
    backwards: u32,
    writes: Vec<Write>,
    /// Per row: (time, frame number of its first pixel) of every write.
    history: Vec<Vec<(u64, u32)>>,
    /// The scan can't be read (a pass cut short): its writes are not
    /// judged against the scan.
    losing: bool,
}

impl Sim {
    fn new(jitter: u32, seed: u64) -> Self {
        Sim {
            t: 3 * u64::from(C()) + 1_234,
            rng: seed | 1,
            jitter,
            panel: vec![0; WIDTH * HEIGHT],
            backwards: 0,
            writes: Vec::new(),
            history: vec![Vec::new(); HEIGHT],
            losing: false,
        }
    }

    fn rnd(&mut self, n: u32) -> u32 {
        self.rng ^= self.rng << 13;
        self.rng ^= self.rng >> 7;
        self.rng ^= self.rng << 17;
        if n == 0 {
            0
        } else {
            (self.rng % u64::from(n)) as u32
        }
    }

    fn copy(&mut self, bytes: &[u8], dirty: &DirtyMap, y: usize) -> u32 {
        let mut cost = 0;
        for (x0, x1) in dirty.row_spans(y) {
            cost += 1 + (x1 - x0) as u32 / 2;
            for x in x0..x1 {
                let i = y * WIDTH + x;
                let n = id(&bytes[i * 3..i * 3 + 3]);
                if n < self.panel[i] {
                    self.backwards += 1;
                }
                self.panel[i] = n;
            }
        }
        if dirty.row_mask() & (1 << y) != 0 {
            let n = self.panel[y * WIDTH];
            self.history[y].push((self.t, n));
        }
        cost
    }

    /// The writes that overlapped their pair's slot (written under the
    /// scan), a pair's two rows written together counted once (as the
    /// racer counts a late pair).
    fn under_scan(&self) -> u32 {
        let mut seen = std::collections::BTreeSet::new();
        self.writes
            .iter()
            .filter(|w| seen.insert((w.t0, w.y % PAIRS)))
            .filter(|w| {
                let k = (w.y % PAIRS) as u64;
                let (c, r) = (u64::from(C()), u64::from(R()));
                let n = w.t0 / c;
                (n.saturating_sub(1)..n + 2).any(|n| {
                    let (a, b) = (n * c + k * r, n * c + (k + 1) * r);
                    w.t0 < b && w.t1 > a
                })
            })
            .count() as u32
    }

    /// What refresh `f` shows on row `y` (the frame number of its first
    /// pixel: the last write before its slot).
    fn shown(&self, f: u64, y: usize) -> u32 {
        let at = f * u64::from(C()) + (y % PAIRS) as u64 * u64::from(R());
        self.history[y].iter().filter(|w| w.0 < at).map(|w| w.1).next_back().unwrap_or(0)
    }
}

impl RaceIo for Sim {
    fn read_scan(&mut self) -> Option<Reading> {
        self.t += 3;
        if self.losing {
            return None;
        }
        Some(Reading { pos: (self.t % u64::from(C())) as u32, at: self.t as u32 })
    }
    fn now_us(&mut self) -> u32 {
        self.t as u32
    }
    fn sleep_ticks(&mut self, ticks: u32) {
        let tick = self.t / 1_000 + u64::from(ticks);
        let late = self.rnd(self.jitter + 1);
        self.t = (tick * 1_000).max(self.t) + u64::from(late);
    }
    fn spin(&mut self) {
        self.t += 1;
    }
    fn write_pair(&mut self, bytes: &[u8], dirty: &DirtyMap, p: usize) {
        let t0 = self.t;
        let whole = dirty.row_full(p) && dirty.row_full(p + PAIRS);
        let c = self.copy(bytes, dirty, p) + self.copy(bytes, dirty, p + PAIRS);
        self.t += u64::from(if whole { 74 } else { c.max(1) });
        for y in [p, p + PAIRS].into_iter().filter(|&y| dirty.row_mask() & (1 << y) != 0) {
            self.writes.push(Write { y, t0, t1: self.t });
        }
    }
    fn write_row(&mut self, bytes: &[u8], dirty: &DirtyMap, y: usize) {
        let t0 = self.t;
        let c = self.copy(bytes, dirty, y);
        self.t += u64::from(c.max(1));
        if dirty.row_mask() & (1 << y) != 0 && !self.losing {
            self.writes.push(Write { y, t0, t1: self.t });
        }
    }
}

/// The player's side: a canvas of frame numbers and its dirty map.
struct Player {
    bytes: Vec<u8>,
    dirty: DirtyMap,
    /// The loop's next wake.
    wake: u64,
    /// Between frames as a busy loop: work between the bursts (a status
    /// publish), kicks (a command: the sleep ends, an Idle tick runs),
    /// the Idle arm's 5 ms slices, and now and then the scan lost.
    rough: bool,
    /// Rows at an uneven pace: the top half's three times the bottom's
    /// (a sky of noise over a plain ground), the frame's time the same.
    uneven: bool,
    /// Frames blitted instead of raced ([`Racer::fits`]).
    blitted: u32,
    /// The last raced frame's `Racer::end`: `(err, late, hitch)`.
    end: (i32, bool, bool),
}

impl Player {
    fn new(t: u64) -> Self {
        Player { bytes: vec![0; WIDTH * HEIGHT * 3], dirty: DirtyMap::default(), wake: t, rough: false, uneven: false, blitted: 0, end: (0, false, false) }
    }

    /// Row `y` of frame `n`: the pixels `x0..x1` new (none when equal).
    fn draw(&mut self, y: usize, n: u32, x0: usize, x1: usize) {
        for x in x0..x1 {
            let i = (y * WIDTH + x) * 3;
            self.bytes[i..i + 3].copy_from_slice(&px(n));
        }
        if x0 < x1 {
            self.dirty.mark_span(y, x0, x1);
        }
    }

    /// One raced frame `n` as `fx_psi` races it: the loop's wake (late by
    /// up to the sim's jitter), `pre` µs to the rows, rows `last / 32`
    /// apart in pair order, each changed over `span(y)`; tops told when
    /// `tops`. Returns the racer's mode for it.
    #[allow(clippy::too_many_arguments)]
    fn frame(
        &mut self,
        sim: &mut Sim,
        racer: &mut Racer,
        n: u32,
        frames: u32,
        last: u32,
        pre: u32,
        tops: bool,
        span: &mut dyn FnMut(&mut Sim, usize) -> (usize, usize),
    ) -> Split {
        let late = sim.rnd(sim.jitter + 1);
        sim.t = sim.t.max(self.wake + u64::from(late));
        // (The loop tells the racer how late its tick is for the due time.)
        racer.set_behind(sim.t.saturating_sub(self.wake).min(u64::from(u32::MAX)) as u32);
        sim.t += u64::from(pre);
        let wake = self.wake;
        assert!(racer.begin(sim).is_some());
        // (As `fx_psi`: a frame the scan would overtake is drawn whole and
        // blitted paced, held on the refresh grid.)
        if !racer.fits(last + PAIRS as u32 * 74, false) {
            for y in 0..HEIGHT {
                let (a, b) = span(sim, y);
                self.draw(y, n, a, b);
            }
            sim.t += u64::from(last);
            self.blit(sim);
            let hold = crate::scan::blit_hold(last + PAIRS as u32 * 78, C()).max(frames);
            self.wake = wake + u64::from(hold * C());
            self.blitted += 1;
            return Split::Off;
        }
        let lags = racer.start(sim, last + PAIRS as u32 * 74, frames, pre);
        let mode = racer.mode();
        // (Uneven: rows 0-7 and 16-23 at 1.5x the even pace, the rest 0.5x.)
        let uneven = self.uneven;
        let row = |k: usize| {
            let even = last / HEIGHT as u32;
            match (uneven, k < PAIRS / 2) {
                (false, _) => even,
                (true, true) => even * 3 / 2,
                (true, false) => even / 2,
            }
        };
        for k in 0..PAIRS {
            sim.t += u64::from(row(k));
            let (a, b) = span(sim, k);
            self.draw(k, n, a, b);
            // (As `fx_psi`: the hook `start` named.)
            let pair = if lags { Racer::pair_lags::<Sim> } else { Racer::pair::<Sim> };
            if tops {
                pair(racer, sim, BEAM_TOP | k, &self.bytes, &mut self.dirty);
            }
            sim.t += u64::from(row(k));
            let (a, b) = span(sim, k + PAIRS);
            self.draw(k + PAIRS, n, a, b);
            pair(racer, sim, k, &self.bytes, &mut self.dirty);
            self.dirty.clear_row(k);
            self.dirty.clear_row(k + PAIRS);
        }
        let (err, _, late, hitch) = racer.end(sim, &self.bytes, &mut self.dirty);
        self.end = (err, late, hitch);
        assert!(self.dirty.is_clean(), "frame {n}: left for the blit");
        self.wake = wake + u64::from(beam_delay_us(frames, C(), err));
        mode
    }

    /// Between frames, as the firmware's loop: `post` µs of its own work
    /// after the frame, then asleep until the next frame's wake, woken
    /// (late by up to the sim's jitter) for the second pass's bursts
    /// ([`Racer::pass_step`]) that come before it.
    fn between(&mut self, sim: &mut Sim, racer: &mut Racer, post: u32) {
        sim.t += u64::from(post);
        let from = sim.t;
        // (No pass step once the next frame is due: the loop's own rule.)
        while sim.t < self.wake {
            sim.losing = self.rough && sim.rnd(200) == 0;
            let w = racer.pass_step(sim, &self.bytes, &mut self.dirty);
            sim.losing = false;
            if sim.t > self.wake {
                racer.pass_overran();
            }
            let Some(w) = w else {
                break;
            };
            let late = sim.rnd(sim.jitter + 1);
            let mut at = sim.t + u64::from(w) + u64::from(late);
            if self.rough {
                // A kick: woken early, an Idle tick's work, then back.
                if sim.rnd(6) == 0 {
                    at = sim.t + u64::from(sim.rnd(w + 1)) + u64::from(sim.rnd(1_500));
                }
                // The Idle arm sleeps 5 ms at most.
                at = at.min(sim.t + 5_000);
            }
            if at >= self.wake {
                break;
            }
            sim.t = at;
            if self.rough && sim.rnd(4) == 0 {
                sim.t += u64::from(sim.rnd(2_000));
            }
        }
        assert!(self.dirty.is_clean(), "left for the blit between frames");
        // A burst may only run a little past the wake (its spin and writes).
        let over = sim.t.saturating_sub(self.wake.max(from));
        assert!(over <= u64::from(PASS_SPIN_US) + 1_000 + 16 * 70 + 2_000, "the pass ran {over} us past the next frame's wake");
    }

    /// A blit of what the map marks (a GIF's frame, the flush's): each row
    /// written as the scan leaves its pair (not the racer's: not judged).
    fn blit(&mut self, sim: &mut Sim) {
        let rows = self.dirty.row_mask();
        let mut t = sim.t;
        for y in (0..HEIGHT).filter(|y| rows & (1 << y) != 0) {
            let k = (y % PAIRS) as u64;
            let c = u64::from(C());
            let free = (t / c) * c + (k + 1) * u64::from(R()) + 40;
            t = if free > t { free } else { free + c };
            let saved = sim.t;
            sim.t = t;
            let _ = sim.copy(&self.bytes, &self.dirty, y);
            sim.t = saved;
        }
        sim.t = t + 100;
        self.dirty.clear();
    }
}

fn racer(split: bool) -> Racer {
    let stats: &'static BeamStats = Box::leak(Box::new(BeamStats::new()));
    let mut r = Racer::new(stats);
    r.set(R(), false);
    r.set_split(split);
    r
}

/// The halves a refresh apart through the racer itself, every row of
/// every frame new: every refresh, then every 2nd (whole until the
/// hysteresis lets the pass in), every 4th, a heavy one, back. Each top
/// row first shows frame `n` in some refresh `T`, its bottom row in `T + 1`
/// when the frame was split, in `T` otherwise; nothing late, nothing under
/// the scan, and after the stop the panel is the canvas.
#[test]
fn the_racer_puts_the_bottom_half_up_a_refresh_after_the_top() {
    for split in [true, false] {
        let mut sim = Sim::new(700, 99);
        let mut r = racer(split);
        let mut pl = Player::new(sim.t + 500);
        // (frames, last µs): runs of each.
        let plan: Vec<(u32, u32)> = [(1, 1_600); 6]
            .into_iter()
            .chain([(2, 1_600); 14])
            .chain([(4, 2_400); 6])
            .chain([(2, 6_500); 4])
            .chain([(1, 1_600); 5])
            .chain([(2, 1_600); 3])
            .collect();
        let mut modes = Vec::new();
        for (i, &(frames, last)) in plan.iter().enumerate() {
            let n = i as u32 + 1;
            modes.push(pl.frame(&mut sim, &mut r, n, frames, last, 300, split, &mut |_, _| (0, WIDTH)));
            pl.between(&mut sim, &mut r, 400);
        }
        let stats = r.stats;
        assert_eq!(stats.late_pairs.load(Relaxed) + stats.split_late.load(Relaxed), 0, "{split}: late");
        assert_eq!(stats.pass_missed.load(Relaxed), 0, "{split}: a pass not done by the next frame");
        assert_eq!(stats.late_starts.load(Relaxed), 0, "{split}: a late start");
        assert_eq!(stats.late_after_pass.load(Relaxed), 0);
        assert_eq!(sim.under_scan(), 0, "{split}: written under the scan");
        assert_eq!(sim.backwards, 0);
        // Which refresh first shows frame n on row y.
        let end = sim.t / u64::from(C()) + 4;
        let first = |n: u32, y: usize| (0..end).find(|&f| sim.shown(f, y) >= n);
        for (i, &mode) in modes.iter().enumerate() {
            let n = i as u32 + 1;
            let split_n = matches!(mode, Split::Carry | Split::Second);
            // A carried frame's bottom rows go with the next frame's top
            // rows: when that one is not split, its own bottom rows with them.
            let next = modes.get(i + 1).copied();
            let skip = mode == Split::Carry && !matches!(next, Some(Split::Carry | Split::Second));
            for k in 0..PAIRS {
                let t = first(n, k).unwrap();
                if skip {
                    continue;
                }
                let want = if split_n { t + 1 } else { t };
                assert_eq!(first(n, k + PAIRS), Some(want), "{split} frame {n} ({mode:?}) pair {k}");
            }
        }
        if split {
            for want in [Split::Carry, Split::Second, Split::Heavy] {
                assert!(modes.contains(&want), "{want:?} never ran: {modes:?}");
            }
            // The hysteresis: every 2nd refresh starts whole, then the pass.
            assert_eq!(&modes[6..6 + SECOND_IN as usize - 1], &[Split::Heavy; SECOND_IN as usize - 1][..]);
            assert_eq!(modes[6 + SECOND_IN as usize - 1], Split::Second);
            // Heavy frames (rows of 6.5 ms) keep it out after them.
            assert!(modes[modes.len() - 3..].iter().all(|&m| m == Split::Heavy), "{modes:?}");
        } else {
            assert!(modes.iter().all(|&m| m == Split::Off));
        }
        // The stop.
        r.flush_into(&mut sim, &mut pl.dirty, true);
        pl.blit(&mut sim);
        assert_eq!(r.waiting(), 0);
        let canvas: Vec<u32> = pl.bytes.chunks(3).map(id).collect();
        assert!(sim.panel == canvas, "{split}: the panel after the stop");
    }
}

/// The property: random frame times and holds, wakes late by up to 3 ms,
/// a few pixels to every pixel changed a row, GIF frames and pauses
/// between runs (the flush), the split turned off and on: no pixel ever
/// goes back to an older frame, a write under the scan only ever as a
/// counted late one, nothing left for the blit after a frame, and after
/// each flush and at the end the panel is the canvas with nothing waiting.
#[test]
fn the_racer_keeps_the_panel_the_canvas_whatever_the_timing() {
    keeps_the_panel_the_canvas(499);
}

/// The property at 137 Hz's neighbour (340 µs a pair: 184 Hz, the
/// emulator's and a slow 20 MHz timing's kind), 250 Hz and 425 Hz.
#[test]
fn the_racer_keeps_the_panel_the_canvas_at_fast_refreshes() {
    for row in [340, 249, 147] {
        keeps_the_panel_the_canvas(row);
    }
}

fn keeps_the_panel_the_canvas(row: u32) {
    at_row(row);
    let mut frames_run = 0;
    for seed in 1..=24u64 {
        let mut sim = Sim::new(3_000, seed * 7_919);
        let mut r = racer(true);
        let mut split = true;
        let mut pl = Player::new(sim.t + 500);
        pl.rough = seed % 2 == 0;
        let mut n = 0;
        for _run in 0..12 {
            let frames = [1, 1, 2, 2, 4][sim.rnd(5) as usize];
            let last = 600 + sim.rnd(7_000);
            let pre = 100 + sim.rnd(1_500);
            let coarse = sim.rnd(3);
            for _ in 0..1 + sim.rnd(30) {
                n += 1;
                let mut span = |s: &mut Sim, _y: usize| match coarse {
                    0 => (0, WIDTH),
                    1 => (0, 0),
                    _ => {
                        let a = s.rnd(WIDTH as u32) as usize;
                        (a, (a + 1 + s.rnd(40) as usize).min(WIDTH))
                    }
                };
                pl.frame(&mut sim, &mut r, n, frames, last, pre, split, &mut span);
                // The loop's own work after the frame: now and then a long
                // one (a settings write) that the pass must not outlast.
                let post = if sim.rnd(10) == 0 { sim.rnd(20_000) } else { sim.rnd(1_500) };
                pl.between(&mut sim, &mut r, post);
                frames_run += 1;
            }
            match sim.rnd(5) {
                // A GIF frame (or anything drawn): what waits goes with it.
                0 => {
                    n += 1;
                    for y in 0..HEIGHT {
                        if sim.rnd(2) == 0 {
                            pl.draw(y, n, 0, WIDTH);
                        }
                    }
                    r.flush_into(&mut sim, &mut pl.dirty, true);
                    pl.blit(&mut sim);
                }
                // A pause: nothing before the overdue settle, then the blit.
                1 => {
                    assert!(!r.flush_into(&mut sim, &mut pl.dirty, false) || r.waiting() == 0);
                    sim.t += u64::from(3 * C());
                    r.flush_into(&mut sim, &mut pl.dirty, false);
                    assert_eq!(r.waiting(), 0, "seed {seed}: overdue rows kept");
                    pl.blit(&mut sim);
                    pl.wake = sim.t + 1_000;
                }
                // The split turned off or on.
                2 => {
                    split = !split;
                    r.set_split(split);
                }
                _ => {}
            }
            if r.waiting() == 0 && pl.dirty.is_clean() {
                let canvas: Vec<u32> = pl.bytes.chunks(3).map(id).collect();
                assert!(sim.panel == canvas, "seed {seed}: the panel with nothing waiting");
            }
        }
        r.flush_into(&mut sim, &mut pl.dirty, true);
        pl.blit(&mut sim);
        assert_eq!(r.waiting(), 0);
        let canvas: Vec<u32> = pl.bytes.chunks(3).map(id).collect();
        assert!(sim.panel == canvas, "seed {seed}: the panel at the end");
        assert_eq!(sim.backwards, 0, "seed {seed}: a pixel went back to an older frame");
        let late = r.stats.late_pairs.load(Relaxed) + r.stats.split_late.load(Relaxed);
        let under = sim.under_scan();
        assert!(under <= late, "seed {seed}: {under} writes under the scan, {late} counted late");
    }
    assert!(frames_run > 1_000, "only {frames_run} frames");
}

/// The loop's work coming (a settings write, a turn's end):
/// `whole_next` sends the next frame whole, so nothing waits after it
/// (no rows carried, no pass), counted; the frame after splits again.
#[test]
fn a_frame_sent_whole_for_the_loop_leaves_nothing_waiting() {
    for (frames, mode) in [(1, Split::Carry), (2, Split::Second)] {
        let mut sim = Sim::new(300, 5);
        let mut r = racer(true);
        let mut pl = Player::new(sim.t + 500);
        let mut n = 0;
        let mut run = |pl: &mut Player, sim: &mut Sim, r: &mut Racer| {
            n += 1;
            let m = pl.frame(sim, r, n, frames, 1_600, 300, true, &mut |_, _| (0, WIDTH));
            (m, r.waiting_any() || r.pass_pending())
        };
        for _ in 0..12 {
            let (m, _) = run(&mut pl, &mut sim, &mut r);
            pl.between(&mut sim, &mut r, 300);
            let _ = m;
        }
        assert_eq!(run(&mut pl, &mut sim, &mut r).0, mode);
        r.whole_next(1);
        pl.between(&mut sim, &mut r, 300);
        let (m, waiting) = run(&mut pl, &mut sim, &mut r);
        assert_eq!((m, waiting), (Split::Heavy, false), "{frames}: the frame before the work");
        assert_eq!(r.stats.whole_for_loop.load(Relaxed), 1);
        pl.between(&mut sim, &mut r, 20_000);
        let canvas: Vec<u32> = pl.bytes.chunks(3).map(id).collect();
        assert!(sim.panel == canvas, "{frames}: the panel the canvas through the work");
        // (The frames catching up after the work go whole; then split.)
        let mut back = false;
        for _ in 0..4 {
            back |= run(&mut pl, &mut sim, &mut r).0 == mode;
            pl.between(&mut sim, &mut r, 300);
        }
        assert!(back, "{frames}: split again after");
    }
}

/// Stalls of the loop's own between frames held every 2nd refresh (a
/// settings write's, up to 40 ms) as the firmware's loop makes them: the
/// write waits for a frame sent whole (`whole_next(1)`, nothing waiting
/// after it), and the two frames after it go whole too (`whole_next(2)`:
/// they come late, catching up). No pass is ever missed, a frame that
/// starts late goes up whole, and the split is back with the frames on
/// time (the hysteresis judges the Formula's room, not the stalls);
/// nothing under the scan but counted late writes, the panel the canvas.
#[test]
fn stalls_between_frames_never_cost_a_pass() {
    // (Wakes up to 1 ms late, the esp_timer wake's worst on a test board;
    // kicks, Idle slices, work between the bursts, the scan lost.)
    for seed in [11, 12, 13, 14] {
        let mut sim = Sim::new(1_000, seed);
        let mut r = racer(true);
        let mut pl = Player::new(sim.t + 500);
        pl.rough = seed != 11;
        let (mut late_whole, mut heavy, mut forced) = (0, 0, 0);
        for n in 1..=400u32 {
            let before = r.stats.late_starts.load(Relaxed) + r.stats.retargets.load(Relaxed);
            let m = pl.frame(&mut sim, &mut r, n, 2, 1_600, 300, true, &mut |_, _| (0, WIDTH));
            if r.stats.late_starts.load(Relaxed) + r.stats.retargets.load(Relaxed) > before {
                assert_ne!(m, Split::Second, "frame {n}: a late start given a pass");
                late_whole += 1;
            }
            heavy += u32::from(m == Split::Heavy);
            let stall = match n % 10 {
                // The write due: the next frame whole, the write after it.
                4 => {
                    r.whole_next(1);
                    300
                }
                5 => {
                    assert!(!r.waiting_any() && !r.pass_pending(), "frame {n}: rows wait at the write");
                    r.whole_next(2);
                    forced += 3;
                    (n / 10) * 997 % 40_000
                }
                _ => 300,
            };
            pl.between(&mut sim, &mut r, stall);
        }
        assert_eq!(r.stats.pass_missed.load(Relaxed), 0, "seed {seed}");
        assert_eq!(r.stats.late_after_pass.load(Relaxed), 0, "seed {seed}");
        assert!(heavy <= late_whole + forced + SECOND_IN, "{heavy} whole frames: {late_whole} late, {forced} forced");
        let late = r.stats.late_pairs.load(Relaxed) + r.stats.split_late.load(Relaxed);
        assert!(sim.under_scan() <= late);
        assert_eq!(sim.backwards, 0);
        r.flush_into(&mut sim, &mut pl.dirty, true);
        pl.blit(&mut sim);
        let canvas: Vec<u32> = pl.bytes.chunks(3).map(id).collect();
        assert!(sim.panel == canvas, "seed {seed}");
    }
}

/// Rows slower than the scan, at an even and an uneven pace (the top half
/// three times the bottom's), held two refreshes or more: started behind
/// the scan on the general window, with the lags the racer measured, none
/// is overtaken — at 125 Hz (12 ms of rows held four refreshes, which the
/// old start just before `T` tore every frame), at 250 Hz (5.5 ms held two)
/// and at 425 Hz (2.6 ms of drawing, 3.8 ms with the writes, held three). Wakes up to 700 µs late.
#[test]
fn slow_rows_race_behind_the_scan_even_or_uneven() {
    for (row, frames, last) in [(499, 4, 12_000), (249, 2, 5_500), (147, 3, 2_600)] {
        for uneven in [false, true] {
            at_row(row);
            let mut sim = Sim::new(700, 31 + u64::from(row));
            let mut r = racer(false);
            let mut pl = Player::new(sim.t + 500);
            pl.uneven = uneven;
            let mut warm = 0;
            for n in 1..=300u32 {
                pl.frame(&mut sim, &mut r, n, frames, last, 300, false, &mut |_, _| (0, WIDTH));
                pl.between(&mut sim, &mut r, 300);
                if n == 20 {
                    // (The first frames plan from the estimate, the lags not yet measured.)
                    warm = r.stats.late_pairs.load(Relaxed);
                }
            }
            let all = r.stats.late_pairs.load(Relaxed);
            assert_eq!(all - warm, 0, "{row} us, held {frames}, rows {last} us, uneven {uneven}: late pairs");
            assert!(sim.under_scan() <= all);
            assert_eq!(sim.backwards, 0);
        }
    }
}

/// At a fast refresh a raced frame held two refreshes or more never has a
/// second pass (it goes whole, `Heavy`), and one every refresh still
/// carries its bottom rows to the next (`Carry`): 250 and 212 Hz, light
/// rows with the split on, wakes up to 700 µs late; every bottom row
/// first shown in the refresh after its top row when carried, nothing late
/// or under the scan.
#[test]
fn no_second_pass_at_a_fast_refresh_carry_stays() {
    for row in [249, 294] {
        at_row(row);
        let mut sim = Sim::new(700, 7);
        let mut r = racer(true);
        let mut pl = Player::new(sim.t + 500);
        let mut modes = Vec::new();
        for n in 1..=200u32 {
            let frames = if n <= 100 { 1 } else { 2 };
            modes.push(pl.frame(&mut sim, &mut r, n, frames, 1_000, 200, true, &mut |_, _| (0, WIDTH)));
            pl.between(&mut sim, &mut r, 200);
        }
        assert!(!modes.contains(&Split::Second), "{row}: a second pass");
        assert_eq!(r.stats.second.load(Relaxed), 0);
        assert!(modes[..100].iter().filter(|&&m| m == Split::Carry).count() > 90, "{row}: carried");
        assert!(modes[100..].iter().all(|&m| m == Split::Heavy), "{row}: held two, whole");
        let late = r.stats.late_pairs.load(Relaxed) + r.stats.split_late.load(Relaxed);
        assert!(late <= 2, "{row}: {late} late");
        assert!(sim.under_scan() <= late);
        assert_eq!(sim.backwards, 0);
        r.flush_into(&mut sim, &mut pl.dirty, true);
        pl.blit(&mut sim);
        let canvas: Vec<u32> = pl.bytes.chunks(3).map(id).collect();
        assert!(sim.panel == canvas, "{row}");
    }
}

/// A raced frame with slow rows that comes late anyway sends the next ones
/// to the blit (counted, a mode flip each way), for the dwell; the dwell
/// doubles each time that happens; a fresh Formula forgets it all.
#[test]
fn a_late_slow_frame_sends_the_next_to_the_blit_for_a_dwell() {
    at_row(249);
    let mut sim = Sim::new(0, 3);
    let mut r = racer(false);
    // Measured frames of 4.4 ms rows (5.6 ms with the writes) held two (they fit: raced).
    let mut pl = Player::new(sim.t + 500);
    for n in 1..=30 {
        pl.frame(&mut sim, &mut r, n, 2, 4_400, 200, false, &mut |_, _| (0, WIDTH));
        pl.between(&mut sim, &mut r, 200);
    }
    let est = 4_400;
    assert!(r.fits(est, false), "5.6 ms rows at 250 Hz fit");
    // One came late.
    r.slow_now = true;
    r.slow_late = true;
    let flips = r.stats.mode_flips.load(Relaxed);
    let mut blitted = 0;
    while !r.fits(est, false) {
        blitted += 1;
        assert!(r.take_blit_whole(), "a blitted frame goes whole");
        assert!(blitted < 10_000);
    }
    assert_eq!(blitted, 2 * BLIT_DWELL, "the dwell doubled after a late frame");
    assert_eq!(r.stats.mode_flips.load(Relaxed) - flips, 2);
    assert!(!r.take_blit_whole(), "a raced frame is not");
    // A new Formula: the dwell and the record go.
    r.slow_late = true;
    assert!(r.fits(est, true));
    assert_eq!(r.dwell, BLIT_DWELL);
}

/// The interval between frames as shown, in tenths of a refresh: four
/// frames two refreshes apart and one three apart; a gap (a pause) starts
/// again.
#[test]
fn the_interval_between_frames_is_counted_in_refreshes() {
    at_row(249);
    let mut r = racer(false);
    let c = C();
    let mut at = 1_000u32;
    for k in [2, 2, 2, 3] {
        r.shown(at);
        at += k * c;
    }
    r.shown(at);
    r.shown(at + 200 * c);
    let s = r.stats;
    assert_eq!((s.iv_n.load(Relaxed), s.iv_sum.load(Relaxed), s.iv_sumsq.load(Relaxed)), (4, 90, 3 * 400 + 900));
    assert_eq!(s.iv_max.load(Relaxed), 30);
}

/// At a fast refresh a start past its window goes to the next refresh,
/// held one refresh or more alike (nothing written under the scan), and
/// the frame after is timed from where the moved frame really went: one
/// late wake costs one retarget, not a burst. 250 Hz: a frame every
/// refresh (1.6 ms; a 2.5 ms stall of the loop every 100 frames), every
/// 2nd (4.6 ms with the writes; a 1.7 ms stall, past its 1.5 ms late room), wakes otherwise on time.
#[test]
fn a_late_start_at_a_fast_refresh_waits_a_refresh_once() {
    at_row(249);
    for (frames, last, stall) in [(1, 1_300, 2_500), (2, 3_400, 1_700)] {
        let mut sim = Sim::new(0, 17);
        let mut r = racer(false);
        let mut pl = Player::new(sim.t + 500);
        let mut misses = 0;
        for n in 1..=1_000u32 {
            if n % 100 == 50 {
                sim.t += stall;
            }
            pl.frame(&mut sim, &mut r, n, frames, last, 300, false, &mut |_, _| (0, WIDTH));
            // (The loop's deadline miss: the frame ended after the next was due.)
            misses += u32::from(sim.t + 300 > pl.wake);
            pl.between(&mut sim, &mut r, 300);
        }
        // (The stalled frame itself, one a stall: the frame after it comes
        // a refresh later in full. Counted against the old target the next
        // came sooner, three a stall; and with no move at all, five.)
        assert!(misses <= 10, "held {frames}: {misses} deadline misses for 10 stalls");
        let (late, retargets) = (r.stats.late_pairs.load(Relaxed), r.stats.retargets.load(Relaxed));
        assert_eq!(late, 0, "held {frames}: late pairs");
        assert!(retargets <= 12, "held {frames}: {retargets} retargets for 10 stalls: a burst");
        assert!(sim.under_scan() == 0);
    }
}

/// A Formula that goes back to the blit soon after it came back from it
/// (near the line) waits twice as long each time: no flapping.
#[test]
fn back_to_the_blit_soon_after_doubles_the_dwell() {
    at_row(249);
    let mut r = racer(false);
    // Slow rows, past any window: blitted.
    assert!(!r.fits(9_000, true));
    let mut n = 1;
    while !r.fits(4_000, false) {
        n += 1;
    }
    assert_eq!(n, BLIT_DWELL, "the first dwell");
    // Raced a few frames, then too slow again: the dwell doubles.
    assert!(!r.fits(9_000, false));
    let mut n = 1;
    while !r.fits(4_000, false) {
        n += 1;
    }
    assert_eq!(n, 2 * BLIT_DWELL, "back soon: twice as long");
    assert_eq!(r.stats.mode_flips.load(Relaxed), 4);
}

/// The plan before fast refresh, frozen (main 30c6972, `Beam::plan` and
/// `late_share`): `(target, err, wait_us, late_by, retarget)`.
fn frozen_plan(row_us: u32, now: Reading, first_us: u32, last_us: u32, write_us: u32, margin: u32, spare: bool) -> (u32, i32, u32, u32, bool) {
    let c = i64::from(crate::scan::Clock::new(row_us, now).cycle());
    let u = i64::from(now.pos);
    let e = i64::from(last_us.max(first_us));
    let w = i64::from(write_us) + 2 * i64::from(margin);
    let late_lead = i64::from(first_us) + w;
    let room = (e - late_lead).max(0);
    let late_room = (room * 3 / 4).min(1_500);
    let lead = late_lead + late_room;
    let mut target = ((u + lead + c / 2) / c).max(1);
    let err = u + lead - target * c;
    let late_by = (err - late_room).max(0) as u32;
    let retarget = late_by > 0 && spare;
    let wait_us = if retarget {
        target += 1;
        (c - err).max(0) as u32
    } else {
        (-err - (room - late_room)).max(0) as u32
    };
    (target as u32, err as i32, wait_us, late_by, retarget)
}

/// `Racer::start` before fast refresh, frozen (main 30c6972): the split,
/// the counts, the wait; `(mode, err, waited, target, late)` (`late`: the
/// start late for its window, the frame's `hitch` since the JIT's late
/// watch, which reads it).
fn frozen_start(r: &mut Racer, io: &mut Sim, est_us: u32, frames: u32, pre_us: u32) -> (Split, i32, u32, u32, bool) {
    let now = io.read_scan().unwrap();
    let write = r.write_budget();
    let last = if r.last_us > 0 { r.last_us } else { est_us.max(PAIRS as u32 * write) };
    let first = if r.first_us > 0 { r.first_us } else { last / PAIRS as u32 };
    let (target, err, wait_us, late_by, retarget) = frozen_plan(r.row_us, now, first, last, write, MARGIN_US, frames >= 2);
    let catch_up = (err.max(0) as u32).min(r.cycle() / 2) / 2 + std::mem::take(&mut r.behind);
    let room = frames >= 2 && second_room(frames, last, pre_us, r.cycle());
    let now_room = second_room(frames, last, pre_us + catch_up, r.cycle());
    let on_time = late_by == 0 && !retarget && now_room;
    let second = frames >= 2 && r.split && r.hyst.next(room) && on_time;
    let mut mode = race_split(r.split, frames, second, r.cycle());
    let forced = r.whole > 0 && matches!(mode, Split::Carry | Split::Second);
    r.whole = r.whole.saturating_sub(1);
    if forced {
        mode = Split::Heavy;
    }
    r.overran = false;
    r.race.begin(mode);
    let waited = if wait_us > 0 { Racer::wait_for(io, wait_us) } else { 0 };
    (mode, err, waited, target, late_by > 0)
}

/// At the default timing, a frame whose rows keep up with the scan takes
/// the code before fast refresh (`start_default`): the same plan, split,
/// wait and record as a frozen copy of it (main 30c6972), scan position by
/// scan position, held 1, 2 or 4 refreshes; and the general path for slow
/// rows.
#[test]
fn the_default_path_plans_as_before_fast_refresh() {
    for frames in [1u32, 2, 4] {
        for (first, last) in [(90u32, 1_350u32), (230, 4_000), (480, 7_100), (60, 900)] {
            for k in 0..64u64 {
                let at = 3 * u64::from(C()) + k * u64::from(C()) / 64;
                let (mut a, mut b) = (racer(true), racer(true));
                for r in [&mut a, &mut b] {
                    (r.first_us, r.last_us) = (first, last);
                }
                let (mut sa, mut sb) = (Sim::new(0, 7), Sim::new(0, 7));
                (sa.t, sb.t) = (at, at);
                let lags = a.start(&mut sa, last + PAIRS as u32 * 74, frames, 800);
                assert!(!lags, "rows that keep up: no lags");
                let (mode, err, waited, target, late) = frozen_start(&mut b, &mut sb, last + PAIRS as u32 * 74, frames, 800);
                let fa = a.frame.unwrap();
                let what = format!("held {frames}, first {first}, last {last}, at {k}/64");
                assert_eq!((fa.err, fa.waited, fa.beam.target(), fa.hitch, fa.slow), (err, waited, target, late, false), "{what}");
                assert_eq!((a.mode(), sa.t), (mode, sb.t), "{what}");
            }
        }
    }
    // Rows slower than the scan: the general path, their lags noted.
    let mut r = racer(true);
    (r.first_us, r.last_us) = (300, 300 + 16 * R());
    let mut s = Sim::new(0, 7);
    assert!(r.start(&mut s, 9_000, 2, 800), "slow rows: pair_lags");
}

/// At the default timing `Racer::end`'s `hitch` is a frame late or
/// started late for its window (the JIT's late watch,
/// `fx_psi::LateWatch`): every late start says so, a pair late or not
/// (most late starts of light rows still make every pair: their write
/// budget is larger than their writes), and a frame on time says nothing.
#[test]
fn a_late_start_at_the_default_timing_is_a_hitch() {
    at_row(499);
    let (mut starts, mut quiet, mut late_frames) = (0, 0, 0);
    for stall in (600u64..=3_000).step_by(40) {
        let mut sim = Sim::new(0, 23);
        let mut r = racer(false);
        let mut pl = Player::new(sim.t + 500);
        for n in 1..=100u32 {
            if n % 20 == 10 {
                // (Behind its wake: the loop's tick late.)
                sim.t = sim.t.max(pl.wake) + stall;
            }
            let ls = r.stats.late_starts.load(Relaxed);
            pl.frame(&mut sim, &mut r, n, 1, 1_300, 300, false, &mut |_, _| (0, WIDTH));
            let started_late = r.stats.late_starts.load(Relaxed) > ls;
            let (_, late, hitch) = pl.end;
            assert_eq!(hitch, late || started_late, "stall {stall}, frame {n}");
            starts += u32::from(started_late);
            quiet += u32::from(started_late && !late);
            late_frames += u32::from(late);
            pl.between(&mut sim, &mut r, 300);
        }
    }
    assert!(starts >= 20 && quiet > 0, "{starts} late starts, {quiet} with no late pair, {late_frames} late frames");
}
