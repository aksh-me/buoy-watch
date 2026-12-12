"""A pretend buoy server and a real database."""

import logging
from datetime import timedelta

import httpx
import pytest

from buoywatch import store
from buoywatch.collect import collect_all, main, run_once, start_time
from buoywatch.models import BUOYS
from tests.helpers import NOW
from tests.test_source import GOOD, HEADER

NO_DATA = httpx.Response(404, text="Not Found: Your query produced no matching results.")
BAD_REQUEST = httpx.Response(400, text="Bad request")
UNREACHABLE = "postgresql://someone:secret-word@127.0.0.1:1/nowhere"


def collect(conn, answers=None):
    """One round. Buoys not named in `answers` send one good reading."""
    asked = {}

    def server(request):
        dataset = request.url.path.split("/")[-1].removesuffix(".csv")
        asked[dataset] = str(request.url)
        answer = (answers or {}).get(dataset, httpx.Response(200, text=HEADER + GOOD))
        if isinstance(answer, Exception):
            raise answer
        return answer

    with httpx.Client(transport=httpx.MockTransport(server)) as client:
        return collect_all(conn, client, NOW), asked


def runs(conn):
    rows = conn.execute("SELECT buoy_id, ok, rows_received, error FROM collector_runs").fetchall()
    return {buoy: (ok, received, error) for buoy, ok, received, error in rows}


def buoys_with_readings(conn):
    return {row[0] for row in conn.execute("SELECT buoy_id FROM readings")}


def test_start_time():
    assert start_time(None, NOW) == NOW - timedelta(days=365)
    assert start_time(NOW - timedelta(hours=1), NOW) == NOW - timedelta(hours=48)
    assert start_time(NOW - timedelta(days=9), NOW) == NOW - timedelta(days=9)


def test_a_normal_round(conn):
    worked, _ = collect(conn)
    assert worked
    assert buoys_with_readings(conn) == {buoy.id for buoy in BUOYS}
    assert runs(conn) == {buoy.id: (True, 1, None) for buoy in BUOYS}
    started, finished = conn.execute(
        "SELECT started_at, finished_at FROM collector_runs LIMIT 1"
    ).fetchone()
    assert started == NOW
    assert NOW <= finished < NOW + timedelta(minutes=1)


def test_the_first_round_asks_for_a_year_and_the_next_for_two_days(conn):
    _, asked = collect(conn)
    assert asked["SMA_st_johns"].endswith("time%3E=2025-12-12T04:30:00Z")
    _, asked = collect(conn)
    assert asked["SMA_st_johns"].endswith("time%3E=2026-12-10T04:30:00Z")


def test_one_failing_buoy_does_not_stop_the_others(conn):
    worked, _ = collect(conn, {"SMA_st_johns": BAD_REQUEST})
    assert worked
    assert buoys_with_readings(conn) == {"holyrood", "mamka", "red-island-shoal"}
    ok, received, error = runs(conn)["st-johns"]
    assert (ok, received) == (False, 0)
    assert "400" in error


def test_an_unexpected_error_does_not_stop_the_others(conn):
    worked, _ = collect(conn, {"SMA_st_johns": RuntimeError("surprise")})
    assert worked
    assert buoys_with_readings(conn) == {"holyrood", "mamka", "red-island-shoal"}
    assert runs(conn)["st-johns"][0] is False


def test_the_round_fails_only_when_every_buoy_fails(conn):
    worked, _ = collect(conn, {buoy.dataset: BAD_REQUEST for buoy in BUOYS})
    assert not worked
    assert store.last_success(conn) == {}


def test_nothing_new_is_a_successful_check(conn):
    worked, _ = collect(conn, {buoy.dataset: NO_DATA for buoy in BUOYS})
    assert worked
    assert runs(conn) == {buoy.id: (True, 0, None) for buoy in BUOYS}


def test_the_database_address_is_never_logged(caplog):
    caplog.set_level(logging.DEBUG)
    assert run_once(UNREACHABLE) is False
    assert "database" in caplog.text
    for part in ("secret-word", "someone", "127.0.0.1", "nowhere"):
        assert part not in caplog.text


def test_a_single_failed_round_exits_with_an_error(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE)
    with pytest.raises(SystemExit) as stopped:
        main([])
    assert stopped.value.code == 1


def test_missing_database_address_is_explained(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match="DATABASE_URL"):
        main([])


def test_repeating_carries_on_after_a_failed_round(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE)
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            raise KeyboardInterrupt  # what Ctrl+C does

    with pytest.raises(KeyboardInterrupt):
        main(["--every", "30"], sleep=sleep)
    assert waits == [1800, 1800]
