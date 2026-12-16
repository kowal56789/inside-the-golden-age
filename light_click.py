"""
light_click.py - click-the-outline light direction tool (occluding-contour method,
Johnson & Farid 2005; used by Stork & Johnson on Vermeer, de La Tour and others).

Idea: along the OUTLINE of a rounded object (face, arm, jug, apple, sleeve) the surface turns
exactly sideways, so the direction it faces is simply perpendicular to the outline - no depth
model needed. The brightness just inside the outline then tells you where the light comes from:
    brightness = Lx * normal_x + Ly * normal_y + ambient   ->  (Lx, Ly) = light direction

HOW TO USE (a window opens with the first of the 20 sample paintings):
    left click        add a point on the outline of a rounded object (click along the edge,
                      ~8-20 points, ideally around at least a quarter to half of the object)
    Backspace         undo last point
    Enter             finish this outline; then CLICK ONCE INSIDE the object
                      -> an arrow appears: where the light comes from for that object
    (repeat for 2-4 different objects per painting - agreeing arrows = one consistent light)
    c                 clear this painting's outlines
    n / b             next / back painting (saves automatically)
    Esc               save and quit
Good outlines: lit-to-shadow edge of a round shape against a background (cheek, shoulder, vase).
Avoid: straight edges, outlines touching another object, glossy highlights.

Saves into lightclick_previews\\ :
    <id>.png                  painting with your outlines and arrows
    lightclick_results.csv    one row per outline (angle, label, fit quality, normal range)
    outlines.json             your clicks (re-opening the tool shows them again)

Usage (models_env):
    python light_click.py DATASET
    ... add a number to start at that painting, e.g.  ... dataset_1 5
    ... --selftest   checks the maths on a computer-drawn sphere (no window)
"""
import csv
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

DISPLAY_SIDE = 1100   # working resolution (long side); clicks are stored in this scale
STEP = 2.0            # resample outline every 2 px
OFFSETS = (3, 4, 5, 6)  # sample brightness this many px inside the outline


# ---------------------------------------------------------------- maths
def compass_label(angle):
    names = ["right", "upper right", "top", "upper left", "left", "lower left", "bottom", "lower right"]
    return names[int(((angle + 22.5) % 360) // 45)]


def resample(pts, step=STEP):
    pts = np.asarray(pts, dtype=np.float64)
    seg = np.hypot(*np.diff(pts, axis=0).T)
    s = np.concatenate([[0], np.cumsum(seg)])
    if s[-1] < step * 3:
        return pts
    t = np.arange(0, s[-1], step)
    return np.column_stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])])


def bilinear(img, x, y):
    return cv2.remap(img, x.astype(np.float32).reshape(-1, 1), y.astype(np.float32).reshape(-1, 1),
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT).ravel()


def fit_outline(L, pts, inside):
    """occluding-contour fit -> dict(angle, r2, normal_range, n, centroid, v) or dict(error=...)"""
    if len(pts) < 4:
        return {"error": "need at least 4 points"}
    p = resample(pts)
    if len(p) < 8:
        return {"error": "outline too short"}
    k = 5  # smooth tangents a little
    xs = np.convolve(np.pad(p[:, 0], k, mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), "valid")
    ys = np.convolve(np.pad(p[:, 1], k, mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), "valid")
    tx, ty = np.gradient(xs), np.gradient(ys)
    norm = np.hypot(tx, ty) + 1e-9
    nx, ny = ty / norm, -tx / norm
    # make every normal point OUT of the object (away from the inside click)
    flip = (nx * (p[:, 0] - inside[0]) + ny * (p[:, 1] - inside[1])) < 0
    nx[flip] *= -1
    ny[flip] *= -1

    vals = np.mean([bilinear(L, p[:, 0] - nx * o, p[:, 1] - ny * o) for o in OFFSETS], axis=0)
    A = np.column_stack([nx, ny, np.ones_like(nx)])
    coef, *_ = np.linalg.lstsq(A, vals, rcond=None)
    pred = A @ coef
    r2 = 1 - ((vals - pred) ** 2).sum() / (((vals - vals.mean()) ** 2).sum() + 1e-9)

    ang_n = np.sort(np.degrees(np.arctan2(-ny, nx)) % 360)
    gaps = np.diff(np.concatenate([ang_n, [ang_n[0] + 360]]))
    normal_range = 360 - gaps.max()

    angle = (math.degrees(math.atan2(-coef[1], coef[0])) + 360) % 360
    return {"angle": angle, "r2": float(r2), "normal_range": float(normal_range), "n": len(p),
            "centroid": p.mean(axis=0), "v": coef[:2], "strength": float(np.hypot(*coef[:2]))}


def combine(fits):
    good = [f for f in fits if "angle" in f]
    if not good:
        return None, None
    rad = np.radians([f["angle"] for f in good])
    c, s = np.cos(rad).mean(), np.sin(rad).mean()
    return (math.degrees(math.atan2(s, c)) + 360) % 360, float(np.hypot(c, s))


