"""Decides how rough the sea is and whether a buoy is still reporting.

No database or web code here, so every rule can be tested by itself.
"""

from datetime import datetime, timedelta
from enum import IntEnum, StrEnum

from buoywatch.models import Reading

# Environment Canada's strong wind (20 knots) and gale (34 knots) levels, in m/s.
ROUGH_WIND_MS = 10.289
VERY_ROUGH_WIND_MS = 17.491
# "Rough" and "very rough" on the international sea state scale.
ROUGH_WAVE_M = 2.5
VERY_ROUGH_WAVE_M = 4.0

AGREE_WITHIN = timedelta(hours=3)
QUIET_AFTER = timedelta(hours=4)
LATE_AFTER = timedelta(hours=3)


class Level(IntEnum):
    """Ordered, so a higher level is a rougher sea."""

    UNKNOWN = 0
    SETTLED = 1
    ROUGH = 2
    VERY_ROUGH = 3


class Reporting(StrEnum):
    REPORTING = "reporting"
    NOT_REPORTING = "not_reporting"
    DELAYED = "delayed"


def reading_level(reading: Reading) -> Level:
    wave, wind = reading.wave_height_m, reading.wind_speed_ms

    def reaches(wave_limit: float, wind_limit: float) -> bool:
        return (wave is not None and wave >= wave_limit) or (
            wind is not None and wind >= wind_limit
        )

    if reaches(VERY_ROUGH_WAVE_M, VERY_ROUGH_WIND_MS):
        return Level.VERY_ROUGH
    if reaches(ROUGH_WAVE_M, ROUGH_WIND_MS):
        return Level.ROUGH
    if wave is None or wind is None:
        return Level.UNKNOWN
    return Level.SETTLED


def sea_state(readings: list[Reading]) -> Level:
    """The highest level that two recent readings agree on.

    One faulty spike can't raise a warning, and one dip can't end it.
    """
    latest = max(readings, key=lambda r: r.measured_at)
    recent = [r for r in readings if latest.measured_at - r.measured_at <= AGREE_WITHIN]
    levels = sorted((reading_level(r) for r in recent), reverse=True)
    state = levels[1] if len(levels) > 1 else levels[0]
    if state >= Level.ROUGH:
        return state
    # Nothing rough is confirmed. Only a calm, complete newest reading is "settled":
    # one rough reading may be a spike or the start of a storm, and we don't know which.
    return Level.SETTLED if reading_level(latest) == Level.SETTLED else Level.UNKNOWN


def reporting(
    latest_at: datetime | None, last_success: datetime | None, now: datetime
) -> Reporting:
    """Tells a quiet buoy apart from a problem on our side.

    last_success is when we last managed to check this buoy.
    """
    if latest_at is not None and now - latest_at <= QUIET_AFTER:
        return Reporting.REPORTING
    if last_success is None:
        return Reporting.DELAYED
    if latest_at is None or last_success - latest_at > QUIET_AFTER:
        return Reporting.NOT_REPORTING
    return Reporting.DELAYED


def updates_late(last_success: datetime | None, now: datetime) -> bool:
    return last_success is None or now - last_success > LATE_AFTER
