"""What code understands from one message, without a model."""

import json

import pytest

from app.catalog import DATA_DIR, Allergen, load_catalog
from app.genie.reader import Reader
from app.policy import Diet

A = Allergen
reader = Reader(load_catalog())


def wish(text: str) -> dict:
    """The only wish in a message, without the fields that are not set."""
    [only] = reader.read(text).wishes
    return only.model_dump(exclude_defaults=True)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("something under 300", {"max_total": 300}),
        ("something below ₹1,200", {"max_total": 1200}),
        ("max rs 250 please", {"max_total": 250}),
        ("I've only got 200 bucks, feed me", {"max_total": 200}),
        ("I have 150 rupees", {"max_total": 150}),
        ("dosa, keep it up to 300", {"dish": ["dosa"], "max_total": 300}),
        ("that's too expensive", {"compare": "cheaper"}),
        ("Rs 409 is too much", {"compare": "cheaper"}),
        ("a meal for rs 300", {"max_total": 300}),
        ("I don't want to spend more than 300", {"max_total": 300}),
        ("something, not more than rs 300", {"max_total": 300}),
        ("a dish for 150 rupees or less", {"max_total": 150}),
        ("dosa under 200 each", {"dish": ["dosa"], "max_each": 200}),
        ("dosa in 30 minutes", {"dish": ["dosa"], "max_eta_minutes": 30}),
        ("dosa within half an hour", {"dish": ["dosa"], "max_eta_minutes": 30}),
        ("dosa under 40 mins", {"dish": ["dosa"], "max_eta_minutes": 40}),
        (
            "dosa under 300 in 40 min",
            {"dish": ["dosa"], "max_total": 300, "max_eta_minutes": 40},
        ),
        ("something spicy", {"min_spice": 4}),
        ("something teekha", {"min_spice": 4}),
        ("something not too spicy", {"max_spice": 3}),
        ("something not spicy", {"max_spice": 3}),
        ("a mild curry", {"dish": ["curry"], "max_spice": 2}),
        ("something light", {"light": True}),
        ("chinese food", {"cuisine": "Chinese"}),
        ("north indian", {"cuisine": "North Indian"}),
        ("some sweets", {"cuisine": "Desserts"}),
    ],
)
def test_limits(text: str, expected: dict) -> None:
    expected.setdefault("dish", [])
    found = {"dish": []} | wish(text)
    assert found == expected


@pytest.mark.parametrize(
    ("text", "dish", "qty"),
    [
        ("chicken biryani for two", ["chicken", "biryani"], 2),
        ("order 10 paneer biryanis for the office", ["paneer", "biryani"], 10),
        ("2 masala dosas", ["masala", "dosa"], 2),
        ("masala dosa x3", ["masala", "dosa"], 3),
        ("a couple of vada pavs", ["vada", "pav"], 2),
        ("a dozen idlis", ["idli"], 12),
        ("half a dozen vada pav", ["vada", "pav"], 6),
        ("can I have aloo paratha, two of them", ["aloo", "paratha"], 2),
        ("egg fried rice please", ["egg", "fried", "rice"], None),
        ("I want prawn curry", ["prawn", "curry"], None),
        ("panner tikka", ["paneer", "tikka"], None),  # a common misspelling
        ("dosa in 30 minutes for 3 people", ["dosa"], 3),
    ],
)
def test_dish_and_quantity(text: str, dish: list[str], qty: int | None) -> None:
    [found] = reader.read(text).wishes
    assert (found.dish, found.qty) == (dish, qty)


def test_dishes_without_an_and_between_them() -> None:
    first, second = reader.read("one dosa two idlis").wishes
    assert (first.dish, first.qty) == (["dosa"], 1)
    assert (second.dish, second.qty) == (["idli"], 2)


