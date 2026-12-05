"""End-to-end live HTTP smoke test against a freshly started BondIQ server process."""

from __future__ import annotations

import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def wait_for_health(base_url: str, timeout_sec: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout_sec
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(f"{base_url}/api/v1/health", timeout=2.0)
            if resp.status_code == 200:
                return resp.json()
        except Exception as exc:
            last_err = exc
        time.sleep(0.4)
    raise RuntimeError(f"Server did not become healthy within {timeout_sec}s: {last_err}")


def main() -> int:
    port = 18089
    base_url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "smoke_bondiq.db"
        env = os.environ.copy()
        env["BONDIQ_DATABASE_PATH"] = str(db_path)
        env["BONDIQ_SEED_DEMO_ON_STARTUP"] = "true"

        proc = subprocess.Popen(
            [sys.executable, str(PROJECT_ROOT / "scripts" / "run_app.py")],
            cwd=str(PROJECT_ROOT),
            env={**env, "BONDIQ_HOST": "127.0.0.1", "BONDIQ_PORT": str(port)},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            t_start = time.perf_counter()
            health = wait_for_health(base_url)
            startup_sec = time.perf_counter() - t_start
            assert health["status"] == "ok", f"Unexpected health: {health}"
            assert health["bonds_count"] >= 7, "Expected sample bonds to be seeded."

            spa_resp = httpx.get(f"{base_url}/", timeout=5.0)
            spa_resp.raise_for_status()
            assert "<title>BondIQ" in spa_resp.text, "Expected compiled React SPA HTML at /"

            sys_resp = httpx.get(f"{base_url}/api/v1/system/info", timeout=5.0)
            sys_resp.raise_for_status()
            assert sys_resp.json()["last_benchmark_report_present"] is True

            bonds_resp = httpx.get(f"{base_url}/api/v1/bonds", timeout=5.0)
            bonds_resp.raise_for_status()
            bonds = bonds_resp.json()["items"]
            assert any(b["bond_id"] == "BIQ-WORKED-2031" for b in bonds)

            price_resp = httpx.post(
                f"{base_url}/api/v1/pricing/calculate",
                json={"bond_id": "BIQ-WORKED-2031", "market_yield": "0.10"},
                timeout=5.0,
            )
            price_resp.raise_for_status()
            pdata = price_resp.json()
            clean_val = float(pdata["clean_price"])
            assert math.isfinite(clean_val) and clean_val > 0
            assert pdata["clean_price"] == "9241.84"
            assert len(pdata["cash_flows"]) == 5

            mkt_resp = httpx.get(f"{base_url}/api/v1/market-data", timeout=5.0)
            mkt_resp.raise_for_status()
            assert mkt_resp.json()["total"] >= 13

            # Verify full Bond CRUD lifecycle against live HTTP + SQLite
            new_bond = {
                "bond_id": "SMOKE-NEW-2032",
                "name": "Smoke Test 8.5% 2032",
                "issuer": "Smoke Issuer",
                "currency": "INR",
                "face_value": "10000",
                "coupon_rate": "0.085",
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
                "reference_yield": "0.08",
            }
            c_resp = httpx.post(f"{base_url}/api/v1/bonds", json=new_bond, timeout=5.0)
            c_resp.raise_for_status()

            p_new = httpx.post(
                f"{base_url}/api/v1/pricing/calculate",
                json={"bond_id": "SMOKE-NEW-2032", "market_yield": "0.08"},
                timeout=5.0,
            )
            p_new.raise_for_status()
            assert float(p_new.json()["modified_duration"]) > 0

            u_resp = httpx.put(
                f"{base_url}/api/v1/bonds/SMOKE-NEW-2032",
                json={**new_bond, "name": "Smoke Test 8.5% 2032 Edited"},
                timeout=5.0,
            )
            u_resp.raise_for_status()
            assert u_resp.json()["name"] == "Smoke Test 8.5% 2032 Edited"

            # Ensure worked example remains intact
            worked_check = httpx.post(
                f"{base_url}/api/v1/pricing/calculate",
                json={"bond_id": "BIQ-WORKED-2031", "market_yield": "0.10"},
                timeout=5.0,
            )
            worked_check.raise_for_status()
            assert worked_check.json()["clean_price"] == "9241.84"

            d_resp = httpx.delete(f"{base_url}/api/v1/bonds/SMOKE-NEW-2032", timeout=5.0)
            d_resp.raise_for_status()
            assert d_resp.json()["deleted"] is True

            # Verify stress testing & demand endpoints live
            sens = httpx.post(
                f"{base_url}/api/v1/analytics/sensitivity",
                json={"bond_id": "BIQ-WORKED-2031", "base_yield": "0.10", "shocks_bps": [-200, 0, 200]},
                timeout=5.0,
            )
            sens.raise_for_status()
            assert len(sens.json()["scenarios"]) == 3

            dem = httpx.post(
                f"{base_url}/api/v1/demand/scenario",
                json={
                    "bond_id": "BIQ-WORKED-2031",
                    "base_yield": "0.10",
                    "yield_shock_bps": 100,
                    "reference_demand": "10000",
                    "elasticity": "-1.4",
                },
                timeout=5.0,
            )
            dem.raise_for_status()
            dem_json = dem.json()
            assert dem_json["is_modelled"] is True
            assert dem_json["price_derivation_method"] == "full_dcf_repricing"

            curve = httpx.get(
                f"{base_url}/api/v1/market-data/curve?currency=INR&method=LINEAR_ZERO",
                timeout=5.0,
            )
            curve.raise_for_status()
            assert len(curve.json()["pillars"]) >= 5

            batch = httpx.post(
                f"{base_url}/api/v1/price/batch",
                json={
                    "engine_mode": "numpy_vectorized",
                    "items": [{"bond_id": "BIQ-WORKED-2031", "market_yield": "0.10"}] * 10,
                },
                timeout=5.0,
            )
            batch.raise_for_status()
            assert batch.json()["succeeded"] == 10
            assert startup_sec < 180.0, f"Startup took {startup_sec:.2f}s (>180s)"

            print(
                f"Smoke test PASSED in {startup_sec:.2f}s: spa=ok, health=ok, bonds={health['bonds_count']}, "
                f"BIQ-WORKED-2031 clean_price={pdata['clean_price']}, "
                f"cash_flows={len(pdata['cash_flows'])}, market_yields={mkt_resp.json()['total']}, "
                f"curve=ok, batch=ok, crud_cycle=ok, stress=ok, demand=ok"
            )
            return 0
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
