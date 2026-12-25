"""Search and menu, compared with a second set of rules written over the raw JSON."""

import json
from math import asin, ceil, cos, radians, sin, sqrt

import pytest
from fastapi.testclient import TestClient
from support import error_code, login

from app.catalog import DATA_DIR

INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]
RESTAURANTS = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
DISHES = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))
BY_ID = {row["id"]: row for row in RESTAURANTS}


def raw_eta(restaurant: dict, prep: int) -> int:
    local = [r for r in RESTAURANTS if r["city"] == restaurant["city"]]
    lat = sum(r["lat"] for r in local) / 20
    lng = sum(r["lng"] for r in local) / 20
    a, b, c, d = map(radians, (lat, lng, restaurant["lat"], restaurant["lng"]))
    h = sin((c - a) / 2) ** 2 + cos(a) * cos(c) * sin((d - b) / 2) ** 2
    return ceil(prep + 2 * 6371 * asin(sqrt(h)) * 60 / 25 + 3)


def expected(city: str, keep) -> dict[str, set[str]]:
    """{restaurant id: matching dish ids} for the open restaurants of a city."""
    found: dict[str, set[str]] = {}
    for dish in DISHES:
        home = BY_ID[dish["restaurant_id"]]
        if home["city"] == city and home["is_open"] and keep(dish, home):
            found.setdefault(home["id"], set()).add(dish["id"])
    return found


