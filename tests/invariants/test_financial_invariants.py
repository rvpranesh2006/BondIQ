"""Dedicated deterministic financial invariant tests (including Hypothesis property tests)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from backend.app.core.errors import DomainValidationError
from backend.app.demand.elasticity import evaluate_demand_scenario
from backend.app.domain.enums import (
    CompoundingConvention,
    CouponType,
    Currency,
    DayCountConvention,
    MarketDataSourceType,
    PaymentFrequency,
    PriceType,
)
from backend.app.domain.models import Bond
from backend.app.domain.validation import validate_bond, validate_market_yield
from backend.app.engine.batch_pricing import price_bonds_decimal, price_bonds_vectorized_numpy
from backend.app.engine.cashflow import generate_cash_flow_schedule
from backend.app.engine.day_count import year_fraction
from backend.app.engine.duration import calculate_duration_and_convexity
from backend.app.engine.pricing import price_bond
from backend.app.engine.yield_solver import solve_ytm
from backend.app.market.data_validation import parse_and_validate_market_yield_csv
from hypothesis import given
from hypothesis import settings as hyp_settings
from hypothesis import strategies as st

frequencies_st = st.sampled_from(list(PaymentFrequency))
dcc_st = st.sampled_from(list(DayCountConvention))
currency_st = st.sampled_from([Currency.INR, Currency.USD, Currency.EUR, Currency.GBP])


def _build_valid_bond(
    *,
    face: Decimal = Decimal("10000"),
    coupon: Decimal = Decimal("0.08"),
    years: int = 5,
    settle_offset_days: int = 0,
    freq: PaymentFrequency = PaymentFrequency.SEMI_ANNUAL,
    dcc: DayCountConvention = DayCountConvention.ACT_ACT_ISDA,
    currency: Currency = Currency.INR,
) -> Bond:
    issue = date(2026, 1, 15)
    maturity = date(2026 + years, 1, 15)
    settlement = issue + timedelta(days=settle_offset_days)
    if settlement >= maturity:
        settlement = issue
    return Bond(
        bond_id="INV-BOND",
        name="Invariant Bond",
        issuer="BondIQ Test",
        currency=currency,
        face_value=face,
        coupon_rate=coupon,
        issue_date=issue,
        settlement_date=settlement,
        maturity_date=maturity,
        payment_frequency=freq,
        day_count_convention=dcc,
    )


@given(
    face=st.decimals(min_value="100", max_value="1000000", places=2),
    coupon=st.decimals(min_value="0.00", max_value="0.20", places=4),
    years=st.integers(min_value=1, max_value=15),
    settle_days=st.integers(min_value=0, max_value=300),
    y_low=st.decimals(min_value="0.001", max_value="0.12", places=4),
    delta_y=st.decimals(min_value="0.001", max_value="0.10", places=4),
    freq=frequencies_st,
    dcc=dcc_st,
)
@hyp_settings(max_examples=50, deadline=None)
def test_invariants_1_2_4_8_10_11_yield_monotonicity_and_price_identity(
    face: Decimal,
    coupon: Decimal,
    years: int,
    settle_days: int,
    y_low: Decimal,
    delta_y: Decimal,
    freq: PaymentFrequency,
    dcc: DayCountConvention,
) -> None:
    """Invariants 1, 2, 4, 8, 10, 11: monotonicity, dirty=clean+accrued, positive DF, determinism, PV sum."""
    bond = _build_valid_bond(
        face=face, coupon=coupon, years=years, settle_offset_days=settle_days, freq=freq, dcc=dcc
    )
    y_high = y_low + delta_y

    res_low_1 = price_bond(bond, y_low)
    res_low_2 = price_bond(bond, y_low)
    res_high = price_bond(bond, y_high)

    # Invariant 10: determinism
    assert res_low_1.dirty_price == res_low_2.dirty_price
    assert res_low_1.clean_price == res_low_2.clean_price

    # Invariants 1 & 2: inverse price-yield relationship (strict on raw unrounded Decimal)
    assert res_high.dirty_price_raw < res_low_1.dirty_price_raw
    assert res_high.clean_price_raw < res_low_1.clean_price_raw

    # Invariant 4: dirty == clean + accrued (within 1e-20 Decimal ULP tolerance and <= 0.01 currency unit)
    assert abs(
        res_low_1.dirty_price_raw
        - (res_low_1.clean_price_raw + res_low_1.accrued_details.accrued_interest_raw)
    ) < Decimal("1e-20")
    assert abs(res_low_1.dirty_price - (res_low_1.clean_price + res_low_1.accrued_interest)) <= Decimal("0.01")

    # Invariant 8: all discount factors strictly positive
    assert all(cf.discount_factor > Decimal("0") for cf in res_low_1.cash_flows)

    # Invariant 11: sum of PVs matches dirty price within currency rounding tolerance (0.01)
    pv_sum = sum((cf.present_value for cf in res_low_1.cash_flows), Decimal("0"))
    assert abs(pv_sum - res_low_1.dirty_price_raw) < Decimal("1e-20")
    assert abs(pv_sum - res_low_1.dirty_price) <= Decimal("0.01")


@given(
    face=st.decimals(min_value="100", max_value="500000", places=2),
    rate=st.decimals(min_value="0.01", max_value="0.18", places=4),
    years=st.integers(min_value=1, max_value=15),
    freq=frequencies_st,
    dcc=dcc_st,
)
@hyp_settings(max_examples=40, deadline=None)
def test_invariant_3_par_bond_prices_at_face_when_coupon_equals_yield(
    face: Decimal,
    rate: Decimal,
    years: int,
    freq: PaymentFrequency,
    dcc: DayCountConvention,
) -> None:
    """Invariant 3: coupon == yield on coupon date prices at face value."""
    bond = _build_valid_bond(
        face=face, coupon=rate, years=years, settle_offset_days=0, freq=freq, dcc=dcc
    )
    res = price_bond(bond, rate)
    assert abs(res.clean_price - face) <= Decimal("0.01")
    assert abs(res.dirty_price - face) <= Decimal("0.01")


@given(
    years=st.integers(min_value=1, max_value=20),
    freq=frequencies_st,
    dcc=dcc_st,
)
@hyp_settings(max_examples=40, deadline=None)
def test_invariants_5_6_7_9_cashflow_schedule_structural_rules(
    years: int,
    freq: PaymentFrequency,
    dcc: DayCountConvention,
) -> None:
    """Invariants 5, 6, 7, 9: chronological, single principal redemption, no post-maturity CF, every CF included once."""
    bond = _build_valid_bond(years=years, settle_offset_days=0, freq=freq, dcc=dcc)
    schedule = generate_cash_flow_schedule(bond)
    priced = price_bond(bond, Decimal("0.08"))

    # Invariant 5: strictly chronological payment dates
    pay_dates = [p.payment_date for p in schedule]
    assert pay_dates == sorted(pay_dates)
    assert len(set(pay_dates)) == len(pay_dates)

    # Invariant 6: principal redeemed exactly once (sum == face_value, only final row > 0)
    principal_flows = [p.principal_amount for p in schedule]
    assert sum(principal_flows, Decimal("0")) == bond.face_value
    assert all(p == Decimal("0") for p in principal_flows[:-1])
    assert principal_flows[-1] == bond.face_value

    # Invariant 7: no cash flow after maturity
    assert all(p.payment_date <= bond.maturity_date for p in schedule)

    # Invariant 9: every valid future cash flow included exactly once
    assert len(priced.cash_flows) == len(schedule)
    assert [cf.payment_date for cf in priced.cash_flows] == pay_dates


@given(
    coupon=st.decimals(min_value="0.01", max_value="0.15", places=4),
    target_yield=st.decimals(min_value="0.005", max_value="0.20", places=4),
    settle_days=st.integers(min_value=0, max_value=180),
    freq=frequencies_st,
)
@hyp_settings(max_examples=30, deadline=None)
def test_invariant_12_ytm_solver_roundtrip(
    coupon: Decimal,
    target_yield: Decimal,
    settle_days: int,
    freq: PaymentFrequency,
) -> None:
    """Invariant 12: YTM solver recovers pricing yield and reproduces target price within tolerance."""
    bond = _build_valid_bond(
        face=Decimal("10000"),
        coupon=coupon,
        years=5,
        settle_offset_days=settle_days,
        freq=freq,
    )
    priced = price_bond(bond, target_yield)
    solved = solve_ytm(bond, priced.clean_price_raw, price_type=PriceType.CLEAN)
    assert solved.converged is True
    assert abs(solved.ytm - target_yield) <= Decimal("1e-7")
    assert abs(solved.price_residual) <= Decimal("1e-6")
    repriced = price_bond(bond, solved.ytm)
    rel_roundtrip_err = abs(repriced.clean_price_raw - priced.clean_price_raw) / bond.face_value
    assert rel_roundtrip_err < Decimal("1e-8")


def test_invariant_13_day_count_determinism() -> None:
    """Invariant 13: day-count outputs are strictly deterministic."""
    d1, d2 = date(2024, 2, 29), date(2026, 8, 31)
    for dcc in DayCountConvention:
        assert year_fraction(d1, d2, dcc) == year_fraction(d1, d2, dcc)


def test_invariant_14_invalid_inputs_rejected_never_silently_adjusted() -> None:
    """Invariant 14: invalid inputs raise validation errors instead of silent adjustment."""
    base = _build_valid_bond()
    with pytest.raises(DomainValidationError):
        validate_bond(
            Bond(
                **{**base.__dict__, "face_value": Decimal("-100")}
            )
        )
    with pytest.raises(DomainValidationError):
        validate_bond(
            Bond(
                **{**base.__dict__, "coupon_rate": Decimal("1.5")}
            )
        )
    with pytest.raises(DomainValidationError):
        validate_bond(
            Bond(
                **{**base.__dict__, "settlement_date": base.maturity_date}
            )
        )
    with pytest.raises(DomainValidationError):
        validate_bond(
            Bond(
                **{**base.__dict__, "coupon_type": CouponType.ZERO_COUPON, "coupon_rate": Decimal("0.05")}
            )
        )
    with pytest.raises(DomainValidationError):
        validate_market_yield("-0.02")


def test_invariant_15_16_17_csv_provenance_and_demand_labels() -> None:
    """Invariants 15, 16, 17: malformed CSV rejected, synthetic provenance explicit, demand labelled modelled."""
    bad_csv = (
        "instrument_id,observation_date,market_yield_pct,currency,source_name,source_type\n"
        "BAD,2026-99-99,abc,ZZZ,Test,external_imported\n"
    )
    valid, errors, total = parse_and_validate_market_yield_csv(bad_csv)
    assert total == 1
    assert len(valid) == 0
    assert len(errors) == 1

    # Synthetic sample data classification is explicit
    assert MarketDataSourceType.SYNTHETIC_DEMO.value == "synthetic_demo"
    assert MarketDataSourceType.SYNTHETIC_DEMO != MarketDataSourceType.EXTERNAL_IMPORTED

    demand = evaluate_demand_scenario(
        reference_price=Decimal("100"),
        reference_demand=Decimal("1000"),
        elasticity=Decimal("-1.2"),
        scenario_price=Decimal("98"),
    )
    assert demand.is_modelled is True
    assert "not an observed order book" in demand.model_disclaimer


def test_invariant_18_strict_yield_monotonicity_ladder() -> None:
    """Invariant 18: across a broad yield ladder, dirty and clean prices strictly decrease."""
    bond = _build_valid_bond(years=10, settle_offset_days=45, freq=PaymentFrequency.SEMI_ANNUAL)
    zero = Bond(
        **{
            **_build_valid_bond(years=7, coupon=Decimal("0"), freq=PaymentFrequency.ANNUAL).__dict__,
            "coupon_type": CouponType.ZERO_COUPON,
        }
    )
    ladder = [Decimal("0.0"), Decimal("0.01"), Decimal("0.05"), Decimal("0.10"), Decimal("0.25"), Decimal("0.50"), Decimal("0.95")]
    for b in (bond, zero):
        prices = [price_bond(b, y) for y in ladder]
        for earlier, later in zip(prices, prices[1:], strict=False):
            assert later.dirty_price_raw < earlier.dirty_price_raw
            assert later.clean_price_raw < earlier.clean_price_raw


def test_invariant_19_zero_coupon_exact_discount_and_zero_accrued_on_coupon_date() -> None:
    """Invariant 19: zero-coupon bonds match exact DCF formula and accrued is zero on coupon dates."""
    for comp in (CompoundingConvention.PERIODIC, CompoundingConvention.DATE_EXACT):
        zc = Bond(
            bond_id=f"ZC-{comp.value}",
            name="Zero Coupon Exact Check",
            issuer="BondIQ Test",
            currency=Currency.INR,
            face_value=Decimal("10000"),
            coupon_rate=Decimal("0"),
            issue_date=date(2026, 1, 15),
            settlement_date=date(2026, 1, 15),
            maturity_date=date(2031, 1, 15),
            payment_frequency=PaymentFrequency.SEMI_ANNUAL,
            day_count_convention=DayCountConvention.THIRTY_360_US,
            coupon_type=CouponType.ZERO_COUPON,
            compounding_convention=comp,
        )
        y = Decimal("0.08")
        res = price_bond(zc, y)
        assert res.accrued_interest == Decimal("0.00")
        assert res.dirty_price == res.clean_price
        # 5 years semi-annual = 10 periods -> 10000 / (1 + 0.04)^10
        expected_raw = Decimal("10000") * ((Decimal("1") + Decimal("0.04")) ** -10)
        assert abs(res.dirty_price_raw - expected_raw) < Decimal("1e-8")

    # Regular coupon bond settling on an interior coupon date must have exactly zero accrued
    coupon_bond = _build_valid_bond(years=5, settle_offset_days=0, freq=PaymentFrequency.SEMI_ANNUAL)
    interior_coupon_bond = coupon_bond.with_settlement_date(date(2026, 7, 15))
    interior_res = price_bond(interior_coupon_bond, Decimal("0.08"))
    assert interior_res.accrued_interest == Decimal("0.00")
    assert interior_res.accrued_details.is_on_coupon_date is True
    assert interior_res.dirty_price == interior_res.clean_price


def test_invariant_20_determinism_1000_identical_calls() -> None:
    """Invariant 20: 1000 identical calls produce bit-for-bit identical Decimal pricing, risk, and YTM."""
    bond = _build_valid_bond(years=6, settle_offset_days=72, freq=PaymentFrequency.QUARTERLY)
    y = Decimal("0.0825")
    baseline = price_bond(bond, y)
    outcomes = set()
    for _ in range(1000):
        cur = price_bond(bond, y)
        outcomes.add(
            (cur.clean_price_raw, cur.dirty_price_raw, cur.accrued_details.accrued_interest_raw)
        )
    assert len(outcomes) == 1

    risk_outcomes = {
        (
            r.modified_duration,
            r.macaulay_duration,
            r.convexity,
            r.price_elasticity_of_yield_analytic,
        )
        for r in (calculate_duration_and_convexity(bond, y) for _ in range(50))
    }
    assert len(risk_outcomes) == 1

    ytm_outcomes = {solve_ytm(bond, baseline.clean_price_raw, price_type=PriceType.CLEAN).ytm for _ in range(25)}
    assert len(ytm_outcomes) == 1


def test_invariant_21_day_count_leap_years_and_31st_dates_all_conventions() -> None:
    """Invariant 21: all 5 day-count conventions produce exact handbook values across Feb 29 & 31st dates."""
    # Feb 29 leap day -> non-leap year transition (2024-02-29 to 2025-03-01)
    # Days in 2024: 366 - (31+29) + 1 = 307 days (from Feb 29 inclusive to Dec 31 = 307 days)
    # Wait: 2024-02-29 to 2025-01-01 = 307 days in leap year 2024 (/366); 2025-01-01 to 2025-03-01 = 59 days (/365) -> total 366 days
    d_leap = date(2024, 2, 29)
    d_next = date(2025, 3, 1)
    assert year_fraction(d_leap, d_next, DayCountConvention.ACT_360) == Decimal(366) / Decimal(360)
    assert year_fraction(d_leap, d_next, DayCountConvention.ACT_365_FIXED) == Decimal(366) / Decimal(365)
    expected_isda = (Decimal(307) / Decimal(366)) + (Decimal(59) / Decimal(365))
    assert abs(year_fraction(d_leap, d_next, DayCountConvention.ACT_ACT_ISDA) - expected_isda) < Decimal("1e-24")

    # Feb EOM & 31st-of-month distinction between 30/360 US (SIA/NASD) and 30E/360 (Eurobond)
    assert year_fraction(date(2024, 2, 29), date(2024, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal(30) / Decimal(360)
    assert year_fraction(date(2024, 2, 29), date(2024, 3, 31), DayCountConvention.THIRTY_E_360) == Decimal(31) / Decimal(360)
    assert year_fraction(date(2024, 2, 29), date(2025, 2, 28), DayCountConvention.THIRTY_360_US) == Decimal("1")
    assert year_fraction(date(2024, 2, 29), date(2025, 2, 28), DayCountConvention.THIRTY_E_360) == Decimal(359) / Decimal(360)
    assert year_fraction(date(2026, 7, 31), date(2026, 8, 31), DayCountConvention.THIRTY_360_US) == Decimal(30) / Decimal(360)
    assert year_fraction(date(2026, 7, 31), date(2026, 8, 31), DayCountConvention.THIRTY_E_360) == Decimal(30) / Decimal(360)
    assert year_fraction(date(2026, 3, 30), date(2026, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal("0")
    assert year_fraction(date(2026, 3, 30), date(2026, 3, 31), DayCountConvention.THIRTY_E_360) == Decimal("0")


def test_invariant_22_invalid_inputs_rejected_including_over_100y_maturity() -> None:
    """Invariant 22: negative yields, zero/neg face, >100y maturity, and bad dates reject cleanly."""
    base = _build_valid_bond()
    for bad_kwargs in (
        {"face_value": Decimal("0")},
        {"face_value": Decimal("-100")},
        {"maturity_date": date(2127, 1, 15)},  # > 100y from 2026-01-15
        {"maturity_date": date(2026, 1, 15)},  # == issue_date
        {"settlement_date": date(2025, 12, 31)},  # before issue
        {"settlement_date": date(2031, 1, 15)},  # == maturity
        {"ex_coupon_days": -1},
        {"ex_coupon_days": 31},
    ):
        with pytest.raises(DomainValidationError):
            validate_bond(Bond(**{**base.__dict__, **bad_kwargs}))

    with pytest.raises(DomainValidationError):
        validate_market_yield("-0.0001")
    with pytest.raises(DomainValidationError):
        validate_market_yield("1.0001")


def test_invariant_23_batch_parity_with_single_pricing() -> None:
    """Invariant 23: single pricing matches batch Decimal exact and batch NumPy within tolerance."""
    bonds_and_yields = [
        (_build_valid_bond(years=5, settle_offset_days=30 * i, freq=f, dcc=d), Decimal("0.0785"))
        for i, f in enumerate(PaymentFrequency)
        for d in DayCountConvention
    ]
    single_results = [price_bond(b, y) for b, y in bonds_and_yields]
    batch_dec = price_bonds_decimal(bonds_and_yields)
    batch_np = price_bonds_vectorized_numpy(bonds_and_yields)

    for s, bd, bn in zip(single_results, batch_dec, batch_np, strict=True):
        assert bd.clean_price == s.clean_price
        assert bd.dirty_price == s.dirty_price
        assert abs(bn.clean_price - s.clean_price) <= Decimal("0.01")
        assert abs(bn.dirty_price - s.dirty_price) <= Decimal("0.01")
