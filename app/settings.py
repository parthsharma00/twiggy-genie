"""Everything that can be configured, read from environment variables once at startup."""

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

from app.genie.llm import Provider

# Google shows the real free limit only in AI Studio, so this is my own careful choice.
GEMINI_PER_MINUTE = 12


@dataclass(frozen=True)
class Settings:
    # Not in the repr, because it can hold a password.
    database_url: str = field(default="sqlite:///twiggy.db", repr=False)
    allowed_hosts: tuple[str, ...] = ("localhost:*", "127.0.0.1:*")
    enforce_hours: bool = False
    time_scale: float = 1.0  # 60 makes one real second count as an order minute
    providers: tuple[Provider, ...] = ()  # tried in this order; none means rules only
    commit: str | None = None  # set by Render; shown so that an old deploy is noticed
    trace_file: Path | None = None  # holds chat messages, so it is off by default

    @classmethod
    def from_env(cls) -> "Settings":
        hosts = os.environ.get("ALLOWED_HOSTS", ",".join(cls.allowed_hosts))
        return cls(
            database_url=_read_database_url(cls.database_url),
            allowed_hosts=tuple(h.strip() for h in hosts.split(",") if h.strip()),
            enforce_hours=_read_switch("ENFORCE_HOURS", cls.enforce_hours),
            time_scale=_read_scale("TIME_SCALE", cls.time_scale),
            providers=_read_providers(),
            commit=_text("RENDER_GIT_COMMIT") or None,
            trace_file=Path(_text("TRACE_FILE")) if _text("TRACE_FILE") else None,
        )


def _read_database_url(default: str) -> str:
    url = os.environ.get("DATABASE_URL", default).strip()
    if not url:
        raise ValueError("DATABASE_URL is empty")
    scheme, separator, rest = url.partition("://")
    if scheme in ("postgres", "postgresql"):  # what Neon's own string starts with
        scheme = "postgresql+psycopg"
    return scheme + separator + rest


def _text(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _read_providers() -> tuple[Provider, ...]:
    """Every provider that has what it needs. Models are settings, because old ones get shut down."""
    google = "https://generativelanguage.googleapis.com/v1beta/openai"
    ollama = _text("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/") + "/v1"
    providers = [
        Provider(
            "gemini",
            google,
            _text("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            _text("GEMINI_API_KEY"),
            per_minute=GEMINI_PER_MINUTE,
        ),
        Provider(
            "groq",
            "https://api.groq.com/openai/v1",
            _text("GROQ_MODEL", "openai/gpt-oss-120b"),
            _text("GROQ_API_KEY"),
        ),
        Provider(
            "openrouter",
            "https://openrouter.ai/api/v1",
            _text("OPENROUTER_MODEL"),
            _text("OPENROUTER_API_KEY"),
        ),
        # Runs on this computer, so it needs a model name instead of a key.
        Provider(
            "ollama", ollama, _text("OLLAMA_MODEL"), "", {"reasoning_effort": "none"}
        ),
    ]
    return tuple(p for p in providers if p.model and (p.api_key or p.name == "ollama"))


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
