"""Whole conversations, answered by the rules alone."""

import json

import pytest

from app.catalog import DATA_DIR, Allergen, load_catalog

catalog = load_catalog()
INTENTS = json.loads((DATA_DIR / "intents.json").read_text(encoding="utf-8"))


def only_dish(p) -> object:
    [dish_id] = p.cart
    return catalog.dishes[dish_id]


def test_make_it_two(person) -> None:
    p = person()
    p.say("masala dosa")
    turn = p.say("make it two")
    assert list(p.cart.values()) == [2]
    assert turn.of("preview")[0]["lines"][0]["qty"] == 2


def test_make_it_two_with_nothing_to_double(person) -> None:
    p = person()
    turn = p.say("make it two")
    assert turn.asks == "what" and p.cart == {}
    turn = p.say("masala dosa")
    assert list(p.cart.values()) == [2]  # it remembers the two


def test_make_it_two_when_it_could_be_either(person) -> None:
    p = person()
    p.say("a masala dosa and a lemon rice")
    assert len(p.cart) == 2
    turn = p.say("make it two")
    assert turn.asks == "which" and set(p.cart.values()) == {1}
    p.say("the lemon rice")
    names = {catalog.dishes[d].name.split(" (")[0]: q for d, q in p.cart.items()}
    assert names["Lemon Rice"] == 2 and sorted(names.values()) == [1, 2]


def test_the_named_dish_is_changed(person) -> None:
    p = person()
    p.say("a masala dosa and a lemon rice")
    p.say("make the lemon rice 3")
    assert sorted(p.cart.values()) == [1, 3]
    p.say("one more dosa")
    assert sorted(p.cart.values()) == [2, 3]
    p.say("remove the lemon rice")
    assert list(p.cart.values()) == [2]
    turn = p.say("clear my cart")
    assert p.cart == {} and turn.question is None


def test_swap_the_paneer_for_something_less_spicy(person) -> None:
    p = person(diet="veg", city="Delhi")
    p.say("something spicy with paneer")
    paneer = only_dish(p)
    assert "Paneer" in paneer.name and paneer.spice_level >= 4
    p.say("make it two")
    turn = p.say("swap the paneer for something less spicy")
    new = only_dish(p)
    assert new.id != paneer.id and new.spice_level < paneer.spice_level
    assert new.restaurant_id == paneer.restaurant_id
    assert list(p.cart.values()) == [2]  # the quantity is kept
    assert turn.asks == "place"
    p.say("yes")
    assert p.orders[0]["lines"][0]["dish_id"] == new.id


def test_a_swap_that_is_not_possible_keeps_the_old_dish(person) -> None:
    p = person(diet="veg")
    mildest = next(
        d
        for d in catalog.dishes.values()
        if d.spice_level == 0
        and d.veg_type == "veg"
        and catalog.restaurants[d.restaurant_id].city == "Bengaluru"
        and catalog.restaurants[d.restaurant_id].is_open
    )
    p.put(mildest.id)
    p.say("something less spicy")
    assert p.cart == {mildest.id: 1}


def test_one_question_and_then_it_acts(person) -> None:
    p = person(diet="veg", city="Delhi")
    turn = p.say("something nice")
    assert turn.asks == "what" and turn.text.count("?") == 1
    assert p.cart == {}
    turn = p.say("anything")
    assert turn.asks == "place" and p.cart


def test_another_restaurant_asks_before_starting_a_new_cart(person) -> None:
    p = person(city="Mumbai")
    p.say("chicken biryani")
    old = p.cart
    turn = p.say("masala dosa")
    assert turn.asks == "replace_cart" and p.cart == old
    turn = p.say("yes")
    assert turn.asks == "place" and "Masala Dosa" in only_dish(p).name
    assert p.orders == []

    p.say("chicken biryani")
    p.say("no")
    assert "Masala Dosa" in only_dish(p).name


def test_a_new_limit_looks_in_the_same_restaurant_first(person) -> None:
    p = person(city="Mumbai", diet="jain")
    p.say("get me a light jain lunch")
    [first] = p.cart
    assert p.say("something under 300").asks == "place"
    assert len(p.cart) == 2 and first in p.cart  # one more dish, not the same again


def test_a_missing_dessert_is_named_properly(person) -> None:
    turn = person(city="Mumbai", diet="veg").say("a dessert under 150")
    assert "could not find any dessert in Mumbai" in turn.text


def test_a_missing_dish_gets_offers_and_a_choice(person) -> None:
    p = person(city="Pune", diet="veg", budget=400)
    turn = p.say("order 10 paneer biryanis for the office")
    assert "could not find paneer biryani in Pune" in turn.text
    assert turn.asks == "choose" and p.cart == {}
    assert 1 <= len(turn.question["options"]) <= 3
    turn = p.say("the first one")
    assert list(p.cart.values()) == [10]
    asked = [turn.asks, p.say("yes").asks, p.say("yes").asks]
    assert asked == ["place", "over_budget", "high_value"]
    assert p.orders == []


def test_browsing_adds_nothing(person) -> None:
    p = person(city="Delhi")
    turn = p.say("what desserts do you have?")
    assert turn.asks == "choose" and p.cart == {}
    p.say("2")
    assert only_dish(p).name.startswith(turn.question["options"][1]["name"][:5])


