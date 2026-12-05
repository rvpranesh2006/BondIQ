import type {
  ApiErrorPayload,
  BondDeleteResponse,
  BondInput,
  BondRecord,
  CalculationHistoryItem,
  CurveExtrapolationMethod,
  CurveInterpolationMethod,
  DemandScenarioResponse,
  DurationConvexityResponse,
  HealthResponse,
  ImportHistoryItem,
  MarketDataImportResponse,
  MarketYieldItem,
  PriceType,
  PricingResponse,
  SensitivityResponse,
  SystemInfoResponse,
  YieldCurveResponse,
  YTMResponse,
} from "../types/bondiq";

const API_BASE = "/api/v1";

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly errorCode: string;
  public readonly details?: Record<string, unknown>;

  constructor(status: number, payload: ApiErrorPayload) {
    super(payload.message || "API request failed");
    this.status = status;
    this.errorCode = payload.error_code || "API_ERROR";
    this.details = payload.details;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      Accept: "application/json",
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let payload: ApiErrorPayload = {
      error_code: `HTTP_${response.status}`,
      message: response.statusText || "Request failed",
    };
    try {
      const parsed = (await response.json()) as Partial<ApiErrorPayload>;
      if (parsed && typeof parsed.message === "string") {
        payload = {
          error_code: parsed.error_code ?? payload.error_code,
          message: parsed.message,
          details: parsed.details,
        };
      }
    } catch {
      // Fallback to default message if response is non-JSON
    }
    throw new ApiClientError(response.status, payload);
  }

  return (await response.json()) as T;
}

export const bondiqApi = {
  getHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>("/health");
  },

  getSystemInfo(): Promise<SystemInfoResponse> {
    return requestJson<SystemInfoResponse>("/system/info");
  },

  resetDemoData(): Promise<{ status: string; bonds_seeded: number; yields_seeded: number }> {
    return requestJson("/system/reset-demo", { method: "POST" });
  },

  runInvariantChecks(): Promise<Record<string, unknown>> {
    return requestJson("/system/run-invariants", { method: "POST" });
  },

  listBonds(): Promise<{ total: number; items: BondRecord[] }> {
    return requestJson("/bonds");
  },

  createBond(bond: BondInput): Promise<BondRecord> {
    return requestJson("/bonds", {
      method: "POST",
      body: JSON.stringify(bond),
    });
  },

  updateBond(bondId: string, bond: BondInput): Promise<BondRecord> {
    return requestJson(`/bonds/${encodeURIComponent(bondId)}`, {
      method: "PUT",
      body: JSON.stringify(bond),
    });
  },

  deleteBond(bondId: string): Promise<BondDeleteResponse> {
    return requestJson(`/bonds/${encodeURIComponent(bondId)}`, {
      method: "DELETE",
    });
  },

  calculatePricing(payload: {
    bond_id?: string;
    bond?: BondInput;
    market_yield?: string;
    price_off_curve?: boolean;
    curve_interpolation_method?: CurveInterpolationMethod;
    curve_spread_bps?: string;
    settlement_date?: string;
    persist_log?: boolean;
  }): Promise<PricingResponse> {
    return requestJson("/pricing/calculate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  solveYtm(payload: {
    bond_id?: string;
    bond?: BondInput;
    target_price: string;
    price_type: PriceType;
    settlement_date?: string;
  }): Promise<YTMResponse> {
    return requestJson("/pricing/ytm", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getCalculationHistory(limit = 12): Promise<{ total: number; items: CalculationHistoryItem[] }> {
    return requestJson(`/pricing/history?limit=${limit}`);
  },

  calculateDuration(payload: {
    bond_id?: string;
    bond?: BondInput;
    market_yield: string;
  }): Promise<DurationConvexityResponse> {
    return requestJson("/analytics/duration", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  runSensitivity(payload: {
    bond_id?: string;
    bond?: BondInput;
    base_yield: string;
    shocks_bps: number[];
    include_curve?: boolean;
    curve_range_bps?: number;
    curve_step_bps?: number;
  }): Promise<SensitivityResponse> {
    return requestJson("/analytics/sensitivity", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listMarketData(params?: {
    instrument_id?: string;
    source_type?: string;
    observation_type?: string;
    currency?: string;
  }): Promise<{ total: number; latest_import_date: string | null; items: MarketYieldItem[] }> {
    const q = new URLSearchParams();
    if (params?.instrument_id) q.set("instrument_id", params.instrument_id);
    if (params?.source_type) q.set("source_type", params.source_type);
    if (params?.observation_type) q.set("observation_type", params.observation_type);
    if (params?.currency) q.set("currency", params.currency);
    const suffix = q.toString() ? `?${q.toString()}` : "";
    return requestJson(`/market-data${suffix}`);
  },

  getYieldCurve(params: {
    currency: string;
    method?: CurveInterpolationMethod;
    extrapolation?: CurveExtrapolationMethod;
  }): Promise<YieldCurveResponse> {
    const q = new URLSearchParams({
      currency: params.currency,
      method: params.method ?? "LINEAR_ZERO",
      extrapolation: params.extrapolation ?? "FLAT",
    });
    return requestJson(`/market-data/curve?${q.toString()}`);
  },

  listImportHistory(): Promise<{ total: number; items: ImportHistoryItem[] }> {
    return requestJson("/market-data/history");
  },

  importMarketDataCsv(
    file: File,
    strictMode: boolean,
    requireKnownInstruments = false
  ): Promise<MarketDataImportResponse> {
    const form = new FormData();
    form.append("file", file);
    return requestJson(
      `/market-data/import?strict_mode=${strictMode ? "true" : "false"}&require_known_instruments=${requireKnownInstruments ? "true" : "false"}`,
      {
        method: "POST",
        body: form,
      }
    );
  },

  getFbilSchema(): Promise<{
    schema_name: string;
    fields: Array<{ fbil_column: string; bondiq_column: string; format_notes: string }>;
  }> {
    return requestJson("/market-data/schema");
  },

  evaluateDemandScenario(payload: {
    bond_id?: string;
    bond?: BondInput;
    base_yield?: string;
    yield_shock_bps?: number;
    reference_price?: string;
    reference_demand: string;
    elasticity: string;
    scenario_price?: string;
    scenario_label?: string;
    curve_steps?: number;
    sensitivity_elasticities?: string[];
  }): Promise<DemandScenarioResponse> {
    return requestJson("/demand/scenario", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
