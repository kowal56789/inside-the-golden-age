"""
okolors_palettes.py - runs Okolors on every painting in manifest.csv (duplicates skipped).

Usage (PowerShell), all on one line:
    python okolors_palettes.py <dataset_folder> <path_to_okolors.exe>            -> 20 random paintings (test), 10 colours each
    python okolors_palettes.py <dataset_folder> <path_to_okolors.exe> --all      -> every painting

Okolors settings: edit OKOLORS_ARGS below (e.g. add "-w", "0" to ignore lightness).

Outputs (in the dataset folder):
    okolors_palettes.csv      - id, source, relpath, colour1 ... colourK (hex)
    okolors_previews\\        - painting + colour bar (equal-width blocks; Okolors gives no percentages)
"""
import csv
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

OKOLORS_ARGS = ["-k", "10"]   # e.g. ["-k", "10", "-w", "0"] to ignore lightness
SAMPLE_SIZE = 20
Image.MAX_IMAGE_PIXELS = None


def run_okolors(exe, image_path):
    out = subprocess.run([str(exe), str(image_path), *OKOLORS_ARGS],
                         capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "okolors failed")
    return ["#" + h.lower() for h in out.stdout.split()]


def preview(image_path, colours, out_path):
    with Image.open(image_path) as im:
        im = im.convert("RGB")
        im.thumbnail((300, 300))
        thumb = im.copy()
    w, h = thumb.size
    bar_h = 40
    canvas = Image.new("RGB", (w, h + bar_h), "white")
    canvas.paste(thumb, (0, 0))
    d = ImageDraw.Draw(canvas)
    block = w / max(len(colours), 1)
    for i, c in enumerate(colours):
        d.rectangle([round(i * block), h, round((i + 1) * block), h + bar_h], fill=c)
    canvas.save(out_path)


def main(root, exe, use_all):
    if not exe.exists():
        sys.exit(f"okolors.exe not found at {exe}")
    manifest = root / "manifest.csv"
    if not manifest.exists():
        sys.exit(f"No manifest.csv in {root} - run make_manifest.py first.")
    with open(manifest, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if not r["duplicate_of"]]
    if not use_all:
        random.seed(42)
        rows = random.sample(rows, min(SAMPLE_SIZE, len(rows)))
    print(f"Running Okolors {' '.join(OKOLORS_ARGS)} on {len(rows)} paintings...")

    prev_dir = root / "okolors_previews"
    prev_dir.mkdir(exist_ok=True)
    out_rows, max_k = [], 0
    for n, r in enumerate(rows, 1):
        img = root / r["relpath"]
        try:
            colours = run_okolors(exe, img)
            preview(img, colours, prev_dir / f"{r['id']}.png")
        except Exception as e:
            print(f"  ! {r['relpath']}: {e}")
            continue
        max_k = max(max_k, len(colours))
        row = {"id": r["id"], "source": r["source"], "relpath": r["relpath"]}
        row.update({f"colour{i}": c for i, c in enumerate(colours, 1)})
        out_rows.append(row)
        if n % 50 == 0 or n == len(rows):
            print(f"  {n}/{len(rows)}")

    cols = ["id", "source", "relpath"] + [f"colour{i}" for i in range(1, max_k + 1)]
    with open(root / "okolors_palettes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(out_rows)
    print(f"Done. Wrote okolors_palettes.csv and {len(out_rows)} previews in {prev_dir}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        sys.exit("Usage: python okolors_palettes.py <dataset_folder> <path_to_okolors.exe> [--all]")
    main(Path(args[0]), Path(args[1]), "--all" in sys.argv)
