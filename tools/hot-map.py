# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Where the hot drawing path sits, and which flash-cache sets it shares:
a report, never a gate.

    uv run tools/hot-map.py <elf> [--quiet] [--cache 32768 --ways 2 --line 32]
    uv run tools/hot-map.py --selftest

Lists the hot set (tools/hot_set.py: the IRAM functions check-iram.py
requires, and HOT_FLASH, the flash functions the drawing path calls a
pixel, a row or a pair) with section, address, size, role and the cache
lines and first set each covers, and counts the cache sets more hot flash
lines map to than there are ways. A HOT_FLASH name that matches nothing is
noted (check-iram.py fails the build for a stale IRAM or SRAM1 name).

What the count does not tell: the speed. Builds with 140 of 512 sets
"over-full" drew as fast as ones with none (hot-placement, 2026-12-01): it
counts every line of every listed function, most of which one Formula never
runs, and none of the other code a frame runs from flash between the
drawing (the evictions that matter). Use it to see where a change moved the
hot path, not to judge a layout.

The classic ESP32's flash cache: 32 KB a CPU (soc.h); ASSUMED two ways and
32-byte lines (the ESP32 TRM; not in the IDF tree; `--ways/--line` to
change): 512 sets, a way spanning 16 KB of addresses. The ESP32-S3 (flash
text at 0x42000000) is listed but its cache (configurable, 8 ways) is not
modelled.
"""
import os
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import hot_set  # noqa: E402

CHIPS = {
    # (IRAM, flash text)
    "esp32": ((0x40080000, 0x400C0000), (0x400D0000, 0x40400000)),
    "esp32s3": ((0x40370000, 0x403E0000), (0x42000000, 0x44000000)),
}


def chip_of(allsyms):
    t = allsyms.get("_text_start", 0x400D0020)
    return "esp32s3" if t >= 0x42000000 else "esp32"


def parse_nm(text):
    """nm -C -S --defined-only lines: [(addr, size, name)] for text
    symbols, and {name: addr} for every symbol."""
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
    """The report: (rows, notes, summary lines)."""
    chip = chip_of(allsyms)
    iram, irom = CHIPS[chip]

    def where(a):
        return "iram" if iram[0] <= a < iram[1] else "flash" if irom[0] <= a < irom[1] else "other"

    sets = cache // ways // line
    rows, notes, summary = [], [], []
    psi = any(n.startswith("opendmd_psi::") for _, _, n in syms)
    for kind, entries in (("iram", [(p, "iram", w) for p, w in hot_set.REQUIRED]), ("flash", hot_set.HOT_FLASH)):
        for pat, role, why in entries:
            r = re.compile(pat)
            hits = [(a, s, n) for a, s, n in syms if r.search(n)]
            if not hits:
                if psi:
                    notes.append(f"{pat}: no such function ({why}): renamed or inlined? (hot_set.py)")
                continue
            for a, s, n in hits:
                rows.append({"name": n, "addr": a, "size": s, "where": where(a), "role": role,
                             "lines": len(lines_of(a, s, line)), "set": (a // line) % sets, "want": kind})
    flash = [r for r in rows if r["want"] == "flash" and r["where"] == "flash"]
    if chip == "esp32":
        for label, pick in (("roles 2a+3v+3w+4v (a VM play)", lambda r: r["role"] in ("2a", "3v", "3w", "4v")),
                            ("all roles", lambda r: True)):
            occ = {}
            for r in flash:
                if pick(r):
                    for ln in lines_of(r["addr"], r["size"], line):
                        occ.setdefault(ln % sets, set()).add(ln)
            over = {k: v for k, v in occ.items() if len(v) > ways}
            size = sum(r["size"] for r in flash if pick(r))
            summary.append(f"{label}: {size:,} B in flash over {sum(len(v) for v in occ.values())} lines, "
                           f"{len(over)} of {sets} sets with more of them than ways "
                           f"(assumed: {cache // 1024} KB, {ways} ways, {line} B lines; not a speed measure)")
    else:
        summary.append(f"{chip}: the cache is not modelled (listed only)")
    return rows, notes, summary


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
        sys.exit(f"binutils failed ({e}); source the espup env first, or NM=")
    syms, allsyms = parse_nm(text)
    rows, notes, summary = analyse(syms, allsyms, opt["--cache"], opt["--ways"], opt["--line"])
    if "--quiet" not in args:
        print(f"{'where':<6}{'role':<6}{'addr':>11}{'size':>7}{'lines':>6}{'set':>5}  name")
        for r in sorted(rows, key=lambda r: r["addr"]):
            print(f"{r['where']:<6}{r['role']:<6}{r['addr']:>#11x}{r['size']:>7}{r['lines']:>6}{r['set']:>5}  {r['name'][:110]}")
    for s in summary:
        print("hot-map: " + s)
    for n in notes:
        print("hot-map: note: " + n)


def selftest():
    fails = []

    def check(ok, what):
        print(("PASS " if ok else "FAIL ") + what)
        if not ok:
            fails.append(what)

    def name_of(pat):
        n = pat.strip("^$").replace("\\[", "[").replace("\\]", "]")
        return n + "x" if n.endswith("::") else n + "x>" if n.endswith("<") else n

    lines = []
    a = 0x400D0020
    for pat, _, _ in hot_set.HOT_FLASH:
        lines.append(f"{a:08x} 00000040 T {name_of(pat)}")
        a += 0x40
    b = 0x40081000
    for pat, _ in hot_set.REQUIRED:
        lines.append(f"{b:08x} 00000020 T {name_of(pat)}")
        b += 0x20
    good = lines + ["400d0020 T _text_start"]
    rows, notes, summary = analyse(*parse_nm("\n".join(good)))
    check(not notes, f"blue: every hot name found ({notes[:2]})")
    check(len(rows) == len(hot_set.HOT_FLASH) + len(hot_set.REQUIRED), "blue: one row a name")
    check(all(r["where"] == r["want"] for r in rows), "blue: IRAM ones in IRAM, flash ones in flash")
    check(any(s.startswith("all roles") and " 0 of 512 sets" in s for s in summary), f"blue: packed, no set over-full ({summary[:2]})")
    gone = [l for l in good if "mark_pair" not in l]
    _, notes, _ = analyse(*parse_nm("\n".join(gone)))
    check(any("mark_pair" in n for n in notes), "red: a hot name that matches nothing is noted")
    clash = good + ["40100000 00000020 T opendmd_psi::vm::run1::<z1>", "40104000 00000020 T opendmd_psi::vm::run1::<z2>",
                    "40108000 00000020 T opendmd_psi::vm::run1::<z3>"]
    _, _, summary = analyse(*parse_nm("\n".join(clash)))
    check(any(s.startswith("all roles") and " 1 of 512 sets" in s for s in summary), f"red: three lines 16 KB apart share a set ({summary[-1]})")
    nopsi = [l for l in good if "opendmd_psi" not in l and "fx_psi" not in l]
    _, notes, _ = analyse(*parse_nm("\n".join(nopsi)))
    check(not notes, f"blue: no psi names asked of a build without Formulas ({notes[:2]})")
    s3 = [re.sub(r"\b400d", "420d", l) for l in good]
    _, notes, summary = analyse(*parse_nm("\n".join(s3)))
    check(any("not modelled" in s for s in summary) and not notes, "blue: the S3 listed, not modelled")
    print(f"{'FAIL' if fails else 'PASS'}: {len(fails)} failed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main(sys.argv)
