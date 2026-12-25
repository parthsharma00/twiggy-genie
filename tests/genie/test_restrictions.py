"""Ways of saying "I must not eat this". Missing one, or reading it as a wish, is the worst mistake
Genie can make, so this list is long. Most of it comes from a review that broke the first version.
"""

import itertools

import pytest

from app.catalog import Allergen, load_catalog
from app.genie.reader import Reader
from app.policy import ALLERGEN_WORDS, Diet

A = Allergen
catalog = load_catalog()
reader = Reader(catalog)
NUTS = {A.PEANUT, A.TREE_NUT}

PHRASES = {
    "no peanuts, I'm allergic": {A.PEANUT},
    "no peanuts because I'm allergic": {A.PEANUT},
    "no peanuts as I'm allergic to them": {A.PEANUT},
    "Allergies: peanuts": {A.PEANUT},
    "allergies - peanuts, egg": {A.PEANUT, A.EGG},
    "allergy: soy/dairy": {A.SOY, A.DAIRY},
    "no peanuts 🙏": {A.PEANUT},
    "I'm allergic to peanuts, 2 masala dosas please": {A.PEANUT},
    "I'm allergic to peanuts and I'd like a masala dosa": {A.PEANUT},
    "I'm allergic to peanuts so get me a masala dosa": {A.PEANUT},
    "I have a peanut and egg allergy": {A.PEANUT, A.EGG},
    "I have peanut, egg and soy allergies": {A.PEANUT, A.EGG, A.SOY},
    "peanut and dairy free food": {A.PEANUT, A.DAIRY},
    "gluten-free, dairy-free please": {A.GLUTEN, A.DAIRY},
    "I'm not eating egg today": {A.EGG},
    "noodles, not egg": {A.EGG},
    "peanuts make me sick": {A.PEANUT},
    "peanuts give me hives": {A.PEANUT},
    "peanuts could kill me": {A.PEANUT},
    "I react badly to peanuts": {A.PEANUT},
    "no dairy, no nuts": {A.DAIRY} | NUTS,
    "no peanuts, no egg": {A.PEANUT, A.EGG},
    "no nuts at all": NUTS,
    "lemon rice, no peanuts at all": {A.PEANUT},
    "no dairy products": {A.DAIRY},
    "no soy sauce": {A.SOY},
    "no peanut oil please": {A.PEANUT},
    "I'm allergic to all nuts": NUTS,
    "I'm allergic to all kinds of nuts": NUTS,
    "allergic to dairy products": {A.DAIRY},
    "allergic to both dairy and gluten": {A.DAIRY, A.GLUTEN},
    "severely allergic to peanuts": {A.PEANUT},
    "my son can't have dairy or egg": {A.DAIRY, A.EGG},
    "she doesn't eat eggs": {A.EGG},
    "we do not eat egg or shellfish": {A.EGG, A.SHELLFISH},
    "I never eat prawns": {A.SHELLFISH},
    "I avoid gluten": {A.GLUTEN},
    "I hate eggs": {A.EGG},
    "stay away from nuts": NUTS,
    "please leave out the peanuts": {A.PEANUT},
    "without any milk or eggs": {A.DAIRY, A.EGG},
    "nothing containing soy or wheat": {A.SOY, A.GLUTEN},
    "I am gluten intolerant": {A.GLUTEN},
    "I have a gluten intolerance": {A.GLUTEN},
    "intolerant to lactose": {A.DAIRY},
    "egg allergic": {A.EGG},
    "I'm allergic. Peanuts especially": {A.PEANUT},
    "allergic to penuts": {A.PEANUT},  # misspelt
    "no peanuts lemon rice": {A.PEANUT},
    "anything but no egg please": {A.EGG},
    "a dosa under 200 without nuts in 30 minutes": NUTS,
    "NO PEANUTS!!!": {A.PEANUT},
    "I can’t eat nuts": NUTS,
    "no egg/no dairy": {A.EGG, A.DAIRY},
    "allergic to seafood": {A.SHELLFISH},
    "no seafood": {A.SHELLFISH},
}


@pytest.mark.parametrize("text", PHRASES)
def test_it_is_avoided_and_not_ordered(text: str) -> None:
    message = reader.read(text)
    assert message.allergens == PHRASES[text]
    for wish in message.wishes:
        for word in wish.dish:
            assert not ALLERGEN_WORDS.get(word, set()) & PHRASES[text], wish


CUES = [
    "no {}",
    "no {} at all",
    "no {}, I'm allergic",
    "without {}",
    "I'm allergic to {}",
    "i am allergic to {}!",
    "allergic to {}, get me a masala dosa",
    "masala dosa, allergic to {}",
    "I can't eat {}",
    "I cannot have {} please",
    "I don't eat {}",
    "I don't want {}",
    "I don't like {}",
    "avoid {}",
    "nothing with {}",
    "{} free",
    "I have a {} allergy",
    "my allergy is {}",
    "{} makes me ill",
    "masala dosa without {} under 300 for 2",
]


