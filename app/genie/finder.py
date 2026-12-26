"""Finds dishes for a wish, and explains honestly when nothing fits. Only code decides what fits."""

from collections.abc import Sequence

from pydantic import BaseModel

from app.catalog import Dish, Restaurant
from app.db import User
from app.genie.front import OTHER_FOODS
from app.genie.reader import MILD, SPICY, Wish
from app.policy import ReasonCode, add_restrictions
from app.search import DishView, get_menu
from app.shop import Shop
from app.users import diet_profile

MAX_OFFERS = 3


class Found(BaseModel):
    """A dish the user may order, with where it comes from."""

    dish: DishView
    restaurant_id: str
    restaurant_name: str
    restaurant_rating: float
    cuisine: str


class Finder:
    def __init__(self, shop: Shop, user: User, avoid: Sequence[str] = ()) -> None:
        self.shop = shop
        self.user = user
        self.avoid = [set(words.lower().split()) for words in avoid]
        # Everything in the user's city that they may order now. Every search starts from this list.
        self.all = [
            found
            for restaurant in shop.catalog.restaurants.values()
            if restaurant.city == user.city
            for found in self.menu(restaurant)
        ]

    def menu(self, restaurant: Restaurant) -> list[Found]:
        return [
            Found(
                dish=DishView(**dish.model_dump(exclude={"allowed", "reasons"})),
                restaurant_id=restaurant.id,
                restaurant_name=restaurant.name,
                restaurant_rating=restaurant.rating,
                cuisine=restaurant.cuisine,
            )
            for dish in get_menu(self.shop, self.user, restaurant.id).dishes
            if dish.allowed and not self.is_avoided(dish.name, restaurant.cuisine)
        ]

    def is_avoided(self, name: str, cuisine: str) -> bool:
        words, kind = _name_words(name), set(cuisine.lower().split())
        return any(avoided <= words or avoided == kind for avoided in self.avoid)

    def find(self, wish: Wish, among: Sequence[Found] | None = None) -> list[Found]:
        """Every dish that fits, best first."""
        fitting = [f for f in (self.all if among is None else among) if fits(f, wish)]
        if not (wish.dish or wish.cuisine or wish.restaurant):
            # Someone who asks for "dinner" does not mean peanut chikki.
            fitting = [f for f in fitting if f.cuisine != "Desserts"] or fitting
        return sorted(fitting, key=lambda found: _rank(found, wish))

    def find_together(
        self, wishes: Sequence[Wish], among: Sequence[Found] | None = None
    ) -> list[Found]:
        """One dish for each wish, all from one restaurant, because a cart holds only one."""
        among = self.all if among is None else among
        if len(wishes) == 1:
            return self.find(wishes[0], among)[:1]
        best: list[Found] = []
        limit = wishes[0].max_total  # said once, so it is for everything together
        for restaurant_id in dict.fromkeys(f.restaurant_id for f in among):
            menu = [f for f in among if f.restaurant_id == restaurant_id]
            fitting = [self.find(wish, menu) for wish in wishes]
            if not all(fitting):
                continue
            picks = [found[0] for found in fitting]
            if limit is not None and _price(picks, wishes) > limit:
                picks = [min(found, key=lambda f: f.dish.price) for found in fitting]
                if _price(picks, wishes) > limit:
                    continue
            if not best or _total_rating(picks) > _total_rating(best):
                best = picks
        return best

    def replacements(self, old: Dish, wish: Wish) -> list[Found]:
        """What could take the place of `old`, from the same restaurant, most similar first."""
        old_words = _name_words(old.name)

        def compares(found: Found) -> bool:
            new = found.dish
            return (
                new.id != old.id
                and {
                    None: True,
                    "less_spicy": new.spice_level < old.spice_level,
                    "more_spicy": new.spice_level > old.spice_level,
                    "cheaper": new.price < old.price,
                }[wish.compare]
            )

        def similarity(found: Found) -> tuple:
            shared = len(old_words & _name_words(found.dish.name))
            return found.dish.veg_type != old.veg_type, -shared, _rank(found, wish)

        menu = self.menu(self.shop.catalog.restaurants[old.restaurant_id])
        fitting = [f for f in self.find(wish, menu) if compares(f)]
        return sorted(fitting, key=similarity)

    # --- When nothing fits ---

    def nearest(
        self, wishes: Sequence[Wish], unknown: Sequence[str] = ()
    ) -> tuple[str, list[Found]]:
        """Why nothing fits, and up to three dishes to offer instead. Diet and allergens always hold."""
        if len(wishes) > 1:
            missing = [wish for wish in wishes if not self.find(wish)]
            if not missing:
                names = " and ".join(describe(_without_limits(w)) for w in wishes)
                if wishes[0].max_total is not None:
                    names += f" for Rs {wishes[0].max_total} or less together"
                offers = [f for wish in wishes for f in self.find(wish)[:1]]
                reason = f"No single restaurant in {self.user.city} has {names}."
                return reason, offers[:MAX_OFFERS]
            wishes = missing
        wish = wishes[0]
        return self._why_not(wish, unknown), self._offers(wish)

    def _why_not(self, wish: Wish, unknown: Sequence[str]) -> str:
        city = self.user.city
        if wish.restaurant and (problem := self._restaurant_problem(wish.restaurant)):
            return problem
        if not wish.dish and set(unknown) & OTHER_FOODS:
            return f"I could not find {' '.join(unknown)} in {city}."

        # Is it only the price, the time or the spice?
        relaxed = self.find(_without_limits(wish))
        if relaxed:
            return f"Nothing in {city} fits {describe(wish)}. {self._closest(wish)}"

        reasons = self._refusals(wish)
        if reasons:
            return f"I left out every {describe(_without_limits(wish))} in {city}: {reasons}."
        any_ = "" if wish.dish else "any "
        return f"I could not find {any_}{describe(_without_limits(wish))} in {city}."

    def _closest(self, wish: Wish) -> str:
        """What only the price, or only the time, rules out. The other limits still hold."""
        facts = []
        if wish.max_total or wish.max_each:
            found = self.find(
                wish.model_copy(update={"max_total": None, "max_each": None})
            )
            if found:
                price = min(f.dish.price for f in found)
                facts.append(f"the cheapest costs Rs {price}")
        if wish.max_eta_minutes:
            found = self.find(wish.model_copy(update={"max_eta_minutes": None}))
            if found:
                minutes = min(f.dish.eta_minutes for f in found)
                facts.append(f"the fastest takes {minutes} minutes")
        if not facts:
            return "These come closest."
        return f"Without that limit, {' and '.join(facts)}."

    def _restaurant_problem(self, name: str) -> str | None:
        named = [
            r for r in self.shop.catalog.restaurants.values() if is_called(r.name, name)
        ]
        here = [r for r in named if r.city == self.user.city]
        if not named:
            return f"There is no {name.title()} in {self.user.city}."
        if not here:
            cities = " and ".join(sorted({r.city for r in named}))
            return f"{name.title()} is in {cities}, not in {self.user.city}."
        if not any(found.restaurant_id in {r.id for r in here} for found in self.all):
            return f"{name.title()} has nothing I can order for you right now."
        return None

    def _refusals(self, wish: Wish) -> str:
        """Why dishes that match by name were left out."""
        own = diet_profile(self.user)
        profile = add_restrictions(own, self.shop.chat_diet, self.shop.chat_allergens)
        in_chat = "as you said in this chat"
        diet_from = in_chat if profile.diet != own.diet else "as in your profile"
        why = set()
        for dish in self.shop.catalog.dishes.values():
            restaurant = self.shop.catalog.restaurants[dish.restaurant_id]
            if restaurant.city != self.user.city or not _names_fit(
                dish.name, restaurant.name, restaurant.cuisine, wish
            ):
                continue
            reasons = self.shop.policy_reasons(self.user, [], dish, 1, restaurant)
            if ReasonCode.ALLERGEN_CONFLICT in reasons:
                for allergen in dish.allergens & profile.allergens:
                    source = (
                        "an allergy in your profile"
                        if allergen in own.allergens
                        else in_chat
                    )
                    why.add(f"contains {allergen.replace('_', ' ')}, {source}")
            if ReasonCode.DIET_VIOLATION in reasons:
                why.add(f"does not fit a {profile.diet} diet, {diet_from}")
            if reasons == [ReasonCode.RESTAURANT_CLOSED]:
                why.add("the restaurant is not taking orders")
            if self.is_avoided(dish.name, restaurant.cuisine):
                why.add("you asked to avoid it")
        return "; ".join(sorted(why))

    def _offers(self, wish: Wish) -> list[Found]:
        words = set(wish.dish)
        cuisines = {
            self.shop.catalog.restaurants[dish.restaurant_id].cuisine
            for dish in self.shop.catalog.dishes.values()
            if words and words <= _name_words(dish.name)
        }
        limits_only = wish.model_copy(
            update={"dish": [], "cuisine": None, "restaurant": None}
        )
        same_name = self.find(
            _without_limits(wish).model_copy(update={"restaurant": None})
        )
        if wish.max_total or wish.max_each or wish.cheapest:
            same_name.sort(key=lambda found: found.dish.price)
        elif wish.max_eta_minutes:
            same_name.sort(key=lambda found: found.dish.eta_minutes)

        fitting = self.find(limits_only)
        if words or wish.cuisine:
            similar = sorted(
                (f for f in fitting if words & _name_words(f.dish.name)),
                key=lambda found: -len(words & _name_words(found.dish.name)),
            )
            similar += [f for f in fitting if f.cuisine in cuisines]
        else:
            similar = []
        offers: dict[str, Found] = {}
        for found in [*same_name, *similar, *fitting, *self.find(Wish())]:
            offers.setdefault(base_name(found.dish.name), found)
            if len(offers) == MAX_OFFERS:
                break
        return list(offers.values())


