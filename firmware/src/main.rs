//! OpenDMD firmware — phase 3a: a networked player.
//!
//! Boot -> HUB75 panel up -> settings from NVS -> the boot task (`boot.rs`,
//! CPU0: the microSD and a seekable index over the manifest, the HTTP server,
//! the web app, then the network worker) while this task plays the start-up
//! show (`show.rs`) -> the handover -> run `opendmd_core::engine::Engine`,
//! pushing every frame to two chained 64x32 HUB75 P4 panels (128x32) over the
//! mrcodetastic DMA driver.
//!
//! Neither the manifest nor its index is held in RAM. One streaming pass over
//! the card's 450 KB / 10,162-line `filelist.txt` writes a `u32` byte offset
//! per matching line to `filelist.txt.idx` beside it (~40 KB unfiltered), and
//! `IndexedCatalog` seeks into both files for one `Entry` at a time, only when
//! the engine is about to open the next GIF. At boot a current `.idx` is simply
//! reopened; see [`open_catalog`].
//!
//! # Threads and cores
//!
//! | task | core | what it does |
//! |---|---|---|
//! | main | CPU1 | panel, engine, this loop, the start-up show and the status card. Never touches WiFi or a socket; the card only after the handover. |
//! | `boot` | CPU0 | until the handover: the card's mounts and the playlist index, the httpd, the web app, then the network worker |
//! | `net-worker` | CPU0 | WiFi (connect, reconnect, AP fallback), mDNS, starts the httpd |
//! | `httpd` | CPU0 | every HTTP handler; the only task allowed to block |
//! | (net-worker) | CPU0 | also Follow RePlayOS's polls and context index builds (`follow.rs`) |
//! | `dns-server` | any | captive-portal DNS, AP mode only |
//!
//! The panel is initialised here, on CPU1, so the I2S-DMA interrupt is
//! installed on CPU1 and never competes with WiFi's on CPU0. The two sides meet
//! only through [`state::Status`] (published here, read there) and
//! [`state::Command`] (sent there, applied here, between frames).
//!
//! # The numbers this phase is judged on
//!
//! The heartbeat and `/api/status` both carry the frame-deadline miss count,
//! the worst lateness seen, and the sampled heap floor. If serving files costs
//! the panel anything, those are where it shows.

// Size, not speed, for code no frame runs (`#[optimize(size)]`: the
// network worker, the HTTP status, boot, config; console-c).
#![feature(optimize_attribute)]
#![feature(alloc_error_hook)]
mod ahead;
mod arena;
mod boot;
mod cache;
mod cache_builder;
mod cardspeed;
mod chan;
mod clock;
mod config;
#[cfg(feature = "connect")]
mod connect;
mod diag;
mod dns_server;
mod events;
mod fatidx;
#[cfg(feature = "rtc-heap")]
mod rtcheap;
mod task;
mod uclock;
mod files;
mod follow;
mod formula_look;
mod formulas;
mod gif_formulas;
mod frametime;
mod heapmap;
mod http;
mod httpd;
mod improv;
mod inputs;
mod logring;
mod misslog;
mod membank;
mod net_worker;
mod netstat;
mod nvs_config;
mod ota;
mod pace;
mod readahead;
mod panel;
mod probe;
#[cfg(feature = "psi-probe")]
mod psi_probe;
#[cfg(feature = "paint-probe")]
mod paint_probe;
#[cfg(feature = "psi")]
mod psi_stack;
#[cfg(feature = "psi")]
mod card_formulas;
mod restarts;
mod resume;
#[cfg(esp32s3)]
mod s3mem;
mod sched;
mod sd;
#[cfg(feature = "nocard-test")]
mod nocard_test;
#[cfg(feature = "emu-oom-test")]
mod oom_test;
#[cfg(feature = "emu-wifi-soak")]
mod wifi_soak;
#[cfg(feature = "wifi-outage-test")]
mod outage_test;
mod settings_card;
mod sdhealth;
mod show;
mod state;
mod stream;
mod wifi;
mod wake;
mod www;

use crate::chan as mpsc;
use anyhow::{Context, Result};
use esp_idf_hal::gpio::{AnyIOPin, AnyOutputPin, Pin};
use esp_idf_hal::peripherals::Peripherals;
use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use opendmd_core::canvas::Canvas;
use opendmd_core::engine::{Catalog, DwellPolicy, Engine, FileCatalog, TickOutcome};
use opendmd_core::filter::Filter;
use opendmd_core::index::{write_index_with_overrides, IndexHeader, IndexedCatalog};
use opendmd_core::overrides::{self, OverrideSet, Overrides, NO_META};
use opendmd_core::scan::Budget;
use opendmd_core::schedule::{self, Decision, Schedule, SunNow};
use opendmd_core::sky::Place;
use opendmd_core::scheduler::{Mode, Scheduler};
use std::fs::File;
use std::io::{BufReader, Seek, SeekFrom};
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU8, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use crate::http::{Ctx, NetCommand};
use crate::nvs_config::{Config, Settings};
use crate::panel::{Panel, PanelConfig};
use opendmd_core::look::{GlowLevel, Look};
use opendmd_core::panel_test::{self, PanelTest};
use opendmd_core::panel_timing::{self, Effects, PanelOp, PanelTiming, Tuner};
use opendmd_core::restarts::Reason;
use crate::sd::{SdBus, SdCard, SdSource};
use crate::show::{Screen, CARD_FAILING};
use crate::state::{
    free_heap, largest_free_block, Applied, Command, IndexSource, PlayError, Status,
};

/// True until the network worker is spawned: the heap is still whole, so the
/// in-RAM fallback index may simply be attempted (it always fitted at boot).
/// After that it is only attempted if the block it needs is really there.
static HEAP_FRESH: AtomicBool = AtomicBool::new(true);
/// Set by [`rebuild`] when the only way to get a playlist is a reboot (see
/// [`NeedsFreshHeap`]), and by [`panel_effects`] to undo a panel-timing boot
/// trial; acted on by the main loop *after* it has answered the command that
/// caused it, so the HTTP caller gets its reply first. Holds the restart's
/// [`Reason`] (its `u8`), 0 for none.
static REBOOT_PENDING: AtomicU8 = AtomicU8::new(0);

/// Ask for a restart after the pending replies, for `why`.
fn reboot_later(why: Reason) {
    REBOOT_PENDING.store(why as u8, Ordering::Relaxed);
}

/// The restart [`reboot_later`] asked for, if any.
fn reboot_pending() -> Option<Reason> {
    Reason::from_u8(REBOOT_PENDING.load(Ordering::Relaxed))
}
/// A frame has been blitted since boot: an engine built from now on (a
/// playlist change) transitions in from the picture on the panel rather than
/// cutting in. The first engine at boot has nothing to transition from.
static FRAME_SHOWN: AtomicBool = AtomicBool::new(false);
/// The boot task has handed the card over (`boot.rs`): until then the main
/// task does not touch the card at all — every rebuild, set check and
/// manifest install answers [`CARD_NOT_READY`], as they did with no card.
pub static CARD_READY: AtomicBool = AtomicBool::new(false);
pub(crate) const CARD_NOT_READY: &str = "the card is not ready";
/// How a build that matched nothing ends its error (`finish_build`).
const NO_ENTRIES: &str = "matched no entries";
/// Transitions refused by [`transition_gate`] for the heap since boot
/// (heartbeat, `/api/status` `heap.transitions_cut`).
static TRANSITIONS_CUT: AtomicU32 = AtomicU32::new(0);
/// Transitions it cut for an upload instead (`heap.transitions_cut_upload`).
static TRANSITIONS_CUT_UPLOAD: AtomicU32 = AtomicU32::new(0);
/// Transitions cut because a formula look was held while several downloads
/// ran at once (`heap.transitions_cut_look`).
static TRANSITIONS_CUT_LOOK: AtomicU32 = AtomicU32::new(0);

/// Safe start: from boot until [`config::SAFE_START`] has passed — counted
/// from the later of boot and the network first coming up (`state::NET_UP`)
/// — the panel's ceiling is `min(max_brightness, BRIGHTNESS_SAFE_MAX)`, so a
/// saved brightness that browns the supply out (or freezes the chip) cannot
/// make a device unreachable: after any reset it is up and answering at a
/// safe level for that long, and a `PUT /api/config` can lower it. Then the
/// saved `max_brightness` applies. Times are uptime (`epoch`, like
/// `uptime_secs`); the deadline is published in `state::SAFE_START_UNTIL`.
struct SafeStart {
    /// When the ceiling lifts; `None` once it has.
    until: Option<Duration>,
    /// The network's arrival has been counted.
    net_seen: bool,
}

impl SafeStart {
    fn new(settings: &Settings) -> Self {
        let until = config::SAFE_START;
        state::SAFE_START_UNTIL.store(until.as_secs() as u32, Ordering::Relaxed);
        log::info!(
            "safe start: brightness held at {} until {} s (saved brightness {}, max {})",
            settings
                .brightness
                .min(settings.max_brightness)
                .min(config::BRIGHTNESS_SAFE_MAX),
            until.as_secs(),
            settings.brightness,
            settings.max_brightness,
        );
        SafeStart {
            until: Some(until),
            net_seen: false,
        }
    }

    /// The panel's ceiling for a saved `max_brightness` right now.
    fn ceiling(&self, max: u8) -> u8 {
        if self.until.is_some() {
            max.min(config::BRIGHTNESS_SAFE_MAX)
        } else {
            max
        }
    }

    /// Called every loop iteration with the uptime; true exactly once, when
    /// safe start has just ended (the caller lifts the ceiling).
    fn poll(&mut self, now: Duration) -> bool {
        let Some(until) = self.until else {
            return false;
        };
        if !self.net_seen && state::NET_UP.load(Ordering::Relaxed) {
            self.net_seen = true;
            let later = now + config::SAFE_START;
            if later > until {
                self.until = Some(later);
                let secs = later.as_secs_f32().ceil() as u32;
                state::SAFE_START_UNTIL.store(secs, Ordering::Relaxed);
                log::info!(
                    "safe start: network up at {:.1} s, held until {secs} s",
                    now.as_secs_f32()
                );
                return false;
            }
        }
        if now < until {
            return false;
        }
        self.until = None;
        state::SAFE_START_UNTIL.store(0, Ordering::Relaxed);
        true
    }
}

/// Whether a transition may take its buffers now: `need` is its 24 KB plus
/// what the new file's decoder has still to allocate (a GIF's LZW state);
/// the heap must keep [`config::TRANSITION_HEAP_RESERVE`] after both, and a
/// 16 KB block (the LZW's largest piece) must exist. No dissolve while an
/// upload (a LAN one, a Connect send) is in hand or was in the last
/// [`config::UPLOAD_QUIET_S`] (never for a download). Called on the
/// main task inside the tick; counts refusals, for the heap and for uploads
/// apart.
fn transition_gate(need: usize) -> bool {
    // A formula look held is not given back during a transition: keep more
    // room instead (the dissolve is cut, not the look).
    let look = if formula_look::HELD.load(Ordering::Relaxed) {
        config::LOOK_TRANSITION_MARGIN
    } else {
        0
    };
    // An upload in hand or just before (uploads come in runs; noted by
    // `stream::receive_file` and Connect sends, never a download: the web
    // app's thumbnails and previews are card reads on the stream task, and
    // browsing the library cut dissolves when any stream job counted): the
    // next upload's peak may come at any moment
    // (the WiFi driver's receive buffers, a refused one's frames, a status
    // reply beside it), and a dissolve's 24 KB under it took the heap under
    // 20 KB in the emulator's simultaneous-upload bursts (every low there
    // had a dissolve running), the more often with a switch a second. The
    // dissolve is cut instead: a margin would not do, the heap is high
    // at the switch (~60 KB) and the peak comes in the 400 ms after it.
    // (Not a fallback's ask for the `gif` crate's decoder, which the file
    // cannot play without: its own heap rule stands. Told apart by its
    // size, which no transition asks: see the assertion below.)
    let fallback = need == opendmd_core::player::GIF_CRATE_BYTES;
    if !fallback && crate::stream::uploads_within(config::UPLOAD_QUIET_S) {
        TRANSITIONS_CUT_UPLOAD.fetch_add(1, Ordering::Relaxed);
        return false;
    }
    // A formula look held and several downloads at once: the look rides
    // out a dip (`opendmd_core::heap_hold`) and is not given back during a
    // dissolve, so the dissolve is cut (the emulator's look lane: three
    // downloads beside a dissolve and a held look took the heap to 4.9 KB).
    // Without a look, or one file at a time, dissolves run as ever.
    if !fallback && look > 0 && crate::stream::several_at_once() {
        TRANSITIONS_CUT_LOOK.fetch_add(1, Ordering::Relaxed);
        return false;
    }
    let ok = free_heap() as usize >= need + config::TRANSITION_HEAP_RESERVE + look
        && largest_free_block() >= 16 * 1024;
    if !ok {
        TRANSITIONS_CUT.fetch_add(1, Ordering::Relaxed);
    }
    ok
}

// A transition asks the gate for its buffers, plus a GIF's first frame for
// a file the `gif` crate opens directly; a fallback for the crate's decoder
// alone. `transition_gate` tells them apart by size.
const _: () = {
    use opendmd_core::compositor::{BUFFER_BYTES, GIF_FIRST_FRAME_BYTES};
    use opendmd_core::player::GIF_CRATE_BYTES;
    assert!(BUFFER_BYTES != GIF_CRATE_BYTES && BUFFER_BYTES + GIF_FIRST_FRAME_BYTES != GIF_CRATE_BYTES);
};

/// Transitions cut for an upload since boot.
pub(crate) fn transitions_cut_upload() -> u32 {
    TRANSITIONS_CUT_UPLOAD.load(Ordering::Relaxed)
}

/// Transitions cut for a formula look held beside several downloads.
pub(crate) fn transitions_cut_look() -> u32 {
    TRANSITIONS_CUT_LOOK.load(Ordering::Relaxed)
}

/// Whether a formula's still cache may take `take` more bytes of the heap
/// (`take` > 0) or keep what it holds (0): see [`config::STILL_KEEP_HEAP`].
/// A refusal to take says why in the log (at most once every 10 s).
#[cfg(feature = "psi")]
pub fn still_gate(take: usize) -> bool {
    static SAID: AtomicU32 = AtomicU32::new(0);
    let look = formula_look::SOURCE.load(Ordering::Relaxed);
    // The card builder mid-file has the heap first (its encoder's peak was
    // sized without the cache): never taken then, and given back when it
    // starts one, as the glow and the copy ahead give way to it.
    let building = cache_builder::holding();
    let free = free_heap() as usize;
    if take == 0 {
        return look == 0 && !building && free >= config::STILL_SHED_HEAP;
    }
    // Not for the start-up show's Formula (`show::FORMULA_SHOWN`).
    if show::FORMULA_SHOWN.load(Ordering::Relaxed) {
        return false;
    }
    let block = largest_free_block();
    let ok = look == 0 && !building && free >= take + config::STILL_KEEP_HEAP && block >= 16 * 1024;
    if !ok {
        let now = (unsafe { esp_idf_sys::esp_timer_get_time() } / 1_000_000) as u32;
        let last = SAID.load(Ordering::Relaxed);
        if last == 0 || now.wrapping_sub(last) >= 10 {
            SAID.store(now | 1, Ordering::Relaxed);
            log::info!(
                "formula: still cache ({take} B) not taken: heap {free} B free (needs {} B), largest block {block} B, look {look}, card builder {}",
                take + config::STILL_KEEP_HEAP,
                if building { "mid-file" } else { "idle" }
            );
        }
    }
    ok
}

/// May a Formula's JIT kernel be built now (`fx_psi::JitGate`): its build
/// takes `take` B of small blocks for a moment, and an infallible one the
/// heap can't give aborts. Room for it and 4 KB besides, and a block of
/// half `take`: its largest are the lowering's step table (4.3 KB for
/// Endless road V2 on the host) and the code as it grows (4,179 B for V2,
/// a growth asking up to twice that: the emulator aborted on it, 4 KB
/// asked of the largest block, 2026-11-05). Else the Formula stays on the
/// VM and asks again a second later.
#[cfg(feature = "psi")]
pub fn jit_gate(take: usize) -> bool {
    let free = free_heap() as usize;
    let ok = free >= take + 4 * 1024 && largest_free_block() >= take / 2;
    if !ok {
        log::info!("formula: JIT kernel not built yet ({take} B): heap {free} B free, largest block {} B", largest_free_block());
    }
    ok
}

/// The card's settings at the handover (`settings_card`): `new` in force,
/// and what differs from the settings it replaces applied the way a
/// settings change is (the brightness under safe start's ceiling, the
/// tint and glow, the sync, the JIT, the time zone, the schedule). Values
/// that match are not touched (no flash, no brightness step). The playlist
/// follows `settings` where the handover builds it; dwell and transition
/// go into the engine built from them.
#[inline(never)]
fn adopt_card_settings(
    settings: &mut Settings,
    new: Box<Settings>,
    panel: &mut Panel,
    safe: &SafeStart,
    sched: &mut Scheduling,
    status: &Mutex<Status>,
) {
    let old = std::mem::replace(settings, *new);
    let s = &*settings;
    if s.brightness != old.brightness || s.max_brightness != old.max_brightness {
        panel.set_max_brightness(safe.ceiling(s.max_brightness));
        if !sched.off() {
            panel.set_brightness(sched.brightness(s));
        }
    }
    if s.panel_sync != old.panel_sync || s.panel_split != old.panel_split {
        panel.set_sync(s.panel_sync, s.panel_split);
    }
    #[cfg(feature = "psi")]
    if s.formula_jit != old.formula_jit {
        opendmd_core::fx_psi::set_jit(s.formula_jit);
    }
    if s.look != old.look || s.glow != old.glow {
        panel.set_display(s.look, s.glow);
        state::GLOW_HELD.store(panel.glow_bytes() > 0, Ordering::Relaxed);
    }
    if s.tz != old.tz || s.tz_name != old.tz_name {
        clock::set_timezone(&s.tz, &s.tz_name);
        status.lock().unwrap().tz_name = tz_label(s);
        sched.dirty = true;
    }
    if s.schedule != old.schedule {
        sched.schedule = sched::parse(s.schedule.as_bytes()).unwrap_or_default();
        sched.sun_end = None;
        sched.dirty = true;
    }
    log::info!("settings: the card's applied (brightness {}, look {}, playlist '{}')", s.brightness, s.look.name(), s.set);
}

/// Whether a settings change only has values for the loop to pick up:
/// nothing to rebuild, open or check (the playlist and what chooses it, the
/// formula look, the time zone, the schedule, the builder's policy). Field
/// by field, borrowed.
fn picks_up(now: &Settings, next: &Settings) -> bool {
    next.set == now.set
        && next.platforms == now.platforms
        && next.shuffle == now.shuffle
        && next.attract == now.attract
        && next.attract_set == now.attract_set
        && next.look_formula == now.look_formula
        && next.boot_formula == now.boot_formula
        && next.tz == now.tz
        && next.tz_name == now.tz_name
        && next.schedule == now.schedule
        && next.auto_prepare == now.auto_prepare
}

/// What [`pick_up`] applies the new values to.
struct Live<'a> {
    nvs: &'a mut Config,
    unsaved: &'a mut bool,
    defer: bool,
    sched: &'a Scheduling,
    safe: &'a SafeStart,
    panel: &'a mut Panel,
    looks: &'a mut formula_look::Looks,
    engine: Option<&'a mut Engine>,
    canvas: &'a mut Canvas,
    epoch: uclock::Epoch,
}

/// A `PUT /api/config` that [`picks_up`]: saved (or marked, while a Formula
/// plays), swapped in (`next` is then the replaced settings, for the
/// handler to drop on CPU0), and only what changed applied. Out of line and
/// small: the display core runs this between two frames, from flash, and
/// the whole `ApplyConfig` arm cost a raced frame its start (~415 µs a PUT
/// at 80 MHz flash, display-isolation 2026-11-02).
#[inline(never)]
fn pick_up(settings: &mut Settings, next: &mut Settings, live: Live<'_>) -> Result<Applied, String> {
    if let Err(e) = save_settings(live.nvs, next, live.unsaved, live.defer) {
        return Err(format!("saving settings: {e:#}"));
    }
    std::mem::swap(settings, next);
    let (s, old) = (&*settings, &*next);
    let off = live.sched.off();
    if s.brightness != old.brightness || s.max_brightness != old.max_brightness {
        live.panel.set_max_brightness(live.safe.ceiling(s.max_brightness));
        if !off {
            live.panel.set_brightness(live.sched.brightness(s));
        }
    }
    if s.panel_sync != old.panel_sync || s.panel_split != old.panel_split {
        live.panel.set_sync(s.panel_sync, s.panel_split);
    }
    #[cfg(feature = "psi")]
    if s.formula_jit != old.formula_jit {
        opendmd_core::fx_psi::set_jit(s.formula_jit);
    }
    let mut engine = live.engine;
    if s.look != old.look || s.glow != old.glow {
        if live.panel.set_display(s.look, s.glow) && !off {
            let now = live.epoch.elapsed();
            repaint_look(live.looks, live.panel, engine.as_deref_mut(), live.canvas, now);
        }
        state::GLOW_HELD.store(live.panel.glow_bytes() > 0, Ordering::Relaxed);
    }
    let entries = engine.as_ref().map_or(0, |e| e.catalog_len());
    if let Some(e) = engine {
        if s.dwell_min != old.dwell_min || s.dwell_max != old.dwell_max {
            e.set_dwell(dwell_policy(s));
        }
        if s.transition != old.transition {
            e.set_transition(s.transition);
        }
    }
    Ok(Applied::unchanged(entries))
}

/// Save the settings to NVS now, or mark them for later while a Formula
/// plays (`dirty`): an NVS write stops the flash cache on both cores for
/// milliseconds (tens when a page is erased), and a raced Formula's pairs
/// then miss their windows. They take effect at once either way (the caller
/// applies them); [`flush_settings`] writes the settings then in force once
/// no Formula plays (a GIF, the panel off), or once they have waited a
/// minute, just after a frame (`opendmd_core::save_hold`): what is played by
/// hand stays for hours, and a power cut would lose the change.
/// (No copy is kept: the display core clones nothing for it.)
fn save_settings(cfg: &mut Config, next: &Settings, dirty: &mut bool, defer: bool) -> anyhow::Result<()> {
    if defer {
        *dirty = true;
        // A restart before the flush writes them first (`restart`).
        SETTINGS_UNSAVED.store(true, Ordering::Relaxed);
        return Ok(());
    }
    *dirty = false;
    SETTINGS_UNSAVED.store(false, Ordering::Relaxed);
    cfg.save(next)
}

/// Settings held back while a Formula played and not written yet: a
/// restart writes them first ([`restart`], through [`FLUSH_AT_RESTART`]),
/// or a change made during a Formula (`formula_arena`) is lost to the
/// reboot that was to apply it.
static SETTINGS_UNSAVED: AtomicBool = AtomicBool::new(false);
/// Writes the shared settings copy (the settings in force: every apply
/// puts them there) to NVS; set once at boot.
static FLUSH_AT_RESTART: std::sync::OnceLock<Box<dyn Fn() + Send + Sync>> = std::sync::OnceLock::new();

/// Write the settings in force, marked by [`save_settings`], when nothing
/// races.
#[inline(never)]
fn flush_settings(cfg: &mut Config, settings: &Settings, dirty: &mut bool) {
    if std::mem::take(dirty) {
        SETTINGS_UNSAVED.store(false, Ordering::Relaxed);
        match cfg.save(settings) {
            Ok(()) => log::info!("settings: saved (held while a Formula played)"),
            Err(e) => log::error!("settings: saving what waited failed ({e:#}); they apply until a restart"),
        }
    }
}

