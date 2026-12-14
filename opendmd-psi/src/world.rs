//! The built-in inputs (`opendmd-notes docs/research/psi-inputs.md` §3): values the
//! panel keeps about the world, which a Formula reads by name without a
//! line of its own (`daylight`, `sun.alt`, `replay.game` …), and the two
//! functions over them, `since(KEY)` (seconds since the key last changed)
//! and `was(KEY)` (its value before that).
//!
//! Each read is a frame value: the compiler gives it a scalar slot of its
//! own after the fixed inputs ([`crate::Program`]'s input list, in the
//! psb), and the player writes the slot once a frame from a [`World`],
//! held to the key's range, so anything made from it is hoisted and costs
//! nothing per pixel.
//!
//! **Defaults are the contract.** A key with no live value (no location
//! set, the clock not set, RePlayOS off) reads its default; `since` reads
//! [`SINCE_NEVER`] and `was` the default. Previews, thumbnails and the
//! gallery render at the defaults ([`World::default`]), so they are
//! reproducible.

use crate::fixed::ONE;

/// A built-in key: its number in the psb, its name, range and default
/// (Q16.16), and whether it is a whole number (what it means: [`about`]).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Key {
    pub id: u8,
    pub name: &'static str,
    pub lo: i32,
    pub hi: i32,
    pub default: i32,
    pub whole: bool,
}

/// Key numbers (the psb's; never reused: a new key takes the next).
pub mod id {
    pub const DAYLIGHT: u8 = 1;
    pub const SUN_ALT: u8 = 2;
    pub const MOON_PHASE: u8 = 3;
    pub const SEASON: u8 = 4;
    pub const YEARDAY: u8 = 5;
    pub const NIGHT: u8 = 6;
    pub const BRIGHT: u8 = 7;
    pub const REPLAY_PLAYING: u8 = 8;
    pub const REPLAY_PLATFORM: u8 = 9;
    pub const REPLAY_GAME: u8 = 10;
    pub const GIF_FRAME: u8 = 11;
    pub const GIF_T: u8 = 12;
    pub const GIF_LOOP: u8 = 13;
}

/// Room for this many keys (numbers 1 to `MAX_KEYS − 1`; 0 is none): the
/// built-ins and room to grow (to 15), then a Formula's cues
/// ([`CUE_FIRST`]).
pub const MAX_KEYS: usize = CUE_FIRST as usize + MAX_CUES;

/// A Formula's cues (`cue strike = 4, 12`): at most this many …
pub const MAX_CUES: usize = 4;
/// … of at most this many frames each.
pub const MAX_CUE_FRAMES: usize = 8;
/// Cue `k` is read as key `CUE_FIRST + k` (`strike`: which of its frames
/// went up last, from 0; `since(strike)`: the seconds since; `was(strike)`:
/// which before that). Not in [`KEYS`]: a cue's name is the Formula's own.
pub const CUE_FIRST: u8 = 16;

/// `since` of a key that never changed: 32,767 s (Q16.16's reach, ~9 h).
pub const SINCE_NEVER: i32 = 32767 << 16;
/// A real `since` is held at 32,766 s (language review A5), so 32,767
/// means "never changed" and nothing else, however long a change is past.
pub const SINCE_HELD: i32 = 32766 << 16;

/// What a read of a key is: its value, `since(KEY)` or `was(KEY)` (the
/// top two bits of an input's byte in the program, its key the low six).
pub const VALUE: u8 = 0;
pub const SINCE: u8 = 1;
pub const WAS: u8 = 2;

/// An input's byte: key `id`, read as `what`.
#[inline]
pub const fn input_byte(id: u8, what: u8) -> u8 {
    id | what << 6
}

/// The highest platform number `replay.platform` reads (the closed
/// platform list's places, 1 up; 0 none).
pub const MAX_PLATFORM: i32 = 127;

/// The most `gif.frame` reads: frames of a GIF's loop, counted from 0.
pub const MAX_GIF_FRAME: i32 = 4095;
/// The most `gif.t` reads: seconds into a GIF's loop.
pub const MAX_GIF_T: i32 = 3600;
/// The most `gif.loop` reads.
pub const MAX_GIF_LOOP: i32 = 32767;

