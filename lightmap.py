"""
lightmap.py - simple light/dark analysis (no AI model) on the 20 sample paintings.
Uses the painting's own brightness (L channel of CIELAB), i.e. what the painter actually painted.

Preview per painting:  original | light map
  light map: brightness as a heat map, outlined brightest 10% (white) and darkest 25% (blue),
             green cross = "light focus", the centre of the brightest area
Also writes lightmap_stats.csv: mean brightness, contrast, % dark area, % bright area, light focus position.

Usage (models_env):
    python lightmap.py DATASET
"""
import csv
import math
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from sample20 import load_sample, side_by_side

MAX_SIDE = 1024


def main(root):
    root = Path(root)
    out_dir = root / "lightmap_previews"
    out_dir.mkdir(exist_ok=True)
    stats = []

    for n, r in enumerate(load_sample(root), 1):
        im = Image.open(r["path"]).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        rgb = np.asarray(im)
        h, w = rgb.shape[:2]

        L = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[..., 0].astype(np.float32) / 255.0 * 100  # 0-100
        sigma = max(h, w) / 40
        L_smooth = cv2.GaussianBlur(L, (0, 0), sigma)

        bright_t = np.percentile(L_smooth, 90)
        dark_t = np.percentile(L_smooth, 25)
        bright = (L_smooth >= bright_t).astype(np.uint8)
        dark = (L_smooth <= dark_t).astype(np.uint8)

        # light focus: brightness-weighted centre of the brightest 10% (where the light pools)
        ys, xs = np.nonzero(bright)
        wts = L_smooth[ys, xs] - bright_t + 1e-3
        fx, fy = float((xs * wts).sum() / wts.sum()), float((ys * wts).sum() / wts.sum())

        heat = cv2.applyColorMap((np.clip(L_smooth / 100, 0, 1) * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
        heat = cv2.cvtColor(heat, cv2.COLOR_BGR2RGB)
        for mask, colour in ((bright, (255, 255, 255)), (dark, (80, 160, 255))):
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(heat, contours, -1, colour, 2, cv2.LINE_AA)

        mark = max(6, min(h, w) // 40)
        cv2.drawMarker(heat, (int(fx), int(fy)), (0, 255, 120), cv2.MARKER_CROSS, mark * 2, 4, cv2.LINE_AA)
        cv2.circle(heat, (int(fx), int(fy)), mark, (0, 255, 120), 3, cv2.LINE_AA)

        side_by_side([im, Image.fromarray(heat)]).save(out_dir / f"{r['id']}.png")
        stats.append({
            "id": r["id"], "relpath": r["relpath"],
            "mean_brightness": round(float(L.mean()), 1),
            "contrast_std": round(float(L.std()), 1),
            "pct_dark_L_below_25": round(float((L < 25).mean() * 100), 1),
            "pct_bright_L_above_75": round(float((L > 75).mean() * 100), 1),
            "light_focus_x_pct": round(fx / w * 100, 1),  # 0 = left edge, 100 = right edge
            "light_focus_y_pct": round(fy / h * 100, 1),  # 0 = top, 100 = bottom
        })
        print(f"  {n}/20  mean L {stats[-1]['mean_brightness']:5.1f}  {r['relpath']}")

    with open(out_dir / "lightmap_stats.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(stats[0]))
        wr.writeheader()
        wr.writerows(stats)
    print(f"Done - previews and lightmap_stats.csv in {out_dir}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python lightmap.py <dataset_folder>")
    main(sys.argv[1])
