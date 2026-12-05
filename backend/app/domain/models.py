"""Immutable financial domain models for BondIQ."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from backend.app.domain.enums import (
    BusinessDayConvention,
    CompoundingConvention,
    CouponType,
    Currency,
    DayCountConvention,
    HolidayCalendar,
    PaymentFrequency,
    StubType,
)


@dataclass(frozen=True)
class Bond:
    """Validated fixed-rate or zero-coupon bond specification."""

    bond_id: str
    name: str
    issuer: str
    currency: Currency
    face_value: Decimal
    coupon_rate: Decimal
    issue_date: date
    settlement_date: date
    maturity_date: date
    payment_frequency: PaymentFrequency
    day_count_convention: DayCountConvention
    coupon_type: CouponType = CouponType.FIXED
    compounding_convention: CompoundingConvention = CompoundingConvention.PERIODIC
    business_day_convention: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    calendar: HolidayCalendar = HolidayCalendar.NONE
    end_of_month: bool = True
    stub_type: StubType = StubType.AUTO_SHORT_FIRST
    ex_coupon_days: int = 0
    is_synthetic: bool = True
    notes: str = ""

    def with_settlement_date(self, new_settlement_date: date) -> Bond:
        """Return a copy of this bond with an updated settlement date (unvalidated)."""
        return Bond(
            bond_id=self.bond_id,
            name=self.name,
            issuer=self.issuer,
            currency=self.currency,
            face_value=self.face_value,
            coupon_rate=self.coupon_rate,
            issue_date=self.issue_date,
            settlement_date=new_settlement_date,
            maturity_date=self.maturity_date,
            payment_frequency=self.payment_frequency,
            day_count_convention=self.day_count_convention,
            coupon_type=self.coupon_type,
            compounding_convention=self.compounding_convention,
            business_day_convention=self.business_day_convention,
            calendar=self.calendar,
            end_of_month=self.end_of_month,
            stub_type=self.stub_type,
            ex_coupon_days=self.ex_coupon_days,
            is_synthetic=self.is_synthetic,
            notes=self.notes,
        )


@dataclass(frozen=True)
class CashFlowRow:
    """Single cash-flow period entry with schedule, discounting, and PV details."""

    period_index: int
    accrual_start_date: date
    accrual_end_date: date
    payment_date: date
    is_stub: bool
    accrual_year_fraction: Decimal
    time_to_payment_years: Decimal
    period_distance: Decimal
    coupon_amount: Decimal
    principal_amount: Decimal
    total_cash_flow: Decimal
    discount_factor: Decimal
    present_value: Decimal
    coupon_present_value: Decimal
    principal_present_value: Decimal


@dataclass(frozen=True)
class AccruedInterestDetails:
    """Detailed breakdown of accrued interest at settlement date."""

    previous_coupon_date: date
    next_coupon_date: date
    settlement_date: date
    accrued_days: int
    period_days: int
    accrued_year_fraction: Decimal
    period_year_fraction: Decimal
    period_coupon_amount: Decimal
    accrued_interest_raw: Decimal
    accrued_interest: Decimal
    is_on_coupon_date: bool
    is_ex_coupon: bool = False


@dataclass(frozen=True)
class PricingExplanation:
    """Deterministic human-readable explanation and reconciliation steps."""

    price_classification: str
    summary_text: str
    steps: tuple[str, ...]
    conventions_used: dict[str, str]


@dataclass(frozen=True)
class PricingResult:
    """Complete deterministic output of the DCF bond pricing engine."""

    bond: Bond
    market_yield: Decimal
    dirty_price: Decimal
    clean_price: Decimal
    accrued_interest: Decimal
    price_per_100: Decimal
    dirty_price_per_100: Decimal
    total_coupon_pv: Decimal
    principal_pv: Decimal
    total_pv: Decimal
    dirty_price_raw: Decimal
    clean_price_raw: Decimal
    accrued_details: AccruedInterestDetails
    cash_flows: tuple[CashFlowRow, ...]
    explanation: PricingExplanation


@dataclass(frozen=True)
class YTMResult:
    """Result from bracketed numerical yield-to-maturity solver."""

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


@dataclass(frozen=True)
class DurationConvexityResult:
    """Macaulay duration, modified duration, DV01, convexity, and yield elasticity metrics."""

    market_yield: Decimal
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


@dataclass(frozen=True)
class YieldScenarioPoint:
    """Single scenario output comparing full repricing vs duration/convexity approximations."""

    label: str
    shock_bps: int
    scenario_yield: Decimal | None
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
