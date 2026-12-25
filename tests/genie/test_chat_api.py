"""The chat over HTTP: the event stream, who may see what, and the page itself."""

import json
import re
import threading
import time

import pytest
from fastapi.testclient import TestClient
from support import login

from app.genie.llm import ModelError


def read_stream(text: str) -> list[dict]:
    """Parse server-sent events. Comments, such as heartbeats, are not events."""
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(
            line.split(": ", 1)
            for line in block.splitlines()
            if not line.startswith(":")
        )
        if fields:
            events.append(fields | {"data": json.loads(fields["data"])})
    return events


def send(api: TestClient, headers: dict, text: str, **more) -> list[dict]:
    response = api.post("/api/chat", headers=headers, json={"text": text} | more)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return read_stream(response.text)


def test_the_stream(api: TestClient) -> None:
    events = send(api, login(api), "masala dosa")
    names = [event["event"] for event in events]
    assert set(names) == {
        "status",
        "tool_call",
        "tool_result",
        "cart_update",
        "preview",
        "token",
    }
    assert names[0] == names[-1] == "status"
    # The card is on screen before the question about it.
    assert names.index("cart_update") < names.index("preview") < names.index("token")
    assert events[-1]["data"]["state"] == "done"
    assert events[-1]["data"]["question"]["kind"] == "place"


def test_event_ids_count_up_and_are_never_reused(api: TestClient) -> None:
    headers = login(api)
    first = [event["id"] for event in send(api, headers, "masala dosa")]
    second = [event["id"] for event in send(api, headers, "make it two")]
    assert not set(first) & set(second)
    turn = first[0].split("-")[0]
    assert first == [f"{turn}-{n}" for n in range(1, len(first) + 1)]


def test_a_whole_order(api: TestClient) -> None:
    headers = login(api)
    question = send(api, headers, "masala dosa")[-1]["data"]["question"]
    end = send(api, headers, "yes", reply_to=question["id"])[-1]["data"]
    assert end["stage"] == "PLACED"
    assert len(api.get("/api/orders", headers=headers).json()) == 1


def test_a_heartbeat_while_the_model_thinks(api: TestClient, monkeypatch) -> None:
    class Slow:
        def chat(self, *_):
            time.sleep(0.4)
            raise ModelError("too late")

    monkeypatch.setattr("fastapi.routing._PING_INTERVAL", 0.05)
    api.app.state.genie.models = Slow()
    body = {"text": "masala dosa"}
    response = api.post("/api/chat", headers=login(api), json=body)
    assert response.text.count(": ping") >= 2
    assert read_stream(response.text)[-1]["data"]["state"] == "done"


def test_a_second_message_while_the_first_is_answered(api: TestClient) -> None:
    waiting, go_on = threading.Event(), threading.Event()

    class Blocked:
        def chat(self, *_):
            waiting.set()
            go_on.wait(10)
            raise ModelError("released")

    api.app.state.genie.models = Blocked()
    headers = login(api)
    answers = []
    first = threading.Thread(
        target=lambda: answers.append(send(api, headers, "masala dosa"))
    )
    first.start()
    try:
        assert waiting.wait(10)
        second = api.post("/api/chat", headers=headers, json={"text": "yes"})
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "CHAT_BUSY"
        assert api.delete("/api/chat", headers=headers).status_code == 409
        # Another user is not held up, and neither is this user's own cart.
        assert api.get("/api/cart", headers=headers).status_code == 200
        assert api.get("/api/chat", headers=login(api)).status_code == 200
    finally:
        go_on.set()
        first.join(10)
    assert answers[0][-1]["data"]["state"] == "done"


def test_the_page_can_load_the_chat_again(api: TestClient) -> None:
    headers = login(api)
    assert api.get("/api/chat", headers=headers).json()["history"] == []
    events = send(api, headers, "masala dosa, no peanuts")
    chat = api.get("/api/chat", headers=headers).json()
    assert [line["role"] for line in chat["history"]] == ["user", "genie"]
    assert chat["question"] == events[-1]["data"]["question"]
    [card] = [e["data"] for e in events if e["event"] == "preview"]
    assert chat["preview"] == card
    assert chat["limits"] == ["no peanut"]
    assert "confirmation_id" not in json.dumps(chat)

    assert api.delete("/api/chat", headers=headers).status_code == 200
    chat = api.get("/api/chat", headers=headers).json()
    assert chat["history"] == chat["limits"] == [] and chat["question"] is None
    assert api.get("/api/cart", headers=headers).json()["lines"]  # the cart stays


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_a_token_is_needed(api: TestClient, method: str) -> None:
    body = {"text": "hi"} if method == "POST" else None
    for headers in ({}, {"Authorization": "Bearer wrong"}):
        response = api.request(method, "/api/chat", headers=headers, json=body)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"text": ""},
        {"text": "   "},
        {"text": "a" * 501},
        {"text": 5},
        {"text": "\ud83d"},
        {"text": "yes", "allow_over_budget": True},
        {"text": "yes", "confirmation_id": "0" * 32},
        {"text": "yes", "reply_to": "x" * 100},
    ],
)
def test_bad_input(api: TestClient, body: dict) -> None:
    headers = login(api) | {"Content-Type": "application/json"}
    response = api.post("/api/chat", headers=headers, content=json.dumps(body))
    assert response.status_code == 422
    # A refused message does not leave the chat busy.
    assert send(api, headers, "hello")[-1]["data"]["state"] == "done"


@pytest.mark.parametrize(
    "text", ["<script>alert(1)</script>", "a\nb\r\n\r\nevent: x", "😀", "\u0000"]
)
def test_odd_text_cannot_break_the_stream(api: TestClient, text: str) -> None:
    headers = login(api)
    assert send(api, headers, text)[-1]["data"]["state"] == "done"
    history = api.get("/api/chat", headers=headers).json()["history"]
    assert history[0]["text"] == text


def test_the_page(api: TestClient) -> None:
    page = api.get("/")
    assert page.status_code == 200
    policy = page.headers["content-security-policy"]
    assert "default-src 'none'" in policy and "unsafe-inline" not in policy
    # The policy blocks inline code, so there must not be any.
    assert not re.search(r"<script(?![^>]*\bsrc=)|<style|\sstyle=|\son\w+=", page.text)
    links = re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text)
    assert links
    for link in links:
        file = api.get(link)
        assert file.status_code == 200
        # Otherwise a browser may keep an old script after a deploy.
        assert file.headers["cache-control"] == "no-cache"
    script = api.get("/static/app.js").text
    for unsafe in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
    ):
        assert unsafe not in script


def test_the_other_parts_still_answer(api: TestClient) -> None:
    assert api.get("/healthz").json() == {"status": "ok"}
    assert api.get("/static/../main.py").status_code == 404
    assert api.post("/mcp", json={}).status_code in (401, 421)
