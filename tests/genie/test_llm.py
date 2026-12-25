"""Talking to the model providers. No real network: httpx2's own mock transport answers."""

import json
import logging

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


def models(handler, providers=(A, B), clock=lambda: 0.0) -> tuple[Models, list]:
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return handler(request)

    return Models(providers, httpx2.MockTransport(handle), clock), requests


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
    "failure",
    [
        lambda _: httpx2.Response(429),
        lambda _: httpx2.Response(500, text="key-aaa"),
        lambda _: httpx2.Response(401),
        lambda _: httpx2.Response(200, text="<html>"),
        lambda _: httpx2.Response(200, json={"choices": []}),
        lambda _: httpx2.Response(200, json=[]),
        _time_out,
    ],
)
def test_the_next_provider_takes_over(failure, caplog) -> None:
    now = [0.0]
    m, requests = models(
        lambda r: failure(r) if r.url.host == "a.test" else answer(content="ok"),
        clock=lambda: now[0],
    )
    with caplog.at_level(logging.DEBUG):
        assert m.chat(HELLO, TOOLS, 5).provider == "b"
        assert m.chat(HELLO, TOOLS, 5).provider == "b"
    # The failing one rests for a minute, then gets another try.
    assert [r.url.host for r in requests] == ["a.test", "b.test", "b.test"]
    now[0] = 61
    m.chat(HELLO, TOOLS, 5)
    assert [r.url.host for r in requests][3:] == ["a.test", "b.test"]
    assert "key-aaa" not in caplog.text


def test_when_all_fail() -> None:
    m, _ = models(lambda _: httpx2.Response(500, text="key-aaa"))
    with pytest.raises(ModelError) as error:
        m.chat(HELLO, TOOLS, 5)
    assert "key-" not in str(error.value)
    assert str(error.value) == "a: HTTPStatusError 500, b: HTTPStatusError 500"
    with pytest.raises(ModelError, match="a: resting, b: resting"):
        m.chat(HELLO, TOOLS, 5)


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
    assert settings.providers[3].base_url == "http://localhost:11434/v1"
    assert "secret-k1" not in repr(settings)
