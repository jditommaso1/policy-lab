"""Build site/data/world.json: country outlines as TopoJSON, keyed by ISO 3166 alpha-3.

Source: Natural Earth 1:50m admin-0 countries (public domain). Changes, so the map
matches how UNDP and the World Bank count countries:

- Features without an ISO code get the code the data sources use: Kosovo -> XKX
  (World Bank code); Somaliland is merged into Somalia and Northern Cyprus into Cyprus.
- Crimea is moved from Russia to Ukraine (Natural Earth's default file draws it as
  Russian; both data sources report it within Ukraine, in line with UN General
  Assembly resolution 68/262).
- Antarctica is dropped (no data, and it takes a fifth of the map's height).
- Countries smaller than SMALL_KM2 get a `dot` property (a point to draw as a circle)
  so tiny states stay visible and hoverable at world scale.

Usage: uv run python pipeline/build_geo.py
"""
from __future__ import annotations

import json
import warnings

import geopandas as gpd
import shapely
import topojson as tp
from shapely.geometry import box

from common import RAW, SITE_DATA

EQUAL_AREA = "ESRI:54009"
SMALL_KM2 = 2500
SIMPLIFY = 0.01        # Visvalingam-Whyatt area threshold, square degrees
QUANTIZATION = 1e5
CODE_FIXES = {"KOS": "XKX", "SOL": "SOM", "CYN": "CYP"}
# Display names: Natural Earth's NAME_LONG, except where a shorter common name reads better.
NAME_FIXES = {"KOR": "South Korea", "PRK": "North Korea", "RUS": "Russia", "LAO": "Laos",
              "CZE": "Czechia", "SWZ": "Eswatini", "TUR": "Türkiye", "COG": "Congo",
              "FSM": "Micronesia", "GMB": "The Gambia", "BHS": "The Bahamas"}
# Crimea and the Arabat Spit; stops short of Russia's Taman peninsula across the Kerch Strait.
CRIMEA = box(32.3, 44.3, 36.66, 46.25)

warnings.filterwarnings("ignore", message="Geometry is in a geographic CRS")


def main() -> None:
    g = gpd.read_file(RAW / "ne_50m_admin_0_countries.geojson")
    g = g[g["ADM0_A3"] != "ATA"].copy()
    code = g["ISO_A3_EH"].where(g["ISO_A3_EH"] != "-99", g["ADM0_A3"])
    g["id"] = code.replace(CODE_FIXES)
    g["name"] = g["NAME_LONG"].where(~g["id"].isin(NAME_FIXES), g["id"].map(NAME_FIXES))

    rus = g.index[g["id"] == "RUS"][0]
    ukr = g.index[g["id"] == "UKR"][0]
    crimea = g.at[rus, "geometry"].intersection(CRIMEA)
    assert 20_000 < gpd.GeoSeries([crimea], crs=4326).to_crs(EQUAL_AREA).area[0] / 1e6 < 30_000
    g.at[rus, "geometry"] = g.at[rus, "geometry"].difference(CRIMEA)
    g.at[ukr, "geometry"] = g.at[ukr, "geometry"].union(crimea)

    # Merged features (Somaliland, Northern Cyprus, Australia's small dependencies, which
    # share its ISO code) keep the name and label point of the main country.
    main_rows = (g.assign(own=g["ADM0_A3"] == g["id"]).sort_values("own", ascending=False)
                 .drop_duplicates("id").set_index("id"))
    g = g.dissolve(by="id", as_index=False)[["id", "geometry"]]
    g["name"] = g["id"].map(main_rows["name"])
    g["geometry"] = g.geometry.make_valid()
    # d3-geo works on the sphere and reads ring direction to tell inside from outside:
    # outer rings must run clockwise (the reverse of the GeoJSON convention).
    g["geometry"] = shapely.orient_polygons(g.geometry.values, exterior_cw=True)

    area = g.to_crs(EQUAL_AREA).area / 1e6
    lx, ly = g["id"].map(main_rows["LABEL_X"]), g["id"].map(main_rows["LABEL_Y"])
    g["dot"] = [[round(x, 3), round(y, 3)] if a < SMALL_KM2 else None
                for a, x, y in zip(area, lx, ly)]

    topo = tp.Topology(g, prequantize=QUANTIZATION, toposimplify=SIMPLIFY,
                       simplify_algorithm="vw", simplify_with="simplification",
                       object_name="countries")
    out = json.loads(topo.to_json())
    for geom in out["objects"]["countries"]["geometries"]:
        props = geom.pop("properties")
        geom["id"] = props["id"]
        geom["properties"] = {"name": props["name"]}
        if props.get("dot"):
            geom["properties"]["dot"] = props["dot"]
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    path = SITE_DATA / "world.json"
    path.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {path.name}: {len(g)} countries, {path.stat().st_size / 1e3:.0f} kB, "
          f"{sum(d is not None for d in g['dot'])} small-country dots")


if __name__ == "__main__":
    main()
