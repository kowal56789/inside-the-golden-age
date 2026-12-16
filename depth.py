"""
depth.py - Depth Anything 3 (DA3MONO-LARGE, Apache 2.0) on paintings from manifest.csv.

Usage (PowerShell, inside the da3env environment):
    python depth.py <dataset_folder>           -> 20 random paintings (test)
    python depth.py <dataset_folder> --all     -> every painting

Outputs (in the dataset folder):
    depth\\<id>.npy          - raw depth array (float32) for later analysis
    depth_previews\\<id>.png - painting and depth map side by side, to check by eye
                              (depth map: bright = one end of the range, dark = the other;
                               check on a few images which way round 'near' is)
"""
import csv
import random
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from depth_anything_3.api import DepthAnything3

MODEL = "depth-anything/DA3MONO-LARGE"
SAMPLE_SIZE = 20
Image.MAX_IMAGE_PIXELS = None


def to_preview(painting_path, depth, out_path):
    with Image.open(painting_path) as im:
        im = im.convert("RGB")
        im.thumbnail((400, 400))
        thumb = im.copy()
    d = depth.astype(np.float32)
    # Rank-based (histogram-equalised) display: shows the depth ORDER of every
    # region evenly, so one extreme strip (frame edge, light border) can no longer
    # squash the rest of the painting into black. The raw .npy is untouched.
    flat = d.ravel()
    ranks = np.empty_like(flat)
    ranks[np.argsort(flat, kind="stable")] = np.linspace(0, 1, flat.size, dtype=np.float32)
    d = ranks.reshape(d.shape)
    depth_img = Image.fromarray((d * 255).astype(np.uint8)).resize(thumb.size)
    canvas = Image.new("RGB", (thumb.width * 2 + 10, thumb.height), "white")
    canvas.paste(thumb, (0, 0))
    canvas.paste(depth_img.convert("RGB"), (thumb.width + 10, 0))
    canvas.save(out_path)


def redo_previews(root):
    """Rebuild previews from saved .npy files - no model, takes seconds."""
    with open(root / "manifest.csv", encoding="utf-8") as f:
        paths = {r["id"]: root / r["relpath"] for r in csv.DictReader(f)}
    prev_dir = root / "depth_previews"
    prev_dir.mkdir(exist_ok=True)
    files = sorted((root / "depth").glob("*.npy"))
    for npy in files:
        depth = np.load(npy)
        print(f"  {npy.stem}: depth min {depth.min():.3f}  median {np.median(depth):.3f}  max {depth.max():.3f}")
        to_preview(paths[npy.stem], depth, prev_dir / f"{npy.stem}.png")
    print(f"Rebuilt {len(files)} previews in {prev_dir}")


def main(root, use_all, sample_n=SAMPLE_SIZE):
    manifest = root / "manifest.csv"
    if not manifest.exists():
        sys.exit(f"No manifest.csv in {root} - run make_manifest.py first.")
    with open(manifest, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if not r["duplicate_of"]]
    if not use_all:
        random.seed(42)
        rows = random.sample(rows, min(sample_n, len(rows)))

    if not torch.cuda.is_available():
        print("WARNING: no GPU found by PyTorch - this will be very slow. Check the torch install.")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Loading {MODEL} on {device} (first run downloads the model)...")
    model = DepthAnything3.from_pretrained(MODEL).to(device=device)

    depth_dir = root / "depth"
    prev_dir = root / "depth_previews"
    depth_dir.mkdir(exist_ok=True)
    prev_dir.mkdir(exist_ok=True)

    print(f"Running depth on {len(rows)} paintings...")
    for n, r in enumerate(rows, 1):
        img = root / r["relpath"]
        out_npy = depth_dir / f"{r['id']}.npy"
        if out_npy.exists():
            continue  # already done - lets you stop and restart a long run
        try:
            with torch.no_grad():
                pred = model.inference([str(img)])
            depth = np.asarray(pred.depth[0], dtype=np.float32)
            np.save(out_npy, depth)
            to_preview(img, depth, prev_dir / f"{r['id']}.png")
        except Exception as e:
            print(f"  ! {r['relpath']}: {e}")
            continue
        if n % 10 == 0 or n == len(rows):
            print(f"  {n}/{len(rows)}")
    print(f"Done. Depth arrays in {depth_dir}, previews in {prev_dir}")


if __name__ == "__main__":
    usage = "Usage: python depth.py <dataset_folder> [--all | --previews | --n N]"
    argv = sys.argv[1:]
    sample_n = SAMPLE_SIZE
    if "--n" in argv:
        i = argv.index("--n")
        try:
            sample_n = int(argv[i + 1])
        except (IndexError, ValueError):
            sys.exit(usage)
        del argv[i:i + 2]
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(usage)
    if "--previews" in argv:
        redo_previews(Path(args[0]))
    else:
        main(Path(args[0]), "--all" in argv, sample_n)
