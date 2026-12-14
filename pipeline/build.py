"""Turn raw downloads into what the site serves.

For every indicator in catalog.yaml:
  site/data/ind/<id>.json   compact values for the map: {"years": [...], "values": {ISO3: [...]}}
  site/downloads/<id>.zip   <id>.csv (tidy: country_code, country, year, value) + README.txt
                            with source, license, citation and every change made
and one site/data/catalog.json listing them all (what the search box searches).

Only countries are kept: regional and income-group aggregates are dropped. Values are
not altered, except that the map file rounds them to 5 significant digits (the CSV in
the download keeps the source's full precision).

Usage: uv run python pipeline/build.py
"""
from __future__ import annotations

import csv
import io
import json
import math
import zipfile

import numpy as np
import pandas as pd

from common import DOWNLOADS, RAW, SITE_DATA, load_catalog, wdi_raw_path

ZIP_DATE = (2020, 1, 1, 0, 0, 0)   # fixed timestamp so unchanged data gives identical zips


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
    return long.dropna(subset=["value"])[["iso3", "country", "year", "value"]]


def wdi_series(code: str, aggregates: set[str]) -> tuple[pd.DataFrame, dict]:
    raw = json.loads(wdi_raw_path(code).read_text(encoding="utf-8"))
    rows = [{"iso3": r["countryiso3code"], "country": r["country"]["value"],
             "year": int(r["date"]), "value": r["value"]}
            for r in raw["data"]
            if r["value"] is not None and r["countryiso3code"] and r["countryiso3code"] not in aggregates]
    return pd.DataFrame(rows), raw["meta"]


def wdi_aggregates() -> set[str]:
    countries = json.loads((RAW / "wdi" / "_countries.json").read_text(encoding="utf-8"))
    return {c["id"] for c in countries if c["region"]["value"] == "Aggregates"}


def sig(v: float, digits: int = 5) -> float:
    return float(f"{v:.{digits}g}")


def colour_domain(values: pd.Series, ind: dict) -> list[float]:
    if "domain" in ind:
        return ind["domain"]
    lo, hi = np.percentile(values, [1, 99])
    if ind["scale"] == "log":
        lo = max(lo, values[values > 0].min())
    return [sig(lo, 3), sig(hi, 3)]


def readme(ind: dict, src: dict, df: pd.DataFrame, fetched: str, wdi_meta: dict | None) -> str:
    lines = [
        ind["title"],
        "=" * len(ind["title"]),
        "",
        ind["description"].strip(),
        "",
        f"Unit: {ind['unit'] or '(index, no unit)'}",
        f"Coverage: {df['iso3'].nunique()} countries, {df['year'].min()}-{df['year'].max()} "
        f"({len(df):,} country-year values)",
        "",
        "Files",
        "-----",
        f"{ind['id']}.csv  one row per country and year with a value:",
        "    country_code  ISO 3166-1 alpha-3 code (XKX = Kosovo, World Bank code)",
        "    country       country name as the source writes it",
        "    year          year the value refers to",
        "    value         the value, as published by the source",
        "",
        "Source",
        "------",
        src["name"],
        f"Indicator: {ind['code']}" + (f" - {wdi_meta['name']}" if wdi_meta else ""),
    ]
    if wdi_meta:
        if wdi_meta.get("sourceOrganization"):
            lines += ["", "Original source (as credited by the World Bank):",
                      wdi_meta["sourceOrganization"].strip()]
        if wdi_meta.get("sourceNote"):
            lines += ["", "World Bank definition:", wdi_meta["sourceNote"].strip()]
        lines += ["", f"Indicator page: https://data.worldbank.org/indicator/{ind['code']}"]
    else:
        lines += [f"File: {src['file']}"]
    lines += [
        f"Downloaded: {fetched}",
        "",
        "Citation",
        "--------",
        src["citation"].strip(),
        "",
        "License",
        "-------",
        f"{src['license']} - {src['license_url']}",
        "This extract is shared under the same license. Credit the original source above.",
        "",
        "Changes made by Policy Lab",
        "--------------------------",
        "- Reshaped to one row per country and year; rows without a value were dropped.",
        "- Regional, income-group and world aggregates were removed; only countries remain.",
        "- Values are otherwise exactly as published.",
        "",
        "Built with the reproducible pipeline at https://github.com/jditommaso1/policy-lab",
        "",
    ]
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
                text = "\ufeff" + text                  # BOM: Excel then reads accents right
            z.writestr(info, text)


