//! A Formula added by a remote controller (`formula-add`, `formula-part`;
//! protocol 5.7): the card's half of `opendmd_core::connect::fadd`. Built
//! only with `connect-formula-add` (test images: never a release).
//!
//! **Only signed Formulas.** The core's parser checks the gallery's
//! signature over the add's argument stem, sizes and hashes
//! (`fadd::admit`, `gallery_sig::check`) right after the argument rules and
//! before anything here runs; [`Client::formula_add`] and the landing take
//! the [`Signed`] witness only that check makes, and the core holds an add
//! only with a witness over exactly its bytes. Any refusal is `not-allowed`.
//!
//! - **Before any card read:** the add's own rate, the same add signed
//!   again (no card read at all), another key's add under way, the adds
//!   started in the last day of uptime (64 per key, 128 in all, in RAM), a LAN transfer or
//!   update under way (`busy`). A landing under way: every add command
//!   is `busy` with `retry_ms` (the core's state table, strictly serial).
//! - **One directory pass** (no lookup per name): the Formulas on the card
//!   (at most [`fadd::MAX_FORMULAS`] sources, else `quota`) and the taken
//!   stems (a `.psi` or `.psb`); where it lands is the stem or the
//!   next free `-2` … `-9`. A taken stem whose `.psi` has the signed
//!   source's length is hashed, and if it is the signed source it is the
//!   same Formula: `done`, nothing written.
//! - **The bytes** go to `/formulas/.add-<tag>.psi.part` and `.psb.part`,
//!   the tag the add's own (its id, its signature's first bytes, a random
//!   nonce): dot names, never listed or played; removed by exact name when
//!   the add is dropped or stale, and at boot (not while an add is held).
//! - **The last part:** both hashes (the core's), the source UTF-8 with no
//!   NUL, the program `PSB` + this ABI and every program in it loaded and
//!   checked (`psb::verify`), behind a heap gate (the bytes, one program, 20
//!   KB for the rest; below it, or a load short of heap, `busy`: the same
//!   `formula-add` signed again tries again).
//! - **Landing:** the compiled file renamed to `<stem>.psb` first, then the
//!   source to `<stem>.psi` (a rename never replaces a file); a failed
//!   second rename removes the first. Then the `.psb` is given its source's
//!   FAT date (`f_utime`, as `card_formulas` dates its own), so the mount
//!   pass takes the signed program as current whatever the clock did during
//!   the add; it plays (on the JIT where it takes it) at once. A restart
//!   between the renames leaves a `.psb` with no source: never listed or
//!   played (both go by the `.psi`).

use super::client::{core_now, Client};
use crate::config;
use opendmd_core::connect::fadd::{self, AddArgs, Part, Pre, Signed};
use opendmd_core::connect::keys::KeyId;
use opendmd_core::connect::proto::{Refusal, Why};
use std::io::{Read, Seek, Write};

type Done = Result<Option<String>, Refusal>;

fn dir() -> String {
    format!("{}/formulas", config::SD_MOUNT)
}

/// An add's part file: named by its tag (`fadd::Held::tag`: its id, its
/// signature's first bytes, a random nonce), so no other add can name it.
fn part_path(tag: &str, p: Part) -> String {
    format!("{}/.add-{tag}.{}.part", dir(), if p == Part::Source { "psi" } else { "psb" })
}

/// Where a refill moves the stale `.psb` aside while the new one goes in.
fn old_path(tag: &str) -> String {
    format!("{}/.add-{tag}.old.part", dir())
}

/// An add's part files, by their exact names (the refill's stale `.psb`
/// moved aside too, if a restart left it).
fn remove_parts(tag: &str) {
    let _ = std::fs::remove_file(part_path(tag, Part::Source));
    let _ = std::fs::remove_file(part_path(tag, Part::Psb));
    let _ = std::fs::remove_file(old_path(tag));
}

/// A LAN transfer (an upload, a stream, an update's) shares the card.
fn lan_busy() -> bool {
    crate::cache_builder::transfer_in_flight() || crate::stream::uploads() > 0
}

/// The heap an add's directory pass and hashes start with at least (its
/// nine stems, a `FF_DIR`, a file's buffers), over the line the player sheds
/// its read-ahead under: else `busy`.
const SCAN_HEAP: usize = 8 * 1024 + crate::config::AHEAD_YIELD_HEAP;

/// The add's directory pass: which of `choices` (the add's stem and its
/// `-2` … `-9`, lower case) are taken, each with its `.psi`'s size
/// (`u32::MAX` for a `.psb` alone), and how many Formulas there are. Only
/// those nine are kept: nothing is allocated per entry.
fn scan(choices: &[String]) -> Option<(Vec<(usize, u32)>, usize)> {
    use esp_idf_sys as sys;
    let path = std::ffi::CString::new("0:/formulas").ok()?;
    let mut taken = Vec::with_capacity(2 * choices.len());
    let mut sources = 0usize;
    // SAFETY: plain data FatFs fills, the directory closed before return.
    unsafe {
        let mut d: sys::FF_DIR = std::mem::zeroed();
        #[cfg(feature = "connect-test")]
        crate::cardspeed::worker_io::note_dir();
        let r = sys::f_opendir(&mut d, path.as_ptr());
        if r == sys::FRESULT_FR_NO_PATH {
            return Some((taken, 0));
        }
        if r != sys::FRESULT_FR_OK {
            return None;
        }
        let mut fi: sys::FILINFO = std::mem::zeroed();
        while sys::f_readdir(&mut d, &mut fi) == sys::FRESULT_FR_OK && fi.fname[0] != 0 {
            let name = std::ffi::CStr::from_ptr(fi.fname.as_ptr()).to_bytes();
            let Some((st, ext)) = name.len().checked_sub(4).map(|n| name.split_at(n)) else { continue };
            let psi = ext.eq_ignore_ascii_case(b".psi");
            if !psi && !ext.eq_ignore_ascii_case(b".psb") {
                continue;
            }
            if psi {
                sources += 1;
            }
            if let Some(i) = choices.iter().position(|c| c.as_bytes().eq_ignore_ascii_case(st)) {
                // (Only a `.psi`'s size matters.)
                if taken.len() < taken.capacity() {
                    taken.push((i, if psi { fi.fsize as u32 } else { u32::MAX }));
                }
            }
        }
        sys::f_closedir(&mut d);
    }
    Some((taken, sources))
}

