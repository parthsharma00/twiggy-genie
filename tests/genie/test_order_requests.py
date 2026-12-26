"""Cancel and track messages are about orders. They must never reach the dish search."""

import pytest

from app.catalog import load_catalog

catalog = load_catalog()


def order(p, clock, text: str) -> dict:
    """Place an order through the chat, and return it."""
    p.say("clear my cart")
    p.say(text)
    p.say("yes")
    clock.advance(seconds=5)  # so that the next order is clearly later
    return p.orders[0]


def statuses(p) -> list[str]:
    return [placed["status"] for placed in p.orders]


@pytest.mark.parametrize(
    "text",
    [
        "cancel the kathi roll order",
        "cancel my last order",
        "cancel that",
        "Cancel the kathi roll",
        "please cancel my kathi roll order",
        "can I cancel my order?",
    ],
)
def test_cancel_asks_first_and_never_touches_the_cart(person, clock, text) -> None:
    p = person()
    order(p, clock, "kathi roll")
    turn = p.say(text)
    assert turn.asks == "cancel_order" and "Kathi Roll" in turn.text
    assert p.cart == {} and statuses(p) == ["PLACED"]
    p.say("yes")
    assert statuses(p) == ["CANCELLED"] and p.cart == {}


@pytest.mark.parametrize(
    "text",
    [
        "where is my order",
        "where is my first order from Sweet Corner 85",
        "track my order",
        "where is my masala dosa?",
        "when will my food arrive",
        "what is the status of my order",
        "how long until my order comes?",
    ],
)
def test_track_never_builds_or_changes_a_cart(person, clock, text) -> None:
    p = person()
    order(p, clock, "masala dosa from Sweet Corner 85")
    p.say("lemon rice")
    cart = p.cart
    turn = p.say(text)
    assert "Sweet Corner 85 is PLACED" in turn.text
    assert p.cart == cart and "add_to_cart" not in turn.tools


def test_the_named_order_is_cancelled_and_not_the_latest(person, clock) -> None:
    p = person()
    order(p, clock, "kathi roll")
    order(p, clock, "masala dosa")
    turn = p.say("cancel the kathi roll order")
    assert "Kathi Roll" in turn.text and "Dosa" not in turn.text
    p.say("yes, cancel the order")
    assert statuses(p) == ["PLACED", "CANCELLED"]


def test_first_and_last(person, clock) -> None:
    p = person()
    order(p, clock, "kathi roll")
    order(p, clock, "masala dosa")
    assert "Kathi Roll" in p.say("cancel my first order").text
    p.say("no")
    assert "Dosa" in p.say("cancel my last order").text


def test_an_order_that_does_not_exist_is_not_swapped_for_another(person, clock) -> None:
    p = person()
    order(p, clock, "masala dosa")
    for text in ("cancel the kathi roll order", "cancel my order from Dosa Junction 7"):
        turn = p.say(text)
        assert turn.asks is None and "no order" in turn.text.lower()
    turn = p.say("where is my kathi roll order")
    assert "no order" in turn.text.lower() and "is PLACED" in turn.text
    assert statuses(p) == ["PLACED"] and p.cart == {}


def test_tracking_names_all_live_orders(person, clock) -> None:
    p = person()
    first = order(p, clock, "kathi roll")
    second = order(p, clock, "masala dosa from Sweet Corner 85")
    text = p.say("where is my order").text
    assert first["restaurant_name"] in text and second["restaurant_name"] in text
    p.say("cancel my last order")
    p.say("yes")
    text = p.say("track my order").text
    assert first["restaurant_name"] in text and "Sweet Corner 85" not in text


def test_cancel_that_with_no_placed_order_empties_the_cart(person) -> None:
    p = person()
    p.say("masala dosa")
    turn = p.say("cancel that")
    assert p.cart == {} and p.orders == [] and turn.question is None
    assert "cart is empty" in turn.text

    p.put("D0001")
    p.say("cancel that")
    assert p.cart == {}
    assert "no order" in p.say("cancel that").text  # nothing at all to cancel


def test_cancel_that_on_a_preview_leaves_the_placed_order_alone(person, clock) -> None:
    p = person()
    order(p, clock, "masala dosa")
    p.say("lemon rice")
    turn = p.say("cancel that")
    assert turn.question is None and statuses(p) == ["PLACED"] and p.cart


def test_cancel_with_no_order_adds_nothing(person) -> None:
    p = person()
    for text in ("cancel the kathi roll order", "cancel my last order"):
        turn = p.say(text)
        assert "no order" in turn.text and p.cart == {} and turn.asks is None


def test_a_late_order_cannot_be_cancelled(person, clock) -> None:
    p = person()
    order(p, clock, "masala dosa")
    clock.advance(minutes=6)
    turn = p.say("cancel my last order")
    assert "too late" in turn.text and turn.asks is None
    assert statuses(p) == ["PREPARING"]


def test_yes_cancel_the_order_does_not_answer_another_question(person) -> None:
    p = person()
    p.say("masala dosa")
    p.say("yes, cancel the order")
    assert p.orders == []