/// `now_playing.seed`: the seed the Formula on screen opened with
/// (`Engine::seed`), at each start.
fn seed_on_screen(eng: &opendmd_core::engine::Engine) -> Option<i32> {
    #[cfg(feature = "psi")]
    return eng.seed();
    #[cfg(not(feature = "psi"))]
    {
        let _ = eng;
        None
    }
}

/// The turn end (`Engine::turn_end`, ms | 1, wrapping) a raced Formula's waiting
/// bottom rows were last put up for (`Panel::beam_settle`): once a turn.
static SETTLED_TURN: AtomicU32 = AtomicU32::new(0);

/// A raced Formula's frames this close to its turn's end go whole
/// (`Panel::beam_whole_next`): the next file's open finds nothing waiting.
const TURN_WHOLE: Duration = Duration::from_millis(50);

/// Racing the beam: may this tick's Formula frame write
/// its pairs as it draws them? Not with the panel dark, under the glow or
/// a formula look, nor while a transition runs. (Out of line: once a tick,
/// and `main` is big enough.)
#[cfg(feature = "psi")]
#[inline(never)]
fn arm_beam(off: bool, panel: &panel::Panel, looks: &formula_look::Looks, eng: &opendmd_core::engine::Engine) {
    opendmd_core::fx_psi::arm_beam(!off && panel.beam_ok() && !looks.is_on() && !eng.is_transitioning());
}

/// A formula look streamed to the panel, paced to the scan: a Formula's
/// frames under it are held on the refresh grid with room for the stream
/// (`fx_psi::set_look_over`). Not with the panel dark nor while a
/// transition runs. When it is so, how far ahead of the file's next frame
/// (a Formula's or a GIF's) the look's own frame may start
/// (`fx_psi::look_room_us`): nearer, it rides on the file's (a frame of
/// the look's own streamed there had no room for its wait and tore);
/// further (a slow Formula, a slow GIF), it is drawn at its own rate
/// between.
#[cfg(feature = "psi")]
#[inline(never)]
fn look_over(off: bool, panel: &panel::Panel, looks: &formula_look::Looks, eng: &opendmd_core::engine::Engine) -> Option<Duration> {
    let over = (!off && looks.streamed() && !eng.is_transitioning())
        .then(|| panel.look_over_us())
        .flatten();
    let (cycle, extra) = over.unwrap_or((0, 0));
    opendmd_core::fx_psi::set_look_over(cycle, extra);
    over.map(|_| {
        let room = opendmd_core::fx_psi::look_room_us(extra.max(looks.avg_us()), cycle);
        Duration::from_micros(u64::from(room).max(u64::from(looks.avg_us()) + LOOK_BLIT_US))
    })
}

/// `FW_PAD_KB` (a measurement build only; `OPENDMD_PAD_KB` at build
/// time): that many KB of dead bytes at the start of flash text
/// (`.flash_pad`, hub75_shim's opendmd_pad.lf), so every function in flash
/// moves by the same amount against the rodata (`make hot-map` shows
/// where). Empty in every other build.
const PAD_KB: usize = match option_env!("OPENDMD_PAD_KB") {
    Some(s) => parse_kb(s),
    None => 0,
};

const fn parse_kb(s: &str) -> usize {
    let b = s.as_bytes();
    let mut i = 0;
    let mut n = 0;
    while i < b.len() {
        assert!(b[i].is_ascii_digit(), "OPENDMD_PAD_KB: a number of KB");
        n = n * 10 + (b[i] - b'0') as usize;
        i += 1;
    }
    n
}

#[used]
#[link_section = ".flash_pad"]
static PAD: [u8; PAD_KB * 1024] = [0; PAD_KB * 1024];

