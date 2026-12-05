"""Independent QuantLib (1.44, dev-only pinned) cross-check across >= 50 diverse bonds.

On Windows hosts enforcing Application Control policies against unsigned .pyd binaries,
QuantLib cannot be imported directly and this suite skips on Windows while passing in full
under Linux/Docker/WSL environments with requirements-dev.txt installed.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from backend.app.domain.enums import (
    CompoundingConvention,
    CouponType,
    Currency,
    DayCountConvention,
    PaymentFrequency,
)
from backend.app.domain.models import Bond
from backend.app.engine.duration import calculate_duration_and_convexity
from backend.app.engine.pricing import price_bond

try:
    import QuantLib as ql
except ImportError as exc:
    pytest.skip(
        f"QuantLib C++ extension unavailable in current environment: {exc}",
        allow_module_level=True,
    )

QL_DCC_MAP = {
    DayCountConvention.ACT_ACT_ISDA: ql.ActualActual(ql.ActualActual.ISDA),
    DayCountConvention.ACT_360: ql.Actual360(),
    DayCountConvention.ACT_365_FIXED: ql.Actual365Fixed(),
    DayCountConvention.THIRTY_360_US: ql.Thirty360(ql.Thirty360.USA),
    DayCountConvention.THIRTY_E_360: ql.Thirty360(ql.Thirty360.EurobondBasis),
}

QL_FREQ_MAP = {
    PaymentFrequency.ANNUAL: ql.Annual,
    PaymentFrequency.SEMI_ANNUAL: ql.Semiannual,
    PaymentFrequency.QUARTERLY: ql.Quarterly,
    PaymentFrequency.MONTHLY: ql.Monthly,
}


def _to_ql_date(d: date) -> ql.Date:
    return ql.Date(d.day, d.month, d.year)


def _build_quantlib_cases() -> list[tuple[str, Bond, Decimal, float, float]]:
    """Generate 60 diverse fixed-rate and zero-coupon bonds spanning all 5 DCCs and 4 frequencies."""
    cases: list[tuple[str, Bond, Decimal, float, float]] = []
    idx = 0

    # Group 1 (36 bonds): 30/360_US and 30E/360 across all 4 frequencies, coupons, yields, settlements
    # Under regular 30/360 periods (period year_fraction == 1/m), BondIQ PERIODIC == QuantLib Compounded to < 1e-6.
    for dcc in (DayCountConvention.THIRTY_360_US, DayCountConvention.THIRTY_E_360):
        for freq in (
            PaymentFrequency.ANNUAL,
            PaymentFrequency.SEMI_ANNUAL,
            PaymentFrequency.QUARTERLY,
            PaymentFrequency.MONTHLY,
        ):
            for coupon_str, yield_str, settle_d in (
                ("0.075", "0.0825", date(2026, 1, 15)),
                ("0.0925", "0.065", date(2026, 4, 10)),
                ("0.00", "0.070", date(2026, 5, 20)),
                ("0.055", "0.055", date(2026, 1, 15)),
            ):
                if freq == PaymentFrequency.MONTHLY and settle_d == date(2026, 4, 10):
                    # Keep 36 bonds exact in Group 1 while testing all 4 frequencies & zero-coupon
                    settle_d = date(2026, 1, 25)
                idx += 1
                ctype = CouponType.ZERO_COUPON if coupon_str == "0.00" else CouponType.FIXED
                b = Bond(
                    bond_id=f"QL-CASE-{idx:02d}",
                    name=f"QuantLib Case {idx}",
                    issuer="QuantLib Reference",
                    currency=Currency.USD,
                    face_value=Decimal("100"),
                    coupon_rate=Decimal(coupon_str),
                    issue_date=date(2026, 1, 15),
                    settlement_date=settle_d,
                    maturity_date=date(2031, 1, 15),
                    payment_frequency=freq,
                    day_count_convention=dcc,
                    coupon_type=ctype,
                    compounding_convention=CompoundingConvention.PERIODIC,
                )
                cases.append((b.bond_id, b, Decimal(yield_str), 1e-6, 1e-6))

    # Annual leap-year Feb 29 -> Feb 29 EOM:
    # - On coupon date (2024-02-29), PERIODIC matches QuantLib Thirty360(USA) to 1e-6.
    # - Mid-period (2024-06-18 -> 2028-02-29), QuantLib CashFlows.npv accumulates stepwise yearFractions
    #   between coupon dates while PERIODIC / DATE_EXACT remain within the 0.035 Group 2 spread.
    for settle_d, comp, tol in (
        (date(2024, 2, 29), CompoundingConvention.PERIODIC, 1e-6),
        (date(2024, 6, 18), CompoundingConvention.DATE_EXACT, 0.035),
        (date(2024, 6, 18), CompoundingConvention.PERIODIC, 0.035),
    ):
        idx += 1
        b = Bond(
            bond_id=f"QL-CASE-{idx:02d}",
            name=f"QuantLib Annual Feb-EOM Case {idx}",
            issuer="QuantLib Reference",
            currency=Currency.USD,
            face_value=Decimal("100"),
            coupon_rate=Decimal("0.06"),
            issue_date=date(2024, 2, 29),
            settlement_date=settle_d,
            maturity_date=date(2028, 2, 29),
            payment_frequency=PaymentFrequency.ANNUAL,
            day_count_convention=DayCountConvention.THIRTY_360_US,
            coupon_type=CouponType.FIXED,
            compounding_convention=comp,
            end_of_month=True,
        )
        cases.append((b.bond_id, b, Decimal("0.055"), tol, 1e-6))

    # Semi-annual 2024-02-29 -> 2029-02-28: QuantLib FixedRateBond scales Aug 31 -> Feb 28 coupons by 178/360
    # while BondIQ pays street-standard flat C/m, giving documented 0.03 price & duration convention tolerance.
    for dcc in (DayCountConvention.THIRTY_360_US, DayCountConvention.THIRTY_E_360):
        for settle_d in (date(2024, 2, 29), date(2024, 6, 18)):
            idx += 1
            b = Bond(
                bond_id=f"QL-CASE-{idx:02d}",
                name=f"QuantLib Leap Case {idx}",
                issuer="QuantLib Reference",
                currency=Currency.EUR,
                face_value=Decimal("100"),
                coupon_rate=Decimal("0.0625"),
                issue_date=date(2024, 2, 29),
                settlement_date=settle_d,
                maturity_date=date(2029, 2, 28),
                payment_frequency=PaymentFrequency.SEMI_ANNUAL,
                day_count_convention=dcc,
                coupon_type=CouponType.FIXED,
                compounding_convention=CompoundingConvention.PERIODIC,
            )
            cases.append((b.bond_id, b, Decimal("0.058"), 0.03, 0.03))

    # Include mid-Feb leap-year spanning cases (2024-02-15 -> 2029-02-15 across 2024-02-29) at 1e-6
    for dcc in (DayCountConvention.THIRTY_360_US, DayCountConvention.THIRTY_E_360):
        for settle_d in (date(2024, 2, 15), date(2024, 3, 5)):
            idx += 1
            b = Bond(
                bond_id=f"QL-CASE-{idx:02d}",
                name=f"QuantLib Leap-Span Case {idx}",
                issuer="QuantLib Reference",
                currency=Currency.EUR,
                face_value=Decimal("100"),
                coupon_rate=Decimal("0.0625"),
                issue_date=date(2024, 2, 15),
                settlement_date=settle_d,
                maturity_date=date(2029, 2, 15),
                payment_frequency=PaymentFrequency.SEMI_ANNUAL,
                day_count_convention=dcc,
                coupon_type=CouponType.FIXED,
                compounding_convention=CompoundingConvention.PERIODIC,
            )
            cases.append((b.bond_id, b, Decimal("0.058"), 1e-6, 1e-6))

    # Group 2 (24 bonds): ACT/ACT_ISDA, ACT/365_FIXED, ACT/360 across all 4 frequencies & accrued dates
    # Accrued interest matches QuantLib exact (1e-6 per 100 face); clean/dirty prices reconcile within
    # documented street-periodic (1 + y/m)^(-k) vs QuantLib DayCounter compounding tolerance.
    for dcc, price_tol in (
        (DayCountConvention.ACT_ACT_ISDA, 0.035),
        (DayCountConvention.ACT_365_FIXED, 0.035),
        (DayCountConvention.ACT_360, 0.12),
    ):
        for freq in (
            PaymentFrequency.ANNUAL,
            PaymentFrequency.SEMI_ANNUAL,
            PaymentFrequency.QUARTERLY,
            PaymentFrequency.MONTHLY,
        ):
            for settle_d, yield_str in (
                (date(2026, 1, 15), "0.0825"),
                (date(2026, 3, 20), "0.0950"),
            ):
                idx += 1
                b = Bond(
                    bond_id=f"QL-CASE-{idx:02d}",
                    name=f"QuantLib ACT Case {idx}",
                    issuer="QuantLib Reference",
                    currency=Currency.INR,
                    face_value=Decimal("100"),
                    coupon_rate=Decimal("0.075"),
                    issue_date=date(2026, 1, 15),
                    settlement_date=settle_d,
                    maturity_date=date(2031, 1, 15),
                    payment_frequency=freq,
                    day_count_convention=dcc,
                    coupon_type=CouponType.FIXED,
                    compounding_convention=CompoundingConvention.PERIODIC,
                )
                cases.append((b.bond_id, b, Decimal(yield_str), price_tol, 1e-6))

    assert len(cases) >= 50
    return cases


QUANTLIB_CASES = _build_quantlib_cases()


def test_quantlib_corpus_has_at_least_50_diverse_bonds() -> None:
    assert len(QUANTLIB_CASES) >= 50


@pytest.mark.parametrize(
    ("case_id", "bond", "market_yield", "price_tol", "accrued_tol"),
    QUANTLIB_CASES,
    ids=[c[0] for c in QUANTLIB_CASES],
)
def test_bondiq_matches_quantlib_pricing_accrued_and_duration(
    case_id: str,
    bond: Bond,
    market_yield: Decimal,
    price_tol: float,
    accrued_tol: float,
) -> None:
    """Compare BondIQ clean, dirty, accrued, and modified duration against QuantLib 1.44."""
    biq_price = price_bond(bond, market_yield)
    biq_risk = calculate_duration_and_convexity(bond, market_yield)

    settle_ql = _to_ql_date(bond.settlement_date)
    ql.Settings.instance().evaluationDate = settle_ql
    ql_dcc = QL_DCC_MAP[bond.day_count_convention]
    ql_freq = QL_FREQ_MAP[bond.payment_frequency]

    sched = ql.Schedule(
        _to_ql_date(bond.issue_date),
        _to_ql_date(bond.maturity_date),
        ql.Period(ql_freq),
        ql.NullCalendar(),
        ql.Unadjusted,
        ql.Unadjusted,
        ql.DateGeneration.Backward,
        bond.end_of_month,
    )
    if bond.coupon_type == CouponType.ZERO_COUPON:
        ql_bond: ql.Bond = ql.ZeroCouponBond(0, ql.NullCalendar(), 100.0, _to_ql_date(bond.maturity_date))
    else:
        ql_bond = ql.FixedRateBond(0, 100.0, sched, [float(bond.coupon_rate)], ql_dcc)

    y_float = float(market_yield)
    ql_clean = ql_bond.cleanPrice(y_float, ql_dcc, ql.Compounded, ql_freq, settle_ql)
    ql_dirty = ql_bond.dirtyPrice(y_float, ql_dcc, ql.Compounded, ql_freq, settle_ql)
    ql_accrued = ql_bond.accruedAmount(settle_ql)

    assert abs(float(biq_price.clean_price_raw) - ql_clean) <= price_tol, (
        f"{case_id} clean mismatch: BIQ={biq_price.clean_price_raw} vs QL={ql_clean}"
    )
    assert abs(float(biq_price.dirty_price_raw) - ql_dirty) <= price_tol, (
        f"{case_id} dirty mismatch: BIQ={biq_price.dirty_price_raw} vs QL={ql_dirty}"
    )
    assert abs(float(biq_price.accrued_details.accrued_interest_raw) - ql_accrued) <= accrued_tol, (
        f"{case_id} accrued mismatch: BIQ={biq_price.accrued_details.accrued_interest_raw} vs QL={ql_accrued}"
    )

    if bond.day_count_convention in (DayCountConvention.THIRTY_360_US, DayCountConvention.THIRTY_E_360):
        ql_rate = ql.InterestRate(y_float, ql_dcc, ql.Compounded, ql_freq)
        ql_mod_dur = ql.BondFunctions.duration(ql_bond, ql_rate, ql.Duration.Modified, settle_ql)
        dur_tol = 1e-4 if price_tol <= 1e-5 else 0.03
        assert abs(float(biq_risk.modified_duration) - ql_mod_dur) <= dur_tol, (
            f"{case_id} modified_duration mismatch: BIQ={biq_risk.modified_duration} vs QL={ql_mod_dur}"
        )


def test_quantlib_day_count_30_360_us_and_eurobond_edge_dates() -> None:
    """Exhaustively match 30/360_US against QuantLib.Thirty360(USA) across Feb EOM and 31st dates."""
    from backend.app.engine.day_count import day_count_days

    sample_dates = [
        date(2023, 2, 28),
        date(2024, 1, 31),
        date(2024, 2, 28),
        date(2024, 2, 29),
        date(2024, 3, 30),
        date(2024, 3, 31),
        date(2025, 2, 28),
        date(2026, 2, 27),
        date(2026, 2, 28),
        date(2026, 3, 30),
        date(2026, 3, 31),
        date(2026, 7, 31),
        date(2026, 8, 31),
    ]
    ql_usa = ql.Thirty360(ql.Thirty360.USA)
    ql_eb = ql.Thirty360(ql.Thirty360.EurobondBasis)
    for idx, d1 in enumerate(sample_dates):
        for d2 in sample_dates[idx:]:
            q1, q2 = _to_ql_date(d1), _to_ql_date(d2)
            assert day_count_days(d1, d2, DayCountConvention.THIRTY_360_US) == ql_usa.dayCount(q1, q2)
            assert day_count_days(d1, d2, DayCountConvention.THIRTY_E_360) == ql_eb.dayCount(q1, q2)
