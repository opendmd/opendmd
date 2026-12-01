# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Fast panel refresh, stage 0: counters at each refresh rate (classic ESP32).

    uv run tools/refresh-sweep.py HOST [--rates 125,212,250,425] [--seconds 120]
        [--settle 8] [--formulas f1.6,f3,f4.5,f7] [--no-smooth | --only-smooth]
        [--gifs auto | PATH,PATH,PATH | none] [--restart-timeout 150] [--json OUT]

`PSI=/path/to/psi` names the psi binary (default: the repo's
opendmd-psi-cli/target/release/psi; `cargo build --release` there).

For the spare board (no LEDs needed: counters only). For each rate in
`--rates` (Hz: 69, 72, 125, 137, 212, 250, 326, 425, docs/firmware.md
"Panel timing"): sets the panel timing through the trial (`PUT /api/config`
`{"panel":…}`, `POST /api/reboot`, check it runs on trial, `panel_confirm`),
reads back `refresh_us` and refuses to go on unless it is the expected
refresh ±3 % (then restores and exits 1). Then plays each reference item,
kept, lets it settle `--settle` s and reads `/api/status` every second for
`--seconds`:

- four Formulas sent as `@formula?psb=…` paths (built with the repo's `psi`),
  each `smooth` (every refresh it can) and with no rate line (50 fps):
  `f1.6` the 1 px sweep (tools/beam-split-ab.py's; 1,683 µs a frame on the
  spare at 125 Hz, 1.1.0-beta.4.rc9), `f3`, `f4.5` and `f7` built to land
  near 3, 4.5 and 7 ms at 125 Hz (from `psi check`'s estimates scaled by
  the sweep's and beam-split-ab's rows4's measured times: not measured yet;
  the 125 Hz pass's `frame_us` column is the measurement);
- a GIF playlist of three GIFs on the card with first-frame delays of
  20-30, 40-50 and ~100 ms (`--gifs auto` reads the starts of GIFs under
  /gifs until it has one of each; or name them), `shuffle` off, `dwell_min`
  = `dwell_max` = a sixth of `--seconds` (at least 5 s) so each plays about
  twice, with a transition between them (the panel's own; `dissolve` if it
  is `none`).

Recorded per item (deltas over the run, per raced frame where it fits):
`scan.beam` (frames, late_frames, late_pairs, late_starts, retargets,
waits, pair_us, write_us; first_us/last_us are running means: the last
reading), `scan.beam.split.*`, `scan` (blits, torn, in_pair, gave_up,
waited, wait_us, split, split_ok, unsplit, retimed), `deadline_misses`,
`misses.by_cause`/`late_ms`, `display.wake_late`/`wake_max_us`,
`now_playing.formula` (frame_us, frame_ms, refreshes, beam_us, renders),
heap free (lowest reading) and floor, and for GIFs the frame rate each GIF
reached (`now_playing.frame` steps per second within one GIF) against its
first frame's delay.

Prints one table per rate and summary tables across the rates (frames a
second, late-frame rate, write µs per row pair, torn/gave_up for the GIFs),
with the design's predictions beside them where it made one
(/srv/scratch/fast-refresh/DESIGN.md: they are for the stage 1 code, not
today's; today's code measured at 425 and 251 Hz is quoted too).

How long: per rate one restart (~10-40 s) plus (`--seconds` + `--settle`)
for each of the 8 Formula runs and the GIF run: about 19 minutes a rate at
the default 120 s, 76 minutes for the four default rates (`--seconds 60`:
about 40).

ALWAYS puts back what it changed: the panel timing (saved at once, a
restart if it has other boot values, then checked: `panel`, nothing
staged or on trial, `refresh_us` the original's ±3 %), `set`, `shuffle`,
`dwell_min`, `dwell_max`, `transition`, the test playlist deleted, the
playlist playing, a pause put back; on an error, Ctrl-C, SIGTERM or SIGHUP
as well (signals during the restore are held until it finishes). Exit 0:
every rate measured and restored; 1: a rate refused, an error or a signal
(restored); 2: the restore could not be confirmed (it says what to send by
hand).
"""
import argparse
import json
import pathlib
import statistics
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import refresh_timing as rt  # noqa: E402

BSAB = rt.BSAB
SET = "refresh-sweep"

# name: (source without its rate line, what it is)
FORMULAS = {
    "f1.6": ("loop 1\ngray(abs(x - phase) < 0.02)\n",
             "the 1 px sweep (beam-split-ab's): 1,683 us smooth, 1,681 us at 50 fps on the spare at 125 Hz (rc9)"),
    "f3": ("loop 4\nrgb(sin(x*20 + t*6) * sin(y*9), sin(y*9 + t) * sin(x*7), sin(x*y*7 + t) * sin(x*3 - t))\n",
           "three sine products: psi check ~1.8 ms with the JIT, expected ~2.8 ms on the panel"),
    "f4.5": ("loop 4\ngray(sin(x*20 + t*6) * sin(y*9 + x) * sin(y*9 + t) * sin(x*7 + y) * sin(x*y*7 + t) * sin(x*3 - t)"
             " * sin(x*11 + y*3) * sin(y*13 - x*2 + t))\n",
             "eight sines: psi check ~3.2 ms with the JIT, expected ~4.3 ms"),
    "f7": ("loop 4\nrgb(noise(x*8, y*4, t), sin(x*20 + t*6), sin(y*9 + t))\n",
           "noise and two sines (VM: no JIT gain): psi check ~5.5 ms, expected ~6.8 ms "
           "(beam-split-ab's rows4, noise alone, measured 6,270 us)"),
}

# The design's frame rates for a `smooth` Formula (section 2, "Expected
# frame rates", calc for the stage 1 rules, not today's code).
PRED_SMOOTH = {
    125: {"f1.6": 125, "f3": 125, "f4.5": 125, "f7": 62.6},
    250: {"f1.6": 250, "f3": 125, "f4.5": 125, "f7": 62.6},
    425: {"f1.6": 212, "f3": 212, "f4.5": 106, "f7": 71},
}
PRED_NOTES = {
    "all": "design: a Formula that asks for 50 fps stays near 50 (stage 1); a full blit's pair write ~74 us "
           "(core/scan.rs:7), which may grow at 20 MHz (the DMA reads the row buffers twice as often)",
    250: "today's code at 251 Hz (design): Neon city ~61 fps with 6 % late frames. GIFs: 'at 250 Hz the plan still "
         "passes (calc)', though PAIR_WRITE_US 300 is over the 250 us slot",
    425: "today's code at 425 Hz (design): the test bar every 4th refresh (106 fps, 1.8 % late starts), Neon city "
         "every 8th (53 fps). GIFs: PAIR_WRITE_US 300 exceeds the 147 us slot, so Pacer::plan finds no target and "
         "GIF sync gives up (expect gave_up/torn up)",
}

SCAN = ["blits", "torn", "in_pair", "gave_up", "waited", "wait_us", "split", "split_ok", "unsplit", "retimed"]
BEAM_MORE = ["pair_waits", "wait_us"]
GIF_BUCKETS = (("fast", 20, 30), ("mid", 40, 50), ("slow", 90, 110))
SETTINGS = ("set", "shuffle", "dwell_min", "dwell_max", "transition")


def snap(s):
    """beam-split-ab's snapshot plus the scan, display, heap and Formula
    fields; running means and maxima under `gauge` (not counters)."""
    out = BSAB.snap(s)
    scan = s.get("scan") or {}
    beam = scan.get("beam") or {}
    out |= {"g_" + k: scan.get(k, 0) for k in SCAN}
    out |= {"b_" + k: beam.get(k, 0) for k in BEAM_MORE}
    d = s.get("display") or {}
    out["wakes"] = d.get("wakes", 0)
    out["wake_late"] = d.get("wake_late", 0)
    np_ = s.get("now_playing") or {}
    f = np_.get("formula") or {}
    out["f_renders"] = f.get("renders", 0) if isinstance(f.get("renders"), int) else 0
    out["f_render_us"] = f.get("render_us_total", 0) if isinstance(f.get("render_us_total"), int) else 0
    heap = s.get("heap") or {}
    out["gauge"] = {
        "first_us": beam.get("first_us"), "last_us": beam.get("last_us"),
        "frame_us": f.get("frame_us"), "frame_ms": f.get("frame_ms"), "refreshes": f.get("refreshes"),
        "beam_us": f.get("beam_us"), "jit": (f.get("jit") or {}).get("on"),
        "wake_max_us": d.get("wake_max_us"), "heap_free": heap.get("free"), "heap_floor": heap.get("floor"),
        "frame": np_.get("frame"), "path": np_.get("path") or "", "refresh_us": s.get("refresh_us"),
    }
    return out


class Run(BSAB.Run):
    def sample(self):
        self.samples.append((self.t(), snap(self.dev.status())))


def gauges(run):
    g = [s["gauge"] for _, s in run.samples]

    def vals(k):
        return [x[k] for x in g if isinstance(x.get(k), (int, float)) and not isinstance(x.get(k), bool)]

    def mean(k):
        v = vals(k)
        return round(statistics.fmean(v)) if v else None

    refs = vals("refreshes")
    return {
        "first_us": g[-1]["first_us"], "last_us": g[-1]["last_us"], "frame_us": mean("frame_us"),
        "frame_ms": g[-1]["frame_ms"], "refreshes": statistics.mode(refs) if refs else None,
        "refreshes_seen": sorted(set(refs)), "beam_us": mean("beam_us"), "jit": g[-1]["jit"],
        "wake_max_us": g[-1]["wake_max_us"], "heap_free_min": min(vals("heap_free"), default=None),
        "heap_floor": g[-1]["heap_floor"],
    }


def gif_rates(run):
    """Per GIF path: frames stepped a second while it stayed on (a step
    back, the GIF looping or starting again, ends that stretch)."""
    acc = {}
    for (t1, s1), (t2, s2) in zip(run.samples, run.samples[1:]):
        a, b = s1["gauge"], s2["gauge"]
        if a["path"] != b["path"] or not a["path"].endswith(".gif"):
            continue
        if not isinstance(a["frame"], int) or not isinstance(b["frame"], int) or b["frame"] < a["frame"]:
            continue
        n, dt = acc.get(a["path"], (0, 0.0))
        acc[a["path"]] = (n + b["frame"] - a["frame"], dt + (t2 - t1))
    return {p: {"fps": round(n / dt, 2) if dt else None, "seconds": round(dt, 1)} for p, (n, dt) in acc.items()}


def measure(dev, path, seconds, settle, play=True):
    if play:
        rt.play(dev, path)
    time.sleep(settle)
    r = Run(dev)
    r.sample()
    r.wait(seconds)
    d = r.result()
    d["seconds"] = round(r.samples[-1][0] - r.samples[0][0], 1)
    d["gauge"] = gauges(r)
    d["gif_rates"] = gif_rates(r)
    return d


def metrics(d, slot_us):
    secs = d["seconds"] or 1
    fr = d.get("frames", 0)
    blits = d.get("g_blits", 0)
    g = d["gauge"]
    m = {
        "fps": round(d.get("f_renders", 0) / secs, 1) if d.get("f_renders") else None,
        "raced_fps": round(fr / secs, 1),
        "late_pct": round(100 * d.get("late_frames", 0) / fr, 2) if fr else None,
        "late_starts": d.get("late_starts", 0), "retargets": d.get("retargets", 0),
        "late_pairs": d.get("late_pairs", 0), "waits": d.get("waits", 0),
        "write_per_pair_us": round(d.get("write_us", 0) / (fr * 16), 1) if fr else None,
        "pair_us_per_frame": round(d.get("pair_us", 0) / fr) if fr else None,
        "render_us_mean": round(d.get("f_render_us", 0) / d["f_renders"]) if d.get("f_renders") else None,
        "first_us": g["first_us"], "last_us": g["last_us"], "frame_us": g["frame_us"], "frame_ms": g["frame_ms"],
        "refreshes": g["refreshes"], "beam_us": g["beam_us"], "jit": g["jit"],
        "misses": d.get("misses", 0),
        "causes": {k[2:]: v for k, v in d.items() if k.startswith("c_") and v},
        "late_ms": {k[2:]: v for k, v in d.items() if k.startswith("l_") and v},
        "wake_late": d.get("wake_late", 0), "wake_max_us": g["wake_max_us"],
        "heap_free_min": g["heap_free_min"], "heap_floor": g["heap_floor"],
        "blits_per_s": round(blits / secs, 1),
        "torn": d.get("g_torn", 0), "gave_up": d.get("g_gave_up", 0), "waited": d.get("g_waited", 0),
        "in_pair": d.get("g_in_pair", 0), "unsplit": d.get("g_unsplit", 0), "split": d.get("g_split", 0),
        "split_ok": d.get("g_split_ok", 0), "retimed": d.get("g_retimed", 0),
        "wait_us_per_blit": round(d.get("g_wait_us", 0) / blits) if blits else None,
        "split_counters": {k[2:]: v for k, v in d.items() if k.startswith("s_") and v},
        "slot_us": slot_us,
    }
    return m


# -- GIFs on the card --------------------------------------------------

def gif_delays(data):
    """The frame delays (ms) in the first bytes of a GIF (as many frames as
    the bytes hold)."""
    if data[:6] not in (b"GIF89a", b"GIF87a") or len(data) < 13:
        return []
    i = 13
    if data[10] & 0x80:
        i += 3 * (2 << (data[10] & 7))
    out = []
    try:
        while i < len(data):
            b = data[i]
            if b == 0x21:
                label = data[i + 1]
                if label == 0xF9 and data[i + 2] == 4:
                    out.append(10 * (data[i + 4] | data[i + 5] << 8))
                i += 2
                while data[i]:
                    i += data[i] + 1
                i += 1
            elif b == 0x2C:
                flags = data[i + 9]
                i += 10
                if flags & 0x80:
                    i += 3 * (2 << (flags & 7))
                i += 1  # LZW minimum code size
                while data[i]:
                    i += data[i] + 1
                i += 1
            else:
                break
    except IndexError:
        pass
    return out


def head(dev, path, n=16384):
    import urllib.parse
    import urllib.request
    with urllib.request.urlopen(dev.base + urllib.parse.quote(path), timeout=20) as f:
        return f.read(n)


def list_dir(dev, d):
    import urllib.parse
    _, text = dev.req("GET", "/api/files?dir=" + urllib.parse.quote(d), timeout=120)
    return json.loads(text).get("entries", [])


def bucket_of(delays):
    real = [d for d in delays if d >= 20]
    if not real:
        return None, None
    med = statistics.median(real)
    for name, lo, hi in GIF_BUCKETS:
        if lo <= med <= hi:
            return name, med
    return None, med


def pick_gifs(dev, budget=120):
    """One GIF a bucket, read from the starts of GIFs under /gifs."""
    found = {}
    tried = 0
    for e in list_dir(dev, "/gifs"):
        if not e.get("dir"):
            continue
        folder = "/gifs/" + e["name"]
        for f in list_dir(dev, folder)[:40]:
            if f.get("dir") or not f["name"].lower().endswith(".gif"):
                continue
            path = f"{folder}/{f['name']}"
            tried += 1
            try:
                name, med = bucket_of(gif_delays(head(dev, path)))
            except Exception:  # noqa: BLE001
                continue
            if name and name not in found:
                found[name] = (path, med)
                print(f"   {name}: {path} (frame delay {med:.0f} ms)")
            if len(found) == len(GIF_BUCKETS) or tried >= budget:
                return found
    return found


# -- report ------------------------------------------------------------

def fmt(v, w=9, nd=1):
    if v is None:
        return f"{'-':>{w}}"
    if isinstance(v, float):
        return f"{v:>{w}.{nd}f}"
    return f"{v!s:>{w}}"


def table(rate, res):
    slot = res["slot_us"]
    print(f"\n=== {rate} Hz: refresh_us {res['refresh_us']} (row-pair slot {slot} us), restart {res['restart_s']:.0f} s")
    if rate in PRED_NOTES:
        print(f"    {PRED_NOTES[rate]}")
    hdr = ("item", "fps", "pred", "raced/s", "late%", "lstarts", "retgt", "wr/pair", "pair/fr", "frame_us", "first",
           "last", "refr", "misses", "wakelate", "heapmin")
    print("    " + f"{hdr[0]:<14}" + "".join(f"{h:>9}" for h in hdr[1:]))
    for label, it in res["items"].items():
        if label == "gifs":
            continue
        m = it["m"]
        pred = PRED_SMOOTH.get(rate, {}).get(label.split("-")[0]) if label.endswith("-smooth") else (50 if label.endswith("-50") else None)
        print("    " + f"{label:<14}" + "".join(fmt(v) for v in (
            m["fps"], pred, m["raced_fps"], m["late_pct"], m["late_starts"], m["retargets"], m["write_per_pair_us"],
            m["pair_us_per_frame"], m["frame_us"], m["first_us"], m["last_us"], m["refreshes"], m["misses"],
            m["wake_late"], m["heap_free_min"])))
        extra = {k: m[k] for k in ("causes", "late_ms", "split_counters") if m[k]}
        if extra or m["jit"] is not None:
            print(f"    {'':<14}jit {m['jit']}, render mean {m['render_us_mean']} us, beam_us {m['beam_us']}; {extra}")
    if "gifs" in res["items"]:
        m = res["items"]["gifs"]["m"]
        print(f"    gifs: {m['blits_per_s']} blits/s, torn {m['torn']}, gave_up {m['gave_up']}, waited {m['waited']} "
              f"({m['wait_us_per_blit']} us a blit), in_pair {m['in_pair']}, split {m['split']} (ok {m['split_ok']}), "
              f"unsplit {m['unsplit']}, misses {m['misses']} {m['causes'] or ''}, wake_late {m['wake_late']}, heap min "
              f"{m['heap_free_min']}")
        for p, r in res["items"]["gifs"]["gif_rates"].items():
            nominal = res["gif_delays"].get(p)
            print(f"      {p}: {r['fps']} frames/s over {r['seconds']} s"
                  + (f" (its delay {nominal:.0f} ms: {1000 / nominal:.1f} asked)" if nominal else ""))


def summary(results):
    rates = list(results)
    if not rates:
        return
    print("\n=== Summary across rates")
    print(f"    {PRED_NOTES['all']}")
    labels = [k for k in next(iter(results.values()))["items"] if k != "gifs"]
    for title, key in (("frames a second (renders)", "fps"), ("late frames, % of raced", "late_pct"),
                       ("write us per row pair", "write_per_pair_us"), ("late starts", "late_starts"),
                       ("frame_us (render)", "frame_us")):
        print(f"\n    {title}")
        print("    " + f"{'item':<14}" + "".join(f"{str(r) + ' Hz':>10}" for r in rates)
              + ("".join(f"{'pred ' + str(r):>10}" for r in rates) if key == "fps" else ""))
        for label in labels:
            vals = [results[r]["items"].get(label, {}).get("m", {}).get(key) for r in rates]
            preds = []
            if key == "fps":
                for r in rates:
                    preds.append(PRED_SMOOTH.get(r, {}).get(label.split("-")[0]) if label.endswith("-smooth")
                                 else (50 if label.endswith("-50") else None))
            print("    " + f"{label:<14}" + "".join(fmt(v, 10) for v in vals) + "".join(fmt(p, 10) for p in preds))
    if any("gifs" in results[r]["items"] for r in rates):
        print("\n    GIFs")
        print("    " + f"{'':<14}" + "".join(f"{str(r) + ' Hz':>10}" for r in rates))
        for key in ("blits_per_s", "torn", "gave_up", "waited", "unsplit", "misses"):
            vals = [results[r]["items"].get("gifs", {}).get("m", {}).get(key) for r in rates]
            print("    " + f"{key:<14}" + "".join(fmt(v, 10) for v in vals))
        gif_paths = sorted({p for r in rates for p in results[r]["items"].get("gifs", {}).get("gif_rates", {})})
        for p in gif_paths:
            vals = [results[r]["items"].get("gifs", {}).get("gif_rates", {}).get(p, {}).get("fps") for r in rates]
            nominal = next((results[r]["gif_delays"].get(p) for r in rates if results[r]["gif_delays"].get(p)), None)
            print("    " + f"{'fps ' + pathlib.PurePosixPath(p).stem[:10]:<14}" + "".join(fmt(v, 10) for v in vals)
                  + (f"   (asked {1000 / nominal:.1f}: {p})" if nominal else f"   ({p})"))


# -- main --------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("host")
    ap.add_argument("--rates", default="125,212,250,425", help="Hz, comma-separated: " + ", ".join(map(str, sorted(rt.RATES))))
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--settle", type=float, default=8)
    ap.add_argument("--formulas", default=",".join(FORMULAS), help="comma-separated: " + ", ".join(FORMULAS) + " (empty: none)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--no-smooth", action="store_true", help="only the 50 fps runs")
    g.add_argument("--only-smooth", action="store_true", help="only the smooth runs")
    ap.add_argument("--gifs", default="auto", help="auto, none, or three comma-separated card paths")
    ap.add_argument("--restart-timeout", type=float, default=150)
    ap.add_argument("--json")
    a = ap.parse_args()

    try:
        rates = [int(r) for r in a.rates.split(",") if r.strip()]
        for r in rates:
            rt.rate_panel(r, {})
    except ValueError as e:
        sys.exit(str(e))
    names = [n.strip() for n in a.formulas.split(",") if n.strip()]
    for n in names:
        if n not in FORMULAS:
            sys.exit(f"unknown formula {n!r}: {', '.join(FORMULAS)}")
    variants = [v for v in ("smooth", "50") if not (a.no_smooth and v == "smooth") and not (a.only_smooth and v == "50")]

    dev = rt.Device(a.host)
    rt.install_signals()
    try:
        orig = rt.preflight(dev)
    except rt.TimingError as e:
        sys.exit(f"refusing: {e}")
    print(f"saved timing: {rt.describe(orig)}")

    # Everything that can fail without touching the panel, first.
    paths = {}
    for n in names:
        src, what = FORMULAS[n]
        for v in variants:
            paths[f"{n}-{v}"] = BSAB.path_of(("smooth\n" if v == "smooth" else "") + src)
        print(f"   {n}: {what}")
    gifs, gif_delays_ms = [], {}
    if a.gifs == "auto":
        print("looking for three GIFs on the card (20-30, 40-50, ~100 ms frames)…")
        found = pick_gifs(dev)
        for name, _, _ in GIF_BUCKETS:
            if name in found:
                gifs.append(found[name][0])
                gif_delays_ms[found[name][0]] = found[name][1]
        missing = [n for n, _, _ in GIF_BUCKETS if n not in found]
        if missing:
            print(f"   none found for {', '.join(missing)}: name them with --gifs to cover every bucket")
    elif a.gifs != "none":
        gifs = [p.strip() for p in a.gifs.split(",") if p.strip()]
        for p in gifs:
            try:
                _, med = bucket_of(gif_delays(head(dev, p)))
                gif_delays_ms[p] = med
                print(f"   {p}: frame delay {med} ms")
            except Exception as e:  # noqa: BLE001
                sys.exit(f"can't read {p}: {e}")

    cfg = dev.config()
    saved = {k: cfg[k] for k in SETTINGS if k in cfg}
    was_paused = bool(dev.status().get("paused"))
    results, failed, made_set = {}, None, False
    restored_timing = restored_settings = False
    try:
        if was_paused:
            dev.req("POST", "/api/pause")
        for rate in rates:
            target = rt.rate_panel(rate, orig)
            print(f"\n--- {rate} Hz: {rt.describe(target)}")
            got = rt.apply(dev, target, a.restart_timeout)
            res = {"timing": target, "restart_s": got["restart_s"], "refresh_us": got["refresh_us"],
                   "slot_us": round(got["refresh_us"] / 16), "items": {}, "gif_delays": rounded(gif_delays_ms)}
            for label, path in paths.items():
                print(f"   {label}: {a.seconds:.0f} s…", flush=True)
                d = measure(dev, path, a.seconds, a.settle)
                res["items"][label] = {"m": metrics(d, res["slot_us"]), "raw": d}
            if gifs:
                body = "\n".join(gifs) + "\n"
                dev.req("PUT", f"/api/sets/{SET}", raw=body.encode(), timeout=60)
                made_set = True
                dwell = max(5, int(a.seconds / 6))
                put = {"set": SET, "shuffle": False, "dwell_min": dwell, "dwell_max": dwell}
                if cfg.get("transition") == "none":
                    put["transition"] = "dissolve"
                dev.put(put)
                dev.req("POST", "/api/skip", {})
                print(f"   gifs ({len(gifs)}, {dwell} s each, transition {put.get('transition', cfg.get('transition'))}): "
                      f"{a.seconds:.0f} s…", flush=True)
                d = measure(dev, None, a.seconds, a.settle, play=False)
                res["items"]["gifs"] = {"m": metrics(d, res["slot_us"]), "raw": d, "gif_rates": d["gif_rates"]}
                dev.put({k: saved[k] for k in ("set", "shuffle", "dwell_min", "dwell_max", "transition") if k in saved})
            results[rate] = res
            table(rate, res)
    except rt.TimingError as e:
        failed = f"refused: {e}"
    except (KeyboardInterrupt, rt.Interrupted) as e:
        failed = f"interrupted ({type(e).__name__} {e})"
    except Exception as e:  # noqa: BLE001
        failed = f"error: {e!r}"
    finally:
        with rt.shielded():
            print("\nputting things back…")
            restored_settings = BSAB.restore(dev, saved)
            if made_set:
                try:
                    dev.req("DELETE", f"/api/files/sets/{SET}.txt")
                except Exception:  # noqa: BLE001
                    pass
            restored_timing = rt.restore(dev, orig, a.restart_timeout)
            try:
                dev.req("POST", "/api/skip", {})
                if was_paused and not dev.status().get("paused"):
                    dev.req("POST", "/api/pause")
            except Exception:  # noqa: BLE001
                pass
    summary(results)
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps({"orig": orig, "rates": {str(k): v for k, v in results.items()},
                                                    "failed": failed, "restored": restored_timing and restored_settings,
                                                    "formulas": {k: FORMULAS[k][1] for k in names}}, indent=1))
    if failed:
        print(f"\nSTOPPED: {failed}", file=sys.stderr)
    if not (restored_timing and restored_settings):
        print("RESTORE NOT CONFIRMED (see above)", file=sys.stderr)
        sys.exit(2)
    sys.exit(1 if failed else 0)


def rounded(d):
    return {k: (round(v) if isinstance(v, (int, float)) else None) for k, v in d.items()}


if __name__ == "__main__":
    main()
