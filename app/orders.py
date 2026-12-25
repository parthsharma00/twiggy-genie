"""Preview, place, track and cancel. An order is made only from a preview the user has seen."""

import hashlib
import json
import re
import secrets
import uuid
from datetime import datetime, timedelta
from enum import StrEnum
from math import ceil
from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.cart import (
    CartLineView,
    CartView,
    cart_items,
    delete_items,
    locked_user,
    require_allowed,
    view_cart,
)
from app.db import Confirmation, Order, User
from app.errors import ShopError
from app.eta import eta_minutes
from app.policy import EXTRA_CONFIRMATION_ABOVE, needs_extra_confirmation
from app.shop import Notice, Shop
from app.users import display_address, user_location

CONFIRMATION_LIFETIME = timedelta(minutes=10)
ACCEPTED_AFTER = 1  # minutes
PREPARING_AFTER = 3


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class Preview(CartView):
    confirmation_id: str
    expires_at: datetime
    address: str
    eta_minutes: int
    requires_extra_confirmation: bool


class OrderView(BaseModel):
    order_id: str
    status: OrderStatus
    restaurant_id: str
    restaurant_name: str
    lines: list[CartLineView]
    total: int
    address: str
    placed_at: datetime
    eta_minutes: int
    minutes_left: int | None  # None for a cancelled order


def preview_order(shop: Shop, session: Session, user_id: str) -> Preview:
    """Check everything, and save what the user is about to see under a new confirmation id."""
    with locked_user(session, user_id) as user:
        cart = view_cart(shop, session, user)
        if not cart.lines:
            raise ShopError("CART_EMPTY", "The cart is empty.")
        _require_all_allowed(shop, session, user)
        if _over_budget(user, cart.total):
            message = (
                f"The total of Rs {cart.total} is above the budget of Rs {user.budget}."
            )
            cart.warnings.append(Notice(code="OVER_BUDGET", message=message))

        confirmation = Confirmation(
            id=secrets.token_hex(16),  # 128 random bits
            user_id=user_id,
            fingerprint=_fingerprint(shop, user, cart),
            expires_at=shop.now() + CONFIRMATION_LIFETIME,
        )
        session.add(confirmation)
        return Preview(
            **cart.model_dump(),
            confirmation_id=confirmation.id,
            expires_at=confirmation.expires_at,
            address=display_address(user),
            eta_minutes=_prep_and_eta(shop, user, cart)[1],
            requires_extra_confirmation=needs_extra_confirmation(cart.total),
        )


def place_order(
    shop: Shop,
    session: Session,
    user_id: str,
    confirmation_id: str,
    *,
    allow_over_budget: bool = False,
) -> OrderView:
    """Turn a preview into an order. Calling again with the same id returns the same order.

    `allow_over_budget` is only for the Genie gateway, after the user's own yes. No route or tool has it.
    """
    with locked_user(session, user_id) as user:
        confirmation = _find_own(session, Confirmation, confirmation_id, user_id)
        if confirmation is None:
            raise ShopError(
                "CONFIRMATION_INVALID", "This confirmation id is not valid."
            )

        order = session.scalar(
            select(Order).where(Order.confirmation_id == confirmation.id)
        )
        if order is not None:
            return _order_view(shop, order)
        if shop.now() >= confirmation.expires_at:
            raise ShopError("CONFIRMATION_EXPIRED", "This confirmation has expired.")

        cart = view_cart(shop, session, user)
        if _fingerprint(shop, user, cart) != confirmation.fingerprint:
            raise ShopError("CART_CHANGED", "The order is not what was previewed.")
        _require_all_allowed(shop, session, user)
        if _over_budget(user, cart.total) and not allow_over_budget:
            message = (
                f"The total of Rs {cart.total} is above the budget of Rs {user.budget}."
            )
            raise ShopError("OVER_BUDGET", message)

        # Last, so that any other error leaves the first ask unused.
        ask_again = needs_extra_confirmation(cart.total) and not confirmation.asked
        if ask_again:
            confirmation.asked = True
        else:
            order = _save_order(shop, session, user, cart, confirmation)

    # Outside the block, because an error inside it would undo `asked`.
    if ask_again:
        message = (
            f"The total of Rs {cart.total} is above Rs {EXTRA_CONFIRMATION_ABOVE}."
        )
        raise ShopError("HIGH_VALUE_CONFIRMATION_REQUIRED", message)
    return _order_view(shop, order)


def track_order(shop: Shop, session: Session, user_id: str, order_id: str) -> OrderView:
    return _order_view(shop, _get_order(session, user_id, order_id))


def list_orders(shop: Shop, session: Session, user_id: str) -> list[OrderView]:
    query = select(Order).where(Order.user_id == user_id)
    rows = session.scalars(query.order_by(Order.placed_at.desc(), Order.id))
    return [_order_view(shop, order) for order in rows]


