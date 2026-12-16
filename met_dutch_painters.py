#!/usr/bin/env python3
"""
Download public-domain (CC0) paintings by a list of Dutch Golden Age painters
from The Metropolitan Museum of Art's Open Access API into one ZIP:
    images/<Artist>/<accession>__<title>.jpg   +   metadata.csv

Usage (PowerShell or any terminal):
    pip install requests
    python met_dutch_painters.py --limit-artists 3     # quick test (first 3 painters)
    python met_dutch_painters.py --start 4 --limit-artists 10   # painters 4-13
    python met_dutch_painters.py                       # all 94 painters
    python met_dutch_painters.py --small               # ~web-size images instead of originals
    python met_dutch_painters.py --all-attributions    # also keep "copy after", "style of" etc.
    python met_dutch_painters.py --artists-file names.txt   # your own list, one per line

Re-running resumes: images already in ./met_cache are skipped. Ctrl+C stops immediately.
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
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

API = "https://collectionapi.metmuseum.org/public/collection/v1"

ARTISTS = """Rembrandt
Johannes Vermeer
Frans Hals
Jacob van Ruisdael
Jan Steen
Pieter de Hooch
Carel Fabritius
Jan van Goyen
Gabriel Metsu
Willem Kalf
Meindert Hobbema
Nicolaes Maes
Emanuel de Witte
Judith Leyster
Hendrick Avercamp
Gerrit Dou
Paulus Potter
Gerard ter Borch
Willem van de Velde the Elder
Cornelis van Haarlem
Willem van de Velde the Younger
Salomon van Ruysdael
Abraham van Beijeren
Ludolf Bakhuizen
Aert van der Neer
Clara Peeters
Willem Claesz Heda
Aelbert Cuyp
Pieter Claesz
Jan van der Heyden
Jan Asselijn
Bartholomeus van der Helst
Nicolaes Pieterszoon Berchem
Balthasar van der Ast
Adriaen van Ostade
Ambrosius Bosschaert
Pieter Claesz Soutman
Samuel van Hoogstraten
Philips Wouwerman
Roelant Savery
Frans van Mieris the Elder
Willem van Aelst
Philips Koninck
Karel Dujardin
Pieter Lastman
Jan van de Cappelle
Pieter Jansz. Saenredam
Simon de Vlieger
Leonaert Bramer
Daniël Mijtens
Dirck Hals
Thomas de Keyser
Govert Flinck
Allaert van Everdingen
Gerrit Adriaenszoon Berckheyde
Otto Marseus van Schrieck
Adam Willaerts
Johannes Lingelbach
Michiel Jansz. van Mierevelt
Egbert van der Poel
Jacob Gerritsz. Cuyp
Abraham Storck
Adriaen Coorte
Aert de Gelder
Willem Drost
Lucas van Uden
Bartholomeus Breenbergh
Cornelis Saftleven
Willem van Mieris
Jan Baptist Weenix
Caesar van Everdingen
Jan Miense Molenaer
Hendrick Dubbels
Anthonie Palamedesz.
Adriaen van de Venne
Cornelius van Poelenburgh
Frans Post
Isaac van Ostade
Jan Both
Bernard Pietersz Fabritius
Cornelis Gerritsz Decker
Willem Cornelisz Duyster
David Bailly
Pieter Codde
Hendrik Martenszoon Sorgh
Cornelis Pietersz Bega
Jan Wijnants
Adam Pynacker
Joost Cornelisz Droochsloot
Barend Gael (or Gaal)
Johannes Cornelisz Verspronck
Eglon van der Neer
Jacob Duck
Hendrick Cornelisz. van Vliet""".splitlines()

# Attributions that mean "not by this painter" -- dropped unless --all-attributions.
EXCLUDE_PREFIX = ("copy after", "after", "style of", "imitator of", "manner of",
                  "follower of", "formerly attributed to", "pastiche")
FILLER = {"the", "elder", "younger", "or", "de", "van", "der", "den", "ter", "te", "i", "ii"}

session = requests.Session()
session.headers["User-Agent"] = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                 "met-dutch-painters/1.0 (personal research dataset)")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.findall(r"[a-z]+", s.lower())


def variants(name):
    """'Barend Gael (or Gaal)' -> ['Barend Gael', 'Barend Gaal']"""
    m = re.match(r"(.*?)\s*\(or\s+([^)]+)\)", name)
    if m:
        base = m.group(1).strip()
        return [base, base.rsplit(" ", 1)[0] + " " + m.group(2).strip()]
    return [name.strip()]


def key_tokens(name):
    """First and last meaningful words, e.g. 'Pieter Jansz. Saenredam' -> (pieter, saenredam)."""
    t = [w for w in norm(name) if w not in FILLER]
    return (t[0], t[-1]) if t else ()


def matches(display, name):
    words = set(norm(display))
    return all(k in words for k in key_tokens(name))


def get_json(url, params=None, tries=6):
    for i in range(tries):
        try:
            r = session.get(url, params=params, timeout=(15, 60))
            if r.status_code == 404:
                return None
            if r.status_code in (403, 429, 503):
                wait = min(10 * (i + 1), 60)
                print(f"\n  Met API busy (HTTP {r.status_code}), waiting {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError):
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"gave up on {url}")


SEARCH = "https://collectionapi.metmuseum.org/public/collection/v1.1/search"  # v1 retired Oct 2026


def search(name):
    """Page through /v1.1/search (max 500 per page, first 10,000 results reachable)."""
    def paged(params):
        found, offset = set(), 0
        while offset < 10000:
            data = get_json(SEARCH, {**params, "offset": offset, "limit": 500}) or {}
            page = data.get("objectIDs") or []
            found.update(page)
            offset += 500
            if not page or offset >= (data.get("total") or 0):
                break
        return found

    ids = set()
    for v in variants(name):
        # 1st try: artist field only. If that finds nothing, search everything like the
        # website does (metmuseum.org/art/collection/search?q=...); the artist check
        # in check() still throws out anything not by this painter.
        hits = paged({"artistOrCulture": "true", "hasImages": "true", "q": v})
        if not hits:
            hits = paged({"hasImages": "true", "q": v})
        ids.update(hits)
    print(f"\n  {name}: {len(ids)} search results", file=sys.stderr)
    return ids


def safe(s, n=80):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", s).strip(" .")[:n] or "untitled"


def check(oid, name, all_attr):
    o = get_json(f"{API}/objects/{oid}")
    if not o or not o.get("isPublicDomain") or not o.get("primaryImage"):
        return None
    if o.get("classification") != "Paintings" and "Paintings" not in (o.get("department") or ""):
        return None
    if not any(matches(o.get("artistDisplayName", ""), v) for v in variants(name)):
        return None
    prefix = (o.get("artistPrefix") or "").strip()
    if not all_attr and prefix.lower().startswith(EXCLUDE_PREFIX):
        return None
    return {
        "artist_query": name,
        "artist": o.get("artistDisplayName", ""),
        "attribution": prefix,
        "title": o.get("title", ""),
        "date": o.get("objectDate", ""),
        "medium": o.get("medium", ""),
        "dimensions": o.get("dimensions", ""),
        "accession": o.get("accessionNumber", ""),
        "object_id": oid,
        "met_url": o.get("objectURL", ""),
        "image_url": o["primaryImage"],
        "file": "",
    }


def download(row, cache, small):
    url = row["image_url"]
    if small:
        url = url.replace("/original/", "/web-large/")
    folder = safe(row["artist_query"], 60)
    fname = f"{folder}/{safe(row['accession'], 30)}__{safe(row['title'])}.jpg"
    path = os.path.join(cache, fname)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        print(f"\n  -> {fname[:80]}", file=sys.stderr)
        for i in range(4):
            try:
                r = session.get(url, timeout=(15, 60), stream=True)
                r.raise_for_status()
                with open(path + ".part", "wb") as f:
                    for chunk in r.iter_content(1 << 16):
                        f.write(chunk)
                os.replace(path + ".part", path)
                break
            except requests.RequestException:
                if i == 3:
                    raise
                time.sleep(5 * (i + 1))
    row["file"] = fname
    return row


def run(ex, jobs, label):
    """Run jobs in the pool, yielding results; Ctrl+C exits at once."""
    futs = {ex.submit(*j): j for j in jobs}
    try:
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                yield fut.result()
            except Exception as e:
                print(f"\n  SKIPPED ({label}): {e}", file=sys.stderr)
                yield None
            print(f"  {label} {i}/{len(futs)}", file=sys.stderr, end="\r")
    except KeyboardInterrupt:
        print("\nStopped. Downloaded images are kept; run again to continue.", file=sys.stderr)
        os._exit(1)
    print(file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artists-file")
    ap.add_argument("--limit-artists", type=int, default=0, help="how many painters")
    ap.add_argument("--start", type=int, default=1,
                    help="start at painter number N in the list (1 = Rembrandt)")
    ap.add_argument("--small", action="store_true", help="web-size images instead of originals")
    ap.add_argument("--all-attributions", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default="met_dutch_golden_age_paintings.zip")
    ap.add_argument("--cache", default="met_cache")
    a = ap.parse_args()

    names = ARTISTS
    if a.artists_file:
        with open(a.artists_file, encoding="utf-8") as f:
            names = [re.sub(r"^\s*\d+[.)]\s*", "", l).strip() for l in f if l.strip()]
    first = max(a.start, 1) - 1
    names = names[first:first + a.limit_artists] if a.limit_artists else names[first:]
    if (a.start > 1 or a.limit_artists) and a.out == "met_dutch_golden_age_paintings.zip":
        a.out = f"met_dutch_painters_{first + 1}-{first + len(names)}.zip"
    print("Painters: " + ", ".join(f"{first + i + 1}. {n}" for i, n in enumerate(names)),
          file=sys.stderr)
    os.makedirs(a.cache, exist_ok=True)

    ex = ThreadPoolExecutor(a.workers)

    # 1. search each painter
    jobs, seen = [], set()
    for res in run(ex, [(lambda n=n: (n, search(n)),) for n in names], "searched painters"):
        if res:
            n, ids = res
            for oid in ids:
                if oid not in seen:
                    seen.add(oid)
                    jobs.append((check, oid, n, a.all_attributions))
    print(f"{len(jobs)} candidate objects; checking which are public-domain paintings ...",
          file=sys.stderr)

    # 2. keep only public-domain paintings actually by that painter
    rows = [r for r in run(ex, jobs, "checked objects") if r]
    print(f"{len(rows)} paintings to download", file=sys.stderr)

    # 3. download images
    dl = [r for r in run(ex, [(download, r, a.cache, a.small) for r in rows], "downloaded") if r]

    # 4. zip
    print(f"Writing {a.out} ...", file=sys.stderr)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()) if rows else ["file"])
    w.writeheader()
    w.writerows(sorted(dl, key=lambda r: (r["artist_query"], r["file"])))
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("metadata.csv", buf.getvalue().encode("utf-8-sig"))
        for r in dl:
            z.write(os.path.join(a.cache, r["file"]), "images/" + r["file"])

    counts = {}
    for r in dl:
        counts[r["artist_query"]] = counts.get(r["artist_query"], 0) + 1
    print(f"Done: {len(dl)} paintings in {a.out}", file=sys.stderr)
    missing = [n for n in names if n not in counts]
    if missing:
        print(f"No public-domain Met paintings found for {len(missing)}: "
              + ", ".join(missing), file=sys.stderr)
    os._exit(0)


if __name__ == "__main__":
    main()
