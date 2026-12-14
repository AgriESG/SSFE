"""
AgriESG — FastAPI Backend
Food Optimisation Engine API
Version: 0.3.8

WHAT CHANGED FROM 0.3.5:
--------------------------
crop_provenance now matches directly-eaten foods to their own grain by name
instead of through the category blend.

  The blend was reporting "Wheat: your Oats (rolled)". Rolled oats sit in the
  cereals category, whose mapping is Wheat 0.50 / Oats 0.40 / Barley 0.10, and
  wheat's share cleared the naming threshold. That blend is correct for
  PRESSURE — a generic cereal product does draw on all three — but wrong for
  PROVENANCE, because a specific food traces to a specific grain. Bread is
  wheat. Rolled oats are oats.

  The feed side keeps the blend, and should: a chicken genuinely eats a mixed
  ration, so naming both wheat and barley behind it is accurate.

  Foods whose grain is not one of the three tracked cereals (rice, maize) are
  left out of the direct lists rather than being assigned one.

WHAT CHANGED FROM 0.3.4:
--------------------------
supply_exposure replaced by crop_provenance.

  supply_exposure ranked the user's categories by pressure, which produced
  circular statements: "bread is the tightest category in your basket, and
  your bread depends on it". The category IS the food type, so naming it says
  nothing. Worse, it manufactured a ranking out of readings that were all
  comfortable — wheat at the 49th percentile of its own history is sitting on
  its median, and calling that "tightest" is true but misleading.

  crop_provenance traces the other direction: which UK crops the basket rests
  on, separating direct consumption from animal feed. Almost nobody buying
  chicken thinks of it as a wheat product, and FOOD_CATEGORY_WEIGHTS already
  encodes that poultry feed is ~60% wheat and beef feed ~30% barley. That is
  the genuinely non-obvious farm-to-shelf link, and unlike a pressure ranking
  it is interesting on an ordinary season when nothing is tight.

  Still not a forecast. The validated lead-lag work covers protein feed to pig
  farm-gate (20-26 weeks) and farm-gate to retail (6-10 weeks). Nothing links
  cereal balance-sheet stocks to shelf prices at any horizon.

WHAT CHANGED FROM 0.3.3:
--------------------------

WHAT CHANGED FROM 0.3.2:
--------------------------
Substitutions now carry real physical units alongside the score deltas.

  env_delta and cost_delta are 0-100 normalised scores, which is what the
  optimiser ranks on. The app was rendering them with "kg CO2" and "£"
  labels, so a swap reported as "-58.9 kg CO2" was actually 58.9
  environment POINTS, and "-£36.95" was 36.95 cost points. The numbers were
  right; the units were fiction.

  carbon_delta_kg_per_kg and cost_delta_gbp_per_kg are added, computed from
  the Carbon column and best_price_per_kg. Per kilogram of product, because
  that is the basis on which two foods are comparable and it does not depend
  on how much of either the shopper buys.

WHAT CHANGED FROM 0.3.1:
--------------------------
1. Supply category is now read from a curated supply_category column in
   Foods_Master instead of being derived from the coarse Category column.

   The old derivation routed every Protein row to poultry and every Staple,
   Fruit and Vegetable row to cereals. Because substitutions are
   role-preserving, both sides of a swap always resolved to the same category,
   supply stability had zero variance within any choice set, and its 0.15
   weight acted on a constant. The beef, pork and eggs series were also
   unreachable. Classification now lives next to the food it describes, where
   it can be reviewed.

2. Feed cost pressure added as a second, faster-moving component, from AHDB
   weekly feed ingredient prices. Validated for PORK ONLY — see
   data/validation/feed_lead_lag.md. Returns null for every other category
   rather than a plausible-looking default.

WHAT CHANGED FROM 0.3.0:
--------------------------
Rationale generation is now supply-aware.

  Previously the rationale sentence was built only from cost, nutrition
  and environment deltas. supply_stability was computed and returned in
  the response but never referenced in the text, so no individual
  recommendation ever attributed itself to the Supply Pressure Index
  even when the index had influenced the ranking.

  The generator now:
    - appends a supply clause when the substitute's category sits under
      genuinely less supply pressure than the original's, printing both
      figures so they can be reconciled against supply_stability in the
      same response
    - suppresses that clause when either category sits on the neutral
      0.500 default, which indicates no published free stock series
      rather than a measured mid-range reading
    - names trade-offs, since Pareto optimality means undominated rather
      than better on every objective
    - applies a consistent >= 2 pt threshold across all three score
      dimensions (nutrition previously used > 0, which surfaced
      "better nutrition (+1 pts)" on essentially flat swaps)

WHAT CHANGED FROM 0.2.0:
--------------------------
The /optimise-basket endpoint runs a three-stage pipeline:

  Stage 1 — Behavioural Realism Filter
  Removes substitution candidates that are behaviourally unrealistic
  based on taste, texture, flavour intensity, prep type, prep time,
  prep complexity, and meal context similarity.

  Stage 2 — Supply Pressure Index
  Attaches a supply stability score to each candidate derived from
  AHDB UK cereal balance sheet data. Measures how tight upstream supply
  is relative to its own history; it is not a retail price forecast.

  Stage 3 — Pareto Optimisation Engine
  Filters candidates to the Pareto-efficient frontier across four
  objectives (cost, nutrition, environment, supply stability) and
  ranks by user preference alignment.

  This replaces the previous single-objective greedy selection.
  API response format is backward compatible — all existing fields
  are preserved, new fields are added alongside them.
"""

import math
import os
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import json
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from typing import Annotated, Optional

from services.data_loader import load_food_data
from services.food_resolver import FoodResolver
from services.dietary import (
    exclusion_reason, load_dietary_tags, parse_restrictions, restriction_errors,
)
from api import schemas
from engines.supply_pressure import (
    get_supply_pressure_index,
    FOOD_CATEGORY_WEIGHTS,
)
from engines.pareto_optimiser import optimise_substitutions
from engines.behavioural_realism import filter_by_realism
from engines.feed_cost_pressure import (
    current_feed_pressure,
    describe_pressure,
    load_feed_series,
    VALIDATED_CATEGORIES as FEED_VALIDATED_CATEGORIES,
)
from api.metrics import RequestCounterMiddleware, record, router as metrics_router

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

app = FastAPI(
    title="AgriESG Food Optimisation API",
    description="Multi-objective food basket optimisation: cost, nutrition, environment, supply stability.",
    version="0.3.8",
)

# CORS (issue #8). Only browsers enforce CORS; the iOS/Android app, Swagger
# (/docs, same origin) and server-to-server callers are unaffected. No web
# front end calls this API, so the default allowlist is empty: browsers on
# other origins are refused. To allow one (e.g. Flutter web on localhost
# while developing), set CORS_ALLOWED_ORIGINS to a comma-separated list.
def parse_origins(value: str) -> list[str]:
    """'https://a.example, http://localhost:5000/' -> ['https://a.example', 'http://localhost:5000']"""
    return [o.strip().rstrip("/") for o in value.split(",") if o.strip()]


