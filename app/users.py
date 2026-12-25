"""Users, their tokens and their location."""

import hashlib
import secrets
import uuid
from collections.abc import Iterable

from sqlalchemy.orm import Session

from app.catalog import Allergen, Catalog, City
from app.db import Cart, Token, User
from app.policy import Diet, DietProfile


def hash_token(token: str) -> str:
    # A plain hash is enough: the token is 256 random bits, so it cannot be guessed like a password.
    return hashlib.sha256(token.encode()).hexdigest()


def create_user(
    session: Session,
    *,
    city: City,
    diet: Diet,
    allergens: Iterable[Allergen],
    budget: int | None,
) -> tuple[User, str]:
    """Save a new user. Also returns their token, which cannot be read back later."""
    user = User(
        id=uuid.uuid4().hex,
        city=city,
        diet=diet,
        allergens=sorted(allergens),
        budget=budget,
    )
    token = secrets.token_urlsafe(32)
    session.add(user)
    session.flush()  # the user row must exist before others point at it
    session.add(Cart(user_id=user.id))
    session.add(Token(token_hash=hash_token(token), user_id=user.id))
    session.commit()
    return user, token


def find_user(session: Session, token: str) -> User | None:
    row = session.get(Token, hash_token(token))
    return session.get(User, row.user_id) if row else None


def diet_profile(user: User) -> DietProfile:
    # The stored words are passed on as they are: the policy refuses any it does not know.
    return DietProfile(diet=user.diet, allergens=frozenset(user.allergens))


def display_address(user: User) -> str:
    return user.address or f"City centre, {user.city}"


def user_location(user: User, catalog: Catalog) -> tuple[float, float]:
    """The user's own coordinates, or the middle of their city."""
    if user.lat is None or user.lng is None:
        return catalog.centroids[City(user.city)]
    return user.lat, user.lng
