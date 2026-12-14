//! The GIFs that have a Formula of their own (`layout::gif_formula`: a GIF
//! with a Formula), as the player keeps them: one 8-byte key per GIF
//! ([`crate::sidecar::path_key`] of the GIF's path), sorted, so a GIF
//! starting is a binary search in memory and never a lookup on the card
//! (a failed open on FAT is a directory scan: 5-144 ms). The player fills it
//! once at start-up from one walk of `/formulas/gifs/`, and keeps it as the
//! API writes, moves and deletes the files. At most [`MAX`] (2 KB); past
//! that [`Known::is_full`] says so (the status shows it) and the GIFs past
//! it play plain.

use crate::layout;
use crate::sidecar::path_key;

/// The most GIFs with a Formula the list holds.
pub const MAX: usize = 256;

/// The list: the keys, sorted, and whether one was left out for want of
/// room.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Known {
    keys: Vec<u64>,
    full: bool,
}

impl Known {
    pub const fn new() -> Known {
        Known { keys: Vec::new(), full: false }
    }

    /// Whether the GIF at `gif_path` has a Formula of its own.
    pub fn has(&self, gif_path: &str) -> bool {
        self.keys.binary_search(&path_key(gif_path)).is_ok()
    }

    /// The GIF at `gif_path` has one now. False when the list is full (or
    /// the heap had no room): it is left out and [`is_full`](Self::is_full).
    pub fn add(&mut self, gif_path: &str) -> bool {
        let k = path_key(gif_path);
        match self.keys.binary_search(&k) {
            Ok(_) => true,
            Err(i) => {
                if self.keys.len() >= MAX || self.keys.try_reserve(1).is_err() {
                    self.full = true;
                    return false;
                }
                self.keys.insert(i, k);
                true
            }
        }
    }

    /// The GIF at `gif_path` has none now.
    pub fn remove(&mut self, gif_path: &str) {
        if let Ok(i) = self.keys.binary_search(&path_key(gif_path)) {
            self.keys.remove(i);
        }
    }

    /// A card Formula file was written (`removed` false) or deleted: if it
    /// is a GIF's own (`/formulas/gifs/…`, either its `.psi` or `.psb`),
    /// the list follows, and the GIF's path is returned. Written: the GIF
    /// has one. Deleted: its `.psi` gone, the GIF has none (its `.psb` alone
    /// gone leaves it: the player compiles it again).
    pub fn file_changed(&mut self, card_path: &str, removed: bool) -> Option<String> {
        let gif = layout::formula_gif(card_path)?;
        let psi = card_path.len() >= 4 && card_path[card_path.len() - 4..].eq_ignore_ascii_case(".psi");
        if !removed {
            self.add(&gif);
        } else if psi {
            self.remove(&gif);
        }
        Some(gif)
    }

    pub fn len(&self) -> usize {
        self.keys.len()
    }

    pub fn is_empty(&self) -> bool {
        self.keys.is_empty()
    }

    /// A GIF was left out: the list holds [`MAX`].
    pub fn is_full(&self) -> bool {
        self.full
    }

    /// Start again (a new walk of the card).
    pub fn clear(&mut self) {
        self.keys.clear();
        self.full = false;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_list_finds_a_gif_by_its_path_as_fat_does() {
        let mut k = Known::new();
        assert!(!k.has("/gifs/Originals/Blacksmith.gif"));
        assert!(k.add("/gifs/Originals/Blacksmith.gif"));
        assert!(k.has("/GIFS/originals/BLACKSMITH.GIF"), "FAT compares names without case");
        assert!(!k.has("/gifs/Originals/Other.gif"));
        k.remove("/gifs/originals/blacksmith.gif");
        assert!(k.is_empty());
        // The API's writes and deletes: either file adds; only the source's
        // delete removes; anything else is not the list's.
        assert_eq!(k.file_changed("/formulas/gifs/Originals/Blacksmith.psb", false).as_deref(), Some("/gifs/Originals/Blacksmith.gif"));
        assert!(k.has("/gifs/Originals/Blacksmith.gif"));
        k.file_changed("/formulas/gifs/Originals/Blacksmith.psb", true);
        assert!(k.has("/gifs/Originals/Blacksmith.gif"), "the compiled file alone gone");
        k.file_changed("/formulas/gifs/Originals/Blacksmith.psi", true);
        assert!(!k.has("/gifs/Originals/Blacksmith.gif"));
        assert_eq!(k.file_changed("/formulas/plasma.psi", false), None);
        assert!(k.is_empty());
    }

    #[test]
    fn the_list_stops_at_its_most_and_says_so() {
        let mut k = Known::new();
        for n in 0..MAX {
            assert!(k.add(&format!("/gifs/a/{n}.gif")));
        }
        assert!(!k.is_full());
        assert!(k.add("/gifs/a/0.gif"), "one it has is no new one");
        assert!(!k.add("/gifs/a/more.gif"));
        assert!(k.is_full() && k.len() == MAX && !k.has("/gifs/a/more.gif"));
        assert!((0..MAX).all(|n| k.has(&format!("/gifs/a/{n}.gif"))));
        k.clear();
        assert!(!k.is_full() && k.is_empty());
    }
}
