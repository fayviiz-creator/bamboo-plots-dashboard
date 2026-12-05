#!/usr/bin/env python3
"""
Resolve maps.app.goo.gl short links found in the "Location" column of the
bamboo-plots Google Sheet into lat/lng coordinates, and update
geocode-cache.json in this repo.
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request

SHEET_ID = "1Gc_rFpp9vGXVEvaiUN-_f0w5PrVqUQkU"
TAB_NAME = "รายชื่อแปลงสนใจตัด"
LOCATION_COL_INDEX = 14  # column O, 0-based, within the CSV's raw columns
CACHE_PATH = "geocode-cache.json"

D3D4_PAT = re.compile(r"!3d(-?[\d.]+)!4d(-?[\d.]+)")
AT_PAT = re.compile(r"@(-?[\d.]+),(-?[\d.]+),")

THAILAND_BOUNDS = dict(lat_min=5, lat_max=21, lng_min=97, lng_max=106)


def in_thailand(lat, lng):
    return (
        THAILAND_BOUNDS["lat_min"] <= lat <= THAILAND_BOUNDS["lat_max"]
        and THAILAND_BOUNDS["lng_min"] <= lng <= THAILAND_BOUNDS["lng_max"]
    )


def csv_url(sheet_id, tab_name):
    return (
        "https://docs.google.com/spreadsheets/d/"
        + sheet_id
        + "/gviz/tq?tqx=out:csv&sheet="
        + urllib.parse.quote(tab_name)
    )


def fetch_csv(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8-sig")


def parse_csv(text):
    import csv
    import io

    return list(csv.reader(io.StringIO(text)))


def find_location_links(rows):
    """Column O values from data rows (row 4 onward in the sheet, i.e. index 3+ in CSV rows)."""
    links = set()
    for row in rows[3:]:
        if len(row) <= LOCATION_COL_INDEX:
            continue
        val = (row[LOCATION_COL_INDEX] or "").strip()
        if val and "maps.app.goo.gl" in val:
            links.add(val)
    return links


def resolve_short_link(url):
    """Follow the redirect and extract lat/lng from the final URL. Returns (lat, lng) or None."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            final_url = resp.geturl()
            body = ""
            try:
                body = resp.read(20000).decode("utf-8", errors="ignore")
            except Exception:
                pass
    except Exception as e:
        print(f"  ! fetch failed: {e}", file=sys.stderr)
        return None

    for haystack in (final_url, body):
        m = D3D4_PAT.search(haystack)
        if m:
            lat, lng = float(m.group(1)), float(m.group(2))
            if in_thailand(lat, lng):
                return lat, lng
        m = AT_PAT.search(haystack)
        if m:
            lat, lng = float(m.group(1)), float(m.group(2))
            if in_thailand(lat, lng):
                return lat, lng
    print(f"  ! no coordinate pattern found in redirect result for {url}", file=sys.stderr)
    return None


def main():
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            cache_doc = json.load(f)
    except FileNotFoundError:
        cache_doc = {"updated_at": None, "coords": {}}
    coords = cache_doc.setdefault("coords", {})

    try:
        csv_text = fetch_csv(csv_url(SHEET_ID, TAB_NAME))
    except Exception as e:
        print(f"Failed to download sheet CSV: {e}", file=sys.stderr)
        sys.exit(0)

    rows = parse_csv(csv_text)
    links = find_location_links(rows)
    todo = sorted(l for l in links if l not in coords)

    print(f"Found {len(links)} short links in sheet, {len(todo)} need resolving.")

    changed = False
    for i, link in enumerate(todo):
        print(f"[{i+1}/{len(todo)}] resolving {link}")
        result = resolve_short_link(link)
        if result:
            coords[link] = {"lat": result[0], "lng": result[1]}
            changed = True
            print(f"  -> {result}")
        else:
            print("  -> unresolved, will retry next run")
        if i < len(todo) - 1:
            time.sleep(3)

    if changed:
        from datetime import datetime, timezone

        cache_doc["updated_at"] = datetime.now(timezone.utc).isoformat()
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache_doc, f, ensure_ascii=False, indent=1)
        print(f"Wrote {CACHE_PATH} with {len(coords)} total cached coordinates.")
    else:
        print("No new coordinates resolved; cache unchanged.")


if __name__ == "__main__":
    main()
