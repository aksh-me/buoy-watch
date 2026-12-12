# Buoy Watch NL Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A free public website that shows live wind, waves and temperature from Newfoundland ocean buoys, keeps the history, and warns when the sea is very rough or a buoy goes quiet.

**Architecture:** One Python package, `buoywatch`. Its collector runs every 30 minutes, fetches CSV from SmartAtlantic and stores readings in PostgreSQL. A FastAPI app reads them and also serves a plain HTML/CSS/JS page. The rules for "rough" and "quiet" are pure functions with no database or web code.

**Tech Stack:** Python, FastAPI, httpx, psycopg 3, PostgreSQL 17, pytest, pytest-playwright, ruff, MapLibre GL, OpenFreeMap, Docker Compose, GitHub Actions, Neon, Vercel.

**Spec:** `docs/superpowers/specs/2026-12-12-buoy-watch-design.md`. Read it with this plan. Where a step says "spec table", copy the values from there.

## Global Constraints

- Python 3.12 in Docker, CI and Vercel. The code must also run on 3.11, which is on Aksh's PC (`requires-python = ">=3.11"`).
- Runtime packages: `fastapi`, `uvicorn`, `httpx`, `psycopg[binary]`, `tzdata` (Windows has no time zone list of its own). Dev packages: `pytest`, `pytest-playwright`, `ruff`. Nothing else without a reason.
- Stored units are m, m/s, degrees and °C, with the unit in the name. Times are stored and sent as UTC. Only sentences and the page use km/h and Newfoundland time.
- Every function that depends on the current time takes `now` as an argument.
- Never commit raw buoy data, keys or `.env`. Test data is hand-written. Tests never call the real buoy server or map server.
- Database tests refuse to run unless the database name ends in `_test`.
- One branch and one pull request per task. No `Co-Authored-By` or "Generated with" lines in commits or pull requests.
- Ask Aksh before creating the GitHub repo, pushing, opening or merging a pull request, or deploying.
- A beginner reads this code. Comments say why, in one line, where the code can't.
- After each pull request, give Aksh a short plain-language walkthrough and 2 or 3 likely interview questions.

## Review Focus

1. **The clocks change** (14 March 2027). Times must stay right on both sides. Test in Task 2.
2. **The server answers 200 with an error page or a cut-off file.** Nothing is stored and the check counts as failed. Test in Task 3.
3. **Two collector runs overlap**, for example the timer and the manual button. Neither crashes and no row is doubled. Test in Task 4.
4. **Someone clicks quickly between buoys on a slow connection.** A late answer for the first buoy must not replace the second buoy's charts. Test in Task 8.
5. **A visitor's computer is in another time zone.** Times are still shown in Newfoundland time. Test in Task 7.

## File Structure

```
buoy-watch/
├─ pyproject.toml            packages, tool settings, Vercel entry point
├─ buoywatch/
│   ├─ models.py             Buoy, BUOYS, Reading
│   ├─ rules.py              rough? settled? quiet?
│   ├─ sentences.py          headline and sentence for a buoy
│   ├─ source.py             fetch and check SmartAtlantic CSV
│   ├─ schema.sql            the two tables
│   ├─ store.py              every database query
│   ├─ collect.py            the collector
│   └─ api.py                FastAPI app, also serves web/
├─ web/
│   ├─ index.html  style.css  fonts/
│   └─ js/ main.js  format.js  chart.js  map.js
├─ tests/
│   ├─ conftest.py           test database, web server for browser tests
│   ├─ helpers.py            reading() builder
│   └─ test_*.py             one per module, plus test_page.py
├─ Dockerfile  compose.yaml  .env.example
└─ .github/workflows/        ci.yml  collect.yml
```

---

### Task 1: Project setup and the roughness rules

**Files:** Create `pyproject.toml`, `buoywatch/__init__.py`, `buoywatch/models.py`, `buoywatch/rules.py`, `tests/helpers.py`, `tests/test_rules.py`, `.github/workflows/ci.yml`

