"""Everything that can be configured, read from environment variables once at startup."""

import math
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    # Not in the repr, because it can hold a password.
    database_url: str = field(default="sqlite:///twiggy.db", repr=False)
    allowed_hosts: tuple[str, ...] = ("localhost:*", "127.0.0.1:*")
    enforce_hours: bool = False
    time_scale: float = 1.0  # 60 makes one real second count as an order minute

    @classmethod
    def from_env(cls) -> "Settings":
        hosts = os.environ.get("ALLOWED_HOSTS", ",".join(cls.allowed_hosts))
        return cls(
            database_url=_read_database_url(cls.database_url),
            allowed_hosts=tuple(h.strip() for h in hosts.split(",") if h.strip()),
            enforce_hours=_read_switch("ENFORCE_HOURS", cls.enforce_hours),
            time_scale=_read_scale("TIME_SCALE", cls.time_scale),
        )


def _read_database_url(default: str) -> str:
    url = os.environ.get("DATABASE_URL", default).strip()
    if not url:
        raise ValueError("DATABASE_URL is empty")
    scheme, separator, rest = url.partition("://")
    if scheme in ("postgres", "postgresql"):  # what Neon's own string starts with
        scheme = "postgresql+psycopg"
    return scheme + separator + rest


def _read_switch(name: str, default: bool) -> bool:
    value = os.environ.get(name, str(default)).strip().lower()
    if value not in ("true", "false"):
        raise ValueError(f"{name} must be true or false, got {value!r}")
    return value == "true"


def _read_scale(name: str, default: float) -> float:
    text = os.environ.get(name, str(default))
    try:
        value = float(text)
    except ValueError:
        value = 0.0
    if not (math.isfinite(value) and value > 0):
        raise ValueError(f"{name} must be a number above 0, got {text!r}")
    return value
