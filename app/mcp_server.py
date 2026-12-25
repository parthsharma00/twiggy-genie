"""The MCP server: who may call it, and how it reports errors. The tools are in mcp_tools.py."""

import json
from typing import Any

from anyio import to_thread
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.types import CallToolResult, InputRequiredResult, TextContent
from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.errors import ShopError
from app.mcp_tools import INSTRUCTIONS, add_tools
from app.shop import Shop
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


class ShopServer(MCPServer):
    """Reports a refusal with its code and hint. The SDK alone would hide them, as it does for a crash."""

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context | None = None
    ) -> CallToolResult | InputRequiredResult:
        try:
            await self._refuse_unknown_arguments(name, arguments)
            return await super().call_tool(name, arguments, context)
        except ShopError as error:
            return _refusal(error)
        except ToolError as error:
            # The SDK wraps what a tool raised, and keeps the original as the cause.
            cause = error.__cause__
            if isinstance(cause, ShopError):
                return _refusal(cause)
            # The same error from inside a tool is a crash, not the caller's mistake.
            crashed = isinstance(error, UnexpectedToolError)
            if isinstance(cause, ValidationError) and not crashed:
                return _refusal(ShopError("INVALID_ARGUMENTS", _explain(cause)))
            raise  # the SDK logs a crash, and answers without any details

    async def _refuse_unknown_arguments(
        self, name: str, arguments: dict[str, Any]
    ) -> None:
        """The SDK drops them silently, so `quantity=3` instead of `qty=3` would add one dish."""
        for tool in await self.list_tools():
            if tool.name != name:
                continue
            valid = tool.input_schema.get("properties", {})
            unknown = ", ".join(sorted(arguments.keys() - valid.keys()))
            if unknown:
                message = f"Unknown arguments: {unknown}. Valid: {', '.join(valid) or 'none'}."
                raise ShopError("INVALID_ARGUMENTS", message)


def _refusal(error: ShopError) -> CallToolResult:
    # Only as text: structured content is meant to match the tool's output schema.
    text = json.dumps(error.to_dict())
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


def _explain(error: ValidationError) -> str:
    """Which argument is wrong and why, without the value that was sent."""
    problems = error.errors(
        include_url=False, include_input=False, include_context=False
    )
    return "; ".join(f"{'.'.join(map(str, p['loc']))}: {p['msg']}" for p in problems)


def create_mcp_server(sessions: sessionmaker[Session], shop: Shop) -> MCPServer:
    server = ShopServer(
        "twiggy-genie",
        instructions=INSTRUCTIONS,
        token_verifier=DatabaseTokenVerifier(sessions),
        auth=AuthSettings(
            # The SDK requires an issuer, but nothing publishes it: we have no OAuth server.
            issuer_url="https://unused.invalid",
            # None means no OAuth metadata, so the 401's Bearer challenge has no `resource_metadata` link.
            resource_server_url=None,
        ),
        log_level=None,  # leave logging setup to uvicorn
    )
    add_tools(server, sessions, shop)
    return server
