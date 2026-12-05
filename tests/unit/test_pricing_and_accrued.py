"""Unit tests for worked DCF pricing example, accrued interest, and clean/dirty identity."""

from datetime import date
from decimal import Decimal

from backend.app.domain.enums import (
    CouponType,
    Currency,
    DayCountConvention,
    PaymentFrequency,
)
from backend.app.domain.models import Bond
from backend.app.engine.accrued_interest import calculate_accrued_interest
from backend.app.engine.pricing import price_bond


def test_worked_example_10000_8pct_5yr_annual_at_10pct_yield() -> None:
    """Verify worked example: Face=10,000, Coupon=8%, 5y Annual, Yield=10%."""
    bond = Bond(
        bond_id="WORKED-EX-1",
        name="Worked Example 8% 2031",
        issuer="BondIQ Reference",
        currency=Currency.INR,
        face_value=Decimal("10000"),
        coupon_rate=Decimal("0.08"),
        issue_date=date(2026, 1, 15),
        settlement_date=date(2026, 1, 15),
        maturity_date=date(2031, 1, 15),
        payment_frequency=PaymentFrequency.ANNUAL,
        day_count_convention=DayCountConvention.ACT_ACT_ISDA,
    )
    result = price_bond(bond, Decimal("0.10"))

    # Exact textbook DCF: 800 * sum(1.1^-k, k=1..5) + 10000 * 1.1^-5 = 9241.842646...
    assert result.accrued_interest == Decimal("0.00")
    assert result.dirty_price == Decimal("9241.84")
    assert result.clean_price == Decimal("9241.84")
    assert result.price_per_100 == Decimal("92.418426")
    assert result.total_coupon_pv == Decimal("3032.63")
    assert result.principal_pv == Decimal("6209.21")
    assert result.explanation.price_classification == "Discount"
    assert len(result.cash_flows) == 5


def test_par_bond_prices_at_par_on_coupon_date() -> None:
    bond = Bond(
        bond_id="PAR-TEST",
        name="Par Bond",
        issuer="BondIQ Reference",
        currency=Currency.USD,
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.065"),
        issue_date=date(2025, 5, 1),
        settlement_date=date(2026, 5, 1),
        maturity_date=date(2030, 5, 1),
        payment_frequency=PaymentFrequency.SEMI_ANNUAL,
        day_count_convention=DayCountConvention.THIRTY_360_US,
    )
    result = price_bond(bond, Decimal("0.065"))
    assert result.accrued_interest == Decimal("0.00")
    assert result.dirty_price == Decimal("1000.00")
    assert result.clean_price == Decimal("1000.00")
    assert result.explanation.price_classification == "At Par"


def test_premium_bond_explanation_and_price_above_face() -> None:
    bond = Bond(
        bond_id="PREM-TEST",
        name="Premium Bond",
        issuer="BondIQ Reference",
        currency=Currency.INR,
        face_value=Decimal("10000"),
        coupon_rate=Decimal("0.09"),
        issue_date=date(2026, 1, 15),
        settlement_date=date(2026, 1, 15),
        maturity_date=date(2031, 1, 15),
        payment_frequency=PaymentFrequency.SEMI_ANNUAL,
        day_count_convention=DayCountConvention.ACT_365_FIXED,
    )
    result = price_bond(bond, Decimal("0.06"))
    assert result.clean_price > Decimal("10000.00")
    assert result.explanation.price_classification == "Premium"
    assert "exceeds the current market yield" in result.explanation.summary_text


def test_accrued_interest_differs_across_day_count_conventions() -> None:
    base_kwargs = dict(
        bond_id="ACC-DCC",
        name="Accrued DCC Comparison",
        issuer="BondIQ Reference",
        currency=Currency.USD,
        face_value=Decimal("100000"),
        coupon_rate=Decimal("0.06"),
        issue_date=date(2024, 1, 15),
        settlement_date=date(2024, 4, 15),  # 91 actual days in leap year 2024, 90 in 30/360
        maturity_date=date(2029, 1, 15),
        payment_frequency=PaymentFrequency.SEMI_ANNUAL,
    )
    acc_360 = calculate_accrued_interest(
        Bond(**base_kwargs, day_count_convention=DayCountConvention.ACT_360)
    )
    acc_365 = calculate_accrued_interest(
        Bond(**base_kwargs, day_count_convention=DayCountConvention.ACT_365_FIXED)
    )
    acc_isda = calculate_accrued_interest(
        Bond(**base_kwargs, day_count_convention=DayCountConvention.ACT_ACT_ISDA)
    )
    acc_30_360 = calculate_accrued_interest(
        Bond(**base_kwargs, day_count_convention=DayCountConvention.THIRTY_360_US)
    )

    assert acc_360.accrued_interest == Decimal("1516.67")  # 100000 * 0.06 * 91 / 360
    assert acc_365.accrued_interest == Decimal("1495.89")  # 100000 * 0.06 * 91 / 365
    assert acc_isda.accrued_interest == Decimal("1491.80")  # 100000 * 0.06 * 91 / 366 (leap year 2024)
    assert acc_30_360.accrued_interest == Decimal("1500.00")  # 100000 * 0.06 * 90 / 360


def test_zero_coupon_bond_has_zero_accrued_and_exact_discount() -> None:
    bond = Bond(
        bond_id="ZERO-1",
        name="5Y Zero Coupon",
        issuer="BondIQ Reference",
        currency=Currency.INR,
        face_value=Decimal("10000"),
        coupon_rate=Decimal("0"),
        issue_date=date(2026, 1, 15),
        settlement_date=date(2026, 7, 15),  # Mid-period, still zero accrued
        maturity_date=date(2031, 1, 15),
        payment_frequency=PaymentFrequency.ANNUAL,
        day_count_convention=DayCountConvention.ACT_ACT_ISDA,
        coupon_type=CouponType.ZERO_COUPON,
    )
    result = price_bond(bond, Decimal("0.08"))
    assert result.accrued_interest == Decimal("0.00")
    assert result.dirty_price == result.clean_price
    assert result.total_coupon_pv == Decimal("0.00")