/// Where an add lands.
enum Target {
    /// A free stem: a new Formula.
    New(String),
    /// The same source is there, with a current `.psb`: done, nothing written.
    There(String),
    /// The same source is there but its `.psb` is missing or not current
    /// (not dated, a mark, another format): only the `.psb` is put back.
    Refill(String),
}

/// Whether `stem`'s `.psb` is current for its `.psi`: there, not a mark or
/// empty, this player's format, and not older than its source (FAT dates).
fn psb_current(stem: &str) -> bool {
    use esp_idf_sys as sys;
    let c = |e: &str| std::ffi::CString::new(format!("0:/formulas/{stem}.{e}")).ok();
    let (Some(src), Some(psb)) = (c("psi"), c("psb")) else { return false };
    // SAFETY: FILINFOs FatFs fills, NUL-terminated paths.
    let dated = unsafe {
        let (mut a, mut b): (sys::FILINFO, sys::FILINFO) = (std::mem::zeroed(), std::mem::zeroed());
        sys::f_stat(src.as_ptr(), &mut a) == sys::FRESULT_FR_OK
            && sys::f_stat(psb.as_ptr(), &mut b) == sys::FRESULT_FR_OK
            && b.fsize > 12
            && ((u32::from(b.fdate) << 16) | u32::from(b.ftime)) >= ((u32::from(a.fdate) << 16) | u32::from(a.ftime))
    };
    let mut h = [0u8; 4];
    dated
        && std::fs::File::open(format!("{}/{stem}.psb", dir())).and_then(|mut f| f.read_exact(&mut h)).is_ok()
        && &h[..3] == b"PSB"
        && h[3] == opendmd_core::psi::psb::ABI
}

/// Where `args` lands. Every taken stem among the stem and `-2` … `-9`
/// whose source has the signed length is hashed (at most nine), so the same
/// Formula is found wherever it landed before and never lands twice; else
/// the first free stem. The card is the add's for the pass
/// (`cache_builder::busy`).
fn target(args: &AddArgs) -> Result<Target, Refusal> {
    if (crate::state::free_heap() as usize) < SCAN_HEAP {
        return Err(Refusal::Busy);
    }
    let _busy = crate::cache_builder::busy();
    let choices: Vec<String> = fadd::stem_choices(&args.stem).collect();
    let (taken, sources) = scan(&choices).ok_or(Refusal::Busy)?;
    // (Every `.psi` counts, listed by `formulas` or not.)
    if sources >= fadd::MAX_FORMULAS {
        return Err(Refusal::QuotaOf(Why::CardFull));
    }
    log::info!("formula-add: looked on the card for {}", args.stem);
    let mut free = None;
    for (i, stem) in choices.into_iter().enumerate() {
        let mut here = taken.iter().filter(|&&(c, _)| c == i).map(|&(_, n)| n).peekable();
        if here.peek().is_none() {
            free = free.or(Some(stem));
            continue;
        }
        if here.any(|n| n == args.src_size) {
            let f = std::fs::File::open(format!("{}/{stem}.psi", dir())).map_err(|_| Refusal::Busy)?;
            if fadd::sha256_of(f).ok() == Some(args.src_sha256) {
                return Ok(if psb_current(&stem) { Target::There(stem) } else { Target::Refill(stem) });
            }
        }
    }
    free.map(Target::New).ok_or(Refusal::QuotaOf(Why::Names))
}

