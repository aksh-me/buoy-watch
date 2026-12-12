// Draws the wave, wind and temperature charts, which share one time range and one pointer.

import { kmh, localParts, sentenceEnd, since } from "./format.js";

const HOUR = 60 * 60 * 1000;
const LONGEST_PAUSE = 2.5 * HOUR; // a longer silence is drawn as a gap, not a line

const CHARTS = [
  {
    title: "Wave height",
    unit: "m",
    show: (metres) => metres.toFixed(1),
    height: 230,
    lines: [{ value: "wave_height_m", colour: "--accent" }],
    extra: { value: "wave_max_m", word: "tallest" },
    limits: [[2.5, "Rough"], [4, "Very rough"]], // the same limits as in rules.py
    step: 1,
    least: [0, 5],
  },
  {
    title: "Wind speed",
    unit: "km/h",
    show: kmh,
    height: 180,
    lines: [{ value: "wind_speed_ms", colour: "--accent" }],
    extra: { value: "wind_gust_ms", word: "gusts" },
    limits: [[10.289, "Rough"], [17.491, "Very rough"]],
    step: 2,
    least: [0, 20],
  },
  {
    title: "Temperature",
    unit: "°C",
    show: (degrees) => degrees.toFixed(1),
    height: 160,
    lines: [
      { value: "air_temp_c", colour: "--air", word: "Air" },
      { value: "water_temp_c", colour: "--accent", word: "Water" },
    ],
    limits: [],
    step: 4,
    least: [0, 4],
  },
];

const TABLE = [
  ["Waves (m)", CHARTS[0], "wave_height_m"],
  ["Tallest wave (m)", CHARTS[0], "wave_max_m"],
  ["Wind (km/h)", CHARTS[1], "wind_speed_ms"],
  ["Gusts (km/h)", CHARTS[1], "wind_gust_ms"],
  ["Air (°C)", CHARTS[2], "air_temp_c"],
  ["Water (°C)", CHARTS[2], "water_temp_c"],
];

const NOTES = {
  "24h": "Every reading",
  "3d": "Highest in each hour",
  "7d": "Highest in each 3 hours",
  "30d": "Highest in each 12 hours",
};

const MARGIN = { top: 10, right: 86, bottom: 26, left: 2 };

let view = null; // what is drawn now
let pointed = null; // which point the reader is pointing at, if any

// `current` says whether the buoy's latest reading is still fresh enough to show as "latest".
export function drawCharts(root, data, buoy, current) {
  const find = (name) => root.querySelector(`[data-part=${name}]`);
  const points = toPoints(data, buoy, current);
  const hasReadings = points.some((p) => CHARTS.some((c) => c.lines.some((l) => p[l.value] !== null)));

  view = { range: data.range, points, latest: current ? buoy.latest : null };
  view.start = Date.parse(data.start);
  view.end = Math.max(Date.parse(data.end), points.at(-1)?.at ?? 0);
  pointed = null;

  find("title").textContent = `Readings from ${buoy.name}`;
  find("note").textContent = hasReadings ? NOTES[data.range] : "";
  find("message").textContent = hasReadings ? "" : nothingToShow(buoy);
  find("table").hidden = !hasReadings;
  find("charts").hidden = !hasReadings;
  if (!hasReadings) return;

  const figures = find("charts");
  if (!figures.children.length) {
    figures.append(...CHARTS.map(newFigure));
    new ResizeObserver(() => {
      if (figures.clientWidth !== view.drawnWidth) drawLines(figures);
    }).observe(figures);
  }
  drawLines(figures);
  fillTable(find("table").querySelector("table"), points);
}

function nothingToShow(buoy) {
  if (!buoy.last_reading_at) return "No readings in this period.";
  const last = since(buoy.last_reading_at, Date.now());
  const joiner = /[ap]\.m\.$/.test(last) ? "at" : "on";
  return `No readings in this period. The last one was ${joiner} ${sentenceEnd(last)}`;
}

// --- getting the points ready ---

function toPoints(data, buoy, current) {
  const start = Date.parse(data.start);
  const end = Date.parse(data.end);
  const group = data.group_hours * HOUR; // 0 when every reading is its own point
  const last = Date.parse(buoy.last_reading_at);

  let { points } = data;
  // The line ends at the latest reading, so a group that starts after it has no place.
  if (group && current) points = points.filter((point) => Date.parse(point.time) <= last);
  points = points.map((point) => {
    const from = Date.parse(point.time);
    if (!group) return { ...point, at: from, when: stamp(from) };
    // A group sits in its middle. The newest one is only filled up to the last reading.
    const until = last >= from ? Math.min(from + group, last) : from + group;
    const to = Math.min(from + group, end);
    return {
      ...point,
      at: Math.max(start, Math.min((from + until) / 2, end)),
      when: `${stamp(from)} to ${localParts(to).clock}`,
    };
  });
  // So the line always ends at the same numbers as the table above it.
  if (group && current) points.push({ ...buoy.latest, at: last, when: stamp(last) });
  return points;
}

