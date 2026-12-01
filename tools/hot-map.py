# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Where the hot drawing path sits, and what it does to the flash cache.

    uv run tools/hot-map.py <elf> [--check] [--quiet] [--no-block]
                                  [--cache 32768 --ways 2 --line 32]
    uv run tools/hot-map.py --selftest

Lists the hot set (tools/hot_set.py: the IRAM functions check-iram.py
requires, and HOT_FLASH, the flash functions the drawing path calls a pixel,
a row or a pair) with section, address, size, group and the cache lines and
set each covers. For the flash ones: the block (`_opendmd_hot_<group>_start`
.. `_end`, placed by firmware/components/hub75_shim/opendmd_hot.lf), the
cache sets more hot lines map to than there are ways, the flash functions
outside the block that the hot set calls or takes the address of (a hot
callee left behind), and the tagged functions nothing references (inlined
everywhere: their copy in the block is dead weight).

The classic ESP32's flash cache: 32 KB a CPU (soc.h); ASSUMED two ways and
32-byte lines (the ESP32 TRM; not in the IDF tree; `--ways/--line` to
change): 512 sets, a way spanning 16 KB of addresses. The ESP32-S3 (flash
text at 0x42000000) is listed but its cache (configurable, 8 ways) is not
modelled.

--check fails when a hot name matches nothing (renamed or inlined: a stale
list is what broke FW_SRAM1_IRAM=1); unless --no-block (FW_HOT_BLOCK=0),
when a HOT_FLASH function is outside both the block and IRAM, the block
does not start at `_text_start` (something before it would move it), its
groups are out of order, it is larger than the cache, or more hot callees
are outside it than hot_set.OUTSIDE_CALLEES_MAX. In a build without
Formulas only the block's place is checked.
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


def parse_refs(dis):
    """objdump -d text: [(from_addr, to_addr)] for every l32r literal's
    value and every direct call."""
    refs = []
    for line in dis.splitlines():
        m = re.match(r"\s*([0-9a-f]{8}):\s+(\S+)\s+(.*)", line)
        if not m:
            continue
        at, op, rest = int(m.group(1), 16), m.group(2), m.group(3)
        if op == "l32r":
            v = re.search(r"\((?:0x)?([0-9a-f]{1,8})\b", rest)
            if v:
                refs.append((at, int(v.group(1), 16)))
        elif op.startswith("call") and not op.startswith("callx"):
            v = re.search(r"\b(?:0x)?([0-9a-f]{8})\b", rest)
            if v:
                refs.append((at, int(v.group(1), 16)))
    return refs


def disassemble(elf, prefix):
    """The code sections disassembled from their bytes (objdump -b binary):
    objdump skips the hot block's sections in the ELF (its Xtensa property
    tables do not describe them as code), and the bytes alone decode, each
    l32r with its literal's value."""
    import tempfile
    out = subprocess.run([prefix + "readelf", "-S", "-W", elf], capture_output=True, text=True, check=True).stdout
    secs = []
    for line in out.splitlines():
        m = re.search(r"\]\s+(\.flash\.text|\.iram0\.text)\s+\S+\s+([0-9a-f]+)", line)
        if m:
            secs.append((m.group(1), int(m.group(2), 16)))
    text = []
    with tempfile.TemporaryDirectory() as td:
        for name, addr in secs:
            raw = pathlib.Path(td) / (name.strip(".") + ".bin")
            subprocess.run([prefix + "objcopy", "-O", "binary", "-j", name, elf, str(raw)], check=True)
            text.append(subprocess.run([prefix + "objdump", "-D", "-b", "binary", "-m", "xtensa", f"--adjust-vma={addr:#x}",
                                        "--no-show-raw-insn", str(raw)], capture_output=True, text=True, check=True).stdout)
    return "\n".join(text)


