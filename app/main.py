"""The one FastAPI service: REST routes first, then the MCP server."""

import os
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager

from fastapi import FastAPI
from mcp.server.transport_security import TransportSecuritySettings

from app.mcp_server import create_mcp_server


def create_app(tokens: Mapping[str, str], allowed_hosts: Sequence[str]) -> FastAPI:
    """Build a new app. A function, because an MCP session manager can only be started once."""
    mcp = create_mcp_server(tokens)
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        # Keep no sessions in memory, so a restart cannot break a connected client.
        stateless_http=True,
        # Any other Host header gets a 421.
        transport_security=TransportSecuritySettings(allowed_hosts=list(allowed_hosts)),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # FastAPI does not run a mounted app's own lifespan, so start the session manager here.
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="Twiggy Genie", lifespan=lifespan)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    # Last, because a mount at "/" matches every path that no route above has taken.
    app.mount("/", mcp_app)
    return app


def allowed_hosts_from_env() -> list[str]:
    value = os.environ.get("ALLOWED_HOSTS", "localhost:*,127.0.0.1:*")
    return [host.strip() for host in value.split(",") if host.strip()]


# No tokens exist until M1 adds users, so /mcp answers 401 to everyone for now.
app = create_app(tokens={}, allowed_hosts=allowed_hosts_from_env())