**Interfaces, produces:**
- `models.Buoy(id, dataset, name, area, place, longitude, latitude)`, frozen dataclass. `place` fits after a level: "off St. John's", "at Holyrood", "on the south coast", "at Red Island Shoal".
- `models.BUOYS: tuple[Buoy, ...]`, the four in the spec table, in that order.
- `models.Reading(measured_at: datetime, wave_height_m, wave_max_m, wind_speed_ms, wind_gust_ms, wind_direction_deg, air_temp_c, water_temp_c)`, frozen dataclass, values `float | None`, default `None`.
- `rules.Level(IntEnum)`: `UNKNOWN=0, SETTLED=1, ROUGH=2, VERY_ROUGH=3`
- `rules.Reporting(StrEnum)`: `REPORTING="reporting", NOT_REPORTING="not_reporting", DELAYED="delayed"`
- `rules.ROUGH_WIND_MS = 10.289`, `VERY_ROUGH_WIND_MS = 17.491`, `ROUGH_WAVE_M = 2.5`, `VERY_ROUGH_WAVE_M = 4.0`, `QUIET_AFTER = timedelta(hours=4)`
- `rules.reading_level(reading: Reading) -> Level`
- `rules.sea_state(readings: list[Reading]) -> Level`
- `rules.reporting(latest_at: datetime | None, last_success: datetime | None, now: datetime) -> Reporting`
- `rules.updates_late(last_success: datetime | None, now: datetime) -> bool`
- `tests/helpers.py`: `NOW = datetime(2026, 12, 12, 4, 30, tzinfo=UTC)` and `reading(minutes_ago=0, wave=None, wind=None, **other) -> Reading`

- [ ] **Step 1:** Branch `rules`. Write `pyproject.toml`: the packages above (dev ones in an optional `dev` group), `buoywatch` as the only package with `schema.sql` included, ruff with rules `E, F, I, B`, pytest looking in `tests`. Create a `.venv` and run `pip install -e ".[dev]"`.
- [ ] **Step 2: Failing tests** in `tests/test_rules.py`:

```python
@pytest.mark.parametrize("wave, wind, expected", [
    (2.4, 10.2, Level.SETTLED),
    (2.5, 0.0, Level.ROUGH),
    (0.0, 10.289, Level.ROUGH),
    (3.9, 17.4, Level.ROUGH),
    (4.0, 0.0, Level.VERY_ROUGH),
    (0.0, 17.491, Level.VERY_ROUGH),
    (None, 5.0, Level.UNKNOWN),      # never "settled" without both values
    (1.0, None, Level.UNKNOWN),
    (None, None, Level.UNKNOWN),
    (None, 11.0, Level.ROUGH),       # one value is enough to be rough
])
def test_reading_level(wave, wind, expected):
    assert reading_level(reading(wave=wave, wind=wind)) == expected

def test_one_false_spike_is_ignored():   # real case: St. John's, 2 May 2026
    assert sea_state([reading(60, 1.0, 1.8), reading(30, 1.0, 24.8), reading(0, 1.0, 1.7)]) == Level.SETTLED

def test_one_dip_in_a_storm_does_not_end_it():
    assert sea_state([reading(60, 4.2, 12), reading(30, 4.1, 12), reading(0, 3.9, 12)]) == Level.VERY_ROUGH

def test_two_readings_at_different_levels_agree_on_the_lower():
    assert sea_state([reading(30, 4.5, 5), reading(0, 2.6, 5)]) == Level.ROUGH

def test_only_the_three_hours_before_the_latest_count():
    assert sea_state([reading(240, 5, 5), reading(210, 5, 5), reading(30, 1, 5), reading(0, 1, 5)]) == Level.SETTLED

def test_a_single_reading_counts_by_itself():
    assert sea_state([reading(0, 4.5, 5)]) == Level.VERY_ROUGH

def test_never_settled_when_latest_is_incomplete():
    assert sea_state([reading(60, 1, 5), reading(30, 1, 5), reading(0, 1, None)]) == Level.UNKNOWN

@pytest.mark.parametrize("reading_age_h, check_age_h, expected", [
    (4, 0, Reporting.REPORTING),          # exactly 4 hours is still fine
    (4.1, 0, Reporting.NOT_REPORTING),    # we looked, nothing new
    (9, 6, Reporting.DELAYED),            # our checks stopped, don't blame the buoy
    (9, 4, Reporting.NOT_REPORTING),
    (9, None, Reporting.DELAYED),
    (None, 0, Reporting.NOT_REPORTING),
    (None, None, Reporting.DELAYED),
])
def test_reporting(reading_age_h, check_age_h, expected): ...  # ages become times before NOW

def test_updates_late():
    assert updates_late(None, NOW)
    assert not updates_late(NOW - timedelta(hours=3), NOW)
    assert updates_late(NOW - timedelta(hours=3, minutes=1), NOW)
```

