# /// script
# requires-python = ">=3.11"
# dependencies = ["pynacl==1.5.0", "aiohttp==3.12.15"]
# ///
"""Add gallery Formulas to a panel by remote (`formula-add`, `formula-part`;
docs/connect-protocol.md 5.7), as the gallery's Add to panel does, for the
board tests of a `connect-formula-add` image; and the red cases a panel must
refuse.

    # a board: its LAN for the pairing window and the controller's removal,
    # the relay for everything else (an API key, if the panel has one, from
    # $OPENDMD_API_KEY or --key-env; never on the command line, never printed)
    uv run tools/connect/fadd-send.py --lan http://<panel> --server https://connect.opendmd.dev --first 5
    uv run tools/connect/fadd-send.py --lan ... --server ... --only plasma,fire --resume-test --red all
    # no device: the mock server and mock panel in this process
    uv run tools/connect/fadd-send.py --mock --first 5 --red all

What it does: pairs a fresh controller (label `fadd-send`) through a LAN
pairing window (`POST /api/connect/pair`, then `/v1/find`, a guest and
`pair` with the window's HMAC), attaches, asks `formulas` (prints `abi`
and `gk`), and for each Formula takes the bytes from `make gallery-out`
(target/gallery-out/<slug>.psi, .psb, or .abi<N>.psb for an older panel) and the entry of
opendmd-web/formulas/signatures.json with `kid` in `gk` and `abi` the
panel's. Each add: `formula-add`, then 384-byte parts (source, then
compiled file), every reply checked (each `next` the part's end, strictly
increasing, within the stream; the end `{done, stem}` with the stem the
slug or slug-2 ... slug-9), with its timings. `rate` and `busy` are waited
out and tried again (a bounded number of times; a `rate` with `retry_ms`
waits exactly that); `quota` stops the run and says which limit by its
`why` (day, panel-day, card-full, names). A Formula over the panel's limits
(32,768 bytes of source, 8,192 compiled: none in the gallery now) is
skipped unless --force-too-big, which expects `too-big`; the red case
`too-big` sends a signed Formula's add with its source size past the limit
on purpose.

The controller is removed at the end whatever happens (Ctrl-C, SIGTERM and
SIGHUP included): `DELETE /api/connect/controllers/<k>` on the LAN, as the
device probes do, tried 4 times (0.5, 1, 2 s apart) until `GET
/api/connect` no longer lists it. If it is still there the run exits 2
and prints how to remove it by hand (the curl, the API key as
$OPENDMD_API_KEY only; the web app's Settings > Remote control). Nothing
secret is printed: not the pairing secret, the controller's key, or the
API key.

Exit status: 0 everything asked passed; 1 a FAIL; 2 a setup error, or
the controller not removed; 3 stopped on `quota` (nothing failed);
130 Ctrl-C, 143 SIGTERM, 129 SIGHUP (after the removal).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
import urllib.error
from dataclasses import dataclass
from pathlib import Path

import aiohttp

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "tools" / "connect-device"))

import odc  # noqa: E402
from roundtrip import Controller  # noqa: E402

LABEL = "fadd-send"
# Between two formula-adds that read the card or verify: the card-read rate
# (one per key in 2 s) and the verify rate (one per key in 2 s, burst 2).
SPACE_S = 2.2
# The controller's removal at the end: tries, and the first wait between
# them (doubling: 0.5, 1, 2 s).
REMOVE_TRIES = 4
REMOVE_BACKOFF_S = 0.5
RED_NAMES = ("garbage-sig", "other-stem", "wrong-abi", "unknown-kid", "rev-zero", "too-big", "tampered-part")
# `quota`'s `why` (docs/connect-protocol.md 5.7), in words.
LIMITS = {
    "day": f"the per-key day limit: {odc.ADD_DAY_ADDS} adds started (or as many \"already there\" answers) per controller key per day of the panel's uptime (in RAM: a restart resets it)",
    "panel-day": f"the per-panel day limit: {odc.ADD_PANEL_DAY_ADDS} adds started (or as many \"already there\" answers) per day of uptime, all keys together (in RAM: a restart resets it)",
    "card-full": f"the card is full: {odc.ADD_MAX_FORMULAS} Formulas in /formulas/ (every .psi counts, listed or not)",
    "names": "no free stem: <slug> and <slug>-2 ... <slug>-9 are all taken by other Formulas",
}


def rate_wait(r, default: float) -> float:
    """How long a `rate` says to wait (its `retry_ms`, a little over), else `default`."""
    ms = (r or {}).get("retry_ms")
    return ms / 1000 + 0.05 if odc.is_int(ms) and ms >= 0 else default


# --- The panel's LAN side (pairing and removal) ---------------------------------


class LanSeam:
    """A board's LAN routes (firmware/src/connect/api.rs), through devlib's
    Panel (the API key as a Bearer header)."""

    def __init__(self, base: str, key: str | None):
        from devlib import Panel
        self.p = Panel(base, key, timeout=10.0)
        self.lan = self.p.base

    def _req(self, method, path):
        try:
            return self.p._req(method, path)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:200]
            raise RuntimeError(f"{method} {path}: {e.code} {body.strip()}") from None

    async def open_pairing(self) -> str:
        r = await asyncio.to_thread(self._req, "POST", "/api/connect/pair")
        link = (r or {}).get("link", "")
        if "#" not in link:
            raise RuntimeError("POST /api/connect/pair gave no link")
        return link.split("#", 1)[1]

    async def close_pairing(self):
        await asyncio.to_thread(self._req, "DELETE", "/api/connect/pair")

    async def controllers(self) -> list[str]:
        r = await asyncio.to_thread(self._req, "GET", "/api/connect")
        return [c.get("k") for c in (r or {}).get("controllers") or []]

    async def remove(self, k: str) -> str:
        # (Blocking on purpose: it runs in `finally`, Ctrl-C included.)
        return self.remove_now(k)

    def remove_now(self, k: str) -> str:
        try:
            self.p._req("DELETE", f"/api/connect/controllers/{k}")
            return "removed"
        except urllib.error.HTTPError as e:
            return "not there (404)" if e.code == 404 else f"failed ({e.code})"
        except Exception as e:  # noqa: BLE001
            return f"failed ({type(e).__name__})"


class MockSeam:
    """The mock panel's stand-ins for the same routes. `need`: the API key the
    mock panel asks for (None: it has none), checked against `key` (the one
    the sender has) on every route, as a board's Bearer check; a mismatch is
    a 401. `remove_fails`: the next so many removals fail (503)."""

    lan = "http://<mock-panel>"

    def __init__(self, panel, key: str | None = None, need: str | None = None):
        self.panel = panel
        self.key, self.need = key, need
        self.authed = 0  # (routes that passed the key check with a key: the test's proof the key was used)
        self.remove_fails = 0
        self.secrets: list[str] = []  # (the test checks none is printed)

    def _auth(self, method, path):
        if self.need is not None:
            if self.key != self.need:
                raise RuntimeError(f"{method} {path}: 401 the API key is missing or wrong")
            self.authed += 1

    async def open_pairing(self) -> str:
        self._auth("POST", "/api/connect/pair")
        s = await self.panel.open_pairing()
        self.secrets.append(s)
        return s

    async def close_pairing(self):
        self._auth("DELETE", "/api/connect/pair")
        self.panel.window = None

    async def controllers(self) -> list[str]:
        self._auth("GET", "/api/connect")
        return [k.hex() for k in self.panel.keys]

    def remove_now(self, k: str) -> str:
        try:
            self._auth("DELETE", f"/api/connect/controllers/{k}")
        except RuntimeError:
            return "failed (401)"
        if self.remove_fails > 0:
            self.remove_fails -= 1
            return "failed (503)"
        kb = bytes.fromhex(k)
        if kb not in self.panel.keys:
            return "not there (404)"
        self.panel.keys.pop(kb)
        if self.panel.add and self.panel.add["k"] == kb:
            self.panel.add = None  # (as the firmware's forget_key)
        return "removed"

    async def remove(self, k: str) -> str:
        how = self.remove_now(k)
        if how == "removed":
            try:
                await self.panel.send_keys()  # (the relay learns the list, as from a board)
            except Exception:  # noqa: BLE001
                pass
        return how


# --- The Formulas -----------------------------------------------------------------


@dataclass
class Formula:
    slug: str
    src: bytes
    psb: bytes
    e: dict  # its signatures.json entry

    @property
    def stream(self) -> bytes:
        return self.src + self.psb

    def parts(self) -> int:
        return -(-len(self.stream) // odc.ADD_MAX_PART)

    def args(self, id_: int, **over) -> dict:
        a = {"id": id_, "stem": self.slug, "kid": self.e["kid"], "abi": self.e["abi"], "rev": self.e["rev"],
             "sig": odc.b64url(bytes.fromhex(self.e["sig"])), "src_size": len(self.src), "src_sha256": hashlib.sha256(self.src).hexdigest(),
             "psb_size": len(self.psb), "psb_sha256": hashlib.sha256(self.psb).hexdigest()}
        a.update(over)
        return a

    def too_big(self) -> bool:
        return len(self.src) > odc.ADD_MAX_SOURCE or len(self.psb) > odc.ADD_MAX_PSB


def load_formulas(gallery: Path, sigs_path: Path, abi: int, gk: list[int], say) -> dict[str, Formula]:
    """Every signed Formula gallery-out has, with an entry this panel takes
    (kid in gk, its abi; the highest rev), checked locally first."""
    sigs = json.loads(sigs_path.read_text())["formulas"]
    pubs = odc.gallery_keys()
    out = {}
    for p in sorted(gallery.glob("*.psi")):
        slug = p.stem
        # (gallery-out: <slug>.psb for the newest format, <slug>.abi<N>.psb for an older one's.)
        psb = next((q for q in (p.with_suffix(".psb"), gallery / f"{slug}.abi{abi}.psb") if q.exists() and q.read_bytes()[3:4] == bytes([abi])), p.with_suffix(".abi-none"))
        es = [e for e in sigs.get(slug, []) if e.get("kid") in gk and e.get("abi") == abi]
        if not psb.exists() or not es:
            continue
        e = max(es, key=lambda x: x["rev"])
        f = Formula(slug, p.read_bytes(), psb.read_bytes(), e)
        if (len(f.src), hashlib.sha256(f.src).hexdigest(), len(f.psb), hashlib.sha256(f.psb).hexdigest()) != (e["src_len"], e["src_sha256"], e["psb_len"], e["psb_sha256"]):
            say(f"  note: {slug}: gallery-out's bytes are not the signed ones (stale? make gallery-out): left out")
            continue
        if e["kid"] in pubs and not f.too_big():
            try:
                odc.gallery_check(odc.add_args(f.args(1)), keys=pubs, abi=abi)
            except odc.Bad:
                say(f"  note: {slug}: its signature does not verify here against firmware/keys/gallery.pub: left out")
                continue
        out[slug] = f
    return out


def stem_ok_for(slug: str, stem) -> bool:
    return isinstance(stem, str) and (stem == slug or stem in {f"{slug[:odc.ADD_MAX_STEM - 2]}-{i}" for i in range(2, 10)})


def new_id() -> int:
    return int.from_bytes(os.urandom(4), "big") or 1


# --- The sender -------------------------------------------------------------------


class Sender:
    def __init__(self, http, server: str, seam, say=print, timeout: float = 10.0, retries: int = 6, space: float = SPACE_S):
        self.http, self.server, self.seam, self.say = http, server.rstrip("/"), seam, say
        self.timeout, self.retries, self.space = timeout, retries, space
        self.ctl: Controller | None = None
        self.dev: bytes | None = None
        self.paired = False
        self.last_add = 0.0
        self.started = 0  # adds this key started (next: 0)
        self.abi = self.gk = None
        self.card: list[str] = []

    # Pairing, attach --------------------------------------------------------
    async def pair(self):
        secret = await self.seam.open_pairing()
        pid = odc.pair_id(secret).hex()
        found = None
        for _ in range(20):
            async with self.http.post(f"{self.server}/v1/find", data=odc.dumps({"pair_id": pid})) as r:
                if r.status == 200:
                    found = odc.parse_dev((await r.json())["dev"])
                    break
            await asyncio.sleep(0.5)
        if found is None:
            raise RuntimeError("the relay does not know the pairing window (/v1/find): is Remote control on and online?")
        self.dev = found
        self.ctl = ctl = Controller(self.server, found, LABEL)
        ws = await ctl.connect(self.http)
        if await ctl.until("challenge", timeout=self.timeout) is None:
            raise RuntimeError("no challenge from the relay")
        await ws.send_str(odc.dumps({"t": "guest", "pair_id": pid}))
        if await ctl.until("guest-ok", timeout=self.timeout) is None:
            raise RuntimeError("the relay refused the guest")
        await ws.send_str(odc.dumps({"t": "pair", "pub": ctl.pub.hex(), "label": LABEL, "mac": odc.pair_mac(secret, found, ctl.pub, LABEL.encode()).hex()}))
        self.paired = True  # (from here on its removal is tried, whatever the answer)
        p = await ctl.until("paired", timeout=max(self.timeout, 20.0))
        await ws.close()
        if not p or p.get("k") != ctl.k.hex():
            raise RuntimeError(f"pairing failed: {p.get('err') if p else 'no answer'}")
        if odc.unhex(p.get("mac2"), 32) != odc.paired_mac(secret, found, ctl.pub):
            raise RuntimeError("pairing: mac2 does not prove the panel saw the secret")
        self.say(f"paired as {LABEL} (key id {ctl.k.hex()})")

    async def attach(self):
        for i in range(8):
            at = await self.ctl.attach(self.http)
            if at and at.get("online"):
                return at
            await asyncio.sleep(1.0 + i)
        raise RuntimeError("attach failed (panel offline, or the relay does not know the key yet)")

    async def remove(self, tries: int = REMOVE_TRIES, backoff: float = REMOVE_BACKOFF_S) -> str:
        """The LAN removal, tried `tries` times (waits `backoff`, doubling,
        between them) until the list no longer has the key. `self.removed`:
        it is gone (checked on the list)."""
        self.removed = False
        if not self.paired or self.ctl is None:
            self.removed = True
            return "nothing to remove"
        try:
            if self.ctl.ws is not None and not self.ctl.ws.closed:
                await self.ctl.ws.close()
        except Exception:  # noqa: BLE001
            pass
        k = self.ctl.k.hex()
        hows, left = [], None
        for i in range(tries):
            if i:
                await asyncio.sleep(backoff * 2 ** (i - 1))
            try:
                how = await self.seam.remove(k)
            except Exception as e:  # noqa: BLE001
                how = f"failed ({type(e).__name__})"
            try:
                left = k in await self.seam.controllers()
            except Exception:  # noqa: BLE001
                left = None
            hows.append(how)
            if left is False:
                self.removed = True
                break
        tried = f" after {len(hows)} tries ({', '.join(hows)})" if len(hows) > 1 else ""
        if self.removed:
            return f"{hows[-1]}; not listed any more{tried}"
        return f"NOT removed{tried or ' (' + hows[-1] + ')'}; {'still listed' if left else 'the list could not be read'}"

    # Commands ------------------------------------------------------------------
    async def cmd(self, c, a=None, timeout=None):
        """The ack (None: none in time); `self.rtt_ms` its round trip from
        the frame's send (after the controller's own pacing)."""
        f = self.ctl.frame(c, a)
        await self.ctl.send(f)
        t = time.monotonic()
        r = await self.ctl.until("ack", lambda m, n=self.ctl.n: m.get("n", n) == n, timeout=timeout or self.timeout)
        self.rtt_ms = (time.monotonic() - t) * 1000
        return r

    async def formulas(self):
        """Every page of `formulas` (8 at most); `rate` waited out."""
        card, after, first = [], None, None
        for _ in range(8):
            for i in range(4):
                r = await self.cmd("formulas", {"after": after} if after else None)
                if r and r.get("err") == "rate":
                    await asyncio.sleep(rate_wait(r, 5.2))
                    continue
                break
            if not r or not r.get("ok"):
                raise RuntimeError(f"formulas: {r.get('err') if r else 'no answer'}")
            fr = r.get("r") or {}
            first = first or fr
            card += [s for s, _ in fr.get("card") or []]
            if not fr.get("more"):
                break
            after = fr.get("next") or after
            if not fr.get("next"):
                await asyncio.sleep(1)
        self.abi, self.gk, self.card = first.get("abi"), first.get("gk"), card
        return first, card

    async def _spaced_add(self, a, timeout=None):
        wait = self.last_add + self.space - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        r = await self.cmd("formula-add", a, timeout)
        self.last_add = time.monotonic()
        return r, self.rtt_ms

    # One add ---------------------------------------------------------------------
    async def add(self, f: Formula, id_=None, tamper_at=None, stop_after_parts=None):
        """One Formula: a dict (status landed / there / err / stopped, the
        timings, retries, checks that failed)."""
        a = f.args(id_ or new_id())
        stream, total = f.stream, len(f.stream)
        res = {"slug": f.slug, "id": a["id"], "parts": 0, "retries": 0, "resyncs": 0, "problems": [], "bytes": total}
        t0 = time.monotonic()
        off, prev, tries = None, -1, 0

        def fail(why):
            res["problems"].append(why)

        while True:
            if off is None:
                r, ms = await self._spaced_add(a)
                res.setdefault("ack_ms", round(ms))
                err = (r or {}).get("err") if r else "no-answer"
                if err in ("rate", "busy") and tries < self.retries:
                    tries += 1
                    res["retries"] += 1
                    # (A `busy` with `retry_ms`: a landing under way.)
                    await asyncio.sleep(rate_wait(r, SPACE_S if err == "rate" else 1.5 * tries))
                    continue
                if err:
                    res.update(status="err", err=err)
                    if (r or {}).get("why"):
                        res["why"] = r["why"]
                    break
                rr = r.get("r") or {}
                if rr.get("done"):
                    res.update(status="there" if res["parts"] == 0 else "landed", stem=rr.get("stem"))
                    if not stem_ok_for(f.slug, rr.get("stem")):
                        fail(f"done stem {rr.get('stem')!r} is not {f.slug} or {f.slug}-2..-9")
                    break
                nxt = rr.get("next")
                if not odc.is_int(nxt) or not 0 <= nxt < total:
                    fail(f"formula-add next {nxt!r} outside the stream (0..{total - 1})")
                    res.update(status="err", err="bad-next")
                    break
                if nxt == 0 and res["parts"] == 0 and res["resyncs"] == 0:
                    self.started += 1
                elif res["parts"]:
                    res["resyncs"] += 1
                off = prev = nxt
                tries = 0
                continue
            if stop_after_parts is not None and res["parts"] >= stop_after_parts:
                res.update(status="stopped", next=off)
                break
            d = bytearray(stream[off: off + odc.ADD_MAX_PART])
            if tamper_at is not None and off <= tamper_at < off + len(d):
                d[tamper_at - off] ^= 0x01
            r = await self.cmd("formula-part", {"id": a["id"], "off": off, "data": odc.b64url(bytes(d))}, timeout=max(self.timeout, 15.0))
            err = (r or {}).get("err") if r else "no-answer"
            if err == "not-allowed" and (r or {}).get("why") == odc.ADD_GAVE_WAY and tries < self.retries:
                # (The add gave way to another key's after a minute with no
                # part: its formula-add again starts it afresh, from 0.)
                tries += 1
                res["retries"] += 1
                res["gave_way"] = res.get("gave_way", 0) + 1
                off = None
                continue
            if err in ("rate", "busy", "no-answer") and tries < self.retries:
                tries += 1
                res["retries"] += 1
                await asyncio.sleep(0.6 * tries)
                if err != "rate":
                    off = None  # (busy or lost: the same formula-add says where it is)
                continue
            if err:
                res.update(status="err", err=err, at=off, last_part=off + len(d) == total)
                break
            res["parts"] += 1
            tries = 0
            self.say(".", end="", flush=True)
            rr = r.get("r") or {}
            if rr.get("done"):
                if off + len(d) != total:
                    fail(f"done after the part at {off}, before the stream's end ({total})")
                res.update(status="landed", stem=rr.get("stem"))
                if not stem_ok_for(f.slug, rr.get("stem")):
                    fail(f"done stem {rr.get('stem')!r} is not {f.slug} or {f.slug}-2..-9")
                break
            nxt = rr.get("next")
            if not odc.is_int(nxt) or nxt != off + len(d) or nxt <= prev or nxt >= total:
                fail(f"part at {off} ({len(d)} B): next {nxt!r}, want {off + len(d)} (< {total}, > {prev})")
                res.update(status="err", err="bad-next")
                break
            off = prev = nxt
        res["total_ms"] = round((time.monotonic() - t0) * 1000)
        return res


def describe(res) -> str:
    s = f"{res['slug']}: "
    if res["status"] in ("landed", "there"):
        s += ("landed as " if res["status"] == "landed" else "already there as ") + str(res.get("stem"))
    elif res["status"] == "stopped":
        s += f"stopped at {res.get('next')} (on purpose)"
    else:
        s += f"refused {res.get('err')}" + (f" at offset {res['at']}" if "at" in res else "")
    s += f"; ack {res.get('ack_ms', '-')} ms, {res['parts']} parts, {res['bytes']} B, total {res['total_ms']} ms"
    if res["retries"] or res["resyncs"]:
        s += f", {res['retries']} retries, {res['resyncs']} resyncs"
    for p in res["problems"]:
        s += f"\n    FAIL: {p}"
    return s


def by_hand(lan: str, k: str, key_env: str) -> str:
    """How to remove controller `k` by hand (the API key as the variable's
    name only: never its value)."""
    return (f"REMOVE IT BY HAND: controller {LABEL} (key id {k}) is still on the panel. Either\n"
            f"  curl -fsS -X DELETE -H \"Authorization: Bearer ${key_env}\" {lan}/api/connect/controllers/{k}\n"
            f"  (leave out the -H if the panel has no API key), or in the panel's web app: {lan}/#settings/remote,\n"
            f"  the linked devices: Remove beside \"{LABEL}\" (docs/api.md, Remote control).")


def quota_limit(sender: Sender, res) -> str:
    """Which limit: the panel's `why`, else (an older panel) a guess."""
    why = (res or {}).get("why")
    if why in LIMITS:
        return f"{why}: {LIMITS[why]}"
    if sender.started >= odc.ADD_DAY_ADDS:
        return LIMITS["day"]
    if len(sender.card) >= odc.ADD_MAX_FORMULAS:
        return LIMITS["card-full"]
    return f"{LIMITS['panel-day']} (this key started {sender.started}); or {LIMITS['names']}"


