"""Distance and delivery time."""

from collections.abc import Iterable
from math import asin, ceil, cos, radians, sin, sqrt

EARTH_RADIUS_KM = 6371
SPEED_KMH = 25
HANDOFF_MINUTES = 3


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance over the Earth's surface (the haversine formula)."""
    lat1, lng1, lat2, lng2 = map(radians, (lat1, lng1, lat2, lng2))
    h = (
        sin((lat2 - lat1) / 2) ** 2
        + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * asin(sqrt(h))


def eta_minutes(prep_minutes: Iterable[int], distance: float) -> int:
    """Slowest dish + travel + handoff. Rounded up, so "within 30 minutes" is never optimistic."""
    minutes = max(prep_minutes) + distance / SPEED_KMH * 60 + HANDOFF_MINUTES
    return ceil(round(minutes, 6))  # round first: 25.000000001 is float noise, not 26
