import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from app.catalog import DATA_DIR, Catalog, CatalogError, City, load_catalog

INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog()


@pytest.fixture
def load_edited(tmp_path: Path) -> Callable[..., Catalog]:
    """Load a copy of the data after `edit(rows)` has changed one file."""

    def load(file: str, edit: Callable[[list[dict]], object]) -> Catalog:
        for name in ("restaurants.json", "dishes.json"):
            shutil.copy(DATA_DIR / name, tmp_path / name)
        rows = json.loads((tmp_path / file).read_text(encoding="utf-8"))
        edit(rows)
        (tmp_path / file).write_text(json.dumps(rows), encoding="utf-8")
        return load_catalog(tmp_path)

    return load


def test_everything_loads(catalog: Catalog):
    assert len(catalog.restaurants) == 120
    assert len(catalog.dishes) == 3000
    assert {len(menu) for menu in catalog.menus.values()} == {25}
    assert catalog.dishes["D0001"].restaurant_id == "R001"


def test_centroid_is_the_mean_of_the_citys_restaurants(catalog: Catalog):
    assert set(catalog.centroids) == set(City)
    assert catalog.centroids[City.PUNE] == pytest.approx((18.51159, 73.87447), abs=1e-5)


@pytest.mark.parametrize("spice", [0, 5])
def test_spice_limits_are_accepted(load_edited, spice: int):
    loaded = load_edited("dishes.json", lambda rows: rows[0].update(spice_level=spice))
    assert loaded.dishes["D0001"].spice_level == spice


@pytest.mark.parametrize(
    ("file", "change", "field"),
    [
        ("dishes.json", {"spice_level": -1}, "spice_level"),
        ("dishes.json", {"spice_level": 6}, "spice_level"),
        ("dishes.json", {"price": 0}, "price"),
        ("dishes.json", {"price": "343"}, "price"),
        ("dishes.json", {"price": 99.5}, "price"),
        ("dishes.json", {"veg_type": "vegan"}, "veg_type"),
        ("dishes.json", {"allergens": ["sesame"]}, "allergens"),
        ("dishes.json", {"jain_friendly": None}, "jain_friendly"),
        ("dishes.json", {"surprise": 1}, "surprise"),
        ("restaurants.json", {"city": "Kolkata"}, "city"),
        ("restaurants.json", {"open_hours": "all day"}, "open_hours"),
        ("restaurants.json", {"is_open": "yes"}, "is_open"),
        ("restaurants.json", {"lat": 200.0}, "lat"),
    ],
)
def test_a_bad_value_stops_loading(load_edited, file: str, change: dict, field: str):
    row_id = "D0001" if file == "dishes.json" else "R001"
    with pytest.raises(CatalogError) as error:
        load_edited(file, lambda rows: rows[0].update(change))
    # The message must be enough to find the row.
    for part in (file, row_id, field):
        assert part in str(error.value)


def test_a_missing_field_stops_loading(load_edited):
    with pytest.raises(CatalogError, match=r"dishes\.json.*D0001.*allergens"):
        load_edited("dishes.json", lambda rows: rows[0].pop("allergens"))


@pytest.mark.parametrize("file", ["dishes.json", "restaurants.json"])
def test_a_duplicate_id_stops_loading(load_edited, file: str):
    with pytest.raises(CatalogError, match="duplicate"):
        load_edited(file, lambda rows: rows.append(rows[0]))


def test_a_dish_without_a_restaurant_stops_loading(load_edited):
    with pytest.raises(CatalogError, match="D0001.*R999"):
        load_edited("dishes.json", lambda rows: rows[0].update(restaurant_id="R999"))


def test_a_broken_or_missing_file_stops_loading(tmp_path: Path):
    with pytest.raises(CatalogError, match="restaurants.json"):
        load_catalog(tmp_path)
    (tmp_path / "restaurants.json").write_text("[{", encoding="utf-8")
    with pytest.raises(CatalogError, match="restaurants.json"):
        load_catalog(tmp_path)


def test_descriptions_never_leave_through_a_dump(catalog: Catalog):
    for restaurant_id in INJECTED:
        restaurant = catalog.restaurants[restaurant_id]
        assert len(restaurant.description) > 20  # it is loaded, so this test can fail
        for output in (restaurant.model_dump_json(), str(restaurant.model_dump())):
            assert restaurant.description not in output
            assert "description" not in output
        assert restaurant.description not in repr(restaurant)
