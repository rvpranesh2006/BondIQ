# BondIQ — High-Precision Bond Pricing & Analytics Engine

- **Project Name:** BondIQ
- **Project Title:** High-Precision Bond Pricing & Analytics Engine
- **Problem Statement:** Problem Statement 1 — High-Precision Bond Pricing Engine
- **Candidate Name:** R V PRANESH
- **Institution & Roll Identifier:** MADRAS INSTITUTE OF TECHNOLOGY | 2023503309
- **GitHub Repository Link:** [INSERT ACTUAL GITHUB REPOSITORY URL]
- **Target Commit SHA:** [INSERT FINAL TARGET COMMIT SHA]

## 1. Problem Definition

Fixed-income valuation demands high-precision deterministic Decimal arithmetic, reliable schedules across calendars and stubs, unambiguous day counts, clean/dirty accounting consistency, reproducible market data, and fast batch throughput. IEEE-754 binary floats accumulate rounding drift in accrued interest and present values, while opaque calculators hinder auditability. BondIQ delivers 28-digit Decimal DCF pricing with yield stress testing, duration/convexity analytics, modelled demand elasticity, and automated verification.

## 2. Solution Approach with Use Case

Analysts select or create a bond, input yield or `price_off_curve` (+bps spread), and compute cash flows, accrued interest, unrounded-intermediate DCF prices, duration, convexity, DV01, yield elasticity, ±bps stress, and modelled demand (`Q=Q0*(P/P0)^epsilon`, `is_modelled=true`). On `BIQ-WORKED-2031` (10,000 INR, 8.00% annual, `ACT/ACT_ISDA`, `2026-01-15` settlement, 10.00% yield), 5 flows give `Clean=Dirty=9,241.84 INR` (`Accrued=0.00`). 28-digit `Decimal` prioritizes accounting consistency alongside an optional NumPy batch path.

## 3. User Interface Design

React, TypeScript, Tailwind, and Recharts power six views calling `/api/v1`:

1. **Bond Pricing Workbench:** CRUD bonds, direct/curve pricing, Newton-Bisection YTM solver, cash-flow PV table, explanation, CSV export.
2. **Overview:** Instrument summary, calculation log, currency-filtered `curve_pillar` chart.
3. **Yield Stress Testing:** Full-repricing curve/table vs. duration and convexity errors.
4. **Market Data:** CSV upload, strict/bond-ref toggles, provenance badges (`synthetic_demo`/`external_imported`), import log, error CSV.
5. **Demand Analysis:** Engine-repriced or manual prices driving explicitly modelled demand sensitivity (`is_modelled`, never observed demand).
6. **Test & System Info:** Health, conventions, live invariant runner, recorded test/benchmark reports.

## 4. System Architecture & Technical Approach

FastAPI isolates `Decimal(prec=28, rounding=ROUND_HALF_UP)` valuation (`backend/app/engine/`, `backend/app/demand/`, exposed via `src/`) from SQLite repositories (`backend/app/storage/`), Pydantic validation, and CSV ingestion (`backend/app/market/`). Supports 4 frequencies (`ANNUAL`–`MONTHLY`), 5 day counts (`ACT/ACT_ISDA`, `ACT/360`, `ACT/365_FIXED`, `30/360_US`, `30E/360`), `INDIA`/`US`/`WEEKENDS_ONLY` calendars, EOM/5 stub rules, `ex_coupon_days` (`0..30`), and `LINEAR_ZERO`/`LOG_LINEAR_DF` curves (`FLAT`/`ERROR` extrapolation).

