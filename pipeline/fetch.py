"""Download every raw input into data/raw/ (not committed to git).

- UNDP HDR composite indices time series (one CSV)
- World Bank WDI: one JSON file per indicator in catalog.yaml, plus the indicator's
  metadata and the World Bank country list (used to drop regional aggregates)
- Natural Earth 1:50m country outlines (public domain)
- India: Survey of India state/UT outlines (via Bharatlas) and NFHS state fact-sheet data

Files already present are kept; pass --refresh to download everything again.
The download date is recorded in data/raw/fetched.json and carried into the README
inside each dataset download.

Usage: uv run python pipeline/fetch.py [--refresh]
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
import urllib.request
from pathlib import Path

from common import INDIA_STATES, NATURAL_EARTH, RAW, ROOT, WB_SOURCES, WDI_API, load_catalog, wdi_raw_path

USER_AGENT = "policy-lab-pipeline/0.1"


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except OSError as e:  # network hiccup or 5xx: back off and retry
            if attempt == 3:
                raise
            print(f"  retrying after {e}")
            time.sleep(2 ** attempt)
    raise AssertionError


def save(url: str, dest: Path, refresh: bool) -> bool:
    if dest.exists() and not refresh:
        print(f"exists: {dest.relative_to(ROOT)}")
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"downloading {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(get(url))
    tmp.replace(dest)
    return True


def wdi_json(path: str) -> list:
    """Fetch every page of a World Bank API v2 JSON response and return the records."""
    records, page = [], 1
    while True:
        sep = "&" if "?" in path else "?"
        body = json.loads(get(f"{WDI_API}/{path}{sep}format=json&per_page=20000&page={page}"))
        if not isinstance(body, list) or len(body) < 2:
            raise RuntimeError(f"unexpected World Bank API response for {path}: {body}")
        records += body[1] or []
        if page >= body[0]["pages"]:
            return records
        page += 1


def series_metadata(source: str, code: str) -> dict:
    """The series' metadata fields (License_Type, Source, Longdefinition, Unitofmeasure...)."""
    body = json.loads(get(f"{WDI_API}/sources/{source}/series/{code}/metadata?format=json"))
    fields = body["source"][0]["concept"][0]["variable"][0]["metatype"]
    return {m["id"]: m["value"] for m in fields}


def main() -> None:
    refresh = "--refresh" in sys.argv
    cat = load_catalog()
    stamp_file = RAW / "fetched.json"
    stamps = json.loads(stamp_file.read_text(encoding="utf-8")) if stamp_file.exists() else {}
    today = dt.date.today().isoformat()

    if save(cat["sources"]["hdr"]["file"], RAW / "hdr.csv", refresh):
        stamps["hdr"] = today
    if save(NATURAL_EARTH, RAW / "ne_50m_admin_0_countries.geojson", refresh):
        stamps["natural_earth"] = today
    if save(INDIA_STATES, RAW / "india" / "SOI_States.parquet", refresh):
        stamps["india_states"] = today
    if save(cat["sources"]["nfhs"]["file"], RAW / "india" / "nfhs5_states.csv", refresh):
        stamps["nfhs"] = today

    countries = RAW / "wdi" / "_countries.json"
    if refresh or not countries.exists():
        print("downloading World Bank country list")
        countries.parent.mkdir(parents=True, exist_ok=True)
        countries.write_text(json.dumps(wdi_json("country"), indent=1), encoding="utf-8")

    for ind in cat["indicators"]:
        if ind["source"] not in WB_SOURCES:
            continue
        dest = wdi_raw_path(ind["code"])
        if dest.exists() and not refresh:
            if "series" in json.loads(dest.read_text(encoding="utf-8")):
                print(f"exists: {dest.relative_to(ROOT)}")
                continue
        src = WB_SOURCES[ind["source"]]
        print(f"downloading World Bank {ind['code']}")
        meta = wdi_json(f"indicator/{ind['code']}?source={src}")
        series = series_metadata(src, ind["code"])
        data = wdi_json(f"country/all/indicator/{ind['code']}?source={src}&date=1960:{dt.date.today().year}")
        dest.write_text(json.dumps({"meta": meta[0] if meta else {}, "series": series, "data": data}),
                        encoding="utf-8")
        stamps[f"wdi:{ind['code']}"] = today

    stamp_file.write_text(json.dumps(stamps, indent=1, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
