//! The HUB75 panel: a safe wrapper over the `hub75_shim` C component.
//!
//! `hub75_shim` is a pure-C facade (see
//! `components/hub75_shim/include/hub75_shim.h`) over
//! mrcodetastic/ESP32-HUB75-MatrixPanel-I2S-DMA 3.0.14, bound into
//! `esp_idf_sys::hub75` by esp-idf-sys's `extra_components` mechanism.
//!
//! Every `unsafe` call into that driver lives in this file and nowhere else.

use anyhow::{bail, Result};
use esp_idf_sys::hub75;
use opendmd_core::canvas::{Canvas, DirtyMap, Rgb, HEIGHT, WIDTH};
use opendmd_core::look::{tint, Glow, GlowLevel, Look, GLOW_STEP};
use opendmd_core::panel_timing::PanelTiming;
use opendmd_core::scan::{Budget, Judge, Pacer, Pacing, Reading};
use std::sync::atomic::Ordering::Relaxed;
use std::time::{Duration, Instant};

use crate::config;
use crate::state::free_heap;

/// Panel geometry, pin map and timing, as Rust-side plain data.
#[derive(Clone, Copy, Debug)]
pub struct PanelConfig {
    pub width: u16,
    pub height: u16,
    pub chain: u16,
    pub driver: i32,
    pub double_buffer: bool,
    pub i2s_speed: i32,
    pub latch_blanking: u8,
    pub clk_phase: bool,
    pub min_refresh_rate: u8,
    pub brightness: u8,
}

impl PanelConfig {
    /// The DMDos board v3 geometry (see `config`) with these timing
    /// settings (`/api/config` `panel`; the defaults are what the firmware
    /// always ran).
    pub fn new(t: &PanelTiming) -> Self {
        PanelConfig {
            width: config::PANEL_WIDTH,
            height: config::PANEL_HEIGHT,
            chain: config::PANEL_CHAIN,
            driver: t.driver.code(),
            double_buffer: config::DOUBLE_BUFFER,
            // The shim's HUB75_SPEED_* are the literal Hz.
            i2s_speed: i32::from(t.i2s_speed) * 1_000_000,
            latch_blanking: t.latch_blanking,
            clk_phase: t.clk_phase,
            min_refresh_rate: t.min_refresh,
            brightness: config::BRIGHTNESS,
        }
    }

    /// Total addressable width: one module times the chain length.
    pub fn surface_width(&self) -> u16 {
        self.width * self.chain
    }

    fn to_ffi(self) -> hub75::hub75_cfg_t {
        hub75::hub75_cfg_t {
            mx_width: self.width,
            mx_height: self.height,
            chain_length: self.chain,
            // hardware/PINOUT.md, measured 2026-09-22.
            r1: config::PIN_R1,
            g1: config::PIN_G1,
            b1: config::PIN_B1,
            r2: config::PIN_R2,
            g2: config::PIN_G2,
            b2: config::PIN_B2,
            a: config::PIN_A,
            b: config::PIN_B,
            c: config::PIN_C,
            d: config::PIN_D,
            e: config::PIN_E,
            lat: config::PIN_LAT,
            oe: config::PIN_OE,
            clk: config::PIN_CLK,
            driver: self.driver,
            double_buff: self.double_buffer,
            i2sspeed: self.i2s_speed,
            latch_blanking: self.latch_blanking,
            clkphase: self.clk_phase,
            min_refresh_rate: self.min_refresh_rate,
        }
    }
}

/// A live HUB75 panel. Constructing one starts the I2S DMA engine; there can
/// only be one (the shim holds a single static instance).
pub struct Panel {
    cfg: PanelConfig,
    /// The brightness ceiling (`max_brightness`): every `set_brightness` is
    /// clamped to it, so no caller can drive the panel above it. Starts at
    /// the safe default until `main` has read the settings.
    max_brightness: u8,
    /// What the last `set_brightness` asked for, before the clamp.
    wanted_brightness: u8,
    /// The brightness the DMA buffer's OE bits were last rendered at
    /// (`None`: not yet): re-rendering them rewrites every word of the
    /// buffer (~ms on CPU1), so an unchanged level is not applied again.
    shown_brightness: Option<u8>,
    /// The DMD tint, applied to every pixel pushed (`opendmd_core::look`).
    look: Look,
    /// Phosphor glow: what the panel shows, while it is held (12 KB).
    glow: Glow,
    /// When the glow last stepped.
    stepped: Instant,
    /// The tint changed: the next blit pushes every pixel (with glow on,
    /// the copy's; the canvas's dirty map is not what decides then).
    repaint: bool,
    /// Glow counters since the last heartbeat: steps, their total and
    /// worst time (µs), pixels they pushed; and allocations since boot.
    pub glow_stats: GlowStats,
    /// Refresh-synchronised blits (`/api/config` `panel_sync`) and the
    /// seam count, whether or not they are on.
    sync: ScanSync,
    /// What the last blit waited for the scan, µs.
    last_wait_us: u32,
    /// A streamed look's measured cost a pair (µs: drawing, write and
    /// their overheads; `Stream`), what its pacing allows at least.
    #[cfg_attr(not(feature = "psi"), allow(dead_code))]
    pair_cost_us: u32,
}

/// The scan, for refresh-synchronised blits ([`opendmd_core::scan`]):
/// whether to wait for a clear start, and the scan time of a row pair (0:
/// the shim cannot read the scan position, so nothing waits and nothing
/// is counted).
#[derive(Default, Clone, Copy, Debug)]
struct ScanSync {
    on: bool,
    /// The bottom half a refresh after the top (`panel_split`; only with
    /// `on`): see [`Pacer::next`].
    split: bool,
    row_us: u32,
}

/// The scan's counters since boot (`/api/status` `scan`, [`scan_json`]):
/// blits the scan position was read for, and of them the ones that left a
/// seam (a row pair first shown complete a refresh after another) and the
/// ones that wrote a pair while it was being scanned; with `panel_sync`
/// on, how many waited, for how long in all (µs, wrapping) and at most,
/// and how many could not (no clear start within the frame's budget).
/// Relaxed atomics: the main
/// task writes them, `GET /api/status` reads them.
mod counters {
    use std::sync::atomic::AtomicU32;
    pub static BLITS: AtomicU32 = AtomicU32::new(0);
    pub static TORN: AtomicU32 = AtomicU32::new(0);
    pub static IN_PAIR: AtomicU32 = AtomicU32::new(0);
    pub static WAITED: AtomicU32 = AtomicU32::new(0);
    pub static WAIT_US: AtomicU32 = AtomicU32::new(0);
    pub static WAIT_MAX_US: AtomicU32 = AtomicU32::new(0);
    pub static GAVE_UP: AtomicU32 = AtomicU32::new(0);
    pub static SPLIT: AtomicU32 = AtomicU32::new(0);
    pub static SPLIT_OK: AtomicU32 = AtomicU32::new(0);
    pub static UNSPLIT: AtomicU32 = AtomicU32::new(0);
    pub static SPIN_US: AtomicU32 = AtomicU32::new(0);
    pub static SPLIT_ON: AtomicU32 = AtomicU32::new(0);
    pub static ROW_US: AtomicU32 = AtomicU32::new(0);
    pub static SYNC_ON: AtomicU32 = AtomicU32::new(0);
    /// Formula looks streamed to the panel (`Stream`): frames paced and
    /// written, of them torn, pairs whose write ended past their deadline
    /// (`Pacer::due_at`), frames not paced for want of time; the last
    /// frame's allowance a pair (µs, what the plan counted) and the
    /// measured cost a pair (drawing, write and its overheads: the mean,
    /// rising at once, falling slowly; and the highest frame's mean).
    pub static STREAM_FRAMES: AtomicU32 = AtomicU32::new(0);
    pub static STREAM_TORN: AtomicU32 = AtomicU32::new(0);
    pub static STREAM_LATE: AtomicU32 = AtomicU32::new(0);
    pub static STREAM_GAVE_UP: AtomicU32 = AtomicU32::new(0);
    pub static STREAM_PLANNED_US: AtomicU32 = AtomicU32::new(0);
    pub static STREAM_PAIR_US: AtomicU32 = AtomicU32::new(0);
    pub static STREAM_PAIR_MAX_US: AtomicU32 = AtomicU32::new(0);
    /// Of the late pairs: the frame's first pair; the latest (µs past its
    /// deadline). The refresh each paced frame was planned for (0: the
    /// current, 1: the next, 2: the one after). Frames, torn and late
    /// pairs of frames of every row (`whole`) and of the rows changed
    /// under the look between its frames (`part`).
    pub static STREAM_LATE_FIRST: AtomicU32 = AtomicU32::new(0);
    pub static STREAM_LATE_MAX_US: AtomicU32 = AtomicU32::new(0);
    pub static STREAM_TARGETS: [AtomicU32; 3] = [AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0)];
    pub static STREAM_WHOLE: [AtomicU32; 3] = [AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0)];
    pub static STREAM_PART: [AtomicU32; 3] = [AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0)];
}

/// The panel's refresh as measured off its scan at start-up (the shim's
/// row-pair time × the 16 pairs: what racing Formulas lock onto), µs; 0
/// when it could not be measured. `/api/status` `refresh_us`, beside the
/// driver's nominal `refresh_hz`.
pub fn refresh_us() -> u32 { #[cfg(esp32s3)] if let Some(r) = crate::s3panel::refresh_us() { return r; } // (double-buffered; on this line: s3panel.rs)
    counters::ROW_US.load(Relaxed) * opendmd_core::scan::PAIRS as u32
}

/// [`refresh_us`] as a rate, Hz rounded (0 when it could not be
/// measured): what the boot log and the heartbeat print. On the ESP32 it
/// differs from [`Panel::refresh_rate`] (the clock is not the one asked
/// for: docs/firmware.md, Panel timing).
pub fn refresh_measured_hz() -> u32 {
    let us = refresh_us();
    (1_000_000 + us / 2).checked_div(us).unwrap_or(0)
}

