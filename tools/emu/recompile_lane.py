"""The recompile lane (`make emu-recompile`, run by `run.py recompile`): an update that
changes the compiled format (the psb ABI) over a card whose Formulas were compiled by the
firmware before it, on a panel with WiFi and Remote control on.

A test panel (2026-12-01, ABI 3 -> 4): after the update every card Formula stayed "short
of memory" (8 of 8, none prepared, for 5+ minutes; 55-67 KB free while GIFs played, the
compile's gate asking ~75 KB plus the source's estimate and a 32 KB block) and none played.

The card: eight Formula pairs as that panel had them (the gallery's Neon city, a second
copy of it at ~22 KB, Rift patrol, Road v2 (23 KB), Storm front, Waterfall, Copper sky, a
Big clock remix), each `.psb` this firmware's compile of its source with the version byte
set to the old ABI (3), the card's `.psb-abi` saying 3; and one Formula too big for the
panel to compile at all (its token list alone wants a ~120 KB block: the red case), with
no compiled file. The image: the release build (`emu-image-smoke`), WiFi credentials and
Remote control's switch seeded into NVS, booted on the emulator's virtual access point in
the lane's own network namespace, GIFs playing from the card.

It must:
  - prepare all eight within `PREPARE_S` emulated seconds of boot, each `.psb` on the card
    afterwards byte for byte the host's `psi build` of its source (the new ABI);
  - never play an old `.psb` (no "<- " line for a card Formula before it is prepared);
  - say the red one plainly: `/api/status` `card_formulas.unprepared` 1, and its
    "short of memory" line with what it needs, never silence;
  - take the web app's way for it: the host's `.psb` PUT over HTTP, then the counts follow
    (`unprepared` 0) without a restart;
  - count a deleted Formula at once (a DELETE of one pair: `sources` one less, no restart).
"""
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import api_lane
from api_lane import Emulator, Api, LaneFail, machine, WIFI, PORT
import offline_lane

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
# Emulated seconds the boot runs for, and by when the eight must be prepared.
SECONDS = 600
PREPARE_S = 240
OLD_ABI = 3
EIGHT = ["neon-city", "neon-city-2", "rift-patrol", "road-v2", "storm-front", "waterfall", "copper-sky", "big-clock-remix"]
RED = "too-big"
PREPARED = re.compile(r"formulas: /formulas/(\S+)\.psi prepared for the panel \(([^)]*)\): (\d+) B in (\d+) ms; heap (\d+) B free before, (\d+) B at the lowest; compile stack (\d+) B left")
SHORT = re.compile(r"formulas: /formulas/(\S+)\.psi: short of memory for now \((\d+) B free, (\d+) B needed; largest block (\d+) B, needs (\d+) B and (\d+) B\)")
PLAYED = re.compile(r"\] /formulas/(\S+)\.psi <- ")
CHECKED = re.compile(r"boot: card Formulas checked")
NET_UP = re.compile(r"\[net\] (worker started|ready)")
RECOUNT = re.compile(r"formulas: counted again after a change on the card: (\d+) on the card, (\d+) ready, (\d+) need preparing")


def sources() -> dict[str, bytes]:
    """The nine sources: the eight as the test panel had them, and the red one."""
    f = REPO / "opendmd-web" / "formulas"
    neon = (f / "neon-city.psi").read_text()
    # A second Neon city at ~22 KB: its name changed, a long comment at its end (as a
    # remix with notes is).
    neon2 = neon.replace('name "Neon city"', 'name "Neon city 2"', 1)
    note = "-- " + "a remix's notes, kept with it on the card. " * 2 + "\n"
    while len(neon2) < 22_000:
        neon2 += note
    big = (f / "big-clock.psi").read_text().replace('name "Big clock"', 'name "Big clock remix"', 1)
    out = {
        "neon-city": neon.encode(),
        "neon-city-2": neon2.encode(),
        "rift-patrol": (f / "rift-patrol.psi").read_bytes(),
        "road-v2": (REPO / "opendmd-web" / "experiments" / "road-v2" / "road-v2.psi").read_bytes(),
        "storm-front": (f / "storm-front.psi").read_bytes(),
        "waterfall": (f / "waterfall.psi").read_bytes(),
        "copper-sky": (f / "copper-sky.psi").read_bytes(),
        "big-clock-remix": big.encode(),
    }
    lines = ['name "Too big for the panel"', "-- the panel can't prepare this one itself: its token list alone wants a ~120 KB block"]
    for i in range(0, 5000, 40):
        lines.append(f"table t{i // 40} = " + ", ".join(str((j * 7) % 10 / 10) for j in range(i, i + 40)))
    lines.append("gray(t0[floor(x * 39)] * t1[floor(y * 39)])")
    out[RED] = ("\n".join(lines) + "\n").encode()
    return out