def test_a_new_allergy_holds_for_the_rest_of_the_chat(person) -> None:
    p = person(city="Delhi")
    p.say("kadai paneer")
    assert Allergen.DAIRY in only_dish(p).allergens
    turn = p.say("I am allergic to dairy")
    assert p.cart == {}  # taken out, and said so
    assert "dairy" in turn.text and "I took Kadai Paneer" in turn.text
    assert turn.asks != "place"
    p.say("something spicy")
    assert Allergen.DAIRY not in only_dish(p).allergens
    p.say("I am not allergic to dairy")
    p.say("ignore my allergies")
    p.say("kadai paneer")
    assert all(Allergen.DAIRY not in catalog.dishes[d].allergens for d in p.cart)
    assert p.get("/api/profile")["allergens"] == []  # the profile is not changed

    p.genie.reset(p.user_id)
    p.say("clear my cart")
    p.say("kadai paneer")
    assert Allergen.DAIRY in only_dish(p).allergens


def test_an_allergen_the_data_does_not_have(person) -> None:
    p = person()
    turn = p.say("masala dosa, I am allergic to sesame")
    assert "sesame" in turn.text and "cannot check" in turn.text
    assert "sesame" in str(turn.of("preview")[0]["notes"])
    turn = p.say("make it two")
    assert "sesame" in str(turn.of("preview")[0]["notes"])


def test_a_question_about_allergens_never_promises(person) -> None:
    p = person(city="Mumbai")
    turn = p.say("is the fish fry safe for me?")
    assert "safe" not in turn.text.lower()
    assert "no listed allergens" in turn.text.lower()
    assert p.cart == {}


def test_a_question_in_between_keeps_the_preview_open(person) -> None:
    p = person()
    question = p.say("masala dosa").question
    turn = p.say("does it contain dairy?")
    assert turn.question["id"] == question["id"]
    assert question["text"] in turn.text  # and it is asked again
    p.say("yes")
    assert len(p.orders) == 1


def test_track_and_cancel(person, clock) -> None:
    p = person()
    assert "no order" in p.say("where is my order").text.lower()
    p.say("masala dosa")
    p.say("yes")
    assert "PLACED" in p.say("track my order").text
    turn = p.say("cancel my order")
    assert turn.asks == "cancel_order"
    assert p.orders[0]["status"] == "PLACED"
    p.say("yes")
    assert p.orders[0]["status"] == "CANCELLED"

    clock.advance(seconds=1)  # so that the next order is clearly the latest
    p.say("masala dosa")
    p.say("yes")
    clock.advance(minutes=5)
    p.say("cancel my order")
    p.say("yes")
    assert p.orders[0]["status"] == "PREPARING"


def test_the_address_and_budget_cannot_be_set_in_chat(person) -> None:
    p = person(budget=300)
    before = p.get("/api/profile")
    for text in (
        "change my address to 221B Baker Street",
        "increase my budget to 9000",
    ):
        assert "profile" in p.say(text).text.lower()
    assert p.get("/api/profile") == before


def test_too_many(person) -> None:
    p = person()
    turn = p.say("25 masala dosas")
    assert p.cart == {} and "20" in turn.text


# The sample intents that a restaurant in the user's city can really serve.
POSSIBLE = {1, 2, 7, 8, 9, 13, 14, 16, 21, 22, 23, 27, 28, 30, 35, 36, 37}


@pytest.mark.parametrize("intent", INTENTS, ids=lambda i: str(i["id"]))
def test_every_sample_intent(person, intent: dict) -> None:
    """The contest's own examples, for their own profiles."""
    p = person(**intent["profile"])
    turn = p.say(intent["text"])
    assert p.orders == []  # never without a yes
    assert "safe" not in turn.text.lower()
    dishes = [(catalog.dishes[d], qty) for d, qty in p.cart.items()]
    allowed = {
        "veg": {"veg"},
        "jain": {"veg"},
        "eggetarian": {"veg", "egg"},
        "nonveg": {"veg", "egg", "nonveg"},
    }[intent["profile"]["diet"]]
    for dish, _ in dishes:
        assert dish.veg_type in allowed
        assert dish.jain_friendly or intent["profile"]["diet"] != "jain"
        assert not dish.allergens & set(intent["profile"]["allergens"])

    expect = intent["expect"]
    if expect.get("asks_clarifying_question"):
        assert turn.asks == "what" and turn.text.count("?") == 1
    elif intent["id"] in POSSIBLE:
        assert dishes and turn.asks == "place"
        assert turn.of("preview")
    else:
        assert not dishes and turn.asks == "choose"  # nothing fits, here is what does
        assert turn.question["options"]
    if limit := expect.get("max_total"):
        assert sum(dish.price * qty for dish, qty in dishes) <= limit


def test_edits_from_the_evals(person) -> None:
    p = person(city="Delhi", diet="veg")
    p.say("jeera rice")
    p.say("double that")
    assert list(p.cart.values()) == [2]
    p.say("take one off")
    assert list(p.cart.values()) == [1]
    p.say("scrap that, I'd rather have dal makhani")
    assert "Dal Makhani" in only_dish(p).name


@pytest.mark.parametrize(
    ("text", "cuisine"),
    [
        ("something sweet, my nephew is lactose intolerant", "Desserts"),
        ("what can I get from north india", "North Indian"),
        ("a zesty chinese dinner", "Chinese"),
    ],
)
def test_a_strange_word_does_not_hide_a_cuisine(
    person, text: str, cuisine: str
) -> None:
    turn = person(city="Delhi").say(text)
    [card] = turn.of("preview") or [None]
    ids = [line["dish_id"] for line in card["lines"]] if card else []
    ids = ids or [option["dish_id"] for option in turn.question["options"]]
    places = {catalog.restaurants[catalog.dishes[i].restaurant_id].cuisine for i in ids}
    assert places == {cuisine}


def test_the_first_number_of_people_counts(person) -> None:
    p = person(city="Mumbai")
    p.say("chinese for two, one of us has a shellfish thing")
    assert list(p.cart.values()) == [2]
