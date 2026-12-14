//! GIFs with a Formula of their own (`opendmd_core::layout::gif_formula`):
//! the list of them the player keeps (`opendmd_core::gif_formulas::Known`,
//! one 8-byte key a GIF), filled once a start by `card_formulas`' walk of
//! `/formulas/gifs/` and kept by the API's writes, moves and deletes
//! ([`file_changed`]), so a GIF starting asks memory, never the card,
//! whether it has one (`formula_look::Looks::started`).

use opendmd_core::gif_formulas::Known;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

static KNOWN: Mutex<Known> = Mutex::new(Known::new());

/// A GIF's own Formula was written or deleted over the API since the main
/// loop last looked: the GIF on screen's is found again
/// (`formula_look::Looks::load_gif`).
pub static CHANGED: AtomicBool = AtomicBool::new(false);

/// Whether the GIF at `path` (a playlist path) has a Formula of its own.
#[cfg_attr(not(feature = "psi"), allow(dead_code))] // (none drawn without Formulas)
pub fn has(path: &str) -> bool {
    KNOWN.lock().is_ok_and(|k| k.has(path))
}

/// The list a start's walk found, in place of the one before.
#[cfg_attr(not(feature = "psi"), allow(dead_code))]
pub fn replace(known: Known) {
    if let Ok(mut k) = KNOWN.lock() {
        *k = known;
    }
    CHANGED.store(true, Ordering::Relaxed);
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
        CHANGED.store(true, Ordering::Relaxed);
        crate::wake::kick();
    }
}
