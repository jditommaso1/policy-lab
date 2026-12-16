# Policy Lab

Search a topic, such as human development, child mortality or internet use, and see it
mapped for every country, or for India's states and union territories. Move through the years with the slider or the play button, and
download the exact data behind the map as a zip file with its source, license and citation.

Live site: <https://jditommaso1.github.io/policy-lab/>

## How it works

The site is static (plain HTML, CSS and JavaScript with [d3](https://d3js.org/) and
topojson-client, both vendored in `site/vendor/`). A Python pipeline downloads the source
data once, prepares small files for the map, and writes one zip per indicator. GitHub
Pages serves `site/`.

- **Search** matches what you type against each indicator's title, keywords, theme and
  description (`pipeline/catalog.yaml`). There is no AI or server behind the search box.
  With nothing typed, "Browse all topics" lists every topic of the view, grouped by theme.
- **Colours** use one scale per indicator, the same in every year, so a change in colour
  over time is a real change. Indicators spread over several orders of magnitude (income,
  mortality, CO2) use a log scale. Countries without data for the chosen year are hatched;
  hovering shows their most recent earlier value.
- **Bright cyan means better.** The map scale runs from red (worse) through magenta, violet, blue
  and cyan to a bright ice-cyan (better), getting steadily lighter. Each indicator says which end is
  better (`better: high` or `low` in the catalog), and that end is drawn bright, so low child
  mortality and a high HDI are both ice-cyan. The legend says "higher is better" or "lower is
  better". Indicators where neither end is better (`better: neutral`: population, GDP,
  trade...) use a cool grey scale.
- **Look**: one dark theme, "Cyan HUD", a cyan recolouring of the author's HUD theme for the
  Claude desktop app: teal-black frosted panels, cool off-white text and cyan accents
  (`site/style.css`). Behind everything is its animated backdrop, a hexagon grid with cyan traces. `pipeline/build_backdrop.py` writes it
  into `index.html` as one inline SVG; CSS in `style.css` animates it, with no script running
  per frame. It never catches clicks, pauses while the map is in use (animating it made
  zooming noticeably less smooth), and stays still for readers who ask for reduced motion.
  Content sits on frosted panels over it.
- **Map** uses the [Equal Earth](https://en.wikipedia.org/wiki/Equal_Earth_projection)
  projection, which shows every country at its true relative size, so no country's colour
  gets extra visual weight from being stretched. Equal-area maps such as Equal Earth are what
  the UN General Assembly's non-binding "Correct the Map" resolution (4 September 2026)
  encourages. To see small countries, zoom in with the region buttons (Africa, Asia,
  Europe, Middle East, North & Central America, South America), the + / − buttons, double-click, trackpad pinch or Ctrl/⌘ +
  scroll, and drag to move around. Plain scrolling still scrolls the page.
- **Map views**: the World / India switch above the search box changes both the map and
  the topics. The India view shows India's 28 states and 8 union territories, drawn with the
  Survey of India's boundaries (India's official depiction), coloured by data from the
  National Family Health Survey. Search and suggestions only show the current view's topics;
  if a search has no match there, it offers the matching topics in the other view. Each view
  remembers its last topic and year.
- **Downloads** (`site/downloads/<id>.zip`) contain a tidy CSV (country or state code,
  name, year, value) exactly as the source published it, plus a README with the definition,
  source, citation, license and the list of changes made.
