# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Where the hot drawing path sits, and what it does to the flash cache.

    uv run tools/hot-map.py <elf> [--check] [--cache 32768 --ways 2 --line 32]
    uv run tools/hot-map.py --selftest

Lists the hot set (tools/hot_set.py: the IRAM functions check-iram.py
requires, and HOT_FLASH, the flash functions the drawing path calls a pixel,
a row or a pair) with section, address, size, tier and the cache lines and
sets each covers, then for the flash ones: the block they make
(`_opendmd_hot_start`..`_opendmd_hot_end` when the linker fragment placed
them, firmware/components/hub75_shim/opendmd_hot.lf), its start's offset in a
cache way, and the cache sets that more hot lines map to than there are ways
(a self-conflict: those lines evict each other every row).

The classic ESP32's flash cache: 32 KB a CPU (the PRO and APP CPUs each
have their own), two ways, 32-byte lines (ESP32 TRM, "Cache"; 512 sets, a
way spanning 16 KB of addresses); `--cache/--ways/--line` for another.

--check fails when a hot name matches nothing (renamed or inlined: a stale
list is what broke FW_SRAM1_IRAM=1), or when the block exists and a
HOT_FLASH function is outside both it and IRAM, the block does not start
at `_text_start` (something before it would move it) or is larger than
the cache.
"""
import os
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import hot_set  # noqa: E402

IRAM = (0x40080000, 0x400C0000)
IROM = (0x400D0000, 0x40400000)


def where(a):
    if IRAM[0] <= a < IRAM[1]:
        return "iram"
    if IROM[0] <= a < IROM[1]:
        return "flash"
    return "other"


def parse_nm(text):
    """nm -C -S --defined-only lines: [(addr, size, name)] for text
    symbols, and {name: addr} for every symbol (the block's bounds)."""
    syms, allsyms = [], {}
    for line in text.splitlines():
        parts = line.split(maxsplit=3)
        if len(parts) == 4 and parts[2] in ("T", "t"):
            syms.append((int(parts[0], 16), int(parts[1], 16), parts[3].strip()))
            allsyms[parts[3].strip()] = int(parts[0], 16)
        elif len(parts) == 3:
            allsyms[parts[2].strip()] = int(parts[0], 16)
    return syms, allsyms


def lines_of(a, size, line):
    return range(a // line, (a + max(size, 1) - 1) // line + 1)


def analyse(syms, allsyms, cache=32768, ways=2, line=32):
    """The report: (rows, problems, summary lines)."""
    sets = cache // ways // line
    rows, problems = [], []
    groups = [("iram", hot_set.REQUIRED, None)] + [("flash", [(p, why) for p, _, why in hot_set.HOT_FLASH], "tier")]
    tier_of = {p: t for p, t, _ in hot_set.HOT_FLASH}
    psi = any(n.startswith("opendmd_psi::") for _, _, n in syms)
    for kind, entries, _ in groups:
        for pat, why in entries:
            r = re.compile(pat)
            hits = [(a, s, n) for a, s, n in syms if r.search(n)]
            if not hits:
                if psi or "opendmd_psi" not in pat:
                    problems.append(f"{pat}: no such function ({why}): renamed or inlined?")
                continue
            for a, s, n in hits:
                rows.append({"name": n, "addr": a, "size": s, "where": where(a), "tier": tier_of.get(pat, "-") if kind == "flash" else "iram",
                             "lines": len(lines_of(a, s, line)), "set": (a // line) % sets, "want": kind})
    start, end = allsyms.get("_opendmd_hot_start"), allsyms.get("_opendmd_hot_end")
    summary = []
    flash = [r for r in rows if r["want"] == "flash" and r["where"] == "flash"]
    if start is not None and end is not None:
        summary.append(f"hot block {start:#x}..{end:#x}: {end - start:,} B, its start {start % (cache // ways):,} B into a cache way")
        text = allsyms.get("_text_start")
        if text is not None and start != text:
            problems.append(f"the hot block starts at {start:#x}, not at _text_start {text:#x}: code before it moves it")
        if end - start > cache:
            problems.append(f"the hot block is {end - start:,} B, over the cache's {cache:,}: its own lines evict one another")
        for r in flash:
            if not start <= r["addr"] < end:
                problems.append(f"{r['name']} at {r['addr']:#x} is outside the hot block")
    else:
        summary.append("no hot block (_opendmd_hot_start): the hot flash functions are wherever the linker put them")
    for label, pick in (("tiers a+b", lambda r: r["tier"] in ("a", "b")), ("all tiers", lambda r: True)):
        occ = {}
        for r in flash:
            if pick(r):
                for ln in lines_of(r["addr"], r["size"], line):
                    occ.setdefault(ln % sets, set()).add(ln)
        over = {k: v for k, v in occ.items() if len(v) > ways}
        size = sum(r["size"] for r in flash if pick(r))
        summary.append(f"{label}: {size:,} B in flash over {sum(len(v) for v in occ.values())} lines, "
                       f"{len(over)} of {sets} sets with more hot lines than ways")
    return rows, problems, summary


def main(argv):
    if argv[1:] == ["--selftest"]:
        return selftest()
    args = argv[1:]
    if not args:
        sys.exit(__doc__)
    elf = args[0]
    opt = {"--cache": 32768, "--ways": 2, "--line": 32}
    for k in opt:
        if k in args:
            opt[k] = int(args[args.index(k) + 1])
    nm = os.environ.get("NM", "xtensa-esp32-elf-nm")
    try:
        text = subprocess.run([nm, "-C", "-S", "--defined-only", elf], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"nm failed ({e}); source the espup env first, or NM=")
    syms, allsyms = parse_nm(text)
    rows, problems, summary = analyse(syms, allsyms, opt["--cache"], opt["--ways"], opt["--line"])
    print(f"{'where':<6}{'tier':<5}{'addr':>11}{'size':>7}{'lines':>6}{'set':>5}  name")
    for r in sorted(rows, key=lambda r: r["addr"]):
        print(f"{r['where']:<6}{r['tier']:<5}{r['addr']:>#11x}{r['size']:>7}{r['lines']:>6}{r['set']:>5}  {r['name'][:110]}")
    for s in summary:
        print(s)
    for p in problems:
        print("PROBLEM " + p)
    if "--check" in args and problems:
        sys.exit(1)


def selftest():
    fails = []

    def check(ok, what):
        print(("PASS " if ok else "FAIL ") + what)
        if not ok:
            fails.append(what)

    # Every hot name present, the flash ones in a block at 0x400e0000.
    lines, a = [], 0x400E0000
    for pat, tier, _ in hot_set.HOT_FLASH:
        name = pat.strip("^$").replace("\\[", "[").replace("\\]", "]").rstrip("<") + ("<x>" if pat.endswith("<") else "")
        lines.append(f"{a:08x} 00000040 T {name}")
        a += 0x40
    b = 0x40081000
    for pat, _ in hot_set.REQUIRED:
        name = pat.strip("^$") + ("x" if pat.endswith("::") else "")
        lines.append(f"{b:08x} 00000020 T {name}")
        b += 0x20
    good = lines + ["400e0000 T _opendmd_hot_start", f"{a:08x} T _opendmd_hot_end", "400e0000 T _text_start"]
    rows, problems, summary = analyse(*parse_nm("\n".join(good)))
    check(not problems, f"blue: every hot name found, the flash ones in the block ({problems[:2]})")
    check(any("0 of 512 sets" in s for s in summary if s.startswith("tiers a+b")), f"blue: no self-conflict ({summary})")
    # Red: a name gone (renamed or inlined).
    gone = [l for l in good if "mark_pair" not in l]
    _, problems, _ = analyse(*parse_nm("\n".join(gone)))
    check(any("mark_pair" in p for p in problems), "red: a hot name that matches nothing is a problem")
    # Red: one outside the block.
    moved = [l.replace("400e0040", "40200040") for l in good]
    _, problems, _ = analyse(*parse_nm("\n".join(moved)))
    check(any("outside the hot block" in p for p in problems), "red: a hot function outside the block")
    # Red: something before the block (it would move with unrelated code).
    late = [l.replace("400e0000 T _text_start", "400d0020 T _text_start") for l in good]
    _, problems, _ = analyse(*parse_nm("\n".join(late)))
    check(any("not at _text_start" in p for p in problems), "red: the block not first in flash text")
    # Red: three hot lines on one set of a two-way cache.
    clash = good + ["40100000 00000020 T opendmd_psi::vm::run1::<z1>", "40104000 00000020 T opendmd_psi::vm::run1::<z2>",
                    "40108000 00000020 T opendmd_psi::vm::run1::<z3>"]
    _, _, summary = analyse(*parse_nm("\n".join(clash)))
    check(any(s.startswith("all tiers") and not s.endswith(" 0 of 512 sets with more hot lines than ways") for s in summary),
          f"red: three lines 16 KB apart conflict ({summary[-1]})")
    print(f"{'FAIL' if fails else 'PASS'}: {len(fails)} failed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main(sys.argv)
