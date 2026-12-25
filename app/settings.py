"""Everything that can be configured, read from environment variables once at startup."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///twiggy.db"
    allowed_hosts: tuple[str, ...] = ("localhost:*", "127.0.0.1:*")
    enforce_hours: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        hosts = os.environ.get("ALLOWED_HOSTS", ",".join(cls.allowed_hosts))
        return cls(
            database_url=os.environ.get("DATABASE_URL", cls.database_url),
            allowed_hosts=tuple(h.strip() for h in hosts.split(",") if h.strip()),
            enforce_hours=_read_switch("ENFORCE_HOURS", cls.enforce_hours),
        )


def _read_switch(name: str, default: bool) -> bool:
    value = os.environ.get(name, str(default)).strip().lower()
    if value not in ("true", "false"):
        raise ValueError(f"{name} must be true or false, got {value!r}")
    return value == "true"
