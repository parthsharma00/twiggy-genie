"""The MCP server: per-user bearer auth and, for now, one `ping` tool.

`ping` only proves the wiring. M3 replaces it with the 8 required tools.
"""

from anyio import to_thread
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from app.users import find_user


class DatabaseTokenVerifier(TokenVerifier):
    """Finds the user a bearer token belongs to. The SDK calls this on every /mcp request."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    async def verify_token(self, token: str) -> AccessToken | None:
        # In a thread, so a slow database does not hold up every other request.
        user_id = await to_thread.run_sync(self._find_user_id, token)
        if user_id is None:
            return None  # the SDK turns this into a 401
        return AccessToken(
            token=token, client_id="twiggy-genie", scopes=[], subject=user_id
        )

    def _find_user_id(self, token: str) -> str | None:
        with self._sessions() as session:
            user = find_user(session, token)
            return user.id if user else None


def current_user_id() -> str:
    """The user behind this request. Comes only from the verified token, never from a tool argument."""
    access = get_access_token()
    if access is None or access.subject is None:
        raise RuntimeError("tool called without a verified token")
    return access.subject


class PingResult(BaseModel):
    message: str
    user_id: str


def ping() -> PingResult:
    """Check that the server is reachable and which user the token belongs to."""
    return PingResult(message="pong", user_id=current_user_id())


def create_mcp_server(sessions: sessionmaker[Session]) -> MCPServer:
    server = MCPServer(
        "twiggy-genie",
        token_verifier=DatabaseTokenVerifier(sessions),
        auth=AuthSettings(
            # The SDK requires an issuer, but nothing publishes it: we have no OAuth server.
            issuer_url="https://unused.invalid",
            # None means no OAuth metadata, so the 401's Bearer challenge has no `resource_metadata` link.
            resource_server_url=None,
        ),
        log_level=None,  # leave logging setup to uvicorn
    )
    server.tool()(ping)
    return server
