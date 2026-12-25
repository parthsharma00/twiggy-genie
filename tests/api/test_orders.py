from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
from fastapi.testclient import TestClient
from support import FakeClock, error_code, login

from app.catalog import load_catalog
from app.orders import place_order

CATALOG = load_catalog()
# D0558 costs Rs 100, so 20 of them are exactly Rs 2,000.
D0558_CITY = CATALOG.restaurants[CATALOG.dishes["D0558"].restaurant_id].city


def add(api, user: dict, dish_id: str = "D0001", qty: int = 1, **more):
    body = {"dish_id": dish_id, "qty": qty} | more
    response = api.post("/api/cart/items", headers=user, json=body)
    assert response.status_code == 200, response.text


def preview(api, user: dict) -> dict:
    response = api.post("/api/orders/preview", headers=user)
    assert response.status_code == 200, response.text
    return response.json()


def place(api, user: dict, confirmation_id: str):
    body = {"confirmation_id": confirmation_id}
    return api.post("/api/orders", headers=user, json=body)


def orders(api, user: dict) -> list[dict]:
    return api.get("/api/orders", headers=user).json()


def ready(api, dish_id: str = "D0001", qty: int = 1, **profile) -> tuple[dict, str]:
    """A new user who has previewed a cart. Returns their header and the confirmation id."""
    user = login(api, **profile)
    add(api, user, dish_id, qty)
    return user, preview(api, user)["confirmation_id"]


# --- Preview ---


def test_preview_shows_what_will_be_ordered(api: TestClient, clock: FakeClock):
    user = login(api)
    add(api, user, "D0001", 2)
    shown = preview(api, user)
    assert len(shown.pop("confirmation_id")) == 32  # 128 bits in hex
    assert shown.pop("expires_at").startswith("2026-12-25T06:40:00")  # 12:10 in India
    assert shown.pop("eta_minutes") == 34
    cart = api.get("/api/cart", headers=user).json()
    assert shown == cart | {
        "address": "City centre, Bengaluru",
        "requires_extra_confirmation": False,
    }
    assert orders(api, user) == []


def test_preview_of_an_empty_cart(api: TestClient):
    response = api.post("/api/orders/preview", headers=login(api))
    assert error_code(response) == "CART_EMPTY"


def test_preview_warns_about_budget_and_city(api: TestClient):
    user = login(api, "Delhi", budget=342)
    add(api, user, "D0001")  # Rs 343, in Bengaluru
    codes = [warning["code"] for warning in preview(api, user)["warnings"]]
    assert codes == ["DIFFERENT_CITY", "OVER_BUDGET"]
    exact = login(api, budget=343)
    add(api, exact, "D0001")
    assert preview(api, exact)["warnings"] == []


# --- Place ---


def test_placing_an_order(api: TestClient):
    user, confirmation_id = ready(api, qty=2)
    response = place(api, user, confirmation_id)
    assert response.status_code == 200
    order = response.json()
    assert (order["status"], order["total"]) == ("PLACED", 686)
    assert order["lines"][0]["qty"] == 2
    assert order["address"] == "City centre, Bengaluru"
    assert orders(api, user) == [order]
    assert api.get("/api/cart", headers=user).json()["lines"] == []


def test_the_same_id_always_gives_the_same_order(api: TestClient, clock: FakeClock):
    user, confirmation_id = ready(api)
    first = place(api, user, confirmation_id).json()
    assert place(api, user, confirmation_id).json() == first
    clock.advance(hours=5)  # long after the confirmation expired
    again = place(api, user, confirmation_id)
    assert again.json()["order_id"] == first["order_id"]
    add(api, user, "D0001")  # the same cart as before
    assert place(api, user, confirmation_id).json()["order_id"] == first["order_id"]
    assert len(orders(api, user)) == 1


@pytest.mark.parametrize(
    "bad", ["", "nope", "0" * 32, "\u0000", "R001", "é" * 32, "a" * 5000]
)
def test_a_made_up_id(api: TestClient, bad: str):
    user, _ = ready(api)
    assert error_code(place(api, user, bad)) == "CONFIRMATION_INVALID"
    assert orders(api, user) == []


def test_a_confirmation_lasts_ten_minutes(api: TestClient, clock: FakeClock):
    user, confirmation_id = ready(api)
    clock.advance(minutes=10)
    assert error_code(place(api, user, confirmation_id)) == "CONFIRMATION_EXPIRED"
    fresh = preview(api, user)["confirmation_id"]
    clock.advance(minutes=9, seconds=59)
    assert place(api, user, fresh).status_code == 200


