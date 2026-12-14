//! Refresh-synchronised blits: writing a frame into the panel's one DMA
//! buffer without the scan showing half of it.
//!
//! The panel is single-buffered (`config::DOUBLE_BUFFER` in the firmware):
//! the I2S DMA reads the buffer the blit writes, row pair after row pair
//! (rows `y` and `y + 16` share every DMA word), top to bottom, every ~8 ms.
//! A blit is much faster than a scan (a full frame ~1.2 ms), so it overtakes
//! the scan at most once: if it does, the pairs on either side of the
//! crossing first show the new frame a refresh apart — a seam for one
//! refresh, which drifts up or down the panel with the beat between the
//! GIF's frame rate and the refresh (a scrolling marquee shows it as a wave).
//!
//! Each row pair `k` has a slot in every refresh `n`, `[n*C + k*R, n*C +
//! (k+1)*R)` of scan time (`R` a pair's share, `C = 16 R` a refresh). A
//! frame is clean when every dirty pair is written after its slot in some
//! refresh `T - 1` and before its slot in refresh `T`, the same `T` for all:
//! then refresh `T` is the first to show any of it, and shows all of it.
//! [`Pacer`] picks `T` for a blit and says, before each pair, how long to
//! wait for its slot in `T - 1` to pass; [`Judge`] checks a blit afterwards
//! from the scan positions read around each pair's write.
//!
//! Positions are microseconds of scan time into the refresh (`0..C`), read
//! together with a microsecond clock; [`Clock`] turns them into one running
//! scan time, the wraps counted from the clock (the scan runs in real time),
//! so a wait or a sleep longer than half a refresh cannot lose one.

/// Row pairs in a refresh (rows `y` and `y + HEIGHT / 2` go out together).
pub const PAIRS: usize = crate::canvas::HEIGHT / 2;

/// The default panel timing's row-pair time on the classic ESP32 (µs):
/// i2s 8 (a 10 MHz clock), min_refresh 60, measured 499 µs a pair, 7,984 µs
/// a refresh (125 Hz). Every value [`Pacing`] derives from the measured row
/// time equals the constant it replaced at exactly this row time.
pub const DEFAULT_ROW_US: u32 = 499;
/// A refresh at the default timing (µs).
pub const DEFAULT_CYCLE_US: u32 = DEFAULT_ROW_US * PAIRS as u32;

/// The scan reading's error at the default timing (µs): the position is
/// read off the DMA descriptor being sent, and the longest is ~102 µs at a
/// 10 MHz clock (`hub75_scan_pos`): 8 of the row's 39 passes, 1,024
/// clocks. Between timings with the same plane split (the library's
/// transition bit: 125 and 250 Hz both have T 2) it follows the row time;
/// at T 3 (212, 425 Hz) a descriptor is 8 of 23 passes, so the row time
/// alone gives 60 µs at 212 Hz where the clock (10 MHz) says 102, and 30
/// at 425 Hz where it says 51: never under [`READ_ERROR_MIN_US`], so 425
/// Hz is right and 212 Hz is 42 µs short (stage 2: the shim's descriptor
/// time).
pub const READ_ERROR_US: u32 = 102;
/// The least the reading's error can be (µs): 1,024 clocks at the
/// classic's fastest real clock, 20 MHz.
pub const READ_ERROR_MIN_US: u32 = 51;
/// What one row pair's write is allowed beyond the reading error (µs),
/// raced (`racer`: ~74 measured for a full pair from IRAM, at 10 and at
/// 20 MHz alike, plus a little) and through the GIF pacer (spans as well:
/// ~0.68 µs a pixel), untinted and tinted. Not the scan's: the CPU's.
pub const RACE_WRITE_BASE_US: u32 = 78;
pub const RACE_WRITE_BASE_TINTED_US: u32 = 228;
pub const BLIT_WRITE_BASE_US: u32 = 198;
pub const BLIT_WRITE_BASE_TINTED_US: u32 = 348;

/// A split blit's bottom pass sleeps until this long (µs) before its last
/// pair may be written — the pairs before it are free by then, and their
/// deadlines are most of a refresh away — then paces the rest. At the
/// default timing; [`Pacing::split_lead_us`] at another (six pairs' slots).
pub const SPLIT_LEAD_US: u32 = 3_000;

/// The display loop's sleep when its frame is already behind, at the
/// default timing (µs; [`Pacing::catchup_sleep_us`]): a yield, not a hold.
pub const CATCHUP_SLEEP_US: u32 = 1_000;

/// A raced frame's time left out of a refresh when every refresh is a
/// frame: the loop's own work around it (the wake, the publishing) and
/// the margin of its window, µs. Software time: the same at every refresh.
pub const BEAM_SLACK_US: u32 = 1_500;

/// What a raced frame held two refreshes or more may take at the least
/// (µs): the CPU share the default timing gives a frame every refresh
/// (`DEFAULT_CYCLE_US - BEAM_SLACK_US`, ~6.5 ms of every ~8 ms). At 125 Hz
/// half a held frame is already more; at a fast refresh it keeps a
/// Formula that ran every refresh at 125 Hz at that rate or faster.
pub const RACED_FLOOR_US: u32 = DEFAULT_CYCLE_US - BEAM_SLACK_US;

/// The panel's pacing at one measured row-pair time (µs; 0: the scan
/// can't be read): the absolute times the beam, the racer and the pacer
/// use, derived so that at [`DEFAULT_ROW_US`] each equals the constant it
/// replaced (`pacing_equals_todays_constants_at_the_default_timing`).
///
/// Times that follow the scan (the reading's error, the split pass's lead,
/// the catch-up yield) scale with the row time. Times that are the loop's
/// or the scheduler's own (a wake's lateness, a 1 ms tick, the loop's work
/// around a frame: [`BEAM_SLACK_US`], [`BEAM_LATE_ROOM_US`],
/// [`SECOND_ROOM_US`], [`BURST_SLACK_US`], [`POST_US`]) do not.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Pacing {
    row_us: u32,
}

impl Pacing {
    pub const fn new(row_us: u32) -> Self {
        Pacing { row_us }
    }

    pub const fn row_us(&self) -> u32 {
        self.row_us
    }

    pub const fn cycle_us(&self) -> u32 {
        self.row_us * PAIRS as u32
    }

    /// `v` (µs at the default timing) at this row time, to the nearest µs:
    /// exactly `v` at [`DEFAULT_ROW_US`].
    const fn scaled(&self, v: u32) -> u32 {
        ((v as u64 * self.row_us as u64 + DEFAULT_ROW_US as u64 / 2) / DEFAULT_ROW_US as u64) as u32
    }

    /// The scan reading's error ([`READ_ERROR_US`] at the default, at
    /// least [`READ_ERROR_MIN_US`]).
    pub const fn read_error_us(&self) -> u32 {
        let e = self.scaled(READ_ERROR_US);
        if e < READ_ERROR_MIN_US {
            READ_ERROR_MIN_US
        } else {
            e
        }
    }

    /// What a raced pair's write is allowed in the beam's plan: 180 µs
    /// (330 tinted) at the default, 129 (279) at 250 Hz.
    pub const fn race_write_us(&self, tinted: bool) -> u32 {
        let base = if tinted { RACE_WRITE_BASE_TINTED_US } else { RACE_WRITE_BASE_US };
        base + self.read_error_us()
    }

    /// What a blit's pair write is allowed in the GIF pacer's plan: 300 µs
    /// (450 tinted) at the default, 249 (399) at 250 Hz, 249 at 425 Hz
    /// (where 300 left a full frame no target at all).
    pub const fn blit_write_us(&self, tinted: bool) -> u32 {
        let base = if tinted { BLIT_WRITE_BASE_TINTED_US } else { BLIT_WRITE_BASE_US };
        base + self.read_error_us()
    }

    /// The split blit's bottom-pass lead ([`SPLIT_LEAD_US`] at the
    /// default).
    pub const fn split_lead_us(&self) -> u32 {
        self.scaled(SPLIT_LEAD_US)
    }

    /// The loop's catch-up yield ([`CATCHUP_SLEEP_US`] at the default; an
    /// eighth of a refresh). 1 ms with no scan.
    pub const fn catchup_sleep_us(&self) -> u32 {
        if self.row_us == 0 {
            CATCHUP_SLEEP_US
        } else {
            self.scaled(CATCHUP_SLEEP_US)
        }
    }

    /// A fast refresh: one too short to hold a second pass's room
    /// ([`SECOND_ROOM_US`]), a late wake ([`BURST_SLACK_US`]) and the
    /// lightest frame's rows (16 full-pair writes of ~74 µs): under ~6.2
    /// ms, so 212, 250, 326 and 425 Hz; not 125 or 137 Hz. At a fast
    /// refresh raced frames have no [`Split::Second`] and may be held any
    /// whole number of refreshes ([`beam_unit`], `fx_psi::Governor`).
    pub const fn fast(&self) -> bool {
        self.row_us > 0 && self.cycle_us() < SECOND_ROOM_US + BURST_SLACK_US + PAIRS as u32 * 74
    }
}

/// Kept from a frame's deadline for what follows a synchronised blit's
/// last wait: the last pair's write (up to 450 µs tinted) and the loop's
/// own work after the blit (a log line, the status), µs.
pub const POST_US: u32 = 1_000;

/// How long a synchronised frame blit may wait for the scan, from when it
/// starts: as long as that keeps the next frame on time
/// ([`fit_us`](Self::fit_us)). Past that it writes at once. (A Formula's
/// frames race the beam instead, `scan::Beam`; until console-c a fast
/// Formula's paced blit could also stretch past its next frame's time.)
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Budget {
    /// Wait at all (`false`: written at once, nothing counted).
    pub sync: bool,
    /// Until the next frame is due, µs.
    pub left_us: u32,
    /// A Formula's frame held on the refresh grid for this write
    /// ([`Budget::held`]): never written unpaced for want of time.
    pub held: bool,
}

impl Budget {
    /// No waiting at all: written at once.
    pub const NONE: Budget = Budget {
        sync: false,
        left_us: 0,
        held: false,
    };

    /// A blit whose next frame is due in `left_us`.
    pub fn frame(left_us: u32) -> Budget {
        Budget {
            sync: true,
            left_us,
            held: false,
        }
    }

    /// A Formula's frame under a streamed look, held on the refresh grid
    /// so the stream has its wait (`fx_psi::set_look_over`): as
    /// [`frame`](Self::frame), and its waits may run to two refreshes
    /// whatever is left ([`stream_fit_us`]): late, never a seam.
    pub fn held(left_us: u32) -> Budget {
        Budget {
            held: true,
            ..Budget::frame(left_us)
        }
    }

    /// Waiting this long still leaves the next frame on time (0: written
    /// at once).
    pub fn fit_us(&self) -> u32 {
        if !self.sync {
            return 0;
        }
        self.left_us.saturating_sub(POST_US)
    }
}

