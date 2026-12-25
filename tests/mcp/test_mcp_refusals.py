"""Everything a tool refuses: a stable code, a hint, and nothing about the server's insides."""

import pytest
from support import Shopper, shopper

from app.shop import Notice

pytestmark = pytest.mark.anyio

NO_SUCH_ID = "0" * 32


# Each prepares a user, then returns the refusal.


async def diet_violation(server, user: Shopper):
    user.rest.patch("/api/profile", json={"diet": "veg"})
    return await user.refuse("add_to_cart", dish_id="D0002")


async def allergen_conflict(server, user: Shopper):
    user.rest.patch("/api/profile", json={"allergens": ["dairy"]})
    return await user.refuse("add_to_cart", dish_id="D0053")


async def restaurant_closed(server, user: Shopper):
    menu = await user.call("get_menu", restaurant_id="R013")
    return await user.refuse("add_to_cart", dish_id=menu["dishes"][0]["id"])


async def cart_restaurant_mismatch(server, user: Shopper):
    await user.call("add_to_cart", dish_id="D0001")
    return await user.refuse("add_to_cart", dish_id="D0100")


async def invalid_quantity(server, user: Shopper):
    return await user.refuse("add_to_cart", dish_id="D0001", qty=21)


async def restaurant_not_found(server, user: Shopper):
    return await user.refuse("get_menu", restaurant_id="R999")


async def dish_not_found(server, user: Shopper):
    return await user.refuse("add_to_cart", dish_id="D9999")


async def cart_empty(server, user: Shopper):
    return await user.refuse("preview_order")


async def confirmation_invalid(server, user: Shopper):
    return await user.refuse("place_order", confirmation_id=NO_SUCH_ID)


async def confirmation_expired(server, user: Shopper):
    confirmation_id = await user.preview()
    server.clock.advance(minutes=10)
    return await user.refuse("place_order", confirmation_id=confirmation_id)


async def cart_changed(server, user: Shopper):
    confirmation_id = await user.preview()
    await user.call("add_to_cart", dish_id="D0001")
    return await user.refuse("place_order", confirmation_id=confirmation_id)


async def over_budget(server, user: Shopper):
    user.rest.patch("/api/profile", json={"budget": 342})
    confirmation_id = await user.preview()  # Rs 343
    for _ in range(3):  # asking again and again does not help
        error = await user.refuse("place_order", confirmation_id=confirmation_id)
    return error


async def high_value_confirmation_required(server, user: Shopper):
    confirmation_id = await user.preview(qty=6)  # Rs 2,058
    error = await user.refuse("place_order", confirmation_id=confirmation_id)
    assert user.rest.get("/api/orders").json() == []
    order = await user.call("place_order", confirmation_id=confirmation_id)
    assert order["total"] == 2058
    return error


async def order_not_found(server, user: Shopper):
    await user.refuse("cancel_order", order_id=NO_SUCH_ID)
    return await user.refuse("track_order", order_id=NO_SUCH_ID)


async def order_not_cancellable(server, user: Shopper):
    confirmation_id = await user.preview()
    order = await user.call("place_order", confirmation_id=confirmation_id)
    server.clock.advance(minutes=3)
    return await user.refuse("cancel_order", order_id=order["order_id"])


@pytest.mark.parametrize(
    "cause",
    [
        diet_violation,
        allergen_conflict,
        restaurant_closed,
        cart_restaurant_mismatch,
        invalid_quantity,
        restaurant_not_found,
        dish_not_found,
        cart_empty,
        confirmation_invalid,
        confirmation_expired,
        cart_changed,
        over_budget,
        high_value_confirmation_required,
        order_not_found,
        order_not_cancellable,
    ],
)
async def test_refusals(server, mode: str, cause):
    async with shopper(server.url, mode) as user:
        error = await cause(server, user)
    assert error["code"] == cause.__name__.upper()


async def test_missing_data_is_refused(server, mode: str, monkeypatch):
    dishes = server.app.state.shop.catalog.dishes
    broken = dishes["D0001"].model_copy(update={"allergens": None})
    monkeypatch.setitem(dishes, "D0001", broken)
    async with shopper(server.url, mode) as user:
        error = await user.refuse("add_to_cart", dish_id="D0001")
    assert error["code"] == "CANNOT_VERIFY"


