"""Panel timing for the fast-refresh tools (tools/refresh-sweep.py,
tools/refresh-ab.py): the classic ESP32's refreshes, a timing applied
through the trial (PUT, restart, confirm) and the original put back.

Not a script: the two tools import it (they put tools/ on sys.path). The
device side is `PUT /api/config` `panel` (docs/api.md, docs/firmware.md
"Panel timing"); the HTTP helpers are tools/beam-split-ab.py's.

On the classic ESP32 the library's refresh figure is worked out from the
clock asked for, but the I2S divider runs 10 MHz for `i2s_speed` 8 and
20 MHz for anything above (ESP32-HUB75-MatrixPanel-I2S-DMA.cpp:149-176,
esp32_i2s_parallel_dma.cpp:300), so the real refreshes are the table in
docs/firmware.md. `classic_refresh` is that arithmetic (the mock's
`classic_refresh` is the same; tools/refresh_tools_test.py holds the two
and the docs' table to each other).
"""
import contextlib
import importlib.util
import json
import os
import pathlib
import signal
import sys
import time

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent


def load_beam_split_ab():
    """tools/beam-split-ab.py as a module (its name has a hyphen)."""
    spec = importlib.util.spec_from_file_location("beam_split_ab", TOOLS / "beam-split-ab.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BSAB = load_beam_split_ab()
if os.environ.get("PSI"):
    BSAB.PSI = pathlib.Path(os.environ["PSI"])
Device = BSAB.Device

PANEL_KEYS = ("clk_phase", "latch_blanking", "driver", "i2s_speed", "min_refresh")
BOOT_KEYS = ("driver", "i2s_speed", "min_refresh")
RISING_ONLY = ("mbi5124", "dp3246")

# The refresh (Hz, rounded) -> the (i2s_speed, min_refresh) the tools set
# for it on the classic ESP32. Any min_refresh in the setting's range
# gives the same refresh (docs/firmware.md); these sit inside the range.
RATES = {
    69: (8, 40),
    72: (16, 40),
    125: (8, 60),
    137: (16, 60),
    212: (8, 120),
    250: (16, 120),
    326: (8, 200),
    425: (16, 220),
}
# How far the measured refresh may be from the expected one.
TOLERANCE = 0.03


def classic_refresh(i2s_speed, min_refresh, width=128, rows=16, depth=8):
    """(transition bit, the library's figure in Hz, the real refresh in µs)
    on the classic ESP32, 128 columns, 16 row pairs, 8-bit planes."""
    nominal = i2s_speed * 1_000_000
    t = 0
    while True:
        ns_latch = (width * (10**12 // nominal)) // 1000
        ns_row = depth * ns_latch + sum((1 << (i - t - 1)) * ns_latch for i in range(t + 1, depth))
        calc = 10**9 // (ns_row * rows)
        if calc >= min_refresh or t >= depth - 1:
            break
        t += 1
    real = 10_000_000 if i2s_speed <= 8 else 20_000_000
    passes = depth + (1 << (depth - 1 - t)) - 1
    return t, calc, round(rows * passes * width * 1_000_000 / real)


def expected_us(panel):
    return classic_refresh(panel["i2s_speed"], panel["min_refresh"])[2]


def describe(panel):
    t, calc, us = classic_refresh(panel["i2s_speed"], panel["min_refresh"])
    return (f"i2s_speed {panel['i2s_speed']}, min_refresh {panel['min_refresh']}, latch_blanking "
            f"{panel['latch_blanking']}: {1e6 / us:.0f} Hz ({us} us, T {t}; the library says {min(calc, 255)})")


def rate_panel(rate, base):
    """The panel object for refresh `rate` (a RATES key), the rest of `base` kept."""
    if rate not in RATES:
        raise ValueError(f"no refresh {rate} Hz on the classic ESP32: one of {', '.join(map(str, sorted(RATES)))}")
    i2s, minr = RATES[rate]
    return dict(base, i2s_speed=i2s, min_refresh=minr)


def parse_spec(spec, base):
    """A timing spec: `RATE` (a RATES key) or `I2S/MIN`, then any of `+lbN`
    (latch_blanking N), `+split` / `+nosplit` (panel_split). Returns
    (panel object, panel_split or None, the spec as given)."""
    head, *mods = spec.split("+")
    if "/" in head:
        i2s, minr = (int(v) for v in head.split("/", 1))
        panel = dict(base, i2s_speed=i2s, min_refresh=minr)
    else:
        panel = rate_panel(int(head), base)
    split = None
    for m in mods:
        if m.startswith("lb") and m[2:].isdigit():
            panel["latch_blanking"] = int(m[2:])
        elif m in ("split", "nosplit"):
            split = m == "split"
        else:
            raise ValueError(f"unknown modifier +{m} in {spec!r} (+lbN, +split, +nosplit)")
    if panel["i2s_speed"] not in (8, 16, 20) or not 30 <= panel["min_refresh"] <= 240 or not 1 <= panel["latch_blanking"] <= 4:
        raise ValueError(f"{spec!r} is out of range (i2s 8/16/20, min_refresh 30..240, lb 1..4)")
    return panel, split, spec


def same(a, b):
    return a is not None and b is not None and all(a.get(k) == b.get(k) for k in PANEL_KEYS)


def same_running(now, want):
    """`panel_now` is the effective timing: a rising-edge-only chip reads
    clk_phase true whatever was asked."""
    if now is None:
        return False
    keys = [k for k in PANEL_KEYS if not (k == "clk_phase" and want.get("driver") in RISING_ONLY)]
    return all(now.get(k) == want.get(k) for k in keys)


class Interrupted(BaseException):
    """SIGTERM or SIGHUP (Ctrl-C is KeyboardInterrupt)."""


def install_signals():
    def handler(signum, _frame):
        raise Interrupted(signal.Signals(signum).name)

    for s in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, handler)


@contextlib.contextmanager
def shielded():
    """Signals noted, not acted on, while the original timing goes back:
    a second Ctrl-C must not leave the panel on a test timing."""
    seen = []
    old = {}
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        old[s] = signal.getsignal(s)
        signal.signal(s, lambda signum, _f: seen.append(signal.Signals(signum).name))
    try:
        yield seen
    finally:
        for s, h in old.items():
            signal.signal(s, h)
        if seen:
            print(f"(signals during the restore, held until it finished: {', '.join(seen)})", file=sys.stderr)


def clock(st):
    """A status's boot clock, ms (t_ms, else uptime)."""
    return st.get("t_ms") if isinstance(st.get("t_ms"), int) else (st.get("uptime_secs") or 0) * 1000


def reboot(dev, timeout, log=print):
    """POST /api/reboot and wait until it answers again from a new boot.
    Returns the seconds it took."""
    before = clock(dev.status())
    t0 = time.monotonic()
    dev.req("POST", "/api/reboot", {})
    time.sleep(1.0)
    while time.monotonic() - t0 < timeout:
        try:
            st = dev.status()
            if clock(st) < before or clock(st) < (time.monotonic() - t0) * 1000:
                dev.config()
                took = time.monotonic() - t0
                log(f"   restarted: answering again after {took:.1f} s")
                return took
        except Exception:  # noqa: BLE001 (down while it restarts)
            pass
        time.sleep(1.0)
    raise RuntimeError(f"no answer from a new boot within {timeout:.0f} s of POST /api/reboot")


def play(dev, path, tries=15):
    """POST /api/play, kept; a 503 (the display busy between frames, or
    the heap short just then: Retry-After) is asked again."""
    import urllib.error
    for k in range(tries):
        try:
            return dev.req("POST", "/api/play", {"path": path})
        except urllib.error.HTTPError as e:
            if e.code != 503 or k == tries - 1:
                raise
            time.sleep(float(e.headers.get("Retry-After") or 1))


def put(dev, body):
    _, text = dev.req("PUT", "/api/config", body)
    return json.loads(text) if text.strip() else {}


class TimingError(RuntimeError):
    pass


def refresh_check(dev, panel):
    """(ok, measured µs, expected µs) for the timing that runs."""
    want = expected_us(panel)
    got = dev.status().get("refresh_us") or 0
    return got > 0 and abs(got - want) <= TOLERANCE * want, got, want


def apply(dev, target, timeout, log=print):
    """Run `target` through the trial: PUT it, restart if it has boot
    values, check it runs on trial, confirm it, check the refresh. Returns
    {"restart_s", "refresh_us"}; raises TimingError."""
    cfg = dev.config()
    out = {"restart_s": 0.0}
    if not (same(cfg["panel"], target) and cfg.get("panel_next") is None and cfg.get("panel_trial_s") is None
            and same_running(cfg.get("panel_now"), target)):
        put(dev, {"panel": target})
        cfg = dev.config()
        if cfg.get("panel_next") is not None:
            if not same(cfg["panel_next"], target):
                raise TimingError(f"staged {cfg['panel_next']}, not {target}")
            out["restart_s"] = reboot(dev, timeout, log)
            cfg = dev.config()
            if cfg.get("panel_trial_s") is None:
                raise TimingError(f"after the restart nothing runs on trial (panel_now {cfg.get('panel_now')}): "
                                  "the staged timing may have crashed the boot and been dropped")
        if not same_running(cfg.get("panel_now"), target):
            raise TimingError(f"running {cfg.get('panel_now')}, not {target}")
        if cfg.get("panel_trial_s") is not None:
            put(dev, {"panel_confirm": True})
        cfg = dev.config()
        if not same(cfg["panel"], target) or cfg.get("panel_trial_s") is not None:
            raise TimingError(f"not kept: panel {cfg['panel']}, trial {cfg.get('panel_trial_s')}")
    ok, got, want = refresh_check(dev, target)
    out["refresh_us"] = got
    if not ok:
        raise TimingError(f"refresh_us {got} after {describe(target)}: expected {want} ±{TOLERANCE:.0%}")
    log(f"   running {describe(target)}; measured {got} us ({1e6 / got:.1f} Hz)")
    return out


def restore(dev, orig, timeout, log=print, tries=3):
    """Save `orig` at once (`panel` with `panel_confirm` true), restart if
    it has other boot values than what runs, and check it runs with its
    refresh. True when it does; else a loud message and False."""
    last = None
    for k in range(tries):
        try:
            t0 = time.monotonic()
            while True:  # (it may be restarting)
                try:
                    dev.status()
                    break
                except Exception:  # noqa: BLE001
                    if time.monotonic() - t0 > timeout:
                        raise
                    time.sleep(1.0)
            put(dev, {"panel": orig, "panel_confirm": True})
            cfg = dev.config()
            if cfg.get("panel_next") is not None:
                reboot(dev, timeout, log)
                cfg = dev.config()
            ok_rate, got, want = refresh_check(dev, orig)
            if (same(cfg["panel"], orig) and cfg.get("panel_next") is None and cfg.get("panel_trial_s") is None
                    and same_running(cfg.get("panel_now"), orig) and ok_rate):
                log(f"restored: {describe(orig)}; measured {got} us")
                return True
            last = (f"panel {cfg['panel']}, now {cfg.get('panel_now')}, next {cfg.get('panel_next')}, "
                    f"trial {cfg.get('panel_trial_s')}, refresh_us {got} (expected {want})")
        except Exception as e:  # noqa: BLE001
            last = repr(e)
        time.sleep(2 + 2 * k)
    bar = "!" * 72
    print(f"{bar}\nPANEL TIMING NOT RESTORED ({last}).\nBy hand: curl -s -X PUT http://HOST/api/config --json "
          f"'{json.dumps({'panel': orig, 'panel_confirm': True})}' && curl -s -X POST http://HOST/api/reboot\n{bar}",
          file=sys.stderr)
    return False


def preflight(dev):
    """The saved timing, refusing a device the tools can't drive: a trial
    running or staged, a scan that can't be read, the S3 (double-buffered,
    another clock table)."""
    cfg, st = dev.config(), dev.status()
    if "panel" not in cfg:
        raise TimingError("no panel timing in /api/config (firmware too old)")
    if cfg.get("panel_trial_s") is not None or cfg.get("panel_next") is not None:
        raise TimingError("a panel timing trial is running or staged: keep or undo it first")
    scan = st.get("scan")
    if not scan:
        raise TimingError("status scan is null: the panel's scan can't be read")
    if "buffers" in scan:
        raise TimingError("this is the ESP32-S3 (double-buffered): its clock is honest and its refreshes differ; "
                          "these tools are for the classic ESP32")
    orig = {k: cfg["panel"][k] for k in PANEL_KEYS}
    ok, got, want = refresh_check(dev, orig)
    if not ok:
        raise TimingError(f"the saved timing ({describe(orig)}) measures {got} us, not {want}: "
                          "not the classic ESP32's table, so the rate checks would be wrong")
    return orig