fn main() -> Result<()> {
    esp_idf_svc::sys::link_patches();
    // Synchronous until `logring::start` below, like EspLogger before it.
    logring::init();
    // `psram-cold` (S3 measurement builds): this task, the display's, keeps
    // its allocations internal.
    #[cfg(all(esp32s3, feature = "psram-cold"))]
    arena::cold::set_display_task();
    heapmap::cp("app_main");
    // Why the last run ended (`restarts`), before anything can fail an
    // allocation and overwrite its record; installs the panic hook.
    let reset = restarts::reset_now();
    restarts::boot(reset);
    // A crash during a FAT index build defers the next (no crash loop).
    fatidx::boot(reset.is_crash(), reset == opendmd_core::restarts::Reset::PowerOn);
    // And during the card's Formulas' compiles after the handover
    // (`card_formulas`).
    #[cfg(feature = "psi")]
    card_formulas::boot(reset.is_crash(), reset == opendmd_core::restarts::Reset::PowerOn);
    // Where the in-order playlists left off (`resume`).
    resume::boot(reset == opendmd_core::restarts::Reset::PowerOn, reset.is_crash());
    heapmap::cp("restarts + fatidx boot");
    // The flash clock the app set from its own header (FW_FLASH_FREQ).
    let (mhz, mode) = ota::flash_clock();
    log::info!("flash: {mhz} MHz, {mode}");
    // `@formula:<name>`: the bundled Formulas, built in.
    formulas::install();
    heapmap::cp("formulas installed");
    // The built-in inputs' table (`inputs.rs`) times its changes by this.
    inputs::install_clock();

    // The version (`state::firmware_version`: the app descriptor's, which
    // `FW_VERSION` sets) and the descriptor itself (`"<version> 4mb"`).
    log::info!(
        "OpenDMD firmware v{} ({} layout v{}, features {}, app desc '{}') — 128x32 HUB75 GIF player",
        state::firmware_version(),
        state::FLASH_VARIANT,
        state::flash_layout(),
        state::features_json(),
        state::running_version()
    );
    match state::panel_id() {
        Some(id) => log::info!("panel id {id}"),
        None => log::warn!("panel id unavailable"),
    }

    // Peripherals are taken exactly once and handed out from here; nothing
    // downstream calls `Peripherals::take()`.
    let peripherals = Peripherals::take().context("peripherals already taken")?;
    let pins = peripherals.pins;
    let modem = peripherals.modem;
    let sysloop = EspSystemEventLoop::take()?;
    let nvs_partition = EspDefaultNvsPartition::take()?;
    heapmap::cp("peripherals, event loop, nvs");

    // The panel goes up first, before the card is mounted and long before the
    // index is built: its DMA buffers need a large contiguous run of internal
    // DRAM, and a heap already churned by other work is exactly what produces
    // "!KABOOM! HUB75 memory allocation failed". Claim the hard allocation on a
    // virgin heap. Doing it here also puts the I2S interrupt on CPU1.
    //
    // Its timing comes from NVS (`panel`), or from a trial staged for this
    // one boot (`panel_try`), which is removed before the panel starts: if
    // the trial leaves the panel dark or the chip crashes, the next boot is
    // on the saved settings whatever happens (`opendmd_core::panel_timing`).
    let mut nvs_config = Config::new(nvs_partition.clone())?;
    heapmap::cp("nvs config open");
    let mut tuner = {
        let (saved, staged) = nvs_config.panel();
        if staged.is_some() {
            if let Err(e) = nvs_config.set_panel_try(None) {
                log::error!("panel timing: removing the staged trial from NVS failed ({e:#})");
            }
        }
        Tuner::boot(saved.as_deref(), staged.as_deref())
    };
    let panel_cfg = PanelConfig::new(&tuner.running.effective()); #[cfg(esp32s3)] s3board::before_panel(reset, &nvs_config); // (the S3 board's, on this line: the classic's lines stay put; s3board.rs)
    let mut panel = Panel::new(&panel_cfg)?; #[cfg(esp32s3)] s3panel::self_test(&mut panel); // (test builds' buffer check; s3panel.rs)
    heapmap::cp("hub75 panel up (dma)");
    log::info!(
        "panel up: {}x{} ({} x {}x{}), timing {} ({}), double_buff={}, refresh {} us measured ({} Hz; the driver's own figure, from the clock asked for, {} Hz)",
        panel_cfg.surface_width(),
        panel_cfg.height,
        panel_cfg.chain,
        panel_cfg.width,
        panel_cfg.height,
        tuner.running.to_nvs(),
        match tuner.trial {
            Some(_) => "on trial: the staged settings, for this boot only",
            None if tuner.running == PanelTiming::default() => "the defaults",
            None => "saved",
        },
        panel_cfg.double_buffer,
        panel::refresh_us(),
        panel::refresh_measured_hz(),
        panel.refresh_rate(),
    );

    if probe::ENABLED {
        panel.bench();
    }

    // GPIO 2 (onboard LED) is deliberately untouched — see hardware/PINOUT.md.
    //
    // The GPIO peripherals are typed (`Gpio18` and friends), so the numbers in
    // `config` cannot be used to select them; `expect_pin` asserts the two
    // agree instead, which catches the map drifting out of step.
    #[cfg(not(esp32s3))]
    let sck = expect_pin(AnyOutputPin::from(pins.gpio18), config::SD_SCK, "SD SCK");
    #[cfg(not(esp32s3))]
    let mosi = expect_pin(AnyOutputPin::from(pins.gpio23), config::SD_MOSI, "SD MOSI");
    #[cfg(not(esp32s3))]
    let miso = expect_pin(AnyIOPin::from(pins.gpio19), config::SD_MISO, "SD MISO");
    #[cfg(not(esp32s3))]
    let cs = expect_pin(AnyOutputPin::from(pins.gpio5), config::SD_CS, "SD CS");
    // The S3's (config.rs): the 4-bit wiring's CLK, CMD, D0 and D3.
    #[cfg(esp32s3)]
    let sck = expect_pin(AnyOutputPin::from(pins.gpio39), config::SD_SCK, "SD SCK");
    #[cfg(esp32s3)]
    let mosi = expect_pin(AnyOutputPin::from(pins.gpio40), config::SD_MOSI, "SD MOSI");
    #[cfg(esp32s3)]
    let miso = expect_pin(AnyIOPin::from(pins.gpio41), config::SD_MISO, "SD MISO");
    #[cfg(esp32s3)]
    let cs = expect_pin(AnyOutputPin::from(pins.gpio21), config::SD_CS, "SD CS");
    let bus = SdBus::new(peripherals.spi3, sck, mosi, miso, cs);
    heapmap::cp("sd spi bus");
    let reset_reason = reset.name();

    // The card's records first (`sdhealth`, before any other task exists):
    // a card that failed at full speed mounts at the fallback clock, and a
    // device that has already restarted `SD_REBOOT_CAP` times for card
    // failure does not mount at boot at all but remounts every
    // `SD_REMOUNT_INTERVAL`. The mount itself is the boot task's (`boot.rs`).
    let health = {
        let poweron = matches!(reset_reason, "poweron" | "brownout");
        let mode = nvs_config.card_speed();
        // The S3 preview's card pins go through the GPIO matrix (config.rs,
        // `SD_SCK`): 40 MHz is refused at the clock switch there, and that
        // failure's teardown crashes. The safe clock, 20 MHz, whatever NVS says.
        #[cfg(esp32s3)]
        let mode = {
            if mode != opendmd_core::card_speed::CardSpeed::Safe {
                log::warn!("card_speed {} in NVS: the ESP32-S3 preview runs the card at the safe clock only", mode.as_str());
            }
            opendmd_core::card_speed::CardSpeed::Safe
        };
        cardspeed::init(mode);
        let health = sdhealth::boot(poweron, nvs_config.sd_slow(), mode);
        if health.clear_nvs {
            if let Err(e) = nvs_config.set_sd_slow(None) {
                log::error!("clearing the slow-clock record in NVS failed ({e:#})");
            }
        }
        health
    };

    // --- Settings ---------------------------------------------------------
    // Read before the card now: the show needs them (and the brightness, the
    // look), and nothing here touches the card. A saved playlist that no
    // longer opens is found by the boot task and cleared at the handover.
    if nvs_config.seed_credentials_from_build() {
        log::info!("first boot with build-time credentials; they are now in NVS");
    }
    let mut settings = nvs_config.load();
    heapmap::cp("settings loaded (nvs)");
    // The first boot of a new version: the show says "Updated to v…"
    // (`show::Screen`). A record in NVS, so a USB install that keeps NVS
    // counts too; a fresh install has none and says nothing.
    let updated_from = nvs_config.note_booted(state::firmware_version());
    if let Some(v) = &updated_from {
        log::info!("first boot of {} (the last boot ran {v})", state::firmware_version());
    }
    // `formula_arena` (dev): a Formula's memory set aside now, before the
    // network takes any (`arena.rs`).
    #[cfg(feature = "psi")]
    if settings.formula_arena {
        arena::reserve();
    }
    // The ceiling first, so nothing below (the show included) can exceed it;
    // until safe start is over it is no higher than `BRIGHTNESS_SAFE_MAX`.
    let mut safe = SafeStart::new(&settings);
    panel.set_max_brightness(safe.ceiling(settings.max_brightness));
    panel.set_brightness(settings.brightness);
    panel.set_display(settings.look, settings.glow);
    panel.set_sync(settings.panel_sync, settings.panel_split);
    #[cfg(feature = "psi")]
    opendmd_core::fx_psi::set_jit(settings.formula_jit);
    clock::set_timezone(&settings.tz, &settings.tz_name);
    // The location the built-in inputs' sky is worked out for (the
    // network worker writes the sky once SNTP has set the clock).
    inputs::set_place(settings.location);
    // Formulas read local time (`hour`, `minute`, …) from here. With WiFi
    // off there is none this boot: those Formulas do not open (the boot
    // task decides again once the card's settings are read).
    opendmd_core::synth::set_wall_clock(Some(clock::wall_now));
    #[cfg(feature = "psi")]
    opendmd_core::fx_psi::set_no_clock(!settings.network);
    // A card Formula's compiled file refused where it played (damaged,
    // another version's): prepared again at the next start.
    #[cfg(feature = "psi")]
    opendmd_core::engine::set_formula_refused(Some(card_formulas::refused));
    // Formulas time their frames (the governor: `fx_psi::Governor`).
    #[cfg(feature = "psi")]
    opendmd_core::fx_psi::set_clock(Some(|| unsafe { esp_idf_sys::esp_timer_get_time() } as u32));
    opendmd_core::engine::set_tick_clock(Some(|| unsafe { esp_idf_sys::esp_timer_get_time() } as u32));
    // And keep their still caches to what the heap can spare.
    #[cfg(feature = "psi")]
    opendmd_core::fx_psi::set_still_gate(Some(still_gate));
    #[cfg(feature = "psi")]
    opendmd_core::fx_psi::set_jit_gate(Some(jit_gate));
    let mut sched = Scheduling::new(&settings.schedule);
    heapmap::cp("settings applied, schedule");
    // Follow RePlayOS: the overlay and the sequence (`follow.rs`).
    let mut runner = follow::Runner::default();
    log::info!(
        "settings: brightness={} (max {}), look={}, glow={}, dwell={}..{}s, shuffle={}, platforms='{}', set='{}', transition={}, boot_show={}, tz='{}' ({}), schedule {} rule(s){}, host='{}', wifi={}",
        settings.brightness,
        settings.max_brightness,
        settings.look.name(),
        settings.glow.name(),
        settings.dwell_min,
        settings.dwell_max,
        settings.shuffle,
        settings.platforms,
        settings.set,
        settings.transition,
        settings.boot_show.name(),
        settings.tz,
        settings.tz_name,
        sched.schedule.rules.len(),
        if sched.schedule.night.is_some() { " + night mode" } else { "" },
        settings.hostname,
        if !settings.network {
            "off".to_string()
        } else if settings.wifi_ssid.is_empty() {
            "unconfigured".to_string()
        } else {
            format!("'{}'", settings.wifi_ssid)
        }
    );

    let mut canvas = Canvas::new();
    heapmap::cp("canvas");
    membank::CANVAS.store(canvas.as_bytes().as_ptr() as usize, Ordering::Relaxed);
    // The engine's clock is a `Duration` since an epoch the caller picks, not
    // an `Instant` — `Instant` has no clock on wasm and the web app shares
    // this core. Boot is our epoch; only differences ever matter.
    let epoch = uclock::Epoch::now();
    let mut last_heartbeat = uclock::now_us();
    // Our own heap floor, sampled at every phase boundary of the loop. Do not
    // use esp_get_minimum_free_heap_size() for this: it is the SUM of each
    // heap region's own minimum, which drifts ~30 KB below the true floor as
    // large blocks (the LZW decoder) land in different regions over time.
    // A new low also notes who was running on each core (`frametime::Floor`).
    let mut floor = frametime::Floor::new();
    let mut low_water = floor.min;
    // The display's health, reported in the heartbeat and in /api/status.
    let mut deadline_misses: u64 = 0;
    let mut worst_lateness_ms: u64 = 0;
    let mut misses = frametime::Misses::default();
    // When the file on screen's first frame went up (epoch time): a miss
    // within `frametime::SWITCH_WINDOW` of it is the GIF change's.
    let mut first_shown: Option<Duration> = None;
    let mut started: u64 = 0;
    // Where an iteration's time went before its tick (see `frametime`):
    // when the last sleep ended, how much later than planned, and the
    // heartbeat's time since. `fresh`: the last iteration had no engine, so
    // there is nothing to attribute.
    // The loop's sleep, ended by a µs timer (`wake`).
    let waker = wake::Waker::new();
    if waker.is_none() {
        log::warn!("display loop: no wake timer; sleeping in whole ticks");
    }
    let mut woke = uclock::now_us();
    let mut wake_us: u32 = 0;
    let mut log_us: u32 = 0;
    let mut fresh = true;
    // Settings changed while a Formula played, not yet in NVS
    // (`save_settings`), since when (`SaveHold`: written within a minute
    // and a frame), and whether a Formula is what plays.
    let mut unsaved = false;
    let mut save_hold = opendmd_core::save_hold::SaveHold::default();
    // When the last frame went to the panel (`save_hold::Display`).
    let mut last_frame_at: Option<Duration> = None;
    // Remote control's last unsaved brightness (`Command::RemoteConfig`).
    #[cfg(feature = "connect")]
    let mut remote_dirty: Option<Instant> = None;
    let mut formula_on = false;
    // The file frame last published to status, `(ordinal, frame)`: a
    // transition step that decoded nothing moves the picture but not the
    // file's position.
    let mut published: (u64, u64) = (0, 0);
    // The file on screen is a prepared copy (the cache builder may borrow
    // its headroom while it plays).
    let mut current_prepared = false;
    // The cache builder's drip held off after a late frame it may have
    // caused (`opendmd_core::auto_prepare::DripGuard`).
    let mut drip_guard = opendmd_core::auto_prepare::DripGuard::new();
    // Glow steps taken between frames since the last frame: counted into
    // the next frame's `blit` phase if it is late (`frametime`).
    let mut glow_us: u32 = 0;
    // The Formula look (`formula_look.rs`): the setting's formula, and the
    // editor's over the GIF. Its frames of its own between file frames
    // count into the next frame's `decode` phase if it is late.
    // Boxed: the main task's stack is the scarce thing (main's own frame
    // is ~7.4 KB of its 16 KB).
    let mut looks = Box::new(formula_look::Looks::new());
    looks.set_saved(&settings.look_formula, &mut canvas);
    let mut look_us: u32 = 0;
    heapmap::cp("display state, formula looks");

    // --- Shared state, and the boot task ----------------------------------
    let status = Arc::new(Mutex::new(Status::new(
        state::firmware_version(),
        settings.hostname.clone(),
        epoch,
    )));
    {
        let mut s = status.lock().unwrap();
        s.reset_reason = reset_reason;
        s.refresh_hz = panel.refresh_rate();
        s.tz_name = tz_label(&settings);
        s.panel = tuner;
    }
    let shared_settings = Arc::new(Mutex::new(settings.clone()));
    {
        let (shared, part) = (shared_settings.clone(), nvs_partition.clone());
        let _ = FLUSH_AT_RESTART.set(Box::new(move || {
            let s = shared.lock().unwrap_or_else(|p| p.into_inner()).clone();
            match Config::new(part.clone()).and_then(|mut c| c.save(&s)) {
                Ok(()) => log::info!("settings: saved before the restart (held while a Formula played)"),
                Err(e) => log::error!("settings: saving before the restart failed ({e:#})"),
            }
        }));
    }
    let (cmd_tx, cmd_rx) = mpsc::channel::<Command>();
    let (net_tx, net_rx) = mpsc::channel::<NetCommand>();
    cache::init(net_tx.clone());
    // Improv Serial (a browser installer over USB), answered from the log
    // ring's drain from here on.
    improv::init(&settings.hostname, net_tx.clone());
    heapmap::cp("status, channels, improv");

    // Logging goes asynchronous first (a ring drained by a CPU0 task,
    // `logring`): from here on no task waits for the UART — the show's
    // frames included.
    logring::start();
    heapmap::cp("logring started");
    heapmap::start();
    heapmap::cp("heapmap task (diagnostic)");
    // Again, outside logring's hook: the panic's entry before its flush.
    restarts::install_panic_hook();
    // lwip has to exist before anything can bind a socket. Normally the WiFi
    // driver's construction does this on the worker thread, but the server is
    // started before that (by the boot task), and `httpd_start` on a stack
    // that is not up aborts with "assert failed: tcpip_send_msg_wait_sem ...
    // (Invalid mbox)". `esp_netif_init` is idempotent, so the worker's later
    // call is a no-op.
    // SAFETY: an argument-free IDF initialiser, safe to call more than once.
    esp_idf_sys::esp!(unsafe { esp_idf_sys::esp_netif_init() })?;
    heapmap::cp("lwip: esp_netif_init");

    // The boot task (`boot.rs`, CPU0): the card and its playlist index, the
    // HTTP server, the web app in flash, then WiFi — everything slow
    // the boot used to do here before the first frame. It hands the card and
    // the catalog over on `boot_rx`; until then this loop plays the show and
    // never touches the card (`CARD_READY`).
    // The start-up show's Formula, if it is bundled or inline: built now,
    // before the boot task takes the heap for the card and its index.
    let boot_formula = show::Formula::new(&settings.boot_formula, settings.boot_show);
    let (boot_tx, boot_rx) = mpsc::channel::<boot::Event>();
    // Dropped once the card is handed over: the channel's few hundred bytes
    // are not kept for the life of the run.
    let mut boot_rx = Some(boot_rx);
    // Remote control's stored state, before the network worker can start.
    #[cfg(feature = "connect")]
    connect::init(nvs_config.connect_load());
    let boot_ctx = Arc::new(Ctx {
        status: status.clone(),
        settings: shared_settings.clone(),
        cmd: cmd_tx.clone(),
        net: net_tx,
    });
    #[cfg(feature = "nocard-test")]
    nocard_test::spawn(boot_ctx.clone());
    boot::spawn(boot::BootTask {
        bus,
        health,
        nvs: nvs_partition.clone(),
        ctx: boot_ctx,
        net: net_worker::NetWorker {
            modem,
            sysloop,
            nvs: nvs_partition.clone(),
            ssid: settings.wifi_ssid.clone(),
            password: settings.wifi_pass.clone(),
            eap: wifi::Eap::of(&settings),
            hostname: settings.hostname.clone(),
            status: status.clone(),
            rx: net_rx,
            settings: shared_settings.clone(),
            cmd: cmd_tx.clone(),
            offline: !settings.network,
        },
        tx: boot_tx,
    })?;
    heapmap::cp("boot task spawned");

    // `card` unmounts on drop, so it lives to the end once handed over.
    let mut card: Option<SdCard> = None;
    let mut engine: Option<Engine> = None;
    // The card failed again with no restart left: the player has stopped.
    let mut card_dead = false;
    // The start-up show, then the status card while there is no card (or
    // nothing to play from it); see `Screen`.
    let mut screen = Screen::new(settings.boot_show, updated_from.is_some(), boot_formula, &settings.boot_formula);
    drop(updated_from);
    // A handover waiting for the show's minimum.
    let mut pending: Option<Box<boot::Handover>> = None;
    // With the card but no engine: when the playlist was last tried.
    let mut last_build_try: Option<Instant> = None;
    // The panel-timing test (`POST /api/panel/test`): while it runs it owns
    // the panel and the canvas, and nothing plays.
    let mut ptest: Option<PanelTest> = None;
    // What the panel showed when the test started (a paused file's frame,
    // the status card), put back after it; `None` if the 12 KB was not there.
    let mut ptest_saved: Option<Canvas> = None;
    // A firmware update's message (`show::Updating`): the stage on the
    // panel (`show::NO_UPDATE`: none), and a paused file's frame to put
    // back if the update fails (`None` if the 12 KB was not there: black).
    let mut update_shown = show::NO_UPDATE;
    let mut update_saved: Option<Canvas> = None;
    // What status named while the message is up (nothing plays then): put
    // back with the paused frame, if one is.
    let mut update_named: Option<(opendmd_core::SharedStr, String)> = None;
    // Remote control's screen (`Command::ConnectScreen`) and when it goes
    // by itself (the pairing window's time, or "added"'s 10 s), shown on
    // the update screen's path when no update is; `cx_redraw`: a new one
    // replaced the one on the panel.
    #[cfg(feature = "connect")]
    let mut cx_screen: Option<(Box<connect::Screen>, Instant)> = None;
    #[cfg(feature = "connect")]
    let mut cx_redraw = false;
    #[cfg(feature = "connect-test")]
    let mut cx_logged: Option<(u32, u8, opendmd_core::look::Look)> = None;
    // A file that started and is not in the status yet: kept until a
    // publish takes the lock (a skipped one, `PUBLISH_SKIPPED`, left the
    // status on the file before until the next start).
    let mut new_file: Option<opendmd_core::engine::NowPlaying> = None;

    loop {
        // 0. Safe start: extended once when the network comes up, then the
        //    saved ceiling takes over.
        if safe.poll(epoch.elapsed()) {
            panel.set_max_brightness(settings.max_brightness);
            log::info!("safe start: over, brightness {}", panel.brightness());
        }
        // A panel-timing trial whose time is up goes back to the saved
        // settings (live, or by a restart after the replies below).
        if let Some(fx) = tuner.poll(epoch.elapsed(), state::NET_UP.load(Ordering::Relaxed)) {
            log::warn!("panel timing: trial not kept within {} s, undoing it", panel_timing::TRIAL.as_secs());
            panel_effects(fx, &tuner, &mut panel, &mut nvs_config, &status);
        }

        // Remote control's brightness, saved once its commands stop (a drag
        // is many: one NVS write, not one each).
        #[cfg(feature = "connect")]
        if remote_dirty.is_some_and(|t: Instant| t.elapsed() >= config::REMOTE_SAVE_AFTER) {
            remote_dirty = None;
            unsaved = true;
            SETTINGS_UNSAVED.store(true, Ordering::Relaxed);
        }
        // Settings kept back while a Formula plays: written once none does
        // (a GIF, the panel dark), or after a frame once they have waited a
        // minute (below, at the blit).
        save_hold.note(unsaved, epoch.elapsed());
        let display = opendmd_core::save_hold::Display {
            formula: formula_on,
            dark: sched.off(),
            paused: engine.as_ref().is_some_and(|e| e.is_paused()),
            engine: engine.is_some(),
            last_frame: last_frame_at,
        };
        if save_hold.due(epoch.elapsed(), display, false) {
            flush_settings(&mut nvs_config, &settings, &mut unsaved);
            save_hold.written();
            #[cfg(feature = "psi")]
            opendmd_core::fx_psi::note_settings_write();
        }

        // 1. Commands from the HTTP handlers. Non-blocking, and everything that
        //    rebuilds the engine or swaps a file on the card happens here — on
        //    this task, between frames, never on the httpd thread.
        // (The µs clock, IRAM: this runs every loop, each frame.)
        let cmd_t0 = uclock::now_us();
        let mut handled = false;
        // (The emulator's lane: commands left waiting past their answer
        // window, as behind a long build.)
        #[cfg(feature = "connect-test")]
        {
            let ms = state::MAIN_HOLD_MS.swap(0, Ordering::Relaxed);
            if ms > 0 {
                log::warn!("clock-test: the main task holds its commands {ms} ms on purpose (connect-test)");
                std::thread::sleep(Duration::from_millis(u64::from(ms)));
            }
        }
        while let Ok(command) = cmd_rx.try_recv() {
            handled = true;
            match command {
                Command::Skip => {
                    if let Some(e) = engine.as_mut() {
                        e.skip();
                    }
                }
                Command::Release { screen, reply } => {
                    // Withdrawn by its handler (not taken within
                    // `http::TAKE_WAIT`, answered 503): not done at all.
                    if !reply.claim() {
                        continue;
                    }
                    if let Some(e) = engine.as_mut() {
                        ahead::release(e);
                        if screen {
                            e.drop_current(&mut canvas);
                        }
                    }
                    let _ = reply.send(());
                }
                Command::TogglePause(reply) => {
                    if !reply.claim() {
                        continue;
                    }
                    let now = epoch.elapsed();
                    // What was played by hand stays through a pause (`keep`):
                    // held, not let go.
                    let kept = {
                        let s = status.lock().unwrap();
                        s.kept.as_ref().is_some_and(|k| k.on_screen(s.ordinal))
                    };
                    let paused = match engine.as_mut() {
                        Some(e) => {
                            e.toggle_pause(now);
                            if e.is_paused() && !kept {
                                // Let the file go — its decoder is a GIF's
                                // ~54 KB, which the cache builder (full
                                // speed while paused) and any download want
                                // more than a frozen frame does. The panel
                                // keeps showing it: the DMA buffer holds the
                                // frame, and the canvas too, so resuming
                                // opens the *next* file with the configured
                                // transition from it rather than carrying on
                                // with this one.
                                e.drop_current(&mut canvas);
                            }
                            e.is_paused()
                        }
                        None => false,
                    };
                    let mut s = status.lock().unwrap();
                    // The frame on screen is frozen at `paused_at`; resuming
                    // shifts its times by the pause, as the engine shifts its
                    // own, so the reported position carries on from there.
                    if paused && !s.paused {
                        s.paused_at = now;
                    } else if !paused && s.paused {
                        let paused_for = now.saturating_sub(s.paused_at);
                        s.frame_shown_at += paused_for;
                        s.frame_due_at += paused_for;
                    }
                    s.paused = paused;
                    drop(s);
                    let _ = reply.send(paused);
                }
                Command::PlayNow {
                    path,
                    live,
                    over,
                    psb,
                    reply,
                } => {
                    if !reply.claim() {
                        continue;
                    }
                    // The bytes and their CRC-32 (made by the handler, on
                    // CPU0) are held together: `now_playing.sent` reads the
                    // CRC from there (`synth::sent_crc`).
                    if psb.is_some() {
                        opendmd_core::synth::set_sent(psb);
                    }
                    // A Formula in place: (the frame ms it starts at, asked).
                    let mut in_place = None;
                    let outcome = if over {
                        // Drawn over the file on screen, not played: its
                        // ordinal ends it (`Looks::started`); drawn at once.
                        let ordinal = engine
                            .as_ref()
                            .and_then(|e| e.now_playing())
                            .map(|p| p.ordinal);
                        let shown = match engine.as_mut() {
                            Some(e) => e.display_mut(&mut canvas),
                            None => &mut canvas,
                        };
                        let r = looks.show_over(&path, live, ordinal, shown);
                        if r.is_ok() && !sched.off() {
                            repaint_look(&mut looks, &mut panel, engine.as_mut(), &mut canvas, epoch.elapsed());
                        }
                        r
                    } else {
                        // One open, here between frames (a directory scan:
                        // ~6 ms in a bucket, ~330 ms in `gifs/Consoles`),
                        // then the file takes the screen at the next tick
                        // under the usual dwell. A formula over a formula
                        // goes in place (a live edit with `live`, its
                        // governor's level kept; else at its own rate,
                        // `fx_psi::Retune`); one the heap can't
                        // compile beside it lets it go and is played from
                        // nothing (`Engine::retune`).
                        // What is played by hand stays until something
                        // else plays (a one-off dwell: it keeps looping; a
                        // live edit keeps it kept).
                        let keep = Some(opendmd_core::hand_picked());
                        if opendmd_core::synth::is_formula(&path) || opendmd_core::synth::formula_file(&path).is_some() {
                            room_for_formula(engine.as_mut(), &mut canvas);
                        }
                        // Short of memory with a look held: its buffers go,
                        // and it is tried once more (`play_making_room`).
                        // (No transition runs then, `room_for_formula`: the
                        // picture on the panel is `canvas`.)
                        let mut room = || looks.give_way(&mut canvas);
                        let r = match retune(engine.as_mut(), &path, live, epoch.elapsed(), keep, &mut room) {
                            Some(r) => {
                                // No new start (the ordinal stays), but
                                // status names the formula now on the panel:
                                // its path and its title (`&name=`).
                                let r = r.map(|rate| in_place = rate);
                                if r.is_ok() {
                                    let np = engine.as_ref().and_then(|e| e.now_playing());
                                    if let (Ok(mut s), Some(np)) = (status.lock(), np) {
                                        s.path = np.path;
                                        s.title = np.title.into();
                                        // (A live edit of the sent one: its new bytes.)
                                        if opendmd_core::synth::is_sent(&path) {
                                            s.sent = opendmd_core::synth::sent_crc().map(|crc| (np.ordinal, crc));
                                        }
                                    }
                                }
                                r
                            }
                            None if engine.is_none() => Err(PlayError::NoPlaylist),
                            // (Not a Formula on screen, or not the one sent.)
                            None if live => Err(PlayError::MovedOn),
                            None => play_now(engine.as_mut(), &path, epoch.elapsed(), keep, &mut room),
                        };
                        if r.is_ok() {
                            // What this play put on screen is the one later
                            // live edits change; once anything else starts
                            // (the playlist, even another Formula) they are
                            // `MovedOn`, 409 (`Engine::retune`).
                            if !live {
                                if let Some(e) = engine.as_mut() {
                                    e.note_sent();
                                }
                            }
                            let (ordinal, on) = engine.as_ref().and_then(|e| e.now_playing()).map(|p| (p.ordinal, p.path)).unzip();
                            let mut s = status.lock().unwrap();
                            s.kept = keep.and(ordinal).zip(on).map(|(ordinal, path)| opendmd_core::keep::Kept { ordinal, path });
                            // The sent one, held (just now, or still from
                            // its last send): which bytes this start plays.
                            if opendmd_core::synth::is_sent(&path) {
                                s.sent = ordinal.zip(opendmd_core::synth::sent_crc());
                            }
                        } else if let Some((e, np)) = engine.as_ref().and_then(|e| Some((e, e.now_playing()?))) {
                            // Refused, and what was playing may have started
                            // over to make way: a new seed and position (no
                            // new start says so, and paused no frame does).
                            let mut s = status.lock().unwrap();
                            s.seed = seed_on_screen(e);
                            s.frame_elapsed = np.elapsed;
                            s.frame = np.frame;
                            // (Started over under the same ordinal: its
                            // first frame may have the number of the last
                            // one published, and is a new one all the same.)
                            if (np.ordinal, np.frame) != published {
                                published = (0, 0);
                            }
                        }
                        r
                    };
                    // Refused: nothing plays what was sent (what was on
                    // the panel had its own load). Another play refused
                    // leaves the sent one on the panel its bytes: they put
                    // it back should the next one be refused too.
                    if outcome.is_err() && opendmd_core::synth::is_sent(&path) {
                        opendmd_core::synth::set_sent(None);
                    }
                    let what = if over { "over the GIF" } else { "play now" };
                    match &outcome {
                        Ok(()) if over => log::debug!("{what}: {}", short(&path)),
                        // In place: the rate it starts at (the emulator
                        // lane reads it from this line).
                        Ok(()) => match in_place {
                            Some((ms, asked)) => log::info!(
                                "{what}: {} in place{}: {ms} ms frames (asked {asked})",
                                short(&path),
                                if live { ", live" } else { "" }
                            ),
                            None => log::info!("{what}: {}", short(&path)),
                        },
                        Err(e) => log::warn!("{what}: {}: {e:?}", short(&path)),
                    }
                    let _ = reply.send(outcome);
                }
                Command::Back(reply) => {
                    if !reply.claim() {
                        continue;
                    }
                    // The history lives in the status (one copy); its start
                    // is recognised when published below.
                    let target = status.lock().unwrap().recent.back();
                    let outcome = match target {
                        Some(path) => {
                            let r = play_now(engine.as_mut(), &path, epoch.elapsed(), None, &mut || false);
                            match &r {
                                Ok(()) => log::info!("previous: {path}"),
                                Err(e) => log::warn!("previous: {e:?}"),
                            }
                            r
                        }
                        None => Err(PlayError::NotFound("nothing earlier".into())),
                    };
                    if outcome.is_err() {
                        status.lock().unwrap().recent.back_failed();
                    }
                    let _ = reply.send(outcome);
                }
                Command::ApplyConfig {
                    settings: mut next,
                    panel: panel_op,
                    named,
                    only_set,
                    reply,
                } => {
                    // Remote control's playlist withdrawn (the controller
                    // was told busy: this task was held past the answer
                    // window): not applied at all.
                    if only_set && !reply.claim() {
                        continue;
                    }
                    // This application's place in order (`Applied::seq`).
                    let seq = state::next_apply_seq();
                    // Only the playlist asked (Remote control): this task's
                    // own settings now, with it (a copy, on the display
                    // core: a playlist change is rare and rebuilds anyway).
                    if only_set {
                        let set = std::mem::take(&mut next.set);
                        *next = settings.clone();
                        next.set = set;
                    }
                    // The fields the request did not name are this task's
                    // own (the sender's copy may predate a Formula's delete,
                    // or Remote control's brightness or playlist).
                    state::keep_unnamed(&mut next, &settings, named);
                    // Values the loop only picks up (brightness, dwell,
                    // tint, glow, sync, …): taken in one small step, the
                    // replaced settings freed by the handler on CPU0.
                    if panel_op.is_none() && ptest.is_none() && picks_up(&settings, &next) {
                        let outcome = pick_up(
                            &mut settings,
                            &mut next,
                            Live {
                                nvs: &mut nvs_config,
                                unsaved: &mut unsaved,
                                defer: formula_on && !sched.off(),
                                sched: &sched,
                                safe: &safe,
                                panel: &mut panel,
                                looks: &mut looks,
                                engine: engine.as_mut(),
                                canvas: &mut canvas,
                                epoch,
                            },
                        );
                        state::spend(next);
                        let _ = reply.send(outcome.map(|a| Applied { seq, ..a }));
                        continue;
                    }
                    let next = *next;
                    // A settings change ends the panel test first: its live
                    // timing and the look go back before anything applies.
                    end_panel_test(&mut ptest, &mut ptest_saved, &mut panel, &mut canvas, &settings, "a settings change");
                    // A confirm must find a trial running (it may have just
                    // reverted): refused before anything is saved.
                    if panel_op == Some(PanelOp::Confirm) && tuner.trial.is_none() {
                        let _ = reply.send(Err(panel_timing::NO_TRIAL.to_string()));
                        continue;
                    }
                    // Check the new set's manifest opens *before* anything is
                    // saved: persisting a set that does not exist used to leave
                    // the engine at None and the board retrying forever, across
                    // reboots. `""` is always acceptable (`/filelist.txt`).
                    // The obsolete `filelist.odm.txt` is refused like a set
                    // that is not there.
                    if next.set != settings.set && nvs_config::is_obsolete_set(&next.set) {
                        log::warn!("config: set '{}' refused: obsolete", next.set);
                        let _ = reply.send(Err(state::SET_NOT_FOUND.to_string()));
                        continue;
                    }
                    if next.set != settings.set && !next.set.is_empty() {
                        let path = next.manifest_path();
                        let opens = if CARD_READY.load(Ordering::Relaxed) {
                            File::open(&path).map(drop)
                        } else {
                            Err(std::io::Error::other(CARD_NOT_READY))
                        };
                        if let Err(e) = opens {
                            log::warn!("config: set '{}' rejected, {path}: {e}", next.set);
                            let _ = reply.send(Err(state::SET_NOT_FOUND.to_string()));
                            continue;
                        }
                    }
                    // A Formula look that does not build is refused likewise.
                    if next.look_formula != settings.look_formula {
                        if let Err(e) = formula_look::check(&next.look_formula) {
                            log::warn!("config: look_formula refused: {e}");
                            let _ = reply.send(Err(format!("{}{e}", state::LOOK_FORMULA_BAD)));
                            continue;
                        }
                    }
                    // The start-up show's Formula too (it plays from the
                    // next boot: checked now, so it is one that builds).
                    if next.boot_formula != settings.boot_formula {
                        if let Err(e) = show::check_formula(&next.boot_formula) {
                            log::warn!("config: boot_formula refused: {e}");
                            let _ = reply.send(Err(format!("{}{e}", state::BOOT_FORMULA_BAD)));
                            continue;
                        }
                    }
                    // The attract playlist likewise.
                    if let Some(a) = next.attract_set.as_ref().filter(|a| !a.is_empty()) {
                        if next.attract_set != settings.attract_set {
                            let path = nvs_config::manifest_path_for(a);
                            if nvs_config::is_obsolete_set(a)
                                || !CARD_READY.load(Ordering::Relaxed)
                                || File::open(&path).is_err()
                            {
                                log::warn!("config: attract playlist '{a}' rejected ({path})");
                                let _ = reply.send(Err(state::SET_NOT_FOUND.to_string()));
                                continue;
                            }
                        }
                    }
                    // What plays is the schedule's overlay on the saved
                    // settings: a rule's playlist wins over `set` while it
                    // is in force, so compare what would actually play.
                    // Follow RePlayOS's attract playlist is an overlay too.
                    // (Compared field by field, borrowed: two copies of
                    // the whole settings here cost the display core.)
                    let set_now = runner.overlay_set(&settings, sched.effective_set(&settings));
                    let set_next = runner.overlay_set(&next, sched.effective_set(&next));
                    let needs_reindex = next.platforms != settings.platforms
                        || set_next != set_now
                        || next.shuffle != settings.shuffle;
                    let tz_changed = next.tz != settings.tz || next.tz_name != settings.tz_name;
                    // (Night mode by the sun follows the location at once.)
                    let place_changed = next.location != settings.location;

                    // A platform filter that would leave the playlist empty
                    // is refused before anything is saved. The build is the
                    // only count there is, so the new playlist is built
                    // first. If that build fails in any way the settings are
                    // not verified and nothing is saved: the previous
                    // playlist is built again (its `.idx` was just replaced:
                    // another ~6 s on the stock card), or, when the build
                    // needs a fresh heap (`NeedsFreshHeap` set
                    // REBOOT_PENDING), the restart after this reply comes
                    // back on the old settings, which are still in NVS.
                    let mut prebuilt = None;
                    if needs_reindex
                        && CARD_READY.load(Ordering::Relaxed)
                        && !next.platform_list().is_empty()
                        && (next.platforms != settings.platforms || set_next != set_now)
                    {
                        let tried =
                            replay(&mut engine, &next, &sched, &mut runner, false, &status, &mut canvas);
                        if let Err(e) = &tried {
                            let restart = reboot_pending().is_some();
                            let back = if restart {
                                Ok(Applied::unchanged(0))
                            } else {
                                replay(&mut engine, &settings, &sched, &mut runner, false, &status, &mut canvas)
                            };
                            log::warn!(
                                "config: platforms '{}' in {} not verified ({e}); refused, nothing saved, previous playlist back: {back:?}",
                                next.platforms,
                                nvs_config::manifest_path_for(set_next)
                            );
                            let msg = if e.ends_with(NO_ENTRIES) {
                                format!("{} \"{}\"; nothing was saved", state::FILTER_EMPTY, next.platforms.trim())
                            } else if restart {
                                "the new playlist needs a restart to be built; restarting on the previous settings, nothing was saved".to_string()
                            } else {
                                format!("the new playlist could not be built ({e}); nothing was saved")
                            };
                            let _ = reply.send(Err(msg));
                            continue;
                        }
                        prebuilt = Some(tried);
                    }

                    match save_settings(&mut nvs_config, &next, &mut unsaved, formula_on && !sched.off()) {
                        Err(e) => {
                            if prebuilt.is_some() {
                                // Playing what was not saved: back to what was.
                                let _ = replay(
                                    &mut engine,
                                    &settings,
                                    &sched,
                                    &mut runner,
                                    false,
                                    &status,
                                    &mut canvas,
                                );
                            }
                            let _ = reply.send(Err(format!("saving settings: {e:#}")));
                        }
                        Ok(()) => {
                            let look_changed = next.look_formula != settings.look_formula;
                            settings = next;
                            // Remote control's playlist, in force now: into
                            // the shared copy at once (its handler writes
                            // nothing; a refused one never gets there).
                            #[cfg(feature = "connect")]
                            if only_set {
                                state::share_applied(&shared_settings, seq, None, Some(&settings.set));
                            }
                            // (The handler puts its copy in the shared
                            // settings once this replies: no clone and no
                            // lock here, on the display core.)
                            if look_changed {
                                let shown = match engine.as_mut() {
                                    Some(e) => e.display_mut(&mut canvas),
                                    None => &mut canvas,
                                };
                                looks.set_saved(&settings.look_formula, shown);
                                // Drawn (or taken off) at once, whatever
                                // the GIF does.
                                if !sched.off() && engine.is_some() {
                                    repaint_look(&mut looks, &mut panel, engine.as_mut(), &mut canvas, epoch.elapsed());
                                }
                            }
                            if let Some(op) = panel_op {
                                match tuner.apply(op, epoch.elapsed()) {
                                    Ok(fx) => {
                                        let pending = match (tuner.trial, tuner.staged) {
                                            (Some(t), _) => format!("on trial until {} s", t.until.as_secs()),
                                            (None, Some(st)) => format!("{} staged for the next boot", st.to_nvs()),
                                            (None, None) if tuner.restart_needed() => "a restart applies the rest".into(),
                                            (None, None) => "nothing pending".into(),
                                        };
                                        log::info!(
                                            "panel timing: {op:?} -> running {}, saved {}, {pending}",
                                            tuner.running.to_nvs(),
                                            tuner.saved.to_nvs()
                                        );
                                        panel_effects(fx, &tuner, &mut panel, &mut nvs_config, &status);
                                    }
                                    Err(e) => log::warn!("panel timing: {e}"),
                                }
                            }
                            // Brightness and dwell apply to what is on screen
                            // right now; a filter, set or order change means a
                            // new catalog — rebuilt in place, never a reboot.
                            // (Under safe start's ceiling while it lasts: a
                            // lower brightness applies now, a higher one when
                            // it ends.)
                            panel.set_max_brightness(safe.ceiling(settings.max_brightness));
                            if !sched.off() {
                                panel.set_brightness(sched.brightness(&settings));
                            }
                            // The tint and the glow: the panel repainted
                            // at once if what it shows no longer matches
                            // (a dark panel is repainted when it lights).
                            panel.set_sync(settings.panel_sync, settings.panel_split);
                            #[cfg(feature = "psi")]
                            opendmd_core::fx_psi::set_jit(settings.formula_jit);
                            if panel.set_display(settings.look, settings.glow) && !sched.off() {
                                repaint_look(&mut looks, &mut panel, engine.as_mut(), &mut canvas, epoch.elapsed());
                            }
                            state::GLOW_HELD.store(panel.glow_bytes() > 0, Ordering::Relaxed);
                            if let Some(e) = engine.as_mut() {
                                e.set_dwell(dwell_policy(&settings));
                                e.set_transition(settings.transition);
                                // Night mode with the builder newly allowed:
                                // it wants the paused file's heap.
                                if sched.off()
                                    && settings.auto_prepare != nvs_config::AutoPrepare::Off
                                {
                                    e.drop_current(&mut canvas);
                                }
                            }
                            if place_changed {
                                sched.sun_end = None;
                                sched.dirty = true;
                            }
                            if tz_changed {
                                clock::set_timezone(&settings.tz, &settings.tz_name);
                                status.lock().unwrap().tz_name = tz_label(&settings);
                                sched.dirty = true;
                                log::info!(
                                    "time: zone {} ({}), local time {}",
                                    settings.tz_name,
                                    settings.tz,
                                    clock::hhmm_now().unwrap_or_else(|| "not set yet".into())
                                );
                            }
                            // (The "config applied" line is the handler's,
                            // on CPU0: formatting it here cost the display
                            // core time before the next frame.)
                            let outcome = if let Some(built) = prebuilt {
                                // Built above, before the save.
                                built
                            } else if needs_reindex && !CARD_READY.load(Ordering::Relaxed) {
                                // No card yet: saved, and the playlist the
                                // card brings is built with it (the
                                // handover compares, the boot task reads
                                // the settings when a late card mounts).
                                Ok(Applied::unchanged(0))
                            } else if needs_reindex {
                                // A current `.idx` for the new set/filter is
                                // reused; anything else is rebuilt.
                                replay(
                                    &mut engine,
                                    &settings,
                                    &sched,
                                    &mut runner,
                                    false,
                                    &status,
                                    &mut canvas,
                                )
                            } else {
                                Ok(Applied::unchanged(
                                    engine.as_ref().map_or(0, |e| e.catalog_len()),
                                ))
                            };
                            let _ = reply.send(outcome.map(|a| Applied { seq, ..a }));
                        }
                    }
                }
                Command::Reindex(reply) => {
                    // Forced: the caller asked, perhaps because the manifest
                    // was edited off-device with its length unchanged.
                    let outcome = replay(
                        &mut engine,
                        &settings,
                        &sched,
                        &mut runner,
                        true,
                        &status,
                        &mut canvas,
                    );
                    log::info!("reindex requested over HTTP: {outcome:?}");
                    let _ = reply.send(outcome);
                }
                Command::InstallManifest { temp, dest, reply } => {
                    // (Before the handover the card is the boot task's.)
                    if !CARD_READY.load(Ordering::Relaxed) {
                        let _ = reply.send(Err(CARD_NOT_READY.to_string()));
                        continue;
                    }
                    // The engine may hold `dest` and `dest.idx` open, and FAT
                    // must not have an open file replaced under it — so drop it
                    // first. Then the sidecar rule: the stale `.idx` is deleted
                    // *before* the new manifest lands (see
                    // `files::remove_index_beside` for why that order), and the
                    // index is rebuilt if this is the manifest in play.
                    // Compared with the manifest actually in play.
                    let active = files::same_card_path(&status.lock().unwrap().manifest, &dest);
                    if active {
                        retire(&mut engine, &mut canvas);
                    }
                    let outcome = files::remove_index_beside(&dest)
                        .and_then(|()| files::replace(&temp, &dest))
                        .map_err(|e| {
                            let _ = std::fs::remove_file(&temp);
                            format!("{e:#}")
                        })
                        .and_then(|()| {
                            if active {
                                replay(
                                    &mut engine,
                                    &settings,
                                    &sched,
                                    &mut runner,
                                    true,
                                    &status,
                                    &mut canvas,
                                )
                            } else {
                                Ok(Applied::unchanged(
                                    engine.as_ref().map_or(0, |e| e.catalog_len()),
                                ))
                            }
                        });
                    log::info!("manifest installed at {dest} (active={active}): {outcome:?}");
                    let _ = reply.send(outcome);
                }
                Command::InstallMeta { temp, dest, reply } => {
                    if !CARD_READY.load(Ordering::Relaxed) {
                        let _ = reply.send(Err(CARD_NOT_READY.to_string()));
                        continue;
                    }
                    // The same sequence as a manifest install: the index
                    // carries the resolved overrides and this file's
                    // fingerprint, so it goes first, and the playlist in
                    // play is rebuilt (the engine, which has the index open,
                    // dropped before that).
                    let Some(manifest) = files::meta_manifest(&dest) else {
                        if let Some(t) = &temp {
                            let _ = std::fs::remove_file(t);
                        }
                        let _ =
                            reply.send(Err(format!("{dest} is not a playlist's overrides file")));
                        continue;
                    };
                    let (active, on_screen) = {
                        let s = status.lock().unwrap();
                        (files::same_card_path(&s.manifest, &manifest), s.path.clone())
                    };
                    if active {
                        retire(&mut engine, &mut canvas);
                    }
                    let outcome = files::remove_index_beside(&manifest)
                        .and_then(|()| match &temp {
                            Some(t) => files::replace(t, &dest),
                            None => match std::fs::remove_file(&dest) {
                                Err(e) if e.kind() != std::io::ErrorKind::NotFound => {
                                    Err(anyhow::anyhow!("removing {dest}: {e}"))
                                }
                                _ => Ok(()),
                            },
                        })
                        .map_err(|e| {
                            if let Some(t) = &temp {
                                let _ = std::fs::remove_file(t);
                            }
                            format!("{e:#}")
                        })
                        .and_then(|()| {
                            if active {
                                replay(
                                    &mut engine,
                                    &settings,
                                    &sched,
                                    &mut runner,
                                    false,
                                    &status,
                                    &mut canvas,
                                )
                            } else {
                                Ok(Applied::unchanged(
                                    engine.as_ref().map_or(0, |e| e.catalog_len()),
                                ))
                            }
                        });
                    // The GIF on screen carries on (starting over), so a
                    // favourite tapped on Now doesn't jump the panel to
                    // another one. (One kept on screen: the rebuild played
                    // it again, kept: `carry_kept`.)
                    let carried = status.lock().unwrap().carry.is_some();
                    if active && outcome.is_ok() && !carried && !on_screen.is_empty() && !on_screen.starts_with('@') {
                        if let Err(e) = play_now(engine.as_mut(), &on_screen, epoch.elapsed(), None, &mut || false) {
                            log::warn!("overrides: {on_screen} did not carry on: {e:?}");
                        }
                    }
                    log::info!(
                        "overrides {} at {dest} (playlist {manifest}, active={active}): {outcome:?}",
                        if temp.is_some() { "installed" } else { "removed" }
                    );
                    let _ = reply.send(outcome);
                }
                Command::SetSchedule { json, parsed, reply } => {
                    // Parsed by the handler; no copy of the settings here.
                    let before = std::mem::replace(&mut settings.schedule, json);
                    match save_settings(&mut nvs_config, &settings, &mut unsaved, formula_on && !sched.off()) {
                        Err(e) => {
                            settings.schedule = before;
                            let _ = reply.send(Err(format!("saving the schedule: {e:#}")));
                        }
                        Ok(()) => {
                            sched.schedule = *parsed;
                            sched.sun_end = None;
                            sched.dirty = true;
                            let _ = reply.send(Ok(Applied::unchanged(
                                engine.as_ref().map_or(0, |e| e.catalog_len()),
                            )));
                        }
                    }
                }
                Command::Wake { minutes, reply } => {
                    let minutes = minutes.min(config::WAKE_MAX_MINUTES);
                    if minutes == 0 {
                        sched.wake_until = None;
                        sched.wake_label = None;
                        log::info!("schedule: wake cancelled, schedule back in force");
                    } else {
                        sched.wake_until =
                            Some(Instant::now() + Duration::from_secs(u64::from(minutes) * 60));
                        sched.wake_label = clock::hhmm_in(minutes);
                        log::info!(
                            "schedule: woken for {minutes} min (until {})",
                            sched.wake_label.as_deref().unwrap_or("?")
                        );
                    }
                    sched.dirty = true;
                    status.lock().unwrap().wake_until = sched.wake_label.clone();
                    let _ = reply.send(Ok(Applied::unchanged(
                        engine.as_ref().map_or(0, |e| e.catalog_len()),
                    )));
                }
                #[cfg(feature = "connect")]
                Command::RemoteConfig { brightness: v, reply } => {
                    if !reply.claim() {
                        continue;
                    }
                    if v > settings.max_brightness {
                        let _ = reply.send(Err("brightness over the ceiling".into()));
                        continue;
                    }
                    settings.brightness = v;
                    if !sched.off() && ptest.is_none() {
                        panel.set_brightness(sched.brightness(&settings));
                    }
                    // In force now: into the shared copy at once (a u8,
                    // one short lock), stamped so an earlier LAN change
                    // committed after it does not put the old one back.
                    state::share_applied(&shared_settings, state::next_apply_seq(), Some(v), None);
                    remote_dirty = Some(Instant::now());
                    // A planned restart meanwhile writes them first.
                    SETTINGS_UNSAVED.store(true, Ordering::Relaxed);
                    let _ = reply.send(Ok(Applied::unchanged(engine.as_ref().map_or(0, |e| e.catalog_len()))));
                }
                #[cfg(feature = "connect")]
                Command::ConnectScreen(screen) => {
                    // (A window's QR code goes by itself a little after its
                    // time, should the worker not say so.)
                    cx_screen = screen.map(|s| {
                        let for_ = match *s {
                            connect::Screen::Pair(_) => connect::PAIR_TTL + Duration::from_secs(5),
                            connect::Screen::Added(_) => connect::ADDED_FOR,
                        };
                        (s, Instant::now() + for_)
                    });
                    cx_redraw = true;
                }
                #[cfg(feature = "connect")]
                Command::ConnectStore { what, reply } => {
                    if !reply.claim() {
                        continue;
                    }
                    let r = nvs_config
                        .connect_store(&what)
                        .map(|()| Applied::unchanged(engine.as_ref().map_or(0, |e| e.catalog_len())))
                        .map_err(|e| format!("saving Remote control: {e:#}"));
                    let _ = reply.send(r);
                }
                Command::Follow(event) => {
                    let was_context = runner.context().is_some();
                    let todo = runner.handle(event, engine.as_mut(), sched.off(), epoch.elapsed());
                    follow_todo(
                        todo,
                        was_context,
                        &mut engine,
                        &settings,
                        &sched,
                        &mut runner,
                        &status,
                        &mut canvas,
                    );
                }
                Command::PanelTest { setting, reply } => {
                    if !reply.claim() {
                        continue;
                    }
                    let refused = setting.and_then(|s| panel_test::refusal(s, &tuner, sched.off()));
                    let outcome = match (setting, refused) {
                        (Some(_), Some(why)) => Err(why.to_string()),
                        (Some(s), None) => {
                            if ptest.is_none() {
                                // The file on screen goes (its decoder's heap
                                // back; the next one opens after the test),
                                // the picture is kept to put back (a paused
                                // file is not redrawn), and the patterns go
                                // out untinted, unglowed.
                                if let Some(e) = engine.as_mut() {
                                    e.drop_current(&mut canvas);
                                }
                                ptest_saved = snapshot(&canvas);
                                panel.set_display(Look::Colour, GlowLevel::Off);
                                // The formula look's buffers back too; it is
                                // drawn afresh when the playlist resumes.
                                looks.release(&mut canvas);
                            }
                            let t = PanelTest::start(s, tuner.running, epoch.elapsed());
                            log::info!(
                                "panel test: {} A {} / B {} for {} s",
                                s.name(),
                                t.a.to_nvs(),
                                t.b.to_nvs(),
                                panel_test::LIMIT.as_secs()
                            );
                            ptest = Some(t);
                            Ok(Applied::unchanged(0))
                        }
                        (None, _) => {
                            end_panel_test(&mut ptest, &mut ptest_saved, &mut panel, &mut canvas, &settings, "stopped");
                            Ok(Applied::unchanged(0))
                        }
                    };
                    let _ = reply.send(outcome);
                }
            }
        }
        // The look's Formula saved anew or deleted (`formula_look::
        // file_changed`, one relaxed load): built again from its `.psb`, or
        // taken off with `look_formula` cleared (the handler cleared the
        // shared copy and the card's; NVS gets it when nothing races).
        let changed = match formula_look::CHANGED.load(Ordering::Relaxed) {
            0 => 0,
            _ => formula_look::CHANGED.swap(0, Ordering::Relaxed),
        };
        // (Or built again after a build short of memory, a second on.)
        if (changed != 0 && formula_look::on_card(&settings.look_formula)) || looks.retry_due() {
            handled = true;
            // Only if it still names the Formula deleted (a config change
            // may have picked another meanwhile; then it is just built again).
            let gone = (changed == formula_look::GONE)
                .then(|| formula_look::gone_for(&settings.look_formula))
                .flatten();
            if let Some(gone) = gone {
                settings.look_formula.clear();
                unsaved = true;
                SETTINGS_UNSAVED.store(true, Ordering::Relaxed);
                // The shared copy too, if it still names it (the handler
                // cleared it; this holds whatever came after).
                if let Ok(mut s) = shared_settings.lock() {
                    if formula_look::names(&s.look_formula, &gone) {
                        s.look_formula.clear();
                    }
                }
            }
            let shown = match engine.as_mut() {
                Some(e) => e.display_mut(&mut canvas),
                None => &mut canvas,
            };
            looks.set_saved(&settings.look_formula, shown);
            if !sched.off() && engine.is_some() {
                repaint_look(&mut looks, &mut panel, engine.as_mut(), &mut canvas, epoch.elapsed());
            }
        }
        // The start-up show's Formula deleted (`formula_look::file_changed`
        // cleared the shared copy and the card's): this task's and NVS's
        // too, if it still names that file.
        if formula_look::BOOT_GONE.load(Ordering::Relaxed) && formula_look::BOOT_GONE.swap(false, Ordering::Relaxed) {
            handled = true;
            if let Some(gone) = formula_look::boot_gone_for(&settings.boot_formula) {
                settings.boot_formula.clear();
                unsaved = true;
                SETTINGS_UNSAVED.store(true, Ordering::Relaxed);
                if let Ok(mut s) = shared_settings.lock() {
                    if formula_look::names(&s.boot_formula, &gone) {
                        s.boot_formula.clear();
                    }
                }
            }
        }
        // A command may have drawn (a play, a look, a setting, the panel
        // test) under Remote control's screen, which stays up: drawn again.
        #[cfg(feature = "connect")]
        if handled && show::connect_stage(update_shown) {
            cx_redraw = true;
        }
        if handled {
            use std::sync::atomic::Ordering::Relaxed;
            let took = uclock::since(cmd_t0);
            state::CMD_LOOPS.fetch_add(1, Relaxed);
            state::CMD_US.fetch_add(took, Relaxed);
            state::CMD_MAX_US.fetch_max(took, Relaxed);
        }

        // Follow RePlayOS's sequence: the next step once the engine has
        // finished the one on screen (it holds the last frame meanwhile).
        // A firmware update's stage (one relaxed load); not over night
        // mode's dark panel.
        let update = if sched.off() { show::NO_UPDATE } else { show::update_stage() };
        // Remote control's screen, when no update's is up.
        #[cfg(feature = "connect")]
        let update = {
            if cx_screen.as_ref().is_some_and(|(_, until)| Instant::now() >= *until) {
                cx_screen = None;
            }
            match cx_screen.as_ref().map(|(s, _)| &**s) {
                Some(s) if update == show::NO_UPDATE && !sched.off() => match s {
                    connect::Screen::Pair(_) => show::CONNECT_PAIR,
                    connect::Screen::Added(_) => show::CONNECT_ADDED,
                },
                _ => update,
            }
        };
        let updating = update != show::NO_UPDATE || update_shown != show::NO_UPDATE;
        if runner.in_sequence() && !sched.off() && ptest.is_none() && !updating {
            if let Some(e) = engine.as_mut() {
                let todo = runner.advance(e, epoch.elapsed());
                follow_todo(
                    todo,
                    false,
                    &mut engine,
                    &settings,
                    &sched,
                    &mut runner,
                    &status,
                    &mut canvas,
                );
            }
        }

        // The schedule: at most once a second look at the clock, and act only
        // when the local minute (or the schedule, zone or a wake) changed.
        if let Some(next) = sched.poll(settings.location).filter(|_| !updating) {
            // A change (night mode's dark panel, a rule's playlist or
            // brightness) ends the panel test first, then applies.
            end_panel_test(&mut ptest, &mut ptest_saved, &mut panel, &mut canvas, &settings, "a schedule change");
            apply_schedule(
                next,
                &mut sched,
                &mut runner,
                &settings,
                &mut engine,
                &mut panel,
                &mut canvas,
                &status,
                epoch.elapsed(),
            );
        }

        // Only after every reply above has been sent.
        if let Some(why) = reboot_pending() {
            reboot_to_apply(why);
        }

        // A firmware update coming in: its still message instead of
        // anything else, until it fails (playback resumes) or the restart.
        if updating {
            if update != show::NO_UPDATE && update_shown == show::NO_UPDATE {
                end_panel_test(&mut ptest, &mut ptest_saved, &mut panel, &mut canvas, &settings, "a firmware update");
            }
            let was_shown = update_shown;
            let had_saved = update_saved.is_some();
            #[cfg(feature = "connect")]
            let cx_draw = |c: &mut Canvas| match cx_screen.as_ref().map(|(s, _)| &**s) {
                Some(connect::Screen::Pair(q)) => opendmd_core::connect::screen::pair(c, q),
                Some(connect::Screen::Added(l)) => opendmd_core::connect::screen::added(c, l),
                None => c.clear(),
            };
            #[cfg(feature = "connect")]
            let other: Option<&dyn Fn(&mut Canvas)> = Some(&cx_draw);
            #[cfg(not(feature = "connect"))]
            let other: Option<&dyn Fn(&mut Canvas)> = None;
            #[cfg(feature = "connect")]
            let qr_bright = opendmd_core::connect::screen::PAIR_BRIGHTNESS.min(settings.max_brightness);
            #[cfg(not(feature = "connect"))]
            let qr_bright = 0;
            #[cfg(feature = "connect")]
            let redraw = std::mem::take(&mut cx_redraw);
            #[cfg(not(feature = "connect"))]
            let redraw = false;
            update_screen(
                update,
                &mut update_shown,
                &mut update_saved,
                engine.as_mut(),
                &mut panel,
                &mut canvas,
                &mut looks,
                &settings,
                other,
                redraw,
                sched.brightness(&settings),
                qr_bright,
            );
            // An emulator image says what the panel holds under Remote
            // control's screen whenever it changes (its lane checks that
            // commands never paint over the QR code).
            #[cfg(feature = "connect-test")]
            if show::connect_stage(update_shown) {
                let crc = canvas_crc(&canvas);
                let b = panel.brightness();
                let look = panel.look();
                if cx_logged != Some((crc, b, look)) {
                    cx_logged = Some((crc, b, look));
                    log::info!("remote control screen: canvas {crc:08x}, brightness {b}, look {look:?}");
                }
            } else {
                cx_logged = None;
            }
            if was_shown == show::NO_UPDATE && update_shown != show::NO_UPDATE {
                let mut s = status.lock().unwrap();
                update_named = Some((std::mem::take(&mut s.path), std::mem::take(&mut s.title)));
            } else if was_shown != show::NO_UPDATE && update_shown == show::NO_UPDATE {
                if let (true, Some((path, title))) = (had_saved, update_named.take()) {
                    let mut s = status.lock().unwrap();
                    s.path = path;
                    s.title = title;
                }
                update_named = None;
            }
            if update_shown != show::NO_UPDATE {
                fresh = true;
                if let Ok(mut s) = status.try_lock() {
                    s.uptime_secs = epoch.elapsed().as_secs();
                    s.heap_free = free_heap();
                }
                thread::sleep(config::OFF_SLEEP);
                continue;
            }
        }

        // A clock change lost the card's SPI device (`cardspeed`): no
        // transfer can reach it again, so restart (at 20 MHz in `fast`:
        // the record is in RTC memory).
        if cardspeed::dead() {
            log::error!("microSD: SPI device lost; restarting");
            restart_for_card(Reason::CardLost);
        }

        // The panel-timing test: its pictures and live timing instead of
        // the engine or the status card (neither is ticked, so nothing goes
        // into Recently played), until it is stopped or its time is up.
        // After the schedule and the reboot check: a schedule change ends
        // it (above), and a pending restart is not held up.
        if let Some(t) = ptest.as_mut() {
            match t.step(epoch.elapsed()) {
                panel_test::Step::Draw {
                    pattern,
                    side,
                    timing,
                    ..
                } => {
                    panel.set_live_timing(&timing.effective());
                    panel_test::draw(&mut canvas, pattern, side);
                    panel.blit(&mut canvas);
                }
                panel_test::Step::Wait(_) => {}
                panel_test::Step::End => {
                    end_panel_test(&mut ptest, &mut ptest_saved, &mut panel, &mut canvas, &settings, "time is up")
                }
            }
            if ptest.is_some() {
                fresh = true;
                if let Ok(mut s) = status.lock() {
                    s.uptime_secs = epoch.elapsed().as_secs();
                    s.heap_free = free_heap();
                }
                thread::sleep(config::OFF_SLEEP);
                continue;
            }
        }

        // The card is failing (`sdhealth`): restart, or stop playing.
        if sdhealth::tripped() {
            if let Some(c) = card.as_ref().filter(|_| !card_dead) {
                card_failed(c, &mut nvs_config, &status);
                // Still here: no restart left. Let go of the card's files.
                // (The cache builder backs off from card errors by itself.)
                retire(&mut engine, &mut canvas);
                card_dead = true;
            }
        }
        // A command (a playlist change, `play`) may have built a new engine
        // on the stopped card since: let it go again.
        if card_dead && engine.is_some() {
            retire(&mut engine, &mut canvas);
        }

        // The boot task's news: no card for now, or the card and its
        // playlist — taken over once the show has run its minimum.
        // The boot task may ask for the start-up Formula's heap.
        screen.heed();
        if let Some(rx) = boot_rx.as_ref().filter(|_| pending.is_none()) {
            match rx.try_recv() {
                Ok(boot::Event::NoCard) => {
                    screen.no_card();
                    // The probe's card-free sections (psi_probe::run_nocard).
                    #[cfg(feature = "psi-probe")]
                    psi_probe::run_nocard();
                }
                #[cfg(feature = "psi")]
                Ok(boot::Event::Formula(f)) => {
                    let (path, psb) = *f;
                    screen.card_formula(&path, psb);
                    show::CARD_SEEN.store(true, Ordering::Relaxed);
                }
                Ok(boot::Event::Ready(h)) => {
                    screen.ready();
                    pending = Some(h);
                    boot_rx = None;
                }
                Err(_) => {}
            }
        }
        if let Some(h) = pending.take_if(|_| screen.may_end()) {
            let boot::Handover {
                card: mounted,
                built,
                manifest,
                platforms,
                index_ms,
                healed_set,
                settings: card_settings,
            } = *h;
            card = Some(mounted);
            heapmap::cp("handover to the player");
            // The card's settings (`settings_card`): those that differ from
            // what was in force applied now, live (no flash: nothing that
            // matches is touched). The playlist below follows `settings`.
            if let Some(new) = card_settings {
                adopt_card_settings(&mut settings, new, &mut panel, &safe, &mut sched, &status);
                // NVS gets them too (its copy is what boots until the card
                // is read): when nothing races, as any change.
                unsaved = true;
                SETTINGS_UNSAVED.store(true, Ordering::Relaxed);
            }
            // The Psi probe, now that the card is ours (its report goes
            // there) and the httpd and the network are up (see psi_probe).
            #[cfg(feature = "psi-probe")]
            psi_probe::run(config::SD_MOUNT);
            #[cfg(feature = "paint-probe")]
            paint_probe::run(config::SD_MOUNT);
            CARD_READY.store(true, Ordering::Relaxed);
            fatidx::mounted();
            // A look kept on the card was set before the card was there.
            if formula_look::on_card(&settings.look_formula) {
                looks.set_saved(&settings.look_formula, &mut canvas);
            }
            // A card at full speed in `fast` with no record: read it for a
            // while soon (`cardspeed`), on a task of its own. Here, where
            // the card becomes the player's (the probe checks that).
            cardspeed::probe_soon(config::SD_PROBE_DELAY);
            // The saved playlist would not open: forget it (NVS is ours).
            if healed_set.is_some_and(|set| set == settings.set) {
                settings.set.clear();
                if let Err(e) = nvs_config.save(&settings) {
                    log::error!("clearing the set in NVS failed ({e:#}); the default plays for this boot only");
                }
                // (The shared copy's playlist only: whatever else a LAN
                // change put there stays.)
                state::share_applied(&shared_settings, state::next_apply_seq(), None, Some(""));
                settings_card::save_soon(shared_settings.clone());
            }
            // Still what should play? A schedule rule, Follow RePlayOS or
            // a filter change since the boot task read the settings means
            // another playlist: built here, the card being ours now.
            let eff = runner.overlay(sched.effective(&settings));
            let same = runner.context().is_none()
                && files::same_card_path(&eff.manifest_path(), &manifest)
                && eff.platforms == platforms;
            let outcome = if same {
                status.lock().unwrap().manifest = manifest.clone();
                // The boot task opened the playlist before the card was
                // ours, so through FatFs (`fatidx::open_catalog_file`):
                // every next-file lookup would wait for the volume lock,
                // which a save holds for up to a second on a slow card
                // (a test board, 2026-11-03: a 949 ms catalog lookup at a
                // switch). Opened again now, read raw (the `.idx` it built
                // or checked is reused: a few ms).
                // Only a playlist with its `.idx` on the card (loaded or
                // built at boot) is opened again, and only by loading that
                // `.idx` (`reopen_catalog`: never a write, never the in-RAM
                // build, which needs a fresh heap); the boot's catalog is
                // kept until the new one is open, and kept if it is not.
                let reopen = fatidx::catalog_fatfs()
                    && matches!(&built, Ok((_, _, IndexSource::Loaded | IndexSource::Built)));
                let built = if reopen {
                    let before = fatidx::catalog_reopening();
                    let t = Instant::now();
                    match reopen_catalog(&manifest, &build_filter(&eff)) {
                        Ok(again) => {
                            log::info!(
                                "playlist: opened again after the handover in {} ms, read {}",
                                t.elapsed().as_millis(),
                                if fatidx::catalog_fatfs() { "through FatFs still" } else { "raw" }
                            );
                            drop(built);
                            Ok(again)
                        }
                        Err(e) => {
                            log::warn!("playlist: not opened again after the handover ({e:#}); read through FatFs");
                            fatidx::catalog_restore(before);
                            built
                        }
                    }
                } else {
                    built
                };
                finish_build(&mut engine, &eff, &manifest, built, index_ms, &status)
            } else {
                drop(built);
                replay(
                    &mut engine,
                    &settings,
                    &sched,
                    &mut runner,
                    false,
                    &status,
                    &mut canvas,
                )
            };
            if let Err(e) = &outcome {
                screen.playlist_problem(e);
            }
            last_build_try = Some(Instant::now());
            screen.handed_over(engine.is_some());
            heapmap::cp("engine built (playlist open)");
        }

        // 2. No engine: the start-up show or the status card (booting, no
        //    card, nothing to play on it, a card that failed), and the
        //    playlist tried again every so often.
        let Some(eng) = engine.as_mut() else {
            fresh = true;
            cache_builder::publish(
                cache_builder::Pace::Stop(cache_builder::Reason::NoPlaylist),
                settings.auto_prepare,
            );
            // The card failed with no restart left: nothing plays. One
            // restart once the budget's window has run out.
            if card_dead && sdhealth::window_left_ms() == 0 {
                log::error!("microSD: the card-failure window has run out; restarting to try the card again");
                sdhealth::restart_after_window();
                restart_for_card(Reason::CardRetry);
            }
            // The card, and nothing playing from it: the playlist again
            // every `RETRY_INTERVAL` (the status card says why meanwhile).
            if card.is_some()
                && !card_dead
                && last_build_try.is_none_or(|t| t.elapsed() >= config::RETRY_INTERVAL)
            {
                last_build_try = Some(Instant::now());
                let eff = sched.effective(&settings);
                match replay(
                    &mut engine,
                    &settings,
                    &sched,
                    &mut runner,
                    false,
                    &status,
                    &mut canvas,
                ) {
                    Ok(_) => {
                        screen.handed_over(true);
                        continue;
                    }
                    Err(e) => {
                        screen.playlist_problem(&e);
                        // A schedule rule's playlist that will not build is
                        // set aside (until the rule changes) and the saved
                        // one plays.
                        if eff.set != settings.set {
                            log::warn!(
                                "schedule: playlist '{}' will not open; playing the saved one",
                                eff.set
                            );
                            sched.broken_set = Some(eff.set.clone());
                            sched.publish(&status);
                            last_build_try = None;
                            continue;
                        }
                        // The set may have gone missing under us (deleted
                        // off-device, card swapped): fall back to the default
                        // at once rather than retrying a manifest that is not
                        // there.
                        if heal_missing_set(&mut settings, &mut nvs_config) {
                            state::share_applied(&shared_settings, state::next_apply_seq(), None, Some(&settings.set));
                            settings_card::save_soon(shared_settings.clone());
                            last_build_try = None;
                            continue;
                        }
                    }
                }
            }
            // A status card goes up as it is: the formula look is drawn
            // afresh when a playlist plays again.
            looks.redraw();
            let wait = if sched.off() {
                // Night mode "off": the panel stays dark.
                panel.glow_settle();
                config::OFF_SLEEP
            } else {
                let problem = if card_dead {
                    Some(CARD_FAILING)
                } else {
                    card.is_some().then_some(screen.playlist_note)
                };
                let wait = screen.frame(&mut panel, &mut canvas, &status, problem);
                if screen.drawn() {
                    FRAME_SHOWN.store(true, Ordering::Relaxed);
                }
                wait
            };
            if let Ok(mut s) = status.try_lock() {
                s.uptime_secs = epoch.elapsed().as_secs();
                s.heap_free = free_heap();
            }
            thread::sleep(wait);
            continue;
        };

        screen.playing();

        // 3. One frame. What the loop did since the last sleep ended is
        //    the frame's `other` (less the heartbeat's `log`, and any card
        //    work a command did, which is `open`/`read`): see `frametime`.
        let entries = eng.catalog_len();
        probe::tick_begin();
        let (pre_open, pre_read) = frametime::take();
        let pre_card = crate::cardspeed::take_player();
        let pre_split = crate::fatidx::take_open_split();
        let pre_builder = crate::cache_builder::take_opening_wait();
        let pre_catalog = frametime::take_catalog();
        let tick_start = uclock::now_us();
        panel::note_tick(tick_start as u32);
        if fresh {
            fresh = false;
            (woke, wake_us, log_us) = (tick_start, 0, 0);
        }
        let pre_us = uclock::span(woke, tick_start);
        let tick_now = epoch.at(tick_start);
        let due_in_us = if probe::ENABLED {
            eng.frame_due()
                .map(|d| d.as_micros() as i64 - tick_now.as_micros() as i64)
        } else {
            None
        };
        probe::tick_due(due_in_us);
        // The file's frame this tick is for (the probe's start time).
        #[cfg(feature = "psi-probe")]
        let due_before = eng.frame_due();
        // Night mode "off": the panel is dark and nothing is decoded.
        let off = sched.off();
        if off {
            pace::FORMULA_ON.store(false, Ordering::Relaxed);
        }
        // Racing the beam: a Formula's frame this tick may
        // write its pairs as it draws them — not under the glow or a
        // formula look (each composites the whole picture) nor while a
        // transition runs (its steps are paced whole); `fx_psi` also
        // leaves out a Formula's first frame and its JIT trial.
        #[cfg(feature = "psi")]
        arm_beam(off, &panel, &looks, eng);
        // A dissolve begun before an upload came in (the gate cuts those
        // after it) ends now, its 24 KB given back before the upload's
        // frames pile up: in the emulator's bursts the lowest heaps (14.7
        // and 19.8 KB, under the 20 KB bound) were each the dissolve of a
        // switch just before the first upload, still running beside it.
        // Uploads only, as the gate (no download ends one). The finished
        // picture goes up at once: `finish_transition` only marks what the
        // panel is owed, and a still or a slow GIF's next frame may be
        // seconds away, the half-dissolved blend on the panel meanwhile.
        // The same with a formula look held and several downloads at once
        // (as `transition_gate`): the dissolve ends, so the look can be
        // given back at this pass's end if the heap has a cause.
        let look_crowded = formula_look::HELD.load(Ordering::Relaxed) && crate::stream::several_at_once();
        if eng.is_transitioning() && (look_crowded || crate::stream::uploads_within(config::UPLOAD_QUIET_S)) {
            eng.finish_transition(&mut canvas);
            if look_crowded {
                TRANSITIONS_CUT_LOOK.fetch_add(1, Ordering::Relaxed);
            } else {
                TRANSITIONS_CUT_UPLOAD.fetch_add(1, Ordering::Relaxed);
            }
            // (Over a formula look already held: its picture, which takes
            // nothing new; never one that would take its buffers now.)
            if formula_look::HELD.load(Ordering::Relaxed) {
                let pic = looks.apply(epoch.elapsed(), eng.display_mut(&mut canvas), 0, &mut panel, Budget::NONE);
                panel.blit(pic);
            } else {
                panel.blit(eng.display_mut(&mut canvas));
            }
        }
        // A streamed look: a Formula's frames held for the stream, and
        // the look's own frames between the file's (a Formula's or a
        // GIF's) only with room for their paced stream before the next
        // (`look_over`), else riding on them. (Over GIFs the room was a
        // render and a blit's: a look frame a few ms before a GIF frame
        // had no time to wait for the scan, gave up and tore, 1-2% of the
        // streamed frames while shuffling a pack, 1.1.0-cue.5;
        // `fx_psi`'s `gifs_under_a_streamed_look_never_tear`.) After the
        // cut above: a transition ended there leaves this tick the room
        // of no transition.
        #[cfg(feature = "psi")]
        let look_over_room = look_over(off, &panel, &looks, eng);
        #[cfg(not(feature = "psi"))]
        let look_over_room: Option<Duration> = None;
        // (The look's frame due at `d`, drawn no sooner than `at`: room for
        // it before the file's next frame.)
        let look_fits = |d: Duration, at: Duration, file: Option<Duration>| {
            look_over_room.is_none_or(|r| file.is_none_or(|f| f.saturating_sub(d.max(at)) >= r))
        };
        // A rebuilt engine's in-order place (`resume`), before its first
        // tick: here, the loop's own depth, not the rebuild's.
        resume_engine(eng);
        // What was kept before a rebuild of this playlist, kept again.
        carry_kept(eng, &mut canvas, epoch.elapsed(), &status);
        // A turn ending this tick opens the next file (a stall with no
        // blit): a raced Formula's bottom rows waiting for its next frame
        // go up first, paced within a refresh. Once a turn's end (a kept
        // file's end stays in the past, a lingering one's frames go on).
        // Its last frames before go whole (nothing left waiting at the
        // end), and so do those while the next file is stepped ahead (its
        // steps run after the frame, before the loop's sleep: a pass would
        // run late into them).
        if !off
            && (eng.turn_end().is_some_and(|e| e > tick_now && e <= tick_now + TURN_WHOLE)
                || eng.ahead_due(tick_now).is_some())
        {
            panel.beam_whole_next(1);
        }
        // How late this tick is for the frame due (the grid keeps its
        // times: the next frame is due that much sooner after this one).
        panel.beam_set_behind(eng.frame_due().map_or(0, |d| us(tick_now.saturating_sub(d))));
        if let Some(end) = eng.turn_end().filter(|&e| !off && e <= tick_now && !eng.is_lingering()) {
            let key = end.as_millis() as u32 | 1;
            if SETTLED_TURN.swap(key, Ordering::Relaxed) != key {
                let refresh = panel::refresh_us() + 1_000;
                panel.beam_settle(eng.display_mut(&mut canvas), Budget::frame(refresh), true);
            }
        }
        let outcome = if off {
            TickOutcome::Idle
        } else {
            eng.tick(tick_now, &mut canvas)?
        };
        // The FAT index's build works only while the player needs nothing
        // of the card or the heap (night mode "off": nothing decoded); a
        // build that has had no window for a while asks the turns for one
        // (short GIFs that play once give none).
        if off {
            fatidx::set_quiet(Duration::from_secs(60), Duration::from_secs(60));
        } else {
            fatidx::set_quiet(eng.quiet_for(tick_now), eng.quiet_loose_for(tick_now));
        }
        eng.set_quiet_wanted(fatidx::quiet_wanted());
        let mut tick_us = uclock::since(tick_start);
        let (open_us, read_us) = frametime::take();
        let card_io = crate::cardspeed::take_player();
        let open_split = crate::fatidx::take_open_split();
        let builder_wait = crate::cache_builder::take_opening_wait();
        let catalog_us = frametime::take_catalog();
        floor.sample();
        // What goes to /api/status from this frame: the file's position
        // (content time, see `NowPlaying::elapsed`) and frame number, when the
        // frame went up and when the next is due — all values the loop holds
        // anyway, published with the fields below in the lock step 4 already
        // takes. The browser's preview syncs its clock to these.
        let mut shown = None;
        let mut exhausted = false;
        let mut judged = None;
        // The next frame's due time, when this iteration may step the next
        // file ahead after it (a file frame on time, no transition).
        let mut slot = None;
        let sleep_for = match outcome {
            TickOutcome::Frame {
                playing,
                started: is_new,
                next_frame_at,
                transitioning,
            } => {
                // The composited picture while a transition runs.
                if is_new {
                    // The glow's copy may fit now if it did not before.
                    panel.glow_retry();
                    // The editor's formula goes once the playlist moves on,
                    // and the one it sent with it.
                    // (And whether the GIF has a Formula of its own: read
                    // once this frame is up, `load_gif` below.)
                    looks.started(playing.ordinal, &playing.path, eng.display_mut(&mut canvas));
                    if !opendmd_core::synth::is_sent(&playing.path) {
                        opendmd_core::synth::set_sent(None);
                    }
                }
                // The formula look over it (its time is the frame's
                // `decode`, with the decoding the governor counts it with).
                // Not while a transition runs: the look's own frames ride
                // on its steps then, and the step's compositing counted as
                // decoding held the look at half its rate for a few
                // seconds after most dissolves (a test panel: 20% of the time
                // at 40 ms frames, against 7% when they were drawn between
                // the steps, timed alone).
                let look_start = uclock::now_us();
                let decode_us = if transitioning {
                    0
                } else {
                    tick_us.saturating_sub(open_us)
                };
                #[cfg(feature = "psi-probe")]
                let look_on = looks.avg_us() > 0;
                // A GIF's own Formula follows the GIF's frames (a
                // transition's steps are not the file's frames: the same
                // frame count, ignored).
                looks.frame(&playing, epoch.at(look_start));
                // (A look streamed to the panel writes its rows as it draws
                // them, paced as the blit below would be: the same budget.)
                let look_left = us(next_frame_at.saturating_sub(tick_now))
                    .saturating_sub(uclock::span(tick_start, uclock::now_us()));
                // (Its stream waits as it must, `Budget::held`: a
                // Formula's frame is held on the refresh grid for it,
                // `fx_psi::set_look_over`; a GIF's frame or a transition's
                // step running late waits for the scan as long as it must
                // (two refreshes at most, `scan::stream_fit_us`: up to ~16
                // ms at 125 Hz), late, never written unpaced and torn.)
                #[cfg(feature = "psi")]
                let _ = opendmd_core::fx_psi::take_look_held();
                let look_budget = Budget::held(look_left);
                let pic = looks.apply(epoch.at(look_start), eng.display_mut(&mut canvas), decode_us, &mut panel, look_budget);
                tick_us += uclock::since(look_start).saturating_sub(formula_look::stream_wait_us()) + std::mem::take(&mut look_us);
                // With `panel_sync` the blit may wait for the scan, as
                // long as that leaves the next frame on time (`scan::Budget`).
                // (A raced Formula frame wrote its pairs in the tick: the
                // canvas is clean and the blit returns at once.)
                formula_on = opendmd_core::synth::is_formula(&playing.path)
                    || opendmd_core::synth::formula_file(&playing.path).is_some();
                pace::FORMULA_ON.store(formula_on && !off, Ordering::Relaxed);
                let decoded = (playing.ordinal, playing.frame) != published;
                let blit_start = uclock::now_us();
                let left_us = us(next_frame_at.saturating_sub(tick_now))
                    .saturating_sub(uclock::span(tick_start, blit_start));
                let blit_px = panel.blit_within(pic, Budget::frame(left_us));
                // The blit's own time: a wait for the scan (`panel_sync`,
                // inside the frame's slack) is not part of it.
                let blit_us = uclock::since(blit_start).saturating_sub(panel.last_wait_us());
                last_frame_at = Some(epoch.elapsed());
                // Settings held a minute while a Formula plays: written now,
                // with the frame just sent on screen (`save_hold`); a frame
                // late for it counts as `settings`.
                let mut settings_us = 0;
                let display = opendmd_core::save_hold::Display {
                    formula: formula_on,
                    dark: off,
                    paused: false,
                    engine: true,
                    last_frame: last_frame_at,
                };
                // (The write stalls the loop. With a raced Formula's bottom
                // rows waiting, for its next frame or its second pass,
                // its next frame goes whole first and the write waits for
                // it: nothing waits then, as with the split off.)
                let beam_waits = unsaved && panel.beam_waiting();
                if beam_waits && save_hold.due(epoch.elapsed(), display, true) {
                    panel.beam_whole_next(1);
                } else if unsaved && save_hold.due(epoch.elapsed(), display, true) {
                    let t = uclock::now_us();
                    flush_settings(&mut nvs_config, &settings, &mut unsaved);
                    save_hold.written();
                    #[cfg(feature = "psi")]
                    opendmd_core::fx_psi::note_settings_write();
                    settings_us = uclock::since(t);
                    // (A raced Formula's next frames come late off the
                    // write's stall: whole, no pass to run into the
                    // catch-up.)
                    panel.beam_whole_next(2);
                }
                #[cfg(feature = "psi-probe")]
                let fx = opendmd_core::synth::is_formula(&playing.path);
                let free = free_heap();
                floor.note(free);
                FRAME_SHOWN.store(true, Ordering::Relaxed);
                // The loop's own lines (a GIF started, a heap low-water
                // mark) are logged here: formatted into the log ring, not
                // written to the UART (`logring`).
                let log_start = uclock::now_us();
                if is_new {
                    started = playing.ordinal;
                    // (A virtual file — Follow RePlayOS's cards — opened
                    // nothing: the last open was the previous file's.)
                    let served = if opendmd_core::synth::is_virtual(&playing.path) {
                        None
                    } else {
                        sd::take_last()
                    };
                    current_prepared = match served {
                        Some(sd::Served::Prepared { .. } | sd::Served::Ahead { .. }) => true,
                        // A playlist line naming a copy under `cache/`.
                        Some(sd::Served::Direct) => matches!(
                            opendmd_core::layout::classify(&playing.path),
                            opendmd_core::layout::Prepared::Direct
                        ),
                        _ => false,
                    };
                    log_started(playing.ordinal, &playing.path, served);
                    resume::started(playing.index, &playing.path, eng.in_order());
                    misslog::switched();
                    probe::switch_frame(tick_us, eng.started_ahead());
                }
                // Attribute every new low-water mark to the GIF on screen, so
                // a heap regression names the file that caused it.
                if floor.min + 2048 < low_water {
                    log::warn!(
                        "heap low-water {low_water} B -> {} B during [{}] {}",
                        floor.min,
                        playing.ordinal,
                        playing.path
                    );
                    low_water = floor.min;
                }
                let judged_at = uclock::now_us();
                let post_log_us = uclock::span(log_start, judged_at);
                // Hold the frame for its GIF delay. Read the clock again,
                // because the blit itself took time.
                let now = epoch.at(judged_at);
                judged = Some(judged_at);
                if is_new {
                    first_shown = Some(now);
                }
                // The deadline is the file's next frame. A transition step
                // in between (`next_frame_at` is then earlier) is not one:
                // a step a few ms late shows nothing different, and if its
                // work makes the file's frame late, that frame counts.
                let deadline = eng.frame_due().unwrap_or(next_frame_at).max(next_frame_at);
                if probe::ENABLED {
                    let times = probe::FrameTimes {
                        tick_us,
                        blit_us,
                        blit_px,
                        log_us: post_log_us,
                        work_us: now.saturating_sub(tick_now).as_micros() as u32,
                        delay_ms: next_frame_at.saturating_sub(tick_now).as_millis() as u64,
                        due_in_us: due_in_us.unwrap_or(0),
                    };
                    let late_ms =
                        (now > deadline).then(|| now.saturating_sub(deadline).as_millis() as u64);
                    probe::frame(&times, late_ms, is_new, &playing.path);
                    probe::transition_frame(transitioning, decoded, &times, free);
                }
                // The file's position moves only with its own frames, and
                // its hold is its own delay, not a transition step's.
                if decoded {
                    published = (playing.ordinal, playing.frame);
                    let due = eng.frame_due().unwrap_or(next_frame_at);
                    shown = Some((playing.elapsed, playing.frame, now, due));
                }
                if is_new {
                    new_file = Some(playing);
                }
                if decoded && !transitioning && now < deadline {
                    slot = Some(deadline);
                }
                // roadprobe: a Formula's frame on its schedule, phase by phase.
                #[cfg(feature = "psi-probe")]
                if (fx || look_on) && decoded && !transitioning && !is_new {
                    let wait = panel.last_wait_us();
                    let start = due_before.map_or(0, |d| us(tick_now.saturating_sub(d)));
                    let post = uclock::since(blit_start).saturating_sub(blit_us + wait);
                    psi_probe::play::note([wake_us, pre_us, start, tick_us, blit_us, wait, post, blit_px], now > deadline);
                }
                let glow_between = std::mem::take(&mut glow_us);
                // A dot fading (glow), or the formula look's own frame:
                // wake for its next step. (Not the look's while a
                // transition runs: its steps draw the look.)
                let glow_wait = panel.glow_wait().map(|w| w.max(Duration::from_millis(1)));
                let look_wait = looks
                    .due(transitioning)
                    .filter(|&d| look_fits(d, now, eng.frame_due()))
                    .map(|d| d.saturating_sub(now).max(Duration::from_millis(1)));
                let glow_wait = match (glow_wait, look_wait) {
                    (Some(a), Some(b)) => Some(a.min(b)),
                    (a, b) => a.or(b),
                };
                match next_frame_at.checked_sub(now) {
                    Some(remaining) => glow_wait.map_or(remaining, |w| remaining.min(w)),
                    None if now <= deadline => config::catchup_sleep(),
                    None => {
                        // Already late. This is the acceptance metric: count it
                        // and remember the worst, then yield a tick so the
                        // watchdog and every other task get their turn.
                        deadline_misses += 1;
                        // The card's Formulas' compiles wait a moment.
                        #[cfg(feature = "psi")]
                        card_formulas::note_late();
                        let late = now.saturating_sub(deadline).as_millis() as u64;
                        worst_lateness_ms = worst_lateness_ms.max(late);
                        let phases = frametime::Phases {
                            wake: wake_us,
                            log: log_us + post_log_us,
                            other: pre_us.saturating_sub(log_us + pre_open + pre_read),
                            open: pre_open + open_us,
                            read: pre_read + read_us,
                            decode: tick_us.saturating_sub(open_us + read_us),
                            // Glow steps between frames count as blit.
                            blit: blit_us + glow_between,
                            settings: settings_us,
                            transitioning,
                        };
                        let when = frametime::when(
                            is_new,
                            transitioning,
                            first_shown.map(|t| now.saturating_sub(t)),
                        );
                        misses.record(phases.cause(), late, when);
                        let (advance_us, step_us) = opendmd_core::engine::tick_split();
                        misslog::note(misslog::Miss {
                            late_ms: late,
                            cause: phases.cause() as usize,
                            phases: [phases.open, phases.read, phases.decode, phases.blit, phases.log, phases.other, phases.wake, phases.settings],
                            transitioning,
                            advance_us,
                            step_us,
                            at_s: now.as_secs(),
                            card_wait_us: pre_card.0 + card_io.0,
                            card_xfer_us: pre_card.1 + card_io.1,
                            kind: eng.playing_kind(),
                            open_index_us: pre_split.0 + open_split.0,
                            open_path_us: pre_split.1 + open_split.1,
                            open_builder_us: pre_builder + builder_wait,
                            open_catalog_us: pre_catalog + catalog_us,
                            net: misslog::net_now(),
                            heap: free_heap(),
                        });
                        // A frame a person could see late while the builder
                        // drips, or at the GIF change that stopped it: hold
                        // the drip off for a while.
                        if opendmd_core::auto_prepare::counts(late)
                            && cache_builder::dripped_within(config::BUILDER_DRIP_BLAME)
                        {
                            let hold = drip_guard.late_frame(now);
                            cache_builder::note_late_hold();
                            log::info!(
                                "cache builder: a frame {late} ms late while preparing slowly; drip held off {} s (#{} in a row)",
                                hold.as_secs(),
                                drip_guard.trips()
                            );
                        }
                        config::catchup_sleep()
                    }
                }
            }
            TickOutcome::Idle if off => config::OFF_SLEEP,
            TickOutcome::Idle => {
                // A raced Formula's bottom rows still waiting for a frame
                // that has not come (paused, stopped): up once overdue
                // (`panel_split`, `scan::Split`), never past the next frame.
                let settle = eng.frame_due().map_or(Budget::NONE, |d| {
                    Budget::frame(us(d.saturating_sub(epoch.elapsed())))
                });
                panel.beam_settle(eng.display_mut(&mut canvas), settle, false);
                // A turn over, waiting on its last frame for the next
                // file's steps ahead: they run after this, up to the
                // linger's end (no frame is due before it).
                if eng.is_lingering() {
                    slot = eng.frame_due();
                }
                // Between frames: the formula look's own frame, if one is
                // due (not while paused: the picture holds; not while a
                // transition runs: its steps, at most 20 ms apart, draw
                // the look, its own frames included — drawn here too, a
                // dissolve's next step drew every row again and ran past
                // the file's frame), then the glow's next step.
                // A GIF frame due before the look's frame and its blit
                // could be done: the frame draws the look anyway.
                let at = epoch.elapsed();
                let transitioning = eng.is_transitioning();
                // (Under a streamed look, room for the look's paced stream
                // too: `look_over`.)
                // (Without Formulas `look_over_room` is always None.)
                #[cfg_attr(not(feature = "psi"), allow(clippy::unnecessary_literal_unwrap))]
                let room = look_over_room.unwrap_or(Duration::from_micros(u64::from(looks.avg_us()) + LOOK_BLIT_US));
                let file_soon = eng.frame_due().is_some_and(|d| d.saturating_sub(at) < room);
                if !eng.is_paused()
                    && !file_soon
                    && looks.due(transitioning).is_some_and(|d| d <= at)
                {
                    let t = uclock::now_us();
                    // (Streamed, paced to the scan while that leaves the
                    // file's next frame on time.)
                    let budget = eng
                        .frame_due()
                        .map_or(Budget::NONE, |d| Budget::frame(us(d.saturating_sub(at))));
                    let pic = looks.apply(at, eng.display_mut(&mut canvas), 0, &mut panel, budget);
                    panel.blit(pic);
                    look_us += uclock::since(t).saturating_sub(formula_look::stream_wait_us());
                }
                // (Synchronised, it may wait for the scan as long as that
                // leaves the next frame on time.)
                let budget = eng.frame_due().map_or(Budget::NONE, |d| {
                    Budget::frame(us(d.saturating_sub(epoch.elapsed())))
                });
                glow_us += panel.glow_tick(looks.shown(eng.display(&canvas)), budget);
                // A wake before the file's frame (a glow step's) sleeps no
                // further than the frame: a flat 5 ms made it up to 5 ms
                // late, which nothing counted.
                let due = eng.frame_due().filter(|_| !eng.is_paused());
                let look_due = looks
                    .due(transitioning)
                    .filter(|&d| !eng.is_paused() && look_fits(d, epoch.elapsed(), eng.frame_due()));
                let due = match (due, look_due) {
                    (Some(a), Some(b)) => Some(a.min(b)),
                    (a, b) => a.or(b),
                };
                match due.and_then(|d| d.checked_sub(epoch.elapsed())) {
                    Some(left) if !left.is_zero() => left.min(config::IDLE_SLEEP),
                    _ => config::IDLE_SLEEP,
                }
            }
            TickOutcome::Exhausted => {
                // (Nothing left to play: a raced Formula's waiting bottom
                // rows up now.)
                panel.beam_settle(eng.display_mut(&mut canvas), Budget::NONE, true);
                log::error!(
                    "playlist exhausted — nothing opened. Reshuffling in {}s",
                    config::RETRY_INTERVAL.as_secs()
                );
                exhausted = true;
                config::RETRY_INTERVAL
            }
        };

        let judged = judged.unwrap_or_else(uclock::now_us);

        // A GIF's own Formula, read now that the GIF's frame is up (its
        // first frame never waits for it; the Formula joins at the GIF's
        // position, in step), or found again after its files changed; or
        // the setting's look back for a file without one. Not during a
        // transition (it waits).
        if looks.gif_pending() && !off {
            let ordinal = eng.ordinal();
            let transitioning = eng.is_transitioning();
            looks.after_frame(ordinal, transitioning, eng.display_mut(&mut canvas));
        }

        // The next file, ahead: a held copy let go on a card error or low
        // heap; then the steps that fit before the next frame (`ahead.rs`).
        ahead::guard(eng);
        if let Some(deadline) = slot.filter(|_| !off) {
            ahead::between_frames(eng, deadline, &epoch);
        }

        // Nothing moving (paused, or dark): once the fade is over the
        // glow's 12 KB goes back (the builder works at full speed now).
        if off || eng.is_paused() {
            panel.glow_settle();
        }
        // Paused, the fade over: the look's buffers go (the panel keeps its
        // picture; the next frame takes them again and draws every row).
        if eng.is_paused() && panel.glow_wait().is_none() {
            looks.let_go();
        }
        // The panel dark: the formula look's buffers go back too.
        if off {
            looks.release(eng.display_mut(&mut canvas));
        }
        // And whenever the heap runs low: the network side comes first.
        if panel.glow_yield(looks.shown(eng.display(&canvas))) {
            log::info!(
                "glow: heap low ({} B free), its copy given back",
                free_heap()
            );
        }
        state::GLOW_HELD.store(panel.glow_bytes() > 0, Ordering::Relaxed);
        // Then the formula look's buffers.
        let transitioning = eng.is_transitioning();
        state::TRANSITIONING.store(transitioning, Ordering::Relaxed);
        // The formula look's for a cause (an upload, a refusal for heap,
        // the heap under the line with a download under way or for a
        // while, or under the floor, `opendmd_core::heap_hold`): the
        // network side comes first. A passing dip (a status read) is
        // ridden out.
        let net = opendmd_core::heap_hold::Net {
            upload: crate::stream::uploads_within(config::HOLD_UPLOAD_S),
            download: crate::stream::transfers() > 0,
            refused: crate::stream::refused_within(config::HOLD_UPLOAD_S),
        };
        if let Some((cause, was, low)) = looks.yield_heap(eng.display_mut(&mut canvas), transitioning, net) {
            log::info!(
                "formula look: given back for {} ({} B free, {} B after, largest {} B; lowest while held {} B); back {} s after the last cause",
                cause.name(),
                was,
                free_heap(),
                state::largest_free_block(),
                low,
                config::HOLD_CALM.as_secs()
            );
        }

        // The cache builder's pace for what the panel is doing now.
        cache_builder::publish(
            builder_pace(&settings, off, eng, current_prepared, first_shown, drip_guard.held(epoch.elapsed()), epoch.elapsed()),
            settings.auto_prepare,
        );

        // 4. Publish, before the sleep, so a status read during the frame's
        //    hold sees the frame that is on the glass. Cheap fields only: the
        //    strings move when a GIF starts. Never waited for: an
        //    `/api/status` on CPU0 holds the lock while it writes its JSON,
        //    and the display must not wait on CPU0 (the next frame publishes).
        let publish = status.try_lock();
        if publish.is_err() {
            state::PUBLISH_SKIPPED.fetch_add(1, Ordering::Relaxed);
        }
        if let Ok(mut s) = publish {
            s.uptime_secs = epoch.elapsed().as_secs();
            s.entries = entries;
            s.heap_free = free_heap();
            s.heap_floor = floor.min;
            s.heap_floor_at = floor.at;
            s.deadline_misses = deadline_misses;
            s.worst_lateness_ms = worst_lateness_ms;
            s.misses = misses;
            if let Some(playing) = new_file.take() {
                s.recent.started(&playing.path);
                // Any other start ends what was kept (`opendmd_core::keep`).
                use opendmd_core::keep::{Event, Fate};
                if s.kept.as_ref().is_some_and(|k| k.fate(Event::Started { ordinal: playing.ordinal }) == Fate::Ends) {
                    s.kept = None;
                }
                s.ordinal = playing.ordinal;
                s.path = playing.path;
                s.title = playing.title.into();
                s.gifs_started = playing.ordinal;
                s.seed = seed_on_screen(eng);
            }
            if let Some((elapsed, frame, at, due)) = shown {
                s.frame_elapsed = elapsed;
                s.frame = frame;
                s.frame_shown_at = at;
                s.frame_due_at = due;
            }
            // What plays next: the strings move only when the pick changes.
            let next = eng.ahead_path().map_or("", |(p, _)| p);
            if s.next != next {
                s.next.clear();
                // (An inline Formula's is long: tried again next frame.)
                if s.next.try_reserve(next.len()).is_ok() {
                    s.next.push_str(next);
                }
            }
        }

        // The sleep should end at `judged + sleep_for`; anything after that
        // (publishing above, preemption on CPU1) is the next frame's `wake`.
        let planned = uclock::after(judged, sleep_for);
        // (On time: `wake`. Before road-cost a whole-tick `thread::sleep`,
        // ~0.9 ms late on average; and of `sleep_for` from here unless the
        // next file had been stepped ahead, so publishing came on top.)
        // A raced Formula's second pass (`panel_split`): its bursts in
        // this sleep, never past its end (what is left then goes up with
        // the next frame).
        // Not once the next frame is due (the loop is behind: the rest
        // goes up with that frame), and a command's kick ends the sleep
        // there (the pass goes on next time round).
        let mut kicked = false;
        while uclock::now_us() < planned {
            let Some(w) = panel.beam_pass(&mut canvas) else { break };
            if uclock::now_us() > planned {
                panel.beam_pass_overran();
                break;
            }
            let at = uclock::after(uclock::now_us(), w);
            if at >= planned {
                break;
            }
            if wake::nap_until(waker.as_ref(), at) {
                kicked = true;
                break;
            }
        }
        if !kicked {
            wake::sleep_until(waker.as_ref(), planned);
        }
        woke = uclock::now_us();
        wake_us = uclock::span(planned, woke);
        log_us = 0;
        if exhausted {
            // The index is still good: reseed and rewind, don't re-read.
            eng.reset(random_seed());
        } else if shown.is_some() {
            floor.sample();
        }

        if uclock::elapsed(last_heartbeat) >= config::HEARTBEAT_INTERVAL {
            last_heartbeat = uclock::now_us();
            heartbeat(
                &mut panel,
                &status,
                started,
                &floor,
                deadline_misses,
                worst_lateness_ms,
                &misses,
                // (Made only when the heap has room for the whole line.)
                &|| sched.summary() + &follow::summary() + &ahead::summary(Some(eng)),
            );
            log_us = uclock::since(last_heartbeat);
        }
    }
}

