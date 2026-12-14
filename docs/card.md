# The card

A DMDoS card root looks like:

```
gifs/<Category>/<file>.gif    18 categories: Consoles, Arcade, Pinball_Short,
                              Halloween, XMAS, Other, "NEW 2021", ...
logos/
filelist.txt
filelist.hall                 seasonal subsets, same format
filelist.xmas
```

`filelist.txt` is one path per line: LF-separated, leading slash, no BOM, in
insertion order rather than sorted. The stock firmware reads only
`/filelist.txt` and plays it sequentially. OpenDMD is tolerant on input (BOM,
CRLF, blank lines, trailing whitespace) and canonical on output (one path per
line, LF-terminated — byte-identical to the shipped card file).

Every GIF in the archive is 128x32 except two strays (132x32 and 135x32).
Mismatched sizes are centred and cropped, never resampled — it is pixel art and
any scaling filter ruins it.

A GIF's own Formula (`docs/api.md`, "A GIF's own Formula") is found from
the GIF's path, `/gifs/` swapped for `/formulas/gifs/` and `.gif` for
`.psi` (`opendmd_core::layout::gif_formula`), with its compiled `.psb`
beside it:

```
gifs/Originals/Blacksmith.gif
formulas/gifs/Originals/Blacksmith.psi    drawn over that GIF when it plays
formulas/gifs/Originals/Blacksmith.psb
```

The GIF's bytes are never touched. At each start the display lists
`/formulas/gifs/` once (a listing a folder: up to 64 folders, 4 deep, none
whose name starts with a dot) and keeps the GIFs that have one
in memory, 8 bytes each, 256 at most; a GIF starting asks that list, never
the card.

## Prepared copies

A prepared copy is the same animation re-encoded as a standard GIF that is
cheap for the player: every frame already composited into one global
palette, each frame after the first sent as only the rectangle that changed,
and the LZW codes capped at 9 bits (an `OPENDMD1LZW` application extension
says so). The player decodes it with a small streaming decoder in **~16 KB**
of heap including the 12 KB canvas, against ~27 KB for the original through
the same decoder and ~54 KB through the `gif` crate — headroom the ESP32
spends on WiFi and serving — and it reads ~40% fewer bytes off the card:
across the stock card the copies are 0.61x the size of the GIFs (960 MB for
1,575 MB). Any viewer, the browser included, plays them. All but 38 of
11,047 files decode to exactly the frames the GIF player shows; those 38
have more than 255 colours and are quantised (play the original for any that
look wrong). The format is [`docs/cache-format.md`](cache-format.md).

**Users see GIFs and playlists; prepared copies are a cache.** Playlists
only ever name GIFs. For every `/gifs/<Category>/<name>.gif` it opens, the
firmware first tries the copy at `/cache/<Category>/<xx>/<name>.gif` (`<xx>`
= low byte of FNV-1a-32 of the file name, 256 buckets per category, so a
lookup scans ~15 entries, never the 3,781-file `gifs/Consoles`) and plays it
if it opens and is a GIF; otherwise the original. A miss costs ~5-6 ms (one
failed open in a small directory). Originals play
through the same small decoder at its full 12-bit table; the few it does
not handle (interlaced frames, `Previous` disposal) fall back to the `gif`
crate. To prepare a card copy:

```bash
# cache/<Category>/<xx>/<name>.gif for every GIF; skips files already
# prepared; --verify plays copy and original and compares every frame
make pack ARGS="convert /path/to/card --verify"

# onto a running player instead: the files (or use the web app's
# Settings -> Ready to play, which prepares them in the browser)
uv run tools/card-sync.py <host> --from /path/to/card --paths list.txt
```

