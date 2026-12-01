# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///
"""Tests for tools/refresh-sweep.py and tools/refresh-ab.py against the
mock device (tools/mock-device.py with `/mock/refresh?model=classic`), on a
throwaway card of three GIFs (30, 40 and 100 ms frames).

    uv run tools/refresh_tools_test.py

The mock has no panel: its scan counters stay 0, so this tests the
driving, not the numbers. Blue: a sweep of two rates and an A/B run each
end with the saved timing back (checked through /api/config and the
classic refresh the mock reports), the GIFs picked by their delays, a
non-default saved timing put back as it was; the stage 1 pass criteria
(`--check stage1`) pass a run that meets them. Red: a refresh unlike the
table's stops the sweep (exit 1) and restores; a SIGTERM mid-run restores
(exit 1); a device that goes away exits 2; a trial already running, and a
saved timing whose refresh isn't the table's, are refused untouched; each
way of missing a stage 1 criterion fails it. The
refresh arithmetic of the tools, the mock and the docs' table agree.
Needs the psi binary (PSI=, else opendmd-psi-cli/target/release/psi,
built if missing).
"""
import json
import os
import pathlib
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from PIL import Image

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import refresh_timing as rt  # noqa: E402

FAILS = []


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        FAILS.append(what)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_card(d):
    g = d / "gifs" / "Test"
    g.mkdir(parents=True)
    paths = []
    for name, ms in (("fast", 30), ("mid", 40), ("slow", 100)):
        frames = [Image.new("RGB", (128, 32), (k * 60, 0, 0)) for k in range(4)]
        frames[0].save(g / f"{name}.gif", save_all=True, append_images=frames[1:], duration=ms, loop=0)
        paths.append(f"/gifs/Test/{name}.gif")
    (d / "filelist.txt").write_text("\n".join(paths) + "\n")
    (d / "sets").mkdir()
    (d / "cache").mkdir()
    return paths


class Mock:
    def __init__(self, card, tmp):
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        www = tmp / "www"
        www.mkdir(exist_ok=True)
        (www / "index.html").write_text("<!doctype html><title>mock</title>")
        self.p = subprocess.Popen(
            ["uv", "run", "--quiet", str(TOOLS / "mock-device.py"), "--root", str(card), "--overlay", str(tmp / "overlay"),
             "--www", str(www), "--port", str(self.port), "--quiet", "--dwell", "2"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(120):
            try:
                self.get("/api/status")
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.25)
        else:
            raise SystemExit("the mock did not start")
        self.get("/mock/refresh?model=classic")

    def req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method,
                                   headers={"Content-Type": "application/json"} if data else {})
        with urllib.request.urlopen(r, timeout=10) as f:
            t = f.read().decode()
            return json.loads(t) if t.strip() else {}

    def get(self, path):
        return self.req("GET", path)

    def stop(self):
        self.p.terminate()
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()


def run(tool, *args, timeout=300):
    return subprocess.run(["uv", "run", "--quiet", str(TOOLS / tool), *args], capture_output=True, text=True, timeout=timeout)


def panel_is(m, want, what):
    c, s = m.get("/api/config"), m.get("/api/status")
    ok = (rt.same(c["panel"], want) and c["panel_next"] is None and c["panel_trial_s"] is None
          and s["refresh_us"] == rt.expected_us(want))
    check(ok, f"{what} (panel {c['panel']}, next {c['panel_next']}, trial {c['panel_trial_s']}, refresh_us {s['refresh_us']})")