/// One scan reading: the position in the refresh (µs of scan) and the
/// clock (µs, wrapping) when it was read.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Reading {
    pub pos: u32,
    pub at: u32,
}

/// Scan readings unwrapped onto one running scan time, counted from the
/// start of the refresh the first reading was in.
#[derive(Clone, Copy, Debug)]
pub struct Clock {
    row_us: u32,
    first: Reading,
}

impl Clock {
    pub fn new(row_us: u32, first: Reading) -> Self {
        Clock { row_us, first }
    }

    pub fn cycle(&self) -> u32 {
        self.row_us * PAIRS as u32
    }

    /// Running scan time of `r`: its position plus the whole refreshes the
    /// clock says have passed since the first reading.
    pub fn unwrap(&self, r: Reading) -> u32 {
        let c = self.cycle();
        let guess = self.first.pos + r.at.wrapping_sub(self.first.at);
        // The refresh whose `r.pos` is nearest the guess.
        let n = (guess + c / 2).saturating_sub(r.pos) / c;
        n * c + r.pos
    }

    /// The clock (µs, wrapping) at running scan time `u`.
    pub fn at(&self, u: u32) -> u32 {
        self.first.at.wrapping_add(u.wrapping_sub(self.first.pos))
    }

    /// Where pair `k`'s slot in refresh `n` starts.
    fn slot(&self, n: u32, k: u32) -> u32 {
        n * self.cycle() + k * self.row_us
    }
}

/// Where a write of pair `k` between running scan times `a` and `b` lands:
/// `Some(n)` if the scan stays at least `margin` from the pair's slot
/// meanwhile and refresh `n` is the first to show the write complete;
/// `None` if the scan is in the pair, or within `margin` of it.
fn place(clock: &Clock, k: u32, a: u32, b: u32, margin: u32) -> Option<u32> {
    let c = clock.cycle();
    // The first slot starting `margin` after the write ends.
    let n = (b + margin).saturating_sub(k * clock.row_us).div_ceil(c);
    // The slot before it ended `margin` before the write began.
    (n == 0 || clock.slot(n - 1, k) + clock.row_us + margin <= a).then_some(n)
}

/// Paces one blit's writes (dirty pairs in ascending order) so that all of
/// them are first shown by the same refresh `T`.
#[derive(Clone, Copy, Debug)]
pub struct Pacer {
    clock: Clock,
    target: u32,
    /// The longest one pair's write may take, µs.
    write_us: u32,
    margin: u32,
}

impl Pacer {
    /// Plan a blit of `pairs` (bit `k` = pair `k`) starting at reading
    /// `now`, each pair's write taking at most `write_us`: the target
    /// refresh, and how long until the blit's last wait ends (when the scan
    /// leaves the last dirty pair's slot before the target; 0 for the
    /// current refresh). `None` with no dirty pair, or when that is over
    /// `budget_us` (the caller writes at once instead).
    ///
    /// The target is the first refresh, from the current one, for which
    /// the paced writes all make their deadlines: the current one if every
    /// dirty pair is far enough ahead of the scan; usually the next (pairs
    /// the scan has passed at once, the others as it passes them); the one
    /// after when the scan is about to come round to the first pair.
    pub fn plan(
        row_us: u32,
        now: Reading,
        pairs: u32,
        write_us: u32,
        margin: u32,
        budget_us: u32,
    ) -> Option<(Pacer, u32)> {
        Self::plan_room(row_us, now, pairs, write_us, margin, 0, budget_us)
    }

    /// [`plan`](Self::plan), with each pair's write planned to end at least
    /// `room` µs before its deadline. Without it, a pair the plan only just
    /// fits (the first, when the scan is about to come round to it) lands
    /// late if its own write runs over the allowance at all, however short
    /// the allowance leaves the others; with it, that target is passed
    /// over for the next. (A streamed look: one pair's slot.)
    pub fn plan_room(
        row_us: u32,
        now: Reading,
        pairs: u32,
        write_us: u32,
        margin: u32,
        room: u32,
        budget_us: u32,
    ) -> Option<(Pacer, u32)> {
        if pairs & 0xFFFF == 0 {
            return None;
        }
        let clock = Clock::new(row_us, now);
        let u = now.pos;
        // The paced blit for `target`, simulated: when it ends, if every
        // pair makes its slot in `target`.
        let ends = |target: u32| {
            let mut t = u;
            for k in (0..PAIRS as u32).filter(|k| pairs & (1 << k) != 0) {
                if target > 0 {
                    t = t.max(clock.slot(target - 1, k) + row_us + margin);
                }
                t += write_us;
                if t + margin + room > clock.slot(target, k) {
                    return None;
                }
            }
            Some(())
        };
        let target = (0..3).find(|&t| ends(t).is_some())?;
        // The waits end when the scan leaves the last pair's slot.
        let last = 31 - (pairs & 0xFFFF).leading_zeros();
        let took = match target {
            0 => 0,
            t => (clock.slot(t - 1, last) + row_us + margin).saturating_sub(u),
        };
        (took <= budget_us).then_some((
            Pacer {
                clock,
                target,
                write_us,
                margin,
            },
            took,
        ))
    }

    /// Before writing pair `k`, with the scan at `now`: how long to wait
    /// (µs; 0: write now). Never asks to wait past the pair's deadline: a
    /// pair that can no longer make it is written at once (and the blit
    /// will have a seam, which [`Judge`] counts).
    pub fn wait(&self, k: usize, now: Reading) -> u32 {
        let u = self.clock.unwrap(now);
        if self.target == 0 {
            return 0;
        }
        let k = k as u32;
        let free_at = self.clock.slot(self.target - 1, k) + self.clock.row_us + self.margin;
        free_at.saturating_sub(u)
    }

    /// The refresh this blit is for, counted from the one it started in.
    pub fn target(&self) -> u32 {
        self.target
    }

    /// The clock (µs, wrapping) when the refresh this blit is for starts.
    pub fn shown_at(&self) -> u32 {
        self.clock.at(self.clock.slot(self.target, 0))
    }

    /// The same blit's next refresh: for the bottom half of a frame whose
    /// top half this pacer placed (the panel lights rows `r` and `r + 16`
    /// together, so a frame shown whole changes the time each row is lit
    /// by a jump of most of a refresh at row 16; the bottom a refresh
    /// later makes it rise smoothly down all 32 rows).
    pub fn next(&self) -> Pacer {
        Pacer {
            target: self.target + 1,
            ..*self
        }
    }

    /// The clock (µs, wrapping) when pair `k` may be written: the scan
    /// leaving its slot in the refresh before the target.
    pub fn free_at(&self, k: usize) -> u32 {
        let u = match self.target {
            0 => self.clock.first.pos,
            t => self.clock.slot(t - 1, k as u32) + self.clock.row_us + self.margin,
        };
        self.clock.at(u)
    }

    pub fn clock(&self) -> Clock {
        self.clock
    }

    /// The clock (µs, wrapping) by which pair `k`'s write must have ended
    /// to be shown by the target refresh: the scan reaching its slot in
    /// it, less the margin. A write ending later lands a refresh late.
    pub fn due_at(&self, k: usize) -> u32 {
        self.clock.at(self.clock.slot(self.target, k as u32).saturating_sub(self.margin))
    }

    /// The longest one pair's write may take.
    pub fn write_us(&self) -> u32 {
        self.write_us
    }
}

/// Racing the beam (console-lessons §2.6): a Formula's frame drawn in the
/// panel's pair order, each pair written as soon as it is drawn, so that
/// every pair lands after the scan has left its slot in refresh `T - 1`
/// and before its slot in `T` — no wait for a clear start, no second pass,
/// no tear.
///
/// Pair `k`'s window is `[(T - 1) C + (k + 1) R, T C + k R)`: one refresh
/// less a pair long, sliding a pair (`R`) down per pair. A render whose
/// pair `k` is ready `d_k` µs after its start `s` writes it in its window
/// when `s + d_k` is in it, less a write `w`: with `g_k = d_k - k R`, how
/// far the pair lags a line drawn at the scan's pace ([`Lags`]), every
/// pair fits when `s` is in `[T C - e, T C - max g - w]`, `e = min g + 15 R`
/// (the general window). Rows drawn at least as fast as the scan (`d_k`
/// from `F` to `E`, `E - F <= 15 R`) give `[T C - E, T C - F - w]`: the
/// start just before `T`. Slower rows give `[T C - F - 15 R, T C - (E - 15
/// R) - w]`: the start right behind the scan, caught only at the last
/// pair, the whole frame still in refresh `T` — up to `E - F` of about `2
/// C - 2 R - w`, less what an uneven pace takes (`Racer::fits`).
/// [`Beam::plan`] aims three quarters of the window, at most
/// [`BEAM_LATE_ROOM_US`], inside its late edge. The player's next frame is timed to come back there
/// ([`beam_delay_us`]), so in steady play a frame neither waits nor is
/// late; a pair that would still come early waits for its window
/// ([`Beam::wait`]), and one past it is written anyway and counted
/// ([`Beam::late`]: it shows a refresh late, a seam for one refresh).
#[derive(Clone, Copy, Debug)]
pub struct Beam {
    clock: Clock,
    target: u32,
    margin: u32,
}

/// How far (µs) a raced frame's start is aimed from the late edge of its
/// window: more than a wake is ever late (~0.2 ms mean, ~1 ms worst on the
/// spare with the `esp_timer` wake).
pub const BEAM_LATE_ROOM_US: u32 = 1_500;

/// The start window's late side: three quarters of it, at most
/// [`BEAM_LATE_ROOM_US`] (the early side is waited out, which costs a
/// frame nothing but CPU it has to spare). A half each, beam-c's
/// Starfield (rows ~2 ms: a window ~1.7 ms wide, a draw stage before it
/// that varies) was late 0.17-0.26 % of frames on a test board; simulated
/// (`late_side_takes_three_quarters`), 3/4 takes its late starts from
/// 0.3 % to under 0.06 %. (`LATE_SHARE`: the tests' knob, eighths.)
fn late_share(room: i64) -> i64 {
    #[cfg(test)]
    {
        let k = tests::LATE_SHARE.with(|c| c.get());
        if k > 0 {
            return (room * k / 8).min(i64::from(BEAM_LATE_ROOM_US));
        }
    }
    (room * 3 / 4).min(i64::from(BEAM_LATE_ROOM_US))
}

/// What [`Beam::plan`] decided for a frame.
#[derive(Clone, Copy, Debug)]
pub struct BeamPlan {
    pub beam: Beam,
    /// How far (µs) the start was after (+) or before (−) the middle of
    /// its window: what the next frame's delay corrects.
    pub err: i32,
    /// Wait this long (µs) before drawing: the start was so early that
    /// pairs would come before their windows open (or, `retarget`, so late
    /// that the frame goes to the next refresh).
    pub wait_us: u32,
    /// How far (µs) the start was past its window's late edge (0: inside
    /// it): its first pairs would be written after the scan came back.
    pub late_by: u32,
    /// The frame was moved to the next refresh for that (only when the
    /// caller has the time: a frame of two refreshes or more).
    pub retarget: bool,
}

