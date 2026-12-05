export type Currency = "INR" | "USD" | "EUR" | "GBP" | "JPY" | "SGD";
export type PaymentFrequency = "ANNUAL" | "SEMI_ANNUAL" | "QUARTERLY" | "MONTHLY";
export type DayCountConvention =
  | "ACT/ACT_ISDA"
  | "ACT/360"
  | "ACT/365_FIXED"
  | "30/360_US"
  | "30E/360";
export type CouponType = "FIXED" | "ZERO_COUPON";
export type CompoundingConvention = "PERIODIC" | "DATE_EXACT";
export type BusinessDayConvention =
  | "UNADJUSTED"
  | "FOLLOWING"
  | "MODIFIED_FOLLOWING"
  | "PRECEDING"
  | "WEEKEND_FOLLOWING"
  | "WEEKEND_MODIFIED_FOLLOWING";
export type HolidayCalendar = "NONE" | "WEEKENDS_ONLY" | "INDIA" | "US";
export type StubType =
  | "AUTO_SHORT_FIRST"
  | "SHORT_FIRST"
  | "LONG_FIRST"
  | "SHORT_LAST"
  | "LONG_LAST";
export type PriceType = "CLEAN" | "DIRTY";
export type MarketObservationType = "curve_pillar" | "instrument_yield";
export type CurveInterpolationMethod = "LINEAR_ZERO" | "LOG_LINEAR_DF";
export type CurveExtrapolationMethod = "FLAT" | "ERROR";

export interface ApiErrorPayload {
  error_code: string;
  message: string;
  details?: Record<string, unknown>;
}

export interface BondInput {
  bond_id: string;
  name: string;
  issuer: string;
  currency: Currency;
  face_value: string;
  coupon_rate: string;
  issue_date: string;
  settlement_date: string;
  maturity_date: string;
  payment_frequency: PaymentFrequency;
  day_count_convention: DayCountConvention;
  coupon_type: CouponType;
  compounding_convention: CompoundingConvention;
  business_day_convention: BusinessDayConvention;
  calendar: HolidayCalendar;
  end_of_month?: boolean;
  stub_type?: StubType;
  ex_coupon_days?: number;
  is_synthetic: boolean;
  reference_yield?: string | null;
  notes?: string;
}

