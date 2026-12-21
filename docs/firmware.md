# Firmware

`firmware/` plays a card on the real hardware: an ESP32 DevKit V1 (classic
ESP32, 4 MB flash) on a DMDos carrier, a microSD over SPI, and two chained
64x32 HUB75 P4 panels driven by
[mrcodetastic/ESP32-HUB75-MatrixPanel-DMA](https://github.com/mrcodetastic/ESP32-HUB75-MatrixPanel-DMA)
3.0.14. Boot mounts the card, reads `/sdcard/filelist.txt`, and runs the same
`opendmd-core` engine the simulator does, one frame at a time, straight into
the panels' DMA buffer.

It is also on the network: WiFi, a plain-HTTP server on port 80 that serves
the web app (from flash) and the card's files, and a small JSON API. See
"Getting on WiFi" and "The web app in flash" below.

## Toolchain

```bash
cargo install --locked espup ldproxy espflash
espup install --targets esp32 --export-file ~/.espup-env.sh
uv tool install esptool
git submodule update --init          # the HUB75 driver
```

## Build and flash

```bash
make fw-build                        # first build clones ESP-IDF v5.3 (~5-10 min)
make fw-erase   PORT=/dev/ttyUSB0    # once, if the board ran other firmware
make fw-flash   PORT=/dev/ttyUSB0    # build + flash (bootloader, table, app, web app pack) at 115200 + monitor (console: 921600 baud; 115200 after a browser installer talked to it, until restart)
make fw-monitor PORT=/dev/ttyUSB0
make fw-clean

make www-push HOST=opendmd.local     # a new web app over WiFi (PUT /api/www)
make api-load HOST=opendmd.local    # stress the file server for 120 s (PATHS=list.txt: fetch those paths)

make fw-build FW_FEATURES=probe      # with the timing probe (off, and compiled out, by default)
uv run tools/sdprobe-report.py serial.log --boot -1   # open latency, miss causes, blit times
```

ESP-IDF is installed once into `~/.espressif` and shared between projects.
Everything tunable — pin map, brightness, platform filter, dwell and retry
intervals — is a constant in `firmware/src/config.rs`, except the panel
timing, which is a setting (below). If the panels stay dark, the first thing
to try is the `fm6126a` driver chip.

## Memory options of the classic build

Three choices about where the classic ESP32's memory goes are on in its
release build. Each has an off-switch for A/B builds (`make fw-release …
FW_HOT_IRAM=0`); a build with one switched off is marked as a measurement
build in its version (`-m.ni`, `-m.ns`, `-m.nr`) and `make release` refuses
it. The ESP32-S3 build has none of them.

- **`FW_HOT_IRAM`** (default `1`): the drawing path's hottest flash code
  (`tools/hot_set.py`: a Formula's row and pair code, the lane loops, the
  JIT's helpers, ~10.5 KB) runs from internal RAM, so its speed does not
  depend on where other code lands in flash. The room comes from the WiFi
  driver's receive path, moved to flash (it runs on the other CPU, whose
  flash cache is its own), and two small IDF options (encrypted flash
  writes off, the ring buffer in flash). On the spare a light Formula drew
  ~9 % faster than 1.1.0-beta.5 (2026-12-01); uploads ran at 155-267 KB/s
  against 264-313 with it off (three runs each: one slow one so far).
  `FW_HOT_IRAM=heap` makes the room by moving the heap's code to flash
  instead (a fallback); `0` leaves it all in flash, as before.
- **`FW_STACK_TRIM`** (default `1`): two task stacks smaller, lwIP's
  (3 KB -> 2.5 KB) and each idle task's (1.5 KB -> 1.25 KB), each leaving at
  least 512 B unused on its deepest measured path. `FW_STACK_WATCH=1` (test
  builds only) stops at the first write past any task's stack.
- **`FW_RTC_HEAP`** (default `1`): the 8 KB of RTC FAST memory, unused
  otherwise and reachable from CPU0 only, holds Remote control's TLS
  buffers while a session is open, so they don't come out of the main heap.
  `/api/status` `heap.rtc` shows how much it holds.

## Panel timing

The HUB75 driver's five timing options are settings, so a fussy panel can
be tuned without a reflash: `PUT /api/config` `panel` (docs/api.md),
Settings → Advanced → Panel timing in the web app. The defaults are what
the firmware always ran.

| key | default | what it is |
|---|---|---|
| `clk_phase` | `true` | the clock edge the data is sampled on: true rising, false falling (the library's `clkphase`) |
| `latch_blanking` | 1 | clocks of OE blanking either side of LAT, 1..=4 |
| `driver` | `shiftreg` | the panel's shift-register chip: `shiftreg`, `fm6126a`, `fm6124`, `icn2038s`, `mbi5124`, `dp3246`; the FM and ICN chips get an init sequence at start-up, `mbi5124` and `dp3246` are always clocked on the rising edge |
| `i2s_speed` | 8 | the data clock asked for: 8, 16 or 20 (MHz). The ESP32 does not run what it says: 8 runs at 10 MHz, and 16 and 20 both at 20 MHz, differing only in the colour-depth timing `min_refresh` then picks (below). The ESP32-S3 runs what is asked |
| `min_refresh` | 60 | Hz; the library picks the colour-depth timing (its LSB/MSB transition bit) whose refresh, as it works it out from the asked clock, is at least this. On the ESP32 that figure is not the real refresh: the default's 100 Hz is really 125 Hz (below) |

Colour depth is not a setting: the frame path's fast span writer is built
for the library's 8-bit planes and falls back to its per-pixel path
(~13.6 ms a frame) at any other depth.

**What the clock and refresh settings really do (ESP32).** The library
works out a refresh from the clock asked for and raises its transition bit
until that figure reaches `min_refresh`. The clock it then sets on the
ESP32 is not the one asked for: 80 MHz ÷ 4 ÷ 2 = 10 MHz for 8, and
80 MHz ÷ 2 ÷ 2 = 20 MHz for anything above 8. A refresh is 16 row pairs ×
(8 + 2^(7−T) − 1) passes × 128 clocks, with T the transition bit, so on
this panel (128x32, the 8-bit planes) only these refreshes exist:

| `i2s_speed`, `min_refresh` | real clock | T | real refresh | the library's figure (`refresh_hz`, the boot log) |
|---|---|---|---|---|
| 8, 30–55 | 10 MHz | 1 | 14,541 µs, 68.8 Hz | 55 |
| 8, 56–100 (the default, 60) | 10 MHz | 2 | 7,987 µs, 125.2 Hz | 100 |
| 8, 101–169 | 10 MHz | 3 | 4,710 µs, 212.3 Hz | 169 |
| 8, 170–240 | 10 MHz | 4 | 3,072 µs, 325.5 Hz | 260, reported as 255 |
| 16, 30–57, or 20, 30–72 | 20 MHz | 0 | 13,824 µs, 72.3 Hz | 57 or 72 |
| 16, 58–110, or 20, 73–137 | 20 MHz | 1 | 7,270 µs, 137.5 Hz | 110 or 137 |
| 16, 111–200, or 20, 138–240 | 20 MHz | 2 | 3,994 µs, 250.4 Hz | 200 or 250 |
| 16, 201–240 | 20 MHz | 3 | 2,355 µs, 424.6 Hz | 339, reported as 255 |

So 16 and 20 are the same clock: (16, 60) and (20, 120) are the same
137 Hz setting, and no setting gives anything between 137 and 212 Hz.
T also sets the colour-depth timing (the planes above T are each shown
in extra passes), so settings with the same T (125 and 250 Hz; 212 and
425 Hz) weight the brightness levels the same. The shim times the real
refresh off the DMA scan at start-up: `/api/status` `refresh_us`, the
boot log's `panel up` and `scan:` lines and the heartbeat give that one
(a test panel measured 7,984 µs at the default, 7,264 at 137 Hz, 3,984 at
250 Hz and 2,352 at 425 Hz); `refresh_hz` stays the library's figure.
On the ESP32-S3 the shim sets the pixel clock's divider from the clock
asked for (160 MHz ÷ 20, 10 or 8: 8, 16 or 20 MHz), so the clock is
honest there and the library's figure is the real refresh: the same
settings give other rates (the default 100 Hz, (16, 120) about 200 Hz).

**What Formulas do at a faster refresh.** A Formula is drawn in step
with the panel's scan: each pair of rows goes up just after the scan has
passed it, so a frame never shows half old and half new. At a faster
refresh the scan comes round sooner, so there is less time per frame.
At 250 Hz, for example, a light Formula like a moving line still shows
every refresh (about 250 frames a second); a heavier one that needs 5 ms
shows every second refresh (125 a second); and one at 7 ms every
fourth (about 62 a second). In short:

- A Formula can be held for any whole number of refreshes, not only 1, 2
  or 4, so it runs as fast as its drawing allows.
- It shows every refresh only while that stays clean. If over 1 in 100 of
  those frames come late or a refresh behind, it drops to every second
  refresh for a couple of minutes and then tries again; if it hitches again
  at once, it waits twice as long before the next try.
- A frame the scan would overtake halfway through (its rows slower than
  the scan) is not drawn in step at all: it is drawn whole, then written to
  the panel between two passes of the scan and kept up for whole
  refreshes. It comes a little later than a raced frame would, but never
  shows a seam.

At the default 125 Hz none of this changes what you see: every Formula
plays as it did before the faster refreshes existed.

The model is `opendmd_core::panel_timing` (host-tested), executed by the
main task:

- **Live: `clk_phase` and `latch_blanking`.** Neither touches the DMA
  buffers. The clock edge is only the CLK pin's inversion in the GPIO matrix
  (`hub75_set_clk_phase`); the blanking re-renders the OE bits at the
  current brightness (`hub75_set_latch_blanking`: `setLatBlanking`, then
  `setBrightness8`, which rewrites every column's OE bit — the buffer ends
  as a fresh `begin()` would leave it). Both run on the main task (CPU1)
  between frames. At the brightness ceiling (144 by default) the OE window
  is well inside the row, so blanking only matters near full brightness.
- **At boot: `driver`, `i2s_speed`, `min_refresh`.** They need the driver
  rebuilt: an init sequence bit-banged on the data pins, the I2S clock, and
  the DMA descriptor chain (one contiguous block whose size follows
  `min_refresh`). Rebuilding at runtime would free ~32 KB of row buffers and
  that block and allocate them again while the network tasks on CPU0
  allocate too; the panel is started first at boot for exactly this reason
  (a churned heap is what produced `!KABOOM! HUB75 memory allocation
  failed`). A failed reallocation would leave a dark panel until a restart
  anyway, so a restart is what applies them, on a whole heap.

**The trial.** A `panel` object is tried, not saved. Live values apply at
once and revert after 60 s (`panel_timing::TRIAL`) unless
`"panel_confirm":true` keeps them; nothing is written to NVS until then, so
a restart reverts too. Boot values are staged in NVS (`panel_try`) and
`reboot_required`/`panel_next` say so; at the next boot the main task reads
`panel` and `panel_try`, **removes `panel_try` before the panel starts**,
and runs the staged values on trial for this one boot: reverted by a
restart 60 s after the later of boot and the network coming up, unless
kept. Whatever the staged values do — a dark panel, a crash, a power cut —
the boot after runs the saved ones. `"panel_confirm":false` undoes a trial
at once (a boot trial by restarting); `"panel":null` saves the defaults.
WiFi does not depend on the panel, so the web app and the API stay
reachable throughout. The FM and ICN init sequences write registers in the
panel's chips that a restart does not clear (it resets the ESP32, not the
panel): after trying one, power the display off and on.

**The test** (`POST /api/panel/test`, `opendmd_core::panel_test`, the web
app's Test panel timing). The main task draws four full-screen 1 px
patterns that exposed a real panel's bad clock edge (magenta/green and
(83,72,108)/(172,183,147) checkerboards, white/black columns, a
`v`/`255 - v` grey checkerboard with `v = row × 8`), each under A then B
for 2 s, a 5 × 7 "A"/"B" label in the bottom-right corner, and applies A's
or B's live values through the same `set_live_timing` a trial uses. The
engine is not ticked (the file on screen is let go and the next one opens
afterwards; nothing reaches Recently played), and the look and glow are
off. It is refused during a trial, with a boot-time change waiting for a
restart, with night mode's panel dark, and for the clock edge on the chips
that force the rising edge; it ends on `{"stop":true}`, on any `PUT
/api/config` (before it applies), on a schedule change and after 120 s,
putting back the timing that ran before (the saved values), the look, and
the picture from before it (a paused file's frame; black if the 12 KB copy
could not be made). Latch blanking's B is two clocks more, at most 4 (from
4, two fewer). It never writes NVS: the web app saves the pick
with `"panel_confirm":true`, no trial, since both values were just seen.

