"""Live tracking: the order as a stream of server-sent events."""

import asyncio
import json
import threading
import time
from collections.abc import Callable

import httpx2
import pytest
from fastapi.testclient import TestClient
from support import FakeClock, error_code, login

from app import tracking
from app.orders import track_order


def place(api) -> tuple[dict[str, str], dict]:
    """A new user with an order that takes 34 minutes. Returns their header and the order."""
    user = login(api)
    dish = {"dish_id": "D0001"}
    assert api.post("/api/cart/items", headers=user, json=dish).status_code == 200
    shown = api.post("/api/orders/preview", headers=user).json()
    body = {"confirmation_id": shown["confirmation_id"]}
    response = api.post("/api/orders", headers=user, json=body)
    assert response.status_code == 200, response.text
    return user, response.json()


def follow(api: TestClient, user: dict, order: dict) -> list[dict]:
    """Read the stream until the server ends it."""
    response = api.get(f"/api/orders/{order['order_id']}/events", headers=user)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    seen = []
    for block in response.text.strip().split("\n\n"):
        name, data = block.split("\n")
        assert name == "event: order"
        seen.append(json.loads(data.removeprefix("data: ")))
    return seen


@pytest.fixture
def steps(monkeypatch) -> list[Callable[[], object]]:
    """What happens in each wait between two looks. Nobody really waits."""
    todo: list[Callable[[], object]] = []

    async def no_wait(seconds: float) -> None:
        assert seconds == tracking.LOOK_EVERY
        if todo:
            # In a thread, because a step may itself send a request to the app.
            await asyncio.to_thread(todo.pop(0))

    monkeypatch.setattr(tracking, "sleep", no_wait)
    return todo


def test_only_changes_are_sent_until_delivery(api, clock: FakeClock, steps):
    user, order = place(api)
    for seconds in (0, 20, 40, 120, 0, 420, 1440):
        steps.append(lambda seconds=seconds: clock.advance(seconds=seconds))
    seen = follow(api, user, order)
    assert seen[0] == order  # the same shape as GET /api/orders/{order_id}
    assert [(view["status"], view["minutes_left"]) for view in seen] == [
        ("PLACED", 34),
        ("ACCEPTED", 33),
        ("PREPARING", 31),
        ("OUT_FOR_DELIVERY", 24),
        ("DELIVERED", 0),
    ]
    assert steps == []


def test_minutes_alone_are_a_change(api, clock: FakeClock, steps, monkeypatch):
    monkeypatch.setattr(tracking, "MAX_LOOKS", 1)
    user, order = place(api)
    clock.advance(minutes=4)
    steps.append(lambda: clock.advance(minutes=1))
    seen = follow(api, user, order)
    assert [view["status"] for view in seen] == ["PREPARING", "PREPARING"]
    assert [view["minutes_left"] for view in seen] == [30, 29]


def test_the_stream_ends_when_the_order_is_cancelled(api, steps):
    user, order = place(api)
    url = f"/api/orders/{order['order_id']}/cancel"
    steps.append(lambda: api.post(url, headers=user))
    seen = follow(api, user, order)
    assert [view["status"] for view in seen] == ["PLACED", "CANCELLED"]


def test_a_finished_order_is_sent_once(api, clock: FakeClock, steps):
    user, order = place(api)
    clock.advance(hours=1)
    steps.append(lambda: pytest.fail("looked again"))
    assert [view["status"] for view in follow(api, user, order)] == ["DELIVERED"]


def test_a_stream_does_not_live_forever(api, steps, monkeypatch):
    monkeypatch.setattr(tracking, "MAX_LOOKS", 3)
    user, order = place(api)
    waits = []
    steps.extend([lambda: waits.append(1)] * 10)
    assert follow(api, user, order) == [order]  # nothing changed
    assert len(waits) == 3
    assert tracking.LOOK_EVERY == 5


def test_no_connection_is_held_and_the_loop_is_not_blocked(
    api, clock: FakeClock, steps, monkeypatch
):
    pool = api.app.state.sessions.kw["bind"].pool
    held, look_threads = [], []

    def spy(*args):
        look_threads.append(threading.current_thread())
        assert pool.checkedout() <= 1
        return track_order(*args)

    async def loop_thread() -> threading.Thread:
        return threading.current_thread()

    monkeypatch.setattr(tracking, "track_order", spy)
    user, order = place(api)
    steps.append(lambda: held.append(pool.checkedout()))
    steps.append(lambda: held.append(pool.checkedout()))
    steps.append(lambda: clock.advance(hours=1))
    follow(api, user, order)
    assert held == [0, 0]
    assert len(look_threads) == 4
    assert api.portal.call(loop_thread) not in look_threads


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_a_token_is_required(api: TestClient, headers: dict):
    _, order = place(api)
    response = api.get(f"/api/orders/{order['order_id']}/events", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_another_users_order_looks_like_it_does_not_exist(api: TestClient):
    _, order = place(api)
    ravi = login(api)
    stolen, invented, nonsense = (
        api.get(f"/api/orders/{order_id}/events", headers=ravi)
        for order_id in (order["order_id"], "0" * 32, "x")
    )
    assert error_code(stolen) == "ORDER_NOT_FOUND"
    assert stolen.headers["content-type"] == "application/json"
    assert stolen.json() == invented.json() == nonsense.json()


def test_looking_stops_when_the_client_leaves(live_url: str, monkeypatch):
    looks = []

    def spy(*args):
        looks.append(1)
        return track_order(*args)

    monkeypatch.setattr(tracking, "LOOK_EVERY", 0.02)
    monkeypatch.setattr(tracking, "track_order", spy)
    with httpx2.Client(base_url=live_url, timeout=10) as http:
        user, order = place(http)
        url = f"/api/orders/{order['order_id']}/events"
        with http.stream("GET", url, headers=user) as response:
            lines = response.iter_lines()  # kept, or it closes the connection
            assert next(lines) == "event: order"
            wait_until(lambda: len(looks) >= 3)
    before = -1
    deadline = time.monotonic() + 5
    while before != len(looks):
        assert time.monotonic() < deadline, "still looking"
        before = len(looks)
        time.sleep(0.2)  # ten looks, if it were still going


def wait_until(done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not done():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_the_page_follows_with_its_own_script(api: TestClient):
    page = api.get("/").text
    # After app.js, whose names it uses.
    assert page.index("/static/app.js") < page.index("/static/tracking.js")
    script = api.get("/static/tracking.js").text
    for unsafe in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert unsafe not in script