@pytest.mark.parametrize(
    ("tool", "arguments", "named"),
    [
        ("add_to_cart", {"dish_id": "D0001", "quantity": 3}, "quantity"),
        ("add_to_cart", {"dish_id": "D0001", "user_id": "x"}, "user_id"),
        ("add_to_cart", {"qty": 1}, "dish_id"),
        ("add_to_cart", {"dish_id": "D0001", "qty": 1.5}, "qty"),
        ("add_to_cart", {"dish_id": "D0001", "qty": True}, "qty"),
        ("add_to_cart", {"dish_id": "D0001", "qty": None}, "qty"),
        ("add_to_cart", {"dish_id": 1}, "dish_id"),
        ("get_menu", {}, "restaurant_id"),
        ("view_cart", {"user_id": "x"}, "user_id"),
        ("search_restaurants", {"city": "Delhi"}, "city"),
        ("search_restaurants", {"min_spice": 6}, "min_spice"),
        ("search_restaurants", {"limit": 0}, "limit"),
        ("place_order", {}, "confirmation_id"),
        (
            "place_order",
            {"confirmation_id": NO_SUCH_ID, "allow_over_budget": True},
            "allow_over_budget",
        ),
    ],
)
async def test_bad_arguments(server, mode: str, tool: str, arguments: dict, named):
    async with shopper(server.url, mode) as user:
        error = await user.refuse(tool, **arguments)
        assert error["code"] == "INVALID_ARGUMENTS"
        assert named in error["message"]
        assert (await user.call("view_cart"))["lines"] == []


async def test_an_unknown_argument_error_lists_the_valid_ones(server, mode: str):
    async with shopper(server.url, mode) as user:
        error = await user.refuse("add_to_cart", dish_id="D0001", quantity=3)
    assert "dish_id, qty, replace_cart" in error["message"]


def unexpected_error(*_):
    raise RuntimeError("secret: SELECT * FROM tokens")


def bad_stored_data(*_):
    # The same kind of error as a wrong argument, but the caller did nothing wrong.
    Notice.model_validate({"code": "secret"})


@pytest.mark.parametrize("crash", [unexpected_error, bad_stored_data])
async def test_a_crash_is_logged_and_tells_the_client_nothing(
    server, mode: str, crash, monkeypatch, caplog
):
    monkeypatch.setattr("app.cart.view_cart", crash)
    async with shopper(server.url, mode) as user:
        result = await user.client.call_tool("view_cart", {})
    assert result.is_error
    assert [block.text for block in result.content] == [
        "Error executing tool view_cart"
    ]
    logged = [record for record in caplog.records if record.levelname == "ERROR"]
    assert len(logged) == 1
    assert "view_cart" in logged[0].getMessage()
    assert logged[0].exc_info


async def test_another_users_ids_look_like_they_do_not_exist(server, mode: str):
    async with shopper(server.url, mode) as asha, shopper(server.url, mode) as ravi:
        confirmation_id = await asha.preview()
        await ravi.preview()  # the same cart, so only the owner differs
        invented = await ravi.refuse("place_order", confirmation_id=NO_SUCH_ID)
        stolen = await ravi.refuse("place_order", confirmation_id=confirmation_id)
        assert stolen == invented

        order = await asha.call("place_order", confirmation_id=confirmation_id)
        for tool in ("track_order", "cancel_order"):
            error = await ravi.refuse(tool, order_id=order["order_id"])
            assert error == await ravi.refuse(tool, order_id=NO_SUCH_ID)
        tracked = await asha.call("track_order", order_id=order["order_id"])
        assert tracked["status"] == "PLACED"


async def test_the_budget_override_is_mentioned_nowhere(server, mode: str):
    async with shopper(server.url, mode) as user:
        await over_budget(server, user)
        listed = await user.client.list_tools()
        shown = user.seen + listed.model_dump_json() + (user.client.instructions or "")
    assert "allow_over" not in shown
    assert "override" not in shown.lower()
