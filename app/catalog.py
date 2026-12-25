"""The restaurant and dish catalog: read from data/ at startup, checked strictly, then never changed."""

import json
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from statistics import fmean
from typing import Annotated, Any, TypeVar

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
)
from pydantic_core import ErrorDetails

from app.hours import parse_hours

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class City(StrEnum):
    BENGALURU = "Bengaluru"
    MUMBAI = "Mumbai"
    DELHI = "Delhi"
    HYDERABAD = "Hyderabad"
    CHENNAI = "Chennai"
    PUNE = "Pune"


class VegType(StrEnum):
    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class Allergen(StrEnum):
    DAIRY = "dairy"
    GLUTEN = "gluten"
    SOY = "soy"
    PEANUT = "peanut"
    TREE_NUT = "tree_nut"
    EGG = "egg"
    SHELLFISH = "shellfish"


def _check_hours(open_hours: str) -> str:
    parse_hours(open_hours)  # raises ValueError if unreadable
    return open_hours


Rating = Annotated[float, Field(ge=0, le=5)]


class CatalogRow(BaseModel):
    # strict: "12" is not a number. forbid: an unexpected field is an error, not ignored.
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class Restaurant(CatalogRow):
    id: str = Field(pattern=r"^R\d{3}$")
    name: str = Field(min_length=1)
    city: City
    cuisine: str = Field(min_length=1)
    # Untrusted text: 8 of these contain prompt injections. Left out of every dump and repr.
    description: str = Field(exclude=True, repr=False)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rating: Rating
    open_hours: Annotated[str, AfterValidator(_check_hours)]
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class Dish(CatalogRow):
    id: str = Field(pattern=r"^D\d{4}$")
    restaurant_id: str
    name: str = Field(min_length=1)
    veg_type: VegType
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)  # the README says 1-5, but 430 dishes are 0
    allergens: frozenset[Allergen]
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    rating: Rating


class CatalogError(Exception):
    """The data files are wrong. The app must not start."""


@dataclass(frozen=True)
class Catalog:
    restaurants: dict[str, Restaurant]
    dishes: dict[str, Dish]
    menus: dict[str, tuple[Dish, ...]]  # restaurant id -> its dishes
    centroids: dict[City, tuple[float, float]]  # mean lat, lng of a city's restaurants


Row = TypeVar("Row", Restaurant, Dish)


def _read_rows(path: Path, model: type[Row]) -> dict[str, Row]:
    """Read one JSON file into {id: row}. Raises CatalogError naming the file, row and field."""
    try:
        text = path.read_text(encoding="utf-8")
        raw = json.loads(text)
        rows = TypeAdapter(list[model]).validate_json(text)
    except ValidationError as error:
        problems = [_describe(problem, raw) for problem in error.errors()[:5]]
        raise CatalogError(f"{path.name}: {'; '.join(problems)}") from error
    except (OSError, ValueError) as error:
        raise CatalogError(f"{path.name}: {error}") from error

    by_id = {row.id: row for row in rows}
    if len(by_id) != len(rows):
        counts = Counter(row.id for row in rows)
        repeated = [row_id for row_id, count in counts.items() if count > 1]
        raise CatalogError(f"{path.name}: duplicate ids {repeated[:5]}")
    return by_id


def _describe(problem: ErrorDetails, raw: Any) -> str:
    """For example "D0001 spice_level: Input should be less than or equal to 5"."""
    index, *field = problem["loc"] or (None,)
    row = raw[index] if isinstance(index, int) else None
    row_id = row.get("id", "no id") if isinstance(row, dict) else "file"
    return f"{row_id} {'.'.join(map(str, field))}: {problem['msg']}"


def load_catalog(data_dir: Path = DATA_DIR) -> Catalog:
    restaurants = _read_rows(data_dir / "restaurants.json", Restaurant)
    dishes = _read_rows(data_dir / "dishes.json", Dish)

    menus: dict[str, list[Dish]] = {restaurant_id: [] for restaurant_id in restaurants}
    for dish in dishes.values():
        if dish.restaurant_id not in menus:
            raise CatalogError(
                f"dishes.json: {dish.id} belongs to unknown restaurant {dish.restaurant_id}"
            )
        menus[dish.restaurant_id].append(dish)

    centroids = {}
    for city in City:
        local = [r for r in restaurants.values() if r.city == city]
        if not local:
            raise CatalogError(f"restaurants.json: no restaurants in {city}")
        centroids[city] = (fmean(r.lat for r in local), fmean(r.lng for r in local))

    return Catalog(
        restaurants=restaurants,
        dishes=dishes,
        menus={restaurant_id: tuple(menu) for restaurant_id, menu in menus.items()},
        centroids=centroids,
    )