def cancel_order(
    shop: Shop, session: Session, user_id: str, order_id: str
) -> OrderView:
    """Allowed until the kitchen starts. Cancelling a cancelled order changes nothing."""
    with locked_user(session, user_id):
        order = _get_order(session, user_id, order_id)
        status = _order_view(shop, order).status
        if status in (OrderStatus.PLACED, OrderStatus.ACCEPTED):
            order.cancelled_at = shop.now()
        elif status != OrderStatus.CANCELLED:
            message = f"The order is already {status}."
            raise ShopError("ORDER_NOT_CANCELLABLE", message)
        return _order_view(shop, order)


def order_status(
    placed_at: datetime, prep: int, eta: int, now: datetime, time_scale: float
) -> OrderStatus:
    """Worked out from the time, so there is no background job that could stop or fall behind."""
    minutes = _minutes_since(placed_at, now, time_scale)
    if minutes >= eta:
        return OrderStatus.DELIVERED
    if minutes >= prep:
        return OrderStatus.OUT_FOR_DELIVERY
    if minutes >= PREPARING_AFTER:
        return OrderStatus.PREPARING
    if minutes >= ACCEPTED_AFTER:
        return OrderStatus.ACCEPTED
    return OrderStatus.PLACED


def _minutes_since(start: datetime, now: datetime, time_scale: float) -> float:
    return (now - start).total_seconds() / 60 * time_scale


def _over_budget(user: User, total: int) -> bool:
    return user.budget is not None and total > user.budget


def _require_all_allowed(shop: Shop, session: Session, user: User) -> None:
    items = cart_items(session, user.id)
    for item in items:
        require_allowed(shop, user, items, shop.catalog.dishes[item.dish_id], item.qty)


def _fingerprint(shop: Shop, user: User, cart: CartView) -> str:
    """A hash of everything the user agreed to. If any of it changes, so does the hash."""
    agreed = {
        "lines": [[line.dish_id, line.qty, line.price] for line in cart.lines],
        "address": display_address(user),
        "location": user_location(user, shop.catalog),
    }
    return hashlib.sha256(json.dumps(agreed, sort_keys=True).encode()).hexdigest()


def _prep_and_eta(shop: Shop, user: User, cart: CartView) -> tuple[int, int]:
    """The slowest dish's minutes, and the minutes until delivery."""
    prep = [shop.catalog.dishes[line.dish_id].prep_minutes for line in cart.lines]
    km = shop.km_to(user, shop.catalog.restaurants[cart.restaurant_id])
    return max(prep), eta_minutes(prep, km)


def _save_order(
    shop: Shop, session: Session, user: User, cart: CartView, confirmation: Confirmation
) -> Order:
    now = shop.now()
    prep, eta = _prep_and_eta(shop, user, cart)
    order = Order(
        id=uuid.uuid4().hex,
        user_id=user.id,
        confirmation_id=confirmation.id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=cart.restaurant_name,
        lines=[line.model_dump() for line in cart.lines],
        total=cart.total,
        address=display_address(user),
        placed_at=now,
        prep_minutes=prep,
        eta_minutes=eta,
    )
    session.add(order)
    delete_items(session, user.id)
    # An older preview of the same cart must not become a second order later.
    session.execute(
        update(Confirmation)
        .where(Confirmation.user_id == user.id, Confirmation.expires_at > now)
        .values(expires_at=now)
    )
    session.flush()
    return order


Row = TypeVar("Row", Confirmation, Order)


def _find_own(
    session: Session, table: type[Row], row_id: str, user_id: str
) -> Row | None:
    """A row by id, but only if it belongs to this user. Someone else's looks like it does not exist."""
    if not re.fullmatch("[0-9a-f]{32}", row_id):
        return None
    row = session.get(table, row_id)
    return row if row is not None and row.user_id == user_id else None


def _get_order(session: Session, user_id: str, order_id: str) -> Order:
    order = _find_own(session, Order, order_id, user_id)
    if order is None:
        raise ShopError("ORDER_NOT_FOUND", "No order with this id.")
    return order


def _order_view(shop: Shop, order: Order) -> OrderView:
    now = shop.now()
    if order.cancelled_at is not None:
        status, minutes_left = OrderStatus.CANCELLED, None
    else:
        status = order_status(
            order.placed_at,
            order.prep_minutes,
            order.eta_minutes,
            now,
            shop.time_scale,
        )
        passed = _minutes_since(order.placed_at, now, shop.time_scale)
        minutes_left = max(0, ceil(order.eta_minutes - passed))
    return OrderView(
        order_id=order.id,
        status=status,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        lines=order.lines,
        total=order.total,
        address=order.address,
        placed_at=order.placed_at,
        eta_minutes=order.eta_minutes,
        minutes_left=minutes_left,
    )
