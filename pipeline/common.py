"""Shared paths and helpers for the pipeline."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
SITE = ROOT / "site"
SITE_DATA = SITE / "data"
DOWNLOADS = SITE / "downloads"

WDI_API = "https://api.worldbank.org/v2"
NATURAL_EARTH = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
                 "geojson/ne_50m_admin_0_countries.geojson")
# Survey of India state/UT boundaries, via Bharatlas (CC0-1.0 / CC BY 4.0).
INDIA_STATES = "https://data.bharatlas.com/admin/states/SOI_States.8d6d1ef2.parquet"


WB_SOURCES = {"wdi": "2", "wgi": "3"}   # World Bank API source ids


def slug(title: str) -> str:
    """'Infant mortality rate' -> 'infant_mortality_rate' (ids for bulk indicators)."""
    out = "".join(c.lower() if c.isalnum() else "_" for c in title.replace("%", " pct ").replace("$", " usd "))
    return "_".join(w for w in out.split("_") if w)


def load_catalog() -> dict:
    """catalog.yaml, with the one-line World Bank entries of catalog_bulk.yaml appended to
    `indicators` as {id, theme, source, code, title, bulk: True}. build.py fills in the rest
    (unit, description, scale, format, keywords) from the World Bank's metadata."""
    with open(ROOT / "pipeline" / "catalog.yaml", encoding="utf-8") as f:
        cat = yaml.safe_load(f)
    with open(ROOT / "pipeline" / "catalog_bulk.yaml", encoding="utf-8") as f:
        bulk = yaml.safe_load(f)
    better = {code: side for side, codes in bulk.pop("better").items() for code in codes.split()}
    for theme, by_source in bulk.items():
        for source, entries in by_source.items():
            assert source in WB_SOURCES, f"bulk source must be one of {list(WB_SOURCES)}"
            for code, title in entries.items():
                cat["indicators"].append({"id": slug(title), "theme": theme, "source": source,
                                          "code": code, "title": title, "bulk": True,
                                          "better": better.pop(code, "high")})
    assert not better, f"better: codes not in the list: {sorted(better)}"
    ids = [i["id"] for i in cat["indicators"]]
    dupes = {i for i in ids if ids.count(i) > 1}
    assert not dupes, f"duplicate indicator ids: {dupes}"
    return cat


def wdi_raw_path(code: str) -> Path:
    return RAW / "wdi" / f"{code}.json"
