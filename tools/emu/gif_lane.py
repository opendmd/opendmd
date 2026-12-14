"""The GIF's own Formula lane (`run.py gif`, `make emu-gif`): the release image on the virtual
access point, the guest's port 80 on 127.0.0.1 (inside the private network namespace run.py sets
up, as the API lane's). A GIF with a Formula of its own (`/formulas/gifs/<folder>/<name>.psi` and
`.psb`, opendmd_core::layout::gif_formula), uploaded over the API and played:

  look    PUT /api/config look_formula (a bundled look): formula_look.source "setting"
  upload  the blacksmith GIF (art/Blacksmith.gif) to /gifs/EmuGif/, its Formula (--gif-formula,
          a painting one with cues: sparks with pset when the hammer lands, firelight) and its .psb (--gif-psb) to
          /formulas/gifs/EmuGif/: card_formulas.gifs.known >= 1
  reboot  POST /api/reboot (a copy of the card written through): the start-up walk of
          /formulas/gifs/ finds it (card_formulas.gifs: known 1, sources 1, current or prepared
          1) and the console's `GIFs with a Formula of their own` line
  play    POST /api/play the GIF: formula_look.source "gif" and held > 0 (a painting Formula's
          buffers taken), the console's `has its own Formula` line; then held at every read, 2 s
          apart, for 30 s (a status read is no cause to give it back)
  next    POST /api/skip: the next file plays and formula_look.source is "setting" again (the
          look back, its program built again)
  move    POST /api/files/move to another name: "formula":"moved", the Formula's files at the
          new name's place and none at the old; played again, source "gif" (the list followed)
  delete  DELETE the GIF: "formula":"removed", the Formula's files gone; the next file's source
          "setting"

Prints EMU_GIF_OK. Correctness only, never timing: the emulator's heap is not a test board's.
"""
import os
import re
import subprocess
import time
from pathlib import Path

from api_lane import PORT, WIFI, Api, Emulator, LaneFail, machine, q, seeded_image

CONNECTED = re.compile(r"WiFi connected, IP ")
GIF = re.compile(r"\] /gifs/\S+\.gif <- ")
OWN = re.compile(r"formula look: (\S+) has its own Formula \((\d+) B, read in (\d+) ms\)")
NOT_BUILT = re.compile(r"formula look: (\S+)'s own Formula does not build")
GAVE = re.compile(r"formula look: given back for (\w+)")
WALK = re.compile(r"formulas: (\d+) GIFs with a Formula of their own.*")
HERE = Path(__file__).resolve().parents[2]
DIR, NAME = "/gifs/EmuGif", "Blacksmith"
POLL_S, POLL_FOR_S = 2.0, 30


