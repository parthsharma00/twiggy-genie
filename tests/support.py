"""Helpers shared by the tests that need a real server."""

import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta

import httpx2
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.hours import IST

HANDSHAKE = "2025-11-25"  # newest version that starts with `initialize`
STATELESS = "2026-07-28"  # no handshake: every request stands alone
# (client mode, protocol version it must end up speaking)
ERAS = [("legacy", HANDSHAKE), (STATELESS, STATELESS)]


class FakeClock:
    """A clock that moves only when a test says so. Starts at noon in India."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 25, 12, 0, tzinfo=IST)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **parts: float) -> None:
        self.now += timedelta(**parts)


def login(api: TestClient, city: str = "Bengaluru", **changes) -> dict[str, str]:
    """Create a user with no limits, unless given, and return the header that identifies them."""
    body = {"diet": "nonveg", "allergens": [], "city": city} | changes
    response = api.post("/api/eval/token", json=body)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def error_code(response) -> str:
    """The code of a refused request. Fails if the request was not refused properly."""
    assert response.status_code in (404, 409), response.text
    error = response.json()["error"]
    assert error["message"] and error["hint"]
    return error["code"]


@contextmanager
def run_server(app: FastAPI) -> Iterator[str]:
    """Serve the app on a free local port and give its base URL."""
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))  # port 0: the OS picks a free one
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert thread.is_alive() and time.monotonic() < deadline, "no server"
                time.sleep(0.02)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)


@asynccontextmanager
async def connect(base_url: str, token: str, mode: str) -> AsyncIterator[Client]:
    """Connect the official MCP client with a bearer token."""
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(headers=headers, timeout=10) as http:
        transport = streamable_http_client(f"{base_url}/mcp", http_client=http)
        async with Client(transport, mode=mode) as client:
            yield client