def change_quantity(api, user):
    add(api, user, "D0001")


def add_another_dish(api, user):
    add(api, user, "D0003")


def swap_restaurant(api, user):
    add(api, user, "D0100", replace_cart=True)


def empty_the_cart(api, user):
    api.delete("/api/cart", headers=user)


def change_the_price(api, user):
    dishes = api.app.state.shop.catalog.dishes
    dishes["D0001"] = dishes["D0001"].model_copy(update={"price": 1})


def change_the_address(api, user):
    api.patch("/api/profile", headers=user, json={"address": "221B Baker Street"})


def change_the_location(api, user):
    api.patch("/api/profile", headers=user, json={"lat": 12.95, "lng": 77.6})


@pytest.mark.parametrize(
    "change",
    [
        change_quantity,
        add_another_dish,
        swap_restaurant,
        empty_the_cart,
        change_the_price,
        change_the_address,
        change_the_location,
    ],
)
def test_any_change_after_the_preview_needs_a_new_one(api, change: Callable):
    user, confirmation_id = ready(api)
    change(api, user)
    assert error_code(place(api, user, confirmation_id)) == "CART_CHANGED"
    assert orders(api, user) == []


def test_ordering_closes_the_users_other_previews(api: TestClient):
    user, first = ready(api)
    second = preview(api, user)["confirmation_id"]
    assert place(api, user, second).status_code == 200
    add(api, user, "D0001")  # the same cart again must not revive the first preview
    assert error_code(place(api, user, first)) == "CONFIRMATION_EXPIRED"


# --- Policy is checked again ---


def close_the_restaurant(api, user):
    shops = api.app.state.shop.catalog.restaurants
    shops["R001"] = shops["R001"].model_copy(update={"is_open": False})


def become_jain(api, user):
    api.patch("/api/profile", headers=user, json={"diet": "jain"})


def develop_an_allergy(api, user):
    dishes = api.app.state.shop.catalog.dishes
    new = {"allergens": frozenset({"dairy"})}
    dishes["D0001"] = dishes["D0001"].model_copy(update=new)
    api.patch("/api/profile", headers=user, json={"allergens": ["dairy"]})


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (close_the_restaurant, "RESTAURANT_CLOSED"),
        (become_jain, "DIET_VIOLATION"),
        (develop_an_allergy, "ALLERGEN_CONFLICT"),
    ],
)
def test_policy_is_checked_at_every_step(api: TestClient, change: Callable, code: str):
    user, confirmation_id = ready(api)
    change(api, user)
    body = {"dish_id": "D0001", "qty": 1}
    adding = api.post("/api/cart/items", headers=user, json=body)
    assert error_code(adding) == code
    assert error_code(api.post("/api/orders/preview", headers=user)) == code
    assert error_code(place(api, user, confirmation_id)) == code
    assert orders(api, user) == []


def test_every_line_is_checked_not_just_the_first(api: TestClient):
    user = login(api, diet="nonveg")
    add(api, user, "D0001")
    add(api, user, "D0002")  # not vegetarian
    confirmation_id = preview(api, user)["confirmation_id"]
    api.patch("/api/profile", headers=user, json={"diet": "veg"})
    assert error_code(place(api, user, confirmation_id)) == "DIET_VIOLATION"


def test_closing_time_counts_only_when_enforced(make_api, clock: FakeClock):
    clock.now = clock.now.replace(hour=22, minute=55)
    for enforce, status in ((False, 200), (True, 409)):
        api = make_api(enforce_hours=enforce)
        user, confirmation_id = ready(api)
        clock.advance(minutes=5)  # 23:00, closing time
        assert place(api, user, confirmation_id).status_code == status
        clock.advance(minutes=-5)


# --- Budget ---


def test_over_budget_is_refused_until_the_budget_is_raised(api: TestClient):
    user, confirmation_id = ready(api, budget=342)
    for _ in range(3):  # asking again and again does not help
        assert error_code(place(api, user, confirmation_id)) == "OVER_BUDGET"
    api.patch("/api/profile", headers=user, json={"budget": 343})
    assert place(api, user, confirmation_id).status_code == 200


