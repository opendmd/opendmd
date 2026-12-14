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
OLD_ABI = 4
# This version's (opendmd-psi psb::ABI).
NEW_ABI = 5
EIGHT = ["neon-city", "neon-city-2", "rift-patrol", "road-v2", "storm-front", "waterfall", "copper-sky", "big-clock-remix"]
RED = "too-big"
FILLER = b'name "Filler"\nrgb(frac(x + t / 3), y, 0.5)\n'
FILLERS = 100
GIFS = ["/gifs/Spectrum_Slide/SPECTRUM_SLIDE_01.gif", "/gifs/Pixel_Art/PIXEL_ART_01.gif", "/gifs/Spectrum_Slide/SPECTRUM_SLIDE_02.gif", "/gifs/Pixel_Art/PIXEL_ART_02.gif"]
MT_ENV = {"MTOOLS_SKIP_CHECK": "1", "PATH": "/usr/bin:/bin"}
REFUSED = re.compile(r"skipping /formulas/(\S+)\.psi: ")
NOTED = re.compile(r"formulas: a compiled file the panel refused is prepared again at the next start")
CUT = re.compile(r"formulas: the boot's time for preparing Formulas is up")
PUT_BACK = re.compile(r"formulas: /formulas/(\S+)\.psb put back from \.abi(\d+)/")
KEPT = re.compile(r"formulas: /formulas/(\S+)\.psb \(format (\d+)\) kept in \.abi(\d+)/")
HANDED = re.compile(r"boot: card handed over (\d+) ms after the boot task started")


