#!/usr/bin/env python3
"""
Download public-domain (CC0) artworks from the Art Institute of Chicago's open API
into one ZIP: images/<type>/<ref>__<artist>__<title>.jpg  +  metadata.csv

Default search = the same as
  artic.edu/collection?q=dutch golden age&is_public_domain=1
                      &date-start=1588CE&date-end=1730CE&place_ids=netherlands

Usage (PowerShell or any terminal):
    pip install requests
    python artic_dutch.py --limit 20            # quick test
    python artic_dutch.py                       # everything (~1,300 works)
    python artic_dutch.py --type Painting       # paintings only (also: Print, Drawing and Watercolor ...)
    python artic_dutch.py --q ""                # drop the keyword: ALL Dutch 1588-1730 public-domain works
    python artic_dutch.py --width 843           # smaller images (default 1686)

Re-running resumes: images already in ./artic_cache are skipped. Ctrl+C stops at once.
"""
import argparse
import csv
import io
import os
import re
import sys
import time
import unicodedata
import zipfile

import requests

API = "https://api.artic.edu/api/v1/artworks/search"
IIIF = "https://www.artic.edu/iiif/2"
FIELDS = ("id,title,artist_title,artist_display,date_display,date_start,date_end,"
          "place_of_origin,medium_display,dimensions,artwork_type_title,classification_title,"
          "image_id,is_public_domain,main_reference_number,credit_line")

session = requests.Session()
# The museum asks API users to identify themselves with AIC-User-Agent.
session.headers["AIC-User-Agent"] = "dutch-golden-age-dataset (personal research)"
session.headers["User-Agent"] = "dutch-golden-age-dataset/1.0 (personal research)"

_last = [0.0]


def polite():
    """Stay under the API's 60 requests/minute for anonymous users."""
    wait = 1.05 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()


def request(method, url, tries=6, **kw):
    for i in range(tries):
        polite()
        try:
            r = session.request(method, url, timeout=(15, 90), **kw)
            if r.status_code in (429, 503):
                wait = min(15 * (i + 1), 90)
                print(f"\n  throttled (HTTP {r.status_code}), waiting {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"gave up on {url}")


def build_query(a, y0, y1):
    must = [
        {"term": {"is_public_domain": True}},
        {"exists": {"field": "image_id"}},
        # window on the start year only, so works dated e.g. 1640-1655 aren't lost
        {"range": {"date_start": {"gte": y0, "lte": y1}}},
        {"range": {"date_end": {"lte": a.date_end}}},
        {"match": {"place_of_origin": a.place}},
    ]
    if a.type:
        must.append({"match": {"artwork_type_title": a.type}})
    body = {"query": {"bool": {"must": must}}, "fields": FIELDS, "limit": 100}
    if a.q:
        body["q"] = a.q
    return body


def search(a):
    """The search API won't page past ~1,000 hits, so split the years into windows."""
    found = {}
    step = 10
    for y0 in range(a.date_start, a.date_end + 1, step):
        y1 = min(y0 + step - 1, a.date_end)
        page = 1
        while True:
            body = build_query(a, y0, y1)
            body["page"] = page
            data = request("POST", API, json=body).json()
            for art in data.get("data", []):
                found[art["id"]] = art
            pag = data.get("pagination", {})
            total_pages = pag.get("total_pages", 1)
            print(f"  {y0}-{y1}: page {page}/{total_pages}, {len(found)} works so far",
                  file=sys.stderr, end="\r")
            if page >= total_pages or page * 100 >= 1000:
                if pag.get("total", 0) > 1000:
                    print(f"\n  warning: {y0}-{y1} has over 1,000 hits; some may be missed",
                          file=sys.stderr)
                break
            page += 1
            if a.limit and len(found) >= a.limit:
                break
        if a.limit and len(found) >= a.limit:
            break
    print(file=sys.stderr)
    works = sorted(found.values(), key=lambda w: w["id"])
    return works[:a.limit] if a.limit else works


def safe(s, n=60):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", s).strip(" .")[:n] or "untitled"


def download(w, a):
    folder = safe(w.get("artwork_type_title") or "Other", 30)
    ref = w.get("main_reference_number") or w["id"]
    fname = f"{folder}/{safe(ref, 25)}__{safe(w.get('artist_title'), 30)}__{safe(w.get('title'))}.jpg"
    path = os.path.join(a.cache, fname)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        print(f"\n  -> {fname[:90]}", file=sys.stderr)
        for width in dict.fromkeys([a.width, "843"]):  # fall back to the standard size
            try:
                r = request("GET", f"{IIIF}/{w['image_id']}/full/{width},/0/default.jpg", tries=3)
                with open(path + ".part", "wb") as f:
                    f.write(r.content)
                os.replace(path + ".part", path)
                break
            except Exception as e:
                if width == "843":
                    raise
                print(f"\n  {width}px not available ({e}); trying 843px", file=sys.stderr)
    return fname


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--q", default="dutch golden age", help='keyword search; "" = none')
    ap.add_argument("--place", default="Netherlands")
    ap.add_argument("--date-start", type=int, default=1588)
    ap.add_argument("--date-end", type=int, default=1730)
    ap.add_argument("--type", default="", help="e.g. Painting, Print, 'Drawing and Watercolor'")
    ap.add_argument("--width", default="1686", help="image width in px (843 = standard)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    ap.add_argument("--cache", default="artic_cache")
    a = ap.parse_args()
    out = a.out or ("artic_dutch_" + (safe(a.type, 30).replace(" ", "_").lower() + "_"
                                      if a.type else "") + f"{a.date_start}-{a.date_end}.zip")
    os.makedirs(a.cache, exist_ok=True)

    try:
        print("Searching the Art Institute of Chicago ...", file=sys.stderr)
        works = search(a)
        print(f"{len(works)} public-domain works with images", file=sys.stderr)

        rows, failed = [], 0
        for i, w in enumerate(works, 1):
            try:
                w["file"] = download(w, a)
                rows.append(w)
            except Exception as e:
                failed += 1
                print(f"\n  SKIPPED {w.get('title', w['id'])[:60]}: {e}", file=sys.stderr)
            print(f"  downloaded {i}/{len(works)}", file=sys.stderr, end="\r")
        print(file=sys.stderr)
    except KeyboardInterrupt:
        print("\nStopped. Downloaded images are kept; run again to continue.", file=sys.stderr)
        os._exit(1)

    print(f"Writing {out} ...", file=sys.stderr)
    cols = ["file", "artist_title", "artist_display", "title", "date_display", "date_start",
            "date_end", "place_of_origin", "artwork_type_title", "classification_title",
            "medium_display", "dimensions", "main_reference_number", "credit_line", "id",
            "image_id", "artwork_url"]
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    wr.writeheader()
    for r in rows:
        r["artwork_url"] = f"https://www.artic.edu/artworks/{r['id']}"
        wr.writerow(r)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("metadata.csv", buf.getvalue().encode("utf-8-sig"))
        for r in rows:
            z.write(os.path.join(a.cache, r["file"]), "images/" + r["file"])

    by_type = {}
    for r in rows:
        t = r.get("artwork_type_title") or "Other"
        by_type[t] = by_type.get(t, 0) + 1
    print(f"Done: {len(rows)} images in {out} ({failed} failed). "
          + ", ".join(f"{k}: {v}" for k, v in sorted(by_type.items(), key=lambda x: -x[1])),
          file=sys.stderr)


if __name__ == "__main__":
    main()