/// `/api/status` `scan`: `null` when the scan position cannot be read,
/// else `{"row_us","sync","blits","torn","in_pair","waited","wait_us",
/// "wait_max_us","gave_up","split_on","split","split_ok","unsplit",
/// "spin_us","retimed","beam"}`
/// (counts since boot; `beam` [`beam::json`]).
pub fn scan_json() -> String { #[cfg(esp32s3)] if let Some(j) = crate::s3panel::scan_json(beam::json) { return j; } // (the buffers; on this line: s3panel.rs)
    use counters::*;
    let row_us = ROW_US.load(Relaxed);
    if row_us == 0 {
        return "null".into();
    }
    format!(
        r#"{{"row_us":{row_us},"sync":{},"blits":{},"torn":{},"in_pair":{},"waited":{},"wait_us":{},"wait_max_us":{},"gave_up":{},"split_on":{},"split":{},"split_ok":{},"unsplit":{},"spin_us":{},"retimed":{},"beam":{},"stream":{{"frames":{},"torn":{},"late_pairs":{},"gave_up":{},"planned_pair_us":{},"pair_us":{},"pair_max_us":{},"late_first":{},"late_max_us":{},"targets":[{},{},{}],"whole":[{},{},{}],"part":[{},{},{}]}}}}"#,
        SYNC_ON.load(Relaxed) != 0,
        BLITS.load(Relaxed),
        TORN.load(Relaxed),
        IN_PAIR.load(Relaxed),
        WAITED.load(Relaxed),
        WAIT_US.load(Relaxed),
        WAIT_MAX_US.load(Relaxed),
        GAVE_UP.load(Relaxed),
        SPLIT_ON.load(Relaxed) != 0,
        SPLIT.load(Relaxed),
        SPLIT_OK.load(Relaxed),
        UNSPLIT.load(Relaxed),
        SPIN_US.load(Relaxed),
        opendmd_core::engine::FX_RETIMED.load(Relaxed),
        beam::json(),
        STREAM_FRAMES.load(Relaxed),
        STREAM_TORN.load(Relaxed),
        STREAM_LATE.load(Relaxed),
        STREAM_GAVE_UP.load(Relaxed),
        STREAM_PLANNED_US.load(Relaxed),
        STREAM_PAIR_US.load(Relaxed),
        STREAM_PAIR_MAX_US.load(Relaxed),
        STREAM_LATE_FIRST.load(Relaxed),
        STREAM_LATE_MAX_US.load(Relaxed),
        STREAM_TARGETS[0].load(Relaxed),
        STREAM_TARGETS[1].load(Relaxed),
        STREAM_TARGETS[2].load(Relaxed),
        STREAM_WHOLE[0].load(Relaxed),
        STREAM_WHOLE[1].load(Relaxed),
        STREAM_WHOLE[2].load(Relaxed),
        STREAM_PART[0].load(Relaxed),
        STREAM_PART[1].load(Relaxed),
        STREAM_PART[2].load(Relaxed),
    )
}

/// `display.pre_start`: `{n, us, mean_us, max_us, spikes}` — a raced frame's
/// time from the loop's wake to its start (the loop's work, the tick, the
/// frame's steps and draw stage), since boot; `spikes` those over their
/// running mean by more than 300 µs; `loop` and `frame` the same split at
/// the tick's start (`{mean_us, spikes}`: the loop's own work before the
/// tick, and the tick to the rows).
pub fn pre_start_json() -> String {
    let n = beam::PRE_N.load(Relaxed);
    let sum = beam::PRE_SUM.load(Relaxed);
    // (`loop` and `frame`: a psi-probe build's.)
    #[cfg(feature = "psi-probe")]
    let parts = format!(
        r#","loop":{{"mean_us":{},"spikes":{}}},"frame":{{"mean_us":{},"spikes":{}}}"#,
        beam::PRE_LOOP.mean.load(Relaxed),
        beam::PRE_LOOP.spikes.load(Relaxed),
        beam::PRE_FRAME.mean.load(Relaxed),
        beam::PRE_FRAME.spikes.load(Relaxed),
    );
    #[cfg(not(feature = "psi-probe"))]
    let parts = "";
    format!(
        r#"{{"n":{n},"us":{sum},"mean_us":{},"max_us":{},"spikes":{}{parts}}}"#,
        sum.checked_div(n).unwrap_or(0),
        beam::PRE_MAX.load(Relaxed),
        beam::PRE_SPIKES.load(Relaxed),
    )
}

/// The display loop's tick begins now (`display.pre_start` `loop` and
/// `frame`, a psi-probe build's: the time before a raced frame's rows
/// split at it; nothing in other builds).
#[inline(always)]
pub fn note_tick(at_us: u32) {
    #[cfg(feature = "psi-probe")]
    beam::TICK_AT.store(at_us, Relaxed);
    #[cfg(not(feature = "psi-probe"))]
    let _ = at_us;
}

/// `scan.beam` alone (psi-probe's play lines).
#[cfg(feature = "psi-probe")]
pub fn beam_json() -> String {
    beam::json()
}

/// The longest one row pair's write may take (µs, 240 MHz), untinted and
/// through the tint's staging rows, and the scan reading's error: what
/// the pacer allows each pair before the scan reaches it
/// ([`Pacing::blit_write_us`]: 300 and 450 µs at the default timing; the
/// reading's part follows the row time, so 249 at 250 Hz and at 425,
/// where 300 found no target for a full frame). `Judge` counts what really
/// happened.
/// Keep this far (µs of scan) from a pair's slot while writing it. The
/// scan reading's own error (up to ~102 µs at 10 MHz, see
/// `hub75_scan_pos`) is absorbed by the write's allowance, not by this.
const SYNC_MARGIN_US: u32 = 30;
/// A wait longer than this sleeps a tick (`vTaskDelay(1)`: until the next
/// 1 ms tick, so 0-1 ms) and looks again; shorter ones spin on the scan
/// position. Waking late only delays a pair inside its window (most of a
/// refresh: from its slot before the target to its slot in it), so only a
/// pass's last pair, whose free time the budget was checked against,
/// spins through longer waits (up to [`SYNC_SPIN_LAST_US`]).
const SYNC_SLEEP_US: u32 = 200;
const SYNC_SPIN_LAST_US: u32 = 1_500;

/// What the glow cost since the last heartbeat (`Panel::glow_summary`).
#[derive(Default, Clone, Copy, Debug)]
pub struct GlowStats {
    pub steps: u32,
    pub step_us: u64,
    pub step_max_us: u32,
    pub step_px: u64,
    /// Times the 12 KB copy was taken and let go, since boot, and of the
    /// latter how many to low heap ([`Panel::glow_yield`]).
    pub holds: u32,
    pub releases: u32,
    pub yields: u32,
}

/// Two staging rows for a tinted push: the shim reads packed RGB888 rows,
/// and a tint is written into these (on the main task's stack, 768 B) just
/// for the pixels being pushed — no buffer is held.
type Row = [u8; WIDTH * 3];

fn tint_into(dst: &mut Row, src: &[u8], x0: usize, x1: usize, look: Look) {
    for x in x0..x1 {
        let o = x * 3;
        let p = tint(Rgb::new(src[o], src[o + 1], src[o + 2]), look);
        dst[o] = p.r;
        dst[o + 1] = p.g;
        dst[o + 2] = p.b;
    }
}

/// The packed RGB888 bytes of a pixel slice (`Rgb` is `#[repr(C)]`, three
/// `u8`s; see `Canvas::as_bytes`).
fn rgb_bytes(p: &[Rgb]) -> &[u8] {
    // SAFETY: as `Canvas::as_bytes`: `Rgb` is exactly three `u8` with
    // alignment 1 (asserted in `opendmd_core::canvas`).
    unsafe { core::slice::from_raw_parts(p.as_ptr().cast::<u8>(), p.len() * 3) }
}

/// Turn the panel off: OE driven high as a plain GPIO, the DMA stopped
/// (`hub75_blank`). Callable from any task, before or after [`Panel::new`];
/// the panel stays dark until the next boot's `Panel::new`. For
/// [`crate::restart`]; the shim blanks again at the next boot's start-up
/// (`hub75_early_blank`), before `main`.
pub fn blank() {
    // SAFETY: register writes and a flag; no heap, no pointer arguments.
    unsafe { hub75::hub75_blank(config::PIN_OE) };
}

impl Panel {
    pub fn new(cfg: &PanelConfig) -> Result<Panel> {
        let surface = cfg.surface_width() as usize;
        if surface != WIDTH || cfg.height as usize != HEIGHT {
            bail!(
                "panel is {}x{} but the canvas is {WIDTH}x{HEIGHT}",
                surface,
                cfg.height
            );
        }

        let ffi = cfg.to_ffi();
        // SAFETY: `ffi` is a fully initialised POD that outlives the call; the
        // shim copies it into the driver's own config before returning.
        if !unsafe { hub75::hub75_init(&ffi) } {
            bail!("hub75_init failed (DMA allocation, or begin() refused the config)");
        }

        let mut panel = Panel {
            cfg: *cfg,
            max_brightness: config::BRIGHTNESS_SAFE_MAX,
            wanted_brightness: cfg.brightness,
            shown_brightness: None,
            look: Look::Colour,
            glow: Glow::new(GlowLevel::Off),
            stepped: Instant::now(),
            repaint: false,
            glow_stats: GlowStats::default(),
            last_wait_us: 0,
            pair_cost_us: 0,
            sync: ScanSync {
                on: true,
                split: true,
                // SAFETY: the shim's set-up and a value it set; after init.
                row_us: unsafe {
                    hub75::hub75_scan_init();
                    hub75::hub75_scan_row_us()
                },
            },
        };
        counters::ROW_US.store(panel.sync.row_us, Relaxed);
        panel.race_formulas();
        panel.set_brightness(cfg.brightness);
        panel.clear();
        Ok(panel)
    }

