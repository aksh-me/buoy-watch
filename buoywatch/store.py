"""Every question we ask the database, and everything we save in it."""

from dataclasses import asdict, fields
from datetime import datetime, timedelta
from importlib.resources import files

import psycopg
from psycopg.rows import class_row, dict_row

from buoywatch.models import Reading
from buoywatch.rules import AGREE_WITHIN

# How far back each chart goes, and how many hours each point covers (None: every reading).
RANGES = {
    "24h": (timedelta(hours=24), None),
    "3d": (timedelta(days=3), 1),
    "7d": (timedelta(days=7), 3),
    "30d": (timedelta(days=30), 12),
}

COLUMNS = [field.name for field in fields(Reading)]

SAVE = f"""
INSERT INTO readings (buoy_id, {", ".join(COLUMNS)})
VALUES (%(buoy)s, {", ".join(f"%({name})s" for name in COLUMNS)})
ON CONFLICT (buoy_id, measured_at) DO UPDATE
SET {", ".join(f"{name} = excluded.{name}" for name in COLUMNS if name != "measured_at")}
"""

# Wind direction is left out: the average of 350 and 10 degrees is not 180.
EVERY_READING = """
SELECT measured_at AS time, wave_height_m, wave_max_m, wind_speed_ms, wind_gust_ms,
       air_temp_c, water_temp_c
FROM readings
WHERE buoy_id = %(buoy)s AND measured_at BETWEEN %(start)s AND %(now)s
ORDER BY measured_at
"""

# The highest sea in each group, so a chart can't hide a rough spell the page warned about.
# Counting groups from a fixed date keeps them in place between page loads.
GROUPED = """
SELECT slot AS time,
       max(r.wave_height_m) AS wave_height_m, max(r.wave_max_m) AS wave_max_m,
       max(r.wind_speed_ms) AS wind_speed_ms, max(r.wind_gust_ms) AS wind_gust_ms,
       avg(r.air_temp_c) AS air_temp_c, avg(r.water_temp_c) AS water_temp_c
FROM generate_series(
         date_bin(%(group)s, %(start)s, '2000-01-01Z'), %(now)s, %(group)s
     ) AS slot
LEFT JOIN readings r
       ON r.buoy_id = %(buoy)s
      AND r.measured_at >= slot AND r.measured_at < slot + %(group)s
      AND r.measured_at <= %(now)s
GROUP BY slot
ORDER BY slot
"""


def connect(url: str) -> psycopg.Connection:
    # Neon shares connections between visitors, which rules out prepared statements.
    return psycopg.connect(url, autocommit=True, connect_timeout=10, prepare_threshold=None)


def ensure_schema(conn: psycopg.Connection) -> None:
    with conn.transaction():
        # One at a time: two runs creating the same table together would crash one of them.
        conn.execute("SELECT pg_advisory_xact_lock(1)")
        conn.execute(files("buoywatch").joinpath("schema.sql").read_text(encoding="utf-8"))


def save_readings(conn: psycopg.Connection, buoy_id: str, readings: list[Reading]) -> None:
    """Stores readings. A time we already have is replaced by the newest version."""
    # Always in time order, so two overlapping runs can't each wait for the other.
    in_order = sorted(readings, key=lambda r: r.measured_at)
    with conn.transaction(), conn.cursor() as cursor:
        cursor.executemany(SAVE, [{"buoy": buoy_id, **asdict(r)} for r in in_order])


def latest_at(conn: psycopg.Connection, buoy_id: str) -> datetime | None:
    query = "SELECT max(measured_at) FROM readings WHERE buoy_id = %s"
    return conn.execute(query, [buoy_id]).fetchone()[0]


def recent_readings(conn: psycopg.Connection, buoy_id: str) -> list[Reading]:
    """The latest reading and those in the 3 hours before it, oldest first."""
    with conn.cursor(row_factory=class_row(Reading)) as cursor:
        return cursor.execute(
            f"""
            SELECT {", ".join(COLUMNS)} FROM readings
            WHERE buoy_id = %(buoy)s AND measured_at >= (
                SELECT max(measured_at) FROM readings WHERE buoy_id = %(buoy)s
            ) - %(within)s
            ORDER BY measured_at
            """,
            {"buoy": buoy_id, "within": AGREE_WITHIN},
        ).fetchall()


def record_run(
    conn: psycopg.Connection,
    buoy_id: str,
    started_at: datetime,
    finished_at: datetime,
    ok: bool,
    rows: int,
    rejected: int,
    error: str | None,
) -> None:
    conn.execute(
        """
        INSERT INTO collector_runs (buoy_id, started_at, finished_at, ok,
                                    rows_received, values_rejected, error)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        [buoy_id, started_at, finished_at, ok, rows, rejected, error],
    )


def last_success(conn: psycopg.Connection) -> dict[str, datetime]:
    """When we last managed to check each buoy."""
    query = "SELECT buoy_id, max(started_at) FROM collector_runs WHERE ok GROUP BY buoy_id"
    return dict(conn.execute(query).fetchall())


def history(
    conn: psycopg.Connection, buoy_id: str, range_name: str, now: datetime
) -> list[dict]:
    """Points for the charts, oldest first. Groups with no readings are there, but empty."""
    length, group_hours = RANGES[range_name]
    values = {"buoy": buoy_id, "start": now - length, "now": now}
    query = EVERY_READING
    if group_hours:
        query = GROUPED
        values["group"] = timedelta(hours=group_hours)
    with conn.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(query, values).fetchall()
