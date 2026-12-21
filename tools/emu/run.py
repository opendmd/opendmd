#!/usr/bin/env -S uv run
# /// script
# requires-python = ">=3.11"
# ///
"""Boot a full flash image in esp32sim with the SD-SPI card, capture the console, judge it.

    uv run tools/emu/run.py smoke|probe|nocard|rig|leak|heapmap --image FULL.bin [--card SD.img] [--log LOG] [--seconds N] [--wall N]
        [--built-after EPOCH]
    uv run tools/emu/run.py api --image FULL.bin --www-pack www.pack --bundle B.odfw --psb F.b64 [--formula F.psi] [--card SD.img]

The image must be the one that boots: its app descriptor's ELF SHA-256 is checked against
the boot log's `ELF file SHA256:` line, and with --built-after (the Makefile passes the time it
started the build) an image file older than that is refused before anything runs (a failed
build must never leave an earlier image to be booted in its place).

smoke: pass when the microSD mount, panel up, httpd, www pack verified and a GIF start
       from the playlist are all seen; prints EMU_SMOKE_OK.
probe: wait for `psi-probe: done`, then fail on any `N differ` with N > 0, raw card reads that
       do not match FatFs's (or none), or a missing/
       mismatching golden line, or a bundled Formula that does not open / a short heap
       that does not refuse Endless road, or a Formula by reference (a bundled one by
       name, the card's /formulas/ci-test.psi) that does not play, or a formula sent over
       Time gate with the heap short that is not played once Time gate goes (or, shorter
       still, not refused with the playlist going on), or a card Formula sent over a card
       Formula (Neon city, Wormhole run) that is not played; prints EMU_PROBE_OK
       and the correctness lines. A paint-probe image (`make emu-image-paint`) needs only its own
       `paint: N cases, 0 differ`.
rig:   (with the full-scale card, `mkcard.py --rig`) wait for the FAT index's build to finish
       (`fat index: built N records ...`, its heap floor and stack), with the panel playing: N > 0,
       stale false, no transition cut during it, no `fat index:` warning; prints EMU_RIG_OK, the
       build line and the lowest heartbeat heap floor. With an `emu-ballast` image (make
       emu-rig-tight) the heap is a test board's (~45 KB free while playing).
leak:  (an `emu-census` image, make emu-leak) the heap's census every 20 s: after 10 GIFs to warm
       up and 60 more (8 samples at least), the least blocks in use and bytes allocated of the
       second half of the samples against the first half's must not have grown past 24 blocks /
       2 KB (while they have, it plays on, to 140 after the warm-up at most); prints EMU_LEAK_OK.
heapmap: (a `heapmap` image, src/heapmap.rs) run the whole --seconds (default 300) playing, then
       pass if the heap map's first report ended and GIFs started; prints EMU_HEAPMAP_OK and the
       `heapmap:` lines (tools/heapmap-report.py makes the tables from the log).
power-safe: (--chip s3, the S3 nocard-test image, make emu-s3-power-safe) the brownout-loop guard:
       faked brownout resets: the first boot lives past safe start and the guard clears, then
       three in a row, the third boot power-safe (no panel, /api/status reset_note says so), a
       restart after it back to normal (powersafe_lane.py); EMU_POWER_SAFE_OK.
api:   (an `emu-census` image, make emu-api) WiFi credentials seeded into a copy of the image's NVS,
       the virtual AP, the guest's port 80 on 127.0.0.1, all inside a private network namespace
       (`unshare -rn`: nothing reaches a real network); the HTTP API driven from the host, two boots
       (tools/emu/api_lane.py says what each covers); prints EMU_API_OK.
oom:   (an `emu-oom-test` image, make emu-oom) on the virtual AP in its own namespace, as api: WiFi
       drops (straight back; a scan), a squeezed heap through a heartbeat and a reconnect, then an
       out-of-memory abort and the next boot's record of it (tools/emu/oom_lane.py); EMU_OOM_OK.
wifi-soak: (an `emu-wifi-soak` image, make emu-wifi-soak) on the virtual AP in its own namespace, as
       oom: the network kept away from the station (failing pinned connects, then a name nobody
       answers to), the heap per try, the driver restarts and the rejoin (tools/emu/wifi_soak_lane.py);
       EMU_WIFI_SOAK_OK.
look:  (the release image, make emu-look) on the virtual AP in its own namespace, as oom: a Formula
       look set, /api/status every 2 s for 60 s with the look held throughout, then api-load's three
       downloads for 60 s and the look back within 15 s of their end; the heap floor reported
       (tools/emu/look_lane.py); EMU_LOOK_OK.
gif:   (the release image, make emu-gif) on the virtual AP in its own namespace, as look: a GIF
       and its own Formula uploaded, played (formula_look.source gif, held), the look back at the
       next file, the Formula's files carried by a move and a delete (tools/emu/gif_lane.py);
       EMU_GIF_OK.
outage: (a `wifi-outage-test` image, make emu-outage) the hardware outage test's hook, as wifi-soak:
       two outages asked for over PUT /api/config (five minutes; five with a two-minute hour, its
       wifi_stuck restart and the boot after it), playback throughout (tools/emu/outage_lane.py);
       EMU_OUTAGE_OK.
--chip s3: the ESP32-S3 preview image (VARIANT=s3) in esp32sim's S3 machine (`--chip s3 --board none`,
       8 MB flash, 8 MB octal PSRAM, the S3 ROM ELF), the card on SPI3 through the GPIO matrix at the S3
       firmware's pins (`--sd-spi 39,40,41,21`, SCLK, MOSI, MISO, CS): smoke and nocard run as on the
       classic, probe with no card only (--no-card implied); rig, leak, heapmap, api and offline are
       the classic's only for now.
--no-card (probe): a probe image booted with no card runs only the card-free sections
       (psi_probe::run_nocard): pass on `psi-probe: done: no card`, every bundled Formula opened, the
       golden frames through the VM and the JIT's kernels all matching, and no `N differ` (N > 0).
Each fails at once on a panic, Guru Meditation, stack overflow, abort() or a second reset.
Correctness only: emulated cycles are not trustworthy, never read timings from this.
"""
import argparse, os, re, shutil, signal, subprocess, sys, time
from pathlib import Path

import api_lane

EMU_DIR = Path(os.environ.get("EMU_DIR") or (Path(os.environ["SCRATCH"]) / "opendmd-emu-sim" if os.environ.get("SCRATCH") else Path(__file__).resolve().parents[2] / "target" / "emu-sim"))
ANSI = re.compile(r"\x1b\[[0-9;]*m")
BOOT_SHA = re.compile(r"ELF file SHA256:\s+([0-9a-f]+)")
APP_DESC_MAGIC = (0xABCD5432).to_bytes(4, "little")


def image_elf_sha(image: Path) -> str | None:
    """The app descriptor's ELF SHA-256 (hex) of the first app in a full flash image: the
    descriptor follows the app image's 24 B header and first 8 B segment header, its hash at +0x90."""
    data = image.read_bytes()
    for off in range(0x10000, len(data) - 0x100, 0x10000):
        d = off + 0x20
        if data[off] == 0xE9 and data[d:d + 4] == APP_DESC_MAGIC:
            return data[d + 0x90:d + 0xB0].hex()
    return None