To recover from saved settings that leave the panel unusable:

```sh
curl -s -X PUT http://opendmd.local/api/config --json '{"panel":null}'
curl -s -X POST http://opendmd.local/api/reboot   # if panel_next is not null
```

## Getting on WiFi the first time

The browser installer does it over USB: after a fresh install it asks for
your network, and for a board already running OpenDMD it offers **Change
Wi-Fi** (Improv Serial, `src/improv.rs`). The player answers on its
console UART (UART0, the USB port), switching the console from 921600 to
the installer's 115200 baud when it hears it (back to 921600 if no Improv
request follows within 3 s), until the next restart. A connect to the
saved network in progress stops for it. It
joins the network it is given straight away, saves it only once it works,
and reports `http://<ip>/`; a network it cannot join is reported as such,
and the setup network (below) comes back if it was up.

Otherwise, with no credentials saved, the player raises an **open access point called
`OpenDMD-Setup`**. Join it from a phone or laptop and the setup page appears by
itself as a "sign in to network" sheet; if it does not, open
<http://192.168.71.1/> (the log prints the actual address). Enter your network
and password, press **Save & reboot**, and the player joins your WiFi and
announces itself as **`opendmd.local`**.

The AP is open, so it does not stay up indefinitely: after ten minutes the
board reboots, which retries your network if credentials were saved and
otherwise brings the AP back with a fresh timer.

