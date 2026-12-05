"""Bracketed safeguarded Newton-Bisection Yield-to-Maturity (YTM) solver."""

from __future__ import annotations

from decimal import Decimal

from backend.app.core.errors import DomainValidationError, YTMConvergenceError
from backend.app.domain.enums import PriceType
from backend.app.domain.models import Bond, YTMResult
from backend.app.domain.validation import (
    MAX_MARKET_YIELD,
    MIN_MARKET_YIELD,
    parse_decimal,
    validate_bond,
)
from backend.app.engine.accrued_interest import calculate_accrued_interest, quantize_currency
from backend.app.engine.day_count import DECIMAL_CTX
from backend.app.engine.pricing import _decimal_power, compute_period_distances, price_bond

DEFAULT_YIELD_TOLERANCE = Decimal("1e-13")
DEFAULT_PRICE_TOLERANCE = Decimal("1e-11")
DEFAULT_MAX_ITERATIONS = 100
YTM_DISPLAY_QUANTUM = Decimal("0.0000000001")
YTM_PCT_QUANTUM = Decimal("0.00000001")


def _dirty_price_and_derivative(
    bond: Bond,
    y: Decimal,
    *,
    is_ex_coupon: bool = False,
) -> tuple[Decimal, Decimal]:
    """Evaluate exact unrounded dirty price P(y) and analytical first derivative dP/dy."""
    periods_per_year = Decimal(bond.payment_frequency.periods_per_year)
    r = DECIMAL_CTX.add(Decimal("1"), DECIMAL_CTX.divide(y, periods_per_year))
    distances = compute_period_distances(bond)

    price_sum = Decimal("0")
    deriv_sum = Decimal("0")
    for idx, (period, p_dist, t_years) in enumerate(distances):
        df = _decimal_power(r, DECIMAL_CTX.multiply(Decimal("-1"), p_dist))
        cf_amount = (
            period.principal_amount if (idx == 0 and is_ex_coupon) else period.total_cash_flow
        )
        pv = DECIMAL_CTX.multiply(cf_amount, df)
        price_sum = DECIMAL_CTX.add(price_sum, pv)

        # d(CF * r^(-p)) / dy = -(t / r) * PV
        d_term = DECIMAL_CTX.divide(DECIMAL_CTX.multiply(t_years, pv), r)
        deriv_sum = DECIMAL_CTX.subtract(deriv_sum, d_term)

    return price_sum, deriv_sum


