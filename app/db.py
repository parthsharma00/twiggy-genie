"""Database tables. The same code runs on SQLite locally and on Postgres when deployed."""

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now
    )
    city: Mapped[str]
    diet: Mapped[str]
    allergens: Mapped[list[str]] = mapped_column(JSON)
    budget: Mapped[int | None]  # rupees; None means no limit
    address: Mapped[str | None]  # None means the city centre
    lat: Mapped[float | None]
    lng: Mapped[float | None]


class Cart(Base):
    __tablename__ = "carts"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    version: Mapped[int] = mapped_column(default=0)  # updating it is the user's lock


class CartItem(Base):
    __tablename__ = "cart_items"

    user_id: Mapped[str] = mapped_column(ForeignKey("carts.user_id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(primary_key=True)
    qty: Mapped[int]


class Token(Base):
    __tablename__ = "tokens"

    # Only the hash is stored, so reading the database does not give anyone a login.
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now
    )
