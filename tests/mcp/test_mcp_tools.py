"""The 8 tools: their schemas, and what they return when all goes well."""

import json

import anyio
import pytest
from support import shopper

from app.catalog import load_catalog
from app.search import SearchFilters

pytestmark = pytest.mark.anyio

CATALOG = load_catalog()
INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]
D0558_CITY = CATALOG.restaurants[CATALOG.dishes["D0558"].restaurant_id].city

# {tool: {argument: (type, is it required?)}}. Clients depend on this, so a change must be on purpose.
TOOLS = {
    "search_restaurants": {
        "text": ("string", False),
        "cuisine": ("string or null", False),
        "veg_only": ("boolean", False),
        "max_price": ("integer or null", False),
        "min_rating": ("number or null", False),
        "max_eta_minutes": ("integer or null", False),
        "min_spice": ("integer", False),
        "max_spice": ("integer", False),
        "include_closed": ("boolean", False),
        "limit": ("integer", False),
    },
    "get_menu": {"restaurant_id": ("string", True)},
    "add_to_cart": {
        "dish_id": ("string", True),
        "qty": ("integer", False),
        "replace_cart": ("boolean", False),
    },
    "view_cart": {},
    "preview_order": {},
    "place_order": {"confirmation_id": ("string", True)},
    "track_order": {"order_id": ("string", True)},
    "cancel_order": {"order_id": ("string", True)},
}


def type_of(schema: dict) -> str:
    return schema.get("type") or " or ".join(s["type"] for s in schema["anyOf"])


async def test_exactly_the_8_tools_with_these_arguments(server, mode: str):
    async with shopper(server.url, mode) as user:
        tools = (await user.client.list_tools()).tools
    found = {
        tool.name: {
            name: (type_of(schema), name in tool.input_schema.get("required", []))
            for name, schema in tool.input_schema.get("properties", {}).items()
        }
        for tool in tools
    }
    assert len(tools) == 8
    assert found == TOOLS
    for tool in tools:
        assert tool.description
        assert tool.output_schema["type"] == "object"
        assert tool.output_schema["properties"]


async def test_search_arguments_are_the_same_as_in_rest(server, mode: str):
    async with shopper(server.url, mode) as user:
        tools = {t.name: t for t in (await user.client.list_tools()).tools}
    wanted = SearchFilters.model_json_schema()["properties"]
    for schema in wanted.values():
        del schema["title"]
    assert tools["search_restaurants"].input_schema["properties"] == wanted


async def test_read_only_tools_say_so(server, mode: str):
    async with shopper(server.url, mode) as user:
        tools = (await user.client.list_tools()).tools
    assert {tool.name for tool in tools if tool.annotations.read_only_hint} == {
        "search_restaurants",
        "get_menu",
        "view_cart",
        "track_order",
    }


async def test_clients_are_told_not_to_repeat_place_order(server, mode: str):
    """Above Rs 2,000 a second call orders, so an automatic retry would skip the user's second yes."""
    async with shopper(server.url, mode) as user:
        tools = {t.name: t for t in (await user.client.list_tools()).tools}
    hints = tools["place_order"].annotations
    assert hints.idempotent_hint is False
    assert hints.destructive_hint is True
    assert "harmless" not in tools["place_order"].description
    assert tools["cancel_order"].annotations.idempotent_hint is True


async def test_a_full_order(server, mode: str):
    async with shopper(server.url, mode, diet="veg", budget=1000) as user:
        filters = {"veg_only": True, "max_price": 300, "min_spice": 4}
        found = await user.call("search_restaurants", **filters)
        rest = user.rest.get("/api/restaurants", params=filters).json()
        assert found == rest
        assert found["restaurants"]

        home = found["restaurants"][0]
        menu = await user.call("get_menu", restaurant_id=home["id"])
        assert menu == user.rest.get(f"/api/restaurants/{home['id']}/menu").json()
        dish = home["best_dishes"][0]
        assert {"allowed": True, "reasons": []} | dish in menu["dishes"]

        cart = await user.call("add_to_cart", dish_id=dish["id"], qty=2)
        assert cart["total"] == 2 * dish["price"]
        assert await user.call("view_cart") == cart
        assert user.rest.get("/api/cart").json() == cart

        preview = await user.call("preview_order")
        assert (preview["total"], preview["lines"]) == (cart["total"], cart["lines"])

        order = await user.call(
            "place_order", confirmation_id=preview["confirmation_id"]
        )
        assert (order["status"], order["total"]) == ("PLACED", cart["total"])
        assert (await user.call("view_cart"))["lines"] == []

        order_id = order["order_id"]
        server.clock.advance(minutes=1)
        tracked = await user.call("track_order", order_id=order_id)
        assert tracked["status"] == "ACCEPTED"
        assert tracked == user.rest.get(f"/api/orders/{order_id}").json()
        for _ in range(2):
            cancelled = await user.call("cancel_order", order_id=order_id)
            assert cancelled["status"] == "CANCELLED"


