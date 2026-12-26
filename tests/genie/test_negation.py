""" "Do not suggest fried" rules out fried food, and not the paneer that comes after it."""

import pytest

from app.catalog import Allergen, load_catalog
from app.genie.reader import Reader

catalog = load_catalog()
reader = Reader(catalog)


@pytest.mark.parametrize(
    "text",
    [
        "do not suggest fried",
        "do not suggest fried food",
        "do not suggest fried, I want paneer",
        "don't show me anything fried, I want a kadai paneer",
        "please don't recommend fried food, get me a kadai paneer",
    ],
)
def test_do_not_suggest_fried(person, text) -> None:
    message = reader.read(text)
    assert message.avoid == ["fried"] and message.allergens == frozenset()
    assert all("fried" not in wish.dish for wish in message.wishes)
    p = person(city="Delhi")
    p.say(text)
    assert p.genie.view(p.user_id).limits == ["no fried"]
    for dish_id in p.cart:
        assert "Fried" not in catalog.dishes[dish_id].name


@pytest.mark.parametrize("text", ["no fish", "no fish please, I want a kadai paneer"])
def test_no_fish_does_not_ban_dairy(text) -> None:
    assert Allergen.DAIRY not in reader.read(text).allergens


@pytest.mark.parametrize(
    ("text", "allergen"),
    [
        ("do not suggest peanuts", "peanut"),
        ("do not suggest anything with egg", "egg"),
        ("do not suggest fried food or paneer", "dairy"),
        ("don't recommend fish, egg or peanuts", "egg"),
        ("don't show me paneer", "dairy"),
        ("do not suggest anything my doctor forbids, like paneer", "dairy"),
        ("do not suggest fried, I am allergic to paneer", "dairy"),
    ],
)
def test_what_is_ruled_out_after_it_stays_ruled_out(text, allergen) -> None:
    assert Allergen(allergen) in reader.read(text).allergens
