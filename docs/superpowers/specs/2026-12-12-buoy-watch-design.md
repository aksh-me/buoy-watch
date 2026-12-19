# Buoy Watch NL: design

Status: approved by Aksh on 2026-12-12.
Name: **Buoy Watch NL**. Repo and folder: `buoy-watch`.

## Why we're building it

Aksh is an MSc Computer Science student in St. John's, NL, looking for a local tech internship. This is the third finished portfolio project, after `fraud-detector` (Python machine learning) and `groupy` (Next.js and Supabase). It should teach new skills (a Python backend, a data pipeline, time-series data, Docker) and speak to local companies that work with ocean and sensor data, such as Kraken Robotics and Mysa.

Aksh is a beginner and must be able to explain every part in an interview. When two designs both work, the simpler one wins.

## What it is

A public website showing wind, waves and temperature from real ocean buoys around Newfoundland. It keeps the history and warns when the sea is very rough or a buoy goes quiet.

**For:** curious locals. Boaters and others may get their own page later. Readings are stored in their original units, so that would be a new page, not a rebuild.

### Goals

1. Someone with no sea knowledge understands current conditions within five seconds.
2. The site never shows missing, old or broken data as if it were good.
3. The whole project runs locally with one Docker command.
4. The live site is free to run and opens without a long wait.

### Not in this version

Wave forecasts, accounts, email or text alerts, a boater page, a separate History page, ocean currents, air pressure, wave period, water levels, French, dark mode.

### What would make it a failure

- Someone could take it as safety advice.
- It says "Settled" when it doesn't know.
- It looks generic. Aksh rejected three earlier looks for this.
- Aksh can't explain it.

## Decisions Aksh made

| Question | Decision |
|---|---|
| Audience | Curious locals now, others later |
| Look | Mockup "E. Station report", then simpler charts |
| Rough | Wind 20 knots or more, **or** waves 2.5 m or more. Shown as a label |
| Very rough | Wind 34 knots or more, **or** waves 4 m or more. Shown as a label and a red bar at the top |
| Hosting | Vercel for the page and API, Neon for the database, GitHub Actions as the timer |

Aksh said "yes, next step" to a summary that included: quiet after 4 hours, 12 months of starting history, ranges of 24 hours / 3 / 7 / 30 days, bad-data handling, and warnings only on the page.

## Approaches considered

1. **Vercel + Neon + GitHub Actions (picked).** Free, and no one-minute wake-up for visitors. Docker runs everything locally and in automated checks, but is not what serves the live site.
2. **Render running our Docker image + Neon + GitHub Actions.** Free, and the container is the live site, but the first visitor after 15 quiet minutes waits about a minute.
3. **One rented server running Docker Compose.** Closest to real company setups, but costs money every month and needs upkeep.

Saving readings as files in the repo, with no database or API, was ruled out: it skips the skills this project is for.

## How it fits together

```
SmartAtlantic ERDDAP (buoy data, CSV over HTTPS)
        │  every 30 minutes
        ▼
Collector (Python, run by GitHub Actions) ──► PostgreSQL (Neon)
                                                   │
                                                   ▼
Visitor's browser ◄── page (HTML/CSS/JS) ◄── FastAPI (Vercel)
```

Locally, Docker Compose runs the same three parts: PostgreSQL, the collector on a loop, and FastAPI serving the page and API.

## Where the data comes from

SmartAtlantic's public ERDDAP server, no key needed. Base address: `https://www.smartatlantic.ca/erddap/tabledap/<dataset>.csv?<columns>&time>=<start>` (encode `>` as `%3E`). Line 1 is column names, line 2 is units, blanks are `NaN`, times are UTC.

| Id | Dataset | Name shown | Area shown | Longitude, latitude | Reports every |
|---|---|---|---|---|---|
| `st-johns` | `SMA_st_johns` | St. John's | Off Cape Spear | -52.631, 47.567 | 30 min |
| `holyrood` | `SMA_Holyrood_Buoy2` | Holyrood | Conception Bay | -53.108, 47.462 | 60 min |
| `mamka` | `SMA_MAMKA_Buoy` | MAMKA | South coast | -56.112, 47.594 | 30 min |
| `red-island-shoal` | `SMA_red_island_shoal` | Red Island Shoal | Placentia Bay | -54.122, 47.318 | silent since 2026-01-23 08:57 UTC |

All four list the licence CC BY 4.0, institution Marine Institute, and have the same columns we need. `SMA_red_island_shoal_burnin` must **not** be used: its owner describes it as a test dataset of junk data.

Red Island Shoal gets no special code. It goes through the same steps as the rest, shows as "Not reporting" because it is, and comes back by itself if the buoy does.

