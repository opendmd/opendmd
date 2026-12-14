# /// script
# requires-python = ">=3.11"
# dependencies = ["pynacl>=1.5"]
# ///
"""A fake OpenDMD ESP32 device, for testing the browser management UI without
hardware.

    uv run tools/mock-device.py --root <card copy> [--overlay DIR] \
        [--www opendmd-web/www-panel] [--host 127.0.0.1] [--port 8080] [--dwell SECS] \
        [--strict] [--quiet] [--ota-pub [ID=]firmware/keys/opendmd.pub ...]

    uv run tools/mock-device.py --proxy http://192.0.2.69 [--www ...] [--port 8080]

Two modes.

**Card mode** (`--root`) fakes the whole device: the JSON API in
`firmware/src/http.rs`, the card file server in `firmware/src/files.rs`, and a
simulated now-playing loop, all served on top of a local copy of an SD card
(`--root`, an extracted card: `gifs/`, `cache/` (prepared copies),
`filelist.txt`, `filelist.hall`/`.xmas`, `sets/`). `--www` (default `<repo>/opendmd-web/www-panel`, `make web`'s output as the pack holds it) is
what a browser hitting `/` gets.

**Proxy mode** (`--proxy URL`) does the opposite: it serves `--www` locally
(same static-file rules as card mode) and forwards every other request,
verbatim, to a real device at `URL`. This is how a locally built UI gets
tested same-origin against real hardware without uploading it to the device's
card first.

# The overlay (`--overlay DIR`, card mode only)

A copy-on-write layer sitting in front of `--root`. Every write (an uploaded
file, an installed manifest, a `.idx` sidecar, a delete) goes into the
overlay; `--root` is never touched. Every read checks the overlay first, then
falls back to `--root`. Deleting a file that only exists in `--root` cannot
remove anything there, so it is recorded as an in-memory tombstone instead:
the file is hidden from reads and directory listings for the rest of this
run, exactly as if it were gone, but `--root` is untouched and the tombstone
evaporates the next time the tool starts. Directory listings merge both
layers by name, overlay entries winning, tombstoned names dropped. Without
`--overlay`, writes land directly in `--root` (this is also what real
firmware does: a set you install lands under `<SD_MOUNT>/sets/`).

# Firmware behaviours deliberately reproduced here

- **JSON key order** matches `http.rs`'s hand-rolled `format!` strings, field
  for field (Python dicts preserve insertion order, and `json.dumps` respects
  it, so building the response as an ordered dict is enough).
- **Route precedence**, including a quirk of ESP-IDF's httpd that the
  firmware relies on: a URI can match a wildcard registered for a *different*
  HTTP method than the one requested. Concretely, `/api/sets/*` and
  `/api/manifest` are only ever registered for `PUT`; a `GET` to either
  therefore does not 404 from "no such route" but instead falls through to
  the catch-all `/*` (`GET`), which does a `www/` lookup and 404s from there
  if nothing matches. A `DELETE` to `/api/sets/*`, on the other hand, matches
  no `DELETE`-registered pattern *and* no `GET` catch-all applies to it (the
  catch-all is `GET`-only) except that ESP-IDF's "URI matches, wrong method"
  rule fires against the `PUT` registration, giving 405. This mock
  reimplements that exact algorithm (see `dispatch`) rather than
  special-casing `/api/sets/*` and `/api/manifest` by hand.
- **Manifest installs** always delete `<dest>.idx` *before* writing the new
  manifest (`files::remove_index_beside` then `files::replace`) — the
  crash-safety ordering from `files.rs`, kept here for fidelity even though
  the mock cannot crash mid-write.
- **`is_manifest_path`**: only `filelist.*` directly at the card root, or any
  file directly inside `sets/` (not nested) whose name does not start with a
  dot (`.smooth`, `.tags`, `.smart` are plain files), and never
  `.idx`/`.tmp`/`.part`.
- **A new `set` is checked before anything is saved** (it must open), then
  the settings are saved, then the playlist is rebuilt for a changed
  `set`/`platforms`/`shuffle`. A rebuild that still fails (`set` = "" on a
  card with neither default manifest) is a 500 with the settings kept, as in
  `main.rs`. A platform filter (new, or kept across a `set` change) under
  which the playlist would have no entries is a 400 `no GIFs in the playlist
  match the platform filter "<filter>"; nothing was saved`, nothing saved
  (the firmware builds it, finds it empty and rebuilds the previous one).
- **`hostname`** is trimmed and lowercased, then must be 1-32 of a-z, 0-9
  and `-`, not starting or ending with `-` (`opendmd_core::hostname::valid`),
  else a 400; `""` leaves it as it was. A change is live at once, as on the
  device (no `reboot_required`). Status `mdns` (the name mDNS answers to) is
  always the hostname here: no other display to clash with. Status `id`,
  the stable panel ID, never changes with it: the firmware's scheme
  (`opendmd_core::panel_id`, `panel_id` below) over a made-up MAC,
  `--mac` (default `02:00:00:00:00:01`, a locally administered one:
  `tsjrj1qchc6a`), so two mocks with different `--mac`s are two panels.
  No mDNS here (`_http._tcp`, `_opendmd._tcp`: docs/api.md "Network").
- **A name another display has is refused.** `--taken NAME=IP,...`
  (default `other-display=192.0.2.42`; `""` for none) are the names
  other devices answer to (`<name>.local`). `GET /api/name-check?name=`
  answers `{"name","valid","taken","by"}` as the firmware does (the name
  trimmed and lowercased; `taken` null for an invalid name; the current
  name is never taken), after the device's wait: up to 1.2 s for a free
  name (`--name-query`), at once for a taken one. `PUT /api/config` with a
  changed `hostname` that is taken is a 409 `{"error":"name taken:
  <name>.local already answers from <ip>","name","by"}`, nothing saved.
  The firmware says "could not ask" (`taken` null, the save allowed) in
  setup mode or with its network worker busy; not modelled.
- **`GET /setup`** serves `firmware/web/setup.html` with its two template
  values filled in, as the firmware does (setup mode itself is not modelled).
- **Smooth motion's list, `/sets/.smooth`** (one card-absolute GIF path a
  line; `opendmd_core::tween::LIST_PATH`), needs nothing of its own, on the
  device or here: `GET /sets/.smooth` serves it like any file under
  `/sets/`, and `PUT /api/files/sets/.smooth` is — like anything directly in
  `sets/` — a manifest install (no `.idx` to delete, never the active
  playlist, so just the swap); the web app lists only `sets/*.txt` as
  playlists. Its smoothed copies are ordinary uploads under `cache/`; the
  simulated player drops its cached frame delays whenever a copy or a GIF
  is written, since a smoothed copy has more frames. A GIF written (`PUT
  /api/files/gifs/…`) drops its `cache/.failed` line, as the device does.
- **`POST /api/files/move {"from","to"}`** renames a GIF under `gifs/` as
  `http.rs` `move_file` does: 400 unless both are card-absolute
  `/gifs/….gif` paths (no tab or line break) and differ, 404 if `from` is
  not there, 409 if `to` is (a case-only rename is not a clash); the
  prepared copy moves to the new name's bucket (a stale copy there goes
  first), and the GIF's lines in `/sets/.smooth` and `/cache/.failed` are
  renamed; its own Formula (`/formulas/gifs/<folder>/<name>.psi` and `.psb`)
  follows it. `{ok, from, to, copy: "moved"|"removed"|"none", smooth, failed,
  formula: "moved"|"none"}`. A GIF deleted takes its own Formula with it
  (`formula: "removed"|"none"` in the reply).
  Playlists and overrides are the client's to rewrite.
- **No `GET`/`DELETE /api/sets/*` route** — sets are read at
  `GET /sets/<name>.txt` and deleted at `DELETE /api/files/sets/<name>.txt`.
- **`.gz` preference is `www/`-only**, and unconditional (no `Accept-Encoding`
  check) — the content type still comes from the logical, un-gzipped name.
- **The web app's files go out `no-cache` with an `ETag`**, and an
  `If-None-Match` naming it gets `304 Not Modified` (firmware `www.rs`
  "Caching"; the firmware's ETag is the pack's CRC, here each file's CRC-32).
  **`GET /mock/www-cache?legacy=1`** (mock only) serves them as 1.0.0-beta.13
  and earlier did instead (`pkg/` and the wasm `max-age=3600`, no ETag) until
  `?legacy=0`: web-smoke's www update pass loads the app that way first.
- **Directory listings are unsorted** (`os.scandir` order, standing in for
  FAT order) and sizes are opt-in (`?sizes=1`), matching the firmware's
  quadratic-`stat`-avoidance note in `files.rs`.
- `GET /api/config` never echoes `wifi_pass`, only `wifi_pass_set`.
- **`GET /mock/io`** (mock only, no firmware route): card-file requests
  (`/gifs/`, `/cache/`) in flight now and at most, how many, the bytes
  actually sent and how many were cut off by the client; `?reset=1` zeroes
  them, `&kbps=N` sends card files in 2 KB pieces at that rate (as the
  firmware's `IO_CHUNK` streaming), so a reader that hangs up early is
  measured as a device would see it. web-smoke's thumbnail checks use it.
- **`--read-delay MS` / `--write-delay MS`** (both 0 by default): a read of
  a playlist (`GET /sets/<name>.txt`, `/filelist*`) waits a random 0..MS ms
  before the card is looked at, as one queued behind a GIF on the stream
  task does; a write (`PUT /api/files/*`, `PUT /api/sets/*`, `DELETE
  /api/files/*`) waits so long before it is made. A request the web app
  sent before another may then be answered after it (a read of a playlist
  answered after its delete is a 404): `WEB_SMOKE_MOCK_ARGS` hands them to
  web-smoke's single sections.
- **`GET /api/events`** pushes the Now view's state as the firmware does
  (`events.rs`): a `text/event-stream` with `retry: 3000`, one `data:` event
  (the firmware's fields: the clock, `now_playing`, `paused`, the playlist,
  `brightness`, the card's state, night mode and the schedule, Follow
  RePlayOS) whenever it changes (the clock and position aside) and every
  3 s, looked at every 250 ms; at most 2 listeners, a third a 503 +
  `Retry-After: 5`. **`GET /mock/events?mode=on|off|full|quiet[&drop=1]`**
  (mock only): `off` answers 404 as firmware without the route, `full` 503
  as if two listened, `quiet` keeps the streams open with nothing sent (a
  dead one); `drop=1` ends the open streams; no `mode`: `{mode,
  listeners, opened}`. web-smoke's Now checks use it.
- **`GET /mock/card?id=<16 hex>`** (mock only): a power cycle with another
  card in — `sd.card_id` becomes `id`, uptime starts again; the files stay
  `--root`'s (same paths, as a card copied twice would be). `sd.card_id`
  is otherwise a hash of `--root`, and a `POST /api/card/format` gives a new
  one. web-smoke's card-swap check uses it.
- **`GET /mock/refresh?hz=N`** (mock only): the panel refresh
  `/api/status` reports as `refresh_hz` (100 until set) and `refresh_us`
  (its period, or `&us=N`: a measured refresh unlike the driver's); web-smoke's
  Formulas time row checks a refresh that doesn't divide 1000 (117 Hz).
  `?model=classic` instead makes both follow the panel timing that runs
  (`panel_now`) as the classic ESP32 does (`classic_refresh`: the
  library's figure as `refresh_hz`, the real clock's period as
  `refresh_us` and `scan.row_us`; 100 Hz and 7,987 µs at the defaults);
  `hz=` turns it off again; `&off_for=16` reports a refresh 10 % off the
  table's whenever the running `i2s_speed` is 16 (a panel that doesn't
  run the expected rate). tools/refresh_tools_test.py uses both.
- **`GET /mock/dwell?s=N`** (mock only): `--dwell` from now on, the file
  on screen included; web-smoke holds the file with it where a check is
  about one file (Now's resume, a Formula shown over the panel's GIF), so
  the playlist moving on can't end what is being measured.
- **`GET /mock/rate?r=X`** (mock only, 0.5..1.1, default 1): the file's
  position runs X ms per clock ms from now on, as a real panel's runs a
  little behind its clock; web-smoke's Now checks a sent Formula with it.
- **`GET /mock/fail-move?after=N`** (mock only): after N more moves that
  work, the next `POST /api/files/move` is a 404 (as when the GIF went
  meanwhile), then moves work again; `after=-1` turns it off.
  web-smoke's bulk move checks a batch that stops halfway with it.
- **`GET /mock/formula-busy?n=N`** (mock only): the next N moves of a GIF
  with its own Formula leave the Formula at the old name (`formula:
  "left"`, as files::move_formula when the display is preparing it); the
  web app moves it itself. web-smoke's gif_fx checks it.
- **`GET /mock/fail-list?dir=<card dir>&n=N`** (mock only): the next N
  listings of that directory are a 500 (a card read error). web-smoke's
  smart playlist checks refresh over a folder that cannot be read.
- **`transition` / `transition_ms`** in the config (`"dissolve"`, 400 by
  default): a name `opendmd_core::compositor::Kind::from_name` accepts
  (stored normalised) and 20..=2000 ms, else a 400. The mock plays nothing,
  so it only stores them; the page's previews are what show one.
- **The default manifest** is `filelist.txt`: `set` = `""` plays it,
  `"filelist.*"` selects that root manifest, anything else `sets/<set>.txt`.
  An obsolete `filelist.odm.txt` is ignored and refused as a set. A set whose
  manifest does not exist is a **404 `{"error":"set not found"}` with nothing
  saved**; a `/`, `\\` or `..` in it is a 400. `manifest` in status, the 409 on
  deleting the active manifest and the "is this install active" check all use
  the resolved path.
- **The playback cache.** `GET /api/cache` is `{total, prepared, state,
  count_ms, auto}`: `total` the playlist length, `prepared` how many of its entries
  have a prepared copy at their cache path (`cache/<Category>/<xx>/X.gif`)
  or play as they are (a `cache/.failed` line whose reason starts "more than
  256 colours": no copy on purpose, done), counted in a background thread after any change (an upload or delete under
  `cache/`, a forget, a GIF delete, a playlist rebuild) — the first request
  after one answers `"counting"` with the previous figure (null before the
  first count), as the device does. `GET /api/cache/list` is every copy's
  path; `POST /api/cache/forget {"path":"/gifs/…"}` deletes a GIF's copy;
  `DELETE /api/files/gifs/…` takes the copy with it. `GET /api/cache/failed`
  is `[{path, reason}]` from `cache/.failed`, `POST
  /api/cache/failed {"path","reason"}` appends a line to it (once per path;
  `{ok, path, added}`; one that plays as it is recounts) and `DELETE /api/cache/failed` removes it
  (`{ok, cleared}`): the GIFs that can never be prepared. A legacy `odm/`
  tree (the old prepared format) is ignored: never counted, listed or
  played. `DELETE /api/files/<dir>?recursive=1` removes a directory and
  everything under it, for `cache/` and `odm/` (and anything below them)
  only: `{ok, path, removed, done}` (files removed; `done` always true here —
  the firmware works at most ~4 s a request and says false: ask again);
  anywhere else a 400, a
  missing directory a 404.
- **Auto prepare** (`auto_prepare` in the config: `"idle"` by default,
  `"always"`, `"off"`, anything else a 400). `/api/cache` ends with
  `"auto":{mode,state,reason,policy,session,failed,avg_full_s,avg_drip_s,
  eta_s,current}` and status with `"cache":{state,prepared,total}`. The
  builder is simulated and **writes nothing**: its state follows the mock's
  own situation -- `off` -> idle/"off"; an empty playlist -> idle/"no
  playlist"; nothing counted yet -> idle; nothing missing -> `done`; the
  player paused (manually or by night mode "off") -> running at `full`
  (one file / 2 s); playing with `always` -> running at `drip` (one file /
  6 s); playing with `idle` -> paused/"playing". While running it walks the
  last count's missing list (`current`), every 25th file a known failure
  (`failed`), the rest added to `prepared` and `session`; `avg_*_s` are the
  fixed paces once one file went at that pace, `eta_s` = files left x
  `avg_full_s`. Any recount (anything that invalidates the cache count)
  drops the simulated copies and failures (not `session`), so `prepared` is
  the real count of copies unless the simulation has run since the last
  change -- the web-smoke cache checks, taken while the mock plays with
  `idle`, see real numbers only.
- **`/filelist*`** serves every root manifest (`filelist.txt`, `.hall`,
  `.xmas`, an obsolete `.odm.txt`) as `text/plain`, `no-cache`; a `/` after
  the name is a 404.
- **`POST /api/play {"path"}`** puts the file on "the panel" now (an
  off-playlist `now_playing`, ordinal and `gifs_started` bumped), and the
  schedule resumes at the next dwell. 404 if it does not open, 415 if it does
  not start with `GIF8` (the firmware's error text there comes from the
  decoder; here it is a fixed one), 400 for a relative or escaping path.
- **Recently played** (opendmd_core::history): every file start is
  recorded (distinct paths, newest first, at most 16 / 640 B stored; not
  `@power-on` or `@card:`); `GET /api/status?recent=1` adds `recent` and
  `recent_at` after `paused`, and `POST /api/skip?back=1` (Previous) plays
  the entry one older than the one on screen without recording it (404
  `nothing earlier` at the oldest).
- **Maximum brightness.** `max_brightness` (16..255, default 128 =
  `BRIGHTNESS_SAFE_MAX`) is a config field; a `brightness` above it (or the
  same request's) is a 400, lowering it lowers `brightness` in the same save,
  and the PUT reply and `/api/config` carry both. Status has `max_brightness`,
  `brightness_safe_max` and `safe_start_until` (30 for the mock's first 30 s,
  then null; the mock's "panel" is not held down, there is none).
- **Location.** `lat` and `lon` in `/api/config` (numbers to 2 decimals, or
  both null: not set); a PUT sets both (rounded to 0.01°) or clears both
  with nulls; one without the other, a non-number or out of range (±90,
  ±180) is a 400. Never in status (the firmware's sky inputs follow it).
- **Looks.** `look` (`colour`, `amber`, `red`, `green`, `blue`,
  `white`; `color` is stored as `colour`), `glow` (`off`, `short`, `long`) and
  `attract` (only `""` now) are config fields, validated as the firmware does (a
  400, nothing saved: `"clock"`, `"text:…"` and `"fx:…"` are gone; a Formula
  as attract is a playlist of it, chosen as `attract_set`)
  and applied live, no reindex. Status ends with `look`,
  `glow` and `glow_held` (12288 while glow is not `off` and the simulated player
  is playing, else 0).
  `POST /api/play` also takes the start-up
  show `@boot[?len=short|full|card&v=&ip=&ap=&note=]` (10 ms frames over
  1300 / 5600 ms, or the status card's 16384 ms loop; titled "Startup") (plus
  `@power-on`, `@card:`); any other `@...` is a 415 (`@clock…` and `@text…`,
  gone, with the firmware's sentence). They read no file. A playlist line may
  be one too; `/api/cache` never counts them as needing a copy; an
  `@clock…` / `@text…` line is skipped as the playlist is read.
  **Retired effects**: any `@fx:..` path (the old native `@fx:tunnel`,
  `@fx:starfield`, ... and the old `@fx:psi`) is a 415 from `POST /api/play`
  ("the built-in effects are gone: Formulas replace them (play one as
  @formula?psb=...)"); a playlist line starting `@fx:` is skipped, with a stderr
  line each time the playlist is read (and so is an `@clock…` / `@text…` one).
  **Formulas** (`@formula?psb=..[&a=&b=&c=&fps=&name=]`, a non-empty `src`;
  `name`, a playlist entry's, is its title): 20 ms
  frames (10 at `fps=100`, 40 at 25) over the source's `loop N` seconds
  (default 8); not compiled here (any `src` plays). A formula over the
  formula on screen replaces it in place (no new ordinal, a fresh dwell);
  `"live":true` does only that and is a 409 when no formula is on screen,
  or when it is not the one the last play without `live` put there (the
  playlist, Next or Previous moved on, maybe to another Formula: the
  firmware's `Engine::retune`; 400 with any other path); status names the
  new formula, as the firmware does. Over 2,048 B a formula's path is a 413.
  `"over":true` draws the formula over the file on screen instead (the
  firmware's Formula look from the editor): `{"ok":true,"path":..,"over":true}`,
  until the ordinal changes; `""` takes it off; `live` with none on is a
  409. Config `look_formula` (`""` or a formula's path; not compiled here:
  its name, blend and amount are the formula's own `name` and `look`
  lines, as on the firmware; `DELETE /api/files/formulas/<stem>.psi` of
  the one it names clears it, as on the firmware); status `formula_look`
  (null, or `{"source":"setting"|"over_gif","held":20480,...}`). Config
  `boot_formula` (the start-up show's Formula: `""`, the wordmark, or a
  Formula's path, checked as `look_formula` is; deleting the `.psi` it
  names clears it too); status `boot_formula` (null, or `{"played":true}`:
  the mock never falls back).
- **`GET /api/exists?path=`** is `{path, exists, size, is_dir}`, `size` null for
  a directory or a miss, `/` a directory.
- **`/api/status`** has `index_state` (`ready`, or `unavailable` when the
  manifest does not open; `building` is never observable, as on the device,
  because a rebuild holds the lock a status read needs), `www_version` and
  `www` (see the web app, below).
- **The web app.** On the device it is a www pack in flash
  (`docs/www-pack.md`); the mock serves `--www` as files, the way it always
  did (`<file>.gz` preferred, unconditionally), and does not read the pack
  format (the format has one implementation, in `opendmd-core`). `GET
  /api/www` is `{version, bytes, entries, ok, error}`: `version` the first
  line of `--www`/version.txt (what `make web` also writes into the pack's
  header), `bytes` the size of `www.pack` beside `--www` (0 if none),
  `entries` the files the pack would hold. `/api/status` carries the same
  object as `www`, and `www_version`. `PUT /api/www` wants a
  `Content-Length` (411), at most 786,432 B (413) and the `ODWP` magic
  (400), a header whose total length is not the body's (400); it replies
  as `GET` does and changes nothing served, but from then on reports the
  pushed header's version (bytes 20.., length at 18) as `version` and
  `www_version`, as the device would, so an update through the web app's
  "Check for updates" can be followed. `staged` is
  null until a PUT, then whether the last one would have been staged on the
  card (true unless `--sd` is `unreadable` or `none`; null again after one
  refused at its header, as on the device).
- **The card** (`--sd`): `ok` (the default); `unreadable`, a card that
  mounts but whose filesystem cannot be read (exFAT; firmware `sd::probe`):
  `sd` is `{mounted: true, readable: false, error: "card not readable: …"}`
  and nothing plays (`now_playing.path` "", `entries` 0, `index_state`
  `unavailable`); `none`, no card (`mounted: false`, `sd.check` a silent
  check); `stuck`, no answer to any command since a restart that kept its
  power (no card, or one stuck: `sd.stuck` true, `sd.error` says to check
  for a card and else to cut the power:
  firmware `opendmd_core::sd_check::NOT_ANSWERING`). Only `/api/status`,
  `PUT /api/www`'s `staged` and `GET /api/firmware`'s `pending`/`last`/`log`
  follow it; the card copy is still served. `POST /api/card/format`
  (`{"confirm":true}`) formats an unreadable card: 202, `sd.formatting`
  true for 3 s, then the card reads (`--sd ok` from then on); a readable
  card, no card or a format already running is a 409, as on the device.
- **Card speed** (`card_speed`: `safe` (the default), `fast`, `full` (API
  only), else a 400 `card_speed must be safe, fast or full`; the PUT reply
  adds `card_speed_applied` `now`, or `at_mount` with `--sd none`). Status
  `sd` has `clock_khz` (null with no card), `fallback`, `probe`,
  `slowdowns`, `recoveries`: safe is 20000 and no fallback, full 40000,
  fast 40000, or 20000 + fallback while the card is recorded slow.
  `--sd slowed` starts a readable card set to `fast` that has already been
  slowed (fallback, 20000, `slowdowns` 1, `probe` "slowed");
  `POST /api/card/full-speed` forgets the record (409 when `card_speed` is
  safe) and answers `{ok, applied, clock_khz}`; `POST /api/reboot?sd_io_fail=3`
  records the card slow too, `?sd_fallback=clear` forgets it.
- **Offline mode** (`network`: `on` (the default) or `off`, else a 400
  `network must be on or off`): a change answers `reboot_required: true`,
  as a WiFi change does (the firmware also writes it to the card's
  `/opendmd.json` and, after the restart, starts no WiFi at all). The mock
  only stores it: it keeps answering after a reboot with `off`.
- **Restarts**: `/api/status` `restarts` starts at `power_on`; a reboot,
  a firmware update, a panel trial undone and the `sd_io_fail` chain add
  theirs (newest first, at most 8), and `reset_reason`/`reset_note` follow
  the newest.
- **Security** (docs/api.md "Security"), checked in `route` before any
  handler: a `Host` that is not one of the panel's names (`opendmd.local`,
  `<hostname>[.local]`, the address the request came in on, `localhost`,
  `127.0.0.1`, any port) is a 421 `{"error":"this panel answers to …"}`,
  every method (DNS rebinding; no `Host`: allowed); a `POST`/`PUT`/`DELETE` whose `Origin` names another host[:port]
  than `Host` (scheme dropped, `:80` dropped, case ignored) is a 403
  `{"error":"cross-origin request refused"}` (no `Origin`: allowed); with
  `api_key` set (`PUT /api/config`, 8..64 of `A-Za-z0-9._~-`, `""` clears;
  `GET /api/config` shows only `api_key_set`) every `/api/*` request and
  every `GET` of `/gifs/*`, `/cache/*`, `/sets/*`, `/formulas/*`, `/filelist*` needs
  `Authorization: Bearer <key>` or `?key=<key>`, else 401 `{"error":"API key
  required"}` + `WWW-Authenticate: Bearer` (the web app's own files never
  do; setup mode is not modelled); and the JSON routes (`JSON_ROUTES`) with
  a non-empty body whose `Content-Type` is not `application/json` are a 415
  `{"error":"Content-Type must be application/json"}`. The web app's files
  and `/setup` carry the firmware's `Content-Security-Policy` (`APP_CSP`,
  `SETUP_CSP`) and `X-Content-Type-Options: nosniff`;
  a card file goes out as its image type or
  `application/octet-stream` (never HTML or SVG) with nosniff,
  `Content-Security-Policy: sandbox; default-src 'none'` and, for a non-image,
  `Content-Disposition: attachment`. `POST /api/follow/test` naming another
  host than the saved one, with no `code`, is a 400 when a code is saved;
  `PUT /api/config` with a new `follow_host` and no `follow_code` forgets the
  saved code. `PUT /api/www` takes only a signed pack (header byte 19 bit 0,
  the 72-byte trailer, against `--ota-pub`): 422 otherwise.
- **Firmware update** (docs/ota.md): `GET /api/firmware` is `{version,
  build, variant, layout, flash_size, pending, last, log}` (`layout`: the
  variant's partition table version, 4 for 4mb; `log`: the card's
  `/update/log.txt`, its last ≤1 KB of whole lines, or null; `variant` is
  `--variant`, 4mb by default, `flash_size` its flash, or `--flash-size`); `PUT /api/firmware` takes a signed bundle
  and verifies it as the firmware does against `--ota-pub`
  (repeatable, `ID=P` for key ID; default the keys the firmware trusts,
  `firmware/keys/opendmd.pub` as key 0 and `opendmd-1.pub` as key 1): 411 without a length, 413 over
  140 B + the layout's factory partition (2,883,584 B),
  422 `{"error":"<reason>"}` for any failure, a bundle for another flash
  layout (any other `ODFW` magic, such as an old 8mb one) or another partition table (a 4mb v3 or v2 bundle) and an image whose app descriptor is not `"<version> <variant>"`
  among them (nothing changes). Success: `{"ok":true,"version",
  "rebooting":true}`, then a simulated restart: for `RESTART_SECS` every
  `/api/*` request is a 503 `{"error":"restarting"}` (`Retry-After: 1`),
  then the player "boots" again reporting the new `version` in
  `/api/status` and `/api/firmware`, with `last` an updater-style line,
  `log` the lines the firmware and the updater would have appended, and
  `pending` null. Nothing is written to disk.
- **Features** (`features` in `/api/status` and `/api/firmware`: the
  optional parts compiled in, `["formulas", "jit"]`). `--no-formulas` is a
  build without them: `features` `[]`, status `psi_abi` null, `POST
  /api/play` of a Formula (or with `over`/`live`) a 501 `{"error":"Formulas
  aren’t in this firmware build"}`, a non-empty `look_formula` a 400 with
  it, and the playlist skips its Formula lines.
- **Remote control** (`--connect`: a build with `connect`, `features` gains
  `"connect"`; docs/api.md "Remote control"): `GET /api/connect`, `PUT
  /api/connect` (`enabled`, `name`), `POST /api/connect/pair[?qr=1]` (a
  5-minute window and its `https://opendmd.dev/c#<S>` link; a
  409 while off), `DELETE /api/connect/pair`, `DELETE
  /api/connect/controllers/<k>`, `POST /api/connect/forget`, in memory, with
  two controllers to start with. No server: on, the state is `open` at once.
- **Panel timing** (`opendmd_core::panel_timing`, docs/firmware.md): the
  config's `panel` (`clk_phase`, `latch_blanking` 1..4, `driver`,
  `i2s_speed` 8/16/20, `min_refresh` 30..240), `panel_now`, `panel_next`
  (what a restart would run, else null), `panel_trial_s`. A `panel` object is a trial (the clock
  edge and blanking at once; a driver, clock or refresh change staged for
  the next `POST /api/reboot`, which runs it on trial), reverting after
  `--panel-trial` seconds (60) unless `panel_confirm: true`; `false` undoes
  it (a boot trial by a simulated restart: the API 503s for
  `RESTART_SECS`); `panel: null` saves the defaults. Bad values are 400s
  with the firmware's messages, a confirm with no trial a 409. The mock has
  no panel, so nothing visible changes. `POST /api/panel/test`
  (`{"setting"}` / `{"stop":true}`) keeps the test's state and replies
  (A and B, `left_s`), a 409 during a trial, with a change staged for a
  restart, or `clk_phase` on a rising-edge-only chip; a stop, any config
  PUT or 120 s end it.
- **JSON bodies over 8 KB** (`PUT /api/config`, `POST /api/play`) are a 413
  `{"error":"body is N B, the limit is 8192 B"}`, judged on `Content-Length`.
- **Per-GIF overrides** (`opendmd_core::overrides`): a playlist's `.meta`
  sidecar (`/filelist.meta`, `/filelist.<x>.meta`, `/sets/<n>.meta` --
  `meta_path_for`/`meta_manifest_for` port `meta_path`/`manifest_for_meta`).
  `PUT`/`DELETE /api/files/<meta>` install/remove it like a manifest (a
  missing file on DELETE is fine) and reply with the playlist fields below,
  for whichever playlist is actually playing; `GET /api/overrides?set=`
  dumps one `.meta`'s overrides, parsed but unresolved. Replies that touch
  the playlist (`/api/reindex`, `/api/config` PUT, a manifest or `.meta`
  install/delete) now carry `overrides` too: how many of the playing
  playlist's entries have one, resolved case-insensitively
  (`opendmd_core::overrides::OverrideSet`); weight, dwell and loop
  overrides are not modelled in the simulated playback order.
- **The schedule and night mode** (`opendmd_core::schedule`): `GET`/`PUT
  /api/schedule` store the JSON verbatim (`""` for the empty schedule, read
  back as `{"rules":[],"night":null}`); `POST /api/wake {"minutes"}`
  suspends it. Evaluated (rules in order, first match wins; night beats
  every rule for `mode`; a wrapped `to <= from` window belongs to the day it
  starts, and to the date its `dates` are checked against; a night with `"sun":true` runs from sunset to sunrise at the
  saved `lat`/`lon`, `offset` minutes inside, the sun in floats -- off
  without a location) on every status read, right after a PUT/wake, and once a second in
  the ticker. A rule's `set` overlays the playlist actually playing (`/api/
  config`'s own `set` is untouched); night mode `"off"` freezes the
  simulated player the same way a manual pause does. `time`/`tz` in status
  are the host's local time through `zoneinfo` of the configured `tz_name`
  (falling back to host local time for an unknown zone) -- the mock has no
  real RTC/SNTP to simulate syncing.

# `--strict`

Behave like the current firmware where this mock otherwise differs on
purpose: a `..` escape through the `/*` catch-all is a plain 404 (not 400),
and `/api/exists` and `/api/play` cost a FAT directory scan of the parent
(15 ms + 0.15 ms per entry: ~20 ms in a bucket, ~590 ms in `gifs/Consoles`),
so a UI that stats or plays in a big directory feels it.

# Deliberate deviations from the firmware (per this tool's own spec)

- The real firmware's top-level `/*` catch-all does **not** 400 on a `..`
  escape: `files::card_path` returns `None`, the handler's `if let Some(..)`
  is simply skipped, and it falls through to a plain 404; `/www/*` looks the
  path up in the pack and 404s too. The card routes (`/gifs/*`, `/cache/*`,
  `/sets/*`, `/api/files/*`, `/api/files`) send 400. Without `--strict` the
  catch-all and `/www/*` 400.
- serde's exact "wrong type" error text is not reproduced verbatim (there is
  no serde here); a similarly shaped `"invalid JSON: ..."` message naming the
  offending field is produced instead.

# The now-playing simulation

Status carries `t_ms` (ms since the mock "booted") and, in `now_playing`,
`elapsed_ms` and `frame`: the file's position runs on a simulated clock from
the moment it started (paused: frozen; resumed: shifted by the pause, as the
engine does) through the file's real frame delays — the Graphic Control
Extensions of the prepared copy when there is one, else of the GIF, with
the player's rules (0 -> 100 ms, else >= 20 ms); a copy keeps its GIF's raw
delays, so either gives the same timeline. An ideal device: never late.

`--dwell` (default 5s) is a fixed cadence, independent of the configured
`dwell_min`/`dwell_max` (which are only ever stored and reported, never used
for actual pacing here — real dwell timing depends on each GIF's own loop
length, which this mock does not decode). The active manifest (whichever `set`
resolves to, see above) is read fresh on every rebuild,
filtered by the `platforms` setting (an entry survives if its filename starts
with `<PLATFORM>_`, case-insensitive, for any listed platform — the same
approximation of the real tag parser the task spec calls for), then played in
manifest order or a seeded-random order when `shuffle` is set (seeded, so
repeated rebuilds of the same filtered list are reproducible, not fresh
randomness every time).
"""

