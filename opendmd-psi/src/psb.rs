//! A compiled Formula as bytes: what the browser (or the firmware's build,
//! or the `psi` command) hands the player, which never compiles.
//!
//! **Why.** The compiler is ~110 KB of the firmware and needs 12 KB of
//! stack and up to ~40 KB of heap while it runs; the browser compiles
//! every Formula for its preview anyway. So the player gets a program
//! ([`encode`]), checks it ([`verify`]: it comes over the network, and the
//! JIT makes machine code from it), and only then finishes it for itself
//! ([`Program::finish`]: the narrowed steps, the fused runs and the lane
//! loops, which it works out from the program and never takes on trust).
//!
//! **The format** (little-endian):
//!
//! ```text
//! "PSB" ABI(u8)  flags(u8: bit 0, a look program follows; bit 1, the
//!                       programs declare controls or a look: their meta;
//!                       bit 2, they read built-in inputs: their list;
//!                       bit 3, the Formula has cues: their list)
//! name_len(u8) name(UTF-8, ≤ 60)
//! [cues]                                                  (with flag bit 3)
//! program [look program]
//! cues    = n(u8: 1 to 4)  n × (len(u8: 1 to 8)  len × frame(u16, ≤ 4,095))
//! program = len(u16) header ops init tables paint store meta ins   (len: the bytes after it)
//! header  = frame_end draw_end row_end pixel_end (u16 each)
//!           n_scalars regs uses frame_ms (u8 each)  loop_ms(u32)
//! ops     = pixel_end × (code d a b c)
//! init    = (n_scalars − 9) × i32   (the inputs' slots are always 0)
//! tables  = lo(u16)  lo × i32 (from 0; up to 1,024)
//! paint   = n(u8)  n × u32 (the paint palette from entry 0)
//! store   = n(u8)  n × 32 × u32 (the palette store from slot 0)
//! meta    = kind[3] look amount (u8)  lo[3] hi[3] def[3] (i32)   (with flag bit 1)
//! ins     = n base (u8)  n × key (u8: `world::input_byte`)       (with flag bit 2)
//! ```
//!
//! ABI 3 (after 1.0.0-beta.14): the store of tables and sprites holds 1,024
//! numbers (a `TAB`'s and an `SPR`'s place byte counts fours:
//! `program::store_at`), and the built-in inputs (`ins`, flag bit 2).
//!
//! ABI 4 (after 1.1.0-beta.5): sprites with frames (`sprite NAME[n] {`):
//! a sprite's header word carries `frames − 1` in bits 25..=30 and its rows
//! are every frame's, and `spr`'s paint takes a fifth value, the frame (0
//! for a plain sprite, whose store words are as before).
//!
//! ABI 5 (after 1.1.0): cues (`cue strike = 4, 12`), frames of a GIF's
//! own Formula's GIF, read as built-in inputs `world::CUE_FIRST + k` (keys
//! an ABI 4 player does not know).
//!
//! A program is *portable*: laid out by the compiler but not narrowed or
//! fused, and with no lane-loop marks (every `FOR`'s `c` 0). [`ABI`]
//! changes whenever what a program means does; a player refuses another
//! ABI's bytes, and the web app prepares the Formula again.

use crate::fixed;
use crate::meta::Meta;
use crate::program::{
    code, is_lane, lane_no, Op, Prog, LANES, L_REG0, MAX_OPS, MAX_PALETTES, MAX_SCALARS,
    MAX_TABLE, REGS, S_FIRST_FREE, TWEEN_TEMPS, TW_HIGH, TW_LOW, USER_PALETTES, WIDE,
};
use alloc::string::String;
use alloc::vec::Vec;

/// The program format and the meaning of its steps. Bumped with any change
/// to either; the web app reads the player's from `/api/status`
/// (`psi_abi`) and the www pack carries the compiler that writes it.
pub const ABI: u8 = 5;

const MAGIC: &[u8; 3] = b"PSB";
const F_LOOK: u8 = 1;
const F_META: u8 = 2;
const F_INS: u8 = 4;
const F_CUES: u8 = 8;
/// A Formula's name: 60 characters (the compiler's `MAX_NAME_TEXT`), so
/// at most this many bytes.
pub const MAX_NAME: usize = 240;

/// Why bytes are not a program the player can play.
pub type Refusal = &'static str;

/// Not a compiled Formula at all.
pub const NOT_PSB: Refusal = "not a compiled Formula";
/// Compiled for another version of the player.
pub const OTHER_ABI: Refusal =
    "this Formula was prepared for another version of OpenDMD: the display prepares it again shortly after it starts";
/// A damaged compiled file (a cut write, a stray edit).
pub const DAMAGED: Refusal = "a damaged Formula: the display prepares it again shortly after it starts";
/// ABI 0: the player's mark for a Formula it could not compile (the
/// firmware's `card_formulas`).
pub const MARKED: Refusal = "this Formula does not compile: open it in the editor to see why";
/// ABI 0 with a `T` after the mark: the player's note for a Formula whose
/// compile took too long on the display (prepared by the web app instead).
pub const SLOW: Refusal = "this Formula takes too long to prepare on the display: open Formulas in the web app to prepare it";

/// The program was loaded into a store too small for its numbers (a
/// caller's mistake: [`store_needed`] says how big).
pub const SMALL_STORE: Refusal = "a Formula's tables don't fit the store it was loaded into";
/// The heap had no block for the program.
pub const NO_HEAP: Refusal = "not enough memory for this Formula right now";

/// The numbers program `which` of `b` keeps in its store (tables, sprites
/// and texts): a [`Prog`] for it needs [`crate::store_words`] of this
/// ([`load_boxed`] makes one).
pub fn store_needed(b: &[u8], which: Which) -> Result<usize, Refusal> {
    let body = body(b, which)?;
    let mut r = Reader { b: body, at: 0 };
    // The header: the four section ends (the steps' count last), the
    // scalars' count, three bytes, the loop; then the steps and the init.
    let h = r.take(16)?;
    let n = u16::from_le_bytes([h[6], h[7]]) as usize;
    let ns = h[8] as usize;
    r.take(n * 5)?;
    r.take(ns.saturating_sub(S_FIRST_FREE as usize) * 4)?;
    let lo = r.u16()? as usize;
    if lo > MAX_TABLE {
        return Err(NOT_PSB);
    }
    Ok(lo)
}

/// Program `which` of `b` in a [`Prog`] of the store it needs, on the heap:
/// loaded, checked and finished ([`load_into`]).
pub fn load_boxed(b: &[u8], which: Which) -> Result<alloc::boxed::Box<Prog>, Refusal> {
    let mut p = Prog::try_boxed(store_needed(b, which)?).ok_or(NO_HEAP)?;
    load_into(b, which, &mut p)?;
    Ok(p)
}

/// Program `which`'s bytes in `b` (after its length).
fn body(b: &[u8], which: Which) -> Result<&[u8], Refusal> {
    let (flags, _, at) = head(b)?;
    let mut r = Reader { b, at };
    let len = r.u16()? as usize;
    let play = r.take(len)?;
    if which == Which::Look && flags & F_LOOK != 0 {
        let len = r.u16()? as usize;
        return r.take(len);
    }
    Ok(play)
}

/// Which program of a file to load.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Which {
    /// The Formula as it plays on its own.
    Play,
    /// As the panel's look (its `look` line's blend and amount composed
    /// in): the play program when the file has no look program of its own.
    Look,
}

