"""Opening hours such as "10:00-23:00", or overnight ones such as "18:00-02:00". India time."""

import re
from datetime import datetime, time, timedelta, timezone

# India has no daylight saving, so a fixed offset is exact and needs no time zone database.
IST = timezone(timedelta(hours=5, minutes=30))

_CLOCK = r"((?:[01]\d|2[0-3]):[0-5]\d)"
_HOURS = re.compile(f"{_CLOCK}-{_CLOCK}")


def parse_hours(open_hours: str) -> tuple[time, time]:
    match = _HOURS.fullmatch(open_hours)
    if match is None or match[1] == match[2]:
        raise ValueError(f"open_hours must look like 10:00-23:00, got {open_hours!r}")
    return time.fromisoformat(match[1]), time.fromisoformat(match[2])


def is_within_hours(open_hours: str, now: datetime) -> bool:
    """Open from the first minute up to, but not including, the closing minute."""
    if now.tzinfo is None:
        raise ValueError("now needs a time zone")
    opens, closes = parse_hours(open_hours)
    clock = now.astimezone(IST).time()
    if opens < closes:
        return opens <= clock < closes
    return clock >= opens or clock < closes  # overnight, for example 18:00-02:00
