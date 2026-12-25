"""Demo for M2: a full order, some refusals, the second ask above Rs 2,000, and a cancel.

Run from the repo root: python scripts/demo_m2.py
"""

import tempfile

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


def main() -> None:
    folder = tempfile.mkdtemp()  # a throwaway database
    app = create_app(Settings(database_url=f"sqlite:///{folder}/demo.db"))
    with TestClient(app) as api:
        body = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}
        token = api.post("/api/eval/token", json=body).json()["token"]
        api.headers["Authorization"] = f"Bearer {token}"

        print("1. Search: spicy veg dishes up to Rs 300")
        filters = {"veg_only": True, "max_price": 300, "min_spice": 4, "limit": 3}
        for hit in api.get("/api/restaurants", params=filters).json()["restaurants"]:
            dish = hit["best_dishes"][0]
            print(f"   {hit['id']} {hit['name']}, rated {hit['rating']}:", end=" ")
            print(f"{dish['name']}, Rs {dish['price']}, {dish['eta_minutes']} min")

        print("2. Refusals")
        add(api, "D0002", 1)
        add(api, "D0001", 21)

        print("3. An order")
        add(api, "D0001", 2)
        first = preview(api)
        order = place(api, first)
        print("   The same id again:")
        assert place(api, first) == order

        print("4. An order above Rs 2,000 is asked for twice")
        add(api, "D0001", 6)
        big = preview(api)
        place(api, big)
        order = place(api, big)

        print("5. Cancel")
        cancelled = api.post(f"/api/orders/{order['order_id']}/cancel").json()
        print(f"   {cancelled['order_id'][:8]} is {cancelled['status']}")


def add(api: TestClient, dish_id: str, qty: int) -> None:
    body = {"dish_id": dish_id, "qty": qty}
    reply = api.post("/api/cart/items", json=body).json()
    result = refusal(reply) or f"cart total Rs {reply['total']}"
    print(f"   add {qty} x {dish_id}: {result}")


def preview(api: TestClient) -> str:
    shown = api.post("/api/orders/preview").json()
    print(f"   preview: Rs {shown['total']}, {shown['eta_minutes']} min, to", end=" ")
    print(f"{shown['address']}; ask twice: {shown['requires_extra_confirmation']}")
    return shown["confirmation_id"]


def place(api: TestClient, confirmation_id: str) -> dict:
    body = {"confirmation_id": confirmation_id}
    reply = api.post("/api/orders", json=body).json()
    result = refusal(reply) or f"order {reply['order_id'][:8]} is {reply['status']}"
    print(f"   place: {result}")
    return reply


def refusal(reply: dict) -> str | None:
    if "error" not in reply:
        return None
    return f"{reply['error']['code']}. {reply['error']['hint']}"


if __name__ == "__main__":
    main()
