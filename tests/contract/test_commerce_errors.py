"""What callers rely on: every refusal has a stable code, a message and a hint.

Locked after its first commit. If a test here looks wrong, stop and ask.
"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from support import FakeClock, login

POLICY_CODES = {
    "DIET_VIOLATION",
    "ALLERGEN_CONFLICT",
    "RESTAURANT_CLOSED",
    "CART_RESTAURANT_MISMATCH",
    "INVALID_QUANTITY",
}


def add(api: TestClient, user: dict, dish_id: str = "D0001", qty: int = 1):
    body = {"dish_id": dish_id, "qty": qty}
    return api.post("/api/cart/items", headers=user, json=body)


def preview(api: TestClient, user: dict):
    return api.post("/api/orders/preview", headers=user)


def place(api: TestClient, user: dict, confirmation_id: str):
    body = {"confirmation_id": confirmation_id}
    return api.post("/api/orders", headers=user, json=body)


def ready(api: TestClient, qty: int = 1, **profile) -> tuple[dict, str]:
    user = login(api, **profile)
    assert add(api, user, qty=qty).status_code == 200
    return user, preview(api, user).json()["confirmation_id"]


def diet_violation(api, clock):
    return add(api, login(api, diet="veg"), "D0002")


def allergen_conflict(api, clock):
    return add(api, login(api, allergens=["dairy"]), "D0053")


def restaurant_closed(api, clock):
    menu = api.get("/api/restaurants/R013/menu", headers=login(api)).json()
    return add(api, login(api), menu["dishes"][0]["id"])


def cart_restaurant_mismatch(api, clock):
    user = login(api)
    add(api, user, "D0001")
    return add(api, user, "D0100")


def invalid_quantity(api, clock):
    return add(api, login(api), qty=21)


def restaurant_not_found(api, clock):
    return api.get("/api/restaurants/R999/menu", headers=login(api))


def dish_not_found(api, clock):
    return add(api, login(api), "D9999")


def cart_empty(api, clock):
    return preview(api, login(api))


def confirmation_invalid(api, clock):
    return place(api, login(api), "0" * 32)


def confirmation_expired(api, clock):
    user, confirmation_id = ready(api)
    clock.advance(minutes=10)
    return place(api, user, confirmation_id)


def cart_changed(api, clock):
    user, confirmation_id = ready(api)
    add(api, user)
    return place(api, user, confirmation_id)


def over_budget(api, clock):
    user, confirmation_id = ready(api, budget=342)
    return place(api, user, confirmation_id)


def high_value_confirmation_required(api, clock):
    user, confirmation_id = ready(api, qty=6)
    return place(api, user, confirmation_id)


def order_not_found(api, clock):
    return api.get(f"/api/orders/{'0' * 32}", headers=login(api))


def order_not_cancellable(api, clock):
    user, confirmation_id = ready(api)
    order_id = place(api, user, confirmation_id).json()["order_id"]
    clock.advance(minutes=3)
    return api.post(f"/api/orders/{order_id}/cancel", headers=user)


CASES = [
    (diet_violation, 409),
    (allergen_conflict, 409),
    (restaurant_closed, 409),
    (cart_restaurant_mismatch, 409),
    (invalid_quantity, 409),
    (restaurant_not_found, 404),
    (dish_not_found, 404),
    (cart_empty, 409),
    (confirmation_invalid, 409),
    (confirmation_expired, 409),
    (cart_changed, 409),
    (over_budget, 409),
    (high_value_confirmation_required, 409),
    (order_not_found, 404),
    (order_not_cancellable, 409),
]


@pytest.mark.parametrize(("cause", "status"), CASES)
def test_refusals(api: TestClient, clock: FakeClock, cause: Callable, status: int):
    response = cause(api, clock)
    code = cause.__name__.upper()
    assert response.status_code == status
    error = response.json()["error"]
    assert set(error) == {"code", "message", "hint", "reasons"}
    assert error["code"] == code
    assert error["message"]
    assert error["hint"]
    assert error["reasons"] == ([code] if code in POLICY_CODES else [])


def test_a_fresh_token_has_an_empty_cart_and_no_orders(api: TestClient):
    user, _ = ready(api)  # someone else is already shopping
    fresh = login(api)
    cart = api.get("/api/cart", headers=fresh).json()
    assert (cart["lines"], cart["total"]) == ([], 0)
    assert api.get("/api/orders", headers=fresh).json() == []
    assert api.get("/api/cart", headers=user).json()["total"] == 343


def test_d0001_can_be_ordered(api: TestClient):
    user, confirmation_id = ready(api)
    order = place(api, user, confirmation_id).json()
    assert (order["status"], order["total"]) == ("PLACED", 343)


@pytest.mark.parametrize(
    "extra", [{"allow_over_budget": True}, {"user_id": "x"}, {"budget": 10**6}]
)
def test_unknown_fields_are_refused(api: TestClient, extra: dict):
    user, confirmation_id = ready(api, budget=342)
    for path, body in (
        ("/api/cart/items", {"dish_id": "D0001", "qty": 1}),
        ("/api/orders", {"confirmation_id": confirmation_id}),
    ):
        response = api.post(path, headers=user, json=body | extra)
        assert response.status_code == 422
    assert api.get("/api/orders", headers=user).json() == []


def test_no_route_offers_a_user_id_or_a_budget_override(api: TestClient):
    schema = api.get("/openapi.json").json()
    assert "/api/orders" in schema["paths"]
    assert "allow_over_budget" not in str(schema)
    inputs = [
        operation.get("parameters", []) + [operation.get("requestBody")]
        for path in schema["paths"].values()
        for operation in path.values()
    ]
    # Bodies are described by name, so follow those names, and the names inside them.
    models = schema["components"]["schemas"]
    seen, text = set(), str(inputs)
    while new := {name for name in models if f"schemas/{name}'" in text} - seen:
        seen |= new
        text += "".join(str(models[name]) for name in new)
    assert "PlaceOrder" in seen
    assert "user_id" not in text