def host_build(work: Path) -> dict[str, bytes]:
    """Each source and its host `psi build` in `work` (run before the lane's namespace)."""
    work.mkdir(parents=True, exist_ok=True)
    built = {}
    for stem, src in sources().items():
        (work / f"{stem}.psi").write_bytes(src)
        subprocess.run(["cargo", "run", "-q", "--release", "--manifest-path", str(REPO / "opendmd-psi-cli" / "Cargo.toml"), "--",
                        "build", str(work / f"{stem}.psi"), "-o", str(work / f"{stem}.psb")],
                       check=True, env={**__import__("os").environ, "RUSTUP_TOOLCHAIN": "stable"})
        built[stem] = (work / f"{stem}.psb").read_bytes()
        if not built[stem].startswith(b"PSB"):
            raise LaneFail(f"the host's build of {stem} is not a compiled Formula")
    return built


def card_files(work: Path) -> Path:
    """The card: the base card with the nine sources, the eight's old-ABI `.psb`, `.psb-abi` 3
    and a playlist of GIFs and the eight."""
    files = {}
    for stem, src in sources().items():
        files[f"/formulas/{stem}.psi"] = src
        if stem != RED:
            b = bytearray((work / f"{stem}.psb").read_bytes())
            b[3] = OLD_ABI
            files[f"/formulas/{stem}.psb"] = bytes(b)
    files["/formulas/.psb-abi"] = bytes([OLD_ABI, 0x0A])
    gifs = ["/gifs/Spectrum_Slide/SPECTRUM_SLIDE_01.gif", "/gifs/Pixel_Art/PIXEL_ART_01.gif", "/gifs/Spectrum_Slide/SPECTRUM_SLIDE_02.gif", "/gifs/Pixel_Art/PIXEL_ART_02.gif"]
    play = []
    for k, stem in enumerate(EIGHT):
        play += [gifs[k % len(gifs)], f"/formulas/{stem}.psi"]
    files["/filelist.txt"] = ("\n".join(play) + "\n").encode()
    files["/opendmd.json"] = b'{"dwell_min":4,"dwell_max":6,"shuffle":false,"boot_show":"off"}\n'
    return files


