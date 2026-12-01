# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Fail if a function that must run from IRAM was linked into flash.

    uv run tools/check-iram.py <elf> [--tier none|lite|s1] [--no-sram1]

Code in flash runs through the 32 KB flash cache, and the board's flash is
DIO at 40 MHz: a refill is microseconds. Which hot loops collide in the
cache depends on the whole image's layout, so a change anywhere can make
the same frame 2-3x dearer (psi-speed's VM loops; psi-perf 2026-11-02: the
raced pair writer cost 1.2 ms a frame from flash in one build against 0.4 in
another). The hot paths that matter are therefore placed in IRAM
(`#[link_section = ".iram1.…"]`, `IRAM_ATTR`), and a refactor that renames,
inlines or moves one would put it back in flash without a sound. This
check names them and fails the build if any is missing or outside
`.iram0.text`.

Each entry is a regex matched against nm's demangled symbol names; at least
one symbol must match, and every match must be in IRAM. Extend REQUIRED when
something new is placed.
"""
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
# The lists, shared with tools/hot-map.py.
from hot_set import REQUIRED, REQUIRED_LITE, REQUIRED_NO_FORMULAS, REQUIRED_S1  # noqa: E402

# With SRAM1 as IRAM (FW_SRAM1_IRAM=1, the `sram1-iram` feature): .iram0.text
# runs past 0x400A0000, and these are placed there too.
SRAM1_START = 0x400A0000
# The classic's IRAM ends below this; the ESP32-S3's .iram0.text is at
# 0x4037xxxx (one D/IRAM pool, no SRAM1 window): the S1 list is the classic's.
CLASSIC_IRAM_END = 0x400C0000


def in_sram1(lo, hi):
    """.iram0.text runs into the classic's SRAM1 window (a `sram1-iram` build)."""
    return lo < CLASSIC_IRAM_END and hi > SRAM1_START


def sections(elf):
    """(start, end) of .iram0.text, from readelf."""
    out = subprocess.run(["xtensa-esp32-elf-readelf", "-S", "-W", elf], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        m = re.search(r"\]\s+\.iram0\.text\s+\S+\s+([0-9a-f]+)\s+[0-9a-f]+\s+([0-9a-f]+)", line)
        if m:
            a = int(m.group(1), 16)
            return a, a + int(m.group(2), 16)
    sys.exit("no .iram0.text section in the ELF")


def main():
    args = sys.argv[1:]
    tier = None
    if "--tier" in args:
        k = args.index("--tier")
        tier = args[k + 1] if k + 1 < len(args) else ""
        del args[k:k + 2]
        if tier not in ("none", "lite", "s1"):
            sys.exit("--tier none|lite|s1 (FW_SRAM1_IRAM=0|lite|1)")
    # FW_HOT_IRAM: the hot set in IRAM proper, nothing in the SRAM1 window.
    no_sram1 = "--no-sram1" in args
    args = [a for a in args if a != "--no-sram1"]
    if len(args) != 1:
        sys.exit(__doc__)
    elf = args[0]
    try:
        lo, hi = sections(elf)
        text = subprocess.run(["xtensa-esp32-elf-nm", "-C", "--defined-only", elf], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"binutils failed ({e}); source ~/.espup-env.sh first")
    syms = []
    for line in text.splitlines():
        parts = line.split(maxsplit=2)
        if len(parts) == 3 and parts[1] in ("T", "t"):
            syms.append((int(parts[0], 16), parts[2].strip()))
    # A build without Psi (`formulas` off) has no VM to
    # place, and no raced pairs (only Formulas race the beam).
    psi = any(n.startswith("opendmd_psi::") for _, n in syms)
    bad = []
    # The tier the build asked for (FW_SRAM1_IRAM: the Makefile says),
    # else what the image shows (.iram0.text into the SRAM1 window: 1).
    if tier is None:
        tier = "s1" if in_sram1(lo, hi) else "none"
    tiers = {"none": [], "lite": REQUIRED_LITE, "s1": REQUIRED_LITE + REQUIRED_S1}[tier]
    required = REQUIRED + tiers + ([] if psi else REQUIRED_NO_FORMULAS)
    for pat, why in required:
        if not psi and ("opendmd_psi" in pat or "Formulas only" in why):
            continue
        r = re.compile(pat)
        hits = [(a, n) for a, n in syms if r.search(n)]
        if not hits:
            bad.append(f"  {pat}: no such function ({why}): renamed or inlined?")
        for a, n in hits:
            if not lo <= a < hi:
                bad.append(f"  {n} at {a:#x} is in flash, not IRAM ({why})")
    # The SRAM1 list's names exist in every build with Formulas (in flash
    # without SRAM1): a renamed one fails here, not first in the rare
    # FW_SRAM1_IRAM=1 build (an `unpack_palettes` gone stale broke it).
    if psi:
        for pat, why in [e for e in REQUIRED_LITE + REQUIRED_S1 if e not in tiers]:
            if not any(re.search(pat, n) for _, n in syms):
                bad.append(f"  {pat}: no such function ({why}; FW_SRAM1_IRAM's lists): renamed or inlined?")
    if no_sram1 and in_sram1(lo, hi):
        bad.append(f"  .iram0.text ends at {hi:#x}, {hi - SRAM1_START:,} B into the SRAM1 window: the hot set does not fit IRAM proper")
    if bad:
        print("IRAM placement: hot functions outside IRAM or missing:\n" + "\n".join(bad))
        sys.exit(1)
    s1 = f", {hi - SRAM1_START:,} B of it in SRAM1" if in_sram1(lo, hi) else ""
    n = sum(1 for pat, why in required if psi or not ("opendmd_psi" in pat or "Formulas only" in why))
    left = f", {SRAM1_START - hi:,} B of IRAM left" if hi < SRAM1_START and lo < CLASSIC_IRAM_END else ""
    print(f"IRAM placement: {n} hot functions in .iram0.text ({hi - lo:,} B{s1}{left}){'' if psi else ', a build without Formulas'}")


if __name__ == "__main__":
    main()
