//! Any Formula as a look: drawn over every GIF with a blend, at an amount.
//!
//! A formula says it can be a look with its own `look [blend] [amount]`
//! line (the web app's Formula settings sheet writes the line with
//! [`set`], a text edit). The compiler draws it that way itself
//! ([`crate::compile_look`]: its colour put on with the blend, covering
//! that much; a formula with layers goes over only, each layer covering
//! that much less), and [`crate::build`] stores that program beside the
//! formula's own in its psb: the player draws the look as any other
//! formula.
//!
//! - **over at 100%** (`look`) is the formula itself, unchanged.
//! - **`ur ug ub ul`** read the GIF: a formula that reads them grades the
//!   GIF, then the blend puts that onto the GIF again.
//! - **`layer rate N`**: a look with a blend or an amount redraws its
//!   layers every frame.

use crate::{Error, Program};
use alloc::string::String;
use alloc::vec::Vec;

pub use crate::meta::BLENDS;

/// `src` as a look drawn with `blend` (one of [`BLENDS`]) at `amount`
/// percent (0..=100, clamped): its `look` line set so ([`set`]) and
/// compiled as the player draws it. Errors: the blend is not one of
/// [`BLENDS`], or the formula does not compile so (layers with a blend
/// other than over, too long for the panel).
#[cfg(feature = "compiler")]
#[cfg_attr(target_arch = "xtensa", optimize(size))]
pub fn compose(src: &str, blend: &str, amount: u8) -> Result<Program, Error> {
    let Some(src) = set(src, blend, amount) else {
        return Err(Error {
            start: 0,
            end: 0,
            msg: String::from("a look's blend is one of over, screen, add, multiply, max, min"),
        });
    };
    let mut p = Program::default();
    program(&src, &mut p)?;
    Ok(p)
}

/// The look `src`'s own `look` line asks for (the formula itself when it
/// has none, or `look` alone) compiled into `prog` as the player loads it
/// (narrowed and fused): what the panel draws over every GIF.
#[cfg(feature = "compiler")]
#[cfg_attr(target_arch = "xtensa", optimize(size))]
pub fn program(src: &str, prog: &mut Program) -> Result<(), Error> {
    crate::compile_look(src, prog)?;
    prog.finish(true, true);
    Ok(())
}

