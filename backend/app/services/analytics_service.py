"""Service layer for duration, convexity, and yield stress-testing workflows."""

from __future__ import annotations

from decimal import Decimal

from backend.app.domain.models import DurationConvexityResult, YieldScenarioPoint
from backend.app.engine.day_count import DECIMAL_CTX
from backend.app.engine.duration import calculate_duration_and_convexity
from backend.app.engine.sensitivity import generate_price_yield_curve, run_yield_sensitivity
from backend.app.schemas.analytics import (
    DurationConvexityResponse,
    RiskAnalyticsRequest,
    SensitivityRequest,
    SensitivityResponse,
    YieldScenarioPointResponse,
)
from backend.app.services.pricing_service import resolve_bond
from backend.app.storage.repositories import BondRepository


def _map_duration_result(
    bond_id: str,
    currency: str,
    res: DurationConvexityResult,
) -> DurationConvexityResponse:
    return DurationConvexityResponse(
        bond_id=bond_id,
        currency=currency,
        market_yield=res.market_yield,
        market_yield_pct=DECIMAL_CTX.multiply(res.market_yield, Decimal("100")).quantize(
            Decimal("0.0001")
        ),
        dirty_price=res.dirty_price,
        clean_price=res.clean_price,
        macaulay_duration=res.macaulay_duration,
        modified_duration=res.modified_duration,
        convexity=res.convexity,
        dv01=res.dv01,
        compounding_convention=res.compounding_convention,
        price_elasticity_of_yield_analytic=res.price_elasticity_of_yield_analytic,
        price_elasticity_of_yield_numerical=res.price_elasticity_of_yield_numerical,
        price_elasticity_of_yield_diff=res.price_elasticity_of_yield_diff,
    )


def _map_scenario_point(pt: YieldScenarioPoint) -> YieldScenarioPointResponse:
    yield_pct = (
        DECIMAL_CTX.multiply(pt.scenario_yield, Decimal("100")).quantize(Decimal("0.0001"))
        if pt.scenario_yield is not None
        else None
    )
    return YieldScenarioPointResponse(
        label=pt.label,
        shock_bps=pt.shock_bps,
        scenario_yield=pt.scenario_yield,
        scenario_yield_pct=yield_pct,
        is_valid=pt.is_valid,
        error_message=pt.error_message,
        dirty_price=pt.dirty_price,
        clean_price=pt.clean_price,
        price_change_currency=pt.price_change_currency,
        price_change_pct=pt.price_change_pct,
        duration_estimated_price=pt.duration_estimated_price,
        duration_estimated_change_currency=pt.duration_estimated_change_currency,
        convexity_estimated_price=pt.convexity_estimated_price,
        convexity_estimated_change_currency=pt.convexity_estimated_change_currency,
        duration_approx_error_currency=pt.duration_approx_error_currency,
        convexity_approx_error_currency=pt.convexity_approx_error_currency,
        calculation_method=pt.calculation_method,
    )


def execute_duration_convexity(
    request: RiskAnalyticsRequest,
    *,
    bond_repo: BondRepository,
) -> DurationConvexityResponse:
    """Compute analytical duration, modified duration, convexity, and DV01."""
    bond, _, _ = resolve_bond(
        bond_repo=bond_repo,
        bond_id=request.bond_id,
        inline_bond=request.bond,
        settlement_override=request.settlement_date,
    )
    res = calculate_duration_and_convexity(bond, request.market_yield)
    return _map_duration_result(bond.bond_id, bond.currency.value, res)


def execute_sensitivity(
    request: SensitivityRequest,
    *,
    bond_repo: BondRepository,
) -> SensitivityResponse:
    """Run yield stress testing scenarios and engine-derived price-vs-yield curve."""
    bond, _, _ = resolve_bond(
        bond_repo=bond_repo,
        bond_id=request.bond_id,
        inline_bond=request.bond,
        settlement_override=request.settlement_date,
    )
    base_metrics, scenarios = run_yield_sensitivity(
        bond,
        request.base_yield,
        shocks_bps=request.shocks_bps,
    )

    curve_points: tuple[YieldScenarioPoint, ...] = ()
    if request.include_curve:
        curve_points = generate_price_yield_curve(
            bond,
            request.base_yield,
            min_bps_offset=-request.curve_range_bps,
            max_bps_offset=request.curve_range_bps,
            step_bps=request.curve_step_bps,
        )

    return SensitivityResponse(
        bond_id=bond.bond_id,
        bond_name=bond.name,
        currency=bond.currency.value,
        base_metrics=_map_duration_result(bond.bond_id, bond.currency.value, base_metrics),
        scenarios=[_map_scenario_point(s) for s in scenarios],
        price_yield_curve=[_map_scenario_point(p) for p in curve_points],
    )
