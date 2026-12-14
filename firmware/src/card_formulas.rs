//! The card's Formulas prepared on the display: every `/formulas/<stem>.psi`
//! whose compiled `<stem>.psb` beside it is missing or stale is compiled
//! here: at boot, before the card is handed over to the player and before
//! the network starts (the boot task, CPU0, [`prepare_at_boot`], for
//! [`BOOT_BUDGET`] at most), when the heap has the most it will have (a
//! running panel with GIFs playing and WiFi up has ~55-67 KB free, too
//! little for most compiles: after an update to ABI 4 a test panel's eight
//! all stayed short of memory, 2026-12-01); what is left, by retries and
//! the web app (`card_formulas.unprepared` in the status: it prepares
//! them). So a card filled on a computer plays its
//! Formulas with no web app, and a firmware update that changed the
//! compiled format (`psi::psb::ABI`) does not leave them unplayable. Until
//! one is ready the playlist skips it, and a look or start-up show of it
//! falls back; a look picks it up once it is written
//! (`formula_look::file_changed`, as a save does).
//!
//! **One pass over the directory.** FatFs's `f_readdir` gives each entry's
//! name, size and date at once: every lookup by name is a linear scan of
//! the directory, so nothing is opened or `stat`ed per file except a
//! `.psb` whose header must be read (a mark, below, or every `.psb` when
//! the format may have changed: `/formulas/.psb-abi` records the ABI the
//! last full check ran under, and when it is this player's no header is
//! read at all).
//!
//! **Stale** is: no `.psb`; one older than its `.psi` (FAT's 2 s stamps);
//! one not of this player's format (when checked). Every `.psb` written
//! here is given its `.psi`'s date (`f_utime`, FatFs's own fields: no
//! clock needed, none with WiFi off), so it is current until the source
//! changes. An empty `.psb` not older than its source is the web app's
//! record of a source that does not compile: not tried again until it
//! changes.
//!
//! **No crash loop.** Before a source is compiled its `.psb` is written as
//! a mark ([`MARK`], `PSB` with ABI 0, and the source's size and date): a
//! compile that crashes the board leaves it, and the next start counts the
//! source as one that does not compile, until the source changes. A
//! compile error leaves the mark too. A crash anywhere else in the pass (a
//! count in RTC memory, [`boot`]) stops it after
//! [`config::CARD_COMPILE_CRASHES_OFF`] starts in a row, until a power-on
//! or an update. An unreadable or too long source is marked the same way.
//! A compile's writes: the mark, the result over it, one `f_utime`.
//!
//! **One at a time, within the heap, giving way.** Each compile runs on a
//! task of its own ([`STACK_SMALL`], again on [`STACK`] when nested deeper, `psi_stack::run_with_prio`, CPU0 at priority 1,
//! under the network, the httpd and the read-ahead, whoever calls it) and
//! starts only if the heap has its stack, `psi::compile_heap_estimate` of
//! the source (its whole peak), a look program if it has a `look` line, and
//! [`RESERVE`] free ([`BOOT_RESERVE`] at boot), with two free blocks, the
//! stack's and the compile's largest list's (`psi::compile_largest_block`:
//! its tokens, 12 B each; a 22 KB Formula's ~33 KB); otherwise the network worker tries it again later
//! ([`tick`]: one compile a tick, only once the heap has room,
//! [`RETRY_OFFLINE`]/[`RETRY_ONLINE`]), then it is left for the next start.
//! Each compile holds `cache_builder::busy()`, as a transfer does: the cache
//! builder stops for it (and goes on after) rather than the compiles
//! waiting for the builder; between files the pass waits for a transfer
//! on the card to end, and a moment after a late frame. The bytes are
//! `psi::build`'s: what the web app and `psi build` write.
//!
//! The counts go to the log and to `/api/status` (`card_formulas`).

use opendmd_core::psi;
use std::fs;
use std::io::Read;
use std::sync::atomic::{AtomicBool, AtomicU32};
use std::sync::atomic::Ordering::{Relaxed, SeqCst};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use crate::config;

/// The compile task's stack. The parser recurses up to `psi::MAX_DEPTH`
/// levels: the deepest of the lane's Formulas nested to the cap (calls,
/// brackets, `?:`, `if` in `draw`, user functions, sprite reads) used
/// ~20 KB of it; `emu-offline` asserts 8 KB left for each.
pub const STACK: usize = 32 * 1024;
/// The stack a compile is tried on first: the gallery's Formulas use ~5 KB
/// of it (Neon city 5.2 KB, Rift patrol 4.7 KB: emu-recompile), a compile
/// nested past what it holds stops at its floor ([`FLOOR_MARGIN`] above its
/// end: `psi::set_stack_floor`) as short of memory, and is tried again on
/// [`STACK`] when the heap holds that. 12 KB less to find than [`STACK`].
pub const STACK_SMALL: usize = 20 * 1024;
/// A stack floor's margin over the stack's end: what the compile's phases
/// after the parse (unchecked) and the deepest calls below a parser level
/// (the allocator's, an error's text) take beyond its deepest level, and
/// the task's entry. 8 KB: `emu-offline` asserts as much left for each of
/// its Formulas nested to the cap (fncall's 11.4 KB stays under the floor
/// and leaves 9 KB; the deeper ones stop at it and go to [`STACK`]).
const FLOOR_MARGIN: usize = 8 * 1024;
/// The heap a compile leaves for everyone else: what the network's
/// transients take while the panel plays, the figure the other CPU0 work
/// on the card leaves too (`config::FATIDX_SLICE_KEEP`), and above the
/// player's own yield lines (`config::AHEAD_YIELD_HEAP`,
/// `config::GLOW_YIELD_HEAP`), so a compile never makes the panel shed its
/// read-ahead or glow.
const RESERVE: usize = 20 * 1024;
/// The boot's pass leaves this (before the card is handed over and the
/// network starts: only the start-up show runs beside it).
const BOOT_RESERVE: usize = 12 * 1024;
/// The boot's pass is under way ([`prepare_at_boot`]).
static BOOTING: AtomicBool = AtomicBool::new(false);
/// At most this many `.psi` files are looked at in one pass.
const MAX_FILES: usize = 256;
/// A compile the heap could not hold is tried again after this long, this
/// many times, and only once the heap has risen to what the least of them
/// needs; online (where the web app prepares Formulas too, and the heap is
/// the network's as well) fewer, further apart.
const RETRY_OFFLINE: (Duration, u32) = (Duration::from_secs(30), 20);
const RETRY_ONLINE: (Duration, u32) = (Duration::from_secs(60), 2);
/// The boot's pass compiles for this long at most: it runs before the
/// network starts (the heap is the most it will be: a running panel with
/// WiFi up has ~55-67 KB free, too little for most compiles), so the
/// network waits for it. Only when there is something to prepare (an
/// update that changed the compiled format, Formulas copied onto the card);
/// the rest goes to the retries and the web app (which prepares them too).
pub const BOOT_BUDGET: Duration = Duration::from_secs(30);

/// [`BOOT_BUDGET`]; a test image (`emu-census`) takes the card's
/// `/formulas/.test-boot-budget-ms` instead when there is one (the
/// recompile lane's cut-short case).
#[optimize(size)]
fn boot_budget() -> Duration {
    #[cfg(feature = "emu-census")]
    if let Some(ms) = fs::read_to_string(format!("{}/formulas/.test-boot-budget-ms", config::SD_MOUNT))
        .ok()
        .and_then(|t| t.trim().parse::<u64>().ok())
    {
        log::info!("formulas: the boot's budget is {ms} ms (a test image)");
        return Duration::from_millis(ms);
    }
    BOOT_BUDGET
}

/// A compile stops after this long (as short of memory: tried again later
/// or by the web app), or at the boot's budget if that comes first.
const COMPILE_MAX: Duration = Duration::from_secs(5);
/// After a late frame, compiles wait this long.
const AFTER_LATE: Duration = Duration::from_secs(5);
/// Card reads and writes go in pieces of this size, the CPU yielded
/// between them.
const CHUNK: usize = 2 * 1024;
/// Compiled files the player refused (`engine::set_formula_refused`), to be
/// prepared again: the card's list of them (hashes of their paths).
const REDO_FILE: &str = ".psb-redo";
/// The most keys it holds (each once).
const REDO_MAX: usize = 64;
/// The mark written before a compile: `PSB`, ABI 0, then the source's
/// size and FAT date (date << 16 | time), little-endian.
const MARK: &[u8; 4] = b"PSB\0";
const MARK_LEN: u32 = 12;
/// After the mark, the note that the compile took too long (`psb::SLOW`
/// where it plays).
const MARK_SLOW: u8 = b'T';
/// The ABI the last full check of the card's `.psb` headers ran under.
const ABI_FILE: &str = ".psb-abi";

/// What [`ABI_FILE`] holds: the ABI (its first byte, as earlier firmware
/// reads it), then a sum of every `.psb`'s name, size and date (hex, 16)
/// and a line end: a `.psb` written, removed or replaced since (by anything)
/// changes it, and the headers are read again.
fn abi_record(entries: &[Entry]) -> Vec<u8> {
    let mut sum = 0u64;
    for e in entries.iter().filter(|e| stem(&e.name, ".psb").is_some()) {
        let mut h = 0xcbf2_9ce4_8422_2325u64;
        for b in e.name.bytes().map(|b| b.to_ascii_lowercase()).chain(e.size.to_le_bytes()).chain(e.stamp.to_le_bytes()) {
            h = (h ^ u64::from(b)).wrapping_mul(0x0100_0000_01b3);
        }
        sum = sum.wrapping_add(h);
    }
    let mut out = vec![psi::psb::ABI, b' '];
    out.extend_from_slice(format!("{sum:016x}\n").as_bytes());
    out
}

/// What a mount found and did.
#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
pub struct Counts {
    /// `.psi` files seen.
    pub sources: u32,
    /// Their `.psb` already current.
    pub current: u32,
    /// Compiled now.
    pub prepared: u32,
    /// Do not compile (an empty `.psb` or a mark beside them says so).
    pub failed: u32,
    /// Not compiled: the heap was short (tried again later, or at the next
    /// start).
    pub short: u32,
    /// Not tried yet: the card was busy, or past a retry's one compile.
    pub queued: u32,
    /// Free heap at the lowest point measured around a compile (B; 0: none).
    pub heap_low: u32,
    /// The least of the compile task's stack left unused (B; 0: none).
    pub stack_left: u32,
    /// The least heap a compile that was short needed (B; 0: none).
    pub min_need: u32,
    /// Compiled, but the card would not take the `.psb` (the write failed):
    /// nothing left beside the source, so the next start compiles it again.
    /// Not short of memory: never in a retry's list.
    pub write_failed: u32,
}

static LAST: Mutex<Option<Counts>> = Mutex::new(None);
/// When a file in `/formulas` was last written, moved or deleted over HTTP
/// (ms since boot, 0: not since the last count): the network worker counts
/// again a moment after ([`tick`]), so the status never keeps a deleted
/// Formula, or one the web app prepared meanwhile, until the next start.
static CHANGED_AT: AtomicU32 = AtomicU32::new(0);
/// The settings the boot's pass had (for a count again, [`recount`]).
static SETTINGS: OnceLock<Arc<Mutex<crate::nvs_config::Settings>>> = OnceLock::new();
/// A count again waits this long after the last change (a save writes two
/// files; a delete of several, many).
const RECOUNT_AFTER: u32 = 2_000;