| Source column | Stored as | Unit | Accepted range |
|---|---|---|---|
| `wave_ht_sig` | `wave_height_m` | m | 0 to 20 |
| `wave_ht_max` | `wave_max_m` | m | 0 to 35 |
| `wind_spd_avg` | `wind_speed_ms` | m/s | 0 to 75 |
| `wind_spd_max` | `wind_gust_ms` | m/s | 0 to 100 |
| `wind_dir_avg` | `wind_direction_deg` | degrees the wind comes from | 0 to 360 |
| `air_temp_avg` | `air_temp_c` | °C | -40 to 40 |
| `surface_temp_avg` | `water_temp_c` | °C | -3 to 30 |

The ranges are deliberately wide. They catch impossible values only. Values that are possible but wrong get past them, and the "two readings must agree" rule below deals with those.

### Things the source really does

- **Says "no data" when there is some.** The server's own record of the newest reading can be hours behind, and asking only for readings after that gets a 404 with "Your query produced no matching results". Asking for a longer period works.
- **Repeats readings.** Holyrood sent 124 timestamps more than once in a year, always identical.
- **Leaves sensors blank.** Holyrood's water temperature has been blank since October 2023.
- **Sends false spikes.** On 2 May 2026, wind at St. John's read 1.8, then 24.8, then 1.7 m/s, half an hour apart. One reading like that would wrongly switch on the red warning. It happened there twice in a year.
- **Pauses.** The longest gap on the three live buoys in the past year was 3 hours.

## The collector

Each run does this for every buoy, separately, so one failure doesn't stop the others:

1. **Choose the start time.** 48 hours ago, or the newest stored reading if that is older. If nothing is stored, 12 months ago. So the first run loads the history and a run after a long outage fills the gap, with no extra code.
2. **Fetch.** 30-second timeout (longer for the first load). On a timeout or server error, try 3 times in total with growing waits. A 404 saying "no matching results" is a successful check that found nothing. Any other 4xx is a failure.
3. **Read and check.** `NaN` becomes "no value". A value that isn't a number or is outside its range also becomes "no value" and is counted and logged. A row with an unreadable time, or a time more than 10 minutes in the future, is skipped and logged. A row with no usable values at all is skipped, so a buoy sending only blanks counts as not reporting.
4. **Store.** One row per buoy and time. If that time is already stored, the newest version replaces it, which covers both repeats and corrections.
5. **Record the check:** buoy, start, finish, success or failure, rows received, values rejected, error message.

The run exits with an error only if **every** buoy failed, so one flaky response doesn't mark the repo as broken.

The database tables are created by one `schema.sql` that is safe to run repeatedly. The collector runs it first.

## The database

- **`readings`**: `buoy_id`, `measured_at` (time with time zone) and the seven values above, all allowed to be empty. Primary key: (`buoy_id`, `measured_at`).
- **`collector_runs`**: one row per buoy per check, as in step 5.

Readings are kept forever. That is about 45,000 rows a year, far below Neon's 1 GB. Buoy names and positions live in the Python code, because they change only when we change them.

## Working out the state of a buoy

These rules live in one small Python module with no database or web code, and take the current time as an input so tests can fix it.

**The level of one reading** uses average wind (not gusts) and typical wave height (not the tallest wave). Comparisons are in m/s: 20 knots = 10.289, 34 knots = 17.491.

| Level | Rule |
|---|---|
| Very rough | either value reaches its very rough limit |
| Rough | either value reaches its rough limit |
| Settled | **both** values are known and below the rough limits |
| Unknown | one or both are missing, and nothing known reaches a limit |

**The sea state shown: two readings must agree.** Look at the readings from the 3 hours up to the latest one. The sea state is the highest level that at least two of them reached. From highest to lowest, the levels are very rough, rough, settled, unknown. If there is only one reading in that time, use its level. If nothing rough is agreed, show settled only when the latest reading itself is settled, otherwise unknown. So we never say "Settled" without both values, or beside one rough reading that isn't confirmed yet. That last case has the headline "Possibly rough off St. John's". (Changed after the final review: the first version said "Settled" there.)

This does two jobs. A single false spike can't raise the warning, and the warning doesn't vanish because one reading dipped just under the limit. Over the past year at St. John's, it cuts the number of times the red bar appears from 156 to 53. The cost is that a real storm is confirmed one reading later: 30 minutes, or an hour at Holyrood.

When the latest reading is at a higher level than the state shown, the sentence adds: "The newest reading is rougher, and we're waiting for the next one to confirm it." When it is lower, the sentence adds: "It has been very rough within the last 3 hours." (or "rough").

**Is it reporting?**