    /// Racing the beam (console-lessons §2.6, §8): the way Formulas play,
    /// the player's hooks installed in `fx_psi` once the scan can be read
    /// (else Formulas go up through the pacer as GIFs do).
    #[inline(never)]
    #[optimize(size)] // (boot: no frame runs it)
    fn race_formulas(&mut self) {
        beam::set(self.sync.row_us, self.look);
        self.race_split();
        #[cfg(feature = "psi")]
        opendmd_core::fx_psi::set_beam((self.sync.row_us > 0).then_some(opendmd_core::fx_psi::BeamHooks {
            begin: beam::begin,
            start: beam::start,
            pair: beam::pair,
            pair_lags: beam::pair_lags,
            end: beam::end,
            fits: beam::fits,
            scan_pos: beam::scan_pos,
        }));
    }

    /// `panel_split` for a Formula's raced frames too (`scan::Split`): its
    /// bottom half a refresh after its top half, as a GIF's. (Racing
    /// needs no `panel_sync`: the setting alone.)
    fn race_split(&mut self) {
        let on = self.sync.split && self.sync.row_us > 0;
        beam::set_split(on);
        #[cfg(feature = "psi")]
        opendmd_core::fx_psi::set_beam_split(on);
    }

    /// A raced Formula's bottom rows still waiting for their next frame
    /// ([`beam::flush_into`]) go up now, paced within `budget` as a GIF's
    /// blit: `now` before a stall with no blit (a settings write, a turn's
    /// end opening the next file, nothing left to play), else only once
    /// the next frame is two refreshes overdue (paused, idle).
    pub fn beam_settle(&mut self, canvas: &mut Canvas, budget: Budget, now: bool) {
        if beam::flush_into(canvas.dirty_mut(), now) {
            self.repaint |= self.glow.level() != GlowLevel::Off;
            self.blit_within(canvas, budget);
        }
    }

    /// A raced Formula's second pass (`panel_split`, every 2nd refresh or
    /// slower): the bursts due now, between frames, from `canvas` (the
    /// one the Formula draws into); how long until the next (`None`:
    /// nothing left). The loop runs it in its sleep, so the pass never
    /// takes from a frame's time.
    pub fn beam_pass(&mut self, canvas: &mut Canvas) -> Option<Duration> {
        let (bytes, dirty) = canvas.bytes_and_dirty_mut();
        beam::pass_step(bytes, dirty).map(|us| Duration::from_micros(u64::from(us)))
    }

    /// A raced Formula's bottom rows wait (for its next frame or the pass).
    pub fn beam_waiting(&self) -> bool {
        beam::waiting()
    }

    /// The loop ran a pass step past its planned wake
    /// (`opendmd_core::racer::Racer::pass_overran`).
    pub fn beam_pass_overran(&mut self) {
        beam::pass_overran();
    }

    /// How late (µs) the loop's tick is for the coming frame's due time.
    pub fn beam_set_behind(&mut self, us: u32) {
        beam::set_behind(us);
    }

    /// Send the next `n` raced frames whole: work is coming that rows
    /// left waiting would collide with (a settings write, a turn's end).
    pub fn beam_whole_next(&mut self, n: u32) {
        beam::whole_next(n);
    }

    /// Push what changed on the canvas into the panel's DMA buffer, then
    /// forget it: only the pixels the canvas's [`DirtyMap`] marks are sent,
    /// row by row, one span at a time.
    ///
    /// The panel is single-buffered (`config::DOUBLE_BUFFER`), so the DMA
    /// buffer still holds everything drawn before and a clean pixel needs no
    /// work at all. That matters because pushing a pixel is the expensive
    /// part of a frame: 13.6 ms for all 4,096 through the driver's
    /// `drawPixelRGB888`, more than a 20 ms frame's decode. The shim's
    /// `hub75_draw_span` writes the same bits with the per-row work hoisted
    /// (see `hub75_shim.cpp`), and a GIF or ODM frame usually repaints a
    /// fraction of the screen, so most frames cost a fraction of that. A frame
    /// that changes every pixel (the first of each file, and each loop's
    /// first, which clear the canvas) still pushes all of them.
    ///
    /// The canvas *is* the staging buffer. `Rgb` is `#[repr(C)]` with three
    /// `u8` fields, so `Canvas::as_bytes` is already exactly the packed RGB888
    /// the shim wants.
    ///
    /// Returns the number of pixels pushed. Never waits for the scan; see
    /// [`Panel::blit_within`].
    pub fn blit(&mut self, canvas: &mut Canvas) -> u32 {
        self.blit_within(canvas, Budget::NONE)
    }

    /// [`Panel::blit`], but with `panel_sync` on the writes are paced to
    /// the scan so that one refresh shows all of them (`opendmd_core::scan`
    /// [`Pacer`]): pairs the scan has passed at once, the others as it
    /// passes them — waits of up to a refresh (~8 ms, ~3.4 ms on average),
    /// a tick's sleep at a time and spinning only the last 200 µs (1.5 ms
    /// for the last pair). With `panel_split` the bottom rows follow a
    /// refresh later (up to ~16 ms in all), when that fits `budget`'s
    /// `fit_us`. If the waits would run past the budget it writes at once,
    /// as unsynchronised; the wait is [`Panel::last_wait_us`]. (A
    /// Formula's frames race the beam instead: [`beam`].) The budget
    /// counts from the call (a glow
    /// step's work inside it comes out of it).
    #[inline(never)]
    pub fn blit_within(&mut self, canvas: &mut Canvas, budget: Budget) -> u32 {
        let start = now_us();
        // Pushing only what changed relies on the buffer being written still
        // holding the previous frame, which is only true single-buffered: a
        // double-buffered back buffer is two frames old.
        if self.cfg.double_buffer {
            canvas.dirty_mut().mark_all();
        }
        // A raced Formula's bottom rows still waiting (`panel_split`) go
        // with anything else drawn (a GIF, a transition, a frame not
        // raced), or once their next frame is overdue: what waits is what
        // the panel lacks of the canvas. (Right after a raced frame the
        // canvas is clean: they wait for the next one.)
        let drawn = !canvas.dirty().is_clean();
        if beam::flush_into(canvas.dirty_mut(), drawn) {
            // (The glow's map is its own: everything again.)
            self.repaint |= self.glow.level() != GlowLevel::Off;
        }
        if canvas.dirty().is_clean() && !self.glow.is_decaying() {
            // (Nothing written, nothing waited: a streamed look's frame
            // went up in its own call.)
            self.last_wait_us = 0;
            return 0;
        }
        // Glow takes its copy only with the heap to spare (and keeps it
        // until `glow_yield` sees the heap low).
        let glowing = self.glow.level() != GlowLevel::Off
            && (self.glow.is_held() || free_heap() as usize >= config::GLOW_TAKE_HEAP);
        let (pushed, waited) = if !glowing {
            // (The caller marked everything for a new tint.)
            self.repaint = false;
            push(
                canvas.as_bytes(),
                canvas.dirty(),
                self.look,
                &mut self.sync,
                budget,
                start,
            )
        } else {
            // Glow: a step if one is due, then the new picture over what
            // is shown (`max`), and push what that changed.
            let mut changed = DirtyMap::default();
            if std::mem::take(&mut self.repaint) {
                changed.mark_all();
            }
            let t = Instant::now();
            if t.duration_since(self.stepped) >= GLOW_STEP {
                self.glow.step(canvas, &mut changed);
                self.stepped = t;
            }
            let held = self.glow.is_held();
            if self.glow.frame(canvas, &mut changed) {
                if !held {
                    self.glow_stats.holds += 1;
                    self.stepped = t;
                }
                let shown = self.glow.shown().unwrap_or(canvas.as_slice());
                push(
                    rgb_bytes(shown),
                    &changed,
                    self.look,
                    &mut self.sync,
                    budget,
                    start,
                )
            } else {
                // No room for the copy: the picture as it is.
                push(
                    canvas.as_bytes(),
                    canvas.dirty(),
                    self.look,
                    &mut self.sync,
                    budget,
                    start,
                )
            }
        };
        canvas.dirty_mut().clear();
        self.last_wait_us = waited;
        pushed
    }

    /// The µs the last [`Panel::blit_within`] spent waiting for the scan
    /// (part of its time; the rest is writing).
    pub fn last_wait_us(&self) -> u32 {
        self.last_wait_us
    }

    /// Whether a formula look may stream its rows here a pair at a time
    /// (`FormulaLook::set_stream`, [`Panel::stream`]) and hold no picture
    /// of its own: single-buffered (a double-buffered back buffer is two
    /// frames old) and no glow (it fades towards a whole picture).
    #[cfg_attr(not(feature = "psi"), allow(dead_code))]
    pub fn streams(&self) -> bool {
        !self.cfg.double_buffer && self.glow.level() == GlowLevel::Off
    }

    /// A formula look streamed here over a Formula's frames
    /// (`fx_psi::set_look_over`): the refresh (µs) and what the stream
    /// adds to each frame (µs: every pair's measured cost, drawing and
    /// write, or the model's write if more), when the stream is paced to
    /// the scan (`panel_sync`, the scan read); else `None` (written at
    /// once: nothing to leave room for).
    #[cfg_attr(not(feature = "psi"), allow(dead_code))]
    pub fn look_over_us(&self) -> Option<(u32, u32)> {
        let sync = &self.sync;
        (self.streams() && sync.on && sync.row_us > 0).then(|| {
            let write = Pacing::new(sync.row_us).blit_write_us(self.look != Look::Colour);
            let pairs = opendmd_core::scan::PAIRS as u32;
            (sync.row_us * pairs, pairs * self.pair_cost_us.max(write))
        })
    }