/// Act on what Follow RePlayOS's runner asked for: a rebuild onto the
/// context index or the overlay's playlist — skipped when that is the
/// playlist already playing (a mode change that does not change it).
#[allow(clippy::too_many_arguments)]
fn follow_todo(
    todo: follow::Todo,
    was_context: bool,
    engine: &mut Option<Engine>,
    settings: &Settings,
    sched: &Scheduling,
    runner: &mut follow::Runner,
    status: &Mutex<Status>,
    canvas: &mut Canvas,
) {
    if todo != follow::Todo::Rebuild {
        return;
    }
    if runner.context().is_none() && !was_context {
        let base = sched.effective(settings);
        let playing = status.lock().unwrap().manifest.clone();
        let same = files::same_card_path(&runner.overlay(base).manifest_path(), &playing);
        if engine.is_some() && same {
            return;
        }
    }
    let outcome = replay(engine, settings, sched, runner, false, status, canvas);
    if let Err(e) = outcome {
        log::warn!("follow: rebuild failed: {e}");
    }
}

/// Rebuild what should be playing now: Follow RePlayOS's context index when
/// the runner is on one, else the saved settings under the schedule's and
/// then Follow's overlays (the attract playlist). A context that will not
/// open, or an attract playlist that will not build, is set aside and the
/// next thing down plays.
#[allow(clippy::too_many_arguments)]
fn replay(
    engine: &mut Option<Engine>,
    settings: &Settings,
    sched: &Scheduling,
    runner: &mut follow::Runner,
    force: bool,
    status: &Mutex<Status>,
    canvas: &mut Canvas,
) -> Result<Applied, String> {
    let base = sched.effective(settings);
    if let Some(ctx) = runner.context().cloned() {
        match rebuild_context(engine, &base, &ctx, status, canvas) {
            Ok(a) => return Ok(a),
            Err(e) => {
                log::warn!(
                    "follow: context {} will not play ({e}); attract instead",
                    ctx.index
                );
                runner.context_failed();
            }
        }
    }
    let eff = runner.overlay(base.clone());
    let outcome = rebuild(engine, &eff, force, status, canvas);
    if outcome.is_err() && eff.set != base.set {
        log::warn!(
            "follow: attract playlist '{}' will not open; playing the usual one",
            eff.set
        );
        runner.attract_failed();
        return rebuild(engine, &base, force, status, canvas);
    }
    outcome
}

