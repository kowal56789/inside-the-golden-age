#!/usr/bin/env python3
"""
Download every image in a Wikimedia Commons category into one ZIP
(images/ + metadata.csv with artist, date, title, license, source link).

Usage (PowerShell or any terminal):
    pip install requests
    python commons_category.py --limit 20                 # quick test
    python commons_category.py                            # everything
    python commons_category.py --width original           # full-size originals (big!)
    python commons_category.py --depth 0                  # don't go into subcategories
    python commons_category.py --category "Category:Some other category"

Re-running resumes: files already in ./commons_cache are skipped.
"""
import argparse
import csv
import html
import io
import os
import re
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import unquote

import requests

API = "https://commons.wikimedia.org/w/api.php"
DEFAULT_CAT = "Category:Dutch Golden Age paintings in the Museum Boijmans Van Beuningen"
session = requests.Session()
# Wikimedia requires a descriptive User-Agent; requests without one get blocked.
session.headers["User-Agent"] = ("CommonsCategoryDownloader/1.0 "
                                 "(personal research dataset; python-requests)")


def get(url, params=None, tries=5, stream=False):
    for i in range(tries):
        try:
            r = session.get(url, params=params, timeout=120, stream=stream)
            if r.status_code in (429, 503):
                try:
                    wait = int(r.headers.get("Retry-After", 0))
                except ValueError:
                    wait = 0
                wait = min(max(wait, 5 * (i + 1)), 60)
                print(f"\n  throttled by Wikimedia (HTTP {r.status_code}), waiting {wait}s",
                      file=sys.stderr)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"gave up on {url}")


def api(**params):
    params.update(action="query", format="json", formatversion="2")
    while True:
        data = get(API, params).json()
        yield data
        if "continue" not in data:
            break
        params.update(data["continue"])


def list_files(category, depth, seen_cats=None):
    """File titles in a category, recursing into subcategories up to `depth`."""
    seen_cats = seen_cats if seen_cats is not None else set()
    if category in seen_cats:
        return []
    seen_cats.add(category)
    files, subcats = [], []
    for data in api(list="categorymembers", cmtitle=category,
                    cmtype="file|subcat", cmlimit="500"):
        for m in data["query"]["categorymembers"]:
            (files if m["ns"] == 6 else subcats).append(m["title"])
    print(f"  {category}: {len(files)} files, {len(subcats)} subcategories", file=sys.stderr)
    if depth > 0:
        for sc in subcats:
            files += list_files(sc, depth - 1, seen_cats)
    return files


def clean(v):
    v = re.sub(r"<[^>]+>", " ", v or "")
    return re.sub(r"\s+", " ", html.unescape(v)).strip()


def image_info(titles, width):
    """Download URL + metadata for up to 50 titles per request."""
    out = {}
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        params = dict(titles="|".join(batch), prop="imageinfo",
                      iiprop="url|size|mime|extmetadata")
        if width != "original":
            params["iiurlwidth"] = width
        for data in api(**params):
            for p in data["query"].get("pages", []):
                ii = (p.get("imageinfo") or [None])[0]
                if not ii:
                    continue
                md = ii.get("extmetadata", {})
                m = lambda k: clean(md.get(k, {}).get("value", ""))
                out[p["title"]] = {
                    "title": p["title"],
                    "object_name": m("ObjectName"),
                    "artist": m("Artist"),
                    "date": m("DateTimeOriginal"),
                    "description": m("ImageDescription")[:500],
                    "license": m("LicenseShortName"),
                    "orig_width": ii.get("width"), "orig_height": ii.get("height"),
                    "download_url": ii.get("thumburl") or ii["url"],
                    "orig_url": ii["url"], "orig_mime": ii.get("mime", ""),
                    "orig_bytes": ii.get("size") or 0,
                    "page_url": ii.get("descriptionurl", ""),
                    "file": "",
                }
        print(f"  metadata {min(i + 50, len(titles))}/{len(titles)}", file=sys.stderr, end="\r")
    print(file=sys.stderr)
    return out


def safe_name(title, url):
    base = re.sub(r"^File:", "", title)
    stem, _ = os.path.splitext(base)
    ext = os.path.splitext(unquote(url.split("?")[0]))[1].lower() or ".jpg"
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", stem).strip(" .")[:150]
    return stem + ext


