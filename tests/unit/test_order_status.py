from datetime import timedelta

import pytest
from support import FakeClock

from app.orders import OrderStatus, order_status

PLACED_AT = FakeClock().now


def status_after(seconds: float, scale: float = 1) -> OrderStatus:
    """An order whose slowest dish takes 20 minutes, with an ETA of 45."""
    now = PLACED_AT + timedelta(seconds=seconds)
    return order_status(PLACED_AT, 20, 45, now, scale)


STEPS = [
    (0, "PLACED"),
    (59, "PLACED"),
    (60, "ACCEPTED"),
    (179, "ACCEPTED"),
    (180, "PREPARING"),
    (20 * 60 - 1, "PREPARING"),
    (20 * 60, "OUT_FOR_DELIVERY"),
    (45 * 60 - 1, "OUT_FOR_DELIVERY"),
    (45 * 60, "DELIVERED"),
    (10**7, "DELIVERED"),
]


@pytest.mark.parametrize(("seconds", "status"), STEPS)
def test_status_at_each_threshold(seconds: int, status: str):
    assert status_after(seconds) == status


@pytest.mark.parametrize(("seconds", "status"), STEPS)
def test_time_scale_makes_everything_faster(seconds: int, status: str):
    assert status_after(seconds / 60, scale=60) == status