def source_sum(text: bytes) -> str:
    """The firmware's sum of a source (`card_formulas::source_sum`): its length and FNV-1a 64."""
    h = 0xCBF29CE484222325
    for x in text:
        h = ((h ^ x) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{len(text)} {h:016x}"


def card_read(img: Path, path: str, dst: Path) -> bytes | None:
    """`path` on the card image `img`, or None."""
    dst.unlink(missing_ok=True)
    r = subprocess.run(["mcopy", "-o", "-i", str(img), "::" + path, str(dst)], env=MT_ENV, capture_output=True)
    return dst.read_bytes() if r.returncode == 0 and dst.exists() else None


def card_with_dirs(base: Path, out: Path, files: dict[str, bytes]) -> Path:
    """`offline_lane.make_card`, the folders of `files` made first (in order: a file copied
    later is newer)."""
    shutil.copyfile(base, out)
    for d in sorted({p.rsplit("/", 1)[0] for p in files if p.count("/") > 2}):
        subprocess.run(["mmd", "-D", "s", "-i", str(out), "::" + d], env=MT_ENV, capture_output=True)
    return offline_lane.make_card(out, out.with_suffix(".2.img"), files)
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
    # Boot E's fillers (one text, one build).
    (work / "filler.src").write_bytes(FILLER)
    subprocess.run(["cargo", "run", "-q", "--release", "--manifest-path", str(REPO / "opendmd-psi-cli" / "Cargo.toml"), "--",
                    "build", str(work / "filler.src"), "-o", str(work / "filler.bin")],
                   check=True, env={**__import__("os").environ, "RUSTUP_TOOLCHAIN": "stable"})
    return built


def old(work: Path, stem: str) -> bytes:
    """The host's build of `stem` with the old ABI's version byte: the firmware before's."""
    b = bytearray((work / f"{stem}.psb").read_bytes())
    b[3] = OLD_ABI
    return bytes(b)


def card_files(work: Path) -> Path:
    """The card: the base card with the nine sources, every one's old-ABI `.psb` (the red one's
    too: it is refused at every play, and noted once), `.psb-abi` 3 and a playlist of GIFs, the
    eight and the red one."""
    files = {}
    for stem, src in sources().items():
        files[f"/formulas/{stem}.psi"] = src
        files[f"/formulas/{stem}.psb"] = old(work, stem)
    files["/formulas/.psb-abi"] = bytes([OLD_ABI, 0x0A])
    play = []
    for k, stem in enumerate(EIGHT + [RED, RED]):
        play += [GIFS[k % len(GIFS)], f"/formulas/{stem}.psi"]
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

    def emu(self, label, image: Path, card: Path, seconds=SECONDS):
        out = self.work / f"card-out-{label}.img"
        shutil.copyfile(card, out)
        cmd = [*machine(self.sim, "esp32", image, self.rom, ["--sd-rw", str(out)]),
               "--max-seconds", str(seconds), "--console", "uart0",
               "--wifi", WIFI, "--net", "nat", "--hostfwd", f"tcp:127.0.0.1:{PORT}-:80", "--no-dump", "--no-reboot"]
        e = Emulator(cmd, {"PATH": "/usr/bin:/bin", "HOME": str(Path.home())}, self.logs / f"recompile-{self.stamp}-{label}.log", self.fail_rx, label)
        e.start()
        return e, Api(e), out

    def run(self):
        built = {p.stem: p.read_bytes() for p in self.work.glob("*.psb")}
        self.built = built
        card = offline_lane.make_card(self.a.card, self.work / "card.img", card_files(self.work))
        e, api, self.out = self.emu("A", self.a.seeded, card)
        try:
            self.boot(e, api, built)
        finally:
            if not e.done:
                e.kill()
        print(f"recompile: log {e.log}", flush=True)
        self.put_back(built)
        self.written_behind(built)
        if getattr(self.a, "census_seeded", None):
            self.cut_short(built)
            self.cut_mid(built)

    def put_back(self, built):
        """Boot C, from boot A's own card: as if the previous version had run since (its files
        live again, this version's kept in `.abi{NEW_ABI}` the way the firmware keeps them: moved, their
        dates kept, each with its source's sum). Put back without a compile when the source is the
        same text; compiled when it changed (copper-sky: a newer source), or when it is another
        text with an older date (storm-front: a clock-less panel's or a copy's dates)."""
        src_card, card = self.out, self.work / "card-c.img"
        shutil.copyfile(src_card, card)
        mt = lambda *a: subprocess.run([*a], env=MT_ENV, capture_output=True, check=True)
        live = [s for s in EIGHT if s != "waterfall"]
        mt("mmd", "-D", "s", "-i", str(card), f"::/formulas/.abi{NEW_ABI}")
        for stem in live:
            text = card_read(card, f"/formulas/{stem}.psi", self.work / "s.psi")
            mt("mmove", "-i", str(card), f"::/formulas/{stem}.psb", f"::/formulas/.abi{NEW_ABI}/{stem}.psb")
            (self.work / "sum.src").write_bytes(source_sum(text).encode())
            mt("mcopy", "-o", "-i", str(card), str(self.work / "sum.src"), f"::/formulas/.abi{NEW_ABI}/{stem}.src")
            mt("mmove", "-i", str(card), f"::/formulas/.abi{OLD_ABI}/{stem}.psb", f"::/formulas/{stem}.psb")
            subprocess.run(["mdel", "-i", str(card), f"::/formulas/.abi{OLD_ABI}/{stem}.src"], env=MT_ENV, capture_output=True)
        (self.work / "abi.txt").write_bytes(bytes([OLD_ABI, 0x0A]))
        mt("mcopy", "-o", "-i", str(card), str(self.work / "abi.txt"), "::/formulas/.psb-abi")
        # Changed sources: a newer one, and another text dated in the past.
        (self.work / "c.psi").write_bytes(sources()["copper-sky"] + b"-- changed\n")
        mt("mcopy", "-o", "-i", str(card), str(self.work / "c.psi"), "::/formulas/copper-sky.psi")
        old_text = self.work / "s2.psi"
        old_text.write_bytes(sources()["storm-front"] + b"-- another text, an old date\n")
        __import__("os").utime(old_text, (946684800, 946684800))
        mt("mcopy", "-o", "-m", "-i", str(card), str(old_text), "::/formulas/storm-front.psi")
        e, api, out = self.emu("C", self.a.seeded, card, seconds=240)
        try:
            e.wait_for(CHECKED, 300, what="the boot's pass")
            back = {m[1] for _, m in e.find(PUT_BACK)}
            compiled = {m[1] for _, m in e.find(PREPARED)} & set(EIGHT)
            want_back = set(live) - {"copper-sky", "storm-front"}
            self.expect(back == want_back and compiled == {"copper-sky", "storm-front"}, "put back",
                        f"put back {sorted(back)} (want {sorted(want_back)}), compiled {sorted(compiled)} (want copper-sky, storm-front)")
        finally:
            e.kill()
        time.sleep(1)
        for stem in want_back:
            got = card_read(out, f"/formulas/{stem}.psb", self.work / "x.psb")
            kept = card_read(out, f"/formulas/.abi{OLD_ABI}/{stem}.psb", self.work / "y.psb")
            self.expect(got == built[stem] and kept == old(self.work, stem), "put back", f"/formulas/{stem}.psb not this version's, or the old one not in .abi{OLD_ABI}")
        self.ok("put back", f"from boot A's card: {len(want_back)} put back from .abi{NEW_ABI} (no compile), the old ones kept in .abi{OLD_ABI}; "
                "a changed source (newer) and another text with an older date compiled instead")

    def written_behind(self, built):
        """Boot D, from boot A's card, its record (`.psb-abi`) as A left it: the .psb files
        replaced behind the panel's back with the old format's (a downgrade's web app writes
        them, the older firmware leaves the record alone; then this version again). The record
        no longer matches the files: their headers are read, none is called current, every one
        is prepared again in the boot's pass, and none plays before it is."""
        card = self.work / "card-d.img"
        shutil.copyfile(self.out, card)
        live = [s for s in EIGHT if s != "waterfall"]
        for stem in live:
            (self.work / "d.psb").write_bytes(old(self.work, stem))
            subprocess.run(["mcopy", "-o", "-i", str(card), str(self.work / "d.psb"), f"::/formulas/{stem}.psb"], env=MT_ENV, check=True, capture_output=True)
        e, api, out = self.emu("D", self.a.seeded, card, seconds=240)
        try:
            e.wait_for(CHECKED, 300, what="the boot's pass")
            chk = e.find(CHECKED)[0][0]
            prepared = {m[1] for i, m in e.find(PREPARED) if i < chk} | {m[1] for i, m in e.find(PUT_BACK) if i < chk}
            self.expect(set(live) <= prepared, "written behind", f"prepared in the boot's pass: {sorted(prepared)} (want all of {sorted(live)})")
            summ = [m for _, m in e.find(re.compile(r"formulas: (\d+) on the card: .* in (\d+) ms"))]
            st = api.wait_up(900)
            c = st.get("card_formulas") or {}
            self.expect(c.get("current", 0) <= c.get("sources", 0) - len(live), "written behind", f"files of the old format counted current: {c}")
            for i, m in e.find(PLAYED):
                if m[1] in live:
                    self.expect(i > chk, "written behind", f"/formulas/{m[1]}.psi played before its pass")
        finally:
            e.kill()
        time.sleep(1)
        self.headers_cost(out)
        self.ok("written behind", f"old-format files under this version's record: headers read, all {len(live)} prepared in the boot's pass ({summ[0][0][:120] if summ else ''})")

    def headers_cost(self, out_d: Path):
        """Boot E: boot D's card, its record removed, and 100 more pairs (all current): every
        header read, nothing compiled; the pass's time is what reading the headers costs."""
        card = self.work / "card-e.img"
        shutil.copyfile(out_d, card)
        subprocess.run(["mdel", "-i", str(card), "::/formulas/.psb-abi"], env=MT_ENV, capture_output=True)
        files = {}
        for k in range(FILLERS):
            files[f"/formulas/fill{k:03d}.psi"] = FILLER
        for k in range(FILLERS):
            files[f"/formulas/fill{k:03d}.psb"] = (self.work / "filler.bin").read_bytes()
        card = offline_lane.make_card(card, self.work / "card-e2.img", files)
        e, api, out = self.emu("E", self.a.seeded, card, seconds=120)
        try:
            e.wait_for(CHECKED, 300, what="the boot's pass")
            summ = [m for _, m in e.find(re.compile(r"formulas: (\d+) on the card: (\d+) ready, (\d+) prepared now.* in (\d+) ms"))]
            self.expect(summ and summ[0][3] == "0", "headers", f"boot E's summary: {summ and summ[0][0]}")
            n, ms = int(summ[0][1]), int(summ[0][4])
        finally:
            e.kill()
        self.ok("headers' cost", f"{n} Formulas, every header read (no record), nothing compiled: the pass took {ms} ms")

    def cut_mid(self, built):
        """Boot F (the test image, a 60 ms budget): Road v2 (~100 ms to compile) alone and
        stale, its compile stopped by the boot's budget mid-way: tried again later, never noted
        as too slow for good (no 13-byte note beside it)."""
        files = {"/formulas/road-v2.psi": sources()["road-v2"], "/formulas/road-v2.psb": old(self.work, "road-v2"),
                 "/formulas/.psb-abi": bytes([OLD_ABI, 0x0A]), "/formulas/.test-boot-budget-ms": b"60\n",
                 "/filelist.txt": ("\n".join(GIFS) + "\n").encode()}
        card = offline_lane.make_card(self.a.card, self.work / "card-f.img", files)
        e, api, out = self.emu("F", self.a.census_seeded, card, seconds=120)
        try:
            e.wait_for(CHECKED, 300, what="the boot's pass")
            stopped = e.find(re.compile(r"formulas: /formulas/road-v2\.psi not prepared: its compile was stopped at its time"))
            slow = e.find(re.compile(r"formulas: /formulas/road-v2\.psi not prepared: its compile took too long"))
            queued = e.find(re.compile(r"formulas: the boot's time for preparing Formulas is up"))
        finally:
            e.kill()
        time.sleep(1)
        psb = card_read(out, "/formulas/road-v2.psb", self.work / "f.psb")
        self.expect(not slow and stopped and (psb is None or len(psb) != 13), "cut mid-way",
                    f"stopped {bool(stopped)}, queued {bool(queued)}, noted slow {bool(slow)}, .psb {None if psb is None else len(psb)} B")
        self.ok("cut mid-way", f"the boot's budget stopped Road v2 mid-compile ({stopped[0][1][0][-60:]}): tried again later, not noted too slow")

    def cut_short(self, built):
        """Boot B (a test image: its boot budget from the card): the boot's pass cut at 1 ms,
        the network up at once, the rest left to the retries and the web app, which prepares
        them (each .psb over HTTP)."""
        files = card_files(self.work)
        files["/formulas/.test-boot-budget-ms"] = b"1\n"
        card = offline_lane.make_card(self.a.card, self.work / "card-b.img", files)
        e, api, out = self.emu("B", self.a.census_seeded, card, seconds=400)
        try:
            e.wait_for(CHECKED, 300, what="the boot's pass")
            self.expect(bool(e.find(CUT)), "cut short", "no 'time is up' line")
            e.wait_for(HANDED, 120, what="the handover")
            handed = e.find(HANDED)
            self.expect(int(handed[0][1][1]) < 10_000, "cut short", f"handed over at {handed[0][1][1]} ms")
            st = api.wait_up(900)
            c = st.get("card_formulas") or {}
            self.expect(c.get("unprepared", 0) >= 7, "cut short", f"unprepared {c.get('unprepared')} after a 1 ms boot pass")
            for stem in EIGHT + [RED]:
                code, _, _ = api.raw("PUT", f"/api/files/formulas/{stem}.psb", built[stem])
                self.expect(code in (200, 201, 204), "cut short", f"PUT {stem}.psb: {code}")
            st = self.wait_status(api, lambda c: c.get("unprepared") == 0, 180, "the web app's writes did not make them ready")
            self.ok("cut short", f"the boot's pass stopped at its budget (handed over at {handed[0][1][1]} ms, {c.get('unprepared')} left), the web app's writes made them ready: {json.dumps(st['card_formulas'])}")
        finally:
            e.kill()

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
        self.expect(net and chk and chk[0][0] < net[0][0], "boot pass", "the boot's pass did not end before the network started")
        late = [stem for stem in EIGHT if next(i for i, x in e.find(PREPARED) if x[1] == stem) > chk[0][0]]
        self.expect(not late, "boot pass", f"prepared after the boot's pass (by a retry): {late}")
        self.ok("in the boot's pass", "all eight prepared in the boot's pass, before the network started")
        kept = {m[1] for _, m in e.find(KEPT) if m[2] == str(OLD_ABI)}
        self.expect(set(EIGHT) <= kept, "kept", f"old files kept in .abi{OLD_ABI}: {sorted(kept)}")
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
        # The red one with its old .psb: refused at every play, noted once.
        end = time.time() + 240
        while len([1 for _, m in e.find(REFUSED) if m[1] == RED]) < 3 and time.time() < end:
            time.sleep(5)
        refused = len([1 for _, m in e.find(REFUSED) if m[1] == RED])
        noted = len(e.find(NOTED))
        self.expect(refused >= 2 and noted == 1, "noted once", f"{RED} refused {refused} times, noted {noted} times (want once)")
        self.ok("noted once", f"{RED} (its old .psb beside it) refused {refused} times, noted on the card once")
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
        # The card written: each .psb the host's build, the old one in .abi{OLD_ABI}, the redo list once.
        for stem in EIGHT:
            if stem == "waterfall":
                continue
            got = card_read(self.out, f"/formulas/{stem}.psb", self.work / f"out-{stem}.psb")
            self.expect(got == built[stem], "same as host", f"/formulas/{stem}.psb is not the host's psi build")
            kept = card_read(self.out, f"/formulas/.abi{OLD_ABI}/{stem}.psb", self.work / f"kept-{stem}.psb")
            self.expect(kept == old(self.work, stem), "kept", f"/formulas/.abi{OLD_ABI}/{stem}.psb is not the old file")
        redo = card_read(self.out, "/formulas/.psb-redo", self.work / "redo.txt")
        lines = (redo or b"").decode().split()
        self.expect(len(lines) == len(set(lines)) <= 1, "noted once", f".psb-redo: {lines}")
        self.ok("same as host", f"each prepared .psb on the card is the host's psi build, the old one kept in .abi{OLD_ABI}, the redo list without repeats")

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
