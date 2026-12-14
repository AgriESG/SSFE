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


# ---------------------------------------------------------------------------
# User restrictions
#
# The app sends its display labels. Each maps explicitly to tags or food ids;
# anything unrecognised is rejected by the API (422), so an allergy can never
# be silently ignored. Allergy values may also be the allergen names above.
# ---------------------------------------------------------------------------

# Foods each diet may be offered, by the food's own diet tag.
DIET_ALLOWS = {
    "vegan":       {"vegan"},
    "vegetarian":  {"vegan", "vegetarian"},
    "pescatarian": {"vegan", "vegetarian", "pescatarian"},
    "omnivore":    set(DIETS),
}

ALLERGY_LABELS = {
    "dairy":              {"milk"},
    "lactose intolerant": {"milk"},
    "gluten":             {"cereals_containing_gluten"},
    "nuts":               {"tree_nuts", "peanuts"},
    "soy":                {"soya"},
    "eggs":               {"eggs"},
    "shellfish":          {"crustaceans", "molluscs"},
    "fish":               {"fish"},
    **{a: {a} for a in UK_ALLERGENS},
}

# "Beans" means kidney and baked beans, not green beans. Builds up to 11 send
# "Beans"; build 12 sends the clarified label.
DISLIKE_LABELS = {
    "tofu":                        {"P13", "P14"},
    "mushrooms":                   {"V14"},
    "lentils":                     {"P15"},
    "broccoli":                    {"V05"},
    "spinach":                     {"V07"},
    "chickpeas":                   {"P16"},
    "beans":                       {"P17", "P18"},
    "beans (kidney, baked, etc.)": {"P17", "P18"},
    "oats":                        {"C05", "D14"},
}


@dataclass(frozen=True)
class Restrictions:
    diet: str = "omnivore"
    allergens: frozenset = frozenset()
    disliked_foods: frozenset = frozenset()

    @property
    def active(self) -> bool:
        return self.diet != "omnivore" or bool(self.allergens) or bool(self.disliked_foods)


def _key(label: str) -> str:
    return " ".join(label.split()).lower()


def restriction_errors(prefs: dict) -> list:
    """Problems with diet_type, allergies and dislikes in user_preferences."""
    errors = []
    diet = prefs.get("diet_type")
    if diet is not None and (not isinstance(diet, str) or diet not in DIETS):
        errors.append(f"user_preferences.diet_type must be one of {', '.join(DIETS)}")
    for field, known in (("allergies", ALLERGY_LABELS), ("dislikes", DISLIKE_LABELS)):
        values = prefs.get(field)
        if values is None:
            continue
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            errors.append(f"user_preferences.{field} must be a list of strings")
            continue
        unknown = [v for v in values if _key(v) not in known]
        if unknown:
            errors.append(f"user_preferences.{field} has unrecognised values: {', '.join(unknown)}")
    return errors


def parse_restrictions(prefs: dict) -> Restrictions:
    """Restrictions from validated user_preferences (see restriction_errors)."""
    allergens = set()
    for label in prefs.get("allergies") or []:
        allergens |= ALLERGY_LABELS[_key(label)]
    disliked = set()
    for label in prefs.get("dislikes") or []:
        disliked |= DISLIKE_LABELS[_key(label)]
    return Restrictions(
        diet=prefs.get("diet_type") or "omnivore",
        allergens=frozenset(allergens),
        disliked_foods=frozenset(disliked),
    )


def exclusion_reason(food_id: str, restrictions: Restrictions, tags: dict):
    """'diet', 'allergy' or 'dislike' if the food must not be offered, else None.
    A food with no tags is excluded: unknown is never treated as safe."""
    t = tags.get(str(food_id))
    if t is None:
        return "diet"
    if t.diet not in DIET_ALLOWS[restrictions.diet]:
        return "diet"
    if t.allergens & restrictions.allergens:
        return "allergy"
    if str(food_id) in restrictions.disliked_foods:
        return "dislike"
    return None