fn done(stem: &str) -> Option<String> {
    Some(format!(r#"{{"done":true,"stem":{}}}"#, opendmd_core::connect::json::quote(stem)))
}

/// What the source part is, read back from the card: `None` not UTF-8 or
/// with a NUL (or unreadable); else its length and SHA-256 (read in pieces).
fn source_read(path: &str) -> Option<(u32, [u8; 32])> {
    let mut f = std::fs::File::open(path).ok()?;
    let mut h = fadd::Hash::default();
    let mut b = [0u8; 516];
    let (mut carry, mut total) = (0usize, 0u32);
    loop {
        let n = f.read(&mut b[carry..512]).ok()?;
        let len = carry + n;
        if n == 0 {
            return (carry == 0).then(|| (total, h.finish()));
        }
        h.update(&b[carry..len]);
        total += n as u32;
        if b[carry..len].contains(&0) {
            return None;
        }
        match std::str::from_utf8(&b[..len]) {
            Ok(_) => carry = 0,
            Err(e) if e.error_len().is_none() => {
                let ok = e.valid_up_to();
                carry = len - ok;
                b.copy_within(ok..len, 0);
            }
            Err(_) => return None,
        }
    }
}

/// The program: this player's format, every program in it loaded and
/// checked as anything from the network is (`psb::verify`). `Err`: the
/// heap had no room for a program (try again), not a refusal.
fn psb_ok(psb: &[u8]) -> Result<bool, ()> {
    use opendmd_core::psi::psb::{load_boxed, Which, ABI, NO_HEAP};
    if psb.len() < 6 || &psb[..3] != b"PSB" || psb[3] != ABI {
        return Ok(false);
    }
    for w in [Which::Play, Which::Look] {
        match load_boxed(psb, w) {
            Ok(p) => drop(p),
            Err(e) if e == NO_HEAP => return Err(()),
            Err(_) => return Ok(false),
        }
    }
    Ok(true)
}

/// The heap a check needs: the bytes, one program (its box is ~10.5 KB at
/// most) in one block, and what CPU0's other card work leaves for the
/// player and the network (`card_formulas`' 20 KB).
fn room(psb_size: usize) -> bool {
    crate::state::free_heap() as usize >= psb_size + CHECK_STACK + 12 * 1024 + 20 * 1024 && crate::state::largest_free_block() >= 12 * 1024
}

/// Give `psb` its source `psi`'s FAT date (`f_stat`, `f_utime`: no clock
/// involved). False: it could not.
fn date_like(psb: &str, psi: &str) -> bool {
    use esp_idf_sys as sys;
    let c = |p: &str| std::ffi::CString::new(format!("0:{}", p.strip_prefix(config::SD_MOUNT).unwrap_or(p))).ok();
    let (Some(src), Some(dst)) = (c(psi), c(psb)) else { return false };
    // SAFETY: a FILINFO FatFs fills, two NUL-terminated paths.
    unsafe {
        let mut fi: sys::FILINFO = std::mem::zeroed();
        sys::f_stat(src.as_ptr(), &mut fi) == sys::FRESULT_FR_OK && sys::f_utime(dst.as_ptr(), &fi) == sys::FRESULT_FR_OK
    }
}

/// The last plain command's check (µs), for the add's log line.
static PLAIN_CHECK_US: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);

/// A board measurement (the log, any build with adds): how long an add's
/// command took to check, its own signature and the gallery's one after the
/// other, beside a plain command's (one signature).
pub(super) fn note_check_us(cmd: &opendmd_core::connect::proto::Command, us: u32) {
    use std::sync::atomic::Ordering::Relaxed;
    if matches!(cmd, opendmd_core::connect::proto::Command::FormulaAdd(..)) {
        // (Logged here, at the worker's top level, never inside the check:
        // a log line's formatting has its own stack depth.)
        let (vus, left) = (LAST_VERIFY_US.load(Relaxed), LAST_VERIFY_LEFT.load(Relaxed));
        if vus != 0 {
            log::info!("formula-add: the gallery's signature checked on a task of its own in {vus} us ({left} B of its stack left)");
        }
        log::info!("formula-add: checked in {us} us (the command's signature, then the gallery's; a plain command's check: {} us)", PLAIN_CHECK_US.load(Relaxed));
    } else {
        PLAIN_CHECK_US.store(us, Relaxed);
    }
    let gave_up = GAVE_UP.swap(0, Relaxed);
    if gave_up != 0 {
        log::warn!("formula-add: {gave_up} gallery check(s) not run or not waited for (no room, or over {VERIFY_WAIT_MS} ms): busy");
    }
}

/// The last verify's time (µs, 0: none since an add was taken) and its
/// task's stack left; verifies run, and ones not run or given up (logged by
/// [`note_check_us`], at the worker's top level).
static LAST_VERIFY_US: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
static LAST_VERIFY_LEFT: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
static VERIFIES: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
static GAVE_UP: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
/// The last landing task's stack left unused, and the largest free block
/// as it began (B).
static LAST_LAND_LEFT: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
static LAST_LAND_LARGEST: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
/// The largest free block as the last verify began (B).
static LAST_VERIFY_LARGEST: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);

/// `,"fadd":{…}` for Connect's status: the gallery verify's time and its
/// task's stack left, the landing task's stack left, the largest free block
/// as each began, the verifies run and those given up (the heap gate, or
/// no answer in time).
pub fn status_fields() -> String {
    use std::sync::atomic::Ordering::Relaxed;
    format!(
        r#","fadd":{{"verify_us":{},"verify_stack_left":{},"verify_largest":{},"land_stack_left":{},"land_largest":{},"verifies":{},"gave_up":{}}}"#,
        LAST_VERIFY_US.load(Relaxed),
        LAST_VERIFY_LEFT.load(Relaxed),
        LAST_VERIFY_LARGEST.load(Relaxed),
        LAST_LAND_LEFT.load(Relaxed),
        LAST_LAND_LARGEST.load(Relaxed),
        VERIFIES.load(Relaxed),
        GAVE_UP.load(Relaxed),
    )
}

/// Gallery verifies run since boot (the emulator lane's flood count).
#[cfg(feature = "connect-test")]
pub fn verifies() -> u32 {
    VERIFIES.load(std::sync::atomic::Ordering::Relaxed)
}

/// The gallery signature check's task's stack: an Ed25519 verify keeps 7
/// to 8.5 KB of frames (`ota.rs`), with room above it.
const VERIFY_STACK: usize = 11 * 1024;
/// The heap a verify's task is started with at least: its stack, 4 KB for
/// the rest it takes (its task's control block, the semaphore, the shared
/// run, the job) and the network's transients meanwhile, and the 20 KB the
/// player sheds its read-ahead under (`config::AHEAD_YIELD_HEAP`): the
/// heap never goes under that line for a verify.
const VERIFY_HEAP: usize = VERIFY_STACK + 4 * 1024 + crate::config::AHEAD_YIELD_HEAP;
/// How long the network worker waits for a verify (30 to 50 ms on the
/// board): past it, `busy`, and the task finishes on its own.
const VERIFY_WAIT_MS: u32 = 1000;

/// One job's task and its waiter (a verify's, a landing's): everything the
/// task touches is owned here (the job, the result, the semaphore), shared
/// by the two through an `Arc`, so the waiter may give up and return while
/// the task runs on.
pub(super) struct Owned<T> {
    job: std::sync::Mutex<Option<Box<dyn FnOnce() -> T + Send>>>,
    out: std::sync::Mutex<Option<T>>,
    left: std::sync::atomic::AtomicU32,
    done: esp_idf_sys::QueueHandle_t,
}
// SAFETY: the semaphore handle is used from both tasks through FreeRTOS's
// own calls, which are thread-safe; the rest is Mutex/atomic.
unsafe impl<T: Send> Send for Owned<T> {}
unsafe impl<T: Send> Sync for Owned<T> {}

