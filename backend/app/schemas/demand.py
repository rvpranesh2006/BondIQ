"""Pydantic schemas for configurable price-elasticity-of-demand scenarios."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from backend.app.schemas.bonds import BondInput


class DemandScenarioRequest(BaseModel):
    """Inputs for constant-elasticity demand sensitivity simulation."""

    bond_id: str | None = None
    bond: BondInput | None = None
    base_yield: Decimal | None = Field(
        default=None,
        description="Base market yield in decimal (e.g. 0.085 for 8.5%) when pricing off a bond",
    )
    yield_shock_bps: int = Field(
        default=0,
        ge=-5000,
        le=5000,
        description="Yield shock in bps used to derive Scenario Price via full DCF repricing",
    )
    reference_price: Decimal | None = Field(default=None, gt=0, description="Reference bond price P0 (> 0)")
    reference_demand: Decimal = Field(..., gt=0, description="Reference demand quantity Q0 (> 0)")
    elasticity: Decimal = Field(
        ...,
        ge=Decimal("-20"),
        le=Decimal("10"),
        description="User-assumed constant price elasticity of demand epsilon",
    )
    scenario_price: Decimal | None = Field(default=None, gt=0, description="Scenario price P (> 0)")
    scenario_label: str = Field(default="Configured Scenario", max_length=120)
    curve_steps: int = Field(default=13, ge=5, le=25)
    sensitivity_elasticities: list[Decimal] | None = Field(default=None, max_length=12)

    @model_validator(mode="after")
    def validate_price_source(self) -> DemandScenarioRequest:
        has_bond = bool(self.bond_id) or self.bond is not None
        has_manual_prices = self.reference_price is not None and self.scenario_price is not None
        if not has_bond and not has_manual_prices:
            raise ValueError(
                "Provide either ('bond_id' / 'bond') for full DCF repricing, "
                "or explicit 'reference_price' and 'scenario_price'."
            )
        return self


class DemandCurvePointResponse(BaseModel):
    """Single point on the modelled demand sensitivity curve."""

    scenario_price: Decimal
    estimated_demand: Decimal
    price_change_pct: Decimal
    demand_change_pct: Decimal
    is_modelled: bool = True


class ElasticitySensitivityRowResponse(BaseModel):
    """Modelled demand impact row across sensitivity elasticity assumptions."""

    elasticity: Decimal
    estimated_demand: Decimal
    demand_change: Decimal
    demand_change_pct: Decimal
    is_user_selected: bool = False
    is_modelled: bool = True


class DemandScenarioResponse(BaseModel):
    """Explicitly labelled simulated demand response with optional engine repricing linkage."""

    scenario_label: str
    bond_id: str | None = None
    bond_name: str | None = None
    currency: str | None = None
    base_yield: Decimal | None = None
    base_yield_pct: Decimal | None = None
    yield_shock_bps: int | None = None
    scenario_yield: Decimal | None = None
    scenario_yield_pct: Decimal | None = None
    price_derivation_method: str = "manual_price_inputs"
    modified_duration: Decimal | None = None
    price_elasticity_of_yield_analytic: Decimal | None = None
    price_elasticity_of_yield_numerical: Decimal | None = None
    price_elasticity_of_yield_diff: Decimal | None = None
    reference_price: Decimal
    reference_demand: Decimal
    elasticity: Decimal
    scenario_price: Decimal
    estimated_demand: Decimal
    demand_change: Decimal
    demand_change_pct: Decimal
    price_change_pct: Decimal
    sensitivity_curve: list[DemandCurvePointResponse]
    elasticity_sensitivity_table: list[ElasticitySensitivityRowResponse] = []
    is_modelled: bool = True
    model_type: str
    model_disclaimer: str
