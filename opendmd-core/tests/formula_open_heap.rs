//! Opening a Formula on a short heap: what it takes at its peak, and that
//! no allocation of it, refused, aborts (the test panel, 1.2.1-rc.1:
//! `/api/play` of a card Formula with 18 KB free asked for a third copy of
//! its compiled file and brought the board down).
//!
//!     cargo test --features psi --test formula_open_heap
//!
//! `OPENDMD_PSB=<a .psb>` runs it on that compiled file instead
//! (`-- --nocapture` prints the peaks).

#![cfg(feature = "psi")]

use opendmd_core::boot::FormulaShow;
use opendmd_core::engine::hand_picked;
use opendmd_core::fx_psi::{self, FormulaLook, Retune};
use opendmd_core::{psi, synth, Canvas, Catalog, DwellPolicy, Engine, FileCatalog, Filter, Mode, ReadSeek, Scheduler, Source};
use std::alloc::{GlobalAlloc, Layout, System};
use std::cell::Cell;
use std::io::{self, Cursor};
use std::time::Duration;

/// Blocks under this are not refused: the fixed-size odds and ends of an
/// open (an error's sentence, a boxed handle, a path's or a title's string),
/// the same however big the Formula. (Just under a list of the program's
/// fused runs as it starts: every list that grows with the program is
/// refused from its first block or its next.)
const SMALL: usize = 88;

/// Counts this thread's bytes, and refuses its allocations of [`SMALL`]
/// bytes or more from the `AT`th on, `RUN` of them.
struct Short;
thread_local! {
    /// The files [`Card`] was asked for.
    static OPENS: Cell<usize> = const { Cell::new(0) };
    static ON: Cell<bool> = const { Cell::new(false) };
    static LIVE: Cell<isize> = const { Cell::new(0) };
    static PEAK: Cell<isize> = const { Cell::new(0) };
    static SEEN: Cell<usize> = const { Cell::new(0) };
    static AT: Cell<usize> = const { Cell::new(usize::MAX) };
    static RUN: Cell<usize> = const { Cell::new(0) };
}

/// Whether this allocation (or growth) to `size` is given.
fn given(size: usize) -> bool {
    if !ON.try_with(Cell::get).unwrap_or(false) || size < SMALL {
        return true;
    }
    let k = SEEN.replace(SEEN.get() + 1);
    k < AT.get() || k - AT.get() >= RUN.get()
}

fn count(by: isize) {
    if ON.try_with(Cell::get).unwrap_or(false) {
        LIVE.set(LIVE.get() + by);
        PEAK.set(PEAK.get().max(LIVE.get()));
    }
}

unsafe impl GlobalAlloc for Short {
    unsafe fn alloc(&self, l: Layout) -> *mut u8 {
        if !given(l.size()) {
            return std::ptr::null_mut();
        }
        count(l.size() as isize);
        unsafe { System.alloc(l) }
    }
    unsafe fn dealloc(&self, p: *mut u8, l: Layout) {
        count(-(l.size() as isize));
        unsafe { System.dealloc(p, l) }
    }
    unsafe fn realloc(&self, p: *mut u8, l: Layout, to: usize) -> *mut u8 {
        if to > l.size() && !given(to) {
            return std::ptr::null_mut();
        }
        count(to as isize - l.size() as isize);
        unsafe { System.realloc(p, l, to) }
    }
}
#[global_allocator]
static A: Short = Short;

/// `f` with its allocations counted, `run` of them from the `at`th refused:
/// what it returned, its peak over what was held before (B), and the
/// allocations it asked for.
fn short<T>(at: usize, run: usize, f: impl FnOnce() -> T) -> (T, isize, usize) {
    LIVE.set(0);
    PEAK.set(0);
    SEEN.set(0);
    AT.set(at);
    RUN.set(run);
    ON.set(true);
    let r = f();
    ON.set(false);
    (r, PEAK.get(), SEEN.get())
}

