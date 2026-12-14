//! A GIF's own Formula over a real GIF through the real engine: the
//! blacksmith (`art/Blacksmith.gif`, 16 frames of 80 ms) with the Formula
//! written for it (`tests/gif-formula/Blacksmith.psi`: sparks at each blow,
//! embers, firelight), fed the way the firmware feeds it (each GIF frame's
//! `NowPlaying`, then `apply`), the clock ticking unevenly.
//!
//!     cargo test --features psi --test gif_formula

#![cfg(feature = "psi")]

use opendmd_core::fx_psi::{FormulaLook, GifFrame};
use opendmd_core::psi;
use opendmd_core::{Canvas, DwellPolicy, Engine, FileCatalog, Filter, Mode, ReadSeek, Scheduler, Source, TickOutcome};
use std::io::Cursor;
use std::time::Duration;

const GIF: &[u8] = include_bytes!("../../art/Blacksmith.gif");
const PATH: &str = "/gifs/Originals/Blacksmith.gif";
const FORGE: &str = include_str!("gif-formula/Blacksmith.psi");

struct One;

impl Source for One {
    fn open(&self, path: &str) -> std::io::Result<Box<dyn ReadSeek>> {
        if path == PATH {
            Ok(Box::new(Cursor::new(GIF.to_vec())))
        } else {
            Err(std::io::Error::new(std::io::ErrorKind::NotFound, path.to_string()))
        }
    }
}

fn engine() -> Engine {
    let cat = FileCatalog::build(Cursor::new(PATH.as_bytes().to_vec()), &Filter::new()).unwrap();
    let sched = Scheduler::new(1, Mode::Sequential, 0);
    let dwell = DwellPolicy { min: Duration::from_secs(600), max: Duration::from_secs(600), min_loops: 1 };
    Engine::new(Box::new(cat), sched, dwell, Box::new(One))
}

/// Steps of 3 to 41 ms, and now and then a stall of 130 ms (the next GIF
/// frame goes up late), the same every run.
fn steps() -> impl Iterator<Item = Duration> {
    let mut x = 0x2545_f491u32;
    std::iter::from_fn(move || {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        Some(Duration::from_millis(if x.is_multiple_of(97) { 130 } else { 3 + u64::from(x % 39) }))
    })
}

/// Ten loops of the GIF on an uneven clock: every picture the look shows
/// is drawn at the GIF frame on screen (`gif.frame`), its loop
/// (`gif.loop`) and the time into it (`gif.t`), in step with the engine.
#[test]
fn in_step_over_ten_loops() {
    // Red: the frame (k/16); green: the loop; blue: the seconds into the
    // loop (of 1.28). (A look reads the picture under it: a trace of it.)
    let probe = "loop 3600\nrgb(gif.frame/16 + 1/32, gif.loop/16 + 1/32, gif.t/1.28 + ub/1000)\n";
    let mut look = FormulaLook::for_gif(&psi::build(probe).unwrap()).unwrap();
    assert!(look.take());
    let mut e = engine();
    let mut canvas = Canvas::new();
    let (mut now, mut shown, mut frames) = (Duration::ZERO, 0u32, 0u32);
    let mut last: Option<(u32, u32, Duration, Duration)> = None;
    let mut stalls = 0;
    let mut step = steps();
    while last.is_none_or(|l| l.1 < 10) {
        let check = |look: &mut FormulaLook, canvas: &mut Canvas, (f, laps, loop_at, up): (u32, u32, Duration, Duration), pos: Duration, now: Duration| {
            let px = look.apply(now, canvas, 0).as_bytes()[..3].to_vec();
            let want_f = ((f as f64 / 16.0 + 1.0 / 32.0) * 255.0).round() as i32;
            let want_l = ((laps as f64 / 16.0 + 1.0 / 32.0) * 255.0).round() as i32;
            // The time into the loop: the frame's start, and how long it has
            // been up, held to its 80 ms.
            let into = now.saturating_sub(up).min(Duration::from_millis(80));
            let secs = (pos + into - loop_at).as_secs_f64();
            let want_t = (secs / 1.28 * 255.0).round() as i32;
            assert!((i32::from(px[0]) - want_f).abs() <= 1, "frame {f} loop {laps} at {now:?}: red {} for {want_f}", px[0]);
            assert!((i32::from(px[1]) - want_l).abs() <= 1, "frame {f} loop {laps} at {now:?}: green {} for {want_l}", px[1]);
            assert!((i32::from(px[2]) - want_t).abs() <= 2, "frame {f} loop {laps} at {now:?}: blue {} for {want_t}", px[2]);
        };
        match e.tick(now, &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => {
                look.gif_frame(GifFrame::of(&playing), now);
                let l = (playing.loop_frame, playing.laps, playing.loop_at, now);
                check(&mut look, e.display_mut(&mut canvas), l, playing.elapsed, now);
                last = Some(l);
                frames += 1;
            }
            TickOutcome::Idle => {
                // The look's own frames between the GIF's.
                if let (Some(l), Some(due)) = (last, look.due()) {
                    if due <= now {
                        let pos = e.now_playing().unwrap().elapsed;
                        check(&mut look, e.display_mut(&mut canvas), l, pos, now);
                        shown += 1;
                    }
                }
            }
            TickOutcome::Exhausted => panic!("nothing plays"),
        }
        let d = step.next().unwrap();
        stalls += u32::from(d > Duration::from_millis(80));
        now += d;
    }
    assert!(frames >= 150 && shown > 100, "{frames} GIF frames, {shown} of the look's own");
    assert!(stalls >= 5, "{stalls} stalls: the test does not test late frames");
}

