//! The card's SPI clock while it is mounted (`card_speed`,
//! `opendmd_core::card_speed`): slowing a card that cannot keep up with
//! 40 MHz down to 20 MHz **in place**, with no restart, and the probe that
//! finds such a card soon after it mounts.
//!
//! **How: a disk I/O layer of our own under FatFs.** `SdBus::mount`
//! registers the card with FatFs (`ff_diskio_register_sdmmc`, through
//! esp-idf-svc), then [`attach`] registers this module's functions for the
//! same drive in its place. Each one calls the IDF's own (`ff_sdmmc_read`
//! and friends, which still find the card they were given) under [`IO`], a
//! mutex of ours. Every sector the card moves for anyone (the player, the
//! stream task, the cache builder, uploads, listings, the playlist index)
//! passes through here, one transfer at a time: FatFs already holds its
//! volume lock around each of these calls, and [`IO`] also covers the two
//! things that do not come through FatFs — the probe's raw reads and a
//! clock change.
//!
//! **The clock change** is `sdmmc_host_t::set_card_clk`, i.e.
//! `sdspi_host_set_card_clk`: it removes the card's SPI device from the bus
//! and adds it again at the new clock (`spi_bus_remove_device`,
//! `spi_bus_add_device`; no interrupt is allocated, the bus and its
//! interrupt stay CPU0's). Under [`IO`] no transfer is in flight, which is
//! all the remove needs. The card itself does not care: in SPI mode the
//! host's clock is the only clock, and both 40 and 20 MHz are 80 MHz over a
//! whole divider, so the real clock is the one asked for.
//!
//! **At the first card error at full speed in `fast`**
//! ([`card_speed::drop_on_error`]) the transfer that failed is followed,
//! still under [`IO`], by: the card taken out of a failed read
//! ([`stop_locked`]: CMD12; not a failed multi-block write, see there),
//! the slow-clock record (`sdhealth::slowed`: RTC memory at once,
//! NVS from the network worker), the clock to 20 MHz, and the same transfer
//! once more. If that works nothing above sees an error: the GIF plays on,
//! the download or upload goes on. If it fails too, the error goes up as
//! before and is counted (`sdhealth`): the trip and its restart budget
//! still guard against a card that fails at 20 MHz as well.
//!
//! **When the clock cannot be changed** there are two cases. *Refused*
//! (under 2 KB of largest free block, [`config::SD_CLOCK_HEAP`]): nothing
//! was touched, the card keeps its clock, the error goes up, and the old
//! path — the trip at 40 MHz, the record, a restart at 20 MHz — is the
//! fallback. *Lost* (`set_card_clk` removed the SPI device and failed to
//! add it back, twice): the card has no device, and the driver would panic
//! on the next transfer (`spi_device_acquire_bus` on a null handle), so
//! [`DEAD`] stops every transfer here from reaching it and the main task
//! restarts at once ([`dead`]; in `fast` the record is already in
//! RTC memory, so that boot mounts at 20 MHz). A clock change asked for
//! over HTTP that fails either way answers `restart` and restarts.
//!
//! **The probe** ([`probe_soon`]): a card mounted at full speed in
//! `fast` with no record is read for [`config::SD_PROBE_BYTES`]
//! (4 MB) from its FAT, in 2 KB reads with a pause after each, on a small
//! CPU0 task that starts [`config::SD_PROBE_DELAY`] after the handover. The
//! reads go through the same path, so an error there drops the clock
//! exactly as the player's would, before the cache builder or a transfer
//! leans on the card.
//!
//! **Out of memory is not the card.** The IDF's `sdmmc_{read,write}_sectors`
//! take a buffer it cannot DMA (not 4-aligned, or not internal DRAM: most
//! of FatFs's and the raw reader's) through a 512 B DMA-capable bounce
//! buffer it allocates per call, and fail with `ESP_ERR_NO_MEM` when that
//! heap is short — the card never asked. So [`sectors`] does that bounce
//! itself, through [`BOUNCE`] (512 B of `.bss`, under [`IO`]), the same
//! one-sector commands, and the card path allocates nothing. Should a
//! transfer still fail out of memory (`opendmd_core::sd_check::after_failure`)
//! nothing about the card changes: no CMD12, no slow-down, no record, no
//! fault note; the I/O lock goes, the task yields, the transfer is tried
//! once more, and if that fails too only this read fails, and the task is
//! marked ([`memory_faulted_here`]) so `sdhealth` does not count the EIO it
//! becomes against the card. Files opened through `fatidx` (the player's,
//! the playlist's) then read on (its `back_to`); a file opened through the
//! IDF's own `/sdcard` VFS (an open by path that fell back, an upload, a
//! download) keeps FatFs's sticky error after it: not counted, but every
//! later read of that handle fails until it is opened again.

use core::ffi::c_void;
use core::sync::atomic::{
    AtomicBool, AtomicPtr, AtomicU32, AtomicU8,
    Ordering::{AcqRel, Relaxed, Release},
};
use std::sync::{Mutex, MutexGuard};

use esp_idf_sys::{
    ff_diskio_impl_t, sdmmc_card_t, DRESULT, DRESULT_RES_ERROR, DRESULT_RES_OK, DSTATUS,
};
use opendmd_core::card_speed::{self, CardSpeed, FULL_KHZ, SAFE_KHZ};
use opendmd_core::sd_check::{after_failure, Blame, Every, Held, MemoryFaulted, Next};

use crate::{config, sdhealth};

