"""Check a deployed server from the outside. It creates test users and orders there.

Run from the repo root: python scripts/check_live.py https://your-service.onrender.com
Add --cold to only time the first requests after the server has been idle.
"""

import asyncio
import json
import sys
import time
from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

TIMEOUT = 150  # a sleeping free server can take a minute to start
DIETS = ("veg", "jain", "eggetarian", "nonveg")
TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
failures = []


def check(name: str, passed: bool, shown: object = "") -> None:
    print(f"{'PASS' if passed else 'FAIL'}  {name}  {shown}")
    if not passed:
        failures.append(name)


async def new_token(http: httpx2.AsyncClient, diet: str, city: str) -> str:
    body = {"diet": diet, "allergens": ["peanut"], "city": city}
    response = await http.post("/api/eval/token", json=body)
    response.raise_for_status()
    return response.json()["token"]


@asynccontextmanager
async def connect(url: str, token: str, mode: str = "auto"):
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(headers=headers, timeout=TIMEOUT) as http:
        transport = streamable_http_client(f"{url}/mcp", http_client=http)
        async with Client(transport, mode=mode) as client:
            yield client


async def check_rest(http: httpx2.AsyncClient) -> None:
    response = await http.get("/healthz")
    check("GET /healthz", response.status_code == 200, response.text)
    for diet in DIETS:
        token = await new_token(http, diet, "Mumbai")
        headers = {"Authorization": f"Bearer {token}"}
        profile = (await http.get("/api/profile", headers=headers)).json()
        shown = {key: profile[key] for key in ("diet", "allergens", "city")}
        wanted = {"diet": diet, "allergens": ["peanut"], "city": "Mumbai"}
        check(f"POST /api/eval/token, {diet}", shown == wanted, shown)


async def check_auth(http: httpx2.AsyncClient) -> None:
    for name, headers in (
        ("no token", {}),
        ("wrong token", {"Authorization": "Bearer wrong"}),
    ):
        response = await http.post("/mcp", json={}, headers=headers)
        challenge = response.headers.get("WWW-Authenticate", "")
        passed = response.status_code == 401 and challenge.startswith("Bearer")
        check(f"/mcp, {name}", passed, f"{response.status_code} {challenge}")


async def check_tools(url: str, http: httpx2.AsyncClient) -> None:
    for mode in ("legacy", "2026-07-28"):
        token = await new_token(http, "nonveg", "Mumbai")
        async with connect(url, token, mode) as client:
            names = {tool.name for tool in (await client.list_tools()).tools}
            check(f"/mcp {client.protocol_version}, 8 tools", names == TOOLS)
            result = await client.call_tool("add_to_cart", {"dish_id": "D0001"})
            cart = result.structured_content or {}
            warnings = [warning["code"] for warning in cart.get("warnings", [])]
            passed = cart.get("total") == 343 and warnings == ["DIFFERENT_CITY"]
            shown = f"total Rs {cart.get('total')}, {warnings}"
            check("add_to_cart D0001 for a user in Mumbai", passed, shown)


async def check_order(url: str, http: httpx2.AsyncClient) -> None:
    """A full order, with simultaneous calls to test the database lock."""
    token = await new_token(http, "nonveg", "Bengaluru")
    async with connect(url, token) as client:
        add = [client.call_tool("add_to_cart", {"dish_id": "D0001"}) for _ in range(10)]
        await asyncio.gather(*add)
        cart = (await client.call_tool("view_cart", {})).structured_content
        qty = cart["lines"][0]["qty"]
        check("10 adds at once are all counted", qty == 10, f"qty {qty}")

        one = {"dish_id": "D0001", "replace_cart": True}
        await client.call_tool("add_to_cart", one)
        preview = (await client.call_tool("preview_order", {})).structured_content
        order_id = {"confirmation_id": preview["confirmation_id"]}
        place = [client.call_tool("place_order", order_id) for _ in range(10)]
        results = await asyncio.gather(*place)
        problems = [r.content[0].text for r in results if r.is_error]
        ids = {r.structured_content["order_id"] for r in results if not r.is_error}
        passed = len(ids) == 1 and not problems
        shown = f"{len(ids)} order, {len(problems)} errors"
        check("10 place_order calls at once make one order", passed, shown)

        order = {"order_id": ids.pop()}
        tracked = (await client.call_tool("track_order", order)).structured_content
        check("track_order", tracked["total"] == 343, tracked["status"])
        done = (await client.call_tool("cancel_order", order)).structured_content
        check("cancel_order", done["status"] == "CANCELLED", done["status"])

        refused = await client.call_tool("place_order", {"confirmation_id": "x"})
        code = json.loads(refused.content[0].text)["error"]["code"]
        check("a refusal has a code", code == "CONFIRMATION_INVALID", code)