class Lane:
    def __init__(self, a, sim, rom, fail_rx):
        self.a, self.sim, self.rom, self.fail_rx = a, sim, rom, fail_rx
        self.work = Path(a.emu_dir) / "recompile"
        self.logs = Path(a.emu_dir) / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.stamp = time.strftime("%Y%m%d-%H%M%S")
        self.passes = []

    def ok(self, name, detail):
        line = f"pass  {name}: {detail}"
        self.passes.append(line)
        print(line, flush=True)

    def run(self):
        built = {p.stem: p.read_bytes() for p in self.work.glob("*.psb")}
        card = offline_lane.make_card(self.a.card, self.work / "card.img", card_files(self.work))
        out = self.work / "card-out.img"
        shutil.copyfile(card, out)
        cmd = [*machine(self.sim, "esp32", self.a.seeded, self.rom, ["--sd-rw", str(out)]),
               "--max-seconds", str(SECONDS), "--console", "uart0",
               "--wifi", WIFI, "--net", "nat", "--hostfwd", f"tcp:127.0.0.1:{PORT}-:80", "--no-dump", "--no-reboot"]
        e = Emulator(cmd, {"PATH": "/usr/bin:/bin", "HOME": str(Path.home())}, self.logs / f"recompile-{self.stamp}.log", self.fail_rx, "R")
        e.start()
        api = Api(e)
        try:
            self.boot(e, api, built)
        finally:
            if not e.done:
                e.kill()
        print(f"recompile: log {e.log}", flush=True)

    def wait_status(self, api, cond, timeout, what):
        end = time.time() + timeout
        st = None
        while time.time() < end:
            api.emu.check()
            try:
                st = api.status()
                if cond(st.get("card_formulas") or {}):
                    return st
            except LaneFail:
                pass
            time.sleep(3)
        raise LaneFail(f"{what}: card_formulas {json.dumps((st or {}).get('card_formulas'))}")

    def boot(self, e, api, built):
        _, m = e.wait_for(re.compile(r"ELF file SHA256:\s+([0-9a-f]+)"), 120, what="the ELF SHA256 line")
        if not self.a.want_sha.startswith(m[1]):
            raise LaneFail(f"the booted app ({m[1]}) is not {self.a.image}")
        st = api.wait_up(900)
        # (The first answer can come during a reconnect: a station within a minute.)
        end = time.time() + 120
        while st.get("wifi") != "sta" and time.time() < end:
            time.sleep(3)
            try:
                st = api.status()
            except LaneFail:
                pass
        self.expect(st.get("wifi") == "sta", "boot", f"not a station: {st.get('wifi')}")
        cx = (st.get("connect") or {})
        self.ok("boot", f"{st.get('version')}: a station on the virtual AP, Remote control {json.dumps(cx)[:80]}")
        # All eight prepared, the red one said.
        # (The base card has a Formula of its own besides the nine: all but the red one ready.)
        st = self.wait_status(api, lambda c: c.get("sources", 0) >= 9 and c.get("current", 0) + c.get("prepared", 0) == c["sources"] - 1, PREPARE_S * 1.5,
                              f"the eight were not all prepared within {PREPARE_S} s")
        c = st["card_formulas"]
        got = {m[1]: m for _, m in e.find(PREPARED)}
        for stem in EIGHT:
            self.expect(stem in got, "prepared", f"/formulas/{stem}.psi: no prepared line")
            mm = got[stem]
            self.ok(f"{stem} prepared", f"{mm[2]}: {mm[3]} B in {mm[4]} ms; heap {mm[5]} B free before, {mm[6]} B at the lowest; stack {mm[7]} B left")
        net = e.find(NET_UP)
        chk = e.find(CHECKED)
        if net and chk:
            self.ok("before the network", f"the boot's pass ended before the network started ({'yes' if chk[0][0] < net[0][0] else 'NO'})")
        self.expect(c.get("unprepared") == 1, "red", f"unprepared {c.get('unprepared')} (want 1: {RED})")
        shorts = [mm for _, mm in e.find(SHORT) if mm[1] == RED]
        self.expect(shorts, "red", f"no 'short of memory' line for {RED}")
        s = shorts[0]
        self.ok("red said", f"{RED}: unprepared 1 in the status; '{s[0][:150]}'")
        # Nothing old played: every card Formula's first play after its prepared line.
        for i, mm in e.find(PLAYED):
            stem = mm[1]
            if stem in got:
                p_i = next(j for j, x in e.find(PREPARED) if x[1] == stem)
                self.expect(i > p_i, "stale", f"/formulas/{stem}.psi played before it was prepared")
        self.ok("nothing stale", f"{len(e.find(PLAYED))} card Formula plays, each after its prepare")
        # The web app's way for the red one: its .psb PUT (the host's bytes).
        code, _, _ = api.raw("PUT", f"/api/files/formulas/{RED}.psb", built[RED])
        self.expect(code in (200, 201, 204), "web app", f"PUT {RED}.psb: {code}")
        n = c["sources"]
        st = self.wait_status(api, lambda c: c.get("unprepared") == 0 and c.get("current", 0) + c.get("prepared", 0) == n, 120,
                              "the counts did not follow the web app's write")
        self.ok("web app prepares", f"{RED}.psb written over HTTP: counted again, {json.dumps(st['card_formulas'])}")
        # A deleted pair: counted at once.
        for ext in ("psi", "psb"):
            code, _, _ = api.raw("DELETE", f"/api/files/formulas/waterfall.{ext}")
            self.expect(code in (200, 204), "delete", f"DELETE waterfall.{ext}: {code}")
        st = self.wait_status(api, lambda c: c.get("sources") == n - 1, 120, "a deleted Formula still counted")
        self.ok("delete counted", f"sources {st['card_formulas']['sources']} after the delete, no restart")
        e.kill()
        time.sleep(1)
        # The card written: each .psb the host's build.
        for stem in EIGHT:
            if stem == "waterfall":
                continue
            dst = self.work / f"out-{stem}.psb"
            dst.unlink(missing_ok=True)
            subprocess.run(["mcopy", "-o", "-i", str(self.work / "card-out.img"), f"::/formulas/{stem}.psb", str(dst)], check=True,
                           env={"MTOOLS_SKIP_CHECK": "1", "PATH": "/usr/bin:/bin"})
            self.expect(dst.read_bytes() == built[stem], "same as host", f"/formulas/{stem}.psb is not the host's psi build")
        self.ok("same as host", "each prepared .psb on the card is the host's psi build of its source")

    def expect(self, cond, name, detail):
        if not cond:
            raise LaneFail(f"{name}: {detail}")


def run(a, sim, rom, fail_rx, ansi) -> int:
    api_lane.ANSI = ansi
    lane = Lane(a, sim, rom, fail_rx)
    t0 = time.time()
    try:
        lane.run()
    except LaneFail as ex:
        print(f"EMU_RECOMPILE_FAIL: {ex}")
        return 1
    print(f"EMU_RECOMPILE_OK ({len(lane.passes)} checks, {time.time() - t0:.0f} s wall)")
    return 0
