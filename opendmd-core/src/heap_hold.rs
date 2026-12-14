//! When the panel may hold a buffer it can do without (the Formula look's
//! working memory and picture) beside the network's needs, and when it
//! gives it back.
//!
//! - **Take by need.** A buffer is taken only with its own bytes, the
//!   yield line and a margin free ([`Rules::take_at`]).
//! - **Give back for a cause, not a sample.** The causes ([`Cause`]): an
//!   upload in hand (or just asked for or finished); a request refused for
//!   want of heap a moment ago; the free heap under the line while a
//!   download runs (a file sent from the card; not a status reply); the
//!   free heap under the line on every pass for [`Rules::sustain`] (a real
//!   shortage, not a status reply's 25 ms); the free heap under
//!   [`Rules::floor`] at any pass. A dip that is none of these is ridden
//!   out.
//! - **Come back [`Rules::calm`] after the last cause.** The wait restarts
//!   only on a cause. While a buffer is not held its causes are read on the
//!   heap as it would be with it held (the free heap less its bytes), so
//!   three downloads that would take a held look under the floor keep it
//!   waiting, and a status read that would not, does not.
//!
//! The firmware steps a [`Hold`] each pass of its main loop
//! (`formula_look::Looks`), on its own clock (`now`: any
//! monotonic `Duration`).

use core::time::Duration;

/// Why a buffer was given back.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Cause {
    /// An upload in hand, or asked for, taken or finished a moment ago.
    Upload,
    /// The free heap under the line with a download under way.
    Download,
    /// A request was refused for want of heap a moment ago.
    Refused,
    /// The free heap under the line for [`Rules::sustain`] on end.
    Low,
    /// The free heap under [`Rules::floor`].
    Floor,
}

impl Cause {
    /// The status's name for it (`/api/status` `formula_look.yielded.cause`).
    pub fn name(self) -> &'static str {
        match self {
            Cause::Upload => "upload",
            Cause::Download => "download",
            Cause::Refused => "refused",
            Cause::Low => "low",
            Cause::Floor => "floor",
        }
    }

    /// As a byte (0 is "none"), for an atomic.
    pub fn as_u8(self) -> u8 {
        match self {
            Cause::Upload => 1,
            Cause::Low => 2,
            Cause::Floor => 3,
            Cause::Download => 4,
            Cause::Refused => 5,
        }
    }

    pub fn from_u8(b: u8) -> Option<Cause> {
        match b {
            1 => Some(Cause::Upload),
            2 => Some(Cause::Low),
            3 => Some(Cause::Floor),
            4 => Some(Cause::Download),
            5 => Some(Cause::Refused),
            _ => None,
        }
    }
}

/// The numbers a [`Hold`] goes by (bytes, times).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Rules {
    /// The yield line: what the network's transients need free.
    pub line: u32,
    /// Under this at any pass: give back at once.
    pub floor: u32,
    /// Under the line this long on end: give back.
    pub sustain: Duration,
    /// Taken again no sooner than this after the last cause.
    pub calm: Duration,
    /// Free beyond the buffer and the line for a take.
    pub margin: u32,
}

impl Rules {
    /// The free heap a take of `need` bytes asks for.
    pub fn take_at(&self, need: u32) -> u32 {
        need.saturating_add(self.line).saturating_add(self.margin)
    }
}

/// What the network is doing at a step: an upload in hand (or a moment
/// ago), a download under way, a request refused for want of heap a
/// moment ago.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Net {
    pub upload: bool,
    pub download: bool,
    pub refused: bool,
}

/// A give-back: why, the free heap then (before the buffer went) and when.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Yield {
    pub cause: Cause,
    pub free: u32,
    pub at: Duration,
}

/// One buffer's take-and-give state.
#[derive(Clone, Debug)]
pub struct Hold {
    rules: Rules,
    /// When a cause was last seen.
    last_cause: Option<Duration>,
    /// Since when the (projected) free heap has been under the line.
    under_since: Option<Duration>,
    /// The last give-back.
    last_yield: Option<Yield>,
    /// Give-backs since this was made.
    yields: u32,
    /// The lowest free heap seen while held, since the take (`None`: not
    /// held, or not stepped since).
    low: Option<u32>,
    /// A cause seen while held that the caller could not act on (a
    /// transition ran): it still stands at the next step, until the buffer
    /// goes.
    pending: Option<Cause>,
}

