# /// script
# requires-python = ">=3.11"
# dependencies = ["pynacl==1.5.0", "aiohttp==3.12.15"]
# ///
"""tools/connect/fadd-send.py against the mock server and mock panel, in one
process (no device, nothing past 127.0.0.1): the happy path for several
Formulas (the mock card's bytes equal gallery-out's), the same again
(already there), neon-city (17,645 B of source) landing within the 32 KB
limit, a Formula over the limit skipped and forced (too-big), a resume after a
dropped connection, every red case with its refusal, a panel that wrongly
takes a bad signature caught (the red cases can fail), `rate` waited out
(its `retry_ms` followed), `quota` stopping the run and naming its `why`, Ctrl-C mid-add, SIGTERM and SIGHUP mid-add (the
tool run as a process), a removal that fails a few times (tried again,
PASS) or always (exit 2, how to remove it by hand), and after every run its
controller gone and no secret printed: not the pairing secret, the
controller's key, nor the API key (a recognizable fake one, which the mock
panel asks for on every LAN route). One PASS line per check; `FADD-SEND
TEST PASS` at the end.

    GALLERY_OUT=target/gallery-out uv run tools/connect/fadd_send_test.py   # or: make connect-mock
"""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import io
import os
import signal
import sys
import time
from pathlib import Path

import aiohttp
from aiohttp import web

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import odc  # noqa: E402
from mock_panel import Panel  # noqa: E402
from mock_server import Server  # noqa: E402

spec = importlib.util.spec_from_file_location("fadd_send", HERE / "fadd-send.py")
fs = importlib.util.module_from_spec(spec)
sys.modules["fadd_send"] = fs
spec.loader.exec_module(fs)

GAL = Path(os.environ.get("GALLERY_OUT", HERE.parents[1] / "target" / "gallery-out"))
passed = 0
printed = io.StringIO()
secrets: list[str] = []
# A recognizable fake API key: the sender takes it from $OPENDMD_API_KEY, the
# mock panel asks for it on every LAN route (MockSeam need=); never printed.
FAKE_KEY = "FAKE-API-KEY-fadd-" + os.urandom(6).hex()
os.environ["OPENDMD_API_KEY"] = FAKE_KEY


def ok(cond, what):
    global passed
    if not cond:
        print(f"FAIL: {what}")
        print("---- the tool's output ----\n" + printed.getvalue()[-4000:])
        sys.exit(1)
    passed += 1
    print(f"PASS {what}", flush=True)


def published(slug):
    return (GAL / f"{slug}.psi").read_bytes(), (GAL / f"{slug}.psb").read_bytes()