/// The blacksmith's own Formula: it compiles, only paints (one canvas
/// plane), the panel's JIT takes it, and its pictures over the real GIF at
/// set positions (frame 0, the heavy blow, and 40 ms into it; frame 4, the
/// tap; frame 10, between blows; frame 0 of the third loop) are these.
#[test]
fn the_blacksmith_golden() {
    let prog = psi::compile(FORGE).unwrap();
    assert!(prog.paint_only());
    let mut look = FormulaLook::for_gif(&psi::build(FORGE).unwrap()).unwrap();
    assert_eq!(look.buffer_bytes(), FormulaLook::BUFFER_BYTES + core::mem::size_of::<psi::Ink>());
    assert!(look.take());
    let mut e = engine();
    let mut canvas = Canvas::new();
    let want: &[(u32, u32, u64)] = &[(0, 0, 0), (0, 0, 40), (4, 0, 20), (10, 0, 0), (0, 2, 0), (0, 2, 40)];
    let mut got = Vec::new();
    let mut now = Duration::ZERO;
    let mut on: Option<(u32, u32, Duration)> = None;
    while got.len() < want.len() {
        if let TickOutcome::Frame { playing, .. } = e.tick(now, &mut canvas).unwrap() {
            look.gif_frame(GifFrame::of(&playing), now);
            on = Some((playing.loop_frame, playing.laps, now));
        }
        if let Some((f, laps, up)) = on {
            let (wf, wl, into) = want[got.len()];
            if (f, laps) == (wf, wl) && now == up + Duration::from_millis(into) {
                let px = look.apply(now, e.display_mut(&mut canvas), 0).as_bytes().to_vec();
                got.push(fnv(&px));
            }
        }
        now += Duration::from_millis(10);
        assert!(now < Duration::from_secs(10), "positions not reached: {got:x?}");
    }
    // The sparks move, and differ by loop.
    assert_ne!(got[0], got[1]);
    assert_ne!(got[1], got[5]);
    assert_eq!(
        got,
        [
            0xc956075f8244dc07,
            0xceda8d3e1c0269de,
            0x74459f845b38b392,
            0x6fe3f08ab783ec88,
            0x4bb2bbe9becf64d7,
            0xaa6e73e46ca32a5d,
        ],
        "{got:#x?}");
}

fn fnv(b: &[u8]) -> u64 {
    b.iter().fold(0xcbf2_9ce4_8422_2325u64, |h, &x| (h ^ u64::from(x)).wrapping_mul(0x100_0000_01b3))
}

const FORGE_CUES: &str = include_str!("gif-formula/Blacksmith-cues.psi");