impl Hold {
    pub fn new(rules: Rules) -> Hold {
        Hold {
            rules,
            last_cause: None,
            under_since: None,
            last_yield: None,
            yields: 0,
            low: None,
            pending: None,
        }
    }

    pub fn rules(&self) -> &Rules {
        &self.rules
    }

    /// One pass at `now`: the free heap `free`, the buffer's bytes `need`,
    /// whether it is `held`, what the network is doing (`net`). The cause,
    /// if any; the caller gives a held buffer back for it (when it can: not
    /// during a transition) and says so ([`gave_back`]). A cause the caller
    /// could not act on is given again at every step while the buffer is
    /// held: a floor met during a transition gives the buffer back as soon
    /// as the transition is over.
    ///
    /// [`gave_back`]: Self::gave_back
    pub fn step(&mut self, now: Duration, free: u32, need: u32, held: bool, net: Net) -> Option<Cause> {
        // Not held: the heap as it would be with it.
        let seen = if held { free } else { free.saturating_sub(need) };
        self.low = held.then(|| self.low.map_or(free, |l| l.min(free)));
        let sustained = if seen < self.rules.line {
            let since = *self.under_since.get_or_insert(now);
            now.saturating_sub(since) >= self.rules.sustain
        } else {
            self.under_since = None;
            false
        };
        let cause = if net.upload {
            Some(Cause::Upload)
        } else if net.refused {
            Some(Cause::Refused)
        } else if seen < self.rules.floor {
            Some(Cause::Floor)
        } else if net.download && seen < self.rules.line {
            Some(Cause::Download)
        } else if sustained {
            Some(Cause::Low)
        } else {
            None
        };
        if cause.is_some() {
            self.last_cause = Some(now);
        }
        if !held {
            self.pending = None;
            return cause;
        }
        let cause = cause.or(self.pending);
        self.pending = cause;
        cause
    }

    /// The caller gave the buffer back at `now` for `cause`, with `free`
    /// free just before.
    pub fn gave_back(&mut self, now: Duration, cause: Cause, free: u32) {
        self.last_yield = Some(Yield { cause, free, at: now });
        self.yields = self.yields.saturating_add(1);
        self.under_since = None;
        self.low = None;
        self.pending = None;
    }

    /// Whether a take of `need` bytes may be asked for at `now` with
    /// `free` free: no cause for [`Rules::calm`], and room by need.
    pub fn may_take(&self, now: Duration, free: u32, need: u32) -> bool {
        self.waiting(now).is_none() && free >= self.rules.take_at(need)
    }

    /// How long until a take may be asked for (`None`: not waiting).
    pub fn waiting(&self, now: Duration) -> Option<Duration> {
        let t = self.last_cause?;
        (t + self.rules.calm).checked_sub(now).filter(|d| !d.is_zero())
    }

    /// The buffer was taken: its lowest free heap counts from here.
    pub fn took(&mut self) {
        self.low = None;
        self.under_since = None;
        self.pending = None;
    }

    /// Another buffer in its place (a new look): no wait carried over (an
    /// upload still in hand is seen again at the next step).
    pub fn reset(&mut self) {
        self.last_cause = None;
        self.under_since = None;
        self.low = None;
        self.pending = None;
    }

    pub fn last_yield(&self) -> Option<Yield> {
        self.last_yield
    }

    pub fn yields(&self) -> u32 {
        self.yields
    }

