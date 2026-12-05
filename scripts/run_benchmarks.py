"""Reproducible performance benchmark script for the BondIQ pricing engine."""

from __future__ import annotations

import importlib.metadata
import json
import os
import platform
import random
import sys
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.domain.enums import Currency, DayCountConvention, PaymentFrequency
from backend.app.domain.models import Bond
from backend.app.engine.pricing import price_bond

RANDOM_SEED = 42
WORKLOAD_SIZES = (100, 1000, 10000)
WARMUP_COUNT = 25


def _generate_deterministic_inputs(count: int, seed: int = RANDOM_SEED) -> list[tuple[Bond, Decimal]]:
    rng = random.Random(seed + count)
    freqs = (
        PaymentFrequency.ANNUAL,
        PaymentFrequency.SEMI_ANNUAL,
        PaymentFrequency.QUARTERLY,
    )
    dccs = tuple(DayCountConvention)
    currencies = (Currency.INR, Currency.USD, Currency.EUR)

    items: list[tuple[Bond, Decimal]] = []
    base_issue = date(2025, 1, 15)
    for idx in range(count):
        years = rng.choice((2, 3, 5, 7, 10))
        settle_offset = rng.randint(0, 180)
        coupon = Decimal(str(round(rng.uniform(0.03, 0.11), 4)))
        mkt_yield = Decimal(str(round(rng.uniform(0.03, 0.12), 4)))
        bond = Bond(
            bond_id=f"BENCH-{count}-{idx}",
            name=f"Benchmark Bond {idx}",
            issuer="BondIQ Benchmark Generator",
            currency=rng.choice(currencies),
            face_value=Decimal(rng.choice(("1000", "10000", "100000"))),
            coupon_rate=coupon,
            issue_date=base_issue,
            settlement_date=base_issue + timedelta(days=settle_offset),
            maturity_date=date(base_issue.year + years, base_issue.month, base_issue.day),
            payment_frequency=rng.choice(freqs),
            day_count_convention=rng.choice(dccs),
        )
        items.append((bond, mkt_yield))
    return items


def _benchmark_workload(inputs: list[tuple[Bond, Decimal]]) -> dict[str, float | int]:
    # Warm-up runs on first few instruments (excluded from timed measurements)
    for bond, yld in inputs[: min(WARMUP_COUNT, len(inputs))]:
        price_bond(bond, yld)

    latencies_ms: list[float] = []
    suite_start_ns = time.perf_counter_ns()
    for bond, yld in inputs:
        t0 = time.perf_counter_ns()
        res = price_bond(bond, yld)
        t1 = time.perf_counter_ns()
        if res.dirty_price <= Decimal("0"):
            raise RuntimeError(f"Unexpected non-positive dirty price in benchmark for {bond.bond_id}")
        latencies_ms.append((t1 - t0) / 1_000_000.0)
    suite_end_ns = time.perf_counter_ns()

    total_seconds = (suite_end_ns - suite_start_ns) / 1_000_000_000.0
    arr = np.array(latencies_ms, dtype=np.float64)
    sample_size = len(inputs)

    result: dict[str, float | int] = {
        "sample_size": sample_size,
        "total_elapsed_sec": round(total_seconds, 4),
        "throughput_calc_per_sec": round(sample_size / total_seconds, 2) if total_seconds > 0 else 0.0,
        "avg_latency_ms": round(float(np.mean(arr)), 4),
        "p50_latency_ms": round(float(np.percentile(arr, 50)), 4),
        "p95_latency_ms": round(float(np.percentile(arr, 95)), 4),
    }
    if sample_size >= 100:
        result["p99_latency_ms"] = round(float(np.percentile(arr, 99)), 4)
    return result


def _package_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def main() -> int:
    env_info = {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "processor": platform.processor() or "unspecified",
        "cpu_count": os.cpu_count() or 1,
        "python_version": platform.python_version(),
        "dependencies": {
            "fastapi": _package_version("fastapi"),
            "pydantic": _package_version("pydantic"),
            "numpy": _package_version("numpy"),
            "hypothesis": _package_version("hypothesis"),
        },
        "random_seed": RANDOM_SEED,
        "warmup_calls": WARMUP_COUNT,
        "measured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    workload_results: list[dict[str, float | int]] = []
    for size in WORKLOAD_SIZES:
        inputs = _generate_deterministic_inputs(size, seed=RANDOM_SEED)
        metrics = _benchmark_workload(inputs)
        workload_results.append(metrics)
        print(
            f"Workload n={size}: elapsed={metrics['total_elapsed_sec']}s, "
            f"throughput={metrics['throughput_calc_per_sec']} calc/s, "
            f"avg={metrics['avg_latency_ms']}ms, p50={metrics['p50_latency_ms']}ms, "
            f"p95={metrics['p95_latency_ms']}ms, p99={metrics.get('p99_latency_ms', 'n/a')}ms"
        )

    docs_dir = PROJECT_ROOT / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)

    summary_payload = {
        "environment": env_info,
        "workloads": workload_results,
    }
    (docs_dir / "benchmark_summary.json").write_text(
        json.dumps(summary_payload, indent=2) + "\n",
        encoding="utf-8",
    )

    lines = [
        "# BondIQ Empirical Benchmark Results",
        "",
        "Generated directly by `python scripts/run_benchmarks.py` with fixed seed `42`.",
        "",
        "## Execution Environment",
        "",
        f"- **Measured Timestamp (UTC):** `{env_info['measured_at_utc']}`",
        f"- **Operating System / Arch:** `{env_info['os']}`",
        f"- **Processor:** `{env_info['processor']}` (`{env_info['cpu_count']}` logical CPUs)",
        f"- **Python Version:** `{env_info['python_version']}`",
        f"- **Dependency Versions:** `fastapi=={env_info['dependencies']['fastapi']}`, `pydantic=={env_info['dependencies']['pydantic']}`, `numpy=={env_info['dependencies']['numpy']}`",
        "",
        "## Measurement Policy",
        "",
        f"- **Warm-up Policy:** {WARMUP_COUNT} unmeasured `price_bond` calls before each timed workload.",
        "- **Timer:** `time.perf_counter_ns()` per call and across the full workload batch.",
        "- **Workload Mix:** Deterministic seeded mix (`seed=42`) across 2Y-10Y maturities, Annual/Semi-Annual/Quarterly frequencies, and all 5 day-count conventions using pure `Decimal(prec=28)` DCF arithmetic.",
        "",
        "## Measured Results",
        "",
        "| Workload (N) | Total Elapsed (s) | Throughput (calc/s) | Avg Latency (ms) | p50 (ms) | p95 (ms) | p99 (ms) |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for w in workload_results:
        lines.append(
            f"| {w['sample_size']:,} | {w['total_elapsed_sec']:.4f} | "
            f"{w['throughput_calc_per_sec']:,.2f} | {w['avg_latency_ms']:.4f} | "
            f"{w['p50_latency_ms']:.4f} | {w['p95_latency_ms']:.4f} | "
            f"{w.get('p99_latency_ms', 'N/A')} |"
        )

    lines.extend(
        [
            "",
            "## Scope & Limitations",
            "",
            "- Measurements reflect single-process in-memory Python `Decimal` pricing calls (`price_bond`) without HTTP serialization or SQLite disk I/O overhead.",
            "- Local single-machine benchmarks depend on host CPU frequency scaling and background OS load; they do not represent multi-node institutional SLA certification.",
            "",
        ]
    )

    (docs_dir / "benchmark_results.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {docs_dir / 'benchmark_results.md'} and {docs_dir / 'benchmark_summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
