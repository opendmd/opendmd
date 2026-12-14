//! GIFs with a Formula of their own (`opendmd_core::layout::gif_formula`):
//! the list of them the player keeps (`opendmd_core::gif_formulas::Known`,
//! one 8-byte key a GIF), filled once a start by `card_formulas`' walk of
//! `/formulas/gifs/` and kept by the API's writes, moves and deletes
//! ([`file_changed`]), so a GIF starting asks memory, never the card,
//! whether it has one (`formula_look::Looks::started`).

use opendmd_core::gif_formulas::Known;
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::Mutex;

static KNOWN: Mutex<Known> = Mutex::new(Known::new());

/// Which GIF's own Formula was written or deleted over the API since the
/// main loop last looked ([`changed`]): its key ([`key`]); 0 none,
/// `u32::MAX` more than one (or the list replaced). Only the GIF on
/// screen's is found again (`formula_look::Looks::load_gif`).
static CHANGED: AtomicU32 = AtomicU32::new(0);

/// A GIF path's key for [`CHANGED`] (FNV-1a, lower case; never 0 or MAX;
/// two GIFs alike only find theirs again for nothing).
fn key(gif: &str) -> u32 {
    let h = gif.bytes().fold(0x811c_9dc5u32, |h, b| (h ^ u32::from(b.to_ascii_lowercase())).wrapping_mul(0x0100_0193));
    h.clamp(1, u32::MAX - 1)
}

fn note(k: u32) {
    let _ = CHANGED.fetch_update(Ordering::Relaxed, Ordering::Relaxed, |was| Some(if was == 0 || was == k { k } else { u32::MAX }));
}

/// Some GIF's own Formula changed since [`changed`] was last asked.
#[cfg_attr(not(feature = "psi"), allow(dead_code))]
pub fn any_changed() -> bool {
    CHANGED.load(Ordering::Relaxed) != 0
}

/// Whether `gif`'s own Formula changed since the last ask (the note
/// cleared either way).
#[cfg_attr(not(feature = "psi"), allow(dead_code))]
pub fn changed(gif: &str) -> bool {
    match CHANGED.swap(0, Ordering::Relaxed) {
        0 => false,
        u32::MAX => true,
        k => k == key(gif),
    }
}

/// Whether the GIF at `path` (a playlist path) has a Formula of its own.
#[cfg_attr(not(feature = "psi"), allow(dead_code))] // (none drawn without Formulas)
pub fn has(path: &str) -> bool {
    KNOWN.lock().is_ok_and(|k| k.has(path))
}

/// Whether the GIF at `path` may have a Formula of its own on the card:
/// known to, or the list is full (or not kept: a build without Formulas),
/// so the card is asked. A move or delete looks no further otherwise.
pub fn may_have(path: &str) -> bool {
    !cfg!(feature = "psi") || KNOWN.lock().map_or(true, |k| k.has(path) || k.is_full())
}

/// The list a start's walk found, in place of the one before.
#[cfg_attr(not(feature = "psi"), allow(dead_code))]
pub fn replace(known: Known) {
    if let Ok(mut k) = KNOWN.lock() {
        *k = known;
    }
    note(u32::MAX);
}

/// (GIFs known to have one, the list full.)
#[cfg_attr(not(feature = "psi"), allow(dead_code))]
pub fn counts() -> (usize, bool) {
    KNOWN.lock().map_or((0, false), |k| (k.len(), k.is_full()))
}

/// A handler wrote (`removed` false) or deleted the card file `card`
/// (card-absolute): if it is a GIF's own Formula (`/formulas/gifs/…`), the
/// list follows and the main loop is told. Every writer comes through
/// `PUT`/`DELETE /api/files` and the move, so through here.
pub fn file_changed(card: &str, removed: bool) {
    let gif = KNOWN.lock().ok().and_then(|mut k| k.file_changed(card, removed));
    if let Some(gif) = gif {
        log::info!(
            "formulas: {} its own Formula {}",
            crate::short(&gif),
            if removed { "file deleted" } else { "written" }
        );
        note(key(&gif));
        crate::wake::kick();
    }
}