def run(a, sim, rom, fail_rx) -> int:
    t0 = time.time()
    logs = a.log.parent if a.log else a.emu_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log = a.log or logs / f"gif-{time.strftime('%Y%m%d-%H%M%S')}.log"
    src = Path(a.gif_formula or HERE / "opendmd-core/tests/gif-formula/Blacksmith-cues.psi")
    psb = Path(a.gif_psb) if a.gif_psb else None
    if not psb or not psb.exists():
        print(f"EMU_GIF_FAIL: no compiled Formula (--gif-psb {psb}): run make emu-gif-psb")
        return 1
    gif_bytes = (HERE / "art/Blacksmith.gif").read_bytes()
    emu = None
    passes, failed = [], []

    def ok(name, detail):
        line = f"pass  {name}: {detail}"
        passes.append(line)
        print(line, flush=True)

    def bad(name, detail):
        print(f"FAIL  {name}: {detail}", flush=True)
        failed.append(name)

    card = logs / f"gif-{time.strftime('%Y%m%d-%H%M%S')}-card.img"
    try:
        image = seeded_image(a.image, a.emu_dir / "gif")
        subprocess.run(["cp", "--sparse=always", str(a.card), str(card)], check=True)
        cmd = [*machine(sim, "esp32", image, rom, ["--sd-rw", str(card)]), "--max-seconds", str(a.seconds or 1800),
               "--console", "uart0", "--wifi", WIFI, "--net", "nat", "--hostfwd", f"tcp:127.0.0.1:{PORT}-:80", "--no-dump"]
        emu = Emulator(cmd, dict(os.environ), log, fail_rx, "gif")
        emu.start()
        api = Api(emu)
        i, _ = emu.wait_for(CONNECTED, 600, what="WiFi connected at boot")
        emu.wait_for(GIF, 600, i, what="a GIF started")
        api.wait_up(300)
        fl = lambda s: s.get("formula_look") or {}
        on = lambda s: (s.get("now_playing") or {}).get("path")

        def wait_status(cond, timeout, what):
            end, st = time.time() + timeout, None
            while time.time() < end:
                st = api.status()
                if cond(st):
                    return st
                emu.check()
                time.sleep(1)
            raise LaneFail(f"{what} not seen within {timeout} s wall: now playing {on(st or {})!r}, "
                           f"formula_look {fl(st or {})}, card_formulas.gifs {((st or {}).get('card_formulas') or {}).get('gifs')}")

        # look
        api.json("PUT", "/api/config", {"look_formula": "@formula:glitter"})
        st = wait_status(lambda s: fl(s).get("source") == "setting", 120, "the setting's look")
        ok("look", f"formula_look {fl(st)}")

        # upload
        gif, other = f"{DIR}/{NAME}.gif", f"{DIR}/Smith.gif"
        fpath = lambda g: "/formulas/gifs/" + g[len("/gifs/"):-4]
        api.call("PUT", "/api/files" + q(gif), gif_bytes)
        api.call("PUT", "/api/files" + q(fpath(gif) + ".psi"), src.read_bytes())
        api.call("PUT", "/api/files" + q(fpath(gif) + ".psb"), psb.read_bytes())
        st = wait_status(lambda s: ((s.get("card_formulas") or {}).get("gifs") or {}).get("known", 0) >= 1, 60,
                         "card_formulas.gifs.known >= 1")
        ok("upload", f"{gif} and its Formula ({len(src.read_bytes())} B, {psb.stat().st_size} B compiled): "
                     f"card_formulas.gifs {st['card_formulas']['gifs']}")

        # reboot
        m = emu.mark()
        emu.resets_allowed += 1
        _, r = api.json("POST", "/api/reboot")
        if r.get("rebooting") is not True:
            raise LaneFail(f"POST /api/reboot answered {r}")
        emu.wait_for(CONNECTED, 600, m, what="WiFi connected after the reboot")
        api.wait_up(300)
        walk = emu.find(WALK, m)
        g = lambda s: ((s.get("card_formulas") or {}).get("gifs") or {})
        st = wait_status(lambda s: g(s).get("sources") == 1, 300, "card_formulas.gifs.sources 1 after the reboot")
        gg = g(st)
        if not walk or gg.get("known") != 1 or gg.get("current", 0) + gg.get("prepared", 0) != 1:
            bad("reboot", f"card_formulas.gifs {gg}; walk line {[w[1].group(0) for w in walk]}")
        else:
            ok("reboot", f"card_formulas.gifs {gg}; `{walk[0][1].group(0)[:160]}`")

        # play
        m = emu.mark()
        api.json("POST", "/api/play", {"path": gif})
        st = wait_status(lambda s: on(s) == gif and fl(s).get("source") == "gif" and fl(s).get("held", 0) > 0, 120,
                         "the GIF's own Formula held over it")
        own = emu.find(OWN, m)
        if not own:
            bad("play", f"no `has its own Formula` line (does not build: {[x[1].group(0) for x in emu.find(NOT_BUILT, m)]})")
        else:
            g = own[0][1]
            # Streamed to the panel (no glow): no picture of its own, so a
            # painting Formula holds well under the 25 KB it held with one.
            if fl(st)["held"] >= 20_000:
                bad("play", f"held {fl(st)['held']} B: not streamed (a picture of its own)")
            ok("play", f"formula_look.source gif, held {fl(st)['held']} B (streamed); `{g.group(0)}`")
        reads, dropped = 0, []
        start = time.time()
        while time.time() - start < POLL_FOR_S:
            s = api.status()
            reads += 1
            if on(s) != gif or fl(s).get("source") != "gif" or fl(s).get("held", 0) <= 0:
                dropped.append((s["uptime_secs"], on(s), fl(s)))
            time.sleep(POLL_S)
        gave = emu.find(GAVE, m)
        if dropped:
            bad("held", f"not held at {len(dropped)} of {reads} reads (first: {dropped[0]}); give-backs {[x[1].group(1) for x in gave]}")
        else:
            ok("held", f"held at all {reads} reads, 2 s apart; lowest free heap while held {fl(s).get('low')} B; "
                       f"frame_us {fl(s).get('frame_us')}, jit {fl(s).get('jit')}")

        # next
        api.json("POST", "/api/skip")
        st = wait_status(lambda s: on(s) not in (gif, None) and fl(s).get("source") == "setting", 120,
                         "the next file with the setting's look back")
        ok("next", f"{on(st)}: formula_look.source setting, held {fl(st).get('held')} B")

        # move
        _, r = api.json("POST", "/api/files/move", {"from": gif, "to": other})
        if r.get("formula") != "moved":
            bad("move", f"the reply's formula is {r.get('formula')!r}: {r}")
        else:
            codes = [api.raw("GET", q(fpath(p) + ext))[0] for p in (other, gif) for ext in (".psi", ".psb")]
            if codes != [200, 200, 404, 404]:
                bad("move", f"GET the new name's .psi, .psb, the old's: {codes}, wanted 200 200 404 404")
            else:
                api.json("POST", "/api/play", {"path": other})
                st = wait_status(lambda s: on(s) == other and fl(s).get("source") == "gif", 120,
                                 "the moved GIF with its own Formula")
                ok("move", f"{r}; the files followed, played again: source gif, held {fl(st).get('held')} B")

        # delete
        api.json("POST", "/api/skip")
        wait_status(lambda s: on(s) not in (other, None), 120, "the next file")
        _, r = api.json("DELETE", "/api/files" + q(other))
        codes = [api.raw("GET", q(fpath(other) + ext))[0] for ext in (".psi", ".psb")]
        if r.get("formula") != "removed" or codes != [404, 404]:
            bad("delete", f"reply {r}, GET its Formula's .psi, .psb: {codes}, wanted removed, 404 404")
        else:
            st = api.status()
            ok("delete", f"{r}; the Formula's files gone; now {on(st)}, source {fl(st).get('source')}, "
                         f"card_formulas.gifs {(st.get('card_formulas') or {}).get('gifs')}")
        emu.check()
    except LaneFail as e:
        print(f"EMU_GIF_FAIL: {e}")
        if emu:
            print(f"--- last console lines of {emu.log}:")
            print(emu.tail())
        return 1
    finally:
        if emu and not emu.done:
            emu.kill()
    print(f"emu: log {log}")
    if not failed:
        card.unlink(missing_ok=True)
    if failed:
        print(f"EMU_GIF_FAIL: {', '.join(failed)} ({time.time() - t0:.0f} s wall)")
        return 1
    print(f"EMU_GIF_OK ({time.time() - t0:.0f} s wall)")
    return 0
