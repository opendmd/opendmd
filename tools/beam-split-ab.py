# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""A/B of `panel_split` for raced Formulas (opendmd-core `racer`, `scan::Split`).

    uv run tools/beam-split-ab.py HOST [--seconds 600] [--settle 8]
        [--formula smooth,fps50-vm,fps50-jit,starfield,rows4] [--json OUT]

For each test Formula, first with `panel_split` off (the baseline), then on:
plays it (`/api/play`, kept on the panel), lets it settle, reads `/api/status`
and runs `--seconds` with, along the way, a settings save mid-play (a
`dwell_max` toggle: the write `save_hold` makes just after a frame), a
pause and a resume, and at the end a skip back to the playlist (a GIF):
then reads `/api/status` again. Prints, per Formula, the counters of
`scan.beam` and `scan.beam.split` per raced frame (or per second, per
burst) for off and on, and PASS/FAIL per criterion:

- the split's mode counter rises with the frames in the matching mode:
  `carried` for `smooth` (every refresh), `second` for 50 fps Formulas
  (every 2nd refresh), `heavy` for the one with rows of ~4 ms (no room
  for the pass), never `second` interleaved with it;
- `whole_pairs` 0; `split.late` at most 1 per 1,000 bursts; about 2 bursts
  a second-pass frame; `pass_us` at most ~10 ms and `spin_us` at most
  ~3 ms a second-pass frame;
- `late_frames`, `late_pairs`, `late_starts`, `retargets`, `waits` per frame
  not above the baseline's (+0.001); `pair_us` and `write_us` per frame
  within +0.5 ms of it; deadline misses no worse (+2); `unread` 0;
- `flushes`: once per stop or pause at most (the settings save, the pause,
  the skip: 3), at least once where rows wait (`smooth`);
- `pass_missed` 0 (a second pass never outlasts its frame gap) and
  `late_after_pass` 0 (no start late right after a pass).

The table also has the deadline misses by cause (`c_*`) and lateness
bucket (`l_*`), off and on, and the run's misses from `misses.recent` (the
last 8: late_ms, cause, decode, settings, wake, advance_us, step_us).