def test_only_the_internal_override_gets_past_the_budget(api: TestClient):
    user, confirmation_id = ready(api, budget=342)
    body = {"confirmation_id": confirmation_id, "allow_over_budget": True}
    response = api.post("/api/orders", headers=user, json=body)
    assert response.status_code == 422
    params = {"allow_over_budget": "true"}
    just_id = {"confirmation_id": confirmation_id}
    response = api.post("/api/orders", headers=user, json=just_id, params=params)
    assert error_code(response) == "OVER_BUDGET"

    user_id = api.get("/api/profile", headers=user).json()["user_id"]
    with api.app.state.sessions() as session:
        shop = api.app.state.shop
        place_order(shop, session, user_id, confirmation_id, allow_over_budget=True)
    assert len(orders(api, user)) == 1


# --- Above Rs 2,000 ---


def test_exactly_2000_needs_one_call(api: TestClient):
    user, confirmation_id = ready(api, "D0558", 20, city=D0558_CITY)
    assert preview(api, user)["total"] == 2000
    assert preview(api, user)["requires_extra_confirmation"] is False
    assert place(api, user, confirmation_id).status_code == 200


HIGH = "HIGH_VALUE_CONFIRMATION_REQUIRED"


def test_above_2000_needs_two_calls(api: TestClient):
    user, confirmation_id = ready(api, "D0001", 6)  # Rs 2,058
    assert preview(api, user)["requires_extra_confirmation"] is True
    assert error_code(place(api, user, confirmation_id)) == HIGH
    assert orders(api, user) == []
    order = place(api, user, confirmation_id).json()
    assert order["total"] == 2058
    assert place(api, user, confirmation_id).json() == order


def test_a_new_preview_asks_again(api: TestClient):
    user, first = ready(api, "D0001", 6)
    assert error_code(place(api, user, first)) == HIGH
    second = preview(api, user)["confirmation_id"]
    assert error_code(place(api, user, second)) == HIGH


def test_another_error_does_not_use_up_the_first_ask(api: TestClient):
    user, confirmation_id = ready(api, "D0001", 6, budget=2000)
    assert error_code(place(api, user, confirmation_id)) == "OVER_BUDGET"
    api.patch("/api/profile", headers=user, json={"budget": 3000})
    assert error_code(place(api, user, confirmation_id)) == HIGH
    assert place(api, user, confirmation_id).status_code == 200


def test_a_changed_cart_or_diet_does_not_use_up_the_first_ask(api: TestClient):
    user, confirmation_id = ready(api, "D0002", 10)  # not vegetarian
    add(api, user, "D0001")
    assert error_code(place(api, user, confirmation_id)) == "CART_CHANGED"
    api.put("/api/cart/items/D0001", headers=user, json={"qty": 0})
    api.patch("/api/profile", headers=user, json={"diet": "veg"})
    assert error_code(place(api, user, confirmation_id)) == "DIET_VIOLATION"
    api.patch("/api/profile", headers=user, json={"diet": "nonveg"})
    assert error_code(place(api, user, confirmation_id)) == HIGH
    assert place(api, user, confirmation_id).status_code == 200


def test_the_ask_expires_with_the_confirmation(api: TestClient, clock: FakeClock):
    user, confirmation_id = ready(api, "D0001", 6)
    assert error_code(place(api, user, confirmation_id)) == HIGH
    clock.advance(minutes=10)
    assert error_code(place(api, user, confirmation_id)) == "CONFIRMATION_EXPIRED"


# --- Track and cancel ---


def test_status_follows_the_clock(make_api, clock: FakeClock):
    api = make_api(time_scale=60)  # a second counts as a minute
    user, confirmation_id = ready(api)  # prep 10, ETA 34
    order_id = place(api, user, confirmation_id).json()["order_id"]
    seen = []
    for seconds in (0, 1, 3, 10, 34):
        now = clock.now
        clock.advance(seconds=seconds)
        order = api.get(f"/api/orders/{order_id}", headers=user).json()
        seen.append((order["status"], order["minutes_left"]))
        clock.now = now
    assert seen == [
        ("PLACED", 34),
        ("ACCEPTED", 33),
        ("PREPARING", 31),
        ("OUT_FOR_DELIVERY", 24),
        ("DELIVERED", 0),
    ]


