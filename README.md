# Policy Lab

Search a topic, such as human development, child mortality or internet use, and see it
mapped for every country. Move through the years with the slider or the play button, and
download the exact data behind the map as a zip file with its source, license and citation.

Live site: <https://jditommaso1.github.io/policy-lab/>

## How it works

The site is static (plain HTML, CSS and JavaScript with [d3](https://d3js.org/) and
topojson-client, both vendored in `site/vendor/`). A Python pipeline downloads the source
data once, prepares small files for the map, and writes one zip per indicator. GitHub
Pages serves `site/`.

- **Search** matches what you type against each indicator's title, keywords and
  description (`pipeline/catalog.yaml`). There is no AI or server behind the search box.
- **Colours** use one scale per indicator, the same in every year, so a change in colour
  over time is a real change. Indicators spread over several orders of magnitude (income,
  mortality, CO2) use a log scale. Countries without data for the chosen year are hatched;
  hovering shows their most recent earlier value.
- **Map** uses the [Equal Earth](https://en.wikipedia.org/wiki/Equal_Earth_projection)
  projection, which shows every country at its true relative size, so no country's colour
  gets extra visual weight from being stretched. Equal-area maps such as Equal Earth are what
  the UN General Assembly's non-binding "Correct the Map" resolution (4 September 2026)
  encourages. To see small countries, zoom in with the region buttons (Africa, Asia,
  Europe, Middle East, North & Central America, South America), the + / − buttons, double-click, trackpad pinch or Ctrl/⌘ +
  scroll, and drag to move around. Plain scrolling still scrolls the page.
- **Downloads** (`site/downloads/<id>.zip`) contain a tidy CSV (country code, country,
  year, value) exactly as the source published it, plus a README with the definition,
  source, citation, license and the list of changes made.
- **Links** keep the topic and year in the address (`?i=hdi&y=2010`), so any view can be
  shared.

## Layout

```
pipeline/
  catalog.yaml   every indicator: source, code, title, unit, number format, colour scale, keywords
  fetch.py       downloads raw inputs into data/raw/ (not committed)
  build_geo.py   Natural Earth outlines -> site/data/world.json
  build.py       raw data -> site/data/catalog.json, site/data/ind/<id>.json, site/downloads/<id>.zip
  tests/         checks on everything written to site/
site/            the static site served by GitHub Pages (data files are committed)
```

## Build

Needs [uv](https://docs.astral.sh/uv/). From the project folder:

```sh
uv sync
uv run python pipeline/fetch.py          # add --refresh to download everything again
uv run python pipeline/build_geo.py
uv run python pipeline/build.py
uv run pytest
uv run python -m http.server 8001 -d site   # preview at http://localhost:8001
```

Pushing to `main` deploys `site/` through `.github/workflows/pages.yml`
(repository Settings -> Pages -> Source: GitHub Actions).

### Adding an indicator

1. Add an entry to `pipeline/catalog.yaml`. For a World Bank indicator, the code is on
   its page at data.worldbank.org (for example `SH.DYN.MORT`); for UNDP, it is the
   column prefix in the HDR file (for example `le` for `le_1990`, `le_1991`, ...).
2. Run `fetch.py`, `build.py` and `pytest`, check it in the preview, and commit.

## Data sources and attribution

- **UNDP Human Development Report 2026**, composite indices complete time series,
  1990-2025. United Nations Development Programme,
  <https://hdr.undp.org/data-center/documentation-and-downloads>. Licensed under
  [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/).
  Indicators: HDI, inequality-adjusted HDI, life expectancy, expected and mean years of
  schooling, GNI per capita, Gender Inequality Index, maternal mortality ratio, and the
  planetary pressures-adjusted HDI.
- **World Bank World Development Indicators**,
  <https://databank.worldbank.org/source/world-development-indicators>, through the World
  Bank API. Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  Each download's README also credits the organisation the World Bank takes the series from
  (for example the UN Inter-agency Group for Child Mortality Estimation, or EDGAR for CO2).
- **Natural Earth** 1:50m admin-0 countries, <https://www.naturalearthdata.com/>, public
  domain.

Each zip is shared under its source's license. The changes made are: reshaping to one row
per country and year, and dropping regional and income-group aggregates. The map files
round values to 5 significant digits.

### Map choices

Outlines follow Natural Earth with these changes, to match how UNDP and the World Bank count
countries: Crimea is drawn as part of Ukraine; Somaliland is merged into Somalia and
Northern Cyprus into Cyprus; Kosovo uses the World Bank code `XKX`; Antarctica is left out.
Very small countries are drawn as dots so they stay visible. Two places the World Bank
reports on have no outline at this scale (Channel Islands, Gibraltar); their data is in the
downloads but not on the map. Borders shown do not imply any judgement on legal status.

## Credits

Built by Joseph diTommaso and a co-author, with help from Anthropic's Claude (Claude Code)
for the data pipeline, site code and source research. All data choices were reviewed by the
authors.
