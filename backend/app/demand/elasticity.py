"""Constant-elasticity bond demand scenario model (strictly labelled as modelled output)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from backend.app.core.errors import DemandModelError
from backend.app.domain.validation import parse_decimal
from backend.app.engine.day_count import DECIMAL_CTX
from backend.app.engine.pricing import _decimal_power

MIN_ELASTICITY = Decimal("-20.0")
MAX_ELASTICITY = Decimal("10.0")
MAX_PRICE_RATIO = Decimal("100.0")
MIN_PRICE_RATIO = Decimal("0.01")
OUTPUT_QUANTUM = Decimal("0.0001")
DEFAULT_SENSITIVITY_ELASTICITIES: tuple[Decimal, ...] = (
    Decimal("-3.0"),
    Decimal("-2.0"),
    Decimal("-1.4"),
    Decimal("-1.0"),
    Decimal("-0.5"),
)

MODEL_DISCLAIMER = (
    "Modelled/Synthetic Demand — This is an illustrative demand model, not observed market demand. "
    "Modelled scenario estimate using constant-elasticity simulation Q = Q0 * (P / P0)^epsilon, "
    "not an observed order book or validated institutional market forecast."
)


@dataclass(frozen=True)
class DemandCurvePoint:
    """Single simulated point on the demand sensitivity curve."""

    scenario_price: Decimal
    estimated_demand: Decimal
    price_change_pct: Decimal
    demand_change_pct: Decimal
    is_modelled: bool = True


@dataclass(frozen=True)
class ElasticitySensitivityRow:
    """Simulated demand impact evaluated at a specific demand elasticity assumption."""

    elasticity: Decimal
    estimated_demand: Decimal
    demand_change: Decimal
    demand_change_pct: Decimal
    is_user_selected: bool = False
    is_modelled: bool = True


@dataclass(frozen=True)
class DemandScenarioResult:
    """Complete result from the configurable constant-elasticity demand model."""

    scenario_label: str
    reference_price: Decimal
    reference_demand: Decimal
    elasticity: Decimal
    scenario_price: Decimal
    estimated_demand: Decimal
    demand_change: Decimal
    demand_change_pct: Decimal
    price_change_pct: Decimal
    sensitivity_curve: tuple[DemandCurvePoint, ...]
    elasticity_sensitivity_table: tuple[ElasticitySensitivityRow, ...]
    is_modelled: bool
    model_type: str
    model_disclaimer: str


def evaluate_demand_scenario(
    *,
    reference_price: Decimal | float | str,
    reference_demand: Decimal | float | str,
    elasticity: Decimal | float | str,
    scenario_price: Decimal | float | str,
    scenario_label: str = "Configured Scenario",
    curve_steps: int = 11,
    sensitivity_elasticities: Sequence[Decimal | float | str] | None = None,
) -> DemandScenarioResult:
    """Evaluate constant-elasticity demand Q = Q0 * (P / P0)^epsilon and a clean sensitivity curve."""
    p0 = parse_decimal(reference_price, "reference_price")
    q0 = parse_decimal(reference_demand, "reference_demand")
    eps = parse_decimal(elasticity, "elasticity")
    p = parse_decimal(scenario_price, "scenario_price")

    if p0 <= Decimal("0"):
        raise DemandModelError(
            "reference_price (P0) must be strictly positive.",
            details={"reference_price": str(p0)},
        )
    if q0 <= Decimal("0"):
        raise DemandModelError(
            "reference_demand (Q0) must be strictly positive.",
            details={"reference_demand": str(q0)},
        )
    if p <= Decimal("0"):
        raise DemandModelError(
            "scenario_price (P) must be strictly positive.",
            details={"scenario_price": str(p)},
        )
    if eps < MIN_ELASTICITY or eps > MAX_ELASTICITY:
        raise DemandModelError(
            f"elasticity coefficient ({eps}) must be between {MIN_ELASTICITY} and {MAX_ELASTICITY}.",
            details={"elasticity": str(eps)},
        )

    ratio = DECIMAL_CTX.divide(p, p0)
    if ratio < MIN_PRICE_RATIO or ratio > MAX_PRICE_RATIO:
        raise DemandModelError(
            f"Price ratio P/P0 ({ratio:.4f}) is outside supported simulation bounds [{MIN_PRICE_RATIO}, {MAX_PRICE_RATIO}].",
            details={"price_ratio": str(ratio)},
        )

    q_est = _compute_q(q0, p0, eps, p)
    demand_change = DECIMAL_CTX.subtract(q_est, q0)
    demand_change_pct = DECIMAL_CTX.multiply(
        DECIMAL_CTX.subtract(DECIMAL_CTX.divide(q_est, q0), Decimal("1")),
        Decimal("100"),
    )
    price_change_pct = DECIMAL_CTX.multiply(
        DECIMAL_CTX.subtract(ratio, Decimal("1")),
        Decimal("100"),
    )

    curve = _build_sensitivity_curve(p0=p0, q0=q0, eps=eps, center_price=p, steps=curve_steps)
    eps_table = _build_elasticity_sensitivity_table(
        p0=p0,
        q0=q0,
        p=p,
        selected_eps=eps,
        candidate_elasticities=sensitivity_elasticities,
    )

    return DemandScenarioResult(
        scenario_label=(scenario_label.strip() or "Configured Scenario")[:120],
        reference_price=p0.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
        reference_demand=q0.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
        elasticity=eps.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
        scenario_price=p.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
        estimated_demand=q_est.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
        demand_change=demand_change.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
        demand_change_pct=demand_change_pct.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
        price_change_pct=price_change_pct.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
        sensitivity_curve=curve,
        elasticity_sensitivity_table=eps_table,
        is_modelled=True,
        model_type="constant_elasticity_simulation",
        model_disclaimer=MODEL_DISCLAIMER,
    )


def _compute_q(q0: Decimal, p0: Decimal, eps: Decimal, p: Decimal) -> Decimal:
    ratio = DECIMAL_CTX.divide(p, p0)
    try:
        multiplier = _decimal_power(ratio, eps)
        q = DECIMAL_CTX.multiply(q0, multiplier)
    except Exception as exc:
        raise DemandModelError(
            "Demand calculation failed due to extreme numerical exponent.",
            details={"ratio": str(ratio), "elasticity": str(eps)},
        ) from exc
    if q.is_nan() or q.is_infinite() or q > Decimal("1e18"):
        raise DemandModelError(
            "Simulated demand exceeded safe finite display bounds (1e18).",
            details={"estimated_demand": str(q)},
        )
    return q


def _build_sensitivity_curve(
    *,
    p0: Decimal,
    q0: Decimal,
    eps: Decimal,
    center_price: Decimal,
    steps: int,
) -> tuple[DemandCurvePoint, ...]:
    """Build price sweep from -15% to +15% around reference_price (and include scenario_price)."""
    count = max(5, min(25, steps))
    min_mult = Decimal("0.85")
    max_mult = Decimal("1.15")
    span = DECIMAL_CTX.subtract(max_mult, min_mult)
    step_delta = DECIMAL_CTX.divide(span, Decimal(count - 1))

    candidate_prices: list[Decimal] = [
        DECIMAL_CTX.multiply(p0, DECIMAL_CTX.add(min_mult, DECIMAL_CTX.multiply(step_delta, Decimal(i))))
        for i in range(count)
    ]
    if all(abs(cp - center_price) > Decimal("0.0001") for cp in candidate_prices):
        candidate_prices.append(center_price)
    candidate_prices.sort()

    points: list[DemandCurvePoint] = []
    for price_pt in candidate_prices:
        ratio = DECIMAL_CTX.divide(price_pt, p0)
        if ratio < MIN_PRICE_RATIO or ratio > MAX_PRICE_RATIO:
            continue
        q_pt = _compute_q(q0, p0, eps, price_pt)
        p_chg_pct = DECIMAL_CTX.multiply(DECIMAL_CTX.subtract(ratio, Decimal("1")), Decimal("100"))
        q_chg_pct = DECIMAL_CTX.multiply(
            DECIMAL_CTX.subtract(DECIMAL_CTX.divide(q_pt, q0), Decimal("1")),
            Decimal("100"),
        )
        points.append(
            DemandCurvePoint(
                scenario_price=price_pt.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
                estimated_demand=q_pt.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
                price_change_pct=p_chg_pct.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
                demand_change_pct=q_chg_pct.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
                is_modelled=True,
            )
        )
    return tuple(points)


def _build_elasticity_sensitivity_table(
    *,
    p0: Decimal,
    q0: Decimal,
    p: Decimal,
    selected_eps: Decimal,
    candidate_elasticities: Sequence[Decimal | float | str] | None,
) -> tuple[ElasticitySensitivityRow, ...]:
    """Compare modelled demand across multiple assumed constant-elasticity coefficients."""
    raw_list = list(candidate_elasticities) if candidate_elasticities else list(DEFAULT_SENSITIVITY_ELASTICITIES)
    parsed_map: dict[Decimal, Decimal] = {}
    selected_q = selected_eps.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX)
    parsed_map[selected_q] = selected_eps

    for item in raw_list:
        val = parse_decimal(item, "sensitivity_elasticity")
        if val < MIN_ELASTICITY or val > MAX_ELASTICITY:
            raise DemandModelError(
                f"sensitivity_elasticity ({val}) must be between {MIN_ELASTICITY} and {MAX_ELASTICITY}.",
                details={"sensitivity_elasticity": str(val)},
            )
        val_q = val.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX)
        parsed_map.setdefault(val_q, val)

    rows: list[ElasticitySensitivityRow] = []
    for key in sorted(parsed_map.keys()):
        eps_val = parsed_map[key]
        q_row = _compute_q(q0, p0, eps_val, p)
        dq = DECIMAL_CTX.subtract(q_row, q0)
        dq_pct = DECIMAL_CTX.multiply(
            DECIMAL_CTX.subtract(DECIMAL_CTX.divide(q_row, q0), Decimal("1")),
            Decimal("100"),
        )
        rows.append(
            ElasticitySensitivityRow(
                elasticity=key,
                estimated_demand=q_row.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
                demand_change=dq.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
                demand_change_pct=dq_pct.quantize(OUTPUT_QUANTUM, context=DECIMAL_CTX),
                is_user_selected=(key == selected_q),
                is_modelled=True,
            )
        )
    return tuple(rows)