CORS_ALLOWED_ORIGINS = parse_origins(os.getenv("CORS_ALLOWED_ORIGINS", ""))
if CORS_ALLOWED_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ALLOWED_ORIGINS,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
app.add_middleware(RequestCounterMiddleware)


@app.middleware("http")
async def limit_body_size(request, call_next):
    """Reject oversized bodies before they are read or parsed (issue #7)."""
    length = request.headers.get("content-length")
    if length is not None and length.isdigit() and int(length) > MAX_BODY_BYTES:
        return JSONResponse(
            status_code=422,
            content={"detail": f"Request body too large: the limit is {MAX_BODY_BYTES} bytes."},
        )
    return await call_next(request)
app.include_router(metrics_router)

# ---------------------------------------------------------------------------
# Role normalisation
# Collapses inconsistent Role column values into functional roles
# ---------------------------------------------------------------------------

ROLE_MAP = {
    "protein": "protein", "main protein": "protein", "protein / snack": "protein",
    "oily fish": "protein", "white fish": "protein",
    "carbohydrate": "carb", "breakfast base": "carb",
    "drink / base": "dairy", "milk substitute": "dairy_alt",
    "snack / base": "snack", "snack / spread": "snack", "snack": "snack",
    "tropical": "fruit", "berry": "fruit", "citrus": "fruit",
    "stone fruit": "fruit", "pome": "fruit", "melon": "fruit", "fresh": "fruit",
    "cruciferous": "vegetable", "leafy green": "vegetable", "root": "vegetable",
    "fruiting": "vegetable", "legume": "vegetable", "squash": "vegetable",
    "bulb": "vegetable", "fungi": "vegetable", "stalk": "vegetable", "spear": "vegetable",
    "drink": "drink",
}

# Swap realism scale from Ifeanyi's dataset
# 3 = high realism (natural swap most users would accept)
# 2 = medium realism (plausible for some users)
# 1 = low realism (stretch swap, unlikely for most users)
# Only swaps with realism >= MIN_SWAP_REALISM are used
MIN_SWAP_REALISM = 1

# ---------------------------------------------------------------------------
# Rationale generation thresholds
# ---------------------------------------------------------------------------

# Score movements smaller than this are rounding, not movement. Applied
# uniformly across env, cost and nutrition so no single dimension can claim
# a benefit at a magnitude the others would ignore.
SCORE_CLAIM_THRESHOLD = 2.0

# A supply stability gain must clear this before the rationale claims one.
SUPPLY_CLAIM_THRESHOLD = 0.05

# The Supply Pressure Index returns exactly 0.500 for commodities with no
# free stock series published in the AHDB balance sheets. That value marks
# absent data, not a measured neutral reading, and must never be presented
# as evidence of a supply benefit.
NEUTRAL_PRESSURE = 0.5
NEUTRAL_EPSILON = 1e-3

# Tolerance when reconciling a locally derived stability figure against the
# supply_stability value returned by the optimiser.
SUPPLY_RECONCILE_TOLERANCE = 0.02

# Appended to the rationale when either food in a swap has no retailer price,
# so cost was left out of that swap's comparison (issue #58).
PRICE_UNAVAILABLE_NOTE = "Price unavailable, so cost was not compared."


def normalise_role(raw: str) -> str:
    return ROLE_MAP.get(str(raw).strip().lower(), "other")


# ---------------------------------------------------------------------------
# Food category mapping for supply pressure
#
# Read from the curated supply_category column in Foods_Master. Classification
# is a judgement about each food, so it lives in the dataset next to the food
# it describes rather than in a lookup table here, where it could not be
# reviewed alongside the data.
#
# Values in use: poultry, pork, beef, dairy, bread, cereals, eggs, unmapped.
# ---------------------------------------------------------------------------

UNMAPPED_SUPPLY_CATEGORY = "unmapped"


def get_supply_category(food_row: pd.Series) -> str:
    """
    Read a food's supply pressure category from the dataset.

    Falls back to unmapped when the column is absent or blank, so a food with
    no classification yields no supply signal rather than being silently
    assigned one.
    """
    val = food_row.get("supply_category")
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return UNMAPPED_SUPPLY_CATEGORY
    text = str(val).strip()
    return text or UNMAPPED_SUPPLY_CATEGORY


# ---------------------------------------------------------------------------
# Dataset — loaded once at startup
# ---------------------------------------------------------------------------

_foods: pd.DataFrame = None
_subs: pd.DataFrame = None
_prices: pd.DataFrame = None
_score_bounds: dict = {}
_food_lookup: dict = {}
_supply_pressure: dict = {}
_feed_series = None
_resolver: Optional[FoodResolver] = None
_dietary_tags: dict = {}


def get_data():
    global _foods, _subs, _prices, _score_bounds, _food_lookup, _supply_pressure, _feed_series, _resolver
    global _dietary_tags

    if _foods is None:
        _foods, _subs, _prices = load_food_data()

        _foods["role_norm"] = _foods["Role"].apply(normalise_role)
        _foods["name_lower"] = _foods["Food_name"].str.strip().str.lower()
        _resolver = FoodResolver(list(zip(_foods["food_id"], _foods["Food_name"])))
        # Diet and allergen tags (issue #64). Raises if any food is untagged.
        _dietary_tags = load_dietary_tags(_foods["food_id"])

        # Best price per kg: Aldi -> ASDA -> Tesco
        # A 0 in a retailer column means "no price at that retailer", not
        # "free", so it must not stop the fallback to the next retailer.
        # Nine foods have 0 at Aldi but real ASDA and Tesco prices.
        for col in ("aldi_price_per_kg", "asda_price_per_kg", "tesco_price_per_kg"):
            _prices.loc[_prices[col] <= 0, col] = np.nan
        _prices["best_price_per_kg"] = (
            _prices["aldi_price_per_kg"]
            .fillna(_prices["asda_price_per_kg"])
            .fillna(_prices["tesco_price_per_kg"])
        )
        # Foods with no retailer price stay NaN (reported as null), never 0.0.
        # The dataset also records some missing prices as 0, so a non-positive
        # best price is treated as missing too. Applied after the retailer
        # fallback, so which retailer's price is chosen does not change.
        _prices.loc[_prices["best_price_per_kg"] <= 0, "best_price_per_kg"] = np.nan

        # Score normalisation bounds
        # Note: column is 'Carbon' in updated dataset (was 'Carbon_footprint')
        _score_bounds = {
            "carbon":  (_foods["Carbon"].min(),  _foods["Carbon"].max()),
            "water":   (_foods["Water"].min(),   _foods["Water"].max()),
            "land":    (_foods["Land"].min(),    _foods["Land"].max()),
            "protein": (_foods["Protein"].min(), _foods["Protein"].max()),
            "fibre":   (_foods["Fibre"].min(),   _foods["Fibre"].max()),
            # Lower bound fixed at 0.0. Missing prices used to be filled with
            # 0.0, which made 0.0 the minimum; fixing it here keeps every cost
            # score identical now that missing prices are left empty.
            "price":   (0.0, _prices["best_price_per_kg"].max()),
        }

        # Build food lookup dict for realism filter
        # Keys are food_id, values are full food dicts including behavioural fields
        for _, row in _foods.iterrows():
            fid = str(row["food_id"])
            _food_lookup[fid] = {
                "food_id":          fid,
                "name":             str(row["Food_name"]),
                "role":             str(row["role_norm"]),
                "category":         str(row.get("Category", "")),
                "food_category":    get_supply_category(row),
                # Behavioural fields for realism filter
                "taste_profile":    row.get("taste_profile"),
                "texture_profile":  row.get("texture_profile"),
                "flavour_intensity": row.get("flavour_intensity"),
                "prep_type":        row.get("prep_type"),
                "prep_time_minutes": row.get("prep_time_minutes"),
                "prep_complexity":  row.get("prep_complexity"),
                "meal_context":     row.get("meal_context"),
            }

        # Load supply pressure index at startup
        # Cached for session — refreshed on restart
        try:
            _supply_pressure = get_supply_pressure_index()
        except Exception as e:
            print(f"[WARNING] Supply pressure index failed to load: {e}")
            _supply_pressure = {}

        # Weekly feed prices for the feed cost pressure component. Optional:
        # a missing file degrades that one signal rather than the endpoint.
        _feed_series = load_feed_series()
        if _feed_series is None:
            print("[WARNING] Feed price series unavailable, feed cost pressure disabled")

    return _foods, _subs, _prices