    /// A formula look's frame streamed here ([`Stream`]): paced to the
    /// scan within `budget` as [`Panel::blit_within`] paces a blit.
    #[cfg_attr(not(feature = "psi"), allow(dead_code))]
    pub fn stream(&mut self, budget: Budget) -> Stream<'_> {
        let row_us = self.sync.row_us;
        Stream {
            panel: self,
            budget,
            start: now_us(),
            pair_end: 0,
            cost_us: 0,
            costed: 0,
            late: 0,
            first: 0,
            whole: true,
            late_max: 0,
            pacer: None,
            last: 0,
            judge: Judge::new(row_us),
            waited: 0,
            pushed: 0,
        }
    }

    /// The tint and the glow (`/api/config` `look`, `glow`). True when what
    /// is on the panel no longer matches: the caller marks the picture
    /// dirty and blits it again (every pixel for a new tint; the fading
    /// rows for a glow turned off mid-fade).
    pub fn set_display(&mut self, look: Look, glow: GlowLevel) -> bool {
        let tinted = look != self.look;
        self.look = look;
        beam::set_look(look);
        self.repaint |= tinted;
        // Formulas hold to 50 fps under the glow (its blit and a
        // 100 fps Formula do not fit a 10 ms frame).
        opendmd_core::fx::set_frame_floor(opendmd_core::fx::glow_floor(glow));
        let was_held = self.glow.is_held();
        let refade = self.glow.set_level(glow);
        if was_held && !self.glow.is_held() {
            self.glow_stats.releases += 1;
        }
        tinted || refade
    }

    /// The tint in use (an emulator image's Remote control screen check).
    #[cfg(feature = "connect-test")]
    pub fn look(&self) -> Look {
        self.look
    }

    /// A new file: if the glow's copy could not be allocated before, try
    /// again at its first frame.
    pub fn glow_retry(&mut self) {
        self.glow.retry();
    }

    /// Heap the glow holds now: 12,288 B or 0.
    pub fn glow_bytes(&self) -> usize {
        self.glow.held_bytes()
    }

    /// How long until the glow's next step, while a dot is fading (the
    /// frame loop sleeps no longer than this); `None` when nothing fades.
    pub fn glow_wait(&self) -> Option<Duration> {
        self.glow
            .is_decaying()
            .then(|| GLOW_STEP.saturating_sub(self.stepped.elapsed()))
    }

    /// Between frames: step the glow if a step is due and push what it
    /// changed (`canvas` is the picture on display, unchanged since the
    /// last blit). Returns the µs it took, any wait for the scan included
    /// (0 if nothing was due); its `glow_stats` leave the wait out.
    /// With `panel_sync` the push may wait within `budget` for the scan
    /// ([`Panel::blit_within`]).
    pub fn glow_tick(&mut self, canvas: &Canvas, budget: Budget) -> u32 {
        if !self.glow.is_decaying() {
            return 0;
        }
        let t = Instant::now();
        if t.duration_since(self.stepped) < GLOW_STEP {
            return 0;
        }
        self.stepped = t;
        let start = now_us();
        let mut changed = DirtyMap::default();
        self.glow.step(canvas, &mut changed);
        let (px, waited) = match self.glow.shown() {
            Some(shown) => push(
                rgb_bytes(shown),
                &changed,
                self.look,
                &mut self.sync,
                budget,
                start,
            ),
            None => (0, 0),
        };
        // The step's own cost: without the wait for the scan.
        let us = (t.elapsed().as_micros() as u32).saturating_sub(waited);
        let g = &mut self.glow_stats;
        g.steps += 1;
        g.step_us += u64::from(us);
        g.step_max_us = g.step_max_us.max(us);
        g.step_px += u64::from(px);
        us.max(1) + waited
    }

    /// Nothing is playing (paused, no playlist): once the fade is over, let
    /// the glow's copy go — the panel shows exactly `canvas` then, and a
    /// frame takes it again.
    pub fn glow_settle(&mut self) {
        if self.glow.is_held() && !self.glow.is_decaying() {
            self.glow.release();
            self.glow_stats.releases += 1;
        }
    }

    /// The heap is low (under `config::GLOW_YIELD_HEAP`): give the glow's
    /// copy back now, pushing the rows that were still fading as `canvas`
    /// (the picture on display) so nothing is left half-faded. True if it
    /// let go. Called by the main loop every iteration; a heap read while
    /// the copy is held, nothing otherwise.
    pub fn glow_yield(&mut self, canvas: &Canvas) -> bool {
        if !self.glow.is_held() || free_heap() as usize >= config::GLOW_YIELD_HEAP {
            return false;
        }
        let rows = self.glow.release();
        let mut map = DirtyMap::default();
        for y in 0..HEIGHT {
            if rows & (1 << y) != 0 {
                map.mark_span(y, 0, WIDTH);
            }
        }
        push(
            canvas.as_bytes(),
            &map,
            self.look,
            &mut self.sync,
            Budget::NONE,
            0,
        );
        self.glow_stats.releases += 1;
        self.glow_stats.yields += 1;
        true
    }

    /// The glow's heartbeat piece (empty while off): what it holds, and the
    /// steps since the last call.
    pub fn glow_summary(&mut self) -> String {
        if self.glow.level() == GlowLevel::Off && self.look == Look::Colour {
            return String::new();
        }
        let g = std::mem::take(&mut self.glow_stats);
        // Boot totals survive the reset.
        self.glow_stats.holds = g.holds;
        self.glow_stats.releases = g.releases;
        self.glow_stats.yields = g.yields;
        format!(
            ", display {}/{}: glow holds {} B (taken {}, let go {}, {} to low heap), {} steps (avg {} us, max {} us, {} px)",
            self.look.name(),
            self.glow.level().name(),
            self.glow.held_bytes(),
            g.holds,
            g.releases,
            g.yields,
            g.steps,
            g.step_us.checked_div(u64::from(g.steps)).unwrap_or(0),
            g.step_max_us,
            g.step_px
        )
    }

    /// Refresh-synchronised blits on or off (`/api/config` `panel_sync`).
    pub fn set_sync(&mut self, on: bool, split: bool) {
        self.sync.on = on;
        self.sync.split = split;
        self.race_split();
        counters::SPLIT_ON.store(u32::from(on && split), Relaxed);
        counters::SYNC_ON.store(u32::from(on), Relaxed);
    }

    /// Whether a Formula's frame may be raced as far as the panel goes:
    /// the glow composites a whole picture (its frames go up as before).
    #[cfg_attr(not(feature = "psi"), allow(dead_code))]
    pub fn beam_ok(&self) -> bool {
        self.glow.level() == GlowLevel::Off
    }

    /// Time the ways of getting a canvas into the DMA buffer, and check that
    /// the span writer produces bit-for-bit what the driver's own per-pixel
    /// path does. Probe builds run this once at boot, before anything else
    /// is on screen; it leaves the panel cleared.
    pub fn bench(&mut self) {
        use std::time::Instant;
        // A busy image with every channel value in use.
        let mut canvas = Canvas::new();
        for y in 0..HEIGHT {
            for x in 0..WIDTH {
                let v = (x * 7 + y * 13) as u8;
                canvas.set(x, y, Rgb::new(v, v.wrapping_mul(3), v ^ 0x5a));
            }
        }
        let bytes = canvas.as_bytes();
        const N: u32 = 10;
        let time = |f: &mut dyn FnMut()| {
            let t = Instant::now();
            for _ in 0..N {
                f();
            }
            t.elapsed().as_micros() as u32 / N
        };
        let full_rows = || {
            for y in 0..HEIGHT {
                let row = bytes[y * WIDTH * 3..].as_ptr();
                // SAFETY: as in `blit`.
                unsafe { hub75::hub75_draw_span(row, y as u16, 0, WIDTH as u16) };
            }
        };

        // SAFETY (all blocks below): the shim reads `bytes` only within
        // WIDTH * HEIGHT * 3 and the coordinates are in range.
        let legacy_us = time(&mut || unsafe {
            hub75::hub75_draw_rgb888(bytes.as_ptr(), WIDTH as u16, HEIGHT as u16)
        });
        let legacy_sum = unsafe { hub75::hub75_fb_checksum() };
        let per_pixel_us = time(&mut || {
            for y in 0..HEIGHT {
                for x in 0..WIDTH {
                    let o = (y * WIDTH + x) * 3;
                    unsafe {
                        hub75::hub75_set_pixel(
                            x as u16,
                            y as u16,
                            bytes[o],
                            bytes[o + 1],
                            bytes[o + 2],
                        )
                    };
                }
            }
        });
        self.clear();
        let span_us = time(&mut || full_rows());
        let span_sum = unsafe { hub75::hub75_fb_checksum() };
        self.clear();
        let pair_us = time(&mut || {
            for y in 0..HEIGHT / 2 {
                let (t, b) = (
                    &bytes[y * WIDTH * 3..],
                    &bytes[(y + HEIGHT / 2) * WIDTH * 3..],
                );
                unsafe { hub75::hub75_draw_row_pair(t.as_ptr(), b.as_ptr(), y as u16) };
            }
        });
        let pair_sum = unsafe { hub75::hub75_fb_checksum() };
        // One 16x16 sprite's worth, the typical partial frame.
        let sprite_us = time(&mut || {
            for y in 8..24 {
                let row = bytes[y * WIDTH * 3..].as_ptr();
                unsafe { hub75::hub75_draw_span(row, y as u16, 56, 72) };
            }
        });
        log::info!(
            "blit bench (us per 128x32 frame, mean of {N}): driver drawPixelRGB888 {legacy_us}, \
             FFI set_pixel {per_pixel_us}, draw_span full {span_us}, draw_row_pair full {pair_us}, \
             draw_span 16x16 {sprite_us}; fb checksum driver {legacy_sum:08x} span {span_sum:08x} \
             pair {pair_sum:08x} -> {}",
            if legacy_sum == span_sum && legacy_sum == pair_sum {
                "identical"
            } else {
                "MISMATCH"
            }
        );
        self.clear();
    }

    /// Apply `min(brightness, max_brightness)`. The one place panel
    /// brightness is set, so the ceiling holds for play, the schedule's
    /// level, boot and anything added later.
    pub fn set_brightness(&mut self, brightness: u8) {
        self.wanted_brightness = brightness;
        let applied = opendmd_core::brightness::effective(brightness, self.max_brightness);
        self.cfg.brightness = applied;
        // `bright` for Formulas (written on a change only).
        crate::inputs::bright(applied, self.max_brightness);
        // Every settings PUT re-applied it (and the schedule's ticks): each
        // a pass over the whole DMA buffer on the display core, a raced
        // Formula's frame late (display-isolation, 2026-11-02). Unchanged:
        // nothing to do.
        if self.shown_brightness == Some(applied) {
            return;
        }
        self.shown_brightness = Some(applied);
        // SAFETY: no arguments to get wrong; a no-op before init.
        unsafe { hub75::hub75_set_brightness(applied) };
    }

    /// What the panel is driven at now (after the ceiling).
    pub fn brightness(&self) -> u8 {
        self.cfg.brightness
    }

    /// Set the ceiling and re-apply the last requested brightness under it.
    pub fn set_max_brightness(&mut self, max: u8) {
        self.max_brightness = max;
        self.set_brightness(self.wanted_brightness);
    }

    /// Blank the DMA buffer. The canvas does not know: a caller that clears
    /// the panel under a canvas it keeps blitting must `mark_all` it.
    pub fn clear(&mut self) { #[cfg(esp32s3)] crate::s3panel::clear_wait(); // (its wait for the last flip: the next push's; s3panel.rs)
        // Dark: nothing to fade, and the copy's 12 KB goes back.
        if self.glow.is_held() {
            self.glow.release();
            self.glow_stats.releases += 1;
        }
        // SAFETY: as above.
        unsafe {
            hub75::hub75_clear();
            hub75::hub75_flip();
        }
    }

    /// The live half of the panel timing: the clock edge (the CLK pin's
    /// inversion in the GPIO matrix) and the OE blanking around LAT (the OE
    /// bits re-rendered at the current brightness). Neither reallocates nor
    /// stops the DMA; the picture in the buffer stays. The rest of
    /// [`PanelTiming`] only takes effect at boot (`Panel::new`).
    pub fn set_live_timing(&mut self, t: &PanelTiming) {
        if t.clk_phase != self.cfg.clk_phase {
            // SAFETY: one GPIO-matrix register write; a no-op before init.
            unsafe { hub75::hub75_set_clk_phase(t.clk_phase) };
            self.cfg.clk_phase = t.clk_phase;
        }
        if t.latch_blanking != self.cfg.latch_blanking {
            // SAFETY: rewrites OE bits inside the driver's own buffer; the
            // shim range-checks the value.
            unsafe { hub75::hub75_set_latch_blanking(t.latch_blanking) };
            self.cfg.latch_blanking = t.latch_blanking;
        }
    }

    /// The refresh the driver library works out from the clock asked for,
    /// Hz (0 before init; at most 255): status `refresh_hz`. Not the real
    /// rate on the ESP32, whose clock is not the one asked for (8 runs at
    /// 10 MHz, 16 and 20 at 20 MHz): the default's 100 is really 125 Hz.
    /// [`refresh_us`] is the measured one.
    pub fn refresh_rate(&self) -> u8 {
        // SAFETY: reads one `int` out of the driver instance.
        unsafe { hub75::hub75_refresh_rate() }
    }
}

