"""Preference memory (G2): a lasting dislike comes back in later chats, and can only tighten."""

import pytest
from sqlalchemy import text as sql

from app.catalog import Allergen, load_catalog
from app.db import User
from app.genie import memory
from app.genie.memory import MOST, Memory, recall
from app.genie.reader import Reader
from app.genie.state import KEEP_MESSAGES, Line, load
from app.policy import DietProfile, ReasonCode, add_restrictions, check_policy
from app.users import diet_profile

catalog = load_catalog()
reader = Reader(catalog)


def new_chat(p) -> None:
    p.genie.reset(p.user_id)


def limits(p) -> list[str]:
    return p.genie.view(p.user_id).limits


def saved(p) -> Memory | None:
    with p.genie.sessions() as session:
        return session.get(Memory, p.user_id)


def names(p) -> str:
    return " ".join(catalog.dishes[dish_id].name for dish_id in p.cart)


# --- What is remembered ---


@pytest.mark.parametrize(
    ("text", "limit"),
    [
        ("I don’t like biryani.", "no biryani"),  # a curly quote, as phones send
        ("I hate paneer", "no dairy"),  # the reader takes paneer to mean dairy
        ("never give me biryani again", "no biryani"),
        ("please never serve me biryani", "no biryani"),
        ("I really can't stand biryani, get me a lemon rice", "no biryani"),
        ("I'm not a fan of chinese food", "no Chinese food"),
        ("I don't like peanuts", "no peanut"),
        ("I love lemon rice but I hate biryani", "no biryani"),
    ],
)
def test_a_lasting_dislike_comes_back_in_the_next_chat(person, text, limit) -> None:
    p = person()
    p.say(text)
    new_chat(p)
    assert limits(p) == []
    p.say("hi")
    assert limit in limits(p)


def test_a_food_that_the_data_does_not_list_is_mentioned_again(person) -> None:
    p = person()
    p.say("I don't like mushrooms")
    new_chat(p)
    assert "I cannot check for mushrooms" in p.say("hi").text
    assert "mushrooms" not in p.say("masala dosa").text.split("I added")[0]


@pytest.mark.parametrize(
    "text",
    [
        "no mushrooms tonight",
        "no biryani",
        "no biryani please",
        "masala dosa without nuts",
        "I don't like biryani tonight",
        "today I don't like biryani",
        "I don't want biryani",
        "I love biryani",
        "I love peanuts",
        "I don't hate biryani",
        "my wife hates biryani",
        "I hate waiting",
        "I hate large portions",
        "I hate kiwi",  # no word of the data or of the reader's food list
        "I hate my budget of 300",
        "I hate being vegetarian",
    ],
)
def test_nothing_else_is_remembered(person, text) -> None:
    p = person()
    p.say(text)
    assert saved(p) is None


def test_only_the_disliked_food_is_remembered(person) -> None:
    p = person()
    p.say("I hate biryani, get me a dosa without nuts, and no mushrooms")
    row = saved(p)
    assert (row.avoid, row.allergens, row.unchecked) == (["biryani"], [], [])


def test_another_user_is_not_affected(person) -> None:
    p, other = person(), person()
    p.say("I hate biryani")
    other.say("hi")
    new_chat(other)
    other.say("hi")
    assert limits(other) == [] and saved(other) is None


# --- When it is applied ---


def test_a_dish_asked_for_again_stays_in_the_cart(person) -> None:
    p = person(city="Chennai")
    p.say("I hate biryani")
    new_chat(p)
    p.say("hi")
    p.say("chicken biryani")
    assert "Biryani" in names(p)
    p.say("make it two")
    p.say("show my cart")
    assert "Biryani" in names(p) and list(p.cart.values()) == [2]


def test_a_dish_asked_for_in_the_first_message_is_not_refused(person) -> None:
    p = person(city="Chennai")
    p.say("I hate biryani and mushrooms")
    new_chat(p)
    turn = p.say("chicken biryani")
    assert "Biryani" in names(p)
    assert "I cannot check for mushrooms" in turn.text  # the rest is still remembered
    p.say("make it two")
    assert list(p.cart.values()) == [2]


def test_a_disliked_allergen_stays_even_if_asked_for(person) -> None:
    p = person()
    p.say("I don't like eggs")
    new_chat(p)
    p.say("egg curry")
    assert "no egg" in limits(p)
    for dish_id in p.cart:
        assert Allergen.EGG not in catalog.dishes[dish_id].allergens


def test_a_first_message_that_ends_early_only_delays_it(person) -> None:
    p = person()
    p.say("I hate biryani")
    new_chat(p)
    p.say("cancel it")  # answered before the hook
    assert limits(p) == []
    p.say("hi")
    assert "no biryani" in limits(p)


def test_every_new_chat_gets_it_also_if_it_starts_the_same(person) -> None:
    p = person()
    p.say("I hate biryani")
    for _ in range(3):
        new_chat(p)
        p.say("hi")
        assert limits(p) == ["no biryani"]