/// `src` as a function, `fn name(x, y) { … }`, for another formula to call
/// (the editor's `use Plasma as p`): its declarations, `loop`, `fps` and
/// `smooth` lines left out, each `control` a name at its default (`speed =
/// 1`), and its `phase` set first as `(t/N)` for its own `loop N` (8
/// without one), so it moves as it did on its own.
/// `None` for one that can't be a function — with layers, a draw stage,
/// tables, sprites, palettes or functions of its own — or that doesn't
/// compile as one. (Bytes, no `str` patterns or `trim`: each brought ~1 KB
/// to the web module.)
#[cfg(feature = "compiler")]
#[cfg_attr(target_arch = "xtensa", optimize(size))]
pub fn function(src: &str, name: &str) -> Option<String> {
    let b = src.as_bytes();
    let word_at = |mut i: usize| {
        let s = i;
        while i < b.len() && (b[i].is_ascii_alphanumeric() || b[i] == b'_') {
            i += 1;
        }
        (s, i)
    };
    let skip = |mut i: usize, end: usize| {
        while i < end && matches!(b[i], b' ' | b'\t' | b'\r') {
            i += 1;
        }
        i
    };
    let mut f = String::from("fn ");
    f.push_str(name);
    f.push_str("(x, y) {\n");
    // Its `phase` (`t/N` for its own loop) worked out first, before any
    // line of its own sets `t`: the time's, as alone.
    if let Some(n) = own_phase(src) {
        f.push_str("  phase = (t/");
        f.push_str(n);
        f.push_str(")\n");
    }
    // (A bare `smooth` line is the rate, unless it is a value of its own.)
    let own_smooth = sets(src, b"smooth");
    // Each statement at the top level: [start, end).
    let (mut st, mut depth, mut quote, mut i) = (0usize, 0i32, false, 0usize);
    while i <= b.len() {
        let c = b.get(i).copied().unwrap_or(b'\n');
        if !quote && matches!(c, b'-' | b'/') && b.get(i + 1) == Some(&c) {
            while i < b.len() && b[i] != b'\n' {
                i += 1;
            }
            continue;
        }
        match c {
            b'"' => quote = !quote,
            b'(' | b'[' | b'{' if !quote => depth += 1,
            b')' | b']' | b'}' if !quote => depth -= 1,
            b'\n' | b';' if !quote && depth <= 0 => {
                let a = skip(st, i);
                let (ws, we) = word_at(a);
                let w = src.get(ws..we).unwrap_or("");
                let after = skip(we, i);
                let sets = b.get(after) == Some(&b'=') && b.get(after + 1) != Some(&b'=');
                let line = src.get(a..i).unwrap_or("");
                if a < i {
                    match w {
                        _ if sets => push_line(&mut f, line),
                        "smooth" if !own_smooth => {}
                        "psi" | "name" | "about" | "look" | "loop" | "fps" => {}
                        "control" => {
                            // `control NAME [lo..hi] [= v] …`: NAME = v (else
                            // lo, else 0; a choice's first word, 0).
                            let (ns, ne) = word_at(skip(we, i));
                            if ns == ne {
                                return None;
                            }
                            let mut k = skip(ne, i);
                            let lo = k;
                            while k < i && b[k] != b'=' && b[k] != b'"' {
                                k += 1;
                            }
                            let num = |a: usize| {
                                let mut e = a;
                                while e < i
                                    && (b[e].is_ascii_digit()
                                        || b[e] == b'.'
                                        || (e == a && b[e] == b'-'))
                                {
                                    e += 1;
                                }
                                src.get(a..e).filter(|v| !v.is_empty() && *v != "-")
                            };
                            let v = if b.get(k) == Some(&b'=') {
                                num(skip(k + 1, i))
                            } else {
                                num(lo)
                            };
                            let mut l = String::from(src.get(ns..ne)?);
                            l.push_str(" = ");
                            l.push_str(v.unwrap_or("0"));
                            push_line(&mut f, &l);
                        }
                        "layer" | "draw" | "fn" | "table" | "sprite" | "palette" | "part"
                        | "use" => return None,
                        _ => push_line(&mut f, line),
                    }
                }
                st = i + 1;
            }
            _ => {}
        }
        i += 1;
    }
    f.push('}');
    let mut check = f.clone();
    check.push('\n');
    check.push_str(name);
    check.push_str("(x, y)");
    let mut p = alloc::boxed::Box::<Program>::default();
    crate::compile_into(&check, &mut p).ok()?;
    Some(f)
}

/// The loop `t` is divided by for a formula's `phase` (its `loop N` as
/// written, 8 without one), when it reads `phase` without setting its own
/// and repeats.
#[cfg(feature = "compiler")]
#[cfg_attr(target_arch = "xtensa", optimize(size))]
fn own_phase(src: &str) -> Option<&str> {
    let b = src.as_bytes();
    let mut lp = Some("8");
    let all = words(b);
    for &(i, w) in &all {
        if w == b"loop" {
            let k = space(b, i + w.len());
            let e = k + b[k..].iter().take_while(|c| c.is_ascii_alphanumeric() || **c == b'.').count();
            if e > k {
                lp = src.get(k..e).filter(|n| *n != "forever");
            }
        }
    }
    let reads = all.iter().any(|&(_, w)| w == b"phase");
    lp.filter(|_| reads && !sets(src, b"phase"))
}

/// Past spaces and tabs from `k`.
#[cfg(feature = "compiler")]
fn space(b: &[u8], mut k: usize) -> usize {
    while k < b.len() && matches!(b[k], b' ' | b'\t') {
        k += 1;
    }
    k
}