import argparse
import datetime
import hashlib
import http.client
import http.server
import json
import math
import os
import random
import re
import select
import socket
import shutil
import sys
import threading
import time
import traceback
import unicodedata
import urllib.parse
import zlib
from pathlib import Path

# --------------------------------------------------------------------------
# Constants shared with the firmware (config.rs, files.rs, www.rs)
# --------------------------------------------------------------------------

MANIFEST_REL = "filelist.txt"          # config::MANIFEST_PATH, relative to the card root
OBSOLETE_SET = "filelist.odm.txt"      # config::OBSOLETE_ODM_MANIFEST: ignored, refused as a set
MAX_JSON_BODY = 8192                   # http.rs MAX_JSON_BODY
FAILED_REL = "cache/.failed"           # config::BUILDER_FAILED_PATH, card-relative
CACHE_DIR = "cache"                    # the prepared copies (opendmd_core::layout)
LEGACY_DIR = "odm"                     # the old prepared format's tree: ignored
SET_NOT_FOUND = "set not found"        # state::SET_NOT_FOUND
SETS_DIR = "sets"                      # config::SETS_DIR
WWW_PARTITION_SIZE = 786_432           # the www partition (partitions.csv, table v4)
# Firmware update (docs/ota.md, tools/fw-sign.py): the bundle header and the
# factory partition the image must fit. A bundle's magic -> (variant, the
# partition table version) (opendmd_core::ota::LAYOUTS); the mock runs each
# variant's current table (OTA_CURRENT).
OTA_LAYOUTS = {b"ODFW44mb": ("4mb", 4), b"ODFW34mb": ("4mb", 3), b"ODFW1\0\0\0": ("4mb", 2)}
OTA_CURRENT = {"4mb": 4}
OTA_HEADER_LEN = 140
OTA_SIGNED_LEN = 76
OTA_FACTORY_BYTES = {"4mb": 0x2C0000}   # partitions.csv (v4)
OTA_BOARDS = {"4mb": "DevKit (4 MB)"}  # opendmd_core::ota::variant_name
RESTART_SECS = 3.0                     # the simulated restart after an update
# `reset_note` of an ESP32-S3 in power-safe (`--power-safe`; firmware src/s3board.rs NOTE).
POWER_SAFE_NOTE = "power-safe: the power supply dipped repeatedly (the panel was not started; a weak USB supply can do this too)"
# `reset_note` for the reasons the mock plays (firmware `Reason::note`).
RESTART_NOTES = {"api_reboot": "restarted on request",
                 "firmware_update": "restarted to install a firmware update",
                 "panel_trial": "restarted to undo a panel timing trial",
                 "card_failure": "card failure"}
MOCK_VERSION = "0.1.0-mock"
# docs/api.md "Security": the API key's alphabet and length, and the routes
# whose body is JSON (a non-empty body must say application/json).
API_KEY_RE = re.compile(r"[A-Za-z0-9._~-]{8,64}")
JSON_ROUTES = {
    ("PUT", "/api/config"), ("PUT", "/api/schedule"), ("POST", "/api/wake"), ("POST", "/api/play"),
    ("POST", "/api/cache/failed"), ("POST", "/api/cache/forget"), ("POST", "/api/follow/test"),
    ("POST", "/api/files/move"), ("POST", "/api/card/format"), ("PUT", "/api/connect"),
}
FORMAT_SECS = 3.0                      # POST /api/card/format's simulated format
SD_CAPACITY_BYTES = 31_266_439_168     # a plausible "measured" capacity for /api/status

# firmware config::BRIGHTNESS_SAFE_MAX (128: measured on a test panel, see there);
# the ceiling's range is opendmd-core brightness::MIN_MAX..=255.
BRIGHTNESS_SAFE_MAX = 144
# firmware config::SAFE_START: /api/status `safe_start_until` is this (uptime
# seconds) until the mock's uptime passes it, then null. The mock has no
# network to wait for, so the window is counted from its start only.
SAFE_START_SECS = 30
MIN_MAX_BRIGHTNESS = 16


def resolve_brightness(brightness, max_b, new_brightness, new_max):
    """opendmd_core::brightness::resolve: (brightness, max) to save, or an
    error message for a 400."""
    if new_max is not None:
        if not (MIN_MAX_BRIGHTNESS <= new_max <= 255):
            return None, f"max_brightness must be {MIN_MAX_BRIGHTNESS}..=255, not {new_max}"
        max_b = new_max
    if new_brightness is not None:
        if new_brightness > max_b:
            return None, (f"brightness {new_brightness} is above the maximum {max_b}; "
                          "raise Maximum brightness first")
        brightness = new_brightness
    return (min(brightness, max_b), max_b), None


# Panel timing (opendmd_core::panel_timing): the same state machine as the
# device's `Tuner`. Times are monotonic seconds; `trial_secs` is the trial's
# length (`--panel-trial`, 60 like the firmware's TRIAL).
PANEL_DEFAULTS = {"clk_phase": True, "latch_blanking": 1, "driver": "shiftreg", "i2s_speed": 8, "min_refresh": 60}
PANEL_DRIVERS = ("shiftreg", "fm6124", "fm6126a", "icn2038s", "mbi5124", "dp3246")
PANEL_BOOT_KEYS = ("driver", "i2s_speed", "min_refresh")
PANEL_TEST_S = 120  # panel_test::LIMIT
# /api/status scan.beam and scan.beam.split, as the firmware names them
# (docs/api.md): the mock draws nothing, so all zero.
MOCK_BEAM = {k: 0 for k in ("frames", "late_frames", "late_pairs", "late_starts", "retargets", "waits", "pair_waits",
                            "wait_us", "write_us", "pair_us", "first_us", "last_us", "unread")}
MOCK_BEAM_SPLIT = {k: 0 for k in ("carried", "second", "heavy", "whole_pairs", "bursts", "late", "pass_us", "pass_write_us",
                                  "spin_us", "flushes", "pass_missed", "whole_for_loop", "late_after_pass", "pass_lost")}


def classic_refresh(i2s_speed, min_refresh, width=128, rows=16, depth=8):
    """What the classic ESP32 runs for a panel timing: (transition bit,
    the library's refresh figure in Hz, the real refresh in µs). The
    library raises its transition bit T until its figure, worked out from
    the clock asked for (ESP32-HUB75-MatrixPanel-I2S-DMA.cpp:149-176), reaches
    `min_refresh`; the I2S divider then runs 10 MHz for 8 and 20 MHz for
    anything above (esp32_i2s_parallel_dma.cpp:300). docs/firmware.md,
    Panel timing, has the table."""
    nominal = i2s_speed * 1_000_000
    t = 0
    while True:
        ns_latch = (width * (10**12 // nominal)) // 1000
        ns_row = depth * ns_latch + sum((1 << (i - t - 1)) * ns_latch for i in range(t + 1, depth))
        calc = 10**9 // (ns_row * rows)
        if calc >= min_refresh or t >= depth - 1:
            break
        t += 1
    real = 10_000_000 if i2s_speed <= 8 else 20_000_000
    passes = depth + (1 << (depth - 1 - t)) - 1
    return t, calc, round(rows * passes * width * 1_000_000 / real)


def panel_patch(obj):
    """Validate a `panel` object as http.rs + PanelPatch::new do: (patch, None) or (None, error)."""
    if not isinstance(obj, dict):
        return None, "invalid JSON: field 'panel' must be an object or null"
    for k in obj:
        if k not in PANEL_DEFAULTS:
            return None, f"invalid JSON: unknown field `{k}`, expected one of `clk_phase`, `latch_blanking`, `driver`, `i2s_speed`, `min_refresh`"
    out = {}
    for k, v in obj.items():
        if v is None:
            continue
        isint = isinstance(v, int) and not isinstance(v, bool)
        if k == "clk_phase":
            if not isinstance(v, bool):
                return None, "invalid JSON: panel.clk_phase must be a boolean"
            out[k] = v
        elif k == "driver":
            if not isinstance(v, str):
                return None, "invalid JSON: panel.driver must be a string"
            d = v.strip().lower()
            if d not in PANEL_DRIVERS:
                return None, f"panel.driver must be {', '.join(PANEL_DRIVERS)}, not {json.dumps(v)}"
            out[k] = d
        elif not isint:
            return None, f"invalid JSON: panel.{k} must be an integer"
        elif k == "latch_blanking" and not 1 <= v <= 4:
            return None, f"panel.latch_blanking must be 1..=4, not {v}"
        elif k == "i2s_speed" and v not in (8, 16, 20):
            return None, f"panel.i2s_speed must be 8, 16 or 20 (MHz), not {v}"
        elif k == "min_refresh" and not 30 <= v <= 240:
            return None, f"panel.min_refresh must be 30..=240 (Hz), not {v}"
        else:
            out[k] = v
    return out, None


class PanelTuner:
    def __init__(self, trial_secs: float = 60.0):
        self.trial_secs = trial_secs
        self.saved = dict(PANEL_DEFAULTS)
        self.running = dict(PANEL_DEFAULTS)
        self.trial = None      # {"kind": "live"|"boot", "until": monotonic}
        self.staged = None
        self.test = None       # POST /api/panel/test: {"setting", "until"}

    @staticmethod
    def same_boot(a, b):
        return all(a[k] == b[k] for k in PANEL_BOOT_KEYS)

    @staticmethod
    def effective(t):
        return dict(t, clk_phase=t["clk_phase"] or t["driver"] in ("mbi5124", "dp3246"))

    def next_boot(self):
        if self.staged:
            return dict(self.staged)
        return None if self.same_boot(self.saved, self.running) else dict(self.saved)

    def restart_needed(self):
        return self.next_boot() is not None

    @staticmethod
    def test_variants(setting, base):
        """panel_test::variants: A and B for the setting under test."""
        if setting == "clk_phase":
            return dict(base, clk_phase=True), dict(base, clk_phase=False)
        lb = base["latch_blanking"]
        return dict(base), dict(base, latch_blanking=min(lb + 2, 4) if lb < 4 else 2)

    def poll(self):
        """Revert a trial whose time is up; True if that needs a restart."""
        if self.test and time.monotonic() >= self.test["until"]:
            self.test = None
        if self.trial and time.monotonic() >= self.trial["until"]:
            return self.revert()
        return False

    def base(self):
        return dict(self.running) if self.trial else dict(self.staged or self.saved)

    def revert(self):
        self.staged = None
        t, self.trial = self.trial, None
        if t and t["kind"] == "boot":
            return True
        if t:
            self.running.update(clk_phase=self.saved["clk_phase"], latch_blanking=self.saved["latch_blanking"])
        return False

    def try_(self, patch):
        target = dict(self.base(), **patch)
        if self.same_boot(target, self.running):
            kind = self.trial["kind"] if self.trial else "live"
            self.running = target
            self.trial = {"kind": kind, "until": time.monotonic() + self.trial_secs}
            self.staged = None
        else:
            self.staged = target

    def save(self, patch):
        target = dict(PANEL_DEFAULTS) if patch is None else dict(self.base(), **patch)
        self.saved = target
        self.trial = None
        self.staged = None
        self.running.update(clk_phase=target["clk_phase"], latch_blanking=target["latch_blanking"])

    def confirm(self):
        if not self.trial:
            return False
        self.trial = None
        self.saved = dict(self.running)
        return True

    def boot(self):
        """A (simulated) restart: a staged trial runs for this boot only."""
        if self.staged:
            self.running = self.staged
            self.trial = {"kind": "boot", "until": time.monotonic() + self.trial_secs}
        else:
            self.running = dict(self.saved)
            self.trial = None
        self.staged = None

    def fields(self):
        left = None
        if self.trial:
            left = max(0, math.ceil(self.trial["until"] - time.monotonic()))
        return {"panel": dict(self.saved), "panel_now": self.effective(self.running),
                "panel_next": self.next_boot(), "panel_trial_s": left}


DEFAULT_SETTINGS = {
    "wifi_ssid": "MockNet",
    "wifi_pass": "secret",
    # A work or school network's login (802.1X, opendmd_core::wifi_login):
    # the username ("" = none), the outer identity ("" = the username) and
    # TTLS's inner method; the password is wifi_pass.
    "wifi_eap_user": "",
    "wifi_eap_identity": "",
    "wifi_eap_ttls": "mschapv2",
    "brightness": 96,
    "max_brightness": BRIGHTNESS_SAFE_MAX,
    "dwell_min": 1,
    "dwell_max": 30,
    "shuffle": True,
    "platforms": "",
    "set": "",
    "hostname": "opendmd-mock",
    "tz": "UTC0",
    "tz_name": "UTC",
    "transition": "dissolve",   # config::TRANSITION (opendmd_core::compositor)
    "transition_ms": 400,
    "auto_prepare": "idle",     # opendmd_core::auto_prepare: idle (default) / always / off
    "card_speed": "safe",       # config::CARD_SPEED: safe / fast / full
    "network": "on",            # offline mode: on / off (off: no WiFi from the next boot)
    "beta_updates": False,      # "Get beta updates": the web app's update check reads beta.json
    "follow": False,            # Follow RePlayOS
    "follow_host": "",
    "follow_code": "",          # the NET CONTROL code -- never echoed back
    "attract_set": None,        # None = "the current playlist", else a `set` value
    "attract": "",              # only "" (the playlist) now
    "look": "colour",           # colour / amber / red / green / blue / white
    "glow": "off",              # off / short / long
    "look_formula": "",         # the Formula look: "" or a formula's @formula?psb=.. path
    "boot_show": "short",       # the start-up show: off / short / full
    "boot_formula": "",         # the start-up show's Formula: "" (the wordmark) or a Formula's path
    "panel_sync": True,         # writes paced to the panel's refresh (no tearing)
    "panel_split": True,        # with it, each frame's bottom half a refresh after the top
    "formula_jit": True,        # the Formulas' JIT (the device's kill switch)
    "formula_arena": False,     # dev: a Formula's memory set aside at boot
    "api_key": "",              # "" = no key asked; never echoed back
    "lat": None,                # the panel's location, 0.01° (both or neither);
    "lon": None,                # in /api/config only, never in status
}
LOOKS = ("colour", "amber", "red", "green", "blue", "white")
GLOWS = ("off", "short", "long")
BOOT_SHOWS = ("off", "short", "full")
# The start-up show as a virtual file (`@boot[?len=short|full|card&..]`,
# opendmd_core::boot): the show once (1300 / 5600 ms) or one loop of the
# status card (16384 ms), in 10 ms frames.
BOOT_MS = {"short": 1300, "full": 5600, "card": 16384}
GLOW_HELD_BYTES = 12288         # the glow's 12 KB copy

# opendmd_core::compositor::Kind names, and the duration range
TRANSITIONS = ["dissolve", "wipe_left", "wipe_right", "wipe_down", "wipe_up", "blinds", "push", "fade", "none"]
TRANSITION_MS = (20, 2000)

# field -> expected type, for PUT /api/config validation
FIELD_TYPES = {
    "wifi_ssid": "str",
    "wifi_pass": "str",
    "wifi_eap_user": "str",
    "wifi_eap_identity": "str",
    "wifi_eap_ttls": "str",
    "brightness": "u8",
    "max_brightness": "u32",
    "dwell_min": "u64",
    "dwell_max": "u64",
    "shuffle": "bool",
    "platforms": "str",
    "set": "str",
    "hostname": "str",
    "tz": "str",
    "tz_name": "str",
    "transition": "str",
    "transition_ms": "u64",
    "auto_prepare": "str",
    "card_speed": "str",
    "network": "str",
    "beta_updates": "bool",
    "follow": "bool",
    "follow_host": "str",
    "follow_code": "str",
    "attract": "str",
    "look": "str",
    "glow": "str",
    "look_formula": "str",
    "boot_show": "str",
    "boot_formula": "str",
    "panel_sync": "bool",
    "panel_split": "bool",
    "formula_jit": "bool",
    "formula_arena": "bool",
    "api_key": "str",
    # "attract_set" is not here: it is null-or-string, validated by hand
    # alongside "set" (see h_config_put).
}
AUTO_PREPARE = ("idle", "always", "off")
CARD_SPEED = ("safe", "fast", "full")
NETWORK = ("on", "off")        # offline mode: config `network`
# The simulated builder's pace (seconds per file) and its known failures.
AUTO_FULL_S, AUTO_DRIP_S, AUTO_FAIL_EVERY = 2.0, 6.0, 25

SCHEDULE_MAX = 2048            # nvs_config::SCHEDULE_MAX
WAKE_MAX_MINUTES = 24 * 60     # config::WAKE_MAX_MINUTES

STATUS_TEXT = {
    200: "OK",
    202: "Accepted",
    302: "Found",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    409: "Conflict",
    411: "Length Required",
    413: "Payload Too Large",
    415: "Unsupported Media Type",
    421: "Misdirected Request",
    422: "Unprocessable Entity",
    500: "Internal Server Error",
    503: "Service Unavailable",
}

WIFI_SCAN_RESULTS = [
    {"ssid": "MockNet", "rssi": -48, "channel": 6, "auth": "WPA2", "secure": True},
    {"ssid": "Neighbour5G", "rssi": -61, "channel": 36, "auth": "WPA2", "secure": True},
    {"ssid": "CoffeeShop", "rssi": -70, "channel": 11, "auth": "open", "secure": False},
    {"ssid": "IoT_Backhaul", "rssi": -55, "channel": 1, "auth": "WPA3", "secure": True},
    {"ssid": "ApartmentB", "rssi": -82, "channel": 44, "auth": "WPA2", "secure": True},
    {"ssid": "CampusNet", "rssi": -66, "channel": 1, "auth": "WPA2-Ent", "secure": True},
]
# opendmd_core::wifi_login
EAP_MAX_NAME = 128
EAP_MAX_PASS = 128
EAP_TTLS = ("mschapv2", "mschap", "pap", "chap")


# --------------------------------------------------------------------------
# files.rs equivalents: path handling, mime/cache tables
# --------------------------------------------------------------------------

def percent_decode(s: str) -> str:
    """Port of httpd.rs's percent_decode: '+' -> space, bad escapes pass
    through unchanged, byte-oriented (percent escapes are always ASCII)."""
    b = s.encode("latin-1", "replace")
    out = bytearray()
    i, n = 0, len(b)
    while i < n:
        c = b[i]
        if c == 0x25 and i + 2 < n:  # '%'
            hexpair = b[i + 1:i + 3]
            try:
                out.append(int(hexpair.decode("ascii"), 16))
                i += 3
                continue
            except ValueError:
                out.append(c)
                i += 1
                continue
        elif c == 0x2B:  # '+'
            out.append(0x20)
            i += 1
        else:
            out.append(c)
            i += 1
    return out.decode("utf-8", "replace")


def query_param(query, key):
    if query is None:
        return None
    for pair in query.split("&"):
        if "=" not in pair:
            continue
        k, v = pair.split("=", 1)
        if k == key:
            return percent_decode(v)
    return None


def card_path(rel: str):
    """Port of files::card_path: reject any '..' component. Returns the
    trimmed relative path (possibly ""), or None if it escapes."""
    rel = rel.lstrip("/")
    if "\0" in rel or "\\" in rel:
        return None
    for part in rel.split("/"):
        if part == "..":
            return None
    return rel


def is_root_manifest_name(rel: str) -> bool:
    """files::is_root_manifest_name: `filelist.*`, not its .idx or a temp."""
    name = rel.rsplit("/", 1)[-1]
    return name.startswith("filelist.") and not name.endswith((".idx", ".tmp", ".part"))


def mime_for(rel: str) -> str:
    # Root manifests have whatever extension their owner chose; all text.
    if is_root_manifest_name(rel):
        return "text/plain; charset=utf-8"
    if rel.lower().endswith(".meta"):
        return "text/plain; charset=utf-8"
    ext = Path(rel).suffix.lstrip(".").lower()
    return {
        "html": "text/html; charset=utf-8",
        "htm": "text/html; charset=utf-8",
        "js": "text/javascript; charset=utf-8",
        "mjs": "text/javascript; charset=utf-8",
        "wasm": "application/wasm",
        "css": "text/css; charset=utf-8",
        "json": "application/json",
        "map": "application/json",
        "png": "image/png",
        "gif": "image/gif",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "svg": "image/svg+xml",
        "woff2": "font/woff2",
        "ico": "image/x-icon",
        "txt": "text/plain; charset=utf-8",
    }.get(ext, "application/octet-stream")


# opendmd_core::access::APP_CSP and SETUP_CSP, as the firmware sends them.
APP_CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; "
           "style-src 'self' 'unsafe-inline'; img-src * data: blob:; media-src 'self' blob:; connect-src *; "
           "object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
SETUP_CSP = "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
CARD_CSP = "sandbox; default-src 'none'"
CARD_PREFIXES = ("/gifs/", "/cache/", "/sets/", "/formulas/", "/filelist")


def is_playlist_read(rel_full: str) -> bool:
    """A playlist's file (`/sets/<name>.txt`, `/filelist*`; not one of the
    web app's own lists in /sets/, a dot-file): what --read-delay holds."""
    if rel_full.startswith("/filelist"):
        return True
    name = rel_full[len("/sets/"):] if rel_full.startswith("/sets/") else ""
    return bool(name) and "/" not in name and not name.startswith(".") and name.endswith(".txt")


def card_media_type(rel: str) -> str | None:
    """opendmd_core::access::card_media_type: an image's own type, else None
    (sent as application/octet-stream, as a download)."""
    name = rel.rsplit("/", 1)[-1]
    ext = name.rsplit(".", 1)[1].lower() if "." in name else ""
    return {"gif": "image/gif", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
            "webp": "image/webp"}.get(ext)


def host_name(h: str) -> str:
    """access.rs host_name: no port, lowercased, no trailing dot."""
    h = h.strip().lower().rstrip("/")
    if h.startswith("["):
        return h.split("]", 1)[0] + "]" if "]" in h else h
    if ":" in h:
        name, port = h.rsplit(":", 1)
        if port.isdigit():
            h = name
    return h[:-1] if h.endswith(".") else h


def host_allowed(host: str, hostname: str, ip: str, was: str = "") -> bool:
    """access.rs host_allowed: the panel's own names (DNS rebinding), and
    the one before its last rename (`was`)."""
    h = host_name(host)
    if not h:
        return False
    if h in ("localhost", "127.0.0.1", "[::1]", "opendmd.local", "opendmd"):
        return True
    for n in (hostname.strip().lower(), was.strip().lower()):
        if n and h in (n, n + ".local"):
            return True
    return bool(ip) and h == ip.lower()


def cache_for(rel: str) -> str:
    """A card file's cache policy (firmware files::cache_for); the web app's is WWW_CACHE."""
    if is_root_manifest_name(rel):
        return "no-cache"
    if rel.lower().endswith(".meta"):
        return "no-cache"
    ext = Path(rel).suffix.lstrip(".").lower()
    if ext in ("html", "htm", "js", "mjs", "json"):
        return "no-cache"
    return "max-age=3600"


def beta13_cache_for(rel: str) -> str:
    """The web app's cache policy up to 1.0.0-beta.13 (GET /mock/www-cache?legacy=1)."""
    if "/pkg/" in f"/{rel}":
        return "max-age=3600"
    ext = Path(rel).suffix.lstrip(".").lower()
    return "no-cache" if ext in ("html", "htm", "js", "mjs", "json", "txt") else "max-age=3600"


# The web app's files (the firmware's www pack, `www::serve`): every one
# `no-cache` with an ETag, and `If-None-Match` answered 304 Not Modified, so
# a reload costs a few small answers and an updated app is never mixed with
# an earlier one. The firmware's ETag is the pack's CRC (one value for every
# file of a pack); here each file's own CRC-32, kept by size and mtime:
# either way it changes when the file does.
WWW_CACHE = "no-cache"
_etags: dict[Path, tuple[int, int, str]] = {}


def www_etag(actual: Path) -> str:
    st = actual.stat()
    hit = _etags.get(actual)
    if hit and hit[0] == st.st_size and hit[1] == st.st_mtime_ns:
        return hit[2]
    tag = f'"{zlib.crc32(actual.read_bytes()):08x}"'
    _etags[actual] = (st.st_size, st.st_mtime_ns, tag)
    return tag


def etag_matches(header: str | None, tag: str) -> bool:
    """`If-None-Match` against our ETag: `*`, or the tag in its list (weak or not)."""
    if not header:
        return False
    return any(t.strip() in ("*", tag, "W/" + tag) for t in header.split(","))


def is_manifest_path(rel: str) -> bool:
    """Port of files::is_manifest_path, in root-relative terms."""
    if rel.endswith((".idx", ".tmp", ".part", ".meta")):
        return False
    parts = rel.split("/")
    if len(parts) == 1 and parts[0].startswith("filelist."):
        return True
    if len(parts) == 2 and parts[0] == SETS_DIR and not parts[1].startswith("."):
        return True
    return False


def meta_path_for(manifest_rel: str) -> str:
    """opendmd_core::overrides::meta_path, in root-relative terms: strip a
    '.txt' suffix if there is one, else append '.meta' -- '/filelist.txt' ->
    '/filelist.meta', '/filelist.hall' -> '/filelist.hall.meta',
    '/sets/x.txt' -> '/sets/x.meta'."""
    if manifest_rel.endswith(".txt"):
        return manifest_rel[: -len(".txt")] + ".meta"
    return manifest_rel + ".meta"


def meta_manifest_for(rel: str) -> str | None:
    """Port of files::meta_manifest (+ opendmd_core::overrides::
    manifest_for_meta): the manifest a `.meta` path belongs to, or None if
    `rel` is not a root `filelist*.meta` or a `sets/*.meta`."""
    if not rel.lower().endswith(".meta"):
        return None
    stem = rel[: -len(".meta")]
    if "/" in stem:
        dir_, name = stem.rsplit("/", 1)
    else:
        dir_, name = "", stem
    if not name:
        return None
    in_root = dir_ == ""
    in_sets = dir_ == SETS_DIR
    if not (in_sets or (in_root and name.startswith("filelist"))):
        return None
    if in_sets or name == "filelist":
        return stem + ".txt"
    return stem


PLATFORM_PREFIX_RE = re.compile(r"^[A-Za-z0-9]+_")
# opendmd_core::hostname::valid
HOSTNAME_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?")


def platform_list(platforms: str) -> list[str]:
    """The `platforms` setting as uppercased names, blanks dropped."""
    return [p.strip().upper() for p in platforms.split(",") if p.strip()]


def matches_platforms(line: str, platforms: list[str]) -> bool:
    """The filter's approximation (see the module docstring): the file name
    starts with `<PLATFORM>_` for any of them, case-insensitive."""
    name = line.rsplit("/", 1)[-1].upper()
    return any(name.startswith(p + "_") for p in platforms)
TRAILING_NUM_RE = re.compile(r"_\d+$")


def derive_title(manifest_line: str, settings: dict) -> str:
    name = manifest_line.rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if "." in name else name
    upper = stem.upper()
    stripped = None
    for p in (p.strip() for p in settings["platforms"].split(",") if p.strip()):
        if upper.startswith(p.upper() + "_"):
            stripped = stem[len(p) + 1:]
            break
    if stripped is None:
        m = PLATFORM_PREFIX_RE.match(stem)
        stripped = stem[m.end():] if m else stem
    stripped = TRAILING_NUM_RE.sub("", stripped)
    return stripped.replace("_", " ")


# --------------------------------------------------------------------------
# Follow RePlayOS: opendmd_core's follow state machine, ported (simplified
# but faithful -- see the Follow class below)
# --------------------------------------------------------------------------

# RePlayOS system id -> (console name, platform tag): the pairs the task
# spec lists. An "arcade_*" id is Arcade/ARCADE; anything else unknown shows
# its id with underscores as spaces and a null platform.
CONSOLE_MAP = {
    "sega_smd": ("Mega Drive", "MD"),
    "nintendo_snes": ("Super Nintendo", "SNES"),
    "nintendo_gb": ("Game Boy", "GB"),
    "nintendo_gbc": ("Game Boy Color", "GBC"),
    "nintendo_gba": ("Game Boy Advance", "GBA"),
    "sega_st": ("Saturn", "SATURN"),
    "nintendo_ds": ("Nintendo DS", "NDS"),
    "nintendo_nes": ("NES", "NES"),
    "sega_sms": ("Master System", "SMS"),
    "nec_pce": ("PC Engine", "PCE"),
    "sony_psx": ("PlayStation", "PS1"),
    "nintendo_n64": ("Nintendo 64", "N64"),
    "sega_gg": ("Game Gear", "GAMEGEAR"),
    "snk_ngp": ("Neo Geo Pocket", "NGP"),
}


def console_for(system_id: str | None):
    """(console name, platform tag) for a RePlayOS system id, or (None,
    None) for an empty one."""
    if not system_id:
        return None, None
    if system_id in CONSOLE_MAP:
        return CONSOLE_MAP[system_id]
    if system_id.startswith("arcade_") or system_id == "arcade":
        return "Arcade", "ARCADE"
    return system_id.replace("_", " "), None


BRACKET_TAGS_RE = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")


def clean_game_name(name: str) -> str:
    """RePlayOS's game_name with bracketed tags removed: 'Sonic the
    Hedgehog 3 (USA)' -> 'Sonic the Hedgehog 3'."""
    return BRACKET_TAGS_RE.sub("", name or "").strip()


TITLE_STOPWORDS = {"the", "a", "an", "of", "and", "in", "on", "for", "to", "vs", "ii", "iii", "iv", "edition"}
TITLE_TOKEN_RE = re.compile(r"[a-z0-9]+")


def title_tokens(s: str) -> set[str]:
    return {t for t in TITLE_TOKEN_RE.findall(s.lower()) if t not in TITLE_STOPWORDS}


def compute_matches(ctx: "Context", platform: str | None, game_clean: str) -> int | None:
    """A rough stand-in for opendmd_core's `title_score`: entries of the
    playing playlist whose filename has this platform's prefix and whose
    derived title shares at least one non-stopword token with the game
    name."""
    if not platform:
        return None
    want = title_tokens(game_clean)
    if not want:
        return 0
    plat_prefix = platform.upper() + "_"
    with ctx.lock:
        playlist = list(ctx.player.playlist)
        settings = dict(ctx.settings)
    n = 0
    for line in playlist:
        name = line.rsplit("/", 1)[-1].upper()
        if not name.startswith(plat_prefix):
            continue
        if title_tokens(derive_title(line, settings)) & want:
            n += 1
    return n


VIRTUAL_POWER_ON = "@power-on"


ATTRACT_MESSAGE = ('attract must be "" (the playlist): the clock, the scrolling text and the built-in effects are gone;'
                   ' for a Formula (a clock is one), make a playlist of it and choose it as attract_set')
RETIRED_LIVE_MESSAGE = "the clock and the scrolling text are gone: play a Formula (a clock is one, @formula:big-clock)"
RETIRED_FX_MESSAGE = "the built-in effects are gone: Formulas replace them (play one as @formula?psb=…)"


def _bundled() -> dict[str, str]:
    """The bundled Formulas by file stem (opendmd-web/formulas/'s `-- bundle`
    files, the header cut), as the firmware builds them in: what
    `@formula:<stem>` plays."""
    out = {}
    folder = Path(__file__).resolve().parent.parent / "opendmd-web" / "formulas"
    for f in sorted(folder.glob("*.psi")):
        lines = f.read_text(encoding="utf-8").split("\n")
        if "-- bundle" in lines:
            n = 0
            while n < len(lines) and lines[n].startswith("--"):
                n += 1
            out[f.stem] = "\n".join(lines[n:])
    return out


BUNDLED_FORMULAS = _bundled()
# A user's Formula on the card: `<path>.psi[?a=&b=&c=&fps=]` (synth::formula_file).
FORMULA_FILE_RE = re.compile(r"^/.*[^/]\.psi(\?.*)?$", re.I)
INLINE_MAX = 6144     # synth::MAX_FORMULA_PATH
FORMULA_FILE_MAX = 16384  # synth::MAX_FORMULA_FILE: POST /api/play/formula's body
# synth::SENT: the Formula POST /api/play/formula holds in memory (one;
# let go when the panel moves on), as compiled bytes.
SENT = "@formula:~sent"
SENT_PSB: list[bytes | None] = [None]
# Its bytes' CRC-32, as http.rs takes it: `now_playing.sent`.
SENT_CRC: list[int] = [0]
LOOK_INLINE_MAX = 2048  # synth::MAX_LOOK_PATH
NO_SUCH_FORMULA = "there is no bundled Formula by that name"
SENT_GONE = "that Formula is no longer on the panel: show it again"  # fx_psi::SENT_GONE


def stem_title(stem: str) -> str:
    """synth::stem_title: `endless-road` -> "Endless road"."""
    t = re.sub(r"[-_]", " ", stem)[:60].strip()
    return t[:1].upper() + t[1:] if t else "Formula"


def is_formula_ref(path: str) -> bool:
    """A Formula the device plays from its path or the card: inline, by name, a file."""
    return path.startswith("@formula?") or path.startswith("@formula:") or bool(FORMULA_FILE_RE.match(path))


def is_retired_live(path: str) -> bool:
    """synth::is_retired_live: the clock's or the scrolling text's path
    (`@clock[?..]`, `@text?..`), gone."""
    return path.partition("?")[0] in ("@clock", "@text")


def live_parse(path: str):
    """A drawn path (`@boot[?..]`, `@formula?psb=..`, `@formula:<name>`)
    -> ("boot"|"formula", {param: value}) with the values percent-decoded,
    or None for anything else (a formula needs a header this player takes)."""
    head, _, query = path.partition("?")
    if head == SENT:
        info = psb_info(SENT_PSB[0]) if SENT_PSB[0] is not None else None
        if info is None:
            return None
        params = {k: urllib.parse.unquote(v) for k, _, v in (kv.partition("=") for kv in query.split("&") if kv)}
        params["name_"], params["loop_ms"] = info
        return "formula", params
    if head.startswith("@formula:"):
        src = BUNDLED_FORMULAS.get(head[len("@formula:"):])
        if src is None:
            return None
        params = {k: urllib.parse.unquote(v) for k, _, v in (kv.partition("=") for kv in query.split("&") if kv)}
        params["src"] = src
        return "formula", params
    if head == "@formula" and "psb=" in query:
        pass
    elif head != "@boot":
        return None
    params: dict[str, str] = {}
    for part in query.split("&") if query else []:
        k, _, v = part.partition("=")
        params[k] = (urllib.parse.unquote_plus if k == "name" else urllib.parse.unquote)(v)
    if head == "@formula":
        info = psb_info(params.get("psb", ""))
        if info is None:
            return None
        params["name_"], params["loop_ms"] = info
    return head[1:], params


PSI_ABI = 4
# A build without Formulas (`--no-formulas`; the firmware without `psi`):
# its own words for a Formula asked of it.
NO_FORMULAS = "Formulas aren’t in this firmware build"


def features(ctx) -> list[str]:
    """`/api/status` and `/api/firmware` `features`: the optional parts the
    firmware compiles in (a default build: formulas and the JIT)."""
    f = ["formulas", "jit"] if getattr(ctx, "formulas", True) else []
    return f + ["connect"] if getattr(ctx, "connect", None) is not None else f


CX_INVISIBLE = re.compile("[\u0000-\u001f\u007f-\u009f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e"
                          "\u200b-\u200f\u2028-\u202e\u2060-\u2064\u2066-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb]")
CX_PAIR_S = 300


def connect_state() -> dict:
    """--connect's Remote control, as a panel that has two controllers."""
    return {"enabled": False, "registered": True, "name": "", "pairing": None, "opened": 0, "since": time.monotonic(),
            "controllers": [
                {"k": "3f9a0c1d2e4b5a67", "label": "Ross's phone", "f": 1, "added": 1763200000, "added_by": None, "last_s": 40},
                {"k": "a1b2c3d4e5f60718", "label": "Kitchen tablet", "f": 0, "added": 1763290000, "added_by": "3f9a0c1d2e4b5a67", "last_s": None}]}


def connect_summary(cx: dict) -> dict:
    now = time.monotonic()
    p = cx["pairing"]
    if p and (now >= p["until"]):
        cx["pairing"] = p = None
    on = cx["enabled"]
    # `/mock/connect?state=…&waiting=…` stands in for the panel's own
    # (`waiting` only with "waiting for memory", as the firmware says it).
    state = (cx.get("state") or "open") if on else "off"
    waiting = cx.get("waiting") if state == "waiting for memory" else None
    return {"enabled": on, "registered": cx["registered"], "state": state, "since_s": int(now - cx["since"]),
            "opened": cx["opened"], "reconnects": 0, "resumed": 0, "handshake_ms": 900 if cx["opened"] else None,
            "refused": False, "too_old": False, "watched": False, "last_error": None, "last_error_s": 0, "waiting": waiting}


def connect_json(cx: dict) -> dict:
    s = connect_summary(cx)
    p = cx["pairing"]
    return {"enabled": s["enabled"], "registered": cx["registered"], "name": cx["name"],
            "controllers": [dict(c) for c in cx["controllers"]],
            "pairing": {"expires_s": max(0, int(p["until"] - time.monotonic())), "qr": p["qr"]} if p else None, **s}


def card_formulas(ctx) -> dict | None:
    """`/api/status` `card_formulas` as the firmware counts it, from the card's /formulas
    (a mock never compiles: a `.psi` whose `.psb` is missing or another ABI's is unprepared,
    as one the panel was short of memory for; an empty `.psb` failed)."""
    rows = ctx.fs.listdir("formulas")
    if rows is None:
        return None
    names = {n.lower(): n for n, d, _ in rows if not d}
    c = {"sources": 0, "current": 0, "prepared": 0, "failed": 0, "short_of_memory": 0, "queued": 0, "write_failed": 0}
    for low, n in names.items():
        if not low.endswith(".psi"):
            continue
        c["sources"] += 1
        psb = names.get(low[:-4] + ".psb")
        p = ctx.fs.read_path(f"formulas/{psb}") if psb else None
        head = p.read_bytes()[:4] if p else b""
        if p and p.stat().st_size == 0:
            c["failed"] += 1
        elif head[:3] == b"PSB" and len(head) == 4 and head[3] == PSI_ABI:
            c["current"] += 1
        else:
            c["short_of_memory"] += 1
    c["unprepared"] = c["short_of_memory"]
    c["retrying"] = False
    c["gifs"] = gif_formula_counts(ctx)
    return c


def psb_info(b64: str) -> tuple[str, int] | None:
    """A compiled Formula's (opendmd_psi::psb) name and loop (ms; 0: it
    never repeats) from its base64url header, or None when it is not one
    this player takes (another ABI included)."""
    import base64
    try:
        b = b64 if isinstance(b64, bytes) else base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))
    except (ValueError, TypeError):
        return None
    if len(b) < 6 or b[:3] != b"PSB" or b[3] != PSI_ABI:
        return None
    n = b[5]
    name = b[6:6 + n].decode("utf-8", "replace")
    at = 6 + n + 2 + 8 + 4
    if len(b) < at + 4:
        return None
    return name, int.from_bytes(b[at:at + 4], "little")


