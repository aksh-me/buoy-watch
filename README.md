# 🌊 Buoy Watch NL

![tests](https://github.com/aksh-me/buoy-watch/actions/workflows/ci.yml/badge.svg)

Live wind, waves and temperature from ocean buoys around Newfoundland, **in plain words**. It checks for new readings every 30 minutes, keeps the history, and warns when the sea is very rough or a buoy goes quiet.

**Live site:** https://buoy-watch.vercel.app

> **Not for navigation or safety decisions.** Before going out on the water, check Environment Canada's [marine forecast](https://weather.gc.ca/marine/region_e.html?mapID=14).

![The page says "Rough off St. John's" in large type, above a table of four buoys and beside a map of Newfoundland with a label on each buoy](docs/images/page.png)

## Why I built it

I live in St. John's, where the sea and the weather are part of daily life, and ocean technology is a big field here. I wanted a project that connects to it.

I also wanted to work with real data that keeps arriving and has real faults, not a clean practice dataset. That meant building a full system (collecting, storing, checking and showing the data) with the tools companies use, like Docker and automated checks. The hardest question was how to handle wrong, missing and late readings without misleading anyone.

## Features

- **Plain words first:** "Rough off St. John's. Wind is 49 km/h, gusting to 65. Waves are 2.1 m."
- **A warning that names the buoys:** a red bar appears when any buoy has very rough seas, whichever one you're looking at.
- **Charts** of waves, wind and temperature over 24 hours, 3, 7 or 30 days. Point at one and all three show the same moment. The same numbers are there as a table.
- **A map** with a label on each buoy.
- **Honest about what it doesn't know:** a silent buoy says "Not reporting" and since when. Its old numbers are never shown as current.
- **For everyone:** it works by keyboard and on phones, and every sea state has its own shape as well as a colour.

![Three charts for St. John's over 7 days, with a vertical line marking the same moment on each](docs/images/charts.png)

## How it works

```mermaid
flowchart LR
  B["Ocean buoys<br/>SmartAtlantic"] -->|"new readings"| C["Collector<br/>Python, on Vercel"]
  C -->|"checks them, then saves"| D[("PostgreSQL<br/>Neon")]
  D -->|"readings"| A["API<br/>FastAPI, on Vercel"]
  A -->|"sea state and sentences"| P["Page<br/>HTML, CSS, JavaScript"]
```

1. Twice an hour, Vercel's timer starts the **collector**. It asks for at least the last 48 hours from each buoy, throws away impossible values, and saves the rest. If it has been off for a week, it fetches the whole week.
2. The **API** works out the sea state from the saved readings and writes the sentences.
3. The **page** shows them. It never talks to the buoys' server, so a slow buoy server can't slow the page down.

| Part | Where |
|------|-------|
| Rules: what counts as rough, or as quiet | [`buoywatch/rules.py`](buoywatch/rules.py) |
| The sentences | [`buoywatch/sentences.py`](buoywatch/sentences.py) |
| Reading and checking the buoys' data | [`buoywatch/source.py`](buoywatch/source.py) |
| Saving and looking up readings | [`buoywatch/store.py`](buoywatch/store.py) |
| The collector | [`buoywatch/collect.py`](buoywatch/collect.py) |
| The API | [`buoywatch/api.py`](buoywatch/api.py) |
| The page | [`web/`](web) |

### What counts as rough

| | Waves | | Wind |
|---|---|---|---|
| **Very rough** | 4 m or more | or | 34 knots (63 km/h) or more |
| **Rough** | 2.5 m or more | or | 20 knots (37 km/h) or more |
| **Settled** | under 2.5 m | and | under 20 knots |

The wind limits are where Environment Canada's strong wind and gale warnings begin. The wave limits are where the international sea state scale starts to call the sea rough and very rough. If the wave or wind reading is missing, the site never says "Settled".

## The problems in the real data

Before writing code, I looked at a year of readings. They were messier than expected:

| What the data does | What the site does |
|---|---|
| **False spikes.** On 2 May 2026 the wind at St. John's read 6, then 89, then 6 km/h, half an hour apart | Two readings within 3 hours must agree before the sea state goes up |
| **Says "no data" when there is some.** Asking only for the newest readings can wrongly return nothing | Always asks for at least 48 hours, and replaces what it already has |
| **Repeats.** Holyrood sent 124 times more than once in a year | One row per buoy and time, so a repeat replaces itself |
| **Broken sensors.** Holyrood's water temperature has been blank since October 2023 | Shows "No reading" and keeps the rest |
| **Buoys go silent.** Red Island Shoal stopped on 23 January 2026 | "Not reporting" after 4 hours, with no old numbers |

### Why two readings must agree

With single readings, the red warning would have switched on **156 times** in a year at St. John's. With two that agree, it's **53**. One false spike can't raise the alarm. The page says "Possibly rough" until a second reading confirms it. One calmer reading in the middle of a storm can't cancel the warning either. The cost is that a real storm is confirmed one reading later: 30 minutes, or an hour at Holyrood.

### Is the buoy quiet, or is it us?

If our own collector stops, every buoy would look silent. So each check is recorded, even when it finds nothing. "Not reporting" appears only when we checked and found nothing new. Otherwise the page says "Updates delayed", because the fault may be ours.

### The timer that rarely ran

At first, GitHub Actions started the collector. I asked for a run every 30 minutes, then measured what happened. In a week it ran **19 times instead of about 330**, with waits of up to 21 hours. No readings were lost, because every run asks for at least the last 48 hours. But the page was often out of date, and said so. Now Vercel's own timer starts the collector, through an address that only answers to a secret key.

## Limits

- It shows what was measured, not a forecast.
- Four buoys can't describe the whole coast. The sea can be very different a few kilometres away.
- Vercel's timer is free but new (still in beta), and a run can start up to 15 minutes late. The page shows when each reading was measured, and says so when updates are running late.
- GitHub Actions runs the same collector as a backup, a few times a day. To load new readings by hand, open **Actions → collect** and press **Run workflow**.
- The free database has 100 computing hours a month. If the site became very busy, it could run out until the next month.

## Run it locally

You need [Docker](https://docs.docker.com/get-started/get-docker/).

```bash
git clone https://github.com/aksh-me/buoy-watch.git
cd buoy-watch
docker compose up --build
```

Open http://localhost:8000. The first run loads a year of readings, which takes a few seconds. Press `Ctrl+C` to stop.

## Tests

You need Python 3.11 or newer, and the database from Docker.

```bash
docker compose up -d --wait db
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium
python -m pytest
```

There are about 160 tests, and they run on every pull request. They never contact the real buoys: readings are made up, and the clock is set by the test. That makes it possible to test a storm on a calm day. The page is tested in a real browser, and the database tests use a real PostgreSQL.

## Tech stack

Python · FastAPI · PostgreSQL · HTML, CSS and JavaScript (no framework) · MapLibre · Docker · pytest · Playwright · GitHub Actions · Vercel · Neon

## What I learned

- **"I don't know" is a good answer.** Showing an old number as if it were current is worse than showing nothing. When a buoy goes silent, the site says "Not reporting" and since when, and shows no waves or wind at all.
- **Averages can hide a storm.** A 30-day chart has to squeeze more than 1,000 readings into about 60 points. Averaging waves and wind would smooth a storm away, so each point shows the highest value instead.
- **You can test a storm on a calm day.** The tests use made-up readings and set the clock themselves. I can check the red warning, a silent buoy or a late update at any time, without waiting for it to happen.
- **Small pull requests are easier to trust.** I built this in about ten small steps, each with its own pull request and checks. When something broke, there was only a little code to look through.

## Built with AI assistance

I built this with Claude as a coding assistant. I chose the problem, the audience, the limits for rough seas, the design and the hosting, and approved the design and the plan before any code was written. Each part was built test-first and merged through its own pull request with automated checks.

## Credits

Buoy data: Marine Institute of Memorial University, through [SmartAtlantic](https://www.smartatlantic.ca/), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). They haven't reviewed this site. Impossible values are removed, and the sea states are worked out here.

Map: [OpenFreeMap](https://openfreemap.org/), © [OpenMapTiles](https://www.openmaptiles.org/), data from [OpenStreetMap](https://www.openstreetmap.org/copyright). Font: Schibsted Grotesk, under the [Open Font License](web/fonts/OFL.txt).

The code is under the [MIT licence](LICENSE).
