"""Unit tests for YTM solver, analytical duration, convexity, and yield sensitivity."""

from datetime import date
from decimal import Decimal

import pytest
from backend.app.core.errors import YTMConvergenceError
from backend.app.domain.enums import (
    Currency,
    DayCountConvention,
    PaymentFrequency,
    PriceType,
)
from backend.app.domain.models import Bond
from backend.app.engine.duration import calculate_duration_and_convexity
from backend.app.engine.pricing import price_bond
from backend.app.engine.sensitivity import run_yield_sensitivity
from backend.app.engine.yield_solver import solve_ytm


def _sample_bond(settlement: date = date(2026, 3, 15)) -> Bond:
    return Bond(
        bond_id="RISK-TEST-1",
        name="5Y Semi-Annual Reference Bond",
        issuer="BondIQ Reference",
        currency=Currency.INR,
        face_value=Decimal("10000"),
        coupon_rate=Decimal("0.075"),
        issue_date=date(2026, 1, 15),
        settlement_date=settlement,
        maturity_date=date(2031, 1, 15),
        payment_frequency=PaymentFrequency.SEMI_ANNUAL,
        day_count_convention=DayCountConvention.ACT_ACT_ISDA,
    )


def test_ytm_solver_roundtrip_clean_and_dirty_prices() -> None:
    bond = _sample_bond(settlement=date(2026, 3, 15))
    true_yield = Decimal("0.0835")
    priced = price_bond(bond, true_yield)

    ytm_clean = solve_ytm(bond, priced.clean_price_raw, price_type=PriceType.CLEAN)
    assert ytm_clean.converged is True
    assert abs(ytm_clean.ytm - true_yield) < Decimal("1e-7")
    assert abs(ytm_clean.price_residual) < Decimal("1e-6")

    ytm_dirty = solve_ytm(bond, priced.dirty_price_raw, price_type=PriceType.DIRTY)
    assert ytm_dirty.converged is True
    assert abs(ytm_dirty.ytm - true_yield) < Decimal("1e-7")


def test_ytm_solver_rejects_impossible_target_prices() -> None:
    bond = _sample_bond(settlement=date(2026, 1, 15))
    # Above undiscounted sum of cash flows -> requires negative yield -> rejected
    with pytest.raises(YTMConvergenceError):
        solve_ytm(bond, Decimal("16000"), price_type=PriceType.DIRTY)


def test_analytical_duration_and_convexity_match_finite_differences() -> None:
    bond = _sample_bond(settlement=date(2026, 4, 10))
    y = Decimal("0.078")
    metrics = calculate_duration_and_convexity(bond, y)

    h = Decimal("0.00001")  # 0.1 bps numerical derivative check
    p0 = price_bond(bond, y).dirty_price_raw
    p_up = price_bond(bond, y + h).dirty_price_raw
    p_dn = price_bond(bond, y - h).dirty_price_raw

    fd_mod_dur = (p_dn - p_up) / (Decimal("2") * h * p0)
    fd_convexity = (p_up - Decimal("2") * p0 + p_dn) / (h * h * p0)

    assert abs(metrics.modified_duration - fd_mod_dur) < Decimal("1e-4")
    assert abs(metrics.convexity - fd_convexity) < Decimal("1e-2")
    assert metrics.macaulay_duration > metrics.modified_duration

    # Price elasticity of yield: eps_y = -ModifiedDuration * y matched numerically via repricing
    expected_analytic = (-metrics.modified_duration * y).quantize(Decimal("0.000001"))
    assert abs(metrics.price_elasticity_of_yield_analytic - expected_analytic) <= Decimal("0.000002")
    assert metrics.price_elasticity_of_yield_numerical is not None
    assert metrics.price_elasticity_of_yield_diff is not None
    assert metrics.price_elasticity_of_yield_diff < Decimal("1e-5")


def test_price_elasticity_of_yield_at_zero_yield() -> None:
    bond = _sample_bond(settlement=date(2026, 4, 10))
    metrics = calculate_duration_and_convexity(bond, Decimal("0.0"))
    assert metrics.price_elasticity_of_yield_analytic == Decimal("0.000000")
    assert metrics.price_elasticity_of_yield_numerical is None


def test_yield_sensitivity_handles_out_of_bounds_scenario_safely() -> None:
    bond = _sample_bond(settlement=date(2026, 1, 15))
    # Base yield 1.00% with -200 bps shock gives -1.00% (outside [0%, 100%])
    _, scenarios = run_yield_sensitivity(bond, Decimal("0.01"), shocks_bps=[-200, 0, 100])
    assert len(scenarios) == 3
    assert scenarios[0].is_valid is False
    assert "outside supported bounds" in (scenarios[0].error_message or "")
    assert scenarios[1].is_valid is True
    assert scenarios[2].is_valid is True
    # Convexity approximation must be closer to full repricing than duration-only for +100 bps shock
    assert abs(scenarios[2].convexity_approx_error_currency) < abs(
        scenarios[2].duration_approx_error_currency
    )
    assert scenarios[1].convexity_approx_error_currency == Decimal("0.00")
    assert scenarios[2].convexity_approx_error_currency == (
        scenarios[2].convexity_estimated_price - scenarios[2].clean_price
    ) or abs(
        scenarios[2].convexity_approx_error_currency
        - (scenarios[2].convexity_estimated_price - scenarios[2].clean_price)
    ) <= Decimal("0.01")
