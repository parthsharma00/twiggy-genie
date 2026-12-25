"""A person talking to Genie. No network and no model, unless a test passes one."""

from collections.abc import Callable
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient
from support import login


@dataclass
class Turn:
    """Everything that came back for one message."""

    events: list[tuple[str, dict]]

    def of(self, name: str) -> list[dict]:
        return [data for event, data in self.events if event == name]

    @property
    def text(self) -> str:
        return "".join(data["text"] for data in self.of("token"))

    @property
    def end(self) -> dict:
        last = self.of("status")[-1]
        assert last["state"] == "done", last
        return last

    @property
    def question(self) -> dict | None:
        return self.end["question"]

    @property
    def asks(self) -> str | None:
        return self.question["kind"] if self.question else None

    @property
    def tools(self) -> list[str]:
        return [data["name"] for data in self.of("tool_call")]


@dataclass
class Person:
    api: TestClient
    headers: dict
    turns: list[Turn] = field(default_factory=list)

    @property
    def genie(self):
        return self.api.app.state.genie

    @property
    def user_id(self) -> str:
        return self.get("/api/profile")["user_id"]

    def say(self, text: str, reply_to: str | None = None) -> Turn:
        events: list[tuple[str, dict]] = []
        turn = self.genie.start(self.user_id)
        turn.run(text, reply_to, lambda name, data: events.append((name, data)))
        self.turns.append(Turn(events))
        return self.turns[-1]

    def get(self, path: str):
        response = self.api.get(path, headers=self.headers)
        assert response.status_code == 200, response.text
        return response.json()

    def put(self, dish_id: str, qty: int = 1) -> None:
        """Change the cart behind Genie's back, as another app would."""
        path = f"/api/cart/items/{dish_id}"
        response = self.api.put(path, headers=self.headers, json={"qty": qty})
        assert response.status_code == 200, response.text

    @property
    def cart(self) -> dict[str, int]:
        return {line["dish_id"]: line["qty"] for line in self.get("/api/cart")["lines"]}

    @property
    def orders(self) -> list[dict]:
        return self.get("/api/orders")


@pytest.fixture
def person(api: TestClient) -> Callable[..., Person]:
    return lambda **profile: Person(api, login(api, **profile))