async def main():
    if not (GAL / "plasma.psb").exists():
        sys.exit(f"no {GAL}/plasma.psb: make gallery-out first")
    server = Server()
    runner = web.AppRunner(server.app())
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    async with aiohttp.ClientSession() as http:
        panel = Panel(base)
        task = asyncio.create_task(panel.run(http))
        await asyncio.wait_for(panel.connected.wait(), 5)
        panel.formulas_every = 1.0  # (5 s on a board; the tool waits it out either way)
        seam = fs.MockSeam(panel, key=os.environ.get("OPENDMD_API_KEY"), need=FAKE_KEY)

        def say(*a, end="\n", flush=False, **_):
            printed.write(" ".join(str(x) for x in a) + end)

        async def go(*argv, space="0.3"):
            opts = fs.parser().parse_args(["--mock", "--gallery-out", str(GAL), "--space", space, *argv])
            out0 = len(printed.getvalue())
            code, rep = await fs.run(opts, http, base, seam, say)
            s = rep.pop("_sender")
            secrets.append(bytes(s.ctl.sk).hex())  # the controller's private key (seed)
            k = bytes.fromhex(rep["k"])
            ok(k not in panel.keys and rep["removed"], f"[{' '.join(argv)}] its controller removed at the end ({fs.LABEL}, {rep['k']})")
            return code, rep, printed.getvalue()[out0:]

        # --- Blue: the happy path ------------------------------------------------
        happy = ["plasma", "fire", "big-clock", "matrix", "rotozoom", "time-gate"]
        code, rep, out = await go("--only", ",".join(happy))
        ok(code == 0 and "FADD-SEND PASS" in out, f"happy path: exit 0, FADD-SEND PASS ({code})")
        for r in rep["adds"]:
            src, psb = published(r["slug"])
            ok(r["status"] == "landed" and r["stem"] == r["slug"] and panel.files.get(r["stem"]) == (src, psb) and not r["problems"],
               f"{r['slug']}: landed, the mock card's .psi and .psb are gallery-out's bytes ({r['parts']} parts, ack {r['ack_ms']} ms)")
            ok(r["parts"] == -(-(len(src) + len(psb)) // odc.ADD_MAX_PART), f"{r['slug']}: one part per 384 bytes, source then compiled file")
        ok(" ".join(happy) == " ".join(r["slug"] for r in rep["adds"]), "the Formulas in the order asked")
        ok("formulas: abi 3, gk [0]" in out, "formulas' abi and gk printed")

        code, rep, out = await go("--only", "plasma,fire")
        ok(code == 0 and [r["status"] for r in rep["adds"]] == ["there", "there"] and all(r["parts"] == 0 for r in rep["adds"]),
           "the same again: done at once, no parts, nothing written (already there)")

        code, rep, out = await go("--only", "neon-city")
        ok(code == 0 and [r["status"] for r in rep["adds"]] == ["landed"] and panel.files.get("neon-city") == published("neon-city") and not rep["skipped"],
           "neon-city (17,645 B of source) within the 32 KB limit: landed, its bytes gallery-out's")
        # A Formula over the limit: none in the gallery now, so the limit is
        # lowered for these two (both the tool and the mock panel read odc's).
        real_max = odc.ADD_MAX_SOURCE
        odc.ADD_MAX_SOURCE = 16 * 1024  # (the earlier limit, which neon-city is over)
        try:
            code, rep, out = await go("--only", "neon-city")
            ok(code == 0 and rep["skipped"] == ["neon-city"] and not rep["adds"] and "17645 B (the panel takes at most 16384)" in out, "a Formula over the source limit: skipped by default, with a note")
            panel.files.pop("neon-city", None)
            code, rep, out = await go("--only", "neon-city", "--force-too-big")
            ok(code == 0 and rep["adds"][0].get("err") == "too-big" and "neon-city" not in panel.files, "...forced: too-big, nothing held")
        finally:
            odc.ADD_MAX_SOURCE = real_max

        # --- Resume ------------------------------------------------------------------
        code, rep, out = await go("--resume-test", "--resume-formula", "starfield")
        rs = rep["resume"]
        ok(code == 0 and rs["pass"] and rs["next"] == rs["want"] and rs["want"] > 0, f"resume: after a dropped connection the same formula-add answers next {rs['next']} (want {rs['want']})")
        ok(panel.files.get("starfield") == published("starfield"), "resume: starfield landed whole, its bytes gallery-out's")
        code, rep, out = await go("--resume-test")
        ok(code == 0 and rep["resume"]["pass"] and rep["resume"]["formula"] not in happy + ["starfield"], f"resume with the default pick: a Formula not on the card ({rep['resume']['formula']})")

        # --- Red ----------------------------------------------------------------------
        before = dict(panel.files)
        code, rep, out = await go("--red", "all", space="2.1")
        ok(code == 0 and set(rep["red"]) == set(fs.RED_NAMES), f"red all: every case run ({len(rep['red'])})")
        for name, (passed_, got) in rep["red"].items():
            ok(passed_, f"red {name}: {got}")
        ok(panel.files == before, "red: nothing landed on the mock card")

        # Purple: a panel that wrongly takes a bad signature is caught.
        real = odc.gallery_check
        odc.gallery_check = lambda *a, **k: None
        try:
            code, rep, out = await go("--red", "garbage-sig,wrong-abi")
        finally:
            odc.gallery_check = real
            panel.add = None
        ok(code == 1 and not rep["red"]["garbage-sig"][0] and "FAIL red garbage-sig" in out and "FADD-SEND FAIL" in out,
           "purple: a panel taking a garbage signature makes red garbage-sig FAIL (exit 1)")

        # --- rate, quota, Ctrl-C ------------------------------------------------------------
        panel.add_every = 2.0
        code, rep, out = await go("--only", "stripes,vignette", space="0")
        panel.add_every = None
        ok(code == 0 and all(r["status"] == "landed" for r in rep["adds"]) and rep["adds"][1]["retries"] >= 1,
           f"rate: the card-read rate waited out and tried again ({rep['adds'][1]['retries']} retries), both landed")
        ok(fs.rate_wait({"err": "rate", "retry_ms": 1234}, 9.0) == 1.284 and fs.rate_wait({"err": "rate"}, 9.0) == 9.0,
           "rate: a retry_ms is waited exactly (a little over), its absence the default")

        panel.add_started = [time.monotonic()] * (odc.ADD_DAY_ADDS - 1)
        code, rep, out = await go("--only", "rain,moire,crt")
        panel.add_started = []
        ok(code == 3 and [r["status"] for r in rep["adds"]] == ["landed", "err"] and rep["adds"][1]["err"] == "quota" and rep["adds"][1].get("why") == "day"
           and f"STOPPED on quota: likely day: the per-key day limit: {odc.ADD_DAY_ADDS} adds" in out
           and "crt" not in panel.files, "quota: the run stops cleanly at the day's limit (exit 3) and names it by the panel's why (day, 64)")

        opts = fs.parser().parse_args(["--mock", "--gallery-out", str(GAL), "--only", "rift-patrol"])
        t = asyncio.create_task(fs.run(opts, http, base, seam, say))
        for _ in range(100):
            await asyncio.sleep(0.1)
            if panel.add and panel.add["next"] > 0:
                break
        k = panel.add["k"] if panel.add else None
        t.cancel()
        try:
            await t
            cancelled = False
        except asyncio.CancelledError:
            cancelled = True
        ok(cancelled and k is not None and k not in panel.keys and panel.add is None and "rift-patrol" not in panel.files,
           "Ctrl-C mid-add: the run is cancelled, its controller removed anyway (its held add with it)")

        # --- An add given way to another key's (no part for a minute) --------------------------
        # Mid-add, its clock is made a minute old and another key's add takes
        # the panel's one add (and lands at once): the tool's next part is
        # told `gave-way`, and its formula-add again starts it afresh.
        opts = fs.parser().parse_args(["--mock", "--gallery-out", str(GAL), "--space", "0.3", "--only", "rift-patrol"])
        out0 = len(printed.getvalue())
        t = asyncio.create_task(fs.run(opts, http, base, seam, say))
        for _ in range(100):
            await asyncio.sleep(0.05)
            if panel.add and panel.add["next"] > 0:
                break
        owner = panel.add["k"] if panel.add else None
        other = b"\x77" * 8
        if owner is not None:
            panel.add["at"] -= panel.give_way_s + 1
            src = b"// given way test"
            panel.on_add(other, {"id": 4242, "stem": "gave-way-test", "src_size": len(src), "psb_size": 0,
                                 "src_sha256": hashlib.sha256(src).digest(), "psb_sha256": b""})
            panel.add["landed"] = True
            panel.add["target"] = "gave-way-test"
        given = panel.gave_way
        code, rep = await t
        out = printed.getvalue()[out0:]
        secrets.append(bytes(rep.pop("_sender").ctl.sk).hex())
        r = rep["adds"][0] if rep.get("adds") else {}
        ok(owner is not None and given is not None and given[0] == owner, "gave way: another key's add took the idle one's place (the mock panel noted whose)")
        ok(code == 0 and r.get("status") == "landed" and r.get("gave_way") == 1 and panel.files.get("rift-patrol") == published("rift-patrol") and not r.get("problems"),
           f"gave way: the next part told gave-way, the same formula-add again started afresh and landed whole ({r.get('parts')} parts, {r.get('resyncs')} resyncs)")
        ok(panel.gave_way is None, "gave way: the owner's new add clears the note")
        # (A busy answer while another key's add is held now carries when.)
        panel.add = {"k": other, "a": {"id": 1}, "target": "x", "next": 0, "buf": b"", "at": time.monotonic()}
        try:
            panel.on_add(owner or b"\x01" * 8, {"id": 2, "stem": "y"})
            busy = None
        except odc.Bad as e:
            busy = (str(e), e.extra)
        panel.add = None
        ok(busy and busy[0] == "busy" and 0 < busy[1].get("retry_ms", 0) <= odc.ADD_GIVE_WAY_S * 1000,
           f"another key's add held: busy with retry_ms until it gives way ({busy})")

        # --- The controller's removal failing -------------------------------------------------
        seam.remove_fails = 2
        code, rep, out = await go("--only", "plasma")
        ok(code == 0 and "FADD-SEND PASS" in out and "not listed any more after 3 tries (failed (503), failed (503), removed)" in out
           and "BY HAND" not in out, "removal failing twice: tried again (0.5, 1 s apart), removed on the third, PASS")

        seam.remove_fails = 10**6
        opts = fs.parser().parse_args(["--mock", "--gallery-out", str(GAL), "--space", "0.3", "--only", "plasma"])
        out0 = len(printed.getvalue())
        code, rep = await fs.run(opts, http, base, seam, say)
        out = printed.getvalue()[out0:]
        secrets.append(bytes(rep.pop("_sender").ctl.sk).hex())
        k = rep["k"]
        curl = f'curl -fsS -X DELETE -H "Authorization: Bearer $OPENDMD_API_KEY" {seam.lan}/api/connect/controllers/{k}'
        ok(code == 2 and not rep["removed"] and bytes.fromhex(k) in panel.keys and "FADD-SEND PASS" not in out and "FADD-SEND ERROR" in out
           and f"NOT removed after {fs.REMOVE_TRIES} tries" in out, f"removal failing always: tried {fs.REMOVE_TRIES} times, exit 2, not a PASS")
        ok(curl in out and f"{seam.lan}/#settings/remote" in out and f'Remove beside "{fs.LABEL}"' in out,
           "removal failing always: how to remove it by hand printed (the curl with its key id, the API key as $OPENDMD_API_KEY; the web app's Remote control)")
        seam.remove_fails = 0
        ok(seam.remove_now(k) == "removed" and bytes.fromhex(k) not in panel.keys, "(that controller removed by the test)")

        # --- The API key is used, and a wrong one refused --------------------------------------
        ok(seam.authed > 0, f"the mock panel's LAN routes saw the API key ({seam.authed} requests)")
        bad = fs.MockSeam(panel, key=None, need=FAKE_KEY)
        opts = fs.parser().parse_args(["--mock", "--gallery-out", str(GAL), "--only", "plasma"])
        out0 = len(printed.getvalue())
        code, rep = await fs.run(opts, http, base, bad, say)
        out = printed.getvalue()[out0:]
        ok(code == 2 and "401" in out and not panel.keys, "without the API key: the mock panel refuses (401), exit 2 (the check is real)")
        panel.window = None

        # --- SIGTERM and SIGHUP mid-add, the tool as a process ------------------------------
        for sig in (signal.SIGTERM, signal.SIGHUP):
            env = dict(os.environ, OPENDMD_API_KEY=FAKE_KEY, FADD_MOCK_PANEL_KEY=FAKE_KEY)
            p = await asyncio.create_subprocess_exec(
                sys.executable, str(HERE / "fadd-send.py"), "--mock", "--gallery-out", str(GAL), "--only", "rift-patrol",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env)
            got = b""
            t_end = time.monotonic() + 30
            while time.monotonic() < t_end:
                try:
                    chunk = await asyncio.wait_for(p.stdout.read(256), 1)
                except asyncio.TimeoutError:
                    continue
                if not chunk:
                    break
                got += chunk
                i = got.find(b"rift-patrol (")
                if i >= 0 and b"." in got[i:].split(b") ", 1)[-1]:
                    break
            p.send_signal(sig)
            rest, _ = await asyncio.wait_for(p.communicate(), 30)
            text_p = (got + rest).decode("utf-8", "replace")
            printed.write(text_p)
            name = signal.Signals(sig).name
            ok(p.returncode == 128 + sig and f"{name}: stopping" in text_p and "controller fadd-send: removed; not listed any more" in text_p
               and "mock panel: 0 controllers left" in text_p and "rift-patrol: landed" not in text_p,
               f"{name} mid-add: the controller removed, exit {p.returncode} (want {128 + sig})")
            ok(FAKE_KEY not in text_p, f"{name}: the API key not in the process's stdout/stderr")

        # --- Nothing secret printed --------------------------------------------------------
        text = printed.getvalue()
        ok(FAKE_KEY not in text, f"no API key in the output ({FAKE_KEY[:13]}...)")
        ok(seam.secrets and not any(s in text for s in seam.secrets), f"no pairing secret in the output ({len(seam.secrets)} windows)")
        ok(secrets and not any(s in text for s in secrets), f"no controller private key in the output ({len(secrets)} keys)")
        ok(not panel.keys, "no controller left on the mock panel")
        task.cancel()
    await runner.cleanup()
    print(f"FADD-SEND TEST PASS ({passed} checks)")


if __name__ == "__main__":
    asyncio.run(main())