async def say(http: httpx2.AsyncClient, headers: dict, text: str) -> dict:
    """Send one chat message. Returns the last event, with the names of all events and the reply."""
    names, reply, end = [], "", {}
    request = {"headers": headers, "json": {"text": text}}
    async with http.stream("POST", "/api/chat", **request) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if line.startswith("event: "):
                names.append(line.removeprefix("event: "))
            elif line.startswith("data: "):
                end = json.loads(line.removeprefix("data: "))
                reply += end.get("text", "")
    return end | {"names": names, "reply": reply}


async def check_chat(http: httpx2.AsyncClient) -> None:
    page = await http.get("/")
    passed = page.status_code == 200 and "Twiggy Genie" in page.text
    check("the web page", passed, page.status_code)

    token = await new_token(http, "nonveg", "Bengaluru")
    headers = {"Authorization": f"Bearer {token}"}

    async def orders() -> list[dict]:
        return (await http.get("/api/orders", headers=headers)).json()

    end = await say(http, headers, "9 masala dosas, I am allergic to soy")
    kind = (end.get("question") or {}).get("kind")
    check(
        "chat shows a preview and asks",
        kind == "place" and "preview" in end["names"],
        kind,
    )
    end = await say(http, headers, "yes")
    kind = (end.get("question") or {}).get("kind")
    passed = kind == "high_value" and await orders() == []
    check("chat asks again above Rs 2,000", passed, kind)
    end = await say(http, headers, "yes")
    placed = await orders()
    passed = len(placed) == 1 and end.get("stage") == "PLACED"
    check("chat places the order after the second yes", passed, end.get("stage"))
    chat = (await http.get("/api/chat", headers=headers)).json()
    check("chat is saved", len(chat["history"]) == 6 and chat["limits"] == ["no soy"])


async def time_first_requests(url: str, http: httpx2.AsyncClient) -> None:
    start = time.perf_counter()
    token = await new_token(http, "veg", "Mumbai")
    print(f"first  /api/eval/token  {time.perf_counter() - start:6.2f} s")
    for label in ("first ", "second"):
        start = time.perf_counter()
        async with connect(url, token) as client:
            await client.call_tool("view_cart", {})
        print(f"{label} /mcp view_cart   {time.perf_counter() - start:6.2f} s")
    start = time.perf_counter()
    await new_token(http, "veg", "Mumbai")
    print(f"second /api/eval/token  {time.perf_counter() - start:6.2f} s")


async def main(url: str, cold: bool) -> None:
    async with httpx2.AsyncClient(base_url=url, timeout=TIMEOUT) as http:
        if cold:
            await time_first_requests(url, http)
            return
        await check_rest(http)
        await check_auth(http)
        await check_tools(url, http)
        await check_order(url, http)
        await check_chat(http)
    print(f"\n{len(failures)} failed: {failures}" if failures else "\nAll passed")


if __name__ == "__main__":
    options = [arg for arg in sys.argv[1:] if arg != "--cold"]
    if len(options) != 1:
        sys.exit(__doc__)
    asyncio.run(main(options[0].rstrip("/"), "--cold" in sys.argv))
    sys.exit(1 if failures else 0)