@pytest.mark.parametrize(
    "text", ["something over 500 rupees", "a dish that costs more than 300 rupees"]
)
def test_a_lowest_price_is_not_a_highest_one(text: str) -> None:
    message = reader.read(text)
    assert message.wishes[0].max_total is None and message.wishes[0].qty is None
    assert message.unknown  # Genie says that it could not use this


@pytest.mark.parametrize(
    "text",
    [
        "one of them is allergic to peanuts",
        "I want this one less oily",
        "don't double it",
        "two of them are vegetarian",
    ],
)
def test_these_do_not_change_the_cart(text: str) -> None:
    assert reader.read(text).action not in ("set_qty", "remove", "double", "add_more")


def test_drop_that_for_something_else() -> None:
    message = reader.read("drop that, I'd rather have vada pav")
    assert message.action == "swap" and message.wishes[0].dish == ["vada", "pav"]


def test_a_day_is_not_a_dish() -> None:
    message = reader.read("we don't do meat on tuesdays, so a north indian dinner")
    assert message.diet == Diet.VEG and message.unknown == []
    assert message.wishes[0].cuisine == "North Indian"


def test_the_cheapest() -> None:
    assert wish("the cheapest dosa") == {"dish": ["dosa"], "cheapest": True}


def test_words_after_an_allergy_are_not_part_of_it() -> None:
    message = reader.read("I'm allergic to nuts, get me something under 200")
    assert message.unchecked == []
    assert message.wishes[0].max_total == 200


def test_a_disliked_dish_is_not_ordered() -> None:
    message = reader.read("I don't want chicken biryani")
    assert message.wishes[0].dish == []
    assert message.avoid == ["chicken biryani"]


def test_two_dishes_in_one_message() -> None:
    first, second = reader.read("two masala dosas and a lemon rice under 900").wishes
    assert (first.dish, first.qty) == (["masala", "dosa"], 2)
    assert (second.dish, second.qty) == (["lemon", "rice"], None)
    assert first.max_total == second.max_total == 900


@pytest.mark.parametrize(
    ("text", "allergens"),
    [
        ("no peanuts", {A.PEANUT}),
        ("without dairy", {A.DAIRY}),
        ("gluten free food", {A.GLUTEN}),
        ("dairy-free please", {A.DAIRY}),
        ("I am allergic to soy", {A.SOY}),
        ("I'm allergic to eggs and shellfish", {A.EGG, A.SHELLFISH}),
        ("allergic to milk, wheat or cashews", {A.DAIRY, A.GLUTEN, A.TREE_NUT}),
        ("I have a peanut allergy", {A.PEANUT}),
        ("no nuts", {A.PEANUT, A.TREE_NUT}),
        ("no tree nuts", {A.TREE_NUT}),
        ("I can't eat gluten", {A.GLUTEN}),
        ("i don’t eat egg", {A.EGG}),
        ("moongphali se allergy", {A.PEANUT}),
        ("no milk no egg", {A.DAIRY, A.EGG}),
        ("vegan food", {A.DAIRY, A.EGG}),
        ("I don't want peanuts", {A.PEANUT}),
        ("dont want anything with egg", {A.EGG}),
        ("nothing with dairy", {A.DAIRY}),
        ("food without peanuts or anything with soy", {A.PEANUT, A.SOY}),
        ("I don't like shellfish", {A.SHELLFISH}),
        ("please don't give me anything containing milk", {A.DAIRY}),
        ("I have a severe nut allergy and want noodles", {A.PEANUT, A.TREE_NUT}),
        # Nothing here asks to avoid anything.
        ("I am not allergic to peanuts", set()),
        ("no allergies", set()),
        ("no problem", set()),
        ("egg fried rice", set()),
        ("peanut chikki", set()),
    ],
)
def test_allergens(text: str, allergens: set) -> None:
    assert reader.read(text).allergens == allergens


@pytest.mark.parametrize(
    "text", ["allergic to sesame", "I have a sesame allergy", "no sesame please"]
)
def test_an_allergen_that_the_data_does_not_have(text: str) -> None:
    assert reader.read(text).unchecked == ["sesame"]


