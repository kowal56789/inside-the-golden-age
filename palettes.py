"""
palettes.py - extracts the main colours of each painting.
Reads manifest.csv (from make_manifest.py), skips duplicates.

Usage (PowerShell):
    python palettes.py DATASET            -> random 20 paintings (test)
    python palettes.py DATASET --all      -> every painting

Outputs (in the dataset folder):
    palettes.csv       - id, source, relpath, then colour1_hex, colour1_pct ... colour6
    palette_previews\\ - one PNG per painting: small image + colour bar, to check by eye

Method: k-means clustering in CIELAB colour space (distances there match how
humans see colour differences), on a downsized copy of each painting.
Needs only pillow + numpy (numpy came with imagehash).
"""
import csv
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

K = 6            # number of colours per painting
SAMPLE_SIZE = 20
THUMB = 200      # resize longest side to this before clustering (fast, enough detail)
Image.MAX_IMAGE_PIXELS = None


# ---- colour conversion sRGB <-> CIELAB (D65) ----
M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
M_INV = np.linalg.inv(M)
WHITE = np.array([0.95047, 1.0, 1.08883])


def rgb_to_lab(rgb):
    c = rgb / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ M.T / WHITE
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[:, 1] - 16, 500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2])], axis=1)


def lab_to_rgb(lab):
    fy = (lab[:, 0] + 16) / 116
    fx = fy + lab[:, 1] / 500
    fz = fy - lab[:, 2] / 200
    f = np.stack([fx, fy, fz], axis=1)
    xyz = np.where(f ** 3 > 0.008856, f ** 3, (f - 16 / 116) / 7.787) * WHITE
    c = xyz @ M_INV.T
    c = np.where(c > 0.0031308, 1.055 * np.clip(c, 0, None) ** (1 / 2.4) - 0.055, 12.92 * c)
    return np.clip(c * 255, 0, 255).round().astype(int)


def kmeans(x, k, iters=25, seed=0):
    rng = np.random.default_rng(seed)
    # k-means++ initialisation
    centres = [x[rng.integers(len(x))]]
    for _ in range(k - 1):
        d = np.min(((x[:, None] - np.array(centres)[None]) ** 2).sum(-1), axis=1)
        centres.append(x[rng.choice(len(x), p=d / d.sum())])
    centres = np.array(centres)
    for _ in range(iters):
        labels = ((x[:, None] - centres[None]) ** 2).sum(-1).argmin(1)
        new = np.array([x[labels == i].mean(0) if np.any(labels == i) else centres[i] for i in range(k)])
        if np.allclose(new, centres):
            break
        centres = new
    counts = np.bincount(labels, minlength=k)
    return centres, counts


def palette(path):
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((THUMB, THUMB))
        thumb = im.copy()
    px = np.asarray(thumb).reshape(-1, 3).astype(float)
    centres, counts = kmeans(rgb_to_lab(px), K)
    order = np.argsort(-counts)
    rgb = lab_to_rgb(centres[order])
    pct = counts[order] / counts.sum() * 100
    return thumb, rgb, pct


def preview(thumb, rgb, pct, out):
    w, h = thumb.size
    bar_h = 40
    canvas = Image.new("RGB", (w, h + bar_h), "white")
    canvas.paste(thumb, (0, 0))
    d = ImageDraw.Draw(canvas)
    x = 0
    for c, p in zip(rgb, pct):
        wpx = round(w * p / 100)
        d.rectangle([x, h, x + wpx, h + bar_h], fill=tuple(int(v) for v in c))
        x += wpx
    canvas.save(out)


def main(root, use_all):
    manifest = root / "manifest.csv"
    if not manifest.exists():
        sys.exit(f"No manifest.csv in {root} - run make_manifest.py first.")
    with open(manifest, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if not r["duplicate_of"]]
    if not use_all:
        random.seed(42)
        rows = random.sample(rows, min(SAMPLE_SIZE, len(rows)))
    print(f"Extracting {K}-colour palettes for {len(rows)} paintings...")

    prev_dir = root / "palette_previews"
    prev_dir.mkdir(exist_ok=True)
    cols = ["id", "source", "relpath"]
    for i in range(1, K + 1):
        cols += [f"colour{i}_hex", f"colour{i}_pct"]

    out_rows = []
    for n, r in enumerate(rows, 1):
        try:
            thumb, rgb, pct = palette(root / r["relpath"])
        except Exception as e:
            print(f"  ! {r['relpath']}: {e}")
            continue
        row = {"id": r["id"], "source": r["source"], "relpath": r["relpath"]}
        for i, (c, p) in enumerate(zip(rgb, pct), 1):
            row[f"colour{i}_hex"] = "#{:02x}{:02x}{:02x}".format(*c)
            row[f"colour{i}_pct"] = round(float(p), 1)
        out_rows.append(row)
        preview(thumb, rgb, pct, prev_dir / f"{r['id']}.png")
        if n % 50 == 0 or n == len(rows):
            print(f"  {n}/{len(rows)}")

    with open(root / "palettes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(out_rows)
    print(f"Done. Wrote palettes.csv and {len(out_rows)} previews in {prev_dir}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit("Usage: python palettes.py <dataset_folder> [--all]")
    main(Path(args[0]), "--all" in sys.argv)