def is_live(path: str) -> bool:
    """A path the player draws itself: a Formula, `@boot`, `@power-on` or `@card:`."""
    return path == VIRTUAL_POWER_ON or path.startswith("@card:") or live_parse(path) is not None


def live_delays(kind: str, params: dict[str, str]) -> list[int]:
    """Frame delays of a drawn path: the start-up show's 10 ms frames, a
    Formula's over its loop."""
    if kind == "boot":
        length = params.get("len", "short")
        return [10] * (BOOT_MS.get(length, BOOT_MS["short"]) // 10)
    if kind == "formula":
        # A formula: its `loop N` seconds of 20 ms frames (fps=100: 10, 25: 40).
        delay = {"100": 10, "25": 40}.get(params.get("fps", ""), 20)
        if "loop_ms" in params:
            secs = (params["loop_ms"] or 8000) / 1000
        else:
            m = re.search(r"(?:^|;|\n)\s*loop\s+([0-9.]+)", params.get("src", ""))
            secs = min(3600.0, max(0.1, float(m.group(1)))) if m else 8.0
        return [delay] * max(1, int(secs * 1000) // delay)
    return [1000]


def virtual_delays(path: str) -> list[int] | None:
    """Frame delays for a virtual "file" (a Follow RePlayOS card): a single
    3000 ms frame for a card (`@card:...`), 35 x 20 ms for the power-on
    effect, a Formula's or the start-up show's per live_delays; None for a
    real path."""
    if path == VIRTUAL_POWER_ON:
        return [20] * 35
    if path.startswith("@card:"):
        return [3000]
    live = live_parse(path)
    if live is not None:
        return live_delays(*live)
    if FORMULA_FILE_RE.match(path):
        return live_delays("formula", {})
    return None


def declared_name(src: str) -> str | None:
    """A formula's `name "…"` line without compiling it (synth::declared_name):
    the declarations at its top, past blank lines, `;` and comments."""
    i, n = 0, len(src)
    while True:
        while i < n:
            if src[i] in " \t\r\n;":
                i += 1
            elif src[i] in "-/" and src[i + 1:i + 2] == src[i]:
                while i < n and src[i] != "\n":
                    i += 1
            else:
                break
        m = re.match(r"[A-Za-z0-9_]*", src[i:])
        word = m.group(0)
        i += len(word)
        if word not in ("psi", "name", "about", "control", "look"):
            return None
        while src[i:i + 1] in (" ", "\t") and i < n:
            i += 1
        if word == "name":
            if src[i:i + 1] != '"':
                return None
            return re.split(r'["\n]', src[i + 1:], maxsplit=1)[0]
        if src[i:i + 1] == "=":
            return None
        quote = False
        while i < n and src[i] != "\n" and (quote or src[i] != ";"):
            quote ^= src[i] == '"'
            i += 1


def virtual_title(path: str) -> str | None:
    """now_playing.title for a virtual path, or None for a real one."""
    if path == VIRTUAL_POWER_ON:
        return "Power on"
    if path.startswith("@card:"):
        return path[len("@card:"):].split("|", 1)[0]
    live = live_parse(path)
    if live is not None:
        if live[0] == "formula" and path.startswith("@formula:") and "src" in live[1]:
            n = "".join(c for c in declared_name(live[1]["src"]) or "" if c.isprintable())[:60]
            return n if n.strip() else stem_title(path[len("@formula:"):].partition("?")[0])
        if live[0] == "formula":
            # synth::title: its `name "…"` line, else `&name=` (an older
            # playlist entry's), 60 characters.
            for n in (live[1].get("name_", ""), live[1].get("name", "")):
                n = "".join(c for c in n or "" if c.isprintable())[:60]
                if n.strip():
                    return n
            return "Formula"
        return "Startup"
    return None


def follow_split_host_port(host: str) -> tuple[str, int]:
    """A Follow RePlayOS host as `host[:port]`, port defaulting to 55356."""
    if ":" in host:
        h, _, p = host.rpartition(":")
        try:
            return h, int(p)
        except ValueError:
            return host, 55356
    return host, 55356


def follow_http_get(host: str, port: int, path: str, token: str | None = None, timeout: float = 3.0):
    """One GET against RePlayOS's tiny API; (status, body bytes). Raises on
    a connection failure or timeout -- callers turn that into "no answer"."""
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        headers = {"X-RePlay-Token": token} if token is not None else {}
        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


class Follow:
    """Follows a real (or mock) RePlayOS box: a background poller, like the
    ticker, that turns `GET get_status` into the `context` fields of
    `/api/status`. Simplified but faithful to opendmd_core's state machine:

    - disabled (follow off, or no host) -> "off": no polling.
    - enabled but never reached / failing -> "unreachable"; leaving
      attract/game/cooldown for it takes 3 failures in a row (a blip should
      not flicker the panel), everything else (off, unreachable itself, a
      fresh enable) goes straight there.
    - reachable and no game loaded -> "attract".
    - reachable and a new game loaded -> "starting": the mock plays its own
      power-on/logo/title-card sequence on "the panel" (see `_run_game`),
      then "game".
    - the loaded game goes away -> "cooldown" for up to 20 s; the same game
      coming back within that window returns to "game" without restarting;
      20 s with nothing loaded -> "attract".
    """

    POLL_OK_S = 2.0
    POLL_BAD_S = 15.0
    TIMEOUT_S = 3.0
    COOLDOWN_S = 20.0
    FAIL_LIMIT = 3

    def __init__(self, ctx: "Context"):
        self.ctx = ctx
        self.lock = threading.Lock()
        self.state = "off"
        self.since = time.monotonic()
        self.fail_count = 0
        self.error: str | None = None
        self.system: str | None = None
        self.platform: str | None = None
        self.console: str | None = None
        self.game: str | None = None
        self.matches: int | None = None
        self.step: str | None = None
        self.seen: float | None = None  # when the box last answered (follow.rs `seen`)
        self._host = None  # the address `seen` is for: a new one has not been seen
        self._loaded_key = None
        self._cooldown_deadline = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    # -- state bookkeeping ------------------------------------------------

    def _set_state(self, state: str, error: str | None = None) -> None:
        with self.lock:
            if state != self.state:
                self.state = state
                self.since = time.monotonic()
            self.error = error

    def _clear_game(self) -> None:
        with self.lock:
            self._loaded_key = None
            self.system = self.platform = self.console = self.game = None
            self.matches = None
            self.step = None

    @staticmethod
    def _is_loaded(body: dict) -> bool:
        view = body.get("view")
        return view == "game_play" or (
            view in ("game_options", "achievements", "leaderboards") and bool(body.get("game_file"))
        )

    # -- the poller ---------------------------------------------------------

    def _run(self) -> None:
        while not self._stop.is_set():
            with self.ctx.lock:
                follow_on = self.ctx.settings["follow"]
                host = self.ctx.settings["follow_host"]
            if not follow_on or not host:
                self._set_state("off")
                self.fail_count = 0
                self._stop.wait(0.5)
                continue
            self._poll_once(host)
            wait_s = self.POLL_BAD_S if self.state == "unreachable" else self.POLL_OK_S
            # A new address or code (or follow turned off) is asked at
            # once, as follow.rs `reconfigure` does (next_poll = now), not
            # after the backoff that the old one earned.
            target = self._target()
            deadline = time.monotonic() + wait_s
            while not self._stop.wait(min(0.1, max(0.0, deadline - time.monotonic()))):
                if time.monotonic() >= deadline or self._target() != target:
                    break

    def _target(self) -> tuple:
        with self.ctx.lock:
            s = self.ctx.settings
            return s["follow"], s["follow_host"], s["follow_code"]

    def _poll_once(self, host: str) -> None:
        if host != self._host:
            self._host, self.seen = host, None
        h, p = follow_split_host_port(host)
        with self.ctx.lock:
            code = self.ctx.settings["follow_code"]
        try:
            status, data = follow_http_get(h, p, "/api/v1/get_status", token=code, timeout=self.TIMEOUT_S)
        except socket.gaierror:  # the name does not resolve (follow.rs PollError::Resolve)
            self._on_fail("name not found")
            return
        except Exception:  # noqa: BLE001 - any connect/timeout/protocol failure is "no answer"
            self._on_fail("no answer")
            return
        if status == 401:
            self._on_fail("401 (wrong code)")
            return
        if status != 200:
            self._on_fail(f"HTTP {status}")
            return
        try:
            body = json.loads(data.decode("utf-8"))
        except Exception:  # noqa: BLE001 - a malformed reply is "bad reply", not a crash
            self._on_fail("bad reply")
            return
        self.fail_count = 0
        self.seen = time.monotonic()
        self._on_status(body)

    def _on_fail(self, error: str) -> None:
        with self.lock:
            self.fail_count += 1
            cur_state, fail_n = self.state, self.fail_count
        if cur_state in ("attract", "game", "cooldown") and fail_n < self.FAIL_LIMIT:
            return
        self._set_state("unreachable", error)
        self._clear_game()

    def _on_status(self, body: dict) -> None:
        loaded = self._is_loaded(body)
        key = (body.get("system"), body.get("game_file")) if loaded else None
        now = time.monotonic()
        with self.lock:
            cur_state, cur_key = self.state, self._loaded_key

        if not loaded:
            if cur_state == "game":
                self._set_state("cooldown")
                with self.lock:
                    self._cooldown_deadline = now + self.COOLDOWN_S
                return
            if cur_state == "cooldown":
                with self.lock:
                    deadline = self._cooldown_deadline
                if now >= deadline:
                    self._set_state("attract")
                    self._clear_game()
                return
            if cur_state != "attract":
                self._set_state("attract")
            return

        # A game is loaded.
        if key == cur_key and cur_state in ("game", "cooldown"):
            if cur_state == "cooldown":
                self._set_state("game")  # back within the window -- no restart
            return
        if cur_state == "starting":
            return  # already on it (starting runs to completion below)
        self._run_game(body, key)

    # -- a new game: the mock's own power-on/logo/title sequence -----------

    def _run_game(self, body: dict, key) -> None:
        system = body.get("system") or ""
        console, platform = console_for(system)
        game_clean = clean_game_name(body.get("game_name") or "")
        with self.lock:
            self.system, self.console, self.platform, self.game = system, console, platform, game_clean
            self._loaded_key = key
        self._set_state("starting")
        player = self.ctx.player
        with self.ctx.lock:
            player.virtual_hold = True
        try:
            steps = (
                ("power_on", 0.7, VIRTUAL_POWER_ON),
                ("logo", 3.0, f"@card:{console}|"),
                ("title", 3.0, f"@card:{game_clean}|{console}"),
            )
            for step_name, dur, vpath in steps:
                with self.ctx.lock:
                    if not self.ctx.settings["follow"]:
                        break
                with self.lock:
                    self.step = step_name
                with self.ctx.lock:
                    player.play_now(vpath)
                self._stop.wait(dur)
        finally:
            with self.ctx.lock:
                player.virtual_hold = False
                player.advance()  # hand the panel back to the normal playlist
        with self.lock:
            self.step = None
        matches = compute_matches(self.ctx, platform, game_clean)
        with self.lock:
            self.matches = matches
        self._set_state("game")

    # -- /api/status ---------------------------------------------------------

    def fields(self) -> dict:
        with self.ctx.lock:
            follow_on = self.ctx.settings["follow"]
            host = self.ctx.settings["follow_host"]
        enabled = bool(follow_on and host)
        with self.lock:
            state = self.state
            since = None if state == "off" else int(time.monotonic() - self.since)
            return {
                "source": "replayos",
                "enabled": enabled,
                "state": state,
                "system": self.system,
                "platform": self.platform,
                "console": self.console,
                "game": self.game,
                "matches": self.matches,
                "since": since,
                "seen": None if self.seen is None else int(time.monotonic() - self.seen),
                "step": self.step if state == "starting" else None,
                "error": self.error if state == "unreachable" else None,
            }


def www_version(www_root: Path):
    """The pack header's version: `make web` writes the same string to
    version.txt. Its first line, trimmed, at most 44 characters (the header's
    field); None if missing or blank."""
    try:
        with open(www_root / "version.txt", "rb") as f:
            text = f.read(128).decode("utf-8", "replace")
    except OSError:
        return None
    line = (text.splitlines() or [""])[0].strip()
    return line[:44] or None


def www_info(www_root: Path, pushed: str | None = None) -> dict:
    """GET /api/www, from the files rather than the pack (see the docs);
    `pushed`, the version of the last pack PUT, replaces version.txt's."""
    pack = www_root.parent / "www.pack"
    entries = sum(1 for p in www_root.rglob("*")
                  if p.is_file() and p.suffix != ".gz" and not p.name.startswith(".")
                  and p.relative_to(www_root).as_posix() != "version.txt")
    version = pushed or www_version(www_root)
    ok = (www_root / "index.html").is_file()
    return {"version": version, "bytes": pack.stat().st_size if pack.is_file() else 0,
            "entries": entries, "ok": ok,
            "error": None if ok else "the www partition holds no web app (erased, or never written)"}


def fnv1a32(b: bytes) -> int:
    h = 0x811C9DC5
    for x in b:
        h = ((h ^ x) * 0x01000193) & 0xFFFFFFFF
    return h


def plays_original(reason: str) -> bool:
    """opendmd_core::gifslim::plays_original: a cache/.failed reason that
    means "no copy on purpose, the GIF plays as it is" (more than 256
    colours) -- done, not failed."""
    return reason.lstrip().lower().startswith("more than 256 colo")


def cache_path(path: str):
    """opendmd_core::layout::cache_path: /gifs/Cat/X.gif ->
    /cache/Cat/<xx>/X.gif (xx: FNV-1a of the file name), None for anything
    else."""
    parts = path.lstrip("/").split("/", 1)
    if len(parts) != 2 or parts[0].lower() != "gifs" or not parts[1].lower().endswith(".gif"):
        return None
    d, _, name = parts[1].rpartition("/")
    if len(name) <= 4:
        return None
    xx = f"{fnv1a32(name.encode()) & 0xFF:02x}"
    return f"/cache/{d}/{xx}/{name}" if d else f"/cache/{xx}/{name}"


def gif_formula(path: str):
    """opendmd_core::layout::gif_formula: a GIF's own Formula,
    /gifs/Cat/X.gif -> /formulas/gifs/Cat/X.psi (its compiled file beside it,
    .psb); None for anything else."""
    parts = path.lstrip("/").split("/", 1)
    if len(parts) != 2 or parts[0].lower() != "gifs" or not parts[1].lower().endswith(".gif"):
        return None
    rest = parts[1]
    if len(rest.rpartition("/")[2]) <= 4 or any(p in ("", ".", "..") for p in rest.split("/")):
        return None
    return f"/formulas/gifs/{rest[:-4]}.psi"


def gif_formula_counts(ctx) -> dict:
    """`card_formulas.gifs`: GIFs' own Formulas under /formulas/gifs (card_formulas.rs
    gif_pass; a mock never compiles: a .psi with this ABI's .psb is current, an empty
    .psb failed, anything else unprepared)."""
    c = {"known": 0, "full": False, "sources": 0, "current": 0, "prepared": 0, "failed": 0, "unprepared": 0}
    todo = ["formulas/gifs"]
    while todo:
        d = todo.pop()
        rows = ctx.fs.listdir(d) or []
        names = {n.lower(): n for n, isdir, _ in rows if not isdir}
        todo += [f"{d}/{n}" for n, isdir, _ in rows if isdir and not n.startswith(".")]
        for low in names:
            if not low.endswith(".psi"):
                continue
            c["sources"] += 1
            c["known"] += 1
            psb = names.get(low[:-4] + ".psb")
            p = ctx.fs.read_path(f"{d}/{psb}") if psb else None
            head = p.read_bytes()[:4] if p else b""
            if p and p.stat().st_size == 0:
                c["failed"] += 1
            elif head[:3] == b"PSB" and len(head) == 4 and head[3] == PSI_ABI:
                c["current"] += 1
            else:
                c["unprepared"] += 1
    return c


def gif_delays(b: bytes) -> list[int]:
    """Each frame's delay in ms, by the player's rules (GifSource: a GIF delay
    of 0, or no Graphic Control Extension, is 100 ms; anything else is floored
    at 20 ms). Walks the blocks without decoding a pixel."""
    if b[:3] != b"GIF" or len(b) < 13:
        return []
    flags = b[10]
    i = 13 + (3 * (2 << (flags & 7)) if flags & 0x80 else 0)
    delays, pending = [], 0

    def skip_blocks(i):
        while i < len(b) and b[i]:
            i += b[i] + 1
        return i + 1

    while i < len(b):
        c = b[i]
        i += 1
        if c == 0x21 and i < len(b):
            label = b[i]
            i += 1
            if label == 0xF9 and i + 3 < len(b) and b[i] >= 4:
                pending = b[i + 2] | (b[i + 3] << 8)
            i = skip_blocks(i)
        elif c == 0x2C and i + 9 <= len(b):
            fl = b[i + 8]
            i += 9 + (3 * (2 << (fl & 7)) if fl & 0x80 else 0)
            i = skip_blocks(i + 1)  # past the LZW minimum code size
            delays.append(100 if pending == 0 else max(pending * 10, 20))
            pending = 0
        else:
            break  # 0x3B trailer, or junk
    return delays


def ota_check(data: bytes, pubs: dict, variant: str = "4mb") -> str:
    """The bundle's version, or ValueError(reason): opendmd_core::ota's
    checks in the firmware's order (the header, its flash layout against
    this player's `variant`, its signature as it arrives, then whether it
    fits, then the image and its app descriptor) and its messages."""
    from nacl.exceptions import BadSignatureError
    if len(data) < OTA_HEADER_LEN:
        raise ValueError(f"truncated: {len(data)} B, the bundle header is {OTA_HEADER_LEN} B")
    if data[:8] not in OTA_LAYOUTS:
        if data[:4] == b"ODFW":  # opendmd_core::ota::OtaError::OtherLayout
            raise ValueError("this update is for another flash layout than this display's: use the DevKit (4 MB) "
                             "update file (opendmd.dev/install has the latest)")
        raise ValueError("not an OpenDMD firmware bundle (bad magic)")
    bundle, table = OTA_LAYOUTS[data[:8]]
    v = data[8:40].rstrip(b"\0")
    try:
        version = v.decode()
    except UnicodeDecodeError:
        version = ""
    if not version or "\0" in version or not version.isprintable():
        raise ValueError("the bundle's version field is malformed")
    if bundle != variant:
        raise ValueError(f"this update is for the {OTA_BOARDS[bundle]} and this display runs the {OTA_BOARDS[variant]} "
                         f"firmware: use the {OTA_BOARDS[variant]} update file")
    have = OTA_CURRENT[variant]
    if table > have:
        raise ValueError(f"this update needs flash layout v{table} and this {OTA_BOARDS[variant]} has layout v{have}: "
                         "reinstall it once over USB from opendmd.dev/install (an update over WiFi cannot change the layout)")
    if table < have:
        raise ValueError(f"this update is for the older flash layout v{table} and this {OTA_BOARDS[variant]} has layout "
                         f"v{have}: use a release made for layout v{have} (opendmd.dev/install has the latest)")
    if not pubs:
        raise ValueError("the firmware's public key is invalid")
    # opendmd_core::ota::verify_header_any: each trusted key in id order,
    # the first that verifies is the signer.
    signed_by = None
    for kid in sorted(pubs):
        try:
            pubs[kid].verify(data[:OTA_SIGNED_LEN], data[OTA_SIGNED_LEN:OTA_HEADER_LEN])
        except BadSignatureError:
            continue
        signed_by = kid
        break
    if signed_by is None:
        raise ValueError("bad signature: not signed by this firmware's key, or the header was changed")
    length = int.from_bytes(data[40:44], "little")
    if length > OTA_FACTORY_BYTES[variant]:
        raise ValueError(f"the image is {length} B, the firmware partition is {OTA_FACTORY_BYTES[variant]} B")
    image = data[OTA_HEADER_LEN:]
    if length != len(image):
        raise ValueError(f"length mismatch: the header says {length} B, the image is {len(image)} B")
    if image[:1] != b"\xE9":
        raise ValueError("not an ESP32 app image (the first byte is not 0xE9)")
    if hashlib.sha256(image).digest() != data[44:76]:
        raise ValueError("SHA-256 mismatch: the image is damaged")
    # opendmd_core::ota::check_app_desc: the descriptor's magic word at 0x20,
    # its version at 0x30 ending in " <variant>".
    desc = (image[0x30:0x50].split(b"\0", 1)[0].decode("utf-8", "replace")
            if len(image) >= 0x50 and int.from_bytes(image[0x20:0x24], "little") == 0xABCD5432 else None)
    if desc is None or not desc.endswith(" " + bundle) or len(desc) <= len(bundle) + 1:
        raise ValueError(f"the image inside is not an OpenDMD {bundle} build "
                         f"(its app descriptor says '{desc if desc is not None else 'nothing: no app descriptor'}')")
    # opendmd_core::ota::check_key_id: the key trailer (none: key 0) names
    # the key that verified.
    tail = image[-16:]
    named = tail[8] if len(tail) == 16 and tail[:8] == b"ODFWKEY1" and tail[9:] == b"\0" * 7 else 0
    if named != signed_by:
        raise ValueError(f"the image names signing key {named}, but key {signed_by} signed it")
    return version


def www_signature_check(data: bytes, pubs: dict) -> None:
    """opendmd_core::ota::www (docs/www-pack.md "Signature"): ValueError(reason)
    unless the pack is signed by the key in `pubs` (id -> VerifyKey) its
    trailer names."""
    from nacl.exceptions import BadSignatureError
    if not data[19] & 1:
        raise ValueError("not signed: this display takes only a release's web app pack (signed)")
    t = data[-72:]
    if len(data) < 64 + 72 or t[:4] != b"ODWS" or t[5:8] != b"\0\0\0":
        raise ValueError("not signed: this display takes only a release's web app pack (signed)")
    if not pubs:
        raise ValueError("the firmware's public key is invalid")
    if t[4] not in pubs:
        raise ValueError(f"signed with key {t[4]}, which this display does not know")
    body = bytearray(data[:-72])
    body[12:16] = b"\0" * 4
    msg = b"ODWPSIG1" + bytes([t[4]]) + hashlib.sha256(bytes(body)).digest()
    try:
        pubs[t[4]].verify(msg, t[8:])
    except BadSignatureError:
        raise ValueError("bad signature: not signed by this firmware's key, or the header was changed") from None


def host_port(s: str) -> str:
    """`Origin`/`Host` -> host[:port], lowercased, scheme and `:80` dropped."""
    s = s.strip().lower()
    s = s.split("://", 1)[1] if "://" in s else s
    s = s.split("/", 1)[0]
    return s[:-3] if s.endswith(":80") else s


def enoent(path: str) -> str:
    """Rust's io::Error Display for ENOENT, which the firmware's error
    messages embed verbatim."""
    return f"{path}: No such file or directory (os error 2)"


# --------------------------------------------------------------------------
# Per-GIF overrides ('.meta' files): opendmd_core::overrides, ported
# --------------------------------------------------------------------------

def parse_decimal(s: str) -> float | None:
    """Port of overrides::parse_decimal: a non-negative decimal, ASCII
    digits only, at most 6 int digits and 3 fraction digits, no exponent, no
    sign. `""`/"." are refused (both parts empty)."""
    int_part, sep, frac_part = s.partition(".")
    if not sep:
        frac_part = ""
    if int_part == "" and frac_part == "":
        return None
    if len(int_part) > 6 or len(frac_part) > 3:
        return None
    digits = "0123456789"
    if any(c not in digits for c in int_part) or any(c not in digits for c in frac_part):
        return None

    def to_int(t: str) -> int:
        n = 0
        for c in t:
            n = n * 10 + (ord(c) - 48)
        return n

    milli = to_int(int_part) * 1000 + to_int(frac_part) * (10 ** (3 - len(frac_part)))
    return milli / 1000.0


def num_json(v: float):
    """A decimal value the way overrides::format_decimal/push_decimal would
    print it, as a JSON number: `3` (int) when it is whole, else rounded to
    3 places (`0.5`, `1.25`)."""
    milli = int(max(float(v), 0.0) * 1000.0 + 0.5)
    if milli % 1000 == 0:
        return milli // 1000
    return milli / 1000.0


def apply_override_field(ov: dict, field: str) -> bool:
    """Port of overrides::Override::apply_field. `ov` gains a key only for a
    field it understands and accepts; returns whether it did."""
    key, _, val = field.partition("=")
    if "=" not in field:
        key, val = field.strip(), None
    else:
        key, val = key.strip(), val.strip()
    if key == "w" and val is not None:
        w = parse_decimal(val)
        if w is not None and 0.0 <= w <= 1000.0:
            ov["w"] = w
            return True
        return False
    if key == "dwell" and val is not None:
        if val and val[-1] in "xX":
            k = parse_decimal(val[:-1])
            if k is not None and 0.0 < k <= 100.0:
                ov["dwell_x"] = k
                ov.pop("dwell", None)
                return True
            return False
        if val.isdigit():
            secs = int(val)
            if 1 <= secs <= 86_400:
                ov["dwell"] = secs
                ov.pop("dwell_x", None)
                return True
        return False
    if key == "loops" and val is not None:
        if val.isdigit():
            n = int(val)
            if 1 <= n <= 1000:
                ov["loops"] = n
                return True
        return False
    return False


def parse_meta_line(raw: str):
    """Port of overrides::parse_line: `None` for a blank line, a comment, or
    one whose fields carried nothing valid; else `(path, override_dict)`."""
    line = raw
    if line.startswith("﻿"):
        line = line[1:]
    line = line.rstrip("\n\r \t")
    if not line or line.startswith("#"):
        return None
    parts = line.split("\t")
    path = parts[0].rstrip()
    if not path:
        return None
    ov: dict = {}
    for field in parts[1:]:
        if field.strip():
            apply_override_field(ov, field)
    return (path, ov) if ov else None


def parse_meta_text(text: str) -> dict[str, dict]:
    """Port of overrides::parse_meta: path (exact text) -> override dict, in
    first-seen order; a later line for the same path replaces the whole
    override."""
    out: dict[str, dict] = {}
    for raw in text.split("\n"):
        parsed = parse_meta_line(raw)
        if parsed is not None:
            path, ov = parsed
            out[path] = ov
    return out


def parse_meta_text_for(fs: "CardFS", manifest_rel: str) -> dict[str, dict]:
    """The overrides beside `manifest_rel` (its `.meta`), parsed; `{}` if
    there is none."""
    meta_rel = meta_path_for(manifest_rel)
    p = fs.read_path(meta_rel)
    if p is None:
        return {}
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    return parse_meta_text(text)


# --------------------------------------------------------------------------
# The schedule: opendmd_core::schedule, ported
# --------------------------------------------------------------------------

def parse_hhmm(s) -> int | None:
    """Port of schedule::parse_hhmm: 'HH:MM' (00:00..23:59) to minutes since
    midnight; '24:00' is accepted as midnight (0)."""
    if not isinstance(s, str) or ":" not in s:
        return None
    h_str, _, m_str = s.strip().partition(":")
    if h_str == "" or len(h_str) > 2 or len(m_str) != 2:
        return None
    if not h_str.isdigit() or not m_str.isdigit():
        return None
    h, m = int(h_str), int(m_str)
    if h == 24 and m == 0:
        return 0
    if 0 <= h <= 23 and 0 <= m <= 59:
        return h * 60 + m
    return None


def format_hhmm(minute: int) -> str:
    m = minute % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def days_mask(days) -> int | None:
    """Port of schedule::days_mask: ISO weekdays (1=Mon..7=Sun) to a bitmask;
    empty is every day; None if any value is out of range."""
    if not days:
        return 0x7F
    mask = 0
    for d in days:
        if not isinstance(d, int) or isinstance(d, bool) or not (1 <= d <= 7):
            return None
        mask |= 1 << (d - 1)
    return mask


def sun_altitude(unix: float, lat: float, lon: float) -> float:
    """The sun's altitude in degrees (opendmd_core::sky::sun, in floats:
    the almanac's low-precision position)."""
    n = (unix - 946_728_000) / 86_400.0
    r = math.radians
    lam = r(280.460 + 0.985_647_4 * n + 1.915 * math.sin(r(357.528 + 0.985_600_3 * n))
            + 0.020 * math.sin(2 * r(357.528 + 0.985_600_3 * n)))
    eps = r(23.439)
    dec = math.asin(math.sin(eps) * math.sin(lam))
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    h = r(280.460_618_37 + 360.985_647_366_29 * n) + r(lon) - ra
    return math.degrees(math.asin(math.sin(r(lat)) * math.sin(dec) + math.cos(r(lat)) * math.cos(dec) * math.cos(h)))


def sun_night(unix: float, lat: float, lon: float, offset: int) -> bool:
    """Port of schedule::sun_night: the sun below -0.833 degrees `offset`
    minutes before and after (both for offset >= 0, either below 0)."""
    a = sun_altitude(unix - offset * 60, lat, lon) < -0.833
    b = sun_altitude(unix + offset * 60, lat, lon) < -0.833
    return (a and b) if offset >= 0 else (a or b)


def sun_night_end(unix: float, lat: float, lon: float, offset: int) -> float | None:
    """Port of schedule::sun_night_end: the first minute it is off, within
    26 hours, else None (a polar night)."""
    hi = next((unix + k * 1800 for k in range(1, 53) if not sun_night(unix + k * 1800, lat, lon, offset)), None)
    if hi is None:
        return None
    lo = max(unix, hi - 1800)
    while hi - lo > 60:
        mid = lo + (hi - lo) // 2
        lo, hi = (mid, hi) if sun_night(mid, lat, lon, offset) else (lo, mid)
    return hi - hi % 60


def parse_month_day(s) -> int | None:
    """Port of schedule::parse_month_day: 'MM-DD' to month * 32 + day
    (29 February is a day)."""
    if not isinstance(s, str) or len(s) != 5 or s[2] != "-" or not (s[:2].isdigit() and s[3:].isdigit()):
        return None
    m, d = int(s[:2]), int(s[3:])
    days = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return m * 32 + d if 1 <= m <= 12 and 1 <= d <= days[m - 1] else None


def yesterday_md(md: int) -> int:
    """Port of schedule's `yesterday` (the day before 1 March is 29 February)."""
    m, d = divmod(md, 32)
    if d > 1:
        return md - 1
    m = 12 if m <= 1 else m - 1
    return m * 32 + [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]


def in_dates(dates, md: int) -> bool:
    """Port of schedule's `in_dates`: inclusive, wrapping over New Year; None is every day."""
    if dates is None:
        return True
    a, b = dates
    return a <= md <= b if a <= b else md >= a or md <= b


def window_contains(frm: int, to: int, mask: int, weekday: int, minute: int, dates=None, md: int = 0) -> bool:
    """Port of schedule::Window::contains (`dates` as (from, to) month * 32 + day, `md` today's)."""
    def on(day: int, date: int) -> bool:
        return bool(mask & (1 << (day - 1))) and in_dates(dates, date)

    yesterday = 7 if weekday == 1 else weekday - 1
    if frm == to:
        return on(weekday, md)
    if frm < to:
        return on(weekday, md) and frm <= minute < to
    return (on(weekday, md) and minute >= frm) or (on(yesterday, yesterday_md(md)) and minute < to)


# --------------------------------------------------------------------------
# CardFS: the overlay filesystem
# --------------------------------------------------------------------------

class CardFS:
    """Read-through-overlay, copy-on-write filesystem over a card copy.

    All paths in this API are root-relative POSIX paths with no leading
    slash ("" means the root itself), already validated by `card_path`.
    """

    def __init__(self, root_dir: Path, overlay_dir: Path | None):
        self.root_dir = root_dir
        self.overlay_dir = overlay_dir
        self.tombstones: set[str] = set()
        self.lock = threading.RLock()

    def _write_base(self) -> Path:
        return self.overlay_dir if self.overlay_dir is not None else self.root_dir

    def read_path(self, rel: str) -> Path | None:
        """The filesystem path to read `rel` from (overlay wins), or None."""
        with self.lock:
            if rel in self.tombstones:
                return None
            if self.overlay_dir is not None:
                p = self.overlay_dir / rel if rel else self.overlay_dir
                if p.is_file():
                    return p
            p = self.root_dir / rel if rel else self.root_dir
            return p if p.is_file() else None

    def read_lines(self, rel: str):
        p = self.read_path(rel)
        if p is None:
            return None
        try:
            return p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return None

    def is_dir(self, rel: str) -> bool:
        with self.lock:
            if rel in self.tombstones:
                return False
            if self.overlay_dir is not None:
                p = self.overlay_dir / rel if rel else self.overlay_dir
                if p.is_dir():
                    return True
            p = self.root_dir / rel if rel else self.root_dir
            return p.is_dir()

    def listdir(self, rel_dir: str):
        """Merged (name, is_dir, size_or_None) tuples, or None if the
        directory exists in neither layer."""
        with self.lock:
            bases = [self.root_dir]
            if self.overlay_dir is not None:
                bases.append(self.overlay_dir)
            found_any = False
            order: list[str] = []
            merged: dict[str, tuple[bool, int | None]] = {}
            for base in bases:
                d = base / rel_dir if rel_dir else base
                if not d.is_dir():
                    continue
                found_any = True
                for entry in os.scandir(d):
                    full_rel = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
                    if full_rel in self.tombstones:
                        continue
                    is_dir = entry.is_dir(follow_symlinks=False)
                    size = None
                    if not is_dir:
                        try:
                            size = entry.stat().st_size
                        except OSError:
                            size = None
                    if entry.name not in merged:
                        order.append(entry.name)
                    merged[entry.name] = (is_dir, size)
            if not found_any:
                return None
            return [(name, merged[name][0], merged[name][1]) for name in order]

    def write_bytes(self, rel: str, data: bytes) -> int:
        with self.lock:
            base = self._write_base()
            dest = base / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".part")
            tmp.write_bytes(data)
            os.replace(tmp, dest)
            self.tombstones.discard(rel)
            # A directory tombstoned when it was emptied comes back with it.
            parts = rel.split("/")
            for i in range(1, len(parts)):
                self.tombstones.discard("/".join(parts[:i]))
            return len(data)

    def cache_files(self) -> list[str]:
        """Card paths of every `.gif` under cache/ in either layer,
        tombstones dropped: the prepared copies."""
        with self.lock:
            found: dict[str, str] = {}
            for base in (self.root_dir, self.overlay_dir):
                if base is None or not (base / CACHE_DIR).is_dir():
                    continue
                for d, _, names in os.walk(base / CACHE_DIR):
                    for n in names:
                        if not n.lower().endswith(".gif"):
                            continue
                        rel = (Path(d) / n).relative_to(base).as_posix()
                        if rel not in self.tombstones:
                            found[rel.lower()] = "/" + rel
            return list(found.values())

    def delete_tree(self, rel: str) -> int:
        """Delete the directory `rel` and everything under it, in both
        layers (root files tombstoned). Returns the files removed."""
        with self.lock:
            files: set[str] = set()
            dirs: set[str] = {rel}
            for base in (self.root_dir, self.overlay_dir):
                if base is None or not (base / rel).is_dir():
                    continue
                for d, dn, names in os.walk(base / rel):
                    drel = Path(d).relative_to(base).as_posix()
                    if drel in self.tombstones:
                        dn[:] = []
                        continue
                    dirs.update(f"{drel}/{x}" for x in dn)
                    files.update(f"{drel}/{n}" for n in names if f"{drel}/{n}" not in self.tombstones)
            if self.overlay_dir is not None and (self.overlay_dir / rel).is_dir():
                shutil.rmtree(self.overlay_dir / rel)
            if self.overlay_dir is None:
                shutil.rmtree(self.root_dir / rel, ignore_errors=True)
            else:
                for r in files | dirs:
                    if (self.root_dir / r).exists():
                        self.tombstones.add(r)
            return len(files)

    def delete(self, rel: str) -> bool:
        """Delete `rel`. Returns True if something was there to delete."""
        with self.lock:
            existed = False
            if self.overlay_dir is not None:
                op = self.overlay_dir / rel
                if op.is_file():
                    op.unlink()
                    existed = True
                rp = self.root_dir / rel
                if rp.exists() and rel not in self.tombstones:
                    self.tombstones.add(rel)
                    existed = True
            else:
                rp = self.root_dir / rel
                if rp.is_file():
                    rp.unlink()
                    existed = True
            return existed


# --------------------------------------------------------------------------
# The now-playing simulation
# --------------------------------------------------------------------------

class Player:
    def __init__(self, ctx: "Context"):
        self.ctx = ctx
        self.boot_time = time.monotonic()
        self.ordinal = 0
        self.sent = None  # as the firmware: no start sent since boot
        self.gifs_started = 0
        self.over: tuple[str, int] | None = None  # the editor's formula over the GIF, its ordinal
        self.sent: int | None = None  # the ordinal the last play without `live` put on screen
        self.paused = False        # the manual toggle (POST /api/pause)
        self.scheduled_off = False  # night mode "off" (Schedule.evaluate)
        self.virtual_hold = False  # Follow RePlayOS's power-on/logo/title sequence in progress
        self.playlist: list[str] = []
        self.order: list[int] = []
        self.pos = -1
        self.last_advance = 0.0
        self.deadline_misses = 0
        self.worst_lateness_ms = 0
        # As the firmware counts them (opendmd-core frametime): every late
        # frame by cause and lateness; the headline only from 5 ms, steady
        # or at a GIF change.
        self.miss_cause = dict.fromkeys(["open", "read", "decode", "transition", "blit", "log", "other", "wake", "settings"], 0)
        self.miss_late = dict.fromkeys(["<5", "<20", "<50", "<100", "<250", "<500", ">=500"], 0)
        self.miss_steady = self.miss_switch = self.worst_steady_ms = 0
        self.manifest = MANIFEST_REL
        self.manifest_last_set: str | None = None
        self.index_state = "building"
        self.played: str | None = None  # an off-playlist POST /api/play
        # A GIF or Formula played by hand, kept until something else plays
        # (opendmd_core::hand_picked): the ordinal of its start and 0.
        self.kept: tuple[int, int] | None = None
        # The sent Formula's start and its bytes' CRC-32 (`now_playing.sent`).
        self.sent_id: tuple[int, int] | None = None
        self.overrides_count = 0
        # The file's own clock: its position is (now or frozen_at) - file_t0,
        # advanced through the real frame delays (see position()). Frozen by
        # a manual pause or by night mode "off" -- either shifts the clocks
        # by however long it lasted, exactly once, on the way out.
        self.file_t0 = time.monotonic()
        self.frozen_at = 0.0
        self.delays: dict[str, list[int]] = {}
        # Recently played (opendmd_core::history): distinct paths, newest
        # first; `recent_at` is the one on screen after Previous,
        # `recent_pending` the entry Previous asked for (-1: none).
        self.recent: list[str] = []
        self.recent_at = 0
        self.recent_pending = -1
        self.rebuild_playlist()

    def _frozen(self) -> bool:
        return self.paused or self.scheduled_off

    def _apply_freeze(self, was_frozen: bool, now_frozen: bool) -> None:
        now = time.monotonic()
        if now_frozen and not was_frozen:
            self.frozen_at = now
        elif was_frozen and not now_frozen:
            shift = now - self.frozen_at
            self.file_t0 += shift
            self.last_advance += shift

    def resolve(self, set_: str) -> str:
        """Settings::manifest_path, root-relative."""
        if not set_:
            return MANIFEST_REL
        if set_.startswith("filelist."):
            return set_
        return f"{SETS_DIR}/{set_}.txt"

    def manifest_rel(self) -> str:
        """The manifest in play, as resolved at the last rebuild."""
        return self.manifest

    def effective_set(self) -> str:
        """The `set` actually playing: a schedule rule's, if one is in
        force, overlaid on the saved config value."""
        rule_set = self.ctx.schedule.rule_set
        return rule_set if rule_set is not None else self.ctx.settings["set"]

    def rebuild_playlist(self):
        self.manifest_last_set = self.effective_set()
        rel = self.manifest = self.resolve(self.manifest_last_set)
        lines = self.ctx.fs.read_lines(rel)
        self.index_state = "ready" if lines is not None else "unavailable"
        base: list[str] = []
        if lines is not None:
            platforms = platform_list(self.ctx.settings["platforms"])
            for raw in lines:
                line = raw.strip()
                if not line:
                    continue
                if line.startswith("@fx:"):
                    print(f'playlist: skipping "{line[:48]}…": the built-in effects are gone (Formulas replace them)',
                          file=sys.stderr, flush=True)
                    continue
                if is_retired_live(line):
                    print(f'playlist: skipping "{line[:48]}…": the clock and scrolling text are gone (a Formula draws a clock)',
                          file=sys.stderr, flush=True)
                    continue
                # A build without Formulas skips a playlist's Formula lines.
                if not getattr(self.ctx, "formulas", True) and is_formula_ref(line):
                    continue
                if platforms and not matches_platforms(line, platforms):
                    continue
                base.append(line)
        # Per-GIF overrides for this playlist, resolved case-insensitively
        # against its entries (opendmd_core::overrides::OverrideSet).
        meta_map = parse_meta_text_for(self.ctx.fs, rel)
        ci: dict[str, dict] = {}
        for path, ov in meta_map.items():
            ci[path.lower()] = ov  # later line (in file order) wins
        self.overrides_count = sum(1 for b in base if b.lower() in ci)
        self.playlist = base
        n = len(base)
        self.order = list(range(n))
        if self.ctx.settings["shuffle"] and n > 1:
            random.Random(1234).shuffle(self.order)
        self.pos = -1
        self.ctx.cache.invalidate()
        # A rebuilt engine starts playing immediately, not after a further
        # dwell -- mirror that so a set/platform/manifest change shows a
        # now_playing entry right away instead of an empty one for up to
        # --dwell seconds.
        self.advance()

    def over_on(self) -> bool:
        """The editor's formula is drawn over the file on screen (it goes
        once the playlist moves on: another ordinal)."""
        if self.over is not None and self.over[1] != self.ordinal:
            self.over = None
        return self.over is not None

    def formula_look(self, setting: str, fs=None):
        """Status `formula_look`: what is drawn over the picture (the editor's
        over the file on screen, else the GIF on screen's own Formula when its
        compiled file is this ABI's, else the setting's)."""
        own = None
        cur = self.current() or ""
        f = gif_formula(cur) if fs is not None else None
        if f:
            p = fs.read_path(f[1:-4] + ".psb")
            head = p.read_bytes()[:4] if p else b""
            own = head[:3] == b"PSB" and len(head) == 4 and head[3] == PSI_ABI
        source = "over_gif" if self.over_on() else "gif" if own else "setting" if setting else None
        if source is None:
            return None
        return {"source": source, "held": 20480, "low": 30000, "yielded": None, "back_in_s": 0, "frame_us": 0, "frame_ms": 0}

    def retunes(self, live: bool) -> bool:
        """Engine::retune: a formula sent now goes in place, over the
        formula on screen; a live edit only over the one the last play
        without `live` put there (Engine::note_sent)."""
        return (self.current() or "").startswith("@formula") and (not live or self.sent == self.ordinal)

    def retune(self, path: str):
        """Engine::retune: a formula over the formula on screen, in place
        (the same ordinal, a fresh dwell, kept until something else plays)."""
        self.played = path
        self.last_advance = time.monotonic()
        self.keep(path)
        self.note_sent_bytes(path)

    def play_now(self, path: str):
        self.played = path
        self.ordinal += 1
        self.gifs_started += 1
        self.last_advance = self.file_t0 = time.monotonic()
        self.started(path)
        self.keep(path)
        self.note_sent_bytes(path)

    def note_sent_bytes(self, path: str):
        """main.rs PlayNow: which bytes the start of the sent one plays (a
        live edit: the same start, the edit's)."""
        if path.partition("?")[0] == SENT:
            self.sent_id = (self.ordinal, SENT_CRC[0])

    def identity(self, cur: str) -> dict:
        """Status `now_playing.seed` (a Formula on screen: the seed its start
        opened with, Q16.16 0..1; here one per start) and `sent` (the sent
        one on screen: its bytes' CRC-32)."""
        out = {}
        if cur and is_formula_ref(cur):
            out["seed"] = zlib.crc32(b"seed %d" % self.ordinal) & 0xFFFF
        if cur and cur.partition("?")[0] == SENT and self.sent_id and self.sent_id[0] == self.ordinal:
            out["sent"] = self.sent_id[1]
        return out

    def keep(self, path: str):
        """main.rs PlayNow: what is played by hand stays until something else plays."""
        self.kept = (self.ordinal, 0)

    def kept_s(self) -> int | None:
        """Status `now_playing.kept_s` while the kept start is on screen."""
        return self.kept[1] if self.kept and self.kept[0] == self.ordinal else None

    def started(self, path: str):
        """History::started: the panel started `path`."""
        stored = recent_stored(path)
        if stored is None:
            return
        pending, self.recent_pending = self.recent_pending, -1
        if 0 <= pending < len(self.recent) and self.recent[pending] == path:
            self.recent_at = pending
            return
        if self.recent_at:
            self.recent.insert(0, self.recent.pop(self.recent_at))
            self.recent_at = 0
        if path in self.recent:
            self.recent.remove(path)
        self.recent.insert(0, path)
        while len(self.recent) > RECENT_LEN or sum(len(recent_stored(p)) + 1 for p in self.recent) > RECENT_BYTES:
            self.recent.pop()

    def back(self) -> str | None:
        """History::back: the entry one older than the one on screen."""
        target = (self.recent_pending if self.recent_pending >= 0 else self.recent_at) + 1
        if target >= len(self.recent):
            return None
        self.recent_pending = target
        return self.recent[target]

    def advance(self):
        self.played = None
        SENT_PSB[0] = None  # main.rs: the sent Formula goes once the panel moves on
        if not self.playlist:
            self.pos = -1
            self.last_advance = time.monotonic()
            return
        # As the engine does when a file will not open: on to the next. A
        # card copy can list a GIF it does not hold, and the Now preview's
        # GET of it would be a 404.
        for _ in range(len(self.order)):
            self.pos = (self.pos + 1) % len(self.order)
            path = self.playlist[self.order[self.pos]]
            if not path.startswith("/") or self.ctx.fs.read_path(path.lstrip("/")) is not None:
                break
        self.ordinal += 1
        self.gifs_started += 1
        self.last_advance = self.file_t0 = time.monotonic()
        self.started(self.current())
        # A real panel: ~1 file start in 10 has its first frame a few ms
        # late (the open); steady play almost never misses, and then by 1 ms.
        if random.random() < 0.1:
            self.record_miss("open", random.randint(0, 7), steady=False)
        if random.random() < 0.02:
            self.record_miss("read", 1, steady=True)

    def record_miss(self, cause: str, late_ms: int, steady: bool):
        self.deadline_misses += 1
        self.worst_lateness_ms = max(self.worst_lateness_ms, late_ms)
        self.miss_cause[cause] += 1
        edges = [5, 20, 50, 100, 250, 500]
        self.miss_late[list(self.miss_late)[sum(late_ms >= e for e in edges)]] += 1
        if steady:
            self.worst_steady_ms = max(self.worst_steady_ms, late_ms)
            self.miss_steady += late_ms >= 5
        else:
            self.miss_switch += late_ms >= 5

    def misses_json(self) -> dict:
        return {"steady": self.miss_steady, "switch": self.miss_switch, "threshold_ms": 5, "window_ms": 500,
                "worst_steady_ms": self.worst_steady_ms, "by_cause": dict(self.miss_cause), "late_ms": dict(self.miss_late)}

    def set_paused(self, paused: bool):
        """As the engine does: a pause freezes the file's position, and
        resuming shifts its clocks (and the dwell's) by however long it
        lasted."""
        was = self._frozen()
        self.paused = paused
        self._apply_freeze(was, self._frozen())

    def set_scheduled_off(self, off: bool):
        """Night mode "off": the simulated player pauses (a separate reason
        from the manual toggle, so either can come and go independently)."""
        if off == self.scheduled_off:
            return
        was = self._frozen()
        self.scheduled_off = off
        self._apply_freeze(was, self._frozen())

    def frame_delays(self, path: str) -> list[int]:
        """The frame delays of what the device would play for `path`: its
        prepared copy if there is one, else the file. Cached per path."""
        if path not in self.delays:
            vd = virtual_delays(path)
            if vd is not None:
                self.delays[path] = vd
                return vd
            out = []
            for cand in (cache_path(path), path):
                rel = card_path(cand) if cand else None
                f = self.ctx.fs.read_path(rel) if rel else None
                if f is None:
                    continue
                b = f.read_bytes()
                out = gif_delays(b)
                if out:
                    break
            self.delays[path] = out
        return self.delays[path]

    def position(self):
        """(elapsed_ms, frame): the file's position in its own timeline and
        the 1-based number of the frame that covers it, loops included — an
        ideal device, never late."""
        cur = self.current()
        delays = self.frame_delays(cur) if cur else []
        loop = sum(delays)
        if not loop:
            return 0, 0
        at = self.frozen_at if self._frozen() else time.monotonic()
        ms = int((at - self.file_t0) * 1000 * self.ctx.pos_rate)
        loops, rem = divmod(ms, loop)
        idx = 0
        while idx < len(delays) and rem >= delays[idx]:
            rem -= delays[idx]
            idx += 1
        return ms, loops * len(delays) + idx + 1

    def tick(self):
        if self._frozen() or not self.playlist or self.virtual_hold:
            return
        kept = self.kept_s()
        dwell = self.ctx.dwell if kept is None else kept or float("inf")
        if time.monotonic() - self.last_advance >= dwell:
            self.advance()

    def peek_next(self):
        """`now_playing.next` (Engine::ahead_path): the entry after
        this one in the order, skipping files the card lacks as advance()
        does; None when nothing is picked ahead -- an off-playlist play, a
        Formula on the panel, or a playlist of one."""
        cur = self.current()
        if self.played or not cur or len(self.order) < 2 or cur.startswith("@") or FORMULA_FILE_RE.match(cur):
            return None
        for k in range(1, len(self.order)):
            path = self.playlist[self.order[(self.pos + k) % len(self.order)]]
            if not path.startswith("/") or self.ctx.fs.read_path(path.lstrip("/")) is not None:
                return path
        return None

    def current(self):
        if self.played:
            return self.played
        if not self.playlist or self.pos < 0:
            return None
        return self.playlist[self.order[self.pos]]

    def reset_boot(self):
        self.boot_time = time.monotonic()
        # (A restart ends every connection: the event streams too.)
        self.ctx.events_gen += 1
        self.recent, self.recent_at, self.recent_pending = [], 0, -1
        self.ordinal = 0
        self.gifs_started = 0
        self.pos = -1
        self.last_advance = 0.0
        self.advance()


RECENT_LEN, RECENT_BYTES, RECENT_MAX_ENTRY = 16, 640, 200


def recent_stored(path: str) -> str | None:
    """opendmd_core::history's stored form of a path (/gifs/X.gif -> X), or
    None if it is not recorded (Follow's power-on and cards, a relative path,
    an entry over 200 B)."""
    if not path or "\n" in path or path == "@power-on" or path.startswith("@card:") or path.partition("?")[0] == SENT:
        return None
    s = path
    if path.startswith("/gifs/") and path.endswith(".gif") and len(path) > 10 and path[6] not in "/@":
        s = path[6:-4]
    elif path[0] not in "/@":
        return None
    return s if len(s) <= RECENT_MAX_ENTRY else None


def heap_numbers(player: Player):
    t = time.monotonic() - player.boot_time
    free = 57000 + int(1200 * math.sin(t / 4.0)) + random.randint(-150, 150)
    floor = 50000 + int(400 * math.sin(t / 7.0 + 1.0))
    idf_min = 45000
    return max(free, 1000), max(floor, 1000), idf_min


# --------------------------------------------------------------------------
# The schedule: time/night mode simulation (opendmd_core::schedule, sched.rs)
# --------------------------------------------------------------------------

class Schedule:
    """Rules + night mode, evaluated against the mock's own clock.

    `doc` is the stored schedule exactly as PUT it (or `None` for "no
    schedule", read back as the empty form) -- what GET /api/schedule
    returns verbatim. `evaluate()` (called on every status read, from the
    ticker, and right after a PUT/wake/tz change) turns it into `mode`,
    `mode_until`, `rule_idx`/`rule_set`/`until` and, through
    `Player.effective_set`/`Player.set_scheduled_off`, the playlist actually
    playing and whether it is paused for the night.
    """

    EMPTY = {"rules": [], "night": None}

    def __init__(self, ctx: "Context"):
        self.ctx = ctx
        self.doc: dict | None = None
        self.wake_until_mono: float | None = None
        self.mode = "normal"
        self.mode_until: str | None = None
        self.rule_idx: int | None = None
        self.rule_set: str | None = None
        self.until: str | None = None
        self._norm_rules: list = []
        self._norm_night: dict | None = None
        # Night by the sun: ((lat, lon, offset), good until, its end).
        self._sun_end: tuple | None = None

    def get_doc(self) -> dict:
        return self.doc if self.doc is not None else dict(self.EMPTY)

    def local_now(self):
        """Host local time via zoneinfo of the configured tz_name, or plain
        host local time if it is not a known zone."""
        tz_name = self.ctx.settings.get("tz_name") or "UTC"
        try:
            from zoneinfo import ZoneInfo
            return datetime.datetime.now(ZoneInfo(tz_name))
        except Exception:
            return datetime.datetime.now()

    # -- validation + storage ------------------------------------------

    def _validate(self, body):
        """Returns None (and leaves `self.doc` untouched -- the caller
        stores it) on success, or (status, error-body-or-message)."""
        if not isinstance(body, dict):
            return (400, "invalid JSON: expected a JSON object")
        rules_in = body.get("rules", [])
        if rules_in is None:
            rules_in = []
        if not isinstance(rules_in, list):
            return (400, "invalid JSON: 'rules' must be an array")
        if len(rules_in) > 16:
            return (400, f"at most 16 rules (got {len(rules_in)})")
        norm_rules = []
        for i, r in enumerate(rules_in):
            what = f"rule {i + 1}"
            if not isinstance(r, dict):
                return (400, f"{what}: must be an object")
            mask = days_mask(r.get("days") or [])
            if mask is None:
                return (400, f"{what}: days are 1 (Mon) to 7 (Sun)")
            frm = parse_hhmm(r.get("from"))
            if frm is None:
                return (400, f"{what}: from '{r.get('from')}' is not HH:MM")
            to = parse_hhmm(r.get("to"))
            if to is None:
                return (400, f"{what}: to '{r.get('to')}' is not HH:MM")
            set_name = r.get("set")
            if set_name is not None:
                if (not isinstance(set_name, str) or any(c in set_name for c in "/\\\0")
                        or ".." in set_name or set_name.lower() == OBSOLETE_SET.lower()):
                    return (400, f"{what}: '{set_name}' is not a playlist name")
            dates = r.get("dates")
            if dates is not None and not (isinstance(dates, list) and len(dates) == 2
                                          and all(parse_month_day(x) is not None for x in dates)):
                return (400, f'{what}: dates are MM-DD ("10-31")')
            brightness = r.get("brightness")
            if brightness is not None and (
                not isinstance(brightness, int) or isinstance(brightness, bool) or not (0 <= brightness <= 255)
            ):
                return (400, f"{what}: brightness must be 0..255")
            norm_rules.append({"days": mask, "from_min": frm, "to_min": to, "set": set_name, "raw": r})

        night_in = body.get("night")
        night_norm = None
        if night_in is not None:
            if not isinstance(night_in, dict):
                return (400, "invalid JSON: 'night' must be an object or null")
            sun = night_in.get("sun") is True
            nfrm, nto = parse_hhmm(night_in.get("from")), parse_hhmm(night_in.get("to"))
            if sun:
                off = night_in.get("offset", 0)
                if not isinstance(off, int) or isinstance(off, bool) or not (-180 <= off <= 180):
                    return (400, "night: offset is -180 to 180 minutes")
            elif nfrm is None:
                return (400, f"night: from '{night_in.get('from')}' is not HH:MM")
            elif nto is None:
                return (400, f"night: to '{night_in.get('to')}' is not HH:MM")
            mode = night_in.get("mode")
            if mode not in ("off", "dim"):
                return (400, f"night: mode '{mode}' is not off or dim")
            nb = night_in.get("brightness")
            if nb is not None and (not isinstance(nb, int) or isinstance(nb, bool) or not (0 <= nb <= 255)):
                return (400, "night: brightness must be 0..255")
            night_norm = {"from_min": nfrm, "to_min": nto, "mode": mode, "raw": night_in}

        # Whether each rule's playlist opens is checked after everything
        # else is well-formed (sched::missing_sets): every missing one is
        # named, not just the first.
        missing = []
        for rn in norm_rules:
            name = rn["set"]
            if name and name not in missing and self.ctx.fs.read_lines(self.ctx.player.resolve(name)) is None:
                missing.append(name)
        if missing:
            return (404, {"error": f"set not found: {', '.join(missing)}"})

        self._norm_rules = norm_rules
        self._norm_night = night_norm
        return None

    def validate_and_set(self, body):
        err = self._validate(body)
        if err is not None:
            return err
        rules_raw = [r["raw"] for r in self._norm_rules]
        night_raw = self._norm_night["raw"] if self._norm_night is not None else None
        self.doc = None if (not rules_raw and night_raw is None) else {"rules": rules_raw, "night": night_raw}
        self.evaluate()
        return None

    def wake(self, minutes: int):
        self.wake_until_mono = None if minutes <= 0 else time.monotonic() + minutes * 60
        self.evaluate()

    def wake_until_str(self) -> str | None:
        if self.wake_until_mono is None:
            return None
        remaining = self.wake_until_mono - time.monotonic()
        if remaining <= 0:
            return None
        until_dt = self.local_now() + datetime.timedelta(seconds=remaining)
        return until_dt.strftime("%H:%M")

    # -- evaluation ------------------------------------------------------

    def evaluate(self):
        with self.ctx.lock:
            now = self.local_now()
            if self.wake_until_mono is not None and time.monotonic() >= self.wake_until_mono:
                self.wake_until_mono = None
            woken = self.wake_until_mono is not None

            weekday = now.isoweekday()
            minute = now.hour * 60 + now.minute
            md = now.month * 32 + now.day
            doc = self.doc
            rules = (doc or {}).get("rules") or []
            night = (doc or {}).get("night")

            rule_idx = rule_set = until = None
            if not woken:
                for i, r in enumerate(rules):
                    mask = days_mask(r.get("days") or [])
                    frm, to = parse_hhmm(r.get("from")), parse_hhmm(r.get("to"))
                    if mask is None or frm is None or to is None:
                        continue  # a stored rule should always be valid; be defensive
                    dates = r.get("dates")
                    dates = dates and (parse_month_day(dates[0]), parse_month_day(dates[1]))
                    if window_contains(frm, to, mask, weekday, minute, dates, md):
                        rule_idx = i
                        rule_set = r.get("set")
                        until = format_hhmm(to)
                        break

            mode, mode_until = "normal", None
            if not woken and night is not None and night.get("sun") is True:
                # From sunset to sunrise at the saved location (none: off).
                lat, lon, off = self.ctx.settings.get("lat"), self.ctx.settings.get("lon"), night.get("offset", 0)
                unix = now.timestamp()
                if lat is not None and lon is not None and sun_night(unix, lat, lon, off):
                    mode = night.get("mode") or "normal"
                    # Worked out once a night, as main.rs `sun_now` does (and
                    # afresh for another place or offset): halving from a new
                    # start each read can land a minute either side.
                    key, cached = (lat, lon, off), self._sun_end
                    if cached and cached[0] == key and unix < cached[1]:
                        end = cached[2]
                    else:
                        end = sun_night_end(unix, lat, lon, off)
                        self._sun_end = (key, end if end is not None else unix + 3600, end)
                    mode_until = None if end is None else datetime.datetime.fromtimestamp(end, now.tzinfo).strftime("%H:%M")
            elif not woken and night is not None:
                nfrm, nto = parse_hhmm(night.get("from")), parse_hhmm(night.get("to"))
                if nfrm is not None and nto is not None and window_contains(nfrm, nto, 0x7F, weekday, minute):
                    mode = night.get("mode") or "normal"
                    mode_until = format_hhmm(nto)

            self.mode = mode
            self.mode_until = mode_until
            self.rule_idx = rule_idx
            self.rule_set = rule_set
            self.until = until
            self.ctx.player.set_scheduled_off(mode == "off")
            if self.ctx.player.effective_set() != self.ctx.player.manifest_last_set:
                self.ctx.player.rebuild_playlist()

    def status_fields(self) -> dict:
        return {
            "mode": self.mode,
            "mode_until": self.mode_until,
            "wake_until": self.wake_until_str(),
            "schedule": {"rule": self.rule_idx, "set": self.rule_set, "until": self.until},
        }


# --------------------------------------------------------------------------
# Shared context
# --------------------------------------------------------------------------

class Cache:
    """cache.rs: counted off the request path, only once someone has asked,
    and again after every change."""

    def __init__(self, ctx: "Context"):
        self.ctx = ctx
        self.lock = threading.Lock()
        self.gen = 0
        self.done_gen = -1
        self.prepared = None
        self.counting = False
        self.count_ms = 0
        self.requested = False
        self.missing: list[str] = []  # the playlist's entries with no copy, as last counted

    def invalidate(self):
        self.ctx.auto.recount()
        with self.lock:
            self.gen += 1
            start = self.requested and not self.counting
            if self.requested:
                self.counting = True
        if start:
            self._spawn()

    def snapshot(self):
        with self.lock:
            self.requested = True
            start = self.done_gen != self.gen and not self.counting
            if start:
                self.counting = True
            snap = (self.prepared, self.counting, self.count_ms)
        if start:
            self._spawn()
        return snap

    def _spawn(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            time.sleep(0.6)  # the device debounces; a short one here
            with self.lock:
                gen = self.gen
            t0 = time.monotonic()
            with self.ctx.lock:
                playlist = list(self.ctx.player.playlist)
            have = {p.lower() for p in self.ctx.fs.cache_files()}
            # GIFs that play as they are (no copy on purpose: more than 256
            # colours, recorded in cache/.failed) count as prepared.
            have |= {cache_path(g).lower() for g in self.ctx.plays_as_is() if cache_path(g)}
            n = 0
            missing = []
            for p in playlist:
                if p.startswith("@"):  # drawn (a Formula, a card): layout::classify says never
                    continue
                if p.lower().startswith("/cache/"):
                    n += 1
                    continue
                c = cache_path(p)
                if c and c.lower() in have:
                    n += 1
                else:
                    missing.append(p)
            with self.lock:
                if gen != self.gen:
                    continue
                self.prepared, self.done_gen, self.counting = n, gen, False
                self.missing = missing
                self.count_ms = int((time.monotonic() - t0) * 1000)
                return


class AutoPrepare:
    """The device's own preparing ("auto prepare"), simulated. It writes
    nothing: files it "prepares" are a count (`done`) on top of the real
    counted copies, walked through the last count's missing list, and every
    recount (Cache.invalidate: an upload, forget, delete or rebuild) drops it
    along with the pass's failures -- so `prepared` is the real count unless
    the simulation has run since the last change. Callers hold ctx.lock."""

    def __init__(self, ctx: "Context"):
        self.ctx = ctx
        self.done = 0        # simulated copies in this pass
        self.failed = 0      # every AUTO_FAIL_EVERY-th file "cannot be prepared"
        self.session = 0     # prepared since boot (kept across recounts)
        self.progress = 0.0  # fraction of the file in hand
        self.measured = {"full": False, "drip": False}
        self.last = time.monotonic()

    def recount(self):
        with self.ctx.lock:
            self.done = self.failed = 0
            self.progress = 0.0

    def _missing(self):
        c = self.ctx.cache
        with c.lock:
            return (list(c.missing) if c.prepared is not None else None), c.prepared

    def situation(self):
        """(state, reason, policy, remaining missing paths or None)."""
        mode = self.ctx.settings["auto_prepare"]
        missing, _ = self._missing()
        if mode == "off":
            return "idle", "off", None, missing
        if not self.ctx.player.playlist:
            return "idle", "no playlist", None, missing
        if missing is None:
            return "idle", None, None, None
        left = missing[self.done + self.failed:]
        if not left:
            return "done", None, None, left
        if self.ctx.player._frozen():
            return "running", None, "full", left
        if mode == "always":
            return "running", None, "drip", left
        return "paused", "playing", None, left

    def tick(self):
        now = time.monotonic()
        dt, self.last = now - self.last, now
        state, _, policy, left = self.situation()
        if state != "running":
            return
        self.progress += dt / (AUTO_FULL_S if policy == "full" else AUTO_DRIP_S)
        while self.progress >= 1 and left:
            self.progress -= 1
            left = left[1:]
            if (self.done + self.failed + 1) % AUTO_FAIL_EVERY == 0:
                self.failed += 1
            else:
                self.done += 1
                self.session += 1
                self.measured[policy] = True
        if not left:
            self.progress = 0.0

    def prepared(self):
        _, n = self._missing()
        return None if n is None else n + self.done

    def fields(self) -> dict:
        state, reason, policy, left = self.situation()
        full = AUTO_FULL_S if self.measured["full"] else None
        return {
            "mode": self.ctx.settings["auto_prepare"],
            "state": state,
            "reason": reason,
            "policy": policy,
            "session": self.session,
            "failed": self.failed,
            "avg_full_s": full,
            "avg_drip_s": AUTO_DRIP_S if self.measured["drip"] else None,
            "eta_s": int(len(left) * full) if full and left is not None else None,
            "current": left[0] if state == "running" and left else None,
        }

    def status_fields(self) -> dict:
        return {"state": self.situation()[0], "prepared": self.prepared(),
                "total": len(self.ctx.player.playlist)}


class Context:
    def __init__(self, fs: CardFS, www_root: Path, dwell: float, strict: bool):
        self.fs = fs
        self.www_root = www_root
        self.dwell = dwell
        # GET /mock/rate: content ms per clock ms (a real panel's runs a little behind its clock).
        self.pos_rate = 1.0
        self.strict = strict
        self.settings = dict(DEFAULT_SETTINGS)
        self.panel = PanelTuner()
        self.lock = threading.RLock()
        self.auto = AutoPrepare(self)
        self.cache = Cache(self)
        self.schedule = Schedule(self)
        self.formulas = True  # --no-formulas: a firmware build without them
        # GET /api/events: on | off (404) | full (503) | quiet (sends nothing);
        # `events_gen` moves on to end the open streams (/mock/events?drop=1).
        self.events_mode = "on"
        self.events_listeners = 0
        self.events_opened = 0
        self.events_gen = 0
        self.player = Player(self)
        self.follow = Follow(self)
        # The card's health (firmware `sdhealth.rs`): the clock it runs at,
        # the slow-clock fallback, card-failure restarts. Driven by the same
        # test hooks as the device: POST /api/reboot?sd_io_fail=3 plays a
        # card-failure restart (the next "boot" is at 20 MHz, reset_note
        # "card failure"); ?sd_fallback=clear forgets it.
        self.sd = {"clock_khz": 40000, "fallback": False, "failures": 0, "reboots": 0,
                   "io_error": None, "io_error_before": None,
                   "probe": None, "slowdowns": 0, "recoveries": 0}
        # Whether this card is recorded slow (what `card_speed: fast` reads;
        # `--sd slowed` and a card-failure restart set it).
        self.sd_slow_record = False
        # Every restart's reason (firmware `restarts.rs`), newest first, at
        # most 8; a power-on starts it. `restart()` adds one.
        self.restarts = [{"reason": "power_on", "reset": "poweron",
                          "uptime_s": None, "heap_free": None, "largest": None}]
        # Card file serving as the tests see it (`GET /mock/io`, mock only):
        # requests for card files (/gifs/, /cache/) in flight and at most,
        # bytes actually sent (a client that hangs up stops the count), and
        # an optional pace, `kbps`, which sends in the firmware's 2 KB
        # pieces (`config::IO_CHUNK`) at that rate, so a reader that stops
        # early (the web app's thumbnails) is measured as on a device.
        self.io = {"kbps": 0, "inflight": 0, "max": 0, "gets": 0, "bytes": 0, "cut": 0,
                   "r503": 0, "fail503": 0, "fail500": 0, "drop": 0}
        # The device's stream task (firmware/src/stream.rs): card and web app
        # files, and the listings (/api/files, /api/cache/list, /failed), go
        # out one at a time with QUEUE_DEPTH (2) waiting; a web app file or
        # a playlist that finds the queue full waits up to QUEUE_WAIT (2 s)
        # for a place, a listing, GIF or copy not at all, then gets 503 +
        # Retry-After: 1.
        self.streamq = {"cond": threading.Condition(), "busy": False, "waiting": 0}
        self.schedule.evaluate()  # picks up the playlist rebuilt just above
        # Firmware update: the running version, the updater's last line, the
        # simulated restart's end (monotonic), the Ed25519 key (VerifyKey).
        self.version = MOCK_VERSION
        # Status `id` (--mac): the stable panel ID, of --mac's default
        # until main() reads the flag.
        self.panel_id = panel_id(parse_mac(MOCK_MAC))
        # --power-safe: the S3's brownout-loop guard left the panel off.
        self.power_safe = False
        self.fw_last = None
        self.fw_log = None
        self.down_until = 0.0
        self.ota_pub = {}
        # --variant / --flash-size: the flash layout this player runs, and its chip.
        self.variant = "4mb"
        self.flash_size = 4 << 20
        # --sd: "ok", "unreadable" (mounts, filesystem unreadable) or "none".
        self.sd_state = "ok"
        # Names other devices answer to (`--taken`), and how long a check
        # listens when no one does (`--name-query`).
        self.taken: dict[str, str] = {}
        self.name_query = 1.2
        self.read_delay = self.write_delay = 0.0  # --read-delay, --write-delay (ms)
        # POST /api/card/format: when the simulated format ends (monotonic,
        # 0: none running), and why the last one failed.
        self.format_until = 0.0
        self.format_error = None
        # `sd.card_id` (firmware `opendmd_core::card::identity`): one per
        # --root; a format gives another; GET /mock/card?id=… swaps "cards"
        # (a power cycle with another card in: the same files here).
        self.card_id = hashlib.sha1(str(fs.root_dir.resolve()).encode()).hexdigest()[:16]
        # PUT /api/www's last `staged` (None: no PUT yet).
        self.www_staged = None
        # The header version of the last pack PUT (None: version.txt's).
        self.www_pushed = None

    def restart(self, reason: str):
        """A restart for `reason` (firmware `crate::restart`): its entry
        first in `restarts`, paired with a software reset. Caller holds
        the lock."""
        self.restarts = [{"reason": reason, "reset": "software",
                          "uptime_s": int(time.monotonic() - self.player.boot_time),
                          "heap_free": 98000, "largest": 45056}] + self.restarts[:7]

    def plays_as_is(self) -> list[str]:
        """The GIFs cache/.failed says play as they are (plays_original)."""
        fp = self.fs.read_path(FAILED_REL)
        if fp is None:
            return []
        out = []
        for line in fp.read_text(encoding="utf-8", errors="replace").split("\n"):
            gif, _, why = line.partition("\t")
            if gif.strip() and plays_original(why):
                out.append(gif.strip())
        return out


def apply_card_speed(ctx: "Context") -> None:
    """The clock and fallback `card_speed` gives the card: safe 20 MHz, full
    40 MHz, fast 20 MHz when this card is recorded slow, else 40 MHz."""
    mode = ctx.settings["card_speed"]
    slow = mode == "safe" or (mode == "fast" and ctx.sd_slow_record)
    ctx.sd.update(clock_khz=20000 if slow else 40000, fallback=(mode == "fast" and ctx.sd_slow_record))


SD_UNREADABLE = "card not readable: it needs FAT32; format it from the web app"


SD_NOT_ANSWERING = "No card found. If a card is in, unplug the power for 10 seconds, then plug it back in."
SD_SILENT_WORDS = "the card gives no answer at all (no card in the socket, or one that has stopped answering)"


def sd_check_silent(attempt: int, in_a_row: int) -> dict:
    """`sd.check` for a card that answered nothing (firmware `sd.rs`)."""
    return {"class": "silent", "words": SD_SILENT_WORDS, "attempt": attempt,
            "silent_in_a_row": in_a_row, "stuck": in_a_row >= 3, "ms": 2,
            "miso_cs_high": "high", "miso_cs_low": "high", "cmd0": " ".join(["ff"] * 8),
            "cmd0_tries": 3, "cmd8": None, "acmd41": None}


def sd_fields(ctx: "Context") -> dict:
    """/api/status's `sd`, per --sd (and a POST /api/card/format)."""
    if ctx.format_until and time.monotonic() >= ctx.format_until:
        # The format is over: the card reads now (an empty FAT32 card on a
        # device; the mock keeps serving --root).
        ctx.format_until = 0.0
        ctx.sd_state = "ok"
        ctx.card_id = f"{random.getrandbits(64):016x}"  # a new volume serial
    base = {"mounted": True, "readable": True, "capacity_bytes": SD_CAPACITY_BYTES,
            "card_id": ctx.card_id, "error": None, "attempts": 1,
            "formatting": bool(ctx.format_until), "format_error": ctx.format_error,
            # The raw check before a mount after a failed one (firmware
            # `sd.rs`, `opendmd_core::sd_check`), and the power advice.
            "stuck": False, "check": None}
    if ctx.sd_state == "unreadable":
        base.update(readable=False, capacity_bytes=63_864_569_856, card_id=None, error=SD_UNREADABLE)
    elif ctx.sd_state == "none":
        base.update(mounted=False, readable=False, capacity_bytes=0, card_id=None, attempts=2,
                    error=SD_SILENT_WORDS + "; no card, or card init failed: ESP_ERR_TIMEOUT",
                    check=sd_check_silent(2, 1))
    elif ctx.sd_state == "stuck":
        # No answer to any CMD0 since a restart that kept its power (no card,
        # or one that has stopped answering).
        base.update(mounted=False, readable=False, capacity_bytes=0, card_id=None, attempts=4,
                    error=SD_NOT_ANSWERING, stuck=True, check=sd_check_silent(4, 3))
    out = {**base, **ctx.sd}
    if ctx.sd_state in ("none", "stuck"):
        out["clock_khz"] = None
    return out


def ticker_loop(ctx: Context, stop: threading.Event):
    while not stop.wait(0.5):
        with ctx.lock:
            ctx.schedule.evaluate()
            ctx.player.tick()
            ctx.auto.tick()


# --------------------------------------------------------------------------
# HTTP handler (card mode)
# --------------------------------------------------------------------------

def make_handler(ctx: Context, quiet: bool):
    def name_check(name: str) -> str | None:
        """Who answers to <name>.local (its IP), or None: as the network
        worker's mDNS query, quick when someone does, the whole wait when
        no one does."""
        by = ctx.taken.get(name)
        time.sleep(0.05 if by else ctx.name_query)
        return by

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "OpenDMD-mock/0.1"

        # -- plumbing ---------------------------------------------------

        def log_message(self, fmt, *args):
            pass

        def _run(self, method):
            self._resp_status = None
            self._resp_bytes = 0
            t0 = time.monotonic()
            try:
                self.route(method)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:  # noqa: BLE001 - mirror the firmware's catch-all 500
                sys.stderr.write(f"mock-device: unhandled error on {method} {self.path}: {e!r}\n{traceback.format_exc()}")
                if self._resp_status is None:
                    self.send_error_json(500, "internal error")
            if not quiet:
                dt_ms = (time.monotonic() - t0) * 1000.0
                print(
                    f"{method:6s} {self.path:60s} {self._resp_status} "
                    f"{self._resp_bytes}B {dt_ms:.1f}ms",
                    file=sys.stderr,
                )

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

        def do_PUT(self):
            self._run("PUT")

        def do_DELETE(self):
            self._run("DELETE")

        # -- response helpers --------------------------------------------

        def send_json(self, code: int, obj, headers: dict | None = None) -> None:
            body = json.dumps(obj, separators=(",", ":")).encode("utf-8")
            self.send_response(code, STATUS_TEXT.get(code, ""))
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            self._resp_status = code
            self._resp_bytes = len(body)

        def send_error_json(self, code: int, message: str, headers: dict | None = None) -> None:
            self.send_json(code, {"error": message}, headers)

        def streamed(self, serve, wait: float = 2.0) -> None:
            """Run `serve` as the stream task would: alone, behind at most two
            waiting; a queue full for `wait` s (2 for a file, 0 for a
            listing: stream::hand_off_within) is a 503 with Retry-After: 1."""
            q = ctx.streamq
            with q["cond"]:
                deadline = time.monotonic() + wait
                while q["waiting"] >= 2:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        with ctx.lock:
                            ctx.io["r503"] += 1
                        self.send_error_json(503, "the stream queue is full; retry shortly", {"Retry-After": "1"})
                        return
                    q["cond"].wait(left)
                q["waiting"] += 1
                while q["busy"]:
                    q["cond"].wait()
                q["waiting"] -= 1
                q["busy"] = True
            try:
                serve()
            finally:
                with q["cond"]:
                    q["busy"] = False
                    q["cond"].notify_all()

        def drain(self) -> None:
            """Read and drop the request body, so the connection stays usable."""
            remaining = int(self.headers.get("Content-Length") or 0)
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)

        def refuse(self, code: int, message: str, headers: dict | None = None) -> None:
            self.drain()
            self.send_error_json(code, message, headers)

        def guard(self, method: str, path: str, query) -> bool:
            """docs/api.md "Security" and "Ground rules": True when the request
            was refused (and answered) here. Every handler runs behind it."""
            if time.monotonic() < ctx.down_until and path.startswith("/api/"):
                self.drain()
                self.send_error_json(503, "restarting", {"Retry-After": "1"})
                return True
            host = self.headers.get("Host")
            if host is not None:
                here = self.connection.getsockname()[0] if self.connection else ""
                if not host_allowed(host, ctx.settings["hostname"], here, getattr(ctx, "hostname_was", "")):
                    self.refuse(421, "this panel answers only to its own names: opendmd.local, <its name>.local or its IP address")
                    return True
            origin = self.headers.get("Origin")
            if method in ("POST", "PUT", "DELETE") and origin is not None \
                    and host_port(origin) != host_port(self.headers.get("Host") or ""):
                self.refuse(403, "cross-origin request refused")
                return True
            key = ctx.settings["api_key"]
            if key and (path.startswith("/api/") or (method == "GET" and (
                    path.startswith(CARD_PREFIXES)))):
                auth = self.headers.get("Authorization") or ""
                if auth != "Bearer " + key and query_param(query, "key") != key:
                    self.refuse(401, "API key required", {"WWW-Authenticate": "Bearer"})
                    return True
            if (method, path) in JSON_ROUTES and int(self.headers.get("Content-Length") or 0) > 0 \
                    and not (self.headers.get("Content-Type") or "").lower().startswith("application/json"):
                self.refuse(415, "Content-Type must be application/json")
                return True
            return False

        def stream_file(self, actual: Path, logical_rel: str, gzipped: bool, www: bool = False) -> None:
            try:
                size = actual.stat().st_size
            except OSError:
                self.send_error_json(404, logical_rel)
                return
            legacy = www and getattr(ctx, "www_legacy", False)
            if www and not legacy and self.not_modified(actual):
                return
            self.send_response(200, "OK")
            if www:
                self.send_header("Content-Type", mime_for(logical_rel))
                self.app_headers(APP_CSP)
            else:
                self.card_headers(logical_rel)
            if gzipped:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Cache-Control", beta13_cache_for(logical_rel) if legacy
                             else WWW_CACHE if www else cache_for(logical_rel))
            if www and not legacy:
                self.send_header("ETag", www_etag(actual))
            self.send_header("Content-Length", str(size))
            self.end_headers()
            if self.command != "HEAD":
                with open(actual, "rb") as f:
                    shutil.copyfileobj(f, self.wfile)
            self._resp_status = 200
            self._resp_bytes = size

        def app_headers(self, csp: str) -> None:
            """Req::app_headers: the web app's and the setup page's."""
            self.send_header("Content-Security-Policy", csp)
            self.send_header("X-Content-Type-Options", "nosniff")

        def card_headers(self, rel: str) -> None:
            """files::serve: a card file is never a page (docs/api.md "Security")."""
            media = card_media_type(rel)
            self.send_header("Content-Type", media or "application/octet-stream")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", CARD_CSP)
            if media is None:
                self.send_header("Content-Disposition", "attachment")

        def not_modified(self, actual: Path) -> bool:
            """The firmware's `www::not_modified`: a 304 (ETag and
            Cache-Control, no body) when the browser's copy is this one."""
            tag = www_etag(actual)
            if not etag_matches(self.headers.get("If-None-Match"), tag):
                return False
            self.send_response(304, "Not Modified")
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", WWW_CACHE)
            self.end_headers()
            self._resp_status = 304
            self._resp_bytes = 0
            return True

        def serve_www_rel(self, rel: str) -> bool:
            out = []
            base = ctx.www_root / rel if rel else ctx.www_root
            gz = base.with_name(base.name + ".gz") if rel else None
            if base.is_dir() or not (base.is_file() or (gz is not None and gz.is_file())):
                return False
            self.streamed(lambda: out.append(self.serve_www_now(rel)))
            return True

        def serve_www_now(self, rel: str) -> bool:
            """Serve `rel` (root-relative, no leading slash) out of --www,
            preferring `<rel>.gz` unconditionally. Returns False on a miss
            (nothing sent yet)."""
            base = ctx.www_root / rel if rel else ctx.www_root
            if base.is_dir():
                return False
            gz = base.with_name(base.name + ".gz") if rel else None
            if gz is not None and gz.is_file():
                self.stream_file(gz, rel, gzipped=True, www=True)
                return True
            if base.is_file():
                self.stream_file(base, rel, gzipped=False, www=True)
                return True
            return False

        def read_body(self) -> bytes:
            length = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(length) if length else b""

        # -- routing -------------------------------------------------------

        def route(self, method: str):
            path, _, query = self.path.partition("?")
            query = query if "?" in self.path else None
            if self.guard(method, path, query):
                return

            def m_exact(p):
                return lambda cur: cur == p

            def m_prefix(p):
                return lambda cur: cur.startswith(p)

            routes = [
                (m_exact("/"), {"GET": self.h_root}),
                (m_exact("/setup"), {"GET": self.h_setup}),
                (m_exact("/api/status"), {"GET": self.h_status}),
                (m_exact("/api/events"), {"GET": self.h_events}),
                (m_exact("/api/skip"), {"POST": self.h_skip}),
                (m_exact("/api/pause"), {"POST": self.h_pause}),
                (m_exact("/api/config"), {"GET": self.h_config_get, "PUT": self.h_config_put}),
                (m_exact("/api/reindex"), {"POST": self.h_reindex}),
                (m_exact("/api/overrides"), {"GET": self.h_overrides_get}),
                (m_exact("/api/schedule"), {"GET": self.h_schedule_get, "PUT": self.h_schedule_put}),
                (m_exact("/api/wake"), {"POST": self.h_wake}),
                (m_exact("/api/card/format"), {"POST": self.h_card_format}),
                (m_exact("/api/card/full-speed"), {"POST": self.h_card_full_speed}),
                (m_exact("/api/follow/test"), {"POST": self.h_follow_test}),
                *([(m_exact("/api/connect"), {"GET": self.h_cx_get, "PUT": self.h_cx_put}),
                   (m_exact("/api/connect/pair"), {"POST": self.h_cx_pair, "DELETE": self.h_cx_unpair}),
                   (m_exact("/api/connect/forget"), {"POST": self.h_cx_forget}),
                   (m_prefix("/api/connect/controllers/"), {"DELETE": self.h_cx_remove})] if getattr(ctx, "connect", None) is not None else []),
                (m_exact("/api/play"), {"POST": self.h_play}),
                (m_exact("/api/play/formula"), {"POST": self.h_play_formula}),
                (m_exact("/api/panel/test"), {"POST": self.h_panel_test}),
                (m_exact("/api/exists"), {"GET": self.h_stat}),
                (m_exact("/api/cache"), {"GET": self.h_cache}),
                (m_exact("/api/cache/list"), {"GET": lambda p: self.streamed(lambda: self.h_cache_list(p), 0)}),
                (m_exact("/api/cache/forget"), {"POST": self.h_cache_forget}),
                (m_exact("/api/cache/failed"), {"GET": lambda p: self.streamed(lambda: self.h_cache_failed_get(p), 0), "POST": self.h_cache_failed_post,
                                                "DELETE": self.h_cache_failed_delete}),
                # Listings go out from the stream task too (firmware http.rs).
                (m_exact("/api/files"), {"GET": lambda p: self.streamed(lambda: self.h_files_list(p), 0)}),
                (m_exact("/api/wifi/scan"), {"GET": self.h_wifi_scan}),
                (m_exact("/api/name-check"), {"GET": self.h_name_check}),
                (m_exact("/api/www"), {"GET": self.h_www_get, "PUT": self.h_www_put}),
                (m_exact("/api/reboot"), {"POST": self.h_reboot}),
                (m_exact("/api/firmware"), {"GET": self.h_firmware_get, "PUT": self.h_firmware_put}),
                (m_exact("/api/manifest"), {"PUT": self.h_manifest_put}),
                (m_prefix("/api/sets/"), {"PUT": self.h_sets_put}),
                (m_exact("/api/files/move"), {"POST": self.h_files_move}),
                (m_prefix("/api/files/"), {"PUT": self.h_files_put, "DELETE": self.h_files_delete}),
                (m_prefix("/filelist"), {"GET": self.h_filelist}),
                (m_prefix("/gifs/"), {"GET": self.h_serve_under}),
                (m_prefix("/sets/"), {"GET": self.h_serve_under}),
                (m_prefix("/formulas/"), {"GET": self.h_serve_under}),
                (m_prefix("/cache/"), {"GET": self.h_serve_under}),
                (m_prefix("/www/"), {"GET": self.h_www}),
                (m_exact("/mock/io"), {"GET": self.h_mock_io}),
                (m_exact("/mock/connect"), {"GET": self.h_mock_connect}),
                (m_exact("/mock/card"), {"GET": self.h_mock_card}),
                (m_exact("/mock/events"), {"GET": self.h_mock_events}),
                (m_exact("/mock/stale-names"), {"GET": self.h_mock_stale_names}),
                (m_exact("/mock/fail-move"), {"GET": self.h_mock_fail_move}),
                (m_exact("/mock/formula-busy"), {"GET": self.h_mock_formula_busy}),
                (m_exact("/mock/refresh"), {"GET": self.h_mock_refresh}),
                (m_exact("/mock/dwell"), {"GET": self.h_mock_dwell}),
                (m_exact("/mock/rate"), {"GET": self.h_mock_rate}),
                (m_exact("/mock/fail-list"), {"GET": self.h_mock_fail_list}),
                (m_exact("/mock/www-cache"), {"GET": self.h_mock_www_cache}),
                (lambda cur: True, {"GET": self.h_catchall}),
            ]

            matched_any = False
            for matcher, methods in routes:
                if matcher(path):
                    matched_any = True
                    handler = methods.get(method)
                    if handler is not None:
                        handler(path)
                        return
            # "/*" (GET) matches literally everything, so matched_any is always
            # True in practice -- mirroring ESP-IDF's httpd, where a URI that
            # matches some registered pattern under a *different* method than
            # the one requested answers 405, not 404. See the module docstring.
            if matched_any:
                self.send_error_json(405, "method not allowed")
            else:
                self.send_error_json(404, path)

        # -- static file handlers -------------------------------------------

        def h_root(self, path):
            if not self.serve_www_rel("index.html"):
                self.send_error_json(404, "index.html")

        def h_setup(self, path):
            """The firmware's embedded setup page (build.rs renders it)."""
            html = (Path(__file__).resolve().parent.parent / "firmware" / "web" / "setup.html").read_text()
            body = (html.replace("{{ version }}", ctx.version).replace("{{ variant }}", ctx.variant)
                    .replace("{{ variant_name }}", OTA_BOARDS[ctx.variant]).encode())
            self.send_response(200, "OK")
            self.send_header("Content-Type", "text/html")
            self.app_headers(SETUP_CSP)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def h_www(self, path):
            rel_raw = path[len("/www/"):]
            rel = card_path(percent_decode(rel_raw))
            if rel is None:
                if ctx.strict:  # the firmware looks it up in the pack: not there
                    self.send_error_json(404, rel_raw)
                    return
                self.send_error_json(400, "path escapes the card")
                return
            if not self.serve_www_rel(rel):
                self.send_error_json(404, rel)

        def h_catchall(self, path):
            rel_full = percent_decode(path)
            rel = card_path(rel_full)
            if rel is None:
                if ctx.strict:  # the firmware's `if let Some(..)` falls through
                    self.send_error_json(404, rel_full)
                    return
                self.send_error_json(400, "path escapes the card")
                return
            # A Follow RePlayOS virtual "file" (`@power-on`, `@card:...`) is
            # drawn by the page's own preview engine, never fetched; a 404
            # here means the UI slipped and asked for one anyway.
            if rel.startswith("@"):
                self.send_error_json(404, rel_full)
                return
            if not self.serve_www_rel(rel):
                self.send_error_json(404, rel_full)

        def h_filelist(self, path):
            rel_full = percent_decode(path)
            name = rel_full.lstrip("/")
            if "/" in name:
                self.send_error_json(404, rel_full)
                return
            rel = card_path(name)
            if rel is None:
                self.send_error_json(400, "path escapes the card")
                return

            def serve():
                fpath = ctx.fs.read_path(rel)
                if fpath is None:
                    self.send_error_json(404, rel_full)
                    return
                self.stream_file(fpath, rel, gzipped=False)
            self.streamed(serve)

        def stream_paced(self, fpath: Path, rel: str, io: dict) -> None:
            data = fpath.read_bytes()
            self.send_response(200, "OK")
            self.card_headers(rel)
            self.send_header("Cache-Control", cache_for(rel))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            sent = 0
            try:
                while sent < len(data):
                    piece = data[sent:sent + 2048]
                    self.wfile.write(piece)
                    self.wfile.flush()
                    sent += len(piece)
                    with ctx.lock:
                        io["bytes"] += len(piece)
                    time.sleep(len(piece) / (io["kbps"] * 1024))
            except (BrokenPipeError, ConnectionResetError):
                with ctx.lock:
                    io["cut"] += 1
                self.close_connection = True
            self._resp_status = 200
            self._resp_bytes = sent

        # GET /mock/io (mock only, not a firmware route): the card-file
        # counters above; `?reset=1` zeroes them, `&kbps=N` sets the pace
        # (0: as fast as the machine goes); `&fail503=N` answers the next N
        # card-file GETs 503, `&fail500=N` 500, `&drop=N` closes them
        # unanswered (a browser may retry those by itself).
        def h_mock_connect(self, path):
            """--connect's test hooks: `online=0|1` (the panel connected to
            the server), `dark=0|1` (night mode), `slow_get=<ms>` (GET
            /api/connect answers that late), `link=1` (a device pairs: the
            window used, a controller added), `state=<s>` and
            `waiting=<text>` (the panel's state while on; `state=` alone:
            open again)."""
            q = self.path.partition("?")[2]
            with ctx.lock:
                cx = ctx.connect
                if cx is None:
                    self.send_error_json(404, "no --connect")
                    return
                for key in ("online", "dark", "slow_get"):
                    v = query_param(q, key)
                    if v is not None:
                        cx[key] = int(v)
                for key in ("state", "waiting"):
                    v = query_param(q, key)
                    if v is not None:
                        cx[key] = v or None
                if query_param(q, "link") == "1":
                    cx["pairing"] = None
                    cx["controllers"].append({"k": "%016x" % random.getrandbits(64), "label": "New phone", "f": 1, "added": int(time.time()), "added_by": None, "last_s": None})
                self.send_json(200, {k: cx.get(k) for k in ("online", "dark", "slow_get", "in_flight", "state", "waiting")})

        def h_mock_io(self, path):
            _, _, query = self.path.partition("?")
            io = ctx.io
            with ctx.lock:
                out = dict(io)
                if query_param(query, "reset") == "1":
                    io.update(max=io["inflight"], gets=0, bytes=0, cut=0, r503=0)
                for key in ("kbps", "fail503", "fail500", "drop"):
                    k = query_param(query, key)
                    if k is not None:
                        io[key] = max(0, int(k))
            self.send_json(200, out)

        def h_mock_card(self, path):
            """`?id=<hex>`: a power cycle with another card in (its
            `sd.card_id`; the files stay --root's). No id: the current one."""
            _, _, query = self.path.partition("?")
            new = query_param(query, "id")
            with ctx.lock:
                if new:
                    if not re.fullmatch(r"[0-9a-f]{16}", new):
                        self.send_error_json(400, "id: 16 hex digits")
                        return
                    ctx.card_id = new
                    ctx.player.reset_boot()
                out = {"card_id": ctx.card_id}
            self.send_json(200, out)

        def h_serve_under(self, path):
            rel_full = percent_decode(path)
            rel = card_path(rel_full)
            if rel is None:
                self.send_error_json(400, "path escapes the card")
                return
            if rel.startswith("@") or "/@" in f"/{rel}":
                self.send_error_json(404, rel_full)
                return
            io = ctx.io
            with ctx.lock:
                card = rel_full.startswith(("/gifs/", "/cache/"))
                fail = card and next((k for k in ("fail503", "fail500", "drop") if io[k]), None)
                if fail:
                    io[fail] -= 1
            if fail == "fail503":  # injected (GET /mock/io?fail503=N)
                with ctx.lock:
                    io["r503"] += 1
                self.send_error_json(503, "busy (injected)", {"Retry-After": "1"})
                return
            if fail == "fail500":  # injected: a card error, say
                self.send_error_json(500, "card read failed (injected)")
                return
            if fail == "drop":  # injected: the connection closes, no answer
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            # GIFs and copies do not wait for a place (http.rs serve_under); playlists 2 s.
            self.streamed(lambda: self.serve_card(fpath_rel=rel, rel_full=rel_full), 0 if card else 2.0)

        def serve_card(self, fpath_rel: str, rel_full: str) -> None:
            rel, io = fpath_rel, ctx.io
            # (Counted: GIFs and copies, as /mock/io says; a playlist or one
            # of the web app's lists in /sets is not.)
            n = 1 if rel_full.startswith(("/gifs/", "/cache/")) else 0
            with ctx.lock:
                io["gets"] += n
                io["inflight"] += n
                io["max"] = max(io["max"], io["inflight"])
            try:
                if ctx.read_delay and is_playlist_read(rel_full):
                    time.sleep(random.uniform(0, ctx.read_delay) / 1000)
                fpath = ctx.fs.read_path(rel)
                if fpath is None:
                    self.send_error_json(404, rel_full)
                    return
                if not io["kbps"]:
                    self.stream_file(fpath, rel, gzipped=False)
                    with ctx.lock:
                        io["bytes"] += self._resp_bytes
                    return
                self.stream_paced(fpath, rel, io)
            finally:
                with ctx.lock:
                    io["inflight"] -= n

        # -- JSON API handlers -----------------------------------------------

        def h_status(self, path):
            _, _, query = self.path.partition("?")
            self.send_json(200, self.status_obj(query))

        def status_obj(self, query: str) -> dict:
            with ctx.lock:
                player = ctx.player
                ctx.schedule.evaluate()
                player.tick()
                cur = player.current()
                free, floor, idf_min = heap_numbers(player)
                elapsed_ms, frame = player.position()
                now_local = ctx.schedule.local_now()
                time_synced_s = min(int(time.monotonic() - player.boot_time), 600)
                refresh_hz = getattr(ctx, "refresh_hz", 100)
                refresh_us = getattr(ctx, "refresh_us", None) or round(1_000_000 / refresh_hz)
                row_us = 499
                if getattr(ctx, "refresh_model", None) == "classic":
                    t = ctx.panel.running
                    _, calc, refresh_us = classic_refresh(t["i2s_speed"], t["min_refresh"])
                    if t["i2s_speed"] == getattr(ctx, "refresh_off_for", None):
                        refresh_us = round(refresh_us * 1.1)  # (`off_for`: a refresh unlike the table's)
                    refresh_hz, row_us = min(calc, 255), round(refresh_us / 16)
                obj = {
                    "version": ctx.version,
                    "variant": ctx.variant,
                    "layout": OTA_CURRENT[ctx.variant],
                    "features": features(ctx),
                    **({"connect": connect_summary(ctx.connect)} if getattr(ctx, "connect", None) is not None else {}),
                    "psi_abi": PSI_ABI if ctx.formulas else None,
                    **({"card_formulas": card_formulas(ctx)} if ctx.formulas else {}),
                    "uptime_secs": int(time.monotonic() - player.boot_time),
                    "t_ms": int((time.monotonic() - player.boot_time) * 1000),
                    "ip": "127.0.0.1",
                    "wifi": "sta",
                    "hostname": ctx.settings["hostname"],
                    "mdns": ctx.settings["hostname"],
                    "id": ctx.panel_id,
                    "now_playing": {
                        "ordinal": player.ordinal,
                        "path": cur if cur else "",
                        "title": (virtual_title(cur) if cur and cur.startswith("@") else self.formula_file_title(cur) if FORMULA_FILE_RE.match(cur) else derive_title(cur, ctx.settings)) if cur else "",
                        "elapsed_ms": elapsed_ms,
                        "frame": frame,
                        **({} if player.kept_s() is None else {"kept_s": player.kept_s()}),
                        **player.identity(cur),
                        "next": player.peek_next(),
                    },
                    "paused": player.paused,
                    "entries": len(player.playlist),
                    "manifest": "/sdcard/" + player.manifest_rel(),
                    "index_state": player.index_state,
                    "www_version": ctx.www_pushed or www_version(ctx.www_root),
                    "www": {**www_info(ctx.www_root, ctx.www_pushed), "staged": ctx.www_staged},
                    "heap": {"free": free, "floor": floor, "idf_min": idf_min, "transitions_cut": 0, "transitions_cut_upload": 0, "transitions_cut_look": 0},
                    "refresh_hz": refresh_hz,
                    "refresh_us": refresh_us,
                    "deadline_misses": player.deadline_misses,
                    "worst_lateness_ms": player.worst_lateness_ms,
                    "misses": player.misses_json(),
                    "gifs_started": player.gifs_started,
                    "sd": sd_fields(ctx),
                    "reset_reason": "brownout" if ctx.power_safe else ctx.restarts[0]["reset"],
                    "reset_note": POWER_SAFE_NOTE if ctx.power_safe else RESTART_NOTES.get(ctx.restarts[0]["reason"]),
                    "restarts": ctx.restarts,
                    "overrides": player.overrides_count,
                    "mode": ctx.schedule.mode,
                    "mode_until": ctx.schedule.mode_until,
                    "time": now_local.strftime("%H:%M"),
                    "tz": ctx.settings["tz_name"],
                    "time_synced_s": time_synced_s,
                    "wake_until": ctx.schedule.wake_until_str(),
                    "schedule": {"rule": ctx.schedule.rule_idx, "set": ctx.schedule.rule_set, "until": ctx.schedule.until},
                    "cache": ctx.auto.status_fields(),
                    "context": ctx.follow.fields(),
                    "look": ctx.settings["look"],
                    "glow": ctx.settings["glow"],
                    "glow_held": GLOW_HELD_BYTES if ctx.settings["glow"] != "off" and not player._frozen() else 0,
                    "formula_look": player.formula_look(ctx.settings["look_formula"], ctx.fs),
                    "boot_formula": {"played": True} if ctx.settings["boot_formula"] and ctx.settings["boot_show"] != "off" else None,
                    "max_brightness": ctx.settings["max_brightness"],
                    "brightness_safe_max": BRIGHTNESS_SAFE_MAX,
                    "safe_start_until": SAFE_START_SECS
                    if time.monotonic() - player.boot_time < SAFE_START_SECS else None,
                    # The panel's scan (no seams counted: there is no panel; none
                    # at all when power-safe left the panel off).
                    # `beam` (racing the beam) all zero: nothing is drawn.
                    "scan": None if ctx.power_safe else {"row_us": row_us, "sync": ctx.settings["panel_sync"], "blits": 0, "torn": 0,
                             "in_pair": 0, "waited": 0, "wait_us": 0, "wait_max_us": 0, "gave_up": 0,
                             "split_on": ctx.settings["panel_sync"] and ctx.settings["panel_split"],
                             "split": 0, "split_ok": 0, "unsplit": 0, "spin_us": 0,
                             "retimed": 0, "beam": dict(MOCK_BEAM, split=dict(MOCK_BEAM_SPLIT, on=ctx.settings["panel_sync"] and ctx.settings["panel_split"]))},
                    "display": {"wakes": 0, "wake_late": 0, "wake_max_us": 0, "spin_us": 0},
                }
                if query_param(query, "recent") == "1":
                    # Recently played, right after `paused` as the firmware puts it.
                    items = list(obj.items())
                    k = list(obj).index("paused") + 1
                    obj = dict(items[:k] + [("recent", list(player.recent)), ("recent_at", player.recent_at)] + items[k:])
                if ctx.sd_state != "ok":
                    # No card the player can use: nothing plays (the boot
                    # task never hands an unreadable card over).
                    obj["now_playing"].update(path="", title="", elapsed_ms=0, frame=0, next=None)
                    for k in ("seed", "sent"):
                        obj["now_playing"].pop(k, None)
                    obj.update(entries=0, index_state="unavailable")
            return obj

        # GET /api/events (firmware events.rs): the event's fields, from the
        # status as the firmware builds them from its snapshot.
        EVENT_KEYS = ("t_ms", "now_playing", "paused", "entries", "manifest", "index_state")
        EVENT_TAIL = ("mode", "mode_until", "wake_until", "schedule")

        def event_obj(self) -> dict:
            st = self.status_obj("")
            ev = {k: st[k] for k in self.EVENT_KEYS}
            ev["brightness"] = ctx.settings["brightness"]
            ev["sd"] = {k: st["sd"].get(k) for k in ("mounted", "readable", "attempts", "error", "formatting", "stuck")}
            ev.update({k: st[k] for k in self.EVENT_TAIL})
            ev["context"] = {**st["context"], "since": None, "seen": None}
            return ev

        def h_events(self, path):
            with ctx.lock:
                mode = ctx.events_mode
                full = mode == "full" or ctx.events_listeners >= 2
                if mode != "off" and not full:
                    ctx.events_listeners += 1
                    ctx.events_opened += 1
                gen = ctx.events_gen
            if mode == "off":
                self.send_error_json(404, "not found")
                return
            if full:
                self.send_error_json(503, "too many event listeners", {"Retry-After": "5"})
                return
            self.close_connection = True
            self._resp_status = 200
            try:
                self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-store\r\n"
                                 b"X-Content-Type-Options: nosniff\r\n\r\nretry: 3000\n\n")
                self.wfile.flush()
                last, quiet = None, 0
                while ctx.events_gen == gen:
                    # (The client gone: its end readable with nothing to read.)
                    r, _, _ = select.select([self.connection], [], [], 0)
                    if r and not self.connection.recv(1, socket.MSG_PEEK):
                        return
                    if ctx.events_mode != "quiet":
                        ev = self.event_obj()
                        np = ev["now_playing"]
                        key = json.dumps({**ev, "t_ms": 0, "now_playing": {**np, "elapsed_ms": 0, "frame": np["frame"] > 0}})
                        quiet += 1
                        if key != last or quiet >= 12:
                            data = b"data: " + json.dumps(ev, separators=(",", ":")).encode() + b"\n\n"
                            self.wfile.write(data)
                            self.wfile.flush()
                            self._resp_bytes += len(data)
                            last, quiet = key, 0
                    time.sleep(0.25)
            except OSError:
                pass
            finally:
                with ctx.lock:
                    ctx.events_listeners -= 1

        def h_mock_events(self, path):
            _, _, query = self.path.partition("?")
            mode = query_param(query, "mode")
            with ctx.lock:
                if mode:
                    if mode not in ("on", "off", "full", "quiet"):
                        self.send_error_json(400, "mode: on, off, full or quiet")
                        return
                    ctx.events_mode = mode
                if query_param(query, "drop") == "1":
                    ctx.events_gen += 1
                obj = {"mode": ctx.events_mode, "listeners": ctx.events_listeners, "opened": ctx.events_opened}
            self.send_json(200, obj)

        def h_skip(self, path):
            _, _, query = self.path.partition("?")
            if query_param(query, "back") != "1":
                with ctx.lock:
                    ctx.player.advance()
                self.send_json(200, {"ok": True})
                return
            # Previous: one step back through Recently played.
            with ctx.lock:
                player = ctx.player
                if not player.playlist:
                    self.send_error_json(503, "no playlist is running")
                    return
                p = player.back()
                if p is None:
                    self.send_error_json(404, "nothing earlier")
                    return
                rel = card_path(p) if p.startswith("/") else None
                if rel is not None and ctx.fs.read_path(rel) is None:
                    player.recent_pending = -1
                    self.send_error_json(404, enoent(p))
                    return
                player.play_now(p)
            self.send_json(200, {"ok": True})

        def h_pause(self, path):
            with ctx.lock:
                ctx.player.set_paused(not ctx.player.paused)
                paused = ctx.player.paused
            self.send_json(200, {"ok": True, "paused": paused})

        def h_config_get(self, path):
            with ctx.lock:
                s = ctx.settings
                obj = {
                    "wifi_ssid": s["wifi_ssid"],
                    "wifi_pass_set": bool(s["wifi_pass"]),
                    "wifi_eap_user": s["wifi_eap_user"],
                    "wifi_eap_identity": s["wifi_eap_identity"],
                    "wifi_eap_ttls": s["wifi_eap_ttls"],
                    "brightness": s["brightness"],
                    "max_brightness": s["max_brightness"],
                    "dwell_min": s["dwell_min"],
                    "dwell_max": s["dwell_max"],
                    "shuffle": s["shuffle"],
                    "platforms": s["platforms"],
                    "set": s["set"],
                    "hostname": s["hostname"],
                    "tz": s["tz"],
                    "tz_name": s["tz_name"],
                    "transition": s["transition"],
                    "transition_ms": s["transition_ms"],
                    "auto_prepare": s["auto_prepare"],
                    "card_speed": s["card_speed"],
                    "network": s["network"],
                    "beta_updates": s["beta_updates"],
                    "follow": s["follow"],
                    "follow_host": s["follow_host"],
                    "follow_code_set": bool(s["follow_code"]),
                    "attract_set": s["attract_set"],
                    "attract": s["attract"],
                    "look": s["look"],
                    "glow": s["glow"],
                    "look_formula": s["look_formula"],
                    "boot_show": s["boot_show"],
                    "boot_formula": s["boot_formula"],
                    "panel_sync": s["panel_sync"],
                    "panel_split": s["panel_split"],
                    "formula_jit": s["formula_jit"],
                    "formula_arena": s["formula_arena"],
                    "api_key_set": bool(s["api_key"]),
                    "lat": s["lat"],
                    "lon": s["lon"],
                }
                self.panel_poll()
                obj.update(ctx.panel.fields())
            self.send_json(200, obj)

        def panel_poll(self):
            """A trial whose time is up reverts; a boot trial by a simulated
            restart. Caller holds ctx.lock."""
            if ctx.panel.poll():
                self.panel_restart()

        def panel_restart(self):
            """A restart to undo a boot trial: as POST /api/reboot."""
            ctx.restart("panel_trial")
            ctx.panel.boot()
            ctx.player.reset_boot()
            ctx.down_until = time.monotonic() + RESTART_SECS
            ctx.player.boot_time += RESTART_SECS

        def playlist_fields(self, index, index_ms) -> dict:
            """`"entries","index","index_ms","overrides"` for a
            reply that touched the playlist -- always the one actually
            playing (http.rs `applied_json`). Caller holds ctx.lock."""
            return {
                "entries": len(ctx.player.playlist),
                "index": index,
                "index_ms": index_ms,
                "overrides": ctx.player.overrides_count,
            }

        def json_body(self) -> bytes | None:
            """http.rs json_body: None means a 413 has been sent."""
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_JSON_BODY:
                self.rfile.read(length)  # keep the connection usable
                self.send_error_json(413, f"body is {length} B, the limit is {MAX_JSON_BODY} B")
                return None
            return self.read_body()

        def dir_scan(self, rel: str) -> None:
            """--strict: the FAT scan of `rel`'s parent that one open/stat costs."""
            if ctx.strict:
                parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
                n = 0
                for base in (ctx.fs.root_dir, ctx.fs.overlay_dir):
                    d = base / parent if base is not None else None
                    if d is not None and d.is_dir():
                        n += len(os.listdir(d))
                time.sleep(0.015 + 0.00015 * n)

        def h_config_put(self, path):
            raw = self.json_body()
            if raw is None:
                return
            try:
                patch = json.loads(raw) if raw else {}
            except json.JSONDecodeError as e:
                self.send_error_json(400, f"invalid JSON: {e}")
                return
            if not isinstance(patch, dict):
                self.send_error_json(400, "invalid JSON: expected a JSON object")
                return

            def type_ok(v, kind):
                if kind == "str":
                    return isinstance(v, str)
                if kind == "bool":
                    return isinstance(v, bool)
                if kind == "u8":
                    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 255
                if kind in ("u64", "u32"):
                    return isinstance(v, int) and not isinstance(v, bool) and v >= 0
                return False

            # (`formula_keep`, an older web app's: ignored as any key not here.)
            with ctx.lock:
                before = dict(ctx.settings)
                next_settings = dict(ctx.settings)
                for field, kind in FIELD_TYPES.items():
                    if field not in patch:
                        continue
                    v = patch[field]
                    if not type_ok(v, kind):
                        self.send_error_json(
                            400, f"invalid JSON: field '{field}' must be a {kind}"
                        )
                        return
                    if field in ("wifi_eap_user", "wifi_eap_identity"):
                        v = v.strip()
                        if len(v.encode()) > EAP_MAX_NAME:
                            self.send_error_json(400, f"{field} is at most {EAP_MAX_NAME} bytes")
                            return
                        if any(unicodedata.category(c) == "Cc" for c in v):
                            self.send_error_json(400, f"{field} must be one line, without control characters")
                            return
                    if field == "wifi_eap_ttls":
                        if v not in EAP_TTLS:
                            self.send_error_json(400, "wifi_eap_ttls must be mschapv2, mschap, pap or chap")
                            return
                    if field == "set" and (any(c in v for c in "/\\\0") or ".." in v):
                        self.send_error_json(400, "set must be a single path segment")
                        return
                    if field == "tz" and (not v.strip() or len(v.strip()) > 64 or "\0" in v):
                        self.send_error_json(
                            400, "tz must be a POSIX TZ string, e.g. GMT0IST,M3.5.0/1,M10.5.0"
                        )
                        return
                    if field == "tz_name" and len(v.encode()) > 64:
                        self.send_error_json(400, "tz_name is at most 64 bytes")
                        return
                    if field == "transition":
                        # Kind::from_name: case-insensitive, '-' for '_', "wipe" = wipe_left
                        v = v.strip().lower().replace("-", "_")
                        v = "wipe_left" if v == "wipe" else v
                        if v not in TRANSITIONS:
                            self.send_error_json(
                                400, "transition must be dissolve, wipe_left, wipe_right, wipe_down, wipe_up, blinds, push, fade or none")
                            return
                    if field == "transition_ms" and not TRANSITION_MS[0] <= v <= TRANSITION_MS[1]:
                        self.send_error_json(400, f"transition_ms must be {TRANSITION_MS[0]}..={TRANSITION_MS[1]}")
                        return
                    if field == "look":
                        v = "colour" if v == "color" else v
                        if v not in LOOKS:
                            self.send_error_json(400, "look must be colour, amber, red, green, blue or white")
                            return
                    if field == "glow" and v not in GLOWS:
                        self.send_error_json(400, "glow must be off, short or long")
                        return
                    if field in ("look_formula", "boot_formula") and v and not ctx.formulas:
                        self.send_error_json(400, f"{field}: {NO_FORMULAS}")
                        return
                    if field in ("look_formula", "boot_formula") and v and not is_formula_ref(v):
                        self.send_error_json(400, f"{field} must be \"\" or a Formula (@formula:<name>, /formulas/<name>.psi or @formula?psb=…)")
                        return
                    if field in ("look_formula", "boot_formula") and len(v.encode()) > LOOK_INLINE_MAX:
                        role = "as a look" if field == "look_formula" else "as the start-up show"
                        self.send_error_json(413, f"this formula is too long for the panel {role} ({len(v.encode())} B as sent; the limit is {LOOK_INLINE_MAX} B): save it and set it by name")
                        return
                    if field == "boot_formula" and v.startswith("@formula:~sent"):
                        self.send_error_json(400, "boot_formula: save the Formula first")
                        return
                    if field == "api_key" and v != "" and not API_KEY_RE.fullmatch(v):
                        self.send_error_json(400, "api_key must be 8..64 of A-Z a-z 0-9 . _ ~ - (or \"\" for none)")
                        return
                    if field == "boot_show" and v not in BOOT_SHOWS:
                        self.send_error_json(400, "boot_show must be off, short or full")
                        return
                    if field == "attract" and v != "":
                        self.send_error_json(400, ATTRACT_MESSAGE)
                        return
                    if field == "auto_prepare" and v not in AUTO_PREPARE:
                        self.send_error_json(400, "auto_prepare must be idle, always or off")
                        return
                    if field == "card_speed" and v not in CARD_SPEED:
                        self.send_error_json(400, "card_speed must be safe, fast or full")
                        return
                    if field == "network" and v not in NETWORK:
                        self.send_error_json(400, "network must be on or off")
                        return
                    if field == "follow_host":
                        v = v.strip()
                        if len(v) > 64 or any(c in v for c in "/ \0?#@"):
                            self.send_error_json(400, "follow_host must be a host name or address, optionally :port")
                            return
                    if field == "follow_code" and (len(v.encode()) > 64 or any(c in v for c in "\0\r\n")):
                        self.send_error_json(400, "follow_code is at most 64 bytes on one line")
                        return
                    if field == "hostname":
                        v = v.strip().lower()
                        if v != "" and not HOSTNAME_RE.fullmatch(v):
                            self.send_error_json(400, "hostname must be 1-32 lowercase letters, digits and hyphens, not starting or ending with a hyphen")
                            return
                        if v != "":
                            next_settings["hostname"] = v
                    elif field == "tz":
                        next_settings["tz"] = v.strip()
                    elif field in ("dwell_min", "dwell_max"):
                        next_settings[field] = max(1, v)
                    else:
                        next_settings[field] = v

                # The location: "lat" and "lon" together, both numbers
                # (rounded to 0.01°) or both null (cleared).
                if "lat" in patch or "lon" in patch:
                    if ("lat" in patch) != ("lon" in patch):
                        self.send_error_json(400, "lat and lon go together: both numbers, or both null to clear")
                        return
                    la, lo = patch["lat"], patch["lon"]
                    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                    if la is None and lo is None:
                        next_settings["lat"] = next_settings["lon"] = None
                    elif not (num(la) and num(lo)):
                        self.send_error_json(400, "lat and lon must be numbers (degrees), or both null to clear")
                        return
                    elif abs(la) > 90 or abs(lo) > 180:
                        self.send_error_json(400, "lat must be -90..=90 and lon -180..=180")
                        return
                    else:
                        next_settings["lat"], next_settings["lon"] = round(la, 2), round(lo, 2)

                # "attract_set" is null-or-string, so it is not in
                # FIELD_TYPES; validated the same way as "set" below.
                if "attract_set" in patch:
                    av = patch["attract_set"]
                    if av is not None and not isinstance(av, str):
                        self.send_error_json(400, "invalid JSON: field 'attract_set' must be a string or null")
                        return
                    if isinstance(av, str) and (any(c in av for c in "/\\\0") or ".." in av):
                        self.send_error_json(400, "attract_set must be a single path segment")
                        return
                    next_settings["attract_set"] = av

                if next_settings["wifi_eap_user"] and len(next_settings["wifi_pass"].encode()) > EAP_MAX_PASS:
                    self.send_error_json(400, "with wifi_eap_user, wifi_pass is at most 128 bytes")
                    return
                if next_settings["dwell_max"] < next_settings["dwell_min"]:
                    self.send_error_json(400, "dwell_max must be >= dwell_min")
                    return
                # The saved RePlayOS code is for the saved address: a new
                # address without a code of its own forgets it (http.rs, M1).
                if "follow_host" in patch and "follow_code" not in patch and \
                        next_settings["follow_host"].strip().lower() != before["follow_host"].strip().lower():
                    next_settings["follow_code"] = ""

                # A name another device answers to is refused, nothing
                # saved (http.rs asks the network worker last, before the
                # main task's checks).
                if next_settings["hostname"] != before["hostname"]:
                    by = name_check(next_settings["hostname"])
                    if by:
                        name = next_settings["hostname"]
                        self.send_json(409, {"error": f"name taken: {name}.local already answers from {by}",
                                             "name": name, "by": by})
                        return

                # WiFi takes effect after a reboot; a new hostname at once
                # (status `hostname`/`mdns` read the saved one).
                reboot_required = any(next_settings[k] != before[k] for k in (
                    "wifi_ssid", "wifi_pass", "wifi_eap_user", "wifi_eap_identity", "wifi_eap_ttls", "network"))
                needs_reindex = (
                    next_settings["platforms"] != before["platforms"]
                    or next_settings["set"] != before["set"]
                    or next_settings["shuffle"] != before["shuffle"]
                )

                # A new set must open before anything is saved ("" always
                # passes: it is filelist.txt). The obsolete one never does.
                if next_settings["set"] != before["set"] and next_settings["set"].lower() == OBSOLETE_SET:
                    self.send_error_json(404, SET_NOT_FOUND)
                    return
                if next_settings["set"] != before["set"] and next_settings["set"]:
                    if ctx.fs.read_path(ctx.player.resolve(next_settings["set"])) is None:
                        self.send_error_json(404, SET_NOT_FOUND)
                        return

                # A platform filter that would leave the playlist empty is
                # refused, nothing saved (main.rs builds it first).
                plats = platform_list(next_settings["platforms"])
                if needs_reindex and plats and (
                        next_settings["platforms"] != before["platforms"] or next_settings["set"] != before["set"]):
                    rule_set = ctx.schedule.rule_set
                    rel = ctx.player.resolve(rule_set if rule_set is not None else next_settings["set"])
                    lines = ctx.fs.read_lines(rel)
                    if lines is not None and not any(matches_platforms(l.strip(), plats) for l in lines if l.strip()):
                        self.send_error_json(400, f'no GIFs in the playlist match the platform filter "{next_settings["platforms"].strip()}"; nothing was saved')
                        return

                pair, err = resolve_brightness(
                    before["brightness"], before["max_brightness"],
                    patch.get("brightness"), patch.get("max_brightness"))
                if err:
                    self.send_error_json(400, err)
                    return
                next_settings["brightness"], next_settings["max_brightness"] = pair

                # Same rule for "attract_set" when it changes and is non-empty.
                if next_settings["attract_set"] != before["attract_set"] and next_settings["attract_set"]:
                    if next_settings["attract_set"].lower() == OBSOLETE_SET:
                        self.send_error_json(404, SET_NOT_FOUND)
                        return
                    if ctx.fs.read_path(ctx.player.resolve(next_settings["attract_set"])) is None:
                        self.send_error_json(404, SET_NOT_FOUND)
                        return

                # Panel timing (http.rs: an object is a trial, null the
                # defaults, panel_confirm keeps / undoes).
                panel_op = None
                if "panel" in patch or "panel_confirm" in patch:
                    pc = patch.get("panel_confirm")
                    if pc is not None and not isinstance(pc, bool):
                        self.send_error_json(400, "invalid JSON: field 'panel_confirm' must be a boolean")
                        return
                    if "panel" in patch and patch["panel"] is None:
                        panel_op = ("save", None)
                    elif "panel" in patch:
                        if pc is False:
                            self.send_error_json(400, "panel_confirm false undoes a trial: send it without panel")
                            return
                        pp, err = panel_patch(patch["panel"])
                        if err:
                            self.send_error_json(400, err)
                            return
                        panel_op = ("save", pp) if pc else ("try", pp)
                    elif pc is not None:
                        panel_op = ("confirm",) if pc else ("revert",)
                    self.panel_poll()
                    if panel_op == ("confirm",) and not ctx.panel.trial:
                        self.send_error_json(409, "no panel trial is running (it may have ended)")
                        return

                # A settings change ends the panel test (main.rs, before
                # anything applies).
                ctx.panel.test = None
                # Settings are "saved" now, like the firmware saves to NVS
                # before the rebuild. One update(), never clear() first:
                # next_settings has every key, and some readers (the API key
                # check every request makes, before any handler) look
                # without the lock: an empty moment between the two was a
                # KeyError, a 500, to a request that came in just then.
                if next_settings["hostname"] != before["hostname"]:
                    ctx.hostname_was = before["hostname"]  # httpd::set_names: the old name follows
                ctx.settings.update(next_settings)
                card_speed_applied = None
                if "card_speed" in patch:
                    apply_card_speed(ctx)
                    card_speed_applied = "now" if ctx.sd_state not in ("none", "stuck") else "at_mount"

                if needs_reindex:
                    manifest_rel = ctx.player.resolve(ctx.settings["set"])
                    if ctx.fs.read_lines(manifest_rel) is None:
                        ctx.player.rebuild_playlist()  # -> unavailable, empty
                        fs_path = "/sdcard/" + manifest_rel
                        print(
                            f"!!! mock-device: settings saved, but {fs_path} does not "
                            f"exist -- the active manifest/set is now broken until it "
                            f"is created or the config is changed again !!!",
                            file=sys.stderr,
                        )
                        self.send_error_json(500, f"opening {fs_path}: No such file or directory (os error 2)")
                        return
                    index_ms = random.randint(50, 300)
                    time.sleep(index_ms / 1000.0)
                    ctx.player.rebuild_playlist()
                    index = "built"
                else:
                    index = None
                    index_ms = 0
                # tz/tz_name affect local time -> which schedule rule (if
                # any) is in force right now.
                ctx.schedule.evaluate()
                fields = self.playlist_fields(index, index_ms)
                restart_now = False
                if panel_op:
                    if panel_op[0] == "try":
                        ctx.panel.try_(panel_op[1])
                    elif panel_op[0] == "save":
                        ctx.panel.save(panel_op[1])
                    elif panel_op[0] == "confirm":
                        ctx.panel.confirm()
                    else:
                        restart_now = ctx.panel.revert()
                    reboot_required = reboot_required or ctx.panel.restart_needed()
                panel_fields = ctx.panel.fields()
                if restart_now:
                    self.panel_restart()

            extra = {"card_speed_applied": card_speed_applied} if card_speed_applied else {}
            self.send_json(200, {"ok": True, **fields, **extra,
                                 "brightness": ctx.settings["brightness"],
                                 "max_brightness": ctx.settings["max_brightness"],
                                 "reboot_required": reboot_required, **panel_fields})

        def h_reindex(self, path):
            with ctx.lock:
                index_ms = random.randint(50, 300)
                time.sleep(index_ms / 1000.0)
                manifest_rel = ctx.player.manifest_rel()
                if ctx.fs.read_lines(manifest_rel) is not None:
                    ctx.fs.write_bytes(manifest_rel + ".idx", b"MOCKIDX1\n")
                ctx.player.rebuild_playlist()
                fields = self.playlist_fields("built", index_ms)
            self.send_json(200, {"ok": True, **fields})

        def h_overrides_get(self, path):
            _, _, query = self.path.partition("?")
            set_ = query_param(query if "?" in self.path else None, "set")
            if set_ is None:
                set_ = ""
            if any(c in set_ for c in "/\\\0") or ".." in set_:
                self.send_error_json(400, "set must be a single path segment")
                return
            with ctx.lock:
                manifest_rel = ctx.player.resolve(set_)
                meta_map = parse_meta_text_for(ctx.fs, manifest_rel)
            overrides = []
            for gif_path, ov in meta_map.items():
                o = {"path": gif_path}
                if "w" in ov:
                    o["w"] = num_json(ov["w"])
                if "dwell" in ov:
                    o["dwell"] = ov["dwell"]
                elif "dwell_x" in ov:
                    o["dwell_x"] = num_json(ov["dwell_x"])
                if "loops" in ov:
                    o["loops"] = ov["loops"]
                overrides.append(o)
            self.send_json(200, {"set": set_, "playlist": "/" + manifest_rel, "overrides": overrides})

        def h_schedule_get(self, path):
            with ctx.lock:
                doc = ctx.schedule.get_doc()
            self.send_json(200, doc)

        def h_schedule_put(self, path):
            length = int(self.headers.get("Content-Length") or 0)
            if length > SCHEDULE_MAX:
                self.rfile.read(length)
                self.send_error_json(413, f"schedule is {length} B, the limit is {SCHEDULE_MAX} B")
                return
            raw = self.read_body()
            try:
                body = json.loads(raw) if raw.strip() else {}
            except json.JSONDecodeError as e:
                self.send_error_json(400, f"invalid schedule JSON: {e}")
                return
            with ctx.lock:
                err = ctx.schedule.validate_and_set(body)
                if err is not None:
                    code, msg = err
                    if isinstance(msg, dict):
                        self.send_json(code, msg)
                    else:
                        self.send_error_json(code, msg)
                    return
                doc = ctx.schedule.doc
                rules_n = len((doc or {}).get("rules") or [])
                night_present = (doc or {}).get("night") is not None
            self.send_json(200, {"ok": True, "rules": rules_n, "night": night_present})

        def h_wake(self, path):
            raw = self.json_body()
            if raw is None:
                return
            try:
                req = json.loads(raw) if raw else {}
            except json.JSONDecodeError as e:
                self.send_error_json(400, f"invalid JSON: {e}")
                return
            minutes = req.get("minutes") if isinstance(req, dict) else None
            if not isinstance(minutes, int) or isinstance(minutes, bool) or not (0 <= minutes <= WAKE_MAX_MINUTES):
                self.send_error_json(400, f"minutes is at most {WAKE_MAX_MINUTES}")
                return
            with ctx.lock:
                ctx.schedule.wake(minutes)
                wake_until = ctx.schedule.wake_until_str()
            self.send_json(200, {"ok": True, "minutes": minutes, "wake_until": wake_until})

        # -- Remote control (--connect; firmware src/connect/api.rs) ---------------

        def h_cx_get(self, path):
            with ctx.lock:
                body = connect_json(ctx.connect)
                slow = ctx.connect.get("slow_get", 0)
            # (An answer made now, sent late: a read in flight across a POST.)
            if slow:
                with ctx.lock:
                    ctx.connect["in_flight"] = ctx.connect.get("in_flight", 0) + 1
                time.sleep(slow / 1000)
                with ctx.lock:
                    ctx.connect["in_flight"] -= 1
            self.send_json(200, body)

        def h_cx_put(self, path):
            raw = self.json_body()
            if raw is None:
                return
            try:
                req = json.loads(raw)
            except json.JSONDecodeError:
                req = None
            ok = isinstance(req, dict) and req and set(req) <= {"enabled", "name"} \
                and ("enabled" not in req or type(req["enabled"]) is bool) and ("name" not in req or isinstance(req["name"], str))
            name = None
            if ok and "name" in req:
                name = CX_INVISIBLE.sub("", req["name"]).strip()
                ok = len(name) <= 32 and len(name.encode()) <= 128
            if not ok:
                self.send_error_json(400, 'the body is {"enabled": true|false} and/or {"name": "..."} (32 characters at most)')
                return
            with ctx.lock:
                cx = ctx.connect
                if "enabled" in req:
                    if req["enabled"] and not cx["enabled"]:
                        cx["opened"] += 1
                    if not req["enabled"]:
                        cx["pairing"] = None
                    cx["enabled"] = req["enabled"]
                    cx["since"] = time.monotonic()
                if name is not None:
                    cx["name"] = name
                self.send_json(200, connect_json(cx))

        def h_cx_pair(self, path):
            qr = query_param(self.path.partition("?")[2], "qr") == "1"
            self.drain()
            with ctx.lock:
                cx = ctx.connect
                if not cx["enabled"]:
                    self.send_error_json(409, "Remote control is off: switch it on first")
                    return
                secret = "".join(random.choice("abcdefghijklmnopqrstuvwxyz234567") for _ in range(20))
                dark = bool(cx.get("dark", 0))
                qr = qr and not dark
                cx["pairing"] = {"until": time.monotonic() + CX_PAIR_S, "qr": qr, "secret": secret}
                cx["registered"] = True
                self.send_json(200, {"link": "https://opendmd.dev/c#" + secret, "expires_s": CX_PAIR_S, "qr": qr, "dark": dark,
                                     "online": bool(cx.get("online", 1))})

        def h_cx_unpair(self, path):
            with ctx.lock:
                ctx.connect["pairing"] = None
                self.send_json(200, connect_json(ctx.connect))

        def h_cx_forget(self, path):
            self.drain()
            with ctx.lock:
                cx = ctx.connect
                cx["controllers"], cx["pairing"] = [], None
                self.send_json(200, connect_json(cx))

        def h_cx_remove(self, path):
            k = path[len("/api/connect/controllers/"):]
            with ctx.lock:
                cx = ctx.connect
                left = [c for c in cx["controllers"] if c["k"] != k]
                if len(left) == len(cx["controllers"]):
                    self.send_error_json(404, "no such controller")
                    return
                cx["controllers"] = left
                self.send_json(200, connect_json(cx))

        def h_follow_test(self, path):
            raw = self.json_body()
            if raw is None:
                return
            try:
                req = json.loads(raw) if raw else {}
            except json.JSONDecodeError as e:
                self.send_error_json(400, f"invalid JSON: {e}")
                return
            if not isinstance(req, dict):
                self.send_error_json(400, "invalid JSON: expected a JSON object")
                return
            with ctx.lock:
                saved_host = ctx.settings["follow_host"]
                saved_code = ctx.settings["follow_code"]
            host_in = req.get("host")
            host = host_in.strip() if isinstance(host_in, str) and host_in.strip() else saved_host
            code_in = req.get("code")
            # The saved code goes only to the saved address (http.rs, M1).
            same = host.strip().lower() == saved_host.strip().lower()
            if not isinstance(code_in, str) and saved_code and not same:
                self.send_error_json(400, "a new address needs its NET CONTROL code")
                return
            code = code_in if isinstance(code_in, str) else saved_code if same else ""
            if not host:
                self.send_json(200, {"ok": False, "reachable": False, "error": "no host"})
                return
            h, p = follow_split_host_port(host)
            try:
                vstatus, vdata = follow_http_get(h, p, "/api/v1/get_version", timeout=3.0)
            except Exception as e:  # noqa: BLE001 - any connect/timeout/protocol failure is "no answer"
                why = "name not found" if isinstance(e, socket.gaierror) else "no answer"
                self.send_json(200, {"ok": False, "reachable": False, "error": why})
                return
            if vstatus != 200:
                self.send_json(200, {"ok": False, "reachable": True, "error": f"get_version: HTTP {vstatus}"})
                return
            try:
                version = str(json.loads(vdata.decode("utf-8")).get("version", ""))
            except Exception:  # noqa: BLE001 - a malformed get_version reply just leaves the version blank
                version = ""
            error = None
            view = system = game = ""
            sstatus = 0
            try:
                sstatus, sdata = follow_http_get(h, p, "/api/v1/get_status", token=code, timeout=3.0)
            except Exception:  # noqa: BLE001 - get_status failing after get_version succeeded is still "reachable"
                sstatus, error = 0, "no answer"
            else:
                if sstatus == 401:
                    error = "401 (wrong code)"
                elif sstatus != 200:
                    error = f"HTTP {sstatus}"
                else:
                    try:
                        body = json.loads(sdata.decode("utf-8"))
                        view = str(body.get("view", ""))
                        system = str(body.get("system", ""))
                        game = clean_game_name(body.get("game_name") or "")
                    except Exception:  # noqa: BLE001 - a malformed reply is "bad reply", not a crash
                        error = "bad reply"
            self.send_json(200, {
                "ok": error is None, "reachable": True, "version": version, "status": sstatus,
                "view": view, "system": system, "game": game, "error": error,
            })

        def h_panel_test(self, path):
            """POST /api/panel/test (opendmd_core::panel_test): start or stop
            the A/B test. The mock has no panel: only the state and the
            replies (a 409 during a trial; ended by a stop, a config PUT or
            PANEL_TEST_S)."""
            raw = self.json_body()
            if raw is None:
                return
            try:
                req = json.loads(raw)
            except json.JSONDecodeError as e:
                self.send_error_json(400, f"invalid JSON: {e}")
                return
            if not isinstance(req, dict) or set(req) - {"setting", "stop"}:
                self.send_error_json(400, "invalid JSON: unknown field, expected `setting` or `stop`")
                return
            st, stop = req.get("setting"), req.get("stop")
            if st is None and stop is True:
                with ctx.lock:
                    ctx.panel.test = None
                self.send_json(200, {"ok": True})
                return
            if not isinstance(st, str) or stop not in (None, False):
                self.send_error_json(400, 'send {"setting":"clk_phase"|"latch_blanking"} or {"stop":true}')
                return
            if st not in ("clk_phase", "latch_blanking"):
                self.send_error_json(400, "setting must be clk_phase or latch_blanking")
                return
            with ctx.lock:
                self.panel_poll()
                why = ("a panel trial is running: keep or undo it first" if ctx.panel.trial
                       else "A panel change is waiting for a restart: restart or undo it first" if ctx.panel.staged
                       else "this driver chip always uses the rising edge: test latch_blanking instead"
                       if st == "clk_phase" and ctx.panel.running["driver"] in ("mbi5124", "dp3246") else None)
                if why:
                    self.send_error_json(409, why)
                    return
                ctx.panel.test = {"setting": st, "until": time.monotonic() + PANEL_TEST_S}
                a, b = ctx.panel.test_variants(st, ctx.panel.running)
            self.send_json(200, {"ok": True, "setting": st, "a": a, "b": b, "left_s": PANEL_TEST_S})

        def h_play(self, path):
            raw = self.json_body()
            if raw is None:
                return
            try:
                req = json.loads(raw)
            except json.JSONDecodeError as e:
                self.send_error_json(400, f"invalid JSON: {e}")
                return
            p = req.get("path") if isinstance(req, dict) else None
            if not isinstance(p, str):
                self.send_error_json(400, "invalid JSON: missing field `path`")
                return
            # A build without Formulas (http.rs: a 501 that says so).
            if not ctx.formulas and (is_formula_ref(p) or req.get("over") is True or req.get("live") is True):
                self.send_error_json(501, NO_FORMULAS)
                return
            if req.get("live") is True and not (p.startswith("@formula?") or p.startswith("@formula:")):
                self.send_error_json(400, "\"live\" is only for a formula (@formula?psb=…)")
                return
            if req.get("over") is True:
                # The editor's formula over the file on screen, until the
                # playlist moves on ("" takes it off).
                if p and not is_formula_ref(p):
                    self.send_error_json(400, "\"over\" is only for a formula (@formula?psb=…), or \"\" to take it off")
                    return
                if len(p.encode()) > INLINE_MAX:
                    self.send_error_json(413, f"this formula is too long for the panel ({len(p.encode())} B as sent; the limit is {INLINE_MAX} B)")
                    return
                if p.startswith("@formula:") and live_parse(p) is None:
                    self.send_error_json(404, SENT_GONE if p.partition("?")[0] == SENT else NO_SUCH_FORMULA)
                    return
                with ctx.lock:
                    if not p:
                        ctx.player.over = None
                    elif not ctx.player.playlist:
                        self.send_error_json(503, "no playlist is running")
                        return
                    elif req.get("live") is True and not ctx.player.over_on():
                        self.send_error_json(409, "no formula is on the panel now")
                        return
                    else:
                        ctx.player.over = (p, ctx.player.ordinal)
                self.send_json(200, {"ok": True, "path": p, "over": True})
                return
            if p.startswith("@fx:"):
                self.send_error_json(415, RETIRED_FX_MESSAGE)
                return
            if is_retired_live(p):
                self.send_error_json(415, RETIRED_LIVE_MESSAGE)
                return
            if p.startswith("@"):
                # A virtual file: drawn by the player, no file lookup.
                formula = p.startswith("@formula?") or p.startswith("@formula:")
                if formula and len(p.encode()) > INLINE_MAX:
                    self.send_error_json(413, f"this formula is too long for the panel ({len(p.encode())} B as sent; the limit is {INLINE_MAX} B)")
                    return
                if p.startswith("@formula:") and live_parse(p) is None:
                    self.send_error_json(404, SENT_GONE if p.partition("?")[0] == SENT else NO_SUCH_FORMULA)
                    return
                if not is_live(p):
                    self.send_error_json(415, f"{p[:96]}: not a playable file")
                    return
                with ctx.lock:
                    if not ctx.player.playlist:
                        self.send_error_json(503, "no playlist is running")
                        return
                    live = req.get("live") is True
                    if formula and ctx.player.retunes(live):
                        ctx.player.retune(p)
                    elif live:
                        self.send_error_json(409, "no formula is on the panel now")
                        return
                    else:
                        ctx.player.play_now(p)
                    if not live:
                        ctx.player.sent = ctx.player.ordinal
                self.send_json(200, {"ok": True, "path": p})
                return
            psi_file = bool(FORMULA_FILE_RE.match(p))
            on_card = p.partition("?")[0] if psi_file else p
            rel = card_path(on_card) if on_card.startswith("/") else None
            if rel is None:
                self.send_error_json(400, "path must be card-absolute and stay on the card")
                return
            with ctx.lock:
                if not ctx.player.playlist:
                    self.send_error_json(503, "no playlist is running")
                    return
                self.dir_scan(rel)
                fpath = ctx.fs.read_path(rel)
                if fpath is None:
                    self.send_error_json(404, enoent(p))
                    return
                with open(fpath, "rb") as f:
                    magic = f.read(4)
                if magic[:4] != b"GIF8" and not psi_file:
                    self.send_error_json(415, f"{p}: not a GIF file")
                    return
                ctx.player.play_now(p)
                ctx.player.sent = ctx.player.ordinal
            self.send_json(200, {"ok": True, "path": p})

        def h_play_formula(self, path):
            """http.rs /api/play/formula: the compiled Formula as the body,
            held as the sent one and played as `@formula:~sent?…`."""
            if not ctx.formulas:
                self.read_body()
                self.send_error_json(501, NO_FORMULAS)
                return
            if self.headers.get("Content-Type") != "application/octet-stream":
                self.read_body()
                self.send_error_json(415, "Content-Type must be application/octet-stream")
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > FORMULA_FILE_MAX:
                self.rfile.read(length)
                self.send_error_json(413, "this formula is too long for the panel (16,384 B compiled at most)")
                return
            _, _, query = self.path.partition("?")
            q = urllib.parse.parse_qs(query)
            live, over = q.get("live") == ["1"], q.get("over") == ["1"]
            opts = "&".join(f"{k}={q[k][0]}" for k in ("a", "b", "c", "fps")
                            if k in q and len(q[k][0]) <= 12 and re.fullmatch(r"[0-9.-]*", q[k][0]))
            p = SENT + ("?" + opts if opts else "")
            SENT_PSB[0] = None
            body = self.read_body()
            if not body or len(body) < length:
                self.send_error_json(400, "the body is the compiled Formula (Content-Length bytes)")
                return
            if psb_info(body) is None:
                self.send_error_json(400, "this is not a Formula compiled for this display")
                return
            with ctx.lock:
                if not ctx.player.playlist:
                    self.send_error_json(503, "no playlist is running")
                    return
                if over:
                    if live and not ctx.player.over_on():
                        self.send_error_json(409, "no formula is on the panel now")
                        return
                    SENT_PSB[0], SENT_CRC[0] = body, zlib.crc32(body)
                    ctx.player.over = (p, ctx.player.ordinal)
                    self.send_json(200, {"ok": True, "path": p, "over": True})
                    return
                if ctx.player.retunes(live):
                    SENT_PSB[0], SENT_CRC[0] = body, zlib.crc32(body)
                    ctx.player.retune(p)
                elif live:
                    self.send_error_json(409, "no formula is on the panel now")
                    return
                else:
                    SENT_PSB[0], SENT_CRC[0] = body, zlib.crc32(body)
                    ctx.player.play_now(p)
                if not live:
                    ctx.player.sent = ctx.player.ordinal
            self.send_json(200, {"ok": True, "path": p})

        def formula_file_title(self, p: str) -> str:
            """A card Formula's `name "…"` line (the engine reports it once
            the file is read), else its stem."""
            file = p.partition("?")[0]
            rel = card_path(file)
            fpath = ctx.fs.read_path(rel) if rel else None
            n = declared_name(fpath.read_text(errors="replace")) if fpath else None
            n = "".join(c for c in n or "" if c.isprintable())[:60]
            return n if n.strip() else stem_title(file.rsplit("/", 1)[-1][:-4])

        def h_stat(self, path):
            _, _, query = self.path.partition("?")
            card = query_param(query if "?" in self.path else None, "path")
            if card is None:
                self.send_error_json(400, "path= required")
                return
            if not card.startswith("/"):
                self.send_error_json(400, "path must be card-absolute")
                return
            rel = card_path(card)
            if rel is None:
                self.send_error_json(400, "path escapes the card")
                return
            obj = {"path": card, "exists": False, "size": None, "is_dir": False}
            if not rel.strip("/"):
                obj.update(exists=True, is_dir=True)
            else:
                rel = rel.rstrip("/")
                self.dir_scan(rel)
                fpath = ctx.fs.read_path(rel)
                if fpath is not None:
                    obj.update(exists=True, size=fpath.stat().st_size)
                elif rel not in ctx.fs.tombstones and ctx.fs.is_dir(rel):
                    obj.update(exists=True, is_dir=True)
            self.send_json(200, obj)

        def h_cache(self, path):
            _, counting, count_ms = ctx.cache.snapshot()
            with ctx.lock:
                total = len(ctx.player.playlist)
                prepared = ctx.auto.prepared()
                auto = ctx.auto.fields()
            self.send_json(200, {
                "total": total,
                "prepared": prepared,
                "state": "counting" if counting else "ready",
                "count_ms": count_ms,
                "auto": auto,
            })

        def h_cache_list(self, path):
            paths = ctx.fs.cache_files()
            self.send_json(200, {"paths": paths, "count": len(paths)})

        def forget_copy(self, gif: str) -> bool:
            copy = cache_path(gif)
            if copy is None:
                return False
            removed = ctx.fs.read_path(copy.lstrip("/")) is not None and ctx.fs.delete(copy.lstrip("/"))
            if removed:
                ctx.cache.invalidate()
                ctx.player.delays.clear()
            return removed

        def h_cache_forget(self, path):
            raw = self.json_body()
            if raw is None:
                return
            try:
                req = json.loads(raw)
            except json.JSONDecodeError as e:
                self.send_error_json(400, f"invalid JSON: {e}")
                return
            p = req.get("path") if isinstance(req, dict) else None
            if not isinstance(p, str):
                self.send_error_json(400, "invalid JSON: missing field `path`")
                return
            if card_path(p) is None or cache_path(p) is None:
                self.send_error_json(400, "path must be a card-absolute /gifs/….gif")
                return
            removed = self.forget_copy(p)
            self.send_json(200, {"ok": True, "path": p, "removed": removed})

        # /cache/.failed: `path<TAB>reason` a line, the GIFs that can never
        # be prepared (the firmware's cache builder writes it; the mock's
        # simulated builder does not).
        def h_cache_failed_get(self, path):
            fp = ctx.fs.read_path(FAILED_REL)
            rows = []
            if fp is not None:
                for line in fp.read_text(encoding="utf-8", errors="replace").split("\n"):
                    gif, _, why = line.partition("\t")
                    if gif.strip():
                        rows.append({"path": gif.strip(), "reason": why.strip()})
            self.send_json(200, rows)

        def h_cache_failed_delete(self, path):
            with ctx.lock:
                cleared = ctx.fs.read_path(FAILED_REL) is not None and ctx.fs.delete(FAILED_REL)
            ctx.cache.invalidate()
            self.send_json(200, {"ok": True, "cleared": bool(cleared)})

        def h_cache_failed_post(self, path):
            raw = self.json_body()
            if raw is None:
                return
            try:
                req = json.loads(raw)
            except json.JSONDecodeError as e:
                self.send_error_json(400, f"invalid JSON: {e}")
                return
            p = req.get("path") if isinstance(req, dict) else None
            why = req.get("reason", "") if isinstance(req, dict) else ""
            if not isinstance(p, str) or not isinstance(why, str):
                self.send_error_json(400, "invalid JSON: missing field `path`")
                return
            if card_path(p) is None or cache_path(p) is None:
                self.send_error_json(400, "path must be a card-absolute /gifs/….gif")
                return
            why = " ".join(why.split())[:200]
            with ctx.lock:
                fp = ctx.fs.read_path(FAILED_REL)
                old = fp.read_bytes() if fp is not None else b""
                known = {l.split(b"\t")[0].strip().lower() for l in old.split(b"\n")}
                added = p.encode().lower() not in known
                if added:
                    if old and not old.endswith(b"\n"):
                        old += b"\n"
                    ctx.fs.write_bytes(FAILED_REL, old + f"{p}\t{why}\n".encode())
            if added and plays_original(why):
                ctx.cache.invalidate()  # counted as done: a recount
            self.send_json(200, {"ok": True, "path": p, "added": added})

        def h_name_check(self, path):
            _, _, query = self.path.partition("?")
            raw = query_param(query if "?" in self.path else None, "name")
            if raw is None:
                self.send_error_json(400, "name= required")
                return
            name = raw.strip().lower()
            valid = bool(HOSTNAME_RE.fullmatch(name))
            if not valid:
                taken, by = None, None
            elif name == ctx.settings["hostname"]:
                taken, by = False, None
            else:
                by = name_check(name)
                taken = by is not None
            self.send_json(200, {"name": name, "valid": valid, "taken": taken, "by": by})

        def h_wifi_scan(self, path):
            time.sleep(1.5)
            self.send_json(200, WIFI_SCAN_RESULTS)

        def h_www_get(self, path):
            self.send_json(200, {**www_info(ctx.www_root, ctx.www_pushed), "staged": ctx.www_staged})

        def h_www_put(self, path):
            length_hdr = self.headers.get("Content-Length")
            length = int(length_hdr) if length_hdr else 0
            if length == 0:
                self.send_error_json(411, "Content-Length required")
                return
            if length > WWW_PARTITION_SIZE:
                # Drain the body so the connection stays usable.
                remaining = length
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                self.send_error_json(413, f"the pack is {length} B, the www partition is {WWW_PARTITION_SIZE} B")
                return
            # `staged` describes this attempt: null if refused at the header.
            ctx.www_staged = None
            data = self.rfile.read(length)
            if data[:4] != b"ODWP":
                self.send_error_json(400, "not a www pack: not a www pack (bad magic)")
                return
            total, vlen = int.from_bytes(data[8:12], "little"), data[18] if len(data) > 18 else 0
            if len(data) < 64 or total != length or vlen > 44:
                self.send_error_json(400, f"not a www pack: the header's length {total} is not the body's {length}")
                return
            if ctx.sd_state != "ok":
                self.send_error_json(503, "no card (or one that cannot be read): a web app update is staged on the card, insert one",
                                     {"Retry-After": "10"})
                return
            if not data[19] & 1:
                self.send_error_json(422, "not signed: this display takes only a release's web app pack (signed); "
                                          "the web app in flash is unchanged")
                return
            if zlib.crc32(data[64:]) != int.from_bytes(data[12:16], "little"):
                self.send_error_json(422, "CRC mismatch; the web app in flash is unchanged")
                return
            try:
                www_signature_check(data, ctx.ota_pub)
            except ValueError as e:
                self.send_error_json(422, f"{e}; the web app in flash is unchanged")
                return
            # The update, simulated: what is served stays the same, the
            # version reported becomes the pack header's (bytes 20..20+len).
            ctx.www_pushed = data[20:20 + vlen].decode("utf-8", "replace") or None
            ctx.www_staged = True
            self.send_json(200, {**www_info(ctx.www_root, ctx.www_pushed), "staged": ctx.www_staged})

        def h_firmware_get(self, path):
            with ctx.lock:
                card = ctx.sd_state == "ok"  # the firmware reads both off the card
                self.send_json(200, {"version": ctx.version, "build": f"{ctx.version} {ctx.variant}", "variant": ctx.variant,
                                     "layout": OTA_CURRENT[ctx.variant], "features": features(ctx), "flash_size": ctx.flash_size, "updater": {"version": "updater 2", "panel": True}, "pending": None, "last": ctx.fw_last if card else None,
                                     "log": ctx.fw_log if card else None})

        def h_firmware_put(self, path):
            length_hdr = self.headers.get("Content-Length")
            if not length_hdr:
                self.send_error_json(411, "Content-Length required")
                return
            length = int(length_hdr)
            factory = OTA_FACTORY_BYTES[ctx.variant]
            if length > OTA_HEADER_LEN + factory:
                self.drain()
                self.send_error_json(413, f"the bundle is {length} B, at most {OTA_HEADER_LEN + factory} B fits the firmware partition")
                return
            data = self.rfile.read(length)
            t0 = time.monotonic()
            try:
                version = ota_check(data, ctx.ota_pub, ctx.variant)
            except ValueError as e:
                self.send_error_json(422, str(e))
                return
            self.send_json(200, {"ok": True, "version": version, "rebooting": True})
            # The restart: the API is down for RESTART_SECS, then the player
            # "boots" the new firmware (uptime from zero, as after a reboot).
            n = length - OTA_HEADER_LEN
            took = 12.0 + n / 200_000 + (time.monotonic() - t0)
            with ctx.lock:
                old = ctx.version
                ctx.down_until = time.monotonic() + RESTART_SECS
                ctx.version = version
                ctx.fw_last = f"updater +{took:.1f} s: updated to {version} ({n} B, SHA-256 ok, image verified)"
                # The log's end as the firmware reports it (at most 1 KB,
                # whole lines): what the firmware and the updater appended.
                lines = [f"firmware {old}: staged {version} ({n} B), restarting into the updater",
                         "updater +0.4 s: OpenDMD updater 1 started",
                         "updater +0.5 s: panel up in 60 ms: default timing (NVS read), brightness 96, 120 Hz",
                         f"updater +{took - 1:.1f} s: written in {took - 2:.1f} s; verifying the image",
                         f"updater +{took:.1f} s: renamed the bundle to /update/done-{version}.bin",
                         ctx.fw_last]
                log = "\n".join((ctx.fw_log or "").splitlines() + lines)
                while len(log.encode()) > 1024 and "\n" in log:
                    log = log.split("\n", 1)[1]
                ctx.fw_log = log
                ctx.restart("firmware_update")
                ctx.player.reset_boot()
                ctx.player.boot_time += RESTART_SECS

        def h_card_format(self, path):
            """http.rs: `{"confirm":true}` (400 otherwise), only a card that
            mounts but cannot be read (409), 202; status `sd.formatting`
            for FORMAT_SECS, then the card reads."""
            body = self.json_body()
            if body is None:
                return
            try:
                req = json.loads(body or b"null")
            except ValueError as e:
                self.send_error_json(400, f"invalid JSON: {e}")
                return
            if not isinstance(req, dict) or req.get("confirm") is not True:
                self.send_error_json(400, 'send {"confirm":true}: everything on the card is erased')
                return
            with ctx.lock:
                sd = sd_fields(ctx)
                why = ("the card is being formatted already" if sd["formatting"]
                       else "no card to format" if not sd["mounted"]
                       else "the card can be read; only an unreadable card is formatted" if sd["readable"]
                       else None)
                if why is None:
                    ctx.format_until = time.monotonic() + FORMAT_SECS
                    ctx.format_error = None
            if why:
                self.send_error_json(409, why)
            else:
                self.send_json(202, {"ok": True, "formatting": True})

        def h_card_full_speed(self, path):
            """http.rs: forget the slow record and run the card at 40 MHz
            again (409 when `card_speed` is safe). ?test_errors=N is
            accepted and ignored: the mock's probe always comes back clean."""
            with ctx.lock:
                if ctx.settings["card_speed"] == "safe":
                    self.send_error_json(409, "card_speed is safe: the card always runs at the safe speed")
                    return
                ctx.sd_slow_record = False
                ctx.sd.update(probe="clean" if ctx.settings["card_speed"] == "fast" else ctx.sd["probe"])
                apply_card_speed(ctx)
                mounted = ctx.sd_state not in ("none", "stuck")
            self.send_json(200, {"ok": True, "applied": "now" if mounted else "at_mount",
                                 "clock_khz": 40000 if mounted else None})

        def h_reboot(self, path):
            query = self.path.partition("?")[2] or None
            with ctx.lock:
                ctx.restart("api_reboot")
                ctx.player.reset_boot()
                ctx.panel.boot()
                if query_param(query, "sd_fallback") == "clear":
                    ctx.sd_slow_record = False
                    ctx.sd.update(reboots=0, probe=None)
                    apply_card_speed(ctx)
                io = query_param(query, "sd_io_fail")
                if io and io.isdigit() and int(io) >= 3:
                    # The chain in one step: the failing boot, then the
                    # restart it causes.
                    ctx.sd_slow_record = True
                    # The transfer that failed last before the restart
                    # (firmware `sdhealth`: RTC memory), and the ring's note.
                    fault = {"op": "read", "cmd": 18, "sector": 40960, "count": 4,
                             "err": "ESP_ERR_TIMEOUT", "code": 263, "khz": 40000}
                    ctx.sd.update(reboots=min(ctx.sd["reboots"] + 1, 3), io_error=None, io_error_before=fault)
                    apply_card_speed(ctx)
                    ctx.restart("card_failure")
                    ctx.restarts[0]["where"] = "read CMD18 sector 40960 x4 at 40000 kHz: ESP_ERR_TIMEOUT"
                else:
                    ctx.sd.update(io_error=None, io_error_before=None)
            self.send_json(200, {"ok": True, "rebooting": True})

        def h_manifest_put(self, path):
            data = self.read_body()
            with ctx.lock:
                obj = self._install_manifest(MANIFEST_REL, data)
            self.send_json(200, obj)

        def write_delay(self) -> None:
            """--write-delay: a card write waits a random 0..MS ms first."""
            if ctx.write_delay:
                time.sleep(random.uniform(0, ctx.write_delay) / 1000)

        def h_sets_put(self, path):
            self.write_delay()
            path, _, _ = self.path.partition("?")
            name = percent_decode(path[len("/api/sets/"):])
            if not name or "/" in name or ".." in name:
                self.send_error_json(400, "set name must be a single path segment")
                return
            dest = f"{SETS_DIR}/{name}"
            if not dest.endswith(".txt"):
                dest += ".txt"
            data = self.read_body()
            with ctx.lock:
                obj = self._install_manifest(dest, data)
            self.send_json(200, obj)

        def _install_manifest(self, dest_rel: str, data: bytes) -> dict:
            """Caller holds ctx.lock."""
            idx_rel = dest_rel + ".idx"
            ctx.fs.delete(idx_rel)
            ctx.fs.write_bytes(dest_rel, data)
            active = ctx.player.manifest_rel() == dest_rel
            if active:
                index_ms = random.randint(50, 300)
                time.sleep(index_ms / 1000.0)
                ctx.fs.write_bytes(idx_rel, b"MOCKIDX1\n")
                ctx.player.rebuild_playlist()
                index = "built"
            else:
                index = None
                index_ms = 0
            return {"ok": True, "path": "/sdcard/" + dest_rel, **self.playlist_fields(index, index_ms)}

        def _meta_reply(self, meta_rel: str, manifest_rel: str, include_path: bool) -> dict:
            """A playlist's overrides file was written or removed. Caller
            holds ctx.lock. `index` is "built" only when the edited meta
            belongs to the playlist actually playing (which is always what
            `entries`/`overrides` describe)."""
            active = ctx.player.manifest_rel() == manifest_rel
            if active:
                index_ms = random.randint(30, 150)
                time.sleep(index_ms / 1000.0)
                ctx.player.rebuild_playlist()
                index = "built"
            else:
                index = None
                index_ms = 0
            obj: dict = {"ok": True}
            if include_path:
                obj["path"] = "/" + meta_rel
            obj.update(self.playlist_fields(index, index_ms))
            return obj

        def h_files_put(self, path):
            self.write_delay()
            path, _, _ = self.path.partition("?")
            rel = card_path(percent_decode(path[len("/api/files/"):]))
            if rel is None:
                self.send_error_json(400, "path escapes the card")
                return
            data = self.read_body()
            # `?new=1`: only if there is no such file (http.rs put_file).
            if query_param(self.path.partition("?")[2] if "?" in self.path else None, "new") == "1" and ctx.fs.read_path(rel) is not None:
                self.send_error_json(409, f"/{rel} exists")
                return
            if is_manifest_path(rel):
                with ctx.lock:
                    obj = self._install_manifest(rel, data)
                self.send_json(200, obj)
                return
            meta_manifest = meta_manifest_for(rel)
            if meta_manifest is not None:
                with ctx.lock:
                    ctx.fs.write_bytes(rel, data)
                    obj = self._meta_reply(rel, meta_manifest, include_path=True)
                self.send_json(200, obj)
                return
            written = ctx.fs.write_bytes(rel, data)
            if rel.lower().startswith(CACHE_DIR + "/"):
                ctx.cache.invalidate()
            elif cache_path("/" + rel) is not None:
                # cache_builder::drop_failed: a GIF written anew drops its
                # cache/.failed line (a failure, or "plays as it is").
                with ctx.lock:
                    fp = ctx.fs.read_path(FAILED_REL)
                    old = fp.read_bytes().split(b"\n") if fp is not None else []
                    keep = [l for l in old if l.split(b"\t")[0].strip().lower() != ("/" + rel).lower().encode()]
                    dropped = len(keep) < len(old)
                    if dropped:
                        ctx.fs.write_bytes(FAILED_REL, b"\n".join(keep))
                if dropped:
                    ctx.cache.invalidate()
            if rel.lower().startswith((CACHE_DIR + "/", "gifs/")):
                # A new copy (a smoothed one has more frames) or a replaced
                # GIF: what the simulated player plays changed.
                with ctx.lock:
                    ctx.player.delays.clear()
            self.send_json(200, {"ok": True, "path": "/" + rel, "bytes": written})

        def h_files_delete(self, path):
            self.write_delay()
            path, _, query = self.path.partition("?")
            rel = card_path(percent_decode(path[len("/api/files/"):]))
            if rel is None:
                self.send_error_json(400, "path escapes the card")
                return
            rel = rel.rstrip("/")
            if query_param(query or None, "recursive") in ("1", "true"):
                top = rel.split("/", 1)[0].lower()
                if top not in (CACHE_DIR, LEGACY_DIR):
                    self.send_error_json(400, "recursive delete is only for cache/ and odm/")
                    return
                if not ctx.fs.is_dir(rel) or rel in ctx.fs.tombstones:
                    self.send_error_json(404, enoent(rel))
                    return
                removed = ctx.fs.delete_tree(rel)
                if top == CACHE_DIR:
                    ctx.cache.invalidate()
                self.send_json(200, {"ok": True, "path": "/" + rel, "removed": removed, "done": True})
                return
            meta_manifest = meta_manifest_for(rel)
            if meta_manifest is not None:
                # A missing overrides file is fine either way.
                with ctx.lock:
                    ctx.fs.delete(rel)
                    obj = self._meta_reply(rel, meta_manifest, include_path=False)
                self.send_json(200, obj)
                return
            with ctx.lock:
                active_rel = ctx.player.manifest_rel()
                active_idx = active_rel + ".idx"
                if rel == active_rel or rel == active_idx:
                    self.send_error_json(409, "that is the active manifest; select another set first")
                    return
                if is_manifest_path(rel):
                    ctx.fs.delete(rel + ".idx")
                # An empty category under gifs/ goes too (http.rs); one with
                # files in it is a 409.
                if rel.lower().startswith("gifs/") and ctx.fs.is_dir(rel):
                    left = ctx.fs.listdir(rel) or []
                    if left:
                        self.send_error_json(409, f"{rel}: not empty")
                        return
                    # --root is never written when there is an overlay: the
                    # overlay's copy goes, the card's is tombstoned.
                    ov = ctx.fs.overlay_dir
                    if ov is not None and (ov / rel).is_dir():
                        shutil.rmtree(ov / rel)
                    if (ctx.fs.root_dir / rel).is_dir():
                        if ov is None:
                            (ctx.fs.root_dir / rel).rmdir()
                        else:
                            ctx.fs.tombstones.add(rel)
                    self.send_json(200, {"ok": True})
                    return
                existed = ctx.fs.delete(rel)
                ctx.player.delays.clear()
                # The look's Formula deleted: the look goes with it, and
                # the start-up show's (formula_look::file_changed).
                for key in ("look_formula", "boot_formula"):
                    named = ctx.settings.get(key) or ""
                    if existed and named.startswith("/") and named.partition("?")[0].lower() == "/" + rel.lower():
                        ctx.settings[key] = ""
                # A GIF takes its own Formula with it (files::remove_formula).
                own = gif_formula("/" + rel) if existed else None
                formula = None
                if own:
                    formula = "none"
                    for f in (own[1:-4] + ".psb", own[1:]):
                        if ctx.fs.read_path(f) is not None and ctx.fs.delete(f):
                            formula = "removed"
                if existed:
                    self.forget_copy("/" + rel)
                    if rel.lower().startswith(CACHE_DIR + "/"):
                        ctx.cache.invalidate()
            if existed:
                self.send_json(200, {"ok": True, **({"formula": formula} if formula else {})})
            else:
                self.send_error_json(404, enoent(rel))

        # POST /api/files/move {"from","to"}: http.rs `move_file`. Renames a
        # GIF under gifs/; its prepared copy moves to the new name's bucket
        # (a stale copy already there goes; one that cannot move is
        # removed), and its lines in /sets/.smooth and /cache/.failed follow.
        # Playlists and overrides are the client's.
        def h_files_move(self, path):
            raw = self.json_body()
            if raw is None:
                return
            try:
                req = json.loads(raw)
            except json.JSONDecodeError as e:
                self.send_error_json(400, f"invalid JSON: {e}")
                return
            src = req.get("from") if isinstance(req, dict) else None
            dst = req.get("to") if isinstance(req, dict) else None
            if not isinstance(src, str) or not isinstance(dst, str):
                self.send_error_json(400, "invalid JSON: missing field `from` or `to`")
                return

            def ok(p):
                return (p[:6].lower() == "/gifs/" and not any(c in p for c in "\t\r\n")
                        and card_path(p) is not None and cache_path(p) is not None)

            if not ok(src) or not ok(dst):
                self.send_error_json(400, "from and to must be card-absolute /gifs/….gif paths")
                return
            if src == dst:
                self.send_error_json(400, "from and to are the same")
                return
            srel, drel = src.lstrip("/"), dst.lstrip("/")
            with ctx.lock:
                fail = getattr(ctx, "fail_move", -1)
                if fail >= 0:
                    ctx.fail_move = fail - 1
                    if fail == 0:
                        self.send_error_json(404, src)
                        return
                if ctx.fs.read_path(srel) is None:
                    self.send_error_json(404, src)
                    return
                if srel.lower() != drel.lower() and ctx.fs.read_path(drel) is not None:
                    self.send_error_json(409, f"{dst} already exists")
                    return
                data = ctx.fs.read_path(srel).read_bytes()
                ctx.fs.write_bytes(drel, data)
                if srel != drel:
                    ctx.fs.delete(srel)
                old_c, new_c = cache_path(src).lstrip("/"), cache_path(dst).lstrip("/")
                if old_c.lower() != new_c.lower() and ctx.fs.read_path(new_c) is not None:
                    ctx.fs.delete(new_c)
                copy = "none"
                cp = ctx.fs.read_path(old_c)
                if cp is not None:
                    copy_bytes = cp.read_bytes()
                    ctx.fs.write_bytes(new_c, copy_bytes)
                    if old_c != new_c:
                        ctx.fs.delete(old_c)
                    copy = "moved"
                ctx.player.delays.clear()

                def rename_line(rel):
                    fp = ctx.fs.read_path(rel)
                    if fp is None:
                        return False
                    lines = fp.read_bytes().split(b"\n")
                    hit = False
                    for i, line in enumerate(lines):
                        head, tab, rest = line.partition(b"\t")
                        if head.strip().lower() == src.encode().lower():
                            lines[i] = dst.encode() + tab + rest
                            hit = True
                    if hit:
                        ctx.fs.write_bytes(rel, b"\n".join(lines))
                    return hit

                smooth = rename_line("sets/.smooth")
                failed = rename_line(FAILED_REL)
                # Its own Formula follows it (files::move_formula); one already at
                # the new name's place, with no GIF, is replaced.
                formula = "none"
                of, nf = gif_formula(src)[1:], gif_formula(dst)[1:]
                if ctx.fs.read_path(of) is not None and getattr(ctx, "formula_busy", 0) > 0:
                    # (GET /mock/formula-busy: the display was preparing it, the Formula stays.)
                    ctx.formula_busy -= 1
                    formula = "left"
                elif ctx.fs.read_path(of) is not None:
                    for o, n in ((of, nf), (of[:-4] + ".psb", nf[:-4] + ".psb")):
                        if o.lower() != n.lower() and ctx.fs.read_path(n) is not None:
                            ctx.fs.delete(n)
                        fp = ctx.fs.read_path(o)
                        if fp is not None:
                            b = fp.read_bytes()
                            ctx.fs.write_bytes(n, b)
                            if o != n:
                                ctx.fs.delete(o)
                    formula = "moved"
            ctx.cache.invalidate()
            self.send_json(200, {"ok": True, "from": src, "to": dst, "copy": copy,
                                 "smooth": smooth, "failed": failed, "formula": formula})

        def h_mock_www_cache(self, path):
            # GET /mock/www-cache?legacy=1|0 (mock only): the web app's files
            # served as 1.0.0-beta.13 did (max-age=3600 for pkg/ and the wasm,
            # no ETag), or as the firmware does now.
            q = self.path.partition("?")[2] if "?" in self.path else None
            v = query_param(q, "legacy")
            if v is not None:
                ctx.www_legacy = v == "1"
            self.send_json(200, {"legacy": getattr(ctx, "www_legacy", False)})

        def h_mock_fail_list(self, path):
            # GET /mock/fail-list?dir=<card dir>&n=N (mock only): the next N
            # listings of that directory are a 500 (a card read error).
            q = self.path.partition("?")[2] if "?" in self.path else None
            d, n = query_param(q, "dir"), query_param(q, "n")
            if not hasattr(ctx, "fail_list"):
                ctx.fail_list = {}
            if d is not None:
                ctx.fail_list[d.rstrip("/")] = int(n or 1)
            self.send_json(200, {"dirs": ctx.fail_list})

        def h_mock_refresh(self, path):
            # GET /mock/refresh?hz=N (mock only): `refresh_hz` in /api/status.
            q = self.path.partition("?")[2] if "?" in self.path else None
            n, us = query_param(q, "hz"), query_param(q, "us")
            model = query_param(q, "model")
            if model is not None:
                if model not in ("classic", "off"):
                    self.send_error_json(400, "model must be classic or off")
                    return
                ctx.refresh_model = None if model == "off" else model
                off_for = query_param(q, "off_for")
                ctx.refresh_off_for = int(off_for) if off_for else None
            if n is not None:
                ctx.refresh_hz = int(n)
                ctx.refresh_model = None
            ctx.refresh_us = int(us) if us else None
            self.send_json(200, {"hz": getattr(ctx, "refresh_hz", 100), "us": ctx.refresh_us,
                                 "model": getattr(ctx, "refresh_model", None)})

        def h_mock_dwell(self, path):
            # GET /mock/dwell?s=N (mock only): the playlist's cadence (--dwell)
            # from now on, the file on screen included: a check that needs
            # the file to stay (an over, a pause's resume) holds it.
            q = self.path.partition("?")[2] if "?" in self.path else None
            n = query_param(q, "s")
            if n is not None:
                try:
                    v = float(n)
                except ValueError:
                    v = float("nan")
                if not math.isfinite(v) or v < 0:
                    self.send_error_json(400, "s: a number of seconds, 0 or more")
                    return
            with ctx.lock:
                if n is not None:
                    ctx.dwell = v
                self.send_json(200, {"s": ctx.dwell})

        def h_mock_rate(self, path):
            # GET /mock/rate?r=X (mock only): the position's ms per clock ms from now on.
            q = self.path.partition("?")[2] if "?" in self.path else None
            n = query_param(q, "r")
            if n is not None:
                try:
                    v = float(n)
                except ValueError:
                    v = float("nan")
                if not math.isfinite(v) or not 0.5 <= v <= 1.1:
                    self.send_error_json(400, "r: a number from 0.5 to 1.1")
                    return
            with ctx.lock:
                if n is not None:
                    ctx.pos_rate = v
                self.send_json(200, {"r": ctx.pos_rate})

        def h_mock_fail_move(self, path):
            # GET /mock/fail-move?after=N (mock only): after N more moves
            # that work, the next POST /api/files/move is a 404, as when the
            # GIF went meanwhile (a PC, another browser); then moves work
            # again. `after=-1` turns it off.
            q = self.path.partition("?")[2] if "?" in self.path else None
            n = query_param(q, "after")
            if n is not None:
                ctx.fail_move = int(n)
            self.send_json(200, {"after": getattr(ctx, "fail_move", -1)})

        def h_mock_formula_busy(self, path):
            # GET /mock/formula-busy?n=N (mock only): the next N moves of a GIF
            # with its own Formula leave the Formula where it was
            # (`formula: "left"`), as when the display is preparing it.
            q = self.path.partition("?")[2] if "?" in self.path else None
            n = query_param(q, "n")
            if n is not None:
                ctx.formula_busy = int(n)
            self.send_json(200, {"n": getattr(ctx, "formula_busy", 0)})

        def h_mock_stale_names(self, path):
            # GET /mock/stale-names?hide=<card path> (mock only): names
            # listings (`?names=1`) leave that file out, as a stale names file.
            q = self.path.partition("?")[2] if "?" in self.path else None
            hide = query_param(q, "hide")
            if hide:
                if not hasattr(ctx, "stale_names"):
                    ctx.stale_names = set()
                ctx.stale_names.add(hide)
            self.send_json(200, {"hidden": sorted(getattr(ctx, "stale_names", set()))})

        def h_files_list(self, path):
            _, _, query = self.path.partition("?")
            query = query if "?" in self.path else None
            dir_param = query_param(query, "dir")
            if dir_param is None:
                dir_param = "/"
            rel = card_path(dir_param)
            if rel is None:
                self.send_error_json(400, "path escapes the card")
                return
            fl = getattr(ctx, "fail_list", {})
            if fl.get(dir_param.rstrip("/"), 0) > 0:  # injected (GET /mock/fail-list)
                fl[dir_param.rstrip("/")] -= 1
                self.send_error_json(500, "card read failed (injected)")
                return
            sizes_raw = query_param(query, "sizes")
            sizes = sizes_raw in ("1", "true")
            entries = ctx.fs.listdir(rel)
            # `?names=1` (fatidx::names_json): the folder's file names, as a
            # names file built a while ago would have them: without what
            # GET /mock/stale-names?hide=<path> hid (a GIF added since).
            if query_param(query, "names") == "1" and entries is not None and not sizes:
                hidden = {h.lower() for h in getattr(ctx, "stale_names", set())}
                out = [{"name": n, "size": None, "dir": False} for n, is_dir, _ in entries
                       if not is_dir and f"/{rel}/{n}".lower() not in hidden]
                self.send_json(200, {"dir": dir_param, "entries": out, "count": len(out), "sizes": False, "names": True})
                return
            if entries is None:
                self.send_error_json(404, enoent(dir_param))
                return
            out = []
            for name, is_dir, size in entries:
                if sizes:
                    sz = 0 if is_dir else (size if size is not None else 0)
                else:
                    sz = None
                out.append({"name": name, "size": sz, "dir": is_dir})
            self.send_json(200, {"dir": dir_param, "entries": out, "count": len(out), "sizes": sizes})

    return Handler


