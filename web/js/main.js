import { drawCharts } from "./chart.js";
import { LEVELS, compass, kmh, localTime, sentenceEnd, since } from "./format.js";
import { showMap } from "./map.js";

const REFRESH_MS = 5 * 60 * 1000;
const QUIET_MS = 4 * 60 * 60 * 1000; // the same 4 hours as in rules.py
const FIRST_BUOY = "st-johns";

const state = { answer: null, selected: FIRST_BUOY, range: "7d", refreshFailed: false };
const $ = (id) => document.getElementById(id);

// Text always goes in as text, never as HTML, so nothing from the API can run as code.
function element(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

function icon(level) {
  const holder = element("span", { class: `icon ${LEVELS[level].colour}` });
  // Safe as HTML: these drawings are ours, from format.js.
  holder.innerHTML = `<svg viewBox="0 0 14 14" aria-hidden="true">${LEVELS[level].shape}</svg>`;
  return holder;
}

// --- what we know right now ---

// A page left open can outlive its readings, so it checks their age itself.
function isCurrent(buoy) {
  return buoy.latest !== null && Date.now() - Date.parse(buoy.last_reading_at) <= QUIET_MS;
}

function levelOf(buoy) {
  if (isCurrent(buoy)) return buoy.sea_state;
  return buoy.reporting === "reporting" ? "delayed" : buoy.reporting;
}

function words(buoy) {
  if (buoy.reporting !== "reporting" || isCurrent(buoy)) return [buoy.headline, buoy.sentence];
  const last = localTime(buoy.last_reading_at, Date.now());
  return [
    `Waiting for new readings from ${buoy.name}`,
    sentenceEnd(`The last reading we have is from ${last}`),
  ];
}

// --- drawing the page ---

function render() {
  const { answer, refreshFailed } = state;
  const buoy = answer.buoys.find((b) => b.id === state.selected);
  const [headline, sentence] = words(buoy);
  const measured = buoy.last_reading_at && localTime(buoy.last_reading_at, Date.now());

  setText($("headline"), headline);
  setText($("sentence"), sentence);
  $("measured").textContent = measured ? `Measured ${measured}` : "";
  $("retry").hidden = true;
  $("buoys").hidden = false;

  const veryRough = answer.buoys.filter((b) => levelOf(b) === "very_rough").map((b) => b.name);
  const names = new Intl.ListFormat("en-CA").format(veryRough);
  setBar($("warning"), names && `Very rough seas: ${names}`, "very_rough");

  const notices = [];
  if (refreshFailed) {
    const from = measured ? ` These readings are from ${sentenceEnd(measured)}` : "";
    notices.push(`Couldn't refresh.${from}`);
  }
  if (answer.updates_late) {
    const checked = answer.last_checked_at && localTime(answer.last_checked_at, Date.now());
    notices.push(
      "Our updates are running late." + (checked ? ` Last checked at ${sentenceEnd(checked)}` : ""),
    );
  }
  setBar($("notice"), notices.join(" "));

  const body = $("buoys").tBodies[0];
  // Rows are made once and then updated, so a refresh never steals the keyboard's place.
  if (!body.rows.length) body.append(...answer.buoys.map(newRow));
  for (const b of answer.buoys) updateRow(body.querySelector(`[data-buoy="${b.id}"]`), b);
  $("map").hidden = false;
  showMap($("map"), answer.buoys.map(mapLabel), state.selected, select);
  renderCharts();
}

function mapLabel(buoy) {
  const level = levelOf(buoy);
  const wave = isCurrent(buoy) ? buoy.latest.wave_height_m : null;
  const waves = wave === null ? "" : `${wave.toFixed(1)} m`;
  const content = [icon(level), buoy.name, element("span", { class: "waves" }, waves)];
  const description = `${buoy.name}, ${LEVELS[level].word.toLowerCase()}${waves && `, waves ${waves}`}`;
  return { ...buoy, content, description };
}

let history = null; // the chart answer we have, if any
let drawn = []; // what the charts were drawn from

function renderCharts() {
  if (!history) return;
  const buoy = state.answer.buoys.find((b) => b.id === history.buoy_id);
  const inputs = [history, buoy, isCurrent(buoy)];
  // Drawing again for no reason would take the pointer away from the reader.
  if (inputs.every((input, i) => input === drawn[i])) return;
  drawn = inputs;
  drawCharts($("history"), ...inputs);
}

// Unchanged text is left alone, so screen readers don't read it out again every minute.
function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

function setBar(bar, text, level) {
  if (bar.textContent === text) return; // unchanged: don't make screen readers repeat it
  bar.replaceChildren();
  if (text) bar.append(element("p", { class: "wrap" }, ...(level ? [icon(level)] : []), text));
}

function newRow(buoy) {
  const button = element("button", { type: "button" }, buoy.name);
  const name = element("td", { role: "cell" }, button, element("small", {}, buoy.area));
  const row = element("tr", { role: "row", "data-buoy": buoy.id }, name);
  row.addEventListener("click", () => select(buoy.id));
  return row;
}

function updateRow(row, buoy) {
  const selected = buoy.id === state.selected;
  row.classList.toggle("selected", selected);
  row.querySelector("button").setAttribute("aria-pressed", selected);

  const level = levelOf(buoy);
  const cell = (label, ...content) => element("td", { role: "cell", "data-label": label }, ...content);
  const cells = [cell("Sea state", element("span", { class: "level" }, icon(level), LEVELS[level].word))];

  if (isCurrent(buoy)) {
    const { wave_height_m: wave, wind_speed_ms: wind, water_temp_c: water } = buoy.latest;
    const none = () => element("span", { class: "none" }, "No reading");
    cells.push(
      cell("Waves", wave === null ? none() : `${wave.toFixed(1)} m`),
      cell("Wind", ...(wind === null ? [none()] : windContent(wind, buoy.latest.wind_direction_deg))),
      cell("Water", water === null ? none() : `${water.toFixed(1)} °C`),
    );
  } else {
    const silent = element("td", { role: "cell", colspan: 3, class: "none" }, silence(buoy, level));
    cells.push(silent);
  }
  while (row.cells.length > 1) row.lastChild.remove();
  row.append(...cells);
}

function windContent(speed, direction) {
  const text = `${kmh(speed)} km/h`;
  if (direction === null) return [text];
  const from = `from ${compass(direction)}`;
  const arrow = element("span", { class: "arrow", title: from });
  arrow.innerHTML =
    '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M7 13V2M2.8 6L7 1.6 11.2 6"/></svg>';
  // Buoys say where the wind comes from. The arrow shows where it goes.
  arrow.firstChild.style.rotate = `${direction + 180}deg`;
  return [text, arrow, element("span", { class: "unseen" }, ` ${from}`)];
}

function silence(buoy, level) {
  if (!buoy.last_reading_at) return "No readings yet";
  if (level === "delayed") return `Last reading ${localTime(buoy.last_reading_at, Date.now())}`;
  return `Since ${since(buoy.last_reading_at, Date.now())}`;
}

function renderFailure() {
  $("headline").textContent = "We can't load the readings";
  $("sentence").textContent = "The problem may be on our side, or your connection may be down.";
  $("retry").hidden = false;
  $("buoys").hidden = true;
  $("map").hidden = true;
  $("history").hidden = true;
}

// --- loading ---

function select(id) {
  state.selected = id;
  render();
  loadCharts();
}

let chartRequest = null;

async function loadCharts() {
  const { selected, range } = state;
  const section = $("history");
  section.hidden = false;
  for (const button of section.querySelectorAll("[data-range]")) {
    button.setAttribute("aria-pressed", button.dataset.range === range);
  }

  // A slow answer for the last choice must never replace this one.
  chartRequest?.abort();
  const request = (chartRequest = new AbortController());
  const isNewChoice = history?.buoy_id !== selected || history?.range !== range;
  section.classList.toggle("loading", isNewChoice);
  let failed = false;
  try {
    const response = await fetch(`/api/buoys/${selected}/readings?range=${range}`, {
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(20_000)]),
    });
    if (!response.ok) throw new Error(`The API answered ${response.status}`);
    const answer = await response.json();
    if (request.signal.aborted) return;
    history = answer;
  } catch (error) {
    if (request.signal.aborted) return;
    console.warn(error);
    // Charts already showing this choice can stay. Anything else would be mislabelled.
    failed = isNewChoice;
  }
  section.classList.remove("loading");
  $("retry-charts").hidden = !failed;
  if (failed) renderChartFailure(selected);
  else renderCharts();
}

