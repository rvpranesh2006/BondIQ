# BondIQ API Reference (`/api/v1`)

Interactive OpenAPI documentation is served at `GET /docs` (Swagger UI) and `GET /redoc`, with schema JSON at `GET /api/v1/openapi.json`.

All authoritative financial numbers accept decimal strings or numeric JSON inputs and serialize as exact decimal strings in JSON responses. Rates and yields in JSON payloads are **decimal fractions** (`0.08` = 8.00%, `0.10` = 10.00%).

## Error Envelope

All domain, validation, conflict, and internal errors return a consistent JSON structure without stack traces:

```json
{
  "error_code": "YIELD_OUT_OF_BOUNDS",
  "message": "Negative market yield (-1.0000%) is not supported; supported market yield range is 0.00% to 100.00% (0.0 to 1.0).",
  "details": {
    "field": "market_yield",
    "min_yield": "0",
    "max_yield": "1.0"
  }
}
```

## Endpoints

### System & Health
- `GET /api/v1/health` — Returns service, database, and record-count health.
- `GET /api/v1/system/info` — Returns supported conventions, counts, latest import metadata, saved test/invariant reports, and measured benchmark status (`benchmarks/latest.json` or fallback `docs/benchmark_summary.json`).
- `POST /api/v1/system/run-invariants` — Runs `pytest tests/invariants`, writes `docs/invariant_summary.json`, and returns live test counts.
- `POST /api/v1/system/reset-demo` — Clears SQLite tables and re-seeds deterministic demo bonds and synthetic yields.

### Bonds
- `GET /api/v1/bonds` — Lists all persisted bonds.
- `GET /api/v1/bonds/{bond_id}` — Retrieves a single bond (`404` if missing).
- `POST /api/v1/bonds` — Validates and persists a new bond (`201 Created`, `409` on duplicate `bond_id`).
- `PUT /api/v1/bonds/{bond_id}` — Updates an existing bond (`200 OK`, `404` if missing, `422` if payload `bond_id` differs from path).
- `DELETE /api/v1/bonds/{bond_id}` — Deletes a single bond without cascading to unrelated data (`200 OK`, `404` if missing).

### Pricing, Cash Flows & YTM
- `POST /api/v1/pricing/calculate` — Returns clean/dirty prices, accrued interest, price per 100, Macaulay/modified duration, convexity, DV01, analytic + numerical yield elasticity, full cash-flow breakdown, and deterministic explanation (supports direct `market_yield` or `price_off_curve=true` + `curve_spread_bps`).
  ```json
  {
    "bond_id": "BIQ-WORKED-2031",
    "market_yield": "0.10",
    "persist_log": false
  }
  ```
- `POST /api/v1/price/batch` — Batch valuation endpoint supporting `engine_mode` (`"numpy_vectorized"` or `"decimal"`) across thousands of bonds.
- `POST /api/v1/pricing/ytm`
  ```json
  {
    "bond_id": "BIQ-WORKED-2031",
    "target_price": "9241.84",
    "price_type": "CLEAN"
  }
  ```
- `POST /api/v1/pricing/cashflows` — Returns contractual schedule (or discounted schedule when `market_yield` is supplied).
- `GET /api/v1/pricing/history?limit=15` — Recent persisted calculation logs.

### Risk Analytics & Yield Stress Testing
- `POST /api/v1/analytics/duration` — Macaulay duration, modified duration, convexity, and DV01.
- `POST /api/v1/analytics/convexity` — Analytical convexity and duration metrics.
- `POST /api/v1/analytics/sensitivity`
  ```json
  {
    "bond_id": "BIQ-WORKED-2031",
    "base_yield": "0.10",
    "shocks_bps": [-200, -100, 0, 100, 200],
    "include_curve": true
  }
  ```

### Market Data & Provenance
- `POST /api/v1/market-data/import?strict_mode=false&require_known_instruments=false` — Multipart CSV upload (`file`) with row-level validation, duplicate rejection, optional unknown-bond-reference check, and provenance recording.
- `GET /api/v1/market-data?instrument_id=&source_type=&observation_type=&currency=` — Lists persisted market yields.
- `GET /api/v1/market-data/curve?currency=INR&method=LINEAR_ZERO&extrapolation=FLAT` — Returns `curve_pillar` observations and interpolated zero rates (`LINEAR_ZERO` or `LOG_LINEAR_DF`).
- `POST /api/v1/market-data/curve/interpolate` — Interpolates zero rate for a requested tenor and currency.
- `GET /api/v1/market-data/history` — Lists CSV and seed import audit records.
- `GET /api/v1/market-data/template` — Downloads valid FBIL-compatible CSV template.
- `GET /api/v1/market-data/imports/{import_id}/errors.csv` — Downloads row-specific error CSV report.
- `GET /api/v1/market-data/schema` — Returns documented FBIL CSV mapping.

### Demand Elasticity Model
- `POST /api/v1/demand/scenario`
  ```json
  {
    "reference_price": "100",
    "reference_demand": "10000",
    "elasticity": "-1.4",
    "scenario_price": "94",
    "scenario_label": "6% Discount Price Sensitivity"
  }
  ```