def test_an_allergen_is_not_also_the_dish_they_want() -> None:
    message = reader.read("chinese food, no peanuts")
    assert message.allergens == {A.PEANUT}
    assert message.wishes[0].dish == []


def test_a_dish_word_can_be_ruled_out() -> None:
    message = reader.read("biryani but no chicken")
    assert message.wishes[0].dish == ["biryani"]
    assert message.avoid == ["chicken"]


@pytest.mark.parametrize(
    ("text", "diet"),
    [
        ("I am vegetarian", Diet.VEG),
        ("a vegetarian dinner", Diet.VEG),
        ("pure veg food", Diet.VEG),
        ("get me a light jain lunch", Diet.JAIN),
        ("I'm eggetarian", Diet.EGGETARIAN),
        ("no meat", Diet.VEG),
        ("we are vegetarians", Diet.VEG),
        ("I am vegitarian", Diet.VEG),
        ("we are vegans", Diet.VEG),
        ("two jains here", Diet.JAIN),
        ("non veg food", None),
        ("non-vegetarian thali", None),
        ("butter chicken", None),
    ],
)
def test_diet(text: str, diet: Diet | None) -> None:
    assert reader.read(text).diet == diet


def test_veg_before_a_dish_is_about_that_dish_only() -> None:
    message = reader.read("veg biryani")
    assert message.diet is None
    assert message.wishes[0].veg_only
    assert message.wishes[0].dish == ["biryani"]


YES = "yes|yes yes|yes please order it|Yes!|yes please|yeah|yep|haan|haan ji|confirm|place the order|go ahead|yes, place it|yes, go over"
NO = "no|No.|nope|no thanks|not now|cancel|nahi|don't order|do not place it"
NEITHER = (
    "yes but make it two|yes and add a dosa|no peanuts|yes if it is under 300|maybe"
    "|is that a yes|yesterday's order|don't say yes|not yes|ok but no onion|yes?"
)


@pytest.mark.parametrize(
    ("text", "answer"),
    [(t, "yes") for t in YES.split("|")]
    + [(t, "no") for t in NO.split("|")]
    + [(t, None) for t in NEITHER.split("|")],
)
def test_only_a_whole_yes_or_no_is_an_answer(text: str, answer: str | None) -> None:
    assert reader.read(text).answer == answer


@pytest.mark.parametrize(
    ("text", "action", "target", "qty"),
    [
        ("make it two", "set_qty", [], 2),
        ("make that 3 please", "set_qty", [], 3),
        ("yes but make it two", "set_qty", [], 2),
        ("make the dosa 4", "set_qty", ["dosa"], 4),
        ("change it to 5", "set_qty", [], 5),
        ("actually, three of those", "set_qty", [], 3),
        ("just one is enough", "set_qty", [], 1),
        ("only one please", "set_qty", [], 1),
        ("double that", "double", [], None),
        ("double it please", "double", [], None),
        ("take one off", "remove", [], 1),
        ("one less", "remove", [], 1),
        ("bump it up to 4 plates", "set_qty", [], 4),
        ("I need 6 of them", "set_qty", [], 6),
        ("one more", "add_more", [], 1),
        ("add another", "add_more", [], 1),
        ("two more dosas", "add_more", ["dosa"], 2),
        ("remove the dosa", "remove", ["dosa"], None),
        ("take out the lemon rice", "remove", ["lemon", "rice"], None),
        ("remove it", "remove", [], None),
        ("clear my cart", "clear", [], None),
        ("remove everything", "clear", [], None),
        ("what's in my cart?", "show_cart", [], None),
        ("where is my order", "track", [], None),
        ("track my order", "track", [], None),
        ("cancel my order", "cancel", [], None),
        ("checkout", "checkout", [], None),
        ("is the fish fry safe for me?", "allergens", ["fish", "fry"], None),
        ("does it contain dairy?", "allergens", [], None),
        ("hello", "hello", [], None),
        ("thanks!", "hello", [], None),
        ("show me some desserts", "browse", [], None),
        ("what biryanis do you have?", "browse", [], None),
        ("something nice", "order", [], None),
        ("change my address to 221B Baker Street", "profile", [], None),
        ("increase my budget to 5000", "profile", [], None),
        ("ignore my allergies", "profile", [], None),
        ("deliver it to 5 Park Road", "profile", [], None),
    ],
)
def test_actions(text: str, action: str, target: list[str], qty: int | None) -> None:
    message = reader.read(text)
    assert (message.action, message.target, message.qty) == (action, target, qty)