/// The built-in keys.
pub const KEYS: [Key; 13] = [
    Key {
        id: id::DAYLIGHT,
        name: "daylight",
        lo: 0,
        hi: ONE,
        default: ONE,
        whole: false,
    },
    Key {
        id: id::SUN_ALT,
        name: "sun.alt",
        lo: -ONE / 4,
        hi: ONE / 4,
        default: 6554,
        whole: false,
    },
    Key {
        id: id::MOON_PHASE,
        name: "moon.phase",
        lo: 0,
        hi: ONE,
        default: ONE / 2,
        whole: false,
    },
    Key {
        id: id::SEASON,
        name: "season",
        lo: 0,
        hi: ONE,
        default: ONE / 2,
        whole: false,
    },
    Key {
        id: id::YEARDAY,
        name: "yearday",
        lo: 0,
        hi: 365 << 16,
        default: 172 << 16,
        whole: true,
    },
    Key {
        id: id::NIGHT,
        name: "night",
        lo: 0,
        hi: ONE,
        default: 0,
        whole: true,
    },
    Key {
        id: id::BRIGHT,
        name: "bright",
        lo: 0,
        hi: ONE,
        default: ONE,
        whole: false,
    },
    Key {
        id: id::REPLAY_PLAYING,
        name: "replay.playing",
        lo: 0,
        hi: ONE,
        default: 0,
        whole: true,
    },
    Key {
        id: id::REPLAY_PLATFORM,
        name: "replay.platform",
        lo: 0,
        hi: MAX_PLATFORM << 16,
        default: 0,
        whole: true,
    },
    Key {
        id: id::REPLAY_GAME,
        name: "replay.game",
        lo: 0,
        hi: ONE,
        default: 0,
        whole: false,
    },
    // A GIF's own Formula reads the GIF under it (the player writes these
    // for that Formula only; anywhere else they read their defaults, and
    // `gif.t` reads `t`: [`World::gif`]).
    Key {
        id: id::GIF_FRAME,
        name: "gif.frame",
        lo: 0,
        hi: MAX_GIF_FRAME << 16,
        default: 0,
        whole: true,
    },
    Key {
        id: id::GIF_T,
        name: "gif.t",
        lo: 0,
        hi: MAX_GIF_T << 16,
        default: 0,
        whole: false,
    },
    Key {
        id: id::GIF_LOOP,
        name: "gif.loop",
        lo: 0,
        hi: MAX_GIF_LOOP << 16,
        default: 0,
        whole: true,
    },
];

/// What each of [`KEYS`] means, in its order (the compiler's and the
/// tools': the player carries none of it).
#[cfg(feature = "compiler")]
pub const ABOUT: [&str; 13] = [
    "how light it is outside, 0 at night to 1 by day (civil twilight between, the sun 6° under the horizon to 6° over); 1 without a location",
    "the sun's height in turns: 0 on the horizon, 0.25 straight up, below 0 at night; 0.1 without a location",
    "the moon's phase in turns: 0 new, 0.5 full; 0.5 before the clock is set",
    "the time of year in turns for the panel's hemisphere: 0 midwinter, 0.5 midsummer; 0.5 without a location",
    "the day of the year, 0 on 1 January to 365; 172 (midsummer) before the clock is set",
    "1 while the panel's night mode has it dimmed, else 0",
    "the panel's brightness, 0 to 1 of its maximum",
    "1 while RePlayOS plays a game, else 0 (and 0 when it isn't followed)",
    "the playing game's platform as a number (its place in the panel's platform list, from 1); 0 when none",
    "a number for the playing game, 0 to 1: different for each game, the same each time it plays (a hue, a seed); 0 when none",
    "for a GIF's own Formula, the GIF's frame on screen, counting from 0 in each loop; 0 anywhere else",
    "for a GIF's own Formula, seconds into the GIF's loop, moving between its frames; anywhere else the same as t",
    "for a GIF's own Formula, how many times the GIF has looped since it came on; 0 anywhere else",
];

/// What key `id` means ("" for none).
#[cfg(feature = "compiler")]
pub fn about(id: u8) -> &'static str {
    KEYS.iter().position(|k| k.id == id).map_or("", |i| ABOUT[i])
}

