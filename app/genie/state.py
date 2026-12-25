"""What Genie remembers about one user's chat. It lives in the database, so a restart loses nothing."""

import secrets
from datetime import datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel, Field
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.catalog import Allergen
from app.db import Chat
from app.errors import ShopError
from app.genie.reader import Message
from app.policy import Diet

LEASE = timedelta(seconds=60)  # longer than any message can take
KEEP_MESSAGES = 40


class Stage(StrEnum):
    BROWSING = "BROWSING"
    CART_BUILDING = "CART_BUILDING"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    PLACED = "PLACED"


class Option(BaseModel):
    dish_id: str
    name: str
    detail: str


class Question(BaseModel):
    """The one thing Genie is waiting to hear. A yes counts only for the question it answers."""

    id: str = Field(default_factory=lambda: secrets.token_hex(4))
    # place, over_budget, high_value, replace_cart, choose, which, what, allergy or cancel_order
    kind: str
    text: str
    options: list[Option] = []


class Line(BaseModel):
    role: str  # user or genie
    text: str
    private: bool = False  # may hold an address, so the model never gets it


class ChatState(BaseModel):
    stage: Stage = Stage.BROWSING
    history: list[Line] = []

    # Limits the user stated in this chat. They can only grow, until the chat is started again.
    diet: Diet | None = None
    allergens: frozenset[Allergen] = frozenset()
    avoid: list[str] = []
    unchecked: list[str] = []
    not_spicy: bool = False  # a taste, so asking for something spicy ends it

    question: Question | None = None
    asked: bool = False  # one clarifying question per request
    to_add: list[tuple[str, int]] = []  # dishes that wait for "start a new cart?"
    edit: Message | None = (
        None  # the message that waits for "which dish?" or "which allergy?"
    )
    qty: int | None = None  # "make it two", said before there was a dish
    order_id: str | None = None  # the order that waits for "really cancel?"

    last_items: list[str] = []  # dish ids that "it" can mean
    preview: dict | None = None  # the card on screen
    confirmation_id: str | None = None  # stays on the server
    to_agree: list[str] = []  # questions that still need their own yes
    agreed: list[str] = []


def claim(session: Session, user_id: str, now: datetime) -> tuple[ChatState, datetime]:
    """Open the chat for one message. A second message at the same time is refused."""
    until = now + LEASE
    free = or_(Chat.busy_until.is_(None), Chat.busy_until <= now)
    # One statement, so that two requests cannot both find the chat free.
    claimed = session.execute(
        update(Chat).where(Chat.user_id == user_id, free).values(busy_until=until)
    )
    if claimed.rowcount == 0:
        try:
            session.add(Chat(user_id=user_id, state={}, busy_until=until))
            session.flush()
        except IntegrityError:  # the row exists, so the chat is busy
            session.rollback()
            raise ShopError(
                "CHAT_BUSY", "Genie is still answering the last message."
            ) from None
    state = load(session, user_id)
    session.commit()
    return state, until


def load(session: Session, user_id: str) -> ChatState:
    saved = session.scalar(select(Chat.state).where(Chat.user_id == user_id))
    return ChatState.model_validate(saved or {})


def save(session: Session, user_id: str, state: ChatState, until: datetime) -> None:
    """Save and let the next message in. Does nothing if the claim ran out and someone else has it."""
    state.history = state.history[-KEEP_MESSAGES:]
    session.execute(
        update(Chat)
        .where(Chat.user_id == user_id, Chat.busy_until == until)
        .values(state=state.model_dump(mode="json"), busy_until=None)
    )
    session.commit()