extern "C" {
    // The IDF's own disk I/O for an SD card (`diskio_sdmmc.c`): not in the
    // bindings, but exported.
    fn ff_sdmmc_initialize(pdrv: u8) -> DSTATUS;
    fn ff_sdmmc_status(pdrv: u8) -> DSTATUS;
    fn ff_sdmmc_read(pdrv: u8, buff: *mut u8, sector: u32, count: u32) -> DRESULT;
    fn ff_sdmmc_write(pdrv: u8, buff: *const u8, sector: u32, count: u32) -> DRESULT;
    fn ff_sdmmc_ioctl(pdrv: u8, cmd: u8, buff: *mut c_void) -> DRESULT;
}

/// One card transfer (or clock change) at a time; see the module docs.
static IO: Mutex<()> = Mutex::new(());
/// The mounted card (null when none), for its host's `set_card_clk` and the
/// probe's raw reads. Only dereferenced under [`IO`].
static CARD: AtomicPtr<sdmmc_card_t> = AtomicPtr::new(core::ptr::null_mut());
/// The clock the card runs at now (0: none mounted).
static KHZ: AtomicU32 = AtomicU32::new(0);
static SERIAL: AtomicU32 = AtomicU32::new(0);
static SECTORS: AtomicU32 = AtomicU32::new(0);
/// Bumped by every [`attach`]: the probe stops if the card changes under it.
static GEN: AtomicU32 = AtomicU32::new(0);
/// A clock change removed the card's SPI device and could not add it back
/// (`set_card_clk` failed twice): no transfer may reach the driver again
/// (`spi_device_acquire_bus` on the missing device would panic), and the
/// main task restarts ([`dead`]).
static DEAD: AtomicBool = AtomicBool::new(false);
/// The card-failure restart budget was spent when it mounted: the safe
/// clock whatever the setting (`card_speed::clock_for`).
static CAPPED: AtomicBool = AtomicBool::new(false);
/// `CardSpeed::as_u8`.
static MODE: AtomicU8 = AtomicU8::new(0);
/// In-place slow-downs this boot.
static SLOWDOWNS: AtomicU32 = AtomicU32::new(0);
/// Recoveries after a failed transfer this boot ([`stop_locked`]).
static STOPS: AtomicU32 = AtomicU32::new(0);
/// The DMA-capable sector the IDF would otherwise allocate for each
/// transfer from a buffer it cannot DMA ([`sectors`]). Only touched under
/// [`IO`]. Words, so it is 4-aligned (`.bss` is internal DRAM).
static mut BOUNCE: [u32; 128] = [0; 128];
// The out-of-memory bookkeeping is in RTC slow memory (`.rtc.bss`, zeroed
// at every boot), not internal DRAM, so the card path's whole cost there
// is `BOUNCE`'s 512 B; plain loads and stores only (no `fetch_add`: the
// ESP32's `S32C1I` does not work there), so a count can be lost when two
// tasks race.
/// Transfers that failed out of memory (each try), and those that still
/// failed after the retry (`/api/status`).
#[link_section = ".rtc.bss"]
static MEM_FAULTS: AtomicU32 = AtomicU32::new(0);
#[link_section = ".rtc.bss"]
static MEM_FAILS: AtomicU32 = AtomicU32::new(0);
/// The tasks whose last failed transfer was out of memory.
#[link_section = ".rtc.bss"]
static MEM_FAULTED: MemoryFaulted<4> = MemoryFaulted::new();
/// The out-of-memory warning, at most every 10 s.
#[link_section = ".rtc.bss"]
static MEM_LOG: Every = Every::new();
/// How long a transfer that failed out of memory waits, the I/O lock
/// free, before its one retry.
const MEM_RETRY_WAIT: std::time::Duration = std::time::Duration::from_millis(2);
/// The test hook (`bench` builds): transfers at full speed still to fail
/// on purpose.
#[cfg(feature = "bench")]
static SIM_ERRORS: AtomicU32 = AtomicU32::new(0);

/// The probe, for status (an index into [`PROBE_NAMES`]).
static PROBE: AtomicU8 = AtomicU8::new(NONE);
/// A probe task exists (set by compare-and-swap, cleared by that task).
static PROBE_TASK: AtomicBool = AtomicBool::new(false);
const NONE: u8 = 0;
const WAITING: u8 = 1;
const RUNNING: u8 = 2;
const CLEAN: u8 = 3;
const SLOWED: u8 = 4;
const SKIPPED: u8 = 5;
const PROBE_NAMES: [&str; 6] = ["null", "\"waiting\"", "\"running\"", "\"clean\"", "\"slowed\"", "\"skipped\""];

fn io() -> MutexGuard<'static, ()> {
    IO.lock().unwrap_or_else(|p| p.into_inner())
}

fn bump(a: &AtomicU32) {
    a.store(a.load(Relaxed).wrapping_add(1), Relaxed);
}

/// The setting in effect.
pub fn mode() -> CardSpeed {
    CardSpeed::from_u8(MODE.load(Relaxed))
}

/// The setting, at boot (before any mount).
pub fn init(mode: CardSpeed) {
    MODE.store(mode.as_u8(), Relaxed);
}

/// A restart is about to reset the chip (`crate::restart`): wait up to
/// `timeout` for the card transfer in flight to end, then keep [`IO`] for
/// good, so the reset never lands in the middle of one and none starts
/// after. `false`: one was still going (a card that stopped answering
/// mid-command); the restart goes ahead.
pub fn hold_for_restart(timeout: std::time::Duration) -> bool {
    let t = std::time::Instant::now();
    loop {
        match IO.try_lock() {
            Ok(g) => {
                core::mem::forget(g);
                return true;
            }
            Err(std::sync::TryLockError::Poisoned(p)) => {
                core::mem::forget(p.into_inner());
                return true;
            }
            Err(std::sync::TryLockError::WouldBlock) if t.elapsed() >= timeout => return false,
            Err(std::sync::TryLockError::WouldBlock) => std::thread::sleep(std::time::Duration::from_millis(5)),
        }
    }
}

