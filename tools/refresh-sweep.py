# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Fast panel refresh, stage 0: counters at each refresh rate (classic ESP32).

    uv run tools/refresh-sweep.py HOST [--rates 125,212,250,425] [--seconds 120]
        [--settle 8] [--formulas f1.6,f3,f4.5,f7] [--no-smooth | --only-smooth]
        [--gifs auto | PATH,PATH,PATH | none] [--restart-timeout 150] [--json OUT]
        [--extended] [--tinted f7.1,…] [--check stage1 [--baseline EARLIER.json]]
    uv run tools/refresh-sweep.py --check-only OUT.json [--baseline EARLIER.json]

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

Stage 1 (fast refresh, opendmd-core `scan::Pacing`, `beam_holds`,
`Racer::fits`): the tables add `blit/s` (Formula frames the scan would
have overtaken, drawn whole and blitted on the refresh grid, `scan.beam`
`blitted`) beside `refr` (the refreshes each frame is held: stage 1's N),
and the predictions are stage 1's decision table. `--check stage1` prints
PASS/FAIL lines for its criteria (`stage1_checks`) and exits 3 on a FAIL;
`--baseline` names the 1.1.0-beta.5 sweep's JSON for the 125 Hz rows.

`--extended` (stage 1's review) adds Formulas that reach the slow-row
window, the blit and the hysteresis band: `f7.1`, `f9`, `f12`, `f15` (by
their 125 Hz frame times), `fu` (uneven: the top half heavy) and `fsw` (a
cost that swings ~10 % every 5 s), and a tinted run of f7.1 (`look`
amber, put back after). Columns: `unsplit`, hold `steps`, raced/blitted
`flips`, the frame interval's sd and longest in refreshes (`iv_sd`,
`iv_max`, from `scan.beam.interval`), the hold histogram and the racer's
lags under each row; on firmware without stage 1's counters (1.1.0-beta.5)
those read `-`. For new Formulas the baseline must be the same extended
sweep on the released firmware first (`--json` there, `--baseline` here).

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
hand); 3: measured and restored, but a `--check` criterion failed.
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
    # The extended sweep (--extended; stage 1's review): heavier ones that
    # reach the slow-row window, the blit and the hysteresis band. Costs
    # from `psi check` (VM: no JIT gain) times f7's measured/estimated
    # 1.14; the 125 Hz pass's frame_us is the measurement.
    "f7.1": ("loop 4\nrgb(noise(x*8, y*4, t), sin(x*20 + t*6) * sin(y*7), sin(y*9 + t) * sin(x*3 + t))\n",
             "a noise and four sines: psi check ~5.9 ms, expected ~6.7-7.1 ms"),
    "f9": ("loop 4\nrgb(noise(x*8, y*4, t), sin(x*20 + t*6) * sin(y*7) * sin(x*y*5) * sin(x*2 - t),"
           " sin(y*9 + t) * sin(x*3 + t) * sin(x*9 - t) * sin(y*3 + x) * sin(x*5 + y))\n",
           "a noise and nine sines: psi check ~8.1 ms, expected ~9 ms"),
    "f12": ("loop 4\nrgb(noise(x*8, y*4, t) * noise(x*5, y*7, t*2), sin(x*20 + t*6) * sin(y*7), sin(y*9 + t) * sin(x*3 + t))\n",
            "two noises and four sines: psi check ~10.2 ms, expected ~11.6-12 ms"),
    "f15": ("loop 4\ngray(noise(x*8, y*4, t) * noise(x*5, y*7, t*2) * noise(x*3, y*3, t*3))\n",
            "three noises: psi check ~13.3 ms, expected ~15 ms"),
    "fu": ("loop 4\ngray(py < 16 ? noise(x*8, y*4, t) * noise(x*5, y*7, t*2) * noise(x*3, y*3, t*3) : x * y)\n",
           "uneven: three noises in the top half, almost nothing in the bottom (~7.5 ms if the VM draws only the "
           "branch a row takes, ~15 if both: frame_us says; lag_lo/lag_hi show the unevenness)"),
    "fsw": ("loop 10\ngray(frac(t * 0.1) < 0.5 ? noise(x*8, y*4, t) * noise(x*5, y*7, t*2)"
            " : noise(x*8, y*4, t) * noise(x*5, y*7, t*2) * sin(x*9) * sin(y*7 + t) * sin(x*y))\n",
            "a cost that swings: two noises, 5 s with three sines more (~+10 %), 5 s without (~10.4-11.5 ms)"),
}
ORIGINAL = ["f1.6", "f3", "f4.5", "f7"]
EXTENDED = ORIGINAL + ["f7.1", "f9", "f12", "f15", "fu", "fsw"]
# A steady Formula holds one rate: at most one hold step or raced/blitted
# change per 10 s at 250 Hz (fsw swings on purpose: not held to it).
UNSTEADY = {"fsw"}