`http://<ip>/setup` is always there afterwards — status, WiFi, playback
settings, a file uploader, a web app (pack) uploader and a reboot button —
whatever state the web app in flash is in.

For a bench board you can skip the dance: copy `firmware/.env.example` to
`firmware/.env`, fill in `OPENDMD_WIFI_SSID` and `OPENDMD_WIFI_PASS`, and
rebuild. Those get compiled in and seed NVS on a device that has no
credentials of its own; anything saved through the setup page still wins.
`.env` is gitignored and the password is never logged or returned by the API.

## The web app in flash

The browser runs the UI and the ESP32 just serves it — out of its own flash,
not the card. `make web` packs the built app into one file,
`opendmd-web/www.pack` (~0.5 MB, every file gzipped; the format is
[`docs/www-pack.md`](www-pack.md)); `make fw-flash` writes it into the
768 KB `www` partition along with the firmware, and the player maps it at
boot, checks its CRC and serves each file as a slice of flash. So the app
works with no card in the slot. To update just the app over WiFi:

```bash
make web
make www-push HOST=opendmd.local     # PUT /api/www, then check the version it reports
```

```bash
make api-load HOST=opendmd.local     # stress the file server, diff the display metrics
```

## What the network costs the display

A classic ESP32 with 4 MB of flash and no PSRAM is tight with this feature
set. With the playlist index on the card (below), free heap while playing
bottoms out around 57 KB idle, 38 KB while serving one client back-to-back and
34 KB with three, and two minutes of continuous downloads leave the board up
(before the index moved it sat at 17-19 KB and aborted within two minutes).
What sustained serving still costs is display *timing*: the file server and
the player share one SPI bus and FAT's lock, and opening a file in a big
directory is a linear scan (~330 ms in the 3,781-file `gifs/Consoles`), so
frames run late while GIFs are being pulled out of it — 124 misses, worst
522 ms, in two minutes of back-to-back downloads. Played and served from the
bucketed copy layout ([`card.md`](card.md#prepared-copies)) the same load cost 2 misses of 3 ms (measured
with the retired `.odm` copies; with today's GIF copies: 82 misses, worst
497 ms, in the same two minutes of `/gifs/Consoles` downloads, against 140
on originals — the misses are the Consoles directory scans the downloads
make, not the copies), and an
idle player misses nothing. The player always gets priority on heap (requests are refused
with 503 and transfers pause when the heap falls into the player's reserve).
Downloads and uploads both run on one transfer task, one at a time, so a
slow or stalled client never holds up the API: an upload that sends nothing
for 5 s, or takes over 120 s, is abandoned (`408`) and its partial file
removed.
Try it with `make api-load HOST=… WORKERS=1`.

### Opening a Formula on a short heap

A card Formula's compiled file (`.psb`, 16 KB at most) is read into one
block of its size, its program is loaded from that, and the block goes
before the canvas is asked for. Nothing else holds a copy, then or while it
plays. An example: a 5,315 B file takes about 27 KB at its peak and 22 KB
while it plays (measured on a PC, where there is no JIT; not yet on a panel).

Every block that grows with the Formula is asked for so that a "no" is an
answer, not a restart (`opendmd-core/tests/formula_open_heap.rs` refuses
each in turn). For a play by hand, on a "no":

1. What is on screen lets go of its memory, and a held look gives its
   memory back too (next section).
2. If that freed anything, the Formula is tried once more.
3. Refused still, what was on screen is opened anew: the same turn, from
   its first frame, and the status gives its new seed and position. (Not a
   Formula the editor sent when the refused one was sent too: its bytes
   went for the new ones, so the playlist goes on.)
4. The answer is `503`, and a line is logged.

The display waits while files open, and an original in a big folder takes
about 330 ms, so a refused play opens three files at most: the Formula
twice and what was playing once.

A playlist's Formula that is refused is skipped, like a file that will not
open; a look is not given back for it.

### A look makes room for the network

A look (a Formula drawn over every GIF, or a GIF's own Formula over that
GIF) holds memory the panel can do without: about 10 KB, 14 KB if its
Formula has `draw { }` (lines and dots, or paint), 18 KB if it both
paints and draws lines or reads `ink`. It draws straight to the panel, a
pair of rows at a time (rows 0 and 16, then 1 and 17, …), paced to the
panel's refresh as a whole picture would be, so it keeps no picture of
its own. With the glow on it does keep one, 12 KB more: the glow fades
towards a whole picture. When the network needs that memory, the panel
gives it back and shows the plain GIF, then takes it again later.

Streamed, a look's frame goes up with each pair of rows whole (rows r
and r + 16 in the same refresh), so `panel_split`'s half-line smoothing
does not apply under it. On the S3, double-buffered, the pairs go to the
back buffer as they are drawn, and the frame is shown at the next flip.
Turning the glow on while a look is held gives the look back unless
about 40 KB is free (its 12 KB picture, the 20 KB line and the 8 KB
margin); it is then taken again by the rules below.

A GIF's own Formula (`/formulas/gifs/<folder>/<name>.psi`, see
`docs/api.md`) is held the same way and by the same rules. While its GIF
plays it takes the setting's look's place: the look's program (3-10 KB)
is let go too, since the classic ESP32 has no room for two, and built
again at the next file. Its `.psb` is read from the card just after the
GIF's first frame goes up, so that frame is never late; the Formula then
joins at the GIF's position, in step. A change of look does not restart
the 10 s wait: a GIF's own Formula coming on just after an upload waits
as the look would have.

