"""End-to-end FastAPI + SQLite API integration tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from backend.app.core.config import PROJECT_ROOT, Settings
from backend.app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "test_bondiq.db"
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
    app = create_app(custom_settings=settings)
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_seeded_sample_data(client: TestClient) -> None:
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["bonds_count"] >= 7
    assert body["market_yields_count"] >= 13

    bonds = client.get("/api/v1/bonds")
    assert bonds.status_code == 200
    bond_ids = {item["bond_id"] for item in bonds.json()["items"]}
    assert "BIQ-WORKED-2031" in bond_ids


def test_create_and_fetch_bond_plus_duplicate_rejected(client: TestClient) -> None:
    payload = {
        "bond_id": "API-CUSTOM-01",
        "name": "API Custom Bond 7.5%",
        "issuer": "Test Issuer",
        "currency": "INR",
        "face_value": "10000",
        "coupon_rate": "0.075",
        "issue_date": "2026-01-01",
        "settlement_date": "2026-01-01",
        "maturity_date": "2030-01-01",
        "payment_frequency": "SEMI_ANNUAL",
        "day_count_convention": "ACT/365_FIXED",
    }
    resp = client.post("/api/v1/bonds", json=payload)
    assert resp.status_code == 201
    assert resp.json()["bond_id"] == "API-CUSTOM-01"

    dup = client.post("/api/v1/bonds", json=payload)
    assert dup.status_code == 409
    assert dup.json()["error_code"] == "DUPLICATE_RECORD"

    fetched = client.get("/api/v1/bonds/API-CUSTOM-01")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "API Custom Bond 7.5%"

    missing = client.get("/api/v1/bonds/NON-EXISTENT")
    assert missing.status_code == 404


def test_pricing_worked_example_ytm_and_cashflows(client: TestClient) -> None:
    price_resp = client.post(
        "/api/v1/pricing/calculate",
        json={"bond_id": "BIQ-WORKED-2031", "market_yield": "0.10"},
    )
    assert price_resp.status_code == 200
    data = price_resp.json()
    assert data["clean_price"] == "9241.84"
    assert data["dirty_price"] == "9241.84"
    assert data["accrued_interest"] == "0.00"
    assert data["explanation"]["price_classification"] == "Discount"
    assert len(data["cash_flows"]) == 5

    ytm_resp = client.post(
        "/api/v1/pricing/ytm",
        json={
            "bond_id": "BIQ-WORKED-2031",
            "target_price": data["clean_price"],
            "price_type": "CLEAN",
        },
    )
    assert ytm_resp.status_code == 200
    ytm_data = ytm_resp.json()
    assert ytm_data["converged"] is True
    assert abs(float(ytm_data["ytm"]) - 0.10) < 1e-4

    cf_resp = client.post(
        "/api/v1/pricing/cashflows",
        json={"bond_id": "BIQ-WORKED-2031", "market_yield": "0.10"},
    )
    assert cf_resp.status_code == 200
    assert cf_resp.json()["total_periods"] == 5


def test_analytics_duration_convexity_and_sensitivity(client: TestClient) -> None:
    dur = client.post(
        "/api/v1/analytics/duration",
        json={"bond_id": "BIQ-WORKED-2031", "market_yield": "0.10"},
    )
    assert dur.status_code == 200
    assert float(dur.json()["macaulay_duration"]) > float(dur.json()["modified_duration"])

    conv = client.post(
        "/api/v1/analytics/convexity",
        json={"bond_id": "BIQ-WORKED-2031", "market_yield": "0.10"},
    )
    assert conv.status_code == 200
    assert float(conv.json()["convexity"]) > 0

    sens = client.post(
        "/api/v1/analytics/sensitivity",
        json={
            "bond_id": "BIQ-WORKED-2031",
            "base_yield": "0.015",
            "shocks_bps": [-200, -100, 0, 100, 200],
        },
    )
    assert sens.status_code == 200
    scenarios = sens.json()["scenarios"]
    assert scenarios[0]["is_valid"] is False  # 1.5% - 200bps = -0.5% rejected
    assert scenarios[2]["shock_bps"] == 0
    assert scenarios[2]["is_valid"] is True
    assert len(sens.json()["price_yield_curve"]) > 5


def test_market_data_csv_import_validation_and_error_report(client: TestClient) -> None:
    # Partial valid + malformed + duplicate upload
    csv_content = (
        "instrument_id,observation_date,market_yield_pct,currency,source_name,source_type\n"
        "EXT-GSEC-10Y,2026-12-02,7.1850,INR,FBIL Test CSV,external_imported\n"
        "BAD-ROW-DATE,not-a-date,7.10,INR,FBIL Test CSV,external_imported\n"
        "EXT-GSEC-10Y,2026-12-02,7.1850,INR,FBIL Test CSV,external_imported\n"
    )
    upload = client.post(
        "/api/v1/market-data/import",
        files={"file": ("fbil_sample.csv", csv_content.encode("utf-8"), "text/csv")},
    )
    assert upload.status_code == 201
    res = upload.json()
    assert res["accepted_count"] == 1
    assert res["rejected_count"] == 2
    assert res["duplicate_count"] == 1
    assert res["error_report_url"] is not None

    err_csv = client.get(res["error_report_url"])
    assert err_csv.status_code == 200
    assert "BAD-ROW-DATE" in err_csv.text

    history = client.get("/api/v1/market-data/history")
    assert history.status_code == 200
    assert history.json()["total"] >= 2

    # Completely malformed CSV returns 422 without stack trace
    bad_upload = client.post(
        "/api/v1/market-data/import",
        files={"file": ("bad.csv", b"wrong_col_1,wrong_col_2\n1,2\n", "text/csv")},
    )
    assert bad_upload.status_code == 422
    assert bad_upload.json()["error_code"] == "MARKET_DATA_VALIDATION_ERROR"
    assert "Traceback" not in bad_upload.text


def test_demand_scenario_endpoint_explicitly_labelled_modelled(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/demand/scenario",
        json={
            "reference_price": "100",
            "reference_demand": "5000",
            "elasticity": "-1.25",
            "scenario_price": "95",
            "scenario_label": "Discount Price Test",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_modelled"] is True
    assert "Modelled scenario estimate" in data["model_disclaimer"]
    assert float(data["estimated_demand"]) > 5000.0
    assert len(data["elasticity_sensitivity_table"]) >= 5


def test_demand_scenario_derived_from_bond_and_yield_shock(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/demand/scenario",
        json={
            "bond_id": "BIQ-WORKED-2031",
            "base_yield": "0.10",
            "yield_shock_bps": 100,
            "reference_demand": "10000",
            "elasticity": "-1.5",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["price_derivation_method"] == "full_dcf_repricing"
    assert data["reference_price"] == "9241.8400"
    assert float(data["scenario_price"]) < float(data["reference_price"])
    assert float(data["estimated_demand"]) > 10000.0
    assert data["price_elasticity_of_yield_analytic"] is not None
    assert data["price_elasticity_of_yield_numerical"] is not None
    assert float(data["price_elasticity_of_yield_diff"]) < 1e-4
    assert "not observed market demand" in data["model_disclaimer"]
    assert len(data["elasticity_sensitivity_table"]) >= 5


def test_system_run_invariants_and_invalid_over_100y_bond_rejected(client: TestClient) -> None:
    over_100y = client.post(
        "/api/v1/bonds",
        json={
            "bond_id": "BAD-101Y",
            "name": "Ultra Long > 100Y",
            "issuer": "Test",
            "currency": "INR",
            "face_value": "1000",
            "coupon_rate": "0.07",
            "issue_date": "2026-01-01",
            "settlement_date": "2026-01-01",
            "maturity_date": "2130-01-01",
            "payment_frequency": "ANNUAL",
            "day_count_convention": "ACT/365_FIXED",
        },
    )
    assert over_100y.status_code == 422
    assert over_100y.json()["error_code"] == "INVALID_DATE_RANGE"

    inv_resp = client.post("/api/v1/system/run-invariants")
    assert inv_resp.status_code == 200
    inv_data = inv_resp.json()
    assert inv_data["status"] == "passed"
    assert inv_data["passed"] >= 13
    assert inv_data["failed"] == 0

    sys_info = client.get("/api/v1/system/info")
    assert sys_info.status_code == 200
    assert sys_info.json()["last_invariant_report_present"] is True
    assert sys_info.json()["last_invariant_summary"]["status"] == "passed"


def test_market_data_require_known_instruments_and_bond_linked_manual_demand(
    client: TestClient,
) -> None:
    # Unknown instrument reference rejected when require_known_instruments=true
    unknown_csv = (
        "instrument_id,observation_date,market_yield_pct,currency,source_name,source_type,observation_type\n"
        "UNKNOWN-BOND-999,2026-12-04,7.25,INR,Test Source,external_imported,instrument_yield\n"
    )
    rejected = client.post(
        "/api/v1/market-data/import?require_known_instruments=true&strict_mode=true",
        files={"file": ("unknown_ref.csv", unknown_csv.encode("utf-8"), "text/csv")},
    )
    assert rejected.status_code == 422
    assert rejected.json()["details"]["errors"][0]["error_type"] == "unknown_instrument_reference"

    # Known bond reference passes with file_size_bytes populated
    known_csv = (
        "instrument_id,observation_date,market_yield_pct,currency,source_name,source_type,observation_type\n"
        "BIQ-WORKED-2031,2026-12-04,9.85,INR,Test Source,external_imported,instrument_yield\n"
    )
    accepted = client.post(
        "/api/v1/market-data/import?require_known_instruments=true",
        files={"file": ("known_ref.csv", known_csv.encode("utf-8"), "text/csv")},
    )
    assert accepted.status_code == 201
    assert accepted.json()["file_size_bytes"] == len(known_csv.encode("utf-8"))

    # Bond-linked manual price slider mode preserves manual P0/P while attaching analytic eps_y
    demand_resp = client.post(
        "/api/v1/demand/scenario",
        json={
            "bond_id": "BIQ-WORKED-2031",
            "base_yield": "0.10",
            "reference_price": "9241.84",
            "scenario_price": "8900.00",
            "reference_demand": "10000",
            "elasticity": "-1.4",
            "scenario_label": "Manual Slider on Loaded Bond",
        },
    )
    assert demand_resp.status_code == 200
    djson = demand_resp.json()
    assert djson["reference_price"] == "9241.8400"
    assert djson["scenario_price"] == "8900.0000"
    assert djson["price_elasticity_of_yield_analytic"] is not None
    assert djson["price_elasticity_of_yield_numerical"] is not None
