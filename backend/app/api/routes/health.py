"""Health check and system metadata endpoints."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

from fastapi import APIRouter, Depends

from backend.app.api.deps import (
    get_app_settings,
    get_bond_repo,
    get_calc_repo,
    get_db,
    get_market_repo,
)
from backend.app.core.config import PROJECT_ROOT, Settings
from backend.app.domain.enums import (
    CompoundingConvention,
    Currency,
    DayCountConvention,
    PaymentFrequency,
)
from backend.app.schemas.common import ConventionMetadata, HealthResponse, SystemInfoResponse
from backend.app.storage.database import DatabaseManager
from backend.app.storage.repositories import (
    BondRepository,
    CalculationLogRepository,
    MarketDataRepository,
)

router = APIRouter(tags=["System & Health"])


@router.get("/health", response_model=HealthResponse)
def health_check(
    settings: Settings = Depends(get_app_settings),
    bond_repo: BondRepository = Depends(get_bond_repo),
    market_repo: MarketDataRepository = Depends(get_market_repo),
) -> HealthResponse:
    """Report application, engine, and SQLite database health."""
    bonds_count = bond_repo.count_bonds()
    yields_summary = market_repo.get_summary_stats()
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database_status="connected",
        bonds_count=bonds_count,
        market_yields_count=int(yields_summary["total_records"] or 0),
    )


@router.get("/system/info", response_model=SystemInfoResponse)
def system_info(
    settings: Settings = Depends(get_app_settings),
    bond_repo: BondRepository = Depends(get_bond_repo),
    market_repo: MarketDataRepository = Depends(get_market_repo),
    calc_repo: CalculationLogRepository = Depends(get_calc_repo),
) -> SystemInfoResponse:
    """Return factual system capabilities, conventions, dataset counts, and measured benchmark status."""
    yields_summary = market_repo.get_summary_stats()

    dcc_descriptions = {
        DayCountConvention.ACT_ACT_ISDA: "Splits intervals across calendar years using 366 days for leap years and 365 for standard years.",
        DayCountConvention.ACT_360: "Actual elapsed calendar days divided by 360.",
        DayCountConvention.ACT_365_FIXED: "Actual elapsed calendar days divided by 365.",
        DayCountConvention.THIRTY_360_US: "30/360 US (SIA / NASD Bond Basis): if D1 and D2 are Feb month-end, D2=30; if D1 is Feb month-end, D1=30; if D2=31 and D1>=30, D2=30; if D1=31, D1=30.",
        DayCountConvention.THIRTY_E_360: "ISDA 2006 §4.16(g) 30E/360 Eurobond Basis: D1=31->30 and D2=31->30 unconditionally.",
    }
    freq_descriptions = {
        PaymentFrequency.ANNUAL: "1 coupon period per year (12-month intervals).",
        PaymentFrequency.SEMI_ANNUAL: "2 coupon periods per year (6-month intervals).",
        PaymentFrequency.QUARTERLY: "4 coupon periods per year (3-month intervals).",
        PaymentFrequency.MONTHLY: "12 coupon periods per year (1-month intervals).",
    }
    comp_descriptions = {
        CompoundingConvention.PERIODIC: "Street periodic compounding (1 + y/m)^(-p) with day-count fractional first period.",
        CompoundingConvention.DATE_EXACT: "Date-based compounding (1 + y/m)^(-m * year_fraction(settlement, payment_date)).",
    }

    frontend_version = "1.0.0"
    pkg_json = Path(PROJECT_ROOT) / "frontend" / "package.json"
    if pkg_json.exists():
        try:
            frontend_version = str(
                json.loads(pkg_json.read_text(encoding="utf-8")).get("version", "1.0.0")
            )
        except Exception:
            frontend_version = "1.0.0"

    test_json = Path(PROJECT_ROOT) / "docs" / "test_summary.json"
    last_test_summary = None
    if test_json.exists():
        try:
            last_test_summary = json.loads(test_json.read_text(encoding="utf-8"))
        except Exception:
            last_test_summary = None

    inv_json = Path(PROJECT_ROOT) / "docs" / "invariant_summary.json"
    last_invariant_summary = None
    if inv_json.exists():
        try:
            last_invariant_summary = json.loads(inv_json.read_text(encoding="utf-8"))
        except Exception:
            last_invariant_summary = None

    latest_bench_json = Path(PROJECT_ROOT) / "benchmarks" / "latest.json"
    fallback_bench_json = Path(PROJECT_ROOT) / "docs" / "benchmark_summary.json"
    last_benchmark_summary = None
    bench_source = latest_bench_json if latest_bench_json.exists() else fallback_bench_json
    if bench_source.exists():
        try:
            last_benchmark_summary = json.loads(bench_source.read_text(encoding="utf-8"))
        except Exception:
            last_benchmark_summary = None

    return SystemInfoResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        engine_version=settings.app_version,
        frontend_version=frontend_version,
        environment=settings.environment,
        database_path=str(settings.database_path.name),
        bonds_count=bond_repo.count_bonds(),
        market_yields_count=int(yields_summary["total_records"] or 0),
        successful_calculations_count=calc_repo.count_successful(),
        latest_calculation_at=calc_repo.get_latest_calculation_at(),
        latest_import_date=(
            str(yields_summary["latest_import_date"])
            if yields_summary["latest_import_date"] is not None
            else None
        ),
        latest_import_filename=(
            str(yields_summary["latest_import_filename"])
            if yields_summary["latest_import_filename"] is not None
            else None
        ),
        latest_import_source_type=(
            str(yields_summary["latest_import_source_type"])
            if yields_summary["latest_import_source_type"] is not None
            else None
        ),
        day_count_conventions=[
            ConventionMetadata(code=d.value, label=d.label, description=dcc_descriptions[d])
            for d in DayCountConvention
        ],
        payment_frequencies=[
            ConventionMetadata(code=f.value, label=f.label, description=freq_descriptions[f])
            for f in PaymentFrequency
        ],
        compounding_conventions=[
            ConventionMetadata(code=c.value, label=c.value, description=comp_descriptions[c])
            for c in CompoundingConvention
        ],
        supported_currencies=[c.value for c in Currency],
        last_test_report_present=last_test_summary is not None,
        last_test_summary=last_test_summary,
        last_invariant_report_present=last_invariant_summary is not None,
        last_invariant_summary=last_invariant_summary,
        last_benchmark_report_present=last_benchmark_summary is not None,
        last_benchmark_summary=last_benchmark_summary,
    )


@router.post("/system/run-invariants")
def run_invariant_checks_endpoint() -> dict[str, object]:
    """Execute pytest on tests/invariants, persist docs/invariant_summary.json, and return the report."""
    start = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/invariants", "-v", "--tb=short"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    elapsed = round(time.perf_counter() - start, 3)
    combined = f"{proc.stdout}\n{proc.stderr}"

    passed_match = re.search(r"(\d+)\s+passed", combined)
    failed_match = re.search(r"(\d+)\s+failed", combined)
    error_match = re.search(r"(\d+)\s+error", combined)
    skipped_match = re.search(r"(\d+)\s+skipped", combined)

    passed = int(passed_match.group(1)) if passed_match else 0
    failed = int(failed_match.group(1)) if failed_match else 0
    errors = int(error_match.group(1)) if error_match else 0
    skipped = int(skipped_match.group(1)) if skipped_match else 0
    total = passed + failed + errors + skipped

    raw_excerpt = proc.stdout[-4000:] if proc.stdout else combined[-4000:]
    sanitized_excerpt = re.sub(
        re.escape(str(PROJECT_ROOT)), "<workspace>", raw_excerpt, flags=re.IGNORECASE
    )

    summary = {
        "status": "passed" if proc.returncode == 0 else "failed",
        "exit_code": proc.returncode,
        "passed": passed,
        "failed": failed + errors,
        "skipped": skipped,
        "total": total,
        "duration_sec": elapsed,
        "executed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "command": "python -m pytest tests/invariants -v --tb=short",
        "output_excerpt": sanitized_excerpt,
    }

    inv_path = Path(PROJECT_ROOT) / "docs" / "invariant_summary.json"
    inv_path.parent.mkdir(parents=True, exist_ok=True)
    inv_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


@router.post("/system/reset-demo")
def reset_demo_database(db: DatabaseManager = Depends(get_db)) -> dict[str, object]:
    """Reset local SQLite tables and reload deterministic sample bonds and synthetic yields."""
    counts = db.reset_demo_data()
    return {
        "status": "reset_complete",
        "bonds_seeded": counts["bonds_inserted"],
        "yields_seeded": counts["yields_inserted"],
    }
