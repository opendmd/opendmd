# OpenDMD HTTP API

Everything the web app does goes through this API, and a script can do the
same. The source of truth is `firmware/src/http.rs`. In the examples `$DMD`
is the display's address.

```sh
DMD=http://opendmd.local
curl -s $DMD/api/status
```

## Ground rules

- **Plain HTTP.** Anyone who can reach the display can change its settings,
  delete files and rewrite its firmware, unless an API key is set (see
  "Security"). Keep it on a trusted network; never forward a port to it.
- **JSON in, JSON out.** Bodies are JSON unless a route takes raw bytes,
  with `Content-Type: application/json` (`415` otherwise; `curl --json`
  sets it). Every error is a non-2xx status with `{"error":"<why>"}`, except
  what the HTTP server refuses before a route sees it (`405` for a route
  that exists for another method, a malformed request, too long a URI or
  header): those are its own `text/html`.
- **Names ad blockers leave alone.** A path named like analytics (`stat`, `track`, `log`) is on EasyPrivacy,
  and uBlock Origin and Brave then fail the web app's request as a network
  error. `make blocklist-check` (`tools/blocklist-check.py`) tests every route
  against EasyPrivacy and EasyList; a new route must pass it.
- **Size limits.** JSON bodies ≤ 8 KB (`413` over), the schedule ≤ 2 KB,
  a web app pack ≤ the `www` partition (786,432 B in table v4). Uploads are streamed, any size, but no data
  for 5 s, or 120 s in all, is a `408`. A body needs a `Content-Length`.
- **One thing at a time.** One server task, at most 7 open connections
  (`HTTP_MAX_SOCKETS`). Transfers and the listings (`/api/files`,
  `/api/cache/list`, `/api/cache/failed`) run one at a time, two more
  waiting; with both places taken, a GIF, a prepared copy or a listing
  gets `503` + `Retry-After: 1` at once, a web app file, a playlist or a
  Formula file after 1 s (at once while an upload is in hand). Short of memory, a listing
  or transfer is refused up front: `503` + `Retry-After: 2`. So is any
  request with a body (a settings change, a play, a schedule, a Formula
  sent to the panel) when the heap has too little free, or no single block
  big enough for the body, just then (`net.heavy_refused` counts them):
  nothing was done. Retry after the delay; do not fire requests in
  parallel.
- **Slow commands.** A playlist change waits up to 60 s for the index
  rebuild, a WiFi scan 12 s, a Follow test 20 s, then `504`; a play, pause
  or Previous not taken within 0.8 s is a `503` + `Retry-After: 1`, and one
  taken but not done within 0.7 s more a `202` (`"pending":true`); playback
  not running, `503`.
- **Paths** are card-absolute (`/gifs/Consoles/SNES_Super_Metroid_01.gif`),
  percent-encoded in URLs; one that leaves the card is a `400`.

### Fields that recur

Commands that touch the playlist answer with what the display now has:

| field | meaning |
|---|---|
| `entries` | number of entries in the playlist in play |
| `index` | `"loaded"` (the index on the card was current), `"built"` (rebuilt now), `"in-ram"`, or `null` (the playlist was not touched) |
| `index_ms` | how long opening or building the index took, ms |
| `overrides` | per-GIF overrides resolved into the playlist |

`overrides` is the rebuild's count: with `index` `null` it is 0 whatever
the playlist has (`GET /api/status` carries the
playlist's own).

A **playlist name** (`set`): `""` is `/filelist.txt`, `filelist.<x>` is
that file at the root, any other name is `/sets/<name>.txt`. No `/` or `..`.

## Playback

### POST /api/play

Play one file now (with the transition, from its prepared copy if there is
one) and keep it, looping, until something else plays; then the playlist
carries on.

Body: `{"path": string}`, a card-absolute GIF path, a Formula (a bundled
one by name, `@formula:<stem>`; one of yours on the card,
`/formulas/<stem>.psi`, maybe with `?a=…`; or inline, `@formula?psb=…`) or
a virtual file (see "Virtual files"). `"live":true`: only replace a
formula on screen (`409` if none is, or if it is not the one the last play
without `"live"` put there: the playlist has moved on, maybe to another
Formula; `400` for any other path). `"over":true` with a formula: draw it
over the file on screen instead of playing it, until the playlist moves on
to another file (in place of the `look_formula` meanwhile); with `"live"`
it changes that formula (`409` once the playlist has moved on); `"path":""`
takes it off. `"over"` takes only a formula or `""` (a card `.psi` path must still
be card-absolute); with no playlist running it is a `503`; a formula that covers the GIF
entirely (it reads none of `ur ug ub ul` and nothing shows through it) or is
too heavy to draw over GIFs is a `400` with the reason.

A GIF or Formula played this way (not `"over"`), with `POST
/api/play/formula`, or by Remote control (its play, a GIF it sends with
`play`) stays, looping, until something else plays. These end it: another
play, `/api/skip` or Previous, choosing another playlist, a schedule
switching playlist, Follow RePlayOS switching to its playlist, and night
mode's `off` (the panel goes dark; when it comes back the playlist plays,
whatever `auto_prepare` says). These keep it: a pause and its resume, a
live edit, and a rebuild of the playlist playing (an edit of it, a
reindex, a platform filter, an override such as a favourite), after which
it is played again from its start, still kept. While it is kept,
`/api/status` `now_playing.kept_s` is `0` (until changed).