/// The bytes for a Formula: its `name` and its programs (portable: see the
/// module's docs; [`crate::compile_portable`] makes them).
// (The writer runs only after a compile: for size on the ESP32, like the
// compiler; the reader below keeps the crate's speed.)
#[cfg_attr(target_arch = "xtensa", optimize(size))]
pub fn encode(name: &str, play: &Prog, look: Option<&Prog>) -> Vec<u8> {
    let mut o = Vec::with_capacity(1024);
    write(&mut o, name, play, look);
    o
}

/// [`encode`], its one block reserved first (counted exactly): `None`
/// when the heap can't give it (the panel's compile, short of memory,
/// instead of an abort).
#[cfg_attr(target_arch = "xtensa", optimize(size))]
pub fn try_encode(name: &str, play: &Prog, look: Option<&Prog>) -> Option<Vec<u8>> {
    let mut n = Count(0);
    write(&mut n, name, play, look);
    #[cfg(feature = "compiler")]
    if !crate::compile::guard_ok(n.0) {
        return None;
    }
    let mut o = Vec::new();
    o.try_reserve_exact(n.0).ok()?;
    write(&mut o, name, play, look);
    Some(o)
}

/// Where [`write`] puts the bytes: a list, or a count of them.
trait Sink {
    fn put(&mut self, b: &[u8]);
    fn at(&self) -> usize;
    fn patch(&mut self, at: usize, b: [u8; 2]);
    fn push(&mut self, b: u8) {
        self.put(&[b]);
    }
    fn extend_from_slice(&mut self, b: &[u8]) {
        self.put(b);
    }
}
impl Sink for Vec<u8> {
    fn put(&mut self, b: &[u8]) {
        Vec::extend_from_slice(self, b);
    }
    fn at(&self) -> usize {
        self.len()
    }
    fn patch(&mut self, at: usize, b: [u8; 2]) {
        self[at..at + 2].copy_from_slice(&b);
    }
}
struct Count(usize);
impl Sink for Count {
    fn put(&mut self, b: &[u8]) {
        self.0 += b.len();
    }
    fn at(&self) -> usize {
        self.0
    }
    fn patch(&mut self, _: usize, _: [u8; 2]) {}
}

#[cfg_attr(target_arch = "xtensa", optimize(size))]
fn write(o: &mut dyn Sink, name: &str, play: &Prog, look: Option<&Prog>) {
    o.extend_from_slice(MAGIC);
    o.push(ABI);
    let meta =
        *play.meta() != Meta::default() || look.is_some_and(|l| *l.meta() != Meta::default());
    let ins = play.ins.n != 0 || look.is_some_and(|l| l.ins.n != 0);
    let cues = &play.cues;
    o.push(
        if look.is_some() { F_LOOK } else { 0 }
            | if meta { F_META } else { 0 }
            | if ins { F_INS } else { 0 }
            | if cues.is_empty() { 0 } else { F_CUES },
    );
    let cut = name
        .char_indices()
        .nth(60)
        .map_or(name.len(), |(i, _)| i)
        .min(MAX_NAME);
    o.push(cut as u8);
    o.extend_from_slice(&name.as_bytes()[..cut]);
    if !cues.is_empty() {
        let n = (cues.n as usize).min(crate::world::MAX_CUES);
        o.push(n as u8);
        for k in 0..n {
            let f = cues.frames(k);
            o.push(f.len() as u8);
            for v in f {
                o.extend_from_slice(&v.to_le_bytes());
            }
        }
    }
    put_program(o, play, meta, ins);
    if let Some(l) = look {
        put_program(o, l, meta, ins);
    }
}

#[cfg_attr(target_arch = "xtensa", optimize(size))]
fn put_program(o: &mut dyn Sink, p: &Prog, meta: bool, ins: bool) {
    let at = o.at();
    o.extend_from_slice(&[0, 0]);
    for v in [p.frame_end, p.draw_end, p.row_end, p.pixel_end] {
        o.extend_from_slice(&v.to_le_bytes());
    }
    // (The player's paint-only mark is its own to make, as a lane loop's.)
    o.extend_from_slice(&[p.n_scalars, p.regs, p.uses & !crate::program::PAINT_ONE, p.frame_ms]);
    o.extend_from_slice(&p.loop_ms.to_le_bytes());
    for op in &p.ops[..(p.pixel_end as usize).min(MAX_OPS)] {
        // A lane loop's mark is the player's to make.
        let c = if op.code == code::FOR {
            op.c & !LANES
        } else {
            op.c
        };
        o.extend_from_slice(&[op.code, op.d, op.a, op.b, c]);
    }
    debug_assert!(p.init[..S_FIRST_FREE as usize].iter().all(|&v| v == 0));
    for v in &p.init[S_FIRST_FREE as usize..(p.n_scalars as usize).min(MAX_SCALARS)] {
        o.extend_from_slice(&v.to_le_bytes());
    }
    let lo = p.tables.iter().rposition(|&v| v != 0).map_or(0, |k| k + 1);
    o.extend_from_slice(&(lo as u16).to_le_bytes());
    for v in &p.tables[..lo] {
        o.extend_from_slice(&v.to_le_bytes());
    }
    let np = p.paint.iter().rposition(|&c| c != 0).map_or(0, |k| k + 1);
    o.push(np as u8);
    for c in &p.paint[..np] {
        o.extend_from_slice(&c.to_le_bytes());
    }
    let ns = p
        .pals
        .iter()
        .rposition(|&c| c != 0)
        .map_or(0, |k| k / 32 + 1);
    o.push(ns as u8);
    for c in &p.pals[..32 * ns] {
        o.extend_from_slice(&c.to_le_bytes());
    }
    let m = &p.meta;
    if meta {
        o.extend_from_slice(&m.kind);
        o.push(m.look);
        o.push(m.amount);
        for v in m.lo.iter().chain(&m.hi).chain(&m.def) {
            o.extend_from_slice(&v.to_le_bytes());
        }
    }
    if ins {
        let n = (p.ins.n as usize).min(crate::program::MAX_INS);
        o.push(n as u8);
        o.push(p.ins.base);
        o.extend_from_slice(&p.ins.keys[..n]);
    }
    let len = (o.at() - at - 2) as u16;
    o.patch(at, len.to_le_bytes());
}

struct Reader<'a> {
    b: &'a [u8],
    at: usize,
}

impl<'a> Reader<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8], Refusal> {
        let s = self
            .b
            .get(self.at..self.at.checked_add(n).ok_or(NOT_PSB)?)
            .ok_or(NOT_PSB)?;
        self.at += n;
        Ok(s)
    }
    fn u8(&mut self) -> Result<u8, Refusal> {
        Ok(self.take(1)?[0])
    }
    fn u16(&mut self) -> Result<u16, Refusal> {
        let s = self.take(2)?;
        Ok(u16::from_le_bytes([s[0], s[1]]))
    }
    fn u32(&mut self) -> Result<u32, Refusal> {
        let s = self.take(4)?;
        Ok(u32::from_le_bytes([s[0], s[1], s[2], s[3]]))
    }
    fn i32(&mut self) -> Result<i32, Refusal> {
        Ok(self.u32()? as i32)
    }
}

/// The header: (its flags, its name, where its first program starts);
/// its cues, when it has them, are read past ([`cues`]).
fn head(b: &[u8]) -> Result<(u8, &str, usize), Refusal> {
    let (flags, name, at, _) = head_cues(b)?;
    Ok((flags, name, at))
}