/// Push the pixels `map` marks from `bytes` (packed RGB888, a whole
/// canvas) into the panel's DMA buffer, tinted by `look`, row pair by row
/// pair in ascending order (rows y and y + 16 share every DMA word): a
/// pair dirty end to end through `hub75_draw_row_pair`, anything else as
/// spans. Returns the pixels pushed and the µs spent waiting for the scan.
/// With [`Look::Colour`] the shim reads
/// `bytes` directly; otherwise the pixels go through two staging rows on
/// the stack.
///
/// With the scan readable, the position before and after each pair is
/// read and the blit judged (`counters`: did it leave a seam). With
/// `sync.on` and a `budget` (counted from `start`, the clock when the
/// blit began), each pair waits for the [`Pacer`] (the scan to leave its
/// slot before the target refresh), unless the waits would run past the
/// budget's `fit_us`.
fn push(
    bytes: &[u8],
    map: &DirtyMap,
    look: Look,
    sync: &mut ScanSync,
    budget: Budget,
    start: u32,
) -> (u32, u32) {
    debug_assert_eq!(bytes.len(), WIDTH * HEIGHT * 3);
    let rows = map.row_mask();
    if rows == 0 {
        return (0, 0);
    }
    const HALF: usize = HEIGHT / 2;
    let (top_rows, bottom_rows) = (rows & 0xFFFF, rows >> HALF);
    let pairs = top_rows | bottom_rows;
    let tinted = look != Look::Colour;
    let scan = sync.row_us > 0;
    // What is left of the budget now (a glow step may have spent some).
    let spent = now_us().wrapping_sub(start);
    // A Formula's frame the racer sent here (the scan would have overtaken
    // it): whole, as raced frames that slow are, its refresh noted; and
    // never written unpaced for want of time: waiting up to two refreshes
    // more for the scan makes it (and the next frame) late, a lower frame
    // rate, never a seam (the spare at 250 Hz: 1-2 gave up a minute).
    let formula_whole = beam::take_blit_whole();
    let fit_us = budget.fit_us().saturating_sub(spent);
    let fit_us = opendmd_core::scan::blit_fit_us(fit_us, formula_whole, sync.row_us);
    let plan = if !(scan && sync.on && budget.sync) {
        None
    } else if fit_us > 0 {
        pace_plan(pairs, tinted, sync.row_us, fit_us)
    } else {
        // A frame with no time left at all: not in budget either.
        counters::GAVE_UP.fetch_add(1, Relaxed);
        None
    };
    let pacer = plan.map(|(p, _)| p);
    if let (true, Some(p)) = (formula_whole, &pacer) {
        beam::shown(p.shown_at());
    }
    // Split: the top half now (for refresh T), the bottom half paced to
    // T + 1 — if that still ends inside the budget.
    let bottom = pacer
        .filter(|_| sync.split && bottom_rows != 0 && !formula_whole)
        .and_then(|top| {
            let next = top.next();
            let last = 31 - bottom_rows.leading_zeros() as usize;
            let ends = next.free_at(last).wrapping_sub(now_us());
            let fits = ends < fit_us.saturating_sub(Pacing::new(sync.row_us).blit_write_us(false));
            if !fits {
                counters::UNSPLIT.fetch_add(1, Relaxed);
            }
            fits.then_some(next)
        });
    let mut judge = pacer.map_or(Judge::new(sync.row_us), |p| Judge::with_clock(p.clock()));
    let mut waited = 0; #[cfg(esp32s3)] { waited += crate::s3panel::wait_back(); } // (the last flip's switch; on this line: s3panel.rs)
    let mut pushed = 0;
    // The first pass: every dirty pair, or only the top rows when split.
    let first = if bottom.is_some() { top_rows } else { pairs };
    let first_last = 31usize.saturating_sub(first.leading_zeros() as usize);
    for p in (0..HALF).filter(|p| first & (1 << p) != 0) {
        if let Some(pacer) = &pacer {
            waited += pace(pacer, p, p == first_last);
        }
        let before = if scan { read_scan() } else { None };
        pushed += if bottom.is_some() {
            write_row(bytes, map, p, look)
        } else {
            write_pair(bytes, map, p, look)
        };
        if let (Some(before), Some(after)) = (before, scan.then(read_scan).flatten()) {
            judge.pair(p, before, after);
        }
    }
    let mut torn = judge.straddled;
    let mut in_pair = judge.in_pair;
    // The second pass: the bottom rows, a refresh after the top's.
    if let Some(next) = bottom {
        let t = now_us();
        let first_bottom = bottom_rows.trailing_zeros() as usize;
        let last = 31 - bottom_rows.leading_zeros() as usize;
        let lead = next.free_at(last).wrapping_sub(Pacing::new(sync.row_us).split_lead_us());
        let from = if lead.wrapping_sub(next.free_at(first_bottom)) < u32::MAX / 2 {
            lead
        } else {
            next.free_at(first_bottom)
        };
        let asleep = from.wrapping_sub(now_us());
        if (1000..u32::MAX / 2).contains(&asleep) {
            // SAFETY: a FreeRTOS delay of the calling task (1 ms ticks).
            unsafe { esp_idf_sys::vTaskDelay(asleep / 1000) };
        }
        let mut second = Judge::with_clock(next.clock());
        for p in (0..HALF).filter(|p| bottom_rows & (1 << p) != 0) {
            pace(&next, p, p == last);
            let before = read_scan();
            pushed += write_row(bytes, map, p + HALF, look);
            if let (Some(before), Some(after)) = (before, read_scan()) {
                second.pair(p, before, after);
            }
        }
        waited += now_us().wrapping_sub(t);
        let top_refresh = judge.refresh().unwrap_or(next.target() - 1);
        let ok = !second.straddled && second.refresh() == Some(top_refresh + 1);
        torn |= second.straddled;
        in_pair |= second.in_pair;
        counters::SPLIT.fetch_add(1, Relaxed);
        counters::SPLIT_OK.fetch_add(u32::from(ok && !torn), Relaxed);
    }
    // (Nothing read, e.g. after `hub75_blank`: nothing to count.)
    if scan && (judge.refresh().is_some() || torn) {
        counters::BLITS.fetch_add(1, Relaxed);
        counters::TORN.fetch_add(u32::from(torn), Relaxed);
        counters::IN_PAIR.fetch_add(u32::from(in_pair), Relaxed);
        if waited > 0 {
            counters::WAITED.fetch_add(1, Relaxed);
            counters::WAIT_US.fetch_add(waited, Relaxed);
            counters::WAIT_MAX_US.fetch_max(waited, Relaxed);
        }
    }
    // SAFETY: no arguments; a no-op when single-buffered.
    unsafe { hub75::hub75_flip() };
    #[cfg(feature = "probe")]
    crate::state::PIXELS_PUSHED.fetch_add(pushed, Relaxed);
    (pushed, waited)
}

