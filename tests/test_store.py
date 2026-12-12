from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier

from buoywatch import store
from tests.helpers import NOW, reading

BUOY = "st-johns"
VALUES = {
    "wave_height_m",
    "wave_max_m",
    "wind_speed_ms",
    "wind_gust_ms",
    "air_temp_c",
    "water_temp_c",
}


def stored(conn):
    return conn.execute("SELECT count(*) FROM readings").fetchone()[0]


def at_the_same_time(url, *jobs):
    """Runs each job on its own connection, all starting together."""
    start = Barrier(len(jobs))

    def run(job):
        with store.connect(url) as own_conn:
            start.wait()
            job(own_conn)

    with ThreadPoolExecutor(len(jobs)) as pool:
        for result in [pool.submit(run, job) for job in jobs]:
            result.result()


def test_schema_can_be_applied_twice(conn):
    store.ensure_schema(conn)


def test_two_first_runs_can_create_the_tables_together(conn, database_url):
    conn.execute("DROP TABLE readings, collector_runs")
    at_the_same_time(database_url, *[store.ensure_schema] * 4)
    assert stored(conn) == 0


def test_a_reading_survives_the_round_trip(conn):
    full = reading(
        0, 1.5, 6.0, wave_max_m=2.5, wind_gust_ms=8.0, wind_direction_deg=270.0,
        air_temp_c=-1.5, water_temp_c=3.5,
    )  # fmt: skip
    store.save_readings(conn, BUOY, [full])
    assert store.recent_readings(conn, BUOY) == [full]


def test_storing_twice_leaves_one_row_each(conn):
    readings = [reading(30, 1, 5), reading(0, 2, 6)]
    store.save_readings(conn, BUOY, readings)
    store.save_readings(conn, BUOY, readings)
    assert stored(conn) == 2


def test_a_repeated_time_in_one_answer_leaves_one_row(conn):
    store.save_readings(conn, BUOY, [reading(0, 1, 5), reading(0, 1, 5)])
    assert stored(conn) == 1


def test_a_corrected_reading_replaces_the_old_one(conn):
    store.save_readings(conn, BUOY, [reading(0, 9, 5)])
    corrected = reading(0, 1, None)
    store.save_readings(conn, BUOY, [corrected])
    assert store.recent_readings(conn, BUOY) == [corrected]


def test_overlapping_runs_do_not_crash_or_double_rows(conn, database_url):
    readings = [reading(i, 1, 5) for i in range(50)]
    at_the_same_time(
        database_url,
        lambda c: store.save_readings(c, BUOY, readings),
        lambda c: store.save_readings(c, BUOY, readings[::-1]),
    )
    assert stored(conn) == 50


def test_latest_at(conn):
    assert store.latest_at(conn, BUOY) is None
    store.save_readings(conn, BUOY, [reading(0, 1, 5), reading(60, 1, 5)])
    store.save_readings(conn, "mamka", [reading(-30, 1, 5)])
    assert store.latest_at(conn, BUOY) == NOW


def test_recent_readings_go_back_three_hours_from_the_latest(conn):
    readings = [reading(m + 600, 1, 5) for m in (0, 30, 180, 181)]
    store.save_readings(conn, BUOY, readings)
    store.save_readings(conn, "mamka", [reading(0, 2, 5)])
    assert store.recent_readings(conn, BUOY) == [readings[2], readings[1], readings[0]]


def test_last_success_ignores_failed_checks(conn):
    def check(buoy, hours_ago, ok):
        started = NOW - timedelta(hours=hours_ago)
        error = None if ok else "server error 500"
        store.record_run(conn, buoy, started, started + timedelta(seconds=5), ok, 3, 1, error)

    check(BUOY, 3, True)
    check(BUOY, 2, True)
    check(BUOY, 1, False)
    check("mamka", 1, False)
    assert store.last_success(conn) == {BUOY: NOW - timedelta(hours=2)}


def test_24_hours_returns_every_reading_in_the_window(conn):
    day = 24 * 60
    inside = [reading(day, 1, 5), reading(30, 2, 6), reading(0, 3, 7)]
    store.save_readings(conn, BUOY, [reading(day + 1, 9, 9), *inside, reading(-5, 9, 9)])
    points = store.history(conn, BUOY, "24h", NOW)
    assert [p["time"] for p in points] == [r.measured_at for r in inside]
    assert [p["wave_height_m"] for p in points] == [1, 2, 3]
    assert set(points[0]) == {"time", *VALUES}


def test_groups_keep_the_highest_sea_and_the_average_temperature(conn):
    group = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    early = replace(reading(0, 2.0, 5.0, air_temp_c=1.0), measured_at=group)
    late = replace(
        reading(0, 4.0, 3.0, air_temp_c=3.0), measured_at=group + timedelta(hours=2, minutes=59)
    )
    store.save_readings(conn, BUOY, [early, late])

    points = store.history(conn, BUOY, "7d", NOW)
    by_time = {p["time"]: p for p in points}
    found = by_time[group]
    assert (found["wave_height_m"], found["wind_speed_ms"], found["air_temp_c"]) == (4, 5, 2)
    empty = by_time[group + timedelta(hours=3)]
    assert set(empty) == {"time", *VALUES}
    assert all(empty[name] is None for name in VALUES)
    steps = {b["time"] - a["time"] for a, b in zip(points, points[1:], strict=False)}
    assert steps == {timedelta(hours=3)}


def test_a_silent_buoy_has_only_empty_groups(conn):
    store.save_readings(conn, "mamka", [reading(0, 1, 5)])
    points = store.history(conn, "red-island-shoal", "3d", NOW)
    assert len(points) == 73  # 3 days of hours, plus the hour we are in
    assert all(p[name] is None for p in points for name in VALUES)
