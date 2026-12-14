//! A formula look streamed to the panel (the firmware's `panel::Stream`):
//! each pair drawn, then paced (`Pacer::wait`), then written, against a
//! plan that allowed each pair `planned` µs. A model on the host with the
//! core's pacer and judge: an allowance short of what a pair really costs
//! (drawing and write) lands pairs past their deadline, a seam; one that
//! covers it never does. (gif.4 allowed the racer's 180 µs write and the
//! rows' drawing; on a board 2.6% of its frames tore.)

use opendmd_core::scan::{Judge, Pacer, Reading, DEFAULT_ROW_US};

const R: u32 = DEFAULT_ROW_US;
const C: u32 = R * 16;

fn read(t: u32, phase: u32) -> Reading {
    Reading { pos: (t + phase) % C, at: t }
}

/// Torn frames of `n` (scan phases spread over a refresh) for a plan
/// allowing `planned` a pair against `draw` + `write` real.
fn torn(planned: u32, draw: u32, write: u32, begin_extra: u32) -> (u32, u32, u32) {
    let (mut torn, mut gave, mut t0) = (0, 0, 0u32);
    // (`t0` far from 0: the clock wraps as the board's.)
    for phase in (0..C).step_by(37) {
        t0 = t0.wrapping_add(100_000);
        let mut t = t0;
        let Some((p, _)) = Pacer::plan(R, read(t, phase), 0xFFFF, planned, 30, 30_000) else {
            gave += 1;
            continue;
        };
        t += begin_extra;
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
    }
    (torn, gave, C.div_ceil(37))
}

/// The blacksmith's sparks with the kernel: ~112 µs a pair's drawing.
const DRAW: u32 = 112;

#[test]
fn an_allowance_short_of_a_pairs_cost_tears() {
    // gif.4: the racer's write (180) and the drawing, against real writes
    // of 250-400 µs (a blit's pair is allowed 300).
    for write in [250, 320, 400] {
        let (t, ..) = torn(180 + DRAW, DRAW, write, 0);
        assert!(t > 0, "write {write}: {t} torn");
    }
}

#[test]
fn an_allowance_of_the_measured_cost_never_tears() {
    for write in [120, 180, 250, 320, 400, 500] {
        // What the firmware allows: a blit's write and the drawing, or the
        // measured cost and an eighth, if more.
        let planned = (300 + DRAW).max((DRAW + write) * 9 / 8);
        let (t, gave, n) = torn(planned, DRAW, write, 0);
        assert_eq!((t, gave), (0, 0), "write {write}: {t} torn of {n}");
        // gif.3's (the governor's mean with the decoding, a blit's write).
        let (t, ..) = torn(300 + 4500 / 16 + 40, DRAW, write.min(400), 0);
        assert_eq!(t, 0, "gif.3 at write {write}");
    }
}
