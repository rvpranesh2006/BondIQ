"""Unit and API tests for yield-curve separation, validation, interpolation, and curve pricing."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from backend.app.core.config import PROJECT_ROOT, Settings
from backend.app.core.errors import DomainValidationError
from backend.app.domain.enums import (
    CurveExtrapolationMethod,
    CurveInterpolationMethod,
)
from backend.app.engine.yield_curve import (
    CurvePillar,
    interpolate_curve_rate,
    validate_curve_pillars,
)
from backend.app.main import create_app
from backend.app.market.data_validation import parse_and_validate_market_yield_csv
from fastapi.testclient import TestClient


def _pillar(tenor: str, rate: str, instr: str = "P") -> CurvePillar:
    return CurvePillar(
        instrument_id=f"{instr}-{tenor}Y",
        tenor_years=Decimal(tenor),
        zero_rate=Decimal(rate),
        observation_date="2026-12-01",
        currency="INR",
        source_name="Test Curve",
        source_type="synthetic_demo",
    )


def test_linear_zero_and_log_linear_df_interpolation_and_extrapolation() -> None:
    pillars = [_pillar("1", "0.06"), _pillar("3", "0.08"), _pillar("5", "0.09")]

    # Linear on zero rates at 2Y -> 7.0%
    r_lin = interpolate_curve_rate(
        pillars, Decimal("2"), method=CurveInterpolationMethod.LINEAR_ZERO
    )
    assert r_lin == Decimal("0.07")

    # Log-linear on DF at 2Y: exp(-r(2)*2) = sqrt(exp(-0.06*1)*exp(-0.08*3))
    # => r(2)*2 = (0.06*1 + 0.08*3)/2 = 0.15 => r(2) = 0.075
    r_df = interpolate_curve_rate(
        pillars, Decimal("2"), method=CurveInterpolationMethod.LOG_LINEAR_DF
    )
    assert abs(r_df - Decimal("0.075")) < Decimal("1e-12")

    # Flat extrapolation
    assert (
        interpolate_curve_rate(
            pillars, Decimal("0.5"), extrapolation=CurveExtrapolationMethod.FLAT
        )
        == Decimal("0.06")
    )
    assert (
        interpolate_curve_rate(
            pillars, Decimal("10"), extrapolation=CurveExtrapolationMethod.FLAT
        )
        == Decimal("0.09")
    )

    # Explicit out-of-range error mode
    with pytest.raises(DomainValidationError, match="outside curve pillar range"):
        interpolate_curve_rate(
            pillars, Decimal("10"), extrapolation=CurveExtrapolationMethod.ERROR
        )


def test_validate_curve_pillars_rejects_duplicate_and_absurd_inputs() -> None:
    with pytest.raises(DomainValidationError, match="Duplicate curve pillar tenor"):
        validate_curve_pillars([_pillar("2", "0.07"), _pillar("2", "0.075")])

    with pytest.raises(DomainValidationError, match="absurd"):
        validate_curve_pillars([_pillar("1", "0.85")])

    with pytest.raises(DomainValidationError, match="jump"):
        validate_curve_pillars([_pillar("1", "0.06"), _pillar("2", "0.40")])


def test_csv_rejects_non_monotone_and_absurd_curve_pillars() -> None:
    csv_bad = (
        "instrument_id,observation_date,market_yield_pct,currency,source_name,source_type,observation_type,tenor_years\n"
        "C-05Y,2026-12-01,7.10,INR,Custom Curve,external_imported,curve_pillar,5.0\n"
        "C-02Y,2026-12-01,6.80,INR,Custom Curve,external_imported,curve_pillar,2.0\n"
        "C-08Y,2026-12-01,60.00,INR,Custom Curve,external_imported,curve_pillar,8.0\n"
    )
    valid, errors, total = parse_and_validate_market_yield_csv(csv_bad)
    assert total == 3
    assert len(valid) == 1
    assert len(errors) == 2
    assert errors[0].error_type == "non_monotone_curve_pillar"
    assert errors[1].error_type == "absurd_curve_pillar"


def test_curve_endpoint_excludes_instrument_yields_and_supports_price_off_curve(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "curve_test.db"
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
        inr_curve = client.get("/api/v1/market-data/curve?currency=INR").json()
        pillar_ids = {p["instrument_id"] for p in inr_curve["pillars"]}
        assert "BIQ-WORKED-2031" not in pillar_ids
        assert "SYNTH-INR-05Y" in pillar_ids
        # No 10% spike in INR curve pillars
        assert all(float(p["zero_rate_pct"]) < 8.0 for p in inr_curve["pillars"])

        usd_curve = client.get("/api/v1/market-data/curve?currency=USD").json()
        assert all(p["currency"] == "USD" for p in usd_curve["pillars"])
        assert len(usd_curve["pillars"]) == 4

        # Price BIQ-WORKED-2031 (5Y INR) off curve with +50 bps spread -> base ~7.14% + 0.50% = ~7.64%
        priced = client.post(
            "/api/v1/pricing/calculate",
            json={
                "bond_id": "BIQ-WORKED-2031",
                "price_off_curve": True,
                "curve_interpolation_method": "LINEAR_ZERO",
                "curve_spread_bps": "50",
            },
        )
        assert priced.status_code == 200
        pdata = priced.json()
        assert pdata["pricing_source"] == "curve_interpolated"
        assert abs(float(pdata["curve_base_yield"]) - 0.0714) < 0.002
        assert abs(float(pdata["market_yield"]) - (float(pdata["curve_base_yield"]) + 0.005)) < 1e-6