impl<T> Drop for Owned<T> {
    fn drop(&mut self) {
        // SAFETY: the last owner; neither task uses the semaphore again.
        unsafe { esp_idf_sys::vQueueDelete(self.done) };
    }
}

impl<T> Owned<T> {
    /// Its result, if its task has finished (and the task's stack left).
    fn take(&self) -> Option<(T, u32)> {
        let out = self.out.lock().unwrap_or_else(|p| p.into_inner()).take()?;
        Some((out, self.left.load(std::sync::atomic::Ordering::Relaxed)))
    }
}

unsafe extern "C" fn owned_entry<T: Send + 'static>(arg: *mut core::ffi::c_void) {
    use std::sync::atomic::Ordering::Relaxed;
    // SAFETY: `arg` is one `Arc<Owned<T>>` reference given to this task.
    let run = unsafe { std::sync::Arc::from_raw(arg as *const Owned<T>) };
    let job = run.job.lock().unwrap_or_else(|p| p.into_inner()).take();
    if let Some(job) = job {
        let r = job();
        // (Its stack's floor first: the waiter reads it once `out` is in.)
        // SAFETY: this task's own high-water mark.
        run.left.store(unsafe { esp_idf_sys::uxTaskGetStackHighWaterMark(core::ptr::null_mut()) }, Relaxed);
        *run.out.lock().unwrap_or_else(|p| p.into_inner()) = Some(r);
    }
    // SAFETY: a give of the binary semaphore.
    unsafe { esp_idf_sys::xQueueGenericSend(run.done, core::ptr::null(), 0, 0) };
    drop(run);
    // SAFETY: a task ends by deleting itself (the idle task frees it).
    unsafe { esp_idf_sys::vTaskDelete(core::ptr::null_mut()) };
}

/// `job` on a task of its own (`stack` bytes, `prio`, pinned to the
/// caller's core), waited for up to `wait_ms`. `Err(None)`: no task (the
/// heap); `Err(Some(run))`: still running past the wait (its result in
/// `run` once it ends; the task frees itself).
fn run_owned<T: Send + 'static>(
    name: &'static core::ffi::CStr,
    stack: usize,
    prio: u32,
    wait_ms: u32,
    job: Box<dyn FnOnce() -> T + Send>,
) -> Result<(T, u32), Option<std::sync::Arc<Owned<T>>>> {
    use esp_idf_sys as sys;
    // SAFETY: an empty binary semaphore (queue type 3, no items).
    let done = unsafe { sys::xQueueGenericCreate(1, 0, 3) };
    if done.is_null() {
        return Err(None);
    }
    let run = std::sync::Arc::new(Owned {
        job: std::sync::Mutex::new(Some(job)),
        out: std::sync::Mutex::new(None),
        left: std::sync::atomic::AtomicU32::new(0),
        done,
    });
    let given = std::sync::Arc::into_raw(run.clone()) as *mut core::ffi::c_void;
    let mut task: sys::TaskHandle_t = core::ptr::null_mut();
    // SAFETY: `owned_entry::<T>` takes the `Arc` reference `given`.
    let made = unsafe { sys::xTaskCreatePinnedToCore(Some(owned_entry::<T>), name.as_ptr(), stack as u32, given, prio, &mut task, esp_idf_hal::cpu::core() as i32) };
    if made != 1 {
        // SAFETY: the task never started: its reference is taken back.
        drop(unsafe { std::sync::Arc::from_raw(given as *const Owned<T>) });
        return Err(None);
    }
    let ticks = (wait_ms * sys::configTICK_RATE_HZ / 1000).max(1);
    // SAFETY: a take of the run's own semaphore, alive while `run` is.
    if unsafe { sys::xQueueSemaphoreTake(run.done, ticks) } != 1 {
        return Err(Some(run));
    }
    run.take().ok_or(Some(run))
}

/// The core's [`fadd::Runner`]: the gallery's signature check on a task of
/// its own, never on the network worker's stack.
///
/// - **Heap:** started only with [`VERIFY_HEAP`] free and a block for its
///   stack, else `busy` (the core's cheap refusals and its verify rates
///   have run before anything is spent).
/// - **Priority and core:** the network worker's own priority, pinned to
///   its core (CPU0): above the cache builder (1), level with httpd, below
///   only WiFi and lwIP, which block on I/O. So the verify, CPU work with no
///   I/O and no lock, is never starved behind the work the worker yields
///   to, and the worker's wait is the verify's own time.
/// - **A bounded wait:** [`VERIFY_WAIT_MS`]; past it `busy`. The task owns
///   all it touches ([`Owned`], shared by `Arc`): nothing of the
///   worker's stack is borrowed, so giving up is safe, and the task frees
///   itself when it ends.
#[inline(never)]
fn run_verify(job: Box<fadd::VerifyJob>) -> Option<Result<Signed, Refusal>> {
    use std::sync::atomic::Ordering::Relaxed;
    if (crate::state::free_heap() as usize) < VERIFY_HEAP || crate::state::largest_free_block() < VERIFY_STACK {
        GAVE_UP.fetch_add(1, Relaxed);
        return None;
    }
    LAST_VERIFY_LARGEST.store(crate::state::largest_free_block() as u32, Relaxed);
    let t = std::time::Instant::now();
    // SAFETY: a query about the calling task (the network worker).
    let prio = unsafe { esp_idf_sys::uxTaskPriorityGet(core::ptr::null_mut()) };
    // (No task, or no answer in time: given up, counted.)
    let Ok((out, left)) = run_owned(c"gallery-verify", VERIFY_STACK, prio, VERIFY_WAIT_MS, Box::new(move || job.run())) else {
        GAVE_UP.fetch_add(1, Relaxed);
        return None;
    };
    VERIFIES.fetch_add(1, Relaxed);
    LAST_VERIFY_US.store(t.elapsed().as_micros() as u32, Relaxed);
    LAST_VERIFY_LEFT.store(left, Relaxed);
    Some(out)
}