/// The dirty pixels of row `y` alone (its half of the pair's DMA words),
/// as spans, tinted. Returns the pixels pushed. In IRAM with the rest of a
/// raced pair's write ([`write_pair`], `beam::pair`, the shim's writers):
/// written between rendering rows, whose flash code evicted it from the
/// flash cache in some builds (psi-perf 2026-11-02: the same pixels cost
/// 0.4 ms a frame on main, 1.2 ms on the branch). A tinted look's rows
/// stay in flash ([`write_row_tinted`]).
#[link_section = ".iram1.opendmd_pair"]
fn write_row(bytes: &[u8], map: &DirtyMap, y: usize, look: Look) -> u32 {
    if map.row_mask() & (1 << y) == 0 {
        return 0;
    }
    if look != Look::Colour {
        return write_row_tinted(bytes, map, y, look);
    }
    let row = &bytes[y * WIDTH * 3..(y + 1) * WIDTH * 3];
    let mut pushed = 0;
    for (x0, x1) in map.row_spans(y) {
        // SAFETY: `row` is one full row (WIDTH * 3 bytes) and x0 < x1 <=
        // WIDTH, so the shim reads only inside it; it only reads. y < HEIGHT.
        unsafe { hub75::hub75_draw_span(row.as_ptr(), y as u16, x0 as u16, x1 as u16) };
        pushed += (x1 - x0) as u32;
    }
    pushed
}

/// [`write_row`] for a tinted look: each span tinted first.
#[inline(never)]
fn write_row_tinted(bytes: &[u8], map: &DirtyMap, y: usize, look: Look) -> u32 {
    let row = &bytes[y * WIDTH * 3..(y + 1) * WIDTH * 3];
    let mut a: Row = [0; WIDTH * 3];
    let mut pushed = 0;
    for (x0, x1) in map.row_spans(y) {
        tint_into(&mut a, row, x0, x1, look);
        // SAFETY: as `write_row`'s.
        unsafe { hub75::hub75_draw_span(a.as_ptr(), y as u16, x0 as u16, x1 as u16) };
        pushed += (x1 - x0) as u32;
    }
    pushed
}

/// Row pair `p` (rows p and p + 16): through `hub75_draw_row_pair` when
/// both are dirty end to end (one pass over the shared words), else each
/// row's spans. Returns the pixels pushed. In IRAM ([`write_row`]).
#[link_section = ".iram1.opendmd_pair"]
fn write_pair(bytes: &[u8], map: &DirtyMap, p: usize, look: Look) -> u32 {
    const HALF: usize = HEIGHT / 2;
    if !(map.row_full(p) && map.row_full(p + HALF)) {
        return write_row(bytes, map, p, look) + write_row(bytes, map, p + HALF, look);
    }
    if look != Look::Colour {
        return write_pair_tinted(bytes, p, look);
    }
    let row_of = |y: usize| &bytes[y * WIDTH * 3..(y + 1) * WIDTH * 3];
    // SAFETY: two full rows (WIDTH * 3 bytes each), p < HEIGHT / 2; read
    // only.
    unsafe { hub75::hub75_draw_row_pair(row_of(p).as_ptr(), row_of(p + HALF).as_ptr(), p as u16) };
    2 * WIDTH as u32
}

/// [`write_pair`]'s whole pair for a tinted look.
#[inline(never)]
fn write_pair_tinted(bytes: &[u8], p: usize, look: Look) -> u32 {
    const HALF: usize = HEIGHT / 2;
    let row_of = |y: usize| &bytes[y * WIDTH * 3..(y + 1) * WIDTH * 3];
    let (mut a, mut b): (Row, Row) = ([0; WIDTH * 3], [0; WIDTH * 3]);
    tint_into(&mut a, row_of(p), 0, WIDTH, look);
    tint_into(&mut b, row_of(p + HALF), 0, WIDTH, look);
    // SAFETY: as `write_pair`'s.
    unsafe { hub75::hub75_draw_row_pair(a.as_ptr(), b.as_ptr(), p as u16) };
    2 * WIDTH as u32
}

/// A formula look's frame streamed to the panel (`FormulaLook::apply_to`,
/// [`Panel::stream`]): each pair written as soon as it is drawn, paced as a
/// blit's pairs are — the plan made at the first pair for the frame's
/// pairs, each pair's write allowed its drawing too, so all of them are
/// first shown by one refresh (no seam) — and counted as a blit
/// (`scan.blits`, `torn`, waits). Without the scan, or past the budget,
/// written at once.
#[cfg_attr(not(feature = "psi"), allow(dead_code))]
pub struct Stream<'a> {
    panel: &'a mut Panel,
    budget: Budget,
    /// When the frame began (µs clock): the budget counts from here.
    start: u32,
    pacer: Option<Pacer>,
    /// The frame's last pair (its wait may spin longer).
    last: usize,
    judge: Judge,
    /// µs waited for the scan this frame, pixels written.
    waited: u32,
    pushed: u32,
    /// When the last pair's write ended (or the frame began), µs clock;
    /// the frame's pairs' cost (drawing and write, waits left out) and
    /// how many.
    pair_end: u32,
    cost_us: u32,
    costed: u32,
    late: u32,
    /// The frame's first pair, whether it is of every row, its latest
    /// pair's lateness (µs).
    first: usize,
    whole: bool,
    late_max: u32,
}

#[cfg_attr(not(feature = "psi"), allow(dead_code))]
impl Stream<'_> {
    /// The µs this frame waited for the scan.
    pub fn waited_us(&self) -> u32 {
        self.waited
    }
}

#[cfg(feature = "psi")]
impl opendmd_core::fx_psi::PairOut for Stream<'_> {
    fn begin(&mut self, pairs: u32, pair_us: u32, whole: bool) {
        #[cfg(esp32s3)]
        {
            self.waited += crate::s3panel::wait_back();
        }
        let sync = &self.panel.sync;
        let tinted = self.panel.look != Look::Colour;
        self.pacer = None;
        self.last = 31usize.saturating_sub((pairs & 0xFFFF).leading_zeros() as usize);
        self.first = (pairs & 0xFFFF).trailing_zeros() as usize;
        self.whole = whole;
        self.pair_end = now_us();
        if sync.row_us > 0 && sync.on && self.budget.sync {
            // A pair's allowance: a blit's pair write and the pair's
            // drawing, or what pairs have really cost (drawing, write and
            // their overheads, measured), with an eighth to spare, if
            // more. (The racer's 180 µs write left it short: gif.4.)
            let model = Pacing::new(sync.row_us).blit_write_us(tinted) + pair_us;
            let write_us = model.max(self.panel.pair_cost_us + self.panel.pair_cost_us / 8);
            counters::STREAM_PLANNED_US.store(write_us, Relaxed);
            // What is left of the budget after the frame so far and its
            // last pair's write (the pairs before it are drawn during the
            // waits the plan counts): the next frame stays on time.
            let spent = self.pair_end.wrapping_sub(self.start) + write_us;
            // (A Formula's frame held for the stream, `Budget::held`: two
            // refreshes at least, never unpaced for want of time.)
            let fit = opendmd_core::scan::stream_fit_us(self.budget, spent, sync.row_us);
            // (No reading of the scan: written at once, as a blit then is,
            // and not counted as given up.)
            if let Some(now) = read_scan() {
                // A pair's slot in hand at every deadline: with an
                // allowance under a slot, the pair the plan only just fits
                // is the first, when the scan is about to come round to
                // it, and it alone running over (an interrupt as the
                // refresh ends) wrote it as the scan reached it (gif.5:
                // 0.45% of frames, all inside a pair).
                self.pacer = (fit > 0)
                    .then(|| Pacer::plan_room(sync.row_us, now, pairs, write_us, SYNC_MARGIN_US, sync.row_us, fit))
                    .flatten()
                    .map(|(p, _)| p);
                if let Some(p) = &self.pacer {
                    counters::STREAM_TARGETS[p.target().min(2) as usize].fetch_add(1, Relaxed);
                }
                if self.pacer.is_none() {
                    counters::GAVE_UP.fetch_add(1, Relaxed);
                    counters::STREAM_GAVE_UP.fetch_add(1, Relaxed);
                }
            }
        }
        self.judge = self.pacer.map_or(Judge::new(sync.row_us), |p| Judge::with_clock(p.clock()));
    }

    fn pair(&mut self, p: usize, bytes: &[u8], top: bool, bottom: bool) -> u32 {
        let t = now_us();
        let w = self.pacer.as_ref().map_or(0, |pacer| pace(pacer, p, p == self.last));
        let scan = self.panel.sync.row_us > 0;
        let before = if scan { read_scan() } else { None };
        self.pushed += write_pair_rows(bytes, p, top, bottom, self.panel.look);
        if let (Some(before), Some(after)) = (before, scan.then(read_scan).flatten()) {
            self.judge.pair(p, before, after);
        }
        let end = now_us();
        self.waited += w;
        // What the pair cost: its drawing since the last pair's write and
        // its own write (the wait left out); late past its deadline.
        self.cost_us += end.wrapping_sub(self.pair_end).saturating_sub(w);
        self.costed += 1;
        self.pair_end = end;
        if let Some(pacer) = &self.pacer {
            let over = end.wrapping_sub(pacer.due_at(p)) as i32;
            if over > 0 {
                self.late += 1;
                self.late_max = self.late_max.max(over as u32);
                if p == self.first {
                    counters::STREAM_LATE_FIRST.fetch_add(1, Relaxed);
                }
            }
        }
        // (The wait and the write: the panel's time, not the look's.)
        end.wrapping_sub(t)
    }

    fn end(&mut self) {
        if let Some(mean) = self.cost_us.checked_div(self.costed) {
            // Up at once, down slowly: the allowance must cover the
            // frames that cost the most.
            let m = self.panel.pair_cost_us;
            self.panel.pair_cost_us = if mean >= m { mean } else { m - m / 16 + mean / 16 };
            counters::STREAM_PAIR_US.store(self.panel.pair_cost_us, Relaxed);
            counters::STREAM_PAIR_MAX_US.fetch_max(mean, Relaxed);
        }
        counters::STREAM_FRAMES.fetch_add(1, Relaxed);
        counters::STREAM_TORN.fetch_add(u32::from(self.judge.straddled), Relaxed);
        counters::STREAM_LATE.fetch_add(self.late, Relaxed);
        counters::STREAM_LATE_MAX_US.fetch_max(self.late_max, Relaxed);
        let split = if self.whole { &counters::STREAM_WHOLE } else { &counters::STREAM_PART };
        split[0].fetch_add(1, Relaxed);
        split[1].fetch_add(u32::from(self.judge.straddled), Relaxed);
        split[2].fetch_add(self.late, Relaxed);
        if self.panel.sync.row_us > 0 && (self.judge.refresh().is_some() || self.judge.straddled) {
            counters::BLITS.fetch_add(1, Relaxed);
            counters::TORN.fetch_add(u32::from(self.judge.straddled), Relaxed);
            counters::IN_PAIR.fetch_add(u32::from(self.judge.in_pair), Relaxed);
            if self.waited > 0 {
                counters::WAITED.fetch_add(1, Relaxed);
                counters::WAIT_US.fetch_add(self.waited, Relaxed);
                counters::WAIT_MAX_US.fetch_max(self.waited, Relaxed);
            }
        }
        // SAFETY: no arguments; a no-op when single-buffered.
        unsafe { hub75::hub75_flip() };
        #[cfg(feature = "probe")]
        crate::state::PIXELS_PUSHED.fetch_add(self.pushed, Relaxed);
    }
}

