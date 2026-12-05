# BondIQ Financial Conventions & Mathematical Specification

## 1. Numeric Precision & Rounding Policy

- All financial calculations execute inside `Decimal(prec=28, rounding=ROUND_HALF_UP)`.
- Cash flows, year fractions, discount factors, and present values remain **unrounded** throughout intermediate summation.
- Final currency outputs (`dirty_price`, `accrued_interest`, `total_coupon_pv`, `principal_pv`) are quantized to the currency's minor unit (`0.01` for `INR`, `USD`, `EUR`, `GBP`, `SGD`; `1` for `JPY`).
- To enforce the clean/dirty accounting identity `Dirty Price = Clean Price + Accrued Interest` exactly at output precision, `clean_price` is computed as `dirty_price - accrued_interest` while `clean_price_raw` retains the exact unrounded difference.
- `price_per_100` and `dirty_price_per_100` are quantized to 6 decimal places (`0.000001`).

## 2. Day-Count Conventions (`year_fraction`)

`year_fraction(start_date, end_date, convention)` returns `Decimal("0")` when `start_date == end_date` and raises `InvalidDateRangeError` if `start_date > end_date`.

| Code | Name | Exact Rule |
|---|---|---|
| `ACT/ACT_ISDA` | Actual/Actual (ISDA 2006 §4.16(b)) | Splits `[start, end)` at calendar year boundaries; each segment is divided by `366` in leap years and `365` in non-leap years. |
| `ACT/360` | Actual/360 | `(end_date - start_date).days / 360`. |
| `ACT/365_FIXED` | Actual/365 Fixed | `(end_date - start_date).days / 365`. |
| `30/360_US` | `30/360 US` | SIA / NASD Bond Basis: if both `start_date` and `end_date` are last day of February, `D2 = 30`; if `start_date` is last day of February, `D1 = 30`; if `D2 == 31` and `D1 >= 30`, `D2 = 30`; if `D1 == 31`, `D1 = 30`. Days = `360*(Y2-Y1) + 30*(M2-M1) + (D2-D1)`, divided by `360`. |
| `30E/360` | `30E/360 (Eurobond Basis §4.16(g))` | `D1 = 31 -> 30` and `D2 = 31 -> 30` unconditionally. Days = `360*(Y2-Y1) + 30*(M2-M1) + (D2-D1)`, divided by `360`. |

## 3. Cash-Flow Schedule Generation

- **Direction:** Backward rolling from `maturity_date` by `12 / m` months (`m ∈ {1, 2, 4, 12}`).
- **Month-End / Leap-Year Rule:** Configurable `end_of_month` rule (default `True`); when active and anchor is month-end, schedule dates stick to month-end (e.g., `2028-02-29` -> `2027-02-28`). Otherwise, the anchor day is preserved and clamped to shorter month lengths.
- **Irregular Stubs (`stub_type`):** Supports `AUTO_SHORT_FIRST`, `SHORT_FIRST`, `LONG_FIRST`, `SHORT_LAST`, and `LONG_LAST` coupon stub periods paying proportional coupon amounts via `year_fraction`.
- **Ex-Coupon Window (`ex_coupon_days`):** `0..30` calendar days before coupon payment date; settling inside the ex-coupon window produces negative accrued interest and excludes the imminent coupon from buyer PV.
- **Zero-Coupon Bonds:** `coupon_type = ZERO_COUPON` enforces `coupon_rate = 0` and generates a single redemption flow at `maturity_date`.
- **Business-Day Adjustment:** Supports `UNADJUSTED`, `FOLLOWING`, `MODIFIED_FOLLOWING`, and `PRECEDING` (plus legacy `WEEKEND_*` aliases) with pluggable `NONE`, `WEEKENDS_ONLY`, `INDIA`, and `US` calendars while capping final redemption so no cash flow exceeds contractual `maturity_date`.

## 4. Accrued Interest & Discounted Cash-Flow Pricing