An example: a look is set and the web app reads the status every 2 s.
Each read holds up to about 13 KB for about 25 ms, and the look stays.
An upload starts: the look goes at once, and comes back 11-12 s after the
upload ends (the upload counts for a second or two after its end, then the
10 s wait).

The rules:

- **Taken only with room.** The look is taken when the free heap covers
  its own bytes, the 20 KB the network's transients need, and 8 KB more:
  about 38 KB free for a look without `draw { }`, 42 KB with it, 46 KB
  for one that both paints and draws lines (12 KB more each with the
  glow on). Taken at that point, a status read still leaves 15 KB free.
- **Given back for a cause, not for a passing dip.** The causes: an
  upload in hand or just finished; a request refused for want of memory
  a moment ago; the free heap under 20 KB while a file is being downloaded
  from the card; the free heap under 20 KB on every pass of the main loop
  for half a second; the free heap under 13 KB at any pass (where heavy
  requests are refused). A status read that dips the heap for a moment is
  ridden out. A Formula played by hand that is refused for want of memory
  counts as a refused request, and takes the look's memory at once.
- **Back 10 s after the last cause.** While the look is not held, the
  panel still checks for causes on the heap as it would be with the look
  held, so three downloads at once that would take a held look under the
  floor keep it waiting, and the look does not flicker on and off under
  load.

