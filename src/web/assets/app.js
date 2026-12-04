"use strict";
/* Dashboard logic: routing between the sections, the data overview (folders,
   variable panel, chart) and the VAR built step by step. Data come from data/site.js
   and, per variable, data/series/<id>.js. Labels enter the page as text, never as HTML. */

const SITE = window.SITE;
const SECTIONS = ["hypothesis", "data", "var", "trust", "choice", "newmodel", "inputs", "multi", "volchoice", "vol",
  "results", "questions"];
// the parts with pages in the top bar: the three models and the variability of the spreads (results: the first VARX,
// hidden until shown). Part 1 is the hypothesis and the data overview, part 6 the next steps
const PARTS = { var: ["var", "trust", "results"], tf: ["choice", "newmodel"], mtf: ["inputs", "multi"],
  vol: ["volchoice", "vol"] };
// pages that are not shown, and where their links lead now: the stationarity tests are part of step 0; the findings
// across steps are set aside with steps 1 to 3 (their section stays in index.html); the new model, applied became The
// new model, estimated step by step
const MOVED = { pipeline: ["var", ""], tests: ["var", "stationarity-h"], findings: ["trust", ""], applied: ["newmodel", ""] };
const ROLES = [["Endogenous", "endogenous"], ["Exogenous", "exogenous"], ["Input", "inputs"]];
const RANGES = [["All", null], ["Year", 365], ["Quarter", 91], ["Month", 30], ["Week", 7]];  // the time window of the Data overview chart
const HOUR_MS = 3600000;
const state = { section: null, variable: null, zones: new Set(), rangeDays: null };
const timeCache = {};

/* ---------- helpers ---------- */
const $ = (selector, root = document) => root.querySelector(selector);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children) if (child != null) node.append(child);
  return node;
}

// the build time as a version on the files the page loads itself, so that no older cached copy is used
const VERSION = encodeURIComponent(SITE.generated || "");
const versioned = path => (path ? `${path}?v=${VERSION}` : "");

function token(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function fmt(x) {
  if (x == null) return "–";
  const a = Math.abs(x);
  return x.toLocaleString("en-GB", { maximumFractionDigits: a >= 100 ? 0 : a >= 1 ? 2 : 3 });
}

function stamp(ms) {  // "2025-01-01 00:00", read by the chart as a plain (UTC) time
  return new Date(ms).toISOString().slice(0, 16).replace("T", " ");
}

function zoneColor(zone) {
  return token(`--series-${SITE.zones.indexOf(zone) + 1}`);
}

function label(id) {  // the display name of a column
  const v = SITE.variables.find(x => x.id === id);
  return v ? v.label : id;
}

function axisStyle(title = "") {
  return { gridcolor: token("--grid"), linecolor: token("--axis"), zerolinecolor: token("--axis"),
    tickfont: { color: token("--text-muted"), size: 11 },
    title: { text: title, font: { size: 12, color: token("--text-muted") } } };
}

function baseLayout() {
  return {
    paper_bgcolor: token("--surface-1"), plot_bgcolor: token("--surface-1"),
    font: { family: token("--font"), size: 12, color: token("--text-secondary") },
    margin: { l: 64, r: 16, t: 10, b: 48 }, showlegend: false,
    hoverlabel: { bgcolor: token("--surface-1"), bordercolor: token("--axis"), font: { color: token("--text-primary"), size: 12 } },
  };
}

const PLOT_CONFIG = { responsive: true, displaylogo: false,
  modeBarButtonsToRemove: ["select2d", "lasso2d", "autoScale2d", "toggleSpikelines"] };

function legend(box, items) {  // [[label, color, kind]] kind: line | dot | star | bar | dashed
  box.replaceChildren(...items.map(([text, color, kind = "line"]) => el("span", { class: "legend-item" },
    el("span", { class: `key key-${kind}`, style: `--c:${color}` }), text)));
}

function table(headers, rows) {  // headers and rows: strings or nodes
  const cell = (tag, c) => el(tag, {}, typeof c === "string" ? document.createTextNode(c) : c);
  return el("table", { class: "stats" },
    el("thead", {}, el("tr", {}, ...headers.map(h => cell("th", h)))),
    el("tbody", {}, ...rows.map(r => el("tr", {}, ...r.map(c => cell("td", c))))));
}

function listText(items, word = "and") {  // ["a", "b", "c"] -> "a, b and c"
  return items.join(", ").replace(/, ([^,]*)$/, ` ${word} $1`);
}

/* ---------- theme: light or dark follows the computer's setting; the charts are redrawn when it changes ---------- */
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
  if (state.section === "hypothesis") renderHypothesis();
  if (state.section === "data") renderChart();
  if (state.section === "var") renderVar();
  if (state.section === "trust") renderTrust();
  if (state.section === "choice") renderChoice();
  if (state.section === "newmodel") renderNewModel();
  if (state.section === "inputs") renderInputs();
  if (state.section === "multi") renderMulti();
  if (state.section === "volchoice") renderVolChoice();
  if (state.section === "vol") renderVol();
  if (state.section === "findings") renderFindings();
  if (state.section === "results") renderResults();
});

/* ---------- header, footer, routing ---------- */
document.title = SITE.title;
$("#site-title").textContent = SITE.title;
$("#site-sub").textContent = `${SITE.dataframe} · ${SITE.zones.join(", ")} · ${SITE.facts.period}`;
$("#footer").textContent = `Built ${SITE.generated} from ${SITE.dataframe}.`;

/* the first VARX: hidden until shown (the choice is kept in this browser); opening one of its links shows it */
let firstVarx = false;
try { firstVarx = localStorage.getItem("first-varx") === "1"; } catch { /* storage blocked: start hidden */ }

function setFirstVarx(on) {
  firstVarx = on;
  try { localStorage.setItem("first-varx", on ? "1" : "0"); } catch { /* not kept */ }
  $(".first-varx-tab").hidden = !on;
}
setFirstVarx(firstVarx);
for (const b of document.querySelectorAll(".first-varx-show")) {
  b.addEventListener("click", () => { setFirstVarx(true); location.hash = "#results"; });
}
for (const b of document.querySelectorAll(".first-varx-hide")) {
  b.addEventListener("click", () => { setFirstVarx(false); location.hash = "#var"; });
}

function route() {
  const [section, sub] = (location.hash.slice(1) || "hypothesis").split("/");
  if (MOVED[section]) {  // an old link: open the page that has its content now
    const [to, at] = MOVED[section];
    if (section === "tests") varState.step = (VAR.steps || [])[0]?.step ?? varState.step;
    history.replaceState(null, "", `#${to}${at ? `/${at}` : ""}`);
    return route();
  }
  const current = SECTIONS.includes(section) ? section : "hypothesis";
  if (current === "results" && !firstVarx) setFirstVarx(true);
  if (current !== state.section) {
    for (const s of SECTIONS) $("#" + s).hidden = s !== current;
    for (const a of document.querySelectorAll(".tabs a")) {  // a section tab, or the part it belongs to
      const on = a.dataset.section ? a.dataset.section === current : (PARTS[a.dataset.part] || []).includes(current);
      a.setAttribute("aria-current", on ? (a.dataset.section ? "page" : "true") : "false");
    }
    window.scrollTo(0, 0);
    state.section = current;
    if (current === "hypothesis") renderHypothesis();  // charts are drawn once their section is visible
    if (current === "var") renderVar();
    if (current === "trust") renderTrust();
    if (current === "choice") renderChoice();
    if (current === "newmodel") renderNewModel();
    if (current === "inputs") renderInputs();
    if (current === "multi") renderMulti();
    if (current === "volchoice") renderVolChoice();
    if (current === "vol") renderVol();
    if (current === "findings") renderFindings();
    if (current === "results") renderResults();
    if (current === "questions") renderQuestions();
  }
  if (current === "data") openVariable(decodeURIComponent(sub || "") || state.variable);
  if (["hypothesis", "var", "trust", "choice", "newmodel", "inputs", "multi", "volchoice", "vol", "results",
    "questions"].includes(current) && sub) {
    const target = document.getElementById(`${current}-${sub}`);
    const fold = target?.closest("details");
    if (fold) fold.open = true;  // a block folded under Details
    target?.scrollIntoView({ block: "start" });
  }
  if (FLAGS.length) placeFlags();
}
window.addEventListener("hashchange", route);

/* ---------- flags: the notes in flags.py as coloured numbered circles, the text on hover ---------- */
const FLAG_KINDS = { learning: "Learning", question: "Question", limitation: "Limitation" };
const POINTS = SITE.flags?.points || [];
const FLAGS = [  // learning and question n share a place; limitations are numbered on their own; step: the
  // step of the step-by-step VAR a learning belongs to (shown only with that step)
  ...POINTS.flatMap((p, i) => [p.learning && { kind: "learning", n: i + 1, title: p.title, text: p.learning, at: p.at, step: p.step },
    p.question && { kind: "question", n: i + 1, title: p.title, text: p.question, at: p.at, step: p.step }].filter(Boolean)),
  ...(SITE.flags?.limitations || []).map((f, i) => ({ kind: "limitation", n: i + 1, ...f })),
];
const flagTip = el("div", { class: "flag-tip", role: "tooltip", hidden: "" });
document.body.append(flagTip);

function showFlag(button) {  // the note's text next to its circle, kept inside the window
  const f = FLAGS[Number(button.dataset.flag)];
  flagTip.className = `flag-tip flag-${f.kind}`;
  flagTip.replaceChildren(
    el("div", { class: "flag-tip-head" }, el("span", { class: "flag-kind", text: `${FLAG_KINDS[f.kind]} ${f.n}` }),
      el("b", { text: f.title })),
    el("p", { text: f.text }));
  flagTip.hidden = false;
  const r = button.getBoundingClientRect(), w = flagTip.offsetWidth, h = flagTip.offsetHeight;
  flagTip.style.left = `${Math.min(Math.max(8, r.right - w), innerWidth - w - 8)}px`;
  flagTip.style.top = `${r.bottom + 8 + h > innerHeight ? Math.max(8, r.top - h - 8) : r.bottom + 8}px`;
}

function hideFlag() {
  flagTip.hidden = true;
}

function flagTarget([selector, up]) {  // the element a note's circles go on
  const found = document.querySelector(selector);
  return found && (up ? found.closest(up) : found);
}

function placeFlags() {  // every note's circle on its elements (once), in the order of FLAGS
  FLAGS.forEach((f, i) => {
    for (const at of f.at) {
      const target = flagTarget(at);
      if (!target) continue;
      let row = target.querySelector(":scope > .flag-row");
      if (row?.querySelector(`.flag[data-flag="${i}"]`)) continue;
      if (!row) target.append(row = el("span", { class: "flag-row" }));
      target.classList.add("flagged");
      const button = el("button", { class: `flag flag-${f.kind}`, type: "button", "data-flag": String(i), text: String(f.n),
        "aria-label": `${FLAG_KINDS[f.kind]} ${f.n}: ${f.title}`, ...(f.step ? { "data-step": f.step } : {}),
        onmouseenter: e => showFlag(e.currentTarget), onfocus: e => showFlag(e.currentTarget),
        onclick: e => showFlag(e.currentTarget), onmouseleave: hideFlag, onblur: hideFlag });
      button.hidden = Boolean(f.step) && f.step !== varState.step;
      row.append(button);
    }
  });
}

function showOnPage(at, step) {  // go to the first place a note sits (in its step), and bring it into view
  const target = at.map(flagTarget).find(Boolean);
  if (!target) return;
  if (step) varState.step = step;
  history.pushState(null, "", `#${target.closest(".section").id}`);
  route();
  if (step && state.section === "var") renderVar();
  target.scrollIntoView({ block: "center" });
}

if (FLAGS.length) {
  $("#flag-legend").hidden = false;
  $("#flag-legend").replaceChildren(...Object.entries(FLAG_KINDS).filter(([kind]) => FLAGS.some(f => f.kind === kind))
    .map(([kind, name]) => el("span", { class: "legend-item" }, el("span", { class: `flag-dot flag-${kind}` }), name)));
  document.body.classList.add("has-flags");
  addEventListener("scroll", hideFlag, { passive: true });
}

/* ---------- part 3: the open questions, each linked to where it applies ---------- */
function renderQuestions() {
  $("#question-list").replaceChildren(...POINTS.flatMap((p, i) => !p.question ? [] : el("li", { class: "card question-item" },
    el("div", { class: "question-head" }, el("span", { class: "flag-num flag-question", text: String(i + 1) }),
      el("h3", { text: p.title }),
      p.status ? el("span", { class: `status-chip status-${p.status[0]}`, text: p.status[1] }) : null),  // where it stands
    el("p", { class: "question-text", text: p.question }),
    p.learning ? el("p", { class: "question-context", text: p.learning }) : null,
    el("button", { type: "button", class: "link-button", text: "Show on the page", onclick: () => showOnPage(p.at, p.step) }))));
}

/* ---------- data overview: folders ---------- */
function buildTree() {
  const query = $("#tree-search").value.trim().toLowerCase();
  const tree = $("#tree");
  tree.replaceChildren();
  for (const theme of SITE.themes) {
    const vars = SITE.variables.filter(v => v.theme === theme
      && (!query || v.label.toLowerCase().includes(query) || v.id.includes(query)));
    if (!vars.length) continue;
    const folder = el("details", { class: "folder" },
      el("summary", {}, el("span", { text: theme }), el("span", { class: "folder-count", text: String(vars.length) })));
    folder.open = Boolean(query) || vars.some(v => v.id === state.variable);
    for (const [role, title] of ROLES) {
      const inRole = vars.filter(v => v.role === role);
      if (!inRole.length) continue;
      folder.append(el("div", { class: "role-group", text: title }));
      for (const v of inRole) {
        folder.append(el("button", {
          class: "var-btn", type: "button", title: v.id, "data-id": v.id,
          "aria-current": String(v.id === state.variable), text: v.label,
          onclick: () => { location.hash = "#data/" + encodeURIComponent(v.id); },
        }));
      }
    }
    tree.append(folder);
  }
}

/* ---------- data overview: one variable ---------- */
function loadSeries(id) {
  if (window.SITE_SERIES && window.SITE_SERIES[id]) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const script = el("script", { src: versioned(`data/series/${encodeURIComponent(id)}.js`) });
    script.onload = resolve;
    script.onerror = () => reject(new Error(`could not load data/series/${id}.js`));
    document.head.append(script);
  });
}

function times(id, s = window.SITE_SERIES[id], key = id) {
  if (!timeCache[key]) {
    const n = Object.values(s.values)[0].length;
    timeCache[key] = Array.from({ length: n }, (_, i) => stamp(s.t0_ms + i * s.step_ms));
  }
  return timeCache[key];
}

// the Data overview shows every hour of a longer dataframe when the build names one (SITE.overview, e.g. 2025 to
// March 2026); the other pages keep SITE_SERIES, the sample their results were estimated on
const OVERVIEW = SITE.overview || null;
function loadOverview(id) {
  if (!OVERVIEW) return loadSeries(id);
  if (window.SITE_OVERVIEW && window.SITE_OVERVIEW[id]) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const script = el("script", { src: versioned(`data/overview/${encodeURIComponent(id)}.js`) });
    script.onload = resolve;
    script.onerror = () => reject(new Error(`could not load data/overview/${id}.js`));
    document.head.append(script);
  });
}
const overviewSeries = id => (OVERVIEW ? window.SITE_OVERVIEW?.[id] : window.SITE_SERIES?.[id]);
const overviewStats = (v, zone) => (OVERVIEW && v.overview_stats?.[zone]) || v.stats[zone];
function longDate(iso) {  // "2026-03-18" -> "18 March 2026"
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

function currentVariable() {
  return SITE.variables.find(v => v.id === state.variable);
}

async function openVariable(id) {
  const v = SITE.variables.find(x => x.id === id) || SITE.variables.find(x => !x.calendar);
  const changed = v.id !== state.variable;
  state.variable = v.id;
  if (changed) state.zones = new Set(v.zones);
  buildTree();
  if (OVERVIEW) $("#data-period").textContent = `Every hour from ${longDate(OVERVIEW.period.slice(0, 10))} to `
    + `${longDate(OVERVIEW.period.slice(14, 24))} (${OVERVIEW.hours.toLocaleString("en-GB")} hours per zone, the `
    + `dataframe ${OVERVIEW.dataframe}). The step-by-step VAR and the hypothesis page use 2025 only.`;
  renderVariable(v);
  if (v.zones.length) {
    try {
      await loadOverview(v.id);
      if (state.variable === v.id) renderChart();
    } catch (error) {
      $("#chart").replaceChildren(el("p", { class: "note", text: error.message }));
    }
  }
}

function detailRows(v) {
  const rows = [["Meaning", v.meaning]];
  if (v.definition) rows.push(["Definition", el("code", { class: "formula", text: v.definition })]);
  rows.push(["Construction", v.transformation]);
  if (v.inputs.length) {
    rows.push(["Computed from", el("div", { class: "chips" }, ...v.inputs.map(input =>
      SITE.variables.some(x => x.id === input)
        ? el("a", { class: "chip", href: "#data/" + encodeURIComponent(input), text: input })
        : el("span", { class: "chip", text: input })))]);
  }
  rows.push([v.sources.length > 1 ? "Sources" : "Source", v.sources.length > 1
    ? el("ul", { class: "sources" }, ...v.sources.map(s => el("li", { text: s })))
    : v.sources[0]]);
  rows.push(["Unit", v.unit], ["Available", v.availability]);
  if (v.deviation) rows.push(["Deviation from the literature", v.deviation]);
  return rows.filter(([, value]) => value);
}

function longText(text, limit = 180) {  // long metadata: the start, the rest on click
  if (text.length <= limit) return document.createTextNode(text);
  const cut = text.lastIndexOf(" ", limit - 40);
  return el("details", { class: "more" }, el("summary", {}, `${text.slice(0, cut)}… `, el("span", { text: "more" })),
    el("span", { text: text }));
}

function renderVariable(v) {
  const panel = $("#variable");
  const head = el("header", { class: "var-head" },
    el("h2", { text: v.label }),
    el("div", { class: "meta-line" },
      el("span", { class: `badge ${v.role.toLowerCase()}`, text: v.role }),
      el("code", { text: v.id }),
      el("span", { text: `· ${v.theme}` }),
      v.unit ? el("span", { text: `· ${v.unit}` }) : null));
  const parts = [head];

  if (v.calendar) {
    parts.push(el("div", { class: "card note", text: "A category, not a measurement. The model uses one dummy per "
      + "category (one dropped), so there is nothing to plot." }));
  } else if (!v.zones.length) {
    parts.push(el("div", { class: "card note", text: "Constant in every zone, so there is nothing to plot." }));
  } else {
    const zoneButtons = v.zones.map(zone => el("button", {
      type: "button", "aria-pressed": String(state.zones.has(zone)),
      onclick: () => {
        if (state.zones.has(zone) && state.zones.size === 1) return;  // keep one zone on
        state.zones.has(zone) ? state.zones.delete(zone) : state.zones.add(zone);
        renderVariable(v); renderChart();
      },
    }, el("span", { class: "key", style: `background:${zoneColor(zone)}` }), zone));
    const rangeButtons = RANGES.map(([label, days]) => el("button", {
      type: "button", "aria-pressed": String(state.rangeDays === days), text: label,
      onclick: () => { state.rangeDays = days; renderVariable(v); renderChart(); },
    }));
    parts.push(el("div", { class: "controls" },
      el("div", { class: "seg", role: "group", "aria-label": "Zones" }, ...zoneButtons),
      el("div", { class: "seg", role: "group", "aria-label": "Time window" }, ...rangeButtons)));
    parts.push(el("div", { class: "card chart-card" }, el("div", { class: "chart", id: "chart" })));
  }

  const about = el("dl");
  for (const [label, value] of detailRows(v)) {
    about.append(el("dt", { text: label }), el("dd", {}, typeof value === "string" ? longText(value) : value));
  }
  const cards = [el("div", { class: "card" }, el("h3", { class: "card-title", text: "Details" }), about)];
  if (v.zones.length) {
    const table = el("table", { class: "stats" },
      el("thead", {}, el("tr", {}, ...["Zone", "Mean", "Std. dev.", "Min", "Max", "Missing"].map(h => el("th", { text: h })))),
      el("tbody", {}, ...v.zones.map(zone => {
        const s = overviewStats(v, zone);
        return el("tr", {}, el("td", { text: zone }), el("td", { text: fmt(s.mean) }), el("td", { text: fmt(s.sd) }),
          el("td", { text: fmt(s.min) }), el("td", { text: fmt(s.max) }), el("td", { text: `${s.missing_pct}%` }));
      })));
    cards.push(el("div", { class: "card" }, el("h3", { class: "card-title", text: `Statistics (${v.unit || "value"})` }), table));
  }
  parts.push(el("div", { class: "details" }, ...cards));
  if (v.formation.length) {  // how the value is formed, step by step (from the documentation)
    parts.push(el("div", { class: "card" }, el("h3", { class: "card-title", text: "Price formation" }),
      el("ol", { class: "fb-steps formation" }, ...v.formation.map(([stage, step, text]) =>
        el("li", { class: "fb-step" }, el("span", { class: "step-tag", text: stage }),
          el("div", {}, el("b", { text: step }), el("p", { text })))))));
  }
  panel.replaceChildren(...parts);
}

function renderChart() {
  const v = currentVariable();
  const box = $("#chart");
  const s = v && overviewSeries(v.id);
  if (!v || !box || !v.zones.length || !s) return;
  const x = times(v.id, s, `overview:${v.id}`);
  const unit = (v.unit || "").split(" (")[0];
  const traces = v.zones.filter(zone => state.zones.has(zone)).map(zone => ({
    type: "scatter", mode: "lines", name: zone, x, y: s.values[zone],
    line: { color: zoneColor(zone), width: 1.4 },
    hovertemplate: `%{y:,.3~f} ${unit.replace(/[<>]/g, "")}<extra>${zone}</extra>`,
  }));
  const last = s.t0_ms + (x.length - 1) * s.step_ms;
  const layout = {
    ...baseLayout(), margin: { l: 64, r: 16, t: 10, b: 10 }, hovermode: "x unified",
    xaxis: { ...axisStyle(), type: "date", hoverformat: "%a %d %b %Y, %H:%M UTC",
      showspikes: true, spikemode: "across", spikethickness: 1, spikecolor: token("--axis"), spikedash: "solid",
      rangeslider: { visible: true, thickness: 0.08, bgcolor: token("--surface-2"), bordercolor: token("--border") },
      ...(state.rangeDays ? { range: [stamp(last - state.rangeDays * 24 * HOUR_MS), stamp(last)] } : { autorange: true }) },
    yaxis: { ...axisStyle(v.unit), zeroline: true },
  };
  Plotly.react(box, traces, layout, { ...PLOT_CONFIG, toImageButtonOptions: { format: "png", scale: 2, filename: v.id } });
}

/* ---------- VARX tests ---------- */
const TESTS = SITE.tests;
const DECISIONS = {  // decision -> [status token, short code]
  "STATIONARY": ["good", "S"], "UNIT ROOT": ["critical", "U"], "CONFLICT": ["warning", "C"],
  "INCONCLUSIVE": ["neutral", "I"], "BANDWIDTH-SENSITIVE": ["serious", "B"],
};
const SYMBOLS = ["circle", "square", "diamond", "triangle-up", "x", "star", "hexagon"];
const GLYPHS = ["●", "■", "◆", "▲", "✕", "★", "⬢"];
const CRITERIA = [["aic", "AIC (used)", "--series-1"], ["hq", "HQ", "--series-3"], ["bic", "BIC", "--series-2"]];
const testState = { zone: SITE.zones[0], system: null, robust: "after" };  // robust: the checks shown, after the dummies first
const LAG_FLOOR = -0.05;  // lower end of the lag-selection y axis, so the points at 0 show in full

function decisionChip(decision, short = false) {
  const [status, code] = DECISIONS[decision] || ["neutral", "?"];
  return el("span", { class: `decision ${status}`, title: decision, text: short ? code : decision.toLowerCase() });
}

function models() {  // the (zone, system) of every model, from the lag-selection orders
  return (TESTS.orders || []).map(r => ({ zone: r.zone, system: r.variables.split(", ").at(-1), variables: r.variables, ...r }));
}

function missing(box, step) {
  box.replaceChildren(el("p", { class: "note", text: `No results yet: run the ${step} step of main.py.` }));
}

function renderRoles() {
  const group = (role, title) => el("div", { class: "role-box" }, el("h3", { class: "card-title", text: title }),
    el("div", { class: "chips" }, ...SITE.variables.filter(v => v.role === role).map(v =>
      el("a", { class: "chip chip-name", href: "#data/" + encodeURIComponent(v.id), text: v.label }))));
  $("#varx-roles").replaceChildren(group("Endogenous", "Endogenous"), group("Exogenous", "Exogenous"));
}

function ratios(r, stage) {  // each statistic over its 5 % critical value: above 1 = the test rejects
  return stage === "levels"
    ? { adf: r.adf_stat / r.adf_crit_5, kpss: r.kpss_stat / r.kpss_crit, adfCrit: r.adf_crit_5, kpssCrit: r.kpss_crit }
    : { adf: r.adf_stat / r.adf_crit_sim, kpss: r.kpss_stat / r.kpss_crit_sim, adfCrit: r.adf_crit_sim, kpssCrit: r.kpss_crit_sim };
}

function stationarityPoints(rows, stage) {
  const endo = SITE.variables.filter(v => v.role === "Endogenous").map(v => v.id);
  return SITE.zones.map(zone => {
    const zr = rows.filter(r => r.zone === zone);
    const q = zr.map(r => ratios(r, stage));
    return {
      type: "scatter", mode: "markers", name: zone, x: q.map(v => v.adf), y: q.map(v => v.kpss),
      text: zr.map(r => label(r.series)),
      customdata: zr.map((r, i) => [r.decision.toLowerCase(), r.adf_stat.toFixed(2), q[i].adfCrit.toFixed(2),
        r.kpss_stat.toFixed(3), q[i].kpssCrit.toFixed(3)]),
      marker: { color: zoneColor(zone), size: 12, symbol: zr.map(r => SYMBOLS[endo.indexOf(r.series) % SYMBOLS.length]),
        line: { color: token("--surface-1"), width: 2 } },
      hovertemplate: `<b>%{text}</b> · ${zone}<br>ADF %{customdata[1]} (5 % critical value %{customdata[2]})`
        + `<br>KPSS %{customdata[3]} (5 % critical value %{customdata[4]})<br>%{customdata[0]}<extra></extra>`,
    };
  });
}

function fmtP(p) {
  if (p == null) return "–";
  return p < 1e-4 ? "< 0.0001" : p.toLocaleString("en-GB", { maximumSignificantDigits: 2 });
}

function rgba(hex, alpha) {  // "#rrggbb" + opacity -> a colour Plotly understands
  const n = parseInt(hex.replace("#", ""), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

function quadrantLayout(points) {
  // log axes shared by both charts; the lines at 1 are the 5 % critical values
  const span = values => {
    const lo = Math.min(1, ...values), hi = Math.max(1, ...values);
    return [Math.log10(lo) - 0.25, Math.log10(hi) + 0.25];
  };
  const [x0, x1] = span(points.map(p => p.adf)), [y0, y1] = span(points.map(p => p.kpss));
  const X0 = 10 ** x0, X1 = 10 ** x1, Y0 = 10 ** y0, Y1 = 10 ** y1;
  const ticks = (lo, hi) => [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100].filter(t => t >= lo && t <= hi);
  const tint = (name, alpha) => rgba(token(name), alpha / 100);
  const box = (a, b, c, d, color) => ({ type: "rect", xref: "x", yref: "y", x0: a, x1: b, y0: c, y1: d, fillcolor: color,
    line: { width: 0 }, layer: "below" });
  const note = (x, y, text, xanchor, yanchor) => ({ x, y, xref: "x", yref: "y", text, showarrow: false, xanchor, yanchor,
    font: { size: 11, color: token("--text-secondary") } });
  return {
    ...baseLayout(), margin: { l: 64, r: 16, t: 10, b: 52 }, hovermode: "closest",
    xaxis: { ...axisStyle("ADF: statistic ÷ 5 % critical value (> 1 rejects a unit root)"), type: "log", range: [x0, x1],
      zeroline: false, tickvals: ticks(X0, X1) },
    yaxis: { ...axisStyle("KPSS: statistic ÷ 5 % critical value (> 1 rejects stationarity)"), type: "log",
      range: [y0, y1], zeroline: false, tickvals: ticks(Y0, Y1) },
    shapes: [
      box(1, X1, Y0, 1, tint("--good", 12)), box(X0, 1, 1, Y1, tint("--critical", 10)),
      box(1, X1, 1, Y1, tint("--warning", 14)), box(X0, 1, Y0, 1, tint("--text-muted", 8)),
      { type: "line", x0: 1, x1: 1, y0: Y0, y1: Y1, line: { color: token("--axis"), width: 1 } },
      { type: "line", x0: X0, x1: X1, y0: 1, y1: 1, line: { color: token("--axis"), width: 1 } },
    ],
    annotations: [
      note(x1, y0, "STATIONARY", "right", "bottom"), note(x0, y1, "UNIT ROOT", "left", "top"),
      note(x1, y1, "CONFLICT", "right", "top"), note(x0, y0, "INCONCLUSIVE", "left", "bottom"),
    ].map(a => ({ ...a, xshift: a.xanchor === "left" ? 6 : -6, yshift: a.yanchor === "bottom" ? 6 : -6 })),
  };
}

function robustnessChecks(rows) {  // the baseline column, the checks next to it, and the rows whose decision holds under all
  const [base, ...others] = Object.keys(rows[0]).filter(k => !["zone", "series"].includes(k));
  return { base, others, stable: rows.filter(r => others.every(c => r[c] === r[base])) };
}

// the settings the decisions are made with: the KPSS bandwidth chosen by the data and alpha 5 % (main.py runs the
// stationarity step at alpha 0.05); every other robustness column changes one of the two
const isBase = c => ["Levels", "After dummies"].includes(c);

function checkHead(c) {  // a robustness column as a heading: the setting it changes, and the one it keeps
  const [main, sub] = isBase(c) ? ["Used in the model", "data's bandwidth · α = 5 %"]
    : c.startsWith("KPSS bw ") ? [`Bandwidth ${c.slice(8)} h`, "α = 5 % kept"]
      : c.startsWith("alpha ") ? [`α = ${c.slice(6).replace("%", " %")}`, "data's bandwidth kept"]
        : c.startsWith("Window ") ? [`From ${c.slice(7)}`, "settings used"] : [c, ""];
  return el("span", { class: "check-head" }, el("b", { text: main }), sub ? el("span", { text: sub }) : null);
}

function checkName(c) {  // the same column in a sentence
  return isBase(c) ? "the settings used" : c.startsWith("KPSS bw ") ? `a bandwidth of ${c.slice(8)} hours`
    : c.startsWith("alpha ") ? `α = ${c.slice(6).replace("%", " %")}` : c.startsWith("Window ") ? `the window from ${c.slice(7)}` : c;
}

const DECISION_VERBS = {  // a decision in a sentence: [one series, several]
  "STATIONARY": ["is stationary", "are stationary"], "CONFLICT": ["gives a conflict", "give a conflict"],
  "UNIT ROOT": ["has a unit root", "have a unit root"], "INCONCLUSIVE": ["is inconclusive", "are inconclusive"],
  "BANDWIDTH-SENSITIVE": ["is bandwidth-sensitive", "are bandwidth-sensitive"],
};

function robustnessSummary(rows, when) {  // what the settings used give, and what changes when one setting is changed;
  // when: "as they are" or "after the dummies"
  const { base, others, stable } = robustnessChecks(rows);
  const verb = (d, many = false) => (DECISION_VERBS[d] || [d.toLowerCase(), d.toLowerCase()])[many ? 1 : 0];
  const named = list => listText(unique(list.map(r => r.series)).map(s => {  // the zone is named when not every zone agrees
    const zs = list.filter(r => r.series === s).map(r => r.zone);
    return lowerFirst(label(s)) + (zs.length === SITE.zones.length ? "" : ` (${listText(zs)})`);
  }));
  const n = rows.filter(r => r[base] === "STATIONARY").length;
  const parts = [`With the settings the model uses, ${n === rows.length ? `all ${n}` : `${n} of the ${rows.length}`} tests `
    + `(series × zone) say stationary ${when}.`];
  if (stable.length === rows.length) parts.push(" Changing one setting at a time does not change a single decision.");
  else {
    const changes = rows.filter(r => !stable.includes(r)).flatMap(r => others.filter(c => r[c] !== r[base]).map(c =>
      `the ${lowerFirst(label(r.series))} (${r.zone}) ${verb(r[c])} at ${checkName(c)}`));
    parts.push(` Changing one setting at a time, ${stable.length} of the ${rows.length} decisions stay the same. The`
      + ` exceptions: ${listText(changes)}.`);
  }
  for (const d of unique(stable.map(r => r[base]))) {
    const same = stable.filter(r => r[base] === d);
    parts.push(` In every column, the ${named(same)} ${verb(d, unique(same.map(r => r.series)).length > 1)}.`);
  }
  // what it means for the model
  const conflicts = rows.filter(r => r[base] === "CONFLICT");
  const unitRoot = rows.some(r => [base, ...others].some(c => r[c] === "UNIT ROOT"));
  if (conflicts.length && conflicts.every(r => stable.includes(r))) {
    parts.push(" So the conflict of the forecast errors is not something the test settings create: it is in the data.");
  } else if (n === rows.length && !unitRoot) {
    parts.push(" What this means: the decisions that move do so only at settings the model does not use, and none of them"
      + " turns into a unit root, so the series can enter the model as they are.");
  }
  return parts.join("");
}

function renderStationarityRobustness(levels, robustness, robustnessAfter) {  // the decision under each check, before or after the dummies
  const views = [["levels", "Before dummies", robustness], ["after", "After dummies", robustnessAfter]].filter(v => v[2]);
  if (!views.some(v => v[0] === testState.robust)) testState.robust = views[0][0];
  const rows = views.find(v => v[0] === testState.robust)[2];
  $("#robust-view").replaceChildren(seg(views.map(([key, text]) => [key, text]), testState.robust,
    v => { testState.robust = v; renderStationarityRobustness(levels, robustness, robustnessAfter); }, "Tests shown"));
  const checks = Object.keys(rows[0]).filter(k => !["zone", "series"].includes(k));
  const used = c => (isBase(c) ? "used" : "");
  $("#stat-robust").replaceChildren(el("table", { class: "stats robust-table" },
    el("thead", {}, el("tr", {}, el("th", { text: "Zone" }), el("th", { class: "left", text: "Series" }),
      ...checks.map(c => el("th", { class: used(c) }, checkHead(c))))),
    el("tbody", {}, ...rows.map(r => el("tr", {}, el("td", {}, el("span", { class: "irf-zone" }, zoneDot(r.zone), r.zone)),
      el("td", { class: "left", text: label(r.series) }), ...checks.map(c => el("td", { class: used(c) }, decisionChip(r[c]))))))));
  const lags = levels.map(r => r.kpss_lags);
  const levelChecks = Object.keys(robustness[0]);
  $("#robust-auto").textContent = `here ${Math.min(...lags) === Math.max(...lags) ? Math.min(...lags)
    : `${Math.min(...lags)}–${Math.max(...lags)}`} hours, depending on the series`;
  $("#robust-bws").textContent = listText(levelChecks.filter(c => c.startsWith("KPSS bw ")).map(c => c.slice(8)), "or");
  $("#robust-alphas").textContent = listText(levelChecks.filter(c => c.startsWith("alpha ")).map(c => c.slice(6).replace("%", " %")), "or");
  const shown = testState.robust === "after" ? robustnessSummary(robustnessAfter, "after the dummies")
    : robustnessSummary(robustness, "as they are");
  $("#stat-robust-summary").replaceChildren(el("b", { text: testState.robust === "after" ? "After the dummies. " : "As they are. " }), shown);
}

function renderStationarity() {  // the tests of the series as they are (step 0) and after the hour and month dummies
  // (step 2): each chart is drawn only while its step shows it, since a hidden chart has no width
  const { levels, after, robustness } = TESTS;
  const shown = node => node && !node.closest("[hidden]");
  if (!levels) { missing($("#stat-levels"), "stationarity"); missing($("#stat-after"), "stationarity"); return; }
  const endo = SITE.variables.filter(v => v.role === "Endogenous");
  const keys = [...SITE.zones.map(z => [z, zoneColor(z), "dot"]),
    ...endo.map((v, i) => [`${GLYPHS[i % GLYPHS.length]} ${v.label}`, "transparent", "none"])];
  const points = [...levels.map(r => ratios(r, "levels")), ...(after || []).map(r => ratios(r, "after"))];
  const count = (rows, d) => rows.filter(r => r.decision === d).length;
  const series = (rows, d) => unique(rows.filter(r => r.decision === d).map(r => r.series));
  const named = (rows, d) => listText(series(rows, d).map(s => lowerFirst(label(s))));
  const verb = (rows, d, one, many) => (series(rows, d).length > 1 ? many : one);

  if (shown($("#stat-levels"))) {
    legend($("#stat-legend"), keys);
    Plotly.react($("#stat-levels"), stationarityPoints(levels, "levels"), quadrantLayout(points), PLOT_CONFIG);
    const parts = [`${count(levels, "STATIONARY")} of the ${levels.length} tests (series × zone) say stationary.`];
    if (count(levels, "STATIONARY")) parts.push(` That is the ${named(levels, "STATIONARY")}.`);
    if (count(levels, "CONFLICT")) parts.push(` The ${named(levels, "CONFLICT")} ${verb(levels, "CONFLICT", "gives", "give")}`
      + " a conflict: ADF rejects a unit root, but KPSS rejects a stable average.");
    if (count(levels, "UNIT ROOT")) parts.push(` The ${named(levels, "UNIT ROOT")} ${verb(levels, "UNIT ROOT", "has", "have")} a unit root.`);
    $("#stat-summary").replaceChildren(el("b", { text: "Result. " }), parts.join(""));
  }
  if (shown($("#stat-after"))) {
    if (!after) { missing($("#stat-after"), "stationarity"); return; }
    legend($("#stat-legend-after"), keys);
    Plotly.react($("#stat-after"), stationarityPoints(after, "after"), quadrantLayout(points), PLOT_CONFIG);
    $("#stat-after-summary").replaceChildren(el("b", { text: "Result. " }), count(after, "STATIONARY") === after.length
      ? `Once the hour and month averages are taken out, all ${after.length} tests say stationary, the forecast errors `
        + "included. So every series can enter the model as it is, without differencing."
      : `Once the hour and month averages are taken out, ${count(after, "STATIONARY")} of the ${after.length} tests say stationary.`);
    if (robustness) renderStationarityRobustness(levels, robustness, TESTS.robustness_after);
    else missing($("#stat-robust"), "stationarity");
  }
}

function renderFilters() {  // every section that shows one model has its own model choice (one shared state)
  const all = models();
  if (!all.length) return;
  testState.system = testState.system || all[0].system;
  const pick = (key, value) => { testState[key] = value; renderFilters(); renderLags(); renderResiduals(); };
  for (const box of document.querySelectorAll("#results .model-choice")) {
    box.replaceChildren(
      el("span", { class: "filters-label", text: "Model" }),
      seg(SITE.zones.map(z => [z, z]), testState.zone, v => pick("zone", v), "Zone"),
      seg(unique(all.map(m => m.system)).map(s => [s, label(s)]), testState.system, v => pick("system", v), "Spread in the model"),
      el("span", { class: "note", text: "Each model contains the wind error, the demand error and this spread." }));
  }
}

function renderLags() {
  const { criteria } = TESTS;
  const order = models().find(m => m.zone === testState.zone && m.system === testState.system);
  if (!criteria || !order) { missing($("#lag-chart"), "lag_selection"); return; }
  const rows = criteria.filter(r => r.zone === testState.zone && r.system === testState.system);
  const contiguous = rows.filter(r => r.order !== "literature");
  const literature = rows.find(r => r.order === "literature");
  const traces = [];
  for (const [key, name, color] of CRITERIA) {
    const low = Math.min(...contiguous.map(r => r[key]));
    const best = contiguous.find(r => r[key] === low);
    traces.push({ type: "scatter", mode: "lines", name, x: contiguous.map(r => r.n_lag_matrices),
      y: contiguous.map(r => r[key] - low), line: { color: token(color), width: 2 },
      hovertemplate: `${name}: %{y:.4f}<extra></extra>` });
    traces.push({ type: "scatter", mode: "markers", name: `${name} choice`, x: [best.n_lag_matrices], y: [0],
      marker: { color: token(color), size: 10, line: { color: token("--surface-1"), width: 2 } },
      hovertemplate: `${name}: minimum at p = ${best.n_lag_matrices}<extra></extra>` });
    if (literature) traces.push({ type: "scatter", mode: "markers", name: `${name}, literature`,
      x: [literature.n_lag_matrices], y: [literature[key] - low],
      marker: { color: token(color), size: 13, symbol: "star", line: { color: token("--surface-1"), width: 1 } },
      hovertemplate: `${name}, lags 1–24 and 48: %{y:.4f}<extra></extra>` });
  }
  const top = Math.max(...traces.flatMap(t => t.y));
  const layout = { ...baseLayout(), hovermode: "x unified",
    xaxis: { ...axisStyle("Lag order p (hours)"), dtick: 6, zeroline: false },
    yaxis: { ...axisStyle("Criterion − minimum"), range: [LAG_FLOOR, top + 0.05 * (top - LAG_FLOOR)] },
    shapes: [{ type: "line", x0: order.p, x1: order.p, yref: "paper", y0: 0, y1: 1,
      line: { color: token("--text-muted"), width: 1, dash: "dash" } }],
    annotations: [{ x: order.p, yref: "paper", y: 1, text: `p = ${order.p}`, showarrow: false, xanchor: "left",
      yanchor: "top", xshift: 4, font: { size: 11, color: token("--text-secondary") } }] };
  legend($("#lag-legend"), [...CRITERIA.map(([, name, color]) => [name, token(color)]),
    ["minimum", token("--text-muted"), "dot"], ["lags 1–24 and 48 (literature)", token("--text-muted"), "star"]]);
  Plotly.react($("#lag-chart"), traces, layout, PLOT_CONFIG);

  const all = models();
  const tbl = table(["Zone", "Spread", "BIC", "HQ", "AIC (used)"],
    all.map(m => [m.zone, label(m.system), String(m.BIC), String(m.HQ), String(m.p)]));
  tbl.querySelectorAll("tbody tr").forEach((tr, i) => {
    if (all[i].zone === testState.zone && all[i].system === testState.system) tr.classList.add("current");
  });
  $("#lag-table").replaceChildren(tbl);
  $("#lag-summary").replaceChildren(el("b", { text: "Summary. " }),
    `AIC picks ${orderRange("p")} lags in ${all.length === 1 ? "the model" : `all ${all.length} models`}, BIC `
    + `${orderRange("BIC")} and HQ ${orderRange("HQ")}. The BIC and HQ orders and the literature structure are used `
    + "as robustness checks in the results.");
}

function orderRange(key) {  // the lag orders one criterion chooses across the models: "25" or "2–3"
  const v = unique(models().map(m => m[key])).sort((a, b) => a - b);
  return v.length === 1 ? String(v[0]) : `${v[0]}–${v.at(-1)}`;
}

function residualFacts(checks) {  // the numbers both residual summaries report
  const week = checks.reduce((a, r) => Math.abs(r.week_r) > Math.abs(a.week_r) ? r : a);
  return {
    maxDay: Math.max(...checks.map(r => Math.abs(r.day_r))),
    rejects: checks.filter(r => r.robust_p < 0.05).length,
    modulus: Math.max(...checks.map(r => r.modulus)),
    week: `${Math.abs(week.week_r).toFixed(2)} (${lowerFirst(label(week.week_pair.split(" on ")[0]))}, ${week.zone}, `
      + `${week.week_lag / 168 === 1 ? "one week" : `${week.week_lag / 168} weeks`})`,
  };
}

function chiSquareDensity(df, xMax, n = 600) {  // χ²(df) on (0, xMax], scaled to area 1 on the grid (no gamma function)
  const xs = Array.from({ length: n }, (_, i) => xMax * (i + 1) / n);
  const logs = xs.map(x => (df / 2 - 1) * Math.log(x) - x / 2);
  const top = Math.max(...logs);
  const ys = logs.map(l => Math.exp(l - top));
  const area = ys.reduce((a, y) => a + y, 0) * xMax / n;
  return { xs, ys: ys.map(y => y / area) };
}

function renderResiduals() {
  const { checks, acf, weekly, quarters, variance } = TESTS;
  if (!checks || !acf) { missing($("#acf-chart"), "residual_checks"); return; }
  const z = testState.zone, s = testState.system;
  const check = checks.find(r => r.zone === z && r.system === s);
  const series = acf.filter(r => r.zone === z && r.system === s);
  if (!check || !series.length) return;
  const colors = ["--series-1", "--series-2", "--series-3"];
  const n = series[0].r.length;
  const lags = Array.from({ length: n }, (_, i) => i + 1);
  legend($("#acf-legend"), [...series.map((r, i) => [label(r.equation), token(colors[i % 3])]),
    [`white-noise band ±${check.band.toFixed(3)}`, token("--grid"), "bar"]]);
  Plotly.react($("#acf-chart"), series.map((r, i) => ({ type: "scatter", mode: "lines", name: label(r.equation),
    x: lags, y: r.r, line: { color: token(colors[i % 3]), width: 1.3 },
    hovertemplate: `${label(r.equation)}: %{y:.3f}<extra></extra>` })), {
    ...baseLayout(), hovermode: "x unified",
    xaxis: { ...axisStyle("Lag h (hours)"), dtick: 24, zeroline: false, range: [0, n + 6] },
    yaxis: { ...axisStyle("Residual autocorrelation") },
    shapes: [{ type: "rect", xref: "paper", x0: 0, x1: 1, y0: -check.band, y1: check.band, fillcolor: token("--surface-2"),
      line: { width: 0 }, layer: "below" },
      ...[168, 336].filter(w => w <= n).map(w => ({ type: "line", x0: w, x1: w, yref: "paper", y0: 0, y1: 1,
        line: { color: token("--text-muted"), width: 1, dash: "dot" } }))],
  }, PLOT_CONFIG);

  const names = checks.map(r => `${r.zone} · ${label(r.system)}`);
  const df = checks[0].lm_df, crit = checks[0].lm_crit_5, sd = Math.sqrt(2 * df);
  const xMax = Math.max(...checks.map(r => r.standard_lm)) * 1.08;
  const curve = chiSquareDensity(df, xMax);
  const peak = Math.max(...curve.ys);
  const tail = curve.xs.map((x, i) => [x, curve.ys[i]]).filter(([x]) => x >= crit);
  const ticks = (key, color, text) => ({ type: "scatter", mode: "markers", x: checks.map(r => r[key]),
    y: checks.map(() => peak * 0.06), customdata: names, cliponaxis: false,
    marker: { symbol: "line-ns-open", size: 26, color, line: { width: 2.5 } },
    hovertemplate: `%{customdata}: ${text} %{x:.0f}<extra></extra>` });
  legend($("#lm-legend"), [[`χ² with ${df} degrees of freedom`, token("--text-secondary")],
    ["5 % of the area", rgba(token("--text-muted"), 0.35), "bar"], ["5 % critical value", token("--text-secondary"), "dashed"],
    ["robust LM (used)", token("--series-1"), "bar"], ["standard LM", token("--text-muted"), "bar"]]);
  Plotly.react($("#lm-chart"), [
    { type: "scatter", mode: "lines", x: curve.xs, y: curve.ys, line: { color: token("--text-secondary"), width: 2 },
      hoverinfo: "skip" },
    { type: "scatter", mode: "lines", x: tail.map(p => p[0]), y: tail.map(p => p[1]), fill: "tozeroy",
      fillcolor: rgba(token("--text-muted"), 0.35), line: { width: 0 }, hoverinfo: "skip" },
    ticks("robust_lm", token("--series-1"), "robust LM"), ticks("standard_lm", token("--text-muted"), "standard LM")], {
    ...baseLayout(), hovermode: "closest",
    xaxis: { ...axisStyle("LM statistic"), range: [Math.max(0, df - 5 * sd), xMax], zeroline: false },
    yaxis: { ...axisStyle("Density"), rangemode: "tozero", showticklabels: false },
    shapes: [{ type: "line", x0: crit, x1: crit, yref: "paper", y0: 0, y1: 1,
      line: { color: token("--text-secondary"), width: 1.5, dash: "dash" } }],
    annotations: [{ x: crit, y: 1, yref: "paper", text: `5 % limit ${crit.toFixed(0)}`, showarrow: false,
      xanchor: "left", xshift: 6, yanchor: "top", font: { size: 11, color: token("--text-secondary") } }],
  }, PLOT_CONFIG);
  const f = residualFacts(checks);
  const span = values => `${Math.min(...values).toFixed(0)}–${Math.max(...values).toFixed(0)}`;
  const archRejects = (variance || []).filter(r => r.arch_p < 0.05).length;
  Object.entries({
    T: checks[0].T.toLocaleString("en-GB"), df: String(df), sd: sd.toFixed(0), crit: crit.toFixed(0),
    "crit-sd": ((crit - df) / sd).toFixed(1), robust: span(checks.map(r => r.robust_lm)),
    "robust-sd": span(checks.map(r => (r.robust_lm - df) / sd)), standard: span(checks.map(r => r.standard_lm)),
    "robust-p": (p => p < 1e-4 ? "< 0.0001" : `≤ ${fmtP(p)}`)(Math.max(...checks.map(r => r.robust_p))),
    ratio: `${Math.min(...checks.map(r => r.standard_lm / r.robust_lm)).toFixed(1)} to `
      + `${Math.max(...checks.map(r => r.standard_lm / r.robust_lm)).toFixed(1)}`,
    "per-df": `${Math.min(...checks.map(r => r.robust_lm / df)).toFixed(1)} to ${Math.max(...checks.map(r => r.robust_lm / df)).toFixed(1)}`,
    arch: `${archRejects} of ${(variance || []).length}`,
    kurtosis: `${Math.min(...(variance || []).map(r => r.kurtosis)).toFixed(0)} to ${Math.max(...(variance || []).map(r => r.kurtosis)).toFixed(0)}`,
    band: `±${checks[0].band.toFixed(3)}`, "max-day": f.maxDay.toFixed(3),
  }).forEach(([key, text]) => document.querySelectorAll(`[data-fact="${key}"]`).forEach(s => { s.textContent = text; }));

  const wrows = (weekly || []).filter(r => r.zone === z && r.system === s);
  if (wrows.length) {
    const weeks = Object.keys(wrows[0]).filter(k => k.endsWith(", baseline")).map(k => k.split(",")[0]);
    const variants = [["baseline", "chosen model", "--series-1"], ["weekly lags", "+ lags around 1 and 2 weeks", "--series-2"],
      ["weekly dummies", "hour-of-week dummies", "--series-3"]];
    const cats = wrows.flatMap(r => weeks.map(w => `${label(r.equation)} · ${w === "168 h" ? "1 week" : w === "336 h" ? "2 weeks" : w}`));
    legend($("#weekly-legend"), [...variants.map(([, text, c]) => [text, token(c), "bar"]),
      [`white-noise band ±${check.band.toFixed(3)}`, token("--grid"), "bar"]]);
    Plotly.react($("#weekly-chart"), variants.map(([key, text, c]) => ({ type: "bar", name: text, x: cats,
      y: wrows.flatMap(r => weeks.map(w => r[`${w}, ${key}`])), marker: { color: token(c) },
      hovertemplate: `${text}: %{y:.3f}<extra></extra>` })), {
      ...baseLayout(), barmode: "group", bargap: 0.3, bargroupgap: 0.08, hovermode: "x unified",
      xaxis: { ...axisStyle() }, yaxis: { ...axisStyle("Residual autocorrelation") },
      shapes: [{ type: "rect", xref: "paper", x0: 0, x1: 1, y0: -check.band, y1: check.band, fillcolor: token("--surface-2"),
        line: { width: 0 }, layer: "below" }],
    }, PLOT_CONFIG);
  }
  const qrows = (quarters || []).filter(r => r.zone === z && r.system === s);
  if (qrows.length) {
    const qs = Object.keys(qrows[0]).filter(k => /^Q\d$/.test(k));
    $("#quarter-table").replaceChildren(table(["Equation", "Lag", ...qs],
      qrows.map(r => [label(r.equation), r.lag === "168 h" ? "1 week" : r.lag === "336 h" ? "2 weeks" : r.lag,
        ...qs.map(q => r[q].toFixed(3))])));
  }
  const vrows = (variance || []).filter(r => r.zone === z && r.system === s);
  $("#variance-table").replaceChildren(table(["Equation", "ARCH-LM", "p", "Kurtosis"],
    vrows.map(r => [label(r.equation), r.arch_lm.toFixed(0), fmtP(r.arch_p), r.kurtosis.toFixed(1)])));
  $("#stability-tiles").replaceChildren(...checks.map(r => el("div", { class: "tile" },
    el("div", { class: "tile-label", text: `${r.zone} · ${label(r.system)}` }),
    el("div", { class: "tile-value", text: r.modulus.toFixed(3) }),
    el("div", { class: "tile-note", text: r.modulus < 1 ? "stable" : "not stable" }))));

  const lm = checks.map(r => r.robust_lm);
  const day = `largest ${f.maxDay.toFixed(3)}, band ±${checks[0].band.toFixed(3)}`;
  $("#res-summary").replaceChildren(el("b", { text: "Summary. " }),
    `The robust LM test rejects in ${f.rejects} of ${checks.length} models (${Math.min(...lm).toFixed(0)}–`
    + `${Math.max(...lm).toFixed(0)}, critical value ${checks[0].lm_crit_5.toFixed(0)}). `
    + (f.maxDay < checks[0].band ? `Within a day no single residual correlation leaves the white-noise band (${day}). `
      : `Within a day the residual correlations reach the white-noise band (${day}). `)
    + `The largest correlation left is weekly, ${f.week}. `
    + (f.modulus < 1 ? `All models are stable (largest modulus ${f.modulus.toFixed(3)}).` : "Some models are not stable."));
}

/* ---------- VARX results ---------- */
const RESULTS = SITE.results;
const DASHES = ["dot", "dashdot", "longdash", "dash"];  // robustness lines, in the order of the structures
const FOREST_HOURS = [0, 1, 3, 6, 12, 24];
const SVG_NS = "http://www.w3.org/2000/svg";
const resultState = { structure: "chosen", model: 0, robust: false, hour: 0, shock: 0, shared: true, view: "0" };

function structures() {  // lag structures in the order of robustness_structures.csv: "chosen", then the robustness ones
  return RESULTS.structures ? Object.keys(RESULTS.structures[0]).filter(k => !["zone", "system"].includes(k)) : ["chosen"];
}

function otherOrders() {  // the other Cholesky orders of the varx step (main.py's other_orders), each with its own band
  return Object.keys(RESULTS.irf?.[0]?.orders || {});
}

function structureName(s) {
  return s === "chosen" ? "Chosen model" : s[0].toUpperCase() + s.slice(1);
}

function outside(r, h) {  // the band of an impulse response excludes zero at hour h
  return r.lower[h] > 0 || r.upper[h] < 0;
}

function resultModels() {  // [{zone, system, p, T, regressors, number, name, eqs: [equation rows in Cholesky order]}]
  return (RESULTS.models || []).map((m, i) => ({ ...m, number: i + 1, name: `${m.zone} · ${label(m.system)}`,
    eqs: (RESULTS.equations || []).filter(e => e.zone === m.zone && e.system === m.system).sort((a, b) => a.position - b.position) }));
}

function modelOf(ms, row) {  // the model a result row belongs to
  return ms.find(m => m.zone === row.zone && m.system === row.system);
}

function irfOf(m, response, shock) {
  return (RESULTS.irf || []).find(r => r.zone === m.zone && r.system === m.system && r.response === response && r.shock === shock);
}

function grangerOf(m) {
  return (RESULTS.granger || []).filter(r => r.zone === m.zone && r.system === m.system);
}

function modelTag(m) {  // a model's number in its zone colour, then its name: the same mark everywhere on the page
  return el("span", { class: "model-tag", style: `--c:${zoneColor(m.zone)}` },
    el("span", { class: "model-num", text: String(m.number) }), m.name);
}

function roleName(id, system) {  // "Spread" for the model's own spread, else the variable's name
  return id === system ? "Spread" : label(id);
}

function positionName(ms, j) {  // the variable in Cholesky position j: its name if every model has it, else "Spread"
  return ms.every(m => m.eqs[j].variable === ms[0].eqs[j].variable) ? label(ms[0].eqs[j].variable) : "Spread";
}

function lowerFirst(text) {  // "Wind forecast error" -> "wind forecast error"; "ID-BAL spread" stays
  return /^[A-Z][a-z]/.test(text) ? text[0].toLowerCase() + text.slice(1) : text;
}

function size(v) {
  return Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(1);
}

function signed(x, digits = 2) {
  return `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x).toFixed(digits)}`;
}

function bandText(r, h) {
  return `${signed(r.lower[h])} to ${signed(r.upper[h])}`;
}

function laterHours(r) {  // the hours after the shock where the band excludes zero
  return r.estimate.map((_, h) => h).filter(h => h > 0 && outside(r, h));
}

function halfLife(r) {  // the first hour where the response is below half of its first value (-1: never)
  return r.estimate.findIndex(v => Math.abs(v) < 0.5 * Math.abs(r.estimate[0]));
}

function horizon() {
  return RESULTS.irf ? RESULTS.irf[0].estimate.length - 1 : 0;
}

function bullet(lead, text) {
  return el("li", {}, el("b", { text: `${lead} ` }), text);
}

function seg(items, current, onPick, aria) {
  return el("div", { class: "seg", role: "group", "aria-label": aria }, ...items.map(([value, text]) =>
    el("button", { type: "button", "aria-pressed": String(value === current), text, onclick: () => onPick(value) })));
}

function rangeText(values, digits = 2) {
  const lo = Math.min(...values), hi = Math.max(...values);
  return lo.toFixed(digits) === hi.toFixed(digits) ? lo.toFixed(digits) : `${lo.toFixed(digits)}–${hi.toFixed(digits)}`;
}

function renderFit(ms) {
  $("#models-table").replaceChildren(table(["Model", "Lags", ...ms[0].eqs.map((_, j) => positionName(ms, j))],
    ms.map(m => [modelTag(m), String(m.p), ...m.eqs.map(e => e.r2.toFixed(2))])));
  const pairs = RESULTS.correlations || [];
  const pairKey = (c, m) => `${roleName(c.a, m.system)} / ${roleName(c.b, m.system)}`;
  const keys = [...new Set(ms.flatMap(m => pairs.filter(c => c.zone === m.zone && c.system === m.system).map(c => pairKey(c, m))))];
  $("#corr-table").replaceChildren(table(["Model", ...keys], ms.map(m => [modelTag(m),
    ...keys.map(k => { const c = pairs.find(x => x.zone === m.zone && x.system === m.system && pairKey(x, m) === k);
      return c ? signed(c.corr) : "–"; })])));
}

function pBand(p) {  // ordinal shading of a p-value
  return p < 0.01 ? 0.5 : p < 0.05 ? 0.3 : p < 0.10 ? 0.12 : 0;
}

function renderGranger(ms) {
  const rows = RESULTS.granger;
  if (!rows) { missing($("#granger-table"), "varx"); return; }
  const s = resultState.structure;
  const pOf = r => s === "chosen" ? r.p : r[`p_${s}`];
  $("#granger-filters").replaceChildren(el("span", { class: "filters-label", text: "Lag structure" }),
    seg(structures().map(x => [x, structureName(x)]), s, v => { resultState.structure = v; renderGranger(ms); }, "Lag structure"));
  const key = r => `${roleName(r.cause, r.system)} → ${roleName(r.effect, r.system)}`;
  const keys = [...new Set(rows.map(key))];
  const blue = token("--series-1");
  const tbl = table(["Cause → effect", ...ms.map(modelTag)], keys.map(k => [k, ...ms.map(m => {
    const r = rows.find(x => x.zone === m.zone && x.system === m.system && key(x) === k);
    if (!r) return "–";
    const p = pOf(r);
    const differs = s !== "chosen" && (p < 0.05) !== (r.p < 0.05);
    const cell = el("span", { class: `pcell${p < 0.05 ? " sig" : ""}${differs ? " differs" : ""}`,
      style: `background:${rgba(blue, pBand(p))}`, title: `W = ${r.W.toFixed(1)}, df ${r.df}; chosen model p = ${r.p.toFixed(3)}`,
      text: `${p.toFixed(3)}${differs ? " ◆" : ""}` });
    return cell;
  })]));
  tbl.classList.add("heat");
  $("#granger-table").replaceChildren(tbl);
  legend($("#granger-legend"), [["p < 0.01", rgba(blue, 0.5), "bar"], ["p < 0.05 (bold)", rgba(blue, 0.3), "bar"],
    ["p < 0.10", rgba(blue, 0.12), "bar"], ["◆ differs from the chosen model", "transparent", "none"]]);
}

function irfChart(box, r, unit, { range = null, robust = false, order = null } = {}) {  // one response and its band;
  const hours = r.estimate.map((_, h) => h);  // optionally the other lag structures (grey) and another Cholesky order (green)
  const color = zoneColor(r.zone);
  const traces = [
    { type: "scatter", mode: "lines", x: hours, y: r.upper, line: { width: 0 }, hoverinfo: "skip" },
    { type: "scatter", mode: "lines", x: hours, y: r.lower, line: { width: 0 }, fill: "tonexty",
      fillcolor: rgba(color, 0.18), hoverinfo: "skip" },
  ];
  if (robust) {
    for (const [i, name] of structures().slice(1).entries()) {
      if (!r.robust[name]) continue;
      traces.push({ type: "scatter", mode: "lines", x: hours, y: r.robust[name],
        line: { color: token("--text-secondary"), width: 1, dash: DASHES[i % DASHES.length] },
        hovertemplate: `${name}: %{y:.2f}<extra></extra>` });
    }
  }
  if (order && r.orders?.[order]) {
    traces.push({ type: "scatter", mode: "lines", x: hours, y: r.orders[order].estimate,
      line: { color: token("--series-3"), width: 1.5 }, hovertemplate: `${order}: %{y:.2f}<extra></extra>` });
  }
  traces.push({ type: "scatter", mode: "lines", x: hours, y: r.estimate, line: { color, width: 2 },
    customdata: hours.map(h => [r.lower[h], r.upper[h]]),
    hovertemplate: `%{y:.2f} ${unit} [%{customdata[0]:.2f}, %{customdata[1]:.2f}]<extra></extra>` });
  Plotly.react(box, traces, {
    ...baseLayout(), margin: { l: 48, r: 10, t: 6, b: 34 }, hovermode: "x unified",
    xaxis: { ...axisStyle("Hours after the shock"), dtick: 12, zeroline: false, range: [0, hours.at(-1)],
      title: { text: "Hours after the shock", font: { size: 11, color: token("--text-muted") } } },
    yaxis: { ...axisStyle(unit), zeroline: true, zerolinecolor: token("--text-muted"), ...(range ? { range } : {}) },
  }, { ...PLOT_CONFIG, displayModeBar: false });
}

/* Granger map: the model's variables as boxes, one arrow per Granger test, drawn by its p-value */
function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "text") node.textContent = value;
    else node.setAttribute(key, value);
  }
  for (const child of children) if (child != null) node.append(child);
  return node;
}

function pLevel(p) {
  return p < 0.05 ? "sig" : p < 0.10 ? "weak" : "none";
}

function mapLegend(box) {
  legend(box, [["p < 0.05", token("--text-primary")], ["p < 0.10", token("--text-secondary"), "dashed"],
    ["not significant", token("--text-muted"), "dashed"], ["numbers: bootstrap p-values", "transparent", "none"]]);
  return box;
}

function grangerMap(m, uid) {
  const W = 420, H = 226, hw = 76, hh = 17, K = m.eqs.length;
  const pos = Object.fromEntries(m.eqs.map((e, j) => {  // on an ellipse: the forecast errors on top, the spread below
    const a = (210 + j * 360 / K) * Math.PI / 180;
    return [e.variable, [W / 2 + 113 * Math.cos(a), 104 + 96 * Math.sin(a)]];
  }));
  const defs = svg("defs", {}, ...["sig", "weak", "none"].map(k => svg("marker", { id: `${uid}-${k}`, viewBox: "0 0 10 10",
    refX: "9", refY: "5", markerWidth: "9", markerHeight: "9", markerUnits: "userSpaceOnUse", orient: "auto" },
    svg("path", { d: "M0,0 L10,5 L0,10 z", class: `gm-head ${k}` }))));
  const edges = grangerOf(m).filter(r => pos[r.cause] && pos[r.effect]).map(r => {
    const [ax, ay] = pos[r.cause], [bx, by] = pos[r.effect];
    const len = Math.hypot(bx - ax, by - ay), ux = (bx - ax) / len, uy = (by - ay) / len, nx = -uy, ny = ux;
    const cut = Math.min(Math.abs(ux) > 1e-9 ? hw / Math.abs(ux) : Infinity, Math.abs(uy) > 1e-9 ? hh / Math.abs(uy) : Infinity) + 5;
    const [x1, y1, x2, y2] = [ax + ux * cut + nx * 7, ay + uy * cut + ny * 7, bx - ux * cut + nx * 7, by - uy * cut + ny * 7];
    const k = pLevel(r.p);
    return svg("g", {},
      svg("title", { text: `${roleName(r.cause, m.system)} → ${roleName(r.effect, m.system)}: p = ${r.p.toFixed(3)} (W = ${r.W.toFixed(1)}, ${r.df} df)` }),
      svg("line", { x1, y1, x2, y2, class: `gm-edge ${k}`, "marker-end": `url(#${uid}-${k})` }),
      svg("line", { x1, y1, x2, y2, class: "gm-hit" }),
      svg("text", { x: (x1 + x2) / 2 + nx * 17, y: (y1 + y2) / 2 + ny * 17, class: `gm-p ${k}`, text: r.p.toFixed(3) }));
  });
  const nodes = m.eqs.map(e => {
    const [x, y] = pos[e.variable];
    return svg("g", { class: `gm-node${e.variable === m.system ? " own" : ""}` },
      svg("rect", { x: x - hw, y: y - hh, width: 2 * hw, height: 2 * hh, rx: 8 }),
      svg("text", { x, y, text: label(e.variable) }));
  });
  return svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "gmap", role: "img", "aria-label": `Granger map of ${m.name}`,
    style: `--c:${zoneColor(m.zone)}` }, defs, ...edges, ...nodes);
}

/* Model by model */
function renderPicker(ms) {
  $("#model-picker").replaceChildren(...ms.map((m, i) => {
    const spread = m.eqs.find(e => e.variable === m.system);
    const tests = grangerOf(m);
    const row = (name, value, quiet = false) => el("span", { class: "mc-row" }, el("span", { text: name }),
      el("b", { class: quiet ? "quiet" : "", text: value }));
    return el("button", { type: "button", class: "model-card", style: `--c:${zoneColor(m.zone)}`,
      "aria-pressed": String(i === resultState.model),
      onclick: () => { resultState.model = i; renderPicker(ms); renderPanel(ms); } },
      el("span", { class: "mc-head" }, modelTag(m)),
      row("Significant Granger tests (5 %)", `${tests.filter(r => r.p < 0.05).length} of ${tests.length}`),
      ...m.eqs.filter(e => e !== spread).map(e => {
        const r = irfOf(m, m.system, e.variable);
        return r ? row(`${label(e.variable)} shock → spread`, `${signed(r.estimate[0], 1)} ${spread.unit}`, !outside(r, 0)) : null;
      }),
      row("R², spread equation", spread.r2.toFixed(2)));
  }));
}

function modelAnalysis(m) {  // facts computed from the model's results
  const H = horizon();
  const spread = m.eqs.find(e => e.variable === m.system);
  const errors = m.eqs.filter(e => e !== spread);
  const items = [bullet("Fit.", `R² is ${spread.r2.toFixed(2)} for the spread, `
    + errors.map(e => `${e.r2.toFixed(2)} for the ${lowerFirst(label(e.variable))}`).join(" and ") + ".")];

  const robust = structures().slice(1);
  const tests = grangerOf(m);
  const name = r => `${roleName(r.cause, m.system)} → ${roleName(r.effect, m.system)}`;
  const sig = tests.filter(r => r.p < 0.05), weak = tests.filter(r => r.p >= 0.05 && r.p < 0.10);
  const holds = r => robust.filter(l => r[`p_${l}`] < 0.05).length;
  const only = tests.filter(r => r.p >= 0.05 && robust.some(l => r[`p_${l}`] < 0.05));
  items.push(bullet("Granger causality.", (sig.length ? `Significant at 5 %: ${sig.map(r => `${name(r)} (p = ${r.p.toFixed(3)}, `
      + `also in ${holds(r)} of ${robust.length} other lag structures)`).join("; ")}. ` : "Nothing is significant at 5 %. ")
    + (weak.length ? `Only at 10 %: ${weak.map(r => `${name(r)} (p = ${r.p.toFixed(3)})`).join("; ")}. ` : "")
    + `Not significant: ${tests.length - sig.length - weak.length} of ${tests.length}.`
    + (only.length ? ` Significant only with other lags: ${only.map(r => `${name(r)} `
      + `(${robust.filter(l => r[`p_${l}`] < 0.05).join(", ")})`).join("; ")}.` : "")));

  for (const e of errors) {
    const r = irfOf(m, m.system, e.variable);
    if (!r) continue;
    const later = laterHours(r);
    items.push(bullet(`${label(e.variable)} shock (1 s.d. = ${size(e.shock_sd)} ${e.unit}).`,
      `Same hour: ${signed(r.estimate[0])} ${spread.unit} (band ${bandText(r, 0)}${outside(r, 0) ? "" : ", includes zero"}), `
      + `or ${signed(100 * r.estimate[0] / e.shock_sd)} per 100 ${e.unit}. `
      + (later.length ? `Later, the band excludes zero in ${later.length} of ${H} hours, last at hour ${Math.max(...later)}.`
        : "Later, the band includes zero in every hour.")));
  }

  const own = irfOf(m, m.system, m.system);
  if (own) {
    const half = halfLife(own), later = laterHours(own);
    items.push(bullet(`Spread shock (1 s.d. = ${size(spread.shock_sd)} ${spread.unit}).`,
      (half < 0 ? `Stays above half its first response for all ${H} hours. ` : `Falls below half its first response after ${half} h. `)
      + (later.length ? `The band last excludes zero at hour ${Math.max(...later)}.` : "The band includes zero from hour 1 on.")));
  }

  const [a, b] = errors;
  const cross = a && b && irfOf(m, b.variable, a.variable);
  if (cross) {
    const peak = cross.estimate.reduce((best, v, h) => Math.abs(v) > Math.abs(cross.estimate[best]) ? h : best, 0);
    items.push(bullet("Between the forecast errors.", `A ${lowerFirst(label(a.variable))} shock moves the `
      + `${lowerFirst(label(b.variable))} by ${signed(cross.estimate[0])} ${b.unit} in the same hour (band ${bandText(cross, 0)}), `
      + `and by at most ${signed(cross.estimate[peak])} ${b.unit} (hour ${peak}${outside(cross, peak) ? "" : ", band includes zero"}).`));
  }

  const inside = (RESULTS.irf_robustness || []).filter(r => r.zone === m.zone && r.system === m.system
    && r.response === m.system && r.shock !== m.system);
  if (inside.length) {
    const worst = inside.reduce((x, y) => y.hours_inside < x.hours_inside ? y : x);
    items.push(bullet("Other lag structures.", `The spread's responses to the forecast-error shocks stay inside this `
      + `model's band in at least ${worst.hours_inside} of ${worst.hours} hours (lowest: ${worst.structure}, `
      + `${lowerFirst(label(worst.shock))} shock).`));
  }
  return items;
}

function renderPanel(ms) {
  const m = ms[resultState.model];
  const spread = m.eqs.find(e => e.variable === m.system);
  const panel = $("#model-panel");
  panel.style.setProperty("--c", zoneColor(m.zone));
  const pairs = (RESULTS.correlations || []).filter(c => c.zone === m.zone && c.system === m.system);
  const charts = [];
  const grid = el("div", { class: "irf-grid" });
  for (const resp of [spread, ...m.eqs.filter(e => e !== spread)]) {  // the spread's responses first
    grid.append(el("div", { class: "grid-row-head", text: `Response of the ${lowerFirst(label(resp.variable))} (${resp.unit})` }));
    for (const e of m.eqs) {
      const r = irfOf(m, resp.variable, e.variable);
      const box = el("div", { class: "chart chart-irf" });
      grid.append(el("div", { class: `card irf-card${resp === spread ? " focus" : ""}` },
        el("div", { class: "irf-title", text: `${label(e.variable)} shock` }),
        el("div", { class: "irf-sub", text: `1 s.d. = ${size(e.shock_sd)} ${e.unit}` }), box));
      if (r) charts.push([box, r, resp.unit]);
    }
  }
  const irfLegend = el("div", { class: "legend-row" });
  const order = otherOrders()[0];
  legend(irfLegend, [["response", zoneColor(m.zone)], ["95 % bootstrap band", rgba(zoneColor(m.zone), 0.25), "bar"],
    ...(order ? [[order, token("--series-3")]] : []),
    ...(resultState.robust ? structures().slice(1).map(n => [n, token("--text-secondary"), "dashed"]) : [])]);
  panel.replaceChildren(
    el("div", { class: "panel-head" },
      el("h3", { class: "panel-title" }, modelTag(m)),
      el("div", { class: "panel-meta", text: `Model ${m.number} of ${ms.length} · ${m.p} lags · `
        + `${m.T.toLocaleString("en-GB")} hours · ${m.regressors} regressors per equation` })),
    el("div", { class: "panel-top" },
      el("div", { class: "panel-col" },
        el("h4", { class: "card-title", text: "Granger map" }), grangerMap(m, `panel-${m.number}`),
        mapLegend(el("div", { class: "legend-row" })),
        el("h4", { class: "card-title", text: "Equations" }),
        table(["Equation", "R²", "Shock (1 s.d.)"], m.eqs.map(e => [label(e.variable), e.r2.toFixed(2), `${size(e.shock_sd)} ${e.unit}`])),
        table(["Same-hour residual correlation", ""], pairs.map(c => [`${label(c.a)} / ${label(c.b)}`, signed(c.corr)]))),
      el("div", { class: "panel-col" },
        el("h4", { class: "card-title", text: "Main results" }), el("ul", { class: "analysis" }, ...modelAnalysis(m)))),
    el("div", { class: "panel-irf-head" },
      el("h4", { class: "card-title", text: "Impulse responses" }),
      seg([[false, "Chosen lags"], [true, "+ other lag structures"]], resultState.robust,
        v => { resultState.robust = v; renderPanel(ms); }, "Lines shown")),
    irfLegend, grid);
  for (const [box, r, unit] of charts) irfChart(box, r, unit, { robust: resultState.robust, order });
}

/* Compare the models */
function renderForest(ms) {  // the spread's response at one hour, model by model, one chart per shock
  const h = resultState.hour;
  const unit = ms[0].eqs.find(e => e.variable === ms[0].system).unit;
  $("#forest-filters").replaceChildren(el("span", { class: "filters-label", text: "Hour after the shock" }),
    seg(FOREST_HOURS.filter(x => x <= horizon()).map(x => [x, String(x)]), h, v => { resultState.hour = v; renderForest(ms); },
      "Hour after the shock"));
  legend($("#forest-legend"), [...SITE.zones.map(z => [z, zoneColor(z), "dot"]),
    ["filled: band excludes zero", token("--text-secondary"), "dot"], ["hollow: band includes zero", token("--text-secondary"), "ring"]]);
  const cells = ms[0].eqs.map((_, j) => {
    const box = el("div", { class: "chart chart-forest" });
    return [el("div", { class: "card irf-card" }, el("div", { class: "irf-title", text: `${positionName(ms, j)} shock` }),
      el("div", { class: "irf-sub", text: `Spread at hour ${h} (${unit}), 95 % band` }), box), box, j];
  });
  $("#forest").replaceChildren(...cells.map(c => c[0]));
  for (const [, box, j] of cells) {
    const traces = SITE.zones.map(z => {
      const rows = ms.filter(m => m.zone === z).map(m => [m, irfOf(m, m.system, m.eqs[j].variable)]).filter(x => x[1]);
      const color = zoneColor(z);
      return { type: "scatter", mode: "markers", y: rows.map(([m]) => m.name), x: rows.map(([, r]) => r.estimate[h]),
        error_x: { type: "data", symmetric: false, array: rows.map(([, r]) => r.upper[h] - r.estimate[h]),
          arrayminus: rows.map(([, r]) => r.estimate[h] - r.lower[h]), color, thickness: 2, width: 0 },
        marker: { size: 11, color: rows.map(([, r]) => outside(r, h) ? color : token("--surface-1")), line: { color, width: 2 } },
        customdata: rows.map(([m, r]) => [r.lower[h], r.upper[h], `${size(m.eqs[j].shock_sd)} ${m.eqs[j].unit}`]),
        hovertemplate: `%{y}<br>%{x:.2f} ${unit} [%{customdata[0]:.2f}, %{customdata[1]:.2f}]<br>1 s.d. shock: %{customdata[2]}<extra></extra>` };
    });
    Plotly.react(box, traces, { ...baseLayout(), margin: { l: 10, r: 16, t: 6, b: 40 }, hovermode: "closest",
      xaxis: { ...axisStyle(unit), zeroline: true, zerolinecolor: token("--text-muted") },
      yaxis: { ...axisStyle(), automargin: true, categoryorder: "array", categoryarray: ms.map(m => m.name).reverse() },
    }, { ...PLOT_CONFIG, displayModeBar: false });
  }
}

function renderWhole(ms) {  // the spread's whole response to one shock, model by model, also under the other order
  const j = resultState.shock;
  const unit = ms[0].eqs.find(e => e.variable === ms[0].system).unit;
  const order = otherOrders()[0];
  $("#compare-filters").replaceChildren(el("span", { class: "filters-label", text: "Shock" }),
    seg(ms[0].eqs.map((_, i) => [i, `${positionName(ms, i)} shock`]), j, v => { resultState.shock = v; renderWhole(ms); }, "Shock"),
    seg([[true, "Same scale"], [false, "Own scale"]], resultState.shared, v => { resultState.shared = v; renderWhole(ms); }, "Scale"));
  legend($("#compare-legend"), [...SITE.zones.map(z => [`response, ${z}`, zoneColor(z)]),
    ["95 % bootstrap band", rgba(token("--text-muted"), 0.3), "bar"], ...(order ? [[order, token("--series-3")]] : [])]);
  const rows = ms.map(m => [m, irfOf(m, m.system, m.eqs[j].variable)]);
  const values = (r, k) => [...r[k], ...(order && r.orders?.[order] ? r.orders[order].estimate : [])];
  const lo = Math.min(...rows.flatMap(([, r]) => r ? values(r, "lower") : []));
  const hi = Math.max(...rows.flatMap(([, r]) => r ? values(r, "upper") : []));
  const range = resultState.shared ? [lo - 0.05 * (hi - lo), hi + 0.05 * (hi - lo)] : null;
  const cells = rows.map(([m, r]) => {
    const box = el("div", { class: "chart chart-irf" });
    const e = m.eqs[j];
    return [el("div", { class: "card irf-card zone-card", style: `--c:${zoneColor(m.zone)}` },
      el("div", { class: "irf-title" }, modelTag(m)),
      el("div", { class: "irf-sub", text: `${label(e.variable)} shock, 1 s.d. = ${size(e.shock_sd)} ${e.unit}` }), box), box, r];
  });
  $("#compare-grid").replaceChildren(...cells.map(c => c[0]));
  for (const [, box, r] of cells) if (r) irfChart(box, r, unit, { range, order });
}

function renderCompareSummary(ms) {  // facts computed across the models
  const H = horizon();
  const unit = ms[0].eqs.find(e => e.variable === ms[0].system).unit;
  const rows = RESULTS.granger || [];
  const key = r => `${roleName(r.cause, r.system)} → ${roleName(r.effect, r.system)}`;
  const counts = [...new Set(rows.map(key))].map(k => [k, rows.filter(r => key(r) === k && r.p < 0.05).map(r => modelOf(ms, r).number),
    rows.filter(r => key(r) === k).length]);
  const all = counts.filter(([, s, t]) => s.length === t).map(([k]) => k);
  const some = counts.filter(([, s, t]) => s.length && s.length < t).map(([k, s]) => `${k} (models ${s.join(", ")})`);
  const none = counts.filter(([, s]) => !s.length).map(([k]) => k);
  const items = [bullet("Granger causality at 5 %.", [all.length ? `In every model: ${all.join("; ")}.` : "",
    some.length ? `In some: ${some.join("; ")}.` : "", none.length ? `In none: ${none.join("; ")}.` : ""].filter(Boolean).join(" "))];

  for (const j of ms[0].eqs.keys()) {
    if (positionName(ms, j) === "Spread") continue;
    const rs = ms.map(m => [m, m.eqs[j], irfOf(m, m.system, m.eqs[j].variable)]).filter(x => x[2]);
    if (!rs.length) continue;
    const impact = x => x[2].estimate[0], per100 = x => 100 * x[2].estimate[0] / x[1].shock_sd;
    const pick = (f, larger) => rs.reduce((a, b) => (Math.abs(f(b)) > Math.abs(f(a))) === larger ? b : a);
    const span = (f, u) => `from ${signed(f(pick(f, false)))}${u} (${pick(f, false)[0].name}) to ${signed(f(pick(f, true)))}${u} (${pick(f, true)[0].name})`;
    items.push(bullet(`${positionName(ms, j)} shock, same hour.`, `The band excludes zero in ${rs.filter(x => outside(x[2], 0)).length} `
      + `of ${rs.length} models. The spread moves ${span(impact, ` ${unit}`)}; per 100 ${rs[0][1].unit}, ${span(per100, "")}.`));
  }

  const fe = ms.flatMap(m => m.eqs.filter(e => e.variable !== m.system).map(e => irfOf(m, m.system, e.variable))).filter(Boolean);
  const later = fe.flatMap(laterHours);
  if (fe.length) items.push(bullet("Later hours.", later.length
    ? `The bands exclude zero in ${later.length} of ${fe.length * H} response-hours `
      + `(${(100 * later.length / (fe.length * H)).toFixed(1)} %; about 5 % is expected by chance), never after hour ${Math.max(...later)}.`
    : "The bands include zero in every later hour."));

  const halves = ms.map(m => { const r = irfOf(m, m.system, m.system); return r ? [m, halfLife(r)] : null; }).filter(Boolean);
  if (halves.length) items.push(bullet("Spread shocks.", "Hours until the response halves: "
    + halves.map(([m, h]) => `${m.name} ${h < 0 ? `more than ${H}` : h}`).join(", ") + "."));
  items.push(bullet("Fit (R²).", ms[0].eqs.map((_, j) => `${positionName(ms, j)} ${rangeText(ms.map(m => m.eqs[j].r2))}`).join(", ") + "."));
  $("#compare-summary").replaceChildren(el("b", { text: "Summary" }), el("ul", { class: "analysis" }, ...items));
}

function renderCompare(ms) {
  $("#granger-maps").replaceChildren(...ms.map(m => el("div", { class: "card map-card zone-card", style: `--c:${zoneColor(m.zone)}` },
    el("div", { class: "irf-title" }, modelTag(m)), grangerMap(m, `compare-${m.number}`))));
  mapLegend($("#map-legend"));
  renderFit(ms);
  renderCompareSummary(ms);
}

function renderRobustness(ms) {
  const { irf_robustness: inside, granger } = RESULTS;
  if (!RESULTS.structures) { missing($("#structures-table"), "varx"); return; }
  const labels = structures();
  $("#structures-table").replaceChildren(table(["Model", ...labels.map(structureName)],
    RESULTS.structures.map(r => [modelTag(modelOf(ms, r)), ...labels.map(l => r[l])])));
  const robust = labels.slice(1);
  if (inside) {
    const keys = [...new Set(inside.map(r => `${r.zone}|${r.system}|${r.shock}`))];
    $("#irf-robust-table").replaceChildren(table(["Model", "Shock", ...robust.map(structureName)], keys.map(k => {
      const [zone, system, shock] = k.split("|");
      return [modelTag(modelOf(ms, { zone, system })), roleName(shock, system), ...robust.map(l => {
        const r = inside.find(x => x.zone === zone && x.system === system && x.shock === shock && x.structure === l);
        return r ? el("span", { class: r.hours_inside === r.hours ? "full" : "", text: `${r.hours_inside} of ${r.hours}` }) : "–";
      })];
    })));
  }
  const changed = (granger || []).filter(r => robust.some(l => (r[`p_${l}`] < 0.05) !== (r.p < 0.05)));
  $("#granger-changes").replaceChildren(changed.length ? table(["Model", "Cause → effect", ...labels.map(structureName)],
    changed.map(r => [modelTag(modelOf(ms, r)), `${roleName(r.cause, r.system)} → ${roleName(r.effect, r.system)}`,
      ...[r.p, ...robust.map(l => r[`p_${l}`])].map(p => el("span", { class: p < 0.05 ? "sig" : "", text: p.toFixed(3) }))]))
    : el("p", { class: "note", text: "No Granger decision changes with the lag structure." }));
  const fe = (inside || []).filter(r => r.shock !== r.system);
  const minBy = l => Math.min(...fe.filter(r => r.structure === l).map(r => r.hours_inside));
  $("#robust-summary").replaceChildren(el("b", { text: "Summary. " }),
    `${(granger || []).length - changed.length} of ${(granger || []).length} Granger decisions are the same under every lag `
    + "structure. " + (fe.length ? "The spread responses to forecast-error shocks stay inside the chosen model's band in at least "
      + robust.map(l => `${minBy(l)} (${l})`).join(", ") + ` of ${fe[0].hours} hours.` : ""));
}

/* The simple view at the top: how to read the numbers, what we expect, what came out */
function pShade(p) {  // the opacity of a p-value's shading: link (< 0.05), weak (< 0.10), no evidence
  return p < 0.05 ? 0.3 : p < 0.10 ? 0.12 : 0;
}

function ticks(values) {  // labels under a scale: [[text, % from the left]]
  return el("div", { class: "scale-ticks" }, ...values.map(([text, at]) => el("span", { style: `left:${at}%`, text })));
}

function pScale() {  // what a p-value means, along a log scale from 0.001 to 1
  const x = p => 100 * (Math.log10(p) + 3) / 3;
  const blue = token("--series-1");
  const zones = [[0.001, 0.05, "significant"], [0.05, 0.10, "weak"], [0.10, 1, "not significant"]];
  const at = (a, b) => `left:${x(a)}%;width:${x(b) - x(a)}%`;
  return el("div", { class: "scale" },
    el("div", { class: "scale-names" }, ...zones.map(([a, b, name]) => el("span", { style: at(a, b), text: name }))),
    el("div", { class: "scale-track" }, ...zones.map(([a, b]) => el("span", {
      style: `${at(a, b)};background:${pShade(a) ? rgba(blue, pShade(a)) : token("--surface-2")}` }))),
    ticks([0.001, 0.01, 0.05, 0.1, 1].map(t => [String(t), x(t)])));
}

function bandSketch() {  // a response with its band, one clear of zero and one across it (a sketch, not data)
  const x = v => 50 + 45 * v;
  const rows = [["significant", -0.6, -0.85, -0.35], ["not significant", 0.1, -0.3, 0.5]];
  return el("div", { class: "sketch" }, ...rows.map(([name, est, lo, hi]) => el("div", { class: "sketch-row" },
    el("span", { class: "sketch-name", text: name }),
    el("span", { class: "sketch-track" }, el("span", { class: "sketch-band", style: `left:${x(lo)}%;width:${x(hi) - x(lo)}%` }),
      el("span", { class: "sketch-dot", style: `left:${x(est)}%` })))),
    el("div", { class: "sketch-row axis" }, el("span"), ticks([["spread falls", 0], ["0", 50], ["spread rises", 100]])));
}

function r2Strip(ms) {  // every equation's R²: one row per variable, one dot per model
  const vars = unique(ms.flatMap(m => m.eqs.map(e => e.variable)));
  const box = el("div", { class: "strip" }, ...vars.map(v => el("div", { class: "strip-row" },
    el("span", { class: "strip-name", text: label(v) }),
    el("span", { class: "strip-track" }, ...ms.flatMap(m => m.eqs.filter(e => e.variable === v).map(e => el("span", {
      class: "strip-dot", title: `${m.name}: R² ${e.r2.toFixed(2)}`, style: `left:${100 * e.r2}%;--c:${zoneColor(m.zone)}` })))))),
    el("div", { class: "strip-row axis" }, el("span"), ticks([["0", 0], ["0.5", 50], ["1", 100]])));
  const keys = el("div", { class: "legend-row" });
  legend(keys, SITE.zones.map(z => [z, zoneColor(z), "dot"]));
  return el("div", {}, box, keys);
}

function renderReading(ms) {
  $("#read-p").replaceChildren(pScale());
  $("#read-irf").replaceChildren(bandSketch());
  $("#read-r2").replaceChildren(r2Strip(ms));
}

function renderExpected(ms) {  // the hypothesis: the sign of each spread's response to a positive forecast error
  const exp = SITE.expected || {};
  const errors = Object.keys(exp);
  if (!errors.length) {
    $("#expect-table").replaceChildren(el("p", { class: "note", text: "No expected signs: set EXPECTED_SIGNS in main.py." }));
    return;
  }
  const spreads = unique(ms.map(m => m.system));
  const arrow = s => s < 0 ? "↓ falls" : s > 0 ? "↑ rises" : "–";
  $("#expect-table").replaceChildren(table(["Forecast error", "Positive error", "System", "ID and BAL prices",
    ...spreads.map(label)], errors.map(error => {
    const signs = spreads.map(s => exp[error][s]);
    const short = signs.every(s => s < 0), long = signs.every(s => s > 0);  // all spreads down: the later prices go up
    return [label(error), `less ${lowerFirst(label(error)).replace(/ forecast error$/, "")} than forecast`,
      short ? "short" : long ? "long" : "–", short ? "up" : long ? "down" : "–", ...signs.map(arrow)];
  })));
}

function answerViews() {  // [key, button, in a sentence]: hour 0 and 1 of our order, hour 1 of each other order
  return [["0", "Hour 0", "same hour"], ["1", "Hour 1", "one hour later"],
    ...otherOrders().map(o => [o, `Hour 1, ${o}`, `one hour later with the ${o}`])];
}

function responseAt(r, view) {  // [estimate, lower, upper] of a response in one view, or null
  const src = view === "0" || view === "1" ? r : r.orders?.[view];
  const h = view === "0" ? 0 : 1;
  return src ? [src.estimate[h], src.lower[h], src.upper[h]] : null;
}

function renderAnswer(ms) {  // every link from a forecast error to a spread: its Granger p-value and its response
  const exp = SITE.expected || {};
  const blue = token("--series-1");
  const spreads = unique(ms.map(m => m.system));
  const errors = unique(ms.flatMap(m => m.eqs.map(e => e.variable).filter(v => v !== m.system)));
  const views = answerViews();
  if (!views.some(([key]) => key === resultState.view)) resultState.view = "0";
  const fitOf = (v, want) => !v || !(v[1] > 0 || v[2] < 0) ? "none" : want == null ? "clear" : Math.sign(v[0]) === want ? "match" : "opposite";
  const links = SITE.zones.flatMap(zone => errors.flatMap(error => spreads.map(spread => {
    const m = ms.find(x => x.zone === zone && x.system === spread);
    if (!m) return null;
    const r = irfOf(m, spread, error), want = (exp[error] || {})[spread];
    const at = Object.fromEntries(views.map(([key]) => { const v = r && responseAt(r, key); return [key, { v, fit: fitOf(v, want) }]; }));
    return { zone, error, spread, r, at, test: grangerOf(m).find(t => t.cause === error && t.effect === spread),
      eq: m.eqs.find(e => e.variable === error) };
  }))).filter(Boolean);

  const grid = (cell, sub) => table(["", ...spreads.map(label)], SITE.zones.flatMap(zone => errors.map(error => {
    const ls = links.filter(l => l.zone === zone && l.error === error);
    return [el("span", {}, el("b", { text: zone }), ` ${lowerFirst(label(error))}`, sub && ls[0] ? sub(ls[0]) : null),
      ...spreads.map(s => { const l = ls.find(x => x.spread === s); return l ? cell(l) : "–"; })];
  })));
  $("#answer-granger").replaceChildren(grid(l => l.test ? el("span", { class: `pcell${l.test.p < 0.05 ? " sig" : ""}`,
    style: `background:${rgba(blue, pShade(l.test.p))}`, title: `W = ${l.test.W.toFixed(1)}, ${l.test.df} lags`,
    text: l.test.p.toFixed(3) }) : "–"));
  const MARKS = { match: ["good", "✓"], opposite: ["critical", "✗"], none: ["neutral", ""], clear: ["neutral", ""] };
  $("#answer-hour").replaceChildren(seg(views.map(([key, text]) => [key, text]), resultState.view,
    v => { resultState.view = v; renderAnswer(ms); }, "Hour shown"));
  $("#answer-irf").replaceChildren(grid(l => {
    const { v, fit } = l.at[resultState.view];
    if (!v) return "–";
    const [status, mark] = MARKS[fit];
    return el("span", { class: `decision ${status}`, title: `95 % band ${signed(v[1])} to ${signed(v[2])}`,
      text: `${signed(v[0], Math.abs(v[0]) < 1 ? 2 : 1)} ${mark}`.trim() });
  }, l => el("span", { class: "row-sub", text: `1 s.d. = ${size(l.eq.shock_sd)} ${l.eq.unit}` })));
  legend($("#answer-granger-legend"), [["p < 0.05", rgba(blue, 0.3), "bar"], ["0.05 ≤ p < 0.10", rgba(blue, 0.12), "bar"],
    ["p ≥ 0.10", token("--surface-2"), "bar"]]);
  legend($("#answer-irf-legend"), [["✓ expected sign", token("--good"), "dot"], ["✗ opposite sign", token("--critical"), "dot"],
    ["grey: not significant", token("--text-muted"), "dot"]]);

  const name = l => `${l.zone} ${lowerFirst(label(l.error))} → ${label(l.spread)}`;
  const tested = links.filter(l => l.test), n = tested.length;
  const sig = tested.filter(l => l.test.p < 0.05), weak = tested.filter(l => l.test.p >= 0.05 && l.test.p < 0.10);
  const kept = tested.filter(l => l.test.p * n < 0.05), minP = Math.min(...tested.map(l => l.test.p));
  const items = [bullet("Granger causality.", `${sig.length} of ${n} links are significant at 5 %`
    + (sig.length ? `: ${listText(sig.map(name))}` : "") + "." + (weak.length ? ` ${weak.length} more at 10 %.` : "")
    + (!sig.length ? "" : kept.length ? ` With a Bonferroni correction for the ${n} tests, ${listText(kept.map(name))} stay significant.`
      : ` None survives a Bonferroni correction for the ${n} tests (smallest p × ${n} = ${(minP * n).toFixed(2)}).`))];

  for (const error of errors) {  // per forecast error: how many responses are significant, and with which sign, in each view
    const ls = links.filter(l => l.error === error);
    const part = ([key, , words]) => {
      const c = ls.filter(l => l.at[key].fit !== "none"), match = c.filter(l => l.at[key].fit === "match").length;
      const opposite = c.length - match;
      return `${words}, ${c.length} of ${ls.length} significant` + (!c.length ? "" : !opposite ? ", all with the expected sign"
        : !match ? ", all with the opposite sign" : `, ${match} with the expected sign and ${opposite} with the opposite`);
    };
    items.push(bullet(`${label(error)}.`, `${views.map(part).join("; ")}.`.replace(/^./, c => c.toUpperCase())));
  }

  const order = otherOrders()[0];
  const paired = links.filter(l => l.r?.orders?.[order]);
  if (paired.length) {  // the other order against the band of ours, from the hour after the shock on
    const H = horizon();
    const inside = paired.reduce((s, l) => s + l.r.orders[order].estimate.slice(1, H + 1)
      .filter((v, i) => v >= l.r.lower[i + 1] && v <= l.r.upper[i + 1]).length, 0);
    items.push(bullet("Ordering.", `With the ${order}, the response in the hour of the shock is zero by construction. From the `
      + `next hour on, it stays inside the band of our ordering in ${inside} of ${paired.length * H} cases.`));
  }
  $("#answer-summary").replaceChildren(el("b", { text: "Summary" }), el("ul", { class: "analysis" }, ...items));
}

function renderResults() {  // the first VARX: its model, its model tests, its results
  for (const img of document.querySelectorAll("#results img[data-math]")) img.src = versioned(SITE.math[img.dataset.math]);
  renderRoles();
  renderFilters();
  renderLags();
  renderResiduals();
  const ms = resultModels();
  if (!ms.length) {
    for (const id of ["#answer-granger", "#model-panel", "#granger-maps", "#structures-table"]) missing($(id), "varx");
    return;
  }
  renderExpected(ms);
  renderAnswer(ms);
  renderWhole(ms);
  renderRobustness(ms);
  renderReading(ms);  // the rest is folded under Details
  resultState.model = Math.min(resultState.model, ms.length - 1);
  renderPicker(ms);
  renderCompare(ms);
  renderGranger(ms);
  if ($("#results-detail").open) renderDetails(ms);
}

function renderDetails(ms) {  // the charts under Details, drawn once the fold is open (a hidden chart has no width)
  renderPanel(ms);
  renderForest(ms);
}

$("#results-detail").addEventListener("toggle", e => {
  if (e.target.open && state.section === "results" && resultModels().length) renderDetails(resultModels());
});

/* ---------- part 1: hypothesis ---------- */
const ERR = SITE.errors || {};
const SIGNS = [[1, "over-forecast", "--over"], [-1, "under-forecast", "--under"]];  // sign, name, colour token
const PERIODS = [["year", "Year"], ["quarter", "Quarter"], ["month", "Month"], ["week", "Week"]];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const RUN_BINS = [[1, 1, "1 h"], [2, 3, "2–3 h"], [4, 6, "4–6 h"], [7, 12, "7–12 h"], [13, 24, "13–24 h"],
  [25, 48, "1–2 days"], [49, Infinity, "over 2 days"]];  // run lengths (hours): from, to, name
const DAY_MS = 24 * HOUR_MS;
const ZONE_NAMES = { DK1: "West Denmark (Jutland and Funen)", DK2: "East Denmark (Zealand, Lolland-Falster and Bornholm)" };
// period: the window over time; at: a time inside the chosen period; view: what the hour-by-month map shows;
// units: the zone comparison in MW or as a % of the average hour
const hypState = { zone: null, error: null, period: "year", at: null, view: "mean", units: "pct" };

const unique = values => [...new Set(values)];
const mw = v => `${Math.round(v).toLocaleString("en-GB")} MW`;
const signedMw = v => `${Math.round(v) > 0 ? "+" : Math.round(v) < 0 ? "−" : ""}${mw(Math.abs(v))}`;
const pct = v => `${Math.round(100 * v)} %`;
const pct1 = v => `${(100 * v).toFixed(1)} %`;
const variable = id => SITE.variables.find(v => v.id === id);

function signName(sign) {
  return SIGNS.find(s => s[0] === sign)[1];
}

function signColor(sign) {
  return token(SIGNS.find(s => s[0] === sign)[2]);
}

function ofError(rows) {  // the rows of the error and zone shown
  return (rows || []).filter(r => r.zone === hypState.zone && r.error === hypState.error);
}

function isoWeek(monday) {  // [ISO year, ISO week number] of the week starting on this Monday (UTC ms)
  const thursday = new Date(monday + 3 * DAY_MS);
  const year = thursday.getUTCFullYear();
  return [year, Math.floor((thursday - Date.UTC(year, 0, 1)) / (7 * DAY_MS)) + 1];
}

function calendarPeriods(kind, first, last) {  // the quarters, months or ISO weeks (Monday-Sunday) from first to last, UTC
  const d = new Date(first);
  let from = kind === "week" ? Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() - (d.getUTCDay() + 6) % 7)
    : Date.UTC(d.getUTCFullYear(), d.getUTCMonth() - (kind === "quarter" ? d.getUTCMonth() % 3 : 0), 1);
  const day = ms => new Date(ms).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  const out = [];
  while (from <= last) {
    const s = new Date(from);
    const to = kind === "week" ? from + 7 * DAY_MS
      : Date.UTC(s.getUTCFullYear(), s.getUTCMonth() + (kind === "quarter" ? 3 : 1), 1);
    const [isoYear, week] = isoWeek(from);
    out.push({ from, to, label: kind === "quarter" ? `Q${s.getUTCMonth() / 3 + 1} ${s.getUTCFullYear()}`
      : kind === "month" ? s.toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" })
      : `Week ${week}, ${isoYear} · ${day(from)} – ${day(to - DAY_MS)}` });
    from = to;
  }
  return out;
}

function renderErrorFilters() {  // every section that shows one zone has its own zone and error choice (one shared state)
  const rows = ERR.summary;
  const pick = (key, value) => { hypState[key] = value; renderStep1(); };
  for (const box of document.querySelectorAll("#hypothesis .zone-choice")) {
    box.replaceChildren(
      el("span", { class: "filters-label", text: "Zone" }),
      seg(unique(rows.map(r => r.zone)).map(z => [z, z]), hypState.zone, v => pick("zone", v), "Zone"),
      el("span", { class: "filters-label", text: "Forecast error" }),
      seg(unique(rows.map(r => r.error)).map(e => [e, label(e)]), hypState.error, v => pick("error", v), "Forecast error"));
  }
  const markets = $("#fx-markets");  // the market-sequence grid: bidding zone only
  if (markets) {
    $("#fx-zone").replaceChildren(el("span", { class: "filters-label", text: "Bidding zone" }),
      seg(unique(rows.map(r => r.zone)).map(z => [z, z]), hypState.zone, v => pick("zone", v), "Bidding zone"));
    markets.dataset.zone = hypState.zone;
  }
}

function largeShare(s) {  // the share of hours with a large error
  return ofError(ERR.large).reduce((sum, r) => sum + r.hours, 0) / s.hours;
}

function renderErrorSources() {  // the forecast, the actual, their source and timing, per error; the zones and the period
  const errors = unique(ERR.summary.map(r => r.error));
  const zones = unique(ERR.summary.map(r => r.zone));
  const lists = errors.map(id => {
    const v = variable(id), [forecast, actual] = v.inputs.map(variable);
    const rows = [["Forecast", forecast?.meaning], ["Actual", actual?.meaning], ["Source", v.sources.join("; ")],
      ["Timing", forecast?.availability], ["Compared with the literature", v.deviation]].filter(([, text]) => text);
    return el("div", {}, el("h4", { class: "q-title", text: label(id) }),
      el("dl", {}, ...rows.flatMap(([name, text]) => [el("dt", { text: name }), el("dd", {}, longText(text))])),
      el("a", { href: `#data/${encodeURIComponent(id)}`, text: "More in the Data overview →" }));
  });
  $("#error-sources").replaceChildren(el("div", { class: "details" }, ...lists),
    el("p", { class: "note" }, `${zones.map(z => `${z}: ${ZONE_NAMES[z] || "bidding zone"}`).join(". ")}. `
      + "Hourly values; chart times in UTC, hours of the day in Copenhagen time."));
}

function sourceText(...ids) {  // "Source: Nord Pool": the organisations behind the variables shown
  const orgs = unique(ids.flatMap(id => variable(id)?.sources || []).map(s =>
    ["Nord Pool", "ENTSO-E", "Energinet"].find(org => s.includes(org)) || s.split(/ [—(:]/)[0]));
  return `Source: ${listText(orgs)}`;
}

function renderSourceLines() {  // under every chart of one zone and error
  for (const p of document.querySelectorAll("#hypothesis .q-source:not([id])")) p.textContent = sourceText(hypState.error);
}

function renderZoneCompare() {  // the same key numbers for every zone, per error; sizes in MW or as a % of the average hour
  const share = hypState.units === "pct";
  const zones = unique(ERR.summary.map(r => r.zone));
  $("#compare-units").replaceChildren(el("span", { class: "filters-label", text: "Unit" }),
    seg([["pct", "% of the average hour"], ["mw", "MW"]], hypState.units, v => { hypState.units = v; renderZoneCompare(); }, "Units"));
  const size = (r, v) => share ? 100 * v / r.actual_mean : v;
  const sizeText = (r, v, sign) => share ? `${sign && v > 0 ? "+" : ""}${size(r, v).toFixed(1).replace("-", "−")} %`
    : sign ? signedMw(v) : mw(v);
  const metrics = [  // name, value, text, bar colour (null: neutral)
    ["Yearly total", r => r.actual_total_twh, r => `${r.actual_total_twh.toFixed(1)} TWh`],
    ["Average hour", r => r.actual_mean, r => mw(r.actual_mean)],
    ["Median absolute error", r => size(r, r.median_abs), r => sizeText(r, r.median_abs)],
    ["Large-error threshold", r => size(r, r.large_threshold), r => sizeText(r, r.large_threshold)],
    ["Mean error", r => size(r, r.mean), r => sizeText(r, r.mean, true), r => signColor(Math.sign(r.mean) || 1)],
    ["Over-forecast hours", r => r.over_share, r => pct(r.over_share)],
    ["Same sign as the previous hour", r => r.same_sign_share, r => pct(r.same_sign_share)],
    ["Median run length", r => r.median_run_of_hour, r => `${r.median_run_of_hour} h`],
    ["Longest run", r => r.longest_run, r => `${r.longest_run} h`],
  ];
  const cards = unique(ERR.summary.map(r => r.error)).map(error => {
    const rows = zones.map(z => ERR.summary.find(r => r.zone === z && r.error === error));
    const tbl = table(["", ...zones], metrics.map(([name, value, text, color]) => {
      const top = Math.max(...rows.map(r => Math.abs(value(r))));
      return [name, ...rows.map(r => el("span", { class: "cmp" },
        el("span", { class: "cmp-track" }, el("span", { class: "cmp-bar", style: `width:${top ? 100 * Math.abs(value(r)) / top : 0}%;`
          + `background:${color ? color(r) : token("--axis")}` })), el("span", { class: "cmp-value", text: text(r) })))];
    }));
    tbl.classList.add("compare");
    return el("div", { class: "card q-card" }, el("h3", { class: "q-title", text: label(error) }), tbl);
  });
  $("#zone-compare").replaceChildren(...cards);
}

function renderErrorTiles(s) {
  const tiles = [
    ["Median absolute error", mw(s.median_abs), `${pct1(s.median_abs / s.actual_mean)} of the average hour`],
    ["Large-error threshold", `±${mw(s.large_threshold)}`, `top ${pct(largeShare(s))} of hours`],
    ["Over-forecast hours", pct(s.over_share), `mean error ${signedMw(s.mean)}`],
    ["Same sign as the previous hour", pct(s.same_sign_share), `median run ${s.median_run_of_hour} h`],
    ["Longest run", `${s.longest_run} h`, `${signName(s.longest_run_sign)}, from ${s.longest_run_start}`],
  ];
  $("#error-tiles").replaceChildren(...tiles.map(([name, value, note]) => el("div", { class: "tile" },
    el("div", { class: "tile-label", text: name }), el("div", { class: "tile-value", text: value }),
    el("div", { class: "tile-note", text: note }))));
}

/* the two time charts share the time window: the whole period, or a chosen quarter, month or week */
function timeWindow(series) {  // the periods of the chosen kind, the chosen one, the x range and an hour's position
  const n = Object.values(series.values)[0].length;
  const first = series.t0_ms, last = series.t0_ms + (n - 1) * series.step_ms;
  const periods = hypState.period === "year" ? [] : calendarPeriods(hypState.period, first, last);
  const index = Math.max(0, periods.findIndex(p => (hypState.at ?? first) >= p.from && (hypState.at ?? first) < p.to));
  return { periods, index, first, last, position: ms => Math.round((ms - first) / series.step_ms),
    range: periods.length ? [stamp(periods[index].from), stamp(periods[index].to - HOUR_MS)] : [stamp(first), stamp(last)] };
}

function periodControls(box, series, note = null, lead = []) {  // [lead], Show: year | quarter | month | week, which one
  const { periods, index } = timeWindow(series);
  const show = (period, time = hypState.at) => { Object.assign(hypState, { period, at: time }); renderTimeCharts(); };
  const step = (offset, text, name) => el("button", { type: "button", class: "step", text, "aria-label": name,
    ...(periods[index + offset] ? {} : { disabled: "" }), onclick: () => show(hypState.period, periods[index + offset].from) });
  box.replaceChildren(...lead, el("span", { class: "filters-label", text: "Period" }),
    seg(PERIODS, hypState.period, v => show(v), "Time window"),
    ...(periods.length ? [el("span", { class: "period-picker" }, step(-1, "‹", "Previous"),
      el("select", { class: "select", "aria-label": "Period", onchange: event => show(hypState.period, Number(event.target.value)) },
        ...periods.map((p, i) => el("option", { value: String(p.from), ...(i === index ? { selected: "" } : {}),
          text: note ? `${p.label} · ${note(p)}` : p.label }))),
      step(1, "›", "Next"))] : []));
}

function signFill(x, values, sign, yaxis = "y") {  // the area between zero and the error, in the colour of its sign
  return { type: "scatter", mode: "lines", x, yaxis, y: values.map(v => v == null ? null : sign * v > 0 ? v : 0),
    line: { width: 0 }, fill: "tozeroy", fillcolor: rgba(signColor(sign), 0.55), hoverinfo: "skip" };
}

function span(lists, i0, i1, extra = []) {  // a padded [min, max] of the values between two positions
  const v = [...lists.flatMap(values => values.slice(Math.max(0, i0), Math.max(0, i1) + 1)).filter(y => y != null), ...extra];
  const [lo, hi] = [Math.min(...v), Math.max(...v)];
  return [lo - 0.06 * (hi - lo), hi + 0.06 * (hi - lo)];
}

function zoomFit(box, w, fit) {  // a zoom by hand: fit the y axes to the hours in view
  const at = t => w.position(Date.parse(String(t).replace(" ", "T") + "Z"));
  box.removeAllListeners("plotly_relayout");
  box.on("plotly_relayout", event => {
    const r = event["xaxis.range[0]"] !== undefined ? [event["xaxis.range[0]"], event["xaxis.range[1]"]] : event["xaxis.range"];
    if (event["xaxis.autorange"]) Plotly.relayout(box, fit(0, w.position(w.last)));
    else if (r) Plotly.relayout(box, fit(...r.map(at)));
  });
}

function renderOverTime(s) {  // the hourly error of one zone, over-forecasts and under-forecasts in their colours
  const series = window.SITE_SERIES[hypState.error];
  const values = series.values[hypState.zone];
  const x = times(hypState.error);
  const w = timeWindow(series);
  const large = p => values.slice(Math.max(0, w.position(p.from)), Math.max(0, w.position(p.to)))
    .filter(v => v != null && Math.abs(v) > s.large_threshold).length;
  periodControls($("#over-time-controls"), series, p => `${large(p)} large-error hours`);
  const fit = (i0, i1) => ({ "yaxis.range": span([values], i0, i1, [s.large_threshold, -s.large_threshold]) });
  const box = $("#over-time");
  Plotly.react(box, [signFill(x, values, 1), signFill(x, values, -1), { type: "scatter", mode: "lines", x, y: values,
    line: { color: token("--text-secondary"), width: 0.8 }, hovertemplate: "%{y:+,.0f} MW<extra></extra>" }], {
    ...baseLayout(), margin: { l: 64, r: 16, t: 8, b: 36 }, hovermode: "x unified",
    shapes: [1, -1].map(sign => ({ type: "line", xref: "paper", x0: 0, x1: 1, y0: sign * s.large_threshold,
      y1: sign * s.large_threshold, line: { color: token("--text-muted"), width: 1, dash: "dot" } })),
    xaxis: { ...axisStyle(), type: "date", hoverformat: "%a %d %b %Y, %H:%M UTC", range: w.range },
    yaxis: { ...axisStyle("MW"), zeroline: true, zerolinecolor: token("--text-muted"),
      range: fit(...w.range.map(t => w.position(Date.parse(t.replace(" ", "T") + "Z"))))["yaxis.range"] },
  }, { ...PLOT_CONFIG, toImageButtonOptions: { format: "png", scale: 2, filename: `${hypState.zone}_${hypState.error}` } });
  zoomFit(box, w, fit);
  legend($("#over-time-legend"), [["over-forecast (error > 0)", signColor(1), "bar"], ["under-forecast (error < 0)", signColor(-1), "bar"],
    [`large error (±${mw(s.large_threshold)})`, token("--text-muted"), "dotted"]]);
}

function renderZonesOverTime() {  // every zone's hourly error as a % of its average hour, one panel each, on one scale
  const series = window.SITE_SERIES[hypState.error];
  const rows = ERR.summary.filter(r => r.error === hypState.error && series.values[r.zone]);
  const x = times(hypState.error);
  const w = timeWindow(series);
  const shares = rows.map(r => series.values[r.zone].map(v => v == null ? null : 100 * v / r.actual_mean));
  const errors = unique(ERR.summary.map(r => r.error));  // the error shown, chosen here too (the same choice as above)
  periodControls($("#zones-time-controls"), series, null, [el("span", { class: "filters-label", text: "Forecast error" }),
    seg(errors.map(e => [e, label(e)]), hypState.error, v => { hypState.error = v; renderStep1(); }, "Forecast error")]);
  const axis = i => (i ? `y${i + 1}` : "y"), name = i => (i ? `yaxis${i + 1}` : "yaxis");
  const gap = 0.1, height = (1 - gap * (rows.length - 1)) / rows.length;
  const top = i => 1 - i * (height + gap);
  const fit = (i0, i1) => { const r = span(shares, i0, i1); return Object.fromEntries(rows.map((_, i) => [`${name(i)}.range`, r])); };
  const ranges = fit(...w.range.map(t => w.position(Date.parse(t.replace(" ", "T") + "Z"))));
  const box = $("#zones-time");
  Plotly.react(box, rows.flatMap((r, i) => [signFill(x, shares[i], 1, axis(i)), signFill(x, shares[i], -1, axis(i)),
    { type: "scatter", mode: "lines", x, y: shares[i], yaxis: axis(i), line: { color: token("--text-secondary"), width: 0.8 },
      hovertemplate: `${r.zone}: %{y:+.1f} %<extra></extra>` }]), {
    ...baseLayout(), margin: { l: 64, r: 16, t: 26, b: 36 }, hovermode: "x unified", hoversubplots: "axis",
    annotations: rows.map((r, i) => ({ xref: "paper", yref: "paper", x: 0, y: top(i), xanchor: "left", yanchor: "bottom",
      showarrow: false, text: `${r.zone} · average hour ${mw(r.actual_mean)}`, font: { size: 13, color: token("--text-primary") } })),
    xaxis: { ...axisStyle(), type: "date", anchor: axis(rows.length - 1), hoverformat: "%a %d %b %Y, %H:%M UTC", range: w.range },
    ...Object.fromEntries(rows.map((_, i) => [name(i), { ...axisStyle("% of the average hour"), domain: [top(i) - height, top(i)],
      zeroline: true, zerolinecolor: token("--text-muted"), ticksuffix: " %", range: ranges[`${name(i)}.range`] }])),
  }, { ...PLOT_CONFIG, toImageButtonOptions: { format: "png", scale: 2, filename: `zones_${hypState.error}` } });
  zoomFit(box, w, fit);
  legend($("#zones-time-legend"), [["over-forecast (error > 0)", signColor(1), "bar"], ["under-forecast (error < 0)", signColor(-1), "bar"]]);
  $("#zones-time-source").textContent = sourceText(hypState.error);
}

/* step 2: what the forecast errors do to the price spreads: an error and a spread on one time axis, the large
   errors shaded by sign, and the spread's mean in them against its mean in all hours */
const SPREADS = SITE.spreads || {};

async function renderLink() {
  const spreads = unique((SPREADS.means || []).map(r => r.spread));
  const box = $("#link-chart");
  if (!spreads.length) { missing(box, "error_spreads"); return; }
  hypState.spread ||= spreads[0];
  const { zone, error, spread } = hypState;
  try {
    await Promise.all([loadSeries(error), loadSeries(spread)]);
  } catch (failure) {
    box.replaceChildren(el("p", { class: "note", text: failure.message }));
    return;
  }
  if (state.section !== "hypothesis" || hypState.zone !== zone || hypState.error !== error || hypState.spread !== spread) return;
  const es = window.SITE_SERIES[error], e = es.values[zone], p = window.SITE_SERIES[spread].values[zone];
  const s = ERR.summary.find(r => r.zone === zone && r.error === error);
  const mean = group => SPREADS.means.find(r => r.zone === zone && r.error === error && r.spread === spread && r.group === group);
  const [over, under, all] = [mean("over"), mean("under"), mean("all")];
  const x = times(error);
  const w = timeWindow(es);
  const sign = i => (e[i] == null || Math.abs(e[i]) <= s.large_threshold ? 0 : Math.sign(e[i]));  // 0: not large
  const inside = (from, to) => { const n = { 1: 0, [-1]: 0 };
    for (let i = Math.max(0, w.position(from)); i < Math.min(e.length, w.position(to)); i++) if (sign(i)) n[sign(i)]++;
    return n; };
  periodControls($("#link-controls"), es, period => { const n = inside(period.from, period.to);
    return `large: ${n[1]} over, ${n[-1]} under`; },
  [el("span", { class: "filters-label", text: "Spread" }),
    seg(spreads.map(c => [c, label(c)]), spread, v => { hypState.spread = v; renderLink(); renderSpreadLags(); }, "Spread")]);

  const runs = [];  // consecutive large-error hours of one sign, shaded through both panels
  for (let i = 0; i < e.length; i++) {
    const k = sign(i);
    if (!k) continue;
    if (runs.length && runs.at(-1)[1] === i - 1 && runs.at(-1)[2] === k) runs.at(-1)[1] = i;
    else runs.push([i, i, k]);
  }
  const unit = (variable(spread)?.unit || "EUR/MWh").split(" (")[0];
  const fit = (i0, i1) => ({ "yaxis.range": span([e], i0, i1, [s.large_threshold, -s.large_threshold]),
    "yaxis2.range": span([p], i0, i1) });
  const ranges = fit(...w.range.map(t => w.position(Date.parse(t.replace(" ", "T") + "Z"))));
  const title = (text, y) => ({ xref: "paper", yref: "paper", x: 0, y, xanchor: "left", yanchor: "bottom", showarrow: false,
    text, font: { size: 13, color: token("--text-primary") } });
  const level = (yref, y, color, dash) => ({ type: "line", xref: "paper", x0: 0, x1: 1, yref, y0: y, y1: y,
    line: { color, width: 1.4, dash } });
  Plotly.react(box, [
    signFill(x, e, 1), signFill(x, e, -1),
    { type: "scatter", mode: "lines", x, y: e, line: { color: token("--text-secondary"), width: 0.8 },
      hovertemplate: `${label(error)}: %{y:+,.0f} MW<extra></extra>` },
    { type: "scatter", mode: "lines", x, y: p, yaxis: "y2", line: { color: token("--text-secondary"), width: 1 },
      hovertemplate: `${label(spread)}: %{y:+,.1f} ${unit}<extra></extra>` },
  ], {
    ...baseLayout(), margin: { l: 70, r: 16, t: 26, b: 36 }, hovermode: "x unified", hoversubplots: "axis",
    shapes: [...runs.map(([a, b, k]) => ({ type: "rect", xref: "x", yref: "paper", layer: "below", y0: 0, y1: 1,
      x0: x[a], x1: stamp(es.t0_ms + (b + 1) * es.step_ms), fillcolor: rgba(signColor(k), 0.18), line: { width: 0 } })),
      level("y", s.large_threshold, token("--text-muted"), "dot"), level("y", -s.large_threshold, token("--text-muted"), "dot")],
    annotations: [title(`${zone} · ${label(error)}`, 1), title(`${zone} · ${label(spread)}`, 0.44)],
    xaxis: { ...axisStyle(), type: "date", anchor: "y2", hoverformat: "%a %d %b %Y, %H:%M UTC", range: w.range },
    yaxis: { ...axisStyle("MW"), domain: [0.56, 1], zeroline: true, zerolinecolor: token("--text-muted"), range: ranges["yaxis.range"] },
    yaxis2: { ...axisStyle(unit), domain: [0, 0.44], zeroline: true, zerolinecolor: token("--axis"), range: ranges["yaxis2.range"] },
  }, { ...PLOT_CONFIG, toImageButtonOptions: { format: "png", scale: 2, filename: `${zone}_${error}_${spread}` } });
  zoomFit(box, w, fit);
  const groups = [[over, "Large<br>over-forecast", signColor(1)], [under, "Large<br>under-forecast", signColor(-1)],
    [all, "All<br>hours", token("--axis")]];
  Plotly.react($("#link-bars"), [{ type: "bar", x: groups.map(g => g[1]), y: groups.map(([r]) => r.mean),
    marker: { color: groups.map(g => g[2]) }, text: groups.map(([r]) => (r.mean == null ? "" : signed(r.mean, 1))),
    textposition: "outside", cliponaxis: false, textfont: { color: token("--text-primary"), size: 12 },
    customdata: groups.map(([r]) => r.hours), hovertemplate: `%{y:+.1f} ${unit} (%{customdata} hours)<extra></extra>` }], {
    ...baseLayout(), margin: { l: 52, r: 8, t: 24, b: 64 }, bargap: 0.35,
    xaxis: { ...axisStyle(), tickangle: 0, automargin: true, tickfont: { color: token("--text-muted"), size: 10 } },
    yaxis: { ...axisStyle(`${label(spread)} (${unit})`), zeroline: true, zerolinecolor: token("--text-muted"), zerolinewidth: 1.5 },
  }, { ...PLOT_CONFIG, displayModeBar: false });

  legend($("#link-legend"), [["over-forecast (error > 0)", signColor(1), "bar"], ["under-forecast (error < 0)", signColor(-1), "bar"],
    [`large error (±${mw(s.large_threshold)})`, token("--text-muted"), "dotted"]]);
  $("#link-q").textContent = pct(1 - largeShare(s));
  $("#link-top").textContent = pct(largeShare(s));
  $("#link-source").textContent = sourceText(error, spread);
}

/* step 2, lags: around a large error, correlation by lag, the tenths (whole year, from the error_spreads step) */
function renderSpreadLags() {
  if (!SPREADS.around) {
    for (const id of ["#around-chart", "#corr-chart", "#tenths-chart"]) missing($(id), "error_spreads");
    return;
  }
  const spreads = unique(SPREADS.means.map(r => r.spread));
  hypState.spread ||= spreads[0];
  const { zone, error, spread } = hypState;
  const mine = rows => rows.filter(r => r.zone === zone && r.error === error && r.spread === spread);
  const unit = (variable(spread)?.unit || "EUR/MWh").split(" (")[0];
  const all = mine(SPREADS.means).find(r => r.group === "all").mean;
  $("#lag-spread").replaceChildren(el("span", { class: "filters-label", text: "Spread" }),
    seg(spreads.map(c => [c, label(c)]), spread, v => { hypState.spread = v; renderLink(); renderSpreadLags(); }, "Spread"));
  const allLine = { type: "line", xref: "paper", x0: 0, x1: 1, y0: all, y1: all, line: { color: token("--text-muted"), width: 1.2, dash: "dash" } };

  // around a large error
  const around = mine(SPREADS.around);
  Plotly.react($("#around-chart"), around.flatMap(r => {
    const color = signColor(r.sign);
    return [
      { type: "scatter", mode: "lines", x: r.h, y: r.upper, line: { width: 0 }, hoverinfo: "skip" },
      { type: "scatter", mode: "lines", x: r.h, y: r.lower, line: { width: 0 }, fill: "tonexty", fillcolor: rgba(color, 0.16), hoverinfo: "skip" },
      { type: "scatter", mode: "lines+markers", x: r.h, y: r.mean, line: { color, width: 2 }, marker: { color, size: 4 },
        customdata: r.h.map((_, i) => r.lower[i] == null ? "no interval: too few blocks"
          : `[${signed(r.lower[i], 1)}, ${signed(r.upper[i], 1)}]`),
        hovertemplate: `large ${signName(r.sign)} runs: %{y:+.1f} ${unit} %{customdata}<extra></extra>` },
    ];
  }), {
    ...baseLayout(), margin: { l: 64, r: 12, t: 8, b: 44 }, hovermode: "x unified",
    shapes: [allLine, { type: "line", xref: "x", yref: "paper", x0: 0, x1: 0, y0: 0, y1: 1, line: { color: token("--text-muted"), width: 1, dash: "dot" } }],
    xaxis: { ...axisStyle("Hours from the start of the run"), dtick: 6, zeroline: false },
    yaxis: { ...axisStyle(unit), zeroline: true, zerolinecolor: token("--axis") },
  }, { ...PLOT_CONFIG, displayModeBar: false });
  legend($("#around-legend"), [...around.map(r => [`large ${signName(r.sign)}s (${r.runs} runs`
    + `${r.lower.every(v => v == null) ? ", too few for a band" : ""})`, signColor(r.sign)]),
    ["95 % band", rgba(token("--text-muted"), 0.3), "bar"], ["mean over all hours", token("--text-muted"), "dashed"]]);

  // correlation by lag
  const corr = mine(SPREADS.correlation);
  Plotly.react($("#corr-chart"), [{ type: "bar", x: corr.map(r => r.lag), y: corr.map(r => r.corr),
    marker: { color: corr.map(r => (r.lag === 0 ? token("--text-primary") : token("--axis"))) },
    hovertemplate: "k = %{x} h: r = %{y:+.3f}<extra></extra>" }], {
    ...baseLayout(), margin: { l: 56, r: 12, t: 8, b: 44 }, bargap: 0.15,
    xaxis: { ...axisStyle("Lag k (hours)"), dtick: 12, zeroline: false },
    yaxis: { ...axisStyle("r"), zeroline: true, zerolinecolor: token("--text-muted") },
  }, { ...PLOT_CONFIG, displayModeBar: false });

  // the tenths
  const lags = unique(SPREADS.tenths.map(t => t.lag));
  if (!lags.includes(hypState.tenthLag)) hypState.tenthLag = lags[0];
  $("#tenths-controls").replaceChildren(el("span", { class: "filters-label", text: "Spread at" }),
    seg(lags.map(k => [k, k === 0 ? "same hour" : `${k} h later`]), hypState.tenthLag, v => { hypState.tenthLag = v; renderSpreadLags(); }, "Lag"));
  const groups = mine(SPREADS.tenths).filter(t => t.lag === hypState.tenthLag).sort((a, b) => a.tenth - b.tenth);
  Plotly.react($("#tenths-chart"), [
    { type: "scatter", mode: "lines", x: groups.map(g => g.error_mean), y: groups.map(g => g.mean), line: { color: token("--axis"), width: 1.5 },
      hoverinfo: "skip" },
    { type: "scatter", mode: "markers", x: groups.map(g => g.error_mean), y: groups.map(g => g.mean),
      error_y: { type: "data", symmetric: false, array: groups.map(g => g.upper - g.mean), arrayminus: groups.map(g => g.mean - g.lower),
        color: token("--text-muted"), thickness: 1.5, width: 4 },
      marker: { size: 10, color: groups.map(g => signColor(Math.sign(g.error_mean) || 1)), line: { color: token("--surface-1"), width: 1 } },
      customdata: groups.map(g => [g.tenth, g.lower, g.upper, g.hours]),
      hovertemplate: `decile %{customdata[0]}: mean error %{x:+,.0f} MW<br>spread %{y:+.1f} ${unit} [%{customdata[1]:+.1f}, %{customdata[2]:+.1f}], %{customdata[3]} hours<extra></extra>` },
  ], {
    ...baseLayout(), margin: { l: 64, r: 12, t: 8, b: 44 }, hovermode: "closest", shapes: [allLine],
    xaxis: { ...axisStyle("Mean forecast error of the decile (MW)"), zeroline: true, zerolinecolor: token("--axis") },
    yaxis: { ...axisStyle(unit), zeroline: true, zerolinecolor: token("--axis") },
  }, { ...PLOT_CONFIG, displayModeBar: false });

  $("#lag-source").textContent = sourceText(error, spread);
}

async function renderTimeCharts() {  // the charts that need the hourly values
  const s = (ERR.summary || []).find(r => r.zone === hypState.zone && r.error === hypState.error);
  try {
    await loadSeries(hypState.error);
  } catch (failure) {
    $("#over-time").replaceChildren(el("p", { class: "note", text: failure.message }));
    return;
  }
  if (state.section !== "hypothesis" || s !== (ERR.summary || []).find(r => r.zone === hypState.zone && r.error === hypState.error)) return;
  renderOverTime(s);
  renderZonesOverTime();
  renderHistogram();
  await renderLink();
}

function renderHistogram() {
  const values = window.SITE_SERIES[hypState.error].values[hypState.zone].filter(v => v != null);
  const raw = (Math.max(...values) - Math.min(...values)) / 60;  // about 60 bins, of a round width
  const size = [1, 2, 5, 10].map(m => m * 10 ** Math.floor(Math.log10(raw))).find(w => w >= raw) || raw;
  const bins = { start: Math.floor(Math.min(...values) / size) * size, end: Math.ceil(Math.max(...values) / size) * size, size };
  const traces = SIGNS.map(([sign, name]) => ({ type: "histogram", name, x: values.filter(v => sign * v > 0), xbins: bins,
    marker: { color: signColor(sign) }, hovertemplate: `%{x} MW: %{y} hours<extra>${name}</extra>` }));
  Plotly.react($("#err-hist"), traces, {
    ...baseLayout(), margin: { l: 56, r: 12, t: 8, b: 44 }, barmode: "overlay", bargap: 0.04,
    xaxis: { ...axisStyle("Forecast error (MW)"), zeroline: false }, yaxis: { ...axisStyle("Hours") },
  }, { ...PLOT_CONFIG, displayModeBar: false });
}

function renderRuns() {
  const rows = ofError(ERR.runs);
  const total = rows.reduce((sum, r) => sum + r.runs * r.length, 0);
  const share = (sign, [from, to]) => rows.filter(r => r.sign === sign && r.length >= from && r.length <= to)
    .reduce((sum, r) => sum + r.runs * r.length, 0) / total;
  const traces = SIGNS.map(([sign, name]) => ({ type: "bar", name, x: RUN_BINS.map(b => b[2]), y: RUN_BINS.map(b => 100 * share(sign, b)),
    marker: { color: signColor(sign) }, hovertemplate: `runs of %{x}: %{y:.0f} % of the hours<extra>${name}</extra>` }));
  Plotly.react($("#err-runs"), traces, {
    ...baseLayout(), margin: { l: 56, r: 12, t: 8, b: 44 }, barmode: "stack", bargap: 0.25,
    xaxis: { ...axisStyle("Run length (consecutive hours with one sign)"), type: "category" },
    yaxis: { ...axisStyle("% of hours"), ticksuffix: " %" },
  }, { ...PLOT_CONFIG, displayModeBar: false });
}

function renderHourMonth() {
  const rows = ofError(ERR.hour_month);
  const months = unique(rows.map(r => r.month)).sort((a, b) => a - b);
  const hours = Array.from({ length: 24 }, (_, h) => h);
  const cell = (m, h) => rows.find(r => r.month === m && r.hour === h);
  const share = hypState.view === "share";
  const z = months.map(m => hours.map(h => cell(m, h)?.[share ? "over_share" : "mean"] ?? null));
  const reach = Math.max(...z.flat().filter(v => v != null).map(v => Math.abs(share ? v - 0.5 : v)));
  $("#hour-month-controls").replaceChildren(seg([["mean", "Mean error"], ["share", "Share of over-forecast hours"]], hypState.view,
    v => { hypState.view = v; renderHourMonth(); }, "Map"));
  Plotly.react($("#err-hour-month"), [{
    type: "heatmap", x: hours.map(h => `${String(h).padStart(2, "0")}:00`), y: months.map(m => MONTHS[m - 1]), z,
    colorscale: [[0, token("--under")], [0.5, token("--mid")], [1, token("--over")]],
    zmid: share ? 0.5 : 0, zmin: share ? 0.5 - reach : -reach, zmax: share ? 0.5 + reach : reach, xgap: 1, ygap: 1,
    colorbar: { thickness: 10, outlinewidth: 0, tickfont: { color: token("--text-muted"), size: 10 },
      ticksuffix: share ? "" : " MW", tickformat: share ? ".0%" : "+,.0f" },
    hovertemplate: share ? "%{y}, %{x}: %{z:.0%} of the hours over-forecast<extra></extra>"
      : "%{y}, %{x}: mean error %{z:+,.0f} MW<extra></extra>",
  }], {
    ...baseLayout(), margin: { l: 44, r: 8, t: 8, b: 44 },
    xaxis: { ...axisStyle("Hour of the day (Copenhagen)"), dtick: 3 }, yaxis: { ...axisStyle(), autorange: "reversed" },
  }, { ...PLOT_CONFIG, displayModeBar: false });
}

function renderLarge(s) {
  const rows = ofError(ERR.large);
  const months = unique(ofError(ERR.hour_month).map(r => r.month)).sort((a, b) => a - b);
  const count = (m, sign) => rows.find(r => r.month === m && r.sign === sign)?.hours ?? 0;
  Plotly.react($("#err-large"), SIGNS.map(([sign, name]) => ({ type: "bar", name, x: months.map(m => MONTHS[m - 1]),
    y: months.map(m => count(m, sign)), marker: { color: signColor(sign) }, hovertemplate: `%{x}: %{y} hours<extra>${name}</extra>` })), {
    ...baseLayout(), margin: { l: 56, r: 12, t: 8, b: 44 }, barmode: "stack", bargap: 0.25,
    xaxis: { ...axisStyle(), type: "category" }, yaxis: { ...axisStyle(`Hours with |error| > ${mw(s.large_threshold)}`) },
  }, { ...PLOT_CONFIG, displayModeBar: false });
}

async function renderStep1() {  // the charts of one zone and error
  const s = (ERR.summary || []).find(r => r.zone === hypState.zone && r.error === hypState.error);
  renderErrorFilters();
  renderErrorTiles(s);
  renderSourceLines();
  renderRuns();
  renderHourMonth();
  renderLarge(s);
  renderSpreadLags();
  await renderTimeCharts();
}

function renderHypothesis() {
  for (const img of document.querySelectorAll("#hypothesis img[data-math]")) img.src = versioned(SITE.math[img.dataset.math]);
  if (!ERR.summary) {
    for (const id of ["#error-sources", "#zone-compare", "#error-tiles", "#over-time"]) missing($(id), "forecast_errors");
    return;
  }
  hypState.zone ||= ERR.summary[0].zone;
  hypState.error ||= ERR.summary[0].error;
  renderErrorSources();
  renderZoneCompare();
  renderStep1();
}

/* ---------- the VAR, built step by step (var_step_<n> steps) ---------- */
const VAR = SITE.var || {};
// the steps shown: step 0 only, until the tests are revised (testing the tests). Steps 1 to 3 are estimated and
// kept: their results stay in site.js, their texts in index.html (data-step, data-only) and their notes in
// flags.py. Add a step here to show it again
const SHOWN_STEPS = ["Step 0"];
VAR.steps = (VAR.steps || []).filter(s => SHOWN_STEPS.includes(s.step));
// the page counts the steps from 1: the key "Step 0" (var_step_0.py, flags.py, site.js) is shown as "Step 1". The
// steps of the new model (tf_state.step 0, 1, ...) are shown the same way, as step + 1
const stepLabel = key => key.replace(/\d+/, n => String(Number(n) + 1));
const varState = { step: null, eq: "x_id_bal_spread", impulse: null, irfP: null, test: null, dumEq: "x_id_bal_spread" };

/* the model variables: one colour each (the colour follows the variable on the whole page), their formula and sign,
   and their place in the market sequence (stations: 0 day-ahead, 1 intraday, 2 delivery, 3 imbalance settlement) */
const VAR_INFO = {
  c_wind_total_err: { color: "--series-1", formula: ["forecast − actual"], span: [0, 2], below: true,
    up: "less wind than forecast",
    meaning: "The day-ahead forecast of wind generation (onshore and offshore) minus the actual generation.",
    signs: ["less wind than forecast: the system is short", "more wind than forecast: the system is long"] },
  c_load_err: { color: "--series-4", text: "--series-4-text", ink: "#0b0b0b", formula: ["forecast − actual"], span: [0, 2],
    below: true, up: "less demand than forecast",
    meaning: "The day-ahead forecast of total demand minus the actual total load.",
    signs: ["less demand than forecast: the system is long", "more demand than forecast: the system is short"] },
  x_da_id_spread: { color: "--series-2", formula: [["P", "DA"], " − ", ["P", "ID"]], span: [0, 1],
    up: "the day-ahead price rises against the intraday price",
    meaning: "The day-ahead price minus the hourly volume-weighted intraday price.",
    signs: ["day-ahead price above the intraday price", "intraday price above the day-ahead price"] },
  x_id_bal_spread: { color: "--series-3", formula: [["P", "ID"], " − ", ["P", "BAL"]], span: [1, 3],
    up: "the intraday price rises against the imbalance price",
    meaning: "The intraday price minus the imbalance price.",
    signs: ["intraday price above the imbalance price", "imbalance price above the intraday price"] },
  x_da_bal_spread: { color: "--text-muted", formula: [["P", "DA"], " − ", ["P", "BAL"]], span: [0, 3] },
};
const varColor = id => token(VAR_INFO[id]?.color || "--text-secondary");
const varInk = id => token(VAR_INFO[id]?.text || VAR_INFO[id]?.color || "--text-secondary");  // a variable's colour for text
const varStyle = id => `--c:${varColor(id)};--t:${varInk(id)};--ink:${VAR_INFO[id]?.ink || "#fff"}`;
const typicalSize = (id, zone) => SITE.variables.find(v => v.id === id)?.stats?.[zone]?.median_abs;

function renderVarComparison(endo, steps) {  // the step shown against the step before it, both zones, in the step's
  // own conclusions (.var-compare): one small table per kind of result, every cell "before → now"
  const i = steps.findIndex(s => s.step === varState.step);
  for (const box of document.querySelectorAll(".var-compare")) {
    if (i < 1 || box.closest("[data-step]")?.dataset.step !== varState.step) continue;
    const before = steps[i - 1].step, now = varState.step, zones = SITE.zones;
    const at = (key, step, z, f) => (VAR[key] || []).find(r => r.step === step && r.zone === z && f(r));
    const isError = id => id in SITE.expected;
    const errors = endo.filter(isError), spreads = endo.filter(id => !isError(id));
    const chosen = (step, z) => at("checks", step, z, r => r.chosen);
    const side = (s, z, value, strong) => {  // one side of a cell; "new" when the step before does not have the result
      const v = value(s, z);
      if (v == null) return el("span", { class: "compare-new", text: "new" });
      return strong?.(s, z) ? el("b", { text: v }) : document.createTextNode(v);
    };
    const change = (z, value, strong) => el("td", {}, side(before, z, value, strong), el("span", { class: "compare-arrow", text: " → " }),
      side(now, z, value, strong));
    const zoneTh = (z, span = 1) => el("th", span > 1 ? { class: "group", colspan: String(span) } : {}, zoneDot(z), z);
    const block = (title, note, table) => el("div", { class: "compare-block" }, el("h4", { class: "compare-title", text: title }),
      note ? el("p", { class: "note compare-sub", text: note }) : null, table);
    const simple = (first, rows) => el("table", { class: "stats compare-steps" },  // rows: [name nodes, value(step, zone)]
      el("thead", {}, el("tr", {}, el("th", { class: "left", text: first }), ...zones.map(z => zoneTh(z)))),
      el("tbody", {}, ...rows.map(([name, value, strong]) => el("tr", {}, el("td", { class: "left" }, ...name),
        ...zones.map(z => change(z, value, strong))))));

    const model = simple("Result", [
      [["Exogenous columns (dummies + controls)"], (s, z) => (chosen(s, z) ? String(chosen(s, z).k_exog ?? 0) : null)],
      [["Lags chosen by AIC"], (s, z) => (chosen(s, z) ? String(chosen(s, z).p) : null)],
      [["Lags chosen by BIC / HQ"], (s, z) => {
        const o = at("orders", s, z, () => true);
        return o ? `${o.bic_pick} / ${o.hq_pick}` : null;
      }],
      [["Largest modulus (stable below 1)"], (s, z) => chosen(s, z)?.modulus.toFixed(3) ?? null],
      [["Portmanteau statistic / critical value (5 %)"], (s, z) => {
        const c = chosen(s, z);
        return c ? `${fmt(c.white_stat)} / ${fmt(c.white_crit)}` : null;
      }],
    ]);

    const test = (s, z, e, sp) => at("granger", s, z, r => r.chosen && r.causing === e && r.caused === sp);
    const granger = el("table", { class: "stats compare-steps compare-granger" },
      el("thead", {},
        el("tr", {}, el("th", { class: "left", rowspan: "2", text: "From" }), el("th", { class: "left", rowspan: "2", text: "To" }),
          ...zones.map(z => zoneTh(z, 2))),
        el("tr", {}, ...zones.flatMap(() => [el("th", { text: "Strength W / p" }), el("th", { text: "p-value" })]))),
      el("tbody", {}, ...errors.flatMap(e => spreads.map(sp => el("tr", {},
        el("td", { class: "left" }, varName(e)), el("td", { class: "left" }, varName(sp)),
        ...zones.flatMap(z => {
          const sig = (s, zz) => (test(s, zz, e, sp)?.p_value ?? 1) < 0.05;
          return [change(z, (s, zz) => { const g = test(s, zz, e, sp); return g ? (g.stat / g.df).toFixed(2) : null; }, sig),
            change(z, (s, zz) => { const g = test(s, zz, e, sp); return g ? fmtP(g.p_value) : null; }, sig)];
        }))))));

    const unit = (SITE.variables.find(v => v.id === spreads[0])?.unit || "").split(" (")[0];
    const responses = simple("From → To", errors.flatMap(e => spreads.map(sp => [[varName(e), " → ", varName(sp)], (s, z) => {
      const r = at("sensitivity_irf", s, z, x => x.version === "as is" && x.impulse === e && x.response === sp);
      return r ? `${r.peak > 0 ? "+" : "−"}${fmt(Math.abs(r.peak))}` : null;
    }])));
    const fit = simple("Spread", spreads.map(sp => [[varName(sp)], (s, z) => {
      const r = at("sensitivity", s, z, x => x.version === "as is");
      return r && r[`r2_${sp}`] != null ? `${(100 * r[`r2_${sp}`]).toFixed(1)} %` : null;
    }]));

    box.replaceChildren(
      el("p", { class: "note compare-lead", text: `Every cell reads ${lowerFirst(stepLabel(before))} → ${lowerFirst(stepLabel(now))}. "new" means the `
        + `result did not exist in ${lowerFirst(stepLabel(before))}. Bold: significant at 5 %.` }),
      block("The model and its tests", null, model),
      block("Granger causality: does the forecast error help predict the spread?",
        "Strength is W per tested lag: about 1 by chance alone, higher when the past of the forecast error helps.", granger),
      el("div", { class: "grid-2 compare-pair" },
        block(`Largest response to a typical shock (${unit})`, "The biggest move in the 48 hours after the shock.", responses),
        block("Share of the spread explained (R²)", "How much of the hourly variation the model accounts for.", fit)));
  }
}

function stepRows(rows) {  // the rows of the step shown, both bidding zones
  return (rows || []).filter(r => r.step === varState.step);
}

function inZones(fn) {  // one value if it is the same in every zone, else "25 (DK1) and 24 (DK2)"
  const values = SITE.zones.map(fn);
  return values.every(v => v === values[0]) ? values[0] : listText(values.map((v, i) => `${v} (${SITE.zones[i]})`));
}

function zoneDot(zone) {
  return el("span", { class: "var-dot", style: `background:${zoneColor(zone)}` });
}

function renderVar() {
  const steps = VAR.steps || [];
  for (const li of document.querySelectorAll("#var-ladder .fb-step[data-step]")) {  // only the steps shown
    li.hidden = !steps.some(s => s.step === li.dataset.step);
  }
  if (!steps.length) { missing($("#var-checks"), "var_step_0"); return; }
  if (!steps.some(s => s.step === varState.step)) varState.step = steps[0].step;  // the page builds up from step 0
  const pick = (key, value) => { varState[key] = value; renderVar(); };
  $("#var-choice").hidden = !steps.length;  // the steps, with testing the tests after step 0
  $("#var-choice").replaceChildren(...stepChoice(varState.step));
  const step = steps.find(s => s.step === varState.step);
  const endo = step.endogenous.split(", ");
  const exo = step.exogenous ? step.exogenous.split(", ") : [];  // the controls x_t
  const dum = step.dummies ? step.dummies.split(", ") : [];      // the calendar columns of the dummies d_t
  // which parts the step has: [data-has] elements are shown only when all their keys hold. Each idea is explained
  // once, in the step that introduces it: [data-only] elements are shown only in the steps they list, [data-except]
  // elements in all the others (a pointer back to where the idea is explained)
  const has = { controls: exo.length > 0, dummies: dum.length > 0, exog: exo.length + dum.length > 0 };
  has["no-exog"] = !has.exog;
  const listed = list => (list || "").split("|").includes(varState.step);
  for (const node of document.querySelectorAll("#var [data-has], #var [data-only], #var [data-except]")) {
    const d = node.dataset;
    node.hidden = !((!d.has || d.has.split(" ").every(k => has[k])) && (!d.only || listed(d.only))
      && (!d.except || !listed(d.except)));
  }
  // the code after step 0: only the lines the step adds or changes keep their explanation, highlighted
  for (const algo of document.querySelectorAll("#var .algo")) algo.classList.toggle("compact", varState.step !== steps[0].step);
  for (const li of document.querySelectorAll("#var .algo li[data-new]")) li.classList.toggle("is-new", listed(li.dataset.new));
  // the formulas: + D d_t once the step has dummies, + B x_t once it has controls
  $("#var-formula").dataset.math = `var${has.dummies ? "_dum" : ""}${has.controls ? "_exo" : ""}`;
  $("#var-wald-ssr").dataset.math = has.exog ? "var_wald_ssr_exo" : "var_wald_ssr";
  for (const img of document.querySelectorAll("#var img[data-math]")) img.src = versioned(SITE.math[img.dataset.math]);
  const adds = $(`#var-ladder .fb-step[data-step="${step.step}"] b`)?.textContent;  // what the step adds, from the ladder
  const given = [...(dum.length ? ["the hour and month dummies"] : []), ...exo.map(id => lowerFirst(label(id)))];
  $("#var-adds").textContent = `${stepLabel(step.step)}${adds ? `: ${adds}` : ""}. `
    + (given.length ? `Explained by the model (endogenous): ${listText(endo.map(id => lowerFirst(label(id))))}. `
      + `Taken as given (exogenous): ${listText(given)}.`
      : `In the model: ${listText(endo.map(id => lowerFirst(label(id))))}.`);

  const checks = stepRows(VAR.checks);
  const chosen = zone => checks.find(r => r.zone === zone && r.chosen);  // the AIC lag order of a zone
  const ps = unique(SITE.zones.map(z => chosen(z)?.p));
  const p = ps.length === 1 && ps[0] != null ? ps[0] : null;  // the AIC order when it is the same in every zone
  const maxLag = stepRows(VAR.orders).filter(r => r.zone === SITE.zones[0]).length - 1;
  const n = x => x == null ? "–" : x.toLocaleString("en-GB");
  const facts = { p: inZones(z => String(chosen(z)?.p ?? "p")), hours: inZones(z => n(chosen(z) && chosen(z).T + chosen(z).p)),
    "sel-hours": inZones(z => n(chosen(z) && chosen(z).T + chosen(z).p - maxLag)),
    coef: inZones(z => (chosen(z) ? String(1 + endo.length * chosen(z).p + (chosen(z).k_exog ?? exo.length)) : "–")),
    "step-name": stepLabel(step.step), "step-file": `var_step_${step.step.replace("Step ", "")}.py`,
    "var-list": endo.map(id => `"${id}"`).join(", "), "k-word": ["one", "two", "three", "four", "five", "six"][endo.length - 1],
    k: String(endo.length), k2: String(endo.length ** 2), "white-df": String(endo.length ** 2 * 24),
    pairs: String(endo.length * (endo.length - 1)),
    "hours-used": inZones(z => n(chosen(z)?.T)),
    "exog-code": has.dummies && has.controls ? "both[list(dummies.columns) + controls]"
      : has.dummies ? "both[dummies.columns]" : "both[controls]",
    "exog-text": has.dummies && has.controls ? "the dummies dₜ and the controls xₜ, side by side"
      : has.dummies ? "the dummies dₜ" : "the controls xₜ",
    "exog-k": inZones(z => String(chosen(z)?.k_exog ?? exo.length)),
    "spread-sd": listText(SITE.zones.map(z =>
      `${fmt(SITE.variables.find(v => v.id === "x_id_bal_spread")?.stats?.[z]?.sd)} EUR/MWh in ${z}`)),
    "spread-mad": listText(SITE.zones.map(z => `${fmt(typicalSize("x_id_bal_spread", z))} EUR/MWh in ${z}`)) };
  // the example of the Granger guide: wind forecast error → ID-BAL spread in the first zone, at the AIC order
  const example = stepRows(VAR.granger).find(r => r.zone === SITE.zones[0] && r.chosen && r.causing === "c_wind_total_err"
    && r.caused === "x_id_bal_spread");
  Object.assign(facts, example ? { "ex-zone": SITE.zones[0], "ex-lags": String(example.df), "ex-w": fmt(example.stat),
    "ex-wp": (example.stat / example.df).toFixed(2), "ex-p": fmtP(example.p_value), "ex-crit": fmt(example.crit),
    "ex-limit": (example.crit / example.df).toFixed(2) } : {});
  for (const s of document.querySelectorAll("#var [data-var]")) s.textContent = facts[s.dataset.var] ?? "–";
  for (const card of document.querySelectorAll("#var .algo-card")) card.hidden = !card.dataset.step.split("|").includes(varState.step);

  for (const s of document.querySelectorAll("[data-lib]")) s.textContent = SITE.libraries?.[s.dataset.lib] || "–";
  if (!endo.includes(varState.eq)) varState.eq = endo.at(-1);
  $("#var-eq-choice").replaceChildren(el("span", { class: "filters-label", text: "Equation" }),
    seg(endo.map(id => [id, label(id)]), varState.eq, v => pick("eq", v), "Equation"));
  renderVarExoDiagram(endo, exo, dum);
  for (const li of document.querySelectorAll("#var .step-only")) li.hidden = li.dataset.step !== varState.step;
  renderVarCards(endo);
  renderVarTimeline(endo);
  renderVarLanes(endo, exo, dum, p);
  renderVarModel(endo, exo, dum, p, chosen);
  renderVarOrders();
  // per zone and lag order, as labelled status pills: Stable (green) or Not stable (red); in the last column for
  // the portmanteau test (the tooltip says what it tests)
  const pill = (ok, title) => el("span", { class: `decision ${ok ? "good" : "critical"}`, text: ok ? "Stable" : "Not stable",
    ...(title ? { title } : {}) });
  const rows = SITE.zones.flatMap(z => checks.filter(r => r.zone === z));
  $("#var-checks").replaceChildren(table(
    ["Bidding zone", "Lags", "Hours used", "Stability", "Largest modulus (stable below 1)",
      `Portmanteau (${checks[0]?.white_df} df)`, "Critical value (5 %)", "p-value", "Residual autocorrelation"],
    rows.map(r => [el("span", { class: "irf-zone" }, zoneDot(r.zone), r.zone), r.chosen ? `${r.p} (AIC)` : String(r.p),
      r.T.toLocaleString("en-GB"), pill(r.stable), r.modulus.toFixed(3), r.white_stat.toFixed(0),
      r.white_crit.toFixed(0), fmtP(r.white_p),
      pill(r.white_p >= 0.05, r.white_p >= 0.05 ? "Portmanteau test: no autocorrelation left in the residuals"
        : "Portmanteau test: autocorrelation is left in the residuals (p < 0.05)")])));
  renderVarGranger(endo);
  renderVarTest(endo, exo, dum, checks);
  renderVarWaldChart();
  renderVarResponses(endo, checks);
  renderVarDummies(endo, dum);
  renderVarControls(endo, exo);
  renderVarSensitivity(endo);
  renderVarRanking(endo, exo, checks);
  for (const box of document.querySelectorAll(".var-conclusions, #var .step-note")) box.hidden = box.dataset.step !== varState.step;
  for (const flag of document.querySelectorAll(".flag[data-step]")) flag.hidden = flag.dataset.step !== varState.step;
  renderVarComparison(endo, steps);
  renderStationarity();  // the stationarity tests: step 0 as they are, step 2 after the dummies
}

// the step selector of the step-by-step VAR: step 0 and the page after it (testing the tests). The later VAR steps
// are estimated but not offered here (the VAR intro: not shown until the inference has been revised); the new model
// has its own step selector. A step opens the VAR page at that step; testing the tests opens that page
const PAUSE = "Testing the tests";

function stepChoice(current) {
  const first = (VAR.steps || [])[0]?.step;
  const items = [...(first ? [[first, stepLabel(first)]] : []), [PAUSE, PAUSE]];
  const group = seg(items, current, value => {
    if (value === PAUSE) { location.hash = "#trust"; return; }
    varState.step = value;
    if (state.section === "var") renderVar();
    else location.hash = "#var/model";
  }, "Step");
  for (const b of group.children) if (b.textContent === PAUSE) b.classList.add("seg-pause");
  return [el("span", { class: "filters-label", text: "Step" }), group];
}

// a link to the step where an idea is explained ("see step 0"): switch to that step, then go to the place. From
// another page (testing the tests), the link itself opens the VAR page, already at that step
document.addEventListener("click", event => {
  const link = event.target.closest("a[data-goto-step]");
  if (!link) return;
  varState.step = link.dataset.gotoStep;
  if (state.section !== "var") return;
  event.preventDefault();
  renderVar();
  const href = link.getAttribute("href");
  history.replaceState(null, "", href);
  document.getElementById(href.slice(1).replace("/", "-"))?.scrollIntoView({ block: "start" });
});

/* ---------- testing the tests: whether the step 0 tests are valid for our data ---------- */
// s_1% of a normal distribution: the share of the sum of squared deviations in the top 1 % of hours,
// 2 [c φ(c) + 1 − Φ(c)] with c = Φ⁻¹(0.995) = 2.576
const NORMAL_TOP1 = 0.08449;
const HOURS_PER_MONTH = 730;

function renderTrust() {
  for (const img of document.querySelectorAll("#trust img[data-math]")) img.src = versioned(SITE.math[img.dataset.math]);
  const first = (VAR.steps || [])[0];
  if (!first) { missing($("#trust-capping-table"), "var_step_0"); return; }
  $("#trust-choice").replaceChildren(...stepChoice(PAUSE));
  const s0 = first.step, zones = SITE.zones, endo = first.endogenous.split(", ");
  const WIND = "c_wind_total_err", ID_BAL = "x_id_bal_spread";
  const find = (key, f) => (VAR[key] || []).find(r => r.step === s0 && f(r));
  const chosen = z => find("checks", r => r.zone === z && r.chosen);
  const test = (z, a, b, p) => find("granger", r => r.zone === z && r.causing === a && r.caused === b
    && (p == null ? r.chosen : r.p === p));
  const short = id => label(id).replace(/ (forecast error|spread)$/, "");
  const link = (a, b) => `${short(a)} → ${short(b)}`;

  // section 2: W = (T − Kp − 1) Δ, so the smallest significant Δ is χ²₀.₉₅(p) / (T − Kp − 1), falling with T.
  // The first zone at the AIC lag order; one month = 730 hours
  const z0 = zones[0], c = chosen(z0), coef = endo.length * c.p + 1, crit = test(z0, WIND, ID_BAL).crit;
  const delta = (a, b) => 100 * test(z0, a, b).stat / (c.T - coef);  // in %
  const need = m => 100 * crit / (m * HOURS_PER_MONTH - coef);
  const crossing = (a, b) => (crit / (delta(a, b) / 100) + coef) / HOURS_PER_MONTH;  // in months
  const months = Array.from({ length: 189 }, (_, i) => 1 + i / 4);
  const links = [[WIND, ID_BAL, token("--series-3")]];
  legend($("#trust-bar-legend"), [["Smallest significant Δ (5 %)", token("--text-primary"), "line"],
    ...links.map(([a, b, col]) => [`${link(a, b)}: Δ = ${delta(a, b).toFixed(2)} %`, col, "dashed"])]);
  Plotly.react($("#trust-bar"), [
    { type: "scatter", mode: "lines", x: months, y: months.map(need), line: { color: token("--text-primary"), width: 2 },
      hovertemplate: "%{x:.1f} months: Δ > %{y:.2f} %<extra></extra>" },
    ...links.map(([a, b, col]) => ({ type: "scatter", mode: "lines", x: [months[0], months.at(-1)],
      y: [delta(a, b), delta(a, b)], line: { color: col, width: 2, dash: "dash" },
      hovertemplate: `${link(a, b)}: Δ = %{y:.2f} %<extra></extra>` })),
    { type: "scatter", mode: "markers+text", x: links.map(([a, b]) => crossing(a, b)), y: links.map(([a, b]) => delta(a, b)),
      marker: { size: 8, color: links.map(l => l[2]), line: { color: token("--surface-1"), width: 1.5 } },
      text: links.map(([a, b]) => `${crossing(a, b).toFixed(1)} months`), textposition: "top right",
      textfont: { size: 11, color: token("--text-secondary") }, hoverinfo: "skip" }], {
    ...baseLayout(), hovermode: "closest", margin: { l: 60, r: 16, t: 10, b: 44 },
    xaxis: { ...axisStyle("Months of hourly data"), range: [0.5, 48.5], tickvals: [1, 6, 12, 24, 36, 48] },
    yaxis: { ...axisStyle("Relative increase in SSR"), range: [0, 6], ticksuffix: " %" },
    shapes: [{ type: "line", x0: 12, x1: 12, yref: "paper", y0: 0, y1: 1,
      line: { color: token("--text-muted"), width: 1.2, dash: "dot" } }],
    annotations: [{ x: 12, y: 1, yref: "paper", text: "2025 sample", showarrow: false, xanchor: "left", yanchor: "top",
      xshift: 4, font: { size: 11, color: token("--text-muted") } },
    { x: 48, y: need(48), text: `48 months: ${need(48).toFixed(2)} %`, showarrow: false, xanchor: "right",
      yanchor: "bottom", yshift: 4, font: { size: 11, color: token("--text-secondary") } }] }, PLOT_CONFIG);

  // section 4: s_1% of the ID-BAL spread, as observed and capped, against a normal distribution
  const sens = (z, v) => find("sensitivity", r => r.zone === z && r.version === v);
  const versions = [["as is", "As observed"], ["capped", "Capped at the 1st and 99th percentiles"]];
  legend($("#trust-tail-legend"), [...zones.map(z => [z, zoneColor(z), "bar"]),
    [`Normal distribution: ${(100 * NORMAL_TOP1).toFixed(1)} %`, token("--text-secondary"), "dashed"]]);
  Plotly.react($("#trust-tail"), zones.map(z => {
    const y = versions.map(([v]) => 100 * (sens(z, v)?.[`top1_${ID_BAL}`] ?? NaN));
    return { type: "bar", name: z, x: versions.map(v => v[1]), y, marker: { color: zoneColor(z) },
      text: y.map(v => `${Math.round(v)} %`), textposition: "outside", cliponaxis: false,
      textfont: { size: 12, color: token("--text-secondary") }, hovertemplate: `${z}, %{x}: %{y:.1f} %<extra></extra>` };
  }), { ...baseLayout(), barmode: "group", bargap: 0.45, hovermode: "closest", margin: { l: 60, r: 16, t: 18, b: 36 },
    xaxis: { ...axisStyle(""), type: "category" }, yaxis: { ...axisStyle("Share of the total squared deviation"), range: [0, 85], ticksuffix: " %" },
    shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 100 * NORMAL_TOP1, y1: 100 * NORMAL_TOP1,
      line: { color: token("--text-secondary"), width: 1.5, dash: "dash" } }] }, PLOT_CONFIG);

  // section 4 (capping): the step 0 results as observed → capped, per zone
  const sg = (z, v, a, b) => find("sensitivity_granger", r => r.zone === z && r.version === v && r.causing === a && r.caused === b);
  const irf = (z, v, a, b) => find("sensitivity_irf", r => r.zone === z && r.version === v && r.impulse === a && r.response === b);
  const perLag = (a, b) => (z, v) => { const g = sg(z, v, a, b); return g ? (g.stat / g.df).toFixed(2) : "–"; };
  const pct = x => (x == null ? "–" : `${(100 * x).toFixed(1)} %`);
  const signed = x => (x == null ? "–" : `${x < 0 ? "−" : "+"}${Math.abs(x).toFixed(1)}`);
  const rows = [
    [`${link(WIND, ID_BAL)}: W / p`, perLag(WIND, ID_BAL)],
    [`${link(WIND, ID_BAL)}: largest response to a one-s.d. wind shock (EUR/MWh)`, (z, v) => signed(irf(z, v, WIND, ID_BAL)?.peak)],
    ["R² of the ID-BAL equation", (z, v) => pct(sens(z, v)?.[`r2_${ID_BAL}`])],
    ["s₁% of ID-BAL", (z, v) => pct(sens(z, v)?.[`top1_${ID_BAL}`])],
    [`Portmanteau Q (5 % critical value ${Math.round(c.white_crit)})`, (z, v) => fmt(sens(z, v)?.white_stat)],
  ];
  $("#trust-capping-table").replaceChildren(el("table", { class: "stats trust-table" },
    el("thead", {}, el("tr", {}, el("th", { class: "left", text: "Statistic" }),
      ...zones.map(z => el("th", {}, zoneDot(z), `${z}: observed → capped`)))),
    el("tbody", {}, ...rows.map(([name, value]) => el("tr", {}, el("td", { class: "left", text: name }),
      ...zones.map(z => el("td", { text: `${value(z, "as is")} → ${value(z, "capped")}` })))))));
}

/* ---------- choosing the model: is the loop open? (open_loop step, SITE.loop; Madsen 2008, ch. 5, 6, 8, 9) ---------- */
const LOOP = SITE.loop || {};
const mainSample = () => (LOOP.filters || [])[0]?.sample;  // the analysis year as far as the data reach
const LOOP_WIND = "c_wind_total_err", LOOP_SPREADS = ["x_da_id_spread", "x_id_bal_spread"];
const choiceState = { sample: null, series: LOOP_WIND, pair: null, weekly: "x_id_bal_spread" };

const shortName = id => label(id).replace(/ (forecast error|spread)$/, "");
const inSample = r => r.sample === choiceState.sample;
const whiteBand = n => 2 / Math.sqrt(n);
const pText = p => (p == null ? "–" : p < 0.001 ? "< 0.001" : p.toFixed(3));
const signed3 = x => (x == null ? "–" : `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x).toFixed(3)}`);
const pctText = x => `${(100 * x).toFixed(1)} %`;
const intText = x => Math.round(x).toLocaleString("en-GB");
const bandShape = (b, x0, x1, xref = "x", yref = "y") => ({ type: "rect", xref, yref, x0, x1, y0: -b, y1: b,
  fillcolor: token("--grid"), opacity: 0.55, line: { width: 0 }, layer: "below" });

function renderChoice() {
  for (const img of document.querySelectorAll("#choice img[data-math]")) img.src = versioned(SITE.math[img.dataset.math]);
  drawStartScheme();
  drawLoopDiagram();
  drawPrewhitenDiagram();
  drawTfDiagram();          // sections 5 to 8: the transfer-function model
  drawResponseShapes();
  drawTfLanes();
  drawBoxJenkinsCycle();
  if (!LOOP.loop) {
    for (const id of ["#choice-filter-table", "#choice-loop-table", "#choice-hour-table", "#choice-options-table"]) {
      missing($(id), "open_loop");
    }
    return;
  }
  // sections 1 to 3 use all the data (1 January 2025 to the end of the data); section 4 chooses the sample of the model
  const samples = [...new Set(LOOP.filters.map(r => r.sample))];
  choiceState.sample = (LOOP.calendar || []).find(r => r.role === "All data")?.sample || samples[samples.length - 1];
  renderChoiceAcf();
  renderChoiceFilters();
  renderChoiceCcf();
  renderChoiceLoop();
  renderChoiceHour();
  renderChoiceEvents();
  renderChoiceWeekly();
  renderChoiceOptions();
  renderChoiceSegments();
}

// section 1: the autocorrelation function of one series, both zones, after the calendar means and as observed
function renderChoiceAcf() {
  const series = [LOOP_WIND, ...LOOP_SPREADS];
  $("#choice-acf-pick").replaceChildren(seg(series.map(s => [s, label(s)]), choiceState.series,
    v => { choiceState.series = v; renderChoiceAcf(); }, "Series"));
  const rows = (LOOP.autocorrelation || []).filter(r => inSample(r) && r.series === choiceState.series);
  const n = (LOOP.calendar || []).find(r => inSample(r) && r.series === choiceState.series)?.hours || 1;
  const traces = SITE.zones.flatMap(z => ["observed", "calendar removed"].map(v => {
    const r = rows.find(x => x.zone === z && x.version === v);
    return r && { type: "scatter", mode: "lines", x: r.k.slice(1), y: r.r.slice(1),
      line: { color: zoneColor(z), width: v === "observed" ? 1.3 : 2.2, dash: v === "observed" ? "dot" : "solid" },
      hovertemplate: `${z}, ${v}<br>lag %{x} h: %{y:.3f}<extra></extra>` };
  })).filter(Boolean);
  legend($("#choice-acf-legend"), [...SITE.zones.map(z => [`${z}, calendar means removed`, zoneColor(z), "line"]),
    ["as observed", token("--text-muted"), "dashed"], ["±2/√N", token("--grid"), "bar"]]);
  Plotly.react($("#choice-acf"), traces, {
    ...baseLayout(), shapes: [bandShape(whiteBand(n), 0, 169)],
    xaxis: { ...axisStyle("Lag (hours)"), dtick: 24, range: [0, 169], zeroline: false },
    yaxis: { ...axisStyle("Autocorrelation"), range: [-0.15, 1], zeroline: true },
  }, { ...PLOT_CONFIG, displayModeBar: false });
}

// section 2: the pre-whitening filter of the wind error and its residual check, AIC (used) and BIC
function renderChoiceFilters() {
  const rows = (LOOP.filters || []).filter(inSample);
  const f2 = x => x.toFixed(2), f3 = x => (Math.abs(x) < 0.0005 ? "0.000" : signed3(x).replace("+", ""));
  const seasonal = s => s.replace("2 days", "1 and 2 days back").replace("1 day", "1 day back")
    .replace("1 week", "1 week back");
  const FILTERS = [  // [prefix in filters.csv, name, specification, number of parameters]
    ["used", "Seasonal, BIC (used)", r => seasonal(r.used_filter), r => r.used_params],
    ["aic", "Plain, AIC", r => `AR(${r.order_aic})`, r => r.order_aic + 1],
    ["bic", "Plain, BIC", r => `AR(${r.order_bic})`, r => r.order_bic + 1],
  ];
  const line = (r, [ic, name, spec, params], i) => [i ? "" : r.zone,
    el("div", {}, el("b", { text: name }), el("div", { class: "option-sample", text: `${spec(r)} · ${params(r)} parameters` })),
    `${f2(r.acf_lag1_before)} → ${f3(r[`${ic}_acf_lag1`])}`, `${f2(r.acf_lag24_before)} → ${f3(r[`${ic}_acf_lag24`])}`,
    pctText(r[`${ic}_share_outside`]), pText(r[`${ic}_q_p`]),
    ...LOOP_SPREADS.map(sp => `${f2(r[`bartlett_raw_${sp}`])} → ${f2(r[`${ic}_bracket_${sp}`])}`),
    ...LOOP_SPREADS.map(sp => pText(r[`${ic}_loop_p_${sp}`]))];
  const target = ["", "A good filter gives", "→ 0", "→ 0", "about 5 %", "> 0.05", "→ 1", "→ 1", "–", "–"];
  const t = table(["Zone", "Filter", "Lag 1 h: before → after", "Lag 24 h: before → after",
    "Outside ±2/√N, lags 1–168", "Portmanteau test p", "Wind and DA-ID", "Wind and ID-BAL", "DA-ID", "ID-BAL"],
  [target, ...rows.flatMap(r => FILTERS.map((f, i) => line(r, f, i)))]);
  t.classList.add("trust-table", "filter-table");
  const groups = [["", 2], ["1. Is the filtered wind error white noise?", 4], ["2. Is the band valid? Bracket", 2],
    ["3. Loop test p (section 3)", 2]];
  t.tHead.prepend(el("tr", { class: "group-row" },
    ...groups.map(([text, span]) => el("th", { colspan: String(span), class: text ? "group" : "", text }))));
  t.querySelectorAll("tbody tr").forEach((tr, i) => {
    if (i === 0) tr.classList.add("target");
    else if ((i - 1) % FILTERS.length === 0) tr.classList.add("current");
  });
  $("#choice-filter-table").replaceChildren(t,
    el("p", { class: "note", text: "Lag 1 h and lag 24 h: the autocorrelation of the wind error before the filter → "
      + "of its residual α after it. Bracket: 1 + 2 Σ ρ_X(h) ρ_Y(h) over 200 lags (Theorem 9.6), for the raw series → "
      + "the pre-whitened ones. Loop test: the test of section 3 (lags −1 to −48) with each filter; above 0.05, no "
      + "feedback is found. Days and week back: the seasonal lags of the equation above." }));
}

// section 3: the cross-correlation of the wind error with one spread, raw and pre-whitened, and the tested lags
function renderChoiceCcf() {
  const pairs = SITE.zones.flatMap(z => LOOP_SPREADS.map(s => [z, s]));
  if (!choiceState.pair) choiceState.pair = `${SITE.zones[0]}|x_da_id_spread`;
  $("#choice-ccf-pick").replaceChildren(seg(pairs.map(([z, s]) => [`${z}|${s}`, `${z} · ${shortName(s)}`]), choiceState.pair,
    v => { choiceState.pair = v; renderChoiceCcf(); }, "Zone and spread"));
  const [z, s] = choiceState.pair.split("|");
  const get = v => (LOOP.crosscorrelation || []).find(r => inSample(r) && r.zone === z && r.spread === s && r.version === v);
  const raw = get("raw"), white = get("pre-whitened");
  const n = (LOOP.loop || []).find(r => inSample(r) && r.zone === z && r.spread === s && r.version === "pre-whitened")?.n || 1;
  if (!raw || !white) return;
  // both versions as bars at each lag: the raw one wide and grey behind, the pre-whitened one narrow and coloured in front
  legend($("#choice-ccf-legend"), [["Raw (after the calendar means)", token("--text-muted"), "bar"],
    ["Pre-whitened", varColor(s), "bar"], ["±2/√N", token("--grid"), "bar"]]);
  const side = (x, anchor, text) => ({ xref: "x", yref: "paper", x, y: 1.02, xanchor: anchor, yanchor: "bottom",
    showarrow: false, text, font: { size: 12, color: token("--text-secondary") } });
  Plotly.react($("#choice-ccf"), [
    { type: "bar", x: raw.k, y: raw.r, width: 0.85, marker: { color: token("--text-muted"), opacity: 0.45 },
      hovertemplate: "lag %{x} h: %{y:.3f}<extra>raw</extra>" },
    { type: "bar", x: white.k, y: white.r, width: 0.45, marker: { color: varColor(s) },
      hovertemplate: "lag %{x} h: %{y:.3f}<extra>pre-whitened</extra>" }],
  { ...baseLayout(), barmode: "overlay", margin: { ...baseLayout().margin, t: 30 },
    shapes: [{ type: "rect", xref: "x", yref: "paper", x0: -48.5, x1: -0.5, y0: 0, y1: 1, fillcolor: token("--surface-2"),
      opacity: 0.8, line: { width: 0 }, layer: "below" }, bandShape(whiteBand(n), -48.5, 48.5)],
    annotations: [side(-1.5, "right", "← the spread before the wind error: tested, zero in an open loop"),
      side(0.5, "left", "the spread after the wind error: the impulse response →")],
    xaxis: { ...axisStyle("Lag k (hours): the spread k hours after the wind error"), dtick: 12, range: [-49, 49], zeroline: false },
    yaxis: { ...axisStyle("Cross-correlation"), zeroline: true } }, { ...PLOT_CONFIG, displayModeBar: false });
}

// section 3: the loop test of every zone and spread (the table)
function renderChoiceLoop() {
  const pairs = SITE.zones.flatMap(z => LOOP_SPREADS.map(s => [z, s]));
  const find = (z, s, v) => (LOOP.loop || []).find(r => inSample(r) && r.zone === z && r.spread === s && r.version === v);
  const t = table(["Zone", "Spread", "Raw: Q (lags −1 to −48)", "p", "Pre-whitened: Q", "p", "Lags outside ±2/√N",
    "Pre-whitened, capped: p", "r at lag 0"],
  pairs.map(([z, s]) => {
    const raw = find(z, s, "raw"), white = find(z, s, "pre-whitened"), cap = find(z, s, "pre-whitened, capped");
    return [z, label(s), raw.q_negative.toFixed(1), pText(raw.p_negative), white.q_negative.toFixed(1), pText(white.p_negative),
      white.outside_negative ? String(white.outside_negative).split(" ").join(", ") : "none", pText(cap.p_negative),
      signed3(white.r0)];
  }));
  t.classList.add("trust-table");
  $("#choice-loop-table").replaceChildren(t, el("p", { class: "note",
    text: "Q is approximately χ²(48) in an open loop; its 5 % critical value is 65.2. Capped: the spread capped at its "
      + "1st and 99th percentiles before filtering." }));
}

// section 3: the same-hour correlation, in all hours and split by the sign of the day-ahead price
function renderChoiceHour() {
  const rows = (LOOP.same_hour || []).filter(inSample);
  const groups = ["All hours", "Day-ahead price above zero", "Day-ahead price at or below zero"];
  const get = (z, g, s) => rows.find(r => r.zone === z && r.group === g && r.spread === s);
  const t = table(["Zone", "Hours", "Number", "Share", "±2/√n", "r at lag 0: ID-BAL", "r at lag 0: DA-ID"],
    SITE.zones.flatMap(z => groups.map((g, i) => {
      const bal = get(z, g, "x_id_bal_spread"), daid = get(z, g, "x_da_id_spread");
      return bal ? [i ? "" : z, g, intText(bal.hours), pctText(bal.share), `±${whiteBand(bal.hours).toFixed(3)}`,
        signed3(bal.r0), signed3(daid?.r0)] : null;
    }).filter(Boolean)));
  t.classList.add("trust-table");
  $("#choice-hour-table").replaceChildren(t);
}

// section 4: the market changes, the weekly standard deviation of a spread, and the candidate samples
const EVENT_SHORT = { "mFRR energy activation market": "mFRR EAM", "aFRR in the imbalance price": "aFRR",
  "mFRR deadband of ±25 MW": "mFRR deadband", "15-minute day-ahead market": "15-min day-ahead" };
const SEGMENT_RULES = { "Before the new balancing market": "hourly mFRR; imbalance price from mFRR",
  "The first two weeks": "mFRR energy activation market", "Segment A": "+ aFRR in the imbalance price",
  "Segment B": "+ mFRR deadband of ±25 MW", "Segment C": "+ 15-minute day-ahead products" };
const segmentRows = () => (LOOP.options || []).filter(r => r.zone === SITE.zones[0] && r.sample.startsWith("Segment "));
const dayText = iso => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

function renderChoiceEvents() {
  const t = table(["From", "Change", "What changed"], (LOOP.market_events || []).map(e => [dayText(e.date), e.event, e.description]));
  t.classList.add("trust-table");
  $("#choice-events").replaceChildren(t);
}

function renderChoiceWeekly() {
  $("#choice-weekly-pick").replaceChildren(seg([...LOOP_SPREADS].reverse().map(s => [s, label(s)]), choiceState.weekly,
    v => { choiceState.weekly = v; renderChoiceWeekly(); }, "Spread"));
  const rows = (LOOP.weekly || []).filter(r => r.spread === choiceState.weekly);
  const localDay = iso => new Date(iso).toLocaleDateString("sv-SE", { timeZone: "Europe/Copenhagen" });
  const lastWeek = rows.map(r => r.week).sort().at(-1);
  const dataEnd = new Date(new Date(`${lastWeek}T12:00:00Z`).getTime() + 7 * 864e5).toISOString().slice(0, 10);
  const traces = SITE.zones.map(z => {
    const rs = rows.filter(r => r.zone === z);
    return { type: "scatter", mode: "lines", x: rs.map(r => r.week), y: rs.map(r => r.sd), line: { color: zoneColor(z), width: 2, shape: "hv" },
      hovertemplate: `${z}, week of %{x|%e %b %Y}: %{y:.0f} EUR/MWh<extra></extra>` };
  });
  const breaks = (SITE.hypothesis?.breaks || []).filter(b => b.column === choiceState.weekly && b.kind === "var");
  for (const z of SITE.zones) {
    const rs = rows.filter(r => r.zone === z), at = breaks.filter(b => b.zone === z).map(b => localDay(b.date));
    if (!at.length) continue;
    traces.push({ type: "scatter", mode: "markers", x: at, y: at.map(d => [...rs].reverse().find(r => r.week <= d)?.sd),
      marker: { symbol: "diamond", size: 11, color: zoneColor(z), line: { color: token("--surface-1"), width: 1.5 } },
      hovertemplate: `${z}: variance break, %{x|%e %B %Y}<extra></extra>` });
  }
  const events = LOOP.market_events || [];
  const segments = segmentRows().map(r => [r.sample.slice(-1), r.first, r.after < dataEnd ? r.after : dataEnd]);
  const shapes = [...segments.map(([, a, b], i) => ({ type: "rect", xref: "x", yref: "paper", x0: a, x1: b, y0: 0, y1: 1,
      fillcolor: token("--accent-wash"), opacity: i % 2 ? 0.55 : 0.95, line: { width: 0 }, layer: "below" })),
    ...events.map(e => ({ type: "line", xref: "x", yref: "paper", x0: e.date, x1: e.date, y0: 0, y1: 1,
      line: { color: token("--text-muted"), width: 1.2, dash: "dash" } }))];
  const mid = (a, b) => new Date((new Date(a).getTime() + new Date(b).getTime()) / 2).toISOString().slice(0, 10);
  const annotations = [...events.map((e, i) => ({ xref: "x", yref: "paper", x: e.date, y: 1, yanchor: "bottom",
      xanchor: i === 0 ? "right" : i === 1 ? "left" : "center", showarrow: false, text: EVENT_SHORT[e.event] || e.event,
      font: { size: 11, color: token("--text-muted") } })),
    ...segments.map(([name, a, b]) => ({ xref: "x", yref: "paper", x: mid(a, b), y: 0.96, yanchor: "top", showarrow: false,
      text: `<b>${name}</b>`, font: { size: 13, color: token("--accent") } }))];
  legend($("#choice-weekly-legend"), [...SITE.zones.map(z => [z, zoneColor(z), "line"]),
    ["Variance break", token("--text-secondary"), "dot"], ["Segments of the analysis year", token("--accent-wash"), "bar"]]);
  Plotly.react($("#choice-weekly"), traces, { ...baseLayout(), shapes, annotations, margin: { l: 64, r: 16, t: 24, b: 40 },
    xaxis: { ...axisStyle(""), type: "date", tickformat: "%b %Y", dtick: "M2", range: ["2024-12-30", dataEnd] },
    yaxis: { ...axisStyle("Standard deviation (EUR/MWh)"), rangemode: "tozero" } }, { ...PLOT_CONFIG, displayModeBar: false });
}

const SAMPLE_OPTIONS = [  // [name, samples (options.csv), what it assumes, basis in Madsen (2008), role]
  ["Segment A only", ["Segment A"], "No rule change inside, but only spring, and too few hours for the later comparisons",
    "One stationary process (Theorem 8.1)", "Too short; no winter"],
  ["Segments A and B together", ["A and B"], "One process across the mFRR deadband of 2 June; spring and summer only",
    "Theorem 8.1", "Replaced by option 3"],
  ["The analysis year, split at the rule changes", ["Segment A", "Segment B", "Segment C"],
    "Each segment has its own calendar means, noise and variance; the response is shared only where the F-test allows it",
    "Feasible GLS (5.6.4); weighted least squares (ch. 3); F-test for a lower order (6.100)", "Chosen"],
  ["The analysis year with intervention terms", ["Analysis year"],
    "One response for the whole year, with step changes in the mean at the rule changes", "Intervention models (8.9)",
    "Not used: it assumes the response does not change"],
  ["Coefficients that change over time", ["Analysis year"],
    "No fixed boundaries; the data show when the response changes, also at changes without a known date",
    "Recursive least squares with forgetting (11.1.1); time-varying parameters (11.5)", "Later: a check of where changes happen"],
  ["All the data, with the earlier hours as two more segments", ["Before the new balancing market", "The first two weeks"],
    "As option 3, plus the old balancing market, where the imbalance price equals the day-ahead price in about half "
    + "the hours, and two weeks of transition without aFRR in the imbalance price",
    "As option 3", "Not used for the model: another price formation, and too few hours of transition; sections 1 to 3 "
    + "use all the data"],
];

function renderChoiceOptions() {
  const get = (z, s) => (LOOP.options || []).find(r => r.zone === z && r.sample === s);
  const t = table(["Option", "Hours", ...SITE.zones.map(z => `ID-BAL st. dev., ${z}`), "What it assumes", "Basis in Madsen", "Role"],
    SAMPLE_OPTIONS.map(([name, samples, assumes, basis, role], i) => [
      el("div", {}, el("b", { text: `${i + 1}. ${name}` }),
        el("div", { class: "option-sample", text: samples.map(s => get(SITE.zones[0], s)?.period || s).join(" · ") })),
      samples.map(s => intText(get(SITE.zones[0], s)?.hours ?? 0)).join(" / "),
      ...SITE.zones.map(z => samples.map(s => intText(get(z, s)?.id_bal_sd ?? 0)).join(" / ")), assumes, basis, role]));
  t.classList.add("trust-table", "option-table");
  t.querySelectorAll("tbody tr")[2]?.classList.add("current");
  $("#choice-options-table").replaceChildren(t, el("p", { class: "note", text: "Hours and standard deviations in "
    + "EUR/MWh, for the analysis year 19 March 2025 to 18 March 2026 and the periods around it; with several periods, "
    + "one value per period." }));
}

// section 4: the periods between the rule changes, the F-tests across the segments, and the estimates per segment
function renderChoiceSegments() {
  const z0 = SITE.zones[0], get = (z, s) => (LOOP.options || []).find(r => r.zone === z && r.sample === s);
  const periods = ["Before the new balancing market", "The first two weeks", "Segment A", "Segment B", "Segment C"];
  const byZone = (s, f) => SITE.zones.map(z => f(get(z, s)));
  const overview = table(["Period", "Rules", "Hours", ...SITE.zones.map(z => `St. dev., ${z}`),
    ...SITE.zones.map(z => `Median abs. dev., ${z}`), ...SITE.zones.map(z => `No regulation, ${z}`)],
  periods.filter(s => get(z0, s)?.hours).map(s => [
    el("div", {}, el("b", { text: s }), el("div", { class: "option-sample", text: get(z0, s).period })), SEGMENT_RULES[s] || "",
    intText(get(z0, s).hours), ...byZone(s, r => intText(r.id_bal_sd)), ...byZone(s, r => r.id_bal_mad.toFixed(1)),
    ...byZone(s, r => pctText(r.no_regulation))]));
  overview.classList.add("trust-table", "option-table");
  $("#choice-segment-overview").replaceChildren(el("h3", { class: "card-title", text: "ID-BAL between the rule changes (EUR/MWh)" }),
    overview, el("p", { class: "note", text: "Median abs. dev.: the median absolute deviation from the median, which the "
      + "extreme hours do not move. No regulation: the share of hours whose imbalance price equals the day-ahead price." }));

  const tests = LOOP.segment_tests || [], segs = LOOP.segments || [];
  if (!tests.length) { missing($("#choice-segment-tests"), "open_loop"); return; }
  const test = (z, s, v, set) => tests.find(r => r.zone === z && r.spread === s && r.version === v && r.segments === set);
  const pairs = SITE.zones.flatMap(z => LOOP_SPREADS.map(s => [z, s]));
  const all = [...new Set(tests.map(r => r.segments))][0];
  const t1 = table(["Zone", "Spread", `F (${all})`, "df", "p", "p, A against B", "p, B against C", "p, capped", "Decision"],
    pairs.map(([z, s]) => {
      const r = test(z, s, "as observed", all), ab = test(z, s, "as observed", "A, B"), bc = test(z, s, "as observed", "B, C");
      const cap = test(z, s, "capped", all);
      return r ? [z, label(s), r.F.toFixed(2), `${r.df1}, ${intText(r.df2)}`, pText(r.p), ab ? pText(ab.p) : "–",
        bc ? pText(bc.p) : "–", cap ? pText(cap.p) : "–", r.p < 0.05 ? "One response per segment" : "Pooled"] : null;
    }).filter(Boolean));
  t1.classList.add("trust-table");
  $("#choice-segment-tests").replaceChildren(el("h3", { class: "card-title", text: "Is the response the same in every segment?" }),
    t1, el("p", { class: "note", text: "F-test for a lower model order (eq. 6.100) on the data filtered with each segment's "
      + "noise model and weighted by 1/σ̂ of the segment. Capped: the spread capped at its 1st and 99th percentiles in "
      + "each segment. Decision at the 5 % level, on the data as observed." }));

  const w = (r, k) => {  // per 100 MW, two decimals below 1 (DA-ID), one above (ID-BAL)
    const x = 100 * r[`w${k}`], se = 100 * r[`se${k}`], d = Math.abs(x) < 1 && se < 1 ? 2 : 1;
    const v = Number(x.toFixed(d));
    return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(d)} ± ${se.toFixed(d)}`;
  };
  const t2 = table(["Zone", "Spread", "Segment", "Hours", "Noise AR order", "Residual st. dev.", "Residual check, p",
    "ω₀: same hour", "ω₁: 1 hour later", "ω₂: 2 hours later"],
  pairs.flatMap(([z, s]) => {
    const rows = segs.filter(r => r.zone === z && r.spread === s && r.version === "as observed");
    const pooled = test(z, s, "as observed", all);
    return [...rows.map((r, i) => [i ? "" : z, i ? "" : label(s), el("div", {}, el("b", { text: r.segment }),
      el("div", { class: "option-sample", text: r.period })), intText(r.hours), String(r.noise_order), r.sigma.toFixed(1),
    pText(r.q24_p), w(r, 0), w(r, 1), w(r, 2)]),
    ...(pooled ? [["", "", el("b", { text: "Pooled" }), intText(pooled.hours), "", "", "", w(pooled, 0), w(pooled, 1), w(pooled, 2)]] : [])];
  }));
  t2.classList.add("trust-table", "segment-table");
  $("#choice-segment-estimates").replaceChildren(el("h3", { class: "card-title", text: "The response in each segment" }), t2,
    el("p", { class: "note", text: "ω in EUR/MWh per 100 MW of wind forecast error, ± one standard error; b = 0, r = 0, "
      + "s = 2 (provisional). Residual check: the portmanteau test on 24 lags of the residuals. Pooled: one shared "
      + "response, each segment with its own calendar means and noise." }));
}

/* the diagrams of Choosing the model (inline SVG, colours from the variables' tokens) */
function svgArrow(x1, y1, x2, y2, cls = "", color = null) {  // a straight arrow with its head at (x2, y2)
  const a = Math.atan2(y2 - y1, x2 - x1), L = 9, W = 4.5;
  const bx = x2 - L * Math.cos(a), by = y2 - L * Math.sin(a);
  return svg("g", { class: `cl-arrow ${cls}`, ...(color ? { style: `color:${color}` } : {}) },
    svg("path", { d: `M${x1},${y1} L${bx},${by}` }),
    svg("path", { class: "cl-head", d: `M${x2},${y2} L${bx - W * Math.sin(a)},${by + W * Math.cos(a)} L${bx + W * Math.sin(a)},${by - W * Math.cos(a)} Z` }));
}

function svgPathArrow(points, cls = "", color = null) {  // an arrow along straight segments [[x, y], ...]
  const [px, py] = points.at(-2), [x2, y2] = points.at(-1);
  const a = Math.atan2(y2 - py, x2 - px), L = 9, W = 4.5, bx = x2 - L * Math.cos(a), by = y2 - L * Math.sin(a);
  const d = points.slice(0, -1).map(([x, y], i) => `${i ? "L" : "M"}${x},${y}`).join(" ") + ` L${bx},${by}`;
  return svg("g", { class: `cl-arrow ${cls}`, ...(color ? { style: `color:${color}` } : {}) }, svg("path", { d }),
    svg("path", { class: "cl-head", d: `M${x2},${y2} L${bx - W * Math.sin(a)},${by + W * Math.cos(a)} L${bx + W * Math.sin(a)},${by - W * Math.cos(a)} Z` }));
}

function svgParts(x, y, parts, cls = "", attrs = {}) {  // text with real subscripts: parts = [[base, sub], ...]
  const kids = [];
  parts.forEach(([base, low], i) => {
    kids.push(svg("tspan", { ...(i && parts[i - 1][1] ? { dy: -4 } : {}), text: base }));
    if (low) kids.push(svg("tspan", { dy: 4, class: "sub", text: low }));
  });
  return svg("text", { x, y, class: cls, ...attrs }, ...kids);
}

function clBox(x, y, w, h, lines, { color = null, plain = false, title = null } = {}) {  // a box with centred lines;
  // a line is [text, class] or [[[base, sub], ...], class]
  const step = 18, top = y + h / 2 - ((lines.length - 1) * step) / 2 + 5;
  return svg("g", { class: `cl-box${plain ? " plain" : ""}`, ...(color ? { style: `--c:${color}` } : {}) },
    title ? svg("title", { text: title }) : null,
    svg("rect", { x, y, width: w, height: h, rx: 9 }),
    ...lines.map(([text, cls], i) => (typeof text === "string"
      ? svg("text", { x: x + w / 2, y: top + i * step, class: cls || "", text })
      : svgParts(x + w / 2, top + i * step, text, cls || ""))));
}

function clFrac(cx, cy, num, den) {  // a fraction centred at (cx, cy): numerator, line, denominator
  const w = Math.max(num.length, den.length) * 8.5 + 6;
  return svg("g", { class: "cl-frac" }, svg("text", { class: "cl-sym", x: cx, y: cy - 6, text: num }),
    svg("line", { x1: cx - w / 2, x2: cx + w / 2, y1: cy, y2: cy }), svg("text", { class: "cl-sym", x: cx, y: cy + 17, text: den }));
}

function clSum(cx, cy) {
  return svg("g", { class: "cl-sum" }, svg("circle", { cx, cy, r: 13 }), svg("text", { x: cx, y: cy + 5.5, text: "+" }));
}

function svgFigure(box, w, h, labelText, ...children) {
  $(box).replaceChildren(svg("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": labelText }, ...children));
}

function drawStartScheme() {  // section 0: the question, the model classes of Madsen (2008, section 1.3), and the checks
  const wind = varColor(LOOP_WIND), spread = varColor("x_id_bal_spread"), accent = token("--accent");
  const models = [  // [name, chapter, what it describes, role here (two lines), highlighted]
    ["Static regression", "chapter 3", "same hour, no dynamics", ["not enough:", "ignores the dynamics"]],
    ["ARMA", "chapter 5", "one series, its own past", ["used for the noise N", "and the filter"]],
    ["Transfer function", "chapter 8", "input → output", ["chosen if the loop", "is open (third check)"], true],
    ["VAR / VARMA", "chapter 9", "all variables together", ["step 1; needed if the", "loop is closed"]],
    ["State space, adaptive", "chapters 10 and 11", "changing parameters", ["extension, for the", "rule changes of 2025"]]];
  const checks = [  // [question, answer, where]
    ["Are the series stationary?", "Yes: no differencing", "section 1"],
    ["Does the input have memory?", "Yes: pre-whiten first", "section 2"],
    ["Does the spread feed back?", "No: the loop is open", "section 3"],
    ["Is the relation stable?", "Not fully: three segments", "section 4"]];
  const MW = 164, MG = 10, M0 = 20, CW = 200, CG = 12, C0 = 32, cx = i => C0 + i * (CW + CG) + CW / 2;
  svgFigure("#choice-start-scheme", 900, 500,
    "From the question to the model: what the study wants to find, the models of the book, and the checks that decide",
    // 1: the question as an input-output system (Madsen Figure 1.5, eq. 1.16)
    svg("text", { class: "cl-title", x: 10, y: 20, text: "A · What the study wants to find" }),
    clBox(40, 44, 190, 56, [["Wind forecast error", "cl-name"], [[["X", "t"]], "cl-sym"]], { color: wind }),
    svgArrow(230, 72, 318, 72),
    clBox(320, 44, 220, 56, [["Its effect on the spread", "cl-name"], [[["h(B) = h", "0"], [" + h", "1"], ["B + …", ""]], "cl-sym"]],
      { plain: true }),
    svgArrow(540, 72, 618, 72),
    clSum(632, 72),
    svgArrow(632, 34, 632, 57),
    svgParts(642, 40, [["N", "t"], [": everything else", ""]], "cl-note"),
    svgArrow(645, 72, 708, 72),
    clBox(710, 44, 170, 56, [["Spread", "cl-name"], [[["Y", "t"]], "cl-sym"]], { color: spread }),
    svgParts(450, 128, [["The aim is h", "k"], [": how much the spread moves k hours after a wind forecast error, and for how long", ""]],
      "cl-note mid"),
    // 2: the model classes of the book
    svg("text", { class: "cl-title", x: 10, y: 168, text: "B · The models the book offers (section 1.3)" }),
    ...models.flatMap(([name, chapter, what, role, chosen], i) => {
      const x = M0 + i * (MW + MG);
      return [clBox(x, 182, MW, 76, [[name, "cl-name"], [chapter, ""], [what, ""]], chosen ? { color: accent } : { plain: true }),
        ...role.map((line, k) => (i === 1 && k === 0
          ? svgParts(x + MW / 2, 278 + k * 16, [["used for the noise N", "t"]], "cl-note mid")
          : svg("text", { class: "cl-note mid", x: x + MW / 2, y: 278 + k * 16, text: line })))];
    }),
    // 3: the checks on the data, and the model they lead to
    svg("text", { class: "cl-title", x: 10, y: 336, text: "C · What the data must show to choose between them" }),
    ...checks.flatMap(([q, answer, where], i) => [
      clBox(C0 + i * (CW + CG), 350, CW, 74, [[q, "cl-name"], [answer, ""], [where, ""]], { plain: true })]),
    svg("g", { class: "cl-arrow" }, svg("path", { d: `${checks.map((_, i) => `M${cx(i)},424 V440`).join(" ")} M${cx(0)},440 H${cx(3)}` })),
    svgArrow(450, 440, 450, 452),
    clBox(250, 454, 400, 42, [["Box–Jenkins transfer function model (sections 5 to 12)", "cl-name"]], { color: accent }));
}

function drawLoopDiagram() {  // section 3: the closed loop (Madsen Figure 9.1) next to the open loop (Figure 8.2)
  const wind = varColor(LOOP_WIND), fb = token("--series-4");
  const panel = (x0, closed) => [
    svg("text", { class: "cl-title", x: x0 + 10, y: 22, text: closed ? "Closed loop: a VAR (chapter 9)" : "Open loop: a transfer function (chapter 8)" }),
    clBox(x0 + 10, 78, 160, 56, [["Wind forecast error", "cl-name"], [[["X", "t"]], "cl-sym"]], { color: wind }),
    clBox(x0 + 250, 78, 160, 56, [["Spread", "cl-name"], [[["Y", "t"]], "cl-sym"]], { plain: true }),
    svgArrow(x0 + 170, 106, x0 + 248, 106),
    svgParts(x0 + 209, 96, closed ? [["h", "1"], ["(B)", ""]] : [["h(B)", ""]], "cl-sym"),
    svgArrow(x0 + 330, 44, x0 + 330, 76),
    svgParts(x0 + 338, 52, [["N", closed ? "1,t" : "t"]], "cl-note"),
    ...(closed ? [svgArrow(x0 + 90, 44, x0 + 90, 76), svgParts(x0 + 98, 52, [["N", "2,t"]], "cl-note"),
      svgPathArrow([[x0 + 330, 136], [x0 + 330, 176], [x0 + 90, 176], [x0 + 90, 138]], "feedback", fb),
      svgParts(x0 + 210, 168, [["h", "2"], ["(B)", ""]], "cl-sym"),
      svg("text", { class: "cl-note mid", x: x0 + 210, y: 200, text: "feedback: the spread moves the wind error" }),
      svg("text", { class: "cl-note mid", x: x0 + 210, y: 230, text: "neither variable is the input: model both together" })]
      : [svgParts(x0 + 210, 168, [["h", "2"], ["(B) = 0: no way back from the spread", ""]], "cl-note mid"),
        svgParts(x0 + 210, 200, [["N", "t"], [" uncorrelated with the wind error", ""]], "cl-note mid"),
        svg("text", { class: "cl-note mid", x: x0 + 210, y: 230, text: "the wind error is the input, the spread the output" })]),
  ];
  svgFigure("#choice-loops", 900, 250, "A closed loop, with feedback from the spread to the wind error, and an open loop without it",
    ...panel(0, true), svg("line", { class: "cl-axis", x1: 450, x2: 450, y1: 10, y2: 240 }), ...panel(470, false));
}

function drawPrewhitenDiagram() {  // section 2: the same filter pi(B) for the input and the output (Madsen 8.4)
  const wind = varColor(LOOP_WIND), spread = varColor("x_id_bal_spread");
  const row = (y, name, sym, color, outName, outSym, note) => [
    clBox(20, y, 200, 56, [[name, "cl-name"], [sym, "cl-sym"]], { color }),
    svgArrow(220, y + 28, 288, y + 28),
    clBox(290, y + 4, 110, 48, [["π(B)", "cl-sym"]], { plain: true }),
    svgArrow(400, y + 28, 468, y + 28),
    clBox(470, y, 210, 56, [[outName, "cl-name"], [outSym, "cl-sym"]], { color }),
    svg("text", { class: "cl-note", x: 470, y: y + 72, text: note }),
  ];
  svgFigure("#choice-prewhite-diagram", 900, 250, "Pre-whitening: the wind error and the spread pass through the same filter",
    ...row(20, "Wind forecast error", [["X", "t"]], wind, "Its innovations (white noise)", [["α", "t"], [" = π(B) X", "t"]],
      "what its own past cannot predict"),
    ...row(140, "Spread", [["Y", "t"]], spread, "The filtered spread", [["β", "t"], [" = π(B) Y", "t"]],
      "the same filter: h(B) is unchanged"),
    svg("path", { class: "cl-link", d: "M345,72 V144" }),
    svg("text", { class: "cl-note", x: 352, y: 112, text: "the same filter" }),
    svgPathArrow([[680, 48], [720, 48], [720, 104], [736, 104]]),
    svgPathArrow([[680, 168], [720, 168], [720, 128], [736, 128]]),
    clBox(738, 84, 150, 64, [[[["corr(α", "t"], [", β", "t+k"], [")", ""]], "cl-sym"], [[["∝ h", "k"], [", the response", ""]], "cl-name"]],
      { plain: true }));
}

function drawTfDiagram() {  // the new model, section 1: the transfer-function model (Madsen Figure 8.3) with our variables
  const wind = varColor(LOOP_WIND), spread = varColor("x_id_bal_spread");
  svgFigure("#choice-tf-diagram", 900, 260, "The transfer-function model: the wind error through the transfer function, plus the noise",
    clBox(20, 22, 150, 52, [["White noise", "cl-name"], [[["ε", "t"]], "cl-sym"]], { plain: true }),
    svgArrow(170, 48, 268, 48),
    svg("g", { class: "cl-box plain" }, svg("rect", { x: 270, y: 12, width: 130, height: 72, rx: 9 })), clFrac(335, 50, "θ(B)", "φ(B)"),
    svgPathArrow([[400, 48], [640, 48], [640, 162]]),
    svgParts(450, 38, [["N", "t"], [": everything else that moves the spread", ""]], "cl-note"),
    clBox(20, 150, 150, 56, [["Wind forecast error", "cl-name"], [[["X", "t"]], "cl-sym"]], { color: wind }),
    svgArrow(170, 178, 268, 178),
    svg("g", { class: "cl-box", style: `--c:${wind}` }, svg("rect", { x: 270, y: 138, width: 160, height: 80, rx: 9 })),
    clFrac(350, 178, "ω(B) Bᵇ", "δ(B)"),
    svgArrow(430, 178, 625, 178),
    clSum(640, 178),
    svgArrow(653, 178, 728, 178),
    clBox(730, 150, 150, 56, [["Spread", "cl-name"], [[["Y", "t"]], "cl-sym"]], { color: spread }),
    svg("text", { class: "cl-note mid", x: 95, y: 236, text: "the input" }),
    svg("text", { class: "cl-note mid", x: 350, y: 240, text: "the transfer function: how much, when, how long" }),
    svg("text", { class: "cl-note mid", x: 805, y: 236, text: "the output" }));
}

function drawResponseShapes() {  // the new model, section 2: transfer functions and their impulse responses (Madsen Figure 8.4)
  const c = varColor("x_id_bal_spread");
  const shapes = [[[["ω", "0"]], "b = 0, r = 0, s = 0", "one hour only", [1]],
    [[["ω", "0"], [" + ω", "1"], ["B", ""]], "b = 0, r = 0, s = 1", "two hours, then nothing", [1, 0.55]],
    [[["ω", "0"], [" / (1 + δ", "1"], ["B)", ""]], "b = 0, r = 1, s = 0", "shrinks by the same factor each hour",
      [1, 0.7, 0.49, 0.34, 0.24, 0.17, 0.12, 0.08]],
    [[["B² ω", "0"], [" / (1 + δ", "1"], ["B)", ""]], "b = 2, r = 1, s = 0", "starts two hours later", [0, 0, 1, 0.7, 0.49, 0.34, 0.24, 0.17]]];
  const W = 225, base = 150, H = 80, dx = 22;
  svgFigure("#choice-shapes", 900, 230, "Four transfer functions and the impulse responses they produce",
    ...shapes.flatMap(([f, orders, note, h], i) => {
      const x0 = i * W + 22;
      return [svgParts(x0 + 90, 26, f, "cl-sym"),
        svg("text", { class: "cl-note mid", x: x0 + 90, y: 46, text: orders }),
        svg("line", { class: "cl-axis", x1: x0, x2: x0 + 185, y1: base, y2: base }),
        ...h.flatMap((v, k) => (v ? [svg("line", { class: "cl-stem", style: `--c:${c}`, x1: x0 + 10 + k * dx, x2: x0 + 10 + k * dx, y1: base, y2: base - v * H }),
          svg("circle", { class: "cl-dot", style: `--c:${c}`, cx: x0 + 10 + k * dx, cy: base - v * H, r: 3.5 })] : [])),
        ...[0, 2, 4, 6].map(k => svg("text", { class: "cl-note mid", x: x0 + 10 + k * dx, y: base + 18, text: `${k}` })),
        svg("text", { class: "cl-note mid", x: x0 + 90, y: base + 40, text: `k (hours): ${note}` })];
    }));
}

function drawTfLanes() {  // the new model, section 3: how one hour of ID-BAL is explained by a transfer function with
  // b = 0, s = 2, drawn as the equation itself: Y_t = ω0·X_t + ω1·X_t−1 + ω2·X_t−2 + N_t, each term a box with its
  // name above it and its hour below it
  const wind = LOOP_WIND, bal = "x_id_bal_spread";
  const TOP = 52, H = 40, mid = TOP + H / 2, NAME = 30, HOUR = TOP + H + 22;
  const yBox = [60, 110], xBoxes = [220, 388, 556], XW = 130, nBox = [724, 110];  // [x, width] and the x of each wind box
  const centre = (x, w) => x + w / 2, xEnd = xBoxes[2] + XW;
  const name = (x, text, fill) => svg("text", { class: "ln-name", x, y: NAME, style: `fill:${fill}; text-anchor: middle`, text });
  const hour = (x, text) => svg("text", { class: "ln-axis", x, y: HOUR, text });
  const op = (x, text) => svg("text", { class: "ln-extra", x, y: mid + 5, style: "text-anchor: middle; font-size: 18px", text });
  const n = (LOOP.calendar || []).find(r => r.sample === mainSample() && r.series === bal)?.hours;
  svgFigure("#choice-lanes", 900, HOUR + 12, "ID-BAL in hour t equals the response to the wind error in hours t, t−1 and t−2, plus the noise",
    // the hour explained: Y_t
    name(centre(...yBox), label(bal), varInk(bal)),
    svg("g", { class: "ln-target on", style: varStyle(bal) }, svg("rect", { x: yBox[0], y: TOP, width: yBox[1], height: H, rx: 8 }),
      svgSym(centre(...yBox), mid + 4, "Y", "t", "ln-sym")),
    hour(centre(...yBox), "hour t"),
    op((yBox[0] + yBox[1] + xBoxes[0]) / 2, "="),
    // the response to the wind error: one box per hour, with a brace and the name above the three
    name((xBoxes[0] + xEnd) / 2, label(wind), varInk(wind)),
    svg("path", { class: "ln-brace", d: `M${xBoxes[0]},${NAME + 14} v-5 H${xEnd} v5` }),
    ...xBoxes.flatMap((x, k) => [
      ...(k ? [op(x - (xBoxes[1] - xBoxes[0] - XW) / 2, "+")] : []),
      svg("g", { class: "ln-cell", style: `--c:${varColor(wind)}` },
        svg("title", { text: `ω${k}: the response of ID-BAL to the wind error ${k ? `${k} hour${k > 1 ? "s" : ""} earlier` : "of the same hour"}` }),
        svg("rect", { x, y: TOP, width: XW, height: H, rx: 8 }),
        svgParts(centre(x, XW), mid + 5, [["ω", String(k)], [" · X", k ? `t−${k}` : "t"]], "ln-sym")),
      hour(centre(x, XW), ["hour t", "1 hour before", "2 hours before"][k])]),
    // the noise
    op((xEnd + nBox[0]) / 2, "+"),
    name(centre(...nBox), "Noise", token("--text-secondary")),
    svg("g", { class: "ln-target", style: `--c:${token("--text-secondary")}` },
      svg("rect", { x: nBox[0], y: TOP, width: nBox[1], height: H, rx: 8 }), svgSym(centre(...nBox), mid + 4, "N", "t", "ln-sym")),
    hour(centre(...nBox), "the spread's own memory"));
  $("#choice-tiles").replaceChildren(...[
    ["VAR, step 1", "76", "coefficients in the ID-BAL equation: 1 + 3 × 25 lags"],
    ["Transfer function, example", "3", "response coefficients ω₀, ω₁, ω₂, plus a few in the noise model"],
    ["Sample", n ? intText(n) : "–", `hours, ${mainSample() || "the analysis year"}`],
  ].map(([name, value, note]) => el("div", { class: "tile" }, el("div", { class: "tile-label", text: name }),
    el("div", { class: "tile-value", text: value }), el("div", { class: "tile-note", text: note }))));
}

function drawBoxJenkinsCycle() {  // the new model, section 4: identification, estimation, model checking, and back (Madsen Figure 6.1)
  const fb = token("--series-4"), boxes = [["Identification", "b, r, s and the noise model"], ["Estimation", "prediction error method"],
    ["Model checking", "white residuals? (8.7)"]];
  svgFigure("#choice-cycle", 920, 190, "The model-building cycle: identification, estimation, model checking, and back",
    ...boxes.flatMap(([name, sub], i) => [clBox(40 + i * 290, 30, 210, 60, [[name, "cl-name"], [sub, ""]], { plain: true }),
      i < 2 ? svgArrow(250 + i * 290, 60, 328 + i * 290, 60) : null]),
    svgArrow(830, 60, 905, 60),
    svg("text", { class: "cl-note mid", x: 868, y: 48, text: "passes" }),
    svgPathArrow([[725, 92], [725, 140], [145, 140], [145, 94]], "feedback", fb),
    svg("text", { class: "cl-note mid", x: 435, y: 162, text: "a check fails: identify the model again" }));
}

/* ---------- findings so far: the main result and the model's checks, step by step ---------- */
function renderFindings() {
  const steps = (VAR.steps || []).map(s => s.step);
  if (!steps.length) { missing($("#find-checks"), "var_step_0"); return; }
  const zones = SITE.zones;
  const WIND = "c_wind_total_err", DEMAND = "c_load_err", ID_BAL = "x_id_bal_spread", DA_ID = "x_da_id_spread";
  const at = (key, s, z, f) => (VAR[key] || []).find(r => r.step === s && r.zone === z && f(r));
  const chosen = (s, z) => at("checks", s, z, r => r.chosen);
  const test = (s, z, a, b) => at("granger", s, z, r => r.chosen && r.causing === a && r.caused === b);
  const peak = (s, z, a, b) => at("sensitivity_irf", s, z, r => r.version === "as is" && r.impulse === a && r.response === b)?.peak;

  // the two charts: one bar per zone and step
  const bars = (box, legendBox, value, yTitle, limit = null) => {
    legend($(legendBox), [...zones.map(z => [z, zoneColor(z), "bar"]),
      ...(limit ? [["5 % significance limit", token("--text-secondary"), "dashed"]] : [])]);
    Plotly.react($(box), [...zones.map(z => ({ type: "bar", name: z, x: steps.map(stepLabel), y: steps.map(s => value(s, z)),
      marker: { color: zoneColor(z) }, hovertemplate: `${z}, %{x}: %{y:.2f}<extra></extra>` })),
    ...(limit ? [{ type: "scatter", mode: "lines", x: steps.map(stepLabel), y: steps.map(limit), line: { color: token("--text-secondary"),
      width: 1.5, dash: "dash" }, hovertemplate: "5 % limit: %{y:.2f}<extra></extra>" }] : [])], {
      ...baseLayout(), barmode: "group", bargap: 0.35, hovermode: "closest", margin: { l: 56, r: 12, t: 10, b: 36 },
      xaxis: { ...axisStyle(""), type: "category" }, yaxis: { ...axisStyle(yTitle), rangemode: "tozero" } }, PLOT_CONFIG);
  };
  bars("#find-strength", "#find-strength-legend", (s, z) => { const g = test(s, z, WIND, ID_BAL); return g ? g.stat / g.df : null; },
    "Strength W / p", s => { const g = test(s, zones[0], WIND, ID_BAL); return g ? g.crit / g.df : null; });
  bars("#find-response", "#find-response-legend", (s, z) => { const v = peak(s, z, WIND, ID_BAL); return v == null ? null : Math.abs(v); },
    "EUR/MWh lower");

  // the table: one column per step (the planned ones greyed), each cell DK1 above DK2
  const planned = [...document.querySelectorAll("#var-ladder .fb-step[data-step]")].map(li => li.dataset.step).filter(s => !steps.includes(s));
  const adds = s => $(`#var-ladder .fb-step[data-step="${s}"] b`)?.textContent || "";
  const stationary = (s, z) => {  // the step's variables that pass ADF and KPSS, as the step's model sees them
    const step = VAR.steps.find(x => x.step === s), endo = step.endogenous.split(", ");
    const mine = ((step.dummies ? TESTS.after : TESTS.levels) || []).filter(r => r.zone === z && endo.includes(r.series));
    if (!mine.length) return null;
    const ok = mine.filter(r => r.decision === "STATIONARY").length;
    return el("span", { class: `decision ${ok === mine.length ? "good" : "warning"}`, text: `${ok} of ${mine.length}` });
  };
  const pValue = (a, b) => (s, z) => { const g = test(s, z, a, b); return g ? (g.p_value < 0.05 ? el("b", { text: fmtP(g.p_value) }) : fmtP(g.p_value)) : null; };
  const groups = [
    ["The model", [
      ["What the step adds", null, adds],
      ["Exogenous columns (dummies + controls)", (s, z) => (chosen(s, z) ? String(chosen(s, z).k_exog ?? 0) : null)]]],
    ["The model's checks", [
      ["Variables that pass the stationarity tests", stationary],
      ["Leftover pattern: portmanteau ÷ its 5 % limit", (s, z) => { const c = chosen(s, z); return c ? (c.white_stat / c.white_crit).toFixed(2) : null; }],
      ["Shocks fade: largest modulus (stable below 1)", (s, z) => chosen(s, z)?.modulus.toFixed(3) ?? null]]],
    ["The hypothesis", [
      ["Wind → ID-BAL: strength W / p", (s, z) => { const g = test(s, z, WIND, ID_BAL); return g ? (g.stat / g.df).toFixed(2) : null; }],
      ["Wind → ID-BAL: p-value", pValue(WIND, ID_BAL)],
      ["Wind → ID-BAL: largest response (EUR/MWh)", (s, z) => { const v = peak(s, z, WIND, ID_BAL); return v == null ? null : `${v > 0 ? "+" : "−"}${fmt(Math.abs(v))}`; }],
      ["Wind → DA-ID: p-value", pValue(WIND, DA_ID)],
      ["Demand → ID-BAL: p-value", pValue(DEMAND, ID_BAL)]]],
    ["How much of ID-BAL the model explains", [
      ["ID-BAL explained (R²)", (s, z) => { const r = at("sensitivity", s, z, x => x.version === "as is"); return r ? `${(100 * r.r2_x_id_bal_spread).toFixed(1)} %` : null; }]]],
  ];
  const cols = steps.length + planned.length;
  const cell = (perZone, single, s) => el("td", {}, ...(single ? [el("span", { class: "find-adds", text: single(s) })]
    : zones.map(z => el("div", { class: "find-cell" }, zoneDot(z), perZone(s, z) ?? "–"))));
  $("#find-checks").replaceChildren(el("table", { class: "stats find-table" },
    el("thead", {}, el("tr", {}, el("th", { class: "left", text: "" }), ...steps.map(s => el("th", { text: stepLabel(s) })),
      ...planned.map(s => el("th", { class: "planned" }, `${stepLabel(s)} `, el("span", { class: "planned-tag", text: "planned" }))))),
    el("tbody", {}, ...groups.flatMap(([title, rows]) => [
      el("tr", { class: "find-group" }, el("td", { class: "left", colspan: String(cols + 1), text: title })),
      ...rows.map(([name, perZone, single]) => el("tr", {}, el("td", { class: "left find-name", text: name }),
        ...steps.map(s => cell(perZone, single, s)),
        ...planned.map(s => el("td", { class: "planned" }, single ? el("span", { class: "find-adds", text: single(s) }) : "")))),
    ]))));
}

function withSub(text, sub, sup) {  // "text" with a subscript (and a superscript), as nodes
  return [document.createTextNode(text), el("sub", { text: sub }), sup ? el("sup", { text: sup }) : null];
}

function renderVarModel(endo, exo, dum, p, chosen) {  // the size of the model (both zones), its vectors and
  // matrices, its equations; p: the AIC lag order when it is the same in every zone, else null
  const K = endo.length;
  const m = z => chosen(z)?.k_controls ?? exo.length;  // the controls a zone uses
  const nd = z => chosen(z)?.k_dummies ?? 0;            // the dummy columns (34)
  const perEq = z => (chosen(z) ? 1 + K * chosen(z).p + (chosen(z).k_exog ?? m(z)) : null);
  const same = SITE.zones.length > 1 ? `, ${p == null ? "per zone" : `the same in ${listText(SITE.zones)}`}` : "";
  $("#var-size").replaceChildren(...[
    ["Variables", String(K), "K, one equation each"],
    ["Lags", inZones(z => String(chosen(z)?.p ?? "–")), `p, chosen by AIC${same}`],
    ["Coefficients", inZones(z => String(perEq(z) == null ? "–" : perEq(z) * K)),
      `${inZones(z => String(perEq(z) ?? "–"))} per equation: 1 constant + K × p lags`
      + (dum.length ? ` + ${inZones(z => String(nd(z)))} dummies` : "")
      + (exo.length ? ` + ${inZones(z => String(m(z)))} controls` : "")],
    ["Hours", inZones(z => chosen(z)?.T.toLocaleString("en-GB") ?? "–"), "T, used in the estimation"],
  ].map(([name, value, note]) => el("div", { class: "tile" }, el("div", { class: "tile-label", text: name }),
    el("div", { class: "tile-value", text: value }), el("div", { class: "tile-note", text: note }))));

  const vec = (cells, caption) => el("div", { class: "mx-block" },
    el("div", { class: "mx" }, ...cells.map(c => el("div", { class: "mx-cell" }, ...c))),
    el("div", { class: "mx-cap" }, ...caption));
  const short = id => label(id).replace(/ (forecast error|spread)$/, "");  // "Wind", "DA-ID", ...
  const named = (id, sub) => [el("span", { class: "eq-var", style: `color:${varInk(id)}` }, ...withSub(label(id), sub))];
  const grid = el("div", { class: "mx mx-grid", style: `grid-template-columns: repeat(${K}, auto)` },
    ...endo.flatMap((_, r) => endo.map((x, c) => el("div", { class: "mx-cell", style: `color:${varInk(x)}` },
      ...withSub("a", `${r + 1}${c + 1},i`)))));
  $("#var-shapes").replaceChildren(
    vec(endo.map(id => named(id, "t")), [...withSub("y", "t"), ` · ${K} × 1 · the variables in hour t`]),
    el("div", { class: "mx-op", text: "=" }),
    vec(endo.map((_, j) => withSub("c", String(j + 1))), [`c · ${K} × 1 · constants`]),
    el("div", { class: "mx-op", text: "+" }),
    el("div", { class: "mx-op mx-sum" }, ...withSub("Σ", "i=1", p == null ? "p" : String(p))),
    el("div", { class: "mx-block" }, grid, el("div", { class: "mx-cap" }, ...withSub("A", "i"),
      ` · ${K} × ${K} · row: equation (${endo.map(short).join(", ")}), column: variable i hours earlier`)),
    vec(endo.map(id => named(id, "t−i")), [...withSub("y", "t−i"), ` · ${K} × 1 · the variables i hours earlier`]),
    ...(dum.length ? [el("div", { class: "mx-op", text: "+" }),
      vec([["01:00"], ["02:00"], ["⋮"], ["23:00"], ["February"], ["⋮"], ["December"]],
        [...withSub("D d", "t"), ` · ${inZones(z => String(nd(z)))} dummies, each 0 or 1: the hour of the day and the month`])]
      : []),
    ...(exo.length ? [el("div", { class: "mx-op", text: "+" }),
      vec(exo.map(id => withSub(label(id).replace(/^Hydro deviation, (\w+).*$/, "Hydro, $1")
        .replace(/^Cross-border flow, /, "Flow, ").replace(/, previous hour$/, ""), "t")),
      [...withSub("B x", "t"), ` · the controls, ${inZones(z => String(m(z)))} used (only the zone's own cables)`])] : []),
    el("div", { class: "mx-op", text: "+" }),
    vec(endo.map((_, j) => withSub("u", `${j + 1},t`)), [...withSub("u", "t"), ` · ${K} × 1 · residuals`]));

  $("#var-equations").replaceChildren(...endo.map((_, j) => el("div", { class: "eq" },
    ...equationNodes(endo, exo, dum, j, p))));
}

function equationNodes(endo, exo, dum, j, p, focus = null) {  // equation j written out with the variables' names,
  // each in its colour; focus: the index of a variable whose term is highlighted (a Granger test)
  const named = (id, sub) => el("span", { class: "eq-var", style: `color:${varInk(id)}` }, ...withSub(label(id), sub));
  const term = (x, k) => [...withSub("a", `${j + 1}${k + 1},i`), " · ", named(x, "t−i")].filter(n => n != null);
  return [el("b", {}, named(endo[j], "t")), " = ", ...withSub("c", String(j + 1)), " + ",
    ...withSub("Σ", "i=1", p == null ? "p" : String(p)), " [ ",
    ...endo.flatMap((x, k) => [k ? " + " : "",
      ...(k === focus ? [el("span", { class: "eq-focus", style: `--c:${varColor(x)}` }, ...term(x, k))] : term(x, k))]),
    " ]", ...(dum.length ? [" + ", ...withSub("Σ", "k"), " ", ...withSub("δ", `${j + 1}k`), " · ", ...withSub("dummy", "k,t")] : []),
    ...(exo.length ? [" + ", ...withSub("Σ", "m"), " ", ...withSub("b", `${j + 1}m`), " · ", ...withSub("control", "m,t")] : []),
    " + ", ...withSub("u", `${j + 1},t`)].filter(x => x != null);
}

function svgSym(x, y, base, sub, cls) {  // "P" with a subscript ("DA") as SVG text, centred at x
  return svg("text", { x, y, class: cls }, svg("tspan", { text: base }), svg("tspan", { dy: 4, class: "sub", text: sub }));
}

function renderVarExoDiagram(endo, exo, dum) {  // who explains whom: the exogenous variables (dummies, controls)
  // explain the four variables (endogenous) in the same hour; the four explain each other through their past;
  // nothing explains the exogenous variables
  if (!exo.length && !dum.length) return;
  const groups = [  // the dummies, then the controls in three kinds
    ["Hour of the day", "23 dummies: 01:00 to 23:00", dum.filter(id => id === "fe_hour")],
    ["Month", "11 dummies: February to December", dum.filter(id => id === "fe_month_of_sample")],
    ["Wind ramp", "the hour before", exo.filter(id => id.includes("change"))],
    ["Hydro levels", "Norway, Sweden, Finland", exo.filter(id => id.includes("reservoir"))],
    ["Cross-border flows", "the zone's own cables", exo.filter(id => id.includes("flow"))],
  ].filter(g => g[2].length);
  const symbols = [dum.length ? "D dₜ" : null, exo.length ? "B xₜ" : null].filter(Boolean).join(" + ");
  const title = dum.length && exo.length ? "Exogenous: dummies dₜ and controls xₜ"
    : dum.length ? "Exogenous: the dummies dₜ" : "Exogenous: the controls xₜ";
  const W = 900, H = 60 + Math.max(groups.length, endo.length) * 46 + 50;
  const rowY = k => 48 + k * 46, LX = 60, RX = 560, BW = 220, BH = 34;
  const chip = (x, y, text, sub, style, cls) => svg("g", { class: `exo-chip ${cls}`, style },
    svg("rect", { x, y, width: BW, height: BH, rx: 8 }),
    svg("text", { x: x + 12, y: y + (sub ? 15 : 22), class: "exo-name", text }),
    sub ? svg("text", { x: x + 12, y: y + 28, class: "exo-sub", text: sub }) : null);
  const midL = rowY((groups.length - 1) / 2) + BH / 2, midR = rowY((endo.length - 1) / 2) + BH / 2;
  const top = rowY(0) - 26, bottom = rowY(Math.max(groups.length, endo.length) - 1) + BH;
  $("#var-exo-diagram").replaceChildren(svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": "The exogenous variables explain the four variables in the same hour; the four explain each other over time" },
    svg("defs", {}, svg("marker", { id: "exo-head", viewBox: "0 0 10 10", refX: "9", refY: "5", markerWidth: "8",
      markerHeight: "8", orient: "auto" }, svg("path", { d: "M0,0 L10,5 L0,10 z", class: "exo-head" }))),
    svg("text", { x: LX, y: top, class: "exo-title", text: title }),
    svg("text", { x: RX, y: top, class: "exo-title", text: "Endogenous: the variables yₜ" }),
    ...groups.map(([name, sub], k) => chip(LX, rowY(k), name, sub, "", "control")),
    ...endo.map((id, k) => chip(RX, rowY(k), label(id), null, varStyle(id), "endo")),
    // the exogenous variables → the four, in the same hour
    svg("path", { class: "exo-arrow", d: `M${LX + BW + 12},${midL} C${LX + BW + 120},${midL} ${RX - 120},${midR} ${RX - 12},${midR}`,
      "marker-end": "url(#exo-head)" }),
    svg("text", { x: (LX + BW + RX) / 2, y: Math.min(midL, midR) - 16, class: "exo-label", text: `${symbols}, in the same hour` }),
    svg("text", { x: (LX + BW + RX) / 2, y: Math.max(midL, midR) + 26, class: "exo-label",
      text: "one coefficient per column and equation" }),
    // the four → each other, through their past hours
    svg("path", { class: "exo-arrow", d: `M${RX + BW + 8},${rowY(0) + 10} C${RX + BW + 70},${rowY(0)} ${RX + BW + 70},${bottom} ${RX + BW + 8},${bottom - 10}`,
      "marker-end": "url(#exo-head)" }),
    svg("text", { x: RX + BW + 82, y: (rowY(0) + bottom) / 2, class: "exo-label",
      transform: `rotate(90 ${RX + BW + 82} ${(rowY(0) + bottom) / 2})`, text: "Aᵢ yₜ₋ᵢ: their past hours" }),
    // nothing goes back to the exogenous variables
    svg("path", { class: "exo-arrow back", d: `M${RX - 12},${bottom + 22} H${LX + BW + 12}`, "marker-end": "url(#exo-head)" }),
    svg("text", { x: (LX + BW + RX) / 2, y: bottom + 42, class: "exo-label",
      text: "✗ no equation for them: the model does not explain them" })));
}

function renderVarCards(endo) {  // one card per model variable: its place in y_t, formula, sign and typical size
  $("#var-cards").replaceChildren(...endo.map((id, j) => {
    const v = SITE.variables.find(x => x.id === id) || {}, info = VAR_INFO[id] || {};
    const unit = (v.unit || "").split(" (")[0];
    const stat = key => SITE.zones.map(z => el("td", { text: fmt(v.stats?.[z]?.[key]) }));
    return el("div", { class: "var-card", style: varStyle(id) },
      el("div", { class: "var-card-head" }, el("span", { class: "var-sym" }, ...withSub("y", `${j + 1},t`)),
        el("span", { class: "var-name", text: label(id) })),
      el("div", { class: "var-formula" },
        ...(info.formula || [v.definition || ""]).flatMap(x => Array.isArray(x) ? withSub(...x) : [x])),
      info.meaning ? el("p", { class: "var-meaning", text: info.meaning }) : null,
      ...(info.signs || []).map((text, k) => el("div", { class: "var-sign" },
        el("span", { class: "var-sign-tag", text: k ? "< 0" : "> 0" }), text)),
      el("table", { class: "var-stats" },
        el("thead", {}, el("tr", {}, el("th", { text: unit }), ...SITE.zones.map(z => el("th", {}, zoneDot(z), z)))),
        el("tbody", {}, el("tr", {}, el("th", { text: "Median absolute value" }), ...stat("median_abs")),
          el("tr", {}, el("th", { text: "Standard deviation" }), ...stat("sd")))));
  }));
}

function renderVarTimeline(endo) {  // the market sequence: each spread between two prices, each forecast error
  // between the day-ahead forecast and the delivery hour
  const X = [100, 340, 570, 800], LINE = 120;
  const stations = [["Day-ahead auction", "D−1, 12:00", "DA"], ["Intraday trading", "IDA1–3 and continuous", "ID"],
    ["Delivery hour", "actual wind and demand", null], ["Imbalance settlement", "after delivery", "BAL"]];
  const errors = endo.filter(id => VAR_INFO[id]?.below), spreads = endo.filter(id => VAR_INFO[id] && !VAR_INFO[id].below);
  const both = ["x_da_id_spread", "x_id_bal_spread"].every(id => endo.includes(id));
  const bracket = (id, y, up, text, dashed) => {
    const [a, b] = VAR_INFO[id].span, leg = up ? 12 : -12;
    return svg("g", { class: `tl-bracket${dashed ? " dashed" : ""}`, style: varStyle(id) },
      svg("title", { text: label(id) }),
      svg("path", { d: `M${X[a] + 8},${y + leg} V${y} H${X[b] - 8} V${y + leg}` }),
      svg("text", { x: (X[a] + X[b]) / 2, y: up ? y - 8 : y + 18, text }));
  };
  const H = LINE + 64 + errors.length * 36;
  $("#var-timeline").replaceChildren(svg("svg", { viewBox: `0 0 900 ${H}`, role: "img",
    "aria-label": "The market sequence and where each model variable is measured" },
    svg("path", { class: "tl-line", d: `M${X[0] - 60},${LINE} H${X[3] + 70}` }),
    svg("path", { class: "tl-head", d: `M${X[3] + 70},${LINE - 6} l10,6 l-10,6 z` }),
    ...(both ? [bracket("x_da_bal_spread", 30, true, "DA-BAL = DA-ID + ID-BAL (not a model variable)", true)] : []),
    ...spreads.map(id => bracket(id, 74, true, label(id))),
    ...stations.flatMap(([name, sub, price], k) => [
      svg("circle", { class: "tl-dot", cx: X[k], cy: LINE, r: 6 }),
      price ? svgSym(X[k], LINE - 14, "P", price, "tl-price") : null,
      svg("text", { class: "tl-name", x: X[k], y: LINE + 26, text: name }),
      svg("text", { class: "tl-sub", x: X[k], y: LINE + 43, text: sub })]),
    ...errors.map((id, k) => bracket(id, LINE + 76 + k * 36, false, `${label(id)}: forecast − actual`))));
}

function renderVarLanes(endo, exo, dum, p) {  // the equation chosen on the page, as lanes and written out
  const j = Math.max(0, endo.indexOf(varState.eq));
  $("#var-lanes").replaceChildren(lanesSvg(endo, exo, dum, p, j));
  $("#var-eq-line").replaceChildren(...equationNodes(endo, exo, dum, j, p));
}

function lanesSvg(endo, exo, dum, p, j, focus = null) {  // how hour t of equation j is explained, in the order of
  // the equation: y_j,t = c_j + the lags of every variable (one coefficient each, one matrix A_i per hour back,
  // from 1 hour back to p) [+ D d_t] [+ B x_t] + u_j,t; focus: the index of a variable whose lags are highlighted
  // (the others faded), as in a Granger test
  const K = endo.length;
  const lags = p == null ? [1, 2, 3] : p <= 5 ? Array.from({ length: p }, (_, k) => k + 1) : [1, 2, 3, null, p];
  const faded = r => (focus != null && r !== focus ? " ln-faded" : "");
  const tested = r => (focus != null && r === focus ? " ln-tested" : "");
  const L = 170, CW = 76, CELL = [60, 30], RH = 44, TOP = 14;
  const tx = L, start = tx + CELL[0] + 78, x0 = tx + CELL[0] + 170;  // the hour explained, the fan, the lags
  const colX = c => x0 + c * CW, rowY = r => TOP + r * RH, mid = r => rowY(r) + CELL[1] / 2;
  // the terms after the last lag, on one line: "+ D d_t + B x_t + u_j,t" (the ones the step has)
  const extras = [dum.length ? ["+ D d", "t"] : null, exo.length ? ["+ B x", "t"] : null, ["+ u", `${j + 1},t`]].filter(Boolean);
  const end = colX(lags.length - 1) + CELL[0], W = end + 40 + 62 * extras.length, H = TOP + K * RH + 58;
  const curves = endo.flatMap((id, r) => lags.map((lag, c) => lag == null ? null : svg("path", { class: `ln-curve${faded(r)}`,
    style: `stroke:${varColor(id)}`, d: `M${start},${mid(j)} C${start + 50},${mid(j)} ${x0 - 40},${mid(r)} ${colX(c)},${mid(r)}` })));
  const cells = endo.flatMap((id, r) => [
    svg("text", { class: `ln-name${r === j ? "" : faded(r)}`, x: L - 14, y: mid(r) + 4, style: `fill:${varInk(id)}`, text: label(id) }),
    ...lags.map((lag, c) => lag == null
      ? svg("text", { class: `ln-dots${faded(r)}`, x: colX(c) + CELL[0] / 2, y: mid(r) + 5, text: "⋯" })
      : svg("g", { class: `ln-cell${faded(r)}${tested(r)}`, style: `--c:${varColor(id)}` },
        svg("title", { text: `${label(endo[j])} in hour t ← ${label(id)} in hour t−${lag}: coefficient a${j + 1}${r + 1},${lag}` }),
        svg("rect", { x: colX(c), y: rowY(r), width: CELL[0], height: CELL[1], rx: 7 }),
        svgSym(colX(c) + CELL[0] / 2, mid(r) + 4, "a", `${j + 1}${r + 1},${lag}`, "ln-sym"))),
    svg("g", { class: `ln-target${r === j ? " on" : ""}`, style: varStyle(id) },
      svg("rect", { x: tx, y: rowY(r), width: CELL[0], height: CELL[1], rx: 7 }),
      svgSym(tx + CELL[0] / 2, mid(r) + 4, "y", `${r + 1},t`, "ln-sym"))]);
  const axis = TOP + K * RH + 4;
  const note = focus == null ? `the past ${p ?? "p"} hours: one ${K} × ${K} matrix Aᵢ per hour back, row ${j + 1} used here`
    : `tested: the ${p ?? "p"} coefficients of the ${lowerFirst(label(endo[focus]))}, all zero together?`;
  // "= c_j +" after the hour explained, "+ u_j,t" after the last lag: the equation read from left to right
  const equals = svg("text", { class: "ln-extra", x: tx + CELL[0] + 10, y: mid(j) + 5 },
    svg("tspan", { text: "= c" }), svg("tspan", { dy: 4, class: "sub", text: String(j + 1) }), svg("tspan", { dy: -4, text: " +" }));
  return svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": `How the ${label(endo[j])} in hour t is explained by the past hours` },
    ...curves, ...cells, equals,
    svg("text", { class: "ln-extra", x: end + 12, y: mid(j) + 5 }, ...extras.flatMap(([base, sub], k) => [
      svg("tspan", { ...(k ? { dy: -4 } : {}), text: `${k ? " " : ""}${base}` }), svg("tspan", { dy: 4, class: "sub", text: sub })])),
    svg("text", { class: "ln-axis", x: tx + CELL[0] / 2, y: axis + 12, text: "t" }),
    ...lags.map((lag, c) => svg("text", { class: "ln-axis", x: colX(c) + CELL[0] / 2, y: axis + 12,
      text: lag == null ? "⋯" : `t−${lag}` })),
    svg("path", { class: "ln-brace", d: `M${colX(0)},${axis + 22} v6 H${end} v-6` }),
    svg("text", { class: "ln-axis", x: tx + CELL[0] / 2, y: axis + 44, text: "the hour explained" }),
    svg("text", { class: "ln-axis", x: (colX(0) + end) / 2, y: axis + 44, text: note }));
}

function renderVarTest(endo, exo, dum, checks) {  // one Granger test written out: the equation of the caused variable with
  // the causing variable's lags highlighted, the null hypothesis with its indices, and the numbers in each zone
  const isError = id => id in SITE.expected;
  const pairs = endo.flatMap(a => endo.filter(b => b !== a).map(b => [a, b])).sort((x, y) => isError(y[0]) - isError(x[0]));
  if (!pairs.some(([a, b]) => a === varState.test?.[0] && b === varState.test?.[1])) {
    varState.test = pairs.find(([a, b]) => isError(a) && b === "x_id_bal_spread") || pairs[0];
  }
  const short = id => label(id).replace(/ (forecast error|spread)$/, "");
  $("#var-test-choice").replaceChildren(el("span", { class: "filters-label", text: "Test" }),
    seg(pairs.map(([a, b]) => [`${a}|${b}`, `${short(a)} → ${short(b)}`]), varState.test.join("|"),
      v => { varState.test = v.split("|"); renderVarTest(endo, exo, dum, checks); }, "Granger test"));
  const [causing, caused] = varState.test, k = endo.indexOf(causing), j = endo.indexOf(caused);
  const ps = unique(checks.filter(r => r.chosen).map(r => r.p)), p = ps.length === 1 ? ps[0] : null;
  const colored = (id, text) => el("span", { class: "eq-var", style: `color:${varInk(id)}` }, text);

  $("#var-test-question").replaceChildren("Does the past of the ", colored(causing, lowerFirst(label(causing))),
    " help to predict the ", colored(caused, lowerFirst(label(caused))),
    ", once the past of all the variables is in its equation?");
  $("#var-test-lanes").replaceChildren(lanesSvg(endo, exo, dum, p, j, k));
  $("#var-test-eq").replaceChildren(...equationNodes(endo, exo, dum, j, p, k));
  const a = i => el("span", { class: "eq-var", style: `color:${varInk(causing)}` }, ...withSub("a", `${j + 1}${k + 1},${i}`));
  $("#var-test-h0").replaceChildren(...withSub("H", "0").filter(Boolean), ":  ", a(1), " = ", a(2), " = … = ", a(p ?? "p"), " = 0",
    el("span", { class: "note", text: `   the ${p ?? "p"} coefficients of the ${lowerFirst(label(causing))} in the `
      + `${lowerFirst(label(caused))} equation` }));

  // the numbers in each zone, at the AIC lag order: W, its share form and the verdict
  const rows = SITE.zones.map(z => {
    const g = stepRows(VAR.granger).find(r => r.zone === z && r.chosen && r.causing === causing && r.caused === caused);
    const c = checks.find(r => r.zone === z && r.chosen);
    if (!g || !c) return [z, "–", "–", "–", "–", "–", "–", "–"];
    const left = c.T - (endo.length * c.p + 1 + (c.k_exog ?? exo.length));  // hours left after the coefficients
    const sig = g.p_value < 0.05;
    return [el("span", { class: "irf-zone" }, zoneDot(z), z), fmt(g.stat), String(g.df), (g.stat / g.df).toFixed(2),
      fmt(g.crit), fmtP(g.p_value), `${(100 * g.stat / left).toFixed(2)} %`,
      el("span", { class: `decision ${sig ? "sig" : "neutral"}`, text: sig ? "significant" : "not significant" })];
  });
  $("#var-test-numbers").replaceChildren(table(["Bidding zone", "W", "Lags p", "Strength W / p", "Critical value (5 %)",
    "p-value", "Unexplained part added", "At 5 %"], rows));

  // the same W as "how much worse the forecast gets": the unexplained part with and without the lags of X (drawn to
  // scale, the extra part in X's colour), then hours left × share added = W, in each zone
  $(".test-ssr").style.setProperty("--test-c", varColor(causing));
  const parts = SITE.zones.map(z => {
    const g = stepRows(VAR.granger).find(r => r.zone === z && r.chosen && r.causing === causing && r.caused === caused);
    const c = checks.find(r => r.zone === z && r.chosen);
    if (!g || !c) return null;
    const left = c.T - (endo.length * c.p + 1 + (c.k_exog ?? exo.length));
    return { z, g, left, share: g.stat / left };
  }).filter(Boolean);
  const scale = 1 + Math.max(...parts.map(x => x.share));  // the longer bar fills the track
  const pct = x => `${(100 * x).toFixed(2)} %`;
  const bar = (name, share, value) => el("div", { class: "ssr-row" }, el("span", { class: "ssr-label", text: name }),
    el("div", { class: "ssr-track" }, el("div", { class: "ssr-base", style: `width:${100 / scale}%` }),
      share ? el("div", { class: "ssr-extra", style: `width:${100 * share / scale}%` }) : null),
    el("span", { class: "ssr-value", text: value }));
  const tile = (value, name, cls = "") => el("div", { class: `ssr-tile ${cls}` }, el("b", { text: value }), el("span", { text: name }));
  const xName = lowerFirst(label(causing));
  $("#var-test-ssr").replaceChildren(...parts.map(({ z, g, left, share }) => {
    const sig = g.p_value < 0.05;
    return el("div", { class: "ssr-zone" },
      el("div", { class: "ssr-zone-head" }, zoneDot(z), z),
      bar(`With the past of the ${xName}`, 0, "100 %"),
      bar("Without it", share, `${(100 + 100 * share).toFixed(2)} %`),
      el("div", { class: "ssr-calc" },
        tile(left.toLocaleString("en-GB"), "hours left"), el("span", { class: "ssr-op", text: "×" }),
        tile(pct(share), "more left unexplained"), el("span", { class: "ssr-op", text: "=" }),
        tile(fmt(g.stat), "W", sig ? "sig" : ""),
        el("p", { class: "ssr-verdict", text: sig
          ? `Beyond the 5 % limit of ${fmt(g.crit)}: too much to blame on chance, so the ${xName} helps predict the ${lowerFirst(label(caused))}.`
          : `Below the 5 % limit of ${fmt(g.crit)}: no more than chance would give, so no evidence that the ${xName} helps.` })));
  }), el("p", { class: "note ssr-note", text: "The extra part is often a sliver you can barely see. What makes it count is "
    + "the number of hours it is spread over: with thousands of hours, even a small improvement is too steady to be chance. "
    + "That is why significant does not mean big." }));
}

function renderVarWaldChart() {  // the χ² curve of the example test (wind error → ID-BAL, at the AIC order): what chance
  // alone gives, the 5 % limit, and where W lands in each zone; drawn only while step 0 shows it
  const box = $("#var-wald-chart");
  if (!box || box.closest("[hidden]")) return;
  const rows = SITE.zones.map(z => stepRows(VAR.granger).find(r => r.zone === z && r.chosen
    && r.causing === "c_wind_total_err" && r.caused === "x_id_bal_spread")).filter(Boolean);
  if (!rows.length) { missing(box, "var_step_0"); return; }
  const df = rows[0].df, crit = rows[0].crit;
  const xMax = Math.max(crit * 1.6, ...rows.map(r => r.stat)) * 1.12;
  const curve = chiSquareDensity(df, xMax);
  const tail = curve.xs.map((x, i) => [x, curve.ys[i]]).filter(([x]) => x >= crit);
  const peak = Math.max(...curve.ys);
  legend($("#var-wald-legend"), [[`χ²(${df}): the values W takes by chance alone`, token("--text-secondary")],
    ["the 5 % of chance values beyond the limit", rgba(token("--text-muted"), 0.35), "bar"],
    ...rows.map(r => [`W for wind error → ID-BAL in ${r.zone}`, zoneColor(r.zone)])]);
  const vline = (x, color, dash, width = 1.5) => ({ type: "line", x0: x, x1: x, yref: "paper", y0: 0, y1: 1,
    line: { color, width, dash } });
  const note = (x, y, text, color, anchor = "left") => ({ x, y, yref: "paper", text, showarrow: false, xanchor: anchor,
    xshift: anchor === "left" ? 6 : -6, yanchor: "top", font: { size: 11.5, color } });
  Plotly.react(box, [
    { type: "scatter", mode: "lines", x: curve.xs, y: curve.ys, line: { color: token("--text-secondary"), width: 2 },
      hoverinfo: "skip" },
    { type: "scatter", mode: "lines", x: tail.map(p => p[0]), y: tail.map(p => p[1]), fill: "tozeroy",
      fillcolor: rgba(token("--text-muted"), 0.35), line: { width: 0 }, hoverinfo: "skip" },
    ...rows.map(r => ({ type: "scatter", mode: "markers", x: [r.stat], y: [peak * 0.06], cliponaxis: false,
      marker: { symbol: "diamond", size: 13, color: zoneColor(r.zone), line: { color: token("--surface-1"), width: 1.5 } },
      hovertemplate: `${r.zone}: W = ${fmt(r.stat)}, p-value ${fmtP(r.p_value)}<extra></extra>` })),
  ], {
    ...baseLayout(), hovermode: "closest", margin: { l: 24, r: 16, t: 10, b: 44 },
    xaxis: { ...axisStyle("W"), range: [0, xMax], zeroline: false },
    yaxis: { ...axisStyle(""), rangemode: "tozero", showticklabels: false, showgrid: false, zeroline: false },
    shapes: [vline(df, token("--text-muted"), "dot"), vline(crit, token("--text-secondary"), "dash"),
      ...rows.map(r => vline(r.stat, zoneColor(r.zone), "solid", 2))],
    annotations: [note(df, 1, `average by chance: ${df}`, token("--text-muted")),
      note(crit, 0.88, `5 % limit: ${fmt(crit)}`, token("--text-secondary")),
      ...rows.map((r, k) => note(r.stat, 1 - 0.12 * k, `${r.zone}: W = ${fmt(r.stat)}`, zoneColor(r.zone), "right"))],
  }, PLOT_CONFIG);
}

function varName(id) {  // a model variable's name with its colour dot
  return el("span", { class: "var-dot-name" }, el("span", { class: "var-dot", style: `background:${varColor(id)}` }),
    label(id));
}

function renderVarRanking(endo, exo, checks) {  // the Granger links at the AIC order in both zones, the strongest
  // first: the strength W / p (about 1 without causality), averaged over the zones for the order, its p-value, and
  // the share by which the unexplained part rises without the lags, W / (T - Kp - 1)
  const zones = SITE.zones;
  const at = (zone, [a, b]) => (VAR.granger || []).find(r => r.step === varState.step && r.zone === zone && r.chosen
    && r.causing === a && r.caused === b);
  const strength = (zone, pair) => { const r = at(zone, pair); return r ? r.stat / r.df : 0; };
  const mean = pair => zones.reduce((sum, z) => sum + strength(z, pair), 0) / zones.length;
  const isError = id => id in SITE.expected;
  const pairs = endo.flatMap(a => endo.filter(b => b !== a).map(b => [a, b])).sort((x, y) => mean(y) - mean(x));
  const cells = (zone, pair) => {
    const r = at(zone, pair), c = checks.find(x => x.zone === zone && x.chosen);
    if (!r || !c) return ["–", "–", "–"].map(text => el("td", { text }));
    const p = fmtP(r.p_value), left = c.T - (endo.length * c.p + 1 + (c.k_exog ?? exo.length));
    return [el("td", { text: (r.stat / r.df).toFixed(2) }), el("td", {}, r.p_value < 0.05 ? el("b", { text: p }) : p),
      el("td", { text: `${(100 * r.stat / left).toFixed(2)} %` })];
  };
  const hypothesis = ([a, b]) => isError(a) && !isError(b);
  $("#var-ranking").replaceChildren(el("table", { class: "stats ranking" },
    el("thead", {},
      el("tr", {}, el("th", { rowspan: "2" }), el("th", { class: "left", rowspan: "2", text: "From" }),
        el("th", { class: "left", rowspan: "2", text: "To" }),
        ...zones.map(z => el("th", { class: "group", colspan: "3" }, zoneDot(z), z))),
      el("tr", {}, ...zones.flatMap(() => ["Strength W / p", "p-value", "Unexplained part added"].map(text => el("th", { text }))))),
    el("tbody", {}, ...pairs.map((pair, k) => el("tr", { class: hypothesis(pair) ? "hyp" : "" },
      el("td", { text: String(k + 1) }), el("td", { class: "left" }, varName(pair[0])),
      el("td", { class: "left" }, varName(pair[1]), hypothesis(pair) ? el("span", { class: "hyp-tag", text: "hypothesis" }) : null),
      ...zones.flatMap(z => cells(z, pair)))))));
}

function renderVarDummies(endo, dum) {  // the coefficients of the dummies at the AIC order, both zones, for the chosen
  // equation: per hour of the day and per month, how much higher the variable is than at 00:00 (in January), beyond
  // what the past hours predict; filled marker = significant at 5 %, open = not; 00:00 and January at 0
  if (!dum.length) return;
  const rows = stepRows(VAR.dummies);
  if (!rows.length) { missing($("#var-dummies"), "var_step_2"); return; }
  if (!endo.includes(varState.dumEq)) varState.dumEq = endo.at(-1);
  $("#var-dummies-choice").replaceChildren(el("span", { class: "filters-label", text: "Equation" }),
    seg(endo.map(id => [id, label(id)]), varState.dumEq, v => { varState.dumEq = v; renderVarDummies(endo, dum); }, "Equation"));
  const unit = (SITE.variables.find(v => v.id === varState.dumEq)?.unit || "").split(" (")[0];
  const digits = unit === "MW" ? "+,.0f" : "+.2f";
  const zones = SITE.zones;
  legend($("#var-dummies-legend"), [...zones.map(z => [z, zoneColor(z)]),
    ["significant at 5 %", token("--text-secondary"), "dot"], ["not significant", token("--text-secondary"), "ring"]]);
  const hour = v => `${String(v).padStart(2, "0")}:00`;
  const panels = [  // calendar column, title, value → name, ticks, axis title
    ["fe_hour", "Hour of the day", hour, [0, 3, 6, 9, 12, 15, 18, 21], "Difference from 00:00"],
    ["fe_month_of_sample", "Month", v => MONTHS[v - 1], [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], "Difference from January"],
  ].filter(([col]) => dum.includes(col));
  $("#var-dummies").replaceChildren(...panels.map(([, title]) => el("div", { class: "card chart-card" },
    el("h3", { class: "card-title", text: title }), el("div", { class: "chart chart-short" }))));
  panels.forEach(([col, , name, ticks, axis], i) => {
    const traces = zones.map(z => {
      const r = rows.filter(x => x.zone === z && x.equation === varState.dumEq && x.calendar === col)
        .sort((a, b) => a.value - b.value);
      const color = zoneColor(z), sig = x => x.p_value != null && x.p_value < 0.05;
      return { type: "scatter", mode: "lines+markers", name: z, x: r.map(x => x.value), y: r.map(x => x.coefficient),
        line: { color, width: 2 },
        marker: { size: 9, color: r.map(x => (sig(x) ? color : token("--surface-1"))), line: { color, width: 2 } },
        customdata: r.map(x => [name(x.value), x.p_value == null ? "reference" : `p = ${fmtP(x.p_value)}`]),
        hovertemplate: `%{customdata[0]}: %{y:${digits}} ${unit} (%{customdata[1]})<extra>${z}</extra>` };
    });
    Plotly.react($("#var-dummies").children[i].querySelector(".chart"), traces, {
      ...baseLayout(), showlegend: false, hovermode: "closest", margin: { l: 60, r: 12, t: 6, b: 44 },
      xaxis: { ...axisStyle(""), tickvals: ticks, ticktext: ticks.map(name) },
      yaxis: { ...axisStyle(`${axis} (${unit})`), zeroline: true, zerolinecolor: token("--text-muted") } }, PLOT_CONFIG);
  });
}

function renderVarControls(endo, exo) {  // the coefficients of the controls in the spread equations, both zones:
  // what one unit more of a control in the same hour does to each spread, with its p-value
  if (!exo.length) return;
  const rows = stepRows(VAR.controls), zones = SITE.zones;
  const spreads = endo.filter(id => !(id in SITE.expected));
  const cell = (z, control, equation) => {
    const r = rows.find(x => x.zone === z && x.control === control && x.equation === equation);
    if (!r) return el("td", { text: "–" });
    const text = `${r.coefficient > 0 ? "+" : "−"}${Math.abs(r.coefficient).toPrecision(2)} (${fmtP(r.p_value)})`;
    return el("td", {}, r.p_value < 0.05 ? el("b", { text }) : text);
  };
  $("#var-controls").replaceChildren(el("table", { class: "stats controls-table" },
    el("thead", {},
      el("tr", {}, el("th", { class: "left", rowspan: "2", text: "Control" }),
        ...zones.map(z => el("th", { class: "group", colspan: String(spreads.length) }, zoneDot(z), z))),
      el("tr", {}, ...zones.flatMap(() => spreads.map(s => el("th", {}, varName(s)))))),
    el("tbody", {}, ...exo.map(control => el("tr", {}, el("td", { class: "left", text: label(control) }),
      ...zones.flatMap(z => spreads.map(s => cell(z, control, s))))))));
}

function renderVarSensitivity(endo) {  // the main results with the data as they are → with the spreads capped at
  // their 1st and 99th percentiles (var_step_0, section 7), per zone, and whether the conclusion changes
  const rows = stepRows(VAR.sensitivity), granger = stepRows(VAR.sensitivity_granger);
  const peaks = stepRows(VAR.sensitivity_irf), zones = SITE.zones;
  if (!rows.length) { missing($("#var-sensitivity"), "var_step_0"); return; }
  const isError = id => id in SITE.expected, errors = endo.filter(isError), spreads = endo.filter(id => !isError(id));
  const unit = id => (SITE.variables.find(v => v.id === id)?.unit || "").split(" (")[0];
  const pct = x => `${Math.round(100 * x)} %`;
  const row = (z, v) => rows.find(r => r.zone === z && r.version === v) || {};
  const verdict = changed => el("span", { class: `decision ${changed.length ? "warning" : "neutral"}`,
    text: changed.length ? `Yes, in ${listText(changed)}` : "No" });
  // one line: the result as is → capped in each zone, and the zones where the conclusion changes
  const line = (name, value, changes) => el("tr", {}, el("td", { class: "left" }, ...name),
    ...zones.map(z => el("td", {}, value(z, "as is"), " → ", value(z, "capped"))), el("td", { class: "left" }, verdict(changes)));
  const significant = p => p < 0.05;
  const lines = [
    ...errors.flatMap(e => spreads.map(s => {  // Granger: significant or not
      const p = (z, v) => granger.find(r => r.zone === z && r.version === v && r.causing === e && r.caused === s)?.p_value;
      const show = (z, v) => (significant(p(z, v)) ? el("b", { text: fmtP(p(z, v)) }) : fmtP(p(z, v)));
      return line([varName(e), " → ", varName(s), ": Granger p-value"], show,
        zones.filter(z => significant(p(z, "as is")) !== significant(p(z, "capped"))));
    })),
    ...errors.flatMap(e => spreads.map(s => {  // the largest response: its sign
      const peak = (z, v) => peaks.find(r => r.zone === z && r.version === v && r.impulse === e && r.response === s)?.peak;
      const show = (z, v) => `${peak(z, v) > 0 ? "+" : "−"}${fmt(Math.abs(peak(z, v)))}`;
      return line([varName(e), " → ", varName(s), `: largest response (${unit(s)})`], show,
        zones.filter(z => Math.sign(peak(z, "as is")) !== Math.sign(peak(z, "capped"))));
    })),
    ...spreads.map(s => line([varName(s), ": explained by the model (R²)"], (z, v) => pct(row(z, v)[`r2_${s}`]), [])),
    line(["Residual autocorrelation (portmanteau)"], (z, v) => (significant(row(z, v).white_p) ? "present" : "none"),
      zones.filter(z => significant(row(z, "as is").white_p) !== significant(row(z, "capped").white_p))),
  ];
  $("#var-sensitivity").replaceChildren(
    el("table", { class: "stats sensitivity" },
      el("thead", {}, el("tr", {}, el("th", { class: "left", text: "Result" }),
        ...zones.map(z => el("th", {}, zoneDot(z), `${z}: as is → capped`)), el("th", { class: "left", text: "Conclusion changes?" }))),
      el("tbody", {}, ...lines)));

  // the caps: floor and ceiling of each spread, the hours they change, the variance in the top 1 % of hours
  const n = z => {  // the hours of the zone's sample (the hours used plus the first p, only used as lags)
    const c = stepRows(VAR.checks).find(r => r.zone === z && r.chosen);
    return c ? (c.T + c.p).toLocaleString("en-GB") : "–";
  };
  $("#var-caps").replaceChildren(table(["Spread", "Bidding zone", "Floor: 1st percentile", "Ceiling: 99th percentile",
    "Hours changed", "Variance in the top 1 % of hours: as is → capped"],
  spreads.flatMap(s => zones.map(z => {
    const c = row(z, "capped");
    return [varName(s), el("span", { class: "irf-zone" }, zoneDot(z), z), `${fmt(c[`low_${s}`])} ${unit(s)}`,
      `${fmt(c[`high_${s}`])} ${unit(s)}`, `${c[`changed_${s}`]} of ${n(z)}`,
      `${pct(row(z, "as is")[`top1_${s}`])} → ${pct(c[`top1_${s}`])}`];
  }))));
  renderVarCapCharts(spreads.includes("x_id_bal_spread") ? "x_id_bal_spread" : spreads.at(-1), row);
}

function renderVarCapCharts(id, row) {  // one spread, hour by hour, as is (grey) and capped (zone colour), with the
  // floor and the ceiling; one chart per zone
  const box = $("#var-cap-charts");
  loadSeries(id).then(() => {
    const s = window.SITE_SERIES[id], x = times(id), unit = (SITE.variables.find(v => v.id === id)?.unit || "").split(" (")[0];
    box.replaceChildren(...SITE.zones.map(z => el("div", { class: "card chart-card" },
      el("h3", { class: "card-title cap-title" }, zoneDot(z), `${label(id)}, ${z}`), el("div", { class: "chart chart-short" }))));
    SITE.zones.forEach((z, i) => {
      const low = row(z, "capped")[`low_${id}`], high = row(z, "capped")[`high_${id}`], values = s.values[z];
      const capped = values.map(v => (v == null ? null : Math.min(Math.max(v, low), high)));
      Plotly.react(box.children[i].querySelector(".chart"), [
        { type: "scatter", mode: "lines", name: "as is", x, y: values, line: { color: token("--axis"), width: 1 },
          hovertemplate: `as is: %{y:.0f} ${unit}<extra></extra>` },
        { type: "scatter", mode: "lines", name: "capped", x, y: capped, line: { color: zoneColor(z), width: 1 },
          hovertemplate: `capped: %{y:.0f} ${unit}<extra></extra>` }], {
        ...baseLayout(), showlegend: false, hovermode: "x unified", margin: { l: 56, r: 12, t: 6, b: 36 },
        shapes: [low, high].map(y => ({ type: "line", xref: "paper", x0: 0, x1: 1, y0: y, y1: y,
          line: { color: token("--text-secondary"), width: 1.2, dash: "dash" } })),
        annotations: [[high, "ceiling"], [low, "floor"]].map(([y, text]) => ({ xref: "paper", x: 1, y, text: `${text} ${fmt(y)}`,
          showarrow: false, xanchor: "right", yanchor: y > 0 ? "bottom" : "top", font: { size: 11, color: token("--text-secondary") } })),
        xaxis: axisStyle(""), yaxis: axisStyle(unit) }, PLOT_CONFIG);
    });
  }).catch(() => missing(box, "web"));
}

function hourRanges(hours) {  // [1, 2, 3, 7] -> "1–3 and 7"; a long list is cut after three runs
  const runs = [];
  for (const h of hours) {
    const last = runs.at(-1);
    if (last && h === last[1] + 1) last[1] = h; else runs.push([h, h]);
  }
  const text = runs.slice(0, 3).map(([a, b]) => (a === b ? String(a) : `${a}–${b}`));
  return runs.length > 3 ? `${text.join(", ")}, …` : listText(text);
}

function renderVarOrders() {  // AIC, BIC and HQ by lag order, each minus its minimum, both zones (DK1 solid, DK2
  // dotted); the order each picks
  const all = stepRows(VAR.orders).filter(r => r.p >= 1);
  const ics = [["aic", "AIC", "--series-1"], ["bic", "BIC", "--series-2"], ["hq", "HQ", "--series-3"]];
  const dash = ["solid", "dot", "dash"];
  const pickOf = (z, k) => all.find(r => r.zone === z)?.[`${k}_pick`];
  legend($("#var-ic-legend"), [...ics.map(([k, text, c]) => [`${text}: ${inZones(z => String(pickOf(z, k)))} lags`, token(c)]),
    ...SITE.zones.map((z, i) => [z, token("--text-secondary"), ["line", "dotted", "dashed"][i]])]);
  let top = 0;
  const traces = SITE.zones.flatMap((z, i) => ics.flatMap(([k, text, c]) => {
    const rows = all.filter(r => r.zone === z), min = Math.min(...rows.map(r => r[k]));
    const best = rows.find(r => r.p === r[`${k}_pick`]);
    top = Math.max(top, ...rows.filter(r => r.p >= 3).map(r => r[k] - min));  // the view starts at 3 lags
    return [{ type: "scatter", mode: "lines", x: rows.map(r => r.p), y: rows.map(r => r[k] - min),
      line: { color: token(c), width: 2, dash: dash[i] }, hovertemplate: `${text} ${z}: %{y:.4f}<extra></extra>` },
    { type: "scatter", mode: "markers", x: [best.p], y: [0], marker: { color: token(c), size: 10 }, hoverinfo: "skip" }];
  }));
  Plotly.react($("#var-ic-chart"), traces, { ...baseLayout(), hovermode: "x unified",
    xaxis: { ...axisStyle("Lag order p (hours)"), dtick: 6, range: [0.5, Math.max(...all.map(r => r.p)) + 0.5] },
    yaxis: { ...axisStyle("Criterion minus its minimum"), range: [-0.05 * top, 1.1 * top] } }, PLOT_CONFIG);
}

function renderVarGranger(endo) {  // Wald p-values per ordered pair, lag order and zone; forecast errors first
  const rows = stepRows(VAR.granger), zones = SITE.zones;
  const ps = unique(rows.map(r => r.p)).sort((a, b) => a - b);
  const aics = unique(rows.filter(r => r.chosen).map(r => r.p));
  const isError = id => id in SITE.expected;
  const pairs = endo.flatMap(a => endo.filter(b => b !== a).map(b => [a, b]))
    .sort((x, y) => isError(y[0]) - isError(x[0]));
  const lags = p => `${p} ${p === 1 ? "lag" : "lags"}${aics.length === 1 && p === aics[0] ? " (AIC)" : ""}`;
  const hypothesis = ([a, b]) => isError(a) && !isError(b);  // the hypothesis: a forecast error moves a spread
  const cell = (p, z, a, b) => {
    const r = rows.find(x => x.p === p && x.zone === z && x.causing === a && x.caused === b);
    return el("td", {}, !r ? "–" : r.p_value < 0.05 ? el("b", { text: fmtP(r.p_value) }) : fmtP(r.p_value));
  };
  const t = el("table", { class: "stats granger-zones" },
    el("thead", {},
      el("tr", {}, el("th", { class: "left", rowspan: "2", text: "From" }), el("th", { class: "left", rowspan: "2", text: "To" }),
        ...ps.map(p => el("th", { class: "group", colspan: String(zones.length), text: lags(p) }))),
      el("tr", {}, ...ps.flatMap(() => zones.map(z => el("th", {}, zoneDot(z), z))))),
    el("tbody", {}, ...pairs.map(([a, b]) => el("tr", { class: hypothesis([a, b]) ? "hyp" : "" },
      el("td", { class: "left" }, varName(a)),
      el("td", { class: "left" }, varName(b), hypothesis([a, b]) ? el("span", { class: "hyp-tag", text: "hypothesis" }) : null),
      ...ps.flatMap(p => zones.map(z => cell(p, z, a, b)))))));
  $("#var-granger").replaceChildren(t);
  legend($("#var-granger-legend"), [["Hypothesis: a forecast error moves a spread", rgba(token("--accent"), 0.3), "bar"],
    ["p-values in bold: significant at 5 %", "transparent", "none"]]);
}

function renderVarResponses(endo, checks) {  // every variable's response to a shock in the chosen variable, at the
  // chosen lag order, DK1 and DK2 in one chart (each zone with its own usual shock): whether it is significant,
  // how large it is against a normal hour, and what it means
  const orders = unique(checks.map(r => r.p)).sort((a, b) => a - b);
  const aics = unique(checks.filter(r => r.chosen).map(r => r.p)), aic = aics.length === 1 ? aics[0] : null;
  if (!endo.includes(varState.impulse)) varState.impulse = endo.find(id => id in SITE.expected) || endo[0];
  if (!orders.includes(varState.irfP)) varState.irfP = aic ?? orders.at(-1);
  const pick = (key, value) => { varState[key] = value; renderVarResponses(endo, checks); };
  $("#var-irf-choice").replaceChildren(
    el("span", { class: "filters-label", text: "Shock to" }),
    seg(endo.map(id => [id, label(id)]), varState.impulse, v => pick("impulse", v), "Shock to"),
    el("span", { class: "filters-label", text: "Lags" }),
    seg(orders.map(p => [p, p === aic ? `${p} (AIC)` : String(p)]), varState.irfP, v => pick("irfP", v), "Lags"));
  const all = (VAR.responses || []).filter(r => r.step === varState.step && r.p === varState.irfP
    && r.impulse === varState.impulse);
  const zones = SITE.zones.filter(z => all.some(r => r.zone === z));
  if (!zones.length) { missing($("#var-irf"), "var_step_0"); return; }
  const responses = unique(all.map(r => r.response));
  const of = (zone, response) => all.find(r => r.zone === zone && r.response === response);
  const unit = id => (SITE.variables.find(v => v.id === id)?.unit || "").split(" (")[0];
  const signed = (x, u) => `${x > 0 ? "+" : "−"}${fmt(Math.abs(x))} ${u}`;

  // the shock: one residual standard deviation of the chosen variable in each zone, in one hour
  const info = VAR_INFO[varState.impulse] || {}, u0 = unit(varState.impulse);
  $("#var-irf-shock").replaceChildren(el("span", { class: "var-dot", style: `background:${varColor(varState.impulse)}` }),
    `The shock: in one hour, the ${lowerFirst(label(varState.impulse))} comes out `
    + listText(zones.map(z => `${fmt(of(z, responses[0]).shock)} ${u0} in ${z}`))
    + ` higher than its past predicted` + (info.up ? ` (${info.up})` : "")
    + `, and nothing else changes in that hour. That is a typical shock in each zone (one residual standard deviation),`
    + ` in the model with ${varState.irfP} lags.`);
  legend($("#var-irf-legend"), [...zones.map(z => [z, zoneColor(z)]), ["95 % band", rgba(token("--text-secondary"), 0.2), "bar"],
    ["± median absolute value of the variable in each zone, 2025", token("--text-muted"), "dashed"],
    ["largest response, hours 1 to 48", token("--text-secondary"), "star"]]);

  const summary = (zone, response) => {  // peak (after hour 0), significant hours, size against a normal hour
    const r = of(zone, response), after = r.estimate.slice(1);
    const k = 1 + after.reduce((b, v, i) => (Math.abs(v) > Math.abs(after[b]) ? i : b), 0);
    const sig = r.estimate.map((_, h) => h).filter(h => h >= 1 && r.lower[h] != null && (r.lower[h] > 0 || r.upper[h] < 0));
    return { k, peak: r.estimate[k], sig, band: r.lower.some(v => v != null), typical: typicalSize(response, zone) };
  };
  const cards = responses.map(response => {
    const u = unit(response);
    const rows = zones.map(z => {
      const s = summary(z, response);
      const significance = !s.band ? el("span", { class: "decision neutral", text: "no band: sum of two responses" })
        : s.sig.length ? el("span", { class: "decision sig", text: `significant in hour${s.sig.length > 1 ? "s" : ""} ${hourRanges(s.sig)}` })
          : el("span", { class: "decision neutral", text: "not significant in any hour" });
      return el("div", { class: "irf-pills" }, el("span", { class: "irf-zone" }, zoneDot(z), z), significance);
    });
    const meaning = "Largest effect: " + zones.map(z => {
      const s = summary(z, response);
      return `in ${z}, ${fmt(Math.abs(s.peak))} ${u} ${s.peak < 0 ? "lower" : "higher"} ${s.k} hour${s.k > 1 ? "s" : ""} after the shock`;
    }).join("; ") + ", compared with no shock.";
    return el("div", { class: "card chart-card irf-card" },
      el("div", { class: "irf-head" }, el("h3", { class: "card-title" }, varName(response)), ...rows,
        el("p", { class: "irf-meaning", text: meaning })),
      el("div", { class: "chart chart-short" }));
  });
  $("#var-irf").replaceChildren(...cards);
  responses.forEach((response, i) => {
    const traces = [], shapes = [], values = [];
    for (const z of zones) {
      const r = of(z, response), h = r.estimate.map((_, k) => k), color = zoneColor(z);
      const band = r.lower.some(v => v != null), typical = typicalSize(response, z);
      if (band) traces.push({ type: "scatter", mode: "lines", x: [...h, ...h.slice().reverse()],
        y: [...r.upper, ...r.lower.slice().reverse()], fill: "toself", fillcolor: rgba(color, 0.15),
        line: { width: 0 }, hoverinfo: "skip", showlegend: false });
      traces.push({ type: "scatter", mode: "lines", name: z, x: h, y: r.estimate, line: { color, width: 2 },
        hovertemplate: `%{y:.2f} ${unit(response)}<extra>${z}</extra>` });
      const s = summary(z, response);  // the largest response in hours 1 to 48, as a star on the line
      const pct = s.typical ? `, ${Math.round(100 * Math.abs(s.peak) / s.typical)} % of the median` : "";
      traces.push({ type: "scatter", mode: "markers", x: [s.k], y: [s.peak], showlegend: false,
        marker: { symbol: "star", size: 15, color, line: { color: token("--surface-1"), width: 1 } },
        hovertemplate: `largest: ${signed(s.peak, unit(response))} at hour ${s.k}${pct}<extra>${z}</extra>` });
      if (typical) shapes.push(...[typical, -typical].map(y => ({ type: "line", xref: "paper", x0: 0, x1: 1, y0: y, y1: y,
        line: { color: rgba(color, 0.55), width: 1.2, dash: "dash" } })));
      values.push(...r.estimate, ...(band ? [...r.lower, ...r.upper] : []), ...(typical ? [typical, -typical] : []));
    }
    const lo = Math.min(...values.filter(v => v != null)), hi = Math.max(...values.filter(v => v != null));
    Plotly.react(cards[i].querySelector(".chart"), traces, {
      ...baseLayout(), hovermode: "x unified", showlegend: false, margin: { l: 56, r: 12, t: 6, b: 44 }, shapes,
      xaxis: { ...axisStyle("Hours after the shock"), dtick: 12 },
      yaxis: { ...axisStyle(unit(response)), zeroline: true, zerolinecolor: token("--text-muted"),
        range: [lo - 0.08 * (hi - lo), hi + 0.08 * (hi - lo)] } }, PLOT_CONFIG);
  });
}

/* ---------- the new model: the transfer function in six stages (tf_step_1 .. tf_step_6, SITE.tf; Madsen 2008, ch. 6
   and 8), built in steps like the VAR: step 0 the wind error and the two spreads as they are, step 1 after their hour
   and month means, step 2 with filter candidates up to six days back, step 3 with noise candidates that also take the
   hour before a whole day (23, 47 hours), step 4 with shapes that may have omega_24, step 5 with the brackets of the
   standard errors (checkState: "fails · harmless"), step 6 with the check of the open loop (the links, curtailment,
   the 15-minute data; "fails · limitation"), step 7 with the wind error split by Energinet's 1-hour-ahead forecast.
   Every row of SITE.tf carries its step; the page shows one step at a time.
   One example (a zone and a spread) is followed through all the stages ---------- */
const TF = SITE.tf || {};
const tfState = { pair: null, step: null };  // the example "zone|spread", and the step shown (0, 1, ...)
const PER_100 = "EUR/MWh per 100 MW";
const tfPairs = () => SITE.zones.flatMap(z => LOOP_SPREADS.map(s => [z, s]));
const tfSteps = () => [...new Set((TF.effects || []).map(r => r.step))].sort((a, b) => a - b);
const tfMine = key => (TF[key] || []).filter(r => r.step === tfState.step);  // the rows of the step shown
const tfOf = (key, z, s = null) => tfMine(key).filter(r => r.zone === z && (s == null || r.spread === s));
const tfHasMeans = () => tfMine("means").length > 0;  // does the step shown take out the hour and month means?
const tfPair = () => tfState.pair.split("|");
const num = (x, d = 2) => (x == null ? "–" : `${x < 0 ? "−" : ""}${Math.abs(x).toFixed(d)}`);
// an AR candidate by its lags: the last p hours, the same hours on the days before (from step 3 on in stage 3 maybe
// with the hour before each whole day, 23 and 47 hours), and one week back
const arName = r => `AR(${r.p})${r.days ? ` + ${r.days} day${r.days > 1 ? "s" : ""}` : ""}`
  + `${r.before ? ` incl. ${r.days > 1 ? "23 and 47 h" : "23 h"}` : ""}${r.week ? " + 1 week" : ""}`;
const passes = p => p == null || p >= 0.05;
const checkOk = c => (c.ok != null ? c.ok : passes(c.p));  // a check with a rule of its own (the bracket) sets ok
// The state of a check among the checks of its zone and spread: "pass"; "harmless", a failed test whose bracket check
// (its excuse: the band for the filter, the standard errors for the errors) shows that it does not matter; or "fail".
// The response can be read when no check is in the state "fail".
// From step 6 on the open-loop failures (3 and 4) have an excuse too, the check "links": if the response does not
// depend on the links left out, they are "limitation" (the model leaves a small link out, the page says so).
const EXCUSE_KIND = { band: "harmless", se: "harmless", links: "limitation" };
const checkState = (c, all) => (checkOk(c) ? "pass"
  : c.excuse && all.some(x => x.id === c.excuse && checkOk(x)) ? EXCUSE_KIND[c.excuse] : "fail");
const tfReadable = checks => checks.every(c => checkState(c, checks) !== "fail");
const STATE_PILL = { pass: ["good", "passes"], harmless: ["warning", "fails · harmless"],
  limitation: ["warning", "fails · limitation"], fail: ["critical", "fails"] };
const statePill = state => el("span", { class: `decision ${STATE_PILL[state][0]}`, text: STATE_PILL[state][1] });
// a candidate shape of stage 4: r, s, from step 4 on maybe the coefficient one day later, and from step 10 on maybe
// the lead, one hour before the wind error (lead_1 in the code, ω₋₁ on the page)
// (step 11 on: one or two hours of lead, ω₋₁ and ω₋₂)
const shapeName = r => `r = ${r.r}, s = ${r.s}${r.day ? " + ω₂₄" : ""}${["", " + ω₋₁", " + ω₋₁, ω₋₂"][r.lead ?? 0]}`;
// a parameter of stage 4 in short: omega_24 -> ω₂₄, lead_1 -> ω₋₁, lead_2 -> ω₋₂, gamma_lead_8 -> γ₋₈
const paramShort = p => { const lead = p.match(/^(gamma_)?lead_(\d+)$/);
  if (lead) return `${lead[1] ? "γ" : "ω"}₋${subText(lead[2])}`;
  const [kind, k] = p.split("_");
  return `${{ omega: "ω", delta: "δ", phi: "φ" }[kind] ?? kind}${k ? subText(k) : ""}`; };
// the hours of lead of the chosen model of a zone and spread, in the step shown (0; 1 from step 10 on; 2 from step 11)
const tfLeads = (z, s) => tfOf("estimates", z, s).filter(r => r.parameter.startsWith("lead_")).length;
const tfHasLead = (z, s) => tfLeads(z, s) > 0;
const tfPill = ok => el("span", { class: `decision ${ok ? "good" : "critical"}`, text: ok ? "passes" : "fails" });
const SUB = "₀₁₂₃₄₅₆₇₈₉";
const subText = n => String(n).split("").map(d => SUB[Number(d)]).join("");
const tfLayout = (extra = {}) => ({ ...baseLayout(), hovermode: "closest", margin: { l: 60, r: 16, t: 10, b: 44 }, ...extra });
const tfConfig = { ...PLOT_CONFIG, displayModeBar: false };

function tfTable(headers, rows, lead = 2) {  // lead: the first columns, which hold text (zone, spread, ...)
  const t = table(headers, rows);
  t.classList.add("num-table", `lead-${lead}`);
  return t;
}

// the checks of one zone and spread in the step shown, in the order of the stages
function tfChecks(z, s) {
  const lowest = rows => (rows.length ? Math.min(...rows.map(r => r.p_value)) : null);
  const tests = tfOf("checks", z, s), shape = tfOf("shape", z, s)[0];
  // The brackets of Theorem 9.6 say whether a failed whiteness test matters. A band or a standard error is too small by
  // the factor √bracket, so a bracket below 1.05 leaves it at most 2.5 % too small; below 1 it is a little too large,
  // which is on the safe side. The band: the bracket after the filter (stage 2). The standard errors: the largest
  // bracket of the response coefficients (stage 4, from step 5 on).
  const BRACKET_OK = 1.05;
  const bracket = shape?.bracket_after;
  const seRows = tfOf("estimates", z, s).filter(r => r.bracket != null);
  const seWorst = seRows.length ? seRows.reduce((a, r) => (r.bracket > a.bracket ? r : a)) : null;
  // step 15 on (code 14): the cross-correlation tests of stages 2 and 5 with the yardstick of the bootstrap
  // (tf_bootstrap.py, question 4): the p-value from draws of the chosen model, and the links from the bootstrap band
  // of each lag, each coefficient's move measured in its bootstrap standard error
  const cross = tfOf("boot_cross", z, s), bootLinks = tfOf("boot_links", z, s);
  const crossP = (name, p) => cross.find(r => r.test === name)?.p_bootstrap ?? p;
  const yardstick = cross.length ? ", p from the bootstrap" : "";
  // step 6 on: how far the response coefficients move when the links are added (stage 4, sensitivity.csv; from step
  // 15 on the links outside the bootstrap band, tf_bootstrap links.csv)
  const linkRows = bootLinks.length ? bootLinks : tfOf("sensitivity", z, s).filter(r => r.version === "links");
  const moved = linkRows.filter(r => r.change_in_se != null);
  const movedMost = moved.length ? moved.reduce((a, r) => (Math.abs(r.change_in_se) > Math.abs(a.change_in_se) ? r : a)) : null;
  // the lags of the links added (gamma_lead_n: k = -n; gamma_n: k = n), for the text of the check
  const linkLags = linkRows.filter(r => r.change_in_se == null)
    .map(r => (r.parameter.startsWith("gamma_lead_") ? -Number(r.parameter.slice(11)) : Number(r.parameter.slice(6))))
    .sort((a, b) => a - b).map(k => (k < 0 ? `−${-k}` : String(k)));
  // step 13 on: the standard errors of the block wild bootstrap (tf_bootstrap.py), which keep the size of every hour's
  // error (failure 5); the check is that its draws converged, the result how much larger they are than the model's
  const boot = tfOf("boot_coefficients", z, s);
  const bootWorst = boot.length ? boot.reduce((a, r) => (r.ratio > a.ratio ? r : a)) : null;
  // step 10 on: where the model has the lead (ω₋₁, the response one hour before the wind error), the spread is
  // allowed to move one hour first; the tests before the wind error then ask about anything earlier than that
  const lead = tfLeads(z, s);
  return [
    { stage: 1, id: "filter", name: "The filter leaves white noise", test: "Ljung–Box test of αₜ, m = 24, 48 and 168",
      p: lowest(tfOf("whiteness", z)), excuse: "band" },
    lead === 2 ? { stage: 2, id: "first", name: "The spread does not move first, beyond the lead in the model",
      test: `Q at the lags k = −24 to −3 (k = −1 and −2 are the lead)${yardstick}`,
      p: crossP("stage 2, before", shape?.p_negative_beyond_2), excuse: "links" }
      : lead === 1 ? { stage: 2, id: "first", name: "The spread does not move first, beyond the lead in the model",
        test: `Q at the lags k = −24 to −2 (k = −1 is the lead)${yardstick}`,
        p: crossP("stage 2, before", shape?.p_negative_beyond), excuse: "links" }
        : { stage: 2, id: "first", name: "The spread does not move first", test: `Q at the lags k = −24 to −1${yardstick}`,
          p: crossP("stage 2, before", shape?.p_negative), excuse: "links" },
    ...(bracket == null ? [] : [{ stage: 2, id: "band", name: "The band ±2/√N is right",
      test: "the bracket of Theorem 9.6 after the filter, right if below 1.05", ok: bracket < BRACKET_OK,
      result: `${num(bracket)} (${num(shape.bracket_before)} before the filter)` }]),
    { stage: 5, id: "white", name: "The prediction errors are white", test: "Ljung–Box test of εₜ, m = 24, 48 and 168",
      p: lowest(tests.filter(r => r.test === "whiteness")), excuse: "se" },
    ...(seWorst == null ? [] : [{ stage: 5, id: "se", name: "The standard errors are right",
      test: "the bracket of Theorem 9.6 for each response coefficient and εₜ, right if below 1.05",
      ok: seWorst.bracket < BRACKET_OK, result: `largest ${num(seWorst.bracket)} (${paramShort(seWorst.parameter)})` }]),
    ...(bootWorst == null ? [] : [{ stage: 5, id: "sizes", name: "The standard errors allow for errors of very different sizes",
      test: `block wild bootstrap, ${intText(bootWorst.draws)} draws, whole weeks of errors with random signs; right if every draw converged`,
      ok: bootWorst.failed === 0,
      result: `the bootstrap standard errors are up to ${num(bootWorst.ratio)} times the model's (${paramShort(bootWorst.parameter)})` }]),
    { stage: 5, id: "after", name: "The errors are unrelated to the wind error after it", test: `Q₊, k = 0 to 24${yardstick}`,
      p: crossP("stage 5, after", tests.find(r => r.test === "input, k = 0..24")?.p_value), excuse: "links" },
    { stage: 5, id: "before", name: "The errors are unrelated to the wind error before it",
      test: (lead === 2 ? "Q₋, k = −24 to −1, 22 df (ω₋₁ and ω₋₂ are estimated at k = −1 and −2)"
        : lead ? "Q₋, k = −24 to −1, 23 df (ω₋₁ is estimated at k = −1)" : "Q₋, k = −24 to −1") + yardstick,
      p: crossP("stage 5, before", tests.find(r => r.test === "input, k = -24..-1")?.p_value), excuse: "links" },
    // the links check is shown in the block of the open loop while that block is on the page (steps 6 to 9), in the
    // block of stage 5 after it
    ...(movedMost == null ? [] : [{ stage: 5, block: TF_ANALYSES.includes(tfState.step) ? "loop" : undefined, id: "links",
      name: "The response does not depend on the links left out",
      test: bootLinks.length
        ? "each response coefficient with the links outside the bootstrap band added, right if it moves by less than "
          + "one bootstrap standard error"
        : "each response coefficient with the links added, right if it moves by less than one standard error",
      ok: Math.abs(movedMost.change_in_se) < 1,
      result: `links at k = ${linkLags.join(", ") || "none"}: largest ${num(Math.abs(movedMost.change_in_se), 1)} `
        + `${bootLinks.length ? "bootstrap " : ""}standard errors (${paramShort(movedMost.parameter)})` }]),
  ];
}
// what a check means when it passes, when it fails, and the failure of the conclusion that holds the fix
const CHECK_TEXT = {
  filter: ["αₜ has no memory left, so the band of stage 2 can be used.",
    "αₜ still has some memory. Whether it makes the band of stage 2 too narrow is checked there, with the bracket of "
      + "Theorem 9.6.", 1],
  first: ["No sign that the spread moves before the wind error.",
    "The spread moves before the wind error, against the open loop the model assumes.", 4],
  band: ["What αₜ still remembers does not widen the band: the lags read in this stage are judged with the right band.",
    "αₜ and βₜ still remember the same lags, so the band is too narrow: the true band is √bracket times as wide.", 1],
  white: ["The model has caught the memory of the spread.",
    "Memory is left in the errors, so the standard errors and the F-test may be too small. From step 6 on, whether "
      + "they are is checked below, with the bracket of Theorem 9.6.", 2],
  se: ["The memory left in εₜ does not make the standard errors of the response too small, so they, and the F-test on "
      + "the same coefficients, can be used.",
    "The memory left in εₜ makes the standard errors too small: they must be widened by √bracket.", 2],
  sizes: ["The bootstrap keeps the size of every hour's error, extreme or not, and the extreme weeks together. From this "
      + "step on, the standard errors, the bands and the p-values of the F-tests are the bootstrap's.",
    "Some draws of the bootstrap did not converge, so its standard errors are less certain.", 5],
  links: ["With the links added, the response hardly moves: the model leaves them out without changing what it reads.",
    "With the links added, the response moves by more than its standard error: what the model reads depends on the "
      + "links it leaves out.", 4],
  after: ["The wind error explains nothing more after the hours of the response: the shape is right.",
    "The wind error still explains part of the errors: the shape of the response misses something.", 3],
  before: ["The errors do not move before the wind error: the open loop holds.",
    "The errors move before the wind error: the open loop does not hold.", 4],
};

function renderNewModel() {
  for (const img of document.querySelectorAll("#newmodel img[data-math]")) img.src = versioned(SITE.math[img.dataset.math]);
  drawTfGoal();
  if (!TF.effects) { missing($("#newmodel-status-table"), "tf_step_1 to tf_step_6"); return; }
  // the step switch of the model; the latest step first
  const steps = tfSteps();
  if (!steps.includes(tfState.step)) tfState.step = steps.at(-1);
  $("#newmodel-steps").replaceChildren(el("span", { class: "filters-label", text: "Step" }),
    seg(steps.map(s => [String(s), `Step ${s + 1}`]), String(tfState.step),
      value => { tfState.step = Number(value); renderNewModel(); }, "Step"));
  // what belongs to one step only ([data-tf-step]) is shown for that step; the step log marks the step shown
  // data-tf-step names one step ("1"), several ("2 3"), a step and all after it ("1+"), or a range ("6-9")
  const shown = value => (value.endsWith("+") ? tfState.step >= Number(value.slice(0, -1))
    : value.includes("-") ? (([a, b]) => tfState.step >= a && tfState.step <= b)(value.split("-").map(Number))
      : value.split(" ").map(Number).includes(tfState.step));
  for (const node of document.querySelectorAll("#newmodel [data-tf-step]")) node.hidden = !shown(node.dataset.tfStep);
  for (const card of document.querySelectorAll("#newmodel [data-log-step]")) {
    card.classList.toggle("current", Number(card.dataset.logStep) === tfState.step);
  }
  renderTfTree(steps);
  drawTfRoute();
  if (!tfState.pair) tfState.pair = `${SITE.zones[0]}|x_id_bal_spread`;
  setupTfReferences();
  renderTfStatus();
  renderTfExample();
  renderTfMeansTable();
  renderTfFilterTable();
  renderTfShapeTable();
  renderTfNoiseTable();
  renderTfCandidates();
  renderTfEstimates();
  renderTfChecksTable();
  renderTfLinkTable();
  renderTfSensitivityTable();
  renderTfSplitChart();
  renderTfSplitTable();
  renderTfQuarterTable();
  renderTfQuarterResolution();
  renderTfSegmentTable();
  renderTfSegmentTests();
  renderTfSegmentEstimates();
  renderTfBootSegments();
  renderTfBootCross();
  renderTfTypical();
  renderTfEffects();
  renderTfCrossval();
}

// the steps as a git graph, oldest first: the steps that change the model on the main line, the steps that add an
// analysis on a branch from the step before them (the model stays as it is), the branch joining the main line again
// at the next step that changes the model (or at the next fix, planned, if there is none yet). Name and state of each
// step come from its card in the step log below ([data-log-step]: its title and state pill); a row switches to its
// step
const TF_ANALYSES = [6, 7, 8, 9];  // the steps that add an analysis (code numbering); the others change the model
const TF_NEXT = ["Next", "the model with two inputs, the revision and the rest"];

function renderTfTree(steps) {
  const H = 34, mid = H / 2, MAIN = 14, BRANCH = 38, lane = { main: "var(--accent)", branch: "var(--series-4)" };
  const path = (d, color, dash) => svg("path", { d, class: `tree-line${dash ? " dash" : ""}`, style: `stroke:${color}` });
  const down = (x, y1, y2, color, dash = false) => path(`M${x},${y1} V${y2}`, color, dash);
  const bend = (x1, y1, x2, y2, color, dash = false) =>
    path(`M${x1},${y1} C${x1},${(y1 + y2) / 2} ${x2},${(y1 + y2) / 2} ${x2},${y2}`, color, dash);
  const graph = (...kids) => svg("svg", { viewBox: `0 0 52 ${H}`, "aria-hidden": "true" }, ...kids);
  const head = s => document.querySelector(`#newmodel [data-log-step="${s}"] .version-head`);
  const analyses = steps.filter(s => TF_ANALYSES.includes(s));
  const fork = analyses.length ? Math.max(...steps.filter(s => s < analyses[0])) : null;   // the branch starts here
  const merge = analyses.length ? steps.find(s => s > analyses.at(-1) && !TF_ANALYSES.includes(s)) : undefined;
  const rows = steps.map((s, i) => {
    const onBranch = analyses.includes(s), current = s === tfState.step, color = onBranch ? lane.branch : lane.main;
    const [name, ...what] = (head(s)?.querySelector("b")?.textContent || `Step ${s + 1}`).split(" · ");
    return el("li", {}, el("button", { type: "button", class: `tree-row${current ? " current" : ""}`,
      "aria-pressed": String(current), onclick: () => { tfState.step = s; renderNewModel(); } },
      graph(down(MAIN, i ? 0 : mid, H, lane.main), onBranch ? down(BRANCH, 0, H, lane.branch) : null,
        s === fork ? bend(MAIN, mid, BRANCH, H, lane.branch) : null,
        s === merge ? bend(BRANCH, 0, MAIN, mid, lane.branch) : null,
        svg("circle", { cx: onBranch ? BRANCH : MAIN, cy: mid, r: current ? 7.5 : 6, class: "tree-dot", style: `fill:${color}` })),
      el("span", { class: "tree-label" }, el("b", { text: name }), what.length ? ` · ${what.join(" · ")}` : ""),
      head(s)?.querySelector(".decision")?.cloneNode(true) ?? null));
  });
  rows.push(el("li", {}, el("div", { class: "tree-row planned" },
    graph(down(MAIN, 0, mid, lane.main, true), analyses.length && merge === undefined ? bend(BRANCH, 0, MAIN, mid, lane.branch, true) : null,
      svg("circle", { cx: MAIN, cy: mid, r: 6, class: "tree-dot planned", style: `stroke:${lane.main}` })),
    el("span", { class: "tree-label" }, el("b", { text: TF_NEXT[0] }), ` · ${TF_NEXT[1]}`),
    el("span", { class: "decision neutral", text: "planned" }))));
  $("#newmodel-tree").replaceChildren(...rows);
  legend($("#newmodel-tree-legend"), [["Changes the model", lane.main, "dot"],
    ["Adds an analysis, the model stays", lane.branch, "dot"], ["Planned", lane.main, "ring"]]);
}

// the goal: the spread = the response to the wind error + everything else
function drawTfGoal() {
  const wind = varColor(LOOP_WIND), spread = varColor("x_id_bal_spread"), accent = token("--accent");
  svgFigure("#newmodel-goal-diagram", 900, 150, "The spread is the response to the wind error plus everything else",
    clBox(30, 62, 190, 56, [["Wind forecast error", "cl-name"], [[["X", "t"]], "cl-sym"]], { color: wind }),
    svgArrow(220, 90, 298, 90),
    clBox(300, 62, 250, 56, [["The response: what we want", "cl-name"], [[["h", "0"], [", h", "1"], [", h", "2"], [", …", ""]], "cl-sym"]],
      { color: accent }),
    svgArrow(550, 90, 628, 90),
    clSum(642, 90),
    clBox(560, 6, 165, 34, [[[["N", "t"], [": everything else", ""]], "cl-name"]], { plain: true }),
    svgArrow(642, 40, 642, 75),
    svgArrow(655, 90, 718, 90),
    clBox(720, 62, 160, 56, [["Spread", "cl-name"], [[["Y", "t"]], "cl-sym"]], { color: spread }),
    svg("text", { class: "cl-note mid", x: 425, y: 140, text: "measured step by step on this page" }));
}

// the route: the six stages, what goes in and comes out, and the way back when a check fails; in a step with the hour
// and month means, their box comes first
function drawTfRoute() {
  const means = tfHasMeans();
  const steps = [...(means ? [["Calendar means", "in: the series", "out: Xₜ, Yₜ"]] : []),
    ["1 Pre-whitening", "in: Xₜ", "out: αₜ"], ["2 Identification", "in: αₜ, Yₜ", "out: b, s"],
    ["3 Noise model", "in: Yₜ, Xₜ, b, s", "out: φ(B)"], ["4 Estimation", "in: b, φ(B)", "out: ω, δ, εₜ"],
    ["5 Model checking", "in: εₜ, αₜ", "out: pass or fail"], ["6 The response", "in: ω, δ", "out: hₖ, H(1)"]];
  const o = means ? 1 : 0;  // the position of stage 1
  const phases = [["Prepare", 0, o], ["Identify", o + 1, o + 2], ["Estimate", o + 3, o + 3], ["Check", o + 4, o + 4],
    ["Answer", o + 5, o + 5]];
  // the gap before stage 6 is wider, for the word "passes"
  const last = steps.length - 1, W = means ? 120 : 126, G = means ? 20 : 22;
  const x = i => 14 + i * (W + G) + (i === last ? 44 : 0), mid = i => x(i) + W / 2;
  const fb = token("--series-4");
  svgFigure("#newmodel-route-diagram", means ? 1040 : 930, 200, "The six stages of the estimation, and the way back when a check fails",
    ...phases.flatMap(([name, a, b]) => [svg("text", { class: "cl-title", x: (x(a) + x(b) + W) / 2, y: 18,
      "text-anchor": "middle", text: name }), svg("path", { class: "cl-link", d: `M${x(a)},28 H${x(b) + W}` })]),
    ...steps.flatMap(([name, input, output], i) => [
      clBox(x(i), 40, W, 78, [[name, "cl-name"], [input, ""], [output, ""]], i === last ? { color: token("--accent") } : { plain: true }),
      i < last ? svgArrow(x(i) + W, 79, x(i + 1) - 2, 79) : null]),
    svg("text", { class: "cl-note mid", x: (x(last - 1) + W + x(last)) / 2, y: 70, text: "passes" }),
    svgPathArrow([[mid(last - 1), 118], [mid(last - 1), 158], [mid(0), 158], [mid(0), 120]], "feedback", fb),
    svg("text", { class: "cl-note mid", x: (mid(0) + mid(last - 1)) / 2, y: 178,
      text: "a check fails: a new step with a fix, through all the stages again" }));
}

// the status board: every check, for every zone and spread
function renderTfStatus() {
  const pairs = tfPairs(), names = tfChecks(...pairs[0]);
  // step 10 on the check "first" asks, where a model has the lead, about the lags before it (the row says so)
  const anyLead = pairs.some(([z, s]) => tfHasLead(z, s));
  const rowName = c => (c.id === "first" && anyLead ? "The spread does not move first (beyond ω₋₁ where the model has it)"
    : c.name);
  const rows = names.map((c, i) => [String(c.stage), rowName(c), ...pairs.map(([z, s]) => {
    const checks = tfChecks(z, s);
    return statePill(checkState(checks[i], checks));
  })]);
  rows.push(["6", "The response can be read", ...pairs.map(([z, s]) => {
    const all = tfReadable(tfChecks(z, s));
    return el("span", { class: `decision ${all ? "good" : "critical"}`, text: all ? "yes" : "not yet" });
  })]);
  // step 16 on (code 15): does the effect hold on hours not used for estimation (stage 6, section 7)? Yes if the
  // wind error lowers the prediction errors of the hours left out, pooled over the four groups of days. It is not a
  // check of the model, so it does not decide whether the response can be read
  if (tfMine("crossval").length) rows.push(["6", "The effect holds on hours not used for estimation", ...pairs.map(([z, s]) => {
    const all = tfOf("crossval", z, s).find(r => r.fold === "all"), ok = all != null && all.fall > 0;
    return el("span", { class: `decision ${ok ? "good" : "critical"}`, text: ok ? "yes" : "no" });
  })]);
  $("#newmodel-status-table").replaceChildren(tfTable(["Stage", "Check", ...pairs.map(([z, s]) => `${z} · ${shortName(s)}`)],
    rows, 2));
}

// the example: the choice above each chart, and everything that follows it
function renderTfExample() {
  for (const box of document.querySelectorAll("#newmodel .tf-pick")) {
    box.replaceChildren(el("span", { class: "filters-label", text: "Example" }),
      seg(tfPairs().map(([z, s]) => [`${z}|${s}`, `${z} · ${shortName(s)}`]), tfState.pair,
        v => { tfState.pair = v; renderTfExample(); }, "Example"));
  }
  renderTfMeans();
  renderTfWeek();
  renderTfFilterAcf();
  renderTfCcf();
  renderTfNoiseAcf();
  renderTfBic();
  renderTfChecks();
  renderTfLinkChart();
  renderTfQuarterChart();
  renderTfSegmentChart();
  renderTfResponse();
  renderTfCheckBlocks();
}

// the marks on a correlation chart: bars outside the band in red, their count against chance, the two largest labelled
function bandMarks(rows, band, { unit = " h", count = true } = {}) {
  const outside = rows.filter(r => Math.abs(r.r) > band);
  const top = [...outside].sort((a, b) => Math.abs(b.r) - Math.abs(a.r)).slice(0, 2);
  return {
    colors: rows.map(r => (Math.abs(r.r) > band ? token("--critical") : token("--text-muted"))),
    notes: [...(count ? [{ xref: "paper", yref: "paper", x: 1, y: 1, xanchor: "right", yanchor: "top", showarrow: false,
      text: `${outside.length} of ${rows.length} outside the band · about ${Math.round(0.05 * rows.length)} by chance`,
      font: { size: 11, color: token("--text-secondary") }, bgcolor: token("--surface-1") }] : []),
    ...top.map(r => ({ x: r.k, y: r.r, text: `${num(r.k, 0)}${unit}`, showarrow: true, arrowhead: 0, ax: 0, ay: r.r > 0 ? -16 : 16,
      font: { size: 11, color: token("--critical") }, arrowcolor: token("--critical") }))],
  };
}

// the hour and month means (step 1 on): the average wind error at each hour of the day and in each month, for the zone of the example
function renderTfMeans() {
  const [z] = tfPair(), rows = tfOf("means", z), wind = varColor(LOOP_WIND);
  if (!rows.length) return;
  const hours = rows.filter(r => r.calendar === "fe_hour"), months = rows.filter(r => r.calendar === "fe_month_of_sample");
  const monthOf = m => MONTHS[Number(m.slice(5, 7)) - 1];   // "2025-03" -> "Mar"
  const names = months.map(r => `${monthOf(r.month)} ${r.month.slice(0, 4)}`);
  const y = { ...axisStyle("MW, forecast minus actual"), zeroline: true };
  const bars = (x, values, hover) => [{ type: "bar", x, y: values, marker: { color: wind }, hovertemplate: hover }];
  legend($("#newmodel-means-hour-legend"), [[`Average at each hour, ${z}`, wind, "bar"]]);
  legend($("#newmodel-means-month-legend"), [[`Average in each month, ${z}`, wind, "bar"]]);
  Plotly.react($("#newmodel-means-hour"), bars(hours.map(r => r.value), hours.map(r => r.mean),
    `${z}, %{x}:00: %{y:,.0f} MW<extra></extra>`),
  tfLayout({ showlegend: false, bargap: 0.2, yaxis: y,
    xaxis: { ...axisStyle("Hour of the day, Copenhagen time"), dtick: 3, range: [-0.6, 23.6], zeroline: false } }), tfConfig);
  Plotly.react($("#newmodel-means-month"), bars(names, months.map(r => r.mean), `${z}, %{x}: %{y:,.0f} MW<extra></extra>`),
  tfLayout({ showlegend: false, bargap: 0.2, yaxis: y, margin: { l: 60, r: 16, t: 10, b: 54 },
    // the year is written under the first month and under January
    xaxis: { ...axisStyle(""), type: "category", tickvals: names,
      ticktext: months.map((r, i) => (i === 0 || r.month.endsWith("-01") ? `${monthOf(r.month)}<br>${r.month.slice(0, 4)}`
        : monthOf(r.month))) } }), tfConfig);
}

// stage 1: one week of the wind error X_t and of its new part alpha_t, hour by hour; in a step with the hour and
// month means also the wind error as it is (dotted)
function renderTfWeek() {
  const [z] = tfPair(), rows = tfOf("week", z), means = tfHasMeans();
  if (!rows.length) return;
  const x = rows.map((_, i) => i), wind = varColor(LOOP_WIND), ink = token("--text-primary");
  legend($("#newmodel-week-legend"), means
    ? [[`Wind forecast error as it is, ${z}`, wind, "dashed"], ["After its hour and month means, Xₜ", wind],
      ["Its new part αₜ, after the filter", ink]]
    : [[`Wind forecast error Xₜ, ${z}`, wind], ["Its new part αₜ, after the filter", ink]]);
  Plotly.react($("#newmodel-week"), [
    ...(means ? [{ type: "scatter", mode: "lines", x, y: rows.map(r => r.raw), line: { color: wind, width: 1.2, dash: "dot" },
      hovertemplate: "as it is = %{y:,.0f} MW<extra></extra>" }] : []),
    { type: "scatter", mode: "lines", x, y: rows.map(r => r.wind), line: { color: wind, width: 2 },
      hovertemplate: "Xₜ = %{y:,.0f} MW<extra></extra>" },
    { type: "scatter", mode: "lines", x, y: rows.map(r => r.alpha), line: { color: ink, width: 1.4 },
      hovertemplate: "αₜ = %{y:,.0f} MW<extra></extra>" }],
  tfLayout({ hovermode: "x unified", showlegend: false,
    xaxis: { ...axisStyle("6 to 12 October 2025"), tickvals: [0, 24, 48, 72, 96, 120, 144],
      ticktext: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], range: [0, x.length - 1] },
    yaxis: { ...axisStyle("MW"), zeroline: true } }), tfConfig);
}

// stage 1: the autocorrelation of the wind error (line) and of alpha_t (bars), lags 1 to 168, with the band
function renderTfFilterAcf() {
  const [z] = tfPair(), rows = tfOf("filter_acf", z);
  const wind = rows.filter(r => r.series === "wind"), alpha = rows.filter(r => r.series === "alpha");
  if (!alpha.length) return;
  const marks = bandMarks(alpha, alpha[0].band);
  legend($("#newmodel-filter-acf-legend"), [[`Xₜ, the wind error${tfHasMeans() ? " after its means" : ""}`,
    varColor(LOOP_WIND), "line"],
    ["αₜ, inside the band", token("--text-muted"), "bar"], ["αₜ, outside the band", token("--critical"), "bar"],
    ["±2/√N", token("--grid"), "bar"]]);
  Plotly.react($("#newmodel-filter-acf"), [
    { type: "bar", x: alpha.map(r => r.k), y: alpha.map(r => r.r), marker: { color: marks.colors },
      hovertemplate: "lag %{x}: %{y:.3f}<extra>αₜ</extra>" },
    { type: "scatter", mode: "lines", x: wind.map(r => r.k), y: wind.map(r => r.r), line: { color: varColor(LOOP_WIND), width: 2 },
      hovertemplate: "lag %{x}: %{y:.3f}<extra>wind error</extra>" }],
  tfLayout({ showlegend: false, bargap: 0.2, shapes: [bandShape(alpha[0].band, 0.5, 168.5)], annotations: marks.notes,
    xaxis: { ...axisStyle("Lag (hours)"), dtick: 24, range: [0, 169], zeroline: false },
    yaxis: { ...axisStyle("Autocorrelation"), zeroline: true } }), tfConfig);
}

// stage 2: the pre-whitened cross-correlation, k = -48..48; the lags read as the response in the spread's colour, bars
// before the wind error outside the band in red
function renderTfCcf() {
  const [z, s] = tfPair(), rows = tfOf("ccf", z, s), shape = tfOf("shape", z, s)[0];
  if (!rows.length) return;
  const band = rows[0].band, col = varColor(s);
  const read = k => shape && shape.b != null && k >= shape.b && k <= shape.b + shape.s;
  const colorOf = r => (read(r.k) ? col : Math.abs(r.r) <= band ? token("--axis")
    : r.k < 0 ? token("--critical") : token("--text-secondary"));
  const before = rows.filter(r => r.k < 0), outBefore = before.filter(r => Math.abs(r.r) > band).length;
  legend($("#newmodel-ccf-legend"), [["Read as the response (b to b + s)", col, "bar"],
    ["Outside the band before the wind error", token("--critical"), "bar"],
    ["Outside the band after it, not read (after hour 5)", token("--text-secondary"), "bar"],
    ["Inside the band", token("--axis"), "bar"], ["±2/√N", token("--grid"), "bar"]]);
  const note = (x, text) => ({ xref: "x", yref: "paper", x, y: 1, yanchor: "top", showarrow: false, text,
    font: { size: 11, color: token("--text-secondary") } });
  Plotly.react($("#newmodel-ccf"), [{ type: "bar", x: rows.map(r => r.k), y: rows.map(r => r.r),
    marker: { color: rows.map(colorOf) }, hovertemplate: "k = %{x}: %{y:.3f}<extra></extra>" }],
  tfLayout({ showlegend: false, bargap: 0.25,
    shapes: [bandShape(band, -48.5, 48.5), { type: "rect", xref: "x", yref: "paper", x0: -48.5, x1: -0.5, y0: 0,
      y1: 1, fillcolor: token("--surface-2"), opacity: 0.8, line: { width: 0 }, layer: "below" }],
    annotations: [note(-24, `before the wind error: ${outBefore} of ${before.length} outside · about ${Math.round(0.05 * before.length)} by chance`),
      note(24, shape?.b == null ? "after the wind error: no response read" : `after: read as the response, b = ${shape.b}, s = ${shape.s}`)],
    xaxis: { ...axisStyle("Lag k (hours): the spread k hours after the new part of the wind error"), dtick: 12,
      range: [-49, 49], zeroline: false },
    yaxis: { ...axisStyle("Cross-correlation"), zeroline: true } }), tfConfig);
}

// stage 3: the autocorrelation of N_t (line) and of what the noise model leaves, eps_t (bars)
function renderTfNoiseAcf() {
  const [z, s] = tfPair(), rows = tfOf("noise_acf", z, s);
  const noise = rows.filter(r => r.series === "noise"), eps = rows.filter(r => r.series === "eps");
  if (!eps.length) return;
  const marks = bandMarks(eps, eps[0].band);
  legend($("#newmodel-noise-legend"), [[`Nₜ: the ${shortName(s)} spread without the wind error`, varColor(s), "line"],
    ["εₜ, inside the band", token("--text-muted"), "bar"], ["εₜ, outside the band", token("--critical"), "bar"],
    ["±2/√N", token("--grid"), "bar"]]);
  Plotly.react($("#newmodel-noise-acf"), [
    { type: "bar", x: eps.map(r => r.k), y: eps.map(r => r.r), marker: { color: marks.colors },
      hovertemplate: "lag %{x}: %{y:.3f}<extra>εₜ</extra>" },
    { type: "scatter", mode: "lines", x: noise.map(r => r.k), y: noise.map(r => r.r), line: { color: varColor(s), width: 2 },
      hovertemplate: "lag %{x}: %{y:.3f}<extra>Nₜ</extra>" }],
  tfLayout({ showlegend: false, bargap: 0.2, shapes: [bandShape(eps[0].band, 0.5, 168.5)], annotations: marks.notes,
    xaxis: { ...axisStyle("Lag (hours)"), dtick: 24, range: [0, 169], zeroline: false },
    yaxis: { ...axisStyle("Autocorrelation"), zeroline: true } }), tfConfig);
}

// stage 4: BIC of the eight shapes minus the lowest; the chosen one (0) in the accent colour
function renderTfBic() {
  const [z, s] = tfPair(), rows = tfOf("candidates", z, s);
  if (!rows.length) return;
  const best = Math.min(...rows.map(r => r.bic)), accent = token("--accent");
  Plotly.react($("#newmodel-bic"), [{ type: "bar", x: rows.map(shapeName), y: rows.map(r => r.bic - best),
    marker: { color: rows.map(r => (r.chosen ? accent : token("--axis"))) },
    text: rows.map(r => (r.chosen ? "chosen" : (r.bic - best).toFixed(1))), textposition: "outside", cliponaxis: false,
    textfont: { size: 11, color: token("--text-secondary") }, hovertemplate: "%{x}: +%{y:.1f}<extra></extra>" }],
  tfLayout({ showlegend: false, bargap: 0.35, margin: { l: 60, r: 120, t: 24, b: 44 },
    shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 10, y1: 10, line: { color: token("--text-muted"), width: 1, dash: "dot" } }],
    annotations: [{ xref: "paper", x: 1, y: 10, xanchor: "left", yanchor: "middle", xshift: 6, showarrow: false,
      text: "10: clearly worse<br>above this line", align: "left", font: { size: 11, color: token("--text-muted") } }],
    xaxis: { ...axisStyle("The shape: r = 1 if the response fades, s = hours of direct response"), type: "category" },
    yaxis: { ...axisStyle("BIC minus the lowest"), rangemode: "tozero" } }), tfConfig);
}

// stage 5: the autocorrelation of the prediction errors (left) and their cross-correlation with alpha_t (right)
function renderTfChecks() {
  const [z, s] = tfPair(), acf = tfOf("check_acf", z, s), ccf = tfOf("check_ccf", z, s);
  if (!acf.length) return;
  // step 15 on (code 14): the bootstrap band of each lag k = -24..24 (tf_bootstrap.py, question 4) replaces ±2/√N
  // there, for the colours and the counts as for the links check; beyond ±24 the band stays ±2/√N
  const bootBand = new Map(tfOf("boot_band", z, s).map(r => [r.k, r.band_bootstrap]));
  const outside = r => Math.abs(r.r) > (bootBand.get(r.k) ?? r.band);
  const left = bandMarks(acf, acf[0].band), right = bandMarks(ccf, ccf[0].band, { count: false });
  if (bootBand.size) {
    right.colors = ccf.map(r => (outside(r) ? token("--critical") : token("--text-muted")));
    right.notes = [...ccf.filter(outside)].sort((a, b) => Math.abs(b.r) - Math.abs(a.r)).slice(0, 2)
      .map(r => ({ x: r.k, y: r.r, text: `${num(r.k, 0)} h`, showarrow: true, arrowhead: 0, ax: 0, ay: r.r > 0 ? -16 : 16,
        font: { size: 11, color: token("--critical") }, arrowcolor: token("--critical") }));
  }
  const outBefore = ccf.filter(r => r.k < 0 && outside(r)).length;
  const outAfter = ccf.filter(r => r.k >= 0 && outside(r)).length;
  legend($("#newmodel-checks-legend"), [["Inside the band", token("--text-muted"), "bar"],
    ["Outside the band", token("--critical"), "bar"], ["±2/√N", token("--grid"), "bar"],
    ...(bootBand.size ? [["Bootstrap band, k = −24 to 24 (95 % of the draws inside)", token("--text-secondary"), "line"]] : [])]);
  const bootLine = sign => ({ type: "scatter", mode: "lines", x: [...bootBand.keys()], y: [...bootBand.values()].map(v => sign * v),
    xaxis: "x2", yaxis: "y2", line: { color: token("--text-secondary"), width: 1.2, dash: "dot", shape: "hvh" },
    hovertemplate: "k = %{x}: bootstrap band ±%{y:.3f}<extra></extra>" });
  const title = (x, text) => ({ xref: "paper", yref: "paper", x, y: 1.02, xanchor: "left", yanchor: "bottom",
    showarrow: false, text, font: { size: 12, color: token("--text-secondary") } });
  const count = (x, text) => ({ xref: "paper", yref: "paper", x, y: 0.98, xanchor: "right", yanchor: "top", showarrow: false,
    text, font: { size: 11, color: token("--text-secondary") }, bgcolor: token("--surface-1") });
  const top = Math.max(0.06, ...acf.map(r => Math.abs(r.r)), ...ccf.map(r => Math.abs(r.r))) * 1.25;
  Plotly.react($("#newmodel-checks"), [
    { type: "bar", x: acf.map(r => r.k), y: acf.map(r => r.r), marker: { color: left.colors }, xaxis: "x", yaxis: "y",
      hovertemplate: "lag %{x}: %{y:.3f}<extra>prediction errors</extra>" },
    { type: "bar", x: ccf.map(r => r.k), y: ccf.map(r => r.r), marker: { color: right.colors }, xaxis: "x2", yaxis: "y2",
      hovertemplate: "k = %{x}: %{y:.3f}<extra>errors and αₜ</extra>" },
    ...(bootBand.size ? [bootLine(1), bootLine(-1)] : [])],
  tfLayout({ showlegend: false, margin: { l: 60, r: 16, t: 30, b: 44 }, bargap: 0.25,
    shapes: [bandShape(acf[0].band, 0.5, 168.5, "x", "y"), bandShape(ccf[0].band, -48.5, 48.5, "x2", "y2"),
      { type: "rect", xref: "x2", yref: "paper", x0: -48.5, x1: -0.5, y0: 0, y1: 1, fillcolor: token("--surface-2"),
        opacity: 0.8, line: { width: 0 }, layer: "below" }],
    annotations: [title(0, "Memory of the prediction errors"), title(0.54, "Prediction errors and the new part of the wind error"),
      count(0.46, `${acf.filter(r => Math.abs(r.r) > acf[0].band).length} of ${acf.length} outside · about ${Math.round(0.05 * acf.length)} by chance`),
      count(1, `before: ${outBefore} of ${ccf.filter(r => r.k < 0).length} outside · after: ${outAfter} of `
        + `${ccf.filter(r => r.k >= 0).length} · about 2 each by chance`),
      ...left.notes.filter(n => n.showarrow).map(n => ({ ...n, xref: "x", yref: "y" })),
      ...right.notes.map(n => ({ ...n, xref: "x2", yref: "y2" }))],
    xaxis: { ...axisStyle("Lag (hours)"), domain: [0, 0.46], dtick: 24, range: [0, 169], zeroline: false },
    yaxis: { ...axisStyle("Correlation"), range: [-top, top], zeroline: true },
    xaxis2: { ...axisStyle("Lag k: left of 0 the error comes first"), domain: [0.54, 1], anchor: "y2", dtick: 12,
      range: [-49, 49], zeroline: false },
    yaxis2: { ...axisStyle(""), anchor: "x2", range: [-top, top], zeroline: true } }), tfConfig);
}

// stage 6: the impulse response of the example, k = 0..12, per 100 MW, with +-1.96 standard errors; marked as not a
// result while a check fails
function renderTfResponse() {
  const [z, s] = tfPair(), rows = tfOf("response", z, s);
  if (!rows.length) return;
  const readable = tfReadable(tfChecks(z, s)), col = varColor(s);
  const kMax = Math.max(...rows.map(r => r.k));   // 24 since step 4 (the response one day later)
  const kMin = Math.min(0, ...rows.map(r => r.k));   // -1 where the model has the lead (step 10 on)
  // step 13 on: the 95 % band of the block wild bootstrap (its k is text: "-1", "0", ..., "total")
  const boot = tfOf("boot_response", z, s).filter(r => r.k !== "total");
  const bootAt = k => boot.find(r => Number(r.k) === k);
  legend($("#newmodel-response-legend"), [[`${z} · ${shortName(s)}`, col, "bar"],
    [boot.length ? "95 % bootstrap band" : "±1.96 standard errors", token("--text-primary"), "vline"]]);
  // no error bar where the response is exactly 0 (after b + s when r = 0)
  const errorBars = boot.length
    ? { type: "data", symmetric: false, array: rows.map(r => (r.se > 0 && bootAt(r.k) ? bootAt(r.k).high - r.h : NaN)),
      arrayminus: rows.map(r => (r.se > 0 && bootAt(r.k) ? r.h - bootAt(r.k).low : NaN)) }
    : { type: "data", array: rows.map(r => (r.se > 0 ? 1.96 * r.se : NaN)) };
  Plotly.react($("#newmodel-response"), [{ type: "bar", x: rows.map(r => r.k), y: rows.map(r => r.h),
    marker: { color: col, opacity: readable ? 1 : 0.45 },
    error_y: { ...errorBars, color: token("--text-primary"), thickness: 1.2, width: 4 },
    hovertemplate: `k = %{x}: %{y:.2f} ${PER_100}<extra></extra>` }],
  tfLayout({ showlegend: false, bargap: 0.35,
    annotations: readable ? [] : [{ xref: "paper", yref: "paper", x: 0.5, y: 0.98, yanchor: "top", showarrow: false,
      text: "Not a result yet: the model fails its checks", font: { size: 13, color: token("--critical") },
      bgcolor: token("--surface-1"), bordercolor: token("--critical"), borderpad: 4 }],
    xaxis: { ...axisStyle(kMin < 0 ? "k: hours after the wind error (−1: one hour before)" : "k: hours after the wind error"),
      dtick: kMax > 12 ? 2 : 1, range: [kMin - 0.6, kMax + 0.6], zeroline: false },
    yaxis: { ...axisStyle(PER_100), zeroline: true } }), tfConfig);
}

// the check of each stage for the example, in the step shown: passes or fails, what it means, and where the fix is
function renderTfCheckBlocks() {
  const [z, s] = tfPair(), checks = tfChecks(z, s), example = `Step ${tfState.step + 1} · ${z} · ${shortName(s)}`;
  const failed = checks.filter(c => checkState(c, checks) === "fail");
  const excused = checks.filter(c => ["harmless", "limitation"].includes(checkState(c, checks)));
  // the block a check is shown in: its stage, or its own block (the check of the open loop, step 6 on: "loop")
  const blockOf = c => c.block ?? String(c.stage);
  for (const box of document.querySelectorAll("#newmodel .check-block")) {
    const key = box.dataset.stage, stage = Number(key);
    let body;
    if (stage === 3) {  // no formal test in this stage: the count outside the band
      const eps = tfOf("noise_acf", z, s).filter(r => r.series === "eps");
      const out = eps.filter(r => Math.abs(r.r) > r.band).length;
      body = [el("p", { text: `No formal test in this stage. ${out} of ${eps.length} autocorrelations of εₜ lie outside `
        + `the band, where about ${Math.round(0.05 * eps.length)} would by chance. The formal test is in stage 5.` })];
    } else if (stage === 4) {
      const c = tfOf("candidates", z, s).find(r => r.chosen);
      body = [el("p", { text: `No test in this stage. BIC picks b = ${c.b}, r = ${c.r}, s = ${c.s}`
        + `${c.day ? ", with ω₂₄" : ""}${["", ", with the lead ω₋₁ (one hour before)",
          ", with the lead ω₋₁ and ω₋₂ (one and two hours before)"][c.lead ?? 0]}. Whether this model `
        + "is good enough is checked in stage 5." })];
    } else if (stage === 6) {
      body = [el("div", { class: "check-row" }, el("span", { class: `decision ${failed.length ? "critical" : "good"}`,
        text: failed.length ? "not readable" : "readable" }),
      el("p", { text: failed.length ? `${failed.length} of ${checks.length} checks fail for ${z} · ${shortName(s)}. The `
        + "numbers of this stage are not readable."
        : excused.length ? `Every check passes, or fails in a way shown not to change what the model reads `
          + `(${excused.length} fails · harmless or limitation): the response can be read.`
          : "All checks pass: the response can be read." }))];
    } else {
      const mine = checks.filter(c => blockOf(c) === key);
      body = mine.length ? mine.map(c => {
        const state = checkState(c, checks), [good, bad, fix] = CHECK_TEXT[c.id];
        const excuse = checks.find(x => x.id === c.excuse);
        const why = { harmless: `Harmless: "${excuse?.name}" passes, so this failure does not change what the model reads.`,
          limitation: `Limitation: "${excuse?.name}" passes. The model leaves this link out, and the page says so, but the `
            + "response does not change when it is added." }[state];
        return el("div", { class: "check-row" }, statePill(state),
          el("div", {}, el("b", { text: c.name }), ` · ${c.test}: ${c.result ?? `p ${fmtP(c.p)}`}`,
            el("p", { class: "check-means", text: state === "pass" ? good : bad }),
            why ? el("p", { class: "check-means", text: why })
              : state === "fail" ? el("p", { class: "check-means" }, "Fix: see the ",
                el("a", { href: "#newmodel/conclusion", text: "Conclusion" }), `, failure ${fix}.`) : null));
      }) : [el("p", { text: "This check starts in step 7." })];
    }
    box.classList.toggle("fails", stage !== 3 && stage !== 4 && (stage === 6 ? failed.length > 0
      : checks.some(c => blockOf(c) === key && checkState(c, checks) === "fail")));
    box.replaceChildren(el("div", { class: "check-label", text: `Check · ${example}` }), ...body);
  }
}

/* the reference charts: small sketches drawn for illustration, opened from the button next to each real chart */
function seeded(seed) {  // the same random numbers on every visit
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), a | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const wiggle = (n, seed, sd) => { const r = seeded(seed); return Array.from({ length: n }, () => (r() + r() + r() - 1.5) * 2 * sd); };
const lags = (n, from = 1) => Array.from({ length: n }, (_, i) => from + i);

// one sketch: bars (or a line) of values at the lags `ks`, the band, an optional shaded negative side
function sketch(ks, values, { band = null, ymax = null, line = false, ticks = [], shade = false, colorOf = null } = {}) {
  const W = 280, H = 118, L = 6, R = 6, T = 8, B = 20, n = values.length;
  const top = ymax ?? (Math.max(...values.map(Math.abs)) * 1.15 || 1);
  const positive = values.every(v => v >= 0);  // only values above 0: the axis at the bottom, not in the middle
  const step = (W - L - R) / n, x = i => L + (i + 0.5) * step;
  const y = v => (positive ? T + (H - T - B) * (1 - v / top) : T + (H - T - B) / 2 * (1 - v / top));
  const at = k => x(ks.indexOf(k));
  const base = token("--text-secondary");
  return svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "ref-sketch", role: "img", "aria-hidden": "true" },
    shade ? svg("rect", { x: L, y: T, width: at(0) - L - step / 2, height: H - T - B, class: "ref-shade" }) : null,
    band != null ? svg("rect", { x: L, y: y(band), width: W - L - R, height: y(-band) - y(band), class: "ref-band" }) : null,
    svg("line", { x1: L, x2: W - R, y1: y(0), y2: y(0), class: "ref-axis" }),
    line ? svg("path", { class: "ref-line", style: `stroke:${base}`, d: values.map((v, i) => `${i ? "L" : "M"}${x(i)},${y(v)}`).join(" ") })
      : svg("g", {}, ...values.map((v, i) => svg("line", { x1: x(i), x2: x(i), y1: y(0), y2: y(v),
        style: `stroke:${colorOf ? colorOf(ks[i], v) : band != null && Math.abs(v) > band ? token("--critical") : base};`
          + `stroke-width:${Math.max(1, Math.min(12, step * 0.6))}` }))),
    ...ticks.map(([k, text]) => svg("text", { x: at(k), y: H - 5, class: "ref-tick", text })));
}

const ACF_BAND = 0.022, ACF_TOP = 0.075;  // the band of about 8,600 hours, and the top of the sketches without memory
const acfTicks = [[24, "24"], [72, "72"], [120, "120"], [168, "168 h"]];
const acfSketch = values => () => sketch(lags(168), values, { band: ACF_BAND, ymax: ACF_TOP, ticks: acfTicks });
const ccfSketch = (values, colorBefore = true) => () => sketch(lags(49, -24), values, { band: ACF_BAND, ymax: ACF_TOP,
  shade: true, ticks: [[-24, "−24"], [0, "0"], [24, "24"]],
  colorOf: (k, v) => (Math.abs(v) <= ACF_BAND ? token("--text-secondary") : k < 0 && colorBefore ? token("--critical") : token("--accent")) });
const white168 = wiggle(168, 11, ACF_BAND / 2), white49 = wiggle(49, 21, ACF_BAND / 3);  // at most 3 sd = the band: no bar outside by chance
const REF_ITEMS = {
  acfWhite: { kind: "good", name: "White noise", draw: acfSketch(white168),
    text: "All bars inside the grey band, without a pattern: each hour says nothing about the next. About 1 bar in 20 "
      + "falls outside by chance, so a few isolated red bars are normal." },
  acfMemory: { kind: "bad", name: "Memory left", draw: () => sketch(lags(168), lags(168).map((k, i) => 0.93 ** k + white168[i]),
    { band: ACF_BAND, ymax: 1, ticks: acfTicks }),
    text: "Bars start high and fall slowly: the series still remembers its past hours. The filter or the noise model is "
      + "too short." },
  acfDaily: { kind: "bad", name: "Daily rhythm left", draw: acfSketch(lags(168).map((k, i) => white168[i]
    + (k % 24 === 0 ? 0.06 * 0.8 ** (k / 24 - 1) : 0))),
    text: "Spikes at 24, 48, 72 hours: the same hour of the days before still predicts. The pattern of the hour of the "
      + "day is not taken out." },
  acfWeekly: { kind: "bad", name: "Weekly rhythm left", draw: acfSketch(lags(168).map((k, i) => white168[i]
    + (k === 168 ? 0.055 : k === 167 ? 0.03 : 0))),
    text: "A spike at 168 hours: the same hour one week before still predicts. Weekdays and weekends differ." },
  ccfNone: { kind: "info", name: "No link", draw: ccfSketch(white49),
    text: "All bars inside the band: the spread does not react to the new part of the wind error." },
  ccfSame: { kind: "info", name: "The same hour only", draw: ccfSketch(lags(49, -24).map((k, i) => white49[i] + (k === 0 ? -0.06 : 0))),
    text: "One bar at k = 0: the spread reacts in the hour of the wind error and not after. b = 0, s = 0." },
  ccfFades: { kind: "info", name: "A response that fades", draw: ccfSketch(lags(49, -24).map((k, i) => white49[i]
    + (k >= 0 ? -0.06 * 0.65 ** k : 0))),
    text: "Bars from k = 0 that shrink step by step: the response starts at once and fades slowly. r = 1." },
  ccfBounce: { kind: "info", name: "Down, then up", draw: ccfSketch(lags(49, -24).map((k, i) => white49[i]
    + (k === 0 ? -0.06 : k === 2 ? 0.04 : 0))),
    text: "A bar below 0, then one above a few hours later: the spread falls and partly bounces back. b = 0, s = 2." },
  ccfFirst: { kind: "bad", name: "The spread moves first", draw: ccfSketch(lags(49, -24).map((k, i) => white49[i]
    + (k === -1 ? 0.045 : k === -2 ? 0.035 : 0))),
    text: "Bars left of 0 outside the band: the spread moves before the wind error. The open loop does not hold." },
  seriesWhite: { kind: "good", name: "White noise", draw: () => sketch(lags(168), wiggle(168, 31, 1), { line: true, ymax: 3.2 }),
    text: "Jumps up and down around 0 at random, without long runs. This is what αₜ should look like." },
  seriesMemory: { kind: "info", name: "Memory", draw: () => {
    const e = wiggle(168, 41, 0.35), v = [];
    e.forEach((x, i) => v.push((i ? v[i - 1] * 0.97 : 0) + x));
    return sketch(lags(168), v, { line: true });
  }, text: "Long runs above or below 0: each hour is like the hour before. The wind error looks like this." },
  respStops: { kind: "info", name: "Stops after s hours (r = 0)", draw: () => sketch(lags(13, 0),
    [-1, -0.6, -0.3, ...Array(10).fill(0)], { ymax: 1.2, ticks: [[0, "0"], [6, "6"], [12, "12 h"]] }),
    text: "Bars only in the first s + 1 hours, then nothing: the effect is over after s hours." },
  respFades: { kind: "info", name: "Fades slowly (r = 1)", draw: () => sketch(lags(13, 0), lags(13, 0).map(k => -0.9 * 0.7 ** k),
    { ymax: 1.2, ticks: [[0, "0"], [6, "6"], [12, "12 h"]] }),
    text: "Each bar a fixed share of the one before: the effect fades hour by hour." },
  respBounce: { kind: "info", name: "Down, then up", draw: () => sketch(lags(13, 0), [-1, 0.15, 0.55, ...Array(10).fill(0)],
    { ymax: 1.2, ticks: [[0, "0"], [6, "6"], [12, "12 h"]] }),
    text: "Down in the hour of the wind error, up later: the total over all hours, H(1), is small." },
  respNone: { kind: "info", name: "No effect", draw: () => sketch(lags(13, 0), wiggle(13, 51, 0.08), { ymax: 1.2,
    ticks: [[0, "0"], [6, "6"], [12, "12 h"]] }),
    text: "All bars near 0, inside their error lines: the wind error does not move the spread." },
  bicClear: { kind: "good", name: "A clear winner", draw: () => sketch(lags(8), [0, 35, 60, 80, 30, 55, 75, 95],
    { ticks: [[1, "chosen: 0"]], colorOf: (k, v) => (v === 0 ? token("--accent") : token("--text-secondary")) }),
    text: "One shape at 0, the others more than 10 above: the data choose clearly." },
  bicClose: { kind: "info", name: "A close call", draw: () => sketch(lags(8), [0, 2.5, 7, 12, 3, 1.5, 9, 15],
    { ticks: [[1, "chosen: 0"]], colorOf: (k, v) => (v === 0 ? token("--accent") : token("--text-secondary")) }),
    text: "Several shapes within a few points of 0: the data barely tell them apart. The simpler one is usually kept." },
  ccfClean: { kind: "good", name: "No link", draw: ccfSketch(white49),
    text: "All bars inside the band, before and after 0: the errors are unrelated to the wind error. This is what the "
      + "check wants." },
  ccfAfter: { kind: "bad", name: "Errors follow the wind error", draw: ccfSketch(lags(49, -24).map((k, i) => white49[i]
    + (k === 3 ? -0.045 : 0)), false),
    text: "Bars right of 0 outside the band: the wind error still explains part of the errors after it. The response "
      + "misses an hour." },
};
const REF_CHARTS = {
  acf: ["Reference: autocorrelation", ["acfWhite", "acfMemory", "acfDaily", "acfWeekly"]],
  series: ["Reference: a series hour by hour", ["seriesWhite", "seriesMemory"]],
  ccf: ["Reference: cross-correlation", ["ccfNone", "ccfSame", "ccfFades", "ccfBounce", "ccfFirst"]],
  bic: ["Reference: BIC of the candidate shapes", ["bicClear", "bicClose"]],
  checks: ["Reference: the checks of the prediction errors", ["acfWhite", "acfMemory", "acfDaily", "ccfClean", "ccfAfter", "ccfFirst"]],
  response: ["Reference: the response", ["respStops", "respFades", "respBounce", "respNone"]],
};
const REF_KIND = { good: ["good", "what we want"], bad: ["critical", "a problem"], info: ["neutral", "a pattern"] };

function setupTfReferences() {
  const dialog = $("#newmodel-ref");
  if (!dialog || dialog.dataset.ready) return;
  dialog.dataset.ready = "1";
  for (const button of document.querySelectorAll("#newmodel .ref-button")) {
    button.addEventListener("click", () => {
      const [title, items] = REF_CHARTS[button.dataset.ref];
      $("#newmodel-ref-title").textContent = title;
      $("#newmodel-ref-grid").replaceChildren(...items.map(id => {
        const item = REF_ITEMS[id], [cls, tag] = REF_KIND[item.kind];
        return el("div", { class: "ref-card" },
          el("div", { class: "ref-card-head" }, el("span", { class: `decision ${cls}`, text: tag }), el("b", { text: item.name })),
          item.draw(), el("p", { text: item.text }));
      }));
      dialog.showModal();
    });
  }
  dialog.querySelector(".ref-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });  // a click outside the box
}

// the hour and month means of the step shown (none in step 0), all zones and series: the share they explain, and
// their range
function renderTfMeansTable() {
  const all = [...tfMine("means"), ...tfMine("spread_means")];
  const rows = SITE.zones.flatMap(z => [LOOP_WIND, ...LOOP_SPREADS].map(s => {
    const mine = all.filter(r => r.zone === z && r.series === s);
    if (!mine.length) return null;
    const unit = s === LOOP_WIND ? "MW" : "EUR/MWh", d = s === LOOP_WIND ? 0 : 1;
    const range = calendar => {
      const values = mine.filter(r => r.calendar === calendar).map(r => r.mean);
      return `${num(Math.min(...values), d)} to ${num(Math.max(...values), d)} ${unit}`;
    };
    return [z, label(s), pctText(mine[0].explained), range("fe_hour"), range("fe_month_of_sample")];
  }).filter(Boolean));
  $("#newmodel-means-table").replaceChildren(tfTable(["Zone", "Series", "Explained by the means",
    "Hour means, lowest to highest", "Month means, lowest to highest"], rows, 2));
}

// stage 1, all zones: the filter chosen by BIC against the best plain AR, and the Ljung–Box test of alpha_t; in a step
// whose candidates reach 3 to 6 days back (step 2 on), also the best of those
function renderTfFilterTable() {
  const best = rows => rows.reduce((a, r) => (r.bic < a.bic ? r : a));
  const vs = (r, chosen) => (r === chosen ? "chosen" : `+${(r.bic - chosen.bic).toFixed(1)}`);
  const far = tfMine("filter_candidates").some(r => r.days >= 3);
  $("#newmodel-filter-table").replaceChildren(tfTable(["Zone", "Filter chosen by BIC", "Parameters", "Best plain AR",
    "Its parameters", "Its BIC, minus the chosen",
    ...(far ? ["Best reaching 3 to 6 days back", "Its parameters", "Its BIC, minus the chosen"] : []),
    "Ljung–Box p, m = 24", "m = 48", "m = 168"],
  SITE.zones.map(z => {
    const cands = tfOf("filter_candidates", z), chosen = cands.find(r => r.chosen);
    const plain = best(cands.filter(r => !r.days && !r.week)), reach = far ? best(cands.filter(r => r.days >= 3)) : null;
    const lb = m => tfOf("whiteness", z).find(r => r.m === m)?.p_value;
    return [z, arName(chosen), String(chosen.n_params), arName(plain), String(plain.n_params), vs(plain, chosen),
      ...(far ? [arName(reach), String(reach.n_params), vs(reach, chosen)] : []),
      fmtP(lb(24)), fmtP(lb(48)), fmtP(lb(168))];
  }), 2));
}

// stage 2, all zones and spreads: the shape read, h_0 .. h_2, the test at the negative lags, and the bracket of
// Theorem 9.6 before and after the filter
function renderTfShapeTable() {
  // step 10 on, where a model has the lead: the test before the wind error also without k = -1 (beyond the lead)
  const lead = tfPairs().some(([z, s]) => tfHasLead(z, s));
  const lead2 = tfPairs().some(([z, s]) => tfLeads(z, s) === 2);   // step 11 on: beyond a lead of two hours
  $("#newmodel-shape-table").replaceChildren(tfTable(["Zone", "Spread", "Significant lags, k = 0..24", "b", "s",
    `h₀, ${PER_100}`, "h₁", "h₂", "Band of hₖ (±)", "Before the wind error: Q (24 df)", "p",
    ...(lead ? ["Beyond the lead, k = −24 to −2: Q (23 df)", "p"] : []),
    ...(lead2 ? ["Beyond two hours, k = −24 to −3: Q (22 df)", "p"] : []), "Bracket, before the filter", "after"],
  tfPairs().map(([z, s]) => {
    const sh = tfOf("shape", z, s)[0], h = k => tfOf("impulse", z, s).find(r => r.k === k);
    return [z, shortName(s), sh.significant || "none", sh.b == null ? "–" : String(sh.b), sh.s == null ? "–" : String(sh.s),
      num(h(0)?.h), num(h(1)?.h), num(h(2)?.h), num(h(0)?.h_band), num(sh.q_negative, 1), fmtP(sh.p_negative),
      ...(lead ? [num(sh.q_negative_beyond, 1), fmtP(sh.p_negative_beyond)] : []),
      ...(lead2 ? [num(sh.q_negative_beyond_2, 1), fmtP(sh.p_negative_beyond_2)] : []),
      num(sh.bracket_before), num(sh.bracket_after, 3)];
  }), 2));
}

// stage 3, all zones and spreads: the first fit and the noise model chosen by BIC; in a step whose candidates may take
// the hour before a whole day (step 3 on), also the best candidate without it and the best with it
function renderTfNoiseTable() {
  const best = rows => rows.reduce((a, r) => (r.bic < a.bic ? r : a));
  const vs = (r, chosen) => (r === chosen ? "chosen" : `+${(r.bic - chosen.bic).toFixed(1)}`);
  const before = tfMine("noise_candidates").some(r => r.before);
  $("#newmodel-noise-table").replaceChildren(tfTable(["Zone", "Spread", `First fit w, ${PER_100}`,
    "Noise model chosen by BIC", "Parameters", "Best plain AR", "Its BIC, minus the chosen",
    ...(before ? ["Best without 23 h", "Its BIC, minus the chosen", "Best with 23 h", "Its BIC, minus the chosen"] : [])],
  tfPairs().map(([z, s]) => {
    const w = tfOf("preliminary", z, s).filter(r => r.parameter.startsWith("w_"));
    const cands = tfOf("noise_candidates", z, s), chosen = cands.find(r => r.chosen);
    const plain = best(cands.filter(r => !r.days && !r.week));
    const pair = before ? [best(cands.filter(r => !r.before)), best(cands.filter(r => r.before))] : [];
    return [z, shortName(s), w.length ? w.map(r => `w${subText(r.parameter.slice(2))} = ${num(100 * r.estimate, 1)}`).join(", ") : "none",
      arName(chosen), String(chosen.n_params), arName(plain), vs(plain, chosen),
      ...pair.flatMap(r => [arName(r), vs(r, chosen)])];
  }), 2));
}

// stage 4, all zones and spreads: BIC of the candidate shapes minus the lowest (8, and from step 4 on 16, with ω₂₄);
// 0, in bold, is the chosen one
function renderTfCandidates() {
  const first = tfOf("candidates", SITE.zones[0], LOOP_SPREADS[0]);
  const rows = first.map(c => [shapeName(c), ...tfPairs().map(([z, s]) => {
    const group = tfOf("candidates", z, s), best = Math.min(...group.map(r => r.bic));
    const x = group.find(r => r.r === c.r && r.s === c.s && Boolean(r.day) === Boolean(c.day)
      && (r.lead ?? 0) === (c.lead ?? 0));
    if (!x) return "–";
    const d = (x.bic - best).toFixed(1);
    return x.chosen ? el("b", { text: d }) : d;
  })]);
  $("#newmodel-candidates").replaceChildren(tfTable(["Shape (b from stage 2)",
    ...tfPairs().map(([z, s]) => `${z} · ${shortName(s)}`)], rows, 1));
}

// stage 4, all zones and spreads: the estimates of the chosen model, with their standard errors; omega per 100 MW
function renderTfEstimates() {
  const name = p => {
    if (p === "c") return "c: the constant, EUR/MWh";
    if (p === "lead_1") return `ω₋₁: one hour before, ${PER_100}`;   // the lead, step 10 on
    if (p === "lead_2") return `ω₋₂: two hours before, ${PER_100}`;  // step 11 on
    const [kind, k] = p.split("_");
    if (kind === "omega") return `ω${subText(k)}: ${k === "0" ? "the same hour" : `${k} hour${k === "1" ? "" : "s"} later`}, ${PER_100}`;
    if (kind === "delta") return `δ${subText(k)}: the fading`;
    return `φ${subText(k)}: noise, ${k} hour${k === "1" ? "" : "s"} back`;
  };
  // from step 5 on: the bracket of each response coefficient, and its standard error with the memory left in eps_t
  const memory = tfMine("estimates").some(r => r.bracket != null);
  // step 13 on: the bootstrap standard error of each response coefficient (already per 100 MW for ω)
  const boot = tfMine("boot_coefficients").length > 0;
  const rows = tfPairs().flatMap(([z, s]) => tfOf("estimates", z, s).map(r => {
    const scale = r.parameter.startsWith("omega") || r.parameter.startsWith("lead_") ? 100 : 1, d = scale === 100 ? 2 : 3;
    const b = tfOf("boot_coefficients", z, s).find(x => x.parameter === r.parameter);
    return [z, shortName(s), name(r.parameter), num(scale * r.estimate, d), num(scale * r.se, d),
      ...(memory ? [r.bracket == null ? "–" : num(r.bracket, 3), r.se_memory == null ? "–" : num(scale * r.se_memory, d)] : []),
      ...(boot ? [b ? num(b.se_bootstrap, d) : "–", b ? num(b.ratio, 2) : "–"] : [])];
  }));
  $("#newmodel-estimates").replaceChildren(tfTable(["Zone", "Spread", "Parameter", "Estimate", "Standard error",
    ...(memory ? ["Bracket", "Standard error with the memory left"] : []),
    ...(boot ? ["Bootstrap standard error", "Times the one with the memory left"] : [])], rows, 3));
}

// stage 5, all zones and spreads: the tests, passes (p >= 0.05) or fails, with the largest correlation
function renderTfChecksTable() {
  const cell = (z, s, test, m) => {
    const r = tfOf("checks", z, s).find(x => x.test === test && (m == null || x.m === m));
    return r ? el("span", { class: "check-cell" }, tfPill(passes(r.p_value)), ` ${fmtP(r.p_value)}`) : "–";
  };
  const largest = (z, s, test) => {
    const r = tfOf("checks", z, s).find(x => x.test === test);
    return r ? `${num(r.largest_r, 3)} at ${num(r.largest_k, 0)}` : "–";
  };
  $("#newmodel-checks-table").replaceChildren(tfTable(["Zone", "Spread", "White, m = 24", "m = 48", "m = 168",
    "Largest (lag)", "Input after, k = 0..24", "Input before, k = −24..−1", "Largest (lag)"],
  tfPairs().map(([z, s]) => [z, shortName(s), cell(z, s, "whiteness", 24), cell(z, s, "whiteness", 48),
    cell(z, s, "whiteness", 168), largest(z, s, "whiteness"), cell(z, s, "input, k = 0..24"),
    cell(z, s, "input, k = -24..-1"), largest(z, s, "input, k = -24..-1")]), 2));
}

/* step 6 on, the open loop: where the link one hour before the wind error sits (tf_step_5/link.csv), and whether the
   response depends on the links left out (tf_step_4/sensitivity.csv) */
const LINK_GROUPS = [
  ["all hours", "All hours"],
  ["day-ahead price at or below 0", "Day-ahead price ≤ 0 (the hour or the hour before)"],
  ["day-ahead price above 0", "Day-ahead price above 0"],
  ["imbalance price at or below 0", "Imbalance price ≤ 0 (the hour or the hour before)"],
  ["imbalance price above 0", "Imbalance price above 0"],
  ["before 1 October 2025", "Before 1 October 2025 (hourly day-ahead)"],
  ["from 1 October 2025", "From 1 October 2025 (15-minute day-ahead)"],
];

// the link r = corr(alpha_t, eps_(t-1)) of the example, one row per group of hours, with the band of that group
function renderTfLinkChart() {
  const [z, s] = tfPair(), rows = tfOf("link", z, s);
  if (!rows.length) return;
  const at = g => rows.find(r => r.group === g);
  const groups = LINK_GROUPS.filter(([g]) => at(g)).reverse();   // the first group at the top
  const y = groups.map(([, label]) => label), band = groups.map(([g]) => at(g).band), r = groups.map(([g]) => at(g).r);
  legend($("#newmodel-link-legend"), [["Inside the band", token("--text-muted"), "dot"],
    ["Outside the band", token("--critical"), "dot"], ["±2/√n of the group", token("--grid"), "bar"]]);
  Plotly.react($("#newmodel-link-chart"), [
    { type: "bar", orientation: "h", y, x: band.map(b => 2 * b), base: band.map(b => -b), width: 0.5,
      marker: { color: token("--grid") }, hoverinfo: "skip" },
    { type: "scatter", mode: "markers", y, x: r, marker: { size: 11, color: r.map((v, i) => (Math.abs(v) > band[i]
      ? token("--critical") : token("--text-muted"))), line: { color: token("--surface-1"), width: 2 } },
    customdata: groups.map(([g]) => [at(g).hours, at(g).band]),
    hovertemplate: "r = %{x:.3f} · %{customdata[0]:,} hours · band ±%{customdata[1]:.3f}<extra></extra>" }],
  tfLayout({ showlegend: false, margin: { l: 300, r: 16, t: 10, b: 44 }, barmode: "overlay",
    xaxis: { ...axisStyle("r: the spread in hour t−1 and the new part of the wind error in hour t"), zeroline: true,
      range: [-0.13, 0.13] },
    yaxis: { ...axisStyle(""), automargin: true } }), tfConfig);
}

// all zones and spreads: the link in every group of hours
function renderTfLinkTable() {
  const box = $("#newmodel-link-table");
  if (!box || !tfMine("link").length) return;
  box.replaceChildren(tfTable(["Group of hours", ...tfPairs().map(([z, s]) => `${z} · ${shortName(s)}`)],
    LINK_GROUPS.map(([g, label]) => [label, ...tfPairs().map(([z, s]) => {
      const x = tfOf("link", z, s).find(r => r.group === g);
      if (!x) return "–";
      const text = `${num(x.r, 3)} (${intText(x.hours)} h)`;
      return Math.abs(x.r) > x.band ? el("b", { text }) : text;
    })]), 1));
}

// all zones and spreads: the response coefficients of the chosen model, with the links added and without the
// low-price hours, each change in standard errors of the chosen model; then the links themselves
function renderTfSensitivityTable() {
  // the table sits in the block of the open loop (steps 7 to 10) and, from step 11 on, in stage 5 (.tf-sensitivity)
  const boxes = document.querySelectorAll(".tf-sensitivity");
  if (!boxes.length || !tfMine("sensitivity").length) return;
  const per100 = p => (p.startsWith("delta") ? 1 : 100), d = p => (p.startsWith("delta") ? 2 : 2);
  // a link: gamma_lead_n, the wind error n hours later (step 10 on any n, step 6 only n = 1); gamma_n, n hours before
  const linkName = p => { const later = p.match(/^gamma_lead_(\d+)$/), before = p.match(/^gamma_(\d+)$/);
    return later ? `γ₋${subText(later[1])}: the wind error ${later[1] === "1" ? "one hour" : `${later[1]} hours`} later`
      : before ? `γ${subText(before[1])}: ${before[1]} hours before` : p; };
  const moved = x => `${num(per100(x.parameter) * x.estimate, d(x.parameter))} (${x.change_in_se > 0 ? "+" : ""}`
    + `${num(x.change_in_se, 1)} se)`;
  // step 15 on (code 14): the links are those outside the bootstrap band, each change in the bootstrap standard error
  // (tf_bootstrap links.csv, the same columns); the hours without low prices keep the model's standard error
  const boot = tfMine("boot_links").length > 0;
  const rows = tfPairs().flatMap(([z, s]) => {
    const mine = tfOf("sensitivity", z, s);
    const links = boot ? tfOf("boot_links", z, s) : mine.filter(r => r.version === "links");
    const without = mine.filter(r => r.version === "no_low_prices");
    const response = links.filter(r => r.change_in_se != null).map(x => {
      const w = without.find(r => r.parameter === x.parameter);
      const big = v => (Math.abs(v.change_in_se) >= 1 ? el("b", { text: moved(v) }) : moved(v));
      return [z, shortName(s), paramShort(x.parameter),
        `${num(per100(x.parameter) * x.base_estimate, d(x.parameter))} ± ${num(per100(x.parameter) * x.base_se, d(x.parameter))}`,
        big(x), w ? big(w) : "–"];
    });
    const extra = links.filter(r => r.change_in_se == null).map(x => [z, shortName(s), linkName(x.parameter), "–",
      `${num(100 * x.estimate, 2)} ± ${num(100 * x.se, 2)}`, "–"]);
    return [...response, ...extra];
  });
  for (const box of boxes) box.replaceChildren(tfTable(["Zone", "Spread", "Coefficient",
    boot ? `Chosen model ± bootstrap se, ${PER_100}` : `Chosen model, ${PER_100}`,
    boot ? "With the links outside the bootstrap band added (change, bootstrap se)" : "With the links added (change)",
    boot ? "Without the low-price hours (change, the model's se)" : "Without the low-price hours (change)"], rows, 3));
}

/* step 7 on, the wind error split by Energinet's 1-hour-ahead forecast into the revision (what the newer forecast
   already saw) and the rest (what stays a surprise until the hour): tf_step_4/sensitivity.csv (versions split and
   split_links), tf_step_5/split_checks.csv, tf_step_1/whiteness_split.csv */
const SPLIT_PARTS = [["revision", "Revision: day-ahead − 1-hour forecast"], ["rest", "Rest: 1-hour forecast − actual"]];

// where the link one hour before the wind error sits: r(-1) of each part, all zones and spreads, with the band
function renderTfSplitChart() {
  const box = $("#newmodel-split-chart");
  if (!box || !tfMine("split_checks").length) return;
  const rows = tfPairs().flatMap(([z, s]) => SPLIT_PARTS.map(([part, label]) => {
    const x = tfOf("split_checks", z, s).find(r => r.part === part && r.test === "input, k = -24..-1");
    return x && { y: `${z} · ${shortName(s)} · ${part}`, r: x.r_minus_1, band: x.band, part, label };
  }).filter(Boolean)).reverse();
  const colorOf = p => (p === "revision" ? token("--series-4") : token("--series-1"));
  legend($("#newmodel-split-legend"), [[SPLIT_PARTS[0][1], token("--series-4"), "dot"],
    [SPLIT_PARTS[1][1], token("--series-1"), "dot"], ["±2/√N", token("--grid"), "bar"]]);
  Plotly.react(box, [
    { type: "bar", orientation: "h", y: rows.map(r => r.y), x: rows.map(r => 2 * r.band), base: rows.map(r => -r.band),
      width: 0.5, marker: { color: token("--grid") }, hoverinfo: "skip" },
    { type: "scatter", mode: "markers", y: rows.map(r => r.y), x: rows.map(r => r.r),
      marker: { size: 11, color: rows.map(r => colorOf(r.part)), line: { color: token("--surface-1"), width: 2 } },
      hovertemplate: "r(−1) = %{x:.3f}<extra>%{y}</extra>" }],
  tfLayout({ showlegend: false, margin: { l: 210, r: 16, t: 10, b: 44 }, barmode: "overlay",
    xaxis: { ...axisStyle("r: the spread in hour t−1 and the new part of each part in hour t"), zeroline: true,
      range: [-0.09, 0.09] },
    yaxis: { ...axisStyle(""), automargin: true } }), tfConfig);
}

// all zones and spreads: the response to each part, its tests before and after, and how far it moves with the links
function renderTfSplitTable() {
  const box = $("#newmodel-split-table");
  if (!box || !tfMine("split_checks").length) return;
  const coef = p => p.split(":")[1];
  const scale = p => (coef(p).startsWith("delta") ? 1 : 100);
  const rows = tfPairs().flatMap(([z, s]) => SPLIT_PARTS.map(([part]) => {
    const sens = tfOf("sensitivity", z, s), checks = tfOf("split_checks", z, s);
    const split = sens.filter(r => r.version === "split" && r.parameter.startsWith(`${part}:`));
    const links = sens.filter(r => r.version === "split_links" && r.parameter.startsWith(`${part}:`) && r.change_in_se != null);
    const share = tfOf("split_white", z).find(r => r.part === part)?.share;
    const test = name => checks.find(r => r.part === part && r.test === name);
    const pill = x => (x ? el("span", { class: "check-cell" }, tfPill(passes(x.p_value)), ` ${fmtP(x.p_value)}`) : "–");
    const most = links.length ? links.reduce((a, r) => (Math.abs(r.change_in_se) > Math.abs(a.change_in_se) ? r : a)) : null;
    const moved = most ? `${num(Math.abs(most.change_in_se), 1)} se (${paramShort(coef(most.parameter))})` : "–";
    return [z, shortName(s), part, pctText(share),
      split.map(r => `${paramShort(coef(r.parameter))} = ${num(scale(r.parameter) * r.estimate, 2)} ± ${num(scale(r.parameter) * r.se, 2)}`)
        .join(", "),
      pill(test("input, k = -24..-1")), num(test("input, k = -24..-1")?.r_minus_1, 3), pill(test("input, k = 0..24")),
      most && Math.abs(most.change_in_se) >= 1 ? el("b", { text: moved }) : moved];
  }));
  box.replaceChildren(tfTable(["Zone", "Spread", "Part", "Share of the variance of Xₜ", `Response, ${PER_100}`,
    "Before it: Q₋, k = −24..−1", "r(−1)", "After it: Q₊, k = 0..24", "Moves with the links by"], rows, 3));
}

/* step 8 on: the link of ID-BAL with the wind error at quarter-hour resolution, and the same quarters as hours
   (tf_step_5/quarter_ccf.csv and quarter_tests.csv; measures "errors", as stage 5, and "filtered", as stage 2) */

// the zone of the example: the cross-correlation of the model errors with the new part of the wind error, quarter by
// quarter from 4 hours before to 4 hours after; outside the band in red before the wind error
function renderTfQuarterChart() {
  const box = $("#newmodel-quarter-chart");
  if (!box || !tfMine("quarter_ccf").length) return;
  const [z] = tfPair();
  const rows = tfMine("quarter_ccf").filter(r => r.zone === z && r.resolution === "quarter" && r.measure === "errors"
    && r.period === QUARTER_MAIN);
  const band = rows[0].band;
  const color = r => (Math.abs(r.r) <= band ? token("--text-muted") : r.k < 0 ? token("--critical") : token("--accent"));
  legend($("#newmodel-quarter-legend"), [[`${z} · ID-BAL, quarter by quarter`, token("--text-muted"), "bar"],
    ["Outside the band, before the wind error", token("--critical"), "bar"], ["±2/√N", token("--grid"), "bar"]]);
  Plotly.react(box, [{ type: "bar", x: rows.map(r => r.minutes), y: rows.map(r => r.r), marker: { color: rows.map(color) },
    width: 11, hovertemplate: "%{x} min: %{y:.3f}<extra></extra>" }],
  tfLayout({ showlegend: false, shapes: [bandShape(band, -247, 247),
    { type: "rect", xref: "x", yref: "paper", x0: -247, x1: -7, y0: 0, y1: 1, fillcolor: token("--surface-2"), opacity: 0.5,
      line: { width: 0 }, layer: "below" }],
    xaxis: { ...axisStyle("Minutes after the wind error's quarter (below 0: the spread before it)"), dtick: 60,
      range: [-250, 250], zeroline: true },
    yaxis: { ...axisStyle("Cross-correlation"), zeroline: true } }), tfConfig);
}

// both zones and the three periods: the test before the wind error at the two resolutions, measured on the model
// errors (as stage 5), with the filtered spread (as stage 2) as the weaker check
const QUARTER_MAIN = "May 2025 - March 2026";   // the period in which the wind data are quarter-hourly
function renderTfQuarterTable() {
  const box = $("#newmodel-quarter-table");
  if (!box || !tfMine("quarter_tests").length) return;
  const name = { quarter: "Quarter-hours", hour: "The same quarters as hours" };
  const periods = [...new Set(tfMine("quarter_tests").map(r => r.period))];
  const pill = t => el("span", { class: "check-cell" }, tfPill(passes(t.p_value)), ` ${fmtP(t.p_value)}`);
  const rows = SITE.zones.flatMap(z => periods.flatMap(period => ["hour", "quarter"].map(res => {
    const find = m => tfMine("quarter_tests").find(r => r.zone === z && r.period === period && r.resolution === res
      && r.measure === m && r.test === "before");
    const e = find("errors"), f = find("filtered"), step = res === "quarter" ? 15 : 60;
    return [z, period, name[res], pill(e), `${e.outside} of ${e.lags}`, `${num(e.r_minus_1, 3)} (${step} min)`,
      `${num(e.largest_r, 3)} at ${e.largest_k * step} min`, pill(f)];
  })));
  box.replaceChildren(tfTable(["Zone", "Period", "Resolution", "Model errors: test before", "Outside the band",
    "r one step before", "Largest before", "Filtered spread: test before"], rows, 3));
}

// which series vary within the hour, month by month (DK1; DK2 is the same): the share of hours whose quarters differ
function renderTfQuarterResolution() {
  const box = $("#newmodel-quarter-resolution");
  if (!box || !tfMine("quarter_resolution").length) return;
  const mine = tfMine("quarter_resolution").filter(r => r.zone === SITE.zones[0]);
  const series = [...new Set(mine.map(r => r.series))], months = [...new Set(mine.map(r => r.month))];
  const monthName = m => `${MONTHS[Number(m.slice(5, 7)) - 1]} ${m.slice(0, 4)}`;
  const rows = series.map(s => [s, ...months.map(m => pctText(mine.find(r => r.series === s && r.month === m)?.share))]);
  rows.push(["Intraday price", ...months.map(() => "hourly")]);   // only hourly statistics were downloaded
  box.replaceChildren(tfTable(["Series", ...months.map(monthName)], rows, 1));
}

/* step 9 on: the segments of the analysis year (tf_step_4/segments.csv and segment_tests.csv; Choosing the model,
   section 4, option 3) */
const SEGMENT_INFO = [  // [segment, dates, the rule it starts with, the season]
  ["A", "19 March – 1 June 2025", "aFRR in the imbalance price; 15-minute intraday market", "spring"],
  ["B", "2 June – 30 September 2025", "+ mFRR deadband of ±25 MW", "summer"],
  ["C", "1 October 2025 – 18 March 2026", "+ 15-minute day-ahead market", "autumn and winter"],
];

// the segments: dates, rules, season, the hours in the fit and the standard deviation of the errors of each spread
function renderTfSegmentTable() {
  const box = $("#newmodel-segment-table");
  if (!box || !tfMine("segments").length) return;
  const sigma = (z, s, g) => tfMine("segments").find(r => r.zone === z && r.spread === s && r.segment === g
    && r.version === "chosen")?.sigma;
  const hours = g => tfMine("segments").find(r => r.zone === SITE.zones[0] && r.segment === g)?.hours;
  box.replaceChildren(tfTable(["Segment", "Dates", "Starts with", "Season", "Hours in the fit",
    ...tfPairs().map(([z, s]) => `σ of the errors, ${z} · ${shortName(s)}`)],
  SEGMENT_INFO.map(([g, dates, rule, season]) => [el("b", { text: g }), dates, rule, season, intText(hours(g)),
    ...tfPairs().map(([z, s]) => num(sigma(z, s, g), 1))]), 4));
}

// the F-tests: is the response the same in the segments compared, as chosen and with the link allowed for
function renderTfSegmentTests() {
  const box = $("#newmodel-segment-tests");
  if (!box || !tfMine("segment_tests").length) return;
  const cell = (z, s, v, c) => {
    const t = tfMine("segment_tests").find(r => r.zone === z && r.spread === s && r.version === v && r.comparison === c);
    return t ? el("span", { class: "check-cell" }, tfPill(passes(t.p_value)), ` ${fmtP(t.p_value)}`) : "–";
  };
  const rows = tfPairs().flatMap(([z, s]) => ["chosen", "with the link"].map(v => [z, shortName(s),
    v === "chosen" ? "as chosen" : "with the link one hour before",
    cell(z, s, v, "A = B = C"), cell(z, s, v, "A = B"), cell(z, s, v, "B = C")]));
  box.replaceChildren(tfTable(["Zone", "Spread", "Model", "A = B = C", "A = B", "B = C"], rows, 3));
}

// the example: the same-hour effect omega_0 in each segment, with ±1.96 standard errors, and the pooled one
function renderTfSegmentChart() {
  const box = $("#newmodel-segment-chart");
  if (!box || !tfMine("segments").length) return;
  const [z, s] = tfPair();
  const rows = v => tfMine("segments").filter(r => r.zone === z && r.spread === s && r.version === v
    && r.parameter === "omega_0");
  const col = varColor(s), segs = ["A", "B", "C"];
  const trace = (v, symbol, shift, name) => {
    const rs = segs.map(g => rows(v).find(r => r.segment === g));
    return { type: "scatter", mode: "markers", name, x: segs.map((g, i) => i + shift), y: rs.map(r => 100 * r.estimate),
      error_y: { type: "data", array: rs.map(r => 196 * r.se), color: col, thickness: 1.5, width: 5 },
      // an open marker draws its outline in marker.color; a filled one gets a thin ring of the background
      marker: { size: 11, symbol, color: col, line: symbol === "circle" ? { color: token("--surface-1"), width: 2 } : { width: 2 } },
      hovertemplate: `segment %{text}: %{y:.2f} ${PER_100}<extra>${name}</extra>`, text: segs };
  };
  const pooled = rows("chosen").find(r => r.segment === "pooled");
  legend($("#newmodel-segment-legend"), [[`${z} · ${shortName(s)}, as chosen`, col, "dot"],
    ["With the link one hour before", token("--text-muted"), "dot"], ["Pooled, as chosen", col, "dashed"]]);
  Plotly.react(box, [trace("chosen", "circle", -0.08, "as chosen"), trace("with the link", "circle-open", 0.08, "with the link")],
    tfLayout({ showlegend: false, shapes: pooled ? [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 100 * pooled.estimate,
      y1: 100 * pooled.estimate, line: { color: col, width: 1.5, dash: "dash" } }] : [],
    xaxis: { ...axisStyle(""), tickvals: [0, 1, 2], ticktext: SEGMENT_INFO.map(([g, dates]) => `<b>${g}</b><br>${dates}`),
      range: [-0.5, 2.5], zeroline: false },
    yaxis: { ...axisStyle(`Same-hour effect ω₀, ${PER_100}`), zeroline: true },
    margin: { l: 70, r: 16, t: 10, b: 64 } }), tfConfig);
}

// all zones and spreads: every response coefficient in each segment and pooled, as chosen and with the link
function renderTfSegmentEstimates() {
  const box = $("#newmodel-segment-estimates");
  if (!box || !tfMine("segments").length) return;
  const scale = p => (p.startsWith("delta") ? 1 : 100);
  const rows = tfPairs().flatMap(([z, s]) => ["chosen", "with the link"].flatMap(v => {
    const mine = tfMine("segments").filter(r => r.zone === z && r.spread === s && r.version === v);
    return [...new Set(mine.map(r => r.parameter))].map(p => [z, shortName(s), v, paramShort(p.replace("gamma_lead_1", "gamma_-1")),
      ...["A", "B", "C", "pooled"].map(g => {
        const r = mine.find(x => x.segment === g && x.parameter === p);
        return r ? `${num(scale(p) * r.estimate, 2)} ± ${num(scale(p) * r.se, 2)}` : "–";
      })]);
  }));
  box.replaceChildren(tfTable(["Zone", "Spread", "Model", "Coefficient", "A", "B", "C", "Pooled"], rows, 4));
}

// step 13 on, all zones and spreads: the segment F-tests of step 10 again, on the model of step 12, with their p-value
// from the block wild bootstrap next to the one of the F table (tf_bootstrap/segment_tests.csv)
// stage 5, step 15 on (code 14): the cross-correlation tests of stages 2 and 5 with the p-value of the chi-square table
// and of the bootstrap (tf_bootstrap.py, question 4), for every zone and spread
function renderTfBootCross() {
  const box = $("#newmodel-boot-cross");
  if (!box || !tfMine("boot_cross").length) return;
  const order = ["stage 2, before", "stage 5, before", "stage 5, after"];
  const lagText = t => t.replaceAll("-", "−").replace("..", " to ");
  box.replaceChildren(tfTable(["Zone", "Spread", "Test", "Lags k", "Q (df)", "p, chi-square table", "p, bootstrap", "Draws"],
    tfPairs().flatMap(([z, s]) => order.map(t => tfOf("boot_cross", z, s).find(r => r.test === t)).filter(Boolean)
      .map(r => [z, shortName(s), r.test.replace("stage", "Stage"), lagText(r.lags), `${num(r.Q, 1)} (${r.df})`, fmtP(r.p_table),
        r.p_bootstrap < 0.05 ? el("b", { text: fmtP(r.p_bootstrap) }) : fmtP(r.p_bootstrap), intText(r.draws)])), 4));
}

function renderTfBootSegments() {
  const box = $("#newmodel-boot-segments");
  if (!box) return;
  if (!tfMine("boot_segments").length) { missing(box, "tf_bootstrap"); return; }   // the bootstrap has not run yet
  const order = ["A = B = C", "A = B", "B = C"];
  box.replaceChildren(tfTable(["Zone", "Spread", "Comparison", "F (q, N − n)", "p, F table", "p, bootstrap", "Draws"],
    tfPairs().flatMap(([z, s]) => order.map(c => tfOf("boot_segments", z, s).find(r => r.comparison === c)).filter(Boolean)
      .map(r => [z, shortName(s), r.comparison, `${num(r.F, 2)} (${r.df1}, ${intText(r.df2)})`, fmtP(r.p_table),
        r.p_bootstrap < 0.05 ? el("b", { text: fmtP(r.p_bootstrap) }) : fmtP(r.p_bootstrap), intText(r.draws)])), 3));
}

// step 14 on (code step 13), all zones and spreads: least squares, the Huber estimate (the effect in a typical hour)
// and the capped spreads (a sensitivity analysis, not a step); each change in standard errors of the chosen model
// (tf_step_4/typical.csv)
function renderTfTypical() {
  const box = $("#newmodel-typical");
  if (!box || !tfMine("typical").length) return;
  const label = p => (p === "total" ? "H(1), the total" : paramShort(p));
  const cell = (r, withChange) => (r ? `${num(r.estimate, r.parameter.startsWith("delta") ? 3 : 2)} ± `
    + `${num(r.se, r.parameter.startsWith("delta") ? 3 : 2)}${withChange ? ` (${r.change_in_se > 0 ? "+" : ""}${num(r.change_in_se, 1)} se)` : ""}`
    : "–");
  const rows = tfPairs().flatMap(([z, s]) => {
    const mine = tfOf("typical", z, s), of = v => mine.filter(r => r.version === v);
    const huber = of("huber"), capped = of("capped");
    return of("least squares").map(ls => [z, shortName(s), label(ls.parameter), cell(ls, false),
      cell(huber.find(r => r.parameter === ls.parameter), true), cell(capped.find(r => r.parameter === ls.parameter), true)]);
  });
  box.replaceChildren(tfTable(["Zone", "Spread", "Coefficient", `Least squares, ${PER_100}`,
    "Huber: a typical hour (change)", "Capped at the 1st and 99th percentiles: sensitivity analysis (change)"], rows, 3));
}

// Cohen's f² of the wind error, (S0 − S1) / S1 = σ²₀ / σ²₁ − 1, and the proposed threshold for a relevant effect
// (Choosing the model, section 10; a check for the supervisor, flags.py "A threshold for relevance")
const RELEVANT_F2 = 0.02;
const fSquared = e => e.sigma2_without / e.sigma2_with - 1;

// stage 6, all zones and spreads: the effect
function renderTfEffects() {
  const variance = x => (x >= 1000 ? intText(x) : x.toFixed(1));
  // step 10 on: h₋₁ (and from step 11 on h₋₂), the hours before, where the model has them
  const leads = Math.max(0, ...tfPairs().map(([z, s]) => tfLeads(z, s)));
  const before = [2, 1].filter(k => k <= leads);
  // step 13 on: the band of H(1) and the p-value of the F-test from the block wild bootstrap
  const boot = tfMine("boot_ftest").length > 0;
  // step 16 on (code 15): the fall and f² on hours not used for estimation (stage 6, section 7, pooled over the folds)
  const held = tfMine("crossval").length > 0;
  const f2Cell = v => (v >= RELEVANT_F2 ? el("b", { text: num(v, 4) }) : num(v, 4));
  const pct2 = x => `${num(100 * x, 2)} %`;   // the falls of DA-ID are below 0.1 %
  $("#newmodel-effects").replaceChildren(tfTable(["Zone", "Spread", "b, r, s", ...before.map(k => `h₋${subText(k)} per 100 MW`),
    "h₀ per 100 MW", "H(1) per 100 MW", ...(boot ? ["H(1), 95 % bootstrap band"] : []),
    "F (q, N − n)", boot ? "p, F table" : "p", ...(boot ? ["p, bootstrap"] : []),
    "σ², without → with", "Fall", "f², relevant from 0.02 (proposed)",
    ...(held ? ["Fall on hours not used for estimation", "f² on them"] : []), "Usual new error, MW", "Its effect, EUR/MWh"],
  tfPairs().map(([z, s]) => {
    const e = tfOf("effects", z, s)[0], h0 = tfOf("response", z, s).find(r => r.k === 0)?.h;
    const hBefore = k => tfOf("response", z, s).find(r => r.k === -k)?.h;
    const total = tfOf("boot_response", z, s).find(r => r.k === "total"), f = tfOf("boot_ftest", z, s)[0];
    const out = tfOf("crossval", z, s).find(r => r.fold === "all");
    return [z, shortName(s), `${e.b}, ${e.r}, ${e.s}`, ...before.map(k => (hBefore(k) == null ? "–" : num(hBefore(k)))), num(h0),
      `${num(e.total)} ± ${num(e.total_se)}`, ...(boot ? [total ? `${num(total.low)} to ${num(total.high)}` : "–"] : []),
      `${num(e.F, 1)} (${e.df1}, ${intText(e.df2)})`, fmtP(e.p_value), ...(boot ? [f ? fmtP(f.p_bootstrap) : "–"] : []),
      `${variance(e.sigma2_without)} → ${variance(e.sigma2_with)}`, pct2(e.fall), f2Cell(fSquared(e)),
      ...(held ? (out ? [pct2(out.fall), f2Cell(out.f2)] : ["–", "–"]) : []), intText(e.alpha_sd),
      num(h0 * e.alpha_sd / 100, 1)];
  }), 2));
}

// stage 6, step 16 on (code 15): the check on hours not used for estimation, group by group (stage 6, section 7):
// both models estimated without the days of the group, their errors read on those days
function renderTfCrossval() {
  const box = $("#newmodel-crossval");
  if (!box || !tfMine("crossval").length) return;
  const folds = [...new Set(tfMine("crossval").map(r => r.fold))].filter(f => f !== "all");
  const pct2 = x => (x == null ? "–" : `${num(100 * x, 2)} %`);
  const rows = tfPairs().map(([z, s]) => {
    const mine = tfOf("crossval", z, s), all = mine.find(r => r.fold === "all");
    const totals = mine.filter(r => r.fold !== "all").map(r => r.total);
    return [z, shortName(s), ...folds.map(f => pct2(mine.find(r => r.fold === f)?.fall)), el("b", { text: pct2(all.fall) }),
      pct2(all.fall_all_hours), `${num(Math.min(...totals))} to ${num(Math.max(...totals))}`];
  });
  box.replaceChildren(tfTable(["Zone", "Spread", ...folds.map(f => `Days ${f.replace("-", "–")} left out`),
    "All hours, each left out once", "The same hours, estimated on all hours", "H(1) of the four fits, per 100 MW"], rows, 2));
}

/* ---------- Part 4, the multiple-input model: Choosing the inputs (#inputs) and Step by step (#multi), from
   mtf_step_1..6 and mtf_bootstrap (SITE.mtf). The steps go on from the new model (code step k = page step k + 1); the
   checks are those of the new model, made for every input, with the same rules (checkOk, EXCUSE_KIND) ---------- */
const MTF = SITE.mtf || {};
// the colour of each input: the wind and demand errors as everywhere on the page, the solar error slot 5 of the palette
const INPUT_TOKEN = { wind: "--series-1", demand: "--series-4", solar: "--series-5" };
const inputColor = name => token(INPUT_TOKEN[name] || "--text-secondary");
const mtfState = { pair: null, step: null, zone: null, inputPair: null };
const mtfSteps = () => [...new Set((MTF.effects || []).map(r => r.step))].sort((a, b) => a - b);
// the rows of the step shown, of one model: "all", the model with every input, or (step 19, MTF_ALONE) "<input> alone";
// tables without a model column (stages 1 and 2: per input, the same for every model) count as "all"
const mtfRows = (key, model = "all") => (MTF[key] || []).filter(r => r.step === mtfState.step
  && (r.model ?? "all") === model);
const mtfMine = key => mtfRows(key);
const mtfOf = (key, z, s = null, model = "all") => mtfRows(key, model).filter(r => r.zone === z
  && (s == null || r.spread === s));
const mtfInputs = (model = "all") => [...new Set(mtfRows("model", model).map(r => r.input))];   // in the model's order
const MTF_ALONE = [18];       // the steps (code numbering) that also estimate each input alone: step 19 on the page
const MTF_SEGMENTS = [19];    // the steps with the segment comparison (mtf_segments.py): step 20 on the page
const MTF_ANALYSES = [18, 19];   // the steps that add an analysis (a branch in the tree); the others change the model
const mtfPair = () => mtfState.pair.split("|");
// a parameter of the model in short, with its input: "demand:lead_1" -> "ω₋₁ demand"; links: "wind:gamma_lead_8" -> γ₋₈
const mtfParam = p => {
  const [input, rest] = p.includes(":") ? p.split(":") : ["", p];
  const link = rest.match(/^gamma_(lead_)?(\d+)$/);
  const name = link ? `γ${link[1] ? "₋" : ""}${subText(link[2])}` : paramShort(rest);
  return input ? `${name} ${input}` : name;
};
// the state of a check among the checks of its zone and spread, as checkState of the new model; an excuse id carries
// its input ("band:demand"), its kind is the part before the colon
const mtfCheckState = (c, all) => (checkOk(c) ? "pass"
  : c.excuse && all.some(x => x.id === c.excuse && checkOk(x)) ? EXCUSE_KIND[c.excuse.split(":")[0]] : "fail");
const mtfReadable = checks => checks.every(c => mtfCheckState(c, checks) !== "fail");
// what a check means, as for the new model, with the input named where the check is about one input
const mtfCheckText = c => CHECK_TEXT[c.id.split(":")[0]].map(t => (typeof t === "string" && c.input
  ? t.replace(/([Tt])he wind error/g, `$1he ${c.input} error`) : t));

// the checks of one zone and spread in the step shown: every check of the new model, for every input (of the model
// with every input, or of one input alone, step 19)
function mtfChecks(z, s, model = "all") {
  const BRACKET_OK = 1.05;
  const inputs = mtfInputs(model), cross = mtfOf("boot_cross", z, s, model), tests = mtfOf("checks", z, s, model);
  const yardstick = cross.length ? ", p from the bootstrap" : "";
  const crossP = (input, test, p) => cross.find(r => r.input === input && r.test === test)?.p_bootstrap ?? p;
  const lowest = rows => (rows.length ? Math.min(...rows.map(r => r.p_value)) : null);
  const shapes = Object.fromEntries(mtfOf("model", z, s, model).map(r => [r.input, r]));
  const out = [];
  for (const j of inputs) {   // stages 1 and 2
    const shape = mtfOf("shape", z, s).find(r => r.input === j), lead = shapes[j]?.lead ?? 0;
    out.push({ stage: 1, id: `filter:${j}`, input: j, name: `The filter leaves white noise (${j})`,
      test: "Ljung–Box test of αₜ, m = 24, 48 and 168", excuse: `band:${j}`,
      p: lowest((MTF.whiteness || []).filter(r => r.step === mtfState.step && r.zone === z && r.input === j)) });
    out.push({ stage: 2, id: `first:${j}`, input: j, excuse: "links",
      name: `The spread does not move before the ${j} error${lead ? ", beyond its lead" : ""}`,
      test: `Q at the lags k = −24 to −${lead + 1}${yardstick}`,
      p: crossP(j, "stage 2, before", [shape?.p_negative, shape?.p_negative_beyond, shape?.p_negative_beyond_2][lead]) });
    out.push({ stage: 2, id: `band:${j}`, input: j, name: `The band ±2/√N is right (${j})`,
      test: "the bracket of Theorem 9.6 after the filter, right if below 1.05", ok: shape?.bracket_after < BRACKET_OK,
      result: `${num(shape?.bracket_after)} (${num(shape?.bracket_before)} before the filter)` });
  }
  const seRows = mtfOf("estimates", z, s, model).filter(r => r.bracket != null);
  const seWorst = seRows.length ? seRows.reduce((a, r) => (r.bracket > a.bracket ? r : a)) : null;
  const boot = mtfOf("boot_coefficients", z, s, model);
  const bootWorst = boot.length ? boot.reduce((a, r) => (r.ratio > a.ratio ? r : a)) : null;
  out.push({ stage: 5, id: "white", name: "The prediction errors are white", test: "Ljung–Box test of εₜ, m = 24, 48 and 168",
    p: lowest(tests.filter(r => r.test === "whiteness")), excuse: "se" });
  if (seWorst) out.push({ stage: 5, id: "se", name: "The standard errors are right",
    test: "the bracket of Theorem 9.6 for each response coefficient and εₜ, right if below 1.05",
    ok: seWorst.bracket < BRACKET_OK, result: `largest ${num(seWorst.bracket)} (${mtfParam(seWorst.parameter)})` });
  if (bootWorst) out.push({ stage: 5, id: "sizes", name: "The standard errors allow for errors of very different sizes",
    test: `block wild bootstrap, ${intText(bootWorst.draws)} draws; right if every draw converged`, ok: bootWorst.failed === 0,
    result: `the bootstrap standard errors are up to ${num(bootWorst.ratio)} times the model's (${mtfParam(bootWorst.parameter)})` });
  for (const j of inputs) {   // stage 5, for every input
    const lead = shapes[j]?.lead ?? 0, own = test => tests.find(r => r.input === j && r.test === test);
    out.push({ stage: 5, id: `after:${j}`, input: j, name: `The errors are unrelated to the ${j} error after it`,
      test: `Q₊, k = 0 to 24${yardstick}`, p: crossP(j, "stage 5, after", own("after")?.p_value), excuse: "links" });
    out.push({ stage: 5, id: `before:${j}`, input: j, name: `The errors are unrelated to the ${j} error before it`,
      test: `Q₋, k = −24 to −1, ${24 - lead} df${yardstick}`, p: crossP(j, "stage 5, before", own("before")?.p_value),
      excuse: "links" });
  }
  const moved = mtfOf("boot_links", z, s, model).filter(r => r.change_in_se != null);
  if (moved.length) {
    const most = moved.reduce((a, r) => (Math.abs(r.change_in_se) > Math.abs(a.change_in_se) ? r : a));
    out.push({ stage: 5, id: "links", name: "The response does not depend on the links left out",
      test: "every response coefficient with the links outside the bootstrap bands of all inputs added, right if it moves "
        + "by less than one bootstrap standard error", ok: Math.abs(most.change_in_se) < 1,
      result: `links at k = ${most.links.replaceAll("-", "−")}: largest ${num(Math.abs(most.change_in_se), 1)} bootstrap `
        + `standard errors (${mtfParam(most.parameter)})` });
  }
  return out.sort((a, b) => a.stage - b.stage);   // stage by stage, the inputs in turn within a stage (a stable sort)
}

function renderInputs() {
  for (const img of document.querySelectorAll("#inputs img[data-math]")) img.src = versioned(SITE.math[img.dataset.math]);
  const rows = MTF.inputs || [];
  if (!rows.length) { missing($("#inputs-correlation"), "mtf_step_1"); return; }
  const step = Math.max(...rows.map(r => r.step));
  if (!mtfState.zone) mtfState.zone = SITE.zones[0];
  // the pairs of inputs of the latest step: wind and demand, wind and solar, demand and solar
  const pairs = [...new Set(rows.filter(r => r.step === step).map(r => `${r.first}|${r.second}`))];
  if (!pairs.includes(mtfState.inputPair)) mtfState.inputPair = pairs[0];
  for (const box of document.querySelectorAll("#inputs .mtf-zone-pick")) {
    box.replaceChildren(el("span", { class: "filters-label", text: "Zone" }),
      seg(SITE.zones.map(z => [z, z]), mtfState.zone, v => { mtfState.zone = v; renderInputs(); }, "Zone"),
      el("span", { class: "filters-label", text: "Inputs" }),
      seg(pairs.map(p => [p, p.replace("|", " and ")]), mtfState.inputPair,
        v => { mtfState.inputPair = v; renderInputs(); }, "Inputs"));
  }
  const [first, second] = mtfState.inputPair.split("|");
  const mine = rows.filter(r => r.step === step && r.zone === mtfState.zone && r.first === first && r.second === second);
  legend($("#inputs-correlation-legend"), [["As they are", token("--text-secondary"), "line"],
    ["After their filters", inputColor(second), "line"], ["±2/√N", token("--grid"), "bar"]]);
  Plotly.react($("#inputs-correlation"), [
    { type: "scatter", mode: "lines+markers", x: mine.map(r => r.k), y: mine.map(r => r.r_inputs), marker: { size: 5 },
      line: { color: token("--text-secondary"), width: 2 }, hovertemplate: "k = %{x}: %{y:.3f}<extra>as they are</extra>" },
    { type: "scatter", mode: "lines+markers", x: mine.map(r => r.k), y: mine.map(r => r.r_alpha), marker: { size: 5 },
      line: { color: inputColor(second), width: 2 }, hovertemplate: "k = %{x}: %{y:.3f}<extra>after the filters</extra>" }],
  tfLayout({ showlegend: false, shapes: [bandShape(mine[0]?.band ?? 0, -24.5, 24.5)],
    xaxis: { ...axisStyle(`k: the ${second} error k hours after the ${first} error`), dtick: 6, zeroline: false },
    yaxis: { ...axisStyle("Correlation"), range: [-0.12, 0.12], zeroline: true } }), tfConfig);
}

function renderMulti() {
  for (const img of document.querySelectorAll("#multi img[data-math]")) img.src = versioned(SITE.math[img.dataset.math]);
  if (!MTF.effects) { missing($("#multi-status-table"), "mtf_step_1 to mtf_step_6"); return; }
  const steps = mtfSteps();
  if (!steps.includes(mtfState.step)) mtfState.step = steps.at(-1);
  $("#multi-steps").replaceChildren(el("span", { class: "filters-label", text: "Step" }),
    seg(steps.map(s => [String(s), `Step ${s + 1}`]), String(mtfState.step),
      value => { mtfState.step = Number(value); renderMulti(); }, "Step"));
  const shown = value => (value.endsWith("+") ? mtfState.step >= Number(value.slice(0, -1))
    : value.includes("-") ? (([a, b]) => mtfState.step >= a && mtfState.step <= b)(value.split("-").map(Number))
      : value.split(" ").map(Number).includes(mtfState.step));
  for (const node of document.querySelectorAll("#multi [data-mtf-step]")) node.hidden = !shown(node.dataset.mtfStep);
  for (const card of document.querySelectorAll("#multi [data-mlog-step]")) {
    card.classList.toggle("current", Number(card.dataset.mlogStep) === mtfState.step);
  }
  if (!mtfState.pair) mtfState.pair = `${SITE.zones[0]}|x_id_bal_spread`;
  renderMtfTree(steps);
  renderMtfStatus();
  renderMtfExample();
  renderMtfFilterTable();
  renderMtfShapeTable();
  renderMtfNoiseTable();
  renderMtfEstimates();
  renderMtfCandidates();
  renderMtfTests();
  renderMtfLinks();
  renderMtfEffects();
  renderMtfCrossval();
}

// the steps: the end of the new model (step 16) first, then the steps of this model, then those planned
const MTF_PLANNED = [["Step 18", "+ the solar forecast error"], ["Step 20", "the market redesign"]];
const MTF_NEXT = ["Next", "the answers to questions 20 and 21; later, beyond the linear model"];   // always last
// as the tree of the new model: the steps that change the model on the main line, the analyses (MTF_ANALYSES) on a
// branch from the step before them, joining the main line again at the next step that changes the model
function renderMtfTree(steps) {
  const H = 34, mid = H / 2, MAIN = 14, BRANCH = 38, lane = { main: "var(--accent)", branch: "var(--series-4)" };
  const path = (d, color, dash) => svg("path", { d, class: `tree-line${dash ? " dash" : ""}`, style: `stroke:${color}` });
  const down = (x, y1, y2, color, dash = false) => path(`M${x},${y1} V${y2}`, color, dash);
  const bend = (x1, y1, x2, y2, color, dash = false) =>
    path(`M${x1},${y1} C${x1},${(y1 + y2) / 2} ${x2},${(y1 + y2) / 2} ${x2},${y2}`, color, dash);
  const graph = (...kids) => svg("svg", { viewBox: `0 0 52 ${H}`, "aria-hidden": "true" }, ...kids);
  const dot = (x, r, color, planned = false) => svg("circle", { cx: x, cy: mid, r,
    class: `tree-dot${planned ? " planned" : ""}`, style: planned ? `stroke:${color}` : `fill:${color}` });
  const head = s => document.querySelector(`#multi [data-mlog-step="${s}"] .version-head`);
  const planned = [...MTF_PLANNED.filter(([name]) => Number(name.slice(5)) > steps.at(-1) + 1), MTF_NEXT];
  const analyses = steps.filter(s => MTF_ANALYSES.includes(s));
  const fork = analyses.length ? Math.max(...steps.filter(s => s < analyses[0])) : null;
  const merge = analyses.length ? steps.find(s => s > analyses.at(-1) && !MTF_ANALYSES.includes(s)) : undefined;
  const rows = [el("li", {}, el("a", { class: "tree-row", href: "#newmodel/log" },
    graph(down(MAIN, mid, H, lane.main), dot(MAIN, 6, lane.main)),
    el("span", { class: "tree-label" }, el("b", { text: "Step 16" }), " · the wind forecast error alone (The new model)"),
    el("span", { class: "decision warning", text: "3 of 4 can be read" })))];
  for (const s of steps) {
    const current = s === mtfState.step, onBranch = analyses.includes(s);
    const [name, ...what] = (head(s)?.querySelector("b")?.textContent || `Step ${s + 1}`).split(" · ");
    rows.push(el("li", {}, el("button", { type: "button", class: `tree-row${current ? " current" : ""}`,
      "aria-pressed": String(current), onclick: () => { mtfState.step = s; renderMulti(); } },
      graph(down(MAIN, 0, H, lane.main), onBranch ? down(BRANCH, 0, H, lane.branch) : null,
        s === fork ? bend(MAIN, mid, BRANCH, H, lane.branch) : null,
        s === merge ? bend(BRANCH, 0, MAIN, mid, lane.branch) : null,
        dot(onBranch ? BRANCH : MAIN, current ? 7.5 : 6, onBranch ? lane.branch : lane.main)),
      el("span", { class: "tree-label" }, el("b", { text: name }), what.length ? ` · ${what.join(" · ")}` : ""),
      head(s)?.querySelector(".decision")?.cloneNode(true) ?? null)));
  }
  planned.forEach(([name, what], i) => rows.push(el("li", {}, el("div", { class: "tree-row planned" },
    graph(down(MAIN, 0, i < planned.length - 1 ? H : mid, lane.main, true),
      i === 0 && analyses.length && merge === undefined ? bend(BRANCH, 0, MAIN, mid, lane.branch, true) : null,
      dot(MAIN, 6, lane.main, true)),
    el("span", { class: "tree-label" }, el("b", { text: name }), ` · ${what}`),
    el("span", { class: "decision neutral", text: "planned" })))));
  $("#multi-tree").replaceChildren(...rows);
}

// step 20 (code 19): the market redesign: the wind response in each segment (A, B, C) and pooled, with the demand and
// solar responses shared (mtf_segments.py); the F-tests of the comparisons with the bootstrap's p-value
function renderMtfSegments() {
  const box = $("#multi-segments-table");
  if (!box || !MTF_SEGMENTS.includes(mtfState.step)) return;
  const tests = mtfMine("seg_tests"), estimates = mtfMine("seg_estimates");
  if (!tests.length) { missing(box, "mtf_segments"); return; }
  const readPill = (z, s) => { const ok = mtfReadable(mtfChecks(z, s));
    return el("span", { class: `decision ${ok ? "good" : "warning"}`, text: ok ? "yes" : "not read" }); };
  const order = ["A = B = C", "A = B", "B = C"];
  box.replaceChildren(tfTable(["Zone", "Spread", "Comparison", "F (q, N − n)", "p, F table", "p, bootstrap", "Draws",
    "The model can be read"], tfPairs().flatMap(([z, s]) => order.map(c => tests.find(r => r.zone === z && r.spread === s
    && r.comparison === c)).filter(Boolean).map(r => [z, shortName(s), r.comparison, `${num(r.F, 2)} (${r.df1}, ${intText(r.df2)})`,
    fmtP(r.p_table), r.p_bootstrap < 0.05 ? el("b", { text: fmtP(r.p_bootstrap) }) : fmtP(r.p_bootstrap), intText(r.draws),
    readPill(z, s)])), 3));
  const segments = ["A", "B", "C", "pooled"];
  $("#multi-segments-estimates").replaceChildren(tfTable(["Zone", "Spread", "Wind coefficient",
    ...segments.map(g => (g === "pooled" ? "Pooled (one for the year)" : `Segment ${g}`))],
  tfPairs().flatMap(([z, s]) => [...new Set(estimates.filter(r => r.zone === z && r.spread === s).map(r => r.parameter))]
    .map(p => [z, shortName(s), mtfParam(p), ...segments.map(g => {
      const r = estimates.find(x => x.zone === z && x.spread === s && x.parameter === p && x.segment === g);
      return r ? `${num(r.estimate)} ± ${num(r.se)}` : "–";
    })])), 3));
  // the chart: the same-hour wind coefficient (omega_0) in each segment, ±1.96 se, and the pooled one; one panel per
  // spread, the zones side by side
  const traces = [], layout = {}, annotations = [], colors = { A: token("--series-1"), B: token("--series-4"),
    C: token("--series-5") };
  LOOP_SPREADS.forEach((s, i) => {
    const ax = i ? "2" : "", x0 = i * 0.54;
    for (const g of ["A", "B", "C"]) {
      const rows = SITE.zones.map(z => estimates.find(r => r.zone === z && r.spread === s && r.segment === g
        && r.parameter === "wind:omega_0"));
      traces.push({ type: "scatter", mode: "markers", name: `Segment ${g}`, xaxis: `x${ax}`, yaxis: `y${ax}`,
        x: SITE.zones.map(z => `${z} · ${g}`), y: rows.map(r => r?.estimate), marker: { size: 10, color: colors[g] },
        error_y: { type: "data", array: rows.map(r => 1.96 * (r?.se ?? 0)), color: colors[g], thickness: 1.5, width: 4 },
        hovertemplate: `%{x}: %{y:.2f} ${PER_100}<extra></extra>` });
    }
    const pooled = SITE.zones.map(z => estimates.find(r => r.zone === z && r.spread === s && r.segment === "pooled"
      && r.parameter === "wind:omega_0"));
    traces.push({ type: "scatter", mode: "markers", name: "Pooled", xaxis: `x${ax}`, yaxis: `y${ax}`,
      x: SITE.zones.map(z => `${z} · pooled`), y: pooled.map(r => r?.estimate),
      marker: { size: 12, symbol: "line-ew-open", color: token("--text-primary"), line: { width: 2 } },
      error_y: { type: "data", array: pooled.map(r => 1.96 * (r?.se ?? 0)), color: token("--text-primary"), thickness: 1.5,
        width: 4 }, hovertemplate: `%{x}: %{y:.2f} ${PER_100}<extra></extra>` });
    annotations.push({ xref: "paper", yref: "paper", x: x0, y: 1.02, xanchor: "left", yanchor: "bottom", showarrow: false,
      text: shortName(s), font: { size: 12, color: token("--text-secondary") } });
    layout[`xaxis${ax}`] = { ...axisStyle(""), domain: [x0, x0 + 0.46], anchor: `y${ax}`, type: "category",
      categoryorder: "array", categoryarray: SITE.zones.flatMap(z => ["A", "B", "C", "pooled"].map(g => `${z} · ${g}`)) };
    layout[`yaxis${ax}`] = { ...axisStyle(i ? "" : `Same hour, ${PER_100}`), anchor: `x${ax}`, zeroline: true };
  });
  legend($("#multi-segments-legend"), [["Segment A", colors.A, "dot"], ["Segment B", colors.B, "dot"],
    ["Segment C", colors.C, "dot"], ["Pooled", token("--text-primary"), "line"], ["± 1.96 standard errors", token("--text-secondary"), "line"]]);
  Plotly.react($("#multi-segments-chart"), traces, tfLayout({ showlegend: false, margin: { l: 60, r: 16, t: 30, b: 60 },
    annotations, ...layout }), tfConfig);
}

// step 19 (code 18): each input alone against the model with every input, for all zones and spreads (the table) and
// the example (the chart); whether each model with one input can be read, by the same checks
function renderMtfAlone() {
  const box = $("#multi-alone-table");
  if (!box || !MTF_ALONE.includes(mtfState.step)) return;
  const inputs = mtfInputs(), pct2 = x => (x == null ? "–" : `${num(100 * x, 2)} %`);
  const band = r => (r ? `${num(r.low)} to ${num(r.high)}` : "–");
  const readPill = (z, s, model) => { const ok = mtfReadable(mtfChecks(z, s, model));
    return el("span", { class: `decision ${ok ? "good" : "critical"}`, text: ok ? "yes" : "not yet" }); };
  const rows = tfPairs().flatMap(([z, s]) => inputs.flatMap(j => [[`${j} alone`, "alone"], ["all", "with the others"]]
    .map(([model, text]) => {
      const shape = mtfOf("model", z, s, model).find(r => r.input === j);
      const first = mtfOf("boot_response", z, s, model).find(r => r.input === j && r.k === String(shape?.b ?? 0));
      const total = mtfOf("boot_response", z, s, model).find(r => r.input === j && r.k === "total");
      const e = mtfOf("effects", z, s, model).find(r => r.input === j);
      const f = mtfOf("boot_ftest", z, s, model).find(r => r.input === j);
      const out = mtfOf("crossval", z, s, model).find(r => r.input === j && r.fold === "all");
      return [z, shortName(s), j, text, shape ? `b = ${shape.b}, ${shapeName(shape)}` : "–",
        first ? `${num(first.h)} (${band(first)})` : "–", total ? `${num(total.h)} (${band(total)})` : "–",
        f ? fmtP(f.p_bootstrap) : "–", e ? num(e.f2, 4) : "–", pct2(out?.fall), readPill(z, s, model)];
    })));
  box.replaceChildren(tfTable(["Zone", "Spread", "Input", "Model", "Shape (BIC)", `At its delay b, ${PER_100} (95 % band)`,
    `H(1), ${PER_100} (95 % band)`, "F-test, bootstrap p", "f²", "Fall, hours not used", "The model can be read"], rows, 4));
  // the chart: the response to each input of the example, alone and with the others, k = -2 .. 12, with the bands
  const [z, s] = mtfPair(), traces = [];
  const n = inputs.length, gap = 0.06, w = (1 - gap * (n - 1)) / n, layout = {}, annotations = [];
  inputs.forEach((j, i) => {
    const ax = i ? String(i + 1) : "", x0 = i * (w + gap);
    for (const [model, text, opacity] of [[`${j} alone`, "alone", 0.45], ["all", "with the others", 1]]) {
      const rows = mtfOf("boot_response", z, s, model).filter(r => r.input === j && r.k !== "total"
        && Number(r.k) <= 12);
      traces.push({ type: "bar", name: text, x: rows.map(r => Number(r.k)), y: rows.map(r => r.h), xaxis: `x${ax}`,
        yaxis: `y${ax}`, marker: { color: inputColor(j), opacity },
        error_y: { type: "data", symmetric: false, array: rows.map(r => r.high - r.h), arrayminus: rows.map(r => r.h - r.low),
          color: token("--text-primary"), thickness: 1, width: 2 },
        hovertemplate: `k = %{x}: %{y:.2f} ${PER_100}<extra>${j}, ${text}</extra>` });
    }
    annotations.push({ xref: "paper", yref: "paper", x: x0, y: 1.02, xanchor: "left", yanchor: "bottom", showarrow: false,
      text: `The ${j} error`, font: { size: 12, color: token("--text-secondary") } });
    layout[`xaxis${ax}`] = { ...axisStyle(i ? "" : "k: hours after the forecast error"), domain: [x0, x0 + w],
      anchor: `y${ax}`, dtick: 2, range: [-2.6, 12.6], zeroline: false };
    layout[`yaxis${ax}`] = { ...axisStyle(i ? "" : PER_100), anchor: `x${ax}`, zeroline: true };
  });
  legend($("#multi-alone-legend"), [["Alone (light)", token("--text-muted"), "bar"], ["With the others", token("--text-secondary"), "bar"],
    ["95 % bootstrap band", token("--text-primary"), "line"]]);
  Plotly.react($("#multi-alone-chart"), traces, tfLayout({ showlegend: false, barmode: "group", bargap: 0.2,
    margin: { l: 60, r: 16, t: 30, b: 44 }, annotations, ...layout }), tfConfig);
}

function renderMtfStatus() {
  const pairs = tfPairs(), names = mtfChecks(...pairs[0]);
  // the test before an input asks about the lags beyond its lead where the model has one (the row says so)
  const rowName = c => (c.id.startsWith("first:")
    ? `The spread does not move before the ${c.input} error (beyond its lead where the model has one)` : c.name);
  const rows = names.map((c, i) => [String(c.stage), rowName(c), ...pairs.map(([z, s]) => {
    const checks = mtfChecks(z, s);
    return statePill(mtfCheckState(checks[i], checks));
  })]);
  rows.push(["6", "The response can be read", ...pairs.map(([z, s]) => {
    const all = mtfReadable(mtfChecks(z, s));
    return el("span", { class: `decision ${all ? "good" : "critical"}`, text: all ? "yes" : "not yet" });
  })]);
  for (const j of mtfInputs()) {   // not a check of the model: it does not decide whether the response can be read
    rows.push(["6", `The effect of the ${j} error holds on hours not used for estimation`, ...pairs.map(([z, s]) => {
      const all = mtfOf("crossval", z, s).find(r => r.input === j && r.fold === "all"), ok = all != null && all.fall > 0;
      return el("span", { class: `decision ${ok ? "good" : "critical"}`, text: ok ? "yes" : "no" });
    })]);
  }
  $("#multi-status-table").replaceChildren(tfTable(["Stage", "Check", ...pairs.map(([z, s]) => `${z} · ${shortName(s)}`)],
    rows, 2));
}

// the example: the choice above each chart, and everything that follows it
function renderMtfExample() {
  for (const box of document.querySelectorAll("#multi .mtf-pick")) {
    box.replaceChildren(el("span", { class: "filters-label", text: "Example" }),
      seg(tfPairs().map(([z, s]) => [`${z}|${s}`, `${z} · ${shortName(s)}`]), mtfState.pair,
        v => { mtfState.pair = v; renderMtfExample(); }, "Example"));
  }
  renderMtfCcf();
  renderMtfChecksChart();
  renderMtfResponse();
  renderMtfCheckBlocks();
  renderMtfAlone();
  renderMtfSegments();
}

// stage 2 and stage 5: one panel per input, r(k) at k = -48 .. 48 with the band (stage 5: and the bootstrap band)
function mtfPanels(box, rowsOf, { title, colorOf, bootBand = null, notes = () => [] }) {
  const inputs = mtfInputs(), n = inputs.length, gap = 0.08, w = (1 - gap * (n - 1)) / n;
  const traces = [], shapes = [], annotations = [], layout = {};
  let top = 0.06;
  inputs.forEach((j, i) => {
    const rows = rowsOf(j), ax = i ? String(i + 1) : "", x0 = i * (w + gap);
    if (!rows.length) return;
    top = Math.max(top, ...rows.map(r => Math.abs(r.r)));
    traces.push({ type: "bar", x: rows.map(r => r.k), y: rows.map(r => r.r), xaxis: `x${ax}`, yaxis: `y${ax}`,
      marker: { color: rows.map(r => colorOf(j, r)) }, hovertemplate: `k = %{x}: %{y:.3f}<extra>${j}</extra>` });
    const band = bootBand ? bootBand(j) : null;
    if (band?.length) {
      for (const sign of [1, -1]) traces.push({ type: "scatter", mode: "lines", x: band.map(r => r.k),
        y: band.map(r => sign * r.band_bootstrap), xaxis: `x${ax}`, yaxis: `y${ax}`, hoverinfo: "skip",
        line: { color: token("--text-secondary"), width: 1.2, dash: "dot", shape: "hvh" } });
    }
    shapes.push(bandShape(rows[0].band, -48.5, 48.5, `x${ax}`, `y${ax}`),
      { type: "rect", xref: `x${ax}`, yref: "paper", x0: -48.5, x1: -0.5, y0: 0, y1: 1, fillcolor: token("--surface-2"),
        opacity: 0.8, line: { width: 0 }, layer: "below" });
    annotations.push({ xref: "paper", yref: "paper", x: x0, y: 1.02, xanchor: "left", yanchor: "bottom", showarrow: false,
      text: `${title} ${j} error`, font: { size: 12, color: token("--text-secondary") } }, ...notes(j, ax));
    layout[`xaxis${ax}`] = { ...axisStyle(i ? "" : "Lag k: left of 0 the spread or the error comes first"),
      domain: [x0, x0 + w], anchor: `y${ax}`, dtick: 12, range: [-49, 49], zeroline: false };
    layout[`yaxis${ax}`] = { ...axisStyle(i ? "" : "Correlation"), anchor: `x${ax}`, zeroline: true };
  });
  for (const key of Object.keys(layout).filter(k => k.startsWith("yaxis"))) layout[key].range = [-1.25 * top, 1.25 * top];
  Plotly.react(box, traces, tfLayout({ showlegend: false, bargap: 0.25, margin: { l: 60, r: 16, t: 30, b: 44 }, shapes,
    annotations, ...layout }), tfConfig);
}

function renderMtfCcf() {
  const [z, s] = mtfPair();
  const shape = j => mtfOf("shape", z, s).find(r => r.input === j);
  const read = (j, k) => { const sh = shape(j); return sh && sh.b != null && k >= sh.b && k <= sh.b + sh.s; };
  legend($("#multi-ccf-legend"), [...mtfInputs().map(j => [`Read as the response to the ${j} error`, inputColor(j), "bar"]),
    ["Outside the band before the input", token("--critical"), "bar"], ["Inside the band", token("--axis"), "bar"],
    ["±2/√N", token("--grid"), "bar"]]);
  mtfPanels($("#multi-ccf"), j => mtfOf("ccf", z, s).filter(r => r.input === j), {
    title: "The spread and the",
    colorOf: (j, r) => (read(j, r.k) ? inputColor(j) : Math.abs(r.r) <= r.band ? token("--axis")
      : r.k < 0 ? token("--critical") : token("--text-secondary")) });
}

function renderMtfChecksChart() {
  const [z, s] = mtfPair();
  const band = j => mtfOf("boot_band", z, s).filter(r => r.input === j);
  const limit = (j, r) => band(j).find(b => b.k === r.k)?.band_bootstrap ?? r.band;
  legend($("#multi-checks-legend"), [["Inside the band", token("--text-muted"), "bar"],
    ["Outside the band", token("--critical"), "bar"], ["±2/√N", token("--grid"), "bar"],
    ["Bootstrap band, k = −24 to 24", token("--text-secondary"), "line"]]);
  mtfPanels($("#multi-checks"), j => mtfOf("check_ccf", z, s).filter(r => r.input === j), {
    title: "The errors and the", bootBand: band,
    colorOf: (j, r) => (Math.abs(r.r) > limit(j, r) ? token("--critical") : token("--text-muted")) });
}

// stage 6: the response to each input of the example, k = -2 .. 24, per 100 MW, with the 95 % bootstrap bands
function renderMtfResponse() {
  const [z, s] = mtfPair(), readable = mtfReadable(mtfChecks(z, s));
  const boot = k => r => r.k === String(k);
  const traces = mtfInputs().map(j => {
    const rows = mtfOf("response", z, s).filter(r => r.input === j);
    const band = mtfOf("boot_response", z, s).filter(r => r.input === j);
    const lo = rows.map(r => band.find(boot(r.k))?.low), hi = rows.map(r => band.find(boot(r.k))?.high);
    return { type: "bar", name: `${j} error`, x: rows.map(r => r.k), y: rows.map(r => r.h),
      marker: { color: inputColor(j), opacity: readable ? 1 : 0.45 },
      error_y: { type: "data", symmetric: false, array: rows.map((r, i) => (hi[i] == null ? 0 : hi[i] - r.h)),
        arrayminus: rows.map((r, i) => (lo[i] == null ? 0 : r.h - lo[i])), color: token("--text-primary"), thickness: 1.2, width: 3 },
      hovertemplate: `k = %{x}: %{y:.2f} ${PER_100}<extra>${j}</extra>` };
  });
  legend($("#multi-response-legend"), [...mtfInputs().map(j => [`The ${j} error`, inputColor(j), "bar"]),
    ["95 % bootstrap band", token("--text-primary"), "line"]]);
  Plotly.react($("#multi-response"), traces, tfLayout({ showlegend: false, barmode: "group", bargap: 0.25,
    annotations: readable ? [] : [{ xref: "paper", yref: "paper", x: 0.5, y: 0.98, yanchor: "top", showarrow: false,
      text: "Not a result yet: the model fails its checks", font: { size: 13, color: token("--critical") },
      bgcolor: token("--surface-1"), bordercolor: token("--critical"), borderpad: 4 }],
    xaxis: { ...axisStyle("k: hours after the forecast error (−1: one hour before)"), dtick: 2, range: [-2.6, 24.6],
      zeroline: false }, yaxis: { ...axisStyle(PER_100), zeroline: true } }), tfConfig);
}

function renderMtfCheckBlocks() {
  const [z, s] = mtfPair(), checks = mtfChecks(z, s), example = `Check · Step ${mtfState.step + 1} · ${z} · ${shortName(s)}`;
  const failed = checks.filter(c => mtfCheckState(c, checks) === "fail");
  const excused = checks.filter(c => ["harmless", "limitation"].includes(mtfCheckState(c, checks)));
  for (const box of document.querySelectorAll("#multi .check-block")) {
    const stage = Number(box.dataset.mstage);
    let body;
    if (stage === 6) {
      body = [el("div", { class: "check-row" }, el("span", { class: `decision ${failed.length ? "critical" : "good"}`,
        text: failed.length ? "not readable" : "readable" }),
      el("p", { text: failed.length ? `${failed.length} of ${checks.length} checks fail for ${z} · ${shortName(s)}. The `
        + "numbers of this stage are not readable."
        : excused.length ? "Every check passes, or fails in a way shown not to change what the model reads "
          + `(${excused.length} fails · harmless or limitation): the response can be read.`
          : "All checks pass: the response can be read." }))];
    } else {
      body = checks.filter(c => c.stage === stage).map(c => {
        const state = mtfCheckState(c, checks), [good, bad, fix] = mtfCheckText(c);
        const excuse = checks.find(x => x.id === c.excuse);
        const why = { harmless: `Harmless: "${excuse?.name}" passes, so this failure does not change what the model reads.`,
          limitation: `Limitation: "${excuse?.name}" passes. The model leaves this link out, and the page says so, but the `
            + "response does not change when it is added." }[state];
        return el("div", { class: "check-row" }, statePill(state),
          el("div", {}, el("b", { text: c.name }), ` · ${c.test}: ${c.result ?? `p ${fmtP(c.p)}`}`,
            el("p", { class: "check-means", text: state === "pass" ? good : bad }),
            why ? el("p", { class: "check-means", text: why })
              : state === "fail" ? el("p", { class: "check-means" }, "Fix: see the ",
                el("a", { href: "#multi/conclusion", text: "Conclusion" }), `, failure ${fix}.`) : null));
      });
    }
    box.classList.toggle("fails", stage === 6 ? failed.length > 0
      : checks.some(c => c.stage === stage && mtfCheckState(c, checks) === "fail"));
    box.replaceChildren(el("div", { class: "check-label", text: example }), ...body);
  }
}

function renderMtfFilterTable() {
  const rows = SITE.zones.flatMap(z => mtfInputs().map(j => {
    const f = mtfOf("filter", z).filter(r => r.input === j), first = f[0];
    const lb = mtfOf("whiteness", z).filter(r => r.input === j);
    return [z, j, first ? arName(first) : "–", String(f.filter(r => r.lag > 0).length),
      fmtP(lb.length ? Math.min(...lb.map(r => r.p_value)) : null)];
  }));
  $("#multi-filter-table").replaceChildren(tfTable(["Zone", "Input", "Filter (BIC)", "Lags", "Ljung–Box, lowest p"], rows, 2));
}

function renderMtfShapeTable() {
  const rows = tfPairs().flatMap(([z, s]) => mtfInputs().map(j => {
    const r = mtfOf("shape", z, s).find(x => x.input === j);
    return [z, shortName(s), j, r.significant || "–", r.b == null ? "none read" : `b = ${r.b}, s = ${r.s}`,
      fmtP(r.p_negative), fmtP(r.p_negative_beyond), num(r.bracket_after, 3)];
  }));
  $("#multi-shape-table").replaceChildren(tfTable(["Zone", "Spread", "Input", "Significant lags, 0 to 24", "Shape read",
    "Before: k −24 to −1, p", "Beyond one hour, p", "Bracket after the filter"], rows, 3));
}

function renderMtfNoiseTable() {
  const rows = tfPairs().map(([z, s]) => {
    const lags = mtfOf("noise", z, s).filter(r => r.lag > 0).map(r => r.lag);
    const before = (TF.noise || []).filter(r => r.step === 15 && r.zone === z && r.spread === s && r.lag > 0).map(r => r.lag);
    return [z, shortName(s), lags.join(", "), before.join(", ") || "–"];
  });
  $("#multi-noise-table").replaceChildren(tfTable(["Zone", "Spread", "Noise lags chosen", "Step 16 (the wind error alone)"],
    rows, 2));
}

function renderMtfEstimates() {
  const rows = tfPairs().flatMap(([z, s]) => mtfOf("boot_coefficients", z, s).map(r => [z, shortName(s), mtfParam(r.parameter),
    num(r.estimate), num(r.se_bootstrap), `${num(r.low)} to ${num(r.high)}`, num(r.ratio)]));
  $("#multi-estimates").replaceChildren(rows.length ? tfTable(["Zone", "Spread", "Coefficient",
    `Estimate, ${PER_100} (δ as it is)`, "Bootstrap se", "95 % bootstrap band", "Bootstrap se / the model's"], rows, 3)
    : el("p", { class: "note", text: "No results yet: run the mtf_bootstrap step of main.py." }));
}

function renderMtfCandidates() {
  const rows = tfPairs().flatMap(([z, s]) => {
    const mine = mtfOf("candidates", z, s), best = Math.min(...mine.map(r => r.bic));
    return [...mine].sort((a, b) => a.bic - b.bic).slice(0, 5).map(r => [z, shortName(s), r.input, shapeName(r),
      r.chosen ? el("b", { text: "chosen" }) : `+${num(r.bic - best, 1)}`]);
  });
  $("#multi-candidates").replaceChildren(tfTable(["Zone", "Spread", "Input added", "Shape", "BIC minus the lowest"], rows, 3));
}

function renderMtfTests() {
  const order = ["stage 2, before", "stage 5, before", "stage 5, after"];
  const rows = tfPairs().flatMap(([z, s]) => mtfInputs().flatMap(j => order.map(t =>
    mtfOf("boot_cross", z, s).find(r => r.input === j && r.test === t)).filter(Boolean).map(r => [z, shortName(s), j,
    r.test.replace("stage", "Stage"), r.lags.replaceAll("-", "−").replace("..", " to "), `${num(r.Q, 1)} (${r.df})`,
    fmtP(r.p_table), r.p_bootstrap < 0.05 ? el("b", { text: fmtP(r.p_bootstrap) }) : fmtP(r.p_bootstrap)])));
  $("#multi-tests-table").replaceChildren(tfTable(["Zone", "Spread", "Input", "Test", "Lags k", "Q (df)", "p, chi-square table",
    "p, bootstrap"], rows, 4));
}

function renderMtfLinks() {
  const per100 = p => (p.includes(":delta_") ? 1 : 100);
  const rows = tfPairs().flatMap(([z, s]) => mtfOf("boot_links", z, s).map(r => [z, shortName(s), mtfParam(r.parameter),
    r.base_estimate == null ? "–" : `${num(per100(r.parameter) * r.base_estimate)} ± ${num(per100(r.parameter) * r.base_se)}`,
    r.change_in_se == null ? `${num(100 * r.estimate)} ± ${num(100 * r.se)}`
      : (t => (Math.abs(r.change_in_se) >= 1 ? el("b", { text: t }) : t))(`${num(per100(r.parameter) * r.estimate)} `
        + `(${r.change_in_se > 0 ? "+" : ""}${num(r.change_in_se, 1)} se)`)]));
  $("#multi-links-table").replaceChildren(tfTable(["Zone", "Spread", "Coefficient", `Chosen model ± bootstrap se, ${PER_100}`,
    "With the links added (change, bootstrap se)"], rows, 3));
}

function renderMtfEffects() {
  const pct2 = x => `${num(100 * x, 2)} %`, f2Cell = v => (v >= RELEVANT_F2 ? el("b", { text: num(v, 4) }) : num(v, 4));
  const rows = tfPairs().flatMap(([z, s]) => [...mtfInputs(), "all"].map(j => {
    const e = mtfOf("effects", z, s).find(r => r.input === j);
    const h0 = mtfOf("response", z, s).find(r => r.input === j && r.k === 0)?.h;
    const total = mtfOf("boot_response", z, s).find(r => r.input === j && r.k === "total");
    const f = mtfOf("boot_ftest", z, s).find(r => r.input === j);
    return [z, shortName(s), j === "all" ? "every input" : j, j === "all" ? "–" : num(h0),
      j === "all" ? "–" : `${num(e.total)} ± ${num(e.total_se)}`, total ? `${num(total.low)} to ${num(total.high)}` : "–",
      `${num(e.F, 1)} (${e.df1}, ${intText(e.df2)})`, fmtP(e.p_value), f ? fmtP(f.p_bootstrap) : "–", pct2(e.fall),
      f2Cell(e.f2), j === "all" ? "–" : intText(e.alpha_sd), j === "all" ? "–" : num(h0 * e.alpha_sd / 100, 1)];
  }));
  $("#multi-effects").replaceChildren(tfTable(["Zone", "Spread", "Input", "h₀ per 100 MW", "H(1) per 100 MW",
    "H(1), 95 % bootstrap band", "F (q, N − n)", "p, F table", "p, bootstrap", "Fall", "f², relevant from 0.02 (proposed)",
    "Usual new error, MW", "Its effect, EUR/MWh"], rows, 3));
}

function renderMtfCrossval() {
  const pct2 = x => (x == null ? "–" : `${num(100 * x, 2)} %`);
  const folds = [...new Set(mtfMine("crossval").map(r => r.fold))].filter(f => f !== "all");
  const rows = tfPairs().flatMap(([z, s]) => mtfInputs().map(j => {
    const mine = mtfOf("crossval", z, s).filter(r => r.input === j), all = mine.find(r => r.fold === "all");
    return [z, shortName(s), j, ...folds.map(f => pct2(mine.find(r => r.fold === f)?.fall)), el("b", { text: pct2(all?.fall) }),
      pct2(all?.fall_all_hours), num(all?.f2, 4)];
  }));
  $("#multi-crossval").replaceChildren(tfTable(["Zone", "Spread", "Input", ...folds.map(f => `Days ${f.replace("-", "–")} left out`),
    "All hours, each left out once", "The same hours, estimated on all hours", "f² on the hours left out"], rows, 3));
}

/* ---------- Part 5, the variability of the spreads: The measures (#volchoice) and Step by step (#vol), from
   vol_errors.py (step 21 on the page) and vol_swing.py (step 22); SITE.vol ---------- */
const VOL = SITE.vol || {};
const volState = { pair: null };
const VOL_STEPS = [["Step 21", "the unpredictable part", "#vol/errors"], ["Step 22", "the swing within the hour",
  "#vol/swing"]];
const VOL_NEXT = ["Later", "extreme spreads; the demand and solar errors; a model of the changing variance"];
const VOL_TERMS = ["less wind than forecast", "more wind than forecast"];

function renderVolChoice() {
  for (const img of document.querySelectorAll("#volchoice img[data-math]")) img.src = versioned(SITE.math[img.dataset.math]);
}

function renderVol() {
  for (const img of document.querySelectorAll("#vol img[data-math]")) img.src = versioned(SITE.math[img.dataset.math]);
  if (!VOL.err_tests) { missing($("#vol-errors-table"), "vol_errors"); return; }
  if (!volState.pair) volState.pair = `${SITE.zones[1] ?? SITE.zones[0]}|x_id_bal_spread`;
  renderVolTree();
  renderVolExample();
  renderVolErrorsTable();
  renderVolSwing();
}

// the steps of Part 5: each one a measure, on the main line, then what comes later; a row opens its block
function renderVolTree() {
  const H = 34, mid = H / 2, X = 14, color = "var(--accent)";
  const line = (y1, y2, dash = false) => svg("path", { d: `M${X},${y1} V${y2}`, class: `tree-line${dash ? " dash" : ""}`,
    style: `stroke:${color}` });
  const graph = (...kids) => svg("svg", { viewBox: `0 0 52 ${H}`, "aria-hidden": "true" }, ...kids);
  const dot = (planned = false) => svg("circle", { cx: X, cy: mid, r: 6, class: `tree-dot${planned ? " planned" : ""}`,
    style: planned ? `stroke:${color}` : `fill:${color}` });
  const head = name => [...document.querySelectorAll("#vol .version-card .version-head")]
    .find(h => h.querySelector("b")?.textContent.startsWith(name));
  const rows = VOL_STEPS.map(([name, what, href], i) => el("li", {}, el("a", { class: "tree-row", href },
    graph(line(i ? 0 : mid, H), dot()), el("span", { class: "tree-label" }, el("b", { text: name }), ` · ${what}`),
    head(name)?.querySelector(".decision")?.cloneNode(true) ?? null)));
  rows.push(el("li", {}, el("div", { class: "tree-row planned" }, graph(line(0, mid, true), dot(true)),
    el("span", { class: "tree-label" }, el("b", { text: VOL_NEXT[0] }), ` · ${VOL_NEXT[1]}`),
    el("span", { class: "decision neutral", text: "planned" }))));
  $("#vol-tree").replaceChildren(...rows);
}

function renderVolExample() {
  for (const box of document.querySelectorAll("#vol .vol-pick")) {
    box.replaceChildren(el("span", { class: "filters-label", text: "Example" }),
      seg(tfPairs().map(([z, s]) => [`${z}|${s}`, `${z} · ${shortName(s)}`]), volState.pair,
        v => { volState.pair = v; renderVolExample(); }, "Example"));
  }
  // the ten groups of the wind error: the average size of the prediction error (bars) and its average (dots, which
  // should stay at zero), for the model with the wind error alone
  const [z, s] = volState.pair.split("|");
  const rows = (VOL.err_bins || []).filter(r => r.zone === z && r.spread === s && r.model === "wind alone");
  const labels = rows.map(r => `${intText(r.x_low)} to ${intText(r.x_high)}`);
  legend($("#vol-errors-legend"), [["Average size of the prediction error, |εₜ|", varColor(s), "bar"],
    ["Average prediction error, εₜ (should stay at 0)", token("--text-primary"), "dot"]]);
  Plotly.react($("#vol-errors-chart"), [
    { type: "bar", x: labels, y: rows.map(r => r.abs_mean), marker: { color: varColor(s) },
      hovertemplate: "wind error %{x} MW: |ε| %{y:.1f} EUR/MWh<extra></extra>" },
    { type: "scatter", mode: "markers+lines", x: labels, y: rows.map(r => r.eps_mean),
      marker: { size: 8, color: token("--text-primary") }, line: { color: token("--text-primary"), width: 1, dash: "dot" },
      hovertemplate: "wind error %{x} MW: ε %{y:.2f} EUR/MWh<extra></extra>" }],
  tfLayout({ showlegend: false, bargap: 0.25, margin: { l: 60, r: 16, t: 10, b: 80 },
    xaxis: { ...axisStyle("The wind error, ten groups (MW; left: more wind than forecast)"),
      type: "category", tickangle: -30 },
    yaxis: { ...axisStyle("EUR/MWh"), zeroline: true } }), tfConfig);
}

function renderVolErrorsTable() {
  const tests = VOL.err_tests || [], coefs = VOL.err_coefficients || [];
  const pBold = p => (p < 0.05 ? el("b", { text: fmtP(p) }) : fmtP(p));
  const coef = r => (r ? `${num(r.estimate)} (${num(r.low)} to ${num(r.high)}) [${r.relative >= 0 ? "+" : "−"}`
    + `${Math.abs(100 * r.relative).toFixed(1)} %]` : "–");
  const rows = tfPairs().flatMap(([z, s]) => ["wind alone", "all"].map(model => {
    const mine = r => r.zone === z && r.spread === s && r.model === model;
    const check = tests.find(r => mine(r) && r.test === "mean by group"), size = tests.find(r => mine(r) && r.test === "size");
    const [plus, minus] = VOL_TERMS.map(t => coefs.find(r => mine(r) && r.term === t));
    return [z, shortName(s), model === "all" ? "every input (step 18)" : "the wind error alone (step 16)",
      check ? pBold(check.p_bootstrap) : "–", plus ? num(plus.mean_abs, 1) : "–", coef(plus), coef(minus),
      size ? pBold(size.p_bootstrap) : "–"];
  }));
  $("#vol-errors-table").replaceChildren(tfTable(["Zone", "Spread", "Model", "Check: same average in every group, p",
    "Average |εₜ|, EUR/MWh", "Less wind than forecast, per 100 MW", "More wind than forecast, per 100 MW",
    "Size against the wind error, p"], rows, 3));
}

function renderVolSwing() {
  const bins = VOL.swing_bins || [], tests = VOL.swing_tests || [], coefs = VOL.swing_coefficients || [];
  if (!bins.length) { missing($("#vol-swing-table"), "vol_swing"); return; }
  legend($("#vol-swing-legend"), SITE.zones.map(z => [`${z}: average swing`, zoneColor(z), "line"]));
  Plotly.react($("#vol-swing-chart"), SITE.zones.map(z => {
    const rows = bins.filter(r => r.zone === z);
    return { type: "scatter", mode: "lines+markers", name: z, x: rows.map(r => r.group), y: rows.map(r => r.swing_mean),
      line: { color: zoneColor(z), width: 2 }, marker: { size: 7 },
      customdata: rows.map(r => `${intText(r.x_low)} to ${intText(r.x_high)}`),
      hovertemplate: `${z}, wind error %{customdata} MW: swing %{y:.1f} EUR/MWh<extra></extra>` };
  }), tfLayout({ showlegend: false, margin: { l: 60, r: 16, t: 10, b: 44 },
    xaxis: { ...axisStyle("The wind error, ten groups (1: most more wind than forecast, 10: most less)"),
      dtick: 1 }, yaxis: { ...axisStyle("Swing within the hour, EUR/MWh"), rangemode: "tozero" } }), tfConfig);
  const pBold = p => (p < 0.05 ? el("b", { text: fmtP(p) }) : fmtP(p));
  const coef = r => (r ? `${num(r.estimate)} (${num(r.low)} to ${num(r.high)}) [${r.relative >= 0 ? "+" : "−"}`
    + `${Math.abs(100 * r.relative).toFixed(1)} %]` : "–");
  $("#vol-swing-table").replaceChildren(tfTable(["Zone", "Hours", "Average swing, EUR/MWh",
    "Less wind than forecast, per 100 MW", "More wind than forecast, per 100 MW", "Swing against the wind error, p"],
  SITE.zones.map(z => {
    const t = tests.find(r => r.zone === z), [plus, minus] = VOL_TERMS.map(term => coefs.find(r => r.zone === z && r.term === term));
    return [z, t ? intText(t.hours) : "–", plus ? num(plus.mean_swing, 1) : "–", coef(plus), coef(minus),
      t ? pBold(t.p_bootstrap) : "–"];
  }), 1));
}

/* ---------- start ---------- */
$("#tree-search").addEventListener("input", buildTree);
route();