def fits(found: Found, wish: Wish) -> bool:
    """Every limit in the wish, checked in code. The model's picks go through this too."""
    dish = found.dish
    return (
        _names_fit(dish.name, found.restaurant_name, found.cuisine, wish)
        and (wish.max_total is None or dish.price * (wish.qty or 1) <= wish.max_total)
        and (wish.max_each is None or dish.price <= wish.max_each)
        and (wish.max_eta_minutes is None or dish.eta_minutes <= wish.max_eta_minutes)
        and wish.min_spice <= dish.spice_level <= wish.max_spice
        and (not wish.veg_only or dish.veg_type == "veg")
    )


def describe(wish: Wish) -> str:
    """The wish in words, for example "a spicy chinese dish under Rs 300"."""
    parts = []
    if wish.min_spice >= SPICY:
        parts.append("spicy")
    elif wish.max_spice <= MILD:
        parts.append("mild")
    elif wish.max_spice < SPICY:
        parts.append("not spicy")
    if wish.veg_only:
        parts.append("veg")
    if wish.dish:
        parts += wish.dish
    else:
        cuisine = [wish.cuisine, "dish"] if wish.cuisine else ["dish"]
        parts += ["dessert"] if wish.cuisine == "Desserts" else cuisine
    if wish.restaurant:
        parts.append(f"from {wish.restaurant.title()}")
    if wish.max_total is not None:
        portions = f" for {wish.qty}" if (wish.qty or 1) > 1 else ""
        parts.append(f"under Rs {wish.max_total}{portions}")
    if wish.max_each is not None:
        parts.append(f"under Rs {wish.max_each} each")
    if wish.max_eta_minutes is not None:
        parts.append(f"within {wish.max_eta_minutes} minutes")
    return " ".join(parts)


