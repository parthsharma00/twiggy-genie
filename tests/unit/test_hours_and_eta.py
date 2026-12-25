from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.eta import distance_km, eta_minutes
from app.hours import is_within_hours, parse_hours

IST = timezone(timedelta(hours=5, minutes=30))


def india(clock: str) -> datetime:
    hour, minute = map(int, clock.split(":"))
    return datetime(2026, 12, 25, hour, minute, tzinfo=IST)


@pytest.mark.parametrize(
    ("clock", "is_open"),
    [
        ("09:59", False),
        ("10:00", True),
        ("10:01", True),
        ("22:59", True),
        ("23:00", False),
        ("23:01", False),
        ("00:00", False),
    ],
)
def test_daytime_hours(clock: str, is_open: bool):
    assert is_within_hours("10:00-23:00", india(clock)) is is_open


@pytest.mark.parametrize(
    ("clock", "is_open"),
    [
        ("17:59", False),
        ("18:00", True),
        ("18:01", True),
        ("23:59", True),
        ("00:00", True),
        ("01:59", True),
        ("02:00", False),
        ("02:01", False),
        ("12:00", False),
    ],
)
def test_overnight_hours(clock: str, is_open: bool):
    assert is_within_hours("18:00-02:00", india(clock)) is is_open


def test_other_time_zones_are_converted_to_india_time():
    # 04:30 UTC is 10:00 in India.
    assert is_within_hours("10:00-23:00", datetime(2026, 12, 25, 4, 30, tzinfo=UTC))
    assert not is_within_hours("10:00-23:00", datetime(2026, 12, 25, 4, 29, tzinfo=UTC))


def test_a_time_without_a_zone_is_refused():
    with pytest.raises(ValueError, match="time zone"):
        is_within_hours("10:00-23:00", datetime(2026, 12, 25, 12, 0))


@pytest.mark.parametrize(
    "text",
    ["", "10-23", "10:00", "24:00-02:00", "10:60-23:00", "10:00-10:00", "10:00-23:00x"],
)
def test_unreadable_hours_are_refused(text: str):
    with pytest.raises(ValueError, match="open_hours"):
        parse_hours(text)


def test_distance():
    # One degree of latitude is 6371 km * pi / 180.
    assert distance_km(12, 77, 13, 77) == pytest.approx(111.195, abs=0.001)
    assert distance_km(12, 77, 12, 77) == 0


@pytest.mark.parametrize(
    ("prep", "km", "minutes"),
    [
        ([10], 0, 13),  # 10 + 0 + 3 handoff
        ([10], 5, 25),  # 5 km at 25 km/h is 12 minutes
        ([10, 30, 20], 5, 45),  # the slowest dish counts, not the sum
        ([10], 5.01, 26),  # 25.02 rounds up, never down
    ],
)
def test_eta(prep: list[int], km: float, minutes: int):
    assert eta_minutes(prep, km) == minutes


def test_eta_needs_a_dish():
    with pytest.raises(ValueError):
        eta_minutes([], 5)
