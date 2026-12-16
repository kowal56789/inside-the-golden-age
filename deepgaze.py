"""
deepgaze.py - DeepGaze IIE saliency (where viewers are predicted to look) on 20 sample paintings.
Preview per painting: original | predicted fixation density as a heat overlay.

Usage (models_env):
    python deepgaze.py DATASET
"""
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy.ndimage import zoom
from scipy.special import logsumexp
import matplotlib.cm as cm
import deepgaze_pytorch

from sample20 import load_sample, side_by_side, parse_args

CENTERBIAS = Path(__file__).resolve().parent / "models_env" / "centerbias_mit1003.npy"
MAX_SIDE = 1024


def main(root, sample_n=20):
    root = Path(root)
    out_dir = root / "deepgaze_previews"
    out_dir.mkdir(exist_ok=True)
    rows = load_sample(root, sample_n)
    todo = [r for r in rows if not (out_dir / f"{r['id']}.png").exists()]
    print(f"{len(rows)} in sample, {len(rows) - len(todo)} already done, {len(todo)} to run")
    if not todo:
        return
    device = "cuda" if torch.cuda.is_available() else "cpu"
    # DeepGaze IIE = the official PyTorch release of DeepGaze II (original VGG version is not in the package)
    model = deepgaze_pytorch.DeepGazeIIE(pretrained=True).to(device).eval()
    cb_template = np.load(CENTERBIAS)

    for n, r in enumerate(todo, 1):
        im = Image.open(r["path"]).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        img = np.asarray(im).astype(np.float32)
        h, w = img.shape[:2]

        cb = zoom(cb_template, (h / cb_template.shape[0], w / cb_template.shape[1]), order=0, mode="nearest")
        cb -= logsumexp(cb)

        with torch.no_grad():
            x = torch.tensor(img.transpose(2, 0, 1)[None], device=device)
            c = torch.tensor(cb[None], device=device)
            log_density = model(x, c)[0, 0].cpu().numpy()

        dens = np.exp(log_density)
        dens = (dens - dens.min()) / (dens.max() - dens.min() + 1e-12)
        heat = (cm.inferno(dens)[..., :3] * 255).astype(np.uint8)
        overlay = Image.blend(im, Image.fromarray(heat), 0.6)

        side_by_side([im, overlay]).save(out_dir / f"{r['id']}.png")
        print(f"  {n}/{len(todo)}  {r['relpath']}")
    print(f"Done - previews in {out_dir}")


if __name__ == "__main__":
    folder, sample_n = parse_args(sys.argv, "Usage: python deepgaze.py <dataset_folder> [--n N]")
    main(folder, sample_n)
