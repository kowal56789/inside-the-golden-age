"""
light_direction.py - where does the light come from? (shape-from-shading, Lambertian fit)
on the same 20 sample paintings as the other tests.

Method (as in Johnson & Stork's lighting analyses of paintings, but automatic):
  1. Depth Anything 3 depth map -> surface normals (which way each bit of surface faces)
  2. brightness of the painting (CIELAB L)
  3. least-squares fit  brightness = v . normal + ambient   ->  v = light direction
  Done once for the whole painting (big arrow) and per grid cell (small arrows).
  Matte surfaces + one main light are assumed. Left/right and up/down are the reliable
  parts; the elevation (how far in front of the picture plane) is only a rough guess.

Preview per painting:  painting with arrows | surface-normal map (what the fit "sees")
  big white arrow  = overall light direction (arrow points from the light into the scene)
  small arrows     = local fits per grid cell; green = agrees with overall (<45 deg), red = disagrees
Also lightdir_previews\\light_direction.csv: angle, label, elevation, fit quality, agreement.

Depth: re-uses depth\\<id>.npy from depth.py when present; otherwise computes it in memory
(nothing is written to the depth folder).

Usage (da3env312 - needs Depth Anything 3):
    python light_direction.py DATASET
"""
import csv
import math
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from sample20 import load_sample, side_by_side

WORK_SIDE = 384      # analysis resolution (long side)
GRID = 6             # local fits: GRID x GRID cells (along the long side)
Z_RANGE = 0.5        # depth range mapped to this fraction of the image width (affects elevation only)
MIN_PIXELS = 150
SLANT_MIN = 0.3      # only surfaces turned at least ~17 deg away from facing the viewer