/// [`head`] and the cues.
fn head_cues(b: &[u8]) -> Result<(u8, &str, usize, crate::world::Cues), Refusal> {
    if b.len() < 6 || &b[..3] != MAGIC {
        return Err(NOT_PSB);
    }
    if b[3] == 0 {
        return Err(if b.len() == 13 && b[12] == b'T' { SLOW } else { MARKED });
    }
    if b[3] != ABI {
        return Err(OTHER_ABI);
    }
    let mut r = Reader { b, at: 4 };
    let flags = r.u8()?;
    if flags & !(F_LOOK | F_META | F_INS | F_CUES) != 0 {
        return Err(NOT_PSB);
    }
    let n = r.u8()? as usize;
    if n > MAX_NAME {
        return Err(NOT_PSB);
    }
    let name = core::str::from_utf8(r.take(n)?).map_err(|_| NOT_PSB)?;
    let mut cues = crate::world::Cues::default();
    if flags & F_CUES != 0 {
        let n = r.u8()? as usize;
        if n == 0 || n > crate::world::MAX_CUES {
            return Err(DAMAGED);
        }
        cues.n = n as u8;
        for k in 0..n {
            let l = r.u8()? as usize;
            if l == 0 || l > crate::world::MAX_CUE_FRAMES {
                return Err(DAMAGED);
            }
            cues.len[k] = l as u8;
            for v in &mut cues.frames[k][..l] {
                *v = r.u16()?;
            }
        }
        if !cues.valid() {
            return Err(DAMAGED);
        }
    }
    Ok((flags, name, r.at, cues))
}

/// A compiled Formula's cues (none when it has none), or why the bytes are
/// not one.
pub fn cues(b: &[u8]) -> Result<crate::world::Cues, Refusal> {
    head_cues(b).map(|h| h.3)
}

/// The oldest format [`for_abi`] writes: ABI 4, what OpenDMD 1.1.0 plays.
pub const OLDEST_ABI: u8 = 4;

/// A Formula that uses what an older player does not know (cues, the
/// GIF's own inputs): it has no bytes for that player.
pub const NEEDS_NEWER: Refusal = "this Formula uses cues or a GIF's own inputs (gif.frame, gif.t, gif.loop), which need OpenDMD 1.2.0 or later";

/// This compiler's bytes `b` (ABI [`ABI`]) as the bytes a player of ABI
/// `abi` plays the same way: `b` itself for [`ABI`]; for ABI 4 (1.1.0), the
/// same bytes marked 4 when the Formula uses nothing ABI 5 added (cues:
/// flag bit 3; the built-in inputs past `replay.game`: the GIF's own keys
/// and the cues' keys), and [`NEEDS_NEWER`] when it does. ABI 5 changed
/// nothing else in the format or the steps' meaning, so a Formula without
/// them is the same program either way (the gallery's, compiled by 1.1.0,
/// are these bytes exactly). Older ABIs, or bytes not of this compiler's
/// ABI: [`OTHER_ABI`]. The gallery signs each Formula for every ABI it
/// has bytes for, so a panel not yet updated can still add it.
pub fn for_abi(b: &[u8], abi: u8) -> Result<Vec<u8>, Refusal> {
    let (flags, _, _) = head(b)?;
    if abi == ABI {
        return Ok(b.to_vec());
    }
    if abi != OLDEST_ABI {
        return Err(OTHER_ABI);
    }
    if flags & F_CUES != 0 {
        return Err(NEEDS_NEWER);
    }
    let progs: &[Which] = if flags & F_LOOK != 0 { &[Which::Play, Which::Look] } else { &[Which::Play] };
    for &which in progs {
        let mut p = Prog::try_boxed(store_needed(b, which)?).ok_or(NO_HEAP)?;
        load_portable(b, which, &mut p)?;
        // ABI 4's keys: 1 (`daylight`) to 10 (`replay.game`), as 1.1.0 knew them.
        if p.ins.iter().any(|(_, k)| !(1..=crate::world::id::REPLAY_GAME).contains(&(k & 63))) {
            return Err(NEEDS_NEWER);
        }
    }
    let mut out = b.to_vec();
    out[3] = abi;
    Ok(out)
}

/// A compiled Formula's name ("" when it has none), or why the bytes are
/// not one.
pub fn name(b: &[u8]) -> Result<&str, Refusal> {
    head(b).map(|h| h.1)
}

/// Whether the bytes carry a look program of their own.
pub fn has_look(b: &[u8]) -> Result<bool, Refusal> {
    head(b).map(|h| h.0 & F_LOOK != 0)
}

/// Load program `which` of `b` into `prog`, check it ([`verify`]) and
/// finish it for the player ([`Program::finish`]). On a refusal `prog` is
/// left empty.
pub fn load_into(b: &[u8], which: Which, prog: &mut Prog) -> Result<(), Refusal> {
    let r = load_raw(b, which, prog).and_then(|()| verify(prog));
    match r {
        Ok(()) if prog.finish(true, true) => Ok(()),
        Ok(()) => {
            prog.clear();
            Err(NO_HEAP)
        }
        Err(e) => {
            prog.clear();
            Err(e)
        }
    }
}

/// [`load_into`] without finishing (the program as encoded, verified):
/// tests, and tools that re-encode.
#[doc(hidden)]
pub fn load_portable(b: &[u8], which: Which, prog: &mut Prog) -> Result<(), Refusal> {
    let r = load_raw(b, which, prog).and_then(|()| verify(prog));
    if r.is_err() {
        prog.clear();
    }
    r
}

fn load_raw(b: &[u8], which: Which, prog: &mut Prog) -> Result<(), Refusal> {
    let (flags, _, at, cues) = head_cues(b)?;
    let look = flags & F_LOOK != 0;
    let mut r = Reader { b, at };
    let len = r.u16()? as usize;
    let play = r.take(len)?;
    let own = if look {
        let len = r.u16()? as usize;
        Some(r.take(len)?)
    } else {
        None
    };
    if r.at != b.len() {
        return Err(NOT_PSB);
    }
    let body = match which {
        Which::Look => own.unwrap_or(play),
        Which::Play => play,
    };
    prog.clear();
    let mut r = Reader { b: body, at: 0 };
    prog.frame_end = r.u16()?;
    prog.draw_end = r.u16()?;
    prog.row_end = r.u16()?;
    prog.pixel_end = r.u16()?;
    prog.n_scalars = r.u8()?;
    prog.regs = r.u8()?;
    prog.uses = r.u8()?;
    prog.frame_ms = r.u8()?;
    prog.loop_ms = r.u32()?;
    let n = prog.pixel_end as usize;
    if n > MAX_OPS || prog.n_scalars as usize > MAX_SCALARS {
        return Err("a program bigger than the player holds");
    }
    for op in &mut prog.ops[..n] {
        let s = r.take(5)?;
        *op = Op {
            code: s[0],
            d: s[1],
            a: s[2],
            b: s[3],
            c: s[4],
        };
    }
    if (prog.n_scalars as usize) < S_FIRST_FREE as usize {
        return Err(NOT_PSB);
    }
    for k in S_FIRST_FREE as usize..prog.n_scalars as usize {
        prog.init[k] = r.i32()?;
    }
    let lo = r.u16()? as usize;
    if lo > MAX_TABLE {
        return Err(NOT_PSB);
    }
    if lo > prog.tables.len() {
        return Err(SMALL_STORE);
    }
    for t in &mut prog.tables[..lo] {
        *t = r.i32()?;
    }
    let np = r.u8()? as usize;
    if np > crate::program::MAX_PAINT {
        return Err(NOT_PSB);
    }
    for p in &mut prog.paint[..np] {
        *p = r.u32()? & 0xff_ffff;
    }
    let ns = r.u8()? as usize;
    if ns > MAX_PALETTES {
        return Err(NOT_PSB);
    }
    for p in &mut prog.pals[..32 * ns] {
        *p = r.u32()? & 0xff_ffff;
    }
    let mut m = Meta::default();
    if flags & F_META != 0 {
        for v in &mut m.kind {
            *v = r.u8()?;
        }
        m.look = r.u8()?;
        m.amount = r.u8()?;
        for v in
            m.lo.iter_mut()
                .chain(m.hi.iter_mut())
                .chain(m.def.iter_mut())
        {
            *v = r.i32()?;
        }
    }
    prog.meta = m;
    if flags & F_INS != 0 {
        let n = r.u8()? as usize;
        if n > crate::program::MAX_INS {
            return Err(NOT_PSB);
        }
        prog.ins.n = n as u8;
        prog.ins.base = r.u8()?;
        prog.ins.keys[..n].copy_from_slice(r.take(n)?);
    }
    if r.at != body.len() {
        return Err(NOT_PSB);
    }
    prog.cues = cues;
    Ok(())
}

