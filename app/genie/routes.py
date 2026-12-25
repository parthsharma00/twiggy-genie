"""The chat over HTTP. An answer is a stream of server-sent events."""

import asyncio
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Response
from fastapi.responses import FileResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from pydantic import Field, StringConstraints
from starlette.types import Scope

from app.genie.gateway import ChatView, Genie, Turn
from app.shop_api import Body

STATIC = Path(__file__).resolve().parent.parent / "static"
# Only our own files may run. Text from a menu or a model could never become code.
_PAGE_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:;"
    " base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
_Text = Annotated[str, StringConstraints(min_length=1, max_length=500, pattern=r"\S")]


class PageFiles(StaticFiles):
    """Browsers must ask whether a file changed, or they keep an old script after a deploy."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


class ChatMessage(Body):
    text: _Text
    # The question a yes or no is meant for, so that a double click cannot answer the next one.
    reply_to: str | None = Field(None, max_length=20)


def add_chat_api(app: FastAPI, genie: Genie, DbSession: Any, CurrentUser: Any) -> None:
    def start_turn(
        body: ChatMessage, user: CurrentUser, session: DbSession
    ) -> tuple[Turn, ChatMessage]:
        """Runs before the stream starts, so that a refusal can still be a normal 409."""
        user_id = user.id
        session.close()  # or it would hold a database connection while the model thinks
        return genie.start(user_id), body

    @app.post("/api/chat", response_class=EventSourceResponse)
    async def chat(
        started: Annotated[tuple[Turn, ChatMessage], Depends(start_turn)],
    ) -> AsyncIterator[ServerSentEvent]:
        """Answer one message. FastAPI adds a heartbeat whenever nothing is sent for a while."""
        turn, message = started
        events: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def put(event: tuple[str, dict] | None) -> None:
            loop.call_soon_threadsafe(events.put_nowait, event)

        def answer() -> None:
            try:
                turn.run(message.text, message.reply_to, lambda *event: put(event))
            finally:
                put(None)

        # In its own thread, so that the message is finished and saved even if the browser leaves.
        threading.Thread(target=answer).start()
        number = 0
        while (event := await events.get()) is not None:
            number += 1
            name, data = event
            yield ServerSentEvent(event=name, data=data, id=f"{turn.id}-{number}")

    @app.get("/api/chat")
    def get_chat(user: CurrentUser) -> ChatView:
        return genie.view(user.id)

    @app.delete("/api/chat")
    def new_chat(user: CurrentUser, session: DbSession) -> ChatView:
        user_id = user.id
        session.close()
        genie.reset(user_id)
        return genie.view(user_id)

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        headers = {"Content-Security-Policy": _PAGE_POLICY, "Cache-Control": "no-cache"}
        return FileResponse(STATIC / "index.html", headers=headers)

    app.mount("/static", PageFiles(directory=STATIC))
