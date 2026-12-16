"""
lines_edges.py - deep-learning line/edge detectors from controlnet_aux on the 20 sample paintings.
  M-LSD   : deep straight-line segment detector (replacement for DeepLSD / OpenCV LSD)
  Lineart : turns the painting into a line drawing (contours, folds, outlines)

Previews:  mlsd_previews\\<id>.png     original | straight lines over dimmed painting
           lineart_previews\\<id>.png  original | line drawing

Usage (models_env):
    python lines_edges.py DATASET
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps

warnings.filterwarnings("ignore")
from controlnet_aux import MLSDdetector, LineartDetector  # noqa: E402

from sample20 import load_sample, side_by_side, parse_args  # noqa: E402

MAX_SIDE = 1024
DETECT_RES = 768


def main(root, sample_n=20):
    root = Path(root)
    mlsd_dir = root / "mlsd_previews"
    line_dir = root / "lineart_previews"
    mlsd_dir.mkdir(exist_ok=True)
    line_dir.mkdir(exist_ok=True)
    rows = load_sample(root, sample_n)
    todo = [r for r in rows
            if not ((mlsd_dir / f"{r['id']}.png").exists() and (line_dir / f"{r['id']}.png").exists())]
    print(f"{len(rows)} in sample, {len(rows) - len(todo)} already done, {len(todo)} to run")
    if not todo:
        return
    device = "cuda" if torch.cuda.is_available() else "cpu"

    mlsd = MLSDdetector.from_pretrained("lllyasviel/Annotators").to(device)
    lineart = LineartDetector.from_pretrained("lllyasviel/Annotators").to(device)

    for n, r in enumerate(todo, 1):
        im = Image.open(r["path"]).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))

        # M-LSD: white lines on black -> draw in yellow over the dimmed painting
        lines = mlsd(im, thr_v=0.1, thr_d=0.1, detect_resolution=DETECT_RES,
                     image_resolution=max(im.size)).resize(im.size).convert("L")
        mask = np.asarray(lines) > 64
        canvas = (np.asarray(im) * 0.35).astype(np.uint8).copy()
        canvas[mask] = (255, 220, 0)
        side_by_side([im, Image.fromarray(canvas)]).save(mlsd_dir / f"{r['id']}.png")

        # Lineart: white lines on black -> invert to dark lines on white paper
        drawing = lineart(im, coarse=False, detect_resolution=DETECT_RES,
                          image_resolution=max(im.size)).resize(im.size).convert("L")
        side_by_side([im, ImageOps.invert(drawing)]).save(line_dir / f"{r['id']}.png")

        print(f"  {n}/{len(todo)}  {mask.mean() * 100:4.1f}% line pixels  {r['relpath']}")
    print(f"Done - previews in {mlsd_dir} and {line_dir}")


if __name__ == "__main__":
    folder, sample_n = parse_args(sys.argv, "Usage: python lines_edges.py <dataset_folder> [--n N]")
    main(folder, sample_n)
