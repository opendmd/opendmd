//! The card index on a heap in crumbs (feature `emu-oom-test`, `make
//! emu-oom`; never in a release): `fatidx`'s loads, opens, notes and a
//! build's last step, each run with the largest free block held under a
//! limit, from one nothing fits in to one everything does, so that each
//! allocation on the way fails in turn. What it must answer is "done" or
//! "out of memory": never another error (a card fault, to `sdhealth`), a
//! `/cache` taken for missing, an index dropped or trusted wrongly, or an
//! abort. Logged as `oom-test: index …` for tools/emu/oom_lane.py.

use super::*;

/// The heap held in pieces under a limit.
struct Crumbs {
    held: Vec<Vec<u8>>,
    /// Squeezes that left a block of the limit or more.
    missed: u32,
}

impl Crumbs {
    /// Room for the list, taken while there is heap.
    fn new() -> Crumbs {
        Crumbs { held: Vec::with_capacity(400), missed: 0 }
    }

    fn take(&mut self, n: usize) -> bool {
        let mut b = Vec::new();
        let ok = self.held.len() < self.held.capacity() && b.try_reserve_exact(n).is_ok();
        if ok {
            self.held.push(b);
        }
        ok
    }

    /// Every free block under `limit`, with up to 12 KB free in all: the
    /// bulk first, then the rest in blocks of nearly `limit`, every second
    /// one (by address, so that no two holes meet) given back. The largest
    /// block then free (`limit` or more: it did not work).
    fn squeeze(&mut self, limit: usize) -> usize {
        while crate::state::free_heap() > 24 * 1024 && crate::state::largest_free_block() > 4096 {
            if !self.take((crate::state::largest_free_block() / 2).min(crate::state::free_heap() as usize - 20 * 1024)) {
                break;
            }
        }
        let from = self.held.len();
        while crate::state::largest_free_block() >= limit && self.take(limit - 24) {}
        let blocks = &mut self.held[from..];
        blocks.sort_unstable_by_key(|b| b.as_ptr() as usize);
        for hole in blocks.iter_mut().step_by(2) {
            if crate::state::free_heap() >= 12 * 1024 {
                break;
            }
            *hole = Vec::new();
        }
        // (A hole met a scrap beside it: filled again.)
        while crate::state::largest_free_block() >= limit && self.take(limit - 24) {}
        let largest = crate::state::largest_free_block();
        self.missed += (largest >= limit) as u32;
        largest
    }

    fn release(&mut self) {
        self.held.clear();
    }
}

/// `Ok(true)` done, `Ok(false)` out of memory (as a kind or as FatFs's
/// errno); any other error is the finding.
fn sorted<T>(r: io::Result<T>) -> Result<bool, io::Error> {
    match r {
        Ok(_) => Ok(true),
        Err(e) if e.kind() == io::ErrorKind::OutOfMemory || e.raw_os_error() == Some(sys::ENOMEM as i32) => Ok(false),
        Err(e) => Err(e),
    }
}

/// How often each step was done, and how often short of memory.
#[derive(Default)]
struct Tally {
    done: u32,
    short: u32,
    bad: u32,
}

impl Tally {
    fn add(&mut self, what: &str, limit: usize, r: Result<bool, io::Error>) {
        match r {
            Ok(true) => self.done += 1,
            Ok(false) => self.short += 1,
            Err(e) => self.bad(what, limit, &e.to_string()),
        }
    }

    fn bad(&mut self, what: &str, limit: usize, why: &str) {
        self.bad += 1;
        log::error!("oom-test: index BAD: {what}, blocks under {limit} B: {why}");
    }

    fn say(&self, what: &str) {
        log::info!("oom-test: index {what}: {} done, {} short of memory, {} bad", self.done, self.short, self.bad);
    }
}

/// A GIF of the card's: the first of the first folder that has one.
fn a_gif() -> Option<String> {
    for d in fs::read_dir("/sdcard/gifs").ok()?.flatten() {
        for f in fs::read_dir(d.path()).into_iter().flatten().flatten() {
            let p = f.path().to_string_lossy().into_owned();
            if p.to_ascii_lowercase().ends_with(".gif") {
                return Some(p);
            }
        }
    }
    None
}

/// The whole build but its last step, on a heap as it is.
fn job() -> io::Result<Box<Job>> {
    abort_job();
    BUILT_MS.store(uptime_ms(), Relaxed);
    DELTA_OVERFLOWED.store(false, Relaxed);
    let mut job = Job::new(false)?;
    job.ignore_quiet = true;
    BUILDING.store(true, Relaxed);
    while !job.slice(uptime_ms().wrapping_add(1 << 30))? {
        std::thread::sleep(Duration::from_millis(5));
    }
    Ok(job)
}

/// The heap [`finish`] squeezes once it has let its job go, and the limit
/// (0: it does not).
static HEAP: Mutex<Option<Crumbs>> = Mutex::new(None);
static IN_FINISH: AtomicU32 = AtomicU32::new(0);