FAIL = [
    (re.compile(r"Guru Meditation"), "Guru Meditation"),
    (re.compile(r"panicked at|\bpanic\b.*\bat\b|abort\(\) was called|\bassert failed\b", re.I), "panic/abort"),
    (re.compile(r"stack overflow", re.I), "stack overflow"),
    (re.compile(r"HTTP server failed to start"), "HTTP server failed to start"),
    (re.compile(r"^Backtrace:"), "backtrace"),
    (re.compile(r"CORRUPT HEAP|heap_caps_.*(alloc|free) failed.*abort", re.I), "heap corruption"),
]
SMOKE = [
    ("microSD mounted", re.compile(r"microSD mounted at /sdcard")),
    ("panel up", re.compile(r"opendmd_firmware: panel up: 128x32")),
    ("httpd started", re.compile(r"httpd started on port")),
    ("www pack verified", re.compile(r"www: pack '.*' verified")),
    ("GIFs from the playlist", re.compile(r"\] /gifs/\S+\.gif <- (prepared|original)")),
    # The boot task's playlist (opened before the card was the player's,
    # through FatFs) opened again raw once it is.
    ("playlist read raw", re.compile(r"playlist: opened again after the handover in \d+ ms, read raw")),
    # The stable ID (opendmd_core::panel_id), hashed from the eFuse base MAC.
    ("panel id", re.compile(r"opendmd_firmware: panel id [0-9a-hjkmnp-tv-z]{12}\b")),
]
# No card: the firmware boots, its panel runs, the settings are kept in NVS,
# and a change made then survives a restart (src/nocard_test.rs).
NOCARD = [
    ("panel up", re.compile(r"opendmd_firmware: panel up: 128x32")),
    ("settings in NVS", re.compile(r'nocard-test: store,"settings_store":"nvs \(no card\)"')),
    ("change applied", re.compile(r"nocard-test: applied brightness 37: ok")),
    ("kept after the restart", re.compile(r"nocard-test: after the restart: brightness 37, kept")),
    # The raw check before the second mount attempt (opendmd_core::sd_check): the empty
    # slot answers nothing (MISO high throughout), three CMD0s, classed silent.
    ("card check: silent", re.compile(r'microSD check before attempt 2: the card gives no answer at all .*"class":"silent".*'
                                      r'"miso_cs_high":"high","miso_cs_low":"high","cmd0":"ff ff ff ff ff ff ff ff","cmd0_tries":3,"cmd8":null,"acmd41":null')),
    # NVS names a card Formula as the start-up show (seeded): with no card, the wordmark.
    ("start-up formula: the wordmark", re.compile(r"boot show: formula /formulas/x\.psi does not build \((the card was not ready in time|no card)\): the built-in show")),
]
# The S3 (smoke and nocard): the beam's scan modelled through the LCD's GDMA channel
# (hub75_scan_init: the layout check and four wraps timed, within 0.67-2x of the driver's
# rate), and the nocard image's address-pin check of the four registers (bench and test
# builds): only that its lines are logged. Its k/n is meaningless here: esp32sim does not
# loop the LCD_CAM's output back to GPIO_IN, so every register agrees ~1/16 (~18/500). On
# the bench the current register agrees ~97% (misses as "ahead"), one a descriptor early
# ~95% (~13 "behind"), one late ~80% (hub75_shim.cpp, s3_pins_check). A line saying the
# scan is not modelled fails at once.
S3_SCAN = [("scan modelled", re.compile(r"hub75_shim: scan: \d+ descriptors, \d+ per row pair, refresh \d+ us"))]
S3_PINS = [("address-pin check", re.compile(r"hub75_shim: scan: register OUT_STATE agrees with the address pins \d+/\d+"))]
S3_SCAN_BAD = re.compile(r"scan: (not modelled|layout not modelled|no refresh|refresh \d+ us measured.*implausible|no GDMA channel)")
# The S3 double-buffered (NVS `panel_bufs` 2 seeded: smoke, probe; the carrier's own
# default, the plain build's being single; firmware/src/s3panel.rs, hub75_shim.cpp's end): the start
# line (the buffers, the rings, the refresh timed off ring 0, the heap before and after), and the
# `s3panel:` line every 30 s with the flips' counters. Judged at the end (s3panel_checks): flips
# made, each switch seen before the next (flips - switched <= 1: one may be pending), none timed
# out, none seen late (an old frame shown a refresh longer; those asked in the ring's last two
# descriptors, `at the wrap`, are allowed: the DMA may have read the link already), and `back hits` 0: no write found the
# DMA in the buffer being written (the shim checks GDMA's OUT_DSCR at every write). A fallback to
# single buffering, or a refresh not timed, fails at once. With --buffers 1 (nocard's default) the S3 runs single-buffered with the beam raced: the scan line as before, and a
# double-buffered start line fails.
S3_DBUF_LINE = re.compile(r"hub75_shim: panel: double-buffered: 2 frame buffers of (\d+) B and 2 descriptor rings of (\d+) B "
                          r"\((\d+) descriptors\), refresh (\d+) us .*internal heap (\d+) B free \(largest (\d+)\) before the driver, "
                          r"(\d+) \((\d+)\) after")
S3_SINGLE_LINE = re.compile(r"hub75_shim: panel: single-buffered \(([^)]*)\): internal heap (\d+) B free \(largest (\d+)\) "
                            r"before the driver, (\d+) \((\d+)\) after")
S3_PANEL = re.compile(r"s3panel: buffers 2, flips (\d+), switched (\d+), skipped (\d+), waits (\d+) \((\d+) us in all, max (\d+)\), "
                      r"late (\d+) \(at the wrap (\d+)\), timeouts (\d+), back hits (\d+), pairs copied (\d+)")
S3_MEM = re.compile(r"s3mem: \S+ up (\d+) s: internal (\d+) B free, largest (\d+), lowest (\d+)")
S3_SHOWN = re.compile(r"shown 1/2/3\+ refreshes (\d+)/(\d+)/(\d+)")
# The buffer check at start-up (test builds: s3panel::self_test): front and back frame buffers
# agree after 24 random pushes with a clear, a brightness change and glow steps; and its red
# variant (one pair's copy skipped) leaves them different.
S3_DBUF = [("double-buffered", S3_DBUF_LINE),
           ("buffer check", re.compile(r"s3panel: buffer check: \d+ pushes .*: front ([0-9a-f]{8}), back \1: agree$")),
           ("buffer check red", re.compile(r"s3panel: buffer check red \(pair \d+'s copy skipped\): front ([0-9a-f]{8}), back (?!\1)[0-9a-f]{8}: differ, as they must$")),
           ("flips made", re.compile(r"s3panel: buffers 2, flips [1-9]\d*,"))]
# The forced fallbacks (nocard: NVS `dbuf_test`, a test build's hook): the double-buffered start
# refused or torn down, then single-buffered with the beam raced.
S3_FORCED = {"ring": re.compile(r"hub75_shim: panel: double-buffered start without a second descriptor ring or GDMA channel \(forced: dbuf_test ring\)"),
             "heap": re.compile(r"hub75_shim: panel: single-buffered, the beam raced: double buffering needs .*\(forced: dbuf_test heap\)")}
S3_DBUF_BAD = re.compile(r"panel: (single-buffered|the double-buffered start failed|double-buffered start without|no refresh of ring 0|refresh \d+ us measured.*implausible)|s3panel: buffers 1")
S3_SINGLE_BAD = re.compile(r"panel: double-buffered:|s3panel: buffers 2")


def s3panel_checks(lines):
    """The double-buffered S3's flip counters, over every `s3panel:` line: pass lines, or the
    reason it fails."""
    rows = [tuple(int(x) for x in m.groups()) for m in (S3_PANEL.search(l) for l in lines) if m]
    if not rows or rows[-1][0] == 0:
        return None, "no `s3panel: buffers 2` line with flips made"
    for i, (flips, switched, skipped, waits, wait_us, wait_max, late, late_wrap, timeouts, hits, copied) in enumerate(rows):
        if i and flips < rows[i - 1][0]:
            return None, f"flips went down: {rows[i - 1][0]} -> {flips}"
        if hits:
            return None, f"{hits} writes found the DMA in the buffer being written (back hits)"
        if timeouts:
            return None, f"{timeouts} flips whose switch was never seen (timeouts)"
        if late:
            return None, f"{late} switches seen after the refresh their flip was due in (late: an old frame shown again)"
        if not 0 <= flips - switched <= 1:
            return None, f"flips {flips}, switches seen {switched}: more than the last one pending"
        if switched and copied == 0:
            return None, "switches seen but no row pair copied across"
    if len(rows) < 2 or rows[-1][0] <= rows[0][0]:
        return None, f"flips did not go on between the first and the last of {len(rows)} `s3panel:` lines"
    f = rows[-1]
    return [f"flips {f[0]}, switched {f[1]}, skipped {f[2]}, waits {f[3]} ({f[4]} us, max {f[5]}), late {f[6]} (at the wrap {f[7]}: "
            f"asked in the ring's last descriptors, a refresh later, allowed), timeouts {f[8]}, back hits {f[9]}, pairs copied {f[10]} "
            f"(over {len(rows)} lines)"], None