def test_cancel_before_the_kitchen_starts(api: TestClient, clock: FakeClock):
    user, confirmation_id = ready(api)
    order_id = place(api, user, confirmation_id).json()["order_id"]
    clock.advance(minutes=2, seconds=59)
    for _ in range(2):  # cancelling twice is harmless
        response = api.post(f"/api/orders/{order_id}/cancel", headers=user)
        assert response.json()["status"] == "CANCELLED"
    clock.advance(hours=1)
    order = api.get(f"/api/orders/{order_id}", headers=user).json()
    assert (order["status"], order["minutes_left"]) == ("CANCELLED", None)
    # The used confirmation still gives this order, not a new one.
    assert place(api, user, confirmation_id).json() == order


@pytest.mark.parametrize("minutes", [3, 10, 34, 1000])
def test_cancel_is_refused_once_preparing(api, clock: FakeClock, minutes: int):
    user, confirmation_id = ready(api)
    order = place(api, user, confirmation_id).json()
    clock.advance(minutes=minutes)
    response = api.post(f"/api/orders/{order['order_id']}/cancel", headers=user)
    assert error_code(response) == "ORDER_NOT_CANCELLABLE"


def test_an_order_keeps_its_prices(api: TestClient):
    user, confirmation_id = ready(api)
    order = place(api, user, confirmation_id).json()
    change_the_price(api, user)
    assert orders(api, user) == [order]


def test_orders_are_listed_newest_first(api: TestClient, clock: FakeClock):
    user = login(api)
    ids = []
    for _ in range(3):
        add(api, user)
        response = place(api, user, preview(api, user)["confirmation_id"])
        ids.append(response.json()["order_id"])
        clock.advance(minutes=1)
    assert [order["order_id"] for order in orders(api, user)] == ids[::-1]


# --- Other users ---


def test_another_users_ids_look_like_they_do_not_exist(api: TestClient):
    asha, confirmation_id = ready(api)
    ravi = login(api)
    add(api, ravi)  # the same cart, so only the owner differs
    stolen, invented = (place(api, ravi, i) for i in (confirmation_id, "0" * 32))
    assert error_code(stolen) == "CONFIRMATION_INVALID"
    assert stolen.json() == invented.json()

    order_id = place(api, asha, confirmation_id).json()["order_id"]
    assert error_code(place(api, ravi, confirmation_id)) == "CONFIRMATION_INVALID"
    for method, path in (("GET", ""), ("POST", "/cancel")):
        url = f"/api/orders/{order_id}{path}"
        assert error_code(api.request(method, url, headers=ravi)) == "ORDER_NOT_FOUND"
    assert orders(api, ravi) == []
    assert orders(api, asha)[0]["status"] == "PLACED"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/orders/preview"),
        ("POST", "/api/orders"),
        ("GET", "/api/orders"),
        ("GET", "/api/orders/x"),
        ("POST", "/api/orders/x/cancel"),
    ],
)
def test_a_token_is_required(api: TestClient, method: str, path: str):
    body = {"confirmation_id": "x"}
    assert api.request(method, path, json=body).status_code == 401


def test_an_order_from_another_city_goes_through(api: TestClient):
    user, confirmation_id = ready(api, city="Delhi")
    order = place(api, user, confirmation_id).json()
    assert order["status"] == "PLACED"
    assert order["eta_minutes"] > 4000


# --- At the same time ---


@pytest.mark.parametrize("qty", [1, 6])
def test_ten_places_at_once_make_one_order(live_url: str, qty: int):
    with httpx2.Client(base_url=live_url, timeout=30) as http:
        user, confirmation_id = ready(http, qty=qty)
        with ThreadPoolExecutor(10) as pool:
            replies = list(
                pool.map(lambda _: place(http, user, confirmation_id), range(10))
            )
        refused = [r for r in replies if r.status_code != 200]
        assert [error_code(r) for r in refused] == ([HIGH] if qty == 6 else [])
        placed = {r.json()["order_id"] for r in replies if r.status_code == 200}
        assert len(placed) == 1
        assert [order["order_id"] for order in orders(http, user)] == list(placed)


def test_two_previews_placed_at_once_make_one_order(live_url: str):
    with httpx2.Client(base_url=live_url, timeout=30) as http:
        user, first = ready(http)
        ids = [first] + [preview(http, user)["confirmation_id"] for _ in range(4)]
        with ThreadPoolExecutor(5) as pool:
            replies = list(pool.map(lambda i: place(http, user, i), ids))
        assert sorted(r.status_code for r in replies) == [200, 409, 409, 409, 409]
        assert len(orders(http, user)) == 1
