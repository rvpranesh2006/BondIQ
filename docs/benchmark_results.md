# BondIQ Empirical Benchmark Results

Generated directly by `python scripts/run_benchmarks.py` with fixed seed `42`.

## Execution Environment

- **Measured Timestamp (UTC):** `2026-12-05T04:35:50Z`
- **Operating System / Arch:** `Windows 11 (AMD64)`
- **Processor:** `Intel64 Family 6 Model 186 Stepping 3, GenuineIntel` (`12` logical CPUs)
- **Python Version:** `3.12.10`
- **Dependency Versions:** `fastapi==0.165.1`, `pydantic==2.14.4`, `numpy==2.5.5`

## Measurement Policy

- **Warm-up Policy:** 25 unmeasured `price_bond` calls before each timed workload.
- **Timer:** `time.perf_counter_ns()` per call and across the full workload batch.
- **Workload Mix:** Deterministic seeded mix (`seed=42`) across 2Y-10Y maturities, Annual/Semi-Annual/Quarterly frequencies, and all 5 day-count conventions using pure `Decimal(prec=28)` DCF arithmetic.

## Measured Results

| Workload (N) | Total Elapsed (s) | Throughput (calc/s) | Avg Latency (ms) | p50 (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 0.0459 | 2,180.36 | 0.4569 | 0.3756 | 1.1185 | 1.8556 |
| 1,000 | 0.4807 | 2,080.35 | 0.4788 | 0.3171 | 1.4223 | 2.3934 |
| 10,000 | 3.0902 | 3,236.00 | 0.3081 | 0.2407 | 0.7274 | 1.0804 |

## Scope & Limitations

- Measurements reflect single-process in-memory Python `Decimal` pricing calls (`price_bond`) without HTTP serialization or SQLite disk I/O overhead.
- Local single-machine benchmarks depend on host CPU frequency scaling and background OS load; they do not represent multi-node institutional SLA certification.