**The player also prepares them itself.** While the panel is dark for the
night, paused, or has no playlist, it walks the playlist in play and writes
the missing copies with a streaming encoder that needs ~43 KB of heap —
byte-identical to `opendmd-pack` and the browser for every file of 256
colours or fewer (11,001 of the stock card's 11,047; the 38 with more
colours, 5 that only the `gif` crate decodes and 8 GIFs that will not decode
are left for the browser, which has the quantiser and the memory).
`auto_prepare` in `PUT /api/config` is `"idle"` (the default: only then),
`"always"` (also slowly while a prepared file plays) or `"off"`; Settings →
Ready to play shows it as one sentence ("Preparing files automatically
when the panel is idle · 4,210 of 10,133 · about 3 nights left") with the
option "also while playing (slower)". A stock card goes at
~1.3-1.4 s per file at full speed (0.7-0.75 files a second), so a card with none prepared needs about 4 hours
— one night.

That is all: no manifest to write, nothing to select. `GET /api/cache`
reports how many of the active playlist's entries have a copy. The copies
leave `gifs/` and `filelist.txt` alone, so the card still works with stock
DMDoS. **Cards prepared by earlier builds** have an `odm/` tree of the retired
pre-rendered `.odm` copies: the player ignores it (and says so once at
boot); remove it with `DELETE /api/files/odm?recursive=1`, repeated until
the reply says `"done":true` (see [`docs/deploying.md`](deploying.md)).

## The web app's lists in sets/

Beside the playlists (`/sets/<name>.txt` and their overrides,
`<name>.meta`), the web app keeps three lists of its own in `/sets/`, each
a plain file (a dot-file there is never a playlist: the player does not
read them, and writes go straight to the card):

- `/sets/.smooth`: the GIFs with Smooth motion on, a path a line.
- `/sets/.tags`: the user's tags and stars, one line per GIF — its path as
  playlists name it, then tab-separated fields:

  ```
  /gifs/Arcade/ARCADE_Bubble_Bobble_02.gif\tt=co-op
  /gifs/Consoles/SNES_Plok_08.gif\tr=4\tt=boss,platformer
  ```

  (`\t` a tab.) `r=1`..`5` is the stars (no field: unrated), `t=` the tags, each
  lowercase, 1–24 letters, digits, spaces and `_ . + ' -`, at most 16. The
  web app writes it sorted by path (compared without case, as FAT does),
  `r` before `t` and the tags sorted, so the same tags are the same bytes;
  it reads tolerantly (BOM, CRLF, `#` comments, unknown fields skipped, a
  later line for a path wins). A line whose GIF is gone (moved or deleted
  on a PC) is kept until the Library's **Move their tags** or **Forget
  them**; `opendmd-pack tags check <card>` lists them.
- `/sets/.smart`: a smart playlist's search, one line per playlist:
  `/sets/<name>.txt\tq=<search>\tfrom=<playlist>\tat=<unix time>`
  (`from` left out: every GIF on the card; `at`: when it was last
  written). The playlist itself is an ordinary `/sets/<name>.txt`.

## Tag grammar

Filenames encode tags as `PLATFORM_Title_Words_NN[_FLAG].gif` (what the
web app calls a GIF's *details*; its *tags* are the user's own, in
`/sets/.tags`). It is a
convention rather than a format, so parsing is best-effort and derived from the
real ~10k-file card. Tokens are split on `_`:

| Filename | Platform | Title | Variant | Flags |
|---|---|---|---|---|
| `SNES_Donkey_Kong_Country_05.gif` | SNES | Donkey Kong Country | 5 | |
| `MD_Sonic3_spritefox11.gif` | MD | Sonic3 | | spritefox11 |
| `SNES_Asterix01.gif` | SNES | Asterix | 1 | |
| `NINTENDO_DS_Mario_Kart_DS_01..gif` | NDS | Mario Kart DS | 1 | |
| `NES_Unknow_01_Invert.gif` | NES | Unknow | 1 | Invert |
| `HALLOWEEN_ARCADE_GoldenAxe16.gif` | ARCADE | GoldenAxe | 16 | HALLOWEEN |
| `MD_LOGO_Sega31.gif` | MD | Sega | 31 | LOGO |
| `Nes_Gradius.gif` | — | Nes Gradius | | |
| `HDB_Happy_Birday_03.gif` | — | HDB Happy Birday 03 | | |

Rules, in order:

1. A leading `HALLOWEEN` / `XMAS` becomes a flag only when a known platform
   prefix follows it; otherwise it *is* the platform. The directory category is
   the authoritative source of seasonality either way.
2. Multi-token prefixes (`NINTENDO_DS` -> `NDS`, `SEGA_MEGACD`, `VIRTUAL_BOY`,
   `SEGA_PICO`), then the single-token list (`PLATFORMS` in
   `opendmd-core/src/manifest.rs`), matched exactly, upper case. Nothing
   else is a platform: an unlisted first word leaves the platform unset and
   the whole stem becomes the title, so `THE_80s_90s_…` keeps its "THE" and
   `Nes_Gradius` is "Nes Gradius".
3. Keyword flags (`INVERT`, `INTRO`, `LOGO`, `SLIDE`, `STORY`, ...) directly
   after the platform.
4. Trailing tags right-to-left: keyword flags, a standalone all-digit token as
   the variant, and author handles.
5. Failing that, trailing digits glued to the last word are the variant — but
   only two or more of them, because a single glued digit is almost always a
   sequel number (`Sonic3` stays whole; `Asterix01` becomes Asterix variant 1).

Author handles can't be told from title words in general (`StarWars01`,
`SuperMario` and `RattenJager` are all trailing CamelCase), so a token counts as
an author only if it starts with a lowercase letter (`pixelkid42`, `brickmoth`)
or is in a small known list, and only when dropping it leaves a non-empty
title. Flags are stored verbatim; every flag comparison is case-insensitive.
`normalize_title` (lowercase, alphanumerics only) is the hook for fuzzy
matching a user's own collection list.