    /// The lowest free heap the steps saw while it was held, since the take.
    pub fn low(&self) -> Option<u32> {
        self.low
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const KB: u32 = 1024;
    const MS: fn(u64) -> Duration = Duration::from_millis;

    /// The firmware's look: the 20 KB line, a 13 KB floor (`admit::FLOOR`),
    /// 500 ms, 10 s, an 8 KB margin.
    fn look_rules() -> Rules {
        Rules {
            line: 20 * KB,
            floor: crate::admit::FLOOR,
            sustain: MS(500),
            calm: Duration::from_secs(10),
            margin: 8 * KB,
        }
    }

    /// The documented status read's dip: ~13 KB for ~30 ms.
    const STATUS_DIP: u32 = 13 * KB;

    /// A look that does not draw (scratch, picture, box: ~21.5 KB).
    const PLAIN: u32 = 21_500;
    /// One that paints: two canvas planes more.
    const PAINTS: u32 = PLAIN + 8 * 1024 + 4;

    /// A main loop over a heap trace: `base(t)` is the free heap with the
    /// buffer not held (ms → B), the buffer's `need` comes off it while
    /// held; `upload(t)` the upload signal. A pass every `pass` ms. What
    /// happened: held at each pass, takes, give-backs (with their causes).
    struct Run {
        held: Vec<(u64, bool)>,
        takes: u32,
        yields: Vec<(u64, Cause, u32)>,
        floor: u32,
    }

    fn run(
        hold: &mut Hold,
        need: u32,
        until_ms: u64,
        pass: u64,
        base: impl Fn(u64) -> u32,
        upload: impl Fn(u64) -> bool,
        download: impl Fn(u64) -> bool,
    ) -> Run {
        let mut held = false;
        let mut r = Run { held: Vec::new(), takes: 0, yields: Vec::new(), floor: u32::MAX };
        let mut t = 0;
        while t <= until_ms {
            let now = MS(t);
            let free = |held: bool| base(t).saturating_sub(if held { need } else { 0 });
            // (The firmware's order: the draw takes, then the pass's end
            // steps the policy.)
            if !held && hold.may_take(now, free(false), need) {
                held = true;
                hold.took();
                r.takes += 1;
            }
            let f = free(held);
            r.floor = r.floor.min(f);
            let net = Net { upload: upload(t), download: download(t), refused: false };
            if let Some(c) = hold.step(now, f, need, held, net) {
                if held {
                    hold.gave_back(now, c, f);
                    held = false;
                    r.yields.push((t, c, f));
                }
            }
            r.held.push((t, held));
            t += pass;
        }
        r
    }

    fn held_from(r: &Run, from_ms: u64, to_ms: u64) -> bool {
        r.held.iter().filter(|(t, _)| *t >= from_ms && *t <= to_ms).all(|(_, h)| *h)
    }

    /// The firmware's old rule, for the red half: take at a fixed 48 KB,
    /// give back on any pass under the line, after a give-back take again
    /// only after 10 s unbroken at 48 KB.
    fn old_policy(need: u32, until_ms: u64, pass: u64, base: impl Fn(u64) -> u32) -> Vec<(u64, bool)> {
        let (mut held, mut yielded, mut calm_since) = (false, false, None::<u64>);
        let mut out = Vec::new();
        let mut t = 0;
        while t <= until_ms {
            if !held {
                let room = base(t) >= 48 * KB;
                let ok = if !yielded {
                    room
                } else if !room {
                    calm_since = None;
                    false
                } else {
                    let s = *calm_since.get_or_insert(t);
                    t - s >= 10_000
                };
                if ok {
                    held = true;
                    yielded = false;
                    calm_since = None;
                }
            }
            if held && base(t) - need < 20 * KB {
                held = false;
                yielded = true;
            }
            out.push((t, held));
            t += pass;
        }
        out
    }

    /// The status polled every 2 s: each read holds ~13 KB for ~30 ms (the
    /// copy, a piece, the TCP segments and the radio's frames of them).
    /// The panel free without the look: 54.5 KB (the prototype's).
    fn polled(t: u64) -> u32 {
        let base = 54_500;
        if t % 2000 < 30 {
            base - STATUS_DIP
        } else {
            base
        }
    }

    #[test]
    fn a_status_poll_every_two_seconds_keeps_the_look() {
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 60_000, 10, polled, |_| false, |_| false);
        assert_eq!(r.takes, 1);
        assert!(r.yields.is_empty(), "{:?}", r.yields);
        // (Taken at the first pass clear of a poll.)
        assert!(held_from(&r, 100, 60_000));
        // The dips were seen: the lowest while held is the poll's.
        assert_eq!(h.low(), Some(54_500 - STATUS_DIP - PLAIN));
        // Red: the old rule held it until the first poll after its take
        // (2 s), and never took it again.
        let old = old_policy(PLAIN, 60_000, 10, polled);
        assert!(old.iter().any(|(_, h)| *h));
        assert!(old.iter().filter(|(t, _)| *t >= 2000).all(|(_, h)| !h));
    }