/// The mount compile in flight (`GUARD_MAGIC` in the first word) and the
/// boots in a row it was in flight at a crash (the second, with its
/// complement), kept across a restart in RTC slow memory (`.rtc_noinit`;
/// plain word loads and stores only), as `fatidx`'s guard.
#[link_section = ".rtc_noinit"]
static mut GUARD: [u32; 2] = [0; 2];
const GUARD_MAGIC: u32 = 0x5053_4243;
/// The crashes in a row this boot found.
static CRASHES: AtomicU32 = AtomicU32::new(0);
/// The card would not take a compiled file this start: no more compiles
/// until the next (a failing card must not take up to [`MAX_FILES`] more
/// failing writes; the retries stop too).
static WRITES_STOPPED: AtomicBool = AtomicBool::new(false);

fn guard(i: usize) -> &'static AtomicU32 {
    // SAFETY: a word of `GUARD`, only ever accessed through this view
    // (loads and stores).
    unsafe { AtomicU32::from_ptr((&raw mut GUARD).cast::<u32>().add(i)) }
}

fn crashes_word(n: u32) -> u32 {
    (n & 0xFFFF) | (!n & 0xFFFF) << 16
}

/// First thing at boot (`main`, beside `fatidx::boot`): a mount compile in
/// flight when the board crashed counts; a power-on (RTC memory lost)
/// starts again from none.
pub fn boot(crashed: bool, power_on: bool) {
    let w = guard(1).load(Relaxed);
    let stored = if w >> 16 == !w & 0xFFFF { w & 0xFFFF } else { 0 };
    let mut n = if power_on { 0 } else { stored };
    if guard(0).load(Relaxed) == GUARD_MAGIC && crashed {
        n += 1;
    }
    guard(0).store(0, Relaxed);
    guard(1).store(crashes_word(n), Relaxed);
    CRASHES.store(n, Relaxed);
    if n > 0 {
        log::warn!("formulas: the card's Formulas were being prepared when the board crashed ({n} in a row)");
    }
}

/// A new firmware booted (`restarts::booted_after_update`): the crashes
/// counted were the old one's.
pub fn forget_crashes() {
    guard(1).store(crashes_word(0), Relaxed);
}

/// A remote add landed a Formula (`connect::fadd`): a new source with a
/// current `.psb`, or (`refill`) a source's `.psb` made current: the
/// status's counts follow, as the mount pass would count them.
#[cfg(feature = "connect-formula-add")]
pub fn note_added(refill: bool) {
    let mut last = LAST.lock().unwrap_or_else(|p| p.into_inner());
    let c = last.get_or_insert_with(Counts::default);
    if !refill {
        c.sources += 1;
    }
    c.current = (c.current + 1).min(c.sources);
}

/// `,"card_formulas":{…}` for `/api/status` (null before a card mounted).
#[optimize(size)]
pub fn status_json() -> String {
    // GIFs' own Formulas (`gifs`): the GIFs the panel knows have one, the
    // list full, and those of them it could not prepare at the start.
    let gifs = {
        let (known, full) = crate::gif_formulas::counts();
        let g = GIF_LAST.lock().map(|g| g.unwrap_or_default()).unwrap_or_default();
        format!(
            r#","gifs":{{"known":{known},"full":{full},"sources":{},"current":{},"prepared":{},"failed":{},"unprepared":{}}}"#,
            g.sources,
            g.current,
            g.prepared,
            g.failed,
            g.short + g.queued + g.write_failed
        )
    };
    match *LAST.lock().unwrap_or_else(|p| p.into_inner()) {
        None => r#","card_formulas":null"#.into(),
        // `unprepared`: Formulas on the card the panel can't play until they
        // are prepared (the web app does it when it sees any); `retrying`:
        // the panel tries again by itself.
        Some(c) => format!(
            r#","card_formulas":{{"sources":{},"current":{},"prepared":{},"failed":{},"short_of_memory":{},"queued":{},"write_failed":{},"unprepared":{},"retrying":{}{gifs}}}"#,
            c.sources,
            c.current,
            c.prepared,
            c.failed,
            c.short,
            c.queued,
            c.write_failed,
            c.short + c.queued + c.write_failed,
            RETRY.try_lock().map_or(true, |r| r.is_some())
        ),
    }
}

/// The start's counts of GIFs' own Formulas ([`gif_pass`]).
static GIF_LAST: Mutex<Option<Counts>> = Mutex::new(None);

/// Folders under `/formulas/gifs/` walked at most, and how deep.
const GIF_DIRS: usize = 64;
const GIF_DEPTH: u8 = 4;

/// Every folder in `card_dir` (card-absolute), in one pass; none whose
/// name starts with a dot (the kept versions' `.abiN`).
fn dirs(card_dir: &str) -> Vec<String> {
    use esp_idf_sys as sys;
    let mut out = Vec::new();
    let Ok(path) = std::ffi::CString::new(format!("0:{card_dir}")) else {
        return out;
    };
    // SAFETY: plain data FatFs fills, the directory closed before return.
    unsafe {
        let mut d: sys::FF_DIR = std::mem::zeroed();
        if sys::f_opendir(&mut d, path.as_ptr()) != sys::FRESULT_FR_OK {
            return out;
        }
        let mut fi: sys::FILINFO = std::mem::zeroed();
        while sys::f_readdir(&mut d, &mut fi) == sys::FRESULT_FR_OK && fi.fname[0] != 0 {
            if fi.fattrib as u32 & sys::AM_DIR != 0 {
                if let Ok(name) = std::ffi::CStr::from_ptr(fi.fname.as_ptr()).to_str() {
                    if !name.starts_with('.') {
                        out.push(name.to_string());
                    }
                }
            }
            if out.len() >= GIF_DIRS {
                break;
            }
        }
        sys::f_closedir(&mut d);
    }
    out
}

/// GIFs' own Formulas (`/formulas/gifs/<the GIF's folder>/<name>.psi`,
/// `layout::gif_formula`), once a start: one walk of `/formulas/gifs/`
/// (a listing a folder, no lookup a file) fills the list the player finds
/// them by (`gif_formulas`), whatever else this start does; then, when
/// `compile` allows, each folder's sources with a missing or stale `.psb`
/// are compiled as the Formulas list's are ([`pass_in`] a folder, within the same
/// time). Their counts are their own (`card_formulas.gifs`): the web app's
/// count of Formulas to prepare is the list's only.
#[optimize(size)]
#[inline(never)]
fn gif_pass(settings: &Arc<Mutex<crate::nvs_config::Settings>>, opts: Option<Opts>) {
    let t0 = Instant::now();
    let mut known = opendmd_core::gif_formulas::Known::new();
    let mut c = Counts::default();
    let mut shorts = Vec::new();
    let mut todo: Vec<(String, u8)> = vec![(opendmd_core::layout::GIF_FORMULAS.to_string(), 0)];
    let mut walked = 0usize;
    while let Some((d, depth)) = todo.pop() {
        walked += 1;
        if depth < GIF_DEPTH && walked + todo.len() < GIF_DIRS {
            todo.extend(dirs(&d).into_iter().map(|n| (format!("{d}/{n}"), depth + 1)));
        }
        let mut any = false;
        for e in list(&d) {
            if stem(&e.name, ".psi").is_some() {
                if let Some(gif) = opendmd_core::layout::formula_gif(&format!("{d}/{}", e.name)) {
                    known.add(&gif);
                    any = true;
                }
            }
        }
        if let (true, Some(o)) = (any, opts) {
            // (Under the boot pass's guard: `prepare_after_handover`.)
            let (cc, _) = pass_in(&d, settings, &mut shorts, o, &[], &[]);
            c.sources += cc.sources;
            c.current += cc.current;
            c.prepared += cc.prepared;
            c.failed += cc.failed;
            c.short += cc.short;
            c.queued += cc.queued;
            c.write_failed += cc.write_failed;
        }
    }
    let n = known.len();
    let full = known.is_full();
    crate::gif_formulas::replace(known);
    *GIF_LAST.lock().unwrap_or_else(|p| p.into_inner()) = Some(c);
    if n > 0 || full {
        log::info!(
            "formulas: {n} GIFs with a Formula of their own{} ({walked} folders, in {} ms): {} prepared now, {} do not compile, {} not ready{}",
            if full { ", the list full: the rest play plain" } else { "" },
            t0.elapsed().as_millis(),
            c.prepared,
            c.failed,
            c.short + c.queued + c.write_failed,
            if shorts.is_empty() { String::new() } else { format!(" ({})", shorts.join(", ")) }
        );
    }
}

/// A directory entry as `f_readdir` gives it.
struct Entry {
    name: String,
    size: u32,
    /// FAT date << 16 | time: compares as the time does.
    stamp: u32,
    fdate: u16,
    ftime: u16,
}

/// Every file in `card_dir` (card-absolute), in one pass.
fn list(card_dir: &str) -> Vec<Entry> {
    use esp_idf_sys as sys;
    let mut out = Vec::new();
    let Ok(path) = std::ffi::CString::new(format!("0:{card_dir}")) else {
        return out;
    };
    // SAFETY: plain data FatFs fills, the directory closed before return.
    unsafe {
        let mut d: sys::FF_DIR = std::mem::zeroed();
        if sys::f_opendir(&mut d, path.as_ptr()) != sys::FRESULT_FR_OK {
            return out;
        }
        let mut fi: sys::FILINFO = std::mem::zeroed();
        while sys::f_readdir(&mut d, &mut fi) == sys::FRESULT_FR_OK && fi.fname[0] != 0 {
            if fi.fattrib as u32 & sys::AM_DIR == 0 {
                let name = std::ffi::CStr::from_ptr(fi.fname.as_ptr());
                if let Ok(name) = name.to_str() {
                    out.push(Entry {
                        name: name.to_string(),
                        size: fi.fsize as u32,
                        stamp: (u32::from(fi.fdate) << 16) | u32::from(fi.ftime),
                        fdate: fi.fdate,
                        ftime: fi.ftime,
                    });
                }
            }
            if out.len() >= 4 * MAX_FILES {
                break;
            }
        }
        sys::f_closedir(&mut d);
    }
    out
}

/// Card Formulas a remote `formulas` opens (a `.psb` header each), at
/// most, per page.
#[cfg(feature = "connect")]
pub const REMOTE_OPENS: usize = 48;
/// The most `.psb` files a `formulas` pass notes (by a hash of the stem:
/// 4 B each).
#[cfg(feature = "connect")]
const REMOTE_PSB_MAX: usize = 512;