def to_csv(df: pd.DataFrame) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["country_code", "country", "year", "value"])
    for r in df.sort_values(["iso3", "year"]).itertuples(index=False):
        w.writerow([r.iso3, r.country, r.year, repr(float(r.value))])
    return out.getvalue()


def main() -> None:
    cat = load_catalog()
    fetched = json.loads((RAW / "fetched.json").read_text(encoding="utf-8"))
    hdr = read_hdr()
    aggregates = wdi_aggregates()
    geo = json.loads((SITE_DATA / "world.json").read_text(encoding="utf-8"))
    map_ids = {g["id"] for g in geo["objects"]["countries"]["geometries"]}

    (SITE_DATA / "ind").mkdir(parents=True, exist_ok=True)
    entries, names = [], {}
    for ind in cat["indicators"]:
        src = cat["sources"][ind["source"]]
        if ind["source"] == "hdr":
            df, meta = hdr_series(hdr, ind["code"]), None
            when = fetched["hdr"]
        else:
            df, meta = wdi_series(ind["code"], aggregates)
            when = fetched[f"wdi:{ind['code']}"]
        assert not df.duplicated(["iso3", "year"]).any(), ind["id"]
        for r in df.drop_duplicates("iso3").itertuples():
            names.setdefault(r.iso3, r.country)

        years = list(range(int(df["year"].min()), int(df["year"].max()) + 1))
        wide = df.pivot(index="iso3", columns="year", values="value").reindex(columns=years)
        values = {iso: [None if math.isnan(v) else sig(v) for v in row]
                  for iso, row in zip(wide.index, wide.to_numpy())}
        counts = wide.notna().sum()
        default_year = int(max(y for y in years if counts[y] >= 0.5 * counts.max()))
        (SITE_DATA / "ind" / f"{ind['id']}.json").write_text(
            json.dumps({"id": ind["id"], "years": years, "values": values}, separators=(",", ":")),
            encoding="utf-8")

        zip_path = DOWNLOADS / f"{ind['id']}.zip"
        write_zip(zip_path, {f"{ind['id']}.csv": to_csv(df),
                             "README.txt": readme(ind, src, df, when, meta)})

        unmapped = sorted(set(values) - map_ids)
        entries.append({
            "id": ind["id"], "title": ind["title"], "source": ind["source"], "code": ind["code"],
            "unit": ind["unit"], "format": ind["format"], "scale": ind["scale"],
            "domain": colour_domain(df["value"], ind), "keywords": ind["keywords"],
            "description": " ".join(ind["description"].split()),
            "years": [years[0], years[-1]], "default_year": default_year,
            "countries": int(df["iso3"].nunique()),
            "download": f"downloads/{ind['id']}.zip", "download_kb": round(zip_path.stat().st_size / 1e3),
            "unmapped": unmapped,
        })
        print(f"{ind['id']:22} {years[0]}-{years[-1]}  {df['iso3'].nunique():3} countries  "
              f"default {default_year}  not on map: {', '.join(unmapped) or '-'}")

    sources = {k: {f: v[f] for f in ("name", "short", "url", "license", "license_url", "citation")}
               for k, v in cat["sources"].items()}
    (SITE_DATA / "catalog.json").write_text(json.dumps(
        {"sources": sources, "indicators": entries, "names": dict(sorted(names.items()))},
        indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote catalog.json with {len(entries)} indicators")


if __name__ == "__main__":
    main()
