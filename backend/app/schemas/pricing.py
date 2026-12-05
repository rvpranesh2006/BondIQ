"""Pydantic schemas for pricing, cash-flow schedules, accrued interest, and YTM."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from backend.app.domain.enums import CurveInterpolationMethod, PriceType
from backend.app.schemas.bonds import BondInput, BondResponse


class PricingRequest(BaseModel):
    """Request to price either a stored bond (by bond_id) or an inline bond definition."""

    bond_id: str | None = None
    bond: BondInput | None = None
    market_yield: Decimal | None = Field(
        default=None,
        description="Annualized market yield as decimal (0.10 = 10%). Required unless price_off_curve=True.",
    )
    price_off_curve: bool = Field(
        default=False,
        description="When true, interpolate base yield from persisted currency curve pillars + curve_spread_bps.",
    )
    curve_interpolation_method: CurveInterpolationMethod = CurveInterpolationMethod.LINEAR_ZERO
    curve_spread_bps: Decimal = Field(
        default=Decimal("0"),
        description="Credit/liquidity spread in basis points added on top of interpolated curve yield.",
    )
    settlement_date: date | None = Field(
        default=None,
        description="Optional override for settlement date when pricing a stored bond",
    )
    persist_log: bool = Field(
        default=True,
        description="Record summary metadata of this calculation in local calculation history",
    )

    @model_validator(mode="after")
    def validate_source(self) -> PricingRequest:
        if not self.bond_id and self.bond is None:
            raise ValueError("Either 'bond_id' or inline 'bond' must be provided.")
        if not self.price_off_curve and self.market_yield is None:
            raise ValueError("'market_yield' is required unless 'price_off_curve' is true.")
        return self


class CashFlowScheduleRequest(BaseModel):
    """Request to generate a cash-flow schedule (with optional yield for discounting)."""

    bond_id: str | None = None
    bond: BondInput | None = None
    market_yield: Decimal | None = Field(
        default=None,
        description="Optional annualized market yield; if provided, discount factors and PVs are included",
    )
    settlement_date: date | None = None

    @model_validator(mode="after")
    def validate_source(self) -> CashFlowScheduleRequest:
        if not self.bond_id and self.bond is None:
            raise ValueError("Either 'bond_id' or inline 'bond' must be provided.")
        return self


class YTMRequest(BaseModel):
    """Request to solve Yield to Maturity for a target clean or dirty price."""

    bond_id: str | None = None
    bond: BondInput | None = None
    target_price: Decimal = Field(..., gt=0)
    price_type: PriceType = PriceType.CLEAN
    settlement_date: date | None = None
    max_iterations: int = Field(default=100, ge=1, le=1000)

    @model_validator(mode="after")
    def validate_source(self) -> YTMRequest:
        if not self.bond_id and self.bond is None:
            raise ValueError("Either 'bond_id' or inline 'bond' must be provided.")
        return self


class CashFlowRowResponse(BaseModel):
    """Single cash-flow schedule entry."""

    period_index: int
    accrual_start_date: date
    accrual_end_date: date
    payment_date: date
    is_stub: bool
    accrual_year_fraction: Decimal
    time_to_payment_years: Decimal | None = None
    period_distance: Decimal | None = None
    coupon_amount: Decimal
    principal_amount: Decimal
    total_cash_flow: Decimal
    discount_factor: Decimal | None = None
    present_value: Decimal | None = None


class AccruedInterestResponse(BaseModel):
    """Accrued interest computation breakdown."""

    previous_coupon_date: date
    next_coupon_date: date
    settlement_date: date
    accrued_days: int
    period_days: int
    accrued_year_fraction: Decimal
    period_year_fraction: Decimal
    period_coupon_amount: Decimal
    accrued_interest: Decimal
    is_on_coupon_date: bool
    is_ex_coupon: bool = False


class PricingExplanationResponse(BaseModel):
    """Deterministic pricing explanation."""

    price_classification: str
    summary_text: str
    steps: list[str]
    conventions_used: dict[str, str]


class PricingResponse(BaseModel):
    """Full DCF bond pricing response with explainability."""

    bond: BondResponse
    market_yield: Decimal
    market_yield_pct: Decimal
    pricing_source: str = "direct_yield"
    curve_base_yield: Decimal | None = None
    curve_spread_bps: Decimal | None = None
    dirty_price: Decimal
    clean_price: Decimal
    accrued_interest: Decimal
    price_per_100: Decimal
    dirty_price_per_100: Decimal
    total_coupon_pv: Decimal
    principal_pv: Decimal
    total_pv: Decimal
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal
    price_elasticity_of_yield_analytic: Decimal
    price_elasticity_of_yield_numerical: Decimal | None = None
    price_elasticity_of_yield_diff: Decimal | None = None
    accrued_details: AccruedInterestResponse
    cash_flows: list[CashFlowRowResponse]
    explanation: PricingExplanationResponse


class CashFlowScheduleResponse(BaseModel):
    """Cash-flow schedule response (contractual or discounted)."""

    bond: BondResponse
    market_yield: Decimal | None
    total_periods: int
    total_coupon_cash_flows: Decimal
    total_principal_redemption: Decimal
    cash_flows: list[CashFlowRowResponse]


class YTMResponse(BaseModel):
    """YTM numerical solver output."""

    bond_id: str
    ytm: Decimal
    ytm_pct: Decimal
    target_price: Decimal
    price_type: str
    converged: bool
    iterations: int
    price_residual: Decimal
    recalculated_dirty_price: Decimal
    recalculated_clean_price: Decimal
    accrued_interest: Decimal
    bracket_min: Decimal
    bracket_max: Decimal
    compounding_assumption: str


class CalculationHistoryItem(BaseModel):
    """Persisted calculation history entry."""

    calc_id: int
    bond_id: str
    bond_name: str
    currency: str
    market_yield: Decimal
    clean_price: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal
    price_classification: str
    day_count_convention: str
    payment_frequency: str
    calculated_at: str


class CalculationHistoryResponse(BaseModel):
    """Recent calculation logs."""

    total: int
    items: list[CalculationHistoryItem]


class BatchPricingItemRequest(BaseModel):
    """Single item inside a batch pricing request."""

    bond_id: str | None = None
    bond: BondInput | None = None
    market_yield: Decimal
    settlement_date: date | None = None

    @model_validator(mode="after")
    def validate_source(self) -> BatchPricingItemRequest:
        if not self.bond_id and self.bond is None:
            raise ValueError("Each batch item must specify either 'bond_id' or inline 'bond'.")
        return self


class BatchPricingRequest(BaseModel):
    """Batch pricing payload supporting thousands of fixed-rate bonds."""

    items: list[BatchPricingItemRequest] = Field(..., min_length=1, max_length=10000)
    engine_mode: Literal["numpy_vectorized", "decimal"] = "numpy_vectorized"


class BatchPricingItemResult(BaseModel):
    """Per-item output inside a batch pricing response."""

    index: int
    bond_id: str
    success: bool
    error_message: str | None = None
    market_yield: Decimal | None = None
    clean_price: Decimal | None = None
    dirty_price: Decimal | None = None
    accrued_interest: Decimal | None = None
    price_per_100: Decimal | None = None
    macaulay_duration: Decimal | None = None
    modified_duration: Decimal | None = None
    convexity: Decimal | None = None
    dv01: Decimal | None = None


class BatchPricingResponse(BaseModel):
    """Batch pricing summary and per-bond results."""

    total: int
    succeeded: int
    failed: int
    engine_mode: str
    elapsed_ms: float
    results: list[BatchPricingItemResult]
