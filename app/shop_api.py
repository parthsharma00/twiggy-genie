"""REST routes for the shop. Each one calls a single service function."""

from typing import Annotated, Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse

from app.errors import ShopError
from app.search import Menu, SearchFilters, SearchResult, get_menu, search_restaurants
from app.shop import Shop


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
