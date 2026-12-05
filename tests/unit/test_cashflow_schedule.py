"""Unit tests for cash-flow schedule generation, leap years, stubs, and month-end rules."""

from datetime import date
from decimal import Decimal

from backend.app.domain.enums import (
    CouponType,
    Currency,
    DayCountConvention,
    PaymentFrequency,
)
from backend.app.domain.models import Bond
from backend.app.engine.cashflow import generate_cash_flow_schedule


def _make_bond(
    *,
    issue_date: date,
    settlement_date: date,
    maturity_date: date,
    frequency: PaymentFrequency = PaymentFrequency.SEMI_ANNUAL,
    coupon_rate: Decimal = Decimal("0.08"),
    coupon_type: CouponType = CouponType.FIXED,
    dcc: DayCountConvention = DayCountConvention.ACT_365_FIXED,
) -> Bond:
    return Bond(
        bond_id="TEST-SCHED-1",
        name="Schedule Test Bond",
        issuer="BondIQ Test",
        currency=Currency.INR,
        face_value=Decimal("10000"),
        coupon_rate=coupon_rate,
        issue_date=issue_date,
        settlement_date=settlement_date,
        maturity_date=maturity_date,
        payment_frequency=frequency,
        day_count_convention=dcc,
        coupon_type=coupon_type,
    )


def test_regular_semi_annual_schedule() -> None:
    bond = _make_bond(
        issue_date=date(2026, 1, 15),
        settlement_date=date(2026, 1, 15),
        maturity_date=date(2028, 1, 15),
        frequency=PaymentFrequency.SEMI_ANNUAL,
    )
    sched = generate_cash_flow_schedule(bond)
    assert len(sched) == 4
    assert [p.payment_date for p in sched] == [
        date(2026, 7, 15),
        date(2027, 1, 15),
        date(2027, 7, 15),
        date(2028, 1, 15),
    ]
    assert all(p.coupon_amount == Decimal("400") for p in sched)
    assert [p.principal_amount for p in sched] == [
        Decimal("0"),
        Decimal("0"),
        Decimal("0"),
        Decimal("10000"),
    ]


def test_leap_year_feb_29_maturity_and_month_end_sticky() -> None:
    # Leap year Feb 29 maturity with annual payments -> non-leap years clamp to Feb 28, leap year hits Feb 29
    bond = _make_bond(
        issue_date=date(2024, 2, 29),
        settlement_date=date(2024, 2, 29),
        maturity_date=date(2028, 2, 29),
        frequency=PaymentFrequency.ANNUAL,
    )
    sched = generate_cash_flow_schedule(bond)
    assert [p.payment_date for p in sched] == [
        date(2025, 2, 28),
        date(2026, 2, 28),
        date(2027, 2, 28),
        date(2028, 2, 29),
    ]


def test_monthly_end_of_month_schedule_avoids_invalid_feb_30() -> None:
    bond = _make_bond(
        issue_date=date(2026, 1, 31),
        settlement_date=date(2026, 1, 31),
        maturity_date=date(2026, 5, 31),
        frequency=PaymentFrequency.MONTHLY,
    )
    sched = generate_cash_flow_schedule(bond)
    assert [p.payment_date for p in sched] == [
        date(2026, 2, 28),
        date(2026, 3, 31),
        date(2026, 4, 30),
        date(2026, 5, 31),
    ]


def test_short_first_stub_schedule() -> None:
    # Issue date 2026-03-01, maturity 2028-01-15 annual -> short first stub [2026-03-01, 2027-01-15]
    bond = _make_bond(
        issue_date=date(2026, 3, 1),
        settlement_date=date(2026, 3, 1),
        maturity_date=date(2028, 1, 15),
        frequency=PaymentFrequency.ANNUAL,
        dcc=DayCountConvention.ACT_365_FIXED,
    )
    sched = generate_cash_flow_schedule(bond)
    assert len(sched) == 2
    assert sched[0].is_stub is True
    assert sched[0].accrual_start_date == date(2026, 3, 1)
    assert sched[0].accrual_end_date == date(2027, 1, 15)
    assert sched[0].coupon_amount < Decimal("800")
    assert sched[1].is_stub is False
    assert sched[1].coupon_amount == Decimal("800")


def test_quarterly_and_zero_coupon_schedules() -> None:
    q_bond = _make_bond(
        issue_date=date(2026, 1, 1),
        settlement_date=date(2026, 1, 1),
        maturity_date=date(2027, 1, 1),
        frequency=PaymentFrequency.QUARTERLY,
    )
    q_sched = generate_cash_flow_schedule(q_bond)
    assert len(q_sched) == 4
    assert all(p.coupon_amount == Decimal("200") for p in q_sched)

    z_bond = _make_bond(
        issue_date=date(2026, 1, 1),
        settlement_date=date(2026, 1, 1),
        maturity_date=date(2031, 1, 1),
        frequency=PaymentFrequency.ANNUAL,
        coupon_rate=Decimal("0"),
        coupon_type=CouponType.ZERO_COUPON,
    )
    z_sched = generate_cash_flow_schedule(z_bond)
    assert len(z_sched) == 1
    assert z_sched[0].coupon_amount == Decimal("0")
    assert z_sched[0].principal_amount == Decimal("10000")
