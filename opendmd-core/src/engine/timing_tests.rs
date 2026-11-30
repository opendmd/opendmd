//! A GIF's speed on the panel as the engine times it: each frame's
//! successor from the tick that showed it (`now.max(due) + delay`), so a
//! late wake is never caught up in a burst, and each frame's lateness (the
//! wake's latency and the work before the tick, ~0.1-0.3 ms on the
//! firmware) adds to the loop: 20 ms frames play ~0.9 % slow, 100 ms
//! ~0.2 %. (The browser's page ticks at the refresh; its player decodes
//! each frame at its due time instead: opendmd-web `Player::tick`.)

use super::*;
use gif::{DisposalMethod, Encoder, Frame, Repeat};
use std::borrow::Cow;
use std::io::Cursor;

const PATH: &str = "/gifs/Consoles/NES_Timing_01.gif";

/// `frames` frames of `delay_cs` centiseconds each, colours alternating.
fn gif(frames: usize, delay_cs: u16) -> Vec<u8> {
    let mut out = Vec::new();
    {
        let mut enc = Encoder::new(&mut out, 128, 32, &[]).unwrap();
        enc.set_repeat(Repeat::Infinite).unwrap();
        for i in 0..frames {
            let mut f = Frame {
                width: 1,
                height: 1,
                buffer: Cow::Owned(vec![1u8]),
                dispose: DisposalMethod::Keep,
                delay: delay_cs,
                ..Default::default()
            };
            f.palette = Some(vec![0, 0, 0, (i * 40) as u8, 0, 255]);
            enc.write_frame(&f).unwrap();
        }
    }
    out
}

struct Mem(Vec<u8>);

impl Source for Mem {
    fn open(&self, path: &str) -> io::Result<Box<dyn ReadSeek>> {
        if path == PATH {
            Ok(Box::new(Cursor::new(self.0.clone())))
        } else {
            Err(io::Error::new(io::ErrorKind::NotFound, path.to_string()))
        }
    }
}

fn engine(bytes: Vec<u8>) -> Engine {
    let cat = FileCatalog::build(Cursor::new(PATH.as_bytes().to_vec()), &Filter::new()).unwrap();
    let sched = Scheduler::new(cat.len(), crate::scheduler::Mode::Sequential, 0);
    let dwell = DwellPolicy {
        min: Duration::from_secs(3600),
        max: Duration::from_secs(3600),
        min_loops: 1,
    };
    Engine::new(Box::new(cat), sched, dwell, Box::new(Mem(bytes)))
}

/// What drives the engine: the firmware's loop, which sleeps until the
/// frame is due and wakes up to `late` after it (the wake's own latency,
/// then the work before the tick), varying.
#[derive(Clone, Copy, Debug)]
struct Clock {
    late: Duration,
}

/// A frame as it went up: when (wall) and its content position.
#[derive(Clone, Copy, Debug)]
struct Shown {
    at: Duration,
    elapsed: Duration,
}

/// Plays `bytes` under `clock` for `wall` and returns every frame shown.
fn play(bytes: Vec<u8>, clock: Clock, wall: Duration) -> Vec<Shown> {
    let mut e = engine(bytes);
    let mut canvas = Canvas::new();
    let mut shown = Vec::new();
    let mut i: u64 = 0;
    let mut now = Duration::ZERO;
    while now < wall {
        let out = e.tick(now, &mut canvas).unwrap();
        let mut due = None;
        if let TickOutcome::Frame {
            playing,
            next_frame_at,
            ..
        } = out
        {
            shown.push(Shown {
                at: now,
                elapsed: playing.elapsed,
            });
            due = Some(next_frame_at);
        } else if let Some(d) = e.frame_due() {
            due = Some(d);
        }
        i += 1;
        now = next(clock, i, now, due);
    }
    shown
}

fn next(clock: Clock, i: u64, now: Duration, due: Option<Duration>) -> Duration {
    // 0.2..1.0 of `late`, varying frame to frame.
    let k = 0.2 + ((i * 7919) % 9) as f64 * 0.1;
    let d = due.unwrap_or(now + Duration::from_millis(1));
    d.max(now) + Duration::from_nanos((clock.late.as_nanos() as f64 * k) as u64)
}

/// Content time over wall time, between the first frame shown at or after
/// `from` and the last before `to`: 1.0 is exact, 0.8 plays 20 % slow.
fn speed(shown: &[Shown], from: Duration, to: Duration) -> f64 {
    let run: Vec<_> = shown.iter().filter(|s| s.at >= from && s.at < to).collect();
    let (a, b) = (run.first().unwrap(), run.last().unwrap());
    (b.elapsed - a.elapsed).as_secs_f64() / (b.at - a.at).as_secs_f64()
}

