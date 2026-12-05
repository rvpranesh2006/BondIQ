# BondIQ — High-Precision Bond Pricing, Explainable Analytics & Market Stress Testing Platform

**Problem Statement 1 — High-Precision Bond Pricing Engine**

BondIQ is an institutional-style fixed-income quantitative workbench that combines a pure `Decimal` discounted cash-flow (DCF) pricing engine, deterministic cash-flow scheduling, day-count conventions, bracketed YTM solving, analytical duration/convexity, market yield CSV ingestion with provenance tracking, and a configurable price-elasticity-of-demand simulator.

---

## Key Features

- **High-Precision DCF Pricing:** Deterministic 28-digit `Decimal(prec=28, rounding=ROUND_HALF_UP)` valuation with unrounded intermediate cash flows and explicit currency minor-unit quantization, plus optional vectorized NumPy batch engine (`POST /api/v1/price/batch`) verified within `<= 0.01` currency tolerance of canonical `Decimal`.
- **Cash-Flow Schedule Engine:** Backward and forward schedule generation supporting `ANNUAL`, `SEMI_ANNUAL`, `QUARTERLY`, and `MONTHLY` frequencies, leap years (`Feb 29`), configurable End-of-Month (`end_of_month`) rule, short/long first/last stub periods (`stub_type`), ex-coupon windows (`ex_coupon_days`), and zero-coupon bonds.
- **Day-Count & Business-Day Conventions:** All five institutional conventions (`ACT/ACT_ISDA`, `ACT/360`, `ACT/365_FIXED`, `30/360 US`, `30E/360 (Eurobond Basis)`), pluggable `INDIA` and `US` holiday calendars, and `FOLLOWING`, `MODIFIED_FOLLOWING`, and `PRECEDING` adjustments.
- **Accrued Interest & Clean/Dirty Identity:** Deterministic accrued interest strictly computed under the chosen day-count convention with `Dirty Price = Clean Price + Accrued Interest` enforced (including negative accrued and buyer coupon exclusion during ex-coupon periods).
- **Yield Curve Separation & Curve Pricing:** Separates `curve_pillar` observations from `instrument_yield` observations by currency, validates monotone bounded pillars, interpolates via `LINEAR_ZERO` or `LOG_LINEAR_DF` with flat/error extrapolation, and supports pricing directly off the curve with a spread in bps (`price_off_curve`).
- **Explainable Pricing:** Expandable *"How this price was calculated"* breakdown with rule-based summary text, reconciliation steps, analytic vs. numerically repriced yield elasticity ($\varepsilon_y = -D_{\text{mod}} \times y$), cash-flow PV table, and CSV export.
- **Yield Stress Testing & Duration/Convexity:** Multi-scenario full DCF repricing compared side-by-side against Macaulay duration, modified duration, convexity Taylor estimates, and per-shock approximation errors on an interactive Price-vs-Yield chart.
- **Market Data CSV Ingestion & Provenance:** Strict file/row validation, duplicate rejection, downloadable CSV error reports, FBIL-compatible column mapping, and explicit `synthetic_demo` vs `external_imported` vs `manual_demo` provenance labels.
- **Demand Elasticity Model:** Derives Reference Price `P0` and Scenario Price `P` from full DCF repricing under user yield shocks, compares multi-`ε` constant-elasticity rows `Q = Q0 * (P / P0)^epsilon`, and preserves explicit modelled-assumption disclosures.

---

## Architecture Overview & Flow

BondIQ cleanly isolates financial math from HTTP API routing, SQLite persistence, and the React UI:

```
React + TypeScript SPA (frontend/src/)
        │  HTTP JSON (/api/v1/*)
        ▼
FastAPI API + Pydantic Validation (backend/app/api/, backend/app/schemas/)
        │
        ├──► Application Services (backend/app/services/)
        │       ├──► Pure Financial Engine (backend/app/engine/)
        │       └──► Demand Simulation (backend/app/demand/)
        ├──► CSV Ingestion & Provenance (backend/app/market/)
        └──► SQLite Persistence & Repositories (backend/app/storage/)
```