def arithmetic():
    src = (TOOLS / "mock-device.py").read_text()
    ns = {}
    exec(re.search(r"def classic_refresh.*?\n\n\n", src, re.S).group(0), ns)  # noqa: S102
    same = all(ns["classic_refresh"](i, m) == rt.classic_refresh(i, m) for i in (8, 16, 20) for m in range(30, 241))
    check(same, "the mock's classic_refresh is the tools' for every i2s_speed and min_refresh")
    doc = (ROOT / "docs" / "firmware.md").read_text()
    rows = re.findall(r"^\| (8|16), (\d+)–(\d+)[^|]*\| (\d+) MHz \| (\d) \| ([\d,]+) µs, ([\d.]+) Hz \|", doc, re.M)
    check(len(rows) == 8, f"docs/firmware.md's refresh table has 8 rows ({len(rows)})")
    for i2s, lo, hi, mhz, t, us, hz in rows:
        for m in (int(lo), int(hi)):
            got = rt.classic_refresh(int(i2s), m)
            check(got[0] == int(t) and got[2] == int(us.replace(",", "")) and abs(1e6 / got[2] - float(hz)) < 0.06
                  and (10 if int(i2s) == 8 else 20) == int(mhz),
                  f"docs row {i2s}, {lo}-{hi} at {m}: T {t}, {us} us, {hz} Hz, {mhz} MHz (tools: {got})")
    for rate, (i2s, m) in rt.RATES.items():
        check(abs(1e6 / rt.classic_refresh(i2s, m)[2] - rate) < 1, f"RATES {rate} Hz -> ({i2s}, {m})")
    check(rt.classic_refresh(8, 60)[1] == 100 and rt.classic_refresh(16, 220)[1] == 339,
          "the library's figure: 100 at the default, 339 at 425 Hz")