/// A streamed pair's rows ([`Stream`]): `bytes` its top row then its
/// bottom row (`opendmd_core::psi::PAIR_BYTES`), each written whole if
/// asked, tinted for a look. The pixels pushed.
#[cfg_attr(not(feature = "psi"), allow(dead_code))]
fn write_pair_rows(bytes: &[u8], p: usize, top: bool, bottom: bool, look: Look) -> u32 {
    if look != Look::Colour {
        return write_pair_rows_tinted(bytes, p, top, bottom, look);
    }
    write_rows_of(bytes, p, top, bottom)
}

/// [`write_pair_rows`] for a tinted look: both rows tinted first (their
/// staging rows only here, off the untinted path).
#[inline(never)]
#[cfg_attr(not(feature = "psi"), allow(dead_code))]
fn write_pair_rows_tinted(bytes: &[u8], p: usize, top: bool, bottom: bool, look: Look) -> u32 {
    let (a, b) = bytes.split_at(WIDTH * 3);
    let mut t = [0u8; 2 * WIDTH * 3];
    let (ta, tb) = t.split_at_mut(WIDTH * 3);
    let (ta, tb): (&mut Row, &mut Row) = (ta.try_into().unwrap(), tb.try_into().unwrap());
    tint_into(ta, a, 0, WIDTH, look);
    tint_into(tb, b, 0, WIDTH, look);
    write_rows_of(&t, p, top, bottom)
}

/// The pair's two rows (`bytes`, ready to go) written: both at once, or
/// each asked whole. The pixels pushed.
#[cfg_attr(not(feature = "psi"), allow(dead_code))]
fn write_rows_of(bytes: &[u8], p: usize, top: bool, bottom: bool) -> u32 {
    const HALF: usize = HEIGHT / 2;
    let (a, b) = bytes.split_at(WIDTH * 3);
    if top && bottom {
        // SAFETY: two full rows (WIDTH * 3 bytes each), p < HEIGHT / 2;
        // read only.
        unsafe { hub75::hub75_draw_row_pair(a.as_ptr(), b.as_ptr(), p as u16) };
        return 2 * WIDTH as u32;
    }
    let mut n = 0;
    for (on, row, y) in [(top, a, p), (bottom, b, p + HALF)] {
        if on {
            // SAFETY: one full row (WIDTH * 3 bytes), 0 < WIDTH; y < HEIGHT.
            unsafe { hub75::hub75_draw_span(row.as_ptr(), y as u16, 0, WIDTH as u16) };
            n += WIDTH as u32;
        }
    }
    n
}

/// The scan position (µs of scan time into the refresh) and the clock, if
/// the shim can read the position.
fn read_scan() -> Option<Reading> {
    // SAFETY: one register read in the shim; no arguments.
    let pos = unsafe { hub75::hub75_scan_pos() };
    (pos != u32::MAX).then(|| Reading { pos, at: now_us() })
}

/// The microsecond clock, wrapping.
fn now_us() -> u32 {
    // SAFETY: no arguments; the timer is up long before the panel.
    unsafe { esp_idf_sys::esp_timer_get_time() as u32 }
}

/// A synchronised push's pacer and how long its waits run
/// ([`Pacer::plan`]), or `None` (counted as not in budget) when they would
/// run past `budget_us`.
#[inline(never)]
fn pace_plan(pairs: u32, tinted: bool, row_us: u32, budget_us: u32) -> Option<(Pacer, u32)> {
    let now = read_scan()?;
    let write_us = Pacing::new(row_us).blit_write_us(tinted);
    let plan = Pacer::plan(row_us, now, pairs, write_us, SYNC_MARGIN_US, budget_us);
    if plan.is_none() {
        counters::GAVE_UP.fetch_add(1, Relaxed);
    }
    plan
}

/// Wait until the pacer lets pair `pair` be written: a tick's sleep at a
/// time while the wait is over [`SYNC_SLEEP_US`] (for `last`, the pass's
/// last pair, only while it is over [`SYNC_SPIN_LAST_US`]), spinning on
/// the scan position otherwise. Returns the µs waited; the spinning goes
/// into `counters::SPIN_US`. Past two refreshes and 5 ms (the scan reading
/// gone wrong) it stops waiting.
#[inline(never)]
fn pace(pacer: &Pacer, pair: usize, last: bool) -> u32 {
    let t = now_us();
    let give_up = 2 * pacer.clock().cycle() + 5_000;
    let sleep_over = if last {
        SYNC_SPIN_LAST_US
    } else {
        SYNC_SLEEP_US
    };
    let mut spin_from = None;
    let mut spun = 0;
    while let Some(now) = read_scan() {
        let wait = pacer.wait(pair, now);
        if wait == 0 || now.at.wrapping_sub(t) > give_up {
            break;
        }
        if wait > sleep_over {
            if let Some(f) = spin_from.take() {
                spun += now.at.wrapping_sub(f);
            }
            // SAFETY: a FreeRTOS delay of the calling task, to the next
            // 1 ms tick (0-1 ms).
            unsafe { esp_idf_sys::vTaskDelay(1) };
        } else {
            spin_from.get_or_insert(now.at);
            core::hint::spin_loop();
        }
    }
    let end = now_us();
    if let Some(f) = spin_from {
        spun += end.wrapping_sub(f);
    }
    if spun > 0 {
        counters::SPIN_US.fetch_add(spun, Relaxed);
    }
    end.wrapping_sub(t)
}

/// Racing the beam (console-lessons §2.6, §8;
/// `opendmd_core::scan::Beam`): `fx_psi`'s hooks. A Formula's frame is
/// drawn in the panel's pair order and each pair written here as soon as
/// it is drawn, after the scan has left its slot in the refresh before the
/// target and before it comes back: no wait for a clear start, no second
/// pass, no stretch, no tear. The main task only (the display loop).
/// (Without Formulas, `psi`, only its counters are read.)
#[cfg_attr(not(feature = "psi"), allow(dead_code))]
mod beam {
    use super::{now_us, read_scan, write_pair, write_row, Look, Relaxed};
    use opendmd_core::canvas::DirtyMap;
    use opendmd_core::racer::{BeamStats, RaceIo, Racer};
    use opendmd_core::scan::Reading;
    use std::cell::UnsafeCell;
    use std::sync::atomic::AtomicU32;

    #[cfg(feature = "psi")]
    const _TOP: () = assert!(opendmd_core::racer::BEAM_TOP == opendmd_core::psi::BEAM_TOP);

    /// The panel as the racer sees it: the scan, the clock, the
    /// scheduler's sleep and the DMA writers, in the look.
    struct Io {
        look: Look,
    }

    impl RaceIo for Io {
        #[inline(always)]
        fn read_scan(&mut self) -> Option<Reading> {
            read_scan()
        }
        #[inline(always)]
        fn now_us(&mut self) -> u32 {
            now_us()
        }
        fn sleep_ticks(&mut self, ticks: u32) {
            // SAFETY: a FreeRTOS delay of the calling task (1 ms ticks).
            unsafe { esp_idf_sys::vTaskDelay(ticks) };
        }
        #[inline(always)]
        fn spin(&mut self) {
            core::hint::spin_loop();
        }
        #[inline(always)]
        fn write_pair(&mut self, bytes: &[u8], dirty: &DirtyMap, p: usize) {
            write_pair(bytes, dirty, p, self.look);
        }
        #[inline(always)]
        fn write_row(&mut self, bytes: &[u8], dirty: &DirtyMap, y: usize) {
            write_row(bytes, dirty, y, self.look);
        }
    }

    struct State {
        racer: Racer,
        look: Look,
    }

    /// The main task's alone (the display loop calls every function here
    /// but [`json`], which reads only the atomics): no lock a pair.
    struct Cell(UnsafeCell<State>);
    // SAFETY: only the main task touches the state (see above).
    unsafe impl Sync for Cell {}

    /// Since boot (`/api/status` `scan.beam`, [`json`]).
    static STATS: BeamStats = BeamStats::new();
    static STATE: Cell = Cell(UnsafeCell::new(State { racer: Racer::new(&STATS), look: Look::Colour }));

    /// The state and the panel. Main task only, and no two of these alive
    /// at once (each function here takes it once and calls nothing that
    /// takes it).
    #[inline(always)]
    fn state() -> (&'static mut Racer, Io) {
        // SAFETY: as above.
        let st = unsafe { &mut *STATE.0.get() };
        (&mut st.racer, Io { look: st.look })
    }

