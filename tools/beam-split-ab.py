# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""A/B of `panel_split` for raced Formulas (opendmd-core `racer`, `scan::Split`).

    uv run tools/beam-split-ab.py HOST [--seconds 600] [--settle 8]
        [--formula smooth,fps50-vm,fps50-jit,starfield,rows4] [--turns 300 | --no-turns]
        [--gif /gifs/…] [--json OUT]

**Kept Formulas.** For each test Formula, split off (the baseline) then on:
plays it (`/api/play`, kept), lets it settle and runs `--seconds`, reading
`/api/status` every second, with deliberate events along the way: a
settings save (a `dwell_max` change, held while a Formula plays and made
after a frame or at the pause), a pause and a resume, the setting put
back, and at the end a skip back to the playlist (a GIF).

**Turns.** Then (`--turns` seconds each way; 0 or `--no-turns` skips it) a
small playlist, `/sets/beam-split-ab.txt`: the 50 fps sweep, Starfield and
a GIF (`--gif`, else the first GIF the panel plays), shuffle off,
`dwell_max` 5 s: turn ends, the next file stepped ahead and opened,
Formula to Formula and to a GIF.

Prints per case the counters of `scan.beam` and `scan.beam.split` off and
on (per raced frame), the deadline misses by cause (`c_*`) and lateness
bucket (`l_*`), the run's misses from `misses.recent`, a timeline of the
moments `split.pass_missed`, `split.late_after_pass`, `split.late`,
`whole_pairs`, `late_starts` or the deadline misses moved (with the
deliberate events and settings-write misses near them), and PASS/FAIL per
criterion. The stop conditions (a FAIL marked STOP): `split.late` above 0;
`whole_pairs` above 0; `pass_missed` or `late_after_pass` moving away from
a deliberate event (pause, resume, skip, settings write, a turn's end), or
by more than one frame's worth at one (16 rows, one late start); late
starts or deadline misses above off's by more than run-to-run noise
(counts scaled by the frames, + 3 sqrt(n) + 2: a 4-minute off/off run
passes it). Late frames, late pairs, retargets and waits are held to the
same noise bound (FAIL, not STOP).

Other criteria: the split's mode counter rises with the frames in the
matching mode (`carried` for `smooth`, `second` for 50 fps, `heavy` for
rows of ~4 ms, never `second` interleaved there); about 2 bursts a
second-pass frame; `pass_us` at most ~10 ms, `spin_us` ~3 ms a pass;
`pair_us`, `write_us` per frame within +0.5 ms; `unread` 0; `flushes` at
most one per deliberate event.

The sources are built with the repo's `psi` (opendmd-psi-cli, `cargo build
--release` there first if missing).

Leaves the panel as it found it: `panel_split`, `formula_jit`, `dwell_max`,
`set` and `shuffle` put back (and read back: exits 2, loudly, if they did
not take), the test playlist deleted, a pause undone, the playlist playing
(`/api/skip`). Never flashes or reboots anything. Exit 0 all PASS, 1 a FAIL.
"""
import argparse
import base64
import json
import math
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PSI = ROOT / "opendmd-psi-cli" / "target" / "release" / "psi"
SET = "beam-split-ab"

SWEEP = "loop 1\ngray(abs(x - phase) < 0.02)\n"
# name: (source or bundled path, formula_jit, the mode it should take)
FORMULAS = {
    "smooth": ("smooth\n" + SWEEP, None, "carried"),
    "fps50-vm": (SWEEP, False, "second"),
    "fps50-jit": (SWEEP, True, "second"),
    "starfield": ("@formula:starfield", None, None),
    "rows4": ("loop 4\ngray(noise(x*8, y*4, t))\n", None, "heavy"),
}

BEAM = ["frames", "late_frames", "late_pairs", "late_starts", "retargets", "waits", "pair_us", "write_us", "unread"]
SPLIT = ["carried", "second", "heavy", "whole_pairs", "bursts", "late", "pass_us", "pass_write_us", "spin_us", "flushes",
         "pass_missed", "whole_for_loop", "late_after_pass", "pass_lost"]
CAUSES = ["open", "read", "decode", "blit", "log", "other", "wake", "settings", "transition"]
BUCKETS = ["<5", "<20", "<50", "<100", "<250", "<500", ">=500"]
# Held to off's run-to-run noise (counts scaled by frames); the first two
# are stop conditions.
RATES = ["misses", "late_starts", "late_frames", "late_pairs", "retargets", "waits"]
# Moments worth a line in the timeline.
WATCH = ["s_pass_missed", "s_late_after_pass", "s_late", "s_whole_pairs", "late_starts", "misses"]
# How near (s) a deliberate event a cost is put down to it.
NEAR_S = 3.0


class Device:
    def __init__(self, host):
        self.base = f"http://{host}"

    def req(self, method, path, body=None, raw=None, timeout=15):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        headers = {"Content-Type": "application/json"} if body is not None else {}
        r = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        with urllib.request.urlopen(r, timeout=timeout) as f:
            return f.status, f.read().decode(errors="replace")

    def status(self):
        return json.loads(self.req("GET", "/api/status")[1])

    def config(self):
        return json.loads(self.req("GET", "/api/config")[1])

    def put(self, settings):
        self.req("PUT", "/api/config", settings)


def path_of(src):
    if src.startswith("@"):
        return src
    if not PSI.exists():
        sys.exit(f"no {PSI}: cd opendmd-psi-cli && cargo build --release")
    with tempfile.NamedTemporaryFile("w", suffix=".psi", delete=False) as f:
        f.write(src)
    b64 = subprocess.run([str(PSI), "build", "--base64", f.name], capture_output=True, text=True, check=True).stdout.strip()
    pathlib.Path(f.name).unlink()
    base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))  # (a check)
    return "@formula?psb=" + b64


def num(v):
    return isinstance(v, int) and not isinstance(v, bool)


def snap(s):
    beam = ((s.get("scan") or {}).get("beam")) or {}
    split = beam.get("split") or {}
    out = {k: beam.get(k, 0) for k in BEAM}
    out |= {"s_" + k: split.get(k, 0) for k in SPLIT}
    out["misses"] = s.get("deadline_misses") or 0
    m = s.get("misses") or {}
    out |= {"c_" + k: (m.get("by_cause") or {}).get(k, 0) for k in CAUSES}
    out |= {"l_" + k: (m.get("late_ms") or {}).get(k, 0) for k in BUCKETS}
    out["recent"] = [json.dumps(r, sort_keys=True) for r in (m.get("recent") or [])]
    out["uptime"] = s.get("uptime_secs") or 0
    out["paused"] = bool(s.get("paused"))
    out["path"] = (s.get("now_playing") or {}).get("path") or ""
    f = (s.get("now_playing") or {}).get("formula") or {}
    out["refreshes"] = f.get("refreshes")
    out["frame_us"] = f.get("frame_us")
    return out


def delta(a, b):
    return {k: (b[k] - a[k]) % (1 << 32) for k in a if num(a[k]) and num(b.get(k)) and k != "uptime"}


class Run:
    """One case one way: status read every second, deliberate events noted."""

    def __init__(self, dev):
        self.dev = dev
        self.t0 = time.monotonic()
        self.samples = []  # (t, snap)
        self.events = []  # (t, name)

    def t(self):
        return time.monotonic() - self.t0

    def sample(self):
        self.samples.append((self.t(), snap(self.dev.status())))

    def event(self, name):
        self.events.append((self.t(), name))

    def wait(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(min(1.0, max(0.0, end - time.monotonic())))
            self.sample()

    def result(self, upto=None):
        """The counters' deltas over the run (to sample `upto`), the run's
        misses, and the timeline of the watched counters' moves."""
        a = self.samples[0][1]
        b = self.samples[upto if upto is not None else -1][1]
        d = delta(a, b)
        d["recent"] = [json.loads(r) for r in b["recent"] if r not in a["recent"]]
        # Settings writes, from the misses they made (their uptime put on
        # the run's clock through the first sample's).
        up0, t_up0 = a["uptime"], self.samples[0][0]
        for r in d["recent"]:
            if r.get("cause") == "settings" and r.get("at_s") is not None:
                self.events.append((t_up0 + (r["at_s"] - up0), "settings write"))
        moves = []
        last = self.samples[upto if upto is not None else -1][0]
        for (t1, s1), (t2, s2) in zip(self.samples, self.samples[1:]):
            if t2 > last:
                break
            m = {k: (s2[k] - s1[k]) % (1 << 32) for k in WATCH if s2[k] != s1[k]}
            if m:
                near = [f"{name} {t - t2:+.1f}s" for t, name in self.events if t1 - NEAR_S <= t <= t2 + NEAR_S]
                moves.append({"t": round(t2, 1), "moved": m, "near": near})
        d["timeline"] = moves
        d["events"] = sorted(self.events)
        d["refreshes"] = b["refreshes"]
        d["frame_us"] = b["frame_us"]
        return d


def kept_phase(dev, path, split_on, jit, seconds, settle, dwell):
    dev.put({"panel_split": split_on} | ({"formula_jit": jit} if jit is not None else {}))
    dev.req("POST", "/api/play", {"path": path})
    time.sleep(settle)
    r = Run(dev)
    r.sample()
    r.wait(seconds / 3)
    dev.put({"dwell_max": dwell + 1})
    r.event("save (PUT)")
    r.wait(seconds / 6)
    if not json.loads(dev.req("POST", "/api/pause")[1]).get("paused", True):
        dev.req("POST", "/api/pause")
    r.event("pause")
    r.wait(2)
    dev.req("POST", "/api/pause")
    r.event("resume")
    dev.put({"dwell_max": dwell})
    r.event("save back (PUT)")
    r.wait(max(1.0, seconds - r.t()))
    upto = len(r.samples) - 1
    dev.req("POST", "/api/skip", {})
    r.event("skip")
    r.wait(2)
    d = r.result(upto)
    # (The skip's flush comes after the counted run.)
    d["s_flushes"] = delta(r.samples[0][1], r.samples[-1][1])["s_flushes"]
    return d


def turns_phase(dev, split_on, seconds):
    dev.put({"panel_split": split_on})
    r = Run(dev)
    r.sample()
    last = r.samples[-1][1]["path"]
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        r.wait(1)
        p = r.samples[-1][1]["path"]
        if p != last:
            r.event("turn")
            last = p
    return r.result()


def tolerance(off_n, off_frames, on_frames):
    scale = on_frames / off_frames if off_frames else 1.0
    return off_n * scale + 3 * math.sqrt(off_n + 1) + 2


def judge(want, off, on, deliberate):
    rows = []

    def check(what, ok, detail, stop=False):
        rows.append((what, "PASS" if ok else ("FAIL STOP" if stop else "FAIL"), detail))

    fr = on["frames"]
    check("raced frames", fr > 0 and off["frames"] > 0, f"off {off['frames']}, on {on['frames']}")
    modes = {m: on["s_" + m] for m in ("carried", "second", "heavy")}
    if want:
        share = modes[want] / fr if fr else 0
        check(f"{want} with the frames", share >= 0.9, f"{modes} of {fr} frames ({share:.0%})")
    if want == "heavy":
        check("no second pass among heavy frames", modes["second"] <= 0.02 * fr, f"second {modes['second']}")
    check("off: nothing split", all(off["s_" + m] == 0 for m in ("carried", "second", "heavy")), "")
    check("split.late 0", on["s_late"] == 0, str(on["s_late"]), stop=True)
    check("whole_pairs 0", on["s_whole_pairs"] == 0, str(on["s_whole_pairs"]), stop=True)
    # pass_missed and late_after_pass: only at deliberate events, one
    # frame's worth each.
    stray, at_events = [], {}
    for m in on["timeline"]:
        moved = {k: v for k, v in m["moved"].items() if k in ("s_pass_missed", "s_late_after_pass")}
        if not moved:
            continue
        ev = [n for n in m["near"] if any(n.startswith(e) for e in deliberate)]
        if not ev:
            stray.append(f"t {m['t']}: {moved}")
            continue
        for k, v in moved.items():
            at_events.setdefault(ev[0], {}).setdefault(k, 0)
            at_events[ev[0]][k] += v
    over = {e: c for e, c in at_events.items() if c.get("s_pass_missed", 0) > 16 or c.get("s_late_after_pass", 0) > 1}
    check("pass_missed/late_after_pass only at deliberate events", not stray, "; ".join(stray) or f"at events: {at_events}", stop=True)
    check("at most one frame's worth per event", not over, str(over or at_events), stop=True)
    sec = on["s_second"]
    if sec:
        bps = on["s_bursts"] / sec
        check("~2 bursts a pass", 1.5 <= bps <= 3.0, f"{bps:.2f}")
        check("pass <= 10 ms a pass", on["s_pass_us"] / sec <= 10_000, f"{on['s_pass_us'] / sec:.0f} us")
        check("spin <= 3 ms a pass", on["s_spin_us"] / sec <= 3_000, f"{on['s_spin_us'] / sec:.0f} us")
    for k in RATES:
        lim = tolerance(off[k], off["frames"], fr)
        check(f"{k} within off's noise", on[k] <= lim, f"off {off[k]}, on {on[k]} (limit {lim:.0f})",
              stop=k in ("misses", "late_starts"))
    for k in ("pair_us", "write_us"):
        a = off[k] / off["frames"] if off["frames"] else 0
        b = on[k] / fr if fr else 0
        check(f"{k}/frame within +0.5 ms", b <= a + 500, f"off {a:.0f}, on {b:.0f}")
    check("unread 0", on["unread"] == 0 and off["unread"] == 0, f"off {off['unread']}, on {on['unread']}")
    n_ev = len([e for e in on["events"] if any(e[1].startswith(d) for d in deliberate)])
    check("flushes at most one per deliberate event", on["s_flushes"] <= max(n_ev, 1), f"{on['s_flushes']} for {n_ev} events")
    return rows


def show(title, off, on, rows):
    print(f"\n== {title} (refreshes {on['refreshes']}, frame_us {on['frame_us']})")
    keys = (["frames"] + [k for k in BEAM if k != "frames"] + ["misses"] + ["s_" + k for k in SPLIT]
            + ["c_" + k for k in CAUSES] + ["l_" + k for k in BUCKETS])

    def per(d, k):
        return d.get(k, 0) / d["frames"] if d.get("frames") else 0.0

    print(f"   {'counter':<18}{'off':>12}{'on':>12}{'off/frame':>12}{'on/frame':>12}")
    for k in keys:
        print(f"   {k:<18}{off.get(k, 0):>12}{on.get(k, 0):>12}{per(off, k):>12.4f}{per(on, k):>12.4f}")
    for side, d in (("off", off), ("on", on)):
        for r in d.get("recent", []):
            rec = {k: r.get(k) for k in ("late_ms", "cause", "decode", "settings", "wake", "log", "other", "blit", "advance_us", "step_us", "at_s")}
            print(f"   miss ({side}): {rec}")
        for m in d.get("timeline", []):
            print(f"   moved ({side}) at {m['t']} s: {m['moved']}" + (f" near {', '.join(m['near'])}" if m["near"] else ""))
    ok = True
    for what, v, detail in rows:
        print(f"   {v}  {what}: {detail}")
        ok &= v == "PASS"
    return ok


def restore(dev, want, tries=6):
    last = None
    for k in range(tries):
        try:
            dev.put(want)
            got = dev.config()
            off = {key: got.get(key) for key, v in want.items() if got.get(key) != v}
            if not off:
                return True
            last = f"still {off}"
        except Exception as e:  # noqa: BLE001
            last = repr(e)
        time.sleep(1 + k)
    bar = "!" * 72
    print(f"{bar}\nRESTORE FAILED ({last}): PUT /api/config {json.dumps(want)} by hand\n{bar}", file=sys.stderr)
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("host")
    ap.add_argument("--seconds", type=float, default=600)
    ap.add_argument("--settle", type=float, default=8)
    ap.add_argument("--formula", default=",".join(FORMULAS), help="comma-separated: " + ", ".join(FORMULAS) + " (empty: none)")
    ap.add_argument("--turns", type=float, default=300, help="the turns scenario's seconds each way (0: skip)")
    ap.add_argument("--no-turns", action="store_true")
    ap.add_argument("--gif", help="the turns playlist's GIF (default: the first the panel plays)")
    ap.add_argument("--json")
    a = ap.parse_args()
    names = [n.strip() for n in a.formula.split(",") if n.strip()]
    for n in names:
        if n not in FORMULAS:
            sys.exit(f"unknown formula {n!r}: {', '.join(FORMULAS)}")
    dev = Device(a.host)
    cfg = dev.config()
    saved = {k: cfg[k] for k in ("panel_split", "formula_jit", "dwell_max", "set", "shuffle") if k in cfg}
    dwell = int(cfg.get("dwell_max", 30))
    was_paused = bool(dev.status().get("paused"))
    results = {}
    ok = True
    made_set = False
    restored = False
    try:
        if was_paused:
            dev.req("POST", "/api/pause")
        kept_events = ("save", "pause", "resume", "skip", "settings write")
        for n in names:
            src, jit, want = FORMULAS[n]
            path = path_of(src)
            off = kept_phase(dev, path, False, jit, a.seconds, a.settle, dwell)
            on = kept_phase(dev, path, True, jit, a.seconds, a.settle, dwell)
            rows = judge(want, off, on, kept_events)
            results[n] = {"off": off, "on": on, "checks": rows}
            ok &= show(n, off, on, rows)
        if a.turns > 0 and not a.no_turns:
            gif = a.gif
            if not gif:
                dev.req("POST", "/api/skip", {})
                for _ in range(30):
                    p = (dev.status().get("now_playing") or {}).get("path") or ""
                    if p.endswith(".gif"):
                        gif = p
                        break
                    time.sleep(1)
            if not gif:
                sys.exit("no GIF seen playing for the turns playlist: give --gif")
            body = "\n".join([path_of(SWEEP), "@formula:starfield", gif]) + "\n"
            dev.req("PUT", f"/api/sets/{SET}", raw=body.encode(), timeout=60)
            made_set = True
            dev.put({"set": SET, "shuffle": False, "dwell_max": 5})
            time.sleep(a.settle)
            off = turns_phase(dev, False, a.turns)
            on = turns_phase(dev, True, a.turns)
            rows = judge(None, off, on, ("turn", "settings write"))
            results["turns"] = {"off": off, "on": on, "checks": rows}
            ok &= show("turns (sweep 50 fps -> Starfield -> GIF, 5 s each)", off, on, rows)
    finally:
        restored = restore(dev, saved)
        if made_set:
            try:
                dev.req("DELETE", f"/api/files/sets/{SET}.txt")
            except Exception:  # noqa: BLE001
                pass
        try:
            dev.req("POST", "/api/skip", {})
            if was_paused and not dev.status().get("paused"):
                dev.req("POST", "/api/pause")
        except Exception:  # noqa: BLE001
            pass
    print("\nverdict:", "PASS" if ok else "FAIL")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(results, indent=1))
    if not restored:
        sys.exit(2)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
