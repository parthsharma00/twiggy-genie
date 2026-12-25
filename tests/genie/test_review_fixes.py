"""Problems a review found in the gateway, each as the conversation that showed it."""

import pytest

from app.catalog import Allergen, load_catalog
from app.genie.agent import presentable

catalog = load_catalog()


def names(p) -> list[str]:
    return [catalog.dishes[dish_id].name for dish_id in p.cart]


@pytest.mark.parametrize("more", ["", ", track my order"])
def test_a_removed_dish_is_not_offered_for_a_yes(person, more: str) -> None:
    p = person(city="Delhi")
    p.say("kadai paneer")
    turn = p.say("I am allergic to dairy" + more)
    assert p.cart == {} and turn.asks != "place"
    assert "Your order is" not in turn.text
    assert p.genie.view(p.user_id).preview is None


def test_the_rest_of_the_cart_gets_a_new_preview(person) -> None:
    p = person()
    p.say("a masala dosa and a lemon rice")
    lemon = next(d for d in p.cart if "Lemon" in catalog.dishes[d].name)
    p.say("no peanuts at all")
    if Allergen.PEANUT in catalog.dishes[lemon].allergens:
        assert lemon not in p.cart
    turn = p.say("checkout")
    assert turn.of("preview")[0]["total"] == p.get("/api/cart")["total"]


def test_a_limit_for_two_dishes_is_for_their_sum(person) -> None:
    p = person()
    text = "a masala dosa and a lemon rice under"
    turn = p.say(f"{text} 400")
    if p.cart:
        assert p.get("/api/cart")["total"] <= 400
    else:
        assert turn.asks == "choose" and "400" in turn.text
    p = person()
    p.say(f"{text} 700")
    assert len(p.cart) == 2 and p.get("/api/cart")["total"] <= 700


def test_less_spicy_is_kept_when_the_restaurant_has_none(person) -> None:
    for city in ("Delhi", "Bengaluru", "Pune"):
        for old in catalog.dishes.values():
            place = catalog.restaurants[old.restaurant_id]
            if place.city != city or not place.is_open or "Paneer" not in old.name:
                continue
            milder = [
                d
                for d in catalog.menus[place.id]
                if "Paneer" in d.name and d.spice_level < old.spice_level
            ]
            if milder:
                continue
            p = person(city=city)
            p.put(old.id)
            p.say("swap the paneer for a less spicy paneer")
            assert p.cart == {old.id: 1}
            return
    pytest.fail("no such dish in the data")


def test_one_strange_word_does_not_hide_a_dish(person) -> None:
    p = person()
    turn = p.say("crispy masala dosa")
    assert "Masala Dosa" in names(p)[0]
    assert "crispy" in turn.text  # and it says which word it could not use
    assert "Nothing in" not in turn.text


def test_a_yes_from_a_page_that_saw_no_question(person) -> None:
    """The page lost its connection, or another tab made the preview."""
    p = person()
    p.say("masala dosa")
    turn = p.say("ok", reply_to="none")
    assert p.orders == []
    assert turn.of("preview")  # now it is shown, and can be answered
    p.say("yes", reply_to=turn.question["id"])
    assert len(p.orders) == 1


def test_a_stale_yes_brings_the_right_card(person) -> None:
    p = person()
    old = p.say("masala dosa").question
    p.say("make it two")
    turn = p.say("yes", reply_to=old["id"])
    [card] = turn.of("preview")
    assert card["lines"][0]["qty"] == 2 and p.orders == []


@pytest.mark.parametrize(
    "claim",
    [
        "Raita has no nuts in it.",
        "It contains no dairy.",
        "That one is vegan.",
        "A dosa is gluten friendly.",
        "It is fully vegetarian.",
        "Jain people can eat it.",
        "There is no egg in a dosa.",
    ],
)
def test_the_model_may_not_talk_about_what_is_in_a_dish(claim: str) -> None:
    assert presentable(claim) is None


