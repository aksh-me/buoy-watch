"""Fetches readings from SmartAtlantic and checks them before anything is stored."""

import csv
import io
import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx

from buoywatch.models import Reading

log = logging.getLogger(__name__)

BASE_URL = "https://www.smartatlantic.ca/erddap/tabledap"

# Their column -> our name, lowest and highest value we accept.
# The ranges are wide on purpose: they only catch impossible values.
COLUMNS = {
    "wave_ht_sig": ("wave_height_m", 0, 20),
    "wave_ht_max": ("wave_max_m", 0, 35),
    "wind_spd_avg": ("wind_speed_ms", 0, 75),
    "wind_spd_max": ("wind_gust_ms", 0, 100),
    "wind_dir_avg": ("wind_direction_deg", 0, 360),
    "air_temp_avg": ("air_temp_c", -40, 40),
    "surface_temp_avg": ("water_temp_c", -3, 30),
}

FUTURE_ALLOWED = timedelta(minutes=10)  # the buoy's clock may run slightly fast
WAITS = (2, 4)  # seconds before the second and third try


class SourceError(Exception):
    """The buoy server didn't give us data we can use."""


@dataclass
class Fetched:
    readings: list[Reading]
    rows: int
    rejected: int  # impossible values, plus rows with an unusable time


def fetch(
    client: httpx.Client,
    dataset: str,
    since: datetime,
    now: datetime,
    sleep: Callable[[float], None] = time.sleep,
) -> Fetched:
    columns = ",".join(["time", *COLUMNS])
    start = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    url = f"{BASE_URL}/{dataset}.csv?{columns}&time%3E={start}"
    timeout = 120 if now - since > timedelta(days=7) else 30

    for wait in (*WAITS, None):
        try:
            response = client.get(url, timeout=timeout)
            if response.status_code < 500:
                break
            problem = f"server error {response.status_code}"
        except httpx.RequestError as error:
            problem = type(error).__name__
        if wait is None:
            raise SourceError(f"{dataset}: {problem}, after {len(WAITS) + 1} tries")
        sleep(wait)

    if response.status_code == 404 and "no matching results" in response.text:
        return Fetched([], 0, 0)  # we asked properly, there is just nothing new
    if response.status_code != 200:
        raise SourceError(f"{dataset}: unexpected answer {response.status_code}")
    return parse(response.text, now, dataset)


def parse(text: str, now: datetime, dataset: str = "") -> Fetched:
    lines = list(csv.reader(io.StringIO(text)))
    if len(lines) < 2 or not {"time", *COLUMNS} <= set(lines[0]):
        raise SourceError(f"{dataset}: the answer isn't the table we asked for")
    header, _units, *rows = lines
    # A complete file ends with a new line, so this also spots a cut inside the last value.
    if not text.endswith("\n") or any(len(row) != len(header) for row in rows):
        raise SourceError(f"{dataset}: the file is cut off")

    readings = []
    rejected = 0
    for row in rows:
        raw = dict(zip(header, row, strict=True))
        measured_at = _time(raw["time"])
        if measured_at is None or measured_at > now + FUTURE_ALLOWED:
            log.warning("%s: skipped a row with time %r", dataset, raw["time"])
            rejected += 1
            continue

        values = {}
        for column, (name, low, high) in COLUMNS.items():
            if raw[column] in ("", "NaN"):
                continue
            value = _number(raw[column])
            if low <= value <= high:
                values[name] = value
            else:
                log.warning("%s %s: rejected %s %r", dataset, raw["time"], column, raw[column])
                rejected += 1
        if values:
            readings.append(Reading(measured_at, **values))
    return Fetched(readings, len(rows), rejected)


def _time(text: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def _number(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        return math.nan  # never inside a range, so the caller rejects it
