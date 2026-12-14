"""
Diet and allergen tags for every food (issue #64).

The tags live in data/reference/food_dietary_tags.csv, one row per food, so
each one is a reviewable line in a diff. Rules for the table:

- diet is the most restrictive diet the food fits: vegan, vegetarian,
  pescatarian or omnivore.
- allergens use the UK's 14 major allergens (names below). When a tag is
  uncertain the food is tagged anyway, so it is excluded rather than offered;
  check_first lists the tags that were uncertain in the draft (or "diet").
- "may contain" counts as contains.
- Lines starting with # are notes (the review record) and are skipped.

Loading fails loudly if any food has no row, a row names an unknown food, or
a tag is not one of the known values. A missing or misspelt tag must never
silently mean "safe".
"""

import csv
import os
from dataclasses import dataclass

TAGS_RELATIVE_PATH = os.path.join("data", "reference", "food_dietary_tags.csv")

DIETS = ("vegan", "vegetarian", "pescatarian", "omnivore")

# The 14 allergens UK food law requires to be declared.
UK_ALLERGENS = (
    "celery",
    "cereals_containing_gluten",
    "crustaceans",
    "eggs",
    "fish",
    "lupin",
    "milk",
    "molluscs",
    "mustard",
    "peanuts",
    "sesame",
    "soya",
    "sulphites",
    "tree_nuts",
)


@dataclass(frozen=True)
class DietaryTags:
    diet: str
    allergens: frozenset
    check_first: frozenset


def _split(value: str) -> frozenset:
    return frozenset(v.strip() for v in value.split(";") if v.strip())


def load_dietary_tags(food_ids, path: str = None) -> dict:
    """Return {food_id: DietaryTags} for exactly the given foods."""
    if path is None:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(base_dir, TAGS_RELATIVE_PATH)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Dietary tags not found at {path}")

    tags = {}
    with open(path, newline="", encoding="utf-8") as fh:
        lines = [ln for ln in fh if not ln.startswith("#")]
        for line, row in enumerate(csv.DictReader(lines), start=2):
            fid = row["food_id"].strip()
            if fid in tags:
                raise ValueError(f"{path}:{line}: duplicate row for {fid}")
            diet = row["diet"].strip()
            if diet not in DIETS:
                raise ValueError(f"{path}:{line}: {fid} has unknown diet {diet!r}")
            allergens = _split(row["allergens"])
            unknown = allergens - set(UK_ALLERGENS)
            if unknown:
                raise ValueError(f"{path}:{line}: {fid} has unknown allergens {sorted(unknown)}")
            check_first = _split(row["check_first"])
            unknown = check_first - set(UK_ALLERGENS) - {"diet"}
            if unknown:
                raise ValueError(f"{path}:{line}: {fid} has unknown check_first {sorted(unknown)}")
            if check_first - {"diet"} - allergens:
                raise ValueError(f"{path}:{line}: {fid} lists an uncertain allergen it is not tagged with")
            tags[fid] = DietaryTags(diet, allergens, check_first)

    expected = {str(f) for f in food_ids}
    missing, extra = expected - set(tags), set(tags) - expected
    if missing or extra:
        raise ValueError(
            f"{path}: dietary tags must cover exactly the food catalogue; "
            f"missing {sorted(missing)}, unknown {sorted(extra)}"
        )
    return tags
