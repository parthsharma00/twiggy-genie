"""A question, or a wish to see a menu, never puts anything in the cart."""

import pytest


@pytest.mark.parametrize(
    "text",
    [
        "can I see the menu for Sweet Corner 85?",
        "show me the menu of Dosa Junction 7",
        "menu",
        "the menu of Sweet Corner 85 please",
        "I want to see the menu",
        "is the masala dosa spicy?",
        "how much is the masala dosa",
        "what does the masala dosa cost?",
        "price of masala dosa",
        "what is a masala dosa?",
        "tell me about the masala dosa",
        "why is the masala dosa so popular",
        "does Sweet Corner 85 have lemon rice?",
        "do you have a masala dosa?",
        "can you tell me what is in the masala dosa",
        "which is better, masala dosa or lemon rice?",
        "how are you?",
        "are you a robot?",
        "what can you do for me",
        "how does this work",
    ],
)
def test_a_question_adds_nothing(person, text) -> None:
    p = person()
    for _ in range(2):  # also the second time, when Genie used to guess
        turn = p.say(text)
        assert p.cart == {} and p.orders == []
        assert "add_to_cart" not in turn.tools
        assert turn.question


def test_a_question_does_not_change_a_cart(person) -> None:
    p = person()
    p.say("lemon rice")
    cart = p.cart
    p.say("is the masala dosa spicy?")
    p.say("can I see the menu for Sweet Corner 85?")
    assert p.cart == cart and p.orders == []


@pytest.mark.parametrize(
    "text",
    [
        "can I get a masala dosa?",
        "could you order me a masala dosa",
        "masala dosa please",
        "I want a masala dosa",
        "I am hungry, get me a masala dosa from Sweet Corner 85",
        "will you get me a masala dosa",
    ],
)
def test_a_polite_order_is_still_an_order(person, text) -> None:
    p = person()
    assert p.say(text).asks == "place" and len(p.cart) == 1


def test_the_answer_shows_price_and_spice(person) -> None:
    turn = person().say("is the masala dosa spicy?")
    details = [option["detail"] for option in turn.question["options"]]
    assert any("spice 3 of 5" in detail and "Rs 343" in detail for detail in details)
