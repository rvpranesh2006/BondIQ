"""Unit tests for the configurable price-elasticity-of-demand model."""

from decimal import Decimal

import pytest
from backend.app.core.errors import DemandModelError
from backend.app.demand.elasticity import evaluate_demand_scenario


def test_constant_elasticity_formula_and_model_flag() -> None:
    res = evaluate_demand_scenario(
        reference_price=Decimal("100"),
        reference_demand=Decimal("1000"),
        elasticity=Decimal("-1.5"),
        scenario_price=Decimal("105"),
        scenario_label="5% Price Increase",
    )
    # Q = 1000 * (1.05)^(-1.5) = 929.4281...
    expected = Decimal("1000") * (Decimal("1.05") ** Decimal("-1.5"))
    assert abs(res.estimated_demand - expected.quantize(Decimal("0.0001"))) <= Decimal("0.001")
    assert res.is_modelled is True
    assert res.model_type == "constant_elasticity_simulation"
    assert len(res.sensitivity_curve) >= 11
    assert all(pt.is_modelled for pt in res.sensitivity_curve)
    assert len(res.elasticity_sensitivity_table) >= 5
    selected_rows = [r for r in res.elasticity_sensitivity_table if r.is_user_selected]
    assert len(selected_rows) == 1
    assert selected_rows[0].estimated_demand == res.estimated_demand
    assert all(r.is_modelled for r in res.elasticity_sensitivity_table)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"reference_price": 0, "reference_demand": 100, "elasticity": -1, "scenario_price": 100},
        {"reference_price": 100, "reference_demand": -5, "elasticity": -1, "scenario_price": 100},
        {"reference_price": 100, "reference_demand": 100, "elasticity": -1, "scenario_price": 0},
        {"reference_price": 100, "reference_demand": 100, "elasticity": -25, "scenario_price": 100},
    ],
)
def test_demand_model_rejects_invalid_inputs(kwargs: dict) -> None:
    with pytest.raises(DemandModelError):
        evaluate_demand_scenario(**kwargs)