# ---------------------------------------------------------------------------
# JSON safety — replace NaN/Inf with 0.0
# ---------------------------------------------------------------------------

def sanitise(val):
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return 0.0
    return val


# ---------------------------------------------------------------------------
# Supply stability helpers
#
# Both the rationale generator and any future consumer need one shared
# definition of "how stable is this category", so it lives here rather than
# being derived inline at the call site.
# ---------------------------------------------------------------------------

def category_stability(category: Optional[str]) -> Optional[float]:
    """
    Stability of a food category, derived from its supply pressure.

    Returns None when the category is unknown, or when its pressure sits on
    the neutral 0.500 default. That default marks a commodity with no free
    stock series in the AHDB balance sheets, so it carries no information
    about supply conditions and must not be read as a mid-range measurement.
    """
    if not category:
        return None
    cat_pressure = _supply_pressure.get("food_category_pressure", {})
    p = cat_pressure.get(category)
    if p is None:
        return None
    try:
        p = float(p)
    except (TypeError, ValueError):
        return None
    if abs(p - NEUTRAL_PRESSURE) < NEUTRAL_EPSILON:
        return None
    return round(1.0 - p, 3)


def build_supply_clause(
    orig_category: Optional[str],
    sub_category: Optional[str],
    sub_stability: Optional[float],
) -> Optional[str]:
    """
    Build the supply clause for a rationale sentence, or None if no honest
    claim can be made.

    The clause is emitted only when all of the following hold:
      - both categories have real (non-default) pressure readings
      - the substitute's stability reconciles with the supply_stability
        value returned by the optimiser, so the two numbers a reader can
        see in the same API response agree with each other
      - the stability gain clears SUPPLY_CLAIM_THRESHOLD

    The reconciliation check exists because this function derives stability
    as 1 - pressure. If the optimiser ever derives it differently, printing
    a figure here that contradicts the response field would be worse than
    printing nothing, so the clause is suppressed instead.
    """
    if sub_stability is None:
        return None

    orig_stability = category_stability(orig_category)
    if orig_stability is None:
        return None

    expected = category_stability(sub_category)
    if expected is None:
        return None

    if abs(expected - float(sub_stability)) > SUPPLY_RECONCILE_TOLERANCE:
        return None

    gain = float(sub_stability) - orig_stability
    if gain < SUPPLY_CLAIM_THRESHOLD:
        return None

    return (
        f"steadier UK supply ({float(sub_stability):.2f} vs {orig_stability:.2f})"
    )


def build_rationale(
    env_d: float,
    cost_d: float,
    nut_d: float,
    supply_clause: Optional[str],
    prices_known: bool = True,
) -> str:
    """
    Compose the human-readable rationale.

    Benefits and trade-offs are both reported. A Pareto-optimal swap is
    undominated, not better on every objective, so a recommendation can
    legitimately give ground on one dimension. Stating that is what
    separates a recommendation from a sales pitch, and it is checkable
    against the delta fields in the same response.
    """
    # Signs follow the delta fields: positive is an improvement on that
    # dimension, negative a trade-off, so each figure reconciles directly.
    #
    # When either food has no retailer price, cost was not compared (the
    # optimiser leaves it out for that pair) and the rationale says so.
    if not prices_known:
        cost_d = 0.0
    parts = []
    if env_d >= SCORE_CLAIM_THRESHOLD:
        parts.append(f"lower environmental impact (+{env_d:.0f} pts)")
    if cost_d >= SCORE_CLAIM_THRESHOLD:
        parts.append(f"cheaper (+{cost_d:.0f} cost pts)")
    if nut_d >= SCORE_CLAIM_THRESHOLD:
        parts.append(f"better nutrition (+{nut_d:.0f} pts)")
    if supply_clause:
        parts.append(supply_clause)

    tradeoffs = []
    if env_d <= -SCORE_CLAIM_THRESHOLD:
        tradeoffs.append(f"higher carbon (-{abs(env_d):.0f} pts)")
    if cost_d <= -SCORE_CLAIM_THRESHOLD:
        tradeoffs.append(f"pricier (-{abs(cost_d):.0f} cost pts)")
    if nut_d <= -SCORE_CLAIM_THRESHOLD:
        tradeoffs.append(f"less nutrient dense ({nut_d:.0f} pts)")

    if parts:
        rationale = "Swap for " + ", ".join(parts) + "."
        if tradeoffs:
            rationale += " Trade-off: " + ", ".join(tradeoffs) + "."
    elif tradeoffs:
        rationale = "Ranked on balance despite " + ", ".join(tradeoffs) + "."
    else:
        rationale = "Marginal combined improvement."

    if not prices_known:
        rationale += " " + PRICE_UNAVAILABLE_NOTE
    return rationale


# ---------------------------------------------------------------------------
# Scoring helpers
# ---------------------------------------------------------------------------

def _norm(val, vmin, vmax) -> float:
    if vmax == vmin:
        return 50.0
    return float(np.clip((val - vmin) / (vmax - vmin) * 100, 0, 100))


