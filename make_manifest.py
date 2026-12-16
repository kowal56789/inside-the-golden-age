r"""
make_manifest.py - one list (manifest.csv) of all images + duplicate check.
Does NOT move or copy files.

Usage (PowerShell):
    pip install pillow imagehash
    python make_manifest.py "path\\to\\your\\dataset_folder"

Layout: dataset_folder\\met\..., dataset_folder\\rijks\..., dataset_folder\\chicago\...
The top-level folder name becomes the 'source' column. Unzip ZIPs first.

Outputs (in the dataset folder):
    manifest.csv   - id, source, filename, relpath, width, height, phash, duplicate_of
    duplicates.csv - near-identical pairs, check them by eye
"""
import csv
import hashlib
import sys
from pathlib import Path

from PIL import Image
import imagehash

Image.MAX_IMAGE_PIXELS = None

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}
SOURCE_PRIORITY = ["rijks", "met", "chicago", "artic", "aic"]  # copy to keep when duplicated
HASH_DISTANCE = 6  # 0 = identical; <=6 catches resized/recompressed copies


OUTPUT_DIRS = {"depth", "sample"}  # model outputs, not paintings


def is_output(rel):
    top = rel.parts[0].lower() if len(rel.parts) > 1 else ""
    return top in OUTPUT_DIRS or top.endswith("_previews")


def priority(source):
    s = source.lower()
    for i, name in enumerate(SOURCE_PRIORITY):
        if name in s:
            return i
    return len(SOURCE_PRIORITY)


def main(root):
    files = sorted(p for p in root.rglob("*")
                   if p.suffix.lower() in IMAGE_EXT
                   and not is_output(p.relative_to(root)))
    print(f"Found {len(files)} images under {root}")

    rows = []
    for n, path in enumerate(files, 1):
        rel = path.relative_to(root)
        source = rel.parts[0] if len(rel.parts) > 1 else "root"
        try:
            with Image.open(path) as im:
                w, h = im.size
                im.thumbnail((512, 512))
                ph = imagehash.phash(im.convert("RGB"))
        except Exception as e:
            print(f"  ! could not read {rel}: {e}")
            continue
        rows.append({"source": source, "filename": path.name, "relpath": str(rel),
                     "width": w, "height": h, "_hash": ph})
        if n % 200 == 0:
            print(f"  {n}/{len(files)}")

    rows.sort(key=lambda r: (priority(r["source"]), -(r["width"] * r["height"])))
    kept, dup_pairs = [], []
    for r in rows:
        match = next((k for k in kept if r["_hash"] - k["_hash"] <= HASH_DISTANCE), None)
        if match:
            r["duplicate_of"] = match["relpath"]
            dup_pairs.append((match["relpath"], r["relpath"], r["_hash"] - match["_hash"]))
        else:
            r["duplicate_of"] = ""
            kept.append(r)

    rows.sort(key=lambda r: r["relpath"])
    for r in rows:
        # stable ID from the file path: stays the same when other files are added/deleted
        r["id"] = "img_" + hashlib.sha1(r["relpath"].replace("\\", "/").encode()).hexdigest()[:10]
        r["phash"] = str(r.pop("_hash"))

    cols = ["id", "source", "filename", "relpath", "width", "height", "phash", "duplicate_of"]
    with open(root / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=cols)
        wr.writeheader()
        wr.writerows(rows)
    with open(root / "duplicates.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["kept", "duplicate", "hash_distance"])
        wr.writerows(dup_pairs)

    per_source = {}
    for r in rows:
        per_source[r["source"]] = per_source.get(r["source"], 0) + 1
    print("\nImages per source:", per_source)
    print(f"Unique paintings: {len(kept)}   Duplicates flagged: {len(dup_pairs)}")
    print(f"Wrote manifest.csv and duplicates.csv in {root}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('Usage: python make_manifest.py "path\\to\\dataset_folder"')
    main(Path(sys.argv[1]))
