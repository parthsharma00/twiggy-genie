"""Talking to the model providers. No real network: httpx2's own mock transport answers."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest

from app.genie.llm import ModelError, Models, Provider
from app.settings import Settings

A = Provider("a", "https://a.test/v1", "model-a", api_key="key-aaa")
B = Provider("b", "https://b.test/v1/", "model-b", api_key="key-bbb", extra={"x": 1})
HELLO = [{"role": "user", "content": "hi"}]
TOOLS = [{"type": "function", "function": {"name": "t", "parameters": {}}}]


def answer(**message) -> httpx2.Response:
    body = {
        "choices": [{"message": {"role": "assistant"} | message}],
        "usage": {"prompt_tokens": 7},
    }
    return httpx2.Response(200, json=body)


def models(
    handler, providers=(A, B), clock=lambda: 0.0, sleep=lambda _: None
) -> tuple[Models, list]:
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return handler(request)

    return Models(providers, httpx2.MockTransport(handle), clock, sleep), requests


def test_the_request() -> None:
    m, requests = models(lambda _: answer(content="hello"), [B])
    reply = m.chat(HELLO, TOOLS, 5)
    assert reply.message["content"] == "hello"
    assert (reply.provider, reply.model) == ("b", "model-b")
    assert reply.usage["prompt_tokens"] == 7
    [request] = requests
    assert str(request.url) == "https://b.test/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer key-bbb"
    body = json.loads(request.content)
    assert body == {
        "model": "model-b",
        "messages": HELLO,
        "tools": TOOLS,
        "temperature": 0,
        "x": 1,
    }


def _time_out(request):
    raise httpx2.ReadTimeout("too slow", request=request)


@pytest.mark.parametrize(
    ("failure", "tries"),
    [
        (lambda _: httpx2.Response(429, text="key-aaa"), 3),
        (lambda _: httpx2.Response(500, text="key-aaa"), 1),
        (lambda _: httpx2.Response(400), 1),
        (lambda _: httpx2.Response(401), 1),
        (lambda _: httpx2.Response(200, text="<html>"), 1),
        (lambda _: httpx2.Response(200, json={"choices": []}), 1),
        (lambda _: httpx2.Response(200, json=[]), 1),
        (_time_out, 1),
    ],
)
def test_the_next_provider_takes_over(failure, tries, caplog) -> None:
    now = [0.0]
    m, requests = models(
        lambda r: failure(r) if r.url.host == "a.test" else answer(content="ok"),
        clock=lambda: now[0],
    )
    with caplog.at_level(logging.DEBUG):
        assert m.chat(HELLO, TOOLS, 5).provider == "b"
        assert m.chat(HELLO, TOOLS, 5).provider == "b"
    # The failing one rests for a minute, then gets another try.
    assert [r.url.host for r in requests] == ["a.test"] * tries + ["b.test"] * 2
    now[0] = 61
    m.chat(HELLO, TOOLS, 5)
    assert [r.url.host for r in requests][tries + 2 :] == ["a.test"] * tries + [
        "b.test"
    ]
    assert "key-aaa" not in caplog.text


def test_when_all_fail() -> None:
    m, _ = models(lambda _: httpx2.Response(500, text="key-aaa"))
    with pytest.raises(ModelError) as error:
        m.chat(HELLO, TOOLS, 5)
    assert "key-" not in str(error.value)
    assert str(error.value) == "a: HTTPStatusError 500, b: HTTPStatusError 500"
    with pytest.raises(ModelError, match="a: resting, b: resting"):
        m.chat(HELLO, TOOLS, 5)


class Time:
    """A clock that only moves when someone sleeps, or when a test moves it."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_too_many_requests_is_tried_again_a_little_later() -> None:
    time = Time()
    answers = [httpx2.Response(429), httpx2.Response(429), answer(content="ok")]
    m, requests = models(lambda _: answers.pop(0), [A], time.clock, time.sleep)
    assert m.chat(HELLO, TOOLS, 45).message["content"] == "ok"
    assert len(requests) == 3
    first, second = time.sleeps
    assert 1 <= first <= 1.5
    assert 2 <= second <= 3
    answers.append(answer(content="ok"))
    m.chat(HELLO, TOOLS, 45)  # it recovered, so it does not rest


def test_after_two_retries_the_provider_rests_for_a_minute() -> None:
    time = Time()
    m, requests = models(lambda _: httpx2.Response(429), [A], time.clock, time.sleep)
    with pytest.raises(ModelError, match="a: HTTPStatusError 429"):
        m.chat(HELLO, TOOLS, 45)
    assert len(requests) == 3
    assert time.now < 5  # the person does not wait long for the rules
    time.now += 55
    with pytest.raises(ModelError, match="a: resting"):
        m.chat(HELLO, TOOLS, 45)
    assert len(requests) == 3