/// At start (Connect's client): the gallery's check runs where [`run_verify`] puts it.
pub(super) fn install() {
    fadd::set_verify_runner(run_verify);
}

/// The emulator's Connect image only: the next landing's dating fails, on
/// purpose (`POST /api/test/clock?date_fail=1`).
#[cfg(feature = "connect-test")]
pub static DATE_FAIL_ONCE: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// The emulator's Connect image only: the next landing waits this long
/// (ms) with its Formula claimed (`POST /api/test/clock?land_hold=N`), at
/// [`LAND_HOLD_AT`]: after its checks (0), or between its two renames (1,
/// `&at=between`: a restart there is a power cut between them).
#[cfg(feature = "connect-test")]
pub static LAND_HOLD_MS: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
#[cfg(feature = "connect-test")]
pub static LAND_HOLD_AT: std::sync::atomic::AtomicU8 = std::sync::atomic::AtomicU8::new(0);

/// Where a landing may be held or made to fail on purpose (the lane's).
#[derive(Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum At {
    /// After the checks, before the renames.
    Checked = 0,
    /// Between a new Formula's two renames.
    Between = 1,
    /// The task's creation.
    Task = 2,
    /// The card read back (a card pulled mid-landing).
    Card = 3,
    /// A new Formula's first rename (the `.psb`).
    Rename1 = 4,
    /// Its second (the `.psi`).
    Rename2 = 5,
    /// A refill's moving the stale `.psb` aside.
    Aside = 6,
    /// A refill's renaming the new `.psb` in.
    RenameIn = 7,
}

/// The emulator's Connect image only: the next landing fails at this point
/// once (`POST /api/test/clock?land_fail=<name>`; 0xff: none).
#[cfg(feature = "connect-test")]
pub static LAND_FAIL: std::sync::atomic::AtomicU8 = std::sync::atomic::AtomicU8::new(0xff);

fn land_held_on_purpose(at: At) {
    #[cfg(feature = "connect-test")]
    {
        use std::sync::atomic::Ordering::Relaxed;
        if LAND_HOLD_AT.load(Relaxed) == at as u8 {
            let ms = LAND_HOLD_MS.swap(0, Relaxed);
            if ms > 0 {
                log::warn!("clock-test: this landing holds its Formula {ms} ms on purpose (connect-test)");
                std::thread::sleep(std::time::Duration::from_millis(u64::from(ms)));
            }
        }
    }
    #[cfg(not(feature = "connect-test"))]
    let _ = at;
}

/// The lane's failure at `at`, once.
fn fails_on_purpose(at: At) -> bool {
    #[cfg(feature = "connect-test")]
    if LAND_FAIL.compare_exchange(at as u8, 0xff, std::sync::atomic::Ordering::Relaxed, std::sync::atomic::Ordering::Relaxed).is_ok() {
        log::warn!("clock-test: this landing fails at step {} on purpose (connect-test)", at as u8);
        return true;
    }
    #[cfg(not(feature = "connect-test"))]
    let _ = at;
    false
}

/// A landing's rename, or the lane's failure at `at`.
fn rename(at: At, from: &str, to: &str) -> std::io::Result<()> {
    if fails_on_purpose(at) {
        return Err(std::io::Error::other("failed on purpose"));
    }
    std::fs::rename(from, to)
}

fn date_fails_on_purpose() -> bool {
    #[cfg(feature = "connect-test")]
    if DATE_FAIL_ONCE.swap(false, std::sync::atomic::Ordering::Relaxed) {
        log::warn!("clock-test: this landing's dating fails on purpose (connect-test)");
        return true;
    }
    false
}

/// What the checks' task did.
pub(super) enum Landing {
    /// The heap had no room for a program's check: kept, tried again.
    Busy,
    /// Not a Formula this panel can play.
    Refused,
    /// A rename failed: nothing of the add is left.
    Failed,
    /// The bytes read back from the card are not the signed ones (or not
    /// text): a card fault; nothing lands.
    CardFault,
    /// The card's Formula is not what the add's pass found (an owner's LAN
    /// save since: the source is not the signed one any more, its `.psb`
    /// is current again, or a free stem is taken): nothing lands, nothing
    /// changes.
    Changed,
    /// In place; `dated`: the `.psb` given its source's date.
    Landed { dated: bool },
}

/// The checks' task's stack (the program loads, the source's pass, the
/// renames and the date).
const CHECK_STACK: usize = 8 * 1024;
/// How long the network worker waits for the checks and the landing (some
/// 100 ms on the board): past it `busy` (with `retry_ms`), the task
/// finishes on its own, and every add command is `busy` until it has.
const LAND_WAIT_MS: u32 = 3000;

/// A landing that ran past [`LAND_WAIT_MS`]: its task, whose outcome is
/// applied to the held add when it ends ([`Client::formula_tick`]). It
/// lives only while that task does: no expiry of its own.
pub(super) type LandRun = std::sync::Arc<Owned<Landing>>;

/// When the landing under way began (ms since boot), and how long before a
/// landing that has not ended is said to be stuck.
static LANDING_SINCE: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
const LANDING_STUCK_MS: u32 = 60_000;

fn now_ms() -> u32 {
    // SAFETY: reads the system timer.
    (unsafe { esp_idf_sys::esp_timer_get_time() } / 1000) as u32
}

/// An add is held (not yet landed) or landing: the boot pass leaves the
/// part files and `.psb`s alone meanwhile (`card_formulas`).
static ADD_HELD: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// `card_formulas`' boot pass: an add is under way now.
pub fn add_held() -> bool {
    ADD_HELD.load(std::sync::atomic::Ordering::SeqCst)
}

