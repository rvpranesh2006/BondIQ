# BondIQ System Architecture

## Design Principles

BondIQ separates pure quantitative finance logic from HTTP transport, database persistence, and the React user interface:

1. **Zero HTTP/UI leakage in the mathematical core (`backend/app/domain/`, `backend/app/engine/`, `backend/app/demand/`):**
   All bond validation, schedule generation, day-count arithmetic, DCF pricing, YTM solving, analytical duration/convexity, stress testing, and demand elasticity functions operate purely on immutable Python dataclasses and `decimal.Decimal` values.
2. **Backend-authoritative calculations:**
   The React frontend never executes bond pricing or YTM formulas locally. Every analytical calculation, sensitivity scenario, and demand simulation calls the versioned `/api/v1` FastAPI backend.
3. **Decimal arithmetic discipline:**
   Monetary amounts, rates, year fractions, discount factors, and intermediate present values remain in `Decimal(prec=28, rounding=ROUND_HALF_UP)` until final currency output quantization (`0.01`, or `1` for `JPY`).

## Layered Component Flow

```
React + TypeScript SPA (frontend/src/)
   │  fetch('/api/v1/...')
   ▼
FastAPI Router & Pydantic Validation (backend/app/api/, backend/app/schemas/)
   │
   ├──► Application Services (backend/app/services/)
   │       ├──► Financial Engine (backend/app/engine/)
   │       │      ├── day_count.py        [ACT/ACT_ISDA, ACT/360, ACT/365_FIXED, 30/360_US, 30E/360]
   │       │      ├── calendars.py        [Pluggable INDIA, US, WEEKENDS_ONLY holiday rules]
   │       │      ├── cashflow.py         [Backward/forward schedule, EOM, stubs, ex-coupon, zero-coupon]
   │       │      ├── accrued_interest.py [Day-count accrued & ex-coupon settlement breakdown]
   │       │      ├── pricing.py          [DCF pricing & deterministic explanation]
   │       │      ├── batch_pricing.py    [Canonical Decimal & vectorized NumPy batch engine]
   │       │      ├── yield_curve.py      [Monotone curve validation, LINEAR_ZERO / LOG_LINEAR_DF]
   │       │      ├── yield_solver.py     [Safeguarded Newton-Bisection YTM]
   │       │      ├── duration.py         [Macaulay, Modified, DV01, Yield Elasticity eps_y]
   │       │      ├── convexity.py        [Exact 2nd derivative & Taylor estimator]
   │       │      └── sensitivity.py      [Full-repricing shock table & curve]
   │       └──► Demand Model (backend/app/demand/elasticity.py)
   │
   ├──► Market Data Ingestion (backend/app/market/)
   │       └── csv_import.py + data_validation.py + source_metadata.py
   │
   └──► Persistence (backend/app/storage/)
           └── database.py + repositories.py -> SQLite (bondiq.db)
```

## Module Layout Mapping

| Architectural Concern | Workspace Location |
|---|---|
| Domain enums, models, validation | `backend/app/domain/` |
| Financial pricing & analytics engine | `backend/app/engine/` |
| Price elasticity demand model | `backend/app/demand/` |
| Market-data CSV validation & ingestion | `backend/app/market/` |
| SQLite schema, seeding, repositories | `backend/app/storage/` |
| Application orchestration services | `backend/app/services/` |
| FastAPI routes & Pydantic schemas | `backend/app/api/`, `backend/app/schemas/` |
| Frontend React + Tailwind + Recharts UI | `frontend/src/` |
| Unit, invariant, integration, perf tests | `tests/` |
| Operational & verification scripts | `scripts/` |