/// Every file in `/formulas`, one `f_readdir` pass: `f(name, size)` for
/// each (no lookup per file). False: no such directory.
#[cfg(feature = "connect")]
fn each_file(mut f: impl FnMut(&str, u32) -> bool) -> bool {
    use esp_idf_sys as sys;
    #[cfg(feature = "connect-test")]
    crate::cardspeed::worker_io::note_dir();
    let Ok(dir) = std::ffi::CString::new("0:/formulas") else {
        return false;
    };
    // SAFETY: plain data FatFs fills, the directory closed before return.
    unsafe {
        let mut d: sys::FF_DIR = std::mem::zeroed();
        if sys::f_opendir(&mut d, dir.as_ptr()) != sys::FRESULT_FR_OK {
            return false;
        }
        let mut fi: sys::FILINFO = std::mem::zeroed();
        while sys::f_readdir(&mut d, &mut fi) == sys::FRESULT_FR_OK && fi.fname[0] != 0 {
            if fi.fattrib as u32 & sys::AM_DIR == 0 {
                if let Ok(name) = std::ffi::CStr::from_ptr(fi.fname.as_ptr()).to_str() {
                    if !f(name, fi.fsize as u32) {
                        break;
                    }
                }
            }
        }
        sys::f_closedir(&mut d);
    }
    true
}

/// One page of the card's Formulas a remote controller can play
/// (Connect's `formulas`, on the network worker; protocol 5.6), into
/// `out`: each `/formulas/<stem>.psi` with a stem a remote `play` may name
/// (`proto::formula_stem_ok`) and a `.psb` beside it compiled for this
/// player, as `[stem, name]`, the name from the `.psb`'s header (its
/// source's `name "…"` line), else the stem's title; in stem order, the
/// stems after `after`. There is no list of them in RAM, so:
///
/// 1. one `f_readdir` pass notes the stems that have a `.psb` larger than
///    a mark (a hash each, at most [`REMOTE_PSB_MAX`]);
/// 2. a second notes the [`REMOTE_OPENS`] smallest `.psi` stems after
///    `after` among those (a stem without a `.psb` costs no lookup);
/// 3. only those are opened, in order, for a header of at most 261 bytes,
///    until `out` is full.
///
/// Nothing is written, nothing `stat`ed. A transfer on the card stops the
/// page at once (never a wait: the controller asks for the rest later).
/// `(cut, next)`: stopped before the last candidate, and the stem the next
/// page starts after (the last one looked at).
#[cfg(feature = "connect")]
pub fn remote_list(out: &mut opendmd_core::connect::proto::FormulaList, after: Option<&str>) -> (bool, Option<String>) {
    use opendmd_core::connect::proto::formula_stem_ok;
    let t0 = Instant::now();
    let h = |stem: &str| key(stem);
    // 1. The stems with a compiled file worth a look.
    let mut built: Vec<u32> = Vec::new();
    let _ = built.try_reserve(64);
    let mut overflow = false;
    let found = each_file(|name, size| {
        if let Some(st) = stem(name, ".psb") {
            if size > MARK_LEN {
                if built.len() >= REMOTE_PSB_MAX {
                    overflow = true;
                    return false;
                }
                built.push(h(st));
            }
        }
        true
    });
    if !found || built.is_empty() {
        return (false, None);
    }
    built.sort_unstable();
    // 2. The smallest stems after `after` that have one (one more than is
    // opened: there are more).
    let mut cands: Vec<String> = Vec::new();
    let mut beyond = false;
    each_file(|name, _| {
        let Some(st) = stem(name, ".psi").filter(|s| formula_stem_ok(s)) else {
            return true;
        };
        if after.is_some_and(|a| st <= a) || built.binary_search(&h(st)).is_err() {
            return true;
        }
        if cands.len() == REMOTE_OPENS {
            // Keep the smallest: drop the largest if this one is smaller.
            let (i, max) = cands.iter().enumerate().max_by(|a, b| a.1.cmp(b.1)).map(|(i, m)| (i, m.clone())).unwrap_or_default();
            beyond = true;
            if st < max.as_str() {
                cands[i] = st.to_string();
            }
        } else {
            cands.push(st.to_string());
        }
        true
    });
    cands.sort_unstable();
    let passes = t0.elapsed();
    // 3. Opened in order.
    let (mut opened, mut longest) = (0u32, Duration::ZERO);
    let mut next = None;
    let mut cut = beyond || overflow;
    for st in &cands {
        if out.full() {
            cut = true;
            break;
        }
        if crate::cache_builder::transfer_in_flight() {
            cut = true;
            break;
        }
        let t = Instant::now();
        let hd = head(&format!("{}/formulas/{st}.psb", config::SD_MOUNT), 6 + 255);
        longest = longest.max(t.elapsed());
        opened += 1;
        next = Some(st.clone());
        // Not ready to play: compiled for another player, or not a
        // compiled Formula.
        if hd.len() < 6 || &hd[..3] != b"PSB" || hd[3] != psi::psb::ABI {
            continue;
        }
        let title = opendmd_core::synth::compiled_name(&hd).unwrap_or_else(|| opendmd_core::synth::stem_title(st));
        if !out.card(st, &title) {
            // (This one was not listed: the next page starts before it.)
            next = cands.iter().take_while(|c| *c < st).last().cloned().or_else(|| after.map(str::to_string));
            cut = true;
            break;
        }
        std::thread::yield_now();
    }
    // A page that stopped before looking at anything starts where it was.
    if cut && next.is_none() {
        next = after.map(str::to_string);
    }
    log::info!(
        "connect: formulas page: {} compiled noted, {} candidates, {opened} opened (the longest {} ms), in {} ms ({} ms the two passes){}",
        built.len(),
        cands.len(),
        longest.as_millis(),
        t0.elapsed().as_millis(),
        passes.as_millis(),
        if cut { ", more" } else { "" }
    );
    (cut, next)
}

