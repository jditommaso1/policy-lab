/* Policy Lab map explorer.
   Search a topic -> colour the world map by that indicator -> move through the years ->
   download the data. Everything is static: data/catalog.json lists the indicators,
   data/ind/<id>.json holds the values, downloads/<id>.zip is the dataset download.
   The current topic and year live in the URL (?i=hdi&y=2020) so links can be shared.
   Map views: the world (countries) and India (states and union territories, drawn with the
   Survey of India's official boundaries), listed under `maps` in data/catalog.json. Each
   indicator belongs to one view (`geo`); search and suggestions show the current view's topics.
   With no topic chosen, ?v=india keeps the view in the URL. */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const el = {
    q: $("#q"), clear: $("#clear"), results: $("#results"), tryRow: $("#try"),
    title: $("#title"), subtitle: $("#subtitle"), legend: $("#legend"),
    map: $("#map"), hint: $("#map-hint"),
    timeline: $("#timeline"), play: $("#play"), year: $("#year"), slider: $("#slider"),
    y0: $("#y0"), y1: $("#y1"), coverage: $("#coverage"),
    download: $("#download"), dlSize: $("#dl-size"), copy: $("#copy"), mapMenu: $("#map-menu"),
    about: $("#about"), description: $("#description"), sourceLine: $("#source-line"),
    tableWrap: $("#table-wrap"), table: $("#table tbody"), tableYear: $("#table-year"),
    tooltip: $("#tooltip"), themeToggle: $("#theme-toggle"),
    zoomIn: $("#zoom-in"), zoomOut: $("#zoom-out"), zoomReset: $("#zoom-reset"),
    regions: $("#regions"), zoomHint: $("#zoom-hint"), mapSource: $("#map-source"), views: $("#views"),
  };

  const state = {
    catalog: null, byId: new Map(), features: [], names: {}, geo: "world", geoCache: {}, last: {},
    ind: null, data: null, yearIdx: 0, color: null,
    ranked: null, playTimer: null, hoverId: null, active: -1, matches: [],
  };
  const dataCache = new Map();
  // Data files carry the site version (set by pipeline/stamp.py) so a cached old copy is never
  // mixed with new code.
  const VERSION = document.querySelector('meta[name="version"]')?.content;
  const versioned = (url) => (VERSION ? `${url}?v=${VERSION}` : url);

  // ---------- helpers ----------
  const norm = (s) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9$%]+/g, " ").trim();
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const ordinal = (n) => {
    const s = ["th", "st", "nd", "rd"], v = n % 100;
    return n + (s[(v - 20) % 10] || s[v] || s[0]);
  };

  function fmtValue(ind, v) {
    const num = d3.format(ind.format)(v);
    if (!ind.unit) return { num, unit: "" };
    return ind.unit.startsWith("%") ? { num: num + "%", unit: ind.unit.slice(1).trim() } : { num, unit: ind.unit };
  }
  const mapOf = (geo = state.geo) => state.catalog.maps[geo];
  const inText = (geo = state.geo) => mapOf(geo).in_text || mapOf(geo).label;   // "world", "India"
  const fmtPlain = (ind, v) => { const f = fmtValue(ind, v); return f.unit ? `${f.num} ${f.unit}` : f.num; };
  // Survey indicators label each round by its fieldwork years ("2019–21"); others by the year.
  const yearLabel = (idx) => (state.data.labels ? state.data.labels[idx] : String(state.data.years[idx]));
  const spanLabel = (ind) => (ind.year_labels ? `${ind.year_labels[0]} to ${ind.year_labels[1]}` : `${ind.years[0]}–${ind.years[1]}`);

  // ---------- search ----------
  function score(ind, q, tokens) {
    const title = norm(ind.title), kws = [...ind.keywords, ind.theme].map(norm), desc = norm(ind.description);
    if (kws.includes(q) || norm(ind.id) === q || title === q) return 100;
    if (title.startsWith(q)) return 85;
    if (kws.some((k) => k.startsWith(q))) return 70;
    if (title.includes(q)) return 60;
    if (kws.some((k) => k.includes(q))) return 50;
    const words = (title + " " + kws.join(" ") + " " + desc).split(" ");
    const hits = tokens.filter((t) => words.some((w) => w.startsWith(t))).length;
    if (hits === tokens.length) return 30 + hits;
    if (desc.includes(q)) return 20;
    return 0;
  }

  function search(text, geo = state.geo) {
    const q = norm(text);
    const all = state.catalog.indicators.filter((ind) => ind.geo === geo);
    if (!q) return all;
    const tokens = q.split(" ").filter(Boolean);
    return all.map((ind) => ({ ind, s: score(ind, q, tokens) }))
      .filter((r) => r.s > 0)
      .sort((a, b) => b.s - a.s || a.ind.title.localeCompare(b.ind.title))
      .map((r) => r.ind);
  }

  function highlight(title, text) {
    const q = norm(text);
    if (!q) return esc(title);
    const i = norm(title).indexOf(q);   // norm keeps length for plain-ASCII titles
    if (i < 0 || norm(title).length !== title.length) return esc(title);
    return esc(title.slice(0, i)) + "<mark>" + esc(title.slice(i, i + q.length)) + "</mark>" + esc(title.slice(i + q.length));
  }

  function renderResults() {
    const text = el.q.value;
    state.matches = search(text);
    state.active = state.matches.length ? 0 : -1;
    const src = state.catalog.sources;
    const item = (ind, i) => `
        <li role="option" id="opt-${ind.id}" data-id="${ind.id}" aria-selected="${i === state.active}">
          <span class="r-title">${highlight(ind.title, text)}</span>
          <span class="r-meta">${esc(ind.theme)} · ${esc(src[ind.source].short)} · ${esc(spanLabel(ind))}</span>
          <span class="r-desc">${esc(ind.description)}</span>
        </li>`;
    if (!norm(text) && state.matches.length) {
      // Nothing typed: every topic of this view, grouped by theme (in catalog order).
      const themes = [...new Set(state.matches.map((ind) => ind.theme))];
      state.matches = themes.flatMap((t) => state.matches.filter((ind) => ind.theme === t));
      let i = 0;
      el.results.innerHTML = themes.map((t) => {
        const group = state.matches.filter((ind) => ind.theme === t);
        return `<li class="r-group" role="presentation">${esc(t)} <span>${group.length}</span></li>`
          + group.map((ind) => item(ind, i++)).join("");
      }).join("");
    } else {
      el.results.innerHTML = state.matches.length ? state.matches.map(item).join("") : noMatches(text);
    }
    openResults(true);
  }

  // Nothing in this view: say which other views have matching topics, with a button to switch.
  function noMatches(text) {
    const view = mapOf();
    const elsewhere = Object.keys(state.catalog.maps).filter((g) => g !== state.geo)
      .map((g) => ({ g, n: search(text, g).length })).filter((x) => x.n);
    const buttons = elsewhere.map(({ g, n }) =>
      `<button type="button" data-view="${g}">See ${n} ${esc(inText(g))} topic${n > 1 ? "s" : ""}</button>`).join("");
    const examples = view.examples.split(",").map((w) => `“${esc(w.trim())}”`).join(", ");
    return `<li class="r-empty">No ${esc(inText())} topic matches “${esc(text)}”.`
      + (buttons ? `<br>${buttons}` : ` Try ${examples}.`) + `</li>`;
  }

  function openResults(open) {
    el.results.hidden = !open;
    el.q.setAttribute("aria-expanded", String(open));
    if (!open) el.q.removeAttribute("aria-activedescendant");
    else syncActive();
  }

  function syncActive() {
    el.results.querySelectorAll("li[role=option]").forEach((li, i) => li.setAttribute("aria-selected", String(i === state.active)));
    const cur = state.matches[state.active];
    if (cur) {
      el.q.setAttribute("aria-activedescendant", "opt-" + cur.id);
      document.getElementById("opt-" + cur.id)?.scrollIntoView({ block: "nearest" });
    }
  }

  function setupSearch() {
    el.q.addEventListener("input", () => { el.clear.hidden = !el.q.value; renderResults(); });
    el.q.addEventListener("focus", () => { el.q.select(); renderResults(); });
    el.q.addEventListener("keydown", (e) => {
      const n = state.matches.length;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (el.results.hidden) return renderResults();
        if (!n) return;
        state.active = (state.active + (e.key === "ArrowDown" ? 1 : -1) + n) % n;
        syncActive();
      } else if (e.key === "Enter") {
        e.preventDefault();
        const pick = state.matches[state.active];
        if (pick) choose(pick.id);
      } else if (e.key === "Escape") {
        openResults(false);
      }
    });
    el.results.addEventListener("pointerdown", async (e) => {
      const view = e.target.closest("button[data-view]");
      if (view) {   // switch view, keep the search text and show that view's matches
        e.preventDefault();
        const text = el.q.value;
        await switchView(view.dataset.view);
        el.q.value = text;
        el.clear.hidden = !text;
        el.q.focus();
        renderResults();
        return;
      }
      const li = e.target.closest("li[data-id]");
      if (li) { e.preventDefault(); choose(li.dataset.id); }
    });
    el.results.addEventListener("pointermove", (e) => {
      const li = e.target.closest("li[data-id]");
      if (!li) return;
      const i = state.matches.findIndex((m) => m.id === li.dataset.id);
      if (i !== state.active) { state.active = i; syncActive(); }
    });
    el.q.addEventListener("blur", () => setTimeout(() => openResults(false), 120));
    el.clear.addEventListener("click", () => { el.q.value = ""; el.clear.hidden = true; el.q.focus(); });
    el.tryRow.addEventListener("click", (e) => {
      if (e.target.closest("button[data-browse]")) {   // open the full, grouped topic list
        el.q.value = "";
        el.clear.hidden = true;
        el.q.focus();
        renderResults();
        return;
      }
      const b = e.target.closest("button[data-id]");
      if (b) choose(b.dataset.id);
    });
  }

  function choose(id) {
    const ind = state.byId.get(id);
    if (!ind) return;
    el.q.value = ind.title;
    el.clear.hidden = false;
    openResults(false);
    el.q.blur();
    loadIndicator(id);
  }

  // ---------- map ----------
  const svg = d3.select(el.map).append("svg").attr("role", "img").attr("aria-label", "World map");
  const defs = svg.append("defs");
  // Hatching for "no data": one copy for the legend, one for the map that is rescaled on zoom
  // so its lines keep the same on-screen spacing.
  const makePattern = (id) => {
    const p = defs.append("pattern").attr("id", id).attr("width", 5).attr("height", 5)
      .attr("patternUnits", "userSpaceOnUse").attr("patternTransform", "rotate(45)");
    p.append("rect").attr("width", 5).attr("height", 5).style("fill", "var(--nodata-bg)");
    p.append("line").attr("x1", 0).attr("y1", 0).attr("x2", 0).attr("y2", 5).style("stroke", "var(--nodata-line)").attr("stroke-width", 1.4);
    return p;
  };
  makePattern("nodata");
  const mapPattern = makePattern("nodata-map");
  const gZoom = svg.append("g");
  const gLand = gZoom.append("g");
  const gDots = gZoom.append("g");
  const hl = gZoom.append("path").attr("class", "hl");
  const hlDot = gZoom.append("circle").attr("class", "hl").style("display", "none");
  let projection, path, width = 0, height = 0, zoomK = 1;

  // Zoom: buttons, region presets, drag to pan, double-click, trackpad pinch, Ctrl/Cmd + scroll,
  // and two-finger pinch on touch screens. Plain scrolling and one-finger swipes still scroll
  // the page, so the map never traps the reader.
  const DOT_R = () => (width < 600 ? 2.4 : 3.2);
  const zoom = d3.zoom().scaleExtent([1, 14])
    .filter((event) => {
      if (event.type === "wheel") return event.ctrlKey || event.metaKey;
      if (event.type === "touchstart") return event.touches.length > 1;
      return !event.ctrlKey && !event.button;
    })
    .on("zoom", (event) => {
      const t = event.transform;
      zoomK = t.k;
      gZoom.attr("transform", t);
      mapPattern.attr("patternTransform", `rotate(45) scale(${1 / t.k})`);
      gDots.selectAll("circle").attr("r", DOT_R() / Math.sqrt(t.k));
      hlDot.attr("r", (DOT_R() + 1.3) / Math.sqrt(t.k));
      el.zoomReset.disabled = t.k === 1 && t.x === 0 && t.y === 0;
      el.zoomOut.disabled = t.k <= 1;
      el.zoomIn.disabled = t.k >= 14;
      if (event.sourceEvent) markRegion(null);   // dragged or pinched by hand
    });
  svg.call(zoom).on("dblclick.zoom", null)
    .on("dblclick", (event) => svg.transition().duration(350).call(zoom.scaleBy, 2, d3.pointer(event)))
    .style("touch-action", "pan-y");

  // Regions as [west, south, east, north] in degrees.
  const REGIONS = {
    world: null,
    europe: [-12, 35, 42, 71],
    africa: [-19, -35, 52, 38],
    middle_east: [25, 12, 63, 42],
    asia: [60, -11, 150, 55],
    north_america: [-170, 7, -50, 75],   // Alaska to Greenland's west coast, down to Panama
    south_america: [-82, -56, -34, 13],
  };

  function zoomToRegion(name, animate = true) {
    const box = mapOf().regions ? REGIONS[name] : null;
    let t = d3.zoomIdentity;
    if (box && projection) {
      const [w, s, e, n] = box;
      const edge = [];
      for (let i = 0; i <= 20; i++) {
        const lon = w + ((e - w) * i) / 20, lat = s + ((n - s) * i) / 20;
        edge.push(projection([lon, s]), projection([lon, n]), projection([w, lat]), projection([e, lat]));
      }
      const [x0, x1] = d3.extent(edge, (p) => p[0]), [y0, y1] = d3.extent(edge, (p) => p[1]);
      const k = Math.min(14, 0.96 / Math.max((x1 - x0) / width, (y1 - y0) / height));
      t = d3.zoomIdentity.translate(width / 2, height / 2).scale(k).translate(-(x0 + x1) / 2, -(y0 + y1) / 2);
    }
    (animate ? svg.transition().duration(600) : svg).call(zoom.transform, t);
    markRegion(name);
  }

  function markRegion(name) {
    el.regions.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.region === name)));
  }

  function setupZoomControls() {
    el.zoomIn.addEventListener("click", () => { markRegion(null); svg.transition().duration(300).call(zoom.scaleBy, 1.6); });
    el.zoomOut.addEventListener("click", () => { markRegion(null); svg.transition().duration(300).call(zoom.scaleBy, 1 / 1.6); });
    el.zoomReset.addEventListener("click", () => zoomToRegion("world"));
    el.regions.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-region]");
      if (b) zoomToRegion(b.dataset.region);
    });
    // Plain scrolling over the map scrolls the page; say how to zoom instead.
    let hintTimer;
    const mod = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";
    el.zoomHint.textContent = `Hold ${mod} and scroll to zoom, or use the + button`;
    svg.on("wheel.hint", (event) => {
      if (event.ctrlKey || event.metaKey) return;
      el.zoomHint.hidden = false;
      clearTimeout(hintTimer);
      hintTimer = setTimeout(() => { el.zoomHint.hidden = true; }, 1400);
    });
  }

  function layout(force = false) {
    const w = Math.round(el.map.clientWidth);
    if (!w || (w === width && !force)) return;
    width = w;
    const land = { type: "FeatureCollection", features: state.features };
    const view = mapOf();
    if (view.projection === "conic") {
      // Equal-area conic centred on the country (parallels and meridian from the catalog).
      // A country map is about as tall as it is wide, so cap the height to keep it on screen.
      height = Math.min(Math.round(width * 1.05), Math.max(420, Math.round(window.innerHeight * 0.72)));
      projection = d3.geoConicEqualArea().parallels(view.parallels).rotate([-view.central_meridian, 0])
        .fitExtent([[0, 4], [width, height - 4]], land);
      path = d3.geoPath(projection);
    } else {
      // Equal Earth: an equal-area projection, so every country's colour covers its true share
      // of the map. It is the projection the UN General Assembly's "Correct the Map" resolution
      // (4 September 2026) encourages. Small countries are reached with the zoom controls.
      projection = d3.geoEqualEarth().fitWidth(width, land);
      path = d3.geoPath(projection);
      const [[, y0], [, y1]] = path.bounds(land);
      projection.translate([projection.translate()[0], projection.translate()[1] - y0 + 2]);
      height = Math.ceil(y1 - y0 + 4);
    }
    svg.attr("viewBox", `0 0 ${width} ${height}`);
    zoom.extent([[0, 0], [width, height]]).translateExtent([[0, 0], [width, height]]);
    gLand.selectAll("path").data(state.features, (d) => d.id).join("path")
      .attr("class", "country").classed("disputed", (d) => !!d.properties.disputed).attr("d", path);
    gDots.selectAll("circle").data(state.features.filter((d) => d.properties.dot), (d) => d.id).join("circle")
      .attr("class", "dot")
      .attr("cx", (d) => projection(d.properties.dot)[0]).attr("cy", (d) => projection(d.properties.dot)[1]);
    zoomToRegion("world", false);
    paint(false);
    if (state.hoverId) showHighlight(state.hoverId);
  }

  function valueOf(id, idx = state.yearIdx) {
    const row = state.data?.values[id];
    return row ? row[idx] : null;
  }

  function makeColor(ind) {
    // Blue marks the better end: the ramp runs worse -> better, so it is flipped where lower is
    // better. Topics with no better end get the neutral (purple) ramp, low -> high.
    const name = ind.better === "neutral" ? "--neutral" : "--ramp";
    const ramp = d3.range(7).map((i) => cssVar(`${name}-${i}`));
    if (ind.better === "low") ramp.reverse();
    const interp = d3.piecewise(d3.interpolateLab, ramp);
    const [lo, hi] = ind.domain;
    if (ind.scale !== "log") return d3.scaleSequential(interp).domain([lo, hi]).clamp(true);
    // A log scale has no place for zero or negative values: show them as the lowest colour.
    const log = d3.scaleSequentialLog(interp).domain([lo, hi]).clamp(true);
    const color = (v) => log(v > 0 ? v : lo);
    color.domain = () => log.domain();
    return color;
  }

  function paint(animate = true) {
    const nodes = svg.selectAll(".country, .dot");
    if (!state.data) {
      nodes.classed("empty", true).style("fill", null);
      return;
    }
    const fill = (d) => { const v = d.properties.disputed ? null : valueOf(d.id); return v == null ? "url(#nodata-map)" : state.color(v); };
    nodes.classed("empty", false);
    (animate ? nodes.transition().duration(state.playTimer ? 220 : 320) : nodes).style("fill", fill);
  }

  function showHighlight(id) {
    const f = state.features.find((d) => d.id === id);
    if (!f) return;
    hl.attr("d", path(f)).style("display", null);
    if (f.properties.dot) {
      const [x, y] = projection(f.properties.dot);
      hlDot.attr("cx", x).attr("cy", y).style("display", null);
    } else hlDot.style("display", "none");
  }

  function hideHover() {
    state.hoverId = null;
    hl.style("display", "none");
    hlDot.style("display", "none");
    el.tooltip.hidden = true;
  }

  function tooltipHtml(d) {
    const name = esc(d.properties.name);
    const extra = d.properties.note ? `<span class="tt-note tt-small">${esc(d.properties.note)}</span>` : "";
    if (d.properties.disputed) return `<strong>${name}</strong><span class="tt-note">Not assigned to any state</span>`;
    const ind = state.ind;
    if (!ind || !state.data) return `<strong>${name}</strong>${extra}`;
    const year = yearLabel(state.yearIdx);
    const v = valueOf(d.id);
    if (v == null) {
      let note = `No data for ${year}`;
      const row = state.data.values[d.id];
      if (row) {
        for (let i = state.yearIdx - 1; i >= 0; i--) {
          if (row[i] != null) { note += `<br>Most recent before: ${esc(fmtPlain(ind, row[i]))} (${yearLabel(i)})`; break; }
        }
      }
      return `<strong>${name}</strong><span class="tt-note">${note}</span>${extra}`;
    }
    const f = fmtValue(ind, v);
    const rank = 1 + state.ranked.filter((x) => x > v).length;
    return `<strong>${name}</strong><span class="tt-val">${esc(f.num)}</span> <span class="tt-unit">${esc(f.unit)}</span>`
      + `<span class="tt-note">${ordinal(rank)} highest of ${state.ranked.length} ${mapOf().noun} in ${year}</span>${extra}`;
  }

  function placeTooltip(x, y) {
    const t = el.tooltip, pad = 14;
    const r = t.getBoundingClientRect();
    let left = x + pad, top = y + pad;
    if (left + r.width > window.innerWidth - 8) left = x - r.width - pad;
    if (top + r.height > window.innerHeight - 8) top = y - r.height - pad;
    t.style.left = Math.max(8, left) + "px";
    t.style.top = Math.max(8, top) + "px";
  }

  function setupMapEvents() {
    const onMove = (event, d) => {
      if (state.hoverId !== d.id) {
        state.hoverId = d.id;
        showHighlight(d.id);
        el.tooltip.innerHTML = tooltipHtml(d);
        el.tooltip.hidden = false;
      }
      placeTooltip(event.clientX, event.clientY);
    };
    svg.on("pointermove", (event) => {
      const d = d3.select(event.target).datum();
      if (d && d.id) onMove(event, d); else hideHover();
    });
    svg.on("pointerleave", hideHover);
    window.addEventListener("scroll", hideHover, { passive: true });
  }

  function refreshTooltip() {
    if (!state.hoverId || el.tooltip.hidden) return;
    const f = state.features.find((d) => d.id === state.hoverId);
    if (f) el.tooltip.innerHTML = tooltipHtml(f);
  }

  // ---------- legend ----------
  function legendScale(ind, w) {
    const x = (ind.scale === "log" ? d3.scaleLog() : d3.scaleLinear()).domain(ind.domain).range([0, w]);
    let ticks;
    if (ind.scale === "log") {
      ticks = x.ticks().filter((t) => { const m = t / 10 ** Math.floor(Math.log10(t) + 1e-9); return [1, 2, 5].some((k) => Math.abs(m - k) < 1e-6); });
      while (ticks.length > 6) ticks = ticks.filter((t, i) => i % 2 === 0);
    } else ticks = x.ticks(5);
    const tickFmt = ind.scale === "log" ? d3.format("~s") : x.tickFormat(5);
    return { x, ticks, tickFmt };
  }

  const betterNote = (ind) => ({ high: "higher is better", low: "lower is better" })[ind.better] || "";

  function renderLegend() {
    const ind = state.ind;
    if (!ind) { el.legend.innerHTML = ""; return; }
    const w = Math.max(150, Math.min(300, el.map.clientWidth - 110)), barH = 10, top = 4;
    const { x, ticks, tickFmt } = legendScale(ind, w);
    const id = "lg-" + ind.id;
    const stops = d3.range(0, 1.0001, 0.05).map((t) => {
      const v = x.invert(t * w);
      return `<stop offset="${t}" stop-color="${state.color(v)}"/>`;
    }).join("");
    const unit = ind.unit ? esc(ind.unit) : "Index";
    el.legend.innerHTML = `
      <svg width="${w + 90}" height="44" viewBox="-4 0 ${w + 90} 44">
        <defs><linearGradient id="${id}">${stops}</linearGradient></defs>
        <rect x="0" y="${top}" width="${w}" height="${barH}" rx="2" fill="url(#${id})"/>
        ${ticks.map((t) => `<g class="tick" transform="translate(${x(t).toFixed(1)},0)"><line y1="${top + barH}" y2="${top + barH + 4}"/><text y="${top + barH + 16}" text-anchor="middle">${tickFmt(t)}</text></g>`).join("")}
        <rect x="${w + 18}" y="${top}" width="16" height="${barH}" rx="2" fill="url(#nodata)" stroke="var(--line-strong)" stroke-width=".5"/>
        <text x="${w + 38}" y="${top + barH - 1}">No data</text>
        <text x="0" y="${top + barH + 32}">${unit}${ind.scale === "log" ? " · log scale" : ""}${betterNote(ind) ? " · " + betterNote(ind) : ""}</text>
      </svg>`;
  }

  // ---------- indicator + year ----------
  async function fetchData(id) {
    if (!dataCache.has(id)) {
      dataCache.set(id, fetch(versioned(`data/ind/${id}.json`)).then((r) => {
        if (!r.ok) throw new Error(`${r.status} loading ${id}`);
        return r.json();
      }));
    }
    return dataCache.get(id);
  }

  async function loadIndicator(id, year) {
    const ind = state.byId.get(id);
    if (!ind) return;
    stop();
    el.map.classList.add("loading");
    let data;
    try {
      [data] = await Promise.all([fetchData(id), setGeo(ind.geo)]);
    } catch (err) {
      dataCache.delete(id);
      el.subtitle.textContent = "Sorry, the data for this topic could not be loaded. Please try again.";
      el.map.classList.remove("loading");
      return;
    } finally {
      el.map.classList.remove("loading");
    }
    state.ind = ind;
    state.data = data;
    el.q.value = ind.title;
    el.clear.hidden = false;
    state.color = makeColor(ind);
    const want = year && data.years.includes(year) ? year : ind.default_year;
    state.yearIdx = data.years.indexOf(want);

    const src = state.catalog.sources[ind.source];
    el.title.textContent = ind.title;
    el.subtitle.innerHTML = `${ind.unit ? esc(ind.unit) + " · " : ""}<a href="${esc(src.url)}">${esc(src.short)}</a> · ${esc(spanLabel(ind))} · ${ind.places} ${esc(mapOf(ind.geo).noun)}`;
    el.description.textContent = ind.description;
    el.sourceLine.innerHTML = `Source: <a href="${esc(src.url)}">${esc(src.name)}</a>`
      + (ind.source === "wdi" ? ` (indicator <a href="https://data.worldbank.org/indicator/${esc(ind.code)}">${esc(ind.code)}</a>)` : "")
      + ` · License: <a href="${esc(src.license_url)}">${esc(src.license)}</a>`
      + `. Colours use the same scale in every year, so changes over time are real changes.`;
    el.about.hidden = false;
    el.hint.hidden = true;
    el.download.href = ind.download;
    el.download.setAttribute("download", `${ind.id}.zip`);
    el.dlSize.textContent = `(.zip, ${ind.download_kb} kB)`;
    el.download.hidden = false;
    el.copy.hidden = false;
    el.mapMenu.hidden = false;
    el.tableWrap.hidden = false;
    el.timeline.setAttribute("aria-disabled", "false");
    el.play.disabled = false;
    el.slider.disabled = false;
    el.slider.min = 0;
    el.slider.max = data.years.length - 1;
    el.y0.textContent = yearLabel(0);
    el.y1.textContent = yearLabel(data.years.length - 1);
    document.title = `${ind.title}${ind.geo === "world" ? "" : " · " + mapOf(ind.geo).label} · Policy Lab`;
    renderLegend();
    setYearIdx(state.yearIdx, false);
  }

  function setYearIdx(idx, animate = true) {
    const years = state.data.years;
    state.yearIdx = Math.max(0, Math.min(years.length - 1, idx));
    const year = years[state.yearIdx], label = yearLabel(state.yearIdx), noun = mapOf().noun;
    state.ranked = Object.values(state.data.values).map((r) => r[state.yearIdx]).filter((v) => v != null).sort((a, b) => b - a);
    el.slider.value = state.yearIdx;
    el.slider.setAttribute("aria-valuetext", label);
    el.year.textContent = label;
    el.coverage.textContent = `${state.ranked.length} of ${state.ind.places} ${noun} have data for ${label}.`
      + (state.ranked.length < 0.5 * state.ind.places ? ` Surveys are not run every year, so many ${noun} are blank.` : "");
    svg.attr("aria-label", `${state.geo === "world" ? "World map" : "Map of " + mapOf().label}: ${state.ind.title}, ${label}`);
    paint(animate);
    refreshTooltip();
    if (el.tableWrap.open) renderTable();
    el.tableYear.textContent = label;
    const url = new URL(location.href);
    state.last[state.geo] = { id: state.ind.id, year };   // the view switch comes back here
    url.searchParams.delete("v");
    url.searchParams.set("i", state.ind.id);
    url.searchParams.set("y", year);
    history.replaceState(null, "", url);
  }

  function renderTable() {
    const ind = state.ind, idx = state.yearIdx;
    const nameOf = (id) => state.names[id] || (state.geo === "world" && state.catalog.names[id]) || id;
    const rows = Object.keys(state.data.values).map((id) => ({ id, name: nameOf(id), v: valueOf(id, idx) }))
      .sort((a, b) => (a.v == null) - (b.v == null) || (b.v ?? 0) - (a.v ?? 0) || a.name.localeCompare(b.name));
    let rank = 0, prev = null, seen = 0;
    el.table.innerHTML = rows.map((r) => {
      if (r.v == null) return `<tr><td class="num"></td><td>${esc(r.name)}</td><td class="num nodata">no data</td></tr>`;
      seen++;
      if (r.v !== prev) { rank = seen; prev = r.v; }
      return `<tr><td class="num">${rank}</td><td>${esc(r.name)}</td><td class="num">${esc(fmtValue(ind, r.v).num)}</td></tr>`;
    }).join("");
  }

  // ---------- switching maps ----------
  async function loadGeo(geo) {
    if (!state.geoCache[geo]) {
      state.geoCache[geo] = fetch(versioned(mapOf(geo).file)).then((r) => r.json()).then((topo) => {
        const features = topojson.feature(topo, topo.objects[mapOf(geo).object]).features;
        features.forEach(rewind);
        return features;
      });
    }
    return state.geoCache[geo];
  }

  async function setGeo(geo) {
    const features = await loadGeo(geo);
    if (state.geo === geo && state.features === features) return;
    state.geo = geo;
    state.features = features;
    state.names = {};
    features.forEach((f) => { if (!f.properties.disputed) state.names[f.id] = f.properties.name; });
    hideHover();
    state.data = null;          // until the new indicator arrives: no stale colours
    const view = mapOf(geo);
    el.views.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === geo)));
    el.regions.hidden = !view.regions;
    el.mapSource.textContent = view.map_note;
    el.mapSource.hidden = !view.map_note;
    el.q.placeholder = `Search ${inText(geo)} topics: ${view.examples}…`;
    el.tryRow.innerHTML = "Try " + view.suggestions.map((id) =>
      `<button type="button" data-id="${id}">${esc(state.byId.get(id).title)}</button>`).join(" ")
      + ` <button type="button" class="browse" data-browse>Browse all ${view.topics} topics</button>`;
    layout(true);
    markRegion("world");
  }

  // The view switch: go to the topic and year last shown in that view, or to its empty map.
  async function switchView(geo) {
    if (geo === state.geo) return;
    if (state.last[geo]) await loadIndicator(state.last[geo].id, state.last[geo].year);
    else { await setGeo(geo); clearIndicator(); }
  }

  function setupViews() {
    el.views.innerHTML = Object.entries(state.catalog.maps).map(([geo, m]) =>
      `<button type="button" data-view="${geo}" aria-pressed="false">${esc(m.label)}</button>`).join("");
    el.views.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-view]");
      if (b) switchView(b.dataset.view);
    });
  }

  function clearIndicator() {
    stop();
    state.ind = null;
    state.data = null;
    paint(false);
    el.title.textContent = "Pick a topic to colour the map";
    el.subtitle.textContent = mapOf().intro;
    el.legend.innerHTML = "";
    el.hint.hidden = false;
    [el.about, el.download, el.copy, el.mapMenu, el.tableWrap].forEach((n) => { n.hidden = true; });
    el.timeline.setAttribute("aria-disabled", "true");
    el.play.disabled = el.slider.disabled = true;
    el.year.textContent = "----";
    el.y0.textContent = el.y1.textContent = el.coverage.textContent = "";
    el.q.value = "";
    el.clear.hidden = true;
    document.title = state.geo === "world" ? "Policy Lab" : `${mapOf().label} · Policy Lab`;
    svg.attr("aria-label", state.geo === "world" ? "World map" : "Map of " + mapOf().label);
    const url = new URL(location.href);
    url.searchParams.delete("i");
    url.searchParams.delete("y");
    if (state.geo === "world") url.searchParams.delete("v"); else url.searchParams.set("v", state.geo);
    history.replaceState(null, "", url);
  }

  // ---------- map download ----------
  // Rebuilds the current view (topic, year, map, zoom) as a standalone SVG with title, legend
  // and credits, in the current theme's colours. PNG is the same SVG drawn on a canvas at 2x.
  const EXPORT_W = 1200;

  function mapSvgMarkup() {
    const ind = state.ind, view = mapOf(), src = state.catalog.sources[ind.source];
    const c = (name) => cssVar(name);
    const pad = 40, mapW = EXPORT_W - 2 * pad, f = mapW / width, mapH = Math.round(height * f);
    // The on-screen outlines, moved by the current zoom and scaled up to the export width.
    const t = d3.zoomTransform(svg.node()), k = t.k * f;
    const toExport = ([px, py]) => [(px * t.k + t.x) * f, (py * t.k + t.y) * f];
    const fill = (d) => { const v = d.properties.disputed ? null : valueOf(d.id); return v == null ? "url(#x-nodata-map)" : state.color(v); };
    const label = yearLabel(state.yearIdx);
    const xmlEsc = (s) => esc(s);

    // header
    const titleY = 62, subY = 92;
    const sub = [ind.unit || "Index", betterNote(ind), `${src.short}`, label, state.geo === "world" ? "" : `${state.ind.places} ${view.noun}`]
      .filter(Boolean).join("  ·  ");
    // legend
    const legW = 340, legX = pad, legY = 118, barH = 12;
    const { x, ticks, tickFmt } = legendScale(ind, legW);
    const stops = d3.range(0, 1.0001, 0.05).map((s) => `<stop offset="${s.toFixed(2)}" stop-color="${state.color(x.invert(s * legW))}"/>`).join("");
    const legend = `<g transform="translate(${legX},${legY})">
      <rect width="${legW}" height="${barH}" rx="2" fill="url(#x-grad)"/>
      ${ticks.map((v) => `<g transform="translate(${x(v).toFixed(1)},0)"><line y1="${barH}" y2="${barH + 5}" stroke="${c("--ink-3")}"/><text y="${barH + 21}" text-anchor="middle">${xmlEsc(tickFmt(v))}</text></g>`).join("")}
      <rect x="${legW + 24}" width="20" height="${barH}" rx="2" fill="url(#x-nodata)" stroke="${c("--line-strong")}" stroke-width=".6"/>
      <text x="${legW + 50}" y="${barH - 1}">No data</text>
    </g>`;
    // map
    const mapY = legY + 50;
    const shapes = state.features.map((d) => `<path d="${path(d)}" fill="${fill(d)}"${d.properties.disputed ? ` stroke-dasharray="${(2 / k).toFixed(3)} ${(2 / k).toFixed(3)}"` : ""}/>`).join("");
    const dotR = 4;
    const dots = state.features.filter((d) => d.properties.dot).map((d) => {
      const [cx, cy] = toExport(projection(d.properties.dot));
      return `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${dotR}" fill="${fill(d).replace("x-nodata-map", "x-nodata")}"/>`;   // dots are not scaled
    }).join("");
    // footer
    const footY = mapY + mapH + 34;
    const link = location.href;
    const wrapText = (text, max) => {   // rough wrap by characters, for the credit lines
      const words = text.split(" "), lines = [""];
      words.forEach((w) => { if ((lines[lines.length - 1] + " " + w).length > max) lines.push(w); else lines[lines.length - 1] += (lines[lines.length - 1] ? " " : "") + w; });
      return lines;
    };
    const credits = [...wrapText(`Data: ${src.name} (${src.license}).`, 150), ...wrapText(view.credit || "", 150)];
    const H = footY + credits.length * 20 + 34;
    const footer = credits.map((line, i) => `<text x="${pad}" y="${footY + i * 20}">${xmlEsc(line)}</text>`).join("")
      + `<text x="${pad}" y="${footY + credits.length * 20 + 6}" fill="${c("--ink-2")}">Policy Lab · ${xmlEsc(link)}</text>`;

    return `<svg xmlns="http://www.w3.org/2000/svg" width="${EXPORT_W}" height="${H}" viewBox="0 0 ${EXPORT_W} ${H}">
  <title>${xmlEsc(ind.title)}, ${xmlEsc(label)} (Policy Lab)</title>
  <defs>
    <linearGradient id="x-grad">${stops}</linearGradient>
    <pattern id="x-nodata" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="6" height="6" fill="${c("--nodata-bg")}"/><line x1="0" y1="0" x2="0" y2="6" stroke="${c("--nodata-line")}" stroke-width="1.6"/>
    </pattern>
    <pattern id="x-nodata-map" href="#x-nodata" patternTransform="rotate(45) scale(${(1 / k).toFixed(5)})"/>
    <clipPath id="x-clip"><rect width="${mapW}" height="${mapH}"/></clipPath>
  </defs>
  <rect width="100%" height="100%" fill="${c("--surface")}"/>
  <g font-family="${xmlEsc(c("--sans"))}" fill="${c("--ink-3")}" font-size="14">
    <text x="${pad}" y="${titleY}" font-family="${xmlEsc(c("--serif"))}" font-size="34" font-weight="600" fill="${c("--ink")}">${xmlEsc(ind.title)}${state.geo === "world" ? "" : ", " + xmlEsc(view.label)}, ${xmlEsc(label)}</text>
    <text x="${pad}" y="${subY}" font-size="17">${xmlEsc(sub)}</text>
    ${legend}
    <g transform="translate(${pad},${mapY})" clip-path="url(#x-clip)">
      <g transform="scale(${f}) translate(${t.x},${t.y}) scale(${t.k})" stroke="${c("--border")}" stroke-width="${(0.6 / k).toFixed(4)}" stroke-linejoin="round">${shapes}</g>
      <g stroke="${c("--border")}" stroke-width="1">${dots}</g>
    </g>
    <g font-size="13">${footer}</g>
  </g>
</svg>`;
  }

  function saveBlob(blob, name) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }

  async function downloadMap(format) {
    if (!state.ind) return;
    const markup = mapSvgMarkup();
    const name = `policy-lab_${state.ind.id}_${state.data.years[state.yearIdx]}`;
    const svgBlob = new Blob([markup], { type: "image/svg+xml;charset=utf-8" });
    if (format === "svg") return saveBlob(svgBlob, name + ".svg");
    const img = new Image();
    const url = URL.createObjectURL(svgBlob);
    await new Promise((ok, fail) => { img.onload = ok; img.onerror = fail; img.src = url; });
    const scale = 2, canvas = document.createElement("canvas");
    canvas.width = img.width * scale;
    canvas.height = img.height * scale;
    const ctx = canvas.getContext("2d");
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0);
    URL.revokeObjectURL(url);
    canvas.toBlob((blob) => saveBlob(blob, name + ".png"), "image/png");
  }

  function setupMapMenu() {
    el.mapMenu.addEventListener("click", async (e) => {
      const b = e.target.closest("button[data-format]");
      if (!b) return;
      el.mapMenu.open = false;
      try { await downloadMap(b.dataset.format); }
      catch (err) { console.error(err); }
    });
    document.addEventListener("pointerdown", (e) => { if (!el.mapMenu.contains(e.target)) el.mapMenu.open = false; });
    el.mapMenu.addEventListener("keydown", (e) => { if (e.key === "Escape") { el.mapMenu.open = false; el.mapMenu.querySelector("summary").focus(); } });
  }

  // ---------- playback ----------
  // ---------- backdrop ----------
  // The animated backdrop (dark theme) costs frame time, enough to make zooming noticeably less
  // smooth, so it pauses while the map is in use: pointer or keyboard focus on the map card, or
  // the years playing. Event-driven only; nothing runs per frame.
  const backdropUse = { hover: false, focus: false };
  function pauseBackdrop() {
    document.querySelector(".backdrop")?.classList.toggle("paused",
      backdropUse.hover || backdropUse.focus || !!state.playTimer);
  }
  function setupBackdrop() {
    const card = document.querySelector(".card");
    if (!card) return;
    card.addEventListener("pointerenter", () => { backdropUse.hover = true; pauseBackdrop(); });
    card.addEventListener("pointerleave", () => { backdropUse.hover = false; pauseBackdrop(); });
    card.addEventListener("focusin", () => { backdropUse.focus = true; pauseBackdrop(); });
    card.addEventListener("focusout", (e) => {
      if (!card.contains(e.relatedTarget)) { backdropUse.focus = false; pauseBackdrop(); }
    });
  }

  function stop() {
    if (state.playTimer) clearInterval(state.playTimer);
    state.playTimer = null;
    pauseBackdrop();
    el.play.classList.remove("playing");
    el.play.setAttribute("aria-label", "Play through the years");
  }

  function play() {
    if (!state.data) return;
    if (state.yearIdx >= state.data.years.length - 1) setYearIdx(0);
    el.play.classList.add("playing");
    el.play.setAttribute("aria-label", "Pause");
    state.playTimer = setInterval(() => {
      if (state.yearIdx >= state.data.years.length - 1) return stop();
      setYearIdx(state.yearIdx + 1);
    }, 550);
    pauseBackdrop();
  }

  // ---------- theme ----------
  function setupTheme() {
    el.themeToggle.addEventListener("click", () => {
      const dark = matchMedia("(prefers-color-scheme: dark)").matches;
      const now = document.documentElement.dataset.theme || (dark ? "dark" : "light");
      const next = now === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      try { localStorage.setItem("theme", next); } catch (e) { /* private mode */ }
      recolor();
    });
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", recolor);
  }

  function recolor() {
    if (!state.ind) return;
    state.color = makeColor(state.ind);
    renderLegend();
    paint(false);
  }

  // d3-geo draws on the sphere, where a ring running the "wrong" way encloses the rest of the
  // globe. Simplification can flip a few rings, so turn any polygon covering more than half
  // the sphere back around.
  function rewind(f) {
    const g = f.geometry;
    if (!g) return;
    const polys = g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : [];
    polys.forEach((rings) => {
      if (d3.geoArea({ type: "Polygon", coordinates: rings }) > 2 * Math.PI) rings.forEach((r) => r.reverse());
    });
  }

  // ---------- start ----------
  async function init() {
    const params = new URLSearchParams(location.search);
    const id = params.get("i");
    const catalog = await fetch(versioned("data/catalog.json")).then((r) => r.json());
    state.catalog = catalog;
    catalog.indicators.forEach((ind) => state.byId.set(ind.id, ind));
    const start = id && state.byId.has(id) ? state.byId.get(id) : null;
    const v = params.get("v");
    setupViews();
    await setGeo(start ? start.geo : v in catalog.maps ? v : "world");

    setupSearch();
    setupMapEvents();
    setupZoomControls();
    setupTheme();
    setupMapMenu();
    setupBackdrop();
    new ResizeObserver(() => { layout(); if (state.ind) renderLegend(); }).observe(el.map);

    el.slider.addEventListener("input", () => { stop(); setYearIdx(+el.slider.value, false); });
    el.play.addEventListener("click", () => (state.playTimer ? stop() : play()));
    el.tableWrap.addEventListener("toggle", () => { if (el.tableWrap.open) renderTable(); });
    el.copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(location.href); el.copy.textContent = "Link copied"; }
      catch (e) { el.copy.textContent = "Copy failed"; }
      setTimeout(() => { el.copy.textContent = "Copy link"; }, 1600);
    });

    if (start) loadIndicator(start.id, +params.get("y") || null);
    else clearIndicator();
  }

  init().catch((err) => {
    console.error(err);
    el.subtitle.textContent = "The map could not be loaded. Please refresh the page.";
  });
})();