/// How a raced frame's pairs lag the scan's pace (µs): pair `k` ready `d_k`
/// after the frame's start lags `g_k = d_k - k R`; `hi` the most and `lo`
/// the least over its pairs. The start window is `[T C - (lo + 15 R),
/// T C - hi - w]` ([`Beam`]), so the frame can be raced (without its
/// pairs waiting on one another) while `hi - lo <= 15 R - w`.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Lags {
    pub lo: i32,
    pub hi: i32,
}

impl Lags {
    /// Pairs at an even pace, the first ready `first_us` after the start and
    /// the last `last_us` after (no sooner than the first).
    pub fn even(row_us: u32, first_us: u32, last_us: u32) -> Lags {
        let f = first_us.min(i32::MAX as u32) as i32;
        let e = last_us.max(first_us).min(i32::MAX as u32) as i32;
        let g15 = e.saturating_sub((15 * row_us).min(i32::MAX as u32) as i32);
        Lags { lo: f.min(g15), hi: f.max(g15) }
    }

    /// The pairs lag more as the frame goes on (its last pair more than
    /// its first): rows slower than the scan.
    pub fn slow(row_us: u32, first_us: u32, last_us: u32) -> bool {
        last_us.saturating_sub(first_us) > 15 * row_us
    }

    /// The window's leads on `T`'s start (µs): the early edge (`lo + 15
    /// R`, the pair that lags least just after the scan leaves it; never
    /// under `hi`) and the late edge less the write (`hi`).
    fn leads(&self, row_us: u32) -> (i64, i64) {
        let hi = i64::from(self.hi);
        ((i64::from(self.lo) + 15 * i64::from(row_us)).max(hi), hi)
    }

    /// The start window's width after a write of `w` (µs; negative: no
    /// start fits every pair without some waiting on others).
    pub fn room(&self, row_us: u32, w: u32) -> i64 {
        let (e, hi) = self.leads(row_us);
        e - hi - i64::from(w)
    }
}

impl Beam {
    /// Plan a frame whose drawing starts at reading `now`, its first pair
    /// expected drawn `first_us` later and its last `last_us` later (the
    /// writes between included) at an even pace ([`Lags::even`]), each
    /// write at most `write_us`, keeping `margin` from every slot.
    ///
    /// `spare_refresh`: the frame has a refresh to spare (it is held for two
    /// or more): a start past the late edge moves to the next refresh and
    /// waits for it, rather than writing its first pairs late.
    #[inline]
    pub fn plan(
        row_us: u32,
        now: Reading,
        first_us: u32,
        last_us: u32,
        write_us: u32,
        margin: u32,
        spare_refresh: bool,
    ) -> BeamPlan {
        Self::plan_lags(row_us, now, Lags::even(row_us, first_us, last_us), write_us, margin, spare_refresh)
    }

    /// [`Beam::plan`] for pairs that lag the scan's pace by `lags` (the
    /// general window: [`Beam`]). For rows at least as fast as the scan
    /// the same window as before fast refresh (`[T C - E, T C - F - w]`).
    #[inline]
    pub fn plan_lags(
        row_us: u32,
        now: Reading,
        lags: Lags,
        write_us: u32,
        margin: u32,
        spare_refresh: bool,
    ) -> BeamPlan {
        let clock = Clock::new(row_us, now);
        let c = clock.cycle() as i64;
        let u = i64::from(now.pos);
        let (e, hi) = lags.leads(row_us);
        let w = i64::from(write_us) + 2 * i64::from(margin);
        // The window for the start, as leads on T's start: from `e` (the
        // pair that lags least just after the scan leaves it) to `hi + w`
        // (the pair that lags most written just before the scan comes
        // back to it). Aimed `late_share` of it from its late edge: a
        // start comes late more than early, and an early one only waits.
        let late_lead = hi + w;
        let room = (e - late_lead).max(0);
        let late_room = late_share(room);
        let lead = late_lead + late_room;
        let mut target = ((u + lead + c / 2) / c).max(1);
        let err = u + lead - target * c;
        let late_by = (err - late_room).max(0) as u32;
        // Early past its window: wait for it. Late past it with a refresh
        // to spare: the next refresh, waited for to the aim.
        let retarget = late_by > 0 && spare_refresh;
        let wait_us = if retarget {
            target += 1;
            (c - err).max(0) as u32
        } else {
            (-err - (room - late_room)).max(0) as u32
        };
        BeamPlan {
            beam: Beam {
                clock,
                target: target as u32,
                margin,
            },
            err: err as i32,
            wait_us,
            late_by,
            retarget,
        }
    }

    /// Before writing pair `k`, with the scan at `now`: how long to wait
    /// for its window (µs; 0: write now).
    pub fn wait(&self, k: usize, now: Reading) -> u32 {
        let free_at = self.clock.slot(self.target - 1, k as u32) + self.clock.row_us + self.margin;
        free_at.saturating_sub(self.clock.unwrap(now))
    }

    /// Pair `k`'s write ended at `after` past its window: refresh `T`
    /// showed the old pair (a seam for that refresh).
    pub fn late(&self, k: usize, after: Reading) -> bool {
        self.clock.unwrap(after) + self.margin > self.clock.slot(self.target, k as u32)
    }

    pub fn clock(&self) -> Clock {
        self.clock
    }

    /// The refresh the frame is first shown by, counted on the clock.
    pub fn target(&self) -> u32 {
        self.target
    }

    /// The clock (µs, wrapping) when the refresh the frame is first shown
    /// by starts.
    pub fn shown_at(&self) -> u32 {
        self.clock.at(self.clock.slot(self.target, 0))
    }

    /// The same frame's next refresh: its bottom half's windows when the
    /// halves go up a refresh apart ([`Split`]).
    pub fn next(&self) -> Beam {
        Beam {
            target: self.target + 1,
            ..*self
        }
    }

    /// The bottom rows of the pairs in `mask` (bit `k` = pair `k`), still
    /// to go up for the refresh after this frame's ([`Split::Second`]),
    /// with the scan at `now`: the next burst — how long to wait (µs) and
    /// which pairs then, the lowest pending one and those after it that
    /// the scan will have left by the time it may wake (each write at most
    /// `write_us`, `slack_us` kept for a late wake) without the first
    /// missing its window. A burst a pair at the least (written at once,
    /// past its window, when the scan is already past it: counted late by
    /// [`Beam::late`] on [`Beam::next`]). `(0, 0)`: nothing left.
    pub fn burst(&self, mask: u16, write_us: u32, slack_us: u32, now: Reading) -> (u32, u16) {
        if mask == 0 {
            return (0, 0);
        }
        let next = self.next();
        let r = self.clock.row_us;
        // When the scan has left pair `k`'s slot in this frame's refresh,
        // and when it comes back to it in the next.
        let free = |k: u32| self.clock.slot(self.target, k) + r + self.margin;
        let due = |k: u32| next.clock.slot(next.target, k).saturating_sub(self.margin);
        let p0 = mask.trailing_zeros();
        let mut group = 1u16 << p0;
        let mut last = p0;
        let mut n = 1;
        for k in p0 + 1..PAIRS as u32 {
            if mask & (1 << k) == 0 {
                continue;
            }
            if free(k) + (n + 1) * write_us + slack_us > due(p0) {
                break;
            }
            n += 1;
            group |= 1 << k;
            last = k;
        }
        (free(last).saturating_sub(self.clock.unwrap(now)), group)
    }
}

/// How a raced Formula frame's bottom half (rows 16-31) goes up with
/// `panel_split` on: a refresh after its top half, as a GIF's split blit
/// does ([`Pacer::next`]), so that the lighting time rises evenly down
/// all 32 rows (the panel lights rows `r` and `r + 16` together: a frame
/// shown whole is lit almost a refresh later at row 15 than at row 16,
/// and an edge moving across the panel steps at the half line).
///
/// Each pair's top row is told as soon as it is drawn, its bottom row
/// still the frame before's (`psi::BEAM_TOP`); the pair is written then,
/// in its window for this frame's refresh `T`: the new top row and the
/// frame before's bottom row, if that one still waits ([`Bottoms`]). The
/// new bottom row then waits:
/// - [`Split::Carry`], a frame every refresh: for the next frame's top
///   tell of the pair, in its window for `T + 1` (no second pass, no wait,
///   no copy: the canvas still holds it until then).
/// - [`Split::Second`], a frame held two refreshes or more: for a second
///   pass after the frame, in two bursts or so ([`Beam::burst`]) while the
///   scan runs through `T`.
/// - [`Split::Heavy`]: held two or more, but the second pass would leave
///   the next frame too little time: whole, as with the split off.
///
/// Whatever is left waiting when the raced frames stop (a GIF, a
/// transition, a look, a pause) is given back to the next blit's map
/// ([`Bottoms::give_all`]): what waits is always what the panel lacks of
/// the canvas.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Split {
    /// `panel_split` off (or no scan): pairs whole.
    Off,
    Carry,
    Second,
    Heavy,
}

/// What the second pass needs of a frame held `frames` refreshes beyond
/// its own rows and the loop's work before them: the bursts end up to
/// ~1.5 ms (a late wake) and ~1.5 ms of writes after the scan leaves the
/// last pair in `T`, and the next frame starts its rows that long, plus
/// its own work before them, before `T + frames`.
pub const SECOND_ROOM_US: u32 = 3_500;

/// Kept in a burst for a wake late by up to this (µs): a 1 ms tick's sleep
/// and the scheduler.
pub const BURST_SLACK_US: u32 = 1_500;

/// Whether a frame held `frames` refreshes of `cycle_us`, its last pair
/// drawn `last_us` after its rows start and the loop's work before its
/// rows `pre_us`, leaves room for the second pass before the next frame
/// ([`Split::Second`]). Never for rows longer than a refresh: the pass
/// could not meet `T + 1`. Never at a fast refresh ([`Pacing::fast`]: one
/// too short for the pass's own room, a late wake and the lightest rows):
/// there frames held two refreshes or more go whole ([`Split::Heavy`]);
/// [`Split::Carry`] (every refresh) and the GIF split stay.
pub fn second_room(frames: u32, last_us: u32, pre_us: u32, cycle_us: u32) -> bool {
    frames >= 2
        && last_us <= cycle_us
        && (frames - 1) * cycle_us >= last_us + pre_us + SECOND_ROOM_US
        && !Pacing::new(cycle_us / PAIRS as u32).fast()
}