/// Whether `src` sets a value called `name` (`name = …`, or a control).
#[cfg(feature = "compiler")]
#[cfg_attr(target_arch = "xtensa", optimize(size))]
fn sets(src: &str, name: &[u8]) -> bool {
    let b = src.as_bytes();
    let all = words(b);
    all.iter().enumerate().any(|(n, &(i, w))| {
        let k = space(b, i + w.len());
        (w == name && b.get(k) == Some(&b'=') && b.get(k + 1) != Some(&b'='))
            || (w == b"control" && all.get(n + 1).is_some_and(|&(_, v)| v == name))
    })
}

/// The words of `b` outside comments and quotes: (where, the word).
#[cfg(feature = "compiler")]
#[cfg_attr(target_arch = "xtensa", optimize(size))]
fn words(b: &[u8]) -> alloc::vec::Vec<(usize, &[u8])> {
    let (mut out, mut i, mut quote) = (alloc::vec::Vec::new(), 0, false);
    while i < b.len() {
        let c = b[i];
        if !quote && matches!(c, b'-' | b'/') && b.get(i + 1) == Some(&c) {
            while i < b.len() && b[i] != b'\n' {
                i += 1;
            }
            continue;
        }
        quote ^= c == b'"';
        if !quote && (c.is_ascii_alphabetic() || c == b'_') && (i == 0 || !(b[i - 1].is_ascii_alphanumeric() || b[i - 1] == b'_' || b[i - 1] == b'.')) {
            let e = i + b[i..].iter().take_while(|c| c.is_ascii_alphanumeric() || **c == b'_').count();
            out.push((i, &b[i..e]));
            i = e;
            continue;
        }
        i += 1;
    }
    out
}

#[cfg(feature = "compiler")]
#[cfg_attr(target_arch = "xtensa", optimize(size))]
fn push_line(f: &mut String, l: &str) {
    for part in l.split('\n') {
        f.push_str("  ");
        f.push_str(part);
        f.push('\n');
    }
}

/// A formula's `look` line set to `blend` at `amount` percent (`look`
/// alone for over at 100, `look screen`, `look screen 40`, `look over
/// 30`), or taken out when `blend` is empty: a text edit ([`declare`]),
/// the one way the web app writes a look (its settings sheet). `None`
/// for a blend that is not one of [`BLENDS`].
#[cfg_attr(target_arch = "xtensa", optimize(size))]
pub fn set(src: &str, blend: &str, amount: u8) -> Option<String> {
    if blend.is_empty() {
        return Some(declare(src, "look", 0, ""));
    }
    if !BLENDS.contains(&blend) {
        return None;
    }
    let amount = amount.min(100);
    let mut l = String::from("look");
    if blend != "over" || amount < 100 {
        l.push(' ');
        l.push_str(blend);
    }
    if amount < 100 {
        l.push(' ');
        decimal(&mut l, u32::from(amount), 0, 0);
    }
    Some(declare(src, "look", 0, &l))
}