/// The card lost its SPI device in a failed clock change: the main task
/// restarts (in `fast` the slow-clock record is already in RTC
/// memory, so the next boot mounts at the safe clock).
pub fn dead() -> bool {
    DEAD.load(Relaxed)
}

static IMPL: ff_diskio_impl_t = ff_diskio_impl_t {
    init: Some(d_init),
    status: Some(d_status),
    read: Some(d_read),
    write: Some(d_write),
    ioctl: Some(d_ioctl),
};

/// The card just registered with FatFs as `drive` (`SdBus::mount`, before
/// the VFS mount): this module's disk I/O in place of the IDF's. `card` is
/// the driver's boxed `sdmmc_card_t`, alive until [`detach`].
pub fn attach(drive: u8, card: *mut sdmmc_card_t, khz: u32, serial: u32, sectors: u32, capped: bool) {
    let _io = io();
    CARD.store(card, Relaxed);
    KHZ.store(khz, Relaxed);
    SERIAL.store(serial, Relaxed);
    SECTORS.store(sectors, Relaxed);
    CAPPED.store(capped, Relaxed);
    bump(&GEN);
    PROBE.store(NONE, Relaxed);
    // SAFETY: `IMPL` is static; FatFs copies it. The drive was registered
    // just now by `ff_diskio_register_sdmmc`, whose functions ours call.
    unsafe { esp_idf_sys::ff_diskio_register(drive, &IMPL) };
}

/// The card is being unmounted (`SdCard`'s drop, or a failed VFS mount):
/// no more clock changes or raw reads. FatFs's own calls during the
/// unmount still reach the IDF's functions through ours.
pub fn detach() {
    let _io = io();
    CARD.store(core::ptr::null_mut(), Relaxed);
    KHZ.store(0, Relaxed);
}

unsafe extern "C" fn d_init(pdrv: u8) -> DSTATUS {
    let _io = io();
    if dead() {
        return esp_idf_sys::STA_NOINIT as DSTATUS;
    }
    ff_sdmmc_initialize(pdrv)
}

unsafe extern "C" fn d_status(pdrv: u8) -> DSTATUS {
    let _io = io();
    if dead() {
        return esp_idf_sys::STA_NOINIT as DSTATUS;
    }
    ff_sdmmc_status(pdrv)
}

/// Reads waiting for (or doing) a transfer: a long write steps aside for
/// them between its chunks ([`d_write`]).
static READERS: AtomicU32 = AtomicU32::new(0);
/// The most sectors one write transfer carries: a save's multi-sector write
/// (a whole cluster, 64 sectors: ~60 ms with the card's busy time) held the
/// I/O lock that long, and the player's raw read waited it out.
const WRITE_CHUNK: u32 = 8;
/// How long a write waits between chunks for the reads that want the card
/// (each a few sectors): at most this much a chunk, so a stream of reads can
/// slow a save but never stop it.
const YIELD_MAX_US: i64 = 5_000;
/// Writes that stepped aside, and the µs they waited (`/api/status`).
static YIELDS: AtomicU32 = AtomicU32::new(0);
static YIELD_US: AtomicU32 = AtomicU32::new(0);

unsafe extern "C" fn d_read(pdrv: u8, buff: *mut u8, sector: u32, count: u32) -> DRESULT {
    READERS.fetch_add(1, Relaxed);
    let r = transfer(false, &mut || sectors(pdrv, false, buff, sector, count));
    READERS.fetch_sub(1, Relaxed);
    r
}

unsafe extern "C" fn d_write(pdrv: u8, buff: *const u8, sector: u32, count: u32) -> DRESULT {
    let mut done = 0;
    while done < count {
        if done > 0 {
            step_aside();
        }
        let n = (count - done).min(WRITE_CHUNK);
        // SAFETY: within the caller's `count` sectors.
        let (b, at) = (buff.add(done as usize * 512), sector + done);
        let r = transfer(true, &mut || sectors(pdrv, true, b.cast_mut(), at, n));
        if r != DRESULT_RES_OK {
            return r;
        }
        done += n;
    }
    DRESULT_RES_OK
}

/// A transfer's result: `Err` with its `esp_err_t` (`ESP_FAIL` when there
/// is none to keep).
type Xfer = Result<(), i32>;