- **Map images**: "Download map" saves exactly what is on screen (topic, year, view and
  zoom, in the site's colours) as a PNG image (2400 px wide, for slides) or an
  SVG vector file (for print and editing). Each image carries its title, legend, data source
  and license, boundary credit, and a link back to the same view. They are drawn in the
  browser, so nothing is stored on a server.
- **Links** keep the topic and year in the address (`?i=hdi&y=2010`), so any view can be
  shared.

## Layout

```
pipeline/
  catalog.yaml   hand-written indicators: source, code, title, theme, unit, format, colour scale, keywords
  catalog_bulk.yaml   World Bank indicators, one `CODE: Title` line each, grouped by theme
  fetch.py       downloads raw inputs into data/raw/ (not committed)
  build_geo.py   Natural Earth outlines -> site/data/world.json
  build_india_geo.py   Survey of India state/UT outlines -> site/data/india.json
  build_backdrop.py    the animated hexagon backdrop -> inline SVG in site/index.html
  india_states.csv     the 36 states/UTs: LGD code, name, NFHS code, history notes for tooltips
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
uv run python pipeline/build_india_geo.py
uv run python pipeline/build.py          # also stamps index.html with a site version
uv run pytest
uv run python -m http.server 8001 -d site   # preview at http://localhost:8001
```

After editing `site/app.js` or `site/style.css` by hand, run `uv run python pipeline/stamp.py`
so returning visitors get the new files instead of a cached mix (the tests check this).

Pushing to `main` deploys `site/` through `.github/workflows/pages.yml`
(repository Settings -> Pages -> Source: GitHub Actions).

### Adding an indicator

1. For most World Bank indicators, add one line, `CODE: Title`, under a theme in
   `pipeline/catalog_bulk.yaml`. `build.py` takes the unit, definition, original source
   and license from the World Bank's metadata, and picks the colour scale and number
   format from the data. It refuses any series that is not licensed CC BY 4.0. Otherwise,
   add a full entry to `pipeline/catalog.yaml`. For a World Bank indicator, the code is on
   its page at data.worldbank.org (for example `SH.DYN.MORT`); for UNDP, it is the
   column prefix in the HDR file (for example `le` for `le_1990`, `le_1991`, ...). For an
   India indicator from NFHS, set `geo: india`, `source: nfhs` and the indicator's number in
   the NFHS-5 state fact sheet (for example `81` for child stunting).
2. Run `fetch.py`, `build.py` and `pytest`, check it in the preview, and commit.

### Adding a country view

1. Write its state or province outlines to `site/data/<country>.json` as TopoJSON, with
   one shape per region and its `name` as a property (see `build_india_geo.py`).
2. Add a view under `maps:` in `pipeline/catalog.yaml` (label, file, projection,
   suggestions), and the place codes it uses to `PLACES` in `build.py`.
3. Add its indicators with `geo: <view key>`. The site needs no code changes: the switch,
   search and suggestions come from the catalog.

## Data sources and attribution

- **UNDP Human Development Report 2026**, composite indices complete time series,
  1990-2025. United Nations Development Programme,
  <https://hdr.undp.org/data-center/documentation-and-downloads>. Licensed under
  [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/).
  Indicators: HDI, inequality-adjusted HDI, life expectancy, expected and mean years of
  schooling, GNI per capita, Gender Inequality Index, maternal mortality ratio, the
  planetary pressures-adjusted HDI, Gender Development Index, inequality in income and
  across all three dimensions, and material footprint.
- **World Bank World Development Indicators**,
  <https://databank.worldbank.org/source/world-development-indicators>, through the World
  Bank API. Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  Each download's README also credits the organisation the World Bank takes the series from
  (for example the UN Inter-agency Group for Child Mortality Estimation, or EDGAR for CO2).
  About 150 series, from population and health to trade, aid, conflict and technology.
- **World Bank Worldwide Governance Indicators** (2025 revision),
  <https://www.worldbank.org/en/publication/worldwide-governance-indicators>, through the
  World Bank API. Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  Indicators: voice and accountability, political stability, government effectiveness,
  regulatory quality, rule of law and control of corruption.
- **Left out on purpose:** SIPRI's military spending and arms-trade series, although the
  World Bank republishes them. SIPRI's terms allow reproducing under 10% of a data set
  without permission, so a full download would need their written permission.
- **National Family Health Survey** (NFHS-5, 2019-21, with NFHS-4, 2015-16), International
  Institute for Population Sciences (IIPS) and the Ministry of Health and Family Welfare,
  <https://rchiips.org/nfhs/>. State fact-sheet values as compiled in machine-readable form
  by Pratap Vardhan and Bhanu K, <https://github.com/pratapvardhan/NFHS-5>, licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The compilers note it was only
  lightly checked, so the tests compare several all-India values with the official fact
  sheet. Indicators: child stunting, wasting and underweight, anaemia in children and women,
  full vaccination, institutional births, under-5 mortality, fertility, child marriage,
  sanitation, clean cooking fuel, women's bank accounts and spousal violence.
- **Natural Earth** 1:50m admin-0 countries, <https://www.naturalearthdata.com/>, public
  domain.
- **Survey of India** state and union territory boundaries, through
  [Bharatlas](https://bharatlas.com/view/soi_states) ("States from SOI", CC0-1.0 /
  CC BY 4.0).

Each zip is shared under its source's license. The changes made are: reshaping to one row
per country and year, and dropping regional and income-group aggregates. The map files
round values to 5 significant digits.

### Map choices

Outlines follow Natural Earth with these changes, to match how UNDP and the World Bank count
countries: Crimea is drawn as part of Ukraine; Somaliland is merged into Somalia and
Northern Cyprus into Cyprus; Kosovo uses the World Bank code `XKX`; Antarctica is left out.
Very small countries are drawn as dots so they stay visible. Two places the World Bank
reports on have no outline at this scale (Channel Islands, Gibraltar); their data is in the
downloads but not on the map.

The India map uses the Survey of India's boundaries instead, as Indian law requires for maps
of India. They show all of Jammu and Kashmir and Ladakh (including Gilgit-Baltistan and Aksai
Chin) and all of Arunachal Pradesh inside India, so they differ from the world map, which
follows Natural Earth. States are keyed by their Local Government Directory (LGD) code. Four
small areas whose state is disputed between neighbouring states are drawn hatched. NFHS
survey rounds are shown as their fieldwork years (2015-16, 2019-21). Ladakh, Jammu and
Kashmir, and Dadra and Nagar Haveli and Daman and Diu were reorganised in 2019-20; their
NFHS-4 values are the comparison figures given in the NFHS-5 fact sheets.

Global Data Lab's Subnational HDI is not included: its terms allow non-commercial research
use only and do not allow sharing the data with others, which the zip downloads would do.
The Reserve Bank of India's state statistics are not included yet: its website blocked the
automated download of the handbook tables.

Borders shown do not imply any judgement on legal status.

## Credits

Built by Joseph diTommaso and a co-author, with help from Anthropic's Claude (Claude Code)
for the data pipeline, site code and source research. All data choices were reviewed by the
authors.
