"""Configurable price-elasticity-of-demand simulation routes."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends

from backend.app.api.deps import get_bond_repo
from backend.app.core.errors import DemandModelError, DomainValidationError
from backend.app.demand.elasticity import evaluate_demand_scenario
from backend.app.domain.validation import validate_market_yield
from backend.app.engine.day_count import DECIMAL_CTX
from backend.app.engine.duration import calculate_duration_and_convexity
from backend.app.engine.pricing import price_bond
from backend.app.schemas.demand import (
    DemandCurvePointResponse,
    DemandScenarioRequest,
    DemandScenarioResponse,
    ElasticitySensitivityRowResponse,
)
from backend.app.services.pricing_service import resolve_bond
from backend.app.storage.repositories import BondRepository

router = APIRouter(prefix="/demand", tags=["Demand Elasticity Model"])


@router.post("/scenario", response_model=DemandScenarioResponse)
def simulate_demand_scenario(
    payload: DemandScenarioRequest,
    bond_repo: BondRepository = Depends(get_bond_repo),
) -> DemandScenarioResponse:
    """Evaluate constant-elasticity demand sensitivity, deriving prices from DCF repricing when linked."""
    bond_id: str | None = None
    bond_name: str | None = None
    currency: str | None = None
    base_yield_val: Decimal | None = None
    base_yield_pct: Decimal | None = None
    yield_shock_bps: int | None = None
    scenario_yield_val: Decimal | None = None
    scenario_yield_pct: Decimal | None = None
    price_derivation_method = "manual_price_inputs"
    modified_duration: Decimal | None = None
    yield_eps_analytic: Decimal | None = None
    yield_eps_numerical: Decimal | None = None
    yield_eps_diff: Decimal | None = None
    effective_label = payload.scenario_label

    if payload.bond_id or payload.bond is not None:
        bond, stored_ref_yield, _ = resolve_bond(
            bond_repo=bond_repo,
            bond_id=payload.bond_id,
            inline_bond=payload.bond,
        )
        bond_id = bond.bond_id
        bond_name = bond.name
        currency = bond.currency.value
        raw_base_yield = payload.base_yield if payload.base_yield is not None else stored_ref_yield

        if payload.reference_price is not None and payload.scenario_price is not None:
            ref_price = payload.reference_price
            scen_price = payload.scenario_price
            price_derivation_method = "manual_price_inputs"
            if raw_base_yield is not None:
                try:
                    base_yield_val = validate_market_yield(raw_base_yield, "base_yield")
                except DomainValidationError as exc:
                    raise DemandModelError(exc.message, details=exc.details) from exc
                base_yield_pct = DECIMAL_CTX.multiply(base_yield_val, Decimal("100")).quantize(
                    Decimal("0.0001"), context=DECIMAL_CTX
                )
                risk_metrics = calculate_duration_and_convexity(bond, base_yield_val)
                modified_duration = risk_metrics.modified_duration
                yield_eps_analytic = risk_metrics.price_elasticity_of_yield_analytic
                yield_eps_numerical = risk_metrics.price_elasticity_of_yield_numerical
                yield_eps_diff = risk_metrics.price_elasticity_of_yield_diff
        else:
            if raw_base_yield is None:
                raise DemandModelError(
                    "Base market yield is required when pricing a demand scenario off a bond without a saved reference yield.",
                    details={"bond_id": bond.bond_id},
                )
            try:
                base_yield_val = validate_market_yield(raw_base_yield, "base_yield")
                delta_y = DECIMAL_CTX.divide(Decimal(payload.yield_shock_bps), Decimal("10000"))
                scenario_yield_val = validate_market_yield(
                    DECIMAL_CTX.add(base_yield_val, delta_y),
                    "scenario_yield",
                )
            except DomainValidationError as exc:
                raise DemandModelError(exc.message, details=exc.details) from exc

            base_pricing = price_bond(bond, base_yield_val)
            shocked_pricing = price_bond(bond, scenario_yield_val)
            risk_metrics = calculate_duration_and_convexity(bond, base_yield_val)

            ref_price = base_pricing.clean_price
            scen_price = shocked_pricing.clean_price
            base_yield_pct = DECIMAL_CTX.multiply(base_yield_val, Decimal("100")).quantize(
                Decimal("0.0001"), context=DECIMAL_CTX
            )
            scenario_yield_pct = DECIMAL_CTX.multiply(scenario_yield_val, Decimal("100")).quantize(
                Decimal("0.0001"), context=DECIMAL_CTX
            )
            yield_shock_bps = payload.yield_shock_bps
            price_derivation_method = "full_dcf_repricing"
            modified_duration = risk_metrics.modified_duration
            yield_eps_analytic = risk_metrics.price_elasticity_of_yield_analytic
            yield_eps_numerical = risk_metrics.price_elasticity_of_yield_numerical
            yield_eps_diff = risk_metrics.price_elasticity_of_yield_diff

            if not effective_label.strip() or effective_label == "Configured Scenario":
                sign = "+" if payload.yield_shock_bps > 0 else ""
                effective_label = f"{bond.bond_id} ({sign}{payload.yield_shock_bps} bps Full Repricing)"
    else:
        assert payload.reference_price is not None and payload.scenario_price is not None
        ref_price = payload.reference_price
        scen_price = payload.scenario_price

    result = evaluate_demand_scenario(
        reference_price=ref_price,
        reference_demand=payload.reference_demand,
        elasticity=payload.elasticity,
        scenario_price=scen_price,
        scenario_label=effective_label,
        curve_steps=payload.curve_steps,
        sensitivity_elasticities=payload.sensitivity_elasticities,
    )
    return DemandScenarioResponse(
        scenario_label=result.scenario_label,
        bond_id=bond_id,
        bond_name=bond_name,
        currency=currency,
        base_yield=base_yield_val,
        base_yield_pct=base_yield_pct,
        yield_shock_bps=yield_shock_bps,
        scenario_yield=scenario_yield_val,
        scenario_yield_pct=scenario_yield_pct,
        price_derivation_method=price_derivation_method,
        modified_duration=modified_duration,
        price_elasticity_of_yield_analytic=yield_eps_analytic,
        price_elasticity_of_yield_numerical=yield_eps_numerical,
        price_elasticity_of_yield_diff=yield_eps_diff,
        reference_price=result.reference_price,
        reference_demand=result.reference_demand,
        elasticity=result.elasticity,
        scenario_price=result.scenario_price,
        estimated_demand=result.estimated_demand,
        demand_change=result.demand_change,
        demand_change_pct=result.demand_change_pct,
        price_change_pct=result.price_change_pct,
        sensitivity_curve=[
            DemandCurvePointResponse(
                scenario_price=pt.scenario_price,
                estimated_demand=pt.estimated_demand,
                price_change_pct=pt.price_change_pct,
                demand_change_pct=pt.demand_change_pct,
                is_modelled=pt.is_modelled,
            )
            for pt in result.sensitivity_curve
        ],
        elasticity_sensitivity_table=[
            ElasticitySensitivityRowResponse(
                elasticity=row.elasticity,
                estimated_demand=row.estimated_demand,
                demand_change=row.demand_change,
                demand_change_pct=row.demand_change_pct,
                is_user_selected=row.is_user_selected,
                is_modelled=row.is_modelled,
            )
            for row in result.elasticity_sensitivity_table
        ],
        is_modelled=result.is_modelled,
        model_type=result.model_type,
        model_disclaimer=result.model_disclaimer,
    )
