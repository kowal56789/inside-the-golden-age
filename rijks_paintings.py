#!/usr/bin/env python3
"""
Download Rijksmuseum paintings (public-domain images via the museum's official
open data services) into a single ZIP with a metadata CSV.

Usage:
    pip install requests
    python rijks_paintings.py                      # all paintings with images
    python rijks_paintings.py --limit 50           # quick test
    python rijks_paintings.py --size 4000          # bigger images (long edge, px)
    python rijks_paintings.py --size max           # full resolution (very large!)
    python rijks_paintings.py --creator Rembrandt  # extra filters (AND-ed)
    python rijks_paintings.py --dutch17            # Dutch 17th-century paintings

Re-running resumes: already-downloaded images in ./rijks_cache are skipped.
"""
import argparse
import csv
import io
import json
import os
import re
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

SEARCH = "https://data.rijksmuseum.nl/search/collection"
IIIF_RE = re.compile(r"https://iiif\.micr\.io/([A-Za-z0-9]+)")
session = requests.Session()
session.headers["User-Agent"] = "rijks-paintings-downloader/1.0 (personal research)"


def get_json(url, params=None, tries=4):
    for i in range(tries):
        try:
            r = session.get(url, params=params, timeout=60)
            if r.status_code == 429:
                time.sleep(5 * (i + 1))
                continue
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError):
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def search_ids(filters, limit):
    params = {"type": "painting", "imageAvailable": "true", **filters}
    url, ids, total = SEARCH, [], None
    while url:
        data = get_json(url, params)
        params = None  # the "next" link already contains everything
        if total is None:
            total = data.get("partOf", {}).get("totalItems")
            print(f"Search matched {total} objects", file=sys.stderr)
        ids += [it["id"] for it in data.get("orderedItems", [])]
        print(f"  collected {len(ids)} ids", file=sys.stderr, end="\r")
        if limit and len(ids) >= limit:
            return ids[:limit]
        url = (data.get("next") or {}).get("id")
    print(file=sys.stderr)
    return ids


def resolve(uri):
    """Fetch a Linked Art record (framed)."""
    num = uri.rstrip("/").split("/")[-1]
    return get_json(f"https://data.rijksmuseum.nl/{num}", {"_profile": "la-framed"})


def walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


def find_iiif(record, depth=0):
    """Find the IIIF image id; follow shows -> digitally_shown_by links if needed."""
    m = IIIF_RE.search(json.dumps(record))
    if m:
        return m.group(1)
    if depth >= 2:
        return None
    for key in ("shows", "digitally_shown_by"):
        for node in walk(record):
            for ref in node.get(key, []) if isinstance(node.get(key), list) else []:
                rid = ref.get("id") if isinstance(ref, dict) else None
                if rid and "rijksmuseum.nl" in rid:
                    try:
                        found = find_iiif(resolve(rid), depth + 1)
                    except Exception:
                        continue
                    if found:
                        return found
    return None


def text_of(record, kind):
    """Pull object number / title out of identified_by."""
    vals = []
    for it in record.get("identified_by", []):
        if it.get("type") == kind and it.get("content"):
            lang = [l.get("_label", "") for l in it.get("language", [])]
            vals.append((("English" in " ".join(lang)), it["content"]))
    vals.sort(reverse=True)  # prefer English
    return vals[0][1] if vals else ""


def creators(record):
    names = set()
    for part in record.get("produced_by", {}).get("part", []) or [record.get("produced_by", {})]:
        for c in part.get("carried_out_by", []) if isinstance(part, dict) else []:
            for n in c.get("notation", []):
                if isinstance(n, dict) and n.get("@value"):
                    names.add(n["@value"])
            if c.get("_label"):
                names.add(c["_label"])
    return "; ".join(sorted(names))


DUTCH = ("netherlands", "nederland", "holland", "dutch", "amsterdam", "haarlem",
         "leiden", "utrecht", "delft", "den haag", "the hague", "'s-gravenhage",
         "dordrecht", "rotterdam", "middelburg", "deventer", "alkmaar", "hoorn",
         "enkhuizen", "zwolle", "groningen", "leeuwarden", "gouda", "arnhem",
         "nijmegen", "amersfoort", "kampen", "hague", "friesland", "zeeland")