/// Check a portable program: everything the VM, the draw stage, the still
/// cache, the slow layers and the JIT's lowering take as given from the
/// compiler. Rejects, never repairs.
pub fn verify(p: &Prog) -> Result<(), Refusal> {
    verify_codes(p, true)
}

/// [`verify`], with (`fused`) or without the fused compares among the
/// steps it knows: without, as the ABI 2 players before P0b-4 check a
/// program (their refusal of one that has them is the tests').
fn verify_codes(p: &Prog, fused: bool) -> Result<(), Refusal> {
    use code::*;
    let bad = Err(DAMAGED);
    let (fe, de, re, pe) = (
        p.frame_end as usize,
        p.draw_end as usize,
        p.row_end as usize,
        p.pixel_end as usize,
    );
    let ns = p.n_scalars as usize;
    if !(fe <= de && de <= re && re < pe && pe <= MAX_OPS) {
        return bad;
    }
    if !(S_FIRST_FREE as usize..=MAX_SCALARS).contains(&ns) || p.regs as usize > REGS {
        return bad;
    }
    if p.uses & !127 != 0 || !matches!(p.frame_ms, 0 | 10 | 20 | 40) || p.loop_ms > 3_600_000 {
        return bad;
    }
    if verify_meta(&p.meta).is_err() || !p.cues.valid() {
        return bad;
    }
    // The built-in inputs: known keys, each read once, in slots of their
    // own after the fixed ones (none written by a step: below).
    let ins = &p.ins;
    if ins.n != 0 {
        let keys = &ins.keys[..ins.n as usize];
        if (ins.base as usize) < S_FIRST_FREE as usize
            || ins.base as usize + keys.len() > ns
            || keys.iter().any(|&b| {
                let id = b & 63;
                b >> 6 > crate::world::WAS
                    || (crate::world::key_by_id(id).is_none()
                        && !(crate::world::is_cue(id)
                            && id - crate::world::CUE_FIRST < p.cues.n))
            })
            || keys.windows(2).any(|w| w[0] >= w[1])
        {
            return bad;
        }
    } else if ins.base != 0 {
        return bad;
    }
    // (Its slots are the player's: no step writes one, nor counts in one.)
    if p.ops[..pe].iter().any(|o| {
        ((writes_scalar(o.code) || o.code == FOR) && ins.holds(o.d))
            || (o.code == END && ins.holds(o.a))
    }) {
        return bad;
    }
    let regs = p.regs;
    // A scalar operand: a slot in use. A lane: x, px, i or a register in use.
    let scalar = |v: u8| !is_lane(v) && (v as usize) < ns;
    let lane = |v: u8| is_lane(v) && (lane_no(v) < L_REG0 || lane_no(v) - L_REG0 < regs);
    let reg = |v: u8| is_lane(v) && lane_no(v) >= L_REG0 && lane_no(v) - L_REG0 < regs;
    let operand = |v: u8, pixel: bool| scalar(v) || (pixel && lane(v));
    // The steps a section may hold, and their operands.
    let mut depth = 0usize;
    let mut fors = [0usize; 2];
    let mut line_open = false;
    for (k, op) in p.ops[..pe].iter().enumerate() {
        let c = op.code;
        let pixel = k >= re;
        let draw = (fe..de).contains(&k);
        let row = (de..re).contains(&k);
        // Steps the player works out itself (narrowing, fusing).
        if matches!(c, ADD_W | SUB_W | MUL_W | MUL_N | SHR | DIV_S | FUSE) {
            return bad;
        }
        let known = matches!(c, 0..=LAST_BIN | ARGS..=TWEEN | GUARD | 32..=LAST_UN | PALIDX | W_FIRST..=W_LAST | 64..=LAST_TERN)
            || matches!(c, U_R..=INKN | TURN | SLOW | FOR..=COLUMN)
            || (fused && (CMP_FIRST..=CMP_LAST).contains(&c))
            || is_colour(c) && colour_ok(c);
        if !known {
            return bad;
        }
        // Where a step may be.
        let placed = match c {
            FOR | END | LINE_FROM | LINE_TO | DOT | ARGS | PAINT | IF | JUMP => draw,
            PALIDX => !pixel,
            TURN => row,
            SLOW => k == re,
            STILL | COLUMN | U_R..=INKN | PICK | UAT => pixel,
            GUARD => row || pixel,
            W_FIRST..=W_LAST => !pixel && !row,
            _ if is_colour(c) => pixel,
            _ => true,
        };
        if !placed {
            return bad;
        }
        if c == GUARD {
            // Its run is checked below, with the markers'.
            if !scalar(op.a) {
                return bad;
            }
            continue;
        }
        if c == TWEEN {
            // The frame section's last steps only: live slots or working
            // palettes from the store, live slots or working palettes.
            let src = |v: u8| (v as usize) < MAX_PALETTES + USER_PALETTES + TWEEN_TEMPS;
            if k >= fe
                || p.ops[k + 1..fe].iter().any(|o| o.code != TWEEN)
                || op.d & !(7 | TW_LOW | TW_HIGH) != 0
                || op.d & (TW_LOW | TW_HIGH) == TW_LOW | TW_HIGH
                || (op.d & 7) as usize >= USER_PALETTES + TWEEN_TEMPS
                || !src(op.a)
                || !src(op.b)
                || !scalar(op.c)
            {
                return bad;
            }
            continue;
        }
        if c == TURN {
            // The row section's last steps only.
            if p.ops[k + 1..re].iter().any(|o| o.code != TURN)
                || op.d > 2
                || op.b > 7
                || !scalar(op.a)
            {
                return bad;
            }
            continue;
        }
        if is_wide(c) {
            let (wide_out, n, w) = wide_ops(c);
            for (i, &v) in [op.a, op.b, op.c].iter().take(n).enumerate() {
                let ok = if w & (1 << i) != 0 {
                    (v as usize) < WIDE
                } else {
                    scalar(v)
                };
                if !ok {
                    return bad;
                }
            }
            let d_ok = if c == W_LAT {
                (op.d as usize) < MAX_SCALARS
            } else if wide_out {
                (op.d as usize) < WIDE
            } else {
                scalar(op.d)
            };
            if !d_ok
                || (c == W_CMP && !(LT..=NE).contains(&op.c))
                || (c == W_MINMAX && !matches!(op.c, MIN | MAX))
            {
                return bad;
            }
            continue;
        }
        match c {
            FOR => {
                if depth == 2 || !scalar(op.d) || !scalar(op.a) || op.c & LANES != 0 {
                    return bad;
                }
                let n = p.init[op.a as usize];
                if n & 0xffff != 0 || !(1..=1024).contains(&(n >> 16)) {
                    return bad;
                }
                // Its END.
                let e = op.target();
                // Its count a constant while it runs (security review M9):
                // END compares the counter with the live slot (`draw.rs`)
                // and the frame's estimate multiplies by this initial
                // value, so no step before the loop's end may write the
                // slot or count in it — nor, in a loop inside another, any
                // step before the outer loop's end (its next turn runs this
                // one again). After that the compiler may reuse the slot.
                let last = if depth == 1 {
                    p.ops[fors[0]].target()
                } else {
                    e
                };
                // (Nor one the player fills: a built-in input, `seed`.)
                if ins.holds(op.a)
                    || (op.a == crate::program::S_SEED && p.uses & crate::program::SEEDED != 0)
                    || p.ops[..=last.min(pe - 1)].iter().any(|o| {
                        ((writes_scalar(o.code) || o.code == FOR) && o.d == op.a)
                            || (o.code == END && o.a == op.a)
                    })
                {
                    return bad;
                }
                if e <= k
                    || e >= de
                    || p.ops[e].code != END
                    || p.ops[e].a != op.d
                    || p.ops[e].b != op.a
                    || p.ops[e].target() != k + 1
                {
                    return bad;
                }
                fors[depth] = k;
                depth += 1;
                continue;
            }
            END => {
                if depth == 0 || p.ops[fors[depth - 1]].target() != k {
                    return bad;
                }
                depth -= 1;
                continue;
            }
            LINE_FROM => {
                if line_open
                    || ![op.a, op.b, op.c].iter().all(|&v| scalar(v))
                    || p.ops.get(k + 1).map(|o| o.code) != Some(LINE_TO)
                {
                    return bad;
                }
                line_open = true;
                continue;
            }
            LINE_TO => {
                if !line_open || ![op.a, op.b, op.c].iter().all(|&v| scalar(v)) {
                    return bad;
                }
                line_open = false;
                continue;
            }
            DOT | ARGS => {
                if ![op.a, op.b, op.c].iter().all(|&v| scalar(v)) {
                    return bad;
                }
                continue;
            }
            PAINT => {
                if op.d > crate::program::paint::LAST
                    || ![op.a, op.b, op.c].iter().all(|&v| scalar(v))
                {
                    return bad;
                }
                continue;
            }
            IF | JUMP => {
                // Forward, inside the draw stage, and not into or out of a
                // loop (the loops' FOR and END balance between).
                let to = op.target();
                if (c == IF && !scalar(op.a)) || to <= k || to > de {
                    return bad;
                }
                let mut d = 0i32;
                for o in &p.ops[k + 1..to] {
                    d += i32::from(o.code == FOR) - i32::from(o.code == END);
                    if d < 0 {
                        return bad;
                    }
                }
                if d != 0 {
                    return bad;
                }
                continue;
            }
            PALIDX => {
                if !scalar(op.a)
                    || !scalar(op.d)
                    || op.d < S_FIRST_FREE
                    || op.b as usize + 32 > crate::program::MAX_PAINT
                {
                    return bad;
                }
                continue;
            }
            SLOW => {
                if !(2..=crate::rate::MAX_RATE as u8).contains(&op.d)
                    || k + 1 + op.a as usize > pe
                    || op.c & !15 != 0
                {
                    return bad;
                }
                continue;
            }
            STILL => {
                let n = op.d as usize;
                if !(1..=crate::still::STILL_LANES).contains(&n)
                    || k + 1 + op.a as usize > pe
                    || !reg(op.b)
                    || (n == 2 && (!reg(op.c) || op.c == op.b))
                    || p.ops[re..pe].iter().filter(|o| o.code == STILL).count() != 1
                {
                    return bad;
                }
                continue;
            }
            COLUMN => {
                if k + 1 + op.a as usize > pe
                    || p.ops[re..pe].iter().filter(|o| o.code == COLUMN).count() != 1
                {
                    return bad;
                }
                continue;
            }
            _ => {}
        }
        // Value operands, then the destination.
        let (vs, n) = operands(op);
        let n_vals = values(op);
        for (i, &v) in vs.iter().take(n).enumerate() {
            // A pixel step's immediates are not operands: `pick`'s and
            // `tab`'s `b`/`c`, `spr`'s `c`, `inkn`'s `a`.
            let imm = match c {
                PICK | TAB => i > 0,
                SPR => i > 1,
                _ => false,
            };
            if imm {
                continue;
            }
            // A colour's coverage (past its values) is a value too.
            let _ = n_vals;
            if !operand(v, pixel) {
                return bad;
            }
        }
        match c {
            TAB => {
                if crate::program::store_at(op.b) + op.c as usize >= p.tables.len() {
                    return bad;
                }
            }
            SPR => {
                if !spr_ok(p, op.c) {
                    return bad;
                }
            }
            PICK => {
                let (b, n) = (op.b as usize, op.c as usize);
                if n == 0
                    || b + n > ns
                    || p.init[b..b + n].iter().any(|&s| s < 0 || s as usize >= ns)
                {
                    return bad;
                }
            }
            // `ink(n)`: n a constant slot (1..=255).
            INKN if !scalar(op.a) => return bad,
            UAT if op.c > 2 => return bad,
            _ => {}
        }
        if is_colour(c) {
            let (kind, _) = colour_parts(c);
            if kind == OUT_PAL {
                let shift = (op.d >> PAL_SHIFT) & 15;
                if op.d & PAL_SCALED == 0 && op.d & !crate::program::code::PAL_MASK != 0
                    || shift > 16
                {
                    return bad;
                }
            }
            continue;
        }
        // The destination: a scalar slot before the pixels (not an input),
        // a register among them.
        let d_ok = if pixel {
            reg(op.d)
        } else {
            scalar(op.d) && op.d >= S_FIRST_FREE
        };
        if !d_ok {
            return bad;
        }
    }
    if depth != 0 || line_open {
        return bad;
    }
    // A program that paints says so: the player gives the paint plane
    // only to one that does (`Ink::try_fit`).
    if !p.paints() && p.ops[fe..de].iter().any(|o| o.code == PAINT) {
        return bad;
    }
    // The colour is the last step; every pixel section ends in one.
    if !is_colour(p.ops[pe - 1].code) {
        return bad;
    }
    // Marker runs: inside the pixel section, values only (the slow layers'
    // their colours too), never another marker; the column run before the
    // still cache's.
    let marker = |c: u8| matches!(c, SLOW | COLUMN | STILL);
    let (mut column_at, mut still_at) = (None, None);
    for k in re..pe {
        let op = &p.ops[k];
        if !marker(op.code) {
            continue;
        }
        let run = &p.ops[k + 1..k + 1 + op.a as usize];
        if run.iter().any(|o| marker(o.code)) {
            return bad;
        }
        let colours = run.iter().filter(|o| is_colour(o.code)).count();
        match op.code {
            SLOW => {
                if colours == 0
                    || colours != op.b as usize
                    || !run.last().is_some_and(|o| is_colour(o.code))
                    || !p.ops[k + 1 + op.a as usize..pe]
                        .iter()
                        .any(|o| is_colour(o.code))
                {
                    return bad;
                }
            }
            COLUMN => {
                if colours != 0 {
                    return bad;
                }
                column_at = Some(k);
            }
            _ => {
                if colours != 0 {
                    return bad;
                }
                still_at = Some(k);
            }
        }
    }
    if let (Some(c), Some(s)) = (column_at, still_at) {
        if s < c + 1 + p.ops[c].a as usize {
            return bad;
        }
    }
    // The colours come after the column and still runs (the JIT's driver
    // runs everything before them as values).
    let runs_end = [column_at, still_at]
        .iter()
        .flatten()
        .map(|&k| k + 1 + p.ops[k].a as usize)
        .max()
        .unwrap_or(0);
    if p.ops[p.fast_start()..runs_end.max(p.fast_start())]
        .iter()
        .any(|o| is_colour(o.code))
    {
        return bad;
    }
    // Scenes' guards: a run inside its section, of value steps (no marker,
    // no guard, no turn), each scene's number; in the pixel section after
    // the runs and the slow layers, its mask exactly the registers its run
    // writes that a step after it reads before writing (what the JIT
    // zeroes too); in the row section no mask.
    let slow_end = p.slow_marker().map_or(0, |m| m + 1 + p.ops[m].a as usize);
    for k in de..pe {
        let op = &p.ops[k];
        if op.code != GUARD {
            continue;
        }
        let pixel = k >= re;
        let end = k + 1 + op.b as usize;
        let sect_end = if pixel { pe } else { re };
        if end > sect_end || !(1..=15).contains(&(op.c >> 4)) {
            return bad;
        }
        let run = &p.ops[k + 1..end];
        let odd = |o: &Op| matches!(o.code, GUARD | STILL | COLUMN | SLOW | TURN | TWEEN);
        if run.iter().any(odd) {
            return bad;
        }
        if !pixel {
            if op.d != 0 || op.c & 15 != 0 || !run.iter().all(|o| writes_scalar(o.code)) {
                return bad;
            }
            continue;
        }
        if k < runs_end || k < slow_end || run.iter().any(|o| is_colour(o.code)) {
            return bad;
        }
        let mut mask = 0u16;
        for o in run {
            if !is_colour(o.code) && o.code != FUSE && reg(o.d) {
                let r = lane_no(o.d) - L_REG0;
                let after = &p.ops[end..pe];
                let read = after
                    .iter()
                    .position(|a| a.code != FUSE && operands(a).0[..operands(a).1].contains(&o.d));
                let written = after.iter().position(|a| {
                    a.code != FUSE && !is_colour(a.code) && a.code != GUARD && a.d == o.d
                });
                if read.is_some_and(|rp| written.is_none_or(|wp| rp <= wp)) {
                    mask |= 1 << r;
                }
            }
        }
        if mask != crate::program::guard_mask(op) {
            return bad;
        }
    }
    // Nothing but values between the slow layers (or the row steps) and the
    // first colour that is not a slow layer's.
    Ok(())
}