    pub(super) fn set(row_us: u32, look: Look) {
        // SAFETY: as in `state`.
        let st = unsafe { &mut *STATE.0.get() };
        st.look = look;
        st.racer.set(row_us, look != Look::Colour);
    }

    pub(super) fn set_look(look: Look) {
        // SAFETY: as in `state`.
        let st = unsafe { &mut *STATE.0.get() };
        st.look = look;
        st.racer.set_tinted(look != Look::Colour);
    }

    /// `panel_split` for raced frames (what still waits goes up with the
    /// next frame, whole, when it is turned off).
    pub(super) fn set_split(on: bool) {
        state().0.set_split(on);
    }

    /// Bottom rows still waiting given back to `dirty` (the next blit
    /// writes them): `now`, or once their next frame is two refreshes
    /// overdue. True if any were.
    pub(super) fn flush_into(dirty: &mut DirtyMap, now: bool) -> bool {
        let (r, mut io) = state();
        r.flush_into(&mut io, dirty, now)
    }

    /// `scan.beam` (docs/api.md).
    pub(super) fn json() -> String {
        STATS.json()
    }

    /// The time from the loop's wake to a raced frame's start (µs): raced
    /// starts timed, µs in all (wrapping), the longest, and those over
    /// their running mean by more than [`PRE_SPIKE_US`] (a stretch: what
    /// makes a start late when the wake was on time).
    pub(super) static PRE_N: AtomicU32 = AtomicU32::new(0);
    pub(super) static PRE_SUM: AtomicU32 = AtomicU32::new(0);
    pub(super) static PRE_MAX: AtomicU32 = AtomicU32::new(0);
    pub(super) static PRE_SPIKES: AtomicU32 = AtomicU32::new(0);
    static PRE_MEAN: AtomicU32 = AtomicU32::new(0);
    /// A stretch: this much over the running mean.
    pub(super) const PRE_SPIKE_US: u32 = 300;

    /// The display loop's tick began (µs clock): `start` splits the time
    /// before a raced frame's rows at it (a psi-probe build's: the split
    /// costs a once-a-frame path the light Formulas feel).
    #[cfg(feature = "psi-probe")]
    pub(super) static TICK_AT: AtomicU32 = AtomicU32::new(0);
    /// A part of that time: running mean (µs, 1/16) and spikes (over the
    /// mean by more than [`PRE_SPIKE_US`]).
    #[cfg(feature = "psi-probe")]
    pub(super) struct Part {
        pub(super) mean: AtomicU32,
        pub(super) spikes: AtomicU32,
    }
    #[cfg(feature = "psi-probe")]
    pub(super) static PRE_LOOP: Part = Part { mean: AtomicU32::new(0), spikes: AtomicU32::new(0) };
    #[cfg(feature = "psi-probe")]
    pub(super) static PRE_FRAME: Part = Part { mean: AtomicU32::new(0), spikes: AtomicU32::new(0) };

    #[cfg(feature = "psi-probe")]
    fn note_part(p: &Part, us: u32) {
        let mean = p.mean.load(Relaxed);
        if mean > 0 && us > mean + PRE_SPIKE_US {
            p.spikes.fetch_add(1, Relaxed);
        }
        p.mean.store(if mean == 0 { us } else { mean - mean / 16 + us / 16 }, Relaxed);
    }

    /// One more start `pre` µs after its wake; the running mean.
    fn note_pre(pre: u32) -> u32 {
        let mean = PRE_MEAN.load(Relaxed);
        if mean > 0 && pre > mean + PRE_SPIKE_US {
            PRE_SPIKES.fetch_add(1, Relaxed);
        }
        let mean = if mean == 0 { pre } else { mean - mean / 16 + pre / 16 };
        PRE_MEAN.store(mean, Relaxed);
        PRE_N.fetch_add(1, Relaxed);
        PRE_SUM.fetch_add(pre, Relaxed);
        PRE_MAX.fetch_max(pre, Relaxed);
        mean
    }

    /// `fx_psi::BeamHooks::begin`: can this frame be raced (the scan read)?
    pub(super) fn begin() -> Option<u32> {
        let (r, mut io) = state();
        r.begin(&mut io)
    }

    /// `fx_psi::BeamHooks::start`: the rows start (the frame's steps and
    /// draw stage done): the race planned from here, so a heavy draw stage
    /// (Starfield's 192 lines) is not the first pair's time.
    pub(super) fn start(est_us: u32, frames: u32) -> bool {
        // From the loop's wake to here: its work before the tick, the
        // tick, the frame's steps and draw stage (what moves the start;
        // the next frame's too, which the second pass must leave room for).
        let now = now_us();
        let woke = crate::wake::woke_at_us();
        let pre = now.wrapping_sub(woke);
        let mean = if pre < 1_000_000 { note_pre(pre) } else { PRE_MEAN.load(Relaxed) };
        // Which part a spike is in: the loop's own work before the tick,
        // or the tick to the rows (the engine, the frame's steps, the draw
        // stage).
        #[cfg(feature = "psi-probe")]
        {
            let loop_us = TICK_AT.load(Relaxed).wrapping_sub(woke);
            if loop_us < pre {
                note_part(&PRE_LOOP, loop_us);
                note_part(&PRE_FRAME, pre - loop_us);
            }
        }
        let (r, mut io) = state();
        r.start(&mut io, est_us, frames, mean)
    }

    /// `fx_psi::BeamHooks::pair` (`opendmd_core::racer::Racer::pair`,
    /// inlined): one scan reading before (is its window open?) and one
    /// after (did the write end inside it?). In IRAM with the writers it
    /// calls (`write_pair`) and the split's bookkeeping (`SplitRace`).
    #[link_section = ".iram1.opendmd_pair"]
    pub(super) fn pair(p: usize, bytes: &[u8], dirty: &mut DirtyMap) {
        let (r, mut io) = state();
        r.pair(&mut io, p, bytes, dirty);
    }

    /// `fx_psi::BeamHooks::pair_lags` (`Racer::pair_lags`): [`pair`] for a
    /// frame whose rows may be slower than the scan, its pairs' lags noted.
    /// In flash: IRAM has no room for a second copy, and such frames come
    /// at a fast refresh only (`Racer::start`); `pair` stays the code it
    /// was before fast refresh.
    #[inline(never)]
    pub(super) fn pair_lags(p: usize, bytes: &[u8], dirty: &mut DirtyMap) {
        let (r, mut io) = state();
        r.pair_lags(&mut io, p, bytes, dirty);
    }

    /// The second pass's bursts due now ([`Racer::pass_step`]); µs to the
    /// next (`None`: no pass, or done).
    pub(super) fn pass_step(bytes: &[u8], dirty: &mut DirtyMap) -> Option<u32> {
        let (r, mut io) = state();
        r.pass_step(&mut io, bytes, dirty)
    }

    /// Bottom rows wait (for the next frame or the pass).
    pub(super) fn waiting() -> bool {
        state().0.waiting_any()
    }

    pub(super) fn pass_overran() {
        state().0.pass_overran();
    }

    pub(super) fn set_behind(us: u32) {
        state().0.set_behind(us);
    }

    /// The next `n` raced frames whole ([`Racer::whole_next`]).
    pub(super) fn whole_next(n: u32) {
        state().0.whole_next(n);
    }

    /// `fx_psi::BeamHooks::fits`: can a frame of `est_us` be raced
    /// ([`Racer::fits`]; else it goes through the paced blit, held on the
    /// refresh grid).
    pub(super) fn fits(est_us: u32, fresh: bool) -> bool {
        let fits = state().0.fits(est_us, fresh);
        if !fits {
            BLIT_ASKED_AT.store(now_us(), Relaxed);
        }
        fits
    }

    /// When the racer last sent a Formula's frame to the blit (µs clock):
    /// its push comes right after the frame's draw, so a mark older than
    /// [`BLIT_MARK_US`] is a frame that never reached the panel (its
    /// Formula stopped, nothing changed) and is not the next blit's.
    static BLIT_ASKED_AT: AtomicU32 = AtomicU32::new(0);
    const BLIT_MARK_US: u32 = 100_000;

    /// `fx_psi::BeamHooks::scan_pos`: the scan's position in its refresh.
    pub(super) fn scan_pos() -> Option<u32> {
        read_scan().map(|r| r.pos)
    }

    /// This blit is a Formula's frame the racer sent through it
    /// ([`Racer::take_blit_whole`]): whole, its refresh noted. Once.
    pub(super) fn take_blit_whole() -> bool {
        state().0.take_blit_whole() && now_us().wrapping_sub(BLIT_ASKED_AT.load(Relaxed)) < BLIT_MARK_US
    }

    /// A blitted Formula frame is first shown by the refresh starting at
    /// `at` ([`Racer::shown`]).
    pub(super) fn shown(at: u32) {
        state().0.shown(at);
    }

    /// `fx_psi::BeamHooks::end`: the frame drawn (its second pass, if any,
    /// runs between frames: [`pass_step`]).
    pub(super) fn end(bytes: &[u8], dirty: &mut DirtyMap) -> (i32, u32, bool, bool) {
        let (r, mut io) = state();
        r.end(&mut io, bytes, dirty)
    }
}

/// The panel's DMA rows (lo, hi, bytes, count) and descriptors (lo, hi):
/// where they are, for `membank` (0s before the panel is up).
pub fn dma_span() -> (u32, u32, u32, u32, u32, u32) {
    let (mut lo, mut hi, mut bytes, mut n, mut dlo, mut dhi) = (0, 0, 0, 0, 0, 0);
    // SAFETY: plain out-parameters; the shim answers 0s without a panel.
    unsafe { hub75::hub75_dma_span(&mut lo, &mut hi, &mut bytes, &mut n, &mut dlo, &mut dhi) };
    (lo, hi, bytes, n, dlo, dhi)
}