function stamp(time) {
  const { weekday, shortDate, clock } = localParts(time);
  return `${weekday} ${shortDate}, ${clock}`;
}

// --- drawing ---

function newFigure(chart) {
  const figure = document.createElement("figure");
  // Safe as HTML: these words are ours, from the list above.
  figure.innerHTML = `
    <figcaption><strong>${chart.title}</strong><span class="readout"></span></figcaption>
    <div class="plot" tabindex="0" role="slider" aria-label="${chart.title} over time"></div>`;
  const plot = figure.querySelector(".plot");
  const follow = (event) => {
    const x = event.clientX - plot.getBoundingClientRect().left;
    const time = view.start + ((x - MARGIN.left) / view.width) * (view.end - view.start);
    point(nearest(time));
  };
  plot.addEventListener("pointerdown", follow);
  plot.addEventListener("pointermove", follow);
  plot.addEventListener("pointerleave", (event) => {
    if (event.pointerType !== "touch") point(null); // after a tap, the values stay
  });
  plot.addEventListener("pointercancel", () => point(null)); // the finger was scrolling the page
  plot.addEventListener("blur", () => point(null));
  plot.addEventListener("keydown", (event) => {
    const newest = view.points.length - 1;
    const now = pointed ?? newest;
    const next = { ArrowLeft: now - 1, ArrowRight: now + 1, Home: 0, End: newest }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    point(Math.max(0, Math.min(next, newest)));
  });
  return figure;
}

function nearest(time) {
  let best = 0;
  view.points.forEach((p, i) => {
    if (Math.abs(p.at - time) < Math.abs(view.points[best].at - time)) best = i;
  });
  return best;
}

function drawLines(figures) {
  const width = figures.clientWidth;
  if (!width) return; // hidden right now; the size watcher calls again once it shows
  view.drawnWidth = width;
  view.width = width - MARGIN.left - MARGIN.right;
  view.figures = [...figures.children].map((figure, i) => drawFigure(figure, CHARTS[i], width));
  point(pointed);
}

// Only numbers and our own words go into this SVG text, never text from the API.
function drawFigure(figure, chart, width) {
  const { points, start, end } = view;
  const right = width - MARGIN.right;
  const bottom = chart.height - MARGIN.bottom;
  const values = chart.lines.flatMap((l) => points.map((p) => p[l.value])).filter((v) => v !== null);
  const low = Math.min(chart.least[0], Math.floor(Math.min(...values) / chart.step) * chart.step);
  const high = Math.max(chart.least[1], Math.ceil(Math.max(...values) / chart.step) * chart.step);
  const x = (time) => MARGIN.left + ((time - start) / (end - start)) * view.width;
  const y = (value) => bottom - ((value - low) / (high - low)) * (bottom - MARGIN.top);
  const label = (atY, text) => `<text x="${right + 12}" y="${atY + 4}">${text}</text>`;
  const across = (atY, name) =>
    `<line class="${name}" x1="${MARGIN.left}" x2="${right}" y1="${atY}" y2="${atY}"/>`;

  let svg = across(bottom, "base");
  for (const tick of ticks(start, end, view.range)) {
    if (x(tick.at) > right - 40) continue;
    svg += `<text x="${x(tick.at)}" y="${chart.height - 6}">${tick.text}</text>`;
  }
  for (const [limit, word] of chart.limits) svg += across(y(limit), "limit") + label(y(limit), word);

  const ends = [];
  if (low < 0) {
    svg += across(y(0), "limit");
    ends.push({ word: "0 °C", y: y(0) });
  }
  for (const line of chart.lines) {
    const pieces = split(points, line.value);
    if (!pieces.length) continue;
    const path = pieces.map((piece) => piece.map((p) => `${x(p.at)},${y(p[line.value])}`));
    if (chart.limits.length) {
      const areas = path.map((piece, i) => {
        const [first, last] = [pieces[i][0], pieces[i].at(-1)].map((p) => x(p.at));
        return `M${first},${bottom}L${piece.join("L")}L${last},${bottom}Z`;
      });
      svg += `<path class="area" d="${areas.join("")}" style="fill:var(${line.colour})"/>`;
    }
    // h0 gives a lone point between two gaps a dot of its own.
    const d = path.map((piece) => `M${piece.join("L")}h0`).join("");
    svg += `<path class="line" data-line="${line.value}" d="${d}" style="stroke:var(${line.colour})"/>`;
    if (line.word) ends.push({ word: line.word, y: y(pieces.at(-1).at(-1)[line.value]) });
  }
  ends.sort((a, b) => a.y - b.y);
  ends.forEach((end, i) => {
    if (i) end.y = Math.max(end.y, ends[i - 1].y + 17); // room for one line of text
    svg += label(end.y, end.word);
  });

  figure.querySelector(".plot").innerHTML =
    `<svg width="${width}" height="${chart.height}" aria-hidden="true">${svg}<g class="pointer"></g></svg>`;
  return { figure, chart, x, y, bottom };
}