fn colour_ok(c: u8) -> bool {
    use code::*;
    let blends = fixed::BLENDS as u8;
    c >= OUT_RGB && (c < OUT_LAYER || c - OUT_LAYER < 4 * blends)
}

/// A sprite's shape fits the store, and every pixel's key is one of its
/// keys (security review M3): the JIT reads a pixel's key's number at
/// `at + 1 + k` with no mask (`jit::lower`'s `sprite_read`), so `k` must
/// stay below the key count (or be 0, which reads the sprite's own first
/// word after its header: with no keys, a data word). The VM masks every
/// read into the store anyway; the two then read the same word.
fn spr_ok(p: &Prog, place: u8) -> bool {
    let at = crate::program::store_at(place);
    if at >= p.tables.len() {
        return false;
    }
    let h = crate::program::SprHead::new(&p.tables, place);
    let keys = ((p.tables[at] as u32) >> 20) & 31;
    // (Its frames' rows, all walked: `h` is every frame's.)
    if !(h.w >= 1 && h.w <= 64 && h.fh >= 1 && h.fh <= 32 && h.frames <= 64 && keys <= 16)
        || at + h.words() > p.tables.len()
    {
        return false;
    }
    let (bits, per) = (1u32 << h.lb, 1u32 << h.lg);
    (0..h.h).all(|y| {
        (0..h.w).all(|x| {
            let w = p.tables[h.data + y as usize * h.wpr + (x >> h.lg) as usize] as u32;
            let k = (w >> ((x & (per - 1)) * bits)) & ((1 << bits) - 1);
            k == 0 || k < keys
        })
    })
}