The Formulas: `smooth` and `fps50` are the tutorial's Fast sweep (128 px/s),
with and without `smooth`, the latter twice (`formula_jit` off and on);
`starfield` the bundled one; `rows4` a single moving noise (rows of ~4 ms on
the classic ESP32: every 2nd refresh without room for the pass). The
sources are built with the repo's `psi` (opendmd-psi-cli, `cargo build
--release` there first if missing).

Leaves the panel as it found it: `panel_split`, `formula_jit` and
`dwell_max` put back (and read back: exits 2, loudly, if they did not
take), a pause undone, and the playlist playing again (`/api/skip`).
Never flashes or reboots anything.
"""
import argparse
import base64
import json
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PSI = ROOT / "opendmd-psi-cli" / "target" / "release" / "psi"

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
         "pass_missed", "whole_for_loop", "late_after_pass"]
# `misses.by_cause` and `misses.late_ms`: per cause and lateness bucket, off and on.
CAUSES = ["open", "read", "decode", "blit", "log", "other", "wake", "settings", "transition"]
BUCKETS = ["<5", "<20", "<50", "<100", "<250", "<500", ">=500"]


class Device:
    def __init__(self, host):
        self.base = f"http://{host}"

    def req(self, method, path, body=None, timeout=15):
        data = json.dumps(body).encode() if body is not None else None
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
    out["paused"] = bool(s.get("paused"))
    f = (s.get("now_playing") or {}).get("formula") or {}
    out["refreshes"] = f.get("refreshes")
    out["frame_us"] = f.get("frame_us")
    return out


def delta(a, b):
    num = lambda v: isinstance(v, int) and not isinstance(v, bool)
    return {k: (b[k] - a[k]) % (1 << 32) for k in a if num(a[k]) and num(b.get(k))}


def phase(dev, path, split_on, jit, seconds, settle, dwell):
    dev.put({"panel_split": split_on} | ({"formula_jit": jit} if jit is not None else {}))
    dev.req("POST", "/api/play", {"path": path})
    time.sleep(settle)
    a = snap(dev.status())
    t0 = time.monotonic()
    events = 0
    # A settings save mid-play (held while a Formula plays, made after a frame).
    time.sleep(seconds / 3)
    dev.put({"dwell_max": dwell + 1})
    events += 1
    time.sleep(seconds / 6)
    # A pause and a resume.
    if not json.loads(dev.req("POST", "/api/pause")[1]).get("paused", True):
        dev.req("POST", "/api/pause")
    time.sleep(2)
    dev.req("POST", "/api/pause")
    events += 1
    dev.put({"dwell_max": dwell})
    left = seconds - (time.monotonic() - t0)
    if left > 0:
        time.sleep(left)
    mid = snap(dev.status())
    # The skip back to the playlist (a GIF): the last flush.
    dev.req("POST", "/api/skip", {})
    events += 1
    time.sleep(2)
    b = snap(dev.status())
    d = delta(a, mid)
    # The misses of this run among the last 8 recorded.
    d["recent"] = [json.loads(r) for r in mid["recent"] if r not in a["recent"]]
    d["s_flushes"] = delta(a, b)["s_flushes"]
    d["events"] = events
    d["refreshes"] = mid["refreshes"]
    d["frame_us"] = mid["frame_us"]
    return d


def per(d, k, n="frames"):
    return d[k] / d[n] if d.get(n) else 0.0


def judge(name, want, off, on):
    rows = []

    def check(what, ok, detail):
        rows.append((what, "PASS" if ok else "FAIL", detail))

    fr = on["frames"]
    check("raced frames", fr > 0 and off["frames"] > 0, f"off {off['frames']}, on {on['frames']}")
    modes = {m: on["s_" + m] for m in ("carried", "second", "heavy")}
    if want:
        share = modes[want] / fr if fr else 0
        check(f"{want} with the frames", share >= 0.9, f"{modes} of {fr} frames ({share:.0%})")
    if want == "heavy":
        check("no second pass among heavy frames", modes["second"] <= 0.02 * fr, f"second {modes['second']}")
    check("off: nothing split", all(off["s_" + m] == 0 for m in ("carried", "second", "heavy")), "")
    check("whole_pairs 0", on["s_whole_pairs"] == 0, str(on["s_whole_pairs"]))
    sec = on["s_second"]
    if sec:
        check("split late <= 1/1000 bursts", on["s_late"] * 1000 <= max(on["s_bursts"], 1), f"{on['s_late']} of {on['s_bursts']}")
        bps = on["s_bursts"] / sec
        check("~2 bursts a pass", 1.5 <= bps <= 3.0, f"{bps:.2f}")
        check("pass <= 10 ms a pass", on["s_pass_us"] / sec <= 10_000, f"{on['s_pass_us'] / sec:.0f} us")
        check("spin <= 3 ms a pass", on["s_spin_us"] / sec <= 3_000, f"{on['s_spin_us'] / sec:.0f} us")
    for k in ("late_frames", "late_pairs", "late_starts", "retargets", "waits"):
        a, b = per(off, k), per(on, k)
        check(f"{k}/frame not above off", b <= a + 0.001, f"off {a:.4f}, on {b:.4f}")
    for k in ("pair_us", "write_us"):
        a, b = per(off, k), per(on, k)
        check(f"{k}/frame within +0.5 ms", b <= a + 500, f"off {a:.0f}, on {b:.0f}")
    check("deadline misses no worse", on["misses"] <= off["misses"] + 2, f"off {off['misses']}, on {on['misses']}")
    check("unread 0", on["unread"] == 0 and off["unread"] == 0, f"off {off['unread']}, on {on['unread']}")
    check("no second pass outlasting its frame gap", on["s_pass_missed"] == 0, f"{on['s_pass_missed']} rows")
    check("no late start after a pass", on["s_late_after_pass"] == 0, str(on["s_late_after_pass"]))
    fl = on["s_flushes"]
    lo = 1 if want == "carried" else 0
    check("flushes once per stop/pause at most", lo <= fl <= on["events"], f"{fl} for {on['events']} events")
    return rows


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
    ap.add_argument("--formula", default=",".join(FORMULAS), help="comma-separated: " + ", ".join(FORMULAS))
    ap.add_argument("--json")
    a = ap.parse_args()
    names = [n.strip() for n in a.formula.split(",") if n.strip()]
    for n in names:
        if n not in FORMULAS:
            sys.exit(f"unknown formula {n!r}: {', '.join(FORMULAS)}")
    dev = Device(a.host)
    cfg = dev.config()
    keep = {k: cfg[k] for k in ("panel_split", "formula_jit", "dwell_max") if k in cfg}
    dwell = int(cfg.get("dwell_max", 30))
    was_paused = bool(dev.status().get("paused"))
    results = {}
    ok = True
    try:
        if was_paused:
            dev.req("POST", "/api/pause")
        for n in names:
            src, jit, want = FORMULAS[n]
            path = path_of(src)
            off = phase(dev, path, False, jit, a.seconds, a.settle, dwell)
            on = phase(dev, path, True, jit, a.seconds, a.settle, dwell)
            rows = judge(n, want, off, on)
            results[n] = {"off": off, "on": on, "checks": rows}
            print(f"\n== {n} (refreshes {on['refreshes']}, frame_us {on['frame_us']})")
            keys = (["frames"] + [k for k in BEAM if k != "frames"] + ["misses"] + ["s_" + k for k in SPLIT]
                    + ["c_" + k for k in CAUSES] + ["l_" + k for k in BUCKETS])
            print(f"   {'counter':<18}{'off':>12}{'on':>12}{'off/frame':>12}{'on/frame':>12}")
            for k in keys:
                print(f"   {k:<18}{off[k]:>12}{on[k]:>12}{per(off, k):>12.4f}{per(on, k):>12.4f}")
            for side, d in (("off", off), ("on", on)):
                for r in d.get("recent", []):
                    keep = {k: r.get(k) for k in ("late_ms", "cause", "decode", "settings", "wake", "log", "other", "blit", "advance_us", "step_us", "at_s")}
                    print(f"   miss ({side}): {keep}")
            for what, v, detail in rows:
                print(f"   {v}  {what}: {detail}")
                ok &= v == "PASS"
    finally:
        restored = restore(dev, keep)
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
