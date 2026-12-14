"""Checks on what the pipeline wrote to site/. Run after build_geo.py and build.py:

    uv run pytest
"""
from __future__ import annotations

import csv
import io
import json
import sys
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from build import colour_domain, sig  # noqa: E402
from common import DOWNLOADS, SITE_DATA, load_catalog  # noqa: E402

# Places the World Bank reports on but Natural Earth's 1:50m map has no outline for.
ALLOWED_UNMAPPED = {"CHI", "GIB"}


@pytest.fixture(scope="module")
def site_catalog():
    return json.loads((SITE_DATA / "catalog.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def world():
    return gpd.read_file(SITE_DATA / "world.json").set_crs(4326, allow_override=True)


def test_catalog_matches_yaml(site_catalog):
    ids = [i["id"] for i in load_catalog()["indicators"]]
    assert len(ids) == len(set(ids))
    assert [i["id"] for i in site_catalog["indicators"]] == ids
    for ind in site_catalog["indicators"]:
        assert ind["source"] in site_catalog["sources"]
        assert len(ind["keywords"]) >= 3, ind["id"]
        assert ind["scale"] in ("linear", "log")
        lo, hi = ind["domain"]
        assert lo < hi and (ind["scale"] == "linear" or lo > 0), ind["id"]
        assert ind["years"][0] <= ind["default_year"] <= ind["years"][1]


@pytest.mark.parametrize("ind", load_catalog()["indicators"], ids=lambda i: i["id"])
def test_indicator_files(ind, site_catalog):
    entry = next(e for e in site_catalog["indicators"] if e["id"] == ind["id"])
    data = json.loads((SITE_DATA / "ind" / f"{ind['id']}.json").read_text(encoding="utf-8"))
    years = data["years"]
    assert years == list(range(years[0], years[-1] + 1))
    assert [years[0], years[-1]] == entry["years"]
    n_values = 0
    for iso, row in data["values"].items():
        assert len(iso) == 3 and iso.isupper(), iso
        assert len(row) == len(years)
        assert any(v is not None for v in row)
        n_values += sum(v is not None for v in row)
    assert set(entry["unmapped"]) <= ALLOWED_UNMAPPED

    with zipfile.ZipFile(DOWNLOADS / f"{ind['id']}.zip") as z:
        assert sorted(z.namelist()) == ["README.txt", f"{ind['id']}.csv"]
        text = z.read(f"{ind['id']}.csv").decode("utf-8-sig")
        readme = z.read("README.txt").decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == n_values, "zip CSV and map file disagree on how many values exist"
    assert set(rows[0]) == {"country_code", "country", "year", "value"}
    # The map file only rounds: every CSV value must agree with it to 5 significant digits.
    lookup = data["values"]
    for r in rows[:: max(1, len(rows) // 500)]:
        v = lookup[r["country_code"]][int(r["year"]) - years[0]]
        assert v == sig(float(r["value"]))
    for needed in ("License", "Citation", "Changes made", entry["title"]):
        assert needed in readme


def test_zips_are_reproducible():
    """Fixed timestamps: rebuilding with unchanged data must not change the zip bytes."""
    for z in DOWNLOADS.glob("*.zip"):
        with zipfile.ZipFile(z) as f:
            assert {i.date_time for i in f.infolist()} == {(2020, 1, 1, 0, 0, 0)}


def test_world_map(world):
    assert world["id"].is_unique
    assert "ATA" not in set(world["id"])
    for code in ("UKR", "RUS", "SOM", "CYP", "XKX", "USA", "CHN", "IND", "BRA"):
        assert code in set(world["id"]), code
    by_id = world.set_index("id").geometry
    crimea, taman = Point(34.1, 45.0), Point(37.0, 45.2)
    assert by_id["UKR"].contains(crimea)
    assert not by_id["RUS"].contains(crimea)
    assert by_id["RUS"].contains(taman)
    assert by_id["SOM"].contains(Point(45.0, 9.5))   # Hargeisa region (Somaliland)


def test_every_country_with_data_has_a_name(site_catalog, world):
    names = set(site_catalog["names"]) | set(world["id"])
    for ind in site_catalog["indicators"]:
        data = json.loads((SITE_DATA / "ind" / f"{ind['id']}.json").read_text(encoding="utf-8"))
        assert set(data["values"]) <= names


def test_colour_domain():
    s = pd.Series(range(1, 101), dtype=float)
    assert colour_domain(s, {"scale": "linear", "domain": [0, 100]}) == [0, 100]
    lo, hi = colour_domain(s, {"scale": "linear"})
    assert 1 < lo < 3 and 98 < hi < 100
    assert colour_domain(pd.Series([0.0, 0.0, 5.0, 50.0]), {"scale": "log"})[0] > 0
