from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
from fastapi.testclient import TestClient
from support import error_code, login

from app.catalog import load_catalog
from app.errors import HINTS
from app.policy import ReasonCode

CATALOG = load_catalog()
CLOSED = ["R013", "R026", "R039", "R052", "R065", "R078", "R091", "R104", "R117"]
EMPTY = {
    "restaurant_id": None,
    "restaurant_name": None,
    "lines": [],
    "total": 0,
    "warnings": [],
}


def add(api, user: dict, dish_id: str, qty: object = 1, **more):
    body = {"dish_id": dish_id, "qty": qty} | more
    return api.post("/api/cart/items", headers=user, json=body)


def cart(api, user: dict) -> dict:
    response = api.get("/api/cart", headers=user)
    assert response.status_code == 200
    return response.json()


def quantities(view: dict) -> dict[str, int]:
    return {line["dish_id"]: line["qty"] for line in view["lines"]}


def price(dish_id: str) -> int:
    return CATALOG.dishes[dish_id].price


def test_total_is_the_sum_of_price_times_quantity(api: TestClient):
    user = login(api)
    assert cart(api, user) == EMPTY
    add(api, user, "D0001", 2)
    view = add(api, user, "D0003", 3).json()
    assert view == cart(api, user)
    assert view["restaurant_id"] == "R001"
    assert view["total"] == 2 * price("D0001") + 3 * price("D0003")
    assert type(view["total"]) is int
    assert view["total"] == sum(line["line_total"] for line in view["lines"])
    assert view["lines"][0] == {
        "dish_id": "D0001",
        "name": "Mysore Masala Dosa",
        "price": 343,
        "qty": 2,
        "line_total": 686,
    }


def test_adding_the_same_dish_again_adds_up(api: TestClient):
    user = login(api)
    add(api, user, "D0001", 2)
    assert quantities(add(api, user, "D0001").json()) == {"D0001": 3}


def test_the_limit_of_20_counts_what_is_already_there(api: TestClient):
    user = login(api)
    assert add(api, user, "D0001", 15).status_code == 200
    assert error_code(add(api, user, "D0001", 6)) == "INVALID_QUANTITY"
    assert quantities(cart(api, user)) == {"D0001": 15}
    assert quantities(add(api, user, "D0001", 5).json()) == {"D0001": 20}


@pytest.mark.parametrize("already", [0, 5])
@pytest.mark.parametrize("qty", [0, -1, 21, 10**30])
def test_bad_quantities_change_nothing(api: TestClient, qty: int, already: int):
    user = login(api)
    if already:
        add(api, user, "D0001", already)
    before = cart(api, user)
    assert error_code(add(api, user, "D0001", qty)) == "INVALID_QUANTITY"
    assert cart(api, user) == before


@pytest.mark.parametrize("qty", [1.5, "2", True, None])
def test_a_quantity_must_be_a_whole_number(api: TestClient, qty):
    assert add(api, login(api), "D0001", qty).status_code == 422


def test_one_restaurant_per_cart(api: TestClient):
    user = login(api)
    before = add(api, user, "D0001").json()
    response = add(api, user, "D0100")
    assert error_code(response) == "CART_RESTAURANT_MISMATCH"
    assert "replace_cart" in response.json()["error"]["hint"]
    assert cart(api, user) == before


def test_replace_cart_starts_again(api: TestClient):
    user = login(api)
    add(api, user, "D0001", 5)
    assert quantities(add(api, user, "D0100", 2, replace_cart=True).json()) == {
        "D0100": 2
    }
    # Also when the same dish is in the old cart.
    assert quantities(add(api, user, "D0100", 1, replace_cart=True).json()) == {
        "D0100": 1
    }


def test_a_refused_replacement_keeps_the_old_cart(api: TestClient):
    user = login(api, diet="veg")
    before = add(api, user, "D0001").json()
    response = add(api, user, "D0002", replace_cart=True)  # not vegetarian
    assert error_code(response) == "DIET_VIOLATION"
    assert cart(api, user) == before


@pytest.mark.parametrize("restaurant_id", CLOSED)
def test_closed_restaurants_refuse(api: TestClient, restaurant_id: str):
    dish = CATALOG.menus[restaurant_id][0]
    assert error_code(add(api, login(api), dish.id)) == "RESTAURANT_CLOSED"


@pytest.mark.parametrize(
    ("changes", "dish_id", "code"),
    [
        ({"diet": "veg"}, "D0002", "DIET_VIOLATION"),
        ({"diet": "jain"}, "D0001", "DIET_VIOLATION"),  # veg, but not jain friendly
        ({"allergens": ["dairy"]}, "D0053", "ALLERGEN_CONFLICT"),
        ({"allergens": ["doodh"]}, "D0053", "ALLERGEN_CONFLICT"),
    ],
)
def test_diet_and_allergens_are_enforced(api, changes: dict, dish_id: str, code: str):
    user = login(api, **changes)
    assert error_code(add(api, user, dish_id)) == code
    assert cart(api, user) == EMPTY