/// `src` with its `nth` declaration whose first word is `word` (`name`,
/// `about`, `control`, `cue`, `look`; `nth` counts `control`s and `cue`s)
/// replaced by `line`, taken out when `line` is empty, or — when there is
/// none — `line` put in among the declarations at the top, in their usual
/// order (`psi`, `name`, `about`, `control`, `cue`, `look`). Text only: the result is
/// not compiled (the caller does), and `line` is written as given. The
/// declarations are the statements at the formula's top whose first word
/// is one (blank lines and comments between them skipped), as the
/// compiler requires them to be: each ends at its line's end or at a `;`
/// outside quotes (a path's text has them all on one line, `; `-joined).
#[inline(never)]
#[cfg_attr(target_arch = "xtensa", optimize(size))]
pub fn declare(src: &str, word: &str, nth: usize, line: &str) -> String {
    const ORDER: [&str; 6] = ["psi", "name", "about", "control", "cue", "look"];
    let rank = |w: &str| ORDER.iter().position(|&o| o == w).unwrap_or(6);
    let me = rank(word);
    // (Bytes and `get`, never `[a..b]` of a str: a slice's panic brings
    // core::fmt, ~8 KB gz of the web module.)
    let b = src.as_bytes();
    let part = |a: usize, e: usize| src.get(a..e).unwrap_or("");
    // A statement: (start, end before its `;` or line break, past that).
    // The match, and where a new one goes: after the last declaration
    // ranked at or before `word` (and how it ended), else before the first.
    let (mut found, mut after, mut first, mut seen, mut at) = (None, None, None, 0, 0);
    while at < b.len() {
        while at < b.len() && matches!(b[at], b' ' | b'\t' | b'\r' | b'\n' | b';') {
            at += 1;
        }
        let i = at;
        let mut e = i;
        while e < b.len() && (b[e].is_ascii_alphanumeric() || b[e] == b'_') {
            e += 1;
        }
        let w = part(i, e);
        let mut k = e;
        while k < b.len() && matches!(b[k], b' ' | b'\t') {
            k += 1;
        }
        // Its end: `;` or the line's, outside quotes; a comment runs to
        // the line's end.
        let (mut end, mut quote) = (i, false);
        while end < b.len() && b[end] != b'\n' && (quote || b[end] != b';') {
            if !quote && matches!(b[end], b'-' | b'/') && b.get(end + 1) == Some(&b[end]) {
                while end < b.len() && b[end] != b'\n' {
                    end += 1;
                }
                break;
            }
            quote ^= b[end] == b'"';
            end += 1;
        }
        let next = (end + 1).min(b.len());
        if e == i && end > i && matches!(b[i], b'-' | b'/') && b.get(i + 1) == Some(&b[i]) {
            // A comment alone.
            at = next;
            continue;
        }
        // (`loop`, `fps` and `smooth` lines are the header's too, in any
        // order among the declarations.)
        if matches!(w, "loop" | "fps" | "smooth") && b.get(k) != Some(&b'=') {
            at = next;
            continue;
        }
        if i >= b.len() || rank(w) == 6 || b.get(k) == Some(&b'=') {
            break;
        }
        first.get_or_insert(i);
        if rank(w) <= me {
            after = Some((next, b.get(end) == Some(&b';')));
        }
        if w == word {
            if seen == nth {
                found = Some((i, end, next));
            }
            seen += 1;
        }
        at = next;
    }
    let mut o = String::with_capacity(src.len() + line.len() + 2);
    match found {
        Some((a, e, next)) => {
            o.push_str(part(0, a));
            if line.is_empty() {
                // The statement, its `;` or line break, the spaces after.
                let mut n = next;
                while b.get(e) == Some(&b';') && b.get(n) == Some(&b' ') {
                    n += 1;
                }
                o.push_str(part(n, b.len()));
            } else {
                o.push_str(line);
                o.push_str(part(e, b.len()));
            }
        }
        None if line.is_empty() => o.push_str(src),
        None => {
            let (p, semi) = match after {
                Some(x) => x,
                None => (first.unwrap_or(0), false),
            };
            o.push_str(part(0, p));
            if semi {
                // On a `; `-joined line: one more statement there.
                o.push(' ');
                o.push_str(line);
                o.push(';');
            } else {
                if p > 0 && b.get(p - 1) != Some(&b'\n') {
                    o.push('\n');
                }
                o.push_str(line);
                o.push('\n');
            }
            o.push_str(part(p, b.len()));
        }
    }
    o
}

/// `whole.frac` with `frac` in `places` decimal places, trailing zeros
/// (and a point with none after it) left out.
#[cfg_attr(target_arch = "xtensa", optimize(size))]
fn decimal(s: &mut String, whole: u32, frac: u32, places: u32) {
    let mut b = [0u8; 16];
    let mut n = 10;
    let mut w = whole;
    loop {
        n -= 1;
        b[n] = b'0' + (w % 10) as u8;
        w /= 10;
        if w == 0 {
            break;
        }
    }
    let mut end = 10;
    if frac > 0 {
        b[10] = b'.';
        let mut f = frac;
        for i in (0..places as usize).rev() {
            b[11 + i] = b'0' + (f % 10) as u8;
            f /= 10;
        }
        end = 11 + places as usize;
        while b[end - 1] == b'0' {
            end -= 1;
        }
    }
    for &c in &b[n..end] {
        s.push(char::from(c));
    }
}