def stage1_criteria():
    """refresh-sweep's stage 1 pass criteria on made-up results: a run that
    meets them passes; each way of missing one fails (red)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("refresh_sweep", TOOLS / "refresh-sweep.py")
    sw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sw)

    def row(fps, late=0.0, misses=0, **more):
        m = {"fps": fps, "late_pct": late, "misses": misses, "steps": 0, "mode_flips": 0, "blitted_per_s": 0.0,
             "torn": 0, "gave_up": 0, "iv_std": 0.1, "iv_mean": 2.0, "iv_max": 3.0, "holds": {2: 60}}
        return {"m": m | more}

    def gifs(torn=0, gave_up=0, misses=0):
        return {"m": {"torn": torn, "gave_up": gave_up, "misses": misses}}

    def run(r125, r250):
        return {"125": {"items": r125}, "250": {"items": r250}}

    base125 = {"f1.6-smooth": row(125.3, 0.01, 3), "f1.6-50": row(62.5), "f3-smooth": row(125.1, 0, 4),
               "f4.5-smooth": row(63.6, 0.03, 4), "f7-smooth": row(62.5, retargets=2), "f7-50": row(62.5), "gifs": gifs()}
    good250 = {"f1.6-smooth": row(250.9), "f1.6-50": row(62.7), "f3-smooth": row(125.4, 0.02), "f4.5-smooth": row(125.3),
               "f7-smooth": row(96.0, 0.05), "f7-50": row(62.7), "gifs": gifs()}
    base = run(base125, {})
    lines = sw.stage1_checks(run(dict(base125), good250), base)
    check(lines and all(ok for ok, _ in lines), f"stage 1 criteria: a run that meets them passes ({[l for ok, l in lines if not ok]})")
    for what, r125, r250 in [
        ("125 Hz slower than the baseline", base125 | {"f3-smooth": row(118.0, 0, 4)}, good250),
        ("125 Hz later than the baseline", base125 | {"f7-smooth": row(62.5, 0.2)}, good250),
        ("250 Hz light one not ~250", base125, good250 | {"f1.6-smooth": row(125.1)}),
        ("250 Hz late frames", base125, good250 | {"f4.5-smooth": row(125.3, 0.3)}),
        ("250 Hz slower than 125 Hz", base125, good250 | {"f7-50": row(31.3)}),
        ("250 Hz a rate not kept", base125, good250 | {"f7-50": row(125.0)}),
        ("250 Hz GIFs torn", base125, good250 | {"gifs": gifs(torn=2)}),
        ("250 Hz misses", base125, good250 | {"f3-smooth": row(125.4, 0, 9)}),
        ("250 Hz a steady Formula's hold flaps", base125, good250 | {"f7-smooth": row(96.0, 0.05, steps=4, mode_flips=5)}),
        ("250 Hz a blitted Formula tears", base125, good250 | {"f7-smooth": row(96.0, 0.05, blitted_per_s=60.0, torn=1)}),
        ("250 Hz judder", base125, good250 | {"f3-smooth": row(125.4, 0, iv_std=0.8)}),
        ("250 Hz a long frame interval", base125, good250 | {"f3-smooth": row(125.4, 0, iv_max=6.0)}),
        ("250 Hz no stage 1 counters", base125, good250 | {"f3-smooth": row(125.4, 0, steps=None)}),
        ("125 Hz retargets over the baseline", base125 | {"f7-smooth": row(62.5, retargets=40)},
         good250),
    ]:
        lines = sw.stage1_checks(run(r125, r250), base)
        check(any(not ok for ok, _ in lines), f"red: stage 1 criteria fail when {what}")
    # Held 2 at 250 Hz by hitches: counted from the play's start (the
    # settle's hold holds the measured minute), not only in the window.
    held = row(125.0, holds={2: 58}, late_holds=0, late_holds_play=1)
    lines = sw.stage1_checks(run(dict(base125), good250 | {"f1.6-smooth": held}), base)
    check(all(ok for ok, l in lines if "250 Hz f1.6-smooth" in l and "fps" in l),
          "blue: f1.6 held 2 by a hitch hold taken in the settle passes")
    unheld = row(125.0, holds={2: 58}, late_holds=0, late_holds_play=0)
    lines = sw.stage1_checks(run(dict(base125), good250 | {"f1.6-smooth": unheld}), base)
    check(any(not ok for ok, l in lines if "250 Hz f1.6-smooth" in l), "red: f1.6 held 2 with no hitch hold fails")
    # The hold over a play's first 5 s, from the settle's reads.
    early = [(0.2, None, "being checked"), (0.7, 1, "trial"), (1.2, 2, "being checked in play (the VM's frames)"),
             (4.9, 2, "in-play"), (5.4, 1, "won")]
    check(sw.early_holds(early, 5.0) == {1: 1, 2: 2}, "the first 5 s' holds: the reads up to 5 s with a hold")
    check(sw.early_holds([], 5.0) is None, "no reads: None")


def main():
    stage1_criteria()
    if not os.environ.get("PSI"):
        psi = ROOT / "opendmd-psi-cli" / "target" / "release" / "psi"
        if not psi.exists():
            subprocess.run(["cargo", "build", "--release", "--quiet"], cwd=ROOT / "opendmd-psi-cli", check=True,
                           env=dict(os.environ, RUSTUP_TOOLCHAIN="stable"))
        os.environ["PSI"] = str(psi)
    arithmetic()
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        card = tmp / "card"
        make_card(card)
        m = Mock(card, tmp)
        default = {"clk_phase": True, "latch_blanking": 1, "driver": "shiftreg", "i2s_speed": 8, "min_refresh": 60}
        try:
            # Blue: two rates, one Formula both ways, the GIFs found by delay.
            out = tmp / "sweep.json"
            r = run("refresh-sweep.py", f"127.0.0.1:{m.port}", "--rates", "125,250", "--seconds", "3", "--settle", "0.5",
                    "--formulas", "f1.6,f7", "--gifs", "auto", "--json", str(out))
            check(r.returncode == 0, f"sweep 125,250: exit 0 ({r.returncode}) {r.stderr[-600:]}")
            j = json.loads(out.read_text()) if out.exists() else {}
            rates = j.get("rates", {})
            check(set(rates) == {"125", "250"}, f"sweep: both rates in the JSON ({list(rates)})")
            check(rates.get("250", {}).get("refresh_us") == 3994 and rates.get("125", {}).get("refresh_us") == 7987,
                  "sweep: each rate's refresh read back (7987, 3994 us)")
            items = rates.get("250", {}).get("items", {})
            check(set(items) == {"f1.6-smooth", "f1.6-50", "f7-smooth", "f7-50", "gifs"}, f"sweep: every item measured ({list(items)})")
            check("fast" in r.stdout and "mid" in r.stdout and "slow" in r.stdout and "/gifs/Test/fast.gif" in r.stdout,
                  "sweep: a GIF of each delay found on the card")
            check("=== Summary across rates" in r.stdout and "pred 250" in r.stdout, "sweep: the summary with the predictions")
            check(j.get("restored") is True and j.get("failed") is None, "sweep: JSON says restored, nothing failed")
            panel_is(m, default, "sweep: the defaults back")
            cfg = m.get("/api/config")
            check(cfg["set"] == "" and cfg["dwell_max"] == 30 and cfg["shuffle"] is True, "sweep: playlist settings back")
            files = [e["name"] for e in m.get("/api/files?dir=/sets")["entries"]]
            check("refresh-sweep.txt" not in files, f"sweep: the test playlist deleted ({files})")

            # Blue: a non-default saved timing comes back as it was.
            odd = dict(default, i2s_speed=16, min_refresh=60, latch_blanking=2)
            m.req("PUT", "/api/config", {"panel": odd, "panel_confirm": True})
            m.req("POST", "/api/reboot", {})
            time.sleep(0.5)
            panel_is(m, odd, "setup: 137 Hz with latch_blanking 2 saved")
            r = run("refresh-sweep.py", f"127.0.0.1:{m.port}", "--rates", "425", "--seconds", "2", "--settle", "0.2",
                    "--formulas", "f1.6", "--only-smooth", "--gifs", "none")
            check(r.returncode == 0, f"sweep 425 from 137 Hz: exit 0 ({r.returncode}) {r.stderr[-400:]}")
            check("refresh_us 2355" in r.stdout and "latch_blanking 2" in r.stdout, "sweep: 425 Hz ran with the saved latch_blanking")
            panel_is(m, odd, "sweep: 137 Hz, latch_blanking 2 back")
            m.req("PUT", "/api/config", {"panel": None})
            m.req("POST", "/api/reboot", {})
            time.sleep(0.5)

            # Blue: the extended set's plumbing: a heavy Formula, its tinted
            # run (the look amber while it runs, put back after).
            out2 = tmp / "sweep-ext.json"
            r = run("refresh-sweep.py", f"127.0.0.1:{m.port}", "--rates", "125", "--seconds", "1", "--settle", "0.2",
                    "--formulas", "f12,fu", "--only-smooth", "--tinted", "fsw", "--gifs", "none", "--json", str(out2))
            items = json.loads(out2.read_text())["rates"]["125"]["items"] if out2.exists() else {}
            check(r.returncode == 0 and set(items) == {"f12-smooth", "fu-smooth", "fsw-smooth-amber"},
                  f"extended: heavy, uneven and a tinted run measured ({r.returncode}, {list(items)}) {r.stderr[-300:]}")
            check(m.get("/api/config").get("look") == "colour", "extended: the look back to colour after the tinted run")
            check("iv_sd" in r.stdout and "flips" in r.stdout, "extended: the stage 1 columns in the table")

            # Red: a refresh unlike the table's at 16 MHz.
            m.get("/mock/refresh?model=classic&off_for=16")
            r = run("refresh-sweep.py", f"127.0.0.1:{m.port}", "--rates", "125,250,212", "--seconds", "2", "--settle", "0.2",
                    "--formulas", "f1.6", "--only-smooth", "--gifs", "none")
            check(r.returncode == 1 and "refused" in r.stderr and "expected 3994" in r.stderr,
                  f"red: 250 Hz measuring 10 % off stops the sweep, exit 1 ({r.returncode}) {r.stderr[-300:]}")
            check("--- 212 Hz" not in r.stdout, "red: no rate after the refused one")
            panel_is(m, default, "red: the defaults back after the refusal")
            # Red: a saved timing that doesn't measure as the table says: refused untouched.
            m.req("PUT", "/api/config", {"panel": dict(default, i2s_speed=16), "panel_confirm": True})
            m.req("POST", "/api/reboot", {})
            time.sleep(0.5)
            r = run("refresh-sweep.py", f"127.0.0.1:{m.port}", "--rates", "125", "--seconds", "1", "--gifs", "none")
            check(r.returncode != 0 and "refusing" in r.stderr, f"red: a saved timing off the table refused ({r.returncode})")
            check(m.get("/api/config")["panel"]["i2s_speed"] == 16, "red: ... and left as it was")
            m.get("/mock/refresh?model=classic")
            m.req("PUT", "/api/config", {"panel": None})
            m.req("POST", "/api/reboot", {})
            time.sleep(0.5)

            # Red: a trial already running.
            m.req("PUT", "/api/config", {"panel": {"latch_blanking": 3}})
            r = run("refresh-sweep.py", f"127.0.0.1:{m.port}", "--rates", "250", "--seconds", "1", "--gifs", "none")
            check(r.returncode != 0 and "trial" in r.stderr, f"red: a running trial refused ({r.returncode})")
            m.req("PUT", "/api/config", {"panel_confirm": False})

            # Red: SIGTERM, then Ctrl-C (SIGINT), mid-measurement.
            for sig, word in ((signal.SIGTERM, "SIGTERM"), (signal.SIGINT, "KeyboardInterrupt")):
                p = subprocess.Popen(["uv", "run", "--quiet", str(TOOLS / "refresh-sweep.py"), f"127.0.0.1:{m.port}", "--rates", "250",
                                      "--seconds", "60", "--settle", "0.2", "--formulas", "f1.6", "--gifs", "none"],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                t0 = time.time()
                while time.time() - t0 < 60 and m.get("/api/config")["panel"]["i2s_speed"] != 16:
                    time.sleep(0.2)
                time.sleep(1.5)
                p.send_signal(sig)
                so, se = p.communicate(timeout=120)
                check(p.returncode == 1 and "interrupted" in se and word in se,
                      f"red: {sig.name} stops it, exit 1 ({p.returncode}) {se[-300:]}")
                panel_is(m, default, f"red: the defaults back after {sig.name}")

            # Blue: A/B, unattended, a latch and split modifier.
            split0 = m.get("/api/config")["panel_split"]
            r = run("refresh-ab.py", f"127.0.0.1:{m.port}", "125", "250+lb2+nosplit", "--formula", "ramp", "--hold", "0.5", "--flips", "3")
            check(r.returncode == 0, f"ab 125 vs 250+lb2+nosplit: exit 0 ({r.returncode}) {r.stderr[-400:]}")
            check(r.stdout.count("ON THE PANEL: A") == 2 and r.stdout.count("ON THE PANEL: B") == 2, "ab: A B A B")
            panel_is(m, default, "ab: the defaults back")
            check(m.get("/api/config")["panel_split"] == split0, "ab: panel_split back")
            r = run("refresh-ab.py", f"127.0.0.1:{m.port}", "125", "137", "--formula", "neon-city", "--hold", "0.2", "--flips", "1")
            check(r.returncode == 0, f"ab: Neon city (not bundled) built and sent as a path ({r.returncode}) {r.stderr[-300:]}")
            r = run("refresh-ab.py", f"127.0.0.1:{m.port}", "125", "125+lb2", "--formula", "starfield", "--hold", "0.2", "--flips", "1")
            check(r.returncode == 0 and "restart took" not in r.stdout,
                  f"ab: a bundled Formula by reference, a latch-only flip with no restart ({r.returncode}) {r.stderr[-300:]}")
            r = run("refresh-ab.py", f"127.0.0.1:{m.port}", "125", "190", "--formula", "ramp", "--hold", "0.2")
            check(r.returncode != 0 and "no refresh 190" in r.stderr, f"red: ab refuses a refresh that doesn't exist ({r.returncode})")

            # Red: the device goes away mid-run: exit 2, loudly.
            p = subprocess.Popen(["uv", "run", "--quiet", str(TOOLS / "refresh-sweep.py"), f"127.0.0.1:{m.port}", "--rates", "250",
                                  "--seconds", "60", "--settle", "0.2", "--formulas", "f1.6", "--gifs", "none",
                                  "--restart-timeout", "2"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            t0 = time.time()
            while time.time() - t0 < 60 and m.get("/api/config")["panel"]["i2s_speed"] != 16:
                time.sleep(0.2)
            time.sleep(1.0)
            m.stop()
            so, se = p.communicate(timeout=180)
            check(p.returncode == 2 and "PANEL TIMING NOT RESTORED" in se and "panel_confirm" in se,
                  f"red: no device to restore: exit 2 with the by-hand command ({p.returncode}) {se[-300:]}")
        finally:
            m.stop()
    print(f"\n{'FAIL' if FAILS else 'PASS'}: {len(FAILS)} failed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