function renderChartFailure(id) {
  history = null;
  drawn = [];
  const { name } = state.answer.buoys.find((b) => b.id === id);
  const part = (which) => $("history").querySelector(`[data-part=${which}]`);
  part("title").textContent = `Readings from ${name}`;
  part("note").textContent = "";
  part("message").textContent = `We couldn't load the charts for ${name}.`;
  part("charts").hidden = true;
  part("table").hidden = true;
}

let lastTry = 0;

async function load() {
  lastTry = Date.now();
  try {
    const response = await fetch("/api/buoys", { signal: AbortSignal.timeout(20_000) });
    if (!response.ok) throw new Error(`The API answered ${response.status}`);
    state.answer = await response.json();
    state.refreshFailed = false;
  } catch (error) {
    console.warn(error);
    state.refreshFailed = true;
  }
  if (!state.answer) return renderFailure();
  render();
  loadCharts();
}


for (const entry of document.querySelectorAll("#meanings [data-level]")) {
  entry.querySelector("dt").prepend(icon(entry.dataset.level));
}
$("retry").addEventListener("click", load);
$("retry-charts").addEventListener("click", loadCharts);
for (const button of document.querySelectorAll("[data-range]")) {
  button.addEventListener("click", () => {
    state.range = button.dataset.range;
    loadCharts();
  });
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && Date.now() - lastTry >= REFRESH_MS) load();
});
setInterval(() => {
  if (!document.hidden) load();
}, REFRESH_MS);
setInterval(() => {
  if (state.answer) render(); // takes down readings that have become too old
}, 60_000);
load();