fn verify_meta(m: &Meta) -> Result<(), ()> {
    use crate::meta::{CHOICE, NONE, SLIDER};
    for k in 0..3 {
        match m.kind[k] {
            NONE => {
                if (m.lo[k], m.hi[k], m.def[k]) != (0, 0, 0) {
                    return Err(());
                }
            }
            SLIDER => {
                if !(m.lo[k] <= m.def[k] && m.def[k] <= m.hi[k]) {
                    return Err(());
                }
            }
            CHOICE => {
                let n = (m.hi[k] >> 16) + 1;
                if m.lo[k] != 0 || m.def[k] != 0 || m.hi[k] & 0xffff != 0 || !(2..=6).contains(&n) {
                    return Err(());
                }
            }
            _ => return Err(()),
        }
    }
    if m.look as usize > crate::meta::BLENDS.len() || m.amount > 100 {
        return Err(());
    }
    Ok(())
}

/// Bytes as base64url without padding (a path's `psb=`).
pub fn to_base64(b: &[u8]) -> String {
    const A: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let mut s = String::with_capacity(b.len() * 4 / 3 + 3);
    for ch in b.chunks(3) {
        let n = ch
            .iter()
            .enumerate()
            .fold(0u32, |n, (i, &v)| n | (v as u32) << (16 - 8 * i));
        for i in 0..=ch.len() {
            s.push(A[(n >> (18 - 6 * i) & 63) as usize] as char);
        }
    }
    s
}

/// [`to_base64`]'s inverse (`None` on anything else).
pub fn from_base64(s: &[u8]) -> Option<Vec<u8>> {
    let val = |c: u8| -> Option<u32> {
        Some(match c {
            b'A'..=b'Z' => c - b'A',
            b'a'..=b'z' => c - b'a' + 26,
            b'0'..=b'9' => c - b'0' + 52,
            b'-' => 62,
            b'_' => 63,
            _ => return None,
        } as u32)
    };
    let mut o = Vec::with_capacity(s.len() * 3 / 4);
    for ch in s.chunks(4) {
        if ch.len() == 1 {
            return None;
        }
        let mut n = 0u32;
        for (i, &c) in ch.iter().enumerate() {
            n |= val(c)? << (18 - 6 * i);
        }
        for i in 0..ch.len() - 1 {
            o.push((n >> (16 - 8 * i)) as u8);
        }
    }
    Some(o)
}

/// Tests' sources and mutations (here so the JIT's tests share them).
#[cfg(test)]
pub(crate) mod fuzz {
    use alloc::string::String;
    use alloc::vec::Vec;

    /// Every formula the tests know: the goldens, the sketches and the
    /// examples (`opendmd-web/formulas/`).
    pub(crate) fn sources() -> Vec<(String, String)> {
        let mut v: Vec<(String, String)> = Vec::new();
        for &(n, s, _, _) in crate::golden::FRAMES {
            v.push((n.into(), s.into()));
        }
        for &(n, s, _, _, _) in crate::golden::OVER.iter().chain(crate::golden::DRAWN) {
            v.push((n.into(), s.into()));
        }
        for (n, s) in crate::sketches::ALL {
            v.push((n.into(), s.into()));
        }
        let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../opendmd-web/formulas");
        let mut files: Vec<_> = std::fs::read_dir(dir)
            .unwrap()
            .flatten()
            .map(|e| e.path())
            .collect();
        files.sort();
        for f in files {
            if f.extension().is_some_and(|e| e == "psi") {
                v.push((
                    f.file_stem().unwrap().to_string_lossy().into(),
                    std::fs::read_to_string(&f).unwrap(),
                ));
            }
        }
        v
    }

    pub(crate) struct Rng(pub u64);

