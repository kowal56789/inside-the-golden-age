"""
sample20.py - shared helper: the same 20 random paintings for every model test.
Same rule as depth.py / palettes.py: manifest.csv, duplicates skipped, random.seed(42).
"""
import csv
import random
from pathlib import Path

SAMPLE_SIZE = 20


def load_sample(root, n=SAMPLE_SIZE):
    """Same seed -> the first 20 of a bigger sample are the same 20 as before."""
    root = Path(root)
    manifest = root / "manifest.csv"
    if not manifest.exists():
        raise SystemExit(f"No manifest.csv in {root} - run make_manifest.py first.")
    with open(manifest, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if not r["duplicate_of"]]
    random.seed(42)
    rows = random.sample(rows, min(n, len(rows)))
    for r in rows:
        r["path"] = root / r["relpath"]
    return rows


def parse_args(argv, usage):
    """<dataset_folder> [--n N]  ->  (root, n). Default n = 20."""
    args = list(argv[1:])
    n = SAMPLE_SIZE
    if "--n" in args:
        i = args.index("--n")
        try:
            n = int(args[i + 1])
        except (IndexError, ValueError):
            raise SystemExit(usage)
        del args[i:i + 2]
    if len(args) != 1:
        raise SystemExit(usage)
    return args[0], n


def side_by_side(images, height=400):
    """Paste PIL images next to each other at the same height."""
    from PIL import Image
    resized = [im.convert("RGB").resize((max(1, round(im.width * height / im.height)), height))
               for im in images]
    out = Image.new("RGB", (sum(im.width for im in resized) + 10 * (len(resized) - 1), height), "white")
    x = 0
    for im in resized:
        out.paste(im, (x, 0))
        x += im.width + 10
    return out
