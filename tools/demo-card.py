# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///
"""Build the web demo's card: nothing third-party, all of it ours.

    uv run tools/demo-card.py OUT_DIR [--sim PATH]

- gifs/Demoscene/: recordings of Formulas (opendmd-web/formulas/*.psi),
  drawn by the simulator's raw canvas (--screenshot-canvas) a frame at a time.
- gifs/Originals/: OpenDMD's own pixel-art GIFs (art/, CC BY-SA 4.0), as they are.
- filelist.txt: the demo's "All files", the originals and every third
  Formula; sets/: two more playlists, Demoscene and Originals.
- index.json: every file and its size, which the demo reads instead of a
  directory listing.

Recordings already in OUT_DIR are kept: delete the directory to redo them
(the old FX_* ones from the built-in effects are removed, and what an older
card had and this one does not).
"""

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "art"

# OpenDMD's Formulas, one file each: a header of comments (author, licence,
# `-- bundle`), then the formula, whose `name "…"` line names it.
FORMULAS = ROOT / "opendmd-web/formulas"

# (file title, Formula name (its name line in opendmd-web/formulas/), --formula-opts, frames at 40 ms).
# Only whole-picture Formulas: none of the looks meant to sit over a GIF.
RECORD = [
    # The full-screen ones first: the Demoscene playlist opens on them (and
    # the site's site-smoke demo checks read the panel's colour while they play).
    ("Tunnel", "Tunnel", "", 75),
    ("Plasma", "Plasma", "", 75),
    ("Rotozoom", "Rotozoom", "", 75),
    ("Kaleidoscope", "Kaleidoscope", "", 75),
    ("Rotozoom_Floor", "Rotozoom floor", "", 75),
    ("Time_Gate", "Time gate", "", 75),
    ("Copper_Bars", "Copper bars", "", 75),
    ("Endless_Road", "Endless road", "", 75),
    ("Rings", "Rings", "", 75),
    ("Starfield", "Starfield", "", 75),
    ("Wireframe_Cube", "Wireframe cube", "", 75),
]
# OpenDMD's own GIFs (art/README.md), in the order they play.
ORIGINALS = ["Arcade_Cat", "Lighthouse", "Whale_and_Calf", "Pinball", "Marsh_Chick", "Blacksmith", "Heron", "Cargo_Ship"]
# (No Formula paths in the playlists: the demo's in-browser preview cannot
# draw them and skips them; the Formulas are the Demoscene GIFs, recorded
# here.)


def formula_src(name: str) -> str:
    """The source of the example Formula called `name` (without the file's
    header); fails if there is none."""
    for p in sorted(FORMULAS.glob("*.psi")):
        lines = p.read_text(encoding="utf-8").split("\n")
        while lines and lines[0].startswith(("-- author:", "-- licence:", "-- license:", "-- bundle")):
            lines.pop(0)
        if f'name "{name}"' in lines:
            return "\n".join(lines)
    raise SystemExit(f"demo-card: no Formula named {name!r} in {FORMULAS}")


def record(sim: Path, card: Path, name: str, opts: str, frames: int, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "f.png"
        psi = Path(tmp) / "f.psi"
        psi.write_text(formula_src(name))
        play = ["--formula", psi] + (["--formula-opts", opts] if opts else [])
        shots = []
        for i in range(frames):
            subprocess.run([sim, "--root", card, *play, "--screenshot-canvas", png, "--screenshot-at", str(i * 40)],
                           check=True, capture_output=True)
            shots.append(Image.open(png).convert("RGB").quantize(64, dither=Image.Dither.NONE))
    shots[0].save(out, save_all=True, append_images=shots[1:], duration=40, loop=0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--sim", type=Path, default=ROOT / "opendmd-sim/target/release/opendmd-sim")
    a = ap.parse_args()
    card: Path = a.out
    (card / "gifs/Demoscene").mkdir(parents=True, exist_ok=True)
    (card / "gifs/Originals").mkdir(parents=True, exist_ok=True)
    (card / "sets").mkdir(exist_ok=True)
    # The simulator wants a card root with a filelist, even to play one thing.
    if not (card / "filelist.txt").exists():
        (card / "filelist.txt").write_text("")

    fx = []
    for old in (card / "gifs/Demoscene").glob("FX_*.gif"):
        old.unlink()
    for title, name, opts, n in RECORD:
        formula_src(name)  # fail loudly on a missing name, even for a kept recording
        out = card / f"gifs/Demoscene/Formula_{title}_01.gif"
        if not out.exists():
            print(f"recording {out.name} ({n} frames)")
            record(a.sim, card, name, opts, n, out)
        fx.append(f"/gifs/Demoscene/{out.name}")
    originals = []
    for name in ORIGINALS:
        shutil.copyfile(ART / f"{name}.gif", card / f"gifs/Originals/{name}.gif")
        originals.append(f"/gifs/Originals/{name}.gif")

    (card / "filelist.txt").write_text("\n".join(originals + fx[::3]) + "\n")
    (card / "sets/Demoscene.txt").write_text("\n".join(fx) + "\n")
    (card / "sets/Originals.txt").write_text("\n".join(originals) + "\n")
    # (An older card's folder and playlists.)
    shutil.rmtree(card / "gifs/Kenney", ignore_errors=True)
    for old in ("Sprites and Clock", "Sprites"):
        (card / f"sets/{old}.txt").unlink(missing_ok=True)

    files = sorted(p for p in card.rglob("*") if p.is_file() and p.name != "index.json")
    index = [{"path": "/" + p.relative_to(card).as_posix(), "size": p.stat().st_size} for p in files]
    (card / "index.json").write_text(json.dumps(index, indent=0) + "\n")
    print(f"{card}: {len(index)} files, {sum(f['size'] for f in index):,} B")


if __name__ == "__main__":
    main()