/// The split for a raced frame held `frames` refreshes of `cycle_us`
/// ([`Split`]); `second`: the second pass has room (steadily: the
/// firmware's hysteresis over [`second_room`]).
pub fn race_split(on: bool, frames: u32, second: bool, cycle_us: u32) -> Split {
    match frames {
        _ if !on || cycle_us == 0 => Split::Off,
        0 | 1 => Split::Carry,
        _ if second => Split::Second,
        _ => Split::Heavy,
    }
}

/// The bottom rows' marks still to go up ([`Split`]): for pair `k`, the
/// pixels of row `k + 16` the panel lacks of the canvas. 256 B.
#[derive(Clone, Debug)]
pub struct Bottoms {
    rows: [crate::canvas::RowBits; PAIRS],
    mask: u16,
}

impl Default for Bottoms {
    fn default() -> Self {
        Self::new()
    }
}

impl Bottoms {
    pub const fn new() -> Self {
        Bottoms {
            rows: [[0; crate::canvas::WIDTH / 64]; PAIRS],
            mask: 0,
        }
    }

    /// The pairs whose bottom row waits (bit `k` = pair `k`).
    pub fn mask(&self) -> u16 {
        self.mask
    }

    pub fn is_empty(&self) -> bool {
        self.mask == 0
    }

    /// Pair `k`'s bottom row marked in `dirty` waits: kept here (with what
    /// already waited) and taken off `dirty`.
    #[inline(always)]
    pub fn keep(&mut self, k: usize, dirty: &mut crate::canvas::DirtyMap) {
        let y = k + PAIRS;
        if dirty.row_mask() & (1 << y) == 0 {
            return;
        }
        let bits = dirty.row_bits(y);
        for (w, b) in self.rows[k].iter_mut().zip(bits) {
            *w |= b;
        }
        self.mask |= 1 << k;
        dirty.clear_row(y);
    }

    /// Pair `k`'s waiting bottom row back into `dirty` (to be written now).
    #[inline(always)]
    pub fn give(&mut self, k: usize, dirty: &mut crate::canvas::DirtyMap) {
        if self.mask & (1 << k) != 0 {
            dirty.or_row(k + PAIRS, &self.rows[k]);
            self.rows[k] = [0; crate::canvas::WIDTH / 64];
            self.mask &= !(1 << k);
        }
    }

    /// Everything waiting back into `dirty`: the raced frames stopped.
    pub fn give_all(&mut self, dirty: &mut crate::canvas::DirtyMap) {
        for k in 0..PAIRS {
            self.give(k, dirty);
        }
    }
}

/// A raced frame's halves ([`Split`]), told the frame's rows as the player
/// draws them; the firmware's `beam` hooks do the writes and waits.
#[derive(Clone, Debug)]
pub struct SplitRace {
    pub bottoms: Bottoms,
    mode: Split,
    /// The pairs whose top row this frame told.
    tops: u16,
}

impl Default for SplitRace {
    fn default() -> Self {
        Self::new()
    }
}

impl SplitRace {
    pub const fn new() -> Self {
        SplitRace {
            bottoms: Bottoms::new(),
            mode: Split::Off,
            tops: 0,
        }
    }

    /// A raced frame starts, split `mode`.
    pub fn begin(&mut self, mode: Split) {
        self.mode = mode;
        self.tops = 0;
    }

    #[inline(always)]
    pub fn mode(&self) -> Split {
        self.mode
    }

    #[inline(always)]
    fn splits(&self) -> bool {
        matches!(self.mode, Split::Carry | Split::Second)
    }

    /// Pair `k`'s top row is drawn (its bottom row the frame before's),
    /// marked in `dirty`: true to write the pair now (in this frame's
    /// window), the top row and the frame before's bottom row if it still
    /// waits (given back to `dirty`). False when not splitting (the pair
    /// goes up whole when told).
    #[inline(always)]
    pub fn top(&mut self, k: usize, dirty: &mut crate::canvas::DirtyMap) -> bool {
        if !self.splits() || k >= PAIRS {
            return false;
        }
        self.tops |= 1 << k;
        self.bottoms.give(k, dirty);
        true
    }

    /// Pair `k` is drawn, what changed marked in `dirty`: true to write
    /// the pair now, whole (not splitting, or its top row was not told:
    /// what still waited of its bottom row with it); false when its
    /// bottom row waits ([`Bottoms::keep`]).
    #[inline(always)]
    pub fn pair(&mut self, k: usize, dirty: &mut crate::canvas::DirtyMap) -> bool {
        if k >= PAIRS {
            return false;
        }
        if self.splits() && self.tops & (1 << k) != 0 {
            self.bottoms.keep(k, dirty);
            return false;
        }
        self.bottoms.give(k, dirty);
        true
    }

    /// The frame is drawn: whether its bottom rows go up in a second pass
    /// ([`Split::Second`], [`Beam::burst`]).
    pub fn second_pass(&self) -> bool {
        self.mode == Split::Second && !self.bottoms.is_empty()
    }

    /// The pairs this frame split (its top row told).
    pub fn split_pairs(&self) -> u16 {
        self.tops
    }
}

/// The delay (µs) to the next raced frame: `frames` refreshes of
/// `cycle_us`, less half the start's error ([`BeamPlan::err`]: a late
/// start brings the next one forward, an early one puts it back), so the
/// frames lock onto the scan whatever the clocks' drift and the wake's
/// lateness. The error counted is at most half a refresh either way.
///
/// A frame moved to the next refresh ([`BeamPlan::retarget`]) at a fast
/// refresh comes as [`moved_err`]: it waited for its aim in the refresh
/// after the one it was planned for, so the next frame comes `frames`
/// refreshes after that, in full (a refresh less its error later than
/// otherwise), not half an error sooner.
pub fn beam_delay_us(frames: u32, cycle_us: u32, err: i32) -> u32 {
    let c = cycle_us as i32;
    if (-3 * c..=-5 * c / 2).contains(&err) {
        let late = err + 3 * c;
        return (frames.max(1) * cycle_us).saturating_add_signed(c - late);
    }
    let half = c / 2;
    let fix = err.clamp(-half, half) / 2;
    (frames.max(1) * cycle_us).saturating_add_signed(-fix)
}

/// A moved frame's error for [`beam_delay_us`] (its error, late, against
/// the refresh it was planned for, `0..=C/2`, less three refreshes: a
/// planned frame's error is never more than a refresh early).
pub fn moved_err(err: i32, cycle_us: u32) -> i32 {
    err - 3 * cycle_us as i32
}

/// The frames a raced Formula's frame grid holds each picture for: the
/// most refreshes (1, 2, 4 …) of `cycle_us` that still fit the frame time
/// it asked for (`grid_us`; its `fps`): 100 fps → every refresh (125 Hz on
/// a test panel), 50 → every 2nd (62.6 Hz), 25 → every 4th (31.3 Hz).
pub fn beam_frames(grid_us: u32, cycle_us: u32) -> u32 {
    let mut n = 1;
    while cycle_us > 0 && 2 * n * cycle_us <= grid_us && n < 64 {
        n *= 2;
    }
    n
}

/// The frame time `smooth` (and `fps 100`, its old spelling) asks, µs:
/// every refresh, at any refresh.
pub const SMOOTH_GRID_US: u32 = 10_000;

/// The most refreshes a raced picture is held for.
pub const MAX_HOLD: u32 = 64;

/// The holds a raced Formula's frames may take on a refresh of `cycle_us`
/// for the frame time it asked (`grid_us`): from `unit` (its rate) to
/// `max` (the governor's slowest), and whether any whole number between
/// is one (`fine`) or only `unit` times 1, 2, 4, 8 (as before fast refresh).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Holds {
    pub unit: u32,
    pub max: u32,
    pub cycle: u32,
    pub fine: bool,
}

/// [`Holds`] for a frame time asked of `grid_us` on a refresh of
/// `cycle_us`.
///
/// At a refresh that is not fast ([`Pacing::fast`]: the default 125 Hz,
/// 137 Hz and the slow ones) exactly as before: [`beam_frames`] times 1,
/// 2, 4 or 8. At a fast refresh what a Formula asks keeps the frame rate
/// it has at the default timing:
/// - `smooth` means every refresh: 250 frames a second at 250 Hz for a
///   light one. `fps 100` compiles to the same program (the language
///   defines it as the old spelling of `smooth`, "every refresh of the
///   panel": the same 10 ms frame time in the compiled file, nothing tells
///   them apart), so it is every refresh too: [`SMOOTH_GRID_US`];
/// - any other rate asked keeps the frame rate it has at the default
///   timing, never more: the fewest refreshes lasting at least its 125 Hz
///   frame time (one default refresh for a path's fps 63-99, every 2nd for
///   the default 50 fps, every 4th for `fps 25`) less a quarter refresh.
///   A path's fps 70 every 2nd refresh at 250 Hz (125.5, as at 125 Hz),
///   the default 50 fps every 4th (62.7), `fps 25` every 8th; at 212 Hz
///   every 2nd and 4th, at 425 Hz every 4th and 7th;
/// - any whole number of refreshes up to the default timing's slowest
///   frame time (8 of its holds), at most [`MAX_HOLD`].
pub fn beam_holds(grid_us: u32, cycle_us: u32) -> Holds {
    let p = Pacing::new(cycle_us / PAIRS as u32);
    if !p.fast() {
        let unit = beam_frames(grid_us, cycle_us);
        return Holds { unit, max: unit << 3, cycle: cycle_us, fine: false };
    }
    let n = beam_frames(grid_us, DEFAULT_CYCLE_US);
    let unit = if grid_us <= SMOOTH_GRID_US {
        1
    } else {
        (n * DEFAULT_CYCLE_US - cycle_us / 4).div_ceil(cycle_us).clamp(1, MAX_HOLD)
    };
    let max = ((n << 3) * DEFAULT_CYCLE_US + cycle_us / 2) / cycle_us;
    Holds { unit, max: max.clamp(unit, MAX_HOLD), cycle: cycle_us, fine: true }
}

/// The time a paced blit may take for its waits (`fit_us`: what the
/// frame's budget leaves): for a Formula's frame the racer sent to the blit
/// (`formula_whole`), never less than two refreshes and a µs (rows of
/// `row_us`), so it is never written unpaced for want of time: waiting for
/// the scan makes it late (a lower frame rate), never a seam.
pub fn blit_fit_us(fit_us: u32, formula_whole: bool, row_us: u32) -> u32 {
    if formula_whole {
        fit_us.max(2 * row_us * PAIRS as u32 + 1)
    } else {
        fit_us
    }
}

/// The time a streamed look's paced frame may take for its waits: what
/// `budget` leaves after `spent_us` (the frame so far and its last pair's
/// write), or for a Formula's frame held for it ([`Budget::held`]) at
/// least two refreshes and a µs, as [`blit_fit_us`] gives a blitted one.
pub fn stream_fit_us(budget: Budget, spent_us: u32, row_us: u32) -> u32 {
    blit_fit_us(budget.fit_us().saturating_sub(spent_us), budget.held, row_us)
}