/// One `.psi` and its `.psb`'s state.
enum State {
    Current,
    /// A known non-compile: an empty `.psb` not older than its source, or
    /// this module's mark for the source as it is.
    Failed,
    /// This module's note that the source's compile took too long
    /// ([`MARK_SLOW`]): not compiled again until it changes (the web app
    /// prepares it).
    Slow,
    Stale(&'static str),
}

/// The first `n` bytes of `path` (a header).
fn head(path: &str, n: usize) -> Vec<u8> {
    let mut b = vec![0u8; n];
    let got = fs::File::open(path).and_then(|mut f| f.read(&mut b)).unwrap_or(0);
    b.truncate(got);
    b
}

/// The mark for `psi` (as listed).
fn mark_bytes(psi: &Entry) -> [u8; MARK_LEN as usize] {
    let mut m = [0u8; MARK_LEN as usize];
    m[..4].copy_from_slice(MARK);
    m[4..8].copy_from_slice(&psi.size.to_le_bytes());
    m[8..12].copy_from_slice(&psi.stamp.to_le_bytes());
    m
}

/// `psb`'s state against `psi`. `check_abi`: the format may have changed
/// since the last full check (read the header).
fn state(psb: Option<&Entry>, psb_path: &str, psi: &Entry, check_abi: bool) -> State {
    let Some(b) = psb else {
        return State::Stale("not prepared");
    };
    // A mark first: its own date is the clock's (1980 with none).
    if b.size == MARK_LEN + 1 {
        let h = head(psb_path, MARK_LEN as usize + 1);
        if h.len() == MARK_LEN as usize + 1 && &h[..4] == MARK && h[12] == MARK_SLOW {
            return if h[..12] == mark_bytes(psi)[..] { State::Slow } else { State::Stale("its source changed") };
        }
    }
    if b.size == MARK_LEN {
        let h = head(psb_path, MARK_LEN as usize);
        if h.len() == MARK_LEN as usize && &h[..4] == MARK {
            return if h[..] == mark_bytes(psi)[..] { State::Failed } else { State::Stale("its source changed") };
        }
    }
    if b.stamp < psi.stamp {
        return State::Stale("older than its source");
    }
    if b.size == 0 {
        return State::Failed;
    }
    if !check_abi {
        return State::Current;
    }
    let h = head(psb_path, 4);
    if h.len() < 4 || &h[..3] != b"PSB" {
        State::Stale("not a compiled Formula")
    } else if h[3] != psi::psb::ABI {
        State::Stale("prepared for another version")
    } else {
        State::Current
    }
}

/// [`compile_guard`]'s reserve (B), deadline (ms since boot) and whether it
/// stopped a compile for time.
static GUARD_RESERVE: AtomicU32 = AtomicU32::new(0);
static GUARD_UNTIL_MS: AtomicU32 = AtomicU32::new(0);
static GUARD_TIMED_OUT: AtomicBool = AtomicBool::new(false);

/// The compiler's check (`psi::set_guard`): before a block of `bytes`, the
/// heap keeps [`GUARD_RESERVE`] free and has the block; at a parser level
/// (0), the compile's deadline has not passed. A false stops the compile as
/// short of memory, so nothing else meets an empty heap (an infallible
/// allocation would abort the board, its mark then read as "does not
/// compile").
fn compile_guard(bytes: usize) -> bool {
    if bytes == 0 {
        let late = now_ms().wrapping_sub(GUARD_UNTIL_MS.load(Relaxed)) < u32::MAX / 2;
        if late {
            GUARD_TIMED_OUT.store(true, Relaxed);
        }
        return !late;
    }
    let free = crate::state::free_heap() as usize;
    free >= bytes + GUARD_RESERVE.load(Relaxed) as usize && crate::state::largest_free_block() >= bytes + 64
}

/// Milliseconds from now to `t` (0 if past).
fn ms_until(t: Instant) -> u32 {
    t.saturating_duration_since(Instant::now()).as_millis().min(u128::from(u32::MAX / 4)) as u32
}

/// A source file's length and FNV-1a 64 of its bytes (`"<len> <hash>"`),
/// read in pieces; `None` if it can't be read.
#[optimize(size)]
fn source_sum(path: &str) -> Option<String> {
    let mut f = fs::File::open(path).ok()?;
    let (mut h, mut n) = (0xcbf2_9ce4_8422_2325u64, 0u64);
    let mut b = [0u8; 256];
    loop {
        let got = f.read(&mut b).ok()?;
        if got == 0 {
            break;
        }
        for &x in &b[..got] {
            h = (h ^ u64::from(x)).wrapping_mul(0x0100_0000_01b3);
        }
        n += got as u64;
    }
    Some(format!("{n} {h:016x}"))
}

/// The `.abi<N>` folders in `card_dir` (their N).
#[optimize(size)]
fn abi_dirs(card_dir: &str) -> Vec<u8> {
    use esp_idf_sys as sys;
    let mut out = Vec::new();
    let Ok(path) = std::ffi::CString::new(format!("0:{card_dir}")) else { return out };
    // SAFETY: plain data FatFs fills, the directory closed before return.
    unsafe {
        let mut d: sys::FF_DIR = std::mem::zeroed();
        if sys::f_opendir(&mut d, path.as_ptr()) != sys::FRESULT_FR_OK {
            return out;
        }
        let mut fi: sys::FILINFO = std::mem::zeroed();
        while sys::f_readdir(&mut d, &mut fi) == sys::FRESULT_FR_OK && fi.fname[0] != 0 {
            if fi.fattrib as u32 & sys::AM_DIR != 0 {
                let name = std::ffi::CStr::from_ptr(fi.fname.as_ptr()).to_str().unwrap_or("");
                if let Some(n) = name.strip_prefix(".abi").and_then(|n| n.parse::<u8>().ok()) {
                    out.push(n);
                }
            }
        }
        sys::f_closedir(&mut d);
    }
    out
}

/// `base`'s kept files in the folder `d` gone.
fn drop_kept_in(d: &str, base: &str) {
    let _ = fs::remove_file(format!("{d}/{base}.psb"));
    let _ = fs::remove_file(format!("{d}/{base}.src"));
}

/// Before an HTTP write, delete or move of `fs_path` (`http`): another
/// version's `.psb` about to be written over is kept aside first (as a
/// compile does); a source written, deleted or moved, or a `.psb` deleted
/// or moved, takes its kept copies with it (they are for the text that was).
#[optimize(size)]
pub fn before_http_change(fs_path: &str, write: bool) {
    let Some((dir, name)) = fs_path.rsplit_once('/') else { return };
    if formula_key(fs_path).is_none() || !dir.ends_with("/formulas") {
        return;
    }
    if let (Some(base), true) = (stem(name, ".psb"), write) {
        keep_old(dir, fs_path, base);
        return;
    }
    let Some(base) = stem(name, ".psi").or_else(|| stem(name, ".psb")) else { return };
    // A source written anew: a live `.psb` of another format is for the
    // text that was (the editor writes the source, then its `.psb`): gone,
    // not kept (its kept copy would be bound to the new text).
    if write && stem(name, ".psi").is_some() {
        let psb = format!("{dir}/{base}.psb");
        let h = head(&psb, 4);
        if h.len() == 4 && &h[..3] == b"PSB" && h[3] != 0 && h[3] != psi::psb::ABI {
            let _ = fs::remove_file(&psb);
        }
    }
    let card_dir = dir.strip_prefix(config::SD_MOUNT).unwrap_or(dir);
    for n in abi_dirs(card_dir) {
        drop_kept_in(&abi_dir(dir, n), base);
    }
}

/// The folder a version's compiled files are kept in: `/formulas/.abi<N>`
/// (a dot folder: no listing, count or playlist sees it).
fn abi_dir(dir: &str, abi: u8) -> String {
    format!("{dir}/.abi{abi}")
}

/// Before another version's `.psb` is first overwritten: moved (one
/// rename, its date kept) to its version's folder, so a return to that
/// version finds it ([`restore`]). A mark, this version's or none: left.
#[optimize(size)]
fn keep_old(dir: &str, psb_path: &str, base: &str) {
    let h = head(psb_path, 4);
    if h.len() < 4 || &h[..3] != b"PSB" || h[3] == 0 || h[3] == psi::psb::ABI {
        return;
    }
    let d = abi_dir(dir, h[3]);
    let _ = fs::create_dir(&d);
    let to = format!("{d}/{base}.psb");
    let _ = fs::remove_file(&to);
    // (Bound to its source by content: put back only beside the same text.)
    let Some(sum) = source_sum(&format!("{dir}/{base}.psi")) else { return };
    if fs::write(format!("{d}/{base}.src"), sum.as_bytes()).is_err() {
        return;
    }
    match fs::rename(psb_path, &to) {
        Ok(()) => log::info!("formulas: /formulas/{base}.psb (format {}) kept in .abi{}/", h[3], h[3]),
        Err(e) => log::warn!("formulas: /formulas/{base}.psb not kept ({e})"),
    }
}

/// This version's `.psb` kept from before (`/formulas/.abi<ABI>/<base>.psb`)
/// put back, the one in its place kept aside first (its own version's
/// folder). False: not put back (compiled instead).
#[optimize(size)]
fn restore(dir: &str, base: &str, k: u32) -> bool {
    let Some(_writing) = claim(k) else { return false };
    let from = format!("{}/{base}.psb", abi_dir(dir, psi::psb::ABI));
    let h = head(&from, 4);
    if h.len() < 4 || &h[..3] != b"PSB" || h[3] != psi::psb::ABI {
        return false;
    }
    // The source it was compiled from, by content (a clock-less panel's
    // dates, or a copy's, say nothing): another text is compiled instead.
    let kept = fs::read_to_string(format!("{}/{base}.src", abi_dir(dir, psi::psb::ABI))).unwrap_or_default();
    if kept.is_empty() || source_sum(&format!("{dir}/{base}.psi")).as_deref() != Some(kept.as_str()) {
        log::info!("formulas: /formulas/{base}.psb kept in .abi{}/ is for another text of its source: compiled instead", psi::psb::ABI);
        drop_kept_in(&abi_dir(dir, psi::psb::ABI), base);
        return false;
    }
    let to = format!("{dir}/{base}.psb");
    keep_old(dir, &to, base);
    let _ = fs::remove_file(&to);
    match fs::rename(&from, &to) {
        Ok(()) => {
            let _ = fs::remove_file(format!("{}/{base}.src", abi_dir(dir, psi::psb::ABI)));
            log::info!("formulas: /formulas/{base}.psb put back from .abi{}/", psi::psb::ABI);
            true
        }
        Err(e) => {
            log::warn!("formulas: /formulas/{base}.psb not put back ({e})");
            false
        }
    }
}

/// A `.psb` just written over HTTP (`path`, filesystem): given its `.psi`'s
/// date when that is newer, so it counts as current (a panel with no clock
/// dates what it writes with the firmware's default date, older than a
/// source copied from a computer). Anything else is left alone.
#[optimize(size)]
pub fn date_as_source(path: &str) {
    use esp_idf_sys as sys;
    let Some(base) = stem(path, ".psb") else { return };
    if formula_key(path).is_none() {
        return;
    }
    let src = format!("{base}.psi");
    let info = |p: &str| -> Option<sys::FILINFO> {
        let card = p.strip_prefix(config::SD_MOUNT).unwrap_or(p);
        let c = std::ffi::CString::new(format!("0:{card}")).ok()?;
        // SAFETY: a zeroed FILINFO FatFs fills; a NUL-terminated path.
        unsafe {
            let mut fi: sys::FILINFO = std::mem::zeroed();
            (sys::f_stat(c.as_ptr(), &mut fi) == sys::FRESULT_FR_OK).then_some(fi)
        }
    };
    // (A new `.psb` from the web app: whatever the panel noted as refused
    // for this Formula is not this file.)
    if let Some(k) = formula_key(path) {
        forget_refused(k);
    }
    let (Some(s), Some(b)) = (info(&src), info(path)) else { return };
    let when = |fi: &sys::FILINFO| (u32::from(fi.fdate) << 16) | u32::from(fi.ftime);
    if when(&s) > when(&b) {
        stamp(path, &Entry { name: String::new(), size: 0, stamp: when(&s), fdate: s.fdate, ftime: s.ftime });
    }
}

/// Give `path` (filesystem) `psi`'s FAT date: the `.psb` as new as its source.
fn stamp(path: &str, psi: &Entry) {
    use esp_idf_sys as sys;
    let card = path.strip_prefix(config::SD_MOUNT).unwrap_or(path);
    let Ok(c) = std::ffi::CString::new(format!("0:{card}")) else {
        return;
    };
    // SAFETY: a zeroed FILINFO with the date fields set; a NUL-terminated path.
    let r = unsafe {
        let mut fi: sys::FILINFO = std::mem::zeroed();
        fi.fdate = psi.fdate;
        fi.ftime = psi.ftime;
        sys::f_utime(c.as_ptr(), &fi)
    };
    if r != sys::FRESULT_FR_OK {
        log::warn!("formulas: could not date {path} (FatFs {r}): it is prepared again at the next start");
    }
}

/// The source, or why not (too long, unreadable; empty: no block for it).
#[optimize(size)]
fn read_source(path: &str) -> Result<String, String> {
    let mut f = fs::File::open(path).map_err(|e| format!("could not be read: {e}"))?;
    // (Its size reserved at once: grown by doubling, a 17 KB source took a
    // 32 KB block, the old and the new at once on the way.)
    let size = f.metadata().map_or(0, |m| m.len() as usize).min(psi::MAX_SOURCE + 1);
    let mut b = Vec::new();
    if b.try_reserve_exact(size).is_err() {
        return Err(String::new());
    }
    let mut chunk = [0u8; 256];
    let mut since_yield = 0;
    loop {
        let n = f.read(&mut chunk).map_err(|e| format!("could not be read: {e}"))?;
        if n == 0 {
            break;
        }
        b.extend_from_slice(&chunk[..n]);
        if b.len() > psi::MAX_SOURCE {
            return Err(format!("is longer than {} KB", psi::MAX_SOURCE / 1024));
        }
        since_yield += n;
        if since_yield >= CHUNK {
            since_yield = 0;
            std::thread::yield_now();
        }
    }
    String::from_utf8(b).map_err(|_| "is not UTF-8 text".to_string())
}

/// The heap a compile of `src` needs, and whether it is there now
/// (`Err`: free, needed, largest block).
#[optimize(size)]
fn fits(src: &str, stack_size: usize) -> Result<(), (u32, usize, usize)> {
    // What the compile takes: its task's stack (one block, with the task's
    // own block), `psi::compile_heap_estimate` of the source (its whole
    // peak, the player's program included), a look program when the
    // Formula has a `look` line, and its largest single block (the token
    // list, the node list or a program: `psi::compile_largest_block`) in a
    // free block of its own beside the stack's, or in the same one if that
    // holds both; then `RESERVE` left for everyone else (the network's
    // transients and the player's yield lines; see there).
    use crate::state::free_heap;
    let tokens = psi::source_tokens(src);
    let look_line = src.lines().any(|l| {
        let l = l.trim_start();
        l == "look" || l.starts_with("look ") || l.starts_with("look\t")
    });
    let look = if look_line { std::mem::size_of::<psi::Program>() } else { 0 };
    // (At boot, before the card is handed over and the network starts,
    // nothing else is running to need the full reserve.)
    let booting = BOOTING.load(Relaxed);
    let reserve = if booting { BOOT_RESERVE } else { RESERVE };
    let big = psi::compile_largest_block(tokens) + 64;
    // (At boot the estimate is taken at most twice the largest block: it is
    // a ceiling, ~15-30% over for the long Formulas (Road v2: 132 KB
    // estimated, ~103 KB at its peak), and the compile's lists grow
    // fallibly, so a peak past what is free stops it as short of memory.)
    let heap = psi::compile_heap_for_tokens(tokens);
    let heap = if booting { heap.min(2 * big) } else { heap };
    let need = stack_size + 512 + heap + look + reserve;
    let stack = stack_size + 512;
    let free = free_heap();
    if (free as usize) < need {
        return Err((free, need, crate::state::largest_free_block()));
    }
    let (b1, b2) = two_largest_blocks();
    let blocks = b1 >= stack + big || (b1 >= stack.max(big) && b2 >= stack.min(big));
    if free as usize >= need && blocks {
        Ok(())
    } else {
        Err((free, need, b1))
    }
}

/// The two largest free blocks of the heap `malloc` takes (one walk of
/// it, its lock held for the walk: a few ms at most, once a compile).
#[optimize(size)]
fn two_largest_blocks() -> (usize, usize) {
    use esp_idf_sys as sys;
    unsafe extern "C" fn each(_h: sys::walker_heap_into_t, b: sys::walker_block_info_t, user: *mut core::ffi::c_void) -> bool {
        // SAFETY: `user` is the caller's pair, alive for the walk.
        let top = unsafe { &mut *(user as *mut (usize, usize)) };
        if !b.used {
            if b.size > top.0 {
                *top = (b.size, top.0);
            } else if b.size > top.1 {
                top.1 = b.size;
            }
        }
        true
    }
    let mut top = (0usize, 0usize);
    #[cfg(not(esp32s3))]
    let caps = sys::MALLOC_CAP_8BIT;
    #[cfg(esp32s3)]
    let caps = sys::MALLOC_CAP_INTERNAL | sys::MALLOC_CAP_8BIT;
    // SAFETY: the callback only reads its arguments and writes `top`.
    unsafe { sys::heap_caps_walk(caps, Some(each), &mut top as *mut (usize, usize) as *mut core::ffi::c_void) };
    top
}

/// The `.psb` being written now (an FNV-1a hash of its stem's card path,
/// lower case; 0: none): `PUT`/`DELETE`/a move in `/api/files` on the
/// same Formula waits for it (`http::release_for_write`). With
/// `cache_builder::busy()`'s count (which every such handler holds first)
/// it is a Dekker pair, both `SeqCst`: one side always sees the other.
static WRITING: AtomicU32 = AtomicU32::new(0);
/// When the panel last missed a frame (ms since boot, 0: never).
static LATE_AT: AtomicU32 = AtomicU32::new(0);
/// Compiled files the player refused, waiting for [`tick`] to note them
/// on the card (hashes as [`WRITING`]'s).
static REDO: [AtomicU32; 4] = [const { AtomicU32::new(0) }; 4];
/// The card's list of them ([`REDO_FILE`]): its appends ([`tick`]) and a
/// pass's update of it, one at a time.
static REDO_LOCK: Mutex<()> = Mutex::new(());

fn now_ms() -> u32 {
    // SAFETY: reads the system timer. Never 0.
    (unsafe { esp_idf_sys::esp_timer_get_time() } / 1000).max(1) as u32
}

/// FNV-1a over `card` (a Formula's card path without its extension), lower
/// case; never 0.
fn key(card: &str) -> u32 {
    let mut h: u32 = 0x811c_9dc5;
    for b in card.bytes() {
        h = (h ^ u32::from(b.to_ascii_lowercase())).wrapping_mul(0x0100_0193);
    }
    h.max(1)
}

/// A filesystem or card path in `/formulas`, without its extension, as
/// [`key`] takes it.
fn formula_key(path: &str) -> Option<u32> {
    let card = path.strip_prefix(config::SD_MOUNT).unwrap_or(path);
    if !card.get(..10).is_some_and(|p| p.eq_ignore_ascii_case("/formulas/")) {
        return None;
    }
    let stem = card.rsplit_once('.').map_or(card, |(a, _)| a);
    Some(key(stem))
}

/// The display loop missed a frame (`main`): compiles wait a moment.
pub fn note_late() {
    LATE_AT.store(now_ms(), Relaxed);
}

/// `http::release_for_write`: wait (up to 1 s) while this module writes
/// the Formula `fs_path` names (or, for `/formulas` itself or above, any).
/// False: still writing.
pub fn wait_not_writing(fs_path: &str) -> bool {
    let card = fs_path.strip_prefix(config::SD_MOUNT).unwrap_or(fs_path).trim_end_matches('/');
    // (An 8.3 alias under `/formulas` (`NEON-C~1.PSI`) may name any
    // Formula: it waits on every write, as the folder itself does.)
    let alias = card.get(..10).is_some_and(|p| p.eq_ignore_ascii_case("/formulas/")) && !opendmd_core::fatread::is_canonical(card);
    let any = card.is_empty() || card.eq_ignore_ascii_case("/formulas") || alias;
    let mine = if any { None } else { formula_key(card) };
    if !any && mine.is_none() {
        return true;
    }
    // (Counted again soon: `recount`.)
    CHANGED_AT.store(now_ms(), Relaxed);
    for _ in 0..50 {
        let w = WRITING.load(SeqCst);
        if w == 0 || mine.is_some_and(|k| k != w) {
            return true;
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    false
}

/// The engine refused a card Formula's compiled file (`engine::
/// set_formula_refused`, the playing task): noted for [`tick`]. No heap,
/// no lock.
pub fn refused(path: &str) {
    let Some((file, _)) = opendmd_core::synth::formula_file(path) else {
        return;
    };
    let Some(k) = formula_key(file) else {
        return;
    };
    for slot in &REDO {
        match slot.compare_exchange(0, k, Relaxed, Relaxed) {
            Ok(_) => return,
            Err(v) if v == k => return,
            Err(_) => {}
        }
    }
}

/// The network worker's turn (CPU0): a retry of the compiles the heap
/// could not hold, when due ([`retry_tick`]: one compile a tick); and
/// refused compiled files noted on the card, so the next start prepares
/// them again (a cut write, another version's copy). Nothing to do almost
/// always.
#[optimize(size)]
pub fn tick() {
    retry_tick();
    recount();
    if REDO.iter().all(|s| s.load(Relaxed) == 0) || !crate::CARD_READY.load(Relaxed) {
        return;
    }
    // A snapshot per slot: each cleared below only if it still holds what
    // was written (one noted meanwhile stays).
    let snap: [u32; 4] = core::array::from_fn(|i| REDO[i].load(Relaxed));
    let path = format!("{}/formulas/{REDO_FILE}", config::SD_MOUNT);
    // Only keys not noted yet (a Formula left unprepared with its old `.psb`
    // is refused at every play: noted once), and the file kept to
    // [`REDO_MAX`] keys.
    let written = {
        let _g = REDO_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        let had = redo_keys(&path);
        let mut line = String::new();
        let mut n = had.len();
        for &k in snap.iter().filter(|&&k| k != 0) {
            if had.contains(&k) || line.contains(&format!("{k:08x}")) || n >= REDO_MAX {
                continue;
            }
            line.push_str(&format!("{k:08x}\n"));
            n += 1;
        }
        if line.is_empty() {
            Ok(false)
        } else {
            fs::OpenOptions::new().create(true).append(true).open(&path).and_then(|mut f| {
                use std::io::Write;
                f.write_all(line.as_bytes()).map(|_| true)
            })
        }
    };
    match written {
        Ok(new) => {
            for (slot, &k) in REDO.iter().zip(snap.iter()) {
                if k != 0 {
                    let _ = slot.compare_exchange(k, 0, Relaxed, Relaxed);
                }
            }
            if new {
                log::info!("formulas: a compiled file the panel refused is prepared again at the next start");
            }
        }
        // Kept for the next tick.
        Err(e) => log::warn!("formulas: noting a refused compiled file on the card failed ({e}); tried again"),
    }
}

/// How a pass goes about it.
#[derive(Clone, Copy)]
struct Opts {
    /// Wait for a busy card (the boot task's pass), or stop at once (a
    /// retry on the network worker).
    wait: bool,
    /// Compiles at most (a retry: one a tick).
    compiles: u32,
    /// Test images (`emu-census`) with WiFi off: this many sources taken as
    /// short of memory at the first pass, so the lane sees a retry.
    #[cfg_attr(not(feature = "emu-census"), allow(dead_code))]
    force_short: u32,
    /// No compile starts after this (the boot's pass, before the network
    /// starts: the rest is queued for the retries and the web app).
    until: Option<Instant>,
}

/// Whether a pass ran a compile (prepared, or not after all), and the
/// Formulas short of memory even after their compile ran: the retries skip
/// them (they would take every retry's one compile), the next start tries.
#[derive(Default)]
struct Left {
    compiled: bool,
    heavy: Vec<u32>,
    /// Compiled, but the card would not take the `.psb`: the retries skip
    /// them too (counted as such), the next start tries.
    unwritten: Vec<u32>,
}

/// Prepare the card's Formulas at boot (the boot task, CPU0, before the
/// card is handed over and the network starts, for [`BOOT_BUDGET`] at
/// most): a pass; the compiles the heap could not hold, or a busy
/// card put off, are tried again by the network worker ([`tick`], see
/// [`RETRY_OFFLINE`]: a finite number of tries, one compile each). `settings`
/// for a look that names one ([`crate::formula_look::file_changed`]) and the
/// network setting.
#[optimize(size)] // (CPU0, after the handover: no frame runs it)
#[inline(never)]
pub fn prepare_at_boot(settings: &Arc<Mutex<crate::nvs_config::Settings>>) -> Counts {
    BOOTING.store(true, Relaxed);
    let c = prepare_after_handover(settings);
    BOOTING.store(false, Relaxed);
    PREPARING.store(false, Relaxed);
    c
}

/// The boot's pass is compiling (the status card says so: `show`).
static PREPARING: AtomicBool = AtomicBool::new(false);

/// Whether the boot's pass is compiling now.
pub fn preparing() -> bool {
    PREPARING.load(Relaxed)
}

/// [`prepare_at_boot`]'s pass, and a card mounted later's (the network up:
/// the full reserve).
#[optimize(size)]
#[inline(never)]
pub fn prepare_after_handover(settings: &Arc<Mutex<crate::nvs_config::Settings>>) -> Counts {
    let t0 = Instant::now();
    let n = CRASHES.load(Relaxed);
    if n >= config::CARD_COMPILE_CRASHES_OFF {
        log::warn!("formulas: {n} starts in a row crashed while the card's Formulas were prepared: not prepared this start (until a power-on or an update)");
        // (GIFs' own Formulas are still found: a listing, no compile.)
        gif_pass(settings, None);
        return Counts::default();
    }
    let _ = SETTINGS.set(settings.clone());
    let online = settings.lock().map(|s| s.network).unwrap_or(true);
    let (wait, tries) = if online { RETRY_ONLINE } else { RETRY_OFFLINE };
    let opts = Opts {
        wait: true,
        compiles: u32::MAX,
        force_short: if cfg!(feature = "emu-census") && !online { 1 } else { 0 },
        until: Some(t0 + boot_budget()),
    };
    let mut shorts = Vec::new();
    // One guard over both passes (the list's and GIFs' own): a crash in
    // either counts against the next start, and the count is cleared once,
    // after both.
    let (c, left) = guarded(|| {
        let r = pass_in("/formulas", settings, &mut shorts, opts, &[], &[]);
        publish(r.0);
        // GIFs' own Formulas: found, and compiled in what is left of the time.
        gif_pass(settings, Some(opts));
        r
    });
    if c.short as usize + c.queued as usize > left.heavy.len() && tries > 0 && !WRITES_STOPPED.load(Relaxed) {
        // The retries are the network worker's ([`tick`]): the boot task
        // ends now and its stack goes back to the heap.
        *RETRY.lock().unwrap_or_else(|p| p.into_inner()) = Some(Retry {
            settings: settings.clone(),
            counts: c,
            shorts,
            wait,
            left: tries,
            next: Instant::now() + wait,
            t0,
            heavy: left.heavy,
            unwritten: left.unwritten,
        });
        return c;
    }
    finish(c, &shorts, t0);
    c
}

/// The card's Formulas counted again after a change over HTTP (the network
/// worker's [`tick`], [`RECOUNT_AFTER`] after the last one; a retry under
/// way gives way, and goes on after with its tries left): a pass that compiles at most one
/// (when the heap holds it), its counts published, and retries for what is
/// left, as after the boot's pass.
#[optimize(size)]
#[inline(never)]
fn recount() {
    let at = CHANGED_AT.load(Relaxed);
    if at == 0 || now_ms().wrapping_sub(at) < RECOUNT_AFTER || !crate::CARD_READY.load(Relaxed) {
        return;
    }
    let Some(settings) = SETTINGS.get() else { return };
    if !give_way(false) {
        return;
    }
    // (Cleared first: a change during the pass counts again after it.)
    if CHANGED_AT.compare_exchange(at, 0, Relaxed, Relaxed).is_err() {
        return;
    }
    // A retry under way gives way to this count (the web app may have
    // prepared what it waits for), which starts one again for what is left.
    let tries_left = RETRY.lock().unwrap_or_else(|p| p.into_inner()).take().map(|r| r.left);
    let t0 = Instant::now();
    let mut shorts = Vec::new();
    // (Counting only: a compile here could take the source whose `.psb`
    // the web app is about to write, or the claim a remote add needs; the
    // retries compile.)
    let opts = Opts { wait: false, compiles: 0, force_short: 0, until: None };
    let (mut c, left) = pass(settings, &mut shorts, opts, &[], &[]);
    // (This start's prepared stay counted as such, as far as they still are.)
    if let Some(was) = *LAST.lock().unwrap_or_else(|p| p.into_inner()) {
        let kept = was.prepared.min(c.current);
        c.prepared += kept;
        c.current -= kept;
        c.heap_low = low(c.heap_low, was.heap_low);
        c.stack_left = low(c.stack_left, was.stack_left);
    }
    publish(c);
    log::info!(
        "formulas: counted again after a change on the card: {} on the card, {} ready, {} need preparing",
        c.sources,
        c.current + c.prepared,
        c.short + c.queued + c.write_failed
    );
    let online = settings.lock().map(|s| s.network).unwrap_or(true);
    let (wait, tries) = if online { RETRY_ONLINE } else { RETRY_OFFLINE };
    // (A retry that was under way goes on with the tries it had left.)
    let tries = tries_left.unwrap_or(tries);
    if c.short as usize + c.queued as usize > left.heavy.len() && tries > 0 && !WRITES_STOPPED.load(Relaxed) {
        *RETRY.lock().unwrap_or_else(|p| p.into_inner()) = Some(Retry {
            settings: settings.clone(),
            counts: c,
            shorts,
            wait,
            left: tries,
            next: Instant::now() + wait,
            t0,
            heavy: left.heavy,
            unwritten: left.unwritten,
        });
    }
}

/// Right after a retry compiled one, the next comes this soon (it still
/// spends a try: the number of retries is finite whatever the card does).
const AFTER_COMPILE: Duration = Duration::from_secs(2);

/// Compiles still to be tried again (the network worker's [`tick`]).
struct Retry {
    settings: Arc<Mutex<crate::nvs_config::Settings>>,
    counts: Counts,
    shorts: Vec<String>,
    wait: Duration,
    left: u32,
    next: Instant,
    t0: Instant,
    /// Short of memory after their compile ran: skipped by the retries.
    heavy: Vec<u32>,
    /// Their `.psb` write failed: skipped by the retries.
    unwritten: Vec<u32>,
}
static RETRY: Mutex<Option<Retry>> = Mutex::new(None);

/// One retry when due. Each spends a try. A busy card (or a late frame)
/// is seen before any card I/O, and the heap's room before the listing;
/// then at most one compile, so the network worker goes on with its loop.
#[optimize(size)]
#[inline(never)]
fn retry_tick() {
    let mut g = RETRY.lock().unwrap_or_else(|p| p.into_inner());
    let Some(r) = g.as_mut() else { return };
    // (A write failed since: the rest is the next start's.)
    if WRITES_STOPPED.load(Relaxed) {
        if let Some(r) = g.take() {
            finish(r.counts, &r.shorts, r.t0);
        }
        return;
    }
    if Instant::now() < r.next {
        return;
    }
    r.left = r.left.saturating_sub(1);
    r.next = Instant::now() + r.wait;
    let room = r.counts.queued > 0 || r.counts.min_need == 0 || crate::state::free_heap() >= r.counts.min_need;
    if room && give_way(false) {
        let mut shorts = Vec::new();
        let opts = Opts { wait: false, compiles: 1, force_short: 0, until: None };
        let (again, left) = pass(&r.settings, &mut shorts, opts, &r.heavy, &r.unwritten);
        r.heavy.extend(left.heavy.iter().copied());
        r.unwritten.extend(left.unwritten.iter().copied());
        let c = r.counts;
        // The later pass counts the earlier passes' compiles as ready:
        // they are this start's prepared, not its ready.
        r.counts = Counts {
            heap_low: low(c.heap_low, again.heap_low),
            stack_left: low(c.stack_left, again.stack_left),
            prepared: c.prepared + again.prepared,
            current: again.current.saturating_sub(c.prepared),
            min_need: if again.min_need == 0 { c.min_need } else { again.min_need },
            ..again
        };
        r.shorts = shorts;
        publish(r.counts);
        if left.compiled {
            // SAFETY: a read of the calling task's own high-water mark.
            let unused = unsafe { esp_idf_sys::uxTaskGetStackHighWaterMark(core::ptr::null_mut()) };
            log::info!("formulas: a retry compiled on the network worker ({unused} B of its stack unused at its deepest)");
            r.next = Instant::now() + AFTER_COMPILE;
        }
    }
    if (r.counts.short + r.counts.queued) as usize <= r.heavy.len() || r.left == 0 {
        if let Some(r) = g.take() {
            finish(r.counts, &r.shorts, r.t0);
        }
    }
}

/// The pass's end: the ones left short (once) and the summary.
fn finish(c: Counts, shorts: &[String], t0: Instant) {
    if !shorts.is_empty() {
        log::warn!(
            "formulas: short of memory for {} (the least needs {} B free; {} B free): prepared at the next start",
            shorts.join(", "),
            c.min_need,
            crate::state::free_heap()
        );
    }
    if c.sources > 0 {
        log::info!(
            "formulas: {} on the card: {} ready, {} prepared now, {} do not compile, {} short of memory, {} not tried yet, {} card writes failed, in {} ms",
            c.sources,
            c.current,
            c.prepared,
            c.failed,
            c.short,
            c.queued,
            c.write_failed,
            t0.elapsed().as_millis()
        );
    }
}

fn publish(c: Counts) {
    *LAST.lock().unwrap_or_else(|p| p.into_inner()) = Some(c);
}

/// The least of two figures, 0 meaning none.
fn low(a: u32, b: u32) -> u32 {
    match (a, b) {
        (0, x) | (x, 0) => x,
        (a, b) => a.min(b),
    }
}

/// `name`'s stem if it ends in `ext` (any case), on a char boundary.
fn stem<'a>(name: &'a str, ext: &str) -> Option<&'a str> {
    let at = name.len().checked_sub(ext.len())?;
    (at > 0 && name.get(at..).is_some_and(|e| e.eq_ignore_ascii_case(ext))).then(|| &name[..at])
}

/// Write `bytes` as `path` (created or truncated: one lookup), in
/// [`CHUNK`]s with the CPU yielded between them. (Truncated first: a cut
/// write leaves a short file, refused where it plays and so prepared again
/// at the next start, `tick`; accepted rather than a temporary file and a
/// rename, which cost a directory scan each.)
fn put(path: &str, bytes: &[u8]) -> bool {
    use std::io::Write;
    let r = fs::File::create(path).and_then(|mut f| {
        for c in bytes.chunks(CHUNK) {
            f.write_all(c)?;
            std::thread::yield_now();
        }
        Ok(())
    });
    match r {
        Ok(()) => {
            // (The FAT index's record of it: it keeps `/gifs` and `/cache`
            // only, so nothing for a Formula today.)
            crate::fatidx::note_written(path);
            true
        }
        Err(e) => {
            log::warn!("formulas: writing {path} failed ({e}); not prepared");
            false
        }
    }
}

/// Wait while a file goes to or from the card, or the panel just missed a
/// frame (`wait`: up to two minutes; else not at all). False: still busy.
/// The cache builder is not waited for: a compile holds
/// `cache_builder::busy()` ([`claim`]), and the builder stops for it.
fn give_way(wait: bool) -> bool {
    give_way_until(wait, None)
}

/// [`give_way`], waiting no later than `until`. At boot a late frame is
/// the start-up show's (nothing plays from the card yet): not waited for.
#[optimize(size)]
fn give_way_until(wait: bool, until: Option<Instant>) -> bool {
    for _ in 0..if wait { 1200 } else { 1 } {
        if until.is_some_and(|u| Instant::now() >= u) {
            return false;
        }
        let late = LATE_AT.load(Relaxed);
        let recent_late = !BOOTING.load(Relaxed) && late != 0 && now_ms().wrapping_sub(late) < AFTER_LATE.as_millis() as u32;
        if !crate::cache_builder::transfer_in_flight() && !recent_late {
            if wait {
                std::thread::sleep(Duration::from_millis(20));
            }
            return true;
        }
        if wait {
            std::thread::sleep(Duration::from_millis(100));
        }
    }
    false
}

/// This module writes the Formula `k` now ([`WRITING`], and
/// `cache_builder::busy()` held, so the builder and the read-ahead stand
/// back as for a transfer): unless a file transfer has begun (it goes
/// first). Both released by the guard.
fn claim(k: u32) -> Option<Writing> {
    // (One writer at a time: a remote add's landing may hold the slot.)
    if WRITING.compare_exchange(0, k, SeqCst, SeqCst).is_err() {
        return None;
    }
    if crate::cache_builder::transfer_in_flight() {
        WRITING.store(0, SeqCst);
        return None;
    }
    Some(Writing(crate::cache_builder::busy()))
}

/// A remote add's landing (`connect::fadd`) writes the Formula
/// `/formulas/<stem>` (its `.psb` and `.psi`) now, as a compile does: an
/// HTTP write to it waits (up to 1 s, then 503: `http::release_for_write`)
/// until the guard goes. `None`: an HTTP transfer is on the card now, or the
/// display is compiling (the add is `busy`, tried again). The caller holds
/// no `cache_builder::busy()` of its own when it claims (the guard brings
/// one): HTTP handlers take theirs first and then look, the claim takes the
/// slot first and then looks (a Dekker pair).
#[cfg(feature = "connect-formula-add")]
pub fn claim_formula(stem: &str) -> Option<Writing> {
    claim(key(&format!("/formulas/{stem}")))
}

pub struct Writing(#[allow(dead_code)] crate::cache_builder::Busy);
impl Drop for Writing {
    fn drop(&mut self) {
        WRITING.store(0, SeqCst);
    }
}

/// Formula `k` refused no more (its `.psb` written anew): out of [`REDO`]
/// and the card's list.
#[optimize(size)]
fn forget_refused(k: u32) {
    for slot in &REDO {
        let _ = slot.compare_exchange(k, 0, Relaxed, Relaxed);
    }
    let path = format!("{}/formulas/{REDO_FILE}", config::SD_MOUNT);
    let _g = REDO_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    let all = redo_keys(&path);
    if all.contains(&k) {
        let rest: String = all.iter().filter(|&&x| x != k).map(|x| format!("{x:08x}\n")).collect();
        let _ = if rest.is_empty() { fs::remove_file(&path) } else { fs::write(&path, rest) };
    }
}

/// The card's list of refused compiled files, as keys (its first
/// [`REDO_MAX`] lines at most: a file grown by an older firmware is read no
/// further).
#[optimize(size)]
fn redo_keys(path: &str) -> Vec<u32> {
    let mut text = String::new();
    let _ = fs::File::open(path).and_then(|f| f.take(REDO_MAX as u64 * 9).read_to_string(&mut text));
    let mut keys: Vec<u32> = Vec::new();
    for k in text.lines().filter_map(|l| u32::from_str_radix(l.trim(), 16).ok()) {
        if !keys.contains(&k) {
            keys.push(k);
        }
    }
    keys
}

#[optimize(size)]
#[inline(never)]
fn pass(settings: &Arc<Mutex<crate::nvs_config::Settings>>, shorts: &mut Vec<String>, opts: Opts, skip: &[u32], unwritten: &[u32]) -> (Counts, Left) {
    guarded(|| pass_in("/formulas", settings, shorts, opts, skip, unwritten))
}

/// `f` with the crash guard up: in flight from the listing to the last
/// write, a crash in between counts against the next start ([`boot`]);
/// none outside it. The count is cleared once `f` is through.
fn guarded<R>(f: impl FnOnce() -> R) -> R {
    guard(0).store(GUARD_MAGIC, Relaxed);
    let r = f();
    guard(0).store(0, Relaxed);
    guard(1).store(crashes_word(0), Relaxed);
    r
}

#[optimize(size)]
#[inline(never)]
fn pass_in(card_dir: &str, settings: &Arc<Mutex<crate::nvs_config::Settings>>, shorts: &mut Vec<String>, opts: Opts, skip: &[u32], unwritten: &[u32]) -> (Counts, Left) {
    // (The Formulas list's own folder: its remote adds' leftovers.)
    let top = card_dir == "/formulas";
    let dir = format!("{}{card_dir}", config::SD_MOUNT);
    let entries = list(card_dir);
    let n_sources = entries.iter().filter(|e| stem(&e.name, ".psi").is_some()).count();
    // (In the directory's order: a sort here cost 6 KB of flash.)
    let sources = entries.iter().filter(|e| stem(&e.name, ".psi").is_some()).take(MAX_FILES);
    let abi_path = format!("{dir}/{ABI_FILE}");
    let redo_path = format!("{dir}/{REDO_FILE}");
    let redo: Vec<u32> = if entries.iter().any(|e| e.name == REDO_FILE) {
        let _g = REDO_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        redo_keys(&redo_path)
    } else {
        Vec::new()
    };
    // The refused ones dealt with (prepared, or found not to compile).
    let mut redone: Vec<u32> = Vec::new();
    // The record says this player's format, and the compiled files are the
    // ones it was written over (their names, sizes and dates): only then
    // are their headers not read. (Another firmware's web app may have
    // written them since: going back to 1.1.0-beta.5 and forward again
    // left ABI-3 files under a record of 4, all taken as current.)
    let abi_same = redo.is_empty()
        && entries.iter().any(|e| e.name == ABI_FILE)
        && head(&abi_path, 20) == abi_record(&entries);
    let compiled = |base: &str| {
        entries.iter().find(|e| stem(&e.name, ".psb").is_some_and(|s| s.eq_ignore_ascii_case(base)))
    };
    // Kept versions' folders: this version's and the one before it only
    // (the boot's pass; older ones go).
    if opts.wait {
        for n in abi_dirs(card_dir) {
            if n != psi::psb::ABI && n.wrapping_add(1) != psi::psb::ABI && n != psi::psb::ABI.wrapping_add(1) {
                let d = abi_dir(&dir, n);
                for e in list(&format!("{card_dir}/.abi{n}")) {
                    let _ = fs::remove_file(format!("{d}/{}", e.name));
                }
                let _ = fs::remove_dir(&d);
                log::info!("formulas: /formulas/.abi{n}/ removed (two versions old)");
            }
        }
    }
    // This version's compiled files kept from before (`keep_old`): put back
    // instead of compiled when their source has not changed since (by
    // content: `restore`).
    let kept = list(&format!("{card_dir}/.abi{}", psi::psb::ABI));
    let mut c = Counts::default();
    let mut left = Left::default();
    let mut budget = opts.compiles;
    let mut stopped = false;
    let mut slow = 0u32;
    #[cfg(feature = "emu-census")] // (a test image's only: compiled out of releases)
    let mut force_short = opts.force_short;
    for psi_entry in sources {
        c.sources += 1;
        let name = &psi_entry.name;
        let base = stem(name, ".psi").unwrap_or(name);
        let psb_path = format!("{dir}/{base}.psb");
        let k = key(&format!("{card_dir}/{base}"));
        // Past the boot's time, no more header reads (the format check
        // reads one per file) or put-backs: the rest queued.
        if !abi_same && opts.until.is_some_and(|u| Instant::now() >= u) {
            if !stopped {
                log::warn!("formulas: the boot's time for preparing Formulas is up; the rest is prepared later (by the retries and the web app)");
            }
            c.queued += 1;
            stopped = true;
            continue;
        }
        let checked = if redo.contains(&k) {
            State::Stale("refused where it played")
        } else {
            state(compiled(base), &psb_path, psi_entry, !abi_same)
        };
        let why = match checked {
            State::Current => {
                c.current += 1;
                continue;
            }
            State::Failed => {
                c.failed += 1;
                continue;
            }
            State::Slow => {
                c.short += 1;
                slow += 1;
                left.heavy.push(k);
                continue;
            }
            State::Stale(why) => why,
        };
        if skip.contains(&k) {
            c.short += 1;
            continue;
        }
        if unwritten.contains(&k) {
            c.write_failed += 1;
            continue;
        }
        // The card would not take a write this start: the rest at the next.
        if WRITES_STOPPED.load(Relaxed) {
            c.queued += 1;
            continue;
        }
        // Kept from when this version last ran, and still current: back.
        if let Some(e) = kept.iter().find(|e| stem(&e.name, ".psb").is_some_and(|s| s.eq_ignore_ascii_case(base))) {
            if e.size > MARK_LEN && !opts.until.is_some_and(|u| Instant::now() >= u) && restore(&dir, base, k) {
                c.prepared += 1;
                if redo.contains(&k) {
                    redone.push(k);
                }
                crate::formula_look::file_changed(settings, &format!("{card_dir}/{base}.psb"), false);
                continue;
            }
        }
        // Past this pass's time (the boot's: the network waits for it).
        if !stopped && opts.until.is_some_and(|u| Instant::now() >= u) {
            log::warn!("formulas: the boot's time for preparing Formulas is up; the rest is prepared later (by the retries and the web app)");
            stopped = true;
        }
        // Past this pass's compiles, or the card busy: queued for later.
        if stopped || budget == 0 || !give_way_until(opts.wait, opts.until) {
            if opts.wait && !stopped {
                log::warn!("formulas: the card stayed busy; the rest is prepared later");
            }
            stopped |= budget > 0;
            c.queued += 1;
            continue;
        }
        // (Test images: `heavy*` as a Formula whose compile runs out of
        // memory every time; `zlate*` short at the first pass.)
        #[cfg(feature = "emu-census")]
        if force_short > 0 && name.starts_with("heavy") {
            log::info!("formulas: {card_dir}/{name} taken as short of memory after its compile (a test image)");
            shorts.push(format!("{card_dir}/{name}"));
            c.short += 1;
            budget = budget.saturating_sub(1);
            left.compiled = true;
            left.heavy.push(k);
            continue;
        }
        #[cfg(feature = "emu-census")]
        if force_short > 0 && name.starts_with("zlate") {
            force_short -= 1;
            log::info!("formulas: {card_dir}/{name} taken as short of memory (a test image), for a retry");
            c.min_need = 1;
            shorts.push(format!("{card_dir}/{name}"));
            c.short += 1;
            continue;
        }
        match compile_one(settings, psi_entry, &dir, card_dir, base, k, why, opts.until, &mut c, shorts) {
            Done::Resolved => {
                budget = budget.saturating_sub(1);
                left.compiled = true;
                if redo.contains(&k) {
                    redone.push(k);
                }
            }
            // (A compile that ran and was short counts against the budget.)
            Done::Short { compiled } => {
                if compiled {
                    budget = budget.saturating_sub(1);
                    left.compiled = true;
                    left.heavy.push(k);
                }
            }
            // (Counted as a card write failure; the next start tries again,
            // never this start's retries.)
            Done::WriteFailed { compiled } => {
                if compiled {
                    budget = budget.saturating_sub(1);
                    left.compiled = true;
                }
                left.unwritten.push(k);
            }
            Done::Busy => {
                stopped = true;
                c.queued += 1;
            }
        }
    }
    // Every header checked under this ABI (and every source looked at):
    // record it, so the next start reads none.
    // (A Formula noted too slow is not a header left unread.)
    if !abi_same && c.short - slow + c.queued == 0 && n_sources < MAX_FILES {
        // (Over the files as they are now: this pass's compiles included.)
        let _ = fs::write(&abi_path, abi_record(&list(card_dir)));
    }
    // The refused ones dealt with leave the card's list, and any whose
    // source is gone; the rest (or one noted meanwhile, `tick`) stay for a
    // retry or the next start.
    if !redo.is_empty() {
        let present: Vec<u32> = entries
            .iter()
            .filter_map(|e| stem(&e.name, ".psi"))
            .map(|b| key(&format!("{card_dir}/{b}")))
            .collect();
        let _g = REDO_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        let all = redo_keys(&redo_path);
        let now: Vec<u32> = all.iter().copied().filter(|k| !redone.contains(k) && present.contains(k)).collect();
        if now.is_empty() {
            let _ = fs::remove_file(&redo_path);
        } else if now.len() != all.len() {
            let text: String = now.iter().map(|k| format!("{k:08x}\n")).collect();
            let _ = fs::write(&redo_path, text);
        }
    }
    // A remote add's part files left by a restart mid-add (the boot's pass
    // only: a retry's must not take an add under way; and none while an
    // add is held or landing now, asked again just before each removal:
    // the listing may be minutes old).
    for e in entries.iter().filter(|e| top && opts.wait && e.name.starts_with(".add-") && e.name.ends_with(".part")) {
        if add_under_way() {
            break;
        }
        let _ = fs::remove_file(format!("{dir}/{}", e.name));
    }
    // A compiled file with no source beside it (a restart between a remote
    // add's two renames, the program's first): never listed or played,
    // removed (a build that takes adds only: no release ever leaves one;
    // the boot's pass, on a whole listing only, its source looked for again
    // just before each removal: the listing is minutes old).
    #[cfg(feature = "connect-formula-add")]
    if top && opts.wait && entries.len() < 4 * MAX_FILES {
        for e in &entries {
            if let Some(st) = stem(&e.name, ".psb") {
                if entries.iter().any(|x| stem(&x.name, ".psi").is_some_and(|b| b.eq_ignore_ascii_case(st))) {
                    continue;
                }
                // (The check and the removal under the Formula's claim, as
                // an add's landing takes it: neither can come between.)
                let Some(_w) = claim(key(&format!("/formulas/{st}"))) else { continue };
                if !add_under_way() && fs::metadata(format!("{dir}/{st}.psi")).is_err() && fs::metadata(format!("{dir}/{}", e.name)).is_ok() {
                    log::info!("formulas: /formulas/{} has no source beside it: removed", e.name);
                    let _ = fs::remove_file(format!("{dir}/{}", e.name));
                }
            }
        }
    }
    (c, left)
}

/// A remote add is held or landing now (`connect::fadd`): the boot pass
/// leaves the add's files alone. (Never, in a build without adds.)
fn add_under_way() -> bool {
    #[cfg(feature = "connect-formula-add")]
    return crate::connect::fadd_under_way();
    #[cfg(not(feature = "connect-formula-add"))]
    false
}

/// How one source's compile ended.
enum Done {
    /// Prepared, or found not to compile (marked): nothing left to do.
    Resolved,
    /// Short of memory (counted, in `shorts`): tried again later;
    /// `compiled`, after a compile ran.
    Short { compiled: bool },
    /// Compiled, but the card would not take the `.psb` (counted as a card
    /// write failure, logged): no `.psb` left, so the next start compiles
    /// it again. Not short of memory, so no retry this start. `compiled`,
    /// after a compile ran (not for a mark that would not go on).
    WriteFailed { compiled: bool },
    /// A transfer began: tried again soon (not counted here).
    Busy,
}

/// The card did not take `what` for `/formulas/<name>`: whatever part of it
/// was written goes (a cut `.psb` would pass for current, a cut mark for
/// another source's), so nothing beside the source says it was tried and
/// the next start compiles it again. Counted and logged as a card write
/// failure, never as short of memory (that list is the retries'). The
/// first stops every compile for this start ([`WRITES_STOPPED`]).
fn write_failed(psb_path: &str, name: &str, compiled: bool, c: &mut Counts) -> Done {
    let what = if compiled { "its compiled file" } else { "its mark" };
    let gone = fs::remove_file(psb_path).is_ok() || fs::metadata(psb_path).is_err();
    c.write_failed += 1;
    WRITES_STOPPED.store(true, Relaxed);
    let card_dir = psb_path
        .rsplit_once('/')
        .map_or("", |(d, _)| d.strip_prefix(config::SD_MOUNT).unwrap_or(d));
    log::warn!(
        "formulas: {card_dir}/{name}: the card would not take {what} (a card write failure){}; no more compiles this start",
        if gone { ": prepared again at the next start" } else { "; what was written could not be removed either" }
    );
    Done::WriteFailed { compiled }
}

/// One source compiled and written (see the module docs): the mark, the
/// compile, the result over the mark, one `f_utime`.
#[optimize(size)]
#[inline(never)]
#[allow(clippy::too_many_arguments)]
fn compile_one(
    settings: &Arc<Mutex<crate::nvs_config::Settings>>,
    psi_entry: &Entry,
    dir: &str,
    card_dir: &str,
    base: &str,
    k: u32,
    why: &str,
    until: Option<Instant>,
    c: &mut Counts,
    shorts: &mut Vec<String>,
) -> Done {
    let name = &psi_entry.name;
    let psi_path = format!("{dir}/{name}");
    let psb_path = format!("{dir}/{base}.psb");
    let Some(_writing) = claim(k) else {
        return Done::Busy;
    };
    let src = match read_source(&psi_path) {
        Ok(s) => s,
        // (No block for the text itself: short of memory, as the compile's.)
        Err(e) if e.is_empty() => {
            c.min_need = low(c.min_need, (psi_entry.size as usize + STACK_SMALL + RESERVE) as u32);
            shorts.push(format!("{card_dir}/{name}"));
            c.short += 1;
            return Done::Short { compiled: false };
        }
        Err(e) => {
            // Marked, so it is not read again every start.
            log::warn!("formulas: {card_dir}/{name} {e}: not prepared");
            put(&psb_path, &mark_bytes(psi_entry));
            c.failed += 1;
            return Done::Resolved;
        }
    };
    if let Err((free, need, block)) = fits(&src, STACK_SMALL) {
        log::info!(
            "formulas: {card_dir}/{name}: short of memory for now ({free} B free, {need} B needed; largest block {block} B, needs {} B and {} B)",
            STACK_SMALL + 512,
            psi::compile_largest_block(psi::source_tokens(&src)) + 64
        );
        c.min_need = if c.min_need == 0 { need as u32 } else { c.min_need.min(need as u32) };
        shorts.push(format!("{card_dir}/{name}"));
        c.short += 1;
        return Done::Short { compiled: false };
    }
    // Another version's compiled file, for its source as it is (its date
    // not older): kept aside before it is first overwritten, for a return
    // to that version. (Older than its source: it is for another text.)
    if why == "prepared for another version" {
        keep_old(dir, &psb_path, base);
    }
    // Marked first: a compile that crashes the board leaves it so, and the
    // next start moves on. (Meanwhile the panel finds the mark if it plays
    // this Formula: skipped as "does not compile" for the compile's few
    // milliseconds, accepted.)
    if !put(&psb_path, &mark_bytes(psi_entry)) {
        return write_failed(&psb_path, name, false, c);
    }
    if BOOTING.load(Relaxed) {
        PREPARING.store(true, Relaxed);
    }
    let before = crate::state::free_heap();
    let started = Instant::now();
    // The compile's guard: its heap reserve kept at every fallible
    // allocation, and its time bound at every parser level.
    let deadline = started + COMPILE_MAX;
    let deadline = until.map_or(deadline, |u| u.min(deadline));
    GUARD_RESERVE.store(if BOOTING.load(Relaxed) { BOOT_RESERVE } else { RESERVE } as u32, Relaxed);
    GUARD_UNTIL_MS.store(now_ms().wrapping_add(ms_until(deadline)), Relaxed);
    GUARD_TIMED_OUT.store(false, Relaxed);
    // On the small stack first, its floor set; past it, on the big one if
    // the heap holds that.
    let build = |stack: usize| {
        crate::psi_stack::run_with_prio(stack, Some(1), || {
            let top = 0u8;
            psi::set_stack_floor(core::ptr::addr_of!(top) as usize - (stack - FLOOR_MARGIN));
            psi::set_guard(Some(compile_guard));
            let r = psi::build(&src);
            let deep = psi::stack_floor_hit();
            psi::set_guard(None);
            psi::set_stack_floor(0);
            (r, deep)
        })
    };
    let mut built = build(STACK_SMALL);
    if matches!(built, Some(((Err(_), true), _))) {
        if fits(&src, STACK).is_ok() {
            log::info!("formulas: {card_dir}/{name} is nested past the small compile stack: compiled again on {} KB", STACK / 1024);
            built = build(STACK);
        } else {
            log::info!("formulas: {card_dir}/{name} is nested past the small compile stack, and the heap can't hold the big one now");
        }
    }
    let built = built.map(|((r, _), left)| (r, left));
    let took = started.elapsed().as_millis();
    drop(src);
    let Some((built, left)) = built else {
        log::warn!("formulas: {card_dir}/{name} not prepared: no task to compile on ({} B free)", crate::state::free_heap());
        let _ = fs::remove_file(&psb_path);
        shorts.push(format!("{card_dir}/{name}"));
        c.short += 1;
        return Done::Short { compiled: false };
    };
    c.stack_left = low(c.stack_left, left);
    let heap_low = crate::psi_stack::last_low();
    c.heap_low = low(c.heap_low, heap_low);
    let bytes = match built {
        Ok(b) => b,
        Err(e) if e.msg == psi::NO_MEMORY => {
            // Too slow for good only when it had its whole time in the
            // boot's pass (nothing else running beside it): a compile the
            // boot's budget cut, or one on the network worker beside other
            // work, is tried again.
            let slow = GUARD_TIMED_OUT.load(Relaxed) && took >= COMPILE_MAX.as_millis() && BOOTING.load(Relaxed);
            if GUARD_TIMED_OUT.load(Relaxed) && !slow {
                log::warn!("formulas: {card_dir}/{name} not prepared: its compile was stopped at its time ({took} ms); tried again later");
            } else if slow {
                // (Noted beside its source, so the next starts don't spend
                // the time again: until the source changes.)
                log::warn!("formulas: {card_dir}/{name} not prepared: its compile took too long ({took} ms), stopped; not tried again until it changes");
                let mut m = [0u8; MARK_LEN as usize + 1];
                m[..12].copy_from_slice(&mark_bytes(psi_entry));
                m[12] = MARK_SLOW;
                if put(&psb_path, &m) {
                    shorts.push(format!("{card_dir}/{name}"));
                    c.short += 1;
                    return Done::Short { compiled: true };
                }
            } else {
                log::warn!("formulas: {card_dir}/{name} not prepared: the compile ran short of memory (it keeps the heap's reserve)");
            }
            let _ = fs::remove_file(&psb_path);
            shorts.push(format!("{card_dir}/{name}"));
            c.short += 1;
            return Done::Short { compiled: true };
        }
        Err(e) => {
            // (The mark written before stays: it says so.)
            log::warn!("formulas: {card_dir}/{name} does not compile ({}); it is skipped where it plays", e.msg);
            c.failed += 1;
            return Done::Resolved;
        }
    };
    // (A test image's hook, `emu-census` only: a source `wfail*` with a
    // `<stem>.wfail` beside it has this write fail once, the marker taken.)
    #[cfg(feature = "emu-census")]
    if name.starts_with("wfail") && fs::remove_file(format!("{dir}/{base}.wfail")).is_ok() {
        log::info!("formulas: {card_dir}/{name}: its .psb write taken as failed (a test image)");
        return write_failed(&psb_path, name, true, c);
    }
    if !put(&psb_path, &bytes) {
        return write_failed(&psb_path, name, true, c);
    }
    stamp(&psb_path, psi_entry);
    drop(_writing);
    c.prepared += 1;
    log::info!(
        "formulas: {card_dir}/{name} prepared for the panel ({why}): {} B in {took} ms; heap {before} B free before, {heap_low} B at the lowest; compile stack {left} B left",
        bytes.len()
    );
    // A look (or the start-up show) that names it builds again now.
    crate::formula_look::file_changed(settings, &format!("{card_dir}/{base}.psb"), false);
    Done::Resolved
}