The look is not given back during a transition: the transition's own
check counts it and cuts the dissolve instead. With a look held, a
dissolve is also cut while several downloads run at once
(`heap.transitions_cut_look` in the status, "for a look" in the
heartbeat). A cause met during a transition gives the look back as soon
as it ends. The look also goes in night mode's dark, for the panel test
and while paused, and is taken again at once after those.

The Phosphor glow's 12 KB copy goes by a simpler rule: taken with 40 KB
free, given back whenever the main loop sees the free heap under 20 KB.

The console logs each take and each give-back of the look with the free
heap and the largest block, and the lowest free heap seen while the look
was held (here the floor, met during a dissolve: the look went as soon as
it ended):

```
I opendmd_firmware: formula look: taken, 21548 B (51304 B free before, 29744 B after)
I opendmd_firmware: formula look: given back for floor (44156 B free, 65716 B after, largest 24576 B; lowest while held 10472 B); back 10 s after the last cause
```

`/api/status` shows the same: `formula_look.low` (the lowest free heap
while the look is held), `formula_look.yielded` (the last give-back: why,
the free heap then, how long ago, how many) and `formula_look.back_in_s`
(the wait before the next take).

Both `/api/status` and the serial heartbeat report the numbers this is judged
on — frame-deadline misses, the worst lateness seen, and the sampled heap
floor. The heartbeat line at the end of this log shows all three:

## Serial output

```
I opendmd_firmware: OpenDMD firmware v<version> (4mb layout v4, features ["formulas","jit"], app desc '<version> 4mb') — 128x32 HUB75 GIF player
I opendmd_firmware: panel up: 128x32 (2 x 64x32), timing 1,1,shiftreg,8,60 (the defaults), double_buff=false, refresh 7984 us measured (125 Hz; the driver's own figure, from the clock asked for, 100 Hz)
I opendmd_firmware: microSD mounted at /sdcard (31.27 GB), heap 175600 B free
I opendmd_firmware: manifest indexed: /sdcard/filelist.txt, 10133 entries, index loaded in 9 ms (40532 B on card), heap 160664 B free
I opendmd_firmware::httpd: httpd started on port 80, pinned to CPU0, 10240 B stack
I opendmd_firmware::wifi: WiFi connected, IP 192.0.2.69
I opendmd_firmware::net_worker: [net] ready: http://192.0.2.69/ and http://opendmd.local/
I opendmd_firmware: [1] /gifs/Consoles/SMS_Fire_and_Forget_II_02_bd.azerty.p.gif (heap 66748 B free, largest block 65536 B)
I opendmd_firmware: heartbeat: heap 60076 B free (floor 58124 B, idf-min 54252 B), refresh 125 Hz, 5 GIFs started, 5 deadline misses (worst 357 ms), wifi sta 192.0.2.69
```

A missing card is not fatal: the mount is retried every 5 seconds, forever,
and so is an unreadable `filelist.txt`. Neither is a missing network: the
player plays regardless, and the HTTP server starts even if WiFi never
associates.

## The playlist is indexed, not loaded

A classic ESP32 has ~260 KB of usable DRAM, ~175 KB of it left once the HUB75
DMA buffers are allocated. The real card's `filelist.txt` is 450 KB and 10,162
lines; `std::fs::read_to_string` on it aborts with "out of memory" outright,
and `parse_manifest` would then want roughly 6 MB of `Entry` values (~590
bytes each, measured on this part).

So the firmware never holds the manifest. It opens the file once and hands it
to `opendmd_core::engine::FileCatalog`, which makes a **single streaming pass**
and keeps one `u32` byte offset per line that passes the filter — **40,648
bytes for the whole card**, 6,748 for a `MD,SNES` playlist. The file handle
stays open and the engine seeks back into it for one `Entry` at a time, only
when it is about to open the next GIF, so the transient cost is one line and
one entry. The whole card is playable in one session, and running out of
openable files reshuffles the existing index (`Engine::reset`) rather than
re-reading 450 KB over SPI.

On the device even those 40 KB are too many to keep in RAM, so the firmware
writes the offsets to a file beside the manifest instead — `filelist.txt.idx`
(or `sets/<name>.txt.idx`) — and seeks into it: 4 bytes read per GIF started.
The file records the manifest's length and a fingerprint of the platform
filter it was built for; at boot a current one is simply reopened (~10 ms), and
a missing or stale one is rebuilt in one pass (~6 s over SPI) via a temp file
and a rename. `index_state` in `/api/status` is `building` while that runs. `POST /api/reindex`, a filter or set change and a manifest upload
all rebuild it in place, with no reboot. Anything that replaces a manifest
deletes its `.idx` first. If the card is read-only the firmware falls back to
the in-RAM index and keeps playing. `.idx` files are derived data: delete them
whenever you like.

**A set that does not exist is never saved.** `PUT /api/config` with a `set`
whose manifest does not open is answered `404 {"error":"set not found"}` and
changes nothing. And if the saved set has gone missing anyway (deleted with the
card in a reader, a different card), the firmware logs it at boot, plays the
default manifest and clears the set from NVS, rather than retrying a missing
file forever.

The simulator uses the same streaming index (the in-RAM `FileCatalog`), so
`make sim` exercises the same manifest path the firmware does.