def score_food_row(food_row: pd.Series, price_per_kg: Optional[float]) -> dict:
    b = _score_bounds
    env = round(
        _norm(food_row["Carbon"],  *b["carbon"])  * 0.5 +
        _norm(food_row["Water"],   *b["water"])   * 0.3 +
        _norm(food_row["Land"],    *b["land"])    * 0.2, 2
    )
    nutrition = round(
        _norm(food_row["Protein"], *b["protein"]) * 0.6 +
        _norm(food_row["Fibre"],   *b["fibre"])   * 0.4, 2
    )
    cost = round(_norm(price_per_kg, *b["price"]), 2) if price_per_kg else 50.0
    return {
        "env":       sanitise(env),
        "nutrition": sanitise(nutrition),
        "cost":      sanitise(cost),
    }


# The app sends Dart enum names; the optimiser expects its own keys (issue #41).
# Only exact equivalents are translated. The optimiser has no carbohydrate
# measure, and fibre already counts in the nutrition score, so lowCarb and
# highFibre have no honest equivalent and rank as "balanced". The app stopped
# offering both from build 12 (issue #55); the aliases stay so builds up to 11,
# which can still send them, keep working.
NUTRITION_GOAL_ALIASES = {
    "highProtein": "high_protein",
    "lowCarb": "balanced",
    "highFibre": "balanced",
}


def normalise_preferences(prefs: dict) -> dict:
    """Translate app preference values to the optimiser's keys."""
    out = dict(prefs)
    goal = out.get("nutrition_goal")
    if goal in NUTRITION_GOAL_ALIASES:
        out["nutrition_goal"] = NUTRITION_GOAL_ALIASES[goal]
    return out


def _no_foods_response(unmatched: list[dict]) -> JSONResponse:
    """404 when nothing in the basket resolved. `detail` stays a plain string
    for existing clients; `unmatched` carries the did-you-mean lists."""
    return JSONResponse(
        status_code=404,
        content={"detail": "No valid foods found in basket", "unmatched": unmatched},
    )


def get_food_by_id(food_id: str):
    foods, _, prices = get_data()
    row = foods[foods["food_id"] == food_id]
    if row.empty:
        return None, None
    row = row.iloc[0]
    p_row = prices[prices["food_id"] == food_id]
    price = None
    if not p_row.empty and pd.notna(p_row["best_price_per_kg"].iloc[0]):
        price = float(p_row["best_price_per_kg"].iloc[0])
    return row, price


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

# Input limits (issue #7). Generous for real use: the whole catalogue is 113
# foods, the longest name is under 60 characters, and the app's preferences
# are a few hundred bytes. Anything larger is rejected with 422.
MAX_BASKET_ITEMS = 150
MAX_ITEM_LENGTH = 100
MAX_QUERY_LENGTH = 100
MAX_PREFERENCES_BYTES = 4096
STRING_PREFERENCE_KEYS = ("budget_preference", "sustainability_priority", "nutrition_goal")
MAX_BODY_BYTES = 64 * 1024
FOOD_ID_PATTERN = r"^[A-Za-z]{1,3}[0-9]{1,4}$"

BasketEntry = Annotated[str, StringConstraints(max_length=MAX_ITEM_LENGTH)]


class BasketRequest(BaseModel):
    basket: list[BasketEntry] = Field(
        ..., max_length=MAX_BASKET_ITEMS,
        description=f"Food IDs or names, e.g. ['P01', 'D04']. At most {MAX_BASKET_ITEMS} "
                    f"items of up to {MAX_ITEM_LENGTH} characters each.",
    )
    user_preferences: Optional[dict] = Field(
        None, description=f"Onboarding preferences; at most {MAX_PREFERENCES_BYTES} bytes as JSON.",
    )

    @field_validator("user_preferences")
    @classmethod
    def _bounded_preferences(cls, v):
        if v is not None and len(json.dumps(v)) > MAX_PREFERENCES_BYTES:
            raise ValueError(f"user_preferences must be at most {MAX_PREFERENCES_BYTES} bytes as JSON")
        # The optimiser looks these up in its weight tables. A list or object
        # raised TypeError (a 500), and any other non-string was silently
        # replaced by the default (issue #56). Other keys the app sends, such
        # as the allergies list, are not used for weighting and pass through.
        for key in STRING_PREFERENCE_KEYS:
            if v is not None and key in v and not isinstance(v[key], str):
                raise ValueError(
                    f"user_preferences.{key} must be a string, got {type(v[key]).__name__}"
                )
        # Diet, allergies and dislikes filter swaps (issue #64). An unknown
        # value is rejected rather than ignored, so no allergy is dropped.
        if v is not None:
            errors = restriction_errors(v)
            if errors:
                raise ValueError("; ".join(errors))
        return v


class FoodSearchRequest(BaseModel):
    query: str = Field(..., max_length=MAX_QUERY_LENGTH)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

# Documented error responses (issue #6). 422 is added by FastAPI for every
# endpoint that takes input; 400 and 404 are listed where the code raises them.
_FOOD_404 = {404: {"model": schemas.ErrorResponse, "description": "No food has this ID."}}
_BASKET_ERRORS = {
    400: {"model": schemas.ErrorResponse, "description": "The basket is empty."},
    404: {
        "model": schemas.BasketNotFoundResponse,
        "description": "Nothing in the basket matched a food. `unmatched` lists each input "
                       "with the reason (ambiguous or unknown) and did-you-mean suggestions.",
    },
}


@app.get("/", response_model=schemas.RootResponse)
def root():
    return {"message": "AgriESG Food Optimisation API", "version": "0.3.8"}


@app.get("/health", response_model=schemas.HealthResponse)
def health():
    """Liveness: the process is up. Does not touch the datasets."""
    return {"status": "ok"}


@app.get(
    "/ready",
    response_model=schemas.ReadinessResponse,
    responses={503: {"model": schemas.ReadinessResponse,
                     "description": "A required dataset did not load; `checks` says which."}},
)
def ready():
    """
    Readiness: the datasets load and can be scored, plus how fresh they are.
    200 when ready, 503 when a required dataset is missing. A stale feed price
    is reported in `freshness` but does not make the service unready: the
    feed signal is display only and says itself when it is stale.
    """
    checks = {}
    try:
        foods, _, prices = get_data()
        checks["food_catalogue"] = {"ok": len(foods) > 0, "detail": f"{len(foods)} foods"}
        checks["retailer_prices"] = {"ok": len(prices) > 0, "detail": f"{len(prices)} rows"}
    except Exception as exc:
        checks["food_catalogue"] = {"ok": False, "detail": type(exc).__name__}
        return JSONResponse(status_code=503, content={"ready": False, "checks": checks})

    grains = (_supply_pressure or {}).get("grain_pressure") or {}
    checks["supply_balance_sheets"] = {"ok": bool(grains), "detail": f"{len(grains)} grains"}
    feed = current_feed_pressure(_feed_series, "pork") if _feed_series is not None else None
    # Optional: without it only the Price Outlook signal is unavailable.
    checks["feed_prices"] = {"ok": feed is not None, "detail": None if feed else "unavailable"}

    body = {
        "ready": checks["food_catalogue"]["ok"] and checks["retailer_prices"]["ok"]
                 and checks["supply_balance_sheets"]["ok"],
        "checks": checks,
        "freshness": {
            "feed_prices": {k: feed.get(k) for k in ("as_of", "days_old", "stale")} if feed else {},
            "supply_balance_sheets_vintage": (_supply_pressure or {}).get("data_vintage"),
        },
    }
    if not body["ready"]:
        return JSONResponse(status_code=503, content=body)
    return body


