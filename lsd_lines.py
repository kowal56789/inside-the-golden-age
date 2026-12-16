"""
lsd_lines.py - straight line segments with OpenCV's LSD (classic Line Segment Detector),
used instead of DeepLSD (DeepLSD needs a C++ build that this laptop can't do yet).
Runs on the same 20 sample paintings. Preview per painting: original | detected lines.
Short segments (< 3% of the image diagonal) are dropped to cut texture noise.

Usage (models_env):
    python lsd_lines.py DATASET
"""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from sample20 import load_sample, side_by_side

MAX_SIDE = 1024
MIN_LEN_FRAC = 0.03


def main(root):
    root = Path(root)
    out_dir = root / "lsd_previews"
    out_dir.mkdir(exist_ok=True)
    lsd = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)

    for n, r in enumerate(load_sample(root), 1):
        im = Image.open(r["path"]).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        rgb = np.asarray(im)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

        lines = lsd.detect(gray)[0]
        lines = np.zeros((0, 4)) if lines is None else lines.reshape(-1, 4)
        min_len = MIN_LEN_FRAC * np.hypot(*gray.shape)
        lengths = np.hypot(lines[:, 2] - lines[:, 0], lines[:, 3] - lines[:, 1])
        lines = lines[lengths >= min_len]

        canvas = (rgb * 0.35).astype(np.uint8).copy()
        for x1, y1, x2, y2 in lines.astype(int):
            cv2.line(canvas, (x1, y1), (x2, y2), (255, 220, 0), 2, cv2.LINE_AA)

        side_by_side([im, Image.fromarray(canvas)]).save(out_dir / f"{r['id']}.png")
        print(f"  {n}/20  {len(lines):4d} lines  {r['relpath']}")
    print(f"Done - previews in {out_dir}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python lsd_lines.py <dataset_folder>")
    main(sys.argv[1])
