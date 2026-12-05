"""Parity and API integration tests for vectorized NumPy vs canonical Decimal batch pricing."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from backend.app.core.config import PROJECT_ROOT, Settings
from backend.app.domain.enums import (
    BusinessDayConvention,
    CouponType,
    Currency,
    DayCountConvention,
    HolidayCalendar,
    PaymentFrequency,
    StubType,
)
from backend.app.domain.models import Bond
from backend.app.engine.batch_pricing import (
    price_bonds_decimal,
    price_bonds_vectorized_numpy,
)
from backend.app.main import create_app
from fastapi.testclient import TestClient


def _diverse_bonds() -> list[tuple[Bond, Decimal]]:
    freqs = list(PaymentFrequency)
    dccs = list(DayCountConvention)
    items: list[tuple[Bond, Decimal]] = []
    idx = 0
    for f_idx, freq in enumerate(freqs):
        for d_idx, dcc in enumerate(dccs):
            idx += 1
            issue = date(2025, 1, 15)
            settle = issue + timedelta(days=30 * ((f_idx + d_idx) % 6))
            maturity = date(2025 + ((idx % 5) + 2), 1, 15)
            bond = Bond(
                bond_id=f"PARITY-{idx}",
                name=f"Parity Bond {idx}",
                issuer="Parity Test",
                currency=Currency.INR if idx % 2 == 0 else Currency.USD,
                face_value=Decimal("10000"),
                coupon_rate=Decimal("0.0750"),
                issue_date=issue,
                settlement_date=settle,
                maturity_date=maturity,
                payment_frequency=freq,
                day_count_convention=dcc,
                stub_type=StubType.AUTO_SHORT_FIRST,
                business_day_convention=(
                    BusinessDayConvention.MODIFIED_FOLLOWING
                    if idx % 3 == 0
                    else BusinessDayConvention.UNADJUSTED
                ),
                calendar=HolidayCalendar.INDIA if idx % 3 == 0 else HolidayCalendar.NONE,
                ex_coupon_days=5 if idx % 4 == 0 else 0,
            )
            items.append((bond, Decimal("0.0825")))

    # Include zero-coupon and long-first stub cases
    items.append(
        (
            Bond(
                bond_id="PARITY-ZERO",
                name="Zero Coupon",
                issuer="Parity Test",
                currency=Currency.INR,
                face_value=Decimal("10000"),
                coupon_rate=Decimal("0"),
                issue_date=date(2026, 1, 15),
                settlement_date=date(2026, 5, 15),
                maturity_date=date(2031, 1, 15),
                payment_frequency=PaymentFrequency.ANNUAL,
                day_count_convention=DayCountConvention.ACT_365_FIXED,
                coupon_type=CouponType.ZERO_COUPON,
            ),
            Decimal("0.0780"),
        )
    )
    items.append(
        (
            Bond(
                bond_id="PARITY-LONG-STUB",
                name="Long First Stub",
                issuer="Parity Test",
                currency=Currency.USD,
                face_value=Decimal("1000"),
                coupon_rate=Decimal("0.06"),
                issue_date=date(2026, 4, 15),
                settlement_date=date(2026, 6, 15),
                maturity_date=date(2029, 1, 15),
                payment_frequency=PaymentFrequency.SEMI_ANNUAL,
                day_count_convention=DayCountConvention.THIRTY_E_360,
                stub_type=StubType.LONG_FIRST,
            ),
            Decimal("0.0550"),
        )
    )
    return items


def test_numpy_vectorized_matches_canonical_decimal_within_tolerance() -> None:
    items = _diverse_bonds()
    dec_res = price_bonds_decimal(items)
    np_res = price_bonds_vectorized_numpy(items)

    assert len(dec_res) == len(np_res)
    for d, v in zip(dec_res, np_res, strict=True):
        assert d.bond_id == v.bond_id
        # Currency output parity within 0.01 (1 minor unit), metrics within 1e-5
        assert abs(d.dirty_price - v.dirty_price) <= Decimal("0.01")
        assert abs(d.clean_price - v.clean_price) <= Decimal("0.01")
        assert abs(d.accrued_interest - v.accrued_interest) <= Decimal("0.01")
        assert abs(d.price_per_100 - v.price_per_100) <= Decimal("0.0001")
        assert abs(d.macaulay_duration - v.macaulay_duration) <= Decimal("0.00001")
        assert abs(d.modified_duration - v.modified_duration) <= Decimal("0.00001")
        assert abs(d.convexity - v.convexity) <= Decimal("0.0001")


def test_batch_pricing_api_endpoint_prices_thousands_and_handles_invalid_items(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "batch_api.db"
    settings = Settings(
        app_name="BondIQ",
        app_version="1.0.0",
        environment="test",
        database_path=db_path,
        cors_origins=("http://localhost:5173",),
        max_csv_bytes=1024 * 1024,
        log_level="WARNING",
        api_prefix="/api/v1",
        seed_demo_on_startup=True,
        frontend_dist_dir=PROJECT_ROOT / "frontend" / "dist_nonexistent",
    )
    with TestClient(create_app(custom_settings=settings)) as client:
        # 1,000 bonds via /api/v1/price/batch
        payload = {
            "engine_mode": "numpy_vectorized",
            "items": [
                {"bond_id": "BIQ-WORKED-2031", "market_yield": "0.10"}
                for _ in range(1000)
            ],
        }
        resp = client.post("/api/v1/price/batch", json=payload)
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 1000
        assert body["succeeded"] == 1000
        assert body["failed"] == 0
        assert body["results"][0]["clean_price"] == "9241.84"
        assert body["results"][999]["clean_price"] == "9241.84"

        # Mixed valid + invalid item
        mixed = client.post(
            "/api/v1/price/batch",
            json={
                "engine_mode": "decimal",
                "items": [
                    {"bond_id": "BIQ-WORKED-2031", "market_yield": "0.10"},
                    {"bond_id": "BIQ-WORKED-2031", "market_yield": "-0.05"},
                ],
            },
        )
        assert mixed.status_code == 200
        mdata = mixed.json()
        assert mdata["succeeded"] == 1
        assert mdata["failed"] == 1
        assert mdata["results"][1]["success"] is False
        assert "Negative market yield" in mdata["results"][1]["error_message"]