const GIF: &[u8] = include_bytes!("../../art/Blacksmith.gif");
const GIF_PATH: &str = "/gifs/Originals/Blacksmith.gif";
/// The one sent, the light one on screen before it, and one on the card
/// the player prepared.
const HEAVY: &str = "/formulas/heavy.psi";
const LIGHT: &str = "/formulas/light.psi";

/// The card: files that take no heap of their own beyond their handle.
struct Card(&'static [u8], &'static [u8]);

impl Source for Card {
    fn open(&self, path: &str) -> io::Result<Box<dyn ReadSeek>> {
        OPENS.set(OPENS.get() + 1);
        Ok(Box::new(Cursor::new(match path {
            GIF_PATH => GIF,
            "/formulas/heavy.psb" => self.0,
            "/formulas/light.psb" => self.1,
            _ => return Err(io::ErrorKind::NotFound.into()),
        })))
    }
}

/// A Formula about as big compiled as the one that failed (5,315 B): a
/// table, scenes (their guarded runs are fused), a canvas, a look line.
fn heavy() -> &'static [u8] {
    if let Ok(p) = std::env::var("OPENDMD_PSB") {
        return std::fs::read(p).unwrap().leak();
    }
    let src = include_str!("../../opendmd-web/formulas/neon-city.psi");
    psi::build(src).unwrap_or_else(|e| panic!("{}", e.render(src))).leak()
}

fn light() -> &'static [u8] {
    psi::build("name \"Light\"\nloop 4\ngray(x)").unwrap().leak()
}

fn engine(manifest: &str, psb: &'static [u8]) -> Engine {
    let cat = FileCatalog::build(Cursor::new(manifest.as_bytes().to_vec()), &Filter::new()).unwrap();
    let sched = Scheduler::new(cat.len(), Mode::Sequential, 0);
    let dwell = DwellPolicy {
        min: Duration::from_secs(10),
        max: Duration::from_secs(10),
        min_loops: 0,
    };
    Engine::new(Box::new(cat), sched, dwell, Box::new(Card(psb, light())))
}

const MS: fn(u64) -> Duration = Duration::from_millis;

/// `path` on screen for a second, on the playlist or (`by_hand`) kept.
fn playing(path: &str, by_hand: bool, psb: &'static [u8], c: &mut Canvas) -> Engine {
    let mut e = engine(GIF_PATH, psb);
    e.tick(MS(0), c).unwrap();
    if by_hand {
        e.play_by_hand(path, MS(20)).unwrap();
    }
    for t in 1..50 {
        e.tick(MS(20 * t), c).unwrap();
    }
    assert_eq!(e.now_playing().unwrap().path, path);
    e
}

/// Every allocation of `f` ([`SMALL`] or more) refused in turn, alone and
/// with all after it: `f(at, run)` runs one and says how many it asked for.
fn each_refused(mut f: impl FnMut(usize, usize) -> usize) -> usize {
    let n = f(usize::MAX, 0);
    assert!(n > 0, "nothing asked for: nothing tested");
    for at in 0..n {
        for run in [1, usize::MAX] {
            f(at, run);
        }
    }
    n
}

/// The one compiled file, its program and working memory: never a second
/// copy of the file beside the first (it was three: the file, its base64
/// and the stream made from it, and the last held for as long as the
/// Formula played).
#[test]
fn a_card_formula_opens_with_one_copy_of_its_file() {
    let psb = heavy();
    let mut c = Canvas::new();
    let mut e = playing(LIGHT, true, psb, &mut c);
    let ((), held, _) = short(usize::MAX, 0, || e.drop_current(&mut c));
    assert_eq!(held, 0);
    let (r, peak, _) = short(usize::MAX, 0, || e.play_by_hand(HEAVY, MS(1000)));
    r.unwrap();
    let kept = LIVE.get();
    println!("{} B compiled: {peak} B at its peak, {kept} B held playing", psb.len());
    // What it plays with, and what loading it takes for a moment (4-5 KB on
    // the host, `range::narrow`'s): not the file twice.
    let (fx, plays, _) = short(usize::MAX, 0, || fx_psi::PsiFx::from_bytes(psb, "").unwrap());
    let plays_held = LIVE.get();
    drop(fx);
    let one = psb.len() as isize + 1024;
    assert!(peak <= plays + one, "peak {peak} B: the open alone takes {plays} B, the file {} B", psb.len());
    assert!(kept <= plays_held + 1024, "{kept} B held playing: the Formula itself is {plays_held} B");
}

