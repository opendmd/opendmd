# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.45", "pillow"]
# ///
"""Headless-Chromium smoke test of the management UI, in device mode.

    uv run tools/web-smoke.py                       # against tools/mock-device.py
    uv run tools/web-smoke.py --device http://192.0.2.69   # + a read-mostly real-device pass

Needs `make web` first (the Makefile's web-smoke target does it) and, once,
`uv run --with playwright playwright install chromium`.

Mock pass: starts tools/mock-device.py over the card copy (DMD_CARD_ROOT,
default card/ in the repo; `make web-smoke` passes CARD_ROOT) with a fresh overlay under
target/web-smoke/overlay, so the card copy is never written. Then drives
every view like a person would:

  Now       status renders, the preview lights pixels; the preview is in
            step with the mock's clock (drift < 60 ms after two polls, the
            mock's position running through the file's real frame delays),
            re-syncs to the new file after a skip, pauses when the mock is
            paused and holds its frame; skip, pause from the UI; "Send
            to panel" of a card path (POST /api/play) shows in status, and a
            missing path / a non-GIF give the 404 / 415 toasts; a Formula
            on the panel plays in the preview at the panel's position, by
            name, and one this browser can't find says so in plain words;
            Formulas in Recently played, the playlist editor and its row
            menu by name: never `@formula…`, a .psi path or "Preview:"
  Library   open Consoles (#library/Consoles), search "mario" (only the
            folders with matches, open, counted), platform chip SNES,
            preview one, send it to the panel; no checkboxes until Select,
            then select three (a row tap picks in Select mode)
  Tree      a fresh browser, laptop and phone: the folders (the card's,
            then system ones; no Live, no Effects), ⊟, the keys (↓ → → ↓ Enter ← ←), Consoles'
            3,781 GIFs in a few dozen rows with End reaching the last,
            #library/NEW%202021, Select's folder tick
  Thumbs    a fresh browser, the mock pacing card files (GET /mock/io
            ?kbps=400): the rows in view drawn, <= 2 requests in flight
            (page and mock), each read cut after the first frame (bytes
            per request against the whole copies), copies not GIFs, a
            fling fetching only where it stops, a reload fetching nothing
            (IndexedDB), a hover's clip (kept too), the switch off; a dark-start
            GIF over 32 KB sent whole and paced: a lit still, from one read
            (counted as asked: a read cut short ends as requestfailed)
  Editor    + Add GIFs in a new playlist: three ticked in Arcade (added in
            that order, ✓ in the tree), a folder's tick (Pixel_Art), 'mario'
            + SNES and Add all N shown (again: none added), thumbnails on
            the entries, Alt+↓, ✕, saved in order; the phone's panes take
            turns
  Sets      the playlists are listed by name (All files — the default —,
            Halloween, Christmas; never the obsolete filelist.odm.*);
            Play Christmas (set "filelist.xmas") and All files back as
            ""; + New playlist, Add by filter MD,SNES (Replace with N GIFs),
            save as `smoke` (the file must
            hold exactly the matching filelist.txt lines, in order), activate
            it, delete it (the UI switches back to the default first)
  Cache     the three selected GIFs as a playlist `cachetest`, activated;
            their prepared copies forgotten (POST /api/cache/forget), so the
            Settings card reads "0 of 3"; "Prepare remaining files" makes all
            three, byte-identical to `opendmd-pack convert`, and the
            card reads "3 of 3"
  Damaged   a playlist of two of them (copies forgotten), two damaged
            GIFs written into the overlay (cut short, broken header) and two
            of the card's GIFs past 256 colours (one with its copy
            forgotten, one keeping the card's lossy copy and a .failed line
            in earlier firmware's words); the first GET of one good GIF
            aborted (Playwright route) is retried: one summary line "4 files
            prepared · 2 damaged files skipped (they can't be played
            either)", the damaged ones listed in the disclosure and in
            /api/cache/failed, the two past 256 colours with no copy (the
            lossy one removed), recorded as playing as they are and counted
            as done ("4 of 6"); a second run fetches none of them. Then
            the first is replaced by a GIF of 256 colours or fewer (PUT, as
            Add GIFs and Replace do): its .failed line goes, its exact copy
            survives a run; with the stale line put back (an older player,
            a card edited elsewhere) a run keeps the copy too
  Add GIFs  two GIFs uploaded into Consoles from Library: each GIF and its
            prepared copy land (the copy byte-identical to opendmd-pack), and
            the confirm adds both to `cachetest` ("5 of 5"); deleting one of
            the GIFs takes its copy with it. The names come from the Add GIFs
            dialog (#dl): SNES_Smoke_Added_01/_02 as picked
  Details   POST /api/files/move's 400/404/409; the Details panel of
            SNES_Mega_Man_X_08_sephirot68 (title, platform, category,
            author, every action shown); the Add GIFs dialog guessing
            "Super Metroid" / SNES from SNES_Super_Metroid_01.gif and naming
            it the next free number in Consoles (_11), no title for
            QT6JDNGFS3Q4OO6GBKO4LBW2ZZ4MO375.gif (Add disabled until given
            one), "Toy Story" refused, the name shown as typed; both
            uploaded and prepared; favourited in cachetest and listed in
            /sets/.smooth, then Edit details to another title and category:
            the GIF, its copy, the playlist line, the favourite and the
            Smooth motion line all follow; no Edit in Create Art; Delete
            takes it all away. Phone: the Details sheet opens and closes, no
            horizontal scroll
  Fit       Add GIFs' fitting step (js/fit.js): a CC0 PNG (a crop of
            experiments/art/process/out/a_source_windows.png, a 3x copy of
            a Kenney scene): the sheet, the 3x found, Pixels, the frame over
            the busiest part, Fit and Pixels ½ (their stages), Auto, a tap
            moving the frame; Fit and next -> the details; added as
            SNES_Fit_Test_01.gif: the GIF and its prepared copy land (the
            copy byte-identical to opendmd-pack's), its frame equal to the
            Rust pipeline's at that window (`cargo run --example render` in
            opendmd-art-web); a 12-frame 256x64 GIF fitted to 12 frames of
            128x32 at its delays; a 300-frame 128x32 GIF with no sheet and a
            300-frame 160x40 one by Add as it is, both byte for byte;
            Cancel leaves a file out, two to fit are "1 of 2", "2 of 2";
            the site's converter (js/studio.js, js/find.js, their
            stylesheets) neither asked for nor served; #create and #studio
            lead to the Library. Phone: + Add ▾ and the fitting sheet as
            sheets, no horizontal scroll
  Online    Find art online: + Add ▾ holds Add GIFs… and Find art online,
            a link to https://opendmd.dev/studio/#import in a new tab; a
            Library search that finds nothing offers it with its words
            (#import?q=…) and the one platform chip (&platform=SNES); the
            panel's app asks nothing of the art index
  Auto      preparing by the device (auto_prepare, default "idle"):
            /api/cache `auto` and
            /api/status `cache` keys; the card's sentence while playing
            ("…when the panel is idle · 0 of 3", plus the ETA if an
            earlier pause let it measure its pace), with the mock paused (its
            simulated builder at full pace, "about N s of idle time left")
            and in night mode ("about N nights left"), "All files are
            prepared" after preparing; the option ticked -> "always",
            unticked -> "idle"; a bad value is a 400; a shot of the card
  Smooth    Library's Smooth motion control: hidden for a GIF with
            nothing to smooth (OTHER_DBZ01), a sentence and no switch for
            a 1 px scroll (OTHER_SCROLL_The_Oluk: "already moves one pixel
            at a time"), shown for a candidate
            (OTHER_SCROLL_Xmen01) with the analysis `opendmd-pack smooth
            analyse` prints ("N% ... adds M frames"); Preview plays the
            smooth version in the Library preview and back; on -> the line
            in /sets/.smooth and a marked file byte-identical to
            `opendmd-pack convert` with that list; overwritten with a plain
            one (what the device's builder would make after the cache was
            cleared), "Prepare remaining files" over a playlist of the two
            makes it smooth again; off -> the line gone and the plain file,
            byte-identical to opendmd-pack's; then analysis, tween and
            recode timed in wasm for MD_Demons_Of_Asteborg_01_sephirot68
            (4,489 frames) and OTHER_SCROLL_Xmen01
  Looks     Settings -> Playback's #st-look / #st-glow: Amber + Short saved
            show in /api/config and /api/status (glow_held 12288 while
            playing), the Now preview wears amber (every bright pixel r > g
            > b; now-amber-laptop.png), back to Full colour / Off; the bad
            look/glow/attract values are 400s (attract "clock" and "text:.."
            too: only "" is left)
  No effects  the built-in effects are gone: the Library has no Effects
            folder, tab or fx- form; on the mock POST /api/play of
            an @fx: path is a 415 ("Formulas replace them"), attract "fx:.." is
            a 400, an @fx: line in a playlist is skipped and the rest plays
  No live   the clock and scrolling text are gone: no Live folder, no
            #lib-live form, no "The clock" in Follow's attract select, the
            editor's gone() drops @clock / @text lines; on the mock POST
            /api/play of @clock / @text is a 415 ("are gone"), of @nonsense
            415, and @clock / @text playlist lines are skipped; the
            simulator (opendmd-sim --play '@card:OpenDMD|' --screenshot-canvas,
            default and --look amber) and a wasm Preview on a detached canvas
            draw the same 128x32 pixels (the device pass skips the simulator
            and the API; it does the read-only checks and the look round trip)
  Start-up  Settings -> Start-up (js/boot.js): #st-boot off/short/full shows
            the config's boot_show; saved as the other value and back (the
            device pass too: it restores it); "long", "" and 2 are 400s;
            Preview lights #st-boot-panel and moves, "No card screen" lights
            it; on the mock POST /api/play of @boot?len=card&.. plays as
            "Startup"; the simulator and the page draw that status card
            identically (settings-boot-laptop.png). #st-boot-formula (Start-up)
            starts with "OpenDMD (built in)" and shows the config's
            boot_formula; on the mock a bundled one picked is saved by name,
            its Preview lights and moves, a bad value is a 400, a long inline
            one a 413, and back to the built-in; the Formulas view's Use at
            start-up names a bundled one, and one of yours by its file, which
            Settings lists under Your Formulas; deleting it warns that the
            panel will show OpenDMD at start-up, then clears boot_formula
  Power     Settings -> Power (js/power.js): the Playback brightness slider's
            max follows max_brightness (also after a save); brightness above
            max_brightness is a 400 with the plain message, in the same request
            too; max outside 16..255 is a 400; lowering max lowers brightness in
            the same save (config and PUT reply carry both); the warning is
            hidden at/below brightness_safe_max and shown above it; the
            control saves and round-trips (mock only; settings restored)
  Web app   GET /api/www {version, bytes, entries, ok, error, staged} (the
            version is www/version.txt, what the pack's header carries;
            staged null before a PUT) and the same object as `www` in
            /api/status; PUT /api/www of the built pack is a 200 with staged
            true (kept by GET), of something that is not a pack a 400
  Firmware  a throwaway key pair (tools/fw-sign.py keygen; the mock started
            with --ota-pub) and a fake image (0xE9 + random bytes, a 4mb app
            descriptor) signed as 9.9.9-smoke, plus a copy with one image byte
            flipped, and one with the 8mb layout's magic (ODFW18mb, as
            1.0.0-beta.16 and earlier made). Settings -> Device -> Firmware shows GET
            /api/firmware's version and the board ("DevKit (4 MB)"); a file
            that is not a bundle is refused in the page, and so is the 8mb
            one, in words (the mock refuses its PUT too: 422); the tampered bundle
            is refused by the mock (422, the reason shown, the version
            unchanged); the good one shows its progress, "Restarting…", then
            "Updated to 9.9.9-smoke" once /api/status reports it after the
            mock's simulated restart (its API a 503 for 3 s), the updater's
            `last` line shown, the "Update log" disclosure with the log's
            end (`log`), and About updated. A bundle older than the running
            version asks "… older than the firmware on the panel (X).
            Install it anyway?" (declined: nothing sent); `older()` itself
            on a table of version pairs
  Updates   Check for updates (js/update.js) against a fake project site on
            another port (release.json + files, `Access-Control-Allow-Origin:
            *` except under /nocors/): `wver()` on a table of web app
            versions; `?updates=` naming the running versions -> "Up to
            date"; a 404, no CORS header, not JSON, firmware ahead of the
            release -> a message and no Update button; a release naming a
            missing file, one whose 4mb entry (`variants`) is an 8mb bundle
            (refused in the page), and one whose firmware is tampered (the mock's
            422), install nothing and leave both versions alone; then
            firmware 10.0.0 + web app v10.0.0: each step shown, the mock
            restarts, PUT /api/www takes the pack, the page reloads, and a
            new check says "Up to date (10.0.0)"; Get beta updates is off by
            default; on (saved as the player's beta_updates) the check reads
            opendmd.dev's beta.json?v=&layout=, off again release.json
  Security  the JSON routes without Content-Type application/json are 415
            (any case, parameters allowed; raw uploads take any type); a
            page from another origin (127.0.0.1:<another port>)
            POSTs /api/skip (no-cors fetch) and submits a form to /api/play:
            both 403, nothing skipped or played; the same Origin from a
            script is a 403, its own origin (any case, :80 dropped) is not.
            The API key (last): a bad one is a 400; Settings -> Device ->
            Security's switch makes a 24-character key and shows it once
            (not after a reload, the switch still on); then the API and card
            files need it (401 + WWW-Authenticate: Bearer without; the header
            or ?key= with; the app's own files stay open); a fresh browser
            gets the key dialog, a wrong key asks again, the right one loads
            Now; the switch off opens the API again
  Settings  five tabs at #settings/play|look|time|replay|device, one in the page
            at a time; www_version and the status (no "index") shown; PUT
            brightness, read it back, Saved ✓ fading; WiFi scan; a hostname change is live (reboot_required
            false, status hostname/mdns at once; a WiFi change true) and
            Save network says where the display is now: no link from the
            IP; from smoke-a.local a link to smoke-b.local that loads, and
            to smoke-c-2.local on a (faked) clash; the Display name: a bad
            hostname is a 400, " Rig-Two " is saved as rig-two;
            /api/name-check (taken by an address, free, invalid, its own
            name) and a taken hostname a 409 with nothing saved; status
            `mdns` is the hostname, and with it rewritten to <name>-2
            (route) About shows that address and why; the setup page
            (/setup) prefills Display name, explains the clash, refuses a
            bad name before sending, and Connect sends the WiFi and the
            name together and names http://<name>.local/ (PUT and reboot
            caught), and a taken name (the mock's 409) is explained; in
            Network a taken name is said under the field and Save network
            sends nothing, and with the check faked to "couldn't tell" the
            409 is explained, nothing saved; the platforms row and sheet:
            counts most first, the rare behind +N more, the search, SNES
            and MD saved by Only these (nothing before), All platforms
            clears, platforms "Loo" (alone, or with a set and a
            brightness) a 400 naming it with nothing saved; Now with
            status rewritten to an empty playlist names the filter and
            Clear filter clears it; the playlist choices are labelled; with
            /api/status rewritten to index_state "building" (Playwright
            route), set switching is disabled in Settings and Sets, and comes
            back when it reads "ready"; About's "API reference" links the
            HTTP API on the project site in a new tab: a release's own page
            (dev/api/v<version>.html) when the status says firmware and web
            app are that release, else (this build, `git describe`; a
            version that is no release number) dev/api.html; no api.html in
            the www pack, and the mock serves none

Offline mode (mock pass, after Panel timing): `network` defaults to "on"
and anything but on/off is a 400; Settings › Device › Network has "Turn
WiFi off…" (#st-wifi-off); it opens a dialog warning that the web app
can't reach the display until opendmd.json on the card is edited or the
installer's Connect to Wi-Fi is used over USB; Cancel sends nothing (still
"on"), Turn WiFi off sends the PUT and POST /api/reboot and ends on "WiFi
is off"; then "on" again. With `network` taken out of /api/config (an
older firmware, Playwright route) the control is not shown.

Every view's visible text (and every title tooltip) is checked for "odm" and
"bucket": prepared copies are an implementation detail.

Unreadable-card pass: a second mock with `--sd unreadable` (a card that
mounts but cannot be read, exFAT): status `sd` {mounted: true, readable:
false, error naming FAT32}, the Now page's Card line "Not readable: needs
FAT32" in red and its "Format card…" line, and PUT /api/www replying
503 (a pack is staged on the card or not at all). Then the format: POST /api/card/format without `confirm` is
a 400; the dialog (warning, red button) cancelled changes nothing; Format
card shows progress with `sd.formatting` true (a second POST: 409), ends
"Done" with the card readable, and a format of the now readable card is a
409.

Power-safe pass: a mock with `--power-safe` (an ESP32-S3 whose brownout-loop
guard left the panel off): status reset_note "power-safe: ..." and scan
null, and the #powersafe banner over every view saying the power supply
kept dipping; the slowed-card pass's normal device shows none.

Slowed-card pass: a third mock with `--sd slowed` (a card set to Fast
that has already been slowed in place): status sd {clock_khz 20000,
fallback, slowdowns 1, probe "slowed"}; Settings › Device shows the Card
speed group (#st-cs, Fast), "Card: ... Safe speed", and the slow line
(#st-card-slow); "Try Fast again" hides it and the Card line reads Fast
speed (status 40 MHz). Then the select (Safe and Fast only): Safe (Saved
tick, config safe, status 20 MHz without fallback, its caption,
POST /api/card/full-speed a 409), Fast (40 MHz, its caution); `full` over
the API is accepted, `auto` is a 400.

No-Formulas pass: a fourth mock with `--no-formulas` (a firmware build
without them, `features` []): POST /api/play of a Formula is the 501 with
the firmware's words, and the app's Send to panel toasts them; Formulas is
one note (#f-none, no editor); Settings › Panel has the note (#st-look-none),
not the Formula look picker, and Playback no Formula keep; a playlist with
two Formulas plays its two GIFs (`entries` 2) and the editor marks the
Formulas "skipped on this display".

Remote control pass (`remote_pass`, WEB_SMOKE_ONLY=remote): a mock without
`--connect` has no Settings › Device card, feature or route; one with it
(js/remote.js against the mock's /api/connect routes): the two linked
devices, the switch and its state in words, a rename (cleaned), Control
from this browser (an opendmd.dev link opened by the user, no code on the
panel), Add a device (the code on the panel, the link, the time left) and
Cancel, Remove, Forget all; red: linking while off is the panel's 409 in
words with no link, the routes are 401 without a set API key and the card's
requests carry it, and none of "socket", "token", "secret", "Connect id",
"pairing" in its words.

A few requests fail on purpose (the 404/415 plays, a preview's try for a
prepared copy that is not there, and the aborted GIF download); they are
listed in `expected` and are not counted as console errors.

Real-device pass (--device): first the web app as the device serves it
from its flash pack (GET /api/www verified, with the version this build
would write; when that version equals the local build's, every file the
device serves is byte-identical to what the pack holds — the `.gz` where
there is one, with `Content-Encoding: gzip`; the page loaded straight from
the device renders the Now view with no console errors; the misses and heap
across that part). Then the local build served through
`mock-device.py --proxy`, so nothing is written to the device's flash. Now
(and a minute of the preview's drift against the panel: median, max, RTT —
DRIFT_S=60 by default),
Library (+ a preview, sent to the panel with POST /api/play, which must show
up in /api/status; the Smooth motion control shown for OTHER_SCROLL_Xmen01,
nothing switched), a preview of a GIF that has a prepared copy (fetched from
the copy, never the GIF), the cache count (/api/cache, waited until ready),
the playlists listed by name, Settings (read only; the auto-prepare fields
and sentence, the setting left alone), the Studio (opens, "Find art for a
game" finds Super Metroid in the real SNES index and loads its pictures
from GitHub; nothing saved) and one write: save a set
named `smoke` and delete it. No preparing, no filelist or config changes.

www update pass (also alone: --www-update-only): the app is served as two
builds whose wasm modules and glue are marked (tools/www-build-id.py
writes each one's js/build.js); the first with 1.0.0-beta.13's headers
(the wasm kept an hour), then the files replaced by the second and a plain
reload: every wasm module, and its glue, must be the second build's (the
beta.13 -> beta.14 failure: an old Psi compiler run by a new app). Also:
a wasm file goes out no-cache with an ETag, and 304 for it.

Screenshots of every view at 1280x800 and 390x844 go to target/web-smoke/.
Any console error or page error fails the run.
"""
import argparse
import atexit
import base64
import filecmp
import gzip
import http.server
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

REPO = Path(__file__).resolve().parents[1]
CARD = Path(os.environ.get("DMD_CARD_ROOT") or REPO / "card")


def card_gifs() -> list[str]:
    """The playlist's GIFs (filelist.txt) that the card copy really holds:
    the dump lists a few it does not, and a check that plays or fetches one
    would meet a 404 (and a console error)."""
    lines = (CARD / "filelist.txt").read_text(encoding="utf-8-sig").split("\n")
    return [l.strip() for l in lines if l.strip().endswith(".gif") and (CARD / l.strip().lstrip("/")).is_file()]
OUT = Path(os.environ.get("WEB_SMOKE_OUT", REPO / "target" / "web-smoke"))
# The website converter's game name index, published on the site (the site
# repo's tools/site.py); every page's context answers it from the committed
# files (site_art_index), so no test reaches the network, and online_checks
# checks the panel's app never asks for it. Requests seen: [(url, Origin header)].
SITE_ART = "https://opendmd.dev/art-index/v1/"
ART_INDEX = REPO / "opendmd-web" / "art-index"
site_art_asked: list[tuple[str, str | None]] = []
SIZES = {"laptop": (1280, 800), "phone": (390, 844)}
VIEWS = ["now", "library", "sets", "settings"]

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        failures.append(what)


def fnv1a32(b: bytes) -> int:
    h = 0x811C9DC5
    for x in b:
        h = ((h ^ x) * 0x01000193) & 0xFFFFFFFF
    return h


def cache_path(gif_path: str) -> str:
    """/gifs/Cat/X.gif -> /cache/Cat/<xx>/X.gif (opendmd_core::layout)."""
    rel = gif_path.split("/", 2)[2]
    d, name = rel.rsplit("/", 1)
    return f"/cache/{d}/{fnv1a32(name.encode()) & 0xFF:02x}/{name}"


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


_www_snap: Path | None = None


def www_snapshot() -> Path:
    """The web app as it was when the run began, copied once: the mock serves
    this, not opendmd-web/www-panel (make web's output as the pack holds it: the
    sources with their scripts minified, tools/web-minify.py, less the site's
    files, tools/www-panel.py). `make web` (and the site's build) rewrite that
    directory (delete the .gz files, replace pkg/), and a page that loads
    its modules in that moment gets a 404 and never draws: a build running
    beside the smoke made a bare wait time out. (A reload would not do:
    the page under test is the thing being measured.)"""
    global _www_snap
    if _www_snap is None:
        OUT.mkdir(parents=True, exist_ok=True)
        _www_snap = Path(tempfile.mkdtemp(prefix="www-snap-", dir=OUT)) / "www"
        shutil.copytree(REPO / "opendmd-web" / "www-panel", _www_snap)
        if (REPO / "opendmd-web" / "www.pack").is_file():  # beside it, where the mock looks (www_info)
            shutil.copy2(REPO / "opendmd-web" / "www.pack", _www_snap.parent / "www.pack")
        atexit.register(shutil.rmtree, _www_snap.parent, True)
    return _www_snap


mock_logs: list[Path] = []


def mock_errors() -> None:
    """Every mock's unhandled errors (each answered 500), with tracebacks."""
    hits = []
    for log in mock_logs:
        text = log.read_text(errors="replace") if log.is_file() else ""
        hits += [f"{log.name}: {blk.strip()}" for blk in text.split("mock-device: ")[1:] if blk.startswith("unhandled error")]
    check(not hits, f"mock: no unhandled errors (500s) in {len(mock_logs)} mock runs")
    for h in hits:
        print("  !!   " + h.replace("\n", "\n  !!   "))


def start_mock(args: list[str]) -> tuple[subprocess.Popen, str]:
    port = free_port()
    if "--www" not in args:
        args = [*args, "--www", str(www_snapshot())]
    # Its output (with --quiet: the banner and any unhandled error's
    # traceback, each a 500 to the page) goes to a file, read back by
    # mock_errors() at the end: a 500 is a bug in the mock, never noise.
    OUT.mkdir(parents=True, exist_ok=True)
    log = OUT / f"mock-{len(mock_logs)}.log"
    mock_logs.append(log)
    with log.open("wb") as f:
        proc = subprocess.Popen(
            ["uv", "run", str(REPO / "tools" / "mock-device.py"), "--port", str(port), "--quiet", *args],
            stdout=f, stderr=subprocess.STDOUT)
    # Up to ~30 s: on a fresh machine uv may first install the mock's packages.
    for _ in range(300):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return proc, f"http://127.0.0.1:{port}"
        except OSError:
            if proc.poll() is not None:
                break
            time.sleep(0.1)
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    # Say why: the mock's own output (a missing --root, a bad argument, a traceback).
    out = log.read_text(errors="replace").strip() if log.is_file() else ""
    raise RuntimeError(f"mock-device.py did not come up on port {port} (exit {proc.returncode}), "
                       f"arguments {args}; its output ({log}):\n{out or '(none)'}")


def start_replay(token: str = "4321", speed: float = 1.0) -> tuple[subprocess.Popen, str, int]:
    """A fake RePlayOS (tools/mock-replay.py) on a free port, for the Follow
    RePlayOS checks. Returns (process, base url, port)."""
    port = free_port()
    proc = subprocess.Popen(
        ["uv", "run", str(REPO / "tools" / "mock-replay.py"), "--port", str(port),
         "--token", token, "--speed", str(speed), "--quiet"],
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return proc, f"http://127.0.0.1:{port}", port
        except OSError:
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("mock-replay.py did not come up")


def replay_post(replay_base: str, path: str) -> None:
    """A no-body POST to one of mock-replay's control endpoints."""
    req = urllib.request.Request(replay_base + path, data=b"", method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        r.read()


def replay_goto(replay_base: str, step: int) -> None:
    replay_post(replay_base, f"/mock/goto?step={step}")


def replay_set_token(replay_base: str, value: str) -> None:
    replay_post(replay_base, "/mock/token?value=" + urllib.parse.quote(value, safe=""))


def wait_context(base: str, ok, timeout_s: float = 20) -> dict:
    """Poll /api/status's `context` (Follow RePlayOS) until `ok(context)`."""
    deadline = time.time() + timeout_s
    c = {}
    while True:
        c = get_json(base + "/api/status")["context"]
        if ok(c) or time.time() > deadline:
            return c
        time.sleep(0.15)


def get_json(url: str):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def lit(page: Page, canvas: str) -> int:
    return page.evaluate("""(sel) => {
        const c = document.querySelector(sel);
        const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0;
        for (let i = 0; i < d.length; i += 4) if (d[i] > 60 || d[i+1] > 60 || d[i+2] > 60) n++;
        return n;
    }""", canvas)


def wait_lit(page: Page, canvas: str, what: str, timeout_s: float = 20) -> None:
    deadline = time.time() + timeout_s
    n = 0
    while time.time() < deadline:
        n = lit(page, canvas)
        if n > 200:
            break
        page.wait_for_timeout(250)
    check(n > 200, f"{what}: preview lit ({n} px)")


def sync_state(page: Page) -> dict:
    """The Now preview's last sync (js/now.js puts it on #now-drift)."""
    return page.evaluate("() => ({...document.querySelector('#now-drift').dataset})")


def status_reads(page: Page, seconds: float) -> int:
    """GET /api/status requests the page makes in `seconds`."""
    n = [0]

    def seen(r):
        if urllib.parse.urlparse(r.url).path == "/api/status":
            n[0] += 1
    page.on("request", seen)
    page.wait_for_timeout(int(seconds * 1000))
    page.remove_listener("request", seen)
    return n[0]


def events_checks(page: Page, base: str) -> None:
    """Now on the stream (GET /api/events, mock-device.py's as the
    firmware's): live, with status reads only for what the events lack;
    in step through it; back to polling, still in step, when the stream is
    refused (503), goes quiet or the firmware has none (404); live again when
    it is back (`/mock/events`)."""
    live = lambda: page.evaluate("() => document.querySelector('#now-drift').dataset.live === 'true'")  # noqa: E731
    conn = lambda: page.get_attribute("#now-conn", "title")  # noqa: E731
    page.wait_for_function("document.querySelector('#now-drift').dataset.live === 'true'", timeout=10000)
    ev = get_json(base + "/mock/events")
    n = status_reads(page, 6)
    check(live() and conn() == "Live" and ev["listeners"] >= 1,
          f"now: the stream is live ({ev}), {n} status reads in 6 s (polling: ~12)")
    check(n <= 4, f"now: with the stream, status reads only at a new file ({n} in 6 s, dwell 4 s)")
    # In step on the events: every sync for 10 s but each file's first (the
    # jump from free-running into step, minus the file's elapsed: 100-200 ms
    # under load). (Not "the k-th sync of one file": at a 4 s dwell a file
    # gets two or three syncs on the stream, fewer when the 3 s beat runs
    # late, and a wait for one that never came ended on a first sync.)
    drifts, rtts = drift_stats(page, 10)
    check(live() and len(drifts) >= 2 and max(abs(d) for d in drifts) < 60,
          "now: in step on the stream's events (" + summarise("syncs", drifts, rtts) + ")")
    # The app's drift is each sync against the last: a mirror late by the
    # same amount every time shows none. Against the panel itself, at one
    # instant: in step; then a mirror 150 ms late (its syncs taken 150 ms
    # after the panel was there, as an event latency nobody allowed for
    # would be) must show as that.
    got = mirror_vs_device(page)
    check(len(got) >= 5 and abs(median(got)) < 60,
          f"now: the mirror where the panel is, on the stream ({mirror_summary(got)})")
    page.evaluate("""() => { const pv = document.querySelector('#now-panel').preview, f = pv.syncTo;
        pv.syncTo = (e, at, r) => f.call(pv, e, at + 150, r); }""")
    try:
        next_sync(page)
        late = mirror_vs_device(page)
        st = sync_state(page)
    finally:
        page.evaluate("() => { delete document.querySelector('#now-panel').preview.syncTo; }")
    check(len(late) >= 5 and -200 < median(late) < -100,
          f"now: a mirror 150 ms late is caught ({mirror_summary(late)}; the app's own drift {st.get('drift')} ms)")
    next_sync(page)
    got = mirror_vs_device(page)
    check(len(got) >= 5 and abs(median(got)) < 60, f"now: back in step at the next sync ({mirror_summary(got)})")
    # A skip: the stream brings the new file (no status read asked for it).
    path = sync_state(page).get("path")
    post_json(base + "/api/skip", {})
    st = wait_sync(page, 2, not_path=path)
    now_path = get_json(base + "/api/status")["now_playing"]["path"]
    check(st.get("path") == now_path and abs(float(st.get("drift", 1e9))) < 60,
          f"now: a skip arrives on the stream and re-syncs (drift {st.get('drift')} ms, {st.get('path')})")
    # Quiet (open, nothing sent): back to polling after 10 s, live again once it talks.
    get_json(base + "/mock/events?mode=quiet")
    page.wait_for_function("document.querySelector('#now-drift').dataset.live === 'false'", timeout=16000)
    n = status_reads(page, 3)
    check(n >= 4 and conn() == "Live (polling)", f"now: a quiet stream -> polling ({n} status reads in 3 s, '{conn()}')")
    get_json(base + "/mock/events?mode=on")
    page.wait_for_function("document.querySelector('#now-drift').dataset.live === 'true'", timeout=20000)
    check(True, "now: the stream talks again -> live")
    # Refused (two listen already): polling, in step; the stream again later (30 s).
    get_json(base + "/mock/events?mode=full&drop=1")
    page.wait_for_function("document.querySelector('#now-drift').dataset.live === 'false'", timeout=8000)
    k = int(sync_state(page).get("k", 0))
    st = wait_sync(page, k + 3)
    n = status_reads(page, 3)
    check(n >= 4 and abs(float(st.get("drift", 1e9))) < 60,
          f"now: stream refused (503) -> polling ({n} status reads in 3 s), in step (drift {st.get('drift')} ms)")
    get_json(base + "/mock/events?mode=on")
    page.wait_for_function("document.querySelector('#now-drift').dataset.live === 'true'", timeout=45000)
    check(True, "now: the stream is tried again after a refusal -> live")
    # Firmware without the route (404): polling for good, still in step.
    expected.append("/api/events")
    try:
        get_json(base + "/mock/events?mode=off&drop=1")
        page.wait_for_function("document.querySelector('#now-drift').dataset.live === 'false'", timeout=8000)
        page.wait_for_timeout(5000)  # (the retry after a live stream ends: 3 s, then the 404)
        opened = get_json(base + "/mock/events")["opened"]
        k = int(sync_state(page).get("k", 0))
        st = wait_sync(page, k + 3)
        n = status_reads(page, 3)
        check(n >= 4 and abs(float(st.get("drift", 1e9))) < 60,
              f"now: no stream (404, older firmware) -> polling ({n} status reads in 3 s), in step (drift {st.get('drift')} ms)")
        get_json(base + "/mock/events?mode=on")
        page.wait_for_timeout(4000)
        check(get_json(base + "/mock/events")["opened"] == opened and not live(),
              "now: after a 404 the stream is not asked for again (this page)")
    finally:
        get_json(base + "/mock/events?mode=on")
        expected.remove("/api/events")
    # Back on the stream for what follows: the page as a person would load it.
    page.reload()
    page.wait_for_function("document.querySelector('#now-drift')?.dataset.live === 'true'", timeout=15000)


def wait_sync(page: Page, k: int, not_path: str | None = None, timeout_s: float = 15) -> dict:
    """Until the preview has synced `k` times to one file (not `not_path`)."""
    deadline = time.time() + timeout_s
    st = {}
    while time.time() < deadline:
        st = sync_state(page)
        if int(st.get("k", 0)) >= k and st.get("path") != not_path:
            break
        page.wait_for_timeout(100)
    return st


def drift_stats(page: Page, seconds: float) -> tuple[list[float], list[float]]:
    """Every sync's drift and RTT for `seconds`, leaving out each file's
    first sync (the jump from free-running into step). Prints the range of
    the measured position rates."""
    drifts, rtts, rates, seen = [], [], [], None
    deadline = time.time() + seconds
    while time.time() < deadline:
        st = sync_state(page)
        key = (st.get("path"), st.get("k"))
        if key != seen and int(st.get("k", 0)) >= 2:
            drifts.append(float(st["drift"]))
            rtts.append(float(st["rtt"]))
            rates.append(float(st["rate"]))
        seen = key
        page.wait_for_timeout(50)
    if rates:
        print(f"  position rate (panel ms per ms): {min(rates):.4f}..{max(rates):.4f}")
    return drifts, rtts


def next_sync(page: Page, timeout_s: float = 12) -> dict:
    """Until the preview syncs again (to any file)."""
    seen = sync_state(page)
    deadline = time.time() + timeout_s
    st = seen
    while time.time() < deadline:
        st = sync_state(page)
        if (st.get("path"), st.get("k")) != (seen.get("path"), seen.get("k")):
            break
        page.wait_for_timeout(50)
    return st


def mirror_vs_device(page: Page, n: int = 7, timeout_s: float = 15) -> list[tuple[float, float]]:
    """[(ms, rtt)]: the mirror's position minus the panel's, at one instant,
    `n` times. The panel's is the mock's `elapsed_ms` from one status read,
    stamped somewhere in the read, taken at its middle on the page's clock
    (so off by at most half its round trip); the mirror's there is
    PanelPreview.positionAt (it changes nothing). Only while the preview is
    synced to the file the mock is on, neither paused."""
    out = []
    deadline = time.time() + timeout_s
    while len(out) < n and time.time() < deadline:
        r = page.evaluate("""async () => {
            const pv = document.querySelector('#now-panel').preview;
            const t0 = performance.now();
            const res = await fetch('/api/status', { cache: 'no-store' });
            const t1 = performance.now();
            const s = await res.json(), np = s.now_playing;
            const ok = !s.paused && pv.synced && !pv.paused && pv.path === np.path;
            return ok ? [pv.positionAt((t0 + t1) / 2) - np.elapsed_ms, t1 - t0] : null;
        }""")
        if r is not None:
            out.append((r[0], r[1]))
        page.wait_for_timeout(200)
    return out


def median(got: list[tuple[float, float]]) -> float:
    d = sorted(x for x, _ in got)
    return d[len(d) // 2] if d else float("nan")


def mirror_summary(got: list[tuple[float, float]]) -> str:
    if not got:
        return "no reads"
    d = sorted(x for x, _ in got)
    r = sorted(x for _, x in got)
    return (f"{len(d)} reads, mirror minus panel median {median(got):.1f} ms, "
            f"range {d[0]:.1f}..{d[-1]:.1f} ms; read rtt median {r[len(r) // 2]:.1f} ms, max {r[-1]:.1f} ms")


def summarise(what: str, drifts: list[float], rtts: list[float]) -> str:
    if not drifts:
        return f"{what}: no syncs"
    a = sorted(abs(d) for d in drifts)
    r = sorted(rtts)
    return (f"{what}: {len(a)} syncs, |drift| median {a[len(a) // 2]:.1f} ms, max {a[-1]:.1f} ms, "
            f"p90 {a[int(len(a) * 0.9)]:.1f} ms; rtt median {r[len(r) // 2]:.1f} ms, min {r[0]:.1f} ms")


def canvas_sum(page: Page, sel: str) -> int:
    return page.evaluate("""(sel) => {
        const c = document.querySelector(sel);
        const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0;
        for (let i = 0; i < d.length; i += 4) n = (n * 31 + d[i] + d[i+1] * 3 + d[i+2] * 7) >>> 0;
        return n;
    }""", sel)


# The Now preview, hooked at Preview.load: the canvas just before the new
# file goes in (the old picture), and the new file's path and bytes.
HOOK_LOAD = """async () => {
    const m = (await import('./js/web.js')).default;  // the app's instance (js/wasm.js)
    const P = m.Preview.prototype;
    P.__orig ??= P.load;
    window.__tr = null;
    P.load = function (path, bytes) {
        const c = document.querySelector('#now-panel');
        if (c.offsetParent !== null && !window.__tr)
            window.__tr = { path, bytes: bytes.slice(), at: performance.now(),
                            before: c.getContext('2d').getImageData(0, 0, c.width, c.height).data };
        return P.__orig.call(this, path, bytes);
    };
}"""

# The Now preview now, against the picture before the load and against the
# new file's first frame rendered by a second Preview with no transition.
# Pixels count as different when their RGB differs by more than 24 in sum.
MID_TRANSITION = """async () => {
    const c = document.querySelector('#now-panel');
    const mid = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    const dt = performance.now() - window.__tr.at;
    const m = (await import('./js/web.js')).default;  // the app's instance (js/wasm.js)
    m.Preview.prototype.load = m.Preview.prototype.__orig;
    const { look } = await import('./js/preview.js');
    const o = document.createElement('canvas');
    o.width = c.width;
    const p = new m.Preview(o, look.gamma, look.gain, look.bloom, look.flat);
    p.setTransition('none', 400);
    p.load(window.__tr.path, window.__tr.bytes);
    p.frame();
    const first = o.getContext('2d').getImageData(0, 0, o.width, o.height).data;
    p.free();
    const diff = (a, b) => { let n = 0; for (let i = 0; i < a.length; i += 4)
        if (Math.abs(a[i] - b[i]) + Math.abs(a[i+1] - b[i+1]) + Math.abs(a[i+2] - b[i+2]) > 24) n++; return n; };
    return { dt, path: window.__tr.path, vs_before: diff(mid, window.__tr.before), vs_first: diff(mid, first),
             before_first: diff(window.__tr.before, first) };
}"""


def wait_config(base: str, ok, timeout_s: float = 10) -> dict:
    deadline = time.time() + timeout_s
    while True:
        cfg = get_json(base + "/api/config")
        if ok(cfg) or time.time() > deadline:
            return cfg
        time.sleep(0.2)


def wait_until(ok, timeout_s: float = 10) -> bool:
    """Whether `ok()` came true within `timeout_s` (tried every 0.2 s)."""
    deadline = time.time() + timeout_s
    while not ok():
        if time.time() > deadline:
            return False
        time.sleep(0.2)
    return True


def mid_transition(page: Page, base: str) -> dict:
    """Skip on the device; ~200 ms after the Now preview loads the new file
    (the transition's start), compare the preview with the old picture and
    with the new file's first frame. Tries up to three skips for a pair of
    files that differ enough to tell."""
    r = {}
    for _ in range(3):
        wait_sync(page, 2)
        page.evaluate(HOOK_LOAD)
        post_json(base + "/api/skip", {})
        page.wait_for_function("window.__tr !== null", timeout=15000)
        page.wait_for_function("performance.now() - window.__tr.at >= 200", timeout=5000)
        r = page.evaluate(MID_TRANSITION)
        if r["before_first"] > 2000:
            break
    return r


def transition_checks(page: Page, base: str) -> None:
    """Settings -> Transition: save Dissolve and Wipe (Normal), and check the
    Now preview is mid-transition 200 ms into a new file each time; the card's
    Preview button plays one on the page; bad values are refused."""
    cfg = get_json(base + "/api/config")
    check(cfg.get("transition") == "dissolve" and cfg.get("transition_ms") == 400,
          f"settings: transition in /api/config ({cfg.get('transition')}, {cfg.get('transition_ms')})")
    for bad in ({"transition": "sparkle"}, {"transition_ms": 5}, {"transition_ms": 9000}):
        try:
            put_json(base + "/api/config", bad)
            check(False, f"settings: {bad} refused")
        except urllib.error.HTTPError as e:
            check(e.code == 400, f"settings: {bad} refused ({e.code})")
    for kind, label in (("dissolve", "Dissolve"), ("wipe_left", "Wipe")):
        goto_view(page, "settings/look")
        # Saved as chosen (no Save button).
        page.select_option("#st-trans", kind)
        page.select_option("#st-trans-ms", "400")
        cfg = wait_config(base, lambda c: c["transition"] == kind and c["transition_ms"] == 400)
        check(cfg["transition"] == kind and cfg["transition_ms"] == 400, f"settings: {label} / Normal saved ({cfg['transition']}:{cfg['transition_ms']})")
        goto_view(page, "now")
        r = mid_transition(page, base)
        check(r["vs_before"] > 0.1 * r["before_first"] and r["vs_first"] > 0.1 * r["before_first"],
              f"now: {label} 400 ms, {r['dt']:.0f} ms after the new file loaded the preview differs from the old "
              f"picture ({r['vs_before']} px) and from the new file's first frame ({r['vs_first']} px); "
              f"those two differ by {r['before_first']} px ({r['path']})")
    # The card's Preview: the panel's file, restarted with a transition, on
    # the page only (choosing Blinds saves it; the panel is not restarted).
    goto_view(page, "settings/look")
    page.select_option("#st-trans", "blinds")
    wait_config(base, lambda c: c["transition"] == "blinds")
    before = get_json(base + "/api/status")["now_playing"]
    page.click("#st-trans-preview")
    wait_lit(page, "#st-trans-panel", "settings transition preview")
    page.wait_for_timeout(700)
    page.click("#st-trans-preview")
    page.wait_for_timeout(150)
    card = OUT / "settings-transition-laptop.png"
    page.locator("#st-trans-card").screenshot(path=str(card))
    print(f"  shot {card}")
    after = get_json(base + "/api/status")
    check(get_json(base + "/api/config")["transition"] == "blinds" and after["now_playing"]["ordinal"] == before["ordinal"],
          "settings: Blinds saved as chosen; Preview plays on the page only (the panel untouched)")
    page.select_option("#st-trans", "dissolve")
    check(wait_config(base, lambda c: c["transition"] == "dissolve")["transition"] == "dissolve", "settings: back to Dissolve")
    no_leaks(page, "settings (transition)")
    goto_view(page, "now")


def shot(page: Page, name: str, size: str) -> None:
    path = OUT / f"{name}-{size}.png"
    page.screenshot(path=str(path))
    print(f"  shot {path}")


# URL substrings of requests that fail on purpose (a 404/415 play). A
# preview asks for the prepared copy first, and a 404 there is normal; so
# is Smooth motion's list on a card that has none yet.
# (`?new=1`: a create-only upload whose name was taken answers 409 and the
# web app tries the next number: expected, the add test checks it.)
expected: list[str] = ["/cache/", "/sets/.smooth", "new=1"]


def unexpected(url: str) -> bool:
    return not any(e in url for e in expected)


def retried(url: str) -> bool:
    """A 503 here is the stream queue being full, and the web app asks again
    (thumbs.js for GIFs, source.js `queued` for listings and card reads), or
    a third page listening to /api/events (Now polls, and tries it again)."""
    return any(p in url for p in ("/gifs/", "/api/files", "/api/cache/list", "/api/cache/failed", "/api/events"))


def new_page(browser, size: str, errors: list[str], banner: bool = False) -> Page:
    w, h = SIZES[size]
    phone = size == "phone"
    # bypass_csp: Playwright's wait_for_function evaluates strings, which the
    # panel's CSP refuses (as it should); csp_checks loads the app without it.
    ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=3 if phone else 1,
                              is_mobile=phone, has_touch=phone, bypass_csp=True)
    site_art_index(ctx)
    page = ctx.new_page()
    # The no-key banner (js/keynag.js) is "Not now" for this visit, as a
    # person would leave it: the layout checks measure the views without it.
    # key_checks looks at it on a page of its own (banner=True).
    if not banner:
        page.add_init_script("try { sessionStorage.setItem('odmd.keynag', 'later'); } catch (e) {}")
    # (A CORS refusal's line names the URL in its text, not its location.)
    page.on("console", lambda m: m.type == "error" and unexpected(m.location.get("url", "")) and unexpected(m.text)
            and not ("status of 503" in m.text and retried(m.location.get("url", "")))
            and not ("status of 409" in m.text and "/api/files/" in m.location.get("url", "") and "new=1" in m.location.get("url", ""))
            and errors.append(f"[{size}] console: {m.text}"))
    page.on("pageerror", lambda e: errors.append(f"[{size}] pageerror: {e}"))
    # Chromium's console line for a failed load has no URL; this does.
    page.on("response", lambda r: r.status >= 400 and unexpected(r.url) and not (r.status == 503 and retried(r.url))
            and errors.append(f"[{size}] HTTP {r.status} {r.request.method} {r.url}"))
    # And which load a connection closed with no response was (Chromium's
    # ERR_EMPTY_RESPONSE console line has no URL either).
    page.on("requestfailed", lambda r: "EMPTY_RESPONSE" in (r.failure or "")
            and print(f"  ..   [{size}] no response: {r.method} {r.url}"))
    page.on("dialog", lambda d: d.accept())
    return page


def site_art_index(ctx) -> None:
    """The site's art-index/v1/ for this context, from opendmd-web/art-index/,
    with the site's `Access-Control-Allow-Origin: *`."""
    def answer(route) -> None:
        site_art_asked.append((route.request.url, route.request.headers.get("origin")))
        f = ART_INDEX / urllib.parse.urlsplit(route.request.url).path.rsplit("/", 1)[-1]
        if f.is_file():
            route.fulfill(status=200, body=f.read_bytes(), headers={"access-control-allow-origin": "*", "content-type": "application/json"})
        else:
            route.fulfill(status=404, body="", headers={"access-control-allow-origin": "*"})
    ctx.route(SITE_ART + "*", answer)


TREE = "document.querySelector('#lib-list')?._tree"


def pick_cat(page: Page, value: str) -> None:
    """Library: the folder `value` (a directory under gifs/) open at the top, the others closed: `#library/<folder>`, what a
    link to a folder does. A search or a platform chip would filter it: they
    are cleared first."""
    page.evaluate("location.hash = '#library'")
    page.wait_for_selector("#view-library.on")
    page.wait_for_selector("#lib-search", timeout=30000)
    if page.input_value("#lib-search"):
        page.fill("#lib-search", "")
    for chip in page.query_selector_all("#lib-chips .chip.on"):  # platforms picked without a search
        chip.click()
    page.evaluate(f"location.hash = '#library/' + encodeURIComponent({json.dumps(value)})")
    page.wait_for_function(f"(t => t && t.open.size === 1 && t.open.has({json.dumps(value)}) && t.rows.some(r => r.cat === {json.dumps(value)} && !r.path)"
                           f" && !t.rows.some(r => r.ld))({TREE})", timeout=30000)


def settings_tab_checks(page: Page) -> None:
    """Settings' five tabs: bare #settings is Playback, each tab its own
    address, only the open one in the page, a click changes the address."""
    goto_view(page, "settings")
    tabs = page.eval_on_selector_all("#st-tabs .tab", "els => els.map(e => [e.dataset.tab, e.textContent, e.classList.contains('on')])")
    want = [["play", "Playback", True], ["look", "Panel", False], ["time", "Schedule", False], ["replay", "RePlayOS", False], ["wifi", "WiFi", False],
            ["remote", "Remote control", False], ["updates", "Updates", False], ["advanced", "Advanced", False], ["about", "About", False]]
    # (Remote control only in a build with it.)
    conn = "connect" in (page.evaluate("import('./js/state.js').then(m => m.app.status.features || [])") or [])
    check(tabs == [x for x in want if conn or x[0] != "remote"], f"settings: the tabs, Device's cards split over WiFi … About, bare #settings opens Playback ({tabs})")
    for t, sel in (("look", "#st-glow"), ("time", "#tm-zone"), ("replay", "#fo-host"), ("wifi", "#st-hostname"), ("updates", "#fw-check"),
                   ("advanced", "#st-facts"), ("about", "#st-about"), ("play", "#st-set")):
        page.click(f"#st-tabs [data-tab={t}]")
        page.wait_for_selector(f"#st-tab-{t}", timeout=20000)
        page.wait_for_selector(sel, timeout=20000)
        others = page.locator(".stab").count()
        check(page.evaluate("location.hash") == f"#settings/{t}" and others == 1,
              f"settings: the {t} tab at #settings/{t}, alone in the page ({others} tab panel(s))")
    page.evaluate("location.hash = '#settings/device'")
    page.wait_for_selector("#st-tab-wifi", timeout=20000)
    check(page.evaluate("location.hash") == "#settings/wifi", "settings: #settings/device, the old tab's address, leads to WiFi")
    check(page.locator("#st-adv").count() == 0 and page.locator("#st-plats .chip").count() == 0,
          "settings: no Advanced card in Playback, no platform chip wall")


def goto_view(page: Page, view: str) -> None:
    """`view`, or `settings/<tab>` (play, look, time, replay, wifi, remote,
    updates, advanced, about: only the open tab is in the page) or `sets/edit`."""
    page.evaluate(f"location.hash = '#{view}'")
    name, _, sub = view.partition("/")
    page.wait_for_selector(f"#view-{name}.on")
    if name == "settings":
        page.wait_for_selector(f"#st-tab-{sub or 'play'}", timeout=20000)
    page.wait_for_timeout(300)


# The headings' pixel font (www/fonts/silkscreen.woff2, tools/font-subset.py):
# per view, the selectors that must be in Silkscreen and those that must not.
FONT_VIEWS = {
    "now": (["#top strong", "#view-now .look>summary"], ["#now-skip", "#nav a", ".nowt b"]),
    "library": ([], [".lib-q input", ".vrow:not([hidden])", "#nav a"]),
    "sets": (["#view-sets .sl h2"], ["#sets-new", "#sets-list button.pl"]),
    "settings": (["#view-settings .ptitle", "#view-settings .stab h2"], ["#st-tabs .tab", "#view-settings label"]),
    "settings/time": (["#view-settings .stab>.grp>h3"], ["#view-settings .stab .tick"]),
    "settings/advanced": (["#view-settings .stab>.grp>h3"], ["#view-settings .facts dd"]),
}


def font_checks(page: Page, base: str, size: str) -> None:
    """Silkscreen loads (self-hosted, `font/woff2`) and the headings use it at
    a multiple of its 8 px grid, weight 400, no letter-spacing; body text,
    buttons, inputs, tabs, nav and content titles do not. Each view is shot
    into OUT/font/ for a look at crispness and wrapping."""
    r = page.request.get(base + "/fonts/silkscreen.woff2")
    check(r.ok and r.headers.get("content-type", "").startswith("font/woff2") and r.body()[:4] == b"wOF2",
          f"font [{size}]: fonts/silkscreen.woff2 served as {r.headers.get('content-type')} ({len(r.body())} B)")
    page.evaluate("document.fonts.ready")
    loaded = page.evaluate("[...document.fonts].filter(f => f.family.replace(/\"/g, '') === 'Silkscreen').map(f => f.status)")
    check(loaded == ["loaded"], f"font [{size}]: the Silkscreen face loaded ({loaded})")
    (OUT / "font").mkdir(parents=True, exist_ok=True)
    js = """sels => sels.flatMap(s => [...document.querySelectorAll(s)].filter(e => e.offsetParent).map(e => {
        const c = getComputedStyle(e);
        return [s, e.textContent.trim().slice(0, 24), c.fontFamily.split(',')[0].replace(/"/g, ''), c.fontSize, c.fontWeight, c.letterSpacing,
                e.scrollWidth - e.clientWidth];
      }))"""
    for view, (pixel, plain) in FONT_VIEWS.items():
        goto_view(page, view)
        page.wait_for_timeout(500)
        heads = page.evaluate(js, pixel)
        bad = [h for h in heads if h[2] != "Silkscreen" or h[3] not in ("16px", "24px", "32px") or h[4] != "400"
               or h[5] not in ("normal", "0px") or h[6] > 0]
        check(bool(heads) or not pixel, f"font [{size}]: {view} has its headings ({len(heads)})")
        check(not bad, f"font [{size}]: {view} headings in Silkscreen at 16/24 px, 400, no letter-spacing, no overflow"
              + (f" ({bad})" if bad else ""))
        others = [h for h in page.evaluate(js, plain) if h[2] == "Silkscreen"]
        check(not others, f"font [{size}]: {view} body text, buttons, inputs and nav not in Silkscreen" + (f" ({others})" if others else ""))
        page.screenshot(path=str(OUT / "font" / f"{view.replace('/', '-')}-{size}.png"))
    # Content titles (computed even while the Details panel is closed).
    goto_view(page, "library")
    fam = page.eval_on_selector("#lib-d-title", "e => getComputedStyle(e).fontFamily")
    check("Silkscreen" not in fam, f"font [{size}]: a GIF's title (Details) stays in the body face ({fam[:30]})")
    goto_view(page, "now")


def sun_checks(page: Page, base: str) -> None:
    """Night mode from sunset to sunrise (Settings › Schedule): offered only
    with a location, a note says where to set it; with one where it is night
    now (the equator at solar midnight) the panel dims, `mode_until` is the
    sunrise less the offset, and Now's banner says so. Leaves no location
    and no night mode."""
    refresh = "import('./js/state.js').then(({ app }) => app.refreshConfig())"
    put_json(base + "/api/config", {"lat": None, "lon": None})
    goto_view(page, "settings/time")
    page.evaluate(refresh)
    page.wait_for_selector("#sc-night-sun-note:not([hidden])", timeout=10000)
    off = page.eval_on_selector("#sc-night-when option[value=sun]", "o => o.disabled")
    note = page.inner_text("#sc-night-sun-note")
    check(off and "Location" in note, f"sun: no location -> sunset to sunrise disabled, the note points to Location ('{note}')")
    utc = datetime.now(ZoneInfo("UTC"))
    lon = round((-15 * (utc.hour + utc.minute / 60) + 180) % 360 - 180, 2)
    put_json(base + "/api/config", {"lat": 0, "lon": lon})
    page.evaluate(refresh)
    page.wait_for_function("!document.querySelector('#sc-night-when option[value=sun]').disabled", timeout=10000)
    page.check("#sc-night-on")
    page.select_option("#sc-night-when", "sun")
    page.select_option("#sc-night-offset", "30")
    page.select_option("#sc-night-mode", value="dim")
    sched = wait_schedule(base, lambda s: (s.get("night") or {}).get("sun") is True and s["night"].get("offset") == 30 and s["night"].get("mode") == "dim")
    n = sched.get("night") or {}
    check(n.get("sun") is True and n.get("offset") == 30 and n.get("mode") == "dim" and page.is_hidden("#sc-night-from"),
          f"sun: saved as a night by the sun, 30 min shorter, dimmed ({n})")
    st = wait_until(lambda: get_json(base + "/api/status")["mode"] == "dim", 10) and get_json(base + "/api/status")
    want = datetime.now(ZoneInfo(get_json(base + "/api/config")["tz_name"] or "UTC")) + timedelta(hours=5.5)
    got = st and st["mode_until"]
    gap = got and ((int(got[:2]) * 60 + int(got[3:])) - (want.hour * 60 + want.minute) + 720) % 1440 - 720
    check(bool(got) and abs(gap) <= 40, f"sun: on at the equator at solar midnight, until {got} (sunrise less 30 min: about {want:%H:%M})")
    goto_view(page, "now")
    page.wait_for_selector("#now-banner[data-mode='dim']", timeout=15000)
    banner = page.inner_text("#now-banner")
    # (Worked out once a night, as on the device: the same minute at every read.)
    again = get_json(base + "/api/status")["mode_until"]
    check(banner.startswith(f"Dimmed for the night until {got}") and again == got, f"sun: Now's banner '{banner}', the end still {again}")
    # An offset that isn't one of the choices (the API's) is shown, and kept by the next change.
    put_json(base + "/api/schedule", {"rules": [], "night": {**n, "offset": 45}})
    goto_view(page, "settings/time")
    page.wait_for_function("document.querySelector('#sc-night-offset').value === '45'", timeout=10000)
    page.select_option("#sc-night-mode", value="off")
    sched = wait_schedule(base, lambda s: (s.get("night") or {}).get("mode") == "off")
    check((sched.get("night") or {}).get("offset") == 45 and "45 min shorter" in page.inner_text("#sc-night-offset"),
          f"sun: an offset of 45 shows as '45 min shorter' and survives a change ({sched.get('night')})")
    page.uncheck("#sc-night-on")
    wait_schedule(base, lambda s: s.get("night") is None)
    put_json(base + "/api/config", {"lat": None, "lon": None})
    page.evaluate(refresh)
    check(wait_until(lambda: get_json(base + "/api/status")["mode"] == "normal", 10), "sun: night mode off again")


def dates_checks(page: Page, base: str) -> None:
    """Rules with dates (Settings › Schedule): Add Christmas puts its rule
    first (the card has filelist.xmas), says its dates and goes from the
    offers; a rule edited with dates round today plays, one with dates far
    from it doesn't; a bad date is a 400. Leaves no rules."""
    goto_view(page, "settings/time")
    page.wait_for_selector("#sc-seasons [data-season='filelist.xmas']", timeout=10000)
    page.click("#sc-seasons [data-season='filelist.xmas']")
    sched = wait_schedule(base, lambda s: bool(s.get("rules")))
    r0 = (sched.get("rules") or [{}])[0]
    page.wait_for_selector("#sc-rules [data-rule='0']", timeout=10000)
    page.wait_for_selector("#sc-seasons [data-season='filelist.xmas']", state="detached", timeout=10000)
    text = page.inner_text("#sc-rules [data-rule='0'] .grow")
    check(r0 == {"days": [], "from": "00:00", "to": "00:00", "set": "filelist.xmas", "dates": ["12-01", "12-26"]}
          and text.startswith("1 Dec–26 Dec, Every day, all day → Christmas") and page.locator("#sc-seasons [data-season='filelist.xmas']").count() == 0,
          f"dates: Add Christmas -> the first rule {r0}, '{text}', no longer offered")
    tz = ZoneInfo(get_json(base + "/api/config")["tz_name"] or "UTC")
    today = datetime.now(tz)
    xmas = today.month == 12 and today.day <= 26
    # A rule round today (a day either side: whatever the mock's minute), every day, all day.
    page.click("#sc-add")
    page.wait_for_selector("#sc-edit:not([hidden])")
    for day in (6, 7):
        page.click(f"#sc-days .chip[data-day='{day}']")
    page.fill("#sc-from", "00:00")
    page.fill("#sc-to", "00:00")
    page.select_option("#sc-set", value="filelist.hall")
    a, b = today - timedelta(days=1), today + timedelta(days=1)
    page.fill("#sc-date-from-d", str(a.day))
    page.select_option("#sc-date-from-m", str(a.month))
    page.fill("#sc-date-to-d", str(b.day))
    page.select_option("#sc-date-to-m", str(b.month))
    page.click("#sc-rule-save")
    page.wait_for_selector("#sc-rules [data-rule='1']", timeout=10000)
    sched = get_json(base + "/api/schedule")
    r1 = sched["rules"][1]
    st = get_json(base + "/api/status")
    check(r1.get("dates") == [f"{a:%m-%d}", f"{b:%m-%d}"] and sorted(r1["days"]) == [1, 2, 3, 4, 5, 6, 7]
          and st["schedule"]["rule"] == (0 if xmas else 1),
          f"dates: a rule from {a:%d %b} to {b:%d %b} saved ({r1}) and in force (rule {st['schedule']['rule']})")
    far = today + timedelta(days=120)
    put_json(base + "/api/schedule", {"rules": [{**r1, "dates": [f"{far:%m-%d}", f"{far:%m-%d}"]}], "night": None})
    check(get_json(base + "/api/status")["schedule"]["rule"] is None, f"dates: one day in {far:%B} is not today")
    try:
        put_json(base + "/api/schedule", {"rules": [{**r1, "dates": ["02-30", "03-01"]}], "night": None})
        code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    check(code == 400, f"dates: 30 February is a 400 ({code})")
    put_json(base + "/api/schedule", {"rules": [], "night": None})
    page.reload()
    page.wait_for_selector("#view-settings.on #st-tab-time", timeout=20000)
    page.wait_for_selector("#sc-seasons [data-season='filelist.xmas']", timeout=10000)
    check(get_json(base + "/api/status")["schedule"]["rule"] is None, "dates: rules cleared, Christmas offered again")


def wait_schedule(base: str, ok, timeout_s: float = 10) -> dict:
    deadline = time.time() + timeout_s
    while True:
        sched = get_json(base + "/api/schedule")
        if ok(sched) or time.time() > deadline:
            return sched
        time.sleep(0.2)


def wait_playing(base: str, path: str, timeout_s: float = 6) -> str:
    """Poll /api/status until now_playing.path is `path`; returns the last one."""
    deadline = time.time() + timeout_s
    cur = ""
    while time.time() < deadline:
        cur = get_json(base + "/api/status")["now_playing"]["path"]
        if cur == path:
            break
        time.sleep(0.2)
    return cur


def last_toast(page: Page, kind: str) -> str:
    page.wait_for_selector(f"#toasts .toast.{kind}", timeout=10000)
    return page.eval_on_selector_all(f"#toasts .toast.{kind}", "els => els.at(-1).textContent")


def toast_or_none(page: Page, kind: str, timeout: float = 10000) -> str:
    """The last toast of `kind`, or "" when none comes (a check then fails, not the run)."""
    try:
        page.wait_for_selector(f"#toasts .toast.{kind}", timeout=timeout)
    except PlaywrightTimeoutError:
        return ""
    return page.eval_on_selector_all(f"#toasts .toast.{kind}", "els => els.at(-1).textContent")


def send_from_library(page: Page, base: str, what: str) -> None:
    page.wait_for_selector("#lib-play:not([disabled])", timeout=10000)
    path = page.get_attribute("#lib-play", "data-path")
    page.click("#lib-play")
    cur = wait_playing(base, path)
    check(cur == path, f"{what}: Send to panel -> /api/status plays {path} (got {cur})")


def put_bytes(url: str, body: bytes) -> dict:
    req = urllib.request.Request(url, data=body, method="PUT")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def delete_path(base: str, path: str) -> None:
    try:
        urllib.request.urlopen(urllib.request.Request(base + "/api/files" + urllib.parse.quote(path), method="DELETE"), timeout=30).close()
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise


def wait_file(f: Path, ok, timeout_s: float = 15) -> str:
    """A card file's text once `ok(text)` holds (or the last read)."""
    deadline = time.time() + timeout_s
    t = ""
    while time.time() < deadline:
        t = f.read_text() if f.exists() else ""
        if ok(t):
            return t
        time.sleep(0.1)
    return t


def smart_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Smart playlists (js/smart.js, js/plbuild.js), in a fresh browser: a
    dot-file in /sets/ is a plain file (no playlist install); + New
    playlist, Add by filter over every GIF on the card with the words
    `title:smokesmart` and Keep this search: only Replace, the editor says
    it is built from a search; saved, the playlist holds the one GIF and
    /sets/.smart its search, the row says Smart; Edit search brings the
    words back, and words it cannot read say why; a second GIF added
    behind its back, the row's Refresh finds it (+1); Rename and Duplicate
    take the search along; opened again (it is in the editor already), a
    row taken out while it is read stays out; edited by hand and saved, it
    stops being smart; a refresh under way meanwhile does not write the
    search back over it; Delete waits for a read of it under way, and takes
    its line."""
    sets = overlay / "sets"
    r = put_text(base + "/api/files/sets/.probe", "x\n")
    check(r.get("path") == "/sets/.probe" and r.get("bytes") == 2 and "entries" not in r,
          f"smart: a dot-file in /sets/ is written as a plain file, not installed as a playlist ({r})")
    delete_path(base, "/sets/.probe")
    src = (CARD / card_gifs()[0].lstrip("/")).read_bytes()
    a, b = "/gifs/Consoles/MD_Smokesmart_01.gif", "/gifs/Consoles/MD_Smokesmart_02.gif"
    put_bytes(base + "/api/files" + a, src)
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#sets")
    page.wait_for_selector("#sets-list [data-path='/filelist.txt']", timeout=20000)
    page.click("#sets-new")
    open_builder(page)
    page.select_option("#b-base", "")
    page.fill("#b-words", "title:smokesmart")
    page.check("#b-keep")
    page.wait_for_function("document.querySelector('#b-use').textContent === 'Replace with 1 GIF'", timeout=60000)
    check(page.is_disabled("#b-append"), "smart: Keep this search leaves Replace only")
    page.click("#b-use")
    page.wait_for_selector("#builder", state="detached", timeout=5000)
    page.wait_for_function("!document.querySelector('#set-smart').hidden && /smokesmart/.test(document.querySelector('#set-smart').textContent)", timeout=5000)
    check(True, f"smart: the editor says it is built from a search ({page.inner_text('#set-smart')!r})")
    page.fill("#set-name", "smart-a")
    page.click("#set-save")
    page.wait_for_selector("#sets-list [data-path='/sets/smart-a.txt'] .tag.smart", timeout=30000)
    sm = wait_file(sets / ".smart", lambda t: "smart-a" in t)
    check((sets / "smart-a.txt").read_text() == a + "\n" and re.search(r"(^|\n)/sets/smart-a\.txt\tq=title:smokesmart\tat=\d+\n", sm) is not None,
          f"smart: saved, the playlist holds the GIF and /sets/.smart its search ({sm!r})")
    check(page.inner_text("#sets-list [data-path='/sets/smart-a.txt'] .tag.smart") == "Smart", "smart: the row says Smart")
    page.click("#set-smart-edit")
    page.wait_for_selector("#builder", timeout=5000)
    check(page.input_value("#b-words") == "title:smokesmart" and page.is_checked("#b-keep") and page.input_value("#b-base") == "",
          "smart: Edit search brings its words back, kept, over every GIF")
    page.fill("#b-words", "title:smokesmart rating>=9")
    page.wait_for_function("document.querySelector('#b-count').textContent.includes('1 to 5')", timeout=10000)
    check(page.is_disabled("#b-use"), f"smart: words it cannot read say why ({page.inner_text('#b-count')!r})")
    page.keyboard.press("Escape")
    put_bytes(base + "/api/files" + b, src)
    sets_do(page, "/sets/smart-a.txt", "refresh")
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast')].some((t) => /smart-a.*[+−]/.test(t.textContent))", timeout=60000)
    t = page.eval_on_selector_all("#toasts .toast", "els => els.map((e) => e.textContent).filter((x) => x.includes('smart-a')).at(-1)")
    got = wait_file(sets / "smart-a.txt", lambda t: b in t)
    check(got == a + "\n" + b + "\n" and "+1 −0" in t, f"smart: Refresh finds a GIF added since ({got!r}, '{t}')")
    page.evaluate("() => { window.prompt = () => 'smart-b'; }")
    sets_do(page, "/sets/smart-a.txt", "rename")
    page.wait_for_selector("#sets-list [data-path='/sets/smart-b.txt'] .tag.smart", timeout=30000)
    sm = wait_file(sets / ".smart", lambda t: "smart-b" in t and "smart-a" not in t)
    check("/sets/smart-b.txt\tq=title:smokesmart" in sm and "smart-a" not in sm, f"smart: Rename takes the search along ({sm!r})")
    sets_do(page, "/sets/smart-b.txt", "duplicate")
    page.wait_for_selector("#sets-list [data-path='/sets/smart-b 2.txt'] .tag.smart", timeout=30000)
    check("/sets/smart-b 2.txt\tq=" in (sets / ".smart").read_text(), "smart: Duplicate is smart too")
    # The editor has smart-b already (the rename took it along): opened
    # again, its rows stay there to edit while the card is read. A row
    # taken out meanwhile is kept, not put back by the read landing (CI
    # 33e72b6: the open replaced the editor's playlist, the ✕ lost, Save
    # kept it smart). The read is held until the ✕ is in.
    held: list = []
    is_b = lambda r: r.request.method == "GET" and urllib.parse.unquote(r.request.url).endswith("/sets/smart-b.txt")
    page.route("**/sets/smart-b.txt*", lambda r: held.append(r) if is_b(r) else r.continue_())
    page.click("#sets-list [data-path='/sets/smart-b.txt'] button.pl")
    page.wait_for_function("document.querySelector('#set-title').textContent === 'smart-b'", timeout=10000)
    deadline = time.time() + 20
    while not held and time.time() < deadline:
        page.wait_for_timeout(50)
    check(page.is_visible("#set-smart") and len(held) == 1, f"smart: opened, the editor shows its search ({len(held)} read held)")
    page.click("#set-entries .vrow:not([hidden]) >> nth=0 >> button.rm")
    for r in held:
        r.continue_()
    page.unroute("**/sets/smart-b.txt*")
    page.wait_for_function("import('./js/state.js').then((m) => !m.app.tq.has('/sets/smart-b.txt'))", timeout=10000)
    rows = page.eval_on_selector_all("#set-entries .vrow[data-path]:not([hidden])", "els => els.map((e) => e.dataset.path)")
    check(rows == [b], f"smart: opened again, a row taken out while it is read stays out ({rows})")
    page.click("#set-save")
    page.wait_for_function("document.querySelector('#set-smart').hidden", timeout=10000)
    page.wait_for_selector("#sets-list [data-path='/sets/smart-b.txt'] .tag.smart", state="detached", timeout=10000)
    sm = wait_file(sets / ".smart", lambda t: "smart-b.txt" not in t)
    check((sets / "smart-b.txt").read_text() == b + "\n" and "smart-b.txt" not in sm
          and page.locator("#sets-list [data-path='/sets/smart-b.txt'] .tag.smart").count() == 0,
          f"smart: edited by hand and saved, it is an ordinary playlist ({sm!r})")
    no_leaks(page, "smart playlists")
    # A refresh under way while the playlist is changed by hand and saved
    # does not write the search's list back over it: its read of the
    # playlist is held until the hand save is in.
    c, pb = "/gifs/Consoles/MD_Smokesmart_03.gif", "/sets/smart-b 2.txt"
    put_bytes(base + "/api/files" + c, src)
    page.click(f"#sets-list [data-path='{pb}'] button.pl")
    page.wait_for_function("document.querySelector('#set-title').textContent === 'smart-b 2' && !document.querySelector('#set-smart').hidden"
                           " && document.querySelectorAll('#set-entries .vrow[data-path]:not([hidden])').length === 2", timeout=10000)
    page.wait_for_function("import('./js/state.js').then((m) => !m.app.tq.size)", timeout=10000)
    page.evaluate("import('./js/util.js').then((m) => { window.__refreshed = []; m.on('refreshed', (p) => window.__refreshed.push(p)); })")
    held = []
    is_pb = lambda r: r.request.method == "GET" and urllib.parse.unquote(r.request.url).endswith(pb)
    page.route("**/sets/smart-b*", lambda r: held.append(r) if is_pb(r) else r.continue_())
    sets_do(page, pb, "refresh")
    deadline = time.time() + 30
    while not held and time.time() < deadline:
        page.wait_for_timeout(50)
    page.click("#set-entries .vrow:not([hidden]) >> nth=0 >> button.rm")
    page.click("#set-save")
    page.wait_for_function("document.querySelector('#set-smart').hidden", timeout=10000)
    wait_file(sets / ".smart", lambda t: "smart-b 2" not in t)
    for r in held:
        r.continue_()
    page.unroute("**/sets/smart-b*")
    page.wait_for_function("window.__refreshed.includes('/sets/smart-b 2.txt')", timeout=20000)
    got = (sets / "smart-b 2.txt").read_text()
    check(len(held) == 1 and got == b + "\n" and "smart-b 2" not in (sets / ".smart").read_text(),
          f"smart: a refresh under way does not write the search back over a hand save ({len(held)} read held, {got!r})")
    delete_path(base, c)
    # Delete waits for a read of the playlist under way (the list's count
    # of it, here) to be answered: sent after it, the read was a 404 (CI on
    # main, 2026-11-26: the count a refresh's list started, read the moment
    # Delete went out). The count's read is held while Delete is asked.
    held, deletes = [], []
    page.route("**/sets/smart-b*", lambda r: held.append(r) if is_pb(r) else r.continue_())
    on_req = lambda r: r.method == "DELETE" and urllib.parse.unquote(r.url).endswith("/api/files" + pb) and deletes.append(r.url)
    page.on("request", on_req)
    page.evaluate("import('./js/util.js').then((m) => m.emit('config'))")
    deadline = time.time() + 20
    while not held and time.time() < deadline:
        page.wait_for_timeout(50)
    sets_do(page, pb, "delete")
    page.wait_for_timeout(800)
    early = len(deletes)
    for r in held:
        r.continue_()
    page.unroute("**/sets/smart-b*")
    page.wait_for_selector("#sets-list [data-path='/sets/smart-b 2.txt']", state="detached", timeout=30000)
    page.remove_listener("request", on_req)
    check(len(held) == 1 and early == 0 and len(deletes) == 1,
          f"smart: Delete waits for a read of the playlist under way ({len(held)} read held, {early} deletes sent meanwhile, {len(deletes)} in all)")
    sm = wait_file(sets / ".smart", lambda t: "smart-b 2" not in t)
    check("smart-b 2" not in sm, f"smart: Delete takes its line ({sm!r})")
    page.context.close()
    for p in ("/sets/smart-b.txt", a, b):
        delete_path(base, p)


def smart_more_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Smart playlists, the hard cases: a refresh over a folder that cannot
    be read (the mock's 500) says so and leaves the playlist as it was;
    /sets/.smart written behind the page's back (another browser) keeps its
    line when the page saves a smart playlist of its own; a smart playlist
    open in the editor and written again behind it (a GIF tagged) saves
    with no question and stays smart; then the races, each made certain
    with a held request: a hand save after a refresh's unanswered write
    wins (and no late date brings its line back); a refresh read during a
    hand save, or under way when a new search is saved, writes nothing; a
    refresh's date survives the searches read again; a delete after a
    refresh's unanswered write stays; of two opens, the second wins."""
    sets = overlay / "sets"
    src = (CARD / card_gifs()[0].lstrip("/")).read_bytes()
    a, b = "/gifs/Consoles/MD_Smokefold_01.gif", "/gifs/Arcade/MD_Smokefold_02.gif"
    for p in (a, b):
        put_bytes(base + "/api/files" + p, src)
    smart0 = (sets / ".smart").read_text() if (sets / ".smart").exists() else ((CARD / "sets" / ".smart").read_text() if (CARD / "sets" / ".smart").exists() else "")
    tags0 = (sets / ".tags").read_text() if (sets / ".tags").exists() else None
    put_text(base + "/api/sets/sm-f", a + "\n" + b + "\n")
    put_text(base + "/api/files/sets/.smart", smart0 + "/sets/sm-f.txt\tq=title:smokefold\tat=1762732800\n")
    page = new_page(browser, "laptop", errors)
    asked: list[str] = []
    page.on("dialog", lambda d: asked.append(d.message))
    page.goto(base + "/#sets")
    page.wait_for_selector("#sets-list [data-path='/sets/sm-f.txt'] .tag.smart", timeout=30000)
    expected.append("dir=%2Fgifs%2FArcade")
    get_json(base + "/mock/fail-list?dir=/gifs/Arcade&n=1")
    sets_do(page, "/sets/sm-f.txt", "refresh")
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast.bad')].some((e) => e.textContent.includes('couldn’t be read'))", timeout=60000)
    expected.remove("dir=%2Fgifs%2FArcade")
    sm = (sets / ".smart").read_text()
    check((sets / "sm-f.txt").read_text() == a + "\n" + b + "\n" and "/sets/sm-f.txt\tq=title:smokefold\tat=1762732800" in sm,
          "smart: a refresh over a folder that cannot be read says so, the playlist and its date as they were")
    # Another browser's line, written after this page read the file.
    put_text(base + "/api/sets/sm-x", a + "\n")
    put_text(base + "/api/files/sets/.smart", sm + "/sets/sm-x.txt\tq=title:smokefold limit:1\tat=1762732800\n")
    page.evaluate("p => import('./js/tags.js').then(async (m) => (await m.tags()).set(p, 0, ['smokefold']))", a)
    wait_tags(overlay, lambda t: "smokefold" in t.get(a, ""))
    page.click("#sets-new")
    open_builder(page)
    page.select_option("#b-base", "")
    page.fill("#b-words", "tag:smokefold")
    page.check("#b-keep")
    page.wait_for_function("document.querySelector('#b-use').textContent === 'Replace with 1 GIF'", timeout=60000)
    page.click("#b-use")
    page.wait_for_selector("#builder", state="detached", timeout=5000)
    page.fill("#set-name", "sm-g")
    page.click("#set-save")
    page.wait_for_selector("#sets-list [data-path='/sets/sm-g.txt'] .tag.smart", timeout=30000)
    sm = wait_file(sets / ".smart", lambda t: "sm-g" in t)
    check("/sets/sm-x.txt\tq=" in sm and "/sets/sm-g.txt\tq=tag:smokefold" in sm and "/sets/sm-f.txt" in sm,
          f"smart: a line another browser wrote is kept when this one saves ({sm!r})")
    # Open in the editor, written again behind it: Save asks nothing, stays smart.
    page.evaluate("p => import('./js/tags.js').then(async (m) => (await m.tags()).set(p, 0, ['smokefold']))", b)
    page.wait_for_function("document.querySelector('#set-count').textContent.startsWith('2 GIFs')", timeout=60000)
    n = len(asked)
    page.click("#set-save")
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast')].some((e) => e.textContent.startsWith('Saved “sm-g”'))", timeout=20000)
    sm = wait_file(sets / ".smart", lambda t: "sm-g" in t)
    check(len(asked) == n and "/sets/sm-g.txt\tq=tag:smokefold" in sm and sorted((sets / "sm-g.txt").read_text().split()) == sorted([a, b]),
          f"smart: open in the editor and written again behind it, Save asks nothing and it stays smart ({asked[n:]}, {sm!r})")
    # The races between the editor, a refresh and a delete, each made
    # certain by holding a request (page.route) until the other side is in.
    # Each playlist holds a and b; its search (title:smokefold) finds c too.
    c = "/gifs/Consoles/MD_Smokefold_03.gif"
    races = ("sm-h", "sm-k", "sm-q", "sm-d", "sm-e", "sm-r")
    for n in races:
        put_text(base + "/api/sets/" + n, a + "\n" + b + "\n")
    put_text(base + "/api/files/sets/.smart", sm + "".join(f"/sets/{n}.txt\tq=title:smokefold\tat=1762732800\n" for n in races))
    put_bytes(base + "/api/files" + c, src)
    page.goto(base + "/#sets")
    page.reload()
    page.wait_for_selector("#sets-list [data-path='/sets/sm-r.txt'] .tag.smart", timeout=30000)
    # Every toast shown, kept (one lasts 4 s: a slow page may miss it).
    page.evaluate("""() => { window.__toasts = []; new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes)
      if (n.classList?.contains('toast')) window.__toasts.push(n); }).observe(document.body, { childList: true, subtree: true }); }""")
    # And every row Refresh finished (a refresh let go of meanwhile says nothing).
    page.evaluate("import('./js/util.js').then((m) => { window.__refreshed = []; m.on('refreshed', (p) => window.__refreshed.push(p)); })")
    smart_line = lambda n: re.search(rf"(^|\n)/sets/{n}\.txt\t[^\n]*", (sets / ".smart").read_text())
    is_req = lambda r, method, end: r.request.method == method and urllib.parse.unquote(r.request.url).split("?")[0].endswith(end)
    answered: list[str] = []
    page.on("response", lambda r: answered.append(r.request.method + " " + urllib.parse.unquote(r.url).split("?")[0]))

    holds: dict[str, list] = {}

    def hold(pattern: str, ok, first: bool = True, answered_now: bool = False) -> list:
        """Requests to `pattern` that `ok(route)` picks are held (the first
        only, or every one); `answered_now`: the card answers it at once,
        the page only gets the answer once released."""
        held: list = []
        def on(r) -> None:
            if ok(r) and not (first and held):
                held.append((r, r.fetch()) if answered_now else (r, None))
            else:
                r.continue_()
        page.route(pattern, on)
        holds[pattern] = held
        return held

    def release(pattern: str, held: list) -> None:
        holds.pop(pattern, None)
        for r, resp in held:
            r.fulfill(response=resp) if resp else r.continue_()
        page.unroute(pattern)

    def release_all() -> None:
        for pattern, held in list(holds.items()):
            try:
                release(pattern, held)
            except Exception:
                pass

    def wait_for(cond, what: str, timeout_s: float = 30) -> None:
        deadline = time.time() + timeout_s
        while not cond():
            if time.time() > deadline:
                check(False, f"smart: {what} within {timeout_s:.0f} s")
                raise TimeoutError(what)
            page.wait_for_timeout(50)

    def edit(n: str) -> None:
        page.click(f"#sets-list [data-path='/sets/{n}.txt'] button.pl")
        page.wait_for_function(f"document.querySelector('#set-title')?.textContent === '{n}' && document.querySelector('#set-smart')?.hidden === false"
                               " && document.querySelectorAll('#set-entries .vrow[data-path]:not([hidden])').length === 2", timeout=10000)
        page.wait_for_function("import('./js/state.js').then((m) => !m.app.tq.size)", timeout=10000)

    def refreshed(n: str) -> None:
        page.wait_for_function(f"window.__refreshed.includes('/sets/{n}.txt')", timeout=30000)

    try:
        # A refresh's write still unanswered when a hand save starts: the hand
        # save goes after it and is what the card keeps; the refresh does not
        # then write its date (the line would come back once dropped).
        edit("sm-h")
        held = hold("**/api/sets/sm-h*", lambda r: is_req(r, "PUT", "/api/sets/sm-h"))
        held_sm = hold("**/sets/.smart*", lambda r: r.request.method == "PUT" and "sm-h.txt" in (r.request.post_data or ""), first=False)
        sets_do(page, "/sets/sm-h.txt", "refresh")
        wait_for(lambda: held, "the refresh's PUT")
        page.click("#set-entries .vrow:not([hidden]) >> nth=0 >> button.rm")
        page.click("#set-save")
        page.wait_for_timeout(1000)  # (a hand save not waiting its turn is on its way by now)
        early = len([x for x in answered if x.endswith("/api/sets/sm-h")])
        release("**/api/sets/sm-h*", held)
        page.wait_for_function("document.querySelector('#set-smart').hidden", timeout=20000)
        wait_file(sets / ".smart", lambda t: "sm-h" not in t)
        page.wait_for_timeout(500)
        n_sm = len(held_sm)
        release("**/sets/.smart*", held_sm)
        refreshed("sm-h")
        page.wait_for_timeout(1000)
        got = (sets / "sm-h.txt").read_text()
        check(len(held) == 1 and early == 0 and got == b + "\n" and not smart_line("sm-h") and n_sm == 0,
              f"smart: a hand save waits for a refresh's write of the playlist still under way, and the card keeps it ({early} PUT answered while held, {got!r}, {n_sm} late date writes)")
        # A refresh whose read lands while the hand save's PUT is unanswered
        # (its search not yet dropped) writes nothing.
        edit("sm-k")
        page.click("#set-entries .vrow:not([hidden]) >> nth=0 >> button.rm")
        held = hold("**/api/sets/sm-k*", lambda r: is_req(r, "PUT", "/api/sets/sm-k"))
        page.click("#set-save")
        wait_for(lambda: held, "the hand save's PUT")
        k0 = len(answered)
        sets_do(page, "/sets/sm-k.txt", "refresh")
        wait_for(lambda: any(x.endswith("/sets/sm-k.txt") and x.startswith("GET") for x in answered[k0:]), "the refresh's read")
        page.wait_for_timeout(300)
        release("**/api/sets/sm-k*", held)
        page.wait_for_function("document.querySelector('#set-smart').hidden", timeout=20000)
        refreshed("sm-k")
        wait_file(sets / ".smart", lambda t: "sm-k" not in t)
        page.wait_for_timeout(500)
        got = (sets / "sm-k.txt").read_text()
        check(len(held) == 1 and got == b + "\n" and not smart_line("sm-k"),
              f"smart: a refresh read while a hand save is unanswered writes nothing over it ({got!r})")
        # A refresh under way with the old search when the editor saves a new
        # one: it writes nothing (the old search's list, over the new one's).
        edit("sm-q")
        held = hold("**/sets/sm-q.txt*", lambda r: is_req(r, "GET", "/sets/sm-q.txt"))
        sets_do(page, "/sets/sm-q.txt", "refresh")
        wait_for(lambda: held, "the refresh's read")
        page.click("#set-smart-edit")
        page.wait_for_selector("#builder", timeout=5000)
        page.fill("#b-words", "title:smokefold limit:1")
        page.wait_for_function("document.querySelector('#b-use').textContent === 'Replace with 1 GIF'", timeout=60000)
        page.click("#b-use")
        page.wait_for_selector("#builder", state="detached", timeout=5000)
        page.click("#set-save")
        page.wait_for_function("[...document.querySelectorAll('#toasts .toast')].some((e) => e.textContent.startsWith('Saved “sm-q”'))", timeout=20000)
        wait_file(sets / ".smart", lambda t: "/sets/sm-q.txt\tq=title:smokefold limit:1" in t)
        release("**/sets/sm-q.txt*", held)
        refreshed("sm-q")
        page.wait_for_timeout(500)
        got, rows = (sets / "sm-q.txt").read_text(), page.eval_on_selector_all("#set-entries .vrow[data-path]:not([hidden])", "els => els.length")
        check(len(held) == 1 and len(got.split()) == 1 and rows == 1 and "limit:1" in smart_line("sm-q").group(0),
              f"smart: a refresh under way with the old search writes nothing once a new one is saved ({got!r}, {rows} rows)")
        # A refresh's date, with the searches read again meanwhile: written.
        held = hold("**/sets/sm-d.txt*", lambda r: is_req(r, "GET", "/sets/sm-d.txt"))
        sets_do(page, "/sets/sm-d.txt", "refresh")
        wait_for(lambda: held, "the refresh's read")
        page.evaluate("import('./js/smart.js').then((m) => m.load(true))")
        release("**/sets/sm-d.txt*", held)
        refreshed("sm-d")
        line = wait_file(sets / ".smart", lambda t: "/sets/sm-d.txt\t" in t and "/sets/sm-d.txt\tq=title:smokefold\tat=1762732800" not in t, 10)
        check(len(held) == 1 and "/sets/sm-d.txt\tq=title:smokefold\tat=1762732800" not in line,
              f"smart: a refresh writes its date when the searches were read again meanwhile ({smart_line('sm-d').group(0)!r})")
        # Delete while a refresh's write is unanswered: the delete goes after
        # it, and the playlist stays gone.
        held = hold("**/api/sets/sm-e*", lambda r: is_req(r, "PUT", "/api/sets/sm-e"))
        sets_do(page, "/sets/sm-e.txt", "refresh")
        wait_for(lambda: held, "the refresh's PUT")
        sets_do(page, "/sets/sm-e.txt", "delete")
        page.wait_for_timeout(1000)  # (a delete not waiting its turn is answered by now)
        release("**/api/sets/sm-e*", held)
        page.wait_for_selector("#sets-list [data-path='/sets/sm-e.txt']", state="detached", timeout=30000)
        wait_file(sets / ".smart", lambda t: "sm-e" not in t)
        page.wait_for_timeout(1000)
        check(len(held) == 1 and not (sets / "sm-e.txt").exists() and not smart_line("sm-e"),
              f"smart: a playlist deleted while a refresh writes it stays deleted ({(sets / 'sm-e.txt').exists()})")
        # Two opens, the second asked for before the first's read answers: the
        # editor ends on the second.
        held_f = hold("**/sets/sm-f.txt*", lambda r: is_req(r, "GET", "/sets/sm-f.txt"))
        held_x = hold("**/sets/sm-x.txt*", lambda r: is_req(r, "GET", "/sets/sm-x.txt"))
        page.click("#sets-list [data-path='/sets/sm-f.txt'] button.pl")
        wait_for(lambda: held_f, "sm-f's read")
        page.click("#sets-list [data-path='/sets/sm-x.txt'] button.pl")
        wait_for(lambda: held_x, "sm-x's read")
        release("**/sets/sm-f.txt*", held_f)
        page.wait_for_function("import('./js/state.js').then((m) => !m.app.tq.has('/sets/sm-f.txt'))", timeout=10000)
        page.wait_for_timeout(300)
        release("**/sets/sm-x.txt*", held_x)
        page.wait_for_function("import('./js/state.js').then((m) => !m.app.tq.size)", timeout=10000)
        page.wait_for_timeout(300)
        t = page.text_content("#set-title")
        check(len(held_f) == 1 and len(held_x) == 1 and t == "sm-x", f"smart: two opens one after the other, the editor ends on the second ({t!r})")
        # A refresh still reading the playlist when Delete is confirmed: its
        # read answered (by the card, before the delete) but not yet seen,
        # it writes nothing once seen, the playlist nor its line (the line
        # still there: drop's read of the searches held).
        page.wait_for_function("document.querySelector(\"#sets-list [data-path='/sets/sm-r.txt'] .n\")?.textContent === '2'", timeout=20000)
        page.wait_for_function("import('./js/state.js').then((m) => !m.app.tq.size)", timeout=10000)
        held = hold("**/sets/sm-r.txt*", lambda r: is_req(r, "GET", "/sets/sm-r.txt"), answered_now=True)
        sets_do(page, "/sets/sm-r.txt", "refresh")
        wait_for(lambda: held, "the refresh's read of sm-r")
        held_sm = hold("**/sets/.smart*", lambda r: r.request.method == "GET")
        sets_do(page, "/sets/sm-r.txt", "delete")
        wait_for(lambda: not (sets / "sm-r.txt").exists() and held_sm, "the delete, then drop's read of the searches")
        release("**/sets/sm-r.txt*", held)
        page.wait_for_timeout(1000)  # (a refresh that took it for its own has written it by now)
        back = (sets / "sm-r.txt").exists()
        release("**/sets/.smart*", held_sm)
        refreshed("sm-r")
        if not back:
            page.wait_for_selector("#sets-list [data-path='/sets/sm-r.txt']", state="detached", timeout=30000)
            wait_file(sets / ".smart", lambda t: "sm-r" not in t)
        page.wait_for_timeout(1000)
        check(len(held) == 1 and not back and not (sets / "sm-r.txt").exists() and not smart_line("sm-r"),
              f"smart: a refresh still reading a playlist when it is deleted writes nothing ({back}, {(sets / 'sm-r.txt').exists()}, {bool(smart_line('sm-r'))})")
        said = page.evaluate("window.__toasts.map((t) => t.textContent).filter((t) => t.includes('“sm-r”') && !t.startsWith('Deleted “sm-r”'))")  # (the delete's own toast aside)
        kept = page.evaluate("import('./js/state.js').then((m) => m.app.texts.has('/sets/sm-r.txt'))")
        check(not said and not kept, f"smart: that refresh says nothing, and the deleted playlist's text is not kept ({said}, kept {kept})")
    finally:
        release_all()
    page.context.close()
    for p in ("/sets/sm-f.txt", "/sets/sm-x.txt", "/sets/sm-g.txt", *[f"/sets/{n}.txt" for n in races], a, b, c):
        delete_path(base, p)
    put_text(base + "/api/files/sets/.smart", smart0) if smart0 else delete_path(base, "/sets/.smart")
    if tags0 is None:
        delete_path(base, "/sets/.tags")
    else:
        put_text(base + "/api/files/sets/.tags", tags0)


def tag_lines(overlay: Path) -> dict[str, str]:
    """/sets/.tags as the mock has it: path -> its fields."""
    f = overlay / "sets" / ".tags"
    if not f.exists():
        f = CARD / "sets" / ".tags"
    text = f.read_text() if f.exists() else ""
    return {l.split("\t", 1)[0]: l.split("\t", 1)[1] for l in text.split("\n") if "\t" in l}


def wait_tags(overlay: Path, ok, timeout_s: float = 15) -> dict[str, str]:
    deadline = time.time() + timeout_s
    t = tag_lines(overlay)
    while time.time() < deadline and not ok(t):
        time.sleep(0.1)
        t = tag_lines(overlay)
    return t


def tags_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """The user's tags (js/tags.js, /sets/.tags), in a fresh browser: no
    stars anywhere (tags only); Details' ♡ Favourite makes the built-in tag
    `favourite` (and, so it still plays more often, w=3 in the playlist
    playing), a tap again takes both off; a tag typed in, each a line of
    /sets/.tags; the tag's chip searches `tag:"smoke tag"` (1 GIF); the row
    shows ♥ and the tag; Now's line has the tag (Favourite is its heart);
    the ♥ Favourites chip searches tag:favourite; words it cannot read say
    why; two GIFs selected, More ▾ Tag… (Favourite offered) adds one to
    both (their rows show it), the toast's Undo takes it off again, ♥
    Favourite makes both favourites; tags kept for GIFs no longer on the
    card are noticed after a full search: Move their tags puts them on the
    GIF of the same name elsewhere, Forget them drops the rest; on a phone
    the heart is a 36 px target."""
    sets = overlay / "sets"
    before = tag_lines(overlay)
    orig = (CARD / "sets" / ".tags").read_text() if (CARD / "sets" / ".tags").exists() else None
    g = [p for p in card_gifs() if p.startswith("/gifs/Consoles/SNES_") and "Metroid" not in p and p not in before][:2]
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#library")
    lib_row(page, g[0])
    page.wait_for_selector("#lib-d-fav", timeout=60000)
    check(page.locator("#lib-d-stars, .star, #lib-star-chip").count() == 0 and "".join(page.inner_text("#lib-d-fav").split()) == "♡Favourite",
          "tags: no stars in Details or the Library, a ♡ Favourite instead")
    st = get_json(base + "/api/status")
    playing = setvalue_of(st["manifest"])
    page.click("#lib-d-fav")
    t = wait_tags(overlay, lambda t: t.get(g[0]) == "t=favourite")
    r = wait_overrides(base, playing, 1)
    check(t.get(g[0]) == "t=favourite" and page.get_attribute("#lib-d-fav", "aria-pressed") == "true"
          and {"path": g[0], "w": 3} in r["overrides"],
          f"tags: ♡ Favourite -> /sets/.tags has '{g[0]}\\tt=favourite', w=3 in the playlist playing ({t.get(g[0])!r})")
    page.click("#lib-d-fav")
    t = wait_tags(overlay, lambda t: g[0] not in t)
    deadline = time.time() + 10
    while time.time() < deadline and any(o["path"] == g[0] for o in get_json(base + "/api/overrides?set=" + urllib.parse.quote(playing))["overrides"]):
        time.sleep(0.1)
    check(g[0] not in t and not any(o["path"] == g[0] for o in get_json(base + "/api/overrides?set=" + urllib.parse.quote(playing))["overrides"]),
          "tags: ♥ again takes the tag and the weight off (the line goes)")
    page.click("#lib-d-fav")
    page.fill("#lib-d-tag", "Smoke  Tag")
    page.press("#lib-d-tag", "Enter")
    t = wait_tags(overlay, lambda t: t.get(g[0]) == "t=favourite,smoke tag")
    check(t.get(g[0]) == "t=favourite,smoke tag" and page.locator("#lib-d-utags [data-tag='smoke tag']").count() == 1,
          f"tags: a tag typed in, kept lowercased and tidied ({t.get(g[0])!r})")
    page.click("#lib-d-utags [data-tag='smoke tag'] button.txt")
    wait_counted(page)
    check(page.input_value("#lib-search") == 'tag:"smoke tag"' and lib_count(page)[0] == 1,
          f"tags: its chip searches for it ({page.input_value('#lib-search')!r}, {page.inner_text('#lib-count')})")
    ut = page.locator(f"#lib-list .vrow[data-path={json.dumps(g[0])}] .ut").inner_text().replace("\n", " ")
    check("♥" in ut and "smoke tag" in ut and "favourite" not in ut and "★" not in ut,
          f"tags: the row shows ♥ and its tag ({ut!r})")
    # (The heart's weight reindexes the playlist playing, which can move the mock on: played once that is done.)
    deadline = time.time() + 15
    while time.time() < deadline and get_json(base + "/api/status").get("index_state") == "building":
        time.sleep(0.1)
    time.sleep(0.5)
    page.evaluate("p => import('./js/state.js').then(m => m.app.play(p))", g[0])
    goto_view(page, "now")
    page.wait_for_function("(t => t.includes('smoke tag') && !t.includes('favourite') && !t.includes('★'))(document.querySelector('#now-tags').textContent)", timeout=20000)
    page.wait_for_function("document.querySelector('#now-fav').textContent === '♥'", timeout=20000)
    check(True, f"now: the line has the tag, the heart is on ({page.inner_text('#now-tags')!r})")
    goto_view(page, "library")
    page.fill("#lib-search", "")
    page.wait_for_selector("#lib-fav-chip:not([hidden])", timeout=10000)
    page.click("#lib-fav-chip")
    wait_counted(page)
    favs = sum(1 for p, f in tag_lines(overlay).items()
               if re.search(r"(^|\t)t=([^\t]*,)?favourite(,|$)", f) and ((CARD / p.lstrip("/")).exists() or (overlay / p.lstrip("/")).exists()))
    check(page.input_value("#lib-search") == "tag:favourite" and lib_count(page)[0] == favs,
          f"tags: the ♥ Favourites chip searches tag:favourite ({page.inner_text('#lib-count')}, want {favs})")
    page.fill("#lib-search", "rating>=9")
    page.wait_for_function("document.querySelector('#lib-count').textContent.includes('1 to 5')", timeout=10000)
    check(True, f"tags: words it cannot read say why ({page.inner_text('#lib-count')!r})")
    page.fill("#lib-search", "")
    wait_counted(page)
    page.evaluate("ps => import('./js/state.js').then(m => ps.forEach((p) => m.app.selection.add(p)))", g)
    page.click("#lib-select")
    page.click("#lib-sel-more")
    page.click("#lib-bulk-tag")
    page.wait_for_selector("#bulk-tag", timeout=20000)
    chips = page.eval_on_selector_all("#bulk-tags .chip", "els => els.map(e => [e.dataset.tag, e.getAttribute('aria-pressed')])")
    check(chips == [["favourite", "mixed"], ["smoke tag", "mixed"]], f"tags: Tag… offers Favourite, shows a tag on some of them as such ({chips})")
    page.fill("#bulk-tag-new", "pair")
    page.click("#bulk-tag-ok")
    t = wait_tags(overlay, lambda t: all("pair" in t.get(p, "") for p in g))
    check(t.get(g[0]) == "t=favourite,pair,smoke tag" and t.get(g[1]) == "t=pair", f"tags: Tag… adds it to both, in one write ({t.get(g[0])!r}, {t.get(g[1])!r})")
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast')].some((e) => e.textContent.startsWith('Tagged 2 GIFs'))", timeout=10000)
    check(page.inner_text("#lib-selbar b") == "0" and page.is_visible("#lib-selbar"), "tags: Tag… done clears the selection, Select stays on")
    page.fill("#lib-search", "tag:pair")
    wait_counted(page)
    rows = page.eval_on_selector_all("#lib-list .vrow[data-path] .ut", "els => els.map((e) => e.textContent)")
    check(lib_count(page)[0] == 2 and len(rows) == 2 and all("pair" in r for r in rows), f"tags: both rows show it ({rows})")
    page.click("#toasts .toast:has-text('Tagged 2 GIFs') button")
    t = wait_tags(overlay, lambda t: all("pair" not in t.get(p, "") for p in g))
    check(t.get(g[0]) == "t=favourite,smoke tag" and g[1] not in t, f"tags: the toast's Undo puts them back ({t.get(g[0])!r}, {t.get(g[1])!r})")
    # (Picked again: Tag… cleared them.)
    page.click("#lib-sel-done")
    page.evaluate("ps => import('./js/state.js').then(m => ps.forEach((p) => m.app.selection.add(p)))", g)
    page.click("#lib-select")
    page.click("#lib-sel-more")
    page.click("#lib-bulk-fav")
    t = wait_tags(overlay, lambda t: all("favourite" in t.get(p, "") for p in g))
    check(t.get(g[0]) == "t=favourite,smoke tag" and t.get(g[1]) == "t=favourite", f"tags: ♥ Favourite makes both favourites ({t.get(g[0])!r}, {t.get(g[1])!r})")
    wait_until(lambda: page.inner_text("#lib-selbar b") == "0", 5)
    check(page.inner_text("#lib-selbar b") == "0", "tags: ♥ Favourite done clears the selection")
    page.click("#lib-sel-done")
    # Their weights in the playlist playing (it shuffles: the mock's default), and Undo puts back exactly what was.
    ws = lambda: {o["path"]: o.get("w") for o in get_json(base + "/api/overrides?set=" + urllib.parse.quote(playing))["overrides"] if o["path"] in g}
    wait_until(lambda: ws() == {g[0]: 3, g[1]: 3}, 10)
    check(ws() == {g[0]: 3, g[1]: 3}, f"tags: ♥ Favourite gives both w=3 in the playlist playing ({ws()})")
    page.click("#toasts .toast:has-text('are favourites') button")
    t = wait_tags(overlay, lambda t: "favourite" not in t.get(g[1], ""))
    wait_until(lambda: ws() == {g[0]: 3}, 10)
    check(g[1] not in t and t.get(g[0]) == "t=favourite,smoke tag" and ws() == {g[0]: 3},
          f"tags: its Undo puts back the tags and the weights exactly (the one already a favourite keeps its w=3: {ws()})")
    page.evaluate("ps => import('./js/tags.js').then((m) => m.setFav(ps, true))", g)
    t = wait_tags(overlay, lambda t: all("favourite" in t.get(p, "") for p in g))
    # In order (shuffle off) a weight changes nothing: the heart writes the tag alone, no overrides file, no reindex.
    shuffle0 = get_json(base + "/api/config")["shuffle"]
    put_json(base + "/api/config", {"shuffle": False})
    refresh_app(page)
    g2 = [p for p in card_gifs() if p.startswith("/gifs/Consoles/SNES_") and p not in g and p not in before][0]
    page.evaluate("p => import('./js/tags.js').then((m) => m.setFav([p], true))", g2)
    t = wait_tags(overlay, lambda t: "favourite" in t.get(g2, ""))
    page.wait_for_timeout(1000)
    check("favourite" in t.get(g2, "") and not any(o["path"] == g2 for o in get_json(base + "/api/overrides?set=" + urllib.parse.quote(playing))["overrides"]),
          "tags: with shuffle off, ♥ is the tag alone (no weight written)")
    page.evaluate("p => import('./js/tags.js').then((m) => m.setFav([p], false))", g2)
    wait_tags(overlay, lambda t: g2 not in t)
    put_json(base + "/api/config", {"shuffle": shuffle0})
    refresh_app(page)
    # The Library's own copy of those overrides, changed from a row's menu after the bulk ♥ wrote through
    # another: the weights stay (each save reads the file again and puts only its own change over it).
    lib_row(page, g[0])
    # (Hovered first, the row's … shows and Playwright waits for it to be still: a
    # forced click could land while the list redraws after a tag save.)
    row = page.locator(f"#lib-list .vrow:not([hidden])[data-path={json.dumps(g[0])}]")
    row.hover()
    row.locator(".more").click()
    page.click("#ov-less")
    wait_until(lambda: ws().get(g[0]) == 0.5, 10)
    check(ws() == {g[0]: 0.5, g[1]: 3}, f"tags: a row menu change after the bulk ♥ keeps the other's weight ({ws()})")
    row.hover()
    row.locator(".more").click()
    page.click("#ov-less")
    wait_until(lambda: g[0] not in ws(), 10)
    page.fill("#lib-search", "")
    no_leaks(page, "library tags")
    # Tags of GIFs not on the card (a card edited on a PC).
    name1 = g[1].rsplit("/", 1)[1]
    stray, gone = "/gifs/Other/" + name1, "/gifs/Consoles/SNES_Gone_Smoke_01.gif"
    page.evaluate("([a, b]) => import('./js/tags.js').then(async (m) => { const s = await m.tags(); await s.set(a, 5, ['moved']); await s.set(b, 3, []); })", [stray, gone])
    wait_tags(overlay, lambda t: stray in t and gone in t)
    page.fill("#lib-search", "rating>=1")
    page.wait_for_selector("#lib-gone:not([hidden])", timeout=60000)
    msg = page.inner_text("#lib-gone")
    check(msg.startswith("2 tagged GIFs are no longer on the card (1 found in another folder)."), f"tags: tags of GIFs gone are noticed ({msg!r})")
    page.click("#lib-gone-move")
    t = wait_tags(overlay, lambda t: stray not in t)
    check(t.get(g[1]) == "r=5\tt=favourite,moved" and gone in t, f"tags: Move their tags onto the GIF of that name, with its own ({t.get(g[1])!r})")
    page.fill("#lib-search", "rating>=2")
    page.wait_for_selector("#lib-gone:not([hidden])", timeout=60000)
    page.click("#lib-gone-forget")
    t = wait_tags(overlay, lambda t: gone not in t)
    try:
        page.wait_for_selector("#lib-gone", state="hidden", timeout=5000)
    except PlaywrightTimeoutError:
        pass
    check(gone not in t and page.is_hidden("#lib-gone"), f"tags: Forget them drops the rest ({page.inner_text('#lib-gone') if page.is_visible('#lib-gone') else ''!r})")
    page.context.close()
    phone = new_page(browser, "phone", errors)
    phone.goto(base + "/#library")
    lib_row(phone, g[0])
    phone.wait_for_selector("#lib-d-fav", timeout=60000)
    box = phone.eval_on_selector("#lib-d-fav", "e => { const r = e.getBoundingClientRect(); return [r.width, r.height]; }")
    check(box[0] >= 44 and box[1] >= 44, f"phone: the heart is a 44 px target ({box})")
    phone.context.close()
    if orig is None:
        delete_path(base, "/sets/.tags")
    else:
        put_text(base + "/api/files/sets/.tags", orig)
    # (The weights the favourites wrote into the playlist playing go too.)
    ov = get_json(base + "/api/overrides?set=" + urllib.parse.quote(playing))["overrides"]
    left = [o for o in ov if o["path"] not in g]
    if len(left) != len(ov):
        meta = playlist_meta_path(playing)
        if left:
            put_text(base + "/api/files" + meta, "".join(render_meta_line(o["path"], o) + "\n" for o in left))
        else:
            delete_path(base, meta)


def tidy_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """A GIF deleted whose playlist can't be written then (the write
    refused): the GIF is gone and the app follows (its row goes), the toast
    says the playlists couldn't be updated and offers Retry, which updates
    them."""
    src = (CARD / card_gifs()[0].lstrip("/")).read_bytes()
    gif = "/gifs/Tidy_Smoke/MD_Tidy_Smoke_01.gif"
    put_bytes(base + "/api/files" + gif, src)
    put_text(base + "/api/sets/tidy-a", gif + "\n")
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#library/Tidy_Smoke")
    page.wait_for_selector(f"#lib-list .vrow[data-path={json.dumps(gif)}]", timeout=30000)
    expected.append("/api/sets/tidy-a")

    refuse = lambda r: r.fulfill(status=500, json={"error": "smoke: refused"}) if r.request.method == "PUT" else r.continue_()
    page.route("**/api/sets/tidy-a*", refuse)
    page.evaluate("p => { window.confirm = () => true; return import('./js/details.js').then((m) => m.removeGif(p, 'Tidy Smoke 01')); }", gif)
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast.bad')].some((e) => e.textContent.includes('Playlists couldn’t be updated'))", timeout=30000)
    page.evaluate("() => import('./js/tree.js').then((m) => document.querySelector('#lib-list')._tree.load())")
    # (A row shown: js/vlist.js keeps spare row elements, hidden, with what they last held.)
    page.wait_for_function(f"!document.querySelector('#lib-list .vrow:not([hidden])[data-path={json.dumps(gif)}]')", timeout=20000)
    check(not (overlay / gif.lstrip("/")).exists() and gif in (overlay / "sets" / "tidy-a.txt").read_text(),
          "tidy: the GIF deleted, its row gone, the playlist not written: said, with Retry")
    page.unroute("**/api/sets/tidy-a*", refuse)
    page.click("#toasts .toast.bad:has-text('Playlists couldn’t be updated') button")
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast.ok')].some((e) => e.textContent === 'Playlists updated')", timeout=30000)
    check(gif not in (overlay / "sets" / "tidy-a.txt").read_text(), "tidy: Retry updates the playlist")
    expected.remove("/api/sets/tidy-a")
    page.context.close()
    delete_path(base, "/sets/tidy-a.txt")


def stop_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """A bulk move shows its progress ("Moving 1 of 4 GIFs…", a bar, Stop);
    another batch begun meanwhile is refused; Stop lets the GIF under way
    finish and leaves the ones not reached selected, the toast saying so.
    On a phone the bar still says how many selected GIFs aren't shown."""
    src = (CARD / card_gifs()[0].lstrip("/")).read_bytes()
    gs = [f"/gifs/Stop_Smoke/MD_Stop_Smoke_{i:02d}.gif" for i in range(1, 5)]
    for p in gs:
        put_bytes(base + "/api/files" + p, src)
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#library/Stop_Smoke")
    page.wait_for_selector(f"#lib-list .vrow[data-path={json.dumps(gs[0])}]", timeout=30000)
    page.evaluate("ps => import('./js/state.js').then((m) => ps.forEach((p) => m.app.selection.add(p)))", gs)
    page.click("#lib-select")
    page.route("**/api/files/move", lambda r: (time.sleep(1.2), r.continue_()))
    page.evaluate("() => { window.prompt = () => 'Stop_Dest'; }")
    page.click("#lib-sel-more")
    page.click("#lib-bulk-move")
    page.select_option("#bm-folder", "\n")
    page.click("#bm-ok")
    page.wait_for_selector("#bulk-prog", timeout=20000)
    t = page.inner_text("#bulk-prog")
    check(t.startswith("Moving 1 of 4 GIFs") and page.is_visible("#bulk-stop"), f"stop: the progress line ({t!r})")
    refused = page.evaluate("() => import('./js/details.js').then((m) => m.busy())")
    check(refused is True, "stop: a second batch while one runs is refused")
    page.wait_for_function("document.querySelector('#bulk-prog')?.textContent.startsWith('Moving 2 of 4')", timeout=20000)
    page.click("#bulk-stop")
    page.wait_for_selector("#bulk-prog", state="detached", timeout=30000)
    t = last_toast(page, "ok")
    left = page.evaluate("() => import('./js/state.js').then((m) => [...m.app.selection])")
    m = re.match(r"Stopped: moved (\d) of 4\. The rest are still selected", t)
    check(bool(m) and 1 <= int(m.group(1)) < 4 and sorted(left) == gs[int(m.group(1)):],
          f"stop: Stop ends it after the GIF under way, the rest still selected ('{t}', {len(left)} left)")
    page.unroute("**/api/files/move")
    page.context.close()
    # A phone: the bar's "not shown" stays.
    phone = new_page(browser, "phone", errors)
    phone.goto(base + "/#library/Stop_Smoke")
    phone.wait_for_selector("#lib-list .vdir", timeout=30000)
    phone.evaluate("ps => import('./js/state.js').then((m) => ps.forEach((p) => m.app.selection.add(p)))", ["/gifs/Consoles/" + p.rsplit("/", 1)[1] for p in gs[:1]] + gs[-1:])
    phone.click("#lib-select")
    phone.fill("#lib-search", "no such smoke gif")
    phone.wait_for_timeout(800)
    phone.wait_for_selector("#lib-sel-off", state="visible", timeout=10000)
    check("not shown" in phone.inner_text("#lib-sel-off"), f"stop: on a phone the bar says how many aren't shown ('{phone.inner_text('#lib-sel-off')}')")
    phone.context.close()
    for p in gs:
        for d in ("/gifs/Stop_Smoke/", "/gifs/Stop_Dest/"):
            q = d + p.rsplit("/", 1)[1]
            if (overlay / q.lstrip("/")).exists():
                delete_path(base, q)


def pill_checks(browser, base: str, errors: list[str]) -> None:
    """The header's status pill: off Now it names what plays (a dot that
    says live), Paused, Panel not reachable (and back); on Now, playing, it
    is hidden. A playlist's ▶ plays it; Now's Playing from switches back."""
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#library")
    page.wait_for_selector("#pill .dot.ok", timeout=30000)
    t = page.inner_text("#pill")
    check(t and t != "Nothing playing" and "/" not in t and ".gif" not in t, f"pill: off Now, what plays, by title ({t!r})")
    refresh = "() => import('./js/state.js').then((m) => m.app.refreshStatus()).catch(() => {})"
    post_json(base + "/api/pause", {})
    try:
        page.evaluate(refresh)
        page.wait_for_function("document.querySelector('#pill').textContent === 'Paused'", timeout=10000)
        check(True, "pill: Paused")
    finally:
        post_json(base + "/api/pause", {})
    expected.append("/api/")
    page.route("**/api/**", lambda r: r.abort())
    page.evaluate(refresh)
    page.wait_for_function("document.querySelector('#pill').textContent === 'Panel not reachable' && !!document.querySelector('#pill .dot.bad')", timeout=10000)
    check(True, "pill: Panel not reachable, a red dot")
    page.unroute("**/api/**")
    page.evaluate(refresh)
    page.wait_for_selector("#pill .dot.ok", timeout=15000)
    expected.remove("/api/")
    check(page.inner_text("#pill") not in ("Panel not reachable", "Paused"), "pill: back once the panel answers")
    goto_view(page, "now")
    page.wait_for_timeout(1000)
    check(page.is_hidden("#pill") and page.is_hidden("#now-conn"), "pill: on Now, playing, no pill (Now says it), and no second dot")
    # ▶ on a playlist, then Playing from back to All files.
    goto_view(page, "sets")
    page.click("#sets-list [data-path='/filelist.xmas'] .play")
    c = wait_config(base, lambda c: c["set"] == "filelist.xmas")
    check(c["set"] == "filelist.xmas", "playlists: ▶ plays it")
    goto_view(page, "now")
    page.wait_for_function("document.querySelector('#now-from').textContent.startsWith('Christmas')", timeout=20000)
    page.click("#now-from")
    page.click("#now-from-menu [data-path='/filelist.txt']")
    c = wait_config(base, lambda c: c["set"] == "")
    page.wait_for_function("document.querySelector('#now-from').textContent.startsWith('All GIFs')", timeout=20000)
    check(c["set"] == "", "now: Playing from switches back to All files")
    page.context.close()


def fav_more_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Favourites that stick: un-hearted while another playlist plays, its
    weight goes from every playlist and it is not adopted back when the
    first plays again; with shuffle off Now's heart turns off and stays
    off; a weight from before is adopted into the tag once, and an
    un-heart then sticks; the 1,024-override cap refuses, changing
    nothing; an overrides save that fails keeps its change (for that
    playlist only) and Retry writes it; the pill's poll is the slim
    status."""
    gs = [p for p in card_gifs() if p.startswith("/gifs/Consoles/SNES_")][-6:]
    x, y, z = gs[0], gs[1], gs[2]
    tagsx = lambda p: "favourite" in tag_lines(overlay).get(p, "")
    wts = lambda setv, p: [o.get("w") for o in get_json(base + "/api/overrides?set=" + urllib.parse.quote(setv))["overrides"] if o["path"] == p]
    cfg0 = get_json(base + "/api/config")
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#library")
    lib_row(page, x)
    page.click("#lib-d-fav")
    wait_until(lambda: tagsx(x) and wts("", x) == [3], 15)
    check(tagsx(x) and wts("", x) == [3], "fav: ♥ while All GIFs plays: the tag, and w=3 there")
    # Un-hearted while Christmas plays: the weight goes from All GIFs too.
    put_json(base + "/api/config", {"set": "filelist.xmas"})
    refresh_app(page)
    lib_row(page, x)
    page.wait_for_selector(f"#lib-d-fav[data-path={json.dumps(x)}][aria-pressed=true]", timeout=20000)
    page.click("#lib-d-fav")
    wait_until(lambda: not tagsx(x) and not wts("", x), 15)
    check(not tagsx(x) and not wts("", x), "fav: un-hearted while another playlist plays: the tag and All GIFs' weight both go")
    put_json(base + "/api/config", {"set": ""})
    page.reload()
    goto_view(page, "library")
    page.wait_for_timeout(2500)
    check(not tagsx(x), "fav: All GIFs playing again, it is not adopted back")
    # Shuffle off: Now's heart turns off, and stays off.
    put_json(base + "/api/config", {"shuffle": False})
    post_json(base + "/api/play", {"path": y})
    post_json(base + "/api/pause", {})
    try:
        refresh_app(page)
        goto_view(page, "now")
        page.wait_for_function(f"document.querySelector('#now-path').textContent === {json.dumps(y)}", timeout=15000)
        page.click("#now-fav")
        page.wait_for_function("document.querySelector('#now-fav').textContent === '♥'", timeout=10000)
        wait_until(lambda: tagsx(y), 10)
        page.click("#now-fav")
        page.wait_for_function("document.querySelector('#now-fav').textContent === '♡'", timeout=10000)
        page.wait_for_timeout(4000)
        check(page.inner_text("#now-fav") == "♡" and not tagsx(y), "fav: shuffle off: Now's heart turns off and stays off")
    finally:
        post_json(base + "/api/pause", {})
        put_json(base + "/api/config", {"shuffle": cfg0["shuffle"]})
    # A weight from before: adopted once (a fresh browser), un-hearted, not adopted again.
    meta = overlay / "filelist.meta"
    old = meta.read_text() if meta.exists() else ""
    put_text(base + "/api/files/filelist.meta", old + render_meta_line(z, {"w": 3}) + "\n")
    page.context.close()
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#library")
    wait_until(lambda: tagsx(z), 20)
    check(tagsx(z), "fav: a weight from before is adopted into the tag")
    lib_row(page, z)
    page.wait_for_selector(f"#lib-d-fav[data-path={json.dumps(z)}][aria-pressed=true]", timeout=20000)
    page.click("#lib-d-fav")
    wait_until(lambda: not tagsx(z) and not wts("", z), 15)
    page.reload()
    goto_view(page, "library")
    page.wait_for_timeout(2500)
    check(not tagsx(z) and not wts("", z), "fav: un-hearted after adoption, it stays off (weight gone, not adopted again)")
    # The cap: a playlist already giving 1,024 GIFs settings of their own refuses one more.
    put_text(base + "/api/sets/cap-a", x + "\n")
    put_text(base + "/api/files/sets/cap-a.meta", "".join(render_meta_line(f"/gifs/Cap/MD_Cap_{i:04d}.gif", {"w": 0.5}) + "\n" for i in range(1024)))
    put_json(base + "/api/config", {"set": "cap-a", "shuffle": True})
    try:
        refresh_app(page)
        page.evaluate("p => import('./js/tags.js').then((m) => m.setFav([p], true))", x)
        page.wait_for_function("[...document.querySelectorAll('#toasts .toast.bad')].some((e) => e.textContent.includes('at most 1,024'))", timeout=15000)
        page.wait_for_timeout(1000)
        check(not tagsx(x) and not wts("cap-a", x), "fav: past 1,024 overrides the heart is refused, nothing changed")
    finally:
        put_json(base + "/api/config", {"set": "", "shuffle": cfg0["shuffle"]})
        refresh_app(page)
    delete_path(base, "/sets/cap-a.meta")
    delete_path(base, "/sets/cap-a.txt")
    # A failed overrides save: kept (for its playlist only), said, and Retry writes it.
    put_text(base + "/api/sets/merge-a", x + "\n")
    put_text(base + "/api/sets/merge-b", y + "\n")
    expected.append("/api/files/sets/merge-a.meta")
    page.route("**/api/files/sets/merge-a.meta", lambda r: r.fulfill(status=500, json={"error": "smoke: refused"}) if r.request.method == "PUT" else r.continue_())
    got = page.evaluate("""async (p) => { const { Overrides } = await import('./js/overrides.js'); const o = await new Overrides().load('/sets/merge-a.txt');
        window.__ov = o; await o.set(p, { w: 0.5 }); const a = o.mine('/sets/merge-a.txt').length; await o.load('/sets/merge-b.txt');
        return [a, o.get(p) ? 'leaked' : 'clean']; }""", x)
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast.bad')].some((e) => e.textContent.includes('kept for the next save'))", timeout=10000)
    check(got == [1, "clean"] and not (overlay / "sets" / "merge-a.meta").exists(),
          f"overrides: a failed save keeps its change for its playlist only, and says so ({got})")
    page.unroute("**/api/files/sets/merge-a.meta")
    expected.remove("/api/files/sets/merge-a.meta")
    page.evaluate("() => window.__ov.save()")
    wait_until(lambda: (overlay / "sets" / "merge-a.meta").exists(), 10)
    check((overlay / "sets" / "merge-a.meta").exists() and x in (overlay / "sets" / "merge-a.meta").read_text(), "overrides: Retry writes the kept change")
    for f in ("merge-a.meta", "merge-a.txt", "merge-b.txt"):
        delete_path(base, "/sets/" + f)
    # The pill's poll off Now: the slim status.
    asked: list[str] = []
    page.on("request", lambda r: "/api/status" in r.url and asked.append(r.url))
    goto_view(page, "library")
    page.evaluate("() => import('./js/state.js').then((m) => m.app.soon('pill'))")
    page.wait_for_timeout(1500)
    check(any(u.endswith("/api/status?now=1") for u in asked), f"pill: its poll is the slim status ({asked[-2:]})")
    page.context.close()


def relink_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Many GIFs moved, renamed and deleted at once (Select › More ▾:
    js/details.js's bulk dialogs, js/refs.js), in a fresh browser: three
    GIFs in two folders, in a playlist with a favourite, a tag and a Smooth
    motion line, moved into a new folder: the files there, the folder left
    empty gone, the playlist, the favourite, the tag and the Smooth motion
    line all naming the new paths; renamed to one title where one GIF has
    it already: numbered on from it, none alike; a move that fails halfway
    (the mock's 404): a toast naming the GIF, the ones moved before it
    rewritten, nothing named that is not on the card; deleted: gone, and
    out of the playlist and the tags."""
    sets = overlay / "sets"
    src = (CARD / card_gifs()[0].lstrip("/")).read_bytes()
    g = ["/gifs/Consoles/MD_Relink_Smoke_01.gif", "/gifs/Consoles/MD_Relink_Smoke_02.gif", "/gifs/Relink_Src/MD_Relink_Smoke_03.gif"]
    for p in g:
        put_bytes(base + "/api/files" + p, src)
    put_text(base + "/api/sets/rl-a", "\n".join(g) + "\n")
    put_text(base + "/api/files/sets/rl-a.meta", render_meta_line(g[1], {"w": 3}) + "\n")
    smooth0 = (sets / ".smooth").read_text() if (sets / ".smooth").exists() else None
    put_text(base + "/api/files/sets/.smooth", (smooth0 or "") + g[2] + "\n")
    tags0 = tag_lines(overlay)
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#library")
    page.wait_for_selector("#lib-select", timeout=20000)
    page.wait_for_function("document.querySelector('#lib-selbar b')?.textContent !== ''", timeout=20000)
    page.evaluate("([p, r, t]) => import('./js/tags.js').then(async (m) => (await m.tags()).set(p, r, t))", [g[0], 3, ["relink"]])
    wait_tags(overlay, lambda t: g[0] in t)

    def select(paths):
        page.evaluate("ps => import('./js/state.js').then(m => { m.app.selection.clear(); ps.forEach((p) => m.app.selection.add(p)); })", paths)
        if not page.is_visible("#lib-selbar"):
            page.click("#lib-select")
        page.wait_for_function(f"document.querySelector('#lib-selbar b').textContent === '{len(paths)}'", timeout=10000)

    def bulk(item):
        page.click("#lib-sel-more")
        page.click(item)

    def toast_has(prefix):
        try:
            page.wait_for_function("p => [...document.querySelectorAll('#toasts .toast')].some((e) => e.textContent.startsWith(p))", arg=prefix, timeout=60000)
        except PlaywrightTimeoutError:
            print("  ..   toasts: " + repr(page.eval_on_selector_all("#toasts .toast", "els => els.map((e) => e.textContent)")))
            raise
        return page.eval_on_selector_all("#toasts .toast", "(els, p) => els.map((e) => e.textContent).filter((x) => x.startsWith(p)).at(-1)", prefix)

    select(g)
    page.evaluate("() => { window.prompt = () => 'Relink Smoke'; }")
    bulk("#lib-bulk-move")
    page.wait_for_selector("#bm-folder", timeout=20000)
    page.select_option("#bm-folder", "\n")
    page.click("#bm-ok")
    t = toast_has("Moved 3 GIFs")
    moved = [f"/gifs/Relink Smoke/{p.rsplit('/', 1)[1]}" for p in g]
    meta = (sets / "rl-a.meta").read_text() if (sets / "rl-a.meta").exists() else ""
    check(all((overlay / p.lstrip("/")).exists() for p in moved) and not any((overlay / p.lstrip("/")).exists() for p in g),
          f"relink: Move to folder… puts the three in the new folder ('{t}')")
    check(not (overlay / "gifs" / "Relink_Src").exists(), "relink: the folder left empty goes")
    sm = (sets / ".smooth").read_text()
    tl = wait_tags(overlay, lambda t: moved[0] in t)
    check((sets / "rl-a.txt").read_text() == "\n".join(moved) + "\n" and meta == render_meta_line(moved[1], {"w": 3}) + "\n"
          and tl.get(moved[0]) == "r=3\tt=relink" and g[0] not in tl and moved[2] in sm and g[2] not in sm,
          f"relink: the playlist, its favourite, the tag and Smooth motion follow ({meta!r}, {tl.get(moved[0])!r})")
    # Renamed to one title, one GIF in the folder having it already.
    put_bytes(base + "/api/files/gifs/Relink%20Smoke/MD_Relink_Same_01.gif", src)
    select(moved)
    bulk("#lib-bulk-rename")
    page.wait_for_selector("#br-title", timeout=20000)
    page.fill("#br-title", "Relink Same")
    page.wait_for_function("document.querySelectorAll('#br-list .br-row').length === 3 && !document.querySelector('#br-ok').disabled", timeout=20000)
    rows = page.eval_on_selector_all("#br-list .br-row", "els => els.map((e) => e.textContent)")
    page.click("#br-ok")
    toast_has("Renamed 3 GIFs")
    same = [f"/gifs/Relink Smoke/MD_Relink_Same_{i:02d}.gif" for i in (2, 3, 4)]
    check(all((overlay / p.lstrip("/")).exists() for p in same) and (sets / "rl-a.txt").read_text() == "\n".join(same) + "\n",
          f"relink: Rename… to a title one GIF has numbers on from it, none alike ({rows})")
    # A move that fails halfway.
    expected.append("/api/files/move")
    get_json(base + "/mock/fail-move?after=1")
    select(same)
    bulk("#lib-bulk-move")
    page.wait_for_selector("#bm-folder", timeout=20000)
    page.select_option("#bm-folder", "Consoles")
    page.click("#bm-ok")
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast.bad')].some((e) => e.textContent.startsWith('Moved 1 of 3'))", timeout=60000)
    bad = page.eval_on_selector_all("#toasts .toast.bad", "els => els.map((e) => e.textContent).filter((x) => x.startsWith('Moved 1 of 3')).at(-1)")
    get_json(base + "/mock/fail-move?after=-1")
    expected.remove("/api/files/move")
    lines = (sets / "rl-a.txt").read_text().split("\n")[:-1]
    check("Relink Same 03" in bad and lines[0] == "/gifs/Consoles/MD_Relink_Same_02.gif"
          and all((overlay / p.lstrip("/")).exists() for p in lines),
          f"relink: a move failing halfway names the GIF, the ones moved are rewritten, nothing dangles ('{bad}', {lines})")
    select(lines)
    bulk("#lib-bulk-del")
    toast_has("Deleted 3 GIFs")
    tl = wait_tags(overlay, lambda t: not any("Relink" in p for p in t))
    check(not any((overlay / p.lstrip("/")).exists() for p in lines) and (sets / "rl-a.txt").read_text().strip() == ""
          and not any("Relink" in p for p in tl),
          f"relink: Delete… takes them off the card, out of the playlist and the tags ({[p for p in lines if (overlay / p.lstrip('/')).exists()]}, {(sets / 'rl-a.txt').read_text()!r}, {[p for p in tl if 'Relink' in p]})")
    no_leaks(page, "library bulk")
    page.context.close()
    for p in ("/sets/rl-a.txt", "/gifs/Relink Smoke/MD_Relink_Same_01.gif"):
        delete_path(base, p)
    if smooth0 is None:
        delete_path(base, "/sets/.smooth")
    else:
        put_text(base + "/api/files/sets/.smooth", smooth0)
    check(tag_lines(overlay) == tags0, "relink: the tags as they were")


def gif_frames_rgb(data: bytes) -> list[bytes]:
    """A GIF's frames as the panel shows them, 128 x 32 RGB, by Pillow."""
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    out = []
    for k in range(getattr(im, "n_frames", 1)):
        im.seek(k)
        out.append(im.convert("RGB").tobytes())
    return out


def gif_block(data: bytes) -> tuple[bytes, str] | None:
    """A GIF's `OPENDMD1PSI` application extension taken out: (the GIF
    without it, its text), or None. Walked here on its own, not by the app's
    code."""
    i = 13 + (3 << ((data[10] & 7) + 1) if data[10] & 0x80 else 0)
    while i < len(data) and data[i] != 0x3B:
        start = i
        if data[i] == 0x21:
            j = i + 2
        elif data[i] == 0x2C:
            j = i + 10 + (3 << ((data[i + 9] & 7) + 1) if data[i + 9] & 0x80 else 0) + 1
        else:
            return None
        text = b""
        while data[j]:
            text += data[j + 1:j + 1 + data[j]]
            j += data[j] + 1
        j += 1
        if data[start] == 0x21 and data[start + 1] == 0xFF and data[start + 2:start + 14] == b"\x0bOPENDMD1PSI":
            return data[:start] + data[j:], text[11:].decode()
        i = j
    return None


def gif_fx_cues(page: Page, frames: list[bytes], size: str = "laptop") -> None:
    """Cues in the editor (docs/guide/gif-formulas.md "Cues"): a frame held
    in the strip offers Add to a cue, which asks the cue's name (hit to
    start with) and writes `cue hit = 3`; the row is always the frame on
    screen's (stepped on from 3 to 4, it is 4's); a typed name (`a`
    refused); the strip says
    which frames are in a cue; a tap puts another frame in and takes it out
    again (the line's comment kept); the preview honours the cue in step:
    held on frame 3 since(hit) is 0 (black), on frame 4 it is frame 3's
    time up (blue); the hint knows the cue's name."""
    blue = """() => { const c = document.querySelector('#psi-ed-panel'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let b = 0; for (let i = 2; i < d.length; i += 4) b = Math.max(b, d[i]); return b; }"""
    page.fill("#psi-src", "-- cues\ngray(0)\n")
    page.wait_for_timeout(300)
    page.locator("#psi-frames button").nth(3).click()
    page.wait_for_selector("#psi-cues:not([hidden]) #psi-cue-new", timeout=5000)
    first = page.inner_text("#psi-cues")
    page.click("#psi-cue-new")
    page.wait_for_selector("#psi-cue-name", timeout=5000)
    asked = page.input_value("#psi-cue-name")
    page.press("#psi-cue-name", "Enter")
    page.wait_for_timeout(300)
    made = page.input_value("#psi-src")
    mark = page.inner_text("#psi-frames button[data-k='3'] span")
    check(re.sub(r"\s+", " ", first).strip() == "Frame 3: Add to a cue" and asked == "hit" and made == "cue hit = 3\n-- cues\ngray(0)\n" and mark == "3 hit" and page.locator("#psi-cues [data-cue=hit][aria-pressed=true]").count() == 1,
          f"gif fx cues ({size}): frame 3 held, Add to a cue asks its name (hit) and writes `cue hit = 3`; the strip marks it ({first!r}, {made!r}, {mark!r})")
    page.fill("#psi-src", made.replace("gray(0)", "rgb(0, 0, min(since(hit)*5, 1))").replace("= 3", "= 3  -- the hammer"))
    page.wait_for_timeout(400)
    page.locator("#psi-frames button").nth(3).click()
    page.wait_for_timeout(400)
    at3 = page.evaluate(blue)
    page.locator("#psi-frames button").nth(4).click()
    page.wait_for_timeout(400)
    at4 = page.evaluate(blue)
    d3 = gif_delays((REPO / "art" / "Blacksmith.gif").read_bytes())[3]
    want = round(min(1, (max(20, d3 * 10) if d3 else 100) / 200) * 255)
    check(at3 <= 12 and abs(at4 - want) <= 24, f"gif fx cues ({size}): in step: held on frame 3 since(hit) is 0 (blue {at3}), on frame 4 frame 3's time, five times over (blue {at4}, ~{want})")
    page.locator("#psi-frames button").nth(6).click()
    page.wait_for_selector("#psi-cues [data-cue=hit][aria-pressed=false]", timeout=5000)
    shot(page, "gif-fx-cues", size)
    page.click("#psi-cues [data-cue=hit]")
    page.wait_for_timeout(300)
    two = page.input_value("#psi-src")
    page.click("#psi-cues [data-cue=hit]")
    page.wait_for_timeout(300)
    one = page.input_value("#psi-src")
    check("cue hit = 3, 6  -- the hammer\n" in two and "cue hit = 3  -- the hammer\n" in one and page.locator("#psi-frames button.cue").count() == 1,
          f"gif fx cues ({size}): a tap puts frame 6 in and takes it out, the comment kept ({two.splitlines()[1]!r}, {one.splitlines()[1]!r})")
    # Held on 3, then stepped on to frame 4: the row is frame 4's (the one on screen), never 3's.
    page.locator("#psi-frames button").nth(3).click()
    page.wait_for_selector("#psi-cues [data-cue=hit][aria-pressed=true]", timeout=5000)
    for _ in range(40):
        if "frame 4 " in page.inner_text("#psi-t-now"):
            break
        page.click("#psi-t-on")
        page.wait_for_timeout(60)
    page.wait_for_timeout(200)
    row4 = re.sub(r"\s+", " ", page.inner_text("#psi-cues")).strip()
    # New cue, a name typed: `a` is refused (a control's letter), `glow` taken.
    page.click("#psi-cue-new")
    page.fill("#psi-cue-name", "a")
    refused = page.is_disabled("#psi-cue-add")
    page.fill("#psi-cue-name", "glow")
    page.click("#psi-cue-add")
    page.wait_for_timeout(300)
    glow = page.input_value("#psi-src")
    check(row4.startswith("Frame 4: Add to hit") and "✓" not in row4 and refused and "\ncue glow = 4\n" in glow and "cue hit = 3  -- the hammer\n" in glow,
          f"gif fx cues ({size}): stepped on from 3 to 4, the row is frame 4's ({row4!r}); New cue takes a typed name (a refused: {refused}), `cue glow = 4`")
    page.fill("#psi-src", one)
    page.wait_for_timeout(300)
    if size == "laptop":
        page.click("#psi-src")
        page.keyboard.press("Control+End")
        page.keyboard.type("\nhi")
        page.wait_for_selector("#psi-ac [role=option]", timeout=5000)
        hint = page.inner_text("#psi-ac")
        check("hit" in hint and "cue" in hint, f"gif fx cues: the hint knows the cue ({hint[:120]!r})")
        page.keyboard.press("Escape")
    # The rig's Formula (opendmd-core/tests/gif-formula/Blacksmith-cues.psi): held just after the blow, its sparks.
    # (Without its name line: a name typed in the text becomes the draft's, and the laptop's Save below is the starter's.)
    page.fill("#psi-src", re.sub(r'^name .*\n', '', (REPO / "opendmd-core/tests/gif-formula/Blacksmith-cues.psi").read_text()))
    page.wait_for_timeout(400)
    page.locator("#psi-frames button").nth(1).click()
    page.wait_for_selector("#psi-cues [data-cue=strike]", timeout=5000)
    page.wait_for_timeout(300)
    shot(page, "gif-fx-cues-forge", size)


def gif_fx_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """A GIF's own Formula (docs/guide/gif-formulas.md, js/gifpsi.js), in a
    fresh browser, over two of OpenDMD's own GIFs (art/) put in a folder of
    their own: Add a Formula… offers Write a new one and the see-through
    Formulas only; the editor opens on the GIF with the starter (comments,
    its loop the GIF's length) and a strip of its frames, nothing written
    until Save, which writes the text and its compiled form; the ƒ mark in
    the Library, the playlist editor and the On a GIF group; the Library's
    preview draws it in step with the GIF: what is under it is the GIF's
    frame on screen (Pillow's), what is drawn is a fresh pkg-psi's over it,
    and `gif.frame` is that frame; Now draws it too when the panel says so;
    Edit its Formula; Download GIF with its Formula: the GIF itself with the
    text in one OPENDMD1PSI block, nothing else changed; Add GIFs of that
    file: the GIF without the block, its Formula with it; Edit details
    (a rename) and Delete… carry it (the confirm says so); Remove its
    Formula; Put on a GIF… from a bundled Formula. Phone: the Details and
    the editor, no horizontal scroll."""
    folder = "/gifs/Fx_Smoke"
    g, g2 = f"{folder}/Blacksmith.gif", f"{folder}/Heron.gif"
    src_b, src_h = (REPO / "art" / "Blacksmith.gif").read_bytes(), (REPO / "art" / "Heron.gif").read_bytes()
    put_bytes(base + "/api/files" + g, src_b)
    put_bytes(base + "/api/files" + g2, src_h)
    frames = gif_frames_rgb(src_b)
    fx = lambda p: overlay / "formulas" / "gifs" / p[len("/gifs/"):-4]
    psi, psb = (lambda p: fx(p).with_suffix(".psi")), (lambda p: fx(p).with_suffix(".psb"))
    asked: list[str] = []
    page = new_page(browser, "laptop", errors)
    page.on("dialog", lambda d: asked.append(d.message))
    page.goto(base + "/#library")
    lib_row(page, g)
    page.click("#lib-d-more")
    items = page.eval_on_selector_all("#lib-d-menu button", "els => els.map((e) => e.textContent)")
    page.click("#lib-d-fx-add")
    page.wait_for_selector("#gfx-pick #gfx-new", timeout=20000)
    offered = page.eval_on_selector_all("#gfx-pick button.mi:not(#gfx-new)", "els => els.map((e) => e.textContent)")
    bundled = {(re.search(r'^\s*name\s+"([^"]*)"', f["src"], re.M) or [None, f["stem"]])[1]: f["src"]
               for f in json.loads((REPO / "opendmd-web" / "www" / "formulas.json").read_text())}
    over = [n for n in offered if n in bundled]
    check("Add a Formula…" in items and "Remove its Formula" not in items and "Download GIF" in items
          and offered and len(over) == len(offered) and "Clock" not in offered,
          f"gif fx: More has Add a Formula…; it offers Write a new one and see-through Formulas only ({offered})")
    page.click("#gfx-new")
    page.wait_for_selector("#psi-ed.gifmode #psi-src", timeout=20000)
    page.wait_for_function("document.querySelectorAll('#psi-frames button').length > 0", timeout=20000)
    start = page.input_value("#psi-src")
    total = sum(max(20, d * 10) if d else 100 for d in gif_delays(src_b))
    strip = page.locator("#psi-frames button").count()
    hidden = [s for s in ("#psi-ed-show", "#psi-ed-pl", "#psi-ed-look", "#psi-ed-submit", "#psi-ed-put") if page.locator(s).count() and page.is_visible(s)]
    check(start.startswith("-- This GIF's own Formula") and f"loop {total / 1000:g}\n" in start and strip == len(frames)
          and not hidden and page.is_visible("#psi-ed-gplay") and not psi(g).exists(),
          f"gif fx: Write a new one: the editor on the GIF, the starter (loop {total / 1000:g} s), {strip} frames in the strip, nothing written yet ({hidden})")
    under = page.inner_text("#psi-ed-under")
    page.locator("#psi-frames button").nth(5).click()
    page.wait_for_timeout(300)
    tnow = page.inner_text("#psi-t-now")
    check("in step with Blacksmith" in under and "frame 5 · loop" in tnow, f"gif fx: in step with the GIF; a frame in the strip holds it ({under!r}, {tnow!r})")
    shot(page, "gif-fx-editor", "laptop")
    gif_fx_cues(page, frames)
    # (The starter back, as Write a new one gave it.)
    page.fill("#psi-src", start)
    page.wait_for_timeout(400)
    page.click("#psi-save")
    wait_until(lambda: psb(g).exists() and psb(g).stat().st_size > 0, 15)
    compiled = page.evaluate("async (s) => { const m = await import('./js/gifpsi.js'); await m.psi(); return [...(await import('./js/psikit.js')).program(s)]; }", start)
    check(psi(g).read_text() == start and list(psb(g).read_bytes()) == compiled,
          "gif fx: Save writes its text and its compiled form beside it")
    # Edit: a Formula that shows gif.frame (blue: the frame, of 16).
    test = 'name "Smoke Fx"\nrgb(ur, ug, gif.frame/16)\n'
    page.fill("#psi-src", test)
    page.wait_for_timeout(400)
    page.click("#psi-save")
    wait_file(psi(g), lambda t: t == test)
    check(psi(g).read_text() == test, "gif fx: Save again writes the new text")
    # The Library: the mark, the line, the preview in step.
    lib_row(page, g)
    row = page.inner_text(f"#lib-list .vrow[data-path={json.dumps(g)}]")
    page.wait_for_function("!document.querySelector('#lib-d-fx').hidden && document.querySelector('#lib-d-fx').textContent.includes('Smoke Fx')", timeout=10000)
    check("ƒ" in row and page.locator(f"#lib-list .vrow[data-path={json.dumps(g2)}] .gfx").count() == 0,
          f"gif fx: the ƒ mark on its row only; Details: {page.inner_text('#lib-d-fx')!r}")

    def in_step(canvas: str, where: str) -> None:
        # (After the preview's crossfade from what it showed before.)
        page.wait_for_function(f"+document.querySelector('{canvas}').dataset.gfx > 60", timeout=20000)
        seen = set()
        for _ in range(6):
            got = page.evaluate("""async (sel) => {
                const c = document.querySelector(sel), x = c._gfx, G = await import('./js/gifpsi.js'), W = await import('./js/wasm.js');
                const [m, w] = await W.load('pkg-psi', 'smoke'), P = { ...m, mem: w.memory };
                P.compile(await G.read(c.preview.path));
                const mine = x.inp.slice();
                G.drawOver(P, mine, x.c);
                return { c: x.c, k: x.c.k, laps: x.c.laps, inp: [...x.inp], out: [...x.out], mine: [...mine] };
            }""", canvas)
            k = got["k"]
            seen.add(k)
            inp, out = bytes(got["inp"]), bytes(got["out"])
            off = sum(a != b for a, b in zip(inp, frames[k]))
            if off:
                print(f"  ..   under it: {[i for i, f in enumerate(frames) if f == inp]} of {len(frames)} frames, its clock {got['c']}")
            blue = {out[i] for i in range(2, len(out), 3)}
            check(off == 0 and out == bytes(got["mine"]) and out[0::3] == inp[0::3] and out[1::3] == inp[1::3]
                  and all(abs(b - round(k / 16 * 255)) <= 1 for b in blue),
                  f"gif fx: {where}: under it frame {k} (loop {got['laps']}) as Pillow decodes it ({off} bytes differ), "
                  f"drawn as a fresh pkg-psi draws it, gif.frame = {k} (blue {sorted(blue)})")
            page.wait_for_timeout(170)
        check(len(seen) >= 3, f"gif fx: {where}: the frames go by ({sorted(seen)})")

    in_step("#lib-panel", "Library preview")
    shot(page, "gif-fx-library", "laptop")
    # Now, when the panel draws it.
    post_json(base + "/api/play", {"path": g})
    wait_playing(base, g)
    st = get_json(base + "/api/status")
    goto_view(page, "now")
    page.wait_for_function(f"document.querySelector('#now-path')?.textContent === {json.dumps(g)}", timeout=20000)
    check(st["formula_look"]["source"] == "gif" and page.is_hidden("#now-fx"), f"gif fx: Now: the panel draws it ({st['formula_look']})")
    in_step("#now-panel", "Now")
    # Formulas: On a GIF.
    open_formulas(page)
    page.wait_for_selector(f"#psi-ongif [data-gif={json.dumps(g)}]", timeout=20000)
    tile = page.inner_text(f"#psi-ongif [data-gif={json.dumps(g)}]")
    check("Smoke Fx" in tile and "On “Blacksmith”" in tile, f"gif fx: Formulas › On a GIF lists it ({tile!r})")
    # Download GIF with its Formula: one file.
    lib_row(page, g)
    page.click("#lib-d-more")
    dl_label = page.inner_text("#lib-d-dl")
    with page.expect_download() as d:
        page.click("#lib-d-dl")
    got = Path(d.value.path()).read_bytes()
    back = gif_block(got)
    check(dl_label == "Download GIF with its Formula" and d.value.suggested_filename == "Blacksmith.gif"
          and back is not None and back[0] == src_b and back[1] == test and gif_frames_rgb(got) == frames,
          f"gif fx: {dl_label!r}: the GIF itself, its Formula in one block, the frames as they were ({len(got) - len(src_b)} B more)")
    # Add GIFs of that file: the GIF as it was, its Formula with it.
    add_dir = OUT / "gif-fx-add"
    shutil.rmtree(add_dir, ignore_errors=True)
    add_dir.mkdir(parents=True)
    (add_dir / "Blacksmith.gif").write_bytes(got)
    add_files(page, [add_dir / "Blacksmith.gif"])
    page.wait_for_function("(e => e && e.dataset.name)(document.querySelector('#dl .dl-item[data-i=\"0\"]'))", timeout=30000)
    row_fx = page.inner_text("#dl .dl-item[data-i='0']")
    ticked = page.is_checked("#dl .dl-item[data-i='0'] .dl-fx")
    shot(page, "gif-fx-add", "laptop")
    name = page.get_attribute("#dl .dl-item[data-i='0']", "data-name")
    page.click("#dl-ok")
    page.wait_for_function("document.querySelector('#lib-add-progress').textContent.startsWith('1 of 1 added')", timeout=60000)
    cp = f"{folder}/{name}"
    wait_until(lambda: psb(cp).exists() and psb(cp).stat().st_size > 0, 15)
    same = [ticked, re.search(r"Comes with a Formula:\s*Smoke Fx", row_fx) is not None, (overlay / cp.lstrip("/")).read_bytes() == src_b,
            psi(cp).read_text() == test, psb(cp).read_bytes() == psb(g).read_bytes()]
    check(all(same), f"gif fx: Add GIFs of it: offered with its Formula, {name} is the GIF without the block, its Formula beside it ({same})")
    # Edit details: renamed, its Formula goes with it.
    lib_row(page, cp)
    details_do(page, "#lib-d-edit")
    page.wait_for_selector("#dl .dl-item[data-i='0'][data-name]", timeout=20000)
    page.fill("#dl .dl-item[data-i='0'] .dl-title", "Fx Renamed")
    page.wait_for_function("(document.querySelector('#dl .dl-item[data-i=\"0\"]').dataset.name || '').includes('Fx_Renamed')", timeout=10000)
    to = f"{folder}/{page.get_attribute('#dl .dl-item[data-i=\"0\"]', 'data-name')}"
    page.click("#dl-ok")
    page.wait_for_function(f"(document.querySelector('#lib-cap').dataset.shown || '') === {json.dumps(to.rsplit('/', 1)[1])}", timeout=60000)
    page.wait_for_selector(f"#lib-list .vrow[data-path={json.dumps(to)}] .gfx", timeout=20000)
    check(not psi(cp).exists() and not psb(cp).exists() and psi(to).read_text() == test and psb(to).exists()
          and page.is_visible("#lib-d-fx"), f"gif fx: renamed to {to}: its Formula went with it, the mark too")
    # Formulas (mounted before the rename): On a GIF still lists it, at its new name.
    open_formulas(page)
    tsel = f"#psi-ongif [data-gif={json.dumps(to)}]"
    page.wait_for_selector(tsel, timeout=20000)
    page.locator(tsel).scroll_into_view_if_needed()
    page.wait_for_function(f"(document.querySelector({json.dumps(tsel)}) || {{}}).textContent?.includes('Smoke Fx')", timeout=20000)
    page.wait_for_timeout(500)
    check(page.locator(tsel).count() == 1 and page.locator(f"#psi-ongif [data-gif={json.dumps(cp)}]").count() == 0,
          f"gif fx: renamed, its On a GIF tile is still there, at {to}")
    # Renamed while the panel was busy with its Formula ("left"): the app moves it itself.
    get_json(base + "/mock/formula-busy?n=1")
    lib_row(page, to)
    details_do(page, "#lib-d-edit")
    page.wait_for_selector("#dl .dl-item[data-i='0'][data-name]", timeout=20000)
    page.fill("#dl .dl-item[data-i='0'] .dl-title", "Fx Left")
    page.wait_for_function("(document.querySelector('#dl .dl-item[data-i=\"0\"]').dataset.name || '').includes('Fx_Left')", timeout=10000)
    to2 = f"{folder}/{page.get_attribute('#dl .dl-item[data-i=\"0\"]', 'data-name')}"
    page.click("#dl-ok")
    page.wait_for_selector(f"#lib-list .vrow[data-path={json.dumps(to2)}] .gfx", timeout=20000)
    wait_until(lambda: psb(to2).exists() and psb(to2).stat().st_size > 0 and not psi(to).exists(), 15)
    check(psi(to2).exists() and psi(to2).read_text() == test and not psi(to).exists() and not psb(to).exists(),
          f"gif fx: renamed while the panel was busy with its Formula: the app moved it to {to2}")
    to = to2
    # Delete…: it goes too, and the question says so.
    expected.append(to)
    wait_thumbs_idle(page)
    details_do(page, "#lib-d-del")
    page.wait_for_function("document.querySelector('#lib-d-body').hidden", timeout=60000)
    check(not (overlay / to.lstrip("/")).exists() and not psi(to).exists() and not psb(to).exists()
          and any("Its Formula goes with it." in a for a in asked), f"gif fx: Delete… takes its Formula too, and says so ({asked[-1:]})")
    expected.remove(to)
    # The playlist editor's row, then Put on a GIF… (the picker is the playlist playing's).
    set0 = get_json(base + "/api/config").get("set", "")
    put_text(base + "/api/sets/fxs", f"{g}\n{g2}\n")
    goto_view(page, "sets")
    page.wait_for_selector("#sets-list [data-path='/sets/fxs.txt']", timeout=20000)
    page.click("#sets-list [data-path='/sets/fxs.txt'] button.pl")
    page.wait_for_selector(f"#set-entries .vrow[data-path={json.dumps(g)}] .gfx", timeout=20000)
    check(page.locator(f"#set-entries .vrow[data-path={json.dumps(g2)}] .gfx").count() == 0, "gif fx: the playlist editor marks its row, only its")
    goto_view(page, "sets")
    sets_do(page, "/sets/fxs.txt", "activate")
    wait_config(base, lambda c: c.get("set") == "fxs")
    open_formulas(page)
    page.click("#psi-ex .psi-tile[data-name='Scanlines']")
    page.wait_for_selector("#psi-put:not([hidden])", timeout=10000)
    page.click("#psi-put")
    page.wait_for_selector("#psi-gif-pick #psi-glist .mi", timeout=20000)
    page.fill("#psi-gq", "Heron")
    page.click("#psi-glist .mi:has-text('Heron')")
    wait_until(lambda: psb(g2).exists() and psb(g2).stat().st_size > 0, 15)
    check(psi(g2).read_text() == bundled["Scanlines"], "gif fx: Put on a GIF… copies a bundled Formula onto Heron, its own from then")
    put_json(base + "/api/config", {"set": set0})
    # Two GIFs with one each, picked one after the other at once: the last one's is drawn.
    lib_row(page, g)
    page.fill("#lib-search", "")
    page.wait_for_selector(f"#lib-list .vrow[data-path={json.dumps(g2)}]", timeout=20000)
    page.click(f"#lib-list .vrow[data-path={json.dumps(g2)}]")
    page.click(f"#lib-list .vrow[data-path={json.dumps(g)}]")
    page.wait_for_timeout(1500)
    page.evaluate("document.querySelector('#lib-panel').dataset.gfx = 0")
    try:
        page.wait_for_function("+document.querySelector('#lib-panel').dataset.gfx > 10", timeout=10000)
        raced = True
    except Exception:
        raced = False
    check(raced, "gif fx: two GIFs with Formulas picked at once: the second's is drawn over it")
    # Remove its Formula: both files go, the GIF stays.
    for p in (g, g2):
        lib_row(page, p)
        details_do(page, "#lib-d-fx-del")
        page.wait_for_function("document.querySelector('#lib-d-fx').hidden", timeout=20000)
    page.click("#lib-d-more")
    items = page.eval_on_selector_all("#lib-d-menu button", "els => els.map((e) => e.textContent)")
    page.keyboard.press("Escape")
    left = [str(x) for p in (g, g2) for x in (psi(p), psb(p)) if x.exists()]
    marks = page.eval_on_selector_all("#lib-list .vrow:not([hidden]):has(.gfx)", "els => els.map((e) => e.dataset.path || e.textContent)")
    check(not left and (overlay / g.lstrip("/")).exists() and "Add a Formula…" in items and "Download GIF" in items and not marks,
          f"gif fx: Remove its Formula: both files gone, the GIF stays, its mark gone ({items}, {left}, {marks})")
    no_leaks(page, "gif fx")
    page.context.close()
    # Phone: Details with the line, the editor on the GIF.
    put_text(base + "/api/files/formulas/gifs/Fx_Smoke/Blacksmith.psi", test)
    page = new_page(browser, "phone", errors)
    page.goto(base + "/#library")
    lib_row(page, g)
    page.wait_for_function("!document.querySelector('#lib-d-fx').hidden", timeout=20000)
    w = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    shot(page, "gif-fx-details", "phone")
    details_do(page, "#lib-d-fx-edit")
    page.wait_for_selector("#psi-ed.gifmode #psi-frames button", timeout=20000)
    w2 = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    shot(page, "gif-fx-editor", "phone")
    check(w <= 0 and w2 <= 0 and page.input_value("#psi-src") == test, f"gif fx: phone: Details and the editor, no horizontal scroll ({w}, {w2})")
    gif_fx_cues(page, frames, "phone")
    w3 = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check(w3 <= 0, f"gif fx: phone: a frame's cues, no horizontal scroll ({w3})")
    page.context.close()
    for p in (g, g2, f"/formulas/gifs/Fx_Smoke/Blacksmith.psi", "/sets/fxs.txt"):
        delete_path(base, p)


def gif_delays(data: bytes) -> list[int]:
    """A GIF's frames' delays in hundredths (0: none given), by Pillow."""
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    out = []
    for k in range(getattr(im, "n_frames", 1)):
        im.seek(k)
        out.append(round(im.info.get("duration", 0) / 10))
    return out


def selection_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """The Library's selection after a bulk action (js/library.js,
    js/refs.js), in a fresh browser, with the bar's own buttons: six GIFs
    (a search, Select all shown) moved into a new folder, then six others
    picked the same way and deleted: the selection is the second six (the
    bar says 6, nothing not shown), the Delete confirm names some of them,
    "and 1 more" and their folder, and exactly those six DELETEs reach the
    mock; with them picked, a search that hides them makes the bar say
    "· 6 not shown"; a move that fails after two keeps exactly the four
    not moved selected; a single GIF renamed from its details leaves no
    hidden selection behind. (The rows a search shows while their GIFs
    move, and the folders a move empties, are read once more before the
    tree is listed again: those 404s are this section's to expect.)"""
    quiet = ["/gifs/Sel_", "%2Fgifs%2FSel_"]
    expected.extend(quiet)
    try:
        _selection_checks(browser, base, overlay, errors)
    finally:
        for q in quiet:
            expected.remove(q)


def _selection_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    src = (CARD / card_gifs()[0].lstrip("/")).read_bytes()
    a = [f"/gifs/Sel_A/MD_Sel_Smoke_{i:02d}.gif" for i in range(1, 7)]
    b = [f"/gifs/Sel_B/MD_Sel_Other_{i:02d}.gif" for i in range(1, 7)]
    for p in a + b:
        put_bytes(base + "/api/files" + urllib.parse.quote(p), src)
    page = new_page(browser, "laptop", errors)
    dels: list[str] = []
    asked: list[str] = []
    page.on("request", lambda r: dels.append(urllib.parse.unquote(urllib.parse.urlparse(r.url).path)) if r.method == "DELETE" else None)
    page.on("dialog", lambda d: asked.append(d.message))
    page.goto(base + "/#library")
    page.wait_for_selector("#lib-select", timeout=20000)
    page.wait_for_function("document.querySelector('#lib-selbar b')?.textContent !== ''", timeout=20000)

    def search(q, n):
        page.fill("#lib-search", q)
        try:
            page.wait_for_function("n => document.querySelector('#lib-count').textContent.startsWith(n + ' of ')", arg=n, timeout=60000)
        except PlaywrightTimeoutError:
            rows = page.eval_on_selector_all("#lib-list .vrow:not([hidden])", "els => els.map(e => e.dataset.path || e.textContent.trim().slice(0, 40))")
            print(f"  search {q!r}: '{page.inner_text('#lib-count')}', rows {rows[:20]}")
            raise

    def bar():
        return page.inner_text("#lib-selbar span.grow").strip()

    def picked():
        return sorted(page.evaluate("() => import('./js/state.js').then((m) => [...m.app.selection])"))

    def toast_has(prefix):
        page.wait_for_function("p => [...document.querySelectorAll('#toasts .toast')].some((e) => e.textContent.startsWith(p))", arg=prefix, timeout=60000)
        return page.eval_on_selector_all("#toasts .toast", "(els, p) => els.map((e) => e.textContent).filter((x) => x.startsWith(p)).at(-1)", prefix)

    def move_new(folder):
        page.evaluate("f => { window.prompt = () => f; }", folder)
        page.click("#lib-sel-more")
        page.click("#lib-bulk-move")
        page.wait_for_selector("#bm-folder", timeout=20000)
        page.select_option("#bm-folder", "\n")
        page.click("#bm-ok")

    # A folder forgotten while its listing is in flight (a move answered
    # meanwhile): the late answer is not kept as the folder's listing, so a
    # search lists it again (a stale one made "Sel Smoke" count 12 under load).
    slow = lambda r: (time.sleep(1), r.continue_())
    page.route("**/api/files?dir=%2Fgifs%2FSel_B*", slow)
    kept = page.evaluate("""async () => { const t = await import('./js/tree.js'); const p = t.listCat('Sel_B');
        await new Promise((r) => setTimeout(r, 200)); t.forget('Sel_B'); await p;
        return document.querySelector('#lib-list')._tree.items('Sel_B') !== undefined; }""")
    page.unroute("**/api/files?dir=%2Fgifs%2FSel_B*", slow)
    check(not kept, "selection: a listing answered after its folder was forgotten is not kept")
    # And a folder forgotten while a search shows (a move answered while it
    # gathers, or after) is listed again, so the count does not leave it out.
    page.fill("#lib-search", "Sel Other")
    page.wait_for_function("(t => t && t.items('Sel_A'))(document.querySelector('#lib-list')._tree)", timeout=60000)
    page.evaluate("() => import('./js/tree.js').then((m) => m.forget('Sel_A'))")
    page.wait_for_function("(t => !t.gathering && t.items('Sel_A'))(document.querySelector('#lib-list')._tree)", timeout=60000)
    check(True, "selection: a folder forgotten while a search shows is listed again")
    page.fill("#lib-search", "")
    page.click("#lib-select")
    search("Sel Smoke", 6)
    page.click("#lib-all")
    move_new("Sel_Dest")
    toast_has("Moved 6 GIFs")
    dest = [f"/gifs/Sel_Dest/{p.rsplit('/', 1)[1]}" for p in a]
    wait_until(lambda: picked() == [], 10)
    check(picked() == [], f"selection: a bulk move that completes clears the selection ({picked()})")
    search("Sel Other", 6)
    page.click("#lib-all")
    check(picked() == sorted(b) and bar() == "6 selected",
          f"selection: six more ticked after a move are the only six selected, nothing not shown ('{bar()}', {len(picked())})")
    search("Sel Smoke", 6)
    check(bar() == "6 selected · 6 not shown", f"selection: a search hiding the selected GIFs: the bar says so ('{bar()}')")
    search("Sel Other", 6)
    check(bar() == "6 selected", f"selection: shown again, the note goes ('{bar()}')")
    dels.clear()
    asked.clear()
    page.click("#lib-sel-more")
    page.click("#lib-bulk-del")
    toast_has("Deleted ")
    gone = [p for p in dels if p.startswith("/api/files/gifs/") and p.endswith(".gif")]
    check(sorted(gone) == sorted("/api/files" + p for p in b) and all((overlay / p.lstrip("/")).exists() for p in dest),
          f"selection: move six, tick six others, Delete: exactly the second six DELETEd ({len(gone)}: {gone})")
    msg = asked[0] if asked else ""
    check("Sel Other 01" in msg and "and 1 more" in msg and "Sel B" in msg and "Sel Smoke" not in msg,
          f"selection: the Delete confirm names titles, 'and 1 more' and the folder ({msg!r})")
    check(picked() == [], f"selection: a bulk delete clears the selection ({picked()})")
    # A move that stops after two: the four not moved stay selected.
    expected.append("/api/files/move")
    get_json(base + "/mock/fail-move?after=2")
    search("Sel Smoke", 6)
    page.click("#lib-all")
    move_new("Sel_Back")
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast.bad')].some((e) => e.textContent.startsWith('Moved 2 of 6'))", timeout=60000)
    get_json(base + "/mock/fail-move?after=-1")
    expected.remove("/api/files/move")
    wait_until(lambda: page.inner_text("#lib-selbar b") == "4", 10)
    left = picked()
    check(left == sorted(dest[2:]), f"selection: a move failing after two keeps the four not moved selected, not the two moved ({left})")
    back = [f"/gifs/Sel_Back/{p.rsplit('/', 1)[1]}" for p in dest[:2]]
    # One GIF renamed from its details: no hidden selection under the new name.
    page.evaluate("([f, t]) => import('./js/details.js').then((m) => m.renameGif(f, t))", [dest[2], "/gifs/Sel_Back/MD_Sel_Smoke_Renamed_01.gif"])
    left = picked()
    check(left == sorted(dest[3:]), f"selection: a GIF renamed from its details leaves the selection, its new name not added ({left})")
    page.click("#lib-sel-done")
    no_leaks(page, "library selection")
    page.context.close()
    for p in dest[3:] + back + ["/gifs/Sel_Back/MD_Sel_Smoke_Renamed_01.gif"]:
        delete_path(base, p)
    for d in ("/gifs/Sel_Dest", "/gifs/Sel_Back", "/gifs/Sel_A", "/gifs/Sel_B"):
        delete_path(base, d)


def root_manifest_rows(page: Page) -> list[str]:
    return page.eval_on_selector_all("#sets-list [data-path^='/filelist']", "els => els.map(e => e.dataset.path)")


def row_label(page: Page, path: str) -> str:
    return page.eval_on_selector(f"#sets-list [data-path='{path}'] .grow", "e => e.firstChild.textContent")


def sets_do(page: Page, path: str, what: str) -> None:
    """Playlists: a row's "…" menu, then Activate or Delete."""
    page.click(f"#sets-list [data-path='{path}'] button.more")
    page.click(f"#sets-menu [data-do={what}]")


def add_files(page: Page, files) -> None:
    """Library: + Add ▾ › Add GIFs… and the files picked."""
    page.click("#lib-add-btn")
    with page.expect_file_chooser() as fc:
        page.click("#lib-add-menu #lib-add-gifs")
    fc.value.set_files([str(f) for f in files])


def wait_thumbs_idle(page: Page, timeout: int = 60000) -> None:
    """No thumbnail read in flight and every canvas in the view drawn (or
    given up on, in the Library's list): what is left on the card is not asked for again."""
    page.wait_for_function("""async () => {
        const { stats } = await import('./js/thumbs.js');
        return stats.busy === 0 && [...document.querySelectorAll('#lib-list canvas.th')].every((c) => c.parentNode.hidden || c.dataset.done);
    }""", timeout=timeout)


def details_do(page: Page, item: str) -> None:
    """Library Details: the "…" menu, then one of its items."""
    page.click("#lib-d-more")
    page.click(item)


# Visible copy that would leak the implementation: prepared copies are a
# cache the user never has to know the format or layout of, and per-GIF
# overrides are "favourite"/"hide"/"play longer"/"loop N times" -- never
# their weight, file format ('.meta') or raw field syntax ('w=').
LEAK = re.compile(r"odm|bucket|weight|\.meta|w=|never|query|sidecar|\.tags|\.smart", re.I)

# Names of playlists the user made are their content, not UI copy (a test panel's
# card has bench sets called "odm" and "odmb"); filled in by device_pass.
user_names: set[str] = set()


def no_leaks(page: Page, where: str) -> None:
    text = page.evaluate("""() => [document.body.innerText,
        ...[...document.querySelectorAll('[title],[placeholder]')].map(e => (e.title || '') + ' ' + (e.placeholder || '')),
        ...[...document.querySelectorAll('option')].map(o => o.textContent)].join('\\n')""")
    for n in sorted(user_names, key=len, reverse=True):
        text = re.sub(rf"(?<![\w.]){re.escape(n)}(?![\w.])", "", text)
    hits = sorted({m.group(0) for m in LEAK.finditer(text)})
    lines = [l for l in text.split("\n") if LEAK.search(l)][:3]
    check(not hits, f"{where}: no 'odm'/'bucket'/'weight'/'.meta'/'w='/'never'/'query'/'sidecar'/'.tags'/'.smart' in visible text {lines if hits else ''}")


def facets(page: Page, sel: str, attr: str) -> list:
    return page.eval_on_selector_all(f"{sel} .chip", f"els => els.map(e => [e.dataset.{attr}, +e.querySelector('small').textContent.replace(/,/g, ''), e.classList.contains('on')])")


def lib_count(page: Page) -> tuple[int, int | None]:
    """Shown, of every GIF on the card (None: "N shown · more unopened")."""
    t = page.inner_text("#lib-count").replace(",", "")
    if " of " not in t:
        return int(t.split(" ")[0]), None
    a, b = t.split(" of ")
    return int(a), int(b.split(" ")[0])


def folder_counts(page: Page) -> list:
    """The folders the tree shows, with their counts: [[folder, n], ...]."""
    return page.evaluate(f"{TREE}.rows.filter(r => !r.path && !r.ld).map(r => [r.cat, r.n])")


def wait_counted(page: Page) -> None:
    page.wait_for_function("/^[\\d,]+ (of [\\d,]+|shown)/.test(document.querySelector('#lib-count').textContent)", timeout=60000)


def search_checks(page: Page, exact: bool) -> None:
    """The Library's search: every GIF on the card whatever was open, the
    folders with matches open with their counts (the category facets the
    tabs used to become), platform chips with counts (most first) that
    narrow the tree, and the folder back as it was when the box is cleared.
    Leaves 'mario' with SNES on (open_library goes on from there). `exact`:
    the counts against the card copy (the mock's)."""
    gifs = [p for p in (CARD / "gifs").glob("*/*") if p.suffix.lower() == ".gif"]
    want = [p for p in gifs if "mario" in p.name.lower()]
    by_cat = {}
    for p in want:
        by_cat[p.parent.name] = by_cat.get(p.parent.name, 0) + 1
    tab_shown = lib_count(page)[0]
    page.fill("#lib-search", "mario")
    wait_counted(page)
    shown, total = lib_count(page)
    cats = folder_counts(page)
    if not exact:
        want, gifs, by_cat = [None] * shown, [None] * total, {c: n for c, n in cats}
    check(total == len(gifs) and shown == len(want) == sum(by_cat.values()), f"library search: 'mario' over every GIF -> {shown} of {total} (want {len(want)} of {len(gifs)})")
    check({c: n for c, n in cats} == by_cat and all(n > 0 for _, n in cats),
          f"library search: only the folders with matches, each with its count ({cats[:4]}…)")
    opened = page.evaluate(f"{TREE}.rows.filter(r => !r.path && !r.ld).every(r => r.open)")
    check(opened, "library search: the folders with matches open")
    shot(page, "library-search", "laptop")
    plats = facets(page, "#lib-chips", "platform")
    snes = next((n for p, n, _ in plats if p == "SNES"), 0)
    check(sum(n for _, n, _ in plats) <= shown and snes > 0 and [n for _, n, _ in plats] == sorted((n for _, n, _ in plats), reverse=True),
          f"library search: platform chips, most first ({plats[:3]}…)")
    page.click("#lib-chips .chip[data-platform=SNES]")
    shown = lib_count(page)[0]
    cats = folder_counts(page)
    check(shown == snes and sum(n for _, n in cats) == snes, f"library search: + SNES -> {shown}, the folders counting SNES only ({cats[:3]}…)")
    # Instant on ~11k GIFs: five keystrokes, each a full pass and its chips.
    ms = page.evaluate("""async () => { const s = document.querySelector('#lib-search'), t = performance.now();
        for (const q of ['m', 'ma', 'mar', 'mari', 'mario']) { s.value = q; s.dispatchEvent(new Event('input')); await new Promise((r) => setTimeout(r)); }
        return (performance.now() - t) / 5; }""")
    check(ms < 50 and lib_count(page)[0] == snes, f"library search: {ms:.1f} ms a keystroke over {total:,} GIFs")
    # A folder closed in a search stays closed for it; its count stays.
    first = cats[0][0]
    page.click(f"#lib-list .vdir[data-cat={json.dumps(first)}]")
    page.wait_for_function(f"{TREE}.rows.some(r => r.cat === {json.dumps(first)} && !r.path && !r.open)", timeout=5000)
    left = snes - cats[0][1]
    check(lib_count(page)[0] == left and page.evaluate(f"{TREE}.res.every(it => !it.path.startsWith('/gifs/' + {json.dumps(first)} + '/'))"),
          f"library search: closing {first} takes its matches out of what is shown (and Select all shown) ({page.inner_text('#lib-count')})")
    page.fill("#lib-search", "")
    wait_counted(page)
    check(lib_count(page) == (tab_shown, total) and page.locator("#lib-chips .chip.on").count() == 0,
          f"library search: cleared -> the folder as it was, platforms off ({page.inner_text('#lib-count')})")
    page.fill("#lib-search", "mario")
    wait_counted(page)
    page.click("#lib-chips .chip[data-platform=SNES]")


def open_library(page: Page, exact: bool = True) -> None:
    goto_view(page, "library")
    pick_cat(page, "Consoles")
    wait_counted(page)
    search_checks(page, exact)
    count = page.inner_text("#lib-count")
    shown = int(count.split(" of ")[0].replace(",", ""))
    check(shown > 0, f"library: Consoles / 'mario' / SNES -> {count}")
    names = page.eval_on_selector_all("#lib-list .vrow:not([hidden]) .t", "els => els.map(e => e.textContent)")
    check(all("mario" in n.lower() for n in names[:shown]), f"library: rows are Mario titles ({names[:3]})")
    page.click("#lib-list .vrow:not([hidden]) >> nth=0")
    wait_lit(page, "#lib-panel", "library")


def draft(page: Page) -> list[str]:
    return page.evaluate("async () => { const { app } = await import('./js/state.js'); return [...app.draft.paths]; }")


def reorder_checks(page: Page, two: list[str]) -> None:
    """The playlist editor: Alt+↓ on an entry's handle moves it (the focus
    follows), Alt+↑ back; a drag of the handle moves it; the Arrange menu."""
    grip = "#set-entries .vrow:not([hidden]) >> nth=0 >> button.grip"
    page.focus(grip)
    page.keyboard.press("Alt+ArrowDown")
    focus = page.evaluate("document.activeElement.closest('.vrow')?._i")
    check(draft(page) == two[::-1] and focus == 1, f"playlists: Alt+Down moves the entry, focus follows ({draft(page)}, row {focus})")
    page.keyboard.press("Alt+ArrowUp")
    check(draft(page) == two, "playlists: Alt+Up moves it back")
    box = page.locator(grip).bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y + 25, steps=4)
    page.mouse.move(x, y + 45, steps=4)
    page.mouse.up()
    check(draft(page) == two[::-1], f"playlists: dragging the handle down a row moves the entry ({draft(page)})")
    page.click("#set-arrange")
    items = page.eval_on_selector_all("#set-arrange-menu .mi", "els => els.map(e => e.textContent + (e.classList.contains('danger') ? '!' : ''))")
    check(items == ["Shuffle", "Sort A–Z", "Picked to top", "Picked to end", "Remove picked!", "Clear!"], f"playlists: the Arrange menu ({items})")
    page.click("#set-sort")
    check(page.locator("#set-arrange-menu").count() == 0 and len(draft(page)) == 2, "playlists: Sort A–Z from Arrange")
    page.evaluate(f"async () => {{ const {{ app }} = await import('./js/state.js'); const {{ emit }} = await import('./js/util.js'); app.draft.paths = {json.dumps(two)}; emit('draft'); }}")


# The Library's rows in view (not the pooled rows above and below it).
IN_VIEW = ("[...document.querySelectorAll('#lib-list .vrow:not([hidden])')].filter(r => { const t = r.getBoundingClientRect().top,"
           " l = document.querySelector('#lib-list').getBoundingClientRect(); return t >= l.top && t < l.bottom - 40; })")


def card_requests(page: Page) -> dict:
    """The page's requests for card files (/gifs/, /cache/): how many are in
    flight now and at most, and every URL."""
    io = {"n": 0, "max": 0, "urls": []}
    card = lambda r: "/cache/" in r.url or "/gifs/" in r.url

    def start(r):
        if card(r):
            io["n"] += 1
            io["max"] = max(io["max"], io["n"])
            io["urls"].append(urllib.parse.unquote(urllib.parse.urlsplit(r.url).path))

    def end(r):
        if card(r):
            io["n"] -= 1
    page.on("request", start)
    page.on("requestfinished", end)
    page.on("requestfailed", end)
    return io


def thumbs_stats(page: Page) -> dict:
    return page.evaluate("import('./js/thumbs.js').then(m => ({ ...m.stats }))")


def thumbs_checks(browser, base: str, errors: list[str]) -> None:
    """Thumbnails (js/thumbs.js), on by default, in a fresh browser (an
    empty thumbnail store) with the mock pacing card files at 400 KB/s in
    the firmware's 2 KB pieces: the rows in view of Consoles get a first
    frame; at most two requests in flight (the page's and the mock's
    count); each read cut off after the first image (bytes per request);
    the prepared copy, never the GIF when there is one; a fling fetches only
    where it stops; a reload fetches nothing (IndexedDB); a hover plays a
    short clip, also kept; the switch in Settings turns them off."""
    page = new_page(browser, "laptop", errors)
    io = card_requests(page)
    page.goto(base + "/#settings/look")
    page.wait_for_selector("#st-thumbs", timeout=20000)
    check(page.is_checked("#st-thumbs"), "thumbnails: on by default")
    get_json(base + "/mock/io?reset=1&kbps=400")
    pick_cat(page, "Consoles")
    t0 = time.time()
    page.wait_for_function(f"{IN_VIEW}.length >= 10 && {IN_VIEW}.every(r => r.querySelector('canvas.th[data-done]'))", timeout=20000)
    rows = page.evaluate(f"{IN_VIEW}.map(r => r.dataset.path)")
    page.wait_for_timeout(500)
    m = get_json(base + "/mock/io")
    whole = sum((CARD / cache_path(p).lstrip("/")).stat().st_size for p in rows if (CARD / cache_path(p).lstrip("/")).exists())
    per = m["bytes"] / max(1, m["gets"])
    check(True, f"thumbnails: {len(rows)} rows in view drawn in {time.time() - t0:.1f} s: {m['gets']} requests, {m['bytes']:,} B sent"
          f" ({per:,.0f} B a request; their whole copies are {whole:,} B), {m['cut']} cut off")
    check(m["gets"] <= len(rows) + 2, f"thumbnails: only the rows in view asked ({m['gets']} requests for {len(rows)} rows)")
    check(io["max"] <= 2 and m["max"] <= 2, f"thumbnails: at most 2 requests in flight (page {io['max']}, mock {m['max']})")
    # (The reader hangs up after ~12 KB; the mock has sent a piece or two more by
    # the time it notices, more on a loaded machine: 16 KB, still far from whole.)
    check(per < 16 * 1024 and m["bytes"] < whole / 4, f"thumbnails: each read stops after the first frame ({per:,.0f} B a request)")
    lit = page.evaluate("""() => Math.max(0, ...[...document.querySelectorAll('#lib-list .vrow:not([hidden]) canvas.th[data-done="1"]')].map((c) => {
        const d = c.getContext('2d').getImageData(0, 0, 128, 32).data; let n = 0;
        for (let i = 0; i < d.length; i += 4) n += d[i] + d[i + 1] + d[i + 2] > 60; return n; }))""")
    check(lit > 50, f"thumbnails: a first frame drawn ({lit} lit px)")
    copied = [u for u in io["urls"] if u.startswith("/gifs/") and (CARD / cache_path(u).lstrip("/")).exists()]
    check(not copied, f"thumbnails: the prepared copy, never the GIF when there is one ({copied[:2]})")
    shot(page, "library-thumbs", "laptop")
    # A fling: nothing on the way, the screen where it stops.
    get_json(base + "/mock/io?reset=1")
    page.evaluate("""async () => { const l = document.querySelector('#lib-list');
        for (let i = 0; i < 30; i++) { l.scrollTop += 4000; await new Promise((r) => setTimeout(r, 12)); } }""")
    page.wait_for_function(f"{IN_VIEW}.length >= 10 && {IN_VIEW}.every(r => r.querySelector('canvas.th[data-done]'))", timeout=20000)
    page.wait_for_timeout(500)
    m = get_json(base + "/mock/io")
    check(m["gets"] <= len(rows) + 2, f"thumbnails: a fling through {30 * 4000 // 44:,} rows fetches only where it stops ({m['gets']} requests)")
    page.eval_on_selector("#lib-list", "e => { e.scrollTop = 0; }")
    # A reload: every one of them from the browser's store.
    page.reload()
    get_json(base + "/mock/io?reset=1")
    io["urls"].clear()
    pick_cat(page, "Consoles")
    page.wait_for_function(f"{IN_VIEW}.length >= 10 && {IN_VIEW}.every(r => r.querySelector('canvas.th[data-done]'))", timeout=20000)
    page.wait_for_timeout(500)
    m, st = get_json(base + "/mock/io"), thumbs_stats(page)
    check(m["gets"] == 0 and st["idb"] >= len(rows) - 1, f"thumbnails: after a reload none fetched again ({m['gets']} requests, {st['idb']} from the store)")
    # Hover: a short clip over the row, read once.
    # (A GIF that starts dark had its clip read with its still: a row without one.)
    bare = page.evaluate("""async (paths) => {
        const d = (await indexedDB.databases()).find((x) => x.name.startsWith('odmd-thumbs-'));
        const db = await new Promise((r) => { const q = indexedDB.open(d.name); q.onsuccess = () => r(q.result); });
        const out = [];
        for (const p of paths) {
            const rec = await new Promise((r) => { const q = db.transaction('t').objectStore('t').get(p); q.onsuccess = () => r(q.result); });
            if (rec && rec.still && !rec.clip) out.push(p);
        }
        db.close();
        return out; }""", rows)
    get_json(base + "/mock/io?reset=1")
    row = f"#lib-list .vrow[data-path={json.dumps(bare[0])}]"
    page.hover(f"{row} .t")
    page.wait_for_selector(f"{row} img.th", timeout=10000)
    m = get_json(base + "/mock/io")
    check(m["gets"] in (1, 2) and m["bytes"] <= 40 * 1024, f"thumbnails: a hover plays a clip ({m['gets']} request, {m['bytes']:,} B; {len(rows) - len(bare)} of {len(rows)} rows started dark and read theirs with the still)")
    page.mouse.move(5, 5)
    page.wait_for_selector(f"{row} img.th", state="detached", timeout=5000)
    page.reload()
    get_json(base + "/mock/io?reset=1")
    pick_cat(page, "Consoles")
    page.wait_for_selector(f"{row} canvas.th[data-done='1']", timeout=20000)
    # (Once the page has settled: a scroll of the list, as its rows come, ends a hover.)
    page.wait_for_timeout(1500)
    page.hover(f"{row} .t")
    page.wait_for_selector(f"{row} img.th", timeout=10000)
    check(get_json(base + "/mock/io")["gets"] == 0, "thumbnails: the clip again after a reload, from the store")
    load_checks(page, base)
    get_json(base + "/mock/io?kbps=0")
    goto_view(page, "settings/look")
    page.uncheck("#st-thumbs")
    goto_view(page, "library")
    check(page.locator("#lib-list .vrow:not([hidden]) canvas.th").count() == 0, "thumbnails: off -> no canvases")
    page.context.close()


def thumbs_dark_checks(browser, base: str, errors: list[str]) -> None:
    """A dark-start GIF (its first frame black) over 32 KB: its thumbnail is
    a later, lit frame, from that one read, no bytes read again (js/thumbs.js:
    what came already holds it). Twice: sent whole at once (no pacing), and
    paced at 400 KB/s (the read goes on to the clip's 32 KB and is cut there).

    The read is counted as the page asks it (`request`), not as it ends: the
    page cancels the body once it has the clip (`rd.cancel()`), and when that
    beats the body's last bytes the request ends as requestfailed
    (net::ERR_ABORTED), never requestfinished. Paced, it always does."""
    import io as _io
    import random
    from PIL import Image
    rnd = random.Random(7)
    frames = [Image.new("P", (128, 32), 0)]
    for _ in range(14):
        f = Image.new("P", (128, 32))
        f.putdata([rnd.randrange(1, 256) for _ in range(128 * 32)])
        frames.append(f)
    pal = [0, 0, 0] + [v for i in range(1, 256) for v in (i, 255 - i, (i * 7) & 255)]
    for f in frames:
        f.putpalette(pal)
    buf = _io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=40, loop=0, optimize=False)
    gif = buf.getvalue()
    path = "/gifs/SmokeDark/SNES_Smoke_Dark_Start_01.gif"
    put_bytes(base + "/api/files" + path, gif)
    try:
        for kbps in (0, 400):
            page = new_page(browser, "laptop", errors)
            # Only SmokeDark open (no other folder's thumbnails): the mock's
            # bytes sent are this GIF's read alone.
            page.context.add_init_script("try { localStorage.setItem('odmd.lib.open', '[]') } catch {}")
            asked = card_requests(page)
            ends: list = []
            page.on("requestfinished", lambda r: ends.append("finished") if "/gifs/SmokeDark/" in r.url else None)
            page.on("requestfailed", lambda r: ends.append(f"cut ({r.failure})") if "/gifs/SmokeDark/" in r.url else None)
            get_json(base + f"/mock/io?reset=1&kbps={kbps}")
            page.goto(base + "/#now")
            pick_cat(page, "SmokeDark")
            sel = f"#lib-list .vrow[data-path={json.dumps(path)}] canvas.th[data-done]"
            page.wait_for_selector(sel, timeout=20000)
            # The read has ended (finished or cut: the events reach us a beat after
            # the canvas is drawn), then a moment for any second read to start.
            for _ in range(50):
                if ends:
                    break
                page.wait_for_timeout(100)
            page.wait_for_timeout(500)
            lit = page.eval_on_selector(sel, """c => { const d = c.getContext('2d').getImageData(0, 0, 128, 32).data; let n = 0;
                for (let i = 0; i < d.length; i += 4) n += d[i] + d[i + 1] + d[i + 2] > 60; return n; }""")
            reads = [u for u in asked["urls"] if u == path]
            others = [u for u in asked["urls"] if u != path and u != cache_path(path)]
            sent = get_json(base + "/mock/io")["bytes"]
            how = "sent whole" if not kbps else f"paced at {kbps} KB/s"
            # Paced, the read is cut at the clip (32 KB and a piece or two), never
            # read to the end: the request ends cut and the mock sent well under
            # the file. (Sent whole, either ending is right: the bytes are all out.)
            cut = not kbps or (ends[:1] and ends[0].startswith("cut") and not others and sent < len(gif) - 16 * 1024)
            check(len(gif) > 32 * 1024 and lit > 500 and len(reads) == 1 and len(ends) == 1 and cut,
                  f"thumbnails: a dark start of {len(gif):,} B {how}: a lit still ({lit} px), read once ({len(reads)} requests, {ends}; "
                  f"{sent:,} B sent{f', other card reads {others[:2]}' if others else ''})")
            page.context.close()
    finally:
        get_json(base + "/mock/io?kbps=0")
        urllib.request.urlopen(urllib.request.Request(base + "/api/files" + path, method="DELETE"), timeout=30)


def thumbs_redrawn_checks(browser, base: str, errors: list[str]) -> None:
    """A row drawn again (its canvas made anew: a scroll away and back, a
    refresh of the list) while its thumbnail's read is out, and that read
    answered 503 (the device busy): the row's new canvas is still drawn once
    Retry-After is up. (It was left blank for good: the read kept only the
    old canvas to try again, gone from the page, and the new one, made while
    the read was out, waited for it to come.)"""
    page = new_page(browser, "laptop", errors)
    held: list = []
    first: list[str] = []

    def hold(r):
        if not first:
            first.append(urllib.parse.urlparse(r.request.url).path)
            held.append(r)
        else:
            r.continue_()
    get_json(base + "/mock/io?reset=1&kbps=0")
    page.route(re.compile(r"/(cache|gifs)/Computers/"), hold)
    page.goto(base + "/#library")
    pick_cat(page, "Computers")
    deadline = time.time() + 20
    while not held and time.time() < deadline:
        page.wait_for_timeout(50)
    # Every canvas made anew, the held read still out.
    page.evaluate(f"{TREE}.vl.refresh()")
    if held:
        held[0].fulfill(status=503, headers={"Retry-After": "1"}, body="busy")
    page.unroute(re.compile(r"/(cache|gifs)/Computers/"))
    try:
        rows = drawn(page, 15000)
        ok = True
    except RuntimeError as e:
        rows, ok = [], False
        print("  " + str(e))
    check(bool(held) and ok,
          f"thumbnails: a row drawn again while its read is out, the read a 503: drawn after Retry-After ({first[:1]}, {len(rows)} rows drawn)")
    page.context.close()


def card_swap_checks(browser, base: str, errors: list[str]) -> None:
    """Card identity (`sd.card_id`): what the browser keeps is per card.
    With Consoles' thumbnails drawn, the mock swaps the card (`GET
    /mock/card?id=`: a power cycle with another card in, the same paths);
    the page notices on its next status (here a return to the tab), lists
    the folders again and fetches the thumbnails afresh into the new card's
    own store instead of showing the first card's; the folder counts are
    kept per card too. Swapped back, a reload draws them all from the first
    card's store."""
    page = new_page(browser, "laptop", errors)
    first = get_json(base + "/mock/card")["card_id"]
    other = "00000000000000b2" if first != "00000000000000b2" else "00000000000000c3"
    check(get_json(base + "/api/status")["sd"]["card_id"] == first, f"card id: in /api/status sd ({first})")
    get_json(base + "/mock/io?reset=1&kbps=0")
    page.goto(base + "/#library")
    pick_cat(page, "Consoles")
    rows = drawn(page)
    page.wait_for_timeout(500)
    stores = lambda: page.evaluate("indexedDB.databases().then((l) => l.map((d) => d.name).filter((n) => n.startsWith('odmd-thumbs-')).sort())")
    check(stores() == [f"odmd-thumbs-i{first}"], f"card swap: the thumbnails stored under the card's id ({stores()})")
    try:
        get_json(base + f"/mock/card?id={other}")
        get_json(base + "/mock/io?reset=1")
        # What must not happen is the first card's thumbnail drawn once the
        # page knows of the swap. Counting the thumbnails store reads
        # (`stats.idb`) is not that: after the swap the new card's own store
        # is read too (a row drawn again while its thumbnail is being stored;
        # a read made while the store's write is open sees it), and on a loaded
        # machine that overlap is common. So follow each decoded image to its
        # source: a record read from the first card's store, or any image
        # made before the card event, drawn after it, is a stale thumbnail.
        page.evaluate("""async (first) => {
            const { on } = await import('./js/util.js');
            window.__cards = 0; window.__stale = [];
            const t = await import('./js/thumbs.js'); let idb0 = null; window.__idbSince = () => t.stats.idb - idb0;
            let armed = false; const made = new WeakMap();
            const get = IDBObjectStore.prototype.get;
            IDBObjectStore.prototype.get = function (k) {
                const r = get.call(this, k), db = this.transaction.db.name;
                r.addEventListener('success', () => { const s = r.result?.still; if (s && typeof s == 'object') try { s.__db = db; } catch {} });
                return r;
            };
            const cib = window.createImageBitmap;
            window.createImageBitmap = function (src, ...a) {
                const was = armed;
                return cib.call(this, src, ...a).then((bm) => { made.set(bm, { db: src?.__db, was }); return bm; });
            };
            const draw = CanvasRenderingContext2D.prototype.drawImage;
            CanvasRenderingContext2D.prototype.drawImage = function (img, ...a) {
                const m = armed && made.get(img);
                if (m) {
                    if (!m.was || m.db == 'odmd-thumbs-i' + first) window.__stale.push(m);
                }
                return draw.call(this, img, ...a);
            };
            on('card', () => { window.__cards++; armed = true; idb0 = t.stats.idb; });
        }""", first)
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        deadline = time.time() + 20
        while time.time() < deadline and get_json(base + "/mock/io")["gets"] < len(rows) - 2:
            page.wait_for_timeout(200)
        now = drawn(page)
        page.wait_for_timeout(500)
        m = get_json(base + "/mock/io")
        cards, stale, idb = page.evaluate("[window.__cards, window.__stale, window.__idbSince?.()]")
        check(m["gets"] >= len(now) - 2 and cards == 1 and not stale,
              f"card swap: another card's thumbnails fetched afresh, none of the first card's shown ({m['gets']} requests for {len(now)} rows, "
              f"{len(stale)} stale images drawn after the card event, {idb} reads of the new card's own store after it, {cards} card events)")
        check(stores() == sorted([f"odmd-thumbs-i{first}", f"odmd-thumbs-i{other}"]), f"card swap: one store per card ({stores()})")
        keys = page.evaluate("Object.keys(localStorage).filter((k) => k.startsWith('odmd.lib.n')).sort()")
        check(keys == sorted([f"odmd.lib.n.i{first}", f"odmd.lib.n.i{other}"]), f"card swap: folder counts kept per card ({keys})")
        # Replies out of order: a status asked before the swap and answered
        # after it (the Now poll, a return to the tab, a view's refresh are
        # each a request) carries the first card's id. It is its caller's;
        # the app's status, and the card it is on, stay the newer one's.
        flips = page.evaluate("""async (first) => {
            const { app } = await import('./js/state.js'); const { on } = await import('./js/util.js');
            let cards = 0; on('card', () => cards++);
            const real = app.src.status.bind(app.src), late = JSON.parse(JSON.stringify(app.status));
            late.sd.card_id = first;
            let n = 0;
            app.src.status = (r) => n++ ? real(r) : new Promise((res) => setTimeout(() => res(late), 600));
            try { await Promise.all([app.refreshStatus(), app.refreshStatus()]); } finally { app.src.status = real; }
            await new Promise((r) => setTimeout(r, 200));
            return [cards, app.cardKey];
        }""", first)
        check(flips == [0, f"i{other}"], f"card swap: a status reply landing after a newer one does not bring the old card back ({flips})")
    finally:
        get_json(base + f"/mock/card?id={first}")
    # A store named by the card's size (firmware before `card_id`) goes.
    page.evaluate("new Promise((r) => { const q = indexedDB.open('odmd-thumbs-c31266439168', 1); q.onsuccess = () => { q.result.close(); r(); }; })")
    page.reload()
    get_json(base + "/mock/io?reset=1")
    pick_cat(page, "Consoles")
    drawn(page)
    page.wait_for_timeout(500)
    m = get_json(base + "/mock/io")
    check(m["gets"] == 0, f"card swap: the first card back, its thumbnails all from its store ({m['gets']} requests)")
    check("odmd-thumbs-c31266439168" not in stores(), f"card swap: the store named by the card's size alone removed ({stores()})")
    page.context.close()


STORED = """async (paths) => {
    const d = (await indexedDB.databases()).find((x) => x.name.startsWith('odmd-thumbs-'));
    const db = await new Promise((r) => { const q = indexedDB.open(d.name); q.onsuccess = () => r(q.result); });
    const out = {};
    for (const p of paths) out[p] = await new Promise((r) => { const q = db.transaction('t').objectStore('t').get(p); q.onsuccess = () => r(q.result ? (q.result.still ? 'still' : 'none') : null); });
    db.close();
    return out; }"""


# Every row in view, the folders' too: a screenful is 10 or more of them
# (folder rows above an open folder take a screen's top on a short card).
ROWS_IN_VIEW = IN_VIEW.replace(".vrow:not([hidden])", ".vrow:not([hidden]), #lib-list .vdir:not([hidden])")


def drawn(page: Page, timeout: int = 30000) -> list[str]:
    """Wait for a screenful of the Library (10 rows or more in view, GIF
    rows and folder rows) with every GIF row in it drawn; returns the GIF
    rows' paths."""
    try:
        page.wait_for_function(f"{ROWS_IN_VIEW}.length >= 10 && {IN_VIEW}.length >= 1 && {IN_VIEW}.every(r => r.querySelector('canvas.th[data-done]'))", timeout=timeout)
    except PlaywrightTimeoutError:
        # Say what the screen held: too few rows in view, or which are not drawn.
        rows, gifs, undone = page.evaluate(f"[{ROWS_IN_VIEW}.length, {IN_VIEW}.length, {IN_VIEW}.filter(r => !r.querySelector('canvas.th[data-done]')).map(r => r.dataset.path)]")
        shot(page, "drawn-timeout", "laptop")
        raise RuntimeError(f"thumbnails not drawn in {timeout} ms: {rows} rows in view (want >= 10), {gifs} of them GIFs, {len(undone)} not drawn {undone[:5]}") from None
    return page.evaluate(f"{IN_VIEW}.map(r => r.dataset.path)")


def load_checks(page: Page, base: str) -> None:
    """The thumbnails under a device's stream task (the mock serves card
    files one at a time, two waiting, 503 + Retry-After 1 after 2 s, paced
    at 400 KB/s): a dropped request is not kept as a failure and is asked
    for again on a later visit; injected 503s back off and still draw; a
    screen load with Details open (the preview's whole file in the same
    queue), and a hover while scrolling, measured."""
    # Failures that pass (here 500s): blank for now, not kept, drawn on the next visit.
    expected.append("/gifs/Arcade/")
    # (The pointer off the list: left over a row by the hover checks, it
    # starts a clip on whichever Arcade row comes under it, when it likes.)
    page.mouse.move(5, 5)
    get_json(base + "/mock/io?reset=1&fail500=3")
    pick_cat(page, "Arcade")
    rows = drawn(page)
    deadline = time.time() + 20
    while thumbs_stats(page)["failed"] < 1 and time.time() < deadline:
        page.wait_for_timeout(200)
    kept = page.evaluate(STORED, rows)
    blank = [p for p in rows if kept[p] is None]
    check(len(blank) >= 1 and not any(v == "none" for v in kept.values()),
          f"load: {len(blank)} rows whose request failed (500) are not kept as failures ({thumbs_stats(page)['failed']} failed)")
    # A hover on such a row plays its clip, and still keeps no record
    # without a still: one would read as "nothing to show", never asked again.
    row = f"#lib-list .vrow[data-path={json.dumps(blank[0])}]"
    page.hover(f"{row} .t")
    page.wait_for_selector(f"{row} img.th", timeout=10000)
    page.mouse.move(5, 5)
    page.wait_for_selector(f"{row} img.th", state="detached", timeout=5000)
    kept = page.evaluate(STORED, [blank[0]])
    check(kept[blank[0]] is None, f"load: a hover's clip on a row whose still failed is not kept as its record ({kept})")
    page.reload()
    pick_cat(page, "Arcade")
    drawn(page)
    page.wait_for_function(f"{json.dumps(blank)}.every(p => document.querySelector(`#lib-list .vrow[data-path=\"${{p}}\"] canvas.th[data-done=\"1\"]`))", timeout=20000)
    kept = page.evaluate(STORED, blank)
    check(all(kept[p] == "still" for p in blank), f"load: a later visit asks for them again and draws them ({kept})")
    expected.remove("/gifs/Arcade/")
    # 503s: everything waits Retry-After (1 s), then the rows draw.
    get_json(base + "/mock/io?reset=1&fail503=2")
    t0 = time.time()
    pick_cat(page, "Computers")
    rows = drawn(page)
    page.wait_for_function(f"{IN_VIEW}.every(r => r.querySelector('canvas.th[data-done=\"1\"]'))", timeout=20000)
    st = thumbs_stats(page)
    check(st["r503"] >= 2 and time.time() - t0 >= 1, f"load: two 503s back off (r503 {st['r503']}) and the screen still draws ({time.time() - t0:.1f} s)")
    # A screen load with Details open: the preview's file in the same queue.
    get_json(base + "/mock/io?reset=1")
    lat: list[float] = []
    stop = threading.Event()

    def poll():
        while not stop.is_set():
            t = time.time()
            get_json(base + "/api/status")
            lat.append((time.time() - t) * 1000)
            stop.wait(0.5)
    th = threading.Thread(target=poll)
    th.start()
    r0 = thumbs_stats(page)["r503"]
    pick_cat(page, "Pinball_Short")
    page.click("#lib-list .vrow:not([hidden]) >> nth=0")
    t0 = time.time()
    drawn(page, 60000)
    page.wait_for_function("document.querySelector('#lib-cap').dataset.shown", timeout=60000)
    took = time.time() - t0
    stop.set()
    th.join()
    m, st = get_json(base + "/mock/io"), thumbs_stats(page)
    lat.sort()
    check(m["max"] <= 2, f"load: Pinball_Short with Details open: {m['gets']} card requests, {m['bytes']:,} B, {m['r503']} 503s (page r503 +{st['r503'] - r0}),"
          f" {took:.1f} s; /api/status p50 {lat[len(lat) // 2]:.0f} ms, max {lat[-1]:.0f} ms")
    # Hovering while scrolling: clips only where the pointer rests.
    get_json(base + "/mock/io?reset=1")
    box = page.locator("#lib-list").bounding_box()
    page.mouse.move(box["x"] + 200, box["y"] + 100)
    for _ in range(12):
        page.mouse.wheel(0, 120)
        page.wait_for_timeout(120)
    page.wait_for_timeout(1500)
    m = get_json(base + "/mock/io")
    rows = drawn(page)
    kept = page.evaluate(STORED, rows)
    check(not any(v == "none" for v in kept.values()) and m["max"] <= 2,
          f"load: hovering while scrolling: {m['gets']} requests, {m['bytes']:,} B, {m['r503']} 503s, none kept as failed")


def wait_mock_idle(base: str, timeout: float = 20.0) -> None:
    """No card file in flight in the mock (a closed page's reads end at their
    next write): the stream queue is free for what the next check expects."""
    deadline = time.time() + timeout
    while time.time() < deadline and get_json(base + "/mock/io")["inflight"] > 0:
        time.sleep(0.1)


def listing_queue_checks(browser, base: str, errors: list[str]) -> None:
    """Listings go out from the stream task (firmware http.rs `listing`, the
    mock likewise): with a file streaming and two waiting (the mock paced at
    5 KB/s), GET /api/files is a 503 with Retry-After: 1 at once (a listing
    does not wait for a place, as a file does), while /api/status answers;
    the web app asks again (source.js `queued`, every 2-4 s for ~45 s) and
    the folder opens once the queue drains, within that budget."""
    big = sorted((p for p in (CARD / "cache" / "Arcade").rglob("*.gif") if 40_000 < p.stat().st_size < 60_000))[:3]
    urls = [base + urllib.parse.quote("/" + p.relative_to(CARD).as_posix()) for p in big]
    expected.append("/api/files")
    page = new_page(browser, "laptop", errors)
    # No folder open, no thumbnails: only the listings meet the full queue.
    page.context.add_init_script("try { localStorage.setItem('odmd.lib.open', '[]'); localStorage.setItem('odmd.thumbs', 'false') } catch {}")
    # Nothing of an earlier page may still hold the stream queue: a listing
    # that met it would be a 503 here, asked again for ~45 s, then given up
    # (the tree keeps no folders and does not ask a third time).
    wait_mock_idle(base)
    get_json(base + "/mock/io?reset=1&kbps=0")
    seen503: list[str] = []
    page.on("response", lambda r: r.status == 503 and seen503.append(r.url))
    page.goto(base + "/#library")  # the Library's modules in before the queue fills
    try:
        page.wait_for_function(f"{TREE}?.folders.length > 2", timeout=60000)
    except PlaywrightTimeoutError:
        # A failure of its own (not a traceback that ends the run), with what
        # the page and the mock were doing.
        state = page.evaluate(f"({{ tree: !!{TREE}, folders: {TREE}?.folders.length, toast: document.querySelector('.toast, #toasts')?.textContent || '', mod: typeof customElements }})")
        check(False, f"listing queue: the Library lists the card's folders ({state}; {len(seen503)} 503s; mock {get_json(base + '/mock/io')})")
        expected.remove("/api/files")
        page.context.close()
        return
    page.evaluate("location.hash = '#sets'")
    page.wait_for_selector("#sets-list [data-path]", timeout=60000)
    page.wait_for_timeout(1000)
    get_json(base + "/mock/io?reset=1&kbps=5")

    def fetch(u):
        try:
            urllib.request.urlopen(u, timeout=60).read()
        except urllib.error.HTTPError:
            pass
    hold = [threading.Thread(target=fetch, args=(u,)) for u in urls]
    for t in hold:
        t.start()
        time.sleep(0.2)
    t0 = time.time()
    try:
        urllib.request.urlopen(base + "/api/files?dir=/gifs/Arcade", timeout=30).read()
        code, after = 200, None
    except urllib.error.HTTPError as e:
        code, after = e.code, e.headers.get("Retry-After")
    waited = time.time() - t0
    t1 = time.time()
    get_json(base + "/api/status")
    st_ms = (time.time() - t1) * 1000
    check(code == 503 and after == "1" and waited < 0.5 and st_ms < 300,
          f"listing queue: a full stream queue makes /api/files a 503 + Retry-After {after} at once ({waited:.2f} s); /api/status meanwhile {st_ms:.0f} ms")
    seen: dict[str, list[int]] = {}
    page.on("response", lambda r: "/api/files?dir=" in r.url and seen.setdefault(r.url, []).append(r.status))
    t0 = time.time()
    page.evaluate("location.hash = '#library/Pixel_Art'")
    page.wait_for_function(f"(t => t && t.rows.some(r => r.path?.startsWith('/gifs/Pixel_Art/')))({TREE})", timeout=60000)
    took = time.time() - t0
    worst = max((v.count(503) for v in seen.values()), default=0)
    # queued's budget: 45 s at 2 s or more a try.
    pix = next((v for u, v in seen.items() if "Pixel_Art" in u), [])
    check(worst >= 1 and worst <= 23 and pix[-1:] == [200] and took < 45,
          f"listing queue: the web app asks again and opens the folder in {took:.1f} s, at most {worst} 503s a listing (budget 23; {len(seen)} listings)")
    for t in hold:
        t.join()
    get_json(base + "/mock/io?kbps=0")
    expected.remove("/api/files")
    page.context.close()


def kept_listing_checks(browser, base: str, errors: list[str]) -> None:
    """Folder listings are kept in the browser (IndexedDB odmd-lists,
    js/tree.js): a second visit shows a folder's rows while its listing is
    still held back (the rows come before the answer), then the card's own
    listing, asked once, replaces the kept one; a folder changed behind the
    app's back reads as the card has it, for the rows and for a smart
    playlist's every-GIF list alike (never the kept one); a folder the app
    changes itself loses its record (no stale rows next time); with no
    IndexedDB the Library lists from the card; and Settings reads no
    playlist until Choose…"""
    src = (CARD / card_gifs()[0].lstrip("/")).read_bytes()
    k = [f"/gifs/Kept_Smoke/MD_Kept_Smoke_{i:02d}.gif" for i in (1, 2, 3)]
    for p in k[:2]:
        put_bytes(base + "/api/files" + p, src)
    hold = """window.__held = 0; window.__go = null; const go = new Promise((r) => { window.__go = r; });
        const f = window.fetch; window.fetch = (u, o) => /api\\/files\\?dir=/.test(String(u)) ? (window.__held++, go.then(() => f(u, o))) : f(u, o);"""
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#library/Kept_Smoke")
    page.wait_for_selector(f"#lib-list .vrow[data-path={json.dumps(k[1])}]", timeout=30000)
    page.wait_for_timeout(1000)
    page.add_init_script(hold)
    asked: list[str] = []
    page.on("request", lambda r: "/api/files?dir=" in r.url and asked.append(urllib.parse.unquote(r.url.split("dir=", 1)[1])))
    page.reload()
    page.wait_for_selector(f"#lib-list .vrow[data-path={json.dumps(k[1])}]", timeout=30000)
    held = page.evaluate("window.__held")
    check(held > 0 and not asked, f"kept listings: the rows shown before any listing is answered ({held} held)")
    page.evaluate("window.__go()")
    page.wait_for_timeout(2000)
    check(asked.count("/gifs/Kept_Smoke") == 1 and asked.count("/gifs") == 1, f"kept listings: then listed once from the card ({asked})")
    page.context.close()
    # Changed behind the app's back: the card's listing wins, rows and smart playlists alike.
    delete_path(base, k[0])
    put_bytes(base + "/api/files" + k[2], src)
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#library/Kept_Smoke")
    page.wait_for_selector(f"#lib-list .vrow[data-path={json.dumps(k[2])}]", timeout=30000)
    page.wait_for_function(f"!document.querySelector('#lib-list .vrow:not([hidden])[data-path={json.dumps(k[0])}]')", timeout=10000)
    every = page.evaluate("() => import('./js/smart.js').then((m) => m.everyGif())").split("\n")
    check(k[2] in every and k[0] not in every, "kept listings: a folder changed on the card: rows and a smart playlist's every-GIF list as the card has it")
    # Changed by the app: its record goes, so the next visit shows nothing stale.
    page.evaluate("p => import('./js/refs.js').then((m) => m.relink([{ from: p, to: null }]))", k[1])
    goto_view(page, "now")
    goto_view(page, "library")
    page.wait_for_function(f"!document.querySelector('#lib-list .vrow:not([hidden])[data-path={json.dumps(k[1])}]')", timeout=20000)
    page.add_init_script(hold)
    page.reload()
    page.wait_for_selector("#lib-list", timeout=30000)
    page.wait_for_timeout(1500)
    stale = page.locator(f"#lib-list .vrow:not([hidden])[data-path={json.dumps(k[1])}]").count()
    check(stale == 0, "kept listings: a GIF the app deleted is not shown from a kept list on the next visit")
    page.evaluate("window.__go()")
    page.context.close()
    # IndexedDB failing (a private window): listed from the card.
    page = new_page(browser, "laptop", errors)
    # (As a private window has it: every open fails.)
    page.add_init_script("IDBFactory.prototype.open = function () { const r = {}; setTimeout(() => r.onerror?.(new Event('error'))); return r; };")
    page.goto(base + "/#library/Kept_Smoke")
    page.wait_for_selector(f"#lib-list .vrow[data-path={json.dumps(k[2])}]", timeout=30000)
    check(True, "kept listings: with no IndexedDB the Library lists from the card")
    reads: list[str] = []
    page.on("request", lambda r: r.url.endswith("/filelist.txt") and reads.append(r.url))
    goto_view(page, "settings/play")
    page.wait_for_timeout(1500)
    check(not reads and page.inner_text("#st-plat-val") == "All platforms",
          f"settings: opening Playback reads no playlist ({reads}, '{page.inner_text('#st-plat-val')}')")
    page.context.close()
    delete_path(base, k[2])


def tree_checks(browser, base: str, errors: list[str]) -> None:
    """The Library's folder tree in a fresh browser: the folders (the
    card's, system ones last; no Live), ⊟, the keys (↓ → → ↓ Enter
    ← ←), Consoles virtualised (3,781 GIFs, a few dozen rows in the page,
    the last GIF reached by End), a link to a folder, Select's folder tick;
    shots at laptop and phone widths."""
    # The card's own count (3,781 on the stock card, fewer on tools/ci-card.py's).
    n_consoles = sum(1 for p in (CARD / "gifs/Consoles").iterdir() if p.suffix.lower() == ".gif" and not p.name.startswith("."))
    for size in ("laptop", "phone"):
        page = new_page(browser, size, errors)
        page.goto(base + "/#library")
        page.wait_for_function(f"{TREE}?.folders.length > 2", timeout=30000)
        page.click("#lib-fold")
        page.wait_for_function(f"{TREE}.rows.every(r => !r.path)", timeout=5000)
        folders = page.evaluate(f"{TREE}.folders.map(f => [f.cat, f.name])")
        real = [f for f in folders if not f[0].startswith("_")]
        check(len(real) > 2 and not any(f[0].startswith("@") or f[1] in ("Live", "Effects") for f in folders)
              and page.locator("#lib-cats, #lib-csel").count() == 0,
              f"tree [{size}]: the card's folders, system ones last; no Live, no Effects, no tabs, no select ({folders[-3:]})")
        if size == "phone":
            pick_cat(page, "Consoles")
            shot(page, "library-tree", "phone")
            page.context.close()
            continue
        ci = [f[0] for f in folders].index("Consoles")
        page.focus("#lib-list .vdir >> nth=0")
        for _ in range(ci):
            page.keyboard.press("ArrowDown")
        focus = page.evaluate("document.activeElement.dataset.cat")
        page.keyboard.press("ArrowRight")
        page.wait_for_function(f"{TREE}.rows.filter(r => r.path).length === {n_consoles}", timeout=30000)
        exp = page.evaluate("document.activeElement.getAttribute('aria-expanded')")
        check(focus == "Consoles" and exp == "true", f"tree: ↓ to Consoles ({focus}), → opens it (aria-expanded {exp})")
        page.keyboard.press("ArrowRight")
        page.keyboard.press("ArrowDown")
        first = page.evaluate("document.activeElement.dataset.path")
        page.keyboard.press("Enter")
        page.wait_for_function(f"(document.querySelector('#lib-cap').dataset.shown || '') === {json.dumps(first.rsplit('/', 1)[-1] if first else '')}", timeout=20000)
        check(first and first.startswith("/gifs/Consoles/"), f"tree: → steps in, ↓, Enter opens the details of {first}")
        page.keyboard.press("ArrowLeft")
        back = page.evaluate("document.activeElement.dataset.cat")
        page.keyboard.press("ArrowLeft")
        page.wait_for_function(f"{TREE}.rows.every(r => !r.path)", timeout=5000)
        check(back == "Consoles", f"tree: ← steps out to the folder ({back}), ← closes it")
        # Virtualised: the model has every GIF, the page a screenful.
        page.keyboard.press("ArrowRight")
        page.wait_for_function(f"{TREE}.rows.filter(r => r.path).length === {n_consoles}", timeout=30000)
        page.keyboard.press("End")
        last = page.evaluate(f"{TREE}.rows.at(-1)")
        page.wait_for_function("document.activeElement?.dataset?.cat || document.activeElement?.dataset?.path", timeout=5000)
        dom = page.locator("#lib-list .vrow, #lib-list .vdir").count()
        at = page.evaluate("document.activeElement.dataset.path || document.activeElement.dataset.cat")
        check(dom <= 40 and at == (last.get("path") or last.get("cat")), f"tree: Consoles' {n_consoles:,} GIFs in {dom} rows; End reaches the last row ({at})")
        shot(page, "library-tree", "laptop")
        # A link to a folder: it alone, open, at the top. The stock card's
        # "NEW 2021" (a name with a space); on another card a folder with a
        # space if it has one, else any small folder of GIFs.
        dirs = sorted(p.name for p in (CARD / "gifs").iterdir() if p.is_dir() and not p.name.startswith((".", "_"))
                      and any(q.suffix.lower() == ".gif" for q in p.iterdir()))
        fold = "NEW 2021" if "NEW 2021" in dirs else next((d for d in dirs if " " in d), None) or \
            min((d for d in dirs if d != "Consoles"), key=lambda d: sum(1 for _ in (CARD / "gifs" / d).iterdir()))
        fsel = json.dumps(fold)
        page.goto(base + "/#library/" + urllib.parse.quote(fold))
        page.wait_for_function(f"(t => t && t.open.size === 1 && t.open.has({fsel}) && t.rows.some(r => r.path))({TREE})", timeout=30000)
        top, most = page.evaluate("(l => [l.scrollTop, l.scrollHeight - l.clientHeight])(document.querySelector('#lib-list'))")
        idx = page.evaluate(f"{TREE}.rows.findIndex(r => r.cat === {fsel} && !r.path)")
        # At the top, or as far as the list scrolls (a short card's last folders).
        check(abs(top - min(idx * 44, most)) < 2, f"tree: #library/{urllib.parse.quote(fold)} opens that folder at the top ({top} px, row {idx})")
        # Select: a folder's tick takes every GIF in it.
        page.click("#lib-select")
        page.click(f"#lib-list .vdir[data-cat={fsel}] input[type=checkbox]")
        n = len(list((CARD / "gifs" / fold).glob("*.gif")))
        page.wait_for_function(f"document.querySelector('#lib-selbar b').textContent === '{n}'", timeout=10000)
        check(page.is_checked(f"#lib-list .vdir[data-cat={fsel}] input[type=checkbox]"), f"tree: Select's folder tick picks its {n} GIFs")
        page.click("#lib-sel-done")
        no_leaks(page, "library (tree)")
        page.context.close()


def entries(page: Page) -> list[str]:
    return page.evaluate("async () => { const { app } = await import('./js/state.js'); return [...app.draft.paths]; }")


def editor_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Playlist editing by browsing (js/pledit.js), in a fresh browser: + New
    playlist, + Add GIFs (the folder tree beside the entries on a laptop):
    three GIFs ticked in Arcade and added in that order (✓ on them in the
    tree); a whole folder ticked (Pixel_Art); a search with a platform and
    "Add all N shown" (those already in skipped, said in the toast);
    thumbnails on the entries; Alt+↓ and ✕; saved, the file holding the
    entries in order. Then the phone: the panes take turns."""
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#sets")
    page.wait_for_selector("#sets-new", timeout=20000)
    page.click("#sets-new")
    page.wait_for_selector("#set-editor", state="visible", timeout=10000)
    check(page.is_hidden("#set-add-pane") and page.locator("#set-add-list .vdir").count() == 0,
          "editor: the Add pane (and its folder listing) only once asked for")
    page.click("#set-add")
    page.wait_for_selector("#set-add-pane", state="visible", timeout=5000)
    page.wait_for_selector("#set-add-list .vdir[data-cat=Arcade]", timeout=20000)
    check(page.is_visible("#set-ent-pane") and page.is_hidden("#sets-list"),
          "editor: on a laptop the tree sits beside the entries, the playlist list steps aside")
    page.click("#set-add-list .vdir[data-cat=Arcade]")
    page.wait_for_selector("#set-add-list .vrow:not([hidden])", timeout=20000)
    picks = [page.get_attribute(f"#set-add-list .vrow:not([hidden]) >> nth={i}", "data-path") for i in (2, 0, 1)]
    for p in picks:
        page.click(f"#set-add-list .vrow[data-path={json.dumps(p)}] .t")
    check(page.inner_text("#set-add-ticked") == "Add 3 ticked", f"editor: three ticked ({page.inner_text('#set-add-ticked')})")
    page.click("#set-add-ticked")
    page.wait_for_function("document.querySelector('#set-count').textContent.startsWith('3 ')", timeout=5000)
    marks = page.locator("#set-add-list .vrow:not([hidden]) i.inpl").count()
    check(entries(page) == picks and marks == 3 and page.inner_text("#set-add-ticked") == "Add 0 ticked",
          f"editor: added in the order ticked, ✓ on them in the tree ({marks})")
    # A whole folder.
    page.click("#set-add-list .vdir[data-cat=Arcade]")  # closed again
    page.wait_for_selector("#set-add-list .vdir[data-cat=Pixel_Art]", timeout=5000)
    page.click("#set-add-list .vdir[data-cat=Pixel_Art] input[type=checkbox]")
    pix = sorted(f"/gifs/Pixel_Art/{p.name}" for p in (CARD / "gifs" / "Pixel_Art").glob("*.gif"))
    page.wait_for_function(f"document.querySelector('#set-add-ticked').textContent === 'Add {len(pix)} ticked'", timeout=20000)
    page.click("#set-add-ticked")
    got = entries(page)
    check(sorted(got[3:]) == pix and len(got) == 3 + len(pix), f"editor: a folder's tick adds its {len(pix)} GIFs")
    # A search's results: every SNES Mario, from every folder.
    page.fill("#set-add-q", "mario")
    page.wait_for_selector("#set-add-chips .chip[data-platform=SNES]", timeout=60000)
    page.click("#set-add-chips .chip[data-platform=SNES]")
    page.wait_for_function("/^Add all [1-9]/.test(document.querySelector('#set-add-all').textContent)", timeout=20000)
    n = int(page.inner_text("#set-add-all").split()[2].replace(",", ""))
    want = sorted(f"/gifs/{p.parent.name}/{p.name}" for p in (CARD / "gifs").glob("*/*.gif")
                  if "mario" in p.name.lower() and re.match(r"^(?:(?:HALLOWEEN|XMAS)_)?SNES_", p.name, re.I))
    check(n == len(want), f"editor: 'mario' + SNES -> Add all {n} shown (the card has {len(want)})")
    folder = page.evaluate("document.querySelector('#set-add-list')._tree.rows.find(r => !r.path).cat")
    in_it = page.evaluate(f"document.querySelector('#set-add-list')._tree.rows.find(r => r.cat === {json.dumps(folder)} && !r.path).hits.length")
    page.click(f"#set-add-list .vdir[data-cat={json.dumps(folder)}]")
    page.wait_for_function(f"document.querySelector('#set-add-all').textContent === 'Add all {n - in_it} shown'", timeout=5000)
    check(True, f"editor: closing {folder} in the search leaves its {in_it} out of Add all ({n - in_it})")
    page.click(f"#set-add-list .vdir[data-cat={json.dumps(folder)}]")
    page.wait_for_function(f"document.querySelector('#set-add-all').textContent === 'Add all {n} shown'", timeout=5000)
    page.click("#set-add-all")
    before = len(got)
    got = entries(page)
    check(sorted(got[before:]) == want, f"editor: Add all adds the {len(want)} results")
    page.click("#set-add-all")
    t = last_toast(page, "ok")
    check(len(entries(page)) == len(got) and "0 added" in t and "already in it" in t, f"editor: adding them again adds none ('{t}')")
    # Thumbnails on the entries, in view only.
    in_view = IN_VIEW.replace("#lib-list", "#set-entries")
    page.wait_for_function(f"{in_view}.length >= 5 && {in_view}.every(r => r.querySelector('canvas.th[data-done]'))", timeout=20000)
    shot(page, "playlist-add", "laptop")
    page.click("#set-add-done")
    page.wait_for_selector("#set-add-pane", state="hidden", timeout=5000)
    # Reorder and remove.
    page.eval_on_selector("#set-entries", "e => { e.scrollTop = 0; }")
    page.wait_for_function("document.querySelector('#set-entries .vrow:not([hidden])')._i === 0", timeout=5000)
    page.focus("#set-entries .vrow:not([hidden]) >> nth=0 >> button.grip")
    page.keyboard.press("Alt+ArrowDown")
    order = entries(page)
    check(order[:2] == [got[1], got[0]], "editor: Alt+↓ moves the first entry down")
    page.hover("#set-entries .vrow:not([hidden]) >> nth=2")
    gone = order[2]
    page.click("#set-entries .vrow:not([hidden]) >> nth=2 >> button.rm")
    t = last_toast(page, "ok")
    check(gone not in entries(page) and len(entries(page)) == len(got) - 1 and "Undo" in t, f"editor: ✕ removes {gone.rsplit('/', 1)[1]}, Undo offered ('{t}')")
    page.click("#toasts .toast.ok >> nth=-1 >> button")
    check(entries(page) == order, "editor: Undo puts it back where it was")
    page.click("#set-entries .vrow:not([hidden]) >> nth=2 >> button.rm")
    order = entries(page)
    # A row's menu moves it.
    open_row_menu(page, "#set-entries", 0, via="more")
    check(page.is_disabled("#ov-menu #set-up") and page.is_disabled("#ov-menu #set-to-top") and page.is_enabled("#ov-menu #set-down"),
          "editor: the first row's menu has Move down, not Move up or to top")
    no_leaks(page, "playlists (row menu)")
    page.click("#ov-menu #set-down")
    check(entries(page)[:2] == [order[1], order[0]], "editor: Move down from the row's menu")
    open_row_menu(page, "#set-entries", 0, via="right-click")
    page.click("#ov-menu #set-to-end")
    m = entries(page)
    check(m[-1] == order[1] and len(m) == len(order), "editor: Move to end from the row's menu")
    page.eval_on_selector("#set-entries", "e => { e.scrollTop = 0; }")
    open_row_menu(page, "#set-entries", 1, via="more")
    page.click("#ov-menu #set-up")
    check(entries(page)[:2] == [m[1], m[0]], "editor: Move up from the row's menu")
    # Select: ticks on the rows, the chip, Picked to end.
    page.click("#set-select")
    page.wait_for_selector("#set-entries .vrow:not([hidden]) input[type=checkbox]")
    page.wait_for_timeout(800)  # (VList takes a tap within 0.7 s of the right-click above as a long press's end)
    m = entries(page)
    page.click("#set-entries .vrow:not([hidden]) >> nth=0 >> input[type=checkbox]")
    page.click("#set-entries .vrow:not([hidden]) >> nth=2 >> .t")
    chip = page.inner_text("#set-picked")
    check(chip.startswith("2 picked") and page.is_checked("#set-entries .vrow:not([hidden]) >> nth=2 >> input[type=checkbox]"),
          f"editor: Select ticks rows, the chip counts them ('{chip}')")
    page.click("#set-arrange")
    page.click("#set-end")
    want = [p for i, p in enumerate(m) if i not in (0, 2)] + [m[0], m[2]]
    check(entries(page) == want and page.is_hidden("#set-picked"), "editor: Picked to end, the chip gone with the picks")
    page.click("#set-select")
    check(page.locator("#set-entries .vrow:not([hidden]) input[type=checkbox]").count() == 0, "editor: Select again hides the ticks")
    # Shuffle, then Undo.
    m = entries(page)
    page.click("#set-arrange")
    page.click("#set-shuffle")
    page.click("#toasts .toast.ok >> nth=-1 >> button")
    check(entries(page) == m, "editor: Shuffle's Undo puts the order back")
    order = m
    page.fill("#set-name", "browse")
    page.click("#set-save")
    page.wait_for_selector("#sets-list [data-path='/sets/browse.txt']", timeout=30000)
    f = overlay / "sets" / "browse.txt"
    check(f.exists() and f.read_text().split("\n")[:-1] == order, f"editor: saved, sets/browse.txt holds the {len(order)} entries in order")
    no_leaks(page, "playlists (add)")
    # Leaving with a change not saved asks to save it (accepted: saved).
    asked = []
    page.on("dialog", lambda d: asked.append(d.message))
    page.hover("#set-entries .vrow:not([hidden]) >> nth=0")
    page.click("#set-entries .vrow:not([hidden]) >> nth=0 >> button.rm")
    order = entries(page)
    goto_view(page, "library")
    deadline = time.time() + 10
    while time.time() < deadline and f.read_text().split("\n")[:-1] != order:
        page.wait_for_timeout(100)
    check(asked == ["Save changes to “browse”?"] and f.read_text().split("\n")[:-1] == order,
          f"editor: leaving with a change asks to save it, and saves ({asked})")
    goto_view(page, "sets/edit")
    goto_view(page, "sets")
    check(len(asked) == 1, f"editor: nothing changed since, nothing asked ({asked})")
    # Undo after Save: the editor has the change back (not saved), the card keeps the save.
    goto_view(page, "sets/edit")
    before = entries(page)
    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
    page.hover("#set-entries .vrow:not([hidden]) >> nth=0")
    page.click("#set-entries .vrow:not([hidden]) >> nth=0 >> button.rm")
    page.click("#set-save")
    deadline = time.time() + 10
    while time.time() < deadline and f.read_text().split("\n")[:-1] != before[1:]:
        page.wait_for_timeout(100)
    # The file is written before the page has the answer: Undo once the
    # page counts it saved (its toast), or the save lands after the Undo.
    page.wait_for_selector("#toasts .toast.ok:has-text('Saved “browse”')", timeout=10000)
    page.click("#toasts .toast:has(button) >> nth=-1 >> button")
    is_dirty = page.evaluate("async () => (await import('./js/state.js')).dirty()")
    check(entries(page) == before and is_dirty and f.read_text().split("\n")[:-1] == before[1:],
          "editor: Undo after Save brings the GIF back, not saved, the card as saved")
    # Leaving then, and Cancel: put back, with an Undo that reopens the change.
    page.evaluate("() => { window.__confirm = window.confirm; window.confirm = () => false; }")
    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
    goto_view(page, "library")
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast')].some(t => t.textContent.includes('put back'))", timeout=5000)
    t = page.eval_on_selector_all("#toasts .toast", "els => els.map(e => e.textContent).find(t => t.includes('put back'))")
    check(entries(page) == before[1:] and f.read_text().split("\n")[:-1] == before[1:] and t == "Changes to “browse” put backUndo",
          f"editor: Cancel on the way out puts the playlist back as saved ('{t}')")
    page.click("#toasts .toast:has(button) >> nth=-1 >> button")
    page.wait_for_function("location.hash === '#sets/edit'", timeout=5000)
    check(entries(page) == before and f.read_text().split("\n")[:-1] == before[1:], "editor: its Undo reopens the editor with the change, still not saved")
    page.evaluate("() => { window.confirm = window.__confirm; }")
    page.click("#set-save")
    deadline = time.time() + 10
    while time.time() < deadline and page.evaluate("async () => (await import('./js/state.js')).dirty()"):
        page.wait_for_timeout(100)
    page.context.close()
    # The phone: one pane at a time.
    phone = new_page(browser, "phone", errors)
    phone.goto(base + "/#sets")
    phone.click("#sets-list [data-path='/sets/browse.txt'] button.pl")
    phone.wait_for_selector("#set-editor", state="visible", timeout=10000)
    phone.click("#set-add")
    phone.wait_for_selector("#set-add-list .vdir", timeout=20000)
    check(phone.is_hidden("#set-entries") and phone.is_visible("#set-add-list"), "editor [phone]: Add GIFs takes the entries' place")
    phone.click("#set-add-list .vdir[data-cat=Consoles]")
    phone.wait_for_selector("#set-add-list .vrow:not([hidden]) canvas.th[data-done]", timeout=20000)
    wide = phone.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check(wide <= 0, f"editor [phone]: no sideways scroll ({wide}px)")
    shot(phone, "playlist-add", "phone")
    phone.click("#set-add-done")
    phone.wait_for_selector("#set-entries", state="visible", timeout=5000)
    check(phone.is_hidden("#set-add-pane"), "editor [phone]: Done brings the entries back")
    phone.context.close()
    urllib.request.urlopen(urllib.request.Request(base + "/api/files/sets/browse.txt", method="DELETE"), timeout=30)


PLAYING = "(document.querySelector('#sets-list .tag.act')?.closest('button.pl').textContent || '')"


def rename_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Playlists' Rename… and Duplicate (js/sets.js), in a fresh browser: a
    playlist that is playing, has a favourite and is named by a schedule
    rule, renamed: its lines and favourite under the new name, the old ones
    gone, the display and the rule following it; then duplicated ("rn-b 2",
    the old one kept); a change of case alone. And Now's "Next:" line."""
    g = card_gifs()[:3]
    sets = overlay / "sets"
    put_text(base + "/api/sets/rn-a", g[0] + "\n" + g[1] + "\n")
    put_text(base + "/api/files/sets/rn-a.meta", render_meta_line(g[0], {"w": 3}) + "\n")
    rules = [{"days": [7], "from": "03:00", "to": "03:01", "set": "rn-a"}, {"days": [7], "from": "04:00", "to": "04:01", "set": "filelist.hall"}]
    put_json(base + "/api/schedule", {"rules": rules, "night": None})
    put_json(base + "/api/config", {"set": "rn-a"})
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#sets")
    page.wait_for_selector("#sets-list [data-path='/sets/rn-a.txt']", timeout=20000)
    page.evaluate("() => { window.prompt = () => 'rn-b'; }")
    sets_do(page, "/sets/rn-a.txt", "rename")
    page.wait_for_selector("#sets-list [data-path='/sets/rn-b.txt'] .tag.act", timeout=30000)
    t = last_toast(page, "ok")
    sched = get_json(base + "/api/schedule")
    check((sets / "rn-b.txt").read_text() == g[0] + "\n" + g[1] + "\n" and (sets / "rn-b.meta").read_text() == render_meta_line(g[0], {"w": 3}) + "\n"
          and not (sets / "rn-a.txt").exists() and not (sets / "rn-a.meta").exists(),
          f"rename: the lines and the favourite under the new name, the old ones gone ('{t}')")
    check(get_json(base + "/api/config")["set"] == "rn-b" and [r.get("set") for r in sched["rules"]] == ["rn-b", "filelist.hall"],
          f"rename: the display plays it under its new name, the schedule's rule follows ({sched['rules']})")
    no_leaks(page, "playlists (rename)")
    sets_do(page, "/sets/rn-b.txt", "duplicate")
    page.wait_for_selector("#sets-list [data-path='/sets/rn-b 2.txt']", timeout=30000)
    t = last_toast(page, "ok")
    check((sets / "rn-b 2.txt").read_text() == (sets / "rn-b.txt").read_text() and (sets / "rn-b 2.meta").exists()
          and get_json(base + "/api/config")["set"] == "rn-b", f"duplicate: 'rn-b 2' with its favourite, the one playing kept ('{t}')")
    page.evaluate("() => { window.prompt = () => 'RN-B 2'; }")
    sets_do(page, "/sets/rn-b 2.txt", "rename")
    page.wait_for_selector("#sets-list [data-path='/sets/RN-B 2.txt']", timeout=30000)
    names = sorted(p.name for p in sets.glob("*") if p.name.lower().startswith("rn-b"))
    check(names == ["RN-B 2.meta", "RN-B 2.txt", "rn-b.meta", "rn-b.txt"], f"rename: a change of case alone ({names})")
    # The one open in the editor: renamed, then a favourite there lands in the new name's file.
    page.click("#sets-list [data-path='/sets/rn-b.txt'] button.pl")
    page.wait_for_selector("#set-entries .vrow[data-path]", timeout=10000)
    page.evaluate("() => { window.prompt = () => 'rn-d'; }")
    sets_do(page, "/sets/rn-b.txt", "rename")
    page.wait_for_selector("#sets-list [data-path='/sets/rn-d.txt']", timeout=30000)
    page.wait_for_function("document.querySelector('#set-title').textContent === 'rn-d'", timeout=5000)
    page.wait_for_timeout(500)  # (the editor's overrides read again)
    open_row_menu(page, "#set-entries", 1, via="more")
    page.click("#ov-less")
    want = render_meta_line(g[0], {"w": 3}) + "\n" + render_meta_line(g[1], {"w": 0.5}) + "\n"
    deadline = time.time() + 10
    while time.time() < deadline and not ((sets / "rn-d.meta").exists() and (sets / "rn-d.meta").read_text() == want):
        page.wait_for_timeout(100)
    check((sets / "rn-d.meta").exists() and (sets / "rn-d.meta").read_text() == want and not (sets / "rn-b.meta").exists(),
          "rename: the open playlist's editor follows; an override then goes in the new name's file")
    # Now: what plays next, once the display has picked it.
    goto_view(page, "now")
    page.wait_for_function("document.querySelector('#now-next').textContent.startsWith(' · Next: ')", timeout=20000)
    nx = get_json(base + "/api/status")["now_playing"].get("next")
    check(nx in g[:2] and page.inner_text("#now-next").strip() != "· Next:", f"now: Next names what comes next ({nx}, '{page.inner_text('#now-next')}')")
    page.context.close()
    put_json(base + "/api/config", {"set": ""})
    put_json(base + "/api/schedule", {"rules": [], "night": None})
    for n in ("rn-d.txt", "rn-d.meta", "RN-B 2.txt", "RN-B 2.meta"):
        urllib.request.urlopen(urllib.request.Request(base + "/api/files/sets/" + urllib.parse.quote(n), method="DELETE"), timeout=30).close()


def target_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Into a chosen playlist (js/gifs.js targetMenu), in a fresh browser:
    the Library's Select, then "Add 3 to playlist ▾": the one playing first,
    the user's others with their counts, no card playlists, New playlist…;
    an existing one gains the GIFs not already in it (matched regardless of
    case), said in the toast, and the selection clears; None; Details' Add
    to playlist… into the one playing; New playlist… into the editor, its
    name focused, and the leave guard when it has none yet."""
    g = [p for p in card_gifs() if p.startswith("/gifs/Consoles/")][:5]  # (lib_row finds them by search)
    sets = overlay / "sets"
    put_text(base + "/api/sets/tm-a", g[0].upper() + "\n")
    put_text(base + "/api/sets/tm-b", g[4] + "\n")
    put_json(base + "/api/config", {"set": "tm-b"})
    page = new_page(browser, "laptop", errors)
    asked = []
    page.on("dialog", lambda d: asked.append(d.message))
    page.goto(base + "/#library")
    page.wait_for_selector("#lib-select", timeout=20000)
    # The Library done mounting (its first sync() labels the bar's button):
    # a selection there before that turns Select on, and the click below
    # would then turn it off and clear the picks.
    page.wait_for_function("document.querySelector('#lib-selbar b')?.textContent !== ''", timeout=20000)
    pick = f"async (ps) => {{ const {{ app }} = await import('./js/state.js'); ps.forEach((p) => app.selection.add(p)); }}"
    page.evaluate(pick, g[:3])
    page.click("#lib-select")
    check(page.inner_text("#lib-to-set") == "Add to playlist ▾" and page.inner_text("#lib-selbar b") == "3",
          f"target: the bar reads '{page.inner_text('#lib-selbar')}' on one row, Add to playlist ▾")
    sb = page.eval_on_selector_all("#lib-selbar > *", "els => els.filter(e => e.offsetParent).map(e => { const r = e.getBoundingClientRect(); return Math.round(r.top + r.height / 2); })")
    check(max(sb) - min(sb) <= 4, f"target: the selection bar is one row (its items' middles {sb})")
    page.click("#lib-to-set")
    page.wait_for_selector("#pl-target")
    page.wait_for_function("[...document.querySelectorAll('#pl-target [data-path] small')].every(s => s.textContent)", timeout=10000)
    items = page.eval_on_selector_all("#pl-target .mi", "els => els.map(e => [e.dataset.path || e.id, e.textContent])")
    check([i[0] for i in items][:2] == ["/sets/tm-b.txt", "/sets/tm-a.txt"] and items[0][1].startswith("Playing: tm-b") and items[1][1] == "tm-a 1"
          and items[-1] == ["pl-new", "New playlist…"] and not any(i[0].startswith("/filelist") for i in items),
          f"target: playing first, the others counted, no card playlists, New playlist… ({items})")
    check(page.inner_text("#pl-target .mh") == "Add 3 GIFs to", f"target: headed '{page.inner_text('#pl-target .mh')}'")
    no_leaks(page, "target menu")
    page.click("#pl-target [data-path='/sets/tm-a.txt']")
    t = last_toast(page, "ok")
    got = (sets / "tm-a.txt").read_text().split("\n")[:-1]
    check(got == [g[0].upper(), g[1], g[2]] and t == "2 added to “tm-a” · 1 already in it",
          f"target: tm-a gains the two not in it, case aside ('{t}', {got})")
    check(page.inner_text("#lib-selbar b") == "0" and page.is_visible("#lib-selbar") and page.is_disabled("#lib-to-set"),
          "target: the selection clears once added, Select stays on")
    page.evaluate(pick, g[:2])
    page.click("#lib-sel-more")
    page.click("#lib-none")
    left = page.evaluate("async () => (await import('./js/state.js')).app.selection.size")
    check(left == 0 and page.inner_text("#lib-selbar b") == "0" and page.is_visible("#lib-selbar"), "target: None unpicks, Select stays on")
    page.click("#lib-sel-done")
    # Details: into the one playing.
    lib_row(page, g[3])
    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
    page.click("#lib-d-add")
    page.wait_for_selector("#pl-target")
    check(page.inner_text("#pl-target .mh") == "Add it to", "target: Details' menu is for the one GIF")
    page.click("#pl-target [data-path='/sets/tm-b.txt']")
    t = last_toast(page, "ok")
    check((sets / "tm-b.txt").read_text().split("\n")[:-1] == [g[4], g[3]], f"target: Details adds it to the playlist playing ('{t}')")
    # New playlist…: the editor, the name first; leaving with no name asks,
    # cannot save, and stays.
    page.evaluate(pick, g[:2])
    page.click("#lib-select")
    page.click("#lib-to-set")
    page.click("#pl-target #pl-new")
    page.wait_for_function("location.hash === '#sets/edit'")
    page.wait_for_function("document.activeElement && document.activeElement.id === 'set-name'", timeout=5000)
    check(entries(page) == g[:2], "target: New playlist… opens the editor with them, its name focused")
    page.evaluate("location.hash = '#library'")
    t = last_toast(page, "bad")
    page.wait_for_function("location.hash === '#sets/edit'", timeout=5000)
    check(asked == ["Save changes to “New playlist”?"] and "name" in t, f"target: leaving it unnamed asks, can't save, stays ({asked}, '{t}')")
    page.fill("#set-name", "tm-c")
    page.click("#set-save")
    page.wait_for_selector("#sets-list [data-path='/sets/tm-c.txt']", timeout=30000)
    # The one open in the editor is marked, and gains them there too.
    goto_view(page, "library")
    if page.is_visible("#lib-selbar"):
        page.click("#lib-sel-done")  # (Select stayed on from before)
    page.evaluate(pick, [g[2]])
    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
    page.click("#lib-select")
    page.click("#lib-to-set")
    page.wait_for_selector("#pl-target [data-path='/sets/tm-c.txt'] .tag")
    check(page.inner_text("#pl-target [data-path='/sets/tm-c.txt'] .tag") == "Editing", "target: the playlist open in the editor is marked")
    page.click("#pl-target [data-path='/sets/tm-c.txt']")
    last_toast(page, "ok")
    check(entries(page) == g[:3] and (sets / "tm-c.txt").read_text().split("\n")[:-1] == g[:3], "target: the editor's copy gains it too")
    # Into the open playlist while it has changes not saved, then Cancel on
    # the way out: the change goes, the GIF added stays.
    page.evaluate("async () => { const { app } = await import('./js/state.js'); app.draft.paths.splice(0, 1); }")
    if page.is_visible("#lib-selbar"):
        page.click("#lib-sel-done")
    page.evaluate(pick, [g[3]])
    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
    page.click("#lib-select")
    page.click("#lib-to-set")
    page.click("#pl-target [data-path='/sets/tm-c.txt']")
    last_toast(page, "ok")
    goto_view(page, "sets/edit")
    page.evaluate("() => { window.__confirm = window.confirm; window.confirm = () => false; }")
    goto_view(page, "sets")
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast')].some(t => t.textContent.includes('put back'))", timeout=5000)
    page.evaluate("() => { window.confirm = window.__confirm; }")
    check(entries(page) == g[:4] and (sets / "tm-c.txt").read_text().split("\n")[:-1] == g[:4],
          f"target: an add into an editor with changes, then Cancel, keeps the GIF added ({entries(page)})")
    goto_view(page, "sets/edit")
    goto_view(page, "sets")
    check(len(asked) == 1, f"target: nothing to save after that ({asked})")
    page.context.close()
    put_json(base + "/api/config", {"set": ""})
    for n in ("tm-a", "tm-b", "tm-c"):
        urllib.request.urlopen(urllib.request.Request(base + f"/api/files/sets/{n}.txt", method="DELETE"), timeout=30).close()


def open_builder(page: Page) -> None:
    """Playlists: Add by filter, the sheet over the editor (a new playlist
    when none is open)."""
    if not page.is_visible("#set-build"):
        page.click("#sets-new")
    page.click("#set-build")
    page.wait_for_selector("#builder", timeout=5000)
    page.wait_for_function("document.querySelectorAll('#b-plats .chip').length > 0 || document.querySelector('#b-count').textContent", timeout=30000)


def build_smoke_set(page: Page) -> int:
    goto_view(page, "sets")
    page.click("#sets-new")
    page.wait_for_function("location.hash === '#sets/edit' && document.querySelector('#set-title').textContent === 'New playlist'", timeout=5000)
    page.wait_for_selector("#set-editor", state="visible", timeout=5000)
    check(page.is_visible("#set-name") and page.locator("#set-empty:not([hidden])").count() == 1,
          "playlists: + New playlist opens an empty editor with a Name field and a hint")
    open_builder(page)
    # The base-playlist select fills when the root listing answers, which a
    # busy device can do late; "Add 0 GIFs" before that is not a count.
    page.wait_for_function("document.querySelectorAll('#b-base option').length > 0", timeout=30000)
    for p in ("MD", "SNES"):
        page.click(f"#b-plats [data-platform={p}]")
    page.wait_for_function("/^Add [1-9][\\d,]* GIFs?$/.test(document.querySelector('#b-append').textContent)"
                           " && document.querySelector('#b-use').textContent.startsWith('Replace with ')", timeout=30000)
    page.click("#b-use")
    page.wait_for_selector("#builder", state="detached", timeout=5000)
    page.wait_for_function("/^[1-9]/.test(document.querySelector('#set-count').textContent)")
    page.fill("#set-name", "smoke")
    page.click("#set-save")
    page.wait_for_selector("#sets-list [data-path='/sets/smoke.txt']", timeout=30000)
    return int(page.inner_text("#set-count").split()[0].replace(",", ""))


def expected_md_snes() -> list[str]:
    # The tag parser's platform is the first token (after an optional
    # HALLOWEEN_/XMAS_ season prefix) for these two; that is all this needs.
    lines = [l.rstrip() for l in (CARD / "filelist.txt").read_text(encoding="utf-8-sig").split("\n") if l.strip()]
    pat = re.compile(r"^(?:(?:HALLOWEEN|XMAS)_)?(MD|SNES)_", re.I)
    return [l for l in lines if pat.match(l.rsplit("/", 1)[1])]


def post_json(url: str, obj) -> dict:
    req = urllib.request.Request(url, data=json.dumps(obj).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


# synth::SENT: the path the editor's Formula plays as, held in memory
# (POST /api/play/formula, the compiled bytes as the body).
SENT = "@formula:~sent"


def sent_play(r) -> dict:
    """A Show on panel request (POST /api/play/formula?…): its query
    (`live`, `over` as booleans, the sliders) and the body's length."""
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.url).query))
    return {**q, "live": q.pop("live", None) == "1", "over": q.pop("over", None) == "1", "size": len(r.post_data_buffer or b"")}


def post_bytes(url: str, body: bytes) -> dict:
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/octet-stream"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def put_json(url: str, obj) -> dict:
    req = urllib.request.Request(url, data=json.dumps(obj).encode(), method="PUT",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def get_text(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode()


def put_text(url: str, text: str) -> dict:
    req = urllib.request.Request(url, data=text.encode(), method="PUT")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


# --- Per-GIF overrides: opendmd_core::overrides, mirrored for expectations ---

def fmt_override_decimal(v: float) -> str:
    """overrides::push_decimal: rounded to 3 places, trailing zeros dropped."""
    milli = int(max(float(v), 0.0) * 1000.0 + 0.5)
    whole, frac = divmod(milli, 1000)
    if frac == 0:
        return str(whole)
    f = f"{frac:03d}".rstrip("0")
    return f"{whole}.{f}"


def render_meta_line(path: str, ov: dict) -> str:
    """The canonical `.meta` line for one GIF: fields in order w,
    dwell/dwell_x, loops (overrides::render_fields)."""
    parts = [path]
    if "w" in ov:
        parts.append(f"w={fmt_override_decimal(ov['w'])}")
    if "dwell" in ov:
        parts.append(f"dwell={ov['dwell']}")
    elif "dwell_x" in ov:
        parts.append(f"dwell={fmt_override_decimal(ov['dwell_x'])}x")
    if "loops" in ov:
        parts.append(f"loops={ov['loops']}")
    return "\t".join(parts)


def settle(base: str, n: int) -> None:
    """Wait for the playlist in play to be reindexed with `n` overrides."""
    deadline = time.time() + 10
    while time.time() < deadline and ((st := get_json(base + "/api/status"))["overrides"] != n or st.get("index_state") == "building"):
        time.sleep(0.1)
    time.sleep(0.5)


def now_fav_checks(page: Page, base: str, overlay: Path) -> None:
    """Now's ♥ (the mock paused): the GIF on screen a favourite (the tag
    `favourite`, and w=3 in the playlist playing, as Details' heart does),
    and off again.
    Automatic preparing is off meanwhile: a long pause would let the mock's
    builder run and change what the cache checks later expect."""
    put_json(base + "/api/config", {"auto_prepare": "off"})
    page.wait_for_selector("#now-fav:not([hidden])", timeout=10000)
    path = page.text_content("#now-path")
    tip = page.get_attribute("#now-fav", "title")
    check(page.inner_text("#now-fav") == "♡" and tip == "Make it a favourite" and page.get_attribute("#now-fav", "aria-pressed") == "false",
          f"now fav: ♡ for {path.rsplit('/', 1)[-1]} ({tip!r})")
    page.click("#now-fav")
    # ♥ and aria-pressed in one look, as the click left them: the save
    # reindexes the playlist, and the panel moving on to the next GIF then
    # (right) puts ♡ back before the overrides are read below.
    page.wait_for_function("(b => b.textContent === '♥' && b.getAttribute('aria-pressed') === 'true')(document.querySelector('#now-fav'))")
    r = wait_overrides(base, "", 1)
    check(r["overrides"] == [{"path": path, "w": 3}], f"now fav: ♥ (pressed) -> GET /api/overrides?set= {r['overrides']}")
    tg = wait_tags(overlay, lambda t: "favourite" in t.get(path, ""))
    check("favourite" in tg.get(path, ""), f"now fav: ♥ is the tag favourite too ({tg.get(path)!r})")
    # The save reindexes the playlist, which can move the mock on: back to the GIF.
    settle(base, 1)
    if get_json(base + "/api/status")["now_playing"]["path"] != path:
        post_json(base + "/api/play", {"path": path})
    page.wait_for_function(f"document.querySelector('#now-path').textContent === {json.dumps(path)} && document.querySelector('#now-fav').textContent === '♥'", timeout=10000)
    page.click("#now-fav")
    page.wait_for_function("document.querySelector('#now-fav').textContent === '♡'")
    deadline = time.time() + 10
    while time.time() < deadline and get_json(base + "/api/overrides?set=")["overrides"]:
        time.sleep(0.1)
    check(not get_json(base + "/api/overrides?set=")["overrides"], "now fav: ♡ again -> no overrides left")
    # Clicked while the list is still being read (slowed here): the others survive.
    # (The last two of the playlist: the reindex the seeding causes may move what is on screen.)
    # An earlier build's `never` line (a GIF once hidden) is no override at all.
    *_, retired, a, b = card_gifs()
    others = [a, b]
    seeded = [{"path": others[0], "w": 0.5}, {"path": others[1], "loops": 3}]
    put_text(base + "/api/files/filelist.meta", f"{retired}\tnever\n" + "".join(render_meta_line(o["path"], o) + "\n" for o in seeded))
    settle(base, 2)
    check(get_json(base + "/api/overrides?set=")["overrides"] == seeded, "now fav: an old `never` line is skipped")
    path = get_json(base + "/api/status")["now_playing"]["path"]
    goto_view(page, "library")
    page.evaluate("import('./js/state.js').then(({ app }) => { const f = app.src.overrides.bind(app.src); app.src._ov = f; app.src.overrides = (s) => new Promise((r) => setTimeout(r, 2500)).then(() => f(s)); })")
    page.evaluate("location.hash = '#now'")
    page.wait_for_function(f"document.querySelector('#now-path').textContent === {json.dumps(path)}", timeout=2000)
    page.click("#now-fav")
    page.wait_for_function("document.querySelector('#now-fav').textContent === '♥'")
    r = wait_overrides(base, "", 3)
    got = sorted(r["overrides"], key=lambda o: o["path"])
    check(got == sorted(seeded + [{"path": path, "w": 3}], key=lambda o: o["path"]), f"now fav: a click during the read keeps the others ({got})")
    page.evaluate("import('./js/state.js').then(({ app }) => { app.src.overrides = app.src._ov; })")
    settle(base, 3)
    if get_json(base + "/api/status")["now_playing"]["path"] != path:
        post_json(base + "/api/play", {"path": path})
    page.wait_for_function(f"document.querySelector('#now-path').textContent === {json.dumps(path)} && document.querySelector('#now-fav').textContent === '♥'", timeout=10000)
    page.click("#now-fav")
    page.wait_for_function("document.querySelector('#now-fav').textContent === '♡'")
    deadline = time.time() + 10  # its save landed (two left), then the file goes
    while time.time() < deadline and len(get_json(base + "/api/overrides?set=")["overrides"]) != 2:
        time.sleep(0.1)
    page.wait_for_timeout(500)
    req = urllib.request.Request(base + "/api/files/filelist.meta", method="DELETE")
    urllib.request.urlopen(req, timeout=30).close()
    deadline = time.time() + 10
    while time.time() < deadline and get_json(base + "/api/overrides?set=")["overrides"]:
        time.sleep(0.1)
    put_json(base + "/api/config", {"auto_prepare": "idle"})


def setvalue_of(manifest: str) -> str:
    """The `set` value of the playlist at status `manifest` (js/state.js setValue)."""
    p = manifest.replace("/sdcard", "")
    n = p.rsplit("/", 1)[1]
    return n[:-4] if p.startswith("/sets/") else "" if n == "filelist.txt" else n


def playlist_meta_path(set_value: str) -> str:
    """The overrides file of the playlist `set_value` (js/overrides.js fileFor)."""
    p = "/filelist.txt" if not set_value else "/" + set_value if set_value.startswith("filelist.") else f"/sets/{set_value}.txt"
    return (p[:-4] if p.endswith(".txt") else p) + ".meta"


def wait_overrides(base: str, set_value: str, n: int, timeout_s: float = 10) -> dict:
    """Poll GET /api/overrides?set= until it holds at least `n` entries (the
    Overrides class saves one write at a time, in the background)."""
    deadline = time.time() + timeout_s
    r = {"set": set_value, "playlist": "", "overrides": []}
    while time.time() < deadline:
        r = get_json(base + "/api/overrides?set=" + urllib.parse.quote(set_value, safe=""))
        if len(r["overrides"]) >= n:
            return r
        time.sleep(0.1)
    return r


def open_row_menu(page: Page, list_sel: str, idx: int, via: str = "more") -> None:
    """Open the overrides menu for the row at `idx` among the currently
    rendered (unhidden, pooled) rows of a VList -- its "…" button, or a
    right-click on the row itself."""
    row = f"{list_sel} .vrow:not([hidden]) >> nth={idx}"
    # A row re-rendered between press and release (the overrides loading)
    # swallows the click: try again once.
    for attempt in range(2):
        if via == "more":
            page.click(f"{row} >> button.more")
        else:
            page.click(row, button="right")
        try:
            page.wait_for_selector("#ov-menu", timeout=5000 if attempt == 0 else 30000)
            return
        except PlaywrightTimeoutError:
            if attempt:
                raise


def row_path(page: Page, list_sel: str, idx: int) -> str:
    return page.get_attribute(f"{list_sel} .vrow:not([hidden]) >> nth={idx}", "data-path")


def cache_ready(base: str, timeout_s: float = 60) -> dict:
    """GET /api/cache until it stops counting."""
    deadline = time.time() + timeout_s
    r = get_json(base + "/api/cache")
    while r["state"] != "ready" and time.time() < deadline:
        time.sleep(0.5)
        r = get_json(base + "/api/cache")
    return r


def wait_cache_line(page: Page, text: str, timeout_ms: int = 60000) -> str:
    page.wait_for_function(f"document.querySelector('#pc-count').textContent.startsWith({json.dumps(text)})", timeout=timeout_ms)
    return page.inner_text("#pc-count")


AUTO_KEYS = ["mode", "state", "reason", "policy", "session", "failed", "avg_full_s", "avg_drip_s", "eta_s", "current"]


def auto_fields(base: str, what: str) -> dict:
    """/api/cache's `auto` and /api/status's `cache`, keys in order."""
    r = get_json(base + "/api/cache")
    a = r.get("auto") or {}
    check(list(r)[-1:] == ["auto"] and list(a) == AUTO_KEYS, f"{what}: /api/cache auto {a}")
    c = get_json(base + "/api/status").get("cache") or {}
    check(list(c) == ["state", "prepared", "total"] and c["state"] in ("idle", "running", "paused", "done"),
          f"{what}: /api/status cache {c}")
    return a


def wait_auto_text(page: Page, pattern: str, timeout_ms: int = 20000) -> str:
    page.wait_for_function(f"new RegExp({json.dumps(pattern)}).test(document.querySelector('#pc-auto').textContent)", timeout=timeout_ms)
    return page.inner_text("#pc-auto")


# --- Looks ------------------------------------------------------------------------

AMBER_PIXELS = """(sel) => {
    const c = document.querySelector(sel);
    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    let bright = 0, bad = 0;
    for (let i = 0; i < d.length; i += 4) {
        if (Math.max(d[i], d[i+1], d[i+2]) <= 80) continue;
        bright++;
        if (!(d[i] > d[i+1] && d[i+1] > d[i+2])) bad++;
    }
    return { bright, bad };
}"""

def amber_until(page: Page, cond: str, timeout: int = 10000) -> dict:
    """AMBER_PIXELS of the Now preview once `cond` (over `r`) holds, or as
    it is when `timeout` ms pass (the check after it then fails)."""
    try:
        page.wait_for_function(f"(r => {cond})(({AMBER_PIXELS})('#now-panel'))", timeout=timeout)
    except PlaywrightTimeoutError:
        pass
    return page.evaluate(AMBER_PIXELS, "#now-panel")


# A Preview built on a detached 128 px canvas (scale 1, flat: its pixels are the
# panel's), showing `path` after `look`; the 128x32 RGBA bytes as a list.
WASM_CANVAS = """async ([path, look]) => {
    const m = (await import('./js/web.js')).default;  // the app's instance (js/wasm.js)
    const o = document.createElement('canvas');
    o.width = 128;
    const p = new m.Preview(o, 2.2, 1, 0.22, true);
    p.setTransition('none', 400);
    p.setDisplay(look, 'off');
    p.load(path, new Uint8Array());
    p.frame();
    const d = o.getContext('2d').getImageData(0, 0, 128, 32).data;
    p.free();
    return Array.from(d);
}"""


def put_status(url: str, obj) -> int:
    """PUT /api/config and return the HTTP status (200 or the error's)."""
    try:
        put_json(url + "/api/config", obj)
        return 200
    except urllib.error.HTTPError as e:
        return e.code


def look_validation(base: str) -> None:
    for bad in ({"look": "purple"}, {"glow": "medium"}, {"attract": "text:"}, {"attract": "bogus"},
                {"attract": "clock"}, {"attract": "text:Hello"}):
        check(put_status(base, bad) == 400, f"settings: {bad} refused (400)")


def save_look(page: Page, base: str, look: str, glow: str) -> None:
    """Settings -> Playback: choose a look and glow (saved as chosen); status
    and config must report them."""
    goto_view(page, "settings/look")
    page.wait_for_selector("#st-look", timeout=20000)
    page.select_option("#st-look", look)
    page.select_option("#st-glow", glow)
    cfg = wait_config(base, lambda c: c.get("look") == look and c.get("glow") == glow)
    deadline = time.time() + 10
    st = get_json(base + "/api/status")
    while (st.get("look"), st.get("glow")) != (look, glow) and time.time() < deadline:
        time.sleep(0.2)
        st = get_json(base + "/api/status")
    check((cfg.get("look"), cfg.get("glow")) == (look, glow) and (st.get("look"), st.get("glow")) == (look, glow),
          f"settings: chosen (saved as changed) -> look {look}, glow {glow} in /api/config and /api/status "
          f"({st.get('look')}, {st.get('glow')}, glow_held {st.get('glow_held')})")


def look_checks(page: Page, base: str, mock: bool) -> None:
    """The Playback card's look and glow selects, their API validation, and
    the Now preview wearing the look. Leaves the original values saved."""
    goto_view(page, "settings/look")
    page.wait_for_selector("#st-look", timeout=20000)
    opts = page.eval_on_selector_all("#st-look option", "els => els.map(e => [e.value, e.textContent])")
    check(opts == [["colour", "Full colour"], ["amber", "Amber"], ["red", "Red"], ["green", "Green"], ["blue", "Blue"], ["white", "White"]],
          f"settings: #st-look options {opts}")
    check(page.eval_on_selector_all("#st-glow option", "els => els.map(e => e.value)") == ["off", "short", "long"],
          "settings: #st-glow options off/short/long")
    cfg0 = get_json(base + "/api/config")
    st0 = get_json(base + "/api/status")
    # (No look_formula_name, look_blend or look_amount: the Formula's own
    # `name` and `look` lines say them, formula-apps F2.)
    check(list(cfg0)[-17:] == ["attract", "look", "glow", "look_formula", "boot_show", "boot_formula",
                              "panel_sync", "panel_split", "formula_jit", "formula_arena", "api_key_set", "lat", "lon",
                              "panel", "panel_now", "panel_next", "panel_trial_s"]
          and not {"look_formula_name", "look_blend", "look_amount", "formula_keep"} & set(cfg0),
          f"config: attract/look/glow/look_formula/boot_show/boot_formula/panel_sync/panel_split/"
          f"formula_jit/formula_arena/api_key_set/lat/lon, then the panel keys, end the object; no formula_keep ({list(cfg0)[-17:]})")
    # The mock's config is the firmware's (http.rs settings_json's keys; the
    # mock's panel keys are the panel-timing card's).
    fw = re.findall(r'"(\w+)":', "".join(re.findall(r'r#"(.*?)"#', (REPO / "firmware/src/http.rs").read_text().split("fn settings_json", 1)[1].split("\n}\n", 1)[0])))
    mock_keys = set(cfg0) - {"panel", "panel_now", "panel_next", "panel_trial_s"}
    check(len(fw) > 20 and set(fw) == mock_keys and "look_formula" in fw,
          f"config: the mock's keys are the firmware's settings_json ({len(fw)}; only in the firmware {sorted(set(fw) - mock_keys)}, only in the mock {sorted(mock_keys - set(fw))})")
    # (As http.rs status_json's last line: scan, then display.)
    check(list(st0)[-10:] == ["look", "glow", "glow_held", "formula_look", "boot_formula", "max_brightness",
                              "brightness_safe_max", "safe_start_until", "scan", "display"] and "attract_live" not in st0,
          f"status: look/glow/glow_held/formula_look/boot_formula/max_brightness/brightness_safe_max/safe_start_until/scan/display"
          f" end the object, no attract_live ({list(st0)[-10:]})")
    ssu = st0["safe_start_until"]
    check(ssu is None or (isinstance(ssu, int) and ssu >= st0["uptime_secs"] - 1),
          f"status: safe_start_until is null or an uptime not yet passed ({ssu}, uptime {st0['uptime_secs']})")
    check(page.input_value("#st-look") == cfg0["look"] and page.input_value("#st-glow") == cfg0["glow"],
          f"settings: the selects show the config ({cfg0['look']}, {cfg0['glow']})")
    look_validation(base)
    orig = (cfg0["look"], cfg0["glow"])
    try:
        save_look(page, base, "amber", "short")
        st = get_json(base + "/api/status")
        if mock:
            check(st["glow_held"] == 12288 or st["paused"], f"status: glow short while playing holds 12288 B ({st['glow_held']})")
        goto_view(page, "now")
        wait_lit(page, "#now-panel", "now (amber)")
        # (Until the preview has drawn in the new look, not a fixed while.)
        r = amber_until(page, "r.bright > 100 && r.bad === 0")
        check(r["bright"] > 100 and r["bad"] == 0,
              f"now: the preview wears amber (every one of {r['bright']} bright pixels has r > g > b; {r['bad']} do not)")
        shot(page, "now-amber", "laptop")
        # The tint is the page's (look), never a re-render of the file: colour restores it.
        save_look(page, base, "colour", "off")
        st = get_json(base + "/api/status")
        check(st["glow_held"] == 0, f"status: glow off holds nothing ({st['glow_held']})")
        goto_view(page, "now")
        r = amber_until(page, "r.bad > 0")
        check(r["bad"] > 0, f"now: back to full colour, the preview is no longer amber ({r['bad']} pixels off-hue)")
    finally:
        if (get_json(base + "/api/config")["look"], get_json(base + "/api/config")["glow"]) != orig:
            put_json(base + "/api/config", {"look": orig[0], "glow": orig[1]})
    cfg = get_json(base + "/api/config")
    check((cfg["look"], cfg["glow"]) == orig, f"settings: look/glow left as found {orig}")
    no_leaks(page, "settings (look)")
    goto_view(page, "now")


BOOT_CARD = "@boot?len=card&v=0.3.0&ip=192.0.2.69&note=Insert%20a%20microSD%20card"


def boot_checks(page: Page, base: str, mock: bool) -> None:
    """Settings -> Start-up (js/boot.js, imported by the view): the select and
    its round trip through /api/config (short -> full -> back), boot_show's
    validation, and the previews of the show and the no-card screen drawn in
    the page. On the mock, POST /api/play of @boot plays it as "Startup"."""
    goto_view(page, "settings/look")
    page.wait_for_selector("#st-boot", timeout=20000)
    opts = page.eval_on_selector_all("#st-boot option", "els => els.map(e => [e.value, e.textContent])")
    check(opts == [["off", "Off"], ["short", "Short"], ["full", "Full"]], f"settings: #st-boot options {opts}")
    cfg0 = get_json(base + "/api/config")
    orig = cfg0.get("boot_show")
    check(orig in ("off", "short", "full") and page.input_value("#st-boot") == orig,
          f"settings: #st-boot shows the config's boot_show ({orig})")
    for bad in ({"boot_show": "long"}, {"boot_show": ""}, {"boot_show": 2}):
        check(put_status(base, bad) == 400, f"settings: {bad} refused (400)")
    check(get_json(base + "/api/config")["boot_show"] == orig, "settings: a refused boot_show changed nothing")
    other = "full" if orig != "full" else "short"
    try:
        page.select_option("#st-boot", other)
        deadline = time.time() + 10
        while get_json(base + "/api/config")["boot_show"] != other and time.time() < deadline:
            time.sleep(0.2)
        check(get_json(base + "/api/config")["boot_show"] == other, f"settings: start-up {other} saved as chosen")
        page.select_option("#st-boot", orig)
        deadline = time.time() + 10
        while get_json(base + "/api/config")["boot_show"] != orig and time.time() < deadline:
            time.sleep(0.2)
    finally:
        if get_json(base + "/api/config")["boot_show"] != orig:
            put_json(base + "/api/config", {"boot_show": orig})
    check(get_json(base + "/api/config")["boot_show"] == orig, f"settings: boot_show left as found ({orig})")
    # The show, previewed: lit, and moving (two samples differ).
    page.select_option("#st-boot", "short")
    page.click("#st-boot-preview")
    wait_lit(page, "#st-boot-panel", "settings: start-up preview")
    a = canvas_sum(page, "#st-boot-panel")
    page.wait_for_timeout(300)
    check(a != canvas_sum(page, "#st-boot-panel"), "settings: the start-up preview moves")
    page.click("#st-boot-nocard")
    wait_lit(page, "#st-boot-panel", "settings: no-card screen preview")
    page.select_option("#st-boot", orig)
    wait_config(base, lambda c: c["boot_show"] == orig)
    # Start-up: the built-in name first, the config's choice shown.
    page.wait_for_function("document.querySelectorAll('#st-boot-formula option').length > 5", timeout=20000)
    first = page.eval_on_selector("#st-boot-formula option", "o => [o.value, o.textContent]")
    groups = page.eval_on_selector_all("#st-boot-formula optgroup", "els => els.map(e => e.label)")
    bf0 = get_json(base + "/api/config").get("boot_formula")
    check(first == ["", "OpenDMD (built in)"] and "Bundled Formulas" in groups and isinstance(bf0, str)
          and (bf0 != "" or page.input_value("#st-boot-formula") == ""),
          f"settings: Start-up offers OpenDMD (built in) first, then the Formulas ({first}, {groups}; boot_formula {bf0!r})")
    if mock:
        for bad, code in (({"boot_formula": "starfield"}, 400), ({"boot_formula": 3}, 400), ({"boot_formula": "@formula?psb=" + "A" * 3000}, 413)):
            check(put_status(base, bad) == code, f"settings: boot_formula {str(bad)[:40]} refused ({code})")
        check(get_json(base + "/api/config")["boot_formula"] == bf0, "settings: a refused boot_formula changed nothing")
        star = page.eval_on_selector_all("#st-boot-formula optgroup[label='Bundled Formulas'] option", "els => els.filter(e => e.textContent == 'Starfield').map(e => e.value)")
        page.select_option("#st-boot-formula", star[0])
        wait_config(base, lambda c: c["boot_formula"] == "@formula:starfield")
        check(get_json(base + "/api/config")["boot_formula"] == "@formula:starfield", "settings: Start-up Starfield saved by its name")
        page.select_option("#st-boot", "short")
        wait_config(base, lambda c: c["boot_show"] == "short")
        page.click("#st-boot-preview")
        page.wait_for_timeout(400)
        wait_lit(page, "#st-boot-panel", "settings: the start-up Formula's preview")
        a = canvas_sum(page, "#st-boot-panel")
        page.wait_for_timeout(300)
        check(a != canvas_sum(page, "#st-boot-panel"), "settings: the start-up Formula's preview moves")
        shot(page, "settings-boot-formula", "laptop")
        page.select_option("#st-boot-formula", "")
        wait_config(base, lambda c: c["boot_formula"] == "")
        page.select_option("#st-boot", orig)
        wait_config(base, lambda c: c["boot_show"] == orig)
        check(get_json(base + "/api/config")["boot_formula"] == "", "settings: Start-up back to OpenDMD (built in)")
    shot(page, "settings-boot", "laptop")
    if mock:
        post_json(base + "/api/play", {"path": BOOT_CARD})
        st = get_json(base + "/api/status")
        check(st["now_playing"]["path"] == BOOT_CARD and st["now_playing"]["title"] == "Startup",
              f"play: @boot plays as 'Startup' ({st['now_playing']['path']}, {st['now_playing']['title']})")
        post_json(base + "/api/skip", {})
    no_leaks(page, "settings (start-up)")
    goto_view(page, "now")


def power_checks(page: Page, base: str) -> None:
    """Settings -> Power (js/power.js): the ceiling, its 400s, the slider and
    the warning. Mock only (it writes brightness and max_brightness, and puts
    them back)."""
    def cfg():
        return get_json(base + "/api/config")

    def at(sel):
        # Brightness and its maximum are on Panel (`look`): open the tab first.
        t = "look"
        if not page.locator(f"#st-tab-{t}").count():
            page.click(f"#st-tabs [data-tab={t}]")
            page.wait_for_selector(f"#st-tab-{t}", timeout=10000)
        return sel

    def slider_max():
        return int(page.eval_on_selector(at("#st-brightness"), "e => e.dataset.ceiling"))

    def reload_settings():
        # The page reads the config once; a PUT made behind its back needs a reload.
        goto_view(page, "settings/look")
        page.reload()
        page.wait_for_selector(at("#st-maxbright"), state="attached", timeout=20000)

    orig = cfg()
    safe = get_json(base + "/api/status")["brightness_safe_max"]
    st = get_json(base + "/api/status")
    check(st["max_brightness"] == orig["max_brightness"] and isinstance(safe, int),
          f"power: status carries max_brightness {st['max_brightness']} and brightness_safe_max {safe}")
    try:
        put_json(base + "/api/config", {"max_brightness": safe, "brightness": 100})
        reload_settings()
        check(slider_max() == safe, f"power: the brightness slider's ceiling is {safe} (follows max_brightness)")
        page.eval_on_selector(at("#st-brightness"), "e => { e.value = 255; e.dispatchEvent(new Event('input')); }")
        check(int(page.input_value(at("#st-brightness"))) == safe, "power: the slider stops at the ceiling")
        page.eval_on_selector(at("#st-brightness"), "e => { e.value = 100; e.dispatchEvent(new Event('input')); }")
        wait_config(base, lambda c: c["brightness"] == 100)
        check(page.input_value(at("#st-maxbright")) == str(safe), "power: the control shows max_brightness")
        check(not page.is_visible(at("#st-maxbright-warn")), "power: no warning at the tested limit")
        text = page.get_attribute(at("#st-maxbright-note .q"), "title") or ""
        check(f"Above {safe} the panel can reset" in text and "especially on white screens" in text,
              "power: the explanation names the safe value")
        for jargon in ("brownout", "NVS", "rail"):
            check(jargon not in text, f"power: no jargon ({jargon})")
        # Refusals: nothing changes.
        r = put_status(base, {"brightness": safe + 1})
        check(r == 400, f"power: brightness above max is a 400 ({r})")
        c = cfg()
        check(c["brightness"] == 100 and c["max_brightness"] == safe, "power: a refused brightness changed nothing")
        req = urllib.request.Request(base + "/api/config", data=json.dumps({"brightness": 200}).encode(),
                                     method="PUT", headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req)
            msg = ""
        except urllib.error.HTTPError as e:
            msg = e.read().decode()
        check(f"brightness 200 is above the maximum {safe}; raise Maximum brightness first" in msg,
              f"power: the 400 says what to do ({msg.strip()})")
        for bad in (15, 0, 256, 1000):
            check(put_status(base, {"max_brightness": bad}) == 400, f"power: max_brightness {bad} is a 400")
        check(put_status(base, {"max_brightness": 150, "brightness": 151}) == 400,
              "power: brightness is judged against the same request's max")
        check(cfg()["max_brightness"] == safe, "power: refused maximums changed nothing")
        # Raising both at once is fine, and shows the warning.
        r = put_json(base + "/api/config", {"max_brightness": safe + 40, "brightness": safe + 20})
        check(r.get("brightness") == safe + 20 and r.get("max_brightness") == safe + 40,
              f"power: PUT reply carries both ({r.get('brightness')}, {r.get('max_brightness')})")
        reload_settings()
        check(slider_max() == safe + 40, f"power: slider max follows a raised max_brightness ({slider_max()})")
        check(page.is_visible(at("#st-maxbright")) and page.eval_on_selector("#st-tab-look", "t => !!t.querySelector('#st-brightness') && t.querySelector('#st-brightness').compareDocumentPosition(t.querySelector('#st-maxbright')) & 4"),
              "power: Maximum brightness is on Panel, under the Brightness slider")
        check(page.is_visible(at("#st-maxbright-warn")), "power: warning shown above the tested limit")
        w = page.inner_text(at("#st-maxbright-warn"))
        check(w == f"Above the tested limit ({safe}). The display may reset. Only raise this with a stronger power supply",
              f"power: warning text ({w})")
        at("#st-power-card") and page.evaluate("document.querySelector('#st-power-card').scrollIntoView({block: 'center'})")
        shot(page, "settings-power", "laptop")
        # The control: lower the max below the brightness; both saved.
        page.fill(at("#st-maxbright"), str(safe - 60))
        check(not page.is_visible(at("#st-maxbright-warn")), "power: warning hides when the control drops to the safe value")
        page.dispatch_event(at("#st-maxbright"), "change")
        deadline = time.time() + 10
        while cfg()["max_brightness"] != safe - 60 and time.time() < deadline:
            time.sleep(0.2)
        c = cfg()
        check(c["max_brightness"] == safe - 60 and c["brightness"] == safe - 60,
              f"power: lowering max lowers brightness in the same save ({c['brightness']}/{c['max_brightness']})")
        at("#st-brightness")
        page.wait_for_function("+document.getElementById('st-brightness').dataset.ceiling == %d" % (safe - 60), timeout=5000)
        check(int(page.input_value(at("#st-brightness"))) == safe - 60, "power: the slider follows the lowered brightness")
        # Typing above the safe value shows the warning before saving.
        page.fill(at("#st-maxbright"), str(safe + 1))
        check(page.is_visible(at("#st-maxbright-warn")), "power: warning shows as soon as the control is above the safe value")
        page.fill(at("#st-maxbright"), str(safe))
        check(not page.is_visible(at("#st-maxbright-warn")), "power: warning hidden at the safe value")
        page.fill(at("#st-maxbright"), str(safe - 60))
        page.dispatch_event(at("#st-maxbright"), "change")
        # Round trip through the Playback slider too (saved when it settles).
        page.eval_on_selector(at("#st-brightness"), "e => { e.value = 40; e.dispatchEvent(new Event('input')); }")
        c = wait_config(base, lambda c: c["brightness"] == 40)
        check(c["brightness"] == 40 and c["max_brightness"] == safe - 60, "power: the brightness slider leaves the maximum alone")
    finally:
        put_json(base + "/api/config", {"max_brightness": orig["max_brightness"]})
        put_json(base + "/api/config", {"brightness": orig["brightness"]})
    c = cfg()
    check((c["brightness"], c["max_brightness"]) == (orig["brightness"], orig["max_brightness"]),
          "power: brightness and maximum left as found")
    no_leaks(page, "settings (power)")
    goto_view(page, "now")


PANEL_TRIAL_S = 6  # the mock's --panel-trial in the mock pass (the firmware's is 60)
PANEL_DEFAULTS = {"clk_phase": True, "latch_blanking": 1, "driver": "shiftreg", "i2s_speed": 8, "min_refresh": 60}


def panel_checks(page: Page, base: str) -> None:
    """Settings -> Device -> Panel timing (js/panel.js, loaded with
    the Device tab): the section, the API's 400s/409, a live trial kept, undone and
    left to revert, a driver change through a restart and undone, and Reset to
    defaults. Mock only (the mock's trial is PANEL_TRIAL_S)."""
    def cfg():
        return get_json(base + "/api/config")

    def panel_of(c):
        return {k: c[k] for k in ("panel", "panel_now", "panel_next", "panel_trial_s")}

    c = cfg()
    check(c["panel"] == PANEL_DEFAULTS and c["panel_now"] == PANEL_DEFAULTS and c["panel_next"] is None
          and c["panel_trial_s"] is None, f"panel: /api/config carries the defaults ({panel_of(c)})")
    for bad, code in (({"panel": {"latch_blanking": 0}}, 400), ({"panel": {"latch_blanking": 5}}, 400),
                      ({"panel": {"i2s_speed": 10}}, 400), ({"panel": {"min_refresh": 241}}, 400),
                      ({"panel": {"driver": "ws2812"}}, 400), ({"panel": {"clkphase": False}}, 400),
                      ({"panel": {"clk_phase": "no"}}, 400), ({"panel": {"clk_phase": False}, "panel_confirm": False}, 400),
                      ({"panel_confirm": True}, 409)):
        check(put_status(base, bad) == code, f"panel: {json.dumps(bad)} refused ({code})")
    check(panel_of(cfg()) == panel_of(c), "panel: nothing changed by the refused requests")

    goto_view(page, "settings/advanced")
    page.wait_for_selector("#st-panel:not([hidden]) #pt-driver", timeout=20000)
    # Moving pictures: both on by default; the second greys out with the
    # first off, and each saves at once.
    page.wait_for_selector("#st-sync:not([hidden]) #ps-sync", timeout=5000)
    check(page.is_checked("#ps-sync") and page.is_checked("#ps-split") and page.is_enabled("#ps-split"),
          "sync: both on by default, the second enabled")
    check("Sync to the panel’s refresh (stops tearing)" in page.inner_text("#st-sync"), "sync: the plain label")
    page.uncheck("#ps-sync")
    page.wait_for_function("() => document.querySelector('#ps-split').disabled", timeout=5000)
    check(cfg()["panel_sync"] is False and cfg()["panel_split"] is True, "sync: off saved, split kept")
    page.check("#ps-sync")
    page.wait_for_function("() => !document.querySelector('#ps-split').disabled", timeout=5000)
    check(cfg()["panel_sync"] is True, "sync: on again")
    text = page.inner_text("#st-panel")
    check("Panel timing" in text and "If some LEDs show wrong colours on certain pictures, press Test panel timing, or try these one at a time" in text,
          "panel: the section and its explanation are under Device")
    vals = {k: page.input_value(f"#pt-{k}") for k in PANEL_DEFAULTS}
    check(vals == {k: json.dumps(v) for k, v in PANEL_DEFAULTS.items()}, f"panel: the selects show the defaults ({vals})")
    check(page.locator("#pt-driver option:checked").inner_text() == "Standard (default)", "panel: the default is marked")
    check(not page.is_visible("#pt-bar"), "panel: no banner with nothing on trial")

    # A live trial, kept.
    page.select_option("#pt-clk_phase", "false")
    c = wait_config(base, lambda c: c["panel_trial_s"] is not None)
    check(c["panel_now"]["clk_phase"] is False and c["panel"]["clk_phase"] is True,
          f"panel: choosing Falling tries it, unsaved ({panel_of(c)})")
    page.wait_for_selector("#pt-keep", state="visible", timeout=5000)
    check(re.search(r"go back in \d+ s unless you keep them", page.inner_text("#pt-bar")) is not None,
          f"panel: the trial banner counts down ({page.inner_text('#pt-bar')!r})")
    page.click("#pt-keep")
    c = wait_config(base, lambda c: c["panel_trial_s"] is None)
    check(c["panel"]["clk_phase"] is False and c["panel_now"]["clk_phase"] is False, "panel: Keep saves the trial")
    page.wait_for_selector("#pt-bar", state="hidden", timeout=5000)

    # A live trial, undone.
    page.select_option("#pt-latch_blanking", "3")
    wait_config(base, lambda c: c["panel_trial_s"] is not None)
    page.wait_for_selector("#pt-undo", state="visible", timeout=5000)
    page.click("#pt-undo")
    c = wait_config(base, lambda c: c["panel_trial_s"] is None)
    check(c["panel_now"]["latch_blanking"] == 1 and c["panel"]["latch_blanking"] == 1 and c["panel_now"]["clk_phase"] is False,
          f"panel: Undo goes back to the saved settings ({panel_of(c)})")
    page.wait_for_function("document.querySelector('#pt-latch_blanking').value === '1'", timeout=5000)

    # A live trial left alone: it reverts by itself.
    page.select_option("#pt-latch_blanking", "2")
    wait_config(base, lambda c: c["panel_trial_s"] is not None)
    c = wait_config(base, lambda c: c["panel_trial_s"] is None, timeout_s=PANEL_TRIAL_S + 5)
    check(c["panel_now"]["latch_blanking"] == 1, f"panel: an unconfirmed trial reverts after {PANEL_TRIAL_S} s")
    page.wait_for_function("document.querySelector('#pt-latch_blanking').value === '1'", timeout=8000)
    check(not page.is_visible("#pt-bar"), "panel: the page follows the revert")

    # A driver change: staged for a restart, tried after it, undone by another.
    page.select_option("#pt-driver", '"fm6126a"')  # (option values are JSON)
    c = wait_config(base, lambda c: c["panel_next"] is not None)
    check(c["panel_next"]["driver"] == "fm6126a" and c["panel_now"]["driver"] == "shiftreg" and c["panel_trial_s"] is None,
          f"panel: a driver change waits for a restart ({panel_of(c)})")
    page.wait_for_selector("#pt-restart", state="visible", timeout=5000)
    check("after a restart" in page.inner_text("#pt-bar"), "panel: the banner says it takes a restart")
    check(put_json(base + "/api/config", {"panel": {"min_refresh": 90}}).get("reboot_required") is True,
          "panel: PUT reply says reboot_required for a boot value")
    page.click("#pt-restart")
    c = wait_config(base, lambda c: c["panel_trial_s"] is not None)
    check(c["panel_now"]["driver"] == "fm6126a" and c["panel_now"]["min_refresh"] == 90 and c["panel"]["driver"] == "shiftreg",
          f"panel: after the restart the staged settings run on trial ({panel_of(c)})")
    page.wait_for_selector("#pt-undo", state="visible", timeout=10000)
    check(page.input_value("#pt-driver") == '"fm6126a"', "panel: the page shows the trial's driver")
    expected.append("/api/")  # the API is down through the simulated restart
    page.click("#pt-undo")
    deadline = time.time() + 15
    while True:  # (503s while it "restarts")
        try:
            c = cfg()
            if (c["panel_trial_s"] is None and c["panel_next"] is None) or time.time() > deadline:
                break
        except urllib.error.HTTPError:
            pass
        time.sleep(0.3)
    check(c["panel_now"]["driver"] == "shiftreg" and c["panel_now"]["min_refresh"] == 60,
          f"panel: Undo of a restart trial restarts on the saved settings ({panel_of(c)})")
    page.wait_for_function("document.querySelector('#pt-driver').value === '\"shiftreg\"'", timeout=15000)
    page.wait_for_selector("#pt-bar", state="hidden", timeout=15000)
    expected.remove("/api/")

    # Reset to defaults (the saved Falling edge goes too).
    page.click("#pt-reset")
    c = wait_config(base, lambda c: c["panel"] == PANEL_DEFAULTS)
    check(c["panel"] == PANEL_DEFAULTS and c["panel_now"] == PANEL_DEFAULTS and c["panel_next"] is None,
          f"panel: Reset to defaults saves and applies the defaults ({panel_of(c)})")
    page.wait_for_function("document.querySelector('#pt-clk_phase').value === 'true'", timeout=5000)
    page.locator("#st-panel").screenshot(path=str(OUT / "settings-panel-laptop.png"))
    panel_test_checks(page, base)


def panel_test_checks(page: Page, base: str) -> None:
    """Test panel timing (js/paneltest.js, POST /api/panel/test): the API's
    400s and the 409 during a trial, then the guided flow — B picked and
    saved, both stages with dots, "the same", Stop. Mock only; starts and
    ends on the defaults."""
    def post_status(obj) -> int:
        try:
            post_json(base + "/api/panel/test", obj)
            return 200
        except urllib.error.HTTPError as e:
            return e.code

    for bad in ({}, {"setting": "driver"}, {"setting": "clk_phase", "stop": True}, {"stop": False}, {"clkphase": 1}):
        check(post_status(bad) == 400, f"panel test: {json.dumps(bad)} refused (400)")
    r = post_json(base + "/api/panel/test", {"setting": "clk_phase"})
    check(r.get("a", {}).get("clk_phase") is True and r.get("b", {}).get("clk_phase") is False and r.get("left_s") == 120,
          f"panel test: clk_phase is A rising, B falling, 120 s ({r})")
    r = post_json(base + "/api/panel/test", {"setting": "latch_blanking"})
    check((r["a"]["latch_blanking"], r["b"]["latch_blanking"]) == (1, 3), f"panel test: latch blanking 1 against 3 ({r})")
    check(post_json(base + "/api/panel/test", {"stop": True}) == {"ok": True}, "panel test: stop")
    put_json(base + "/api/config", {"panel": {"latch_blanking": 2}})
    check(post_status({"setting": "clk_phase"}) == 409, "panel test: refused during a trial (409)")
    put_json(base + "/api/config", {"panel_confirm": False})
    put_json(base + "/api/config", {"panel": {"driver": "fm6126a"}})
    check(post_status({"setting": "latch_blanking"}) == 409, "panel test: refused with a change waiting for a restart (409)")
    put_json(base + "/api/config", {"panel_confirm": False})
    check(get_json(base + "/api/config")["panel"] == PANEL_DEFAULTS, "panel test: the API calls saved nothing")

    def start(question: str) -> None:
        page.click("#pt-test")
        page.wait_for_function("(q) => document.querySelector('#pt-box:not([hidden])')?.innerText.includes(q)",
                               arg=question, timeout=5000)

    def answer(button: str, said: str) -> None:
        page.locator("#pt-box button", has_text=button).click()
        page.wait_for_function("(q) => document.querySelector('#pt-box').innerText.includes(q)", arg=said, timeout=5000)

    check(page.is_visible("#pt-test") and not page.is_visible("#pt-box"), "panel test: the button, no box yet")
    start("Watch the panel. Does A or B look cleaner?")
    page.locator("#st-panel").screenshot(path=str(OUT / "settings-panel-test-laptop.png"))
    answer("B looks clean", "Saved: Clock edge Falling.")
    c = wait_config(base, lambda c: c["panel"]["clk_phase"] is False)
    check(c["panel"]["clk_phase"] is False and c["panel_trial_s"] is None and c["panel_now"]["clk_phase"] is False,
          f"panel test: B is saved at once, no trial ({c['panel']})")
    page.wait_for_function("document.querySelector('#pt-clk_phase').value === 'false'", timeout=5000)
    start("Does A or B look cleaner?")
    answer("Both have dots", "One more setting.")
    answer("Both have dots", "Try Driver chip below")
    start("Does A or B look cleaner?")
    answer("Both look the same / fine", "Nothing changed.")
    start("Does A or B look cleaner?")
    page.locator("#pt-box button", has_text="Stop").click()
    page.wait_for_selector("#pt-box", state="hidden", timeout=5000)
    c = get_json(base + "/api/config")
    check(c["panel"] == dict(PANEL_DEFAULTS, clk_phase=False) and c["panel_trial_s"] is None,
          f"panel test: only the pick was saved ({c['panel']})")
    # A trial started elsewhere closes the box.
    start("Does A or B look cleaner?")
    page.select_option("#pt-latch_blanking", "2")
    page.wait_for_selector("#pt-box", state="hidden", timeout=8000)
    check(not page.is_visible("#pt-box"), "panel test: a trial closes the box")
    put_json(base + "/api/config", {"panel_confirm": False})
    # Leaving the Device tab, or Settings, ends a test in progress (its 100 s
    # re-POST would otherwise keep the test pictures up).
    page.evaluate("async () => { const { app } = await import('/js/state.js'); await app.refreshConfig(); }")
    stops: list[str] = []
    on_req = lambda r: r.method == "POST" and "/api/panel/test" in r.url and "stop" in (r.post_data or "") and stops.append(r.url)
    page.on("request", on_req)
    for away in ("settings/look", "now"):
        start("Does A or B look cleaner?")
        n = len(stops)
        goto_view(page, away)
        page.wait_for_timeout(500)
        goto_view(page, "settings/advanced")
        page.wait_for_selector("#pt-test", timeout=10000)
        check(len(stops) == n + 1 and not page.is_visible("#pt-box"),
              f"panel test: leaving for #{away} stops the test ({len(stops) - n} stop) and closes the box")
    page.remove_listener("request", on_req)
    # A chip that forces the rising edge: no clock-edge test; the page
    # starts at latch blanking.
    put_json(base + "/api/config", {"panel": {"driver": "mbi5124"}, "panel_confirm": True})
    expected.append("/api/")  # down through the restart that applies it
    post_json(base + "/api/reboot", {})
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            if get_json(base + "/api/config")["panel_now"]["driver"] == "mbi5124":
                break
        except urllib.error.HTTPError:
            pass
        time.sleep(0.3)
    expected.remove("/api/")
    check(post_status({"setting": "clk_phase"}) == 409, "panel test: clk_phase refused on MBI5124 (409)")
    page.evaluate("async () => { const { app } = await import('/js/state.js'); await app.refreshConfig(); }")
    start("Watch the panel. Does A or B look cleaner?")
    check("One more setting" not in page.inner_text("#pt-box"), "panel test: MBI5124 starts at latch blanking, as the first question")
    answer("B looks clean", "Saved: Latch blanking 3.")
    put_json(base + "/api/config", {"panel": None})


def offline_checks(page: Page, base: str) -> None:
    """Settings -> Device -> Network's "Turn WiFi off…" (offline mode,
    config `network`). Mock only: it turns the mock's WiFi "off" (the mock
    keeps answering) and puts it back "on"."""
    def net():
        return get_json(base + "/api/config").get("network")

    check(net() == "on", f"offline: /api/config network defaults to on ({net()!r})")
    for bad in ({"network": "maybe"}, {"network": "OFF"}, {"network": False}):
        check(put_status(base, bad) == 400, f"offline: {json.dumps(bad)} refused (400)")
    check(net() == "on", "offline: nothing changed by the refused requests")
    try:
        r = put_json(base + "/api/config", {"network": "on"})
        check(r.get("reboot_required") is False, f"offline: on -> on asks for no reboot ({r.get('reboot_required')})")
    except urllib.error.HTTPError as e:
        check(False, f"offline: PUT network on: {e.code}")

    sent: list[str] = []
    def seen(r):
        if (r.method == "PUT" and r.url.endswith("/api/config")) or r.url.endswith("/api/reboot"):
            sent.append(f"{r.method} {urllib.parse.urlsplit(r.url).path} {r.post_data or ''}")
    page.on("request", seen)
    try:
        goto_view(page, "settings/wifi")
        page.wait_for_selector("#st-offline:not([hidden]) #st-wifi-off", timeout=10000)
        btn = page.inner_text("#st-wifi-off")
        check(btn == "Turn WiFi off…" and page.locator("#st-net #st-wifi-off").count() == 1,
              f"offline: Network has the button ({btn!r})")
        page.click("#st-wifi-off")
        page.wait_for_selector("#off-dlg[open]", timeout=5000)
        text = page.inner_text("#off-dlg")
        check(all(t in text for t in ("Turn WiFi off?", "stop using WiFi", "keep playing its card", "won’t be able to reach it",
                                      '"network": "off" to "network": "on"', "opendmd.json on the card", "Connect to Wi-Fi", "USB",
                                      "opendmd.dev/install")),
              f"offline: the dialog warns in plain words ({text!r})")
        check(not any(w in text.lower() for w in ("odm ", "bucket", "nvs", "player")), "offline: no internals in the dialog")
        page.click("#off-cancel")
        page.wait_for_selector("#off-dlg", state="detached", timeout=5000)
        page.wait_for_timeout(500)
        check(not sent and net() == "on", f"offline: Cancel sends nothing, still on ({sent})")

        page.click("#st-wifi-off")
        page.wait_for_selector("#off-dlg[open]", timeout=5000)
        page.click("#off-go")
        page.wait_for_function("() => /WiFi is off/.test(document.querySelector('#off-msg')?.textContent)", timeout=15000)
        msg = page.inner_text("#off-msg")
        check(net() == "off", f"offline: Turn WiFi off saved network off ({net()!r})")
        check(len(sent) == 2 and sent[0].startswith("PUT /api/config") and '"network":"off"' in sent[0]
              and sent[1].startswith("POST /api/reboot"), f"offline: the PUT, then the restart ({sent})")
        restarts = get_json(base + "/api/status").get("restarts") or [{}]
        check(restarts[0].get("reason") == "api_reboot",
              f"offline: the mock restarted ({restarts[0].get('reason')})")
        check(page.is_hidden("#off-go") and page.inner_text("#off-cancel") == "Close"
              and msg == "WiFi is off. The display is restarting and will play its card without WiFi. You can close this page.",
              f"offline: the last word, no wait for the display ({msg!r})")
        page.click("#off-cancel")
        page.wait_for_selector("#off-dlg", state="detached", timeout=5000)
    finally:
        page.remove_listener("request", seen)
        r = put_json(base + "/api/config", {"network": "on"})
    check(net() == "on" and r.get("reboot_required") is True, f"offline: back on (reboot_required {r.get('reboot_required')})")

    # An older firmware: no `network` in /api/config, no control.
    def without(route):
        if route.request.method != "GET":
            return route.fallback()
        res = route.fetch()
        j = res.json()
        j.pop("network", None)
        route.fulfill(response=res, json=j)
    page.route("**/api/config", without)
    try:
        page.reload()
        goto_view(page, "settings/wifi")
        page.wait_for_selector("#st-save-net", timeout=20000)
        check(page.locator("#st-wifi-off").count() == 1 and page.is_hidden("#st-offline"),
              "offline: hidden when /api/config has no network (an older firmware)")
    finally:
        page.unroute("**/api/config")
    page.reload()
    goto_view(page, "settings/wifi")
    page.wait_for_selector("#st-offline:not([hidden])", timeout=20000)


def no_live_checks(page: Page, base: str, mock: bool) -> None:
    """The clock and the scrolling text are gone: no Live folder or form in
    the Library, no "The clock" in Follow's attract select, the editor drops
    their lines; on the mock, POST /api/play of them is a 415 that says so,
    attract "clock" / "text:.." a 400 that says so, and a playlist's
    @clock / @text lines are skipped while the rest plays."""
    goto_view(page, "library")
    page.wait_for_function(f"{TREE}?.folders.length > 2", timeout=30000)
    opts = page.evaluate(f"{TREE}.folders.map(f => [f.cat, f.name])")
    check(not any(o[0].startswith("@") or o[1] == "Live" for o in opts) and page.locator("#lib-live, #live-msg, #live-speed").count() == 0,
          f"library: no Live folder, no live form ({opts[-3:]})")
    gone = page.evaluate("import('./js/util.js').then(m => ['@clock', '@clock?seconds=1', '@text?msg=Hi', '@card:A|', '@formula:big-clock', '/gifs/@clock.gif'].map(m.gone))")
    check(gone == [True, True, True, False, False, False], f"playlists: the editor drops @clock / @text lines, nothing else ({gone})")
    goto_view(page, "settings/replay")
    page.wait_for_selector("#fo-attract option[value='*']", state="attached", timeout=10000)
    attract = page.eval_on_selector_all("#fo-attract option", "els => els.map(e => [e.value, e.textContent])")
    check(not any(v == "@" or "clock" in label.lower() for v, label in attract),
          f"settings: Follow's attract offers playlists only, no 'The clock' ({attract[:3]})")
    no_leaks(page, "library (no live)")
    if not mock:
        return
    expected.append("/api/play")
    for path in ("@clock", "@clock?style=big&seconds=1&date=1&h12=1&color=FF8800", "@text?msg=OpenDMD",
                 "@text?msg=Hi&speed=25&font=small&color=00FF00&scroll=0", "@nonsense"):
        try:
            post_json(base + "/api/play", {"path": path})
            check(False, f"api: POST /api/play {path} refused")
        except urllib.error.HTTPError as e:
            msg = json.loads(e.read().decode()).get("error", "")
            gone_msg = path == "@nonsense" or "are gone" in msg
            check(e.code == 415 and gone_msg, f"api: POST /api/play {path} -> {e.code} '{msg[:60]}' (415)")
    expected.remove("/api/play")
    for bad in ({"attract": "clock"}, {"attract": "text:Hello"}):
        try:
            put_json(base + "/api/config", bad)
            check(False, f"settings: {bad} refused")
        except urllib.error.HTTPError as e:
            msg = json.loads(e.read().decode()).get("error", "")
            check(e.code == 400 and "are gone" in msg and "attract_set" in msg, f"settings: {bad} -> {e.code} '{msg[:60]}…' (400)")
    gif = next(f"/gifs/Consoles/{f['name']}" for f in get_json(base + "/api/files?dir=/gifs/Consoles")["entries"]
               if f["name"].lower().endswith(".gif"))
    before = get_json(base + "/api/config").get("set", "")
    put_text(base + "/api/files/sets/liveold.txt", f"@clock\n{gif}\n@text?msg=Hi&speed=30\n@clock?seconds=1\n{gif}\n")
    try:
        put_json(base + "/api/config", {"set": "liveold"})
        st = get_json(base + "/api/status")
        check(st.get("entries") == 2, f"playlists: @clock / @text lines are skipped, the two GIFs stay ({st.get('entries')})")
        cur = wait_playing(base, gif)
        check(cur == gif, f"playlists: the playlist with the old lines plays its GIF ({cur})")
    finally:
        put_json(base + "/api/config", {"set": before})
        urllib.request.urlopen(urllib.request.Request(base + "/api/files/sets/liveold.txt", method="DELETE"), timeout=30).read()


def no_effects_checks(page: Page, base: str, mock: bool) -> None:
    """The built-in effects are gone: the Library has no
    Effects folder, tab or fx- form (nor has the playlist editor's picker);
    on the mock, POST /api/play of an @fx: path is a 415 naming Formulas,
    attract "fx:.." a 400, and a playlist with an old @fx: line still plays
    its other entries."""
    goto_view(page, "library")
    page.wait_for_function(f"{TREE}?.folders.length > 2", timeout=30000)
    folders = page.evaluate(f"{TREE}.folders.map(f => [f.cat, f.name])")
    labels = page.eval_on_selector_all("#lib-list .vrow.dir, #lib-list [role=treeitem], #lib-list .folder", "els => els.map(e => e.textContent.trim())")
    fx_ids = page.eval_on_selector_all("[id^='fx-']", "els => els.map(e => e.id)")
    check(not any(f[0] == "@fx" or f[1] == "Effects" for f in folders),
          f"library: no Effects folder ({folders[-3:]})")
    check(not any("Effects" in t for t in labels) and fx_ids == [] and "Effects" not in page.inner_text("#view-library"),
          f"library: no tree folder labelled Effects, no fx- element, no Effects tab ({fx_ids})")
    # The playlist editor's picker has no Effects.
    goto_view(page, "sets")
    picker = page.eval_on_selector_all("#set-cat option, #set-cats button, #set-cats a", "els => els.map(e => e.textContent.trim())")
    check("Effects" not in picker and "Effects" not in page.inner_text("#view-sets"), f"playlists: no Effects in the editor's picker ({picker})")
    pl = page.evaluate("import('./js/state.js').then(m => ['/sets/Sprites_and_Stars.txt', '/sets/_x.txt', '/filelist.hall'].map(m.playlistLabel))")
    check(pl == ["Sprites and Stars", "_x", "Halloween"], f"playlists: names on the card read as words ({pl})")
    no_leaks(page, "library (no effects)")
    if not mock:
        return
    expected.append("/api/play")
    for path in ("@fx:tunnel", "@fx:starfield?warp=0&fps=25", "@fx:psi?src=gray(x)"):
        try:
            post_json(base + "/api/play", {"path": path})
            check(False, f"api: POST /api/play {path} refused")
        except urllib.error.HTTPError as e:
            msg = json.loads(e.read().decode()).get("error", "")
            check(e.code == 415 and "Formulas replace them" in msg, f"api: POST /api/play {path} -> {e.code} '{msg}' (415, Formulas replace them)")
    expected.remove("/api/play")
    for bad in ({"attract": "fx:nonsense"}, {"attract": "fx:tunnel?palette=fire"}):
        check(put_status(base, bad) == 400, f"settings: {bad} -> 400")
    # A playlist with an old @fx: line between two GIFs: the line is
    # skipped, the others stay (2 entries) and play.
    gif = next(f"/gifs/Consoles/{f['name']}" for f in get_json(base + "/api/files?dir=/gifs/Consoles")["entries"]
               if f["name"].lower().endswith(".gif"))
    before = get_json(base + "/api/config").get("set", "")
    put_text(base + "/api/files/sets/fxold.txt", f"{gif}\n@fx:tunnel\n{gif}\n")
    try:
        put_json(base + "/api/config", {"set": "fxold"})
        st = get_json(base + "/api/status")
        check(st.get("entries") == 2, f"playlists: an @fx: line is skipped, the other two entries stay ({st.get('entries')})")
        cur = wait_playing(base, gif)
        check(cur == gif, f"playlists: the playlist with the retired line still plays its GIF ({cur})")
    finally:
        put_json(base + "/api/config", {"set": before})
        urllib.request.urlopen(urllib.request.Request(base + "/api/files/sets/fxold.txt", method="DELETE"), timeout=30).read()


SIM_CARD = "@card:OpenDMD|"


def sim_png(root: Path, look: str, out: Path, path: str = SIM_CARD, at_ms: int | None = None) -> bytes:
    """The desktop simulator's canvas for `path` (a title card) after
    `look` (or `at_ms` into it), as 128x32 RGBA bytes."""
    from PIL import Image
    (root / "gifs").mkdir(parents=True, exist_ok=True)
    cmd = ["cargo", "run", "--release", "-q", "--", "--root", str(root), "--play", path,
           "--screenshot-canvas", str(out)]
    if look != "colour":
        cmd += ["--look", look]
    if at_ms is not None:
        cmd += ["--screenshot-at", str(at_ms)]
    r = subprocess.run(cmd, cwd=REPO / "opendmd-sim", env={**os.environ, "RUSTUP_TOOLCHAIN": "stable"},
                       capture_output=True, text=True, timeout=900)
    if r.returncode:
        raise RuntimeError(f"opendmd-sim failed:\n{r.stdout}\n{r.stderr}")
    im = Image.open(out).convert("RGBA")
    assert im.size == (128, 32), im.size
    return im.tobytes()


def sim_checks(page: Page) -> None:
    """A title card plays in the page's wasm Preview pixel for pixel as in
    the desktop simulator (default look, and amber)."""
    goto_view(page, "now")
    tmp = OUT / "sim"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for look in ("colour", "amber"):
        want = sim_png(tmp / "root", look, tmp / f"sim-{look}.png")
        got = bytes(page.evaluate(WASM_CANVAS, [SIM_CARD, "" if look == "colour" else look]))
        lit_n = sum(1 for i in range(0, len(want), 4) if max(want[i:i + 3]) > 60)
        diff = sum(1 for i in range(0, len(want), 4) if want[i:i + 3] != got[i:i + 3])
        check(len(got) == len(want) and diff == 0 and lit_n > 50,
              f"sim: {SIM_CARD} ({look}) identical in the page and the simulator ({diff} of 4096 px differ, {lit_n} lit)")
    # The start-up show's status card: the same core in both.
    want = sim_png(tmp / "root", "colour", tmp / "sim-boot.png", BOOT_CARD)
    got = bytes(page.evaluate(WASM_CANVAS, [BOOT_CARD, ""]))
    lit_n = sum(1 for i in range(0, len(want), 4) if max(want[i:i + 3]) > 60)
    diff = sum(1 for i in range(0, len(want), 4) if want[i:i + 3] != got[i:i + 3])
    check(len(got) == len(want) and diff == 0 and lit_n > 200,
          f"sim: the start-up status card identical in the page and the simulator ({diff} of 4096 px differ, {lit_n} lit)")


def www_pack_paths(pack: bytes) -> list[str]:
    """The paths in a www pack's entry table (docs/www-pack.md)."""
    assert pack[:4] == b"ODWP", "not a www pack"
    n = int.from_bytes(pack[16:18], "little")
    out = []
    for i in range(n):
        e = pack[64 + 16 * i:80 + 16 * i]
        off, ln = int.from_bytes(e[0:4], "little"), int.from_bytes(e[12:14], "little")
        out.append(pack[off:off + ln].decode())
    return out


def api_page_checks(page: Page, base: str) -> None:
    """The API reference lives on the project site, not in the pack:
    Settings -> About links this firmware's own page there
    (https://opendmd.dev/dev/api/v<version>.html, frozen when that
    release was published) when the player runs a release (its firmware a
    release number and its web app the same release, `v<version>`), else
    the latest (dev/api.html): this build's web app is a `git describe`
    and the mock's firmware 0.1.0-mock; then /api/status rewritten to a
    release, and to a firmware version that is no release number. A new
    tab, never the app's own. The www pack has no api.html, and the mock
    serves none. (tools/api-doc-check.py, run by `make web`, holds
    docs/api.md's routes to http.rs.)
    And beside it, the third-party licences: licenses.txt, served as text.
    """
    site = "https://opendmd.dev/"
    st = get_json(base + "/api/status")
    link = page.eval_on_selector("#st-api", "a => [a.getAttribute('href'), a.target, a.rel, a.textContent]")
    check(link == [site + "dev/api.html", "_blank", "noopener", "API reference"],
          f"api link: a development build (firmware {st['version']}, web app {st['www_version']}) links the latest docs in a new tab ({link})")

    def as_status(**kw):
        def fn(route):
            r = route.fetch()
            j = r.json()
            route.fulfill(response=r, json={**j, **{k: v(j) for k, v in kw.items()}})
        return fn

    def href_becomes(want: str) -> str:
        try:
            page.wait_for_function("w => document.querySelector('#st-api')?.getAttribute('href') === w", arg=want, timeout=20000)
        except Exception:  # noqa: BLE001 (reported below)
            pass
        return page.eval_on_selector("#st-api", "a => a.getAttribute('href')")

    page.route("**/api/status", as_status(www_version=lambda j: "v" + j["version"]))
    try:
        want = f"{site}dev/api/v{st['version']}.html"
        got = href_becomes(want)
        check(got == want, f"api link: a release (firmware {st['version']}, web app v{st['version']}) links its own page ({got})")
    finally:
        page.unroute("**/api/status")
    page.route("**/api/status", as_status(version=lambda j: "1.0.0 local", www_version=lambda j: "v1.0.0 local"))
    try:
        got = href_becomes(site + "dev/api.html")
        check(got == site + "dev/api.html", f"api link: a firmware version that is no release number links the latest ({got})")
    finally:
        page.unroute("**/api/status")
    href_becomes(site + "dev/api.html")
    paths = www_pack_paths((REPO / "opendmd-web" / "www.pack").read_bytes())
    check("index.html" in paths and not any(p.startswith("api.html") for p in paths),
          f"api link: the www pack has no api.html ({len(paths)} entries)")
    code = status_of(urllib.request.Request(base + "/api.html"))[0]
    check(code == 404, f"api link: the mock serves no /api.html ({code})")
    # The third-party licences (licenses.txt: licenses/'s two notices, by
    # `make web`), linked beside it, served from the pack as text.
    link = page.eval_on_selector("#st-licences", "a => [a.getAttribute('href'), a.target, a.textContent]")
    check(link == ["./licenses.txt", "_blank", "Open-source licences"],
          f"licences: About links ./licenses.txt in a new tab ({link})")
    with urllib.request.urlopen(base + "/licenses.txt") as r:
        body = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        text, ctype = body.decode(), r.headers.get("Content-Type", "")
    check(ctype.startswith("text/plain") and "the OpenDMD firmware" in text and "the OpenDMD web app" in text
          and "ESP-IDF" in text and "wasm-bindgen" in text,
          f"licences: served as {ctype}, the firmware's and the web app's notices ({len(text):,} chars)")


OTA_VERSION = "9.9.9-smoke"
OTA_OLD_VERSION = "0.0.1"
UPD_VERSION = "10.0.0"   # "Check for updates": the release the fake site publishes
# js/firmware.js `older(a, b)`: (a, b, a is older).
OLDER_CASES = [("0.3.0", "0.3.1", True), ("0.3.1", "0.3.0", False), ("0.3.0", "0.3.0", False),
               ("0.10.0", "0.9.9", False), ("0.9.9", "0.10.0", True), ("1.0", "1.0.0", False),
               ("1.0.0-rc.1", "1.0.0", True), ("1.0.0", "1.0.0-rc.1", False), ("1.0.0-rc.2", "1.0.0-rc.10", True),
               ("v0.4.0", "0.3.9", False), ("0.0.1", "9.9.9-smoke", True), ("9.9.9-smoke", "0.3.3", False),
               ("0.3.13", "1.0.0", True), ("1.0.0", "0.3.13", False),
               # The beta channel's order: 1.0.0-beta.N < 1.0.0 < 1.0.1-beta.1 < 1.0.1.
               ("1.0.0-beta.9", "1.0.0-beta.16", True), ("1.0.0-beta.16", "1.0.0-beta.9", False),
               ("1.0.0-beta.16", "1.0.0", True), ("1.0.0", "1.0.0-beta.16", False),
               ("1.0.0", "1.0.1-beta.1", True), ("1.0.1-beta.1", "1.0.0", False),
               ("1.0.1-beta.1", "1.0.1", True), ("1.0.1", "1.0.1-beta.1", False),
               ("1.0.0-beta.16", "1.0.0-rc.1", True), ("1.0.0-beta", "1.0.0-beta.1", True),
               ("1.0.0-1", "1.0.0-alpha", True), ("1.0.0-alpha", "1.0.0-1", False),
               ("1.0.0-beta.2", "1.0.0-beta.2", False)]


def fake_app(path: Path, variant: str) -> None:
    """300 KB that pass for an app image of `variant`: 0xE9 first, an app
    descriptor (its magic word at 0x20, "<version> <variant>" at 0x30)."""
    b = bytearray(b"\xE9" + os.urandom(300_000))
    b[0x20:0x24] = (0xABCD5432).to_bytes(4, "little")
    b[0x30:0x50] = f"9.9.9-smoke {variant}".encode().ljust(32, b"\0")
    path.write_bytes(bytes(b))


_WWW_KEY: list[Path] = []


def www_key() -> tuple[Path, Path]:
    """One throwaway key pair for the run (tools/fw-sign.py keygen): the
    bundles and the www packs the mocks are given are signed with it, and
    every mock that takes either is started with `--ota-pub` its public half."""
    if not _WWW_KEY:
        d = Path(tempfile.mkdtemp(prefix="web-smoke-key-"))
        subprocess.run(["uv", "run", "--quiet", str(REPO / "tools" / "fw-sign.py"), "keygen", "--key", str(d / "k"),
                        "--pub", str(d / "p")], check=True, stdout=subprocess.DEVNULL)
        _WWW_KEY.extend([d / "k", d / "p"])
    return _WWW_KEY[0], _WWW_KEY[1]


def signed_www(pack: bytes) -> bytes:
    """`pack` signed with the run's key (tools/fw-sign.py sign-www), as a
    release's is: the mock, like the firmware, takes only a signed pack."""
    key, _ = www_key()
    d = Path(tempfile.mkdtemp(prefix="web-smoke-www-"))
    try:
        (d / "in.pack").write_bytes(pack)
        subprocess.run(["uv", "run", "--quiet", str(REPO / "tools" / "fw-sign.py"), "sign-www", str(d / "in.pack"),
                        "--out", str(d / "out.pack"), "--key", str(key)], check=True, stdout=subprocess.DEVNULL)
        return (d / "out.pack").read_bytes()
    finally:
        shutil.rmtree(d, ignore_errors=True)


def ota_bundles(tmp: Path) -> dict[str, Path]:
    """A throwaway key pair, a fake app image signed as OTA_VERSION, a copy
    of the bundle with one image byte flipped (tools/fw-sign.py), a file
    that is not a bundle at all, and bundles for another flash layout (the
    8mb magic of 1.0.0-beta.16 and earlier: the mock is a 4mb player, and
    this tree signs no 8mb bundle, so a 4mb one gets that magic)."""
    sign = ["uv", "run", "--quiet", str(REPO / "tools" / "fw-sign.py")]
    key, pub = www_key()
    shutil.copy(key, tmp / "k")
    os.chmod(tmp / "k", 0o600)
    shutil.copy(pub, tmp / "p")
    fake_app(tmp / "app.bin", "4mb")
    good = tmp / "opendmd-9.9.9-smoke.odfw"
    subprocess.run([*sign, "sign", str(tmp / "app.bin"), "--version", OTA_VERSION, "--out", str(good), "--key", str(tmp / "k")],
                   check=True, stdout=subprocess.DEVNULL)
    b = bytearray(good.read_bytes())
    b[140 + 1000] ^= 1
    bad = tmp / "tampered.odfw"
    bad.write_bytes(bytes(b))
    junk = tmp / "notes.odfw"
    junk.write_bytes(b"not firmware at all " * 20)
    old = tmp / "opendmd-0.0.1.odfw"
    subprocess.run([*sign, "sign", str(tmp / "app.bin"), "--version", OTA_OLD_VERSION, "--out", str(old), "--key", str(tmp / "k")],
                   check=True, stdout=subprocess.DEVNULL)
    newer = tmp / f"opendmd-{UPD_VERSION}.odfw"
    subprocess.run([*sign, "sign", str(tmp / "app.bin"), "--version", UPD_VERSION, "--out", str(newer), "--key", str(tmp / "k")],
                   check=True, stdout=subprocess.DEVNULL)
    b = bytearray(newer.read_bytes())
    b[140 + 1000] ^= 1
    newer_bad = tmp / "newer-tampered.odfw"
    newer_bad.write_bytes(bytes(b))
    board8 = tmp / "opendmd-9.9.9-smoke-8mb.odfw"
    board8.write_bytes(b"ODFW18mb" + good.read_bytes()[8:])
    newer8 = tmp / f"opendmd-{UPD_VERSION}-8mb.odfw"
    newer8.write_bytes(b"ODFW18mb" + newer.read_bytes()[8:])
    # For the DevKit's partition table v3 (what 1.0.0-beta.16 to 1.0.1
    # were): the mock, on table v4, must refuse them.
    v3 = tmp / "opendmd-9.9.9-smoke-v3.odfw"
    subprocess.run([*sign, "sign", str(tmp / "app.bin"), "--version", OTA_VERSION, "--layout", "3", "--out", str(v3),
                    "--key", str(tmp / "k")], check=True, stdout=subprocess.DEVNULL)
    newer_v3 = tmp / f"opendmd-{UPD_VERSION}-v3.odfw"
    subprocess.run([*sign, "sign", str(tmp / "app.bin"), "--version", UPD_VERSION, "--layout", "3", "--out", str(newer_v3),
                    "--key", str(tmp / "k")], check=True, stdout=subprocess.DEVNULL)
    return {"pub": tmp / "p", "good": good, "bad": bad, "junk": junk, "old": old, "newer": newer, "newer_bad": newer_bad,
            "board8": board8, "newer8": newer8, "v3": v3, "newer_v3": newer_v3}


def status_of(req: urllib.request.Request) -> tuple[int, dict]:
    """The HTTP status and headers of a request, error or not."""
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            r.read()
            return r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        e.read()
        return e.code, dict(e.headers)


def fw_message(page: Page, pattern: str, timeout_ms: int = 30000) -> str:
    page.wait_for_function("p => new RegExp(p).test(document.querySelector('#fw-msg').textContent)", arg=pattern,
                           timeout=timeout_ms)
    return page.inner_text("#fw-msg")


FW_WATCH = """() => { window.__fw = []; window.__fwBar = 0;
  new MutationObserver(() => {
    window.__fw.push(document.querySelector('#fw-msg').textContent);
    window.__fwBar = Math.max(window.__fwBar, parseFloat(document.querySelector('#st-fw .bar i').style.width) || 0);
  }).observe(document.querySelector('#st-fw'), { subtree: true, childList: true, characterData: true, attributes: true }); }"""


def firmware_checks(page: Page, base: str, ota: dict[str, Path]) -> None:
    """Settings -> Device -> Firmware (js/firmware.js) against the mock's
    PUT /api/firmware, verified with the throwaway key."""
    goto_view(page, "settings/updates")
    page.wait_for_selector("#fw-facts dd", timeout=20000)
    fw = get_json(base + "/api/firmware")
    check(sorted(fw) == ["build", "features", "flash_size", "last", "layout", "log", "pending", "updater", "variant", "version"] and fw["features"] == ["formulas", "jit"] and fw["pending"] is None
          and fw["variant"] == "4mb" and fw["layout"] == 4 and fw["flash_size"] == 4 << 20, f"firmware: GET /api/firmware {fw}")
    st0 = get_json(base + "/api/status")
    check(st0.get("layout") == 4, f"firmware: /api/status layout {st0.get('layout')}")
    why = page.evaluate("async () => { const m = await import('/js/firmware.js');"
                        " return [m.layoutWhy(3, 2), m.layoutWhy(2, 3), m.layoutWhy(3, 3), m.playerLayout({}), m.playerLayout({ layout: 3 })]; }")
    check(why[0].startswith("This firmware needs a one-time USB reinstall on this display") and "opendmd.dev/install" in why[0]
          and why[1].startswith("This file is for an older flash layout") and "opendmd.dev/install" in why[1]
          and why[2] is None and why[3:] == [2, 3]
          and not any(re.search(r"\b(cache|copy|bucket)", w, re.I) for w in why[:2]),
          f"firmware: layoutWhy / playerLayout ({why})")
    got = page.evaluate("async (cases) => { const { older } = await import('/js/firmware.js');"
                        " return cases.map(([a, b]) => older(a, b)); }", [[a, b] for a, b, _ in OLDER_CASES])
    wrong = [(a, b, g) for (a, b, w), g in zip(OLDER_CASES, got) if g != w]
    check(not wrong, f"firmware: older() on {len(OLDER_CASES)} version pairs (wrong: {wrong})")
    check(page.is_hidden("#fw-log") == (fw["log"] is None), "firmware: 'Update log' only when there is one")
    v0 = fw["version"]
    facts = page.inner_text("#fw-facts")
    check(v0 in facts and fw["build"] in facts and "DevKit (4 MB)" in facts and "8 MB" not in facts,
          f"firmware: the card shows {v0} and the board ({facts!r})")
    check(page.is_visible("#fw-go") and page.get_attribute("#fw-file", "accept") == ".odfw",
          "firmware: Update from file… (.odfw)")
    asked: list[str] = []
    record = lambda d: asked.append(d.message)  # noqa: E731 - new_page's handler accepts
    page.on("dialog", record)
    page.set_input_files("#fw-file", str(ota["junk"]))
    t = fw_message(page, "not an OpenDMD firmware file")
    check(not asked, f"firmware: a file that is not a bundle is refused in the page ('{t}')")
    # A bundle for another flash layout (the old 8mb magic): refused in the
    # page, in words, nothing sent; and the mock (as the firmware) refuses
    # it too, at the header: a 422 before anything is written.
    page.set_input_files("#fw-file", str(ota["board8"]))
    t = fw_message(page, "^This file is for another flash layout")
    check(not asked and t == "This file is for another flash layout than this display's. Use the DevKit (4 MB) update file",
          f"firmware: an 8mb bundle is refused in the page ('{t}')")
    req = urllib.request.Request(base + "/api/firmware", data=ota["board8"].read_bytes(), method="PUT",
                                 headers={"Content-Type": "application/octet-stream"})
    try:
        urllib.request.urlopen(req, timeout=30).read()
        code, why = 200, ""
    except urllib.error.HTTPError as e:
        code, why = e.code, json.loads(e.read() or b"{}").get("error", "")
    check(code == 422 and why.startswith("this update is for another flash layout than this display's: use the DevKit (4 MB)")
          and get_json(base + "/api/firmware")["version"] == v0, f"firmware: PUT of an 8mb bundle -> {code} '{why}'")
    # A bundle for the DevKit's older partition table (v3, 1.0.0-beta.16 to
    # 1.0.1): refused in the page and by the mock (the firmware), in words.
    page.set_input_files("#fw-file", str(ota["v3"]))
    t = fw_message(page, "^This file is for an older flash layout")
    check(not asked and "opendmd.dev/install" in t, f"firmware: a layout v3 bundle is refused in the page ('{t}')")
    req = urllib.request.Request(base + "/api/firmware", data=ota["v3"].read_bytes(), method="PUT",
                                 headers={"Content-Type": "application/octet-stream"})
    try:
        urllib.request.urlopen(req, timeout=30).read()
        code, why2 = 200, ""
    except urllib.error.HTTPError as e:
        code, why2 = e.code, json.loads(e.read() or b"{}").get("error", "")
    check(code == 422 and why2.startswith("this update is for the older flash layout v3 and this DevKit (4 MB) has layout v4")
          and get_json(base + "/api/firmware")["version"] == v0, f"firmware: PUT of a layout v3 bundle -> {code} '{why2}'")
    expected.append("/api/firmware")
    page.set_input_files("#fw-file", str(ota["bad"]))
    t = fw_message(page, "^The display refused this file")
    check("SHA-256 mismatch" in t and asked == [f"Install firmware {OTA_VERSION}? The panel goes dark for about a minute."],
          f"firmware: the tampered bundle is refused ('{t}'; asked {asked})")
    # An older bundle: asked differently; declined, nothing is sent.
    page.evaluate("() => { window.__confirm = window.confirm; window.__asked = [];"
                  " window.confirm = (m) => { window.__asked.push(m); return false; }; }")
    try:
        page.set_input_files("#fw-file", str(ota["old"]))
        page.wait_for_function("() => window.__asked.length > 0", timeout=10000)
    finally:
        older_asked = page.evaluate("() => { window.confirm = window.__confirm; return window.__asked; }")
    want = (f"Firmware {OTA_OLD_VERSION}: this is older than the firmware on the panel ({v0}). Install it anyway?"
            " The panel goes dark for about a minute.")
    check(older_asked == [want] and get_json(base + "/api/firmware")["version"] == v0 and not page.is_disabled("#fw-go"),
          f"firmware: an older bundle asks first, declined sends nothing ({older_asked})")
    check(get_json(base + "/api/firmware")["version"] == v0 and get_json(base + "/api/status")["version"] == v0,
          "firmware: refused -> the version is unchanged")
    check(not page.is_disabled("#fw-go"), "firmware: the button is back")
    page.evaluate(FW_WATCH)
    # The restart: the mock's API is a 503 for a few seconds.
    expected.append("/api/")
    try:
        page.set_input_files("#fw-file", str(ota["good"]))
        fw_message(page, "^Restarting… the panel comes back in about 45 s")
        check(page.is_disabled("#fw-go"), "firmware: 'Restarting…', the button waits")
        t = fw_message(page, f"^Updated to {re.escape(OTA_VERSION)}$", 60000)
        check(True, f"firmware: '{t}' after the mock's restart")
    finally:
        expected.remove("/api/")
        page.remove_listener("dialog", record)
    sending = [m for m in page.evaluate("window.__fw") if m.startswith("Sending…")]
    bar = page.evaluate("window.__fwBar")
    check("Sending… 100%" in sending and bar == 100, f"firmware: upload progress shown ({sending[0] if sending else None} … "
          f"{sending[-1] if sending else None}, bar {bar}%)")
    fw = get_json(base + "/api/firmware")
    st = get_json(base + "/api/status")
    check(fw["version"] == OTA_VERSION and st["version"] == OTA_VERSION and fw["pending"] is None
          and (fw["last"] or "").startswith("updater +") and f"updated to {OTA_VERSION}" in fw["last"],
          f"firmware: the mock runs {OTA_VERSION} ({fw})")
    page.wait_for_function("v => document.querySelector('#fw-facts').textContent.includes('updated to ' + v)", arg=OTA_VERSION, timeout=10000)
    goto_view(page, "settings/about")
    page.wait_for_function("v => document.querySelector('#st-about')?.textContent.includes(v)", arg=OTA_VERSION, timeout=10000)
    goto_view(page, "settings/updates")
    check(True, f"firmware: the card shows {OTA_VERSION} and the updater's line, About too")
    check(len(fw["log"].encode()) <= 1024 and "renamed the bundle to /update/done-" in fw["log"]
          and fw["log"].endswith(fw["last"]), f"firmware: GET /api/firmware's log is the log's end ({fw['log']!r})")
    page.click("#fw-log summary")
    log_text = page.inner_text("#fw-log-text")
    check(page.is_visible("#fw-log-text") and f"renamed the bundle to /update/done-{OTA_VERSION}.bin" in log_text,
          f"firmware: 'Update log' opens on the log ({log_text[-120:]!r})")
    page.locator("#st-fw").screenshot(path=str(OUT / "settings-firmware-laptop.png"))
    expected.remove("/api/firmware")


DEV_WWW_VERSION = "v1.0.1-1-gdeadbee-dirty"

# js/update.js `wver(s)`: a web app version -> [release, development build].
WVER_CASES = [("v1.0.0", ["1.0.0", False]), ("v1.0.0-3-gabc1234-dirty", ["1.0.0", True]),
              ("v1.0.0-3-gabc1234", ["1.0.0", True]), ("v1.0.0-dirty", ["1.0.0", True]),
              ("v1.0.0-rc.1", ["1.0.0-rc.1", False]), ("v1.0.0-rc.1-2-gabcdef0", ["1.0.0-rc.1", True]),
              ("bb6a3eb", [None, True]), (None, [None, True])]


def release_site(root: Path):
    """The project site's /install/, faked: static files with
    `Access-Control-Allow-Origin: *` as the site sends it, except under
    /nocors/. Returns the server and the paths it was asked for."""
    asked: list[str] = []

    class Site(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(root), **kw)

        def end_headers(self):
            asked.append(self.path)
            if not self.path.startswith("/nocors/"):
                self.send_header("Access-Control-Allow-Origin", "*")
            super().end_headers()

        def log_message(self, *_a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, asked


def update_checks(page: Page, base: str, ota: dict[str, Path]) -> None:
    """Settings -> Advanced -> Firmware -> Check for updates (js/update.js)
    against a locally served release.json and files, installed through the
    mock (its simulated restart, and PUT /api/www adopting the pack's
    version)."""
    tmp = Path(tempfile.mkdtemp(prefix="web-smoke-site-"))
    inst = tmp / "install"
    (inst / "firmware").mkdir(parents=True)
    (tmp / "nocors").symlink_to(tmp)
    shutil.copy(ota["newer"], inst / "firmware" / f"opendmd-{UPD_VERSION}.odfw")
    shutil.copy(ota["newer8"], inst / "firmware" / f"opendmd-{UPD_VERSION}-8mb.odfw")
    shutil.copy(ota["newer_v3"], inst / "firmware" / f"opendmd-{UPD_VERSION}-v3.odfw")
    shutil.copy(ota["newer_bad"], inst / "firmware" / "tampered.odfw")
    built = (REPO / "opendmd-web" / "www.pack").read_bytes()

    def with_version(ver: str) -> bytes:
        pack = bytearray(built)
        wv = ver.encode()
        pack[18] = len(wv)
        pack[20:64] = wv.ljust(44, b"\0")
        return signed_www(bytes(pack))
    (inst / "firmware" / f"opendmd-{UPD_VERSION}-www.pack").write_bytes(with_version(f"v{UPD_VERSION}"))
    # js/update.js honours a custom ?updates= feed only for a development web
    # app, and `make web` takes its version from `git describe`: a release
    # build on a tree exactly at a tag. Whatever git says, the player under
    # test runs a development build (as the mock's /api/www reports it).
    code, reply = put_www(base, with_version(DEV_WWW_VERSION))
    check(code == 200 and get_json(base + "/api/www")["version"] == DEV_WWW_VERSION,
          f"update: the test's web app is a development build, whatever git describes ({code})")
    fw0 = get_json(base + "/api/firmware")["version"]
    w0 = get_json(base + "/api/www")["version"]

    def release(name: str, **kw) -> str:
        # As the site repo's tools/site.py writes it: `firmware` (the 4mb bundle) and
        # `variants`, the layout's file and table.
        fw4 = kw.get("firmware", f"firmware/opendmd-{UPD_VERSION}.odfw")
        obj = {"version": UPD_VERSION, "firmware": fw4,
               "variants": {"4mb": {"firmware": fw4, "layout": 4}},
               "www": f"firmware/opendmd-{UPD_VERSION}-www.pack", "www_version": f"v{UPD_VERSION}", **kw}
        (inst / name).write_text(json.dumps(obj))
        return f"{site}/install/{name}"
    srv, asked = release_site(tmp)
    site = f"http://127.0.0.1:{srv.server_port}"
    (inst / "garbage.json").write_text("<html>not json</html>")
    # 404s, the CORS refusal, the 422, the restart's 503s: on purpose.
    expected.extend([site, "/api/firmware", "/api/status"])

    def check_now(url: str | None = None) -> str:
        if url is not None:
            page.evaluate("u => localStorage.setItem('odmd.updates', JSON.stringify(u))", url)
        page.evaluate("document.querySelector('#fw-msg').textContent = ''")
        page.click("#fw-check")
        page.wait_for_function("() => { const t = document.querySelector('#fw-msg').textContent;"
                               " return t && !t.startsWith('Checking') && !document.querySelector('#fw-check').disabled; }",
                               timeout=20000)
        return page.inner_text("#fw-msg")
    upd = lambda: page.locator("#fw-upd").count()  # noqa: E731
    try:
        got = page.evaluate("async (cases) => { const { wver } = await import('/js/update.js');"
                            " return cases.map((c) => wver(c)); }", [c for c, _ in WVER_CASES])
        wrong = [(c, g) for (c, w), g in zip(WVER_CASES, got) if g != w]
        check(not wrong, f"update: wver() on {len(WVER_CASES)} web app versions (wrong: {wrong})")
        # ?updates= in the address: this player's own versions -> up to date.
        page.goto(base + "/?updates=" + urllib.parse.quote(release("current.json", version=fw0, www_version=w0)) + "#settings/updates")
        goto_view(page, "settings/updates")
        page.wait_for_selector("#fw-check", timeout=20000)
        dev = ", development build" if w0 and ("-g" in w0 or w0.endswith("-dirty")) else ""
        t = check_now()
        check(t == f"Up to date ({fw0}{dev})" and not upd(), f"update: ?updates= with the running versions -> '{t}'")
        page.goto(base + "/#settings/device")
        goto_view(page, "settings/updates")
        page.wait_for_selector("#fw-check", timeout=20000)
        t = check_now(f"{site}/install/missing.json")
        check("(404)" in t and "bad" in page.get_attribute("#fw-msg", "class") and not upd(), f"update: no release.json -> '{t}'")
        t = check_now(f"{site}/nocors/install/{Path(release('release.json')).name}")
        check(t.startswith(f"Couldn’t reach 127.0.0.1:{srv.server_port}") and not upd(), f"update: no CORS header -> '{t}'")
        t = check_now(f"{site}/install/garbage.json")
        check("not readable" in t and not upd(), f"update: a release.json that is not JSON -> '{t}'")
        t = check_now(release("old.json", version="0.0.1"))
        check(t == f"This display’s firmware ({fw0}) is newer than the latest release (0.0.1)" and not upd(),
              f"update: firmware ahead of the release -> '{t}' (no web app offered either)")
        check("/install/old.json" in asked and not any(a.startswith("/install/old.json?") for a in asked),
              "update: a feed of one's own is asked as given (no ?v=, only opendmd.dev's is told the version)")
        # A release for a newer partition table than the player's: not
        # offered, a USB install named instead.
        t = check_now(release("relayout.json", variants={"4mb": {"firmware": f"firmware/opendmd-{UPD_VERSION}.odfw", "layout": 5}}))
        check(t.startswith(f"Firmware {UPD_VERSION} is out. This firmware needs a one-time USB reinstall on this display")
              and "opendmd.dev/install" in t and not upd(), f"update: a release for another flash layout -> '{t}'")
        # A release.json without `layout` whose file is for the older table:
        # its magic gives it away after the download, nothing is sent.
        check_now(release("v3.json", variants={"4mb": {"firmware": f"firmware/opendmd-{UPD_VERSION}-v3.odfw"}}))
        page.click("#fw-upd")
        page.wait_for_function("() => /older flash layout/.test(document.querySelector('#fw-msg').textContent) && !document.querySelector('#fw-check').disabled",
                               timeout=20000)
        t = page.inner_text("#fw-msg")
        check(t.startswith("This file is for an older flash layout") and t.endswith("Nothing was installed")
              and get_json(base + "/api/firmware")["version"] == fw0 and f"/install/firmware/opendmd-{UPD_VERSION}-v3.odfw" in asked,
              f"update: a layout v3 file for a v4 player installs nothing -> '{t}'")
        # A file the release names is missing: nothing installed.
        t = check_now(release("nofile.json", firmware="firmware/nope.odfw"))
        frm = f" (from 127.0.0.1:{srv.server_port})"  # a development build's own feed is named
        check(t.startswith(f"Firmware {UPD_VERSION} is out{frm} (this display has {fw0}).") and upd() == 1, f"update: offered -> '{t}'")
        page.click("#fw-upd")
        page.wait_for_function("() => /404/.test(document.querySelector('#fw-msg').textContent) && !document.querySelector('#fw-check').disabled",
                               timeout=20000)
        t = page.inner_text("#fw-msg")
        check(t == f"The firmware isn’t on 127.0.0.1:{srv.server_port} (404)" and get_json(base + "/api/firmware")["version"] == fw0
              and get_json(base + "/api/www")["version"] == w0, f"update: a missing download installs nothing -> '{t}'")
        # The release's file for the other layout (an 8mb bundle named as the
        # 4mb one): its header gives it away, nothing is sent.
        check_now(release("crossed.json", variants={"4mb": {"firmware": f"firmware/opendmd-{UPD_VERSION}-8mb.odfw"}}))
        page.click("#fw-upd")
        page.wait_for_function("() => /not the release/.test(document.querySelector('#fw-msg').textContent) && !document.querySelector('#fw-check').disabled",
                               timeout=20000)
        t = page.inner_text("#fw-msg")
        check(t == "The firmware download is not the release it should be. Nothing was installed"
              and get_json(base + "/api/firmware")["version"] == fw0 and f"/install/firmware/opendmd-{UPD_VERSION}-8mb.odfw" in asked,
              f"update: the 8mb file named for a 4mb player installs nothing -> '{t}'")
        # The player refuses the firmware (422): no web app sent after it.
        # (`variants` is what a player reads; `firmware` is the good file.)
        check_now(release("tampered.json", variants={"4mb": {"firmware": "firmware/tampered.odfw"}}))
        page.click("#fw-upd")
        page.wait_for_function("() => /SHA-256/.test(document.querySelector('#fw-msg').textContent) && !document.querySelector('#fw-check').disabled",
                               timeout=30000)
        t = page.inner_text("#fw-msg")
        check(t.startswith("The display refused this file:") and get_json(base + "/api/firmware")["version"] == fw0
              and get_json(base + "/api/www")["version"] == w0 and "/install/firmware/tampered.odfw" in asked,
              f"update: a refused firmware stops there, the web app untouched -> '{t}'")
        # The real thing: both, then the reload.
        t = check_now(release("release.json"))
        want = f"Firmware {UPD_VERSION} is out{frm} (this display has {fw0}). Web app {UPD_VERSION} is out"
        check(t.startswith(want) and "The panel goes dark" in t and upd() == 1, f"update: both offered -> '{t}'")
        page.locator("#st-fw").screenshot(path=str(OUT / "settings-update-laptop.png"))
        page.evaluate("""() => { sessionStorage.setItem('upd', '[]');
          new MutationObserver(() => { const l = JSON.parse(sessionStorage.getItem('upd'));
            l.push(document.querySelector('#fw-msg').textContent); sessionStorage.setItem('upd', JSON.stringify(l)); })
          .observe(document.querySelector('#fw-msg'), { subtree: true, childList: true, characterData: true }); }""")
        with page.expect_navigation(timeout=90000):
            page.click("#fw-upd")
        page.wait_for_load_state()
        log = json.loads(page.evaluate("sessionStorage.getItem('upd')") or "[]")
        steps = ["Downloading the firmware", "Downloading the web app", "Sending the firmware to the display",
                 "Restarting", "Sending the web app to the display", "Updated. Reloading the page"]
        seen = [any(m.startswith(st) for m in log) for st in steps]
        check(all(seen) and "Sending the firmware to the display… 100%" in log,
              f"update: each step shown ({[st for st, ok in zip(steps, seen) if not ok]} missing; {len(log)} messages)")
        fw, w = get_json(base + "/api/firmware"), get_json(base + "/api/www")
        check(fw["version"] == UPD_VERSION and w["version"] == f"v{UPD_VERSION}" and w["ok"],
              f"update: the mock runs firmware {fw['version']}, web app {w['version']}, and the page reloaded")
        # Now a release build: `odmd.updates` (still set) and `?updates=` are
        # ignored, the feed is opendmd.dev's (a stand-in here).
        rel_asked: list[str] = []

        def official(route):
            rel_asked.append(route.request.url)
            route.fulfill(status=200, body=(inst / "release.json").read_text(),
                          headers={"content-type": "application/json", "access-control-allow-origin": "*"})
        is_feed = lambda u: u.split("?")[0] == "https://opendmd.dev/install/release.json"  # noqa: E731
        page.context.route(is_feed, official)
        page.goto(base + "/?updates=" + urllib.parse.quote(f"{site}/install/old.json") + "#settings/updates")
        goto_view(page, "settings/updates")
        page.wait_for_selector("#fw-check", timeout=20000)
        n_before = len(asked)
        t = check_now()
        # The official feed is told the firmware version and the flash layout
        # (the site counts checks by them: the site repo's site/worker/src/counts.ts), and nothing else.
        lay = get_json(base + "/api/firmware").get("variant") or ""
        feed = f"https://opendmd.dev/install/release.json?v={urllib.parse.quote(UPD_VERSION, safe='')}&layout={lay}"
        check(t == f"Up to date ({UPD_VERSION})" and not upd() and rel_asked == [feed]
              and not any(a.split("?")[0].endswith(("/old.json", "/release.json")) for a in asked[n_before:]),
              f"update: after the update (a release build) only opendmd.dev's feed is read, as {feed}, ?updates= and odmd.updates ignored -> '{t}' {rel_asked}")
        # Get beta updates (a device setting, off by default): on, the check
        # reads beta.json (told the same); off again, release.json.
        beta_asked: list[str] = []

        def official_beta(route):
            beta_asked.append(route.request.url)
            route.fulfill(status=200, body=(inst / "release.json").read_text(),
                          headers={"content-type": "application/json", "access-control-allow-origin": "*"})
        is_beta = lambda u: u.split("?")[0] == "https://opendmd.dev/install/beta.json"  # noqa: E731
        page.context.route(is_beta, official_beta)
        check(get_json(base + "/api/config").get("beta_updates") is False and not page.is_checked("#fw-beta")
              and "regular release" in page.inner_text("#fw-beta-box"),
              "update: Get beta updates is off by default, with its line")
        page.check("#fw-beta")
        deadline = time.time() + 10
        while get_json(base + "/api/config").get("beta_updates") is not True and time.time() < deadline:
            time.sleep(0.2)
        rel_asked.clear()
        t = check_now()
        bfeed = feed.replace("/release.json?", "/beta.json?")
        check(get_json(base + "/api/config")["beta_updates"] is True and t == f"Up to date ({UPD_VERSION})"
              and beta_asked == [bfeed] and not rel_asked,
              f"update: Get beta updates on (saved on the player) -> beta.json asked, as {bfeed} ('{t}' {beta_asked} {rel_asked})")
        page.uncheck("#fw-beta")
        deadline = time.time() + 10
        while get_json(base + "/api/config").get("beta_updates") is not False and time.time() < deadline:
            time.sleep(0.2)
        beta_asked.clear()
        t = check_now()
        check(get_json(base + "/api/config")["beta_updates"] is False and rel_asked == [feed] and not beta_asked,
              f"update: Get beta updates off again -> release.json asked ('{t}' {rel_asked} {beta_asked})")
        page.context.unroute(is_beta)
        page.context.unroute(is_feed)
    finally:
        for e in (site, "/api/firmware", "/api/status"):
            expected.remove(e)
        page.evaluate("localStorage.removeItem('odmd.updates')")
        put_json(base + "/api/config", {"beta_updates": False})
        put_www(base, built)  # the mock's web app version back to this build's
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)


def json_type_checks(base: str) -> None:
    """docs/api.md "Ground rules": a JSON body needs its content type."""
    def req(method, path, body, ctype):
        return status_of(urllib.request.Request(base + path, data=body, method=method,
                                                headers={"Content-Type": ctype} if ctype else {}))[0]
    j = b'{"path":"/gifs/Consoles/no-such-file.gif"}'
    for method, path in (("POST", "/api/play"), ("PUT", "/api/config"), ("PUT", "/api/schedule"), ("POST", "/api/wake"),
                         ("POST", "/api/cache/forget"), ("POST", "/api/cache/failed"), ("POST", "/api/follow/test"),
                         ("POST", "/api/files/move")):
        codes = (req(method, path, j, None), req(method, path, j, "text/plain"),
                 req(method, path, j, "application/x-www-form-urlencoded"))
        check(codes == (415, 415, 415), f"content type: {method} {path} without application/json -> {codes}")
    check(req("PUT", "/api/config", b"{}", "Application/JSON; charset=utf-8") == 200,
          "content type: 'Application/JSON; charset=utf-8' is JSON")
    check(req("POST", "/api/skip", b"", None) == 200, "content type: an empty body needs none")
    check(req("PUT", "/api/files/sets/cttest.txt", b"/gifs/x.gif\n", "text/plain") == 200
          and req("DELETE", "/api/files/sets/cttest.txt", None, None) == 200, "content type: raw uploads take any")


EVIL = """<!doctype html>
<iframe name=sink></iframe>
<form id=f method=post action="{base}/api/play" target=sink><input name=path value="{victim}"></form>
<script>fetch('{base}/api/skip', {{method: 'POST', mode: 'no-cors'}}).finally(() => document.getElementById('f').submit());</script>"""


def origin_checks(browser, base: str) -> None:
    """docs/api.md "Security": a page from elsewhere cannot drive the player
    through the browser; scripts (no Origin) and the app (its own) can."""
    host = urllib.parse.urlsplit(base).netloc
    if not get_json(base + "/api/status")["paused"]:
        post_json(base + "/api/pause", {})  # the mock advances by itself otherwise
    before = get_json(base + "/api/status")["now_playing"]
    victim = next(f"/gifs/Consoles/{f['name']}" for f in get_json(base + "/api/files?dir=/gifs/Consoles")["entries"]
                  if not f["dir"] and f["name"].endswith(".gif") and f"/gifs/Consoles/{f['name']}" != before["path"])
    ctx = browser.new_context(bypass_csp=True)
    page = ctx.new_page()
    seen: dict[str, int] = {}
    page.on("response", lambda r: r.url.startswith(base + "/api/") and seen.__setitem__(r.url[len(base):], r.status))
    # Another origin: a page served from another port on this machine.
    # (Chromium's local network checks keep a routed or made-up host from
    # reaching 127.0.0.1 at all, which would prove nothing about the mock.)
    html = EVIL.format(base=base, victim=victim).encode()

    class Evil(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *_a):
            pass
    evil = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Evil)
    threading.Thread(target=evil.serve_forever, daemon=True).start()
    try:
        page.goto(f"http://127.0.0.1:{evil.server_port}/evil.html")
        deadline = time.time() + 10
        while len(seen) < 2 and time.time() < deadline:
            page.wait_for_timeout(100)
    finally:
        ctx.close()
        evil.shutdown()
    after = get_json(base + "/api/status")["now_playing"]
    check(seen == {"/api/skip": 403, "/api/play": 403}, f"origin: another site's no-cors fetch and form post -> {seen}")
    check(after["ordinal"] == before["ordinal"] and after["path"] == before["path"],
          f"origin: nothing skipped or played (#{before['ordinal']} -> #{after['ordinal']}, {after['path']})")
    post_json(base + "/api/pause", {})

    def put_cfg(origin: str, host_hdr: str | None = None) -> int:
        hd = {"Content-Type": "application/json", "Origin": origin}
        if host_hdr:
            hd["Host"] = host_hdr
        return status_of(urllib.request.Request(base + "/api/config", data=b"{}", method="PUT", headers=hd))[0]
    code, _ = status_of(urllib.request.Request(base + "/api/skip", data=b"", method="POST", headers={"Origin": "http://evil.test"}))
    check(code == 403, f"origin: a script sending Origin http://evil.test -> {code}")
    port = host.split(":")[1]
    codes = (put_cfg(f"http://{host}"), put_cfg(f"HTTP://{host.upper()}"), put_cfg("http://opendmd.local", "opendmd.local:80"),
             put_cfg("http://opendmd.local:8080", "opendmd.local"), put_cfg(f"http://localhost:{port}"))
    check(codes == (200, 200, 200, 403, 403), f"origin: its own (any case, :80 dropped) allowed, others not {codes}")


def rebinding_and_header_checks(base: str, overlay: Path) -> None:
    """docs/api.md "Security": a Host that is not the panel's is a 421 for
    every route (DNS rebinding: the page's own name, which its Origin
    matches); the web app's files carry the CSP and nosniff; a card
    file is never a page (its image type, or a download in a sandbox)."""
    port = base.rsplit(":", 1)[1]
    for u, m in (("/", "GET"), ("/api/status", "GET"), ("/api/config", "GET"), ("/gifs/x.gif", "GET"), ("/api/skip", "POST")):
        code, _ = status_of(urllib.request.Request(base + u, method=m, data=b"" if m == "POST" else None,
                                                   headers={"Host": f"evil.example:{port}", "Origin": f"http://evil.example:{port}"}))
        check(code == 421, f"rebinding: {m} {u} with Host evil.example -> {code}")
    codes = [status_of(urllib.request.Request(base + "/api/status", headers={"Host": h}))[0]
             for h in (f"127.0.0.1:{port}", f"localhost:{port}", "opendmd.local", "OpenDMD.local:80", "opendmd-mock.local")]
    check(codes == [200] * 5, f"rebinding: the panel's own names -> 200 {codes}")
    code, hd = status_of(urllib.request.Request(base + "/index.html"))
    csp = hd.get("Content-Security-Policy") or ""
    check(code == 200 and "frame-ancestors 'none'" in csp and "script-src 'self' 'wasm-unsafe-eval'" in csp
          and hd.get("X-Content-Type-Options") == "nosniff",
          f"headers: the web app's CSP (frame-ancestors 'none') and nosniff ({csp[:60]}…)")
    code, hd = status_of(urllib.request.Request(base + "/setup"))
    check(code == 200 and "frame-ancestors 'none'" in (hd.get("Content-Security-Policy") or ""), "headers: /setup's CSP")
    gif = card_gifs()[0]
    code, hd = status_of(urllib.request.Request(base + urllib.parse.quote(gif)))
    check(code == 200 and hd.get("Content-Type") == "image/gif" and hd.get("X-Content-Type-Options") == "nosniff"
          and hd.get("Content-Security-Policy", "").startswith("sandbox") and "Content-Disposition" not in hd,
          f"headers: a GIF is image/gif, nosniff, sandboxed ({hd.get('Content-Type')})")
    for name in ("evil.html", "evil.svg", "evil.js"):
        body = b"<script>alert(1)</script>" if not name.endswith(".svg") else b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>"
        req = urllib.request.Request(base + "/api/files/gifs/" + name, data=body, method="PUT",
                                     headers={"Content-Type": "application/octet-stream"})
        urllib.request.urlopen(req, timeout=30).read()
        code, hd = status_of(urllib.request.Request(base + "/gifs/" + name))
        check(code == 200 and hd.get("Content-Type") == "application/octet-stream" and hd.get("Content-Disposition") == "attachment"
              and hd.get("Content-Security-Policy", "").startswith("sandbox") and hd.get("X-Content-Type-Options") == "nosniff",
              f"headers: /gifs/{name} on the card is a sandboxed download, never a page ({hd.get('Content-Type')})")
        urllib.request.urlopen(urllib.request.Request(base + "/api/files/gifs/" + name, method="DELETE"), timeout=30).read()
    code, hd = status_of(urllib.request.Request(base + "/filelist.txt"))
    check(code == 200 and hd.get("Content-Type") == "application/octet-stream" and hd.get("Content-Disposition") == "attachment",
          f"headers: /filelist.txt is a download ({hd.get('Content-Type')})")


def csp_checks(browser, base: str) -> None:
    """The panel's CSP as the browser enforces it (every other page here
    bypasses it, for Playwright's string-evaluated waits): each view, the
    Formulas editor's wasm and the setup page load
    with no violation. Polled with evaluate, never wait_for_function."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    page.add_init_script("""document.addEventListener('securitypolicyviolation', e =>
        (window.__csp = window.__csp || []).push(e.violatedDirective + ' ' + e.blockedURI))""")
    seen: list[str] = []
    page.on("console", lambda m: m.type == "error" and "Content Security Policy" in m.text and seen.append(m.text[:160]))

    def until(js: str, ms: int = 20000) -> bool:
        for _ in range(ms // 100):
            if page.evaluate(js):
                return True
            page.wait_for_timeout(100)
        return False
    try:
        page.goto(base + "/")
        ok = until("!!document.querySelector('#now-path') && document.querySelector('#now-path').textContent.startsWith('/')")
        missed = [] if ok else ["now"]
        for v, sel in (("library", "#view-library > *"), ("sets", "#view-sets > *"),
                       ("formulas", "#psi-ex .psi-tile"), ("settings", "#st-tabs")):
            page.evaluate(f"location.hash = '#{v}'")
            if not until(f"!!document.querySelector({json.dumps(sel)})"):
                missed.append(v)
        page.goto(base + "/setup")
        if not until("!!document.querySelector('#savewifi')"):
            missed.append("setup")
        page.wait_for_timeout(500)
        seen += page.evaluate("window.__csp || []")
        check(not missed and not seen, f"csp: the app's views and /setup load under the panel's CSP "
              f"{'clean' if not seen else seen[:3]}{f' (did not load: {missed})' if missed else ''}")
    finally:
        ctx.close()


def follow_code_checks(base: str) -> None:
    """The RePlayOS code goes only to the saved address (docs/api.md): a
    test of another host needs its own code; a new follow_host forgets it."""
    check(put_status(base, {"follow_host": "127.0.0.1:9", "follow_code": "secret-code"}) == 200
          and get_json(base + "/api/config")["follow_code_set"] is True, "follow: a host and a code saved")
    code, reply = post_code(base + "/api/follow/test", {"host": "evil.test:55356"})
    check(code == 400 and "NET CONTROL code" in (reply or {}).get("error", ""),
          f"follow: a test of another host without a code -> {code} ({reply})")
    code, _ = post_code(base + "/api/follow/test", {"host": "127.0.0.1:9"})
    check(code == 200, f"follow: the saved host without a code -> {code}")
    check(put_status(base, {"follow_host": "evil.test:55356"}) == 200 and get_json(base + "/api/config")["follow_code_set"] is False,
          "follow: a new follow_host without a code forgets the saved one")
    check(put_status(base, {"follow_host": "", "follow_code": ""}) == 200, "follow: cleared again")


def key_checks(browser, page: Page, base: str) -> None:
    """The optional API key: Settings -> Advanced -> Security, the 401s, the
    key dialog in a fresh browser, and off again. Last: nothing after it may
    need a key."""
    check(put_status(base, {"api_key": "short"}) == 400 and put_status(base, {"api_key": "has a space"}) == 400,
          "key: a bad api_key is a 400")
    cfg = get_json(base + "/api/config")
    check(cfg.get("api_key_set") is False and "api_key" not in cfg, "key: config has api_key_set false, never the key")
    # No key: one line at the top of Settings, plain words, linking to the
    # switch (js/keynag.js); never a banner over the other views.
    nag_errors: list[str] = []
    nag = new_page(browser, "laptop", nag_errors, banner=True)
    nag.goto(base + "/")
    nag.wait_for_selector("#nav", timeout=20000)
    nag.wait_for_timeout(1500)
    page_was, page = page, nag
    check(page.locator("#keynag").count() == 0 and page.locator("#main .banner:not([hidden])").count() == 0,
          "key: no banner over Now while there is no key")
    goto_view(page, "settings")
    page.wait_for_selector("#keynag", timeout=20000)
    t = page.inner_text("#keynag").replace("\xa0", " ")
    check("anyone on your WiFi" in t and "Set a key" in t and t.count("\n") == 0 and not re.search(r"cache|copy|bucket", t, re.I),
          f"key: Settings says so in one line ({t!r})")
    page.click("#keynag-set")
    page.wait_for_selector("#sec-key", timeout=20000)
    check(page.evaluate("location.hash") == "#settings/wifi",
          "key: Set a key opens Settings › WiFi, where the switch is")
    page.context.close()
    page = page_was
    goto_view(page, "settings/wifi")
    page.wait_for_selector("#sec-key", timeout=20000)
    check(not page.is_checked("#sec-key") and "plain HTTP" in page.inner_text("#st-sec"), "key: Security card, switch off")
    expected.append("/api/")  # 401s are the point from here on
    try:
        page.check("#sec-key")
        page.wait_for_selector("#sec-key-val", timeout=10000)
        key = page.input_value("#sec-key-val")
        check(re.fullmatch(r"[A-Za-z0-9]{24}", key) is not None and "It is not shown again" in page.inner_text("#st-sec"),
              f"key: a 24-character key, shown once ({key})")
        page.locator("#st-sec").screenshot(path=str(OUT / "settings-security-laptop.png"))
        check(json.loads(page.evaluate("localStorage.getItem('odmd.apiKey')")) == key, "key: kept in this browser")
        code, hd = status_of(urllib.request.Request(base + "/api/status"))
        check(code == 401 and hd.get("WWW-Authenticate") == "Bearer",
              f"key: /api/status without it -> {code}, WWW-Authenticate {hd.get('WWW-Authenticate')}")
        gif = card_gifs()[0]
        gif_url = base + urllib.parse.quote(gif)
        codes = [status_of(urllib.request.Request(u))[0] for u in (gif_url, base + "/filelist.txt", base + "/sets/x.txt",
                                                                  base + "/cache/x.gif", base + "/formulas/x.psi")]
        check(codes == [401] * 5, f"key: card files (Formulas too) without it -> {codes}")
        k = {"Authorization": "Bearer " + key}
        codes = [status_of(urllib.request.Request(base + "/api/config", headers=k))[0],
                 status_of(urllib.request.Request(base + "/api/status?key=" + key))[0],
                 status_of(urllib.request.Request(gif_url, headers=k))[0],
                 status_of(urllib.request.Request(gif_url + "?key=" + key))[0],
                 status_of(urllib.request.Request(base + "/api/status", headers={"Authorization": "Bearer wrong-wrong"}))[0]]
        check(codes == [200, 200, 200, 200, 401], f"key: the header or ?key= -> 200, a wrong one 401 {codes}")
        codes = [status_of(urllib.request.Request(base + u))[0] for u in ("/", "/index.html", "/app.js", "/js/source.js", "/licenses.txt")]
        check(codes == [200] * 5, f"key: the app's own files need none {codes}")
        check(page.locator("#st-sec .tick.bad").count() == 0 and page.is_checked("#sec-key"), "key: the switch is on, saved")
        # Shown once: a reload (the key is kept here, so no dialog) has the
        # switch on and no key in sight.
        page.reload()
        goto_view(page, "settings/wifi")
        page.wait_for_function("document.querySelector('#sec-key') && document.querySelector('#sec-key').checked", timeout=20000)
        check(page.locator("#sec-key-val").count() == 0 and page.locator("#key-dlg").count() == 0,
              "key: after a reload the switch is on, the key not shown, no dialog")
        # Another browser: the dialog; a wrong key asks again; the right one works.
        fresh: list[str] = []
        other = new_page(browser, "laptop", fresh, banner=True)
        other.goto(base + "/")
        other.wait_for_selector("#key-dlg[open]", timeout=20000)
        check("This display needs its API key" in other.inner_text("#key-dlg"), "key: a fresh browser gets the key dialog")
        other.screenshot(path=str(OUT / "key-dialog-laptop.png"))
        other.fill("#key-in", "wrong-key-wrong")
        other.click("#key-dlg button.pri")
        other.wait_for_selector("#key-dlg[open]", timeout=10000)
        check(True, "key: a wrong key asks again")
        other.fill("#key-in", key)
        other.click("#key-dlg button.pri")
        other.wait_for_function("document.querySelector('#now-path') && document.querySelector('#now-path').textContent.startsWith('/')",
                                timeout=20000)
        wait_lit(other, "#now-panel", "key: now")
        check(other.locator("#key-dlg").count() == 0 and json.loads(other.evaluate("localStorage.getItem('odmd.apiKey')")) == key,
              "key: the right key loads Now (preview lit) and is kept")
        check(other.locator("#keynag").count() == 0, "key: with a key set, no banner")
        other.context.close()
        bad = [e for e in fresh if "HTTP 401" not in e and "401 (Unauthorized)" not in e]
        check(not bad, f"key: the fresh browser's only errors are its 401s {bad[:3]}")
        # Off again: the API is open, the key forgotten here.
        page.uncheck("#sec-key")
        deadline = time.time() + 10
        while status_of(urllib.request.Request(base + "/api/config"))[0] != 200 and time.time() < deadline:
            time.sleep(0.2)
        page.wait_for_function("!JSON.parse(localStorage.getItem('odmd.apiKey') || 'null')", timeout=10000)
        check(get_json(base + "/api/config")["api_key_set"] is False and page.locator("#sec-key-val").count() == 0,
              "key: switched off -> the API is open, the key forgotten here")
    finally:
        expected.remove("/api/")


def now_sync_checks(page: Page, base: str) -> None:
    """Now's preview in step with the mock: after loading, a skip, a pause
    (the frame held) and a resume; then every sync for 8 s."""
    wait_lit(page, "#now-panel", "now")
    # In step with the mock's clock: a first sync, then two polls.
    st = wait_sync(page, 3)
    check(abs(float(st.get("drift", 1e9))) < 60, f"now: preview in step after two polls (drift {st.get('drift')} ms, rtt {st.get('rtt')} ms, {st.get('path')})")
    check(page.eval_on_selector("#now-cap", "e => e.textContent") == "", "now: no caption once in step")
    # A skip on the device (not through the UI): the preview loads the
    # new file and is in step with it.
    post_json(base + "/api/skip", {})
    st = wait_sync(page, 3, not_path=st.get("path"))
    now_path = get_json(base + "/api/status")["now_playing"]["path"]
    check(st.get("path") == now_path and abs(float(st.get("drift", 1e9))) < 60,
          f"now: a skip re-syncs to the new file (drift {st.get('drift')} ms, {st.get('path')})")
    # Paused on the device: the preview pauses and holds its frame. The file
    # is held meanwhile (the mock's 4 s dwell): its resume is what is
    # measured, two syncs after it, and the next file's first sync (the jump
    # from free-running into step, often 100 ms or more) is not that.
    dwell = get_json(base + "/mock/dwell")["s"]
    get_json(base + "/mock/dwell?s=600")
    try:
        pause_resume_checks(page, base)
    finally:
        get_json(base + f"/mock/dwell?s={dwell}")
    drifts, rtts = drift_stats(page, 8)
    print("  " + summarise("mock drift over 8 s", drifts, rtts))
    check(bool(drifts) and max(abs(d) for d in drifts) < 60, "now: every sync on the mock under 60 ms")


def pause_resume_checks(page: Page, base: str) -> None:
    """Paused on the device, the preview holds its frame; resumed, two syncs
    of the same file later it is in step."""
    post_json(base + "/api/pause", {})
    page.wait_for_function("document.querySelector('#now-drift').dataset.paused === 'true'", timeout=5000)
    page.wait_for_timeout(300)
    a = canvas_sum(page, "#now-panel")
    page.wait_for_timeout(1200)
    check(a == canvas_sum(page, "#now-panel"), "now: pausing the mock pauses the preview (frame held 1.2 s)")
    post_json(base + "/api/pause", {})
    page.wait_for_function("document.querySelector('#now-drift').dataset.paused === 'false'", timeout=5000)
    st0 = sync_state(page)
    k = int(st0["k"])
    st = wait_sync(page, k + 2)
    check(abs(float(st.get("drift", 1e9))) < 60 and st.get("path") == st0.get("path") and int(st.get("k", 0)) >= k + 2,
          f"now: resumed, still in step (drift {st.get('drift')} ms; sync {st.get('k')} of {st.get('path')}, from sync {k} of {st0.get('path')})")


def mock_pass(browser) -> None:
    overlay = OUT / "overlay"
    shutil.rmtree(overlay, ignore_errors=True)
    overlay.mkdir(parents=True)
    ota_tmp = tempfile.TemporaryDirectory(prefix="web-smoke-ota-")
    ota = ota_bundles(Path(ota_tmp.name))
    proc, base = start_mock(["--root", str(CARD), "--overlay", str(overlay), "--dwell", "4", "--ota-pub", str(ota["pub"]),
                             "--panel-trial", str(PANEL_TRIAL_S)])
    errors: list[str] = []
    try:
        print(f"\n== mock device at {base} (overlay {overlay})")
        # Preparing only while the panel is dark or paused is the default
        # (as on the device); the cache checks rely on it.
        check(get_json(base + "/api/config")["auto_prepare"] == "idle", "auto: auto_prepare defaults to idle")
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/")
        # Now
        page.wait_for_function("document.querySelector('#now-path') && document.querySelector('#now-path').textContent.startsWith('/')", timeout=20000)
        order = page.eval_on_selector_all("#view-now .transport > button:not([hidden])", "els => els.map(e => e.id)")
        check(order[:2] == ["now-skip", "now-pause"] and "pri" in page.get_attribute("#now-skip", "class"),
              f"now: the transport starts with Skip, the primary ({order})")
        lines = page.eval_on_selector_all("#view-now .nowt > div:not([hidden])", "els => els.map(e => e.textContent.trim())")
        check(len(lines) == 3 and re.match(r"^[\d,]+ played · [\d,]+ in the playlist( · Next: .+)?$", lines[2])
              and page.locator("#now-more, #now-stats, #now-follow").count() == 0 and page.is_hidden("#now-edit"),
              f"now: title, tags and position on lines of their own, no Edit for a GIF; no device stats or Follow switch here ({lines})")
        # The device's figures are Settings › Device's Status. Late frames in
        # plain words (5 ms or more, during play / at GIF changes), every late
        # frame of any size on a line of its own.
        goto_view(page, "settings/advanced")
        page.wait_for_function("/^\\d+ during play · \\d+ at GIF changes$/.test(document.querySelector('#st-late')?.textContent || '')", timeout=10000)
        m = get_json(base + "/api/status")["misses"]
        late_b = page.locator("#st-late").text_content()
        check(all(k in m for k in ("steady", "switch", "threshold_ms", "window_ms", "worst_steady_ms", "by_cause", "late_ms")),
              "now: status misses carry steady/switch/threshold_ms/window_ms beside by_cause/late_ms")
        check("Late frames, any size" in page.locator("#st-facts").text_content() and "Deadline" not in page.locator("#st-facts").text_content()
              and "5 ms" in (page.locator("#st-late").get_attribute("title") or "") and page.locator("#st-facts dt").count() >= 7,
              f"settings: Device's status reads late frames '{late_b}', the raw count beside it, the threshold in the tooltip")
        goto_view(page, "now")
        check(get_json(base + "/api/status")["manifest"] == "/sdcard/filelist.txt", "now: the default playlist is filelist.txt")
        now_sync_checks(page, base)
        events_checks(page, base)
        transition_checks(page, base)
        look_checks(page, base, True)
        boot_checks(page, base, True)
        power_checks(page, base)
        panel_checks(page, base)
        offline_checks(page, base)
        no_live_checks(page, base, True)
        no_effects_checks(page, base, True)
        sim_checks(page)
        post_json(base + "/api/skip", {})
        before = page.inner_text("#now-path")
        page.click("#now-skip")
        page.wait_for_function(f"document.querySelector('#now-path').textContent !== {json.dumps(before)}", timeout=10000)
        check(True, "now: skip advanced the device")
        page.click("#now-pause")
        page.wait_for_function("document.querySelector('#now-pause').textContent.startsWith('Resume')")
        check(get_json(base + "/api/status")["paused"], "now: pause reached the device")
        now_fav_checks(page, base, overlay)
        page.click("#now-pause")
        page.wait_for_function("document.querySelector('#now-pause').textContent.startsWith('Pause')")
        recent_checks(page, base)
        now_edit_checks(page, base)
        # Send to panel (the Library's button calls app.play; Now has no
        # path box): a real GIF, then a miss (404) and a manifest (415).
        check(page.locator("#now-play-path, #now-play").count() == 0 and page.is_hidden("#now-path"),
              "now: no card path shown, no path box")
        play = "p => import('./js/state.js').then(m => m.app.play(p))"
        gif = card_gifs()[0]
        page.evaluate(play, gif)
        cur = wait_playing(base, gif)
        check(cur == gif, f"now: Send to panel {gif} -> /api/status (got {cur})")
        page.wait_for_function(f"document.querySelector('#now-path').textContent === {json.dumps(gif)}", timeout=10000)
        expected.append("/api/play")
        page.evaluate(play, "/gifs/Consoles/no-such-file.gif")
        t = last_toast(page, "bad")
        check("isn’t on the card" in t and "/" not in t and ".gif" not in t, f"now: 404 play -> toast by title '{t}'")
        page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
        page.evaluate(play, "/filelist.txt")
        t = last_toast(page, "bad")
        check("isn’t a GIF" in t and not LEAK.search(t), f"now: 415 play -> toast '{t}'")
        page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
        no_leaks(page, "now")
        shot(page, "now", "laptop")
        expected.remove("/api/play")
        # Library, and three Mario GIFs for the cache test
        open_library(page)
        send_from_library(page, base, "library")
        check(page.locator("#lib-list .vrow:not([hidden]) input[type=checkbox]").count() == 0 and page.is_hidden("#lib-selbar"),
              "library: no checkboxes until Select")
        # The favourite of the overrides below, before Select (a row tap then
        # picks instead of opening Details): its heart, the tag and w=3 in
        # the playlist playing.
        fav_path = row_path(page, "#lib-list", 3)
        page.click(f"#lib-list .vrow[data-path={json.dumps(fav_path)}]")
        page.wait_for_selector(f"#lib-d-fav[data-path={json.dumps(fav_path)}]", timeout=60000)
        page.click("#lib-d-fav")
        page.wait_for_selector("#lib-d-fav[aria-pressed=true]", timeout=10000)
        page.click("#lib-select")
        page.wait_for_selector("#lib-selbar:not([hidden])")
        check(page.is_disabled("#lib-to-set") and page.locator("#lib-list .vrow:not([hidden]) input[type=checkbox]").count() > 0,
              "library: Select shows the checkboxes and the bar, Add to playlist disabled with none picked")
        page.click("#lib-list .vrow:not([hidden]) >> nth=0")
        page.eval_on_selector_all("#lib-list .vrow:not([hidden]) input[type=checkbox]",
                                  "els => els.slice(1, 3).forEach(e => e.click())")
        check(page.inner_text("#lib-selbar b") == "3",
              "library: in Select mode a row tap picks it (no preview); three selected")
        selected = page.evaluate("async () => { const { app } = await import('./js/state.js'); return [...app.selection]; }")
        # Per-GIF overrides on the playlist in play (filelist.txt): favourite,
        # play less, play longer 2x, loop 3, on four distinct rows.
        fav_path = row_path(page, "#lib-list", 3)
        less_path = row_path(page, "#lib-list", 4)
        long_path = row_path(page, "#lib-list", 5)
        loop_path = row_path(page, "#lib-list", 6)
        open_row_menu(page, "#lib-list", 3, via="more")
        check(page.locator("#ov-menu #ov-fav").count() == 0, "row menu: no Favourite of its own (the heart is the tag)")
        page.keyboard.press("Escape")
        open_row_menu(page, "#lib-list", 4, via="right-click")
        check(page.locator("#ov-menu #ov-hide").count() == 0, "row menu: no Hide")
        page.click("#ov-less")
        page.wait_for_selector("#ov-menu", state="detached")
        open_row_menu(page, "#lib-list", 5, via="more")
        check(page.locator("#ov-menu #ov-2x, #ov-menu #ov-secs").count() == 0, "row menu: Play longer's fields are a second step")
        page.click("#ov-longer")
        page.click("#ov-2x")
        page.wait_for_selector("#ov-menu", state="detached")
        open_row_menu(page, "#lib-list", 6, via="more")
        page.click("#ov-longer")
        page.fill("#ov-loops", "3")
        page.click("#ov-loops-set")
        page.wait_for_selector("#ov-menu", state="detached")
        check(page.locator("#lib-list .vrow:not([hidden]) >> nth=3 >> i.fav").count() == 1, "library overrides: favourite glyph")
        check(page.locator("#lib-list .vrow:not([hidden]) >> nth=4 >> i.less").count() == 1, "library overrides: play-less glyph")
        check(page.locator("#lib-list .vrow:not([hidden]) >> nth=5 >> i.long").count() == 1, "library overrides: play-longer glyph")
        check(page.locator("#lib-list .vrow:not([hidden]) >> nth=6 >> i.loop").count() == 1, "library overrides: loop glyph")
        expected_over = [
            {"path": fav_path, "w": 3},
            {"path": less_path, "w": 0.5},
            {"path": long_path, "dwell_x": 2},
            {"path": loop_path, "loops": 3},
        ]
        r = wait_overrides(base, "", len(expected_over))
        check(r["overrides"] == expected_over, f"library overrides: GET /api/overrides?set= agrees ({r['overrides']})")
        meta_file = overlay / "filelist.meta"
        want_meta = "".join(render_meta_line(p["path"], p) + "\n" for p in expected_over)
        got_meta = meta_file.read_text() if meta_file.exists() else ""
        check(got_meta == want_meta, f"library overrides: filelist.meta byte-for-byte ({got_meta!r} vs {want_meta!r})")
        st = get_json(base + "/api/status")
        check(st["overrides"] == 4 and "hidden" not in st, f"library overrides: status overrides=4, no hidden count (got {st['overrides']}/{st.get('hidden')})")
        no_leaks(page, "library (overrides menu)")
        shot(page, "override-menu", "laptop")
        # Phone: the same menu renders as a bottom sheet.
        phone = new_page(browser, "phone", errors)
        phone.goto(base + "/")
        phone.wait_for_function("document.querySelector('#now-path') && document.querySelector('#now-path').textContent.startsWith('/')", timeout=20000)
        goto_view(phone, "library")
        pick_cat(phone, "Consoles")
        phone.wait_for_function("/ of | shown/.test(document.querySelector('#lib-count').textContent)", timeout=60000)
        open_row_menu(phone, "#lib-list", 0, via="more")
        check("sheet" in (phone.get_attribute("#ov-menu", "class") or ""), "phone: override menu renders as a bottom sheet")
        shot(phone, "override-menu", "phone")
        phone.context.close()
        # Reset them all: the file goes back to gone (an empty map deletes it); the favourite's tag too.
        # (Un-hearted: its weight goes with the tag, from every playlist.)
        page.evaluate("p => import('./js/tags.js').then((m) => m.setFav([p], false))", fav_path)
        wait_until(lambda: not any(o["path"] == fav_path for o in get_json(base + "/api/overrides?set=")["overrides"]), 10)
        for idx in (4, 5, 6):
            open_row_menu(page, "#lib-list", idx, via="more")
            page.click("#ov-reset")
            page.wait_for_selector("#ov-menu", state="detached")
        deadline = time.time() + 10
        while time.time() < deadline and (meta_file.exists() and meta_file.read_text().strip()):
            page.wait_for_timeout(100)
        check(not meta_file.exists() or not meta_file.read_text().strip(),
              "library overrides: reset all -> filelist.meta gone (or empty)")
        no_leaks(page, "library")
        shot(page, "library", "laptop")
        tree_checks(browser, base, errors)
        kept_listing_checks(browser, base, errors)
        listing_queue_checks(browser, base, errors)
        thumbs_checks(browser, base, errors)
        thumbs_redrawn_checks(browser, base, errors)
        thumbs_dark_checks(browser, base, errors)
        card_swap_checks(browser, base, errors)
        editor_checks(browser, base, overlay, errors)
        target_checks(browser, base, overlay, errors)
        rename_checks(browser, base, overlay, errors)
        smart_checks(browser, base, overlay, errors)
        smart_more_checks(browser, base, overlay, errors)
        tags_checks(browser, base, overlay, errors)
        fav_more_checks(browser, base, overlay, errors)
        relink_checks(browser, base, overlay, errors)
        gif_fx_checks(browser, base, overlay, errors)
        tidy_checks(browser, base, overlay, errors)
        stop_checks(browser, base, overlay, errors)
        pill_checks(browser, base, errors)
        selection_checks(browser, base, overlay, errors)
        # Sets: opening the view reads no root playlist (nor /gifs) until
        # "Build from filters" is opened.
        fresh = new_page(browser, "laptop", errors)
        reqs: list[str] = []
        fresh.on("request", lambda r: reqs.append(urllib.parse.urlparse(r.url).path))
        fresh.goto(base + "/#sets")
        fresh.wait_for_selector("#view-sets.on")
        fresh.wait_for_selector("#sets-list [data-path='/filelist.xmas']", timeout=20000)
        fresh.wait_for_timeout(1500)
        bad = [r for r in reqs if r.startswith("/gifs") or re.fullmatch(r"/filelist\.[a-z.]+", r)]
        check(not bad and fresh.locator("#builder").count() == 0 and fresh.is_hidden("#set-editor"),
              f"sets: no editor until one is opened, no root playlist or /gifs request until Add by filter opens ({bad})")
        fresh.click("#sets-new")
        fresh.click("#set-build")
        fresh.wait_for_function("document.querySelectorAll('#b-plats .chip').length > 0", timeout=20000)
        check(any(r == "/filelist.txt" for r in reqs), "sets: opening Add by filter reads the base playlist")
        fresh.context.close()
        # Sets: the playlists by name, the default, activation by value
        goto_view(page, "sets")
        page.wait_for_selector("#sets-list [data-path='/filelist.xmas']", timeout=20000)
        rows = root_manifest_rows(page)
        check({"/filelist.txt", "/filelist.hall", "/filelist.xmas"} <= set(rows) and not any("odm" in r for r in rows),
              f"sets: root playlists listed, the obsolete ones not ({rows})")
        labels = {p: row_label(page, p) for p in ["/filelist.txt", "/filelist.hall", "/filelist.xmas"]}
        check(labels == {"/filelist.txt": "All GIFs", "/filelist.hall": "Halloween", "/filelist.xmas": "Christmas"},
              f"sets: friendly labels {labels}")
        dflt = page.eval_on_selector_all("#sets-list [data-path] .tag:not(.act)", "els => els.filter(e => e.textContent === 'Default').map(e => e.closest('[data-path]').dataset.path)")
        check(dflt == ["/filelist.txt"], f"sets: default marked on {dflt}")
        playing = page.eval_on_selector("#sets-list .tag.act", "e => e.closest('button.pl').textContent")
        check("All GIFs" in playing, f"sets: playing '{playing}'")
        sets_do(page, '/filelist.xmas', "activate")
        page.wait_for_function(f"{PLAYING}.includes('Christmas')", timeout=60000)
        st, cf = get_json(base + "/api/status"), get_json(base + "/api/config")
        check(cf["set"] == "filelist.xmas" and st["manifest"] == "/sdcard/filelist.xmas",
              f"sets: Christmas activated as set \"filelist.xmas\" ({st['entries']} entries)")
        no_leaks(page, "sets")
        shot(page, "sets-root", "laptop")
        sets_do(page, '/filelist.txt', "activate")
        page.wait_for_function(f"{PLAYING}.includes('All GIFs')", timeout=60000)
        st, cf = get_json(base + "/api/status"), get_json(base + "/api/config")
        check(cf["set"] == "" and st["manifest"] == "/sdcard/filelist.txt", "sets: All files activated as set \"\"")
        n = build_smoke_set(page)
        written = overlay / "sets" / "smoke.txt"
        want = expected_md_snes()
        got = written.read_text().split("\n")[:-1] if written.exists() else []
        check(written.exists() and got == want, f"sets: sets/smoke.txt holds the {len(want)} MD/SNES lines in order (got {len(got)}, editor {n})")
        # Replace on a saved playlist keeps it that playlist: same header, saved in place.
        page.click("#set-build")
        page.wait_for_selector("#builder #b-plats [data-platform=SNES].on", timeout=10000)
        page.click("#b-plats [data-platform=SNES]")
        page.wait_for_function("/^Replace with [1-9]/.test(document.querySelector('#b-use').textContent)", timeout=10000)
        page.click("#b-use")
        page.wait_for_selector("#builder", state="detached", timeout=5000)
        check(page.inner_text("#set-title") == "smoke" and page.is_hidden("#set-name-row"),
              f"sets: Replace keeps the playlist open as itself ({page.inner_text('#set-title')!r})")
        page.click("#set-save")
        page.wait_for_function(f"document.querySelector('#set-count').textContent.split(' ')[0] !== {json.dumps(str(n))}", timeout=10000)
        deadline = time.time() + 10
        while time.time() < deadline and len(written.read_text().split("\n")[:-1]) == len(want):
            time.sleep(0.2)
        md = written.read_text().split("\n")[:-1]
        check(0 < len(md) < len(want) and set(md) <= set(want), f"sets: saved in place with the new contents ({len(md)} of {len(want)} lines)")
        written.write_text("\n".join(want) + "\n")  # as it was, for what follows
        sets_do(page, '/sets/smoke.txt', "activate")
        page.wait_for_function(f"{PLAYING}.includes('smoke')", timeout=60000)
        st = get_json(base + "/api/status")
        check(get_json(base + "/api/config")["set"] == "smoke" and st["manifest"] == "/sdcard/sets/smoke.txt",
              f"sets: activated ({st['entries']} entries)")
        shot(page, "sets", "laptop")
        # A loaded device: the first listing of /sets after this is delivered
        # 1.2 s late (read when asked, so it still holds the file) and the
        # DELETE reaches the device late. The config change that Delete starts
        # (back to All files) lists the card before the file is gone; that
        # listing, landing after the one the delete started, must not be what
        # the page shows.
        page.evaluate("""() => {
            const f = window.fetch.bind(window);
            window.__fetch = f; window.__slow = 0;
            window.fetch = async (u, ...a) => {
                if (a[0]?.method === 'DELETE') await new Promise((k) => setTimeout(k, 150));
                const r = await f(u, ...a);
                if (String(u).includes('/api/files') && /dir=(%2F|\\/)sets/.test(String(u))) await new Promise((k) => setTimeout(k, window.__slow++ ? 0 : 1200));
                return r;
            };
        }""")
        sets_do(page, '/sets/smoke.txt', "delete")
        page.wait_for_selector("#sets-list [data-path='/sets/smoke.txt']", state="detached", timeout=10000)
        page.wait_for_timeout(1500)  # past any late listing
        check(page.locator("#sets-list [data-path='/sets/smoke.txt']").count() == 0,
              "sets: the deleted playlist stays gone when an earlier listing lands late")
        page.evaluate("() => { window.fetch = window.__fetch; }")
        check(not written.exists() and get_json(base + "/api/config")["set"] == "",
              "sets: deleted after switching back to the default")
        # Playlists: a /sets playlist's own overrides (the card copy has
        # none, so make one over the API first), favourited from the editor.
        ov_set_lines = want[:2]
        put_text(base + "/api/sets/overridetest", "\n".join(ov_set_lines) + "\n")
        # Made behind the browser's back: nudge it to reload the sets list
        # (it otherwise only does that on a config change).
        page.evaluate("async () => { const { app } = await import('./js/state.js'); await app.refreshConfig(); }")
        page.wait_for_selector("#sets-list [data-path='/sets/overridetest.txt']", timeout=20000)
        page.click("#sets-list [data-path='/sets/overridetest.txt'] button.pl")
        # The editor still shows the previous draft (smoke, MD only) until
        # open() has fetched the file: wait for its header and count, which
        # it sets together with the rows, not just for any row.
        page.wait_for_function("document.querySelector('#set-title').textContent === 'overridetest'"
                               f" && document.querySelector('#set-count').textContent.startsWith('{len(ov_set_lines)} GIFs')", timeout=20000)
        page.wait_for_selector("#set-entries .vrow[data-path]")
        ov_row_path = row_path(page, "#set-entries", 0)
        check(ov_row_path == ov_set_lines[0], f"playlists: editor opened overridetest ({ov_row_path})")
        open_row_menu(page, "#set-entries", 0, via="more")
        page.click("#ov-less")
        page.wait_for_selector("#ov-menu", state="detached")
        r = wait_overrides(base, "overridetest", 1)
        check(r["overrides"] == [{"path": ov_row_path, "w": 0.5}], f"playlists: GET /api/overrides?set=overridetest agrees ({r['overrides']})")
        ov_meta_file = overlay / "sets" / "overridetest.meta"
        want_ov_meta = render_meta_line(ov_row_path, {"w": 0.5}) + "\n"
        got_ov_meta = ov_meta_file.read_text() if ov_meta_file.exists() else ""
        check(got_ov_meta == want_ov_meta, f"playlists: sets/overridetest.meta byte-for-byte ({got_ov_meta!r})")
        check(page.locator("#set-entries .vrow:not([hidden]) >> nth=0 >> i.less").count() == 1, "playlists: play-less glyph in editor")
        reorder_checks(page, ov_set_lines)
        no_leaks(page, "playlists (overrides)")
        # Cache: the three selected GIFs as a playlist, their copies forgotten.
        goto_view(page, "library")
        page.click("#lib-to-set")
        page.click("#pl-target #pl-new")
        page.wait_for_selector("#view-sets.on")
        page.evaluate("async (sel) => { const { app } = await import('./js/state.js'); const { emit } = await import('./js/util.js'); app.draft = { paths: sel, name: '', path: '' }; emit('draft'); }", selected)
        page.fill("#set-name", "cachetest")
        page.click("#set-save-activate")
        page.wait_for_function(f"{PLAYING}.includes('cachetest')", timeout=60000)
        check(get_json(base + "/api/status")["entries"] == 3, "cache: playlist cachetest (the three selected) playing")
        forgot = [post_json(base + "/api/cache/forget", {"path": p})["removed"] for p in selected]
        check(all(forgot), f"cache: POST /api/cache/forget removed the three copies ({forgot})")
        goto_view(page, "settings/advanced")
        line = wait_cache_line(page, "0 of 3")
        check(True, f"cache: settings card reads '{line}'")
        no_leaks(page, "settings (cache)")
        # Auto prepare: playing with "idle" -> waiting; paused -> the mock's
        # simulated builder runs at full pace (it writes nothing).
        a = auto_fields(base, "auto")
        check(a["mode"] == "idle" and a["state"] == "paused" and a["reason"] == "playing", f"auto: playing -> paused ({a['state']}, {a['reason']})")
        # The ETA follows once the mock's builder has measured its full pace:
        # the earlier pauses (Now's preview, Now's Pause) can add up to a
        # file's 2 s, so it may or may not have by now.
        t = wait_auto_text(page, "^GIFs are prepared automatically when the panel is idle · 0 of 3( · about \\d+ s of idle time left)?\\.")
        a = get_json(base + "/api/cache")["auto"]
        eta = "of idle time left" in t
        check(not page.is_checked("#pc-always") and eta == (a["avg_full_s"] is not None),
              f"auto: card reads '{t}', option unticked (avg_full_s {a['avg_full_s']})")
        try:
            put_json(base + "/api/config", {"auto_prepare": "sometimes"})
            check(False, "auto: a bad auto_prepare is refused")
        except urllib.error.HTTPError as e:
            check(e.code == 400 and "idle, always or off" in e.read().decode(), f"auto: a bad auto_prepare is a {e.code}")
        post_json(base + "/api/pause", {})
        goto_view(page, "sets")
        goto_view(page, "settings/advanced")
        t = wait_auto_text(page, "^Preparing GIFs automatically while the panel is idle · [1-3] of 3 · about \\d+ s of idle time left\\.|^All GIFs are prepared\\.")
        a = auto_fields(base, "auto (paused)")
        check(a["session"] > 0 and a["avg_full_s"] == 2.0, f"auto: paused -> prepared at full pace ('{t}', session {a['session']})")
        post_json(base + "/api/pause", {})
        page.click("#pc-go")
        page.wait_for_function("document.querySelector('#pc-progress').textContent.startsWith('3 GIFs prepared')", timeout=120000)
        line = wait_cache_line(page, "3 of 3")
        check(True, f"cache: prepared -> '{line}' ({page.inner_text('#pc-progress')})")
        made = {cache_path(p): CARD / p.lstrip("/") for p in selected}
        compare_with_pack(overlay, made)
        no_leaks(page, "settings (prepared)")
        shot(page, "settings-cache", "laptop")
        t = wait_auto_text(page, "^All GIFs are prepared\\.\\s*$")
        check(True, f"auto: after preparing, the card reads '{t}'")
        page.check("#pc-always")
        check(wait_config(base, lambda c: c.get("auto_prepare") == "always").get("auto_prepare") == "always", "auto: ticked -> auto_prepare always")
        page.locator("#pc").screenshot(path=str(OUT / "settings-auto-laptop.png"))
        page.uncheck("#pc-always")
        check(wait_config(base, lambda c: c.get("auto_prepare") == "idle").get("auto_prepare") == "idle", "auto: unticked -> auto_prepare idle")
        damage_checks(page, base, overlay, selected)
        # Add GIFs: two new files into Consoles, prepared, added to cachetest.
        src_dir = OUT / "add-src"
        shutil.rmtree(src_dir, ignore_errors=True)
        src_dir.mkdir(parents=True)
        adds = []
        for i, p in enumerate(selected[:2]):
            dst = src_dir / f"SNES_Smoke_Added_{i + 1:02d}.gif"
            shutil.copy(CARD / p.lstrip("/"), dst)
            adds.append(dst)
        goto_view(page, "library")
        pick_cat(page, "Consoles")
        page.wait_for_function("/ of | shown/.test(document.querySelector('#lib-count').textContent)", timeout=60000)
        add_files(page, adds)
        # The Add GIFs dialog: both named from their own names, the second
        # the next number; then Add.
        page.wait_for_function("(e => e && e.dataset.name === 'SNES_Smoke_Added_02.gif')(document.querySelector('#dl .dl-item[data-i=\"1\"]'))", timeout=20000)
        page.click("#dl-ok")
        page.wait_for_function("document.querySelector('#lib-add-progress').textContent.startsWith('2 of 2 added')", timeout=60000)
        page.wait_for_function("[...document.querySelectorAll('#toasts .toast.ok')].some(t => t.textContent.includes('cachetest'))", timeout=60000)
        gif_paths = [f"/gifs/Consoles/{a.name}" for a in adds]
        landed = [(overlay / p.lstrip("/")).exists() for p in gif_paths]
        check(all(landed), f"add: both GIFs uploaded ({landed})")
        compare_with_pack(overlay, {cache_path(p): a for p, a in zip(gif_paths, adds)})
        plist = (overlay / "sets" / "cachetest.txt").read_text().split("\n")
        check(plist[3:5] == gif_paths and get_json(base + "/api/status")["entries"] == 5,
              f"add: both appended to cachetest ({len([l for l in plist if l])} lines)")
        r = cache_ready(base)
        check((r["prepared"], r["total"]) == (5, 5), f"add: /api/cache {r['prepared']} of {r['total']}")
        no_leaks(page, "library (add)")
        shot(page, "library-add", "laptop")
        # Deleted behind the page's back: a still or clip the Library asks for
        # before it lists Consoles again gets a 404, as it would after a PC edit.
        expected.append(gif_paths[1])
        req = urllib.request.Request(base + "/api/files" + gif_paths[1].replace(" ", "%20"), method="DELETE")
        urllib.request.urlopen(req, timeout=30).read()
        gone = not (overlay / cache_path(gif_paths[1]).lstrip("/")).exists()
        r = cache_ready(base)
        check(gone and r["prepared"] == 4, f"add: deleting a GIF took its copy with it ({r['prepared']} of {r['total']})")
        # A names list gone stale (the device's names file from before a GIF
        # came): the dialog picks a taken name, the create-only upload gets a
        # 409, and the GIF goes in under the next number; the one there is
        # left as it was.
        taken = "/gifs/Consoles/SNES_Smoke_Stale_01.gif"
        before = (CARD / selected[0].lstrip("/")).read_bytes()
        urllib.request.urlopen(urllib.request.Request(base + "/api/files" + taken, data=before, method="PUT"), timeout=30).read()
        urllib.request.urlopen(base + "/mock/stale-names?hide=" + taken, timeout=10).read()
        stale_src = src_dir / "SNES_Smoke_Stale_01.gif"
        shutil.copy(CARD / selected[1].lstrip("/"), stale_src)
        add_files(page, [stale_src])
        page.wait_for_function("(e => e && e.dataset.name === 'SNES_Smoke_Stale_01.gif')(document.querySelector('#dl .dl-item[data-i=\"0\"]'))", timeout=20000)
        page.click("#dl-ok")
        page.wait_for_function("document.querySelector('#lib-add-progress').textContent.startsWith('1 of 1 added')", timeout=60000)
        second = overlay / "gifs/Consoles/SNES_Smoke_Stale_02.gif"
        check(second.exists() and second.read_bytes() == stale_src.read_bytes() and (overlay / taken.lstrip("/")).read_bytes() == before,
              "add: a name taken since the names list was made (409) -> the GIF goes in as _02, the _01 there untouched")
        for p in (taken, "/gifs/Consoles/SNES_Smoke_Stale_02.gif"):
            urllib.request.urlopen(urllib.request.Request(base + "/api/files" + p, method="DELETE"), timeout=30).read()
        details_checks(page, base, overlay)
        fit_checks(page, base, overlay)
        drop_checks(page, overlay)
        formulas_checks(browser, base, errors)
        psi_sprite_phone(browser, base, errors)
        psi_import_checks(browser, base, errors)
        formulas_panel_checks(browser, base, errors)
        formula_keep_checks(browser, base, errors)
        formulas_playlist_checks(browser, base, overlay, errors)
        formulas_newer_panel_checks(browser, errors)
        now_formula_checks(browser, base, errors)
        now_sent_checks(browser, base, errors)
        now_identity_checks(browser, base, errors)
        formulas_remix_checks(browser, base, overlay, errors)
        import_checks(browser, base, overlay, errors)
        formulas_store_checks(browser, base, overlay, errors)
        formulas_copy_checks(browser, base, errors)
        formulas_over_checks(browser, base, errors)
        editor_page_gif_checks(browser, base, errors)
        looks_checks(browser, base, errors)
        startup_checks(browser, base, overlay, errors)
        online_checks(page)
        # Back to All files; the test playlist goes.
        goto_view(page, "sets")
        sets_do(page, '/sets/cachetest.txt', "delete")
        page.wait_for_selector("#sets-list [data-path='/sets/cachetest.txt']", state="detached", timeout=60000)
        check(get_json(base + "/api/config")["set"] == "", "cache: cachetest deleted, All files playing")
        smooth_checks(page, base, overlay)
        # Settings
        settings_tab_checks(page)
        goto_view(page, "settings/look")
        # The heading's save count before this change (an earlier save may
        # have shown, and cleared, its tick already).
        n0 = page.evaluate("+(document.querySelector('#st-tab-look .card h2 .tick')?.dataset.n || 0)")
        page.eval_on_selector("#st-brightness", "e => { e.value = 120; e.dispatchEvent(new Event('input')); }")
        check(wait_config(base, lambda c: c["brightness"] == 120)["brightness"] == 120, "settings: brightness saved as it settles, read back")
        page.wait_for_function("n => +document.querySelector('#st-tab-look .card h2 .tick').dataset.n > n", arg=n0, timeout=5000)
        tick = page.text_content("#st-tab-look .card h2 .tick")
        anim = page.eval_on_selector("#st-tab-look .card h2 .tick", "e => getComputedStyle(e).animationName")
        check(tick == "Saved ✓" and anim == "out", f"settings: the Panel heading shows Saved ✓, fading ({tick!r}, {anim})")
        page.wait_for_function("document.querySelector('#st-tab-look .card h2 .tick').textContent === ''", timeout=5000)
        check(True, "settings: the tick goes after a moment")
        goto_view(page, "settings/wifi")
        page.click("#st-scan")
        page.wait_for_selector("#st-nets .chip", timeout=15000)
        check(True, "settings: WiFi scan listed networks")
        enterprise_checks(page, base)
        hostname_checks(page, base)
        names_checks(page, base)
        platform_checks(page, base)
        version = (REPO / "opendmd-web" / "www" / "version.txt").read_text().strip()
        goto_view(page, "settings/advanced")
        page.wait_for_selector("#st-facts dt")
        facts = page.inner_text("#st-facts")
        goto_view(page, "settings/about")
        page.wait_for_selector("#st-about dt")
        about = page.inner_text("#st-about")
        check(version in about and "GIFs" in facts and "Late frames" in facts and "index" not in facts.lower(),
              f"settings: www_version {version} (About), the status without 'index'")
        www_mock_checks(page, base, version)
        api_page_checks(page, base)
        goto_view(page, "settings/play")
        opts = page.eval_on_selector_all("#st-set option", "els => els.map(e => [e.value, e.textContent])")
        check(opts[0] == ["", "All GIFs (default)"] and ["filelist.xmas", "Christmas"] in opts
              and not any("odm" in v for v, _ in opts), f"settings: playlist choices {opts[:4]}")
        for t in ("play", "look", "time", "replay", "wifi", "updates", "advanced", "about"):
            goto_view(page, f"settings/{t}")
            no_leaks(page, f"settings ({t})")
            page.evaluate("window.scrollTo(0, 0)")
            shot(page, f"settings-{t}", "laptop")
        goto_view(page, "settings/time")
        # Time: pick a zone, save, and check the POSIX TZ string landed.
        page.select_option("#tm-zone", label="Europe/Dublin")
        page.wait_for_function("document.querySelector('#tm-now').textContent.includes('Europe/Dublin')", timeout=10000)
        cfg = get_json(base + "/api/config")
        check(cfg["tz"] == "GMT0IST,M3.5.0/1,M10.5.0" and cfg["tz_name"] == "Europe/Dublin",
              f"settings: time zone saved (tz={cfg['tz']!r}, tz_name={cfg['tz_name']!r})")
        # Schedule: a weekend rule with a playlist and a brightness.
        page.click("#sc-add")
        page.wait_for_selector("#sc-edit:not([hidden])")
        for day in (1, 2, 3, 4, 5):
            page.click(f"#sc-days .chip[data-day='{day}']")  # Mon-Fri default on -> off
        for day in (6, 7):
            page.click(f"#sc-days .chip[data-day='{day}']")  # Sat/Sun default off -> on
        page.fill("#sc-from", "10:00")
        page.fill("#sc-to", "12:00")
        page.select_option("#sc-set", value="filelist.hall")
        page.eval_on_selector("#sc-bright", "e => { e.value = 40; e.dispatchEvent(new Event('input')); }")
        page.click("#sc-rule-save")
        page.wait_for_selector("#sc-rules [data-rule='0']", timeout=10000)
        sched = get_json(base + "/api/schedule")
        rule = sched["rules"][0] if sched["rules"] else {}
        check(sorted(rule.get("days", [])) == [6, 7] and rule.get("from") == "10:00" and rule.get("to") == "12:00"
              and rule.get("set") == "filelist.hall" and rule.get("brightness") == 40,
              f"settings: schedule rule saved ({sched})")
        shot(page, "settings-schedule", "laptop")
        # Night mode covering right now: the Now banner should show it.
        now_dub = datetime.now(ZoneInfo("Europe/Dublin"))
        night_from = (now_dub - timedelta(minutes=1)).strftime("%H:%M")
        night_to = (now_dub + timedelta(minutes=30)).strftime("%H:%M")
        page.check("#sc-night-on")
        page.fill("#sc-night-from", night_from)
        page.fill("#sc-night-to", night_to)
        page.select_option("#sc-night-mode", value="off")
        want = {"from": night_from, "to": night_to, "mode": "off", "brightness": 8}
        sched = wait_schedule(base, lambda s: s.get("night") == want)
        # schedule.js always sends the night brightness slider's value (8 by
        # default) alongside from/to/mode.
        check(sched.get("night") == {"from": night_from, "to": night_to, "mode": "off", "brightness": 8},
              f"settings: night mode saved ({sched.get('night')})")
        no_leaks(page, "settings (schedule)")
        # Phone: the schedule card and the Now banner.
        phone = new_page(browser, "phone", errors)
        phone.goto(base + "/")
        phone.wait_for_function("document.querySelector('#now-path') && document.querySelector('#now-path').textContent.startsWith('/')", timeout=20000)
        goto_view(phone, "settings/time")
        phone.wait_for_selector("#sc-rules [data-rule='0']", timeout=20000)
        shot(phone, "settings-schedule", "phone")
        goto_view(phone, "now")
        phone.wait_for_selector("#now-banner[data-mode='off']", timeout=15000)
        shot(phone, "now-banner", "phone")
        phone.context.close()
        # Now: the banner, waking for an hour, and resuming.
        goto_view(page, "now")
        page.wait_for_selector("#now-banner[data-mode='off']", timeout=15000)
        banner_text = page.inner_text("#now-banner")
        check("Night mode until" in banner_text and night_to in banner_text, f"now: night banner '{banner_text}'")
        st = get_json(base + "/api/status")
        check(st["mode"] == "off" and st["mode_until"] == night_to, f"now: status mode off until {st['mode_until']}")
        no_leaks(page, "now (night banner)")
        page.evaluate("window.scrollTo(0, 0)")
        shot(page, "now-banner", "laptop")
        page.click("#now-wake")
        page.wait_for_function("document.querySelector('#now-banner').textContent.includes('Schedule paused until')", timeout=15000)
        check(get_json(base + "/api/status")["mode"] == "normal", "now: woken -> status mode normal")
        page.click("#now-resume")
        page.wait_for_selector("#now-banner[data-mode='off']", timeout=15000)
        check(get_json(base + "/api/status")["mode"] == "off", "now: resumed -> back to night mode")
        # Clear the schedule: delete the rule, turn night mode off.
        goto_view(page, "settings/advanced")
        # The panel is off for the night: the builder runs, counted in nights.
        t = wait_auto_text(page, "^Preparing GIFs automatically while the panel is idle · [\\d,]+ of [\\d,]+ · about \\d+ nights? left\\.|^All GIFs are prepared\\.")
        check(True, f"auto: night mode -> '{t}'")
        no_leaks(page, "settings (auto)")
        goto_view(page, "settings/time")
        page.click("#sc-rules [data-rule='0'] >> text=Delete")
        page.wait_for_selector("#sc-rules [data-rule]", state="detached", timeout=10000)
        page.uncheck("#sc-night-on")
        sched = wait_schedule(base, lambda s: s.get("night") is None)
        check(sched == {"rules": [], "night": None}, f"settings: schedule cleared -> empty form ({sched})")
        goto_view(page, "now")
        page.wait_for_selector("#now-banner", state="hidden", timeout=15000)
        check(get_json(base + "/api/status")["mode"] == "normal", "now: schedule cleared -> status mode normal")
        sun_checks(page, base)
        dates_checks(page, base)
        goto_view(page, "settings/advanced")
        # index_state "building": set switching is disabled until it is ready.
        def building(route):
            r = route.fetch()
            route.fulfill(response=r, json={**r.json(), "index_state": "building"})
        page.route("**/api/status", building)
        page.evaluate("async () => { const { app } = await import('./js/state.js'); await app.refreshStatus(); }")
        check("updating" in page.inner_text("#st-facts"), "settings: building -> the status says the playlist is updating")
        goto_view(page, "settings/play")
        page.wait_for_function("document.querySelector('#st-set').disabled", timeout=5000)
        check(True, "settings: building -> set select disabled")
        shot(page, "settings-building", "laptop")
        goto_view(page, "sets")
        page.click("#sets-list [data-path='/filelist.xmas'] button.more")
        check(page.is_disabled("#sets-menu [data-do=activate]"), "sets: building -> Activate disabled")
        shot(page, "sets-building", "laptop")
        page.keyboard.press("Escape")
        page.unroute("**/api/status")
        goto_view(page, "settings")
        page.wait_for_function("!document.querySelector('#st-set').disabled", timeout=8000)
        check(True, "settings: ready again -> set select enabled")
        views = page.eval_on_selector_all("#nav a[data-view]", "els => els.map(e => e.querySelector('span').textContent)")
        check(views == ["Now", "Library", "Playlists", "Formulas", "Settings"] and page.locator("#view-convert, #view-create").count() == 0,
              f"nav: five views, Playlists third, no Create Art, no Convert ({views})")
        follow_code_save_checks(browser, base, errors)
        follow_checks(page, base, errors)
        font_checks(page, base, "laptop")
        phone_pass(browser, base, errors)
        now_dim_checks(browser, base, errors)
        formulas_phone_pass(browser, base, errors)
        json_type_checks(base)
        origin_checks(browser, base)
        rebinding_and_header_checks(base, overlay)
        csp_checks(browser, base)
        follow_code_checks(base)
        firmware_checks(page, base, ota)
        update_checks(page, base, ota)
        key_checks(browser, page, base)
    finally:
        proc.terminate()
        ota_tmp.cleanup()
    report_errors("mock", errors)


# --- Formulas (Library → Formulas, js/formulas.js + pkg-psi) -------------------

FORMULAS_JSON = REPO / "opendmd-web" / "www" / "formulas.json"


def bundled() -> list[dict]:
    """The bundled Formulas (formulas.json, written by make web from the
    `-- bundle` files: `[{src}]`), each with the name its `name "…"` line gives."""
    return [{**e, "name": re.search(r'^name "([^"]*)"', e["src"], re.M).group(1)} for e in json.loads(FORMULAS_JSON.read_text())]


# An example that draws over a GIF: it reads what is under it, or has layers.
def psi_over(page: Page, srcs: list[str]) -> list[bool]:
    """Which formulas draw over what is under them: info()'s bit 5, asked of
    a fresh instance of pkg-psi (the app's own rule)."""
    return page.evaluate("""async (srcs) => { const m = await import('./pkg-psi/opendmd_psi_web.js?over'); await m.default();
        return srcs.map(s => m.compile(s) && !!(m.info()[5] & 32)); }""", srcs)


def open_formulas(page: Page) -> None:
    goto_view(page, "formulas")
    page.wait_for_selector("#psi-ex .psi-tile", timeout=20000)


def formula_editor(page: Page, src: str) -> None:
    """The editor with `src` typed in (+ New formula, then the text replaced)."""
    open_formulas(page)
    page.click("#psi-new")
    page.wait_for_selector("#psi-ed #psi-src", timeout=10000)
    page.fill("#psi-src", src)
    page.wait_for_timeout(400)  # the 150 ms compile, a frame or two


def remix_open(page: Page, base: str, errors: list[str], src, name="", bad_first=False, **vals) -> Page:
    """The panel's app opened at `#remix` by `page` (as the site's page opens
    it with Open on my panel, here from the app's own origin, which it
    accepts as it does opendmd.dev), its ready answered with the Formula by
    postMessage (`bad_first`: a message of the wrong shape first). Returns
    the app's page, its editor up."""
    page.evaluate("""([src, name, vals, bad]) => addEventListener('message', function on(e) {
        if (e.data?.type !== 'opendmd-remix-ready') return;
        removeEventListener('message', on);
        if (bad) e.source.postMessage({ type: 'opendmd-remix', src: 42 }, '*');
        e.source.postMessage({ type: 'opendmd-remix', name, src, ...vals }, '*');
    })""", [src, name, vals, bad_first])
    with page.context.expect_page() as info:
        page.evaluate("u => { window.open(u, '_blank'); }", base + "/#remix")
    app = info.value
    app.on("pageerror", lambda e: errors.append(f"[remix] pageerror: {e}"))
    app.wait_for_selector("#psi-ed #psi-src", timeout=20000)
    app.wait_for_timeout(500)
    return app


def scrub(page: Page, line: int, col: float, dx: int) -> None:
    """A mouse drag of `dx` px on the text at (line, column), 0-based."""
    box = page.locator("#psi-src").bounding_box()
    cw, lh = page.evaluate("""() => { const ta = document.querySelector('#psi-src'), s = document.createElement('span');
        s.textContent = '0'.repeat(20); document.querySelector('.psi-hl').append(s);
        const w = s.getBoundingClientRect().width / 20; s.remove(); return [w, parseFloat(getComputedStyle(ta).lineHeight)]; }""")
    x, y = box["x"] + 1 + 8 + cw * (col + 0.5), box["y"] + 1 + 8 + lh * (line + 0.5)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y, steps=8)
    page.mouse.up()
    page.wait_for_timeout(400)


def psi_memory_checks(page: Page) -> None:
    """The module's bump allocator starts over between calls: thousands of
    compiles (good and bad), errors and frames leave its memory as it was."""
    grown = page.evaluate("""async () => {
        const m = await import('./pkg-psi/opendmd_psi_web.js'), w = await m.default();
        const srcs = ['loop 4\\nv = sin(x*2 + t/4)\\ngray(v)', 'gray(nope + 2x)', 'pal(fire, len(x - 0.5, y - 0.5))'];
        for (let k = 0; k < 60; k++) { m.compile(srcs[k % 3]); m.error(); m.info(); }
        const before = w.memory.buffer.byteLength;
        for (let k = 0; k < 6000; k++) { m.compile(srcs[k % 3]); m.error(); m.errorAt(); m.info(); m.frame(k, 1, 2, 3, 0, 0, 0); }
        return [before, w.memory.buffer.byteLength];
    }""")
    check(grown[0] == grown[1], f"formulas: 6,000 compiles leave the module's memory as it was ({grown})")


def psi_error_links(page: Page) -> None:
    """The editor's error code: the link to the language reference's entry
    on the project site (a new tab), the code following each new error;
    and js/psierr.js's codeOf giving every golden case in
    opendmd-psi/tests/diagnostics.txt the code the compiler's own index
    gives it (`=== E…`), so the JS table and its weighing are the Rust's."""
    a = page.locator("#psi-err a.ecode")
    check(a.inner_text() == "E201" and a.get_attribute("href") == "https://opendmd.dev/dev/psi/errors/#E201"
          and a.get_attribute("target") == "_blank" and "noopener" in (a.get_attribute("rel") or ""),
          f"formulas: the error's code links the reference ({a.get_attribute('href')})")
    page.fill("#psi-src", "gray(sine(x))")
    page.wait_for_function("document.querySelector('#psi-err a.ecode')?.textContent == 'E202'", timeout=10000)
    check(page.locator("#psi-err a.ecode").count() == 1 and page.get_attribute("#psi-err a.ecode", "href").endswith("#E202"),
          "formulas: a new error, its own code (one link)")
    cases = re.findall(r"^=== E(\d+)\n(?:.*\n)*?--- \d+:\d+ (.*)$",
                       (REPO / "opendmd-psi/tests/diagnostics.txt").read_text(encoding="utf-8"), re.M)
    bad = page.evaluate("""async (cases) => { const m = await import('./js/psierr.js');
        return cases.filter(([c, msg]) => m.codeOf(msg) !== +c).slice(0, 5); }""", cases)
    check(len(cases) >= 150 and not bad, f"formulas: psierr.js codes all {len(cases)} golden messages as the compiler's index does ({bad})")


def psi_refused_note(page: Page) -> None:
    """A Formula the panel refuses by its own figure (the VM's: 40 waves a
    pixel, ~9.5 ms with the JIT, ~44 without) is "too heavy" in the editor,
    with the panel's sentence, though the JIT would make it heavy at most
    (opendmd-core fx_psi's the_panel_and_psi_refuse_by_the_same_figure)."""
    waves = " + ".join(f"step(0.5, frac(x*{k + 2} + y*{(k * 7) % 13 + 1} + t*{k % 5 + 1}))*{k % 3 + 1}" for k in range(1, 41))
    page.fill("#psi-src", f"loop 4\ng = {waves}\npal(rainbow, frac(g/40))")
    page.wait_for_timeout(500)
    note, cap = page.inner_text("#psi-heavy"), page.inner_text("#psi-ed-cap")
    check(page.is_visible("#psi-heavy") and note.startswith("Too heavy for the panel: drawn the slow way, it would take about 44 ms a frame, and the panel allows 40 (12 over GIFs). Simplify it")
          and "too heavy for the panel" in cap and "bad" in (page.get_attribute("#psi-heavy", "class") or ""),
          f"formulas: one the panel refuses by the VM's figure says so ('{note}'; '{cap}')")
    page.fill("#psi-src", "loop 4\ngray(x)")
    page.wait_for_timeout(400)
    check(page.is_hidden("#psi-heavy") and "light for the panel" in page.inner_text("#psi-ed-cap"), "formulas: a light one, no note")


def psi_colour_checks(page: Page) -> None:
    """Colours in the code: every one's swatch shows on the editor's dark
    background, black and near-black too (a bar in the colour, ringed); the
    caret in one shows the picker's swatch under it, seeded with it; a
    colour picked rewrites it live and on change (#rgb kept short when it
    fits), one undo puts it back; the caret off it hides it."""
    src = "palette p = #000, #05020c, #220a36, #808080, #fff\npal(p, x)"
    page.fill("#psi-src", src)
    page.wait_for_timeout(400)
    sw = page.eval_on_selector_all(".psi-hl .k", """els => els.map(e => { const s = getComputedStyle(e, '::after'), r = e.getBoundingClientRect();
        return [e.textContent, s.backgroundColor, s.boxShadow, parseFloat(s.height), Math.round(r.width)]; })""")
    # The ring is the muted text colour (#8b939c), whatever the colour.
    ok = len(sw) == 5 and all("139, 147, 156" in k[2] and k[3] >= 3 for k in sw) and sw[0][1] == "rgb(0, 0, 0)" and sw[1][1] == "rgb(5, 2, 12)"
    check(ok, f"formulas: every colour has a ringed swatch, dark ones too ({sw})")
    # The highlighting stays on the text's grid: #05020c is 7 characters wide.
    cw = page.evaluate("() => { const s = document.createElement('span'); s.textContent = '0'.repeat(20); document.querySelector('.psi-hl').append(s); const w = s.getBoundingClientRect().width / 20; s.remove(); return w; }")
    check(abs(sw[1][4] - 7 * cw) <= 1, f"formulas: a colour's highlight is as wide as its text ({sw[1][4]} px, {7 * cw:.1f})")
    shot(page, "formulas-colours", "laptop")
    page.focus("#psi-src")
    at = src.index("#220a36") + 3
    page.evaluate(f"document.querySelector('#psi-src').setSelectionRange({at}, {at})")
    page.wait_for_timeout(200)
    kp = page.locator("#psi-kp")
    check(kp.is_visible() and kp.input_value() == "#220a36", f"formulas: the caret in a colour shows its picker ({kp.is_visible()}, {kp.input_value()})")
    shot(page, "formulas-colour-picker", "laptop")
    # Tab indents, there too (one undo takes it back); Esc, then Tab, reaches the picker.
    page.keyboard.press("Tab")
    tabbed = page.input_value("#psi-src")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(200)
    page.evaluate(f"document.querySelector('#psi-src').setSelectionRange({at}, {at})")
    page.wait_for_timeout(200)
    page.keyboard.press("Escape")
    page.keyboard.press("Tab")
    check(tabbed == src[:at] + "  " + src[at:] and page.evaluate("document.activeElement.id") == "psi-kp" and kp.is_visible(),
          f"formulas: Tab in a colour indents ({tabbed[:30]!r}); Esc, then Tab, reaches its picker")
    # (The browser's own picker can't be driven headless: its events instead.)
    page.evaluate("""() => { const k = document.querySelector('#psi-kp'); k.focus(); k.dispatchEvent(new Event('click'));
        k.value = '#ff8000'; k.dispatchEvent(new Event('input')); }""")
    page.wait_for_timeout(300)
    # (Live: in the highlighted code and the preview, the text itself untouched until the pick lands.)
    live = (page.input_value("#psi-src"), page.inner_text(".psi-hl"))
    page.evaluate("() => { const k = document.querySelector('#psi-kp'); k.value = '#40c0ff'; k.dispatchEvent(new Event('input')); k.dispatchEvent(new Event('change')); }")
    page.wait_for_timeout(400)
    got = page.input_value("#psi-src")
    check(live[0] == src and "#ff8000" in live[1] and got == src.replace("#220a36", "#40c0ff") and page.get_attribute("#psi-ed", "data-err") is None,
          f"formulas: a colour picked shows in its place live and goes in on change ({got!r})")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(300)
    check(page.input_value("#psi-src") == src, f"formulas: one undo puts the colour back ({page.input_value('#psi-src')!r})")
    at = src.index("#fff") + 1
    page.evaluate(f"document.querySelector('#psi-src').setSelectionRange({at}, {at})")
    page.wait_for_timeout(200)
    page.evaluate("""() => { const k = document.querySelector('#psi-kp'); k.focus(); k.dispatchEvent(new Event('click'));
        k.value = '#00ff00'; k.dispatchEvent(new Event('change')); }""")
    page.wait_for_timeout(300)
    check(page.input_value("#psi-src") == src.replace("#fff", "#0f0"), f"formulas: a short colour stays short when it can ({page.input_value('#psi-src')!r})")
    page.evaluate("document.querySelector('#psi-src').setSelectionRange(2, 2)")
    page.wait_for_timeout(200)
    check(kp.is_hidden(), "formulas: the caret off a colour hides its picker")
    # Past its line's end: no text under it (#220a36 is on line 1).
    page.fill("#psi-src", src)
    page.wait_for_timeout(300)
    page.focus("#psi-src")
    at = src.index("#220a36") + 2
    page.evaluate(f"document.querySelector('#psi-src').setSelectionRange({at}, {at})")
    page.wait_for_timeout(200)
    box, tb = kp.bounding_box(), page.locator("#psi-src").bounding_box()
    end = tb["x"] + 1 + 8 + cw * len(src.split("\n")[0])
    check(box["x"] >= end - 1, f"formulas: the picker sits past its line's end ({box['x']:.0f} >= {end:.0f})")
    # Safari: a click doesn't focus the picker (focus goes to the page); it
    # stays up and the pick goes in.
    page.evaluate("""() => { const k = document.querySelector('#psi-kp'), ta = document.querySelector('#psi-src');
        k.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); ta.blur(); }""")
    page.wait_for_timeout(200)
    up = kp.is_visible() and page.evaluate("document.activeElement === document.body")
    page.evaluate("""() => { const k = document.querySelector('#psi-kp'); k.dispatchEvent(new Event('click'));
        k.value = '#123456'; k.dispatchEvent(new Event('input')); k.dispatchEvent(new Event('change')); }""")
    page.wait_for_timeout(300)
    check(up and page.input_value("#psi-src") == src.replace("#220a36", "#123456"),
          f"formulas: a picker that never takes focus stays up and its pick goes in ({up}, {page.input_value('#psi-src')!r})")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(300)
    check(page.input_value("#psi-src") == src, f"formulas: and one undo puts it back ({page.input_value('#psi-src')!r})")
    # Chrome: the picker closed by a click back in the code, its change
    # after: the pick is in, as one undo step, and the late change is no second edit.
    page.evaluate(f"document.querySelector('#psi-src').setSelectionRange({at}, {at})")
    page.wait_for_timeout(200)
    page.evaluate("""() => { const k = document.querySelector('#psi-kp'); k.focus(); k.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
        k.dispatchEvent(new Event('click')); k.value = '#abcdef'; k.dispatchEvent(new Event('input')); }""")
    page.wait_for_timeout(200)
    page.mouse.click(tb["x"] + 1 + 8 + cw * 2.5, tb["y"] + 1 + 8 + 21 * 1.5)
    page.wait_for_timeout(200)
    page.evaluate("() => document.querySelector('#psi-kp').dispatchEvent(new Event('change'))")
    page.wait_for_timeout(300)
    got = page.input_value("#psi-src")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(300)
    check(got == src.replace("#220a36", "#abcdef") and page.input_value("#psi-src") == src,
          f"formulas: a pick closed by a click in the code goes in, one undo ({got!r}, {page.input_value('#psi-src')!r})")


def caret(page: Page) -> list[int]:
    return page.evaluate("(t => [t.selectionStart, t.selectionEnd])(document.querySelector('#psi-src'))")


def psi_fix_checks(page: Page) -> None:
    """An error with a suggestion (by its code, js/psierr.js): Fix it puts
    the suggestion in where the error is (one undo takes it back); `…` in
    it is where the caret goes. "Line N" puts the caret on the error."""
    page.click("#psi-err-line")
    page.wait_for_timeout(200)
    src = page.input_value("#psi-src")
    check(page.evaluate("document.activeElement.id") == "psi-src" and caret(page) == [src.index("tme")] * 2,
          f"formulas: Line 3 puts the caret on the error ({caret(page)})")
    page.click("#psi-fix")
    page.wait_for_timeout(400)
    fixed = page.input_value("#psi-src")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(300)
    back = page.input_value("#psi-src")
    check(fixed == "loop 4\nv = sin(x*2 + t/4)\ngray(t)" and back == src,
          f"formulas: Fix it writes the suggestion ({fixed!r}), one undo takes it back")
    got = []
    for bad, code in (("gray(sine(x))", "E202"), ("gray(sin)", "E205"), ("gray(0 < x < 0.5)", "E218"), ("gray(2x)", "E005")):
        page.fill("#psi-src", bad)
        page.wait_for_function("c => document.querySelector('#psi-err a.ecode')?.textContent == c && document.querySelector('#psi-fix')", arg=code, timeout=5000)
        page.click("#psi-fix")
        page.wait_for_timeout(300)
        got.append((page.input_value("#psi-src"), caret(page)))
    page.fill("#psi-src", "gray(foo)")
    page.wait_for_function("document.querySelector('#psi-err a.ecode')?.textContent == 'E201'", timeout=5000)
    none = page.locator("#psi-fix").count()
    # A habit from another language names a whole call (`mix(a, b, k)`): no Fix it.
    page.fill("#psi-src", "gray(lerp(0, 1, x))")
    page.wait_for_function("document.querySelector('#psi-err a.ecode')?.textContent == 'E202'", timeout=5000)
    none += page.locator("#psi-fix").count()
    check([g[0] for g in got] == ["gray(sin(x))", "gray(sin())", "gray(0 < x and x < 0.5)", "gray(2 * x)"] and got[1][1] == [9, 9] and none == 0,
          f"formulas: Fix it for E202, E205 (the caret in the brackets), E218, E005; none without a suggestion or for lerp ({got}, {none})")
    page.fill("#psi-src", "loop 4\nv = sin(x*2 + t/4)\ngray(tme)")
    page.wait_for_function("document.querySelector('#psi-err a.ecode')?.textContent == 'E201'", timeout=10000)


def psi_typing_checks(page: Page) -> None:
    """Typing code: the names that fit what is typed under the caret (Tab
    puts one in, a function with its brackets), a call's values with the
    one being typed in bold, the formula's own names; Enter keeps the
    indent and is never the list's when it is closed; `{` + Enter, `}`,
    Tab, Shift+Tab, and Esc then Tab leaving the code."""
    ta = "#psi-src"
    page.fill(ta, "")
    page.focus(ta)
    page.keyboard.type("gray(smo", delay=20)
    page.wait_for_selector("#psi-ac [role=option]", timeout=5000)
    listed = page.inner_text("#psi-ac [aria-selected=true]")
    aria = page.evaluate("(t => [t.getAttribute('aria-expanded'), t.getAttribute('aria-controls'), t.getAttribute('aria-activedescendant')])(document.querySelector('#psi-src'))")
    page.keyboard.press("Tab")
    page.wait_for_timeout(200)
    put, at = page.input_value(ta), caret(page)
    page.keyboard.type("0, 1, ", delay=20)
    page.wait_for_timeout(200)
    bold = page.inner_text("#psi-ac b") if page.locator("#psi-ac b").count() else None
    check(listed == "smoothstep(e0, e1, v)" and put == "gray(smoothstep()" and at == [16, 16] and bold == "v" and aria == ["true", "psi-ac", "psi-ac-0"],
          f"formulas: smo lists {listed!r} ({aria}), Tab puts in {put!r} (caret {at}), the third value in bold ({bold!r})")
    page.fill(ta, "palette sea = deep #024, foam #fff\nspeed = 2\ngray(sp")
    page.focus(ta)
    page.keyboard.press("Control+End")
    page.keyboard.type("e", delay=20)
    page.wait_for_selector("#psi-ac [role=option]", timeout=5000)
    own = page.inner_text("#psi-ac [aria-selected=true]")
    page.keyboard.press("Enter")
    page.keyboard.type(" * pal(sea, sea.fo", delay=20)
    page.wait_for_timeout(200)
    entry = page.inner_text("#psi-ac [aria-selected=true]")
    page.keyboard.press("Escape")
    page.wait_for_timeout(100)
    shut = page.locator("#psi-ac [role=option]").count()
    page.keyboard.press("Enter")
    check(own == "speed" and shut == 0 and entry == "sea.foam" and page.input_value(ta) == "palette sea = deep #024, foam #fff\nspeed = 2\ngray(speed * pal(sea, sea.fo\n",
          f"formulas: the formula's own names ({own!r}, {entry!r}); Esc closes the list, then Enter is a new line ({page.input_value(ta)!r})")
    page.fill(ta, "loop 4\nlayer {")
    page.focus(ta)
    page.keyboard.press("Control+End")
    page.keyboard.press("Enter")
    page.keyboard.type("v = x", delay=20)
    page.keyboard.press("Enter")
    page.keyboard.type("gray(v)", delay=20)
    page.keyboard.press("Enter")
    page.keyboard.type("}", delay=20)
    typed = page.input_value(ta)
    page.keyboard.press("Control+z")
    page.wait_for_timeout(100)
    undone = page.input_value(ta)
    check(typed == "loop 4\nlayer {\n  v = x\n  gray(v)\n}" and undone == "loop 4\nlayer {\n  v = x\n  gray(v)\n  \n}",
          f"formulas: Enter keeps the indent, {{ + Enter closes the block, }} steps onto it ({typed!r}), one undo a key ({undone!r})")
    page.fill(ta, "a = 1\nb = 2\ngray(a*b)")
    page.focus(ta)
    page.evaluate("document.querySelector('#psi-src').setSelectionRange(0, 11)")
    page.keyboard.press("Tab")
    ind = page.input_value(ta)
    page.keyboard.press("Shift+Tab")
    out = page.input_value(ta)
    page.evaluate("document.querySelector('#psi-src').setSelectionRange(0, 0)")
    page.keyboard.press("Tab")
    two = page.input_value(ta)
    page.keyboard.press("Escape")
    page.keyboard.press("Tab")
    left = page.evaluate("document.activeElement.id")
    # Esc that closes the list arms it too.
    page.focus(ta)
    page.keyboard.press("Control+End")
    page.keyboard.type(" + ab", delay=20)
    page.wait_for_selector("#psi-ac [role=option]", timeout=5000)
    page.keyboard.press("Escape")
    page.keyboard.press("Tab")
    left2 = page.evaluate("document.activeElement.id")
    check(left2 != "psi-src" and page.input_value(ta).endswith(" + ab"), f"formulas: Esc closing the list, then Tab, leaves the code too (to {left2!r})")
    check(ind == "  a = 1\n  b = 2\ngray(a*b)" and out == "a = 1\nb = 2\ngray(a*b)" and two == "  a = 1\nb = 2\ngray(a*b)" and left != "psi-src",
          f"formulas: Tab and Shift+Tab move lines two spaces ({ind!r}, {out!r}, {two!r}); Esc then Tab leaves the code (to {left!r})")


HEART = "sprite heart {\n  key . 0, R #e24\n  .R.R.\n  RRRRR\n  .RRR.\n  ..R..\n}\ndraw { spr(heart, 60, 12) }"


def undos(page: Page, n: int) -> list[str]:
    """The text after each of `n` Ctrl+Z in the code."""
    page.focus("#psi-src")
    out = []
    for _ in range(n):
        page.keyboard.press("Control+z")
        page.wait_for_timeout(250)
        out.append(page.input_value("#psi-src"))
    return out


def typed_first(page: Page, src: str) -> str:
    """`src`, then typed at its end (a step of the browser's undo of its own)."""
    page.fill("#psi-src", src)
    page.wait_for_timeout(300)
    page.focus("#psi-src")
    page.keyboard.press("Control+End")
    page.keyboard.type("\n-- typed")
    page.wait_for_timeout(400)
    return page.input_value("#psi-src")


def psi_undo_checks(page: Page) -> None:
    """Every gesture is one step of the browser's undo and leaves the steps
    before it alone (nothing rewrites the text behind the undo's back): two
    number drags, two colour picks, two sprite strokes each take two undos,
    and what was typed before them is still undone after."""
    t = typed_first(page, "gray(x*0.5)")
    scrub(page, 0, 8, 40)
    one = page.input_value("#psi-src")
    scrub(page, 0, 8, 40)
    two = page.input_value("#psi-src")
    u = undos(page, 3)
    check(t != one != two and u[0] == one and u[1] == t and u[2] != t and "-- typed" not in u[2],
          f"undo: two number drags are two undos, and the typing before them still undoes ({[t, one, two, *u]})")
    src = "palette p = #000, #f80, #fff\npal(p, x)"
    t = typed_first(page, src)
    picks = []
    for colour, to in (("#f80", "#00ff00"), ("#fff", "#0000ff")):
        page.focus("#psi-src")
        at = t.index(colour) + 1
        page.evaluate(f"document.querySelector('#psi-src').setSelectionRange({at}, {at})")
        page.wait_for_timeout(200)
        page.evaluate(f"""() => {{ const k = document.querySelector('#psi-kp'); k.focus(); k.dispatchEvent(new Event('click'));
            k.value = '{to}'; k.dispatchEvent(new Event('input')); k.dispatchEvent(new Event('change')); }}""")
        page.wait_for_timeout(300)
        picks.append(page.input_value("#psi-src"))
    u = undos(page, 3)
    check(picks == [t.replace("#f80", "#0f0"), t.replace("#f80", "#0f0").replace("#fff", "#00f")] and u[0] == picks[0] and u[1] == t and "-- typed" not in u[2],
          f"undo: two colour picks are two undos, and the typing before them still undoes ({[*picks, *u]})")
    # The name: its line written once the field changes, one step, the code's typing still undone after.
    t = typed_first(page, "gray(x)")
    page.fill("#psi-name", "Undo me")
    page.focus("#psi-src")
    page.wait_for_timeout(400)
    named = page.input_value("#psi-src")
    # (Chromium's undo is the page's: the step between is the name field's own.)
    u = undos(page, 3)
    check(named == 'name "Undo me"\n' + t and u[0] == t and "-- typed" not in u[2],
          f"undo: a name changed is one step, and the code typed before it still undoes ({[named, *u]})")
    t = typed_first(page, HEART)
    caret_at(page, t.index("key") + 1)
    page.click("#psi-blk")
    page.wait_for_selector("#psi-pic-ed", timeout=5000)
    off = page.get_attribute("#psi-blk-undo", "disabled") is not None
    strokes = []
    for u_, v_ in ((0, 0), (0, 3)):
        x, y = pic_cell(page, u_, v_)
        page.mouse.click(x, y)
        page.wait_for_timeout(300)
        strokes.append(page.input_value("#psi-src"))
    page.keyboard.press("Escape")
    u = undos(page, 3)
    check(off and strokes[0] == t.replace(".R.R.", "RR.R.") and strokes[1] == strokes[0].replace("  ..R..\n}", "  R.R..\n}") and u[0] == strokes[0] and u[1] == t and "-- typed" not in u[2],
          f"undo: two strokes are two undos, the typing before them still undoes, the dialog's Undo starts off ({off}, {[*strokes, *u]})")


def caret_at(page: Page, at: int) -> None:
    page.focus("#psi-src")
    page.evaluate(f"document.querySelector('#psi-src').setSelectionRange({at}, {at})")
    page.wait_for_timeout(300)


def pic_cell(page: Page, u: int, v: int) -> tuple[float, float]:
    """Where cell (u, v) of the open picture is on the page."""
    b = page.locator("#psi-pic").bounding_box()
    w, n = page.evaluate("() => { const c = document.querySelector('#psi-pic'); return [parseFloat(c.style.width), c.getAttribute('aria-label')]; }")
    cols = int(re.search(r"(\d+) by", n).group(1))
    cs = w / cols
    return b["x"] + cs * (u + 0.5), b["y"] + cs * (v + 0.5)


def psi_sprite_checks(page: Page) -> None:
    """A sprite's picture editor and a palette's strip (js/fsprite.js): the
    caret in a sprite shows Edit the picture; a cell painted rewrites its row
    (the preview compiles it) and one undo restores it; a drag is one undo
    too; rows, columns and a key colour go in as text. The caret in a
    palette shows Edit the palette, whose strip is the panel's pal() (the
    same module, another instance, compiling the formula's own lines) and
    leaves the editor's formula playing; dragging a colour reorders the line
    (one undo), a name goes in; Neon city's palette over six lines keeps
    its lines."""
    page.fill("#psi-src", HEART)
    page.wait_for_timeout(400)
    caret_at(page, HEART.index(".R.R.") + 2)
    blk = page.locator("#psi-blk")
    check(blk.is_visible() and blk.inner_text() == "Edit the picture", "sprites: the caret in a sprite shows Edit the picture")
    caret_at(page, len(HEART) - 3)
    check(blk.is_hidden(), "sprites: the caret out of the block hides it")
    caret_at(page, HEART.index("key") + 1)
    shot(page, "formulas-sprite-button", "laptop")
    blk.click()
    page.wait_for_selector("#psi-pic-ed", timeout=5000)
    keys = page.eval_on_selector_all("#psi-pic-ed .psi-keys button", "els => els.map(e => [e.dataset.ch, e.getAttribute('aria-pressed')])")
    check(keys == [[".", "false"], ["R", "true"]] and page.inner_text("#psi-pic-size") == "5 × 4",
          f"sprites: the picture's key to paint with (its colour picked first) and its size ({keys}, {page.inner_text('#psi-pic-size')})")
    before = canvas_sum(page, "#psi-ed-panel")
    x, y = pic_cell(page, 0, 0)
    page.mouse.click(x, y)
    page.wait_for_timeout(400)
    got = page.input_value("#psi-src")
    check(got == HEART.replace(".R.R.", "RR.R.") and page.get_attribute("#psi-ed", "data-err") is None and canvas_sum(page, "#psi-ed-panel") != before,
          f"sprites: a cell painted rewrites its row and the preview ({got!r})")
    shot(page, "formulas-sprite-editor", "laptop")
    page.focus("#psi-src")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(300)
    check(page.input_value("#psi-src") == HEART, f"sprites: one undo puts the row back ({page.input_value('#psi-src')!r})")
    # A drag across a row with the see-through character: one undo for the stroke.
    # (The picture closed first, as a tap in the code would: open, it may cover the button.)
    page.keyboard.press("Escape")
    caret_at(page, HEART.index("key") + 1)
    blk.click()
    page.wait_for_selector("#psi-pic-ed", timeout=5000)
    page.click("#psi-pic-ed .psi-keys button[data-ch='.']")
    x0, y0 = pic_cell(page, 0, 1)
    x1, _ = pic_cell(page, 4, 1)
    page.mouse.move(x0, y0)
    page.mouse.down()
    page.mouse.move(x1, y0, steps=10)
    page.mouse.up()
    page.wait_for_timeout(300)
    dragged = page.input_value("#psi-src")
    page.click("#psi-blk-undo")
    page.wait_for_timeout(300)
    check(dragged == HEART.replace("RRRRR", ".....") and page.input_value("#psi-src") == HEART and page.locator("#psi-pic-ed").is_visible(),
          f"sprites: a drag paints a row, the editor's Undo takes the stroke back at once ({dragged!r})")
    page.click("#psi-pic-c\\+")
    page.click("#psi-pic-r\\+")
    page.wait_for_timeout(300)
    grown = page.input_value("#psi-src")
    page.evaluate("() => { const k = document.querySelector('#psi-pic-add'); k.value = '#00ff00'; k.dispatchEvent(new Event('change')); }")
    page.wait_for_timeout(400)
    keyed = page.input_value("#psi-src")
    want = "sprite heart {\n  key . 0, R #e24\n  .R.R..\n  RRRRR.\n  .RRR..\n  ..R...\n  ......\n}"
    check(grown.startswith(want) and keyed.startswith(want.replace("#e24", "#e24, A #00ff00")) and page.inner_text("#psi-pic-size") == "6 × 5"
          and page.get_attribute("#psi-pic-ed .psi-keys button[data-ch='A']", "aria-pressed") == "true" and page.get_attribute("#psi-ed", "data-err") is None,
          f"sprites: a column, a row (see-through) and a key colour go in as text ({keyed!r})")
    page.keyboard.press("Escape")

    # A palette: its strip is the panel's pal(); the editor's formula plays on.
    src = "palette p = #000, #f80, #fff\npal(p, 1 - x)"
    page.fill("#psi-src", src)
    page.wait_for_timeout(500)
    before = canvas_sum(page, "#psi-ed-panel")
    caret_at(page, 3)
    check(blk.is_visible() and blk.inner_text() == "Edit the palette", f"palettes: the caret in a palette shows Edit the palette ({blk.inner_text()})")
    blk.click()
    page.wait_for_selector("#psi-pal-ed", timeout=5000)
    page.wait_for_timeout(300)
    check(canvas_sum(page, "#psi-ed-panel") == before, "palettes: the editor's formula plays on after the strip is read")
    psi_strip_matches(page, "palette p = #000, #f80, #fff", "p", "palettes: the strip")
    chips = page.locator("#psi-pal-list .psi-pe input[type=color]")
    a, c = chips.nth(0).bounding_box(), chips.nth(2).bounding_box()
    page.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
    page.mouse.down()
    page.mouse.move(c["x"] + c["width"] / 2, c["y"] + c["height"] / 2, steps=10)
    page.mouse.up()
    page.wait_for_timeout(400)
    moved = page.input_value("#psi-src")
    check(moved == "palette p = #f80, #fff, #000\npal(p, 1 - x)", f"palettes: a colour dragged to the end reorders the line ({moved!r})")
    psi_strip_matches(page, "palette p = #f80, #fff, #000", "p", "palettes: the strip, reordered,")
    shot(page, "formulas-palette-editor", "laptop")
    page.focus("#psi-src")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(300)
    check(page.input_value("#psi-src") == src, f"palettes: one undo puts the order back ({page.input_value('#psi-src')!r})")
    page.keyboard.press("Escape")

    # Neon city: a palette of 28 named and bare colours over six lines.
    neon = unheader((REPO / "opendmd-web/formulas/neon-city.psi").read_text(encoding="utf-8"))
    lines = neon.split("\n")
    first = next(i for i, l in enumerate(lines) if l.startswith("palette city"))
    pal = "\n".join(lines[first:first + 6])
    page.fill("#psi-src", neon)
    page.wait_for_timeout(600)
    caret_at(page, neon.index("farTower"))
    blk.click()
    page.wait_for_selector("#psi-pal-ed", timeout=5000)
    page.wait_for_timeout(300)
    n = page.locator("#psi-pal-list .psi-pe").count()
    check(n == 28, f"palettes: Neon city's palette over six lines has its 28 colours ({n})")
    psi_strip_matches(page, pal, "city", "palettes: Neon city's strip")
    shot(page, "formulas-palette-neon", "laptop")
    lab = page.locator("#psi-pal-list .psi-pe input[type=text]").nth(1)
    lab.fill("night")
    lab.press("Enter")
    page.wait_for_timeout(500)
    got = page.input_value("#psi-src")
    check(got == neon.replace("black #000, #05020c,", "black #000, night #05020c,") and page.get_attribute("#psi-ed", "data-err") is None,
          f"palettes: a colour named goes in, the lines kept ({got[got.index('palette'):got.index('palette') + 80]!r})")
    page.keyboard.press("Escape")
    # Refused: a name the palette has (`step`) or another colour's.
    caret_at(page, neon.index("farTower"))
    page.click("#psi-blk")
    page.wait_for_selector("#psi-pal-ed", timeout=5000)
    before = page.input_value("#psi-src")
    for v in ("step", "kerb"):
        lab = page.locator("#psi-pal-list .psi-pe input[type=text]").nth(2)
        lab.fill(v)
        lab.press("Enter")
        page.wait_for_timeout(300)
    check(page.input_value("#psi-src") == before and lab.input_value() == "", f"palettes: a name the palette has or another colour has is refused ({lab.input_value()!r})")
    page.keyboard.press("Escape")
    # Taken away across lines: a comment between them stays, on its line.
    src = "palette p = #000, #f80, -- warm\n  #fff, #0f0\npal(p, x)"
    page.fill("#psi-src", src)
    page.wait_for_timeout(400)
    caret_at(page, 3)
    page.click("#psi-blk")
    page.wait_for_selector("#psi-pal-ed", timeout=5000)
    for _ in range(2):
        page.locator("#psi-pal-list .psi-pe button").nth(1).click()
        page.wait_for_timeout(300)
    got = page.input_value("#psi-src")
    check(got == "palette p = #000, #0f0 -- warm\npal(p, x)" and page.get_attribute("#psi-ed", "data-err") is None,
          f"palettes: colours taken away across lines keep the comment between them ({got!r})")
    # Escape mid-drag: nothing changes, and letting go after it does nothing.
    a, c = (page.locator("#psi-pal-list .psi-pe input[type=color]").nth(k).bounding_box() for k in (0, 1))
    page.mouse.move(a["x"] + 10, a["y"] + 10)
    page.mouse.down()
    page.mouse.move(c["x"] + 30, c["y"] + 10, steps=6)
    page.keyboard.press("Escape")
    page.mouse.up()
    page.wait_for_timeout(300)
    check(page.input_value("#psi-src") == got and page.locator("#psi-pal-ed").count() == 0, f"palettes: Escape mid-drag drops the drag ({page.input_value('#psi-src')!r})")
    # A sprite with frames: frame 1 is painted, its size kept (the others are the same size),
    # the other frames and the key's characters they use untouched; no Replace from a picture.
    framed = "sprite w[2] {\n  key . 0, R #e24, B #24e\n  .R.\n  R.R\n\n  B.B\n  .B.\n}\ngray(w[t*2][px, py])"
    page.fill("#psi-src", framed)
    page.wait_for_timeout(400)
    caret_at(page, framed.index("key") + 1)
    check(blk.is_visible() and blk.inner_text() == "Edit the picture", "frames: the caret in a sprite with frames shows Edit the picture")
    blk.click()
    page.wait_for_selector("#psi-pic-ed", timeout=5000)
    offs = [page.is_disabled(f"#psi-pic-{b}") for b in ("c\\+", "c-", "r\\+", "r-")]
    check(page.inner_text("#psi-pic-size") == "3 × 2, frame 1 of 2" and all(offs),
          f"frames: frame 1 of 2, its size buttons off ({page.inner_text('#psi-pic-size')}, {offs})")
    check(page.locator("#psi-pic-imp").count() == 0 and page.locator("#psi-pic-frames").is_visible(),
          "frames: no Replace from a picture, and a line saying why")
    page.click("#psi-pic-ed .psi-keys button[data-ch='R']")
    x, y = pic_cell(page, 1, 1)
    page.mouse.click(x, y)
    page.wait_for_timeout(400)
    painted = page.input_value("#psi-src")
    check(painted == framed.replace("  R.R\n", "  RRR\n") and page.get_attribute("#psi-ed", "data-err") is None,
          f"frames: a cell painted rewrites frame 1's row, frame 2 untouched ({painted!r})")
    page.evaluate("() => { const k = document.querySelector('#psi-pic-add'); k.value = '#00ff00'; k.dispatchEvent(new Event('change')); }")
    page.wait_for_timeout(400)
    keyed = page.input_value("#psi-src")
    check(keyed == painted.replace("B #24e", "B #24e, A #00ff00") and page.get_attribute("#psi-ed", "data-err") is None,
          f"frames: a key colour goes in, B (frame 2's) kept ({keyed!r})")
    page.keyboard.press("Escape")
    # A character in frame 2 that isn't in the key: no editor (it couldn't write that frame back).
    bad = framed.replace("  .B.\n", "  .Z.\n")
    page.fill("#psi-src", bad)
    page.wait_for_timeout(400)
    caret_at(page, bad.index("key") + 1)
    check(page.locator("#psi-blk").is_hidden(), "frames: a character in frame 2 that isn't in the key: no picture editor")
    # An unclosed sprite (its `}` missing): its rows would run into the code after it, so no editor.
    page.fill("#psi-src", "sprite s {\n  key . 0, X 1\n  .X.\ndraw {\n  dot(1, 1)\n}\ngray(0)")
    page.wait_for_timeout(400)
    caret_at(page, 30)
    check(page.locator("#psi-blk").is_hidden(), "sprites: an unclosed sprite has no picture editor")


def unheader(t: str) -> str:
    l = t.split("\n")
    while l and re.match(r"^-- (author|licen[cs]e|bundle)", l[0]):
        l.pop(0)
    return "\n".join(l)


def psi_strip_matches(page: Page, pal: str, name: str, what: str) -> None:
    """The open palette strip's 128 colours are those Psi itself draws for
    `pal(name, x)` under the palette's own lines (another instance of the
    module, so not the editor's)."""
    got = page.evaluate("""async ([pal, name]) => {
        const m = await import('./pkg-psi/opendmd_psi_web.js?strip'), w = await m.default();
        if (!m.compile(pal + '\\npal(' + name + ', x)')) return 'no: ' + m.error();
        m.frame(0, 10, 9, 30, -2147483648, -2147483648, -2147483648);
        const ref = Array.from(new Uint8Array(w.memory.buffer, m.pixels(), 384));
        const d = document.querySelector('#psi-pal-strip').getContext('2d').getImageData(0, 0, 128, 1).data, s = [];
        for (let i = 0; i < 128; i++) s.push(d[i * 4], d[i * 4 + 1], d[i * 4 + 2]);
        return s.join() === ref.join() ? 'same' : s.slice(0, 12).join() + ' / ' + ref.slice(0, 12).join();
    }""", [pal, name])
    check(got == "same", f"{what} is the panel's pal() ({got})")


def psi_sprite_phone(browser, base: str, errors: list[str]) -> None:
    """On a phone: fsprite.js loads only for a formula with a sprite or a
    palette; a tap in a sprite shows Edit the picture, the picture's cells
    are 22 px (no pinching), a tap paints and its undo is there."""
    page = new_page(browser, "phone", errors)
    loaded: list[str] = []
    page.on("request", lambda r: "fsprite.js" in r.url and loaded.append(r.url))
    page.goto(base + "/#formulas")
    formula_editor(page, "gray(x)")
    caret_at(page, 2)
    check(not loaded and page.locator("#psi-blk").count() == 0, f"sprites: a formula without a sprite or a palette doesn't load fsprite.js ({loaded})")
    page.fill("#psi-src", HEART)
    page.wait_for_timeout(400)
    caret_at(page, HEART.index(".R.R.") + 1)
    page.locator("#psi-blk").tap()
    page.wait_for_selector("#psi-pic-ed.sheet", timeout=5000)
    w = page.evaluate("parseFloat(document.querySelector('#psi-pic').style.width)")
    x, y = pic_cell(page, 4, 3)
    page.touchscreen.tap(x, y)
    page.wait_for_timeout(400)
    got = page.input_value("#psi-src")
    shot(page, "formulas-sprite-editor", "phone")
    page.locator("#psi-blk-undo").tap()
    page.wait_for_timeout(300)
    check(w / 5 >= 20 and got == HEART.replace("..R..\n}", "..R.R\n}") and page.input_value("#psi-src") == HEART
          and len(loaded) == 1, f"sprites (phone): fsprite.js loaded, cells of {w / 5:.0f} px, a tap paints ({got[-40:]!r}), Undo takes it back")
    page.context.close()


# --- A sprite from a picture (js/fimport.js) --------------------------------
# Fixtures are drawn here, in code (our own pixels, never a third-party
# picture): a PNG writer of its own (no colour chunks, so the browser reads
# exactly these bytes), Pillow for the GIF and JPEG.

def imp_png(w: int, h: int, px: list, *, mode: int = 6, depth: int = 8, plte: bytes = b"", trns: bytes = b"", interlace: int = 0) -> bytes:
    """A PNG of `px` (a row-major list: RGBA tuples for colour type 6, RGB
    for 2, indices for 3), unfiltered, with no gAMA/sRGB/iCCP chunk. Only
    non-interlaced images are written row by row here (interlaced ones come
    from imp_png_adam7)."""
    import struct

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = bytearray()
    n = {6: 4, 2: 3, 3: 1, 0: 1, 4: 2}[mode]
    for y in range(h):
        raw.append(0)
        for x in range(w):
            v = px[y * w + x]
            v = (v,) if isinstance(v, int) else v
            for c in v[:n]:
                raw += struct.pack(">H", c) if depth == 16 else bytes([c])
    out = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, mode, 0, 0, interlace))
    if plte:
        out += chunk(b"PLTE", plte)
    if trns:
        out += chunk(b"tRNS", trns)
    return out + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")


# The 8 × 8 picture: four colours and see-through, each count its own (so
# the key's order is the counts' alone): . 28, R 16, G 10, B 6, W 4.
IMP_ROWS = ["..RRRR..", ".RRRRRR.", "RRGGGGRR", "RGGWWGGR", ".GBWWBG.", "..BBBB..", "........", "........"]
IMP_RGBA = {".": (0, 0, 0, 0), "R": (255, 0, 0, 255), "G": (0, 255, 0, 255), "B": (0, 0, 255, 255), "W": (255, 255, 255, 255)}
IMP_BASE = "loop 8\nhsv(x, 1, 1)"


def imp_pixels(rows: list[str], cols: dict) -> list:
    return [cols[c] for r in rows for c in r]


def imp_gradient(w: int = 200, h: int = 100) -> bytes:
    """A smooth two-way gradient: thousands of colours."""
    return imp_png(w, h, [((x * 255) // (w - 1), (y * 255) // (h - 1), 128) for y in range(h) for x in range(w)], mode=2)


def imp_scene() -> bytes:
    """Our own little scene for the screenshots: a dusk sky, a sun, two hills
    and a star or two (Den 16's colours)."""
    import io
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (160, 80), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for y in range(80):
        k = y / 79
        d.line([(0, y), (159, y)], fill=(int(22 + 200 * k), int(29 + 70 * k), int(82 + 20 * k), 255))
    d.ellipse([96, 20, 136, 60], fill=(247, 165, 49, 255))
    d.ellipse([-40, 50, 90, 140], fill=(47, 158, 79, 255))
    d.ellipse([60, 58, 200, 150], fill=(20, 83, 45, 255))
    for x, y in ((20, 10), (52, 22), (80, 8)):
        d.point((x, y), fill=(255, 255, 255, 255))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def imp_pil(fmt: str, w: int = 32, h: int = 16, **kw) -> bytes:
    import io
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), (20, 30, 120))
    ImageDraw.Draw(im).rectangle([w // 4, h // 4, 3 * w // 4, 3 * h // 4], fill=(240, 200, 40))
    b = io.BytesIO()
    im.save(b, fmt, **kw)
    return b.getvalue()


def imp_expected_block(rows: list[str], key: str, name: str = "pic") -> str:
    return f"sprite {name} {{\n  key {key}\n" + "".join(f"  {r}\n" for r in rows) + "}"


def imp_give(page: Page, data: bytes, name: str = "art.png", mime: str = "image/png", via: str = "file") -> None:
    """A picture into the editor: chosen with Picture… (the file input), dropped on the code, or pasted."""
    import base64
    if via == "file":
        page.set_input_files("#psi-pic-file", files=[{"name": name, "mimeType": mime, "buffer": data}])
        return
    page.evaluate("""([b, name, mime, via]) => {
        const f = new File([Uint8Array.from(atob(b), (c) => c.charCodeAt(0))], name, { type: mime }), dt = new DataTransfer();
        dt.items.add(f);
        const ta = document.querySelector('#psi-src');
        if (via === 'drop') { ta.dispatchEvent(new DragEvent('dragover', { dataTransfer: dt, bubbles: true, cancelable: true })); ta.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true })); }
        else { ta.focus(); ta.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })); }
    }""", [base64.b64encode(data).decode(), name, mime, via])


def imp_open(page: Page, data: bytes, name: str = "art.png", mime: str = "image/png", via: str = "file") -> None:
    imp_give(page, data, name, mime, via)
    page.wait_for_selector("#psi-imp", timeout=10000)
    imp_settle(page)


def imp_settle(page: Page) -> None:
    """The dialog's next frame drawn (it updates once a frame)."""
    page.wait_for_timeout(120)
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def imp_pick(page: Page, sel: str, value: str) -> None:
    page.select_option(sel, value)
    imp_settle(page)


def imp_add(page: Page) -> str:
    page.click("#psi-imp-go")
    page.wait_for_selector("#psi-imp", state="detached", timeout=5000)
    page.wait_for_timeout(400)
    return page.input_value("#psi-src")


def imp_rows(page: Page) -> list[str]:
    return page.get_attribute("#psi-imp-grid", "data-rows").split("\n")


def imp_key(text: str, name: str = "pic") -> list[str]:
    """The key entries of sprite `name` in `text`: ["R #f00", …]."""
    m = re.search(rf"^[ \t]*sprite {name} \{{\n[ \t]*key ([^\n]*)", text, re.M)
    return [e.strip() for e in m.group(1).split(",")] if m else []


def imp_toast(page: Page) -> str:
    page.wait_for_selector(".toast.bad", timeout=10000)
    return page.locator(".toast.bad").last.inner_text()


def psi_import_checks(browser, base: str, errors: list[str]) -> None:
    """A sprite from a picture (js/fimport.js). Green: fimport.js is never
    fetched before a picture comes; an 8 × 8 picture of four colours and
    see-through "As it is" is exactly the block expected, placed after the
    header with its draw line, compiles, and one undo takes it out; the same
    import twice is the same text; a picture again over a sprite whose key
    characters were renamed keeps them (Replace from a picture… in the
    picture editor); a 200 × 100 gradient at 64 × 32 is 16 keys, 32 rows of
    64, 273 numbers, and the 2 and 4 tiers 67 and 133; a palette's colours
    only; an SVG with only a viewBox; a GIF and a JPEG; dropped and pasted
    pictures; a text paste untouched. Red: sizes typed past 64 × 32 held to
    it; a file past 8 MB and a picture past 4,096 pixels refused with a
    sentence; 256 colours end at 16; a nearly full store and a paint limit
    reached say so in red with Add off and the text as it was; a text file
    called .png and an HTML page around an SVG refused; a corpus of hostile
    SVGs loads nothing, runs nothing and leaves the page answering; Cancel
    leaves the text and its undo alone."""
    import base64
    page = new_page(browser, "laptop", errors)
    asked: list[str] = []
    page.on("request", lambda r: asked.append(r.url))
    page.goto(base + "/#formulas")
    formula_editor(page, IMP_BASE)
    check(page.locator("#psi-pic-btn").is_visible() and not any("fimport.js" in u for u in asked),
          f"import: Picture… is in the code's toolbar and fimport.js isn't fetched before a picture comes ({[u for u in asked if 'fimport' in u]})")
    art = imp_png(8, 8, imp_pixels(IMP_ROWS, IMP_RGBA))
    imp_open(page, art, "my art.png")
    imp_pick(page, "#psi-imp-size", "as")
    want_key = ". 0, R #f00, G #0f0, B #00f, W #fff"
    blk = imp_expected_block(IMP_ROWS, want_key)
    want = f"loop 8\n{blk}\ndraw {{ spr(pic, 60, 12) }}\nhsv(x, 1, 1)"
    cost_line = page.inner_text("#psi-imp-cost")
    cap = page.inner_text("#psi-imp")
    check("Use pictures you made or may share." in cap and "my art" not in cap and "my art" not in page.input_value("#psi-src"),
          "import: the dialog says to use your own pictures, and the file's name is nowhere")
    got = imp_add(page)
    check(got == want and page.get_attribute("#psi-ed", "data-err") is None and any("fimport.js" in u for u in asked),
          f"import: 8 x 8, four colours and see-through, As it is -> exactly the block, after the header, drawn in the middle; it compiles ({got!r})")
    check(cost_line.startswith("This picture: 14 numbers. The Formula would use 14 of 1,024 · 4 of 127 colours"), f"import: its cost line ({cost_line!r})")
    u = undos(page, 1)
    check(u[0] == IMP_BASE, f"import: one undo takes the sprite out ({u[0]!r})")
    imp_open(page, art, "my art.png")
    imp_pick(page, "#psi-imp-size", "as")
    again = imp_add(page)
    check(again == got, "import: the same picture twice is the same text")
    # Renamed in the text (R is now x), then the picture changed a little and
    # put in again over it from its picture editor: x stays x.
    renamed = again.replace("R #f00", "x #f00")
    for r in IMP_ROWS:
        renamed = renamed.replace("  " + r + "\n", "  " + r.replace("R", "x") + "\n", 1)
    page.fill("#psi-src", renamed)
    page.wait_for_timeout(400)
    caret_at(page, renamed.index("key") + 1)
    page.click("#psi-blk")
    page.wait_for_selector("#psi-pic-ed", timeout=5000)
    rows2 = IMP_ROWS[:7] + ["R......."]
    with page.expect_file_chooser() as fc:
        page.click("#psi-pic-imp")
    fc.value.set_files(files=[{"name": "art2.png", "mimeType": "image/png", "buffer": imp_png(8, 8, imp_pixels(rows2, IMP_RGBA))}])
    page.wait_for_selector("#psi-imp", timeout=10000)
    imp_settle(page)
    imp_pick(page, "#psi-imp-size", "as")
    title = page.inner_text("#psi-imp-go")
    re_got = imp_add(page)
    want_re = renamed.replace("  ........\n}", "  x.......\n}")
    check(title == "Replace pic" and re_got == want_re, f"import: again over a sprite whose keys were renamed: x kept, the new row in ({title!r}, {re_got!r})")

    # The gradient: 64 × 32, 16 keys, 32 rows of 64, 273 numbers; the tiers 67 and 133.
    page.fill("#psi-src", IMP_BASE)
    page.wait_for_timeout(400)
    imp_open(page, imp_gradient(), "gradient.png")
    imp_pick(page, "#psi-imp-size", "64x32")
    rows = imp_rows(page)
    c16 = page.inner_text("#psi-imp-cost")
    page.click("#psi-imp-tier button[data-k='2']")
    imp_settle(page)
    c2 = page.inner_text("#psi-imp-cost")
    page.click("#psi-imp-tier button[data-k='4']")
    imp_settle(page)
    c4 = page.inner_text("#psi-imp-cost")
    page.click("#psi-imp-tier button[data-k='16']")
    imp_settle(page)
    grad = imp_add(page)
    keys = imp_key(grad)
    check(len(rows) == 32 and all(len(r) == 64 for r in rows) and len(keys) == 16 and c16.startswith("This picture: 273 numbers")
          and c2.startswith("This picture: 67 numbers") and c4.startswith("This picture: 133 numbers") and page.get_attribute("#psi-ed", "data-err") is None,
          f"import: a 200 x 100 gradient at 64 x 32 is 16 keys, 32 rows of 64, 273 numbers; 2 and 4 colours 67 and 133 ({len(keys)}, {c16[:30]!r}, {c2[:30]!r}, {c4[:30]!r})")
    # The same twice (median cut and Lloyd passes in a fixed order).
    page.fill("#psi-src", IMP_BASE)
    page.wait_for_timeout(300)
    imp_open(page, imp_gradient(), "gradient.png")
    imp_pick(page, "#psi-imp-size", "64x32")
    check(imp_add(page) == grad, "import: a gradient reduced twice is the same 16 colours, the same rows")

    # A palette of the Formula's: only its colours.
    pal_src = "palette p = #000, #f00, #0f0, #00f, #ff0\nloop 8\nhsv(x, 1, 1)"
    page.fill("#psi-src", pal_src)
    page.wait_for_timeout(400)
    imp_open(page, imp_gradient(), "gradient.png")
    imp_pick(page, "#psi-imp-size", "32x32")
    imp_pick(page, "#psi-imp-pal", "p:p")
    note = page.is_visible("#psi-imp-note")
    pal_got = imp_add(page)
    hexes = {k.split(" ")[1] for k in imp_key(pal_got)} - {"0"}
    check(note and hexes and hexes <= {"#000", "#f00", "#0f0", "#00f", "#ff0"} and pal_got.index("sprite pic") > pal_got.index("palette p"),
          f"import: with the palette p, only its colours ({sorted(hexes)}), after the palette, the note said")

    # An SVG with only a viewBox (rasterised at its shape), sharp: red left, blue right.
    page.fill("#psi-src", IMP_BASE)
    page.wait_for_timeout(300)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 8"><rect width="8" height="8" fill="#f00"/><rect x="8" width="8" height="8" fill="#00f"/></svg>'
    imp_open(page, svg, "two.svg", "image/svg+xml")
    imp_pick(page, "#psi-imp-size", "16x16")
    imp_pick(page, "#psi-imp-fit", "fill")
    imp_pick(page, "#psi-imp-samp", "sharp")
    svg_got = imp_add(page)
    check(set(imp_key(svg_got)) == {"R #f00", "B #00f"} and "  RRRRRRRRBBBBBBBB\n" in svg_got,
          f"import: an SVG with only a viewBox, cropped to fill: red, then blue ({imp_key(svg_got)})")
    # Drawn right: an Illustrator-style logo (its colours in <style> classes), a gradient named in a quoted url().
    for what, svg2, want_hex in (
        ("an Illustrator-style logo's <style> classes", '<svg xmlns="http://www.w3.org/2000/svg" id="Layer_1" data-name="Layer 1" viewBox="0 0 64 32"><defs><style>.cls-1{fill:#e4002b;}.cls-2{fill:#00a0e0;stroke-dasharray:2;filter:blur(1px)}</style></defs><title>logo</title><rect class="cls-1" width="32" height="32"/><rect class="cls-2" x="32" width="32" height="32"/></svg>', {"#e4002b", "#00a0e0"}),
        ("a gradient in url('#g')", """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 32"><defs><linearGradient id="g"><stop offset="0" stop-color="#0f0"/><stop offset="1" stop-color="#0f0"/></linearGradient><radialGradient id="h"><stop offset="0" stop-color="#ff0"/><stop offset="1" stop-color="#ff0"/></radialGradient></defs><rect width="32" height="32" style="fill:url('#g')"/><rect x="32" width="32" height="32" fill="url( &quot;#h&quot; )"/></svg>""", {"#0f0", "#ff0"})):
        page.fill("#psi-src", IMP_BASE)
        page.wait_for_timeout(300)
        imp_open(page, svg2.encode(), "logo.svg", "image/svg+xml")
        imp_pick(page, "#psi-imp-size", "16x16")
        imp_pick(page, "#psi-imp-fit", "stretch")
        imp_pick(page, "#psi-imp-samp", "sharp")
        hexes2 = {k.split(" ")[1] for k in imp_key(imp_add(page))}
        check(hexes2 == want_hex, f"import: {what} drawn in their colours ({sorted(hexes2)})")
    # An SVG that is only a picture around a PNG: said so.
    page.fill("#psi-src", IMP_BASE)
    page.wait_for_timeout(300)
    import base64 as b64
    imp_give(page, ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><image width="8" height="8" href="data:image/png;base64,' + b64.b64encode(art).decode() + '"/></svg>').encode(), "wrapped.svg", "image/svg+xml")
    t_wrap = imp_toast(page)
    clear_toasts(page)
    check("holds a picture" in t_wrap, f"import: an SVG that only wraps a picture says to open the picture itself ({t_wrap!r})")

    # A GIF (dropped) and a JPEG (pasted) decode; a text paste is pasted.
    page.fill("#psi-src", IMP_BASE)
    page.wait_for_timeout(300)
    imp_open(page, imp_pil("GIF"), "art.gif", "image/gif", via="drop")
    gif_rows = imp_rows(page)
    page.keyboard.press("Escape")
    imp_open(page, imp_pil("JPEG", quality=95), "art.jpg", "image/jpeg", via="paste")
    jpg_rows = imp_rows(page)
    page.keyboard.press("Escape")
    check(len(gif_rows) == 16 and len(jpg_rows) == 16 and len(set("".join(gif_rows))) == 2, f"import: a dropped GIF and a pasted JPEG decode ({len(gif_rows)}, {len(jpg_rows)})")
    page.focus("#psi-src")
    page.evaluate("""() => { const dt = new DataTransfer(); dt.setData('text/plain', 'x'); const ta = document.querySelector('#psi-src');
        window.__imp_paste = ta.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })); }""")
    check(page.evaluate("window.__imp_paste") is True and page.locator("#psi-imp").count() == 0, "import: a text paste is the browser's as ever")
    # A spreadsheet's copy: text with a picture of it beside: the text is pasted.
    page.evaluate("""(b) => { const dt = new DataTransfer(); dt.setData('text/plain', 'a\\tb'); dt.items.add(new File([Uint8Array.from(atob(b), (c) => c.charCodeAt(0))], 'cells.png', { type: 'image/png' }));
        const ta = document.querySelector('#psi-src'); window.__imp_paste = ta.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })); }""", base64.b64encode(art).decode())
    page.wait_for_timeout(500)
    check(page.evaluate("window.__imp_paste") is True and page.locator("#psi-imp").count() == 0, "import: text with a picture beside it (a spreadsheet's copy) is pasted as text")
    # Enter right after a size typed: the size typed is the one added; a tier picked by keys keeps the focus.
    page.fill("#psi-src", IMP_BASE)
    page.wait_for_timeout(300)
    imp_open(page, imp_gradient(), "gradient.png")
    page.focus("#psi-imp-tier button[data-k='4']")
    page.keyboard.press("Space")
    imp_settle(page)
    kept_focus = page.evaluate("document.activeElement.dataset.k === '4' && document.activeElement.getAttribute('aria-pressed') === 'true'")
    page.uncheck("#psi-imp-lock")
    page.fill("#psi-imp-w", "20")
    page.press("#psi-imp-w", "Enter")
    page.wait_for_selector("#psi-imp", state="detached", timeout=5000)
    page.wait_for_timeout(300)
    typed_rows = [l for l in page.input_value("#psi-src").split("\n") if re.fullmatch(r"  [^ ]{2,}", l) and "key" not in l]
    check(kept_focus and typed_rows and all(len(r) == 22 for r in typed_rows), f"import: a tier button keeps the focus; Enter after typing 20 adds 20 wide ({kept_focus}, {len(typed_rows[0]) - 2 if typed_rows else None})")

    # --- Red.
    # Sizes typed past 64 × 32: held to it, never a block the compiler refuses (E915, E916).
    page.fill("#psi-src", IMP_BASE)
    page.wait_for_timeout(300)
    imp_open(page, imp_gradient(), "gradient.png")
    page.uncheck("#psi-imp-lock")
    page.fill("#psi-imp-w", "65")
    page.dispatch_event("#psi-imp-w", "change")
    page.fill("#psi-imp-h", "33")
    page.dispatch_event("#psi-imp-h", "change")
    page.focus("#psi-imp-src")  # (a field being typed in is left as typed)
    imp_settle(page)
    wh = (page.input_value("#psi-imp-w"), page.input_value("#psi-imp-h"))
    big = imp_add(page)
    brows = [l for l in big.split("\n") if re.fullmatch(r"  [^ ]{2,}", l) and "key" not in l]
    check(wh == ("64", "32") and len(brows) == 32 and all(len(r) == 66 for r in brows) and page.get_attribute("#psi-ed", "data-err") is None,
          f"import: 65 x 33 typed is held to 64 x 32, and the block compiles ({wh}, {len(brows)} rows)")
    # Too big a file, too big a picture.
    page.fill("#psi-src", IMP_BASE)
    page.wait_for_timeout(300)
    imp_give(page, b"\x89PNG\r\n\x1a\n" + bytes(8 * 1024 * 1024 - 7), "huge.png")
    t_big = imp_toast(page)
    clear_toasts(page)
    imp_give(page, imp_png(4097, 1, [(9, 9, 9)] * 4097, mode=2), "wide.png")
    t_wide = imp_toast(page)
    clear_toasts(page)
    check("8 MB" in t_big and "4,096 pixels" in t_wide and page.locator("#psi-imp").count() == 0 and page.input_value("#psi-src") == IMP_BASE,
          f"import: past 8 MB and past 4,096 pixels refused with a sentence ({t_big!r}, {t_wide!r})")
    # 256 colours end at 16.
    imp_open(page, imp_png(16, 16, [((i * 37) % 256, (i * 91) % 256, i) for i in range(256)], mode=2), "many.png")
    imp_pick(page, "#psi-imp-size", "as")
    many = imp_add(page)
    check(len(imp_key(many)) == 16, f"import: 256 colours end at 16 keys ({len(imp_key(many))})")
    # A nearly full store: red, Add off, the text as it was after Escape.
    # (Each table's numbers its own: the store keeps a run alike once.)
    full = "\n".join(f"table t{k} = " + ", ".join(str(k * 256 + i) for i in range(256)) for k in range(4)) + "\ngray(t0[0] + t1[0] + t2[0] + t3[0])"
    page.fill("#psi-src", full)
    page.wait_for_timeout(500)
    store_ok = page.get_attribute("#psi-ed", "data-err") is None
    imp_open(page, art, "art.png")
    red = page.evaluate("document.querySelector('#psi-imp-cost').classList.contains('bad')")
    line = page.inner_text("#psi-imp-cost")
    off = page.is_disabled("#psi-imp-go")
    page.keyboard.press("Escape")
    check(store_ok and red and off and "1024 numbers in all" in line.replace(",", "") and page.input_value("#psi-src") == full,
          f"import: the store full -> the compiler's sentence in red, Add off, the text as it was ({line!r})")
    # The paint colours used up: three palettes drawn (96) and a sprite of 16 colours, then 16 more.
    keys16 = ", ".join(f"{c} #{(k * 15):02x}{(255 - k * 15):02x}{(k * 7):02x}" for k, c in enumerate("ABCDEFGHIJKLMNOP"))
    paint = ("palette p1 = #000, #fff\npalette p2 = #f00, #0f0\npalette p3 = #00f, #ff0\n"
             f"sprite old {{\n  key {keys16}\n  ABCDEFGHIJKLMNOP\n}}\n"
             "draw { cls(pal(p1, 0.5)); cls(pal(p2, 0.5)); cls(pal(p3, 0.5)); spr(old, 0, 0) }\ngray(0)")
    page.fill("#psi-src", paint)
    page.wait_for_timeout(500)
    paint_ok = page.get_attribute("#psi-ed", "data-err") is None
    imp_open(page, imp_gradient(), "gradient.png")
    imp_pick(page, "#psi-imp-size", "64x32")
    pline = page.inner_text("#psi-imp-cost")
    poff = page.is_disabled("#psi-imp-go")
    page.keyboard.press("Escape")
    check(paint_ok and poff and "127 colours at most" in pline and page.input_value("#psi-src") == paint,
          f"import: the paint colours used up -> said, Add off, the text as it was ({paint_ok}, {pline!r})")
    # Not pictures: a text file called .png, an HTML page around an SVG.
    page.fill("#psi-src", IMP_BASE)
    page.wait_for_timeout(300)
    imp_give(page, b"hello, I am text", "notes.png")
    t_txt = imp_toast(page)
    clear_toasts(page)
    imp_give(page, b'<!DOCTYPE html><html><body><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><rect width="8" height="8"/></svg></body></html>', "page.svg", "image/svg+xml")
    t_html = imp_toast(page)
    clear_toasts(page)
    check("isn’t a picture" in t_txt and "isn’t a picture" in t_html and page.locator("#psi-imp").count() == 0,
          f"import: a text file called .png and an HTML page around an SVG are refused ({t_txt!r}, {t_html!r})")
    imp_hostile_svgs(page, base, asked)
    imp_purple(page, base, asked)
    # Cancel: the text as it was, and its undo (the typing before it still undoes).
    t = typed_first(page, IMP_BASE)
    imp_open(page, imp_gradient(), "gradient.png")
    imp_pick(page, "#psi-imp-size", "64x32")
    page.click("#psi-imp-tier button[data-k='4']")
    imp_settle(page)
    page.click("#psi-imp-cancel")
    page.wait_for_timeout(300)
    same = page.input_value("#psi-src")
    u = undos(page, 1)
    # (The undo is the typing's own: the dialog put nothing on it.)
    check(same == t and u[0] != t and t.startswith(u[0]) and u[0].startswith(IMP_BASE), f"import: Cancel leaves the text ({same == t}) and its undo ({u[0]!r})")
    page.context.close()
    psi_import_phone(browser, base, errors)


# Hostile SVGs: each must load nothing (the canary, on the mock and off it),
# run nothing (no window flag, no alert) and leave the page answering. Some
# are refused, some import as harmless pictures.
CANARY = "/imp-canary"


def imp_hostile_corpus(base: str) -> list[tuple[str, bytes]]:
    c, ext = base + CANARY, "http://imp-canary.invalid/x"
    head = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 16 16"'
    return [
        ("script", f'{head}><script>window.__pwned=1;fetch("{c}?s")</script><rect width="16" height="16" fill="#f00"/></svg>'.encode()),
        ("onload", f'{head} onload="window.__pwned=2;fetch(\'{c}?o\')"><rect width="16" height="16" fill="#0f0" onmouseover="window.__pwned=3"/></svg>'.encode()),
        ("image href", f'{head}><image href="{c}?i" width="16" height="16"/><image xlink:href="{ext}" width="16" height="16"/><rect width="8" height="8" fill="#00f"/></svg>'.encode()),
        ("foreignObject", f'{head}><foreignObject width="16" height="16"><iframe xmlns="http://www.w3.org/1999/xhtml" src="{c}?f"></iframe><img xmlns="http://www.w3.org/1999/xhtml" src="{ext}" onerror="window.__pwned=4"/></foreignObject><rect width="4" height="4" fill="#fff"/></svg>'.encode()),
        ("css import", f'{head}><style>@import url("{c}?c"); rect {{ fill: url({ext}) }}</style><rect width="16" height="16" fill="#ff0" style="background:url({c}?st)"/></svg>'.encode()),
        ("external use", f'{head}><use href="{c}?u#x"/><use xlink:href="{ext}#y"/><rect width="16" height="16" fill="#0ff"/></svg>'.encode()),
        ("entity bomb", ('<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">'
                         '<!ENTITY d "&c;&c;&c;&c;&c;&c;&c;&c;&c;&c;"><!ENTITY e "&d;&d;&d;&d;&d;&d;&d;&d;&d;&d;">]>'
                         f'{head}><text>&e;&e;&e;&e;&e;&e;&e;&e;</text></svg>').encode()),
        ("huge size", f'<svg xmlns="http://www.w3.org/2000/svg" width="1e9" height="1e9"><rect width="1e9" height="1e9" fill="#f0f"/></svg>'.encode()),
        ("animate href", f'{head}><a href="javascript:window.__pwned=5"><rect width="16" height="16" fill="#888"><set attributeName="fill" to="url({c}?a)"/></rect></a><animate href="#r" attributeName="href" to="{c}?an"/></svg>'.encode()),
        # The review's: what would hold the page up drawing it (each must answer in 2 s).
        ("use via another xlink prefix", imp_chain(5, 10, "x:href=").encode()),
        ("use with a decoy id after it", imp_chain(5, 10, "href=", decoy=True).encode()),
        ("use with a space before #", imp_chain(5, 10, 'href=" ').replace('" "#', '" #').encode()),
        ("nested masks", imp_masks(4, 10).encode()),
        ("marker on every vertex", imp_marker(2000, 1000).encode()),
        ("nested patterns", imp_patterns(5, 10).encode()),
        ("filters and feImage", f'{IMP_H}<defs><filter id="f"><feGaussianBlur stdDeviation="500"/><feImage href="#r"/><feTurbulence baseFrequency="0.01" numOctaves="10"/></filter><rect id="r" width="64" height="64" fill="#f00"/></defs><g filter="url(#f)" clip-path="url(#r)"><use href="#r"/></g></svg>'.encode()),
        ("embedded 16000 x 16000 PNG", imp_embedded(16000, 16000).encode()),
        ("CSS escapes and image-set", f'{IMP_H}<style>@\\69mport "{c}?e1"; rect{{fill:\\75rl({c}?e2#x)}}</style><rect width="9" height="9" style="mask-image:image-set(\'{c}?e3\' 1x)" fill="\\75rl({c}?e4#p) red"/></svg>'.encode()),
        ("non-finite viewBox", b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 Infinity 1e400"><rect width="16" height="16" fill="#0f0"/></svg>'),
        # The second review's: drawing that weighs more than it counts.
        ("percent-encoded links", imp_chain(6, 10, "href=").replace('"#L', '"#%4C').encode()),
        ("a long path copied 1,000 times", (IMP_H + f'<defs><path id="p" d="{imp_rpath(1000)}"/></defs>' + '<use href="#p" fill="#f00" fill-opacity=".02" fill-rule="evenodd"/>' * 1000 + "</svg>").encode()),
        ("one path of 100,000 segments", (IMP_H + f'<path fill="#f00" fill-rule="evenodd" d="{imp_rpath(100000)}"/></svg>').encode()),
        ("CSS blur on 8,000 rects", (IMP_H + '<rect width="64" height="32" fill="#f00" filter="blur(4px)" style="filter:blur(4px) drop-shadow(1px 1px 2px #000);mix-blend-mode:multiply"/>' * 8000 + "</svg>").encode()),
        ("6,000 dashed paths", (IMP_H + "".join(f'<path fill="none" stroke="#f00" stroke-width="3" stroke-dasharray=".02" style="stroke-dasharray:.01" d="{imp_rpath(4)}"/>' for _ in range(6000)) + "</svg>").encode()),
        ("dashed text copied 9,900 times", (IMP_H + '<defs><text id="t" y="20" font-size="30" fill="none" stroke="#f00" stroke-dasharray=".01">' + "@" * 20000 + "</text></defs>" + '<use href="#t"/>' * 9900 + "</svg>").encode()),
        ("15,000 gradient rects", (IMP_H + '<defs><radialGradient id="g"><stop offset="0" stop-color="#f00"/><stop offset="1" stop-color="#00f"/></radialGradient></defs>' + '<rect width="64" height="32" fill="url(#g)" opacity=".5"/>' * 15000 + "</svg>").encode()),
    ]


IMP_H = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:x="http://www.w3.org/1999/xlink" viewBox="0 0 64 64">'


def imp_rpath(n: int, seed: int = 7) -> str:
    import random
    r = random.Random(seed * 100003 + n)
    return "M0 0" + "".join(f"L{r.randint(0, 64)} {r.randint(0, 32)}" for _ in range(n))


def imp_chain(levels: int, fan: int, attr: str, decoy: bool = False) -> str:
    """<use> copies of copies: fan ** levels parts (with `decoy`, empty groups of the same ids after it)."""
    s = IMP_H + '<defs><rect id="L0" width="1" height="1" fill="#f00"/>'
    for k in range(1, levels + 1):
        s += f'<g id="L{k}">' + f'<use {attr}"#L{k - 1}"/>' * fan + "</g>"
    s += "</defs>" + f'<use {attr}"#L{levels}"/>'
    if decoy:
        s += "<defs>" + "".join(f'<g id="L{k}"/>' for k in range(levels + 1)) + "</defs>"
    return s + "</svg>"


def imp_masks(levels: int, fan: int) -> str:
    s = IMP_H + '<defs><mask id="M0"><rect width="64" height="64" fill="#fff"/></mask>'
    for k in range(1, levels + 1):
        s += f'<mask id="M{k}">' + f'<rect width="64" height="64" fill="#fff" mask="url(#M{k - 1})"/>' * fan + "</mask>"
    return s + f'</defs><rect width="64" height="64" fill="#f00" mask="url(#M{levels})"/></svg>'


def imp_marker(verts: int, parts: int) -> str:
    return (IMP_H + '<defs><marker id="m" markerWidth="2" markerHeight="2">' + '<rect width="1" height="1" fill="#0f0"/>' * parts
            + '</marker></defs><path marker-mid="url(#m)" fill="none" stroke="#fff" d="M0 0' + "l1 0" * verts + '"/></svg>')


def imp_patterns(levels: int, fan: int) -> str:
    s = IMP_H + '<defs><pattern id="P0" width="1" height="1" patternUnits="userSpaceOnUse"><rect width="1" height="1" fill="#fff"/></pattern>'
    for k in range(1, levels + 1):
        s += (f'<pattern id="P{k}" width="8" height="8" patternUnits="userSpaceOnUse">'
              + "".join(f'<rect x="{i % 8}" width="1" height="8" fill="url(#P{k - 1})"/>' for i in range(fan)) + "</pattern>")
    return s + f'</defs><rect width="64" height="64" fill="url(#P{levels})"/></svg>'


def imp_embedded(w: int, h: int) -> str:
    """A tiny file holding a huge picture: a 1-bit PNG of w x h in an <image>."""
    import base64
    import struct

    def ch(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    row, co, out = b"\0" + b"\xff" * ((w + 7) // 8), zlib.compressobj(9), b""
    for _ in range(h):
        out += co.compress(row)
    out += co.flush()
    png = b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 1, 0, 0, 0, 0)) + ch(b"IDAT", out) + ch(b"IEND", b"")
    return IMP_H + f'<image width="64" height="64" href="data:image/png;base64,{base64.b64encode(png).decode()}"/><rect width="8" height="8" fill="#00f"/></svg>'


def imp_hostile_svgs(page: Page, base: str, asked: list[str]) -> None:
    dialogs: list[str] = []
    page.on("dialog", lambda d: dialogs.append(d.message))
    page.evaluate("window.__pwned = 0")
    said = []
    for name, svg in imp_hostile_corpus(base):
        n0 = len(asked)
        # (`took`: from the file given to the dialog or the refusal, and the page answering after.)
        t0 = time.monotonic()
        imp_give(page, svg, name.replace(" ", "-") + ".svg", "image/svg+xml")
        try:
            page.wait_for_selector("#psi-imp, .toast.bad", timeout=10000)
            alive = page.evaluate("1 + 1") == 2
        except PlaywrightTimeoutError:
            alive = False
        took = time.monotonic() - t0
        opened = page.locator("#psi-imp").count() > 0
        if opened:
            imp_settle(page)
            page.keyboard.press("Escape")
        else:
            clear_toasts(page)
        page.wait_for_timeout(300)
        hit = [u for u in asked[n0:] if "imp-canary" in u]
        said.append((name, "imported" if opened else "refused"))
        print(f"  ..   {name}: {took:.2f} s")
        check(alive and took < 2 and not hit and page.evaluate("window.__pwned") == 0 and not dialogs and page.input_value("#psi-src") == IMP_BASE,
              f"import: hostile SVG ({name}): nothing loaded, nothing run, the page answers ({'imported harmless' if opened else 'refused'}, {hit})")
    check(dict(said)["entity bomb"] == "refused", f"import: the hostile SVGs ({said})")


def imp_purple(page: Page, base: str, asked: list[str]) -> None:
    """The red team's corpus (tools/imp_hostile.py, written without seeing
    js/fimport.js): each picture imports or is refused as its contract says
    ("either": both are fine), loads nothing (the canary), runs nothing
    and leaves the page answering."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from imp_hostile import hostile_fixtures
    dialogs: list[str] = []
    page.on("dialog", lambda d: dialogs.append(d.message))
    page.evaluate("window.__pwned = 0")
    wrong, hits, slow = [], [], []
    turned = ""
    fx = hostile_fixtures(base + CANARY)
    for f in fx:
        n0 = len(asked)
        t1 = time.monotonic()
        imp_give(page, f["data"], f["file"], f["mime"])
        try:
            page.wait_for_selector("#psi-imp, .toast.bad", timeout=15000)
        except PlaywrightTimeoutError:
            slow.append(f["name"])
            continue
        t0 = time.monotonic()
        page.evaluate("1")
        if time.monotonic() - t0 > 2:
            slow.append(f["name"])
        opened = page.locator("#psi-imp").count() > 0
        if opened:
            imp_settle(page)
            if f["name"] == "jpeg-exif-orient6":
                turned = page.inner_text("#psi-imp-crop")
            page.keyboard.press("Escape")
        clear_toasts(page)
        page.wait_for_timeout(150)
        got = "import" if opened else "refuse"
        if time.monotonic() - t1 > 3:
            print(f"  ..   red team: {f['name']} took {time.monotonic() - t1:.1f} s")
        if os.environ.get("IMP_TRACE"):
            print(f"  ..   {f['name']}: {got}")
        if f["expect"] != "either" and f["expect"] != got:
            wrong.append(f"{f['name']}: {got}, wanted {f['expect']}")
        hits += [f"{f['name']}: {u}" for u in asked[n0:] if "imp-canary" in u]
    check(turned.endswith("of 24 × 40"), f"import (red team): a JPEG whose EXIF says it is turned comes in upright ({turned!r})")
    check(not wrong, f"import (red team): {len(fx)} hostile pictures import or are refused as the contract says ({wrong})")
    check(not hits and page.evaluate("window.__pwned") == 0 and not dialogs and not slow and page.input_value("#psi-src") == IMP_BASE,
          f"import (red team): nothing loaded, nothing run, no dialog, the page answered every time ({hits}, {dialogs}, slow {slow})")


def imp_touch_drag(page: Page, sel: str, x0: float, y0: float, x1: float, y1: float) -> None:
    """A one-finger drag on `sel` (CDP touch events: the pointer events a finger makes)."""
    b = page.locator(sel).bounding_box()
    s = page.context.new_cdp_session(page)
    pt = lambda x, y: [{"x": b["x"] + x, "y": b["y"] + y}]
    s.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": pt(x0, y0)})
    for k in range(1, 6):
        s.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": pt(x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5)})
    s.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    s.detach()


def psi_import_phone(browser, base: str, errors: list[str]) -> None:
    """On a phone the dialog is a sheet; a finger drags the crop (the page
    doesn't scroll with it); the keys of the crop work on a laptop (arrows
    move it, Alt and arrows size it). Screenshots of the dialog, our own art."""
    page = new_page(browser, "phone", errors)
    page.goto(base + "/#formulas")
    formula_editor(page, IMP_BASE)
    imp_open(page, imp_scene(), "scene.png")
    sheet = page.evaluate("document.querySelector('#psi-imp').classList.contains('sheet')")
    imp_pick(page, "#psi-imp-size", "64x32")
    before = page.inner_text("#psi-imp-crop")
    b = page.locator("#psi-imp-src").bounding_box()
    imp_touch_drag(page, "#psi-imp-src", 4, 4, b["width"] * 0.6, b["height"] * 0.7)
    imp_settle(page)
    after = page.inner_text("#psi-imp-crop")
    ta = page.evaluate("getComputedStyle(document.querySelector('#psi-imp-src')).touchAction")
    shot(page, "formulas-sprite-import", "phone")
    check(sheet and before.startswith("160 × 80") and after != before and ta == "none",
          f"import (phone): a sheet; a finger drew a new crop ({before!r} -> {after!r}, touch-action {ta})")
    page.keyboard.press("Escape")
    page.context.close()
    # A 320 px phone: the picture fits the sheet at its own shape.
    page = new_page(browser, "phone", errors)
    page.set_viewport_size({"width": 320, "height": 640})
    page.goto(base + "/#formulas")
    formula_editor(page, IMP_BASE)
    imp_open(page, imp_scene(), "scene.png")
    fit = page.evaluate("""() => { const c = document.querySelector('#psi-imp-src'), d = document.querySelector('#psi-imp'), r = c.getBoundingClientRect(), q = d.getBoundingClientRect();
        return [r.left >= q.left, r.right <= q.right, Math.abs(r.width / r.height - 2) < 0.05, d.scrollWidth <= d.clientWidth + 1]; }""")
    # (And in a wider font, as CI's runner draws it: DejaVu Sans, a size bigger.)
    page.add_style_tag(content="#psi-imp, #psi-imp * { font-family: 'DejaVu Sans' !important }")
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    wide = page.evaluate("() => { const d = document.querySelector('#psi-imp'); return [d.scrollWidth, d.clientWidth]; }")
    check(all(fit) and wide[0] <= wide[1] + 1, f"import (320 px phone): the picture fits the sheet at its shape, nothing wider, in a wider font too ({fit}, {wide})")
    page.keyboard.press("Escape")
    page.context.close()
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#formulas")
    formula_editor(page, IMP_BASE)
    imp_open(page, imp_scene(), "scene.png")
    imp_pick(page, "#psi-imp-size", "64x32")
    page.focus("#psi-imp-src")
    page.keyboard.press("Alt+ArrowLeft")
    page.keyboard.press("Shift+Alt+ArrowUp")
    page.keyboard.press("Shift+ArrowRight")
    imp_settle(page)
    crop = page.inner_text("#psi-imp-crop")
    shot(page, "formulas-sprite-import", "laptop")
    check(crop.startswith("159 × 70"), f"import: the crop's keys: Alt and arrows size it, arrows move it ({crop!r})")
    page.keyboard.press("Enter")
    page.wait_for_selector("#psi-imp", state="detached", timeout=5000)
    page.wait_for_timeout(300)
    check("sprite pic {" in page.input_value("#psi-src") and page.get_attribute("#psi-ed", "data-err") is None, "import: Enter adds the sprite")
    page.context.close()


def formulas_checks(browser, base: str, errors: list[str]) -> None:
    """Library → Formulas: the module loads only then; the examples render;
    a plain error with its line; a number scrubbed changes the text, the
    preview and is one undo; a slider for `a`; saving; a Formula sent by postMessage round
    trip; Save as GIF into Add GIFs with one loop of frames."""
    page = new_page(browser, "laptop", errors)
    asked: list[str] = []
    page.on("request", lambda r: asked.append(r.url))
    page.goto(base + "/#library")
    page.wait_for_selector("#lib-search", timeout=20000)
    goto_view(page, "library")
    page.wait_for_timeout(500)
    # (The Library lists which GIFs have a Formula of their own, for its
    # marks: /formulas/gifs and its folders, never a Formula or pkg-psi.)
    own = re.compile(r"/api/(exists\?path|files\?dir)=%2Fformulas%2Fgifs(%2F[^&]*)?$")
    early = [u for u in asked if ("pkg-psi" in u or "formulas" in u) and not own.search(u)]
    check(not early, f"formulas: nothing of them loads with the app or the Library, but which GIFs have their own ({early})")
    # The old address of the editor (Formulas were a Library tab) leads to the view's.
    page.evaluate("location.hash = '#library/formula'")
    page.wait_for_function("location.hash == '#formulas/edit'", timeout=20000)
    open_formulas(page)
    # (Each at its build's address, ?v=<build id>: js/wasm.js.)
    psi = [u for u in asked if "pkg-psi/" in u and urllib.parse.urlsplit(u).path.endswith(".wasm")]
    check(bool(psi) and all(re.search(r"\?v=[0-9a-f]{16}$", u) for u in psi),
          f"formulas: the module's wasm asked for at the build's address ({[u.rsplit('/', 1)[-1] for u in psi]})")
    examples = bundled()
    tiles = page.eval_on_selector_all("#psi-ex .psi-tile", "els => els.map(e => e.dataset.name)")
    more = page.get_attribute("#psi-more", "href")
    # An opaque Formula's thumbnail is lit; a see-through one (over black, as on a panel with nothing under
    # it: never a stock picture) carries its label instead, which no opaque one has.
    dark = page.evaluate("""() => [...document.querySelectorAll('#psi-ex .psi-tile:not([data-over]) canvas')].filter(c => {
        const d = c.getContext('2d').getImageData(0, 0, 128, 32).data; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i+1] + d[i+2] > 90) return false; return true; }).length""")
    labels = page.evaluate("""() => [[...document.querySelectorAll('#psi-ex .psi-tile[data-over]')].filter(t => t.querySelector('.psi-goes')?.textContent == 'Goes over a GIF').length,
        document.querySelectorAll('#psi-ex .psi-tile[data-over]').length, document.querySelectorAll('#psi-ex .psi-tile:not([data-over]) .psi-goes').length]""")
    # One card, Bundled: the ten the panel comes with (those that draw over a
    # GIF have the look badge), and More Formulas: the online gallery.
    over = psi_over(page, [e["src"] for e in examples])
    over = [e["name"] for e, o in zip(examples, over) if o]
    badged = page.eval_on_selector_all("#psi-ex .psi-tile:has(.psi-badge)", "els => els.map(e => e.dataset.name)")
    check(len(psi) == 1 and tiles == [e["name"] for e in examples] and len(tiles) == 10 and badged == over and len(over) == 5 and dark == 0
          and page.locator("#psi-ex-over").count() == 0 and more == "https://opendmd.dev/formulas/"
          and labels == [len(over), len(over), 0],
          f"formulas: opening the tab loads the module ({len(psi)}); {len(tiles)} bundled ({len(over)} looks), every opaque thumbnail lit ({dark} dark), the see-through ones labelled ({labels}); More Formulas -> {more}")
    wait_lit(page, "#psi-panel", "formulas: the first example in Details")
    a = canvas_sum(page, "#psi-panel")
    page.wait_for_timeout(300)
    check(canvas_sum(page, "#psi-panel") != a and page.inner_text("#psi-d-title") == examples[0]["name"]
          and page.is_hidden("#psi-del") and page.inner_text("#psi-edit") == "Remix",
          f"formulas: {examples[0]['name']} plays in Details, Remix, no Delete")
    no_leaks(page, "library (formulas)")
    shot(page, "library-formulas", "laptop")
    psi_memory_checks(page)

    # An error: a plain sentence with its line; the last version keeps playing.
    formula_editor(page, "loop 4\nv = sin(x*2 + t/4)\ngray(tme)")
    page.wait_for_selector("#psi-err a.ecode", timeout=10000)
    err = page.inner_text("#psi-err")
    check(err == "Line 3: unknown name tme — did you mean t? Fix it E201" and page.get_attribute("#psi-ed", "data-err") == "3"
          and page.locator(".psi-hl .e").inner_text() == "tme" and page.locator(".psi-gut b").inner_text() == "3",
          f"formulas: an error says '{err}' and marks the word and the line")
    shot(page, "formulas-error", "laptop")
    psi_fix_checks(page)
    psi_error_links(page)
    psi_refused_note(page)
    psi_typing_checks(page)
    # A still formula: a scrubbed number changes the text and the picture.
    page.fill("#psi-src", "gray(x*0.5)")
    page.wait_for_timeout(400)
    wait_lit(page, "#psi-ed-panel", "formulas: the editor's preview")
    before = canvas_sum(page, "#psi-ed-panel")
    scrub(page, 0, 8, 40)
    src = page.input_value("#psi-src")
    page.wait_for_timeout(200)
    m = re.fullmatch(r"gray\(x\*(\d\.\d)\)", src)
    check(m is not None and float(m.group(1)) > 0.5,
          f"formulas: dragging 0.5 right makes it bigger ({src!r})")
    check(canvas_sum(page, "#psi-ed-panel") != before, "formulas: and the preview changes")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(300)
    check(page.input_value("#psi-src") == "gray(x*0.5)", f"formulas: one undo puts the drag back ({page.input_value('#psi-src')!r})")
    # Below zero: a minus of its own, or brackets where it would make `--`.
    scrub(page, 0, 8, -40)
    neg = page.input_value("#psi-src")
    page.fill("#psi-src", "gray(1-0.5)")
    page.wait_for_timeout(300)
    scrub(page, 0, 8, -40)
    neg2 = page.input_value("#psi-src")
    check(neg == "gray(x*-0.5)" and neg2 == "gray(1-(-0.5))" and page.get_attribute("#psi-ed", "data-err") is None,
          f"formulas: a number dragged below zero ({neg!r}, {neg2!r}) still compiles")
    page.fill("#psi-src", "gray(x*0.5)")
    page.wait_for_timeout(300)
    # Alt+↑ on a number (keyboard).
    page.focus("#psi-src")
    page.evaluate("document.querySelector('#psi-src').setSelectionRange(8, 8)")
    page.keyboard.press("Alt+ArrowUp")
    page.wait_for_timeout(200)
    check(page.input_value("#psi-src") == "gray(x*0.6)", f"formulas: Alt+↑ nudges the number ({page.input_value('#psi-src')!r})")
    psi_colour_checks(page)
    psi_undo_checks(page)
    psi_sprite_checks(page)
    # A choice: `control name = word, word, …` is a row of buttons (a radio
    # group); the value is the choice's number, and the arrows move it.
    page.fill("#psi-src", "control level = off, half, full\ngray(level/2)")
    page.wait_for_timeout(400)
    grp = page.locator("#psi-ed-sl-a")
    radios = page.eval_on_selector_all("#psi-ed-sl-a [role=radio]", "els => els.map(e => [e.textContent, e.getAttribute('aria-checked')])")
    named = page.inner_text("#psi-ed-sl .psi-sl > span")
    page.click("#psi-ed-sl-a [role=radio] >> text=half")
    page.wait_for_timeout(400)
    draft_a = "import('./js/util.js').then(m => m.store.get('psi.draft').a)"
    mid, a_mid = canvas_sum(page, "#psi-ed-panel"), page.evaluate(draft_a)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(400)
    full, a_full = canvas_sum(page, "#psi-ed-panel"), page.evaluate(draft_a)
    focused = page.evaluate("[document.activeElement.textContent, document.activeElement.getAttribute('aria-checked')]")
    page.keyboard.press("Home")
    page.wait_for_timeout(400)
    off, a_off = canvas_sum(page, "#psi-ed-panel"), page.evaluate(draft_a)
    check(grp.get_attribute("role") == "radiogroup" and grp.get_attribute("aria-label") == "level" and named == "level"
          and [r[0] for r in radios] == ["off", "half", "full"] and (a_mid, a_full, a_off) == (1, 2, 0)
          and focused == ["full", "true"] and off < mid < full,
          f"formulas: a choice's buttons ({radios}) set a to 1, 2 (→), 0 (Home) and the preview follows ({off}, {mid}, {full})")
    # A slider, declared by a control line.
    page.fill("#psi-src", "control brightness = 0\ngray(brightness)")
    page.wait_for_timeout(400)
    names = page.eval_on_selector_all("#psi-ed-sl .psi-sl span", "els => els.map(e => e.textContent)")
    page.eval_on_selector("#psi-ed-sl-a", "r => { r.value = 0.75; r.dispatchEvent(new Event('input')); }")
    page.wait_for_timeout(300)
    px = page.evaluate("""() => { const c = document.querySelector('#psi-ed-panel'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let m = 0; for (let i = 0; i < d.length; i += 4) m = Math.max(m, d[i]); return m; }""")
    check(names == ["brightness"] and px > 120, f"formulas: a control's slider, named '{names}', lights the panel ({px})")
    # Saved, then listed under Your formulas.
    page.fill("#psi-name", "Smoke brightness")
    page.click("#psi-save")
    page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
    # No links with a Formula in them: Copy code, and Submit to the gallery
    # (the form the site's page has: the file with its header, GitHub's
    # new-file page filled in).
    check(page.locator("#psi-ed-share").count() == 0 and page.inner_text("#psi-ed-code") == "Copy code",
          "formulas: no share link, Copy code instead")
    page.click("#psi-ed-submit")
    page.wait_for_selector("#psi-submit-sheet #s-text", timeout=10000)
    page.fill("#s-desc", "A smoke test")
    page.fill("#s-author", "@smoke")
    page.wait_for_timeout(200)
    text, go = page.inner_text("#s-text"), page.get_attribute("#s-go", "href")
    shot(page, "formulas-submit", "laptop")
    page.keyboard.press("Escape")
    check(text.startswith("-- author: @smoke\n-- licence: CC0-1.0\nname \"Smoke brightness\"\nabout \"A smoke test\"\n")
          and go.startswith("https://github.com/opendmd/opendmd.github.io/new/main/gallery?filename=smoke-brightness.psi&value="),
          f"formulas: Submit to the gallery fills in the file and GitHub's page ({text[:60]!r}, {go[:90]})")
    # From the site (Open on my panel, edited): the panel's app opened by its
    # page gets the Formula by postMessage, slider and all.
    opener = new_page(browser, "laptop", errors)
    opener.goto(base + "/version.txt")
    other = remix_open(opener, base, errors, 'name "Smoke brightness"\ncontrol brightness = 0\ngray(brightness)', "Smoke brightness", a=0.75)
    got = (other.input_value("#psi-src"), other.input_value("#psi-name"), other.input_value("#psi-ed-sl-a"))
    check(got == ('name "Smoke brightness"\ncontrol brightness = 0\ngray(brightness)', "Smoke brightness", "0.75") and other.evaluate("location.hash") == "#formulas/edit",
          f"formulas: a Formula sent from the site's page opens in the editor ({got})")
    opener.context.close()
    page.click("#psi-back")
    page.wait_for_selector("#psi-mine .psi-tile", timeout=5000)
    # Beside the card's own Formulas (none on the stock card; tools/ci-card.py's "CI test").
    on_card = {m.group(1) for p in (CARD / "formulas").glob("*.psi")
               for m in [re.search(r'^name "([^"]*)"', p.read_text(errors="replace"), re.M)] if m}
    mine = page.eval_on_selector_all("#psi-mine .psi-tile", "els => els.map(e => e.dataset.name)")
    check([n for n in mine if n not in on_card] == ["Smoke brightness"]
          and page.evaluate("location.hash") == "#formulas", f"formulas: back to the gallery, saved under Your formulas ({mine})")
    # Save as GIF: one loop (4 s at 20 ms), into Add GIFs with its fields.
    page.click("#psi-ex .psi-tile >> nth=0")
    formula_editor(page, "loop 4\npal(fire, saw(x - t/4)*0.5 + 0.5)")
    page.fill("#psi-name", "Smoke fire")
    page.click("#psi-ed-gif")
    page.wait_for_selector("#dl .dl-item", timeout=30000)
    page.wait_for_function("document.querySelector('#dl .dl-item')?.dataset.name", timeout=10000)
    f = OUT / "formula-gif.gif"
    f.write_bytes(dl_gif(page))
    frames, delays = gif_frames(f)
    fields = [page.input_value(x) for x in ("#dl .dl-title", "#dl .dl-plat", "#dl .dl-cat")]
    name = page.get_attribute("#dl .dl-item", "data-name")
    check(fields == ["Smoke fire", "FX", "Demoscene"] and name == "FX_Smoke_fire_01.gif" and len(frames) == 200 and sum(delays) == 4000
          and page.locator("#fit").count() == 0 and location_hash(page) == "#library",
          f"formulas: Save as GIF -> Add GIFs, {fields}, {name}, {len(frames)} frames, {sum(delays)} ms")
    shot(page, "formulas-gif", "laptop")
    page.click("#dl-cancel")
    page.context.close()
    formulas_more(browser, base, errors)
    formulas_combine_checks(browser, base, errors)
    formulas_inputs_checks(browser, base, errors)
    formulas_time_checks(browser, base, errors)
    formulas_pin_checks(browser, base, errors)
    formulas_code_field_checks(browser, base, errors)
    formulas_versions_checks(browser, base, errors)
    location_checks(browser, base, errors)


def formulas_playlist_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Formulas by reference. Saved Formulas live on the panel: those saved
    in this browser before are copied onto it once, when Formulas opens
    (said in a toast), each a file in /formulas/ as written. Add to playlist
    names the Formula: a bundled one `@formula:<stem>`, once; one of your
    own from the editor is saved first and named by its file
    (`/formulas/<stem>.psi`); the playlist editor shows both by name, as
    Formulas; the (mock) player plays them and says their names."""
    gif = card_gifs()[0]
    put_text(base + "/api/sets/psitest", gif + "\n")
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#now")
    page.evaluate("""localStorage.setItem('odmd.psi.mine', JSON.stringify([{ id: 7, name: 'Kept here', src: 'name "Kept here"\\ngray(x)' }]))""")
    page.goto(base + "/#formulas")
    open_formulas(page)
    page.wait_for_selector("#psi-mine .psi-tile[data-name='Kept here']", timeout=10000)
    t0 = last_toast(page, "ok")
    kept = overlay / "formulas" / "kept-here.psi"
    check(t0 == "1 Formula saved in this browser is on the panel now" and kept.exists() and kept.read_text() == 'name "Kept here"\ngray(x)',
          f"formulas on the panel: one saved in this browser is copied onto it once ('{t0}', {kept.exists()})")
    page.reload()
    open_formulas(page)
    page.wait_for_selector("#psi-mine .psi-tile[data-name='Kept here']", timeout=10000)
    page.wait_for_timeout(500)
    again = page.locator("#toasts .toast:has-text('on the panel now')").count()
    check(again == 0 and sorted(p.name for p in (overlay / "formulas").glob("kept-here*")) == ["kept-here.psb", "kept-here.psi"],
          f"formulas on the panel: not copied again ({again} toasts)")
    # A compiled file left from before an update (another version in its
    # header, the player and the app agreeing on the new one) is compiled again.
    kept_psb = overlay / "formulas" / "kept-here.psb"
    now_psb = kept_psb.read_bytes()
    kept_psb.write_bytes(now_psb[:3] + bytes([now_psb[3] - 1]) + now_psb[4:])
    page.reload()
    open_formulas(page)
    page.wait_for_selector("#psi-mine .psi-tile[data-name='Kept here']", timeout=10000)
    for _ in range(40):
        if kept_psb.read_bytes() == now_psb:
            break
        page.wait_for_timeout(250)
    check(kept_psb.read_bytes() == now_psb,
          f"formulas on the panel: a compiled file of an older version is compiled again (header byte {kept_psb.read_bytes()[3]}, want {now_psb[3]})")
    # The same without opening Formulas: the panel's status counts it unprepared
    # (`card_formulas.unprepared`, as after an update the panel couldn't prepare
    # it in); the app prepares it in the background on any view, saying so.
    kept_psb.write_bytes(now_psb[:3] + bytes([now_psb[3] - 1]) + now_psb[4:])
    st = get_json(base + "/api/status").get("card_formulas") or {}
    check(st.get("unprepared") == 1, f"formulas on the panel: the status counts the older compiled file unprepared ({st})")
    # (Opened anew, as after an update: the app's first status.)
    page.goto(base + "/#now")
    page.reload()
    for _ in range(80):
        if kept_psb.read_bytes() == now_psb:
            break
        page.wait_for_timeout(250)
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast')].some(t => t.textContent == 'Your Formulas are ready for the panel')", timeout=10000)
    st = get_json(base + "/api/status").get("card_formulas") or {}
    check(kept_psb.read_bytes() == now_psb and st.get("unprepared") == 0,
          f"formulas on the panel: prepared in the background on Now, said in a toast ({st})")
    page.goto(base + "/#formulas")
    open_formulas(page)
    page.wait_for_selector("#psi-mine .psi-tile[data-name='Kept here']", timeout=10000)
    # A bundled one's details: Add to playlist names it.
    page.click("#psi-ex .psi-tile[data-name='Starfield']")
    page.wait_for_function("document.querySelector('#psi-side.open #psi-d-title')?.textContent == 'Starfield'", timeout=20000)
    clear_toasts(page)
    page.click("#psi-pl")
    page.wait_for_selector("#psi-pl-menu", timeout=5000)
    lists = page.eval_on_selector_all("#psi-pl-menu [data-path]", "els => els.map(e => e.dataset.path)")
    page.click("#psi-pl-menu [data-path='/sets/psitest.txt']")
    t = last_toast(page, "ok")
    lines = (overlay / "sets" / "psitest.txt").read_text().split("\n")
    want = "@formula:starfield"
    check(lists[0] == "/filelist.txt" and "/sets/psitest.txt" in lists and t == "1 added to “psitest”" and lines == [gif, want, ""],
          f"formulas playlist: Starfield added to psitest by name ('{t}'; {lines[1:]})")
    clear_toasts(page)
    page.click("#psi-pl")
    page.click("#psi-pl-menu [data-path='/sets/psitest.txt']")
    page.wait_for_selector("#toasts .toast", timeout=10000)
    t = page.eval_on_selector_all("#toasts .toast", "els => els.at(-1).textContent")
    check(t == "Already in “psitest”" and (overlay / "sets" / "psitest.txt").read_text().count("@formula") == 1,
          f"formulas playlist: added again, it is there once ('{t}')")
    # The editor: one of your own is saved on the panel first, then named
    # by its file (its `-- a:` comment, retired, is a comment: `a` an
    # undeclared slider).
    formula_editor(page, "-- a: level\nloop 4\ngray(a * x + saw(t / 4) * 0.1)")
    page.fill("#psi-name", "Smoke & ramp")
    # (Its line goes in once the field changes: focus elsewhere.)
    page.focus("#psi-src")
    page.wait_for_timeout(300)
    src = page.input_value("#psi-src")
    page.click("#psi-ed-pl")
    page.click("#psi-pl-menu [data-path='/sets/psitest.txt']")
    last_toast(page, "ok")
    mine = (overlay / "sets" / "psitest.txt").read_text().split("\n")[2]
    f = overlay / "formulas" / "smoke-ramp.psi"
    tick = page.inner_text("#psi-ed .tick")
    check(src.startswith('name "Smoke & ramp"\n-- a: level\n') and mine == "/formulas/smoke-ramp.psi"
          and f.exists() and f.read_text() == src and tick == "Saved ✓",
          f"formulas playlist: from the editor, saved on the panel and named by its file ({mine}; '{tick}')")
    # Saved again with a change: the same file.
    page.fill("#psi-src", src + "\n-- changed")
    page.wait_for_timeout(300)
    page.click("#psi-save")
    page.wait_for_function("document.querySelector('#psi-ed .tick')?.dataset.n >= 2", timeout=10000)
    check(f.read_text().endswith("-- changed") and sorted(p.name for p in (overlay / "formulas").glob("smoke-ramp*")) == ["smoke-ramp.psb", "smoke-ramp.psi"],
          "formulas playlist: saved again, the same file")
    # The playlist editor: by name, as Formulas.
    goto_view(page, "sets")
    page.click("#sets-list [data-path='/sets/psitest.txt'] button.pl")
    page.wait_for_selector("#set-editor", state="visible", timeout=10000)
    page.wait_for_function("document.querySelectorAll('#set-entries .vrow:not([hidden])').length >= 3", timeout=10000)
    page.wait_for_function("[...document.querySelectorAll('#set-entries .vrow .t')].some(t => t.textContent == 'Smoke & ramp')", timeout=10000)
    rows = page.eval_on_selector_all("#set-entries .vrow:not([hidden])",
                                     "els => els.map(r => [r.querySelector('.t').textContent, r.querySelector('.tag')?.textContent || ''])")
    check(entries(page) == lines[:2] + [mine] and rows[1:] == [["Starfield", "Formula"], ["Smoke & ramp", "Formula"]],
          f"formulas playlist: the playlist editor shows them by name ({rows})")
    shot(page, "formulas-playlist", "laptop")
    page.context.close()
    # The player plays them, by their names; a name not bundled is a 404.
    put_json(base + "/api/config", {"set": "psitest"})
    cur = wait_playing(base, want, 20)
    st = get_json(base + "/api/status")["now_playing"]
    check(cur == want and st["title"] == "Starfield", f"formulas playlist: the player plays it as “{st['title']}”")
    cur = wait_playing(base, mine, 30)
    st = get_json(base + "/api/status")["now_playing"]
    check(cur == mine and st["title"] == "Smoke & ramp", f"formulas playlist: and the file, as “{st['title']}”")
    put_json(base + "/api/config", {"set": ""})
    for path, code in (("@formula:no-such", 404), ("/formulas/gone.psi", 404)):
        try:
            post_json(base + "/api/play", {"path": path})
            got = 200
        except urllib.error.HTTPError as e:
            got = e.code
        check(got == code, f"formulas playlist: {path} is a {got}")
    for name in ("sets/psitest.txt", "formulas/smoke-ramp.psi", "formulas/kept-here.psi"):
        urllib.request.urlopen(urllib.request.Request(base + "/api/files/" + name, method="DELETE"), timeout=30)


# What the UI must never print for a Formula: its path or the player's words.
RAW_FORMULA = re.compile(r"@formula|/formulas/|\.psi\b|not a playable|Preview:")


def raw_text(page: Page) -> str:
    """The visible text, titles and labels: any raw Formula path in it, else ''."""
    text = page.evaluate("""() => [document.body.innerText,
        ...[...document.querySelectorAll('[title],[aria-label],[placeholder]')].map(e => [e.title, e.ariaLabel, e.placeholder].join(' ')),
        ...[...document.querySelectorAll('option')].map(o => o.textContent)].join('\\n')""")
    return "; ".join(l.strip() for l in text.split("\n") if RAW_FORMULA.search(l))[:200]


def now_formula_checks(browser, base: str, errors: list[str]) -> None:
    """Now with a Formula on the panel: the preview plays it (pkg-psi, loaded
    only then: js/nowpsi.js) at the panel's position, the title its name,
    no caption; one this browser can't find says so in plain words; a
    playlist of Formulas shows them by name in Now's Recently played and
    the playlist editor; nowhere `@formula…`, a .psi path or the player's
    own error."""
    post_json(base + "/api/play", {"path": "@formula:time-gate"})
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#now")
    page.wait_for_function("+document.querySelector('#now-panel')?.dataset.frames > 10", timeout=30000)
    wait_lit(page, "#now-panel", "now formula")
    a = canvas_sum(page, "#now-panel")
    page.wait_for_timeout(700)
    b = canvas_sum(page, "#now-panel")
    title, cap = page.inner_text("#now-title"), page.eval_on_selector("#now-cap", "e => e.textContent")
    check(a != b and title == "Time gate" and cap == "", f"now formula: the preview plays Time gate (moving {a != b}, title '{title}', caption '{cap}')")
    # In step: what the page draws against the panel's position, both now (loop 4.8 s).
    d = page.evaluate("""async () => { const s = await (await fetch('/api/status?now=1')).json();
        return [s.now_playing.elapsed_ms % 4800, +document.querySelector('#now-panel').dataset.ms]; }""")
    off = min((d[0] - d[1]) % 4800, (d[1] - d[0]) % 4800)
    check(off < 100, f"now formula: drawn at the panel's position ({d[1]} ms vs the panel's {d[0]} ms, {off} apart)")
    raw = raw_text(page)
    check(not raw, f"now formula: no Formula path or player error on Now ({raw!r})")
    shot(page, "now-formula", "laptop")
    # Paused (from here): the frame holds; resumed, it moves on.
    page.click("#now-pause")
    page.wait_for_timeout(500)
    a = (canvas_sum(page, "#now-panel"), page.eval_on_selector("#now-panel", "c => c.dataset.ms"))
    page.wait_for_timeout(900)
    b = (canvas_sum(page, "#now-panel"), page.eval_on_selector("#now-panel", "c => c.dataset.ms"))
    # (Held exactly where the panel is, not a frame eased towards it: js/nowpsi.js `pacer`.)
    d = page.evaluate("""async () => { const s = await (await fetch('/api/status?now=1')).json();
        return [s.paused, s.now_playing.elapsed_ms % 4800, +document.querySelector('#now-panel').dataset.ms]; }""")
    page.click("#now-pause")
    page.wait_for_timeout(900)
    c = page.eval_on_selector("#now-panel", "c => c.dataset.ms")
    check(a == b and c != b[1], f"now formula: paused, the preview holds its frame; resumed, it moves on ({a}, {b}, {c})")
    check(d[0] and abs(d[1] - d[2]) <= 1, f"now formula: paused, the frame held is the panel's (preview {d[2]} ms, panel {d[1]} ms)")
    # The sliders from the path.
    post_json(base + "/api/play", {"path": "@formula:time-gate?a=0.9"})
    page.wait_for_function("document.querySelector('#now-panel').dataset.src == '@formula:time-gate?a=0.9'", timeout=15000)
    q = page.eval_on_selector("#now-panel", "c => c.dataset.q")
    check(q.startswith(f"{round(0.9 * 65536)},"), f"now formula: the path's sliders are drawn with (a=0.9 -> {q})")
    # A trap while drawing (a frame's call throwing once): plain words, then
    # the next Formula on a fresh instance (`?now1`).
    mods: list[str] = []
    page.on("request", lambda r: mods.append(r.url) if "pkg-psi" in r.url else None)
    page.evaluate("""import('./js/web.js').then((m) => { const P = m.default.Preview.prototype, o = P.showRgb;
        P.showRgb = function () { P.showRgb = o; throw new Error('trap'); }; })""")
    page.wait_for_function("document.querySelector('#now-cap').textContent == 'Preview not available for this Formula'", timeout=10000)
    dead = page.eval_on_selector("#now-panel", "c => c.dataset.loops")
    post_json(base + "/api/play", {"path": "@formula:starfield"})
    page.wait_for_function("(c => c.dataset.src == '@formula:starfield' && c.dataset.loops == '1')(document.querySelector('#now-panel'))", timeout=15000)
    f1 = page.eval_on_selector("#now-panel", "c => +c.dataset.frames")
    page.wait_for_timeout(500)
    f2 = page.eval_on_selector("#now-panel", "c => +c.dataset.frames")
    check(dead == "0" and f2 > f1 and any("now1" in u for u in mods) and page.eval_on_selector("#now-cap", "e => e.textContent") == "",
          f"now formula: a trap says so and stops; the next Formula plays on a fresh instance (loops {dead}, frames {f1} -> {f2}, {[u.split('?')[1][:12] for u in mods if 'now' in u]})")
    # Hidden, the frames stop; back, they start again.
    goto_view(page, "library")
    hid = page.eval_on_selector("#now-panel", "c => c.dataset.loops")
    goto_view(page, "now")
    page.wait_for_function("document.querySelector('#now-panel').dataset.loops == '1'", timeout=10000)
    check(hid == "0", f"now formula: Now hidden, its Formula's frames stop (loops {hid}); back, they start again")
    page.context.close()
    srcs = {e["stem"]: e["src"] for e in json.loads(FORMULAS_JSON.read_text())}
    # Switches while the Formulas' text is slow to come (2.5 s): Formula ->
    # Formula -> Formula -> back, then a GIF; one loop at a time, the last
    # one's, then none, and no frame drawn after the GIF.
    page = new_page(browser, "laptop", errors)
    page.add_init_script("""(() => { const f = window.fetch; window.fetch = (u, o) => String(u).includes('formulas.json')
        ? new Promise((r) => setTimeout(r, 2500)).then(() => f(u, o)) : f(u, o); })()""")
    fj: list[str] = []
    page.on("request", lambda r: fj.append(r.url) if "formulas.json" in r.url else None)
    post_json(base + "/api/play", {"path": "@formula:time-gate"})
    page.goto(base + "/#now")
    page.wait_for_function("document.querySelector('#now-cap')?.textContent == 'Loading…'", timeout=15000)
    for p in ("@formula:starfield", "@formula:time-gate?a=0.5", "@formula:starfield?a=0.2"):
        post_json(base + "/api/play", {"path": p})
        page.wait_for_timeout(650)
    page.wait_for_function("document.querySelector('#now-panel').dataset.src == '@formula:starfield?a=0.2'", timeout=15000)
    page.wait_for_timeout(800)
    d = page.eval_on_selector("#now-panel", "c => [c.dataset.loops, c.dataset.src, +c.dataset.len]")
    check(d == ["1", "@formula:starfield?a=0.2", len(srcs["starfield"])], f"now formula: switched while loading, only the last one plays ({d})")
    gif = card_gifs()[0]
    post_json(base + "/api/play", {"path": gif})
    page.wait_for_function(f"document.querySelector('#now-drift').dataset.path == {json.dumps(gif)}", timeout=20000)
    f1 = page.eval_on_selector("#now-panel", "c => [c.dataset.loops, c.dataset.frames]")
    page.wait_for_timeout(700)
    f2 = page.eval_on_selector("#now-panel", "c => [c.dataset.loops, c.dataset.frames]")
    check(f1 == f2 and f1[0] == "0", f"now formula: then a GIF: no Formula frame drawn over it ({f1}, {f2})")
    check(len(fj) == 1, f"now formula: the bundled Formulas read once for four ({len(fj)} reads)")
    page.context.close()
    # One of yours on the card (its .psb written by the Formulas view), and an inline one.
    card_src = 'name "Card ramp"\nloop 2\ngray(saw(x + t / 2))'
    put_bytes(base + "/api/files/formulas/now-card.psi", card_src.encode())
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#formulas")
    open_formulas(page)
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            urllib.request.urlopen(base + "/formulas/now-card.psb", timeout=10).read()
            break
        except urllib.error.HTTPError:
            time.sleep(0.3)
    post_json(base + "/api/play", {"path": "/formulas/now-card.psi"})
    goto_view(page, "now")
    page.wait_for_function("document.querySelector('#now-panel').dataset.src == '/formulas/now-card.psi'", timeout=15000)
    d = (page.inner_text("#now-title"), page.eval_on_selector("#now-panel", "c => +c.dataset.len"), raw_text(page))
    check(d == ("Card ramp", len(card_src), ""), f"now formula: one of yours on the card plays by its name ({d})")
    # Its text not there for a moment (no answer, twice): read again (js/source.js queued), then it plays.
    expected.append("/formulas/now-card.psi")
    left = [2]
    def flaky(r):
        if left[0]:
            left[0] -= 1
            r.abort()
        else:
            r.continue_()
    page.route("**/formulas/now-card.psi", flaky)
    post_json(base + "/api/play", {"path": "@formula:starfield"})
    page.wait_for_function("document.querySelector('#now-panel').dataset.src == '@formula:starfield'", timeout=15000)
    post_json(base + "/api/play", {"path": "/formulas/now-card.psi"})
    page.wait_for_function("(c => c.dataset.src == '/formulas/now-card.psi' && c.dataset.loops == '1')(document.querySelector('#now-panel'))", timeout=20000)
    check(left[0] == 0 and page.eval_on_selector("#now-cap", "e => e.textContent") == "",
          "now formula: its text not there for a moment: read again, then it plays")
    page.unroute("**/formulas/now-card.psi")
    expected.remove("/formulas/now-card.psi")
    inline = page.evaluate("(src) => import('./js/psikit.js').then((m) => m.path({ src }))", srcs["starfield"])
    post_json(base + "/api/play", {"path": inline})
    page.wait_for_function("document.querySelector('#now-panel').dataset.src?.startsWith('@formula?psb=')", timeout=15000)
    d = (page.inner_text("#now-title"), page.eval_on_selector("#now-panel", "c => +c.dataset.len"), raw_text(page))
    check(d == ("Starfield", len(srcs["starfield"]), ""), f"now formula: an inline one plays as the Formula it was made from ({d[:2]}; {d[2]!r})")
    # Sent from this page (Show on panel): previewed, a second send too;
    # sent from elsewhere since, not this page's: plain words.
    bodies: list[bytes] = []
    page.on("request", lambda r: bodies.append(r.post_data_buffer) if "/api/play/formula" in r.url else None)
    for name, stem in (("Starfield", "starfield"), ("Time gate", "time-gate")):
        goto_view(page, "formulas")
        page.click(f"#psi-ex .psi-tile[data-name='{name}']")
        page.wait_for_function(f"document.querySelector('#psi-side.open #psi-d-title')?.textContent == {json.dumps(name)}", timeout=20000)
        clear_toasts(page)
        page.click("#psi-show")
        last_toast(page, "ok")
        goto_view(page, "now")
        page.wait_for_function(f"(c => c.dataset.src?.startsWith('@formula:~sent') && +c.dataset.len == {len(srcs[stem])})(document.querySelector('#now-panel'))", timeout=15000)
        check(page.eval_on_selector("#now-cap", "e => e.textContent") == "", f"now formula: sent from this page, {name} previews")
    post_bytes(base + "/api/play/formula", bodies[0])
    page.wait_for_function("document.querySelector('#now-cap').textContent == 'Preview not available for this Formula'", timeout=15000)
    check(page.eval_on_selector("#now-panel", "c => c.dataset.loops") == "0", "now formula: sent from elsewhere since: not previewed as this page's")
    page.context.close()
    urllib.request.urlopen(urllib.request.Request(base + "/api/files/formulas/now-card.psi", method="DELETE"), timeout=30)
    post_json(base + "/api/play", {"path": "@formula:time-gate"})
    # One this browser can't find (the bundled list empty): plain words.
    page = new_page(browser, "laptop", errors)
    page.route("**/formulas.json*", lambda r: r.fulfill(status=200, content_type="application/json", body="[]"))
    page.goto(base + "/#now")
    page.wait_for_function("document.querySelector('#now-cap')?.textContent == 'Preview not available for this Formula'", timeout=30000)
    title, raw = page.inner_text("#now-title"), raw_text(page)
    check(title == "Time gate" and not raw, f"now formula: no preview possible -> 'Preview not available for this Formula', named '{title}' ({raw!r})")
    shot(page, "now-formula-fallback", "laptop")
    page.context.close()
    # The bundled list not answered (twice): "Panel not reachable", asked again, then it plays.
    page = new_page(browser, "laptop", errors)
    expected.append("formulas.json")
    left = [2]
    def gone(r):
        if left[0]:
            left[0] -= 1
            r.abort()
        else:
            r.continue_()
    page.route("**/formulas.json*", gone)
    page.goto(base + "/#now")
    page.wait_for_function("document.querySelector('#now-cap')?.textContent == 'Panel not reachable'", timeout=15000)
    page.wait_for_function("(c => c?.dataset.src == '@formula:time-gate' && c.dataset.loops == '1')(document.querySelector('#now-panel'))", timeout=15000)
    check(left[0] == 0 and page.eval_on_selector("#now-cap", "e => e.textContent") == "",
          "now formula: the bundled list not answered: 'Panel not reachable', then it plays")
    expected.remove("formulas.json")
    page.context.close()
    # A playlist of Formulas: by name in Recently played and the editor.
    gif = card_gifs()[0]
    put_text(base + "/api/sets/nowpsi", "\n".join([gif, "@formula:time-gate", "@formula:starfield", ""]))
    put_json(base + "/api/config", {"set": "nowpsi"})
    deadline = time.time() + 40
    rec: list[str] = []
    while time.time() < deadline:
        rec = get_json(base + "/api/status?recent=1").get("recent") or []
        if {"@formula:time-gate", "@formula:starfield"} <= set(rec):
            break
        time.sleep(0.5)
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#now")
    page.wait_for_function("[...document.querySelectorAll('#now-recent .grow')].map(e => e.textContent).includes('Starfield')", timeout=20000)
    names = page.eval_on_selector_all("#now-recent .grow", "els => els.map(e => e.textContent)")
    raw = raw_text(page)
    check({"Time gate", "Starfield"} <= set(names) and not raw, f"now formula: Recently played names the Formulas ({names}; {raw!r})")
    goto_view(page, "sets")
    page.click("#sets-list [data-path='/sets/nowpsi.txt'] button.pl")
    page.wait_for_selector("#set-editor", state="visible", timeout=10000)
    page.wait_for_function("document.querySelectorAll('#set-entries .vrow:not([hidden])').length >= 3", timeout=10000)
    rows = page.eval_on_selector_all("#set-entries .vrow:not([hidden]) .t", "els => els.map(e => e.textContent)")
    raw = raw_text(page)
    check(rows[1:] == ["Time gate", "Starfield"] and not raw, f"now formula: the playlist editor names them ({rows}; {raw!r})")
    open_row_menu(page, "#set-entries", 1)
    head, raw = page.inner_text("#ov-menu .mh"), raw_text(page)
    check(head.startswith("Time gate") and not raw, f"now formula: a Formula's row menu names it ('{head}'; {raw!r})")
    page.keyboard.press("Escape")
    goto_view(page, "sets")
    raw = raw_text(page)
    check(not raw, f"now formula: no Formula path in Playlists ({raw!r})")
    page.context.close()
    put_json(base + "/api/config", {"set": ""})
    urllib.request.urlopen(urllib.request.Request(base + "/api/files/sets/nowpsi.txt", method="DELETE"), timeout=30)


def now_sent_checks(browser, base: str, errors: list[str]) -> None:
    """Now's preview of a Formula sent from this page (`@formula:~sent`):
    after 20 s on a panel whose position runs behind its clock (the mock
    at 0.97); paused, Now left and come back to; a live edit in the editor
    (the panel starting it over) followed."""
    get_json(base + "/mock/rate?r=0.97")
    srcs = {e["stem"]: e["src"] for e in json.loads(FORMULAS_JSON.read_text())}
    try:
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/#formulas")
        open_formulas(page)
        page.click("#psi-ex .psi-tile[data-name='Starfield']")
        page.wait_for_function("document.querySelector('#psi-side.open #psi-d-title')?.textContent == 'Starfield'", timeout=20000)
        clear_toasts(page)
        page.click("#psi-show")
        last_toast(page, "ok")
        page.wait_for_timeout(20000)
        goto_view(page, "now")
        sent = f"(c => c.dataset.src?.startsWith('@formula:~sent') && +c.dataset.len == {len(srcs['starfield'])} && c.dataset.loops == '1')(document.querySelector('#now-panel'))"
        page.wait_for_function(sent, timeout=15000)
        page.wait_for_timeout(3000)
        d = (page.eval_on_selector("#now-cap", "e => e.textContent"), page.eval_on_selector("#now-panel", "c => c.dataset.loops"))
        check(d == ("", "1"), f"now sent: 20 s on, the position behind the clock (0.97), still previewed as this page's ({d})")
        # Paused, Now left a while and come back: still this page's, held.
        page.click("#now-pause")
        page.wait_for_timeout(1500)
        goto_view(page, "library")
        page.wait_for_timeout(3000)
        goto_view(page, "now")
        page.wait_for_function(sent, timeout=15000)
        a = page.eval_on_selector("#now-panel", "c => c.dataset.ms")
        page.wait_for_timeout(1000)
        d = (page.eval_on_selector("#now-cap", "e => e.textContent"), a, page.eval_on_selector("#now-panel", "c => c.dataset.ms"))
        check(d[0] == "" and d[1] == d[2], f"now sent: paused, left and come back to: previewed, held ({d})")
        page.click("#now-pause")
        # A live edit in the editor: the new text followed.
        src1 = 'name "Live one"\nloop 2\ngray(saw(x + t / 2))'
        formula_editor(page, src1)
        clear_toasts(page)
        page.click("#psi-ed-show")
        last_toast(page, "ok")
        src2 = src1 + "\n-- edited live, a longer text"
        page.fill("#psi-src", src2)
        page.wait_for_timeout(1500)
        goto_view(page, "now")
        try:
            page.wait_for_function(f"(c => c.dataset.src?.startsWith('@formula:~sent') && +c.dataset.len == {len(src2)})(document.querySelector('#now-panel'))", timeout=15000)
        except PlaywrightTimeoutError:
            pass
        d = page.eval_on_selector("#now-panel", "c => [+c.dataset.len, c.dataset.loops]")
        check(d == [len(src2), "1"], f"now sent: a live edit from the editor followed ({d}, want {len(src2)})")
        page.context.close()
    finally:
        get_json(base + "/mock/rate?r=1")


def now_identity_checks(browser, base: str, errors: list[str]) -> None:
    """`now_playing.seed` and `sent` (Connect P1 F0): the status carries the
    seed the Formula on screen opened with and the sent one's identity (the
    CRC-32 of its compiled bytes); Now draws with the panel's seed, and takes
    the panel's sent Formula as this page's only while those bytes are this
    page's send (not by its start and name: one sent from elsewhere in place,
    nameless, is not this page's; the same bytes sent again are)."""
    src_a = "loop forever\ngray(frac(x + t/8 + seed))"
    src_b = "loop forever\ngray(frac(y + t/8 + seed))"
    page = new_page(browser, "laptop", errors)
    bodies: list[bytes] = []
    page.on("request", lambda r: bodies.append(r.post_data_buffer) if "/api/play/formula" in r.url else None)
    page.goto(base + "/#formulas")
    formula_editor(page, src_a)
    clear_toasts(page)
    page.click("#psi-ed-show")
    last_toast(page, "ok")
    np = get_json(base + "/api/status")["now_playing"]
    want = zlib.crc32(bodies[-1]) if bodies else None
    check(np.get("path", "").startswith("@formula:~sent") and np.get("sent") == want,
          f"now identity: the status' sent is the CRC-32 of the bytes sent ({np.get('sent')}, want {want})")
    seed = np.get("seed")
    check(isinstance(seed, int) and 0 <= seed < 65536, f"now identity: a Formula on screen has its seed, 0..1 in Q16.16 ({seed!r})")
    goto_view(page, "now")
    mine = f"(c => c.dataset.src?.startsWith('@formula:~sent') && +c.dataset.len == {len(src_a)} && c.dataset.loops == '1')(document.querySelector('#now-panel'))"
    try:
        page.wait_for_function(mine, timeout=15000)
    except PlaywrightTimeoutError:
        pass
    d = page.eval_on_selector("#now-panel", "c => [c.dataset.loops, +c.dataset.len, c.dataset.seed]")
    check(d == ["1", len(src_a), str(seed)], f"now identity: this page's send previewed with the panel's seed ({d}, want {['1', len(src_a), str(seed)]})")
    # Another, nameless, sent from elsewhere over it in place (the same
    # start, the same title): not this page's.
    other = page.evaluate("(src) => import('./js/psikit.js').then((m) => Array.from(m.program(src)))", src_b)
    page.wait_for_timeout(2200)  # this page's send over 2 s old: no waiting for it
    post_bytes(base + "/api/play/formula", bytes(other))
    np2 = get_json(base + "/api/status")["now_playing"]
    check(np2.get("ordinal") == np.get("ordinal") and np2.get("title") == np.get("title") and np2.get("sent") == zlib.crc32(bytes(other)),
          f"now identity: sent from elsewhere in place: the same start and title, its own sent ({np2})")
    no = "(c => c.dataset.loops == '0' && document.querySelector('#now-cap').textContent == 'Preview not available for this Formula')(document.querySelector('#now-panel'))"
    try:
        page.wait_for_function(no, timeout=8000)
    except PlaywrightTimeoutError:
        pass
    d = (page.eval_on_selector("#now-panel", "c => c.dataset.loops"), page.eval_on_selector("#now-cap", "e => e.textContent"))
    check(d == ("0", "Preview not available for this Formula"), f"now identity: another sent in place is not previewed as this page's ({d})")
    # This page's bytes again, from elsewhere: its identity, so this page's.
    post_bytes(base + "/api/play/formula", bodies[-1])
    try:
        page.wait_for_function(mine, timeout=8000)
    except PlaywrightTimeoutError:
        pass
    d = (page.eval_on_selector("#now-panel", "c => [c.dataset.loops, +c.dataset.len]"), page.eval_on_selector("#now-cap", "e => e.textContent"))
    check(d == (["1", len(src_a)], ""), f"now identity: this page's bytes sent again: previewed as this page's ({d})")
    page.context.close()


def formula_keep_checks(browser, base: str, errors: list[str]) -> None:
    """What is played by hand stays until changed (opendmd_core::
    hand_picked): a Formula shown on the panel past the mock's dwell
    (`now_playing.kept_s` 0), through a live edit; Now says so and Back to
    the playlist ends it; a GIF played from the Library too. No Keep on the
    panel setting anywhere; an older app's `formula_keep` PUT is ignored."""
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#formulas")
    open_formulas(page)
    page.click("#psi-ex .psi-tile >> nth=0")
    check(page.locator("#psi-keep, #psi-keep-row").count() == 0, "keep: no Keep on the panel in the Formula's details")
    bodies: list[bytes] = []
    page.on("request", lambda r: bodies.append(r.post_data_buffer) if "/api/play/formula" in r.url else None)
    clear_toasts(page)
    page.click("#psi-show")
    last_toast(page, "ok")
    st = get_json(base + "/api/status")["now_playing"]
    ordinal, path = st["ordinal"], st["path"]
    check(path.startswith("@formula") and st.get("kept_s") == 0, f"keep: Show on panel keeps it until changed (kept_s {st.get('kept_s')})")
    # Past the mock's 4 s dwell, and through a live edit.
    time.sleep(5)
    live = SENT + "?a=0.25"
    post_bytes(base + "/api/play/formula?live=1&a=0.25", bodies[-1])
    time.sleep(1)
    st = get_json(base + "/api/status")["now_playing"]
    check(st["ordinal"] == ordinal and st["path"] == live and st.get("kept_s") == 0,
          f"keep: still on the panel past the dwell, kept through a live edit (ordinal {st['ordinal']} vs {ordinal}, kept_s {st.get('kept_s')})")
    goto_view(page, "now")
    page.wait_for_selector("#now-kept:not([hidden])", timeout=5000)
    t = page.inner_text("#now-kept-text")
    check(t == "Kept on the panel until you change it" and page.inner_text("#now-unkeep") == "Back to the playlist",
          f"keep: Now says it is kept, with Back to the playlist ('{t}')")
    shot(page, "now-kept", "laptop")
    page.click("#now-unkeep")
    page.wait_for_selector("#now-kept", state="hidden", timeout=5000)
    st = get_json(base + "/api/status")["now_playing"]
    check(st["ordinal"] != ordinal and not st["path"].startswith("@formula") and "kept_s" not in st,
          f"keep: Back to the playlist moves on and the keep ends ({st['path'][:40]})")
    # A GIF played by hand is kept too, past the dwell; Now offers the way back.
    gif = card_gifs()[0]
    post_json(base + "/api/play", {"path": gif})
    time.sleep(5)
    st = get_json(base + "/api/status")["now_playing"]
    page.wait_for_selector("#now-kept:not([hidden])", timeout=5000)
    check(st["path"] == gif and st.get("kept_s") == 0 and page.inner_text("#now-kept-text") == "Kept on the panel until you change it",
          f"keep: a GIF played by hand stays past the dwell, kept until changed ({st['path'][:40]}, kept_s {st.get('kept_s')})")
    # An older app's setting: taken without an error, changing nothing.
    put_json(base + "/api/config", {"formula_keep": "1m"})
    check("formula_keep" not in get_json(base + "/api/config") and get_json(base + "/api/status")["now_playing"].get("kept_s") == 0,
          "keep: an older app's formula_keep PUT is taken and changes nothing; GET has no formula_keep")
    goto_view(page, "settings/play")
    page.wait_for_selector("#st-tab-play", timeout=10000)
    check(page.locator("#st-keep").count() == 0 and "Each GIF or Formula stays" in page.inner_text("#st-tab-play"),
          "keep: Settings › Playback has no keep setting, and says Each GIF or Formula stays")
    post_json(base + "/api/skip", {})
    page.context.close()


IMPORT_SEND = """([u, b64, fields, size]) => {
    const bytes = b64 ? Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)) : new Uint8Array(size);
    if (!b64) bytes.set([71, 73, 70, 56]);
    addEventListener('message', function on(e) {
        if (e.data?.type !== 'opendmd-import-ready') return;
        removeEventListener('message', on);
        const buf = bytes.buffer;
        e.source.postMessage({ type: 'opendmd-import', gif: buf, ...fields }, '*', [buf]);
        window.__sent = buf.byteLength;  // 0 once transferred
    });
    window.__kid = window.open(u, '_blank');
}"""


def import_open(opener: Page, base: str, errors: list[str], gif: bytes | None, fields: dict, size: int = 0) -> Page:
    """The panel's app opened at `#import` by `opener` (as the site's Create
    Art opens it with Send to my panel), its ready answered with a GIF
    (`gif`, or `size` zero bytes after a GIF header) transferred by postMessage."""
    import base64
    with opener.context.expect_page() as info:
        opener.evaluate(IMPORT_SEND, [base + "/#import", base64.b64encode(gif).decode() if gif else "", fields, size])
    app = info.value
    app.on("pageerror", lambda e: errors.append(f"[import] pageerror: {e}"))
    app.offers = []  # the playlist offers dismissed, so a check can wait for one
    app.on("dialog", lambda d: (app.offers.append(d.message), d.dismiss()))  # (the playlist offer: not this time)
    return app


def import_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Send to panel from the website (its Studio, and the converter it frames): the app opened at
    `#import` says it is ready to its opener, takes the GIF it sends (a
    transferred ArrayBuffer, from opendmd.dev or the app's own origin) and
    opens the Library's Add GIFs with the file, its title, platform, author
    and logo filled in; Add puts it and its prepared copy on the card, there
    after a reload. Refused, and said: no opener, too big, not a GIF; an
    opener on another origin is ignored."""
    from PIL import Image, ImageDraw
    frames = []
    for i in range(3):
        im = Image.new("RGB", (128, 32), (10, 20, 80))
        ImageDraw.Draw(im).rectangle([10 + 30 * i, 8, 40 + 30 * i, 24], fill=(240, 200, 40))
        frames.append(im)
    import io
    b = io.BytesIO()
    frames[0].save(b, "GIF", save_all=True, append_images=frames[1:], duration=120, loop=0)
    gif = b.getvalue()
    opener = new_page(browser, "laptop", errors)
    opener.goto(base + "/#now")
    opener.wait_for_selector("#view-now.on", timeout=20000)
    fields = {"name": "SNES_Import_Test_LOGO_01_tester1.gif", "title": "Import Test", "platform": "SNES", "author": "tester1", "logo": True}
    app = import_open(opener, base, errors, gif, fields)
    app.wait_for_selector("#dl .dl-item", timeout=30000)
    got = app.evaluate("""() => { const i = document.querySelector('#dl .dl-item'); return {title: i.querySelector('.dl-title').value,
        platform: i.querySelector('.dl-plat').value, author: i.querySelector('.dl-author').value, img: !!i.querySelector('img'), file: i.textContent}; }""")
    check(app.url.endswith("#library") and got["title"] == "Import Test" and got["platform"] == "SNES" and got["author"] == "tester1"
          and got["img"] and opener.evaluate("window.__sent") == 0,
          f"import: #import -> Add GIFs filled in from what the site sent, the GIF transferred ({got['title']}, {got['platform']}, {got['author']})")
    app.select_option("#dl .dl-cat", "Other")
    app.wait_for_function("document.querySelector('#dl .dl-item').dataset.name && !document.querySelector('#dl-ok').disabled", timeout=10000)
    name = app.get_attribute("#dl .dl-item", "data-name")
    path = f"/gifs/Other/{name}"
    parsed = app.evaluate(f"import('./js/state.js').then(m => m.app.wasm.parsePath({json.dumps(path)}))")
    check((parsed["platform"], parsed["title"], "LOGO" in parsed["flags"], "tester1" in parsed["flags"]) == ("SNES", "Import Test", True, True),
          f"import: named as the site named it, the logo and author kept ({name})")
    app.click("#dl-ok")
    f, copy = overlay / path.lstrip("/"), overlay / cache_path(path).lstrip("/")
    deadline = time.time() + 60
    while time.time() < deadline and not (f.exists() and copy.exists()):
        time.sleep(0.2)
    check(f.exists() and f.read_bytes() == gif and copy.exists(), f"import: Add -> {path} on the card, byte for byte, and its prepared copy")
    # The playlist offer comes after the Library shows the GIF: let it be
    # asked (and dismissed) first, or the reload lands on an open dialog.
    deadline = time.time() + 20
    while time.time() < deadline and not app.offers:
        app.wait_for_timeout(100)
    check(bool(app.offers), f"import: the playlist offer was asked ({app.offers[:1]})")
    app.reload()
    app.wait_for_selector("#view-library.on", timeout=20000)
    check(app.locator("#dl").count() == 0, "import: a reload doesn't ask again")
    lib_row(app, path)
    check(True, "import: after a reload the Library lists it")
    no_leaks(app, "import")
    app.close()
    # Too big, and not a GIF: said, nothing added.
    app = import_open(opener, base, errors, None, {"name": "Big.gif", "title": "Big"}, size=4 * 1024 * 1024 + 1)
    t = toast_or_none(app, "bad", 20000)
    check("over 4 MB" in t and app.locator("#dl").count() == 0, f"import: over 4 MB refused, said ('{t}')")
    app.close()
    app = import_open(opener, base, errors, b"PNG not a gif at all", {"name": "x.gif"})
    t = toast_or_none(app, "bad", 20000)
    check("isn’t a GIF" in t and app.locator("#dl").count() == 0, f"import: not a GIF refused, said ('{t}')")
    app.close()
    opener.context.close()
    # An opener on another site: ignored.
    other = new_page(browser, "laptop", errors)
    other.context.route("http://elsewhere.test/**", lambda r: r.fulfill(status=200, headers={"content-type": "text/html"}, body="<!doctype html><p>elsewhere"))
    other.goto("http://elsewhere.test/")
    app = import_open(other, base, errors, gif, fields)
    # It is never told the app is ready (READY goes to the allowed origins
    # only, not '*': the review's L8), so it sends blindly, every 200 ms.
    other.evaluate("""([b64, fields]) => {
        window.__blind = 0;
        const t = setInterval(() => {
            const buf = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)).buffer;
            window.__kid.postMessage({ type: 'opendmd-import', gif: buf, ...fields }, '*', [buf]);
            window.__blind++;
        }, 200);
        setTimeout(() => clearInterval(t), 4000);
    }""", [base64.b64encode(gif).decode(), fields])
    app.wait_for_selector("#view-library.on", timeout=20000)
    app.wait_for_timeout(3000)
    sent, blind = other.evaluate("window.__sent"), other.evaluate("window.__blind")
    check(app.locator("#dl").count() == 0 and sent is None and blind > 5,
          f"import: an opener on another site is not told the app is ready, and the GIFs it sends anyway are ignored (ready: {sent is not None}, sent {blind})")
    other.context.close()
    # No opener: said.
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#import")
    t = toast_or_none(page, "bad", 20000)
    check("send it again from the Studio on opendmd.dev" in t and page.url.endswith("#library"), f"import: no opener -> '{t}'")
    page.context.close()
    # Leave the card as it was.
    urllib.request.urlopen(urllib.request.Request(base + "/api/files" + path, method="DELETE"), timeout=30).read()


def formulas_remix_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Open on my panel: the site hands a Formula to the panel's app by name
    (`#gallery=<slug>`: a bundled one is built in, another fetched from
    opendmd.dev/formulas/src/, here a stand-in) or, edited, by postMessage
    from the page that opened it (`#remix`, from opendmd.dev or the app's
    own origin only), never in the link. A gallery one opens as a draft,
    saved by Save only (a link writes nothing to the card); a sent one is
    saved on the panel as it arrives (under Your formulas, kept over a
    reload; the same text not twice; a bundled one needs nothing; one that
    doesn't work isn't saved, and comes back as not saved yet) and opens in
    the editor; a name it doesn't have, no opener, or an opener elsewhere:
    said plainly."""
    raw = (REPO / "opendmd-web/formulas/searchlight.psi").read_text()
    src = raw.split("\n", 2)[2]
    f = overlay / "formulas" / "searchlight.psi"
    if f.exists():
        f.unlink()
    page = new_page(browser, "laptop", errors)
    asked: list[str] = []

    def site(route):
        asked.append(route.request.url)
        slug = route.request.url.rsplit("/", 1)[1]
        if slug == "searchlight.psi":
            route.fulfill(status=200, body=raw, headers={"content-type": "text/plain; charset=utf-8", "access-control-allow-origin": "*"})
        else:
            route.fulfill(status=404, body="no", headers={"access-control-allow-origin": "*"})
    page.context.route("https://opendmd.dev/formulas/src/*", site)
    # A gallery Formula the panel doesn't come with, a slider moved on the site.
    page.goto(base + "/#gallery=searchlight&a=0.6")
    page.wait_for_selector("#psi-ed #psi-src", timeout=20000)
    # (The editor opens before the fetched text is in it: wait for its name.)
    try:
        page.wait_for_function("document.querySelector('#psi-name')?.value !== ''", timeout=10000)
    except Exception:
        pass
    got = (page.input_value("#psi-src"), page.input_value("#psi-name"), page.input_value("#psi-ed-sl-a"), page.evaluate("location.hash"))
    check(got == (src, "Searchlight", "0.6", "#formulas/edit") and asked == ["https://opendmd.dev/formulas/src/searchlight.psi"],
          f"remix: a gallery Formula is fetched by name and opens in the editor ({got[1:]}, {asked})")
    # Not saved by the link (anyone can craft one): a draft, until Save.
    t = toast_or_none(page, "ok")
    page.wait_for_timeout(300)
    check(not f.exists() and "Save keeps it" in t,
          f"remix: a gallery Formula opens as a draft, nothing written to the card ('{t}')")
    shot(page, "formulas-remix", "laptop")
    page.click("#psi-save")
    page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
    page.wait_for_timeout(300)
    check(f.exists() and f.read_text() == src,
          "remix: Save keeps the gallery Formula on the panel (/formulas/searchlight.psi)")
    # Still there after a reload, under Your formulas, with the slider as sent.
    page.goto(base + "/#formulas")
    page.reload()
    page.wait_for_selector("#psi-ex .psi-tile", timeout=20000)
    check(page.eval_on_selector_all("#psi-mine .psi-tile", "els => els.map(e => e.dataset.name)").count("Searchlight") == 1,
          "remix: after a reload the gallery Formula is under Your formulas")
    # A change saved later goes into the same file, not a second one.
    if page.locator("#psi-mine .psi-tile[data-name='Searchlight']").count():
        page.click("#psi-mine .psi-tile[data-name='Searchlight']")
        page.click("#psi-edit")
        page.wait_for_selector("#psi-ed #psi-src", timeout=10000)
        page.fill("#psi-src", src.replace("0.4", "0.5", 1))
        page.wait_for_timeout(300)
        page.click("#psi-save")
        page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
    check(f.exists() and f.read_text() == src.replace("0.4", "0.5", 1) and sorted(p.name for p in (overlay / "formulas").glob("searchlight*.psi")) == ["searchlight.psi"],
          "remix: Save afterwards changes the same file (/formulas/searchlight.psi, no second copy)")
    # Edited on the site (Open on my panel, a changed one): sent by postMessage,
    # saved as it arrives, kept over a reload and a trip to another view.
    sent_src = 'name "Sent rings"\nloop 4\ngray(saw(x - t/4))'
    sf = overlay / "formulas" / "sent-rings.psi"
    opener = new_page(browser, "laptop", errors)
    opener.goto(base + "/version.txt")
    app = remix_open(opener, base, errors, sent_src, "Sent rings", a=0.25)
    t = toast_or_none(app, "ok")
    app.wait_for_timeout(300)
    check(sf.exists() and sf.read_text() == sent_src and "Your formulas" in t,
          f"remix: a Formula sent from the site is saved on the panel as it arrives (/formulas/sent-rings.psi, '{t}')")
    app.goto(base + "/#library")
    app.wait_for_timeout(500)
    app.goto(base + "/#formulas")
    app.reload()
    app.wait_for_selector("#psi-ex .psi-tile", timeout=20000)
    mine = app.eval_on_selector_all("#psi-mine .psi-tile", "els => els.map(e => e.dataset.name)")
    check(mine.count("Searchlight") == 1 and mine.count("Sent rings") == 1, f"remix: after another view and a reload it is under Your formulas ({mine})")
    opener.context.close()
    # The same Formula sent again: opened, not saved twice.
    opener = new_page(browser, "laptop", errors)
    opener.goto(base + "/version.txt")
    app = remix_open(opener, base, errors, sent_src, "Sent rings")
    app.wait_for_timeout(500)
    check(sorted(p.name for p in (overlay / "formulas").glob("sent-rings*.psi")) == ["sent-rings.psi"] and app.input_value("#psi-name") == "Sent rings",
          "remix: the same Formula sent again opens the saved one, no second copy")
    opener.context.close()
    # One that doesn't work: not saved, said, and offered back as not saved yet.
    opener = new_page(browser, "laptop", errors)
    opener.goto(base + "/version.txt")
    app = remix_open(opener, base, errors, 'name "Broken rings"\ngray(', "Broken rings")
    t = toast_or_none(app, "bad")
    check(not (overlay / "formulas" / "broken-rings.psi").exists() and "isn’t saved" in t,
          f"remix: a Formula that doesn't work isn't saved, and says so ('{t}')")
    app.goto(base + "/#formulas")
    app.reload()
    app.wait_for_selector("#psi-ex .psi-tile", timeout=20000)
    cont = app.inner_text("#psi-cont") if app.locator("#psi-cont").count() else ""
    check("Broken rings" in cont, f"remix: after a reload it is offered back, not saved yet ('{cont[:60]}')")
    if cont:
        app.click("#psi-cont-drop")
    opener.context.close()
    # A bundled one: here already, nothing fetched, nothing saved.
    asked.clear()
    # (Leaving out the compiled .psb of a Formula on the card itself, which
    # the panel writes when it first plays it: tools/ci-card.py's ci-test.)
    card_psb = {p.stem + ".psb" for p in (CARD / "formulas").glob("*.psi")}
    saved = lambda: sorted(p.name for p in (overlay / "formulas").glob("*") if p.name not in card_psb)
    # The earlier steps' writes settled first (a compiled .psb lands a moment
    # after its Formula is saved; on a slow machine, after this started).
    before, still, deadline = saved(), 0.0, time.time() + 15
    while still < 1.5 and time.time() < deadline:
        time.sleep(0.25)
        now = saved()
        still = still + 0.25 if now == before else 0.0
        before = now
    page.goto("about:blank")
    page.goto(base + "/#gallery=starfield")
    page.wait_for_selector("#psi-ed #psi-src", timeout=20000)
    star = next(e for e in bundled() if e["name"] == "Starfield")
    # The editor takes its source a moment after it shows (longer on a slow machine).
    try:
        page.wait_for_function("src => document.querySelector('#psi-src').value === src", arg=star["src"], timeout=10000)
    except PlaywrightTimeoutError:
        pass  # the check below says what it holds
    page.wait_for_timeout(500)
    after = saved()
    got = page.input_value("#psi-src")
    check(got == star["src"] and not asked and after == before,
          f"remix: a bundled one opens from the panel's own copy, nothing saved ({asked}, new {sorted(set(after) - set(before))}, gone {sorted(set(before) - set(after))}"
          f"{'' if got == star['src'] else ', the editor holds ' + repr(got[:60])})")
    # A name the gallery doesn't have (its 404 expected).
    expected.append("/formulas/src/no-such-formula")
    page.goto("about:blank")
    page.goto(base + "/#gallery=no-such-formula")
    t = last_toast(page, "bad")
    check(t == "Couldn’t open that Formula: the gallery has no Formula by that name" and page.evaluate("location.hash") == "#formulas",
          f"remix: a name the gallery doesn't have says so ('{t}')")
    # `#remix` with no page that opened it.
    page.goto("about:blank")
    page.goto(base + "/#remix")
    t = last_toast(page, "bad")
    check(t == "Couldn’t open that Formula: open it again from opendmd.dev", f"remix: no page sending it says so ('{t}')")
    # Sent from another site: ignored, and said after the wait.
    other = new_page(browser, "laptop", errors)
    other.context.route("http://elsewhere.test/**", lambda r: r.fulfill(status=200, headers={"content-type": "text/html"}, body=(
        "<!doctype html><script>addEventListener('message', (e) => { if (e.data?.type === 'opendmd-remix-ready') "
        "e.source.postMessage({type: 'opendmd-remix', name: 'Elsewhere', src: 'gray(1)'}, '*'); });</script>")))
    other.goto("http://elsewhere.test/")
    with other.context.expect_page() as info:
        other.evaluate("u => { window.open(u, '_blank'); }", base + "/#remix")
    app = info.value
    app.wait_for_selector("#toasts .toast.bad", timeout=20000)
    t = app.eval_on_selector_all("#toasts .toast.bad", "els => els.at(-1).textContent")
    check("didn’t send it" in t and app.input_value("#psi-name") != "Elsewhere" if app.locator("#psi-name").count() else "didn’t send it" in t,
          f"remix: a Formula sent from another site is ignored ('{t}')")
    other.context.close()
    page.context.close()
    for p in [*(overlay / "formulas").glob("searchlight*.psi"), *(overlay / "formulas").glob("sent-rings*.psi")]:
        urllib.request.urlopen(urllib.request.Request(base + f"/api/files/formulas/{p.name}", method="DELETE"), timeout=30)


def formulas_store_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Your Formulas on the panel when the panel can't list them: said, not
    shown as none, and nothing saved over one already there (a save waits
    for a listing that works); once it lists again, the one there is whole."""
    d = overlay / "formulas"
    d.mkdir(parents=True, exist_ok=True)
    keep = d / "kept-rings.psi"
    kept = 'name "Kept rings"\nloop 4\ngray(saw(x + t/4))'
    keep.write_text(kept)
    expected.append("/api/files?dir=%2Fformulas")
    try:
        opener = new_page(browser, "laptop", errors)
        fail = lambda r: r.fulfill(status=500, body="card error", headers={"content-type": "text/plain"})
        opener.context.route("**/api/files?dir=%2Fformulas", fail)
        opener.goto(base + "/#formulas")
        t = toast_or_none(opener, "bad")
        check("Couldn’t read your Formulas" in t and opener.locator("#psi-mine .psi-tile").count() == 0,
              f"store: a listing that fails is said, not shown as no Formulas ('{t}')")
        opener.goto(base + "/version.txt")
        app = remix_open(opener, base, errors, 'name "Kept rings"\nloop 4\ngray(1)', "Kept rings")
        t = toast_or_none(app, "bad")
        check(keep.read_text() == kept and sorted(p.name for p in d.glob("kept-rings*")) == ["kept-rings.psi"] and "isn’t saved" in t,
              f"store: with no listing nothing is saved over a Formula already there ('{t}')")
        opener.context.unroute("**/api/files?dir=%2Fformulas", fail)
        app.goto(base + "/#formulas")
        app.reload()
        app.wait_for_selector("#psi-ex .psi-tile", timeout=20000)
        mine = app.eval_on_selector_all("#psi-mine .psi-tile", "els => els.map(e => e.dataset.name)")
        check(mine.count("Kept rings") == 1 and keep.read_text() == kept, f"store: listed again, the one there is whole ({mine})")
        if app.locator("#psi-cont-drop").count():
            app.click("#psi-cont-drop")
        opener.context.close()
    finally:
        expected.remove("/api/files?dir=%2Fformulas")
        for p in d.glob("kept-rings*"):
            p.unlink()


def formulas_copy_checks(browser, base: str, errors: list[str]) -> None:
    """One of yours, its name changed: Save asks (announced, Save as new
    focused; Escape saves nothing). Save as new leaves the original byte for
    byte and makes a new one, the editor on it, with Earlier versions of its
    own; Rename is as before (the same Formula, its Earlier versions keeping
    the old text). Duplicate in Details makes "<name> 2" beside it; Save a copy
    in the editor too. A name another of yours has is never taken: a
    numbered one is offered. The same with no card (this browser's list)."""
    # (No card: a mock of its own, `--sd none`.)
    ov = Path(tempfile.mkdtemp(prefix="web-smoke-copy-"))
    proc, base2 = start_mock(["--root", str(CARD), "--overlay", str(ov), "--sd", "none"])
    try:
        for card in (True, False):
            formulas_copy_pass(browser, base if card else base2, card, errors)
        formulas_copy_phone(browser, base, errors)
    finally:
        proc.terminate()
        shutil.rmtree(ov, ignore_errors=True)


def formulas_newer_panel_checks(browser, errors: list[str]) -> None:
    """A page older than the panel (a tab left open across an update, an old pack): the panel
    plays a newer compiled format (`psi_abi`) and counts the card's Formulas unprepared; the page
    writes nothing (its files would be ones the player can't play) and says to reload."""
    ov = Path(tempfile.mkdtemp(prefix="web-smoke-newer-"))
    (ov / "formulas").mkdir()
    (ov / "formulas" / "kept-new.psi").write_text('name "Kept new"\ngray(x)\n')
    psb_file = ov / "formulas" / "kept-new.psb"
    psb_file.write_bytes(b"PSB\x05\x00\x08Kept new" + bytes(40))
    before = psb_file.read_bytes()
    proc, b2 = start_mock(["--root", str(CARD), "--overlay", str(ov), "--psi-abi", "99"])
    try:
        st = get_json(b2 + "/api/status")
        # (Every Formula on the card: the overlay's, and any the card has of its own, as CI's does.)
        cf = st.get("card_formulas") or {}
        check(st.get("psi_abi") == 99 and cf.get("unprepared", 0) >= 1 and cf.get("unprepared") == cf.get("sources"),
              f"newer panel: the mock plays format 99 and counts the Formulas unprepared ({cf})")
        page = new_page(browser, "laptop", errors)
        page.goto(b2 + "/#now")
        page.wait_for_function("[...document.querySelectorAll('#toasts .toast')].some(t => t.textContent.startsWith('This page is a different version from the panel'))", timeout=20000)
        page.wait_for_timeout(1500)
        check(psb_file.read_bytes() == before and sorted(p.name for p in (ov / "formulas").iterdir()) == ["kept-new.psb", "kept-new.psi"],
              "newer panel: the older page writes no compiled file, and says to reload")
        page.close()
    finally:
        proc.terminate()
        shutil.rmtree(ov, ignore_errors=True)


def formulas_copy_phone(browser, base: str, errors: list[str]) -> None:
    """At 390 px, the preview pinned: the question is a sheet along the bottom, Save as new focused, Cancel
    there; Cancel saves nothing."""
    page = new_page(browser, "phone", errors)
    page.goto(base + "/")
    open_formulas(page)
    page.click("#psi-new")
    page.wait_for_selector("#psi-ed #psi-src", timeout=10000)
    page.fill("#psi-src", 'name "Copy phone"\ngray(x)')
    page.wait_for_timeout(400)
    page.click("#psi-save")
    page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
    page.fill("#psi-name", "Copy phone 9")
    page.dispatch_event("#psi-name", "change")
    page.wait_for_function("document.querySelector('#psi-src').value.startsWith('name \"Copy phone 9\"')", timeout=5000)
    page.click("#psi-save")
    page.wait_for_selector("#psi-choose", timeout=5000)
    st = page.evaluate("""() => { const c = document.querySelector('#psi-choose'), r = c.getBoundingClientRect();
        return [c.classList.contains('sheet'), Math.round(innerHeight - r.bottom) < 2, document.activeElement.id, [...c.querySelectorAll('button')].map(b => b.textContent)]; }""")
    shot(page, "formulas-copy-ask", "phone")
    page.click("#psi-choose-2")
    page.wait_for_timeout(300)
    left = page.evaluate("() => import('./js/fstore.js').then((S) => S.list().filter(f => /^Copy phone/.test(f.name)).map(f => f.name))")
    check(st == [True, True, "psi-choose-0", ["Save as new", "Rename “Copy phone”", "Cancel"]] and left == ["Copy phone"],
          f"copy (phone): the question a sheet at the bottom, Save as new focused, Cancel saves nothing ({st}, {left})")
    page.evaluate("() => import('./js/fstore.js').then(async (S) => { for (const f of S.list().filter(f => /^Copy phone/.test(f.name))) await S.drop(f); })")
    page.context.close()


def formulas_copy_pass(browser, base: str, card: bool, errors: list[str]) -> None:
    if True:
        what = "card" if card else "no card"
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/")
        files = lambda: page.evaluate("""() => import('./js/state.js').then(async ({ app }) => {
            const l = await app.src.list('/formulas').catch(() => []), o = {};
            for (const r of l) if (/\\.psi$/.test(r.name)) o[r.name] = await app.src.readText('/formulas/' + r.name);
            return o; })""") if card else page.evaluate("""() => Object.fromEntries(JSON.parse(localStorage.getItem('odmd.psi.mine') || '[]').map(r => [String(r.id), r.src]))""")
        mine = lambda: page.eval_on_selector_all("#psi-mine .psi-tile", "els => els.map(e => e.dataset.name)")
        open_formulas(page)
        before = files()
        page.click("#psi-new")
        page.wait_for_selector("#psi-ed #psi-src", timeout=10000)
        page.fill("#psi-src", 'name "Copy dusk"\ngray(x)')
        page.wait_for_timeout(400)
        page.click("#psi-save")
        page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
        orig = {k: v for k, v in files().items() if k not in before}
        check(len(orig) == 1 and list(orig.values())[0] == 'name "Copy dusk"\ngray(x)', f"copy ({what}): saved once ({list(orig)})")
        ok = list(orig)[0]
        # Its name changed and Save: asked, Save as new focused; Escape saves nothing.
        page.fill("#psi-name", "Copy dawn")
        page.dispatch_event("#psi-name", "change")
        # (The name goes into its `name` line just after the change: the text read after that.)
        page.wait_for_function("document.querySelector('#psi-src').value.startsWith('name \"Copy dawn\"')", timeout=5000)
        page.fill("#psi-src", page.input_value("#psi-src").replace("gray(x)", "gray(y)"))
        page.wait_for_timeout(400)
        page.click("#psi-save")
        page.wait_for_selector("#psi-choose", timeout=5000)
        q = (page.get_attribute("#psi-choose", "role"), page.get_attribute("#psi-choose", "aria-label"), page.evaluate("document.activeElement.textContent"),
             page.eval_on_selector_all("#psi-choose button", "els => els.map(e => e.textContent)"))
        check(q == ("alertdialog", "Save as a new Formula, or rename “Copy dusk”?", "Save as new", ["Save as new", "Rename “Copy dusk”", "Cancel"])
              and page.get_attribute("#psi-choose", "aria-modal") == "true" and page.inner_text("#psi-ed .tick") == "",
              f"copy ({what}): a changed name asks, Save as new focused ({q})")
        if card:
            shot(page, "formulas-copy-ask", "laptop")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        check(files()[ok] == 'name "Copy dusk"\ngray(x)' and page.locator("#psi-choose").count() == 0, f"copy ({what}): Escape saves nothing")
        # Save as new: the original as it was, byte for byte (and its compiled file); a new one; the editor on it.
        psb = (lambda: page.evaluate("""(f) => import('./js/state.js').then(({ app }) => app.src.readBytes('/formulas/' + f.replace(/\\.psi$/, '.psb')).then((b) => Array.from(b)))""", ok)) if card else (lambda: None)
        psb0 = psb()
        page.click("#psi-save")
        page.wait_for_selector("#psi-choose", timeout=5000)
        page.click("#psi-choose-0")
        page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
        page.wait_for_timeout(300)
        now = files()
        new = {k: v for k, v in now.items() if k not in before and k != ok}
        hk = page.evaluate("import('./js/util.js').then(m => m.store.get('psi.draft'))")
        vers = page.evaluate("(k) => JSON.parse(localStorage.getItem('odmd.psi.v.m' + k) || '[]').length", hk.get("id"))
        check(now[ok] == 'name "Copy dusk"\ngray(x)' and psb() == psb0 and list(new.values()) == ['name "Copy dawn"\ngray(y)'] and str(hk.get("id")).endswith(list(new)[0]) and vers == 1,
              f"copy ({what}): Save as new leaves the original byte for byte, makes {list(new)}, the editor on it, one version of its own ({vers})")
        nk = list(new)[0]
        # Rename (the copy): the same one, its versions keeping the old text.
        page.fill("#psi-name", "Copy noon")
        page.dispatch_event("#psi-name", "change")
        page.wait_for_timeout(300)
        page.click("#psi-save")
        page.wait_for_selector("#psi-choose", timeout=5000)
        page.click("#psi-choose-1")
        page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
        page.wait_for_timeout(300)
        now = files()
        olds = page.evaluate("(k) => JSON.parse(localStorage.getItem('odmd.psi.v.m' + k) || '[]').map(v => v.src)", hk.get("id"))
        check(now[nk] == 'name "Copy noon"\ngray(y)' and len(now) == len(before) + 2 and any("Copy dawn" in (v or "") for v in olds),
              f"copy ({what}): Rename keeps it the same one, renamed; Earlier versions has the text before ({len(olds)} versions)")
        # Only the code changed: Save just saves.
        page.fill("#psi-src", page.input_value("#psi-src").replace("gray(y)", "gray(x*y)"))
        page.wait_for_timeout(300)
        page.click("#psi-save")
        page.wait_for_timeout(600)
        check(page.locator("#psi-choose").count() == 0 and files()[nk].endswith("gray(x*y)"), f"copy ({what}): only the code changed, Save just saves")
        # A name another of yours has: a numbered one offered.
        page.fill("#psi-name", "Copy dusk")
        page.dispatch_event("#psi-name", "change")
        page.wait_for_timeout(300)
        page.click("#psi-save")
        page.wait_for_selector("#psi-choose", timeout=5000)
        page.click("#psi-choose-1")  # Rename (the copy: what it was opened as kept first in its versions)
        page.wait_for_selector("#psi-choose >> text=Another of your Formulas", timeout=5000)
        q2 = page.eval_on_selector_all("#psi-choose button", "els => els.map(e => e.textContent)")
        if card:
            shot(page, "formulas-copy-taken", "laptop")
        page.click("#psi-choose-0")
        page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
        page.wait_for_timeout(300)
        now = files()
        check(q2 == ["Save it as “Copy dusk 2”", "Cancel"] and now[ok] == 'name "Copy dusk"\ngray(x)' and now[nk].startswith('name "Copy dusk 2"'),
              f"copy ({what}): a name another has is offered numbered ({q2}), the other untouched")
        # Save a copy, tapped twice: "<name> 3", once; the editor on it.
        page.dblclick("#psi-ed-copy")
        page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
        page.wait_for_timeout(300)
        now2 = files()
        made = [v for k, v in now2.items() if k not in now]
        check(len(made) == 1 and made[0].startswith('name "Copy dusk 3"') and page.input_value("#psi-name") == "Copy dusk 3",
              f"copy ({what}): Save a copy makes “Copy dusk 3”, the editor on it ({[m[:22] for m in made]})")
        if card:
            # The compiled file's write failing: no half-made Formula, the name as it was, said; again, the same name.
            fails = []
            def once(route):
                if route.request.method == "PUT" and not fails:
                    fails.append(1)
                    route.fulfill(status=500, body="card error", headers={"content-type": "text/plain"})
                else:
                    route.fallback()
            page.route("**/api/files/formulas/*.psb*", once)
            expected.append("/api/files/formulas/")
            n0, f0 = page.input_value("#psi-name"), files()
            page.click("#psi-ed-copy")
            page.wait_for_selector("#psi-ed .tick.bad", timeout=5000)
            bad = (page.inner_text("#psi-ed .tick"), page.input_value("#psi-name"), sorted(files()) == sorted(f0))
            page.unroute("**/api/files/formulas/*.psb*", once)
            expected.remove("/api/files/formulas/")
            page.click("#psi-ed-copy")
            page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
            page.wait_for_timeout(300)
            again = [v for k, v in files().items() if k not in f0]
            check(fails and bad[0].startswith("Couldn’t save") and bad[1] == n0 and bad[2] and len(again) == 1 and again[0].startswith('name "Copy dusk 4"'),
                  f"copy (card): a failed save leaves no half, the name as it was ({bad}); again, “Copy dusk 4” ({[a[:20] for a in again]})")
            # A list from before another writer's new one: never written over.
            got = page.evaluate("""() => Promise.all([import('./js/state.js'), import('./js/fstore.js')]).then(async ([{ app }, S]) => {
                await app.src.writeFile('/formulas/copy-zed.psi', 'name "Other zed"\\ngray(x)');
                const r = await S.put({ name: 'Copy zed', src: 'name "Copy zed"\\ngray(y)' });
                const o = await app.src.readText('/formulas/copy-zed.psi');
                await app.src.deleteFile('/formulas/copy-zed.psi');
                await S.drop(r);
                return [r.file, o]; })""")
            check(got == ["/formulas/copy-zed-2.psi", 'name "Other zed"\ngray(x)'], f"copy (card): a new one never replaces one the page hadn't seen ({got})")
        # Duplicate in Details.
        page.click("#psi-back")
        page.wait_for_selector("#psi-mine .psi-tile", timeout=5000)
        page.click("#psi-mine .psi-tile[data-name='Copy dusk']")
        page.wait_for_selector("#psi-dup:visible", timeout=5000)
        if card:
            shot(page, "formulas-duplicate", "laptop")
        n0 = files()
        page.click("#psi-dup")
        page.wait_for_timeout(800)
        dup = [v for k, v in files().items() if k not in n0]
        dn = "Copy dusk 5" if card else "Copy dusk 4"
        check(dup == [f'name "{dn}"\ngray(x)'] and dn in mine() and files()[ok] == 'name "Copy dusk"\ngray(x)'
              and page.inner_text("#psi-d-title") == dn, f"copy ({what}): Duplicate makes “{dn}” beside it ({dup}, {mine()})")
        page.click("#psi-ex .psi-tile >> nth=0")
        page.wait_for_timeout(300)
        check(page.inner_text("#psi-edit") == "Remix" and page.is_hidden("#psi-dup"), f"copy ({what}): a bundled one has Remix, no Duplicate")
        if card:
            # A new one never lands on a name already on the card: FAT's any-case match, and a gallery add's
            # compiled half with no source.
            got = page.evaluate("""() => Promise.all([import('./js/state.js'), import('./js/fstore.js')]).then(async ([{ app }, S]) => {
                await app.src.writeFile('/formulas/Copy-Eve.PSI', 'name "Other eve"\\ngray(x)');
                await app.src.writeFile('/formulas/copy-ann.psb', new Blob([new Uint8Array(4)]));
                await S.load();
                const a = await S.put({ name: 'Copy eve', src: 'name "Copy eve"\\ngray(x)' }), b = await S.put({ name: 'Copy ann', src: 'name "Copy ann"\\ngray(x)' });
                await app.src.deleteFile('/formulas/copy-ann.psb');
                await app.src.deleteFile('/formulas/Copy-Eve.PSI');
                for (const f of S.list().filter(f => /^(Copy eve|Copy ann)$/.test(f.name))) await S.drop(f);
                await S.load();
                return [a.file, b.file]; })""")
            check(got == ["/formulas/copy-eve-2.psi", "/formulas/copy-ann-2.psi"], f"copy (card): a new one takes the next free name on the card ({got})")
        if card:
            # One this browser never saved (put on the card elsewhere), changed and saved: what it was opened as is
            # in its Earlier versions, so it can be had back.
            page.evaluate("() => import('./js/state.js').then(({ app }) => app.src.writeFile('/formulas/copy-old.psi', 'name \"Copy old\"\\ngray(0.5)'))")
            page.reload()
            open_formulas(page)
            page.click("#psi-mine .psi-tile[data-name='Copy old']")
            page.click("#psi-edit")
            page.wait_for_selector("#psi-ed #psi-src", timeout=10000)
            page.wait_for_timeout(400)
            page.fill("#psi-src", 'name "Copy old"\ngray(0.7)')
            page.wait_for_timeout(400)
            page.click("#psi-save")
            page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
            page.wait_for_timeout(300)
            vs = page.evaluate("() => JSON.parse(localStorage.getItem('odmd.psi.v.m/formulas/copy-old.psi') || '[]').map(v => v.src)")
            check('name "Copy old"\ngray(0.5)' in vs and 'name "Copy old"\ngray(0.7)' in vs, f"copy (card): a save over one never saved here keeps what it was opened as ({vs})")
            page.evaluate("() => import('./js/fstore.js').then(async (S) => { for (const f of S.list().filter(f => f.name == 'Copy old')) await S.drop(f); })")
            page.click("#psi-back")
            page.wait_for_selector("#psi-mine .psi-tile", timeout=5000)
            # From the site with a name one of yours has, another text: numbered, never two of one name.
            opener = new_page(browser, "laptop", errors)
            opener.goto(base + "/version.txt")
            other = remix_open(opener, base, errors, 'name "Copy dusk"\nloop 4\ngray(1 - x)', "Copy dusk")
            nm = other.input_value("#psi-name")
            check(re.fullmatch(r"Copy dusk \d+", nm) is not None and other.input_value("#psi-src").startswith(f'name "{nm}"')
                  and files()[ok] == 'name "Copy dusk"\ngray(x)', f"copy (card): one from the site with a name one of yours has is numbered ({nm!r})")
            opener.context.close()
        # Tidy: the copies go.
        page.evaluate("""() => import('./js/fstore.js').then(async (S) => { for (const f of S.list().filter(f => /^Copy (dusk|dawn|noon)/.test(f.name))) await S.drop(f); })""")
        page.context.close()


def clear_toasts(page: Page) -> None:
    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")


def formulas_panel_checks(browser, base: str, errors: list[str]) -> None:
    """Show on panel: a formula plays on the (mock) panel as `@formula:~sent`,
    its compiled bytes the body of POST /api/play/formula (never a path:
    Endless road V2, 22 KB of text, shows and follows its edits); slider
    changes follow it there, ~200 ms apart and one at a time, as live edits
    (the same ordinal); once the playlist moves on a change stops following
    (409, no toast); a short heap (503 + Retry-After) is asked again; an
    older firmware (415, 404), a formula it refuses (400) and no answer each
    say so."""
    page = new_page(browser, "laptop", errors)
    expected.append("/api/play")  # the 409, 415, 400 and the refused request below
    plays: list[tuple[float, dict]] = []
    page.on("request", lambda r: plays.append((time.time(), sent_play(r))) if "/api/play/formula" in r.url else None)
    page.goto(base + "/#formulas")
    open_formulas(page)
    page.click("#psi-ex .psi-tile >> nth=0")
    name = page.inner_text("#psi-d-title")
    check(page.inner_text("#psi-show") == "Show on panel", "formulas panel: Show on panel in Details")
    # The path is the device's own (`fx_psi::path_of`): the compiled Formula.
    src = 'name "Ü"\nv = x % 2 + 1 // c\ngray(v)'
    enc = page.evaluate("(s) => import('./js/psishow.js').then(m => m.fpath({src: s, a: 0.5}))", src)
    psb = enc[len("@formula?psb="):-len("&a=0.5")] if enc.startswith("@formula?psb=") and enc.endswith("&a=0.5") else ""
    raw = base64.urlsafe_b64decode(psb + "=" * (-len(psb) % 4)) if psb else b""
    check(raw[:4] == b"PSB\x05" and raw[6:6 + raw[5]].decode() == "Ü", f"formulas panel: the formula's path as the device reads it ({enc[:60]})")
    clear_toasts(page)
    page.click("#psi-show")
    t = last_toast(page, "ok")
    st = get_json(base + "/api/status")["now_playing"]
    check(t == f"On the panel: {name}" and st["path"].startswith(SENT) and st["title"] == name
          and page.inner_text("#psi-show") == "On the panel ✓" and plays[-1][1]["live"] is False and plays[-1][1]["size"] > 6,
          f"formulas panel: {name} on the panel ('{t}', {st['path'][:40]}…, {st['title']})")
    shot(page, "formulas-panel-on", "laptop")
    # In the editor: a slider dragged for ~0.6 s follows it, throttled.
    formula_editor(page, "-- a: level\nloop 4\ngray(a * x + saw(t / 4) * 0.1)")
    page.click("#psi-ed-show")
    page.wait_for_function("document.querySelector('#psi-ed-show').textContent == 'On the panel ✓'", timeout=5000)
    ordinal = get_json(base + "/api/status")["now_playing"]["ordinal"]
    n0, t0 = len(plays), time.time()
    page.evaluate("""async () => { const r = document.querySelector('#psi-ed-sl-a');
        for (let k = 1; k <= 60; k++) { r.value = k / 60; r.dispatchEvent(new Event('input')); await new Promise(f => setTimeout(f, 10)); } }""")
    page.wait_for_timeout(800)
    sent = plays[n0:]
    gaps = [b[0] - a[0] for a, b in zip(sent, sent[1:])]
    st = get_json(base + "/api/status")["now_playing"]
    check(2 <= len(sent) <= 6 and all(p.get("live") is True for _, p in sent) and min(gaps, default=1) > 0.15
          and sent[-1][1].get("a") == "1" and st["ordinal"] == ordinal and st["path"] == SENT + "?a=1",
          f"formulas panel: 60 slider moves in {time.time() - t0:.1f} s -> {len(sent)} live edits, gaps {[round(g, 2) for g in gaps]}, the last a=1 on the panel (ordinal {st['ordinal']})")
    # The playlist moves on (a Formula picked by hand is kept until
    # something else plays: Skip): a change stops following, quietly.
    check(st.get("kept_s") == 0, f"formulas panel: the shown Formula is kept until changed (kept_s {st.get('kept_s')!r})")
    post_json(base + "/api/skip", {})
    deadline = time.time() + 10
    while time.time() < deadline and get_json(base + "/api/status")["now_playing"]["path"].startswith("@formula"):
        time.sleep(0.3)
    clear_toasts(page)
    n0 = len(plays)
    page.eval_on_selector("#psi-ed-sl-a", "r => { r.value = 0.5; r.dispatchEvent(new Event('input')); }")
    page.wait_for_function("document.querySelector('#psi-ed-show').textContent == 'Show on panel'", timeout=5000)
    bad = page.eval_on_selector_all("#toasts .toast.bad", "els => els.length")
    check(len(plays) == n0 + 1 and plays[-1][1]["live"] is True and bad == 0
          and not get_json(base + "/api/status")["now_playing"]["path"].startswith("@formula"),
          "formulas panel: after the playlist moved on, a change does not bring it back (409, no error shown)")
    # Moved on to another Formula: Previous puts back one that no play put
    # there (a new start); a live edit is a 409 there too, nothing changed.
    post_json(base + "/api/play", {"path": "@formula:starfield"})
    post_json(base + "/api/play", {"path": card_gifs()[0]})
    post_json(base + "/api/skip?back=1", {})
    back = get_json(base + "/api/status")["now_playing"]
    code, _ = post_code(base + "/api/play", {"path": "@formula:old-photo", "live": True})
    st = get_json(base + "/api/status")["now_playing"]
    check(back["path"] == "@formula:starfield" and code == 409 and (st["path"], st["ordinal"]) == (back["path"], back["ordinal"]),
          f"formulas panel: a live edit of a Formula Previous put back is a 409 ({back['path']}, {code}, {st['path']})")
    # A long one: Endless road V2's 22 KB of text, on the panel and followed.
    v2 = (REPO / "opendmd-web/experiments/road-v2/road-v2.psi").read_text()
    check(len(v2.encode()) >= 22_000, f"formulas panel: road-v2.psi is {len(v2.encode())} B")
    page.fill("#psi-src", v2)
    page.wait_for_timeout(1000)
    clear_toasts(page)
    # Hold it on the panel for the next two checks: a loaded machine can take
    # longer than the mock's 4 s dwell to fill 22 KB, and the playlist would
    # move on under the edit (a new ordinal, a 409).
    n0 = len(plays)
    page.click("#psi-ed-show")
    t = last_toast(page, "ok")
    st = get_json(base + "/api/status")["now_playing"]
    big = plays[n0:]
    check(t == "On the panel: Endless road V2" and st["path"] == SENT and st["title"] == "Endless road V2"
          and len(big) == 1 and big[0][1]["size"] > 6144,
          f"formulas panel: a 22 KB Formula shows on the panel ('{t}', {st['path']}, {big[0][1] if big else None})")
    ordinal = st["ordinal"]
    page.fill("#psi-src", v2.replace('name "Endless road V2"', 'name "Endless road V2b"'))
    deadline = time.time() + 30
    while time.time() < deadline and (len(plays) <= n0 + 1 or get_json(base + "/api/status")["now_playing"].get("title") != "Endless road V2b"):
        page.wait_for_timeout(100)  # (not time.sleep: Playwright delivers the `plays` events only while it is called)
    st = get_json(base + "/api/status")["now_playing"]
    check(len(plays) > n0 + 1 and plays[-1][1]["live"] is True and st["ordinal"] == ordinal and st["title"] == "Endless road V2b"
          and not page.eval_on_selector_all("#toasts .toast.bad", "els => els.length"),
          f"formulas panel: its edit follows it there, live (ordinal {st['ordinal']} vs {ordinal}, {st['title']}, {len(plays) - n0} plays, live {plays[-1][1].get('live')})")
    recent = get_json(base + "/api/status?recent=1").get("recent") or []
    check(not any(str(x).startswith(SENT) for x in recent), "formulas panel: a Formula shown from the editor stays out of Recently played")
    # A short heap on the panel: asked again after Retry-After, then shown.
    tries = []
    def short(route, _req):
        tries.append(time.time())
        if len(tries) == 1:
            route.fulfill(status=503, body=json.dumps({"error": "the display is short of memory right now; retry shortly"}),
                          headers={"content-type": "application/json", "retry-after": "1"})
        else:
            route.continue_()
    page.route("**/api/play/formula*", short)
    clear_toasts(page)
    page.click("#psi-ed-show")
    t = last_toast(page, "ok")
    page.unroute("**/api/play/formula*")
    check(t.startswith("On the panel: ") and len(tries) == 2 and tries[1] - tries[0] > 0.9
          and not page.eval_on_selector_all("#toasts .toast.bad", "els => els.length"),
          f"formulas panel: a short heap (503 + Retry-After: 1) is asked again a second later, then shown ('{t}', {len(tries)} tries)")
    # What goes wrong, said plainly.
    for status, body, want in ((415, "@formula: not a playable file", "Update OpenDMD to show formulas on the panel"),
                               (404, "Not Found", "Update OpenDMD to show formulas on the panel"),
                               (400, "unknown name `q`", "The panel can’t show"),
                               (0, "", "Couldn’t reach the display")):
        def answer(route, _req, status=status, body=body):
            if not status:
                route.abort()
            else:
                route.fulfill(status=status, body=json.dumps({"error": body}), headers={"content-type": "application/json"})
        page.route("**/api/play/formula*", answer)
        clear_toasts(page)
        page.click("#psi-ed-show")
        t = last_toast(page, "bad")
        page.unroute("**/api/play/formula*")
        check(t.startswith(want) and page.inner_text("#psi-ed-show") == "Show on panel", f"formulas panel: a {status or 'failed request'} says '{t}'")
    shot(page, "formulas-panel", "laptop")
    page.context.close()
    expected.remove("/api/play")


def in_step(page) -> dict[int, tuple[int, float]]:
    """The editor's preview held on each of the forge GIF's frames (its strip's buttons): for frame k,
    (the GIF frame its hearth, left of where the Formula's firelight reaches, matches best; how much greener
    than the GIF the anvil's hot iron is, where the Formula's cue flares)."""
    from PIL import Image, ImageSequence
    im = Image.open(REPO / "art/Blacksmith_Forge.gif")
    frames, prev = [], None
    for f in ImageSequence.Iterator(im):
        frames.append(f.convert("RGB").load())
    grid = """() => { const c = document.querySelector('#psi-ed-panel'), x = c.getContext('2d'), d = x.getImageData(0, 0, c.width, c.height).data, s = c.width / 128, o = [];
        for (let y = 0; y < 32; y++) for (let i = 0; i < 128; i++) { const p = (Math.floor((y + 0.5) * s) * c.width + Math.floor((i + 0.5) * s)) * 4; o.push(d[p], d[p + 1], d[p + 2]); } return o; }"""
    out = {}
    sigs = {tuple(frames[j][x, y] for y in range(4, 30) for x in range(4, 26)) for j in range(len(frames))}
    assert len(sigs) > 1, "the hearth never changes: no frame to tell apart"
    for k in range(len(frames)):
        page.evaluate(f"document.querySelector('.psi-frames button[data-k=\"{k}\"]').click()")
        page.wait_for_timeout(250)
        g = page.evaluate(grid)
        px = lambda x, y: g[(y * 128 + x) * 3:(y * 128 + x) * 3 + 3]  # noqa: E731
        region = [(x, y) for y in range(4, 30) for x in range(4, 26)]
        top = max(1, max(sum(px(x, y)) for x, y in region))
        def sad(j):
            fr = frames[j]
            tf = max(1, max(sum(fr[x, y]) for x, y in region))
            return sum(abs(a * 765 / top - b * 765 / tf) for x, y in region for a, b in zip(px(x, y), fr[x, y]))
        best = min(range(len(frames)), key=sad)
        # (The hearth's fire repeats sooner than the GIF: a frame whose hearth is the same pixels is the same here.)
        if all(frames[best][x, y] == frames[k][x, y] for x, y in region):
            best = k
        iron = [(x, y) for y in range(17, 21) for x in range(56, 62)]
        flare = sum(px(x, y)[1] - frames[k][x, y][1] for x, y in iron) / len(iron)
        out[k] = (best, flare)
    return out


def editor_page_gif_checks(browser, base: str, errors: list[str]) -> None:
    """The site's Formula page's editor (`editorPage`, js/formulas.js) given
    a GIF (`f.gif` {name, bytes}: the Studio's Add a Formula, a gallery GIF
    with its Formula): its own Formula drawn over that GIF in step, as the
    Library's Edit its Formula draws it (gif mode, its frames, "Its own
    Formula, in step with" the GIF); the same Formula with no GIF over black.
    Nothing is written to the card. The OpenDMD Blacksmith Forge, art/."""
    import base64
    gif = base64.b64encode((REPO / "art/Blacksmith_Forge.gif").read_bytes()).decode()
    src = (REPO / "art/Blacksmith_Forge.psi").read_text()
    writes: list[str] = []
    seen, vis = {}, {}
    for with_gif in (True, False):
        page = new_page(browser, "laptop", errors)
        page.on("request", lambda r: writes.append(r.method + " " + r.url) if r.method in ("PUT", "POST", "DELETE") and "/api/" in r.url else None)
        # (The site's own files beside it: its examples' list and the cost bars, the site repo's.)
        page.route("**/demo/formulas.json", lambda r: r.fulfill(status=200, body="[]", headers={"content-type": "application/json"}))
        page.route("**/js/fcost.js", lambda r: r.fulfill(status=200, body="export const cost = () => ({ seen() {} });", headers={"content-type": "text/javascript"}))
        page.goto(base + "/version.txt")
        page.evaluate("""async ([gif, src, on]) => { document.body.innerHTML = '<link rel="stylesheet" href="app.css"><link rel="stylesheet" href="formulas.css"><div id="ed"></div>';
            await (await import('./js/web.js')).init();  // (as the site's /f/ does first)
            const b = Uint8Array.from(atob(gif), (c) => c.charCodeAt(0)), m = await import('./js/formulas.js');
            window.pg = await m.editorPage(document.getElementById('ed'), { name: '', src, ...(on && { gif: { name: 'Blacksmith_Forge.gif', bytes: b } }) },
              { acts: [], note: 'The page’s own note', key: 'test-gif', keepLoop: on, changed() {} }); }""", [gif, src, with_gif])
        page.wait_for_function("+(document.querySelector('#psi-ed-panel')?.dataset.frames || 0) > 20", timeout=30000)
        # Its distinct pictures over about three of the GIF's loops (16 frames of 80 ms).
        n = page.evaluate("""async () => { const c = document.querySelector('#psi-ed-panel'), x = c.getContext('2d'), m = new Set(); let lit = 0;
            for (let k = 0; k < 90; k++) { const d = x.getImageData(0, 0, c.width, c.height).data; let h = 0, l = 0;
              for (let i = 0; i < d.length; i += 4) { h = (Math.imul(h, 31) + d[i] * 65536 + d[i + 1] * 256 + d[i + 2]) | 0; if (d[i] + d[i + 1] + d[i + 2] > 150) l++; }
              m.add(h); lit = Math.max(lit, l); await new Promise((r) => setTimeout(r, 45)); }
            return [m.size, lit]; }""")
        shown = page.evaluate("""() => Object.fromEntries(['psi-ed-pnote', 'psi-ed-under-pick', 'psi-ed-under-clear', 'psi-ed-gloop-set'].map((id) => {
            const e = document.getElementById(id); return [id, !!e && getComputedStyle(e).display !== 'none' && !e.closest('[hidden]') && e.getClientRects().length > 0]; }))""")
        picks = page.evaluate("document.getElementById('psi-ed-under-pick')?.textContent")
        if with_gif:
            held = in_step(page)
        vis[with_gif] = (shown, picks)
        seen[with_gif] = (n, page.evaluate("!!document.querySelector('#ed .gifmode, #ed.gifmode, .psied .gifmode') || !!document.querySelector('.gifmode')"),
                          page.evaluate("(document.querySelector('#psi-ed-under-say')?.textContent || '').trim()"))
        page.context.close()
    (on_n, on_lit), on_mode, on_say = seen[True]
    (off_n, off_lit), off_mode, off_say = seen[False]
    check(on_mode and on_say.startswith("Its own Formula, in step with") and "Blacksmith Forge" in on_say and on_lit > 4 * max(off_lit, 1) and on_n > 20,
          f"editor page: given a GIF, its own Formula is drawn over it in step (gif mode {on_mode}, {on_say!r}, {on_n} pictures, {on_lit} bright px against {off_lit} over black)")
    check(not off_mode and not off_say.startswith("Its own"), f"editor page: with no GIF, none: over black as before (gif mode {off_mode}, {off_say!r})")
    check(not writes, f"editor page: nothing written to the panel ({writes[:3]})")
    (on_shown, _), (off_shown, off_pick) = vis[True], vis[False]
    check(on_shown["psi-ed-pnote"] and not on_shown["psi-ed-under-pick"] and not on_shown["psi-ed-under-clear"] and not on_shown["psi-ed-gloop-set"],
          f"editor page, given a GIF: the page's own note shown; no Pick a GIF… and no ✕ (its GIF stays); no loop hint where the page keeps its loop ({on_shown})")
    # In step: held on frame k (its strip), the GIF's frame k is under it, and the Formula's cue (`cue strike = 0, 4`: the
    # hot iron's flare, +0.6 green at the anvil, fading over 1/6 s: two 80 ms frames) is lit on frames 0 and 4 and the one after each, never else.
    under_ok = [k for k, (j, _) in held.items() if j == k]
    flare = {k: round(f, 1) for k, (_, f) in held.items()}
    lit = sorted(k for k, f in flare.items() if f > 20)
    check(len(under_ok) == len(held) and lit == [0, 1, 4, 5] and max(f for k, f in flare.items() if k not in lit) < 10,
          f"editor page, given a GIF: in step: held on each frame, that GIF frame is under it ({len(under_ok)} of {len(held)}), and its cue's flare lit on frames {lit} (green over the GIF {flare})")
    check(off_shown["psi-ed-pnote"] and off_shown["psi-ed-under-pick"] and off_pick == "Pick a GIF from this computer…",
          f"editor page, no GIF: the note shown; Pick a GIF says it is from this computer (no card here) ({off_shown}, {off_pick!r})")


def formulas_over_checks(browser, base: str, errors: list[str]) -> None:
    """Formulas over a GIF: an example that draws over one plays over black
    (never a stock picture), the line beside it saying part of it is see-through; then
    over a GIF picked from the playlist (decoded by pkg-art), named, and
    changes with it; ✕ puts it back over black; Show over the panel's GIF sends
    `"over":true` and takes it off again; Set as the panel's look (it
    declares `look`) sets the config, Settings › Panel lists it and None
    clears it; Save as GIF over the GIF."""
    page = new_page(browser, "laptop", errors)
    plays: list[dict] = []
    page.on("request", lambda r: plays.append(sent_play(r) if "/api/play/formula" in r.url else json.loads(r.post_data))
            if "/api/play" in r.url else None)
    page.goto(base + "/#formulas")
    open_formulas(page)
    page.click("#psi-ex .psi-tile[data-name='Old photo']")
    page.wait_for_function("+document.querySelector('#psi-panel').dataset.frames > 3", timeout=20000)
    page.wait_for_timeout(300)
    black = lambda: page.evaluate("""() => { const c = document.querySelector('#psi-panel'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i+1] + d[i+2] > 150) n++; return n; }""")
    say = page.inner_text("#psi-under-say")
    dim = black()
    check(page.is_visible("#psi-under") and say == "Part of this Formula is see-through. On the panel a GIF shows through; pick one to see it here."
          and page.is_hidden("#psi-under-clear") and dim < 50 and page.is_visible("#psi-goes")
          and page.inner_text("#psi-show") == "Show over the panel’s GIF" and page.inner_text("#psi-look") == "Set as the panel’s look"
          and page.is_visible("#psi-ex .psi-tile[data-name='Old photo'] .psi-badge"),
          f"formulas over: drawn over black ({dim} bright px), said: {say!r}; Show over the panel’s GIF, Set as the panel’s look (it declares `look`) ({page.inner_text('#psi-show')!r})")
    shot(page, "formulas-over-black", "laptop")
    s0 = canvas_sum(page, "#psi-panel")
    page.click("#psi-under-pick")
    page.wait_for_selector("#psi-glist .mi", timeout=10000)
    first = page.inner_text("#psi-glist .mi >> nth=0")
    page.click("#psi-glist .mi >> nth=0")
    page.wait_for_function(f"document.querySelector('#psi-under-name')?.textContent == {json.dumps(first)}", timeout=30000)
    page.wait_for_timeout(500)
    s1 = canvas_sum(page, "#psi-panel")
    page.wait_for_timeout(700)
    s2 = canvas_sum(page, "#psi-panel")
    check(s1 != s0 and page.inner_text("#psi-under-say") == f"Drawn over {first}" and page.is_visible("#psi-under-clear")
          and page.is_hidden("#psi-goes") and page.locator("#psi-ex .psi-tile[data-over] .psi-goes").count() == 0,
          f"formulas over: a GIF from the playlist ('{first}') is under it now, and named ({s0} -> {s1}, then {s2}; {page.inner_text('#psi-under-say')!r})")
    shot(page, "formulas-over-gif", "laptop")
    # ✕: over black again, then the same GIF back for what follows.
    page.click("#psi-under-clear")
    page.wait_for_timeout(500)
    check(page.inner_text("#psi-under-say").startswith("Part of this Formula is see-through") and black() < 50,
          f"formulas over: ✕ puts it back over black ({black()} bright px)")
    page.click("#psi-under-pick")
    page.wait_for_selector("#psi-glist .mi", timeout=10000)
    page.click("#psi-glist .mi >> nth=0")
    page.wait_for_function(f"document.querySelector('#psi-under-name')?.textContent == {json.dumps(first)}", timeout=30000)
    # On the panel: over its GIF, then off again. (Over the GIF until the
    # playlist moves on, as on the firmware: the mock's 4 s dwell ending
    # between the play and the status read took it off, `formula_look`
    # None. The file is held while this is checked; the ordinal says so.)
    dwell = get_json(base + "/mock/dwell")["s"]
    get_json(base + "/mock/dwell?s=600")
    try:
        ord0 = get_json(base + "/api/status")["now_playing"]["ordinal"]
        clear_toasts(page)
        page.click("#psi-show")
        t = last_toast(page, "ok")
        st = get_json(base + "/api/status")
        fl = st["formula_look"]
        check(t == "Over the panel’s GIF: Old photo" and plays[-1].get("over") is True and plays[-1].get("size", 0) > 6
              and (fl or {}).get("source") == "over_gif" and page.inner_text("#psi-show") == "Over the panel’s GIF ✓",
              f"formulas over: shown over the panel's GIF ('{t}', {fl}; ordinal {ord0} -> {st['now_playing']['ordinal']})")
        clear_toasts(page)
        page.click("#psi-show")
        t = last_toast(page, "ok")
        check(t == "Taken off the panel" and plays[-1] == {"path": "", "live": False, "over": True}
              and get_json(base + "/api/status")["formula_look"] is None and page.inner_text("#psi-show") == "Show over the panel’s GIF",
              f"formulas over: pressed again, it comes off ('{t}', {plays[-1]})")
    finally:
        get_json(base + f"/mock/dwell?s={dwell}")
    # Kept as the look (its own `look` line: over, 100 %); Settings › Panel
    # lists it; None clears it. A Formula without the line has no button.
    clear_toasts(page)
    page.click("#psi-look")
    t = last_toast(page, "ok")
    c = get_json(base + "/api/config")
    fl = get_json(base + "/api/status")["formula_look"]
    # A bundled Formula: named, as the player has it built in.
    same = "@formula:old-photo"
    page.click("#psi-ex .psi-tile[data-name='Matrix']")
    plain = page.is_visible("#psi-look")
    check(c["look_formula"] == same and not plain
          and (fl or {}).get("source") == "setting" and t.startswith("“Old photo” is the panel’s look now"),
          f"formulas over: Set as the panel’s look ('{t}', {fl}; Matrix has the button: {plain})")
    goto_view(page, "settings")
    page.evaluate("location.replace('#settings/look')")
    page.wait_for_function("document.querySelector('#st-look-formula').selectedOptions[0]?.textContent == 'Old photo'", timeout=10000)
    opts = page.eval_on_selector_all("#st-look-formula option", "els => els.map(e => e.textContent)")
    page.select_option("#st-look-formula", "")
    page.wait_for_selector("#st-tab-look .tick.ok", timeout=10000)
    c = get_json(base + "/api/config")
    check(c["look_formula"] == "" and "Scanlines" in opts and opts[0] == "None",
          f"formulas over: Settings › Panel lists the looks ({len(opts)}) and None turns it off")
    # Save as GIF with no GIF picked: asked first, never a black GIF without a word; Pick a GIF… carries on
    # into Add GIFs over it, titled with both.
    goto_view(page, "formulas")
    page.click("#psi-ex .psi-tile[data-name='Old photo']")
    if page.is_visible("#psi-under-clear"):
        page.click("#psi-under-clear")
    page.click("#psi-gif")
    page.wait_for_selector("#psi-ask", timeout=5000)
    q = page.get_attribute("#psi-ask", "aria-label")
    check(q == "This Formula goes over a GIF. Pick one to save it with." and page.locator("#dl .dl-item").count() == 0,
          f"formulas over: Save as GIF with no GIF picked asks first ({q!r})")
    page.click("#psi-ask .mi >> text=Pick a GIF…")
    page.wait_for_selector("#psi-glist .mi", timeout=10000)
    page.click("#psi-glist .mi >> nth=0")
    page.wait_for_selector("#dl .dl-item", timeout=30000)
    page.wait_for_function("document.querySelector('#dl .dl-item')?.dataset.name", timeout=10000)
    name = page.get_attribute("#dl .dl-item", "data-name")
    check(name.startswith("FX_Old_photo_over_"), f"formulas over: Save as GIF over the GIF ({name})")
    shot(page, "formulas-over", "laptop")
    page.click("#dl-cancel")
    page.context.close()


def looks_checks(browser, base: str, errors: list[str]) -> None:
    """A Formula as the panel's look (formula-apps F2): Settings › Panel
    lists only Formulas that declare `look`, with no blend or amount of its
    own, and saves the Formula's path; one saved elsewhere is listed by its
    `name` line with how its `look` line goes on, and Change… opens its
    settings; a refusal puts the picker back; the old fields are gone from
    the config. The editor's Settings sheet writes name, about, controls
    and the look as lines of the text (the header follows), refuses Over
    100 % of a covering Formula in a sentence, and Set as the panel's look
    sends the path; links and paths leave out values at their defaults."""
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#settings/look")
    page.wait_for_function("[...document.querySelectorAll('#st-look-formula option')].some(o => o.textContent == 'Scanlines')", timeout=20000)
    opts = page.eval_on_selector_all("#st-look-formula option", "els => els.map(e => [e.textContent, e.disabled, e.parentElement.label || ''])")
    names = [o[0] for o in opts]
    looks = {"Scanlines", "Old TV", "Vignette", "Old photo", "Glitter"}
    check(names[0] == "None" and set(names[1:]) == looks and all(o[2] == "Bundled Formulas" and not o[1] for o in opts[1:])
          and page.locator("#st-look-blend, #st-look-amt").count() == 0,
          f"looks: Settings › Panel lists the bundled Formulas that declare `look`, no blend or amount ({names})")
    page.select_option("#st-look-formula", label="Vignette")
    page.wait_for_selector("#st-tab-look .tick.ok", timeout=10000)
    c = get_json(base + "/api/config")
    want = "@formula:vignette"
    why = page.inner_text("#st-look-why")
    check(c["look_formula"] == want and why.startswith("Over at 100%") and page.is_visible("#st-look-change")
          and not {"look_formula_name", "look_blend", "look_amount"} & set(c),
          f"looks: Vignette saved by its name ('{why}'; {c['look_formula']!r})")
    shot(page, "looks-settings", "laptop")
    # A refusal by the player: the picker goes back to what it has.
    def refuse(route):
        if route.request.method == "PUT":
            route.fulfill(status=400, body=json.dumps({"error": "look_formula: refused for the test"}), headers={"content-type": "application/json"})
        else:
            route.continue_()
    page.route("**/api/config", refuse)
    expected.append("/api/config")  # the refusal's 400, on purpose
    page.select_option("#st-look-formula", label="Scanlines")
    page.wait_for_function("document.querySelector('#st-look-formula').selectedOptions[0]?.textContent == 'Vignette'", timeout=10000)
    tick = page.inner_text("#st-tab-look .tick")
    page.unroute("**/api/config", refuse)
    page.wait_for_timeout(300)
    expected.remove("/api/config")
    check("refused for the test" in tick, f"looks: a refusal puts the picker back (Vignette, '{tick}')")
    # A look saved elsewhere: listed by its own name, said how it goes on.
    gone_src = 'name "Gone"\nlook add 25\nloop 4\nhsv(x + t/4, 1, 1)'
    gone = page.evaluate("s => import('./js/psishow.js').then(m => m.fpath({ src: s }))", gone_src)
    put_json(base + "/api/config", {"look_formula": gone, "look_blend": "screen", "look_formula_name": "Stale"})
    c = get_json(base + "/api/config")
    page.reload()
    page.wait_for_function("document.querySelector('#st-look-formula')?.selectedOptions[0]?.textContent == 'Gone'", timeout=20000)
    why = page.inner_text("#st-look-why")
    check(c["look_formula"] == gone and "look_blend" not in c and why == "Set elsewhere: open it where it was made to change it"
          and page.is_hidden("#st-look-change"),
          f"looks: a look saved elsewhere is listed by its name ('{why}'; old fields ignored: {sorted(set(c) & {'look_blend', 'look_formula_name'})})")
    # The sheet over Matrix (a remix): every change a line of the text.
    open_formulas(page)
    page.click("#psi-ex .psi-tile[data-name='Matrix']")
    page.click("#psi-settings")
    if page.locator("#psi-ask").count():
        page.click("#psi-ask button:has-text('Replace it')")
    page.wait_for_selector("#psi-set #psi-set-name", timeout=10000)
    src0 = page.input_value("#psi-src")
    page.fill("#psi-set-name", "Matrix glow")
    page.fill("#psi-set-about", "Matrix, screened over the GIF")
    page.check("#psi-set-look")
    page.wait_for_timeout(300)
    mix = (page.input_value("#psi-set-lk-blend"), page.input_value("#psi-set-lk-amt"))
    page.select_option("#psi-set-lk-blend", "add")
    page.eval_on_selector("#psi-set-lk-amt", "r => { r.value = 50; r.dispatchEvent(new Event('input')); r.dispatchEvent(new Event('change')); }")
    page.click("#psi-set-add")
    page.fill("#psi-set-c0-label", "Glow")
    page.dispatch_event("#psi-set-c0-label", "change")
    page.wait_for_timeout(300)
    src = page.input_value("#psi-src")
    head = src.split("\n")[:4]
    check(src0.startswith('name "Matrix remix"\nabout "Green code') and head == ['name "Matrix glow"', 'about "Matrix, screened over the GIF"', 'control k1 0..1 = 0.5 "Glow"', "look add 50"]
          and mix == ("screen", "40") and page.input_value("#psi-name") == "Matrix glow" and page.is_visible("#psi-set-c0 .psi-sl"),
          f"looks: the sheet writes the lines ({head}; the look started at {mix})")
    shot(page, "formula-settings", "laptop")
    # A choice, then gone again.
    page.select_option("#psi-set-c0-kind", "c")
    page.wait_for_timeout(300)
    l1 = page.input_value("#psi-src").split("\n")[2]
    page.click("#psi-set-c0-del")
    page.wait_for_timeout(300)
    gone_ctl = "control" not in page.input_value("#psi-src")
    check(l1 == 'control k1 = on, off "Glow"' and gone_ctl and page.locator("#psi-set-c0").count() == 0,
          f"looks: a control made a choice ({l1!r}), then removed ({gone_ctl})")
    # Over 100 % of a Formula that covers the GIF: said, not offered.
    page.select_option("#psi-set-lk-blend", "over")
    page.eval_on_selector("#psi-set-lk-amt", "r => { r.value = 100; r.dispatchEvent(new Event('input')); r.dispatchEvent(new Event('change')); }")
    page.wait_for_timeout(300)
    why = page.inner_text("#psi-set-lk-why")
    off = page.is_disabled("#psi-set-use")
    line = [l for l in page.input_value("#psi-src").split("\n") if l.startswith("look")]
    check("covers the GIF entirely" in why and off and line == ["look"], f"looks: Over 100% of Matrix is refused in a sentence ('{why}', {line})")
    page.select_option("#psi-set-lk-blend", "screen")
    page.eval_on_selector("#psi-set-lk-amt", "r => { r.value = 40; r.dispatchEvent(new Event('input')); r.dispatchEvent(new Event('change')); }")
    page.wait_for_timeout(300)
    clear_toasts(page)
    page.click("#psi-set-use")
    t = last_toast(page, "ok")
    c5 = get_json(base + "/api/config")
    st = get_json(base + "/api/status")
    saved = get_text(base + "/formulas/matrix-glow.psi") if c5["look_formula"] == "/formulas/matrix-glow.psi" else ""
    check(c5["look_formula"] == "/formulas/matrix-glow.psi" and saved.startswith('name "Matrix glow"\nabout "Matrix, screened over the GIF"\n') and "\nlook screen 40\n" in saved
          and t.startswith("“Matrix glow” is the panel’s look now") and (st.get("formula_look") or {}).get("source") == "setting",
          f"looks: Set as the panel’s look saves it on the panel and names its file ('{t}'; {c5['look_formula']!r})")
    compiled = urllib.request.urlopen(base + "/formulas/matrix-glow.psb", timeout=30).read() if saved else b""
    check(compiled[:4] == b"PSB\x05", "looks: the saved Formula's compiled file is beside it")
    # Off: the line goes.
    page.click("#psi-set-btn")
    page.wait_for_selector("#psi-set #psi-set-look", timeout=10000)
    page.uncheck("#psi-set-look")
    page.wait_for_timeout(300)
    check(not any(l.startswith("look") for l in page.input_value("#psi-src").split("\n")) and page.is_hidden("#psi-ed-look"),
          "looks: the switch off takes the look line out")
    page.keyboard.press("Escape")
    # Values at their declared defaults stay out of links and paths.
    page.fill("#psi-src", "control k 0..1 = 0.5\ngray(k*x)")
    page.wait_for_timeout(400)
    f0 = page.evaluate("""() => import('./js/psikit.js').then((k) => { const c = { controls: [{ slot: 'a', default: 0.5 }] };
        return [k.path({ src: 'gray(a)', a: 0.5 }, c), k.path({ src: 'gray(a)', a: 0.25 }, c), k.vals({ src: 'gray(a)', a: 0.5 }, c), k.vals({ src: 'gray(a)', a: 0.75 }, c)]; })""")
    check(f0[0].startswith("@formula?psb=") and "&" not in f0[0] and f0[1] == f0[0] + "&a=0.25" and f0[2:] == ["", "&a=0.75"],
          f"looks: a value at its default stays out of paths and the site's hand-over ({f0})")
    # The look's Formula deleted: the look goes with it (formula_look::file_changed).
    put_json(base + "/api/config", {"look_formula": "/formulas/matrix-glow.psi"})
    urllib.request.urlopen(urllib.request.Request(base + "/api/files/formulas/matrix-glow.psi", method="DELETE"), timeout=30)
    c6 = get_json(base + "/api/config")
    check(c6["look_formula"] == "", f"looks: deleting the look's Formula clears the look ({c6['look_formula']!r})")
    put_json(base + "/api/config", {"look_formula": ""})
    page.context.close()


def startup_checks(browser, base: str, overlay: Path, errors: list[str]) -> None:
    """Use at start-up (the Formulas view): a bundled Formula named by its
    name, one of yours by its file (Settings lists it under Your Formulas);
    deleting that one warns that the panel will show OpenDMD when it starts,
    and clears boot_formula (formula_look::file_changed)."""
    d = overlay / "formulas"
    d.mkdir(parents=True, exist_ok=True)
    (d / "boot-rings.psi").write_text('name "Boot rings"\nloop 4\ngray(saw(x + t/4))')
    page = new_page(browser, "laptop", errors)
    try:
        page.goto(base + "/#formulas")
        open_formulas(page)
        page.click("#psi-ex .psi-tile[data-name='Starfield']")
        page.wait_for_function("document.querySelector('#psi-side.open #psi-d-title')?.textContent == 'Starfield'", timeout=20000)
        clear_toasts(page)
        page.click("#psi-boot")
        t = last_toast(page, "ok")
        c = get_json(base + "/api/config")
        check(c["boot_formula"] == "@formula:starfield" and t.startswith("“Starfield” plays when the panel starts now"),
              f"start-up: Use at start-up names a bundled Formula ('{t}'; {c['boot_formula']!r})")
        page.wait_for_selector("#psi-mine .psi-tile[data-name='Boot rings']", timeout=20000)
        page.click("#psi-mine .psi-tile[data-name='Boot rings']")
        page.wait_for_function("document.querySelector('#psi-side.open #psi-d-title')?.textContent == 'Boot rings'", timeout=20000)
        clear_toasts(page)
        page.click("#psi-boot")
        t = last_toast(page, "ok")
        c = get_json(base + "/api/config")
        check(c["boot_formula"] == "/formulas/boot-rings.psi" and get_json(base + "/api/status").get("boot_formula") == {"played": True},
              f"start-up: Use at start-up names one of yours by its file ('{t}'; {c['boot_formula']!r})")
        goto_view(page, "settings/look")
        page.wait_for_function("document.querySelector('#st-boot-formula')?.selectedOptions[0]?.textContent == 'Boot rings'", timeout=20000)
        grp = page.eval_on_selector("#st-boot-formula", "s => s.selectedOptions[0].parentElement.label")
        check(grp == "Your Formulas", f"start-up: Settings shows it under Your Formulas ({grp!r})")
        goto_view(page, "formulas")
        page.wait_for_selector("#psi-mine .psi-tile[data-name='Boot rings']", timeout=20000)
        page.click("#psi-mine .psi-tile[data-name='Boot rings']")
        page.wait_for_function("document.querySelector('#psi-side.open #psi-d-title')?.textContent == 'Boot rings'", timeout=20000)
        page.click("#psi-del")
        page.wait_for_selector("#psi-ask", timeout=5000)
        said = page.inner_text("#psi-ask p")
        check("It plays when the panel starts: the panel will show OpenDMD instead." in said and "look" not in said,
              f"start-up: deleting it warns first ('{said}')")
        clear_toasts(page)
        page.click("#psi-ask button.danger")
        t = last_toast(page, "ok")
        c = get_json(base + "/api/config")
        check(c["boot_formula"] == "" and "the panel shows OpenDMD when it starts" in t and not (d / "boot-rings.psi").exists(),
              f"start-up: deleting it clears boot_formula ('{t}'; {c['boot_formula']!r})")
        page.context.close()
    finally:
        put_json(base + "/api/config", {"boot_formula": ""})
        for p in d.glob("boot-rings*"):
            p.unlink()


def psi_frames(page: Page, sel: str) -> int:
    return int(page.get_attribute(sel, "data-frames") or 0)


def painted(page: Page) -> None:
    """Until the page has painted a frame since now: the Formula previews draw
    in a requestAnimationFrame callback (js/formulas.js `loop`), so a change
    made now (a pause, a step, a drag) is on the canvas once two have run."""
    page.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def wait_frames(page: Page, sel: str, n: int, timeout: int = 10000) -> int:
    """Until the preview `sel` has drawn more than `n` frames (data-frames);
    then one more painted frame, so a second draw would be counted too. (None
    in time: the count as it is, for the check to fail on.)"""
    try:
        page.wait_for_function("([s, n]) => +document.querySelector(s).dataset.frames > n", arg=[sel, n], timeout=timeout)
    except PlaywrightTimeoutError:
        return psi_frames(page, sel)
    painted(page)
    return psi_frames(page, sel)


def canvas_light(page: Page, sel: str) -> float:
    """How light a canvas is: its mean of R, G and B, 0..255."""
    return page.evaluate("""(sel) => {
        const c = document.querySelector(sel), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0;
        for (let i = 0; i < d.length; i += 4) n += d[i] + d[i+1] + d[i+2];
        return n / (d.length / 4 * 3);
    }""", sel)


def set_range(page: Page, sel: str, v: int) -> None:
    """A range input moved to `v`, as a drag ends (its input event)."""
    page.eval_on_selector(sel, "(e, v) => { e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); }", v)
    page.wait_for_timeout(300)


def location_checks(browser, base: str, errors: list[str]) -> None:
    """Settings › Schedule › Location: /api/config's `lat`/`lon` (both or
    neither, in range, rounded to 0.01°, never in status), a map app's pair
    saved as it is pasted, typed ones on leaving the box or Enter, anything
    else refused, "Use this browser's location" rounded before it is sent,
    Clear, and the privacy words."""
    c = get_json(base + "/api/config")
    check(c.get("lat", 0) is None and c.get("lon", 0) is None and "lat" not in get_json(base + "/api/status"),
          f"location: /api/config has lat and lon, null until set, and status has neither ({c.get('lat')}, {c.get('lon')})")
    for bad in ({"lat": 51.5}, {"lon": 0}, {"lat": 91, "lon": 0}, {"lat": 10, "lon": -180.5}, {"lat": "51", "lon": 0}, {"lat": 51.5, "lon": None}):
        check(put_status(base, bad) == 400, f"location: {bad} refused (400)")
    page = new_page(browser, "laptop", errors)
    page.context.grant_permissions(["geolocation", "clipboard-read", "clipboard-write"], origin=base)
    page.context.set_geolocation({"latitude": 53.34987, "longitude": -6.26031})
    asked: list[str] = []
    page.on("request", lambda r: r.method == "PUT" and r.url.endswith("/api/config") and asked.append(r.post_data or ""))
    sent = lambda: json.loads(asked[-1]) if asked else None
    page.goto(base + "/")
    goto_view(page, "settings/time")
    page.wait_for_selector("#loc #loc-at", timeout=10000)
    words = page.inner_text("#loc")
    check("Location" in words and "stays on your panel" in words and "isn’t written to the card or shared" in words
          and "Not set" in words and page.locator("#loc-clear:visible").count() == 0,
          f"location: the card says what it is for and that it stays on the panel; nothing set, no Clear ({words[:160]!r})")
    page.fill("#loc-at", "51.5074, -0.1278")
    page.locator("#loc-at").blur()
    wait_config(base, lambda c: c.get("lat") == 51.51 and c.get("lon") == -0.13)
    page.wait_for_function("/51.51°N, 0.13°W/.test(document.querySelector('#loc-now').textContent)", timeout=5000)
    check(sent() == {"lat": 51.51, "lon": -0.13}, f"location: typed, saved rounded to 0.01° ({asked[-1:]})")
    # Google Maps' clipboard, pasted over what is there: saved with no Enter.
    page.evaluate("navigator.clipboard.writeText('51.50329961234567, -0.119543012345678')")
    page.click("#loc-at")
    page.keyboard.press("End")
    page.keyboard.press("ControlOrMeta+V")
    wait_config(base, lambda c: c.get("lat") == 51.5 and c.get("lon") == -0.12)
    page.wait_for_function("document.querySelector('#loc-at').value === '51.5, -0.12'", timeout=5000)
    check(sent() == {"lat": 51.5, "lon": -0.12}, f"location: Google Maps' pair saved as it is pasted ({asked[-1:]})")
    # A phone keyboard's clipboard: an input event with the whole text, no paste event.
    page.fill("#loc-at", "")
    page.focus("#loc-at")
    page.keyboard.insert_text("-33.8688, 151.2093")
    wait_config(base, lambda c: c.get("lat") == -33.87 and c.get("lon") == 151.21)
    page.wait_for_function("document.querySelector('#loc-at').value === '-33.87, 151.21'", timeout=5000)
    check(sent() == {"lat": -33.87, "lon": 151.21}, f"location: put in whole by a keyboard, saved at once ({asked[-1:]})")
    pairs = {"(-33.8688, 151.2093)": [-33.87, 151.21], "33.87° S, 70.5° W": [-33.87, -70.5], "\u221233.87 70.5": [-33.87, 70.5], " 0,0 ": [0, 0], "90, -180": [90, -180],
             "91, 0": None, "0, 181": None, "53.35": None, "53.35, ": None, "1, 2, 3": None, "1e3, 5": None, "Dublin": None, "": None}
    got = page.evaluate("(l) => import('./js/location.js').then((m) => l.map((t) => m.parsePlace(t)))", list(pairs))
    check(got == list(pairs.values()), f"location: the forms read, and those that are no place ({got})")
    page.fill("#loc-at", "Dublin")
    page.press("#loc-at", "Enter")
    page.wait_for_selector("text=a comma, then longitude", timeout=5000)
    check(sent() == {"lat": -33.87, "lon": 151.21}, "location: a place's name is refused, nothing sent")
    # (The request itself, not `asked`: a request event reaches it only
    # while a Playwright call runs, and wait_config makes none.)
    put_config = lambda r: r.method == "PUT" and r.url.endswith("/api/config")
    with page.expect_request(put_config, timeout=10000):
        page.click("#loc-clear")
    wait_config(base, lambda c: c.get("lat") is None and c.get("lon") is None)
    check(sent() == {"lat": None, "lon": None}, f"location: Clear sends both null ({asked[-1:]})")
    # (Headless Chromium's position can take seconds.)
    with page.expect_request(put_config, timeout=30000):
        page.click("#loc-here")
    page.wait_for_function("document.querySelector('#loc-at').value === '53.35, -6.26'", timeout=30000)
    check(sent() == {"lat": 53.35, "lon": -6.26} and page.input_value("#loc-at") == "53.35, -6.26",
          f"location: this browser's location, rounded in the page before it is sent ({asked[-1:]})")
    put_json(base + "/api/config", {"lat": None, "lon": None})
    page.context.close()


def formulas_time_checks(browser, base: str, errors: list[str]) -> None:
    """The editor's preview time: paused it holds the frame, , and . step it
    a frame (20 ms) with the preview focused, the range drags through the
    loop (a loop forever one's first 10 s), Play goes on; Save as GIF still
    takes the whole loop."""
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/")
    formula_editor(page, "loop 2\ngray(frac(t/2))")
    page.wait_for_function("+document.querySelector('#psi-ed-panel').dataset.frames > 5", timeout=10000)
    t = lambda: page.inner_text("#psi-t-now")
    # (The time row changes at once; the canvas at the next animation frame:
    # each step below waits for the frame it draws, never a fixed time.)
    page.click("#psi-pause")
    painted(page)
    f0, a0, t0 = psi_frames(page, "#psi-ed-panel"), canvas_sum(page, "#psi-ed-panel"), t()
    page.wait_for_timeout(500)
    check(psi_frames(page, "#psi-ed-panel") == f0 and canvas_sum(page, "#psi-ed-panel") == a0 and t() == t0
          and page.get_attribute("#psi-pause", "aria-label") == "Play" and page.get_attribute("#psi-t", "max") == "99",
          f"formulas time: paused, the frame holds ({t0}, {f0} frames; 100 frames to drag through)")
    page.focus("#psi-ed-panel")
    page.keyboard.press(".")
    f = wait_frames(page, "#psi-ed-panel", f0)
    s0 = float(t0.split()[2])
    t1 = t()
    check(f == f0 + 1 and abs(float(t1.split()[2]) - (s0 + 0.02) % 2) < 1e-6 and canvas_sum(page, "#psi-ed-panel") != a0,
          f"formulas time: . steps one frame on ({t0} -> {t1}; {f0} -> {f} frames)")
    page.keyboard.press(",")
    page.keyboard.press(",")
    check(abs(float(t().split()[2]) - (s0 - 0.02) % 2) < 1e-6, f"formulas time: , steps back ({t()})")
    set_range(page, "#psi-t", 50)
    painted(page)
    a1, f1 = canvas_sum(page, "#psi-ed-panel"), psi_frames(page, "#psi-ed-panel")
    check(t() == "t = 1.00 s" and page.get_attribute("#psi-pause", "aria-label") == "Play", f"formulas time: dragged to the middle ({t()})")
    # An edit while held keeps the time: the new text drawn at the same moment
    # (once compiled, 150 ms after the typing: the frame it draws).
    page.fill("#psi-src", "loop 2\ngray(frac(t/2) + 0.1)")
    wait_frames(page, "#psi-ed-panel", f1)
    check(t() == "t = 1.00 s" and canvas_sum(page, "#psi-ed-panel") != a1, f"formulas time: an edit while paused draws at the same t ({t()})")
    page.click("#psi-pause")
    f1 = psi_frames(page, "#psi-ed-panel")
    # (Playing, it draws every 20 ms: four frames within 2 s, a slow machine's
    # rAF included; a crawl of a frame or two a second fails.)
    f = wait_frames(page, "#psi-ed-panel", f1 + 3, timeout=2000)
    check(f > f1 + 3 and page.get_attribute("#psi-pause", "aria-label") == "Pause", "formulas time: Play goes on")
    page.fill("#psi-src", "loop forever\ngray(frac(t/3))")
    page.wait_for_timeout(500)
    check(page.get_attribute("#psi-t", "max") == "499", f"formulas time: loop forever drags through its first 10 s ({page.get_attribute('#psi-t', 'max')} frames)")
    # Held, Save as GIF takes the whole loop all the same.
    page.fill("#psi-src", "loop 2\ngray(frac(t/2))")
    page.wait_for_timeout(400)
    page.click("#psi-pause")
    page.click("#psi-ed-gif")
    page.wait_for_selector("#dl .dl-item", timeout=30000)
    f = OUT / "formula-gif-held.gif"
    f.write_bytes(dl_gif(page))
    n = len(gif_frames(f)[0])
    check(n == 100, f"formulas time: paused, Save as GIF still has the loop ({n} frames)")
    page.click("#dl-cancel")
    page.context.close()
    # A phone: the controls are a thumb's size.
    page = new_page(browser, "phone", errors)
    page.goto(base + "/")
    formula_editor(page, "loop 2\ngray(x)")
    sizes = page.eval_on_selector_all(".psi-time button, #psi-t", "els => els.map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })")
    check(len(sizes) == 5 and all(w >= 44 and h >= 44 for w, h in sizes) and page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
          f"formulas time (phone): every control at least 44 px, no sideways scroll ({sizes})")
    page.context.close()
    # A panel whose refresh doesn't divide 1000 (117 Hz: a step of 2 refreshes
    # is 17.09… ms): . and , step exactly one step each, never stick or skip.
    get_json(base + "/mock/refresh?hz=117")
    try:
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/")
        formula_editor(page, "loop 2\ngray(frac(t/2))")
        page.wait_for_function("+document.querySelector('#psi-ed-panel').dataset.frames > 5", timeout=10000)
        page.click("#psi-pause")
        page.wait_for_timeout(150)
        idx = lambda: int(page.input_value("#psi-t"))
        page.focus("#psi-ed-panel")
        i0, seen = idx(), []
        for key in ".", ".", ".", ",", ",":
            page.keyboard.press(key)
            page.wait_for_timeout(120)
            seen.append(idx())
        n = int(page.get_attribute("#psi-t", "max")) + 1
        want = [(i0 + d) % n for d in (1, 2, 3, 2, 1)]
        check(n == 117 and seen == want, f"formulas time at 117 Hz: . and , step one each ({i0} -> {seen}, want {want}; {n} steps)")
        page.context.close()
        # The refresh measured off the scan wins over the driver's figure.
        get_json(base + "/mock/refresh?hz=100&us=8000")
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/")
        formula_editor(page, "smooth\nloop 2\ngray(frac(t/2))")
        page.wait_for_timeout(500)
        cap = page.inner_text("#psi-ed-cap")
        check("Every refresh (about 125 a second on your panel)" in cap, f"formulas: the caption counts the measured refresh, 8,000 us ({cap!r})")
        # A `smooth` one past the 32 ms every refresh allows: opened every 2nd
        # refresh, and started slower still (the governor), said so.
        noises = " + ".join(f"noise(x*{k}, y, t)" for k in range(9))
        page.fill("#psi-src", f"smooth\nloop 2\ngray({noises})")
        page.wait_for_timeout(600)
        cap = page.inner_text("#psi-ed-cap")
        check(cap.startswith("Loops every 2 s · Every 2nd refresh (about 63 a second on your panel): too heavy to draw every refresh, so the panel starts it at every")
              and "faster once it can" in cap, f"formulas: a smooth one too heavy for every refresh, said as the panel plays it ({cap!r})")
        page.context.close()
    finally:
        get_json(base + "/mock/refresh?hz=100")


def formulas_pin_checks(browser, base: str, errors: list[str]) -> None:
    """The preview kept in view (the pin button, #psi-ed.pin): a long Formula
    (Neon city) scrolled to the end of its code, on a laptop and a phone, has
    the preview on screen, under the header (with the sliders, wide); a tap
    on it leaves the caret in the code; typing on a line under it brings the
    line clear of it; pressed off, the code stays where it was and the
    preview scrolls away, kept off over a reload; on again, back in view."""
    src = (REPO / "opendmd-web" / "formulas" / "neon-city.psi").read_text()
    # The code's last line at the window's bottom; the preview's box and the window's.
    to_end = """() => { const t = document.querySelector('#psi-src'), r = t.getBoundingClientRect(); scrollBy(0, r.bottom - innerHeight + 8); }"""
    seen = """() => { const p = document.querySelector('#psi-ed-panel').getBoundingClientRect(), h = document.querySelector('#top').getBoundingClientRect(),
        s = document.querySelector('#psi-ed-sl-a')?.getBoundingClientRect();
        return { top: Math.round(p.top), bottom: Math.round(p.bottom), under: Math.round(h.bottom), vh: innerHeight, sl: s ? s.top >= h.bottom && s.bottom <= innerHeight : null,
                 code: Math.round(document.querySelector('.psi-code').getBoundingClientRect().top), pressed: document.querySelector('#psi-pin').getAttribute('aria-pressed') }; }"""
    for size in ("laptop", "phone"):
        page = new_page(browser, size, errors)
        page.goto(base + "/")
        formula_editor(page, src)
        page.wait_for_timeout(400)
        page.evaluate(to_end)
        page.wait_for_timeout(300)
        on = page.evaluate(seen)
        check(on["pressed"] == "true" and on["top"] >= on["under"] and on["bottom"] <= on["vh"] and on["code"] < 0 and (on["sl"] is not False if size == "laptop" else True),
              f"formulas pin ({size}): on by default, the preview in view at the end of the code ({on})")
        if size == "laptop":
            # At rest, the actions beside the preview, above the code, as unpinned.
            page.evaluate("scrollTo(0, 0)")
            page.wait_for_timeout(200)
            rest = page.evaluate("""() => { const r = (s) => document.querySelector(s).getBoundingClientRect();
                return [Math.round(r('.psi-acts').left - r('.psi-top').right), Math.round(r('.psi-code').top - r('.psi-acts').bottom)]; }""")
            check(rest[0] > 0 and rest[1] > 0, f"formulas pin (laptop): at rest the actions are beside the preview, above the code ({rest})")
            page.evaluate(to_end)
            page.wait_for_timeout(300)
        stuck = page.evaluate("[...document.querySelectorAll('.psi-band,.psi-top')].some(x => x.classList.contains('stuck'))")
        check(stuck, f"formulas pin ({size}): it wears its stuck shadow")
        shot(page, "formulas-pinned-end", size)
        # A tap on the preview while typing: the caret stays in the code.
        page.focus("#psi-src")
        page.evaluate("document.querySelector('#psi-src').setSelectionRange(5, 5)")
        b = page.locator("#psi-ed-panel").bounding_box()
        (page.touchscreen.tap if size == "phone" else page.mouse.click)(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        page.wait_for_timeout(200)
        check(page.evaluate("document.activeElement.id") == "psi-src", f"formulas pin ({size}): a tap on the preview leaves the caret in the code")
        # Typing on a line hidden under the preview: the browser brings it clear (the page's scroll padding).
        page.evaluate("""() => { const t = document.querySelector('#psi-src'), lh = parseFloat(getComputedStyle(t).lineHeight), n = t.value.split('\\n'), line = n.length - 30;
            scrollTo(0, t.getBoundingClientRect().top + scrollY + line * lh - 60); t.focus({ preventScroll: true }); const k = n.slice(0, line).join('\\n').length + 1; t.setSelectionRange(k, k); }""")
        page.wait_for_timeout(200)
        page.keyboard.type(" ")  # (an indent: no error to grow the caption meanwhile)
        page.wait_for_timeout(300)
        c = page.evaluate("""() => { const t = document.querySelector('#psi-src'), lh = parseFloat(getComputedStyle(t).lineHeight), line = t.value.slice(0, t.selectionStart).split('\\n').length - 1;
            return [Math.round(t.getBoundingClientRect().top + 8 + line * lh), Math.round(document.querySelector('.psi-band').getBoundingClientRect().bottom || document.querySelector('.psi-top').getBoundingClientRect().bottom),
                    Math.round(document.querySelector('.psi-top').getBoundingClientRect().bottom)]; }""")
        page.keyboard.press("Backspace")
        page.wait_for_timeout(300)
        check(c[0] >= max(c[1], c[2]) - 1, f"formulas pin ({size}): a line typed on under the preview comes clear of it (caret at {c[0]}, the preview ends at {max(c[1], c[2])})")
        page.evaluate("document.activeElement.blur()")
        page.evaluate(to_end)
        page.wait_for_timeout(300)
        y0 = page.evaluate("document.querySelector('.psi-code').getBoundingClientRect().top")
        page.evaluate("document.querySelector('#psi-pin').click()")
        page.wait_for_timeout(300)
        off = page.evaluate(seen)
        check(off["pressed"] == "false" and off["bottom"] < 0 and abs(off["code"] - y0) <= 1
              and page.evaluate("JSON.parse(localStorage.getItem('odmd.psi.pin'))") is False,
              f"formulas pin ({size}): pressed off, the code stays put ({round(y0)} -> {off['code']}) and the preview scrolls away ({off})")
        shot(page, "formulas-unpinned-end", size)
        page.reload()
        page.wait_for_selector("#psi-ed #psi-src", timeout=20000)
        page.wait_for_timeout(600)
        page.evaluate(to_end)
        page.wait_for_timeout(300)
        again = page.evaluate(seen)
        check(again["pressed"] == "false" and again["bottom"] < 0, f"formulas pin ({size}): still off after a reload ({again})")
        page.evaluate("document.querySelector('#psi-pin').click()")
        page.wait_for_timeout(300)
        back = page.evaluate(seen)
        check(back["pressed"] == "true" and back["top"] >= back["under"] and back["bottom"] <= back["vh"], f"formulas pin ({size}): on again, back in view ({back})")
        page.context.close()
    # A short, narrow window (a phone on its side, a laptop at 200 %): nothing sticks, so the code has the room.
    page = new_page(browser, "laptop", errors)
    page.set_viewport_size({"width": 640, "height": 360})
    page.goto(base + "/")
    formula_editor(page, src)
    page.evaluate(to_end)
    page.wait_for_timeout(300)
    low = page.evaluate("[...document.querySelectorAll('.psi-band,.psi-top,#psi-err')].map(x => getComputedStyle(x).position)")
    check("sticky" not in low and page.get_attribute("#psi-pin", "aria-pressed") == "true", f"formulas pin (640x360): nothing sticks ({low})")
    page.context.close()


def formulas_code_field_checks(browser, base: str, errors: list[str]) -> None:
    """The code is no prose: the editor's text has no spell check,
    autocorrect, capitals, suggestions, translation or Grammarly (on the
    element itself, as iOS reads them), nor do a control's name and values
    in Settings (its label does; so does the Formula's name). Smart
    punctuation typed or pasted into the code is straightened (curly quotes
    to straight, a phone's em dash to --), a comment's text left as it is."""
    page = new_page(browser, "phone", errors)
    page.goto(base + "/")
    formula_editor(page, "gray(x)")
    want = {"spellcheck": "false", "autocorrect": "off", "autocapitalize": "off", "autocomplete": "off", "translate": "no",
            "data-gramm": "false", "data-gramm_editor": "false", "data-enable-grammarly": "false"}
    got = page.evaluate("(ks) => Object.fromEntries(ks.map(k => [k, document.querySelector('#psi-src').getAttribute(k)]))", list(want))
    prose = page.evaluate("[document.querySelector('#psi-name').spellcheck, document.querySelector('#psi-src').spellcheck]")
    check(got == want and prose == [True, False], f"formulas code: the code field asks for no spell check and the like ({got}); the name keeps it ({prose})")
    page.fill("#psi-src", "")
    page.focus("#psi-src")
    page.keyboard.type("name \u201cDusk\u201d\n\u2014 it\u2019s \u201cdusk\u201d\nhsv(0.7, 0.4, y) \u2014 a sky\n")
    page.wait_for_timeout(300)
    src = page.input_value("#psi-src")
    check(src == 'name "Dusk"\n-- it\u2019s \u201cdusk\u201d\nhsv(0.7, 0.4, y) -- a sky\n' and page.get_attribute("#psi-ed", "data-err") is None,
          f"formulas code: smart quotes and dashes typed into the code straightened, a comment's left ({src!r})")
    # As the compiler reads them: a `//` comment left as written, an apostrophe in a name kept.
    page.fill("#psi-src", "")
    page.keyboard.type("// it\u2019s \u2014 fine\nname \u201cit\u2019s\u201d\ngray(x)")
    page.wait_for_timeout(300)
    src = page.input_value("#psi-src")
    check(src == '// it\u2019s \u2014 fine\nname "it\u2019s"\ngray(x)' and page.get_attribute("#psi-ed", "data-err") is None,
          f"formulas code: a // comment left as written, an apostrophe in a name kept ({src!r})")
    # A composition (Firefox's and Android's keyboards send quotes and dashes so): left alone while it runs,
    # straightened when it ends.
    page.fill("#psi-src", "name ")
    page.focus("#psi-src")
    page.evaluate("document.querySelector('#psi-src').setSelectionRange(5, 5)")
    cdp = page.context.new_cdp_session(page)
    cdp.send("Input.imeSetComposition", {"text": "\u201c", "selectionStart": 1, "selectionEnd": 1})
    during = page.input_value("#psi-src")
    cdp.send("Input.insertText", {"text": "\u201c"})
    page.wait_for_timeout(300)
    after = page.input_value("#psi-src")
    caret = page.evaluate("document.querySelector('#psi-src').selectionStart")
    check(during == "name \u201c" and after == 'name "' and caret == 6,
          f"formulas code: a composition's quote untouched while it runs ({during!r}), straightened when it ends ({after!r}, caret {caret})")
    cdp.detach()
    # A comma before a `+`: still compiles, so a hint (not an error) says what it does, and Fix it takes the comma out.
    page.fill("#psi-src", "hsv(0.7, + y*0.4, 0.2, 0.3 + 0.7*y)")
    page.wait_for_timeout(500)
    hint, cls = page.inner_text("#psi-err"), page.get_attribute("#psi-err", "class")
    check(hint == "Line 1: A comma starts a new value. Did you mean 0.7 + y*0.4? Fix it" and "hint" in cls and "bad" not in cls
          and page.get_attribute("#psi-ed", "data-err") is None, f"formulas code: the owner's slip gets a hint ({hint!r}, {cls!r})")
    page.click("#psi-hint-fix")
    page.wait_for_timeout(500)
    check(page.input_value("#psi-src") == "hsv(0.7 + y*0.4, 0.2, 0.3 + 0.7*y)" and page.inner_text("#psi-err") == "",
          f"formulas code: Fix it takes the comma out ({page.input_value('#psi-src')!r})")
    page.fill("#psi-src", "hsv(0.7, + y*0.4, 0.2, 0.3 + 0.7*y")
    page.wait_for_timeout(500)
    check("bad" in page.get_attribute("#psi-err", "class") and "comma starts" not in page.inner_text("#psi-err"),
          f"formulas code: when it doesn't compile, the compiler's error wins ({page.inner_text('#psi-err')!r})")
    page.fill("#psi-src", "control speed = 1 \"Speed\"\ngray(x*speed)")
    page.wait_for_timeout(400)
    page.click("#psi-set-btn")
    page.wait_for_selector("#psi-set-c0-name", timeout=10000)
    sc = page.evaluate("['name', 'lo', 'hi', 'def', 'label'].map(k => document.querySelector('#psi-set-c0-' + k)?.spellcheck)")
    check(sc == [False, False, False, False, True], f"formulas code: Settings' control name and values unchecked, its label checked ({sc})")
    page.keyboard.press("Escape")
    page.context.close()


def formulas_versions_checks(browser, base: str, errors: list[str]) -> None:
    """Earlier versions…: each save keeps one (the last 10 a Formula, in this
    browser), each shows what going back would change, Go back to this is
    one undo; a full storage is survived."""
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/")
    formula_editor(page, "loop 4\ngray(x*0.25)")
    page.fill("#psi-name", "Smoke versions")
    page.click("#psi-save")
    page.wait_for_selector("#psi-ed .tick.ok", timeout=5000)
    s1 = page.input_value("#psi-src")
    page.fill("#psi-src", s1.replace("0.25", "0.75") + "\n-- second")
    page.wait_for_timeout(400)
    page.click("#psi-save")
    page.wait_for_function("document.querySelector('#psi-ed .tick')?.dataset.n >= 2", timeout=10000)
    s3 = s1.replace("gray(x*0.25)", "gray(y)")
    page.fill("#psi-src", s3)
    page.wait_for_timeout(400)
    page.click("#psi-vers-btn")
    page.wait_for_selector("#psi-vers", timeout=10000)
    rows = page.eval_on_selector_all("#psi-vers button.mi", "els => els.map(e => e.textContent)")
    words = page.inner_text("#psi-vers").lower()
    check(len(rows) == 2 and all(r.startswith("Today ") and "Saved" in r for r in rows)
          and not any(w in words for w in ("cache", "copy", "bucket", "history", "version control")),
          f"formulas versions: two saves, two versions ({rows})")
    page.click("#psi-v-1")
    d = page.inner_text("#psi-v-1-d .psi-diff")
    check("+ gray(x*0.25)" in d and "− gray(y)" in d, f"formulas versions: what going back would change ({d!r})")
    shot(page, "formulas-versions", "laptop")
    page.click("#psi-v-1-go")
    page.wait_for_timeout(400)
    back = page.input_value("#psi-src")
    t = last_toast(page, "ok")
    check(t.startswith("Back to the text from Today ") and t.endswith(": undo takes it away again"), f"formulas versions: the toast says so ('{t}')")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(400)
    check(back == s1 and page.input_value("#psi-src") == s3, "formulas versions: Go back to this restores the first save, one undo takes it away")
    # Storage full: kept or not, nothing breaks.
    got = page.evaluate("""async () => { const m = await import('./js/fhist.js'), junk = [];
        try { for (let k = 0; k < 400; k++) { localStorage.setItem('smoke.junk.' + k, 'x'.repeat(1 << 16)); junk.push(k); } } catch { /* full */ }
        let ok = true;
        try { for (let k = 0; k < 12; k++) m.keep('smoke', { src: 'gray(' + k + ')' + ' '.repeat(30000) }, 's'); m.draft('smoke', { src: 'x', base: 'y' }); } catch { ok = false; }
        for (const k of junk) localStorage.removeItem('smoke.junk.' + k);
        m.keep('smoke', { src: 'gray(1)' }, 's');
        return [ok, junk.length, m.list('smoke').length <= 10, m.list('smoke')[0]?.src]; }""")
    check(got[0] and got[2] and got[3] == "gray(1)", f"formulas versions: a full storage throws nothing, 10 at most ({got})")
    # 40 Formulas of 10 big versions: ~1.3 MB in all at most, the newest kept.
    got = page.evaluate("""async () => { const m = await import('./js/fhist.js');
        for (let f = 0; f < 40; f++) for (let k = 0; k < 10; k++) m.keep('big' + f, { src: 'gray(' + k + ')' + ' '.repeat(30000) }, 's');
        const ks = Object.keys(localStorage).filter((k) => /^odmd[.]psi[.](v|fd)[.]/.test(k)), n = ks.reduce((a, k) => a + k.length + localStorage.getItem(k).length, 0);
        const newest = m.list('big39').length;
        for (const k of ks) if (k.includes('.big')) localStorage.removeItem(k);
        return [n, newest]; }""")
    check(got[0] <= 655360 and got[1] == 10, f"formulas versions: kept within ~1.3 MB in all, the newest whole ({got})")
    page.context.close()
    for f in ("smoke-versions.psi", "smoke-versions.psb"):
        try:
            urllib.request.urlopen(urllib.request.Request(f"{base}/api/files/formulas/{f}", method="DELETE"), timeout=30).read()
        except OSError:
            pass


def formulas_inputs_checks(browser, base: str, errors: list[str]) -> None:
    """The editor's built-in inputs (js/fconds.js): nothing for a formula that
    reads none (the module not even loaded); for `daylight` the defaults
    first, then time travel (midnight dark, noon light, Play moves the clock,
    the place said: London without a location, the panel's once set); Start
    a game / Back to the menu as changes whose `since` grows in the page;
    Night on/off; Back to the defaults."""
    page = new_page(browser, "laptop", errors)
    loaded: list[str] = []
    page.on("request", lambda r: "fconds.js" in r.url and loaded.append(r.url))
    page.goto(base + "/#formulas")
    formula_editor(page, "loop 4\ngray(x)")
    check(page.locator("#psi-cond:visible").count() == 0 and not loaded,
          f"formulas inputs: a formula reading no built-in has no such controls, and fconds.js isn't loaded ({loaded})")
    page.fill("#psi-src", "loop 4\ngray(daylight)")
    page.wait_for_selector("#psi-cond:visible", timeout=10000)
    page.wait_for_timeout(300)
    reads, light = page.inner_text("#psi-cond-reads"), canvas_light(page, "#psi-ed-panel")
    check(reads == "It reads daylight" and light > 60 and page.locator("#psi-tt:checked").count() == 0
          and page.locator("#psi-cond-daylight").count() == 1,
          f"formulas inputs: daylight read, at its default (light {light:.0f}), time travel off, a slider for it ({reads!r})")
    page.check("#psi-tt")
    page.wait_for_selector("#psi-tt-box:visible", timeout=5000)
    set_range(page, "#psi-tt-date", 172)
    set_range(page, "#psi-tt-time", 0)
    dark = canvas_light(page, "#psi-ed-panel")
    set_range(page, "#psi-tt-time", 12 * 60)
    noon = canvas_light(page, "#psi-ed-panel")
    where = page.inner_text("#psi-tt-where")
    check(dark < 10 < 60 < noon and page.inner_text("#psi-tt-t") == "12:00" and "51.5°N" in where
          and page.is_disabled("#psi-cond-daylight"),
          f"formulas inputs: time travel at midnight dark ({dark:.0f}), at noon light ({noon:.0f}), at London with no location ({where!r}), the slider follows it")
    page.click("#psi-tt-play")
    t0 = page.inner_text("#psi-tt-t")
    page.wait_for_timeout(1500)
    t1 = page.inner_text("#psi-tt-t")
    check(page.inner_text("#psi-tt-play") == "Pause" and t1 != t0, f"formulas inputs: Play runs the day ({t0} → {t1})")
    page.click("#psi-tt-play")
    # A clock formula follows the moment too.
    page.uncheck("#psi-tt")
    page.wait_for_timeout(300)
    check(canvas_light(page, "#psi-ed-panel") > 60, "formulas inputs: time travel off, the defaults again")
    # since / was: Start a game flashes, then settles; Back to the menu.
    page.fill("#psi-src", "loop 4\ngray(max(0, 1 - since(replay.playing)) * 0.8 + replay.playing * 0.2)")
    page.wait_for_selector("#psi-cond-game", timeout=10000)
    page.wait_for_timeout(300)
    idle = canvas_light(page, "#psi-ed-panel")
    page.click("#psi-cond-game")
    page.wait_for_timeout(120)
    flash = canvas_light(page, "#psi-ed-panel")
    page.wait_for_timeout(1500)
    playing = canvas_light(page, "#psi-ed-panel")
    page.click("#psi-cond-menu")
    page.wait_for_timeout(1500)
    menu = canvas_light(page, "#psi-ed-panel")
    reads = page.inner_text("#psi-cond-reads")
    check(idle < 5 and flash > playing > menu + 5 and menu < 5 and page.locator("#psi-tt:visible").count() == 0
          and "since(replay.playing)" in reads,
          f"formulas inputs: Start a game is a change (flash {flash:.0f}, then playing {playing:.0f}), Back to the menu (menu {menu:.0f}); no time travel for it ({reads!r})")
    page.fill("#psi-src", "loop 4\ngray(night)")
    page.wait_for_selector("#psi-cond-night", timeout=10000)
    page.wait_for_timeout(300)
    off = canvas_light(page, "#psi-ed-panel")
    page.click("#psi-cond-night")
    page.wait_for_timeout(300)
    on_ = canvas_light(page, "#psi-ed-panel")
    label = page.inner_text("#psi-cond-night")
    page.click("#psi-cond-reset")
    page.wait_for_timeout(300)
    back = canvas_light(page, "#psi-ed-panel")
    check(off < 5 and on_ > 60 and label == "Night off" and back < 5,
          f"formulas inputs: Night on ({off:.0f} → {on_:.0f}, now {label!r}), Back to the defaults ({back:.0f})")
    # The panel's location, once set, is where time travel is.
    put_json(base + "/api/config", {"lat": 53.35, "lon": -6.26})
    page.context.close()
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#formulas")
    formula_editor(page, "loop 4\ngray(daylight)")
    page.wait_for_selector("#psi-cond:visible", timeout=10000)
    page.check("#psi-tt")
    where = page.inner_text("#psi-tt-where")
    check(where == "At your panel’s location" and page.locator("#psi-tt-here:visible").count() == 0,
          f"formulas inputs: with a location in Settings, time travel is there ({where!r})")
    put_json(base + "/api/config", {"lat": None, "lon": None})
    page.context.close()


def formulas_combine_checks(browser, base: str, errors: list[str]) -> None:
    """`use <name> as p` puts an example in as `fn p(x, y) { … }` once the
    caret is off its line (the text stands alone), says plainly when there is
    no formula by that name, and the combined formula plays."""
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#formulas")
    formula_editor(page, "loop 8\nuse matrix as p\nlayer { p(1 - x, y) }")
    src = page.input_value("#psi-src")
    check("-- Matrix\nfn p(x, y) {\n" in src and "name \"Matrix\"" not in src and "loop 30" not in src and "use " not in src and page.get_attribute("#psi-ed", "data-err") is None
          and page.get_attribute("#psi-ed", "data-steps") is not None, f"formulas: use … as p puts the example in as a function ({src[:60]!r})")
    page.fill("#psi-src", "\nr")
    page.focus("#psi-src")
    page.keyboard.press("Control+Home")
    page.keyboard.type("use Big clock as r", delay=30)
    page.wait_for_timeout(400)
    typed, said = page.input_value("#psi-src"), page.inner_text("#psi-err")
    typing = typed == "use Big clock as r\nr" and "puts a formula in" in said
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(500)
    moved = "fn r(x, y) {" in page.input_value("#psi-src")
    check(typing and moved, f"formulas: a use line waits while the caret is on it ({typed!r}, {said!r}) and pastes when it moves off ({moved})")
    page.fill("#psi-src", "use No such thing as q\nq")
    page.wait_for_timeout(400)
    err = page.inner_text("#psi-err")
    page.wait_for_timeout(300)
    check(page.get_attribute("#psi-ed", "data-err") == "1" and "no formula called “No such thing”" in err
          and page.locator("#psi-err a.ecode").count() == 0,
          f"formulas: a use line naming nothing says so, with no code (the editor's own message) ({err!r})")
    mine = lambda: page.evaluate("JSON.parse(localStorage.getItem('odmd.psi.mine') || '[]').map(f => f.name)")
    before = mine()
    page.click("#psi-save")
    page.wait_for_timeout(400)
    toast = page.locator("#toasts .toast:has-text('First fix line 1')").count()
    check(toast >= 1 and mine() == before, f"formulas: Save refuses a use line it can't paste ({toast} toast, saved {mine()})")
    # A formula naming itself: never pasted into itself, not saved bare.
    page.fill("#psi-name", "Loopy")
    # The field's change writes its `name` line (a timeout after the
    # change): let it land first, or it lands in the text filled next.
    page.dispatch_event("#psi-name", "change")
    page.wait_for_function("document.querySelector('#psi-src').value.includes('name \"Loopy\"')", timeout=10000)
    page.fill("#psi-src", "use Loopy as p\np")
    page.click("#psi-save")
    page.wait_for_timeout(400)
    err = page.inner_text("#psi-err")
    check("can’t be put inside itself" in err and "Loopy" not in mine() and page.input_value("#psi-src") == "use Loopy as p\np",
          f"formulas: a formula naming itself isn't pasted or saved ({err!r}, {mine()})")
    page.context.close()
    # A cycle in saved text (two formulas naming each other): a formula with
    # a use line of its own is no function, said so, no runaway.
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#formulas")
    page.evaluate("""localStorage.setItem('odmd.psi.mine', JSON.stringify([
        {id: 1, name: 'Ay', src: 'use Bee as q\\nq'}, {id: 2, name: 'Bee', src: 'use Ay as p\\np'}]))""")
    # (Copied onto the panel by the view, once: listed there before the hand-over.)
    page.evaluate("Object.keys(localStorage).filter(k => k.startsWith('odmd.psi.copied.')).forEach(k => localStorage.removeItem(k))")
    page.reload()
    page.wait_for_selector("#psi-mine .psi-tile[data-name='Bee']", timeout=20000)
    app = remix_open(page, base, errors, "use Bee as q\nq", "Ay")
    src, err = app.input_value("#psi-src"), app.inner_text("#psi-err")
    check("fn " not in src and "can’t be put in as a function" in err, f"formulas: a cycle through saved formulas is refused ({src!r}, {err!r})")
    page.context.close()


def formulas_more(browser, base: str, errors: list[str]) -> None:
    """Drafts not saved are kept (Continue editing, an in-page question before
    one is replaced); Formulas sent that try to inject markup or are too long; the
    drawing stops when nothing is shown; a trap in the module restarts it."""
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/#formulas")
    formula_editor(page, "gray(x*0.25)")
    page.fill("#psi-name", "Smoke draft")
    page.wait_for_timeout(400)
    page.click("#psi-back")
    page.wait_for_selector("#psi-cont", timeout=5000)
    cont = page.inner_text("#psi-cont")
    page.click("#psi-ex .psi-tile >> nth=1")
    page.click("#psi-edit")
    page.wait_for_selector("#psi-ask", timeout=5000)
    page.click("#psi-ask button:has-text('Keep editing it')")
    page.wait_for_selector("#psi-ed #psi-src", timeout=5000)
    kept = page.input_value("#psi-src")
    page.click("#psi-back")
    page.wait_for_selector("#psi-cont", timeout=5000)
    page.click("#psi-edit")
    page.click("#psi-ask button:has-text('Replace it')")
    page.wait_for_function("document.querySelector('#psi-name')?.value.endsWith(' remix')", timeout=5000)
    page.click("#psi-back")
    page.wait_for_timeout(500)
    check("Smoke draft" in cont and kept == 'name "Smoke draft"\ngray(x*0.25)' and page.locator("#psi-cont").count() == 0,
          f"formulas: an unsaved draft is offered ('{cont}'), kept on Keep ({kept!r}) and replaced only on Replace")
    # The drawing stops once nothing shows (and starts again).
    page.click("#psi-ex .psi-tile >> nth=0")
    page.wait_for_timeout(300)
    goto_view(page, "settings")
    n0 = psi_frames(page, "#psi-panel")
    page.wait_for_timeout(600)
    n1 = psi_frames(page, "#psi-panel")
    idle = page.evaluate("new Promise(r => { let k = 0; const t = performance.now(); (function f() { if (++k < 30) requestAnimationFrame(f); else r(performance.now() - t); })(); })")
    goto_view(page, "formulas")
    page.wait_for_timeout(600)
    n2 = psi_frames(page, "#psi-panel")
    check(n0 == n1 and n2 > n1, f"formulas: no drawing while away ({n0} -> {n1}), drawing again on return ({n2}; rAF {idle:.0f} ms)")
    # A trap inside the module (forced: the glue's compile throws what a
    # trap throws) restarts it, and the editor carries on.
    page.context.close()
    page = new_page(browser, "laptop", errors)
    trap_patched: list[int] = []

    def trap_glue(route):
        r = route.fetch()
        # The glue as make web ships it: minified (tools/web-minify.py), so
        # the parameter's name is the minifier's; matched either way.
        body, n = re.subn(r"export function compile\((\w+)\)\s*\{",
                          lambda m: m.group(0) + " if (globalThis.__psiTrap) { globalThis.__psiTrap = 0; throw new WebAssembly.RuntimeError('unreachable (smoke)'); }",
                          r.text(), count=1)
        trap_patched.append(n)
        route.fulfill(response=r, body=body)
    page.route("**/pkg-psi/opendmd_psi_web.js*", trap_glue)
    page.goto(base + "/#formulas")
    formula_editor(page, "gray(x*0.5)")
    check(trap_patched and all(trap_patched), f"formulas: the trap is put into pkg-psi's compile() ({trap_patched})")
    page.evaluate("globalThis.__psiTrap = 1")
    page.fill("#psi-src", "gray(x*0.75)")
    page.wait_for_selector("#toasts .toast:has-text('Formulas restarted')", timeout=10000)
    page.wait_for_timeout(500)
    page.fill("#psi-src", "loop 2\ngray(saw(x - t/2))")
    page.wait_for_timeout(600)
    f0 = psi_frames(page, "#psi-ed-panel")
    page.wait_for_timeout(400)
    check(page.get_attribute("#psi-ed", "data-err") is None and psi_frames(page, "#psi-ed-panel") > f0
          and page.get_attribute("#psi-ed", "data-steps") is not None, "formulas: a trap in the module restarts it and the editor carries on")
    page.context.close()
    # Hostile and over-long Formulas sent from the site: shown as text, cut
    # to size, nothing run; a message of the wrong shape ignored.
    page = new_page(browser, "laptop", errors)
    page.goto(base + "/version.txt")
    evil = '<img src=x onerror="window.__pwned=1">'
    app = remix_open(page, base, errors, "-- " + evil + "\ngray(x)", evil, bad_first=True)
    safe = (app.evaluate("window.__pwned") is None and app.locator("#psi-ed img, #psi-gal img").count() == 0
            and "img src=x" in app.input_value("#psi-name") and "-- <img" in app.input_value("#psi-src"))
    app.click("#psi-back")
    app.wait_for_selector("#psi-ex .psi-tile", timeout=5000)
    safe = safe and app.locator("#psi-gal img").count() == 0 and app.evaluate("window.__pwned") is None
    check(safe, "formulas: markup in a sent Formula's name and text stays text (the wrong shape first, ignored)")
    app.close()
    app = remix_open(page, base, errors, "gray(x)\n" + "-" * 33000, "N" * 200)
    src_len, name_len = len(app.input_value("#psi-src")), len(app.input_value("#psi-name"))
    check(src_len == 32768 and name_len == 60, f"formulas: an over-long Formula is cut ({src_len}, {name_len})")
    page.context.close()
    # (Both were saved as they arrived: gone again, for the checks after.)
    for e in get_json(base + "/api/files?dir=%2Fformulas")["entries"]:
        if e["name"].startswith(("img-src", "nnnn")):
            urllib.request.urlopen(urllib.request.Request(base + "/api/files/formulas/" + e["name"], method="DELETE"), timeout=30)


def formulas_phone_pass(browser, base: str, errors: list[str]) -> None:
    """At 360 px: no sideways scroll in the gallery, the Details sheet
    (Escape closes it) or the editor; a tap on a number brings the strip,
    whose + changes it."""
    ctx = browser.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=3, is_mobile=True, has_touch=True,
                              bypass_csp=True)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(f"[360] pageerror: {e}"))
    page.goto(base + "/#formulas")
    open_formulas(page)
    over = [page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")]
    page.tap("#psi-ex .psi-tile >> nth=1")
    page.wait_for_selector("#psi-side.open", timeout=5000)
    over.append(page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"))
    shot(page, "formulas-details", "phone")
    page.keyboard.press("Escape")
    check(page.is_hidden("#psi-side"), "formulas (360): Escape closes the Details sheet")
    page.tap("#psi-new")
    page.wait_for_selector("#psi-ed #psi-src", timeout=10000)
    page.wait_for_timeout(400)
    over.append(page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"))
    check(over == [0, 0, 0], f"formulas (360): no sideways scroll (gallery, details, editor: {over})")
    shot(page, "formulas-editor", "phone")
    page.fill("#psi-src", "gray(x*0.5)")
    page.evaluate("(ta => { ta.focus(); ta.setSelectionRange(9, 9); })(document.querySelector('#psi-src'))")
    page.wait_for_selector("#psi-scrub:not([hidden])", timeout=5000)
    tall = page.evaluate("[...document.querySelectorAll('#psi-scrub > *')].every(e => e.getBoundingClientRect().height >= 44)")
    page.tap("#psi-scrub button[aria-label=More]")
    page.wait_for_timeout(300)
    check(page.input_value("#psi-src") == "gray(x*0.6)" and tall,
          f"formulas (360): the strip (44 px targets: {tall}) and its + ({page.input_value('#psi-src')!r})")
    # Names on touch: a row of chips under the code, not a list at the caret.
    page.fill("#psi-src", "")
    page.focus("#psi-src")
    page.keyboard.type("gray(noi", delay=20)
    page.wait_for_selector("#psi-chips:not([hidden]) button", timeout=5000)
    shot(page, "formulas-chips", "phone")
    page.tap("#psi-chips button >> nth=0")
    page.wait_for_timeout(300)
    check(page.input_value("#psi-src") == "gray(noise()" and page.locator("#psi-ac").count() == 0 and "noise(x, y, z)" in page.inner_text("#psi-chips"),
          f"formulas (360): a chip puts the name in ({page.input_value('#psi-src')!r}), its values shown in the row")
    ctx.close()


def recent_checks(page: Page, base: str) -> None:
    """Recently played and Previous on Now, against the mock's history
    (opendmd_core::history's rules): three GIFs played, Previous twice goes
    two back (no ping-pong) without reordering, a tap on an entry plays it
    and brings it to the front, Replay restarts the file on screen, and
    Previous stops at the oldest (404, the button disabled). Paused on the
    device for the length (preparing off), so its dwell cannot slip a file
    in."""
    def status(recent=True):
        return get_json(base + "/api/status" + ("?recent=1" if recent else ""))

    def back() -> int:
        req = urllib.request.Request(base + "/api/skip?back=1", data=b"", method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30):
                return 200
        except urllib.error.HTTPError as e:
            return e.code

    def path_is(p):
        page.wait_for_function(f"document.querySelector('#now-path').textContent === {json.dumps(p)}", timeout=10000)

    def rows():
        return page.eval_on_selector_all("#now-recent > div", "els => els.map(e => [e.dataset.path, e.classList.contains('cur'), e.querySelector('.grow').textContent])")

    goto_view(page, "now")
    # Preparing off while paused, or the mock's simulated builder would run
    # (and leave an average the auto checks later do not expect).
    auto = get_json(base + "/api/config")["auto_prepare"]
    put_json(base + "/api/config", {"auto_prepare": "off"})
    post_json(base + "/api/pause", {})
    gifs = card_gifs()
    a, b, c = gifs[3], gifs[4], gifs[5]
    for g in (a, b, c):
        post_json(base + "/api/play", {"path": g})
    s = status()
    check("recent" not in status(False) and s["recent"][:3] == [c, b, a] and s["recent_at"] == 0
          and list(s).index("recent") == list(s).index("paused") + 1,
          f"recent: status?recent=1 lists the three plays newest first after `paused`, plain status has none ({s['recent'][:3]})")
    path_is(c)
    page.wait_for_function(f"document.querySelector('#now-recent > div')?.dataset.path === {json.dumps(c)}", timeout=10000)
    r = rows()
    title = page.inner_text("#now-title")
    check(r[0][1] and r[0][2] == title and not any(x[1] for x in r[1:]) and not page.is_hidden("#now-prev")
          and "/" not in "".join(x[2] for x in r),
          f"recent: the list shows titles like the Library ('{r[0][2]}' = '{title}'), the one on screen marked, Previous shown")
    page.click("#now-prev")
    path_is(b)
    page.wait_for_function(f"document.querySelector('#now-recent > div.cur')?.dataset.path === {json.dumps(b)}", timeout=10000)
    page.click("#now-prev")
    path_is(a)
    s = status()
    check(s["recent"][:3] == [c, b, a] and s["recent_at"] == 2 and s["now_playing"]["path"] == a,
          f"recent: Previous twice went two back without reordering (recent_at {s['recent_at']}, {s['now_playing']['path']})")
    page.wait_for_function(f"document.querySelector('#now-recent > div.cur')?.dataset.path === {json.dumps(a)}", timeout=10000)
    page.click(f"#now-recent > div[data-path={json.dumps(c)}]")
    path_is(c)
    s = status()
    check(s["recent"][:3] == [c, a, b] and s["recent_at"] == 0,
          f"recent: a tap plays the entry again, what was on screen just before it next ({s['recent'][:3]})")
    ordinal = s["now_playing"]["ordinal"]
    page.click("#now-again")
    page.wait_for_function(f"document.querySelector('#now-ord').textContent.startsWith('{ordinal + 1} ')", timeout=10000)
    s = status()
    check(s["now_playing"]["path"] == c and s["recent"][:3] == [c, a, b],
          f"recent: Replay restarts {c} (ordinal {ordinal} -> {s['now_playing']['ordinal']}), the list unchanged")
    # The tags under the title and in the list: platforms by name, nothing twice.
    tagl = page.eval_on_selector_all("#now-recent > div > .muted", "els => els.map(e => e.textContent)")
    names = page.evaluate(f"import('./js/state.js').then(({{ app }}) => {json.dumps([c, a, b])}.map(p => app.wasm.consoleName(app.wasm.parsePath(p).platform || '')))")
    squash = lambda t: "".join(ch for ch in t.lower() if ch.isalnum()).removeprefix("by")
    check(all(len({squash(x) for x in t.split(" · ")}) == len(t.split(" · ")) for t in tagl if t)
          and all(not n or t.startswith(n) for t, n in zip(tagl, names)) and page.inner_text("#now-tags") == tagl[0],
          f"recent: tags name the platform ({names}), nothing twice, Now's the same ({tagl})")
    # The keys, with nothing focused: ← is Previous, Space pauses and resumes, → skips.
    page.evaluate("document.activeElement?.blur()")
    page.keyboard.press("ArrowLeft")
    path_is(a)
    p0 = status(False)["paused"]
    page.keyboard.press("Space")
    flipped = wait_until(lambda: status(False)["paused"] != p0, 10)
    page.keyboard.press("Space")
    back_again = wait_until(lambda: status(False)["paused"] == p0, 10)
    # → is a skip: the device's ordinal one on, and Now showing that start.
    # (Not "the path changed": the playlist's next entry can be the one on
    # screen -- on CI's card, a rebuilt shuffle's second entry is gifs[3].)
    o0 = status(False)["now_playing"]["ordinal"]
    page.keyboard.press("ArrowRight")
    skipped = wait_until(lambda: status(False)["now_playing"]["ordinal"] == o0 + 1, 10)
    np = status(False)["now_playing"]
    page.wait_for_function(f"document.querySelector('#now-ord').textContent.startsWith('{np['ordinal']} ')"
                           f" && document.querySelector('#now-path').textContent === {json.dumps(np['path'])}", timeout=10000)
    check(flipped and back_again and skipped,
          f"now: keys ← Previous, Space pause/resume twice, → skip (ordinal {o0} -> {np['ordinal']}, {np['path']})")
    codes = [back() for _ in range(RECENT_MAX + 1)]
    s = status()
    check(codes[-1] == 404 and 200 in codes and s["recent_at"] == len(s["recent"]) - 1,
          f"recent: Previous walks to the oldest of {len(s['recent'])}, then 404 ({codes.count(200)} steps)")
    page.wait_for_function("document.querySelector('#now-prev').disabled", timeout=10000)
    check(True, "recent: Previous disabled at the oldest")
    shot(page, "now-recent", "laptop")
    post_json(base + "/api/pause", {})
    put_json(base + "/api/config", {"auto_prepare": auto})


RECENT_MAX = 16


def now_edit_checks(page: Page, base: str) -> None:
    """Now's Edit, for the file on screen and for each recent entry: a GIF
    has none (making art is the website's; Add GIFs is the Library's), a
    Formula opens in the Formulas editor as it was saved (here an example:
    its name and comments); the clock says it is drawn by the panel, with no
    button."""
    gifs = card_gifs()
    a, b = gifs[6], gifs[7]

    def on_screen(p):
        post_json(base + "/api/play", {"path": p})
        goto_view(page, "now")
        # (A drawn path is not in #now-path: the recent list marks it.)
        page.wait_for_function(f"document.querySelector('#now-recent > div.cur')?.dataset.path === {json.dumps(p)}", timeout=10000)

    on_screen(b)
    on_screen(a)
    rows = page.locator(f"#now-recent > div[data-path={json.dumps(b)}] button[aria-label^='Edit']").count()
    check(page.is_hidden("#now-edit") and page.inner_text("#now-live") == "" and rows == 0 and "Create Art" not in page.inner_text("#view-now"),
          f"now edit: a GIF on screen, or in Recently played, offers no Edit ({rows} on its row)")
    # A Formula: the example it is, in the editor.
    e = next(x for x in bundled() if x["name"] == "Old photo")
    path = page.evaluate("src => import('./js/looks.js').then(l => l.psi()).then(() => import('./js/psishow.js')).then(m => m.fpath({ src }))", e["src"])
    post_json(base + "/api/play", {"path": path})
    goto_view(page, "now")
    page.wait_for_function("document.querySelector('#now-edit')?.textContent === '✎ Edit in Formulas'", timeout=10000)
    check(page.inner_text("#now-edit") == "✎ Edit in Formulas", f"now edit: a Formula offers '{page.inner_text('#now-edit')}'")
    page.click("#now-edit")
    page.wait_for_selector("#view-formulas.on #psi-ed #psi-src", timeout=20000)
    if page.locator("button:has-text('Open it')").count():
        page.click("button:has-text('Open it')")
    page.wait_for_function(f"document.querySelector('#psi-src').value === {json.dumps(e['src'])}", timeout=10000)
    check(page.input_value("#psi-name") == "Old photo" and location_hash(page) == "#formulas/edit",
          "now edit: the Formula opens in the editor as the example it is, comments and all")
    # (A Formula sent from the editor is longer than an entry of Recently
    # played may be: the panel doesn't list it there.)
    # The start-up show: said, not offered.
    on_screen("@boot?len=card")
    page.wait_for_function("document.querySelector('#now-live').textContent !== ''", timeout=10000)
    card_row = page.locator("#now-recent > div[data-path='@boot?len=card'] button[aria-label^='Edit']").count()
    check(page.is_hidden("#now-edit") and page.inner_text("#now-live") == "Startup: drawn by the panel itself, not a GIF" and card_row == 0,
          f"now edit: the start-up show says '{page.inner_text('#now-live')}', no button")
    shot(page, "now-edit", "laptop")
    on_screen(a)


def location_hash(page: Page) -> str:
    return page.evaluate("location.hash")





def now_dim_checks(browser, base: str, errors: list[str]) -> None:
    """Now against the mock: the display out of reach for 3 s on end, or
    with no card (a mount having failed), leaves the mirror dimmed and still
    under its caption, not playing on; back at the first good answer. One
    lost read, or a second's outage, dims nothing; nor does a card still
    mounting. Polling (no stream), then on the stream when it dies."""
    # (Offline, any read fails: a file the preview or a view asks for too.)
    ex = ["/api/events", "/api/status", "/gifs/", "/api/"]
    expected.extend(ex)
    try:
        page = new_page(browser, "laptop", errors)
        page.route("**/api/events", lambda r: r.fulfill(status=404, body="{}", headers={"content-type": "application/json"}))
        page.goto(base + "/#now")
        ready = ("document.querySelector('#now-conn')?.title.startsWith('Live') && !!document.querySelector('#now-panel').preview?.path"
                 " && document.querySelector('#now-cap').textContent === ''")
        page.wait_for_function(ready, timeout=20000)
        dim = lambda: page.evaluate("import('./js/state.js').then(({ app }) => (c => [c.classList.contains('dim'), c.preview.paused, !!app.status.paused])(document.querySelector('#now-panel')))")  # noqa: E731

        def watch(seconds: float) -> list[bool]:
            seen, end = [], time.time() + seconds
            while time.time() < end:
                seen.append(dim()[0])
                page.wait_for_timeout(100)
            return seen
        d0 = dim()
        n = [0]

        def once(r):
            n[0] += 1
            r.abort() if n[0] == 1 else r.continue_()
        page.route(STATUS_RE, once)
        one = watch(2.5)
        page.unroute(STATUS_RE)
        page.route(STATUS_RE, lambda r: r.abort())
        t0 = time.time()
        page.wait_for_function("document.querySelector('#now-conn').title !== 'Live (polling)'", timeout=5000)
        short = watch(max(0.0, 1 - (time.time() - t0)))
        page.unroute(STATUS_RE)
        short += watch(2.5)
        check(d0[0] is False and d0[1] == d0[2] and n[0] >= 2 and not any(one) and not any(short),
              f"now: one lost read ({n[0]} reads) or a 1 s outage leaves the mirror lit (dimmed at any moment: {any(one)}, {any(short)})")
        page.wait_for_function(ready, timeout=10000)
        page.route(STATUS_RE, lambda r: r.abort())
        t0 = time.time()
        early = watch(2.0)
        page.wait_for_function("document.querySelector('#now-panel').classList.contains('dim')", timeout=8000)
        t_dim = time.time() - t0
        page.wait_for_timeout(600)  # (the dimming's transition)
        d1, cap, op = dim(), page.inner_text("#now-cap"), page.eval_on_selector("#now-panel", "c => +getComputedStyle(c).opacity")
        page.unroute(STATUS_RE)
        page.wait_for_function("!document.querySelector('#now-panel').classList.contains('dim')", timeout=8000)
        d2 = dim()
        check(not any(early) and 2.5 <= t_dim <= 6 and d1[:2] == [True, True] and cap == "Panel not reachable" and op < 0.5 and d2[0] is False and d2[1] == d2[2],
              f"now: out of reach 3 s on end, the mirror dims and stops under 'Panel not reachable' (after {t_dim:.1f} s, {d1}, opacity {op}), back at the first answer ({d2})")

        def nocard(sd):
            def f(route):
                r = route.fetch()
                j = r.json()
                route.fulfill(response=r, json={**j, "entries": 0, "index_state": "unavailable", "sd": {**j["sd"], "mounted": False, "readable": False, **sd},
                                                "now_playing": {**j["now_playing"], "path": "", "title": "", "ordinal": 0}})
            return f
        page.route(STATUS_RE, nocard({"attempts": 0, "error": None}))
        page.wait_for_function("document.querySelector('#now-title').textContent === 'Nothing playing'", timeout=8000)
        mounting = dim()
        page.unroute(STATUS_RE)
        page.route(STATUS_RE, nocard({"attempts": 2, "error": "no card"}))
        page.wait_for_function("document.querySelector('#now-title').textContent === 'No card'", timeout=8000)
        d3 = dim()
        page.unroute(STATUS_RE)
        page.wait_for_function("!['No card', 'Nothing playing'].includes(document.querySelector('#now-title').textContent)", timeout=8000)
        d4 = dim()
        check(mounting[0] is False and d3[:2] == [True, True] and d4[0] is False and d4[1] == d4[2],
              f"now: a card still mounting leaves it lit ({mounting}); no card dims and stops it ({d3}); back once it plays ({d4})")
        page.context.close()
        # On the stream: it dies with the network, the reads fail, the mirror dims; back with it.
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/#now")
        page.wait_for_function("document.querySelector('#now-drift')?.dataset.live === 'true'", timeout=20000)
        page.context.set_offline(True)
        t0 = time.time()
        page.wait_for_function("document.querySelector('#now-panel').classList.contains('dim')", timeout=25000)
        t_dim = time.time() - t0
        page.context.set_offline(False)
        page.wait_for_function("!document.querySelector('#now-panel').classList.contains('dim') && document.querySelector('#now-conn').title.startsWith('Live')", timeout=15000)
        check(t_dim >= 2.5, f"now: the stream dead with the network, the mirror dims ({t_dim:.1f} s) and comes back with it")
        page.context.close()
    finally:
        for e in ex:
            expected.remove(e)


# --- Add GIFs: fitting a picture or a GIF to the panel (js/fit.js) -------------

ART = REPO / "opendmd-art-web"
# The site's converter, which the panel's app no longer has (opendmd-pack www.rs SITE_ONLY).
SITE_FILES = ("/js/studio.js", "/js/find.js", "/studio.css", "/find.css")


def fit_fixture() -> Path:
    """The CC0 test picture: the top 768x426 of a_source_windows.png (a 3x
    nearest-neighbour copy of a Kenney "Pixel Platformer" scene; the red and
    green boxes drawn on it start lower down). Plus its raw RGBA."""
    from PIL import Image
    src = REPO / "opendmd-web" / "experiments" / "art" / "process" / "out" / "a_source_windows.png"
    out = OUT / "fit-fixture.png"
    im = Image.open(src).convert("RGB").crop((0, 0, 768, 426))
    im.save(out)
    (OUT / "fit-fixture.rgba").write_bytes(im.convert("RGBA").tobytes())
    return out


def fit_expected(*opts: str) -> tuple[dict, bytes]:
    """The Rust pipeline's frames for the fixture: (its JSON line, raw RGB)."""
    rgb = OUT / "fit-expected.rgb"
    r = subprocess.run(["cargo", "run", "--release", "--quiet", "--example", "render", "--",
                        str(OUT / "fit-fixture.rgba"), "768", "426", str(rgb), *opts],
                       cwd=ART, check=True, capture_output=True, text=True, env={**os.environ, "RUSTUP_TOOLCHAIN": "stable"})
    return json.loads(r.stdout), rgb.read_bytes()


def gif_frames(path: Path) -> tuple[list[bytes], list[int]]:
    from PIL import Image
    im = Image.open(path)
    frames, delays = [], []
    for i in range(im.n_frames):
        im.seek(i)
        frames.append(im.convert("RGB").tobytes())
        delays.append(im.info.get("duration", 0))
    return frames, delays


def anim_fixture(path: Path, n: int, w: int, h: int, delay: int) -> list[tuple[int, int, int]]:
    """An n-frame GIF: each frame a flat colour of its own with a yellow bar
    that moves (Pillow may store only what changed; the art module composites).
    Returns the frames' colours."""
    from PIL import Image, ImageDraw
    cols = [((i * 53) % 200 + 30, (i * 97) % 200 + 30, (i * 31) % 200 + 30) for i in range(n)]
    frames = []
    for i, c in enumerate(cols):
        im = Image.new("RGB", (w, h), c)
        d = ImageDraw.Draw(im)
        x = (i * 7) % max(1, w - 8)
        d.rectangle([x, 0, x + 6, h // 3], fill=(250, 210, 30))
        d.ellipse([w - x - 18, h // 2, w - x - 2, h // 2 + 12], fill=(230, 60, 40))
        frames.append(im.quantize(64) if n > 20 else im.convert("P", palette=Image.Palette.ADAPTIVE, colors=16))
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=delay, loop=0, optimize=False)
    return cols


def fit_data(page: Page) -> dict:
    return page.evaluate("({...(document.querySelector('#fit')?.dataset || {})})")


def fit_ready(page: Page, timeout: int = 60000) -> dict:
    """The fitting sheet up and its preview drawn: its dataset."""
    page.wait_for_function("(d => d && d.dataset.state === 'ready')(document.querySelector('#fit'))", timeout=timeout)
    return fit_data(page)


def fit_tap(page: Page, fx: float, fy: float) -> None:
    """A tap on the picture at (fx, fy), fractions of it: the frame goes there."""
    page.evaluate("""([fx, fy]) => { const v = document.querySelector('#fit-view'), r = v.querySelector('canvas').getBoundingClientRect();
        v.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: r.left + fx * r.width, clientY: r.top + fy * r.height })); }""", [fx, fy])


def dl_add(page: Page, title: str, platform: str, overlay: Path, category: str = "Consoles") -> Path:
    """Add GIFs' details for the one file in it: title, platform; Add. The
    GIF on the card (it and its prepared copy landed)."""
    page.wait_for_selector("#dl .dl-item", timeout=30000)
    page.fill("#dl .dl-title", title)
    page.select_option("#dl .dl-plat", platform)
    try:
        page.wait_for_function("document.querySelector('#dl .dl-item')?.dataset.name && !document.querySelector('#dl-ok').disabled", timeout=10000)
    except PlaywrightTimeoutError:
        check(False, f"add gifs: '{title}' / {platform} names nothing ('{page.inner_text('#dl .dl-err')}')")
        raise
    name = page.get_attribute("#dl .dl-item", "data-name")
    page.click("#dl-ok")
    path = f"/gifs/{category}/{name}"
    got, copy = overlay / path.lstrip("/"), overlay / cache_path(path).lstrip("/")
    t0 = time.time()
    while not (got.exists() and copy.exists()) and time.time() - t0 < 60:
        time.sleep(0.2)
    page.wait_for_function("document.querySelector('#lib-add-progress')?.textContent.startsWith('1 of 1 added')", timeout=60000)
    page.wait_for_timeout(500)  # (the offer to add it to the playlist in play)
    check(got.exists() and copy.exists(), f"add gifs: {path} and its prepared copy landed")
    return got


def dl_gif(page: Page) -> bytes:
    """The GIF in Add GIFs' dialog (its first item's preview), as bytes."""
    b64 = page.evaluate("""async () => { const b = new Uint8Array(await (await fetch(document.querySelector('#dl .dl-item img').src)).arrayBuffer());
        let s = ''; for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode(...b.subarray(i, i + 0x8000)); return btoa(s); }""")
    return base64.b64decode(b64)


def fit_checks(page: Page, base: str, overlay: Path) -> None:
    """Add GIFs' fitting step (js/fit.js), on a laptop:
    - a picture (a CC0 768x426 PNG, a 3x copy): the sheet, no "as it is"
      for a picture, the 3x found, Pixels, the frame over the busiest part
      (the Rust pipeline's auto window); Fit and Pixels ½ restage (the
      pipeline's stages); Auto back to Pixels; a tap moves the frame; Fit
      and next -> the details with a .gif of the picture's name; added: the
      GIF and its prepared copy land (the copy byte-identical to
      opendmd-pack's), its one frame equal to the pipeline's at that window;
    - an animated GIF of another size (12 frames, 256x64): fitted, 12
      frames of 128x32 at the GIF's own delays;
    - a long GIF (300 frames, 128x32): no sheet, added byte for byte;
    - a long GIF of another size (300 frames, 160x40): Add as it is, byte
      for byte, every frame;
    - Cancel leaves a file out; two to fit say "1 of 2", "2 of 2";
    - the site's converter (js/studio.js, js/find.js and their stylesheets)
      never asked for, and not served; the old addresses lead to the Library."""
    from PIL import Image
    fixture = fit_fixture()
    asked: list[str] = []
    log = lambda r: asked.append(urllib.parse.urlsplit(r.url).path)
    page.on("request", log)
    goto_view(page, "library")
    pick_cat(page, "Consoles")
    # A picture: fitted first.
    add_files(page, [fixture])
    d = fit_ready(page)
    exp, _ = fit_expected("motion=still")  # (the pipeline's own fit: Pixels ½ for this one)
    check(d.get("mode") == "fit" and d.get("fit") == exp["fit"] and d.get("stage") == f"{exp['stage'][0]}x{exp['stage'][1]}"
          and [int(d["x"]), int(d["y"])] == exp["window"] and not d.get("animated"),
          f"fit: a picture -> the pipeline's fit {d.get('fit')} (its {exp['fit']}), stage {d.get('stage')} (its {exp['stage']}), the frame at {d.get('x')},{d.get('y')} (its {exp['window']})")
    what, cap = page.inner_text("#fit-what"), page.inner_text("#fit-cap")
    check(what == "fit-fixture.png: 768 × 426" and "enlarged 3×" in cap and not page.is_visible("#fit-mode")
          and page.inner_text("#fit .card > h2") == "Fit it to the panel" and page.inner_text("#fit-next") == "Fit and next",
          f"fit: says what it is ('{what}', '{cap}'), no Add as it is for a picture")
    wait_lit(page, "#fit-panel", "fit: the preview")
    for fit in ("pixels", "fit", "half"):
        page.click(f"#fit-fit [data-v={fit}]")
        e, _ = fit_expected(f"fit={fit}", "motion=still")
        d = fit_data(page)
        check(d.get("fit") == fit and d.get("stage") == f"{e['stage'][0]}x{e['stage'][1]}", f"fit: {fit} -> stage {d.get('stage')} (pipeline {e['stage']})")
    page.click("#fit-auto")
    page.click("#fit-fit [data-v=fit]")
    page.click("#fit-auto")
    check(fit_data(page).get("fit") == exp["fit"], f"fit: Auto -> {fit_data(page).get('fit')}")
    fit_tap(page, 0.5, 0.25)
    d = fit_data(page)
    check([int(d["x"]), int(d["y"])] != exp["window"], f"fit: a tap moves the frame ({d.get('x')},{d.get('y')})")
    exp, rgb = fit_expected(f"fit={d['fit']}", "motion=still", f"x={d['x']}", f"y={d['y']}")
    no_leaks(page, "add gifs (fit)")
    shot(page, "add-fit", "laptop")
    page.click("#fit-next")
    page.wait_for_selector("#dl .dl-item", timeout=30000)
    check(page.locator("#fit").count() == 0 and page.text_content("#dl .dl-item .cap.mono") == "fit-fixture.gif",
          f"fit: Fit and next -> Add GIFs' details for {page.text_content('#dl .dl-item .cap.mono')}")
    shot(page, "add-details", "laptop")
    got = dl_add(page, "Fit Test", "SNES", overlay)
    path = "/gifs/Consoles/" + got.name
    compare_with_pack(overlay, {cache_path(path): got})
    frames, delays = gif_frames(got)
    check(got.name == "SNES_Fit_Test_01.gif" and Image.open(got).size == (128, 32) and len(frames) == 1 and frames[0] == rgb[:128 * 32 * 3],
          f"fit: {got.name}, its frame the Rust pipeline's at {d['x']},{d['y']} ({len(frames)} frames)")
    # An animated GIF of another size: fitted, every frame, its timing.
    fx = OUT / "fit-anim.gif"
    anim_fixture(fx, 12, 256, 64, 60)
    add_files(page, [fx])
    d = fit_ready(page)
    check(d.get("animated") == "1" and d.get("frames") == "12" and d.get("mode") == "fit" and page.is_visible("#fit-mode"),
          f"fit: a 256x64 GIF -> 12 frames, Fit to the panel chosen, Add as it is offered ({d})")
    page.click("#fit-next")
    got = dl_add(page, "Moving Bar", "SNES", overlay)
    frames, delays = gif_frames(got)
    check(Image.open(got).size == (128, 32) and len(frames) == 12 and delays == [60] * 12,
          f"fit: the animation fitted, {len(frames)} frames of {Image.open(got).size} at {sorted(set(delays))} ms")
    # A long GIF, already 128x32: no sheet, on the card as it is.
    lg = OUT / "fit-long.gif"
    anim_fixture(lg, 300, 128, 32, 40)
    add_files(page, [lg])
    page.wait_for_selector("#dl .dl-item", timeout=30000)
    check(page.locator("#fit").count() == 0, "fit: a 128x32 GIF goes straight to its details")
    got = dl_add(page, "Long Test", "SNES", overlay)
    check(got.read_bytes() == lg.read_bytes() and Image.open(got).n_frames == 300, f"fit: a 300-frame GIF added byte for byte ({Image.open(got).n_frames} frames)")
    # A long GIF of another size: Add as it is keeps it all.
    lw = OUT / "fit-long-wide.gif"
    anim_fixture(lw, 300, 160, 40, 40)
    add_files(page, [lw])
    fit_ready(page)
    page.click("#fit-mode [data-v=asis]")
    t = page.inner_text("#fit-asis")
    check(fit_data(page).get("mode") == "asis" and "160 × 40" in t and not page.is_visible("#fit-edit") and page.inner_text("#fit-next") == "Next",
          f"fit: Add as it is ('{t}')")
    shot(page, "add-asis", "laptop")
    page.click("#fit-next")
    got = dl_add(page, "Long Wide", "SNES", overlay)
    check(got.read_bytes() == lw.read_bytes(), f"fit: a 300-frame 160x40 GIF added as it is, byte for byte ({got.name})")
    # Cancel: that file is left out; two to fit are counted.
    add_files(page, [fixture, lg])
    fit_ready(page)
    page.click("#fit-cancel")
    page.wait_for_selector("#dl .dl-item", timeout=30000)
    check(page.locator("#dl .dl-item").count() == 1 and page.text_content("#dl .dl-item .cap.mono") == "fit-long.gif",
          "fit: Cancel leaves the picture out, the other GIF stays")
    page.click("#dl-cancel")
    add_files(page, [fixture, fx])
    fit_ready(page)
    h1 = page.inner_text("#fit .card > h2")
    page.click("#fit-cancel")
    fit_ready(page)
    h2 = page.inner_text("#fit .card > h2")
    page.click("#fit-cancel")
    page.wait_for_timeout(500)
    check(h1.endswith("· 1 of 2") and h2.endswith("· 2 of 2") and page.locator("#dl, #fit").count() == 0,
          f"fit: two to fit, one at a time ('{h1}', '{h2}'), both cancelled: nothing to add")
    # The site's converter: never asked for, not served; Create Art's old addresses.
    page.remove_listener("request", log)
    served = []
    for f in SITE_FILES:
        try:
            urllib.request.urlopen(base + f)
            served.append(f)
        except urllib.error.HTTPError:
            pass
    check(not [p for p in asked if p in SITE_FILES] and not served, f"fit: the site's converter not asked for ({[p for p in asked if p in SITE_FILES]}) nor served ({served})")
    for old in ("#create", "#studio"):
        page.evaluate(f"location.hash = '{old}'")
        page.wait_for_function("location.hash === '#library'", timeout=10000)
    check(page.locator("#view-create, #nav-art").count() == 0 and page.is_visible("#view-library.on"),
          "fit: #create and #studio lead to the Library; no Create Art view")
    no_leaks(page, "add gifs")


def drop_or_paste(page: Page, files: list[Path], text: str = "", paste: bool = False) -> None:
    """Files (and/or an address) dropped on the Library's list, or pasted on
    the page, as a DataTransfer of real Files."""
    fs = [[f.name, base64.b64encode(f.read_bytes()).decode(), "image/gif" if f.suffix == ".gif" else "image/png"] for f in files]
    page.evaluate("""([fs, text, paste]) => { const dt = new DataTransfer();
        for (const [n, b64, t] of fs) dt.items.add(new File([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], n, { type: t }));
        if (text) { dt.setData('text/uri-list', text); dt.setData('text/plain', text); }
        if (paste) { document.body.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: dt })); return; }
        const el = document.querySelector('#lib-list');
        for (const type of ['dragenter', 'dragover', 'drop']) el.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer: dt })); }""",
                  [fs, text, paste])


def drop_checks(page: Page, overlay: Path) -> None:
    """Drop and paste into Add GIFs: a dropped PNG fitted first; a dropped
    128x32 GIF straight to its details and onto the card; a PNG and a GIF
    dropped together through the same steps (one sheet, then both in the
    details); a pasted picture; a dropped address not fetched: the Find
    art online hint instead."""
    fixture = OUT / "fit-fixture.png"
    small = OUT / "drop-small.gif"
    anim_fixture(small, 3, 128, 32, 100)
    goto_view(page, "library")
    pick_cat(page, "Consoles")
    drop_or_paste(page, [fixture])
    d = fit_ready(page)
    check(d.get("mode") == "fit" and "fit-fixture.png" in page.inner_text("#fit-what"), "drop: a dropped picture opens Add GIFs' fitting step")
    page.click("#fit-cancel")
    drop_or_paste(page, [small])
    page.wait_for_selector("#dl .dl-item", timeout=30000)
    check(page.locator("#fit").count() == 0, "drop: a dropped 128x32 GIF goes straight to its details")
    got = dl_add(page, "Dropped Bar", "SNES", overlay)
    check(got.read_bytes() == small.read_bytes(), f"drop: and onto the card as it is ({got.name})")
    drop_or_paste(page, [fixture, small])
    fit_ready(page)
    page.click("#fit-next")
    page.wait_for_selector("#dl .dl-item", timeout=30000)
    names = page.eval_on_selector_all("#dl .dl-item .cap.mono:not(.dl-name)", "els => els.map(e => e.textContent)")
    check(names == ["fit-fixture.gif", "drop-small.gif"], f"drop: two files dropped go through the same steps ({names})")
    page.click("#dl-cancel")
    drop_or_paste(page, [fixture], paste=True)
    fit_ready(page)
    check(True, "drop: a pasted picture opens Add GIFs' fitting step")
    page.click("#fit-cancel")
    hits: list[str] = []
    page.route("https://example.com/**", lambda r: (hits.append(r.request.url), r.abort()))
    drop_or_paste(page, [], text="https://example.com/cat.gif")
    page.wait_for_selector("#lib-web:not([hidden])", timeout=5000)
    t = page.inner_text("#lib-web")
    page.wait_for_timeout(500)
    check(t.startswith("Only files from this device are added here") and t.endswith("Find art online ↗") and not hits
          and page.locator("#fit, #dl").count() == 0, f"drop: an address is not fetched, the hint offers the Studio ('{t}', {hits})")
    page.unroute("https://example.com/**")
    shot(page, "drop-address", "laptop")
    no_leaks(page, "library (drop)")


def online_checks(page: Page) -> None:
    """Find art online: the Library's + Add ▾ (Add GIFs…, Find art online ↗,
    a plain link to the website's Studio's Import in a new tab), and a
    search that finds nothing there offering the same: its words, and the
    one platform chip picked, in the address. The panel's app asks nothing
    of the web itself (no art index, no GifCities)."""
    studio = "https://opendmd.dev/studio/#import"
    page.context.route("https://opendmd.dev/studio/**", lambda r: r.fulfill(status=200, body="<p>studio</p>", content_type="text/html"))

    def opens(sel: str) -> str:
        with page.context.expect_page() as info:
            page.click(sel)
        tab = info.value
        tab.wait_for_load_state()
        u = tab.url
        tab.close()
        return u
    goto_view(page, "library")
    pick_cat(page, "Consoles")
    page.wait_for_function("/ of | shown/.test(document.querySelector('#lib-count').textContent)", timeout=60000)
    page.fill("#lib-search", "")
    page.click("#lib-add-btn")
    page.wait_for_selector("#lib-add-menu", timeout=5000)
    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
    page.wait_for_timeout(400)
    items = page.eval_on_selector_all("#lib-add-menu .mi", "els => els.map(e => [e.tagName, e.id, e.textContent])")
    link = page.eval_on_selector("#lib-find-online", "a => [a.href, a.target, a.rel]")
    check(items == [["BUTTON", "lib-add-gifs", "Add GIFs…"], ["A", "lib-find-online", "Find art online ↗"]] and link == [studio, "_blank", "noopener"],
          f"online: + Add ▾ has Add GIFs… and Find art online, a link to the Studio's Import ({items}, {link})")
    no_leaks(page, "library (add menu)")
    shot(page, "library-add-menu", "laptop")
    u = opens("#lib-find-online")
    page.wait_for_timeout(200)
    check(u == studio and page.locator("#lib-add-menu").count() == 0 and "#library" in page.url,
          f"online: Find art online opens {u} in a new tab, the menu closed")
    page.fill("#lib-search", "mario")
    page.wait_for_timeout(300)
    check(not page.is_visible("#lib-web"), "online: a search that finds GIFs offers nothing")
    page.fill("#lib-search", "zzqx mario banner")
    page.wait_for_selector("#lib-web:not([hidden])")
    t = page.inner_text("#lib-web")
    check(t == "Nothing here matches “zzqx mario banner”. Find art online ↗" and not page.is_visible("#view-library .vlist"),
          f"online: nothing here -> '{t}', no empty list under it")
    u = opens("#lib-web-go")
    check(u == studio + "?q=zzqx+mario+banner", f"online: the words go with it ({u})")
    page.click("#lib-add-btn")
    href = page.get_attribute("#lib-find-online", "href")
    page.keyboard.press("Escape")
    check(href == studio + "?q=zzqx+mario+banner", f"online: the menu's link carries the words too ({href})")
    page.fill("#lib-search", "")
    page.click("#lib-chips [data-platform='SNES']")
    page.fill("#lib-search", "zzqx harvest moon")
    page.wait_for_selector("#lib-web:not([hidden])")
    u = opens("#lib-web-go")
    check(u == studio + "?q=zzqx+harvest+moon&platform=SNES", f"online: with SNES picked, the platform too ({u})")
    page.fill("#lib-search", "")
    page.click("#lib-chips [data-platform='SNES']")
    page.context.unroute("https://opendmd.dev/studio/**")
    check(not site_art_asked, f"online: the panel's app asked nothing of the art index ({site_art_asked[:2]})")


def move_api_checks(base: str) -> None:
    """POST /api/files/move's refusals (the mock mirrors http.rs)."""
    for body, code in (({"from": "/sets/x.txt", "to": "/gifs/Other/x.gif"}, 400),
                       ({"from": "/gifs/Other/a.gif", "to": "/gifs/Other/a.gif"}, 400),
                       ({"from": "/gifs/Other/no-such.gif", "to": "/gifs/Other/x.gif"}, 404),
                       ({"from": "/gifs/Consoles/SNES_Super_Metroid_02.gif", "to": "/gifs/Consoles/SNES_Super_Metroid_03.gif"}, 409)):
        try:
            post_json(base + "/api/files/move", body)
            got = 200
        except urllib.error.HTTPError as e:
            got = e.code
        check(got == code, f"move api: {body} -> {got} (want {code})")


def lib_row(page: Page, path: str) -> None:
    """Pick one GIF in the Library (its category, a search, the row)."""
    goto_view(page, "library")
    pick_cat(page, path.split("/")[2])
    page.wait_for_function("/ of | shown/.test(document.querySelector('#lib-count').textContent)", timeout=60000)
    before = page.text_content("#lib-count")
    page.fill("#lib-search", path.rsplit("/", 1)[1][:-4])
    sel = f"#lib-list .vrow[data-path={json.dumps(path)}]"
    # The search applied (the count moved) before the click: the row seen in
    # the folder's list before the filter lands would move under the pointer
    # (on a card of thousands the filter takes a moment).
    try:
        page.wait_for_function(f"document.querySelector('#lib-count').textContent !== {json.dumps(before)}", timeout=10000)
    except PlaywrightTimeoutError:
        pass  # the search left the count as it was (a folder of one)
    page.wait_for_selector(sel, timeout=20000)
    # Click it once the list has stopped moving: the filtered list shrinks
    # and its scroll settles after the row first shows (on a slow machine a
    # click aimed at the row then lands on its folder's header, closing it).
    box, deadline = None, time.time() + 5
    while time.time() < deadline:
        now = page.locator(sel).first.bounding_box()
        if now and now == box:
            break
        box = now
        page.wait_for_timeout(250)
    page.click(sel)
    try:
        page.wait_for_function(f"(document.querySelector('#lib-cap').dataset.shown || '') === {json.dumps(path.rsplit('/', 1)[1])}", timeout=30000)
    except PlaywrightTimeoutError:
        # Say what the Details panel showed instead.
        got = page.evaluate("(c => ({ shown: c?.dataset.shown, text: c?.textContent.slice(0, 120), toast: document.querySelector('.toast, #toasts')?.textContent || '' }))(document.querySelector('#lib-cap'))")
        shot(page, "lib-row-timeout", "laptop")
        raise RuntimeError(f"lib_row: {path} picked, but the Details panel shows {got}") from None


def details_checks(page: Page, base: str, overlay: Path) -> None:
    """The Details panel of a known GIF; Add GIFs' dialog (a title guessed
    from a name in the grammar, none from a hash-like one, which must be
    given one); Edit details renaming it through POST /api/files/move, its
    prepared copy, playlist line, favourite and Smooth motion line
    following; no Edit in Create Art; Delete taking all of it."""
    move_api_checks(base)
    known = "/gifs/Consoles/SNES_Mega_Man_X_08_sephirot68.gif"
    lib_row(page, known)
    got = {k: page.inner_text(f"#lib-d-{k}") for k in ("title", "platform", "category", "author")}
    check(got == {"title": "Mega Man X 08", "platform": "Super Nintendo", "category": "Consoles", "author": "sephirot68"},
          f"details: the fields of {known.rsplit('/', 1)[1]} ({got})")
    meta = page.inner_text("#lib-d-meta")
    check(meta == "Super Nintendo · Consoles · by sephirot68" and page.locator("#lib-d-file").count() == 0,
          f"details: one line, the platform by name, and no file path '{meta}'")
    row_tag = page.inner_text(f"#lib-list .vrow[data-path='{known}'] .tag")
    check(row_tag == "Super Nintendo", f"library: a row's platform by name, as Now says it ('{row_tag}')")
    for sel in ("#lib-play", "#lib-d-add", "#lib-d-more"):
        check(page.is_visible(sel), f"details: {sel} shown")
    page.click("#lib-d-more")
    for sel in ("#lib-d-edit", "#lib-d-dl", "#lib-d-del"):
        check(page.is_visible(sel), f"details: {sel} in the … menu")
    check(page.locator("#lib-d-menu #lib-d-fav").count() == 0, "details: Favourite is the heart, not in the … menu")
    check(page.locator("#lib-d-hide").count() == 0, "details: no Hide in… in the … menu")
    check("danger" in (page.get_attribute("#lib-d-del", "class") or ""), "details: Delete… is destructive in the menu")
    # Download GIF: the GIF itself (to change it in the website's Studio).
    with page.expect_download() as dl:
        page.click("#lib-d-dl")
    f = OUT / "details-download.gif"
    dl.value.save_as(f)
    check(dl.value.suggested_filename == known.rsplit("/", 1)[1] and f.read_bytes() == (CARD / known.lstrip("/")).read_bytes(),
          f"details: Download GIF saves the GIF itself ({dl.value.suggested_filename})")
    page.keyboard.press("Escape")
    no_leaks(page, "library (details)")
    shot(page, "library-details", "laptop")
    # Add GIFs: a grammar name and a hash-like one.
    src = OUT / "add-named"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir(parents=True)
    small = CARD / "gifs" / "Consoles" / "SNES_Asterix01.gif"
    named, hashy = src / "SNES_Super_Metroid_01.gif", src / "QT6JDNGFS3Q4OO6GBKO4LBW2ZZ4MO375.gif"
    for f in (named, hashy):
        shutil.copy(small, f)
    have = [int(m.group(1)) for n in os.listdir(CARD / "gifs" / "Consoles")
            if (m := re.fullmatch(r"SNES_Super_Metroid_(\d+)\.gif", n))]
    want_named = f"SNES_Super_Metroid_{max(have, default=0) + 1:02d}.gif"
    pick_cat(page, "Consoles")
    add_files(page, [named, hashy])
    page.wait_for_function("(e => e && e.dataset.name)(document.querySelector('#dl .dl-item[data-i=\"0\"]'))", timeout=20000)
    item = lambda i, sel: f"#dl .dl-item[data-i='{i}'] {sel}"
    t0, p0 = page.input_value(item(0, ".dl-title")), page.input_value(item(0, ".dl-plat"))
    n0 = page.get_attribute("#dl .dl-item[data-i='0']", "data-name")
    check((t0, p0, n0) == ("Super Metroid", "SNES", want_named),
          f"add dialog: {named.name} -> '{t0}' on {p0}, named {n0} (want {want_named}: the next free number)")
    t1 = page.input_value(item(1, ".dl-title"))
    err = page.inner_text(item(1, ".dl-err"))
    check(t1 == "" and "title" in err.lower() and page.is_disabled("#dl-ok"),
          f"add dialog: {hashy.name} -> no title guessed, one required ('{err}', Add disabled)")
    # (Two GIFs: one Folder and one Platform for both at the top, each GIF's
    # own platform and author under its Details.)
    check(page.input_value("#dl-plat-all") == "*" and not page.is_visible(item(1, ".dl-plat")),
          "add dialog: two GIFs of different platforms -> Platform for all says 'Each its own', each one's is under Details")
    page.fill(item(1, ".dl-title"), "Toy Story")
    page.click(item(1, ".dl-more summary"))
    page.select_option(item(1, ".dl-plat"), "OTHER")
    page.wait_for_timeout(300)
    check("“Toy”" in page.inner_text(item(1, ".dl-err")) and page.is_disabled("#dl-ok"),
          f"add dialog: a title word read as a tag is refused ({page.inner_text(item(1, '.dl-err'))})")
    page.fill(item(1, ".dl-title"), "Smoke Test Card")
    page.fill(item(1, ".dl-author"), "Smoker")
    page.wait_for_function("document.querySelector('#dl .dl-item[data-i=\"1\"]').dataset.name === 'OTHER_Smoke_Test_Card_01_smoker.gif'", timeout=10000)
    check("OTHER_Smoke_Test_Card_01_smoker.gif" in page.inner_text(item(1, ".dl-name")) and page.is_enabled("#dl-ok"),
          f"add dialog: the name shown as typed ({page.inner_text(item(1, '.dl-name'))})")
    no_leaks(page, "add dialog")
    shot(page, "library-add-dialog", "laptop")
    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
    page.click("#dl-ok")
    page.wait_for_function("document.querySelector('#lib-add-progress').textContent.startsWith('2 of 2 added')", timeout=60000)
    added = ["/gifs/Consoles/" + want_named, "/gifs/Consoles/OTHER_Smoke_Test_Card_01_smoker.gif"]
    check(all((overlay / p.lstrip("/")).exists() and (overlay / cache_path(p).lstrip("/")).exists() for p in added),
          f"add dialog: both uploaded under their names, prepared ({added})")
    page.wait_for_function("[...document.querySelectorAll('#toasts .toast.ok')].some(t => t.textContent.startsWith('2 added to'))", timeout=30000)
    card = added[1]
    plist_file = overlay / "sets" / "cachetest.txt"
    check(card in plist_file.read_text().split("\n"), "add dialog: offered and appended to the playlist in play")
    # Mark it: a favourite in cachetest, Smooth motion's list.
    lib_row(page, card)
    page.wait_for_selector(f"#lib-d-fav[data-path={json.dumps(card)}]", timeout=60000)
    page.click("#lib-d-fav")
    meta = overlay / "sets" / "cachetest.meta"
    deadline = time.time() + 10
    while time.time() < deadline and not (meta.exists() and card in meta.read_text()):
        page.wait_for_timeout(100)
    check(meta.exists() and meta.read_text().startswith(card + "\t"), "details: ♥ Favourite written for cachetest, the playlist playing")
    smooth = overlay / "sets" / ".smooth"
    smooth_before = smooth.read_text() if smooth.exists() else None
    smooth.parent.mkdir(parents=True, exist_ok=True)
    smooth.write_text((smooth_before or "") + card + "\n")
    # Edit details: a new title and another category -> a move.
    details_do(page, "#lib-d-edit")
    page.wait_for_selector("#dl .dl-item[data-i='0'][data-name]", timeout=20000)
    f = {k: page.input_value(item(0, f".dl-{k}")) for k in ("title", "plat", "cat", "author")}
    check(f == {"title": "Smoke Test Card", "plat": "OTHER", "cat": "Consoles", "author": "smoker"}, f"edit: the fields read back ({f})")
    page.fill(item(0, ".dl-title"), "Smoke Renamed")
    page.select_option(item(0, ".dl-cat"), "Other")
    to = "/gifs/Other/OTHER_Smoke_Renamed_01_smoker.gif"
    page.wait_for_function(f"document.querySelector('#dl .dl-item[data-i=\"0\"]').dataset.name === {json.dumps(to.rsplit('/', 1)[1])}", timeout=10000)
    shot(page, "library-edit-dialog", "laptop")
    page.click("#dl-ok")
    page.wait_for_function(f"(document.querySelector('#lib-cap').dataset.shown || '') === {json.dumps(to.rsplit('/', 1)[1])}", timeout=60000)
    check(not (overlay / card.lstrip("/")).exists() and (overlay / to.lstrip("/")).exists(), f"edit: renamed on the card to {to}")
    check(not (overlay / cache_path(card).lstrip("/")).exists() and (overlay / cache_path(to).lstrip("/")).exists(),
          f"edit: the prepared copy moved to {cache_path(to)}")
    lines_now = plist_file.read_text().split("\n")
    check(to in lines_now and card not in lines_now, "edit: the playlist line follows")
    check(meta.read_text().startswith(to + "\t"), "edit: the favourite follows")
    check(smooth.read_text().split("\n").count(to) == 1 and card not in smooth.read_text(), "edit: the Smooth motion line follows")
    check(page.inner_text("#lib-d-title") == "Smoke Renamed 01" and page.inner_text("#lib-d-category") == "Other",
          f"edit: the Details show the new fields ({page.inner_text('#lib-d-title')}, {page.inner_text('#lib-d-category')})")
    check(page.locator("#lib-d-art").count() == 0 and "Create Art" not in page.inner_text("#lib-d-body"),
          "details: no Edit in Create Art (making art from the web is the website's)")
    # Delete: after asking, the GIF, its copy, its playlist line, favourite, Smooth line.
    lib_row(page, to)
    # The thumbnails drawn and none being read: a row's still asked for the
    # renamed GIF (its copy first, then the file) would otherwise be answered
    # after the delete, by two 404s that are the app's right answer and not
    # a page error. (On a loaded machine the read was still queued.)
    wait_thumbs_idle(page)
    # (A preview's read begun before the delete — the Library's own refresh
    # on coming back to it — may still be answered after: a 404 for a file
    # that is gone is the right answer from then on.)
    expected.append(to)
    details_do(page, "#lib-d-del")
    page.wait_for_function("document.querySelector('#lib-d-body').hidden", timeout=60000)
    check(not (overlay / to.lstrip("/")).exists() and not (overlay / cache_path(to).lstrip("/")).exists(), "delete: the GIF and its copy are gone")
    check(to not in plist_file.read_text().split("\n"), "delete: the playlist line is gone")
    check(not meta.exists() or to not in meta.read_text(), "delete: the favourite is gone")
    check(to not in (smooth.read_text() if smooth.exists() else ""), "delete: the Smooth motion line is gone")
    # Leave /sets/.smooth as it was for the Smooth motion checks.
    if smooth_before is None:
        smooth.unlink(missing_ok=True)
    else:
        smooth.write_text(smooth_before)
    no_leaks(page, "library (edit, delete)")


def damage_checks(page: Page, base: str, overlay: Path, selected: list[str]) -> None:
    """"Prepare remaining files" over a playlist `damagetest`: two of the
    selected GIFs (their copies forgotten), two damaged GIFs written into
    the overlay (one cut short, one with a broken header) and two of the
    card's GIFs with more than 256 colours: `many[0]` with its copy
    forgotten, `many[1]` keeping the card's (lossy, quantised) copy, with a
    .failed line in earlier firmware's words. The first GET of one good GIF
    is aborted (Playwright route): it is retried after 2 s and made. The
    run ends in one summary line; the damaged GIFs are recorded in
    /cache/.failed (POST /api/cache/failed); the two past 256 colours get no
    copy (the lossy one goes), are recorded as playing as they are and count
    as done; a second run fetches none of them. cachetest is back in play,
    "3 of 3", afterwards."""
    good = selected[:2]
    many = ["/gifs/Arcade/ARCADE_SF2_GameOver01.gif", "/gifs/Arcade/ARCADE_SF2_GameOver02.gif"]
    have = {p.lower() for p in get_json(base + "/api/cache/list")["paths"]}
    check(all(cache_path(p).lower() in have for p in many), "damage: the card has lossy copies of the GIFs past 256 colours")
    post_json(base + "/api/cache/forget", {"path": many[0]})
    post_json(base + "/api/cache/failed", {"path": many[1], "reason": "more than 256 colours"})
    src = CARD / good[0].lstrip("/")
    data = src.read_bytes()
    damaged = ["/gifs/Consoles/SNES_Smoke_Damaged_01.gif", "/gifs/Consoles/SNES_Smoke_Damaged_02.gif"]
    for p, b in zip(damaged, [data[: len(data) * 2 // 5], b"GIF00x" + data[6:]]):
        (overlay / p.lstrip("/")).parent.mkdir(parents=True, exist_ok=True)
        (overlay / p.lstrip("/")).write_bytes(b)
    for p in good:
        post_json(base + "/api/cache/forget", {"path": p})
    put_text(base + "/api/sets/damagetest", "".join(p + "\n" for p in good + damaged + many))
    put_json(base + "/api/config", {"set": "damagetest"})
    card = lambda u: urllib.parse.unquote(urllib.parse.urlparse(u).path)
    flaky, hits = good[1], []
    aborted = []
    def once(route):
        if not aborted:
            aborted.append(route.request.url)
            route.abort()
        else:
            route.continue_()
    match = lambda u: card(u) == flaky
    watch = lambda r: card(r.url) in damaged + many and hits.append(card(r.url))
    page.route(match, once)
    page.on("request", watch)
    # Chromium's console line for the aborted GET carries its URL.
    expected.append(urllib.parse.quote(base_name(flaky)))
    goto_view(page, "sets")
    goto_view(page, "settings/advanced")
    sync_app(page)
    wait_cache_line(page, "1 of 6")
    page.click("#pc-go")
    page.wait_for_function("(t => /^\\d+ GIFs? prepared|^Every/.test(t))(document.querySelector('#pc-progress').textContent)", timeout=120000)
    line = page.inner_text("#pc-progress")
    check(line == "4 GIFs prepared · 2 damaged GIFs skipped (they can't be played either)",
          f"damage: summary line '{line}' (first GET of {base_name(flaky)} aborted: {len(aborted)})")
    check(len(aborted) == 1 and page.locator("#pc-net").count() == 0 and page.inner_text("#pc-errors") == "",
          "damage: the aborted download was retried, nothing listed as failed")
    page.click("#pc-damaged summary")
    listed = page.inner_text("#pc-damaged")
    # (By title, never the path: the paths are the rows' data-path.)
    rowpaths = page.eval_on_selector_all("#pc-damaged .log>div", "els => els.map(e => e.dataset.path)")
    check(all(p in rowpaths for p in damaged) and not any(p in rowpaths for p in many) and not any(p in listed for p in damaged)
          and page.inner_text("#pc-summary").strip().endswith("malformed GIF header"),
          f"damage: the disclosure lists both damaged GIFs, nothing else ({listed!r})")
    check(page.locator("#toasts .toast.bad").count() == 0, "damage: no error toasts")
    shot(page, "settings-damaged", "laptop")
    rows = get_json(base + "/api/cache/failed")
    asis = lambda r: re.match(r"more than 256 colou?rs", r["reason"])
    check(sorted(r["path"] for r in rows if not asis(r)) == damaged and all(r["reason"] for r in rows),
          f"damage: recorded in /cache/.failed ({rows})")
    check(sorted(r["path"] for r in rows if asis(r)) == many
          and any(r["path"] == many[0] and r["reason"] == "more than 256 colours: plays as it is" for r in rows),
          f"damage: the GIFs past 256 colours recorded as playing as they are ({rows})")
    have = {p.lower() for p in get_json(base + "/api/cache/list")["paths"]}
    check(not any(cache_path(p).lower() in have for p in many),
          "damage: no copy of the GIFs past 256 colours (the lossy one removed)")
    line = wait_cache_line(page, "4 of 6")
    check(True, f"damage: the GIFs past 256 colours count as done, '{line}'")
    compare_with_pack(overlay, {cache_path(p): CARD / p.lstrip("/") for p in good})
    n = len(hits)
    page.click("#pc-go")
    page.wait_for_function("(t => /^\\d+ GIFs? prepared|^Every/.test(t))(document.querySelector('#pc-progress').textContent)", timeout=60000)
    line = page.inner_text("#pc-progress")
    check(line == "Every other GIF is already prepared · 2 damaged GIFs skipped (they can't be played either)"
          and len(hits) == n, f"damage: second run '{line}', damaged GIFs fetched again: {len(hits) - n}")
    page.unroute(match)
    page.remove_listener("request", watch)
    expected.remove(urllib.parse.quote(base_name(flaky)))
    # A GIF that played as it is, replaced by one that fits 256 colours (the
    # bytes of a good GIF, PUT as Add GIFs and Replace do, then its copy made
    # by prepareBytes): the device drops its .failed line, and a run keeps
    # the exact copy. With the stale line back, the run keeps it too.
    rows_of = lambda: {r["path"]: r["reason"] for r in get_json(base + "/api/cache/failed")}
    copies = lambda: {p.lower() for p in get_json(base + "/api/cache/list")["paths"]}
    req = urllib.request.Request(base + "/api/files" + urllib.parse.quote(many[0]), data=data, method="PUT")
    urllib.request.urlopen(req, timeout=30).read()
    check(many[0] not in rows_of(), "replace: a GIF written anew drops its .failed line")
    page.evaluate("async (p) => { const m = await import('./js/prepare.js'); const { app } = await import('./js/state.js');"
                  " await m.prepareBytes(p, await app.src.readBytes(p)); }", many[0])
    check(cache_path(many[0]).lower() in copies(), "replace: the replacement's exact copy is made")
    for stale in (False, True):
        if stale:
            post_json(base + "/api/cache/failed", {"path": many[0], "reason": "more than 256 colours: plays as it is"})
        page.click("#pc-go")
        page.wait_for_function("(t => /^\\d+ GIFs? prepared|^Every/.test(t))(document.querySelector('#pc-progress').textContent)", timeout=60000)
        check(cache_path(many[0]).lower() in copies(),
              f"replace: a run keeps the replacement's exact copy{' (stale line back)' if stale else ''} ('{page.inner_text('#pc-progress')}')")
    post_json(base + "/api/cache/forget", {"path": many[0]})
    (overlay / many[0].lstrip("/")).unlink(missing_ok=True)
    put_json(base + "/api/config", {"set": "cachetest"})
    req = urllib.request.Request(base + "/api/files/sets/damagetest.txt", method="DELETE")
    urllib.request.urlopen(req, timeout=30).read()
    for p in damaged:
        (overlay / p.lstrip("/")).unlink()
    sync_app(page)
    goto_view(page, "sets")
    goto_view(page, "settings/advanced")
    line = wait_cache_line(page, "3 of 3")
    check(True, f"damage: cachetest back in play, '{line}'")


def sync_app(page: Page) -> None:
    """The page catches up with a config change made behind its back."""
    page.evaluate("async () => { const { app } = await import('./js/state.js'); await app.refreshConfig(); await app.refreshStatus(); }")


def base_name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def compare_with_pack(overlay: Path, made: dict[str, Path]) -> None:
    """Run opendmd-pack on the same GIFs and compare the uploaded copies byte
    for byte. `made` maps a copy's card path to the GIF it was made from."""
    mini = OUT / "pack-ref"
    shutil.rmtree(mini, ignore_errors=True)
    for copy, gif in made.items():
        cat = copy.split("/")[2]
        (mini / "gifs" / cat).mkdir(parents=True, exist_ok=True)
        shutil.copy(gif, mini / "gifs" / cat / gif.name)
    subprocess.run(["cargo", "run", "--release", "--quiet", "--", "convert", str(mini), "--verify"],
                   cwd=REPO / "opendmd-pack", check=True, env={**os.environ, "RUSTUP_TOOLCHAIN": "stable"},
                   stdout=subprocess.DEVNULL)
    for copy in made:
        got = overlay / copy.lstrip("/")
        ref = mini / copy.lstrip("/")
        same = got.exists() and ref.exists() and filecmp.cmp(ref, got, shallow=False)
        size = got.stat().st_size if got.exists() else 0
        check(same, f"prepared copy {copy} byte-identical to opendmd-pack ({size} B)")


# --- Smooth motion -------------------------------------------------------------

SMOOTH_ON = "/gifs/Other/OTHER_SCROLL_Xmen01.gif"
SMOOTH_NONE = "/gifs/Other/OTHER_DBZ01.gif"
# A 1 px-a-frame credits scroll at 50 ms: it moves, but no whole-pixel
# position lies between its frames, so there is nothing to add.
SMOOTH_STEADY = "/gifs/Other/OTHER_SCROLL_The_Oluk_Squid_Game.gif"
SMOOTH_WORST = "/gifs/Consoles/MD_Demons_Of_Asteborg_01_sephirot68.gif"


def pack(*args: str) -> str:
    return subprocess.run(["cargo", "run", "--release", "--quiet", "--", *args], cwd=REPO / "opendmd-pack",
                          check=True, env={**os.environ, "RUSTUP_TOOLCHAIN": "stable"},
                          capture_output=True, text=True).stdout


def pack_copy(gif: str, smooth: bool) -> bytes:
    """opendmd-pack convert's file for one GIF, on a card of its own, with
    or without it in /sets/.smooth."""
    mini = OUT / ("pack-smooth" if smooth else "pack-plain")
    shutil.rmtree(mini, ignore_errors=True)
    dst = mini / gif.lstrip("/")
    dst.parent.mkdir(parents=True)
    shutil.copy(CARD / gif.lstrip("/"), dst)
    if smooth:
        (mini / "sets").mkdir()
        (mini / "sets" / ".smooth").write_text(gif + "\n")
    pack("convert", str(mini), "--verify")
    return (mini / cache_path(gif).lstrip("/")).read_bytes()


def marked(b: bytes) -> bool:
    """The OPENDMD1TWN block right after the OPENDMD1LZW hint."""
    at = 13 + (3 * (2 << (b[10] & 7)) if b[10] & 0x80 else 0)
    return b[at + 3:at + 14] == b"OPENDMD1LZW" and b[at + 22:at + 33] == b"OPENDMD1TWN"


def preview_in_library(page: Page, gif: str) -> str:
    """Preview one GIF in Library; returns the Smooth motion box's state
    once the analysis is done."""
    goto_view(page, "library")
    cat, name = gif.split("/")[2], gif.rsplit("/", 1)[1]
    pick_cat(page, cat)
    page.wait_for_function("/ of | shown/.test(document.querySelector('#lib-count').textContent)", timeout=60000)
    page.fill("#lib-search", name[:-4])
    page.wait_for_selector(f"#lib-list .vrow[data-path={json.dumps(gif)}]", timeout=20000)
    page.click(f"#lib-list .vrow[data-path={json.dumps(gif)}]")
    page.wait_for_function(f"(document.querySelector('#lib-cap').dataset.shown || '').endsWith({json.dumps(name)})", timeout=30000)
    page.wait_for_function("(s => s && s !== 'analysing')(document.querySelector('#lib-smooth').dataset.state)", timeout=120000)
    return page.get_attribute("#lib-smooth", "data-state")


def smooth_checks(page: Page, base: str, overlay: Path) -> None:
    listing = overlay / "sets" / ".smooth"
    copy = overlay / cache_path(SMOOTH_ON).lstrip("/")
    # What the CLI says about the two (percent to one decimal, frames added).
    mini = OUT / "pack-analyse"
    shutil.rmtree(mini, ignore_errors=True)
    for g in (SMOOTH_ON, SMOOTH_NONE):
        (mini / g.lstrip("/")).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(CARD / g.lstrip("/"), mini / g.lstrip("/"))
    out = pack("smooth", "analyse", str(mini), "--min-percent", "10")
    rows = {m[3]: (float(m[0]), int(m[2])) for m in re.findall(r"^\s*([\d.]+)%\s+(\d+)\s+(\d+)\s+\d+\s+(\S.*)$", out, re.M)}
    check(SMOOTH_ON in rows and SMOOTH_NONE not in rows, f"smooth: opendmd-pack smooth analyse lists only the candidate ({rows})")
    pct, added = rows.get(SMOOTH_ON, (0.0, 0))
    # Nothing to smooth: no control at all.
    state = preview_in_library(page, SMOOTH_NONE)
    check(state == "none" and page.locator("#lib-smooth").is_hidden(), f"smooth: hidden for {SMOOTH_NONE} ({state})")
    # A 1 px scroll: no switch, but it says why.
    state = preview_in_library(page, SMOOTH_STEADY)
    text = page.inner_text("#lib-smooth-text") if page.locator("#lib-smooth").is_visible() else ""
    check(state == "none" and page.get_attribute("#lib-smooth", "data-hint") == "steady"
          and page.locator("#lib-smooth-on").count() == 0
          and text == "This already moves one pixel at a time, as smooth as the panel can show",
          f"smooth: a 1 px scroll ({SMOOTH_STEADY}) says it is already smooth: '{text}' ({state})")
    # A candidate: the sentence with the CLI's numbers.
    state = preview_in_library(page, SMOOTH_ON)
    text = page.inner_text("#lib-smooth-text") if state in ("on", "off") else ""
    want = f"{int(pct)}% of this animation moves in steps of 2 px or more. Smooth motion adds {added:,} frames"
    check(state == "off" and page.locator("#lib-smooth").is_visible() and text == want,
          f"smooth: shown for {SMOOTH_ON}: '{text}' (analysis {page.get_attribute('#lib-smooth', 'data-analyse-ms')} ms)")
    no_leaks(page, "library (smooth)")
    shot(page, "library-smooth", "laptop")
    # Preview: the smooth version plays in the Library preview, then back.
    page.click("#lib-smooth-preview")
    page.wait_for_function("(document.querySelector('#lib-cap').dataset.shown || '').endsWith(' · smooth')", timeout=60000)
    wait_lit(page, "#lib-panel", "smooth preview")
    check(page.inner_text("#lib-smooth-preview") == "Show original", "smooth: Preview plays the smooth version")
    page.click("#lib-smooth-preview")
    page.wait_for_function(f"(document.querySelector('#lib-cap').dataset.shown || '').endsWith({json.dumps(SMOOTH_ON.rsplit('/', 1)[1])})", timeout=30000)
    check(page.inner_text("#lib-smooth-preview") == "Preview", "smooth: and back to the original")
    # On: the list line and a marked file, as opendmd-pack makes it.
    page.click("#lib-smooth-on")
    page.wait_for_function("document.querySelector('#lib-smooth').dataset.state === 'on'", timeout=120000)
    check(listing.exists() and listing.read_text() == SMOOTH_ON + "\n", f"smooth: on -> /sets/.smooth holds the line ({listing.read_text()!r})")
    ref = pack_copy(SMOOTH_ON, True)
    got = copy.read_bytes() if copy.exists() else b""
    check(marked(got) and got == ref, f"smooth: on -> marked file byte-identical to opendmd-pack's ({len(got)} B)")
    shot(page, "library-smooth-on", "laptop")
    # The device's builder replaces it with a plain one (after a cache
    # wipe): "Prepare remaining files" notices and makes it smooth again.
    plain = pack_copy(SMOOTH_ON, False)
    req = urllib.request.Request(base + "/api/files" + cache_path(SMOOTH_ON), data=plain, method="PUT")
    urllib.request.urlopen(req, timeout=60).read()
    check(copy.read_bytes() == plain, "smooth: the file replaced by a plain one")
    put_text(base + "/api/sets/smoothtest", f"{SMOOTH_ON}\n{SMOOTH_NONE}\n")
    put_json(base + "/api/config", {"set": "smoothtest"})
    sync_app(page)
    goto_view(page, "settings/advanced")
    page.click("#pc-go")
    page.wait_for_function("(t => /^\\d+ GIFs? prepared|^Every/.test(t))(document.querySelector('#pc-progress').textContent)", timeout=120000)
    line = page.inner_text("#pc-progress")
    got = copy.read_bytes()
    check(line.startswith("1 GIF prepared") and got == ref, f"smooth: prepare run made it smooth again ('{line}', marked {marked(got)})")
    put_json(base + "/api/config", {"set": ""})
    req = urllib.request.Request(base + "/api/files/sets/smoothtest.txt", method="DELETE")
    urllib.request.urlopen(req, timeout=30).read()
    sync_app(page)
    # Off: the plain file again, made (not deleted), and the line gone.
    state = preview_in_library(page, SMOOTH_ON)
    check(state == "on" and page.is_checked("#lib-smooth-on"), f"smooth: shows as on ({state})")
    page.click("#lib-smooth-on")
    page.wait_for_function("document.querySelector('#lib-smooth').dataset.state === 'off'", timeout=120000)
    got = copy.read_bytes() if copy.exists() else b""
    check(listing.read_text() == "" and got == plain and not marked(got),
          f"smooth: off -> list emptied, plain file byte-identical to opendmd-pack's ({len(got)} B)")
    smooth_timings(page)


def smooth_timings(page: Page) -> None:
    """Analysis, tween and recode in wasm, each in one go (no slicing)."""
    for gif in (SMOOTH_WORST, SMOOTH_ON):
        r = page.evaluate("""async (path) => {
            const { app } = await import('./js/state.js');
            const m = await (await import('./js/artmod.js')).art();
            const bytes = await app.src.readBytes(path);
            const t0 = performance.now();
            const s = new m.Smoother(bytes);
            while (!s.analyse(100000)) {}
            const t1 = performance.now();
            while (!s.tween(100000)) {}
            const t2 = performance.now();
            const copy = s.prepare();
            const t3 = performance.now();
            const r = { frames: s.frames, tweened: s.tweened, added: s.added, percent: s.percent,
                        analyse: t1 - t0, tween: t2 - t1, recode: t3 - t2, bytes: bytes.length, copy: copy.length };
            s.free();
            return r;
        }""", gif)
        check(r["frames"] > 0, f"smooth timing {gif.rsplit('/', 1)[1]}: {r['frames']} frames, {r['percent']}% "
              f"(+{r['added']}), wasm analyse {r['analyse']:.0f} ms, tween {r['tween']:.0f} ms, recode {r['recode']:.0f} ms "
              f"({r['bytes']:,} -> {r['copy']:,} B)")


def follow_code_save_checks(browser, base: str, errors: list[str]) -> None:
    """When the NET CONTROL code goes: never half-typed with the address's
    save (the field still focused), and, once the field is left, with the
    next save that works when its own failed (Follow on with no address:
    the code's save refused, then the address typed)."""
    c0 = get_json(base + "/api/config")
    page = new_page(browser, "laptop", errors)
    puts: list[dict] = []
    page.on("request", lambda r: r.method == "PUT" and urllib.parse.urlparse(r.url).path == "/api/config"
            and puts.append(json.loads(r.post_data or "{}")))
    tick = lambda: page.evaluate("+(document.querySelector('#fo .tick')?.dataset.n || 0)")  # noqa: E731
    try:
        put_json(base + "/api/config", {"follow": False, "follow_host": ""})
        page.goto(base + "/#settings/replay")
        page.wait_for_selector("#fo-attract option[value='*']", state="attached", timeout=20000)
        # The address's save while a code is being typed (the field focused):
        # the address goes, the code stays in the field, unsent.
        page.click("#fo-code")
        page.keyboard.type("12")
        n0 = tick()
        page.evaluate("""() => { const h = document.querySelector('#fo-host'); h.value = 'replay.invalid';
            h.dispatchEvent(new Event('input', { bubbles: true })); }""")
        page.wait_for_function("n => +(document.querySelector('#fo .tick')?.dataset.n || 0) > n", arg=n0, timeout=10000)
        c = get_json(base + "/api/config")
        check(page.evaluate("document.activeElement?.id") == "fo-code" and page.input_value("#fo-code") == "12"
              and puts and "follow_code" not in puts[-1] and c["follow_host"] == "replay.invalid" and not c["follow_code_set"],
              f"follow: the address's save leaves a code still being typed in the field, unsent ({puts[-1:]}, code set {c['follow_code_set']})")
        # Follow on with no address: refused; the code, typed and left, refused
        # with it; the address typed: that save takes the code.
        page.fill("#fo-code", "")
        page.fill("#fo-host", "")
        page.wait_for_function("n => +(document.querySelector('#fo .tick')?.dataset.n || 0) > n", arg=tick(), timeout=10000)
        page.check("#fo-on")
        page.wait_for_selector("#fo .tick.bad", timeout=10000)
        page.click("#fo-code")
        page.keyboard.type("4321")
        page.keyboard.press("Tab")
        page.wait_for_timeout(300)
        refused = page.inner_text("#fo .tick")
        sent0 = len(puts)
        n0 = tick()
        page.click("#fo-host")
        page.keyboard.type("replay.invalid")
        page.wait_for_function("n => +(document.querySelector('#fo .tick')?.dataset.n || 0) > n", arg=n0, timeout=10000)
        c = wait_config(base, lambda c: c["follow_code_set"])
        check("address first" in refused and any(x.get("follow_code") == "4321" for x in puts[sent0:]) and c["follow_code_set"]
              and c["follow_host"] == "replay.invalid" and page.input_value("#fo-code") == "",
              f"follow: a code whose own save failed goes with the next save that works ('{refused}'; {puts[sent0:]}, code set {c['follow_code_set']})")
    finally:
        page.context.close()
        put_json(base + "/api/config", {"follow": c0["follow"], "follow_host": "", "attract_set": c0.get("attract_set")})
        if c0["follow_host"]:
            put_json(base + "/api/config", {"follow_host": c0["follow_host"]})


def follow_checks(page: Page, base: str, errors: list[str]) -> None:
    """Settings' "Follow RePlayOS" card and the Now line, against a fake
    RePlayOS (tools/mock-replay.py, started and stopped here)."""
    proc, replay_base, replay_port = start_replay("4321", "1")
    # (A name, not an address: Follow resolves it.)
    host_val = f"localhost:{replay_port}"
    try:
        print(f"\n== mock RePlayOS at {replay_base}")
        goto_view(page, "settings/replay")
        page.wait_for_selector("#fo", timeout=10000)
        for sel in ("#fo-on", "#fo-host", "#fo-code", "#fo-attract", "#fo-test"):
            check(page.locator(sel).count() == 1, f"follow: {sel} renders")
        page.wait_for_selector("#fo-attract option[value='*']", state="attached", timeout=10000)

        # Test: a name that resolves to nothing, a wrong code, then the right one.
        page.fill("#fo-host", "no-such-box.invalid")
        page.fill("#fo-code", "4321")
        page.click("#fo-test")
        page.wait_for_function("!document.querySelector('#fo-result').textContent.includes('asking')", timeout=15000)
        t = page.inner_text("#fo-result")
        check("name not found" in t, f"follow: Test with a name that doesn't resolve -> '{t}'")
        page.fill("#fo-host", host_val)
        page.fill("#fo-code", "wrong")
        page.click("#fo-test")
        page.wait_for_function("!document.querySelector('#fo-result').textContent.includes('asking')", timeout=10000)
        t = page.inner_text("#fo-result")
        check("401" in t, f"follow: Test with a wrong code -> '{t}'")
        page.fill("#fo-code", "4321")
        page.click("#fo-test")
        # ("answered ·": the wrong code's "answered, but: 401" is not this.)
        page.wait_for_function("!document.querySelector('#fo-result').textContent.includes('asking')", timeout=10000)
        t = page.inner_text("#fo-result")
        check("answered ·" in t, f"follow: Test with the right code -> '{t}'")

        # A code typed while an earlier one is saving stays in the field
        # (the save clears only the code it sent). Held: only the save that
        # sends "first". (The Tests above leave saves of their own: the code
        # field's change as Test took the focus, and the address's, 400 ms
        # after it was typed. A "4321" one of those, held here instead, would
        # clear the "4321" typed below, rightly: it is the code it sent.)
        # Saves run one at a time, so once "first" is held the earlier ones
        # are done and ticked; the count is read then.
        held: list = []
        sends = lambda r: r.request.method == "PUT" and (json.loads(r.request.post_data or "{}").get("follow_code") == "first")  # noqa: E731
        passed: list = []
        page.route("**/api/config", lambda r: held.append(r) if sends(r) else (r.request.method == "PUT" and passed.append(r.request.post_data), r.continue_()))
        page.fill("#fo-code", "first")
        page.dispatch_event("#fo-code", "change")
        deadline = time.time() + 10
        while not held and time.time() < deadline:
            page.wait_for_timeout(50)
        n0 = page.evaluate("+(document.querySelector('#fo .tick')?.dataset.n || 0)")
        page.fill("#fo-code", "4321")
        for r in held:
            r.continue_()
        page.unroute("**/api/config")
        page.wait_for_function("n => +(document.querySelector('#fo .tick')?.dataset.n || 0) > n", arg=n0, timeout=10000)
        kept = page.input_value("#fo-code")
        check(bool(held) and kept == "4321", f"follow: a code typed while one saves stays in the field ('{kept}'; {len(held)} held, other saves sent meanwhile {passed[:2]})")

        # Saved as changed: follow on, host, code 4321 (when the field is
        # left), attract = the current playlist.
        page.check("#fo-on")
        page.fill("#fo-host", host_val)
        page.fill("#fo-code", "4321")
        page.dispatch_event("#fo-code", "change")
        page.select_option("#fo-attract", "*")
        cfg = wait_config(base, lambda c: c.get("follow") is True and c.get("follow_host") == host_val)
        raw_cfg = json.dumps({k: v for k, v in cfg.items() if k != "follow_host"})  # (the mock's port can hold "4321")
        check(cfg.get("follow") is True and cfg.get("follow_host") == host_val
              and cfg.get("follow_code_set") is True and cfg.get("attract_set") is None
              and "4321" not in raw_cfg,
              f"follow: saved -> config {cfg}")
        try:
            page.wait_for_function("document.querySelector('#fo-code').value === ''", timeout=5000)
            cleared = True
        except PlaywrightTimeoutError:
            cleared = False
        check(cleared, f"follow: code field cleared after save (value: '{page.input_value('#fo-code')}')")
        page.wait_for_function(
            "(document.querySelector('#fo-code').placeholder || '').toLowerCase().includes('saved')", timeout=5000)
        ph = (page.get_attribute("#fo-code", "placeholder") or "").lower()
        check("saved" in ph, f"follow: code placeholder mentions a saved code ('{ph}')")
        no_leaks(page, "settings (follow)")

        # Now: the mock RePlayOS in the menu -> attract (the poller needs a
        # cycle to notice the game just enabled follow).
        replay_goto(replay_base, 0)
        goto_view(page, "now")
        page.wait_for_selector("#now-follow-line:not([hidden])", timeout=15000)
        page.wait_for_function(
            "document.querySelector('#now-follow-line').textContent.includes('attract')", timeout=15000)
        t = page.inner_text("#now-follow-line")
        check("Following RePlayOS" in t and "attract" in t, f"follow: menu -> Now line '{t}'")
        # When the box last answered: in the full status, and the card.
        c = wait_context(base, lambda c: isinstance(c.get("seen"), int))
        goto_view(page, "settings/replay")
        page.wait_for_function("document.querySelector('#fo-state').textContent.includes('last answered')", timeout=10000)
        t = page.inner_text("#fo-state")
        check(isinstance(c.get("seen"), int) and c["seen"] <= 20 and t.endswith(" s ago"),
              f"follow: when the box last answered -> status seen {c.get('seen')} s, the card '{t}'")
        goto_view(page, "now")

        # Sonic 3 (step 1): "starting" at some point, then the game line;
        # while the title card is up, the title shows the game and the path
        # is empty, and nothing fetches the virtual path.
        reqs: list[str] = []

        def on_request(r):
            reqs.append(r.url)

        page.on("request", on_request)
        err_before = len(errors)
        replay_goto(replay_base, 1)
        saw_starting = False
        saw_title_card = False
        final_line = ""
        deadline = time.time() + 15
        while time.time() < deadline:
            line = page.inner_text("#now-follow-line")
            if "starting" in line:
                saw_starting = True
            if not saw_title_card:
                title_txt = page.inner_text("#now-title")
                path_txt = page.inner_text("#now-path")
                if "Sonic the Hedgehog 3" in title_txt and path_txt.strip() == "":
                    saw_title_card = True
                    check(True, f"follow: title card -> #now-title '{title_txt}', #now-path empty")
                    shot(page, "now-follow", "laptop")
            if "Mega Drive" in line and "Sonic the Hedgehog 3" in line and "matching" in line:
                final_line = line
                break
            page.wait_for_timeout(150)
        page.remove_listener("request", on_request)
        check(saw_starting or bool(final_line),
              f"follow: Sonic 3 -> saw 'starting' ({saw_starting}) or ended at '{final_line}'")
        check(saw_title_card, "follow: title card seen (title shown, path empty) during the starting sequence")
        at_reqs = [u for u in reqs if urllib.parse.urlsplit(u).path.startswith("/@")]
        check(not at_reqs, f"follow: no request for a virtual ('@...') path ({at_reqs})")
        check(len(errors) == err_before, f"follow: no console errors during the sequence ({errors[err_before:]})")
        if not final_line:
            wait_context(base, lambda c: c.get("state") == "game", timeout_s=10)
            final_line = page.inner_text("#now-follow-line")
        check("Mega Drive" in final_line and "Sonic the Hedgehog 3" in final_line and "matching" in final_line,
              f"follow: settled -> Now line '{final_line}'")

        # A wrong token: unreachable, with the 401 error, on both ends.
        replay_set_token(replay_base, "bogus")
        c = wait_context(base, lambda c: c.get("state") == "unreachable", timeout_s=25)
        check(c.get("state") == "unreachable" and c.get("error") == "401 (wrong code)",
              f"follow: wrong code -> context {c}")
        page.wait_for_function(
            "document.querySelector('#now-follow-line').textContent.toLowerCase().includes('not reachable')",
            timeout=15000)
        t = page.inner_text("#now-follow-line")
        check("not reachable" in t.lower(), f"follow: Now line says not reachable ('{t}')")
        replay_set_token(replay_base, "4321")
        no_leaks(page, "now (follow)")

        # Leave the mock as it started: not following, no host.
        goto_view(page, "settings/replay")
        page.wait_for_selector("#fo-on", timeout=10000)
        if page.is_checked("#fo-on"):
            page.uncheck("#fo-on")
        page.fill("#fo-host", "")
        cfg = wait_config(base, lambda c: c.get("follow") is False and c.get("follow_host") == "")
        check(cfg.get("follow") is False and cfg.get("follow_host") == "",
              f"follow: disabled and host cleared before finishing ({cfg})")
        goto_view(page, "now")
    finally:
        proc.terminate()


def phone_pass(browser, base: str, errors: list[str]) -> None:
    page = new_page(browser, "phone", errors)
    page.goto(base + "/")
    page.wait_for_function("document.querySelector('#now-path') && document.querySelector('#now-path').textContent.startsWith('/')", timeout=20000)
    wait_lit(page, "#now-panel", "phone now")
    shot(page, "now", "phone")
    font_checks(page, base, "phone")
    for view in ["library", "sets", "settings"]:
        goto_view(page, view)
        page.wait_for_timeout(1500)
        shot(page, view, "phone")
    overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check(overflow <= 0, f"phone: no horizontal scroll ({overflow}px)")
    # And at 360 px, the narrowest phones in use.
    page.set_viewport_size({"width": 360, "height": 780})
    for view in ["now", "library", "sets", "settings"]:
        goto_view(page, view)
        page.wait_for_timeout(500)
        over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 0, f"phone 360: {view} has no horizontal scroll ({over}px)")
    for view in ["settings/look", "settings/time", "settings/replay", "settings/wifi", "settings/updates", "settings/advanced", "settings/about", "sets/edit"]:
        goto_view(page, view)
        page.wait_for_timeout(800)
        over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 0, f"phone 360: {view} has no horizontal scroll ({over}px)")
    page.set_viewport_size({"width": 390, "height": 844})
    # Playlists on a phone: the editor replaces the list, with a ‹ back.
    goto_view(page, "sets")
    page.wait_for_selector("#sets-list [data-path='/filelist.hall']", timeout=20000)
    check(page.is_hidden("#set-editor") and page.is_hidden(".sehint"), "phone playlists: the list alone, no empty editor")
    page.click("#sets-list [data-path='/filelist.hall'] button.pl")
    page.wait_for_function("location.hash === '#sets/edit'", timeout=10000)
    page.wait_for_selector("#set-entries .vrow[data-path]", timeout=20000)
    label = page.inner_text("#set-name-row > span")
    check(page.is_hidden("#sets-list") and page.inner_text("#set-title") == "Halloween" and label == "Save as a new playlist"
          and page.input_value("#set-name") == "Halloween 2" and page.inner_text("#set-save") == "Save as new",
          f"phone playlists: Halloween opens as a screen of its own, named, saved as a copy ({label!r})")
    foot = page.eval_on_selector(".edfoot", "e => [getComputedStyle(e).position, Math.round(e.getBoundingClientRect().bottom)]")
    nav = page.eval_on_selector("#nav", "e => Math.round(e.getBoundingClientRect().top)")
    check(foot[0] == "sticky" and foot[1] <= nav, f"phone playlists: Save stays in reach above the nav ({foot}, nav at {nav})")
    shot(page, "sets-editor", "phone")
    page.fill("#set-name", "Mine")
    page.click("#set-build")
    page.wait_for_selector("#builder.sheet", timeout=5000)
    shot(page, "sets-builder", "phone")
    page.wait_for_function("/^Add [1-9]/.test(document.querySelector('#b-append').textContent)", timeout=30000)
    page.click("#b-append")
    page.wait_for_selector("#builder", state="detached", timeout=5000)
    check(page.input_value("#set-name") == "Mine", f"phone playlists: a typed copy name survives Add by filter ({page.input_value('#set-name')!r})")
    page.click("#set-back")
    page.wait_for_function("location.hash === '#sets'", timeout=5000)
    check(page.is_visible("#sets-list") and page.is_hidden("#set-editor"), "phone playlists: ‹ Playlists goes back to the list")
    # The Library's folders on a phone: a tap opens one, another tap closes it.
    goto_view(page, "library")
    pick_cat(page, "Consoles")
    other = page.evaluate(f"(f => f[f.indexOf('Consoles') - 1])({TREE}.folders.map(f => f.cat))")  # the folder just above
    page.click(f"#lib-list .vdir[data-cat={json.dumps(other)}]")
    page.wait_for_function(f"{TREE}.open.has({json.dumps(other)}) && {TREE}.rows.some(r => r.path?.startsWith('/gifs/' + {json.dumps(other)} + '/'))", timeout=20000)
    check(page.locator("#lib-csel, #lib-cats").count() == 0, f"phone library: a tap on {other!r} opens it beside Consoles, no select or tabs")
    pick_cat(page, "Consoles")
    lh = page.eval_on_selector("#lib-list", "e => Math.round(e.getBoundingClientRect().bottom)")
    nav = page.eval_on_selector("#nav", "e => Math.round(e.getBoundingClientRect().top)")
    check(nav - 120 <= lh <= nav, f"phone library: the list reaches down to the nav ({lh} vs nav {nav})")
    # The Library's Details on a phone: a sheet over the list.
    goto_view(page, "library")
    w = page.eval_on_selector("#lib-search", "e => e.getBoundingClientRect().width")
    check(w >= 150, f"phone library: the search box has room ({w:.0f} px)")
    more = page.eval_on_selector("#lib-r2", "e => e.scrollWidth > e.clientWidth + 2 ? e.classList.contains('more') : null")
    page.eval_on_selector("#lib-r2", "e => { e.scrollLeft = e.scrollWidth; }")
    page.wait_for_timeout(150)
    end = page.eval_on_selector("#lib-r2", "e => [e.classList.contains('more'), e.classList.contains('less')]")
    page.eval_on_selector("#lib-r2", "e => { e.scrollLeft = 0; }")
    check(more is not False and end in ([False, True], [False, False]), f"phone library: the chip row fades the side with more off it (start {more}, end {end})")
    check(not page.is_visible("#lib-side"), "phone library: no Details until a GIF is picked")
    page.click("#lib-list .vrow:not([hidden]) >> nth=0")
    page.wait_for_selector("#lib-side.open #lib-d-title", timeout=10000)
    wait_lit(page, "#lib-panel", "phone details")
    wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check(page.is_visible("#lib-d-close") and wide <= 0, f"phone library: Details open as a sheet ({wide}px over)")
    shot(page, "library-details", "phone")
    page.click("#lib-d-close")
    check(not page.is_visible("#lib-side"), "phone library: the sheet closes")
    # The add menu and Add GIFs' fitting on a phone: sheets, nothing wider than the screen.
    pick_cat(page, "Consoles")
    page.click("#lib-add-btn")
    page.wait_for_selector("#lib-add-menu.sheet #lib-find-online", timeout=5000)
    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
    page.wait_for_timeout(400)
    no_leaks(page, "phone library (add menu)")
    shot(page, "library-add-menu", "phone")
    page.keyboard.press("Escape")
    add_files(page, [fit_fixture()])
    fit_ready(page)
    page.wait_for_timeout(300)
    wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    full = page.eval_on_selector("#fit > .card", "c => c.getBoundingClientRect().width") >= 389
    check(wide <= 0 and full and page.is_visible("#fit-next"), f"phone add gifs: the fitting sheet fills the screen, no horizontal scroll ({wide}px)")
    shot(page, "add-fit", "phone")
    page.evaluate("document.querySelector('#fit').scrollTo(0, 1e6)")
    page.wait_for_timeout(200)
    shot(page, "add-fit-end", "phone")
    page.click("#fit-next")
    page.wait_for_selector("#dl .dl-item", timeout=30000)
    wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check(wide <= 0, f"phone add gifs: then its details, no horizontal scroll ({wide}px)")
    shot(page, "add-details", "phone")
    page.click("#dl-cancel")
    page.context.close()


def enterprise_checks(page: Page, base: str) -> None:
    """A work or school network (802.1X, `opendmd_core::wifi_login`): the
    API's checks; in Settings → Device a WPA2-Ent network in the scan is
    joinable and ticks the login box; Save network sends the username, the
    outer identity and the inner method with the password, and GET
    /api/config returns them but never the password; unticked, the save
    clears the username. The settings are put back after."""
    cfg0 = get_json(base + "/api/config")
    for bad, why in (({"wifi_eap_user": "u" * 129}, "a 129-byte username"),
                     ({"wifi_eap_identity": "a\nb"}, "a two-line identity"),
                     ({"wifi_eap_ttls": "eap"}, "an unknown inner method"),
                     ({"wifi_eap_user": "u", "wifi_pass": "p" * 129}, "a 129-byte password with a username")):
        check(put_status(base, bad) == 400, f"config: {why} is refused (400)")
    check(get_json(base + "/api/config")["wifi_eap_user"] == cfg0["wifi_eap_user"], "config: a refused login saves nothing")
    page.wait_for_selector("#st-nets .chip:has-text('CampusNet')", timeout=5000)
    chip = page.query_selector("#st-nets .chip:has-text('CampusNet')")
    check(not chip.is_disabled() and "work or school login" in chip.inner_text() and page.is_hidden("#st-eap"),
          f"settings: a WPA2-Ent network is joinable and says it needs a login ({chip.inner_text()!r})")
    chip.click()
    check(page.is_checked("#st-eap-on") and page.is_visible("#st-eap") and page.input_value("#st-ssid") == "CampusNet",
          "settings: picking it fills the name and shows the username fields")
    check("accepts any server" in page.inner_text("#st-eap-warn"), "settings: the login says the server certificate is not checked")
    page.fill("#st-eap-user", "ab12@example.edu")
    page.fill("#st-eap-id", "anonymous@example.edu")
    page.select_option("#st-eap-ttls", "pap")
    page.fill("#st-pass", "hunter22")
    page.click("#st-save-net")
    c = wait_config(base, lambda c: c["wifi_eap_user"] == "ab12@example.edu")
    check(c["wifi_ssid"] == "CampusNet" and c["wifi_eap_identity"] == "anonymous@example.edu" and c["wifi_eap_ttls"] == "pap"
          and c["wifi_pass_set"] is True and "wifi_pass" not in c and "hunter22" not in json.dumps(c),
          f"settings: Save network sends the login; /api/config has it, never the password ({ {k: v for k, v in c.items() if k.startswith('wifi')} })")
    page.wait_for_selector("#st-reboot", state="visible", timeout=5000)
    check(page.input_value("#st-pass") == "", "settings: the password field empties after the save, the reboot prompt shows")
    page.uncheck("#st-eap-on")
    check(page.is_hidden("#st-eap"), "settings: unticked, the login fields hide")
    page.click("#st-save-net")
    c = wait_config(base, lambda c: c["wifi_eap_user"] == "")
    check(c["wifi_eap_identity"] == "", "settings: Save network unticked clears the username and the identity")
    put_json(base + "/api/config", {k: cfg0[k] for k in ("wifi_ssid", "wifi_eap_user", "wifi_eap_identity", "wifi_eap_ttls")}
             | {"wifi_pass": "secret"})  # the mock's DEFAULT_SETTINGS
    check(get_json(base + "/api/config")["wifi_ssid"] == cfg0["wifi_ssid"], "settings: the WiFi settings put back")
    # A fresh page: the form (and its reboot prompt) as the saved settings
    # have them again, for the checks after this one.
    page.reload()
    goto_view(page, "settings/wifi")
    page.wait_for_selector("#st-ssid")


def hostname_checks(page: Page, base: str) -> None:
    """A new hostname is live at once: the reply asks for no reboot (a WiFi
    change still does), and Save network says where the display is now —
    from an IP without a link, from a .local address (Chromium resolves
    smoke-*.local to the mock: LOCAL_RULE) with one to the new address,
    which loads; on a clash (status `mdns` <name>-2, faked) the link goes
    there."""
    before = get_json(base + "/api/config")["hostname"]
    id0 = get_json(base + "/api/status").get("id")
    r = put_json(base + "/api/config", {"brightness": get_json(base + "/api/config")["brightness"]})
    check(r.get("reboot_required") is False, f"config: no reboot for a brightness write ({r.get('reboot_required')})")
    r = put_json(base + "/api/config", {"hostname": before + "-x"})
    check(r.get("reboot_required") is False, f"config: a hostname change is live, no reboot_required ({r.get('reboot_required')})")
    st = get_json(base + "/api/status")
    check(st["hostname"] == st["mdns"] == before + "-x", f"status: hostname and mdns are the new name at once ({st['hostname']}, {st['mdns']})")
    check(bool(re.fullmatch(r"[0-9a-hjkmnp-tv-z]{12}", id0 or "")) and st.get("id") == id0,
          f"status: the panel id is one and survives the rename ({id0} -> {st.get('id')})")
    ssid = get_json(base + "/api/config")["wifi_ssid"]
    r = put_json(base + "/api/config", {"wifi_ssid": ssid + "-x"})
    check(r.get("reboot_required") is True, f"config: a WiFi change still replies reboot_required true ({r.get('reboot_required')})")
    put_json(base + "/api/config", {"hostname": before, "wifi_ssid": ssid})
    page.evaluate("async () => { const { app } = await import('./js/state.js'); await app.refreshConfig(); }")
    page.wait_for_function(f"document.querySelector('#st-hostname').value === {json.dumps(before)}", timeout=5000)
    check("WiFi changes need a reboot" in page.inner_text("#st-net") and "name changes" not in page.inner_text("#st-net"),
          "settings: the Network note says only WiFi changes need a reboot")
    page.fill("#st-hostname", before + "-smoke")
    page.click("#st-save-net")
    page.wait_for_selector("#st-moved", state="visible", timeout=5000)
    applying = page.inner_text("#st-moved")
    page.wait_for_function("document.querySelector('#st-moved').textContent.includes('.local')", timeout=15000)
    moved = page.inner_text("#st-moved")
    check("Applying" in applying, f"settings: Save network with a new name says it is being applied first ({applying!r})")
    check(f"{before}-smoke.local" in moved and page.query_selector("#st-goto") is None and page.is_hidden("#st-reboot")
          and get_json(base + "/api/config")["hostname"] == before + "-smoke",
          f"settings: from an IP, Save network with a new name says where it is now, no link, no reboot prompt ({moved!r})")

    # No mDNS (status `mdns` "", as on the setup network): saved, no address.
    page.route(STATUS_RE, lambda route: route.fulfill(json={**get_json(base + "/api/status"), "mdns": ""}))
    page.fill("#st-hostname", before + "-nomdns")
    page.click("#st-save-net")
    page.wait_for_function("document.querySelector('#st-moved').textContent.trim() === 'Saved.'", timeout=15000)
    moved = page.inner_text("#st-moved")
    check(".local" not in moved, f"settings: with no mDNS a new name is saved with no address claimed ({moved!r})")
    page.unroute(STATUS_RE)
    # A later Save network that does not rename hides the notice.
    page.fill("#st-ssid", page.input_value("#st-ssid") + "-x")
    page.click("#st-save-net")
    page.wait_for_selector("#st-reboot", state="visible", timeout=5000)
    check(page.is_hidden("#st-moved"), "settings: a later WiFi-only save hides the name notice and shows the reboot prompt")
    put_json(base + "/api/config", {"wifi_ssid": ssid})
    page.evaluate("document.querySelector('#st-reboot').hidden = true")

    # A name another display has (the mock's --taken): said under the field
    # when it is left, and Save network sends nothing; if the check could
    # not tell (taken null, faked), the device's 409 is explained instead.
    cfg0 = get_json(base + "/api/config")
    puts: list[str] = []
    on_put = lambda r: r.method == "PUT" and "/api/config" in r.url and puts.append(r.url)
    page.on("request", on_put)
    page.fill("#st-hostname", TAKEN_NAME)
    page.dispatch_event("#st-hostname", "change")
    page.wait_for_selector("#st-name-taken:not([hidden])", timeout=10000)
    t = page.inner_text("#st-name-taken")
    check(t == f"Another display on this network ({TAKEN_BY}) is already called “{TAKEN_NAME}”. Pick a different name.",
          f"settings: a taken name is said under the field when it is left ({t!r})")
    page.fill("#st-ssid", cfg0["wifi_ssid"] + "-x")
    page.click("#st-save-net")
    page.wait_for_timeout(1500)
    check(not puts and get_json(base + "/api/config") == cfg0 and page.is_visible("#st-name-taken"),
          f"settings: Save network with a taken name sends nothing ({puts})")
    page.route("**/api/name-check*", lambda r: r.fulfill(json={"name": TAKEN_NAME, "valid": True, "taken": None, "by": None}))
    expected.append("/api/config")  # the 409 is the point
    page.fill("#st-hostname", TAKEN_NAME)
    page.click("#st-save-net")
    page.wait_for_function("document.querySelector('#st-name-taken').textContent.includes('nothing was saved')", timeout=10000)
    page.wait_for_timeout(300)
    expected.remove("/api/config")
    t = page.inner_text("#st-name-taken")
    after = get_json(base + "/api/config")
    check(t == f"“{TAKEN_NAME}” is taken by another display ({TAKEN_BY}); nothing was saved." and len(puts) == 1
          and after["hostname"] == cfg0["hostname"] and after["wifi_ssid"] == cfg0["wifi_ssid"] and page.is_hidden("#st-reboot"),
          f"settings: the device's 409 is explained and neither the name nor the WiFi was saved ({t!r})")
    page.unroute("**/api/name-check*")
    page.remove_listener("request", on_put)
    page.fill("#st-hostname", cfg0["hostname"])
    page.fill("#st-ssid", cfg0["wifi_ssid"])
    page.dispatch_event("#st-hostname", "input")
    check(page.is_hidden("#st-name-taken"), "settings: typing again clears the message")

    port = urllib.parse.urlsplit(base).port
    put_json(base + "/api/config", {"hostname": "smoke-a"})
    lp = page.context.new_page()
    errs: list[str] = []
    lp.on("pageerror", lambda e: errs.append(str(e)))
    lp.goto(f"http://smoke-a.local:{port}/#settings")
    goto_view(lp, "settings/wifi")
    lp.wait_for_function("document.querySelector('#st-hostname').value === 'smoke-a'", timeout=10000)
    lp.fill("#st-hostname", "smoke-b")
    lp.click("#st-save-net")
    lp.wait_for_selector("#st-goto", timeout=15000)
    want = lp.evaluate("location.href").replace("smoke-a.local", "smoke-b.local")
    href = lp.get_attribute("#st-goto", "href")
    check(href == want and "smoke-b.local" in lp.inner_text("#st-moved"),
          f"settings: from a .local address, a link to the new one ({href})")
    lp.click("#st-goto")
    lp.wait_for_url(f"http://smoke-b.local:{port}/**", timeout=10000)
    goto_view(lp, "settings/wifi")
    lp.wait_for_function("document.querySelector('#st-hostname').value === 'smoke-b'", timeout=10000)
    check(True, "settings: the link loads the app at the new address")

    def clash(route):
        # (Asked of the mock by its IP: Playwright's own fetch does not use
        # Chromium's resolver rule.)
        j = get_json(base + "/api/status")
        route.fulfill(json={**j, "mdns": j["hostname"] + "-2"})
    lp.route(STATUS_RE, clash)
    lp.fill("#st-hostname", "smoke-c")
    lp.click("#st-save-net")
    lp.wait_for_function("document.querySelector('#st-goto')?.href.includes('smoke-c')", timeout=15000)
    href = lp.get_attribute("#st-goto", "href")
    check(urllib.parse.urlsplit(href).hostname == "smoke-c-2.local" and "smoke-c-2.local" in lp.inner_text("#st-moved"),
          f"settings: on a clash the link goes to the name mDNS took ({href})")
    lp.unroute(STATUS_RE)
    check(not errs, f"settings: no page errors at the .local addresses ({errs})")
    lp.close()
    put_json(base + "/api/config", {"hostname": before})
    page.evaluate("async () => { const { app } = await import('./js/state.js'); await app.refreshConfig(); }")
    page.evaluate("document.querySelector('#st-moved').hidden = true")


# Chromium resolves these names to the mock, so a page can move to
# <new>.local as on a real network (hostname_checks). Only smoke-*.local:
# a DEVICE=http://<name>.local run still resolves for real.
LOCAL_RULE = "MAP smoke-*.local 127.0.0.1"


STATUS_RE = re.compile(r"/api/status(\?|$)")


def refresh_app(page: Page) -> None:
    page.evaluate("async () => { const { app } = await import('./js/state.js'); await app.refreshStatus(); await app.refreshConfig(); }")


def names_checks(page: Page, base: str) -> None:
    """The display's name: PUT /api/config lowercases and validates it
    (opendmd_core::hostname::valid); status `mdns` is the name mDNS answers
    to, and when it differs (another display had the name: faked here)
    Settings → About and the setup page say where this one is. The setup
    page's Display name is prefilled, checked, and saved with the WiFi."""
    before = get_json(base + "/api/config")["hostname"]
    for bad in ("Bad Name", "-rig", "rig-", "a" * 33, "rig.two"):
        check(put_status(base, {"hostname": bad}) == 400, f"config: hostname {bad!r} refused (400)")
    put_json(base + "/api/config", {"hostname": " Rig-Two "})
    check(get_json(base + "/api/config")["hostname"] == "rig-two", "config: hostname trimmed and lowercased (rig-two)")
    put_json(base + "/api/config", {"hostname": before})
    name_taken_checks(base)
    st = get_json(base + "/api/status")
    check(st.get("mdns") == st["hostname"], f"status: mdns is the hostname with no clash ({st.get('mdns')})")
    label = page.inner_text("#view-settings label:has(#st-hostname)")
    check("Display name" in label and ".local" in page.inner_text("#st-net"), f"settings: the field is called Display name ({label!r})")

    def clash(route):
        r = route.fetch()
        j = r.json()
        route.fulfill(response=r, json={**j, "mdns": j["hostname"] + "-2"})
    page.route(STATUS_RE, clash)
    goto_view(page, "settings/about")
    refresh_app(page)
    page.wait_for_selector("#st-mdns", timeout=5000)
    about = page.inner_text("#st-about")
    check(f"{before}-2.local" in about and f"“{before}”" in page.inner_text("#st-mdns"),
          f"settings: About shows the real address and why ({about!r})")
    shot(page, "settings-mdns-clash", "laptop")
    page.unroute(STATUS_RE)
    refresh_app(page)
    page.wait_for_selector("#st-mdns", state="detached", timeout=5000)
    goto_view(page, "settings/wifi")

    # The setup page (/setup): its own tab, the API answered for real
    # except the save and the reboot, which are caught.
    sp = page.context.new_page()
    sp.route(STATUS_RE, clash)
    sent: list[dict] = []

    def save(route):
        if route.request.method == "PUT":
            sent.append(json.loads(route.request.post_data or "{}"))
            route.fulfill(status=200, json={"ok": True, "reboot_required": True})
        else:
            route.continue_()
    sp.route("**/api/config", save)
    sp.route("**/api/reboot", lambda r: r.fulfill(status=200, json={"ok": True, "rebooting": True}))
    sp.goto(base + "/setup")
    sp.wait_for_function(f"document.querySelector('#host').value === {json.dumps(before)}", timeout=10000)
    check(f"http://{before}.local/" in sp.inner_text("#hosturl"), "setup: Display name prefilled with the hostname, its address shown")
    sp.wait_for_selector("#hostnote", state="visible", timeout=10000)
    check(f"{before}-2.local" in sp.inner_text("#hostnote"), "setup: a name clash is explained under the field")
    sp.fill("#ssid", "SmokeNet")
    sp.fill("#host", "Bad Name")
    sp.click("#savewifi")
    check("display name" in sp.inner_text("#wifimsg") and not sent, "setup: a bad name is refused before anything is sent")
    sp.fill("#host", "Rig-Two")
    check(sp.inner_text("#hosturl") == "http://rig-two.local/", "setup: the address follows the name as typed")
    sp.click("#savewifi")
    sp.wait_for_function("document.querySelector('#wifimsg').textContent.startsWith('Saved')", timeout=5000)
    personal = {"wifi_eap_user": "", "wifi_eap_identity": ""}
    check(sent == [{"wifi_ssid": "SmokeNet", "hostname": "rig-two"} | personal] and "http://rig-two.local/" in sp.inner_text("#wifimsg"),
          f"setup: Connect saves the name with the WiFi (no work or school login) and says where to go next ({sent})")
    shot(sp, "setup-name", "laptop")
    # A work or school network (802.1X): picking it shows the login fields;
    # Connect without a username is refused, with one it sends the login.
    sp.wait_for_selector("#nets button:has-text('CampusNet')", timeout=10000)
    check(sp.is_hidden("#entbox"), "setup: the login fields are hidden for a network with a password alone")
    sp.click("#nets button:has-text('CampusNet')")
    check(sp.is_visible("#entbox") and sp.is_checked("#ent") and sp.input_value("#ssid") == "CampusNet"
          and "work or school login" in sp.inner_text("#nets button:has-text('CampusNet')"),
          "setup: picking a WPA2-Ent network ticks the work or school login and shows its fields")
    check("accepts any server" in sp.inner_text("#entwarn"), "setup: the login says the server certificate is not checked")
    sent.clear()
    sp.click("#savewifi")
    check(not sent and "username" in sp.inner_text("#wifimsg"), "setup: Connect with the login ticked but no username is refused, nothing sent")
    sp.fill("#euser", "ab12@example.edu")
    sp.fill("#eid", "anonymous@example.edu")
    sp.select_option("#ettls", "pap")
    sp.fill("#pass", "hunter22")
    sp.click("#savewifi")
    sp.wait_for_function("document.querySelector('#wifimsg').textContent.startsWith('Saved')", timeout=5000)
    check(sent == [{"wifi_ssid": "CampusNet", "hostname": "rig-two", "wifi_pass": "hunter22", "wifi_eap_user": "ab12@example.edu",
                    "wifi_eap_identity": "anonymous@example.edu", "wifi_eap_ttls": "pap"}],
          f"setup: Connect sends the work or school login with the password ({sent})")
    shot(sp, "setup-enterprise", "laptop")
    sp.click("#nets button:has-text('MockNet')")
    check(sp.is_hidden("#entbox") and not sp.is_checked("#ent"), "setup: picking a password-only network unticks the login")
    # A name another device answers to: the mock's real 409, nothing saved.
    sp.unroute("**/api/config")
    cfg = get_json(base + "/api/config")
    sp.fill("#host", TAKEN_NAME)
    sp.click("#savewifi")
    sp.wait_for_function("document.querySelector('#wifimsg').textContent.startsWith('Another display')", timeout=10000)
    after = get_json(base + "/api/config")
    check(f"“{TAKEN_NAME}”" in sp.inner_text("#wifimsg") and after["wifi_ssid"] == cfg["wifi_ssid"] and after["hostname"] == before,
          f"setup: a taken name (409) says so, nothing saved ({sp.inner_text('#wifimsg')!r})")
    sp.close()


# A name the mock says another device answers to (mock-device.py --taken's
# default).
TAKEN_NAME, TAKEN_BY = "other-display", "192.0.2.42"


def name_taken_checks(base: str) -> None:
    """GET /api/name-check answers {name, valid, taken, by} (the name
    trimmed and lowercased; taken null for an invalid name; the current
    name never taken), and PUT /api/config refuses a hostname another device
    answers to: 409 "name taken: …" with name and by, nothing saved, the
    rest of the patch included. API-level only (no Settings selectors)."""
    def nc(name: str) -> dict:
        return get_json(base + "/api/name-check?name=" + urllib.parse.quote(name))
    cfg = get_json(base + "/api/config")
    r = nc(" Other-Display ")
    check(r == {"name": TAKEN_NAME, "valid": True, "taken": True, "by": TAKEN_BY},
          f"name-check: a name another device answers to is taken, by its address ({r})")
    r = nc("smoke-free")
    check(r == {"name": "smoke-free", "valid": True, "taken": False, "by": None}, f"name-check: a free name ({r})")
    r = nc("bad.name")
    check(r == {"name": "bad.name", "valid": False, "taken": None, "by": None}, f"name-check: an invalid name, not asked ({r})")
    r = nc(cfg["hostname"])
    check(r["valid"] and r["taken"] is False, f"name-check: the display's own name is not taken ({r})")
    try:
        get_json(base + "/api/name-check")
        code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    check(code == 400, f"name-check: no name= is a 400 ({code})")
    bright = 33 if cfg["brightness"] != 33 else 34
    try:
        put_json(base + "/api/config", {"hostname": TAKEN_NAME, "brightness": bright})
        code, body = 200, {}
    except urllib.error.HTTPError as e:
        code, body = e.code, json.load(e)
    after = get_json(base + "/api/config")
    check(code == 409 and body.get("error", "").startswith("name taken") and body.get("by") == TAKEN_BY
          and body.get("name") == TAKEN_NAME,
          f"config: a taken hostname is a 409 NAME_TAKEN with name and by ({code} {body})")
    check(after["hostname"] == cfg["hostname"] and after["brightness"] == cfg["brightness"],
          f"config: nothing of a refused patch saved ({after['hostname']}, {after['brightness']})")
    # Re-saving the current name is never refused (not asked).
    check(put_status(base, {"hostname": cfg["hostname"]}) == 200, "config: re-saving the current name is fine")


def platform_checks(page: Page, base: str) -> None:
    """Settings → Playback's platform chips (the playlist's platforms with
    their counts, "All" when none is picked) save as tapped; a filter that
    would leave the playlist empty is refused (400, nothing saved), alone
    or with a set; and Now explains an empty playlist, with Clear filter."""
    cfg = get_json(base + "/api/config")
    check(cfg["platforms"] == "" and cfg["set"] == "", f"platforms: start from All files, no filter ({cfg['platforms']!r})")
    goto_view(page, "settings/play")
    total = get_json(base + "/api/status")["entries"]
    page.wait_for_function("/^All( \\(\\d+\\)| platforms)$/.test(document.querySelector('#st-plat-val').textContent)", timeout=30000)
    check(page.locator("#st-plats").count() == 0 and page.locator("#st-platforms").count() == 0,
          f"settings: platforms are one row, '{page.inner_text('#st-plat-val')}', no chips until Choose…")
    page.click("#st-plat-btn")
    page.wait_for_selector("#st-plat-sheet #st-plats [data-platform='SNES']", timeout=30000)
    check(page.is_disabled("#st-plat-only"), "settings: the platform sheet opens with nothing picked, Only these disabled")
    check(page.evaluate("document.activeElement.id") == "st-plat-q", "settings: the focus moves into the sheet (its search box)")
    page.keyboard.press("Escape")
    check(page.locator("#st-plat-sheet").count() == 0 and page.evaluate("document.activeElement.id") == "st-plat-btn",
          "settings: Escape closes the sheet and gives the focus back to Choose…")
    page.click("#st-plat-btn")
    page.wait_for_selector("#st-plat-sheet", timeout=5000)
    goto_view(page, "now")
    check(page.locator("#st-plat-sheet").count() == 0, "settings: a sheet does not outlive its view (closed on the way to Now)")
    goto_view(page, "settings/play")
    page.click("#st-plat-btn")
    page.wait_for_selector("#st-plat-sheet #st-plats [data-platform='SNES']", timeout=30000)
    counts = page.eval_on_selector_all("#st-plats .chip[data-platform]", "els => els.map(e => +e.querySelector('small').textContent.replace(/,/g, ''))")
    more = page.locator("#st-plat-more").count()
    check(counts == sorted(counts, reverse=True) and (not more or min(counts) >= 5),
          f"settings: chips most first, those under 5 behind +N more ({counts}, more {more})")
    if more:
        page.click("#st-plat-more")
        check(page.locator("#st-plat-more").count() == 0, "settings: +N more shows the rest")
    page.fill("#st-plat-q", "sn")
    shown = page.eval_on_selector_all("#st-plats .chip[data-platform]", "els => els.map(e => e.dataset.platform)")
    check("SNES" in shown and "MD" not in shown, f"settings: the sheet's search narrows the chips ({shown})")
    page.click("#st-plats [data-platform='SNES']")
    page.fill("#st-plat-q", "")
    page.click("#st-plats [data-platform='MD']")
    shot(page, "settings-platforms", "laptop")
    check(get_json(base + "/api/config")["platforms"] == "" and page.inner_text("#st-plat-only") == "Only these (2)",
          "settings: nothing saved until Only these")
    page.click("#st-plat-only")
    c = wait_config(base, lambda c: set(c["platforms"].split(",")) == {"SNES", "MD"})
    check(set(c["platforms"].split(",")) == {"SNES", "MD"} and page.locator("#st-plat-sheet").count() == 0,
          f"settings: Only these saves SNES and MD and closes the sheet ({c['platforms']!r})")
    page.wait_for_function("document.querySelector('#st-plat-val').textContent === 'Super Nintendo, Mega Drive'", timeout=5000)
    check(True, "settings: the row names them, by name")
    entries = get_json(base + "/api/status")["entries"]
    check(0 < entries < total, f"platforms: MD,SNES plays some of the playlist ({entries} of {total})")
    # Refused: the filter alone, and with a set; nothing saved.
    try:
        put_json(base + "/api/config", {"platforms": "Loo"})
        code, msg = 200, ""
    except urllib.error.HTTPError as e:
        code, msg = e.code, json.load(e).get("error", "")
    after = get_json(base + "/api/config")
    check(code == 400 and '"Loo"' in msg and set(after["platforms"].split(",")) == {"SNES", "MD"}
          and get_json(base + "/api/status")["entries"] == entries,
          f"config: platforms Loo (nothing would play) is a 400 naming it, nothing saved ({code} {msg!r})")
    check(put_status(base, {"platforms": "Loo", "set": "filelist.xmas", "brightness": 33}) == 400
          and get_json(base + "/api/config")["set"] == "" and get_json(base + "/api/config")["brightness"] != 33,
          "config: Loo with a set change is refused too, nothing of the patch saved")
    page.click("#st-plat-btn")
    page.wait_for_selector("#st-plats [data-platform='MD'].on", timeout=10000)
    page.click("#st-plat-all")
    c = wait_config(base, lambda c: c["platforms"] == "")
    check(c["platforms"] == "", "settings: All platforms clears the filter")
    # Now, with nothing to play under a filter (faked: the firmware refuses
    # to get there, but a filter saved by older firmware can).
    goto_view(page, "now")

    def empty(route):
        r = route.fetch()
        j = r.json()
        route.fulfill(response=r, json={**j, "entries": 0, "index_state": "unavailable",
                                        "now_playing": {**j["now_playing"], "path": "", "title": "", "ordinal": 0}})
    page.route(STATUS_RE, empty)
    page.evaluate("async () => { const { app } = await import('./js/state.js'); app.config.platforms = 'Loo'; }")
    page.wait_for_function("document.querySelector('#now-title').textContent.includes('platform filter (Loo)')", timeout=5000)
    check(page.is_visible("#now-unfilter"), "now: an empty playlist names the platform filter, with Clear filter")
    shot(page, "now-empty-filter", "laptop")
    page.click("#now-unfilter")
    page.wait_for_function("document.querySelector('#now-title').textContent.includes('playlist is empty')", timeout=5000)
    check(page.is_hidden("#now-unfilter"), "now: Clear filter clears it (the message says the playlist is empty)")
    page.unroute(STATUS_RE)

    # No card: "No card" once a mount attempt has failed, nothing claimed
    # while the card is still being mounted at boot.
    def nocard(sd):
        def f(route):
            r = route.fetch()
            j = r.json()
            route.fulfill(response=r, json={**j, "entries": 0, "index_state": "unavailable", "sd": {**j["sd"], **sd},
                                            "now_playing": {**j["now_playing"], "path": "", "title": "", "ordinal": 0}})
        return f
    page.route(STATUS_RE, nocard({"mounted": False, "readable": False, "attempts": 0, "error": None}))
    page.wait_for_function("document.querySelector('#now-title').textContent === 'Nothing playing'", timeout=5000)
    check(True, "now: no card claimed while the card is still mounting (no attempt yet)")
    page.unroute(STATUS_RE)
    page.route(STATUS_RE, nocard({"mounted": False, "readable": False, "attempts": 2,
                                  "error": "no card, or card init failed: ESP_ERR_TIMEOUT"}))
    page.wait_for_function("document.querySelector('#now-title').textContent === 'No card'", timeout=5000)
    check(page.is_hidden("#now-unfilter") and page.is_hidden("#now-sd"), "now: a failed mount says No card (no card line)")
    page.unroute(STATUS_RE)
    # No card answering since a restart that kept its power (`sd.stuck`, firmware
    # sd_check::NOT_ANSWERING): the device's words, plainly, and no Format card button.
    stuck = "No card found. If a card is in, unplug the power for 10 seconds, then plug it back in."
    page.route(STATUS_RE, nocard({"mounted": False, "readable": False, "attempts": 8, "stuck": True, "error": stuck}))
    page.wait_for_selector("#now-sd:not([hidden])", timeout=5000)
    check(page.inner_text("#now-sd-text") == stuck and page.is_hidden("#now-format")
          and page.inner_text("#now-title") == "No card",
          f"now: no card answering says to check for one, else cut the power, no Format ({page.inner_text('#now-sd-text')!r})")
    page.unroute(STATUS_RE)
    page.wait_for_function("!['No card', 'Nothing playing'].includes(document.querySelector('#now-title').textContent)", timeout=10000)
    page.wait_for_selector("#now-sd", state="hidden", timeout=5000)
    check(True, "now: the card line goes once the card is back")
    check(True, "now: playing again once status has entries")
    goto_view(page, "settings/advanced")
    page.wait_for_selector("#st-facts dt")


def put_www(base: str, body: bytes) -> tuple[int, dict | None]:
    req = urllib.request.Request(base + "/api/www", data=body, method="PUT",
                                 headers={"Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, None


def www_mock_checks(page: Page, base: str, version: str) -> None:
    """GET/PUT /api/www against the mock; the OTA card is gone."""
    w = get_json(base + "/api/www")
    check(sorted(w) == ["bytes", "entries", "error", "ok", "staged", "version"] and w["ok"] and w["version"] == version
          and w["entries"] > 10 and w["staged"] is None, f"web app: GET /api/www {w}")
    st = get_json(base + "/api/status")
    check(st.get("www") == w and st.get("www_version") == version, "web app: /api/status carries www and www_version")
    pack = REPO / "opendmd-web" / "www.pack"
    unsigned = pack.read_bytes()
    good = signed_www(unsigned)
    forged = bytearray(good)
    forged[100] ^= 1  # a changed byte, its CRC made to match: only the signature tells
    forged[12:16] = zlib.crc32(bytes(forged[64:])).to_bytes(4, "little")
    for body, want in ((unsigned, 422), (bytes(forged), 422)):
        code, reply = put_www(base, body)
        check(code == want and get_json(base + "/api/www")["staged"] is None,
              f"web app: PUT /api/www of an {'unsigned' if body is unsigned else 'altered'} pack -> {code} (refused, nothing staged)")
    for body, want in ((good, 200), (b"not a pack at all", 400)):
        code, reply = put_www(base, body)
        check(code == want, f"web app: PUT /api/www ({len(body):,} B) -> {code}")
        if want == 200:
            check(reply is not None and reply.get("staged") is True and get_json(base + "/api/www")["staged"] is True,
                  f"web app: PUT /api/www with a card replies staged true, and GET /api/www keeps it ({reply})")
        else:
            check(get_json(base + "/api/www")["staged"] is None,
                  "web app: a PUT refused at its header leaves staged null (it describes the last attempt)")


def post_code(url: str, obj) -> tuple[int, dict | None]:
    """A JSON POST's status and body, errors included."""
    req = urllib.request.Request(url, data=json.dumps(obj).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, None


def sd_unreadable_pass(browser) -> None:
    """`mock-device.py --sd unreadable`: a card that mounts but cannot be
    read (exFAT). Status says so, the Now page names it, nothing is staged;
    then Now's "Format card…" dialog formats it and the card reads, and a
    second format is refused (409: only an unreadable card is formatted)."""
    proc, base = start_mock(["--root", str(CARD), "--sd", "unreadable", "--ota-pub", str(www_key()[1])])
    errors: list[str] = []
    try:
        print(f"\n== mock device with an unreadable card at {base}")
        sd = get_json(base + "/api/status")["sd"]
        check(sd["mounted"] is True and sd["readable"] is False and "FAT32" in (sd["error"] or "")
              and "32 GB" not in sd["error"] and sd["formatting"] is False,
              f"unreadable card: status sd {{mounted: true, readable: false, error, formatting: false}} ({sd})")
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/")
        page.wait_for_selector("#now-sd:not([hidden])", timeout=20000)
        check(page.is_visible("#now-sd") and page.is_visible("#now-format"),
              "unreadable card: Now shows the card line and Format card…")
        goto_view(page, "settings/advanced")
        page.wait_for_function("[...document.querySelectorAll('#st-facts dt')].some(e => e.textContent === 'Card')", timeout=20000)
        card = page.evaluate("() => { const dt = [...document.querySelectorAll('#st-facts dt')].find(e => e.textContent === 'Card');"
                             " const dd = dt.nextElementSibling; return [dd.textContent, dd.classList.contains('bad')]; }")
        check(card == ["Not readable: needs FAT32", True], f"unreadable card: Settings › Device's Card line says so, in red ({card})")
        goto_view(page, "now")
        shot(page, "now-sd-unreadable", "laptop")
        code, reply = put_www(base, signed_www((REPO / "opendmd-web" / "www.pack").read_bytes()))
        check(code == 503 and get_json(base + "/api/www")["ok"],
              f"unreadable card: PUT /api/www is a 503 (staged on the card or not at all), the web app as it was ({code})")
        code, reply = post_code(base + "/api/card/format", {})
        check(code == 400, f"card format: no confirm is a 400 ({code} {reply})")
        # The dialog: Cancel changes nothing.
        page.click("#now-format")
        page.wait_for_selector("#fmt-dlg", state="visible", timeout=5000)
        text = page.inner_text("#fmt-dlg")
        check("Everything on it is erased" in text and "exFAT" in text and "FAT32" in text,
              f"card format: the dialog warns and explains ({text!r})")
        check(page.evaluate("() => document.querySelector('#fmt-go').classList.contains('danger')"),
              "card format: the destructive button is red (.danger)")
        shot(page, "card-format-dialog", "laptop")
        page.click("#fmt-close")
        page.wait_for_selector("#fmt-dlg", state="detached", timeout=5000)
        check(get_json(base + "/api/status")["sd"]["readable"] is False, "card format: Cancel leaves the card alone")
        # Format: progress, then the card reads.
        page.click("#now-format")
        page.click("#fmt-go")
        page.wait_for_function("document.querySelector('#fmt-msg')?.textContent.startsWith('Formatting')", timeout=5000)
        check(page.is_visible("#fmt-prog") and page.is_disabled("#fmt-close"), "card format: progress shown, the dialog held open")
        busy = get_json(base + "/api/status")["sd"]
        check(busy["formatting"] is True, f"card format: status sd.formatting while it runs ({busy})")
        code, reply = post_code(base + "/api/card/format", {"confirm": True})
        check(code == 409 and "already" in (reply or {}).get("error", ""), f"card format: a second one while running is a 409 ({code} {reply})")
        page.wait_for_function("document.querySelector('#fmt-msg')?.textContent.startsWith('Done')", timeout=20000)
        shot(page, "card-format-done", "laptop")
        sd = get_json(base + "/api/status")["sd"]
        check(sd["readable"] is True and sd["formatting"] is False and sd["format_error"] is None,
              f"card format: the card reads afterwards ({sd})")
        page.click("#fmt-close")
        page.wait_for_selector("#now-sd", state="hidden", timeout=5000)
        code, reply = post_code(base + "/api/card/format", {"confirm": True})
        check(code == 409 and "can be read" in (reply or {}).get("error", ""),
              f"card format: a readable card is a 409 ({code} {reply})")
        page.context.close()
    finally:
        proc.terminate()
    report_errors("mock (unreadable card)", errors)


def power_safe_pass(browser) -> None:
    """`mock-device.py --power-safe`: an ESP32-S3 whose brownout-loop guard
    left the panel off (reset_note "power-safe: ..."): one banner above the
    views saying the power supply kept dipping."""
    proc, base = start_mock(["--root", str(CARD), "--power-safe"])
    errors: list[str] = []
    try:
        print(f"\n== mock device in power-safe at {base}")
        st = get_json(base + "/api/status")
        check((st.get("reset_note") or "").startswith("power-safe:") and st.get("scan") is None,
              f"power-safe: status reset_note the power-safe note, scan null ({st.get('reset_note')!r})")
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/")
        page.wait_for_selector("#powersafe", state="visible", timeout=20000)
        text = page.inner_text("#powersafe")
        check("power supply kept dipping" in text and "5 V" in text and "power-safe" not in text,
              f"power-safe: the banner says the power supply kept dipping, in plain words ({text!r})")
        goto_view(page, "settings/advanced")
        check(page.is_visible("#powersafe"), "power-safe: the banner stays over every view")
        shot(page, "power-safe-banner", "laptop")
        page.context.close()
    finally:
        proc.terminate()
    report_errors("mock (power-safe)", errors)


def sd_slowed_pass(browser) -> None:
    """`mock-device.py --sd slowed`: Settings › Device's Card speed."""
    proc, base = start_mock(["--root", str(CARD), "--sd", "slowed"])
    errors: list[str] = []
    try:
        print(f"\n== mock device with a slowed card at {base}")
        sd = get_json(base + "/api/status")["sd"]
        check(sd["clock_khz"] == 20000 and sd["fallback"] is True and sd["slowdowns"] == 1 and sd["probe"] == "slowed",
              f"slowed card: status sd 20 MHz, fallback, slowdowns 1, probe slowed ({sd})")
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/")
        goto_view(page, "settings/advanced")
        page.wait_for_selector("#st-cs:not([hidden])", timeout=20000)
        check(page.query_selector("#powersafe") is None, "power-safe: no banner on a device that is not")
        check(page.is_visible("#st-cs") and page.input_value("#st-card-speed") == "fast",
              "card speed: the group is shown, Fast selected")
        card = lambda: page.evaluate("() => { const dt = [...document.querySelectorAll('#st-facts dt')].find(e => e.textContent === 'Card');"
                                     " return dt && dt.nextElementSibling.textContent; }")
        page.wait_for_function("document.querySelector('#st-card-slow') && !document.querySelector('#st-card-slow').hidden", timeout=20000)
        check("· Safe speed" in (card() or ""), f"card speed: the Card fact says Safe speed ({card()!r})")
        check("runs at Safe" in page.inner_text("#st-card-slow"), "card speed: the slowed-from-Fast line is shown")
        shot(page, "card-speed-slowed", "laptop")
        page.click("#st-card-full")
        page.wait_for_selector("#st-card-slow", state="hidden", timeout=10000)
        page.wait_for_function("[...document.querySelectorAll('#st-facts dt')].some(e => e.textContent === 'Card' && e.nextElementSibling.textContent.includes('Fast speed'))", timeout=10000)
        sd = get_json(base + "/api/status")["sd"]
        check(sd["clock_khz"] == 40000 and sd["fallback"] is False and "Fast speed" in card(),
              f"card speed: Try Fast again clears the slow line, Card reads Fast speed ({card()!r}, {sd})")
        # The select: Safe and Fast (full is API-only).
        check(page.evaluate("[...document.querySelectorAll('#st-card-speed option')].map(o => o.value).join()") == "safe,fast",
              "card speed: the select offers Safe and Fast only")
        def pick(v: str, n: int) -> None:
            page.select_option("#st-card-speed", v)
            page.wait_for_function(f"+document.querySelector('#st-cs h3 .tick').dataset.n >= {n}", timeout=10000)
        pick("safe", 1)
        check(page.text_content("#st-cs h3 .tick") == "Saved ✓", "card speed: Safe shows Saved ✓")
        cfg = get_json(base + "/api/config")
        sd = get_json(base + "/api/status")["sd"]
        check(cfg["card_speed"] == "safe" and sd["clock_khz"] == 20000 and sd["fallback"] is False,
              f"card speed: Safe saved, 20 MHz without fallback ({cfg['card_speed']}, {sd})")
        check("Plenty fast" in page.text_content("#st-cs-cap") and not page.evaluate("document.querySelector('#st-cs-cap').classList.contains('bad')"),
              f"card speed: the Safe caption ({page.text_content('#st-cs-cap')!r})")
        code, reply = post_code(base + "/api/card/full-speed", {})
        check(code == 409 and "card_speed is safe" in (reply or {}).get("error", ""), f"card speed: full-speed with Safe is a 409 ({code} {reply})")
        pick("fast", 2)
        sd = get_json(base + "/api/status")["sd"]
        check(get_json(base + "/api/config")["card_speed"] == "fast" and sd["clock_khz"] == 40000 and sd["fallback"] is False
              and "wrong data" in page.text_content("#st-cs-cap") and page.is_hidden("#st-card-slow"),
              f"card speed: Fast saved, 40 MHz, its caution, no slow line ({sd})")
        def put(v: str):
            req = urllib.request.Request(base + "/api/config", data=json.dumps({"card_speed": v}).encode(), method="PUT",
                                         headers={"Content-Type": "application/json"})
            try:
                return 200, json.load(urllib.request.urlopen(req, timeout=30))
            except urllib.error.HTTPError as e:
                return e.code, json.load(e)
        code, reply = put("full")
        check(code == 200 and get_json(base + "/api/config")["card_speed"] == "full" and get_json(base + "/api/status")["sd"]["clock_khz"] == 40000,
              f"card speed: full (API only) saved, 40 MHz ({code} {reply})")
        code, reply = put("auto")
        check(code == 400 and reply.get("error") == "card_speed must be safe, fast or full", f"card speed: auto (gone) is a 400 ({code} {reply})")
        put("safe")
        page.context.close()
    finally:
        proc.terminate()
    report_errors("mock (slowed card)", errors)


def pack_files(www: Path) -> dict[str, tuple[Path, bool]]:
    """What `opendmd-pack www` puts in the pack, by served path: `<file>.gz`
    where there is one (gzip), else the file. version.txt is not packed."""
    out = {}
    for p in sorted(www.rglob("*")):
        rel = p.relative_to(www).as_posix()
        if not p.is_file() or p.name.startswith(".") or p.suffix == ".gz" or rel == "version.txt":
            continue
        gz = p.with_name(p.name + ".gz")
        out[rel] = (gz, True) if gz.exists() else (p, False)
    return out


def device_flash_ui(browser, device: str, errors: list[str]) -> None:
    """The web app straight from the device's flash (no proxy)."""
    print(f"\n== real device {device}: the web app from its flash pack")
    local = (REPO / "opendmd-web" / "www" / "version.txt").read_text().strip()
    st0 = get_json(device + "/api/status")
    w = get_json(device + "/api/www")
    check(w.get("ok") is True and w.get("version") and w.get("entries", 0) > 10,
          f"device web app: GET /api/www {w}")
    check(st0.get("www", {}).get("version") == w.get("version") and st0.get("www_version") == w.get("version"),
          f"device web app: /api/status www_version {st0.get('www_version')}")
    files = pack_files(REPO / "opendmd-web" / "www-panel")
    if w.get("version") == local:
        check(w.get("entries") == len(files), f"device web app: {w.get('entries')} entries, the local build has {len(files)}")
        t0, same, total = time.time(), 0, 0
        for rel, (src, gz) in files.items():
            req = urllib.request.Request(f"{device}/{urllib.parse.quote(rel)}")
            with urllib.request.urlopen(req, timeout=30) as r:
                body, enc, clen = r.read(), r.headers.get("Content-Encoding"), r.headers.get("Content-Length")
            ok = body == src.read_bytes() and (enc == "gzip") == gz and clen == str(len(body))
            same += ok
            total += len(body)
            if not ok:
                check(False, f"device web app: /{rel} differs from the pack ({len(body)} B, encoding {enc})")
        dt = time.time() - t0
        check(same == len(files), f"device web app: {same}/{len(files)} files byte-identical to the pack "
                                  f"({total:,} B in {dt:.1f} s, {total / 1024 / max(dt, 1e-3):.0f} KB/s)")
        with urllib.request.urlopen(f"{device}/www/index.html", timeout=30) as r:
            check(r.read() == files["index.html"][0].read_bytes(), "device web app: /www/index.html is the same file")
    else:
        print(f"  (the device's pack is '{w.get('version')}', this build is '{local}': byte comparison skipped)")
    page = new_page(browser, "laptop", errors)
    t0 = time.time()
    page.goto(device + "/")
    page.wait_for_function("document.querySelector('#now-path') && document.querySelector('#now-path').textContent.startsWith('/')",
                           timeout=30000)
    check(page.locator("#now-skip").count() == 1,
          f"device web app: the page from flash renders the Now view ({time.time() - t0:.1f} s)")
    wait_lit(page, "#now-panel", "device web app", 40)
    goto_view(page, "settings/about")
    page.wait_for_selector("#st-about dt", timeout=20000)
    check(w.get("version", "?") in page.inner_text("#st-about"), "device web app: Settings shows the pack's version")
    page.context.close()
    st1 = get_json(device + "/api/status")
    print(f"  device across the flash-UI checks: misses {st0['deadline_misses']} -> {st1['deadline_misses']} "
          f"(>=5 ms steady {st1['misses'].get('steady', '-')}, switch {st1['misses'].get('switch', '-')}), "
          f"worst {st1['worst_lateness_ms']} ms, heap free {st1['heap']['free']} floor {st0['heap']['floor']} -> {st1['heap']['floor']}")


def device_pass(browser, device: str) -> None:
    errors: list[str] = []
    device_flash_ui(browser, device, errors)
    proc, base = start_mock(["--proxy", device])
    try:
        print(f"\n== real device {device} via local proxy {base} (read-mostly)")
        try:
            user_names.update(e["name"][:-4] for e in get_json(base + "/api/files?dir=/sets")["entries"]
                              if e["name"].endswith(".txt"))
        except Exception:  # noqa: BLE001 - no /sets on the card
            pass
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/")
        page.wait_for_function("document.querySelector('#now-path') && document.querySelector('#now-path').textContent.startsWith('/')", timeout=30000)
        check(page.locator("#now-skip").count() == 1, "device now: the view renders")
        wait_lit(page, "#now-panel", "device now", 40)
        st0 = get_json(base + "/api/status")
        check(all(k in st0["now_playing"] for k in ("elapsed_ms", "frame")) and "t_ms" in st0,
              "device now: status has now_playing.elapsed_ms/frame and t_ms")
        secs = float(os.environ.get("DRIFT_S", "60"))
        drifts, rtts = drift_stats(page, secs)
        st1 = get_json(base + "/api/status")
        print("  " + summarise(f"device drift over {secs:.0f} s", drifts, rtts))
        print(f"  device over that minute: misses {st0['deadline_misses']} -> {st1['deadline_misses']} "
              f"(>=5 ms steady {st1['misses'].get('steady', '-')}, switch {st1['misses'].get('switch', '-')}), "
              f"worst {st1['worst_lateness_ms']} ms, files {st0['gifs_started']} -> {st1['gifs_started']}")
        check(len(drifts) > secs, f"device now: the preview kept syncing ({len(drifts)} syncs)")
        no_leaks(page, "device now")
        shot(page, "device-now", "laptop")
        open_library(page, exact=False)
        send_from_library(page, base, "device library")
        shot(page, "device-library", "laptop")
        # Smooth motion, read only: the control for a candidate (on or off,
        # whatever the card's list says; nothing is switched here).
        state = preview_in_library(page, SMOOTH_ON)
        check(state in ("on", "off") and page.locator("#lib-smooth").is_visible(),
              f"device smooth: shown for {SMOOTH_ON} ({state}, analysis {page.get_attribute('#lib-smooth', 'data-analyse-ms')} ms)")
        # A preview of a GIF that has a prepared copy: fetched from the copy.
        t0 = time.time()
        copies = get_json(base + "/api/cache/list")["paths"]
        list_s = time.time() - t0
        check(len(copies) > 0, f"device cache: /api/cache/list {len(copies)} copies in {list_s:.1f} s")
        pick = next((c for c in copies if c.count("/") == 4), None)
        if pick:
            _, _, cat, _, name = pick.split("/")
            gif = f"/gifs/{cat}/{name[:-4]}.gif"
            reqs: list[tuple[str, int]] = []
            page.on("response", lambda r: reqs.append((urllib.parse.unquote(r.url), r.status)))
            goto_view(page, "library")
            pick_cat(page, cat)
            page.wait_for_function("/ of | shown/.test(document.querySelector('#lib-count').textContent)", timeout=60000)
            for chip in page.query_selector_all("#lib-chips .chip.on"):
                chip.click()
            page.fill("#lib-search", name[:-4])
            page.wait_for_timeout(500)
            page.click(f"#lib-list .vrow:not([hidden]) >> nth=0")
            page.wait_for_function(f"(document.querySelector('#lib-cap').dataset.shown || '').endsWith({json.dumps(name[:-4] + '.gif')})", timeout=40000)
            wait_lit(page, "#lib-panel", f"device library {gif}", 40)
            fetched = [(u.split(base, 1)[-1], s) for u, s in reqs if "/cache/" in u or "/gifs/" in u]
            check((pick, 200) in fetched and not any(u == gif for u, _ in fetched),
                  f"device library: {gif} previewed from its prepared copy ({fetched})")
            check((page.get_attribute("#lib-cap", "data-shown") or '').endswith(name[:-4] + ".gif"), f"device library: the preview plays the GIF ({page.get_attribute('#lib-cap', 'data-shown')})")
            no_leaks(page, "device library")
        # The cache count.
        t0 = time.time()
        r = cache_ready(base, 180)
        check(r["state"] == "ready" and r["prepared"] is not None,
              f"device cache: /api/cache {r['prepared']} of {r['total']} prepared (count {r['count_ms']} ms, ready after {time.time() - t0:.1f} s)")
        goto_view(page, "settings/advanced")
        page.wait_for_selector("#st-facts dt", timeout=20000)
        facts = page.inner_text("#st-facts")
        goto_view(page, "settings/about")
        page.wait_for_selector("#st-about dt", timeout=20000)
        facts += page.inner_text("#st-about")
        goto_view(page, "settings/wifi")
        check(page.input_value("#st-hostname") != "", "device settings: config GET rendered")
        cfg = get_json(base + "/api/config")
        goto_view(page, "settings/look")
        check(cfg.get("transition") and page.input_value("#st-trans-ms") == str(cfg.get("transition_ms")),
              f"device settings: transition {cfg.get('transition')}:{cfg.get('transition_ms')} shown")
        st = get_json(base + "/api/status")
        check(st.get("index_state") in facts and (st.get("www_version") or "–") in facts,
              f"device settings: index_state {st.get('index_state')}, www_version {st.get('www_version')} shown")
        # Follow RePlayOS: read-only here -- the card renders and the API
        # shapes are present, but nothing is enabled or saved.
        follow_keys = ("follow", "follow_host", "follow_code_set", "attract_set")
        check(all(k in cfg for k in follow_keys), f"device config: follow keys present ({sorted(cfg)})")
        check("context" in st, f"device status: context present ({st.get('context')})")
        goto_view(page, "settings/replay")
        page.wait_for_selector("#fo", timeout=10000)
        check(page.locator("#fo-on").count() == 1 and page.locator("#fo-host").count() == 1,
              "device settings: Follow RePlayOS group renders")
        line = wait_cache_line(page, f"{r['prepared']:,} of {r['total']:,}")
        check(True, f"device settings: cache card reads '{line}'")
        # Auto prepare, read only (the device's setting is left as it is).
        a = auto_fields(base, "device auto")
        check(cfg.get("auto_prepare") == a.get("mode"), f"device auto: auto_prepare {cfg.get('auto_prepare')}")
        t = wait_auto_text(page, "\\S")
        check(page.is_checked("#pc-always") == (a.get("mode") == "always"), f"device auto: card reads '{t}'")
        no_leaks(page, "device settings")
        shot(page, "device-settings", "laptop")
        # Looks, light: the API shapes, the validation (nothing
        # saved), the Playback card's round trip back to the original values,
        # and that the Live folder is gone (nothing sent to the panel).
        look_checks(page, base, False)
        boot_checks(page, base, False)
        no_live_checks(page, base, False)
        no_effects_checks(page, base, False)
        # The one write: save and delete a set named smoke (never activated).
        n = build_smoke_set(page)
        rows = root_manifest_rows(page)
        labels = {p: row_label(page, p) for p in rows}
        check("/filelist.txt" in rows and labels.get("/filelist.txt") == "All GIFs"
              and not any("odm" in p for p in rows), f"device sets: playlists {labels}")
        no_leaks(page, "device sets")
        with urllib.request.urlopen(base + "/sets/smoke.txt", timeout=30) as resp:
            body = resp.read().decode()
        check(len(body.split("\n")) - 1 == n and body.endswith("\n"), f"device sets: /sets/smoke.txt saved ({n} lines)")
        shot(page, "device-sets", "laptop")
        sets_do(page, '/sets/smoke.txt', "delete")
        page.wait_for_selector("#sets-list [data-path='/sets/smoke.txt']", state="detached", timeout=30000)
        listing = get_json(base + "/api/files?dir=/sets")
        check(not any(e["name"].startswith("smoke.txt") for e in listing["entries"]), "device sets: smoke deleted")
        page.context.close()
        phone = new_page(browser, "phone", errors)
        phone.goto(base + "/")
        phone.wait_for_function("document.querySelector('#now-path') && document.querySelector('#now-path').textContent.startsWith('/')", timeout=30000)
        wait_lit(phone, "#now-panel", "device phone now", 40)
        shot(phone, "device-now", "phone")
        goto_view(phone, "settings/advanced")
        phone.wait_for_selector("#st-facts dt", timeout=20000)
        shot(phone, "device-settings", "phone")
        phone.context.close()
        st = get_json(base + "/api/status")
        print(f"  device after: {st['now_playing']['path']} heap free {st['heap']['free']} floor {st['heap']['floor']} "
              f"misses {st['deadline_misses']} worst {st['worst_lateness_ms']} ms")
    finally:
        proc.terminate()
    report_errors("device", errors)

NO_FORMULAS = "Formulas aren\u2019t in this firmware build"


def no_formulas_pass(browser) -> None:
    """`mock-device.py --no-formulas`: a firmware build without Formulas
    (`features` []). Formulas is one note, Settings has no Formula look or
    keep control, a Formula sent to the panel shows the firmware's 501 words,
    and a playlist's Formula entries are marked as skipped (the player skips
    them)."""
    overlay = OUT / "overlay-noformulas"
    shutil.rmtree(overlay, ignore_errors=True)
    (overlay / "sets").mkdir(parents=True)
    (overlay / "formulas").mkdir(parents=True)
    gifs = card_gifs()[:2]
    (overlay / "formulas" / "smoke.psi").write_text('name "Smoke road"\n')
    (overlay / "sets" / "fmix.txt").write_text("\n".join([gifs[0], "@formula:plasma", gifs[1], "/formulas/smoke.psi?a=0.5"]) + "\n")
    proc, base = start_mock(["--root", str(CARD), "--overlay", str(overlay), "--no-formulas"])
    errors: list[str] = []
    try:
        print(f"\n== mock device without Formulas at {base}")
        st, fw = get_json(base + "/api/status"), get_json(base + "/api/firmware")
        check(st["features"] == [] and st["psi_abi"] is None and fw["features"] == [],
              f"no formulas: status and firmware features [] ({st['features']}, psi_abi {st['psi_abi']})")
        code, reply = post_code(base + "/api/play", {"path": "@formula:plasma"})
        check(code == 501 and (reply or {}).get("error") == NO_FORMULAS, f"no formulas: POST /api/play of a Formula is a 501 that says why ({code} {reply})")
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/#formulas")
        page.wait_for_selector("#f-none", timeout=20000)
        text = page.inner_text("#view-formulas")
        check(NO_FORMULAS in text and "Lite" not in text
              and page.locator("#view-formulas textarea, #view-formulas canvas, #view-formulas .cm-editor").count() == 0,
              f"no formulas: Formulas is the note alone, no editor ({text[:80]!r})")
        shot(page, "noformulas-formulas", "laptop")
        goto_view(page, "settings/look")
        page.wait_for_selector("#st-look-none", timeout=20000)
        check(page.locator("#st-look-formula").count() == 0, "no formulas: Settings › Panel has the note, no Formula look picker")
        goto_view(page, "settings/play")
        page.wait_for_selector("#st-tab-play", timeout=20000)
        check(page.locator("#st-keep").count() == 0, "no formulas: Settings › Playback has no Formula keep setting")
        # A Formula sent to the panel from the app: the firmware's words.
        expected.append("/api/play")
        try:
            page.evaluate("async () => { const { app } = await import('/js/state.js'); await app.play('@formula:plasma'); }")
            t = last_toast(page, "bad")
        finally:
            expected.remove("/api/play")
        check(t == NO_FORMULAS, f"no formulas: Send to panel of a Formula toasts the firmware's words ({t!r})")
        # The playlist with Formulas: its GIFs play, its Formulas are marked.
        put_json(base + "/api/config", {"set": "fmix"})
        st = get_json(base + "/api/status")
        check(st["entries"] == 2, f"no formulas: the player skips the playlist's Formulas ({st['entries']} entries of 4 lines)")
        goto_view(page, "sets")
        page.wait_for_selector("#sets-list [data-path='/sets/fmix.txt']", timeout=20000)
        page.click("#sets-list [data-path='/sets/fmix.txt'] button.pl")
        page.wait_for_function("document.querySelectorAll('#set-entries .vrow[data-path]').length === 4", timeout=20000)
        skipped = page.eval_on_selector_all("#set-entries .vrow.skip", "els => els.map((e) => [e.dataset.path, e.querySelector('.tag').textContent])")
        check(sorted(p for p, _ in skipped) == ["/formulas/smoke.psi?a=0.5", "@formula:plasma"]
              and all(t == "Formula: skipped on this display" for _, t in skipped),
              f"no formulas: the playlist's two Formulas are marked as skipped ({skipped})")
        shot(page, "noformulas-playlist", "laptop")
        page.context.close()
    finally:
        proc.terminate()
    report_errors("mock (no Formulas)", errors)


CX_JARGON = re.compile(r"socket|token|secret|connect id|controller key|pairing", re.I)


def cx_get(base: str, key: str | None = None) -> tuple[int, dict | None]:
    req = urllib.request.Request(base + "/api/connect", headers={"Authorization": "Bearer " + key} if key else {})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, None


def remote_pass(browser, base: str | None = None, errors: list[str] | None = None) -> None:
    """Settings › Device's Remote control card (js/remote.js) against
    `mock-device.py --connect`: blue, the card with its two linked
    devices, the switch, the state in words, a rename, a link for this
    browser, Add a device (the code on the panel) and Cancel, Remove,
    Forget all; red, no card in a build without it, linking while off
    refused (409, said in words, no link), the routes behind the API key and
    the card's requests carrying it, and no internals in its words."""
    proc0, base0 = start_mock(["--root", str(CARD)])
    errors = [] if errors is None else errors
    try:
        print(f"\n== mock device without Remote control at {base0}")
        page = new_page(browser, "laptop", errors)
        page.goto(base0 + "/")
        goto_view(page, "settings/advanced")
        page.wait_for_selector("#st-status", timeout=20000)
        page.wait_for_timeout(1000)
        code, _ = cx_get(base0)
        check(page.locator("#rc").count() == 0 and "connect" not in get_json(base0 + "/api/status")["features"] and code == 404,
              f"remote: red: no Remote control card, feature or route in a build without it (GET /api/connect {code})")
        page.context.close()
    finally:
        proc0.terminate()
    proc, base = start_mock(["--root", str(CARD), "--connect"])
    try:
        print(f"\n== mock device with Remote control at {base}")
        st = get_json(base + "/api/status")
        check("connect" in st["features"] and st.get("connect", {}).get("state") == "off",
              f"remote: status features has connect, its summary off ({st['features']}, {st.get('connect')})")
        page = new_page(browser, "laptop", errors)
        page.goto(base + "/")
        goto_view(page, "settings/remote")
        page.wait_for_selector("#rc li[data-k]", timeout=20000)
        lis = page.eval_on_selector_all("#rc li[data-k]", "els => els.map(e => e.textContent)")
        check(len(lis) == 2 and "Kitchen tablet" in lis[1] and "added from another device" in lis[1] and "added from" not in lis[0],
              f"remote: the card lists the two linked devices ({lis})")
        check(not page.is_checked("#rc-on") and page.inner_text("#rc-state") == "Off" and not page.is_visible("#rc-this"),
              f"remote: off: the switch off, says Off, no linking buttons ({page.inner_text('#rc-state')!r})")
        # Red: linking while off (the button forced): the panel's 409, in words, no link.
        code, reply = post_code(base + "/api/connect/pair", {})
        expected.append("/api/connect/pair")
        try:
            page.evaluate("document.querySelector('#rc-this').click()")
            t = last_toast(page, "bad")
        finally:
            expected.remove("/api/connect/pair")
        check(code == 409 and t == "Switch Remote control on first" and not page.is_visible("#rc-pair"),
              f"remote: red: linking while off is refused, said in words, no link ({code}, {t!r})")
        page.click("#rc-on")
        page.wait_for_function("document.querySelector('#rc-state').textContent.startsWith('On')", timeout=20000)
        _, cx = cx_get(base)
        check(cx["enabled"] is True and page.inner_text("#rc-state") == "On: ready for your devices" and page.is_visible("#rc-this"),
              f"remote: the switch turns it on: saved, the state in words ({page.inner_text('#rc-state')!r})")
        # The waits in words: the panel's own `waiting` while short of
        # memory (shown as it is, never parsed), plain words for quiet and
        # the lookup; never "connecting…" for any of them.
        def rc_said(state, want, waiting=None):
            q = "state=" + urllib.parse.quote(state) + ("&waiting=" + urllib.parse.quote(waiting) if waiting is not None else "")
            get_json(base + "/mock/connect?" + q)
            try:
                page.wait_for_function(f"document.querySelector('#rc-state').textContent === {json.dumps(want)}", timeout=20000)
            except Exception:  # noqa: BLE001
                pass
            return page.inner_text("#rc-state")
        want = "On: waiting for free memory (internal heap 40 KB < 48 KB)"
        t = rc_said("waiting for memory", want, "internal heap 40 KB < 48 KB")
        check(t == want, f"remote: waiting for memory: the panel's reason shown in words ({t!r})")
        t = rc_said("waiting for memory", "On: waiting for free memory", "")
        check(t == "On: waiting for free memory", f"remote: red: waiting for memory with no reason: no empty brackets, no null ({t!r})")
        t = rc_said("waiting for quiet", "On: waiting until uploads to the panel finish")
        check(t == "On: waiting until uploads to the panel finish", f"remote: waiting for quiet: said in plain words ({t!r})")
        t = rc_said("looking up the server", "On: looking up opendmd.dev…")
        check(t == "On: looking up opendmd.dev…" and "connecting" not in t, f"remote: looking up the server: said, not 'connecting' ({t!r})")
        t = rc_said("open", "On: ready for your devices")
        check(t == "On: ready for your devices", f"remote: back to open ({t!r})")
        check(page.is_visible("#rc-nudge") and "API key" in page.inner_text("#rc-nudge") and "bad" in (page.get_attribute("#rc-nudge", "class") or ""),
              "remote: with no API key on the panel, a warning to set one before linking")
        check(page.get_attribute("#rc-name", "placeholder") == get_json(base + "/api/config")["hostname"],
              "remote: the name field shows the hostname as its placeholder")
        page.fill("#rc-name", "Den ​panel")
        page.press("#rc-name", "Enter")
        page.locator("#rc-name").blur()
        page.wait_for_function("document.querySelector('#rc .tick')?.textContent.includes('Saved')", timeout=20000)
        _, cx = cx_get(base)
        check(cx["name"] == "Den panel", f"remote: rename saved, cleaned of an invisible character ({cx['name']!r})")
        page.click("#rc-this")
        page.wait_for_selector("#rc-pair:not([hidden])", timeout=20000)
        href = page.get_attribute("#rc-link", "href") or ""
        _, cx = cx_get(base)
        check(re.fullmatch(r"https://opendmd\.dev/c#[a-z2-7]{20}", href) is not None
              and page.get_attribute("#rc-link", "target") == "_blank" and {"noopener", "noreferrer"} <= set((page.get_attribute("#rc-link", "rel") or "").split())
              and cx["pairing"] == {"expires_s": cx["pairing"]["expires_s"], "qr": False} and "this browser" in page.inner_text("#rc-pair-say"),
              f"remote: Control from this browser: a link to open, no code on the panel ({href}, {cx['pairing']})")
        page.click("#rc-add")
        page.wait_for_function("document.querySelector('#rc-pair-say').textContent.includes('on the panel')", timeout=20000)
        _, cx = cx_get(base)
        left = page.inner_text("#rc-left")
        check(cx["pairing"] and cx["pairing"]["qr"] is True and re.fullmatch(r"[45]:\d\d left", left) is not None
              and page.input_value("#rc-url").startswith("https://opendmd.dev/c#"),
              f"remote: Add a device: the code on the panel, the link to send, the time left ({cx['pairing']}, {left!r})")
        check("step back" in page.inner_text("#rc-pair-say"), "remote: Add a device says to step back if the code doesn't scan")
        page.click("#rc-cancel")
        page.wait_for_timeout(800)
        _, cx = cx_get(base)
        check(cx["pairing"] is None and not page.is_visible("#rc-pair") and page.input_value("#rc-url") == "" and page.get_attribute("#rc-link", "href") is None,
              f"remote: Cancel closes it on the panel, the link cleared from the page ({cx['pairing']})")
        # Red: a read in flight across the POST must not end the new window.
        get_json(base + "/mock/connect?slow_get=4000")
        t_end = time.time() + 20
        while time.time() < t_end and not get_json(base + "/mock/connect").get("in_flight"):
            time.sleep(0.1)
        page.click("#rc-this")
        page.wait_for_selector("#rc-pair:not([hidden])", timeout=20000)
        get_json(base + "/mock/connect?slow_get=0")
        t_end = time.time() + 20
        while time.time() < t_end and get_json(base + "/mock/connect").get("in_flight"):
            time.sleep(0.1)
        page.wait_for_timeout(500)
        check(page.is_visible("#rc-pair") and page.input_value("#rc-url").startswith("https://opendmd.dev/c#"),
              "remote: red: a read started before the link was asked for does not end it")
        page.click("#rc-cancel")
        page.wait_for_timeout(500)
        # Not connected yet: said, no code promised as ready.
        get_json(base + "/mock/connect?online=0")
        page.click("#rc-add")
        page.wait_for_selector("#rc-pair:not([hidden])", timeout=20000)
        say = page.inner_text("#rc-pair-say")
        check("isn’t connected to opendmd.dev yet" in say and "scan it" not in say, f"remote: red: the panel offline: said, the code not offered as ready ({say!r})")
        page.click("#rc-cancel")
        page.wait_for_timeout(500)
        get_json(base + "/mock/connect?online=1&dark=1")
        page.click("#rc-add")
        page.wait_for_selector("#rc-pair:not([hidden])", timeout=20000)
        say = page.inner_text("#rc-pair-say")
        _, cx = cx_get(base)
        check("dark for the night" in say and cx["pairing"]["qr"] is False, f"remote: night mode: no code on the dark panel, the link instead ({say!r})")
        # A device links: the window goes, and the page says so.
        get_json(base + "/mock/connect?dark=0&link=1")
        page.wait_for_function("[...document.querySelectorAll('.toast')].some(t => t.textContent.includes('A device was linked'))", timeout=20000)
        check(not page.is_visible("#rc-pair"), "remote: a device linked: a toast, the window gone from the page")
        no_leaks(page, "remote")
        words = page.evaluate("() => { const e = document.querySelector('#rc'); return [e.innerText, ...[...e.querySelectorAll('[title],[placeholder]')].map(x => x.title + ' ' + x.placeholder)].join(' '); }")
        hits = sorted({m.group(0).lower() for m in CX_JARGON.finditer(words)})
        check(not hits, f"remote: no internals in the card's words {hits}")
        page.click("#rc li[data-k='a1b2c3d4e5f60718'] button")
        page.wait_for_function("document.querySelectorAll('#rc li[data-k]').length === 2", timeout=20000)
        _, cx = cx_get(base)
        check("a1b2c3d4e5f60718" not in [c["k"] for c in cx["controllers"]] and len(cx["controllers"]) == 2, "remote: Remove takes the device off the panel")
        # The API key: the routes refuse without it; the card's reads carry it.
        key = "smoke-remote-key"
        page.evaluate(f"localStorage.setItem('odmd.apiKey', JSON.stringify({json.dumps(key)}))")
        put_json(base + "/api/config", {"api_key": key})
        c1, _ = cx_get(base)
        c2, _ = post_code(base + "/api/connect/pair", {})
        c3, _ = cx_get(base, key)
        auths: list[str] = []
        page.on("request", lambda r: "/api/connect" in r.url and auths.append(r.headers.get("authorization", "")))
        page.click("#rc-forget")
        page.wait_for_selector("#rc-none:not([hidden])", timeout=20000)
        _, cx = cx_get(base, key)
        check(c1 == 401 and c2 == 401 and c3 == 200, f"remote: red: with an API key set, GET /api/connect and the pair route are 401 without it ({c1}, {c2}, {c3})")
        check(cx["controllers"] == [] and auths and all(a == "Bearer " + key for a in auths),
              f"remote: Forget all, its request carrying the API key ({len(auths)} requests)")
        shot(page, "remote-card", "laptop")
        req = urllib.request.Request(base + "/api/config", data=json.dumps({"api_key": ""}).encode(), method="PUT",
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        urllib.request.urlopen(req, timeout=30).close()
        page.context.close()
    finally:
        proc.terminate()
    report_errors("mock (Remote control)", errors)


def report_errors(name: str, errors: list[str]) -> None:
    check(not errors, f"{name}: zero console/page errors")
    for e in errors:
        print("  !!   " + e)


# The www update (the beta.13 -> beta.14 failure): a browser that loaded one
# build must run the next build's wasm modules after a plain reload, never
# the ones it kept. Each tree is the built app marked: a custom section in
# every wasm (`opendmd-test-build`, "<dir>:<label>": inert, read back from
# the compiled module) and a line in every wasm-pack glue that records its
# label when it runs; a different version.txt; js/build.js written again
# (tools/www-build-id.py); the .gz beside each changed file made again (the
# mock serves those first, as the pack does).
WWW_PKGS = {"pkg": "opendmd_web", "pkg-psi": "opendmd_psi_web", "pkg-art": "opendmd_art_web"}
WASM_SPY = """(() => {
  const rec = (m) => { try { const s = WebAssembly.Module.customSections(m, 'opendmd-test-build');
    (globalThis.__odmWasm ??= []).push(s.length ? new TextDecoder().decode(s[0]) : 'unmarked'); } catch (e) {} };
  const st = WebAssembly.instantiateStreaming, it = WebAssembly.instantiate;
  if (st) WebAssembly.instantiateStreaming = async function (...a) { const r = await st.apply(this, a); rec(r.module); return r; };
  WebAssembly.instantiate = async function (...a) { const r = await it.apply(this, a);
    if (r instanceof WebAssembly.Instance) { if (a[0] instanceof WebAssembly.Module) rec(a[0]); } else if (r && r.module) rec(r.module); return r; };
})();"""


def leb128(n: int) -> bytes:
    out = bytearray()
    while True:
        b, n = n & 0x7F, n >> 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def mark_www(src: Path, dst: Path, label: str) -> None:
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    changed = []
    for d, name in WWW_PKGS.items():
        wasm = dst / d / f"{name}_bg.wasm"
        name_b, payload = b"opendmd-test-build", f"{d}:{label}".encode()
        body = leb128(len(name_b)) + name_b + payload
        wasm.write_bytes(wasm.read_bytes() + b"\x00" + leb128(len(body)) + body)
        glue = dst / d / f"{name}.js"
        glue.write_text(glue.read_text() + f"\n(globalThis.__odmBuilds ??= []).push('{d}:{label}');\n")
        changed += [wasm, glue]
    (dst / "version.txt").write_text(f"v1.0.0-test-{label}\n")
    if (dst / "js" / "build.js").is_file():  # (main's app had no build id)
        subprocess.run(["uv", "run", "--quiet", str(REPO / "tools" / "www-build-id.py"), str(dst)], check=True, stdout=subprocess.DEVNULL)
        changed.append(dst / "js" / "build.js")
    for f in changed:
        gz = f.with_name(f.name + ".gz")
        if gz.exists():
            gz.write_bytes(gzip.compress(f.read_bytes(), 9, mtime=0))


def www_update_pass(browser) -> None:
    print("\n== www update: a plain reload after the web app is replaced runs the new wasm modules")
    work = OUT / "www-update"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    old, new, live = work / "old", work / "new-build", work / "live"
    mark_www(www_snapshot(), old, "old")
    mark_www(www_snapshot(), new, "new-build")
    shutil.copytree(old, live)
    overlay = work / "overlay"
    overlay.mkdir()
    proc, base = start_mock(["--root", str(CARD), "--overlay", str(overlay), "--www", str(live)])
    errors: list[str] = []
    try:
        # The mock serves the web app as the firmware does: no-cache, an ETag, 304s.
        st, h = status_of(urllib.request.Request(base + "/pkg-psi/opendmd_psi_web_bg.wasm"))
        tag = h.get("ETag")
        st2, _ = status_of(urllib.request.Request(base + "/pkg-psi/opendmd_psi_web_bg.wasm", headers={"If-None-Match": tag or '"none"'}))
        check(st == 200 and h.get("Cache-Control") == "no-cache" and bool(tag) and st2 == 304,
              f"www update: a wasm file goes out no-cache with an ETag, 304 when the browser has it ({st} {h.get('Cache-Control')} {tag} -> {st2})")
        # The first build is served as 1.0.0-beta.13 served it (the wasm and
        # pkg/ kept an hour, no ETag): what a browser holds when the update comes.
        check(get_json(base + "/mock/www-cache?legacy=1")["legacy"], "www update: the first build served with beta.13's headers")
        # A context of its own, without new_page's route for the art index:
        # Playwright turns the HTTP cache off in a context with routes, and
        # the browser's cache is what this is about.
        page = browser.new_context(viewport={"width": 1280, "height": 800}, bypass_csp=True).new_page()
        page.on("console", lambda m: m.type == "error" and errors.append(f"console: {m.text}"))
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.add_init_script(WASM_SPY)

        def loaded(what: str) -> tuple[list[str], list[str]]:
            """Load the app's three wasm modules as it does (the Formulas view,
            then the Studio's module); what the glue and the wasm said."""
            try:
                page.wait_for_function("document.querySelector('#now-path')?.textContent.startsWith('/')", timeout=20000)
                goto_view(page, "formulas")
                page.wait_for_function("(globalThis.__odmBuilds || []).some(b => b.startsWith('pkg-psi:'))", timeout=20000)
                page.evaluate("import('./js/artmod.js').then(m => m.art())")
                page.wait_for_function("['pkg:', 'pkg-psi:', 'pkg-art:'].every(d => (globalThis.__odmWasm || []).some(b => b.startsWith(d)))", timeout=20000)
            except PlaywrightTimeoutError as e:
                check(False, f"www update: {what}: the app's three wasm modules loaded ({str(e).splitlines()[0]})")
            return page.evaluate("[globalThis.__odmBuilds || [], globalThis.__odmWasm || []]")

        page.goto(base + "/")
        glue, wasm = loaded("first load")
        check(glue and wasm and all(b.endswith(":old") for b in glue + wasm),
              f"www update: the first load runs the first build (glue {sorted(set(glue))}, wasm {sorted(set(wasm))})")
        # The update: every file replaced by the next build's, then a plain reload.
        goto_view(page, "now")  # (the address the reload reloads)
        shutil.rmtree(live)
        shutil.copytree(new, live)
        check(not get_json(base + "/mock/www-cache?legacy=0")["legacy"], "www update: the new build served with today's headers")
        page.reload()
        glue, wasm = loaded("after the update")
        dirs = {b.split(":")[0] for b in wasm}
        check(dirs == set(WWW_PKGS) and set(glue) >= {f"{d}:new-build" for d in WWW_PKGS}
              and all(b.endswith(":new-build") for b in glue + wasm),
              f"www update: after a plain reload every wasm module and its glue is the new build's (glue {sorted(set(glue))}, wasm {sorted(set(wasm))})")
        page.context.close()
    finally:
        proc.terminate()
        proc.wait()
    check(not errors, f"www update: zero console/page errors {errors[:3]}")


# Single sections, for stress-running a check (WEB_SMOKE_ONLY=a,b and
# WEB_SMOKE_REPEAT=N): each against one mock started as mock_pass starts it.
# A section that takes a page gets a fresh one on Now. WEB_SMOKE_MOCK_ARGS adds
# mock options (e.g. WEB_SMOKE_ONLY=smart WEB_SMOKE_MOCK_ARGS="--read-delay 300
# --write-delay 100": requests answered out of the order they were sent).
ONLY_BROWSER = {"thumbs": thumbs_checks, "thumbs_redrawn": thumbs_redrawn_checks, "card_swap": card_swap_checks, "formulas_time": formulas_time_checks, "formulas_pin": formulas_pin_checks, "formulas_copy": formulas_copy_checks, "formulas_code": formulas_code_field_checks, "formulas_over": formulas_over_checks, "follow_code_save": follow_code_save_checks, "now_formula": now_formula_checks, "now_sent": now_sent_checks, "now_identity": now_identity_checks, "thumbs_dark": thumbs_dark_checks}
ONLY_PAGE = {"now_sync": now_sync_checks, "follow": follow_checks, "events": events_checks}
# (A sprite from a picture, on its own: WEB_SMOKE_ONLY=psi_import.)
ONLY_BROWSER["psi_import"] = psi_import_checks
# (Now's dimmed mirror: WEB_SMOKE_ONLY=now_dim. The web demo's passes are the
# site repository's, its tools/demo-smoke.py, with the demo's player.)
ONLY_BROWSER.update(now_dim=now_dim_checks)
# (The site's editor page given a GIF: WEB_SMOKE_ONLY=editor_page_gif.)
ONLY_BROWSER.update(editor_page_gif=editor_page_gif_checks)
# (Settings' Remote control card, with mocks of its own: WEB_SMOKE_ONLY=remote.)
# (The Library selection after bulk actions: WEB_SMOKE_ONLY=selection, an overlay of its own.)
ONLY_BROWSER.update(selection=lambda browser, base, errors: selection_checks(browser, base, OUT / "overlay-only", errors))
ONLY_BROWSER.update(remote=lambda browser, base, errors: remote_pass(browser, errors=errors))
# (Smart playlists, an overlay of their own: WEB_SMOKE_ONLY=smart.)
# (A GIF's own Formula: WEB_SMOKE_ONLY=gif_fx.)
ONLY_BROWSER.update(gif_fx=lambda browser, base, errors: gif_fx_checks(browser, base, OUT / "overlay-only", errors))
ONLY_BROWSER.update(smart=lambda browser, base, errors: smart_checks(browser, base, OUT / "overlay-only", errors))


def only_pass(browser, names: list[str], repeat: int) -> None:
    if not names or repeat < 1:
        raise SystemExit(f"WEB_SMOKE_ONLY: nothing to run (sections {names}, WEB_SMOKE_REPEAT {repeat})")
    print(f"PARTIAL RUN: only {names}, {repeat} times (WEB_SMOKE_ONLY): not the whole smoke")
    unknown = [n for n in names if n not in ONLY_BROWSER and n not in ONLY_PAGE]
    if unknown:
        raise SystemExit(f"WEB_SMOKE_ONLY: no section {unknown}; known: {sorted({**ONLY_BROWSER, **ONLY_PAGE})}")
    overlay = OUT / "overlay-only"
    shutil.rmtree(overlay, ignore_errors=True)
    overlay.mkdir(parents=True)
    ota_tmp = tempfile.TemporaryDirectory(prefix="web-smoke-ota-")
    ota = ota_bundles(Path(ota_tmp.name))
    # (WEB_SMOKE_MOCK_ARGS: more of the mock's options, e.g. "--read-delay 300 --write-delay 100".)
    extra = os.environ.get("WEB_SMOKE_MOCK_ARGS", "").split()
    if extra:
        print(f"  ..   the mock with {extra} (WEB_SMOKE_MOCK_ARGS)")
    proc, base = start_mock(["--root", str(CARD), "--overlay", str(overlay), "--dwell", "4", "--ota-pub", str(ota["pub"]),
                             "--panel-trial", str(PANEL_TRIAL_S), *extra])
    passed = {n: 0 for n in names}
    expected0 = list(expected)
    try:
        for i in range(repeat):
            for n in names:
                print(f"\n== {n} run {i + 1} of {repeat}")
                errors: list[str] = []
                before = len(failures)
                try:
                    if n in ONLY_BROWSER:
                        ONLY_BROWSER[n](browser, base, errors)
                    else:
                        page = new_page(browser, "laptop", errors)
                        page.goto(base + "/")
                        page.wait_for_function("document.querySelector('#now-path')?.textContent.startsWith('/')", timeout=20000)
                        ONLY_PAGE[n](page, base, errors) if n == "follow" else ONLY_PAGE[n](page, base)
                        page.context.close()
                except Exception as e:  # a timeout is a failed run, not the end of the loop
                    check(False, f"{n}: raised {type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}")
                    if os.environ.get("WEB_SMOKE_TRACE"):
                        import traceback
                        traceback.print_exc()
                    # (What the section left open, and the console errors it expected, go with it.)
                    for c in list(browser.contexts):
                        c.close()
                    expected[:] = expected0
                report_errors(n, errors)
                passed[n] += len(failures) == before
    finally:
        proc.terminate()
        ota_tmp.cleanup()
    for n in names:
        print(f"ONLY {n}: {passed[n]} of {repeat} runs passed")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", help="also run the read-mostly pass against this device URL")
    ap.add_argument("--device-only", action="store_true")
    ap.add_argument("--www-update-only", action="store_true", help="only the www update pass (a reload after the app is replaced)")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[f"--host-resolver-rules={LOCAL_RULE}"])
        if os.environ.get("WEB_SMOKE_ONLY") is not None:
            only_pass(browser, [n for n in os.environ["WEB_SMOKE_ONLY"].split(",") if n],
                      int(os.environ.get("WEB_SMOKE_REPEAT", "1")))
        elif args.www_update_only:
            www_update_pass(browser)
        elif not args.device_only:
            mock_pass(browser)
            sd_unreadable_pass(browser)
            sd_slowed_pass(browser)
            power_safe_pass(browser)
            www_update_pass(browser)
            no_formulas_pass(browser)
            remote_pass(browser)
        if args.device:
            device_pass(browser, args.device.rstrip("/"))
        browser.close()
    mock_errors()
    if os.environ.get("WEB_SMOKE_ONLY") is not None:
        # (Never "all checks passed": a WEB_SMOKE_ONLY left exported must not pass a gate.)
        print(f"\nPARTIAL RUN (WEB_SMOKE_ONLY={os.environ['WEB_SMOKE_ONLY']!r}): not the whole smoke; "
              + (f"FAILED: {len(failures)}" if failures else "these sections' checks passed"))
        return 1 if failures else 3
    print(f"\n{'FAILED: ' + str(len(failures)) if failures else 'all checks passed'}")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        mock_errors()  # a crash on a 500: the mock's side of it
        raise