    #[test]
    fn a_painting_look_is_taken_only_with_room_and_then_holds() {
        // Free 49.2 KB without it: the old rule's 48 KB took it, leaving
        // 19.5 KB, under the line, and it gave itself back at once. By
        // need it is not taken at all (no take-and-give loop) ...
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PAINTS, 30_000, 10, |_| 49_152 + 1024, |_| false, |_| false);
        assert_eq!((r.takes, r.yields.len()), (0, 0));
        // ... and taken at its threshold (its bytes, the line, the margin)
        // it holds under status reads that each take 13 KB.
        let at = look_rules().take_at(PAINTS);
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PAINTS, 30_000, 10, |t| if t % 2000 < 30 { at - STATUS_DIP } else { at }, |_| false, |_| false);
        assert_eq!((r.takes, r.yields.len()), (1, 0));
        assert!(held_from(&r, 100, 30_000));
    }

    /// Three downloads at once from 10 s to 40 s: the free heap swings
    /// between requests (a pseudo-random walk, high now and then) and
    /// each request's peak goes deep.
    fn three_downloads(t: u64) -> u32 {
        let base = 54_500;
        if !(10_000..40_000).contains(&t) {
            return base;
        }
        // A request every ~150 ms per worker: deep for 40 ms, then between
        // requests anything from 12 to 30 KB used.
        let phase = t % 150;
        let k = (t / 150).wrapping_mul(2_654_435_761) % 18;
        if phase < 40 {
            base - 30 * KB
        } else {
            base - (12 + k as u32) * KB
        }
    }

    #[test]
    fn three_downloads_give_it_back_once_and_it_comes_back_after() {
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 70_000, 5, three_downloads, |_| false, |_| false);
        // Given back once, early in the load, for the floor; not taken
        // again while the load runs (the would-be heap goes under the
        // floor at every request), so no take-and-give loop.
        assert_eq!(r.yields.len(), 1, "{:?}", r.yields);
        let (at, cause, _) = r.yields[0];
        assert!((10_000..10_200).contains(&at), "{at}");
        assert_eq!(cause, Cause::Floor);
        assert_eq!(r.takes, 2);
        assert!(r.held.iter().filter(|(t, _)| (10_200..40_000).contains(t)).all(|(_, h)| !h));
        // Back 10 s after the load's last cause, within 15 s of its end.
        let back = r.held.iter().find(|(t, h)| *t > 40_000 && *h).map(|(t, _)| *t).unwrap();
        assert!((49_000..=55_000).contains(&back), "back at {back}");
        assert_eq!(h.last_yield().map(|y| y.cause), Some(Cause::Floor));
        // The heap never went under the floor with it held for more than
        // the one pass that saw it.
        assert!(r.floor >= 54_500 - 30 * KB - PLAIN);
    }

    #[test]
    fn several_downloads_under_the_line_give_it_back_at_once() {
        // Downloads that take 14 KB, the look held: the free heap under
        // the line but over the floor. Told several are under way at once,
        // the look goes at the first pass under the line, before the heap can
        // go deeper (the emulator: 4.9 KB with the look held, reached in a
        // dissolve, where it is not given back).
        let gentle = |t: u64| if (10_000..40_000).contains(&t) { 54_500 - 14 * KB } else { 54_500 };
        let busy = |t: u64| (10_000..40_000).contains(&t);
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 70_000, 5, gentle, |_| false, busy);
        assert_eq!(r.yields.len(), 1, "{:?}", r.yields);
        assert_eq!((r.yields[0].0, r.yields[0].1), (10_000, Cause::Download));
        let back = r.held.iter().find(|(t, h)| *t > 40_000 && *h).map(|(t, _)| *t).unwrap();
        assert!((49_000..=50_100).contains(&back), "back at {back}");
        // Not told: half a second later, for the shortage.
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 70_000, 5, gentle, |_| false, |_| false);
        assert_eq!((r.yields[0].0, r.yields[0].1), (10_500, Cause::Low));
        // Downloads with room to spare are not a cause: the heap over the
        // line leaves the look alone.
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 20_000, 10, |_| 60 * KB + PLAIN, |_| false, |_| true);
        assert!(r.yields.is_empty());
        assert!(held_from(&r, 0, 20_000));
    }

    #[test]
    fn a_status_read_beside_one_download_gives_it_back() {
        // A look held with 12 KB over the line. One download takes 5 KB
        // (still over the line): held. A status read beside it takes the
        // heap under the line (but over the floor): with the download
        // under way that is a cause at once, not a dip ridden out for
        // 500 ms close to `admit::FLOOR`. (Taken at its threshold, 8 KB
        // over, the same read would meet the floor: a cause too.)
        let at = look_rules().take_at(PLAIN) + 4 * KB;
        let one = |t: u64| (5_000..15_000).contains(&t);
        let base = move |t: u64| at - if one(t) { 5 * KB } else { 0 } - if t % 2000 < 30 { STATUS_DIP } else { 0 };
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 30_000, 5, base, |_| false, one);
        assert_eq!(r.yields.len(), 1, "{:?}", r.yields);
        assert_eq!((r.yields[0].0, r.yields[0].1), (6_000, Cause::Download));
        // The heap with it held never went under the floor.
        assert!(r.floor >= crate::admit::FLOOR, "{}", r.floor);
        // The download alone (no status read beside it) is not a cause.
        let alone = move |t: u64| at - if one(t) { 5 * KB } else { 0 };
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 30_000, 5, alone, |_| false, one);
        assert!(r.yields.is_empty());
        // Nor the status read alone.
        let reads = move |t: u64| at - if t % 2000 < 30 { STATUS_DIP } else { 0 };
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 30_000, 5, reads, |_| false, |_| false);
        assert!(r.yields.is_empty());
    }

    #[test]
    fn a_refused_request_gives_it_back() {
        let mut h = Hold::new(look_rules());
        let net = Net { refused: true, ..Net::default() };
        assert_eq!(h.step(MS(0), 40 * KB, PLAIN, true, net), Some(Cause::Refused));
        h.gave_back(MS(0), Cause::Refused, 40 * KB);
        assert!(!h.may_take(MS(9_999), 80 * KB, PLAIN));
        assert!(h.may_take(MS(10_000), 80 * KB, PLAIN));
    }

    #[test]
    fn low_is_none_when_not_held() {
        let mut h = Hold::new(look_rules());
        h.step(MS(0), 30 * KB, PLAIN, true, Net::default());
        assert_eq!(h.low(), Some(30 * KB));
        h.step(MS(10), 60 * KB, PLAIN, false, Net::default());
        assert_eq!(h.low(), None);
    }

    #[test]
    fn an_upload_gives_it_back_and_it_is_back_ten_seconds_after() {
        // An upload from 5 s to 12 s (in hand, or a moment ago); the heap
        // itself fine throughout.
        let up = |t: u64| (5_000..12_000).contains(&t);
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 40_000, 10, |_| 60 * KB, up, |_| false);
        assert_eq!(r.yields.len(), 1);
        assert_eq!(r.yields[0].0, 5_000);
        assert_eq!(r.yields[0].1, Cause::Upload);
        let back = r.held.iter().find(|(t, h)| *t > 5_000 && *h).map(|(t, _)| *t).unwrap();
        assert!((21_990..=22_010).contains(&back), "back at {back}");
        // A run of uploads with gaps under 10 s: off for the whole run.
        let run_of = |t: u64| [(5_000, 6_000), (12_000, 13_000), (20_000, 21_000)].iter().any(|&(a, b)| (a..b).contains(&t));
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 40_000, 10, |_| 60 * KB, run_of, |_| false);
        assert_eq!(r.yields.len(), 1);
        assert!(r.held.iter().filter(|(t, _)| (5_000..30_990).contains(t)).all(|(_, h)| !h));
        assert!(held_from(&r, 31_000, 40_000));
    }

    #[test]
    fn a_sustained_shortage_gives_it_back_a_passing_one_does_not() {
        // Under the line (but over the floor) for 400 ms: ridden out.
        let dip = |from: u64, ms: u64| move |t: u64| if (from..from + ms).contains(&t) { 16 * KB + PLAIN } else { 60 * KB + PLAIN };
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 20_000, 10, dip(5_000, 400), |_| false, |_| false);
        assert!(r.yields.is_empty());
        // For 600 ms: given back at 500 ms.
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 20_000, 10, dip(5_000, 600), |_| false, |_| false);
        assert_eq!(r.yields.len(), 1);
        assert_eq!((r.yields[0].0, r.yields[0].1), (5_500, Cause::Low));
        assert_eq!(r.yields[0].2, 16 * KB);
        // Back 10 s after the last cause: the shortage, as it would be
        // with the look held, was seen last at 5.5 s (100 ms more under
        // the line is not a cause).
        let back = r.held.iter().find(|(t, h)| *t > 5_500 && *h).map(|(t, _)| *t).unwrap();
        assert!((15_500..=15_620).contains(&back), "back at {back}");
    }

    #[test]
    fn under_the_floor_gives_it_back_at_once() {
        let mut h = Hold::new(look_rules());
        let r = run(&mut h, PLAIN, 3_000, 10, |t| if t == 1_000 { PLAIN + 11 * KB } else { PLAIN + 40 * KB }, |_| false, |_| false);
        assert_eq!(r.yields, vec![(1_000, Cause::Floor, 11 * KB)]);
        assert_eq!(h.yields(), 1);
        assert!(h.waiting(MS(1_000)).is_some());
        assert_eq!(h.waiting(MS(11_000)), None);
    }

    #[test]
    fn a_cause_met_during_a_transition_gives_it_back_after() {
        // The emulator's look lane: three downloads and the dissolves'
        // 24 KB took the free heap to 4.9 KB with the look held, but only
        // ever during a transition, when the look is not given back.
        let mut h = Hold::new(look_rules());
        let t = |ms| MS(ms);
        // In a transition: under the floor, not given back by the caller.
        assert_eq!(h.step(t(0), 5 * KB, PLAIN, true, Net::default()), Some(Cause::Floor));
        // Still in it, the heap back up: the cause stands.
        assert_eq!(h.step(t(10), 30 * KB, PLAIN, true, Net::default()), Some(Cause::Floor));
        // Over: given back now.
        assert_eq!(h.step(t(400), 30 * KB, PLAIN, true, Net::default()), Some(Cause::Floor));
        h.gave_back(t(400), Cause::Floor, 30 * KB);
        // Back 10 s after the cause itself (the heap fine since).
        assert!(!h.may_take(t(9_999), 60 * KB, PLAIN));
        assert!(h.may_take(t(10_000), 60 * KB, PLAIN));
        // A cause met while not held is not carried into the next hold.
        let mut h = Hold::new(look_rules());
        assert_eq!(h.step(t(0), 5 * KB, PLAIN, false, Net::default()), Some(Cause::Floor));
        h.took();
        assert_eq!(h.step(t(10_000), 60 * KB, PLAIN, true, Net::default()), None);
    }

    #[test]
    fn a_new_look_does_not_inherit_the_wait() {
        let mut h = Hold::new(look_rules());
        assert_eq!(h.step(MS(0), 8 * KB, PLAIN, true, Net::default()), Some(Cause::Floor));
        h.gave_back(MS(0), Cause::Floor, 8 * KB);
        assert!(!h.may_take(MS(1_000), 60 * KB, PLAIN));
        h.reset();
        assert!(h.may_take(MS(1_000), 60 * KB, PLAIN));
        // The last give-back is still reported.
        assert_eq!(h.last_yield().map(|y| y.free), Some(8 * KB));
    }

    #[test]
    fn cause_bytes_round_trip() {
        for c in [Cause::Upload, Cause::Download, Cause::Refused, Cause::Low, Cause::Floor] {
            assert_eq!(Cause::from_u8(c.as_u8()), Some(c));
        }
        assert_eq!(Cause::from_u8(0), None);
        assert_eq!(look_rules().take_at(PLAIN), PLAIN + 28 * KB);
    }
}
