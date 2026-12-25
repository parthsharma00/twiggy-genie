"""Demo for M0: start the app, then read the cart of two users over both protocol versions.

Run from the repo root: python scripts/demo_m0.py
"""

import asyncio
import socket
import tempfile

import httpx2
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.main import create_app
from app.settings import Settings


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

        async with httpx2.AsyncClient() as http:
            rest = await http.get(f"{url}/healthz")
            print(f"GET  /healthz          -> {rest.status_code} {rest.text}")
            denied = await http.post(f"{url}/mcp", json={})
            challenge = denied.headers["WWW-Authenticate"]
            print(f"POST /mcp, no token    -> {denied.status_code} {challenge}")

            tokens = {}
            for name in ("asha", "ravi"):
                body = {"diet": "veg", "allergens": [], "city": "Pune"}
                created = await http.post(f"{url}/api/eval/token", json=body)
                token = created.json()["token"]
                tokens[token] = name
            item = {"dish_id": "D0001", "qty": 2}  # only the last user's cart
            headers = {"Authorization": f"Bearer {token}"}
            await http.post(f"{url}/api/cart/items", headers=headers, json=item)

        for token, name in tokens.items():
            for mode in ("legacy", "2026-07-28"):
                headers = {"Authorization": f"Bearer {token}"}
                async with httpx2.AsyncClient(headers=headers) as http:
                    transport = streamable_http_client(f"{url}/mcp", http_client=http)
                    async with Client(transport, mode=mode) as client:
                        result = await client.call_tool("view_cart")
                        version = client.protocol_version
                total = result.structured_content["total"]
                print(f"view_cart as {name}, {version} -> total Rs {total}")

        server.should_exit = True
        await serving


if __name__ == "__main__":
    asyncio.run(main())
