"""
build_preview_data.py - prepares the local website preview from what the analysis has produced.

For every painting in the 50-painting sample (same seed as sample20.py) it:
  - saves a web-sized copy of the painting           -> website_preview/img/<id>/painting.jpg
    and a small thumbnail                            -> website_preview/img/<id>/thumb.jpg
  - cuts the analysis half out of each side-by-side preview
        depth_previews, deepgaze_previews, lineart_previews -> img/<id>/depth.png, gaze.png, lineart.png
  - reads its 10 okolors colours from okolors_palettes.csv
  - reads its artist, year, title and source from painting_names.csv (edit names there)
and writes everything the page needs into website_preview/data.js.

Missing analyses are simply left out (the page shows "not analysed yet"),
so just re-run this after new model runs.

Usage (models_env):
    python website_preview\\build_preview_data.py
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from sample20 import load_sample  # noqa: E402

N = 50
SKIP = {"img_b0c55e9a7c"}         # paintings left out of the website
CROPPED = ROOT / "cropped_frames"  # versions without the picture frame, <id>.jpg
WEB_SIDE = 1400
THUMB_SIDE = 480   # small copy for the landing mosaic and the gallery strip
Image.MAX_IMAGE_PIXELS = None

ANALYSES = {  # page key -> preview folder
    "depth": "depth_previews",
    "gaze": "deepgaze_previews",
    "lineart": "lineart_previews",
}
SOURCES = {
    "rijks_cache": "Rijksmuseum",
    "met_cache": "The Met",
    "artic_cache": "Art Institute of Chicago",
    "commons_cache": "Wikimedia Commons",
}


def describe(row):
    """Best-effort artist / title from the file name, for paintings missing from painting_names.csv."""
    rel = Path(row["relpath"])
    stem = rel.stem
    src = row["source"]
    artist, title = "", stem
    if src == "artic_cache":
        parts = stem.split("__")
        if len(parts) >= 3:
            artist, title = parts[1], parts[2]
    elif src == "met_cache":
        artist = rel.parent.name
        title = stem.split("__", 1)[-1]
    elif src == "rijks_cache":
        title = stem.split("__", 1)[-1]
    title = title.replace("_", " ").strip(" .")
    title = " ".join(title.split())
    return artist, title


def right_half(preview_path, out_path):
    """Previews are <painting> | 10px gap | <result> at equal widths -> keep the result."""
    with Image.open(preview_path) as im:
        w = (im.width - 10) // 2
        im.crop((im.width - w, 0, im.width, im.height)).save(out_path, optimize=True)


def versioned(path):
    """Page address of an image, with a tag that changes when the image does (so browsers never show an old copy)."""
    tag = hashlib.md5(path.read_bytes()).hexdigest()[:8]
    return f"{path.relative_to(HERE).as_posix()}?v={tag}"


def main():
    with open(ROOT / "okolors_palettes.csv", encoding="utf-8") as f:
        palettes = {r["id"]: [r[f"colour{i}"] for i in range(1, 11) if r.get(f"colour{i}")]
                    for r in csv.DictReader(f)}

    with open(HERE / "painting_names.csv", encoding="utf-8-sig") as f:
        names = {r["id"]: r for r in csv.DictReader(f)}

    out = []
    for n, row in enumerate(load_sample(ROOT, N), 1):
        pid = row["id"]
        if pid in SKIP:
            continue
        if (CROPPED / f"{pid}.jpg").exists():
            row["path"] = CROPPED / f"{pid}.jpg"
        d = HERE / "img" / pid
        d.mkdir(parents=True, exist_ok=True)

        painting = d / "painting.jpg"
        if not painting.exists():
            with Image.open(row["path"]) as im:
                im = im.convert("RGB")
                im.thumbnail((WEB_SIDE, WEB_SIDE))
                im.save(painting, quality=88)
        thumb = d / "thumb.jpg"
        if not thumb.exists() or thumb.stat().st_mtime < painting.stat().st_mtime:
            with Image.open(painting) as im:
                im = im.copy()
                im.thumbnail((THUMB_SIDE, THUMB_SIDE))
                im.save(thumb, quality=82, optimize=True)
        with Image.open(painting) as im:
            w, h = im.size

        have = {}
        for key, folder in ANALYSES.items():
            src = ROOT / folder / f"{pid}.png"
            dst = d / f"{key}.png"
            if src.exists():
                if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
                    right_half(src, dst)
                have[key] = versioned(dst)

        artist, title = describe(row)
        name = names.get(pid) or {"artist": artist, "year": "", "title": title,
                                  "source": SOURCES.get(row["source"], row["source"])}
        out.append({
            "id": pid,
            "artist": name["artist"],
            "year": name["year"],
            "title": name["title"],
            "source": name["source"],
            "painting": versioned(painting),
            "thumb": versioned(thumb),
            "w": w, "h": h,
            "palette": palettes.get(pid, []),
            **have,
        })
        print(f"  {n}/{N}  {pid}  {'+'.join(['palette'] * bool(palettes.get(pid)) + list(have))}")

    (HERE / "data.js").write_text(
        "// generated by build_preview_data.py - do not edit by hand\n"
        f"window.PAINTINGS = {json.dumps(out, ensure_ascii=False, indent=1)};\n",
        encoding="utf-8")
    full = sum(all(k in p for k in ANALYSES) and bool(p["palette"]) for p in out)
    print(f"Wrote data.js: {len(out)} paintings, {full} with all four analyses")


if __name__ == "__main__":
    main()