# --- The run ------------------------------------------------------------------------


async def run(opts, http, server: str, seam, say=print) -> tuple[int, dict]:
    """Everything after the setup: (exit status, a report for tests)."""
    s = Sender(http, server, seam, say, timeout=opts.timeout, retries=opts.retries, space=opts.space)
    rep = {"adds": [], "red": {}, "resume": None, "fails": 0, "quota": None, "skipped": []}
    status = 0
    try:
        await s.pair()
        rep["k"] = s.ctl.k.hex()
        await s.attach()
        first, card = await s.formulas()
        say(f"formulas: abi {first.get('abi')}, gk {first.get('gk')}; {len(first.get('builtin') or [])} built in, {len(card)} on the card")
        if first.get("abi") is None or not first.get("gk"):
            say("this panel's formulas has no abi/gk: not a connect-formula-add build (every release answers formula-add not-allowed)")
            return 2, rep
        fs = load_formulas(Path(opts.gallery_out), Path(opts.signatures), first["abi"], first["gk"], say)
        if not fs:
            say(f"no signed Formula in {opts.gallery_out} for abi {first['abi']} and keys {first['gk']} (make gallery-out?)")
            return 2, rep
        chosen = list(fs) if opts.all else (list(fs)[: opts.first] if opts.first else [x for x in (opts.only or "").split(",") if x])
        unknown = [x for x in chosen if x not in fs]
        if unknown:
            say(f"no signed Formula named {', '.join(unknown)} (have: {', '.join(fs)})")
            return 2, rep

        if len([x for x in chosen if not fs[x].too_big()]) > odc.ADD_DAY_ADDS:
            say(f"note: {len(chosen)} Formulas asked: a key may start {odc.ADD_DAY_ADDS} adds a day of the panel's uptime and the panel {odc.ADD_PANEL_DAY_ADDS} in all; expect quota past them")
        for slug in chosen:
            f = fs[slug]
            if f.too_big() and not opts.force_too_big:
                note = f"{slug}: skipped: its source is {len(f.src)} B (the panel takes at most {odc.ADD_MAX_SOURCE}) / compiled {len(f.psb)} B (at most {odc.ADD_MAX_PSB}); --force-too-big sends it, expecting too-big"
                say(note)
                rep["skipped"].append(slug)
                continue
            say(f"{slug} ({f.parts()} parts) ", end="", flush=True)
            res = await s.add(f)
            say("")
            say("  " + describe(res))
            rep["adds"].append(res)
            if f.too_big():
                ok = res.get("err") == "too-big"
                say(f"  {'PASS' if ok else 'FAIL'} {slug} over the limits: too-big ({res.get('err') or res['status']})")
                rep["fails"] += not ok
                continue
            if res["status"] == "err" and res.get("err") == "quota":
                rep["quota"] = quota_limit(s, res)
                say(f"STOPPED on quota: likely {rep['quota']}")
                status = 3
                break
            if res["problems"] or res["status"] not in ("landed", "there"):
                rep["fails"] += 1

        if opts.resume_test and status != 3:
            rep["resume"] = await resume_test(s, fs, opts, say)
            rep["fails"] += not rep["resume"]["pass"]
        if opts.red and status != 3:
            names = RED_NAMES if opts.red == "all" else opts.red.split(",")
            for name in names:
                if name not in RED_NAMES:
                    say(f"no red case {name!r} (have: {', '.join(RED_NAMES)}, all)")
                    return 2, rep
            for name in names:
                ok, got = await red_case(s, fs, name, say)
                rep["red"][name] = (ok, got)
                rep["fails"] += not ok
                say(f"{'PASS' if ok else 'FAIL'} red {name}: {got}")
                if got == "quota":
                    rep["quota"] = quota_limit(s, None)
                    say(f"STOPPED on quota: likely {rep['quota']}")
                    status = 3
                    break
    except (RuntimeError, aiohttp.ClientError, asyncio.TimeoutError) as e:
        say(f"\nerror: {e}")
        rep["error"] = str(e)
        status = 2
    finally:
        try:
            if s.paired:
                say(f"controller {LABEL}: {await s.remove()}")
                if not s.removed:
                    say(by_hand(getattr(seam, "lan", "http://<panel>"), s.ctl.k.hex(), opts.key_env))
            else:
                try:
                    await seam.close_pairing()
                except Exception:  # noqa: BLE001
                    pass
        except BaseException:
            # (A second Ctrl-C while removing: the blocking removal again.)
            if s.ctl is not None and s.paired:
                say(f"controller {LABEL}: {seam.remove_now(s.ctl.k.hex())}")
            raise
    rep["removed"] = getattr(s, "removed", False)
    rep["_sender"] = s  # (for the test: never printed)
    landed = [r for r in rep["adds"] if r["status"] == "landed"]
    there = [r for r in rep["adds"] if r["status"] == "there"]
    say(f"FADD-SEND: {len(landed)} landed, {len(there)} already there, {len(rep['skipped'])} skipped, "
        f"red {sum(1 for v in rep['red'].values() if v[0])}/{len(rep['red'])}, {rep['fails']} failed"
        + (", resume " + ("PASS" if rep["resume"]["pass"] else "FAIL") if rep["resume"] else ""))
    if status == 0 and rep["fails"]:
        status = 1
    if s.paired and not rep["removed"]:
        status = 2  # (a controller left on the panel is never a pass)
        say(f"FADD-SEND ERROR: the controller {LABEL} could not be removed (see REMOVE IT BY HAND above)")
    say("FADD-SEND " + {0: "PASS", 1: "FAIL", 2: "ERROR", 3: "STOPPED (quota)"}[status])
    return status, rep


