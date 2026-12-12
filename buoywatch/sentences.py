"""Turns a buoy's state into a headline and a sentence anyone can understand."""

from datetime import datetime
from zoneinfo import ZoneInfo

from buoywatch.models import Buoy, Reading
from buoywatch.rules import ROUGH_WAVE_M, ROUGH_WIND_MS, Level, Reporting, reading_level

NEWFOUNDLAND = ZoneInfo("America/St_Johns")
LEVEL_WORDS = {Level.SETTLED: "Settled", Level.ROUGH: "Rough", Level.VERY_ROUGH: "Very rough"}


def describe(
    buoy: Buoy, reporting: Reporting, state: Level, latest: Reading | None, now: datetime
) -> tuple[str, str]:
    """The headline and the sentence under it."""
    if reporting == Reporting.NOT_REPORTING:
        if latest is None:
            return f"{buoy.name} is not reporting", "We have no readings from this buoy."
        when = _last_reading(latest.measured_at, now)
        return (
            f"{buoy.name} has stopped reporting",
            f"The last reading came in {when}, so conditions there are unknown.",
        )

    if reporting == Reporting.DELAYED:
        if latest is None:
            return (
                f"Waiting for the first readings from {buoy.name}",
                "We haven't been able to check this buoy yet.",
            )
        return (
            f"Waiting for new readings from {buoy.name}",
            f"The last reading we have is from {local_time(latest.measured_at, now)}"
            # "a.m." already ends with a full stop
            .removesuffix(".") + ".",
        )

    newest = reading_level(latest)
    if state == Level.UNKNOWN and newest >= Level.ROUGH:
        headline = f"Possibly {LEVEL_WORDS[newest].lower()} {buoy.place}"
    elif state == Level.UNKNOWN:
        headline = f"No full reading from {buoy.name}"
    else:
        headline = f"{LEVEL_WORDS[state]} {buoy.place}"
    return headline, _conditions(latest) + _compared_with(state, latest)


def local_time(t: datetime, now: datetime) -> str:
    """Newfoundland time, with the date when it isn't today."""
    local = t.astimezone(NEWFOUNDLAND)
    clock = f"{local.hour % 12 or 12}:{local:%M} {'a.m.' if local.hour < 12 else 'p.m.'}"
    return clock if _is_today(t, now) else f"{clock} on {_date(t)}"


def _last_reading(t: datetime, now: datetime) -> str:
    return f"at {local_time(t, now)}" if _is_today(t, now) else f"on {_date(t)}"


def _is_today(t: datetime, now: datetime) -> bool:
    return t.astimezone(NEWFOUNDLAND).date() == now.astimezone(NEWFOUNDLAND).date()


def _date(t: datetime) -> str:
    local = t.astimezone(NEWFOUNDLAND)
    return f"{local.day} {local:%B %Y}"


def _conditions(latest: Reading) -> str:
    wave, wind = latest.wave_height_m, latest.wind_speed_ms
    if wave is None and wind is None:
        return "There is no wave or wind reading."

    waves = None if wave is None else f"Waves are {wave:.1f} m"
    speed = None if wind is None else _kmh(wind)
    windy = wind is not None and wind >= ROUGH_WIND_MS
    # Gusts only matter to the reader once the wind is strong.
    gusts = ""
    if windy and latest.wind_gust_ms is not None:
        gusts = f", gusting to {_kmh(latest.wind_gust_ms)}"

    if wind is None:
        return f"{waves}. There is no wind reading."
    if wave is None:
        return f"Wind is {speed} km/h{gusts}. There is no wave reading."

    big_waves = wave >= ROUGH_WAVE_M
    if windy and not big_waves:
        return f"Wind is {speed} km/h{gusts}. {waves}."
    if big_waves and not windy:
        if speed < 20:
            return f"{waves}, even though the wind is only {speed} km/h."
        return f"{waves}, with wind at {speed} km/h."
    return f"{waves} and the wind is {speed} km/h{gusts}."


def _compared_with(state: Level, latest: Reading) -> str:
    """Explains why the headline and the newest numbers can disagree."""
    newest = reading_level(latest)
    if newest > state:
        return (
            " The newest reading is rougher, and we're waiting for the next one to confirm it."
        )
    if newest < state:
        return f" It has been {LEVEL_WORDS[state].lower()} within the last 3 hours."
    return ""


def _kmh(metres_per_second: float) -> int:
    return round(metres_per_second * 3.6)
