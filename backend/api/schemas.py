"""
Response models for the public API (issue #5).

These describe what each endpoint already returns so Swagger shows complete
success schemas. They do not change any response:

- extra="allow" keeps any field a model does not list, so a field added to an
  endpoint later can never be silently dropped by its response model;
- fields that can be null are Optional, and integers stay integers (the app
  casts several of them to int).

tests/test_response_models.py checks every endpoint's JSON is identical with
and without these models.
"""

from typing import Optional

from pydantic import BaseModel, ConfigDict


class _Model(BaseModel):
    model_config = ConfigDict(extra="allow")


# -- Shared -----------------------------------------------------------------

class FoodRef(_Model):
    food_id: str
    food_name: str


class ResolvedItem(_Model):
    input: str
    match: str
    food_id: str
    food_name: str


class UnmatchedItem(_Model):
    input: str
    reason: str
    did_you_mean: list[FoodRef]


class Scores(_Model):
    env: float
    nutrition: float
    cost: float


# -- Errors -----------------------------------------------------------------

class ErrorResponse(_Model):
    detail: str


class BasketNotFoundResponse(_Model):
    detail: str
    unmatched: list[UnmatchedItem]


# -- / and /health ----------------------------------------------------------

class RootResponse(_Model):
    message: str
    version: str


class HealthResponse(_Model):
    status: str


class ReadinessCheck(_Model):
    ok: bool
    detail: Optional[str] = None


class FeedFreshness(_Model):
    as_of: Optional[str] = None
    days_old: Optional[int] = None
    stale: Optional[bool] = None


class DataFreshness(_Model):
    feed_prices: FeedFreshness
    supply_balance_sheets_vintage: Optional[str] = None


class ReadinessResponse(_Model):
    ready: bool
    checks: dict[str, ReadinessCheck]
    freshness: Optional[DataFreshness] = None


# -- /foods, /foods/{food_id}, /search-foods ----------------------------------

class FoodListItem(_Model):
    food_id: str
    food_name: str
    category: Optional[str] = None
    role: Optional[str] = None


class FoodListResponse(_Model):
    foods: list[FoodListItem]
    total: int


class SearchFoodsResponse(_Model):
    results: list[FoodListItem]
    total: int


class FoodNutrition(_Model):
    calories: float
    protein_g: float
    fibre_g: float


class FoodEnvironmental(_Model):
    carbon_kg_co2e: float
    water_litres: float
    land_m2: float


class FoodDetailResponse(_Model):
    food_id: str
    food_name: str
    role: str
    nutrition: FoodNutrition
    environmental: FoodEnvironmental
    price_per_kg_gbp: Optional[float] = None
    price_available: bool
    scores: Scores


# -- /calculate-impact --------------------------------------------------------

class ImpactItem(_Model):
    food_id: str
    food_name: str
    role: str
    env: float
    nutrition: float
    cost: float
    price_per_kg: Optional[float] = None
    price_available: bool


class CalculateImpactResponse(_Model):
    basket_score: float
    avg_env_score: float
    avg_nutrition_score: float
    avg_cost_score: float
    items: list[ImpactItem]
    items_without_price: list[str]
    not_found: list[str]
    resolved_items: list[ResolvedItem]
    unmatched: list[UnmatchedItem]


# -- /optimise-basket ---------------------------------------------------------

class BasketSummary(_Model):
    avg_env_score: float
    avg_nutrition_score: float
    avg_cost_score: float
    basket_score: float


class BasketImprovement(_Model):
    basket_score_gain: float
    env_reduction: float
    nutrition_gain: float
    cost_reduction: float


