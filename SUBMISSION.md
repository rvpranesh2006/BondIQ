# BondIQ — High-Precision Bond Pricing & Analytics Engine

- **Project Name:** BondIQ
- **Project Title:** High-Precision Bond Pricing & Analytics Engine
- **Problem Statement:** Problem Statement 1 — High-Precision Bond Pricing Engine
- **Candidate Name:** R V PRANESH
- **Institution & Roll Identifier:** MADRAS INSTITUTE OF TECHNOLOGY | 2023503309
- **GitHub Repository Link:** https://github.com/rvpranesh2006/BondIQ
- **Target Commit SHA:** Refer to the final commit SHA submitted separately.

## 1. Problem Definition

Binary floating-point arithmetic can introduce representation and rounding errors in financial calculations. BondIQ uses base-10 Decimal arithmetic in its primary pricing path to improve monetary calculation consistency and auditability. It delivers deterministic fixed-income valuation with high-precision arithmetic across configurable coupon schedules and day-count conventions, clean/dirty price consistency, reproducible market data with provenance, batch pricing, and risk analytics.

## 2. Solution Approach with Use Case

Analysts select or create a bond, price from a direct yield or `price_off_curve` (+bps spread), and inspect cash flows, accrued interest, DCF prices, duration, convexity, DV01, yield stress, and illustrative modelled demand (`Q=Q0*(P/P0)^epsilon`, `is_modelled=true`, never observed investor demand). On `BIQ-WORKED-2031` (`INR 10,000`, `8.00%` `ANNUAL`, `ACT/ACT_ISDA`, settling `2026-01-15` at `10.00%` yield), `5` cash flows produce `Clean = 9,241.84 INR`, `Dirty = 9,241.84 INR`, and `Accrued = 0.00 INR`.

## 3. User Interface Design

React, TypeScript, Tailwind CSS, and Recharts power six views consuming `/api/v1`:

1. **Bond Pricing Workbench:** CRUD bonds, direct/curve pricing, YTM solver, PV table, CSV export.
2. **Overview:** Instrument summary, calculation log, currency-filtered `curve_pillar` chart.
3. **Yield Stress Testing:** Full-repricing curve vs. duration/convexity approximation errors.
4. **Market Data:** CSV upload, strict/known-bond toggles, `synthetic_demo`/`external_imported` provenance, error CSV.
5. **Demand Analysis:** Engine-repriced/manual prices, modelled sensitivity (`is_modelled=true`).
6. **Test and System Info:** Conventions, invariant runner, test/benchmark reports.

## 4. System Architecture & Technical Approach

FastAPI isolates `Decimal(prec=28, rounding=ROUND_HALF_UP)` valuation (`backend/app/engine/`, `backend/app/demand/`, exposed via `src/`) from Pydantic contracts, CSV ingestion (`backend/app/market/`), and SQLite WAL repositories (`backend/app/storage/`). Supports `PaymentFrequency` (`ANNUAL`, `SEMI_ANNUAL`, `QUARTERLY`, `MONTHLY`), `DayCountConvention` (`ACT/ACT_ISDA`, `ACT/360`, `ACT/365_FIXED`, `30/360_US`, `30E/360`), `CouponType` (`FIXED`, `ZERO_COUPON`), `CompoundingConvention` (`PERIODIC`, `DATE_EXACT`), `HolidayCalendar` (`NONE`, `WEEKENDS_ONLY`, `INDIA`, `US`), `BusinessDayConvention`, `StubType` (`AUTO_SHORT_FIRST`, `SHORT_FIRST`, `LONG_FIRST`, `SHORT_LAST`, `LONG_LAST`), `end_of_month`, `ex_coupon_days` (`0..30`), and `LINEAR_ZERO`/`LOG_LINEAR_DF` curves (`FLAT`/`ERROR` extrapolation).