/// `/api/play` of a card Formula over a GIF and over a Formula kept by
/// hand: refused, it says it is short of memory (503), and what was on
/// screen carries on as the start it was, its dwell and all, or, with no
/// memory for that either, the playlist does.
#[test]
fn a_card_formula_refused_leaves_what_plays() {
    let psb = heavy();
    for (on, by_hand) in [(GIF_PATH, false), (LIGHT, true)] {
        let (mut back, mut gone) = (0, 0);
        let n = each_refused(|at, run| {
            let mut c = Canvas::new();
            let mut e = playing(on, by_hand, psb, &mut c);
            let was = e.now_playing().unwrap();
            let (r, _, n) = short(at, run, || e.play_by_hand(HEAVY, MS(1000)));
            let now = e.now_playing();
            match (&r, now) {
                (Ok(()), Some(p)) => assert_eq!(p.path, HEAVY),
                (Err(err), Some(p)) => {
                    assert!(fx_psi::is_no_memory(err) || err.to_string() == fx_psi::NO_CANVAS, "{at}/{run}: {err}");
                    assert_eq!((&p.path, p.ordinal), (&was.path, was.ordinal), "{at}/{run}");
                    back += 1;
                }
                (Err(err), None) => {
                    assert!(fx_psi::is_no_memory(err) || err.to_string() == fx_psi::NO_CANVAS, "{at}/{run}: {err}");
                    assert!(run > 1, "allocation {at} refused alone took what was playing off");
                    gone += 1;
                }
                (Ok(()), None) => panic!("{at}/{run}: nothing on screen"),
            }
            // It goes on playing: past the dwell if it was kept.
            let on_now = e.now_playing().map(|p| p.path);
            for t in 0..600 {
                e.tick(MS(1000 + 20 * t), &mut c).unwrap();
            }
            if by_hand && r.is_err() && on_now.is_some() {
                assert_eq!(e.now_playing().map(|p| p.path), on_now, "{at}/{run}: still kept");
            }
            assert!(e.now_playing().is_some());
            n
        });
        println!("over {on}: {n} allocations, {back} refusals with it back on screen, {gone} on to the playlist");
        assert!(back > 0);
    }
}

