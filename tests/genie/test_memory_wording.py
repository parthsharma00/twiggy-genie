"""Genie says "remember" for what it keeps for later chats, and only for that."""

import pytest


@pytest.mark.parametrize(
    ("text", "food"),
    [("I hate biryani", "biryani"), ("I don't like peanuts", "peanut")],
)
def test_a_lasting_dislike_is_said_to_be_remembered(person, text, food) -> None:
    p = person()
    said = p.say(text).text
    assert f"I will remember to leave out {food}" in said
    assert "rest of this chat" not in said
    p.genie.reset(p.user_id)
    said = p.say("hi").text  # and it really is
    assert f"I will remember to leave out {food}" in said
    assert "rest of this chat" not in said


def test_what_is_only_for_now_is_not_called_remembered(person) -> None:
    said = person().say("no biryani").text
    assert "For the rest of this chat I will leave out biryani" in said
    assert "remember" not in said


def test_both_in_one_message(person) -> None:
    said = person().say("I hate biryani, get me a dosa without nuts").text
    assert "remember to leave out biryani, also in later chats" in said
    assert "For the rest of this chat I will leave out" in said and "nut" in said
