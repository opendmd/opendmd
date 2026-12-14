//! A formula look streamed to the panel (the firmware's `panel::Stream`):
//! each pair drawn, then paced (`Pacer::wait`), then written, against a
//! plan that allowed each pair `planned` µs. A model on the host with the
//! core's pacer and judge.
//!
//! - An allowance short of what a pair really costs (drawing and write)
//!   lands pairs past their deadline, a seam (gif.4 allowed the racer's
//!   180 µs write and the rows' drawing; on a board 2.6% of its frames
//!   tore).
//! - An allowance under a pair's slot (`R`) makes the first pair the one
//!   the plan only just fits when the scan is about to come round to it:
//!   then that one pair running over the allowance at all (a hiccup, an
//!   interrupt as the refresh ends) writes it as the scan reaches it, a
//!   seam inside the pair, however ample the allowance is for the rest
//!   (gif.5: 0.45% of frames, all inside a pair, the allowance 1.8 times
//!   the mean). A plan that keeps a pair's slot in hand never does.
//!   (gif.3's allowance, over `R`, hid it: the plan then fits the last
//!   pair, the first with time to spare.)

use opendmd_core::scan::{Judge, Pacer, Reading, DEFAULT_ROW_US};

const R: u32 = DEFAULT_ROW_US;
const C: u32 = R * 16;

fn read(t: u32, phase: u32) -> Reading {
    Reading { pos: (t + phase) % C, at: t }
}

/// A frame's every pair streamed, the plan made at each scan phase over a
/// refresh (every `step` µs): (torn, of them in a pair, given up, frames).
/// Each pair is allowed `planned` and costs `draw` + `write`; the first
/// pair `first_extra` more; the plan keeps `room`.
fn frames(planned: u32, room: u32, draw: u32, write: u32, first_extra: u32, step: usize) -> (u32, u32, u32, u32) {
    let (mut torn, mut in_pair, mut gave, mut n, mut t0) = (0, 0, 0, 0, 0u32);
    // (`t0` far from 0: the clock wraps as the board's.)
    for phase in (0..C).step_by(step) {
        n += 1;
        t0 = t0.wrapping_add(100_000);
        let mut t = t0;
        let Some((p, _)) = Pacer::plan_room(R, read(t, phase), 0xFFFF, planned, 30, room, 30_000) else {
            gave += 1;
            continue;
        };
        t += first_extra;
        let mut j = Judge::with_clock(p.clock());
        for k in 0..16 {
            t += draw;
            loop {
                let w = p.wait(k, read(t, phase));
                if w == 0 {
                    break;
                }
                t += w.min(50);
            }
            let b = read(t, phase);
            t += write;
            j.pair(k, b, read(t, phase));
        }
        torn += u32::from(j.straddled);
        in_pair += u32::from(j.in_pair);
    }
    (torn, in_pair, gave, n)
}

/// The blacksmith's sparks with the kernel: ~112 µs a pair's drawing.
const DRAW: u32 = 112;

#[test]
fn an_allowance_short_of_a_pairs_cost_tears() {
    // gif.4: the racer's write (180) and the drawing, against real writes
    // of 250-400 µs (a blit's pair is allowed 300).
    for write in [250, 320, 400] {
        let (t, ..) = frames(180 + DRAW, 0, DRAW, write, 0, 37);
        assert!(t > 0, "write {write}: {t} torn");
    }
}

#[test]
fn the_first_pair_running_over_tears_inside_it_without_room() {
    // gif.5: allowed 463 a pair, costing 259 (as measured), the first pair
    // now and then a few hundred µs more.
    for extra in [250, 400] {
        let (torn, in_pair, gave, n) = frames(463, 0, DRAW, 147, extra, 1);
        assert!(torn > 0 && torn == in_pair, "extra {extra}: {torn} torn, {in_pair} in a pair of {n}");
        assert_eq!(gave, 0);
        // A pair's slot in hand: none.
        let (torn, _, gave, n) = frames(463, R, DRAW, 147, extra, 1);
        assert_eq!((torn, gave), (0, 0), "extra {extra}, room: {torn} torn of {n}");
    }
    // gif.3's allowance (over a pair's slot): none either way.
    let (torn, ..) = frames(300 + 4500 / 16 + 40, 0, DRAW, 147, 400, 1);
    assert_eq!(torn, 0);
}

#[test]
fn an_allowance_of_the_measured_cost_and_room_never_tears() {
    for write in [120, 180, 250, 320, 400, 500] {
        // What the firmware allows: a blit's write and the drawing, or the
        // measured cost and an eighth, if more; a pair's slot in hand.
        let planned = (300 + DRAW).max((DRAW + write) * 9 / 8);
        let (t, _, gave, n) = frames(planned, R, DRAW, write, 0, 37);
        assert_eq!((t, gave), (0, 0), "write {write}: {t} torn of {n}");
    }
}