/// What a refused play costs the display, which waits on each open (330 ms
/// for an original in a big folder): with a look's buffers to give (`room`)
/// or not, the Formula's file twice at most and what was playing once, and
/// the look asked once at most, before the second try. With the memory the
/// look gives being enough, nothing is put back.
#[test]
fn a_refused_play_opens_no_more_than_it_must() {
    let psb = heavy();
    for on in [GIF_PATH, LIGHT] {
        let (mut most, mut saved) = (0, 0);
        for look in [false, true] {
            each_refused(|at, run| {
                let mut c = Canvas::new();
                let mut e = playing(on, on != GIF_PATH, psb, &mut c);
                OPENS.set(0);
                let mut asked = 0;
                let (r, _, n) = short(at, run, || {
                    e.play_making_room(HEAVY, MS(1000), Some(hand_picked()), &mut || {
                        asked += 1;
                        if look {
                            RUN.set(0); // (its memory: nothing is refused from here)
                        }
                        look
                    })
                });
                assert!(asked <= 1, "{on}: {at}/{run}: asked {asked} times");
                let opens = OPENS.get();
                if look {
                    // (Its path's copy, refused first of all, opens nothing.)
                    assert!(r.is_ok() || opens == 0, "{on}: {at}/{run}");
                    assert!(opens <= 2, "{on}: {at}/{run}: {opens} opens");
                    saved += asked;
                } else if r.is_err() {
                    assert!(opens <= 3, "{on}: {at}/{run}: {opens} opens");
                    most = most.max(opens);
                }
                n
            });
        }
        assert!(saved > 0, "{on}: the look made room");
        assert!(most >= 2, "{on}: the Formula, and what was playing again");
    }
    // A look that gives too little: still one more try, one put back.
    let mut c = Canvas::new();
    let mut e = playing(GIF_PATH, false, psb, &mut c);
    let ordinal = e.now_playing().unwrap().ordinal;
    OPENS.set(0);
    let mut asked = 0;
    let (r, _, _) = short(0, usize::MAX, || {
        e.play_making_room(HEAVY, MS(1000), None, &mut || {
            asked += 1;
            AT.set(SEEN.get());
            RUN.set(1); // (the second try's first block, and no more)
            true
        })
    });
    assert!(fx_psi::is_no_memory(&r.unwrap_err()));
    assert_eq!((asked, OPENS.get()), (1, 3), "the Formula twice, the GIF once");
    assert_eq!(e.now_playing().unwrap().ordinal, ordinal, "put back");
}

/// A Formula over one on screen (in place), nothing for it anywhere but a
/// look: asked once, whatever was refused, and the one on screen stays or
/// is put back.
#[test]
fn a_refused_retune_asks_the_look_once() {
    let inline = fx_psi::path_of(heavy(), "a=0.5");
    for look in [false, true] {
        let mut given = 0;
        each_refused(|at, run| {
            let mut c = Canvas::new();
            let mut e = playing(LIGHT, true, heavy(), &mut c);
            OPENS.set(0);
            let mut asked = 0;
            let (r, _, n) = short(at, run, || {
                e.retune_making_room(&inline, MS(1000), Some(hand_picked()), Retune::Play, &mut || {
                    asked += 1;
                    if look {
                        RUN.set(0);
                    }
                    look
                })
                .expect("a Formula over a Formula")
            });
            assert!(asked <= 1 && OPENS.get() <= 1, "{at}/{run}: asked {asked}, {} opens", OPENS.get());
            // (Its path's copy, refused first of all, asks for nothing.)
            assert!(!look || r.is_ok() || asked == 0, "{at}/{run}");
            assert!(run > 1 || e.now_playing().is_some(), "{at}");
            given += asked;
            n
        });
        assert!(given > 0);
    }
}

/// The bytes the editor sent (`/api/play/formula`) and an inline Formula,
/// over a GIF and over a Formula (in place).
#[test]
fn a_sent_and_an_inline_formula_refused_never_abort() {
    let psb = heavy();
    synth::set_sent(Some((psb.to_vec(), 1)));
    let inline = fx_psi::path_of(light(), "a=0.5");
    for on in [GIF_PATH, LIGHT] {
        for path in [synth::SENT, inline.as_str()] {
            each_refused(|at, run| {
                let mut c = Canvas::new();
                let mut e = playing(on, on != GIF_PATH, psb, &mut c);
                let (r, _, n) = short(at, run, || {
                    e.retune(path, MS(1000), Some(hand_picked()), Retune::Play)
                        .unwrap_or_else(|| e.play_by_hand(path, MS(1000)))
                });
                if let Err(err) = &r {
                    assert!(fx_psi::is_no_memory(err) || err.to_string() == fx_psi::NO_CANVAS, "{at}/{run}: {err}");
                    assert!(run > 1 || e.now_playing().is_some(), "{at}: {path}");
                }
                for t in 0..5 {
                    e.tick(MS(1000 + 20 * t), &mut c).unwrap();
                }
                n
            });
        }
    }
    // The sent one on screen: put back when another play is refused (its
    // file's bytes, the first ask of its size), not when another one sent
    // is: its own bytes went for those.
    let mut c = Canvas::new();
    let mut e = playing(synth::SENT, true, psb, &mut c);
    e.play_by_hand(LIGHT, MS(1000)).unwrap();
    e.play_by_hand(synth::SENT, MS(1010)).unwrap();
    let (_, _, n) = short(usize::MAX, 0, || e.play_by_hand(HEAVY, MS(1020)));
    let (mut back, mut on) = (0, 0);
    for at in 0..n {
        for (path, was) in [(HEAVY, &mut back), (synth::SENT, &mut on)] {
            e.play_by_hand(synth::SENT, MS(1100)).unwrap();
            let start = e.now_playing().unwrap().ordinal;
            let (r, _, _) = short(at, 1, || e.play_by_hand(path, MS(1200)));
            if r.is_err() {
                *was += usize::from(e.now_playing().is_some_and(|p| p.path == synth::SENT && p.ordinal == start));
            }
        }
    }
    assert!(back > 0, "put back");
    assert_eq!(on, 0, "not with another's bytes");
    synth::set_sent(None);
}