/// Rebuild the engine over a Follow RePlayOS context index — built (and
/// checked) by the network worker, so this only opens two files and reads
/// the weights back: milliseconds, between frames.
fn rebuild_context(
    engine: &mut Option<Engine>,
    settings: &Settings,
    ctx: &follow::Context,
    status: &Mutex<Status>,
    canvas: &mut Canvas,
) -> Result<Applied, String> {
    if !CARD_READY.load(Ordering::Relaxed) {
        return Err(CARD_NOT_READY.to_string());
    }
    cache_builder::publish(
        cache_builder::Pace::Stop(cache_builder::Reason::Reindex),
        settings.auto_prepare,
    );
    retire(engine, canvas);
    {
        let mut s = status.lock().unwrap();
        // Follow RePlayOS's playlist: another one, so what was kept ends.
        s.kept = None;
        s.carry = None;
        s.manifest = ctx.manifest.clone();
        s.index_state = "building";
    }
    let started = Instant::now();
    let built = (|| -> Result<(Engine, Overrides)> {
        let manifest =
            fatidx::open_catalog_file(&ctx.manifest).with_context(|| format!("opening {}", ctx.manifest))?;
        let index = fatidx::open_catalog_file(&ctx.index).with_context(|| format!("opening {}", ctx.index))?;
        let mut catalog = IndexedCatalog::open(manifest, index)?;
        let ov = catalog.overrides()?;
        // Its own no-repeat window, so a small set of matches can cycle.
        let window = opendmd_core::follow::context_window(ov.len());
        Ok((engine_over(Box::new(catalog), &ctx.index, &ov, settings, window), ov))
    })();
    let outcome = match built {
        Ok((e, ov)) if e.catalog_len() > 0 => {
            let entries = e.catalog_len();
            log::info!(
                "follow: playing context {} ({entries} entries, {} weighted, no-repeat window {}) in {} ms, heap {} B free",
                ctx.index,
                ov.len(),
                opendmd_core::follow::context_window(ov.len()),
                started.elapsed().as_millis(),
                free_heap()
            );
            *engine = Some(e);
            state::INDEX_IN_RAM.store(false, Ordering::Relaxed);
            Ok(Applied {
                entries,
                index: Some(IndexSource::Loaded),
                index_ms: started.elapsed().as_millis() as u64,
                overrides: ov.len(),
                seq: 0,
            })
        }
        Ok(_) => Err(format!("{} is empty", ctx.index)),
        Err(e) => Err(format!("{e:#}")),
    };
    let mut s = status.lock().unwrap();
    s.entries = outcome.as_ref().map_or(0, |a| a.entries);
    s.overrides = outcome.as_ref().map_or(0, |a| a.overrides);
    s.index_state = if outcome.is_ok() {
        "ready"
    } else {
        "unavailable"
    };
    outcome
}

