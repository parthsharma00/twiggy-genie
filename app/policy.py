"""The food safety and ordering rules, in one place. Pure functions: no database, no clock, no model."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.catalog import Allergen, Dish, Restaurant, VegType
from app.hours import is_within_hours

MAX_QTY = 20
EXTRA_CONFIRMATION_ABOVE = 2000  # rupees; exactly 2,000 does not need it


class Diet(StrEnum):
    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"


class ReasonCode(StrEnum):
    CANNOT_VERIFY = "CANNOT_VERIFY"  # something is unknown or missing, so refuse
    DIET_VIOLATION = "DIET_VIOLATION"
    ALLERGEN_CONFLICT = "ALLERGEN_CONFLICT"
    RESTAURANT_CLOSED = "RESTAURANT_CLOSED"
    CART_RESTAURANT_MISMATCH = "CART_RESTAURANT_MISMATCH"
    INVALID_QUANTITY = "INVALID_QUANTITY"


@dataclass(frozen=True)
class DietProfile:
    """What a user may eat."""

    diet: Diet
    allergens: frozenset[Allergen]


@dataclass(frozen=True)
class CartLine:
    dish_id: str
    restaurant_id: str
    qty: int


# What each diet may eat. Jain also needs the dish to be marked jain_friendly.
_ALLOWED_TYPES = {
    Diet.JAIN: {VegType.VEG},
    Diet.VEG: {VegType.VEG},
    Diet.EGGETARIAN: {VegType.VEG, VegType.EGG},
    Diet.NONVEG: {VegType.VEG, VegType.EGG, VegType.NONVEG},
}
# Each diet allows everything that the ones after it allow.
_LOOSEST_TO_STRICTEST = [Diet.NONVEG, Diet.EGGETARIAN, Diet.VEG, Diet.JAIN]

# Other words people use, including Hindi ones. Compared in lower case, with "-" and "_" as spaces.
_SYNONYMS = {
    Allergen.DAIRY: "milk doodh dahi curd yogurt paneer cheese butter ghee cream lactose",
    Allergen.GLUTEN: "wheat maida atta gehu",
    Allergen.SOY: "soya soybean tofu",
    Allergen.PEANUT: "peanuts groundnut groundnuts moongphali mungfali moongfali",
    Allergen.TREE_NUT: "cashew cashews kaju almond almonds badam pista pistachio walnut akhrot",
    Allergen.EGG: "eggs anda ande",
    Allergen.SHELLFISH: "prawn prawns shrimp shrimps jhinga crab lobster",
}
_ALLERGEN_WORDS = {
    **{allergen.replace("_", " "): {allergen} for allergen in Allergen},
    **{word: {a} for a, words in _SYNONYMS.items() for word in words.split()},
    "tree nuts": {Allergen.TREE_NUT},
    # Could mean either kind, so avoid both.
    "nut": {Allergen.PEANUT, Allergen.TREE_NUT},
    "nuts": {Allergen.PEANUT, Allergen.TREE_NUT},
}


def parse_allergens(words: Iterable[str]) -> frozenset[Allergen]:
    """Turn words into known allergens. An unknown word is an error, because ignoring it is unsafe."""
    found: set[Allergen] = set()
    for word in words:
        key = " ".join(word.lower().replace("_", " ").replace("-", " ").split())
        if key not in _ALLERGEN_WORDS:
            valid = ", ".join(Allergen)
            raise ValueError(f"unknown allergen {word!r}. Use any of: {valid}")
        found |= _ALLERGEN_WORDS[key]
    return frozenset(found)


def add_restrictions(
    profile: DietProfile, diet: Diet | None = None, allergens: Iterable[Allergen] = ()
) -> DietProfile:
    """Tighten a profile. Keeps the stricter diet and every allergen, so it can never loosen one."""
    diets = [profile.diet] if diet is None else [profile.diet, diet]
    return DietProfile(
        diet=max(diets, key=_LOOSEST_TO_STRICTEST.index),
        allergens=profile.allergens | frozenset(allergens),
    )


def needs_extra_confirmation(total: int) -> bool:
    return total > EXTRA_CONFIRMATION_ABOVE


def check_policy(
    profile: DietProfile,
    cart: Sequence[CartLine],
    dish: Dish,
    qty: int,
    restaurant: Restaurant,
    now: datetime,
    *,
    enforce_hours: bool,
) -> list[ReasonCode]:
    """Every reason this dish may not be ordered. An empty list means it is allowed.

    `qty` is the cart line's new total, not the amount being added.
    Anything unknown or missing gives CANNOT_VERIFY: when unsure, refuse.
    `enforce_hours` has no default, so a caller cannot forget the ENFORCE_HOURS setting.
    Budget is not checked here, because a preview may go over it and only placing the order may not.
    """
    if profile is None or dish is None or restaurant is None or cart is None:
        return [ReasonCode.CANNOT_VERIFY]
    if not all(isinstance(line, CartLine) for line in cart):
        return [ReasonCode.CANNOT_VERIFY]

    reasons = [
        _check_diet(profile, dish),
        *_check_allergens(profile.allergens, dish.allergens),
        _check_open(restaurant, now, enforce_hours),
    ]
    if dish.restaurant_id != restaurant.id:
        reasons.append(ReasonCode.CANNOT_VERIFY)
    if any(line.restaurant_id != restaurant.id for line in cart):
        reasons.append(ReasonCode.CART_RESTAURANT_MISMATCH)
    if type(qty) is not int or not 1 <= qty <= MAX_QTY:
        reasons.append(ReasonCode.INVALID_QUANTITY)

    # Drop the Nones and repeats, and keep the order.
    return list(dict.fromkeys(reason for reason in reasons if reason is not None))


def _check_diet(profile: DietProfile, dish: Dish) -> ReasonCode | None:
    if profile.diet not in list(Diet) or dish.veg_type not in list(VegType):
        return ReasonCode.CANNOT_VERIFY
    if dish.veg_type not in _ALLOWED_TYPES[profile.diet]:
        return ReasonCode.DIET_VIOLATION
    if profile.diet == Diet.JAIN and dish.jain_friendly is not True:
        known = dish.jain_friendly is False
        return ReasonCode.DIET_VIOLATION if known else ReasonCode.CANNOT_VERIFY
    return None


def _check_allergens(avoid: frozenset, contains: frozenset) -> list[ReasonCode]:
    # A plain string would be searched letter by letter, so only accept real sets.
    if not isinstance(avoid, frozenset) or not isinstance(contains, frozenset):
        return [ReasonCode.CANNOT_VERIFY]
    reasons = []
    if avoid & contains:
        reasons.append(ReasonCode.ALLERGEN_CONFLICT)
    if not (avoid | contains) <= frozenset(Allergen):
        reasons.append(ReasonCode.CANNOT_VERIFY)
    return reasons


def _check_open(
    restaurant: Restaurant, now: datetime, enforce_hours: bool
) -> ReasonCode | None:
    if restaurant.is_open is not True:
        known = restaurant.is_open is False
        return ReasonCode.RESTAURANT_CLOSED if known else ReasonCode.CANNOT_VERIFY
    if enforce_hours:
        try:
            if not is_within_hours(restaurant.open_hours, now):
                return ReasonCode.RESTAURANT_CLOSED
        except (ValueError, TypeError, AttributeError):
            return ReasonCode.CANNOT_VERIFY
    return None