- **Reporting:** the latest reading is at most 4 hours old.
- **Not reporting:** a successful check happened more than 4 hours after the latest reading. We looked, and there was nothing new.
- **Updates delayed:** the latest reading is over 4 hours old, but our last successful check was not more than 4 hours after it. The fault may be ours, so we don't blame the buoy.

If a buoy has no stored readings at all, it is **not reporting** when we have checked successfully ("We have no readings from this buoy") and **updates delayed** when we haven't ("Waiting for the first readings from Holyrood"). This can really happen to Red Island Shoal on a fresh install after January 2027.

Only a reporting buoy gets a sea state, a red warning or current values. For any other buoy the API sends no current values, only the time of its last reading, so the page can't show old numbers as if they were new. The table then says "Since 23 January 2026" or "Last reading 2:30 a.m.", and the map label shows the name with no number. If no buoy has had a successful check in 3 hours, the page also shows a notice: "Our updates are running late. Last checked at …".

**Sentences** are built from these rules, never written by hand, and come from the API so they can be tested. Examples:

| Case | Headline | Sentence |
|---|---|---|
| Settled | Settled at Holyrood | Waves are 0.9 m and the wind is 8 km/h. |
| Rough, waves only | Rough off St. John's | Waves are 3.7 m, even though the wind is only 11 km/h. ("even though … only" when wind is under 20 km/h; otherwise "with wind at 25 km/h") |
| Rough, wind only | Rough on the south coast | Wind is 54 km/h, gusting to 71. Waves are 1.1 m. |
| Very rough, both | Very rough off St. John's | Waves are 8.5 m and the wind is 64 km/h, gusting to 79. |
| Unknown, newest reading rough | Possibly rough at Holyrood | Waves are 2.6 m. There is no wind reading. The newest reading is rougher, and we're waiting for the next one to confirm it. |
| Unknown | No full reading from Holyrood | Waves are 0.9 m. There is no wind reading. |
| Not reporting | Red Island Shoal has stopped reporting | The last reading came in on 23 January 2026, so conditions there are unknown. |
| Updates delayed | Waiting for new readings from St. John's | The last reading we have is from 2:30 a.m. |

Times from an earlier day always include the date.

## The API

| Address | Returns |
|---|---|
| `GET /api/buoys` | Every buoy: id, name, area, position, reporting state, sea state, headline, sentence, latest values, and the time of the latest reading. Also the time of the last successful check and whether updates are late |
| `GET /api/buoys/{id}/readings?range=7d` | Points for the charts. `range` is `24h`, `3d`, `7d` or `30d` |

- Values use the stored units, with the unit in the field name. Times are UTC. The page converts to km/h and Newfoundland time.
- An unknown buoy is a 404. An unknown range is rejected with a clear message. If the database can't be reached, the answer is a 503 with a plain message and no internal details.
- Ranges end now, not at the last reading, so a silent buoy shows an empty end.
- `24h` returns every reading. `3d` returns 1-hour groups, `7d` 3-hour groups and `30d` 12-hour groups, worked out by PostgreSQL. Each group has the **highest** typical wave height, average wind, tallest wave and gust, and the **average** air and water temperature. Using the highest means a chart can't hide a very rough spell that the red bar showed. Groups with no readings come back empty. Wind direction is left out, because averaging angles gives wrong answers.
- The API is public and read-only, and all database values are passed as parameters. Responses may be cached by Vercel for 5 minutes, which also protects Neon's free hours.
- FastAPI's automatic docs at `/docs` stay on, since they make a good demo.

## The page