/// One read or write of `count` sectors, under [`IO`]: the IDF's own
/// (`sdmmc_{read,write}_sectors`, what `ff_sdmmc_read`/`ff_sdmmc_write` call),
/// so a failure's `esp_err_t` is kept (`sdhealth::io_failed`: RTC memory,
/// for status and across the restart a trip makes) instead of only logged.
/// A buffer the IDF cannot DMA goes through [`BOUNCE`] ([`bounced`]) instead
/// of a bounce buffer the IDF would allocate. While unmounting (no card here
/// any more) the IDF's FatFs functions, which still have it.
unsafe fn sectors(pdrv: u8, write: bool, buff: *mut u8, sector: u32, count: u32) -> Xfer {
    #[cfg(feature = "connect-test")]
    worker_io::note(write);
    let card = CARD.load(Relaxed);
    if card.is_null() {
        let r = if write { ff_sdmmc_write(pdrv, buff, sector, count) } else { ff_sdmmc_read(pdrv, buff, sector, count) };
        return if r == DRESULT_RES_OK { Ok(()) } else { Err(esp_idf_sys::ESP_FAIL) };
    }
    let direct = dma_capable(buff, count);
    let err = if !direct && (*card).csd.sector_size == 512 {
        bounced(card, write, buff, sector, count)
    } else if write {
        esp_idf_sys::sdmmc_write_sectors(card, buff.cast_const().cast(), sector as _, count as _)
    } else {
        esp_idf_sys::sdmmc_read_sectors(card, buff.cast(), sector as _, count as _)
    };
    if err == esp_idf_sys::ESP_OK {
        return Ok(());
    }
    let fault = opendmd_core::sd_check::IoFault {
        write,
        cmd: opendmd_core::sd_check::cmd_for(write, count, direct),
        sector,
        count,
        err,
        khz: KHZ.load(Relaxed),
    };
    if Blame::of(err) == Blame::Memory {
        // Not the card's: no fault record, and the warning rate-limited.
        // No allocation from here on (on the classic the DMA heap is the
        // Rust heap, and a failed allocation aborts): `format_args!` into
        // the log ring.
        bump(&MEM_FAULTS);
        if let Some(held) = MEM_LOG.due(now_us() / 1000, 10_000) {
            // SAFETY: read-only queries of the heap's accounting.
            let (free, block) = unsafe {
                (
                    esp_idf_sys::heap_caps_get_free_size(esp_idf_sys::MALLOC_CAP_DMA),
                    esp_idf_sys::heap_caps_get_largest_free_block(esp_idf_sys::MALLOC_CAP_DMA),
                )
            };
            log::warn!(
                "microSD: {}: out of DMA memory ({free} B free, largest {block}), not the card; not counted{}",
                fault.line(),
                Held(held)
            );
        }
        return Err(err);
    }
    sdhealth::io_failed(&fault);
    log::warn!("microSD: {}", fault.note());
    Err(err)
}

/// `count` sectors one at a time through [`BOUNCE`]: what the IDF does for
/// a buffer it cannot DMA, with its own buffer instead of a 512 B
/// allocation per transfer (single-block commands, as there). Under [`IO`].
unsafe fn bounced(card: *mut sdmmc_card_t, write: bool, buff: *mut u8, sector: u32, count: u32) -> i32 {
    let b = (&raw mut BOUNCE).cast::<u8>();
    for i in 0..count {
        // SAFETY: within the caller's `count` sectors; `BOUNCE` is ours
        // under `IO` and 4-aligned in internal DRAM (`dma_capable`).
        let at = buff.add(i as usize * 512);
        let err = if write {
            core::ptr::copy_nonoverlapping(at.cast_const(), b, 512);
            esp_idf_sys::sdmmc_write_sectors(card, b.cast_const().cast(), (sector + i) as _, 1)
        } else {
            let e = esp_idf_sys::sdmmc_read_sectors(card, b.cast(), (sector + i) as _, 1);
            if e == esp_idf_sys::ESP_OK {
                core::ptr::copy_nonoverlapping(b.cast_const(), at, 512);
            }
            e
        };
        if err != esp_idf_sys::ESP_OK {
            return err;
        }
    }
    esp_idf_sys::ESP_OK
}

/// Would the IDF move `count` sectors at `buf` by DMA (4-aligned, all of it
/// in internal DRAM: its `esp_dma_is_buffer_alignment_satisfied` for the
/// SPI host, whose alignment is 4 and internal RAM has no cache line), i.e.
/// send one multi-block command with no bounce buffer? On the S3 a PSRAM
/// buffer counts as not (the IDF would take a cache-line-aligned one,
/// `SOC_PSRAM_DMA_CAPABLE`): it goes through [`BOUNCE`] a sector at a time,
/// slower but never wrong.
fn dma_capable(buf: *const u8, count: u32) -> bool {
    let a = buf as usize;
    let last = a.wrapping_add((count.max(1) as usize) * 512 - 1);
    #[cfg(esp32s3)]
    let dram = 0x3fc8_8000..0x3fd0_0000;
    #[cfg(not(esp32s3))]
    let dram = 0x3ffa_e000..0x4000_0000;
    a.is_multiple_of(4) && dram.contains(&a) && dram.contains(&last)
}

/// Between a write's chunks, the I/O lock free: let the reads waiting for
/// it go first, for at most [`YIELD_MAX_US`] (a FreeRTOS mutex is not
/// fair: the writer, at a higher priority, would take it straight back).
fn step_aside() {
    if READERS.load(Relaxed) == 0 {
        return;
    }
    // SAFETY: a plain clock read.
    let t0 = unsafe { esp_idf_sys::esp_timer_get_time() };
    YIELDS.fetch_add(1, Relaxed);
    loop {
        std::thread::yield_now();
        // SAFETY: as above.
        let waited = unsafe { esp_idf_sys::esp_timer_get_time() } - t0;
        if READERS.load(Relaxed) == 0 || waited >= YIELD_MAX_US {
            YIELD_US.fetch_add(waited as u32, Relaxed);
            return;
        }
        if waited > 200 {
            std::thread::sleep(std::time::Duration::from_millis(1));
        }
    }
}

/// `"write_yields":N,"write_yield_us":N,"gave_way":N,"gave_way_us":N,"write_max_us":N,
/// "player_wait_max_us":N,"player_xfer_max_us":N,"mem_faults":N,"mem_fails":N`
/// for the status's card part (`mem_*`: transfers out of memory, and those
/// that failed again after the retry; never counted against the card).
pub fn yields_json() -> String {
    format!(
        r#","write_yields":{},"write_yield_us":{},"gave_way":{},"gave_way_us":{},"write_max_us":{},"player_wait_max_us":{},"player_xfer_max_us":{},"mem_faults":{},"mem_fails":{}"#,
        YIELDS.load(Relaxed),
        YIELD_US.load(Relaxed),
        GAVE_WAY.load(Relaxed),
        GAVE_WAY_US.load(Relaxed),
        WRITE_MAX_US.load(Relaxed),
        PLAYER_WAIT_MAX_US.load(Relaxed),
        PLAYER_XFER_MAX_US.load(Relaxed),
        MEM_FAULTS.load(Relaxed),
        MEM_FAILS.load(Relaxed)
    )
}