```mermaid
flowchart TD
    U[Analyst] --> FE

    subgraph FE[Frontend SPA - React and TypeScript]
        W[Bond Pricing Workbench]
        O[Overview]
        S[Yield Stress Testing]
        M[Market Data]
        D[Demand Analysis]
        T[Test and System Info]
    end

    FE -->|API JSON| API

    subgraph API[FastAPI Backend]
        R[Routes, Pydantic Validation and Services]
    end

    R <-->|SQLite CRUD| DB[(SQLite WAL Database)]
    R -->|CSV Validation| CSV[Market Data Ingestion and Provenance]
    CSV --> DB
    R <-->|Domain Objects| ENG

    subgraph ENG[Financial Core]
        SCH[Cash Flow Scheduler and Calendars]
        DCF[Day Count, Accrued Interest, DCF and YTM]
        RSK[Duration, Convexity, DV01 and Stress]
        BAT[Curve Interpolation and Batch Pricing]
        DEM[Demand Elasticity]
    end
```

## 5. Invariants, Concurrency & Edge Conditions

Pytest + Hypothesis verify `13/13` invariants: `Dirty=Clean+Accrued`, price-yield monotonicity, coupon-date par pricing, YTM round-trips (`<1e-8` clean-price error), PV reconciliation, `1,000x` determinism, batch/single `Decimal` equality, NumPy parity (`<=0.01`), Feb 29/EOM day counts, negative-yield/`>100y`/bad-date rejection, and `strict_mode` CSV validation. Windows `.venv` runs `84 passed, 1 skipped` (`test_quantlib_crosscheck.py` skips at module import where Application Control blocks `_QuantLib.pyd`); Ubuntu WSL (`QuantLib==1.44`) runs all `69` cross-checks, totaling `153 passed, 0 skipped`. SQLite sets `PRAGMA journal_mode=WAL` (`timeout=30s`); multi-writer load is untested.

## 6. Empirical Benchmarks & Performance Metrics

`python scripts/benchmark.py --n 1000 --seed 42` (`25` warm-ups, `15` repeats; Windows 11, 12 CPUs, Python `3.12.10`, NumPy `2.5.5`, FastAPI `0.165.1`, [benchmarks/latest.json](benchmarks/latest.json)):

1. **Single `Decimal` (`price_bond`):** `2,568.09 bonds/sec`, `0.3894 s` (`avg=0.3883`, `p50=0.2896`, `p95=0.9756`, `p99=1.6571 ms/bond`).
2. **Batch `Decimal` + Risk:** `887.26 bonds/sec`, `1.1271 s` (`1.1271 ms/bond`).
3. **NumPy End-to-End Batch:** `5,165.35 bonds/sec` (`avg=193.5976`, `p50=181.86`, `p95=252.2719`, `p99=293.1921 ms/batch`; `0.193598 ms/bond`).
4. **NumPy Kernel Only (excludes schedule/HTTP):** `1,223,760.53 bonds/sec` (`avg=0.8172`, `p50=0.7112 ms/batch`; `0.000817 ms/bond`).
- **Parity:** `max_clean_price_diff=0.00`, `max_dirty_price_diff=0.00` (tolerance `<=0.01`).

## 7. Trade-Off Analysis & Scalability Limits

Single pricing prioritizes 28-digit `Decimal` consistency; `/api/v1/price/batch` adds optional `float64` speed (`<=0.01` tolerance). WAL SQLite minimizes setup overhead. Supports `FIXED` and `ZERO_COUPON` bullets (excluding floating, callable, puttable, amortizing bonds) with yields in `[0%, 100%]` and maturities `<=100y`. At `10x` scale, pure-Python schedules, single-process uvicorn, and SQLite writer locks bottleneck, requiring PostgreSQL, multi-worker processes, and vectorized scheduling.

## 8. AI Assistance Audit Log (Mandatory)

- **AI Tools Used:** Google Antigravity (Gemini coding agent) for auditing, fixes, regression tests, and documentation verification.
- **Verified Defect & Correction:** During development, an AI-assisted implementation of the `30/360_US` day-count convention did not correctly handle February end-of-month cases. Cross-checking against QuantLib's `Thirty360.USA` exposed discrepancies. The implementation in `day_count.py` was corrected, convention handling was aligned, and regression tests covering February end-of-month and leap-year cases were added.
