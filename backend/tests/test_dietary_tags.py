"""
The diet and allergen table (issue #64): it covers every food exactly once,
uses only known diets and the UK's 14 allergens, and the loader refuses a
table that does not.
"""

import pytest

from api.main import get_data
from services.dietary import DIETS, UK_ALLERGENS, load_dietary_tags


@pytest.fixture(scope="module")
def tags():
    foods, _, _ = get_data()
    return load_dietary_tags(foods["food_id"])


def test_every_food_has_exactly_one_row(tags):
    foods, _, _ = get_data()
    assert set(tags) == set(foods["food_id"].astype(str))


def test_fourteen_uk_allergens():
    assert len(UK_ALLERGENS) == 14


def test_tags_use_known_values(tags):
    for t in tags.values():
        assert t.diet in DIETS
        assert t.allergens <= set(UK_ALLERGENS)


def test_animal_products_are_not_tagged_vegan(tags):
    for fid, t in tags.items():
        if {"milk", "eggs", "fish", "crustaceans", "molluscs"} & t.allergens:
            assert t.diet != "vegan", fid


def test_known_anchors(tags):
    # A few tags that must never regress, whatever else the review changes.
    assert tags["P09"].diet == "vegetarian" and "eggs" in tags["P09"].allergens
    assert tags["P12"].diet == "pescatarian" and "crustaceans" in tags["P12"].allergens
    assert tags["P01"].diet == "omnivore"
    assert "peanuts" in tags["P19"].allergens
    assert "tree_nuts" in tags["P22"].allergens
    assert "soya" in tags["P13"].allergens and tags["P13"].diet == "vegan"
    assert "cereals_containing_gluten" in tags["C05"].allergens
    assert "milk" in tags["D01"].allergens
    assert "celery" in tags["V18"].allergens
    assert tags["V20"].allergens == frozenset()  # butternut squash is not a nut


def _write(tmp_path, rows):
    path = tmp_path / "tags.csv"
    path.write_text("food_id,food_name,retailer_product_name,diet,allergens,check_first,notes\n"
                    + "\n".join(rows) + "\n")
    return str(path)


@pytest.mark.parametrize("rows, message", [
    (["X1,a,a,vegan,,,"], "missing"),
    (["X1,a,a,vegan,,,", "X2,b,b,vegan,,,", "X3,c,c,vegan,,,"], "unknown"),
    (["X1,a,a,carnivore,,,", "X2,b,b,vegan,,,"], "unknown diet"),
    (["X1,a,a,vegan,nuts,,", "X2,b,b,vegan,,,"], "unknown allergens"),
    (["X1,a,a,vegan,,milk,", "X2,b,b,vegan,,,"], "not tagged with"),
    (["X1,a,a,vegan,,,", "X1,a,a,vegan,,,"], "duplicate"),
])
def test_loader_rejects_bad_tables(tmp_path, rows, message):
    with pytest.raises(ValueError, match=message):
        load_dietary_tags(["X1", "X2"], _write(tmp_path, rows))


def test_table_records_its_review():
    from services.dietary import TAGS_RELATIVE_PATH
    from pathlib import Path
    first = (Path(__file__).resolve().parents[1] / TAGS_RELATIVE_PATH).read_text().splitlines()[0]
    assert first.startswith("# Reviewed by")
    assert "'may contain' treated as contains" in first


def test_reviewed_corrections(tags):
    for fid in ("D09", "D10", "D11", "D12", "D13"):
        assert tags[fid].diet == "vegetarian", fid
    for fid in ("C13", "C14"):
        assert "eggs" not in tags[fid].allergens
    for fid in ("P16", "P18"):
        assert "cereals_containing_gluten" not in tags[fid].allergens
    assert "cereals_containing_gluten" in tags["P15"].allergens  # lentils: may contain


def test_loader_skips_note_lines(tmp_path):
    path = tmp_path / "tags.csv"
    path.write_text("# a note\nfood_id,food_name,retailer_product_name,diet,allergens,check_first,notes\n"
                    "X1,a,a,vegan,,,\n")
    assert load_dietary_tags(["X1"], str(path))["X1"].diet == "vegan"