class Substitution(_Model):
    original_id: str
    original_name: str
    substitute_id: str
    substitute_name: str
    role: str
    improvement_score: float
    env_delta: float
    cost_delta: float
    nutrition_delta: float
    rationale: str
    pareto_rank: int
    pareto_front_size: int
    supply_stability: float
    preference_score: float
    realism_score: float
    weights_applied: dict[str, float]
    is_pareto_optimal: bool
    human_flagged_low_realism: bool
    original_supply_category: Optional[str] = None
    substitute_supply_category: Optional[str] = None
    supply_influenced_rationale: bool
    carbon_delta_kg_per_kg: Optional[float] = None
    cost_delta_gbp_per_kg: Optional[float] = None
    cost_compared: bool = True


class SupplyPressureIndex(_Model):
    grain_pressure: dict[str, float]
    food_category_pressure: dict[str, float]
    data_vintage: Optional[str] = None


class CropGrain(_Model):
    grain: str
    pressure: Optional[float] = None
    state: str
    seasons: Optional[int] = None
    vintage: Optional[str] = None
    direct_foods: list[str]
    feed_foods: list[str]


class CropProvenance(_Model):
    grains: list[CropGrain]
    any_tight: bool
    basket_items_traced: int
    basket_items_total: int
    supply_categories: list[str]


class ExcludedCounts(_Model):
    diet: int
    allergy: int
    dislike: int


class ItemWithoutSuitableSwap(_Model):
    food_id: str
    food_name: str
    excluded: ExcludedCounts


class DietaryRestrictions(_Model):
    diet_type: str
    allergens: list[str]
    disliked_foods: list[str]


class OptimiseBasketResponse(_Model):
    before: BasketSummary
    after: BasketSummary
    improvement: BasketImprovement
    substitutions: list[Substitution]
    items_scored: int
    substitutions_found: int
    items_without_suitable_swap: list[ItemWithoutSuitableSwap] = []
    dietary_restrictions_applied: Optional[DietaryRestrictions] = None
    not_found: list[str]
    resolved_items: list[ResolvedItem]
    unmatched: list[UnmatchedItem]
    supply_pressure_index: SupplyPressureIndex
    supply_influenced_count: int
    crop_provenance: CropProvenance
    engine_version: str


# -- /feed-cost-pressure ------------------------------------------------------

class FeedValidation(_Model):
    series_used: Optional[str] = None
    target_series: Optional[str] = None
    period: Optional[str] = None
    method: Optional[str] = None
    peak_correlation: Optional[float] = None
    p_value: Optional[float] = None
    n_observations: Optional[int] = None
    corroborating_series: Optional[str] = None
    specificity_check: Optional[str] = None
    measures: Optional[str] = None


class FeedPressure(_Model):
    category: str
    pressure: float
    stability: float
    pct_change_13w: float
    lead_horizon_weeks: list[int]
    basis: str
    validated_for: list[str]
    validation: FeedValidation
    price_now: float
    price_13w_ago: float
    as_of: str
    days_old: int
    stale: bool


class FeedCostPressureResponse(_Model):
    feed_cost_pressure: dict[str, Optional[FeedPressure]]
    explanations: dict[str, str]
    validated_categories: list[str]
    tested_no_evidence_categories: list[str]
    untested_categories: list[str]
    note: str


# -- /get-seasonal-foods ------------------------------------------------------

class SeasonalFood(_Model):
    food_id: str
    food_name: str
    seasonal_note: str


class SeasonalFoodsResponse(_Model):
    seasonal_foods: list[SeasonalFood]
    total: int


# -- /supply-pressure ---------------------------------------------------------

class GrainMeasure(_Model):
    stocks: Optional[str] = None
    demand: Optional[str] = None
    vintage: Optional[str] = None
    seasons: Optional[int] = None


class SupplyPressureDetail(_Model):
    grain_pressure: dict[str, float]
    food_category_pressure: dict[str, float]
    data_vintage: Optional[str] = None
    measures_used: dict[str, GrainMeasure] = {}


class SupplyPressureResponse(_Model):
    supply_pressure: SupplyPressureDetail
    neutral_default: float
    no_data_categories: list[str]
    description: str


# -- /swap-feedback -----------------------------------------------------------

class SwapFeedbackResponse(_Model):
    status: str
    outcome: str