@app.get("/foods", response_model=schemas.FoodListResponse)
def list_foods():
    foods, _, _ = get_data()
    out = foods[["food_id", "Food_name", "Category", "role_norm"]].copy()
    out.columns = ["food_id", "food_name", "category", "role"]
    return {"foods": out.to_dict(orient="records"), "total": len(out)}


@app.get("/foods/{food_id}", response_model=schemas.FoodDetailResponse, responses=_FOOD_404)
def get_food(food_id: str):
    row, price = get_food_by_id(food_id.upper())
    if row is None:
        raise HTTPException(status_code=404, detail=f"Food '{food_id}' not found")
    scores = score_food_row(row, price)
    return {
        "food_id":      str(row["food_id"]),
        "food_name":    str(row["Food_name"]),
        "role":         str(row["role_norm"]),
        "nutrition": {
            "calories":   float(row["Calories"]),
            "protein_g":  float(row["Protein"]),
            "fibre_g":    float(row["Fibre"]),
        },
        "environmental": {
            "carbon_kg_co2e": float(row["Carbon"]),
            "water_litres":   float(row["Water"]),
            "land_m2":        float(row["Land"]),
        },
        "price_per_kg_gbp": price,
        "price_available":  price is not None,
        "scores": scores,
    }


@app.post("/calculate-impact", response_model=schemas.CalculateImpactResponse, responses=_BASKET_ERRORS)
def calculate_impact(request: BasketRequest):
    if not request.basket:
        raise HTTPException(status_code=400, detail="Basket cannot be empty")

    get_data()
    resolved, unmatched = _resolver.resolve(request.basket)
    if not resolved:
        return _no_foods_response(unmatched)
    items = []

    for r in resolved:
        fid = r["food_id"]
        row, price = get_food_by_id(fid)
        if row is None:
            continue
        scores = score_food_row(row, price)
        items.append({
            "food_id":    str(fid),
            "food_name":  str(row["Food_name"]),
            "role":       str(row["role_norm"]),
            **scores,
            "price_per_kg": price,
            "price_available": price is not None,
        })

    avg_env  = round(np.mean([i["env"] for i in items]), 2)
    avg_nut  = round(np.mean([i["nutrition"] for i in items]), 2)
    avg_cost = round(np.mean([i["cost"] for i in items]), 2)

    return {
        "basket_score":        round(avg_env * 0.4 + avg_cost * 0.3 + (100 - avg_nut) * 0.3, 2),
        "avg_env_score":       avg_env,
        "avg_nutrition_score": avg_nut,
        "avg_cost_score":      avg_cost,
        "items":               items,
        "items_without_price": [i["food_id"] for i in items if not i["price_available"]],
        "not_found":           [u["input"] for u in unmatched],
        "resolved_items":      resolved,
        "unmatched":           unmatched,
    }


