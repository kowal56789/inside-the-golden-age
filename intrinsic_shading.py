"""
intrinsic_shading.py - Intrinsic image decomposition (compphoto/Intrinsic, v2) on 20 sample paintings.
Splits each painting into albedo (the "paint colour" without light) and diffuse shading (light and shadow).
Preview per painting: original | albedo | shading.

Usage (models_env):
    python intrinsic_shading.py DATASET
"""
import os
import sys
from pathlib import Path

# keep torch.hub downloads + the trusted-repo list inside models_env (not shared with other environments)
os.environ.setdefault("TORCH_HOME", str(Path(__file__).resolve().parent / "models_env" / "torch_home"))

import numpy as np
from PIL import Image
from intrinsic.pipeline import load_models, run_pipeline

from sample20 import load_sample, side_by_side

MAX_SIDE = 1024


def to_view(arr, percentile=None):
    """linear float array -> displayable 8-bit sRGB-ish image"""
    arr = np.asarray(arr, dtype=np.float32)
    if percentile:
        arr = arr / (np.percentile(arr, percentile) + 1e-6)
    arr = np.clip(arr, 0, 1) ** (1 / 2.2)
    if arr.ndim == 3 and arr.shape[2] == 1:
        arr = arr[..., 0]
    return Image.fromarray((arr * 255).astype(np.uint8))


def main(root):
    root = Path(root)
    out_dir = root / "intrinsic_previews"
    out_dir.mkdir(exist_ok=True)
    models = load_models("v2")

    for n, r in enumerate(load_sample(root), 1):
        im = Image.open(r["path"]).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        img = np.asarray(im).astype(np.float32) / 255.0

        res = run_pipeline(models, img)
        albedo = to_view(res["hr_alb"])
        shading = to_view(res["dif_shd"], percentile=99)

        side_by_side([im, albedo, shading]).save(out_dir / f"{r['id']}.png")
        print(f"  {n}/20  {r['relpath']}")
    print(f"Done - previews in {out_dir}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python intrinsic_shading.py <dataset_folder>")
    main(sys.argv[1])
