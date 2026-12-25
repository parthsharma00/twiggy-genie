"""The cart: one per user, with dishes from one restaurant."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.catalog import Dish
from app.db import Cart, CartItem, User
from app.errors import ShopError
from app.policy import CartLine
from app.shop import Notice, Shop, city_notices


class CartLineView(BaseModel):
    dish_id: str
    name: str
    price: int
    qty: int
    line_total: int


class CartView(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    lines: list[CartLineView]
    total: int
    warnings: list[Notice]


@contextmanager
def locked_user(session: Session, user_id: str) -> Iterator[User]:
    """Every change to a user's cart or orders happens inside this block, one at a time.

    The update comes first on purpose: it makes Postgres lock the user's cart row, and SQLite lock the
    file. A second request waits there until the first has saved. Any error undoes the whole block.
    """
    try:
        session.execute(
            update(Cart).where(Cart.user_id == user_id).values(version=Cart.version + 1)
        )
        # Read the profile again, because it may have changed while we waited.
        yield session.get_one(User, user_id, populate_existing=True)
        session.commit()
    except BaseException:
        session.rollback()
        raise


def cart_items(session: Session, user_id: str) -> Sequence[CartItem]:
    query = (
        select(CartItem).where(CartItem.user_id == user_id).order_by(CartItem.dish_id)
    )
    return session.scalars(query.execution_options(populate_existing=True)).all()


def view_cart(shop: Shop, session: Session, user: User) -> CartView:
    lines = []
    restaurant = None
    for item in cart_items(session, user.id):
        dish = shop.catalog.dishes[item.dish_id]
        restaurant = shop.catalog.restaurants[dish.restaurant_id]
        lines.append(
            CartLineView(
                dish_id=dish.id,
                name=dish.name,
                price=dish.price,
                qty=item.qty,
                line_total=dish.price * item.qty,
            )
        )
    return CartView(
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        lines=lines,
        total=sum(line.line_total for line in lines),
        warnings=city_notices(user, restaurant) if restaurant else [],
    )


def add_to_cart(
    shop: Shop,
    session: Session,
    user_id: str,
    dish_id: str,
    qty: int = 1,
    replace_cart: bool = False,
) -> CartView:
    """Add `qty` more of a dish. With `replace_cart`, the old cart is emptied if the dish is allowed."""
    dish = _find_dish(shop, dish_id)
    with locked_user(session, user_id) as user:
        items = [] if replace_cart else cart_items(session, user_id)
        already = next((item.qty for item in items if item.dish_id == dish_id), 0)
        # A bad qty is checked on its own: 5 in the cart plus -1 must not pass as 4.
        new_qty = already + qty if qty >= 1 else qty
        require_allowed(shop, user, items, dish, new_qty)
        if replace_cart:
            _delete_items(session, user_id)
        _save_item(session, user_id, dish_id, new_qty)
        return view_cart(shop, session, user)


def set_quantity(
    shop: Shop, session: Session, user_id: str, dish_id: str, qty: int
) -> CartView:
    """Make the quantity exactly `qty`. 0 removes the dish."""
    dish = _find_dish(shop, dish_id)
    with locked_user(session, user_id) as user:
        if qty == 0:
            _delete_items(session, user_id, dish_id)
        else:
            require_allowed(shop, user, cart_items(session, user_id), dish, qty)
            _save_item(session, user_id, dish_id, qty)
        return view_cart(shop, session, user)


def clear_cart(shop: Shop, session: Session, user_id: str) -> CartView:
    with locked_user(session, user_id) as user:
        _delete_items(session, user_id)
        return view_cart(shop, session, user)


def require_allowed(
    shop: Shop, user: User, items: Sequence[CartItem], dish: Dish, qty: int
) -> None:
    """Raise if the policy refuses `qty` of this dish next to what is in the cart."""
    dishes = shop.catalog.dishes
    lines = [
        CartLine(item.dish_id, dishes[item.dish_id].restaurant_id, item.qty)
        for item in items
    ]
    restaurant = shop.catalog.restaurants[dish.restaurant_id]
    reasons = shop.policy_reasons(user, lines, dish, qty, restaurant)
    if reasons:
        message = f"{dish.name} ({dish.id}) is refused: {', '.join(reasons)}."
        raise ShopError(reasons[0], message, reasons)


def _find_dish(shop: Shop, dish_id: str) -> Dish:
    dish = shop.catalog.dishes.get(dish_id)
    if dish is None:
        raise ShopError("DISH_NOT_FOUND", f"No dish {dish_id!r}.")
    return dish


def _save_item(session: Session, user_id: str, dish_id: str, qty: int) -> None:
    session.merge(CartItem(user_id=user_id, dish_id=dish_id, qty=qty))
    session.flush()


def _delete_items(session: Session, user_id: str, dish_id: str | None = None) -> None:
    query = delete(CartItem).where(CartItem.user_id == user_id)
    if dish_id is not None:
        query = query.where(CartItem.dish_id == dish_id)
    session.execute(query)
