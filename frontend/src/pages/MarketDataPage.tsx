import React, { useCallback, useEffect, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Download, Upload } from "lucide-react";
import { ApiClientError, bondiqApi } from "../services/api";
import type {
  Currency,
  CurveInterpolationMethod,
  ImportErrorItem,
  ImportHistoryItem,
  MarketDataImportResponse,
  MarketYieldItem,
  YieldCurveResponse,
} from "../types/bondiq";
import { formatNumber, formatTimestampShort } from "../utils/format";
import {
  LoadingBlock,
  NoticeBanner,
  Panel,
  ProvenanceBadge,
} from "../components/StatusPrimitives";

export function MarketDataPage() {
  const [yields, setYields] = useState<MarketYieldItem[]>([]);
  const [history, setHistory] = useState<ImportHistoryItem[]>([]);
  const [schemaFields, setSchemaFields] = useState<
    Array<{ fbil_column: string; bondiq_column: string; format_notes: string }>
  >([]);
  const [latestImportDate, setLatestImportDate] = useState<string | null>(null);
  const [sourceFilter, setSourceFilter] = useState<string>("");
  const [obsTypeFilter, setObsTypeFilter] = useState<string>("");
  const [curveCurrency, setCurveCurrency] = useState<Currency>("INR");
  const [interpMethod, setInterpMethod] = useState<CurveInterpolationMethod>("LINEAR_ZERO");
  const [yieldCurve, setYieldCurve] = useState<YieldCurveResponse | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [strictMode, setStrictMode] = useState<boolean>(false);
  const [requireKnownInstruments, setRequireKnownInstruments] = useState<boolean>(false);
  const [expandedHistoryId, setExpandedHistoryId] = useState<number | null>(null);

  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [importSummary, setImportSummary] = useState<MarketDataImportResponse | null>(null);
  const [uploadErrors, setUploadErrors] = useState<ImportErrorItem[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const refreshAll = useCallback(
    async (
      sourceTypeFilter: string,
      observationTypeFilter: string,
      currency: Currency,
      method: CurveInterpolationMethod
    ) => {
      try {
        const [mktRes, histRes, schemaRes, curveRes] = await Promise.all([
          bondiqApi.listMarketData({
            ...(sourceTypeFilter ? { source_type: sourceTypeFilter } : {}),
            ...(observationTypeFilter ? { observation_type: observationTypeFilter } : {}),
          }),
          bondiqApi.listImportHistory(),
          bondiqApi.getFbilSchema(),
          bondiqApi.getYieldCurve({ currency, method }),
        ]);
        setYields(mktRes.items);
        setLatestImportDate(mktRes.latest_import_date);
        setHistory(histRes.items);
        setSchemaFields(schemaRes.fields);
        setYieldCurve(curveRes);
      } catch {
        setErrorMsg("Unable to load market data and import history.");
      }
    },
    []
  );

  useEffect(() => {
    let active = true;
    Promise.all([
      bondiqApi.listMarketData({
        ...(sourceFilter ? { source_type: sourceFilter } : {}),
        ...(obsTypeFilter ? { observation_type: obsTypeFilter } : {}),
      }),
      bondiqApi.listImportHistory(),
      bondiqApi.getFbilSchema(),
      bondiqApi.getYieldCurve({ currency: curveCurrency, method: interpMethod }),
    ])
      .then(([mktRes, histRes, schemaRes, curveRes]) => {
        if (!active) return;
        setYields(mktRes.items);
        setLatestImportDate(mktRes.latest_import_date);
        setHistory(histRes.items);
        setSchemaFields(schemaRes.fields);
        setYieldCurve(curveRes);
      })
      .catch(() => {
        if (active) setErrorMsg("Unable to load market data and import history.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [sourceFilter, obsTypeFilter, curveCurrency, interpMethod]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setErrorMsg("Choose a .csv file to import.");
      return;
    }
    setUploading(true);
    setErrorMsg(null);
    setImportSummary(null);
    setUploadErrors([]);

    try {
      const res = await bondiqApi.importMarketDataCsv(
        selectedFile,
        strictMode,
        requireKnownInstruments
      );
      setImportSummary(res);
      setUploadErrors(res.errors);
      setSelectedFile(null);
      await refreshAll(sourceFilter, obsTypeFilter, curveCurrency, interpMethod);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
        const detailErrors = err.details?.errors;
        if (Array.isArray(detailErrors)) {
          setUploadErrors(detailErrors as ImportErrorItem[]);
        }
        await refreshAll(sourceFilter, obsTypeFilter, curveCurrency, interpMethod);
      } else {
        setErrorMsg("CSV upload failed due to network or server error.");
      }
    } finally {
      setUploading(false);
    }
  };

  if (loading) return <LoadingBlock label="Loading Market Data & Provenance..." />;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#e2dfd7] pb-3.5">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[#171a19]">
            Market Data &amp; Provenance
          </h1>
          <p className="text-[13px] text-[#49524e] mt-0.5">
            Upload market yields via validated CSV, audit import history, and inspect record-level provenance and validation status.
          </p>
        </div>
        <a
          href="/api/v1/market-data/template"
          download="bondiq_market_yields_template.csv"
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-[12px] font-medium border border-[#cfc9bc] bg-white text-[#171a19] hover:bg-[#f1eee6]"
        >
          <Download className="w-3.5 h-3.5 text-[#1d5a47]" />
          Download CSV Template
        </a>
      </div>

      <NoticeBanner
        tone="warning"
        title="Data Provenance Policy"
        message="Built-in sample yields are explicitly labelled 'Synthetic Demo Data' and are never represented as live or official market data. User-uploaded files are tracked with original filename, import timestamp, record status, and validation result under 'External / Imported'."
      />

      {errorMsg && <NoticeBanner tone="error" title="CSV Import Validation" message={errorMsg} />}

      {/* Term-Structure Curve Chart (Curve Pillars Only) */}
      <Panel
        title={`Term-Structure Yield Curve (${curveCurrency} Curve Pillars Only)`}
        subtitle="Plots validated curve_pillar points + backend-interpolated zero curve; excludes bond-specific quotes"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Curve currency selector"
              value={curveCurrency}
              onChange={(e) => setCurveCurrency(e.target.value as Currency)}
              className="px-2 py-1 text-[12px] rounded border border-[#cfc9bc] bg-white"
            >
              {(["INR", "USD", "EUR", "GBP", "JPY", "SGD"] as Currency[]).map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            <select
              aria-label="Curve interpolation method"
              value={interpMethod}
              onChange={(e) => setInterpMethod(e.target.value as CurveInterpolationMethod)}
              className="px-2 py-1 text-[12px] rounded border border-[#cfc9bc] bg-white"
            >
              <option value="LINEAR_ZERO">Linear on Zero Rates</option>
              <option value="LOG_LINEAR_DF">Log-Linear on Discount Factors</option>
            </select>
            {yieldCurve?.has_synthetic_data && <ProvenanceBadge sourceType="synthetic_demo" />}
          </div>
        }
      >
        {(yieldCurve?.interpolated_points ?? []).length === 0 ? (
          <div className="py-8 text-center text-[13px] text-[#6f7773]">
            No curve pillar observations persisted for {curveCurrency}. Upload CSV rows with observation_type=curve_pillar.
          </div>
        ) : (
          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={(yieldCurve?.interpolated_points ?? []).map((pt) => ({
                  tenor: Number(pt.tenor_years),
                  yieldPct: Number(pt.zero_rate_pct),
                  isPillar: pt.is_pillar,
                }))}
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
                  width={54}
                />
                <Tooltip
                  formatter={(val) => [`${Number(val).toFixed(4)}%`, "Zero Yield"]}
                  labelFormatter={(lbl) => `Tenor: ${lbl}Y`}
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
                  dot={{ r: 3, fill: "#1d5a47" }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </Panel>

      {importSummary && (
        <NoticeBanner
          tone={importSummary.rejected_count > 0 ? "warning" : "success"}
          title={`Import #${importSummary.import_id} (${importSummary.status})`}
          message={`Processed ${importSummary.total_rows} row(s) from '${importSummary.filename}'${
            importSummary.file_size_bytes
              ? ` (${(importSummary.file_size_bytes / 1024).toFixed(2)} KB)`
              : ""
          }: ${importSummary.accepted_count} accepted, ${importSummary.rejected_count} rejected (${importSummary.duplicate_count} duplicate).`}
          action={
            importSummary.error_report_url ? (
              <a
                href={importSummary.error_report_url}
                download
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-[12px] font-medium bg-white border border-[#cfc9bc] text-[#171a19]"
              >
                <Download className="w-3.5 h-3.5" />
                Error Report CSV
              </a>
            ) : undefined
          }
        />
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* CSV Upload Form */}
        <Panel
          className="lg:col-span-5"
          title="Import Market Yields (CSV)"
          subtitle="Validates headers, dates, numeric bounds, duplicates, and provenance"
        >
          <form onSubmit={handleUpload} className="space-y-3.5">
            <div>
              <label htmlFor="csv-file-input" className="block text-[12px] font-medium text-[#49524e] mb-1">
                CSV File (.csv, max 5 MB)
              </label>
              <input
                id="csv-file-input"
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                className="w-full text-[12px] text-[#49524e] file:mr-3 file:py-1.5 file:px-3 file:rounded file:border file:border-[#cfc9bc] file:bg-[#faf9f6] file:text-[12px] file:font-medium file:text-[#171a19] hover:file:bg-[#f1eee6]"
              />
              {selectedFile && (
                <div className="mt-1.5 text-[11px] tabular-nums flex items-center justify-between text-[#49524e] bg-[#faf9f6] border border-[#e2dfd7] rounded px-2.5 py-1">
                  <span className="font-mono-code truncate">{selectedFile.name}</span>
                  <span className={selectedFile.size > 5 * 1024 * 1024 ? "text-[#9f3524] font-semibold" : "text-[#1d5a47]"}>
                    {selectedFile.size < 1024
                      ? `${selectedFile.size} bytes`
                      : `${(selectedFile.size / 1024).toFixed(2)} KB`}{" "}
                    / 5 MB max
                  </span>
                </div>
              )}
            </div>

            <label className="flex items-start gap-2 text-[12px] text-[#49524e] cursor-pointer">
              <input
                type="checkbox"
                checked={strictMode}
                onChange={(e) => setStrictMode(e.target.checked)}
                className="mt-0.5 accent-[#1d5a47]"
              />
              <span>
                Strict atomic mode (reject entire file if any single row is malformed or duplicates existing records)
              </span>
            </label>

            <label className="flex items-start gap-2 text-[12px] text-[#49524e] cursor-pointer">
              <input
                type="checkbox"
                checked={requireKnownInstruments}
                onChange={(e) => setRequireKnownInstruments(e.target.checked)}
                className="mt-0.5 accent-[#1d5a47]"
              />
              <span>
                Reject unknown instrument references (require <span className="font-mono-code">instrument_yield</span> IDs to exist in persisted Bonds table)
              </span>
            </label>

            <button
              type="submit"
              disabled={uploading || !selectedFile}
              className="inline-flex items-center justify-center gap-1.5 w-full py-2 px-4 rounded text-[13px] font-medium bg-[#1d5a47] text-white hover:bg-[#154536] disabled:opacity-50 cursor-pointer"
            >
              <Upload className="w-4 h-4" />
              {uploading ? "Validating & Importing..." : "Validate and Import CSV"}
            </button>
          </form>

          {uploadErrors.length > 0 && (
            <div className="mt-4 border-t border-[#e2dfd7] pt-3">
              <div className="text-[12px] font-semibold text-[#9f3524] mb-2">
                Row-Level Validation Errors ({uploadErrors.length})
              </div>
              <div className="max-h-48 overflow-y-auto border border-[#e5bfb8] rounded">
                <table className="w-full text-left text-[11px] border-collapse">
                  <thead className="bg-[#faedea] text-[#7c2518]">
                    <tr>
                      <th className="py-1.5 px-2">Row</th>
                      <th className="py-1.5 px-2">Field</th>
                      <th className="py-1.5 px-2">Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#e5bfb8] bg-white">
                    {uploadErrors.map((err, idx) => (
                      <tr key={idx}>
                        <td className="py-1 px-2 font-mono-code">{err.row_number}</td>
                        <td className="py-1 px-2 font-mono-code">{err.field}</td>
                        <td className="py-1 px-2">{err.message}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </Panel>

        {/* FBIL Compatible CSV Schema Reference */}
        <Panel
          className="lg:col-span-7"
          title="FBIL-Compatible CSV Schema Specification"
          subtitle="Structured column contract for external Indian G-Sec and benchmark yield curves"
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead>
                <tr className="border-b border-[#cfc9bc] bg-[#faf9f6] text-[#49524e]">
                  <th className="py-2 px-2.5 font-medium">BondIQ CSV Column</th>
                  <th className="py-2 px-2.5 font-medium">FBIL / External Equivalent</th>
                  <th className="py-2 px-2.5 font-medium">Validation Rule</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e2dfd7]">
                {schemaFields.map((f) => (
                  <tr key={f.bondiq_column}>
                    <td className="py-1.5 px-2.5 font-mono-code text-[11px] font-medium text-[#1d5a47]">
                      {f.bondiq_column}
                    </td>
                    <td className="py-1.5 px-2.5 text-[#171a19]">{f.fbil_column}</td>
                    <td className="py-1.5 px-2.5 text-[#6f7773]">{f.format_notes}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>

      {/* Market Yield Records Table with Full Per-Record Provenance */}
      <Panel
        title={`Persisted Market Yield Observations (${yields.length})`}
        subtitle={
          latestImportDate
            ? `Last successful import: ${formatTimestampShort(latestImportDate)}`
            : "No successful imports recorded"
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter by observation type"
              value={obsTypeFilter}
              onChange={(e) => setObsTypeFilter(e.target.value)}
              className="px-2.5 py-1 text-[12px] rounded border border-[#cfc9bc] bg-white"
            >
              <option value="">All Observation Types</option>
              <option value="curve_pillar">Curve Pillars</option>
              <option value="instrument_yield">Instrument Yields</option>
            </select>
            <select
              aria-label="Filter by provenance type"
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
              className="px-2.5 py-1 text-[12px] rounded border border-[#cfc9bc] bg-white"
            >
              <option value="">All Provenance Types</option>
              <option value="external_imported">External / Imported</option>
              <option value="synthetic_demo">Synthetic Demo Data</option>
              <option value="manual_demo">Manual Demo</option>
            </select>
          </div>
        }
      >
        <div className="overflow-x-auto max-h-96">
          <table className="w-full text-left border-collapse text-[12px]">
            <thead>
              <tr className="border-b border-[#cfc9bc] bg-[#faf9f6] text-[#49524e]">
                <th className="py-2 px-2.5 font-medium">Instrument</th>
                <th className="py-2 px-2.5 font-medium">Obs. Type</th>
                <th className="py-2 px-2.5 font-medium">Obs. Date</th>
                <th className="py-2 px-2.5 font-medium text-right">Yield (%)</th>
                <th className="py-2 px-2.5 font-medium">Source Name</th>
                <th className="py-2 px-2.5 font-medium">Original File</th>
                <th className="py-2 px-2.5 font-medium">Imported At</th>
                <th className="py-2 px-2.5 font-medium">Status / Validation</th>
                <th className="py-2 px-2.5 font-medium">Provenance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e2dfd7] tabular-nums">
              {yields.map((y) => (
                <tr key={y.yield_id} className="hover:bg-[#faf9f6]">
                  <td className="py-1.5 px-2.5 font-mono-code text-[11px] font-medium">
                    {y.instrument_id}
                    {y.tenor_years && (
                      <span className="ml-1 text-[10px] text-[#6f7773]">({y.tenor_years}Y)</span>
                    )}
                  </td>
                  <td className="py-1.5 px-2.5">
                    <span
                      className={`text-[10px] px-1.5 py-0.5 rounded border ${
                        y.observation_type === "curve_pillar"
                          ? "bg-[#eaf2ee] text-[#154536] border-[#b8d3c8]"
                          : "bg-[#f1eee6] text-[#49524e] border-[#cfc9bc]"
                      }`}
                    >
                      {y.observation_type === "curve_pillar" ? "Curve Pillar" : "Instrument Yield"}
                    </span>
                  </td>
                  <td className="py-1.5 px-2.5">{y.observation_date}</td>
                  <td className="py-1.5 px-2.5 text-right font-medium text-[#1d5a47]">
                    {formatNumber(y.market_yield_pct, 4)}% ({y.currency})
                  </td>
                  <td className="py-1.5 px-2.5 text-[#49524e]">{y.source_name}</td>
                  <td className="py-1.5 px-2.5 font-mono-code text-[11px] text-[#49524e]">
                    {y.original_filename}
                  </td>
                  <td className="py-1.5 px-2.5 text-[#6f7773]">
                    {formatTimestampShort(y.imported_at)}
                  </td>
                  <td className="py-1.5 px-2.5">
                    <div className="text-[11px] font-medium text-[#171a19]">{y.record_status}</div>
                    <div className="text-[10px] text-[#6f7773]">{y.validation_result}</div>
                  </td>
                  <td className="py-1.5 px-2.5">
                    <ProvenanceBadge sourceType={y.source_type} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      {/* Import History Audit Table */}
      <Panel
        title="Import Audit History"
        subtitle="Chronological record of seeded and user-uploaded CSV imports (including rejected rows)"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-[12px]">
            <thead>
              <tr className="border-b border-[#cfc9bc] bg-[#faf9f6] text-[#49524e]">
                <th className="py-2 px-2.5 font-medium">Import ID</th>
                <th className="py-2 px-2.5 font-medium">Filename</th>
                <th className="py-2 px-2.5 font-medium">Status</th>
                <th className="py-2 px-2.5 font-medium text-right">Total</th>
                <th className="py-2 px-2.5 font-medium text-right">Accepted</th>
                <th className="py-2 px-2.5 font-medium text-right">Rejected</th>
                <th className="py-2 px-2.5 font-medium">Source</th>
                <th className="py-2 px-2.5 font-medium">Imported At</th>
                <th className="py-2 px-2.5 font-medium">Validation Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e2dfd7] tabular-nums">
              {history.map((h) => (
                <React.Fragment key={h.import_id}>
                  <tr>
                    <td className="py-1.5 px-2.5 font-mono-code">#{h.import_id}</td>
                    <td className="py-1.5 px-2.5 font-medium">{h.filename}</td>
                    <td className="py-1.5 px-2.5">{h.status}</td>
                    <td className="py-1.5 px-2.5 text-right">{h.total_rows}</td>
                    <td className="py-1.5 px-2.5 text-right text-[#1d5a47] font-medium">
                      {h.accepted_count}
                    </td>
                    <td className="py-1.5 px-2.5 text-right text-[#9f3524]">
                      {h.rejected_count}
                    </td>
                    <td className="py-1.5 px-2.5 text-[#49524e]">{h.source_name}</td>
                    <td className="py-1.5 px-2.5 text-[#6f7773]">
                      {formatTimestampShort(h.imported_at)}
                    </td>
                    <td className="py-1.5 px-2.5 space-x-2">
                      {h.has_errors ? (
                        <>
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedHistoryId(
                                expandedHistoryId === h.import_id ? null : h.import_id
                              )
                            }
                            className="text-[#9f3524] underline cursor-pointer"
                          >
                            {expandedHistoryId === h.import_id ? "Hide Rows" : `Inspect (${h.errors.length})`}
                          </button>
                          {h.error_report_url && (
                            <a
                              href={h.error_report_url}
                              download
                              className="text-[#1d5a47] underline hover:text-[#154536]"
                            >
                              Download CSV
                            </a>
                          )}
                        </>
                      ) : (
                        <span className="text-[#1d5a47]">All valid</span>
                      )}
                    </td>
                  </tr>
                  {expandedHistoryId === h.import_id && h.errors.length > 0 && (
                    <tr>
                      <td colSpan={10} className="bg-[#faedea]/50 px-4 py-2.5">
                        <div className="text-[11px] font-semibold text-[#7c2518] mb-1">
                          Rejected / Duplicate Rows for Import #{h.import_id}
                        </div>
                        <ul className="space-y-1 text-[11px] text-[#7c2518]">
                          {h.errors.map((err, idx) => (
                            <li key={idx}>
                              Row {err.row_number} ({err.raw_identifier}, field `{err.field}`): {err.message}
                            </li>
                          ))}
                        </ul>
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