def test_no_retry_when_there_is_no_time_for_it() -> None:
    time = Time()
    m, requests = models(lambda _: httpx2.Response(429), [A], time.clock, time.sleep)
    with pytest.raises(ModelError, match="429"):
        m.chat(HELLO, TOOLS, 1)
    assert (len(requests), time.sleeps) == (1, [])


PACED = Provider("paced", "https://p.test/v1", "model-p", per_minute=3)


def test_calls_are_spread_so_that_the_free_limit_is_not_hit() -> None:
    time = Time()
    m, requests = models(lambda _: answer(content="ok"), [PACED], time.clock)
    for time.now in (0.0, 1.0, 2.0):
        m.chat(HELLO, TOOLS, 45)
    for time.now in (3.0, 59.0):
        with pytest.raises(ModelError, match="paced: pacing"):
            m.chat(HELLO, TOOLS, 45)
    assert len(requests) == 3  # a refused call is not sent
    time.now = 60.0  # the first call is a minute old. It was not resting, so it answers at once
    m.chat(HELLO, TOOLS, 45)
    with pytest.raises(ModelError, match="paced: pacing"):
        m.chat(HELLO, TOOLS, 45)


def test_the_next_provider_answers_while_one_is_paced() -> None:
    m, _ = models(lambda _: answer(content="ok"), [PACED, B])
    names = [m.chat(HELLO, TOOLS, 45).provider for _ in range(5)]
    assert names == ["paced"] * 3 + ["b"] * 2


def test_retries_count_as_calls() -> None:
    time = Time()
    m, requests = models(
        lambda _: httpx2.Response(429), [PACED], time.clock, time.sleep
    )
    m._take_turn(PACED)
    m._take_turn(PACED)
    with pytest.raises(ModelError, match="paced: HTTPStatusError 429"):
        m.chat(HELLO, TOOLS, 45)
    assert len(requests) == 1


def test_many_threads_share_one_limit() -> None:
    m, requests = models(lambda _: answer(content="ok"), [PACED, B])
    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda _: m.chat(HELLO, TOOLS, 45), range(24)))
    assert [r.provider for r in replies].count("paced") == 3
    assert len(requests) == 24


def test_private_fields_go_back_only_to_the_provider_that_sent_them() -> None:
    """Gemini signs its messages, and wants them back unchanged. Others reject unknown fields."""
    tool_call = {
        "id": "1",
        "type": "function",
        "function": {"name": "t", "arguments": "{}"},
        "extra_content": {"google": {"thought_signature": "abc"}},
    }
    down = []

    def handler(request):
        if request.url.host in down:
            return httpx2.Response(429)
        return answer(content=None, tool_calls=[tool_call])

    m, requests = models(handler)
    reply = m.chat(HELLO, TOOLS, 5)
    history = [
        *HELLO,
        reply.message,
        {"role": "tool", "tool_call_id": "1", "content": "x"},
    ]
    m.chat(history, TOOLS, 5)
    assert b"thought_signature" in requests[-1].content
    down.append("a.test")
    m.chat(history, TOOLS, 5)
    assert requests[-1].url.host == "b.test"
    assert b"thought_signature" not in requests[-1].content
    sent = json.loads(requests[-1].content)["messages"][1]
    assert set(sent) == {"role", "content", "tool_calls"}


KEYS = [
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "OPENROUTER_API_KEY",
]
KEYS += ["OPENROUTER_MODEL", "OLLAMA_MODEL", "OLLAMA_BASE_URL", "TRACE_FILE"]


@pytest.fixture
def env(monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


def test_no_keys_means_no_models(env) -> None:
    env.setenv("GEMINI_API_KEY", "  ")
    env.setenv("OPENROUTER_API_KEY", "only-a-key")  # it has no default model
    assert Settings.from_env().providers == ()


def test_the_order_of_providers(env) -> None:
    env.setenv("OLLAMA_MODEL", "qwen3:8b")
    env.setenv("OPENROUTER_API_KEY", "k3")
    env.setenv("OPENROUTER_MODEL", "some/model:free")
    env.setenv("GROQ_API_KEY", "k2")
    env.setenv("GEMINI_API_KEY", "secret-k1")
    env.setenv("GEMINI_MODEL", "gemini-x")
    settings = Settings.from_env()
    names = [provider.name for provider in settings.providers]
    assert names == ["gemini", "groq", "openrouter", "ollama"]
    assert settings.providers[0].model == "gemini-x"
    assert [p.per_minute for p in settings.providers] == [12, None, None, None]
    assert settings.providers[3].base_url == "http://localhost:11434/v1"
    assert "secret-k1" not in repr(settings)