See [docs/architecture.md](docs/architecture.md) for the full module diagram and [SUBMISSION.md](SUBMISSION.md#4-system-architecture--technical-approach) for the Mermaid data-flow diagram.

---

## Technology Stack

- **Backend:** Python 3.12 (`3.12.10`), FastAPI (`0.165.1`), Pydantic (`2.14.4`), Uvicorn (`0.55.0`), NumPy (`2.5.5`), SQLite (`sqlite3`), Pytest (`9.2.0`), Hypothesis (`6.170.28`), HTTPX (`0.29.0`), Ruff (`0.17.6`), and dev-only QuantLib (`1.44` in `requirements-dev.txt`).
- **Frontend:** React (`19.3.1`), TypeScript (`5.9.3`), Vite (`8.4.1`), Tailwind CSS (`4.3.5`), Recharts (`3.11.3`), React Router (`7.18.7`), Lucide (`1.87.0`), ESLint (`10.16.0`).
- **Reproducibility:** Exact pinned `requirements.txt`, `requirements-dev.txt`, pinned `frontend/package.json` + `frontend/package-lock.json`, multi-stage `Dockerfile`, `docker-compose.yml`, and `Makefile`.

---

## Workbench & Operational Workflows

- **Create a New Bond:** On the **Bond Pricing Workbench** (`/`), click **+ New Bond** near the Bond Selection dropdown (or header), fill all required terms (Bond ID, Name, Issuer, Currency, Face Value, Coupon %, Market Yield %, Issue/Settlement/Maturity dates, Frequency, Day-Count, Structure, Discounting, Calendar), and click **Create & Persist Bond**. The instrument is validated, persisted to SQLite via `POST /api/v1/bonds`, selected immediately, and priced.
- **Edit, Duplicate, Save As New & Delete Bonds:** Select any bond to load its saved terms. Modifying fields marks the workbench as modified; click **Save Changes** (`PUT /api/v1/bonds/{bond_id}`, with confirmation dialog) to update that instrument without touching others, **Save As New** or **Duplicate** (`POST /api/v1/bonds`) to persist a separate copy under a unique ID, or **Delete** (`DELETE /api/v1/bonds/{bond_id}`, with confirmation) to remove only the target instrument.
- **Run Pricing Calculations:** Click **Calculate Price** (`POST /api/v1/pricing/calculate`) to compute Clean/Dirty Price, Accrued Interest, Price per 100, YTM, Macaulay/Modified Duration, Convexity, DV01, cash-flow schedule, and deterministic explanation. Click **Save Calc** to log an explicit valuation snapshot to Overview history, or **Reset** to revert unsaved workbench edits.
- **Upload Market Data:** In **Market Data**, download the CSV template, select a `.csv` file (optional strict atomic mode), and click **Validate and Import CSV** (`POST /api/v1/market-data/import`). Valid rows track source name, original filename, import timestamp, status, and validation result; malformed or duplicate rows remain visible in import history with a downloadable CSV error report.
- **Run Tests & Benchmarks:** Execute `.\.venv\Scripts\python.exe -m pytest` (or `.\.venv\Scripts\python.exe scripts\run_tests_report.py` to persist real pass/fail telemetry to `docs/test_summary.json` for **Test & System Info**).

---

## Project Structure & Module Mapping

```
BondIQ/
|-- README.md
|-- SUBMISSION.md
|-- Dockerfile
|-- docker-compose.yml
|-- Makefile
|-- pyproject.toml
|-- requirements.txt
|-- requirements-dev.txt
|-- .env.example
|-- src/                    # Canonical ASGI & pricing engine facade package
|-- backend/app/
|   |-- main.py                 # FastAPI app factory, middleware, SPA serving
|   |-- api/routes/             # Versioned /api/v1 endpoints
|   |-- core/                   # Config, structured error types, logging
|   |-- domain/                 # Immutable Bond domain model, enums, validation
|   |-- engine/                 # Day-count, schedule, accrued, DCF, YTM, duration, sensitivity
|   |-- demand/                 # Constant-elasticity demand scenario model
|   |-- market/                 # CSV validation, provenance, error report builder
|   |-- storage/                # SQLite schema, idempotent seeding, repositories
|   |-- services/               # Orchestration services
|   |-- schemas/                # Pydantic request/response contracts
|   |-- sample_data/            # Built-in CSV seed files
|-- benchmarks/             # latest.json measured throughput & parity report
|-- frontend/                   # React + TypeScript + Vite + Tailwind UI
|-- tests/                      # unit/, integration/, invariants/, performance/
|-- scripts/                    # run_app.py, seed_demo_data.py, run_benchmarks.py, smoke_test.py, verify_submission.py
|-- docs/                       # architecture.md, financial_conventions.md, api.md, benchmark_*.md
|-- data/                       # sample_bonds.csv, sample_market_yields.csv
```

Note on layout mapping: `src/` exposes the canonical pricing engine and ASGI entrypoints from `backend/app/`, while `frontend/src/` holds the React client application and `tests/` houses all automated test tiers.

---

## Financial Assumptions & Conventions

Full mathematical formulas, rounding rules, and tolerance justifications are documented in [docs/financial_conventions.md](docs/financial_conventions.md). Key calculation approach and conventions:
- **Discounting & Clean/Dirty Accounting:** Future cash flows discount in `Decimal(prec=28)` via `DF_i = (1 + y/m)^(-p_i)` (`PERIODIC` fractional first period + integer steps, or `DATE_EXACT`), enforcing `Dirty Price = Clean Price + Accrued Interest` at output currency precision (`0.01`, or `1` for `JPY`).
- **YTM, Risk & Parity:** YTM inversion uses safeguarded Newton-Bisection over `[0.0, 1.0]`; duration (`D_Mac`, `D_Mod`), convexity, DV01, and yield elasticity use analytical derivatives. Optional `numpy_vectorized` batch pricing is tested within `<= 0.01` of canonical `Decimal` (`0.00` observed on the `1,000`-bond benchmark).
- **Yield & Coupon Units:** JSON API rates are decimal fractions (`0.08` = 8.00%); CSV import accepts percentage points (`7.1250` = 7.125%) via `market_yield_pct` (or `market_yield`).
- **Supported Domain:** `face_value ∈ [0.01, 1e12]`, `coupon_rate ∈ [0.0, 1.0]`, `market_yield ∈ [0.0, 1.0]`, `issue_date <= settlement_date < maturity_date`, maturity `<= 100` years. Negative yields and settlement on/after maturity are explicitly rejected.
- **Worked Reference Example (`BIQ-WORKED-2031`):** Face `10,000 INR`, Coupon `8%`, `5Y` Annual (`2026-01-15` to `2031-01-15`), Yield `10%`, `ACT/ACT_ISDA`, `PERIODIC` -> Engine calculates Clean = Dirty = `9,241.84 INR` (`92.418426` per 100 face).

---

## Prerequisites

- **Python:** `3.12` (`>=3.12,<3.13`) with `venv` and `pip`
- **Node.js & npm:** Node.js `24` (or `20+` LTS) and `npm` for building the React/TypeScript SPA
- **Optional:** Docker & Docker Compose v2 for containerized execution, plus `requirements-dev.txt` (`QuantLib==1.44`) for independent external pricing verification on Linux/macOS/WSL

---

## Installation

### Linux / macOS (Make)
```bash
make install
```

### Windows PowerShell (or without Make)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm --prefix frontend ci
```

---

## One-Command Startup

Starts the SQLite database (auto-initialized and seeded idempotently with sample data), serves the FastAPI backend at `/api/v1/*`, and serves the built React UI at `http://127.0.0.1:8000`.

### Linux / macOS
```bash
make run
```

### Windows PowerShell
```powershell
.\.venv\Scripts\python.exe scripts\run_app.py
```

- **Web Application:** `http://127.0.0.1:8000`
- **OpenAPI Swagger Docs:** `http://127.0.0.1:8000/docs`
- **API Health Check:** `http://127.0.0.1:8000/api/v1/health`

For active frontend hot-reload development alongside the backend:
1. Run `.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --port 8000`
2. Run `npm --prefix frontend run dev` (`http://localhost:5173`, proxying `/api` to `:8000`).

To reset local demo data cleanly:
```bash
python scripts/seed_demo_data.py --reset
```

---

## Docker Startup

```bash
docker compose up --build
```
The multi-stage `Dockerfile` builds the React frontend bundle with Node 24, installs pinned Python 3.12 dependencies, initializes SQLite + sample data on boot, and exposes BondIQ at `http://localhost:8000`.

---

## Test, Lint, Benchmark & Verification Commands

| Task | Make Command | Direct Command (Windows PowerShell / Cross-Platform) |
|---|---|---|
| Run all automated tests | `make test` | `.\.venv\Scripts\python.exe -m pytest` |
| Run linters & typechecks | `make lint` | `.\.venv\Scripts\python.exe -m ruff check backend src tests scripts; npm --prefix frontend run typecheck; npm --prefix frontend run lint` |
| Run empirical benchmarks | `make benchmark` | `.\.venv\Scripts\python.exe scripts\benchmark.py --n 1000 --seed 42` |
| Run live HTTP smoke test | `make smoke` | `.\.venv\Scripts\python.exe scripts\smoke_test.py` |
| Run submission check | `make verify` | `.\.venv\Scripts\python.exe scripts\verify_submission.py` |

---

## API & Sample Data Documentation

- **API Reference:** [docs/api.md](docs/api.md) and live interactive docs at `http://127.0.0.1:8000/docs`.
- **Sample Data (`data/sample_bonds.csv`, `data/sample_market_yields.csv`):** Contains 7 clearly labelled fictional/synthetic bonds (worked example, premium, discount, par, quarterly leap-year maturity, monthly month-end `ACT/360`, and zero-coupon) and 17 `synthetic_demo` yield records (7 `instrument_yield` + 10 INR/USD `curve_pillar` rows). Sample records are explicitly marked synthetic and never represented as official market quotes.

---

## Known Limitations

- Pluggable holiday calendars ship with `INDIA` (fixed national + sampled 2026 holidays) and `US` (fixed federal + observed rules) holiday schedules alongside `WEEKENDS_ONLY` and `NONE`; multi-decade exchange calendars require external holiday feeds.
- Supports fixed-rate bullet and zero-coupon bonds (no floating-rate resets, embedded call/put options, or amortizing schedules).
- Market yield domain is bounded to `[0.00%, 100.00%]` and bond maturities to `<= 100` years; negative yield regimes are rejected explicitly.
- Price elasticity of demand (`Q = Q0 * (P / P0)^epsilon`) uses user-assumed `epsilon` on engine-repriced bond values and is explicitly labelled as an illustrative simulation, not observed market demand.

---

## Reproducibility Details

- All Python packages in `requirements.txt` and frontend packages in `frontend/package.json` + `frontend/package-lock.json` are exact-version pinned.
- Benchmark runs use fixed `RANDOM_SEED = 42`; results are recorded in [docs/benchmark_results.md](docs/benchmark_results.md) and [docs/benchmark_methodology.md](docs/benchmark_methodology.md).
- Continuous integration runs automatically via `.github/workflows/ci.yml` on Linux (`ubuntu-latest`) for Ruff lint, unit/integration/invariant tests, TypeScript checks, ESLint, Vite build, and clean startup verification.
- Environment configuration defaults are documented in `.env.example`; no API keys, external network calls, or manual DB setup are required.
