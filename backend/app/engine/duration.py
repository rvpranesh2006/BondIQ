"""Analytical Macaulay duration, modified duration, and DV01 calculations."""

from __future__ import annotations

from decimal import Decimal

from backend.app.core.errors import PricingCalculationError
from backend.app.domain.models import Bond, DurationConvexityResult
from backend.app.domain.validation import (
    MAX_MARKET_YIELD,
    MIN_MARKET_YIELD,
    validate_bond,
    validate_market_yield,
)
from backend.app.engine.day_count import DECIMAL_CTX
from backend.app.engine.pricing import price_bond

METRIC_QUANTUM = Decimal("0.000001")
DIFF_QUANTUM = Decimal("0.00000001")


def calculate_duration_and_convexity(
    bond: Bond,
    market_yield: Decimal | float | str,
) -> DurationConvexityResult:
    """Calculate exact Macaulay duration, modified duration, convexity, DV01, and yield elasticity.

    Uses exact analytical derivatives of P(y) = sum(CF_i * (1 + y/m)^(-p_i)):
    - Macaulay Duration (years): (1 / P_dirty) * sum(t_i * PV_i)
    - Modified Duration (years): D_mac / (1 + y / m)
    - Convexity (years^2): (1 / (P_dirty * (1 + y/m)^2)) * sum(t_i * (t_i + 1/m) * PV_i)
    - DV01 (currency units per 1 bp): D_mod * P_dirty * 0.0001
    - Price Elasticity of Yield: epsilon_y = (dP / P) / (dy / y) = -ModifiedDuration * y,
      cross-checked numerically via finite-difference repricing around y.
    """
    validated_bond = validate_bond(bond)
    dec_yield = validate_market_yield(market_yield)
    pricing = price_bond(validated_bond, dec_yield)

    dirty_raw = pricing.dirty_price_raw
    if dirty_raw <= Decimal("0"):
        raise PricingCalculationError("Dirty price must be positive to compute duration and convexity.")

    periods_per_year = Decimal(validated_bond.payment_frequency.periods_per_year)
    inv_m = DECIMAL_CTX.divide(Decimal("1"), periods_per_year)
    r = DECIMAL_CTX.add(Decimal("1"), DECIMAL_CTX.divide(dec_yield, periods_per_year))

    weighted_time_sum = Decimal("0")
    convexity_weighted_sum = Decimal("0")

    for cf in pricing.cash_flows:
        t = cf.time_to_payment_years
        pv = cf.present_value
        weighted_time_sum = DECIMAL_CTX.add(weighted_time_sum, DECIMAL_CTX.multiply(t, pv))
        t_plus_inv_m = DECIMAL_CTX.add(t, inv_m)
        conv_term = DECIMAL_CTX.multiply(DECIMAL_CTX.multiply(t, t_plus_inv_m), pv)
        convexity_weighted_sum = DECIMAL_CTX.add(convexity_weighted_sum, conv_term)

    mac_dur = DECIMAL_CTX.divide(weighted_time_sum, dirty_raw)
    mod_dur = DECIMAL_CTX.divide(mac_dur, r)
    r_sq = DECIMAL_CTX.multiply(r, r)
    convexity = DECIMAL_CTX.divide(convexity_weighted_sum, DECIMAL_CTX.multiply(dirty_raw, r_sq))
    dv01 = DECIMAL_CTX.multiply(DECIMAL_CTX.multiply(mod_dur, dirty_raw), Decimal("0.0001"))

    analytic_yield_elasticity = DECIMAL_CTX.multiply(
        DECIMAL_CTX.multiply(Decimal("-1"), mod_dur),
        dec_yield,
    )
    numerical_yield_elasticity: Decimal | None = None
    yield_elasticity_diff: Decimal | None = None

    if dec_yield > MIN_MARKET_YIELD:
        h = min(Decimal("0.0001"), DECIMAL_CTX.divide(dec_yield, Decimal("10")))
        if DECIMAL_CTX.add(dec_yield, h) <= MAX_MARKET_YIELD:
            p_up = price_bond(validated_bond, DECIMAL_CTX.add(dec_yield, h)).dirty_price_raw
            p_dn = price_bond(validated_bond, DECIMAL_CTX.subtract(dec_yield, h)).dirty_price_raw
            rel_dp = DECIMAL_CTX.divide(DECIMAL_CTX.subtract(p_up, p_dn), dirty_raw)
            rel_dy = DECIMAL_CTX.divide(DECIMAL_CTX.multiply(Decimal("2"), h), dec_yield)
        else:
            h_back = min(Decimal("0.0001"), dec_yield)
            p_dn = price_bond(validated_bond, DECIMAL_CTX.subtract(dec_yield, h_back)).dirty_price_raw
            rel_dp = DECIMAL_CTX.divide(DECIMAL_CTX.subtract(dirty_raw, p_dn), dirty_raw)
            rel_dy = DECIMAL_CTX.divide(h_back, dec_yield)
        num_raw = DECIMAL_CTX.divide(rel_dp, rel_dy)
        diff_raw = abs(DECIMAL_CTX.subtract(analytic_yield_elasticity, num_raw))
        numerical_yield_elasticity = num_raw.quantize(METRIC_QUANTUM, context=DECIMAL_CTX)
        yield_elasticity_diff = diff_raw.quantize(DIFF_QUANTUM, context=DECIMAL_CTX)

    return DurationConvexityResult(
        market_yield=dec_yield,
        dirty_price=pricing.dirty_price,
        clean_price=pricing.clean_price,
        macaulay_duration=mac_dur.quantize(METRIC_QUANTUM, context=DECIMAL_CTX),
        modified_duration=mod_dur.quantize(METRIC_QUANTUM, context=DECIMAL_CTX),
        convexity=convexity.quantize(METRIC_QUANTUM, context=DECIMAL_CTX),
        dv01=dv01.quantize(METRIC_QUANTUM, context=DECIMAL_CTX),
        compounding_convention=validated_bond.compounding_convention.value,
        price_elasticity_of_yield_analytic=analytic_yield_elasticity.quantize(
            METRIC_QUANTUM, context=DECIMAL_CTX
        ),
        price_elasticity_of_yield_numerical=numerical_yield_elasticity,
        price_elasticity_of_yield_diff=yield_elasticity_diff,
    )


def calculate_duration(bond: Bond, market_yield: Decimal | float | str) -> DurationConvexityResult:
    """Compute duration metrics (wrapper returning full DurationConvexityResult)."""
    return calculate_duration_and_convexity(bond, market_yield)
