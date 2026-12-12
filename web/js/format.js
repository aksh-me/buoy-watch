// Turns stored values into the words and units people read.

const NEWFOUNDLAND = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/St_Johns",
  year: "numeric",
  month: "long",
  day: "numeric",
  weekday: "short",
  hour: "numeric",
  minute: "2-digit",
  hourCycle: "h23",
});

const COMPASS = [
  "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
  "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
];

// Every state has its own shape, so nobody has to tell them apart by colour.
export const LEVELS = {
  settled: { word: "Settled", colour: "ok", shape: '<circle cx="7" cy="7" r="5.5" fill="currentColor"/>' },
  rough: { word: "Rough", colour: "rough", shape: '<path d="M7 1l6.4 11.6H.6z" fill="currentColor"/>' },
  very_rough: {
    word: "Very rough",
    colour: "very-rough",
    shape: '<path d="M4.2.8h5.6l3.4 3.4v5.6l-3.4 3.4H4.2L.8 9.8V4.2z" fill="currentColor"/>',
  },
  unknown: {
    word: "Unknown",
    colour: "silent",
    shape: '<path d="M2 7h10" stroke="currentColor" stroke-width="3" stroke-linecap="round"/>',
  },
  not_reporting: {
    word: "Not reporting",
    colour: "silent",
    shape: '<circle cx="7" cy="7" r="5" fill="none" stroke="currentColor" stroke-width="2"/>',
  },
  delayed: {
    word: "Updates delayed",
    colour: "silent",
    shape:
      '<circle cx="7" cy="7" r="5.6" fill="none" stroke="currentColor" stroke-width="1.6"/>' +
      '<path d="M7 4v3.2l2.2 1.4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>',
  },
};

export const kmh = (metresPerSecond) => Math.round(metresPerSecond * 3.6);

// Where the wind comes from, as one of 16 points.
export const compass = (degrees) => COMPASS[Math.round(degrees / 22.5) % 16];

export function localParts(time) {
  const found = NEWFOUNDLAND.formatToParts(new Date(time)).map((p) => [p.type, p.value]);
  const { year, month, day, weekday, hour, minute } = Object.fromEntries(found);
  return {
    clock: `${hour % 12 || 12}:${minute} ${hour < 12 ? "a.m." : "p.m."}`,
    date: `${day} ${month} ${year}`,
    shortDate: `${day} ${month.slice(0, 3)}`,
    weekday: weekday.slice(0, 3),
    day: Number(day),
    hour: Number(hour),
    minute: Number(minute),
  };
}

const isToday = (time, now) => localParts(time).date === localParts(now).date;

// "2:30 a.m.", with the date when it isn't from today.
export function localTime(time, now) {
  const { clock, date } = localParts(time);
  return isToday(time, now) ? clock : `${clock} on ${date}`;
}

// "2:30 a.m." or, for older readings, only the date.
export function since(time, now) {
  return isToday(time, now) ? localParts(time).clock : localParts(time).date;
}

// "a.m." already ends with a full stop.
export const sentenceEnd = (text) => (text.endsWith(".") ? text : `${text}.`);