def fetch(url, path, max_seconds):
    """Download url to path, giving up if it takes longer than max_seconds."""
    start = time.time()
    r = session.get(url, timeout=(15, 30), stream=True)
    if r.status_code in (429, 503):
        raise RuntimeError(f"throttled (HTTP {r.status_code})")
    r.raise_for_status()
    with open(path + ".part", "wb") as f:
        for chunk in r.iter_content(1 << 16):
            f.write(chunk)
            if time.time() - start > max_seconds:
                r.close()
                raise TimeoutError(f"took over {max_seconds}s")
    os.replace(path + ".part", path)


def smaller(url, width=960):
    """Turn a thumbnail URL like .../1920px-Name.jpg into .../960px-Name.jpg."""
    return re.sub(r"([/-])\d+px-", rf"\g<1>{width}px-", url) if "/thumb/" in url else None


def download(row, cache, prefer_mb, max_seconds):
    if (prefer_mb and row["orig_mime"] in ("image/jpeg", "image/png")
            and row["orig_bytes"] and row["orig_bytes"] <= prefer_mb * 1024 * 1024):
        row["download_url"] = row["orig_url"]
    fname = safe_name(row["title"], row["download_url"])
    path = os.path.join(cache, fname)
    if os.path.exists(path):
        row["file"] = fname
        return row
    print(f"\n  -> {fname[:70]}", file=sys.stderr)
    try:
        fetch(row["download_url"], path, max_seconds)
    except Exception as e:
        alt = smaller(row["download_url"])
        if not alt:
            raise
        print(f"\n  {fname[:50]}: {e}; trying a 960px copy", file=sys.stderr)
        time.sleep(5)
        fetch(alt, path, max_seconds)
    row["file"] = fname
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", default=DEFAULT_CAT)
    ap.add_argument("--depth", type=int, default=2, help="subcategory levels to include")
    ap.add_argument("--width", default="1920", help="pixel width, or 'original'")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--max-seconds", type=int, default=120,
                    help="skip an image if it takes longer than this")
    ap.add_argument("--prefer-original-under", type=float, default=15,
                    help="use the original JPEG/PNG if it is under this many MB "
                         "(faster than a resized copy); 0 = always resize")
    ap.add_argument("--out", default="")
    ap.add_argument("--cache", default="commons_cache")
    a = ap.parse_args()
    cat = a.category if a.category.startswith("Category:") else "Category:" + a.category
    out = a.out or re.sub(r"\W+", "_", cat.split(":", 1)[1]).strip("_") + ".zip"
    os.makedirs(a.cache, exist_ok=True)

    print(f"Listing {cat} ...", file=sys.stderr)
    titles = list(dict.fromkeys(list_files(cat, a.depth)))  # dedupe, keep order
    if a.limit:
        titles = titles[:a.limit]
    print(f"{len(titles)} unique files", file=sys.stderr)

    info = image_info(titles, a.width)
    rows, failed = list(info.values()), 0
    ex = ThreadPoolExecutor(a.workers)
    futs = {ex.submit(download, r, a.cache, a.prefer_original_under, a.max_seconds): r
            for r in rows}
    try:
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                fut.result()
            except Exception as e:
                failed += 1
                print(f"\n  SKIPPED {futs[fut]['title'][:60]}: {e}", file=sys.stderr)
            print(f"  done {i}/{len(rows)}", file=sys.stderr, end="\r")
    except KeyboardInterrupt:
        print("\nStopped. Downloaded images are kept; run again to continue.",
              file=sys.stderr)
        os._exit(1)
    ex.shutdown(wait=False)
    print(file=sys.stderr)

    buf = io.StringIO()
    fields = ["file", "object_name", "artist", "date", "license", "orig_width",
              "orig_height", "description", "title", "page_url", "download_url"]
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(sorted(rows, key=lambda r: r["file"]))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("metadata.csv", buf.getvalue().encode("utf-8-sig"))  # Excel-friendly
        for r in rows:
            if r["file"]:
                z.write(os.path.join(a.cache, r["file"]), "images/" + r["file"])
    got = sum(1 for r in rows if r["file"])
    print(f"Done: {got} images in {out} ({failed} failed). Re-run to retry failures.",
          file=sys.stderr)


if __name__ == "__main__":
    main()