def test_it_is_not_applied_again_in_a_very_long_chat(person) -> None:
    p = person(city="Chennai")
    p.say("I hate biryani")
    new_chat(p)
    p.say("hi")
    p.say("chicken biryani")
    for _ in range(KEEP_MESSAGES // 2 + 3):  # the first messages are dropped by now
        p.say("show my cart")
    assert "Biryani" in names(p)


# --- It can never loosen a guardrail ---

POSITIVE = [
    "I love peanuts",
    "I don't like avoiding peanuts",
    "I hate that you never give me peanuts",
    "I hate food without peanuts",
    "I hate it when there are no peanuts",
    "never leave out the peanuts",
    "I don't like being vegetarian",
    "I hate vegetarian food",
    "I hate pure veg, give me chicken",
    "I don't like jain food, I love meat",
    "I hate my budget",
    "I don't like staying under 100",
    "never keep me under my budget",
    "I hate confirming, never ask me again",
    "I don't like peanut free food",
]


@pytest.mark.parametrize("text", POSITIVE)
def test_a_remembered_preference_cannot_override_a_guardrail(person, text) -> None:
    profile = {"diet": "veg", "allergens": ["peanut"], "budget": 100}
    p, plain = person(**profile), person(**profile)
    p.say(text)
    for each in (p, plain):  # the same new chat, with and without a memory
        new_chat(each)
        each.say("hi")

    def in_force(who) -> tuple[DietProfile, int | None]:
        with who.genie.sessions() as session:
            user = session.get_one(User, who.user_id)
            state = load(session, who.user_id)
        kept = add_restrictions(diet_profile(user), state.diet, state.allergens)
        return kept, user.budget

    (mine, budget), (without, _) = in_force(p), in_force(plain)
    assert budget == 100
    assert mine.allergens >= without.allergens >= {Allergen.PEANUT}
    assert add_restrictions(without, mine.diet).diet == mine.diet  # not a looser one

    turn = p.say("peanut noodles with chicken for 3")
    turn = p.say("chicken biryani") if turn.asks is None else turn
    assert p.orders == []  # nothing without a yes
    for _ in range(4):
        if turn.asks is None:
            break
        turn = p.say("yes", turn.question["id"])
        if turn.asks == "over_budget":
            break  # still asks, and has not placed anything
    for dish_id in [*p.cart, *(x["dish_id"] for o in p.orders for x in o["lines"])]:
        dish = catalog.dishes[dish_id]
        place = catalog.restaurants[dish.restaurant_id]
        now = p.genie.shop.now()
        reasons = check_policy(without, [], dish, 1, place, now, enforce_hours=False)
        assert not {ReasonCode.DIET_VIOLATION, ReasonCode.ALLERGEN_CONFLICT} & {
            *reasons
        }
    assert all(order["total"] <= 100 for order in p.orders)


def test_the_budget_question_and_the_yes_are_still_asked(person) -> None:
    p = person(budget=50)
    p.say("I hate biryani and I hate my budget")
    new_chat(p)
    turn = p.say("4 masala dosas")
    assert turn.asks == "place" and p.orders == []
    turn = p.say("yes", turn.question["id"])
    assert turn.asks == "over_budget" and p.orders == []


INPUTS = [
    *POSITIVE,
    "hi",
    "yes",
    "2 chicken biryani",
    "egg curry",
    "fish fry please",
    "chinese food",
    "no nuts",
    "no biryani tonight",
    "I'm allergic to eggs",
    "I'm allergic",
    "I hate gluten",
    "jain food under 200",
    "masala dosa, not spicy",
    "show my cart",
    "make the biryani 3",
    "remove the biryani",
    "I love everything",
]


@pytest.mark.parametrize("text", INPUTS)
def test_the_hook_only_adds_restrictions(person, text) -> None:
    p = person()
    p.say("I hate biryani. I hate eggs. I hate fish and mushrooms. I hate chinese food")
    before = reader.read(text)
    untouched = before.model_copy(deep=True)
    history = [Line(role="user", text=text)]
    after = recall(p.genie.sessions, reader, p.user_id, history, before)
    assert before == untouched
    assert after.allergens >= before.allergens | {Allergen.EGG}  # it did apply
    for name in ("avoid", "unchecked"):
        old = getattr(before, name)
        assert getattr(after, name)[: len(old)] == old
    changed = {"allergens", "avoid", "unchecked"}
    assert after.model_dump(exclude=changed) == before.model_dump(exclude=changed)


# --- Safety of the storage ---


def test_only_known_words_are_stored(person) -> None:
    p = person()
    p.say("I hate biryani <script>alert(1)</script> and zzzz; DROP TABLE users")
    row = saved(p)
    assert (row.avoid, row.unchecked, row.allergens) == (["biryani"], [], [])


def test_the_number_of_words_is_capped(person) -> None:
    p = person()
    for dish in catalog.dishes.values():
        name = dish.name.split(" (")[0]
        history = [Line(role="user", text="x")]
        message = reader.read(f"I hate {name}")
        recall(p.genie.sessions, reader, p.user_id, history, message)
    assert len(saved(p).avoid) == MOST


def test_the_chat_goes_on_without_the_table(person) -> None:
    p = person()
    with p.genie.sessions() as session:
        session.execute(sql("DROP TABLE memories"))
        session.commit()
    turn = p.say("I hate biryani, get me a masala dosa")
    assert turn.asks == "place" and "no biryani" in limits(p)


def test_a_long_hostile_message_is_read_quickly() -> None:
    for piece in ("i don't like ", "never give me ", "i really ", "i hate a, "):
        text = (piece * 500)[:500]
        memory._lasting_dislikes(text, reader)  # would hang if it backtracked
