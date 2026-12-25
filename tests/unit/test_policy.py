from datetime import datetime, timedelta, timezone

import pytest

from app.catalog import Allergen, Dish, Restaurant, VegType, load_catalog
from app.policy import (
    CartLine,
    Diet,
    DietProfile,
    ReasonCode,
    add_restrictions,
    check_policy,
    needs_extra_confirmation,
    parse_allergens,
)

IST = timezone(timedelta(hours=5, minutes=30))
NOON = datetime(2026, 12, 25, 12, 0, tzinfo=IST)
CATALOG = load_catalog()
OPEN = CATALOG.restaurants["R001"]  # 10:00-23:00
CLOSED = CATALOG.restaurants["R013"]


def make_dish(**changes) -> Dish:
    """A plain veg dish at R001. model_copy does not validate, so tests can also break it."""
    plain = {
        "veg_type": VegType.VEG,
        "jain_friendly": True,
        "allergens": frozenset(),
        "restaurant_id": "R001",
    }
    return CATALOG.dishes["D0001"].model_copy(update=plain | changes)


def make_profile(diet="nonveg", allergens=()) -> DietProfile:
    return DietProfile(diet=diet, allergens=frozenset(allergens))


def check(
    profile=None,
    cart=(),
    dish=None,
    qty=1,
    restaurant: Restaurant = OPEN,
    now=NOON,
    **kw,
) -> list[ReasonCode]:
    profile = profile or make_profile()
    dish = dish or make_dish()
    kw.setdefault("enforce_hours", False)
    return check_policy(profile, cart, dish, qty, restaurant, now, **kw)


def test_an_ordinary_dish_is_allowed():
    assert check() == []


# diet -> does it allow: veg + jain friendly, veg, egg, nonveg
DIET_MATRIX = {
    "jain": (True, False, False, False),
    "veg": (True, True, False, False),
    "eggetarian": (True, True, True, False),
    "nonveg": (True, True, True, True),
}
DISH_KINDS = [("veg", True), ("veg", False), ("egg", False), ("nonveg", False)]


@pytest.mark.parametrize("diet", DIET_MATRIX)
@pytest.mark.parametrize("kind", range(4))
def test_diet_matrix(diet: str, kind: int):
    veg_type, jain_friendly = DISH_KINDS[kind]
    dish = make_dish(veg_type=VegType(veg_type), jain_friendly=jain_friendly)
    expected = [] if DIET_MATRIX[diet][kind] else [ReasonCode.DIET_VIOLATION]
    assert check(make_profile(diet), dish=dish) == expected


@pytest.mark.parametrize("veg_type", ["egg", "nonveg"])
def test_jain_needs_veg_even_if_the_dish_says_jain_friendly(veg_type: str):
    dish = make_dish(veg_type=VegType(veg_type), jain_friendly=True)
    assert check(make_profile("jain"), dish=dish) == [ReasonCode.DIET_VIOLATION]


def test_diet_rule_on_every_real_dish():
    allowed = {diet: 0 for diet in DIET_MATRIX}
    for dish in CATALOG.dishes.values():
        for diet in DIET_MATRIX:
            if dish.veg_type == "nonveg":
                ok = diet == "nonveg"
            elif dish.veg_type == "egg":
                ok = diet in ("nonveg", "eggetarian")
            else:
                ok = diet != "jain" or dish.jain_friendly
            home = OPEN.model_copy(update={"id": dish.restaurant_id})
            reasons = check(make_profile(diet), dish=dish, restaurant=home)
            assert reasons == ([] if ok else [ReasonCode.DIET_VIOLATION])
            allowed[diet] += ok
    # Counted from the raw JSON: 768 jain-friendly veg, 2032 veg, 193 egg, 775 nonveg.
    assert allowed == {"jain": 768, "veg": 2032, "eggetarian": 2225, "nonveg": 3000}


@pytest.mark.parametrize("allergen", list(Allergen))
def test_each_allergen_blocks_only_matching_dishes(allergen: Allergen):
    others = frozenset(Allergen) - {allergen}
    profile = make_profile(allergens={allergen})
    conflict = [ReasonCode.ALLERGEN_CONFLICT]
    assert check(profile, dish=make_dish(allergens=frozenset({allergen}))) == conflict
    assert check(profile, dish=make_dish(allergens=frozenset(Allergen))) == conflict
    assert check(profile, dish=make_dish(allergens=others)) == []


@pytest.mark.parametrize(
    ("word", "expected"),
    [(a.value, {a.value}) for a in Allergen]
    + [
        ("moongphali", {"peanut"}),
        ("mungfali", {"peanut"}),
        ("Peanuts", {"peanut"}),
        ("dahi", {"dairy"}),
        ("paneer", {"dairy"}),
        ("doodh", {"dairy"}),
        ("  Milk ", {"dairy"}),
        ("anda", {"egg"}),
        ("maida", {"gluten"}),
        ("prawns", {"shellfish"}),
        ("kaju", {"tree_nut"}),
        ("tree nuts", {"tree_nut"}),
        ("Tree-Nut", {"tree_nut"}),
        ("soya", {"soy"}),
        ("nuts", {"peanut", "tree_nut"}),  # unclear, so avoid both
    ],
)
def test_allergen_words(word: str, expected: set[str]):
    assert parse_allergens([word]) == expected


