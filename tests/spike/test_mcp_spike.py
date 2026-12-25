"""M0 spike: one bearer-authenticated MCP tool, mounted in FastAPI, called over real HTTP.

A real uvicorn server is used, not an in-process client, so the Host header check and the lifespan are tested too.
"""

import secrets
import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager

import anyio
import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.main import allowed_hosts_from_env, create_app

pytestmark = pytest.mark.anyio

TOKENS = {secrets.token_urlsafe(16): "user-a", secrets.token_urlsafe(16): "user-b"}
TOKEN_A, TOKEN_B = TOKENS

HANDSHAKE = "2025-11-25"  # newest version that starts with `initialize`
STATELESS = "2026-07-28"  # no handshake: every request stands alone
# (client mode, protocol version it must end up speaking)
ERAS = [("legacy", HANDSHAKE), (STATELESS, STATELESS)]

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "raw-http-test", "version": "0"},
    },
}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="module")
def base_url() -> Iterator[str]:
    app = create_app(tokens=TOKENS, allowed_hosts=["127.0.0.1:*", "genie.example"])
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
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(headers=headers, timeout=10) as http:
        transport = streamable_http_client(f"{base_url}/mcp", http_client=http)
        async with Client(transport, mode=mode) as client:
            yield client


def post_initialize(base_url: str, **headers: str) -> httpx2.Response:
    """Send the older handshake by hand, without the SDK's client."""
    accept = {"Accept": "application/json, text/event-stream"}
    return httpx2.post(f"{base_url}/mcp", json=INITIALIZE, headers=accept | headers)


@pytest.mark.parametrize(("mode", "version"), [*ERAS, ("auto", STATELESS)])
async def test_valid_token_calls_the_tool(base_url: str, mode: str, version: str):
    async with connect(base_url, TOKEN_A, mode) as client:
        assert client.protocol_version == version
        result = await client.call_tool("ping")
    assert not result.is_error
    assert result.structured_content == {"message": "pong", "user_id": "user-a"}


@pytest.mark.parametrize(("mode", "version"), ERAS)
async def test_each_token_sees_only_its_own_user(
    base_url: str, mode: str, version: str
):
    seen: dict[str, set[str]] = {TOKEN_A: set(), TOKEN_B: set()}

    async def call_repeatedly(token: str) -> None:
        async with connect(base_url, token, mode) as client:
            assert client.protocol_version == version
            for _ in range(10):
                result = await client.call_tool("ping")
                seen[token].add(result.structured_content["user_id"])

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(call_repeatedly, TOKEN_A)
        tasks.start_soon(call_repeatedly, TOKEN_B)

    assert seen == {TOKEN_A: {"user-a"}, TOKEN_B: {"user-b"}}


@pytest.mark.parametrize(("mode", "version"), ERAS)
async def test_tools_list_has_the_typed_output_schema(
    base_url: str, mode: str, version: str
):
    async with connect(base_url, TOKEN_A, mode) as client:
        assert client.protocol_version == version
        tools = (await client.list_tools()).tools
    assert [tool.name for tool in tools] == ["ping"]
    schema = tools[0].output_schema
    assert schema["type"] == "object"
    assert {name: p["type"] for name, p in schema["properties"].items()} == {
        "message": "string",
        "user_id": "string",
    }
    assert set(schema["required"]) == {"message", "user_id"}
    # The user comes from the token, so there is no argument to fake it with.
    assert tools[0].input_schema.get("properties", {}) == {}


def test_older_handshake_works_without_the_sdk_client(base_url: str):
    response = post_initialize(base_url, Authorization=f"Bearer {TOKEN_A}")
    assert response.status_code == 200
    assert '"protocolVersion":"2025-06-18"' in response.text


@pytest.mark.parametrize("version", [None, STATELESS])
@pytest.mark.parametrize(
    "authorization",
    [None, "Bearer wrong", "Bearer", f"Basic {TOKEN_A}", TOKEN_A],
    ids=["no header", "bad token", "empty token", "wrong scheme", "no scheme"],
)
def test_missing_or_bad_token_is_a_plain_401(
    base_url: str, authorization: str | None, version: str | None
):
    headers = {"Authorization": authorization, "MCP-Protocol-Version": version}
    sent = {name: value for name, value in headers.items() if value is not None}
    response = post_initialize(base_url, **sent)
    assert response.status_code == 401
    challenge = response.headers["WWW-Authenticate"]
    assert challenge.startswith("Bearer")
    assert "resource_metadata" not in challenge


@pytest.mark.parametrize("suffix", ["", "/mcp"])
@pytest.mark.parametrize(
    "document", ["oauth-protected-resource", "oauth-authorization-server"]
)
def test_no_oauth_metadata_is_advertised(base_url: str, document: str, suffix: str):
    response = httpx2.get(f"{base_url}/.well-known/{document}{suffix}")
    assert response.status_code == 404


def test_rest_and_mcp_share_one_app(base_url: str):
    rest = httpx2.get(f"{base_url}/healthz")
    assert (rest.status_code, rest.json()) == (200, {"status": "ok"})
    mcp = post_initialize(base_url, Authorization=f"Bearer {TOKEN_A}")
    assert mcp.status_code == 200


@pytest.mark.parametrize("host", ["genie.example", "127.0.0.1:9"])
def test_mcp_answers_an_allowed_host(base_url: str, host: str):
    response = post_initialize(base_url, Authorization=f"Bearer {TOKEN_A}", Host=host)
    assert response.status_code == 200


@pytest.mark.parametrize("version", [HANDSHAKE, STATELESS])
def test_mcp_refuses_any_other_host(base_url: str, version: str):
    headers = {"Authorization": f"Bearer {TOKEN_A}", "MCP-Protocol-Version": version}
    response = post_initialize(base_url, Host="evil.example", **headers)
    assert response.status_code == 421


def test_allowed_hosts_come_from_the_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ALLOWED_HOSTS", "genie.example, localhost:*,")
    assert allowed_hosts_from_env() == ["genie.example", "localhost:*"]
    monkeypatch.delenv("ALLOWED_HOSTS")
    assert allowed_hosts_from_env() == ["localhost:*", "127.0.0.1:*"]
