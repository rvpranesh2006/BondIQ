"""Yield stress testing and price-vs-yield curve engine using full repricing."""

from __future__ import annotations

from decimal import Decimal

from backend.app.core.errors import BondIQError
from backend.app.domain.models import Bond, DurationConvexityResult, YieldScenarioPoint
from backend.app.domain.validation import (
    MAX_MARKET_YIELD,
    MIN_MARKET_YIELD,
    validate_bond,
    validate_market_yield,
)
from backend.app.engine.accrued_interest import quantize_currency
from backend.app.engine.convexity import estimate_price_change
from backend.app.engine.day_count import DECIMAL_CTX
from backend.app.engine.duration import calculate_duration_and_convexity
from backend.app.engine.pricing import price_bond

DEFAULT_SHOCK_BPS: tuple[int, ...] = (-200, -100, -50, 0, 50, 100, 200)
PCT_QUANTUM = Decimal("0.0001")


def _format_shock_label(shock_bps: int) -> str:
    if shock_bps == 0:
        return "Base Yield (0 bps)"
    sign = "+" if shock_bps > 0 else ""
    return f"Yield {sign}{shock_bps} bps"


def run_yield_sensitivity(
    bond: Bond,
    base_yield: Decimal | float | str,
    shocks_bps: list[int] | tuple[int, ...] | None = None,
) -> tuple[DurationConvexityResult, tuple[YieldScenarioPoint, ...]]:
    """Run full-repricing stress scenarios and compare against analytical Taylor approximations.

    Every valid scenario invokes the real DCF pricing engine (price_bond).
    Scenarios whose shocked yield falls outside [0.0, 1.0] are safely captured with is_valid=False
    and an explicit error_message rather than silently clamping or failing the whole batch.
    """
    validated_bond = validate_bond(bond)
    dec_base_yield = validate_market_yield(base_yield, "base_yield")
    base_pricing = price_bond(validated_bond, dec_base_yield)
    base_metrics = calculate_duration_and_convexity(validated_bond, dec_base_yield)

    shock_list = tuple(shocks_bps) if shocks_bps is not None else DEFAULT_SHOCK_BPS
    scenarios: list[YieldScenarioPoint] = []

    for shock_bps in shock_list:
        label = _format_shock_label(shock_bps)
        delta_yield = DECIMAL_CTX.divide(Decimal(shock_bps), Decimal("10000"))
        scenario_yield = DECIMAL_CTX.add(dec_base_yield, delta_yield)

        if scenario_yield < MIN_MARKET_YIELD or scenario_yield > MAX_MARKET_YIELD:
            scenarios.append(
                YieldScenarioPoint(
                    label=label,
                    shock_bps=shock_bps,
                    scenario_yield=scenario_yield,
                    is_valid=False,
                    error_message=(
                        f"Scenario yield {(scenario_yield * Decimal('100')):.2f}% is outside supported "
                        f"bounds [0.00%, 100.00%]."
                    ),
                    dirty_price=None,
                    clean_price=None,
                    price_change_currency=None,
                    price_change_pct=None,
                    duration_estimated_price=None,
                    duration_estimated_change_currency=None,
                    convexity_estimated_price=None,
                    convexity_estimated_change_currency=None,
                    duration_approx_error_currency=None,
                    convexity_approx_error_currency=None,
                    calculation_method="out_of_bounds",
                )
            )
            continue

        try:
            repriced = price_bond(validated_bond, scenario_yield)
        except BondIQError as exc:
            scenarios.append(
                YieldScenarioPoint(
                    label=label,
                    shock_bps=shock_bps,
                    scenario_yield=scenario_yield,
                    is_valid=False,
                    error_message=exc.message,
                    dirty_price=None,
                    clean_price=None,
                    price_change_currency=None,
                    price_change_pct=None,
                    duration_estimated_price=None,
                    duration_estimated_change_currency=None,
                    convexity_estimated_price=None,
                    convexity_estimated_change_currency=None,
                    duration_approx_error_currency=None,
                    convexity_approx_error_currency=None,
                    calculation_method="error",
                )
            )
            continue

        actual_change_raw = DECIMAL_CTX.subtract(repriced.dirty_price_raw, base_pricing.dirty_price_raw)
        actual_change = quantize_currency(actual_change_raw, validated_bond.currency)
        actual_change_pct = DECIMAL_CTX.multiply(
            DECIMAL_CTX.divide(actual_change_raw, base_pricing.dirty_price_raw),
            Decimal("100"),
        ).quantize(PCT_QUANTUM, context=DECIMAL_CTX)

        dur_dp_raw, conv_dp_raw = estimate_price_change(
            base_pricing.dirty_price_raw,
            base_metrics.modified_duration,
            base_metrics.convexity,
            delta_yield,
        )
        # Note: accrued interest is constant wrt yield, so dirty change == clean change.
        dur_est_clean = quantize_currency(
            DECIMAL_CTX.add(base_pricing.clean_price_raw, dur_dp_raw),
            validated_bond.currency,
        )
        conv_est_clean = quantize_currency(
            DECIMAL_CTX.add(base_pricing.clean_price_raw, conv_dp_raw),
            validated_bond.currency,
        )
        dur_change = quantize_currency(dur_dp_raw, validated_bond.currency)
        conv_change = quantize_currency(conv_dp_raw, validated_bond.currency)

        dur_err = quantize_currency(
            DECIMAL_CTX.subtract(dur_dp_raw, actual_change_raw),
            validated_bond.currency,
        )
        conv_err = quantize_currency(
            DECIMAL_CTX.subtract(conv_dp_raw, actual_change_raw),
            validated_bond.currency,
        )

        scenarios.append(
            YieldScenarioPoint(
                label=label,
                shock_bps=shock_bps,
                scenario_yield=scenario_yield,
                is_valid=True,
                error_message=None,
                dirty_price=repriced.dirty_price,
                clean_price=repriced.clean_price,
                price_change_currency=actual_change,
                price_change_pct=actual_change_pct,
                duration_estimated_price=dur_est_clean,
                duration_estimated_change_currency=dur_change,
                convexity_estimated_price=conv_est_clean,
                convexity_estimated_change_currency=conv_change,
                duration_approx_error_currency=dur_err,
                convexity_approx_error_currency=conv_err,
                calculation_method="full_dcf_repricing",
            )
        )

    return base_metrics, tuple(scenarios)


def generate_price_yield_curve(
    bond: Bond,
    base_yield: Decimal | float | str,
    min_bps_offset: int = -300,
    max_bps_offset: int = 300,
    step_bps: int = 50,
) -> tuple[YieldScenarioPoint, ...]:
    """Generate actual engine-computed price-vs-yield curve points around base_yield."""
    if step_bps <= 0:
        step_bps = 50
    offsets = list(range(min_bps_offset, max_bps_offset + 1, step_bps))
    if 0 not in offsets:
        offsets.append(0)
        offsets.sort()
    _, points = run_yield_sensitivity(bond, base_yield, offsets)
    return points