/// The fewest refreshes of `cycle_us` a Formula's frame of `avg_us` (drawn
/// whole, its writes counted) needs when it is blitted paced instead of
/// raced: its time, a wait of up to a refresh for the scan to pass its
/// pairs, and the loop's work around it ([`BEAM_SLACK_US`]) and after the
/// blit ([`POST_US`]).
pub fn blit_hold(avg_us: u32, cycle_us: u32) -> u32 {
    (avg_us + cycle_us + BEAM_SLACK_US + POST_US).div_ceil(cycle_us.max(1))
}

/// What a raced frame held for `frame_us` (render and writes, µs) may take
/// on a refresh of `cycle_us`: a refresh less [`BEAM_SLACK_US`] when every
/// refresh is a frame; held longer, half the frame but at least
/// [`RACED_FLOOR_US`] (today's every-refresh budget at 125 Hz), and never
/// more than the frame less the slack: `min(F - slack, max(6.5 ms, F / 2))`.
/// At a refresh of 6.5 ms or more (the default, 137 Hz, the slow ones)
/// that is exactly the old rule (the refresh less 1.5 ms, else half the
/// frame); at 250 Hz a frame held two refreshes may take 6.5 ms of 8, as a
/// frame every refresh may at 125 Hz.
pub fn raced_budget_us(frame_us: u32, cycle_us: u32) -> u32 {
    if frame_us <= cycle_us {
        cycle_us.saturating_sub(BEAM_SLACK_US)
    } else {
        frame_us.saturating_sub(BEAM_SLACK_US).min(RACED_FLOOR_US.max(frame_us / 2))
    }
}

/// A blit checked afterwards: the scan read before and after each pair's
/// write.
#[derive(Clone, Copy, Debug)]
pub struct Judge {
    clock: Option<Clock>,
    row_us: u32,
    refresh: Option<u32>,
    /// Two pairs were first shown complete in different refreshes (or one
    /// was written under the scan): a seam.
    pub straddled: bool,
    /// A pair was written while the scan was inside it (its bit planes
    /// mixed for one refresh).
    pub in_pair: bool,
}

impl Judge {
    pub fn new(row_us: u32) -> Self {
        Judge {
            clock: None,
            row_us,
            refresh: None,
            straddled: false,
            in_pair: false,
        }
    }

    /// A judge counting refreshes on `clock` (a pacer's), so two passes of
    /// one frame can be compared.
    pub fn with_clock(clock: Clock) -> Self {
        Judge {
            clock: Some(clock),
            row_us: clock.row_us,
            refresh: None,
            straddled: false,
            in_pair: false,
        }
    }

    /// The refresh that first showed every pair judged, counted on the
    /// clock (`None`: nothing judged yet).
    pub fn refresh(&self) -> Option<u32> {
        self.refresh
    }