def solve_ytm(
    bond: Bond,
    target_price: Decimal | float | str,
    *,
    price_type: PriceType = PriceType.CLEAN,
    min_yield: Decimal = MIN_MARKET_YIELD,
    max_yield: Decimal = MAX_MARKET_YIELD,
    tolerance: Decimal = DEFAULT_YIELD_TOLERANCE,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
) -> YTMResult:
    """Solve for annualized Yield to Maturity using safeguarded Newton-Bisection.

    Guarantees convergence within [min_yield, max_yield] whenever the target price lies inside
    [P(max_yield), P(min_yield)] because P(y) is strictly decreasing and convex on [0, 1].
    """
    validated_bond = validate_bond(bond)
    dec_target = parse_decimal(target_price, "target_price")
    if dec_target <= Decimal("0"):
        raise DomainValidationError(
            "target_price must be strictly positive for YTM calculation.",
            details={"target_price": str(dec_target)},
        )
    if max_iterations < 1 or max_iterations > 1000:
        raise DomainValidationError(
            "max_iterations must be between 1 and 1000.",
            details={"max_iterations": max_iterations},
        )
    if min_yield < MIN_MARKET_YIELD or max_yield > MAX_MARKET_YIELD or min_yield >= max_yield:
        raise DomainValidationError(
            "Yield bracket must satisfy 0 <= min_yield < max_yield <= 1.0.",
            details={"min_yield": str(min_yield), "max_yield": str(max_yield)},
        )

    accrued_details = calculate_accrued_interest(validated_bond)
    if price_type == PriceType.CLEAN:
        target_dirty = DECIMAL_CTX.add(dec_target, accrued_details.accrued_interest_raw)
    elif price_type == PriceType.DIRTY:
        target_dirty = dec_target
    else:
        raise DomainValidationError(f"Unsupported price_type '{price_type}'.")

    if target_dirty <= Decimal("0"):
        raise DomainValidationError("Implied target dirty price must be strictly positive.")

    is_ex = accrued_details.is_ex_coupon
    p_low, _ = _dirty_price_and_derivative(validated_bond, min_yield, is_ex_coupon=is_ex)
    p_high, _ = _dirty_price_and_derivative(validated_bond, max_yield, is_ex_coupon=is_ex)

    f_low = DECIMAL_CTX.subtract(p_low, target_dirty)
    f_high = DECIMAL_CTX.subtract(p_high, target_dirty)

    if f_low < Decimal("0"):
        max_supported_clean = quantize_currency(
            DECIMAL_CTX.subtract(p_low, accrued_details.accrued_interest_raw),
            validated_bond.currency,
        )
        raise YTMConvergenceError(
            f"Target {price_type.value.lower()} price ({dec_target}) exceeds maximum supported price "
            f"at {min_yield * Decimal('100'):.2f}% yield (implied yield would be negative).",
            details={
                "target_price": str(dec_target),
                "price_type": price_type.value,
                "max_supported_dirty_price": str(quantize_currency(p_low, validated_bond.currency)),
                "max_supported_clean_price": str(max_supported_clean),
                "bracket_min": str(min_yield),
                "bracket_max": str(max_yield),
            },
        )

    if f_high > Decimal("0"):
        min_supported_clean = quantize_currency(
            DECIMAL_CTX.subtract(p_high, accrued_details.accrued_interest_raw),
            validated_bond.currency,
        )
        raise YTMConvergenceError(
            f"Target {price_type.value.lower()} price ({dec_target}) is below minimum supported price "
            f"at {max_yield * Decimal('100'):.2f}% yield (implied yield exceeds 100%).",
            details={
                "target_price": str(dec_target),
                "price_type": price_type.value,
                "min_supported_dirty_price": str(quantize_currency(p_high, validated_bond.currency)),
                "min_supported_clean_price": str(min_supported_clean),
                "bracket_min": str(min_yield),
                "bracket_max": str(max_yield),
            },
        )

    price_tol = max(
        DEFAULT_PRICE_TOLERANCE,
        DECIMAL_CTX.multiply(target_dirty, Decimal("1e-12")),
    )

    # Exact endpoint hit checks
    if abs(f_low) <= price_tol:
        return _finalize_ytm_result(
            validated_bond, min_yield, dec_target, target_dirty, price_type, 0, min_yield, max_yield
        )
    if abs(f_high) <= price_tol:
        return _finalize_ytm_result(
            validated_bond, max_yield, dec_target, target_dirty, price_type, 0, min_yield, max_yield
        )

    lo = min_yield
    hi = max_yield
    # Initial guess: coupon rate if inside bracket, else midpoint
    if lo < validated_bond.coupon_rate < hi:
        y = validated_bond.coupon_rate
    else:
        y = DECIMAL_CTX.divide(DECIMAL_CTX.add(lo, hi), Decimal("2"))

    converged = False
    iterations_used = 0

    for iteration in range(1, max_iterations + 1):
        iterations_used = iteration
        p_val, dp_val = _dirty_price_and_derivative(validated_bond, y, is_ex_coupon=is_ex)
        f_val = DECIMAL_CTX.subtract(p_val, target_dirty)

        if abs(f_val) <= price_tol or DECIMAL_CTX.subtract(hi, lo) <= tolerance:
            converged = True
            break

        if f_val > Decimal("0"):
            lo = y
        else:
            hi = y

        # Try Newton step using exact analytical derivative; stay strictly within (lo, hi).
        midpoint = DECIMAL_CTX.divide(DECIMAL_CTX.add(lo, hi), Decimal("2"))
        if dp_val < Decimal("0"):
            newton_y = DECIMAL_CTX.subtract(y, DECIMAL_CTX.divide(f_val, dp_val))
            if lo < newton_y < hi:
                next_y = newton_y
            else:
                next_y = midpoint
        else:
            next_y = midpoint

        if abs(DECIMAL_CTX.subtract(next_y, y)) <= tolerance:
            y = next_y
            p_check, _ = _dirty_price_and_derivative(validated_bond, y, is_ex_coupon=is_ex)
            if abs(DECIMAL_CTX.subtract(p_check, target_dirty)) <= max(
                Decimal("1e-9"),
                DECIMAL_CTX.multiply(target_dirty, Decimal("1e-10")),
            ):
                converged = True
                break

        y = next_y

    if not converged:
        # Check residual at final bracket midpoint before reporting non-convergence
        p_final, _ = _dirty_price_and_derivative(validated_bond, y, is_ex_coupon=is_ex)
        if abs(DECIMAL_CTX.subtract(p_final, target_dirty)) <= Decimal("1e-6"):
            converged = True
        else:
            raise YTMConvergenceError(
                f"YTM solver did not converge within {max_iterations} iterations.",
                details={
                    "iterations": iterations_used,
                    "last_yield_estimate": str(y),
                    "price_residual": str(DECIMAL_CTX.subtract(p_final, target_dirty)),
                },
            )

    return _finalize_ytm_result(
        validated_bond,
        y,
        dec_target,
        target_dirty,
        price_type,
        iterations_used,
        min_yield,
        max_yield,
    )


def _finalize_ytm_result(
    bond: Bond,
    solved_yield: Decimal,
    dec_target: Decimal,
    target_dirty: Decimal,
    price_type: PriceType,
    iterations: int,
    bracket_min: Decimal,
    bracket_max: Decimal,
) -> YTMResult:
    pricing = price_bond(bond, solved_yield)
    residual = DECIMAL_CTX.subtract(pricing.dirty_price_raw, target_dirty)
    ytm_quant = solved_yield.quantize(YTM_DISPLAY_QUANTUM, context=DECIMAL_CTX)
    ytm_pct = DECIMAL_CTX.multiply(solved_yield, Decimal("100")).quantize(
        YTM_PCT_QUANTUM, context=DECIMAL_CTX
    )

    compounding_note = (
        f"Annualized yield compounded {bond.payment_frequency.periods_per_year}x/year "
        f"({bond.payment_frequency.label}) under {bond.compounding_convention.value} discounting "
        f"and {bond.day_count_convention.label}."
    )

    return YTMResult(
        ytm=ytm_quant,
        ytm_pct=ytm_pct,
        target_price=dec_target,
        price_type=price_type.value,
        converged=True,
        iterations=iterations,
        price_residual=residual.quantize(Decimal("0.00000001"), context=DECIMAL_CTX),
        recalculated_dirty_price=pricing.dirty_price,
        recalculated_clean_price=pricing.clean_price,
        accrued_interest=pricing.accrued_interest,
        bracket_min=bracket_min,
        bracket_max=bracket_max,
        compounding_assumption=compounding_note,
    )
