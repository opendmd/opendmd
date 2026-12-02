# /// script
# requires-python = ">=3.11"
# dependencies = ["pynacl==1.5.0", "aiohttp==3.12.15", "pillow"]
# ///
"""Remote control's client in the emulator (`make emu-connect`): the real
firmware against tools/connect/mock_server.py, over TLS. Correctness only,
never timing (every figure is the emulator's).

The image (`make emu-image-connect`: `connect`, `connect-test`; no `emu-census` since 2026-12-02) is built
for the host `connect.test` at 10.0.2.2:8443, a local test root pinned
beside the real ones, a 30 s hold after boot, and one test controller key
(made from a fixed string here: `pubkey` prints it) it starts with. It
boots with WiFi credentials seeded, on esp32sim's virtual access point,
inside a private network namespace (`unshare -rn`: nothing reaches a real
network or device); 10.0.2.2 is put on the loopback, where the mock server
listens with TLS 1.2 (the panel's side) and on 127.0.0.1:8787 in plain
HTTP (the controllers' side, this script's).

Blue: Remote control off by default; switched on over the LAN (no hold);
registration, `hello`, `keys`, `info`; a controller attaches, watches and
gets status; play, next, previous, pause, brightness, playlist,
playlists, formulas (the built-in ones and the card's that can play, put on
the card over the LAN; one played by remote), controllers, name,
add-controller; the LAN routes; the panel
reconnecting after a server close; a refusal (4403) and a too-new close
(4406) handled by policy; the server gone and back; pairing (the LAN
link's window with its QR code on the panel, a guest found by `pair_id`,
the key stored with can_add, `keys` before `paired`, `mac2`, `pair-close`, "Remote control added", the new device's
commands; a window cancelled on the LAN); GIF sends (`hello` says
`send` and the window; a GIF and its prepared copy land in /gifs/Sent/
and /cache/Sent/ byte for byte, play once, the network worker's stack
and heap read during it; a taken name gets the next; a 200 KB send
resumed after the server drops the panel, by the same key); switch off;
forget (a new identity); a restart (the identity kept, back after the
hold); the server's lookup (`dns_lookups`, alone with
EMU_CONNECT_ONLY=dns): against a DNS responder in the namespace that
drops answers or answers late, a given-up lookup is one failure, a stuck
one is reported, DNS backoff stays under 30 s, a late address is used.
Red, each refused by the panel itself (frames put straight onto the
panel's socket, past the server's pre-check) and none reaching the player:
replayed, stale-session, wrong-panel, tampered, unsigned-by-a-stranger,
disallowed (update, delete, wifi, reboot, ...), bad paths and arguments,
an over-long body, a one-level key adding another, a removed key, a flood
(the panel's own rate), chunks and unknown frame types (no answer).
Sends' red: another key's `send` for the held transfer (`busy`, put
straight onto the panel's socket), another key's other transfer while one is held
(`busy`); a landed send signed again (answered as landed, no second
file); bytes that miss the signed hash
(`err` bad-arg, the `.part` gone); a chunk outside the credit (put on
the panel's socket: abandoned, bad-arg, gone); over 512 KB (`too-big`);
no card (`no-card`); a LAN upload under way (`busy`); a cancel (its
`.part` gone); the quota spent (`quota`); and every credit the panel
sent within `caps.win` chunks of what it was sent (the mock server
checks each).
Pairing's red: the pair route while off (409) and without the API key
when one is set (401, whatever the body); three wrong MACs (closed, and
`pair-close` at once); a window used once (the server forgets it; a
`pair` put straight onto the panel's socket is `closed`); a label
rewritten by the relay (`bad-mac`, the window kept for the right one); a
window left to expire (the image's 90 s: `pair-close`, the QR code down,
a late `pair` refused).

    uv run tools/connect/emu_lane.py --image <full.bin> --certs <dir> [--card sd.img]
    uv run tools/connect/emu_lane.py pubkey        # the image's test key
    uv run tools/connect/emu_lane.py certs DIR     # the test root and chain
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "tools" / "emu"))
sys.path.insert(0, str(HERE))

import nacl.signing  # noqa: E402

import odc  # noqa: E402

HOST = "connect.test"
# The image's pairing window (Makefile EMU_CONNECT_PAIR_TTL_S).
PAIR_TTL_S = int(os.environ.get("EMU_CONNECT_PAIR_TTL_S", "90"))
SCREEN = re.compile(r"remote control screen: (pairing QR code|added|off)")
CANVAS = re.compile(r"remote control screen: canvas ([0-9a-f]{8}), brightness (\d+), look (\w+)")
PAIR_BRIGHTNESS = 96
LANE_KEY = "emu-lane-api-key-0123"
PORT = 8080
CTL_PORT = 8787
# Throwaway: a test key made from a fixed string, for emulator images only.
TEST_SEED = hashlib.sha256(b"opendmd emu-connect test controller, never a real key").digest()
SCRATCH = os.environ.get("SCRATCH")
EMU_DIR = Path(os.environ.get("EMU_DIR") or (Path(SCRATCH) / "opendmd-emu-sim" if SCRATCH else REPO / "target" / "emu-sim"))
FAIL = [
    (re.compile(r"Guru Meditation"), "Guru Meditation"),
    (re.compile(r"panicked at|\bpanic\b.*\bat\b|abort\(\) was called|\bassert failed\b", re.I), "panic/abort"),
    (re.compile(r"stack overflow", re.I), "stack overflow"),
    (re.compile(r"^Backtrace:"), "backtrace"),
    (re.compile(r"CORRUPT HEAP|heap_caps_.*(alloc|free) failed.*abort", re.I), "heap corruption"),
]
ACCEPTED = re.compile(r"connect: command n=(\d+) from [0-9a-f]+: (ok|refused)")
REFUSED = re.compile(r"connect: command refused: (\S+)")


def test_key() -> nacl.signing.SigningKey:
    return nacl.signing.SigningKey(TEST_SEED)


def make_certs(d: Path, name: str = HOST):
    """A P-384 root, a P-384 intermediate and a P-256 leaf for `name` (the
    shape of Cloudflare's chains), valid from now for 30 days."""
    d.mkdir(parents=True, exist_ok=True)

    def run(*a):
        subprocess.run(["openssl", *a], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    run("ecparam", "-name", "secp384r1", "-genkey", "-noout", "-out", str(d / "root.key"))
    run("req", "-x509", "-new", "-key", str(d / "root.key"), "-sha384", "-days", "30", "-subj", "/O=OpenDMD test/CN=Connect emulator test root",
        "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign", "-out", str(d / "root.pem"))
    run("ecparam", "-name", "secp384r1", "-genkey", "-noout", "-out", str(d / "int.key"))
    run("req", "-new", "-key", str(d / "int.key"), "-subj", "/O=OpenDMD test/CN=Connect emulator test intermediate", "-out", str(d / "int.csr"))
    (d / "int.ext").write_text("basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\n")
    run("x509", "-req", "-in", str(d / "int.csr"), "-CA", str(d / "root.pem"), "-CAkey", str(d / "root.key"), "-CAcreateserial",
        "-days", "29", "-sha384", "-extfile", str(d / "int.ext"), "-out", str(d / "int.pem"))
    run("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(d / "leaf.key"))
    run("req", "-new", "-key", str(d / "leaf.key"), "-subj", f"/CN={name}", "-out", str(d / "leaf.csr"))
    (d / "leaf.ext").write_text(f"subjectAltName=DNS:{name}\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n")
    run("x509", "-req", "-in", str(d / "leaf.csr"), "-CA", str(d / "int.pem"), "-CAkey", str(d / "int.key"), "-CAcreateserial",
        "-days", "28", "-sha384", "-extfile", str(d / "leaf.ext"), "-out", str(d / "leaf.pem"))
    (d / "chain.pem").write_text((d / "leaf.pem").read_text() + (d / "int.pem").read_text())
    run("x509", "-in", str(d / "root.pem"), "-outform", "der", "-out", str(d / "root.der"))
    for f in d.glob("*.csr"):
        f.unlink()


class Fail(Exception):
    pass


# --- DNS: a responder where esp32sim's NAT relays the panel's queries ---------------
DNS_WARN = re.compile(r"^W \((\d+)\) \S+: connect: dns: (.*)$")


def host_resolver() -> str:
    """The nameserver esp32sim relays DNS to (its `host_resolver`: the first
    IPv4 one in /etc/resolv.conf, else 1.1.1.1). In the lane's namespace
    nothing answers there unless this lane does."""
    try:
        for line in Path("/etc/resolv.conf").read_text().splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "nameserver" and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", parts[1]):
                return parts[1]
    except OSError:
        pass
    return "1.1.1.1"


class SlowDns:
    """A DNS responder for `connect.test` (A 10.0.2.2), by `mode`: `drop`
    (no answer: lwIP's own timeout, ~7 emulated s for one server), `nth:N`
    (only the Nth copy of a query is answered: lwIP sends at 0, 1, 2 and 4
    emulated s, so N=4 answers at ~4 s, after a 1 s wait has given up),
    `answer` (at once). Every other name: no answer (as before the lane
    had a responder). Each query is recorded: (wall time, txid, copy)."""

    def __init__(self):
        self.mode = "drop"
        self.queries: list[tuple[float, int, int]] = []
        self.copies: dict[int, int] = {}
        self.answered: list[tuple[float, int]] = []
        self.transport = None

    def connection_made(self, transport):
        self.transport = transport

    def error_received(self, exc):
        pass

    def connection_lost(self, exc):
        pass

    @staticmethod
    def question(q: bytes):
        if len(q) < 12:
            return None
        i, labels = 12, []
        while i < len(q) and q[i] != 0:
            n = q[i]
            labels.append(q[i + 1:i + 1 + n].decode(errors="replace"))
            i += 1 + n
        end = i + 5
        if end > len(q):
            return None
        return ".".join(labels).lower(), int.from_bytes(q[i + 1:i + 3], "big"), end

    def datagram_received(self, q: bytes, addr):
        qq = self.question(q)
        if not qq or qq[0] != HOST or qq[1] != 1:
            return
        txid = int.from_bytes(q[:2], "big")
        copy = self.copies.get(txid, 0) + 1
        self.copies[txid] = copy
        self.queries.append((time.time(), txid, copy))
        mode = self.mode
        if mode == "drop" or (mode.startswith("nth:") and copy != int(mode[4:])):
            return
        end = qq[2]
        r = q[:2] + b"\x81\x80" + b"\x00\x01\x00\x01\x00\x00\x00\x00" + q[12:end]
        r += b"\xc0\x0c\x00\x01\x00\x01" + (60).to_bytes(4, "big") + b"\x00\x04" + bytes([10, 0, 2, 2])
        self.answered.append((time.time(), txid))
        self.transport.sendto(r, addr)


def lane_server():
    """The mock server, recording what the panel says (every text it sends,
    acks included, whoever they are for)."""
    from mock_server import Server

    class Recording(Server):
        def __init__(self):
            super().__init__()
            self.said: list[dict] = []
            self.registered = 0
            self.hellos = 0

        async def register(self, req):
            r = await super().register(req)
            if r.status == 200:
                self.registered += 1
            return r

        async def from_panel(self, rec, dev, ws, text):
            try:
                self.said.append(odc.loads(text.encode()))
            except odc.Bad:
                self.said.append({"t": "_bad", "text": text[:80]})
            await super().from_panel(rec, dev, ws, text)

    return Recording()


class Lane:
    def __init__(self, emu, srv, logs: Path):
        self.emu, self.srv, self.logs = emu, srv, logs
        self.base = f"http://127.0.0.1:{PORT}"
        self.ctl_base = f"http://127.0.0.1:{CTL_PORT}"
        self.passes: list[str] = []
        self.report: dict = {}

    # --- the panel's LAN API --------------------------------------------------
    def _http(self, method, path, body=None, timeout=30.0, key=None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"} if body is not None else {}
        if key:
            headers["Authorization"] = "Bearer " + key
        if method != "GET" and data is None:
            data = b""
        req = urllib.request.Request(self.base + path, method=method, data=data, headers=headers)
        for k in range(10):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return r.status, json.loads(r.read() or b"null")
            except urllib.error.HTTPError as e:
                if e.code == 503 and k < 9:
                    time.sleep(2)
                    continue
                return e.code, None
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                self.emu.check()
                if k == 9:
                    raise
                time.sleep(2)
        return None, None

    async def http(self, method, path, body=None, key=None):
        return await asyncio.to_thread(self._http, method, path, body, 30.0, key)

    async def status(self):
        return (await self.http("GET", "/api/status"))[1] or {}

    async def connect_info(self):
        return (await self.http("GET", "/api/connect"))[1] or {}

    def ok(self, name, detail=""):
        line = f"pass  {name}: {detail}"
        self.passes.append(line)
        print(line, flush=True)

    def expect(self, cond, name, detail=""):
        if not cond:
            raise Fail(f"{name}: {detail}")
        self.ok(name, detail)

    async def wait(self, what, cond, timeout, every=2.0):
        end = time.time() + timeout
        last = None
        while time.time() < end:
            self.emu.check()
            if self.emu.done:
                raise Fail(f"{what}: the emulator stopped ({self.emu.tail(3)})")
            try:
                last = await cond()
            except Exception as e:  # noqa: BLE001
                last = e
            if last and not isinstance(last, Exception):
                return last
            await asyncio.sleep(every)
        c = (await self.status()).get("connect") or {}
        raise Fail(f"{what}: not within {timeout:.0f} s wall (state {c.get('state')!r}, last_error {c.get('last_error')!r}; last {last!r})")

    def rec(self):
        return next(iter(self.srv.panels.values()), None)

    def panel_ws(self):
        r = self.rec()
        return r.panel if r and r.panel is not None and not r.panel.closed else None

    async def open_session(self, what, before_sess=None, timeout=900):
        """Wait for the panel's socket (a session other than `before_sess`)."""

        async def up():
            r = self.rec()
            return r and r.panel is not None and not r.panel.closed and r.sess and r.sess != before_sess and r.sess
        return await self.wait(what, up, timeout)

    def said(self, t, start=0, pred=lambda m: True):
        return [m for m in self.srv.said[start:] if m.get("t") == t and pred(m)]

    async def panel_says(self, what, t, start, pred=lambda m: True, timeout=120):
        async def got():
            hits = self.said(t, start, pred)
            return hits[0] if hits else None
        return await self.wait(what, got, timeout, every=0.5)

    def accepted_since(self, mark):
        return [m for _, m in self.emu.find(ACCEPTED, mark) if m[2] == "ok"]

    # --- frames straight onto the panel's socket (past the server's checks) -----------
    async def inject(self, frame: bytes):
        ws = self.panel_ws()
        if ws is None:
            raise Fail("no panel socket to put a frame on")
        await ws.send_bytes(frame)

    async def injected_ack(self, what, frame, k: bytes, timeout=120):
        start = len(self.srv.said)
        n = None
        if len(frame) > odc.COMMAND_HEAD:
            try:
                n = odc.loads(frame[odc.COMMAND_HEAD:]).get("n")
            except odc.Bad:
                n = None
        await self.inject(frame)
        return await self.panel_says(what, "ack", start, lambda m: m.get("k") == k.hex() and (n is None or m.get("n", n) == n), timeout)

    # --- the steps -------------------------------------------------------------------
    async def run(self):
        import aiohttp
        from roundtrip import Controller

        st = await self.wait("the API answers", self.status, 900, every=5)
        self.expect("connect" in (st.get("features") or []), "feature", f"features {st.get('features')}")
        info = await self.connect_info()
        self.expect(info.get("enabled") is False and info.get("registered") is False, "off by default, not registered", json.dumps({k: info.get(k) for k in ("enabled", "registered", "state")}))
        await asyncio.sleep(10)
        self.expect(self.srv.registered == 0, "off: nothing sent to the server", f"{self.srv.registered} registrations")
        heap_off = st.get("heap") or {}
        code, _ = await self.http("POST", "/api/connect/pair")
        self.expect(code == 409, "red: POST /api/connect/pair while off: 409, no window", f"{code}")

        # Switched on over the LAN: at once (the hold is for boots).
        code, info = await self.http("PUT", "/api/connect", {"enabled": True})
        self.expect(code == 200 and info.get("enabled") is True, "PUT /api/connect on", f"{code} {info and info.get('state')}")
        code, _ = await self.http("PUT", "/api/connect", {"enabled": "yes"})
        self.expect(code == 400, "PUT /api/connect with a bad body: 400", f"{code}")
        sess = await self.open_session("registered and open (the clock floor first: 60 emulated s)")
        rec = self.rec()
        dev = next(iter(self.srv.panels))
        self.expect(self.srv.registered == 1 and odc.dev_tag_ok(dev, self.srv.id_key), "registered once, a tagged id", odc.dev_text(dev))
        key = test_key()
        tk = odc.key_id(bytes(key.verify_key))
        self.expect(tk in rec.keys and rec.keys[tk][1] == odc.FLAG_CAN_ADD, "keys after hello: the image's test key, can_add", f"{[k.hex() for k in rec.keys]}")
        hello_fw = rec.fw
        self.expect(hello_fw and rec.name, "hello's fw and info's name", f"fw {hello_fw!r}, name {rec.name!r}")
        info = await self.connect_info()
        self.expect(info.get("registered") is True and info.get("state") == "open" and "secret" not in json.dumps(info), "GET /api/connect: open, registered, no secret",
                    json.dumps({k: info.get(k) for k in ("state", "registered", "controllers")}))
        st = await self.status()
        c = st.get("connect") or {}
        self.expect(c.get("state") == "open" and c.get("opened", 0) >= 1, "/api/status connect", json.dumps(c))
        self.report["heap"] = {"off": heap_off, "open": st.get("heap")}

        async with aiohttp.ClientSession() as http:
            a = Controller(self.ctl_base, dev, "emulator")
            self._a = a
            a.sk, a.pub, a.k = key, bytes(key.verify_key), tk
            at = await a.attach(http)
            self.expect(at and at.get("online") is True and a.sess and bytes.fromhex(sess) == a.sess, "a controller attaches: online, the panel's sess", json.dumps(at))
            stat = await a.until("status", timeout=120)
            self.expect(stat and "now_playing" in stat and stat.get("id") is not None and "heap" not in stat, "watched: status comes", json.dumps(stat)[:300])
            self.report["status_bytes"] = len(json.dumps(stat))

            async def cmd(c, a_=None, ctl=None, timeout=120, rate_unnumbered=False):
                # `rate_unnumbered`: the panel's own command rate, met before
                # the signature is checked, is acked with no `n`: taken as
                # this command's answer (so it is not left in the inbox for
                # a later wait to take).
                ctl = ctl or a
                if c == "play":
                    self._play_mark = self.emu.mark()
                f = ctl.frame(c, a_)
                await ctl.send(f)
                n = odc.loads(f[odc.COMMAND_HEAD:])["n"]
                return await ctl.until("ack", lambda m: m.get("n") == n or (rate_unnumbered and "n" not in m and m.get("err") == "rate"), timeout=timeout)

            self._cmd = cmd

            if os.environ.get("EMU_CONNECT_ONLY") == "dns":
                # A quicker lane for the lookup alone (not the gate's).
                await self.dns_lookups()
                return

            if os.environ.get("EMU_CONNECT_ONLY") == "sends":
                # A quicker lane for the sends alone (not the gate's).
                b = Controller(self.ctl_base, dev, "second")
                r = await cmd("add-controller", {"pub": b.pub.hex(), "label": "second"})
                await asyncio.sleep(1.5)
                await b.attach(http)
                await self.sends(http, dev, a, b, key)
                return

            # --- blue: the command set -------------------------------------------
            p0 = (await self.status()).get("paused")
            r = await cmd("pause")
            self.expect(r and r.get("ok") and (r.get("r") or {}).get("paused") is (not p0), "pause: ack with paused", json.dumps(r))
            self.expect((await self.status()).get("paused") is (not p0), "pause: the player paused", "")
            r = await cmd("pause")
            self.expect(r and r.get("ok") and (await self.status()).get("paused") is p0, "pause again: resumed", json.dumps(r))
            o0 = ((await self.status()).get("now_playing") or {}).get("ordinal")
            r = await cmd("next")
            self.expect(r and r.get("ok"), "next: ack ok", json.dumps(r))
            await self.wait("next took effect", lambda: self._moved(o0), 120)
            self.ok("next: the player moved on")
            r = await cmd("prev")
            self.expect(r and (r.get("ok") or r.get("err") in ("bad-arg", "busy")), "prev: answered", json.dumps(r))
            r = await cmd("brightness", {"v": 40})
            cfg = (await self.http("GET", "/api/config"))[1] or {}
            self.expect(r and r.get("ok") and cfg.get("brightness") == 40, "brightness 40: ack ok, /api/config says 40", f"{r} {cfg.get('brightness')}")
            mx = cfg.get("max_brightness", 255)
            r = await cmd("brightness", {"v": mx + 1})
            self.expect(r and r.get("err") == "bad-arg" and ((await self.http("GET", "/api/config"))[1] or {}).get("brightness") == 40,
                        "red: brightness over the ceiling: bad-arg, unchanged", json.dumps(r))
            # Config commands: one a second (a drag's extras are refused).
            await asyncio.sleep(1.5)
            f1, f2 = a.frame("brightness", {"v": 42}), a.frame("brightness", {"v": 43})
            await a.ws.send_bytes(f1)
            await a.ws.send_bytes(f2)
            r1, r2 = await a.ack(f1), await a.ack(f2)
            self.expect(r1 and r1.get("ok") and r2 and r2.get("err") == "rate", "red: two config commands within the second: the second is rate", f"{r1} {r2}")
            # A LAN change racing a remote one: both stay (the remote one
            # carries only its field, never a copy of all the settings).
            await asyncio.sleep(1.5)
            cfg = (await self.http("GET", "/api/config"))[1] or {}
            dwell = (cfg.get("dwell_max") or 10) + 1
            f = a.frame("brightness", {"v": 60})
            await a.ws.send_bytes(f)
            code, _ = await self.http("PUT", "/api/config", {"dwell_max": dwell})
            r = await a.ack(f)
            await asyncio.sleep(7)  # past the remote save's 5 s
            cfg = (await self.http("GET", "/api/config"))[1] or {}
            self.expect(code == 200 and r and r.get("ok") and cfg.get("brightness") == 60 and cfg.get("dwell_max") == dwell,
                        "a LAN config change racing a remote brightness: both kept", f"PUT {code}, ack {r}, brightness {cfg.get('brightness')}, dwell_max {cfg.get('dwell_max')} (want {dwell})")
            # Both orders of a remote brightness and a LAN one, made certain
            # by the test hooks: whichever the player applied last is what
            # the shared copy (GET /api/config, the card's copy) keeps.
            # (a) The remote one applied first, its answer held
            # (remote_delay) while the LAN's is applied and committed: the
            # remote answer's late end must not put its value back.
            await asyncio.sleep(1.2)
            await self.http("POST", "/api/test/clock?remote_delay=3000")
            mark = self.emu.mark()
            f = a.frame("brightness", {"v": 50})
            await a.ws.send_bytes(f)
            held = await self.seen(re.compile(r"clock-test: this remote setting's answer waits"), mark)
            code, _ = await self.http("PUT", "/api/config", {"brightness": 52})
            r = await a.ack(f)
            await asyncio.sleep(0.5)
            cfg = (await self.http("GET", "/api/config"))[1] or {}
            self.expect(bool(held) and code == 200 and r and r.get("ok") and cfg.get("brightness") == 52,
                        "a remote brightness, then a LAN one while the remote's answer is held: the LAN's (applied last) kept",
                        f"held {bool(held)}, PUT {code}, ack {r}, brightness {cfg.get('brightness')} (want 52)")
            # (b) The LAN one applied first, its commit held (commit_delay)
            # while the remote one is applied: the LAN commit must not put
            # its older value over the one in force, and says the one in force.
            await asyncio.sleep(1.2)
            await self.http("POST", "/api/test/clock?commit_delay=3000")
            mark = self.emu.mark()
            put = asyncio.create_task(self.http("PUT", "/api/config", {"brightness": 54}))
            held = await self.seen(re.compile(r"clock-test: this settings change waits"), mark)
            r = await cmd("brightness", {"v": 56})
            code, body = await put
            await asyncio.sleep(0.5)
            cfg = (await self.http("GET", "/api/config"))[1] or {}
            logged = self.emu.find(re.compile(r"config applied: brightness=(\d+)"), mark)
            self.expect(bool(held) and code == 200 and r and r.get("ok") and cfg.get("brightness") == 56 and (body or {}).get("brightness") == 56
                        and logged and logged[-1][1].group(1) == "56",
                        "a LAN brightness, then a remote one before the LAN's commit: the remote's (applied last) kept, the LAN answer and log say it",
                        f"held {bool(held)}, PUT {code} {(body or {}).get('brightness')}, ack {r}, brightness {cfg.get('brightness')} (want 56), logged {[m.group(1) for _, m in logged]}")
            path = ((await self.status()).get("now_playing") or {}).get("next") or ((await self.status()).get("now_playing") or {}).get("path")
            if path and path.startswith("/gifs/"):
                r = await cmd("play", {"path": path})
                self.expect(r and r.get("ok"), f"play {path}: ack ok", json.dumps(r))
                await self.wait("the play took effect", lambda: self._playing(path), 120)
                self.ok("play: on screen")
            r = await cmd("play", {"path": "@formula:starfield"})
            self.expect(r and r.get("ok"), "play a bundled Formula: ack ok", json.dumps(r))
            await self.wait("the Formula on screen", lambda: self._playing("@formula:starfield"), 120, every=0.5)
            self.ok("play a Formula: on screen")
            r = await cmd("play", {"path": "/gifs/no such folder/none.gif"})
            self.expect(r and r.get("err") == "bad-arg", "play a GIF that is not there: bad-arg", json.dumps(r))
            r = await cmd("playlists")
            self.expect(r and r.get("ok") and isinstance((r.get("r") or {}).get("sets"), list), "playlists: a bounded list", json.dumps(r)[:300])
            await self.card_formulas(cmd)
            if self.no_adds:
                await self.no_adds_here(cmd)
            else:
                await self.remote_add(cmd)
            await asyncio.sleep(1.2)
            r = await cmd("playlist", {"set": ""})
            self.expect(r and r.get("ok"), "playlist \"\" (the main list): ok", json.dumps(r))
            await asyncio.sleep(1.2)
            r = await cmd("playlist", {"set": "no-such-set"})
            if r and r.get("r", {}).get("pending"):
                await asyncio.sleep(5)
            self.expect(r and (r.get("err") == "bad-arg" or (r.get("r") or {}).get("pending")), "playlist that is not there: refused", json.dumps(r))
            await asyncio.sleep(3)
            cfg = (await self.http("GET", "/api/config"))[1] or {}
            self.expect(cfg.get("set") in ("", None), "...and the playlist unchanged", f"set {cfg.get('set')!r}")
            # A real playlist on the card, racing a LAN field: both stay,
            # and the player is on it.
            sets = ((await cmd("playlists")) or {}).get("r", {}).get("sets") or []
            self.expect(bool(sets), "the card has a playlist to switch to", f"{sets}")
            await asyncio.sleep(1.2)
            dwell = (((await self.http("GET", "/api/config"))[1] or {}).get("dwell_max") or 10) + 1
            f = a.frame("playlist", {"set": sets[0]})
            await a.ws.send_bytes(f)
            code, _ = await self.http("PUT", "/api/config", {"dwell_max": dwell})
            r = await a.ack(f)
            await self.wait("on the playlist", lambda: self._manifest(sets[0]), 300)
            cfg = (await self.http("GET", "/api/config"))[1] or {}
            self.expect(code == 200 and r and (r.get("ok")) and cfg.get("set") == sets[0] and cfg.get("dwell_max") == dwell,
                        "a remote playlist racing a LAN field: both kept, the player on it", f"ack {r}, set {cfg.get('set')!r}, dwell_max {cfg.get('dwell_max')} (want {dwell})")
            await asyncio.sleep(1.2)
            r = await cmd("playlist", {"set": ""})
            await self.wait("back on the main list", lambda: self._manifest("filelist"), 300)
            self.ok("back to the main list", json.dumps(r))
            # The same race, made certain: the LAN change copied while the
            # remote playlist is between the shared copy and the player
            # (`remote_delay`). The LAN request did not name the playlist:
            # the player keeps the remote one, and the request's own log
            # line says the playlist in force.
            await asyncio.sleep(1.5)
            dwell2 = dwell + 1
            await self.http("POST", "/api/test/clock?remote_delay=3000")
            mark = self.emu.mark()
            f = a.frame("playlist", {"set": sets[0]})
            await a.ws.send_bytes(f)
            held = await self.seen(re.compile(r"clock-test: this remote setting's answer waits"), mark)
            code, _ = await self.http("PUT", "/api/config", {"dwell_max": dwell2})
            n_f = odc.loads(f[odc.COMMAND_HEAD:])["n"]
            r = await a.until("ack", lambda m: m.get("n") == n_f, timeout=60)
            await self.wait("on the playlist (the remote one, after the LAN change)", lambda: self._manifest(sets[0]), 300)
            cfg = (await self.http("GET", "/api/config"))[1] or {}
            logged = self.emu.find(re.compile(r"config applied: .* set='([^']*)'"), mark)
            self.expect(bool(held) and code == 200 and r and r.get("ok") and cfg.get("set") == sets[0] and cfg.get("dwell_max") == dwell2 and logged and logged[-1][1].group(1) == sets[0],
                        "a LAN change copied while a remote playlist is under way: both kept, the LAN request's log says the playlist in force",
                        f"held {bool(held)}, PUT {code}, ack {r}, set {cfg.get('set')!r}, dwell_max {cfg.get('dwell_max')} (want {dwell2}), logged {[m.group(1) for _, m in logged]}")
            await asyncio.sleep(1.2)
            r = await cmd("playlist", {"set": ""})
            await self.wait("back on the main list again", lambda: self._manifest("filelist"), 300)
            # A remote playlist the player refuses, a LAN change of another
            # field committed while its answer is held: the refused playlist
            # is never in the shared copy (so never in the LAN change's
            # commit, its log line, GET /api/config or the card's copy).
            await asyncio.sleep(1.2)
            dwell3 = dwell2 + 1
            await self.http("POST", "/api/test/clock?remote_delay=3000")
            mark = self.emu.mark()
            f = a.frame("playlist", {"set": "lane-refused-set"})
            await a.ws.send_bytes(f)
            held = await self.seen(re.compile(r"clock-test: this remote setting's answer waits"), mark)
            code, _ = await self.http("PUT", "/api/config", {"dwell_max": dwell3})
            r = await a.ack(f)
            await asyncio.sleep(0.5)
            cfg = (await self.http("GET", "/api/config"))[1] or {}
            logged = self.emu.find(re.compile(r"config applied: .* set='([^']*)'"), mark)
            self.expect(bool(held) and code == 200 and r and (r.get("err") == "bad-arg" or (r.get("r") or {}).get("pending")) and cfg.get("set") in ("", None) and cfg.get("dwell_max") == dwell3
                        and logged and logged[-1][1].group(1) == "",
                        "a refused remote playlist, a LAN change committed while its answer is held: the playlist never in the shared copy or the LAN commit",
                        f"held {bool(held)}, PUT {code}, ack {r}, set {cfg.get('set')!r}, dwell_max {cfg.get('dwell_max')} (want {dwell3}), logged {[m.group(1) for _, m in logged]}")
            # A remote playlist left waiting past its answer window (the main
            # task held): the controller is told busy and the playlist is
            # not applied at all, later or ever.
            await asyncio.sleep(1.2)
            mark = self.emu.mark()
            await self.http("POST", "/api/test/clock?main_hold=2500")
            f = a.frame("playlist", {"set": sets[0]})
            await a.ws.send_bytes(f)
            r = await a.ack(f)
            held = await self.seen(re.compile(r"clock-test: the main task holds its commands"), mark)
            await asyncio.sleep(5)
            cfg = (await self.http("GET", "/api/config"))[1] or {}
            self.expect(bool(held) and r and r.get("err") == "busy" and cfg.get("set") in ("", None) and not await self._manifest(sets[0]),
                        "a remote playlist withdrawn past its answer window: busy, and never applied",
                        f"held {bool(held)}, ack {r}, set {cfg.get('set')!r}")
            await asyncio.sleep(1.2)
            r = await cmd("controllers")
            ctls = (r or {}).get("r") or []
            self.expect(r and r.get("ok") and any(x.get("k") == tk.hex() and x.get("last_s") is not None for x in ctls), "controllers: the list with last use", json.dumps(r)[:300])
            mark = len(self.srv.said)
            r = await cmd("name", {"name": "Den ​ panel"})
            info_msg = await self.panel_says("info after a rename", "info", mark)
            self.expect(r and r.get("ok") and info_msg.get("name", "").startswith("Den") and "\u200b" not in info_msg.get("name", ""), "name: stored, cleaned (no zero width), info sent", json.dumps(info_msg))
            self.expect((await self.connect_info()).get("name", "").startswith("Den"), "GET /api/connect: the name", "")

            # One-level keys: A adds B (no can_add); B cannot add.
            b = Controller(self.ctl_base, dev, "second")
            mark = len(self.srv.said)
            r = await cmd("add-controller", {"pub": b.pub.hex(), "label": "second"})
            self.expect(r and r.get("ok") and (r.get("r") or {}).get("k") == b.k.hex(), "add-controller: ok", json.dumps(r))
            await self.panel_says("keys after the add", "keys", mark)
            await asyncio.sleep(0.5)
            self.expect(b.k in rec.keys and rec.keys[b.k][1] == 0, "the server has B, without can_add", "")
            at = await b.attach(http)
            self.expect(at and at.get("online"), "B attaches", "")
            r = await cmd("pause", ctl=b)
            self.expect(r and r.get("ok"), "B commands: pause ok", json.dumps(r))
            await cmd("pause", ctl=b)
            cc = Controller(self.ctl_base, dev, "third")
            r = await cmd("add-controller", {"pub": cc.pub.hex(), "label": "third"}, ctl=b)
            self.expect(r and r.get("err") == "not-allowed" and cc.k not in rec.keys, "red: a one-level key adding another: not-allowed", json.dumps(r))
            su = ((await self.status()).get("connect") or {}).get("stack_unused")
            self.expect(isinstance(su, int) and su >= 1024, "the network worker's stack after the command set (card present): >= 1 KB left", f"{su} B")
            self.report["stack_unused"] = su

            # --- A controller sending commands continuously: the display holds -------
            # The worker turns fast (20 ms) only after accepted commands and
            # runs only Connect's read then (its other chores keep their
            # second): a minute of commands (3 a second) against a minute of
            # none, the display's frame-deadline misses and its late wakes.
            async def display_now():
                st = await self.status()
                d = st.get("display") or {}
                return st.get("deadline_misses") or 0, d.get("wake_late") or 0, d.get("wake_max_us") or 0
            m0, l0, _ = await display_now()
            await asyncio.sleep(60)
            m1, l1, w1 = await display_now()
            sent = 0
            t0 = time.time()
            while time.time() - t0 < 60:
                r = await cmd("controllers", timeout=10, rate_unnumbered=True)
                sent += bool(r and r.get("ok"))
                await asyncio.sleep(0.33)
            m2, l2, w2 = await display_now()
            calm = {"misses": m1 - m0, "late_wakes": l1 - l0}
            busy = {"misses": m2 - m1, "late_wakes": l2 - l1, "commands_ok": sent}
            self.report["display_under_commands"] = {"calm_60s": calm, "commands_60s": busy, "wake_max_us": w2}
            self.expect(sent >= 60 and busy["misses"] <= calm["misses"] + 1 and busy["late_wakes"] <= calm["late_wakes"] + 2,
                        "a minute of a controller's commands (3 a second): the display's misses and late wakes as in a calm minute", json.dumps(self.report["display_under_commands"]))

            # --- red: frames straight onto the panel's socket ------------------------
            mark_line = self.emu.mark()
            pz = (await self.status()).get("paused")
            stranger = nacl.signing.SigningKey(os.urandom(32))
            sk_ = odc.key_id(bytes(stranger.verify_key))
            last = a.frame("pause")
            await a.send(last)
            await a.ack(last)
            # (Past the status's own cache, so the pause is in what it says.)
            await asyncio.sleep(1.5)
            pz = (await self.status()).get("paused")
            mark_line = self.emu.mark()
            cases = [
                ("replayed", last, a.k, "replay"),
                ("stale session", odc.sign_command(key, odc.command_body(dev, os.urandom(12), 10**9, "pause")), a.k, "stale-session"),
                ("another panel's", odc.sign_command(key, odc.command_body(os.urandom(16), a.sess, 10**9 + 1, "pause")), a.k, "stale-session"),
                ("tampered", last[:-5] + bytes([last[-5] ^ 1]) + last[-4:], a.k, "bad-sig"),
                ("signed by a stranger", odc.sign_command(stranger, odc.command_body(dev, a.sess, 1, "pause")), sk_, "unknown-key"),
                ("a stranger's key id, A's signature", bytes([1]) + sk_ + last[9:], sk_, "unknown-key"),
                ("over-long body", odc.sign_command(key, odc.command_body(dev, a.sess, 10**9 + 2, "pause", {"x": "y" * 700})), a.k, "too-big"),
                ("unsigned (zero signature)", bytes([1]) + a.k + bytes(64) + odc.command_body(dev, a.sess, 10**9 + 3, "pause"), a.k, "bad-sig"),
            ]
            n = 10**9 + 10
            for c in ("update", "firmware", "delete", "wifi", "reboot", "restart", "config", "upload", "forget", "PAUSE", "SEND"):
                n += 1
                cases.append((f"not on the allow-list: {c}", odc.sign_command(key, odc.command_body(dev, a.sess, n, c)), a.k, "not-allowed"))
            for bad in ("/gifs/../wifi.txt", "/cache/a/xx/b.gif", "@formula:~sent", "@formula?psb=AAAA", "/filelist.txt", "/gifs/.hidden/x.gif", "@card:boot"):
                n += 1
                cases.append((f"bad path {bad}", odc.sign_command(key, odc.command_body(dev, a.sess, n, "play", {"path": bad})), a.k, "bad-arg"))
            for name, frame, k, want in cases:
                got = await self.injected_ack(f"an answer to the {name} frame", frame, k)
                self.expect(got.get("err") == want, f"red: {name}: {want}", json.dumps(got))
                await asyncio.sleep(1.0)  # under the panel's own rates (4 a second a key), in emulated time too
            for name, frame in (("a chunk with no transfer", bytes([2]) + (1).to_bytes(4, "big") + bytes(4) + b"x" * 10),
                                ("an unknown frame type", bytes([7]) + b"x" * 80), ("a short command frame", bytes([1]) + b"x" * 20)):
                start = len(self.srv.said)
                await self.inject(frame)
                await asyncio.sleep(5)
                self.expect(not self.said("ack", start), f"red: {name}: dropped, no answer", "")
            # A flood: 40 at once, the panel's own rate refuses past it.
            start = len(self.srv.said)
            fl = []
            for _ in range(40):
                n += 1
                fl.append(odc.sign_command(key, odc.command_body(dev, a.sess, n, "controllers")))
            for f in fl:
                await self.inject(f)
            await self.wait("the flood answered", lambda: self._said_n("ack", start, 40), 600, every=2)
            acks = self.said("ack", start)
            rate = sum(1 for m in acks if m.get("err") == "rate")
            self.expect(rate >= 20 and all(m.get("ok") or m.get("err") == "rate" for m in acks), "red: a flood of 40: the panel's rate refuses most", f"{rate} rate, {len(acks) - rate} ok")
            st = await self.status()
            self.expect(st.get("paused") is pz, "red: none of the refused frames reached the player (pause unchanged)", f"paused {st.get('paused')}")
            bad_accepts = [m for _, m in self.emu.find(ACCEPTED, mark_line) if m[2] == "ok"]
            self.expect(len(bad_accepts) <= 8 + 4, "red: only the flood's rate-allowed 'controllers' were carried out", f"{len(bad_accepts)} accepted lines")
            self.report["refusals"] = sorted({m[1] for _, m in self.emu.find(REFUSED, mark_line)})

            # --- GIF sends ---------------------------------------------------------
            await asyncio.sleep(3)
            await self.sends(http, dev, a, b, key)

            # --- the LAN routes: a controller removed ---------------------------
            await asyncio.sleep(2)
            mark = len(self.srv.said)
            code, info = await self.http("DELETE", f"/api/connect/controllers/{b.k.hex()}")
            self.expect(code == 200 and not any(x.get("k") == b.k.hex() for x in info.get("controllers", [])), "DELETE /api/connect/controllers/<B>", f"{code}")
            await self.panel_says("keys after the LAN removal", "keys", mark)
            closed = await b.closed(timeout=30)
            # (The mock closes it 4403; a client that was not reading may
            # see the end as 1006. What matters: the server dropped B.)
            self.expect(closed is not None and b.k not in self.rec().ctls.values(), "the server closed B's socket", f"close code {closed}")
            got = await self.injected_ack("B's frame after its removal", odc.sign_command(b.sk, odc.command_body(dev, a.sess, 99, "pause")), b.k)
            self.expect(got.get("err") == "unknown-key", "red: a removed key: unknown-key", json.dumps(got))
            code, _ = await self.http("DELETE", f"/api/connect/controllers/{b.k.hex()}")
            self.expect(code == 404, "DELETE an unknown controller: 404", f"{code}")

            # --- reconnects and the server's closes ----------------------------
            # Config buckets over time: 14 controllers, each added, sending a
            # brightness and removed (with A, 15 buckets; the core's own
            # counters cap a session at 16 keys, B is one); after the
            # reconnect below two more keys' config commands are still ok
            # (17 in all: buckets pruned with their keys, cleared per session).
            async def churn(label):
                c_ = Controller(self.ctl_base, dev, label)
                r = await cmd("add-controller", {"pub": c_.pub.hex(), "label": label})
                if not (r and r.get("ok")):
                    raise Fail(f"churn: add {label}: {r}")
                await asyncio.sleep(1.2)
                sess_now = bytes.fromhex(self.rec().sess)
                got = await self.injected_ack(f"{label}'s brightness", odc.sign_command(c_.sk, odc.command_body(dev, sess_now, 1, "brightness", {"v": 30})), c_.k)
                code, _ = await self.http("DELETE", f"/api/connect/controllers/{c_.k.hex()}")
                return got, code
            # (A's counter past the red cases' injected ones, this session.)
            a.n = max(a.n, 10**12 + 100)
            outs = []
            for i in range(14):
                got, code = await churn(f"churn{i}")
                outs.append((got.get("ok") or got.get("err"), code))
            self.expect(all(o == (True, 200) for o in outs), "14 controllers added, a config command each, removed", f"{outs}")
            old = a.sess
            await self.panel_ws().close(code=1001, message=b"bye")
            new = await self.open_session("back after a server close", before_sess=rec.sess, timeout=900)
            self.expect(new != old.hex(), "reconnected after a server close: a new sess", new)
            await asyncio.sleep(3)
            got = await self.injected_ack("an old session's frame", odc.sign_command(key, odc.command_body(dev, old, 10**12, "pause")), a.k)
            self.expect(got.get("err") == "stale-session", "red: a frame signed for the session before: stale-session", json.dumps(got))
            await a.ws.close()
            await a.attach(http)
            later = [await churn(f"later{i}") for i in range(2)]
            self.expect(all(g.get("ok") is True and c == 200 for g, c in later), "keys 16 and 17's config commands, after a reconnect: ok (buckets pruned, per session)", f"{later}")

            await self.panel_ws().close(code=odc.CLOSE_TOO_NEW, message=b"1")
            s406 = await self.open_session("back after a too-new close (transient: the usual backoff)", before_sess=rec.sess, timeout=900)
            info = await self.connect_info()
            self.expect(info.get("too_old") is False, "4406: transient, no 'update needed'", f"state {info.get('state')}")

            await self.panel_ws().close(code=odc.CLOSE_REFUSED)
            await self.wait("refused", lambda: self._info(lambda i: i.get("refused") is True), 300)
            st = await self.status()
            self.ok("4403: refused, Settings told to set up again", f"state {(st.get('connect') or {}).get('state')!r}")
            code, _ = await self.http("POST", "/api/connect/pair")
            self.expect(code == 409, "red: POST /api/connect/pair while refused: 409, no window", f"{code}")
            await asyncio.sleep(20)
            self.expect(self.panel_ws() is None, "4403: no attempt on the normal schedule", "")
            await self.http("PUT", "/api/connect", {"enabled": True})
            await self.open_session("back at once after a switch-on", before_sess=s406, timeout=600)
            self.ok("a switch-on in Settings: at once, past the refusal's wait")

            # The server gone, then back.
            site = self.srv.tls_site
            await site.stop()
            ws = self.panel_ws()
            if ws is not None:
                await ws.close(code=1001)
            await self.wait("the panel notices the server gone", lambda: self._info(lambda i: i.get("state") != "open"), 600)
            await asyncio.sleep(30)
            st = await self.status()
            self.ok("server off: backing off", f"{(st.get('connect') or {}).get('state')!r}, {(st.get('connect') or {}).get('last_error')!r}")
            await self.srv.start_tls()
            await self.open_session("back once the server is", before_sess=rec.sess, timeout=1200)
            self.ok("server back: reconnected by itself")

            await self.pairing(http, dev, a, tk)

            # The server lost the record. With controllers: a refusal like
            # 403, retried every 15 minutes, nothing erased (the owner may
            # choose Forget).
            d = Controller(self.ctl_base, dev, "kept")
            # A fresh attach: this session's sess (several reconnects ago
            # the controller's copy went stale).
            await a.ws.close()
            await a.attach(http)
            await asyncio.sleep(1)
            r = await cmd("add-controller", {"pub": d.pub.hex(), "label": "kept"})
            self.expect(r and r.get("ok"), "a second controller before the id is lost", json.dumps(r))
            await asyncio.sleep(2)
            regs = self.srv.registered
            gone = self.srv.panels.pop(dev)
            if gone.panel is not None and not gone.panel.closed:
                await gone.panel.close(code=1001)
            await self.wait("refused after a 404 with controllers", lambda: self._info(lambda i: i.get("refused") is True), 900)
            info = await self.connect_info()
            ks = sorted(x.get("k") for x in info.get("controllers", []))
            await asyncio.sleep(20)
            self.expect(self.srv.registered == regs and ks == sorted([tk.hex(), d.k.hex()]) and not self.srv.panels,
                        "404 with controllers: refused, nothing erased, no new registration", f"controllers {ks}, state {info.get('state')!r}")
            # With none (the legitimate case: a registration that never said
            # hello is deleted): a new id by itself.
            for k in (d.k, tk):
                code, _ = await self.http("DELETE", f"/api/connect/controllers/{k.hex()}")
                self.expect(code == 200, f"DELETE controller {k.hex()[:6]} on the LAN", f"{code}")
            await self.http("PUT", "/api/connect", {"enabled": True})
            await self.wait("registered again after a 404 with no controllers", lambda: self._new_record(), 900)
            new_dev = next(iter(self.srv.panels))
            await self.open_session("open under the new id", timeout=600)
            info = await self.connect_info()
            self.expect(self.srv.registered == regs + 1 and info.get("refused") is False, "404 with no controllers: a new id, open", odc.dev_text(new_dev))
            dev = new_dev

            # Switch off.
            code, info = await self.http("PUT", "/api/connect", {"enabled": False})
            await self.wait("switched off", lambda: self._info(lambda i: i.get("state") == "off" and self.panel_ws() is None), 300)
            self.ok("PUT /api/connect off: closed, off")
            st_off = await self.status()
            await self.http("PUT", "/api/connect", {"enabled": True})
            await self.open_session("on again", before_sess=None, timeout=600)
            await asyncio.sleep(20)
            st_on = await self.status()
            self.report["heap_idle"] = {"off": st_off.get("heap"), "on_idle": st_on.get("heap")}

            # Forget: the old identity says forget; a new one is made. An
            # open window is closed at the server first.
            regs = self.srv.registered
            await asyncio.sleep(1.5)
            mark = len(self.srv.said)
            fsecret, _ = await self.open_window()
            fpid = odc.pair_id(fsecret).hex()
            await self.panel_says("pair-open before the forget", "pair-open", mark, lambda m: m.get("pair_id") == fpid)
            mark = len(self.srv.said)
            code, info = await self.http("POST", "/api/connect/forget")
            self.expect(code == 200, "POST /api/connect/forget", f"{code}")
            await self.panel_says("forget said", "forget", mark)
            said = self.srv.said[mark:]
            ci = next((i for i, m in enumerate(said) if m.get("t") == "pair-close" and m.get("pair_id") == fpid), None)
            fi = next((i for i, m in enumerate(said) if m.get("t") == "forget"), None)
            self.expect(ci is not None and fi is not None and ci < fi, "forget: the open window's pair-close, then forget", f"pair-close at {ci}, forget at {fi}")
            await self.wait("a new identity", lambda: self._dev_changed(dev), 900)
            new_dev = next(iter(self.srv.panels))
            self.expect(dev not in self.srv.panels and self.srv.registered == regs + 1, "forget: the old record deleted, a new id registered", odc.dev_text(new_dev))
            dev = new_dev
            await self.open_session("open under the new identity", timeout=600)

        # A remote brightness, then a planned restart after the 5 s save
        # window: it is kept (NVS and the card's copy, which wins at boot).
        rec = self.rec()
        f = odc.sign_command(key, odc.command_body(dev, bytes.fromhex(rec.sess), 10**13, "brightness", {"v": 77}))
        got = await self.injected_ack("a brightness before the restart", f, tk)
        self.expect(got.get("ok"), "remote brightness 77 before a restart", json.dumps(got))
        # And a remote playlist: its card copy is made from the shared copy
        # itself, so it comes back after the restart.
        pl = await self.injected_ack("playlists before the restart", odc.sign_command(key, odc.command_body(dev, bytes.fromhex(rec.sess), 10**13 + 1, "playlists", {})), tk)
        kept_set = (((pl or {}).get("r") or {}).get("sets") or [None])[0]
        if kept_set:
            await asyncio.sleep(1.2)
            got = await self.injected_ack("a playlist before the restart", odc.sign_command(key, odc.command_body(dev, bytes.fromhex(rec.sess), 10**13 + 2, "playlist", {"set": kept_set})), tk)
            self.expect(got.get("ok"), f"remote playlist {kept_set} before a restart", json.dumps(got))
            await self.wait("on the playlist before the restart", lambda: self._manifest(kept_set), 300)
        await asyncio.sleep(8)
        if not self.no_adds:
            await self.add_before_restart()
        # A planned restart: the identity is in NVS, back by itself after the hold.
        regs = self.srv.registered
        self.emu.resets_allowed += 1
        self._restart_mark = self.emu.mark()
        try:
            await self.http("POST", "/api/reboot")
        except Exception:  # noqa: BLE001
            pass
        await self.wait("back after the restart", lambda: self._uptime_below(300), 900, every=3)
        before = self.rec().sess
        await self.open_session("open by itself after the restart", before_sess=before, timeout=900)
        st = await self.status()
        self.expect(self.srv.registered == regs and dev in self.srv.panels, "after a restart: the same identity, no new registration", f"uptime {st.get('uptime_secs')}")
        self.expect(st.get("uptime_secs", 0) >= 30, "after a restart: not before the hold", f"open at {st.get('uptime_secs')} s")
        cfg = (await self.http("GET", "/api/config"))[1] or {}
        self.expect(cfg.get("brightness") == 77, "a remote brightness survives a restart after the save window", f"brightness {cfg.get('brightness')}")
        self.expect(bool(kept_set) and cfg.get("set") == kept_set, "a remote playlist survives a restart (the card's copy made from the shared copy)", f"set {cfg.get('set')!r} (want {kept_set!r})")
        if kept_set:
            # (Back on the main list for what follows.)
            code, _ = await self.http("PUT", "/api/config", {"set": ""})
            await self.wait("back on the main list after the restart", lambda: self._manifest("filelist"), 300)
        if not self.no_adds:
            await self.added_after_restart()
        st = await self.status()
        self.expect(not self.emu.failure and self.emu.resets <= self.emu.resets_allowed, "no panic, no unplanned restart", f"resets {self.emu.resets}")
        await self.dns_lookups()
        self.expect(not self.emu.failure and self.emu.resets <= self.emu.resets_allowed, "no panic, no unplanned restart after the lookups", f"resets {self.emu.resets}")

    # --- The server's lookup (opendmd_core::connect::dns) ------------------------------
    async def dns_lookups(self):
        """The image looks `connect.test` up (`test_lookup`: port 443, a
        site of the mock server's own there) with a 1 s wait
        (`test_dns_wait_ms`), against the lane's responder. Red, with no
        answers: a given-up lookup is one failure (its late error is not a
        second, the old double count), a lookup still running at the next
        attempt is reported as stuck (never shown as "looking up the
        server" past the wait), DNS failures back off no further than 30
        s. Blue: a late answer is used (no new lookup), and the panel
        opens within the cap once answers come."""
        dns = self.srv.dns
        # 1 s: the first retry (2.5-5 s later) always finds lwIP's ~7 s
        # timeout still running, so the stuck path is met every run.
        wait_s = 1.0
        cap_s = 30.0
        code, _ = await self.http("PUT", "/api/connect", {"test_lookup": True, "test_dns_wait_ms": int(wait_s * 1000)})
        self.expect(code == 200, "dns: the lane's lookup hooks set", f"{code}")
        await self.http("PUT", "/api/connect", {"enabled": False})
        await self.wait("dns: switched off", lambda: self._info(lambda i: i.get("state") == "off" and self.panel_ws() is None), 300)
        dns.mode = "drop"
        mark = self.emu.mark()
        q0 = len(dns.queries)
        await self.http("PUT", "/api/connect", {"enabled": True})
        long_looks: list[str] = []
        states: set[str] = set()

        async def enough():
            st = await self.status()
            c = st.get("connect") or {}
            states.add(c.get("state"))
            if c.get("state") == "looking up the server":
                held = st.get("uptime_secs", 0) - c.get("since_s", 0)
                if held > wait_s + 2:
                    long_looks.append(f"{held} s at uptime {st.get('uptime_secs')}")
            return len(self.emu.find(DNS_WARN, mark)) >= 8
        await self.wait("dns: eight lookup failures with no answers", enough, 1500, every=1.0)
        warns = [(int(m.group(1)), m.group(2)) for _, m in self.emu.find(DNS_WARN, mark)]
        gave_up = [w for w in warns if "no answer within" in w[1]]
        stuck = [w for w in warns if "is stuck" in w[1]]
        other = [w for w in warns if w not in gave_up and w not in stuck]
        self.report["dns_drop"] = {"warnings": warns, "queries": len(dns.queries) - q0, "states": sorted(s for s in states if s)}
        self.expect(len(dns.queries) > q0 and gave_up, "dns: the panel asked the lane's responder, and gave up after the wait",
                    f"{len(dns.queries) - q0} queries, {len(gave_up)} given up")
        self.expect(not other, "dns: red: a given-up lookup's late error is not a second failure", f"{other[:3]}")
        self.expect(stuck and not long_looks, "dns: red: a lookup still running at the next attempt is reported as stuck, never shown as looking up past the wait",
                    f"{len(stuck)} stuck; looking up held {long_looks[:3]}")
        gaps = [(b[0] - a[0]) / 1000 for a, b in zip(warns, warns[1:])]
        self.expect(max(gaps) <= cap_s + wait_s + 2, "dns: red: DNS failures back off no further than 30 s",
                    f"gaps {[round(g, 1) for g in gaps]} emulated s")

        # Blue: only the 4th copy of a query answered (~4 emulated s, after
        # the 1 s wait gave up): that late address is used, no new lookup.
        dns.mode = "nth:4"
        before = (self.rec().sess if self.rec() else None)
        t_up = (await self.status()).get("uptime_secs", 0)
        await self.open_session("dns: open from a late answer", before_sess=before, timeout=900)
        up = (await self.status()).get("uptime_secs", 0)
        last_answer = dns.answered[-1] if dns.answered else None
        newer = [q for q in dns.queries if last_answer and q[0] > last_answer[0] and q[1] != last_answer[1]]
        # Only a 4th copy is answered (lwIP sends it 3 s or more after
        # the first): always after the 1 s wait gave that lookup up.
        self.expect(last_answer is not None and dns.copies.get(last_answer[1]) >= 4 and not newer, "dns: a late answer (after the wait gave up) is used: open with no new lookup",
                    f"answered txid {last_answer[1] if last_answer else None}, {len(newer)} queries after it")
        # A late answer is one failure first: two capped waits at most.
        self.expect(up - t_up <= 2 * (cap_s + wait_s) + 15, "dns: open within two capped waits once (late) answers come", f"{up - t_up} emulated s")
        self.report["dns_late"] = {"open_after_s": up - t_up, "queries": len(dns.queries) - q0}

        # Back to the image's own address.
        dns.mode = "answer"
        code, _ = await self.http("PUT", "/api/connect", {"test_lookup": False, "test_dns_wait_ms": 0})
        self.expect(code == 200, "dns: the lookup hooks cleared", f"{code}")

    # --- GIF sends -------------------------------------------------------------------
    def _get_bytes(self, path, timeout=60.0):
        for k in range(10):
            try:
                with urllib.request.urlopen(self.base + urllib.parse.quote(path), timeout=timeout) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                if e.code == 503 and k < 9:
                    time.sleep(2)
                    continue
                return e.code, b""
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                self.emu.check()
                time.sleep(2)
        return None, b""

    async def get_bytes(self, path):
        return await asyncio.to_thread(self._get_bytes, path)

    async def sent_listing(self):
        code, body = await self.http("GET", "/api/files?dir=" + urllib.parse.quote("/gifs/Sent") + "&sizes=1")
        return {e["name"]: e.get("size") for e in (body or {}).get("entries", [])} if code == 200 else {}

    def slow_upload(self, path, total, started: threading.Event, release: threading.Event, result: dict):
        """A LAN upload that trickles its body until `release` (five bytes a
        second, inside the upload's 5 s idle limit)."""
        import socket
        try:
            s = socket.create_connection(("127.0.0.1", PORT), timeout=60)
            s.sendall(f"PUT {path} HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nContent-Length: {total}\r\nContent-Type: application/octet-stream\r\n\r\n".encode() + b"GIF89a")
            sent = 6
            started.set()
            while not release.is_set() and sent < total - 1:
                time.sleep(0.2)
                s.sendall(b"\0")
                sent += 1
            s.sendall(b"\0" * (total - sent))
            result["answer"] = s.recv(4096).decode(errors="replace").split("\r\n", 1)[0]
            s.close()
        except Exception as e:  # noqa: BLE001
            result["answer"] = f"error {e}"
            started.set()

    async def sends(self, http, dev, a, b, key):
        from roundtrip import send_args, stream
        import random as _random
        from PIL import Image

        rec = self.rec()
        # (A's counter past the red cases' injected frames, this session.)
        a.n = max(a.n, 10**11 + 1000)
        b.n = max(b.n, 10**11 + 1000)
        # (Acks for the red cases' injected frames, some with no `n`, are
        # still in the controllers' inboxes: none of them is a send's.)
        a.inbox, b.inbox = [], []
        caps = self.srv.caps
        self.expect(caps.get("send") is True and caps.get("win") == 2, "hello's caps: sends on, a window of 2 chunks (the classic)", json.dumps(caps))
        root = EMU_DIR / "card" / "root"
        gif = (root / "gifs" / "Arcade" / "ARCADE_Noise_01.gif").read_bytes()
        copy = next((root / "cache" / "Arcade").glob("*/ARCADE_Noise_01.gif")).read_bytes()

        def bucket(name: str) -> str:
            h = 0x811C9DC5
            for c in name.encode():
                h = ((h ^ c) * 0x01000193) & 0xFFFFFFFF
            return f"{h & 0xFF:02x}"

        async def cmd_n(ctl, c, args=None, timeout=120):
            # Matched by `n` exactly: acks with no `n` (the red cases') are
            # someone else's.
            f = ctl.frame(c, args)
            await ctl.send(f)
            return await ctl.until("ack", lambda m: m.get("n") == odc.loads(f[odc.COMMAND_HEAD:])["n"], timeout=timeout)

        async def send(ctl, args, timeout=120):
            f = ctl.frame("send", args)
            await ctl.send(f)
            return await ctl.until("ack", lambda m: m.get("n") == odc.loads(f[odc.COMMAND_HEAD:])["n"], timeout=timeout)

        async def no_part():
            ls = await self.sent_listing()
            return not any(n.endswith(".part") for n in ls) and ls
        tid = 7000

        # Blue: a whole send, GIF and copy, played once; the heap and the
        # worker's stack read while it runs.
        tid += 1
        heap_lows: list[int] = []

        async def watch_heap(stop):
            while not stop.is_set():
                h = (await self.status()).get("heap") or {}
                if isinstance(h.get("free"), int):
                    heap_lows.append(h["free"])
                await asyncio.sleep(1)
        stop = asyncio.Event()
        watcher = asyncio.create_task(watch_heap(stop))
        if (await self.status()).get("paused"):
            # (The red cases left the player paused: a play waits for it.)
            await cmd_n(a, "pause")
            await asyncio.sleep(1.5)
        st0 = await self.status()
        mark_send = self.emu.mark()
        r = await send(a, send_args(tid, "lane-sent.gif", gif, copy, play=True))
        self.expect(r and r.get("ok") and (r.get("r") or {}).get("offset") == 0, "send: accepted from offset 0", json.dumps(r))
        t0 = time.time()
        credits, end, _ = await stream(a, tid, gif + copy, timeout=120)
        wall = time.time() - t0
        st_send = await self.status()
        stop.set()
        await watcher
        self.expect(end and end.get("done") is True and end.get("name") == "lane-sent.gif" and end.get("upto") == len(gif) + len(copy), "send: the last credit says done, with the saved name, upto the total", json.dumps(end))
        bad_credit = [c for c in self.srv.credits if c[1] > c[2] + c[3] * odc.MAX_CHUNK]
        self.expect(not bad_credit and not self.srv.refused.get("credit-beyond-win") and all(c.get("k") == a.k.hex() for c in credits),
                    "send: every credit within caps.win of the bytes sent, for its key", f"{len(credits)} credits, {self.srv.forwarded} chunks forwarded")
        code, got = await self.get_bytes("/gifs/Sent/lane-sent.gif")
        self.expect(code == 200 and got == gif, "send: the card's /gifs/Sent/lane-sent.gif byte for byte", f"{code}, {len(got)} of {len(gif)} B")
        code, got = await self.get_bytes(f"/cache/Sent/{bucket('lane-sent.gif')}/lane-sent.gif")
        self.expect(code == 200 and got == copy, "send: its prepared copy in /cache/Sent/ byte for byte", f"{code}, {len(got)} of {len(copy)} B")
        # (Short: it may be over before a status read; the console says.)
        opened = re.compile(r"\[\d+\] (/gifs/\S+\.gif) <- (prepared|original)")

        # A sent GIF with `play` is played by hand: kept on the panel until
        # something else plays (`now_playing.kept_s` 0, as a LAN play;
        # docs/connect-protocol.md 8); a `next` releases it and the
        # playlist goes on.
        sent = "/gifs/Sent/lane-sent.gif"

        def opened_after(mark):
            return [m for _, m in self.emu.find(opened, mark)]

        async def kept():
            np_ = (await self.status()).get("now_playing") or {}
            return np_ if np_.get("path") == sent and np_.get("kept_s") == 0 else None
        np_ = await self.wait("the sent GIF playing, kept (now_playing.kept_s 0)", kept, 120, every=2)
        mine = [m for m in opened_after(mark_send) if m[1] == sent]
        self.expect(mine and mine[0][2] == "prepared", "send: the sent GIF played from its prepared copy, kept (now_playing.kept_s 0)", f"{[m[2] for m in mine]}; {np_}")
        mark_kept = self.emu.mark()
        await asyncio.sleep(15)
        np2 = (await self.status()).get("now_playing") or {}
        others = [m for m in opened_after(mark_kept) if m[1] != sent]
        self.expect(np2.get("path") == sent and np2.get("kept_s") == 0 and not others,
                    "send: ...and kept on the panel (played by hand: nothing else opened 15 s on)", f"{np_} -> {np2}; others {[(m[1]) for m in others[:3]]}")
        mark_next = self.emu.mark()
        r = await cmd_n(a, "next")

        async def went_on():
            hits = opened_after(mark_next)
            np_ = (await self.status()).get("now_playing") or {}
            return bool(hits) and hits[0][1] != sent and np_.get("path") != sent and "kept_s" not in np_
        await self.wait("a next releases it: the playlist goes on", went_on, 120, every=2)
        self.ok("send: a next releases the kept sent GIF and the playlist carries on", json.dumps(r))
        su = (st_send.get("connect") or {}).get("stack_unused")
        self.expect(isinstance(su, int) and su >= 1024, "the network worker's stack after a send (hashing and card writes at the top level): >= 1 KB left", f"{su} B")
        self.report["send"] = {"bytes": len(gif) + len(copy), "wall_s": round(wall, 1), "credits": len(credits), "stack_unused": su,
                               "heap_before": st0.get("heap"), "heap_after": st_send.get("heap"), "heap_free_min_during": min(heap_lows) if heap_lows else None}
        self.expect(await no_part(), "send: no .part left", "")
        # Signed again after it landed (a lost `done`): answered as landed.
        files0 = await self.sent_listing()
        r = await send(a, send_args(tid, "lane-sent.gif", gif, copy, play=True))
        d = await a.until("credit", lambda m: m.get("id") == tid and m.get("done"), timeout=60)
        self.expect(r and (r.get("r") or {}).get("offset") == len(gif) + len(copy) and d and d.get("name") == "lane-sent.gif" and await self.sent_listing() == files0,
                    "a landed send signed again: ack offset = total, its done again, no second file", f"{json.dumps(r)} {json.dumps(d)}")

        # The same name again: the next one, never an overwrite (no copy:
        # any stale copy for that name goes).
        small = (root / "gifs" / "Arcade" / "ARCADE_Galaga_01.gif").read_bytes()
        tid += 1
        mark_quiet = self.emu.mark()
        r = await send(a, send_args(tid, "lane-sent.gif", small))
        _, end, _ = await stream(a, tid, small, timeout=120)
        self.expect(r and r.get("ok") and end and end.get("name") == "lane-sent_2.gif", "send: a taken name gets the next one", json.dumps(end))
        await asyncio.sleep(3)
        np3 = (await self.status()).get("now_playing") or {}
        self.expect(np3.get("path") != "/gifs/Sent/lane-sent_2.gif" and not self.emu.find(re.compile(r"play now: /gifs/Sent/lane-sent_2\.gif"), mark_quiet),
                    "send: a sent GIF without play does not interrupt the playlist", json.dumps(np3)[:200])
        code, got = await self.get_bytes("/gifs/Sent/lane-sent.gif")
        self.expect(code == 200 and got == gif, "...and the first is untouched", f"{len(got)} B")

        # A 200 KB send, the server dropping the panel midway: resumed by
        # the same key; another key's send for it is busy (put straight on
        # the panel's socket, past the server's own routing).
        rng = _random.Random(7)
        frames = [Image.frombytes("P", (128, 32), bytes(rng.randrange(64) for _ in range(128 * 32))) for _ in range(60)]
        pal = [c for i in range(64) for c in (i * 4, 255 - i * 4, (i * 37) % 256)]
        for fr in frames:
            fr.putpalette(pal)
        buf = __import__("io").BytesIO()
        frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=80, loop=0)
        big = buf.getvalue()
        tid += 1
        # With a prepared copy after it (another GIF's: only its head is
        # checked), so a chunk written unhashed would show in /cache/.
        big_all = big + copy
        big_args = send_args(tid, "lane-big.gif", big, copy)
        r = await send(a, big_args)
        self.expect(r and r.get("ok"), f"a {len(big) // 1024} KB send started", json.dumps(r))
        c0 = await a.until("credit", lambda m: m.get("id") == tid, timeout=60)
        # (Dropped inside the copy's bytes: where an unhashed write would land.)
        _, _, at = await stream(a, tid, big_all, upto=c0["upto"], stop=len(big) + 8 * 1024, timeout=300)
        await asyncio.sleep(3)
        sess_now = bytes.fromhex(self.rec().sess)
        got = await self.injected_ack("another key's send of the held transfer", odc.sign_command(b.sk, odc.command_body(dev, sess_now, 10**11, "send", big_args)), b.k)
        self.expect(got.get("err") == "busy", "red: another key's send naming the held transfer: busy (resume is for the key that started it)", json.dumps(got))
        ls = await self.sent_listing()
        part = next((n for n in ls if n.startswith("lane-big.gif.") and n.endswith(".part")), None)
        # (Its size reads 0 in the listing while the panel holds it open.)
        self.expect(part is not None, "the send's .part on the card meanwhile", f"{part}")
        old_sess = rec.sess
        await self.panel_ws().close(code=1001, message=b"bye")
        await self.open_session("back after the server dropped the panel mid-send", before_sess=old_sess, timeout=900)
        await a.until("panel", lambda m: m.get("online") is True, timeout=60)
        a.sess = bytes.fromhex(self.rec().sess)
        # Credits from before the reconnect are stale: a controller uses
        # only those after its resumed send's ack.
        a.inbox = [m for m in a.inbox if not (m.get("t") == "credit" and m.get("id") == tid)]
        # Red: the relay forwards the re-signed send and, in the same batch,
        # a forged chunk at the offset (taken in before the resume rewinds):
        # it must never be written. Put straight on the panel's socket.
        start = len(self.srv.said)
        f = a.frame("send", big_args)
        n_resume = odc.loads(f[odc.COMMAND_HEAD:])["n"]
        ws = self.panel_ws()
        await ws.send_bytes(f)
        await ws.send_bytes(odc.chunk_frame(tid, at, b"\xEE" * 1024))
        r = await self.panel_says("the resumed send's ack", "ack", start, lambda m: m.get("k") == a.k.hex() and m.get("n") == n_resume)
        off = ((r or {}).get("r") or {}).get("offset")
        self.expect(r and r.get("ok") and (r.get("r") or {}).get("resumed") and isinstance(off, int) and 0 < off <= at, f"resume by the same key after the reconnect: from {off} B", json.dumps(r))
        a.inbox = [m for m in a.inbox if m.get("t") != "ack"]
        _, end, _ = await stream(a, tid, big_all, start=off, timeout=180)
        code, got = await self.get_bytes("/gifs/Sent/lane-big.gif")
        self.expect(end and end.get("done") and code == 200 and got == big, "the resumed send landed whole, byte for byte", f"{len(got)} of {len(big)} B")
        code, got = await self.get_bytes(f"/cache/Sent/{bucket('lane-big.gif')}/lane-big.gif")
        self.expect(code == 200 and got == copy, "red: a chunk queued behind the resume never written (the copy byte for byte)", f"{code}, {len(got)} of {len(copy)} B")
        self.expect(not self.srv.refused.get("credit-beyond-win"), "no credit past caps.win, the resume's included", "")

        # Red: bytes that miss the signed hash; the .part goes.
        tid += 1
        r = await send(a, dict(send_args(tid, "lane-bad.gif", small), sha256="00" * 32))
        _, end, _ = await stream(a, tid, small, timeout=120)
        ls = await self.sent_listing()
        self.expect(r and r.get("ok") and end and end.get("err") == "bad-arg" and "lane-bad.gif" not in ls and await no_part(),
                    "red: bytes that miss the signed hash: err bad-arg, nothing landed, the .part gone", json.dumps(end))
        # Red: a chunk outside the credit, put straight on the panel's socket.
        tid += 1
        r = await send(a, send_args(tid, "lane-outside.gif", big))
        c0 = await a.until("credit", lambda m: m.get("id") == tid, timeout=60)
        await self.inject(odc.chunk_frame(tid, c0["upto"], big[c0["upto"]:c0["upto"] + 512]))
        end = await a.until("credit", lambda m: m.get("id") == tid and "err" in m, timeout=60)
        self.expect(end and end.get("err") == "bad-arg" and await no_part(), "red: a chunk outside the credit: abandoned (bad-arg), the .part gone", json.dumps(end))
        # Red: over 512 KB.
        tid += 1
        r = await send(a, send_args(tid, "lane-huge.gif", b"GIF89a") | {"size": 512 * 1024 + 1})
        self.expect(r and r.get("err") == "too-big", "red: a send over 512 KB: too-big", json.dumps(r))
        # No card.
        await self.http("PUT", "/api/connect", {"test_no_card": True})
        tid += 1
        r = await send(a, send_args(tid, "lane-nocard.gif", small))
        await self.http("PUT", "/api/connect", {"test_no_card": False})
        self.expect(r and r.get("err") == "no-card", "no card: no-card", json.dumps(r))
        # A LAN upload under way: busy (the LAN always wins).
        started, release, result = threading.Event(), threading.Event(), {}
        th = threading.Thread(target=self.slow_upload, args=("/api/files/gifs/Sent/lane-lan.gif", 4096, started, release, result), daemon=True)
        th.start()
        await asyncio.to_thread(started.wait, 60)
        await asyncio.sleep(3)
        tid += 1
        r = await send(a, send_args(tid, "lane-during.gif", small))
        release.set()
        await asyncio.to_thread(th.join, 120)
        self.expect(r and r.get("err") == "busy" and "200" in (result.get("answer") or ""), "a LAN upload under way: the send is busy, the upload completes", f"{json.dumps(r)}; upload {result.get('answer')!r}")
        # A cancel: its .part goes.
        await asyncio.sleep(1)
        tid += 1
        r = await send(a, send_args(tid, "lane-cancel.gif", big))
        c0 = await a.until("credit", lambda m: m.get("id") == tid, timeout=60)
        await stream(a, tid, big, upto=c0["upto"], stop=8 * 1024, timeout=120)
        await asyncio.sleep(3)
        had = any(n.startswith("lane-cancel.gif.") for n in await self.sent_listing())
        r = await cmd_n(a, "send-cancel", {"id": tid})
        await asyncio.sleep(2)
        self.expect(had and r and r.get("ok") and await no_part() and "lane-cancel.gif" not in await self.sent_listing(), "send-cancel: ok, its .part gone", json.dumps(r))
        # The deeper paths, each with the worker's stack read after it.
        stacks = {}

        async def stack_now():
            return ((await self.status()).get("connect") or {}).get("stack_unused")
        # A card write that fails: an error line, abandoned (busy), nothing left.
        await self.http("PUT", "/api/connect", {"test_fail_write": True})
        tid += 1
        r = await send(a, send_args(tid, "lane-wfail.gif", small))
        _, end, _ = await stream(a, tid, small, timeout=120)
        await self.http("PUT", "/api/connect", {"test_fail_write": False})
        ls = await self.sent_listing()
        self.expect(end and end.get("err") == "busy" and "lane-wfail.gif" not in ls and await no_part(), "a card write that fails: err busy, nothing left", json.dumps(end))
        stacks["write_failure"] = await stack_now()
        # A play the player refuses (a GIF header over junk): landed, not shown.
        mark_junk = self.emu.mark()
        junk = b"GIF89a\x80\x00\x20\x00\x00\x00\x00" + bytes(range(256)) * 4
        tid += 1
        r = await send(a, send_args(tid, "lane-junk.gif", junk, play=True))
        _, end, _ = await stream(a, tid, junk, timeout=120)
        await asyncio.sleep(5)
        self.expect(end and end.get("done") and self.emu.find(re.compile(r"play now: /gifs/Sent/lane-junk\.gif"), mark_junk), "a sent file the player cannot play: landed, the play refused, nothing else", json.dumps(end))
        stacks["play_refused"] = await stack_now()
        # No /cache at all (removed on the LAN): the copy's folders made anew.
        rounds, done = 0, False
        while not done and rounds < 300:
            code, body = await self.http("DELETE", "/api/files/cache?recursive=1")
            rounds += 1
            done = code == 404 or (code == 200 and (body or {}).get("done") is True)
        code, _ = await self.http("GET", "/api/files?dir=/cache")
        tid += 1
        r = await send(a, send_args(tid, "lane-nocache.gif", gif, copy))
        _, end, _ = await stream(a, tid, gif + copy, timeout=120)
        code2, got = await self.get_bytes(f"/cache/Sent/{bucket('lane-nocache.gif')}/lane-nocache.gif")
        self.expect(done and code == 404 and end and end.get("done") and code2 == 200 and got == copy, "no /cache at all: the copy's folders made anew, the copy byte for byte", f"{rounds} delete rounds, /cache {code}, copy {code2} {len(got)} B")
        stacks["no_cache_dir"] = await stack_now()
        self.report["send_stacks"] = stacks

        # Another key's other transfer while one is held: busy. The same
        # key's next replaces its stalled one. Then the quota: 1 MB
        # announced each, each replacing the last (charged when accepted,
        # none refunded) until it is spent.
        n_ok, last, busy_other = 0, None, None

        async def cancel(t):
            return await cmd_n(a, "send-cancel", {"id": t})
        for _ in range(12):
            tid += 1
            last = await send(a, {"id": tid, "name": "lane-q.gif", "size": 512 * 1024, "sha256": "11" * 32, "copy_size": 512 * 1024, "copy_sha256": "22" * 32})
            if not (last and last.get("ok")):
                break
            n_ok += 1
            if busy_other is None:
                b.sess = bytes.fromhex(self.rec().sess)
                busy_other = await send(b, send_args(tid + 1000, "lane-other.gif", small))
        self.expect(busy_other and busy_other.get("err") == "busy", "red: another key's other transfer while one is held: busy", json.dumps(busy_other))
        await cancel(tid - 1)
        self.expect(last and last.get("err") == "quota" and 1 <= n_ok <= 7, "the panel's 8 MB a day: spent, then quota (charged when accepted, none refunded)", f"{n_ok} accepted, then {json.dumps(last)}")
        await asyncio.sleep(2)
        self.expect(await no_part(), "the quota's held send cancelled: no .part left", "")
        st = await self.status()
        self.expect(not self.emu.failure and st.get("transfer") is False, "after the sends: no panic, no transfer held", f"transfer {st.get('transfer')}")

    # --- pairing ------------------------------------------------------------------
    async def open_window(self, qr=False, key=None):
        """POST /api/connect/pair: (secret, the answer)."""
        code, r = await self.http("POST", "/api/connect/pair" + ("?qr=1" if qr else ""), key=key)
        if code != 200 or not r or not str(r.get("link", "")).startswith("https://opendmd.dev/c#"):
            raise Fail(f"POST /api/connect/pair: {code} {r}")
        return r["link"].split("/c#", 1)[1], r

    async def guest(self, http, secret, ctl, macs=(None,), raw_label=None, timeout=60):
        """A new browser pairing as a guest: find, guest, one `pair` a MAC
        (None: the right one) and its `paired`."""
        pid = odc.pair_id(secret)
        async with http.post(f"{self.ctl_base}/v1/find", data=odc.dumps({"pair_id": pid.hex()})) as r:
            if r.status != 200:
                return {"find": r.status}
            found = odc.parse_dev((await r.json())["dev"])
        ws = await ctl.connect(http)
        await ctl.until("challenge", timeout=30)
        await ws.send_str(odc.dumps({"t": "guest", "pair_id": pid.hex()}))
        ok = await ctl.until("guest-ok", timeout=30)
        if ok is None:
            return {"closed": await ctl.closed()}
        label = ctl.label if raw_label is None else raw_label
        replies = []
        for m in macs:
            m = m or odc.pair_mac(secret, found, ctl.pub, label.encode())
            await ws.send_str(odc.dumps({"t": "pair", "pub": ctl.pub.hex(), "label": label, "mac": m.hex()}))
            replies.append(await ctl.until("paired", timeout=timeout))
        await ws.close()
        return {"dev": found, "replies": replies, "g": ok.get("g")}

    async def inject_pair(self, secret, dev, ctl, g=99):
        """A `pair` with the right MAC put straight onto the panel's socket
        (past the server's window check): the panel's own answer."""
        start = len(self.srv.said)
        await self.panel_ws().send_str(odc.dumps({"t": "pair", "g": g, "pub": ctl.pub.hex(), "label": ctl.label, "mac": odc.pair_mac(secret, dev, ctl.pub, ctl.label.encode()).hex()}))
        return await self.panel_says("the panel's answer to a pair put on its socket", "paired", start, lambda m: m.get("g") == g, timeout=120)

    async def screen_says(self, what, mark, timeout=120):
        async def seen():
            hits = [m.group(1) for _, m in self.emu.find(SCREEN, mark)]
            return what in hits
        await self.wait(f"the panel's screen: {what}", seen, timeout, every=1)

    async def pairing(self, http, dev, a, tk):
        from roundtrip import Controller

        rec = self.rec()
        # Red: with an API key set, the pair route wants it like the rest.
        code, _ = await self.http("PUT", "/api/config", {"api_key": LANE_KEY})
        self.expect(code == 200, "an API key set", f"{code}")
        try:
            code, _ = await self.http("POST", "/api/connect/pair?qr=1")
            self.expect(code == 401 and (await self.http("GET", "/api/connect", key=LANE_KEY))[1].get("pairing") is None,
                        "red: POST /api/connect/pair without the API key: 401, no window", f"{code}")
            secret, r = await self.open_window(key=LANE_KEY)
            self.expect(r.get("expires_s") == PAIR_TTL_S, "POST /api/connect/pair with the API key: a link", f"expires_s {r.get('expires_s')}")
            code, _ = await self.http("DELETE", "/api/connect/pair")
            self.expect(code == 401, "red: DELETE /api/connect/pair without the API key: 401", f"{code}")
            code, _ = await self.http("DELETE", "/api/connect/pair", key=LANE_KEY)
            self.expect(code == 200, "DELETE /api/connect/pair with the key", f"{code}")
        finally:
            await self.http("PUT", "/api/config", {"api_key": ""}, key=LANE_KEY)
        await asyncio.sleep(2)

        # Blue: the LAN link with its QR code on the panel, paired.
        mark, line = len(self.srv.said), self.emu.mark()
        secret, r = await self.open_window(qr=True)
        self.expect(len(secret) == 20 and r.get("qr") is True and r.get("online") is True, "POST /api/connect/pair?qr=1: a link, online", f"{r.get('link', '')[:40]}...")
        pid = odc.pair_id(secret).hex()
        await self.panel_says("pair-open for the window", "pair-open", mark, lambda m: m.get("pair_id") == pid)
        await self.screen_says("pairing QR code", line)
        # Red: commands while the QR code is up never paint over it, and its
        # brightness stays the screen's own.
        async def first_canvas():
            hits = self.emu.find(CANVAS, line)
            return hits[0][1].groups() if hits else None
        crc0, b0, look0 = await self.wait("the QR screen's canvas line", first_canvas, 120, every=1)
        cfg = (await self.http("GET", "/api/config"))[1] or {}
        mx = cfg.get("max_brightness", 255)
        self.expect(int(b0) == min(PAIR_BRIGHTNESS, mx), "the QR code at its fixed mid brightness", f"brightness {b0}")
        st = await self.status()
        path = (st.get("now_playing") or {}).get("next") or "@formula:starfield"
        c_play, _ = await self.http("POST", "/api/play", {"path": path})
        c_bright, _ = await self.http("PUT", "/api/config", {"brightness": min(200, mx), "look": "amber", "glow": "short"})
        await asyncio.sleep(1.5)
        c_play2, _ = await self.http("POST", "/api/play", {"path": "@formula:starfield"})
        await asyncio.sleep(8)
        seen = [m.groups() for _, m in self.emu.find(CANVAS, line)]
        self.expect(look0 == "Colour" and all(c == crc0 and int(b) == int(b0) and lk == look0 for c, b, lk in seen) and (await self.connect_info()).get("pairing", {}).get("qr") is True,
                    "red: a play, a brightness with a look and a glow, and a Formula while the QR code is up: the picture, its brightness and its untinted look unchanged",
                    f"play {c_play}/{c_play2}, brightness {c_bright}; canvas lines {seen}")
        await self.http("PUT", "/api/config", {"look": "colour", "glow": "off"})
        info = await self.connect_info()
        self.expect((info.get("pairing") or {}).get("qr") is True and secret not in json.dumps(info), "GET /api/connect: the window, its QR, never its secret", json.dumps(info.get("pairing")))
        g1 = Controller(self.ctl_base, dev, "Den phone")
        mark, line = len(self.srv.said), self.emu.mark()
        res = await self.guest(http, secret, g1)
        rep = (res.get("replies") or [None])[0]
        self.expect(res.get("dev") == dev and rep and rep.get("k") == g1.k.hex(), "a guest found the panel by pair_id and paired", json.dumps(rep))
        self.expect(bytes.fromhex(rep.get("mac2", "")) == odc.paired_mac(secret, dev, g1.pub), "paired's mac2: the secret, this panel and the key", "")
        self.expect(odc.is_int(res.get("g")) and rep.get("g") == res.get("g"), "paired echoes the guest's slot g whole", f"guest-ok g {res.get('g')}, paired g {rep.get('g')}")
        said = self.srv.said[mark:]
        ki = next((i for i, m in enumerate(said) if m.get("t") == "keys" and any(e.get("k") == g1.k.hex() for e in m.get("keys", []))), None)
        pi = next((i for i, m in enumerate(said) if m.get("t") == "paired" and m.get("k") == g1.k.hex()), None)
        self.expect(ki is not None and pi is not None and ki < pi, "keys (with the new key) before paired", f"keys at {ki}, paired at {pi}")
        await self.panel_says("pair-close after the pairing", "pair-close", mark, lambda m: m.get("pair_id") == pid)
        self.ok("pair-close after the pairing")
        self.expect(rec.keys.get(g1.k, (None, None))[1] == odc.FLAG_CAN_ADD, "the server has the new key, can_add", "")
        await self.screen_says("added", line)
        self.ok("the panel says Remote control added")
        info = await self.connect_info()
        ent = next((c for c in info.get("controllers", []) if c.get("k") == g1.k.hex()), {})
        self.expect(ent.get("label") == "Den phone" and ent.get("f") == 1 and ent.get("added_by") is None and info.get("pairing") is None,
                    "GET /api/connect: the device, labelled, paired on the panel; no window", json.dumps(ent))
        at = await g1.attach(http)
        self.expect(at and at.get("online"), "the paired device attaches", "")
        r = await g1.command("controllers")
        if r is None:
            r = await g1.until("ack", timeout=60)
        self.expect(r and r.get("ok"), "the paired device's command: ok", json.dumps(r)[:200])
        await self.screen_says("off", line, timeout=180)
        self.ok("the added screen goes by itself; playback resumes")

        # Red: the window used once.
        res = await self.guest(http, secret, Controller(self.ctl_base, dev, "late"))
        self.expect(res.get("find") == 404, "red: a used window is gone at the server (find 404)", json.dumps(res))
        got = await self.inject_pair(secret, dev, Controller(self.ctl_base, dev, "late2"))
        self.expect(got.get("err") == "closed", "red: a used window's pair put on the panel's socket: closed", json.dumps(got))

        # Red: three wrong MACs close it, and the server hears at once.
        await asyncio.sleep(1.5)
        mark = len(self.srv.said)
        secret2, _ = await self.open_window()
        pid2 = odc.pair_id(secret2).hex()
        await self.panel_says("pair-open for the second window", "pair-open", mark, lambda m: m.get("pair_id") == pid2)
        x = Controller(self.ctl_base, dev, "x")
        mark = len(self.srv.said)
        res = await self.guest(http, secret2, x, macs=[bytes(32)] * 3 + [None])
        errs = [r.get("err") if r else None for r in res.get("replies", [])]
        self.expect(errs == ["bad-mac", "bad-mac", "bad-mac", "closed"], "red: three wrong MACs, then even the right one: closed", f"{errs}")
        said = self.srv.said[mark:]
        close_at = next((i for i, m in enumerate(said) if m.get("t") == "pair-close" and m.get("pair_id") == pid2), None)
        third = [i for i, m in enumerate(said) if m.get("t") == "paired" and m.get("err") == "bad-mac"]
        self.expect(close_at is not None and len(third) == 3 and close_at > third[2], "red: pair-close as soon as the third wrong MAC closed it", f"pair-close at {close_at}, bad-macs at {third}")
        self.expect(x.k not in rec.keys and (await self.connect_info()).get("pairing") is None, "red: no key stored, no window", "")

        # Red: a label rewritten by the relay; the window stays for the right one.
        await asyncio.sleep(1.5)
        secret3, _ = await self.open_window()
        await asyncio.sleep(2)
        g2 = Controller(self.ctl_base, dev, "Kitchen tablet")
        self.srv.rewrite_label = "Admin"
        try:
            res = await self.guest(http, secret3, g2)
        finally:
            self.srv.rewrite_label = None
        errs = [r.get("err") if r else None for r in res.get("replies", [])]
        self.expect(errs == ["bad-mac"] and g2.k not in rec.keys, "red: a label rewritten on the way: bad-mac, nothing stored", f"{errs}")
        res = await self.guest(http, secret3, g2)
        rep = (res.get("replies") or [None])[0]
        self.expect(rep and rep.get("k") == g2.k.hex(), "...and the window, two tries left, pairs the untouched one", json.dumps(rep))

        # A window cancelled on the LAN: pair-close, the QR code down.
        await asyncio.sleep(1.5)
        mark, line = len(self.srv.said), self.emu.mark()
        secret4, _ = await self.open_window(qr=True)
        pid4 = odc.pair_id(secret4).hex()
        await self.panel_says("pair-open (to cancel)", "pair-open", mark, lambda m: m.get("pair_id") == pid4)
        await self.screen_says("pairing QR code", line)
        code, info = await self.http("DELETE", "/api/connect/pair")
        self.expect(code == 200 and info.get("pairing") is None, "DELETE /api/connect/pair: no window", f"{code}")
        await self.panel_says("pair-close after a LAN cancel", "pair-close", mark, lambda m: m.get("pair_id") == pid4)
        await self.screen_says("off", line)
        self.ok("cancelled on the LAN: pair-close, the QR code down")

        # Red: a window left to expire.
        await asyncio.sleep(1.5)
        mark, line = len(self.srv.said), self.emu.mark()
        secret5, _ = await self.open_window(qr=True)
        pid5 = odc.pair_id(secret5).hex()
        await self.panel_says("pair-open (to expire)", "pair-open", mark, lambda m: m.get("pair_id") == pid5 and m.get("ttl", 0) <= PAIR_TTL_S)
        await self.screen_says("pairing QR code", line)
        await self.panel_says("pair-close at expiry", "pair-close", mark, lambda m: m.get("pair_id") == pid5, timeout=PAIR_TTL_S * 6 + 120)
        await self.screen_says("off", line)
        self.expect((await self.connect_info()).get("pairing") is None, "red: expired: pair-close by itself, the QR code down, no window", "")
        late = Controller(self.ctl_base, dev, "late3")
        got = await self.inject_pair(secret5, dev, late)
        self.expect(got.get("err") in ("expired", "closed") and late.k not in rec.keys, "red: a pair after expiry, put on the panel's socket: refused", json.dumps(got))

        # The mock server's slots go past a byte on purpose (GUEST_SLOTS):
        # the panel answered guests either side of 255, each by its own g.
        slots = {m.get("g") for m in self.srv.said if m.get("t") == "paired" and odc.is_int(m.get("g"))}
        self.expect(any(g > 255 for g in slots) and any(g <= 255 for g in slots), "paired answers guests' slots either side of a byte", f"{sorted(slots)}")
        su = ((await self.status()).get("connect") or {}).get("stack_unused")
        self.expect(isinstance(su, int) and su >= 1024, "the network worker's stack after pairing (MACs and key stores at the top level): >= 1 KB left", f"{su} B")
        self.report["stack_unused_after_pairing"] = su
        # The paired devices go again (the next steps count the list).
        await g1.ws.close()
        for k in (g1.k, g2.k):
            code, _ = await self.http("DELETE", f"/api/connect/controllers/{k.hex()}")
            self.expect(code == 200, f"the paired device {k.hex()[:6]} removed on the LAN", f"{code}")
        await asyncio.sleep(2)

    def _put_bytes(self, path, data: bytes):
        req = urllib.request.Request(self.base + "/api/files" + urllib.parse.quote(path), method="PUT", data=data,
                                     headers={"Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    async def parts_of(self, id_):
        """The status codes of add `id_`'s two part files ([psi, psb]), named
        by the tag the panel logged when it began (the last add of that id):
        None if it never began."""
        got = self.emu.find(re.compile(rf"formula-add: add {id_} begun, its part files /formulas/\.add-(\S+)\.\*\.part"))
        if not got:
            return None
        tag = got[-1][1].group(1)
        # (A refill's stale .psb moved aside, if still there, makes a third.)
        old = await self._status_code(f"/formulas/.add-{tag}.old.part")
        return [await self._status_code(f"/formulas/.add-{tag}.{x}.part") for x in ("psi", "psb")] + ([old] if old != 404 else [])

    async def _status_code(self, path):
        code, _ = await asyncio.to_thread(self._get_bytes, path)
        return code

    def published(self, stem):
        """A gallery Formula as the site will send it: the bytes the gallery
        tool wrote (`opendmd-gallery check --out`: the source as sent, its
        compiled file) and its committed signature (signatures.json)."""
        e = self.sigs[stem][0]
        return (self.gallery / f"{stem}.psi").read_bytes(), (self.gallery / f"{stem}.psb").read_bytes(), e

    def add_args(self, stem, src, psb, e, id_, **over):
        import hashlib
        a = {"id": id_, "stem": stem, "kid": e["kid"], "abi": e["abi"], "rev": e["rev"], "sig": odc.b64url(bytes.fromhex(e["sig"])),
             "src_size": len(src), "src_sha256": hashlib.sha256(src).hexdigest(), "psb_size": len(psb), "psb_sha256": hashlib.sha256(psb).hexdigest()}
        a.update(over)
        return a

    async def send_add(self, cmd, args, src, psb, tamper=None, between=None, parts=True):
        """One add, its parts in turn (a `busy` or the add's own `rate` tried
        again, as the page does). `tamper`: a stream offset whose byte is
        flipped in its part; `between`: awaited once the source's parts are
        in, before the compiled file's (the clock step)."""
        r = None
        wait = 2.2  # (one formula-add in 2 s per panel)
        for _ in range(8):
            await asyncio.sleep(wait)
            r = await cmd("formula-add", args)
            if not (r and r.get("err") in ("rate", "busy")):
                break
            # (A `retry_ms`, emulated time: a wall wait of it at most.)
            wait = max(2.2, min(30.0, (r.get("retry_ms") or 0) / 1000))
        if r and (r.get("r") or {}).get("next") == 0:
            self.adds_started += 1
        if not parts:
            return r
        off = ((r or {}).get("r") or {}).get("next")
        stream = src + psb
        while r and r.get("ok") and off is not None and off < len(stream):
            if between and off >= len(src):
                await between()
                between = None
            await asyncio.sleep(0.3)
            d = bytearray(stream[off: off + odc.ADD_MAX_PART])
            if tamper is not None and off <= tamper < off + len(d):
                d[tamper - off] ^= 1
            r = await cmd("formula-part", {"id": args["id"], "off": off, "data": odc.b64url(bytes(d))})
            off = ((r or {}).get("r") or {}).get("next", len(stream)) if r and r.get("ok") else None
        for _ in range(6):
            if not (r and r.get("err") == "busy"):
                break
            self.report["remote_add_busy"] = self.report.get("remote_add_busy", 0) + 1
            await asyncio.sleep(5)
            r = await cmd("formula-add", args)
        return r

    async def _files(self, stem):
        return [await self._status_code(f"/formulas/{stem}{e}") for e in (".psi", ".psb")]

    async def no_adds_here(self, cmd):
        """An image without `connect-formula-add` (as every release): its
        `formulas` says no `abi` or `gk` (no Add to panel), and a
        well-formed, signed add is not on its allow-list."""
        await asyncio.sleep(5.5)
        r = await cmd("formulas")
        fr = (r or {}).get("r") or {}
        self.expect(r and r.get("ok") and "abi" not in fr and "gk" not in fr, "an image without formula-add: formulas says no abi and no gk", json.dumps({k: fr.get(k) for k in ("abi", "gk")}))
        src, psb, e = self.published("plasma")
        await asyncio.sleep(1.2)
        r = await cmd("formula-add", self.add_args("plasma", src, psb, e, 9))
        self.expect(r and r.get("err") == "not-allowed", "...and a published Formula's signed add: not-allowed (not on its allow-list)", json.dumps(r))

    async def seen(self, rx, mark, timeout=15):
        """The console lines matching `rx` since `mark`, waiting up to
        `timeout` s for the first (a console line can come after the ack)."""
        end = time.time() + timeout
        while True:
            got = self.emu.find(rx, mark)
            if got or time.time() > end:
                return got
            await asyncio.sleep(0.5)

    async def card_io(self):
        """The network worker's own card I/O so far (connect-test's counter)."""
        code, body = await self.http("GET", "/api/test/card-io")
        return body if code == 200 and isinstance(body, dict) else None

    async def as_b(self, c, a_, wait=True):
        """A command from the lane's second key (B), put on the panel's socket."""
        self._b_n = getattr(self, "_b_n", 4 * 10**13) + 1
        dev = next(iter(self.srv.panels))
        f = odc.sign_command(self.key_b, odc.command_body(dev, bytes.fromhex(self.rec().sess), self._b_n, c, a_))
        if not wait:
            await self.inject(f)
            return None
        return await self.injected_ack(f"{c} from key B", f, odc.key_id(bytes(self.key_b.verify_key)))

    async def remote_add(self, cmd):
        """`formula-add` (5.7) with the gallery's own signatures (the
        committed signatures.json, the real gallery key 0; no test key
        anywhere). Published Formulas added over the wire while the playlist
        plays land as `.psi` + `.psb`, byte for byte, and play on the JIT,
        rift-patrol (the largest, which the classic cannot compile) among
        them; no late frames beyond the baseline, the heap above the shedding
        line, the worker's stack floor held. And every red case over the
        wire: unsigned, wrong ABI, rev under the floor, another stem, another
        source, a landing stem, an unknown key id (not-allowed, no card I/O
        at all: the worker's own counters); a tampered compiled part and a
        tampered source part (nothing lands); another key's add and part
        during a held add; a LAN save of the target stem mid-add; the held
        add's absolute life; a landing whose dating fails, and the signed
        re-add that puts its .psb back; a flood of garbage signatures from two
        keys for 60 s; a taken stem (-2); the same Formula twice; the 65th
        add of a key's day (quota)."""
        import hashlib
        import nacl.signing
        # Key B, added remotely: the second key of the flood and the rest.
        self.key_b = nacl.signing.SigningKey(hashlib.sha256(b"emu-lane add key B").digest())
        r = await cmd("add-controller", {"pub": bytes(self.key_b.verify_key).hex(), "label": "adder B"})
        self.expect(r and r.get("ok"), "a second key (B) added for the adds", json.dumps(r))
        await asyncio.sleep(2.5)
        self.key_c = nacl.signing.SigningKey(hashlib.sha256(b"emu-lane add key C").digest())
        r = await cmd("add-controller", {"pub": bytes(self.key_c.verify_key).hex(), "label": "flood C"})
        self.expect(r and r.get("ok"), "a third key (C) added for the flood", json.dumps(r))
        await asyncio.sleep(2.5)
        # The floor before: the same full-size parts the adds will send, as
        # the panel before signed adds met them (each checked as a command,
        # then refused with no add held: not-allowed). The adds' own work
        # (the gallery's check, the landing) must not go below it.
        early = ["rift-patrol", "neon-city", "plasma", "fire", "matrix", "moire", "rain", "wormhole-run", "storm-front"]
        fill = sorted(x for x in self.sigs if x not in early)[:16]
        for stem in early + fill:
            s_, p_, _ = self.published(stem)
            stream = s_ + p_
            for off in range(0, len(stream), odc.ADD_MAX_PART):
                await asyncio.sleep(0.3)
                r = await cmd("formula-part", {"id": 20, "off": off, "data": odc.b64url(stream[off: off + odc.ADD_MAX_PART])})
                if not (r and r.get("err") == "not-allowed"):
                    self.expect(False, "a part with no add held: not-allowed", json.dumps(r))
        # And a control flood of the flood's own size and rate, with nothing
        # of an add in it (keys B and C at 4 a second each for 60 s, parts
        # with no add held): the command check's own floor under that load
        # (its depth varies a little with timing: the register windows'
        # spills), to hold the add flood's against.
        dev = next(iter(self.srv.panels))
        t0 = time.time()
        while time.time() - t0 < 60:
            for sk, attr in ((self.key_b, "_b_n"), (self.key_c, "_c_n")):
                setattr(self, attr, getattr(self, attr, (4 if attr == "_b_n" else 5) * 10**13) + 1)
                f = odc.sign_command(sk, odc.command_body(dev, bytes.fromhex(self.rec().sess), getattr(self, attr), "formula-part", {"id": 20, "off": 0, "data": odc.b64url(b"x" * 300)}))
                await self.inject(f)
            await asyncio.sleep(0.25)
        await asyncio.sleep(3)
        st0 = await self.status()
        su0 = (st0.get("connect") or {}).get("stack_unused")
        floor0 = (st0.get("heap") or {}).get("floor")
        self.report["stack_unused_before_adds"] = su0
        self.adds_started = 0
        m0 = st0.get("deadline_misses") or 0
        await asyncio.sleep(30)
        m1 = (await self.status()).get("deadline_misses") or 0
        baseline = m1 - m0
        # rift-patrol, the clock stepped back two hours between its source and
        # its compiled file (only the landing's dating keeps it current); key
        # B's add and part refused while it is held.
        src, psb, e = self.published("rift-patrol")
        ahead = int(time.time()) + 7200
        code, _ = await self.http("POST", f"/api/test/clock?unix={ahead}")
        self.expect(code == 200, "the clock set two hours ahead (connect-test's hook)", f"{code}")
        psrc, ppsb, pe = self.published("plasma")

        async def mid_add():
            c, _ = await self.http("POST", f"/api/test/clock?unix={ahead - 7200}")
            self.expect(c == 200, "...and stepped back two hours mid-add (after the source's parts)", f"{c}")
            await asyncio.sleep(2.2)
            rb = await self.as_b("formula-add", self.add_args("plasma", psrc, ppsb, pe, 70))
            self.expect(rb and rb.get("err") == "busy", "red: key B's add while A's is held: busy", json.dumps(rb))
            await asyncio.sleep(0.3)
            rb = await self.as_b("formula-part", {"id": 21, "off": len(src), "data": odc.b64url(psb[:odc.ADD_MAX_PART])})
            self.expect(rb and rb.get("err") == "not-allowed", "red: key B's part for A's held add: not-allowed", json.dumps(rb))
        mark = self.emu.mark()
        t0 = time.time()
        r = await self.send_add(cmd, self.add_args("rift-patrol", src, psb, e, 21), src, psb, between=mid_add)
        self.expect(r and (r.get("r") or {}) == {"done": True, "stem": "rift-patrol"},
                    f"formula-add: rift-patrol as the gallery publishes it ({len(src)} + {len(psb)} B, {-(-(len(src) + len(psb)) // odc.ADD_MAX_PART)} parts): landed", f"{json.dumps(r)} in {time.time() - t0:.0f} s")
        m2 = (await self.status()).get("deadline_misses") or 0
        lows = [int(m.group(1)) for _, m in self.emu.find(re.compile(r"lowwatch: window low (\d+) B free"), mark)]
        lows += [int(m.group(1)) for _, m in self.emu.find(re.compile(r"heap low-water \d+ B -> (\d+) B"), mark)]
        add_low = min(lows) if lows else (await self.status()).get("heap", {}).get("floor")
        landed = self.emu.find(re.compile(r"formula-add: landed as /formulas/rift-patrol\.psi and its \.psb \(signed by gallery key 0, rev 1; the network worker's stack (\d+) B never used\)"), mark)
        if landed:
            self.report["stack_unused_at_landing"] = int(landed[0][1].group(1))
        undated = self.emu.find(re.compile(r"could not be given its source's date"), mark)
        self.expect(bool(landed) and not undated, "...signed by gallery key 0, the .psb given its source's date", f"{len(landed)} landed, {len(undated)} undated")
        for ext, want in ((".psi", src), (".psb", psb)):
            code, got = await asyncio.to_thread(self._get_bytes, f"/formulas/rift-patrol{ext}")
            self.expect(code == 200 and got == want, f"...its {ext} on the card byte for byte", f"{code}, {len(got or b'')} B")
        checked = self.emu.find(re.compile(r"formula-add: checked in (\d+) us \(the command's signature, then the gallery's; a plain command's check: (\d+) us\)"), mark)
        if checked:
            self.report["add_check_us"] = {"add": int(checked[0][1].group(1)), "plain": int(checked[0][1].group(2)), "note": "emulated: not a timing"}
        task = self.emu.find(re.compile(r"formula-add: the gallery's signature checked on a task of its own in (\d+) us \((\d+) B of its stack left\)"), mark)
        self.expect(bool(task), "the gallery's signature checked on a task of its own, not the network worker", f"{len(task)} lines")
        if task:
            self.report["gallery_verify"] = {"us": int(task[0][1].group(1)), "task_stack_left": min(int(m.group(2)) for _, m in task), "note": "emulated: not a timing"}
        self.ok("the add's check time (the board hook's log lines)", json.dumps({"command": self.report.get("add_check_us"), "gallery": self.report.get("gallery_verify")}))
        for i, stem in enumerate(("neon-city", "plasma")):
            s2, p2, e2 = self.published(stem)
            r = await self.send_add(cmd, self.add_args(stem, s2, p2, e2, 30 + i), s2, p2)
            self.expect(r and (r.get("r") or {}) == {"done": True, "stem": stem} and await self._files(stem) == [200, 200], f"formula-add: {stem}: landed", json.dumps(r))
        add_misses = ((await self.status()).get("deadline_misses") or 0) - m1
        floor = ((await self.status()).get("heap") or {}).get("floor")
        self.report["adds_misses"] = {"baseline_30s": baseline, "during_rift_patrol": m2 - m1, "during_three_adds": add_misses}
        self.expect(m2 - m1 <= baseline + 5, "no late frames beyond the baseline during rift-patrol's add (emulated: correctness, not timing)",
                    f"{m2 - m1} misses in its add, {baseline} in 30 s before")
        self.report["heap_floor_adds"] = {"before": floor0, "lowest_during_rift_patrol_add": add_low, "after_adds": floor}
        self.expect(isinstance(add_low, int) and add_low >= 20 * 1024, "the heap at its lowest during rift-patrol's add stays above the shedding line (20 KB, AHEAD_YIELD_HEAP)",
                    f"{add_low} B (the floor since boot: {floor0} before, {floor} after the adds)")
        await asyncio.sleep(5.5)
        r = await cmd("formulas")
        fr = (r or {}).get("r") or {}
        self.expect(fr.get("abi") == e["abi"] and fr.get("gk") == [0] and ["rift-patrol", "Rift patrol"] in (fr.get("card") or []),
                    "formulas: abi and the gallery key ids (gk [0]); rift-patrol listed", json.dumps({k: fr.get(k) for k in ("abi", "gk")}))
        # The same Formula again: done, nothing written.
        mark = self.emu.mark()
        r = await self.send_add(cmd, self.add_args("rift-patrol", src, psb, e, 22), src, psb)
        self.expect(r and (r.get("r") or {}) == {"done": True, "stem": "rift-patrol"} and not self.emu.find(re.compile(r"formula-add: landed"), mark),
                    "the same Formula again: done, nothing written", json.dumps(r))
        # A taken stem with another source (the user's own fire): lands as fire-2.
        fsrc, fpsb, fe = self.published("fire")
        mine = b'name "My fire"\ngray(x)\n'
        code = await asyncio.to_thread(self._put_bytes, "/formulas/fire.psi", mine)
        r = await self.send_add(cmd, self.add_args("fire", fsrc, fpsb, fe, 23), fsrc, fpsb)
        code2, got = await asyncio.to_thread(self._get_bytes, "/formulas/fire.psi")
        self.expect(code == 200 and r and (r.get("r") or {}) == {"done": True, "stem": "fire-2"} and got == mine and await self._files("fire-2") == [200, 200],
                    "a taken stem with another source: lands as fire-2, the user's fire.psi untouched", json.dumps(r))
        # Tampered parts: nothing lands.
        for stem, where, at in (("matrix", "compiled file", None), ("moire", "source", 100)):
            s2, p2, e2 = self.published(stem)
            r = await self.send_add(cmd, self.add_args(stem, s2, p2, e2, 24 if at is None else 25), s2, p2, tamper=(len(s2) + 3) if at is None else at)
            self.expect(r and r.get("err") == "bad-arg" and await self._files(stem) == [404, 404], f"red: a tampered {where} part: bad-arg at the end, nothing landed", json.dumps(r))
        # A LAN save of the target stem mid-add: the user's file intact, the
        # add refused cleanly (nothing of it left).
        rsrc, rpsb, rpe = self.published("rain")
        args = self.add_args("rain", rsrc, rpsb, rpe, 26)
        await asyncio.sleep(2.2)
        r = await cmd("formula-add", args)
        if r and (r.get("r") or {}).get("next") == 0:
            self.adds_started += 1
        stream = rsrc + rpsb
        user = b'name "My rain"\ngray(y)\n'
        code = await asyncio.to_thread(self._put_bytes, "/formulas/rain.psi", user)
        off = 0
        while r and r.get("ok") and off < len(stream):
            await asyncio.sleep(0.3)
            r = await cmd("formula-part", {"id": 26, "off": off, "data": odc.b64url(stream[off: off + odc.ADD_MAX_PART])})
            off += odc.ADD_MAX_PART
        code2, got = await asyncio.to_thread(self._get_bytes, "/formulas/rain.psi")
        b_code = await self._status_code("/formulas/rain.psb")
        parts = await self.parts_of(26)
        self.expect(code == 200 and r and r.get("err") == "busy" and got == user and b_code == 404 and parts == [404, 404],
                    "a LAN save of the add's stem mid-add: the user's rain.psi intact, the add refused cleanly (busy, no .psb, no part file)", f"{json.dumps(r)}, psb {b_code}, parts {parts}")
        await self.http("DELETE", "/api/files" + urllib.parse.quote("/formulas/rain.psi"))
        # The held add's absolute life (300 emulated s in this image): sent
        # again every ~60 emulated s it resumes and is not made younger; past
        # it, its parts are refused and its part files are gone.
        gsrc, gpsb, ge = self.published("wormhole-run")
        args = self.add_args("wormhole-run", gsrc, gpsb, ge, 27)
        r = await self.send_add(cmd, args, gsrc, gpsb, parts=False)
        r1 = await cmd("formula-part", {"id": 27, "off": 0, "data": odc.b64url((gsrc + gpsb)[:odc.ADD_MAX_PART])})
        up0 = (await self.status()).get("uptime_secs") or 0
        resend = []
        while True:
            await asyncio.sleep(3)
            up = (await self.status()).get("uptime_secs") or 0
            if up - up0 >= 330:
                break
            if up - up0 < 270 and (not resend or up - resend[-1][0] >= 60):
                x = await cmd("formula-add", args)
                resend.append((up, ((x or {}).get("r") or {}).get("next", (x or {}).get("err"))))
        r2 = await cmd("formula-part", {"id": 27, "off": odc.ADD_MAX_PART, "data": odc.b64url((gsrc + gpsb)[odc.ADD_MAX_PART: 2 * odc.ADD_MAX_PART] or b"x")})
        parts = await self.parts_of(27)
        first = len((gsrc + gpsb)[:odc.ADD_MAX_PART])
        self.expect(r1 and r1.get("ok") and len(resend) >= 3 and all(v == first for _, v in resend) and r2 and r2.get("err") in ("not-allowed", "bad-arg") and parts == [404, 404],
                    "a held add's absolute life: resent every ~60 s it resumes, never made younger; past 300 s its part is refused and its part files are gone",
                    f"resends {[v for _, v in resend]} at {[t - up0 for t, _ in resend]} s, then {json.dumps(r2)}, parts {parts}")
        # A landing whose dating fails (the clock stepped back too): its .psb
        # is not current; the same signed add puts the .psb back, dated.
        ssrc, spsb, se = self.published("storm-front")
        code, _ = await self.http("POST", "/api/test/clock?date_fail=1")
        ahead = int(time.time()) + 7200
        await self.http("POST", f"/api/test/clock?unix={ahead}")

        async def back():
            await self.http("POST", f"/api/test/clock?unix={ahead - 7200}")
        mark = self.emu.mark()
        r = await self.send_add(cmd, self.add_args("storm-front", ssrc, spsb, se, 28), ssrc, spsb, between=back)
        undated = await self.seen(re.compile(r"/formulas/storm-front\.psb could not be given its source's date"), mark)
        self.expect(code == 200 and r and (r.get("r") or {}).get("stem") == "storm-front" and bool(undated), "a landing whose dating fails: landed, logged (its .psb older than its source)", json.dumps(r))
        mark = self.emu.mark()
        r = await self.send_add(cmd, self.add_args("storm-front", ssrc, spsb, se, 29), ssrc, spsb)
        refill = await self.seen(re.compile(r"/formulas/storm-front\.psi is the signed source but its \.psb is not current: putting the \.psb back"), mark)
        relanded = await self.seen(re.compile(r"formula-add: landed as /formulas/storm-front\.psi"), mark)
        code, got = await asyncio.to_thread(self._get_bytes, "/formulas/storm-front.psb")
        self.expect(r and (r.get("r") or {}) == {"done": True, "stem": "storm-front"} and refill and relanded and got == spsb and not await self._status_code("/formulas/storm-front-2.psi") == 200,
                    "...the same signed add again puts its .psb back (dated), under the same stem: not 'already there', no storm-front-2", json.dumps(r))
        await self.landing_races(cmd)
        # The signature's red cases: not-allowed, and no card I/O at all.
        mark = self.emu.mark()
        reds = [
            ("unsigned (zeros)", self.add_args("rain", *self.published("rain")[:2], pe, 40, sig=odc.b64url(bytes(64)))),
            ("wrong ABI", self.add_args("plasma", psrc, ppsb, pe, 41, abi=pe["abi"] + 1)),
            ("rev under the floor", self.add_args("plasma", psrc, ppsb, pe, 42, rev=0)),
            ("plasma's signature for another stem (rain)", self.add_args("rain", psrc, ppsb, pe, 43)),
            ("plasma's valid signature with another source", self.add_args("plasma", psrc + b"\n", ppsb, pe, 44)),
            ("plasma's signature for a landing stem (plasma-2)", self.add_args("plasma-2", psrc, ppsb, pe, 45)),
            ("an unknown key id", self.add_args("plasma", psrc, ppsb, pe, 46, kid=9)),
        ]
        io_deltas = {}
        for what, a in reds:
            await asyncio.sleep(2.2)
            io0 = await self.card_io()
            r = await cmd("formula-add", a)
            await asyncio.sleep(0.5)
            io1 = await self.card_io()
            delta = {k_: io1[k_] - io0[k_] for k_ in ("reads", "writes", "dirs")} if io0 and io1 else None
            io_deltas[what] = delta
            self.expect(r and r.get("err") == "not-allowed" and delta == {"reads": 0, "writes": 0, "dirs": 0}, f"red: {what}: not-allowed, no card I/O by the worker", f"{json.dumps(r)}, I/O {delta}")
        self.report["red_card_io"] = io_deltas
        io0 = await self.card_io()
        r = await cmd("formula-part", {"id": 40, "off": 0, "data": odc.b64url(b"x")})
        io1 = await self.card_io()
        self.expect(r and r.get("err") in ("not-allowed", "bad-arg") and io0 == io1, "red: a part for no add under way (the last one landed): refused, no card I/O", f"{json.dumps(r)}, {io0} -> {io1}")
        await self.flood(cmd, pe, psrc, ppsb)
        # Fill A's day: 64 adds started by one key (odc.ADD_DAY_ADDS); its
        # 65th is quota, why "day". Past the fill list, the gallery's
        # smallest others again and again, each removed on the LAN once it
        # landed, so the next is a new add.
        early_set = set(early) | set(fill)
        cyc = sorted((x for x in self.sigs if x not in early_set), key=lambda x: sum(map(len, self.published(x)[:2])))[:4]
        r, n, k_ = None, 0, 0
        while self.adds_started < odc.ADD_DAY_ADDS and k_ < 3 * odc.ADD_DAY_ADDS:
            stem = fill[n] if n < len(fill) else cyc[k_ % len(cyc)]
            s2, p2, e2 = self.published(stem)
            r = await self.send_add(cmd, self.add_args(stem, s2, p2, e2, 50 + n + k_), s2, p2)
            if not (r and (r.get("r") or {}).get("done")):
                self.expect(False, f"formula-add {stem} (add {self.adds_started} of A's day)", json.dumps(r))
            if n < len(fill):
                n += 1
            else:
                k_ += 1
                for e_ in (".psi", ".psb"):
                    await self.http("DELETE", "/api/files" + urllib.parse.quote(f"/formulas/{stem}{e_}"))
        self.expect(self.adds_started == odc.ADD_DAY_ADDS, f"key A's day filled: {self.adds_started} adds started ({n} kept, {k_} added and removed again)", "")
        stem = cyc[k_ % len(cyc)]
        s2, p2, e2 = self.published(stem)
        r = await self.send_add(cmd, self.add_args(stem, s2, p2, e2, 999), s2, p2, parts=False)
        self.expect(r and r.get("err") == "quota" and r.get("why") == "day", f"the 65th add key A started in a day: quota, why day ({stem})", json.dumps(r))
        self.landed_small = fill[:n]
        su = ((await self.status()).get("connect") or {}).get("stack_unused")
        self.report["stack_unused_after_add"] = su
        probes = [(m.group(1), m.group(2), m.group(3)) for _, m in self.emu.find(re.compile(r"stackprobe: the network worker's floor (\d+) B, after the (\w+) of (.+)"))]
        self.report["stack_probes"] = probes[-6:]
        # (Against the same parts and a control flood of the same size and
        # rate with nothing of an add in it, sent first: the command check's
        # own floor under that load. That floor itself varies from run to
        # run with timing (the register windows' spills): the control flood
        # alone has reached 1,212 B in one run and stopped at 1,308 B in
        # another, so 128 B of slack against it. The lane's general floor is
        # 1 KB. The deepest stage is in the report's probes.)
        self.expect(isinstance(su, int) and su >= 1024 and isinstance(su0, int) and su >= su0 - 128,
                    "the network worker's stack floor after the signed adds and the garbage flood: within the same traffic's own run-to-run spread without adds (128 B), >= 1 KB", f"{su0} -> {su} B; deepest: {probes[-1:]}")
        ok, kern, vm = await self._plays("/formulas/rift-patrol.psi", cmd)
        self.expect(ok and kern and not vm, "rift-patrol (added by remote) plays by remote, on the JIT (a kernel built, nothing held to the VM)", f"{kern} kernels, {vm} VM lines")
        su2 = ((await self.status()).get("connect") or {}).get("stack_unused")
        self.report["stack_unused_after_remote_play_of_rift_patrol"] = su2
        # Keys B and C go again (the next steps count the key list).
        for sk in (self.key_b, self.key_c):
            code, _ = await self.http("DELETE", f"/api/connect/controllers/{odc.key_id(bytes(sk.verify_key)).hex()}")
            self.expect(code == 200, "an add key removed on the LAN", f"{code}")
        await asyncio.sleep(2)
        self.expect(isinstance(su2, int) and su2 >= 512, "the network worker's stack after a remote play of the heaviest card Formula (its own path, not the add's): >= 512 B left", f"{su2} B")

    async def _all_but_last(self, cmd, args, src, psb):
        """An add begun and its parts sent but the last: (the add's answer,
        the last part's arguments)."""
        r = await self.send_add(cmd, args, src, psb, parts=False)
        stream = src + psb
        offs = list(range(0, len(stream), odc.ADD_MAX_PART))
        for off in offs[:-1]:
            await asyncio.sleep(0.3)
            x = await cmd("formula-part", {"id": args["id"], "off": off, "data": odc.b64url(stream[off: off + odc.ADD_MAX_PART])})
            if not (x and x.get("ok")):
                return x, None
        return r, {"id": args["id"], "off": offs[-1], "data": odc.b64url(stream[offs[-1]:])}

    async def _until_landing(self, cmd, args, r, mark, changed_rx):
        """`r` (a last part's or a try's answer): while `busy` and the
        landing's result not yet logged, the same add again (its next try
        takes the landing's result)."""
        for _ in range(8):
            # (Its console line can come after the ack: waited for, so an
            # add dropped is never begun again.)
            if not (r and r.get("err") == "busy") or await self.seen(changed_rx, mark, timeout=4):
                return r
            r = await cmd("formula-add", args)
        return r

    async def landing_races(self, cmd):
        """The landing against the owner's LAN saves (5.7 step 3): a `.psb`
        put back on a check minutes old, and a LAN write racing the landing
        in both orders."""
        early = {"rift-patrol", "neon-city", "plasma", "fire", "matrix", "moire", "rain", "wormhole-run", "storm-front"}
        # (Each in three parts or more: the source's alone past one, so the
        # clock steps back between the source and the compiled file.)
        spare = [x for x in sorted(x for x in self.sigs if x not in early)[16:]
                 if x != "tunnel" and len(self.published(x)[0]) > odc.ADD_MAX_PART and sum(map(len, self.published(x)[:2])) > 2 * odc.ADD_MAX_PART]
        self.expect(len(spare) >= 5, "five spare gallery Formulas of three parts or more for the landing's races", f"{spare}")
        z, x_, y_ = spare[0], spare[1], spare[2]
        changed = re.compile(r"formula-add: /formulas/(\S+) changed on the card since the add began")
        # 1. A stale .psb (landed with its dating failed and the clock
        # stepped back), a signed add that would put it back stalls before
        # its last part, the owner edits and saves the Formula over the LAN,
        # then the last part comes: nothing changes.
        zs, zp, ze = self.published(z)
        await self.http("POST", "/api/test/clock?date_fail=1")
        ahead = int(time.time()) + 7200
        await self.http("POST", f"/api/test/clock?unix={ahead}")

        async def back():
            await self.http("POST", f"/api/test/clock?unix={ahead - 7200}")
        mark = self.emu.mark()
        r = await self.send_add(cmd, self.add_args(z, zs, zp, ze, 30), zs, zp, between=back)
        await back()
        await self.seen(re.compile(rf"formula-add: landed as /formulas/{re.escape(z)}\.psi"), mark)
        self.expect(r and (r.get("r") or {}).get("stem") == z, f"{z} landed with its .psb not current (dating failed, clock stepped back)", json.dumps(r))
        mark = self.emu.mark()
        args = self.add_args(z, zs, zp, ze, 31)
        r, last = await self._all_but_last(cmd, args, zs, zp)
        refill = await self.seen(re.compile(rf"/formulas/{re.escape(z)}\.psi is the signed source but its \.psb is not current"), mark)
        user = b'name "Owner edit"\ngray(x * y)\n'
        put = await asyncio.to_thread(self._put_bytes, f"/formulas/{z}.psi", user)
        r = await cmd("formula-part", last) if last else r
        r = await self._until_landing(cmd, args, r, mark, changed)
        saw = await self.seen(changed, mark)
        _, got_i = await asyncio.to_thread(self._get_bytes, f"/formulas/{z}.psi")
        landed = self.emu.find(re.compile(rf"formula-add: landed as /formulas/{re.escape(z)}\.psi"), mark)
        parts = await self.parts_of(31)
        self.expect(bool(refill) and put == 200 and r and r.get("err") == "busy" and bool(saw) and got_i == user and not landed and parts == [404, 404],
                    "M1: a .psb put back on a check minutes old: the owner's LAN save before the last part, then the last part: nothing lands, nothing changes (busy, the add dropped, the owner's .psi kept, no part file)",
                    f"refill {bool(refill)}, PUT {put}, {json.dumps(r)}, changed {bool(saw)}, landed {bool(landed)}, parts {parts}")
        await self.http("DELETE", "/api/files" + urllib.parse.quote(f"/formulas/{z}.psi"))
        await self.http("DELETE", "/api/files" + urllib.parse.quote(f"/formulas/{z}.psb"))
        # 2. The landing first: it holds the Formula (10 emulated s, on
        # purpose); a LAN save of the same stem meanwhile waits, then 503;
        # the landing's result comes on the add's next try (past the
        # worker's 3 s wait): landed, the signed bytes.
        xs, xp, xe = self.published(x_)
        args = self.add_args(x_, xs, xp, xe, 32)
        r, last = await self._all_but_last(cmd, args, xs, xp)
        mark = self.emu.mark()
        await self.http("POST", "/api/test/clock?land_hold=10000")
        part = asyncio.create_task(cmd("formula-part", last))
        held = await self.seen(re.compile(r"clock-test: this landing holds its Formula"), mark)
        put = await asyncio.to_thread(self._put_bytes, f"/formulas/{x_}.psi", b'name "LAN save"\ngray(x)\n')
        r = await part
        for _ in range(8):
            if not (r and r.get("err") == "busy"):
                break
            await asyncio.sleep(4)
            r = await cmd("formula-add", args)
        past = self.emu.find(re.compile(r"formula-add: the landing runs past"), mark)
        _, got_i = await asyncio.to_thread(self._get_bytes, f"/formulas/{x_}.psi")
        _, got_b = await asyncio.to_thread(self._get_bytes, f"/formulas/{x_}.psb")
        self.expect(bool(held) and put == 503 and r and (r.get("r") or {}) == {"done": True, "stem": x_} and got_i == xs and got_b == xp,
                    "S1: a LAN save racing the landing, the landing first: the save 503 while the Formula is held, the add lands the signed bytes",
                    f"held {bool(held)}, PUT {put}, past the wait {bool(past)}, {json.dumps(r)}, psi ok {got_i == xs}, psb ok {got_b == xp}")
        self.report["landing_past_wait"] = bool(past)
        # 3. The LAN first: a slow upload of the add's free stem under way
        # when the last part comes (busy, not taken); once it is in, the
        # part again finds the stem taken: nothing lands, nothing changes.
        ys, yp, ye = self.published(y_)
        args = self.add_args(y_, ys, yp, ye, 33)
        r, last = await self._all_but_last(cmd, args, ys, yp)
        mark = self.emu.mark()
        started, release, result = threading.Event(), threading.Event(), {}
        th = threading.Thread(target=self.slow_upload, args=(f"/api/files/formulas/{y_}.psi", 64, started, release, result), daemon=True)
        th.start()
        await asyncio.to_thread(started.wait, 60)
        await asyncio.sleep(2)
        r1 = await cmd("formula-part", last)
        release.set()
        await asyncio.to_thread(th.join, 120)
        # (A part refused busy is not taken: the same part again.)
        await asyncio.sleep(1)
        r = await cmd("formula-part", last)
        r = await self._until_landing(cmd, args, r, mark, changed)
        saw = await self.seen(changed, mark)
        _, got_i = await asyncio.to_thread(self._get_bytes, f"/formulas/{y_}.psi")
        b_code = await self._status_code(f"/formulas/{y_}.psb")
        parts = await self.parts_of(33)
        self.expect(r1 and r1.get("err") == "busy" and "200" in (result.get("answer") or "") and r and r.get("err") == "busy" and bool(saw)
                    and got_i is not None and len(got_i) == 64 and b_code == 404 and parts == [404, 404],
                    "S1: a LAN save racing the landing, the LAN first: the last part busy while it writes, then the add finds its stem taken: nothing lands, the upload kept, no .psb, no part file",
                    f"last part {json.dumps(r1)}, upload {result.get('answer')!r}, {json.dumps(r)}, changed {bool(saw)}, psi {len(got_i or b'')} B, psb {b_code}, parts {parts}")
        for path in (f"/formulas/{x_}.psi", f"/formulas/{x_}.psb", f"/formulas/{y_}.psi"):
            await self.http("DELETE", "/api/files" + urllib.parse.quote(path))
        # 6. An 8.3 alias under /formulas never reaches a Formula's write
        # (it could name any: the claim keys by the long name): refused.
        code = await asyncio.to_thread(self._put_bytes, "/formulas/ROTOZO~1.PSI", b'name "x"\ngray(x)\n')
        self.expect(code == 400, "a LAN write by an 8.3 alias under /formulas: 400 (use the long name)", f"{code}")
        # 5. Strictly serial: a landing held AFTER its checks (10 emulated
        # s, before its renames: the window a second add would need); the
        # same key's other signed add under the SAME id, and its part: both
        # busy with retry_ms (nothing begun, no part file touched); the first
        # add lands its own signed bytes; nothing else on the card.
        a1, a2 = spare[3], spare[4]
        s1, p1, e1 = self.published(a1)
        s2_, p2_, e2_ = self.published(a2)
        args1 = self.add_args(a1, s1, p1, e1, 35)
        r, last = await self._all_but_last(cmd, args1, s1, p1)
        tag_lines = len(self.emu.find(re.compile(r"formula-add: add 35 begun")))
        mark = self.emu.mark()
        await self.http("POST", "/api/test/clock?land_hold=10000")
        part = asyncio.create_task(cmd("formula-part", last))
        held = await self.seen(re.compile(r"clock-test: this landing holds its Formula"), mark)
        # (Sent while the last part's ack is awaited: their acks collected
        # after it, by their n.)
        ctl = self._a
        fo = ctl.frame("formula-add", self.add_args(a2, s2_, p2_, e2_, 35))
        await ctl.send(fo)
        fp = ctl.frame("formula-part", {"id": 35, "off": 0, "data": odc.b64url((s2_ + p2_)[:odc.ADD_MAX_PART])})
        await ctl.send(fp)
        r = await part
        n_of = lambda f: odc.loads(f[odc.COMMAND_HEAD:])["n"]  # noqa: E731
        other = await ctl.until("ack", lambda m: m.get("n") == n_of(fo), timeout=60)
        other_part = await ctl.until("ack", lambda m: m.get("n") == n_of(fp), timeout=60)
        for _ in range(10):
            if (r or {}).get("r", {}).get("done"):
                break
            await asyncio.sleep(4)
            r = await cmd("formula-add", args1)
        _, got_i = await asyncio.to_thread(self._get_bytes, f"/formulas/{a1}.psi")
        _, got_b = await asyncio.to_thread(self._get_bytes, f"/formulas/{a1}.psb")
        theirs = await self._files(a2)
        begun = len(self.emu.find(re.compile(r"formula-add: add 35 begun"))) - tag_lines
        parts = await self.parts_of(35)
        busy_ok = all(x and x.get("err") == "busy" and isinstance(x.get("retry_ms"), int) for x in (other, other_part))
        self.expect(bool(held) and busy_ok and (r or {}).get("r") == {"done": True, "stem": a1} and got_i == s1 and got_b == p1 and theirs == [404, 404] and begun == 0 and parts == [404, 404],
                    "M1: a landing held after its checks; the same id's other signed add and its part: busy with retry_ms; the first lands its own signed bytes, nothing else on the card",
                    f"held {bool(held)}, other {json.dumps(other)}, its part {json.dumps(other_part)}, {json.dumps(r)}, psi ok {got_i == s1}, psb ok {got_b == p1}, {a2} {theirs}, begun {begun}, parts {parts}")
        for e_ in (".psi", ".psb"):
            await self.http("DELETE", "/api/files" + urllib.parse.quote(f"/formulas/{a1}{e_}"))
        await self.landing_steps(cmd)
        # 4. The stem and its -2 ... -9 all taken by other Formulas: quota,
        # why "names" (nothing begun).
        names = [y_] + [f"{y_}-{i}" for i in range(2, 10)]
        puts = [await asyncio.to_thread(self._put_bytes, f"/formulas/{st}.psi", f'name "Mine {i}"\ngray(x)\n'.encode()) for i, st in enumerate(names)]
        before = self.adds_started
        r = await self.send_add(cmd, self.add_args(y_, ys, yp, ye, 34), ys, yp, parts=False)
        self.expect(all(c == 200 for c in puts) and r and r.get("err") == "quota" and r.get("why") == "names" and self.adds_started == before,
                    "the stem and its -2 ... -9 taken by the owner's Formulas: quota, why names, no add begun", f"{puts}, {json.dumps(r)}")
        for st in names:
            for e_ in (".psi", ".psb"):
                await self.http("DELETE", "/api/files" + urllib.parse.quote(f"/formulas/{st}{e_}"))

    async def as_key(self, sk, c, a_, n, what="key"):
        """A command from the signing key `sk`, put on the panel's socket."""
        dev = next(iter(self.srv.panels))
        f = odc.sign_command(sk, odc.command_body(dev, bytes.fromhex(self.rec().sess), n, c, a_))
        return await self.injected_ack(f"{c} from {what}", f, odc.key_id(bytes(sk.verify_key)))

    async def landing_steps(self, cmd):
        """The landing at the firmware's level (5.7 step 3): each of its
        failures (on purpose, `land_fail`) leaves the card as it was and the
        add dropped or kept as the state table says; another key's add and
        part while it lands; its key removed mid-landing."""
        import hashlib
        import nacl.signing
        stem = "rotozoom"
        src, psb, e = self.published(stem)
        gone = lambda r: r and r.get("err")  # noqa: E731

        async def landing(id_, fail=None, hold=None):
            r, last = await self._all_but_last(cmd, self.add_args(stem, src, psb, e, id_), src, psb)
            if fail:
                code, _ = await self.http("POST", f"/api/test/clock?land_fail={fail}")
                self.expect(code == 200, f"land_fail={fail} set", f"{code}")
            if hold:
                await self.http("POST", f"/api/test/clock?land_hold={hold}")
                # (Its ack awaited by a task: the hold is the caller's to use.)
                return asyncio.create_task(cmd("formula-part", last))
            return await cmd("formula-part", last) if last else r

        async def clean():
            for x in (".psi", ".psb"):
                await self.http("DELETE", "/api/files" + urllib.parse.quote(f"/formulas/{stem}{x}"))

        # The task never made (the heap): kept; the same add again lands.
        r = await landing(60, fail="task")
        r2 = await self.send_add(cmd, self.add_args(stem, src, psb, e, 60), src, psb, parts=False)
        self.expect(gone(r) == "busy" and (r2 or {}).get("r") == {"done": True, "stem": stem} and await self._files(stem) == [200, 200],
                    "a landing's task not made (on purpose): busy, the add kept; the same add again lands", f"{json.dumps(r)} then {json.dumps(r2)}")
        await clean()
        # The card read back fails (a card pulled mid-landing): a card fault,
        # the add dropped, nothing on the card, no part file.
        for id_, fail, want, what in ((61, "card", "bad-arg", "the card read back fails (a card pulled mid-landing)"),
                                      (62, "rename1", "busy", "its first rename (the .psb) fails"),
                                      (63, "rename2", "busy", "its second rename (the .psi) fails: the .psb it renamed goes too")):
            r = await landing(id_, fail=fail)
            files = await self._files(stem)
            parts = await self.parts_of(id_)
            self.expect(gone(r) == want and files == [404, 404] and parts == [404, 404], f"a landing where {what}: {want}, the add dropped, nothing on the card, no part file",
                        f"{json.dumps(r)}, files {files}, parts {parts}")
        # A refill (a stale .psb) whose renames fail: the stale .psb kept
        # each time; then a clean refill puts the new one in.
        await self.http("POST", "/api/test/clock?date_fail=1")
        ahead = int(time.time()) + 7200
        await self.http("POST", f"/api/test/clock?unix={ahead}")

        async def back():
            await self.http("POST", f"/api/test/clock?unix={ahead - 7200}")
        mark = self.emu.mark()
        r = await self.send_add(cmd, self.add_args(stem, src, psb, e, 64), src, psb, between=back)
        await back()
        await self.seen(re.compile(rf"formula-add: landed as /formulas/{stem}\.psi"), mark)
        refill_rx = re.compile(rf"/formulas/{stem}\.psi is the signed source but its \.psb is not current")
        for id_, fail, what in ((65, "aside", "moving the stale .psb aside fails"), (66, "rename_in", "renaming the new .psb in fails (the stale one put back)")):
            mark = self.emu.mark()
            r = await landing(id_, fail=fail)
            refill = await self.seen(refill_rx, mark)
            _, got_b = await asyncio.to_thread(self._get_bytes, f"/formulas/{stem}.psb")
            _, got_i = await asyncio.to_thread(self._get_bytes, f"/formulas/{stem}.psi")
            parts = await self.parts_of(id_)
            self.expect(bool(refill) and gone(r) == "busy" and got_b == psb and got_i == src and parts == [404, 404],
                        f"a refill where {what}: busy, the stale .psb still in place, the source untouched, no part or aside file", f"refill {bool(refill)}, {json.dumps(r)}, parts {parts}")
        mark = self.emu.mark()
        r = await self.send_add(cmd, self.add_args(stem, src, psb, e, 67), src, psb)
        refill = await self.seen(refill_rx, mark)
        r2 = await self.send_add(cmd, self.add_args(stem, src, psb, e, 68), src, psb, parts=False)
        self.expect(bool(refill) and (r or {}).get("r") == {"done": True, "stem": stem} and (r2 or {}).get("r") == {"done": True, "stem": stem} and await self.parts_of(68) is None,
                    "...then a clean refill puts the new .psb in (the same add again: already there, nothing begun)", f"{json.dumps(r)} then {json.dumps(r2)}")
        await clean()
        # Another key's add and part while a landing holds (after its checks):
        # busy with retry_ms, nothing begun.
        mark_b = self.emu.mark()
        task = await landing(69, hold=10000)
        held = await self.seen(re.compile(r"clock-test: this landing holds its Formula"), mark_b)
        bs, bp, be = self.published("plasma")
        rb = await self.as_b("formula-add", self.add_args("plasma", bs, bp, be, 70))
        rbp = await self.as_b("formula-part", {"id": 69, "off": 0, "data": odc.b64url((src + psb)[:odc.ADD_MAX_PART])})
        r = await task
        for _ in range(10):
            if (r or {}).get("r", {}).get("done"):
                break
            await asyncio.sleep(4)
            r = await cmd("formula-add", self.add_args(stem, src, psb, e, 69))
        ok_b = all(x and x.get("err") == "busy" and isinstance(x.get("retry_ms"), int) for x in (rb, rbp))
        self.expect(bool(held) and ok_b and (r or {}).get("r") == {"done": True, "stem": stem} and await self.parts_of(70) is None,
                    "another key's add and part while a landing holds: busy with retry_ms, nothing begun; the landing lands", f"{json.dumps(rb)} {json.dumps(rbp)} then {json.dumps(r)}")
        await clean()
        # Throughput: the parts back to back, each sent on the last's ack (as
        # a page sends them): the worker turns often after a command, so
        # each ack comes within a few of its polls, not after its idle
        # second (an emulated second is about a third of one here).
        r = await self.send_add(cmd, self.add_args(stem, src, psb, e, 73), src, psb, parts=False)
        stream = src + psb
        mark_t = self.emu.mark()
        lat = []
        for off in range(0, len(stream), odc.ADD_MAX_PART):
            t0 = time.time()
            x = await cmd("formula-part", {"id": 73, "off": off, "data": odc.b64url(stream[off: off + odc.ADD_MAX_PART])})
            lat.append(time.time() - t0)
            if not (x and x.get("ok")):
                break
        mean = sum(lat) / max(1, len(lat))
        # (The panel's own clock: its log's milliseconds between the parts'
        # commands, whatever the host's speed.)
        at = [int(m.group(1)) for _, m in self.emu.find(re.compile(r"I \((\d+)\) opendmd_firmware::connect::dispatch: connect: command n=\d+ from 579bd3f6"), mark_t)]
        gaps = [b - a for a, b in zip(at, at[1:])]
        gap = sum(gaps) / max(1, len(gaps))
        self.report["part_cadence"] = {"parts": len(lat), "panel_gap_ms": round(gap), "panel_gap_max_ms": max(gaps or [0]), "wall_mean_ms": round(mean * 1000)}
        self.expect(x and (x.get("r") or {}).get("done") and gaps and gap < 500,
                    "throughput: parts sent back to back, each on the last's ack: the panel takes one every few hundred ms (not one an idle second)",
                    f"{len(lat)} parts, the panel's gap {gap:.0f} ms (max {max(gaps or [0])}), wall mean {mean * 1000:.0f} ms")
        await clean()
        # Its key removed mid-landing (key E): the landing ends as it would
        # (landed), the add gone with the key, no part file.
        self.key_e = nacl.signing.SigningKey(hashlib.sha256(b"emu-lane add key E").digest())
        r = await cmd("add-controller", {"pub": bytes(self.key_e.verify_key).hex(), "label": "landing E"})
        self.expect(r and r.get("ok"), "key E added for the landing's key removal", json.dumps(r))
        await asyncio.sleep(2.5)
        n_, r = 0, None
        for _ in range(10):
            n_ += 1
            r = await self.as_key(self.key_e, "formula-add", self.add_args(stem, src, psb, e, 71), n_, "key E")
            if not (r and r.get("err") in ("busy", "rate")):
                break
            await asyncio.sleep(3)
        stream = src + psb
        offs = list(range(0, len(stream), odc.ADD_MAX_PART))
        for off in offs[:-1]:
            n_ += 1
            await self.as_key(self.key_e, "formula-part", {"id": 71, "off": off, "data": odc.b64url(stream[off: off + odc.ADD_MAX_PART])}, n_, "key E")
        await self.http("POST", "/api/test/clock?land_hold=10000")
        mark = self.emu.mark()
        n_ += 1
        last = asyncio.create_task(self.as_key(self.key_e, "formula-part", {"id": 71, "off": offs[-1], "data": odc.b64url(stream[offs[-1]:])}, n_, "key E"))
        held = await self.seen(re.compile(r"clock-test: this landing holds its Formula"), mark)
        code, _ = await self.http("DELETE", f"/api/connect/controllers/{odc.key_id(bytes(self.key_e.verify_key)).hex()}")
        landed = await self.seen(re.compile(rf"formula-add: landed as /formulas/{stem}\.psi"), mark, timeout=60)
        last.cancel()
        _, got_i = await asyncio.to_thread(self._get_bytes, f"/formulas/{stem}.psi")
        parts = await self.parts_of(71)
        await asyncio.sleep(2.5)
        after = await self.send_add(cmd, self.add_args(stem, src, psb, e, 72), src, psb, parts=False)
        self.expect(bool(held) and code == 200 and bool(landed) and got_i == src and parts == [404, 404] and (after or {}).get("r", {}).get("done"),
                    "its key removed mid-landing: the landing ends (landed), the add gone with the key, no part file; the next add is not held up",
                    f"held {bool(held)}, DELETE {code}, landed {bool(landed)}, parts {parts}, then {json.dumps(after)}")
        await clean()

    async def flood(self, cmd, pe, psrc, ppsb):
        """Two keys (B and C) at their full command rate
        (4 a second each, the panel's 8) with well-formed adds whose
        signatures are garbage, for 60 s; a legitimate command from the
        lane's controller (a third key) every 10 s.
        The verify rates hold the verifies to what the lane counts; the heap
        stays above the shedding line, the session survives, the legitimate
        commands get through, the display's late frames stay at baseline."""
        import random
        rnd = random.Random(7)
        st = await self.status()
        sess0 = self.rec().sess
        m0 = st.get("deadline_misses") or 0
        await asyncio.sleep(60)
        m1 = (await self.status()).get("deadline_misses") or 0
        baseline = m1 - m0
        mark = self.emu.mark()
        said0 = len(self.srv.said)
        up0 = (await self.status()).get("uptime_secs") or 0
        v0 = ((await self.card_io()) or {}).get("verifies", 0)
        dev = next(iter(self.srv.panels))
        done = []
        t0 = time.time()
        i = 0
        next_legit = t0 + 5
        while time.time() - t0 < 60:
            garbage = odc.b64url(bytes(rnd.getrandbits(8) for _ in range(64)))
            self._c_n = getattr(self, "_c_n", 5 * 10**13) + 1
            f = odc.sign_command(self.key_c, odc.command_body(dev, bytes.fromhex(self.rec().sess), self._c_n, "formula-add", self.add_args("plasma", psrc, ppsb, pe, 1000 + i, sig=garbage)))
            await self.inject(f)
            await self.as_b("formula-add", self.add_args("plasma", psrc, ppsb, pe, 5000 + i, sig=garbage), wait=False)
            i += 1
            if time.time() >= next_legit:
                # A legitimate command from the lane's controller (a third
                # key), sent again on the panel's own `rate` as a page does.
                # (The panel's own command rate, met before the command's
                # signature is checked, is acked with no `n`: taken as its
                # answer, and again, as a page does.)
                r = None
                for _ in range(10):
                    r = await cmd("controllers", timeout=10, rate_unnumbered=True)
                    if r and r.get("err") != "rate":
                        break
                    await asyncio.sleep(0.3)
                done.append(r)
                next_legit += 10
            await asyncio.sleep(0.25)
        await asyncio.sleep(3)
        st2 = await self.status()
        m2 = st2.get("deadline_misses") or 0
        span = (st2.get("uptime_secs") or 0) - up0
        acks = [m for m in self.srv.said[said0:] if isinstance(m, dict) and m.get("t") == "ack"]
        errs = {}
        for m in acks:
            errs[m.get("err", "ok")] = errs.get(m.get("err", "ok"), 0) + 1
        verifies = range(((await self.card_io()) or {}).get("verifies", 0) - v0)
        nohead = self.emu.find(re.compile(r"gallery check\(s\) not run or not waited for"), mark)
        lows = [int(m.group(1)) for _, m in self.emu.find(re.compile(r"lowwatch: window low (\d+) B free"), mark)]
        lows += [int(m.group(1)) for _, m in self.emu.find(re.compile(r"heap low-water \d+ B -> (\d+) B"), mark)]
        low = min(lows) if lows else None
        ok_legit = sum(1 for d in done if isinstance(d, dict) and d.get("ok"))
        legit = done
        self.report["flood"] = {"emulated_s": span, "commands_sent": 2 * i, "acks": errs, "verifies": len(verifies), "no_room": len(nohead), "heap_low": low,
                                "late_frames_flood": m2 - m1, "late_frames_baseline_60s": baseline, "legit_ok": ok_legit, "legit_sent": len(legit)}
        # (The verify rates: per key one in 2 s with a burst of 2, per panel
        # one a second with a burst of 3: at most the flood's emulated
        # seconds plus 3 verifies.)
        self.expect(len(verifies) <= span + 4, "the flood: the verifies held to the panel's rate (one an emulated second, a burst of 3)", json.dumps(self.report["flood"]))
        self.expect(low is None or low >= 20 * 1024, "the flood: the heap above the shedding line (20 KB)", json.dumps(self.report["flood"]))
        self.expect(self.rec().sess == sess0 and ok_legit == len(legit), "the flood: the session survives, every legitimate command gets through", json.dumps(self.report["flood"]))
        self.expect(m2 - m1 <= baseline + 5, "the flood: the display's late frames at baseline (emulated)", json.dumps(self.report["flood"]))

    async def as_d(self, c, a_, n):
        """A command from key D (added for the restart's add), put on the
        panel's socket."""
        dev = next(iter(self.srv.panels))
        f = odc.sign_command(self.key_d, odc.command_body(dev, bytes.fromhex(self.rec().sess), n, c, a_))
        return await self.injected_ack(f"{c} from key D", f, odc.key_id(bytes(self.key_d.verify_key)))

    async def add_before_restart(self):
        """Key D (added now: the lane's controller has used its day's adds)
        starts an add and sends one part just before the planned restart (its
        parts, `added_after_restart`)."""
        import hashlib
        import nacl.signing
        self.key_d = nacl.signing.SigningKey(hashlib.sha256(b"emu-lane add key D").digest())
        dev = next(iter(self.srv.panels))
        f = odc.sign_command(test_key(), odc.command_body(dev, bytes.fromhex(self.rec().sess), 10**13 + 10, "add-controller",
                                                         {"pub": bytes(self.key_d.verify_key).hex(), "label": "restart D"}))
        r = await self.injected_ack("add-controller D", f, odc.key_id(bytes(test_key().verify_key)))
        self.expect(r and r.get("ok"), "key D added for the restart's add", json.dumps(r))
        await asyncio.sleep(2.5)
        s_, p_, e_ = self.published("tunnel")
        self._restart_add = (s_, p_)
        # (`busy` while the player's read-ahead holds the heap under the
        # verify's line, `rate` within the card-read rate: again, as a page
        # does.)
        n_ = 0
        for _ in range(10):
            n_ += 1
            r = await self.as_d("formula-add", self.add_args("tunnel", s_, p_, e_, 80), n_)
            if not (r and r.get("err") in ("busy", "rate")):
                break
            await asyncio.sleep(3)
        stream = s_ + p_
        offs = list(range(0, len(stream), odc.ADD_MAX_PART))
        oks = []
        for off in offs[:-1]:
            n_ += 1
            oks.append(await self.as_d("formula-part", {"id": 80, "off": off, "data": odc.b64url(stream[off: off + odc.ADD_MAX_PART])}, n_))
        # Its landing held between its two renames (the .psb in, the .psi
        # not yet), and the restart then: a power cut between them.
        await self.http("POST", "/api/test/clock?land_hold=10000&at=between")
        mark = self.emu.mark()
        n_ += 1
        self._restart_last = asyncio.create_task(self.as_d("formula-part", {"id": 80, "off": offs[-1], "data": odc.b64url(stream[offs[-1]:])}, n_))
        held = await self.seen(re.compile(r"clock-test: this landing holds its Formula"), mark)
        # (A landing that could not start, `busy` before its task (the
        # heap beside a GIF, a LAN transfer): the same add again, as a page
        # does, until it starts and holds.)
        for _ in range(8):
            if held:
                break
            done_ = await self._restart_last
            if not (done_ and done_.get("err") in ("busy", "rate")):
                break
            await asyncio.sleep(3)
            n_ += 1
            self._restart_last = asyncio.create_task(self.as_d("formula-add", self.add_args("tunnel", s_, p_, e_, 80), n_))
            held = await self.seen(re.compile(r"clock-test: this landing holds its Formula"), mark, timeout=10)
        self._cut_mark = mark
        # (Nothing read from the card meanwhile: the restart must come
        # inside the hold, and the heap is at its tightest during a landing.)
        self.expect(r and (r.get("r") or {}).get("next") == 0 and all(x and x.get("ok") for x in oks) and bool(held),
                    "an add's landing held between its renames (the .psb in, the .psi not yet) just before the restart", f"{json.dumps(r)}, held {bool(held)}")

    async def added_after_restart(self):
        """After a restart: the mount pass takes every added Formula as
        current (the .psb dated as its source, rift-patrol's with the clock
        stepped back mid-add): none prepared again, rift-patrol not tried
        (its compile is beyond the classic's heap), and it plays on the JIT."""
        summary = re.compile(r"formulas: \d+ on the card: (\d+) ready, (\d+) prepared now")

        async def passed():
            return bool(self.emu.find(summary, self._restart_mark))
        await self.wait("the mount pass's summary after the restart", passed, 900, every=3)
        mount = self.emu.find(summary, self._restart_mark)
        prepared = [m.group(1) for _, m in self.emu.find(re.compile(r"formulas: /formulas/(\S+)\.psi prepared for the panel"), self._restart_mark)]
        added = {"rift-patrol", "neon-city", "plasma", "fire-2", *getattr(self, "landed_small", [])}
        short = self.emu.find(re.compile(r"short of memory for .*rift-patrol"), self._restart_mark)
        self.expect(mount and not (added & set(prepared)) and not short, "after a restart the mount pass takes every added Formula as current (none prepared again; rift-patrol not tried)",
                    f"{mount[0][1].group(0) if mount else None}; prepared {prepared[:5]}")
        ok, kern, vm = await self._plays("/formulas/rift-patrol.psi")
        self.expect(ok and kern and not vm, "...and rift-patrol plays on the JIT after it", f"{kern} kernels, {vm} VM lines")
        # Key D's landing cut between its renames: after the restart no add is
        # held (a part: not-allowed); the boot pass removed the part files
        # and the .psb with no source (the card as before the add); the
        # same add again lands whole.
        self._restart_last.cancel()
        s_, p_ = self._restart_add
        r = await self.as_d("formula-part", {"id": 80, "off": 0, "data": odc.b64url((s_ + p_)[:odc.ADD_MAX_PART])}, 1)
        parts = await self.parts_of(80)
        files = await self._files("tunnel")
        swept = self.emu.find(re.compile(r"formulas: /formulas/tunnel\.psb has no source beside it: removed"), self._restart_mark)
        cut_in_time = not self.emu.find(re.compile(r"formula-add: landed as /formulas/tunnel\.psi"), self._cut_mark)
        self.expect(r and r.get("err") == "not-allowed" and parts == [404, 404] and files == [404, 404] and bool(swept) and cut_in_time,
                    "a power cut between a landing's renames: after the restart no add held, the part files and the lone .psb removed by the boot pass", f"{json.dumps(r)}, parts {parts}, files {files}, swept {bool(swept)}, restart inside the hold {cut_in_time}")
        e_ = self.sigs["tunnel"][0]
        n_, r = 1, None
        for _ in range(10):
            n_ += 1
            r = await self.as_d("formula-add", self.add_args("tunnel", s_, p_, e_, 81), n_)
            if not (r and r.get("err") in ("busy", "rate")):
                break
            await asyncio.sleep(3)
        stream = s_ + p_
        for off in range(0, len(stream), odc.ADD_MAX_PART):
            n_ += 1
            r = await self.as_d("formula-part", {"id": 81, "off": off, "data": odc.b64url(stream[off: off + odc.ADD_MAX_PART])}, n_)
        for _ in range(8):
            if not (r and r.get("err") == "busy"):
                break
            await asyncio.sleep(4)
            n_ += 1
            r = await self.as_d("formula-add", self.add_args("tunnel", s_, p_, e_, 81), n_)
        _, got_i = await asyncio.to_thread(self._get_bytes, "/formulas/tunnel.psi")
        _, got_b = await asyncio.to_thread(self._get_bytes, "/formulas/tunnel.psb")
        self.expect((r or {}).get("r") == {"done": True, "stem": "tunnel"} and got_i == s_ and got_b == p_, "...and the same add again repairs it: tunnel lands whole", json.dumps(r))
        code, _ = await self.http("DELETE", f"/api/connect/controllers/{odc.key_id(bytes(self.key_d.verify_key)).hex()}")
        self.expect(code == 200, "key D removed on the LAN", f"{code}")
        await asyncio.sleep(2)

    async def _plays(self, path, cmd=None):
        """Play `path` (by remote with `cmd`, else on the LAN); (ok, kernels
        built, VM-held lines) in the 12 s after."""
        # (Held on screen for the look: a JIT kernel waits for the heap a
        # moment after a heavy add, then is built a second later.)
        cfg = (await self.http("GET", "/api/config"))[1] or {}
        keep = {k: cfg.get(k) for k in ("dwell_min", "dwell_max") if cfg.get(k) is not None}
        await self.http("PUT", "/api/config", {"dwell_min": 40, "dwell_max": 40})
        mark = self.emu.mark()
        if cmd:
            await asyncio.sleep(1.2)
            r = await cmd("play", {"path": path})
            ok = bool(r and r.get("ok"))
        else:
            code, _ = await self.http("POST", "/api/play", {"path": path})
            ok = code == 200
        await asyncio.sleep(25)
        kern = self.emu.find(re.compile(r"formula: kernel of \d+ B"), mark)
        vm = self.emu.find(re.compile(r"formula: on the VM \("), mark)
        if keep:
            await self.http("PUT", "/api/config", keep)
        return ok, len(kern), len(vm)

    async def card_formulas(self, cmd):
        """`formulas`: the built-in Formulas and the card's that can play.
        Put on the card over the LAN: one ready (the host's `psi build`),
        one with no compiled file, one compiled for another player, one
        whose stem a remote play cannot name; only the first is listed,
        under its `name` line, and plays by remote."""
        psb = (Path(self.psb_dir) / "ramp.psb").read_bytes()
        src = (REPO / "tools" / "emu" / "offline" / "ramp.psi").read_bytes()
        files = {
            "/formulas/lane-ramp.psi": src, "/formulas/lane-ramp.psb": psb,
            "/formulas/lane-raw.psi": src,
            "/formulas/lane-old.psi": src, "/formulas/lane-old.psb": psb[:3] + bytes([psb[3] ^ 0x7f]) + psb[4:],
            "/formulas/Lane-Upper.psi": src, "/formulas/Lane-Upper.psb": psb,
            # A stray `.psr` (the retired remote-add format, on a test card)
            # is no file of the panel's: beside a mark (nothing plays) and
            # alone (not prepared), neither is listed or played.
            "/formulas/lane-mark.psi": src, "/formulas/lane-mark.psb": b"PSB\0" + bytes(8), "/formulas/lane-mark" + ".psr": psb,
            "/formulas/lane-psr.psi": src, "/formulas/lane-psr" + ".psr": psb,
        }
        codes = {}
        for path, data in files.items():
            codes[path] = await asyncio.to_thread(self._put_bytes, path, data)
        self.expect(all(c == 200 for c in codes.values()), "four card Formulas put on the card over the LAN", f"{codes}")
        try:
            await asyncio.sleep(5.5)
            r = await cmd("formulas")
            fr = (r or {}).get("r") or {}
            builtin, card = fr.get("builtin") or [], fr.get("card")
            self.expect(r and r.get("ok") and ["starfield", "Starfield"] in builtin and len(builtin) >= 5 and fr.get("more") is False,
                        "formulas: the built-in ones, [stem, name] from their compiled headers", json.dumps(fr)[:400])
            stems = [x[0] for x in card or []]
            self.expect(isinstance(card, list) and ["lane-ramp", "Offline ramp"] in card and not {"lane-raw", "lane-old", "Lane-Upper", "lane-upper", "lane-mark", "lane-psr"} & set(stems),
                        "formulas: the card's that can play, named by their name line; none with no compiled file (a stray .psr is none), another player's, or a stem remote play refuses",
                        json.dumps(card)[:400])
            self.report["formulas_bytes"] = len(json.dumps(fr))
            code, _ = await self.http("POST", "/api/play", {"path": "/formulas/lane-psr.psi"})
            raw, _ = await self.http("POST", "/api/play", {"path": "/formulas/lane-raw.psi"})
            self.expect(code == 404 and raw == 404, "red: a source with only a stray .psr beside it: not prepared (404), as one with no compiled file", f"{code}, no compiled file {raw}")
            # Its own rate: a second listing at once is `rate`; a page after a
            # stem lists only the stems after it; unknown arguments are bad-arg.
            r = await cmd("formulas")
            self.expect(r and r.get("err") == "rate" and 0 < (r.get("retry_ms") or 0) <= 5000, "formulas: a second listing within 5 s: rate, with its wait (retry_ms)", json.dumps(r))
            await asyncio.sleep(5.5)
            r = await cmd("formulas", {"after": "lane-ramp"})
            pg = (r or {}).get("r") or {}
            self.expect(r and r.get("ok") and pg.get("builtin") == [] and all(x[0] > "lane-ramp" for x in pg.get("card") or []),
                        "formulas after a stem: no built-in ones, only the card's after it", json.dumps(pg)[:300])
            await asyncio.sleep(1.2)
            r = await cmd("formulas", {"page": 2})
            self.expect(r and r.get("err") == "bad-arg", "red: formulas with an unknown argument: bad-arg", json.dumps(r))
            await asyncio.sleep(1.2)
            r = await cmd("play", {"path": "/formulas/lane-ramp.psi"})
            self.expect(r and r.get("ok"), "play a card Formula from the list: ack ok", json.dumps(r))
            await self.wait("the card Formula on screen", lambda: self._playing("/formulas/lane-ramp.psi"), 120, every=0.5)
            self.ok("play a card Formula: on screen")
            await asyncio.sleep(1.2)
            r = await cmd("play", {"path": "@formula:starfield"})
            self.expect(r and r.get("ok"), "back to a built-in Formula", json.dumps(r))
            await self.wait("the Formula on screen", lambda: self._playing("@formula:starfield"), 120, every=0.5)
        finally:
            for path in files:
                await self.http("DELETE", "/api/files" + urllib.parse.quote(path))
        await asyncio.sleep(5.5)
        r = await cmd("formulas")
        card = ((r or {}).get("r") or {}).get("card")
        self.expect(isinstance(card, list) and not any(x[0].startswith("lane-") for x in card), "formulas after the card's were deleted: gone from the list", json.dumps(card)[:300])

    async def _moved(self, o0):
        return ((await self.status()).get("now_playing") or {}).get("ordinal") != o0

    async def _playing(self, path):
        # On screen now, or opened since this lane last looked (the console: a
        # short play can be over between two status reads when the emulator
        # runs ahead of the wall clock).
        if ((await self.status()).get("now_playing") or {}).get("path") == path:
            return True
        start = getattr(self, "_play_mark", 0)
        return bool(self.emu.find(re.compile(r"\] " + re.escape(path) + r" <- "), start))

    async def _not_playing(self, path):
        p = ((await self.status()).get("now_playing") or {}).get("path")
        return p is not None and p != path

    async def _manifest(self, name):
        return name in ((await self.status()).get("manifest") or "")

    async def _new_record(self):
        return bool(self.srv.panels) and self.rec() and self.rec().panel is not None

    async def _info(self, f):
        return f(await self.connect_info())

    async def _said_n(self, t, start, n):
        return len(self.said(t, start)) >= n

    async def _dev_changed(self, dev):
        return bool(self.srv.panels) and dev not in self.srv.panels and self.rec() and self.rec().panel is not None

    async def _uptime_below(self, s):
        st = await self.status()
        return st.get("uptime_secs", 9999) < s and "connect" in st


async def serve_and_run(emu, logs, certs: Path, psb: Path, gallery: Path, no_adds: bool = False) -> Lane:
    from aiohttp import web

    srv = lane_server()
    runner = web.AppRunner(srv.app())
    await runner.setup()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(certs / "chain.pem", certs / "leaf.key")

    async def start_tls():
        srv.tls_site = web.TCPSite(runner, "10.0.2.2", 8443, ssl_context=ctx)
        await srv.tls_site.start()

    srv.start_tls = start_tls
    await start_tls()
    # The lookup's lane (`dns_lookups`): the looked-up address's port 443,
    # and the responder where esp32sim relays DNS.
    await web.TCPSite(runner, "10.0.2.2", 443, ssl_context=ctx).start()
    srv.dns = SlowDns()
    await asyncio.get_running_loop().create_datagram_endpoint(lambda: srv.dns, local_addr=(host_resolver(), 53))
    await web.TCPSite(runner, "127.0.0.1", CTL_PORT).start()
    lane = Lane(emu, srv, logs)
    lane.psb_dir = psb
    lane.gallery = gallery
    lane.no_adds = no_adds
    lane.sigs = json.loads((REPO / "opendmd-web" / "formulas" / "signatures.json").read_text())["formulas"]
    try:
        await lane.run()
    finally:
        await runner.cleanup()
    return lane


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "pubkey":
        print(bytes(test_key().verify_key).hex())
        return
    if len(sys.argv) > 2 and sys.argv[1] == "certs":
        make_certs(Path(sys.argv[2]))
        print(f"certs in {sys.argv[2]}: root.der (the image's test root), chain.pem + leaf.key (the server's)")
        return
    import api_lane

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", type=Path, required=True)
    ap.add_argument("--certs", type=Path, required=True)
    ap.add_argument("--card", type=Path, default=EMU_DIR / "card" / "sd.img")
    ap.add_argument("--psb", type=Path, required=True, help="the host's psi build of tools/emu/offline/ramp.psi, its directory")
    ap.add_argument("--gallery", type=Path, required=True, help="opendmd-gallery check --out's directory (make gallery-out): the published Formulas' bytes")
    ap.add_argument("--no-adds", action="store_true", help="an image without connect-formula-add: no abi/gk, adds not on the allow-list")
    ap.add_argument("--rom", type=Path)
    ap.add_argument("--seconds", type=int, default=7500, help="emulated seconds at most")
    ap.add_argument("--wall", type=int, default=12600, help="wall-clock limit (s)")
    a = ap.parse_args()
    sim = EMU_DIR / "src" / "target" / "release" / "esp32sim"
    rom = a.rom or next(iter(sorted(Path.home().glob(".espressif/tools/esp-rom-elfs/*/esp32_rev300_rom.elf"))[::-1]), None)
    for what, p in (("emulator (make emu-build)", sim), ("image", a.image), ("card (make emu-card)", a.card), ("rom", rom), ("certs", a.certs / "chain.pem"), ("compiled Formula (make emu-connect-psb)", a.psb / "ramp.psb")):
        if not p or not Path(p).exists():
            sys.exit(f"EMU_CONNECT_FAIL: missing {what}: {p}")
    seeded = api_lane.seeded_image(a.image, EMU_DIR / "connect" / "seed")
    if os.environ.get("CX_NETNS") != "1":
        if not shutil.which("unshare"):
            sys.exit("EMU_CONNECT_FAIL: no `unshare`: the lane runs in its own network namespace")
        os.execvpe("unshare", ["unshare", "--user", "--map-root-user", "--net", "--", sys.executable, __file__, *sys.argv[1:]], {**os.environ, "CX_NETNS": "1"})
    ip = shutil.which("ip") or next((p for p in ("/usr/sbin/ip", "/sbin/ip") if os.path.exists(p)), None)
    if not ip or subprocess.run([ip, "link", "set", "lo", "up"]).returncode != 0 or subprocess.run([ip, "addr", "add", "10.0.2.2/32", "dev", "lo"]).returncode != 0:
        sys.exit("EMU_CONNECT_FAIL: cannot set up the namespace's loopback (lo up, 10.0.2.2)")
    res = host_resolver()
    if not res.startswith("127.") and subprocess.run([ip, "addr", "add", f"{res}/32", "dev", "lo"]).returncode != 0:
        sys.exit(f"EMU_CONNECT_FAIL: cannot put the resolver's address {res} on the namespace's loopback")
    logs = EMU_DIR / "logs" / f"connect-{time.strftime('%Y%m%d-%H%M%S')}"
    logs.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    cmd = [*api_lane.machine(sim, "esp32", seeded, rom, ["--sd", str(a.card)]),
           "--max-seconds", str(a.seconds), "--console", "uart0",
           "--wifi", api_lane.WIFI, "--net", "nat", "--hostfwd", f"tcp:127.0.0.1:{PORT}-:80", "--no-dump"]
    emu = api_lane.Emulator(cmd, env, logs / "console.log", FAIL, "connect")
    emu.start()
    timer = threading.Timer(a.wall, emu.kill)
    timer.daemon = True
    timer.start()
    t0 = time.time()
    code = 0
    lane = None
    try:
        lane = asyncio.run(serve_and_run(emu, logs, a.certs, a.psb, a.gallery, a.no_adds))
        print(f"EMU_CONNECT_OK ({len(lane.passes)} checks, {time.time() - t0:.0f} s wall)", flush=True)
    except (Fail, api_lane.LaneFail, Exception) as e:  # noqa: BLE001
        print(f"EMU_CONNECT_FAIL: {e}\n--- console tail:\n{emu.tail(25)}", flush=True)
        code = 1
    finally:
        if lane is not None:
            (logs / "report.json").write_text(json.dumps({"passes": lane.passes, **lane.report}, indent=1) + "\n")
        print(f"console {logs / 'console.log'}", flush=True)
        emu.kill()
    sys.exit(code)


if __name__ == "__main__":
    main()