def lines_of(a, size, line):
    return range(a // line, (a + max(size, 1) - 1) // line + 1)


def analyse(syms, allsyms, refs=None, cache=32768, ways=2, line=32, block=True):
    """The report: (rows, problems, summary lines)."""
    chip = chip_of(allsyms)
    iram, irom = CHIPS[chip]

    def where(a):
        return "iram" if iram[0] <= a < iram[1] else "flash" if irom[0] <= a < irom[1] else "other"

    sets = cache // ways // line
    rows, problems, summary = [], [], []
    psi = any(n.startswith("opendmd_psi::") for _, _, n in syms)
    for kind, entries in (("iram", [(p, "iram", w) for p, w in hot_set.REQUIRED]), ("flash", hot_set.HOT_FLASH)):
        for pat, group, why in entries:
            r = re.compile(pat)
            hits = [(a, s, n) for a, s, n in syms if r.search(n)]
            if not hits:
                if psi:
                    problems.append(f"{pat}: no such function ({why}): renamed or inlined?")
                continue
            for a, s, n in hits:
                rows.append({"name": n, "addr": a, "size": s, "where": where(a), "group": group,
                             "lines": len(lines_of(a, s, line)), "set": (a // line) % sets, "want": kind})
    starts = {g: allsyms.get(f"_opendmd_hot_{g}_start") for g in hot_set.GROUPS}
    ends = {g: allsyms.get(f"_opendmd_hot_{g}_end") for g in hot_set.GROUPS}
    have = [g for g in hot_set.GROUPS if starts[g] is not None and ends[g] is not None]
    lo = min((starts[g] for g in have), default=None)
    hi = max((ends[g] for g in have), default=None)
    flash = [r for r in rows if r["want"] == "flash" and r["where"] == "flash"]
    if lo is not None and hi > lo:
        way = cache // ways
        summary.append(f"hot block {lo:#x}..{hi:#x}: {hi - lo:,} B, its start {lo % way:,} B into a cache way"
                       + "".join(f"; {g} {starts[g] - lo:,}..{ends[g] - lo:,}" for g in have))
        text = allsyms.get("_text_start")
        if block:
            if text is not None and lo != text:
                problems.append(f"the hot block starts at {lo:#x}, not at _text_start {text:#x}: code before it moves it")
            if [starts[g] for g in have] != sorted(starts[g] for g in have):
                problems.append(f"the hot block's groups are out of order: {[(g, hex(starts[g])) for g in have]}")
            if hi - lo > cache:
                problems.append(f"the hot block is {hi - lo:,} B, over the cache's {cache:,}: its own lines evict one another")
            # (Without Formulas only the block's place: the core's
            # functions are tagged only in a build with them.)
            for r in flash if psi else []:
                if not lo <= r["addr"] < hi:
                    problems.append(f"{r['name']} at {r['addr']:#x} is outside the hot block")
    else:
        lo = hi = None
        summary.append("no hot block (_opendmd_hot_*_start): the hot flash functions are wherever the linker put them")
        if block and psi:
            problems.append("no hot block in this build (FW_HOT_BLOCK=0? then --no-block)")
    if chip == "esp32":
        for label, pick in (("groups 2a+3v+3w+4v (a VM play)", lambda r: r["group"] in ("2a", "3v", "3w", "4v")),
                            ("all groups", lambda r: True)):
            occ = {}
            for r in flash:
                if pick(r):
                    for ln in lines_of(r["addr"], r["size"], line):
                        occ.setdefault(ln % sets, set()).add(ln)
            over = {k: v for k, v in occ.items() if len(v) > ways}
            size = sum(r["size"] for r in flash if pick(r))
            summary.append(f"{label}: {size:,} B in flash over {sum(len(v) for v in occ.values())} lines, "
                           f"{len(over)} of {sets} sets with more hot lines than ways "
                           f"(assumed: {cache // 1024} KB, {ways} ways, {line} B lines)")
    else:
        summary.append(f"{chip}: the cache is not modelled (listed only)")
    if refs is not None and psi:
        starts_at = {a: n for a, _, n in syms}
        hot_ranges = [(r["addr"], r["addr"] + max(r["size"], 1)) for r in rows]
        if lo is not None:
            hot_ranges.append((lo, hi))
        cold = re.compile(hot_set.COLD)

        def in_hot(a):
            return any(x <= a < y for x, y in hot_ranges)

        outside = {}
        allowed = set()
        referenced = set()
        for frm, to in refs:
            name = starts_at.get(to)
            if name is None:
                continue
            referenced.add(to)
            if in_hot(frm) and where(to) == "flash" and not in_hot(to) and not cold.search(name):
                if any(re.search(p, name) for p, _ in hot_set.ALLOW_OUTSIDE):
                    allowed.add(name)
                else:
                    outside[name] = outside.get(name, 0) + 1
        summary.append(f"hot callees outside the block: {len(outside)} (budget {hot_set.OUTSIDE_CALLEES_MAX}), "
                       f"{len(allowed)} more allowed (once a frame, or closures: hot_set.ALLOW_OUTSIDE)")
        for n in sorted(allowed):
            summary.append(f"  allowed outside: {n[:110]}")
        for n in sorted(outside):
            summary.append(f"  outside: {n[:120]}")
        if block and lo is not None and len(outside) > hot_set.OUTSIDE_CALLEES_MAX:
            problems.append(f"{len(outside)} hot callees outside the block, over the budget of {hot_set.OUTSIDE_CALLEES_MAX}")
        dead = [r["name"] for r in flash if r["addr"] not in referenced
                and not any(re.search(p, r["name"]) for p in hot_set.RUNTIME_ONLY)]
        summary.append(f"tagged functions nothing references: {len(dead)}")
        for n in dead:
            summary.append(f"  unreferenced (inlined everywhere: dead weight in the block): {n[:110]}")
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
    prefix = nm[:-2] if nm.endswith("nm") else "xtensa-esp32-elf-"
    try:
        text = subprocess.run([nm, "-C", "-S", "--defined-only", elf], capture_output=True, text=True, check=True).stdout
        dis = disassemble(elf, prefix)
    except (OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"binutils failed ({e}); source the espup env first, or NM=")
    syms, allsyms = parse_nm(text)
    rows, problems, summary = analyse(syms, allsyms, parse_refs(dis), opt["--cache"], opt["--ways"], opt["--line"],
                                      block="--no-block" not in args)
    quiet = "--quiet" in args
    if not quiet:
        print(f"{'where':<6}{'group':<6}{'addr':>11}{'size':>7}{'lines':>6}{'set':>5}  name")
        for r in sorted(rows, key=lambda r: r["addr"]):
            print(f"{r['where']:<6}{r['group']:<6}{r['addr']:>#11x}{r['size']:>7}{r['lines']:>6}{r['set']:>5}  {r['name'][:110]}")
    for s in summary:
        if not quiet or not s.startswith("  "):
            print(("hot-map: " if quiet else "") + s)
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

    def name_of(pat):
        n = pat.strip("^$").replace("\\[", "[").replace("\\]", "]")
        return n + "x" if n.endswith("::") else n + "x>" if n.endswith("<") else n

    # Every hot name present, the flash ones in a block at _text_start, in
    # group order, each referenced from IRAM.
    lines, refs, bounds = [], [], {}
    a = 0x400D0020
    for g in hot_set.GROUPS:
        bounds[g] = [a, None]
        for pat, group, _ in hot_set.HOT_FLASH:
            if group == g:
                lines.append(f"{a:08x} 00000040 T {name_of(pat)}")
                refs.append((0x40081000, a))
                a += 0x40
        bounds[g][1] = a
    b = 0x40081000
    for pat, _ in hot_set.REQUIRED:
        lines.append(f"{b:08x} 00000020 T {name_of(pat)}")
        b += 0x20
    marks = [f"{s:08x} T _opendmd_hot_{g}_start\n{e:08x} T _opendmd_hot_{g}_end" for g, (s, e) in bounds.items()]
    good = lines + marks + ["400d0020 T _text_start"]
    _, problems, summary = analyse(*parse_nm("\n".join(good)), refs)
    check(not problems, f"blue: every hot name found, the block first and in order, nothing outside ({problems[:2]})")
    check(any(s.startswith("all groups") and " 0 of 512 sets" in s for s in summary), f"blue: no self-conflict ({summary[:3]})")
    gone = [l for l in good if "mark_pair" not in l]
    _, problems, _ = analyse(*parse_nm("\n".join(gone)), refs)
    check(any("mark_pair" in p for p in problems), "red: a hot name that matches nothing is a problem")
    first = lines[0].split()[0]
    moved = [l.replace(f"{first} 00000040", "40200060 00000040", 1) for l in good]
    _, problems, _ = analyse(*parse_nm("\n".join(moved)), refs)
    check(any("outside the hot block" in p for p in problems), "red: a hot function outside the block")
    late = [l.replace("400d0020 T _text_start", "400d0000 T _text_start") for l in good]
    _, problems, _ = analyse(*parse_nm("\n".join(late)), refs)
    check(any("not at _text_start" in p for p in problems), "red: the block not first in flash text")
    swapped = [l.replace(f"{bounds['1j'][0]:08x} T _opendmd_hot_1j_start", f"{bounds['3v'][0] + 4:08x} T _opendmd_hot_1j_start") for l in good]
    _, problems, _ = analyse(*parse_nm("\n".join(swapped)), refs)
    check(any("out of order" in p for p in problems), "red: the block's groups out of order")
    extra = good + ["40250000 00000080 T opendmd_psi::vm::left_behind"]
    _, problems, _ = analyse(*parse_nm("\n".join(extra)), refs + [(0x40081000, 0x40250000)])
    check(any("outside the block, over the budget" in p for p in problems), "red: a hot callee outside the block")
    _, _, summary = analyse(*parse_nm("\n".join(good)), refs[1:])
    check(any("unreferenced" in s for s in summary), "red: a tagged function nothing references is reported")
    clash = good + ["40100000 00000020 T opendmd_psi::vm::run1::<z1>", "40104000 00000020 T opendmd_psi::vm::run1::<z2>",
                    "40108000 00000020 T opendmd_psi::vm::run1::<z3>"]
    _, _, summary = analyse(*parse_nm("\n".join(clash)), refs)
    check(any(s.startswith("all groups") and " 0 of 512 sets" not in s for s in summary), "red: three lines 16 KB apart conflict")
    nopsi = [l for l in good if "opendmd_psi" not in l and "fx_psi" not in l]
    _, problems, _ = analyse(*parse_nm("\n".join(nopsi)), refs)
    check(not [p for p in problems if "no such function" in p], f"blue: no psi names asked of a build without Formulas ({problems[:2]})")
    s3 = [re.sub(r"\b400d", "420d", l) for l in good]
    _, problems, summary = analyse(*parse_nm("\n".join(s3)), [(f, t + 0x02000000) for f, t in refs])
    check(any("not modelled" in s for s in summary) and not problems, f"blue: the S3 listed, its block found ({problems[:2]})")
    _, problems, _ = analyse(*parse_nm("\n".join(lines + ["400d0020 T _text_start"])), refs, block=False)
    check(not problems, f"blue: --no-block, no block, no problem ({problems[:2]})")
    print(f"{'FAIL' if fails else 'PASS'}: {len(fails)} failed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main(sys.argv)
