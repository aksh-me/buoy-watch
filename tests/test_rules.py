from datetime import timedelta

import pytest

from buoywatch.rules import Level, Reporting, reading_level, reporting, sea_state, updates_late
from tests.helpers import NOW, reading


@pytest.mark.parametrize(
    "wave, wind, expected",
    [
        (2.4, 10.2, Level.SETTLED),
        (2.5, 0.0, Level.ROUGH),
        (0.0, 10.289, Level.ROUGH),
        (3.9, 17.4, Level.ROUGH),
        (4.0, 0.0, Level.VERY_ROUGH),
        (0.0, 17.491, Level.VERY_ROUGH),
        (None, 5.0, Level.UNKNOWN),  # never "settled" without both values
        (1.0, None, Level.UNKNOWN),
        (None, None, Level.UNKNOWN),
        (None, 11.0, Level.ROUGH),  # one value is enough to be rough
    ],
)
def test_reading_level(wave, wind, expected):
    assert reading_level(reading(wave=wave, wind=wind)) == expected


def test_one_false_spike_is_ignored():  # real case: St. John's, 2 May 2026
    readings = [reading(60, 1.0, 1.8), reading(30, 1.0, 24.8), reading(0, 1.0, 1.7)]
    assert sea_state(readings) == Level.SETTLED


def test_one_dip_in_a_storm_does_not_end_it():
    readings = [reading(60, 4.2, 12), reading(30, 4.1, 12), reading(0, 3.9, 12)]
    assert sea_state(readings) == Level.VERY_ROUGH


def test_two_readings_at_different_levels_agree_on_the_lower():
    assert sea_state([reading(30, 4.5, 5), reading(0, 2.6, 5)]) == Level.ROUGH


def test_only_the_three_hours_before_the_latest_count():
    readings = [reading(240, 5, 5), reading(210, 5, 5), reading(30, 1, 5), reading(0, 1, 5)]
    assert sea_state(readings) == Level.SETTLED


def test_input_order_does_not_matter():
    readings = [reading(0, 1, 5), reading(240, 5, 5), reading(30, 1, 5), reading(210, 5, 5)]
    assert sea_state(readings) == Level.SETTLED


def test_a_single_reading_counts_by_itself():
    assert sea_state([reading(0, 4.5, 5)]) == Level.VERY_ROUGH


def test_never_settled_when_latest_is_incomplete():
    assert sea_state([reading(60, 1, 5), reading(30, 1, 5), reading(0, 1, None)]) == Level.UNKNOWN


@pytest.mark.parametrize("wave, wind", [(4.5, 19), (4.5, None), (None, 19), (2.5, 5)])
def test_never_settled_when_the_newest_reading_is_rough(wave, wind):
    readings = [reading(60, 1, 5), reading(30, 1, 5), reading(0, wave, wind)]
    assert sea_state(readings) == Level.UNKNOWN


def test_settled_as_soon_as_a_missing_sensor_is_back():
    readings = [reading(60, 1, None), reading(30, 1, None), reading(0, 1, 5)]
    assert sea_state(readings) == Level.SETTLED


def test_one_rough_reading_after_incomplete_ones_waits_for_a_second():
    readings = [reading(60, 1, None), reading(30, 1, None), reading(0, 3, 5)]
    assert sea_state(readings) == Level.UNKNOWN


@pytest.mark.parametrize(
    "reading_age_h, check_age_h, expected",
    [
        (4, 0, Reporting.REPORTING),  # exactly 4 hours is still fine
        (4.1, 0, Reporting.NOT_REPORTING),  # we looked, nothing new
        (9, 6, Reporting.DELAYED),  # our checks stopped, so don't blame the buoy
        (9, 4, Reporting.NOT_REPORTING),
        (9, None, Reporting.DELAYED),
        (None, 0, Reporting.NOT_REPORTING),
        (None, None, Reporting.DELAYED),
    ],
)
def test_reporting(reading_age_h, check_age_h, expected):
    def ago(hours):
        return None if hours is None else NOW - timedelta(hours=hours)

    assert reporting(ago(reading_age_h), ago(check_age_h), NOW) == expected


def test_updates_late():
    assert updates_late(None, NOW)
    assert not updates_late(NOW - timedelta(hours=3), NOW)
    assert updates_late(NOW - timedelta(hours=3, minutes=1), NOW)