- [ ] **Step 3:** Run `pytest`. Expected: FAIL, modules missing.
- [ ] **Step 4:** Write `models.py` and `rules.py`. `sea_state` finds the latest reading itself (input order doesn't matter), keeps readings within 3 hours of it, and takes the second-highest level.
- [ ] **Step 5:** Run `pytest` and `ruff check .`. Expected: all pass.
- [ ] **Step 6:** Write `ci.yml`, named `tests`: on push to `main` and on pull requests, with Python 3.12, `pip install -e ".[dev]"`, `ruff check .`, `pytest`.
- [ ] **Step 7:** Commit `feat: rules for rough seas and quiet buoys`. With Aksh's OK: create the public repo `aksh-me/buoy-watch`, push `main`, push the branch, open the pull request. Merge on a green check and Aksh's OK. *Every later task ends the same way: commit, push, pull request, walkthrough, merge, each with Aksh's OK.*

### Task 2: Sentences in plain words

**Files:** Create `buoywatch/sentences.py`, `tests/test_sentences.py`

**Interfaces:**
- Consumes: `Buoy`, `Reading`, `Level`, `Reporting`, the limits in `rules`
- Produces: `describe(buoy: Buoy, reporting: Reporting, state: Level, latest: Reading | None, now: datetime) -> tuple[str, str]` (headline, sentence), `local_time(t: datetime, now: datetime) -> str`

Which wave and wind sentence to use depends on the **latest** reading's values. The level in the headline is `state`. Speeds are `round(ms * 3.6)` km/h. Waves have one decimal.

- [ ] **Step 1: Failing tests.** One test per row of the spec's sentence table, asserting the exact headline and sentence, plus these exact sentences:

| Case | Sentence |
|---|---|
| Waves 2.6 m, wind 7 m/s | `Waves are 2.6 m, with wind at 25 km/h.` |
| Wind 15 m/s, waves 1.1 m, no gust value | `Wind is 54 km/h. Waves are 1.1 m.` |
| Wind 15 m/s, gust 19.7, no wave value | `Wind is 54 km/h, gusting to 71. There is no wave reading.` |
| Both missing | `There is no wave or wind reading.` |
| State settled, latest at wind 24.8 m/s, gust 33.2, waves 1.0 | `Wind is 89 km/h, gusting to 120. Waves are 1.0 m. The newest reading is rougher, and we're waiting for the next one to confirm it.` |
| State very rough, latest waves 3.9 m, wind 12 m/s, gust 15 | `Waves are 3.9 m and the wind is 43 km/h, gusting to 54. It has been very rough within the last 3 hours.` |
| Not reporting, no readings stored | headline `Red Island Shoal is not reporting`, sentence `We have no readings from this buoy.` |
| Delayed, no readings stored | headline `Waiting for the first readings from Holyrood`, sentence `We haven't been able to check this buoy yet.` |

```python
def test_local_time():
    now = datetime(2026, 12, 12, 4, 30, tzinfo=UTC)                       # 1:00 a.m. in St. John's
    assert local_time(datetime(2026, 12, 12, 4, 0, tzinfo=UTC), now) == "12:30 a.m."
    assert local_time(datetime(2026, 12, 12, 3, 0, tzinfo=UTC), now) == "11:30 p.m. on 11 December 2026"

def test_local_time_across_the_clock_change():                            # clocks go forward 14 March 2027
    now = datetime(2027, 3, 14, 12, 0, tzinfo=UTC)
    assert local_time(datetime(2027, 3, 14, 5, 0, tzinfo=UTC), now) == "1:30 a.m."
    assert local_time(datetime(2027, 3, 14, 6, 0, tzinfo=UTC), now) == "3:30 a.m."
```

- [ ] **Step 2:** Run `pytest tests/test_sentences.py`. Expected: FAIL.
- [ ] **Step 3:** Write `sentences.py` using `ZoneInfo("America/St_Johns")`. For a silent buoy, the last reading is `at 2:30 a.m.` if it was today in Newfoundland, otherwise `on 23 January 2026`.
- [ ] **Step 4:** Run `pytest` and `ruff check .`. Expected: pass. Commit `feat: plain-language sentences`.

### Task 3: Fetch and check the buoy data

**Files:** Create `buoywatch/source.py`, `tests/test_source.py`

**Interfaces, produces:**
- `class SourceError(Exception)`
- `Fetched(readings: list[Reading], rows: int, rejected: int)`, dataclass. `rejected` counts bad values and rows with a bad time.
- `parse(text: str, now: datetime) -> Fetched`
- `fetch(client: httpx.Client, dataset: str, since: datetime, now: datetime, sleep=time.sleep) -> Fetched`

- [ ] **Step 1: Failing tests for `parse`**, with short hand-written CSV text that has a names line, a units line and 1 to 4 rows:
  - a good row becomes a `Reading` with the right fields and a UTC time; `rows == 1`, `rejected == 0`
  - `NaN` and an empty cell become `None` and are not counted as rejected
  - wave height `-1`, `20.1` and `abc` become `None`, with `rejected == 3`; `0` and `20` are kept
  - a time that can't be read and a time 11 minutes in the future are skipped; 9 minutes in the future is kept
  - a row with all seven values blank is skipped, and not counted as rejected
  - an HTML page, an empty text and a file missing the `wave_ht_sig` column each raise `SourceError`
  - a last line cut off halfway through raises `SourceError`
- [ ] **Step 2: Failing tests for `fetch`**, using `httpx.MockTransport`:
  - the request goes to `/erddap/tabledap/SMA_st_johns.csv`, asks for `time` plus the seven columns, and its raw address contains `time%3E=2026-12-10T04:30:00Z`
  - a 404 containing `Your query produced no matching results` returns `Fetched([], 0, 0)`
  - any other 404 raises `SourceError` after 1 request
  - 500, 500, then 200 succeeds, with `sleep` called with `2` then `4`
  - three timeouts in a row raise `SourceError` after 3 requests
- [ ] **Step 3:** Run `pytest tests/test_source.py`. Expected: FAIL.
- [ ] **Step 4:** Write `source.py` with the standard `csv` module. Put the spec's column names and accepted ranges in one table at the top of the file. Timeout is 30 seconds, or 120 when `since` is more than 7 days ago. Log each rejected value with the dataset, time, column and value.
- [ ] **Step 5:** Run all checks. Expected: pass. Then call `fetch` once by hand against the real server for `SMA_st_johns`, last 48 hours, and print only the number of rows. Expected: around 96. Commit `feat: fetch and check buoy readings`.

### Task 4: The database

**Needs Docker Desktop.** Aksh installs it before this task; walk them through it.

**Files:** Create `buoywatch/schema.sql`, `buoywatch/store.py`, `tests/conftest.py`, `tests/test_store.py`, `compose.yaml` (database only), `.env.example`. Modify `ci.yml`.

**Interfaces, produces:**
- `store.connect(url: str) -> psycopg.Connection`: 10-second connect timeout, `prepare_threshold=None` because Neon's shared connections don't support prepared statements
- `store.ensure_schema(conn) -> None`
- `store.save_readings(conn, buoy_id: str, readings: list[Reading]) -> None`
- `store.latest_at(conn, buoy_id: str) -> datetime | None`
- `store.recent_readings(conn, buoy_id: str) -> list[Reading]`: the latest and everything in the 3 hours before it, oldest first
- `store.record_run(conn, buoy_id, started_at, finished_at, ok: bool, rows: int, rejected: int, error: str | None) -> None`
- `store.last_success(conn) -> dict[str, datetime]`: each buoy's newest successful `started_at`
- `store.RANGES = {"24h": (timedelta(hours=24), None), "3d": (timedelta(days=3), 1), "7d": (timedelta(days=7), 3), "30d": (timedelta(days=30), 12)}`, as length and group hours
- `store.history(conn, buoy_id: str, range_name: str, now: datetime) -> list[dict]`: keys `time` and the six values, without wind direction
- `conftest.py`: fixture `conn`, an empty schema for each test

- [ ] **Step 1:** Write `compose.yaml` with service `db`: `postgres:17`, port 5432, a named volume, a health check, and `schema.sql` mounted into `/docker-entrypoint-initdb.d/`. `.env.example` holds `DATABASE_URL=` and a comment. Run `docker compose up -d --wait db`.
- [ ] **Step 2:** Write `schema.sql` with `CREATE TABLE IF NOT EXISTS` for both tables as in the spec, `timestamptz` for times, and an index on `collector_runs (buoy_id, started_at DESC)`.
- [ ] **Step 3:** Write the `conn` fixture. It reads `TEST_DATABASE_URL` (default `postgresql://postgres:postgres@localhost:5432/buoywatch_test`), stops with a clear message if the name doesn't end in `_test`, creates that database if missing, and empties both tables before each test.
- [ ] **Step 4: Failing tests:**
  - `ensure_schema` can run twice
  - saving the same readings twice leaves one row each; the same time twice in one list leaves one row
  - saving a changed value for a stored time replaces it, including with `None`
  - two connections saving the same 50 readings at the same moment, in threads, both succeed and leave 50 rows
  - `recent_readings` returns readings 0, 30 and 180 minutes before the latest, but not 181
  - `last_success` ignores failed runs
  - `history("24h")` returns every reading in the window and no more
  - `history("7d")`: waves 2.0 and 4.0 in one 3-hour group give 4.0; air 1.0 and 3.0 give 2.0; a group with no readings is present with every value `None`
  - `history` for a buoy with no readings returns only empty groups
- [ ] **Step 5:** Run `pytest tests/test_store.py`. Expected: FAIL.
- [ ] **Step 6:** Write `store.py`. Saving uses `INSERT … ON CONFLICT (buoy_id, measured_at) DO UPDATE`. Grouping is one query, with a fixed origin so groups don't shift between page loads:

```sql
SELECT slot AS time, max(r.wave_height_m) AS wave_height_m, max(r.wave_max_m) AS wave_max_m,
       max(r.wind_speed_ms) AS wind_speed_ms, max(r.wind_gust_ms) AS wind_gust_ms,
       avg(r.air_temp_c) AS air_temp_c, avg(r.water_temp_c) AS water_temp_c
FROM generate_series(date_bin(%(group)s, %(start)s, '2000-01-01Z'), %(now)s, %(group)s) AS slot
LEFT JOIN readings r ON r.buoy_id = %(buoy)s
     AND r.measured_at >= slot AND r.measured_at < slot + %(group)s AND r.measured_at <= %(now)s
GROUP BY slot ORDER BY slot
```

- [ ] **Step 7:** Add a `postgres:17` service and `TEST_DATABASE_URL` to `ci.yml`. Run all checks. Expected: pass. Commit `feat: store readings in PostgreSQL`.

### Task 5: The collector

**Files:** Create `buoywatch/collect.py`, `tests/test_collect.py`, `Dockerfile`, `.dockerignore`. Modify `compose.yaml`.

**Interfaces, produces:**
- `start_time(latest: datetime | None, now: datetime) -> datetime`
- `collect_all(conn, client: httpx.Client, now: datetime) -> bool`: `False` only if every buoy failed
- Commands: `python -m buoywatch.collect` (once; exit code 1 when `collect_all` is `False`) and `python -m buoywatch.collect --every 30` (repeats, in minutes)

- [ ] **Step 1: Failing tests:**

```python
def test_start_time():
    assert start_time(None, NOW) == NOW - timedelta(days=365)
    assert start_time(NOW - timedelta(hours=1), NOW) == NOW - timedelta(hours=48)
    assert start_time(NOW - timedelta(days=9), NOW) == NOW - timedelta(days=9)
```

  With `conn` and a fake buoy server:
  - a normal run stores readings for every buoy and records four successful runs
  - when one buoy's server errors, the other three are stored, that buoy has a failed run with an error message, and the result is `True`
  - when all four fail, the result is `False`
  - the false "no data" 404 is recorded as a successful run with 0 rows
  - an unexpected exception while handling one buoy doesn't stop the next one
- [ ] **Step 2:** Run `pytest tests/test_collect.py`. Expected: FAIL.
- [ ] **Step 3:** Write `collect.py`. It reads `DATABASE_URL`, calls `ensure_schema`, and saves each buoy's readings and run record in one transaction. A failed buoy rolls back, then records its failure. Logs never include the database address. With `--every`, a failed round is logged and the loop continues.
- [ ] **Step 4:** Write the `Dockerfile` (`python:3.12-slim`, installs the package, runs as a non-root user) and add the `collector` service, which starts once `db` is healthy.
- [ ] **Step 5:** Run all checks. Expected: pass. Then run `docker compose up --build collector` against the real server. Expected: four successful runs and about 46,000 rows in `readings`. Run it again: the row count grows only by genuinely new readings. Commit `feat: collector that runs every 30 minutes`.

### Task 6: The API

**Files:** Create `buoywatch/api.py`, `tests/test_api.py`, `web/index.html` (title only for now). Modify `compose.yaml`, `ci.yml`.

**Interfaces, produces:** `buoywatch.api:app` and these answers, which the page relies on:

```
GET /api/buoys
{ "last_checked_at": time|null, "updates_late": bool,
  "buoys": [{ "id", "name", "area", "longitude", "latitude",
              "reporting": "reporting"|"not_reporting"|"delayed",
              "sea_state": "unknown"|"settled"|"rough"|"very_rough"|null,
              "headline", "sentence", "last_reading_at": time|null,
              "latest": { the seven values }|null }] }

GET /api/buoys/{id}/readings?range=7d      (range defaults to 24h)
{ "buoy_id", "range", "start": time, "end": time, "group_hours": 3|null,
  "points": [{ "time", the six values }] }
```

- [ ] **Step 1: Failing tests** with FastAPI's `TestClient`, the test database, and `now` fixed by overriding a small `get_now` dependency:
  - a reporting, very rough buoy has its state, headline and seven values
  - a buoy with an old reading has `latest` and `sea_state` null but still has `last_reading_at`
  - an empty database still answers 200 with four buoys, all `delayed`, and `updates_late` true
  - `last_checked_at` is the newest successful check of any buoy
  - readings for `7d` have `group_hours` 3, and `end` equals `now`
  - unknown buoy: 404 with `No buoy with that id.`; `range=5d`: 422
  - database unreachable: 503 with `Readings are unavailable right now.`, and neither the body nor the log contains the database address
  - good answers have `Cache-Control: public, s-maxage=300`; errors have `no-store`
  - `/` serves the page and `/docs` works
- [ ] **Step 2:** Run `pytest tests/test_api.py`. Expected: FAIL.
- [ ] **Step 3:** Write `api.py`. Open one connection per request. Use typed response models so `/docs` is useful. Mount `web/` at `/` with `StaticFiles(html=True)`, after the API routes.
- [ ] **Step 4:** Add the `web` service on port 8000 with a health check on `/api/buoys`. Add a CI job that runs `docker compose up -d --build --wait db web`, then checks that `/` and `/api/buoys` answer 200. It doesn't start the collector, because checks must never call the real server.
- [ ] **Step 5:** Run all checks, then `docker compose up` and open `http://localhost:8000/docs`. Expected: real readings. Commit `feat: API for current conditions and history`.

### Task 7: The page: headline, table and warnings

**Files:** Create `web/style.css`, `web/js/main.js`, `web/js/format.js`, `web/fonts/`, `tests/test_page.py`. Modify `web/index.html`, `tests/conftest.py`, `ci.yml`.

**Interfaces, produces:**
- `format.js`: `kmh(ms)`, `localTime(iso, now)`, `compass(deg)` (16 points), `LEVELS` (word, icon shape and colour name for each state)
- `main.js`: `state = { buoys, selected, range }`, `select(id)`
- `conftest.py`: fixture `site`, a page whose `/api/*` answers are hand-written JSON the test can change, with every request to another host blocked

The look follows `.superpowers/mockup-station-report.html`, minus the black bar, the "History" link and the "very rough day" button. Use the dataviz and Impeccable skills for the visual work. The font is Schibsted Grotesk, stored in the repo with its licence.

- [ ] **Step 1: Failing browser tests:**
  - St. John's headline, sentence and "Measured 12:30 a.m." show at first, and the table has four rows
  - picking Holyrood by mouse, and by keyboard, changes the headline and marks the row as selected
  - the red bar names every very rough buoy, even when another is selected, and is absent otherwise
  - a missing water temperature shows `No reading`; Red Island Shoal shows `Not reporting` and `Since 23 January 2026`, with no wave or wind number anywhere in its row
  - `updates_late` shows `Our updates are running late. Last checked at …`
  - first load fails: the message and a `Try again` button show, and pressing it when the API is back loads the page
  - a later refresh fails: readings stay, with `Couldn't refresh. These readings are from 12:30 a.m.`
  - with the browser clock moved past 4 hours after the reading, the sea state and numbers are gone
  - with the browser in `Asia/Tokyo`, times are still Newfoundland times
  - at 360 px wide nothing scrolls sideways
  - the footer has the "not for navigation or safety decisions" text and a link to Environment Canada's marine forecast
- [ ] **Step 2:** Run `pytest tests/test_page.py`. Expected: FAIL.
- [ ] **Step 3:** Build the page. Text from the API goes in with `textContent`, never as HTML. Refresh every 5 minutes, only while the tab is visible. Write the "About the data" section with everything the spec lists for it. For the forecast link, find Environment Canada's Newfoundland marine page and check it opens.
- [ ] **Step 4:** Install Chromium in `ci.yml`. Run all checks. Expected: pass. Look at the page at 1280 px and 375 px, show Aksh, and commit `feat: page with current conditions and warnings`.

### Task 8: The charts

**Files:** Create `web/js/chart.js`. Modify `main.js`, `index.html`, `style.css`, `tests/test_page.py`.

**Interfaces, produces:** `drawCharts(container, data, { onPoint })`, where `data` is the readings answer from Task 6. It draws waves, wind and temperature with one shared pointer.

- [ ] **Step 1: Failing browser tests:**
  - three charts show for St. John's, and the note says `Every reading`, `Highest in each hour`, `Highest in each 3 hours` or `Highest in each 12 hours` as the range changes
  - an empty group splits the line in two; in the 24-hour view, so does a pause longer than 2.5 hours
  - pointing at the wave chart shows the same time on all three, with tallest wave and gusts
  - the left and right arrow keys move the pointer when a chart has focus
  - `Show as a table` lists the same values
  - a buoy with no readings in the range says `No readings in this period. The last one was on 23 January 2026.`
  - with Holyrood's answer held back, picking Holyrood then MAMKA shows MAMKA's charts, and they stay when Holyrood's answer arrives
  - at 360 px wide, "Very rough" is fully inside the chart
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Write `chart.js` as SVG, starting from the mockup's `chart` function. Cancel the previous request with an `AbortController` when the buoy or range changes. While new data loads, keep the old chart, faded.
- [ ] **Step 4:** Run all checks. Expected: pass. Look at both widths, and commit `feat: wave, wind and temperature charts`.

### Task 9: The map

**Files:** Create `web/js/map.js`. Modify `main.js`, `style.css`, `tests/test_page.py`.

**Interfaces, produces:** `showMap(container, buoys, selectedId, onSelect)`

- [ ] **Step 1: Failing browser tests:**
  - with the map library blocked, the map area says `The map couldn't load.` and the table and charts still work
  - with a small fake map library, there is one labelled button per buoy, pressing one selects that buoy, and Red Island Shoal's label has no number
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Write `map.js`. Load a pinned MapLibre version with an integrity hash, only when the page needs it. Use OpenFreeMap's `positron` style with the mockup's softened colours and label positions, and hide roads, buildings and place names. Keep the attribution visible. Page scrolling must not zoom the map.
- [ ] **Step 4:** Run all checks. Expected: pass. Look at the real map at both widths, and commit `feat: buoy map`.

### Task 10: Put it online

**Files:** Create `.github/workflows/collect.yml`. Modify `pyproject.toml` if Vercel needs its entry point there.

Aksh creates the accounts and types every secret. Give one dashboard step at a time.

- [ ] **Step 1:** Write `collect.yml`: schedule `13,43 * * * *`, a manual button, one run at a time, a 10-minute limit, `DATABASE_URL` from GitHub's secrets, then `python -m buoywatch.collect`. A last step, which runs even after a failure, calls `gh api -X PUT repos/$GITHUB_REPOSITORY/actions/workflows/collect.yml/enable`, so the workflow needs the `actions: write` permission.
- [ ] **Step 2:** Aksh creates a free Neon project (PostgreSQL 17, the closest region to Vercel's `iad1`) and adds its **pooled** address as `DATABASE_URL` in GitHub's secrets. Merge, then press the manual button. Expected: four successful runs, about 46,000 rows, and the re-enable step succeeds.
- [ ] **Step 3:** Aksh imports the repo in Vercel and adds `DATABASE_URL`. Set `[tool.vercel] entrypoint = "buoywatch.api:app"`. Expected: the page, `/api/buoys` and `/docs` work at the live address, and `web/` files are served. If they aren't, follow Vercel's FastAPI guide for static files.
- [ ] **Step 4:** Check the live site on a phone and a computer. Compare St. John's numbers with SmartAtlantic's own page. Time a first visit after 30 idle minutes and write it down.
- [ ] **Step 5:** After 24 hours, check `collector_runs`. Expected: runs kept arriving by themselves. Write down the longest wait between runs. If it is over 3 hours, talk to Aksh about another timer before going on.

### Task 11: README and interview practice

**Files:** Create `README.md`, `docs/images/`

- [ ] **Step 1:** Write the README in the style of `groupy/README.md`: checks badge, live link, the "not for navigation" note, screenshot, why, features, how it works with a Mermaid diagram, the problems in the real data and how each is handled, why two readings must agree (156 warnings down to 53, the 2 May spike), limits, run it with Docker, tests, tech stack, what I learned, data credit and licence, built with AI assistance. Limits include: the timer can run late; how to switch it back on by hand; a confirmed storm shows one reading later; Neon's free hours could run out if the site gets very busy.
- [ ] **Step 2:** Aksh writes "Why I built it" and "What I learned" in their own words. Help with edits only.
- [ ] **Step 3:** Aksh follows the README on their own PC from a fresh clone. Fix whatever trips them up.
- [ ] **Step 4:** Aksh makes one change by hand, for example a new chart range or a changed sentence, with its own test and pull request.
- [ ] **Step 5:** With Aksh's OK, fill in the repo's About section, live link and topics. Run a 10-question practice interview, one question at a time.
