"""Finding dishes for a wish, and being honest when there is none."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.catalog import Allergen, City, load_catalog
from app.genie.finder import Finder
from app.genie.reader import Reader
from app.policy import Diet, ReasonCode
from app.shop import Shop

catalog = load_catalog()
shop = Shop(catalog)
reader = Reader(catalog)


def finder(
    city="Bengaluru", diet="nonveg", allergens=(), shop=shop, avoid=()
) -> Finder:
    where = {"lat": None, "lng": None, "address": None, "budget": None}
    user = SimpleNamespace(city=city, diet=diet, allergens=list(allergens), **where)
    return Finder(shop, user, avoid)


def wishes(text: str) -> list:
    return reader.read(text).wishes


def test_every_limit_holds_for_every_match() -> None:
    [wish] = wishes("something spicy under 300 in 30 minutes")
    found = finder(diet="veg", allergens=["peanut"]).find(wish)
    assert found
    for item in found:
        dish = catalog.dishes[item.dish.id]
        assert dish.spice_level >= 4 and dish.price <= 300 and dish.veg_type == "veg"
        assert item.dish.eta_minutes <= 30 and Allergen.PEANUT not in dish.allergens


def test_a_price_limit_is_for_all_portions_unless_each_is_said() -> None:
    f = finder("Mumbai")
    [together] = wishes("chicken biryani for two under 500")
    [each] = wishes("chicken biryani for two under 500 each")
    assert max(i.dish.price for i in f.find(together)) <= 250
    assert 250 < max(i.dish.price for i in f.find(each)) <= 500


def test_the_closest_name_comes_first() -> None:
    [wish] = wishes("masala dosa")
    names = [i.dish.name for i in finder().find(wish)]
    assert names[0].startswith("Masala Dosa")
    assert any(name.startswith("Mysore Masala Dosa") for name in names)


def test_a_meal_is_not_a_dessert_unless_asked_for() -> None:
    f = finder(diet="veg", allergens=["dairy"])
    [dinner] = wishes("a vegetarian dinner without dairy under 350")
    assert all(i.cuisine != "Desserts" for i in f.find(dinner))
    [dessert] = wishes("a dessert under 150")
    assert {i.cuisine for i in f.find(dessert)} == {"Desserts"}


def test_light_prefers_healthy_restaurants() -> None:
    [wish] = wishes("a light jain lunch")
    assert finder("Mumbai", "jain").find(wish)[0].cuisine == "Healthy"


def test_the_cheapest_is_first_when_asked() -> None:
    [wish] = wishes("the cheapest dosa")
    prices = [i.dish.price for i in finder().find(wish)]
    assert prices == sorted(prices)


def test_closed_restaurants_and_avoided_words_are_left_out() -> None:
    f = finder(avoid=["chicken"])
    assert f.all
    for item in f.all:
        assert catalog.restaurants[item.restaurant_id].is_open
        assert "chicken" not in item.dish.name.lower()


def test_chat_limits_add_to_the_profile() -> None:
    limited = replace(shop, chat_diet=Diet.VEG, chat_allergens=frozenset({"soy"}))
    for item in finder(allergens=["dairy"], shop=limited).all:
        dish = catalog.dishes[item.dish.id]
        assert dish.veg_type == "veg"
        assert not dish.allergens & {Allergen.SOY, Allergen.DAIRY}


def test_chat_limits_cannot_loosen_the_profile() -> None:
    limited = replace(shop, chat_diet=Diet.NONVEG)
    egg = next(d for d in catalog.dishes.values() if d.veg_type == "egg")
    user = SimpleNamespace(diet="jain", allergens=[])
    reasons = limited.policy_reasons(
        user, [], egg, 1, catalog.restaurants[egg.restaurant_id]
    )
    assert ReasonCode.DIET_VIOLATION in reasons


def test_two_dishes_come_from_one_restaurant() -> None:
    picks = finder().find_together(wishes("two masala dosas and a lemon rice"))
    dosa, rice = picks
    assert dosa.restaurant_id == rice.restaurant_id
    assert "Masala Dosa" in dosa.dish.name and "Lemon Rice" in rice.dish.name


@pytest.mark.parametrize(
    ("text", "city", "profile", "says"),
    [
        ("10 paneer biryanis", "Pune", {}, "paneer biryani in Pune"),
        ("chicken biryani for two", "Delhi", {}, "chicken biryani in Delhi"),
        ("I want pizza", "Pune", {}, "pizza"),
        ("order from Spice House 7", "Bengaluru", {}, "no Spice House 7 in Bengaluru"),
        ("order from Spice House 64", "Bengaluru", {}, "in Hyderabad"),
        ("prawn curry", "Chennai", {"allergens": ["shellfish"]}, "shellfish"),
        ("egg fried rice", "Chennai", {"allergens": ["egg"]}, "egg"),
        ("butter chicken", "Delhi", {"diet": "veg"}, "veg diet"),
        ("chinese food", "Mumbai", {"allergens": ["soy"]}, "soy"),
        ("a dessert under 5", "Delhi", {}, "Rs "),  # says what the cheapest costs
        ("masala dosa in 2 minutes", "Bengaluru", {}, "minutes"),
    ],
)
def test_nothing_fits(text: str, city: str, profile: dict, says: str) -> None:
    message = reader.read(text)
    f = finder(city, **profile)
    assert f.find_together(message.wishes) == [] or message.unknown
    reason, nearest = f.nearest(message.wishes, message.unknown)
    assert says in reason
    assert 1 <= len(nearest) <= 3
    # Whatever it offers may still be eaten, and is sold in the user's city.
    ids = {item.dish.id for item in f.all}
    assert all(item.dish.id in ids for item in nearest)


def test_the_nearest_dish_shares_a_word() -> None:
    message = reader.read("10 paneer biryanis")
    _, nearest = finder("Pune", "veg").nearest(message.wishes, [])
    assert all("Paneer" in item.dish.name for item in nearest)


@pytest.mark.parametrize("city", list(City))
def test_every_allowed_dish_in_the_city_is_found(city: City) -> None:
    expected = {
        d.id
        for d in catalog.dishes.values()
        if catalog.restaurants[d.restaurant_id].city == city
        and catalog.restaurants[d.restaurant_id].is_open
    }
    assert {i.dish.id for i in finder(city).all} == expected


def test_replacements_are_milder_and_from_the_same_restaurant() -> None:
    checked = 0
    for old in catalog.dishes.values():
        restaurant = catalog.restaurants[old.restaurant_id]
        if "Kadai Paneer" not in old.name or not restaurant.is_open:
            continue
        [wish] = wishes("something less spicy")
        for new in finder(restaurant.city, "veg").replacements(old, wish):
            checked += 1
            assert new.dish.spice_level < old.spice_level
            assert new.restaurant_id == old.restaurant_id
    assert checked