/// In [`finish`], its job's memory given back.
pub fn in_finish() {
    let limit = IN_FINISH.swap(0, Relaxed) as usize;
    if let (true, Some(heap)) = (limit > 0, HEAP.lock().unwrap().as_mut()) {
        heap.squeeze(limit);
    }
}

/// Run on a task of its own, the network worker (whose [`tick`] this
/// must not meet) waiting for it, and playback paused.
pub fn check() {
    let Some(gif) = a_gif() else {
        log::error!("oom-test: index BAD: no GIF on the card");
        return;
    };
    let mut heap = Crumbs::new();
    // An index of this boot's, to load and look up in.
    match job() {
        Ok(j) => finish(j),
        Err(e) => log::error!("oom-test: index BAD: no build on a whole heap: {e}"),
    }
    let limits = || (96..=1600).step_by(94).chain([2048, 3072, 4096, 6144]);

    let mut t = Tally::default();
    for limit in limits() {
        heap.squeeze(limit);
        let r = load(INDEX);
        heap.release();
        t.add("load", limit, sorted(r));
    }
    t.say("load");

    let mut t = Tally::default();
    for limit in limits() {
        heap.squeeze(limit);
        let r = roots();
        heap.release();
        if matches!(r, Ok((_, None)) | Ok((None, _))) {
            t.bad("roots", limit, "a directory that is there taken for missing");
        } else {
            t.add("roots", limit, sorted(r));
        }
    }
    t.say("roots");

    let mut t = Tally::default();
    for limit in limits() {
        heap.squeeze(limit);
        let by_path = open_path_raw(&gif).map(drop);
        let by_index = indexed(&gif).map(|r| r.map(drop));
        heap.release();
        t.add("open by path", limit, sorted(by_path));
        if let Some(r) = by_index {
            t.add("open by index", limit, sorted(r));
        }
    }
    t.say("open");

    // Written again after it went, the note taken on a short heap: found
    // after, or not known, never "gone".
    let mut t = Tally::default();
    for limit in limits() {
        note_gone(&gif);
        DELTA_OVERFLOWED.store(false, Relaxed);
        heap.squeeze(limit);
        note_written(&gif);
        heap.release();
        let lost = DELTA_OVERFLOWED.load(Relaxed);
        match indexed(&gif) {
            Some(Err(e)) => t.bad("note", limit, &e.to_string()),
            None if !lost => t.bad("note", limit, "no record, and nothing said to be lost"),
            _ => match open(&gif) {
                Ok(_) => t.add("note", limit, Ok(!lost)),
                Err(e) => t.bad("note", limit, &e.to_string()),
            },
        }
    }
    t.say("note");

    // A build's last step: its index in place, or left for the next look
    // (`tick`), or dropped and said to be (its files could not be renamed).
    let mut t = Tally::default();
    let mut rebuilds = 0;
    for limit in [96, 200, 300, 420, 560, 640, 700, 850, 1000, 1150, 1300, 2048, 6144] {
        let j = match job() {
            Ok(j) => j,
            Err(e) => {
                t.bad("build", limit, &e.to_string());
                continue;
            }
        };
        IN_FINISH.store(limit as u32, Relaxed);
        *HEAP.lock().unwrap() = Some(heap);
        finish(j);
        heap = HEAP.lock().unwrap().take().unwrap();
        heap.release();
        let state = LOADED.lock().unwrap().as_ref().map(Option::is_some);
        let (built, dirty, failed) = (BUILT_THIS_BOOT.load(Relaxed), DIRTY.load(Relaxed), FAILED.load(Relaxed));
        log::info!("oom-test: index finish under {limit} B: loaded {state:?}, built {built}, dirty {dirty}, failed {failed}");
        match state {
            Some(false) if !built && dirty && failed => {
                rebuilds += 1;
                t.short += 1;
                continue;
            }
            Some(false) => {
                t.bad("finish", limit, "no index, and no build to come");
                continue;
            }
            None if built => t.short += 1,
            None => t.bad("finish", limit, "left for later, but not as this boot's"),
            Some(true) => t.done += 1,
        }
        tick();
        if !LOADED.lock().unwrap().as_ref().is_some_and(Option::is_some) {
            t.bad("finish", limit, "the index did not load once there was heap");
        }
        match indexed(&gif) {
            Some(Ok(_)) => {}
            Some(Err(e)) => t.bad("finish", limit, &e.to_string()),
            None => t.bad("finish", limit, "the GIF is not found in the new index"),
        }
        abort_job();
    }
    t.say("finish");
    // Left as a boot would: a whole index.
    let end = job().map(finish);
    if heap.missed > 0 {
        log::error!("oom-test: index BAD: {} squeezes did not hold", heap.missed);
    }
    log::info!("oom-test: index checked ({rebuilds} finishes left to a new build; the last build {})", if end.is_ok() { "good" } else { "BAD" });
}