CENSUS = re.compile(r"census: (\d+) blocks in use, (\d+) B allocated")
# 60 after the warm-up (was 40): a sample's level depends on where in a GIF it
# falls (~194, 199, 209 or 219 KB allocated in the census image), and with 40
# GIFs a half could miss the lowest phase by chance alone (heap-trim 84b2527:
# 193,880 B in the first half, the second's least 199,312 B, both levels seen
# in either half of the passing run before it): ~12 samples, 6 a half.
LEAK_WARM, LEAK_GIFS, LEAK_BLOCKS, LEAK_BYTES = 10, 60, 24, 2048
# The emulator is deterministic, so a half that misses the lowest phase misses
# it on every run of that image (net-wedge e973481: 194,224 B once in the first
# half, the second's least 199,428 B, a level the first half had three times).
# So after the 60, while the halves do not compare flat, it plays on, to 140 at
# most: a leak lifts every level for good and fails there; a flat heap meets
# its lowest phase again.
LEAK_GIFS_MAX = 140


def leak_halves(census):
    """The leak verdict's figures: the least blocks and bytes of the first and second half of
    the census samples after the warm-up, the GIFs they span, and whether that is flat."""
    after = [c for c in census if c[0] >= LEAK_WARM]
    half = len(after) // 2
    warm, late = after[:half], after[half:]
    b0, b1 = min(c[1] for c in warm), min(c[1] for c in late)
    y0, y1 = min(c[2] for c in warm), min(c[2] for c in late)
    flat = b1 - b0 <= LEAK_BLOCKS and y1 - y0 <= LEAK_BYTES
    return b0, b1, y0, y1, after[-1][0] - after[0][0], flat
