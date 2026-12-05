"""Reproducible smoke performance checks for core DCF pricing."""

from __future__ import annotations

import time
from datetime import date
from decimal import Decimal

from backend.app.domain.enums import Currency, DayCountConvention, PaymentFrequency
from backend.app.domain.models import Bond
from backend.app.engine.pricing import price_bond


def test_100_pricing_calculations_complete_promptly() -> None:
    bond = Bond(
        bond_id="PERF-SMOKE-1",
        name="10Y Semi-Annual Benchmark",
        issuer="BondIQ Benchmark",
        currency=Currency.INR,
        face_value=Decimal("10000"),
        coupon_rate=Decimal("0.075"),
        issue_date=date(2026, 1, 15),
        settlement_date=date(2026, 4, 20),
        maturity_date=date(2036, 1, 15),
        payment_frequency=PaymentFrequency.SEMI_ANNUAL,
        day_count_convention=DayCountConvention.ACT_ACT_ISDA,
    )
    # Warm-up
    price_bond(bond, Decimal("0.08"))

    start = time.perf_counter()
    for i in range(100):
        yld = Decimal("0.05") + Decimal(i) * Decimal("0.0005")
        res = price_bond(bond, yld)
        assert res.dirty_price > Decimal("0")
    elapsed = time.perf_counter() - start
    # Generous CI-safe upper bound (2.0s for 100 20-period Decimal DCF valuations)
    assert elapsed < 2.0