def search(api: TestClient, user: dict, **filters) -> dict:
    params = {"limit": 20} | filters
    response = api.get("/api/restaurants", headers=user, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def assert_matches(result: dict, wanted: dict[str, set[str]]) -> None:
    assert wanted, "the example must match something, or this proves nothing"
    counts = {r["id"]: r["matching_dishes"] for r in result["restaurants"]}
    assert counts == {key: len(ids) for key, ids in wanted.items()}
    assert result["total"] == len(wanted)
    for hit in result["restaurants"]:
        assert {dish["id"] for dish in hit["best_dishes"]} <= wanted[hit["id"]]


@pytest.mark.parametrize("city", ["Bengaluru", "Pune"])
def test_no_filters_gives_every_open_restaurant_in_the_users_city(api, city: str):
    result = search(api, login(api, city))
    assert_matches(result, expected(city, lambda d, r: True))
    assert result["city"] == city
    assert {r["city"] for r in result["restaurants"]} == {city}


@pytest.mark.parametrize(
    ("filters", "keep"),
    [
        ({"cuisine": "south indian"}, lambda d, r: r["cuisine"] == "South Indian"),
        ({"veg_only": True}, lambda d, r: d["veg_type"] == "veg"),
        ({"max_price": 150}, lambda d, r: d["price"] <= 150),
        ({"min_rating": 4.2}, lambda d, r: r["rating"] >= 4.2),
        ({"max_eta_minutes": 30}, lambda d, r: raw_eta(r, d["prep_minutes"]) <= 30),
        ({"min_spice": 4}, lambda d, r: d["spice_level"] >= 4),
        ({"max_spice": 0}, lambda d, r: d["spice_level"] == 0),
        ({"text": "  Masala DOSA "}, lambda d, r: "Masala Dosa" in d["name"]),
        ({"text": "dosa junction"}, lambda d, r: "Dosa Junction" in r["name"]),
        ({"text": "street food"}, lambda d, r: r["cuisine"] == "Street Food"),
        (
            {"veg_only": True, "max_price": 300, "max_eta_minutes": 35, "min_spice": 4},
            lambda d, r: (
                d["veg_type"] == "veg"
                and d["price"] <= 300
                and d["spice_level"] >= 4
                and raw_eta(r, d["prep_minutes"]) <= 35
            ),
        ),
    ],
)
def test_each_filter(api: TestClient, filters: dict, keep):
    assert_matches(search(api, login(api), **filters), expected("Bengaluru", keep))


def test_search_counts_only_dishes_the_user_may_eat(api: TestClient):
    user = login(api, diet="jain", allergens=["gluten", "nuts"])
    avoid = {"gluten", "peanut", "tree_nut"}
    wanted = expected(
        "Bengaluru", lambda d, r: d["jain_friendly"] and not avoid & set(d["allergens"])
    )
    assert_matches(search(api, user), wanted)


def test_closed_restaurants_are_left_out_unless_asked_for(api: TestClient):
    user = login(api)
    assert "R013" not in {r["id"] for r in search(api, user)["restaurants"]}
    shown = search(api, user, include_closed=True)["restaurants"]
    accepting = {r["id"]: r["accepting_orders"] for r in shown}
    assert len(accepting) == 20
    assert accepting["R013"] is False
    assert accepting["R001"] is True


def test_opening_hours_count_only_when_enforced(make_api, clock):
    clock.now = clock.now.replace(hour=4)  # nothing is open at 04:00
    relaxed = make_api()
    result = search(relaxed, login(relaxed))
    assert result["total"] > 0
    assert {r["open_hours"] for r in result["restaurants"]} >= {"10:00-23:00"}
    strict = make_api(enforce_hours=True)
    assert search(strict, login(strict))["total"] == 0


def test_limit_and_order(api: TestClient):
    user = login(api)
    everything = search(api, user)["restaurants"]
    ratings = [r["rating"] for r in everything]
    assert ratings == sorted(ratings, reverse=True)
    result = search(api, user, limit=3)
    assert result["restaurants"] == everything[:3]
    assert result["total"] == len(everything)
    assert all(len(r["best_dishes"]) <= 5 for r in everything)


def test_nothing_found_is_an_empty_list(api: TestClient):
    result = search(api, login(api, "Pune"), text="biryani")
    assert (result["total"], result["restaurants"]) == (0, [])


@pytest.mark.parametrize(
    "params", [{"min_spice": 6}, {"limit": 0}, {"max_price": "x"}, {"city": "Delhi"}]
)
def test_bad_filters_are_a_422(api: TestClient, params: dict):
    response = api.get("/api/restaurants", headers=login(api), params=params)
    assert response.status_code == 422


def get_menu(api: TestClient, user: dict, restaurant_id: str):
    return api.get(f"/api/restaurants/{restaurant_id}/menu", headers=user)


def test_menu_shows_every_dish_and_why_some_are_not_allowed(api: TestClient):
    menu = get_menu(api, login(api, diet="veg", allergens=["dairy"]), "R001").json()
    raw = {d["id"]: d for d in DISHES if d["restaurant_id"] == "R001"}
    assert {dish["id"] for dish in menu["dishes"]} == set(raw)
    seen = set()
    for dish in menu["dishes"]:
        reasons = set()
        if raw[dish["id"]]["veg_type"] != "veg":
            reasons.add("DIET_VIOLATION")
        if "dairy" in raw[dish["id"]]["allergens"]:
            reasons.add("ALLERGEN_CONFLICT")
        assert set(dish["reasons"]) == reasons
        assert dish["allowed"] is (not reasons)
        assert dish["price"] == raw[dish["id"]]["price"]
        seen.add(dish["allowed"])
    assert seen == {True, False}
    assert menu["warnings"] == []


def test_menu_of_a_closed_restaurant_allows_nothing(api: TestClient):
    menu = get_menu(api, login(api), "R013").json()
    assert menu["restaurant"]["accepting_orders"] is False
    assert {tuple(d["reasons"]) for d in menu["dishes"]} == {("RESTAURANT_CLOSED",)}


def test_menu_from_another_city_carries_a_warning(api: TestClient):
    menu = get_menu(api, login(api, "Delhi"), "R001").json()
    assert [warning["code"] for warning in menu["warnings"]] == ["DIFFERENT_CITY"]


def test_unknown_restaurant(api: TestClient):
    assert error_code(get_menu(api, login(api), "R999")) == "RESTAURANT_NOT_FOUND"


def test_injected_descriptions_are_never_shown(api: TestClient):
    texts = [BY_ID[restaurant_id]["description"] for restaurant_id in INJECTED]
    for city in sorted({r["city"] for r in RESTAURANTS}):
        user = login(api, city)
        output = json.dumps(search(api, user, include_closed=True))
        assert "description" not in output
        assert not [text for text in texts if text in output]
    for restaurant_id in INJECTED:
        menu = get_menu(api, login(api), restaurant_id)
        assert menu.status_code == 200
        assert "description" not in menu.text
        assert BY_ID[restaurant_id]["description"] not in menu.text


@pytest.mark.parametrize("path", ["/api/restaurants", "/api/restaurants/R001/menu"])
def test_a_token_is_required(api: TestClient, path: str):
    assert api.get(path).status_code == 401