def compass_label(angle):
    names = ["right", "upper right", "top", "upper left", "left", "lower left", "bottom", "lower right"]
    return names[int(((angle + 22.5) % 360) // 45)]


def fit_light(n, L, mask):
    """least squares: L = vx*nx + vy*ny + vz*nz + b  over masked pixels -> (v, r2) or None"""
    if mask.sum() < MIN_PIXELS:
        return None
    A = np.column_stack([n[mask], np.ones(mask.sum())])
    y = L[mask]
    if np.linalg.cond(A) > 1e4:  # surface normals too uniform to tell anything
        return None
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    pred = A @ coef
    r2 = 1 - ((y - pred) ** 2).sum() / (((y - y.mean()) ** 2).sum() + 1e-9)
    return coef[:3], r2


def image_angle(v):
    """image-plane angle of the light: 0 = from right, 90 = from top (y axis points down in images)"""
    return (math.degrees(math.atan2(-v[1], v[0])) + 360) % 360


def draw_arrow(img, cx, cy, v, length, colour, thick):
    u = np.array([v[0], v[1]], dtype=np.float64)
    norm = np.linalg.norm(u)
    if norm < 1e-9:
        return
    u /= norm
    start = (int(cx + u[0] * length), int(cy + u[1] * length))   # light side
    end = (int(cx - u[0] * length * 0.3), int(cy - u[1] * length * 0.3))
    cv2.arrowedLine(img, start, end, (0, 0, 0), thick + 3, cv2.LINE_AA, tipLength=0.3)
    cv2.arrowedLine(img, start, end, colour, thick, cv2.LINE_AA, tipLength=0.3)


def main(root):
    root = Path(root)
    out_dir = root / "lightdir_previews"
    out_dir.mkdir(exist_ok=True)
    model = None
    rows_out = []

    for k, r in enumerate(load_sample(root), 1):
        im = Image.open(r["path"]).convert("RGB")
        im.thumbnail((WORK_SIDE, WORK_SIDE))
        w, h = im.size
        rgb = np.asarray(im)

        npy = root / "depth" / f"{r['id']}.npy"
        if npy.exists():
            depth = np.load(npy).astype(np.float32)
            src = "saved"
        else:
            if model is None:
                import torch
                from depth_anything_3.api import DepthAnything3
                print("Loading Depth Anything 3 for paintings without saved depth...")
                model = DepthAnything3.from_pretrained("depth-anything/DA3MONO-LARGE").to(
                    "cuda" if torch.cuda.is_available() else "cpu")
            import torch
            with torch.no_grad():
                depth = np.asarray(model.inference([str(r["path"])]).depth[0], dtype=np.float32)
            src = "computed"

        # depth -> surface normals (z grows away from the viewer)
        z = cv2.resize(depth, (w, h), interpolation=cv2.INTER_AREA)
        lo, hi = np.percentile(z, [5, 95])
        z = (z - lo) / (hi - lo + 1e-9) * (Z_RANGE * w)
        z = cv2.GaussianBlur(z, (0, 0), 2.0)
        zx = cv2.Sobel(z, cv2.CV_32F, 1, 0, ksize=3) / 8
        zy = cv2.Sobel(z, cv2.CV_32F, 0, 1, ksize=3) / 8
        n = np.dstack([zx, zy, np.ones_like(z)])          # third component = facing the viewer
        n /= np.linalg.norm(n, axis=2, keepdims=True)

        L = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[..., 0].astype(np.float32) / 255 * 100
        L = cv2.GaussianBlur(L, (0, 0), 1.5)

        # leave out: near-black areas (no light information), clipped highlights,
        # and depth jumps (object edges, where normals are meaningless)
        # and flat planes (walls, floors, sky): their brightness changes come from paint, not from
        # which way they face. Only clearly turned/curved surfaces (figures, objects, outlines) are used.
        grad = np.hypot(zx, zy)
        slant = np.hypot(n[..., 0], n[..., 1])
        valid = (L > 6) & (L < 97) & (grad < np.percentile(grad, 97)) & (slant > SLANT_MIN)

        res = fit_light(n, L, valid)
        panel = rgb.copy()
        cell = max(w, h) / GRID
        local_angles = []
        if res is not None:
            v, r2 = res
            ang = image_angle(v)
            elev = math.degrees(math.atan2(v[2], math.hypot(v[0], v[1])))
            for gy in range(int(math.ceil(h / cell))):
                for gx in range(int(math.ceil(w / cell))):
                    y0, y1 = int(gy * cell), int(min(h, (gy + 1) * cell))
                    x0, x1 = int(gx * cell), int(min(w, (gx + 1) * cell))
                    m = np.zeros_like(valid)
                    m[y0:y1, x0:x1] = valid[y0:y1, x0:x1]
                    lr = fit_light(n, L, m)
                    if lr is None or lr[1] < 0.1:
                        continue
                    a = image_angle(lr[0])
                    local_angles.append(a)
                    diff = abs((a - ang + 180) % 360 - 180)
                    colour = (60, 220, 90) if diff < 45 else (230, 60, 60)
                    draw_arrow(panel, (x0 + x1) / 2, (y0 + y1) / 2, lr[0], cell * 0.35, colour, 2)
            draw_arrow(panel, w / 2, h / 2, v, min(w, h) * 0.32, (255, 255, 255), 4)
            # agreement: how much the local arrows point the same way (1 = all identical, 0 = random)
            if local_angles:
                rad = np.radians(local_angles)
                agree = float(np.hypot(np.cos(rad).mean(), np.sin(rad).mean()))
            else:
                agree = float("nan")
            label = compass_label(ang)
            text = f"light from {label} ({ang:.0f} deg), fit R2 {r2:.2f}"
        else:
            ang = elev = r2 = agree = float("nan")
            label = "undetermined"
            text = "light direction: undetermined (flat depth)"

        cv2.putText(panel, text, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(panel, text, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
        normal_vis = ((n * 0.5 + 0.5) * 255).astype(np.uint8)  # red = faces right, green = faces down

        side_by_side([Image.fromarray(panel), Image.fromarray(normal_vis)], height=500).save(
            out_dir / f"{r['id']}.png")
        rows_out.append({
            "id": r["id"], "relpath": r["relpath"], "depth": src,
            "light_angle_deg": round(ang, 0) if not math.isnan(ang) else "",
            "light_from": label,
            "elevation_deg_rough": round(elev, 0) if not math.isnan(elev) else "",
            "fit_r2": round(r2, 2) if not math.isnan(r2) else "",
            "local_agreement_0to1": round(agree, 2) if not math.isnan(agree) else "",
            "local_fits": len(local_angles),
        })
        print(f"  {k}/20  {label:13s}  R2 {rows_out[-1]['fit_r2']}  agree {rows_out[-1]['local_agreement_0to1']}  ({src})  {r['relpath']}")

    with open(out_dir / "light_direction.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows_out[0]))
        wr.writeheader()
        wr.writerows(rows_out)
    print(f"Done - previews and light_direction.csv in {out_dir}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python light_direction.py <dataset_folder>")
    main(sys.argv[1])
