import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowRight } from "lucide-react";
import { bondiqApi } from "../services/api";
import type {
  BondRecord,
  CalculationHistoryItem,
  Currency,
  SystemInfoResponse,
  YieldCurveResponse,
} from "../types/bondiq";
import {
  formatCurrencyValue,
  formatNumber,
  formatPctFromDecimal,
  formatTimestampShort,
} from "../utils/format";
import {
  LoadingBlock,
  MetricCell,
  NoticeBanner,
  Panel,
  ProvenanceBadge,
} from "../components/StatusPrimitives";

export function OverviewPage() {
  const navigate = useNavigate();
  const [sysInfo, setSysInfo] = useState<SystemInfoResponse | null>(null);
  const [bonds, setBonds] = useState<BondRecord[]>([]);
  const [history, setHistory] = useState<CalculationHistoryItem[]>([]);
  const [curveCurrency, setCurveCurrency] = useState<Currency>("INR");
  const [yieldCurve, setYieldCurve] = useState<YieldCurveResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([
      bondiqApi.getSystemInfo(),
      bondiqApi.listBonds(),
      bondiqApi.getCalculationHistory(12),
      bondiqApi.getYieldCurve({ currency: curveCurrency }),
    ])
      .then(([infoRes, bondsRes, histRes, curveRes]) => {
        if (!active) return;
        setSysInfo(infoRes);
        setBonds(bondsRes.items);
        setHistory(histRes.items);
        setYieldCurve(curveRes);
      })
      .catch(() => {
        if (active) setError("Failed to fetch overview telemetry from BondIQ backend.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [curveCurrency]);

  if (loading) return <LoadingBlock label="Loading Overview..." />;
  if (error || !sysInfo) {
    return (
      <NoticeBanner
        tone="error"
        title="Overview Unavailable"
        message={error ?? "Unable to load system overview."}
      />
    );
  }

  // Plot strictly curve_pillar points for the selected currency (never instrument yields)
  const curveData = (yieldCurve?.pillars ?? []).map((p) => ({
    tenor: Number(p.tenor_years),
    yieldPct: Number(p.zero_rate_pct),
    instrument: p.instrument_id,
    sourceType: p.source_type,
    sourceName: p.source_name,
  }));

  const curveHasSynthetic = Boolean(yieldCurve?.has_synthetic_data);

  // Compute portfolio/instrument summary strictly from persisted bonds
  const customBondsCount = bonds.filter((b) => !b.is_synthetic).length;
  const syntheticBondsCount = bonds.filter((b) => b.is_synthetic).length;
  const currencyCounts = bonds.reduce<Record<string, number>>((acc, b) => {
    acc[b.currency] = (acc[b.currency] ?? 0) + 1;
    return acc;
  }, {});
  const currencySummary =
    Object.entries(currencyCounts)
      .map(([ccy, cnt]) => `${ccy}: ${cnt}`)
      .join(" • ") || "None";

  // Recently used instruments derived strictly from persisted calculation history
  const recentBondIds = Array.from(new Set(history.map((h) => h.bond_id)));
  const recentBonds = recentBondIds
    .map((id) => bonds.find((b) => b.bond_id === id))
    .filter((b): b is BondRecord => Boolean(b))
    .slice(0, 5);

  const latestValuation = history[0] ?? null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#e2dfd7] pb-3.5">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[#171a19]">
            Workspace Overview
          </h1>
          <p className="text-[13px] text-[#49524e] mt-0.5">
            Real-time instrument summary, recent valuations, and market-data telemetry from local SQLite persistence.
          </p>
        </div>
        <button
          type="button"
          onClick={() => navigate("/")}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-[12px] font-medium bg-[#1d5a47] text-white hover:bg-[#154536] cursor-pointer"
        >
          Open Pricing Workbench
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Real Dataset, Valuation & Engine Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <MetricCell
          label="Total Instruments"
          value={String(sysInfo.bonds_count)}
          subtext={`${customBondsCount} user-created • ${syntheticBondsCount} synthetic`}
        />
        <MetricCell
          label="Last Valuation"
          value={
            latestValuation
              ? formatCurrencyValue(latestValuation.clean_price, latestValuation.currency)
              : "No runs yet"
          }
          subtext={
            latestValuation
              ? `${latestValuation.bond_id} @ ${formatPctFromDecimal(latestValuation.market_yield, 2)}`
              : "Calculate a bond price in Workbench"
          }
          accent="primary"
        />
        <MetricCell
          label="Latest Calculation Timestamp"
          value={
            sysInfo.latest_calculation_at
              ? formatTimestampShort(sysInfo.latest_calculation_at)
              : "None"
          }
          subtext={`${sysInfo.successful_calculations_count} total logged calculation(s)`}
        />
        <MetricCell
          label="Pricing Engine Status"
          value="Healthy (Decimal DCF)"
          subtext={`Engine v${sysInfo.engine_version} • ${sysInfo.market_yields_count} market yields`}
          accent="primary"
        />
      </div>

      {/* Portfolio Summary & Recently Used Instruments */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <Panel
          className="lg:col-span-5"
          title="Portfolio / Instrument Summary"
          subtitle={`Breakdown across ${currencySummary}`}
        >
          {bonds.length === 0 ? (
            <div className="py-6 text-center text-[13px] text-[#6f7773]">
              No instruments persisted in database.
            </div>
          ) : (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-2.5 text-[12px]">
                <div className="border border-[#e2dfd7] rounded p-2.5 bg-[#faf9f6]">
                  <div className="text-[#6f7773]">User / Custom Bonds</div>
                  <div className="text-[16px] font-semibold tabular-nums text-[#1d5a47]">
                    {customBondsCount}
                  </div>
                </div>
                <div className="border border-[#e2dfd7] rounded p-2.5 bg-[#faf9f6]">
                  <div className="text-[#6f7773]">Synthetic Demo Bonds</div>
                  <div className="text-[16px] font-semibold tabular-nums text-[#865913]">
                    {syntheticBondsCount}
                  </div>
                </div>
              </div>

              <div>
                <h3 className="text-[12px] font-semibold text-[#49524e] mb-1.5">
                  Recently Used Instruments
                </h3>
                {recentBonds.length === 0 ? (
                  <p className="text-[12px] text-[#6f7773]">
                    No recent pricing runs yet. Calculate a bond price to track recently used instruments.
                  </p>
                ) : (
                  <div className="divide-y divide-[#e2dfd7] border border-[#e2dfd7] rounded">
                    {recentBonds.map((rb) => (
                      <button
                        key={rb.bond_id}
                        type="button"
                        onClick={() => navigate(`/?bondId=${encodeURIComponent(rb.bond_id)}`)}
                        className="w-full text-left px-3 py-2 hover:bg-[#eaf2ee]/40 flex items-center justify-between text-[12px] cursor-pointer"
                      >
                        <div>
                          <div className="font-mono-code font-medium text-[#1d5a47]">
                            {rb.bond_id}
                          </div>
                          <div className="text-[#49524e] text-[11px]">{rb.name}</div>
                        </div>
                        <span className="tabular-nums text-[#6f7773]">
                          {formatNumber(rb.coupon_rate_pct, 2)}% • {rb.currency}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </Panel>

        {/* Price / Yield Curve Visualization (Curve Pillars Only) */}
        <Panel
          className="lg:col-span-7"
          title={`${curveCurrency} Term-Structure Yield Curve (Curve Pillars Only)`}
          subtitle="Excludes instrument-specific bond quotes so curve shape stays clean"
          actions={
            <div className="flex items-center gap-2">
              <select
                aria-label="Overview curve currency"
                value={curveCurrency}
                onChange={(e) => setCurveCurrency(e.target.value as Currency)}
                className="px-2 py-1 text-[12px] rounded border border-[#cfc9bc] bg-white"
              >
                {(["INR", "USD", "EUR", "GBP", "JPY", "SGD"] as Currency[]).map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
              {curveHasSynthetic ? (
                <ProvenanceBadge sourceType="synthetic_demo" />
              ) : curveData.length > 0 ? (
                <ProvenanceBadge sourceType="external_imported" />
              ) : null}
            </div>
          }
        >
          {curveData.length === 0 ? (
            <div className="py-12 text-center text-[13px] text-[#6f7773]">
              No tenor yield observations available in local database. Import a CSV on the Market Data screen.
            </div>
          ) : (
            <div className="space-y-3">
              {curveHasSynthetic && (
                <NoticeBanner
                  tone="warning"
                  message="Curve includes synthetic demo sample yields (not official FBIL or live market quotes)."
                />
              )}
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart
                    data={curveData}
                    margin={{ top: 10, right: 16, left: 0, bottom: 8 }}
                  >
                    <CartesianGrid stroke="#e2dfd7" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="tenor"
                      tickFormatter={(v) => `${v}Y`}
                      tick={{ fontSize: 11, fill: "#49524e" }}
                    />
                    <YAxis
                      domain={["auto", "auto"]}
                      tickFormatter={(v) => `${Number(v).toFixed(2)}%`}
                      tick={{ fontSize: 11, fill: "#49524e" }}
                      width={52}
                    />
                    <Tooltip
                      formatter={(val) => [`${Number(val).toFixed(4)}%`, "Yield"]}
                      labelFormatter={(label) => `Tenor: ${label} Years`}
                      contentStyle={{
                        backgroundColor: "#ffffff",
                        border: "1px solid #cfc9bc",
                        borderRadius: "4px",
                        fontSize: "12px",
                      }}
                    />
                    <Line
                      type="monotone"
                      dataKey="yieldPct"
                      stroke="#1d5a47"
                      strokeWidth={2}
                      dot={{ r: 3.5, fill: "#1d5a47" }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </Panel>
      </div>

      {/* Available Bonds Directory */}
      <Panel
        title="All Persisted Instruments"
        subtitle="Click any instrument row to open and price it in the Bond Pricing Workbench"
      >
        <div className="overflow-x-auto max-h-72">
          <table className="w-full text-left border-collapse text-[12px]">
            <thead>
              <tr className="border-b border-[#cfc9bc] bg-[#faf9f6] text-[#49524e]">
                <th className="py-2 px-2.5 font-medium">Bond ID</th>
                <th className="py-2 px-2.5 font-medium">Issuer / Name</th>
                <th className="py-2 px-2.5 font-medium text-right">Face Value</th>
                <th className="py-2 px-2.5 font-medium text-right">Coupon</th>
                <th className="py-2 px-2.5 font-medium">Frequency</th>
                <th className="py-2 px-2.5 font-medium">Maturity</th>
                <th className="py-2 px-2.5 font-medium">Provenance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e2dfd7] tabular-nums">
              {bonds.map((b) => (
                <tr
                  key={b.bond_id}
                  onClick={() => navigate(`/?bondId=${encodeURIComponent(b.bond_id)}`)}
                  className="hover:bg-[#eaf2ee]/50 cursor-pointer"
                >
                  <td className="py-1.5 px-2.5 font-mono-code text-[11px] font-medium text-[#1d5a47]">
                    {b.bond_id}
                  </td>
                  <td className="py-1.5 px-2.5">
                    <div className="text-[#171a19] font-medium">{b.name}</div>
                    <div className="text-[11px] text-[#6f7773]">{b.issuer}</div>
                  </td>
                  <td className="py-1.5 px-2.5 text-right">
                    {formatCurrencyValue(b.face_value, b.currency)}
                  </td>
                  <td className="py-1.5 px-2.5 text-right">{formatNumber(b.coupon_rate_pct, 2)}%</td>
                  <td className="py-1.5 px-2.5 text-[#49524e]">{b.payment_frequency}</td>
                  <td className="py-1.5 px-2.5">{b.maturity_date}</td>
                  <td className="py-1.5 px-2.5">
                    <ProvenanceBadge sourceType={b.is_synthetic ? "synthetic_demo" : "manual_demo"} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      {/* Recent Persisted Pricing Calculations */}
      <Panel
        title="Recent Pricing Calculations"
        subtitle="Audit log of real valuations saved to SQLite"
        actions={
          <button
            type="button"
            onClick={() => navigate("/")}
            className="text-[12px] font-medium text-[#1d5a47] hover:text-[#154536] cursor-pointer"
          >
            Open Pricing Workbench →
          </button>
        }
      >
        {history.length === 0 ? (
          <div className="py-6 text-center text-[13px] text-[#6f7773]">
            No pricing calculations recorded yet. Open the Bond Pricing Workbench and calculate a bond price.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead>
                <tr className="border-b border-[#cfc9bc] bg-[#faf9f6] text-[#49524e]">
                  <th className="py-2 px-2.5 font-medium">Timestamp</th>
                  <th className="py-2 px-2.5 font-medium">Bond ID</th>
                  <th className="py-2 px-2.5 font-medium">Classification</th>
                  <th className="py-2 px-2.5 font-medium text-right">Yield</th>
                  <th className="py-2 px-2.5 font-medium text-right">Clean Price</th>
                  <th className="py-2 px-2.5 font-medium text-right">Dirty Price</th>
                  <th className="py-2 px-2.5 font-medium text-right">Accrued</th>
                  <th className="py-2 px-2.5 font-medium">Convention</th>
                  <th className="py-2 px-2.5 font-medium text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e2dfd7] tabular-nums">
                {history.map((item) => (
                  <tr key={item.calc_id} className="hover:bg-[#faf9f6]">
                    <td className="py-1.5 px-2.5 text-[#6f7773]">
                      {formatTimestampShort(item.calculated_at)}
                    </td>
                    <td className="py-1.5 px-2.5 font-mono-code text-[11px] font-medium">
                      {item.bond_id}
                    </td>
                    <td className="py-1.5 px-2.5">{item.price_classification}</td>
                    <td className="py-1.5 px-2.5 text-right">
                      {formatPctFromDecimal(item.market_yield, 2)}
                    </td>
                    <td className="py-1.5 px-2.5 text-right font-medium text-[#1d5a47]">
                      {formatCurrencyValue(item.clean_price, item.currency)}
                    </td>
                    <td className="py-1.5 px-2.5 text-right">
                      {formatCurrencyValue(item.dirty_price, item.currency)}
                    </td>
                    <td className="py-1.5 px-2.5 text-right">
                      {formatCurrencyValue(item.accrued_interest, item.currency)}
                    </td>
                    <td className="py-1.5 px-2.5 text-[#6f7773]">
                      {item.day_count_convention}
                    </td>
                    <td className="py-1.5 px-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => navigate(`/?bondId=${encodeURIComponent(item.bond_id)}`)}
                        className="text-[11px] font-medium text-[#1d5a47] hover:underline cursor-pointer"
                      >
                        Open
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
