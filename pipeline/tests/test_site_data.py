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
from build import PLACES, colour_domain, india_states, read_nfhs, sig  # noqa: E402
from common import DOWNLOADS, RAW, SITE, SITE_DATA, load_catalog  # noqa: E402
from stamp import site_version  # noqa: E402
from build_backdrop import END, START, build_scene  # noqa: E402

# Places the World Bank reports on but Natural Earth's 1:50m map has no outline for.
ALLOWED_UNMAPPED = {"CHI", "GIB"}


@pytest.fixture(scope="module")
def site_catalog():
    return json.loads((SITE_DATA / "catalog.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def world():
    return gpd.read_file(SITE_DATA / "world.json").set_crs(4326, allow_override=True)


@pytest.fixture(scope="module")
def india():
    return gpd.read_file(SITE_DATA / "india.json").set_crs(4326, allow_override=True)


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
        assert ind["geo"] in PLACES
        assert ind["theme"] and ind["unit"] is not None, ind["id"]
        assert ind["better"] in ("high", "low", "neutral"), ind["id"]


@pytest.mark.parametrize("ind", load_catalog()["indicators"], ids=lambda i: i["id"])
def test_indicator_files(ind, site_catalog):
    entry = next(e for e in site_catalog["indicators"] if e["id"] == ind["id"])
    data = json.loads((SITE_DATA / "ind" / f"{ind['id']}.json").read_text(encoding="utf-8"))
    years = data["years"]
    if "labels" in data:   # survey rounds: sorted years, one label each
        assert years == sorted(set(years)) and len(data["labels"]) == len(years)
        assert [data["labels"][0], data["labels"][-1]] == entry["year_labels"]
    else:
        assert years == list(range(years[0], years[-1] + 1))
    assert [years[0], years[-1]] == entry["years"]
    india_codes = set(india_states()["lgd"])
    n_values = 0
    for code, row in data["values"].items():
        if entry["geo"] == "world":
            assert len(code) == 3 and code.isupper(), code
        else:
            assert code in india_codes, code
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
    place = PLACES[entry["geo"]]
    expected = {place["code"], place["name"], "year", "value"} | ({"survey"} if "labels" in data else set())
    assert set(rows[0]) == expected
    # The map file only rounds: every CSV value must agree with it to 5 significant digits.
    lookup = data["values"]
    for r in rows[:: max(1, len(rows) // 500)]:
        v = lookup[r[place["code"]]][years.index(int(r["year"]))]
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
    for ind in (i for i in site_catalog["indicators"] if i["geo"] == "world"):
        data = json.loads((SITE_DATA / "ind" / f"{ind['id']}.json").read_text(encoding="utf-8"))
        assert set(data["values"]) <= names


def test_colour_domain():
    s = pd.Series(range(1, 101), dtype=float)
    assert colour_domain(s, {"scale": "linear", "domain": [0, 100]}) == [0, 100]
    lo, hi = colour_domain(s, {"scale": "linear"})
    assert 1 < lo < 3 and 98 < hi < 100
    assert colour_domain(pd.Series([0.0, 0.0, 5.0, 50.0]), {"scale": "log"})[0] > 0


def test_india_map(india):
    """Survey of India boundaries: 36 states/UTs keyed by LGD code, plus disputed areas."""
    states = india_states()
    regions = india[~india["id"].str.startswith("D")]
    assert sorted(regions["id"]) == sorted(states["lgd"])
    assert india["id"].is_unique
    by_id = india.set_index("id").geometry
    # India's official depiction (as in the Survey of India's political map).
    official = {
        "37": [(74.31, 35.92), (79.5, 35.2), (77.58, 34.16)],   # Ladakh: Gilgit, Aksai Chin, Leh
        "1": [(73.47, 34.37), (74.80, 34.08)],                  # Jammu and Kashmir: Muzaffarabad, Srinagar
        "12": [(91.86, 27.59)],                                  # Arunachal Pradesh: Tawang
    }
    for code, points in official.items():
        for xy in points:
            assert by_id[code].contains(Point(xy)), (code, xy)
    area_km2 = india.to_crs("ESRI:54009").area.sum() / 1e6
    assert 3.2e6 < area_km2 < 3.35e6    # official figure: 3,287,263 km2


def test_nfhs_indicator_numbers():
    """Catalog codes point at the intended NFHS rows: check all-India values against the
    published NFHS-5 / NFHS-4 national fact sheet."""
    if not (RAW / "india" / "nfhs5_states.csv").exists():
        pytest.skip("raw NFHS file not downloaded (run pipeline/fetch.py)")
    nfhs = read_nfhs()
    india_row = nfhs[nfhs["state"] == "India"].set_index("number")
    published = {81: ("35.5", "38.4"), 92: ("67.1", "58.6"), 57: ("76.4", "62.0"), 50: ("88.6", "78.9"),
                 22: ("2.0", "2.2"), 20: ("23.3", "26.8")}
    for number, (nfhs5, nfhs4) in published.items():
        row = india_row.loc[number]
        assert (float(row["nfhs5_total"]), float(row["nfhs4_total"])) == (float(nfhs5), float(nfhs4)), number
    codes = {int(i["code"]) for i in load_catalog()["indicators"] if i["source"] == "nfhs"}
    assert codes <= set(india_row.index)


def test_map_views(site_catalog):
    """Every view has outlines, topics and valid suggestions; every topic belongs to a view."""
    maps = site_catalog["maps"]
    assert set(maps) == set(PLACES)
    geo_of = {i["id"]: i["geo"] for i in site_catalog["indicators"]}
    assert set(geo_of.values()) == set(maps)
    for key, m in maps.items():
        assert (SITE_DATA.parent / m["file"]).exists(), m["file"]
        assert m["topics"] == sum(g == key for g in geo_of.values()) > 0
        assert m["suggestions"] and all(geo_of[s] == key for s in m["suggestions"])
        assert m["projection"] in ("equal-earth", "conic")


def test_site_version_stamp_is_current():
    """index.html must name the current version of app.js, style.css and the data, or
    returning visitors can get a mix of old and new files. Fix: uv run python pipeline/stamp.py"""
    html = (SITE / "index.html").read_text(encoding="utf-8")
    v = site_version()
    for needed in (f'"app.js?v={v}"', f'"style.css?v={v}"', f'<meta name="version" content="{v}">'):
        assert needed in html, needed


def test_backdrop_is_current_and_inert():
    """The backdrop in index.html is the one build_backdrop.py makes, and it stays out of the way:
    hidden from screen readers, no scripts, and no ids or classes without the bd- prefix."""
    html = (SITE / "index.html").read_text(encoding="utf-8")
    block = html[html.index(START):html.index(END)]
    assert build_scene() in block, "run pipeline/build_backdrop.py"
    assert '<div class="backdrop" aria-hidden="true">' in block
    assert "<script" not in block and "<style" not in block
    import re
    assert all(i.startswith("bd-") for i in re.findall(r'id="([^"]+)"', block))
    classes = {c for group in re.findall(r'class="([^"]+)"', block) for c in group.split()}
    assert classes and all(c.startswith("bd-") or c == "backdrop" for c in classes), classes
    css = (SITE / "style.css").read_text(encoding="utf-8")
    assert "pointer-events: none" in css.split(".backdrop {", 1)[1].split("}", 1)[0]
    assert "prefers-reduced-motion" in css.split("/* Backdrop", 1)[1]