def fresh(s: Sender, fs: dict[str, Formula], min_parts=2, exclude=()) -> Formula | None:
    """A Formula not on the card (nor under -2..-9), of at least `min_parts`
    parts, within the limits (the smallest such): for a case that must not
    find it there."""
    on = set(s.card)
    c = [f for f in fs.values() if f.parts() >= min_parts and not f.too_big() and f.slug not in exclude
         and not any(stem_ok_for(f.slug, x) for x in on)]
    return min(c, key=lambda f: (len(f.stream), f.slug)) if c else None


async def resume_test(s: Sender, fs, opts, say) -> dict:
    """Part of an add, the connection dropped, the same formula-add again:
    the panel answers the next offset; the rest lands; the same add once
    more answers done (a lost done)."""
    await s.formulas()
    f = fs.get(opts.resume_formula) if opts.resume_formula else fresh(s, fs, min_parts=3)
    if f is None:
        return {"pass": False, "why": "no Formula of 3 or more parts that is not on the card (--resume-formula)"}
    id_ = new_id()
    cut = max(1, f.parts() // 2)
    say(f"resume-test: {f.slug} ({f.parts()} parts), dropping after {cut} ", end="", flush=True)
    r1 = await s.add(f, id_=id_, stop_after_parts=cut)
    say("")
    want = r1.get("next")
    if r1["status"] != "stopped":
        return {"pass": False, "why": f"the first half: {describe(r1)}"}
    await s.ctl.ws.close()
    t = time.monotonic()
    await s.attach()
    say(f"  dropped and attached again in {round((time.monotonic() - t) * 1000)} ms")
    r, ms = await s._spaced_add(f.args(id_))
    got = ((r or {}).get("r") or {}).get("next")
    ok_next = got == want
    say(f"  {'PASS' if ok_next else 'FAIL'} the same formula-add again: next {got} (want {want}), ack {round(ms)} ms")
    r2 = await s.add(f, id_=id_)
    say("")
    say("  " + describe(r2))
    landed = r2["status"] == "landed" and not r2["problems"] and r2["parts"] == f.parts() - cut
    r3, _ = await s._spaced_add(f.args(id_))
    again = ((r3 or {}).get("r") or {})
    ok_again = again.get("done") is True and again.get("stem") == r2.get("stem")
    say(f"  {'PASS' if ok_again else 'FAIL'} once more after it landed: done {again.get('stem')} (a lost done)")
    return {"pass": ok_next and landed and ok_again, "formula": f.slug, "next": got, "want": want, "stem": r2.get("stem"), "second": r2}


async def red_case(s: Sender, fs, name: str, say) -> tuple[bool, str]:
    """One refusal: (pass, what came back)."""
    small = sorted((f for f in fs.values() if not f.too_big()), key=lambda f: (len(f.stream), f.slug))
    a_f, b_f = small[0], small[1]
    id_ = new_id()

    async def refused(a, want):
        r, ms = await s._spaced_add(a)
        got = (r or {}).get("err") if r else "no answer"
        if r and r.get("ok"):
            got = f"ok {r.get('r')}"
        return got == want, f"{got} (want {want}, {round(ms)} ms)"

    if name == "garbage-sig":
        # (Its S under the group order, so the panel runs the verify itself
        # rather than its cheap refusal: the verify's log lines are the board's.)
        g = bytearray(os.urandom(64))
        g[63] &= 0x0F
        return await refused(a_f.args(id_, sig=odc.b64url(bytes(g))), "not-allowed")
    if name == "other-stem":
        return await refused(b_f.args(id_, stem=a_f.slug), "not-allowed")
    if name == "wrong-abi":
        return await refused(a_f.args(id_, abi=(a_f.e["abi"] + 1) % 256), "not-allowed")
    if name == "unknown-kid":
        return await refused(a_f.args(id_, kid=(max(s.gk or [0]) + 1) % 256), "not-allowed")
    if name == "rev-zero":
        return await refused(a_f.args(id_, rev=0), "not-allowed")
    if name == "too-big":
        big = [f for f in fs.values() if f.too_big()]
        if not big:
            # (None in the gallery: a signed one's add with its source's
            # size past the limit, on purpose; refused on the size, before
            # the signature or the card.)
            return await refused(a_f.args(id_, src_size=odc.ADD_MAX_SOURCE + 1), "too-big")
        return await refused(big[0].args(id_), "too-big")
    if name == "tampered-part":
        await s.formulas()
        before = list(s.card)
        f = fresh(s, fs, min_parts=2)
        if f is None:
            return False, "no Formula of 2 or more parts that is not on the card"
        say(f"  tampered-part: {f.slug} ({f.parts()} parts), one byte flipped in the first part ", end="", flush=True)
        res = await s.add(f, tamper_at=5)
        say("")
        if res.get("err") == "quota":
            return False, "quota"
        ok_err = res["status"] == "err" and res.get("err") == "bad-arg" and res.get("last_part")
        r = await s.cmd("formula-part", {"id": res["id"], "off": 0, "data": odc.b64url(f.stream[:odc.ADD_MAX_PART])})
        stray = (r or {}).get("err")
        await s.formulas()
        new = [x for x in s.card if x not in before]
        ok = ok_err and stray == "not-allowed" and not new
        return ok, (f"{f.slug}: {res.get('err') or res['status']} on the {'last' if res.get('last_part') else 'part at ' + str(res.get('at'))} part "
                    f"(want bad-arg on the last); a part for it afterwards: {stray} (want not-allowed: nothing held); "
                    f"formulas lists {'nothing new' if not new else 'NEW ' + ','.join(new)}")
    raise ValueError(name)


# --- Setup -----------------------------------------------------------------------


def parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lan", help="the panel's LAN base URL (pairing window, controller removal), e.g. http://<panel>")
    ap.add_argument("--server", help="the relay, e.g. https://connect.opendmd.dev")
    ap.add_argument("--mock", action="store_true", help="the mock server and mock panel in this process (no device, no network past 127.0.0.1)")
    ap.add_argument("--key-env", default="OPENDMD_API_KEY", help="the environment variable holding the panel's API key, if it has one (default OPENDMD_API_KEY)")
    sel = ap.add_mutually_exclusive_group()
    sel.add_argument("--only", help="comma-separated slugs")
    sel.add_argument("--all", action="store_true", help="every signed Formula (a panel takes 16 adds a day per key, 32 in all)")
    sel.add_argument("--first", type=int, help="the first N signed Formulas (by slug)")
    ap.add_argument("--force-too-big", action="store_true", help="send Formulas over the panel's limits too (expects too-big)")
    ap.add_argument("--resume-test", action="store_true", help="drop the connection mid-add, send the same formula-add again, expect the next offset")
    ap.add_argument("--resume-formula", help="the Formula for --resume-test (default: the smallest of 3+ parts not on the card)")
    ap.add_argument("--red", help=f"red cases: {', '.join(RED_NAMES)} (comma-separated) or all")
    ap.add_argument("--gallery-out", default=str(REPO / "target" / "gallery-out"), help="make gallery-out's dir (default target/gallery-out)")
    ap.add_argument("--signatures", default=str(REPO / "opendmd-web" / "formulas" / "signatures.json"))
    ap.add_argument("--timeout", type=float, default=10.0, help="seconds to wait for an ack (default 10)")
    ap.add_argument("--retries", type=int, default=6, help="tries again on rate / busy, per step (default 6)")
    ap.add_argument("--space", type=float, default=SPACE_S, help=f"seconds between formula-adds (default {SPACE_S}: the card-read and verify rates)")
    return ap


async def mock_main(opts, say=print):
    from aiohttp import web
    from mock_panel import Panel
    from mock_server import Server
    server = Server()
    runner = web.AppRunner(server.app())
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as http:
            panel = Panel(base)
            task = asyncio.create_task(panel.run(http))
            await asyncio.wait_for(panel.connected.wait(), 5)
            # The sender's API key as on a board ($OPENDMD_API_KEY or
            # --key-env); $FADD_MOCK_PANEL_KEY, the mock panel's own (unset:
            # it has none), for the test.
            seam = MockSeam(panel, key=os.environ.get(opts.key_env) or None, need=os.environ.get("FADD_MOCK_PANEL_KEY") or None)
            try:
                code, _ = await run(opts, http, base, seam, say)
            finally:
                task.cancel()
                say(f"mock panel: {len(panel.keys)} controllers left")
            return code
    finally:
        await runner.cleanup()


async def board_main(opts, say=print):
    key = os.environ.get(opts.key_env) or None
    seam = LanSeam(opts.lan, key)
    async with aiohttp.ClientSession(headers={"User-Agent": "opendmd-fadd-send/1"}) as http:
        code, _ = await run(opts, http, opts.server, seam, say)
        return code


def main():
    opts = parser().parse_args()
    if not (opts.mock or (opts.lan and opts.server)):
        parser().error("give --lan and --server (a board), or --mock")
    if not (opts.only or opts.all or opts.first or opts.resume_test or opts.red):
        parser().error("nothing to do: --only, --all, --first, --resume-test or --red")

    def say(*a, **kw):
        print(*a, **{**kw, "flush": True})
    try:
        sys.exit(asyncio.run(on_signals(mock_main(opts, say) if opts.mock else board_main(opts, say), say)))
    except KeyboardInterrupt:
        print("\ninterrupted (the controller's removal ran in the run's finally)", flush=True)
        sys.exit(130)


async def on_signals(coro, say):
    """SIGTERM and SIGHUP (`timeout`, a closed terminal) as Ctrl-C: the run
    is cancelled, its finally removes the controller; then 128 + the signal."""
    import signal
    loop, task, got = asyncio.get_running_loop(), asyncio.current_task(), []

    def stop(sig):
        if not got:
            say(f"\n{signal.Signals(sig).name}: stopping (removing the controller first)")
        got.append(sig)
        task.cancel()
    for sig in (signal.SIGTERM, signal.SIGHUP):
        loop.add_signal_handler(sig, stop, sig)
    try:
        return await coro
    except asyncio.CancelledError:
        if not got:
            raise
        task.uncancel()
        say(f"stopped by {signal.Signals(got[0]).name} (the controller's removal ran in the run's finally)")
        return 128 + got[0]
    finally:
        for sig in (signal.SIGTERM, signal.SIGHUP):
            loop.remove_signal_handler(sig)


if __name__ == "__main__":
    main()
