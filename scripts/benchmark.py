"""Deterministic single and batch bond pricing benchmark suite saving to benchmarks/latest.json."""

from __future__ import annotations

import argparse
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
from backend.app.engine.batch_pricing import (
    evaluate_numpy_matrix_kernel,
    prepare_vectorized_matrix,
    price_bonds_decimal,
    price_bonds_vectorized_numpy,
)
from backend.app.engine.pricing import price_bond

DEFAULT_SEED = 42
DEFAULT_N = 1000
BATCH_REPEATS = 15


def generate_random_bonds(n: int, seed: int = DEFAULT_SEED) -> list[tuple[Bond, Decimal]]:
    """Generate N deterministic synthetic fixed-rate bonds for reproducible benchmarking."""
    rng = random.Random(seed)
    freqs = (
        PaymentFrequency.ANNUAL,
        PaymentFrequency.SEMI_ANNUAL,
        PaymentFrequency.QUARTERLY,
    )
    dccs = (
        DayCountConvention.ACT_ACT_ISDA,
        DayCountConvention.ACT_360,
        DayCountConvention.ACT_365_FIXED,
        DayCountConvention.THIRTY_360_US,
        DayCountConvention.THIRTY_E_360,
    )
    currencies = (Currency.INR, Currency.USD, Currency.EUR)
    base_issue = date(2025, 1, 15)

    items: list[tuple[Bond, Decimal]] = []
    for idx in range(n):
        years = rng.choice((2, 3, 5, 7, 10))
        settle_offset = rng.randint(0, 180)
        coupon = Decimal(str(round(rng.uniform(0.03, 0.11), 4)))
        mkt_yield = Decimal(str(round(rng.uniform(0.03, 0.12), 4)))
        bond = Bond(
            bond_id=f"BENCH-{idx}",
            name=f"Benchmark Bond {idx}",
            issuer="BondIQ Benchmark",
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


def _pkg_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def run_benchmark(*, n: int = DEFAULT_N, seed: int = DEFAULT_SEED) -> dict[str, object]:
    """Run single Decimal, batch Decimal, and batch NumPy benchmarks and verify parity."""
    inputs = generate_random_bonds(n, seed=seed)

    warmup_count = min(25, n)
    # Warm-up
    for bond, yld in inputs[:warmup_count]:
        price_bond(bond, yld)
    price_bonds_vectorized_numpy(inputs[:warmup_count])

    # 1. Single Decimal pricing latency & throughput
    single_lat_ms: list[float] = []
    t_single_start = time.perf_counter_ns()
    decimal_dirty_raw: list[Decimal] = []
    for bond, yld in inputs:
        t0 = time.perf_counter_ns()
        res = price_bond(bond, yld)
        t1 = time.perf_counter_ns()
        single_lat_ms.append((t1 - t0) / 1_000_000.0)
        decimal_dirty_raw.append(res.dirty_price_raw)
    t_single_end = time.perf_counter_ns()
    single_elapsed_sec = (t_single_end - t_single_start) / 1_000_000_000.0
    s_arr = np.array(single_lat_ms, dtype=np.float64)

    # 2. Batch Decimal pricing
    t_bdec_0 = time.perf_counter_ns()
    dec_batch_res = price_bonds_decimal(inputs)
    t_bdec_1 = time.perf_counter_ns()
    bdec_elapsed_sec = (t_bdec_1 - t_bdec_0) / 1_000_000_000.0

    # 3. Batch NumPy vectorized end-to-end (including matrix prep) across repeats for p50/p95/p99
    batch_e2e_ms: list[float] = []
    np_batch_res = []
    for _ in range(BATCH_REPEATS):
        tb0 = time.perf_counter_ns()
        np_batch_res = price_bonds_vectorized_numpy(inputs)
        tb1 = time.perf_counter_ns()
        batch_e2e_ms.append((tb1 - tb0) / 1_000_000.0)
    b_arr = np.array(batch_e2e_ms, dtype=np.float64)
    avg_batch_sec = float(np.mean(b_arr)) / 1000.0

    # 4. Pure NumPy matrix kernel (for pre-prepared cash-flow matrix)
    matrix = prepare_vectorized_matrix(inputs)
    kernel_ms: list[float] = []
    for _ in range(BATCH_REPEATS):
        tk0 = time.perf_counter_ns()
        _ = evaluate_numpy_matrix_kernel(matrix)
        tk1 = time.perf_counter_ns()
        kernel_ms.append((tk1 - tk0) / 1_000_000.0)
    k_arr = np.array(kernel_ms, dtype=np.float64)
    avg_kernel_sec = float(np.mean(k_arr)) / 1000.0

    # Parity verification across all N bonds
    max_clean_diff = max(
        abs(d.clean_price - v.clean_price)
        for d, v in zip(dec_batch_res, np_batch_res, strict=True)
    )
    max_dirty_diff = max(
        abs(d.dirty_price - v.dirty_price)
        for d, v in zip(dec_batch_res, np_batch_res, strict=True)
    )

    payload: dict[str, object] = {
        "schema_version": "2.1",
        "seed": seed,
        "bond_count": n,
        "warmup_calls": warmup_count,
        "batch_repeats": BATCH_REPEATS,
        "environment": {
            "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
            "processor": platform.processor() or "unspecified",
            "cpu_count": os.cpu_count() or 1,
            "python_version": platform.python_version(),
            "numpy_version": _pkg_version("numpy"),
            "fastapi_version": _pkg_version("fastapi"),
            "measured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
        "single_decimal": {
            "scope": "Authoritative per-bond Decimal DCF pricing (price_bond)",
            "bonds_per_sec": round(n / single_elapsed_sec, 2),
            "total_elapsed_sec": round(single_elapsed_sec, 4),
            "avg_latency_ms": round(float(np.mean(s_arr)), 4),
            "p50_latency_ms": round(float(np.percentile(s_arr, 50)), 4),
            "p95_latency_ms": round(float(np.percentile(s_arr, 95)), 4),
            "p99_latency_ms": round(float(np.percentile(s_arr, 99)), 4),
        },
        "batch_decimal": {
            "scope": "Authoritative batch Decimal pricing + duration/convexity/yield-elasticity",
            "bonds_per_sec": round(n / bdec_elapsed_sec, 2),
            "total_elapsed_sec": round(bdec_elapsed_sec, 4),
            "per_bond_avg_ms": round((bdec_elapsed_sec * 1000.0) / n, 4),
        },
        "batch_numpy_vectorized": {
            "scope": "End-to-end batch validate + schedule + float64 DCF + quantize (no HTTP)",
            "bonds_per_sec": round(n / avg_batch_sec, 2),
            "total_batch_avg_ms": round(float(np.mean(b_arr)), 4),
            "batch_p50_latency_ms": round(float(np.percentile(b_arr, 50)), 4),
            "batch_p95_latency_ms": round(float(np.percentile(b_arr, 95)), 4),
            "batch_p99_latency_ms": round(float(np.percentile(b_arr, 99)), 4),
            "per_bond_amortized_ms": round(float(np.mean(b_arr)) / n, 6),
        },
        "numpy_matrix_kernel": {
            "scope": "Pre-built float64 array kernel only (excludes validation, schedule build, HTTP)",
            "bonds_per_sec": round(n / avg_kernel_sec, 2),
            "total_batch_avg_ms": round(float(np.mean(k_arr)), 4),
            "batch_p50_latency_ms": round(float(np.percentile(k_arr, 50)), 4),
            "batch_p95_latency_ms": round(float(np.percentile(k_arr, 95)), 4),
            "batch_p99_latency_ms": round(float(np.percentile(k_arr, 99)), 4),
            "per_bond_amortized_ms": round(float(np.mean(k_arr)) / n, 6),
        },
        "parity_check": {
            "max_clean_price_diff": str(max_clean_diff),
            "max_dirty_price_diff": str(max_dirty_diff),
            "parity_passed": max_clean_diff <= Decimal("0.01") and max_dirty_diff <= Decimal("0.01"),
        },
    }
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark BondIQ single and batch pricing.")
    parser.add_argument("--n", type=int, default=DEFAULT_N, help="Number of random bonds to generate.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Fixed RNG seed.")
    args = parser.parse_args()

    result = run_benchmark(n=args.n, seed=args.seed)
    out_dir = PROJECT_ROOT / "benchmarks"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "latest.json"
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    s = result["single_decimal"]
    bn = result["batch_numpy_vectorized"]
    mk = result["numpy_matrix_kernel"]
    print(f"Benchmark saved to {out_path} (N={args.n}, seed={args.seed})")
    print(f"  Single Decimal: {s['bonds_per_sec']} bonds/sec | p50={s['p50_latency_ms']}ms p95={s['p95_latency_ms']}ms p99={s['p99_latency_ms']}ms")
    print(f"  Batch NumPy E2E: {bn['bonds_per_sec']} bonds/sec | batch p50={bn['batch_p50_latency_ms']}ms p95={bn['batch_p95_latency_ms']}ms p99={bn['batch_p99_latency_ms']}ms")
    print(f"  NumPy Kernel:    {mk['bonds_per_sec']} bonds/sec | batch p50={mk['batch_p50_latency_ms']}ms p95={mk['batch_p95_latency_ms']}ms p99={mk['batch_p99_latency_ms']}ms")
    print(f"  Parity Check:    {result['parity_check']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
