# /// script
# requires-python = ">=3.11"
# dependencies = ["pynacl==1.5.0"]
# ///
"""Check the Python implementation of Connect v1 (odc.py) against the
shared vectors the Rust core pins (opendmd-core/tests/connect-vectors.json):
every derived value recomputed, every command case through a fresh panel
session (`expect`) and the server's pre-check (`server`).

    uv run tools/connect/vectors_check.py [VECTORS.json]

Prints one line per group and `VECTORS PASS` at the end; exits non-zero on
the first mismatch. Local only: no network, no device.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import nacl.signing

import odc

DEFAULT = Path(__file__).resolve().parents[2] / "opendmd-core" / "tests" / "connect-vectors.json"


def check(cond, what):
    if not cond:
        sys.exit(f"FAIL: {what}")


def main():
    v = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else DEFAULT).read_text())
    check(v["version"] == odc.VERSION and v["min_version"] == odc.MIN_VERSION, "version")
    lim = v["limits"]
    for name, mine in [("max_text_in", odc.MAX_TEXT_IN), ("max_text_out", odc.MAX_TEXT_OUT), ("max_body", odc.MAX_BODY), ("command_head", odc.COMMAND_HEAD), ("max_chunk", odc.MAX_CHUNK), ("max_file", odc.MAX_FILE), ("max_keys", odc.MAX_KEYS), ("max_label_bytes", odc.MAX_LABEL), ("max_n", odc.MAX_SAFE), ("rate_per_key", odc.RATE_PER_KEY), ("rate_per_panel", odc.RATE_PER_PANEL)]:
        check(lim[name] == mine, f"limit {name}")
    for c in v.get("formula_lists", []):
        lst = odc.FormulaList(c["card"], 3 if c.get("add") else None)
        nb = nc = 0
        for stem, name in c["builtin"]:
            if not lst.builtin(stem, name):
                break
            nb += 1
        for stem, name in c["cards"]:
            if not lst.card(stem, name):
                break
            nc += 1
        got = lst.finish(c["cut"], c["next"])
        check([nb, nc] == c["listed"] and got == c["result"], f"formula list {c['note']!r}: {[nb, nc]} vs {c['listed']}, {len(got.encode())} vs {len(c['result'].encode())} B")
    check(len(v.get("formula_lists", [])) >= 9, "formula lists: the cases are there")
    d = v["domains"]
    check(d["cmd"].encode() == odc.CMD_DOMAIN and d["attach"].encode() == odc.ATTACH_DOMAIN and d["dev_tag"].encode() == odc.DEV_TAG_DOMAIN, "domains")
    check(tuple(v["allowed"]) == odc.ALLOWED, "allow-list")
    for c in odc.ALLOWED:
        for word in v["never"]:
            check(word not in c, f"{c} contains {word}")
    print("limits, domains, allow-list: ok")

    for b in v["codec"]["base32"]:
        raw = bytes.fromhex(b["hex"])
        check(odc.b32(raw) == b["text"] and odc.unb32(b["text"], len(raw)) == raw, f"base32 {b}")
    for s in v["codec"]["base32_refused"]:
        check(odc.unb32(s, 6) is None, f"base32 refused {s}")
    for h in v["codec"]["hmac_sha256"]:
        check(odc.mac256(bytes.fromhex(h["key"]), bytes.fromhex(h["msg"])).hex() == h["mac"], "hmac")
    print("codec: ok")

    p = v["panel"]
    id_key = bytes.fromhex(p["id_key"])
    dev = odc.mint_dev(bytes.fromhex(p["dev_random"]), id_key)
    check(dev.hex() == p["dev_hex"] and odc.dev_text(dev) == p["dev"] and p["dev_subprotocol"] == "d." + p["dev"], "dev")
    check(odc.dev_tag_ok(dev, id_key) and not odc.dev_tag_ok(odc.parse_dev(p["forged_dev"]), id_key), "dev tag")
    secret = bytes.fromhex(p["secret"])
    check(json.loads(p["register_body"]) == {"v": 1, "secret_hash": odc.sha256(secret).hex()}, "register body")
    sess = bytes.fromhex(p["sess"])
    print("panel id: ok")

    keys: dict[bytes, odc.Key] = {}
    ctl = {}
    for c in v["controllers"]:
        sk = nacl.signing.SigningKey(bytes.fromhex(c["seed"]))
        pub = bytes(sk.verify_key)
        check(pub.hex() == c["pub"] and odc.key_id(pub).hex() == c["k"], f"controller {c['name']}")
        ctl[c["name"]] = sk
        if c["on_list"]:
            keys[odc.key_id(pub)] = odc.Key(pub, c["flags"], c["label"])
    km = json.loads(p["keys_message"])
    check(km["t"] == "keys" and [(e["k"], e["pub"], e["f"]) for e in km["keys"]] == [(k.k.hex(), k.pub.hex(), k.flags) for k in keys.values()], "keys message")
    sc = v["signature_check"]
    sk = nacl.signing.SigningKey(bytes.fromhex(sc["seed"]))
    check(sk.sign(bytes.fromhex(sc["msg"])).signature.hex() == sc["sig"], "signature check")
    print("controllers and keys: ok")

    for n in v["negotiation"]:
        check(odc.negotiate(n["offered"]) == n["result"], f"negotiate {n}")
    print(f"negotiation: {len(v['negotiation'])} ok")

    at = v["attach"]
    nonce = bytes.fromhex(at["nonce"])
    a_pub = bytes(ctl["A"].verify_key)
    check(odc.attach_signature(ctl["A"], dev, nonce).hex() == at["by_a"], "attach signature")
    check(odc.verify_attach(a_pub, dev, nonce, bytes.fromhex(at["by_a"])), "attach verifies")
    check(not odc.verify_attach(a_pub, dev, nonce, bytes.fromhex(at["by_stranger"])), "stranger's attach under A")
    check(json.loads(at["message"]) == {"t": "attach", "k": odc.key_id(a_pub).hex(), "sig": at["by_a"]}, "attach message")
    print("attach: ok")

    pr = v["pairing"]
    s = odc.b32(bytes.fromhex(pr["random"]), 100)
    check(s == pr["secret"] and odc.pair_id(s).hex() == pr["pair_id"], "pairing secret / id")
    gpub = bytes.fromhex(pr["pub"])
    label = pr["label"].encode()
    check(odc.pair_mac(s, dev, gpub, label).hex() == pr["mac"] and odc.paired_mac(s, dev, gpub).hex() == pr["mac2"], "pairing MACs")
    check(odc.pair_mac(s, dev, gpub, b"C tablet").hex() == pr["mac_for_a_rewritten_label"], "the label is in the MAC")
    pm = odc.loads(pr["message"].encode())
    check(pm["label"].encode() == label and pm["mac"] == pr["mac"], "pair message")
    w = odc.Window(s, until=300)
    try:
        w.check(dev, a_pub, label, bytes.fromhex(pr["mac"]), 0)
        check(False, "a swapped key paired")
    except odc.Bad as e:
        check(str(e) == "bad-mac", "swapped key: bad-mac")
    try:
        w.check(dev, gpub, b"C tablet", bytes.fromhex(pr["mac"]), 0)
        check(False, "a rewritten label paired")
    except odc.Bad as e:
        check(str(e) == "bad-mac", "rewritten label: bad-mac")
    check(w.check(dev, gpub, label, bytes.fromhex(pr["mac"]), 0).hex() == pr["mac2"], "window pairs")
    iv = v["invite"]
    s2 = odc.b32(bytes.fromhex(iv["random"]), 128)
    check(s2 == iv["secret"] and odc.invite_id(s2).hex() == iv["invite_id"], "invite id")
    check(odc.add_mac(s2, dev, gpub, iv["label"].encode()).hex() == iv["mac"] and odc.confirm_code(gpub) == iv["confirm"], "invite MAC / code")
    print("pairing and invites: ok")

    server_keys = {k: e.pub for k, e in keys.items()}
    for c in v["commands"]:
        sess_obj = odc.Session(dev, sess)
        for b in c["before"]:
            sess_obj.check(keys, p["max_brightness"], bytes.fromhex(b))
        frame = bytes.fromhex(c["frame"])
        try:
            sess_obj.check(keys, p["max_brightness"], frame)
            got = "ok"
        except odc.Refusal as r:
            got = r.code
            check((r.ack() is None) == (r.code == "bad-frame"), f"{c['name']}: ack")
        check(got == c["expect"], f"panel {c['name']}: {got} != {c['expect']}")
        try:
            odc.precheck(server_keys, frame)
            srv = "forward"
        except odc.Refusal as r:
            srv = r.code
        check(srv == c["server"], f"server {c['name']}: {srv} != {c['server']}")
    print(f"commands: {len(v['commands'])} cases, panel and server agree with the vectors")
    # Acks: refusals with their additive fields, as the panel writes them.
    ak = v["acks"]
    a_k = bytes.fromhex(json.loads(ak["err"])["k"])
    check(odc.Refusal("replay", a_k, 3).ack() == ak["err"] and odc.Refusal("bad-sig", a_k).ack() == ak["err_without_n"], "acks: err")
    check(odc.Refusal("quota", a_k, 4, {"why": "card-full"}).ack() == ak["err_quota_why"], f"acks: quota with why: {ak['err_quota_why']}")
    check(odc.Refusal("rate", a_k, 5, {"retry_ms": 1250}).ack() == ak["err_rate_retry"], f"acks: rate with retry_ms: {ak['err_rate_retry']}")
    check(odc.Refusal("not-allowed", a_k, 6, {"why": odc.ADD_GAVE_WAY}).ack() == ak["err_gave_way"], f"acks: an add given way: {ak['err_gave_way']}")
    fa = v.get("formula_add")
    if fa is not None:
        for name, mine in [("max_stem", odc.ADD_MAX_STEM), ("max_source", odc.ADD_MAX_SOURCE), ("min_psb", odc.ADD_MIN_PSB), ("max_psb", odc.ADD_MAX_PSB), ("max_part", odc.ADD_MAX_PART),
                           ("day_adds", odc.ADD_DAY_ADDS), ("panel_day_adds", odc.ADD_PANEL_DAY_ADDS), ("there_day", odc.ADD_THERE_DAY), ("panel_there_day", odc.ADD_PANEL_THERE_DAY),
                           ("max_formulas", odc.ADD_MAX_FORMULAS), ("life_s", odc.ADD_LIFE_S),
                           ("landing_retry_ms", odc.ADD_LANDING_RETRY_MS), ("refused_pass_backoff_s", odc.ADD_REFUSED_PASS_BACKOFF_S),
                           ("busy_pass_backoff_s", odc.ADD_BUSY_PASS_BACKOFF_S), ("give_way_s", odc.ADD_GIVE_WAY_S)]:
            check(fa[name] == mine, f"formula-add limit {name}: {fa[name]} vs {mine}")
        check(tuple(fa["why"]) == odc.ADD_WHY, "formula-add quota reasons")
        print("formula-add: limits and quota reasons agree")
    print("VECTORS PASS")


if __name__ == "__main__":
    main()
