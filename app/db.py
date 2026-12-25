"""Database tables. The same code runs on SQLite locally and on Postgres when deployed."""

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Dialect, ForeignKey, TypeDecorator
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(UTC)


class UtcDateTime(TypeDecorator[datetime]):
    """A time that is always in UTC. SQLite forgets the time zone, so it is put back when reading."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, _: Dialect) -> datetime | None:
        return None if value is None else value.astimezone(UTC)

    def process_result_value(
        self, value: datetime | None, _: Dialect
    ) -> datetime | None:
        if value is None or value.tzinfo is not None:
            return value
        return value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: UtcDateTime}  # noqa: RUF012


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=_utc_now)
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


class Confirmation(Base):
    """One preview the user has seen, and may turn into an order."""

    __tablename__ = "confirmations"

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    fingerprint: Mapped[str]  # hash of the lines, prices and address in the preview
    expires_at: Mapped[datetime]
    asked: Mapped[bool] = mapped_column(default=False)  # the first ask above Rs 2,000


class Order(Base):
    """Keeps its own copy of names and prices, so later catalog changes do not alter it."""

    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    # unique: the database itself refuses a second order from one confirmation.
    confirmation_id: Mapped[str] = mapped_column(
        ForeignKey("confirmations.id"), unique=True
    )
    restaurant_id: Mapped[str]
    restaurant_name: Mapped[str]
    lines: Mapped[list[dict]] = mapped_column(JSON)
    total: Mapped[int]
    address: Mapped[str]
    placed_at: Mapped[datetime]
    prep_minutes: Mapped[int]
    eta_minutes: Mapped[int]
    cancelled_at: Mapped[datetime | None]


class Chat(Base):
    """One Genie chat per user."""

    __tablename__ = "chats"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    state: Mapped[dict] = mapped_column(JSON)
    busy_until: Mapped[datetime | None]  # set while a message is being answered


class Token(Base):
    __tablename__ = "tokens"

    # Only the hash is stored, so reading the database does not give anyone a login.
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=_utc_now)
