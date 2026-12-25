"""Demo for M0: start the app, then call `ping` as two users over both protocol versions.

Run from the repo root: python scripts/demo_m0.py
"""

import asyncio
import secrets
import socket

import httpx2
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.main import create_app


async def main() -> None:
    tokens = {secrets.token_urlsafe(16): name for name in ("asha", "ravi")}
    app = create_app(tokens, allowed_hosts=["127.0.0.1:*"])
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

        for token, name in tokens.items():
            for mode in ("legacy", "2026-07-28"):
                headers = {"Authorization": f"Bearer {token}"}
                async with httpx2.AsyncClient(headers=headers) as http:
                    transport = streamable_http_client(f"{url}/mcp", http_client=http)
                    async with Client(transport, mode=mode) as client:
                        result = await client.call_tool("ping")
                        version = client.protocol_version
                print(f"ping as {name}, {version} -> {result.structured_content}")

        server.should_exit = True
        await serving


if __name__ == "__main__":
    asyncio.run(main())
