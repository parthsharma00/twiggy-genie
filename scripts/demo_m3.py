"""Demo for M3: the official MCP client orders food through the 8 tools, and is refused a few times.

Run from the repo root: python scripts/demo_m3.py
"""

import asyncio
import json
import socket
import tempfile

import httpx2
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.main import create_app
from app.settings import Settings


async def call(client: Client, tool: str, **arguments) -> dict:
    """Call a tool, print one line about the answer, and return it."""
    result = await client.call_tool(tool, arguments)
    shown = ", ".join(f"{key}={value}" for key, value in arguments.items())
    if result.is_error:
        error = json.loads(result.content[0].text)["error"]
        print(f"  {tool}({shown[:40]}) refused: {error['code']}. {error['hint']}")
        return error
    answer = result.structured_content
    known = ("status", "total", "eta_minutes", "requires_extra_confirmation")
    facts = ", ".join(f"{key}={answer[key]}" for key in known if key in answer)
    print(f"  {tool}({shown[:40]}) -> {facts or 'ok'}")
    return answer


async def shop(client: Client) -> None:
    print("Tools:", ", ".join(tool.name for tool in (await client.list_tools()).tools))

    print("\nA vegetarian who avoids peanuts, budget Rs 2,500:")
    found = await call(client, "search_restaurants", min_spice=4, max_price=300)
    menu = await call(client, "get_menu", restaurant_id=found["restaurants"][0]["id"])
    print(f"  the menu has {len(menu['dishes'])} dishes, this user may order", end=" ")
    print(sum(dish["allowed"] for dish in menu["dishes"]))

    print("\nRefusals:")
    await call(client, "add_to_cart", dish_id="D0002")
    await call(client, "add_to_cart", dish_id="D0001", quantity=3)
    await call(client, "place_order", confirmation_id="made-up")

    print("\nAn order above Rs 2,000:")
    await call(client, "add_to_cart", dish_id="D0001", qty=6)
    preview = await call(client, "preview_order")
    confirmation_id = preview["confirmation_id"]
    await call(client, "place_order", confirmation_id=confirmation_id)
    order = await call(client, "place_order", confirmation_id=confirmation_id)
    again = await call(client, "place_order", confirmation_id=confirmation_id)
    print("  the same order again:", again["order_id"] == order["order_id"])
    await call(client, "track_order", order_id=order["order_id"])
    await call(client, "cancel_order", order_id=order["order_id"])


async def main() -> None:
    folder = tempfile.mkdtemp()  # a throwaway database
    app = create_app(Settings(database_url=f"sqlite:///{folder}/demo.db"))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started and not serving.done():
            await asyncio.sleep(0.02)

        profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}
        async with httpx2.AsyncClient() as http:
            body = profile | {"budget": 2500}
            created = await http.post(f"{url}/api/eval/token", json=body)
            http.headers["Authorization"] = f"Bearer {created.json()['token']}"
            transport = streamable_http_client(f"{url}/mcp", http_client=http)
            async with Client(transport) as client:
                await shop(client)

        server.should_exit = True
        await serving


if __name__ == "__main__":
    asyncio.run(main())
