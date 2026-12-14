# The web app

The management UI is a **WebAssembly page the player serves out of its own
flash** at `http://opendmd.local/`. All the heavy work happens in the browser —
parsing and filtering manifests, previewing files with the panel look,
preparing GIFs for playback — with the same `opendmd-core` and `opendmd-render`
Rust the firmware and the simulator run. The ESP32 is a file server plus the
small JSON API in [`api.md`](api.md). No framework and no bundler: hand-written
HTML, CSS and ES modules in `opendmd-web/www/`, plus the `opendmd-web` wasm
module.

```bash
make web                                   # wasm-pack build + a .gz beside every file + the www pack + the size budget
make web-mock ROOT=~/scratch/dmdos-card # a fake device on :8080 (OVERLAY=dir keeps the card copy untouched)
make web-mock PROXY=http://192.0.2.69    # this build, same-origin against a real device
make web-serve                             # plain static server: local mode
make web-smoke                             # headless Chromium through every view (DEVICE=http://… adds a real-device pass)
WEB_SMOKE_ONLY=thumbs,follow WEB_SMOKE_REPEAT=20 uv run tools/web-smoke.py   # single sections, looped (after make web), for a flaky check
make www-push HOST=opendmd.local           # write the pack into the player's flash over WiFi
```

## Device mode and local mode

**The API.** Every route the player serves, with its parameters, replies,
limits and a `curl` example, is in [`docs/api.md`](api.md), published on
the project site: `https://opendmd.dev/dev/api` (the latest
docs) and, for each release, `dev/api/v<version>.html` as that release
described it. The web app does not carry it: Settings → About →
API reference opens the page for the player's firmware in a new tab (a
release's own page; the latest for a build from source).