/// A formula's `cue` lines as written ([`cue_set`]'s): each cue's name and
/// frames, in order, read from the text (a formula that does not compile
/// yet has them too), and where its statement is: (start, end of its code
/// before a comment, end, past its `;` or line break).
#[cfg_attr(target_arch = "xtensa", optimize(size))]
pub fn cue_lines(src: &str) -> Vec<(String, Vec<u16>, [usize; 4])> {
    let b = src.as_bytes();
    let part = |a: usize, e: usize| src.get(a..e).unwrap_or("");
    let word = |c: u8| c.is_ascii_alphanumeric() || c == b'_';
    let mut out = Vec::new();
    let mut at = 0;
    while at < b.len() {
        while at < b.len() && matches!(b[at], b' ' | b'\t' | b'\r' | b'\n' | b';') {
            at += 1;
        }
        let i = at;
        let mut e = i;
        while e < b.len() && word(b[e]) {
            e += 1;
        }
        let w = part(i, e);
        let mut k = e;
        while k < b.len() && matches!(b[k], b' ' | b'\t') {
            k += 1;
        }
        // Its end, and its code's end (before a comment, spaces off).
        let (mut end, mut quote, mut code) = (i, false, None);
        while end < b.len() && b[end] != b'\n' && (quote || b[end] != b';') {
            if !quote && matches!(b[end], b'-' | b'/') && b.get(end + 1) == Some(&b[end]) {
                code = Some(end);
                while end < b.len() && b[end] != b'\n' {
                    end += 1;
                }
                break;
            }
            quote ^= b[end] == b'"';
            end += 1;
        }
        let mut c = code.unwrap_or(end);
        while c > i && matches!(b[c - 1], b' ' | b'\t' | b'\r') {
            c -= 1;
        }
        let next = (end + 1).min(b.len());
        if e == i && end > i && matches!(b[i], b'-' | b'/') && b.get(i + 1) == Some(&b[i]) {
            at = next;
            continue;
        }
        let decl = matches!(w, "psi" | "name" | "about" | "control" | "look" | "cue" | "loop" | "fps" | "smooth");
        if i >= b.len() || !decl || b.get(k) == Some(&b'=') {
            break;
        }
        if w == "cue" {
            let mut n = k;
            while n < b.len() && word(b[n]) {
                n += 1;
            }
            let name = part(k, n);
            let frames = part(n, c)
                .trim_start()
                .strip_prefix('=')
                .unwrap_or("")
                .split(',')
                .filter_map(|f| f.trim().parse::<u16>().ok())
                .collect();
            if !name.is_empty() {
                out.push((String::from(name), frames, [i, c, end, next]));
            }
        }
        at = next;
    }
    out
}

/// `src` with cue `name`'s frames set to `frames` (`cue name = 4, 12`; a
/// comment after it kept), its line taken out when `frames` is empty, or
/// put in after the other cues when it has none: the editor's frame strip.
/// Text only, as [`declare`].
#[cfg_attr(target_arch = "xtensa", optimize(size))]
pub fn cue_set(src: &str, name: &str, frames: &[u16]) -> String {
    let mut line = String::from("cue ");
    line.push_str(name);
    line.push_str(" =");
    for (k, &f) in frames.iter().enumerate() {
        line.push_str(if k == 0 { " " } else { ", " });
        decimal(&mut line, u32::from(f), 0, 0);
    }
    let found = cue_lines(src).into_iter().position(|c| c.0 == name);
    match (found, frames.is_empty()) {
        (Some(k), false) => {
            let [a, c, ..] = cue_lines(src)[k].2;
            let mut o = String::with_capacity(src.len() + 8);
            o.push_str(src.get(..a).unwrap_or(""));
            o.push_str(&line);
            o.push_str(src.get(c..).unwrap_or(""));
            o
        }
        (Some(k), true) => declare(src, "cue", k, ""),
        (None, false) => declare(src, "cue", usize::MAX, &line),
        (None, true) => String::from(src),
    }
}