def load_L(path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((DISPLAY_SIDE, DISPLAY_SIDE))
    rgb = np.asarray(im)
    L = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[..., 0].astype(np.float32) / 255 * 100
    return rgb, cv2.GaussianBlur(L, (0, 0), 1.2)


# ---------------------------------------------------------------- drawing / saving
def arrow_points(f, length):
    u = f["v"] / (np.linalg.norm(f["v"]) + 1e-9)
    c = f["centroid"]
    return (c + u * length), (c - u * length * 0.25)


def render_preview(rgb, outlines, fits, out_path):
    img = rgb.copy()
    h, w = img.shape[:2]
    length = max(w, h) * 0.09
    for o, f in zip(outlines, fits):
        pts = np.asarray(o["pts"], dtype=np.int32)
        cv2.polylines(img, [pts], False, (0, 255, 255), 2, cv2.LINE_AA)
        if "angle" in f:
            s, e = arrow_points(f, length)
            for col, th in (((0, 0, 0), 6), ((255, 255, 255), 3)):
                cv2.arrowedLine(img, tuple(map(int, s)), tuple(map(int, e)), col, th, cv2.LINE_AA, tipLength=0.3)
    mean_ang, agree = combine(fits)
    if mean_ang is not None:
        text = f"light from {compass_label(mean_ang)} ({mean_ang:.0f} deg), {len(fits)} outline(s), agreement {agree:.2f}"
        for col, th in (((0, 0, 0), 4), ((255, 255, 255), 1)):
            cv2.putText(img, text, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, col, th, cv2.LINE_AA)
    Image.fromarray(img).save(out_path)


def write_csv(out_dir, sample, store):
    rows = []
    for r in sample:
        outs = store.get(r["id"], [])
        if not outs:
            continue
        _, L = load_L(r["path"])
        fits = [fit_outline(L, o["pts"], o["inside"]) for o in outs]
        mean_ang, agree = combine(fits)
        for i, f in enumerate(fits, 1):
            rows.append({
                "id": r["id"], "relpath": r["relpath"], "outline": i,
                "light_angle_deg": round(f["angle"]) if "angle" in f else "",
                "light_from": compass_label(f["angle"]) if "angle" in f else f.get("error", ""),
                "fit_r2": round(f["r2"], 2) if "angle" in f else "",
                "normal_range_deg": round(f["normal_range"]) if "angle" in f else "",
                "points": f.get("n", ""),
                "painting_angle_deg": round(mean_ang) if mean_ang is not None else "",
                "painting_light_from": compass_label(mean_ang) if mean_ang is not None else "",
                "painting_agreement_0to1": round(agree, 2) if agree is not None else "",
            })
    if rows:
        with open(out_dir / "lightclick_results.csv", "w", newline="", encoding="utf-8") as fh:
            wr = csv.DictWriter(fh, fieldnames=list(rows[0]))
            wr.writeheader()
            wr.writerows(rows)


# ---------------------------------------------------------------- the clicking tool
def run_tool(root, start):
    import matplotlib
    import matplotlib.pyplot as plt
    from sample20 import load_sample

    for key in [k for k in matplotlib.rcParams if k.startswith("keymap.")]:
        matplotlib.rcParams[key] = []   # free all keys (s, q, p, l, ...) for this tool

    root = Path(root)
    out_dir = root / "lightclick_previews"
    out_dir.mkdir(exist_ok=True)
    store_path = out_dir / "outlines.json"
    store = json.loads(store_path.read_text(encoding="utf-8")) if store_path.exists() else {}
    sample = load_sample(root)

    st = {"i": max(0, min(start, len(sample) - 1)), "pts": [], "mode": "outline"}
    fig, ax = plt.subplots(figsize=(11, 8))
    fig.canvas.manager.set_window_title("Light direction - click the outline")

    def save_current():
        r = sample[st["i"]]
        store_path.write_text(json.dumps(store, indent=1), encoding="utf-8")
        rgb, L = st["rgb"], st["L"]
        outs = store.get(r["id"], [])
        if outs:
            render_preview(rgb, outs, [fit_outline(L, o["pts"], o["inside"]) for o in outs],
                           out_dir / f"{r['id']}.png")
        elif (out_dir / f"{r['id']}.png").exists():
            (out_dir / f"{r['id']}.png").unlink()
        write_csv(out_dir, sample, store)

    def redraw():
        r = sample[st["i"]]
        ax.clear()
        ax.imshow(st["rgb"])
        ax.set_axis_off()
        outs = store.get(r["id"], [])
        fits = [fit_outline(st["L"], o["pts"], o["inside"]) for o in outs]
        length = max(st["rgb"].shape[:2]) * 0.09
        for o, f in zip(outs, fits):
            p = np.asarray(o["pts"])
            ax.plot(p[:, 0], p[:, 1], "-", color="yellow", lw=2)
            if "angle" in f:
                s, e = arrow_points(f, length)
                ax.annotate("", xy=e, xytext=s, arrowprops=dict(arrowstyle="-|>", color="white", lw=3,
                                                                  mutation_scale=25))
                ax.text(*s, f"{compass_label(f['angle'])}\nR2 {f['r2']:.2f}", color="white", fontsize=9,
                        bbox=dict(facecolor="black", alpha=0.6, pad=2))
            else:
                ax.text(*p[0], f["error"], color="red", fontsize=9, bbox=dict(facecolor="white", alpha=0.8))
        if st["pts"]:
            p = np.asarray(st["pts"])
            ax.plot(p[:, 0], p[:, 1], "o-", color="cyan", lw=1.5, ms=4)
        mean_ang, agree = combine(fits)
        status = (f"LIGHT FROM {compass_label(mean_ang).upper()} ({mean_ang:.0f} deg), agreement {agree:.2f}"
                  if mean_ang is not None else "no outlines yet")
        step = ("now CLICK ONCE INSIDE the object" if st["mode"] == "inside"
                else "click along an outline, Enter = finish | Backspace undo | c clear | n/b next/back | Esc quit")
        ax.set_title(f"[{st['i'] + 1}/20] {Path(r['relpath']).name[:70]}\n{status}\n{step}", fontsize=9)
        fig.canvas.draw_idle()

    def load(i):
        st["i"], st["pts"], st["mode"] = i, [], "outline"
        st["rgb"], st["L"] = load_L(sample[i]["path"])
        redraw()

    def on_click(ev):
        if ev.inaxes != ax or ev.button != 1 or ev.xdata is None:
            return
        if st["mode"] == "inside":
            r = sample[st["i"]]
            store.setdefault(r["id"], []).append({"pts": st["pts"], "inside": [ev.xdata, ev.ydata]})
            st["pts"], st["mode"] = [], "outline"
            save_current()
        else:
            st["pts"].append([ev.xdata, ev.ydata])
        redraw()

    def on_key(ev):
        r = sample[st["i"]]
        if ev.key == "enter" and st["mode"] == "outline" and len(st["pts"]) >= 4:
            st["mode"] = "inside"
        elif ev.key == "backspace":
            if st["mode"] == "inside":
                st["mode"] = "outline"
            elif st["pts"]:
                st["pts"].pop()
        elif ev.key == "c":
            store.pop(r["id"], None)
            st["pts"], st["mode"] = [], "outline"
            save_current()
        elif ev.key in ("n", "right"):
            save_current()
            load(min(st["i"] + 1, len(sample) - 1))
            return
        elif ev.key in ("b", "left"):
            save_current()
            load(max(st["i"] - 1, 0))
            return
        elif ev.key == "escape":
            save_current()
            plt.close(fig)
            print(f"Saved in {out_dir}")
            return
        redraw()

    fig.canvas.mpl_connect("button_press_event", on_click)
    fig.canvas.mpl_connect("key_press_event", on_key)
    load(st["i"])
    plt.tight_layout()
    plt.show()


# ---------------------------------------------------------------- self-test
def selftest():
    """Lambertian sphere lit from a known direction; outline clicked around its left half."""
    size, R = 400, 120
    cy = cx = size / 2
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float64)
    dx, dy = (xx - cx) / R, (yy - cy) / R
    inside = dx ** 2 + dy ** 2 < 1
    nz = np.sqrt(np.clip(1 - dx ** 2 - dy ** 2, 0, 1))
    ok = True
    for true_angle in (135, 45, 200, 270):
        a = math.radians(true_angle)
        light = np.array([math.cos(a), -math.sin(a), 0.5])   # image coords: y down
        light /= np.linalg.norm(light)
        shade = np.clip(dx * light[0] + dy * light[1] + nz * light[2], 0, None)
        L = np.where(inside, 15 + 70 * shade, 50).astype(np.float32)
        # "clicks": 12 points around 200 degrees of the outline, facing the light side and beyond
        t = np.radians(np.linspace(true_angle - 100, true_angle + 100, 12))
        pts = np.column_stack([cx + R * np.cos(t), cy - R * np.sin(t)])
        f = fit_outline(L, pts.tolist(), [cx, cy])
        err = abs((f["angle"] - true_angle + 180) % 360 - 180)
        ok &= err < 10
        print(f"  true {true_angle:3d} deg -> measured {f['angle']:5.1f} deg ({compass_label(f['angle'])}), "
              f"R2 {f['r2']:.2f}, error {err:.1f} deg")
    print("SELFTEST PASSED" if ok else "SELFTEST FAILED")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        args = [a for a in sys.argv[1:] if not a.startswith("--")]
        if not args:
            sys.exit("Usage: python light_click.py <dataset_folder> [start_number]")
        run_tool(args[0], int(args[1]) - 1 if len(args) > 1 else 0)