/// The content never runs ahead of the wall clock by more than one frame
/// (and the tick that showed it): no catch-up burst.
fn no_burst(shown: &[Shown], delay: Duration, tick: Duration) -> Result<(), String> {
    // Content ahead of wall, from each frame on: its maximum over every later
    // frame, scanned backwards.
    let mut ahead_max: Option<(i128, usize)> = None;
    for (i, s) in shown.iter().enumerate().rev() {
        let lead = s.elapsed.as_nanos() as i128 - s.at.as_nanos() as i128;
        if let Some((m, j)) = ahead_max {
            let over = m - lead;
            let limit = (delay + tick).as_nanos() as i128;
            if over > limit {
                return Err(format!(
                    "frames {i}..{j}: content {:?} in wall {:?}",
                    shown[j].elapsed - s.elapsed,
                    shown[j].at - s.at
                ));
            }
        }
        if ahead_max.is_none_or(|(m, _)| lead > m) {
            ahead_max = Some((lead, i));
        }
    }
    Ok(())
}

/// The delays measured (ms), as the task's file set: 20, 30, 40, 70, 100.
const DELAYS_CS: [u16; 5] = [2, 3, 4, 7, 10];

/// A run: 30 loops of a 10-frame file.
fn run_for(delay_cs: u16) -> Duration {
    Duration::from_millis(u64::from(delay_cs) * 10 * 10 * 30)
}

fn report(name: &str, clock: Clock, tick: Duration) -> Vec<(u16, f64)> {
    let mut out = Vec::new();
    for cs in DELAYS_CS {
        let wall = run_for(cs);
        let shown = play(gif(10, cs), clock, wall);
        let delay = Duration::from_millis(u64::from(cs) * 10);
        let s = speed(&shown, Duration::ZERO, wall);
        eprintln!(
            "{name:>14} {:>3} ms frames: loop {:>7.1} ms for {:>5} ms of delays, speed {:.4} ({:+.2} %)",
            cs * 10,
            delay.as_secs_f64() * 1000.0 * 10.0 / s,
            cs * 100,
            s,
            (s - 1.0) * 100.0
        );
        no_burst(&shown, delay, tick).unwrap_or_else(|e| panic!("{name} {} ms: {e}", cs * 10));
        out.push((cs, s));
    }
    out
}

#[test]
fn the_panel_plays_a_gif_within_a_percent_of_its_speed_and_never_ahead() {
    // Up to 0.3 ms late a frame (0.18 ms on average): measured, 20 ms
    // frames at 0.9911, 30 at 0.9940, 40 at 0.9955, 70 at 0.9974, 100 at
    // 0.9982. Slow by the lateness over the delay, never fast.
    let late = Duration::from_micros(300);
    for (cs, s) in report("panel wake", Clock { late }, late) {
        let mean_late = 0.18e-3;
        let want = 1.0 / (1.0 + mean_late / (f64::from(cs) / 100.0));
        assert!((s - want).abs() < 0.001 && s < 1.0, "{} ms frames: {s:.4}, want ~{want:.4}", cs * 10);
    }
}

/// The rule, as the panel sees it: a frame's successor is timed from the
/// tick that showed it; however late the tick, nothing is caught up.
#[test]
fn a_late_frame_is_not_caught_up() {
    let ms = Duration::from_millis;
    let mut e = engine(gif(10, 4));
    let mut canvas = Canvas::new();
    let at = |e: &mut Engine, canvas: &mut Canvas, t: u64| match e.tick(ms(t), canvas).unwrap() {
        TickOutcome::Frame { next_frame_at, .. } => next_frame_at,
        other => panic!("at {t} ms: {other:?}"),
    };
    assert!(matches!(e.tick(ms(0), &mut canvas).unwrap(), TickOutcome::Frame { .. }));
    assert_eq!(e.frame_due(), Some(ms(40)));
    assert_eq!(at(&mut e, &mut canvas, 40), ms(80));
    // 15 ms late (a card read): the next a whole frame on.
    assert_eq!(at(&mut e, &mut canvas, 95), ms(135));
    // A stall: the same, no burst after it.
    assert_eq!(at(&mut e, &mut canvas, 600), ms(640));
    assert!(matches!(e.tick(ms(610), &mut canvas).unwrap(), TickOutcome::Idle));
    assert_eq!(at(&mut e, &mut canvas, 640), ms(680));
}