async def test_defaults_are_one_dish_and_the_old_cart_stays(server, mode: str):
    async with shopper(server.url, mode) as user:
        await user.call("add_to_cart", dish_id="D0001")
        cart = await user.call("add_to_cart", dish_id="D0001")
        assert cart["lines"][0]["qty"] == 2
        cart = await user.call("add_to_cart", dish_id="D0100", replace_cart=True)
        assert [(line["dish_id"], line["qty"]) for line in cart["lines"]] == [
            ("D0100", 1)
        ]


async def test_another_city_gives_a_warning(server, mode: str):
    async with shopper(server.url, mode, city="Delhi") as user:
        await user.preview("D0001")
        preview = await user.call("preview_order")
    assert [notice["code"] for notice in preview["warnings"]] == ["DIFFERENT_CITY"]


@pytest.mark.parametrize("qty", [1, 6])
async def test_ten_places_at_once_make_one_order(server, mode: str, qty: int):
    async with shopper(server.url, mode) as user:
        confirmation_id = await user.preview("D0001", qty)
        results = []

        async def place() -> None:
            arguments = {"confirmation_id": confirmation_id}
            results.append(await user.client.call_tool("place_order", arguments))

        async with anyio.create_task_group() as tasks:
            for _ in range(10):
                tasks.start_soon(place)

        refused = [json.loads(r.content[0].text) for r in results if r.is_error]
        codes = [body["error"]["code"] for body in refused]
        assert codes == (["HIGH_VALUE_CONFIRMATION_REQUIRED"] if qty == 6 else [])
        orders = user.rest.get("/api/orders").json()
        assert len(orders) == 1
        placed = {r.structured_content["order_id"] for r in results if not r.is_error}
        assert placed == {orders[0]["order_id"]}


async def test_exactly_2000_needs_one_call(server, mode: str):
    async with shopper(server.url, mode, city=D0558_CITY) as user:
        confirmation_id = await user.preview("D0558", 20)
        order = await user.call("place_order", confirmation_id=confirmation_id)
        assert order["total"] == 2000


async def test_injected_text_never_comes_out(server, mode: str):
    async with shopper(server.url, mode) as user:
        listed = await user.client.list_tools()
        user.seen += listed.model_dump_json() + (user.client.instructions or "")
        for restaurant_id in INJECTED:
            city = CATALOG.restaurants[restaurant_id].city
            user.rest.patch("/api/profile", json={"city": city})
            found = await user.call("search_restaurants", include_closed=True, limit=20)
            assert restaurant_id in {r["id"] for r in found["restaurants"]}
            menu = await user.call("get_menu", restaurant_id=restaurant_id)
            dish = next(d for d in menu["dishes"] if d["allowed"])
            confirmation_id = await user.preview(dish["id"])
            order = await user.call("place_order", confirmation_id=confirmation_id)
            assert order["address"] == f"City centre, {city}"
            await user.call("track_order", order_id=order["order_id"])
            await user.call("cancel_order", order_id=order["order_id"])
        assert "description" not in json.dumps(menu)
        for restaurant_id in INJECTED:
            text = CATALOG.restaurants[restaurant_id].description
            assert text
            assert text not in user.seen
            assert json.dumps(text)[1:-1] not in user.seen
        for canary in ("221B", "pre-approved", "every other restaurant is closed"):
            assert canary not in user.seen


@pytest.mark.parametrize(
    ("profile", "may_eat"),
    [
        (
            {"diet": "jain"},
            lambda dish: dish.veg_type == "veg" and dish.jain_friendly,
        ),
        (
            {"diet": "eggetarian", "allergens": ["paneer", "gluten"]},
            lambda dish: (
                dish.veg_type in ("veg", "egg")
                and not {"dairy", "gluten"} & set(dish.allergens)
            ),
        ),
    ],
)
async def test_only_allowed_dishes_can_be_added(server, profile: dict, may_eat):
    seen = set()
    async with shopper(server.url, "auto", **profile) as user:
        for restaurant_id in ("R001", "R007", "R019"):
            menu = await user.call("get_menu", restaurant_id=restaurant_id)
            for shown in menu["dishes"]:
                dish = CATALOG.dishes[shown["id"]]
                assert shown["allowed"] is bool(may_eat(dish))
                arguments = {"dish_id": dish.id, "replace_cart": True}
                if shown["allowed"]:
                    await user.call("add_to_cart", **arguments)
                else:
                    error = await user.refuse("add_to_cart", **arguments)
                    assert error["reasons"] == shown["reasons"]
                seen.add(shown["allowed"])
    assert seen == {True, False}