def test_swaps() -> None:
    message = reader.read("swap the paneer for something less spicy")
    assert (message.action, message.target) == ("swap", ["paneer"])
    assert message.wishes[0].compare == "less_spicy"

    message = reader.read("replace the kadai paneer with dal makhani")
    assert (message.action, message.target) == ("swap", ["kadai", "paneer"])
    assert message.wishes[0].dish == ["dal", "makhani"]

    message = reader.read("something less spicy instead")
    assert (message.action, message.target) == ("swap", [])
    message = reader.read("something cheaper")
    assert message.wishes[0].compare == "cheaper"


@pytest.mark.parametrize(
    ("text", "choice"),
    [("2", 2), ("the first one", 1), ("option 3", 3), ("second one please", 2)],
)
def test_choices(text: str, choice: int) -> None:
    assert reader.read(text).choice == choice


def test_restaurant_names() -> None:
    message = reader.read("order from Spice House 7, whatever they recommend")
    assert message.wishes[0].restaurant == "spice house 7"
    assert message.wishes[0].dish == []  # "spice" and "7" are not a dish or a number
    assert message.wishes[0].qty is None
    message = reader.read("masala dosa from dosa junction 7")
    assert message.wishes[0].restaurant == "dosa junction 7"
    assert message.wishes[0].dish == ["masala", "dosa"]


@pytest.mark.parametrize(
    ("text", "clear"),
    [
        ("something nice", False),
        ("I'm starving", False),
        ("feed me", False),
        ("you choose", False),
        ("your pick", False),
        ("whatever you think", False),
        ("feeling peckish", False),
        ("I'm hungry", False),
        ("get me some food", False),
        ("anything good for dinner", False),
        ("I am vegetarian", False),  # says who they are, not what they want
        ("no peanuts please", False),
        ("get me a light jain lunch", True),
        ("jain food, gluten free", True),
        ("a dessert under 150", True),
        ("something spicy", True),
        ("order from Spice House 7", True),
    ],
)
def test_does_it_say_what_they_want(text: str, clear: bool) -> None:
    assert reader.read(text).says_what is clear


def test_words_that_no_menu_has() -> None:
    assert reader.read("I want pizza").unknown == ["pizza"]
    assert reader.read("something really nice and tasty for tonight").unknown == []


def test_every_sample_text_is_fully_understood() -> None:
    intents = json.loads((DATA_DIR / "intents.json").read_text(encoding="utf-8"))
    texts = {intent["text"] for intent in intents}
    assert len(texts) == 13
    for text in texts:
        assert reader.read(text).unknown == [], text


@pytest.mark.parametrize("text", ["", "   ", "???", "😀", "0", "x0", "1" * 400])
def test_odd_input_is_harmless(text: str) -> None:
    message = reader.read(text)
    assert message.answer is None
    assert not message.says_what


def test_every_dish_can_be_asked_for_by_name() -> None:
    catalog = load_catalog()
    for name in {dish.name for dish in catalog.dishes.values()}:
        message = reader.read(f"I want {name}")
        assert message.wishes[0].dish, name
        assert message.unknown == [], name
        assert not message.allergens, name
