from datetime import UTC, datetime, timedelta

from buoywatch.models import Reading
from buoywatch.store import RANGES

NOW = datetime(2026, 12, 12, 4, 30, tzinfo=UTC)  # 1:00 a.m. in St. John's


def reading(minutes_ago=0, wave=None, wind=None, **other) -> Reading:
    """A reading taken some minutes before NOW, with only the values a test cares about."""
    return Reading(
        measured_at=NOW - timedelta(minutes=minutes_ago),
        wave_height_m=wave,
        wind_speed_ms=wind,
        **other,
    )


def _buoy(id, name, area, longitude, latitude, **state):
    return {
        "id": id,
        "name": name,
        "area": area,
        "longitude": longitude,
        "latitude": latitude,
        "reporting": "reporting",
        "last_reading_at": "2026-12-12T04:00:00Z",
        **state,
    }


def _values(wave, wind, gust, direction, air, water):
    return {
        "wave_height_m": wave,
        "wave_max_m": wave * 1.6,
        "wind_speed_ms": wind,
        "wind_gust_ms": gust,
        "wind_direction_deg": direction,
        "air_temp_c": air,
        "water_temp_c": water,
    }


# A made-up answer from /api/buoys, as of NOW.
ALL_BUOYS = {
    "last_checked_at": "2026-12-12T04:13:00Z",
    "updates_late": False,
    "buoys": [
        _buoy(
            "st-johns", "St. John's", "Off Cape Spear", -52.631, 47.567,
            sea_state="rough",
            headline="Rough off St. John's",
            sentence="Waves are 3.7 m, even though the wind is only 11 km/h.",
            latest=_values(3.7, 3.0, 4.0, 250, 1.5, 3.4),
        ),
        _buoy(
            "holyrood", "Holyrood", "Conception Bay", -53.108, 47.462,
            sea_state="settled",
            headline="Settled at Holyrood",
            sentence="Waves are 0.9 m and the wind is 8 km/h.",
            latest=_values(0.9, 2.2, 3.0, 90, 2.0, None),
        ),
        _buoy(
            "mamka", "MAMKA", "South coast", -56.112, 47.594,
            sea_state="rough",
            headline="Rough on the south coast",
            sentence="Wind is 54 km/h, gusting to 71. Waves are 1.1 m.",
            latest=_values(1.1, 15.0, 19.7, 0, -2.0, 4.0),
        ),
        _buoy(
            "red-island-shoal", "Red Island Shoal", "Placentia Bay", -54.122, 47.318,
            reporting="not_reporting",
            sea_state=None,
            headline="Red Island Shoal has stopped reporting",
            sentence="The last reading came in on 23 January 2026, "
            "so conditions there are unknown.",
            last_reading_at="2026-01-23T08:57:00Z",
            latest=None,
        ),
    ],
}  # fmt: skip


def history(buoy_id, range_name="7d", change=None):
    """A made-up answer from /api/buoys/{id}/readings, as of NOW.

    `change(point, number)` can edit each point, for example to empty it.
    """
    length, group_hours = RANGES[range_name]
    step = timedelta(hours=group_hours or 0.5)
    time = NOW - length
    if group_hours:  # the same fixed groups as the database
        time -= (time - datetime(2000, 1, 1, tzinfo=UTC)) % step

    points = []
    while time <= NOW:
        rise = len(points) % 4
        point = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "wave_height_m": 1.0 + rise,
            "wave_max_m": 2.0 + rise,
            "wind_speed_ms": 5.0 + rise,
            "wind_gust_ms": 8.0 + rise,
            "air_temp_c": -2.0 + rise,
            "water_temp_c": 3.0,
        }
        if change:
            change(point, len(points))
        points.append(point)
        time += step
    return {
        "buoy_id": buoy_id,
        "range": range_name,
        "start": (NOW - length).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "group_hours": group_hours,
        "points": points,
    }


def empty(point):
    for name in point:
        if name != "time":
            point[name] = None