    /// Pair `pair` was written between readings `before` and `after`.
    #[inline(never)]
    pub fn pair(&mut self, pair: usize, before: Reading, after: Reading) {
        let clock = *self.clock.get_or_insert(Clock::new(self.row_us, before));
        let (a, b) = (
            clock.unwrap(before),
            clock.unwrap(after).max(clock.unwrap(before)),
        );
        match place(&clock, pair as u32, a, b, 0) {
            Some(n) if self.refresh.is_none_or(|r| r == n) => self.refresh = Some(n),
            Some(_) => self.straddled = true,
            None => {
                self.in_pair = true;
                self.straddled = true;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A Formula's frame sent to the blit has two refreshes and a µs for
    /// its paced waits at least; a GIF's frame what its budget leaves.
    #[test]
    fn a_formula_blit_never_runs_out_of_time_for_its_waits() {
        assert_eq!(blit_fit_us(0, true, 249), 2 * 249 * 16 + 1);
        assert_eq!(blit_fit_us(20_000, true, 249), 20_000, "more left: kept");
        assert_eq!(blit_fit_us(0, false, 249), 0, "a GIF's frame: as before");
        assert_eq!(blit_fit_us(3_000, false, 499), 3_000);
    }

    const ROW: u32 = 500;
    const CYCLE: u32 = ROW * PAIRS as u32;

    /// A simulated scan from position `p0` at clock 0, and a blit driven
    /// by a pacer: each pair written in `cost` µs, waits honoured exactly.
    /// Returns whether the judge saw a seam, and the blit's duration.
    fn simulate(p0: u32, pairs: u32, cost: u32, write_us: u32, budget: u32) -> Option<(bool, u32)> {
        let read = |t: u32| Reading {
            pos: (p0 + t) % CYCLE,
            at: t,
        };
        let (pacer, _) = Pacer::plan(ROW, read(0), pairs, write_us, 30, budget)?;
        let mut judge = Judge::new(ROW);
        let mut t = 0;
        for k in (0..PAIRS).filter(|k| pairs & (1 << k) != 0) {
            t += pacer.wait(k, read(t));
            let before = read(t);
            t += cost;
            judge.pair(k, before, read(t));
        }
        Some((judge.straddled, t))
    }

    /// A raced frame loop, simulated: a scan of `ROW` µs pairs from phase
    /// `p0`; each frame starts at its due time plus a wake 0-`jitter` µs
    /// late, plans, waits if told, draws its pairs at `render` µs each
    /// (`frame_us` before the first: the frame and draw stages; each pair's
    /// time varied ±`spread`), waits per pair as the beam says, and is
    /// timed by [`beam_delay_us`]. Returns (frames with a late pair, frames
    /// that waited, the frames' mean period).
    fn race(
        p0: u32,
        render: u32,
        frame_us: u32,
        spread: u32,
        jitter: u32,
        frames: u32,
    ) -> (u32, u32, f64) {
        let read = |t: u64| Reading {
            pos: ((u64::from(p0) + t) % u64::from(CYCLE)) as u32,
            at: t as u32,
        };
        let mut rng = 12345u64;
        let mut rnd = |n: u32| {
            rng ^= rng << 13;
            rng ^= rng >> 7;
            rng ^= rng << 17;
            if n == 0 {
                0
            } else {
                (rng % u64::from(n)) as u32
            }
        };
        let est = frame_us + 16 * (render + 74);
        let first_us = frame_us + render;
        let (mut due, mut late, mut waited, mut end) = (0u64, 0, 0, 0u64);
        let first = due;
        for f in 0..frames {
            let mut t = (due + u64::from(rnd(jitter))).max(end);
            let plan = Beam::plan(ROW, read(t), first_us, est, 80, 30, false);
            if plan.wait_us > 0 {
                waited += u32::from(f > 4);
                t += u64::from(plan.wait_us);
            }
            t += u64::from(frame_us);
            let mut frame_late = false;
            for k in 0..PAIRS {
                t += u64::from(render.saturating_sub(spread) + rnd(2 * spread + 1));
                let w = plan.beam.wait(k, read(t));
                if w > 0 && f > 4 {
                    // (A pair early in steady play: counted as waiting.)
                    waited += 1;
                }
                t += u64::from(w);
                t += 74;
                frame_late |= plan.beam.late(k, read(t));
            }
            late += u32::from(frame_late && f > 4);
            end = t;
            due += u64::from(beam_delay_us(1, CYCLE, plan.err));
        }
        (late, waited, (due - first) as f64 / f64::from(frames))
    }

    /// The race as beam-c plans it: the start after the frame and draw
    /// stages (`draw` µs, ±`draw_jitter`), a wake 0-`jitter` µs late and,
    /// one frame in `spike_every`, `spike` µs more before the tick (a
    /// heartbeat, a slow open). (frames with a late pair, waits).
    fn race2(p0: u32, draw: u32, draw_jitter: u32, per: u32, jitter: u32, spike_every: u32, spike: u32) -> (u32, u32) {
        let read = |t: u64| Reading {
            pos: ((u64::from(p0) + t) % u64::from(CYCLE)) as u32,
            at: t as u32,
        };
        let mut rng = 987_654_321u64;
        let mut rnd = |n: u32| {
            rng ^= rng << 13;
            rng ^= rng >> 7;
            rng ^= rng << 17;
            if n == 0 { 0 } else { (rng % u64::from(n)) as u32 }
        };
        let (first_us, last_us) = (per + 74, 16 * (per + 74));
        let (mut due, mut late, mut waited, mut end) = (0u64, 0, 0, 0u64);
        for f in 0..4_000u32 {
            let mut t = (due + u64::from(rnd(jitter))).max(end);
            if spike_every > 0 && rnd(spike_every) == 0 {
                t += u64::from(spike);
            }
            t += u64::from(draw.saturating_sub(draw_jitter) + rnd(2 * draw_jitter + 1));
            let plan = Beam::plan(ROW, read(t), first_us, last_us, 80, 30, false);
            if plan.wait_us > 0 {
                waited += u32::from(f > 20);
                t += u64::from(plan.wait_us);
            }
            let mut frame_late = false;
            for k in 0..PAIRS {
                t += u64::from(per);
                t += u64::from(plan.beam.wait(k, read(t)));
                t += 74;
                frame_late |= plan.beam.late(k, read(t));
            }
            late += u32::from(frame_late && f > 20);
            end = t;
            due += u64::from(beam_delay_us(1, CYCLE, plan.err));
        }
        (late, waited)
    }

    thread_local! {
        pub(super) static LATE_SHARE: std::cell::Cell<i64> = const { std::cell::Cell::new(0) };
    }

    /// Starfield-like (beam-c on a test board): a 1.5 ms draw stage ±0.6 ms,
    /// `Beam::plan` as it was before fast refresh (1.1.0-beta.5), frozen:
    /// the start window `[T C - E, T C - F - w]` whatever the rows' pace.
    fn plan_before_fast_refresh(row_us: u32, now: Reading, first_us: u32, last_us: u32, write_us: u32, margin: u32, spare: bool) -> (u32, i32, u32, u32, bool) {
        let c = i64::from(row_us * PAIRS as u32);
        let u = i64::from(now.pos);
        let e = i64::from(last_us.max(first_us));
        let w = i64::from(write_us) + 2 * i64::from(margin);
        let late_lead = i64::from(first_us) + w;
        let room = (e - late_lead).max(0);
        let late_room = late_share(room);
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

    /// At the default timing every plan for rows at least as fast as the
    /// scan (`E - F <= 15 R`: every frame held one refresh, ~6.5 ms at
    /// most, and every held one up to 7.5 ms of rows) is exactly what it
    /// was: target, error, wait, lateness and retarget, from every scan
    /// position, for every first and last pair's time and write allowance.
    /// (Only frames whose rows are slower than the scan plan differently:
    /// they used to start just before `T` and be overtaken by the scan.)
    #[test]
    fn plans_at_the_default_timing_are_todays_for_rows_as_fast_as_the_scan() {
        let r = DEFAULT_ROW_US;
        let mut n = 0;
        for pos in (0..r * 16).step_by(37) {
            for first in [0, 60, 189, 250, 480, 900, 2_000] {
                for last in (first..first + 15 * r + 1).step_by(211).chain([first + 15 * r]) {
                    for (write, spare) in [(180, false), (180, true), (330, false), (330, true), (80, false)] {
                        let now = Reading { pos, at: 1_000_000 + pos };
                        let p = Beam::plan(r, now, first, last, write, 30, spare);
                        let got = (p.beam.target(), p.err, p.wait_us, p.late_by, p.retarget);
                        assert_eq!(got, plan_before_fast_refresh(r, now, first, last, write, 30, spare), "pos {pos} first {first} last {last} write {write}");
                        n += 1;
                    }
                }
            }
        }
        assert!(n > 100_000, "{n}");
    }

    /// Rows slower than the scan (a frame held two refreshes or more whose
    /// rows take longer than ~15 pairs' slots): the old plan started them
    /// just before `T` and the scan overtook the bottom pairs; the general
    /// window starts them behind the scan, caught only at the last pair.
    /// At 125, 212, 250 and 425 Hz, rows from 15 slots up to the limit
    /// less an eighth of a refresh, from every phase: none late, and the
    /// old plan late for most.
    #[test]
    fn slow_rows_start_behind_the_scan_and_are_never_overtaken() {
        for r in [499u32, 294, 249, 147] {
            let c = r * PAIRS as u32;
            let w = Pacing::new(r).race_write_us(false);
            let limit = 30 * r - w - 60 - c / 8;
            for rows in (15 * r + 50..limit).step_by(97) {
                let first = 300;
                let last = first + rows;
                let (mut late_new, mut late_old) = (0, 0);
                for p0 in (0..c).step_by(53) {
                    let read = |t: u32| Reading { pos: (p0 + t) % c, at: t };
                    let new = Beam::plan(r, read(0), first, last, w, 30, true);
                    let old = plan_before_fast_refresh(r, read(0), first, last, w, 30, true);
                    let old_beam = Beam { clock: Clock::new(r, read(0)), target: old.0, margin: 30 };
                    for (beam, wait, late) in [(new.beam, new.wait_us, &mut late_new), (old_beam, old.2, &mut late_old)] {
                        let mut t = wait;
                        let mut frame_late = false;
                        for k in 0..PAIRS as u32 {
                            t = t.max(wait + first + k * (last - first) / 15);
                            t += beam.wait(k as usize, read(t));
                            t += 74;
                            frame_late |= beam.late(k as usize, read(t));
                        }
                        *late += u32::from(frame_late);
                    }
                }
                assert_eq!(late_new, 0, "{r} us pairs, rows {rows}: late with the general window");
                // (The old aim's late room absorbed the first ~1.5 ms past
                // 15 slots.)
                if rows > 15 * r + BEAM_LATE_ROOM_US + w + 60 {
                    assert!(late_old > 0, "{r} us pairs, rows {rows}: the old plan was never late?");
                }
            }
        }
    }

    /// 16 pairs of 50 µs + their writes, a 2.5 ms spike one frame in 40.
    /// Three quarters of the window on the late side: a fifth of the late
    /// frames half of it had (waits instead, harmless); without the spikes
    /// nothing is late from any phase.
    /// Held for two refreshes, a start past its window's late edge moves to
    /// the next refresh and waits: no pair late. Held for one, it is
    /// written late (counted).
    #[test]
    fn a_late_start_with_a_refresh_to_spare_takes_the_next() {
        let (first, last, per) = (124, 16 * 124, 124);
        // The window's late edge is `first + 140` before a refresh's start:
        // start 100 µs before one.
        let now = Reading { pos: CYCLE - 100, at: 1_000_000 };
        for spare in [false, true] {
            let plan = Beam::plan(ROW, now, first, last, 80, 30, spare);
            assert!(plan.late_by > 0);
            assert_eq!(plan.retarget, spare);
            let mut t = now.at + plan.wait_us;
            let read = |t: u32| Reading { pos: (now.pos + t.wrapping_sub(now.at)) % CYCLE, at: t };
            let mut late = false;
            for k in 0..PAIRS {
                t += per - 74;
                t += plan.beam.wait(k, read(t));
                t += 74;
                late |= plan.beam.late(k, read(t));
            }
            assert_eq!(late, !spare, "spare {spare}");
        }
    }

    #[test]
    fn late_side_takes_three_quarters() {
        let run = |k: i64| {
            LATE_SHARE.with(|c| c.set(k));
            let mut tot = (0, 0);
            for p0 in (0..CYCLE).step_by(997) {
                let a = race2(p0, 1_500, 600, 50, 400, 40, 2_500);
                tot = (tot.0 + a.0, tot.1 + a.1);
                assert_eq!(race2(p0, 1_500, 300, 50, 400, 0, 0).0, 0, "share {k}/8 from phase {p0}");
            }
            LATE_SHARE.with(|c| c.set(0));
            tot
        };
        let (half, three) = (run(4), run(6));
        eprintln!("late frames / waits, 8 phases × 4,000 frames: half {half:?}, three quarters {three:?}");
        assert!(three.0 * 4 < half.0, "half {half:?}, three quarters {three:?}");
        assert!(three.0 < 32_000 / 1_000, "{three:?}: over 0.1 %");
    }

    #[test]
    fn racing_the_beam_locks_on_and_never_tears() {
        // Renders from a cycled plasma's ~0.9 ms to the 6.5 ms budget
        // (the road ~3.6-4.4 ms, Time gate ~2.8-5), from every phase.
        for render_ms in [0.9, 2.0, 3.6, 4.4, 5.0, 6.0] {
            let total = (render_ms * 1000.0) as u32;
            // (The frame and draw stages before the first pair: a sixth or
            // a third of it, the road's.)
            for (frame_us, p0) in [6, 3]
                .into_iter()
                .flat_map(|d| (0..CYCLE).step_by(397).map(move |p| (total / d, p)))
            {
                let per = (total - frame_us) / 16;
                let (late, waited, period) =
                    race(p0, per.saturating_sub(74), frame_us, per / 5, 400, 400);
                assert_eq!(
                    late, 0,
                    "{render_ms} ms from phase {p0}: frames with a late pair"
                );
                // (Early starts wait: harmless; three quarters of the
                // window are on the late side, so the quicker renders wait
                // now and then.)
                assert!(
                    waited <= 40,
                    "{render_ms} ms from phase {p0}: {waited} waits"
                );
                assert!(
                    (period - f64::from(CYCLE)).abs() < 30.0,
                    "{render_ms} ms: period {period}"
                );
            }
        }
    }

    #[test]
    fn a_raced_frame_too_slow_for_its_windows_is_late_not_lost() {
        // 9 ms of drawing in one refresh: pairs past their windows, counted.
        let (late, _, _) = race(0, 9_000 / 16, 0, 0, 0, 50);
        assert!(late > 0);
    }

    #[test]
    fn the_beam_grid_holds_frames_for_whole_refreshes() {
        assert_eq!(beam_frames(10_000, 7_980), 1);
        assert_eq!(beam_frames(20_000, 7_980), 2);
        assert_eq!(beam_frames(40_000, 7_980), 4);
        assert_eq!(beam_frames(8_000, 7_980), 1);
        assert_eq!(beam_frames(5_000, 7_980), 1);
        assert_eq!(beam_delay_us(1, 8_000, 0), 8_000);
        assert_eq!(beam_delay_us(2, 8_000, 1_000), 15_500);
        assert_eq!(beam_delay_us(1, 8_000, -100_000), 10_000);
        // A moved frame (fast refresh): a refresh less its error later.
        assert_eq!(beam_delay_us(1, 3_984, moved_err(1_000, 3_984)), 3_984 + 2_984);
        assert_eq!(beam_delay_us(2, 3_984, moved_err(0, 3_984)), 3 * 3_984);
        assert_eq!(beam_delay_us(2, 3_984, moved_err(1_992, 3_984)), 2 * 3_984 + 1_992);
    }

    #[test]
    fn clock_unwraps_by_time_across_long_gaps() {
        let c = Clock::new(ROW, Reading { pos: 7000, at: 100 });
        assert_eq!(c.unwrap(Reading { pos: 7000, at: 100 }), 7000);
        // 12 ms (1.5 refreshes) later.
        assert_eq!(
            c.unwrap(Reading {
                pos: 3000,
                at: 100 + 12_000
            }),
            2 * CYCLE + 3000
        );
        // A little jitter between position and clock is absorbed.
        assert_eq!(
            c.unwrap(Reading {
                pos: 50,
                at: 100 + 1_100
            }),
            CYCLE + 50
        );
        // The clock wrapping.
        let c = Clock::new(
            ROW,
            Reading {
                pos: 10,
                at: u32::MAX - 5,
            },
        );
        assert_eq!(c.unwrap(Reading { pos: 20, at: 4 }), 20);
    }

    #[test]
    fn every_start_is_clean_for_full_and_partial_frames() {
        // Full frames (74 µs a pair), scroller-like partial rows (fast or
        // slow writes), a band, single pairs: from every scan position.
        let cases: [(u32, u32); 5] = [
            (0xFFFF, 74),
            (0xFFFF, 20),
            (0xFFFF, 140),
            (0x0F00, 60),
            (0x8001, 60),
        ];
        for (pairs, cost) in cases {
            for p0 in (0..CYCLE).step_by(37) {
                let (torn, took) =
                    simulate(p0, pairs, cost, 150, u32::MAX).expect("no budget limit");
                assert!(!torn, "pairs {pairs:#x} cost {cost} from {p0}: torn");
                assert!(took <= 3 * CYCLE, "took {took}");
            }
        }
    }

    #[test]
    fn unpaced_blits_tear_from_most_positions() {
        // The same judge on an unpaced full blit: torn unless it starts
        // late in the last pair.
        let mut torn = 0;
        for p0 in (0..CYCLE).step_by(10) {
            let mut judge = Judge::new(ROW);
            let read = |t: u32| Reading {
                pos: (p0 + t) % CYCLE,
                at: t,
            };
            for k in 0..PAIRS {
                let t = k as u32 * 74;
                judge.pair(k, read(t), read(t + 74));
            }
            torn += u32::from(judge.straddled);
        }
        let share = torn * 100 / (CYCLE / 10);
        assert!((80..100).contains(&share), "{share}% torn");
    }

    #[test]
    fn plan_races_ahead_when_it_can_and_respects_the_budget() {
        // Pairs 10-12 with the scan at pair 2: written now, for this refresh.
        let now = Reading {
            pos: 2 * ROW,
            at: 0,
        };
        let (p, wait) = Pacer::plan(ROW, now, 0x1C00, 150, 30, 0).expect("no wait needed");
        assert_eq!((p.target(), wait), (0, 0));
        // Pairs 0-3 with the scan at pair 2: next refresh, after pair 3.
        let (p, wait) = Pacer::plan(ROW, now, 0x000F, 150, 30, u32::MAX).unwrap();
        assert_eq!(p.target(), 1);
        assert_eq!(wait, 2 * ROW + 30);
        assert_eq!(p.wait(0, now), 0);
        assert_eq!(p.wait(3, now), 2 * ROW + 30);
        assert!(Pacer::plan(ROW, now, 0x000F, 150, 30, ROW).is_none());
        // A full frame with the scan at the very end: the refresh after next.
        let late = Reading {
            pos: CYCLE - 20,
            at: 0,
        };
        let (p, _) = Pacer::plan(ROW, late, 0xFFFF, 150, 30, u32::MAX).unwrap();
        assert_eq!(p.target(), 2);
    }

    #[test]
    fn the_bottom_pass_lands_exactly_one_refresh_after_the_top() {
        for p0 in (0..CYCLE).step_by(41) {
            let read = |t: u32| Reading {
                pos: (p0 + t) % CYCLE,
                at: t,
            };
            let (top, _) = Pacer::plan(ROW, read(0), 0xFFFF, 150, 30, u32::MAX).unwrap();
            let bottom = top.next();
            let (mut jt, mut jb) = (
                Judge::with_clock(top.clock()),
                Judge::with_clock(top.clock()),
            );
            let mut t = 0;
            for k in 0..PAIRS {
                t += top.wait(k, read(t));
                let b = read(t);
                t += 74;
                jt.pair(k, b, read(t));
            }
            // A sleep until shortly before the last pair frees, as the
            // firmware does, then the paced bottom writes.
            t = t.max(bottom.free_at(PAIRS - 1).saturating_sub(SPLIT_LEAD_US));
            for k in 0..PAIRS {
                t += bottom.wait(k, read(t));
                let b = read(t);
                t += 74;
                jb.pair(k, b, read(t));
            }
            assert!(!jt.straddled && !jb.straddled, "from {p0}");
            assert_eq!(jb.refresh(), jt.refresh().map(|r| r + 1), "from {p0}");
            assert_eq!(jt.refresh(), Some(top.target()));
        }
    }

    /// The main loop's frame path, simulated: a source with frames every
    /// `delay` µs, each rendered in `render` µs (from `lo..hi`, a fixed
    /// pseudo-random sequence), woken up to 1 ms late, blitted full frame
    /// (74 µs a pair) with the waits honoured exactly, and the engine's
    /// schedule: an effect's (`fx`) kept unless a tick is half a frame
    /// late, a GIF's timed from a late tick.
    #[derive(Default, Debug)]
    struct LoopStats {
        blits: u32,
        torn: u32,
        gave_up: u32,
        misses: u32,
        /// Effect schedule re-timed (a tick over half a frame late).
        retimed: u32,
    }

    #[derive(Clone, Copy, PartialEq, Debug)]
    enum Policy {
        /// beta.11: next frame - now - 3 ms.
        Slack3,
        /// [`Budget`]: next frame - now - `POST_US`.
        Fit,
    }

    fn run_loop(policy: Policy, row: u32, fx: bool, delay: u32, lo: u32, hi: u32, frames: u32) -> LoopStats {
        let cycle = row * PAIRS as u32;
        let mut seed = 0x2545_F491u32;
        let mut rnd = |n: u32| {
            seed ^= seed << 13;
            seed ^= seed >> 17;
            seed ^= seed << 5;
            seed % n.max(1)
        };
        let p0 = 1234;
        let read = |t: u32| Reading {
            pos: (p0 + t) % cycle,
            at: t,
        };
        let mut st = LoopStats::default();
        let mut due = 10_000u32;
        let mut free = 0u32; // when the loop may start the next tick
        for _ in 0..frames {
            let start = free.max(due + rnd(1000));
            let keep = fx && start.saturating_sub(due) < delay / 2;
            st.retimed += u32::from(fx && !keep);
            let next = if keep { due + delay } else { start + delay };
            let mut t = start + lo + rnd(hi - lo);
            let left = next.saturating_sub(t);
            let limit = match policy {
                Policy::Slack3 => left.saturating_sub(3_000),
                Policy::Fit => Budget::frame(left).fit_us(),
            };
            let plan = if limit > 0 {
                Pacer::plan(row, read(t), 0xFFFF, 300, 30, limit)
            } else {
                None
            };
            let mut judge = Judge::new(row);
            match plan {
                Some((pacer, _)) => {
                    for k in 0..PAIRS {
                        t += pacer.wait(k, read(t));
                        let b = read(t);
                        t += 74;
                        judge.pair(k, b, read(t));
                    }
                }
                None => {
                    st.gave_up += 1;
                    for k in 0..PAIRS {
                        let b = read(t);
                        t += 74;
                        judge.pair(k, b, read(t));
                    }
                }
            }
            // The loop's work after the blit.
            t += 200 + rnd(500);
            st.blits += 1;
            st.torn += u32::from(judge.straddled);
            if t > next {
                st.misses += 1;
                free = t + 1_000; // CATCHUP_SLEEP
            } else {
                free = t;
            }
            due = next;
        }
        st
    }

    /// GIF frames (and transition and glow steps): the budget's smaller
    /// slack only makes more frames fit than beta.11's 3 ms, and costs no
    /// deadline; nothing waits with no time left.
    #[test]
    fn the_budget_keeps_the_next_frame_on_time() {
        for delay in [20_000, 40_000, 100_000] {
            let old = run_loop(Policy::Slack3, 499, false, delay, 2_000, 12_000, 500);
            let new = run_loop(Policy::Fit, 499, false, delay, 2_000, 12_000, 500);
            assert!(new.gave_up <= old.gave_up && new.torn <= old.torn, "{delay}: {new:?} vs {old:?}");
            assert_eq!(new.misses, old.misses, "{delay}");
        }
        assert_eq!(Budget::frame(5_000).fit_us(), 4_000);
        assert_eq!(Budget::frame(900).fit_us(), 0);
        assert_eq!(Budget::NONE.fit_us(), 0);
    }

    /// A slow scan (`min_refresh` low: a 16-33 ms refresh): a 20 ms GIF's
    /// blits, never worse than the 3 ms slack.
    #[test]
    fn slow_refresh_gifs_are_no_worse_than_the_old_slack() {
        for row in [1_000, 1_500, 2_062] {
            let old = run_loop(Policy::Slack3, row, false, 20_000, 2_000, 8_000, 1000);
            let new = run_loop(Policy::Fit, row, false, 20_000, 2_000, 8_000, 1000);
            println!(
                "{} us refresh, 20 ms GIF: slack 3 ms {} gave up, {} torn, {} misses; now {} gave up, {} torn, {} misses",
                row * 16,
                old.gave_up,
                old.torn,
                old.misses,
                new.gave_up,
                new.torn,
                new.misses
            );
            assert!(new.gave_up <= old.gave_up && new.torn <= old.torn);
            assert!(new.misses <= old.misses);
            assert!(new.blits == 1000 && new.retimed == 0);
        }
    }

    /// Fast refresh stage 1: every pacing time derived from the measured
    /// row time equals, at the default timing's 499 µs, the constant it
    /// replaced (the values frozen here as they were in 1.1.0-beta.5); and
    /// at 250 Hz (249 µs) and 425 Hz (147 µs) the values the scan needs.
    #[test]
    fn pacing_equals_todays_constants_at_the_default_timing() {
        let p = Pacing::new(DEFAULT_ROW_US);
        // (name, the constant as it was, derived at 499 µs)
        let today: [(&str, u32, u32); 9] = [
            ("racer WRITE_US", 180, p.race_write_us(false)),
            ("racer WRITE_US_TINTED", 330, p.race_write_us(true)),
            ("panel PAIR_WRITE_US", 300, p.blit_write_us(false)),
            ("panel PAIR_WRITE_US_TINTED", 450, p.blit_write_us(true)),
            ("scan SPLIT_LEAD_US", 3_000, p.split_lead_us()),
            ("config CATCHUP_SLEEP", 1_000, p.catchup_sleep_us()),
            ("fx_psi BEAM_SLACK_US", 1_500, BEAM_SLACK_US),
            ("fx_psi every-refresh budget at 125 Hz", 6_484, RACED_FLOOR_US),
            ("refresh at the default", 7_984, p.cycle_us()),
        ];
        for (name, was, now) in today {
            assert_eq!(now, was, "{name}");
        }
        assert!(!p.fast(), "the default timing is not a fast refresh");
        assert_eq!(WRITE_US_OF_RACER, (180, 330));
        // The absolute ones (software time) are what they were.
        assert_eq!((BEAM_LATE_ROOM_US, SECOND_ROOM_US, BURST_SLACK_US, POST_US), (1_500, 3_500, 1_500, 1_000));
        // 250 Hz: 249 µs a pair, 3,984 a refresh.
        let f = Pacing::new(249);
        assert_eq!(
            (f.race_write_us(false), f.race_write_us(true), f.blit_write_us(false), f.blit_write_us(true)),
            (129, 279, 249, 399)
        );
        assert_eq!((f.split_lead_us(), f.catchup_sleep_us(), f.read_error_us()), (1_497, 499, 51));
        assert!(f.fast());
        // 425 Hz: a full frame's blit plans again (300 µs a pair could not:
        // 16 writes chasing the scan need w ≤ (30 R - 2 m) / 16, 271 µs);
        // the reading's error at its floor, 51 µs (20 MHz).
        let q = Pacing::new(147);
        assert_eq!((q.read_error_us(), q.blit_write_us(false), q.race_write_us(false)), (51, 249, 129));
        assert!(16 * q.blit_write_us(false) <= 30 * 147 - 60);
        assert!(Pacer::plan(147, Reading { pos: 5 * 147, at: 0 }, 0xFFFF, q.blit_write_us(false), 30, 1 << 20).is_some());
        assert!(Pacer::plan(147, Reading { pos: 5 * 147, at: 0 }, 0xFFFF, 300, 30, 1 << 20).is_none(), "today's at 425 Hz");
        // Which refreshes are fast: 212, 250, 326, 425 Hz; not 137 or 125
        // (nor the slow 68.8 / 72.3 Hz timings, nor no scan).
        for (row, fast) in [(294, true), (249, true), (192, true), (147, true), (454, false), (499, false), (907, false), (0, false)] {
            assert_eq!(Pacing::new(row).fast(), fast, "{row}");
        }
    }

    /// The racer's write allowance at the default timing, as it was.
    const WRITE_US_OF_RACER: (u32, u32) = (crate::racer::WRITE_US, crate::racer::WRITE_US_TINTED);

    /// At a fast refresh only `smooth` (and `fps 100`, the same program)
    /// is every refresh; any other rate asked keeps its 125 Hz frame rate
    /// at most: a path's fps 70 (14 ms) every 2nd refresh at 250 Hz, not
    /// every one.
    #[test]
    fn a_rate_asked_keeps_its_default_frame_rate_at_a_fast_refresh() {
        for (cycle, grid_ms, unit) in [
            (3_984, 10, 1),
            (3_984, 12, 2),
            (3_984, 14, 2),
            (3_984, 15, 2),
            (3_984, 16, 4),
            (3_984, 20, 4),
            (3_984, 40, 8),
            (4_704, 10, 1),
            (4_704, 14, 2),
            (4_704, 20, 4),
            (2_352, 10, 1),
            (2_352, 14, 4),
            (2_352, 20, 7),
        ] {
            let h = beam_holds(grid_ms * 1000, cycle);
            assert!(h.fine);
            assert_eq!(h.unit, unit, "{grid_ms} ms on {cycle} us refreshes");
            if grid_ms > 10 {
                // Never faster than at the default timing.
                let today = beam_frames(grid_ms * 1000, DEFAULT_CYCLE_US) * DEFAULT_CYCLE_US;
                assert!(h.unit * cycle >= today - cycle / 4, "{grid_ms} ms on {cycle}: {} us frames against {today}", h.unit * cycle);
            }
        }
    }

    #[test]
    fn the_split_follows_the_hold_and_the_room_for_a_second_pass() {
        let c = 7_984;
        assert_eq!(race_split(false, 1, true, c), Split::Off);
        assert_eq!(race_split(true, 1, true, 0), Split::Off, "no scan");
        assert_eq!(race_split(true, 1, false, c), Split::Carry, "every refresh: no pass");
        assert_eq!(race_split(true, 2, true, c), Split::Second);
        assert_eq!(race_split(true, 2, false, c), Split::Heavy);
        assert!(second_room(2, 1_600, 1_000, c));
        assert!(second_room(2, c - SECOND_ROOM_US - 1_000, 1_000, c));
        assert!(!second_room(2, c - SECOND_ROOM_US - 999, 1_000, c), "the next frame's work before its rows counts");
        assert!(second_room(4, 7_000, 2_000, c));
        assert!(!second_room(4, c + 1, 0, c), "rows over a refresh: the pass can't meet T + 1");
        assert!(!second_room(1, 0, 0, c));
        // A fast refresh: no second pass whatever the room (250 Hz: frames
        // held 2-8 of light rows; 212 Hz; 425 Hz), and 137 Hz keeps it.
        for (row, frames) in [(249, 2), (249, 8), (294, 4), (147, 16)] {
            assert!(!second_room(frames, 1_200, 200, row * PAIRS as u32), "{row} {frames}");
        }
        assert!(second_room(2, 1_200, 200, 454 * PAIRS as u32), "137 Hz");
        // (Carry, every refresh, stays.)
        assert_eq!(race_split(true, 1, false, 3_984), Split::Carry);
        assert_eq!(race_split(true, 2, false, 3_984), Split::Heavy);
    }

    #[test]
    fn bottoms_keep_and_give_back_exactly_what_waits() {
        use crate::canvas::DirtyMap;
        let mut d = DirtyMap::default();
        d.mark_span(3 + PAIRS, 10, 20);
        d.mark_span(3, 0, 4);
        let mut b = Bottoms::new();
        b.keep(3, &mut d);
        b.keep(4, &mut d);
        assert_eq!(b.mask(), 1 << 3);
        assert_eq!(d.row_mask(), 1 << 3, "the bottom row taken off");
        d.mark_span(3 + PAIRS, 30, 31);
        b.keep(3, &mut d);
        let mut e = DirtyMap::default();
        b.give_all(&mut e);
        assert!(b.is_empty());
        assert_eq!(e.row_mask(), 1 << (3 + PAIRS));
        assert_eq!(e.row_spans(3 + PAIRS).collect::<Vec<_>>(), vec![(10, 20), (30, 31)]);
    }

    /// Racing with the halves a refresh apart (`panel_split`, [`Split`]),
    /// simulated on a panel of frame numbers: every row of every frame
    /// new, each pair's top row told and written in its window for the
    /// frame's refresh `T`, the bottom row carried to the next frame's
    /// window or written by the second pass's bursts (wakes 0.7 ms late).
    /// Every top row first shows frame `n` in `T`, its bottom row in
    /// `T + 1` (in `T` with the split off or for a frame too heavy for
    /// the pass); never a write under the scan, never a burst past the next
    /// frame's start, and nothing left behind when the frames stop: across
    /// a frame every refresh, every 2nd, every 4th, back, and a heavy one.
    #[test]
    fn raced_halves_go_up_a_refresh_apart() {
        use crate::canvas::{DirtyMap, HEIGHT, WIDTH};
        const R: u32 = 499;
        const C: u32 = R * PAIRS as u32;
        const M: u32 = 30;
        let read = |t: u32| Reading { pos: t % C, at: t };
        for on in [true, false] {
            // (frames held, last pair's draw µs)
            let plan: &[(u32, u32)] = &[(1, 1_600), (1, 1_600), (1, 1_600), (2, 1_600), (2, 1_600), (1, 1_600), (4, 1_600), (2, 6_000), (1, 1_600), (2, 1_600), (1, 1_600)];
            let mut canvas = [0u32; HEIGHT];
            let mut writes: Vec<(u32, usize, u32)> = Vec::new();
            let mut write = |t: u32, dirty: &DirtyMap, rows: &[usize], canvas: &[u32; HEIGHT]| {
                for &y in rows.iter().filter(|&&y| dirty.row_mask() & (1 << y) != 0) {
                    let k = (y % PAIRS) as u32;
                    let pos = t % C;
                    assert!(pos + M <= k * R || pos >= (k + 1) * R + M, "row {y} written under the scan at {t}");
                    writes.push((t, y, canvas[y]));
                }
            };
            let mut dirty = DirtyMap::default();
            let mut sr = SplitRace::new();
            let mut target = 2u32;
            let mut modes = Vec::new();
            let mut targets = Vec::new();
            let mut pass_end = 0;
            for (n, &(frames, last)) in plan.iter().enumerate() {
                let n = n as u32 + 1;
                let mode = race_split(on, frames, second_room(frames, last, 0, C), C);
                sr.begin(mode);
                modes.push(mode);
                targets.push(target);
                // (Its start in its window, as `Beam::plan` aims it: the first
                // pair before the scan comes back to it, the last after the
                // scan has left it in the refresh before.)
                let t0 = target * C - last + 300;
                assert!(t0 > pass_end, "frame {n} starts before the last pass ended");
                let mut tk = t0;
                for k in 0..PAIRS {
                    tk = t0 + (k as u32 + 1) * last / PAIRS as u32;
                    canvas[k] = n;
                    dirty.mark_span(k, 0, WIDTH);
                    // (The player tells the top rows with the split on;
                    // the hook clears what it wrote.)
                    if on && sr.top(k, &mut dirty) {
                        write(tk, &dirty, &[k, k + PAIRS], &canvas);
                        dirty.clear_row(k);
                        dirty.clear_row(k + PAIRS);
                    }
                    canvas[k + PAIRS] = n;
                    dirty.mark_span(k + PAIRS, 0, WIDTH);
                    if sr.pair(k, &mut dirty) {
                        write(tk + 40, &dirty, &[k, k + PAIRS], &canvas);
                    }
                    dirty.clear_row(k);
                    dirty.clear_row(k + PAIRS);
                }
                if sr.second_pass() {
                    let beam = Beam { clock: Clock::new(R, read(0)), target, margin: M };
                    let mut now = tk + 50;
                    loop {
                        let (w, g) = beam.burst(sr.bottoms.mask(), 180, BURST_SLACK_US, read(now));
                        if g == 0 {
                            break;
                        }
                        now += w + 700;
                        for k in (0..PAIRS).filter(|k| g & (1 << k) != 0) {
                            sr.bottoms.give(k, &mut dirty);
                            write(now, &dirty, &[k + PAIRS], &canvas);
                            dirty.clear_row(k + PAIRS);
                            now += 180;
                            assert!(!beam.next().late(k, read(now)), "frame {n}: bottom {k} late");
                        }
                    }
                    pass_end = now;
                }
                target += frames;
            }
            // Stopped: what waits goes up with the next blit.
            sr.bottoms.give_all(&mut dirty);
            // (A paced blit: each row as the scan leaves it.)
            for y in 0..HEIGHT {
                let k = (y % PAIRS) as u32;
                write((target + 1) * C + (k + 1) * R + M + 10, &dirty, &[y], &canvas);
            }
            dirty.clear();
            // What refresh `f` shows on row `y`: the last write before its slot.
            let shown = |f: u32, y: usize| {
                let at = f * C + (y % PAIRS) as u32 * R;
                writes.iter().filter(|w| w.1 == y && w.0 < at).max_by_key(|w| w.0).map_or(0, |w| w.2)
            };
            let first = |n: u32, y: usize| (0..target + 4).find(|&f| shown(f, y) >= n);
            for (i, (&mode, &t)) in modes.iter().zip(&targets).enumerate() {
                let n = i as u32 + 1;
                let split = matches!(mode, Split::Carry | Split::Second);
                let last = i + 1 == modes.len();
                // A split frame followed by one going up whole: its bottom
                // replaced by the next's in the same refresh.
                let replaced = mode == Split::Carry && !last && !matches!(modes[i + 1], Split::Carry | Split::Second);
                for k in 0..PAIRS {
                    assert_eq!(first(n, k), Some(t), "{on} frame {n} ({mode:?}): top row {k}");
                    // (The last frame's carried bottom rows go up when
                    // the frames stop: below.)
                    if last && mode == Split::Carry {
                        continue;
                    }
                    let want = if split { t + 1 } else { t };
                    assert_eq!(first(n, k + PAIRS), Some(want), "{on} frame {n} ({mode:?}): bottom row {}", k + PAIRS);
                    if split && !replaced {
                        assert_eq!(shown(t + 1, k + PAIRS), n, "{on} frame {n} ({mode:?}): bottom row {} in T + 1", k + PAIRS);
                        assert_eq!(shown(t, k + PAIRS), n - 1, "{on} frame {n} ({mode:?}): bottom row {} in T", k + PAIRS);
                    }
                }
            }
            for (y, &f) in canvas.iter().enumerate() {
                assert_eq!(shown(target + 4, y), f, "{on}: row {y} left behind");
            }
            if on {
                assert!(modes.contains(&Split::Carry) && modes.contains(&Split::Second) && modes.contains(&Split::Heavy));
            }
        }
    }

    #[test]
    fn judge_sees_a_pair_written_under_the_scan() {
        let mut j = Judge::new(ROW);
        j.pair(
            3,
            Reading {
                pos: 3 * ROW + 10,
                at: 0,
            },
            Reading {
                pos: 3 * ROW + 80,
                at: 70,
            },
        );
        assert!(j.in_pair && j.straddled);
    }
}