- If `settlement_date` equals `previous_coupon_date` (or `coupon_type == ZERO_COUPON`), `accrued_interest = 0`.
- Otherwise, `accrued_interest = round_currency(face_value * coupon_rate * year_fraction(prev_coupon, settlement_date, dcc))`.
- **Default `PERIODIC` Discounting (Street Convention):**
  For settlement inside period `[quasi_start, next_coupon]`, remaining period fraction is `w = year_fraction(settlement_date, next_coupon, dcc) / year_fraction(quasi_start, next_coupon, dcc)` (or `w = 1` on coupon dates). Future cash flow `i` sits at period distance `p_i = w + (i - 1)` and discount factor `DF_i = (1 + y / m)^(-p_i)`.
- **Optional `DATE_EXACT` Discounting:**
  `t_i = year_fraction(settlement_date, payment_date_i, dcc)`, `p_i = m * t_i`, `DF_i = (1 + y / m)^(-p_i)`.
- Supported domain bounds: `face_value ∈ [0.01, 1e12]`, `coupon_rate ∈ [0.0, 1.0]`, `market_yield ∈ [0.0, 1.0]`, `issue_date <= settlement_date < maturity_date <= issue_date + 100 years`, `ex_coupon_days ∈ [0, 30]`.

## 5. Worked Reference Example

- **Instrument:** `BIQ-WORKED-2031` (`Face = 10,000 INR`, `Coupon = 8%`, `Annual`, `5 years`, `2026-01-15` to `2031-01-15`, `Settlement = 2026-01-15`, `Market Yield = 10%`, `ACT/ACT_ISDA`, `PERIODIC`)
- **Engine Calculation:**
  - Coupon per period: `800.00 INR`
  - Accrued interest: `0.00 INR`
  - Coupon PV sum: `3,032.63 INR` (`800/1.1 + 800/1.1^2 + ... + 800/1.1^5`)
  - Principal PV: `6,209.21 INR` (`10000/1.1^5`)
  - **Dirty Price = Clean Price = `9,241.84 INR`** (`92.418426` per 100 face)

## 6. YTM Solver, Duration, Convexity & Tolerance Standards

- **YTM Solver:** Safeguarded Newton-Bisection over bracket `[0.0, 1.0]` using exact analytical derivative `dP/dy`, with yield step tolerance `1e-13`, scaled price residual tolerance `1e-11`, ensuring `price -> yield -> price` roundtrips within `1e-8`.
- **Duration, Convexity & Yield Elasticity:** Exact derivatives of `P(y)` under the active compounding convention:
  - `D_Mac = (1 / P_dirty) * sum(t_i * PV_i)` where `t_i = p_i / m`
  - `D_Mod = D_Mac / (1 + y / m)`
  - `C = (1 / (P_dirty * (1 + y / m)^2)) * sum(t_i * (t_i + 1/m) * PV_i)`
  - `DV01 = D_Mod * P_dirty * 0.0001`
  - `epsilon_y = (dP / P) / (dy / y) = -D_Mod * y` (analytic, cross-checked via finite-difference repricing)
- **Test Tolerances:**
  - Exact raw Decimal PV sum vs. `dirty_price_raw`: `< 1e-20`
  - Currency-rounded identity `Dirty - (Clean + Accrued)`: `<= 0.01`
  - YTM roundtrip yield error: `<= 1e-7`
  - Analytical duration/convexity vs. finite differences (`h=1e-5`): `<= 1e-4` (duration), `<= 1e-2` (convexity)

## 7. Demand Elasticity Model & FBIL Market-Data Schema

- **Demand Model:** `Q = Q0 * (P / P0)^epsilon`, `P0 > 0`, `Q0 > 0`, `P > 0`, `epsilon ∈ [-20, 10]`. Always tagged `is_modelled = True`.
- **FBIL CSV Compatibility:** CSV imports expect `instrument_id`, `observation_date`, `market_yield_pct` (or `market_yield` in `%`, `[0, 100]`), `currency`, `source_name`, `source_type` (`external_imported`, `synthetic_demo`, `manual_demo`), plus optional `observation_timestamp`, `tenor_years`, `notes`.
