# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Flip the panel between two timings with one picture kept on it, for the
owner's eyes (the rig checks: /srv/scratch/fast-refresh/RIG-CHECKS.md).

    uv run tools/refresh-ab.py HOST A B (--formula F | --gif PATH)
        [--hold SECONDS] [--flips N] [--restart-timeout 150]

A and B are timings: a refresh in Hz on the classic ESP32 (69, 72, 125,
137, 212, 250, 326, 425; docs/firmware.md "Panel timing") or `I2S/MIN`
(`16/120`), then any of `+lb2` (latch_blanking 2), `+split` / `+nosplit`
(panel_split). What a spec leaves out stays as saved.

`--formula`: a built-in test picture (`ramp`: the grey ramp, black to white
across the top half and the grey values 184..204 a level every 6 columns
across the bottom; `bar128` / `bar512`: a 5 px white bar crossing the panel
at 128 or 512 px a second, `smooth`), a Formula of the repo's by its stem
(`neon-city`: by reference when it is bundled, else built from
opendmd-web/formulas/ and sent as a path), `@formula:<name>`, or a .psi file (built with the repo's `psi`; `PSI=`
names another binary). `--gif`: a card path.

A change of clock or refresh is a restart: the panel goes dark and comes
back in about 10-40 s (the tool prints each one's time), then the picture
is played again. A change of `latch_blanking` or `panel_split` alone is
instant. Interactive by default: Enter flips, `q` Enter ends. `--hold S`
flips by itself every S seconds (after the picture is back), `--flips N`
times in all (default 3: A, B, A, B), for filming.

Puts back the saved timing (checked as tools/refresh-sweep.py does) and
`panel_split`, and the playlist playing, at the end and on Ctrl-C, SIGTERM
or SIGHUP. Exit 0; 1 a timing refused or an error (restored); 2 the restore
could not be confirmed.
"""
import argparse
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import refresh_timing as rt  # noqa: E402

BSAB = rt.BSAB

RAMP = """name "Grey ramp"
about "Top: black to white across. Bottom: grey 184 to 204, a level every 6 columns"
-- Top half: 0 to 1 across the panel (x). Bottom half: the grey values
-- 184..204, a level every 6 columns: through the driver's CIE table the
-- panel codes 112..141, the step from 193 (code 126; 127 is never sent)
-- to 194 (code 128) between columns 59 and 60.
fine = (184 + min(floor(px / 6), 20)) / 255
gray(py < 16 ? x : fine)
"""
BAR = "name \"Bar {speed} px/s\"\nsmooth\nloop {loop}\ngray(abs(x - phase) < 0.02)\n"
BUILTIN = {
    "ramp": RAMP,
    "bar128": BAR.format(speed=128, loop=1),
    "bar512": BAR.format(speed=512, loop=0.25),
}


def item_path(a):
    if a.gif:
        return a.gif, a.gif
    f = a.formula
    if f in BUILTIN:
        return BSAB.path_of(BUILTIN[f]), f
    if f.startswith("@formula"):
        return f, f
    p = pathlib.Path(f)
    if p.suffix == ".psi" and p.exists():
        return BSAB.path_of(p.read_text()), p.name
    if "/" not in f and "." not in f:
        # A bundled one by reference; one of the repo's that isn't bundled
        # (Neon city) built and sent as a path (≤ 6,144 B).
        src = rt.ROOT / "opendmd-web" / "formulas" / f"{f}.psi"
        if src.exists() and "-- bundle" not in src.read_text().splitlines():
            return BSAB.path_of(src.read_text()), f
        return f"@formula:{f}", f
    raise SystemExit(f"--formula {f!r}: ramp, bar128, bar512, @formula:<name>, a bundled name or a .psi file")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("host")
    ap.add_argument("a")
    ap.add_argument("b")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--formula")
    g.add_argument("--gif")
    ap.add_argument("--hold", type=float, help="flip by itself every HOLD seconds")
    ap.add_argument("--flips", type=int, default=3, help="with --hold: flips in all (3: A B A B)")
    ap.add_argument("--restart-timeout", type=float, default=150)
    a = ap.parse_args()
    if a.hold is None and not sys.stdin.isatty():
        sys.exit("stdin is not a terminal: give --hold SECONDS")

    dev = rt.Device(a.host)
    rt.install_signals()
    try:
        orig = rt.preflight(dev)
        specs = [rt.parse_spec(a.a, orig), rt.parse_spec(a.b, orig)]
    except (rt.TimingError, ValueError) as e:
        sys.exit(f"refusing: {e}")
    path, name = item_path(a)
    saved_split = dev.config().get("panel_split")
    print(f"saved timing: {rt.describe(orig)}; panel_split {saved_split}")
    for tag, (panel, split, spec) in zip("AB", specs):
        print(f"{tag} = {spec}: {rt.describe(panel)}" + ("" if split is None else f", panel_split {split}"))

    failed, restarts = None, []
    try:
        k = 0
        while True:
            tag = "AB"[k % 2]
            panel, split, spec = specs[k % 2]
            print(f"\n--> {tag} ({spec})", flush=True)
            got = rt.apply(dev, panel, a.restart_timeout)
            if got["restart_s"]:
                restarts.append(got["restart_s"])
            want_split = saved_split if split is None else split
            if want_split is not None and dev.config().get("panel_split") != want_split:
                dev.put({"panel_split": want_split})
            rt.play(dev, path)
            print(f"    ON THE PANEL: {tag} = {spec}, {name}" + (f" (the restart took {got['restart_s']:.0f} s)" if got["restart_s"] else ""))
            if a.hold is not None:
                if k >= a.flips:
                    time.sleep(a.hold)
                    break
                time.sleep(a.hold)
            else:
                if input(f"    Enter: switch to {'AB'[(k + 1) % 2]}; q Enter: finish > ").strip().lower().startswith("q"):
                    break
            k += 1
    except rt.TimingError as e:
        failed = f"refused: {e}"
    except (KeyboardInterrupt, EOFError, rt.Interrupted) as e:
        failed = f"interrupted ({type(e).__name__} {e})"
    except Exception as e:  # noqa: BLE001
        failed = f"error: {e!r}"
    finally:
        with rt.shielded():
            print("\nputting things back…")
            ok_split = True
            if saved_split is not None:
                ok_split = BSAB.restore(dev, {"panel_split": saved_split})
            ok = rt.restore(dev, orig, a.restart_timeout)
            try:
                dev.req("POST", "/api/skip", {})
            except Exception:  # noqa: BLE001
                pass
    if restarts:
        print(f"restarts: {', '.join(f'{s:.0f}' for s in restarts)} s")
    if failed:
        print(f"STOPPED: {failed}", file=sys.stderr)
    if not (ok and ok_split):
        sys.exit(2)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