@app.post("/optimise-basket", response_model=schemas.OptimiseBasketResponse, responses=_BASKET_ERRORS)
def optimise_basket(request: BasketRequest):
    """
    Core endpoint — three-stage optimisation pipeline.

    Stage 1: Behavioural Realism Filter
    Stage 2: Supply Pressure Index attachment
    Stage 3: Pareto optimisation + preference ranking

    Response is backward compatible with v0.2.0.
    New fields added: pareto_rank, supply_stability, preference_score,
    realism_score, pareto_front_size, weights_applied, supply_pressure_index.
    """
    if not request.basket:
        raise HTTPException(status_code=400, detail="Basket cannot be empty")

    foods, subs, prices = get_data()
    prefs = normalise_preferences(request.user_preferences or {})
    restrictions = parse_restrictions(prefs)
    items_without_suitable_swap = []

    # Resolve basket items: exact food_id, or a high-confidence name match.
    # Ambiguous or unknown names are reported, never scored as another food.
    resolved, unmatched = _resolver.resolve(request.basket)
    if not resolved:
        return _no_foods_response(unmatched)
    resolved_ids = [r["food_id"] for r in resolved]
    not_found = [u["input"] for u in unmatched]

    # ── Basket scoring helpers ──────────────────────────────────────────────

    def score_basket(ids):
        items = []
        for fid in ids:
            row, price = get_food_by_id(fid)
            if row is None:
                continue
            scores = score_food_row(row, price)
            items.append({"food_id": fid, "food_name": row["Food_name"], **scores})
        return items

    def basket_summary(items):
        e = round(np.mean([i["env"] for i in items]), 2)
        n = round(np.mean([i["nutrition"] for i in items]), 2)
        c = round(np.mean([i["cost"] for i in items]), 2)
        return {
            "avg_env_score":       e,
            "avg_nutrition_score": n,
            "avg_cost_score":      c,
            "basket_score":        round(e * 0.4 + c * 0.3 + (100 - n) * 0.3, 2),
        }

    before_summary = basket_summary(score_basket(resolved_ids))

    # ── Three-stage pipeline per basket item ────────────────────────────────

    substitutions = []
    optimised_ids = list(resolved_ids)

    for i, fid in enumerate(resolved_ids):
        orig_row, orig_price = get_food_by_id(fid)
        if orig_row is None:
            continue

        orig_scores = score_food_row(orig_row, orig_price)
        orig_supply_category = get_supply_category(orig_row)

        # Get substitution candidates from dataset
        # Filter by minimum swap realism from Ifeanyi's audit
        sub_rows = subs[subs["food_id"] == fid].copy()
        sub_rows = sub_rows[sub_rows["swap_realism"] >= MIN_SWAP_REALISM].copy()
        # Flag low-realism pairs (score=1) for transparency
        # Algorithm handles filtering — Ifeanyi score informs but does not veto
        sub_rows["human_flagged_low_realism"] = sub_rows["swap_realism"] == 1
        sub_ids = sub_rows["substitute_food_id"].tolist()

        if not sub_ids:
            continue

        # Build candidate list with all objective scores
        raw_candidates = []
        for sub_id in sub_ids:
            sub_row, sub_price = get_food_by_id(str(sub_id))
            if sub_row is None:
                continue

            sub_scores = score_food_row(sub_row, sub_price)

            # Objective deltas — all expressed as improvement (higher = better)
            # With no price on either side the cost score is a placeholder, so
            # cost is not compared for this pair (issue #58): the delta is 0
            # and the optimiser leaves cost out of its dominance and ranking.
            pair_priced     = orig_price is not None and sub_price is not None
            cost_delta      = round(orig_scores["cost"] - sub_scores["cost"], 2) if pair_priced else 0.0
            nutrition_delta = round(sub_scores["nutrition"] - orig_scores["nutrition"], 2)
            env_delta       = round(orig_scores["env"] - sub_scores["env"], 2)

            # Check if Ifeanyi flagged this pair as low realism
            flag_row = sub_rows[sub_rows["substitute_food_id"] == sub_id]
            human_flagged = bool(
                flag_row["human_flagged_low_realism"].iloc[0]
                if not flag_row.empty else False
            )

            raw_candidates.append({
                "original_id":    str(fid),
                "original_name":  str(orig_row["Food_name"]),
                "substitute_id":  str(sub_id),
                "substitute_name": str(sub_row["Food_name"]),
                "role":           str(orig_row["role_norm"]),
                "food_category":  get_supply_category(sub_row),
                "cost_delta":     cost_delta,
                "cost_known":     pair_priced,
                "nutrition_delta": nutrition_delta,
                "env_delta":      env_delta,
                "human_flagged_low_realism": human_flagged,
                # Original scores preserved for rationale generation
                "_orig_scores":   orig_scores,
                "_sub_scores":    sub_scores,
            })

        # ── STAGE 0: Diet, allergy and dislike filter (issue #64) ───────────
        # A hard filter before any scoring, so no later stage (including the
        # realism fallback below) can bring an excluded food back.
        if raw_candidates and restrictions.active:
            excluded = {"diet": 0, "allergy": 0, "dislike": 0}
            suitable = []
            for cand in raw_candidates:
                reason = exclusion_reason(cand["substitute_id"], restrictions, _dietary_tags)
                if reason:
                    excluded[reason] += 1
                else:
                    suitable.append(cand)
            if not suitable:
                items_without_suitable_swap.append({
                    "food_id":   str(fid),
                    "food_name": str(orig_row["Food_name"]),
                    "excluded":  excluded,
                })
            raw_candidates = suitable

        if not raw_candidates:
            continue

        # ── STAGE 1: Behavioural Realism Filter ────────────────────────────
        # Remove candidates that are behaviourally unrealistic
        # Uses taste, texture, flavour intensity, prep type, time, complexity
        # Missing behavioural fields → neutral score (0.5), not penalised
        realistic_candidates = filter_by_realism(raw_candidates, _food_lookup)

        if not realistic_candidates:
            # All candidates filtered — fall back to best raw candidate
            # to ensure we always return something rather than silence
            realistic_candidates = raw_candidates

        # ── STAGE 2 + 3: Supply Pressure + Pareto Optimisation ─────────────
        # Supply pressure scores attached inside optimise_substitutions()
        # Pareto filter removes dominated candidates
        # Preference ranking orders the frontier by user values
        result = optimise_substitutions(
            candidates=realistic_candidates,
            user_preferences=prefs,
            supply_pressure=_supply_pressure,
            top_n=3,
        )

        top = result.get("recommendations", [])
        if not top:
            continue

        # Use top-ranked Pareto candidate as the optimised replacement
        best = top[0]
        best_sub_id = best["substitute_id"]
        optimised_ids[i] = best_sub_id

        # ── Generate human-readable rationale ───────────────────────────────
        # Supply is one of the four ranked objectives, so it appears in the
        # sentence whenever it genuinely applies, with both figures shown so
        # they reconcile against supply_stability in this same response.
        env_d  = best.get("env_delta", 0)
        cost_d = best.get("cost_delta", 0)
        nut_d  = best.get("nutrition_delta", 0)

        supply_clause = build_supply_clause(
            orig_category=orig_supply_category,
            sub_category=best.get("food_category"),
            sub_stability=best.get("supply_stability"),
        )

        _, best_sub_price = get_food_by_id(str(best_sub_id))
        rationale = build_rationale(
            env_d, cost_d, nut_d, supply_clause,
            prices_known=orig_price is not None and best_sub_price is not None,
        )

        # ── Build substitution response ─────────────────────────────────────
        # Backward compatible fields preserved from v0.2.0
        # New fields added: pareto_rank, supply_stability, preference_score,
        # realism_score, pareto_front_size, weights_applied
        # Physical deltas, per kilogram of product. Recomputed here from the
        # two food rows rather than carried through the optimiser, so they
        # cannot silently go missing if the candidate dicts are rebuilt
        # somewhere in the pipeline.
        best_row, best_price = get_food_by_id(str(best_sub_id))
        carbon_delta_kg = None
        cost_delta_gbp = None
        if best_row is not None:
            try:
                carbon_delta_kg = round(
                    float(orig_row["Carbon"]) - float(best_row["Carbon"]), 3
                )
            except (TypeError, ValueError, KeyError):
                carbon_delta_kg = None
            if orig_price is not None and best_price is not None:
                cost_delta_gbp = round(float(orig_price) - float(best_price), 2)

        sub_entry = {
            # ── v0.2.0 fields (unchanged) ──
            "original_id":      str(fid),
            "original_name":    str(orig_row["Food_name"]),
            "substitute_id":    str(best_sub_id),
            "substitute_name":  best["substitute_name"],
            "role":             str(orig_row["role_norm"]),
            "improvement_score": float(best.get("preference_score", 0)),
            "env_delta":        float(env_d),
            "cost_delta":       float(cost_d),
            "nutrition_delta":  float(nut_d),
            "rationale":        rationale,
            # ── v0.3.0 new fields ──
            "pareto_rank":         int(best.get("rank", 1)),
            "pareto_front_size":   int(result.get("pareto_front_size", 1)),
            "supply_stability":    float(best.get("supply_stability", 0.5)),
            "preference_score":    float(best.get("preference_score", 0)),
            "realism_score":       float(best.get("realism_score", 0.5)),
            "weights_applied":     result.get("weights_applied", {}),
            "is_pareto_optimal":   True,
            "human_flagged_low_realism": bool(best.get("human_flagged_low_realism", False)),
            # ── v0.3.1 new fields ──
            # Both supply categories exposed so a reader can trace the
            # rationale's supply clause back to /supply-pressure directly.
            "original_supply_category":   orig_supply_category,
            "substitute_supply_category": best.get("food_category"),
            "supply_influenced_rationale": supply_clause is not None,
            # ── v0.3.3 new fields ──
            # Real units, per kg of product. env_delta and cost_delta above
            # remain the normalised scores the optimiser ranks on; these two
            # are what a person can actually act on. Null where the underlying
            # figure is missing, so the client shows nothing rather than a
            # fabricated zero.
            "carbon_delta_kg_per_kg": carbon_delta_kg,
            "cost_delta_gbp_per_kg":  cost_delta_gbp,
            # False when either food has no price: cost was left out of this
            # swap's comparison and cost_delta is 0 (issue #58).
            "cost_compared":          bool(best.get("cost_known", True)),
        }

        substitutions.append(sub_entry)

    # Sort by preference score descending
    substitutions.sort(key=lambda x: x["preference_score"], reverse=True)

    # Anonymous count of swaps suggested, the denominator for swap feedback
    # (issue #19). Totals only; nothing about the basket or user is stored.
    if substitutions:
        today = _dt.date.today().isoformat()
        record([
            ["INCRBY", "m:swaps_suggested", len(substitutions)],
            ["INCRBY", f"m:swaps_suggested:daily:{today}", len(substitutions)],
        ])

    # ── Crop provenance ─────────────────────────────────────────────────────
    # Which UK crops this basket actually rests on, split by whether the grain
    # is eaten directly or arrives through animal feed. The feed route is the
    # non-obvious half: FOOD_CATEGORY_WEIGHTS puts poultry rations at ~60%
    # wheat and beef at ~30% barley, so a chicken is, in supply terms, largely
    # a wheat product.
    #
    # No ranking and no forecast. A ranking over comfortable readings invents
    # significance, and there is no tested link from cereal stocks to shelf
    # prices to forecast from.
    DIRECT_CATEGORIES = {"bread", "cereals"}

    # Directly-eaten grain products trace to ONE grain, matched on the food
    # name. Going through the category blend put rolled oats under wheat,
    # because the cereals mapping is Wheat 0.50 / Oats 0.40 / Barley 0.10 and
    # wheat's share cleared the threshold. Correct for pressure, wrong for
    # provenance: nobody eating porridge is eating wheat.
    #
    # First match wins, so more specific terms sit above the general ones they
    # would otherwise shadow. Rice and maize match nothing and are simply left
    # out, since neither is among the three tracked UK cereals.
    DIRECT_GRAIN_TERMS = [
        ("oat", "Oats"),
        ("barley", "Barley"),
        ("bulgur", "Wheat"),
        ("wheat", "Wheat"),
        ("bread", "Wheat"),
        ("flour", "Wheat"),
        ("pasta", "Wheat"),
        ("couscous", "Wheat"),
    ]

    def _direct_grain(food_name: str) -> Optional[str]:
        lowered = food_name.lower()
        for term, grain in DIRECT_GRAIN_TERMS:
            if term in lowered:
                return grain
        return None

    # A grain counts as being behind a category when it is at least this much
    # of that category's mapping. Below it the grain is a trace contributor and
    # naming it would overstate the connection.
    PROVENANCE_THRESHOLD = 0.20

    grain_pressure = _supply_pressure.get("grain_pressure", {}) or {}
    measures = _supply_pressure.get("measures_used", {}) or {}

    # Basket foods grouped by supply category, and directly-eaten grain
    # products additionally pinned to their own grain.
    foods_by_category: dict[str, list[str]] = {}
    direct_by_grain: dict[str, list[str]] = {}
    for fid in resolved_ids:
        row, _ = get_food_by_id(fid)
        if row is None:
            continue
        category = get_supply_category(row)
        if category == UNMAPPED_SUPPLY_CATEGORY:
            continue
        name = str(row["Food_name"])
        foods_by_category.setdefault(category, []).append(name)
        if category in DIRECT_CATEGORIES:
            grain = _direct_grain(name)
            if grain:
                direct_by_grain.setdefault(grain, []).append(name)

    def _state(pressure: Optional[float]) -> str:
        """
        Plain-language reading of a percentile-based pressure score. Bands are
        deliberately wide: these are ranks within a grain's own history, and a
        score near 0.5 means the season is unremarkable, not that it is tight.
        """
        if pressure is None:
            return "no data"
        if pressure < 0.35:
            return "comfortably stocked"
        if pressure <= 0.65:
            return "near its long-run average"
        return "tighter than usual"

    provenance = []
    for grain, weights_by_cat in (
        (g, {c: w.get(g, 0.0) for c, w in FOOD_CATEGORY_WEIGHTS.items()})
        for g in grain_pressure
    ):
        # Direct: matched by name, one grain per food.
        direct = list(direct_by_grain.get(grain, []))

        # Feed: the blend is right here, because a mixed ration really does
        # draw on several grains at once.
        via_feed = []
        for category, weight in weights_by_cat.items():
            if weight < PROVENANCE_THRESHOLD or category in DIRECT_CATEGORIES:
                continue
            via_feed.extend(foods_by_category.get(category, []))

        if not direct and not via_feed:
            continue

        p = grain_pressure.get(grain)
        p = float(p) if p is not None else None
        has_data = p is not None and abs(p - NEUTRAL_PRESSURE) >= NEUTRAL_EPSILON

        provenance.append({
            "grain": grain,
            "pressure": round(p, 4) if has_data else None,
            "state": _state(p if has_data else None),
            "seasons": measures.get(grain, {}).get("seasons"),
            "vintage": measures.get(grain, {}).get("vintage"),
            "direct_foods": sorted(set(direct)),
            "feed_foods": sorted(set(via_feed)),
        })

    # Tightest first so anything genuinely under pressure leads, but the
    # frontend states this as provenance, not as a ranking.
    provenance.sort(key=lambda g: g["pressure"] or 0.0, reverse=True)

    after_summary = basket_summary(score_basket(optimised_ids))

    return {
        # ── v0.2.0 fields (unchanged) ──
        "before": before_summary,
        "after":  after_summary,
        "improvement": {
            "basket_score_gain": round(before_summary["basket_score"] - after_summary["basket_score"], 2),
            "env_reduction":     round(before_summary["avg_env_score"] - after_summary["avg_env_score"], 2),
            "nutrition_gain":    round(after_summary["avg_nutrition_score"] - before_summary["avg_nutrition_score"], 2),
            "cost_reduction":    round(before_summary["avg_cost_score"] - after_summary["avg_cost_score"], 2),
        },
        "substitutions":       substitutions,
        "items_scored":        len(resolved_ids),
        "substitutions_found": len(substitutions),
        "items_without_suitable_swap": items_without_suitable_swap,
        "dietary_restrictions_applied": {
            "diet_type":      restrictions.diet,
            "allergens":      sorted(restrictions.allergens),
            "disliked_foods": sorted(restrictions.disliked_foods),
        },
        "not_found":           not_found,
        "resolved_items":      resolved,
        "unmatched":           unmatched,
        # ── v0.3.0 new fields ──
        "supply_pressure_index": {
            "grain_pressure":        _supply_pressure.get("grain_pressure", {}),
            "food_category_pressure": _supply_pressure.get("food_category_pressure", {}),
            "data_vintage":          _supply_pressure.get("data_vintage"),
        },
        # ── v0.3.1 new field ──
        # How many of the returned swaps carry a supply clause in their
        # rationale. Exposed rather than inferred so the influence of the
        # Supply Pressure Index on this basket is directly countable.
        "supply_influenced_count": sum(
            1 for s in substitutions if s.get("supply_influenced_rationale")
        ),
        # ── v0.3.5 new field ──
        # Which UK crops the basket rests on, direct and via animal feed.
        # Replaces supply_exposure, which ranked categories by pressure and
        # produced circular statements. Contains no forecast.
        "crop_provenance": {
            "grains": provenance,
            "any_tight": any(
                (g["pressure"] or 0.0) > 0.65 for g in provenance
            ),
            "basket_items_traced": sum(len(v) for v in foods_by_category.values()),
            "basket_items_total": len(resolved_ids),
            # Curated supply categories present in the basket, so the app can
            # show a category-specific signal (e.g. pork feed cost) only when
            # the basket actually contains that category.
            "supply_categories": sorted(foods_by_category),
        },
        "engine_version": "0.3.8",
    }


