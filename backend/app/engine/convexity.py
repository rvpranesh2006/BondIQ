"""Analytical bond convexity and Taylor price-change approximation helpers."""

from __future__ import annotations

from decimal import Decimal

from backend.app.domain.models import Bond, DurationConvexityResult
from backend.app.engine.day_count import DECIMAL_CTX
from backend.app.engine.duration import calculate_duration_and_convexity


def calculate_convexity(bond: Bond, market_yield: Decimal | float | str) -> DurationConvexityResult:
    """Calculate analytical convexity alongside Macaulay and modified duration."""
    return calculate_duration_and_convexity(bond, market_yield)


def estimate_price_change(
    base_dirty_price: Decimal,
    modified_duration: Decimal,
    convexity: Decimal,
    delta_yield: Decimal,
) -> tuple[Decimal, Decimal]:
    """Return (first_order_duration_delta_p, second_order_duration_convexity_delta_p).

    - First-order estimate: dP_dur = -D_mod * P * dy
    - Second-order estimate: dP_conv = (-D_mod * dy + 0.5 * C * dy^2) * P
    """
    neg_dur_dy = DECIMAL_CTX.multiply(DECIMAL_CTX.multiply(Decimal("-1"), modified_duration), delta_yield)
    dur_delta_p = DECIMAL_CTX.multiply(base_dirty_price, neg_dur_dy)

    dy_sq = DECIMAL_CTX.multiply(delta_yield, delta_yield)
    conv_term = DECIMAL_CTX.multiply(DECIMAL_CTX.multiply(Decimal("0.5"), convexity), dy_sq)
    conv_delta_p = DECIMAL_CTX.multiply(base_dirty_price, DECIMAL_CTX.add(neg_dur_dy, conv_term))
    return dur_delta_p, conv_delta_p
