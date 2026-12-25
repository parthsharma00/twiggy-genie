"""POST /api/eval/token: the contest's contract. LOCKED after its first commit (see CLAUDE.md)."""

import httpx2
import pytest
from support import ERAS, connect

VALID = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}


def request_token(base_url: str, body: object) -> httpx2.Response:
    return httpx2.post(f"{base_url}/api/eval/token", json=body, timeout=10)


def stored_profile(base_url: str, body: dict) -> dict:
    """Create a user, then read back what was saved for them."""
    response = request_token(base_url, body)
    assert response.status_code == 200, response.text
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    return httpx2.get(f"{base_url}/api/profile", headers=headers).json()


def assert_422_about(response: httpx2.Response, field: str) -> str:
    """The body must say which field is wrong. Returns the message."""
    assert response.status_code == 422
    problems = response.json()["detail"]
    assert [problem["loc"][:2] for problem in problems] == [["body", field]]
    return problems[0]["msg"]


def test_returns_a_token_without_any_auth(live_url: str):
    response = request_token(live_url, VALID)
    assert response.status_code == 200
    assert list(response.json()) == ["token"]
    assert len(response.json()["token"]) >= 32


@pytest.mark.anyio
@pytest.mark.parametrize(("mode", "version"), ERAS)
async def test_the_token_is_a_working_mcp_bearer_token(
    live_url: str, mode: str, version: str
):
    token = request_token(live_url, VALID).json()["token"]
    async with connect(live_url, token, mode) as client:
        assert client.protocol_version == version
        assert (await client.list_tools()).tools


def test_every_call_creates_a_fresh_user(live_url: str):
    tokens = [request_token(live_url, VALID).json()["token"] for _ in range(3)]
    users = set()
    for token in tokens:
        headers = {"Authorization": f"Bearer {token}"}
        profile = httpx2.get(f"{live_url}/api/profile", headers=headers).json()
        users.add(profile["user_id"])
    assert len(set(tokens)) == len(users) == 3


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_every_diet_is_kept(live_url: str, diet: str):
    assert stored_profile(live_url, VALID | {"diet": diet})["diet"] == diet


@pytest.mark.parametrize(
    "city", ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
)
def test_every_city_is_kept(live_url: str, city: str):
    assert stored_profile(live_url, VALID | {"city": city})["city"] == city


ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]


@pytest.mark.parametrize("words", [[], ALLERGENS, *([word] for word in ALLERGENS)])
def test_every_allergen_is_kept(live_url: str, words: list[str]):
    stored = stored_profile(live_url, VALID | {"allergens": words})["allergens"]
    assert sorted(stored) == sorted(words)


def test_budget_is_optional(live_url: str):
    without = {key: value for key, value in VALID.items() if key != "budget"}
    assert stored_profile(live_url, without)["budget"] is None
    assert stored_profile(live_url, VALID | {"budget": None})["budget"] is None
    assert stored_profile(live_url, VALID)["budget"] == 500


@pytest.mark.parametrize(
    ("field", "value", "hint"),
    [
        ("diet", "vegan", "eggetarian"),
        ("diet", None, "eggetarian"),
        ("city", "Kolkata", "Hyderabad"),
        ("city", "", "Hyderabad"),
        ("allergens", ["sesame"], "tree_nut"),
        ("allergens", ["peanut", ""], "tree_nut"),
        ("allergens", "peanut", "list"),
        ("allergens", None, "list"),
        ("budget", -1, "greater than"),
        ("budget", 0, "greater than"),
        ("budget", "cheap", "integer"),
    ],
)
def test_a_bad_value_is_a_clear_422(live_url: str, field: str, value, hint: str):
    message = assert_422_about(request_token(live_url, VALID | {field: value}), field)
    assert hint in message


@pytest.mark.parametrize("field", ["diet", "allergens", "city"])
def test_a_missing_field_is_a_clear_422(live_url: str, field: str):
    body = {key: value for key, value in VALID.items() if key != field}
    assert "required" in assert_422_about(request_token(live_url, body), field).lower()


@pytest.mark.parametrize("body", [[], "veg", None, 5])
def test_a_body_that_is_not_an_object_is_a_422(live_url: str, body):
    assert request_token(live_url, body).status_code == 422
