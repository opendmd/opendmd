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

/// What the player does with a GIF's own Formula as files start: the
/// bookkeeping of the firmware's looks (`formula_look`), apart from them so
/// it is tested on the host.
///
/// A file starts ([`started`](Self::started)): the Formula on screen goes,
/// whatever file it was for (ordinals start again at 1 with every new
/// engine, so "the same ordinal" says nothing then). If the new file has
/// one, it is due; if not, the setting's look is due back. Both are done
/// after the frame is up ([`take`](Self::take)), never while a transition
/// runs, and a due Formula for a file no longer on screen is dropped.
#[derive(Debug, Default)]
pub struct Slot {
    held: bool,
    due: Option<u64>,
    saved_back: bool,
}

/// What [`Slot::take`] says to do now.
#[derive(Debug, PartialEq, Eq)]
pub enum Due {
    /// Nothing.
    None,
    /// Read and build the Formula of the file on screen (ordinal).
    Formula(u64),
    /// Build the setting's look again (let go for a GIF's own Formula).
    Saved,
}

impl Slot {
    pub const fn new() -> Slot {
        Slot { held: false, due: None, saved_back: false }
    }

    /// File `ordinal` started; `has`: it has a Formula of its own;
    /// `saved_off`: the setting's look was let go for one. True: let the
    /// Formula held go now (it was the file before's).
    pub fn started(&mut self, ordinal: u64, has: bool, saved_off: bool) -> bool {
        let drop = core::mem::take(&mut self.held);
        self.due = has.then_some(ordinal);
        self.saved_back = !has && saved_off;
        drop
    }

    /// Something is due ([`take`](Self::take)).
    pub fn pending(&self) -> bool {
        self.due.is_some() || self.saved_back
    }

    /// What to do now, after a frame of `playing` (the file on screen's
    /// ordinal) went up; `transitioning`: a transition runs (nothing now,
    /// all of it kept).
    pub fn take(&mut self, playing: Option<u64>, transitioning: bool) -> Due {
        if transitioning {
            return Due::None;
        }
        if let Some(o) = self.due.take() {
            if playing == Some(o) {
                return Due::Formula(o);
            }
        }
        if core::mem::take(&mut self.saved_back) {
            return Due::Saved;
        }
        Due::None
    }

    /// The Formula of the file on screen was built and is held.
    pub fn loaded(&mut self) {
        self.held = true;
    }

    /// It did not build: the setting's look is due back.
    pub fn failed(&mut self, saved_off: bool) {
        self.held = false;
        self.saved_back = saved_off;
    }

    /// A Formula is held.
    pub fn held(&self) -> bool {
        self.held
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

    /// Ordinals start again at 1 with a new engine: the Formula of the
    /// first engine's file 1 does not stay over the second's file 1.
    #[test]
    fn a_new_start_lets_the_formula_go_whatever_its_ordinal() {
        let mut s = Slot::new();
        assert!(!s.started(1, true, false));
        assert_eq!(s.take(Some(1), false), Due::Formula(1));
        s.loaded();
        // A new engine: its first file is ordinal 1 again, with none.
        assert!(s.started(1, false, true));
        assert!(!s.held());
        assert_eq!(s.take(Some(1), false), Due::Saved);
        assert_eq!(s.take(Some(1), false), Due::None);
    }

    /// Nothing is read during a transition; then the file on screen's
    /// Formula, and one for a file gone already is dropped.
    #[test]
    fn a_transition_holds_what_is_due() {
        let mut s = Slot::new();
        s.started(4, true, false);
        assert!(s.pending());
        assert_eq!(s.take(Some(4), true), Due::None);
        assert!(s.pending());
        assert_eq!(s.take(Some(4), false), Due::Formula(4));
        assert!(!s.pending());
        // Due for 5, but 6 is on screen by then: dropped.
        s.started(5, true, false);
        assert_eq!(s.take(Some(6), false), Due::None);
        assert!(!s.pending());
        // One that does not build: the setting's look back.
        s.started(7, true, true);
        assert_eq!(s.take(Some(7), false), Due::Formula(7));
        s.failed(true);
        assert_eq!(s.take(Some(7), false), Due::Saved);
    }
}
