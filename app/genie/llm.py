"""One client for every model provider. All of them offer the same OpenAI-style chat API."""

import logging
import random
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx2

log = logging.getLogger(__name__)

REST_SECONDS = 60  # how long a provider is left alone after a failure
RETRY_AFTER = (1, 2)  # seconds to wait after "too many requests", before each new try
LONGEST_CALL = 20
_FROM = "_provider"  # marks who wrote a message; never sent


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    model: str
    api_key: str = field(default="", repr=False)
    extra: dict[str, Any] = field(default_factory=dict)  # options only this one has
    per_minute: int | None = None  # calls we allow ourselves, all users together


class ModelError(Exception):
    """No provider could answer. The text says why, and is safe to show. The rules then take over."""


@dataclass(frozen=True)
class Reply:
    message: dict[str, Any]
    provider: str
    model: str
    usage: dict[str, Any]


class Models:
    """Asks the first provider that works. One that fails is skipped for a minute."""

    def __init__(
        self,
        providers: Sequence[Provider],
        transport: httpx2.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.providers = list(providers)
        self._client = httpx2.Client(transport=transport)
        self._clock = clock
        self._sleep = sleep
        self._resting: dict[str, float] = {}
        self._calls: dict[str, deque[float]] = {}  # when each provider was called
        self._lock = threading.Lock()  # messages are answered in several threads

    def close(self) -> None:
        self._client.close()

    def chat(self, messages: list[dict], tools: list[dict], seconds: float) -> Reply:
        deadline = self._clock() + seconds
        problems = []
        for provider in self.providers:
            with self._lock:
                resting = self._resting.get(provider.name, 0) > self._clock()
            late = self._clock() >= deadline
            if resting or late or not self._take_turn(provider):
                reason = "resting" if resting else "late" if late else "pacing"
                problems.append(f"{provider.name}: {reason}")
                continue
            try:
                return self._ask_again(provider, messages, tools, deadline)
            except (httpx2.HTTPError, ValueError, LookupError, TypeError) as error:
                # Only the kind of error: its text could quote the request.
                status = getattr(getattr(error, "response", None), "status_code", "")
                problem = f"{type(error).__name__} {status}".strip()
                problems.append(f"{provider.name}: {problem}")
                log.warning("%s failed: %s", provider.name, problem)
                with self._lock:
                    self._resting[provider.name] = self._clock() + REST_SECONDS
        raise ModelError(", ".join(problems))

    def _take_turn(self, provider: Provider) -> bool:
        """Count one call. False if this minute has had enough, and then nothing may be sent."""
        if provider.per_minute is None:
            return True
        with self._lock:
            now = self._clock()
            calls = self._calls.setdefault(provider.name, deque())
            while calls and calls[0] <= now - 60:
                calls.popleft()
            if len(calls) >= provider.per_minute:
                return False
            calls.append(now)
            return True

    def _ask_again(
        self,
        provider: Provider,
        messages: list[dict],
        tools: list[dict],
        deadline: float,
    ) -> Reply:
        """Ask, and on "too many requests" wait a little and ask again. Other errors are not retried."""
        waits = iter(RETRY_AFTER)
        while True:
            timeout = min(deadline - self._clock(), LONGEST_CALL)
            try:
                return self._ask(provider, messages, tools, timeout)
            except httpx2.HTTPStatusError as error:
                wait = next(waits, None)
                if error.response.status_code != 429 or wait is None:
                    raise
                # Up to half longer by chance, so that several chats do not all retry at once.
                wait *= random.uniform(1, 1.5)
                in_time = self._clock() + wait < deadline
                if not in_time or not self._take_turn(provider):
                    raise
                log.info("%s: too many requests, trying again", provider.name)
            self._sleep(wait)

    def _ask(
        self,
        provider: Provider,
        messages: list[dict],
        tools: list[dict],
        timeout: float,
    ) -> Reply:
        response = self._client.post(
            f"{provider.base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {provider.api_key or 'none'}"},
            json={
                "model": provider.model,
                "messages": [_for(provider, message) for message in messages],
                "tools": tools,
                "temperature": 0,
                **provider.extra,
            },
            timeout=timeout,
        )
        response.raise_for_status()
        body = response.json()
        message = dict(body["choices"][0]["message"])
        return Reply(
            message=message | {_FROM: provider.name},
            provider=provider.name,
            model=provider.model,
            usage=body.get("usage") or {},
        )


def _for(provider: Provider, message: dict) -> dict:
    """A message in the form this provider accepts.

    Gemini needs its own replies back unchanged, with a signature in them. Others refuse that field.
    """
    author = message.get(_FROM)
    message = {key: value for key, value in message.items() if key != _FROM}
    if author is None or author == provider.name:
        return message
    calls = [
        {key: call[key] for key in ("id", "type", "function")}
        for call in message.get("tool_calls") or []
    ]
    return {"role": "assistant", "content": message.get("content"), "tool_calls": calls}