/// A random nonce for an add's part files' names.
fn nonce() -> u64 {
    // SAFETY: the hardware RNG (WiFi is up: Connect runs over it).
    unsafe { (u64::from(esp_idf_sys::esp_random()) << 32) | u64::from(esp_idf_sys::esp_random()) }
}

impl Client {
    /// The held add's state for the boot pass ([`add_held`]).
    fn sync_held(&self) {
        let held = self.adds.landing() || self.adds.held.as_ref().is_some_and(|h| !h.landed);
        ADD_HELD.store(held, std::sync::atomic::Ordering::SeqCst);
    }

    /// A turn's housekeeping: a landing that ran past its wait, once it has
    /// ended, applied to its add; a stale add's part files go (never while
    /// a landing is under way).
    pub(super) fn formula_tick(&mut self) {
        if let Some(r) = self.land_run.as_ref().and_then(|run| run.take()) {
            self.land_run = None;
            let _ = self.land_finish(r);
        } else if self.land_run.is_some() && now_ms().wrapping_sub(LANDING_SINCE.load(std::sync::atomic::Ordering::Relaxed)) > LANDING_STUCK_MS {
            // (A card that hangs inside the landing's card I/O: the task
            // never ends, it cannot be stopped safely mid-FatFs call, and
            // every add stays `busy` until a restart. Said once a minute.)
            LANDING_SINCE.store(now_ms(), std::sync::atomic::Ordering::Relaxed);
            log::warn!("formula-add: a landing has not ended in {} s (the card?): every add waits for it; a restart clears it", LANDING_STUCK_MS / 1000);
        }
        if let Some(tag) = self.adds.expire(core_now()) {
            log::info!("formula-add: an add dropped (10 minutes without a part, or past its whole life)");
            remove_parts(&tag);
        }
        self.sync_held();
    }

