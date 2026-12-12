from datetime import UTC, datetime

import pytest

from buoywatch.models import BUOYS, Reading
from buoywatch.rules import Level, Reporting
from buoywatch.sentences import describe, local_time
from tests.helpers import NOW, reading

ST_JOHNS, HOLYROOD, MAMKA, RED_ISLAND = BUOYS


@pytest.mark.parametrize(
    "buoy, state, values, headline, sentence",
    [
        (
            HOLYROOD,
            Level.SETTLED,
            {"wave": 0.9, "wind": 2.2, "wind_gust_ms": 4.0},
            "Settled at Holyrood",
            "Waves are 0.9 m and the wind is 8 km/h.",
        ),
        (
            ST_JOHNS,
            Level.ROUGH,
            {"wave": 3.7, "wind": 3.0, "wind_gust_ms": 4.0},
            "Rough off St. John's",
            "Waves are 3.7 m, even though the wind is only 11 km/h.",
        ),
        (
            ST_JOHNS,
            Level.ROUGH,
            {"wave": 2.6, "wind": 7},
            "Rough off St. John's",
            "Waves are 2.6 m, with wind at 25 km/h.",
        ),
        (
            MAMKA,
            Level.ROUGH,
            {"wave": 1.1, "wind": 15, "wind_gust_ms": 19.7},
            "Rough on the south coast",
            "Wind is 54 km/h, gusting to 71. Waves are 1.1 m.",
        ),
        (
            MAMKA,
            Level.ROUGH,
            {"wave": 1.1, "wind": 15},
            "Rough on the south coast",
            "Wind is 54 km/h. Waves are 1.1 m.",
        ),
        (
            MAMKA,
            Level.ROUGH,
            {"wave": None, "wind": 15, "wind_gust_ms": 19.7},
            "Rough on the south coast",
            "Wind is 54 km/h, gusting to 71. There is no wave reading.",
        ),
        (
            ST_JOHNS,
            Level.VERY_ROUGH,
            {"wave": 8.5, "wind": 17.8, "wind_gust_ms": 22},
            "Very rough off St. John's",
            "Waves are 8.5 m and the wind is 64 km/h, gusting to 79.",
        ),
        (
            HOLYROOD,
            Level.UNKNOWN,
            {"wave": 0.9, "wind": None},
            "No full reading from Holyrood",
            "Waves are 0.9 m. There is no wind reading.",
        ),
        (
            HOLYROOD,
            Level.UNKNOWN,
            {"wave": None, "wind": None, "air_temp_c": 1.0},
            "No full reading from Holyrood",
            "There is no wave or wind reading.",
        ),
        (
            ST_JOHNS,
            Level.UNKNOWN,
            {"wave": 1.0, "wind": 24.8, "wind_gust_ms": 33.2},
            "Possibly very rough off St. John's",
            "Wind is 89 km/h, gusting to 120. Waves are 1.0 m. The newest reading is rougher, "
            "and we're waiting for the next one to confirm it.",
        ),
        (
            HOLYROOD,
            Level.UNKNOWN,
            {"wave": 2.6, "wind": None},
            "Possibly rough at Holyrood",
            "Waves are 2.6 m. There is no wind reading. The newest reading is rougher, "
            "and we're waiting for the next one to confirm it.",
        ),
        (
            ST_JOHNS,
            Level.VERY_ROUGH,
            {"wave": 3.9, "wind": 12, "wind_gust_ms": 15},
            "Very rough off St. John's",
            "Waves are 3.9 m and the wind is 43 km/h, gusting to 54. "
            "It has been very rough within the last 3 hours.",
        ),
        (
            ST_JOHNS,
            Level.ROUGH,
            {"wave": 2.4, "wind": 5},
            "Rough off St. John's",
            "Waves are 2.4 m and the wind is 18 km/h. It has been rough within the last 3 hours.",
        ),
    ],
)
def test_reporting_buoy(buoy, state, values, headline, sentence):
    latest = reading(30, **values)
    assert describe(buoy, Reporting.REPORTING, state, latest, NOW) == (headline, sentence)


@pytest.mark.parametrize(
    "buoy, reporting, last_reading_at, headline, sentence",
    [
        (
            RED_ISLAND,
            Reporting.NOT_REPORTING,
            datetime(2026, 1, 23, 8, 57, tzinfo=UTC),
            "Red Island Shoal has stopped reporting",
            "The last reading came in on 23 January 2026, so conditions there are unknown.",
        ),
        (
            RED_ISLAND,
            Reporting.NOT_REPORTING,
            datetime(2026, 12, 12, 4, 0, tzinfo=UTC),
            "Red Island Shoal has stopped reporting",
            "The last reading came in at 12:30 a.m., so conditions there are unknown.",
        ),
        (
            RED_ISLAND,
            Reporting.NOT_REPORTING,
            None,
            "Red Island Shoal is not reporting",
            "We have no readings from this buoy.",
        ),
        (
            ST_JOHNS,
            Reporting.DELAYED,
            datetime(2026, 12, 12, 4, 0, tzinfo=UTC),
            "Waiting for new readings from St. John's",
            "The last reading we have is from 12:30 a.m.",
        ),
        (
            ST_JOHNS,
            Reporting.DELAYED,
            datetime(2026, 12, 11, 20, 0, tzinfo=UTC),
            "Waiting for new readings from St. John's",
            "The last reading we have is from 4:30 p.m. on 11 December 2026.",
        ),
        (
            HOLYROOD,
            Reporting.DELAYED,
            None,
            "Waiting for the first readings from Holyrood",
            "We haven't been able to check this buoy yet.",
        ),
    ],
)
def test_silent_buoy(buoy, reporting, last_reading_at, headline, sentence):
    # Old values must never leak into the sentence, so give it some.
    latest = last_reading_at and Reading(last_reading_at, wave_height_m=9.9, wind_speed_ms=30)
    assert describe(buoy, reporting, Level.UNKNOWN, latest, NOW) == (headline, sentence)


def test_local_time():
    now = datetime(2026, 12, 12, 4, 30, tzinfo=UTC)  # 1:00 a.m. in St. John's
    assert local_time(datetime(2026, 12, 12, 4, 0, tzinfo=UTC), now) == "12:30 a.m."
    yesterday = datetime(2026, 12, 12, 3, 0, tzinfo=UTC)
    assert local_time(yesterday, now) == "11:30 p.m. on 11 December 2026"


def test_local_time_at_noon():
    noon = datetime(2026, 12, 12, 15, 30, tzinfo=UTC)
    assert local_time(noon, noon) == "12:00 p.m."


def test_local_time_across_the_clock_change():  # clocks go forward 14 March 2027
    now = datetime(2027, 3, 14, 12, 0, tzinfo=UTC)
    assert local_time(datetime(2027, 3, 14, 5, 0, tzinfo=UTC), now) == "1:30 a.m."
    assert local_time(datetime(2027, 3, 14, 6, 0, tzinfo=UTC), now) == "3:30 a.m."