/// Cues over ten loops on the uneven clock: every picture reads, for
/// `cue strike = 0, 4`, which of the two went up last, the one before,
/// and the seconds since it went up, counted in the GIF's own time from
/// that frame's start; on the GIF frame's own refresh (the tick it goes
/// up) `since(strike)` is 0: a spark leaves as the hammer lands.
#[test]
fn cues_in_step_over_ten_loops() {
    // Red: which (0 or 1); green: the seconds since (of 1.36: the most is
    // 0.96 s and a held frame); blue: which before.
    let probe = "loop 3600\ncue strike = 0, 4\nrgb(strike/2 + 1/4, min(since(strike), 1.36)/1.36 + ub/1000, was(strike)/2 + 1/4)\n";
    let mut look = FormulaLook::for_gif(&psi::build(probe).unwrap()).unwrap();
    assert!(look.take());
    let mut e = engine();
    let mut canvas = Canvas::new();
    let mut now = Duration::ZERO;
    // The last strike: (which, its start in the file, which before).
    let mut strike: Option<(u32, Duration, u32)> = None;
    let mut on: Option<(u32, Duration, Duration)> = None;
    let (mut at_blow, mut checked) = (0u32, 0u32);
    let mut step = steps();
    let check = |look: &mut FormulaLook, canvas: &mut Canvas, s: (u32, Duration, u32), pos: Duration, up: Duration, now: Duration| {
        let px = look.apply(now, canvas, 0).as_bytes()[..3].to_vec();
        let into = now.saturating_sub(up).min(Duration::from_millis(80));
        let since = (pos + into - s.1).as_secs_f64();
        let want = [
            ((f64::from(s.0) / 2.0 + 0.25) * 255.0).round() as i32,
            (since.min(1.36) / 1.36 * 255.0).round() as i32,
            ((f64::from(s.2) / 2.0 + 0.25) * 255.0).round() as i32,
        ];
        for c in 0..3 {
            assert!((i32::from(px[c]) - want[c]).abs() <= 2, "{s:?} at {now:?} (pos {pos:?}): channel {c} {} for {}", px[c], want[c]);
        }
        since
    };
    while on.is_none_or(|_| e.now_playing().is_none_or(|p| p.laps < 10)) {
        match e.tick(now, &mut canvas).unwrap() {
            TickOutcome::Frame { playing, .. } => {
                look.gif_frame(GifFrame::of(&playing), now);
                if playing.loop_frame == 0 || playing.loop_frame == 4 {
                    let was = strike.map_or(0, |s| s.0);
                    strike = Some((u32::from(playing.loop_frame == 4), playing.elapsed, was));
                }
                on = Some((playing.loop_frame, playing.elapsed, now));
                if let Some(s) = strike {
                    let since = check(&mut look, e.display_mut(&mut canvas), s, playing.elapsed, now, now);
                    if playing.loop_frame == 0 || playing.loop_frame == 4 {
                        assert_eq!(since, 0.0);
                        at_blow += 1;
                    }
                    checked += 1;
                }
            }
            TickOutcome::Idle => {
                if let (Some((_, pos, up)), Some(s), Some(due)) = (on, strike, look.due()) {
                    if due <= now {
                        check(&mut look, e.display_mut(&mut canvas), s, pos, up, now);
                        checked += 1;
                    }
                }
            }
            TickOutcome::Exhausted => panic!("nothing plays"),
        }
        now += step.next().unwrap();
    }
    assert!(at_blow >= 20 && checked > 250, "{at_blow} blows, {checked} pictures");
}

/// The blacksmith's own Formula with cues (`cue strike = 0, 4`): only
/// paints, and its pictures over the real GIF at set positions (the heavy
/// blow as it lands and 40 ms after, the tap as it lands and 60 ms after,
/// frame 10 between blows, the blow in the third loop) are these; the
/// sparks of a blow and of the tap differ.
#[test]
fn the_blacksmith_with_cues_golden() {
    let prog = psi::compile(FORGE_CUES).unwrap();
    assert!(prog.paint_only());
    assert_eq!(prog.cues().frames(0), &[0, 4]);
    let mut look = FormulaLook::for_gif(&psi::build(FORGE_CUES).unwrap()).unwrap();
    assert!(look.take());
    let mut e = engine();
    let mut canvas = Canvas::new();
    let want: &[(u32, u32, u64)] = &[(0, 0, 0), (0, 0, 40), (4, 0, 0), (4, 0, 60), (10, 0, 0), (0, 2, 0)];
    let mut got = Vec::new();
    let mut now = Duration::ZERO;
    let mut on: Option<(u32, u32, Duration)> = None;
    while got.len() < want.len() {
        if let TickOutcome::Frame { playing, .. } = e.tick(now, &mut canvas).unwrap() {
            look.gif_frame(GifFrame::of(&playing), now);
            on = Some((playing.loop_frame, playing.laps, now));
        }
        if let Some((f, laps, up)) = on {
            let (wf, wl, into) = want[got.len()];
            if (f, laps) == (wf, wl) && now == up + Duration::from_millis(into) {
                let px = look.apply(now, e.display_mut(&mut canvas), 0).as_bytes().to_vec();
                got.push(fnv(&px));
            }
        }
        now += Duration::from_millis(10);
        assert!(now < Duration::from_secs(10), "positions not reached: {got:x?}");
    }
    assert_ne!(got[0], got[1]);
    assert_ne!(got[3], got[1]);
    assert_eq!(
        got,
        [
            0xc956075f8244dc07,
            0xb979568d13a2f176,
            0xd890b305b5f3eeee,
            0xedc981d8eea4dd35,
            0x6fe3f08ab783ec88,
            0x4bb2bbe9becf64d7,
        ],
        "{got:#x?}"
    );
}