// The pieces of a line between its gaps.
function split(points, value) {
  const pieces = [];
  let previous = null;
  for (const p of points) {
    if (p[value] === null) {
      previous = null;
      continue;
    }
    const paused = view.range === "24h" && previous && p.at - previous.at > LONGEST_PAUSE;
    if (!previous || paused) pieces.push([]);
    pieces.at(-1).push(p);
    previous = p;
  }
  return pieces;
}

// Labels along the bottom: hours for one day, otherwise days. Walking along the clock in
// half hours keeps them right when the clocks change, and Newfoundland is half an hour off.
function ticks(start, end, range) {
  const found = [];
  const half = HOUR / 2;
  for (let at = Math.ceil(start / half) * half; at <= end; at += half) {
    const { hour, minute, clock, weekday, shortDate, day } = localParts(at);
    if (minute !== 0 || hour % 6 !== 0) continue;
    if (range === "24h") found.push({ at, text: clock.replace(":00", "") });
    else if (hour !== 0) continue;
    else if (range !== "30d") found.push({ at, text: weekday });
    else if (day % 7 === 1 && day < 29) found.push({ at, text: shortDate });
  }
  return found;
}

// --- the shared pointer ---

function point(index) {
  pointed = index;
  for (const { figure, chart, x, y, bottom } of view.figures) {
    const chosen = index === null ? null : view.points[index];
    const values = chosen ?? view.latest;

    const readout = figure.querySelector(".readout");
    readout.replaceChildren(...describe(chart, chosen, values));
    const plot = figure.querySelector(".plot");
    plot.setAttribute("aria-valuemin", 0);
    plot.setAttribute("aria-valuemax", view.points.length - 1);
    plot.setAttribute("aria-valuenow", index ?? view.points.length - 1);
    plot.setAttribute("aria-valuetext", readout.textContent);

    let svg = "";
    if (chosen) {
      svg += `<line x1="${x(chosen.at)}" x2="${x(chosen.at)}" y1="${MARGIN.top}" y2="${bottom}"/>`;
    }
    for (const line of chart.lines) {
      const at = chosen ?? view.points.findLast((p) => p[line.value] !== null);
      if (!at || at[line.value] === null) continue;
      svg += `<circle cx="${x(at.at)}" cy="${y(at[line.value])}" r="4.5" style="fill:var(${line.colour})"/>`;
    }
    figure.querySelector(".pointer").innerHTML = svg;
  }
}

function describe(chart, chosen, values) {
  const amount = (name) =>
    values[name] === null ? "no reading" : `${chart.show(values[name])} ${chart.unit}`;
  const part = (...content) => {
    const span = document.createElement("span");
    span.append(...content);
    return span;
  };
  const strong = (text) => {
    const node = document.createElement("strong");
    node.textContent = text;
    return node;
  };

  const parts = [];
  if (chosen) {
    const time = document.createElement("time");
    time.textContent = chosen.when;
    parts.push(time);
  }
  for (const { value, word, colour } of chart.lines) {
    if (word) {
      const key = document.createElement("i");
      key.style.background = `var(${colour})`;
      parts.push(part(key, word, ...(values ? [" ", strong(amount(value))] : [])));
    } else if (values) {
      parts.push(part(chosen ? "" : "Latest ", strong(amount(value))));
    }
  }
  if (chosen && chart.extra && values[chart.extra.value] !== null) {
    parts.push(part(`${chart.extra.word} ${amount(chart.extra.value)}`));
  }
  return parts;
}

// --- the same numbers as a table, newest first ---

function fillTable(table, points) {
  const row = (tag, cells) => {
    const tr = document.createElement("tr");
    tr.append(
      ...cells.map((text) => {
        const cell = document.createElement(tag);
        cell.textContent = text;
        return cell;
      }),
    );
    return tr;
  };
  table.tHead.replaceChildren(row("th", ["Time", ...TABLE.map(([title]) => title)]));
  table.tBodies[0].replaceChildren(
    ...points.toReversed().map((p) =>
      row("td", [p.when, ...TABLE.map(([, chart, name]) => (p[name] === null ? "–" : chart.show(p[name])))]),
    ),
  );
}
