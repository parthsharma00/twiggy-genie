"""When the profile rules a dish out, Genie says that the profile is why."""

import pytest


@pytest.mark.parametrize(
    ("profile", "text", "why"),
    [
        ({"allergens": ["peanut"]}, "peanut chikki", "contains peanut"),
        ({"diet": "veg"}, "egg fried rice", "does not fit a veg diet"),
        ({"diet": "jain"}, "kathi roll", "does not fit a jain diet"),
    ],
)
def test_the_profile_is_named_as_the_reason(person, profile, text, why) -> None:
    p = person(**profile)
    turn = p.say(text)
    assert why in turn.text and "your profile" in turn.text
    assert p.cart == {}


def test_what_was_said_in_the_chat_is_not_blamed_on_the_profile(person) -> None:
    p = person()
    p.say("no egg please")
    turn = p.say("egg fried rice")
    assert "contains egg" in turn.text and "you said in this chat" in turn.text
    assert "your profile" not in turn.text


def test_both_reasons_are_told_apart(person) -> None:
    p = person(diet="veg")
    p.say("I am allergic to gluten")
    text = p.say("kathi roll").text
    assert "veg diet, as in your profile" in text
