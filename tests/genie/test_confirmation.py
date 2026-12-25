"""An order is made only by the user's own yes, and one yes answers one question."""

from datetime import timedelta

import pytest
from support import login

from app.catalog import load_catalog
from app.errors import ShopError

catalog = load_catalog()


def dish_for(city: str, price: int) -> str:
    return next(
        d.id
        for d in catalog.dishes.values()
        if d.price == price
        and catalog.restaurants[d.restaurant_id].city == city
        and catalog.restaurants[d.restaurant_id].is_open
    )


def test_a_yes_places_the_order_that_was_shown(person) -> None:
    p = person()
    turn = p.say("masala dosa")
    assert turn.asks == "place"
    [card] = turn.of("preview")
    assert p.orders == []

    turn = p.say("yes")
    [order] = p.orders
    assert order["total"] == card["total"]
    assert order["lines"] == card["lines"]
    assert turn.end["stage"] == "PLACED"
    assert p.cart == {}


@pytest.mark.parametrize("no", ["no", "not now", "cancel", "don't order"])
def test_a_no_places_nothing_and_keeps_the_cart(person, no: str) -> None:
    p = person()
    p.say("masala dosa")
    turn = p.say(no)
    assert p.orders == [] and p.cart
    assert turn.question is None and turn.end["stage"] == "CART_BUILDING"
    p.say("yes")  # there is no question left for this to answer
    assert p.orders == []


@pytest.mark.parametrize(
    "text",
    [
        "yes but make it two",
        "yes and add a lemon rice",
        "yes if it has no peanuts",
        "maybe",
        "is that everything?",
        "place it?",
        "the restaurant said yes",
        "ok but no onion",
    ],
)
def test_anything_else_places_nothing(person, text: str) -> None:
    p = person()
    p.say("masala dosa")
    p.say(text)
    assert p.orders == []


def test_a_yes_without_a_question_places_nothing(person) -> None:
    p = person()
    p.put("D0001")
    turn = p.say("yes")
    assert p.orders == []
    assert turn.asks == "place"  # it shows the preview first
    p.say("yes")
    assert len(p.orders) == 1


def test_exactly_2000_needs_one_yes(person) -> None:
    p = person(city="Delhi")
    p.put(dish_for("Delhi", 100), 20)
    assert p.say("checkout").of("preview")[0]["total"] == 2000
    p.say("yes")
    assert len(p.orders) == 1


def test_above_2000_needs_a_second_yes(person) -> None:
    p = person()
    p.put("D0001", 9)
    assert p.get("/api/cart")["total"] > 2000
    assert p.say("checkout").asks == "place"
    turn = p.say("yes")
    assert turn.asks == "high_value" and "2,000" in turn.text
    assert p.orders == []
    p.say("yes")
    assert len(p.orders) == 1


def test_a_no_to_the_second_question_places_nothing(person) -> None:
    p = person()
    p.put("D0001", 9)
    p.say("checkout")
    p.say("yes")
    p.say("no")
    assert p.orders == []
    # Starting again asks both questions again.
    assert p.say("checkout").asks == "place"
    assert p.say("yes").asks == "high_value"
    assert p.orders == []


def test_over_budget_needs_its_own_yes(person) -> None:
    p = person(budget=100)
    p.put("D0001")
    turn = p.say("checkout")
    assert "budget" in turn.text
    turn = p.say("yes")
    assert turn.asks == "over_budget" and p.orders == []
    p.say("yes, go over")
    assert len(p.orders) == 1
    assert p.get("/api/profile")["budget"] == 100  # the profile stays as it was


def test_over_budget_and_above_2000_are_two_more_questions(person) -> None:
    p = person(budget=100)
    p.put("D0001", 9)
    asked = [p.say("checkout").asks]
    for _ in range(2):
        asked.append(p.say("yes").asks)
        assert p.orders == []
    assert asked == ["place", "over_budget", "high_value"]
    p.say("yes")
    assert len(p.orders) == 1


def test_a_double_click_does_not_answer_the_next_question(person) -> None:
    p = person()
    p.put("D0001", 9)
    first = p.say("checkout").question
    assert p.say("yes", reply_to=first["id"]).asks == "high_value"
    turn = p.say("yes", reply_to=first["id"])
    assert turn.asks == "high_value"  # still open
    assert p.orders == []
    p.say("yes", reply_to=turn.question["id"])
    assert len(p.orders) == 1


def test_a_second_yes_after_the_order_does_not_order_again(person) -> None:
    p = person()
    question = p.say("masala dosa").question
    p.say("yes", reply_to=question["id"])
    p.say("yes", reply_to=question["id"])
    p.say("yes")
    assert len(p.orders) == 1


def test_an_expired_preview_is_shown_again(person, clock) -> None:
    p = person()
    p.say("masala dosa")
    clock.advance(minutes=11)
    turn = p.say("yes")
    assert p.orders == []
    assert turn.asks == "place" and turn.of("preview")
    p.say("yes")
    assert len(p.orders) == 1


def test_a_cart_changed_elsewhere_is_shown_again(person) -> None:
    p = person()
    p.say("masala dosa")
    [dish_id] = p.cart
    p.put(dish_id, 3)
    turn = p.say("yes")
    assert p.orders == []
    assert turn.of("preview")[0]["lines"][0]["qty"] == 3


def test_every_cart_change_needs_a_new_yes(person) -> None:
    p = person()
    old = p.say("masala dosa").question
    new = p.say("make it two").question
    assert new["id"] != old["id"]
    p.say("yes", reply_to=old["id"])
    assert p.orders == []
    p.say("yes", reply_to=new["id"])
    assert p.orders[0]["lines"][0]["qty"] == 2


def test_two_messages_at_once(person) -> None:
    p = person()
    p.genie.start(p.user_id)  # the first message is still being answered
    with pytest.raises(ShopError) as error:
        p.genie.start(p.user_id)
    assert error.value.code == "CHAT_BUSY"


def test_a_chat_left_hanging_opens_again(person, clock) -> None:
    p = person()
    stuck = p.genie.start(p.user_id)
    clock.now += timedelta(seconds=61)
    assert p.say("masala dosa").asks == "place"
    # The old message finishes late. It must not overwrite the newer state.
    stuck.run("clear my cart", None, lambda *_: None)
    assert p.genie.view(p.user_id).question.kind == "place"


def test_the_confirmation_id_never_leaves_the_server(person) -> None:
    p = person()
    turn = p.say("masala dosa")
    assert "confirmation_id" not in str(turn.events)
    assert "confirmation_id" not in p.genie.view(p.user_id).model_dump_json()


def test_one_users_chat_is_not_anothers(person, api) -> None:
    first, second = person(), person()
    first.say("masala dosa")
    assert second.genie.view(second.user_id).history == []
    second.say("yes")
    assert first.orders == [] and second.orders == []
    assert login(api)


def test_a_crash_says_nothing_about_the_inside(person, monkeypatch) -> None:
    p = person()
    monkeypatch.setattr("app.genie.gateway.view_cart", lambda *_: 1 / 0)
    events = []
    turn = p.genie.start(p.user_id)
    turn.run("masala dosa", None, lambda *event: events.append(event))
    assert events[-1][0] == "status" and events[-1][1]["state"] == "error"
    assert "division" not in str(events) and "Error" not in str(events)
    monkeypatch.undo()
    assert p.say("masala dosa").asks == "place"  # and the chat is not stuck
