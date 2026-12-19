"""The website's API, which also serves the page itself."""

import logging
import os
import secrets
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, ConfigDict

from buoywatch import store
from buoywatch.collect import run_once
from buoywatch.models import BUOYS, Buoy
from buoywatch.rules import Reporting, reporting, sea_state, updates_late
from buoywatch.sentences import describe

log = logging.getLogger(__name__)

WEB = Path(__file__).parent.parent / "web"
BUOYS_BY_ID = {buoy.id: buoy for buoy in BUOYS}

app = FastAPI(
    title="Buoy Watch NL",
    description="Wind, waves and temperature from ocean buoys around Newfoundland. "
    "Not for navigation or safety decisions.",
)

UtcTime = Annotated[datetime, AfterValidator(lambda t: t.astimezone(UTC))]


class Values(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    wave_height_m: float | None
    wave_max_m: float | None
    wind_speed_ms: float | None
    wind_gust_ms: float | None
    air_temp_c: float | None
    water_temp_c: float | None


class LatestValues(Values):
    wind_direction_deg: float | None


class Point(Values):
    time: UtcTime


class BuoyNow(BaseModel):
    id: str
    name: str
    area: str
    longitude: float
    latitude: float
    reporting: Reporting
    sea_state: Literal["unknown", "settled", "rough", "very_rough"] | None
    headline: str
    sentence: str
    last_reading_at: UtcTime | None
    latest: LatestValues | None


class AllBuoys(BaseModel):
    last_checked_at: UtcTime | None
    updates_late: bool
    buoys: list[BuoyNow]


class History(BaseModel):
    buoy_id: str
    range: str
    start: UtcTime
    end: UtcTime
    group_hours: int | None
    points: list[Point]


def get_now() -> datetime:
    return datetime.now(UTC)


def get_conn() -> Iterator[psycopg.Connection]:
    url = os.environ.get("DATABASE_URL")
    if not url:
        log.error("DATABASE_URL is not set")
        raise psycopg.OperationalError
    with store.connect(url) as conn:
        yield conn


Now = Annotated[datetime, Depends(get_now)]
Conn = Annotated[psycopg.Connection, Depends(get_conn)]


@app.exception_handler(psycopg.Error)
def database_unavailable(request: Request, error: psycopg.Error) -> JSONResponse:
    # Only the kind of error: the full message can contain the database's address.
    log.error("database problem (%s)", type(error).__name__)
    return JSONResponse({"detail": "Readings are unavailable right now."}, status_code=503)


@app.middleware("http")
async def set_caching(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        # Vercel may reuse a good answer for 5 minutes, which spares the database.
        good = request.method == "GET" and response.status_code == 200
        response.headers["Cache-Control"] = "public, s-maxage=300" if good else "no-store"
    return response


@app.get("/api/buoys")
def all_buoys(conn: Conn, now: Now) -> AllBuoys:
    """Current conditions at every buoy."""
    last_success = store.last_success(conn)
    last_checked_at = max(last_success.values(), default=None)
    return AllBuoys(
        last_checked_at=last_checked_at,
        updates_late=updates_late(last_checked_at, now),
        buoys=[_buoy_now(conn, buoy, last_success.get(buoy.id), now) for buoy in BUOYS],
    )


@app.get("/api/buoys/{buoy_id}/readings")
def readings(
    buoy_id: str,
    conn: Conn,
    now: Now,
    range: Literal[tuple(store.RANGES)] = "24h",
) -> History:
    """Readings for the charts. Longer ranges are grouped: the highest waves and wind
    in each group, and the average temperature."""
    if buoy_id not in BUOYS_BY_ID:
        raise HTTPException(404, "No buoy with that id.")
    length, group_hours = store.RANGES[range]
    return History(
        buoy_id=buoy_id,
        range=range,
        start=now - length,
        end=now,
        group_hours=group_hours,
        points=store.history(conn, buoy_id, range, now),
    )


@app.post("/api/collect", include_in_schema=False)
def collect(request: Request) -> dict[str, bool]:
    """One round of the collector. Vercel's timer calls this, as set in vercel.json."""
    secret = os.environ.get("CRON_SECRET")
    given = request.headers.get("Authorization", "")
    # compare_digest takes equally long for every wrong guess, so timing gives no hints.
    if not secret or not secrets.compare_digest(given.encode(), f"Bearer {secret}".encode()):
        raise HTTPException(401, "Only the timer can do this.")
    if not run_once(os.environ["DATABASE_URL"]):
        raise HTTPException(503, "No buoy could be checked.")
    return {"ok": True}


def _buoy_now(
    conn: psycopg.Connection, buoy: Buoy, last_success: datetime | None, now: datetime
) -> BuoyNow:
    recent = store.recent_readings(conn, buoy.id)
    latest = recent[-1] if recent else None
    status = reporting(latest and latest.measured_at, last_success, now)
    # A silent buoy gets no values at all, so the page can't show old ones as new.
    state = sea_state(recent) if status == Reporting.REPORTING else None
    headline, sentence = describe(buoy, status, state, latest, now)
    return BuoyNow(
        id=buoy.id,
        name=buoy.name,
        area=buoy.area,
        longitude=buoy.longitude,
        latitude=buoy.latitude,
        reporting=status,
        sea_state=None if state is None else state.name.lower(),
        headline=headline,
        sentence=sentence,
        last_reading_at=latest and latest.measured_at,
        latest=None if state is None else LatestValues.model_validate(latest),
    )


# Last, because it answers every address the API above doesn't.
app.mount("/", StaticFiles(directory=WEB, html=True))
