//! A compile under the host's guard (`set_guard`, as the panel's) never asks
//! for a block past what the guard allows outside it: random garbage and
//! oversized sprites end as errors (often "short of memory"), never as an
//! allocation the guard did not see (which on the panel would abort the
//! board). Allocations past `LIMIT` while armed fail the test.
use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering::Relaxed};

const LIMIT: usize = 48 * 1024;
static ARMED: AtomicBool = AtomicBool::new(false);
static OVER: AtomicUsize = AtomicUsize::new(0);

struct Watch;
unsafe impl GlobalAlloc for Watch {
    unsafe fn alloc(&self, l: Layout) -> *mut u8 {
        if ARMED.load(Relaxed) && l.size() > LIMIT {
            OVER.store(l.size(), Relaxed);
        }
        unsafe { System.alloc(l) }
    }
    unsafe fn dealloc(&self, p: *mut u8, l: Layout) {
        unsafe { System.dealloc(p, l) }
    }
    unsafe fn alloc_zeroed(&self, l: Layout) -> *mut u8 {
        if ARMED.load(Relaxed) && l.size() > LIMIT {
            OVER.store(l.size(), Relaxed);
        }
        unsafe { System.alloc_zeroed(l) }
    }
    unsafe fn realloc(&self, p: *mut u8, l: Layout, n: usize) -> *mut u8 {
        if ARMED.load(Relaxed) && n > LIMIT {
            OVER.store(n, Relaxed);
        }
        unsafe { System.realloc(p, l, n) }
    }
}
#[global_allocator]
static A: Watch = Watch;

fn guard(bytes: usize) -> bool {
    bytes <= LIMIT
}

fn compile(src: &str) {
    OVER.store(0, Relaxed);
    ARMED.store(true, Relaxed);
    let r = opendmd_psi::build(src);
    ARMED.store(false, Relaxed);
    if std::env::var_os("GUARD_FUZZ_SAY").is_some() {
        eprintln!("{:?}", r.as_ref().map(|b| b.len()).map_err(|e| &e.msg));
    }
    let over = OVER.load(Relaxed);
    assert!(over == 0, "an unguarded block of {over} B for {:?}", &src[..src.len().min(80)]);
}

#[test]
fn garbage_and_oversized_sprites_stay_within_the_guard() {
    opendmd_psi::set_guard(Some(guard));
    // Oversized sprites: one very wide row, very many rows, many frames.
    compile(&format!("sprite s {{\n  key . 0, X 1\n  {}\n}}\ngray(s[px, py])\n", "X".repeat(30_000)));
    // (One ~30 KB first row, 64 frames of a row each: sized by the first row before its check.)
    compile(&format!("sprite s[64] {{\n  key . 0, X 1\n  {}\n{}}}\ngray(s[0][px, py])\n", "X".repeat(30_000), "  X\n".repeat(63)));
    compile(&format!("sprite s {{\n  key . 0, X 1\n{}}}\ngray(s[px, py])\n", "  X.\n".repeat(20_000)));
    compile(&format!("sprite s[64] {{\n  key . 0, X 1\n{}}}\ngray(s[0][px, py])\n", "  XX\n".repeat(64 * 33)));
    compile(&format!("table t = {}\ngray(t[0])\n", "1, ".repeat(9_000) + "1"));
    // Random garbage from the language's own characters (a fixed seed).
    let alphabet = b"abcxyzpt0123456789.,;:()[]{}+-*/%<>=!?&| \n\t#\"'sprite key draw table if else for loop gray rgb sin";
    let mut x: u64 = 0x9e37_79b9_7f4a_7c15;
    for k in 0..400 {
        let len = 200 + (k * 97) % 6000;
        let mut s = String::with_capacity(len);
        for _ in 0..len {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            s.push(alphabet[(x % alphabet.len() as u64) as usize] as char);
        }
        compile(&s);
    }
    opendmd_psi::set_guard(None);
}
