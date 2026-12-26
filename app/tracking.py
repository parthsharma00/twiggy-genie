"""Live order tracking: one order as a stream of server-sent events."""

from asyncio import sleep
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlalchemy.orm import Session, sessionmaker

from app.orders import OrderStatus, OrderView, track_order
from app.shop import Shop

LOOK_EVERY = 5  # seconds between two looks at the database
MAX_LOOKS = 120  # about 10 minutes; then the page opens a new stream
_OVER = (OrderStatus.DELIVERED, OrderStatus.CANCELLED)


def add_tracking_api(
    app: FastAPI,
    shop: Shop,
    sessions: sessionmaker[Session],
    DbSession: Any,
    CurrentUser: Any,
) -> None:
    def first_look(
        order_id: str, user: CurrentUser, session: DbSession
    ) -> tuple[str, OrderView]:
        """Runs before the stream starts, so that an unknown order is still a normal 404."""
        user_id = user.id
        view = track_order(shop, session, user_id, order_id)
        session.close()  # or it would hold a database connection as long as the stream
        return user_id, view

    def look_again(user_id: str, order_id: str) -> OrderView:
        """Borrows a database connection for one read only."""
        with sessions() as session:
            return track_order(shop, session, user_id, order_id)

    @app.get("/api/orders/{order_id}/events", response_class=EventSourceResponse)
    async def order_events(
        first: Annotated[tuple[str, OrderView], Depends(first_look)],
    ) -> AsyncIterator[ServerSentEvent]:
        """Send the order now, and again when its status or minutes left change.

        FastAPI adds a heartbeat, and cancels this function when the client leaves.
        """
        user_id, view = first
        yield ServerSentEvent(event="order", data=view)
        for _ in range(MAX_LOOKS):
            if view.status in _OVER:
                return
            await sleep(LOOK_EVERY)
            # In a thread, because a database read would stop every other request.
            latest = await run_in_threadpool(look_again, user_id, view.order_id)
            if (latest.status, latest.minutes_left) != (view.status, view.minutes_left):
                yield ServerSentEvent(event="order", data=latest)
            view = latest
