"""A number in a restaurant's name or in a price is never how many to order."""

import pytest

from app.catalog import load_catalog
from app.genie.reader import Reader

catalog = load_catalog()
reader = Reader(catalog)


def first(text: str):
    return reader.read(text).wishes[0]


@pytest.mark.parametrize(
    "text",
    [
        "Lunar Palace 999",
        "biryani from Lunar Palace 999",
        "Lunar Palace 999 biryani",
        "order from Lunar Palace 999, whatever they recommend",
        "something from Palace 45",
    ],
)
def test_an_unknown_restaurant_keeps_its_number(person, text) -> None:
    assert first(text).qty is None and first(text).restaurant.endswith(("999", "45"))
    p = person()
    turn = p.say(text)
    assert "There is no" in turn.text and "at most" not in turn.text
    assert p.cart == {}


def test_the_quantity_next_to_a_name_is_still_read() -> None:
    wish = first("2 biryanis from Lunar Palace 999")
    assert (wish.qty, wish.restaurant) == (2, "lunar palace 999")
    assert first("gimme 2 masala dosas").qty == 2
    assert first("2 dosas from Dosa Junction 7").qty == 2


@pytest.mark.parametrize(
    "text", ["show me restaurants 23, 41 and 77", "restaurants 23, 41 and 77"]
)
def test_restaurants_by_number_are_named(person, text) -> None:
    assert all(wish.qty is None for wish in reader.read(text).wishes)
    p = person()
    turn = p.say(text)
    for name in ("Chaat Point 23", "Dosa House 41", "Green Cafe 77"):
        assert name in turn.text
    assert "Pune" in turn.text and turn.text.count("?") == 1 and p.cart == {}


def test_one_restaurant_by_number() -> None:
    wish = first("something nice from restaurant 7")
    assert (wish.restaurant, wish.qty) == ("dosa junction 7", None)


@pytest.mark.parametrize(
    "price",
    [
        "under Rs 300",
        "under Rs ३००",
        "under ३००",
        "₹३००",
        "३०० रुपये",
        "रु ३००",
        "under 300/-",
        "around 300",
        "for 300",
        "300 or less",
        "between 200 and 300",
        "between Rs 200 and Rs 300",
        "200 to 300 rupees",
        "200-300 rs",
        "300",
        "Rs 300 and not Rs 400",
    ],
)
def test_a_price_is_a_limit_and_not_a_quantity(price) -> None:
    for text in (price, f"masala dosa {price}"):
        wish = first(text)
        assert (wish.qty, wish.max_total) == (None, 300), text


def test_a_price_with_a_quantity() -> None:
    wish = first("2 masala dosas under Rs ३००")
    assert (wish.qty, wish.max_total) == (2, 300)
    assert first("२ masala dosa").qty == 2


@pytest.mark.parametrize("text", ["300 masala dosas", "masala dosa for 300 people"])
def test_a_real_quantity_is_still_too_many(person, text) -> None:
    p = person()
    assert "at most 20" in p.say(text).text and p.cart == {}


def test_devanagari_price_in_a_whole_message(person) -> None:
    p = person()
    turn = p.say("something spicy under Rs ३००")
    [line] = turn.of("preview")[0]["lines"]
    assert line["qty"] == 1 and line["price"] <= 300
