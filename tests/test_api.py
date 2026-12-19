import json
import logging
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from buoywatch import store
from buoywatch.api import app, get_now
from tests.helpers import NOW, reading

SEVEN_VALUES = {
    "wave_height_m": 4.5,
    "wave_max_m": 7.0,
    "wind_speed_ms": 18.0,
    "wind_gust_ms": 22.0,
    "wind_direction_deg": 270.0,
    "air_temp_c": -1.0,
    "water_temp_c": 3.0,
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_now, lambda: NOW)
    return TestClient(app)


@pytest.fixture
def api(client, conn, database_url, monkeypatch):
    """The site, connected to the empty test database."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    return client


def checked(conn, buoy_id, hours_ago):
    started = NOW - timedelta(hours=hours_ago)
    store.record_run(conn, buoy_id, started, started, True, 1, 0, None)


def buoys(api):
    answer = api.get("/api/buoys")
    assert answer.status_code == 200
    return {buoy["id"]: buoy for buoy in answer.json()["buoys"]}


def test_a_very_rough_buoy(api, conn):
    store.save_readings(conn, "st-johns", [reading(30, 4.2, 16), reading(0, **{
        "wave": 4.5, "wind": 18.0, "wave_max_m": 7.0, "wind_gust_ms": 22.0,
        "wind_direction_deg": 270.0, "air_temp_c": -1.0, "water_temp_c": 3.0,
    })])  # fmt: skip
    checked(conn, "st-johns", 0)
    assert buoys(api)["st-johns"] == {
        "id": "st-johns",
        "name": "St. John's",
        "area": "Off Cape Spear",
        "longitude": -52.631,
        "latitude": 47.567,
        "reporting": "reporting",
        "sea_state": "very_rough",
        "headline": "Very rough off St. John's",
        "sentence": "Waves are 4.5 m and the wind is 65 km/h, gusting to 79.",
        "last_reading_at": "2026-12-12T04:30:00Z",
        "latest": SEVEN_VALUES,
    }


def test_a_silent_buoy_sends_no_old_values(api, conn):
    store.save_readings(conn, "mamka", [reading(60 * 9, 5, 20), reading(60 * 8, 5, 20)])
    checked(conn, "mamka", 0)
    mamka = buoys(api)["mamka"]
    assert mamka["reporting"] == "not_reporting"
    assert mamka["latest"] is None
    assert mamka["sea_state"] is None
    assert mamka["last_reading_at"] == "2026-12-11T20:30:00Z"


def test_an_empty_database_still_answers(api):
    answer = api.get("/api/buoys").json()
    assert [b["reporting"] for b in answer["buoys"]] == ["delayed"] * 4
    assert [b["last_reading_at"] for b in answer["buoys"]] == [None] * 4
    assert answer["last_checked_at"] is None
    assert answer["updates_late"] is True


def test_last_checked_is_the_newest_successful_check(api, conn):
    checked(conn, "st-johns", 5)
    checked(conn, "mamka", 2)
    answer = api.get("/api/buoys").json()
    assert answer["last_checked_at"] == "2026-12-12T02:30:00Z"
    assert answer["updates_late"] is False


def test_grouped_history(api, conn):
    store.save_readings(conn, "st-johns", [reading(60, 2.0, 5.0), reading(50, 3.0, 4.0)])
    answer = api.get("/api/buoys/st-johns/readings?range=7d").json()
    assert (answer["buoy_id"], answer["range"], answer["group_hours"]) == ("st-johns", "7d", 3)
    assert (answer["start"], answer["end"]) == ("2026-12-05T04:30:00Z", "2026-12-12T04:30:00Z")
    assert answer["points"][-1] == {
        "time": "2026-12-12T03:00:00Z",
        "wave_height_m": 3.0,
        "wave_max_m": None,
        "wind_speed_ms": 5.0,
        "wind_gust_ms": None,
        "air_temp_c": None,
        "water_temp_c": None,
    }


def test_history_is_24_hours_unless_asked(api, conn):
    store.save_readings(conn, "st-johns", [reading(0, 2.0, 5.0)])
    answer = api.get("/api/buoys/st-johns/readings").json()
    assert (answer["range"], answer["group_hours"], len(answer["points"])) == ("24h", None, 1)


def test_unknown_buoy(api):
    answer = api.get("/api/buoys/atlantis/readings")
    assert answer.status_code == 404
    assert answer.json() == {"detail": "No buoy with that id."}


def test_unknown_range_names_the_ones_that_work(api):
    answer = api.get("/api/buoys/st-johns/readings?range=5d")
    assert answer.status_code == 422
    for name in ("24h", "3d", "7d", "30d"):
        assert name in answer.text


@pytest.mark.parametrize("path", ["/api/buoys", "/api/buoys/st-johns/readings"])
def test_database_unreachable(client, monkeypatch, caplog, path):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("DATABASE_URL", "postgresql://someone:secret-word@127.0.0.1:1/nowhere")
    answer = client.get(path)
    assert answer.status_code == 503
    assert answer.json() == {"detail": "Readings are unavailable right now."}
    assert answer.headers["cache-control"] == "no-store"
    for part in ("secret-word", "someone", "127.0.0.1", "nowhere"):
        assert part not in caplog.text


def test_only_good_answers_are_cached(api):
    def cache(path):
        return api.get(path).headers["cache-control"]

    assert cache("/api/buoys") == "public, s-maxage=300"
    assert cache("/api/buoys/st-johns/readings") == "public, s-maxage=300"
    assert cache("/api/buoys/atlantis/readings") == "no-store"
    assert cache("/api/buoys/st-johns/readings?range=5d") == "no-store"


def test_the_page_and_the_docs(client):
    assert "Buoy Watch NL" in client.get("/").text
    assert client.get("/docs").status_code == 200


# --- the address Vercel's timer calls ---

VERCEL = Path(__file__).parent.parent / "vercel.json"
TIMER = json.loads(VERCEL.read_text())["schedules"]["collect"]
SECRET = "made-up-secret-for-tests"


@pytest.fixture
def rounds(monkeypatch):
    """Stands in for the collector, so no test can reach the real buoys."""
    asked = []
    monkeypatch.setattr("buoywatch.api.run_once", lambda url: asked.append(url) or True)
    monkeypatch.setenv("DATABASE_URL", "the-database")
    monkeypatch.setenv("CRON_SECRET", SECRET)
    return asked


def test_the_timer_runs_the_collector(client, rounds):
    answer = client.post(TIMER["path"], headers={"Authorization": f"Bearer {SECRET}"})
    assert answer.status_code == 200
    assert answer.headers["cache-control"] == "no-store"
    assert rounds == ["the-database"]


@pytest.mark.parametrize("given", [None, "", "Bearer ", "Bearer wrong", SECRET, "Bearer é"])
def test_strangers_cannot_run_the_collector(client, rounds, given):
    headers = {} if given is None else {"Authorization": given.encode()}
    assert client.post(TIMER["path"], headers=headers).status_code == 401
    assert rounds == []


@pytest.mark.parametrize("secret", [None, ""])
def test_nobody_can_run_the_collector_when_no_secret_is_set(client, rounds, monkeypatch, secret):
    monkeypatch.delenv("CRON_SECRET")
    if secret is not None:
        monkeypatch.setenv("CRON_SECRET", secret)
    for given in ("Bearer ", "Bearer None"):
        assert client.post(TIMER["path"], headers={"Authorization": given}).status_code == 401
    assert rounds == []


def test_a_failed_round_is_reported_to_the_timer(client, rounds, monkeypatch):
    monkeypatch.setattr("buoywatch.api.run_once", lambda url: False)
    answer = client.post(TIMER["path"], headers={"Authorization": f"Bearer {SECRET}"})
    assert answer.status_code == 503
