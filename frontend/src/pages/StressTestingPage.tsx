import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiClientError, bondiqApi } from "../services/api";
import type { BondRecord, SensitivityResponse } from "../types/bondiq";
import { formatCurrencyValue, formatNumber } from "../utils/format";
import {
  LoadingBlock,
  MetricCell,
  NoticeBanner,
  Panel,
} from "../components/StatusPrimitives";

const DEFAULT_SHOCKS = [-200, -100, -50, 0, 50, 100, 200];

interface ShockParseResult {
  shocks: number[] | null;
  error: string | null;
}

function parseShocksInput(raw: string): ShockParseResult {
  const trimmed = raw.trim();
  if (!trimmed) {
    return {
      shocks: null,
      error: "Enter one or more comma-separated integer basis-point shocks (e.g. -200, -100, -50, 0, 50, 100, 200).",
    };
  }
  const tokens = trimmed.split(",").map((part) => part.trim());
  const parsed: number[] = [];
  for (const token of tokens) {
    if (!token) {
      return {
        shocks: null,
        error: "Shock list contains an empty comma-separated entry; remove extra commas.",
      };
    }
    if (!/^[+-]?\d+$/.test(token)) {
      return {
        shocks: null,
        error: `Invalid shock "${token}" — enter whole integer basis points only (e.g. -100, 50).`,
      };
    }
    const n = Number(token);
    if (!Number.isSafeInteger(n) || n < -10000 || n > 10000) {
      return {
        shocks: null,
        error: `Shock "${token} bps" is outside supported bounds [-10000, +10000] bps.`,
      };
    }
    parsed.push(n);
  }
  const unique = Array.from(new Set(parsed));
  if (!unique.includes(0)) {
    unique.push(0);
  }
  if (unique.length > 25) {
    return {
      shocks: null,
      error: `Too many unique shocks (${unique.length}); specify at most 25 scenarios per run.`,
    };
  }
  unique.sort((a, b) => a - b);
  return { shocks: unique, error: null };
}

function formatSignedCurrencyError(value: string | null, currency: string): string {
  if (value === null || value === undefined) return "—";
  const num = Number(value);
  const formatted = formatCurrencyValue(Math.abs(num), currency, 4);
  if (num > 0) return `+${formatted}`;
  if (num < 0) return `−${formatted}`;
  return formatted;
}

