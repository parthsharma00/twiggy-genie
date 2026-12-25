"""Demo for M1: create a user, read the profile, send a bad request, then check real dishes against the policy.

Run from the repo root: python scripts/demo_m1.py
"""

import tempfile
from datetime import datetime

from fastapi.testclient import TestClient

from app.catalog import load_catalog
from app.eta import distance_km, eta_minutes
from app.hours import IST
from app.main import create_app
from app.policy import Diet, DietProfile, check_policy, parse_allergens
from app.settings import Settings


def show_api() -> None:
    folder = tempfile.mkdtemp()  # a throwaway database
    app = create_app(Settings(database_url=f"sqlite:///{folder}/demo.db"))
    body = {"diet": "veg", "allergens": ["moongphali"], "city": "Bengaluru"}
    with TestClient(app) as api:
        print("POST /api/eval/token", body | {"budget": 500})
        token = api.post("/api/eval/token", json=body | {"budget": 500}).json()["token"]
        print(f"  -> token {token[:6]}... ({len(token)} characters)")

        headers = {"Authorization": f"Bearer {token}"}
        print("GET /api/profile\n  ->", api.get("/api/profile", headers=headers).json())

        bad = api.post("/api/eval/token", json=body | {"diet": "vegan"})
        print(f"diet=vegan\n  -> {bad.status_code} {bad.json()['detail'][0]['msg']}")


def show_policy() -> None:
    catalog = load_catalog()
    print(f"\n{len(catalog.restaurants)} restaurants, {len(catalog.dishes)} dishes")
    profile = DietProfile(Diet.VEG, parse_allergens(["dairy"]))
    print("Policy for a vegetarian who avoids dairy, 1 of each:")
    now = datetime.now(IST)
    for dish_id in ("D0001", "D0002", "D0053", "D0301", "D0501"):
        dish = catalog.dishes[dish_id]
        shop = catalog.restaurants[dish.restaurant_id]
        reasons = check_policy(profile, [], dish, 1, shop, now, enforce_hours=False)
        km = distance_km(shop.lat, shop.lng, *catalog.centroids[shop.city])
        print(
            f"  {dish.id} {dish.name:<24} {dish.veg_type:<7}"
            f" {eta_minutes([dish.prep_minutes], km):>3} min"
            f"  {', '.join(reasons) or 'allowed'}"
        )


if __name__ == "__main__":
    show_api()
    show_policy()