unsafe extern "C" fn d_ioctl(pdrv: u8, cmd: u8, buff: *mut c_void) -> DRESULT {
    let _io = io();
    if dead() {
        return DRESULT_RES_ERROR;
    }
    ff_sdmmc_ioctl(pdrv, cmd, buff)
}

/// One transfer under [`IO`], and at an error at full speed in `fast`
/// mode the in-place slow-down and one more try (see the module docs).
/// One copy for every caller (`dyn`).
/// The display core's card reads (the player's): µs waiting for [`IO`]
/// and µs transferring, this frame ([`take_player`]) and their longest
/// single read since boot; the longest write transfer (a chunk, with the
/// card's busy time), any task. Which one a slow read was: another task's
/// transfer ahead of it, or the card itself.
static PLAYER_WAIT_US: AtomicU32 = AtomicU32::new(0);
static PLAYER_XFER_US: AtomicU32 = AtomicU32::new(0);
static PLAYER_WAIT_MAX_US: AtomicU32 = AtomicU32::new(0);
static PLAYER_XFER_MAX_US: AtomicU32 = AtomicU32::new(0);
static WRITE_MAX_US: AtomicU32 = AtomicU32::new(0);

/// The display core's reads waiting for [`IO`] now.
static PLAYER_WAITING: AtomicU32 = AtomicU32::new(0);
/// Other tasks' transfers that gave way to them, and the µs they waited.
static GAVE_WAY: AtomicU32 = AtomicU32::new(0);
static GAVE_WAY_US: AtomicU32 = AtomicU32::new(0);

/// Before another task's transfer: while a display-core read waits for
/// [`IO`], let it go first, for at most [`YIELD_MAX_US`]. A FreeRTOS mutex
/// is not fair: a CPU0 task with transfers back to back (a FatFs walk of a
/// big directory, a sector at a time; an upload's writes) gives it and
/// takes it straight back, and the display core's read waited out the
/// whole run (iso13: opens of ~470 ms and reads of ~18 ms a frame during
/// saves).
fn give_way() {
    if PLAYER_WAITING.load(Relaxed) == 0 {
        return;
    }
    let t0 = now_us();
    GAVE_WAY.fetch_add(1, Relaxed);
    loop {
        std::thread::yield_now();
        let waited = now_us().wrapping_sub(t0);
        if PLAYER_WAITING.load(Relaxed) == 0 || waited >= YIELD_MAX_US as u32 {
            GAVE_WAY_US.fetch_add(waited, Relaxed);
            return;
        }
        if waited > 200 {
            std::thread::sleep(std::time::Duration::from_millis(1));
        }
    }
}

/// The display core's card time since the last call: `(wait µs, transfer
/// µs)`, and reset (the main loop, per frame).
pub fn take_player() -> (u32, u32) {
    (PLAYER_WAIT_US.swap(0, Relaxed), PLAYER_XFER_US.swap(0, Relaxed))
}

fn now_us() -> u32 {
    // SAFETY: a plain clock read.
    unsafe { esp_idf_sys::esp_timer_get_time() as u32 }
}

/// The running task is the display core's (the main task: the player).
pub fn on_display_core() -> bool {
    // SAFETY: plain FreeRTOS queries of the running task.
    unsafe { esp_idf_sys::xTaskGetCurrentTaskHandle() == esp_idf_sys::xTaskGetCurrentTaskHandleForCore(1) }
}

fn transfer(write: bool, op: &mut dyn FnMut() -> Xfer) -> DRESULT {
    let mut r = timed(write, op);
    // Out of memory (not the card): the I/O lock free for a moment (the
    // task holding the memory may be waiting for it), then once more.
    if matches!(r, Err(e) if after_failure(e, true) == Next::Yield) {
        std::thread::sleep(MEM_RETRY_WAIT);
        r = timed(write, op);
    }
    match r {
        Ok(()) => DRESULT_RES_OK,
        Err(e) => {
            // SAFETY: a plain FreeRTOS query of the running task.
            let task = unsafe { esp_idf_sys::xTaskGetCurrentTaskHandle() } as usize;
            MEM_FAULTED.failed(task, Blame::of(e));
            if after_failure(e, false) == Next::SoftFail {
                bump(&MEM_FAILS);
            }
            DRESULT_RES_ERROR
        }
    }
}

/// The running task's last failed card transfer was out of memory, not the
/// card (`sdhealth` does not count the EIO it became; `fatidx` does not give
/// up its raw read for it).
pub fn memory_faulted_here() -> bool {
    // SAFETY: a plain FreeRTOS query of the running task.
    MEM_FAULTED.here(unsafe { esp_idf_sys::xTaskGetCurrentTaskHandle() } as usize)
}

/// One try of a transfer under [`IO`], timed for the display core's figures.
fn timed(write: bool, op: &mut dyn FnMut() -> Xfer) -> Xfer {
    let player = !write && on_display_core();
    if !player {
        give_way();
    }
    let t0 = now_us();
    if player {
        PLAYER_WAITING.fetch_add(1, Relaxed);
    }
    let io = io();
    if player {
        PLAYER_WAITING.fetch_sub(1, Relaxed);
    }
    let t1 = now_us();
    let r = transfer_locked(write, op);
    drop(io);
    let t2 = now_us();
    let (wait, xfer) = (t1.wrapping_sub(t0), t2.wrapping_sub(t1));
    if player {
        PLAYER_WAIT_US.fetch_add(wait, Relaxed);
        PLAYER_XFER_US.fetch_add(xfer, Relaxed);
        PLAYER_WAIT_MAX_US.fetch_max(wait, Relaxed);
        PLAYER_XFER_MAX_US.fetch_max(xfer, Relaxed);
    } else if write {
        WRITE_MAX_US.fetch_max(xfer, Relaxed);
    }
    r
}