/// How fast the cache builder may work while the panel does what it is
/// doing (`opendmd_core::auto_prepare::pace`): full speed while nothing
/// animates (night mode "off", or paused); with `auto_prepare` = `always`,
/// a slow drip while a prepared file plays, bar a GIF change (a transition:
/// its 24 KB and the builder's ~63 KB do not both fit; the new file's
/// first `SWITCH_WINDOW` after `first_shown`) and a hold after a late frame
/// (`late_hold`); otherwise not at all. The builder adds its own conditions
/// (heap, transfers, the player opening a file).
fn builder_pace(
    settings: &Settings,
    off: bool,
    eng: &Engine,
    current_prepared: bool,
    first_shown: Option<Duration>,
    late_hold: bool,
    now: Duration,
) -> cache_builder::Pace {
    use cache_builder::{Pace, Reason};
    use opendmd_core::auto_prepare::{self as ap, Hold};
    let panel = ap::Panel {
        dark: off,
        paused: eng.is_paused(),
        transitioning: eng.is_transitioning(),
        settling: first_shown.is_none_or(|t| now.saturating_sub(t) < ap::SWITCH_WINDOW),
        prepared: current_prepared,
    };
    match ap::pace(settings.auto_prepare, panel, late_hold) {
        ap::Pace::Full => Pace::Full,
        ap::Pace::Drip => Pace::Drip,
        ap::Pace::Stop(Hold::Off) => Pace::Stop(Reason::Off),
        ap::Pace::Stop(Hold::Playing) => Pace::Stop(Reason::Playing),
        ap::Pace::Stop(Hold::Transition) => Pace::Stop(Reason::Transition),
        ap::Pace::Stop(Hold::GifOnScreen) => Pace::Stop(Reason::GifOnScreen),
        ap::Pace::Stop(Hold::LateFrame) => Pace::Stop(Reason::LateFrame),
    }
}

/// The zone as status shows it: its name, or the POSIX string if unnamed.
fn tz_label(settings: &Settings) -> String {
    if settings.tz_name.is_empty() {
        settings.tz.clone()
    } else {
        settings.tz_name.clone()
    }
}

/// The schedule at run time: the parsed rules, what was last decided (and
/// applied), and a manual wake. The saved settings are never changed by it —
/// a rule's playlist or brightness is an overlay ([`Scheduling::effective`])
/// that goes away when the rule ends.
struct Scheduling {
    schedule: Schedule,
    decision: Decision,
    wake_until: Option<Instant>,
    wake_label: Option<String>,
    /// When the schedule was last looked at (µs clock, `uclock`: read
    /// every loop, so not `Instant`).
    last_check: u64,
    last_seen: Option<schedule::LocalTime>,
    /// Night mode by the sun: when the night on now ends (Unix seconds,
    /// `None` past a day: a polar night) and until when that answer holds,
    /// worked out once a night (`schedule::sun_night_end`).
    sun_end: Option<(i64, Option<i64>)>,
    /// Evaluate at the next poll, whatever the minute.
    dirty: bool,
    /// A rule's playlist that would not build: ignored until the decision
    /// changes, so the loop does not retry it every iteration.
    broken_set: Option<String>,
}

impl Scheduling {
    fn new(json: &str) -> Self {
        let schedule = sched::parse(json.as_bytes()).unwrap_or_else(|e| {
            log::warn!("schedule in NVS unusable ({e}); ignoring it");
            Schedule::default()
        });
        Scheduling {
            schedule,
            decision: Decision::default(),
            wake_until: None,
            wake_label: None,
            last_check: uclock::now_us(),
            last_seen: None,
            sun_end: None,
            dirty: true,
            broken_set: None,
        }
    }

    /// The settings that apply now: the saved ones, with the rule's playlist
    /// in place of `set` while a rule chooses one.
    /// [`effective`](Self::effective)'s playlist alone, borrowed: no copy
    /// of the settings (the display core compares a PUT with it).
    fn effective_set<'a>(&'a self, settings: &'a Settings) -> &'a str {
        match &self.decision.set {
            Some(set) if self.broken_set.as_ref() != Some(set) => set,
            _ => &settings.set,
        }
    }

    fn effective(&self, settings: &Settings) -> Settings {
        let mut eff = settings.clone();
        if let Some(set) = &self.decision.set {
            if self.broken_set.as_ref() != Some(set) {
                eff.set = set.clone();
            }
        }
        eff
    }

    /// The level a rule or night mode asks for, under the ceiling.
    fn brightness(&self, settings: &Settings) -> u8 {
        opendmd_core::brightness::effective(
            self.decision.brightness.unwrap_or(settings.brightness),
            settings.max_brightness,
        )
    }

    fn off(&self) -> bool {
        self.decision.mode == schedule::Mode::Off
    }

    /// Night mode by the sun at this minute, for a schedule that has one,
    /// with a location (`place`) and a clock: two positions of the sun, and
    /// once a night the time it ends (up to ~110 of them, a few ms: too
    /// many for every minute on this core).
    #[optimize(size)] // (once a minute)
    #[inline(never)]
    fn sun_now(&mut self, place: Option<Place>) -> Option<SunNow> {
        let offset = self.schedule.sun_offset()?;
        let (place, unix) = (place?, clock::unix_valid()?);
        if !schedule::sun_night(unix, place, offset) {
            self.sun_end = None;
            return Some(SunNow { night: false, until: None });
        }
        let end = match self.sun_end {
            Some((good_until, end)) if unix < good_until => end,
            _ => {
                let end = schedule::sun_night_end(unix, place, offset);
                // (A polar night's "not within a day" is asked again in an hour.)
                self.sun_end = Some((end.unwrap_or(unix + 3600), end));
                end
            }
        };
        Some(SunNow { night: true, until: end.and_then(clock::minute_at) })
    }

    /// A fresh decision, if the minute (or anything else) changed and it
    /// differs from what is applied. Cheap when it is not time to look.
    /// `place`: the saved location, for night mode by the sun.
    fn poll(&mut self, place: Option<Place>) -> Option<Decision> {
        if !self.dirty && uclock::elapsed(self.last_check) < config::SCHEDULE_CHECK {
            return None;
        }
        self.last_check = uclock::now_us();
        if self.wake_until.is_some_and(|t| Instant::now() >= t) {
            log::info!("schedule: wake over, schedule back in force");
            self.wake_until = None;
            self.wake_label = None;
            self.dirty = true;
        }
        let now = clock::local_now();
        if !self.dirty && now == self.last_seen {
            return None;
        }
        self.last_seen = now;
        let forced = std::mem::take(&mut self.dirty);
        let next = match now {
            Some(t) if self.wake_until.is_none() => {
                let sun = self.sun_now(place);
                self.schedule.evaluate(t, sun)
            }
            _ => Decision::default(),
        };
        (forced || next != self.decision).then_some(next)
    }