**Device mode or local mode.** The page asks `GET /api/status`; if a player
answers, it is in device mode and everything below talks to that device. If
not (a laptop running `make web-serve`), it offers a folder picker: point it
at an extracted copy of a card and the same views work over the picked files,
read one at a time as they are needed. Writes in local mode go to a folder you
grant (Chromium's File System Access API) or become downloads.

**Users see GIFs and playlists.** A GIF's *prepared copy* ([`card.md`](card.md#prepared-copies)) is a cache: the player plays it when it
exists, previews fetch it first and fall back to the GIF, and the UI never
names the format or shows a copy's path.

## The views

**The views** — a left rail on a laptop, a bottom bar on a phone, in this
order: Now, Library, Playlists, Formulas, Settings. A view's address is
`#now`, `#library`, `#sets`, `#formulas` or `#settings` (`#create` and
`#studio`, Create Art's old addresses, lead to the Library); Settings' tabs and the
Playlists editor have their own (`#settings/play`, `#settings/look`,
`#settings/time`, `#settings/replay`, `#settings/wifi`, `#settings/remote`,
`#settings/updates`, `#settings/advanced`, `#settings/about`; `#sets/edit`;
the old `#settings/device` leads to WiFi), so a link or the back
button lands on them.

A **status pill** in the header says what is playing, or Paused,
Switching to “X”… (a playlist chosen from this page), Reading the
playlist… (any other reread), No card, Card can't be read or Panel not
reachable; a tap goes to Now. On Now it shows only a state that isn't
playing. Off Now it reads the slim status (`?now=1`) every 20 s, and the
full one when the link comes back. On a phone it replaces the hostname.

- **Now** — what the panel is playing: the title, then its platform,
  category and flags, then where it is in the playlist ("14 of 10,162"),
  each on a line of its own; pushed by the panel while the view is up
  (`GET /api/events`; firmware without it is polled every 500 ms). The
  remote control is **Skip** (first, the primary), **Pause**, **Previous**
  and **Replay**, a grid of four on a phone, a **Playing from <playlist> ▾**
  line under them (a menu to switch playlist), and a brightness slider. A
  **panel-look preview** of the same file plays alongside, kept in step with
  the panel by clock. It fetches the file's prepared copy first (cheap for
  the device; one 404 when there is none). A Formula on the panel is drawn
  in the browser instead, at the panel's position (`js/nowpsi.js`, loaded
  only then: pkg-psi over the Formula's text — a bundled one's from
  `formulas.json`, one of yours from its `.psi`, an inline one matched to
  a saved or bundled one; the panel's sent one, `@formula:~sent`, only
  while it is this page's last Show on panel, else none); one it can't
  find or compile says "Preview not available for this Formula", and one
  the panel can't be asked for just now "Panel not reachable" (asked again
  at the next status). It draws with the panel's seed (`now_playing.seed`:
  a `loop forever` one's picture is the panel's); one that reads the world
  (the clock, `since`/`was`; Endless road, Time gate, the clocks) previews
  in step but not always the same picture. The panel's `~sent` is this
  page's last send when `now_playing.sent`, the CRC-32 of the compiled
  bytes, is that send's (asked again at each status while the send is under
  2 s old); firmware without it, Now infers it from when it started (early
  rather than late: content time runs a little behind the panel's clock;
  its pauses taken out) and its name. Captions and
  names are plain words, never a path or the player's error. The preview
  can be switched off (Settings
  → Panel → *Mirror the panel on Now*, per browser). The device's figures
  (uptime, memory, late frames) are Settings › Advanced › Status. The LED-look controls (gain,
  bloom, gamma, flat: **Preview look**, this page's drawing only, never
  the panel's) are here too and are remembered per browser. Previous is
  disabled, not hidden, until Recently played has somewhere to go back to.
  The tags under the title name the platform (`app.wasm.consoleName`), the
  category, the flags and the author (unless the category names them);
  a Formula's are "Formula". Keys while Now is up: Space pauses or
  resumes, → skips, ← is Previous (not in a field or on a slider). In local
  mode this view is the simulator: a manifest or the whole folder, a platform
  filter, shuffle and a seed, with the firmware's 1-30 s dwell.
  **Recently played** (under the preview) and **Previous** / **Replay**
  (beside Skip and Pause): the device keeps the last 16 distinct files the
  panel started, wherever they came from (`opendmd_core::history`, 640 B of
  RAM, gone at a reboot); Now asks for it (`/api/status?recent=1`) only when
  the file changes. Titles as the Library shows them, the one on screen
  marked; a tap plays it again (`POST /api/play`), Replay restarts the
  file on screen, and Previous is `POST /api/skip?back=1`, which walks back
  one entry a press (twice is two back, not a flip between the last two).
  The simulator keeps the same list in the page by the same rules; firmware
  without it hides Previous and the list. For a Formula, **✎ Edit in
  Formulas** under the title, and a ✎ on its Recently played row, open it in
  the Formulas editor (the saved or example formula it is, name and
  comments included, else the panel's one-line text of it); a GIF has
  none. The title cards and the start-up show
  are drawn by the panel itself; Now says so, with no button. A ♡ beside the title (♥ when it is) makes the
  GIF on screen a favourite: it takes the card-wide `favourite` tag and a
  weight of 3 (plays more often) in the playlist in play; not for
  the panel's own screens. Each Recently played row has the "…" overrides menu for
  that playlist.
- **Library** — the GIFs on the player, and only those (finding new art is
  the website's Studio's: **Find art online**). One row across the top: a
  search field (titles, normalised the way the core matches them; when
  nothing matches, **Find art online** takes the same words and platform to
  the Studio), the count, **⊟** (close every folder), **Select** and **+ Add
  ▾** (**Add GIFs…**, **Find art online ↗**: [below](#add-gifs-and-finding-art-online)); under it the platform chips. The
  list is a **tree of folders** (`js/tree.js`): the card's folders under
  `gifs/` by human name, then the system `_x`
  ones, each with its count (the last one seen, remembered by the browser,
  until the folder is listed again); a folder opens into its GIFs (each
  folder is listed once a session, when first opened, and shared with the
  playlist editor; the listings are also kept in the browser's IndexedDB, so
  the Library opens at once on a later visit and then re-lists from the card
  once a session). The rows are virtualised: Consoles' 3,781 GIFs are a
  screenful of elements. `#library/<folder>` opens one folder at the top
  with the others closed. Keys: ↑/↓, Home/End, PgUp/PgDn, → opens a folder
  or steps into it, ← closes it or steps out, Enter opens a folder or a
  GIF's details, Space ticks in Select mode (`role="tree"`, `treeitem`,
  `aria-level`, `aria-expanded`). A search is of every GIF on the card
  (each folder listed once, one at a time, then kept): only the folders
  with matches show, open, with their match counts — the category facets —
  and the platform chips count the matches, most first, and narrow them;
  clearing the box clears the platforms picked with it. Each GIF row shows
  a thumbnail (below), its title, platform and favourite marks. Pick
  one and the **Details** panel (the right-hand column; a sheet from the
  bottom on a phone) plays it with the panel look and shows its title,
  platform, folder, author and file name, with **Play now**, **Add
  to playlist…**, **♡ Favourite** (beside the tags), Smooth motion where it applies, **Edit
  details…**, **Download GIF** (the GIF itself, to change it in the
  website's Studio: the app does not edit a GIF's frames) and
  **Delete…**. **Select** (or a long press on a row, on a
  phone) shows a checkbox on every row and folder (a folder's ticks every
  GIF in it that the search shows) and one row: **Done** (✕), the count, **All** (Select all shown),
  **Add to playlist ▾** and **More ▾** (Select none, ♥ Favourite, Tag…,
  Move to folder…, Rename…, Delete…): a tap then picks a row
  instead of opening it. Add to playlist (here and in Details) is one menu
  (`gifs.js` `targetMenu`): the playlist playing first, then the user's
  others with their counts (the one in the editor marked), then **New
  playlist…**; never the card's own. `appendTo` skips lines already in it
  (case-insensitively, as FAT matches names) and patches the editor's copy
  when it is the one open. A GIF whose name has no title, or only a number
  (`N64_LOGO_01.gif`), is listed by its platform and flags: "N64 Logo 01".

  **Thumbnails** (`js/thumbs.js`; on by default, Settings › Panel →
  *Thumbnails in the Library and playlists*, per browser): the first frame,
  64×16 CSS px, and on hover or keyboard focus (350 ms) a short clip of the
  first frames. Light on the device by design: only
  rows in view ask, at most two requests in flight, none while a list is
  flung; the prepared copy first (`cachePathFor`), the GIF on a 404, read as
  a stream and **cut off once the first image is in** (~1 KB of a copy that
  averages ~87 KB); decoded by the browser (a GIF that starts dark reads on to its clip, ≤ 32 KB, and shows its first lit frame where the browser has WebCodecs' `ImageDecoder`); kept in IndexedDB per card
  (`odmd-thumbs-<card>`), keyed by path with the file's size, capped at
  24 MB (least recently used out), so a GIF is asked for once, across
  visits. A clip is kept only beside its still: a row whose still has not
  come (or failed) plays its clip without keeping it, as a record with no
  still means "nothing to show" and is never asked for again. A Details
  preview, which reads the whole file anyway, re-makes a
  thumbnail whose size no longer matches; the app's own Add, Edit details
  and Delete forget it.

  **A GIF's details are its file name** —
  `/gifs/<Folder>/<PLATFORM>_<Title_Words>_<NN>[_<author>].gif`, which
  every part of OpenDMD reads the same way ([`card.md`](card.md#tag-grammar)). **Add
  GIFs** (device) asks for the folder (or a new one) once at the top and,
  with more than one GIF, one platform for all (**Each its own** when their
  names differ); each GIF asks only for its title, guessed from the file's
  own name (none for
  a name like `QT6JDNGFS3Q4OO6GBKO4LBW2ZZ4MO375.gif`, which must then be
  given one). Under **Details** are its own platform, the author, the picked
  file's name and the name it will get on the card, shown as you type — the number is
  the next free one for that platform and title, so a second Super Metroid
  is `_02`. It uploads each under that name, prepares it in the browser (the
  GIF, then its copy, one file at a time) and offers to add them to the
  playlist in play. **Edit details** changes the same fields, which renames
  the GIF on the card (`POST /api/files/move`: its prepared copy and its
  Smooth motion setting follow) and in every playlist and favourite that
  names it. **Delete** asks first, then removes the GIF, its copy and every
  playlist line and favourite; a folder left empty goes too.
- **Playlists** (`#sets`) — the card's own (`filelist.txt` as **All GIFs**,
  the default; `filelist.hall` **Halloween**; `filelist.xmas` **Christmas**;
  any other `filelist.*` by file name; an obsolete `filelist.odm.*` never)
  and `/sets/*.txt`. A tap opens one in the editor (`js/pledit.js`, loaded
  the first time one opens), a screen of its own (`#sets/edit`: on a phone
  it replaces the list, with **‹ Playlists** to go back; on a laptop it is
  the right-hand column, empty until something is open). Its header names
  the playlist; the card's own are saved as a new one (**Save as a new playlist**,
  prefilled "Halloween 2"). **+ New playlist** opens an empty one with a
  Name field. The entries show their thumbnails; drag ⠿ (or Alt+↑/↓) to
  reorder, a row's **…** to move it (up, down, to top, to end), ✕ to
  remove, a tap (or **Select**'s ticks, with an "N picked" chip) picks
  them for **Arrange** (Shuffle, Sort A–Z, Picked to top, Picked to end,
  Remove picked, Clear). Remove, Clear, Shuffle and a replace by filter
  offer one Undo in their toast. `app.draft.saved` holds the lines as last
  saved: leaving the editor, or opening another playlist, with changes
  asks "Save changes to X?" (OK saves, Cancel puts them back). **+ Add GIFs** opens the same
  folder tree as the Library, with a checkbox on every GIF and folder (on a
  laptop beside the entries, the playlist list stepping aside; on a phone
  in their place, **Done** to go back): tick GIFs or whole folders and
  **Add N ticked**, or search (title words, platform chips) and **Add all N
  shown**; a GIF already in the playlist has a ✓ and is not added twice.
  A Formula added from Formulas (**Add to playlist…**: the line is its
  player path, `@formula?psb=…[&a=&b=&c=]&name=…`, the compiled Formula, ≤ 2,048 B) shows by its
  name with a *Formula* tag, no thumbnail. **Add by filter…** is a sheet over the editor that runs the core's
  `Filter` (platforms, folders, title words, tags (Favourite is one chip), **Leave out** flags,
  shuffle with a seed, at most N) over any playlist; its last row is **Add
  N GIFs** / **Replace with N GIFs**. **Save** / **Save & play** (`PUT
  /api/sets/<name>`, then `PUT /api/config {"set": …}` — `""` for All GIFs,
  a root manifest's file name, or a set's name — which the device applies
  in a few seconds), kept in reach at the bottom; every list row has a
  **▶ Play** button (disabled on the one playing), and its **…** has
  **Rename…**, **Duplicate** and **Delete…**. Deleting the
  active playlist switches the display back to All GIFs first. Rename and
  Duplicate are the web app's (no request renames a set): the lines `PUT
  /api/sets/<new>`, the overrides read and written to `<new>.meta`; a
  rename then moves `config.set` if it plays, rewrites schedule rules that
  name it, deletes the old `.txt`/`.meta` and follows in the editor (a
  change of case alone goes by way of another name: FAT sees one file). A
  taken name gets the next number ("Halloween 2"). Switching is disabled while status says
  an index is `building`. Entries are GIF paths or Formulas.
- **Settings** — nine tabs (`#settings/<tab>`; bare `#settings` is the
  first), only the open one in the page, everything saved as it changes
  with a fading **Saved ✓** in the card's heading:
  - **Playback**: the playlist, **Platforms** (one row — "All
    platforms" or the ones picked — and **Choose…**, a sheet with a search box,
    the playlist's platforms with their counts, those under 5 behind "+N
    more", **Only these** and **All platforms**; the row reads "All
    platforms" until Choose… is pressed, because the playlist is not read
    to count them), shuffle, and **Each GIF
    stays** min – max seconds (the dwell). These apply live (the playlist
    not while the player is still reading one).
  - **Panel** (`#settings/look`): brightness with **Maximum brightness**
    under it (`js/power.js`; default 144, below the level tested safe on
    the supplied power supply; raising it shows a warning, because the
    panel can reset above it), colour and phosphor glow, the Formula over
    every GIF, *Mirror the panel on Now* and *Thumbnails in the Library and
    playlists* (this browser's choices), the transition with a Preview and the start-up show
    (`js/boot.js`: its length, `boot_show`, and what plays, `boot_formula`:
    the wordmark or a Formula light enough for the show; a Formula's
    preview is pkg-psi's frame with the main module's information line over
    it, `Preview.showBoot`, the panel's `@boot?formula=…`).
  - **Schedule**: time zone, location, schedule rules (days, times and
    optionally dates, `["MM-DD","MM-DD"]`; **Add Halloween** / **Add
    Christmas** put a dated all-day rule first when the card has
    `filelist.hall` / `filelist.xmas`), night mode
    (between two times, or from sunset to sunrise with an offset: `sun`
    and `offset` in the schedule, offered only with a location; the
    device works out the sun, `opendmd_core::schedule::sun_night`).
  - **RePlayOS**: Follow RePlayOS (`js/follow.js`), with a link to the
    guide's page.
  - **WiFi**: the network card (WiFi with a scan, which needs a reboot,
    and the Display name, live: Save network then says the new
    `<mdns>.local` address, from `/api/status`, and links to it when the
    page was opened by a `.local` name; a name another display answers to
    is said under the field when it is left and stops Save network — `GET
    /api/name-check` — and the device's 409 for one that slips by is
    explained, nothing saved; the work or school login), **Turn WiFi
    off…** (offline mode, shown when `/api/config` has `network`: a
    dialog, then `PUT /api/config {"network":"off"}` and `POST
    /api/reboot`, and a last word in the dialog instead of waiting for a
    display that will not come back) and **Security** (the API key
    switch). With no key set, one line tops Settings: "No key: anyone on
    your WiFi can change this panel. Set a key", linking here.
  - **Remote control** (only in builds with it): the Remote control card.
  - **Updates**: **Firmware** (Check for updates, the update file, beta
    updates, the update log). Firmware updates go over WiFi
    ([`deploying.md`](deploying.md)).
  - **Advanced** (`js/device.js`, loaded when the tab first opens):
    **Status** (the playlist and its count, the card, running for, free
    memory and its floor, late frames, refresh rate, GIFs started) with
    **Reload playlist** (`POST /api/reindex`) and **Reboot**; **Card
    speed**; the **Ready to play** card ("9,826 of 10,133 files prepared",
    from `GET /api/cache`) with **Prepare remaining GIFs**, which works
    out what the playlist in play is missing (`GET /api/cache/list`) and
    encodes and uploads it in the background, one file at a time, with
    progress, an ETA and a stop button (starting again carries on), and
    automatic preparing; **Moving pictures**; **Panel timing**
    (`js/panel.js`: the HUB75 clock edge,
    latch blanking, driver chip, data clock and minimum refresh, each change
    a trial with Keep/Undo and a countdown, the boot-time ones through
    "Restart now", and Reset to defaults; **Test panel timing**,
    `js/paneltest.js`, loaded on the first click: `POST /api/panel/test` A/B
    questions for the clock edge, then the latch blanking, the pick saved
    with `panel_confirm`; see [`firmware.md`](firmware.md#panel-timing)).
  - **About**: the address, the firmware version and flash variant, the
    web app's own version (`www_version`, from the pack's header), the API
    reference link and the Open-source licences link.

## Add GIFs and finding art online

**Add GIFs** (the Library's **+ Add ▾ › Add GIFs…**, on a device) takes
GIFs and pictures (PNG, JPEG, WebP: whatever the browser decodes), also
dropped anywhere on the page while the Library shows, or pasted (an image
on the clipboard, while the Library or an Add GIFs sheet shows; files
dropped or pasted while one is open wait their turn). A dropped or pasted
address is not fetched: the Find art online hint shows instead. A GIF
that is already 128x32 goes straight to its details. Anything else gets a
**fitting step** first (`js/fit.js`, one sheet per file, in turn): the
picture (an animation's first frame) zoomed with the 128x32 window on it —
drag it, or tap to move it — and **Pixels** (the picture's own pixels 1:1,
a 2x or 3x enlarged screenshot or GIF detected and undone), **Pixels ½**
(halved, keeping only colours it has), **Fit** (the whole picture scaled
into the panel) and **Auto** (the art module's guess again), over a panel
preview. **Fit and next** writes the GIF with the art module's encoder —
auto colours (one global palette of what the window shows), every frame
whole, an animation's own timing and loop count kept — and hands it to
the details dialog like a picked GIF. A GIF can instead go on **as it is**
(**Add as it is**): the player centre-crops any size, and every frame is
kept, so a long GIF (past 256 frames: the website's Studio cuts one to
256) or one past what the art module keeps (`anim::MAX_FRAMES`, 5,000;
that one starts as it is) still goes on the card unchanged. **Cancel**
leaves that file out. Then the details, the upload and the prepared copy
are Add GIFs' as before.

Finding art on the web is the website's: **+ Add ▾ › Find art online**
(and, when a search finds nothing, the link beside "Nothing here matches")
opens the Studio's Import at `https://opendmd.dev/studio/#import` in a new
tab, carrying the search's words and its one platform chip as
`#import?q=<words>&platform=<PLATFORM>` (the demo: its own site's
`../studio/`). The Studio sends a GIF back with **Send to panel**: it
opens the panel's app at `#import` and hands the GIF over by postMessage
(`js/importgif.js`: only from the opener, only from opendmd.dev or the
page's own origin, the shape checked, at most 4 MB), and the Library opens
Add GIFs with it and its title, platform, author and logo filled in. (A
send by Remote control goes to the player itself, not through this app:
the firmware writes it into the card's `Sent` folder.) `#create` and `#studio`, the addresses of the Create Art view the
app once had, lead to the Library.

**Save as GIF…** in Formulas draws one loop (20 ms frames, at most 240,
by the same code the panel runs) and writes it with the same encoder
(`fit.js` `framesGif`), then opens Add GIFs with it, titled with the
Formula's name, platform FX, category Demoscene; with no device it
downloads.

The pixel work and the GIF writer are Rust (the `opendmd-art` crate, which
has no browser types), wrapped by `opendmd-art-web` in a second wasm module
(`pkg-art/`) loaded only when it is first used. The panel's pack carries
the crate built without its `studio` feature (`make web`:
`opendmd-web/pkg-art-panel/`, laid in by `tools/www-panel.py`): the Text
step, video, the full-colour frames and the game-name cleaner are the
website's alone.

**The website's converter.** `js/studio.js` (with `studio.css`) and its
web sources `js/find.js` (with `find.css`: Game art from
[libretro-thumbnails](https://github.com/libretro-thumbnails) through the
name lists the site publishes at
`https://opendmd.dev/art-index/v1/<PLATFORM>.json`, built by `uv run
tools/art-index.py` into `opendmd-web/art-index/`; GifCities) are the
converter the site's `/create/` page mounts from this tree (`make web`'s
`opendmd-web/www-dist/`, which the site copies as `/demo/`), framed by the
Studio's Import. They are not in the panel's pack (`opendmd-pack` www.rs
`SITE_ONLY`; `make web` stages the panel's copy, `opendmd-web/www-panel/`,
without them, and the size lines, the mock and web-smoke read that). The
site's repository tests them. The investigation behind the pipeline is
`docs/art-pipeline.md`.

## Smooth motion

**Smooth motion.** Some GIFs move in steps of 2 px or more a frame — a
marquee, a credits scroll, a sprite crossing the screen — and look jerky on
a panel that could show every pixel of the way. Preview such a GIF in the
Library (on a device) and a **Smooth motion** switch appears under the
preview: "96% of this animation moves in steps of 2 px or more. Smooth
motion adds 402 frames." **Preview** plays the smooth version there first;
switching it on makes the panel play it with the in-between frames added —
each one the picture moved by whole pixels, never a blend, the timing
unchanged — and switching it off goes back to the original frames. Your GIF
itself is never changed. The switch only appears where there is something
to smooth (about one GIF in ten on the stock card). A slow scroll that
moves one pixel a frame is already as smooth as the panel's pixels allow —
there is no whole-pixel position between two frames a pixel apart — so the
Library says so instead of offering the switch. The choice is kept on
the card in `/sets/.smooth` and survives clearing the playback cache.
`opendmd-pack smooth analyse <card> [--write]` lists (and can switch on)
every GIF worth smoothing, and `opendmd-pack convert` honours the list.

## Tags, favourites and the search

**Tags** are the user's own words about a GIF, kept for the
whole card in `/sets/.tags` (`opendmd_core::tags`: a line per GIF,
`path\tr=4\tt=boss,co-op`, sorted by path; `docs/card.md`). Details has
a **♡ Favourite** button (the built-in tag `favourite`, card-wide; it also
gives the GIF `w=3` in the playlist in play) beside the GIF's tags (typed in, cleaned by the core: lowercase,
1–24 letters, digits, spaces and `_ . + ' -`, 16 at most); a row shows
`♥` and up to two tags; Select › More ▾ has **♥ Favourite** and **Tag…**
for the selection, each one write with an Undo. What a GIF's name says
(platform, folder, Logo/Intro/…, author) are its *details*, never called
tags (`tags::details`, which also lends a folder's platform to a name
without one: `Spectrum_Slide/` → `SPECTRUM`, and `slide`/`story`/`short`
from a folder's last word). The file is read once per card and written
whole after a change, one write at a time; a size that differs from the
last read or write (another browser, a PC) is read again first and the
page's changes applied over it.

**Favourites, now and next.** The heart writes the tag, and (so a
favourite plays more often on today's firmware, which reads weights, not
tags) `w=3` in the playlist playing, only for a GIF in it, only when it
shuffles, and never past the 1,024 overrides the player keeps for a
playlist (refused, with a toast). Undo puts the tags and the weights back
as they were. Un-hearting takes the weight off in every playlist that
has one, playing or not, shuffled or not. A weight above 1 with no tag (a
favourite from before the tag) is adopted into the tag the first time
that playlist plays with the app open, once per card and playlist (this
browser's localStorage): after that the tag alone says what is a
favourite, so an un-hearted GIF never comes back by itself. Overrides
files are written as the tags are: read again first, this page's own
changes to that playlist put over them; a save that fails keeps them and
says so, with Retry. Decided for stage 2 (not built here):
favourites move to a card-wide `/sets/.favourites` file the panel keeps;
stage 2 adopts the `favourite` tags from `/sets/.tags` and strips them,
and the old star ratings become plain tags. A Formula picked by hand stays
on the panel until it is changed.

**The search** (`opendmd_core::query`): the Library's box takes free
words (a title or file name, as before) and terms — `platform:md,snes`,
`folder:consoles`, `tag:boss`, `is:logo`, `title:"donkey kong"`,
`by:pixelkid42`, `rating>=4` (`>`, `>=`, `<`, `<=`, `:`), `unrated`, `-`
before any of them — AND-ed, a term's commas OR-ed; `shuffle`, `seed:N`
and `limit:N` for a smart playlist. Only a GIF is ever found (never a
title card or a Formula). Plain words stay the tree's own fast match;
words with terms are read by the art module's `Search` (loaded when first
typed), which also says why it cannot read some ("a rating is a number of
stars from 1 to 5"). Existing star ratings stay in the file and the
search still understands rating words, but the app no longer shows or
sets them. The Library's **♥ Favourites** chip searches `tag:favourite`. `opendmd-pack tags check <card> --search "…"` runs a
search off the device.

**Smart playlists** (`js/smart.js`): the playlist editor's **Add by
filter…** (`js/plbuild.js`) builds a search from its chips (platforms,
folders, what to leave out, tags) and more words, over a playlist
or every GIF on the card; with **Keep this search**, the playlist is
smart. The display never reads a search: the playlist is an ordinary
`/sets/<name>.txt`, written again by the web app whenever its search finds
something else — when it is saved, on **Refresh** (the row's menu, the
editor's **Refresh now**), after a change of tags, after Add GIFs,
and when Playlists is shown for those whose GIFs the page has already
read — and the search is a line of `/sets/.smart`
(`path\tq=…\tfrom=…\tat=…`). Rename, Duplicate and Delete keep it in
step; saved after a change by hand, the playlist stops being smart (asked
first). So the schedule, Follow, `opendmd-pack` and a card read on a PC
see a playlist like any other; it is as fresh as the last visit of a
browser, and the row's title says when it was last updated.

**Many GIFs at once** (`js/refs.js`, `js/details.js`): Select › More ▾
**Move to folder…**, **Rename…** (a title, platform or author for all;
a preview of the names) and **Delete…** go one GIF at a time (each move
or delete a directory scan the panel shares the card for: past 50 the
app warns), with progress ("Moving 3 of 6 GIFs…") and a **Stop** button;
those not reached stay selected. They stop at the first that fails, and then rewrite what names
them: every playlist (one read, at most one write each) and its
favourites, the tags, Smooth motion's list for a deleted GIF (the device
renames a moved one's line itself, with the prepared copy), the smart
playlists, and a folder left empty goes. A GIF keeps its name where it is
free; otherwise it takes the next free number, and no two in a batch are
alike. Edit details and Delete go the same way. The panel's move and
delete carry a GIF's own Formula and say so (`formula`: moved, none, or
left when the panel was busy with it, which `js/gifpsi.js` then moves
itself).

**A GIF's own Formula** (`js/gifpsi.js`, user guide
[A GIF's own Formula](guide/gif-formulas.md)): the files are
`/formulas/gifs/<folder>/<name>.psi` and its compiled `.psb`, found from
the GIF's name (`opendmd_core::layout::gif_formula`); the app lists
`/formulas/gifs` once a session and writes both files on every save (the
`.psi`, then the `.psb`; removal takes the `.psb` first). The user sees a
GIF with a **ƒ** mark (Library, playlist editor), a Details line, and
More ▾ **Add a Formula…** (Write a new one: the editor on the GIF, from a
commented starter whose `loop` is the GIF's length; or a copy of a
see-through Formula, written at once), **Edit its Formula**, **Remove
its Formula**, and **Download GIF with its Formula**. Formulas lists them
under **On a GIF** and offers **Put on a GIF…** for a see-through one. The
editor on a GIF draws it over the GIF's own frames on the GIF's clock
(`gif.frame`, `gif.t`, `gif.loop` through pkg-psi's `gifAt`, as
`fx_psi.rs` gives them), with a strip of the frames, and hides what
doesn't apply (Show on panel, playlists, look, start-up, Submit). The
Library's and Now's previews draw it with the main module's
`setOver(rgb, pos)`, `pos` the position of the frame being drawn; Now
only while the status says `formula_look.source` "gif". The Download is
the GIF itself with the text in an `OPENDMD1PSI` application extension
before the first frame (the panel and other players skip it); Add GIFs
takes it out again and writes the Formula beside the new GIF (ticked in
the dialog).

## Favourites and schedules

**Favourites and schedules.** Right-click a GIF in a
playlist (its "…" button; on a phone a long press) to play it less, or — a second step, **Play longer or
loop…** — play it twice as long, for N seconds, or N times, or to **Reset**
— per playlist. A favourite is the heart (♡/♥ on Now, **♡ Favourite** in the
Library's details), a tag on the card, and plays more often in the playlist
in play. Settings → Schedule → Time sets the zone
(the player keeps time over NTP), and its Schedule picks a playlist
and/or brightness for parts of the week ("Weekdays 18:00–23:00 → Consoles")
and a night mode that turns the panel off or dims it; Now shows when either
is in force and can wake the panel for an hour. The saved playlist and
brightness come back when a rule ends.

## Colour and glow

**Colour and glow.** The player can show everything in one
colour like a classic dot-matrix display — Settings → Panel → *colour*:
full colour (the default), amber (the plasma-DMD orange), red, green, blue or
white; each pixel becomes that colour at its own brightness (Rec. 601
luminance) — and can give the dots a **phosphor glow**, *off* (the default),
*short* or *long*: a dot that goes dark fades out over ~110 ms or ~200 ms
instead of switching off, as on a plasma display. Both are the last step
before the LEDs, applied by the firmware as it writes the panel and by the
same code (`opendmd_core::look`) in the simulator (`--look`, `--glow`) and in
every preview in the web app, so transitions, title cards and everything
else pass through them. Glow is opt-in because it keeps a 12 KB copy of what
the panel shows while it is lit (none while it is dark or paused), which
transitions and the cache builder would otherwise have.

Follow RePlayOS can show a playlist (a Formula such as the bundled Big clock, `@formula:big-clock`, can be one) in the menus instead of its attract playlist (Settings → RePlayOS → *attract playlist*).

There is no Live folder: the clock and the scrolling text (`@clock`, `@text`) are gone, a Formula draws a clock. A playlist line for either is skipped as the playlist is read (an info log line); `POST /api/play` of one is a `415`. The playlist editor drops such lines when it opens a playlist.

The built-in effects (tunnel, rotozoom, starfield, wireframe) are gone from
the firmware and the core: they are Formulas now, in the site's gallery
(`opendmd-web/formulas/*.psi`, one file each; the web app bundles ten of
them, the ones marked `-- bundle`, as `www/formulas.json`, written by
`make web`), where they can be read and changed. A Formula plays, sends to the panel and goes in a playlist like any
GIF (**Show on panel**, **Add to playlist…**). Show on panel and its live
edits send the compiled Formula as bytes (`POST /api/play/formula`, played
as `@formula:~sent`, held in the player's memory: no length rides on a path
and the card is never written, so a Formula of any length the editor takes
shows); a playlist names it by reference, or with no card as a line
`@formula?psb=…` (see [the HTTP API](api.md)). A retired `@fx:` line in a
playlist is skipped with a log line. A playlist of one
Formula, chosen as the attract playlist, shows a Formula in RePlayOS's menus
(`attract` is only `""`; the Settings caption says a playlist can hold Formulas). **Save as GIF…** is in Formulas: see [Formulas](guide/formulas.md).

## Size budget

**Size budget**, checked by `make web` (`tools/web-size.py`) on the gzipped
sizes, which are what crosses the WiFi: the wasm module plus its generated JS
glue at most 116 KB, the hand-written JS and CSS at most 60 KB; the Studio's
own wasm at most 150 KB and its JS and CSS at most 24 KB, loaded only when it
opens; the Add GIFs / Edit details dialogs at most 8 KB, loaded when first
used; the Library's folder tree with the thumbnails (`js/tree.js`,
`js/thumbs.js`, `tree.css`) at most 13 KB and the playlist editor
(`js/pledit.js`) at most 6 KB, loaded with the Library and when a playlist
first opens (12.1 KB of 13 and 5.9 KB of 6 on 2026-10-26, which took the JS and CSS
line from 59.6 to 53.7 KB); Add by filter (`js/plbuild.js`, 4 KB), smart
playlists (`js/smart.js`, 3 KB), tags and favourites (`js/tags.js`, 6 KB) and
the references a move rewrites (`js/refs.js`, 4 KB) and a GIF's own
Formula (`js/gifpsi.js`, 5 KB) a line each. Today that is 115.8 KB, 51.3 KB, 110.0 KB, 9.3 KB and 6.3 KB. The game name
lists (2.4 MB, 527 KB gzipped, one platform fetched at a time) are printed
without a budget. `make web` writes a `<file>.gz` beside each file, and the
player sends those in preference.

## The demo

[opendmd.dev/demo](https://opendmd.dev/demo/) is this app with no
player behind it. When nothing answers `GET /api/status` but a
`demo/index.json` sits beside the page, the app loads that card instead of
offering the folder picker: its files are fetched as they are read, and
writes stay in the page. **Use your own card…** in the header swaps in a
card folder (local mode, with Now's simulator).

The demo is a display of its own, simulated in the page (`js/demo.js`,
the site's: its repository lays it over the web app; loaded only there), so every view runs the code it runs on a display. Its
panel is a canvas with the same renderer, playing the card's playlist with
the firmware's dwell; Now mirrors it as it mirrors a real panel, with the
remote control (Skip, Pause, Previous, Replay, Recently played). It answers
the device's API in the page: the settings, the schedule and the status
(kept for the browser session), the status stream, skip, pause and play, the
card's files, renames and deletes, overrides, and the playback cache's
records. So **Settings** is the device's, every tab and control; the Library
has Play now, Add GIFs, Edit details and Delete; Playlists plays one;
Formulas has Show on panel and the start-up show. What
the settings change shows on the demo's panel: brightness (the schedule's
and night mode's too), colour, glow, the transition, the Formula look drawn
over every frame, how long each GIF or Formula stays, the playlist, platforms and
shuffle, the start-up show, and the schedule banner with Wake and Resume.
Panel timing is tried and kept as on a player, with nothing to see.
Firmware updates, WiFi, restarting from Settings, testing the panel and
Follow RePlayOS keep their controls and say in a line that the demo can't
do them; a playlist's favourites and other per-GIF choices are kept but
not played. Your Formulas stay in this browser, as in local mode (the
demo's card is gone at a reload). A new browser session starts from a new
player's settings.

The demo's display also has a power switch, a card slot and a network, in
compressed time, for the site's pages to drive (`window.opendmdDemo`):
`state` (`power`, `card`, `up`: answering on the network, `b`: the
brightness in effect, `canvas`: its panel), `power(on)`, `card(in)`,
`scale(px per LED)`, `on(fn)` (called with the state now and on each
change; returns a function that stops it), `run(on)` (false: everything
stops, the panel, the status stream and the app's reads, for a page out of
sight) and `mirror(on)` (false: Now draws no mirror, for a page that shows
the panel itself; `?desk` in the address starts that way), `frame()` (its
LEDs, one pixel each, on a 128 × 32 canvas), and `drive(on)` with
`step(at)`: the page's own animation frames tick the panel (`at`: the
page's `performance.timeOrigin` plus its frame's time), just before it
shows them, so the frame shown is the one just drawn, on one clock (the
desk scene does). A Formula is shown on an even cadence at the display's
refresh, there and on Now: a new frame every k refreshes (k: the refreshes
in the frame time the panel opens it at, rounded down from a little past
the half, at least 1:
Starfield, `smooth`, every refresh at 60 and 120 Hz; one with no rate
line every refresh at 60 Hz, every 2nd at 120), its time on by those k
refreshes. Off, every call fails as a
dropped connection does and the panel goes dark; on, it starts afresh (its
clock and uptime from zero), plays the start-up show, then the playlist,
and answers on the network a moment later, so the app reconnects by
itself. The card out, it restarts and shows the status card ("No card" on
Now); back in, it plays again. When the display has been out of reach for 3 s,
or has no card, Now's mirror dims and stops under its caption, here as with
a real display, and comes back at the first good answer.

The Formula editor on the site (the demo's and `/f/`) has two aids the
player's copy leaves out (`js/fcost.js`, imported only there, and its wasm
module `pkg-psi-lang/`, opendmd-psi-web's `lang` build; both are the
site's, built by its repository, and neither is in the www pack). **What costs most**: a bar in the gutter beside each line for
its share of the panel's work, and the compiler's notes on the cost, each
with a **Line N** button; shown by itself once a Formula is past light, and
for any other on its button (a light one says so). **Tidy up** lays the
text out as `psi fmt` does, as one edit the browser's undo takes back. The
module is the whole compiler (~121 KB gzipped), so it loads only for a
heavy Formula or one of the two buttons.

The site's Studio (`/studio/`, the pixel editor) writes its GIFs with a
wasm module of its own, `pkg-studio/`, which the site's repository builds
and lays over its copy of the web app; like `pkg-psi-lang/` it is never in
the www pack.

The demo card is OpenDMD's own Formulas, recorded by the simulator, and
OpenDMD's own GIFs (`art/`, CC BY-SA 4.0; a playlist of them, "Originals")
(`tools/demo-card.py`). The site's repository builds the public site
from this tree: the guide and the developers' docs as HTML, and this
app's `make web` output with the demo card under `demo/`, on
[opendmd.dev](https://opendmd.dev/) (see [deploying.md](deploying.md),
"The project site").

**A formula's page** (`/f/#gallery=<slug>`, a page of the site's)
is the app's own Formulas editor on the demo's files (`js/formulas.js`
`editorPage`: the live preview, kept in view as the code scrolls unless its
pin is pressed off (`odmd.psi.pin`, each site's own), errors, sliders, cheat sheet and settings),
with Open on my panel, Copy code and Submit to the gallery
(`js/fsubmit.js`, the app's form too). A link names a Formula, never
carries its text: `#gallery=<slug>` (the gallery's tiles), or `#open` (the
Psi reference's Open in editor, which leaves the example in the site's own
storage). **Open on my panel** opens the player's app in its editor:
`http://<address>/#gallery=<slug>` for a gallery Formula as it is (the app
has the bundled ones, else fetches `opendmd.dev/formulas/src/<slug>.psi`,
CORS `*`), or, once changed, a window on `http://<address>/#remix` that
says it is ready to the page that opened it (`{type, feat}`: `feat` its
compiler's level, a number that only grows, `opendmd_psi::Info::level`;
none before OpenDMD 1.1, 1 from it: the built-in `phase` and `smooth`, and
the header's lines in any order) and
gets `{name, src, a, b, c}` back by `postMessage` (accepted only from
`https://opendmd.dev`, or the app's own origin for the demo). The page
compiles the Formula first and sends it only to an app whose level is at
least the one it needs; otherwise it closes the window and asks for the
panel's update. The app saves it under Your formulas as it
arrives (`js/fstore.js`: on the panel's card, else in the browser; a
bundled one needs nothing, the same text is not saved twice, one that
doesn't compile is kept as an unsaved draft), then opens it in the
editor. There are no anonymous short links:
sharing is submitting to the gallery.

**A sprite from a picture** (`js/fimport.js`, imported only once a picture
is chosen with Picture…, dropped on the code or pasted into it, or chosen
from the picture editor's Replace from a picture…; it imports
`js/fsprite.js`'s parsers): the file is read in the page and never sent or
stored (only the dialog's last settings, `odmd.psi.import`). It is sniffed
by its first bytes; an SVG is refused with a DOCTYPE, parsed as XML (never
put in the page), stripped of scripts, foreign content, frames, media,
animation, `on…` attributes, links other than `#parts` and styles that
load, embedded pictures and what multiplies the drawing (masks, markers,
filters, clip paths, patterns, dashes, CSS filters and blending); what is left
is weighed (each part, its path's length, its text, through every `<use>`)
and refused past a budget that draws in well under a second, then sized at
512 × 256 at most. Every kind goes through one path: a
blob URL, an image never attached, its size checked (4,096 a side) before it
is drawn 1:1 and read. Resampling (an area average on premultiplied alpha,
or centre samples) and the colour reduction (a median cut, at most 8 Lloyd
passes, no randomness, no dithering) are its own, so the same picture makes
the same text in one browser (decoders and colour handling may differ between
browsers). A browser that adds noise to what a page reads off a canvas (a
privacy setting) is found by a four-pixel test first and told so. The dialog compiles the Formula with the sprite on the
editor's module (`still(src)` in the kit; pkg-psi `info()[19]` and `[20]`,
the store's numbers and the paint colours in use) and only peeks; Add is
one edit the browser's undo takes back.

**Earlier versions and drafts** (`js/fhist.js`, imported when needed): a
ring of the last 10 texts per Formula in the browser's `localStorage`
(`odmd.psi.v.<key>`; the key is a saved Formula's id, `g<slug>` for one from
the gallery, `n…` for a new one, moved to the id on its first save), kept on
each save and as a Formula arrives (and, on `/f/`, as it goes to a panel),
each at most 32 KB; the oldest go first when storage is full. A version
goes back through the editor's minimal-range edit as typed, so undo has
it. `/f/` keeps its draft per Formula (`odmd.psi.fd.<key>`, with the text
it started from) and offers it back on return; `#open`, read once, starts
again from that text. The editor's preview can be held (`hold` on the
view, ms): the loop draws that moment until it plays on.

**The formula gallery** (`/formulas/`) is the app's examples plus the
files merged into the public gallery repository's `gallery/`
(github.com/opendmd/opendmd.github.io) by pull request. A workflow there
(its `.github/`, which the site's repository installs and which otherwise
leaves `gallery/` alone) checks each contribution with `opendmd-gallery`
(`opendmd-gallery/`: the path, the text, the header, the licence, that it
compiles and its cost on the panel; its threat model is in that repo's
`.github/gallery-check/README.md`). The site's build checks every file
again with this tree's `opendmd-gallery` before publishing it and draws the
thumbnails, and its smoke test drives both pages in Chromium.

## The mock device

**The mock device.** `tools/mock-device.py` (a `uv` script, standard library
only) serves the built app plus a fake device over an extracted card copy:
`/api/status` walking the active manifest (the default rule included),
config, sets, play, stat, the playback cache (`/api/cache`, `/list`,
`/forget`), file uploads and deletes, reindex, a canned WiFi
scan, and the card's files — with the firmware's JSON shapes and quirks.
`--overlay dir` sends every write there so the card copy is never modified;
`--strict` drops the mock's few deliberate deviations and adds the
firmware's directory-scan cost to stat and play; `--proxy URL` forwards
everything but the app to a real device. `GET /mock/io` (mock only, no
firmware route) counts the card-file requests in flight and at most and the
bytes actually sent (a reader that hangs up stops the count); `?reset=1`
zeroes it, `&kbps=N` paces card files in the firmware's 2 KB pieces, so the
smoke measures the thumbnails' early cut-off as a device would see it;
`&fail503=N`, `&fail500=N`, `&drop=N` fail the next N card-file GETs. Card
and app files go out as the device's stream task sends them: one at a
time, two waiting, a full queue for 2 s a `503` with `Retry-After: 1`.
`--proxy` passes a sized answer on as it comes, so a reader that hangs up
closes the device's connection too. `tools/library-load.py --device URL`
drives the Library, the thumbnails and the editor through it against a
real player and reports requests, bytes, connections, 503s, `/api/status`
latency, the heap floor, misses and `streams_aborted` per scenario.
