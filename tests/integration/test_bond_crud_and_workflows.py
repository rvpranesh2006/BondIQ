"""Integration tests for Bond CRUD lifecycle, validation, persistence isolation, and telemetry."""

from __future__ import annotations

from pathlib import Path

import pytest
from backend.app.core.config import PROJECT_ROOT, Settings
from backend.app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "crud_test_bondiq.db"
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


def _valid_bond_payload(bond_id: str = "NEW-BOND-2032") -> dict[str, object]:
    return {
        "bond_id": bond_id,
        "name": "Example Corp 8.25% 2032",
        "issuer": "Example Corp Ltd.",
        "currency": "INR",
        "face_value": "10000",
        "coupon_rate": "0.0825",
        "issue_date": "2026-01-15",
        "settlement_date": "2026-06-15",
        "maturity_date": "2032-01-15",
        "payment_frequency": "SEMI_ANNUAL",
        "day_count_convention": "ACT/365_FIXED",
        "coupon_type": "FIXED",
        "compounding_convention": "PERIODIC",
        "business_day_convention": "UNADJUSTED",
        "calendar": "NONE",
        "is_synthetic": False,
        "reference_yield": "0.0775",
        "notes": "Created in CRUD integration test",
    }


def test_create_retrieve_and_price_new_bond(client: TestClient) -> None:
    payload = _valid_bond_payload("CORP-NEW-2032")
    created = client.post("/api/v1/bonds", json=payload)
    assert created.status_code == 201
    data = created.json()
    assert data["bond_id"] == "CORP-NEW-2032"
    assert data["is_synthetic"] is False

    # Persists in list and single retrieval
    fetched = client.get("/api/v1/bonds/CORP-NEW-2032")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Example Corp 8.25% 2032"

    all_bonds = client.get("/api/v1/bonds").json()["items"]
    assert any(b["bond_id"] == "CORP-NEW-2032" for b in all_bonds)

    # Newly created bond can be priced immediately with risk metrics + cash flows
    priced = client.post(
        "/api/v1/pricing/calculate",
        json={"bond_id": "CORP-NEW-2032", "market_yield": "0.0775"},
    )
    assert priced.status_code == 200
    pdata = priced.json()
    assert float(pdata["clean_price"]) > 10000.0  # coupon 8.25% > yield 7.75%
    assert float(pdata["dirty_price"]) > float(pdata["clean_price"])
    assert float(pdata["accrued_interest"]) > 0.0
    assert float(pdata["macaulay_duration"]) > float(pdata["modified_duration"]) > 0.0
    assert float(pdata["convexity"]) > 0.0
    assert float(pdata["dv01"]) > 0.0
    assert len(pdata["cash_flows"]) == 12


def test_create_bond_rejects_invalid_and_duplicate_inputs(client: TestClient) -> None:
    # Missing required fields
    missing = client.post("/api/v1/bonds", json={"bond_id": "MISSING-FIELDS"})
    assert missing.status_code == 422

    # Invalid face value
    bad_face = _valid_bond_payload("BAD-FACE")
    bad_face["face_value"] = "-500"
    assert client.post("/api/v1/bonds", json=bad_face).status_code == 422

    # Invalid dates (settlement after maturity)
    bad_dates = _valid_bond_payload("BAD-DATE")
    bad_dates["settlement_date"] = "2033-01-01"
    assert client.post("/api/v1/bonds", json=bad_dates).status_code == 422

    # Unsupported convention
    bad_conv = _valid_bond_payload("BAD-CONV")
    bad_conv["day_count_convention"] = "ACT/999"
    assert client.post("/api/v1/bonds", json=bad_conv).status_code == 422

    # Duplicate bond ID
    first = client.post("/api/v1/bonds", json=_valid_bond_payload("DUP-CHECK-1"))
    assert first.status_code == 201
    dup = client.post("/api/v1/bonds", json=_valid_bond_payload("DUP-CHECK-1"))
    assert dup.status_code == 409
    assert dup.json()["error_code"] == "DUPLICATE_RECORD"


def test_update_save_as_new_duplicate_and_delete_isolation(client: TestClient) -> None:
    # Create original bond
    orig_payload = _valid_bond_payload("ORIG-2030")
    assert client.post("/api/v1/bonds", json=orig_payload).status_code == 201

    # Update existing bond cleanly
    updated_payload = {**orig_payload, "name": "Updated Corp 8.75% 2030", "coupon_rate": "0.0875"}
    upd = client.put("/api/v1/bonds/ORIG-2030", json=updated_payload)
    assert upd.status_code == 200
    assert upd.json()["name"] == "Updated Corp 8.75% 2030"
    assert upd.json()["updated_at"] is not None

    # Mismatched path vs payload bond_id cannot silently overwrite another bond
    mismatch = {**orig_payload, "bond_id": "BIQ-WORKED-2031"}
    mismatched_resp = client.put("/api/v1/bonds/ORIG-2030", json=mismatch)
    assert mismatched_resp.status_code == 422

    # Save As New / Duplicate creates distinct instrument leaving original untouched
    copy_payload = {**updated_payload, "bond_id": "ORIG-2030-COPY", "name": "Copy Bond"}
    assert client.post("/api/v1/bonds", json=copy_payload).status_code == 201
    assert client.get("/api/v1/bonds/ORIG-2030").json()["name"] == "Updated Corp 8.75% 2030"

    # Delete copy leaves ORIG-2030, BIQ-WORKED-2031, and market yields completely intact
    before_mkt_count = client.get("/api/v1/market-data").json()["total"]
    deleted = client.delete("/api/v1/bonds/ORIG-2030-COPY")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "bond_id": "ORIG-2030-COPY"}
    assert client.get("/api/v1/bonds/ORIG-2030-COPY").status_code == 404
    assert client.get("/api/v1/bonds/ORIG-2030").status_code == 200
    assert client.get("/api/v1/bonds/BIQ-WORKED-2031").status_code == 200
    assert client.get("/api/v1/market-data").json()["total"] == before_mkt_count


def test_market_data_record_provenance_and_system_telemetry(client: TestClient) -> None:
    # Price worked example so latest_calculation_at updates
    worked = client.post(
        "/api/v1/pricing/calculate",
        json={"bond_id": "BIQ-WORKED-2031", "market_yield": "0.10"},
    )
    assert worked.status_code == 200
    assert worked.json()["clean_price"] == "9241.84"

    sys_info = client.get("/api/v1/system/info").json()
    assert sys_info["engine_version"] == "1.0.0"
    assert sys_info["frontend_version"] == "1.0.0"
    assert sys_info["latest_calculation_at"] is not None
    assert sys_info["successful_calculations_count"] >= 1

    # Import CSV and check per-record provenance tracking
    csv_bytes = (
        b"instrument_id,observation_date,market_yield_pct,currency,source_name,source_type\n"
        b"EXT-FBIL-05Y,2026-12-04,7.1450,INR,FBIL Uploaded Curve,external_imported\n"
    )
    imp = client.post(
        "/api/v1/market-data/import",
        files={"file": ("fbil_dec04.csv", csv_bytes, "text/csv")},
    )
    assert imp.status_code == 201

    records = client.get("/api/v1/market-data?instrument_id=EXT-FBIL-05Y").json()["items"]
    assert len(records) == 1
    rec = records[0]
    assert rec["source_name"] == "FBIL Uploaded Curve"
    assert rec["original_filename"] == "fbil_dec04.csv"
    assert rec["record_status"] == "ACCEPTED"
    assert "Valid" in rec["validation_result"]
    assert rec["imported_at"] != ""
