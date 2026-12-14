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


def load_catalog() -> dict:
    with open(ROOT / "pipeline" / "catalog.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def wdi_raw_path(code: str) -> Path:
    return RAW / "wdi" / f"{code}.json"