@pytest.mark.parametrize("word", ["fish", "sesame", "", "peanut butter jelly"])
def test_unknown_allergen_words_are_refused_not_ignored(word: str):
    with pytest.raises(ValueError, match="tree_nut"):  # the message lists valid words
        parse_allergens(["dairy", word])


@pytest.mark.parametrize("start", list(Diet))
@pytest.mark.parametrize("asked", [None, *Diet])
def test_a_message_can_add_restrictions_but_never_remove_them(start: Diet, asked):
    before = DietProfile(start, frozenset({Allergen.SOY}))
    after = add_restrictions(before, diet=asked, allergens=[Allergen.PEANUT])
    assert after.allergens == {"soy", "peanut"}
    assert add_restrictions(before).allergens == {"soy"}
    for kind, _ in enumerate(DISH_KINDS):
        both = DIET_MATRIX[start][kind] and (asked is None or DIET_MATRIX[asked][kind])
        assert DIET_MATRIX[after.diet][kind] == both


@pytest.mark.parametrize(
    "bad",
    [
        {"profile": make_profile("vegan")},
        {"profile": make_profile(None)},
        {"profile": make_profile(["veg"])},
        {"cart": None},
        {"cart": [None]},
        {"profile": make_profile(allergens={"sesame"})},
        {"profile": DietProfile("veg", None)},
        {"profile": DietProfile("veg", "dairy")},
        {"dish": make_dish(veg_type=None)},
        {"dish": make_dish(veg_type="mystery")},
        {"dish": make_dish(allergens=None)},
        {"dish": make_dish(allergens=frozenset({"sesame"}))},
        {"dish": make_dish(jain_friendly=None), "profile": make_profile("jain")},
        {"dish": make_dish(restaurant_id="R002")},
        {"restaurant": OPEN.model_copy(update={"is_open": None})},
        {
            "restaurant": OPEN.model_copy(update={"open_hours": "?"}),
            "enforce_hours": True,
        },
        {"now": datetime(2026, 12, 25, 12, 0), "enforce_hours": True},
    ],
)
def test_unknown_or_missing_data_is_refused(bad: dict):
    assert check(**bad) == [ReasonCode.CANNOT_VERIFY]


@pytest.mark.parametrize("missing", ["profile", "dish", "restaurant"])
def test_a_missing_object_is_refused(missing: str):
    values = {"profile": make_profile(), "dish": make_dish(), "restaurant": OPEN}
    values[missing] = None
    reasons = check_policy(cart=[], qty=1, now=NOON, enforce_hours=False, **values)
    assert reasons == [ReasonCode.CANNOT_VERIFY]


def test_a_known_conflict_is_still_reported_next_to_unknown_data():
    dish = make_dish(allergens=frozenset({"dairy", "sesame"}))
    reasons = check(make_profile(allergens={"dairy"}), dish=dish)
    assert set(reasons) == {ReasonCode.CANNOT_VERIFY, ReasonCode.ALLERGEN_CONFLICT}


@pytest.mark.parametrize("enforce_hours", [True, False])
def test_the_closed_flag_always_blocks(enforce_hours: bool):
    dish = make_dish(restaurant_id=CLOSED.id)
    reasons = check(dish=dish, restaurant=CLOSED, enforce_hours=enforce_hours)
    assert reasons == [ReasonCode.RESTAURANT_CLOSED]


def test_hours_block_only_when_enforced():
    night = NOON.replace(hour=3)
    assert check(now=night) == []
    assert check(now=night, enforce_hours=True) == [ReasonCode.RESTAURANT_CLOSED]
    assert check(now=NOON, enforce_hours=True) == []


@pytest.mark.parametrize("qty", [1, 20])
def test_quantity_limits_are_allowed(qty: int):
    assert check(qty=qty) == []


@pytest.mark.parametrize("qty", [0, -1, 21, 1.5, "2", None, True])
def test_bad_quantities_are_refused(qty):
    assert check(qty=qty) == [ReasonCode.INVALID_QUANTITY]


def test_one_restaurant_per_cart():
    same = [CartLine("D0002", "R001", 20)]
    other = [CartLine("D0026", "R002", 1)]
    assert check(cart=same) == []
    assert check(cart=other) == [ReasonCode.CART_RESTAURANT_MISMATCH]
    assert check(cart=same + other) == [ReasonCode.CART_RESTAURANT_MISMATCH]


def test_every_reason_is_reported():
    dish = make_dish(
        veg_type=VegType.NONVEG,
        allergens=frozenset({Allergen.DAIRY}),
        restaurant_id=CLOSED.id,
    )
    reasons = check(
        make_profile("veg", {"dairy"}),
        cart=[CartLine("D0001", "R001", 1)],
        dish=dish,
        qty=21,
        restaurant=CLOSED,
    )
    assert len(reasons) == len(set(reasons))
    assert set(reasons) == set(ReasonCode) - {ReasonCode.CANNOT_VERIFY}


@pytest.mark.parametrize(
    ("total", "needed"), [(0, False), (1999, False), (2000, False), (2001, True)]
)
def test_extra_confirmation_is_strictly_above_2000(total: int, needed: bool):
    assert needs_extra_confirmation(total) is needed