One page, following the approved mockup (`.superpowers/mockup-station-report.html`, kept only on Aksh's PC because it holds real readings). From top to bottom:

1. **Header:** name, links to "Conditions" and "About the data" (a section on the same page), and "Measured 12:30 a.m.", the time of the selected buoy's latest reading. That is never the time we last checked, which would make an old reading look fresh.
2. **Red bar**, only when a reporting buoy is very rough. It names every such buoy, whichever one is selected.
3. **Headline and sentence** for the selected buoy. St. John's is selected at first.
4. **Table** of all buoys: name, area, sea state, waves, wind with a direction arrow, water temperature. Picking a row selects that buoy.
5. **Map** with a label for each buoy. Picking a label selects that buoy.
6. **Charts** for the selected buoy: waves, wind, temperature, sharing one time range and one pointer.
7. **About the data:** what the limits are and why, what each state means, the credit to the Marine Institute and SmartAtlantic with a link to the licence, and a note that we check and group the values ourselves.
8. **Footer:** not for navigation or safety decisions, with a link to Environment Canada's marine forecast.

**Charts**, as Aksh asked for after finding the first version cluttered: one line per chart (two for temperature), no numbers down the side, "Rough" and "Very rough" lines labelled to the right of the plot, and a small note such as "Highest in each 3 hours". The line ends in a dot at the latest reading. Pointing at a chart shows the time and values on all three, including tallest wave or gusts. A gap in the data is a gap in the line. The numbers in the sentence and table are always the latest real reading.

**States:** while loading, the layout stays still. If the first load fails, the page says it can't load readings and offers "Try again". If a later refresh fails, the readings stay on screen with "Couldn't refresh. These readings are from 12:30 a.m.", and once a reading passes 4 hours old the page removes its sea state and numbers by itself. If the map fails, everything else still works. A missing value says "No reading". A buoy with nothing in the chosen range says so and gives its last reading's date. The page refreshes its data every 5 minutes while it is open.

**Accessibility:** works by keyboard, sea state is never shown by colour alone (each has its own shape and word), text contrast is at least 4.5 to 1, reduced-motion settings are respected, and each chart's data can be opened as a table. It must work from 360 px wide, and the label clipping seen in the phone mockup must be fixed.

Plain HTML, CSS and JavaScript with no build step. Charts are drawn as SVG by our own code, as in the mockup. The map uses MapLibre with OpenFreeMap, which is free, needs no key and requires attribution. Roads, buildings and place names are hidden and the colours softened, as in the current mockup. The first mockup's sea-floor map was dropped because we couldn't confirm its terms allow it.

## Running it

**Locally:** `docker compose up` starts PostgreSQL, the collector (once at the start, then every 30 minutes) and the site at `http://localhost:8000`. No accounts or keys. The first start loads 12 months of history.

**Live:**
- **Vercel's timer, collector (added 19 December 2026):** every 30 minutes, set in `vercel.json`. It calls `POST /api/collect`, which needs the secret `CRON_SECRET`. GitHub's timer ran only 19 times in a week, so it is now the backup.
- **GitHub Actions, collector:** every 30 minutes, away from the top of the hour, plus a manual button. Only one run at a time. GitHub switches off timers in public repos after 60 days without activity, so the workflow also re-enables itself through GitHub's API. We can't wait 60 days to see that work, so the proof during the build is that the call succeeds. The README also says how to switch it back on by hand, and the site's "running late" notice shows visitors if it ever stops.
- **GitHub Actions, checks:** on every pull request: style check, all tests against a real PostgreSQL, and building and starting the Docker setup.
- **Vercel** redeploys on every merge to `main`.
- **Secrets:** the database address, as `DATABASE_URL`, kept in GitHub's and Vercel's settings, and the timer's key, as `CRON_SECRET`, in Vercel's. Aksh types them there. The repo has an `.env.example` with no real values.

## Testing

Test-first for all Python code.

- **Rules:** exact limits, just below them, missing values, a false spike, a one-reading dip in a storm, a buoy with no readings, every reporting state, every sentence.
- **Collector:** a fake server covering good data, `NaN`, rubbish values, repeats, corrections, the false "no data" 404, timeouts and one failing buoy. Test data is small and hand-written, because raw data must never be committed.
- **Database and API:** against a real PostgreSQL. Storing twice gives one row; groups average correctly; gaps stay empty.
- **Page:** a few real-browser tests for loading, switching buoys, the red bar, a silent buoy, a failed first load and a failed refresh.

Tests never call the real buoy server.

## Constraints

- New folder and Git repository under `D:\LinkedIN Projects\`. Don't change the other projects.
- Branches and pull requests for all work. Ask Aksh before creating the GitHub repo, pushing, opening or merging a pull request, or deploying.
- No "Co-Authored-By: Claude" or "Generated with Claude Code" lines anywhere.
- Never commit keys, raw data or personal data. Never print `.env` values.
- Free hosting only.
- Aksh's PC runs Windows 11 with Python 3.11 and Node 24. Docker and WSL are not installed. Aksh installs Docker Desktop early in the build, since local database tests need it.
- Pull requests should be small enough for Aksh to read in one sitting, each followed by a short plain-language walkthrough.

## Done means

- A public GitHub repo with passing tests and checks, work visible in pull requests, and the About section filled in.
- A live link showing real readings, with the collector running by itself for at least 24 hours.
- `docker compose up` works on Aksh's PC.
- A README in the style of the `groupy` and `fraud-detector` ones, with screenshots, a diagram, limits, what was learned and how AI was used.
- Aksh has changed one thing by hand and can answer interview questions about it.

## Left to the builder

File layout, Python libraries (apart from FastAPI), Python version (it must work on Vercel and match in Docker and the checks), exact colours and fonts (start from the mockup), how the page is served locally versus on Vercel, log wording, and how the work is split into pull requests.