@app.get("/feed-cost-pressure", response_model=schemas.FeedCostPressureResponse)
def feed_cost_pressure_endpoint():
    """
    Feed cost pressure, derived from AHDB weekly feed ingredient prices.

    Separate from /supply-pressure because it is a different measurement with
    a different horizon and a different validation status. Validated for pork
    only; every other category returns null rather than a default.
    """
    get_data()
    results = {c: current_feed_pressure(_feed_series, c) for c in sorted(FEED_VALIDATED_CATEGORIES)}
    return {
        "feed_cost_pressure": results,
        "explanations": {c: describe_pressure(r) for c, r in results.items()},
        "validated_categories": sorted(FEED_VALIDATED_CATEGORIES),
        "tested_no_evidence_categories": ["beef"],
        "untested_categories": ["poultry", "dairy", "eggs"],
        "note": "Beef was tested at lags from 8 weeks to 2 years and showed no reliable "
                "relationship between feed cost and farm-gate cattle prices. One series "
                "(cull cows, 91 weeks, p = 0.039) fell below 0.05 but is negatively signed "
                "and expected by chance across 30 tests, so it is not treated as a finding. "
                "Feed is a small share of UK beef production cost. Poultry, dairy and eggs "
                "are untested. See data/validation/feed_lead_lag.md.",
    }


