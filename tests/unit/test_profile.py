import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.cart import locked_user
from app.catalog import City, load_catalog
from app.db import User
from app.main import create_app
from app.settings import Settings
from app.users import user_location

BODY = {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 400}


def login(api: TestClient, **changes) -> dict[str, str]:
    """Create a user and return the header that identifies them."""
    response = api.post("/api/eval/token", json=BODY | changes)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_profile_shows_what_was_sent(api: TestClient):
    profile = api.get("/api/profile", headers=login(api)).json()
    assert profile.pop("user_id")
    assert profile == {
        "city": "Pune",
        "address": "City centre, Pune",
        "lat": None,
        "lng": None,
        "diet": "veg",
        "allergens": ["peanut"],
        "budget": 400,
    }


def test_input_is_forgiving_about_case_and_synonyms(api: TestClient):
    changes = {"diet": " Veg ", "city": "PUNE", "allergens": ["nuts", "Dahi"]}
    profile = api.get("/api/profile", headers=login(api, **changes)).json()
    assert (profile["diet"], profile["city"]) == ("veg", "Pune")
    assert profile["allergens"] == ["dairy", "peanut", "tree_nut"]


def test_unknown_extra_fields_do_not_lock_a_caller_out(api: TestClient):
    login(api, name="Asha")


@pytest.mark.parametrize("budget", [True, 1.5, 1_000_001])
def test_odd_budgets_are_refused(api: TestClient, budget):
    response = api.post("/api/eval/token", json=BODY | {"budget": budget})
    assert response.status_code == 422


def test_nan_is_a_422_not_a_crash(api: TestClient):
    text = '{"diet": "veg", "allergens": [], "city": "Pune", "budget": NaN}'
    headers = {"Content-Type": "application/json"}
    response = api.post("/api/eval/token", content=text, headers=headers)
    assert response.status_code == 422


def test_a_field_name_that_is_not_valid_text_is_a_422(api: TestClient):
    # Half of an emoji: json accepts it, but it cannot be written as UTF-8.
    headers = login(api) | {"Content-Type": "application/json"}
    response = api.patch("/api/profile", content=r'{"\ud83d": 1}', headers=headers)
    assert response.status_code == 422


@pytest.mark.parametrize("method", ["GET", "PATCH"])
@pytest.mark.parametrize("header", [None, "Bearer wrong", "Basic abc"])
def test_profile_needs_a_valid_token(api: TestClient, method: str, header):
    headers = {"Authorization": header} if header else {}
    response = api.request(method, "/api/profile", headers=headers, json={"budget": 1})
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_users_never_see_or_change_each_other(api: TestClient):
    asha, ravi = login(api), login(api, diet="nonveg", city="Delhi")
    before = api.get("/api/profile", headers=ravi).json()
    api.patch("/api/profile", headers=asha, json={"budget": 999, "diet": "jain"})
    assert api.get("/api/profile", headers=ravi).json() == before
    assert api.get("/api/profile", headers=asha).json()["budget"] == 999


def test_patch_changes_only_what_is_sent(api: TestClient):
    user = login(api)
    before = api.get("/api/profile", headers=user).json()
    change = {"address": "  12  MG Road ", "lat": 18.52, "lng": 73.85}
    response = api.patch("/api/profile", headers=user, json=change)
    assert response.status_code == 200
    assert response.json() == before | change | {"address": "12 MG Road"}
    assert api.get("/api/profile", headers=user).json() == response.json()


def test_null_clears_the_optional_fields(api: TestClient):
    user = login(api)
    here = {"address": "12 MG Road", "lat": 18.52, "lng": 73.85}
    api.patch("/api/profile", headers=user, json=here)
    cleared = dict.fromkeys(["address", "lat", "lng", "budget"])
    profile = api.patch("/api/profile", headers=user, json=cleared).json()
    assert profile["address"] == "City centre, Pune"
    assert (profile["lat"], profile["lng"], profile["budget"]) == (None, None, None)


def test_a_new_city_drops_the_old_address(api: TestClient):
    user = login(api)
    here = {"address": "12 MG Road", "lat": 18.52, "lng": 73.85}
    api.patch("/api/profile", headers=user, json=here)
    same = api.patch("/api/profile", headers=user, json={"city": "Pune"}).json()
    assert same["address"] == "12 MG Road"
    moved = api.patch("/api/profile", headers=user, json={"city": "Delhi"}).json()
    assert moved["address"] == "City centre, Delhi"
    assert (moved["lat"], moved["lng"]) == (None, None)


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"diet": "vegan"}, "diet"),
        ({"diet": None}, "diet"),
        ({"allergens": None}, "allergens"),
        ({"allergies": ["soy"]}, "allergies"),
        ({"lat": 18.52}, "lat"),
        ({"lat": 18.52, "lng": None}, "lat"),
        ({"lat": 28.6, "lng": 77.2}, "lat"),  # Delhi, but the user is in Pune
        ({"city": "Delhi", "lat": 18.52, "lng": 73.85}, "lat"),
        ({"address": "   "}, "address"),
        ({"address": "x" * 301}, "address"),
        ({"address": "a\u0000b"}, "address"),
    ],
)
def test_a_bad_patch_changes_nothing(api: TestClient, change: dict, field: str):
    user = login(api)
    before = api.get("/api/profile", headers=user).json()
    response = api.patch("/api/profile", headers=user, json=change)
    assert response.status_code == 422
    assert field in response.text
    assert api.get("/api/profile", headers=user).json() == before


def test_location_defaults_to_the_city_centroid():
    catalog = load_catalog()
    user = User(city="Pune", lat=None, lng=None)
    assert user_location(user, catalog) == catalog.centroids[City.PUNE]
    user.lat, user.lng = 18.5, 73.9
    assert user_location(user, catalog) == (18.5, 73.9)


def test_only_a_hash_of_the_token_is_stored(tmp_path: Path, settings: Settings):
    with TestClient(create_app(settings)) as api:
        token = login(api)["Authorization"].removeprefix("Bearer ")
    stored = b"".join(file.read_bytes() for file in tmp_path.glob("test.db*"))
    assert b"peanut" in stored  # the user is in there, so this test can fail
    assert token.encode() not in stored


def test_users_survive_a_restart(settings: Settings):
    with TestClient(create_app(settings)) as api:
        user = login(api)
        before = api.get("/api/profile", headers=user).json()
    with TestClient(create_app(settings)) as api:
        assert api.get("/api/profile", headers=user).json() == before


def test_an_edit_waits_for_the_one_before_it(api: TestClient):
    """Coordinates that fit the old city must not be saved after a move to a new one."""
    headers = login(api, city="Pune")
    user_id = api.get("/api/profile", headers=headers).json()["user_id"]
    pune = {"address": "12 MG Road", "lat": 18.52, "lng": 73.85}
    with ThreadPoolExecutor(1) as pool, api.app.state.sessions() as session:
        with locked_user(session, user_id) as user:
            edit = pool.submit(api.patch, "/api/profile", headers=headers, json=pune)
            time.sleep(0.5)  # long enough for the edit to start, and then wait for us
            assert not edit.done()
            user.city = "Delhi"
        assert edit.result().status_code == 422
    profile = api.get("/api/profile", headers=headers).json()
    assert (profile["city"], profile["lat"]) == ("Delhi", None)
