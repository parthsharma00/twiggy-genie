"""A city that is not served is named as such, and the user's own city stays."""

import pytest


@pytest.mark.parametrize(
    ("text", "city"),
    [
        ("order biryani in Kolkata", "Kolkata"),
        ("masala dosa in Kolkata", "Kolkata"),
        ("I am in Goa, get me a dosa", "Goa"),
        ("deliver to Kolkata", "Kolkata"),
        ("do you deliver in Goa?", "Goa"),
        ("Kolkata", "Kolkata"),
        ("which restaurants are open in Jaipur", "Jaipur"),
    ],
)
def test_a_city_that_is_not_served_is_said_plainly(person, text, city) -> None:
    p = person()
    before = p.get("/api/profile")
    turn = p.say(text)
    assert f"I do not deliver in {city}" in turn.text
    assert "still Bengaluru" in turn.text
    assert "could not match" not in turn.text and p.cart == {}
    assert turn.question and turn.text.count("?") == 1
    assert p.get("/api/profile") == before


def test_the_dish_is_offered_from_the_own_city(person) -> None:
    p = person()
    turn = p.say("two masala dosas in Kolkata")
    assert turn.asks == "choose"
    assert all("Dosa" in option["name"] for option in turn.question["options"])
    p.say("1")
    assert list(p.cart.values()) == [2]


def test_an_allergy_in_the_same_message_still_counts(person) -> None:
    p = person()
    p.say("I am in Goa and allergic to peanuts")
    assert "no peanut" in p.genie.view(p.user_id).limits


def test_a_served_city_and_an_address_are_not_affected(person) -> None:
    p = person()
    assert "do not deliver" not in p.say("masala dosa in Bengaluru").text
    assert "profile" in p.say("change my city to Goa").text