HEARTBEAT_FLOOR = re.compile(r"heartbeat: heap \d+ B free \(floor (\d+) B")
RIG_BUILT = re.compile(r"fat index: built (\d+) records .*transitions cut during it (\d+);.* stale (true|false)")
RIG_FAILED = re.compile(r"^W \(\d+\) \S+: fat index: (?!.*no raw reads)")
DIFFER = re.compile(r"(\d+)(?: of \d+ \w+)? differ")
GOLDEN = re.compile(r"psi-probe: golden frames: (\d+) match the host/wasm hashes, (\d+) differ")
BUNDLED = re.compile(r"psi-probe: bundled formulas: (\d+) opened, (\d+) failed; short heap: (.*) far short, (.*) just short")
REFS = re.compile(r"psi-probe: formulas by reference: by name (\w+), card file (\w+)")
SWAP = re.compile(r"psi-probe: formula over formula: short beside Time gate: (.*); short without it: (.*); heap")
SETTINGS = re.compile(r"psi-probe: settings file: a save cut between its renames (loads the new settings|DID NOT load the new settings)")
NAMES = re.compile(r"psi-probe: names file: (\d+) folders match their listings, (\d+) differ")
READAHEAD = re.compile(r"psi-probe: read-ahead: (\d+) B read a block a frame, (the same as FatFs's|DIFFERS from FatFs's); (\d+) served from the ring|psi-probe: read-ahead: NOT CHECKED")
RAW = re.compile(r"psi-probe: raw reads: (\d+) files match FatFs's reads, (\d+) differ, (\d+) of them through the index")
JIT_GOLDEN = re.compile(r"psi-probe: jit2: golden frames through kernels: (\d+) match the host/wasm hashes, (\d+) differ[^;]*; (\d+) on the VM (.*?); (?:(\d+) skipped)?")
VM_GOLDEN = re.compile(r"psi-probe: vm: golden frames: (\d+) match the host/wasm hashes, (\d+) differ; (\d+) skipped \(the probe's heap\), (\d+) not run \(heap under 40 KB\) of (\d+) cases")
# Each golden frame skipped for the probe's heap says so: the VM's (`golden NAME[ (variant)]: skipped`)
# and the JIT's (`jit2: golden NAME: skipped`, a compile or a kernel's build with no room).
VM_SKIP = re.compile(r"psi-probe: golden \S+(?: \(\w+\))?: skipped")
JIT_SKIP = re.compile(r"psi-probe: jit2: golden \S+: skipped")
PAINT = re.compile(r"psi-probe: paint: (\d+) cases, (\d+) differ")
SWAP_CARD = re.compile(r"psi-probe: card formula over card formula: (all played|NOT all played.*); heap")
PROBE_KEYS = re.compile(r"psi-probe: (paint: |settings file|raw reads|names file|read-ahead|bundled |short heap|formulas by reference|(card )?formula over (card )?formula|@formula:|/formulas/|jit: .*(differ|returned|the same)|speed2? frames|golden frames:|done)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["smoke", "probe", "nocard", "rig", "leak", "heapmap", "api", "offline", "power-safe", "oom", "wifi-soak", "outage", "resume", "recompile", "look", "gif"])
    ap.add_argument("--image", type=Path, required=True)
    ap.add_argument("--card", type=Path, default=EMU_DIR / "card" / "sd.img")
    ap.add_argument("--log", type=Path)
    ap.add_argument("--seconds", type=int, help="emulated seconds (default smoke 60, probe 400)")
    ap.add_argument("--wall", type=int, help="wall-clock limit in s (default smoke 900, probe 3600)")
    ap.add_argument("--rom", type=Path)
    ap.add_argument("--min-gifs", type=int, default=3)
    ap.add_argument("--built-after", type=float, help="refuse an image file older than this (epoch s)")
    ap.add_argument("--www-pack", type=Path, help="api: the pack PUT to /api/www")
    ap.add_argument("--bundle", type=Path, help="api: the signed bundle PUT to /api/firmware")
    ap.add_argument("--old-updater", type=Path, help="api: an updater from before the panel and table v4 (a release's): boot C, where it refuses the bundle")
    ap.add_argument("--psb", type=Path, help="api: a compiled Formula, base64url (`psi build --base64`)")
    ap.add_argument("--long-psb", type=Path, help="api: a long Formula compiled (`psi build -o`), past any path: shown with POST /api/play/formula")
    ap.add_argument("--heavy-psb", type=Path, help="api: a heavy `smooth` Formula, base64url: the governor step's (tools/emu/gov-heavy.psi)")
    ap.add_argument("--light-psb", type=Path, help="api: a light `smooth` Formula, base64url: the governor step's (tools/emu/gov-light.psi)")
    ap.add_argument("--look", type=Path, help="api: a Formula that can be a look (its source), saved to the card and set as look_formula")
    ap.add_argument("--look-psb", type=Path, help="api: that look compiled (`psi build -o`)")
    ap.add_argument("--connections", type=int, choices=[1, 2, 5], default=5,
                    help="api: the load's connections at once: 5 (the default: display-stress's five loads each on its own, and the simultaneous-upload bursts), 2 (status polls beside the rest) or 1")
    ap.add_argument("--dwell-min", type=int, help="api: PUT this dwell_min (s) at the start of boot A, kept on the card for the later boots (default: the image's own)")
    ap.add_argument("--census-image", type=Path, help="recompile: an emu-census image (the leak lane's) for the boot cut short by the card's test budget")
    ap.add_argument("--host-psb", type=Path, help="offline: a directory of the lane's Formulas compiled by the host's psi build")
    ap.add_argument("--look-formula", help="look: the look_formula value set (default @formula:glitter)")
    ap.add_argument("--gif-formula", type=Path, help="gif: the GIF's own Formula's source (default opendmd-core/tests/gif-formula/Blacksmith.psi)")
    ap.add_argument("--gif-psb", type=Path, help="gif: that Formula compiled (`psi build -o`)")
    ap.add_argument("--formula", dest="formula_src", type=Path, help="api: that Formula's source (saved beside its .psb on the card)")
    ap.add_argument("--chip", choices=["esp32", "s3"], default="esp32", help="the classic ESP32 (default) or the ESP32-S3 preview (nocard, probe with no card, smoke; rig, leak, heapmap, api and offline: esp32 only)")
    ap.add_argument("--no-card", action="store_true", help="probe: no card attached; judge the card-free probe (always so with --chip s3)")
    ap.add_argument("--jit-skips", type=int, default=0, help="probe --no-card: golden frames the JIT may skip for the probe's heap (default 0; the classic's no-card probe skips 2)")
    ap.add_argument("--vm-skips", type=int, default=0, help="probe: golden frames the VM may skip for the probe's heap (default 0; the classic's card probe skips 2: `big`)")
    ap.add_argument("--buffers", type=int, choices=[1, 2], help="--chip s3: the panel's buffers (NVS `panel_bufs` seeded): smoke and probe default 2, nocard and power-safe 1 (the beam raced: its scan line and address-pin check)")
    ap.add_argument("--dbuf-test", choices=["heap", "ring", "none"], help="--chip s3 nocard: double buffering asked (panel_bufs 2) and its fallback forced (NVS dbuf_test): the heap check refusing, or the start torn down and started again single-buffered (nocard's default: ring; none: neither)")
    ap.add_argument("--nvs", action="append", default=[], metavar="KEY=VALUE", help="--chip s3 smoke: more NVS string keys seeded beside panel_bufs (e.g. boot_fx=@formula:starfield)")
    ap.add_argument("--replay", type=Path, help="judge a console log recorded before (the lane's own log) instead of running the emulator: the judges' red checks")
    a = ap.parse_args()
    if a.chip == "s3":
        # rig and leak need S3 images of the ballast and census feature sets and have not been run
        # on the S3; api's OTA steps need an S3 bundle and updater, which do not exist yet.
        if a.mode not in ("nocard", "probe", "smoke", "power-safe"):
            sys.exit(f"run: --chip s3 runs nocard, probe, smoke and power-safe, not {a.mode} (rig and leak are not tried on the S3 yet; api needs an S3 bundle and updater)")
        if a.mode == "probe":
            a.no_card = True
        if a.mode == "nocard" and a.dbuf_test is None and a.buffers is None:
            a.dbuf_test = "ring"
        if a.dbuf_test == "none":
            a.dbuf_test = None
        if a.dbuf_test:
            a.buffers = 1  # (what runs: double asked, the fallback forced)
        # (power-safe: single, as the plain S3 build is by default: it runs WiFi, and double
        # buffering beside WiFi's internal buffers ran the heap out in boot 6, as the firmware's
        # refusal outside test builds says it would.)
        if a.buffers is None:
            a.buffers = 1 if a.mode in ("nocard", "power-safe") else 2

    sim = EMU_DIR / "src" / "target" / "release" / "esp32sim"
    rom_elf = {"esp32": "esp32_rev300_rom.elf", "s3": "esp32s3_rev0_rom.elf"}[a.chip]
    rom = a.rom or next(iter(sorted(Path.home().glob(f".espressif/tools/esp-rom-elfs/*/{rom_elf}"))[::-1]), None)
    if a.no_card or (a.mode in ("nocard", "power-safe") and a.card == EMU_DIR / "card" / "sd.img"):
        # No card: the slot left empty (no --sd)
        a.card = None
    needed = [("emulator (run make emu-build)", sim), ("flash image", a.image), (f"{rom_elf} under ~/.espressif/tools/esp-rom-elfs/", rom)]
    for what, p in needed + ([("card image (run mkcard.py)", a.card)] if a.card else []):
        if not p or not Path(p).exists():
            sys.exit(f"run: missing {what}: {p}")
    if a.built_after is not None and a.image.stat().st_mtime < a.built_after:
        sys.exit(f"EMU_{a.mode.upper()}_FAIL: {a.image} is older than this build (a failed build left it): not booting it")
    want_sha = image_elf_sha(a.image)
    if not want_sha:
        sys.exit(f"EMU_{a.mode.upper()}_FAIL: no app descriptor found in {a.image}")
    if a.mode == "api":
        return api(a, sim, rom, want_sha)
    if a.mode == "offline":
        return offline(a, sim, rom, want_sha)
    if a.mode == "recompile":
        return recompile(a, sim, rom, want_sha)
    if a.mode in ("oom", "wifi-soak", "outage", "resume", "look", "gif"):
        return oom(a, sim, rom, want_sha)
    if a.mode == "power-safe":
        if a.chip != "s3":
            sys.exit("run: power-safe is the ESP32-S3's lane (--chip s3)")
        return power_safe(a, sim, rom, want_sha)
    if a.mode == "nocard":
        # The start-up show's Formula is on the card (`boot_fx` seeded, no WiFi).
        a.image = api_lane.seeded_image(a.image, EMU_DIR / "nocard-seed", ssid=None,
                                        extra={"boot_fx": "/formulas/x.psi", **(({"panel_bufs": "2", "dbuf_test": a.dbuf_test} if a.dbuf_test else {"panel_bufs": str(a.buffers)}) if a.chip == "s3" else {})})
    # (The S3's buffers always seeded: the plain S3 build's own default is single-buffered, its
    # WiFi buffers being internal; the carrier's double.)
    if a.mode == "smoke" and a.chip == "s3" and not a.replay:
        a.image = api_lane.seeded_image(a.image, EMU_DIR / "smoke-seed", ssid=None, extra={"panel_bufs": str(a.buffers), **dict(kv.split("=", 1) for kv in a.nvs)})
    if a.mode == "probe" and a.no_card:
        # Offline (NVS `network` = `off`, as the installer's offline box
        # writes): with no card the probe runs at once, and the setup AP
        # starting beside it would take ~90 KB of the heap its goldens need.
        a.image = api_lane.seeded_image(a.image, EMU_DIR / "probe-seed", ssid=None,
                                        extra={"network": "off", **({"panel_bufs": str(a.buffers)} if a.chip == "s3" else {})})
    if a.mode == "rig" and a.card == EMU_DIR / "card" / "sd.img":
        a.card = EMU_DIR / "card" / "rig.img"
    seconds = a.seconds or {"smoke": 60, "nocard": 40, "rig": 1800, "leak": 1500, "heapmap": 300}.get(a.mode, 400)
    wall = a.wall or {"smoke": 900, "rig": 5400, "leak": 5400}.get(a.mode, 3600)
    log = a.log or EMU_DIR / "logs" / f"{a.mode}-{time.strftime('%Y%m%d-%H%M%S')}.log"
    log.parent.mkdir(parents=True, exist_ok=True)

    # the card (--sd: copy-on-write, the file never modified) on the chip's SD pins (api_lane.SD_SPI)
    env = dict(os.environ)
    # The S3: no board (nothing wired to the pins: the panel's output goes nowhere), the
    # DevKitC-1 N8R8's 8 MB of flash and 8 MB of octal PSRAM; the card on SPI3 (api_lane.machine).
    cmd = [*api_lane.machine(sim, a.chip, a.image, rom, ["--sd", str(a.card)] if a.card else []),
           "--max-seconds", str(seconds), "--console", "uart0", "--net", "none", "--no-dump"]
    print("emu:", " ".join(cmd), flush=True)
    print(f"emu: log {log}  (card {a.card or 'none'}; {seconds} emulated s, {wall} s wall limit)", flush=True)

    dbuf = a.chip == "s3" and a.buffers == 2
    s3_scan = (S3_DBUF if dbuf else S3_SCAN) if a.chip == "s3" else []
    smoke_want = SMOKE + s3_scan
    nocard_want = NOCARD + (s3_scan + S3_PINS + ([("fallback forced", S3_FORCED[a.dbuf_test])] if a.dbuf_test else []) if a.chip == "s3" else [])
    t0 = time.time()
    seen, gifs, resets, failure, done_at = {}, 0, 0, None, None
    panel_lines = 0
    booted_sha = None
    golden = None
    bundled = None
    refs = None
    swap = None
    swap_card = None
    raw_reads = None
    readahead = None
    names_file = None
    settings_file = None
    paint = None
    differ_bad = []
    lines = []
    built = None
    floors = []
    census = []  # (GIF starts so far, blocks, bytes)
    if a.replay:
        cmd = ["cat", str(a.replay)]
        print(f"emu: replaying {a.replay} (no emulator run)", flush=True)
    p = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
    with open(log, "w") as lf:
        import threading
        stop = threading.Event()
        def watchdog():
            if not stop.wait(wall):
                os.killpg(p.pid, signal.SIGKILL)
        threading.Thread(target=watchdog, daemon=True).start()
        for raw in p.stdout:
            lf.write(raw)
            line = ANSI.sub("", raw.rstrip("\n"))
            lines.append(line)
            m = BOOT_SHA.search(line)
            if m and booted_sha is None:
                booted_sha = m[1]
                if not want_sha.startswith(booted_sha):
                    failure = f"the booted app (ELF SHA256 {booted_sha}...) is not {a.image} ({want_sha[:16]}...)"
            if line.startswith("rst:0x"):
                resets += 1
                # (nocard: the test restarts once on purpose.)
                if resets > (2 if a.mode == "nocard" else 1):
                    failure = f"unexpected reset: {line}"
            for rx, name in FAIL:
                if rx.search(line):
                    failure = f"{name}: {line[:200]}"
            if a.chip == "s3" and a.mode in ("smoke", "nocard") and S3_SCAN_BAD.search(line):
                failure = f"the scan is not modelled: {line[:200]}"
            if a.chip == "s3" and a.mode in ("smoke", "nocard", "probe") and (S3_DBUF_BAD if dbuf else S3_SINGLE_BAD).search(line):
                failure = f"not {'double' if dbuf else 'single'}-buffered as asked: {line[:200]}"
            if failure:
                # The register dump and backtrace that follow, for the log.
                for _ in range(40):
                    more = p.stdout.readline()
                    if not more:
                        break
                    lf.write(more)
                    lines.append(ANSI.sub("", more.rstrip("\n")))
                break
            if a.mode == "heapmap":
                if SMOKE[4][1].search(line):
                    gifs += 1
                if re.search(r"heapmap: report \d+ end", line):
                    seen["report"] = line
                continue
            if a.mode == "leak":
                if SMOKE[4][1].search(line):
                    gifs += 1
                m = CENSUS.search(line)
                if m:
                    census.append((gifs, int(m[1]), int(m[2])))
                # 10 GIFs to warm up, then 60 more, with census lines after;
                # on to LEAK_GIFS_MAX while the halves do not compare flat.
                if m and len([c for c in census if c[0] >= LEAK_WARM + LEAK_GIFS]) >= 3 and len([c for c in census if c[0] >= LEAK_WARM]) >= 8:
                    if leak_halves(census)[5] or gifs >= LEAK_WARM + LEAK_GIFS_MAX:
                        break
            elif a.mode == "rig":
                m = HEARTBEAT_FLOOR.search(line)
                if m:
                    floors.append(int(m[1]))
                if SMOKE[4][1].search(line):
                    gifs += 1
                m = RIG_BUILT.search(line)
                if m:
                    built = (line, int(m[1]), int(m[2]), m[3])
                if RIG_FAILED.search(line) and not built:
                    failure = f"the build failed: {line[:200]}"
                    break
                if built and gifs >= a.min_gifs:
                    break
            elif a.mode == "nocard":
                for name, rx in nocard_want:
                    if name not in seen and rx.search(line):
                        seen[name] = line
                if len(seen) == len(nocard_want):
                    break
            elif a.mode == "smoke":
                for name, rx in smoke_want:
                    if name not in seen and rx.search(line) and name != "GIFs from the playlist":
                        # (Two `s3panel:` lines with flips, 30 s apart: the counters judged over a
                        # while of play, the heap read in it.)
                        if name == "flips made":
                            panel_lines += 1
                            if panel_lines < 2:
                                continue
                        seen[name] = line
                if SMOKE[4][1].search(line):
                    gifs += 1
                    seen.setdefault("GIFs from the playlist", line)
                if len(seen) == len(smoke_want) and gifs >= a.min_gifs:
                    break
            else:
                m = GOLDEN.search(line)
                if m:
                    golden = (line, int(m[1]), int(m[2]))
                m = BUNDLED.search(line)
                if m:
                    bundled = (line, int(m[1]), int(m[2]), m[3], m[4])
                m = REFS.search(line)
                if m:
                    refs = (line, m[1], m[2])
                m = SWAP.search(line)
                if m:
                    swap = (line, m[1], m[2])
                m = SWAP_CARD.search(line)
                if m:
                    swap_card = (line, m[1])
                m = SETTINGS.search(line)
                if m:
                    settings_file = (line, m[1])
                m = RAW.search(line)
                if m:
                    raw_reads = (line, int(m[1]), int(m[2]), int(m[3]))
                m = NAMES.search(line)
                if m:
                    names_file = (line, int(m[1]), int(m[2]))
                m = READAHEAD.search(line)
                if m:
                    readahead = (line, m[2], int(m[3]) if m[3] else 0)
                m = PAINT.search(line)
                if m:
                    paint = (line, int(m[1]), int(m[2]))
                if "psi-probe:" in line:
                    for d in DIFFER.finditer(line):
                        if int(d[1]) > 0:
                            differ_bad.append(line)
                if "psi-probe: done" in line:
                    done_at = line
                    break
        stop.set()
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    p.wait()
    took = time.time() - t0
    print(f"emu: {len(lines)} console lines, {took:.0f} s wall; log {log}")

    def die(msg):
        print(f"EMU_{a.mode.upper()}_FAIL: {msg}")
        print(f"--- last console lines of {log}:")
        print("\n".join(l[:200] for l in lines[-15:]))
        sys.exit(1)

    def golden_checks():
        """The golden frames, VM and JIT, each held to what it may skip: (VM line, JIT line).
        A skip is said line by line and counted in its summary: the two agree, so a skip
        never passes as a match, and a heap stop (`not run`) fails."""
        vg = [m for m in (VM_GOLDEN.search(l) for l in lines) if m]
        if len(vg) != 1:
            die(f"{len(vg)} `vm: golden frames` lines (want one)")
        v_ok, v_bad, v_skip, v_not, v_cases = (int(vg[0][i]) for i in range(1, 6))
        v_said = sum(1 for l in lines if VM_SKIP.search(l))
        if v_ok == 0 or v_bad != 0 or v_not != 0 or v_skip > a.vm_skips or v_said != v_skip or v_cases == 0:
            die(f"VM golden frames: {v_ok} match, {v_bad} differ, {v_skip} skipped ({v_said} said; at most {a.vm_skips}), {v_not} not run of {v_cases} cases")
        kg = [m for m in (JIT_GOLDEN.search(l) for l in lines) if m]
        if len(kg) != 1:
            die(f"{len(kg)} `jit2: golden frames through kernels` lines (want one)")
        k_ok, k_bad, k_vm, k_why, k_skip = int(kg[0][1]), int(kg[0][2]), int(kg[0][3]), kg[0][4], int(kg[0][5] or 0)
        k_said = sum(1 for l in lines if JIT_SKIP.search(l))
        if k_ok == 0 or k_bad != 0 or k_vm != 0 or k_skip > a.jit_skips or k_said != k_skip:
            die(f"golden frames through kernels: {k_ok} match, {k_bad} differ, {k_vm} on the VM {k_why}, {k_skip} skipped ({k_said} said; at most {a.jit_skips})")
        # The whole count is the two's.
        if golden and golden[1] != v_ok + k_ok:
            die(f"golden frames: {golden[1]} match, but the VM's {v_ok} and the kernels' {k_ok}")
        return (v_ok, v_skip, v_cases), (k_ok, k_vm, k_skip)

    def s3_report():
        """The S3's buffers: their checks (double-buffered) and the heap before and after the
        driver started and during play (`s3mem` lines)."""
        if a.chip != "s3":
            return
        if dbuf:
            ok, why = s3panel_checks(lines)
            if why:
                die(why)
            m = next((m for m in (S3_DBUF_LINE.search(l) for l in lines) if m), None)
            fb, desc, n, refresh, hb, lb, ha, la = (int(x) for x in m.groups())
            if refresh == 0:
                die("double-buffered with no refresh timed")
            print(f"pass  buffers 2: frame buffers 2 x {fb} B, rings 2 x {desc} B ({n} descriptors), refresh {refresh} us")
            print(f"pass  {ok[0]}")
            sh = [m for m in (S3_SHOWN.search(l) for l in lines) if m]
            if sh:
                print(f"      frames shown 1 / 2 / 3+ refreshes: {sh[-1][1]} / {sh[-1][2]} / {sh[-1][3]}")
        else:
            m = next((m for m in (S3_SINGLE_LINE.search(l) for l in lines) if m), None)
            want = "double buffering did not start" if a.dbuf_test else "asked"
            if not m:
                die(f"no `panel: single-buffered ({want})` line")
            if m[1] != want:
                die(f"single-buffered, but not {want!r}: {m[0][:200]}")
            hb, lb, ha, la = (int(x) for x in m.groups()[1:])
            print(f"pass  buffers 1 ({want}{', forced: dbuf_test ' + a.dbuf_test if a.dbuf_test else ''}): the beam raced")
        print(f"      internal heap at the driver's start: {hb} B free (largest {lb}) before, {ha} ({la}) after: {hb - ha} B taken")
        mem = [m for m in (S3_MEM.search(l) for l in lines) if m]
        if mem:
            print(f"      internal heap while playing (s3mem, {len(mem)} lines): last {mem[-1][2]} B free, largest {mem[-1][3]}, "
                  f"lowest since boot {mem[-1][4]} (at {mem[-1][1]} s)")

    if failure:
        die(failure)
    if booted_sha is None:
        die("no `ELF file SHA256:` line at boot: cannot tell which app ran")
    if a.mode == "heapmap":
        if "report" not in seen or gifs == 0:
            die(f"no heap map report or no GIF within {seconds} emulated s / {wall} s wall (GIF starts {gifs})")
        n = sum(1 for l in lines if "heapmap:" in l)
        print(f"pass  {n} heapmap lines, GIF starts {gifs}")
        print(f"EMU_HEAPMAP_OK ({took:.0f} s wall)")
        return
    if a.mode == "leak":
        # The census swings with what is held at the sample (a decoder's
        # pieces, the ring or not): the least of the first half of the
        # samples after the warm-up against the least of the second half.
        after = [c for c in census if c[0] >= LEAK_WARM]
        if len(after) < 6 or after[-1][0] < LEAK_WARM + LEAK_GIFS:
            die(f"not enough census lines ({len(after)} after the warm-up) within {seconds} emulated s (GIF starts {gifs})")
        b0, b1, y0, y1, span, flat = leak_halves(census)
        print(f"census: {len(census)} lines; least blocks {b0} -> {b1}, least allocated {y0} -> {y1} B, first half against second, over {span} GIFs")
        # A std thread's leftovers were ~4 blocks and ~190 B a GIF: 40 GIFs
        # were ~160 blocks and ~7.6 KB. Flat means within one GIF's own
        # churn (a decoder's pieces, the ring held or not).
        if not flat:
            die(f"the heap grew across {span} GIFs: blocks {b0} -> {b1}, allocated {y0} -> {y1} B")
        print(f"EMU_LEAK_OK ({took:.0f} s wall)")
        return
    if a.mode == "rig":
        if floors:
            print(f"heartbeat heap floors: lowest {min(floors)} B over {len(floors)} heartbeats")
        if not built:
            die(f"no `fat index: built` within {seconds} emulated s / {wall} s wall (GIF starts {gifs})")
        if built[1] == 0 or built[3] != "false":
            die(f"the build did not leave a current index: {built[0][:230]}")
        if built[2] != 0:
            die(f"transitions were cut during the build: {built[0][:230]}")
        print(f"pass  build: {built[0][:300]}")
        print(f"pass  GIF starts: {gifs}")
        print(f"EMU_RIG_OK ({took:.0f} s wall)")
        return
    if a.mode == "nocard":
        missing = [n for n, _ in nocard_want if n not in seen]
        if missing:
            die(f"not seen within {seconds} emulated s / {wall} s wall: {missing}")
        for n, _ in nocard_want:
            print(f"pass  {n}: {seen[n][:170]}")
        s3_report()
        if a.chip == "s3":
            print("      (the address-pin k/n below is meaningless in the emulator, which does not loop the panel's"
                  " output back to the pins; bench: the current register ~97%, one early ~95%, one late ~80%)")
            for l in lines:
                if "scan: register " in l or "scan: the racer reads" in l:
                    print(f"      {l[:200]}")
        print(f"EMU_NOCARD_OK ({took:.0f} s wall)")
        return
    if a.mode == "smoke":
        missing = [n for n, _ in smoke_want if n not in seen]
        if missing or gifs < a.min_gifs:
            die(f"not seen within {seconds} emulated s / {wall} s wall: {missing or ''} (GIF starts {gifs}/{a.min_gifs})")
        for n, _ in smoke_want:
            print(f"pass  {n}: {seen[n][:170]}")
        s3_report()
        print(f"pass  GIF starts: {gifs}")
        print(f"EMU_SMOKE_OK ({took:.0f} s wall)")
    else:
        if not done_at:
            die(f"no `psi-probe: done` within {seconds} emulated s / {wall} s wall")
        if differ_bad:
            die("differ with a non-zero count:\n" + "\n".join(differ_bad))
        # No card (psi_probe::run_nocard): the bundled Formulas, the JIT
        # spike's kernels and the golden frames (VM and JIT), nothing else.
        if a.no_card:
            if "psi-probe: done: no card" not in done_at:
                die(f"not the no-card probe's done line: {done_at[:200]}")
            if not golden:
                die("the golden-frames result line is missing")
            if golden[1] == 0 or golden[2] != 0:
                die(f"golden frames: {golden[1]} match, {golden[2]} differ")
            if not bundled:
                die("the bundled-formulas line is missing")
            # Offline (the image is seeded `network` = `off`), a Formula that
            # shows the time refuses to open, by design: those, and only those.
            clockless = sum(1 for l in lines if re.search(r"psi-probe: bundled \S+: did not open: this Formula shows the time, and the display has no clock with WiFi off", l))
            if bundled[1] == 0 or bundled[2] != clockless or bundled[3] != "refused" or bundled[4] != "refused":
                die(f"bundled formulas: {bundled[0]} ({clockless} refused as clock Formulas offline)")
            # The goldens through the VM and the JIT's kernels (vm_goldens,
            # jit2::goldens): some matched, none differ, none fell back to the
            # VM (the JIT gate's refusal or an emit error), none stopped for
            # the heap, and none skipped for the probe's heap unless
            # --vm-skips/--jit-skips allow a few: else the golden line above
            # could pass on part of them.
            (v_ok, v_skip, v_cases), (k_ok, k_vm, k_skip) = golden_checks()
            # The JIT spike's three kernels, each: the tiny one returned 42
            # from every block it ran from, the call one gave the direct
            # call's value, the floor one the VM's bytes.
            jit = [l for l in lines if re.search(r"psi-probe: jit2?: ", l)]
            tiny = [l for l in jit if "psi-probe: jit: tiny kernel at" in l]
            call = [l for l in jit if "psi-probe: jit: call kernel at" in l]
            floor = [l for l in jit if "psi-probe: jit: floor kernel against the VM at four times:" in l]
            spike = [
                ("tiny", tiny and all(re.search(r"returned 42 \(want 42\)", l) for l in tiny)),
                ("call", len(call) == 1 and "(the same)" in call[0]),
                ("floor", len(floor) == 1 and re.search(r": 0 of [1-9]\d* bytes differ", floor[0]) is not None),
            ]
            bad_spike = [n for n, good in spike if not good]
            if bad_spike:
                die(f"the JIT spike's kernels not as the VM: {bad_spike}\n" + "\n".join(l[:200] for l in jit if "kernel" in l))
            print("--- correctness lines:")
            for l in lines:
                if PROBE_KEYS.search(l) or re.search(r"psi-probe: jit: (tiny|call|floor) kernel|psi-probe: jit: block 0|psi-probe: jit: exec heap|psi-probe: jit2: golden frames through kernels", l):
                    print(l[:230])
            print(f"golden: {golden[1]} match, {golden[2]} differ; VM {v_ok} match, {v_skip} skipped of {v_cases} cases; through kernels: {k_ok} match, {k_vm} on the VM, {k_skip} skipped; JIT spike kernels tiny ({len(tiny)}), call, floor as the VM")
            print(f"EMU_PROBE_OK ({took:.0f} s wall)")
            return
        # The psi-refresh image (firmware/src/psi_probe/refresh.rs): the
        # goldens (VM and kernels), then every row measured, none failed.
        # (Correctness only: an emulator's timings mean nothing.)
        if "psi-probe: done: refresh" in done_at:
            if not golden:
                die("the golden-frames result line is missing")
            if golden[1] == 0 or golden[2] != 0:
                die(f"golden frames: {golden[1]} match, {golden[2]} differ")
            (v_ok, v_skip, v_cases), (k_ok, k_vm, k_skip) = golden_checks()
            rows = [l for l in lines if "psi-probe: refresh|" in l]
            failed = [l for l in lines if "psi-probe: refresh-failed|" in l]
            summ = [re.search(r"psi-probe: refresh rows: (\d+) measured, (\d+) failed, of (\d+)", l) for l in lines]
            summ = [m for m in summ if m]
            if not summ:
                die("the refresh rows' summary line is missing")
            n, f, of = (int(x) for x in summ[-1].groups())
            if failed or f or n != of or n == 0:
                die(f"refresh rows: {n} measured, {f} failed, of {of}\n" + "\n".join(l[:300] for l in failed))
            print("--- refresh rows:")
            for l in rows:
                print(l[l.index("psi-probe:"):][:300])
            print(f"golden: {golden[1]} match, {golden[2]} differ; VM {v_ok} match, {v_skip} skipped of {v_cases} cases; through kernels: {k_ok} match, {k_vm} on the VM, {k_skip} skipped; refresh rows {n} of {of}")
            print(f"EMU_PROBE_OK ({took:.0f} s wall)")
            return
        # The paint probe's image (`make emu-image-paint`): its own summary
        # line (each case's kernel frames against the VM's), nothing else.
        if "psi-probe: done: paint" in done_at:
            if not paint:
                die("the paint rows' summary line is missing")
            if paint[1] == 0 or paint[2] != 0:
                die(f"paint rows: {paint[0]}")
            print("--- correctness lines:")
            for l in lines:
                if PROBE_KEYS.search(l):
                    print(l[:300])
            print(f"paint: {paint[1]} cases, {paint[2]} differ")
            print(f"EMU_PROBE_OK ({took:.0f} s wall)")
            return
        if not golden:
            die("the golden-frames result line is missing")
        if golden[1] == 0 or golden[2] != 0:
            die(f"golden frames: {golden[1]} match, {golden[2]} differ")
        (v_ok, v_skip, v_cases), (k_ok, k_vm, k_skip) = golden_checks()
        # Every bundled Formula opens through the real path, and a short heap
        # refuses Endless road (far short, and just short of what its open
        # takes) instead of aborting.
        if not bundled:
            die("the bundled-formulas line is missing")
        if bundled[1] == 0 or bundled[2] != 0 or bundled[3] != "refused" or bundled[4] != "refused":
            die(f"bundled formulas: {bundled[0]}")
        # Formulas by reference: a bundled one by name, the card's .psi file.
        if not refs:
            die("the formulas-by-reference line is missing")
        if refs[1] != "played" or refs[2] != "played":
            die(f"formulas by reference: {refs[0]}")
        # A formula over a formula with the heap short (Engine::retune): played
        # once the one on screen is let go; refused when even that is short.
        if not swap:
            die("the formula-over-formula line is missing")
        # (The second case cannot be made when the Formula on screen holds
        # more than Endless road's open takes: the player loads compiled
        # Formulas now, and Time gate holds more.)
        if swap[1] != "played" or not (swap[2] in ("refused, Time gate over again", "refused, the playlist on") or swap[2].startswith("not constructible")):
            die(f"formula over formula: {swap[0]}")
        # A card Formula over a card Formula (the same file written anew, the
        # same within a skip's transition, another): each played.
        if not swap_card:
            die("the card-formula-over-card-formula line is missing")
        if swap_card[1] != "all played":
            die(f"card formula over card formula: {swap_card[0]}")
        # The player's raw card reads (fatidx): every file read raw matches
        # FatFs's bytes, and some were read raw.
        # The settings file on the card: a save cut between its renames
        # (a power cut there) loads the new settings.
        if not settings_file:
            die("the settings-file line is missing")
        if settings_file[1] != "loads the new settings":
            die(f"settings file: {settings_file[0]}")
        if not raw_reads:
            die("the raw-reads line is missing")
        if raw_reads[1] == 0 or raw_reads[2] != 0 or raw_reads[3] == 0:
            die(f"raw reads: {raw_reads[0]}")
        # The names file: every folder's names as its listing has them.
        if not names_file:
            die("the names-file line is missing")
        if names_file[1] == 0 or names_file[2] != 0:
            die(f"names file: {names_file[0]}")
        # The read-ahead: the same bytes as FatFs, and some served from it.
        if not readahead:
            die("the read-ahead line is missing")
        if readahead[1] != "the same as FatFs's" or readahead[2] == 0:
            die(f"read-ahead: {readahead[0]}")
        print("--- correctness lines:")
        for l in lines:
            if PROBE_KEYS.search(l):
                print(l[:230])
        print(f"golden: {golden[1]} match, {golden[2]} differ; VM {v_ok} match, {v_skip} skipped of {v_cases} cases; through kernels: {k_ok} match, {k_vm} on the VM, {k_skip} skipped")
        print(f"EMU_PROBE_OK ({took:.0f} s wall)")


def offline(a, sim, rom, want_sha):
    """The offline lane (offline_lane.py), in its own network namespace like the API lane's:
    its second boot joins the virtual access point."""
    import offline_lane
    if os.environ.get("EMU_API_NETNS") != "1":
        if not shutil.which("unshare"):
            sys.exit("EMU_OFFLINE_FAIL: no `unshare` (util-linux): the lane runs in its own network namespace")
        env = {**os.environ, "EMU_API_NETNS": "1"}
        os.execvpe("unshare", ["unshare", "--user", "--map-root-user", "--net", "--", sys.executable, __file__, *sys.argv[1:]], env)
    ip = shutil.which("ip") or next((p for p in ("/usr/sbin/ip", "/sbin/ip") if os.path.exists(p)), None)
    if not ip or subprocess.run([ip, "link", "set", "lo", "up"]).returncode != 0:
        sys.exit("EMU_OFFLINE_FAIL: cannot bring up the loopback in the lane's network namespace")
    a.emu_dir, a.want_sha = EMU_DIR, want_sha
    sys.exit(offline_lane.run(a, sim, rom, FAIL, ANSI, BOOT_SHA))


def recompile(a, sim, rom, want_sha):
    """The recompile lane (recompile_lane.py): an ABI change over a card of old compiled
    Formulas, WiFi and Remote control on, in its own network namespace like the API lane's.
    The host's builds and the seeded image are made first (outside the namespace)."""
    import recompile_lane
    try:
        if os.environ.get("EMU_API_NETNS") != "1":
            recompile_lane.host_build(EMU_DIR / "recompile")
        a.seeded = api_lane.seeded_image(a.image, EMU_DIR / "recompile", u8s={"cx_on": 1})
        if a.census_image and a.census_image.exists():
            a.census_seeded = api_lane.seeded_image(a.census_image, EMU_DIR / "recompile", u8s={"cx_on": 1})
    except (api_lane.LaneFail, subprocess.CalledProcessError) as e:
        sys.exit(f"EMU_RECOMPILE_FAIL: {e}")
    if os.environ.get("EMU_API_NETNS") != "1":
        if not shutil.which("unshare"):
            sys.exit("EMU_RECOMPILE_FAIL: no `unshare` (util-linux)")
        env = {**os.environ, "EMU_API_NETNS": "1"}
        os.execvpe("unshare", ["unshare", "--user", "--map-root-user", "--net", "--", sys.executable, __file__, *sys.argv[1:]], env)
    ip = shutil.which("ip") or next((p for p in ("/usr/sbin/ip", "/sbin/ip") if os.path.exists(p)), None)
    if not ip or subprocess.run([ip, "link", "set", "lo", "up"]).returncode != 0:
        sys.exit("EMU_RECOMPILE_FAIL: cannot bring up the loopback in the lane's network namespace")
    a.emu_dir, a.want_sha = EMU_DIR, want_sha
    sys.exit(recompile_lane.run(a, sim, rom, FAIL, ANSI))


def oom(a, sim, rom, want_sha):
    """The low-heap lane (oom_lane.py) or the WiFi soak lane (wifi_soak_lane.py), in its own
    network namespace like the API lane's."""
    if a.mode == "oom":
        import oom_lane as lane
        sub, tag = "oom", "EMU_OOM"
    elif a.mode == "outage":
        import outage_lane as lane
        sub, tag = "outage", "EMU_OUTAGE"
    elif a.mode == "resume":
        import resume_lane as lane
        sub, tag = "resume", "EMU_RESUME"
    elif a.mode == "look":
        import look_lane as lane
        sub, tag = "look", "EMU_LOOK"
    elif a.mode == "gif":
        import gif_lane as lane
        sub, tag = "gif", "EMU_GIF"
    else:
        import wifi_soak_lane as lane
        sub, tag = "wifisoak", "EMU_WIFI_SOAK"
    if os.environ.get("EMU_API_NETNS") != "1":
        try:
            # Seeded before the namespace (its nvs_partition_gen needs nothing from it).
            api_lane.seeded_image(a.image, EMU_DIR / sub)
        except api_lane.LaneFail as e:
            sys.exit(f"{tag}_FAIL: {e}")
        if not shutil.which("unshare"):
            sys.exit(f"{tag}_FAIL: no `unshare` (util-linux): the lane runs in its own network namespace")
        env = {**os.environ, "EMU_API_NETNS": "1"}
        os.execvpe("unshare", ["unshare", "--user", "--map-root-user", "--net", "--", sys.executable, __file__, *sys.argv[1:]], env)
    ip = shutil.which("ip") or next((p for p in ("/usr/sbin/ip", "/sbin/ip") if os.path.exists(p)), None)
    if not ip or subprocess.run([ip, "link", "set", "lo", "up"]).returncode != 0:
        sys.exit(f"{tag}_FAIL: cannot bring up the loopback in the lane's network namespace")
    a.emu_dir, a.want_sha = EMU_DIR, want_sha
    sys.exit(lane.run(a, sim, rom, FAIL))


def power_safe(a, sim, rom, want_sha):
    """The S3's power-safe lane (powersafe_lane.py), in its own network namespace like the API
    lane's: the power-safe boot's /api/status is read from the host."""
    import api_lane, powersafe_lane
    if os.environ.get("EMU_API_NETNS") != "1":
        try:
            # Seeded before the namespace (its nvs_partition_gen needs nothing from it).
            api_lane.seeded_image(a.image, EMU_DIR / "power-safe", extra={"ps_test": "4", "panel_bufs": str(a.buffers)})
        except api_lane.LaneFail as e:
            sys.exit(f"EMU_POWER_SAFE_FAIL: {e}")
        if not shutil.which("unshare"):
            sys.exit("EMU_POWER_SAFE_FAIL: no `unshare` (util-linux): the lane runs in its own network namespace")
        env = {**os.environ, "EMU_API_NETNS": "1"}
        os.execvpe("unshare", ["unshare", "--user", "--map-root-user", "--net", "--", sys.executable, __file__, *sys.argv[1:]], env)
    ip = shutil.which("ip") or next((p for p in ("/usr/sbin/ip", "/sbin/ip") if os.path.exists(p)), None)
    if not ip or subprocess.run([ip, "link", "set", "lo", "up"]).returncode != 0:
        sys.exit("EMU_POWER_SAFE_FAIL: cannot bring up the loopback in the lane's network namespace")
    a.emu_dir, a.want_sha = EMU_DIR, want_sha
    sys.exit(powersafe_lane.run(a, sim, rom, FAIL))


def api(a, sim, rom, want_sha):
    """The API lane (api_lane.py), inside its own network namespace: run.py runs itself again
    under `unshare -rn` (an unprivileged user and network namespace with only a loopback)."""
    for what, p in (("--www-pack", a.www_pack), ("--bundle", a.bundle), ("--psb", a.psb)):
        if not p or not p.exists():
            sys.exit(f"EMU_API_FAIL: {what} missing: {p}")
    try:
        a.seeded = api_lane.seeded_image(a.image, EMU_DIR / "api", extra={"boot_fx": api_lane.BOOT_GOOD})
        a.seeded_bad = api_lane.seeded_image(a.image, EMU_DIR / "api", extra={"boot_fx": api_lane.BOOT_BAD})
    except api_lane.LaneFail as e:
        sys.exit(f"EMU_API_FAIL: {e}")
    if os.environ.get("EMU_API_NETNS") != "1":
        if not shutil.which("unshare"):
            sys.exit("EMU_API_FAIL: no `unshare` (util-linux): the lane runs in its own network namespace")
        env = {**os.environ, "EMU_API_NETNS": "1"}
        os.execvpe("unshare", ["unshare", "--user", "--map-root-user", "--net", "--", sys.executable, __file__, *sys.argv[1:]], env)
    ip = shutil.which("ip") or next((p for p in ("/usr/sbin/ip", "/sbin/ip") if os.path.exists(p)), None)
    if not ip or subprocess.run([ip, "link", "set", "lo", "up"]).returncode != 0:
        sys.exit("EMU_API_FAIL: cannot bring up the loopback in the lane's network namespace")
    a.emu_dir, a.want_sha = EMU_DIR, want_sha
    sys.exit(api_lane.run(a, sim, rom, FAIL))


main()