# Stage 1's frame rates for a `smooth` Formula (opendmd-core fx_psi
# `the_decision_table`, for the measured frame times: f1.6 1.7 ms, f3 3.9,
# f4.5 5.5, f7 6.3; f7 sits at 97 % of its every-2nd-refresh budget at
# 250 Hz and may move between every 2nd and 3rd: 83-125). 50 fps items:
# every 2nd refresh at 125 Hz, 4th at 212 and 250, 7th at 425.
PRED_SMOOTH = {
    125: {"f1.6": 125.3, "f3": 125.3, "f4.5": 125.3, "f7": 62.6},
    212: {"f1.6": 212.6, "f3": 106.3, "f4.5": 106.3, "f7": 70.9},
    250: {"f1.6": 251.0, "f3": 125.5, "f4.5": 125.5, "f7": 125.5},
    425: {"f1.6": 212.6, "f3": 141.7, "f4.5": 85.0, "f7": 85.0},
}
PRED_50 = {125: 62.6, 137: 68.8, 212: 53.1, 250: 62.8, 326: 65.1, 425: 60.7}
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
BEAM_MORE = ["pair_waits", "wait_us", "blitted", "mode_flips"]
SETTINGS_LOOK = "look"
GIF_BUCKETS = (("fast", 20, 30), ("mid", 40, 50), ("slow", 90, 110))
SETTINGS = ("set", "shuffle", "dwell_min", "dwell_max", "transition", "look", "formula_jit")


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
    out["f_steps"] = f.get("steps", 0) if isinstance(f.get("steps"), int) else 0
    out["f_late_holds"] = f.get("late_holds", 0) if isinstance(f.get("late_holds"), int) else 0
    pre = d.get("pre_start") or {}
    out["pre_n"] = pre.get("n", 0) if isinstance(pre.get("n"), int) else 0
    out["pre_us"] = pre.get("us", 0) if isinstance(pre.get("us"), int) else 0
    out["pre_spikes"] = pre.get("spikes", 0) if isinstance(pre.get("spikes"), int) else 0
    for part in ("loop", "frame"):
        sp = (pre.get(part) or {}).get("spikes")
        out[f"pre_{part}_spikes"] = sp if isinstance(sp, int) else 0
    iv = beam.get("interval") or {}
    for k in ("n", "sum", "sumsq"):
        out["iv_" + k] = iv.get(k, 0) if isinstance(iv.get(k), int) else 0
    heap = s.get("heap") or {}
    out["gauge"] = {
        "first_us": beam.get("first_us"), "last_us": beam.get("last_us"),
        "frame_us": f.get("frame_us"), "frame_ms": f.get("frame_ms"), "refreshes": f.get("refreshes"),
        "beam_us": f.get("beam_us"), "jit": (f.get("jit") or {}).get("on"),
        "wake_max_us": d.get("wake_max_us"), "heap_free": heap.get("free"), "heap_floor": heap.get("floor"),
        "frame": np_.get("frame"), "path": np_.get("path") or "", "refresh_us": s.get("refresh_us"),
        # Stage 1's counters (absent on 1.1.0-beta.5: None in the tables).
        "stage1": "mode_flips" in beam and "steps" in f,
        "iv_max": iv.get("max"), "lag_lo": beam.get("lag_lo"), "lag_hi": beam.get("lag_hi"),
        # The JIT's trial (kernel's best frame, the VM's) and where its
        # kernel is (display.buffers.kernel: address, pool).
        "jit_trial": (f.get("jit") or {}).get("trial_us"),
        # The in-play check's means ([kernel, VM] µs) and how the engine
        # was chosen (`why`: trial, in-play, won, or why the VM draws).
        "jit_play": (f.get("jit") or {}).get("play_us"),
        "jit_why": (f.get("jit") or {}).get("why"),
        "kernel": ((d.get("buffers") or {}).get("kernel") or None),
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
    hist = {}
    for r in refs:
        hist[r] = hist.get(r, 0) + 1
    return {
        "holds": dict(sorted(hist.items())), "stage1": all(x.get("stage1") for x in g),
        "jit_trial": g[-1].get("jit_trial"), "kernel": g[-1].get("kernel"),
        "jit_play": g[-1].get("jit_play"), "jit_why": g[-1].get("jit_why"),
        "hold_end": g[-1].get("refreshes"),
        # (Not the first reading's: `interval.max` is the longest since the
        # last read, which was before this item started: the switch, a JIT
        # trial's frames off the grid.)
        "iv_max": max((x["iv_max"] for x in g[1:] if isinstance(x.get("iv_max"), int)), default=None),
        "lag_lo": g[-1].get("lag_lo"), "lag_hi": g[-1].get("lag_hi"),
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


def early(dev, settle):
    """The settle's first seconds, read every half second: (s since the
    play, the refreshes a raced frame is held for, the JIT's `why`) — a
    Formula's first frames: its trial, the JIT's in-play check, and whether
    the governor moved its hold meanwhile."""
    t0, out = time.monotonic(), []
    while (t := time.monotonic() - t0) < settle:
        try:
            f = ((dev.status().get("now_playing") or {}).get("formula") or {})
            out.append((round(t, 1), f.get("refreshes"), (f.get("jit") or {}).get("why"), f.get("late_holds")))
        except Exception:  # noqa: BLE001 (a missed read: the next one)
            pass
        time.sleep(max(0.0, min(0.5, settle - (time.monotonic() - t0))))
    return out


def measure(dev, path, seconds, settle, play=True):
    if play:
        rt.play(dev, path)
    first = early(dev, settle) if play else (time.sleep(settle) or [])
    r = Run(dev)
    r.sample()
    r.wait(seconds)
    d = r.result()
    d["seconds"] = round(r.samples[-1][0] - r.samples[0][0], 1)
    d["gauge"] = gauges(r)
    d["gif_rates"] = gif_rates(r)
    d["early"] = first
    # The late holds since the play began (the settle's too: a hold taken
    # in a play's first seconds holds the minute measured).
    at0 = next((e[3] for e in first if isinstance(e[3], int)), None)
    end = r.samples[-1][1].get("f_late_holds")
    d["late_holds_play"] = end - at0 if isinstance(end, int) and at0 is not None else None
    return d


def early_holds(early, upto):
    """{refreshes: reads} over `early`'s first `upto` s (None: none read)."""
    hist = {}
    for t, refr, *_ in early:
        if t <= upto and refr is not None:
            hist[refr] = hist.get(refr, 0) + 1
    return dict(sorted(hist.items())) or None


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
        "blitted_per_s": round(d.get("b_blitted", 0) / secs, 1),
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
        # Stage 1's (None where the firmware has not the counters).
        "holds": g["holds"], "lag_lo": g["lag_lo"], "lag_hi": g["lag_hi"],
        "jit_trial": g.get("jit_trial"), "kernel": g.get("kernel"),
        "jit_play": g.get("jit_play"), "jit_why": g.get("jit_why"),
        # The hold over the play's first 5 s ({refreshes: reads}, read every
        # half second from the play) and at the run's end.
        "holds_5s": early_holds(d.get("early") or [], 5.0),
        "hold_end": g.get("hold_end"),
        # The render split: the pair hook's time a frame (writes, waits for
        # the scan, its bookkeeping) and the rest (the VM or the JIT drawing).
        "hook_us": round(d.get("pair_us", 0) / fr) if fr else None,
        "draw_us": (round(d["f_render_us"] / d["f_renders"] - d.get("pair_us", 0) / fr)
                    if fr and d.get("f_renders") else None),
        "steps": d.get("f_steps", 0) if g["stage1"] else None,
        "late_holds": d.get("f_late_holds", 0) if g["stage1"] else None,
        "late_holds_play": d.get("late_holds_play") if g["stage1"] else None,
        "pre_us_mean": round(d.get("pre_us", 0) / d["pre_n"]) if d.get("pre_n") else None,
        "pre_spikes": d.get("pre_spikes", 0),
        "pre_loop_spikes": d.get("pre_loop_spikes", 0), "pre_frame_spikes": d.get("pre_frame_spikes", 0),
        "mode_flips": d.get("b_mode_flips", 0) if g["stage1"] else None,
        "iv_mean": None, "iv_std": None, "iv_max": None,
    }
    n = d.get("iv_n", 0)
    if g["stage1"] and n:
        mean = d.get("iv_sum", 0) / n / 10
        var = max(0.0, d.get("iv_sumsq", 0) / n / 100 - mean * mean)
        m["iv_mean"], m["iv_std"] = round(mean, 2), round(var ** 0.5, 2)
        m["iv_max"] = round(g["iv_max"] / 10, 1) if isinstance(g["iv_max"], int) else None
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
    hdr = ("item", "fps", "pred", "raced/s", "blit/s", "late%", "lstarts", "retgt", "unsplit", "steps", "flips",
           "iv_sd", "iv_max", "wr/pair", "frame_us", "first", "last", "refr", "misses", "wakelate", "heapmin")
    print("    " + f"{hdr[0]:<14}" + "".join(f"{h:>9}" for h in hdr[1:]))
    for label, it in res["items"].items():
        if label == "gifs":
            continue
        m = it["m"]
        pred = predicted(rate, label)
        print("    " + f"{label:<14}" + "".join(fmt(v) for v in (
            m["fps"], pred, m["raced_fps"], m.get("blitted_per_s"), m["late_pct"], m["late_starts"], m["retargets"],
            m.get("unsplit"), m.get("steps"), m.get("mode_flips"), m.get("iv_std"), m.get("iv_max"),
            m["write_per_pair_us"], m["frame_us"], m["first_us"], m["last_us"], m["refreshes"], m["misses"],
            m["wake_late"], m["heap_free_min"])))
        extra = {k: m[k] for k in ("causes", "late_ms", "split_counters", "holds", "late_holds", "late_holds_play", "pre_us_mean",
                                   "pre_spikes", "pre_loop_spikes", "pre_frame_spikes", "hook_us", "draw_us",
                                   "jit_trial", "jit_play", "jit_why", "kernel", "holds_5s", "hold_end") if m.get(k)}
        if m.get("lag_hi") is not None:
            extra["lags"] = (m.get("lag_lo"), m.get("lag_hi"))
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
                       ("held refreshes (refr)", "refreshes"), ("blitted a second", "blitted_per_s"),
                       ("hold steps", "steps"), ("raced/blitted changes", "mode_flips"), ("retargets", "retargets"),
                       ("frame interval sd (refreshes)", "iv_std"), ("frame interval max", "iv_max"),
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
                    preds.append(predicted(r, label))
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


def main_hold(m):
    """The hold an item was read at most (not 0: a reading between frames
    off the refresh grid); keys as ints whether from a run or its JSON."""
    h = {int(k): v for k, v in (m.get("holds") or {}).items() if int(k) > 0}
    return max(h, key=h.get) if h else None


def predicted(rate, label):
    if label.endswith("-smooth") or label.endswith("-smooth-amber"):
        return PRED_SMOOTH.get(rate, {}).get(label.split("-")[0])
    if label.endswith("-50"):
        return PRED_50.get(rate)
    return None


# -- stage 1 pass criteria ---------------------------------------------

# The most the interval between a steady Formula's frames may vary at
# 250 Hz (standard deviation, refreshes): a retarget or a blit's phase
# correction moves one frame by a refresh; more than a few in a hundred is
# judder.
JITTER_SD = 0.5


def stage1_checks(results, baseline=None):
    """Fast refresh stage 1's pass criteria over a sweep's results (rates as
    ints or strings): [(ok, line)]. At 125 Hz every Formula row within noise
    of `baseline`'s 125 Hz rows (1.1.0-beta.5's sweep: fps within 2 % or 1
    fps, late frames no more than +0.1 %, deadline misses no more than +3);
    at 250 Hz: f1.6 `smooth` ~250 fps, f3 ~125, f4.5 and f7 at least 62.5
    (the rule gives 125; f7 may move between 83 and 125), the 50 fps ones
    at 62.7, every Formula's late frames at most 0.1 %, no Formula slower
    than the same run's 125 Hz row, deadline misses at most 125 Hz's + 3;
    the GIFs' torn and gave_up no more than at 125 Hz. With stage 1's
    counters: at 125 Hz retargets, unsplit, torn and gave_up within noise
    of the baseline and the same hold mostly; at 250 Hz at most one hold
    step or raced/blitted change per 10 s on a steady Formula (not fsw),
    torn and gave_up 0 on blitted ones, the frame interval's sd at most
    JITTER_SD refreshes and its longest at most the usual hold + 2."""
    res = {int(k): v for k, v in results.items()}
    out = []

    def m(rate, label):
        return (res.get(rate, {}).get("items", {}).get(label) or {}).get("m")

    def chk(ok, line):
        out.append((bool(ok), line))

    base = {int(k): v for k, v in (baseline or {}).items()}
    if 125 in res and 125 in base:
        for label in res[125]["items"]:
            if label == "gifs":
                continue
            a, b = m(125, label), (base[125]["items"].get(label) or {}).get("m")
            if not (a and b) or a["fps"] is None or b["fps"] is None:
                chk(False, f"125 Hz {label}: no row to compare")
                continue
            if a.get("jit") is not None and b.get("jit") is not None:
                eng = lambda j: "the JIT" if j else "the VM"  # noqa: E731
                chk(a["jit"] == b["jit"], f"125 Hz {label}: drawn by {eng(a['jit'])}, the baseline by {eng(b['jit'])} "
                    f"(if they differ the rows are not comparable: run both with --jit off)")
            tol = max(1.0, 0.02 * b["fps"])
            chk(abs(a["fps"] - b["fps"]) <= tol, f"125 Hz {label}: {a['fps']} fps against {b['fps']} (within {tol:.1f})")
            chk((a["late_pct"] or 0) <= (b["late_pct"] or 0) + 0.1,
                f"125 Hz {label}: late {a['late_pct']} % against {b['late_pct']} % (+0.1 at most)")
            chk(a["misses"] <= b["misses"] + 3, f"125 Hz {label}: {a['misses']} misses against {b['misses']} (+3 at most)")
            for k in ("retargets", "unsplit", "torn", "gave_up"):
                if a.get(k) is not None and b.get(k) is not None:
                    bound = b[k] + 3 * b[k] ** 0.5 + 3
                    chk(a[k] <= bound, f"125 Hz {label}: {k} {a[k]} against {b[k]} (at most {bound:.0f})")
            mode_a, mode_b = main_hold(a), main_hold(b)
            if mode_a is not None and mode_b is not None:
                chk(mode_a == mode_b, f"125 Hz {label}: held {mode_a} refreshes mostly, against {mode_b}")
    if 250 in res:
        floor = {"f1.6-smooth": 245, "f3-smooth": 122, "f4.5-smooth": 61, "f7-smooth": 61}
        for label in res[250]["items"]:
            if label == "gifs":
                continue
            a = m(250, label)
            if not a or a["fps"] is None:
                chk(False, f"250 Hz {label}: no row")
                continue
            want = floor.get(label, 61 if label.endswith("-50") else None)
            slow_row = m(125, label)
            # (A Formula that can't keep 62.5 at 125 Hz either is held to
            # its own 125 Hz rate below, not to 61.)
            if (label.endswith("-50") and want is not None and slow_row and slow_row.get("fps") is not None
                    and slow_row["fps"] < want):
                want = None
            # (Counted from the play's start: a hold taken in its first
            # seconds, the settle, holds the minute measured.)
            held_by = max(a.get("late_holds") or 0, a.get("late_holds_play") or 0)
            hitch_held = (label == "f1.6-smooth" and main_hold(a) == 2 and a["fps"] >= 122 and held_by >= 1)
            if want is not None:
                pred = predicted(250, label)
                if hitch_held:
                    chk(True, f"250 Hz {label}: {a['fps']} fps, held every 2nd refresh by its hitches (late_holds "
                        f"{held_by} since the play began: every refresh was not clean)")
                else:
                    chk(a["fps"] >= want, f"250 Hz {label}: {a['fps']} fps (at least {want}, or held 2 at 122 by its "
                        f"hitches; stage 1 predicts {pred})")
            if label.endswith("-50"):
                chk(a["fps"] <= 64, f"250 Hz {label}: {a['fps']} fps, keeps its rate (62.7, at most 64)")
            secs = res[250]["items"][label].get("raw", {}).get("seconds") or a.get("seconds") or 60
            if a.get("steps") is None:
                chk(False, f"250 Hz {label}: no stage 1 counters (steps, mode_flips, interval): not the branch's firmware?")
            else:
                if label.split("-")[0] not in UNSTEADY:
                    moves = a["steps"] + a["mode_flips"]
                    chk(moves <= secs / 10 + 1, f"250 Hz {label}: {a['steps']} hold steps + {a['mode_flips']} raced/blitted "
                        f"changes in {secs:.0f} s (one per 10 s at most)")
                if (a.get("causes") or {}).get("settings"):
                    # (The tool's own look change is saved during the run:
                    # the loop stalls for the write, as it does at 125 Hz.)
                    chk(True, f"250 Hz {label}: a settings write during the run (the tinted run's look): its torn, "
                        f"gave_up and longest interval not judged")
                elif (a.get("blitted_per_s") or 0) > 0:
                    chk(a["torn"] == 0 and a["gave_up"] == 0,
                        f"250 Hz {label}: blitted ({a['blitted_per_s']}/s): torn {a['torn']}, gave_up {a['gave_up']} (none)")
                if a.get("iv_std") is not None and not (a.get("causes") or {}).get("settings"):
                    hold = main_hold(a)
                    chk(a["iv_std"] <= JITTER_SD, f"250 Hz {label}: frame interval sd {a['iv_std']} refreshes "
                        f"(mean {a['iv_mean']}; {JITTER_SD} at most)")
                    if hold is not None and a.get("iv_max") is not None:
                        chk(a["iv_max"] <= hold + 2, f"250 Hz {label}: longest frame interval {a['iv_max']} refreshes "
                            f"(held {hold} mostly: {hold + 2} at most)")
            late_max = 0.2 if label == "f1.6-smooth" else 0.1
            chk((a["late_pct"] or 0) <= late_max, f"250 Hz {label}: late {a['late_pct']} % ({late_max} at most)")
            slow = m(125, label)
            if slow and slow["fps"] is not None:
                chk(a["fps"] >= 0.98 * slow["fps"], f"250 Hz {label}: {a['fps']} fps, no slower than 125 Hz's {slow['fps']}")
                more = 15 if label == "f1.6-smooth" else 3
                chk(a["misses"] <= slow["misses"] + more,
                    f"250 Hz {label}: {a['misses']} misses against 125 Hz's {slow['misses']} (+{more} at most)")
        g250, g125 = m(250, "gifs"), m(125, "gifs")
        if g250 and g125:
            for k in ("torn", "gave_up"):
                chk(g250[k] <= g125[k], f"250 Hz GIFs: {k} {g250[k]} against 125 Hz's {g125[k]}")
            chk(g250["misses"] <= g125["misses"] + 3, f"250 Hz GIFs: {g250['misses']} misses against 125 Hz's {g125['misses']}")
    return out


# -- main --------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("host", nargs="?")
    ap.add_argument("--rates", default="125,212,250,425", help="Hz, comma-separated: " + ", ".join(map(str, sorted(rt.RATES))))
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--settle", type=float, default=8)
    ap.add_argument("--formulas", default=",".join(ORIGINAL), help="comma-separated: " + ", ".join(FORMULAS) + " (empty: none)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--no-smooth", action="store_true", help="only the 50 fps runs")
    g.add_argument("--only-smooth", action="store_true", help="only the smooth runs")
    ap.add_argument("--gifs", default="auto", help="auto, none, or three comma-separated card paths")
    ap.add_argument("--restart-timeout", type=float, default=150)
    ap.add_argument("--json")
    ap.add_argument("--jit", choices=["as-is", "off", "on"], default="as-is",
                    help="formula_jit for the run (put back after): `off` makes an A/B of two builds deterministic "
                         "(which of the JIT and the VM draws a light Formula is decided by a timed trial, a near tie "
                         "for f1.6: the spare's beta.5 sweep had it on the VM, fr1's on the JIT)")
    ap.add_argument("--items", help="only these items (labels, comma-separated: e.g. f1.6-50,f4.5-smooth)")
    ap.add_argument("--extended", action="store_true",
                    help="the extended set: " + ", ".join(EXTENDED) + ", and a tinted run of f7.1 (--tinted)")
    ap.add_argument("--tinted", help="comma-separated Formulas also run `smooth` with the panel tinted (look amber)")
    ap.add_argument("--check", choices=["stage1"], help="print fast refresh stage 1's PASS/FAIL lines (exit 3 on a FAIL)")
    ap.add_argument("--baseline", help="an earlier sweep's --json, whose 125 Hz rows --check compares with")
    ap.add_argument("--check-only", metavar="JSON", help="no device: --check a sweep's --json (and --baseline)")
    a = ap.parse_args()
    if a.check_only:
        sys.exit(report_checks(json.loads(pathlib.Path(a.check_only).read_text())["rates"], a.baseline))
    if not a.host:
        ap.error("HOST is needed (or --check-only)")

    try:
        rates = [int(r) for r in a.rates.split(",") if r.strip()]
        for r in rates:
            rt.rate_panel(r, {})
    except ValueError as e:
        sys.exit(str(e))
    if a.extended and a.formulas == ",".join(ORIGINAL):
        a.formulas = ",".join(EXTENDED)
    if a.extended and a.tinted is None:
        a.tinted = "f7.1"
    names = [n.strip() for n in a.formulas.split(",") if n.strip()]
    tinted = [n.strip() for n in (a.tinted or "").split(",") if n.strip()]
    for n in tinted:
        if n not in FORMULAS:
            sys.exit(f"unknown formula {n!r} for --tinted: {', '.join(FORMULAS)}")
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
    for n in tinted:
        paths[f"{n}-smooth-amber"] = BSAB.path_of("smooth\n" + FORMULAS[n][0])
    if a.items:
        keep = {x.strip() for x in a.items.split(",") if x.strip()}
        unknown = keep - set(paths)
        if unknown:
            sys.exit(f"--items: no such item {sorted(unknown)} (of {', '.join(paths)})")
        paths = {k: v for k, v in paths.items() if k in keep}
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
        if a.jit != "as-is":
            dev.put({"formula_jit": a.jit == "on"})
        for rate in rates:
            target = rt.rate_panel(rate, orig)
            print(f"\n--- {rate} Hz: {rt.describe(target)}")
            got = rt.apply(dev, target, a.restart_timeout)
            res = {"timing": target, "restart_s": got["restart_s"], "refresh_us": got["refresh_us"],
                   "slot_us": round(got["refresh_us"] / 16), "items": {}, "gif_delays": rounded(gif_delays_ms)}
            for label, path in paths.items():
                print(f"   {label}: {a.seconds:.0f} s…", flush=True)
                if label.endswith("-amber"):
                    dev.put({"look": "amber"})
                d = measure(dev, path, a.seconds, a.settle)
                if label.endswith("-amber"):
                    dev.put({"look": saved.get("look", "colour")})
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
    if failed:
        sys.exit(1)
    if a.check:
        sys.exit(report_checks({str(k): v for k, v in results.items()}, a.baseline))
    sys.exit(0)


def fps_table(rates, base):
    """Frames a second at 125 and 250 Hz for every item, this run and the
    baseline, with the main hold and raced/blitted."""
    def row(res, rate, label):
        m = ((res or {}).get(str(rate), {}).get("items", {}).get(label) or {}).get("m") or {}
        if m.get("fps") is None:
            return "        -"
        way = "b" if (m.get("blitted_per_s") or 0) > (m.get("raced_fps") or 0) else "r"
        return f"{m['fps']:>6.1f}{(main_hold(m) or 0):>2}{way}"
    labels = [k for r in rates.values() for k in r.get("items", {}) if k != "gifs"]
    labels = list(dict.fromkeys(labels))
    print("\n=== Frames a second (hold, r raced / b blitted)")
    print(f"    {'item':<20}{'base 125':>10}{'base 250':>10}{'run 125':>10}{'run 250':>10}")
    for label in labels:
        print(f"    {label:<20}{row(base, 125, label):>10}{row(base, 250, label):>10}{row(rates, 125, label):>10}"
              f"{row(rates, 250, label):>10}")


def report_checks(rates, baseline_path):
    """Print stage 1's PASS/FAIL lines; 3 if any failed, else 0."""
    base = json.loads(pathlib.Path(baseline_path).read_text())["rates"] if baseline_path else None
    lines = stage1_checks(rates, base)
    fps_table(rates, base)
    print("\n=== Fast refresh stage 1: pass criteria" + ("" if base else " (no --baseline: 125 Hz not compared)"))
    for ok, line in lines:
        print(("PASS " if ok else "FAIL ") + line)
    bad = sum(1 for ok, _ in lines if not ok)
    print(f"{len(lines) - bad} passed, {bad} failed")
    return 3 if bad or not lines else 0


def rounded(d):
    return {k: (round(v) if isinstance(v, (int, float)) else None) for k, v in d.items()}


if __name__ == "__main__":
    main()