@pytest.mark.parametrize("text", ["cancel it", "cancel", "yes"])
def test_cancel_means_cancel(person, text: str) -> None:
    p = person()
    p.say("masala dosa")
    p.say("yes")
    if text != "yes":
        assert p.say(text).asks == "cancel_order"  # right after ordering
    else:
        p.say("cancel my order")
    assert p.orders[0]["status"] == "PLACED"
    p.say(text)
    assert p.orders[0]["status"] == "CANCELLED"


def test_do_not_cancel(person) -> None:
    p = person()
    p.say("masala dosa")
    p.say("yes")
    p.say("cancel my order")
    p.say("don't cancel it")
    assert p.orders[0]["status"] == "PLACED"


def test_an_older_order_can_still_be_cancelled(person, clock) -> None:
    p = person()
    for _ in range(2):
        p.say("masala dosa")
        p.say("yes")
        clock.advance(seconds=10)
    for _ in range(2):
        p.say("cancel my order")
        p.say("yes")
    assert [order["status"] for order in p.orders] == ["CANCELLED"] * 2


def test_an_address_typed_in_chat_stays_out(person, tmp_path) -> None:
    import json

    from genie.test_agent import Script, call

    from app.genie.trace import Trace

    p = person()
    p.genie.trace = Trace(tmp_path / "t.jsonl")
    p.genie.models = Script(call("search_dishes"))
    p.say("change my address to 77 Secret Lane")
    p.say("my address is 77 Secret Lane")
    p.say("masala dosa")
    assert p.genie.models.sent
    assert "Secret Lane" not in json.dumps(p.genie.models.sent)
    assert "Secret Lane" not in (tmp_path / "t.jsonl").read_text(encoding="utf-8")


def test_the_cheapest_really_is_blocked_only_by_the_price(person) -> None:
    turn = person(diet="veg").say("something spicy under 20")
    spicy = [
        d.price
        for d in catalog.dishes.values()
        if d.spice_level >= 4
        and d.veg_type == "veg"
        and catalog.restaurants[d.restaurant_id].city == "Bengaluru"
        and catalog.restaurants[d.restaurant_id].is_open
        and catalog.restaurants[d.restaurant_id].cuisine != "Desserts"
    ]
    assert f"the cheapest costs Rs {min(spicy)}" in turn.text


def test_it_says_when_a_restaurant_opens(person, clock) -> None:
    clock.now = clock.now.replace(hour=4)
    turn = person().say("masala dosa")
    assert "opens at" in turn.text
    assert "opens at" in str(turn.of("preview")[0]["notes"])


def test_the_dish_in_question_disappears(person) -> None:
    p = person()
    p.say("a masala dosa and a lemon rice")
    p.say("make it two")
    for dish_id in p.cart:
        p.put(dish_id, 0)
    turn = p.say("the lemon rice")
    assert turn.end["state"] == "done"


def test_an_unnamed_allergy_is_asked_about_first(person) -> None:
    p = person()
    turn = p.say("lemon rice, I have an allergy")
    assert p.cart == {} and "allergic to" in turn.text and turn.question
    p.say("peanuts")
    for dish_id in p.cart:
        assert Allergen.PEANUT not in catalog.dishes[dish_id].allergens
    assert "no peanut" in p.genie.view(p.user_id).limits


def test_a_message_that_took_too_long_changes_nothing(person, clock) -> None:
    p = person()
    p.say("masala dosa")
    cart = p.cart
    stuck = p.genie.start(p.user_id)
    clock.advance(seconds=61)
    stuck.run("clear my cart", None, lambda *_: None)
    assert p.cart == cart


def test_a_new_warning_is_on_the_card_before_the_yes(person) -> None:
    p = person()
    old = p.say("masala dosa").question
    turn = p.say("I have a kiwi allergy")
    assert "kiwi" in str(turn.of("preview")[0]["notes"])
    p.say("yes", reply_to=old["id"])  # that card did not have the warning
    assert p.orders == []