@pytest.mark.parametrize("cue", CUES)
def test_every_way_with_every_allergen_word(cue: str) -> None:
    for word, allergens in ALLERGEN_WORDS.items():
        message = reader.read(cue.format(word))
        assert message.allergens >= allergens, (cue, word)
        for wish in message.wishes:
            assert not {w for w in wish.dish if w in ALLERGEN_WORDS}, (cue, word)


def test_every_pair_of_allergens() -> None:
    for first, second in itertools.permutations(ALLERGEN_WORDS, 2):
        both = ALLERGEN_WORDS[first] | ALLERGEN_WORDS[second]
        for cue in (
            f"allergic to {first} and {second}",
            f"no {first}, {second}",
            f"no {first} or {second}",
            f"{first} and {second} allergy",
        ):
            assert reader.read(cue).allergens >= both, cue


@pytest.mark.parametrize(
    ("text", "dish"),
    [
        ("I'm allergic to peanuts, 2 masala dosas please", ["masala", "dosa"]),
        ("no peanuts lemon rice", ["lemon", "rice"]),
        ("lemon rice, no peanuts at all", ["lemon", "rice"]),
        ("no peanuts and a paneer tikka salad", ["paneer", "tikka", "salad"]),
        ("allergic to soy, egg fried rice please", ["egg", "fried", "rice"]),
        ("egg biryani without nuts", ["egg", "biryani"]),
        ("butter chicken, no egg", ["butter", "chicken"]),
    ],
)
def test_the_dish_they_do_want_is_kept(text: str, dish: list[str]) -> None:
    assert [wish.dish for wish in reader.read(text).wishes] == [dish]


@pytest.mark.parametrize(
    "text",
    [
        "I'm not allergic to anything",
        "no allergies",
        "not allergic to egg",
        "egg fried rice",
        "why not paneer tikka",
        "not sure, maybe paneer tikka",
        "I don't mind paneer",
        "don't forget the paneer tikka",
        "no problem, paneer tikka",
        "not more than 300, paneer tikka",
        "paneer tikka, no rush",
        "does it contain peanuts?",
        "is it dairy free?",
        "remove the paneer tikka",
    ],
)
def test_these_do_not_add_a_limit(text: str) -> None:
    message = reader.read(text)
    assert message.allergens == frozenset() and message.unchecked == []


@pytest.mark.parametrize(
    ("text", "unchecked"),
    [
        ("masala dosa, no kiwi", ["kiwi"]),
        ("no onion garlic", ["onion", "garlic"]),
        ("no onion or garlic", ["onion", "garlic"]),
        ("no fish", ["fish"]),
        ("allergic to seafood", ["fish"]),
        ("I'm allergic to mustard and sesame", ["mustard", "sesame"]),
        ("I have a kiwi allergy", ["kiwi"]),
        ("allergic to fish and egg", ["fish"]),
    ],
)
def test_what_cannot_be_checked_is_never_dropped(text: str, unchecked: list) -> None:
    message = reader.read(text)
    assert message.unchecked == unchecked
    assert message.wishes[0].dish in ([], ["masala", "dosa"])


@pytest.mark.parametrize("text", ["I'm allergic", "masala dosa, I have an allergy"])
def test_an_allergy_without_a_name(text: str) -> None:
    assert reader.read(text).unclear_allergy
    assert not reader.read("no allergies").unclear_allergy


@pytest.mark.parametrize(
    ("text", "cuisine"),
    [
        ("no chinese", "Chinese"),
        ("no sweets", "Desserts"),
        ("I don't want seafood", "Seafood"),
    ],
)
def test_a_cuisine_can_be_ruled_out(text: str, cuisine: str) -> None:
    message = reader.read(text)
    assert cuisine in message.avoid and message.wishes[0].cuisine is None


@pytest.mark.parametrize(
    "text",
    [
        "I don't like spicy food",
        "I can't eat spicy food",
        "nothing too spicy",
        "not spicy please",
        "no spicy food",
        "without spice",
        "non-spicy noodles",
    ],
)
def test_a_dislike_of_spice(text: str) -> None:
    [wish] = reader.read(text).wishes
    assert (wish.min_spice, wish.max_spice) == (0, 3)


@pytest.mark.parametrize(
    "text",
    [
        "I don't eat non veg food",
        "no meat",
        "no non-veg",
        "I don't eat meat",
        "without any meat",
    ],
)
def test_no_meat(text: str) -> None:
    message = reader.read(text)
    assert message.diet == Diet.VEG and message.unchecked == []


@pytest.mark.parametrize(
    ("text", "target"),
    [
        ("does it contain peanuts?", []),
        ("does the masala dosa contain peanuts?", ["masala", "dosa"]),
        ("does the raita have cashews", []),
        ("is the fish fry safe for me?", ["fish", "fry"]),
        ("is it dairy free?", []),
        ("what allergens are in the fish fry?", ["fish", "fry"]),
        ("is there milk in the lemon rice?", ["lemon", "rice"]),
    ],
)
def test_questions_about_allergens(text: str, target: list[str]) -> None:
    message = reader.read(text)
    assert (message.action, message.target) == ("allergens", target)


def test_another_of_a_named_dish() -> None:
    message = reader.read("add another lemon rice")
    assert (message.action, message.target) == ("add_more", ["lemon", "rice"])
