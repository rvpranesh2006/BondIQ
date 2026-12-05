import React, { useCallback, useEffect, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiClientError, bondiqApi } from "../services/api";
import type { BondRecord, DemandScenarioResponse } from "../types/bondiq";
import { formatCurrencyValue, formatNumber } from "../utils/format";
import {
  LoadingBlock,
  MetricCell,
  NoticeBanner,
  Panel,
  ProvenanceBadge,
} from "../components/StatusPrimitives";

const QUICK_SHOCKS_BPS = [-200, -100, -50, 50, 100, 200];

export function DemandAnalysisPage() {
  const [bonds, setBonds] = useState<BondRecord[]>([]);
  const [selectedBondId, setSelectedBondId] = useState<string>("");
  const [baseYieldPct, setBaseYieldPct] = useState<string>("10.00");
  const [yieldShockBps, setYieldShockBps] = useState<string>("100");
  const [loadingBondPrice, setLoadingBondPrice] = useState(false);

  const [scenarioLabel, setScenarioLabel] = useState("6% Discount Price Sensitivity");
  const [referencePrice, setReferencePrice] = useState("100");
  const [referenceDemand, setReferenceDemand] = useState("10000");
  const [elasticity, setElasticity] = useState("-1.4");
  const [scenarioPrice, setScenarioPrice] = useState("94");

  const [result, setResult] = useState<DemandScenarioResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [evaluating, setEvaluating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const evaluateManualPrices = useCallback(
    async (
      bondId: string,
      yieldPctStr: string,
      p0: string,
      q0: string,
      eps: string,
      p: string,
      label: string
    ) => {
      const p0Num = Number(p0);
      const pNum = Number(p);
      const q0Num = Number(q0);
      const epsNum = Number(eps);
      if (!Number.isFinite(p0Num) || p0Num <= 0) {
        setError("Reference price (P₀) must be strictly positive.");
        return;
      }
      if (!Number.isFinite(pNum) || pNum <= 0) {
        setError("Adjusted scenario price (P) must be strictly positive.");
        return;
      }
      if (!Number.isFinite(q0Num) || q0Num <= 0) {
        setError("Reference demand (Q₀) must be strictly positive.");
        return;
      }
      if (!Number.isFinite(epsNum) || epsNum < -20 || epsNum > 10) {
        setError("Elasticity coefficient (ε) must be between -20 and +10.");
        return;
      }
      const yNum = Number(yieldPctStr);
      const validBaseY =
        bondId && yieldPctStr.trim() && Number.isFinite(yNum) && yNum >= 0 && yNum <= 100
          ? (yNum / 100).toFixed(8)
          : undefined;

      setEvaluating(true);
      setError(null);
      try {
        const res = await bondiqApi.evaluateDemandScenario({
          ...(bondId ? { bond_id: bondId } : {}),
          ...(validBaseY ? { base_yield: validBaseY } : {}),
          reference_price: p0,
          reference_demand: q0,
          elasticity: eps,
          scenario_price: p,
          scenario_label: label.trim() || "Configured Scenario",
          curve_steps: 13,
        });
        setResult(res);
      } catch (err) {
        if (err instanceof ApiClientError) {
          setError(err.message);
        } else {
          setError("Failed to compute demand scenario.");
        }
      } finally {
        setEvaluating(false);
        setLoading(false);
      }
    },
    []
  );

  const evaluateViaYieldShock = useCallback(
    async (
      bondId: string,
      yieldPctStr: string,
      shockBpsStr: string,
      q0: string,
      eps: string,
      label: string
    ) => {
      if (!bondId) {
        setError("Select a bond instrument to derive scenario price via DCF repricing.");
        return;
      }
      const yNum = Number(yieldPctStr);
      if (!Number.isFinite(yNum) || yNum < 0 || yNum > 100) {
        setError("Base market yield must be between 0.00% and 100.00%.");
        return;
      }
      const shockNum = Number(shockBpsStr.trim());
      if (!shockBpsStr.trim() || !Number.isInteger(shockNum) || shockNum < -5000 || shockNum > 5000) {
        setError("Yield shock must be an integer in basis points between -5000 and +5000.");
        return;
      }
      const q0Num = Number(q0);
      if (!Number.isFinite(q0Num) || q0Num <= 0) {
        setError("Reference demand (Q₀) must be strictly positive.");
        return;
      }
      const epsNum = Number(eps);
      if (!Number.isFinite(epsNum) || epsNum < -20 || epsNum > 10) {
        setError("Elasticity coefficient (ε) must be between -20 and +10.");
        return;
      }

      setEvaluating(true);
      setError(null);
      try {
        const res = await bondiqApi.evaluateDemandScenario({
          bond_id: bondId,
          base_yield: (yNum / 100).toFixed(8),
          yield_shock_bps: shockNum,
          reference_demand: q0,
          elasticity: eps,
          scenario_label: label.trim() || "Configured Scenario",
          curve_steps: 13,
        });
        setResult(res);
        setReferencePrice(res.reference_price);
        setScenarioPrice(res.scenario_price);
        setScenarioLabel(res.scenario_label);
      } catch (err) {
        if (err instanceof ApiClientError) {
          setError(err.message);
        } else {
          setError("Failed to compute engine-linked demand scenario.");
        }
      } finally {
        setEvaluating(false);
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    let active = true;
    bondiqApi
      .listBonds()
      .then((bondsRes) => {
        if (!active) return;
        setBonds(bondsRes.items);
        const initial =
          bondsRes.items.find((b) => b.bond_id === "BIQ-WORKED-2031") ?? bondsRes.items[0];
        if (!initial) {
          void evaluateManualPrices("", "8.00", "100", "10000", "-1.4", "94", "6% Discount Price Sensitivity");
          return;
        }
        const yPct = initial.reference_yield
          ? (Number(initial.reference_yield) * 100).toFixed(2)
          : "8.50";
        setSelectedBondId(initial.bond_id);
        setBaseYieldPct(yPct);
        void evaluateViaYieldShock(initial.bond_id, yPct, "100", "10000", "-1.4", "");
      })
      .catch(() => {
        if (active) {
          setError("Failed to load bonds for demand simulation.");
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [evaluateManualPrices, evaluateViaYieldShock]);

  const handleLoadBondPrice = async () => {
    const bond = bonds.find((b) => b.bond_id === selectedBondId);
    if (!bond) return;
    setLoadingBondPrice(true);
    setError(null);
    try {
      const yPct = bond.reference_yield
        ? (Number(bond.reference_yield) * 100).toFixed(2)
        : baseYieldPct;
      setBaseYieldPct(yPct);
      const yld = (Number(yPct) / 100).toFixed(8);
      const priced = await bondiqApi.calculatePricing({
        bond_id: bond.bond_id,
        market_yield: yld,
        persist_log: false,
      });
      const p0 = priced.clean_price;
      const pScenario = (Number(p0) * 0.96).toFixed(2);
      const nextLabel = `${bond.bond_id} (−4% Price Sensitivity)`;
      setReferencePrice(p0);
      setScenarioPrice(pScenario);
      setScenarioLabel(nextLabel);
      await evaluateManualPrices(
        bond.bond_id,
        yPct,
        p0,
        referenceDemand,
        elasticity,
        pScenario,
        nextLabel
      );
    } catch {
      setError("Failed to price selected bond for reference input.");
    } finally {
      setLoadingBondPrice(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void evaluateManualPrices(
      selectedBondId,
      baseYieldPct,
      referencePrice,
      referenceDemand,
      elasticity,
      scenarioPrice,
      scenarioLabel
    );
  };

  if (loading && !result) return <LoadingBlock label="Evaluating Demand Elasticity Model..." />;

  const chartData = (result?.sensitivity_curve ?? []).map((pt) => ({
    price: Number(pt.scenario_price),
    demand: Number(pt.estimated_demand),
    demandChangePct: Number(pt.demand_change_pct),
  }));

  const refPriceNum = Number(referencePrice);
  const minSlider = Number.isFinite(refPriceNum) && refPriceNum > 0 ? refPriceNum * 0.75 : 50;
  const maxSlider = Number.isFinite(refPriceNum) && refPriceNum > 0 ? refPriceNum * 1.25 : 150;
  const sliderStep = refPriceNum > 500 ? 10 : 0.5;
  const currency = result?.currency ?? "INR";

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#e2dfd7] pb-3.5">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[#171a19]">
            Price Elasticity of Demand Analysis
          </h1>
          <p className="text-[13px] text-[#49524e] mt-0.5">
            Configurable constant-elasticity demand sensitivity simulator: Q = Q₀ × (P / P₀)^ε, linked to engine DCF repricing and yield elasticity ε_y.
          </p>
        </div>
        <ProvenanceBadge sourceType="manual_demo" />
      </div>

      <NoticeBanner
        tone="warning"
        title="Modelled/Synthetic Demand — This is an illustrative demand model, not observed market demand."
        message={
          result?.model_disclaimer ??
          "Modelled/Synthetic Demand — This is an illustrative demand model, not observed market demand."
        }
      />

      {error && <NoticeBanner tone="error" title="Input Validation Error" message={error} />}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <Panel
          className="lg:col-span-4"
          title="Instrument Link & Elasticity Parameters"
          subtitle="Load a bond's clean price, derive scenario price via yield shock, or adjust P₀/P directly"
        >
          <div className="space-y-3.5">
            {bonds.length > 0 && (
              <div className="border border-[#e2dfd7] rounded bg-[#faf9f6] p-3 space-y-2.5">
                <label htmlFor="demand-bond-select" className="block text-[11px] font-medium text-[#49524e]">
                  Bond Instrument &amp; Reference Price
                </label>
                <div className="flex gap-2">
                  <select
                    id="demand-bond-select"
                    value={selectedBondId}
                    onChange={(e) => {
                      const nextId = e.target.value;
                      setSelectedBondId(nextId);
                      const found = bonds.find((b) => b.bond_id === nextId);
                      if (found?.reference_yield) {
                        setBaseYieldPct((Number(found.reference_yield) * 100).toFixed(2));
                      }
                    }}
                    className="flex-1 min-w-0 px-2 py-1 text-[12px] rounded border border-[#cfc9bc] bg-white"
                  >
                    {bonds.map((b) => (
                      <option key={b.bond_id} value={b.bond_id}>
                        {b.bond_id} — {b.name}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={loadingBondPrice}
                    onClick={() => void handleLoadBondPrice()}
                    className="px-2.5 py-1 rounded text-[11px] font-medium border border-[#1d5a47] bg-[#eaf2ee] text-[#154536] hover:bg-[#dceae3] disabled:opacity-50 cursor-pointer shrink-0"
                  >
                    {loadingBondPrice ? "Loading..." : "Load Price"}
                  </button>
                </div>

                <div className="pt-2 border-t border-[#e2dfd7] space-y-2">
                  <div className="text-[11px] font-medium text-[#49524e]">
                    Or derive P₀ &amp; P from Full DCF Repricing
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label htmlFor="demand-base-yield" className="block text-[10px] text-[#6f7773] mb-0.5">
                        Base Yield (%)
                      </label>
                      <input
                        id="demand-base-yield"
                        type="number"
                        step="0.01"
                        min="0"
                        max="100"
                        value={baseYieldPct}
                        onChange={(e) => setBaseYieldPct(e.target.value)}
                        className="w-full px-2 py-1 text-[12px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                      />
                    </div>
                    <div>
                      <label htmlFor="demand-shock-bps" className="block text-[10px] text-[#6f7773] mb-0.5">
                        Yield Shock (bps)
                      </label>
                      <input
                        id="demand-shock-bps"
                        type="number"
                        step="5"
                        min="-5000"
                        max="5000"
                        value={yieldShockBps}
                        onChange={(e) => setYieldShockBps(e.target.value)}
                        className="w-full px-2 py-1 text-[12px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                      />
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {QUICK_SHOCKS_BPS.map((bps) => (
                      <button
                        key={bps}
                        type="button"
                        onClick={() => {
                          const val = String(bps);
                          setYieldShockBps(val);
                          void evaluateViaYieldShock(
                            selectedBondId,
                            baseYieldPct,
                            val,
                            referenceDemand,
                            elasticity,
                            ""
                          );
                        }}
                        className="px-1.5 py-0.5 text-[10px] rounded border border-[#cfc9bc] bg-white hover:bg-[#f1eee6] cursor-pointer tabular-nums"
                      >
                        {bps > 0 ? `+${bps}` : bps} bps
                      </button>
                    ))}
                    <button
                      type="button"
                      disabled={evaluating}
                      onClick={() =>
                        void evaluateViaYieldShock(
                          selectedBondId,
                          baseYieldPct,
                          yieldShockBps,
                          referenceDemand,
                          elasticity,
                          ""
                        )
                      }
                      className="ml-auto px-2 py-0.5 rounded text-[10px] font-medium bg-[#1d5a47] text-white hover:bg-[#154536] cursor-pointer"
                    >
                      Reprice P
                    </button>
                  </div>
                </div>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-3.5">
              <div>
                <label htmlFor="demand-label" className="block text-[12px] font-medium text-[#49524e] mb-1">
                  Scenario Label
                </label>
                <input
                  id="demand-label"
                  type="text"
                  value={scenarioLabel}
                  onChange={(e) => setScenarioLabel(e.target.value)}
                  className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="ref-price" className="block text-[12px] font-medium text-[#49524e] mb-1">
                    Reference Price (P₀)
                  </label>
                  <input
                    id="ref-price"
                    type="number"
                    step="any"
                    value={referencePrice}
                    onChange={(e) => setReferencePrice(e.target.value)}
                    className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                  />
                </div>

                <div>
                  <label htmlFor="ref-demand" className="block text-[12px] font-medium text-[#49524e] mb-1">
                    Reference Demand (Q₀)
                  </label>
                  <input
                    id="ref-demand"
                    type="number"
                    step="any"
                    value={referenceDemand}
                    onChange={(e) => setReferenceDemand(e.target.value)}
                    className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                  />
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between gap-2 mb-1">
                  <label htmlFor="elasticity-coeff" className="block text-[12px] font-medium text-[#49524e]">
                    Elasticity Coefficient (ε)
                  </label>
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#faf2e4] text-[#865913] border border-[#e8d5b3] font-medium">
                    User Assumption
                  </span>
                </div>
                <input
                  id="elasticity-coeff"
                  type="number"
                  step="0.05"
                  value={elasticity}
                  onChange={(e) => setElasticity(e.target.value)}
                  className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                />
                <p className="text-[11px] text-[#6f7773] mt-1">
                  User-assumed demand sensitivity (not market-observed). Negative ε models inverse price-demand sensitivity.
                </p>
              </div>

              <div>
                <label htmlFor="scenario-price" className="block text-[12px] font-medium text-[#49524e] mb-1">
                  Adjusted Scenario Price (P)
                </label>
                <input
                  id="scenario-price"
                  type="number"
                  step="any"
                  value={scenarioPrice}
                  onChange={(e) => setScenarioPrice(e.target.value)}
                  className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white tabular-nums mb-1.5"
                />
                <input
                  aria-label="Scenario Price Slider"
                  type="range"
                  min={minSlider}
                  max={maxSlider}
                  step={sliderStep}
                  value={Math.min(maxSlider, Math.max(minSlider, Number(scenarioPrice) || minSlider))}
                  onChange={(e) => {
                    const val = e.target.value;
                    setScenarioPrice(val);
                    void evaluateManualPrices(
                      selectedBondId,
                      baseYieldPct,
                      referencePrice,
                      referenceDemand,
                      elasticity,
                      val,
                      scenarioLabel
                    );
                  }}
                  className="w-full bondiq-slider"
                />
              </div>

              <button
                type="submit"
                disabled={evaluating}
                className="w-full py-2 px-4 rounded text-[13px] font-medium bg-[#1d5a47] text-white hover:bg-[#154536] disabled:opacity-50 cursor-pointer"
              >
                {evaluating ? "Simulating..." : "Simulate Modelled Demand"}
              </button>
            </form>
          </div>
        </Panel>

        <div className="lg:col-span-8 space-y-4">
          {result && (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <MetricCell
                  label="Reference Demand (Q₀)"
                  value={formatNumber(result.reference_demand, 2)}
                  subtext={`At P₀ = ${formatNumber(result.reference_price, 2)}`}
                />
                <MetricCell
                  label="Estimated Demand (Modelled)"
                  value={formatNumber(result.estimated_demand, 2)}
                  subtext={`At P = ${formatNumber(result.scenario_price, 2)}`}
                  accent="primary"
                />
                <MetricCell
                  label="Demand Change (%)"
                  value={`${Number(result.demand_change_pct) >= 0 ? "+" : ""}${formatNumber(result.demand_change_pct, 2)}%`}
                  subtext={`ΔQ = ${formatNumber(result.demand_change, 2)} units`}
                  accent={Number(result.demand_change_pct) >= 0 ? "primary" : "danger"}
                />
                <MetricCell
                  label="Price Elasticity (ε)"
                  value={formatNumber(result.elasticity, 2)}
                  subtext={`Price shift ${formatNumber(result.price_change_pct, 2)}%`}
                  accent="amber"
                />
              </div>

              {result.price_elasticity_of_yield_analytic != null && (
                <Panel
                  title="Engine Price Elasticity of Yield (ε_y) & Derivation Method"
                  subtitle={`Analytic ε_y = (dP/P)/(dy/y) = −ModifiedDuration × y cross-checked via finite-difference repricing (${result.bond_id ?? "Bond"})`}
                >
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    <MetricCell
                      label="Analytic ε_y (−ModDur × y)"
                      value={formatNumber(result.price_elasticity_of_yield_analytic, 6)}
                      subtext={`ModDur ${formatNumber(result.modified_duration, 4)} × y ${formatNumber(result.base_yield_pct, 2)}%`}
                      accent="primary"
                    />
                    <MetricCell
                      label="Numerical Repricing ε_y"
                      value={
                        result.price_elasticity_of_yield_numerical != null
                          ? formatNumber(result.price_elasticity_of_yield_numerical, 6)
                          : "N/A (y = 0)"
                      }
                      subtext={
                        result.price_elasticity_of_yield_diff != null
                          ? `|Analytic − Num| = ${formatNumber(result.price_elasticity_of_yield_diff, 8)}`
                          : "Undefined at 0% yield"
                      }
                    />
                    <MetricCell
                      label="Price Source"
                      value={result.price_derivation_method === "full_dcf_repricing" ? "Full DCF Repricing" : "Configured P₀ / P"}
                      subtext={
                        result.yield_shock_bps != null
                          ? `Shock ${result.yield_shock_bps > 0 ? "+" : ""}${result.yield_shock_bps} bps`
                          : "Editable price inputs"
                      }
                    />
                    <MetricCell
                      label="Scenario Price (P)"
                      value={formatCurrencyValue(result.scenario_price, currency)}
                      subtext={`vs P₀ = ${formatCurrencyValue(result.reference_price, currency)}`}
                    />
                  </div>
                </Panel>
              )}

              <Panel
                title="Sensitivity Across Assumed Elasticity (ε) Values"
                subtitle="Illustrative modelled demand across multiple ε user assumptions at the current scenario price P"
              >
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-[12px]">
                    <thead>
                      <tr className="border-b border-[#cfc9bc] bg-[#faf9f6] text-[#49524e]">
                        <th className="py-2 px-2.5 font-medium">Assumed ε</th>
                        <th className="py-2 px-2.5 font-medium text-right">Modelled Demand (Q)</th>
                        <th className="py-2 px-2.5 font-medium text-right">Demand Change (ΔQ)</th>
                        <th className="py-2 px-2.5 font-medium text-right">Change (%)</th>
                        <th className="py-2 px-2.5 font-medium">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#e2dfd7] tabular-nums">
                      {result.elasticity_sensitivity_table.map((row) => (
                        <tr
                          key={row.elasticity}
                          className={row.is_user_selected ? "bg-[#eaf2ee]/70 font-medium" : "hover:bg-[#faf9f6]"}
                        >
                          <td className="py-1.5 px-2.5 font-mono-code">
                            {formatNumber(row.elasticity, 2)}
                            {row.is_user_selected && (
                              <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-[#1d5a47] text-white">
                                Selected Assumption
                              </span>
                            )}
                          </td>
                          <td className="py-1.5 px-2.5 text-right">{formatNumber(row.estimated_demand, 2)}</td>
                          <td
                            className={`py-1.5 px-2.5 text-right ${
                              Number(row.demand_change) >= 0 ? "text-[#1d5a47]" : "text-[#9f3524]"
                            }`}
                          >
                            {Number(row.demand_change) >= 0 ? "+" : ""}
                            {formatNumber(row.demand_change, 2)}
                          </td>
                          <td
                            className={`py-1.5 px-2.5 text-right ${
                              Number(row.demand_change_pct) >= 0 ? "text-[#1d5a47]" : "text-[#9f3524]"
                            }`}
                          >
                            {Number(row.demand_change_pct) >= 0 ? "+" : ""}
                            {formatNumber(row.demand_change_pct, 2)}%
                          </td>
                          <td className="py-1.5 px-2.5">
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#faf2e4] text-[#865913] border border-[#e8d5b3]">
                              Modelled Assumption
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Panel>

              <Panel
                title="Modelled Demand Sensitivity Curve"
                subtitle={`Simulated demand response across ±15% price variation around P₀ (${result.scenario_label})`}
              >
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart
                      data={chartData}
                      margin={{ top: 12, right: 20, left: 8, bottom: 12 }}
                    >
                      <CartesianGrid stroke="#e2dfd7" strokeDasharray="3 3" />
                      <XAxis
                        dataKey="price"
                        tickFormatter={(v) => formatNumber(v, 1)}
                        tick={{ fontSize: 11, fill: "#49524e" }}
                      />
                      <YAxis
                        domain={["auto", "auto"]}
                        tickFormatter={(v) => formatNumber(v, 0)}
                        tick={{ fontSize: 11, fill: "#49524e" }}
                        width={68}
                      />
                      <Tooltip
                        formatter={(val) => [formatNumber(Number(val), 2), "Modelled Demand"]}
                        labelFormatter={(lbl) => `Scenario Price: ${formatNumber(Number(lbl), 2)}`}
                        contentStyle={{
                          backgroundColor: "#ffffff",
                          border: "1px solid #cfc9bc",
                          borderRadius: "4px",
                          fontSize: "12px",
                        }}
                      />
                      <ReferenceLine
                        x={Number(result.reference_price)}
                        stroke="#6f7773"
                        strokeDasharray="3 3"
                        label={{ value: "P₀", position: "top", fill: "#6f7773", fontSize: 11 }}
                      />
                      <ReferenceLine
                        x={Number(result.scenario_price)}
                        stroke="#1d5a47"
                        strokeDasharray="4 4"
                        label={{ value: "Scenario P", position: "top", fill: "#1d5a47", fontSize: 11 }}
                      />
                      <Line
                        type="monotone"
                        dataKey="demand"
                        stroke="#1d5a47"
                        strokeWidth={2.25}
                        dot={{ r: 3, fill: "#1d5a47" }}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </Panel>

              <Panel title="Model Explanation & Limitations">
                <div className="space-y-2 text-[12px] text-[#49524e]">
                  <p>
                    <strong>How price changes affect estimated demand:</strong> Under{" "}
                    <span className="font-mono-code">Q = Q₀ × (P / P₀)^ε</span> with user-assumed{" "}
                    <span className="font-mono-code">ε = {formatNumber(result.elasticity, 2)}</span>, moving price from{" "}
                    <span className="tabular-nums">{formatNumber(result.reference_price, 2)}</span> to{" "}
                    <span className="tabular-nums">{formatNumber(result.scenario_price, 2)}</span> (
                    <span className="tabular-nums">{formatNumber(result.price_change_pct, 2)}%</span>) shifts modelled demand by{" "}
                    <span className="tabular-nums font-medium text-[#171a19]">
                      {formatNumber(result.demand_change_pct, 2)}%
                    </span>{" "}
                    to <span className="tabular-nums font-medium text-[#1d5a47]">{formatNumber(result.estimated_demand, 2)}</span> units.
                  </p>
                  <ul className="space-y-1 list-disc pl-4">
                    <li>
                      <strong>Yield Elasticity (ε_y) vs. Demand Elasticity (ε):</strong> ε_y = −ModDur × y measures price sensitivity to yield changes under the DCF engine; ε is a simplified investor demand assumption.
                    </li>
                    <li>
                      Outputs represent illustrative simulated demand (labelled <span className="font-mono-code">is_modelled: true</span>), never observed investor orders or auction order-book depth.
                    </li>
                    <li>
                      Intrinsic bond valuation remains strictly governed by DCF cash-flow discounting and is never altered by demand parameters.
                    </li>
                  </ul>
                </div>
              </Panel>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