def test_every_reason_is_reported(api: TestClient):
    user = login(api, diet="veg")
    dish = next(d for d in CATALOG.menus["R013"] if d.veg_type != "veg")
    reasons = add(api, user, dish.id).json()["error"]["reasons"]
    assert reasons == ["DIET_VIOLATION", "RESTAURANT_CLOSED"]


def test_missing_data_is_refused(api: TestClient):
    dishes = api.app.state.shop.catalog.dishes
    dishes["D0001"] = dishes["D0001"].model_copy(update={"allergens": None})
    assert error_code(add(api, login(api), "D0001")) == "CANNOT_VERIFY"


def test_every_policy_reason_has_a_hint():
    assert {str(reason) for reason in ReasonCode} <= set(HINTS)


@pytest.mark.parametrize("dish_id", ["D9999", "", "d0001", "R001"])
def test_unknown_dishes(api: TestClient, dish_id: str):
    assert error_code(add(api, login(api), dish_id)) == "DISH_NOT_FOUND"


def test_set_quantity_and_remove(api: TestClient):
    user = login(api)
    add(api, user, "D0001", 2)
    add(api, user, "D0003")

    def set_qty(dish_id: str, qty: int):
        return api.put(f"/api/cart/items/{dish_id}", headers=user, json={"qty": qty})

    assert quantities(set_qty("D0001", 7).json()) == {"D0001": 7, "D0003": 1}
    assert error_code(set_qty("D0001", 21)) == "INVALID_QUANTITY"
    assert error_code(set_qty("D0001", -1)) == "INVALID_QUANTITY"
    assert quantities(set_qty("D0001", 0).json()) == {"D0003": 1}
    assert set_qty("D0001", 0).status_code == 200  # removing twice is harmless
    assert error_code(set_qty("D0100", 1)) == "CART_RESTAURANT_MISMATCH"
    assert set_qty("D0003", 0).json() == EMPTY


def test_clear(api: TestClient):
    user = login(api)
    add(api, user, "D0001")
    assert api.delete("/api/cart", headers=user).json() == EMPTY
    assert cart(api, user) == EMPTY


def test_another_city_is_allowed_with_a_warning(api: TestClient):
    user = login(api, "Delhi")
    view = add(api, user, "D0001").json()
    assert [warning["code"] for warning in view["warnings"]] == ["DIFFERENT_CITY"]
    assert cart(api, user) == view
    assert add(api, login(api), "D0001").json()["warnings"] == []


def test_carts_are_private(api: TestClient):
    asha, ravi = login(api), login(api)
    add(api, asha, "D0001", 2)
    assert cart(api, ravi) == EMPTY
    add(api, ravi, "D0100")
    api.delete("/api/cart", headers=ravi)
    assert quantities(cart(api, asha)) == {"D0001": 2}


def test_hours_block_only_when_enforced(make_api, clock):
    clock.now = clock.now.replace(hour=4)
    relaxed = make_api()
    assert add(relaxed, login(relaxed), "D0001").status_code == 200
    strict = make_api(enforce_hours=True)
    user = login(strict)
    assert error_code(add(strict, user, "D0001")) == "RESTAURANT_CLOSED"
    overnight = next(
        r for r in CATALOG.restaurants.values() if r.open_hours == "18:00-02:00"
    )
    dish = CATALOG.menus[overnight.id][0].id
    clock.now = clock.now.replace(hour=1, minute=59)
    assert add(strict, user, dish).status_code == 200
    clock.now = clock.now.replace(hour=2, minute=0)
    assert error_code(add(strict, user, dish)) == "RESTAURANT_CLOSED"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/cart"),
        ("DELETE", "/api/cart"),
        ("POST", "/api/cart/items"),
        ("PUT", "/api/cart/items/D0001"),
    ],
)
def test_a_token_is_required(api: TestClient, method: str, path: str):
    body = {"dish_id": "D0001", "qty": 1}
    assert api.request(method, path, json=body).status_code == 401


def test_ten_adds_at_once_are_all_counted(live_url: str):
    with httpx2.Client(base_url=live_url, timeout=30) as http:
        user = login(http)
        with ThreadPoolExecutor(10) as pool:
            responses = list(pool.map(lambda _: add(http, user, "D0001"), range(10)))
        assert {response.status_code for response in responses} == {200}
        assert quantities(cart(http, user)) == {"D0001": 10}