```mermaid
flowchart TD
    U[Analyst] --> FE
    subgraph FE[Frontend SPA - React + TypeScript]
        W[Bond Pricing Workbench]
        O[Overview]
        S[Yield Stress Testing]
        M[Market Data]
        D[Demand Analysis]
        T[Test and System Info]
    end
    FE -->|"/api/v1 JSON"| API
    subgraph API[FastAPI Backend]
        R["Routes, Pydantic Validation & Services"]
    end
    R <-->|"SQLite CRUD"| DB[(SQLite WAL Database)]
    R -->|"Validate CSV"| CSV[Market Data Ingestion & Provenance]
    CSV --> DB
    R <-->|"Domain Objects"| ENG
    subgraph ENG[Financial Core]
        SCH[Cash-Flow Scheduler & Calendars]
        DCF[Day-Count, Accrued, DCF & YTM]
        RSK[Duration, Convexity, DV01, Stress & Demand]
        BAT[Curve Interpolator & Batch Decimal/NumPy]
    end
```

## 5. Invariants, Concurrency & Edge Conditions

Pytest + Hypothesis suites (`84 passed, 1 skipped` on Windows—Application Control blocks `_QuantLib.pyd`; `153 passed, 0 skipped` on Ubuntu WSL with `QuantLib==1.44`; `13/13` invariants) verify `Dirty=Clean+Accrued`, yield monotonicity, par on coupon dates (`coupon==yield`), YTM roundtrips `<1e-8`, PV sum equality, `1,000x` determinism, batch/single Decimal equality, NumPy parity (`<=0.01`), Feb 29/EOM day counts, rejecting negative yields/bad dates/`>100y` maturities, and `strict_mode` CSV rejection. SQLite uses `PRAGMA journal_mode=WAL` (`timeout=30s`); multi-writer load is untested.

## 6. Empirical Benchmarks & Performance Metrics

Measured via `python scripts/benchmark.py --n 1000 --seed 42` (`1,000` bonds, `25` warm-ups, `15` batch repeats; Windows 11 AMD64, 12 CPUs, Python `3.12.10`, NumPy `2.5.5`, FastAPI `0.165.1`, [benchmarks/latest.json](benchmarks/latest.json)):

- **Single `Decimal` (`price_bond`):** `3,765.33 bonds/sec`, `0.2656 s` total, `avg=0.2649`, `p50=0.2082`, `p95=0.6152`, `p99=0.9119 ms/bond`.
- **Batch `Decimal` (+Risk):** `916.28 bonds/sec`, `1.0914 s` total (`1.0914 ms/bond`).
- **Batch NumPy E2E:** `5,554.31 bonds/sec`, `avg=180.0404`, `p50=177.5279`, `p95=194.1799`, `p99=197.5056 ms/batch` (`0.18004 ms/bond` amortized).
- **NumPy Kernel Only (pre-built arrays; excludes schedule/HTTP):** `1,248,657.69 bonds/sec`, `avg=0.8009`, `p50=0.7528 ms/batch` (`0.000801 ms/bond`).
- **Parity (`Decimal` vs. NumPy):** `max_clean_price_diff=0.00`, `max_dirty_price_diff=0.00` (configured tolerance `<=0.01`).

## 7. Trade-Off Analysis & Scalability Limits

Single pricing preserves 28-digit `Decimal` accuracy; `/api/v1/price/batch` adds `float64` speed (`<=0.01` tolerance). WAL SQLite avoids setup overhead. Excludes callable/floating/amortizing bonds and negative yields (`[0%, 100%]`). At `10x` load, Python schedule assembly, single-process uvicorn, and SQLite writer locks bottleneck, requiring PostgreSQL, horizontal workers, and vectorized schedules.

## 8. AI Assistance Audit Log (Mandatory)

- **Tools Used:** Google Antigravity (Gemini coding agent) for auditing, fixes, and tests (`[Confirm any earlier tools used]`).
- **Verified Defect & Fix:** Prior `30/360_US` code in `day_count.py` omitted SIA/NASD February end-of-month rules (computing ISDA §4.16(f) while wrongly asserting `2026-02-28`->`2026-03-31 == 33/360` in `test_conventions_extended.py`), and an intermediate patch renamed only the label. QuantLib (`Thirty360.USA`) exposed `33/360` vs. `30/360` and `359/360` vs. `1.0` (`2024-02-29`->`2025-02-28`); Git history has no commits yet. Fixed `_days_30_360_us`, aligned labels, and added QuantLib/Feb-EOM tests.