fn transfer_locked(write: bool, op: &mut dyn FnMut() -> Xfer) -> Xfer {
    if dead() {
        return Err(esp_idf_sys::ESP_FAIL);
    }
    let khz = KHZ.load(Relaxed);
    let err = if take_sim(khz) {
        esp_idf_sys::ESP_FAIL
    } else {
        match op() {
            Ok(()) => return Ok(()),
            Err(e) => e,
        }
    };
    // Out of memory: not the card. Only CMD12, in case the shortage hit
    // below the IDF's sector layer (the SPI driver's own DMA copy of a
    // stack buffer, the SD-SPI host's block buffer) after the card took the
    // read command: the retry must not meet a card still sending. A card
    // not mid-transfer refuses it; its answer is ignored, never counted or
    // a slow-down, and nothing is recorded. See the module docs.
    if after_failure(err, true) != Next::Card {
        stop_card();
        return Err(err);
    }
    // Whatever happens next, the card first leaves the transfer that
    // failed (see `stop_locked`).
    stop_locked();
    if !card_speed::drop_on_error(mode(), khz) {
        return Err(err);
    }
    let ok = match slow_down_locked() {
        Err(e) => Err(e.why()),
        Ok(()) => Ok(op().is_ok()),
    };
    if ok != Ok(true) {
        stop_locked();
    }
    log::warn!(
        "microSD: {} error at 40 MHz: {}",
        if write { "write" } else { "read" },
        match ok {
            Ok(true) => "20 MHz, retry ok",
            Ok(false) => "20 MHz, retry failed",
            Err(why) => why,
        }
    );
    if ok == Ok(true) {
        Ok(())
    } else {
        Err(err)
    }
}

/// After a failed transfer, under [`IO`]: `STOP_TRANSMISSION` (CMD12),
/// then a status read (CMD13), results ignored. The driver returns from a
/// multi-block read at the first bad block's CRC without stopping the
/// card, which keeps sending data and answers nothing else: on a test board's
/// 64 GB card the retry at the safe clock and the transfers after it
/// failed that way (three errors in a row, a card-failure restart) until
/// this was added. A card that is not mid-transfer refuses CMD12.
///
/// **This does not recover a failed multi-block write.** A card in one
/// ignores command frames and waits for the Stop Tran token (0xFD), which
/// the driver sends only when the write succeeds. So a write error still
/// drops the clock and the write is tried again, but a card left
/// mid-write fails that retry and what follows until the card-failure
/// trip restarts the device (the old path). Sending the token ourselves
/// (a raw frame through `sdspi_host_start_command`) was written and not
/// kept: 60 uploads at 40 MHz on a test board's card never failed a write,
/// so it could not be shown to work.
fn stop_locked() {
    if stop_card() {
        bump(&STOPS);
    }
}

/// [`stop_locked`]'s commands alone, results ignored (no recovery
/// counted): `false` with no card mounted.
fn stop_card() -> bool {
    let card = CARD.load(Relaxed);
    if card.is_null() {
        return false;
    }
    // SAFETY: the mounted card (non-null under `IO`); no transfer in flight.
    unsafe {
        let host = &(*card).host;
        if let Some(run) = host.do_transaction {
            let mut cmd = esp_idf_sys::sdmmc_command_t {
                opcode: esp_idf_sys::MMC_STOP_TRANSMISSION,
                flags: (esp_idf_sys::SCF_CMD_AC | esp_idf_sys::SCF_RSP_R1B) as i32,
                timeout_ms: 1000,
                ..Default::default()
            };
            let _ = run(host.slot, &mut cmd);
        }
        let _ = esp_idf_sys::sdmmc_get_status(card);
    }
    true
}

/// The test hook (`bench` builds only): a transfer at full speed that
/// fails on purpose.
#[cfg(feature = "bench")]
fn take_sim(khz: u32) -> bool {
    let n = SIM_ERRORS.load(Relaxed);
    if n == 0 || khz <= SAFE_KHZ {
        return false;
    }
    SIM_ERRORS.store(n - 1, Relaxed);
    true
}

#[cfg(not(feature = "bench"))]
fn take_sim(_khz: u32) -> bool {
    false
}

/// Why the clock was not changed.
enum ClockErr {
    /// Nothing was touched: the card runs at the clock it had.
    Refused(&'static str),
    /// The SPI device was removed and could not be added back: the card is
    /// unusable until a restart ([`DEAD`]).
    Dead,
}

impl ClockErr {
    fn why(&self) -> &'static str {
        match self {
            ClockErr::Refused(r) => r,
            ClockErr::Dead => "SPI device lost; restarting",
        }
    }
}

/// The automatic slow-down, under [`IO`]: the record first (so a crash in
/// the driver, or a lost device, still boots slow), then the clock.
fn slow_down_locked() -> Result<(), ClockErr> {
    sdhealth::slowed(SERIAL.load(Relaxed));
    set_clock_locked(SAFE_KHZ)?;
    bump(&SLOWDOWNS);
    if PROBE.load(Relaxed) == RUNNING {
        PROBE.store(SLOWED, Relaxed);
    }
    sdhealth::mounted(SAFE_KHZ, true);
    Ok(())
}