    #[optimize(size)]
    #[inline(never)]
    pub(super) fn formula_add(&mut self, k: KeyId, args: AddArgs, signed: Signed) -> Done {
        self.formula_tick();
        // (A landing under way: everything waits for it, before anything else.)
        if self.adds.landing() {
            return Err(Refusal::BusyFor(fadd::LANDING_RETRY_MS));
        }
        if !self.link.status.lock().unwrap().sd_usable() {
            return Err(Refusal::NoCard);
        }
        if lan_busy() {
            return Err(Refusal::Busy);
        }
        let now = core_now();
        let id = args.id;
        match self.adds.pre_with(k, &args, Some(&signed), now)? {
            Pre::Landed { stem } => return Ok(done(&stem)),
            Pre::Resume { next } => {
                if self.adds.whole(&k, id).is_some() {
                    return self.formula_land(k, id);
                }
                return Ok(Some(format!(r#"{{"next":{next}}}"#)));
            }
            Pre::New => {}
        }
        // The card is read now: counted against the card-read rate (an add
        // found already there too).
        self.adds.note_read(k, now);
        let (stem, refill) = match target(&args) {
            Ok(Target::There(stem)) => {
                self.adds.note_there(k, now);
                return Ok(done(&stem));
            }
            Ok(Target::New(stem)) => (stem, false),
            Ok(Target::Refill(stem)) => {
                log::info!("formula-add: /formulas/{stem}.psi is the signed source but its .psb is not current: putting the .psb back");
                (stem, true)
            }
            Err(e) => {
                // (A pass refused: `quota` counted toward the day, and a
                // long wait; `busy`, short of heap or the card, a short one.)
                self.adds.note_refused_pass(k, matches!(e, Refusal::Quota | Refusal::QuotaOf(_)), now);
                return Err(e);
            }
        };
        // (Held only with a signature over exactly these bytes, and only
        // within the day's count, per key and in all.)
        if let Some(old) = self.adds.begin_as(k, args, signed, stem, refill, nonce(), now)? {
            remove_parts(&old);
        }
        let tag = self.adds.held.as_ref().map(|h| h.tag.clone()).unwrap_or_default();
        log::info!("formula-add: add {id} begun, its part files /formulas/.add-{tag}.*.part");
        // (Held before its files exist: the boot pass leaves them alone.)
        self.sync_held();
        let _busy = crate::cache_builder::busy();
        for p in [Part::Source, Part::Psb] {
            if std::fs::File::create(part_path(&tag, p)).is_err() {
                self.adds.drop_held();
                remove_parts(&tag);
                self.sync_held();
                return Err(Refusal::Busy);
            }
        }
        self.sync_held();
        Ok(Some(r#"{"next":0}"#.into()))
    }

    #[optimize(size)]
    #[inline(never)]
    pub(super) fn formula_part(&mut self, k: KeyId, id: u32, off: u32, data: Vec<u8>) -> Done {
        self.formula_tick();
        if self.adds.landing() {
            return Err(Refusal::BusyFor(fadd::LANDING_RETRY_MS));
        }
        // No add admitted (none signed): refused before the card.
        if self.adds.held.is_none() {
            return Err(Refusal::NotAllowed);
        }
        if !self.link.status.lock().unwrap().sd_usable() {
            return Err(Refusal::NoCard);
        }
        // (A LAN transfer goes first: the part is sent again.)
        if lan_busy() {
            return Err(Refusal::Busy);
        }
        // The bytes written first, the part taken only once they are: a
        // write that fails (a transient card error) leaves the add where it
        // was, `busy`, and the same part again goes on from there. Each run
        // goes at its own offset (the file cut back to it first), so a
        // partial write before is overwritten, never appended to.
        let runs = self.adds.part_runs(k, id, off, data.len(), core_now())?;
        let tag = self.adds.held.as_ref().map(|h| h.tag.clone()).unwrap_or_default();
        {
            let _busy = crate::cache_builder::busy();
            for (which, at, range) in &runs {
                let w = std::fs::OpenOptions::new().write(true).open(part_path(&tag, *which)).and_then(|mut f| {
                    f.set_len(u64::from(*at))?;
                    f.seek(std::io::SeekFrom::Start(u64::from(*at)))?;
                    f.write_all(&data[range.clone()])
                });
                if w.is_err() {
                    log::warn!("formula-add: a part's write failed: not taken (busy; the same part again goes on)");
                    return Err(Refusal::Busy);
                }
            }
        }
        let p = match self.adds.part(k, id, off, &data, core_now()) {
            Ok(p) => p,
            Err(Refusal::BadArg) if self.adds.held.is_none() => {
                remove_parts(&tag);
                self.sync_held();
                return Err(Refusal::BadArg);
            }
            Err(e) => return Err(e),
        };
        if p.complete {
            return self.formula_land(k, id);
        }
        Ok(Some(format!(r#"{{"next":{}}}"#, p.next)))
    }

    /// The bytes are in and their hashes match: check, then land. Only with
    /// the gallery's signature over exactly these bytes (the held add's
    /// witness). Strictly serial: from here to the landing's end the add is
    /// Landing and every add command is `busy` (the module's state table,
    /// `opendmd_core::connect::fadd`).
    #[optimize(size)]
    #[inline(never)]
    fn formula_land(&mut self, k: KeyId, id: u32) -> Done {
        let Some((h, signed)) = self.adds.whole(&k, id) else {
            return Err(Refusal::BadArg);
        };
        if !h.args.signed_by(signed) {
            return Err(Refusal::NotAllowed);
        }
        let signed = signed.clone();
        let (stem, psb_size, refill, tag) = (h.target.clone(), h.args.psb_size as usize, h.refill, h.tag.clone());
        let r = self.land_start(&tag, &stem, psb_size, refill, &signed)?;
        self.land_finish(r)
    }

    /// A landing's outcome, applied to the held add (Landed, kept, or
    /// dropped: [`fadd::Adds::landing_done`]), and its answer.
    fn land_finish(&mut self, (landing, left): (Landing, u32)) -> Done {
        // (The lane's hooks, armed and never met, go with this landing.)
        #[cfg(feature = "connect-test")]
        {
            LAND_FAIL.store(0xff, std::sync::atomic::Ordering::Relaxed);
            LAND_HOLD_MS.store(0, std::sync::atomic::Ordering::Relaxed);
        }
        log::info!("formula-add: checked and landed on a task of its own ({left} B of its stack left)");
        LAST_LAND_LEFT.store(left, std::sync::atomic::Ordering::Relaxed);
        let h = self.adds.held.as_ref();
        let refill = h.is_some_and(|h| h.refill);
        let (stem, kid, rev) = (h.map(|h| h.target.clone()).unwrap_or_default(), h.map_or(0, |h| h.signed().kid()), h.map_or(0, |h| h.signed().rev()));
        let now = core_now();
        let (out, answer) = match landing {
            Landing::Busy => (fadd::LandOutcome::Kept, Err(Refusal::Busy)),
            Landing::Refused => {
                log::warn!("formula-add: refused: not a Formula this panel can play");
                (fadd::LandOutcome::Dropped, Err(Refusal::BadArg))
            }
            Landing::CardFault => {
                log::warn!("formula-add: a card fault: the bytes read back from the card are not the signed ones; nothing landed");
                (fadd::LandOutcome::Dropped, Err(Refusal::BadArg))
            }
            Landing::Changed => {
                log::warn!("formula-add: /formulas/{stem} changed on the card since the add began (a LAN save): nothing landed, nothing changed");
                (fadd::LandOutcome::Dropped, Err(Refusal::Busy))
            }
            Landing::Failed => (fadd::LandOutcome::Dropped, Err(Refusal::Busy)),
            Landing::Landed { dated } => {
                if !dated {
                    log::warn!("formula-add: /formulas/{stem}.psb could not be given its source's date: the next start may prepare it again (a signed add of the same Formula puts it back)");
                }
                crate::fatidx::note_written(&format!("{}/{stem}.psi", dir()));
                crate::card_formulas::note_added(refill);
                // (A board measurement: the network worker's stack never
                // used yet, with the add's checks and landing on it.)
                // SAFETY: a read of the calling task's own high-water mark.
                let unused = unsafe { esp_idf_sys::uxTaskGetStackHighWaterMark(core::ptr::null_mut()) };
                log::info!("formula-add: landed as /formulas/{stem}.psi and its .psb (signed by gallery key {kid}, rev {rev}; the network worker's stack {unused} B never used)");
                (fadd::LandOutcome::Landed { stem: stem.clone() }, Ok(done(&stem)))
            }
        };
        if let Some(tag) = self.adds.landing_done(out, now) {
            remove_parts(&tag);
        }
        self.sync_held();
        answer
    }

    /// The checks and the landing started on a task of their own, the
    /// Formula `stem` claimed from the card's other writers for it:
    /// `card_formulas::claim_formula` (an HTTP write to its `.psi` or `.psb`
    /// waits, then `503`; one under way, or a compile, and the add is
    /// `busy`, tried again). The add is Landing from the task's start to the
    /// outcome's being applied: nothing moves it and nothing writes its
    /// part files (they are named by its own tag), so the bytes checked are
    /// the bytes renamed. The task owns the claim, the bytes and the paths:
    /// the worker's wait is bounded ([`LAND_WAIT_MS`]), the claim lasts until
    /// the task ends, and an outcome past the wait is applied by the turn's
    /// housekeeping ([`formula_tick`](Self::formula_tick)).
    #[inline(never)]
    fn land_start(&mut self, tag: &str, stem: &str, psb_size: usize, refill: bool, signed: &Signed) -> Result<(Landing, u32), Refusal> {
        if lan_busy() || !room(psb_size) {
            // Kept: the same formula-add signed again tries again.
            return Err(Refusal::Busy);
        }
        if crate::state::largest_free_block() < CHECK_STACK + psb_size {
            return Err(Refusal::Busy);
        }
        // The card's copy of this Formula is this add's from its first read
        // to its last rename (and the builder and read-ahead stand back).
        let claim = crate::card_formulas::claim_formula(stem).ok_or(Refusal::Busy)?;
        let mut psb = Vec::new();
        let read = psb.try_reserve_exact(psb_size).is_ok()
            && std::fs::File::open(part_path(tag, Part::Psb)).and_then(|f| f.take(psb_size as u64 + 1).read_to_end(&mut psb)).is_ok();
        if !read {
            return Err(Refusal::Busy);
        }
        let d = dir();
        let (to_b, to_i) = (format!("{d}/{stem}.psb"), format!("{d}/{stem}.psi"));
        let (src_part, psb_part, old) = (part_path(tag, Part::Source), part_path(tag, Part::Psb), old_path(tag));
        let stem = stem.to_string();
        let ((src_len, src_sha), (psb_len, psb_sha)) = ((signed.src().0, *signed.src().1), (signed.psb().0, *signed.psb().1));
        let job = move || {
            let _claim = claim;
            LAST_LAND_LARGEST.store(crate::state::largest_free_block() as u32, std::sync::atomic::Ordering::Relaxed);
            // The bytes as the card holds them, against the signature.
            let Some(src) = source_read(&src_part).filter(|_| !fails_on_purpose(At::Card)) else { return Landing::CardFault };
            let psb_back = (psb.len() as u32, fadd::sha256_of(&psb[..]).unwrap_or_default());
            if src != (src_len, src_sha) || psb_back != (psb_len, psb_sha) || psb.len() != psb_size {
                return Landing::CardFault;
            }
            match psb_ok(&psb) {
                Err(()) => return Landing::Busy,
                Ok(false) => return Landing::Refused,
                Ok(true) => {}
            }
            // (The lane's hold, after the checks and before the renames: the
            // window a second add would have to use.)
            land_held_on_purpose(At::Checked);
            // The card as the add's pass found it, looked at again now that
            // the Formula is claimed (the pass may be minutes old). From
            // here to the renames nothing can write the part files (the
            // add is Landing: every add command is `busy`; their names are
            // this add's own) or the Formula (claimed).
            if refill {
                // The card's source still the signed one, its `.psb` still
                // not current: else nothing changes.
                if source_read(&to_i) != Some((src_len, src_sha)) || psb_current(&stem) {
                    return Landing::Changed;
                }
                // Only the `.psb`: the stale one moved aside, the new one
                // renamed in, then the stale one removed; a failed rename
                // puts the stale one back (FAT's rename never replaces).
                let _ = std::fs::remove_file(&src_part);
                let aside = std::fs::metadata(&to_b).is_ok() && rename(At::Aside, &to_b, &old).is_ok();
                if rename(At::RenameIn, &psb_part, &to_b).is_err() {
                    if aside {
                        let _ = std::fs::rename(&old, &to_b);
                    }
                    return Landing::Failed;
                }
                if aside {
                    let _ = std::fs::remove_file(&old);
                }
            } else {
                // A free stem still free.
                if std::fs::metadata(&to_i).is_ok() || std::fs::metadata(&to_b).is_ok() {
                    return Landing::Changed;
                }
                // The program first, then its source; a rename never
                // replaces a file. A restart between the two leaves a `.psb`
                // with no source: never listed or played (both go by the
                // `.psi`), and removed by the next boot's pass; the other
                // order could leave a source with no program, which a mount
                // pass would try to compile (the classic cannot, for the
                // largest). Either failing leaves nothing of this add (the
                // `.psb` removed is this add's: the Formula is claimed).
                if rename(At::Rename1, &psb_part, &to_b).is_err() {
                    return Landing::Failed;
                }
                land_held_on_purpose(At::Between);
                if rename(At::Rename2, &src_part, &to_i).is_err() {
                    let _ = std::fs::remove_file(&to_b);
                    return Landing::Failed;
                }
            }
            // The program as current as its source (the mount pass keeps it).
            Landing::Landed { dated: !date_fails_on_purpose() && date_like(&to_b, &to_i) }
        };
        // (At priority 1, the cache builder's, below httpd's 5: an HTTP
        // write to this Formula waits on the claim, not on the CPU.)
        self.adds.landing_start();
        self.sync_held();
        LANDING_SINCE.store(now_ms(), std::sync::atomic::Ordering::Relaxed);
        let run = if fails_on_purpose(At::Task) { Err(None) } else { run_owned(c"formula-land", CHECK_STACK, 1, LAND_WAIT_MS, Box::new(job)) };
        match run {
            Ok(r) => Ok(r),
            Err(None) => {
                // (No task: the heap. Kept, tried again.)
                #[cfg(feature = "connect-test")]
                LAND_FAIL.store(0xff, std::sync::atomic::Ordering::Relaxed);
                let _ = self.adds.landing_done(fadd::LandOutcome::Kept, core_now());
                self.sync_held();
                Err(Refusal::Busy)
            }
            Err(Some(run)) => {
                log::warn!("formula-add: the landing runs past {LAND_WAIT_MS} ms: every add waits for it; its outcome is applied to its add when it ends");
                self.land_run = Some(run);
                Err(Refusal::BusyFor(fadd::LANDING_RETRY_MS))
            }
        }
    }

    /// `k` was removed (remotely or on the LAN): its add goes, part files
    /// too (at its landing's end, if one is under way).
    pub(super) fn formula_forget(&mut self, k: &KeyId) {
        if let Some(tag) = self.adds.forget_key(k) {
            remove_parts(&tag);
        }
        self.sync_held();
    }
}
