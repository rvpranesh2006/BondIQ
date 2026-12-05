"""Adversarial and edge-case tests covering dates, yields, large faces, and CSV failures."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from backend.app.core.errors import (
    DomainValidationError,
    InvalidDateRangeError,
    MarketDataValidationError,
    YieldOutOfBoundsError,
    YTMConvergenceError,
)
from backend.app.domain.enums import (
    BusinessDayConvention,
    CouponType,
    Currency,
    DayCountConvention,
    HolidayCalendar,
    PaymentFrequency,
    PriceType,
)
from backend.app.domain.models import Bond
from backend.app.domain.validation import validate_bond
from backend.app.engine.accrued_interest import calculate_accrued_interest
from backend.app.engine.cashflow import generate_cash_flow_schedule
from backend.app.engine.pricing import price_bond
from backend.app.engine.yield_solver import solve_ytm
from backend.app.market.data_validation import (
    parse_and_validate_market_yield_csv,
    validate_csv_payload_bytes,
)


def _bond(**overrides) -> Bond:
    defaults = dict(
        bond_id="EDGE-1",
        name="Edge Test Bond",
        issuer="BondIQ Test",
        currency=Currency.INR,
        face_value=Decimal("10000"),
        coupon_rate=Decimal("0.07"),
        issue_date=date(2025, 1, 15),
        settlement_date=date(2026, 1, 15),
        maturity_date=date(2030, 1, 15),
        payment_frequency=PaymentFrequency.SEMI_ANNUAL,
        day_count_convention=DayCountConvention.ACT_ACT_ISDA,
        coupon_type=CouponType.FIXED,
    )
    defaults.update(overrides)
    return Bond(**defaults)


def test_settlement_boundary_before_on_and_after_coupon_date() -> None:
    b_before = _bond(settlement_date=date(2026, 7, 14))
    b_on = _bond(settlement_date=date(2026, 7, 15))
    b_after = _bond(settlement_date=date(2026, 7, 16))

    acc_before = calculate_accrued_interest(b_before)
    acc_on = calculate_accrued_interest(b_on)
    acc_after = calculate_accrued_interest(b_after)

    assert acc_before.accrued_interest > Decimal("0")
    assert acc_before.is_on_coupon_date is False
    assert acc_on.accrued_interest == Decimal("0")
    assert acc_on.is_on_coupon_date is True
    assert acc_after.accrued_days == 1
    assert acc_after.accrued_interest > Decimal("0")
    assert acc_after.accrued_interest < acc_before.accrued_interest


def test_settlement_at_and_after_maturity_rejected() -> None:
    with pytest.raises(InvalidDateRangeError, match="equals maturity_date"):
        validate_bond(_bond(settlement_date=date(2030, 1, 15)))
    with pytest.raises(InvalidDateRangeError, match="after maturity_date"):
        validate_bond(_bond(settlement_date=date(2030, 2, 1)))
    with pytest.raises(InvalidDateRangeError, match="before issue_date"):
        validate_bond(_bond(settlement_date=date(2024, 12, 31)))
    with pytest.raises(InvalidDateRangeError, match="strictly after issue_date"):
        validate_bond(_bond(issue_date=date(2030, 1, 15), maturity_date=date(2030, 1, 15)))


def test_very_short_and_very_long_maturities_and_large_schedule() -> None:
    short_bond = _bond(
        issue_date=date(2026, 1, 1),
        settlement_date=date(2026, 1, 10),
        maturity_date=date(2026, 2, 1),  # 1 month short stub
        payment_frequency=PaymentFrequency.ANNUAL,
    )
    short_res = price_bond(short_bond, Decimal("0.06"))
    assert len(short_res.cash_flows) == 1
    assert short_res.cash_flows[0].is_stub is True

    # 30-year monthly bond = 360 cash flows
    long_bond = _bond(
        issue_date=date(2026, 1, 15),
        settlement_date=date(2026, 1, 15),
        maturity_date=date(2056, 1, 15),
        payment_frequency=PaymentFrequency.MONTHLY,
    )
    long_res = price_bond(long_bond, Decimal("0.07"))
    assert len(long_res.cash_flows) == 360
    assert abs(long_res.clean_price - Decimal("10000.00")) <= Decimal("0.01")


def test_extreme_yields_near_zero_high_and_negative_rejected() -> None:
    bond = _bond(settlement_date=date(2026, 1, 15))
    res_zero = price_bond(bond, Decimal("0.0000"))
    # Undiscounted sum: 8 remaining coupons of 350 + 10000 = 12800
    assert res_zero.dirty_price == Decimal("12800.00")

    res_tiny = price_bond(bond, Decimal("0.0001"))
    assert res_tiny.dirty_price < res_zero.dirty_price

    res_high = price_bond(bond, Decimal("0.99"))
    assert Decimal("0") < res_high.dirty_price < Decimal("5000")

    with pytest.raises(YieldOutOfBoundsError):
        price_bond(bond, Decimal("-0.001"))
    with pytest.raises(YieldOutOfBoundsError):
        price_bond(bond, Decimal("1.50"))


def test_very_large_face_value_and_high_precision_decimal_input() -> None:
    huge = _bond(
        face_value=Decimal("50000000000.00"),  # 50 billion
        coupon_rate=Decimal("0.07123456"),
        settlement_date=date(2026, 1, 15),
    )
    res = price_bond(huge, Decimal("0.07123456"))
    assert res.clean_price == Decimal("50000000000.00")


def test_weekend_business_day_adjustment_never_exceeds_maturity() -> None:
    # 2028-01-15 is a Saturday -> weekend-adjusted maturity payment still <= maturity_date
    bond = _bond(
        issue_date=date(2026, 1, 15),
        settlement_date=date(2026, 1, 15),
        maturity_date=date(2028, 1, 15),
        payment_frequency=PaymentFrequency.ANNUAL,
        business_day_convention=BusinessDayConvention.WEEKEND_FOLLOWING,
        calendar=HolidayCalendar.WEEKENDS_ONLY,
    )
    sched = generate_cash_flow_schedule(bond)
    assert all(p.payment_date <= bond.maturity_date for p in sched)


def test_ytm_non_convergence_bounds_and_invalid_price() -> None:
    bond = _bond(settlement_date=date(2026, 1, 15))
    with pytest.raises(DomainValidationError):
        solve_ytm(bond, Decimal("-10"), price_type=PriceType.CLEAN)
    with pytest.raises(YTMConvergenceError):
        solve_ytm(bond, Decimal("100"), price_type=PriceType.CLEAN)  # implies > 100% yield


def test_malformed_csv_and_empty_dataset_rejected() -> None:
    with pytest.raises(MarketDataValidationError):
        validate_csv_payload_bytes(filename="notes.txt", raw_bytes=b"hello", max_csv_bytes=1024)
    with pytest.raises(MarketDataValidationError):
        validate_csv_payload_bytes(filename="empty.csv", raw_bytes=b"", max_csv_bytes=1024)
    with pytest.raises(MarketDataValidationError):
        parse_and_validate_market_yield_csv(
            "instrument_id,observation_date,market_yield_pct,currency,source_name,source_type\n"
        )
