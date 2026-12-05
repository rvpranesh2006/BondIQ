# BondIQ Benchmark Methodology

## Purpose

- **`scripts/benchmark.py`:** Primary single-bond and vectorized batch benchmark suite (`N = 1,000`, `seed = 42`, `warmup_calls = 25`, `BATCH_REPEATS = 15`) writing `benchmarks/latest.json` (read by `GET /api/v1/system/info`). Measures per-bond Single Decimal latency, Batch Decimal throughput, Batch NumPy Vectorized E2E (per-batch latency + amortized per-bond ms), pure NumPy Matrix Kernel (array math only), and Decimal vs. NumPy price parity.
- **`scripts/run_benchmarks.py`:** Legacy single-process Decimal sweep (`N = 100, 1,000, 10,000`) writing `docs/benchmark_summary.json` and `docs/benchmark_results.md`.

## Input Generation

- **Seed:** Fixed `RANDOM_SEED = 42` (`random.Random(42 + N)`).
- **Instrument Diversity:** Maturities sampled across 2, 3, 5, 7, and 10 years; coupon rates `[3%, 11%]`; market yields `[3%, 12%]`; frequencies across `ANNUAL`, `SEMI_ANNUAL`, and `QUARTERLY`; and all 5 day-count conventions (`ACT/ACT_ISDA`, `ACT/360`, `ACT/365_FIXED`, `30/360_US`, `30E/360`).

## Timing Protocol

1. **Warm-up:** Before measuring each workload batch, the script runs `25` unmeasured `price_bond` calls to warm Python module caches and bytecode paths.
2. **Latency & Throughput:** Each pricing call is timed via `time.perf_counter_ns()`. Total batch elapsed time spans the loop boundaries.
3. **Summary Statistics:** Arithmetic mean, p50, p95, and p99 latencies (in milliseconds) are computed via `numpy.percentile` over the observed per-call latency array.
4. **Output Artifacts:** Actual measured metrics and host metadata are written directly to `docs/benchmark_results.md` and `docs/benchmark_summary.json` (which `/api/v1/system/info` reads if present).

## Limitations

- Single-process, in-memory Python timings exclude FastAPI HTTP serialization, uvicorn concurrency, and SQLite disk I/O.
- Results depend on host CPU thermals, OS scheduling, and background load, and should not be interpreted as multi-node production SLA guarantees.
