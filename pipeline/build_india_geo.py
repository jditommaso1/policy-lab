"""Build site/data/india.json: India's 28 states and 8 union territories as TopoJSON.

Source: "States from SOI" on Bharatlas (https://bharatlas.com/view/soi_states), a derivative
of the Survey of India administrative boundaries (CC0-1.0 / CC BY 4.0). It follows the
Government of India's official depiction: all of Jammu and Kashmir, Ladakh (including
Gilgit-Baltistan and Aksai Chin) and Arunachal Pradesh are inside India.

Features are keyed by the state's Local Government Directory (LGD) code, the Government of
India's official code list (see india_states.csv). Four small areas whose state is
disputed between two or three states are kept, marked `disputed`, and never coloured.

Usage: uv run python pipeline/build_india_geo.py
"""
from __future__ import annotations

import json
import warnings

import geopandas as gpd
import pandas as pd
import shapely
import topojson as tp

from common import RAW, ROOT, SITE_DATA

EQUAL_AREA = "ESRI:54009"
SMALL_KM2 = 2500      # smaller states/UTs (Chandigarh, Delhi, Puducherry...) also get a dot
SIMPLIFY = 0.0004     # Visvalingam-Whyatt area threshold, square degrees (India is ~30 degrees wide)
QUANTIZATION = 1e5
MIN_ISLAND_DEG2 = 0.0001   # islets smaller than ~1 km2 are dropped

warnings.filterwarnings("ignore", message="Geometry is in a geographic CRS")


def title_case_disputed(name: str) -> str:
    """'DISPUTED (MADHYA PRADESH & GUJARĀT)' -> 'Madhya Pradesh and Gujarat'."""
    inner = name[name.index("(") + 1:name.rindex(")")]
    parts = [p.strip().title() for p in inner.replace(" , ", ",").replace(" &", ",").split(",") if p.strip()]
    fix = {"Rajathan": "Rajasthan"}
    parts = [fix.get(p, p) for p in parts]
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def polygons_only(geom):
    """Keep the polygon parts (make_valid can add stray lines and points), dropping islets
    under MIN_ISLAND_KM2 that would vanish at any zoom, unless that would drop everything."""
    parts = [p for p in getattr(geom, "geoms", [geom]) if p.geom_type in ("Polygon", "MultiPolygon")]
    polys = [q for p in parts for q in getattr(p, "geoms", [p])]
    # ~0.0001 square degrees is about 1.2 km2 at India's latitudes
    big = [q for q in polys if q.area >= MIN_ISLAND_DEG2]
    return shapely.MultiPolygon(big or polys)


def main() -> None:
    states = pd.read_csv(ROOT / "pipeline" / "india_states.csv", dtype={"lgd": str}).fillna("")
    g = gpd.read_parquet(RAW / "india" / "SOI_States.parquet").to_crs(4326)
    g["lgd"] = g["State_LGD"].astype(int).astype(str)

    disputed = g[g["lgd"] == "0"].copy()
    g = g[g["lgd"] != "0"].merge(states, on="lgd", how="left", validate="one_to_one")
    missing = set(states["lgd"]) - set(g["lgd"])
    assert not missing and g["name"].notna().all(), f"LGD codes not matched: {missing}"

    disputed["id"] = [f"D{i + 1}" for i in range(len(disputed))]
    disputed["name"] = "Area disputed between " + disputed["STATE_C"].map(title_case_disputed)
    disputed["note"] = ""
    disputed["type"] = "disputed"
    g["id"] = g["lgd"]

    out = pd.concat([g[["id", "name", "type", "note", "geometry"]],
                     disputed[["id", "name", "type", "note", "geometry"]]], ignore_index=True)
    out = gpd.GeoDataFrame(out, geometry="geometry", crs=4326)
    out["geometry"] = [polygons_only(g) for g in out.geometry.make_valid()]
    out["geometry"] = shapely.orient_polygons(out.geometry.values, exterior_cw=True)

    area = out.to_crs(EQUAL_AREA).area / 1e6
    dots = []
    for geom, a, kind in zip(out.geometry, area, out["type"]):
        if a < SMALL_KM2 and kind != "disputed":
            # Dot on the largest piece (Puducherry, Lakshadweep etc. are scattered).
            parts = list(getattr(geom, "geoms", [geom]))
            p = max(parts, key=lambda q: q.area).representative_point()
            dots.append([round(p.x, 3), round(p.y, 3)])
        else:
            dots.append(None)
    out["dot"] = dots

    topo = tp.Topology(out, prequantize=QUANTIZATION, toposimplify=SIMPLIFY,
                       simplify_algorithm="vw", simplify_with="simplification",
                       object_name="regions")
    data = json.loads(topo.to_json())
    for geom in data["objects"]["regions"]["geometries"]:
        props = geom.pop("properties")
        geom["id"] = props["id"]
        geom["properties"] = {k: props[k] for k in ("name", "type", "note", "dot") if props.get(k)}
        if props["type"] == "disputed":
            geom["properties"]["disputed"] = True
    path = SITE_DATA / "india.json"
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"wrote {path.name}: {len(g)} states and UTs + {len(disputed)} disputed areas, "
          f"{path.stat().st_size / 1e3:.0f} kB, {sum(d is not None for d in dots)} dots")


if __name__ == "__main__":
    main()