/// The card's clock, changed in place; the caller holds [`IO`].
fn set_clock_locked(khz: u32) -> Result<(), ClockErr> {
    let card = CARD.load(Relaxed);
    if card.is_null() {
        return Err(ClockErr::Refused("no card"));
    }
    if KHZ.load(Relaxed) == khz {
        return Ok(());
    }
    // SAFETY: an argument-free read of the heap's accounting.
    let block = unsafe {
        esp_idf_sys::heap_caps_get_largest_free_block(esp_idf_sys::MALLOC_CAP_INTERNAL)
    };
    if block < config::SD_CLOCK_HEAP {
        return Err(ClockErr::Refused("low memory"));
    }
    // SAFETY: `card` is the mounted card's (non-null under `IO`, see
    // `detach`), and no transfer is in flight while `IO` is held.
    unsafe {
        let host = &(*card).host;
        let set = host.set_card_clk.ok_or(ClockErr::Refused("no clock control"))?;
        // It removes the device, then adds it at the new clock: a failure
        // leaves no device. Once more, then the card is given up.
        if set(host.slot, khz) != esp_idf_sys::ESP_OK && set(host.slot, khz) != esp_idf_sys::ESP_OK {
            DEAD.store(true, Relaxed);
            CARD.store(core::ptr::null_mut(), Relaxed);
            KHZ.store(0, Relaxed);
            return Err(ClockErr::Dead);
        }
        (*card).real_freq_khz = khz as i32;
    }
    KHZ.store(khz, Relaxed);
    Ok(())
}

/// The clock now (0: no card), for the trip and status.
pub fn khz() -> u32 {
    KHZ.load(Relaxed)
}

/// What a request to change the clock did.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Applied {
    /// In effect now.
    Now,
    /// No card mounted: the next mount uses it.
    AtMount,
    /// The clock could not be changed in place: the caller restarts, which
    /// applies it (the setting and the record are saved first).
    Restart,
}

impl Applied {
    pub fn name(self) -> &'static str {
        match self {
            Applied::Now => "now",
            Applied::AtMount => "at_mount",
            Applied::Restart => "restart",
        }
    }
}

/// Bring the mounted card to the clock the setting and its record call
/// for (and, with `probe`, probe it if that is full speed in `fast`). Also
/// `check_card`'s way back to full speed for a different card than the
/// record's (on the boot task before the handover, the record forgotten
/// first). [`Applied::Restart`]: the caller restarts.
pub fn settle(probe: bool) -> Applied {
    let applied = {
        let _io = io();
        if CARD.load(Relaxed).is_null() {
            return if dead() { Applied::Restart } else { Applied::AtMount };
        }
        let want = card_speed::clock_for(mode(), sdhealth::is_slow(SERIAL.load(Relaxed)), CAPPED.load(Relaxed));
        match set_clock_locked(want.khz) {
            Ok(()) => {
                sdhealth::mounted(want.khz, want.fallback);
                Applied::Now
            }
            Err(e) => {
                log::error!("microSD: clock change: {}", e.why());
                Applied::Restart
            }
        }
    };
    if applied == Applied::Now && probe {
        probe_soon(std::time::Duration::ZERO);
    }
    applied
}

/// `card_speed` changed (`PUT /api/config`, saved): in effect at once when
/// a card is mounted; [`Applied::Restart`]: the caller restarts.
pub fn set_mode(new: CardSpeed) -> Applied {
    let old = mode();
    MODE.store(new.as_u8(), Relaxed);
    if old == new {
        return if CARD.load(Relaxed).is_null() { Applied::AtMount } else { Applied::Now };
    }
    settle(true)
}

/// "Try full speed again" (`POST /api/card/full-speed`): forget this
/// card's slow-clock record and go back to full speed, at once when a card
/// is mounted (and probe it). `test_errors`: the test hook, that many
/// transfers at full speed fail on purpose (the probe is skipped, so the
/// player's or a download's transfer meets them). [`Applied::Restart`]:
/// the caller restarts (the record is cleared at that boot too).
pub fn full_speed_again(test_errors: u32) -> Result<Applied, &'static str> {
    if mode() == CardSpeed::Safe {
        return Err("card_speed is safe: the card always runs at the safe speed");
    }
    sdhealth::full_again();
    CAPPED.store(false, Relaxed);
    // A hook's failures left from before (they fire at full speed only)
    // go: this one arms its own or none.
    #[cfg(feature = "bench")]
    SIM_ERRORS.store(test_errors.min(20), Relaxed);
    if test_errors > 0 {
        PROBE.store(SKIPPED, Relaxed);
    }
    let a = settle(test_errors == 0);
    if a == Applied::Restart {
        // NVS may still hold the record (the network worker copies it):
        // the next boot forgets it.
        sdhealth::request_clear();
    }
    Ok(a)
}

// ---------------------------------------------------------------------------
// The probe
// ---------------------------------------------------------------------------

/// Start the probe on a task of its own after `delay`, if the card is at
/// full speed in `fast`, the player has it (not an unreadable card
/// the boot task holds), one is not running already and the heap has room
/// for the task ([`config::SD_PROBE_HEAP`]).
pub fn probe_soon(delay: std::time::Duration) {
    if !card_speed::should_probe(mode(), khz()) || !crate::CARD_READY.load(Relaxed) {
        return;
    }
    // SAFETY: an argument-free read of the heap's accounting.
    let block = unsafe {
        esp_idf_sys::heap_caps_get_largest_free_block(esp_idf_sys::MALLOC_CAP_INTERNAL)
    };
    if block < config::SD_PROBE_HEAP {
        PROBE.store(SKIPPED, Relaxed);
        return;
    }
    if PROBE_TASK.compare_exchange(false, true, AcqRel, Relaxed).is_err() {
        return;
    }
    PROBE.store(WAITING, Relaxed);
    let spawned = crate::task::spawn_core0(
        b"sd-probe\0",
        config::SD_PROBE_STACK,
        1,
        Box::new(move || {
            std::thread::sleep(delay);
            probe();
            PROBE_TASK.store(false, Release);
        }),
    )
    .is_ok();
    if !spawned {
        PROBE.store(SKIPPED, Relaxed);
        PROBE_TASK.store(false, Release);
    }
}