export interface BondRecord extends BondInput {
  coupon_rate_pct: string;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface BondDeleteResponse {
  deleted: boolean;
  bond_id: string;
}

export interface CashFlowRow {
  period_index: number;
  accrual_start_date: string;
  accrual_end_date: string;
  payment_date: string;
  is_stub: boolean;
  accrual_year_fraction: string;
  time_to_payment_years?: string | null;
  period_distance?: string | null;
  coupon_amount: string;
  principal_amount: string;
  total_cash_flow: string;
  discount_factor?: string | null;
  present_value?: string | null;
}

export interface AccruedInterestDetails {
  previous_coupon_date: string;
  next_coupon_date: string;
  settlement_date: string;
  accrued_days: number;
  period_days: number;
  accrued_year_fraction: string;
  period_year_fraction: string;
  period_coupon_amount: string;
  accrued_interest: string;
  is_on_coupon_date: boolean;
  is_ex_coupon?: boolean;
}

export interface PricingExplanation {
  price_classification: string;
  summary_text: string;
  steps: string[];
  conventions_used: Record<string, string>;
}

export interface PricingResponse {
  bond: BondRecord;
  market_yield: string;
  market_yield_pct: string;
  pricing_source?: string;
  curve_base_yield?: string | null;
  curve_spread_bps?: string | null;
  dirty_price: string;
  clean_price: string;
  accrued_interest: string;
  price_per_100: string;
  dirty_price_per_100: string;
  total_coupon_pv: string;
  principal_pv: string;
  total_pv: string;
  macaulay_duration: string;
  modified_duration: string;
  convexity: string;
  dv01: string;
  price_elasticity_of_yield_analytic: string;
  price_elasticity_of_yield_numerical?: string | null;
  price_elasticity_of_yield_diff?: string | null;
  accrued_details: AccruedInterestDetails;
  cash_flows: CashFlowRow[];
  explanation: PricingExplanation;
}

export interface YTMResponse {
  bond_id: string;
  ytm: string;
  ytm_pct: string;
  target_price: string;
  price_type: string;
  converged: boolean;
  iterations: number;
  price_residual: string;
  recalculated_dirty_price: string;
  recalculated_clean_price: string;
  accrued_interest: string;
  bracket_min: string;
  bracket_max: string;
  compounding_assumption: string;
}

export interface DurationConvexityResponse {
  bond_id: string;
  currency: string;
  market_yield: string;
  market_yield_pct: string;
  dirty_price: string;
  clean_price: string;
  macaulay_duration: string;
  modified_duration: string;
  convexity: string;
  dv01: string;
  compounding_convention: string;
  price_elasticity_of_yield_analytic: string;
  price_elasticity_of_yield_numerical?: string | null;
  price_elasticity_of_yield_diff?: string | null;
}

export interface YieldScenarioPoint {
  label: string;
  shock_bps: number;
  scenario_yield: string | null;
  scenario_yield_pct: string | null;
  is_valid: boolean;
  error_message: string | null;
  dirty_price: string | null;
  clean_price: string | null;
  price_change_currency: string | null;
  price_change_pct: string | null;
  duration_estimated_price: string | null;
  duration_estimated_change_currency: string | null;
  convexity_estimated_price: string | null;
  convexity_estimated_change_currency: string | null;
  duration_approx_error_currency: string | null;
  convexity_approx_error_currency: string | null;
  calculation_method: string;
}

export interface SensitivityResponse {
  bond_id: string;
  bond_name: string;
  currency: string;
  base_metrics: DurationConvexityResponse;
  scenarios: YieldScenarioPoint[];
  price_yield_curve: YieldScenarioPoint[];
}

export interface MarketYieldItem {
  yield_id: number;
  import_id: number;
  instrument_id: string;
  observation_date: string;
  market_yield: string;
  market_yield_pct: string;
  currency: string;
  source_name: string;
  source_type: string;
  observation_type: string;
  observation_timestamp: string | null;
  tenor_years: string | null;
  notes: string;
  original_filename: string;
  imported_at: string;
  record_status: string;
  validation_result: string;
  created_at: string;
}

export interface ImportErrorItem {
  row_number: number;
  field: string;
  error_type: string;
  message: string;
  raw_identifier: string;
}

export interface MarketDataImportResponse {
  import_id: number;
  filename: string;
  file_size_bytes?: number;
  status: string;
  total_rows: number;
  accepted_count: number;
  rejected_count: number;
  duplicate_count: number;
  source_names: string[];
  source_types: string[];
  imported_at: string;
  errors: ImportErrorItem[];
  error_report_url: string | null;
}

export interface ImportHistoryItem {
  import_id: number;
  filename: string;
  status: string;
  total_rows: number;
  accepted_count: number;
  rejected_count: number;
  duplicate_count: number;
  source_name: string;
  source_type: string;
  imported_at: string;
  has_errors: boolean;
  error_report_url: string | null;
  errors: ImportErrorItem[];
}

export interface DemandCurvePoint {
  scenario_price: string;
  estimated_demand: string;
  price_change_pct: string;
  demand_change_pct: string;
  is_modelled: boolean;
}

export interface ElasticitySensitivityRow {
  elasticity: string;
  estimated_demand: string;
  demand_change: string;
  demand_change_pct: string;
  is_user_selected: boolean;
  is_modelled: boolean;
}

export interface DemandScenarioResponse {
  scenario_label: string;
  bond_id?: string | null;
  bond_name?: string | null;
  currency?: string | null;
  base_yield?: string | null;
  base_yield_pct?: string | null;
  yield_shock_bps?: number | null;
  scenario_yield?: string | null;
  scenario_yield_pct?: string | null;
  price_derivation_method?: string;
  modified_duration?: string | null;
  price_elasticity_of_yield_analytic?: string | null;
  price_elasticity_of_yield_numerical?: string | null;
  price_elasticity_of_yield_diff?: string | null;
  reference_price: string;
  reference_demand: string;
  elasticity: string;
  scenario_price: string;
  estimated_demand: string;
  demand_change: string;
  demand_change_pct: string;
  price_change_pct: string;
  sensitivity_curve: DemandCurvePoint[];
  elasticity_sensitivity_table: ElasticitySensitivityRow[];
  is_modelled: boolean;
  model_type: string;
  model_disclaimer: string;
}

export interface CalculationHistoryItem {
  calc_id: number;
  bond_id: string;
  bond_name: string;
  currency: string;
  market_yield: string;
  clean_price: string;
  dirty_price: string;
  accrued_interest: string;
  price_classification: string;
  day_count_convention: string;
  payment_frequency: string;
  calculated_at: string;
}

export interface HealthResponse {
  status: string;
  app_name: string;
  version: string;
  environment: string;
  database_status: string;
  bonds_count: number;
  market_yields_count: number;
}

export interface ConventionMetadata {
  code: string;
  label: string;
  description: string;
}

export interface SystemInfoResponse {
  app_name: string;
  version: string;
  engine_version: string;
  frontend_version: string;
  environment: string;
  database_path: string;
  bonds_count: number;
  market_yields_count: number;
  successful_calculations_count: number;
  latest_calculation_at: string | null;
  latest_import_date: string | null;
  latest_import_filename: string | null;
  latest_import_source_type: string | null;
  day_count_conventions: ConventionMetadata[];
  payment_frequencies: ConventionMetadata[];
  compounding_conventions: ConventionMetadata[];
  supported_currencies: string[];
  last_test_report_present: boolean;
  last_test_summary: Record<string, unknown> | null;
  last_invariant_report_present?: boolean;
  last_invariant_summary?: Record<string, unknown> | null;
  last_benchmark_report_present: boolean;
  last_benchmark_summary: Record<string, unknown> | null;
}

export interface CurvePillarItem {
  instrument_id: string;
  tenor_years: string;
  zero_rate: string;
  zero_rate_pct: string;
  observation_date: string;
  currency: string;
  source_name: string;
  source_type: string;
}

export interface CurvePointItem {
  tenor_years: string;
  zero_rate: string;
  zero_rate_pct: string;
  is_pillar: boolean;
}

export interface YieldCurveResponse {
  currency: string;
  interpolation_method: CurveInterpolationMethod;
  extrapolation_method: CurveExtrapolationMethod;
  has_synthetic_data: boolean;
  pillars: CurvePillarItem[];
  interpolated_points: CurvePointItem[];
}
