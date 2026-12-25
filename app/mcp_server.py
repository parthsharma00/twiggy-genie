"""The MCP server: per-user bearer auth and, for now, one `ping` tool.

`ping` only proves the wiring. M3 replaces it with the 8 required tools.
"""

from collections.abc import Mapping

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel


class TokenTable(TokenVerifier):
    """Looks tokens up in a dict of token -> user id. M1 replaces the dict with the database."""

    def __init__(self, tokens: Mapping[str, str]) -> None:
        self._tokens = tokens

    async def verify_token(self, token: str) -> AccessToken | None:
        user_id = self._tokens.get(token)
        if user_id is None:
            return None  # the SDK turns this into a 401
        return AccessToken(
            token=token, client_id="twiggy-genie", scopes=[], subject=user_id
        )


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


def create_mcp_server(tokens: Mapping[str, str]) -> MCPServer:
    server = MCPServer(
        "twiggy-genie",
        token_verifier=TokenTable(tokens),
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
