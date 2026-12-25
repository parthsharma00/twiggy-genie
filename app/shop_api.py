"""REST routes for the shop. Each one calls a single service function."""

from typing import Annotated, Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictInt

from app.cart import CartView, add_to_cart, clear_cart, set_quantity, view_cart
from app.errors import ShopError
from app.orders import (
    OrderView,
    Preview,
    cancel_order,
    list_orders,
    place_order,
    preview_order,
    track_order,
)
from app.search import Menu, SearchFilters, SearchResult, get_menu, search_restaurants
from app.shop import Shop


class Body(BaseModel):
    # An unknown field is an error, so nobody can believe that sending one did something.
    model_config = ConfigDict(extra="forbid")


class AddItem(Body):
    dish_id: str
    qty: StrictInt = 1
    replace_cart: bool = False


class SetQuantity(Body):
    qty: StrictInt


class PlaceOrder(Body):
    confirmation_id: str


async def _show_shop_error(_: Request, error: ShopError) -> JSONResponse:
    body = {
        "code": error.code,
        "message": error.message,
        "hint": error.hint,
        "reasons": error.reasons,
    }
    status = 404 if error.code.endswith("_NOT_FOUND") else 409
    return JSONResponse({"error": body}, status_code=status)


def add_shop_api(app: FastAPI, shop: Shop, DbSession: Any, CurrentUser: Any) -> None:
    app.add_exception_handler(ShopError, _show_shop_error)

    @app.get("/api/restaurants")
    def search(
        user: CurrentUser, filters: Annotated[SearchFilters, Query()]
    ) -> SearchResult:
        return search_restaurants(shop, user, filters)

    @app.get("/api/restaurants/{restaurant_id}/menu")
    def menu(restaurant_id: str, user: CurrentUser) -> Menu:
        return get_menu(shop, user, restaurant_id)

    @app.get("/api/cart")
    def get_cart(user: CurrentUser, session: DbSession) -> CartView:
        return view_cart(shop, session, user)

    @app.delete("/api/cart")
    def delete_cart(user: CurrentUser, session: DbSession) -> CartView:
        return clear_cart(shop, session, user.id)

    @app.post("/api/cart/items")
    def add_item(body: AddItem, user: CurrentUser, session: DbSession) -> CartView:
        return add_to_cart(
            shop, session, user.id, body.dish_id, body.qty, body.replace_cart
        )

    @app.put("/api/cart/items/{dish_id}")
    def set_item(
        dish_id: str, body: SetQuantity, user: CurrentUser, session: DbSession
    ) -> CartView:
        return set_quantity(shop, session, user.id, dish_id, body.qty)

    @app.post("/api/orders/preview")
    def preview(user: CurrentUser, session: DbSession) -> Preview:
        return preview_order(shop, session, user.id)

    @app.post("/api/orders")
    def place(body: PlaceOrder, user: CurrentUser, session: DbSession) -> OrderView:
        return place_order(shop, session, user.id, body.confirmation_id)

    @app.get("/api/orders")
    def get_orders(user: CurrentUser, session: DbSession) -> list[OrderView]:
        return list_orders(shop, session, user.id)

    @app.get("/api/orders/{order_id}")
    def get_order(order_id: str, user: CurrentUser, session: DbSession) -> OrderView:
        return track_order(shop, session, user.id, order_id)

    @app.post("/api/orders/{order_id}/cancel")
    def cancel(order_id: str, user: CurrentUser, session: DbSession) -> OrderView:
        return cancel_order(shop, session, user.id, order_id)