@app.post("/search-foods", response_model=schemas.SearchFoodsResponse)
def search_foods(request: FoodSearchRequest):
    foods, _, _ = get_data()
    q = request.query.strip().lower()
    matches = foods[foods["name_lower"].str.contains(q, na=False)]
    return {
        "results": matches[["food_id", "Food_name", "Category", "role_norm"]].rename(
            columns={"Food_name": "food_name", "Category": "category", "role_norm": "role"}
        ).to_dict(orient="records"),
        "total": len(matches),
    }


@app.get("/get-seasonal-foods", response_model=schemas.SeasonalFoodsResponse)
def get_seasonal_foods(category: Optional[str] = None):
    foods, _, prices = get_data()
    seasonal = prices.dropna(subset=["seasonal_note"])
    if category:
        cat_ids = foods[foods["Category"].str.lower() == category.lower()]["food_id"].tolist()
        seasonal = seasonal[seasonal["food_id"].isin(cat_ids)]
    return {
        "seasonal_foods": seasonal[["food_id", "food_name", "seasonal_note"]].to_dict(orient="records"),
        "total": len(seasonal),
    }


@app.get("/supply-pressure", response_model=schemas.SupplyPressureResponse)
def supply_pressure():
    """
    Expose current Supply Pressure Index scores.
    Shows grain-level and food-category-level supply pressure
    derived from AHDB UK cereal balance sheet data.
    """
    get_data()
    cat_pressure = _supply_pressure.get("food_category_pressure", {}) or {}

    # Categories sitting on the neutral default have too little stock
    # data to score (or no scored grain behind them). Naming them explicitly keeps a reader
    # from mistaking an absent series for a mid-range measurement.
    no_data_categories = [
        c for c, p in cat_pressure.items()
        if isinstance(p, (int, float)) and abs(float(p) - NEUTRAL_PRESSURE) < NEUTRAL_EPSILON
    ]

    return {
        "supply_pressure": _supply_pressure,
        "neutral_default": NEUTRAL_PRESSURE,
        "no_data_categories": no_data_categories,
        "description": "Supply pressure scores derived from AHDB UK cereal balance sheet data. "
                       "Higher score = tighter supply relative to its own history. "
                       f"A score of exactly {NEUTRAL_PRESSURE} is a placeholder, not a measurement: "
                       "it is returned when a grain has fewer than three crop years of stock "
                       "data, or a category maps to no scored grain. Such categories are listed in "
                       "no_data_categories and treated neutrally rather than penalised.",
    }


# ---------------------------------------------------------------------------
# Swap feedback telemetry
# Anonymous accept/dismiss counts — no user identifiers collected
# ---------------------------------------------------------------------------

import datetime as _dt


class SwapFeedbackRequest(BaseModel):
    # Only these three fields are accepted, which bounds the payload size.
    model_config = ConfigDict(extra="forbid")

    # The IDs become part of Redis counter keys, so they are restricted to the
    # food ID format (1-3 letters then 1-4 digits; real IDs look like 'P01').
    # This keeps arbitrary text, separators and unbounded key growth out of
    # the telemetry store (issue #9).
    original_id: str = Field(
        ..., max_length=8, pattern=FOOD_ID_PATTERN,
        description="food_id of the original item, e.g. 'P01'",
    )
    substitute_id: str = Field(
        ..., max_length=8, pattern=FOOD_ID_PATTERN,
        description="food_id of the suggested substitute, e.g. 'P02'",
    )
    accepted: bool = Field(..., description="true if the user accepted the swap, false if dismissed")


@app.post("/swap-feedback", response_model=schemas.SwapFeedbackResponse)
async def swap_feedback(request: SwapFeedbackRequest):
    """
    Record a user's accept/dismiss decision on a suggested swap.
    Anonymous — counts only, no user identifiers stored.
    """
    outcome = "accepted" if request.accepted else "dismissed"
    today = _dt.date.today().isoformat()
    pair = f"{request.original_id.upper()}-{request.substitute_id.upper()}"

    keys = [
        f"m:swaps_{outcome}",
        f"m:swaps_{outcome}:daily:{today}",
        f"m:swappair:{pair}:{outcome}",
    ]
    # Fire and forget — telemetry must never slow or fail the app.
    record([["INCR", k] for k in keys])

    return {"status": "recorded", "outcome": outcome}


# Structured request logging (issue #11). Installed last so it wraps every
# other middleware and measures the full request.
from api import request_logging  # noqa: E402

request_logging.install(app)
