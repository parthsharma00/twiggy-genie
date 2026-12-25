"""What every shop function needs, and the small pieces that several of them share."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import BaseModel

from app.catalog import Allergen, Catalog, Dish, Restaurant
from app.db import User
from app.eta import distance_km
from app.policy import CartLine, Diet, ReasonCode, add_restrictions, check_policy
from app.users import diet_profile, user_location


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Shop:
    catalog: Catalog
    clock: Callable[[], datetime] = utc_now  # tests pass their own
    enforce_hours: bool = False
    time_scale: float = 1.0
    # Limits the user stated in a Genie chat. They apply on top of the saved profile.
    chat_diet: Diet | None = None
    chat_allergens: frozenset[Allergen] = frozenset()

    def now(self) -> datetime:
        # Always UTC, so a time looks the same before and after it is saved.
        return self.clock().astimezone(UTC)

    def km_to(self, user: User, restaurant: Restaurant) -> float:
        here = user_location(user, self.catalog)
        return distance_km(restaurant.lat, restaurant.lng, *here)

    def policy_reasons(
        self,
        user: User,
        cart: Sequence[CartLine],
        dish: Dish,
        qty: int,
        restaurant: Restaurant,
    ) -> list[ReasonCode]:
        """check_policy with this shop's clock and settings, so no caller can forget them."""
        profile = diet_profile(user)
        if self.chat_diet or self.chat_allergens:
            profile = add_restrictions(profile, self.chat_diet, self.chat_allergens)
        return check_policy(
            profile,
            cart,
            dish,
            qty,
            restaurant,
            self.now(),
            enforce_hours=self.enforce_hours,
        )


class Notice(BaseModel):
    """Something the user should know, that does not stop them."""

    code: str
    message: str


def city_notices(user: User, restaurant: Restaurant) -> list[Notice]:
    if restaurant.city == user.city:
        return []
    message = (
        f"{restaurant.name} is in {restaurant.city}, but the delivery address is in"
        f" {user.city}. Delivery would take far longer than usual."
    )
    return [Notice(code="DIFFERENT_CITY", message=message)]