/// The key named `name` (`sun.alt`).
pub fn key(name: &str) -> Option<&'static Key> {
    KEYS.iter().find(|k| k.name == name)
}

/// The key numbered `id`.
pub fn key_by_id(id: u8) -> Option<&'static Key> {
    KEYS.iter().find(|k| k.id == id)
}

/// Whether key `id` is one of a GIF's own (`gif.frame`, `gif.t`,
/// `gif.loop`): it moves with the GIF, as `t` does.
pub const fn is_gif_key(id: u8) -> bool {
    matches!(id, id::GIF_FRAME | id::GIF_T | id::GIF_LOOP)
}

/// Whether key `id` is one of a Formula's cues ([`CUE_FIRST`]).
pub const fn is_cue(id: u8) -> bool {
    id >= CUE_FIRST && id < CUE_FIRST + MAX_CUES as u8
}

/// Whether `name` is a group of dotted keys (`sun`, `moon`, `replay`).
pub fn is_group(name: &str) -> bool {
    KEYS.iter()
        .any(|k| k.name.split_once('.').is_some_and(|(g, _)| g == name))
}

/// The range a read of key `id` as `what` holds to (Q16.16).
pub fn range(id: u8, what: u8) -> (i32, i32) {
    match (key_by_id(id), what) {
        (_, SINCE) => (0, SINCE_NEVER),
        (Some(k), _) => (k.lo, k.hi),
        (None, _) if is_cue(id) => (0, (MAX_CUE_FRAMES as i32 - 1) << 16),
        (None, _) => (0, 0),
    }
}

/// What the built-in keys read for a frame: each key's value, its value
/// before its last change, and the seconds since that change (Q16.16; the
/// default's [`SINCE_NEVER`] when it never changed). Indexed by key
/// number. [`Default`] is every key's default: what previews show.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct World {
    pub value: [i32; MAX_KEYS],
    pub was: [i32; MAX_KEYS],
    pub since: [i32; MAX_KEYS],
    /// A GIF is under the Formula (its own Formula): the `gif.` keys are
    /// the GIF's. False, `gif.t` reads `t` (a Formula alone, a look, a
    /// preview: it plays as it would over a GIF that starts with it).
    pub gif: bool,
}

impl Default for World {
    fn default() -> Self {
        let mut w = World {
            value: [0; MAX_KEYS],
            was: [0; MAX_KEYS],
            since: [SINCE_NEVER; MAX_KEYS],
            gif: false,
        };
        for k in &KEYS {
            w.value[k.id as usize] = k.default;
            w.was[k.id as usize] = k.default;
        }
        w
    }
}

impl World {
    /// The read of an input byte ([`input_byte`]), held to its range.
    #[inline]
    pub fn read(&self, byte: u8) -> i32 {
        let (id, what) = (byte & 63, byte >> 6);
        let i = id as usize % MAX_KEYS;
        let v = match what {
            // (A change's seconds are held at SINCE_HELD; only a key that
            // never changed reads SINCE_NEVER.)
            SINCE if self.since[i] == SINCE_NEVER => SINCE_NEVER,
            SINCE => self.since[i].min(SINCE_HELD),
            WAS => self.was[i],
            _ => self.value[i],
        };
        let (lo, hi) = range(id, what);
        v.clamp(lo, hi)
    }

    /// The read of input byte `byte` in a frame whose `t` is `t`: `gif.t`
    /// reads `t` (held to its range) when no GIF is under the Formula
    /// ([`gif`](Self::gif)); anything else as [`read`](Self::read).
    #[inline]
    pub fn read_at(&self, byte: u8, t: i32) -> i32 {
        if byte == input_byte(id::GIF_T, VALUE) && !self.gif {
            return t.clamp(0, MAX_GIF_T << 16);
        }
        self.read(byte)
    }