def test_disliking_spice_is_not_an_order(person) -> None:
    p = person(city="Mumbai")
    turn = p.say("I don't like spicy food")
    assert p.cart == {} and "spicy" in turn.text
    p.say("chicken biryani")
    assert catalog.dishes[next(iter(p.cart))].spice_level <= 3
    p.say("clear my cart")
    p.say("something spicy")  # it is a taste and not an allergy, so this brings it back
    assert catalog.dishes[next(iter(p.cart))].spice_level >= 4


# --- From the second review ---


@pytest.mark.parametrize(
    ("answer", "limits"),
    [
        ("peanuts", {"no peanut"}),
        ("peanuts, no onion", {"no peanut"}),
        ("peanuts, no dairy", {"no peanut", "no dairy"}),
        ("eggs, and I am vegetarian", {"veg", "no egg"}),
        ("I'm allergic to soy", {"no soy"}),
        ("meat", {"veg"}),
    ],
)
def test_the_whole_answer_about_the_allergy_counts(
    person, answer: str, limits: set
) -> None:
    p = person()
    p.say("masala dosa, I have an allergy")
    p.say(answer)
    assert limits <= set(p.genie.view(p.user_id).limits)
    assert all("Dosa" in name for name in names(p))  # and the order goes on


def test_an_allergy_that_stays_unnamed_is_on_every_card(person) -> None:
    p = person()
    p.say("masala dosa, I have an allergy")
    assert p.say("yes").asks == "allergy"  # a yes does not name it
    turn = p.say("no")
    assert "allergy" in str(turn.of("preview")[0]["notes"])


@pytest.mark.parametrize(
    "text", ["cancel it", "cancel", "yes, cancel it", "please cancel"]
)
def test_cancelling_from_the_page(person, text: str) -> None:
    """The page sends "none" when there is no open question."""
    p = person()
    p.say("yes", reply_to=p.say("masala dosa").question["id"])
    turn = p.say(text, reply_to="none")
    assert turn.asks == "cancel_order"
    p.say(text, reply_to=turn.question["id"])
    assert p.orders[0]["status"] == "CANCELLED"


def test_cancel_on_a_preview_places_nothing(person) -> None:
    p = person()
    p.say("masala dosa")
    turn = p.say("yes, cancel it")
    assert p.orders == [] and turn.question is None


def test_a_yes_from_the_page_with_no_question(person) -> None:
    p = person()
    p.put("D0001")
    turn = p.say("yes", reply_to="none")
    assert turn.asks == "place" and p.orders == []


def test_disliking_spice_also_holds_for_swaps_and_lists(person) -> None:
    p = person(city="Delhi")
    p.say("I don't like spicy food")
    turn = p.say("show me some noodles")
    for option in turn.question["options"]:
        assert catalog.dishes[option["dish_id"]].spice_level <= 3
    p.say("chilli paneer")
    p.say("swap it for something else")
    for dish_id in p.cart:
        assert catalog.dishes[dish_id].spice_level <= 3


def test_a_pair_is_looked_for_in_other_restaurants_too(person) -> None:
    from app.genie.finder import Finder
    from app.genie.reader import Reader

    p = person()
    text = "a masala dosa and a lemon rice under 520"
    with p.genie.sessions() as session:
        from app.db import User

        finder = Finder(p.genie.shop, session.get_one(User, p.user_id))
    wishes = Reader(catalog).read(text).wishes
    assert finder.find_together(wishes)  # somewhere in the city
    tight = [r for r in catalog.menus if r in {f.restaurant_id for f in finder.all}]
    for restaurant_id in tight:
        here = [f for f in finder.all if f.restaurant_id == restaurant_id]
        if finder.find_together(wishes, here) or not all(
            finder.find(w, here) for w in wishes
        ):
            continue
        p.put(here[0].dish.id)
        assert "No single restaurant" not in p.say(text).text
        return
    pytest.skip("every restaurant that has both is cheap enough")


def test_a_new_warning_also_counts_when_they_ask_something_else(person) -> None:
    p = person()
    old = p.say("masala dosa").question
    p.say("I have a kiwi allergy, track my order")
    p.say("yes", reply_to=old["id"])
    assert p.orders == []
