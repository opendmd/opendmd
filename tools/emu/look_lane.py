"""The look-holds lane (`run.py look`, `make emu-look`): a Formula look over the GIFs, the release
image on the virtual access point, the guest's port 80 on 127.0.0.1 (inside the private network
namespace run.py sets up, as the API lane's). The look's buffers are given back for a cause, not for
a passing dip (firmware formula_look.rs, opendmd_core::heap_hold):

  set     PUT /api/config look_formula (a bundled look that moves with `t`): formula_look.held > 0
  poll    /api/status every 2 s for 60 s: held > 0 at every read (a status read is not a cause)
  load    tools/api-load.py, three downloads at once from /gifs/Arcade (EMU_LOOK_DIR,
          EMU_LOOK_WORKERS) and a status poll 4 times a second, 60 s: the
          look may go; then held > 0 again within 15 s (device time) of the load's end
  heap    the status's heap floor before and after the load, the look's lowest free heap while
          held (formula_look.low) and its give-backs (formula_look.yielded, the console's
          `formula look: given back for` lines); with EMU_LOOK_BASE_FLOOR (B, the same lane's floor
          under load on the image before) it fails if the floor under load is lower than that by
          more than EMU_LOOK_FLOOR_TOL (default 4096 B)

The floor is a weak judge in the emulator: its network alone takes the heap to ~5-10 KB under
this load with no look held, run to run, and its network can stall under the load (no answer
at all; seen on 1.1.0 in four runs of four), which fails the lane as "network stall".

Prints EMU_LOOK_OK. `--look-formula` picks the look (default @formula:glitter). Correctness only,
never timing: the emulator's heap is not a test board's.
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from api_lane import PORT, WIFI, Api, Emulator, LaneFail, machine, seeded_image

CONNECTED = re.compile(r"WiFi connected, IP ")
GIF = re.compile(r"\] /gifs/\S+\.gif <- ")
GAVE = re.compile(r"formula look: given back for (\w+) \((\d+) B free, (\d+) B after, largest (\d+) B; lowest while held (\d+) B\)")
TOOK = re.compile(r"formula look: taken, (\d+) B \((\d+) B free before, (\d+) B after\)")
OLD_GAVE = re.compile(r"formula look: heap low \((\d+) B free\), its buffers given back")
POLL_S, POLL_FOR_S = 2.0, 60
LOAD_S, BACK_S = 60, 15


def run(a, sim, rom, fail_rx) -> int:
    t0 = time.time()
    logs = a.log.parent if a.log else a.emu_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log = a.log or logs / f"look-{time.strftime('%Y%m%d-%H%M%S')}.log"
    look = getattr(a, "look_formula", None) or "@formula:glitter"
    emu = None
    failed = []

    def ok(name, detail):
        print(f"pass  {name}: {detail}", flush=True)

    def bad(name, detail):
        print(f"FAIL  {name}: {detail}", flush=True)
        failed.append(name)

    try:
        image = seeded_image(a.image, a.emu_dir / "look")
        cmd = [*machine(sim, "esp32", image, rom, ["--sd", str(a.card)]), "--max-seconds", str(a.seconds or 1800),
               "--console", "uart0", "--wifi", WIFI, "--net", "nat", "--hostfwd", f"tcp:127.0.0.1:{PORT}-:80", "--no-dump"]
        emu = Emulator(cmd, dict(os.environ), log, fail_rx, "look")
        emu.start()
        api = Api(emu)
        i, _ = emu.wait_for(CONNECTED, 600, what="WiFi connected at boot")
        emu.wait_for(GIF, 600, i, what="a GIF started")
        st = api.wait_up(300)
        fl = lambda s: s.get("formula_look") or {}
        print(f"before the look: heap free {st['heap']['free']} B, floor {st['heap']['floor']} B", flush=True)

        # set
        m_set = emu.mark()
        api.json("PUT", "/api/config", {"look_formula": look})
        end = time.time() + 120
        while True:
            st = api.status()
            if fl(st).get("held", 0) > 0:
                break
            if time.time() > end:
                raise LaneFail(f"the look {look} never held its buffers: formula_look {fl(st)}, heap {st['heap']}")
            time.sleep(1)
        ok("set", f"{look}: held {fl(st)['held']} B, heap free {st['heap']['free']} B")

        # poll
        reads, dropped, lows = 0, [], []
        start = time.time()
        while time.time() - start < POLL_FOR_S:
            s = api.status()
            reads += 1
            f = fl(s)
            if f.get("held", 0) <= 0:
                dropped.append((s["uptime_secs"], f.get("yielded"), s["heap"]["free"]))
            if f.get("low"):
                lows.append(f["low"])
            time.sleep(POLL_S)
        if dropped:
            bad("poll", f"held 0 at {len(dropped)} of {reads} reads (first: up {dropped[0][0]} s, "
                        f"yielded {dropped[0][1]}, free {dropped[0][2]} B)")
        else:
            ok("poll", f"held > 0 at all {reads} reads, 2 s apart; lowest free heap while held "
                       f"{min(lows) if lows else '(not reported)'} B")
        st = api.status()
        floor_before = st["heap"]["floor"]

        # load
        m_load = emu.mark()
        here = Path(__file__).resolve().parents[1]
        # (EMU_LOOK_DIR: the folder the downloads come from; the card's /gifs/Consoles holds
        # thousands of rows, whose listing alone is a load of its own.)
        r = subprocess.run([sys.executable, str(here / "api-load.py"), f"127.0.0.1:{PORT}", str(LOAD_S),
                            "--workers", os.environ.get("EMU_LOOK_WORKERS", "3"),
                            "--dir", os.environ.get("EMU_LOOK_DIR", "/gifs/Arcade")],
                           capture_output=True, text=True, timeout=LOAD_S * 20)
        tail = [l for l in r.stdout.splitlines() if l.startswith(("delta", "statuses", "after", "before")) or "requests," in l]
        for l in tail[-6:]:
            print(f"      api-load: {l}", flush=True)
        if r.returncode != 0:
            bad("load", f"api-load exited {r.returncode}: {(r.stderr or r.stdout)[-300:]}")
        try:
            st = api.status()
        except LaneFail as e:
            raise LaneFail(f"network stall: the device no longer answers after the load ({e})")
        load_end = st["uptime_secs"]
        during = fl(st)
        back_at = None
        end = time.time() + 120
        while time.time() < end:
            s = api.status()
            if fl(s).get("held", 0) > 0:
                back_at = s["uptime_secs"]
                break
            time.sleep(1)
        gave = emu.find(GAVE, m_load) + emu.find(OLD_GAVE, m_load)
        if back_at is None:
            bad("load", f"the look not back within 120 s wall of the load's end: formula_look {fl(s)}")
        elif back_at - load_end > BACK_S:
            bad("load", f"back {back_at - load_end} s (device) after the load's end, wanted <= {BACK_S}")
        else:
            ok("load", f"{len(gave)} give-backs during the load "
                       f"({', '.join(sorted({g[1][1] if g[1].re is GAVE else 'heap low' for g in gave})) or 'none'}); "
                       f"held at the load's end: {during.get('held')}; back {back_at - load_end} s (device) after it")
        st = api.status()
        takes = emu.find(TOOK, m_set)
        print(f"heap: floor {floor_before} B before the load, {st['heap']['floor']} B after "
              f"(at {st['heap'].get('floor_at')}); look takes {len(takes)}, give-backs {len(emu.find(GAVE, m_set)) + len(emu.find(OLD_GAVE, m_set))}; "
              f"yielded {fl(st).get('yielded')}; low now {fl(st).get('low')}", flush=True)
        for _, g in gave[:5]:
            print(f"      {g.group(0)}", flush=True)
        base = os.environ.get("EMU_LOOK_BASE_FLOOR")
        if base:
            tol = int(os.environ.get("EMU_LOOK_FLOOR_TOL", "4096"))
            got = st["heap"]["floor"]
            if got < int(base) - tol:
                bad("floor", f"{got} B under load, lower than the image before's {base} B by more than {tol} B")
            else:
                ok("floor", f"{got} B under load, the image before's {base} B (tolerance {tol} B)")
        emu.check()
    except LaneFail as e:
        print(f"EMU_LOOK_FAIL: {e}")
        if emu:
            print(f"--- last console lines of {emu.log}:")
            print(emu.tail())
        return 1
    finally:
        if emu and not emu.done:
            emu.kill()
    print(f"emu: log {log}")
    if failed:
        print(f"EMU_LOOK_FAIL: {', '.join(failed)} ({time.time() - t0:.0f} s wall)")
        return 1
    print(f"EMU_LOOK_OK ({time.time() - t0:.0f} s wall)")
    return 0
