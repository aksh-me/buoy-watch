from datetime import UTC, datetime, timedelta

from buoywatch.models import Reading

NOW = datetime(2026, 12, 12, 4, 30, tzinfo=UTC)  # 1:00 a.m. in St. John's


def reading(minutes_ago=0, wave=None, wind=None, **other) -> Reading:
    """A reading taken some minutes before NOW, with only the values a test cares about."""
    return Reading(
        measured_at=NOW - timedelta(minutes=minutes_ago),
        wave_height_m=wave,
        wind_speed_ms=wind,
        **other,
    )
