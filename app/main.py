"""The one FastAPI service: REST routes first, then the MCP server."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import add_api, make_login
from app.catalog import load_catalog
from app.db import Base
from app.genie.gateway import Genie
from app.genie.llm import Models
from app.genie.routes import add_chat_api
from app.genie.trace import Trace
from app.mcp_server import create_mcp_server
from app.settings import Settings
from app.shop import Shop, utc_now
from app.shop_api import add_shop_api
from app.tracking import add_tracking_api


def create_app(settings: Settings, clock: Callable[[], datetime] = utc_now) -> FastAPI:
    """Build a new app. A function, because an MCP session manager can only be started once."""
    catalog = load_catalog()  # raises, and so stops startup, if any row is wrong
    shop = Shop(catalog, clock, settings.enforce_hours, settings.time_scale)
    engine = create_engine(
        settings.database_url,
        # Neon sleeps after 5 idle minutes and drops its connections. Test each one before use,
        # and replace any older than 4 minutes.
        pool_pre_ping=True,
        pool_recycle=240,
    )
    sessions = sessionmaker(engine, expire_on_commit=False)

    mcp = create_mcp_server(sessions, shop)
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        # Keep no sessions in memory, so a restart cannot break a connected client.
        stateless_http=True,
        # Any other Host header gets a 421.
        transport_security=TransportSecuritySettings(
            allowed_hosts=list(settings.allowed_hosts)
        ),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        Base.metadata.create_all(engine)  # creates only the tables that are missing
        # FastAPI does not run a mounted app's own lifespan, so start the session manager here.
        async with mcp.session_manager.run():
            yield
        engine.dispose()

    app = FastAPI(title="Twiggy Genie", lifespan=lifespan)

    @app.get("/healthz")
    def healthz() -> dict[str, str | list[str] | None]:
        """No database here: a keep-awake ping would wake it every time."""
        return {
            "status": "ok",
            "commit": settings.commit[:7] if settings.commit else None,
            "models": [provider.name for provider in settings.providers],
        }

    login = make_login(sessions)
    add_api(app, catalog, *login)
    add_shop_api(app, shop, *login)
    add_tracking_api(app, shop, sessions, *login)
    app.state.shop, app.state.sessions = shop, sessions  # for tests
    app.state.genie = Genie(
        shop,
        sessions,
        Models(settings.providers) if settings.providers else None,
        Trace(settings.trace_file) if settings.trace_file else None,
    )
    add_chat_api(app, app.state.genie, *login)

    # Last, because a mount at "/" matches every path that no route above has taken.
    app.mount("/", mcp_app)
    return app


app = create_app(Settings.from_env())