    impl Rng {
        pub(crate) fn next(&mut self) -> u64 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            self.0
        }
        pub(crate) fn below(&mut self, n: usize) -> usize {
            (self.next() % n as u64) as usize
        }
    }

    /// `b` with one to three bytes past its name changed: a random byte,
    /// or one up or down (the near misses a verifier must also catch).
    pub(crate) fn mutate(r: &mut Rng, b: &[u8]) -> Vec<u8> {
        let mut m = b.to_vec();
        let start = 6 + b[5] as usize + 2;
        for _ in 0..1 + r.below(3) {
            let k = start + r.below(m.len() - start);
            m[k] = match r.below(3) {
                0 => r.next() as u8,
                1 => m[k].wrapping_add(1),
                _ => m[k].wrapping_sub(1),
            };
        }
        m
    }
}

#[cfg(all(test, feature = "compiler"))]
mod tests {
    use super::fuzz::{mutate, sources, Rng};
    use super::*;
    use crate::{compile, golden, render_rows_still, Ink, Scratch, Still, H, W};


    #[test]
    fn the_players_mark_is_refused_as_not_compiling() {
        // `PSB`, ABI 0, the source's size and date (firmware `card_formulas`).
        let mark = *b"PSB\0\x10\0\0\0\x21\x43\x65\x87";
        assert_eq!(name(&mark).err(), Some(MARKED));
        let mut other = crate::build("gray(x)").unwrap();
        other[3] = ABI + 1;
        assert_eq!(name(&other).err(), Some(OTHER_ABI));
    }

    #[test]
    fn a_built_formula_loads_as_the_compiled_program() {
        for (name, src) in sources() {
            let b = crate::build(&src).unwrap_or_else(|e| panic!("{name}: {}", e.render(&src)));
            let mut p = crate::program::Program::default();
            load_into(&b, Which::Play, &mut p).unwrap_or_else(|e| panic!("{name}: {e}"));
            assert!(
                p == compile(&src).unwrap(),
                "{name}: loaded program differs"
            );
            let mut l = crate::program::Program::default();
            load_into(&b, Which::Look, &mut l).unwrap();
            match p.meta().look() {
                Some((b, a)) if b != "over" || a < 100 => {
                    let mut c = crate::program::Program::default();
                    crate::compile_look(&src, &mut c).unwrap();
                    c.finish(true, true);
                    assert!(l == c, "{name}: look differs");
                }
                _ => assert!(l == p),
            }
            let back = from_base64(to_base64(&b).as_bytes()).unwrap();
            assert_eq!(back, b);
        }
    }

    /// The paint plane is a painter's only: a formula that draws lines and
    /// dots gets the ink plane (4 KB), one that paints both (8 KB), and a
    /// canvas changes with the formula. A painter without its plane (the
    /// heap hadn't it) draws its lines and colours, no paint, no panic.
    #[test]
    fn only_a_program_that_paints_gets_the_paint_plane() {
        let lines = compile("draw { line(0, 0, 127, 31, 1) }\ngray(ink)").unwrap();
        let paint =
            compile("draw { circfill(64, 16, 10, #f00); line(0, 0, 127, 31, 0.5) }\ngray(ink)")
                .unwrap();
        assert!(lines.draws() && !lines.paints());
        assert!(paint.paints());
        let mut k = Ink::try_boxed_for(&lines).unwrap();
        assert!(k.1.is_none());
        assert!(k.try_fit(&paint) && k.1.is_some());
        assert!(k.try_fit(&lines) && k.1.is_none());
        let frame = |p: &Prog, k: &mut Ink| {
            let mut out = alloc::vec![0u8; W * H * 3];
            crate::render_rows_ink::<128>(
                p,
                &mut Scratch::new(),
                Some(k),
                &golden::inputs(0),
                &crate::tables::OWN,
                None,
                u32::MAX,
                &mut out,
            );
            out
        };
        // The same frame from a fitted canvas as from a host's (both planes).
        for p in [&lines, &paint] {
            let mut fitted = Ink::try_boxed_for(p).unwrap();
            assert!(frame(p, &mut fitted) == frame(p, &mut Ink::boxed()));
        }
        // Without the plane: the ink is drawn, the red disc is not.
        let mut bare = Ink::try_boxed().unwrap();
        let out = frame(&paint, &mut bare);
        let at = |x: usize, y: usize| &out[(y * W + x) * 3..][..3];
        assert_eq!(at(64, 16), &[128, 128, 128][..], "ink only");
        assert!(
            frame(&paint, &mut Ink::boxed())[(16 * W + 64) * 3] > 200,
            "painted red"
        );
    }

    /// A program with paint steps must say it paints (the player gives the
    /// plane by the flag).
    #[test]
    fn paint_steps_without_the_flag_are_refused() {
        let mut b = crate::program::Program::default();
        load_portable(
            &crate::build("draw { circfill(64, 16, 10, #f00) }").unwrap(),
            Which::Play,
            &mut b,
        )
        .unwrap();
        assert!(verify(&b).is_ok());
        b.uses &= !crate::program::PAINTS;
        assert!(verify(&b).is_err());
    }

    /// A Formula with the fused compares (P0b-4) is ABI 2: it loads, plays
    /// and keeps its steps; a player of ABI 2 from before them (its
    /// verifier without their codes) refuses it as damaged, without a
    /// panic, and plays nothing.
    #[test]
    fn fused_compares_load_and_older_players_refuse_them() {
        let src = "k = (px >= 40) + (px >= 80)\nr = (py < 16) * 0.5\ngray(k*0.4 + r)";
        let b = crate::build(src).unwrap();
        assert_eq!(b[3], ABI);
        let mut p = crate::program::Program::default();
        load_portable(&b, Which::Play, &mut p).unwrap();
        let has = |p: &Prog| {
            p.ops[..p.len()]
                .iter()
                .any(|o| (code::CMP_FIRST..=code::CMP_LAST).contains(&o.code))
        };
        assert!(has(&p), "{}", p.listing());
        assert!(verify(&p).is_ok());
        let old = verify_codes(&p, false);
        assert_eq!(
            old,
            Err(DAMAGED)
        );
        // A program without them is the same to both.
        let plain = crate::build("gray(x)").unwrap();
        let mut q = crate::program::Program::default();
        load_portable(&plain, Which::Play, &mut q).unwrap();
        assert!(!has(&q) && verify_codes(&q, false).is_ok());
        // And loaded whole, it draws.
        let mut f = crate::program::Program::default();
        load_into(&b, Which::Play, &mut f).unwrap();
        draw(&f, 0);
    }

    /// The bytes of `src` with `f` applied to its portable program, as a
    /// crafted `.psb` would carry them.
    fn crafted(src: &str, f: &dyn Fn(&mut crate::program::Program)) -> Vec<u8> {
        let mut p = crate::program::Program::default();
        load_portable(&crate::build(src).unwrap(), Which::Play, &mut p).unwrap();
        assert!(verify(&p).is_ok());
        f(&mut p);
        encode("crafted", &p, None)
    }

