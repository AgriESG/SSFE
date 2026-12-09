"""
Data loading (issue #16): every workbook loads with the structure the code
relies on. Validation workbooks are only read, never written.
"""

from pathlib import Path

import pandas as pd
import pytest

from engines import supply_pressure as sp
from engines.feed_cost_pressure import SOYAMEAL_COLUMN, load_feed_series
from services.data_loader import load_food_data

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="module")
def food_data():
    return load_food_data()


def test_food_catalogue(food_data):
    foods, _, _ = food_data
    required = {"food_id", "Food_name", "Category", "Role", "Calories", "Protein", "Fibre",
                "Carbon", "Water", "Land", "supply_category"}
    assert required <= set(foods.columns)
    assert len(foods) == 113
    assert foods["food_id"].is_unique
    assert foods[["Carbon", "Water", "Land", "Protein", "Fibre"]].notna().all().all()


def test_substitutions_reference_known_foods(food_data):
    foods, subs, _ = food_data
    assert {"food_id", "substitute_food_id", "swap_realism"} <= set(subs.columns)
    known = set(foods["food_id"])
    assert set(subs["food_id"]) <= known
    assert set(subs["substitute_food_id"].astype(str)) <= known


def test_retailer_prices(food_data):
    foods, _, prices = food_data
    cols = ["aldi_price_per_kg", "asda_price_per_kg", "tesco_price_per_kg"]
    assert set(cols) <= set(prices.columns)
    assert set(prices["food_id"]) == set(foods["food_id"])
    values = prices[cols].stack()
    assert (values >= 0).all()


def test_supply_demand_balance_sheets():
    sheets = sp.load_supply_demand()
    assert {"Wheat", "Barley", "Oats"} <= set(sheets)
    for grain, raw in sheets.items():
        balance, _ = sp.extract_balance_sheet(raw)
        assert len(balance["stock_to_use"].dropna()) >= 3, grain


def test_animal_feed_production():
    feed = sp.load_animal_feed()
    assert isinstance(feed, pd.DataFrame) and not feed.empty


def test_supply_pressure_index():
    index = sp.get_supply_pressure_index()
    assert set(index["grain_pressure"]) == {"Wheat", "Barley", "Oats"}
    assert all(0 <= v <= 1 for v in index["grain_pressure"].values())
    assert all(0 <= v <= 1 for v in index["food_category_pressure"].values())
    assert index["data_vintage"]


def test_live_feed_prices():
    series = load_feed_series(str(DATA / "live" / "UK_feed_ingredient_prices.xlsx"))
    assert series is not None and len(series) >= 14
    assert series.index.is_monotonic_increasing
    assert (series > 0).all()


@pytest.mark.parametrize("name", [
    "UK_feed_ingredient_prices.xlsx", "All_historic_pig_data.xlsx",
    "Supermarket_red_meat_prices.xlsx", "Weekly_deadweight_cattle_prices.xlsx",
])
def test_frozen_validation_workbooks_open(name):
    path = DATA / "validation" / name
    sheets = pd.ExcelFile(path).sheet_names
    assert sheets, name


def test_frozen_feed_workbook_has_the_backtest_series():
    series = load_feed_series(str(DATA / "validation" / "UK_feed_ingredient_prices.xlsx"))
    assert series is not None and len(series) > 400  # Jan 2015 onwards, weekly
    assert SOYAMEAL_COLUMN