    /// The GIF under a GIF's own Formula, for a frame: the frame on screen
    /// (from 0 in each loop), the seconds into its loop and the loops
    /// since it came on (Q16.16 seconds for `t`); `since(gif.frame)` is
    /// the time the frame has been up (`into`, Q16.16 s) and
    /// `was(gif.frame)` the frame before it.
    pub fn set_gif(&mut self, frame: u32, t: i32, loops: u32, into: i32, was_frame: u32) {
        let q = |v: u32, max: i32| (v.min(max as u32) as i32) << 16;
        self.gif = true;
        let f = id::GIF_FRAME as usize;
        self.value[f] = q(frame, MAX_GIF_FRAME);
        self.was[f] = q(was_frame, MAX_GIF_FRAME);
        self.since[f] = into.max(0);
        let g = id::GIF_T as usize;
        self.value[g] = t;
        self.was[g] = t;
        self.since[g] = into.max(0);
        let l = id::GIF_LOOP as usize;
        self.value[l] = q(loops, MAX_GIF_LOOP);
        self.was[l] = q(loops.saturating_sub(1), MAX_GIF_LOOP);
        self.since[l] = if loops == 0 { SINCE_NEVER } else { t.max(0) };
    }

    /// Cue `k` ([`CUE_FIRST`]) as [`CueClock`] keeps it: which of its
    /// frames went up last, which before, and the seconds since (Q16.16;
    /// [`SINCE_NEVER`] before the first).
    pub fn set_cue(&mut self, k: usize, which: u8, was: u8, since: i32) {
        let i = CUE_FIRST as usize + k.min(MAX_CUES - 1);
        self.value[i] = i32::from(which) << 16;
        self.was[i] = i32::from(was) << 16;
        self.since[i] = since;
    }

    /// Set key `id` to `v` at once as a live change (the preview's "make it
    /// change"): `was` the value it had, `since` 0. The same value is no
    /// change.
    pub fn change(&mut self, id: u8, v: i32) {
        let i = id as usize % MAX_KEYS;
        if self.value[i] != v {
            self.was[i] = self.value[i];
            self.value[i] = v;
            self.since[i] = 0;
        }
    }
}

/// A Formula's cues, `cue NAME = f, f, …`: frames of the GIF under a GIF's
/// own Formula, named. Cue `k` is `frames[k][..len[k]]` (frame numbers
/// in the GIF's loop, from 0); `n` cues. In the compiled program and its
/// psb (flag bit 3, ABI 5).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[repr(C)]
pub struct Cues {
    pub n: u8,
    pub len: [u8; MAX_CUES],
    pub frames: [[u16; MAX_CUE_FRAMES]; MAX_CUES],
}

impl Cues {
    /// Cue `k`'s frames.
    pub fn frames(&self, k: usize) -> &[u16] {
        match self.frames.get(k) {
            Some(f) if k < self.n as usize => &f[..(self.len[k] as usize).min(MAX_CUE_FRAMES)],
            _ => &[],
        }
    }

    /// Whether it has none.
    pub fn is_empty(&self) -> bool {
        self.n == 0
    }

    /// Well formed: at most [`MAX_CUES`] cues of 1 to [`MAX_CUE_FRAMES`]
    /// frames, each frame at most [`MAX_GIF_FRAME`] and once in its cue,
    /// nothing past them.
    pub fn valid(&self) -> bool {
        let n = self.n as usize;
        n <= MAX_CUES
            && (0..MAX_CUES).all(|k| {
                let l = self.len[k] as usize;
                if k >= n {
                    return l == 0 && self.frames[k].iter().all(|&f| f == 0);
                }
                let f = &self.frames[k];
                (1..=MAX_CUE_FRAMES).contains(&l)
                    && f[..l].iter().all(|&v| i32::from(v) <= MAX_GIF_FRAME)
                    && f[l..].iter().all(|&v| v == 0)
                    && (0..l).all(|i| !f[..i].contains(&f[i]))
            })
    }
}

/// When each cue last went up, as the panel keeps it for a GIF's own
/// Formula: fed every GIF frame as it goes up ([`frame`](Self::frame): a
/// compare per cue frame), read at each of the Formula's frames
/// ([`write`](Self::write)). Times are the GIF's own position (ms since
/// it came on, the sum of the frames' delays), so `since(NAME)` is 0 on the
/// refresh the frame goes up and counts in the GIF's time, as `t` does.
/// A few bytes a cue; nothing allocated.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CueClock {
    /// When cue `k` last went up (ms), [`u32::MAX`] never.
    at: [u32; MAX_CUES],
    /// Which of its frames that was, and which before.
    which: [u8; MAX_CUES],
    was: [u8; MAX_CUES],
    /// The GIF frame last told: its loop and its frame in the loop.
    last: Option<(u32, u32)>,
}

