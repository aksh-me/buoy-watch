"""Every reading here is made up. These tests never call the real buoy server."""

import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from buoywatch.models import Reading
from buoywatch.source import Fetched, SourceError, fetch, parse
from tests.helpers import NOW

HEADER = (
    "time,wave_ht_sig,wave_ht_max,wind_spd_avg,wind_spd_max,"
    "wind_dir_avg,air_temp_avg,surface_temp_avg\n"
    "UTC,m,m,m s-1,m s-1,degree,degree_C,degree_C\n"
)
GOOD = "2026-12-12T04:00:00Z,1.5,2.5,6.0,8.0,270.0,-1.5,3.5\n"


def rows_with_waves(*values):
    return HEADER + "".join(f"2026-12-12T0{i}:00:00Z,{v},,5,,,,\n" for i, v in enumerate(values))


# --- reading the file ---


def test_a_good_row():
    assert parse(HEADER + GOOD, NOW) == Fetched(
        readings=[
            Reading(
                measured_at=datetime(2026, 12, 12, 4, 0, tzinfo=UTC),
                wave_height_m=1.5,
                wave_max_m=2.5,
                wind_speed_ms=6.0,
                wind_gust_ms=8.0,
                wind_direction_deg=270.0,
                air_temp_c=-1.5,
                water_temp_c=3.5,
            )
        ],
        rows=1,
        rejected=0,
    )


def test_blanks_become_no_value():
    result = parse(rows_with_waves("NaN", ""), NOW)
    assert [r.wave_height_m for r in result.readings] == [None, None]
    assert result.rejected == 0


def test_impossible_values_are_rejected_but_the_row_is_kept():
    result = parse(rows_with_waves("-1", "20.1", "abc"), NOW)
    assert [(r.wave_height_m, r.wind_speed_ms) for r in result.readings] == [(None, 5)] * 3
    assert result.rejected == 3


def test_values_at_the_edge_of_the_range_are_kept():
    result = parse(rows_with_waves("0", "20"), NOW)
    assert [r.wave_height_m for r in result.readings] == [0, 20]
    assert result.rejected == 0


def test_rejected_values_are_logged(caplog):
    caplog.set_level(logging.WARNING)
    parse(rows_with_waves("99"), NOW, "SMA_st_johns")
    for part in ("SMA_st_johns", "2026-12-12T00:00:00Z", "wave_ht_sig", "99"):
        assert part in caplog.text


@pytest.mark.parametrize("time", ["", "yesterday", "2026-12-12T04:00:00"])
def test_rows_with_an_unreadable_time_are_skipped(time):
    result = parse(HEADER + f"{time},1.5,,5,,,,\n" + GOOD, NOW)
    assert (len(result.readings), result.rows, result.rejected) == (1, 2, 1)


@pytest.mark.parametrize("minutes_ahead, kept", [(9, 1), (11, 0)])
def test_rows_from_the_future_are_skipped(minutes_ahead, kept):
    time = (NOW + timedelta(minutes=minutes_ahead)).strftime("%Y-%m-%dT%H:%M:%SZ")
    result = parse(HEADER + f"{time},1.5,,5,,,,\n", NOW)
    assert (len(result.readings), result.rejected) == (kept, 1 - kept)


def test_a_row_of_blanks_is_skipped():
    result = parse(HEADER + "2026-12-12T04:00:00Z,NaN,NaN,NaN,NaN,NaN,NaN,NaN\n", NOW)
    assert result == Fetched(readings=[], rows=1, rejected=0)


@pytest.mark.parametrize(
    "text",
    [
        "<!DOCTYPE html>\n<html><body>Service Unavailable</body></html>\n",
        "",
        (HEADER + GOOD).replace("wave_ht_sig", "wave_height"),
        HEADER + GOOD + "2026-12-12T04:30:00Z,1.5,2.5",  # cut off between values
        HEADER + GOOD + "2026-12-12T04:30:00Z,1.5,2.5,6.0,8.0,270.0,-1.5,3.5",  # or inside one
    ],
    ids=["html page", "empty", "missing column", "cut off", "cut off in the last value"],
)
def test_a_broken_file_is_an_error(text):
    with pytest.raises(SourceError):
        parse(text, NOW)


# --- asking the server ---


class FakeServer:
    """Gives out the prepared answers in order and remembers what was asked."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []
        self.waits = []

    def __call__(self, request):
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def fetch(self, since=NOW - timedelta(hours=48)):
        with httpx.Client(transport=httpx.MockTransport(self)) as client:
            return fetch(client, "SMA_st_johns", since, NOW, sleep=self.waits.append)


def test_asks_for_the_right_data():
    server = FakeServer(httpx.Response(200, text=HEADER + GOOD))
    assert len(server.fetch().readings) == 1
    url = server.requests[0].url
    assert url.host == "www.smartatlantic.ca"
    assert url.path == "/erddap/tabledap/SMA_st_johns.csv"
    columns, _, start = url.raw_path.decode().partition("?")[2].partition("&")
    assert columns == HEADER.splitlines()[0]
    assert start == "time%3E=2026-12-10T04:30:00Z"


def test_long_requests_get_more_time():
    def read_timeout(days):
        server = FakeServer(httpx.Response(200, text=HEADER + GOOD))
        server.fetch(since=NOW - timedelta(days=days))
        return server.requests[0].extensions["timeout"]["read"]

    assert read_timeout(2) == 30
    assert read_timeout(365) == 120


def test_no_matching_results_is_a_successful_check():
    body = 'Error {\n code=404;\n message="Not Found: Your query produced no matching results.";\n}'
    assert FakeServer(httpx.Response(404, text=body)).fetch() == Fetched([], 0, 0)


def test_other_client_errors_fail_at_once():
    server = FakeServer(httpx.Response(404, text="Unknown datasetID"))
    with pytest.raises(SourceError):
        server.fetch()
    assert len(server.requests) == 1


def test_server_errors_are_tried_again_with_growing_waits():
    server = FakeServer(
        httpx.Response(500), httpx.Response(500), httpx.Response(200, text=HEADER + GOOD)
    )
    assert len(server.fetch().readings) == 1
    assert server.waits == [2, 4]


def test_gives_up_after_three_timeouts():
    server = FakeServer(*[httpx.ReadTimeout("too slow")] * 3)
    with pytest.raises(SourceError):
        server.fetch()
    assert len(server.requests) == 3