**The platform list is closed.** Until 2026-10-22 any all-caps first word
counted, which put six junk prefixes (25 files) among the platforms in
Settings, the Library and the playlist builder: `HDB` (10, the Happy
Birthday folder), `SIGN` (7, `SIGN_eLLuiGi06_NES_SuperMario.gif` and
friends in `Other/`), `THE` (4), `LOGO` (2), `POKEMON` (1) and `XMAX` (1, a
typo for XMAS). A name carries
nothing else that tells a platform from a word (those files have numbers
and authors like any other), and the parser reads one name at a time (the
firmware filters a 10k-line playlist line by line), so it cannot count how
often a prefix occurs either. The list is therefore every prefix the DMDoS
card uses as a platform (53 with the multi-token ones: the original 27 plus
`SPECTRUM`, `ZX`, `LYNX`, `MSX`, `MSX2`, `SWITCH`, `PS`, `PSX`, `PS2`,
`PSP`, `WII`, `WONDERSWAN`, `X68000`, `ATARI800`, `ATARIST`,
`COLECOVISION`, `INTELLIVISION`, `DREAMCAST`, `XBOX`, `GAMECUBE`, `MAC`,
`IOS` and `MOBILE`, five of them on a single file, which is why a minimum
count would not do), `FX` (a Formula's
Save as GIF, and the demo card's recordings of Formulas), and a few common systems the card lacks
(`3DS`, `SG1000`, `32X`, `PS3`, `PS4`, `VITA`, `NEOGEO`, `JAGUAR`, `3DO`,
`VECTREX`, `DOS`). A new platform is one line in that list; the web app's
Platform menus offer exactly the list.

With the season rule (1), 21 files in `Halloween/` whose second word is
now listed (`HALLOWEEN_PSX_…`, `HALLOWEEN_ATARIST_…`, `HALLOWEEN_ZX_…`, …)
count under their own platform, with a `HALLOWEEN` flag, instead of
`HALLOWEEN`: a `HALLOWEEN` platform filter plays 82 of the stock
`filelist.hall`'s entries where it played 103. A platform filter matches
by platform only, so a chip's count is what it plays.

Against the real card this parses 10,162 entries with a non-empty title each,
and 3,782 of 3,786 `gifs/Consoles` entries get a platform (99.89%; the misses
are `Nes_Gradius.gif`, `NEs_Captain_America...gif`, `LOGO_SATURN01.gif` and
`POKEMON_MINI_01.gif`). Second words stay in the title: `ATARI_ST_…` is
platform `ATARI`, title "ST …"; `ZX_SPECTRUM_…` is `ZX`; `WII_U_…` is `WII`.

**Writing a name** (the web app's Add GIFs and Edit details;
`manifest::NameFields` / `build_name` in the core, behind its `names`
feature) is the inverse, and is only allowed when the name reads back as
exactly the fields it was built from:

- The form is `[SEASON_]PLATFORM_Title_Words_NN[_author][_FLAG…].gif` under
  `/gifs/<Category>/`. The number is always written (two digits, last before
  the author), so a title may end in a number: `MD_Streets_of_Rage_2_03`.
- Title words are split on spaces; each may use printable ASCII except
  `_` (the separator) and FAT's `" * / : < > ? \ |`, and the title may not
  start with `.`. No platform means no number and no author (the parser
  reads the whole name as the title then), and the first word may not be a
  platform (`SNES Classics` would read as platform `SNES`; `THE END` and
  `Pinball Wizard` are fine). A platform given in another case is written
  as listed (`snes` → `SNES_…`).
- An author is one token of `A-Za-z0-9.-`, three or more long, not a keyword
  and not all digits; it is written starting lower-case (`Alex` → `alex`)
  unless it is a known handle (`RattenJager`), because that is how the parser
  recognises one.
- A title word that the parser would take for a tag is refused rather than
  written: `Toy Story` (→ `Toy` + `Story`), `Intro Stage`. A category is 48
  bytes at most, a file name 120.

| Fields | Name |
|---|---|
| Super Metroid · SNES · Consoles · 1 | `/gifs/Consoles/SNES_Super_Metroid_01.gif` |
| Streets of Rage 2 · MD · Consoles · 3 · alex | `/gifs/Consoles/MD_Streets_of_Rage_2_03_alex.gif` |
| Sunset · no platform · Mine | `/gifs/Mine/Sunset.gif` |
| Toy Story · SNES | refused (reads back as "Toy") |

Every name on the stock card read into fields and built back reads as the
same fields (`make test-card`): 10,145 of 10,162; the other 17 cannot be
rebuilt as they stand (16 have a title word that is also a keyword, like the
`Story` of `PINBALL_STORY_IndianaJones_Story02`, one an author with a space
in it).