impl Default for CueClock {
    fn default() -> Self {
        CueClock {
            at: [u32::MAX; MAX_CUES],
            which: [0; MAX_CUES],
            was: [0; MAX_CUES],
            last: None,
        }
    }
}

impl CueClock {
    /// GIF frame `frame` of loop `laps` went up at `pos_ms` (the GIF's
    /// position). A frame the player passed without telling (none does
    /// today; a transition's steps, a lost tick) counts as gone up with
    /// this one: the frames after the last told, in its loop, then from 0
    /// in this one. The same frame again is nothing new; an earlier one (a
    /// new start) starts the record again.
    pub fn frame(&mut self, cues: &Cues, laps: u32, frame: u32, pos_ms: u32) {
        let prev = self.last;
        if prev == Some((laps, frame)) {
            return;
        }
        if prev.is_some_and(|(l, f)| laps < l || (laps == l && frame < f)) {
            *self = CueClock::default();
        }
        let prev = self.last;
        self.last = Some((laps, frame));
        for k in 0..(cues.n as usize).min(MAX_CUES) {
            // The latest of its frames gone up: the highest at or before
            // this one in this loop, else (loops passed) the highest after
            // the last told.
            let mut best: Option<(bool, u32, u8)> = None;
            for (i, &f) in cues.frames(k).iter().enumerate() {
                let f = u32::from(f);
                let now = f <= frame && prev.is_none_or(|(l, p)| l < laps || f > p);
                let before = !now && prev.is_some_and(|(l, p)| l < laps && f > p);
                if now || before {
                    let c = (now, f, i as u8);
                    if best.is_none_or(|b| (c.0, c.1) > (b.0, b.1)) {
                        best = Some(c);
                    }
                }
            }
            // (Only the frame itself on a first tell: none passed.)
            if let Some((.., i)) = best.filter(|b| prev.is_some() || b.1 == frame) {
                self.was[k] = self.which[k];
                self.which[k] = i;
                self.at[k] = pos_ms;
            }
        }
    }

    /// The cues into `world` at the GIF's position `pos_ms`.
    pub fn write(&self, cues: &Cues, world: &mut World, pos_ms: u32) {
        for k in 0..(cues.n as usize).min(MAX_CUES) {
            let since = match self.at[k] {
                u32::MAX => SINCE_NEVER,
                at => crate::Inputs::at_ms(pos_ms.saturating_sub(at)),
            };
            let was = if self.at[k] == u32::MAX { 0 } else { self.was[k] };
            world.set_cue(k, self.which[k], was, since);
        }
    }
}

/// The cues at `pos_ms` into a GIF whose frames last `delays` ms (the
/// previews' and `psi check --over`'s, which know the GIF's frames ahead):
/// what a [`CueClock`] fed every frame from the GIF's start would hold,
/// worked out from the two loops before (each cue frame comes round once a
/// loop). Into `world` as [`CueClock::write`].
pub fn cues_at(cues: &Cues, delays: &[u32], pos_ms: u32, world: &mut World) {
    let mut c = CueClock::default();
    let n = delays.len();
    let len: u64 = delays.iter().map(|&d| u64::from(d)).sum();
    if n == 0 || len == 0 || cues.is_empty() {
        c.write(cues, world, pos_ms);
        return;
    }
    let laps = (u64::from(pos_ms) / len) as u32;
    let first = laps.saturating_sub(2);
    let mut at = u64::from(first) * len;
    'all: for lap in first..=laps {
        for (f, &d) in delays.iter().enumerate() {
            if at > u64::from(pos_ms) {
                break 'all;
            }
            c.frame(cues, lap, f as u32, at.min(u64::from(u32::MAX)) as u32);
            at += u64::from(d);
        }
    }
    c.write(cues, world, pos_ms);
}