    /// The schedule's fields in status.
    fn publish(&self, status: &Mutex<Status>) {
        let d = &self.decision;
        // `night` for Formulas: the night window has the panel dimmed.
        inputs::night(d.mode == schedule::Mode::Dim);
        let mut s = status.lock().unwrap();
        s.mode = d.mode.as_str();
        s.mode_until = d.mode_until.map(schedule::format_hhmm);
        s.rule = d.rule;
        s.rule_set = d
            .set
            .clone()
            .filter(|set| self.broken_set.as_ref() != Some(set));
        s.rule_until = d.rule.and(d.rule_until).map(schedule::format_hhmm);
        s.wake_until = self.wake_label.clone();
    }

    /// For the heartbeat.
    fn summary(&self) -> String {
        let d = &self.decision;
        let mut out = format!("mode {}", d.mode.as_str());
        if let Some(until) = d.mode_until {
            out += &format!(" until {}", schedule::format_hhmm(until));
        }
        if d.mode == schedule::Mode::Off {
            out += " (panel dark, engine paused)";
        }
        if let Some(r) = d.rule {
            out += &format!(
                ", rule {r} -> '{}' until {}",
                d.set.as_deref().unwrap_or("(saved playlist)"),
                d.rule_until.map(schedule::format_hhmm).unwrap_or_default()
            );
        }
        if let Some(w) = &self.wake_label {
            out += &format!(", woken until {w}");
        }
        out
    }
}

/// Put a new schedule decision into effect: the playlist (rebuilt in place
/// when the rule's differs from what is playing — the panel holds its frame
/// meanwhile, as for any playlist change), the brightness, and night mode's
/// dark panel (cleared, brightness 0; the DMA keeps running) with playback
/// paused. Leaving it repaints the whole canvas at the next frame.
#[allow(clippy::too_many_arguments)]
fn apply_schedule(
    next: Decision,
    sched: &mut Scheduling,
    runner: &mut follow::Runner,
    settings: &Settings,
    engine: &mut Option<Engine>,
    panel: &mut Panel,
    canvas: &mut Canvas,
    status: &Mutex<Status>,
    now: Duration,
) {
    let prev = std::mem::replace(&mut sched.decision, next);
    if prev.set != sched.decision.set {
        sched.broken_set = None;
    }
    let d = sched.decision.clone();
    log::info!(
        "schedule: {} at {}",
        sched.summary(),
        clock::hhmm_now().unwrap_or_else(|| "(clock not set)".into())
    );

    // The playlist — unless Follow RePlayOS has a game on the panel (its
    // overlay wins over a rule's playlist; the attract playlist does too).
    let eff = runner.overlay(sched.effective(settings));
    let playing = status.lock().unwrap().manifest.clone();
    if engine.is_some()
        && runner.mode() != follow::Mode::Game
        && !files::same_card_path(&eff.manifest_path(), &playing)
    {
        log::info!("schedule: playlist {} -> {}", playing, eff.manifest_path());
        if rebuild(engine, &eff, false, status, canvas).is_err() && eff.set != settings.set {
            log::warn!(
                "schedule: playlist '{}' will not open; playing the saved one",
                eff.set
            );
            sched.broken_set = Some(sched.effective(settings).set);
            let _ = replay(engine, settings, sched, runner, false, status, canvas);
        }
    }

    // The panel.
    let was_off = prev.mode == schedule::Mode::Off;
    if d.mode == schedule::Mode::Off {
        if !was_off {
            panel.clear();
            panel.set_brightness(0);
            // What was played by hand ends for the night (`keep`): in the
            // morning the playlist plays, whatever `auto_prepare` says.
            let kept = {
                let mut s = status.lock().unwrap();
                let ordinal = s.ordinal;
                s.kept.take().is_some_and(|k| k.on_screen(ordinal))
            };
            if let Some(e) = engine.as_mut() {
                e.pause(now);
                // The cache builder works at full speed while the panel is
                // dark, and wants the playing file's heap (a GIF's is ~54
                // KB): let the file go. The next one opens when the panel
                // comes back.
                if kept || settings.auto_prepare != nvs_config::AutoPrepare::Off {
                    e.drop_current(canvas);
                }
            }
            log::info!("schedule: night mode, panel dark and playback paused");
        }
    } else {
        if was_off {
            // The DMA buffer was cleared under the canvas: the next frame
            // must repaint all of it, not just what changed.
            canvas.dirty_mut().mark_all();
            if let Some(e) = engine.as_mut() {
                // A transition's output, if one is on display.
                e.display_mut(canvas).dirty_mut().mark_all();
            }
            let user_paused = status.lock().unwrap().paused;
            if let Some(e) = engine.as_mut() {
                if !user_paused {
                    e.resume(now);
                }
            }
            log::info!("schedule: panel back on");
            // A game that started in the dark: straight to its playlist.
            if runner.resume(engine.as_mut()) == follow::Todo::Rebuild {
                let _ = replay(engine, settings, sched, runner, false, status, canvas);
            }
        }
        panel.set_brightness(sched.brightness(settings));
    }
    sched.publish(status);
}

/// The GIF-start line: how `SdSource` served it (the prepared copy or the
/// original) and the heap as it starts. Logged from inside the frame, which
/// only costs the formatting (`logring`), and the heap walk behind
/// `largest_free_block`.
/// `Engine::play_now`, its error as `/api/play` reports it (404 / 415 / 503).
/// `keep`: a kept Formula's one-off dwell (`FormulaKeep::dwell`); `room`: more
/// memory for a Formula short of it (`Engine::play_making_room`).
fn play_now(
    engine: Option<&mut Engine>,
    path: &str,
    now: Duration,
    keep: Option<overrides::Override>,
    room: &mut dyn FnMut() -> bool,
) -> Result<(), PlayError> {
    let Some(e) = engine else {
        return Err(PlayError::NoPlaylist);
    };
    e.play_making_room(path, now, keep, room).map_err(|err| play_error(path, err))
}

fn play_error(path: &str, err: std::io::Error) -> PlayError {
    match err.kind() {
        // A formula's compiler (`fx_psi::io_error`): its sentence alone.
        std::io::ErrorKind::InvalidInput => PlayError::BadFormula(err.to_string()),
        std::io::ErrorKind::InvalidData => PlayError::Unplayable(format!("{}: {err}", short(path))),
        _ => PlayError::NotFound(format!("{}: {err}", short(path))),
    }
}

/// A formula over the formula on screen: in place (`Engine::retune`).
/// `live`: a live edit of it (the governor's level goes on), else another
/// Formula played over it (it starts from its own estimate's level:
/// `fx_psi::Governor::retune`). `None` when either is not a formula; else
/// the frame time it starts at and the one asked (ms), `None` when it was
/// played from nothing instead (no room to compile beside it).
#[cfg(feature = "psi")]
fn retune(
    engine: Option<&mut Engine>,
    path: &str,
    live: bool,
    now: Duration,
    keep: Option<overrides::Override>,
    room: &mut dyn FnMut() -> bool,
) -> Option<Result<Option<(u32, u32)>, PlayError>> {
    use opendmd_core::fx_psi::Retune;
    let how = if live { Retune::Edit } else { Retune::Play };
    let e = engine?;
    // (Not one a probe left: none, if this one was played from nothing.)
    opendmd_core::fx_psi::take_retuned();
    let r = e.retune_making_room(path, now, keep, how, room)?;
    Some(r.map(|()| opendmd_core::fx_psi::take_retuned()).map_err(|e| play_error(path, e)))
}

#[cfg(not(feature = "psi"))]
fn retune(
    _: Option<&mut Engine>,
    _: &str,
    _: bool,
    _: Duration,
    _: Option<overrides::Override>,
    _: &mut dyn FnMut() -> bool,
) -> Option<Result<Option<(u32, u32)>, PlayError>> {
    None
}

/// Before a Formula sent with `/api/play` compiles: a transition still
/// running holds its 24 KB through the compile, which a heavy Formula
/// can't share (a test panel: Neon city sent within 400 ms of a skip,
/// 48 KB free against the 59.6 KB its check asks). It ends now, the file
/// underneath on display (`canvas`, its dirty map what the panel is owed);
/// the Formula gets a transition of its own at its first frame.
fn room_for_formula(engine: Option<&mut Engine>, canvas: &mut Canvas) {
    if let Some(e) = engine.filter(|e| e.is_transitioning()) {
        e.finish_transition(canvas);
    }
}

/// A full push's time, roughly (µs): what an Idle frame of the formula
/// look adds beside its render (a GIF frame due sooner draws it instead).
const LOOK_BLIT_US: u64 = 2_000;

/// Draw the formula look (or, with none, the plain picture) over what is on
/// screen now, every pixel: after a new look, one taken off or a new tint,
/// so a still GIF or a paused one shows it at once.
fn repaint_look(
    looks: &mut formula_look::Looks,
    panel: &mut Panel,
    engine: Option<&mut Engine>,
    canvas: &mut Canvas,
    now: Duration,
) {
    let shown = match engine {
        Some(e) => e.display_mut(canvas),
        None => canvas,
    };
    shown.dirty_mut().mark_all();
    looks.redraw();
    let pic = looks.apply(now, shown, 0, panel, opendmd_core::scan::Budget::NONE);
    panel.blit(pic);
}

/// A path for a log line: a formula's (up to 2 KB) cut to its start.
fn short(path: &str) -> &str {
    let mut n = path.len().min(96);
    while !path.is_char_boundary(n) {
        n -= 1;
    }
    &path[..n]
}

fn log_started(ordinal: u64, path: &str, served: Option<sd::Served>) {
    match ordinal {
        1 => heapmap::cp("gif 1 first frame"),
        2 => heapmap::cp("gif 2 first frame"),
        3 => heapmap::cp("gif 3 first frame"),
        5 => heapmap::cp("gif 5 first frame"),
        10 => heapmap::cp("gif 10 first frame"),
        20 => heapmap::cp("gif 20 first frame"),
        40 => heapmap::cp("gif 40 first frame"),
        _ => {}
    }
    let path = short(path);
    /// How it was served, formatted into the log line (no heap: this runs
    /// on the display task at every GIF's start).
    struct Served<'a>(Option<sd::Served>, &'a str);
    impl core::fmt::Display for Served<'_> {
        fn fmt(&self, f: &mut core::fmt::Formatter) -> core::fmt::Result {
            match self.0 {
                Some(sd::Served::Prepared { try_us }) => {
                    write!(f, "prepared, open {:.1} ms", try_us as f32 / 1000.0)
                }
                Some(sd::Served::Original { miss_us }) => {
                    write!(f, "original, miss {:.1} ms", miss_us as f32 / 1000.0)
                }
                Some(sd::Served::Ahead { try_us }) => {
                    write!(f, "prepared, opened ahead in {:.1} ms", try_us as f32 / 1000.0)
                }
                None if self.1.starts_with('@') => f.write_str("drawn"),
                Some(sd::Served::Direct) | None => f.write_str("as named"),
            }
        }
    }
    log::info!(
        "[{ordinal}] {path} <- {} (heap {} B free, largest block {} B)",
        Served(served, path),
        free_heap(),
        largest_free_block()
    );
}

/// A duration in whole µs, saturated.
fn us(d: Duration) -> u32 {
    d.as_micros().min(u32::MAX as u128) as u32
}

/// 64 bits from the hardware RNG.
fn random_seed() -> u64 {
    // SAFETY: `esp_random()` takes no arguments and has no preconditions once
    // the RF/RNG subsystem is up, which it is by the time `main` runs.
    unsafe { ((esp_idf_sys::esp_random() as u64) << 32) | (esp_idf_sys::esp_random() as u64) }
}

/// Lowest free heap seen since boot, in bytes (internal RAM only on the
/// S3: `state::min_free_heap`).
fn min_free_heap() -> u32 {
    crate::state::min_free_heap()
}

/// Assert that a typed GPIO peripheral really is the pin `config` names.
fn expect_pin<P: Pin>(pin: P, expected: u32, what: &str) -> P {
    assert_eq!(
        pin.pin() as u32,
        expected,
        "{what} is wired to GPIO {expected} (hardware/PINOUT.md) but GPIO {} was handed over",
        pin.pin()
    );
    pin
}

fn build_filter(settings: &Settings) -> Filter {
    let platforms = settings.platform_list();
    let filter = Filter::new();
    if platforms.is_empty() {
        filter
    } else {
        filter.platforms(platforms.iter().map(|s| s.as_str()))
    }
}

fn dwell_policy(settings: &Settings) -> DwellPolicy {
    DwellPolicy {
        min: Duration::from_secs(settings.dwell_min),
        max: Duration::from_secs(settings.dwell_max),
        ..DwellPolicy::default()
    }
}

/// An engine over `catalog` with the settings' order, dwell and transition,
/// `overrides` applied, carrying over the picture on the panel if there is
/// one.
fn engine_over(
    catalog: Box<dyn Catalog + Send>,
    list: &str,
    overrides: &Overrides,
    settings: &Settings,
    no_repeat: usize,
) -> Engine {
    let catalog: Box<dyn Catalog> = if probe::ENABLED {
        Box::new(probe::TimedCatalog(catalog))
    } else {
        catalog
    };
    // The lookup is the card work of choosing the next file: `open` time.
    let catalog: Box<dyn Catalog> = Box::new(frametime::CountedCatalog(catalog, false));
    let mode = if settings.shuffle {
        Mode::Shuffle
    } else {
        Mode::Sequential
    };
    let scheduler = Scheduler::new(catalog.len(), mode, random_seed()).with_no_repeat(no_repeat);
    let mut engine = Engine::new(
        catalog,
        scheduler,
        dwell_policy(settings),
        Box::new(SdSource),
    );
    engine.set_overrides(overrides);
    // In order: on after the entry of this playlist that last started
    // (`resume`), looked for by the main loop before the first tick.
    resume::building(list, &settings.platforms);
    engine.set_transition(settings.transition);
    engine.set_transition_gate(Some(transition_gate));
    // A turn that ends before its next file could be opened ahead (a GIF
    // playing once: its loop's end comes unannounced) waits on its last
    // frame for the steps (`ahead.rs`), up to this.
    engine.set_ahead_linger(config::AHEAD_LINGER);
    if FRAME_SHOWN.load(Ordering::Relaxed) {
        // A playlist change: the panel shows the old playlist's last frame.
        engine.carry_over();
    }
    engine
}

/// Play what a rebuild of the same playlist let go of while it was kept
/// (`Status::carry`, `opendmd_core::keep`), kept again: a new start on the
/// new engine, before its first tick.
#[inline(never)]
fn carry_kept(eng: &mut Engine, canvas: &mut Canvas, now: Duration, status: &Mutex<Status>) {
    let Some(path) = status.lock().unwrap().carry.take() else {
        return;
    };
    if opendmd_core::synth::is_formula(&path) || opendmd_core::synth::formula_file(&path).is_some() {
        room_for_formula(Some(&mut *eng), canvas);
    }
    match eng.play_by_hand(&path, now) {
        Ok(()) => {
            let ordinal = eng.now_playing().map(|p| p.ordinal);
            status.lock().unwrap().kept = ordinal.map(|o| opendmd_core::keep::Kept { ordinal: o, path: path.clone() });
            log::info!("keep: {path} kept across the rebuild");
        }
        Err(e) => log::warn!("keep: {path} could not be played again after the rebuild ({e})"),
    }
}

/// Continue a rebuilt engine's in-order playlist where it left off, if it
/// has a place (`resume::pending`): a look at the mark's index and a few
/// either side (`Engine::resume_at`), at most 17 catalog reads, once.
#[inline(never)]
fn resume_engine(eng: &mut Engine) {
    let Some((mark, step)) = resume::pending() else {
        return;
    };
    let t = uclock::now_us();
    if let Some(at) = eng.resume_at(&mark, step) {
        use opendmd_core::resume::Step;
        let how = match (at.found, step) {
            _ if at.failed => "a read failed: its place",
            (Some(_), Step::Next) => "after the last",
            (Some(_), Step::Replay) => "the last again, it was up briefly",
            (Some(_), Step::Over) => "one past the last, after 2 crash boots",
            (None, _) => "the last gone: its place",
        };
        log::info!(
            "resume: in order at entry {} ({how}, {} read in {} us)",
            at.next,
            at.probes,
            uclock::since(t)
        );
    }
}

/// The fingerprint of the playlist's `.meta` as the index records it:
/// [`NO_META`] when there is none. One small file read.
fn meta_fingerprint(meta: &str) -> u64 {
    match File::open(meta) {
        Ok(f) => overrides::fingerprint(f).unwrap_or_else(|e| {
            log::warn!("{meta}: unreadable ({e}); treating it as changed");
            1
        }),
        Err(_) => NO_META,
    }
}

/// The playlist's `.meta`, parsed for an index build (empty if there is
/// none, or it will not read).
fn read_meta(meta: &str) -> OverrideSet {
    match File::open(meta) {
        Ok(f) => OverrideSet::read(BufReader::with_capacity(512, f)).unwrap_or_else(|e| {
            log::warn!("{meta}: unreadable ({e}); no overrides");
            OverrideSet::new()
        }),
        Err(_) => OverrideSet::new(),
    }
}

/// The playlist for `path` under `filter`, in order of preference:
///
/// 1. **Loaded**: `<path>.idx` exists, its header reads, and
///    [`IndexHeader::is_valid_for`] the manifest's current length, this
///    filter's fingerprint and the playlist's `.meta` fingerprint. Nothing
///    is read but the header and the resolved overrides after the offsets.
///    Skipped when `force` is set.
/// 2. **Built**: one streaming pass over the manifest writes
///    `<path>.idx.tmp` — offsets, and the `.meta` overrides resolved against
///    them in the same pass — which is renamed over `<path>.idx` and opened.
///    Needs ~4 KB of heap (a 1 KB read buffer, a 2 KB write buffer, one
///    line) plus 8 B of key per override for the duration.
/// 3. **In RAM**: the card would not take the file (read-only, full), so the
///    offsets are kept in a `Vec` exactly as before this index existed and the
///    panel still plays. That `Vec` passes through a 64 KB block while it
///    grows, which only exists on a fresh heap — see
///    [`config::IN_RAM_INDEX_MIN_BLOCK`] and [`NeedsFreshHeap`].
///
/// Either way the manifest's `File` stays open inside the catalog; with an
/// index file that is two FATFS handles for the life of the playlist.
/// The playlist at `path` opened again over its current `.idx` (raw reads,
/// now the card is the player's): never a write, never an in-RAM build; an
/// error when the `.idx` is not current (the caller keeps what it has).
fn reopen_catalog(path: &str, filter: &Filter) -> Result<(Box<dyn Catalog + Send>, Overrides, IndexSource)> {
    let manifest = fatidx::open_catalog_file(path).with_context(|| format!("opening {path}"))?;
    let len = manifest.metadata().with_context(|| format!("stat {path}"))?.len();
    let len = u32::try_from(len).with_context(|| format!("{path} is over 4 GB"))?;
    let idx = files::index_path(path);
    let meta_fp = meta_fingerprint(&overrides::meta_path(path));
    let index = load_index(&idx, len, filter, meta_fp).map_err(|why| anyhow::anyhow!("{idx}: {why}"))?;
    let mut catalog = IndexedCatalog::open(manifest, index).with_context(|| format!("opening {idx}"))?;
    let ov = catalog.overrides().with_context(|| format!("reading the overrides in {idx}"))?;
    Ok((Box::new(catalog), ov, IndexSource::Loaded))
}

fn open_catalog(
    path: &str,
    filter: &Filter,
    force: bool,
) -> Result<(Box<dyn Catalog + Send>, Overrides, IndexSource)> {
    // Read raw (`fatidx::open_catalog_file`): the next file's lookup is on
    // the display core, and FatFs's reads wait for the volume lock.
    let manifest = fatidx::open_catalog_file(path).with_context(|| format!("opening {path}"))?;
    let len = manifest
        .metadata()
        .with_context(|| format!("stat {path}"))?
        .len();
    let len = u32::try_from(len).with_context(|| format!("{path} is over 4 GB"))?;
    let idx = files::index_path(path);
    let meta = overrides::meta_path(path);
    let meta_fp = meta_fingerprint(&meta);

    if force {
        log::info!("{idx}: rebuild requested");
    } else {
        match load_index(&idx, len, filter, meta_fp) {
            Ok(index) => {
                let mut catalog = IndexedCatalog::open(manifest, index)
                    .with_context(|| format!("opening {idx}"))?;
                let ov = catalog
                    .overrides()
                    .with_context(|| format!("reading the overrides in {idx}"))?;
                return Ok((Box::new(catalog), ov, IndexSource::Loaded));
            }
            Err(why) => log::info!("{idx}: {why}; rebuilding"),
        }
    }

    let set = read_meta(&meta);
    if !set.is_empty() {
        log::info!("{meta}: {} overrides to resolve", set.len());
    }
    let mut manifest = manifest;
    match write_index_file(&mut manifest, len, filter, &set, meta_fp, &idx) {
        Ok((header, ov)) => {
            let index = fatidx::open_catalog_file(&idx).with_context(|| format!("reopening {idx}"))?;
            let catalog =
                IndexedCatalog::open(manifest, index).with_context(|| format!("opening {idx}"))?;
            debug_assert_eq!(catalog.len(), header.count as usize);
            Ok((Box::new(catalog), ov, IndexSource::Built))
        }
        Err(e) => {
            log::warn!("cannot write {idx} ({e:#}); falling back to an in-RAM index");
            let block = largest_free_block();
            if !HEAP_FRESH.load(Ordering::Relaxed) && block < config::IN_RAM_INDEX_MIN_BLOCK {
                return Err(anyhow::Error::new(NeedsFreshHeap { block }));
            }
            manifest.seek(SeekFrom::Start(0))?;
            let mut ov = Overrides::new();
            let mut k = 0u32;
            let catalog = FileCatalog::build_with(manifest, filter, |entry, matched| {
                if matched {
                    if let Some(o) = set.get(&entry.path) {
                        ov.push(k, o);
                    }
                    k += 1;
                }
            })
            .with_context(|| format!("indexing {path} in RAM"))?;
            Ok((Box::new(catalog), ov, IndexSource::InRam))
        }
    }
}

/// The index file, if it is current; otherwise why not, for the log.
fn load_index(idx: &str, manifest_len: u32, filter: &Filter, meta_fp: u64) -> Result<File, String> {
    let mut file = match fatidx::open_catalog_file(idx) {
        Ok(f) => f,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Err("missing".into()),
        Err(e) => return Err(format!("unreadable ({e})")),
    };
    let header = IndexHeader::read(&mut file).map_err(|e| format!("unusable ({e})"))?;
    if !header.is_valid_for(manifest_len, filter, meta_fp) {
        return Err(format!(
            "stale (built for a {} B manifest, filter {:016x}, overrides {:016x}; now {manifest_len} B, {:016x}, {meta_fp:016x})",
            header.manifest_len,
            header.filter_fingerprint,
            header.meta_fingerprint,
            filter.fingerprint()
        ));
    }
    Ok(file)
}

/// Write `idx` via `idx.tmp` and a rename, so a crash or a full card never
/// leaves a half-written index under the real name. The temp file is removed
/// on failure.
fn write_index_file(
    manifest: &mut File,
    manifest_len: u32,
    filter: &Filter,
    set: &OverrideSet,
    meta_fp: u64,
    idx: &str,
) -> Result<(IndexHeader, Overrides)> {
    let tmp = format!("{idx}.tmp");
    let written = File::create(&tmp)
        .with_context(|| format!("creating {tmp}"))
        .and_then(|out| {
            // `out` is dropped (closed, flushed to the card) when this returns.
            write_index_with_overrides(
                BufReader::with_capacity(1024, &mut *manifest),
                manifest_len,
                filter,
                set,
                meta_fp,
                out,
            )
            .with_context(|| format!("writing {tmp}"))
        })
        .and_then(|built| files::replace(&tmp, idx).map(|()| built));
    if written.is_err() {
        let _ = std::fs::remove_file(&tmp);
    }
    written
}