def base_name(name: str) -> str:
    """The name without its size: "Masala Dosa (Large)" gives "Masala Dosa"."""
    for size in (" (Combo)", " (Large)", " (Regular)", " (Special)"):
        name = name.removesuffix(size)
    return name


def _name_words(name: str) -> set[str]:
    return set(name.lower().replace("(", " ").replace(")", " ").split())


def _names_fit(dish: str, restaurant: str, cuisine: str, wish: Wish) -> bool:
    return (
        set(wish.dish) <= _name_words(dish)
        and (wish.cuisine is None or cuisine == wish.cuisine)
        and (wish.restaurant is None or is_called(restaurant, wish.restaurant))
    )


def is_called(name: str, wanted: str) -> bool:
    """ "dosa junction 7" is one restaurant. "dosa junction" is any with that name."""
    name = name.lower()
    return name == wanted or (
        not wanted[-1].isdigit() and name.rsplit(" ", 1)[0] == wanted
    )


def _rank(found: Found, wish: Wish) -> tuple:
    """Smaller is better. Simple enough to explain: name, preference, ratings, price, time."""
    extra_words = len(_name_words(base_name(found.dish.name)) - set(wish.dish))
    return (
        found.dish.price if wish.cheapest else 0,
        extra_words if wish.dish else 0,
        wish.light and found.cuisine != "Healthy",
        -(found.dish.rating + found.restaurant_rating),
        found.dish.price,
        found.dish.eta_minutes,
        found.dish.id,
    )


def _price(picks: Sequence[Found], wishes: Sequence[Wish]) -> int:
    pairs = zip(picks, wishes, strict=True)
    return sum(found.dish.price * (wish.qty or 1) for found, wish in pairs)


def _total_rating(picks: Sequence[Found]) -> float:
    return sum(found.dish.rating for found in picks) + picks[0].restaurant_rating


def _without_limits(wish: Wish) -> Wish:
    return Wish(
        dish=wish.dish,
        cuisine=wish.cuisine,
        restaurant=wish.restaurant,
        veg_only=wish.veg_only,
        qty=wish.qty,
    )