# --------------------------------------------------------------------------
# HTTP handler (proxy mode)
# --------------------------------------------------------------------------

def make_proxy_handler(www_root: Path, target: str, quiet: bool):
    parsed_target = urllib.parse.urlsplit(target)

    class ProxyHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "OpenDMD-mock-proxy/0.1"

        def log_message(self, fmt, *args):
            pass

        def _run(self, method):
            self._resp_status = None
            self._resp_bytes = 0
            t0 = time.monotonic()
            try:
                self.route(method)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:  # noqa: BLE001
                sys.stderr.write(f"mock-device (proxy): unhandled error on {method} {self.path}: {e!r}\n")
                if self._resp_status is None:
                    self.send_error_json(500, "internal error")
            if not quiet:
                dt_ms = (time.monotonic() - t0) * 1000.0
                print(
                    f"{method:6s} {self.path:60s} {self._resp_status} "
                    f"{self._resp_bytes}B {dt_ms:.1f}ms",
                    file=sys.stderr,
                )

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

        def do_PUT(self):
            self._run("PUT")

        def do_DELETE(self):
            self._run("DELETE")

        def send_json(self, code, obj):
            body = json.dumps(obj, separators=(",", ":")).encode("utf-8")
            self.send_response(code, STATUS_TEXT.get(code, ""))
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            self._resp_status = code
            self._resp_bytes = len(body)

        def send_error_json(self, code, message):
            self.send_json(code, {"error": message})

        def stream_file(self, actual: Path, logical_rel: str, gzipped: bool, www: bool = False):
            size = actual.stat().st_size
            if www and self.not_modified(actual):
                return
            self.send_response(200, "OK")
            self.send_header("Content-Type", mime_for(logical_rel))
            if gzipped:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Cache-Control", WWW_CACHE if www else cache_for(logical_rel))
            if www:
                self.send_header("ETag", www_etag(actual))
            self.send_header("Content-Length", str(size))
            self.end_headers()
            if self.command != "HEAD":
                with open(actual, "rb") as f:
                    shutil.copyfileobj(f, self.wfile)
            self._resp_status = 200
            self._resp_bytes = size

        def not_modified(self, actual: Path) -> bool:
            """The firmware's `www::not_modified`: a 304 (ETag and
            Cache-Control, no body) when the browser's copy is this one."""
            tag = www_etag(actual)
            if not etag_matches(self.headers.get("If-None-Match"), tag):
                return False
            self.send_response(304, "Not Modified")
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", WWW_CACHE)
            self.end_headers()
            self._resp_status = 304
            self._resp_bytes = 0
            return True

        def serve_www_rel(self, rel: str) -> bool:
            base = www_root / rel if rel else www_root
            if base.is_dir():
                return False
            gz = base.with_name(base.name + ".gz") if rel else None
            if gz is not None and gz.is_file():
                self.stream_file(gz, rel, gzipped=True, www=True)
                return True
            if base.is_file():
                self.stream_file(base, rel, gzipped=False, www=True)
                return True
            return False

        def route(self, method):
            path, _, _ = self.path.partition("?")
            if method == "GET":
                if path == "/":
                    if self.serve_www_rel("index.html"):
                        return
                elif path.startswith("/www/"):
                    rel = card_path(percent_decode(path[len("/www/"):]))
                    if rel is None:
                        self.send_error_json(400, "path escapes the card")
                        return
                    if self.serve_www_rel(rel):
                        return
                else:
                    rel_full = percent_decode(path)
                    rel = card_path(rel_full)
                    if rel is None:
                        self.send_error_json(400, "path escapes the card")
                        return
                    if self.serve_www_rel(rel):
                        return
            self.proxy_forward(method)

        def proxy_forward(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            # The page's own Origin (this proxy's host) is dropped: the device
            # refuses a mutation whose Origin is not its own Host. A foreign
            # Origin goes through, to be refused there. Authorization (the
            # API key) is forwarded as it is.
            own = host_port(self.headers.get("Origin") or "") == host_port(self.headers.get("Host") or "-")
            headers = {
                k: v for k, v in self.headers.items()
                if k.lower() not in ("host", "connection") and not (own and k.lower() == "origin")
            }
            conn_cls = http.client.HTTPSConnection if parsed_target.scheme == "https" else http.client.HTTPConnection
            port = parsed_target.port or (443 if parsed_target.scheme == "https" else 80)
            conn = conn_cls(parsed_target.hostname, port, timeout=90)
            try:
                conn.request(method, self.path, body=body, headers=headers)
                resp = conn.getresponse()
                if (resp.getheader("Content-Type") or "").startswith("text/event-stream"):
                    # GET /api/events: passed on as it comes, until either end closes.
                    self.send_response(resp.status, resp.reason or "")
                    self.send_header("Content-Type", resp.getheader("Content-Type"))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.close_connection = True
                    self._resp_status = resp.status
                    try:
                        while piece := resp.read1(2048):
                            self.wfile.write(piece)
                            self.wfile.flush()
                    except OSError:
                        pass
                    return
                sized = resp.getheader("Content-Length")
                # A sized answer (a card file) goes on as it comes, so a
                # browser that stops reading (a thumbnail's cut) closes the
                # device's connection too, as it would without the proxy.
                data = b"" if sized is not None and self.command != "HEAD" else resp.read()
                self.send_response(resp.status, resp.reason or STATUS_TEXT.get(resp.status, ""))
                for hk in ("Content-Type", "Content-Encoding", "Cache-Control", "WWW-Authenticate", "Retry-After"):
                    v = resp.getheader(hk)
                    if v is not None:
                        self.send_header(hk, v)
                self.send_header("Content-Length", sized if sized is not None else str(len(data)))
                self.end_headers()
                sent = 0
                if self.command != "HEAD":
                    if sized is None:
                        self.wfile.write(data)
                        sent = len(data)
                    else:
                        try:
                            while piece := resp.read(2048):
                                self.wfile.write(piece)
                                self.wfile.flush()
                                sent += len(piece)
                        except (BrokenPipeError, ConnectionResetError):
                            self.close_connection = True
                self._resp_status = resp.status
                self._resp_bytes = sent
            finally:
                conn.close()

    return ProxyHandler


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def parse_args():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", help="an extracted card copy (gifs/, cache/, filelist.txt, ...)")
    ap.add_argument("--overlay", help="copy-on-write write layer in front of --root")
    ap.add_argument("--www", help="the web app to serve (default: <repo>/opendmd-web/www-panel, make web's minified output as the pack holds it)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--dwell", type=float, default=5.0, help="seconds per now-playing item")
    ap.add_argument("--strict", action="store_true",
                    help="behave like the current firmware where the mock differs on purpose: "
                         "a '..' via the catch-all is a 404, stat/play cost a directory scan")
    ap.add_argument("--quiet", action="store_true", help="suppress the one-line-per-request log")
    ap.add_argument("--panel-trial", type=float, default=60.0,
                    help="seconds a panel-timing trial runs before it reverts (the firmware's 60)")
    ap.add_argument("--proxy", help="forward everything but --www to a real device at this URL")
    ap.add_argument("--sd", choices=["ok", "unreadable", "none", "slowed", "stuck"], default="ok",
                    help="the card: ok, unreadable (mounts, exFAT: nothing plays), none, slowed "
                         "(readable, set to fast, and already slowed to 20 MHz after errors), or stuck "
                         "(no answer since a restart that kept its power: sd.stuck, the power advice)")
    ap.add_argument("--taken", default="other-display=192.0.2.42",
                    help="NAME=IP,... : display names other devices answer to (<name>.local); "
                         "GET /api/name-check and PUT /api/config's 409 use them. '' for none")
    ap.add_argument("--read-delay", type=float, default=0, metavar="MS",
                    help="a GET of a playlist (/sets/<name>.txt, /filelist*) waits a random 0..MS ms before the card is read")
    ap.add_argument("--write-delay", type=float, default=0, metavar="MS",
                    help="a card write (PUT /api/files/*, /api/sets/*, DELETE /api/files/*) waits a random 0..MS ms first")
    ap.add_argument("--name-query", type=float, default=1.2,
                    help="seconds a name check listens when no one answers (the firmware's 1.2)")
    ap.add_argument("--variant", choices=sorted(OTA_CURRENT), default="4mb",
                    help="the flash layout the mock's firmware is built for (GET /api/firmware, /api/status)")
    ap.add_argument("--psi-abi", type=int, help="the compiled format the (mock) player plays, as /api/status psi_abi (default the web app's: a newer panel than its page, for one)")
    ap.add_argument("--no-formulas", action="store_true",
                    help="a firmware build without Formulas (features [], psi_abi null: /api/play of one a 501, "
                         "look_formula a 400, a playlist's Formula lines skipped)")
    ap.add_argument("--connect", action="store_true",
                    help="a build with Remote control (features gain \"connect\"; the /api/connect routes, in memory)")
    ap.add_argument("--power-safe", action="store_true",
                    help="an ESP32-S3 in power-safe (its brownout-loop guard): the panel not started, reset_note "
                         "the firmware's power-safe note (src/s3board.rs NOTE), scan null")
    ap.add_argument("--flash-size", type=int, default=0,
                    help="GET /api/firmware's flash_size, bytes (default: the layout's)")
    ap.add_argument("--mac", default=MOCK_MAC,
                    help="the made-up base MAC status `id` is hashed from (opendmd_core::panel_id); "
                         "a different one is a different panel")
    ap.add_argument("--ota-pub", action="append",
                    help="an Ed25519 public key (32 B) PUT /api/firmware and /api/www verify against, ID=P for key ID "
                         "(repeatable; default: the keys the firmware trusts, <repo>/firmware/keys/opendmd.pub as "
                         "key 0 and opendmd-1.pub as key 1)")
    return ap.parse_args()


# --mac's default: a locally administered MAC (status `id` tsjrj1qchc6a).
MOCK_MAC = "02:00:00:00:00:01"
PANEL_ID_PREFIX = b"opendmd panel id v1\0"
PANEL_ID_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"  # Crockford's base32, lowercase


def parse_mac(s: str) -> bytes | None:
    """Six hex bytes (`:` or `-` between them, or none), not all zero (the
    firmware has no ID for a zero MAC); else None."""
    try:
        mac = bytes.fromhex(s.replace(":", "").replace("-", ""))
    except ValueError:
        return None
    if len(mac) != 6 or mac == bytes(6):
        return None
    return mac


def panel_id(mac: bytes) -> str:
    """`opendmd_core::panel_id::from_mac`: the first 60 bits of SHA-256 over
    the prefix and the MAC, as 12 characters (pinned there: 02:00:00:00:00:01
    is tsjrj1qchc6a)."""
    bits = int.from_bytes(hashlib.sha256(PANEL_ID_PREFIX + mac).digest()[:8], "big") >> 4
    return "".join(PANEL_ID_ALPHABET[(bits >> (5 * (11 - i))) & 31] for i in range(12))


def main():
    args = parse_args()

    if args.www:
        www_root = Path(args.www).resolve()
    else:
        www_root = (Path(__file__).resolve().parent.parent / "opendmd-web" / "www-panel")
    if not www_root.is_dir():
        print(f"mock-device: warning: --www {www_root} is not a directory", file=sys.stderr)

    stop = threading.Event()

    if args.proxy:
        handler_cls = make_proxy_handler(www_root, args.proxy.rstrip("/"), args.quiet)
        mode_desc = f"proxying everything except --www to {args.proxy}"
    else:
        if not args.root:
            sys.exit("mock-device: need --root <card copy> or --proxy <url>")
        root_dir = Path(args.root).resolve()
        if not root_dir.is_dir():
            sys.exit(f"mock-device: {root_dir}: not a directory")
        overlay_dir = None
        if args.overlay:
            overlay_dir = Path(args.overlay).resolve()
            overlay_dir.mkdir(parents=True, exist_ok=True)
        fs = CardFS(root_dir, overlay_dir)
        ctx = Context(fs, www_root, args.dwell, args.strict)
        ctx.panel.trial_secs = args.panel_trial
        ctx.sd_state = "ok" if args.sd == "slowed" else args.sd
        if args.sd == "slowed":
            ctx.settings["card_speed"] = "fast"
            ctx.sd_slow_record = True
            ctx.sd.update(slowdowns=1, recoveries=1, probe="slowed")
        apply_card_speed(ctx)
        ctx.taken = dict(
            (p.partition("=")[0].strip().lower(), p.partition("=")[2].strip() or "192.0.2.42")
            for p in args.taken.split(",") if p.strip()
        )
        ctx.name_query = args.name_query
        ctx.read_delay, ctx.write_delay = max(0.0, args.read_delay), max(0.0, args.write_delay)
        mac = parse_mac(args.mac)
        if mac is None:
            sys.exit(f"mock-device: --mac {args.mac!r}: six hex bytes, not all zero, e.g. {MOCK_MAC}")
        ctx.panel_id = panel_id(mac)
        ctx.variant = args.variant
        ctx.formulas = not args.no_formulas
        if args.psi_abi is not None:
            global PSI_ABI
            PSI_ABI = args.psi_abi
        ctx.connect = connect_state() if args.connect else None
        ctx.power_safe = args.power_safe
        if args.no_formulas:
            ctx.player.rebuild_playlist()
        ctx.flash_size = args.flash_size or 4 << 20
        keys_dir = Path(__file__).resolve().parent.parent / "firmware" / "keys"
        specs = args.ota_pub or [f"0={keys_dir / 'opendmd.pub'}", f"1={keys_dir / 'opendmd-1.pub'}"]
        for spec in specs:
            sid, eq, path = spec.partition("=")
            kid, pub = (int(sid), Path(path)) if eq and sid.isascii() and sid.isdigit() else (0, Path(spec))
            if not 0 <= kid <= 255:
                sys.exit(f"mock-device: --ota-pub {spec}: a key id is 0..255")
            try:
                from nacl.signing import VerifyKey
                ctx.ota_pub[kid] = VerifyKey(pub.read_bytes())
            except Exception as e:  # noqa: BLE001 - the mock runs on without updates
                print(f"mock-device: no firmware key {kid} ({pub}: {e}); updates it signed are refused", file=sys.stderr)
        handler_cls = make_handler(ctx, args.quiet)
        ticker = threading.Thread(target=ticker_loop, args=(ctx, stop), daemon=True)
        ticker.start()
        mode_desc = f"card at {root_dir}" + (f" + overlay {overlay_dir}" if overlay_dir else "")

    server = http.server.ThreadingHTTPServer((args.host, args.port), handler_cls)
    print(
        f"mock-device: http://{args.host}:{args.port}  ({mode_desc}, www={www_root})",
        file=sys.stderr,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()


if __name__ == "__main__":
    main()