/// The card would not take an index file, and the in-RAM fallback needs a
/// contiguous block this heap no longer has. Only reachable after boot (see
/// [`HEAP_FRESH`]); the main loop reboots, and the boot-time build — on a
/// fresh heap — takes the in-RAM path successfully.
#[derive(Debug)]
struct NeedsFreshHeap {
    block: usize,
}

impl std::fmt::Display for NeedsFreshHeap {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "the card will not take an index file and an in-RAM index needs {} B contiguous \
             (largest block {} B); rebooting to build it on a fresh heap",
            config::IN_RAM_INDEX_MIN_BLOCK,
            self.block
        )
    }
}

impl std::error::Error for NeedsFreshHeap {}

/// Rebuild `engine` in place, reporting what happened or a message for the
/// HTTP caller. Only ever called from the main task. `force` skips reusing a
/// current `.idx` and rebuilds it regardless.
///
/// The old engine is dropped first: it holds the manifest and its `.idx` open
/// (the latter is about to be replaced), and its GIF decoder is the biggest
/// thing on the heap.
fn rebuild(
    engine: &mut Option<Engine>,
    settings: &Settings,
    force: bool,
    status: &Mutex<Status>,
    canvas: &mut Canvas,
) -> Result<Applied, String> {
    if !CARD_READY.load(Ordering::Relaxed) {
        return Err(CARD_NOT_READY.to_string());
    }
    // The builder stops for a playlist change (it may be walking this very
    // manifest); the main loop publishes its pace again afterwards.
    cache_builder::publish(
        cache_builder::Pace::Stop(cache_builder::Reason::Reindex),
        settings.auto_prepare,
    );
    retire(engine, canvas);
    let path = settings.manifest_path();
    {
        let mut s = status.lock().unwrap();
        // What was kept on screen: played again, kept, on the rebuilt
        // engine if this is the same playlist (an edit, a reindex, a
        // filter, an override); another playlist ends it (`keep`).
        let same = files::same_card_path(&s.manifest, &path);
        s.carry = match s.kept.take() {
            Some(k) if k.on_screen(s.ordinal) => (k.fate(opendmd_core::keep::Event::Rebuild { same_playlist: same })
                == opendmd_core::keep::Fate::PlayAgain)
                .then_some(k.path),
            _ => None,
        };
        s.manifest = path.clone();
        s.index_state = "building";
    }
    let started = Instant::now();
    fatidx::catalog_reopening();
    let built = open_catalog(&path, &build_filter(settings), force);
    let outcome = finish_build(
        engine,
        settings,
        &path,
        built,
        started.elapsed().as_millis() as u64,
        status,
    );
    if outcome.is_err() {
        status.lock().unwrap().carry = None;
    }
    outcome
}

/// An engine over the catalog `open_catalog` gave for `path` (here, or on
/// the boot task), reported — the log line, status, the cache's playlist —
/// or why there is none, for the HTTP caller.
fn finish_build(
    engine: &mut Option<Engine>,
    settings: &Settings,
    path: &str,
    built: boot::Built,
    ms: u64,
    status: &Mutex<Status>,
) -> Result<Applied, String> {
    let outcome = match built {
        Ok((catalog, ov, source)) => {
            let built = engine_over(catalog, path, &ov, settings, config::NO_REPEAT_WINDOW);
            let entries = built.catalog_len();
            if entries == 0 {
                log::error!("{path} matched no entries under the configured filter");
                Err(format!("{path} {NO_ENTRIES}"))
            } else {
                let (weighted, timed) = ov.summary();
                log::info!(
                    "manifest indexed: {path}, {entries} entries, index {} in {ms} ms ({} B {}), \
                     overrides {} ({weighted} more/less often, {timed} timed), heap {} B free",
                    source.as_str(),
                    entries * 4,
                    if source == IndexSource::InRam { "in RAM" } else { "on card" },
                    ov.len(),
                    free_heap()
                );
                *engine = Some(built);
                state::INDEX_IN_RAM.store(source == IndexSource::InRam, Ordering::Relaxed);
                Ok(Applied {
                    entries,
                    index: Some(source),
                    index_ms: ms,
                    overrides: ov.len(),
                    seq: 0,
                })
            }
        }
        Err(e) => {
            if e.downcast_ref::<NeedsFreshHeap>().is_some() {
                log::error!("{path}: {e:#}");
                reboot_later(Reason::FreshHeap);
            } else {
                log::error!("{path} unreadable ({e:#})");
            }
            Err(format!("{path}: {e:#}"))
        }
    };
    let mut s = status.lock().unwrap();
    // `entries` too, so a status read right after the reply is already right
    // (the frame loop only republishes it after its next frame).
    s.entries = outcome.as_ref().map_or(0, |a| a.entries);
    s.overrides = outcome.as_ref().map_or(0, |a| a.overrides);
    s.index_state = if outcome.is_ok() {
        "ready"
    } else {
        "unavailable"
    };
    drop(s);
    if outcome.is_ok() {
        cache::set_playlist(path, &settings.platforms);
    }
    outcome
}

/// Drop the engine, first ending any transition it is running, so the
/// canvas (which outlives it) holds what is on the panel and owes the panel
/// exactly the difference — the next engine carries over from it.
fn retire(engine: &mut Option<Engine>, canvas: &mut Canvas) {
    if let Some(e) = engine.as_mut() {
        e.finish_transition(canvas);
    }
    *engine = None;
}

/// A card just mounted (`boot::mount`), logged: where, how big, which
/// card, on which attempt, at what clock.
fn log_mounted(card: &SdCard, attempt: u32, khz: u32) {
    log::info!(
        "microSD mounted at {} ({:.2} GB, card {:#010x}) on attempt {attempt}, SPI clock {} kHz (asked {khz}), heap {} B free",
        config::SD_MOUNT,
        card.capacity_bytes as f64 / 1e9,
        card.serial,
        card.real_freq_khz,
        free_heap()
    );
}

/// A card just mounted: if it was mounted slow for a card that failed at
/// full speed and it is a different card, forget that record and raise the
/// clock to full speed in place (`cardspeed`; nothing else uses the card
/// yet) — or, if that cannot be done, restart at full speed as before;
/// otherwise note its clock for status.
fn check_card(card: &SdCard, health: &sdhealth::Boot, nvs: &EspDefaultNvsPartition) {
    match health.slow_serial {
        Some(slow) if slow != card.serial => {
            log::warn!(
                "microSD: card {:#010x} is not the card that failed ({slow:#010x}); forgetting the slow clock and going to {} kHz",
                card.serial,
                config::SD_SPEED_KHZ
            );
            match Config::new(nvs.clone()).and_then(|mut c| c.set_sd_slow(None)) {
                Ok(()) => {}
                Err(e) => log::error!("clearing the slow-clock record in NVS failed ({e:#})"),
            }
            // The record forgotten first, so `settle` asks for full speed.
            sdhealth::forget_for_new_card(false);
            if health.capped || cardspeed::settle(false) != cardspeed::Applied::Now {
                sdhealth::forget_for_new_card(true);
                restart_for_card(Reason::NewCard);
            }
            return;
        }
        Some(slow) => {
            // The same card. NVS may not have it (a failed write at the
            // trip, RTC's copy used): make sure it does.
            if let Ok(mut c) = Config::new(nvs.clone()) {
                if c.sd_slow() != Some(slow) {
                    if let Err(e) = c.set_sd_slow(Some(slow)) {
                        log::error!("recording the slow clock in NVS failed ({e:#})");
                    }
                }
            }
        }
        None => {}
    }
    sdhealth::mounted(card.real_freq_khz as u32, health.fallback);
}

/// The card has failed (`sdhealth`): the error line (with the counts),
/// status, the slow-clock record in NVS when it failed at full speed, then
/// a restart once the log has reached the console. Returns only when the
/// restart budget is spent.
fn card_failed(card: &SdCard, nvs: &mut Config, status: &Mutex<Status>) {
    // The clock now: `fast` may have changed it since the mount.
    let trip = sdhealth::trip(card.serial, cardspeed::khz(), cardspeed::mode());
    log::error!("microSD: {}", trip.summary);
    if trip.slow_down {
        if let Err(e) = nvs.set_sd_slow(Some(card.serial)) {
            log::error!(
                "recording the slow clock in NVS failed ({e:#}); RTC memory has it until a power cycle"
            );
        }
    }
    status.lock().unwrap().sd_error = Some(trip.summary);
    if trip.restart {
        restart_for_card(Reason::CardFailure);
    }
    // Nothing plays from here on.
    let mut s = status.lock().unwrap();
    s.path = Default::default();
    s.title.clear();
}

/// A restart for the card's sake: uploads, OTA staging and Connect sends
/// stopped and their files closed (`sd::stop_transfers`), the cache
/// builder out of its card write, then [`restart`].
fn restart_for_card(why: Reason) -> ! {
    sd::stop_transfers(Duration::from_secs(3));
    cache_builder::quiesce(Duration::from_secs(3));
    restart(why)
}

/// Every planned restart ends here: `why` into the restart ring
/// (`restarts`, for the next boot's status), the panel off, the log ring
/// out to the console, then `esp_restart`.
///
/// The panel first because `esp_restart` on the ESP32 resets only the CPUs
/// (`esp_restart_noos`: WiFi, timers, SPI and UART are reset, I2S and the
/// GPIO matrix are not). Left alone, I2S1's DMA keeps clocking the last
/// frame's buffers, then whatever the bootloader and the next app's start-up
/// write over them, onto the panel through the ~0.8 s to `Panel::new`, OE
/// included; two `POST /api/reboot`s on the boot-show build were followed by
/// a brownout reset right after the next app's `cpu_start` (where the
/// brownout detector is armed). `panel::blank` drives OE high as a GPIO,
/// which survives that reset, and stops the DMA. Callable from any task.
pub fn restart(why: Reason) -> ! {
    restarts::record(why);
    panel::blank();
    // Settings a Formula held back: written now (the panel already dark:
    // the NVS write stalls the flash cache), or the reboot drops them.
    if SETTINGS_UNSAVED.swap(false, Ordering::Relaxed) {
        if let Some(flush) = FLUSH_AT_RESTART.get() {
            flush();
        }
    }
    // No reset mid-transfer: the card's I/O lock is taken (the transfer in
    // flight ends first) and kept, so none starts. A card left in the
    // middle of one can stay silent to every command until its power goes.
    let held = cardspeed::hold_for_restart(Duration::from_secs(2));
    log::info!("restarting (panel off{}): {}", if held { "" } else { "; a card transfer still in flight" }, why.name());
    if !logring::flush(config::RESTART_LOG_FLUSH) {
        log::warn!("log ring not drained before the restart");
    }
    // SAFETY: an argument-free IDF call, declared `-> !` by the bindings.
    unsafe { esp_idf_sys::esp_restart() }
}

/// What the boot checks on a card once it is mounted, besides the saved
/// playlist (`boot::prepare`): the retired format's files, pointed out once
/// and never played.
fn retired_files_checks() {
    // Prepared copies are found per GIF now; a playlist of paths into the
    // retired format's tree from before that is dead weight. Say so once,
    // and never play it.
    if File::open(format!(
        "{}/{}",
        config::SD_MOUNT,
        config::OBSOLETE_MANIFEST
    ))
    .is_ok()
    {
        log::warn!(
            "ignoring /{}: prepared copies are found automatically from /filelist.txt; it can be deleted",
            config::OBSOLETE_MANIFEST
        );
    }
    // The retired pre-rendered format's copies: never read (prepared copies
    // are GIFs under cache/ now). One `stat` of the card root's entry.
    if std::fs::metadata(config::LEGACY_ROOT).is_ok() {
        log::warn!(
            "ignoring {}/: the old prepared-copy tree is not used any more; \
             DELETE /api/files/odm?recursive=1 removes it",
            config::LEGACY_ROOT.trim_start_matches(config::SD_MOUNT)
        );
    }
}

/// If the configured set's manifest will not open, fall back to the default
/// manifest and clear `set` in NVS. Returns true if it did.
///
/// Called at boot and whenever the main loop has no engine. `""` (the default)
/// is never "missing" here: if the card has no `filelist.txt` either, the loop
/// keeps retrying exactly as it does for a card with nothing on it.
fn heal_missing_set(settings: &mut Settings, nvs: &mut Config) -> bool {
    if settings.set.is_empty() {
        return false;
    }
    if nvs_config::is_obsolete_set(&settings.set) {
        log::warn!(
            "configured set '{}' is obsolete (prepared copies are found automatically); playing the default manifest and clearing it from NVS",
            settings.set
        );
    } else {
        let path = settings.manifest_path();
        let Err(e) = File::open(&path) else {
            return false;
        };
        log::warn!(
            "configured set '{}' does not open ({path}: {e}); falling back to the default manifest and clearing it from NVS",
            settings.set
        );
    }
    settings.set.clear();
    if let Err(e) = nvs.save(settings) {
        log::error!("clearing the set in NVS failed ({e:#}); the default plays for this boot only");
    }
    true
}

/// Carry out what a panel-timing change asks (`Tuner::apply`/`poll`): the
/// live values to the driver, NVS, the published state; a boot trial undone
/// is a restart, after every pending reply (`REBOOT_PENDING`).
fn panel_effects(
    fx: Effects,
    tuner: &Tuner,
    panel: &mut Panel,
    nvs: &mut Config,
    status: &Arc<Mutex<Status>>,
) {
    if let Some(t) = fx.apply_live {
        panel.set_live_timing(&t.effective());
    }
    if let Some(t) = fx.save {
        if let Err(e) = nvs.set_panel(&t) {
            log::error!("panel timing: saving {} failed ({e:#})", t.to_nvs());
        }
    }
    if let Some(staged) = fx.stage {
        if let Err(e) = nvs.set_panel_try(staged.as_ref()) {
            log::error!("panel timing: staging the trial failed ({e:#})");
        }
    }
    status.lock().unwrap().panel = *tuner;
    if fx.restart {
        log::info!("panel timing: restarting on the saved settings {}", tuner.saved.to_nvs());
        reboot_later(Reason::PanelTrial);
    }
}

/// A copy of the picture, allocated fallibly (12 KB): `None` if it is not
/// there.
fn snapshot(canvas: &Canvas) -> Option<Canvas> {
    let mut px = Vec::new();
    px.try_reserve_exact(opendmd_core::canvas::PIXELS).ok()?;
    px.extend_from_slice(canvas.as_slice());
    Some(Canvas::from_parts(px, Default::default()))
}

/// A firmware update's message on the panel (`show::Updating`), from the
/// main loop while one is coming in or has just ended. Going up: the file
/// on screen is let go (its decoder's heap back for the upload; a paused
/// one's frame kept to put back), the formula look's buffers too, and the
/// message goes out untinted and unglowed, once per stage (the panel holds
/// a still picture). Coming down (the update failed or was cancelled): the
/// look back, the paused frame or black, and the next file plays from it.
#[allow(clippy::too_many_arguments)]
fn update_screen(
    stage: u8,
    shown: &mut u8,
    saved: &mut Option<Canvas>,
    engine: Option<&mut Engine>,
    panel: &mut Panel,
    canvas: &mut Canvas,
    looks: &mut formula_look::Looks,
    settings: &Settings,
    other: Option<&dyn Fn(&mut Canvas)>,
    redraw: bool,
    bright: u8,
    qr_bright: u8,
) {
    if stage == *shown && !(redraw && show::connect_stage(stage)) {
        return;
    }
    // Leaving the QR code's fixed level, whatever comes next (an update's
    // screen, "added", playback): the setting's brightness back.
    // (10: `show::CONNECT_PAIR`.)
    if *shown == 10 && stage != 10 {
        panel.set_brightness(bright);
    }
    if *shown == show::NO_UPDATE {
        if let Some(e) = engine {
            let paused = e.is_paused();
            e.drop_current(canvas);
            if paused {
                *saved = snapshot(canvas);
            }
        }
        looks.release(canvas);
        panel.set_display(Look::Colour, GlowLevel::Off);
    }
    if stage == show::NO_UPDATE {
        panel.set_display(settings.look, settings.glow);
        match saved.take() {
            Some(pic) => {
                canvas.as_mut_slice().copy_from_slice(pic.as_slice());
                canvas.dirty_mut().mark_all();
            }
            None => canvas.clear(),
        }
        looks.redraw();
        panel.set_brightness(bright);
        if show::connect_stage(*shown) {
            log::info!("remote control screen: off; playback resumes");
        } else {
            log::info!("update screen: off (the update did not go through); playback resumes");
        }
    } else if show::connect_stage(stage) {
        match other {
            Some(draw) => draw(canvas),
            None => canvas.clear(),
        }
        // Untinted and unglowed at every draw (a look, a glow or the panel
        // test set by a command under it), the QR code at a fixed mid
        // level, "added" at the setting's. (10: `show::CONNECT_PAIR`.)
        panel.set_display(Look::Colour, GlowLevel::Off);
        panel.set_brightness(if stage == 10 { qr_bright } else { bright });
        // (10: `show::CONNECT_PAIR`, a const of `connect` builds only.)
        log::info!("remote control screen: {}", if stage == 10 { "pairing QR code" } else { "added" });
    } else {
        show::draw_update(canvas, stage);
        log::info!(
            "update screen: {}",
            match stage {
                show::INSTALLING => "installing",
                show::INSTALLING_DARK => "installing (dark updater)",
                _ => "updating",
            }
        );
    }
    panel.blit(canvas);
    *shown = stage;
}

/// End the panel-timing test, if one runs: the timing that ran before it
/// (the saved settings: a test never starts during a trial or with a change
/// staged, and a settings change ends it before it applies), the look, and
/// the picture from before it (a paused file's frame stays on screen; the
/// next file arrives from it) — black if there was no room to keep it.
fn end_panel_test(
    test: &mut Option<PanelTest>,
    saved: &mut Option<Canvas>,
    panel: &mut Panel,
    canvas: &mut Canvas,
    settings: &Settings,
    why: &str,
) {
    let Some(t) = test.take() else {
        return;
    };
    panel.set_live_timing(&t.restore.effective());
    panel.set_display(settings.look, settings.glow);
    match saved.take() {
        Some(pic) => {
            canvas.as_mut_slice().copy_from_slice(pic.as_slice());
            canvas.dirty_mut().mark_all();
        }
        None => canvas.clear(),
    }
    panel.blit(canvas);
    log::info!("panel test: ended ({why}), timing back to {}", t.restore.to_nvs());
}

/// Reboot after the pending replies: so the in-RAM fallback index can be
/// built on a fresh heap, or to undo a panel-timing boot trial.
///
/// Reached through [`NeedsFreshHeap`], i.e. a card that refuses the `.idx`
/// file, and through a panel-timing boot trial undone (`panel_effects`).
/// The reply has already been queued; the sleep is for the
/// handler on the other core, which is still writing it.
fn reboot_to_apply(why: Reason) -> ! {
    sdhealth::note_restart();
    cache_builder::quiesce(Duration::from_secs(3));
    thread::sleep(Duration::from_secs(2));
    restart(why)
}

/// Heartbeats logged short for the heap (`HEARTBEAT_FULL_*`).
static HEARTBEATS_SHORT: AtomicU32 = AtomicU32::new(0);

/// `, N heartbeats cut short` once there are any (no heap).
struct ShortBeats(u32);

impl core::fmt::Display for ShortBeats {
    fn fmt(&self, f: &mut core::fmt::Formatter) -> core::fmt::Result {
        match self.0 {
            0 => Ok(()),
            n => write!(f, ", {n} heartbeats cut short"),
        }
    }
}

/// The heartbeat line, every [`config::HEARTBEAT_INTERVAL`] on the display
/// task. Its whole form is made of a dozen short strings, so it is logged
/// only when the heap has a [`config::HEARTBEAT_FULL_BLOCK`] block and
/// [`config::HEARTBEAT_FULL_FREE`] free (`schedule`, the scheduler's,
/// Follow's and the read-ahead's parts, is made then too); otherwise a
/// short line, formatted straight into the log ring without the heap: the
/// heap's figures, the frame counts and what is going on.
#[allow(clippy::too_many_arguments)]
fn heartbeat(
    panel: &mut Panel,
    status: &Arc<Mutex<Status>>,
    started: u64,
    floor: &frametime::Floor,
    deadline_misses: u64,
    worst_lateness_ms: u64,
    misses: &frametime::Misses,
    schedule: &dyn Fn() -> String,
) {
    diag::check("heartbeat");
    restarts::alive();
    #[cfg(feature = "probe")]
    state::MAIN_STACK_UNUSED.store(frametime::stack_unused(), Ordering::Relaxed);
    let sampled_min = floor.min;
    let free = free_heap();
    let largest = largest_free_block() as u32;
    let min_free = min_free_heap();
    let refresh = panel.refresh_rate();
    // The log's refresh is the measured one (status `refresh_hz` stays the
    // driver's figure, which on the ESP32 is not the real rate).
    let refresh_real = panel::refresh_measured_hz();
    let activity = restarts::activity_now();
    if largest < config::HEARTBEAT_FULL_BLOCK || free < config::HEARTBEAT_FULL_FREE {
        let (wifi, n) = {
            let mut s = status.lock().unwrap();
            s.refresh_hz = refresh;
            s.heap_idf_min = min_free;
            (s.wifi, HEARTBEATS_SHORT.fetch_add(1, Ordering::Relaxed) + 1)
        };
        log::warn!(
            "heartbeat (short #{n}, the heap is low): heap {free} B free, largest block {largest} B \
             (floor {sampled_min} B, its largest {} B; idf-min {min_free} B), refresh {refresh_real} Hz, \
             {started} GIFs started, {deadline_misses} deadline misses (worst {worst_lateness_ms} ms), \
             transitions cut {}, streams aborted {}, main stack {} B unused, wifi {wifi}; during: {activity}",
            floor.at.map_or(0, |a| a.largest),
            TRANSITIONS_CUT.load(Ordering::Relaxed),
            httpd::streams_aborted(),
            frametime::stack_unused(),
        );
        return;
    }
    let (ip, wifi, entries) = {
        let mut s = status.lock().unwrap();
        s.refresh_hz = refresh;
        s.heap_idf_min = min_free;
        (s.ip.clone(), s.wifi, s.entries)
    };
    let schedule = schedule();
    let short = HEARTBEATS_SHORT.load(Ordering::Relaxed);
    log::info!(
        "heartbeat: heap {free} B free (largest {largest} B, floor {sampled_min} B{}, idf-min {min_free} B), refresh {refresh_real} Hz, \
         {started} GIFs started, {deadline_misses} deadline misses (worst {worst_lateness_ms} ms; {}), \
         transitions cut {} (for uploads {}, for a look {}), streams aborted {}, main stack {} B unused, wifi {wifi} {ip} ({activity}{}), {schedule}{}{}{}{}{}{}{}; buffers{}",
        floor.heartbeat(),
        misses.heartbeat(),
        TRANSITIONS_CUT.load(Ordering::Relaxed),
        TRANSITIONS_CUT_UPLOAD.load(Ordering::Relaxed),
        TRANSITIONS_CUT_LOOK.load(Ordering::Relaxed),
        httpd::streams_aborted(),
        frametime::stack_unused(),
        ShortBeats(short),
        sd::period_summary(),
        cache_builder::heartbeat(entries, cache::peek()),
        sdhealth::heartbeat(),
        logring::summary(),
        probe::period_summary(),
        panel.glow_summary(),
        diag::summary(),
        membank::buffers_line()
    );
}

// The ESP32-S3 board's start-up (scan register, pin check, brownout-loop
// guard): last in the file, so the classic's lines stay where they were.
#[cfg(esp32s3)]
mod s3board;

// The ESP32-S3's panel output, double-buffered (s3panel.rs): last in the
// file, as s3board.
#[cfg(esp32s3)]
mod s3panel;

/// The picture's CRC-32 (an emulator image's Remote control screen check).
#[cfg(feature = "connect-test")]
fn canvas_crc(canvas: &Canvas) -> u32 {
    opendmd_core::settings_file::crc32(canvas.as_bytes())
}