def places(record):
    """Labels of production places (produced_by ... took_place_at)."""
    out = set()
    for node in walk(record.get("produced_by", {})):
        for p in node.get("took_place_at", []) if isinstance(node.get("took_place_at"), list) else []:
            for n in walk(p):
                for k in ("_label", "content", "@value"):
                    if isinstance(n.get(k), str):
                        out.add(n[k])
    return "; ".join(sorted(out))


def safe(s, n=80):
    return re.sub(r"[^\w\-. ]+", "_", s).strip()[:n] or "untitled"


def process(uri, size, cache, dutch_only=False):
    rec = resolve(uri)
    objnum = text_of(rec, "Identifier") or uri.split("/")[-1]
    title = text_of(rec, "Name")
    place = places(rec)
    row = {"object_number": objnum, "title": title, "creator": creators(rec),
           "place": place, "uri": uri, "iiif_id": "", "file": ""}
    # --dutch: drop paintings whose production place is known and NOT Dutch;
    # keep ones with no recorded place (marked so you can review them).
    if dutch_only and place and not any(d in place.lower() for d in DUTCH):
        row["file"] = "SKIPPED_NOT_DUTCH"
        return row
    iiif = find_iiif(rec)
    row["iiif_id"] = iiif or ""
    if not iiif:
        return row
    fname = f"{safe(objnum, 40)}__{safe(title)}.jpg"
    path = os.path.join(cache, fname)
    if not os.path.exists(path):
        region = "max" if size == "max" else f"!{size},{size}"
        r = session.get(f"https://iiif.micr.io/{iiif}/full/{region}/0/default.jpg", timeout=300)
        r.raise_for_status()
        with open(path + ".part", "wb") as f:
            f.write(r.content)
        os.replace(path + ".part", path)
    row["file"] = fname
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="2000", help="long edge in px, or 'max'")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default="rijksmuseum_paintings.zip")
    ap.add_argument("--cache", default="rijks_cache")
    for f in ("creator", "material", "technique", "title", "description", "creationDate"):
        ap.add_argument(f"--{f}")
    ap.add_argument("--dutch17", action="store_true",
                    help="Dutch 17th-century paintings: creationDate=16?? + --dutch")
    ap.add_argument("--dutch", action="store_true",
                    help="skip paintings with a known non-Dutch production place")
    a = ap.parse_args()
    if a.dutch17:
        a.creationDate = a.creationDate or "16??"
        a.dutch = True
        if a.out == "rijksmuseum_paintings.zip":
            a.out = "rijksmuseum_dutch_17th_century_paintings.zip"
    filters = {f: getattr(a, f) for f in ("creator", "material", "technique",
               "title", "description", "creationDate") if getattr(a, f)}
    os.makedirs(a.cache, exist_ok=True)

    ids = search_ids(filters, a.limit)
    rows, failed = [], 0
    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(process, u, a.size, a.cache, a.dutch): u for u in ids}
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                rows.append(fut.result())
            except Exception as e:
                failed += 1
                print(f"\n  failed {futs[fut]}: {e}", file=sys.stderr)
            print(f"  {i}/{len(ids)} processed", file=sys.stderr, end="\r")
    print(file=sys.stderr)

    print(f"Writing {a.out} ...", file=sys.stderr)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()) if rows else ["file"])
    w.writeheader()
    w.writerows(sorted(rows, key=lambda r: r.get("object_number", "")))
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_STORED) as z:  # JPEGs don't compress
        z.writestr("metadata.csv", buf.getvalue())
        for r in rows:
            if r["file"] and r["file"] != "SKIPPED_NOT_DUTCH":
                z.write(os.path.join(a.cache, r["file"]), f"images/{r['file']}")
    skipped = sum(1 for r in rows if r["file"] == "SKIPPED_NOT_DUTCH")
    got = sum(1 for r in rows if r["file"]) - skipped
    print(f"Done: {got} images in {a.out} ({failed} failed, "
          f"{skipped} skipped as non-Dutch, {len(rows) - got - skipped} without IIIF image). Re-run to retry failures.", file=sys.stderr)


if __name__ == "__main__":
    main()