/// One raw read of `count` sectors from `sector` into `buf`, through
/// [`transfer`] (so an error slows the card down as any would).
fn read_raw(buf: &mut [u32], sector: u32, count: u32) -> bool {
    transfer(false, &mut || {
        if CARD.load(Relaxed).is_null() {
            return Err(esp_idf_sys::ESP_FAIL);
        }
        // SAFETY: under `IO` (held by `transfer`), so `CARD` is the
        // mounted card; `buf` holds `count` sectors.
        unsafe { sectors(0, false, buf.as_mut_ptr().cast(), sector, count) }
    }) == DRESULT_RES_OK
}

/// Still the card the probe started on, at full speed in `fast`;
/// waits (up to [`config::SD_PROBE_WAIT`] in all) while the cache builder's
/// task is up or a transfer shares the card, so the probe never adds to
/// their load.
fn may_read(gen: u32, waited: &mut std::time::Duration) -> bool {
    loop {
        if GEN.load(Relaxed) != gen || KHZ.load(Relaxed) != FULL_KHZ || mode() != CardSpeed::Fast {
            return false;
        }
        if !crate::cache_builder::task_up() && !crate::cache_builder::transfer_in_flight() {
            return true;
        }
        if *waited >= config::SD_PROBE_WAIT {
            return false;
        }
        std::thread::sleep(config::SD_PROBE_BUSY_POLL);
        *waited += config::SD_PROBE_BUSY_POLL;
    }
}

fn probe() {
    let gen = GEN.load(Relaxed);
    let mut waited = std::time::Duration::ZERO;
    let chunk = config::SD_PROBE_CHUNK;
    let mut buf: Vec<u32> = Vec::new();
    if !may_read(gen, &mut waited) || buf.try_reserve_exact(chunk as usize * 128).is_err() {
        PROBE.store(SKIPPED, Relaxed);
        return;
    }
    buf.resize(chunk as usize * 128, 0);
    PROBE.store(RUNNING, Relaxed);
    let mut done = true;
    for (sector, count) in card_speed::plan(config::SD_PROBE_START, SECTORS.load(Relaxed), config::SD_PROBE_BYTES, chunk) {
        if !may_read(gen, &mut waited) || !read_raw(&mut buf, sector, count) {
            done = false;
            break;
        }
        std::thread::sleep(config::SD_PROBE_PAUSE);
    }
    let state = if PROBE.load(Relaxed) == SLOWED {
        SLOWED
    } else if done {
        CLEAN
    } else {
        SKIPPED
    };
    PROBE.store(state, Relaxed);
}

/// `sd`'s fields from here (after `sdhealth`'s): the probe, this boot's
/// in-place slow-downs and recoveries. Written straight into the status
/// reply's `format!` (no `String` of its own).
pub struct Status;

impl core::fmt::Display for Status {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        write!(
            f,
            r#""probe":{},"slowdowns":{},"recoveries":{}"#,
            PROBE_NAMES[PROBE.load(Relaxed) as usize % PROBE_NAMES.len()],
            SLOWDOWNS.load(Relaxed),
            STOPS.load(Relaxed)
        )
    }
}

/// The emulator's Connect image only (`connect-test`): the card I/O the
/// network worker does itself (sector reads and writes, directory opens),
/// so the lane can show a refused remote command touched no card at all
/// (`GET /api/test/card-io`).
#[cfg(feature = "connect-test")]
pub mod worker_io {
    use core::sync::atomic::{AtomicPtr, AtomicU32, Ordering::Relaxed};
    static TASK: AtomicPtr<core::ffi::c_void> = AtomicPtr::new(core::ptr::null_mut());
    static READS: AtomicU32 = AtomicU32::new(0);
    static WRITES: AtomicU32 = AtomicU32::new(0);
    static DIRS: AtomicU32 = AtomicU32::new(0);

    fn mine() -> bool {
        // SAFETY: the calling task's own handle.
        let me = unsafe { esp_idf_sys::xTaskGetCurrentTaskHandle() } as *mut core::ffi::c_void;
        !me.is_null() && me == TASK.load(Relaxed)
    }

    /// The network worker, each turn: this task is the one counted.
    pub fn mark_worker() {
        // SAFETY: the calling task's own handle.
        TASK.store(unsafe { esp_idf_sys::xTaskGetCurrentTaskHandle() } as *mut core::ffi::c_void, Relaxed);
    }

    pub(super) fn note(write: bool) {
        if mine() {
            (if write { &WRITES } else { &READS }).fetch_add(1, Relaxed);
        }
    }

    /// A directory opened (`f_opendir`) by the caller.
    pub fn note_dir() {
        if mine() {
            DIRS.fetch_add(1, Relaxed);
        }
    }

    pub fn json() -> String {
        #[cfg(feature = "connect-formula-add")]
        let verifies = crate::connect::gallery_verifies();
        #[cfg(not(feature = "connect-formula-add"))]
        let verifies = 0;
        format!(r#"{{"reads":{},"writes":{},"dirs":{},"verifies":{verifies}}}"#, READS.load(Relaxed), WRITES.load(Relaxed), DIRS.load(Relaxed))
    }
}