export function StressTestingPage() {
  const [searchParams] = useSearchParams();
  const [bonds, setBonds] = useState<BondRecord[]>([]);
  const [selectedBondId, setSelectedBondId] = useState<string>("");
  const [baseYieldPct, setBaseYieldPct] = useState<string>("10.0");
  const [shocksText, setShocksText] = useState<string>(DEFAULT_SHOCKS.join(", "));
  const [shocksError, setShocksError] = useState<string | null>(null);
  const [yieldError, setYieldError] = useState<string | null>(null);
  const [curveRangeBps, setCurveRangeBps] = useState<number>(300);
  const [result, setResult] = useState<SensitivityResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runStressTest = useCallback(
    async (
      bondId: string,
      yieldPctStr: string,
      shocksRaw: string,
      rangeBps: number
    ) => {
      const yNum = Number(yieldPctStr);
      if (!yieldPctStr.trim() || !Number.isFinite(yNum) || yNum < 0 || yNum > 100) {
        setYieldError("Base yield must be between 0.00% and 100.00%.");
        return;
      }
      setYieldError(null);

      const { shocks: parsedShocks, error: parseErr } = parseShocksInput(shocksRaw);
      if (parseErr || !parsedShocks) {
        setShocksError(parseErr ?? "Invalid shocks input.");
        return;
      }
      setShocksError(null);

      setRunning(true);
      setError(null);
      try {
        const res = await bondiqApi.runSensitivity({
          bond_id: bondId,
          base_yield: (yNum / 100).toFixed(8),
          shocks_bps: parsedShocks,
          include_curve: true,
          curve_range_bps: rangeBps,
          curve_step_bps: rangeBps >= 500 ? 100 : 50,
        });
        setResult(res);
      } catch (err) {
        if (err instanceof ApiClientError) {
          setError(err.message);
        } else {
          setError("Failed to run yield stress test.");
        }
      } finally {
        setRunning(false);
      }
    },
    []
  );

  useEffect(() => {
    let active = true;
    bondiqApi
      .listBonds()
      .then((res) => {
        if (!active) return;
        setBonds(res.items);
        const paramId = searchParams.get("bondId");
        const paramYield = searchParams.get("yieldPct");
        const initial =
          res.items.find((b) => b.bond_id === paramId) ??
          res.items.find((b) => b.bond_id === "BIQ-WORKED-2031") ??
          res.items[0];
        if (initial) {
          const defaultYieldPct =
            paramYield ??
            (initial.reference_yield
              ? (Number(initial.reference_yield) * 100).toFixed(4).replace(/\.?0+$/, "")
              : "8.0");
          setSelectedBondId(initial.bond_id);
          setBaseYieldPct(defaultYieldPct);
          void runStressTest(initial.bond_id, defaultYieldPct, DEFAULT_SHOCKS.join(", "), 300);
        }
      })
      .catch(() => {
        if (active) setError("Unable to load bonds for stress testing.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [runStressTest, searchParams]);

  const handleBondChange = (bondId: string) => {
    setSelectedBondId(bondId);
    const found = bonds.find((b) => b.bond_id === bondId);
    const nextPct = found?.reference_yield
      ? (Number(found.reference_yield) * 100).toFixed(4).replace(/\.?0+$/, "")
      : baseYieldPct;
    setBaseYieldPct(nextPct);
    void runStressTest(bondId, nextPct, shocksText, curveRangeBps);
  };

  const handleShocksChange = (val: string) => {
    setShocksText(val);
    const { error: parseErr } = parseShocksInput(val);
    setShocksError(parseErr);
  };

  if (loading) return <LoadingBlock label="Loading Yield Stress Testing..." />;

  const validCurvePoints = (result?.price_yield_curve ?? [])
    .filter((p) => p.is_valid && p.clean_price !== null && p.scenario_yield_pct !== null)
    .map((p) => ({
      yieldPct: Number(p.scenario_yield_pct),
      cleanPrice: Number(p.clean_price),
      durationEst: p.duration_estimated_price !== null ? Number(p.duration_estimated_price) : null,
      convexityEst:
        p.convexity_estimated_price !== null ? Number(p.convexity_estimated_price) : null,
      shockBps: p.shock_bps,
    }));

  const baseYieldNum = result ? Number(result.base_metrics.market_yield_pct) : null;

  return (
    <div className="space-y-5">
      <div className="border-b border-[#e2dfd7] pb-3.5">
        <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[#171a19]">
          Yield Stress Testing &amp; Duration/Convexity
        </h1>
        <p className="text-[13px] text-[#49524e] mt-0.5">
          Full DCF repricing across yield shocks compared side-by-side against first-order modified duration and second-order convexity approximations.
        </p>
      </div>

      {error && <NoticeBanner tone="error" title="Stress Calculation Error" message={error} />}

      {/* Controls */}
      <Panel title="Stress Scenario & Yield Range Configuration">
        <div className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-start">
            <div className="md:col-span-5">
              <label htmlFor="stress-bond" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Selected Instrument
              </label>
              <select
                id="stress-bond"
                value={selectedBondId}
                onChange={(e) => handleBondChange(e.target.value)}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
              >
                {bonds.map((b) => (
                  <option key={b.bond_id} value={b.bond_id}>
                    {b.bond_id} — {b.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="md:col-span-4">
              <label htmlFor="base-yield-input" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Current Base Yield (%)
              </label>
              <div className="space-y-1.5">
                <input
                  id="base-yield-input"
                  type="number"
                  step="0.01"
                  value={baseYieldPct}
                  onChange={(e) => {
                    setBaseYieldPct(e.target.value);
                    const y = Number(e.target.value);
                    setYieldError(
                      !e.target.value.trim() || !Number.isFinite(y) || y < 0 || y > 100
                        ? "Base yield must be between 0.00% and 100.00%."
                        : null
                    );
                  }}
                  className={`w-full px-2.5 py-1.5 text-[13px] rounded border bg-white tabular-nums ${
                    yieldError ? "border-[#9f3524]" : "border-[#cfc9bc]"
                  }`}
                />
                <input
                  aria-label="Base Market Yield Slider"
                  type="range"
                  min="0"
                  max="25"
                  step="0.1"
                  value={Math.min(25, Math.max(0, Number(baseYieldPct) || 0))}
                  onChange={(e) => {
                    const v = e.target.value;
                    setBaseYieldPct(v);
                    setYieldError(null);
                    void runStressTest(selectedBondId, v, shocksText, curveRangeBps);
                  }}
                  className="w-full bondiq-slider"
                />
                {yieldError && (
                  <p role="alert" className="text-[11px] text-[#9f3524]">
                    {yieldError}
                  </p>
                )}
              </div>
            </div>

            <div className="md:col-span-3">
              <label htmlFor="yield-range-select" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Curve Yield Range
              </label>
              <select
                id="yield-range-select"
                value={curveRangeBps}
                onChange={(e) => {
                  const nextRange = Number(e.target.value);
                  setCurveRangeBps(nextRange);
                  void runStressTest(selectedBondId, baseYieldPct, shocksText, nextRange);
                }}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
              >
                <option value={200}>±200 bps (±2%)</option>
                <option value={300}>±300 bps (±3%)</option>
                <option value={500}>±500 bps (±5%)</option>
                <option value={800}>±800 bps (±8%)</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-start">
            <div className="md:col-span-9">
              <label htmlFor="shocks-input" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Shocks (bps, comma-separated integers in [-10000, +10000])
              </label>
              <input
                id="shocks-input"
                type="text"
                value={shocksText}
                onChange={(e) => handleShocksChange(e.target.value)}
                placeholder="-200, -100, -50, 0, 50, 100, 200"
                aria-invalid={Boolean(shocksError)}
                className={`w-full px-3 py-1.5 text-[13px] rounded border bg-white font-mono-code ${
                  shocksError ? "border-[#9f3524] bg-[#fdf5f3]" : "border-[#cfc9bc]"
                }`}
              />
              {shocksError ? (
                <p role="alert" className="text-[11px] font-medium text-[#9f3524] mt-1">
                  {shocksError}
                </p>
              ) : (
                <p className="text-[11px] text-[#6f7773] mt-1">
                  Base 0 bps is automatically included for comparison. Up to 25 unique shocks.
                </p>
              )}
            </div>

            <div className="md:col-span-3 md:pt-[22px]">
              <button
                type="button"
                disabled={running || !selectedBondId || Boolean(shocksError) || Boolean(yieldError)}
                onClick={() => void runStressTest(selectedBondId, baseYieldPct, shocksText, curveRangeBps)}
                className="w-full py-2 px-4 rounded text-[13px] font-medium bg-[#1d5a47] text-white hover:bg-[#154536] disabled:opacity-50 cursor-pointer"
              >
                {running ? "Calculating..." : "Recalculate"}
              </button>
            </div>
          </div>
        </div>
      </Panel>

      {result && (
        <>
          <NoticeBanner
            tone="info"
            title="Inverse Price–Yield Relationship"
            message="Fixed-rate bond prices move inversely to market yields: higher discount yields lower the present value of fixed coupon and principal cash flows, while lower yields raise present value. Positive convexity bends the price-yield curve upward, so price gains from yield drops exceed price losses from equal-sized yield hikes."
          />

          {/* Duration & Convexity Summary */}
          <div className="grid grid-cols-2 lg:grid-cols-6 gap-3">
            <MetricCell
              label="Base Clean Price"
              value={formatCurrencyValue(result.base_metrics.clean_price, result.currency)}
              subtext={`At ${formatNumber(result.base_metrics.market_yield_pct, 2)}% yield`}
              accent="primary"
            />
            <MetricCell
              label="Macaulay Duration"
              value={`${formatNumber(result.base_metrics.macaulay_duration, 4)} yrs`}
              subtext="PV-weighted cash-flow horizon"
            />
            <MetricCell
              label="Modified Duration"
              value={`${formatNumber(result.base_metrics.modified_duration, 4)} yrs`}
              subtext="First-order % price sensitivity"
            />
            <MetricCell
              label="Convexity"
              value={formatNumber(result.base_metrics.convexity, 4)}
              subtext="Second-order curvature term"
            />
            <MetricCell
              label="DV01 (1 bp value)"
              value={formatCurrencyValue(result.base_metrics.dv01, result.currency, 4)}
              subtext="Approx. dirty price move per 1 bp"
            />
            <MetricCell
              label="Yield Elasticity (ε_y)"
              value={formatNumber(result.base_metrics.price_elasticity_of_yield_analytic, 4)}
              subtext={
                result.base_metrics.price_elasticity_of_yield_diff != null
                  ? `Num |Δ| = ${formatNumber(result.base_metrics.price_elasticity_of_yield_diff, 6)}`
                  : "−ModDur × y"
              }
            />
          </div>

          {/* Price-vs-Yield Chart */}
          <Panel
            title="Price vs. Yield Curve (Full Repricing vs. Analytical Approximations)"
            subtitle={`Plotted across ±${curveRangeBps} bps directly from the backend DCF pricing engine`}
          >
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={validCurvePoints}
                  margin={{ top: 12, right: 20, left: 8, bottom: 12 }}
                >
                  <CartesianGrid stroke="#e2dfd7" strokeDasharray="3 3" />
                  <XAxis
                    dataKey="yieldPct"
                    tickFormatter={(v) => `${Number(v).toFixed(2)}%`}
                    tick={{ fontSize: 11, fill: "#49524e" }}
                  />
                  <YAxis
                    domain={["auto", "auto"]}
                    tickFormatter={(v) => formatNumber(v, 0)}
                    tick={{ fontSize: 11, fill: "#49524e" }}
                    width={68}
                  />
                  <Tooltip
                    formatter={(val, name) => [
                      formatCurrencyValue(Number(val), result.currency),
                      String(name),
                    ]}
                    labelFormatter={(lbl) => `Scenario Yield: ${Number(lbl).toFixed(2)}%`}
                    contentStyle={{
                      backgroundColor: "#ffffff",
                      border: "1px solid #cfc9bc",
                      borderRadius: "4px",
                      fontSize: "12px",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  {baseYieldNum !== null && (
                    <ReferenceLine
                      x={baseYieldNum}
                      stroke="#865913"
                      strokeDasharray="4 4"
                      label={{ value: "Base", position: "top", fill: "#865913", fontSize: 11 }}
                    />
                  )}
                  <Line
                    type="monotone"
                    dataKey="cleanPrice"
                    name="Full DCF Repricing"
                    stroke="#1d5a47"
                    strokeWidth={2.5}
                    dot={{ r: 3, fill: "#1d5a47" }}
                  />
                  <Line
                    type="monotone"
                    dataKey="convexityEst"
                    name="Duration + Convexity Approx."
                    stroke="#865913"
                    strokeWidth={1.75}
                    strokeDasharray="5 3"
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="durationEst"
                    name="Linear Duration Approx."
                    stroke="#9f3524"
                    strokeWidth={1.5}
                    strokeDasharray="2 3"
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Panel>

          {/* Scenario Comparison Table */}
          <Panel
            title="Stress Scenario Comparison"
            subtitle="Full DCF repricing vs. Taylor approximations; approximation errors report (Approx. − Full Repricing)"
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="border-b border-[#cfc9bc] bg-[#faf9f6] text-[#49524e]">
                    <th className="py-2 px-2.5 font-medium">Scenario</th>
                    <th className="py-2 px-2.5 font-medium text-right">Yield</th>
                    <th className="py-2 px-2.5 font-medium text-right">Clean Price</th>
                    <th className="py-2 px-2.5 font-medium text-right">Dirty Price</th>
                    <th className="py-2 px-2.5 font-medium text-right">Actual Change</th>
                    <th className="py-2 px-2.5 font-medium text-right">Duration Est.</th>
                    <th className="py-2 px-2.5 font-medium text-right">Dur.+Conv. Est.</th>
                    <th className="py-2 px-2.5 font-medium text-right">Duration Error</th>
                    <th className="py-2 px-2.5 font-medium text-right">Dur.+Conv. Error</th>
                    <th className="py-2 px-2.5 font-medium">Method / Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#e2dfd7] tabular-nums">
                  {result.scenarios.map((s) => {
                    const isBase = s.shock_bps === 0;
                    return (
                      <tr
                        key={`${s.shock_bps}-${s.label}`}
                        className={isBase ? "bg-[#eaf2ee]/50 font-medium" : "hover:bg-[#faf9f6]"}
                      >
                        <td className="py-1.5 px-2.5">
                          {s.label}
                          {isBase && (
                            <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded bg-[#1d5a47] text-white">
                              BASE
                            </span>
                          )}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">
                          {s.scenario_yield_pct !== null ? `${formatNumber(s.scenario_yield_pct, 2)}%` : "—"}
                        </td>
                        {s.is_valid ? (
                          <>
                            <td className="py-1.5 px-2.5 text-right">
                              {formatCurrencyValue(s.clean_price, result.currency)}
                            </td>
                            <td className="py-1.5 px-2.5 text-right">
                              {formatCurrencyValue(s.dirty_price, result.currency)}
                            </td>
                            <td
                              className={`py-1.5 px-2.5 text-right ${
                                Number(s.price_change_currency) < 0
                                  ? "text-[#9f3524]"
                                  : Number(s.price_change_currency) > 0
                                    ? "text-[#1d5a47]"
                                    : ""
                              }`}
                            >
                              {formatCurrencyValue(s.price_change_currency, result.currency)} (
                              {formatNumber(s.price_change_pct, 2)}%)
                            </td>
                            <td className="py-1.5 px-2.5 text-right text-[#49524e]">
                              {formatCurrencyValue(s.duration_estimated_price, result.currency)}
                            </td>
                            <td className="py-1.5 px-2.5 text-right text-[#49524e]">
                              {formatCurrencyValue(s.convexity_estimated_price, result.currency)}
                            </td>
                            <td className="py-1.5 px-2.5 text-right text-[#9f3524]">
                              {formatSignedCurrencyError(s.duration_approx_error_currency, result.currency)}
                            </td>
                            <td className="py-1.5 px-2.5 text-right font-medium text-[#154536]">
                              {formatSignedCurrencyError(s.convexity_approx_error_currency, result.currency)}
                            </td>
                            <td className="py-1.5 px-2.5">
                              <span className="text-[11px] px-2 py-0.5 rounded bg-[#f1eee6] border border-[#cfc9bc]">
                                Full DCF Repricing
                              </span>
                            </td>
                          </>
                        ) : (
                          <td colSpan={8} className="py-1.5 px-2.5 text-[#9f3524]">
                            {s.error_message}
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Panel>

          {/* Analytical Concepts Explanation */}
          <Panel
            title="Understanding Duration, Convexity & Full Repricing"
            subtitle="Why first-order duration approximations diverge on large yield shocks"
          >
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 text-[12px] text-[#49524e]">
              <div className="border border-[#e2dfd7] rounded p-3 bg-[#faf9f6]">
                <div className="font-semibold text-[#171a19] mb-1">Macaulay Duration</div>
                <p>
                  Present-value weighted average time (in years) until the bond&apos;s cash flows are received.
                </p>
              </div>
              <div className="border border-[#e2dfd7] rounded p-3 bg-[#faf9f6]">
                <div className="font-semibold text-[#171a19] mb-1">Modified Duration</div>
                <p>
                  Linear tangent slope of price vs. yield: accurate only for small yield shifts; underpredicts price gains and overpredicts losses for large shocks.
                </p>
              </div>
              <div className="border border-[#e2dfd7] rounded p-3 bg-[#faf9f6]">
                <div className="font-semibold text-[#171a19] mb-1">Convexity</div>
                <p>
                  Second-order curvature adjustment capturing how duration itself changes as yields move, tightening large-shock estimates.
                </p>
              </div>
              <div className="border border-[#e2dfd7] rounded p-3 bg-[#faf9f6]">
                <div className="font-semibold text-[#171a19] mb-1">Full Repricing</div>
                <p>
                  Re-evaluates every future cash flow directly at the shocked discount rate — exact under the configured discounting model.
                </p>
              </div>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}