/// A playlist's Formula with no memory to open is skipped, as a file that
/// will not open is.
#[test]
fn a_playlists_formula_refused_is_skipped() {
    let psb = heavy();
    let list = format!("{HEAVY}\n{GIF_PATH}\n");
    each_refused(|at, run| {
        let mut c = Canvas::new();
        let mut e = engine(&list, psb);
        // (The GIF after it has the heap again.)
        let run = run.min(1);
        let (r, _, n) = short(at, run, || e.tick(MS(0), &mut c).map(|_| ()));
        r.unwrap();
        let on = e.now_playing().unwrap().path;
        assert!(on == HEAVY || on == GIF_PATH, "{on}");
        n
    });
}

/// The look, a GIF's own Formula and the start-up show, from their files'
/// bytes: refused, they say so (and are tried again a second later).
#[test]
fn a_look_and_the_show_refused_say_so() {
    let look = psi::build("name \"L\"\nlook screen 40\nloop 4\ndraw {\ndot(0.5, 0.5)\n}\ngray(ink + x)").unwrap();
    let src = include_str!("gif-formula/Blacksmith-cues.psi");
    let cues = psi::build(src).unwrap_or_else(|e| panic!("{}", e.render(src)));
    let inline = fx_psi::path_of(&look, "");
    let retried = |r: Result<(), psi::Error>, what: &str| {
        if let Err(e) = r {
            assert!(fx_psi::look_retry(&e).is_some() || e.msg == fx_psi::NO_CANVAS, "{what}: {}", e.msg);
        }
    };
    type Open<'a> = (&'a str, &'a dyn Fn() -> Result<(), psi::Error>);
    let heavy = heavy();
    let opens: [Open; 7] = [
        ("effect", &|| fx_psi::PsiFx::from_bytes(heavy, "a=1").map(drop)),
        ("read", &|| fx_psi::read_psb(Cursor::new(&look[..])).map(drop).map_err(|e| psi::Error { start: 0, end: 0, msg: e.to_string() })),
        ("look", &|| FormulaLook::from_bytes(&look, "a=1").map(drop)),
        ("inline look", &|| FormulaLook::from_path(&inline).map(drop)),
        ("a GIF's", &|| FormulaLook::for_gif(&cues).map(drop)),
        ("show", &|| FormulaShow::from_bytes(&look, "").map(drop)),
        ("inline show", &|| FormulaShow::open(&inline).map(drop)),
    ];
    for (what, open) in opens {
        each_refused(|at, run| {
            let (r, _, n) = short(at, run, open);
            if at == usize::MAX {
                r.as_ref().unwrap_or_else(|e| panic!("{what}: {}", e.msg));
            }
            retried(r, what);
            n
        });
    }
}