    /// Security review M3: a sprite's pixels name its keys. The review's
    /// case (a 1 × 1 sprite of 4-bit pixels and no keys, its one pixel 15,
    /// at the end of a 1,024-number store) and a pixel past a real key
    /// count are refused; the JIT's unmasked key read could otherwise go
    /// 13 words past the store.
    /// A sprite's frames are verified as its rows: 65 frames, frames whose
    /// rows run past the store, and a pixel past the keys in its last
    /// frame are refused; the program as compiled loads.
    #[test]
    fn a_sprite_s_frames_are_verified() {
        let src = "sprite w[3] {\nkey A 0.25, B 0.5, C 0.75\nABC\nCBA\nAAB\n}\ngray(w[t][px/8, py/8])";
        let mut p = crate::program::Program::default();
        assert!(load_into(&crafted(src, &|_| {}), Which::Play, &mut p).is_ok());
        let place = |p: &crate::program::Program| {
            crate::program::store_at(p.ops[..p.len()].iter().find(|o| o.code == code::SPR).unwrap().c)
        };
        // 65 frames (bits 25..=30 hold 0..=63: 64 is out of the field, so
        // a header with all six set and more is crafted as 64 frames over
        // a store too short; and 64 frames of 1 row past the store).
        for frames in [64u32, 40] {
            let bad = crafted(src, &|p| {
                let at = place(p);
                p.tables[at] = ((p.tables[at] as u32 & !(63 << 25)) | ((frames - 1) << 25)) as i32;
                // Moved to the store's end, so the frames' rows run past it.
                let words = 1 + 3 + 3;
                let end = MAX_TABLE - words;
                for k in 0..words {
                    p.tables[end + k] = p.tables[at + k];
                }
                let c = (end / 4) as u8;
                for o in p.ops.iter_mut().filter(|o| o.code == code::SPR) {
                    o.c = c;
                }
            });
            assert_eq!(load_into(&bad, Which::Play, &mut p).err(), Some(DAMAGED), "{frames} frames");
        }
        // A pixel in the last frame made 3 (2 bits a pixel, 3 keys: 0..=2).
        let bad = crafted(src, &|p| {
            let at = place(p);
            p.tables[at + 1 + 3 + 2] |= 3;
        });
        assert_eq!(load_into(&bad, Which::Play, &mut p).err(), Some(DAMAGED));
    }

    #[test]
    fn a_sprite_pixel_past_its_keys_is_refused() {
        let src = "sprite s {\nkey A 0.25, B 0.5, C 0.75\nABC\nCBA\n}\ngray(s[px/8, py/8])";
        let ok = crafted(src, &|_| {});
        let mut p = crate::program::Program::default();
        assert!(load_into(&ok, Which::Play, &mut p).is_ok());
        let spr = |p: &crate::program::Program| {
            p.ops[..p.len()]
                .iter()
                .find(|o| o.code == code::SPR)
                .unwrap()
                .c
        };
        // Pixel 0 of row 0 made 3 (2 bits a pixel, 3 keys: 0..=2).
        let bad = crafted(src, &|p| {
            let at = crate::program::store_at(spr(p));
            let data = at + 1 + 3;
            p.tables[data] |= 3;
        });
        assert_eq!(load_into(&bad, Which::Play, &mut p).err(), Some(DAMAGED));
        // The review's: the store's last place, w = h = 1, lb = 2, no keys,
        // the pixel 15.
        let review = crafted("table t = 1, 2\ngray(t[x])", &|p| {
            let at = MAX_TABLE - 4;
            p.tables[at] = 1 | 1 << 8 | 2 << 16;
            p.tables[at + 1] = 0xf;
            let k = p.len() - 1;
            let col = p.ops[k];
            // A sprite read in the pixel step before the colour.
            p.ops[k - 1] = Op {
                code: code::SPR,
                d: p.ops[k - 1].d,
                a: p.ops[k - 1].a,
                b: p.ops[k - 1].a,
                c: (at / 4) as u8,
            };
            p.ops[k] = col;
        });
        assert_eq!(load_into(&review, Which::Play, &mut p).err(), Some(DAMAGED));
        // The same with its pixel 0 is a sprite like any other.
        let fine = crafted("table t = 1, 2\ngray(t[x])", &|p| {
            let at = MAX_TABLE - 4;
            p.tables[at] = 1 | 1 << 8 | 2 << 16;
            p.tables[at + 1] = 0;
            let k = p.len() - 1;
            p.ops[k - 1] = Op {
                code: code::SPR,
                d: p.ops[k - 1].d,
                a: p.ops[k - 1].a,
                b: p.ops[k - 1].a,
                c: (at / 4) as u8,
            };
        });
        assert!(load_into(&fine, Which::Play, &mut p).is_ok());
    }

    /// Security review M9: a draw loop's count is a constant. A step that
    /// writes the FOR's count slot (here the loop's own body setting it
    /// to 1,024 after the estimate counted 1) is refused.
    #[test]
    fn a_draw_loop_count_written_by_a_step_is_refused() {
        let src = "draw { for k < 2 { dot(k, 0, 1) } }\ngray(ink)";
        let ok = crafted(src, &|_| {});
        let mut p = crate::program::Program::default();
        assert!(load_into(&ok, Which::Play, &mut p).is_ok());
        let bad = crafted(src, &|p| {
            let (fe, de) = (p.frame_end as usize, p.draw_end as usize);
            let f = (fe..de).find(|&k| p.ops[k].code == code::FOR).unwrap();
            let count = p.ops[f].a;
            // A new constant slot of 1,024 and a step in the body copying it
            // into the count: the body's DOT becomes `count = max(big, big)`.
            let big = p.n_scalars;
            p.n_scalars += 1;
            p.init[big as usize] = 1024 << 16;
            let dot = (f + 1..de).find(|&k| p.ops[k].code == code::DOT).unwrap();
            p.ops[dot] = Op {
                code: code::MAX,
                d: count,
                a: big,
                b: big,
                c: 0,
            };
        });
        assert_eq!(load_into(&bad, Which::Play, &mut p).err(), Some(DAMAGED));
    }

    #[test]
    fn the_name_is_read_without_loading() {
        let b = crate::build("name \"Söme\"\ngray(x)").unwrap();
        assert_eq!(name(&b), Ok("Söme"));
        assert_eq!(name(b"PSB\x63\0\0"), Err(OTHER_ABI));
        assert_eq!(name(b"GIF89a"), Err(NOT_PSB));
    }

    fn draw(p: &Prog, ms: u32) {
        let mut s = Scratch::<128>::new();
        let mut ink = Ink::boxed();
        let mut st = Still::new();
        st.take(p);
        let mut under = alloc::vec![0u8; W * H * 3];
        golden::picture(&mut under);
        for m in [ms, ms + 20] {
            let mut out = alloc::vec![0u8; W * H * 3];
            render_rows_still::<128>(
                p,
                &mut s,
                Some(&mut ink),
                Some(&mut st),
                &golden::inputs(m),
                &crate::tables::OWN,
                Some(&under),
                u32::MAX,
                &mut out,
            );
        }
        let mut s = Scratch::<64>::new();
        let mut out = alloc::vec![0u8; W * H * 3];
        crate::render_rows_ink::<64>(
            p,
            &mut s,
            Some(&mut ink),
            &golden::inputs(ms),
            &crate::tables::OWN,
            None,
            u32::MAX,
            &mut out,
        );
        let _ = (
            p.esp32_us(),
            p.esp32_us_still(),
            p.esp32_us_jit(),
            p.rate_rows(),
            p.primitives(),
        );
    }

    /// Damaged bytes are refused or play without a panic: the VM, the
    /// still cache, the draw stage and the estimate (the JIT's lowering:
    /// `jit::tests`).
    #[test]
    fn damaged_programs_are_refused_or_play() {
        let mut r = Rng(0x9e37_79b9_7f4a_7c15);
        let (mut tried, mut taken) = (0, 0);
        for (_, src) in sources() {
            let b = crate::build(&src).unwrap();
            for _ in 0..200 {
                let m = mutate(&mut r, &b);
                let mut p = crate::program::Program::default();
                tried += 1;
                if load_into(&m, Which::Play, &mut p).is_ok() {
                    taken += 1;
                    draw(&p, (r.next() % 8000) as u32);
                }
            }
        }
        std::println!("{taken} of {tried} damaged programs taken");
    }
}
