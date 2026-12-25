"""The MCP wiring: bearer auth, both protocol versions and the mount in FastAPI, called over real HTTP.

A real uvicorn server is used, not an in-process client, so the Host header check and the lifespan are tested too.
"""

import secrets
from collections.abc import Iterator

import anyio
import httpx2
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from support import ERAS, HANDSHAKE, STATELESS, connect, run_server

from app.db import Base, Cart, CartItem, Token, User
from app.main import create_app
from app.settings import Settings
from app.users import hash_token

pytestmark = pytest.mark.anyio

TOKENS = {secrets.token_urlsafe(16): "user-a", secrets.token_urlsafe(16): "user-b"}
TOKEN_A, TOKEN_B = TOKENS
# Different carts show whose request it is.
QUANTITIES = {"user-a": 1, "user-b": 2}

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


@pytest.fixture(scope="module")
def base_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    path = tmp_path_factory.mktemp("spike") / "test.db"
    settings = Settings(
        database_url=f"sqlite:///{path.as_posix()}",
        allowed_hosts=("127.0.0.1:*", "genie.example"),
    )
    engine = create_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        for token, user_id in TOKENS.items():
            session.add(User(id=user_id, city="Pune", diet="veg", allergens=[]))
            session.flush()
            session.add(Token(token_hash=hash_token(token), user_id=user_id))
            session.add(Cart(user_id=user_id))
            session.flush()
            qty = QUANTITIES[user_id]
            session.add(CartItem(user_id=user_id, dish_id="D0001", qty=qty))
        session.commit()
    engine.dispose()
    with run_server(create_app(settings)) as url:
        yield url


def post_initialize(base_url: str, **headers: str) -> httpx2.Response:
    """Send the older handshake by hand, without the SDK's client."""
    accept = {"Accept": "application/json, text/event-stream"}
    return httpx2.post(f"{base_url}/mcp", json=INITIALIZE, headers=accept | headers)


@pytest.mark.parametrize(("mode", "version"), [*ERAS, ("auto", STATELESS)])
async def test_valid_token_calls_the_tool(base_url: str, mode: str, version: str):
    async with connect(base_url, TOKEN_A, mode) as client:
        assert client.protocol_version == version
        result = await client.call_tool("view_cart")
    assert not result.is_error
    assert result.structured_content["lines"][0]["qty"] == QUANTITIES["user-a"]


@pytest.mark.parametrize(("mode", "version"), ERAS)
async def test_each_token_sees_only_its_own_user(
    base_url: str, mode: str, version: str
):
    seen: dict[str, set[int]] = {TOKEN_A: set(), TOKEN_B: set()}

    async def call_repeatedly(token: str) -> None:
        async with connect(base_url, token, mode) as client:
            assert client.protocol_version == version
            for _ in range(10):
                result = await client.call_tool("view_cart")
                seen[token].add(result.structured_content["lines"][0]["qty"])

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(call_repeatedly, TOKEN_A)
        tasks.start_soon(call_repeatedly, TOKEN_B)

    assert seen == {TOKEN_A: {1}, TOKEN_B: {2}}


async def test_mcp_and_rest_agree_on_who_a_token_is(live_url: str):
    body = {"diet": "veg", "allergens": [], "city": "Pune"}
    token = httpx2.post(f"{live_url}/api/eval/token", json=body).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    item = {"dish_id": "D0001", "qty": 3}
    cart = httpx2.post(f"{live_url}/api/cart/items", headers=headers, json=item).json()
    assert cart["total"] > 0
    async with connect(live_url, token, "auto") as client:
        result = await client.call_tool("view_cart")
    assert result.structured_content == cart


@pytest.mark.parametrize(("mode", "version"), ERAS)
async def test_tools_list_has_the_typed_output_schema(
    base_url: str, mode: str, version: str
):
    async with connect(base_url, TOKEN_A, mode) as client:
        assert client.protocol_version == version
        tools = (await client.list_tools()).tools
    assert {tool.name for tool in tools} == {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
    view_cart = next(tool for tool in tools if tool.name == "view_cart")
    schema = view_cart.output_schema
    assert schema["type"] == "object"
    assert schema["properties"]["lines"]["type"] == "array"
    assert schema["properties"]["total"]["type"] == "integer"
    fields = {"restaurant_id", "restaurant_name", "lines", "total", "warnings"}
    assert set(schema["required"]) == fields
    # The user comes from the token, so there is no argument to fake it with.
    assert view_cart.input_schema.get("properties", {}) == {}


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
