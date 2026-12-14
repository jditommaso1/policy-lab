"""Turn raw downloads into what the site serves.

For every indicator in catalog.yaml:
  site/data/ind/<id>.json   compact values for the map:
                            {"years": [...], "labels": [...]?, "values": {code: [...]}}
  site/downloads/<id>.zip   <id>.csv (tidy, one row per place and year) + README.txt
                            with source, license, citation and every change made
and one site/data/catalog.json listing them all (what the search box searches).

Places are countries (ISO 3166-1 alpha-3 codes) for `geo: world` indicators, and India's
states and union territories (Local Government Directory codes) for `geo: india`.
Only those places are kept: regional, income-group and national aggregates are dropped.
Values are not altered, except that the map file rounds them to 5 significant digits (the
CSV in the download keeps the source's full precision).

Usage: uv run python pipeline/build.py
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import zipfile

import numpy as np
import pandas as pd

from stamp import stamp
from common import DOWNLOADS, RAW, ROOT, SITE_DATA, load_catalog, wdi_raw_path

ZIP_DATE = (2020, 1, 1, 0, 0, 0)   # fixed timestamp so unchanged data gives identical zips

# NFHS survey rounds, shown on the map as one year each (the round's last fieldwork year).
NFHS_ROUNDS = [  # (column in the NFHS file, year on the map, label, round name)
    ("nfhs4_total", 2016, "2015–16", "NFHS-4"),
    ("nfhs5_total", 2021, "2019–21", "NFHS-5"),
]

PLACES = {
    "world": {"code": "country_code", "name": "country", "noun": "countries",
              "code_help": "ISO 3166-1 alpha-3 code (XKX = Kosovo, World Bank code)",
              "dropped": "Regional, income-group and world aggregates were removed; only countries remain."},
    "india": {"code": "state_code", "name": "state", "noun": "states and union territories of India",
              "code_help": "Local Government Directory (LGD) code of the state or union territory, "
                            "as used by the Government of India",
              "dropped": "The all-India row was removed; only states and union territories remain."},
}


# ---------- sources ----------

def read_hdr() -> pd.DataFrame:
    raw = (RAW / "hdr.csv").read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    df = pd.read_csv(io.StringIO(text), dtype={"iso3": str})
    return df[~df["iso3"].str.startswith("ZZ")]


def hdr_series(hdr: pd.DataFrame, code: str) -> pd.DataFrame:
    cols = [c for c in hdr.columns if c.rsplit("_", 1)[0] == code and c.rsplit("_", 1)[1].isdigit()]
    assert cols, f"no HDR columns for {code}"
    long = hdr.melt(id_vars=["iso3", "country"], value_vars=cols, var_name="col", value_name="value")
    long["year"] = long["col"].str.rsplit("_", n=1).str[1].astype(int)
    long = long.rename(columns={"iso3": "code", "country": "name"})
    return long.dropna(subset=["value"])[["code", "name", "year", "value"]]


def wdi_series(code: str, aggregates: set[str]) -> tuple[pd.DataFrame, dict]:
    raw = json.loads(wdi_raw_path(code).read_text(encoding="utf-8"))
    rows = [{"code": r["countryiso3code"], "name": r["country"]["value"],
             "year": int(r["date"]), "value": r["value"]}
            for r in raw["data"]
            if r["value"] is not None and r["countryiso3code"] and r["countryiso3code"] not in aggregates]
    return pd.DataFrame(rows), wb_meta(raw)


OPEN_LICENSES = {"CC BY-4.0", "CC BY 4.0"}


def wb_meta(raw: dict) -> dict:
    """One metadata dict for a World Bank series, from the indicator record and the series
    metadata (WGI series only have the latter)."""
    meta, series = raw.get("meta") or {}, raw.get("series") or {}
    return {
        "name": meta.get("name") or series.get("IndicatorName", ""),
        "sourceOrganization": meta.get("sourceOrganization") or series.get("Source", ""),
        "sourceNote": meta.get("sourceNote") or series.get("Longdefinition", ""),
        "unit": series.get("Unitofmeasure", ""),
        "license": series.get("License_Type", ""),
        "license_url": series.get("License_URL", ""),
        "topic": (meta.get("topics") and "; ".join(t.get("value", "") for t in meta["topics"])) or series.get("Topic", ""),
    }


# Bulk indicators: everything but the title is worked out here from the World Bank metadata.
UNIT_FIXES = {   # where the name carries no usable unit
    "SP.POP.TOTL": "people", "SM.POP.NETM": "people", "ST.INT.ARVL": "arrivals",
    "VC.BTL.DETH": "deaths", "VC.IDP.NWDS": "people", "IP.PAT.RESD": "applications",
    "IP.JRN.ARTC.SC": "articles", "IS.AIR.PSGR": "passengers",
    "SE.PRM.ENRL.TC.ZS": "pupils per teacher", "SH.ALC.PCAP.LI": "litres of pure alcohol per person aged 15+",
    "ER.H2O.FWST.ZS": "% of available freshwater", "SH.DYN.NCOM.ZS": "% chance of dying between ages 30 and 70",
    "ER.H2O.INTR.PC": "cubic metres per person",
}
NOT_UNITS = re.compile(r"estimate|cumulative", re.I)   # parentheses that qualify the data, not its unit
STOPWORDS = set("a an and the of in to for by at on or per with from as is are be total approx estimate estimates modeled current ages".split())


def unit_from(name: str, meta: dict, code: str) -> str:
    if code in UNIT_FIXES:
        return UNIT_FIXES[code]
    parts = [p.strip() for p in re.findall(r"\(([^()]*)\)", name) if not NOT_UNITS.search(p)]
    unit = parts[-1] if parts else (meta.get("unit") or "")
    if unit == "%" and (meta.get("unit") or "").startswith("% "):   # "%" alone: the metadata says of what
        unit = meta["unit"]
    unit = re.sub(r"^annual %$", "% a year", unit)
    unit = re.sub(r"^(.*) %$", r"% \1", unit) if not unit.startswith("%") and unit.endswith(" %") else unit
    return unit


def short_description(text: str, limit: int = 520) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind(".) "))
    return cut[:end + 1] if end > 120 else cut.rsplit(" ", 1)[0] + "…"


def complete_bulk(ind: dict, meta: dict, df: pd.DataFrame) -> None:
    name = meta["name"]
    v = df["value"]
    ind["unit"] = unit_from(name, meta, ind["code"])
    # Log colours only for data bunched near zero with a long tail (population, GDP, HIV...):
    # positive, spanning orders of magnitude, with the median far below the top.
    positive = (v > 0).mean() > 0.98
    lo, med, hi = np.percentile(v[v > 0], [3, 50, 99]) if positive else (0, 0, 0)
    ind["scale"] = "log" if positive and lo > 0 and hi / lo > 50 and med / hi < 0.15 else "linear"
    mid = float(np.median(v.abs()))
    ind["format"] = ",.0f" if mid >= 100 else ".1f" if mid >= 1 else ".2f"
    if ind["source"] == "wgi":   # Worldwide Governance Indicators: a fixed, symmetric scale
        ind.update(unit="score, -2.5 (weak) to 2.5 (strong)", format=".2f", scale="linear", domain=[-2.5, 2.5])
    words = re.findall(r"[a-z0-9$%]+", " ".join([name, ind["title"], ind["theme"], meta["topic"]]).lower())
    ind["keywords"] = sorted({w for w in words if w not in STOPWORDS and len(w) > 2} | {ind["theme"].lower()})
    ind["description"] = short_description(meta["sourceNote"]) or name


def wdi_aggregates() -> set[str]:
    countries = json.loads((RAW / "wdi" / "_countries.json").read_text(encoding="utf-8"))
    return {c["id"] for c in countries if c["region"]["value"] == "Aggregates"}


def india_states() -> pd.DataFrame:
    return pd.read_csv(ROOT / "pipeline" / "india_states.csv", dtype={"lgd": str}).fillna("")


def read_nfhs() -> pd.DataFrame:
    df = pd.read_csv(RAW / "india" / "nfhs5_states.csv", dtype=str, encoding="utf-8")
    df["number"] = df["indicator"].str.extract(r"^(\d+)\.", expand=False).astype(int)
    return df


def nfhs_series(nfhs: pd.DataFrame, number: int, states: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    rows = nfhs[(nfhs["number"] == number) & (nfhs["state"] != "India")]
    assert len(rows) == len(states), f"NFHS indicator {number}: {len(rows)} rows"
    lgd = dict(zip(states["nfhs"], states["lgd"]))
    out = []
    for r in rows.itertuples(index=False):
        for col, year, label, _ in NFHS_ROUNDS:
            v = getattr(r, col)
            if isinstance(v, str) and v.strip():
                out.append({"code": lgd[r.state_code], "name": r.state, "year": year,
                            "label": label, "value": float(v)})
    name = rows["indicator"].iloc[0].split(". ", 1)[1]
    return pd.DataFrame(out), name


# ---------- helpers ----------

def sig(v: float, digits: int = 5) -> float:
    return float(f"{v:.{digits}g}")


def colour_domain(values: pd.Series, ind: dict) -> list[float]:
    if "domain" in ind:
        return ind["domain"]
    lo, hi = np.percentile(values, [1, 99])
    if ind["scale"] == "log":   # a few near-zero values would otherwise take most of the colours
        lo = max(np.percentile(values[values > 0], 3), values[values > 0].min())
    return [sig(lo, 3), sig(hi, 3)]


def readme(ind: dict, src: dict, df: pd.DataFrame, fetched: str, meta) -> str:
    place = PLACES[ind["geo"]]
    span = (", ".join(f"{r} ({lab})" for _, _, lab, r in NFHS_ROUNDS) if "label" in df
            else f"{df['year'].min()}-{df['year'].max()}")
    lines = [
        ind["title"],
        "=" * len(ind["title"]),
        "",
        ind["description"].strip(),
        "",
        f"Unit: {ind['unit'] or '(index, no unit)'}",
        f"Coverage: {df['code'].nunique()} {place['noun']}, {span} ({len(df):,} values)",
        "",
        "Files",
        "-----",
        f"{ind['id']}.csv  one row per place and year with a value:",
        f"    {place['code']:<13} {place['code_help']}",
        f"    {place['name']:<13} name as the source writes it",
    ]
    if "label" in df:
        lines += ["    survey        survey round and the years its fieldwork ran",
                  "    year          last fieldwork year of the round (used to place it on the map's timeline)"]
    else:
        lines += ["    year          year the value refers to"]
    lines += ["    value         the value, as published by the source", "", "Source", "------", src["name"]]
    if ind["source"] in ("wdi", "wgi"):
        lines += [f"Indicator: {ind['code']} - {meta['name']}"]
        if meta.get("sourceOrganization"):
            lines += ["", "Original source (as credited by the World Bank):", meta["sourceOrganization"].strip()]
        if meta.get("sourceNote"):
            lines += ["", "World Bank definition:", meta["sourceNote"].strip()]
        if ind["source"] == "wdi":
            lines += ["", f"Indicator page: https://data.worldbank.org/indicator/{ind['code']}"]
    elif ind["source"] == "nfhs":
        lines += [f"Fact-sheet indicator {ind['code']}: {meta}", f"File: {src['file']}",
                  "The compilation was made from the official PDF fact sheets; spot-check values",
                  f"against {src['url']} before formal use."]
    else:
        lines += [f"Indicator: {ind['code']}", f"File: {src['file']}"]
    lines += [
        f"Downloaded: {fetched}", "",
        "Citation", "--------", src["citation"].strip(), "",
        "License", "-------", f"{src['license']} - {src['license_url']}",
        "This extract is shared under the same license. Credit the original source above.", "",
        "Changes made by Policy Lab", "--------------------------",
        "- Reshaped to one row per place and year; rows without a value were dropped.",
        f"- {place['dropped']}",
    ]
    if ind["geo"] == "india":
        lines += ["- State codes added (Local Government Directory)."]
    lines += ["- Values are otherwise exactly as published.", "",
              "Built with the reproducible pipeline at https://github.com/jditommaso1/policy-lab", ""]
    return "\n".join(lines)


def write_zip(path, members: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name, text in members.items():
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            if name.endswith(".txt"):
                text = text.replace("\n", "\r\n")   # readable in Windows Notepad
            elif name.endswith(".csv"):
                text = "﻿" + text                  # BOM: Excel then reads accents right
            z.writestr(info, text)


def to_csv(df: pd.DataFrame, geo: str) -> str:
    place = PLACES[geo]
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    surveys = {year: f"{r} ({lab})" for _, year, lab, r in NFHS_ROUNDS}
    if "label" in df:
        w.writerow([place["code"], place["name"], "survey", "year", "value"])
        for r in df.sort_values(["code", "year"]).itertuples(index=False):
            w.writerow([r.code, r.name, surveys[r.year], r.year, repr(float(r.value))])
    else:
        w.writerow([place["code"], place["name"], "year", "value"])
        for r in df.sort_values(["code", "year"]).itertuples(index=False):
            w.writerow([r.code, r.name, r.year, repr(float(r.value))])
    return out.getvalue()


def map_ids(name: str, obj: str) -> set[str]:
    topo = json.loads((SITE_DATA / name).read_text(encoding="utf-8"))
    return {g["id"] for g in topo["objects"][obj]["geometries"]}


# ---------- main ----------

def main() -> None:
    cat = load_catalog()
    fetched = json.loads((RAW / "fetched.json").read_text(encoding="utf-8"))
    hdr, aggregates = read_hdr(), wdi_aggregates()
    nfhs, states = read_nfhs(), india_states()
    maps = cat["maps"]
    assert set(maps) == set(PLACES), "every map view needs an entry in PLACES"
    ids = {k: map_ids(m["file"].removeprefix("data/"), m["object"]) for k, m in maps.items()}

    (SITE_DATA / "ind").mkdir(parents=True, exist_ok=True)
    entries, names = [], {}
    for ind in cat["indicators"]:
        ind.setdefault("geo", "world")
        src = cat["sources"][ind["source"]]
        if ind["source"] == "hdr":
            df, meta, when = hdr_series(hdr, ind["code"]), None, fetched["hdr"]
        elif ind["source"] in ("wdi", "wgi"):
            df, meta = wdi_series(ind["code"], aggregates)
            when = fetched[f"wdi:{ind['code']}"]
            if meta["license"]:   # only openly licensed series may be shared in the downloads
                assert meta["license"] in OPEN_LICENSES, f"{ind['code']} is licensed {meta['license']}"
            if ind.get("bulk"):
                complete_bulk(ind, meta, df)
        elif ind["source"] == "nfhs":
            df, meta = nfhs_series(nfhs, int(ind["code"]), states)
            when = fetched["nfhs"]
        else:
            raise ValueError(f"unknown source {ind['source']}")
        assert not df.duplicated(["code", "year"]).any(), ind["id"]
        if ind["geo"] == "world":
            for r in df.drop_duplicates("code").itertuples():
                names.setdefault(r.code, r.name)

        if "label" in df:   # survey rounds: only the rounds' years, with their labels
            years = sorted(df["year"].unique().tolist())
            labels = [df.loc[df["year"] == y, "label"].iloc[0] for y in years]
        else:
            years = list(range(int(df["year"].min()), int(df["year"].max()) + 1))
            labels = None
        wide = df.pivot(index="code", columns="year", values="value").reindex(columns=years)
        values = {code: [None if math.isnan(v) else sig(v) for v in row]
                  for code, row in zip(wide.index, wide.to_numpy())}
        counts = wide.notna().sum()
        default_year = int(max(y for y in years if counts[y] >= 0.5 * counts.max()))
        payload = {"id": ind["id"], "years": years, "values": values}
        if labels:
            payload["labels"] = labels
        (SITE_DATA / "ind" / f"{ind['id']}.json").write_text(
            json.dumps(payload, separators=(",", ":")), encoding="utf-8")

        zip_path = DOWNLOADS / f"{ind['id']}.zip"
        write_zip(zip_path, {f"{ind['id']}.csv": to_csv(df, ind["geo"]),
                             "README.txt": readme(ind, src, df, when, meta)})

        unmapped = sorted(set(values) - ids[ind["geo"]])
        entry = {
            "id": ind["id"], "geo": ind["geo"], "theme": ind["theme"], "better": ind["better"], "title": ind["title"], "source": ind["source"],
            "code": str(ind["code"]), "unit": ind["unit"], "format": ind["format"], "scale": ind["scale"],
            "domain": colour_domain(df["value"], ind), "keywords": ind["keywords"],
            "description": " ".join(ind["description"].split()),
            "years": [years[0], years[-1]], "default_year": default_year,
            "places": int(df["code"].nunique()),
            "download": f"downloads/{ind['id']}.zip", "download_kb": round(zip_path.stat().st_size / 1e3),
            "unmapped": unmapped,
        }
        if labels:
            entry["year_labels"] = [labels[0], labels[-1]]
        entries.append(entry)
        print(f"{ind['id']:24} {years[0]}-{years[-1]}  {df['code'].nunique():3} places  "
              f"default {default_year}  not on map: {', '.join(unmapped) or '-'}")

    sources = {k: {f: v[f] for f in ("name", "short", "url", "license", "license_url", "citation")}
               for k, v in cat["sources"].items()}
    geo_of = {e["id"]: e["geo"] for e in entries}
    for key, m in maps.items():
        for sid in m["suggestions"]:
            assert geo_of.get(sid) == key, f"suggestion {sid} is not an indicator of the {key} map"
        m["topics"] = sum(g == key for g in geo_of.values())
        m["map_note"] = " ".join(m.get("map_note", "").split())
    (SITE_DATA / "catalog.json").write_text(json.dumps(
        {"maps": maps, "sources": sources, "indicators": entries, "names": dict(sorted(names.items()))},
        indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote catalog.json with {len(entries)} indicators")
    print(f"stamped index.html with site version {stamp()}")


if __name__ == "__main__":
    main()
