"""
marigold_lighting.py - Marigold-IID Lighting (prs-eth/marigold-iid-lighting-v1-1) on the 20 sample paintings.
Diffusion-based intrinsic decomposition into albedo (colour without light), shading (light and shadow)
and residual (highlights / non-diffuse light such as gloss and shine).

Preview per painting: original | albedo | shading | residual

Usage (models_env):
    python marigold_lighting.py DATASET
"""
import os
import sys
import warnings
from pathlib import Path

os.environ.setdefault("HF_HOME", str(Path(__file__).resolve().parent / "models_env" / "hf_home"))  # weights stay in models_env
warnings.filterwarnings("ignore")

import torch  # noqa: E402
from PIL import Image  # noqa: E402
from diffusers import MarigoldIntrinsicsPipeline  # noqa: E402

from sample20 import load_sample, side_by_side  # noqa: E402

MAX_SIDE = 1024
MODEL = "prs-eth/marigold-iid-lighting-v1-1"


def main(root):
    root = Path(root)
    out_dir = root / "marigold_previews"
    out_dir.mkdir(exist_ok=True)
    pipe = MarigoldIntrinsicsPipeline.from_pretrained(MODEL, variant="fp16", torch_dtype=torch.float16).to("cuda")
    pipe.set_progress_bar_config(disable=True)

    for n, r in enumerate(load_sample(root), 1):
        im = Image.open(r["path"]).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))

        out = pipe(im, generator=torch.Generator("cuda").manual_seed(42))
        vis = pipe.image_processor.visualize_intrinsics(out.prediction, pipe.target_properties)[0]
        parts = [vis[k] for k in ("albedo", "shading", "residual") if k in vis]

        side_by_side([im] + parts).save(out_dir / f"{r['id']}.png")
        print(f"  {n}/20  {r['relpath']}")
    print(f"Done - previews in {out_dir}  (panels: original | {' | '.join(k for k in ('albedo', 'shading', 'residual') if k in vis)})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python marigold_lighting.py <dataset_folder>")
    main(sys.argv[1])
