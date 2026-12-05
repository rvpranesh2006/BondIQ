"""Unit tests for extended term-sheet conventions: 30E/360, India/US calendars, stubs, EOM, and ex-coupon."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from backend.app.domain.enums import (
    BusinessDayConvention,
    Currency,
    DayCountConvention,
    HolidayCalendar,
    PaymentFrequency,
    PriceType,
    StubType,
)
from backend.app.domain.models import Bond
from backend.app.engine.accrued_interest import calculate_accrued_interest
from backend.app.engine.calendars import adjust_business_day, is_business_day
from backend.app.engine.cashflow import generate_cash_flow_schedule
from backend.app.engine.day_count import year_fraction
from backend.app.engine.pricing import price_bond
from backend.app.engine.yield_solver import solve_ytm


def test_30e_360_eurobond_vs_30_360_us_on_31st_and_feb_eom() -> None:
    # Feb 28 (Feb EOM) -> Mar 31:
    # Under 30/360 US: D1=28 (Feb EOM) -> 30, D2=31 -> 30 => 30/360
    # Under 30E/360:   D1=28 stays 28, D2=31 -> 30 => 32/360
    d1, d2 = date(2026, 2, 28), date(2026, 3, 31)
    assert year_fraction(d1, d2, DayCountConvention.THIRTY_360_US) == Decimal(30) / Decimal(360)
    assert year_fraction(d1, d2, DayCountConvention.THIRTY_E_360) == Decimal(32) / Decimal(360)

    # Leap year Feb 29 (Feb EOM) -> Mar 31: 30/360 US gives 30/360; 30E/360 gives 31/360
    d3, d4 = date(2024, 2, 29), date(2024, 3, 31)
    assert year_fraction(d3, d4, DayCountConvention.THIRTY_360_US) == Decimal(30) / Decimal(360)
    assert year_fraction(d3, d4, DayCountConvention.THIRTY_E_360) == Decimal(31) / Decimal(360)

    # Full EOM year across Feb 29 -> Feb 28
    assert year_fraction(date(2024, 2, 29), date(2025, 2, 28), DayCountConvention.THIRTY_360_US) == Decimal("1")
    assert year_fraction(date(2024, 2, 29), date(2025, 2, 28), DayCountConvention.THIRTY_E_360) == Decimal(359) / Decimal(360)


def test_pluggable_india_and_us_calendars_and_business_day_rules() -> None:
    # 2026-08-15 is Saturday AND India Independence Day; next Monday is 2026-08-17
    aug_15 = date(2026, 8, 15)
    assert not is_business_day(aug_15, HolidayCalendar.INDIA)
    assert (
        adjust_business_day(aug_15, BusinessDayConvention.FOLLOWING, HolidayCalendar.INDIA)
        == date(2026, 8, 17)
    )
    assert (
        adjust_business_day(aug_15, BusinessDayConvention.PRECEDING, HolidayCalendar.INDIA)
        == date(2026, 8, 14)
    )

    # 2026-01-26 is Monday AND Republic Day (India holiday, NOT US holiday)
    jan_26 = date(2026, 1, 26)
    assert not is_business_day(jan_26, HolidayCalendar.INDIA)
    assert is_business_day(jan_26, HolidayCalendar.US)
    assert (
        adjust_business_day(jan_26, BusinessDayConvention.FOLLOWING, HolidayCalendar.INDIA)
        == date(2026, 1, 27)
    )

    # 2026-07-04 is Saturday -> US Independence Day observed on Friday 2026-07-03
    assert not is_business_day(date(2026, 7, 3), HolidayCalendar.US)
    assert (
        adjust_business_day(date(2026, 7, 3), BusinessDayConvention.FOLLOWING, HolidayCalendar.US)
        == date(2026, 7, 6)
    )

    # Month boundary Modified Following: 2026-01-31 is Saturday -> Following is 2026-02-02 (next month), so ModFollowing goes back to 2026-01-30
    jan_31 = date(2026, 1, 31)
    assert (
        adjust_business_day(jan_31, BusinessDayConvention.MODIFIED_FOLLOWING, HolidayCalendar.US)
        == date(2026, 1, 30)
    )


def test_end_of_month_rule_toggle() -> None:
    base = dict(
        bond_id="EOM-TEST",
        name="EOM Test",
        issuer="BondIQ",
        currency=Currency.INR,
        face_value=Decimal("10000"),
        coupon_rate=Decimal("0.08"),
        issue_date=date(2026, 2, 28),
        settlement_date=date(2026, 2, 28),
        maturity_date=date(2027, 2, 28),
        payment_frequency=PaymentFrequency.SEMI_ANNUAL,
        day_count_convention=DayCountConvention.ACT_365_FIXED,
    )
    sched_eom_on = generate_cash_flow_schedule(Bond(**base, end_of_month=True))
    sched_eom_off = generate_cash_flow_schedule(Bond(**base, end_of_month=False))

    assert sched_eom_on[0].payment_date == date(2026, 8, 31)
    assert sched_eom_off[0].payment_date == date(2026, 8, 28)


def test_short_and_long_first_and_last_stub_schedules() -> None:
    # Unaligned issue 2026-04-15 to maturity 2028-01-15 (semi-annual)
    first_kwargs = dict(
        bond_id="STUB-FIRST",
        name="Stub First",
        issuer="BondIQ",
        currency=Currency.USD,
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.06"),
        issue_date=date(2026, 4, 15),
        settlement_date=date(2026, 4, 15),
        maturity_date=date(2028, 1, 15),
        payment_frequency=PaymentFrequency.SEMI_ANNUAL,
        day_count_convention=DayCountConvention.THIRTY_360_US,
    )
    short_first = generate_cash_flow_schedule(Bond(**first_kwargs, stub_type=StubType.SHORT_FIRST))
    long_first = generate_cash_flow_schedule(Bond(**first_kwargs, stub_type=StubType.LONG_FIRST))

    assert len(short_first) == 4
    assert short_first[0].accrual_end_date == date(2026, 7, 15)
    assert short_first[0].is_stub is True
    assert short_first[0].coupon_amount == Decimal("15")  # 3M of 6% on 1000

    assert len(long_first) == 3
    assert long_first[0].accrual_end_date == date(2027, 1, 15)
    assert long_first[0].is_stub is True
    assert long_first[0].coupon_amount == Decimal("45")  # 9M of 6% on 1000

    # Forward-rolled last stubs: 2026-01-15 to 2027-10-15 (semi-annual)
    last_kwargs = dict(
        bond_id="STUB-LAST",
        name="Stub Last",
        issuer="BondIQ",
        currency=Currency.USD,
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.06"),
        issue_date=date(2026, 1, 15),
        settlement_date=date(2026, 1, 15),
        maturity_date=date(2027, 10, 15),
        payment_frequency=PaymentFrequency.SEMI_ANNUAL,
        day_count_convention=DayCountConvention.THIRTY_360_US,
    )
    short_last = generate_cash_flow_schedule(Bond(**last_kwargs, stub_type=StubType.SHORT_LAST))
    long_last = generate_cash_flow_schedule(Bond(**last_kwargs, stub_type=StubType.LONG_LAST))

    assert len(short_last) == 4
    assert short_last[-1].accrual_start_date == date(2027, 7, 15)
    assert short_last[-1].is_stub is True
    assert short_last[-1].coupon_amount == Decimal("15")

    assert len(long_last) == 3
    assert long_last[-1].accrual_start_date == date(2027, 1, 15)
    assert long_last[-1].is_stub is True
    assert long_last[-1].coupon_amount == Decimal("45")


def test_ex_coupon_window_negative_accrued_and_ytm_roundtrip() -> None:
    # Next coupon is 2026-07-15, ex_coupon_days = 7 -> 2026-07-10 is ex-coupon
    ex_bond = Bond(
        bond_id="EX-COUPON-1",
        name="Ex Coupon Test",
        issuer="BondIQ",
        currency=Currency.INR,
        face_value=Decimal("10000"),
        coupon_rate=Decimal("0.08"),
        issue_date=date(2026, 1, 15),
        settlement_date=date(2026, 7, 10),
        maturity_date=date(2031, 1, 15),
        payment_frequency=PaymentFrequency.SEMI_ANNUAL,
        day_count_convention=DayCountConvention.ACT_365_FIXED,
        ex_coupon_days=7,
    )
    acc = calculate_accrued_interest(ex_bond)
    assert acc.is_ex_coupon is True
    assert acc.accrued_interest < Decimal("0")

    priced = price_bond(ex_bond, Decimal("0.08"))
    # First future coupon is excluded from buyer's cash flows in ex-coupon window
    assert priced.cash_flows[0].coupon_amount == Decimal("0")
    assert abs(priced.dirty_price - (priced.clean_price + priced.accrued_interest)) <= Decimal("0.01")

    # YTM solver roundtrip matches ex-coupon pricing
    solved = solve_ytm(ex_bond, priced.clean_price_raw, price_type=PriceType.CLEAN)
    assert abs(solved.ytm - Decimal("0.08")) < Decimal("1e-7")
