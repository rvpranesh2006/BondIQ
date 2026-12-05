"""Deterministic yield-curve pillar validation, interpolation, and extrapolation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from backend.app.core.errors import DomainValidationError
from backend.app.domain.enums import (
    CurveExtrapolationMethod,
    CurveInterpolationMethod,
)
from backend.app.engine.day_count import DECIMAL_CTX

MAX_PILLAR_YIELD = Decimal("0.50")  # 50% annualized ceiling for valid term-structure pillars
MAX_ADJACENT_STEP_JUMP = Decimal("0.25")  # Reject absurd >2500 bps discontinuity between adjacent pillars
MAX_CURVE_TENOR_YEARS = Decimal("100")


@dataclass(frozen=True)
class CurvePillar:
    """Validated curve pillar point."""

    instrument_id: str
    tenor_years: Decimal
    zero_rate: Decimal
    observation_date: str
    currency: str
    source_name: str
    source_type: str


def validate_curve_pillars(pillars: list[CurvePillar]) -> tuple[CurvePillar, ...]:
    """Validate pillar monotonicity, unique tenors, non-absurd rates, and step smoothness."""
    if not pillars:
        raise DomainValidationError(
            "No curve pillar observations are available for the selected currency.",
            details={"reason": "empty_curve"},
        )

    ordered = sorted(pillars, key=lambda p: p.tenor_years)
    seen_tenors: set[Decimal] = set()

    for idx, pillar in enumerate(ordered):
        if pillar.tenor_years <= Decimal("0") or pillar.tenor_years > MAX_CURVE_TENOR_YEARS:
            raise DomainValidationError(
                f"Curve pillar '{pillar.instrument_id}' has invalid tenor ({pillar.tenor_years}Y). "
                f"Supported tenor range is (0, {MAX_CURVE_TENOR_YEARS}] years.",
                details={"instrument_id": pillar.instrument_id, "tenor_years": str(pillar.tenor_years)},
            )
        if pillar.tenor_years in seen_tenors:
            raise DomainValidationError(
                f"Duplicate curve pillar tenor {pillar.tenor_years}Y detected ({pillar.instrument_id}). "
                "Curve pillars must have strictly increasing unique tenors.",
                details={"tenor_years": str(pillar.tenor_years)},
            )
        seen_tenors.add(pillar.tenor_years)

        if pillar.zero_rate < Decimal("0") or pillar.zero_rate > MAX_PILLAR_YIELD:
            raise DomainValidationError(
                f"Curve pillar '{pillar.instrument_id}' rate ({pillar.zero_rate * Decimal('100'):.4f}%) "
                "is absurd or outside valid curve bounds [0.00%, 50.00%].",
                details={"instrument_id": pillar.instrument_id, "rate": str(pillar.zero_rate)},
            )

        if idx > 0:
            prev = ordered[idx - 1]
            jump = abs(DECIMAL_CTX.subtract(pillar.zero_rate, prev.zero_rate))
            if jump > MAX_ADJACENT_STEP_JUMP:
                raise DomainValidationError(
                    f"Non-smooth / absurd curve jump ({jump * Decimal('100'):.2f}%) between "
                    f"{prev.tenor_years}Y and {pillar.tenor_years}Y pillars.",
                    details={
                        "prev_tenor": str(prev.tenor_years),
                        "curr_tenor": str(pillar.tenor_years),
                        "jump_pct": str(jump * Decimal("100")),
                    },
                )

    return tuple(ordered)


def _df_continuous(rate: Decimal, tenor: Decimal) -> Decimal:
    """Discount factor DF(t) = exp(-r * t) in Decimal context."""
    neg_rt = DECIMAL_CTX.multiply(Decimal("-1"), DECIMAL_CTX.multiply(rate, tenor))
    return neg_rt.exp(DECIMAL_CTX)


def interpolate_curve_rate(
    pillars: list[CurvePillar],
    tenor_years: Decimal,
    *,
    method: CurveInterpolationMethod = CurveInterpolationMethod.LINEAR_ZERO,
    extrapolation: CurveExtrapolationMethod = CurveExtrapolationMethod.FLAT,
) -> Decimal:
    """Interpolate annualized zero rate at target tenor_years using validated pillars."""
    if tenor_years <= Decimal("0") or tenor_years > MAX_CURVE_TENOR_YEARS:
        raise DomainValidationError(
            f"Target tenor ({tenor_years}Y) is out of supported range (0, {MAX_CURVE_TENOR_YEARS}] years.",
            details={"tenor_years": str(tenor_years)},
        )

    ordered = validate_curve_pillars(pillars)
    min_t = ordered[0].tenor_years
    max_t = ordered[-1].tenor_years

    if tenor_years < min_t or tenor_years > max_t:
        if extrapolation == CurveExtrapolationMethod.ERROR:
            raise DomainValidationError(
                f"Target tenor {tenor_years:.4f}Y is outside curve pillar range [{min_t}Y, {max_t}Y].",
                details={
                    "tenor_years": str(tenor_years),
                    "min_tenor": str(min_t),
                    "max_tenor": str(max_t),
                },
            )
        return ordered[0].zero_rate if tenor_years < min_t else ordered[-1].zero_rate

    for p in ordered:
        if p.tenor_years == tenor_years:
            return p.zero_rate

    for idx in range(len(ordered) - 1):
        left = ordered[idx]
        right = ordered[idx + 1]
        if left.tenor_years <= tenor_years <= right.tenor_years:
            span = DECIMAL_CTX.subtract(right.tenor_years, left.tenor_years)
            weight = DECIMAL_CTX.divide(
                DECIMAL_CTX.subtract(tenor_years, left.tenor_years),
                span,
            )
            if method == CurveInterpolationMethod.LINEAR_ZERO:
                delta_r = DECIMAL_CTX.subtract(right.zero_rate, left.zero_rate)
                return DECIMAL_CTX.add(
                    left.zero_rate,
                    DECIMAL_CTX.multiply(weight, delta_r),
                )
            if method == CurveInterpolationMethod.LOG_LINEAR_DF:
                ln_df_l = _df_continuous(left.zero_rate, left.tenor_years).ln(DECIMAL_CTX)
                ln_df_r = _df_continuous(right.zero_rate, right.tenor_years).ln(DECIMAL_CTX)
                ln_df_t = DECIMAL_CTX.add(
                    ln_df_l,
                    DECIMAL_CTX.multiply(weight, DECIMAL_CTX.subtract(ln_df_r, ln_df_l)),
                )
                return DECIMAL_CTX.divide(DECIMAL_CTX.multiply(Decimal("-1"), ln_df_t), tenor_years)

    raise DomainValidationError(f"Unable to interpolate tenor {tenor_years}Y.")
