"""Accrued interest calculation strictly adhering to day-count convention and ex-coupon rules."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from backend.app.core.errors import ScheduleGenerationError
from backend.app.domain.enums import CouponType, Currency
from backend.app.domain.models import AccruedInterestDetails, Bond
from backend.app.domain.validation import validate_bond
from backend.app.engine.cashflow import (
    SchedulePeriod,
    generate_cash_flow_schedule,
    generate_coupon_grid_backward,
)
from backend.app.engine.day_count import DECIMAL_CTX, day_count_days, year_fraction


def quantize_currency(amount: Decimal, currency: Currency) -> Decimal:
    """Round a monetary Decimal value to the currency's standard minor unit."""
    quantum = Decimal("1") if currency.decimal_places == 0 else Decimal(f"1e-{currency.decimal_places}")
    return amount.quantize(quantum, context=DECIMAL_CTX)


def find_settlement_period(
    bond: Bond,
    *,
    _schedule: tuple[SchedulePeriod, ...] | None = None,
) -> tuple[SchedulePeriod, int]:
    """Locate the contractual schedule period containing settlement_date and return (period, future_start_idx)."""
    schedule = _schedule if _schedule is not None else generate_cash_flow_schedule(bond)
    for idx, period in enumerate(schedule):
        if period.accrual_start_date <= bond.settlement_date < period.accrual_end_date:
            return period, idx
    raise ScheduleGenerationError(
        "Unable to map settlement_date to an active accrual period.",
        details={
            "settlement_date": bond.settlement_date.isoformat(),
            "issue_date": bond.issue_date.isoformat(),
            "maturity_date": bond.maturity_date.isoformat(),
        },
    )


def find_quasi_coupon_bounds(bond: Bond) -> tuple[SchedulePeriod, tuple]:
    """Return active schedule period and quasi-period boundaries for zero-coupon or regular schedules."""
    validated = validate_bond(bond)
    active_period, _ = find_settlement_period(validated)
    if validated.coupon_type != CouponType.ZERO_COUPON:
        return active_period, (active_period.quasi_start_date, active_period.accrual_end_date)

    quasi_grid, _ = generate_coupon_grid_backward(validated)
    for acc_start, acc_end, quasi_start, _ in quasi_grid:
        if acc_start <= validated.settlement_date < acc_end:
            return active_period, (quasi_start, acc_end)
    return active_period, (validated.issue_date, validated.maturity_date)


def calculate_accrued_interest(
    bond: Bond,
    *,
    _validated: Bond | None = None,
    _schedule: tuple[SchedulePeriod, ...] | None = None,
) -> AccruedInterestDetails:
    """Calculate exact accrued interest at settlement_date under the bond's day-count convention.

    Formula:
    - Zero-coupon bonds or zero coupon rate: accrued_interest = 0.
    - Settlement on previous coupon / issue date: accrued_interest = 0.
    - Ex-coupon window (when ex_coupon_days > 0 and settlement >= next_coupon - ex_coupon_days):
        is_ex_coupon = True, accrued_interest = -face_value * coupon_rate * year_fraction(settlement, next_coupon, dcc).
    - Standard cum-dividend between coupon dates:
        accrued_interest_raw = face_value * coupon_rate * year_fraction(prev_coupon, settlement_date, dcc).
    """
    validated = _validated if _validated is not None else validate_bond(bond)
    active_period, _ = find_settlement_period(validated, _schedule=_schedule)

    prev_coupon = active_period.accrual_start_date
    next_coupon = active_period.accrual_end_date
    is_on_coupon = validated.settlement_date == prev_coupon

    period_days = day_count_days(prev_coupon, next_coupon, validated.day_count_convention)
    period_yf = year_fraction(prev_coupon, next_coupon, validated.day_count_convention)

    ex_coupon_cutoff = next_coupon - timedelta(days=validated.ex_coupon_days)
    is_ex_coupon = (
        validated.ex_coupon_days > 0
        and validated.coupon_type != CouponType.ZERO_COUPON
        and validated.coupon_rate > Decimal("0")
        and validated.settlement_date >= ex_coupon_cutoff
    )

    if (
        validated.coupon_type == CouponType.ZERO_COUPON
        or validated.coupon_rate == Decimal("0")
    ):
        accrued_days = day_count_days(prev_coupon, validated.settlement_date, validated.day_count_convention)
        accrued_yf = year_fraction(prev_coupon, validated.settlement_date, validated.day_count_convention)
        accrued_raw = Decimal("0")
        is_ex_coupon = False
    elif is_ex_coupon:
        accrued_days = -day_count_days(
            validated.settlement_date, next_coupon, validated.day_count_convention
        )
        accrued_yf = DECIMAL_CTX.multiply(
            Decimal("-1"),
            year_fraction(validated.settlement_date, next_coupon, validated.day_count_convention),
        )
        accrued_raw = DECIMAL_CTX.multiply(
            DECIMAL_CTX.multiply(validated.face_value, validated.coupon_rate),
            accrued_yf,
        )
    elif is_on_coupon:
        accrued_days = 0
        accrued_yf = Decimal("0")
        accrued_raw = Decimal("0")
    else:
        accrued_days = day_count_days(prev_coupon, validated.settlement_date, validated.day_count_convention)
        accrued_yf = year_fraction(prev_coupon, validated.settlement_date, validated.day_count_convention)
        accrued_raw = DECIMAL_CTX.multiply(
            DECIMAL_CTX.multiply(validated.face_value, validated.coupon_rate),
            accrued_yf,
        )

    accrued_rounded = quantize_currency(accrued_raw, validated.currency)

    return AccruedInterestDetails(
        previous_coupon_date=prev_coupon,
        next_coupon_date=next_coupon,
        settlement_date=validated.settlement_date,
        accrued_days=accrued_days,
        period_days=period_days,
        accrued_year_fraction=accrued_yf,
        period_year_fraction=period_yf,
        period_coupon_amount=active_period.coupon_amount,
        accrued_interest_raw=accrued_raw,
        accrued_interest=accrued_rounded,
        is_on_coupon_date=is_on_coupon,
        is_ex_coupon=is_ex_coupon,
    )
