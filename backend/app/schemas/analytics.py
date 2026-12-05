"""Pydantic schemas for duration, convexity, and yield stress testing."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from backend.app.schemas.bonds import BondInput


class RiskAnalyticsRequest(BaseModel):
    """Request for duration and/or convexity calculation."""

    bond_id: str | None = None
    bond: BondInput | None = None
    market_yield: Decimal
    settlement_date: date | None = None

    @model_validator(mode="after")
    def validate_source(self) -> RiskAnalyticsRequest:
        if not self.bond_id and self.bond is None:
            raise ValueError("Either 'bond_id' or inline 'bond' must be provided.")
        return self


class DurationConvexityResponse(BaseModel):
    """Duration, modified duration, convexity, DV01, and price elasticity of yield metrics."""

    bond_id: str
    currency: str
    market_yield: Decimal
    market_yield_pct: Decimal
    dirty_price: Decimal
    clean_price: Decimal
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal
    compounding_convention: str
    price_elasticity_of_yield_analytic: Decimal
    price_elasticity_of_yield_numerical: Decimal | None = None
    price_elasticity_of_yield_diff: Decimal | None = None


class SensitivityRequest(BaseModel):
    """Request for multi-scenario yield stress testing and price-yield curve."""

    bond_id: str | None = None
    bond: BondInput | None = None
    base_yield: Decimal
    shocks_bps: list[int] = Field(
        default=[-200, -100, -50, 0, 50, 100, 200],
        min_length=1,
        max_length=25,
    )
    settlement_date: date | None = None
    include_curve: bool = True
    curve_range_bps: int = Field(default=300, ge=50, le=1000)
    curve_step_bps: int = Field(default=50, ge=10, le=200)

    @model_validator(mode="after")
    def validate_source(self) -> SensitivityRequest:
        if not self.bond_id and self.bond is None:
            raise ValueError("Either 'bond_id' or inline 'bond' must be provided.")
        return self


class YieldScenarioPointResponse(BaseModel):
    """Single yield stress-testing scenario outcome."""

    label: str
    shock_bps: int
    scenario_yield: Decimal | None
    scenario_yield_pct: Decimal | None
    is_valid: bool
    error_message: str | None
    dirty_price: Decimal | None
    clean_price: Decimal | None
    price_change_currency: Decimal | None
    price_change_pct: Decimal | None
    duration_estimated_price: Decimal | None
    duration_estimated_change_currency: Decimal | None
    convexity_estimated_price: Decimal | None
    convexity_estimated_change_currency: Decimal | None
    duration_approx_error_currency: Decimal | None
    convexity_approx_error_currency: Decimal | None
    calculation_method: str


class SensitivityResponse(BaseModel):
    """Yield stress testing response including base risk metrics, scenarios, and curve."""

    bond_id: str
    bond_name: str
    currency: str
    base_metrics: DurationConvexityResponse
    scenarios: list[YieldScenarioPointResponse]
    price_yield_curve: list[YieldScenarioPointResponse]
