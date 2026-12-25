"""Finding restaurants and dishes. Reads the in-memory catalog and never changes anything."""

from pydantic import BaseModel, ConfigDict, Field

from app.catalog import City, Dish, Restaurant, VegType
from app.db import User
from app.errors import ShopError
from app.eta import eta_minutes
from app.policy import ReasonCode
from app.shop import Notice, Shop, city_notices


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(
        "", max_length=200, description="Words in a dish, restaurant or cuisine name"
    )
    cuisine: str | None = Field(None, max_length=50)
    veg_only: bool = False
    max_price: int | None = Field(None, ge=0, description="Rupees, for one dish")
    min_rating: float | None = Field(None, ge=0, le=5, description="Restaurant rating")
    max_eta_minutes: int | None = Field(None, ge=0)
    min_spice: int = Field(0, ge=0, le=5, description="Spicy means 4 or above")
    max_spice: int = Field(5, ge=0, le=5)
    include_closed: bool = False
    limit: int = Field(10, ge=1, le=20)


class DishView(BaseModel):
    id: str
    name: str
    price: int
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    eta_minutes: int


class RestaurantView(BaseModel):
    id: str
    name: str
    city: City
    cuisine: str
    rating: float
    price_band: int
    open_hours: str
    accepting_orders: bool


class SearchHit(RestaurantView):
    eta_minutes: int  # the fastest matching dish
    matching_dishes: int
    best_dishes: list[DishView]


class SearchResult(BaseModel):
    city: str
    total: int  # matches before `limit`
    restaurants: list[SearchHit]


class MenuDish(DishView):
    allowed: bool
    reasons: list[ReasonCode]


class Menu(BaseModel):
    restaurant: RestaurantView
    dishes: list[MenuDish]
    warnings: list[Notice]


BEST_DISHES = 5


def search_restaurants(shop: Shop, user: User, filters: SearchFilters) -> SearchResult:
    """Restaurants in the user's city with at least one dish that they may eat and that fits every filter."""
    hits = []
    for restaurant in shop.catalog.restaurants.values():
        if restaurant.city != user.city or not _fits(restaurant, filters):
            continue
        km = shop.km_to(user, restaurant)
        dishes = []
        accepting = True
        for dish in shop.catalog.menus[restaurant.id]:
            reasons = shop.policy_reasons(user, [], dish, 1, restaurant)
            if ReasonCode.RESTAURANT_CLOSED in reasons:
                accepting = False
                reasons.remove(ReasonCode.RESTAURANT_CLOSED)
            view = _dish_view(dish, km)
            if not reasons and _dish_fits(view, restaurant, filters):
                dishes.append(view)
        if dishes and (accepting or filters.include_closed):
            hits.append(_hit(restaurant, accepting, dishes))

    # Best rated first, then fastest. The id makes the order the same every time.
    hits.sort(key=lambda hit: (-hit.rating, hit.eta_minutes, hit.id))
    return SearchResult(
        city=user.city, total=len(hits), restaurants=hits[: filters.limit]
    )


def get_menu(shop: Shop, user: User, restaurant_id: str) -> Menu:
    """Every dish, including the ones this user may not order, with the reasons."""
    restaurant = shop.catalog.restaurants.get(restaurant_id)
    if restaurant is None:
        raise ShopError("RESTAURANT_NOT_FOUND", f"No restaurant {restaurant_id!r}.")
    km = shop.km_to(user, restaurant)
    dishes = []
    for dish in shop.catalog.menus[restaurant.id]:
        reasons = shop.policy_reasons(user, [], dish, 1, restaurant)
        view = _dish_view(dish, km).model_dump()
        dishes.append(MenuDish(**view, allowed=not reasons, reasons=reasons))
    accepting = all(ReasonCode.RESTAURANT_CLOSED not in d.reasons for d in dishes)
    return Menu(
        restaurant=_restaurant_view(restaurant, accepting),
        dishes=dishes,
        warnings=city_notices(user, restaurant),
    )


def _fits(restaurant: Restaurant, filters: SearchFilters) -> bool:
    if filters.cuisine and _plain(filters.cuisine) != _plain(restaurant.cuisine):
        return False
    return filters.min_rating is None or restaurant.rating >= filters.min_rating


def _dish_fits(dish: DishView, restaurant: Restaurant, filters: SearchFilters) -> bool:
    # All the words must be in one of the names. Otherwise "masala dosa" would find
    # every "Masala ..." dish sold by a restaurant called "Dosa Junction".
    words = _plain(filters.text).split()
    names = [_plain(n) for n in (dish.name, restaurant.name, restaurant.cuisine)]
    return (
        any(all(word in name for word in words) for name in names)
        and (not filters.veg_only or dish.veg_type == VegType.VEG)
        and (filters.max_price is None or dish.price <= filters.max_price)
        and (
            filters.max_eta_minutes is None
            or dish.eta_minutes <= filters.max_eta_minutes
        )
        and filters.min_spice <= dish.spice_level <= filters.max_spice
    )


def _plain(text: str) -> str:
    return " ".join(text.lower().split())


def _dish_view(dish: Dish, km: float) -> DishView:
    return DishView(
        id=dish.id,
        name=dish.name,
        price=dish.price,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=sorted(dish.allergens),
        rating=dish.rating,
        eta_minutes=eta_minutes([dish.prep_minutes], km),
    )


def _restaurant_view(restaurant: Restaurant, accepting: bool) -> RestaurantView:
    # Fields are copied one by one, so the untrusted description can never come along.
    return RestaurantView(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        price_band=restaurant.price_band,
        open_hours=restaurant.open_hours,
        accepting_orders=accepting,
    )


def _hit(restaurant: Restaurant, accepting: bool, dishes: list[DishView]) -> SearchHit:
    dishes.sort(key=lambda dish: (-dish.rating, dish.price, dish.id))
    return SearchHit(
        **_restaurant_view(restaurant, accepting).model_dump(),
        eta_minutes=min(dish.eta_minutes for dish in dishes),
        matching_dishes=len(dishes),
        best_dishes=dishes[:BEST_DISHES],
    )