A Formula played over the Formula on screen takes its place without a
transition, its clock going on. It starts at its own rate, from its cost
estimate, as it would after a GIF: a light one over a heavy one runs at
its full rate at once (every refresh for a `smooth` one), a heavy one over
a light one is slowed from its first frame. A live edit (`"live":true`)
is the same Formula's frames: it keeps the rate the display has measured,
slower at once if the edit's estimate says so, faster a step at a time
(each after ~100 frames inside the faster rate's budget). The same holds
for a formula drawn `"over"` a GIF and sent again over the same GIF.

Reply: `{"ok":true,"path":"…"}` (with `"over":true` when drawn over).

Errors: `400` neither card-absolute nor a Formula, or a bad formula (`path must be card-absolute and stay on the card, or a Formula (@formula…)`);
`404` the file does not open, or no bundled Formula has that name
(the path, cut to 96 bytes, then `: there is no bundled Formula by that name`; what was playing carries on); `415` not a
GIF, a virtual file this firmware does not know (`@nonsense`), a retired
`@clock`/`@text` path (`the clock and the scrolling text are gone: play a
Formula (a clock is one, @formula:big-clock)`), or a retired `@fx:` path: the built-in effects are gone (`the built-in effects are gone:
Formulas replace them (play one as @formula?psb=…)`); `503` no
playlist running; `413` body over 8 KB, or an inline formula over 6,144 B
(send a longer one as `POST /api/play/formula`);
`503` + `Retry-After: 1` a Formula the panel has no memory for just now
(`not enough memory for this Formula right now`): what was playing carries
on, from its start if it had to make way for the try (the playlist goes on
if it can't come back);
`501` a Formula (any of the three forms, or `"over"`/`"live"`) on a build
without Formulas (`/api/status` `features` lacks `"formulas"`):
`{"error":"Formulas aren’t in this firmware build"}`.

```sh
curl -s $DMD/api/play --json '{"path":"/gifs/Consoles/SNES_Super_Metroid_01.gif"}'
curl -s $DMD/api/play --json '{"path":"@formula:big-clock"}'
```

### POST /api/play/formula

Show a Formula now, whatever its length: what the web app's Show on panel
and its live edits send. The body is the compiled Formula itself
(`Content-Type: application/octet-stream` exactly, `415` otherwise; the bytes
pkg-psi's `program(src)` or `psi build` makes, 16,384 B at most, `413`
over), not a path. Query: `live=1` and `over=1` as `"live"`/`"over"` for
`/api/play`, and the sliders `a=`, `b=`, `c=`, `fps=` as on an `@formula`
path.

The display holds it in memory, one at a time, and plays it as
`@formula:~sent[?a=…]` (that is `now_playing.path`; the title is its
`name` line, else "Formula"; `now_playing.sent` the CRC-32 of the bytes,
so a client can tell its own send from another's). Each one sent replaces the last (whose memory
goes before the new body is read), and it is let go once the panel moves on
to anything else; it is not kept in Recently played, and it can't be the
`look_formula` (`400`). Once let go, `@formula:~sent` is a `404` (the path, then `: that
Formula is no longer on the panel: show it again`). Nothing touches the
card, but a playlist must be running: with none (as without a card) it is
a `503` (`no playlist is running`).

Reply and errors as `/api/play` (`409` a live edit after the playlist moved
on, `400` a formula that does not load, `503` no playlist), and `503` +
`Retry-After: 2` when the heap has no room for the body just now, or
`Retry-After: 1` when the display has none for the program or its canvas
(retry then; what was playing carries on as for `/api/play`, but a sent
Formula replaced by another one sent is gone, and the playlist goes on); `501` on a build without Formulas.

```sh
psi build my.psi -o my.psb
curl -s "$DMD/api/play/formula?a=0.4" -H 'Content-Type: application/octet-stream' --data-binary @my.psb
```

### Waiting on the display

The play, pause, Previous and panel-test requests are done by the display between
frames (the ones that apply settings too, answered as long requests: see
`GET /api/job`). If it has not
taken the request within 0.8 s (a frame held up on the card, say) the
answer is `503` with `Retry-After: 1` and nothing is done
(`net.player_busy`); ask again. A play, pause or Previous it has taken but
not finished within 0.7 s more is answered `202` `{"ok":true,"pending":true}`:
it is under way, and `/api/status` shows the result.

### GET /api/job

The answer to a long request. `PUT /api/config`, `/api/schedule`,
`POST /api/wake`, `/api/reindex`, `/api/follow/test`, `GET /api/wifi/scan`
and `/api/name-check` are answered at once if they are done within 0.3 s;
otherwise `202` `{"pending":true,"job":N}` with `X-Job: N` and
`Retry-After: 1`, and `GET /api/job?id=N` gives the request's own answer
once it is there (`202` again until then, `504` once the request's own limit has passed;
`404` for no such job: answered already, or dropped to make way for
another long request after 5 s without a poll). One long request at a time:
another while one is pending is a `503` + `Retry-After: 2`. The web app
follows these by itself (`source.js` `req`).

```sh
curl -s -X POST $DMD/api/reindex -D - | grep -i x-job
curl -s "$DMD/api/job?id=1"
```

### POST /api/pause

Toggle pause. Reply: `{"ok":true,"paused":bool}`, the new state.

While paused the panel holds its frame and the display lets go of the file
(its memory goes to preparing copies and downloads), so resuming brings in
the next entry, with the transition, from the held frame.

```sh
curl -s -X POST $DMD/api/pause
```

### POST /api/skip

Move on to the next entry now. No body. Reply: `{"ok":true}` (at once; the
skip happens on the display's next frame).

`?back=1` is Previous: play the `recent` entry one older than the one on
screen (again: older still) as `/api/play` does; `404` at the oldest.

```sh
curl -s -X POST $DMD/api/skip
curl -s -X POST "$DMD/api/skip?back=1"
```

## Status and health

### GET /api/events

What the Now page shows, pushed: Server-Sent Events (`text/event-stream`,
`retry: 3000`), one `data:` line of JSON per event, sent when what it says
changes and at least every 3 s (the state is looked at four times a
second). The clock, the position in the file and a Formula's figures do
not count as a change (a file's first frame being up does), so a quiet
stream sends one event every 3 s: a client that hears nothing for longer
than that, say 10 s, can take the stream for dead.

```bash
curl -sN "$DMD/api/events"
```

```
retry: 3000

data: {"t_ms":57784,"now_playing":{"ordinal":12,"path":"/gifs/Arcade/ARCADE_Rockman2_08.gif","title":"Rockman2","elapsed_ms":2716,"frame":46},"paused":false,"entries":10162,"manifest":"/sdcard/filelist.txt","index_state":"ready","brightness":96,"sd":{"mounted":true,"readable":true,"attempts":1,"error":null,"formatting":false},"mode":"normal","mode_until":null,"wake_until":null,"schedule":{"rule":null,"set":null,"until":null},"context":{"source":"replayos","enabled":false,"state":"off","system":null,"platform":null,"console":null,"game":null,"matches":null,"since":null,"seen":null,"step":null,"error":null}}
```

The fields are `GET /api/status`'s of the same name (`t_ms` the display's
clock as the event was made, `now_playing.elapsed_ms` the position at that
moment, `now_playing.formula` while a Formula plays), with `brightness` the
setting (`GET /api/config`), `sd` only `{mounted, readable, attempts,
error, formatting, stuck}`, and `context.since` always `null`. For anything else,
and for `recent`, read the status.

At most 2 listeners at once; another is a `503` with `Retry-After: 5`. A
listener that stops reading is not waited for: events that do not fit are
skipped (the latest goes once it can) and after 5 s the connection is
closed (`net.events`). No event is made while the heap is short (under
10 KB free, as for a status read); the next one goes when there is room.
Firmware before 1.0.0 may not have the route (a `404`): poll the status.

### GET /api/status

A cheap snapshot; counts since boot. `?now=1` is the slim one the web
app's Now page polls between full reads where it has no event stream
(~300 B, one segment): `uptime_secs`, `t_ms`, `now_playing`, `paused` and
`transfer` only.

Sent chunked (`Transfer-Encoding: chunked`), written out as it is made; a client polling faster than every 100 ms gets the last answer again, sized. With under 10 KB of heap free it is a `503` with `Retry-After: 1` (`net.status_refused`).

| field | meaning |
|---|---|
| `version`, `variant` | firmware version and flash layout (`"4mb"`, the DevKit) |
| `layout` | the version of the variant's partition table the firmware is built for: `4` for 4mb (`3` on 1.0.0-beta.16 to 1.0.1). An update over WiFi must be for the same one (`PUT /api/firmware`); firmware before it (1.0.0-beta.15 and earlier) has no field and table v2 |
| `features` | the optional components this build has: `["formulas","jit"]` in a release; a build can leave them out (`"formulas"` missing: `/api/play` of a Formula is a `501`, a `look_formula` a `400`, a playlist's Formula lines are skipped) |
| `psi_abi` | the compiled Formulas this display plays (`@formula?psb=…`, a card's `.psb`); `null` in a build without Formulas |
| `uptime_secs` | seconds since boot |
| `t_ms` | the display's clock, ms, as the reply was built |
| `ip`, `wifi`, `hostname` | address; `"sta"`, `"ap"` (setup mode) or `"disconnected"` (before WiFi is up); name. (`"off"` with `network` off: the display's own log and heartbeat say so; nothing answers HTTP then) |
| `card_formulas` | the card's Formulas as the display prepares them in the background after it mounts the card (see "Formulas compiled on the display" under Files and GIFs): `{sources, current, prepared, failed, short_of_memory, queued, write_failed, unprepared, retrying}`, the `.psi` files in `/formulas`, those whose `.psb` was current, compiled since the card was mounted, that do not compile, not compiled yet for want of memory, not tried yet (the card was busy, or one compile a retry), and compiled but not written (the card refused the `.psb`); short of memory and not tried yet are tried again later and at the next start, a failed write at the next start only; `unprepared` the three of them together (the web app prepares those when it sees any), `retrying` whether the display tries again by itself this start; set after the first pass, again after each retry and ~2 s after a change in `/formulas`; `null` until the first pass ends, or in a build without Formulas. `gifs`: GIFs' own Formulas (see "A GIF's own Formula"), counted apart, `{known, full, sources, current, prepared, failed, unprepared}`: the GIFs the display knows have one (`full`: past the 256 it keeps a list of), the `.psi` files under `/formulas/gifs`, those whose `.psb` was current, those compiled this start, those that do not compile and those not compiled (no memory or no time: the web app writes their `.psb`) |
| `mdns` | the name mDNS answers to (`<mdns>.local`): `hostname`, or `<hostname>-2` when another device has it; `""` without mDNS |
| `id` | the panel's stable ID: 12 characters of lowercase Crockford base32 (`0-9`, `a-z` without `i l o u`), the same through renames, updates, reboots and erases; `null` when the chip's MAC is unavailable. Hashed from the chip's factory MAC; a lookup key, never a credential (see "Network"). Also the `_opendmd._tcp` record's `id` |
| `now_playing` | `{ordinal, path, title, elapsed_ms, frame}`: `elapsed_ms` the position in the file at `t_ms` (loops included); `frame` 1-based; `kept_s` `0` while a GIF or Formula played by hand (`/api/play`, `/api/play/formula`, Remote control) is kept on the panel until something else plays; `seed` while a Formula plays: the seed it was started with (Q16.16, 0 to 65,535 for 0 to 1; a `loop forever` Formula's `seed`, new at each start, kept through a live edit), so a preview draws the panel's picture; `sent` while the Formula sent with `POST /api/play/formula` plays (`@formula:~sent`): the CRC-32 (zlib's) of its compiled bytes, the send's identity (a live edit: the edit's bytes); `next` the path of what plays after it once the display has picked it, else `null` (in shuffle until the pick, while a Formula plays) |
| `paused` | bool |
| `transfer` | a file is going to or from the card on the stream task, an upload is in hand, or a Remote control send is held (the Now page, polling, polls every 1.5 s then, else every 0.5 s) |
| `recent`, `recent_at` | with `?recent=1`: up to 16 files played, newest first, once each (640 B of paths in all, none over 200 B; not the title cards, the power-on effect or a sent Formula); the index of the one on screen |
| `entries`, `manifest` | playlist length; the playlist file in play (`/sdcard/…`) |
| `index_state` | `"ready"`, `"building"` or `"unavailable"` |
| `www_version`, `www` | the web app's version (null if none is good); `GET /api/www`'s object |
| `heap` | `{free, floor, idf_min, transitions_cut, transitions_cut_upload, transitions_cut_look, rtc}`: bytes now, lowest, the system's lowest; transitions the heap gate cut since boot; `transitions_cut_upload` the transitions cut because an upload (a LAN one or a Connect send) was in hand or in the last 10 s; `transitions_cut_look` those cut because a formula look was held while several downloads ran at once; `rtc` the classic's RTC FAST memory as Remote control's TLS heap, `{size, free, low, moved, fell_back, wrong_core}` (bytes it has, free now, the least free since boot, bytes allocated there since boot, allocations that found it full and took the normal heap, blocks of it given back on CPU1: leaked, never expected), `null` where it is not in use (the S3, or a build without it); its bytes are not in `free` (a probe build adds `main_stack`, the main task's stack bytes never used, and `pushed`, pixels pushed to the panel) |
| `heap_floor_at` | `{task0, task1, largest}`: tasks on each core and the largest free block at the lowest; null until then |
| `refresh_hz`, `refresh_us` | the panel's refresh rate as its driver library works it out from the data clock asked for (Hz, at most 255), and the refresh measured off its scan at start-up (µs a refresh; 0 when it could not be measured): the one raced Formulas follow, so 8,547 is about 117 a second. On the ESP32 the two disagree, because the library's sum uses the asked clock and the ESP32 runs another (`panel`'s `i2s_speed`): at the default timing `refresh_hz` is 100 and `refresh_us` about 7,987, a real 125 Hz (docs/firmware.md, Panel timing, has every setting's pair). On the ESP32-S3 they agree. Read `refresh_us` for the real rate |
| `deadline_misses`, `worst_lateness_ms` | all late frames; the worst since boot, ms |
| `misses` | `{steady, switch, threshold_ms, window_ms, worst_steady_ms, by_cause, late_ms}`: frames ≥ `threshold_ms` late in play (`steady`) or at a GIF change (`switch`: first frame, transition, first `window_ms`); all late frames by cause (`open`, `read`, `decode`, `transition`, `blit`, `log`, `other`, `wake`, `settings`: settings written to flash, held while a Formula plays and written after a frame once they have waited a minute) and ms late (`"<5"` … `">=500"`); `recent` the last 8 late frames (newest last), each `{late_ms, cause, open, read, decode, blit, log, other, wake, settings, transitioning, advance_us, step_us, at_s, card_wait_us, card_xfer_us, kind}`: its cause (as above), each step's µs, whether a transition was running, the engine tick split into the file's advance (`advance_us`: opens, decoding, the outgoing file's drop at a switch) and the dissolve's step (`step_us`), seconds since boot, the frame's card reads split into µs waiting for the card (another task's transfer ahead) and µs transferring (`card_wait_us`, `card_xfer_us`), the decoder of the file on screen (`kind`: `slim`, `gif`, `synth`, which a Formula is too, `gone`, or `none`), and its opens by step (`open_index_us` through the FAT index, `open_path_us` by path behind FatFs's volume lock, `open_builder_us` waiting for the cache builder to let go of its heap, `open_catalog_us` the playlist's lookup of the next file; a diagnostic), `net` what the network side was doing (a bit mask: 1 an upload in hand, 2 a transfer sharing the card in flight, so nothing opened ahead and the cache builder stopped, 4 the read-ahead ring held) and `heap` the free heap at the miss; `transfer` the late frames while a transfer was in flight, by cause as `by_cause`, with `switches`, the file changes made meanwhile (each opened in its own frame) |
| `gifs_started`, `streams_aborted`, `log_drops`, `stream_stack` | files opened; responses cut short; log lines dropped; the file task's least unused stack after a job, bytes (null before one) |
| `net` | the network side, for loads of simultaneous requests: `heap_low` the least free heap met on CPU0 where the network's allocations peak (`at`: `status` a status answer's pieces, `upload` an upload's chunks, `refusal` a 503 for a busy upload, `request` a request's start, `worker` the network worker's turn), with the uploads in hand, seconds since boot (`up_s`) and what lwIP held just after (`rx_frames`, received frames held, also by connections not taken yet, each one of the WiFi driver's eight receive buffers; `tx_bytes`, bytes sent and not yet acknowledged); null before one. `heap_low_recent`: the same for the current and the previous `window_s` (30 s). `lwip`: now (`pcbs`, `time_wait`, `rx_frames`, `tx_bytes`, `rtx` the most retransmissions of one segment, `backlog` connections waiting for the server to take them: at 6 a new connection's SYN is dropped), walked once a second; `lwip_max`: the most of `rx_frames`, `tx_bytes`, `rtx` and `backlog` over the current and the previous window. `aborted_at_close`: connections reset at close because the client had closed with data of ours unacknowledged (a poll that gave up); `status_refused`: status reads (and `GET /api/config`) answered 503 for want of heap (under 10 KB free); `heavy_refused`: requests with a body answered 503 + `Retry-After` at the door for want of heap or of a block that size; `body_stalled`: request bodies read on the httpd task (JSON, a Formula) that stopped for 2 s, answered 503 + `Retry-After` and the connection dropped; `player_busy`: requests the display did not take within 0.8 s, answered 503 + `Retry-After` (see "Waiting on the display"); `events`: `GET /api/events`' `{listeners, dropped, no_heap}`, listening now, closed for not reading, looks at the state skipped for want of heap; `wifi_drops`, `wifi_reconnects`, `wifi_reconnect_tries`: times the WiFi association was lost while connected, reconnects made, and attempts (each a connect straight back to the last access point, or a scan and the connect stages) this boot; `wifi_last_drop_s`: the uptime second of the last drop (null: none); `wifi_activity`: `up`, `connecting`, `scanning`, `setup network`, `waiting for heap` (a reconnect held back until the heap recovers: its scan for the network wants 11 KB free and a 2.5 KB block, a connect straight back 10 KB and 2 KB) or `down` (also between attempts); `wifi_last_reason`: why the last connect attempt failed or the association was lost (ESP-IDF's `wifi_err_reason_t` from the driver's disconnect, never the leave the display itself asks for between attempts; 201 also for a scan that did not find the network; 0 before the first, while an attempt is under way, after one that joined, and when the driver gave no reason (a connect straight back that timed out): 2 auth expired, 8 left, 15 4-way handshake timeout, 200 beacon timeout, 201 no access point found, 202 auth failed, 203 association failed, 204 handshake timeout, 205 connection failed); `wifi_driver_resets`: restarts of the WiFi driver by the reconnect this boot (see "Network": "Reconnecting") |
| `sd` | `{mounted, readable, capacity_bytes, card_id, error, attempts, formatting, format_error, stuck, check, clock_khz, fallback, failures, reboots, io_error, io_error_before, probe, slowdowns, recoveries, mem_faults, mem_fails, fat_index}`: the card; `readable` false if it mounts but its filesystem cannot be read (exFAT: nothing plays); `card_id` which card this is (16 hex digits from its serial number, its volume's serial and label, and its size: another card, or the same card formatted again, gives another; null with no readable card), for keeping a browser's per-card data apart; `formatting`, `format_error`: `POST /api/card/format`; `error` why it is unmounted, unreadable or failing (after a raw check, below, in its words first: e.g. `the card gives no answer at all (no card in the socket, or one that has stopped answering); no card, or card init failed: ESP_ERR_TIMEOUT`); `stuck` no card has answered 3 checks in a row since a restart that kept its power (none in the socket, or one left part way through a transfer, which can stay silent until its power is removed: on the wire the two look the same), and `error` is then `No card found. If a card is in, unplug the power for 10 seconds, then plug it back in.` (never after a power-on or a brownout, when a silent socket is most likely empty); `check` the last raw check, made before every mount attempt after a failed one (null before any): the card at 400 kHz on the bare bus before the driver's own start-up, `{class, words, attempt, silent_in_a_row, stuck, ms, miso_cs_high, miso_cs_low, cmd0, cmd0_tries, cmd8, acmd41}`: `class` `silent` (no reply to CMD0 at all), `do_stuck_low` (MISO held low), `stuck_idle` (CMD0 answered, ACMD41 never left the idle state in 1 s), `garbled` (replies that make no sense), `answers` (the card passes the slow check: the failure is past it) or `no_bus` (the SPI bus could not be started), `words` the same in plain words, `attempt` the mount attempt it came before, `miso_cs_high`/`miso_cs_low` MISO deselected (the wake-up clocks) and selected before any command: `high`, `low`, `mixed`, `unknown`; `cmd0` the 8 bytes after the last CMD0 (hex, `ff ff 01 …`), `cmd0_tries` CMD0s sent (at most 3); `cmd8` the 8 bytes after CMD8 (R1 then the R7, `01 00 00 01 aa` for a v2 card; null when CMD0 did not answer idle); `acmd41` `{tries, r1}` ACMD41s sent and the last one's R1 (0 ready, 1 still idle; null when not reached); `clock_khz` its SPI clock (20000 safe, 40000 fast; null unmounted); `fallback` a `fast` card slowed to 20 MHz after errors; `failures` errors in 60 s; `reboots` card-failure restarts in 15 min; `io_error` the last card transfer that failed this boot, `io_error_before` the boot before this one's (kept in RTC memory across a restart, cleared by a power-on: the write a card-failure restart came out of), each null or `{op, cmd, sector, count, err, code, khz}`: `read` or `write`, the SD command the driver used for it (17/18 read one/many, 24/25 write one/many), its first sector and sector count, the driver's `esp_err_t` by name (`ESP_ERR_TIMEOUT`, `ESP_ERR_INVALID_CRC`, `ESP_ERR_INVALID_RESPONSE`, …; else hex) and number, and the SPI clock; `probe` the check of a card at full speed soon after it mounts: null, `waiting`, `running`, `clean`, `slowed`, `skipped`; `slowdowns` times `fast` slowed the card in place this boot; `recoveries` failed transfers the card was stopped after (CMD12); `fat_index` `{files, hits, misses, builds, stale, raw_open, raw_reads, raw_fallbacks, slots_full, intent_refused, delta, path_opens, path_open_max_us, index_busy, index_unloaded, building}` diagnostics of the index that opens GIFs and their prepared copies without a directory scan (`delta`: files written, renamed or removed since it was built, which it already knows) and of the display's card opens and reads (both past FatFs's volume lock; opens refused while a write holds the file); `path_opens`, `path_open_max_us` the display's opens the index could not serve (by path, behind the volume lock) and the longest, `index_busy`, `index_unloaded` why (its lock held for a swap; no index loaded), `absent` prepared copies the index showed are not there (no path open; only with an index built this boot whose delta has kept every change since), `catalog_fatfs` playlist files read through FatFs instead of raw (their lookups wait for the volume lock), `building` a build or names walk running; `write_yields`, `write_yield_us` the card writes that stepped aside between their chunks for reads, and how long (at most 5 ms a chunk); `gave_way`, `gave_way_us` other tasks' card transfers that waited for the display's read first (at most 5 ms each); `write_max_us` the longest single write transfer (a chunk with the card's busy time); `player_wait_max_us`, `player_xfer_max_us` the display's longest single card read's wait for the card and transfer, since boot; `mem_faults`, `mem_fails` card transfers that failed for want of DMA-capable memory (the card was never asked; never counted in `failures`, never a slow-down), and those that failed again on their one retry and so failed the read; `readahead` `{active, bytes, fill, fill_min, hits, underruns, fetches, taken, no_heap, busy, errors, task_starts, stack_unused}`: the playing GIF's read-ahead (`bytes`, 8 KB, of the file kept ahead of the display by a CPU0 task while a GIF plays): `fill` the bytes ahead now, `fill_min` the least after a served read since the last status (null: none), `hits` reads served from it, `underruns` reads it could not serve once filling (from the card), `fetches` blocks read ahead, `taken` times its memory was taken (given back 5 s after the last read), `no_heap` looks that found no room (one each 200 ms while short), `busy` reads that found it locked (from the card), `errors` card errors filling it; `settings_store` where the settings are kept: `card` (`/opendmd.json`, see Settings), `nvs (no card)`, or `nvs (card write failed: …)` (technical: an app showing it says "Settings are kept on the card") |
| `reset_reason`, `reset_note` | `poweron`, `software`, `panic`, `interrupt watchdog`, `task watchdog`, `brownout`, `external`, …; why this boot's restart was made in plain words — `"card failure"`, `"different card"`, `"restarted on request"`, `"restarted to apply a card speed change"`, `"crashed (panic)"`, `"restarted without a recorded reason"`, … — or null after a power-on. On an ESP32-S3, a note starting `power-safe:` means the panel was not started this boot: three brownout resets in a row, each soon after start-up, left it off (the power supply dipped repeatedly; a weak USB supply can do this too), and WiFi's TX power stays capped that boot; any other restart tries it again |
| `restarts` | the last 8 restarts, newest first (this boot's first), kept across restarts, cleared by a power-on (and once by the first boot of a firmware whose record layout changed, as the one after 1.1.0-beta.3 did: it added `activity`): `{reason, reset, uptime_s, heap_free, largest, where?, activity?}`. `reason`: `api_reboot`, `firmware_update`, `ap_timeout` (setup network timed out), `card_full_speed`, `card_speed`, `fresh_heap` (playlist index needed a fresh heap), `wifi_heap` (the WiFi was kept down about 10 minutes, in one outage, for want of memory: restarted to rejoin), `wifi_stuck` (the WiFi stayed down an hour: restarted to rejoin), `panel_trial`, `card_failure`, `new_card`, `card_lost` (SPI device lost), `card_retry`, `panic`, `stack_overflow`, `diag_abort` (a `diag-heap` build's heap check), or, when the restart wrote nothing, from the reset alone: `power_on` (also the EN/reset button: the ESP32 reports it as a power-on, and the list starts again), `brownout`, `unrecorded` (a software restart), `unrecorded_crash`. `reset`: the chip's reset after it (`reset_reason`'s words; null if no boot has seen it yet). `uptime_s`, `heap_free`, `largest`: when it was written (for `unrecorded`/`unrecorded_crash`/`brownout`, the last heartbeat's, ≤ 30 s earlier; null when unknown; `largest` null for `panic`, `stack_overflow` and `diag_abort`, which do not walk the heap). `where`: a panic's `file:line message` (message ≤ 48 B), the overflowing task (`task <name>`), the heap check's site, for `card_failure` the last card transfer that failed (`write CMD25 sector 123456 x8 at 40000 kHz: ESP_ERR_TIMEOUT`, as `sd.io_error`), or for `unrecorded_crash` the last failed allocation if it came at most 35 s before the last heartbeat or after it (up to ~65 s before the crash; it may have been a deliberate, handled probe): `last failed alloc: 280 B in main at 21240 s, 9676 B free (the abort)`, its size, the task that asked (`main` is the display loop, `isr` an interrupt), its uptime second and the free heap then; `(the abort)` when Rust's out-of-memory abort followed it (the firmware's alloc error hook saw it and kept it), `(maybe a probe)` for a failure the code may have handled (the crash then had another cause, or a firmware before this one). Its second equal to `uptime_s` (the same second as the last heartbeat) points at the heartbeat itself: up to 1.1.0-beta.3 the heartbeat built its line from a dozen strings on the display task, and on a heap in small pieces one of them was the allocation that failed (a test panel on 1.1.0-beta.2: 280 B, the card builder's part, the heap at 9,676 B free in pieces of at most 432 B); the heartbeat now logs a short line without the heap when the largest block is under 8 KB. `activity`: what was going on, as one string (`wifi up, builder, 1 stream, 3 reconnect tries`): the WiFi (`wifi up`, `connecting`, `scanning`, `setup network`, `waiting for heap`, `down`), then any of `builder` (the card builder mid-file), `fat index` (its build running), `transition`, `index in RAM`, `N stream(s)` (transfers on the file task), `N upload(s)`, `N card error(s)` and `N reconnect tries` this run; for an `unrecorded_crash` the failed allocation's moment when it is the one named, else the last heartbeat's; absent when not known. A crash boot keeps the crashed run's last log lines: `GET /api/log/last` |
| `overrides` | as in "Fields that recur" |
| `mode`, `mode_until` | `normal`, `dim` or `off` (night mode); until `"HH:MM"` |
| `time`, `tz`, `time_synced_s` | `"HH:MM"` (null before network time); zone name; seconds since the last sync |
| `wake_until` | while `/api/wake` holds the schedule off, `"HH:MM"` |
| `schedule` | `{rule, set, until}`: the rule in force (by position), its playlist, its end |
| `cache` | `{state, prepared, total}`, see `GET /api/cache` |
| `connect` | Remote control, in a build with it (`features` has `"connect"`): `{enabled, registered, state, since_s, opened, reconnects, resumed, handshake_ms, refused, too_old, watched, last_error, last_error_s, waiting}`, as `GET /api/connect` (see "Remote control") |
| `context` | Follow RePlayOS: `{source:"replayos", enabled, state, system, platform, console, game, matches, since, seen, step, error}`; `state` `off`, `unreachable`, `attract`, `starting`, `game`, `cooldown`, for `since` s; `seen`: s since the box last answered a poll (null: not since the address was set; both null in the events) |
| `look`, `glow`, `glow_held` | tint and glow as applied; bytes the glow holds |
| `boot_formula` | null (no Formula as the start-up show this boot, or `boot_show` `off`), or `{"played": true}`, or `{"played": false, "error": why}` once the wordmark played in its place (`{"played": false}` alone while a card Formula is waited for) |
| `formula_look` | null, or the formula drawn over what plays: `{"source": "setting"\|"over_gif"\|"gif", "held": bytes (0: no room, the picture goes up as it is), "low": the lowest free heap while it has been held (0: not held), "yielded": null or its last give-back to the network, `{"cause": "upload"\|"refused"\|"download"\|"low"\|"floor", "heap": free bytes just before, "ago_s", "count": give-backs since boot}` (see [A look makes room for the network](firmware.md#a-look-makes-room-for-the-network)), "back_in_s": seconds before it may be taken again (0: not waiting), "frame_us": mean render, "frame_ms": its own frame time (0: it follows the picture), "jit": as `now_playing.formula.jit`, for the look's kernel}`, with `"error"` when the saved `look_formula` can no longer be drawn (e.g. after a firmware change). `"gif"`: the GIF on screen's own Formula (see "A GIF's own Formula"), in place of the setting's look until the next file; with `"gif_error"` when it does not build (the GIF plays as it is) |
| `max_brightness`, `brightness_safe_max`, `safe_start_until` | the saved ceiling; the safe default (144); uptime second the start-up limit ends (null after) |
| `scan` | null when the firmware cannot read the panel's scan position; else `{row_us, sync, blits, torn, in_pair, waited, wait_us, wait_max_us, gave_up, split_on, split, split_ok, unsplit, spin_us, retimed, beam, stream}`, counts since boot: `row_us` one row pair's share of the measured refresh (µs), `sync` = `panel_sync`; of the `blits`, `torn` left a seam (a row pair shown complete a refresh after another) and `in_pair` wrote a pair while it was being scanned; with `panel_sync`, `waited` waited for the scan (`wait_us` in all, wrapping; `wait_max_us`) and `gave_up` could not within the frame's time; with `panel_split` (`split_on`), `split` blits went up in two passes, `split_ok` of them with the bottom exactly one refresh after the top, and `unsplit` went up whole for want of time; `spin_us` the waits' busy part (µs in all, wrapping; the rest is asleep); `retimed` Formula frames whose tick came half a frame or more late, so the Formula's schedule restarted from the tick; `stream` a Formula look streamed to the panel a pair of rows at a time (no glow: see firmware.md, "A look makes room for the network"), its frames counted in `blits` and `torn` too: `{frames, torn, late_pairs, gave_up, planned_pair_us, pair_us, pair_max_us, late_first, late_max_us, targets, whole, part}`, frames written, of them torn, pairs whose write ended past the moment the scan reached them (each a seam), frames not paced for want of time; `planned_pair_us` what the last frame's pacing allowed a pair (drawing and write), `pair_us` what a pair has really cost (drawing, write and overheads: up at once, down slowly; the allowance is never less, plus an eighth), `pair_max_us` the costliest frame's mean a pair since boot. `late_first` the late pairs that were their frame's first, `late_max_us` the most a pair was late by (µs); `targets` `[now, next, after]` how many frames were paced for the current refresh, the next or the one after; `whole` and `part` `[frames, torn, late_pairs]` for frames of every row and for the rows changed under the look between its frames. `late_pairs` rising with `pair_us` near `planned_pair_us` says the allowance is short; with `late_first` close behind, one pair runs over now and then (the plan keeps a pair's slot in hand for it); `gave_up` rising says the budget is; `beam` racing the beam, the way Formulas play (a Formula's frames drawn in the panel's row-pair order, each pair written as soon as it is drawn, behind the scan, on the panel's refresh: every refresh for a 100 fps or `smooth` Formula, every 2nd for 50 fps; the governor holds a heavy one to every 2nd, 4th …; at a fast refresh (a panel timing of 212 Hz or faster) any whole number of refreshes, 50 fps keeping its 125 Hz frame rate (every 4th at 250 Hz), and no second pass (`split.second` stays 0); not a Formula's first frame, its JIT check, a `rate` formula, under the glow or a formula look, or while a transition runs: those go up as GIFs do): `{frames, late_frames, late_pairs, late_starts, retargets, waits, pair_waits, wait_us, write_us, pair_us, first_us, last_us, unread, split, blitted, mode_flips, lag_lo, lag_hi, interval}` — raced Formula frames, those with a pair written past its window (`late_pairs` in all: each shows a refresh late, a seam for that refresh), the starts past their window's late edge and of them those moved to the next refresh instead (a Formula held for two refreshes or more: over 1 late frame in 1,024 holds one whose own frame time is over three quarters of its budget for 2 for ~4,096 frames; a lighter one keeps its rate), frames that waited for their window at the start and pairs that waited for theirs (`wait_us` in all, wrapping), the µs spent writing pairs and in the pair hook altogether, writes included (both wrapping), the running means of when a frame's first and last pair are drawn (µs after its start), and frames not raced because the scan could not be read; `split` with `panel_split` (each raced frame's rows 16-31 shown a refresh after its rows 0-15, as a GIF's): `{on, carried, second, heavy, whole_pairs, bursts, late, pass_us, pass_write_us, spin_us, flushes, pass_missed, whole_for_loop, late_after_pass, pass_lost}` — raced frames whose bottom rows went up with the next frame's (a Formula drawn every refresh), in a second pass after the frame (every 2nd refresh or slower) or whole because the pass would not leave the next frame its time (its rows plus the loop's work before them plus 3.5 ms within the hold less a refresh, and rows of a refresh at most; entered after 8 such frames in a row, left at the first without and not entered again for 64), pairs sent whole in a split frame, the passes' bursts and their bottom rows written past their window (each shows a refresh late), µs in the passes (waits included, wrapping), writing in them and spinning in them (between frames: not in the Formula's render time), the times rows still waiting went up with another picture (a GIF, a transition, a pause), bottom rows a second pass had not written when the next frame began (it runs in the loop's sleep between frames, never inside a frame; they go up with that frame's pairs), frames sent whole because the loop had work coming (a settings write waits for one and the two after it go whole, the frames while the next file is stepped ahead and the last before a turn's end), starts late right after a pass step that ran past the loop's planned wake, and passes cut short by the scan lost (their rows written at once). A frame whose start is late, or whose tick is behind its due time so that the next frame comes too soon for the pass, goes whole. `blitted`: a Formula's frames the scan would have overtaken however they started (rows too slow for one refresh's windows), drawn whole and blitted paced instead (no split: raced frames that slow go whole too), locked onto the middle of a refresh, held a whole number of refreshes (not in `frames`); `mode_flips` the changes between raced and blitted; `lag_lo`, `lag_hi` the running means of how far a raced frame's pairs lag a line drawn at the scan's pace (µs; their spread beyond an even pace is what makes rows uneven); `interval` `{n, sum, sumsq, max}` the intervals between a Formula's frames as shown (raced: their target refreshes; blitted: their paced blit's), in tenths of a refresh, `sum` and `sumsq` wrapping, `max` the longest since the last read. The ESP32-S3 preview runs its panel double-buffered by default (no scan to race, so no `row_us`): `{buffers: 2, refresh_us, flips, flips_skipped, switched, flip_waits, flip_wait_us, flip_wait_max_us, flips_late, flips_late_wrap, flip_timeouts, back_hits, copied_pairs, shown, fb_bytes, desc_bytes, heap, beam}` — frames presented (`flips`; `flips_skipped` with nothing new written), switches seen (the DMA on the new buffer), pushes that waited for the last switch (`flip_wait_us` in all, wrapping; the longest), switches seen after the refresh they were due in (`flips_late_wrap`: flips asked in the descriptor ring's last two descriptors, whose link the DMA may already have read: a refresh later, expected), never seen, writes that found the DMA on the buffer being written (always 0), row pairs copied across, `shown` `{"1","2","3+"}` how many refreshes each frame was shown (from its switch to the next), each buffer's and descriptor ring's bytes and the internal heap `{before, largest_before, after, largest_after}` the driver's start; single-buffered (NVS `panel_bufs` 1, or too little heap) it is `buffers: 1, buffers_why, heap` before the fields above |
| `display` | how the display loop kept its time, since boot: `{wakes, wake_late, wake_max_us, spin_us, timer_task, publish_skipped, status_lock_us, status_build_us, status_cached, pre_start, commands}` — the loop's wakes, those over 100 µs after their time and the worst since boot (µs), the µs it spun waiting for its frame (it blocks until 0.4 ms before, then spins), `timer_task`: `true` while the wake (a timer run from its interrupt) also wakes ESP-IDF's esp_timer task each time, which keeps the timers that task runs (mDNS's `<name>.local` answers, `GET /api/events`) from stopping for good, `false` if that task was not found at boot (an error is logged; those timers can stop), `null` without the interrupt wake, frames whose status publish was skipped because a status read held it (the display never waits for one), the last status read's time holding that lock (a copy) and building in all (µs), status reads answered from the last answer (it is reused for 100 ms); `pre_start {n, us, mean_us, max_us, spikes}` a raced frame's time from the wake to its start (the loop's work, the tick, the frame's steps and draw stage; `spikes` over its running mean by 300 µs; `loop` and `frame` `{mean_us, spikes}`, a psi-probe build's only, the same split at the tick's start: the loop's own work before it, and the tick to the rows); `commands {n, us, max_us}` the loop's handling of what the HTTP handlers asked (loops that had any, µs in all, the longest); `buffers` where the display's hot memory is (a measurement: each `{at, bytes, pool}` or `null`, `pool` IDF's SRAM pool such as `SRAM2/15` or `SRAM1/7`): `formula` (the playing Formula's program and VM scratch), `ink`, `plane`, `kernel` (its JIT code), `arena` (`formula_arena`), `canvas`, `dma_rows` (the panel's DMA rows, `{at, end, bytes, pool, pool_end}`), `dma_desc`; `arena` `{hits, busy}` while `formula_arena` is in force, else `null`; `card_read_max_us` the display's longest single card read since the last `?take_read_max=1`; `uploads` `{paced, rate_kb_s, paced_ms, on_pct}`: uploads are read at `rate_kb_s` at most while a Formula plays near its frame budget (its mean render over `on_pct` % of the frame time, 60 by default, until 10 points under), full speed otherwise; `paced_ms` the time slept for it since boot. A dev field of `PUT /api/config`, `pace_on_pct` (1..100, live only, never saved), moves the start for a test |
| `?pools=1` | answers `{"pools":{"SRAM2/15":{used, blocks, free}, …}}` instead of the status: one walk of the heap, bytes in use and free per SRAM pool (a measurement) |
| `?take_read_max=1` | answers `{read_max_us, open_max_us}` instead of the status: the display's longest card read and open since the last ask, then both start again from 0 |

```sh
curl -s $DMD/api/status | jq .now_playing
```

### GET /api/log/last

The last crash's log lines: on a boot out of a crash (a panic, a stack
overflow, a watchdog, an out-of-memory abort), the newest ~1.7 KB of the
crashed run's console log, kept in RTC memory across the reset, oldest
first (the oldest cut at its start, `... `, when it does not fit whole),
colour codes removed, under one or three `#` lines naming the
restart (its `restarts[]` sequence number, also the `X-Restart` header),
what was going on, and for an unrecorded crash the last failed allocation
in full: its size, heap caps (`MALLOC_CAP_*`), task, time to the
millisecond, free heap, and up to 12 return addresses from the allocator up
(`addr2line -pfiaC -e <the release's ELF> <addresses>` names them; the
first few are the allocator's own frames). Kept until the next crash or a
power-on; also kept on a `wifi_heap` or `wifi_stuck` restart (one `#` line). `text/plain`
with `X-Content-Type-Options: nosniff`; the log is sent from where it is
kept, no copy (its headers take a few small strings). `404` when
no crash has left any.

```sh
curl -s $DMD/api/log/last
```

### GET /api/exists

`?path=<card path>`: whether a file or directory exists, its size.

Reply: `{"path","exists","size","is_dir"}`; `size` in bytes, null for a
directory or a miss.

Errors: `400` no `path=`, or not card-absolute.

```sh
curl -s "$DMD/api/exists?path=/filelist.txt"
```

### POST /api/test/clock

Only in the emulator's Connect image (the `connect-test` feature; a release,
a beta and every other build have no such route): `?unix=N` sets the
panel's clock to N seconds since 1970, so the lane can step it back in the
middle of a Formula's add (protocol 5.7); `?date_fail=1` instead makes the
next landing's dating fail, `?land_hold=N` makes the next landing hold
its Formula claimed N ms (at most 10,000) after its checks (with
`&at=between`: between its two renames, where a restart is a power cut), so
the lane can race other writers and adds with it, and
`?land_fail=task|card|rename1|rename2|aside|rename_in` makes the next landing
fail once at that step (its task not made, the card read back, a new
Formula's first or second rename, a refill's moving the stale `.psb` aside
or renaming the new one in). `200 {"ok":true}`; none of them: `400`. It logs `clock-test: …`, which `tools/release-test-features-check.sh`
refuses in a release image.

### GET /api/test/card-io

Only in the emulator's Connect image (`connect-test`): the card I/O the
network worker has done itself since boot, `{"reads":N,"writes":N,"dirs":N,"verifies":N}`
(sector transfers, directory opens; and `verifies`, the gallery signature checks run), so the lane can show a refused remote
command touched no card at all.

### POST /api/reboot

Replies `{"ok":true,"rebooting":true}`, stops any card write, restarts.
Test hooks, in `bench` builds only (a release has none): `?sd_fail=N`
(next N card mounts fail), `?sd_io_fail=N&sd_io_boots=B` (N card reads
fail on each of B boots), `?sd_fallback=clear` (forget the card's slow
clock at the next boot; see `POST /api/card/full-speed` for the live way),
`?panic=1` (replies `{"ok":true,"panicking":true}`, then panics on purpose;
`reset_reason` in `/api/status` reads `panic` after the restart, and
`restarts[0]` is `{"reason":"panic", "where":"http.rs:… test panic …"}`), and
`?overflow=1` (replies `{"ok":true,"overflowing":true}`, then overwrites the
httpd task's stack canary so FreeRTOS's overflow check fires; `restarts[0]`
is `{"reason":"stack_overflow", "where":"task httpd"}`).

```sh
curl -s -X POST $DMD/api/reboot
```

### POST /api/card/format

Formats the card FAT32, erasing it: `{"confirm":true}`, only for a card
that mounts but cannot be read (`sd.readable` false: exFAT). `202` `{"ok":true,"formatting":true}`; `sd.formatting`
until done (~a minute for 64 GB), then `sd.readable` true or
`sd.format_error`. `400` no `confirm`; `409` no card, a readable one, or a
format running.

```sh
curl -s $DMD/api/card/format --json '{"confirm":true}'
```

### POST /api/card/full-speed

"Try full speed again": forgets this card's slow clock (`sd.fallback`) and
returns it to 40 MHz, in place (no restart) when a card is in; with
`card_speed` `fast` it is then checked again, and slowed again at the first
error. `{"ok":true,"applied":"now","clock_khz":40000}`; `"applied":
"at_mount"` with no card; `"restart"` (with `"rebooting":true`) only if the
clock could not be changed in place. `409` when `card_speed` is `safe`. Test
hook (bench builds; a release ignores it): `?test_errors=N` fails the next N card transfers at full speed (the
check is skipped), to watch `fast` slow a good card down.

```sh
curl -s -X POST $DMD/api/card/full-speed
```

## Settings

**Where they are kept.** The settings that belong to what plays travel
with the card, in `/opendmd.json` at its root: brightness and its
ceiling, dwell, shuffle, platforms, the playlist (`set`), the time zone,
the schedule, transition, `auto_prepare`, Follow RePlayOS on/off and its
host, attract, look, glow, `look_formula`, `boot_show`, `boot_formula`, `panel_sync`,
`panel_split`, `formula_jit`, `formula_arena`, `beta_updates`, `network`. A change is
on the card the moment it is saved, whatever plays. The device keeps the
rest itself, never on the card: the WiFi details and name, the
location (`lat`, `lon`), the API key and the RePlayOS code (secrets), the
card's clock and its slow-clock record, and the panel timing. The
location is never in `/api/status` or a link either. It also keeps a copy of everything, what it
runs on until a card is read and with no card at all.

The file is JSON, by the names below, sealed with a last member `"crc"`;
it is saved as `opendmd.json.new`, then the old one becomes
`opendmd.json.bak` and the new one takes its name, so a power cut leaves
the old settings or the new. It may be edited on a PC (the seal is then
ignored): a value the device would refuse over the API is kept as it was,
with a log line. A card from another display brings its settings; this
display's WiFi and secrets stay. A card without the file gets one, from
the settings in force, when it is first read. Copying the pack onto a
card, or formatting it, leaves no settings file: the next boot writes one.

### GET /api/config

The saved settings (never the WiFi password or the RePlayOS code).

| field | type, default | meaning |
|---|---|---|
| `wifi_ssid` | string | network to join |
| `wifi_pass_set` | bool | a password is saved (write it as `wifi_pass`) |
| `wifi_eap_user` | string, `""` | a work or school network's username (802.1X, WPA-Enterprise: see "Network"); `""`: none (WPA2/WPA3 Personal or open) |
| `wifi_eap_identity` | string, `""` | its outer (anonymous) identity, if the network gives one (`anonymous@example.edu`); `""`: the username |
| `wifi_eap_ttls` | `mschapv2` | TTLS's inner method: `mschapv2`, `pap`, `mschap` or `chap` (PEAP's is always MSCHAPv2) |
| `brightness` | 0..=`max_brightness`, 96 | panel brightness |
| `max_brightness` | 16..=255, 144 | the ceiling `brightness` may not pass |
| `dwell_min`, `dwell_max` | seconds, 1 and 30 | how long a file in a playlist stays up: whole loops until `dwell_min` has passed, cut off at `dwell_max`; a `loop forever` Formula `dwell_max` (below 1 reads as 1; `dwell_max` ≥ `dwell_min`, else `400`) |
| `shuffle` | bool, true | shuffle the playlist |
| `platforms` | string, `""` | comma-separated platform prefixes to play, e.g. `"MD,SNES"`; empty = all |
| `set` | string, `""` | the playlist (see "Fields that recur") |
| `hostname` | string, `"opendmd"` | name on the network (`opendmd.local`): 1-32 of `a-z 0-9 -`, no `-` at either end (lowercased) |
| `tz`, `tz_name` | strings, `"UTC0"`, `"UTC"` | POSIX time zone (`GMT0IST,M3.5.0/1,M10.5.0`, ≤ 64 bytes, not empty); its display name (≤ 64 bytes) |
| `transition` | `dissolve` | `dissolve`, `wipe_left`, `wipe_right`, `wipe_down`, `wipe_up`, `blinds`, `push`, `fade`, `none` |
| `transition_ms` | 20..=2000, 400 | transition length |
| `auto_prepare` | `idle` | prepare copies by itself: `idle` (only while the panel is dark or paused), `always` (also slowly while a prepared GIF plays), `off` |
| `follow` | bool, false | Follow RePlayOS |
| `follow_host` | string | the RePlayOS box, `host` or `host:port` (≤ 64; the port 1-65535 in digits, else 400; RePlayOS's 55356 without one): an address, a DNS name or a `.local` name (mDNS) |
| `follow_code_set` | bool | its code is saved (write it as `follow_code`, ≤ 64 bytes, one line) |
| `attract_set` | string or null | the playlist shown in RePlayOS's menus; null = the current one |
| `attract` | string, `""` | only `""` (the playlist): anything else (`"clock"`, `"text:…"`, `"fx:…"`) is `400` (`attract must be "" (the playlist): the clock, the scrolling text and the built-in effects are gone; for a Formula (a clock is one), make a playlist of it and choose it as attract_set`). A `clock`, `text:…` or `fx:` value stored by an earlier firmware reads as `""`, with one log line at boot |
| `look` | `colour` | tint: `colour` (`color`), `amber`, `red`, `green`, `blue`, `white` |
| `glow` | `off` | phosphor glow: `off`, `short`, `long` |
| `look_formula` | `""` | a formula drawn over everything that plays, before the tint and glow: `""`, a bundled Formula by name (`@formula:<stem>`), one of yours on the card (`/formulas/<stem>.psi`, maybe `?a=…`; built again once the card is mounted and whenever its `.psb` is written; cleared when the `.psi` is deleted) or inline, `@formula?psb=…` (≤ 2,048 B, else `413`: save it and set it by name; any Formula on a build without Formulas is a `400`, `Formulas aren’t in this firmware build`; one that does not compile, is too heavy to draw over GIFs (12 ms estimated), or covers the GIF entirely is a `400` with the reason, nothing saved). How it goes over the GIF is the formula's own `look [blend] [amount]` line (`look screen 40`: its colour put on the GIF with the screen blend, covering 40 %; no line, or `look` alone: the formula as it is, over at 100 %); its name is its `name "…"` line. The web app offers Formulas that declare `look` |
| `network` | `"on"` | WiFi at all, `"on"` or `"off"`, from the next boot (a change answers `reboot_required: true`). `"off"`: no WiFi driver, no station, no setup network, no mDNS or time sync, and no HTTP server: this API and the web app are unreachable, and the display plays its card. With no clock, the schedule and night mode do nothing, Follow RePlayOS does nothing, and a Formula that reads the time (`hour`, `minute`, `second`) does not play: a playlist moves past it, a look or start-up show of it is not drawn (none; the wordmark). Turned back on by the card's `/opendmd.json` (`"network": "on"`: the file is a patch, so a missing key changes nothing) or by Improv Serial's WiFi settings over USB (the installer's Connect to Wi-Fi), which joins the network, saves it with `network` on, answers and restarts. The card's value wins over the display's once the card is read. Anything else is a `400` |
| `boot_show` | `short` | start-up show: `off`, `short`, `full` (from the next boot) |
| `boot_formula` | `""` | what the start-up show plays, from the next boot: `""`, the OpenDMD wordmark, or a Formula in its place, named as `look_formula` names one (a bundled Formula by name, one of yours on the card, `/formulas/<stem>.psi`, maybe `?a=…`, or inline `@formula?psb=…` ≤ 2,048 B, else `413`). It plays for `boot_show`'s length (none with `off`) and ends when the wordmark's show would, with the information line over it only when there is something to say (the setup network to join, a card problem, the address, "Updated to v…"; never the version), and the status card, the setup screen and the update notices take over from it as from the wordmark. One that does not compile, is too heavy for the show (12 ms estimated) or is not on the card is a `400` with the reason, nothing saved; one that no longer builds at boot (missing, broken, out of memory, no card, or the card not ready within half a second; a card that mounts later plays it from the next start) plays the wordmark, with `boot_formula.error` in the status saying why. Deleting its `.psi` clears it |
| `panel_sync` | `true` | refresh-synchronised frames: each frame waits (within its slack before the next) for a point in the panel's scan where writing it shows no seam; applied at once. `/api/status` `scan` counts seams either way. Formulas race the beam either way (`scan.beam`) |
| `panel_split` | `true` | with `panel_sync`: each frame's bottom half (rows 16-31) goes up a refresh after its top half. The panel lights rows r and r+16 together, top to bottom, so a frame shown whole is lit almost a refresh later at row 15 than at row 16 (moving edges step at the half line); split, the lighting time rises smoothly down all 32 rows. A frame whose next is due too soon for the second pass goes up whole. Formulas raced on the beam split the same way, with or without `panel_sync` (`scan.beam.split`). A formula look streamed to the panel (no glow: see "A look makes room for the network" in firmware.md) is not split: each pair goes up whole, both its rows in one refresh, so the step at the half line shows under a look as it would without the split; applied at once |
| `formula_jit` | `true` | the narrow JIT for Formulas on the ESP32: a Formula's pixel stage compiled to machine code at its first frame, checked against the VM there, then drawing the same bytes faster. `false` is the kill switch: every Formula plays on the VM (a kernel held is let go at its next frame). `/api/status` `now_playing.formula.jit` says which draws |
| `formula_arena` | `false` | a dev setting, in force from the next boot: a Formula's memory (its program and VM scratch, ink and paint planes, ~19 KB) from one block set aside at boot before the network starts, so it lands in the same SRAM pool every time (`display.buffers`; the A/B for the upload residual). Costs that block for the whole boot |
| `card_speed` | `safe` | the card's SPI clock: `safe` (20 MHz), `fast` (40 MHz; at a card error, 20 MHz from then on for that card, changed in place with the transfer retried, so nothing restarts), `full` (API and bench only: always 40 MHz, never slowed; errors restart the display as a failing card does). 20 MHz is the default because the SD spec only promises SPI up to 25 MHz, and a marginal card at 40 MHz was measured returning wrong data with no error; at 20 MHz the card still reads several times faster than playback (tens of KB/s) or WiFi downloads (~300 KB/s) use it. Older firmware's `auto` reads as `safe` |
| `beta_updates` | `false` | "Get beta updates" (Settings › Updates): the web app's Check for updates reads `https://opendmd.dev/install/beta.json` (the newest release, beta or final) instead of `install/release.json` (the newest final release). The device only keeps the choice, so every browser sees the same one; turning it off installs nothing older (a display on a beta stays on it until a final release newer than it comes out) |
| `lat`, `lon` | numbers or null, null | where the panel is, in degrees (north and east positive, two decimals: 0.01° is about 1 km), for the built-in inputs Formulas read: `daylight`, `sun.alt` and `season` need it (`moon.phase` and `yearday` need only the clock); both null when none is set |
| `panel` | object | panel timing: `clk_phase` true (rising edge) or false, `latch_blanking` 1..=4 (1), `driver` `shiftreg`, `fm6126a`, `fm6124`, `icn2038s`, `mbi5124`, `dp3246`, `i2s_speed` 8, 16 or 20 (8): the data clock asked for, MHz, which the ESP32 runs at 10 MHz for 8 and 20 MHz for both 16 and 20 (the ESP32-S3 runs it as asked), `min_refresh` 30..=240 Hz (60): the least refresh the driver library's own sum must reach, which on the ESP32 is not the real refresh (the default's real refresh is 125 Hz: `/api/status` `refresh_us`; docs/firmware.md, Panel timing, lists what each pair gives) |
| `panel_now`, `panel_next`, `panel_trial_s` | | what runs; what a restart would run, else null; seconds until the trial reverts, else null |

```sh
curl -s $DMD/api/config
```

### PUT /api/config

A partial update: only the fields to change, named as above (plus
`wifi_pass`, and `follow_code`, `""` clearing it). Applied at once:
brightness, look and glow repaint the panel; a transition applies from the
next file; a new `set`, `platforms` or `shuffle` rebuilds the playlist in
place; a new `hostname` at once (mDNS re-announces, status `mdns` says the
name it took; DHCP sends it from the next lease renewal); a location at
once (the sky's inputs are worked out again). WiFi changes take effect
after a reboot. `formula_keep`, a setting older web apps send (and older
`/opendmd.json` files hold), is taken with any value and ignored: what is
played by hand always stays until something else plays.

The location goes as a pair: `{"lat":51.51,"lon":-0.13}` sets it (rounded
to 0.01°; `lat` −90..90, `lon` −180..180, else `400`),
`{"lat":null,"lon":null}` clears it, and one without the other is a `400`
(`lat and lon go together`).

A work or school login goes with the WiFi: `wifi_eap_user` and
`wifi_eap_identity` are at most 128 bytes each, one line (else `400`), and
with a username `wifi_pass` (its password) is at most 128 bytes.

Panel timing is tried: a `panel` object (any of its fields) runs for 60 s,
then reverts unless `"panel_confirm":true` keeps it (`false` undoes it; with
`panel`, it saves at once). `clk_phase` and `latch_blanking` apply live; the
others at a restart, and revert with one. `"panel":null` saves the defaults.

Reply: `{"ok":true, entries, index, index_ms, overrides,
"brightness", "max_brightness", "reboot_required", "panel", …}` (the
playlist fields as in "Fields that recur", the panel ones as above;
`reboot_required`: a WiFi or panel change waits for a reboot). With
`card_speed`, `card_speed_applied`: `now` (the clock changed in place),
`at_mount` (no card in), `restart` (the clock could not be changed in place: saved, and the device restarts after the reply).

Errors (nothing saved): `400` a value out of range or not one of the names
(the message says which), e.g. `brightness N is above the maximum M; raise
Maximum brightness first` (lowering `max_brightness` below the saved
`brightness` lowers it too); `404 {"error":"set not found"}` the playlist
does not open; `409` a confirm with no trial, or a taken `hostname` (below); `413` over 8 KB. With a
card in, a new `platforms` (or a `set` change with a filter kept) is checked
against the playlist that would be in force (a schedule rule's `set` if one
applies) before anything is saved: one that would leave it empty is a `400`
naming the filter; one whose playlist cannot be built at all is refused too
(`500`, nothing saved). Follow RePlayOS's game and attract playlists are not
checked up front; if a filter leaves nothing to play, Now says so and offers
Clear filter.

```sh
curl -s -X PUT $DMD/api/config --json '{"brightness":64,"transition":"wipe_left","transition_ms":300}'
curl -s -X PUT $DMD/api/config --json '{"set":"consoles","shuffle":true}'
curl -s -X PUT $DMD/api/config --json '{"panel":{"clk_phase":false}}'
curl -s -X PUT $DMD/api/config --json '{"lat":53.35,"lon":-6.26}'
```

### GET /api/name-check

`?name=kitchen`: does another device answer to `kitchen.local`? Asked over
mDNS (a 1.2 s query; up to 3 s with the network worker busy): `{"name","valid","taken","by"}` (`by` its address;
`taken` null if it could not ask: an invalid name, setup mode, the network
busy; never for this display's own name). A taken `hostname` in `PUT
/api/config` is a `409` `{"error":"name taken: …","name","by"}`.

### POST /api/panel/test

The guided panel-timing test: the panel shows four test pictures, each
under A then B (2 s each, the letter in the bottom-right corner), and
nothing plays. `{"setting":"clk_phase"}` (A rising, B falling) or
`"latch_blanking"` (A as saved, B two more, at most 4; from 4, two fewer)
starts or restarts it; `{"stop":true}` ends it. It also ends after 120 s
or on any `PUT /api/config`; either way the saved timing and playback come
back. Nothing is saved (`panel_now` stays the saved values): save the pick
with `{"panel":{"<setting>":<value>},"panel_confirm":true}`
(`panel_confirm` alone confirms a running trial, and the test is none:
`409`). Reply: `{"ok":true, "setting","a","b",
"left_s"}` (`a`, `b` as `panel`). `409` during a trial, with a change
waiting for a restart, with the panel off for the night, or `clk_phase`
on `mbi5124`/`dp3246`.

```sh
curl -s $DMD/api/panel/test --json '{"setting":"clk_phase"}'
```

### GET /api/wifi/scan

The networks in range (2.4 GHz, named, the strongest of each name), a
couple of seconds' scan: `[{"ssid","rssi","channel","auth","secure"}]`,
`rssi` in dBm. `auth` is `Open`, `WEP`, `WPA`, `WPA2`, `WPA/WPA2`,
`WPA2-Ent` (a work or school network: 802.1X), `WPA3`, `WPA2/WPA3`,
`WAPI`, or `Other` for a mode without a name here (WPA3-Enterprise among
them). At most 24 names. It works in setup (access-point) mode too (the
setup network runs as AP+STA for it). `504` if it takes over 12 s; `503` +
`Retry-After: 5` when the heap is too low for a scan (under 16 KB free or no
4 KB block: the WiFi driver holds every answering network on it until it is
read), and an empty list if it got that low by the time the scan was due.

```sh
curl -s $DMD/api/wifi/scan
```

## Files and GIFs

The card's files are served as they are:

| method | path | what |
|---|---|---|
| GET | `/gifs/…` | a GIF |
| GET | `/sets/…` | a playlist (`/sets/<name>.txt`) or its overrides (`.meta`) |
| GET | `/cache/…` | a prepared copy |
| GET | `/formulas/…` | one of the user's Formulas (`/formulas/<stem>.psi`, written with `PUT /api/files/formulas/<stem>.psi`) |
| GET | `/filelist.txt`, `/filelist.<x>` | a playlist at the card's root |

With a `Content-Length`. An image (`.gif`, `.png`, `.jpg`, `.webp`) goes
out as its own type; anything else, playlists and `.meta` included, as
`application/octet-stream` with `Content-Disposition: attachment`, so no
card file can run as a page on the display's origin. Playlists and
`.meta` are `no-cache`. A missing file is a `404`.

```sh
curl -s -O $DMD/gifs/Consoles/SNES_Super_Metroid_01.gif
```

### Formulas compiled on the display

Each card Formula, `/formulas/<stem>.psi`, plays from its compiled file beside
it, `/formulas/<stem>.psb` (what the web app writes when it saves one, or `psi
build`). Once the display has mounted a card and started playing (GIFs play
meanwhile), it checks the folder in one pass, before WiFi starts (the most
memory a compile will have: a running display with WiFi up has too little
for most), and compiles, one at a time, for 30 s at most, every
`.psi` whose `.psb` is missing, older than its `.psi` (FAT's 2 s stamps) or for
another version of the compiled format (`psi_abi`: the headers are read only
when the version may have changed since the last check, which
`/formulas/.psb-abi` records). Until one is ready a playlist skips it and a
look or start-up show of it is not drawn; a look is built again once its
`.psb` is written. The `.psb` is given the `.psi`'s date, so it stays current
until the source changes. A source that does not compile is marked (its `.psb`
holds the mark, which plays as "this Formula does not compile") and not tried
again until it changes. A compile the memory cannot hold, or one a busy card
put off, is tried again later: a finite number of retries (20, 30 s apart,
with WiFi off; 2, 60 s apart, with it on; 2 s apart right after one that
compiled), one compile each, the memory ones only once the heap has room;
failing that, at the next start. A compile holds the card as a file transfer does: the playback
cache's builder waits for it. A `.psb` refused where
it plays (damaged, or another version's) is prepared again: by the next retry
if one is due, else at the next start.
While a `.psb` is being written, a `PUT`, `DELETE` or move of that Formula
(or of `/formulas` itself) waits for it, up to 1 s, else `503` "the display
is preparing this Formula; try again in a moment" (nothing done: ask again). It happens whether or not the network
is on. The log has a line for each and a summary; the counts are
`/api/status` `card_formulas`, set after the first pass and after each
retry, and counted again ~2 s after any `PUT`, `DELETE` or move in
`/formulas` (so a Formula deleted, or one the web app prepared, shows at once).
A compile needs its stack and the source's largest list (its tokens) as two
free blocks besides the memory it uses; one that can't have them is "short of
memory" (the log says what it needs). `card_formulas.unprepared` counts the
Formulas the display can't play until they are prepared: the web app, which has
the same compiler, prepares them (writes each `.psb`) whenever it sees any.
Another version's `.psb` is moved to `/formulas/.abi<N>/` before it is first
compiled over, and a start of a version whose folder is there puts its
unchanged files back instead of compiling (`docs/ota.md`). A compile keeps a
heap reserve and stops after 5 s (or at the boot's 30 s), as short of memory;
while the boot's pass compiles, the status card says "Preparing Formulas".

### A GIF's own Formula

A GIF can have a Formula of its own, drawn over it whenever it plays: sparks
for a blacksmith's hammer, firelight for a hearth. It is two files found
from the GIF's name: the GIF `/gifs/Originals/Blacksmith.gif` has
`/formulas/gifs/Originals/Blacksmith.psi` and its compiled file
`/formulas/gifs/Originals/Blacksmith.psb` beside it. The GIF itself is never
changed.

```sh
curl -s -X PUT --data-binary @Blacksmith.psi $DMD/api/files/formulas/gifs/Originals/Blacksmith.psi
curl -s -X PUT --data-binary @Blacksmith.psb $DMD/api/files/formulas/gifs/Originals/Blacksmith.psb
```

Write the `.psb` too (`psi build`, or the web app): the display compiles
these only at a start, with the card's other Formulas. From the next time
the GIF comes on, its Formula is drawn over it, in step with it: `t` and
`gif.t` count from the GIF's first frame, `gif.frame` is the frame on
screen and `gif.loop` the loops since it came on (`docs/psi-spec.md`). It
takes the place of the `look_formula` look while that GIF plays; the look
is back with the next file (`formula_look.source` says which is drawn). The
editor's Formula over the GIF (`over_gif`) takes the place of both while
it is shown. It gives way to
the network as a look does
([A look makes room for the network](firmware.md#a-look-makes-room-for-the-network)).
A GIF moved or deleted through `/api/files` takes its Formula's files with
it. The Formulas list (`/formulas/*.psi`) does not show these.

### GET /api/files

`?dir=<card path>` (default `/`), `&sizes=1` for sizes. A directory
listing, streamed:

`{"dir":"/gifs","entries":[{"name","size","dir"}],"count":N,"sizes":bool}`

`size` is null without `sizes=1`: each costs a directory scan, minutes for
a folder of thousands. `404` no such directory.

`&names=1` (a `/gifs/<folder>`, no `sizes`): the folder's file names from
the card's names file (`/cache/.names`, written with the FAT index, and
alone when an index has none; that folder's part read alone) and the
changes since, with no folder walk, streamed: the same shape, sizes null,
`"names":true`. When the names file can't be
trusted (none yet, a folder added or removed since) it is a listing
(no `"names"`). For naming a new file: a name taken since can still be
met, which `PUT …?new=1` refuses.

```sh
curl -s "$DMD/api/files?dir=/sets&sizes=1"
```

### PUT /api/files/&lt;path&gt;

Write a file anywhere on the card, the body its bytes; directories are
created, a file replaced (the display moves off it first).

Reply: `{"ok":true,"path":"/…","bytes":N}`.

`?new=1`: create only. `409` if the file is there (nothing written); a
failed upload leaves no file.

A playlist (`/filelist.*`, `/sets/*` but for a name starting with a dot)
is installed as by `PUT /api/sets/<name>`, with its reply; a dot-file in
`/sets/` (the web app's lists: `.smooth`, `.tags`, `.smart`) is a plain
file, written whether or not anything is playing; an overrides file (`.meta`)
rebuilds its playlist if in play. With a GIF, upload its prepared copy
too, or forget the old one. The compiled file of the Formula that
`look_formula` names (`/formulas/<stem>.psb`) rebuilds the look at once.
One that doesn't build, or a deleted `.psb`, leaves the look off, with
`formula_look.error` saying why, until a good `.psb` is written (the
display short of memory just then tries again a second later).

Errors: `400` the path is not allowed (below); `408` the body stalled;
`409` with `?new=1`, the file exists; `503` busy, or the display did not let
go of the file (retry).

**Write paths** (PUT, DELETE, move, `POST /api/cache/forget`) must stay on
the card and be spelled the one way: no empty, `.` or `..` component
(`gifs//x.gif`), none ending in a dot or a space (FAT drops them), and no
8.3 short name (`NAME~1.GIF`, `CONSOL~2`: it names a file whose long name
is something else, so its prepared copy and whether the display has it
open could not be told). Use the long name. The `400` says so. Reads by
path are held to the same rules, except that an 8.3 name is read as FAT
reads it.

```sh
curl -s -X PUT --data-binary @Super_Metroid.gif $DMD/api/files/gifs/Consoles/SNES_Super_Metroid_01.gif
```

### DELETE /api/files/&lt;path&gt;

Delete a file (the display moves off it first): a GIF with its prepared
copy, a playlist with its index; an overrides file rebuilds its playlist.
The Formula that `look_formula` names (`/formulas/<stem>.psi`) takes the
look with it: `look_formula` becomes `""`; and the one `boot_formula`
names, the start-up show's: `boot_formula` becomes `""` (the wordmark from
the next boot). A GIF takes its own Formula with it
(`/formulas/gifs/…`, see "A GIF's own Formula"). An empty directory too
(`409` if it is not empty). Reply: `{"ok":true}`, and for a GIF
`"formula":"removed"|"none"|"left"` (`left`: the display was compiling
it just then; its files stay, and play only if a GIF of that name comes
back).

`?recursive=1` removes a whole directory, only under `/cache/` (and the
retired `/odm/`), else `400`; 4 s of work a request:
`{"ok":true,"path","removed":N,"done":bool}`, ask again until `done`.

Errors: `400` the path is not allowed (see PUT); `404` not there; `409`
the playlist in play, or a directory not empty; `503` the display did not
let go of the file (retry).

```sh
curl -s -X DELETE $DMD/api/files/gifs/Consoles/SNES_Super_Metroid_01.gif
curl -s -X DELETE "$DMD/api/files/cache?recursive=1"
```

### POST /api/files/move

Rename a GIF: `{"from":"/gifs/A/x.gif","to":"/gifs/B/y.gif"}`. Its prepared
copy follows, and so does its own Formula (`/formulas/gifs/A/x.psi` and
`.psb` become `/formulas/gifs/B/y.psi` and `.psb`; a Formula already at the
new name, left with no GIF, is replaced). Playlists and overrides are *not*
rewritten (the web app does that).

Reply: `{"ok":true,"from","to","copy":"moved"|"removed"|"none","smooth":bool,"failed":bool,"formula":"moved"|"none"|"left"}`
(`left`: the Formula could not be moved, or the display was compiling it
just then; it stays at the old name).

Errors: `400` not two different `/gifs/….gif` paths (spelled as PUT's
write paths); `404` no `from`; `409` `to` exists (a change of case is
fine); `503` the display did not let go of either file (retry).

```sh
curl -s $DMD/api/files/move --json '{"from":"/gifs/Other/a.gif","to":"/gifs/Arcade/ARCADE_A_01.gif"}'
```

## Playlists

A playlist is a text file, a card path a line: read at `/sets/<name>.txt`,
listed by `GET /api/files?dir=/sets`, picked by `PUT /api/config {"set":…}`,
deleted by `DELETE /api/files/sets/<name>.txt`.

### PUT /api/sets/&lt;name&gt;

Write `/sets/<name>.txt` (`.txt` added if missing), the body the file;
reindexed at once if in play.

Reply: `{"ok":true,"path":"/sdcard/sets/<name>.txt", entries, index,
index_ms, overrides}`. `400` a name with `/` or `..`.

```sh
printf '/gifs/Consoles/SNES_Super_Metroid_01.gif\n' > consoles.txt
curl -s -X PUT --data-binary @consoles.txt $DMD/api/sets/consoles
```

### PUT /api/manifest

The same for the card's default playlist, `/filelist.txt`.

```sh
curl -s -X PUT --data-binary @filelist.txt $DMD/api/manifest
```

### POST /api/reindex

Rebuild the playlist in play's index (after the card changed some other
way). Reply: `{"ok":true, entries, "index":"built", index_ms, …}`.

```sh
curl -s -X POST $DMD/api/reindex
```

## Overrides and schedule

### GET /api/overrides

`?set=<playlist name>`. A playlist's per-GIF overrides, streamed:

`{"set","playlist":"/filelist.txt","overrides":[{"path", "w"?, "dwell"?, "dwell_x"?, "loops"?}]}`

`w` weight (Favourite 3, Play less 0.5); `dwell` seconds,
or `dwell_x` times the usual (whole loops: its usual turn's loops times
`dwell_x`, rounded up, at most `dwell_max` times `dwell_x`; a GIF the same);
`loops` (none for a `loop forever` Formula, which has no loop to count). To change them, write the `.meta`
beside the playlist (`/sets/<name>.meta`, `/filelist.meta`), a line per GIF:
its path, then tab-separated `w=<n>`, `dwell=<s>` or `dwell=<k>x`,
`loops=<n>` (anything else on the line is skipped, as earlier firmware's
`never` now is: that GIF plays again).

```sh
curl -s "$DMD/api/overrides?set="
printf '/gifs/Consoles/SNES_Super_Metroid_01.gif\tw=3\n' > filelist.meta
curl -s -X PUT --data-binary @filelist.meta $DMD/api/files/filelist.meta
```

### GET /api/schedule

The schedule as saved, or `{"rules":[],"night":null}`.

```sh
curl -s $DMD/api/schedule
```

### PUT /api/schedule

Replace the schedule (≤ 2 KB, at most 16 rules):

```json
{"rules":[{"days":[],"from":"00:00","to":"00:00","set":"filelist.hall","dates":["10-01","10-31"]},
          {"days":[1,2,3,4,5],"from":"18:00","to":"23:00","set":"consoles","brightness":96}],
 "night":{"from":"23:30","to":"07:00","mode":"off","brightness":8}}
```

`days` 1 (Monday) to 7 (empty or absent: every day); `dates` the first
and last day of the year it runs, `"MM-DD"`, inclusive, wrapping over New
Year when the last is earlier (`["12-27","01-06"]`; absent: every day of
the year); `set` and `brightness` optional. The first matching rule wins;
`to` ≤ `from` runs past midnight (and belongs to the day and date it
starts), `to` = `from` is the whole day. `night` (every day, beats every rule) has `mode` `"off"` (panel
dark) or `"dim"` (at `brightness`, default 8). With `"sun":true` it runs
from sunset to sunrise at the saved location (`lat`/`lon` in
`/api/config`) instead of `from`–`to` (which may stay, unused), starting
`offset` minutes after sunset and ending as long before sunrise (−180 to
180, default 0; negative: before sunset, after sunrise); without a
location it stays off. Status `mode_until` is then when it ends (`null`
in a polar night). Rules change what plays, not the saved
settings. Nothing applies before the clock is set from the network.

Reply: `{"ok":true,"rules":N,"night":bool}`. Errors: `400` a bad time, day,
date, mode, offset or playlist name (the message names the rule); `404` `set not found:
<names>`; `413` over 2 KB.

```sh
curl -s -X PUT $DMD/api/schedule --json '{"rules":[],"night":{"from":"00:00","to":"07:00","mode":"off"}}'
```

### POST /api/wake

Suspend the schedule for a while (normal mode, the saved playlist):
`{"minutes":N}`, 0..=1440; 0 resumes it now. Reply:
`{"ok":true,"minutes":N,"wake_until":"HH:MM"|null}`. `400` over 1440.

```sh
curl -s $DMD/api/wake --json '{"minutes":60}'
```

## Prepared copies

A prepared copy is a smaller GIF the display plays in place of the original.
The display makes them itself while the panel is dark or paused
(`auto_prepare`; `always` adds a slow drip while a prepared GIF plays); the web app makes them
faster and uploads them to `/cache/<Category>/<xx>/<name>.gif`
(`docs/cache-format.md`).

### GET /api/cache

How many of the playlist's files are prepared:

`{"total","prepared","state","count_ms","auto"}`: the playlist's length;
how many have a copy or play as they are (null until counted); `"counting"` or `"ready"` (poll
until ready); the last count's ms. `auto`, the display's own preparing:
`{"mode","state","reason","policy","session","failed","avg_full_s","avg_drip_s","eta_s","current"}`:
`mode` = `auto_prepare`; `state` `idle`, `running`, `paused`, `done`;
`reason` it is not running (`off`, `playing`, `gif on screen` (an
original plays), `late frame` (held off a while after a visibly late
frame), `low memory`, `busy`, `transition`,
`reindex`, `no playlist`, `card error`);
`policy` `full` or `drip` (pace); `session` copies since boot; `failed`
GIFs it cannot prepare; `avg_*_s` s per file per pace; `eta_s` s left at
the full pace; `current` the GIF in hand.

```sh
curl -s $DMD/api/cache
```

### GET /api/cache/list

Every prepared copy, streamed: `{"paths":["/cache/…"],"count":N}`.
Subtract it from a playlist for what is left to prepare.

```sh
curl -s $DMD/api/cache/list | jq .count
```

### GET /api/cache/failed

The GIFs with no copy, streamed:
`[{"path":"/gifs/…","reason":"image truncated"}]`, `[]` if none. Reason
`more than 256 colours…`: it plays as it is (done).

```sh
curl -s $DMD/api/cache/failed
```

### POST /api/cache/failed

Record a GIF the browser could not prepare either (or one that plays as it
is), so the display skips it too: `{"path":"/gifs/….gif","reason":string}` (kept to one line, ≤ 200
characters). Reply: `{"ok":true,"path","added":bool}` (false: it was
there). `400` not a `/gifs/….gif` path.

```sh
curl -s $DMD/api/cache/failed --json '{"path":"/gifs/Other/broken.gif","reason":"image truncated"}'
```

### DELETE /api/cache/failed

Forget the whole list, so replaced GIFs are tried again. Reply:
`{"ok":true,"cleared":bool}` (false: none).

```sh
curl -s -X DELETE $DMD/api/cache/failed
```

### POST /api/cache/forget

Delete one GIF's prepared copy (after replacing the GIF):
`{"path":"/gifs/….gif"}` (on the panel, the display moves on first).
Reply: `{"ok":true,"path","removed":bool}`. `400` not a `/gifs/….gif` path.

```sh
curl -s $DMD/api/cache/forget --json '{"path":"/gifs/Consoles/SNES_Super_Metroid_01.gif"}'
```

## Follow RePlayOS

With `follow` on, the panel follows a RePlayOS box: the game's art while a
game runs, the attract playlist in the menus (`attract` is always `""` now). Set with
`PUT /api/config` (`follow`, `follow_host`, `follow_code`, `attract_set`,
`attract`); its state is `/api/status` `context`.

### POST /api/follow/test

Ask the box for its version and status, saving nothing:
`{"host"?: string, "code"?: string}` (absent: the saved ones; an empty body
is fine). Up to ~20 s. The saved code goes only to the saved host: a
`host` that is another one needs its own `code` (`400` without, when a
code is saved). Likewise `PUT /api/config` with a new `follow_host` and no
`follow_code` forgets the saved code.

Reply: `{"ok","reachable","version","status","view","system","game","error"}`;
`status` is the box's HTTP status (401: wrong code). An early failure has
only `ok`, `reachable`, `error` (and `version`).

```sh
curl -s $DMD/api/follow/test --json '{"host":"192.0.2.20","code":"1234"}'
```

## Remote control

In a build with it (`/api/status` `features` has `"connect"`), the panel
can be controlled from away from home through the OpenDMD Connect server
(`docs/connect-protocol.md`): one outbound connection from the panel,
nothing opened on the home network. It is off until switched on here, and
the LAN API stays the only full tier: a remote controller can only play,
skip, go back, pause, set the brightness and the playlist, list the
playlists and the controllers, add or remove a controller, rename the
panel and send a GIF (with its prepared copy: it lands in `/gifs/Sent/`,
in no playlist, and stays on the panel until something else plays, as
`POST /api/play`; at most 512 KB each and 8 MB a day; a LAN
upload under way makes a send wait or refuses it), each command signed by
a key the panel itself paired.

### GET /api/connect

`{"enabled","registered","name","controllers","pairing",…}` with the
summary fields of `/api/status` `connect`. `registered`: the panel has its
Connect identity. `name`: the name a controller gave it (`""`: its
hostname is shown). `controllers`: `[{k, label, f, added, added_by,
last_s}]`, `k` the key's id (16 hex digits), `f` 1 for a key paired on the
panel (it may add others), `added` Unix seconds (0: no clock then),
`added_by` the key that added it (`null`: paired on the panel).
`pairing`: an open pairing window, `{"expires_s", "qr"}` (seconds left,
whether the panel shows its QR code), else `null`; its secret is never
shown here (only `POST /api/connect/pair`'s caller gets the link). `state` is
`off`, `waiting after boot`, `waiting for network`, `waiting for clock`,
`waiting for quiet` (a LAN upload or heavy request in the last 10 s),
`waiting for memory` (`waiting` says which condition is unmet, e.g.
`internal heap 77 KB < 100 KB`; `null` in any other state),
`looking up the server` (the server's DNS lookup, on its own task, at
most 25 s; a failed one is `backoff`, at most 30 s), `registering`, `connecting`, `handshake`,
`upgrading`, `open`, `backoff`, `refused: set Remote control up again`
(`refused` true: the server does not know this panel; `POST
/api/connect/forget` makes a new identity), `update needed` (`too_old`),
`held for an update`, `off after two crashes in a row`. A crash here is a
boot out of a panic, a stack overflow, a heap check, a watchdog, a
software restart the firmware did not record, or an unknown reset; a
restart it planned (an update, a restart from the web app), a power-on,
the reset button, a USB or JTAG reset (ESP32-S3) and a brownout (the
supply dipping) are not. A brownout neither counts nor ends a run (a
crash, a brownout and a crash are two in a row), and the planned
restarts and resets above end one. One crash, or three brownouts in a
row each within 20 minutes of start-up, hold Remote control back 15
minutes after boot instead of 3; brownouts never switch it off. A server that
no longer knows the panel's id makes it `refused` too when it has
controllers (nothing is erased: `POST /api/connect/forget` starts again);
with none yet, the panel registers a new id by itself (at most three
times a day). The panel's secret is never shown.

`waiting` is for people: show it as it is, never parse it (its numbers
and wording may change). It starts with one of `internal heap`
(internal RAM free), `internal largest block` (the largest piece of
it) or `PSRAM largest block` (an ESP32-S3 whose TLS lives in PSRAM),
then what there is and what a handshake needs, e.g. `internal largest
block 6 KB < 8 KB`.

Builds that take Formulas added by remote (`connect-formula-add`, test
images only) add `fadd` `{verify_us, verify_stack_left, verify_largest,
land_stack_left, land_largest, verifies, gave_up}`: the last gallery
verify's time and its task's stack left unused, the last landing task's
stack left, the internal heap's largest free block as each began (B), the
verifies run and those given up (the heap gate, or no answer within a
second). A measuring build (`connect-measure`) adds to `commands`
`last` `{waited_ms, check_us, run_us, ack_us}` (the worker's sleep before
the turn that read the command, its check, its run, its ack's send) and
`run_max_us`, `ack_max_us`.

### PUT /api/connect

`{"enabled": bool}` and/or `{"name": "…"}`; anything else is a `400`
(both are checked before either is saved).
`enabled`: saved; on starts at once (no hold after boot, no backoff, also
after a refusal or two crashes); off also closes any pairing window.
`name`: the panel's name as controllers see it, up to 32 characters
(invisible and control characters dropped, trimmed); `""` puts the
hostname back. Reply: as `GET`.

```sh
curl -s -X PUT $DMD/api/connect --json '{"enabled":true}'
curl -s -X PUT $DMD/api/connect --json '{"name":"Den panel"}'
```

### POST /api/connect/pair

Open a pairing window: a fresh secret, good for one browser, 5 minutes and
three tries (any window already open goes). Reply: `{"link",
"expires_s", "qr", "dark", "online"}`, `link` being
`https://opendmd.dev/c#<secret>`: open it in the browser to link (it
pairs through the Connect server). `online`: the panel is connected to
the server now; if not, the window is announced once it is, and the
link only works from then. `?qr=1`: the panel also shows the same link
as a QR code, at a fixed mid brightness, until the window is used,
cancelled or over, then "Remote control added" for 10 s after a
pairing. In night mode (`dark`: the panel is off for the night) no code
is shown (`qr` false): use the link. `409` while Remote control is off,
before the panel has its identity (a minute after switching it on), or
while the server refuses it (`refused`, `too_old`). Sent with
`Cache-Control: no-store`. The iPhone app pairs the same way, without
the QR code.

**Set an API key first.** A device paired here may control the panel
and add others; on a network with no API key, anyone on the network
could open a window and pair a device of their own. The API key applies
to this route as to every other.

```sh
curl -s -X POST "$DMD/api/connect/pair?qr=1"
```

### DELETE /api/connect/pair

Close the pairing window, if one is open (its QR code goes). Reply: as
`GET`.

### DELETE /api/connect/controllers/&lt;k&gt;

Remove one controller; the server is told and closes its connections.
`404` for a key not on the list. Reply: as `GET`.

### POST /api/connect/forget

Forget the panel's Connect identity and every controller: the server
deletes its record (if the panel is online then; otherwise the old record
stays on the server, unused and harmless) and the panel registers a new
identity. Links and
pairings made before stop working. Reply: as `GET`.

## Network

The display joins the WiFi network in its settings. With none, or after
failing to join twice, it raises an open network, `OpenDMD-Setup`, as a
captive portal (unknown paths redirect to `/`), and restarts every 10
minutes to try again. While it is the setup network, only setting up WiFi
answers: `/`, `/setup`, the probes, `GET /api/status`, `GET /api/config`,
`PUT /api/config`
(`wifi_ssid`, `wifi_pass`, `wifi_eap_user`, `wifi_eap_identity`,
`wifi_eap_ttls`, `hostname`, `api_key` only; anything else in the body is
ignored), `GET /api/wifi/scan` and `POST /api/reboot`. Every other route and
card file is a `403`; any other page redirects to the setup page.

| method | path | what |
|---|---|---|
| GET | `/` | the web app (in setup mode, the setup page; the web app is at `/index.html` there) |
| GET | `/setup` | the built-in setup page: join a network |
| GET | `/hotspot-detect.html`, `/generate_204`, … | captive-portal probes: a redirect to `/` in setup mode, else 404 |

Over USB, the browser installer sets it with Improv Serial instead (the
display joins at once, no reboot). Over HTTP, set the network with `PUT /api/config`, then reboot:

```sh
curl -s -X PUT $DMD/api/config --json '{"wifi_ssid":"MyNet","wifi_pass":"secret"}'
curl -s -X POST $DMD/api/reboot
```

A work or school network (WPA2-Enterprise, 802.1X: eduroam, a company's
WiFi) needs a username as well, `wifi_eap_user`, with its password as
`wifi_pass`; `""` as the username goes back to a network with a password
alone. The display answers PEAP or TTLS, whichever the network asks for
(PEAP with MSCHAPv2 inside, TTLS with `wifi_eap_ttls`, MSCHAPv2 unless
the network says otherwise). **The RADIUS server's certificate is not
checked: the display accepts any server** (no CA certificate is kept, so
the TLS runs without verification). A fake access point with the same name
could take the login (and the MSCHAPv2 exchange can be attacked offline),
so use a password for this device alone where the network offers one.
Also not done: EAP-TLS (a client certificate) and WiFi
details over USB (Improv sends a name and a password only: a save over
USB clears the username).

```sh
curl -s -X PUT $DMD/api/config --json '{"wifi_ssid":"eduroam","wifi_eap_user":"ab12@example.edu","wifi_eap_identity":"anonymous@example.edu","wifi_pass":"secret"}'
curl -s -X POST $DMD/api/reboot
```

**Reconnecting.** When the WiFi drops, the display first goes straight back
to the access point, channel and security of its last good connection,
with no scan (5 s at most); if that fails, and in every later round, it
scans for the network's name only, then tries the connect stages it joins
with at boot. Scanning for the name asks for it by name, which can also
find a network that hides its name (not yet tried on one; the setup page's
list cannot show it), at boot too. Rounds that fail
are spaced out (none between the first two, then 1, 2, 4, 8 and at most
15 s), and no step is taken while the heap is too low for it (the scan
wants 11 KB free and a 2.5 KB block, a connect straight back 10 KB and
2 KB; with room for that connect only, it is tried again): it looks again
every 5 s, so playback keeps the memory it plays from. If the heap leaves
no room for the scan for 10 minutes during one outage, the display restarts
to rejoin (`restarts[].reason` `wifi_heap`). The 10 minutes need not be in
a row: time with room for the scan takes off half its length, so a heap at
the scan's limit still gets there and one short only now and then does not.
After 6 failed rounds in a row, and every 6 more, the WiFi driver is stopped
and started again before the scan (when the heap has 16 KB free and a 4 KB
block), in case it no longer hears the network: about every 2 minutes when
the scans find nothing, about every 18 when the network is found and
refuses. If the WiFi is still down an hour after the outage began, the
display restarts to rejoin (`wifi_stuck`). The boot after a restart to
rejoin (either kind) makes no `wifi_stuck` restart for the outage it is
still in; a `wifi_heap` restart can still follow if the heap stays short.
If that boot does not find the network, it keeps reconnecting instead of
raising the setup network; if it finds it and is refused (a changed
password), it raises the setup network as any boot does. Status `net`
counts the drops, reconnects and attempts (`wifi_drops`, `wifi_reconnects`,
`wifi_reconnect_tries`, `wifi_last_drop_s`, `wifi_activity`,
`wifi_last_reason`, `wifi_driver_resets`). Every failed round logs the
driver's last disconnect reason and the heap after it.

On a network it joined (never the setup network), the display answers
mDNS as `<hostname>.local` (status `mdns`: `<hostname>-2` if another
device had the name) and advertises two services, both on port 80 and
both with the instance name `OpenDMD (<hostname>)`:

| service | TXT | for |
|---|---|---|
| `_http._tcp` | none | browsers and anything that lists web servers |
| `_opendmd._tcp` | `v=1` (this record's version), `fw=<version>` (status `version`), `id=<id>` (status `id`) | apps that look for OpenDMD displays |

The TXT values do not change while the display runs (a rename changes the
host and instance names, not the record). An app browses
`_opendmd._tcp`, keeps a panel by its `id` (a rename or a `-2` gives it a
new name, never a new ID), and confirms with `GET /api/status`. Older
firmware advertises `_http._tcp` alone and has no `id`: an instance named
`OpenDMD (…)` whose `/api/status` has `now_playing` is a display too.

`id` is the first 60 bits of SHA-256 over `opendmd panel id v1\0` and the
six bytes of the chip's base MAC (from its eFuses), in base32. Without a
MAC (the eFuses did not read, or read as zeros) there is no ID: status
`id` is `null` and the record has `v` and `fw` only.

**The ID is never a credential.** Connect and apps pair with a secret and
use `id` only as a key to look a panel up by. It is a permanent hardware
identifier: it survives renames, updates, erases and resale, and it
leaves the LAN wherever apps, Connect and bug reports carry it. It does
not show the MAC, but one maker's MACs are few enough to try them all
against it, so it can be brute-forced back to the MAC (which is on every
packet the display sends on the LAN anyway).

## Security

This keeps out casual use (a guest, a script, another web page in your
browser), not someone on the same WiFi: it is plain HTTP. **The key is the
only lock, and it travels in clear text on your network.**

- **Host.** Every request, `GET` included, must name the panel in its
  `Host` header: `opendmd.local`, `<hostname>.local` (or the name mDNS
  answers to after a clash; after a rename, the old name too until the
  restart), the bare names, the panel's current IP address, or
  `localhost`/`127.0.0.1` (any port). Anything else is a `421`
  ("this panel answers only to its own names"; in setup mode a GET is sent to the setup page instead): a web page whose DNS name was pointed
  at the panel (DNS rebinding) cannot use it. A request with no `Host`
  (HTTP/1.0) is fine. Reach the panel by one of those names; a name your
  router hands out (`opendmd.lan`) is refused.
- A `POST`/`PUT`/`DELETE` whose `Origin` is another host than its `Host`
  is a `403` (no `Origin`, as from curl, is fine).
- **API key** (Settings → WiFi → Security; Settings shows a line
  while there is none, and `/setup` offers one): with `api_key` set (`PUT
  /api/config`, 8..64 of `A-Z a-z 0-9 . _ ~ -`, `""` = off; `GET` shows
  `api_key_set`), the API and the card's files (`/gifs/`, `/cache/`,
  `/sets/`, `/formulas/`, `/filelist*`) need `Authorization: Bearer <key>`
  or `?key=<key>`, else `401`. Not the web app's files or `/setup`, nor in
  setup mode (`OpenDMD-Setup`), where a lost key can be cleared (and only
  the WiFi set up: see "Network"). `?key=` is for curl: a browser keeps it
  in its history; the web app sends the header. The panel never logs it.
- **Headers.** The web app's files and `/setup` carry a
  `Content-Security-Policy` (`frame-ancestors 'none'`: never in a frame)
  and `X-Content-Type-Options: nosniff`. A card
  file goes out as the image it is (`image/gif`, `png`, `jpeg`, `webp`) or
  as `application/octet-stream` with `Content-Disposition: attachment`,
  never as HTML or SVG, always with nosniff and `Content-Security-Policy:
  sandbox; default-src 'none'`: a file anyone wrote to the card never runs
  as a page of the panel's.
- **Updates are signed.** `PUT /api/firmware` and `PUT /api/www` take only
  what the release key signed (`docs/ota.md`, `docs/www-pack.md`).

```sh
K='Authorization: Bearer <key>'
curl -s -H "$K" $DMD/api/status
curl -s -X PUT $DMD/api/config -H "$K" --json '{"api_key":""}'
```

## Web app update

The web app is one file in the display's flash, a www pack
(`docs/www-pack.md`): `opendmd-web/www.pack` from `make web`,
`dist/opendmd-<version>-www.pack` in a release. Served at `/…` and `/www/…`.

### GET /api/www

`{"version","bytes","entries","ok","error","staged"}`: the pack's version
(`git describe` of its build), size, file count, whether it verified, why
not (erased, damaged, an update cut short, being written), whether this
boot's last update was staged on the card (`true`, or null: none, or
refused at its header).

```sh
curl -s $DMD/api/www
```

### PUT /api/www

Write a new pack (the whole file): a release's, signed with the release
key (`docs/www-pack.md` "Signature"). Its header is checked before anything
is erased: not a pack, an unknown format, or a length not the body's is a
`400` at once, an unsigned pack a `422` at once, and the app in flash stays.
With a card, the pack is staged there and read back (size, CRC, the
signature; failed reads retried): a `408` (cut short), `422` (bad CRC or
signature, or a key this display does not know), `500` (unreadable) or
`503` (the signature could not be checked just now: retry) leaves the old
app. Then it is
written to flash (a few seconds for ~0.5 MB) and served at once, no reboot. If that
write fails (`500`), pages are `503` and the next restart writes the pack
from the card, or push again. Without a usable card it is a `503` (a
pack is staged on the card, as a firmware update is), and the app in
flash stays.

Reply: `GET /api/www`'s object. `411` no
length; `413` too big. Any signed pack is accepted, older or newer: check
the version `GET /api/www` reports (`make www-push HOST=…` signs a local
build with `FW_SIGN_KEY` and does).

```sh
curl -s -X PUT --data-binary @dist/opendmd-1.0.0-www.pack $DMD/api/www
curl -s $DMD/api/www
```

## Firmware update

A signed bundle (`dist/opendmd-<version>-<variant>.odfw`, `make fw-release`) is
staged on the card (one is needed), checked and installed (`docs/ota.md`);
`make fw-ota HOST=…` does it.

### GET /api/firmware

`{"version","build","variant","layout","features","flash_size","flash","updater","pending","last","log"}` (`features`, `layout` as in `/api/status`): the
running version (a bundle's, and `/api/status`'s; `build` its image
descriptor, `"<version> <variant>"`), the flash layout it is built for
(`variant`: `4mb`) and the flash chip's real size in bytes
(`flash_size`; a board with more flash reports its own size), the clock and
read mode the flash runs at (`flash`: `{"mhz": 40|80, "mode": "dio"|…}`,
read back from the chip), the updater in flash (`updater`:
`{"version": "updater 2", "panel": true}`, its app descriptor's version, or
`null` for `version` if it cannot be read; `panel`: it shows "Installing" on the panel
while it installs, which only an updater from a USB install of 1.0.0 or
later does, since an update over WiFi never replaces the updater), a staged
update not yet installed (or null), the last
non-blank line of the card's `/update/log.txt` (`last`, ≤ 200 characters)
and its last ≤ 1 KB of whole lines (`log`, the firmware's and the updater's; both null without a card or log).

```sh
curl -s $DMD/api/firmware
```

### PUT /api/firmware

The bundle as the body (`411` no length, `413` too big). Header, the flash
layout (the bundle's must be the display's `variant` and partition table,
`layout`: a bundle for a newer table says to reinstall over USB from
opendmd.dev/install; one for an older table says to use a release made for
the display's layout; any other `ODFW` magic, such as an 8mb bundle from
1.0.0-beta.16 or earlier, is for another flash layout and refused in
words), size, SHA-256,
Ed25519 signature and the image's app descriptor are checked: a failure is
a `422` with the reason, nothing staged; cut short `408`; no card `503`.
Another key's bundle, or one for another layout, is refused once the
140-byte header is in; the key the image's key trailer names must be the
one that signed it. Any validly signed bundle is accepted, older ones too,
unless the firmware was built with a rollback floor (`docs/ota.md`). Then
`{"ok":true,"version":"…","rebooting":true}`. From the accepted header the
panel shows a still message instead of what plays ("Updating", the
version, "Don't unplug"; "Installing" once the bundle is staged), and
`now_playing.path` and `.title` are empty meanwhile; a refused or
cut-short upload takes it down and playback resumes (a paused file's
frame, and its name, come back). The panel
keeps "Installing" while the updater installs (~45 s from the restart to
playback, dark only for a moment at each restart) when the updater lights
it (`updater.panel` in `GET /api/firmware`); with an older updater the
Installing screen says "Dark while it installs" and the panel is dark until
playback. The new firmware's first boot says "Updated to v<version>" in the start-up
show's status line for 3 s (the show runs 3.9 s, or 6.85 s full; with
`boot_show` `off`, the short show for that boot).

```sh
curl -s -X PUT --data-binary @dist/opendmd-1.0.0-4mb.odfw $DMD/api/firmware
```

## Virtual files

Paths beginning with `@` are drawn, not read from the card: for
`POST /api/play`, a playlist line. Options follow `?` as
`key=value` pairs joined by `&`; unknown keys and bad values are ignored
(the default stays).

**`@formula`** — a formula (the app's Formulas), **compiled**: the display
never compiles. `psb=<the compiled Formula, base64url, no padding>` (what
the web app's pkg-psi `program(src)` makes, or `psi build`), `a=`, `b=`,
`c=` (sliders), `fps=50|100|25` (default:
the formula's rate line, `smooth` or `fps`, else 50; as a look over the
GIF the line is not used). A heavy one is drawn less often; one asking for
`fps=100` (or `smooth`) estimated over 32 ms a frame on the VM opens at
`fps=50` instead (OpenDMD 1.1; a `400` before); one estimated over 40 ms,
with no JIT and no still cache, is a `400` (`this formula is too heavy for the panel …`), however
fast the JIT would draw it; status
`now_playing.formula` has `frame_us`, `frame_ms`, `asked_ms` (the frame
time it opened at: its rate's, or 20 for a `smooth` one too heavy for
every refresh),
`beam_us` (the raced frame time on the panel's refresh, µs; 0 while
its frames are not raced, see `scan.beam`), `refreshes` (that in
refreshes, its tier: 1 every refresh, 2 every 2nd, 4 …; 0 not raced),
`compile_us` (the load's time, µs), `still` (the still cache's bytes) and `jit`:
`{"on":true,"bytes":N,"why":…}` while the JIT's kernel (N bytes of code) draws
its pixel stage, else `{"on":false,"why":"…"}` (e.g. `off (setting)`,
`being checked`, `the VM is faster for this formula`, `the VM is faster
for this formula (in play)`, `the kernel's frames came late in play; the
VM keeps its frame rate`, `the kernel lost to the VM for this formula in
play (since boot)`, `no executable memory`, `too many values for the kernel`,
`not in this build`). The kernel draws only if it is faster, decided twice:
a trial of 8 frames (kernel and VM in turn, all drawn the same way:
raced, or whole as in a play's transition; the faster goes on), then, for
a Formula whose frames race (not a `rate` one),
a check in play once its frames race: 16 VM frames, then 64 of the
kernel's, each engine's first 4 not counted, and the kernel stays only if
its median frame is at least 5 % under the VM's (else the VM draws for the
rest of the play, and plays of the same Formula skip the kernel until the
device restarts). A kernel the check kept is watched for as long as it
draws: a raced frame late or started late for its window counts, unless
its start was after its aim by over 1.5 ms (`long`: a stall late on any
engine), on time (`inside`: a stall inside the rows), or the frame before
was late too (`run`). Judged in stretches of 8,192 frames, afresh each: at
least 5 counted and over 1 in 1,000 of the stretch's frames so far, at the
end of any 1,024 of them, drop it the same way, if the VM's median frame
needs no more refreshes than the kernel's (a faster kernel's rows narrow
the window its start has: it can start late where the VM would not).
`watch`, once it has watched: `{"watched","counted","long","inside","run"}`,
the frames watched since the kernel was built, the late ones counted and
those not counted by why (to within 64 frames). With `on`, `why` says how far it got: `trial` (won the
trial; for a raced Formula the check is still to come), `in-play` (the
check's kernel frames), `won` (kept by the check); during the check's VM
frames `on` is false, `why` `being checked in play (the VM's frames)`
(those frames are held for the refreshes the VM needs, and neither they
nor the frames that build and check the kernel move the frame rate).
`trial_us` and `play_us`, once timed: `[kernel, VM]` µs a frame, the
trial's best and the check's medians (drawn less any wait for the scan). Also
`render_us_total`/`renders`: the playing
formula's render µs in all (wrapping) and renders since boot, whose
differences give a stretch's exact mean (`frame_us` is a running mean of
the last few frames); `steps` the governor's hold changes on raced and
blitted frames and `late_holds` its late holds (a step slower for a while
after over 1 late raced frame in 1,024; at a fast refresh also every 2nd
refresh for ~2 minutes after over 1 in 100 frames every refresh hitched:
late, moved a refresh, or started a quarter refresh behind), both since boot. The whole inline path is at most 6,144 B (a longer
Formula is sent as bytes: `POST /api/play/formula`, `@formula:~sent`);
`name=<url-encoded>` (≤ 60 characters) is its name for display.

**By reference** (what playlists and the look use, so a Formula's length
never matters there): `@formula:<stem>[?a=&b=&c=&fps=]` plays a bundled
Formula (its file's stem in `opendmd-web/formulas/`, for the files there with a
`-- bundle` line, compiled into the firmware: `endless-road`, `big-clock`, …); a card path ending `.psi`,
`/formulas/<stem>.psi[?a=…]`, plays one of the user's from the compiled
file beside it, `/formulas/<stem>.psb` (16 KB at most), which the web app
writes whenever it saves the `.psi`. A name that is not bundled, or a
Formula with no compiled file, is a `404`; one compiled for another
version of the firmware is a `400` (`/api/status` `psi_abi` is the version
this display takes; the web app prepares its Formulas again for it). Its
title is the compiled Formula's name (its `name "…"` line).

```sh
curl -s $DMD/api/play --json "{\"path\":\"@formula?psb=$(psi build my.psi --base64)\"}"
curl -s $DMD/api/play --json '{"path":"@formula:endless-road"}'
curl -s $DMD/api/play --json '{"path":"/formulas/my-road.psi?a=0.4"}'
```

**Retired: `@clock`, `@text`.** The clock (`@clock…`) and the scrolling text
(`@text?msg=…`) are gone: a Formula draws a clock (`@formula:big-clock`).
`POST /api/play` answers `415` for either. In a playlist such a line is
skipped as the playlist is read, with an info-level log line (`playlist:
skipping "…": the clock and scrolling text are gone (a Formula draws a
clock)`); the rest of the playlist plays.

**Retired: `@fx:`.** The built-in effects (`@fx:tunnel`, `@fx:rotozoom`,
`@fx:starfield`, `@fx:wire`) and the old Formula path `@fx:psi?src=…` are
gone: they are Formulas now. `POST /api/play` answers `415` for any `@fx:`
path. In a playlist (`/filelist.txt`, `/sets/*.txt`) such a line is skipped,
with one log line each time the playlist is read (`playlist: skipping
"<line cut to 48 chars>…": the built-in effects are gone (Formulas replace
them)`); the rest of the playlist plays.

**`@boot`** — the start-up show. `len=short|full|card|updating|installing`
(`card`: the status card; `updating`, `installing`: a firmware update's
still message, 2 s), and for it `v=<version>`, `ip=<address>`,
`ap=<network>`, `note=<text>` (≤ 32 characters each), `up=1` (the first
boot of a new version: "Updated to v<version>"). `formula=<path>`
(URL-encoded; a bundled Formula by name or an inline one, as
`boot_formula` holds them) plays the show with that Formula in the
wordmark's place, the frames the panel draws at start-up: the line over it
only when there is something to say. One that does not build, or a
Formula on the card (the panel reads those from the card at start-up, not
from a path), plays the wordmark. The path may then be as long as a
Formula's (6,144 B).

```sh
curl -s $DMD/api/play --json '{"path":"@boot?len=full"}'
curl -s $DMD/api/play --json '{"path":"@boot?len=short&ap=OpenDMD-Setup&formula=%40formula%3Astarfield"}'
```

Also `@power-on` (the power-on effect) and `@card:<title>|<subtitle>` (a
title card, 3 s).
