import { useCallback, useEffect, useState } from "react";
import { Play, RotateCcw } from "lucide-react";
import { bondiqApi } from "../services/api";
import type { HealthResponse, SystemInfoResponse } from "../types/bondiq";
import { formatTimestampShort } from "../utils/format";
import { ConfirmDialog } from "../components/ConfirmDialog";
import {
  LoadingBlock,
  MetricCell,
  NoticeBanner,
  Panel,
} from "../components/StatusPrimitives";

interface LegacyBenchmarkWorkload {
  sample_size: number;
  total_elapsed_sec: number;
  throughput_calc_per_sec: number;
  avg_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms?: number;
}

interface LatestBenchmarkJson {
  schema_version?: string;
  seed?: number;
  bond_count?: number;
  warmup_calls?: number;
  batch_repeats?: number;
  environment?: Record<string, unknown>;
  single_decimal?: {
    scope?: string;
    bonds_per_sec: number;
    total_elapsed_sec: number;
    avg_latency_ms: number;
    p50_latency_ms: number;
    p95_latency_ms: number;
    p99_latency_ms: number;
  };
  batch_decimal?: {
    scope?: string;
    bonds_per_sec: number;
    total_elapsed_sec: number;
    per_bond_avg_ms?: number;
  };
  batch_numpy_vectorized?: {
    scope?: string;
    bonds_per_sec: number;
    total_batch_avg_ms?: number;
    batch_p50_latency_ms: number;
    batch_p95_latency_ms: number;
    batch_p99_latency_ms: number;
    per_bond_amortized_ms: number;
  };
  numpy_matrix_kernel?: {
    scope?: string;
    bonds_per_sec: number;
    total_batch_avg_ms?: number;
    batch_p50_latency_ms: number;
    batch_p95_latency_ms: number;
    batch_p99_latency_ms: number;
    per_bond_amortized_ms?: number;
  };
  parity_check?: {
    max_clean_price_diff: string;
    max_dirty_price_diff: string;
    parity_passed: boolean;
  };
  workloads?: LegacyBenchmarkWorkload[];
}

export function SystemInfoPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [sysInfo, setSysInfo] = useState<SystemInfoResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [resetting, setResetting] = useState(false);
  const [confirmResetOpen, setConfirmResetOpen] = useState(false);
  const [runningInvariants, setRunningInvariants] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadInfo = useCallback(async () => {
    try {
      const [h, info] = await Promise.all([bondiqApi.getHealth(), bondiqApi.getSystemInfo()]);
      setHealth(h);
      setSysInfo(info);
      setError(null);
    } catch {
      setError("Failed to fetch system diagnostics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([bondiqApi.getHealth(), bondiqApi.getSystemInfo()])
      .then(([h, info]) => {
        if (!active) return;
        setHealth(h);
        setSysInfo(info);
        setError(null);
      })
      .catch(() => {
        if (active) setError("Failed to fetch system diagnostics.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleResetDemo = async () => {
    setResetting(true);
    setNotice(null);
    try {
      const res = await bondiqApi.resetDemoData();
      setConfirmResetOpen(false);
      setNotice(
        `Demo database reset cleanly (${res.bonds_seeded} sample bonds, ${res.yields_seeded} synthetic yield rows reloaded).`
      );
      await loadInfo();
    } catch {
      setConfirmResetOpen(false);
      setError("Failed to reset local demo dataset.");
    } finally {
      setResetting(false);
    }
  };

  const handleRunInvariants = async () => {
    setRunningInvariants(true);
    setNotice(null);
    try {
      const summary = await bondiqApi.runInvariantChecks();
      const status = String(summary.status ?? "unknown").toUpperCase();
      setNotice(
        `Invariant checks completed (${status}: ${String(summary.passed ?? 0)}/${String(summary.total ?? 0)} passed in ${String(summary.duration_sec ?? 0)}s). Report saved to docs/invariant_summary.json.`
      );
      await loadInfo();
    } catch {
      setError("Failed to run invariant checks on the backend.");
    } finally {
      setRunningInvariants(false);
    }
  };

  if (loading) return <LoadingBlock label="Loading System & Convention Metadata..." />;
  if (error || !sysInfo || !health) {
    return (
      <NoticeBanner
        tone="error"
        title="System Information Unavailable"
        message={error ?? "Unable to reach /api/v1/system/info."}
      />
    );
  }

  const benchmarkSummary = sysInfo.last_benchmark_summary as LatestBenchmarkJson | null;

  const testSummary = sysInfo.last_test_summary as
    | {
        status?: string;
        passed?: number;
        failed?: number;
        skipped?: number;
        total?: number;
        duration_sec?: number;
        executed_at_utc?: string;
        command?: string;
      }
    | null;

  const invariantSummary = sysInfo.last_invariant_summary as
    | {
        status?: string;
        passed?: number;
        failed?: number;
        skipped?: number;
        total?: number;
        duration_sec?: number;
        executed_at_utc?: string;
        command?: string;
        output_excerpt?: string;
      }
    | null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#e2dfd7] pb-3.5">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[#171a19]">
            Test &amp; System Information
          </h1>
          <p className="text-[13px] text-[#49524e] mt-0.5">
            Runtime API health, engine and frontend versions, supported conventions, and recorded test/benchmark runs.
          </p>
        </div>
        <button
          type="button"
          disabled={resetting}
          onClick={() => setConfirmResetOpen(true)}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-[12px] font-medium border border-[#cfc9bc] bg-white text-[#171a19] hover:bg-[#f1eee6] disabled:opacity-50 cursor-pointer"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          {resetting ? "Resetting Demo Data..." : "Reset Local Demo Data"}
        </button>
      </div>

      {notice && <NoticeBanner tone="success" message={notice} />}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <MetricCell
          label="Backend API Health"
          value={health.status.toUpperCase()}
          subtext={`DB: ${health.database_status} (${sysInfo.database_path})`}
          accent="primary"
        />
        <MetricCell
          label="Engine / Frontend Version"
          value={`v${sysInfo.engine_version} / v${sysInfo.frontend_version}`}
          subtext={`Environment: ${sysInfo.environment}`}
        />
        <MetricCell
          label="Database Records"
          value={`${sysInfo.bonds_count} Bonds`}
          subtext={`${sysInfo.market_yields_count} yields • ${sysInfo.successful_calculations_count} calcs`}
        />
        <MetricCell
          label="Supported Currencies"
          value={String(sysInfo.supported_currencies.length)}
          subtext={sysInfo.supported_currencies.join(", ")}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Panel title="Supported Day-Count Conventions">
          <div className="space-y-2.5 text-[12px]">
            {sysInfo.day_count_conventions.map((dcc) => (
              <div key={dcc.code} className="border border-[#e2dfd7] rounded p-2.5 bg-[#faf9f6]">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-[#171a19]">{dcc.label}</span>
                  <span className="font-mono-code text-[11px] text-[#1d5a47]">{dcc.code}</span>
                </div>
                <p className="text-[#49524e] mt-1">{dcc.description}</p>
              </div>
            ))}
          </div>
        </Panel>

        <Panel title="Payment Frequencies & Compounding">
          <div className="space-y-4 text-[12px]">
            <div>
              <h3 className="font-semibold text-[#49524e] mb-2">Coupon Payment Frequencies</h3>
              <div className="space-y-1.5">
                {sysInfo.payment_frequencies.map((freq) => (
                  <div
                    key={freq.code}
                    className="flex items-center justify-between border border-[#e2dfd7] rounded px-3 py-1.5 bg-[#faf9f6]"
                  >
                    <span className="font-medium">{freq.label}</span>
                    <span className="text-[#6f7773]">{freq.description}</span>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h3 className="font-semibold text-[#49524e] mb-2">Compounding / Discounting Methods</h3>
              <div className="space-y-1.5">
                {sysInfo.compounding_conventions.map((comp) => (
                  <div
                    key={comp.code}
                    className="border border-[#e2dfd7] rounded px-3 py-2 bg-[#faf9f6]"
                  >
                    <div className="font-mono-code text-[11px] font-medium text-[#1d5a47]">
                      {comp.code}
                    </div>
                    <div className="text-[#49524e] mt-0.5">{comp.description}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </Panel>
      </div>

      {/* Run Invariant Checks Panel (shows latest saved invariant & full test reports + trigger) */}
      <Panel
        title="Run invariant checks"
        subtitle="Financial mathematical invariants & edge cases (saved report in docs/invariant_summary.json)"
        actions={
          <button
            type="button"
            disabled={runningInvariants}
            onClick={() => void handleRunInvariants()}
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded text-[12px] font-medium bg-[#1d5a47] text-white hover:bg-[#154536] disabled:opacity-50 cursor-pointer"
          >
            <Play className="w-3.5 h-3.5" />
            {runningInvariants ? "Running Invariant Checks..." : "Run Invariant Checks"}
          </button>
        }
      >
        {sysInfo.last_invariant_report_present && invariantSummary ? (
          <div className="space-y-3">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-[12px]">
              <MetricCell
                label="Invariant Status"
                value={(invariantSummary.status ?? "UNKNOWN").toUpperCase()}
                accent={invariantSummary.failed === 0 ? "primary" : "danger"}
              />
              <MetricCell
                label="Invariants Passed / Total"
                value={`${invariantSummary.passed ?? 0} / ${invariantSummary.total ?? 0}`}
                subtext={`${invariantSummary.failed ?? 0} failed • ${invariantSummary.skipped ?? 0} skipped`}
              />
              <MetricCell
                label="Duration"
                value={`${invariantSummary.duration_sec ?? 0}s`}
                subtext={invariantSummary.command ?? "pytest tests/invariants"}
              />
              <MetricCell
                label="Executed At"
                value={formatTimestampShort(invariantSummary.executed_at_utc ?? null)}
                subtext="Saved report: docs/invariant_summary.json"
              />
            </div>
            {invariantSummary.output_excerpt && (
              <details className="text-[11px] border border-[#e2dfd7] rounded bg-[#faf9f6] p-2.5">
                <summary className="cursor-pointer font-medium text-[#49524e]">
                  View latest invariant check output log
                </summary>
                <pre className="mt-2 whitespace-pre-wrap font-mono-code text-[11px] text-[#171a19] overflow-x-auto max-h-56">
                  {invariantSummary.output_excerpt}
                </pre>
              </details>
            )}
          </div>
        ) : (
          <NoticeBanner
            tone="info"
            message="No saved invariant check report found yet (docs/invariant_summary.json). Click 'Run Invariant Checks' above to run pytest tests/invariants and record real verification results."
          />
        )}
      </Panel>

      {/* Latest Test Execution Status (only if actually executed & recorded) */}
      <Panel
        title="Latest Test Execution Information"
        subtitle="Reflects only actual test runs recorded to docs/test_summary.json"
      >
        {sysInfo.last_test_report_present && testSummary ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-[12px]">
            <MetricCell
              label="Test Run Status"
              value={(testSummary.status ?? "UNKNOWN").toUpperCase()}
              accent={testSummary.failed === 0 ? "primary" : "danger"}
            />
            <MetricCell
              label="Passed / Total"
              value={`${testSummary.passed ?? 0} / ${testSummary.total ?? 0}`}
              subtext={`${testSummary.failed ?? 0} failed${testSummary.skipped ? ` • ${testSummary.skipped} skipped` : ""}`}
            />
            <MetricCell
              label="Duration"
              value={`${testSummary.duration_sec ?? 0}s`}
              subtext={testSummary.command ?? "pytest"}
            />
            <MetricCell
              label="Executed At"
              value={formatTimestampShort(testSummary.executed_at_utc ?? null)}
              subtext="Recorded test run artifact"
            />
          </div>
        ) : (
          <NoticeBanner
            tone="info"
            message="No recorded test execution artifact found (docs/test_summary.json). Tests have not been logged through the test runner yet — execute 'python scripts/run_tests_report.py' to run pytest and record actual results."
          />
        )}
      </Panel>

      {/* Measured Benchmark Status (never fabricated; reads benchmarks/latest.json) */}
      <Panel
        title="Performance Benchmark Results (benchmarks/latest.json)"
        subtitle="Reports empirical single-bond and vectorized batch measurements from scripts/benchmark.py"
      >
        {sysInfo.last_benchmark_report_present && benchmarkSummary ? (
          <div className="space-y-3">
            <div className="text-[12px] text-[#49524e]">
              Host:{" "}
              <span className="font-mono-code text-[#171a19]">
                {String(benchmarkSummary.environment?.os ?? "unknown")} ({String(benchmarkSummary.environment?.cpu_count ?? "?")} CPUs) • Python{" "}
                {String(benchmarkSummary.environment?.python_version ?? "")} • NumPy{" "}
                {String(benchmarkSummary.environment?.numpy_version ?? "")} • N=
                {String(benchmarkSummary.bond_count ?? "")} (seed {String(benchmarkSummary.seed ?? "")}, warm-up {String(benchmarkSummary.warmup_calls ?? 25)}) •{" "}
                {formatTimestampShort(String(benchmarkSummary.environment?.measured_at_utc ?? ""))}
              </span>
            </div>

            {benchmarkSummary.single_decimal && benchmarkSummary.batch_numpy_vectorized ? (
              <div className="space-y-3">
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-[12px]">
                    <thead>
                      <tr className="border-b border-[#cfc9bc] bg-[#faf9f6] text-[#49524e]">
                        <th className="py-2 px-2.5 font-medium">Execution Path &amp; Scope</th>
                        <th className="py-2 px-2.5 font-medium text-right">Workload (N)</th>
                        <th className="py-2 px-2.5 font-medium text-right">Throughput (bonds/s)</th>
                        <th className="py-2 px-2.5 font-medium text-right">Avg / Bond (ms)</th>
                        <th className="py-2 px-2.5 font-medium">Latency Unit</th>
                        <th className="py-2 px-2.5 font-medium text-right">p50</th>
                        <th className="py-2 px-2.5 font-medium text-right">p95</th>
                        <th className="py-2 px-2.5 font-medium text-right">p99</th>
                        <th className="py-2 px-2.5 font-medium text-right">Total Time (s)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#e2dfd7] tabular-nums">
                      <tr>
                        <td className="py-1.5 px-2.5">
                          <div className="font-medium text-[#171a19]">Single Decimal DCF (Authoritative)</div>
                          <div className="text-[10px] text-[#6f7773]">Full single-bond validation + schedule + DCF</div>
                        </td>
                        <td className="py-1.5 px-2.5 text-right">{benchmarkSummary.bond_count ?? "—"}</td>
                        <td className="py-1.5 px-2.5 text-right font-medium text-[#1d5a47]">
                          {benchmarkSummary.single_decimal.bonds_per_sec.toLocaleString("en-US", {
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 2,
                          })}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">
                          {benchmarkSummary.single_decimal.avg_latency_ms.toFixed(4)} ms/bond
                        </td>
                        <td className="py-1.5 px-2.5 text-[11px] text-[#49524e]">ms / bond</td>
                        <td className="py-1.5 px-2.5 text-right">
                          {benchmarkSummary.single_decimal.p50_latency_ms.toFixed(4)}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">
                          {benchmarkSummary.single_decimal.p95_latency_ms.toFixed(4)}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">
                          {benchmarkSummary.single_decimal.p99_latency_ms.toFixed(4)}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">
                          {benchmarkSummary.single_decimal.total_elapsed_sec.toFixed(4)}s
                        </td>
                      </tr>
                      {benchmarkSummary.batch_decimal && (
                        <tr>
                          <td className="py-1.5 px-2.5">
                            <div className="font-medium text-[#171a19]">Batch Decimal DCF + Risk Metrics</div>
                            <div className="text-[10px] text-[#6f7773]">Price + Macaulay/ModDur/Convexity + Yield Elasticity</div>
                          </td>
                          <td className="py-1.5 px-2.5 text-right">{benchmarkSummary.bond_count ?? "—"}</td>
                          <td className="py-1.5 px-2.5 text-right font-medium">
                            {benchmarkSummary.batch_decimal.bonds_per_sec.toLocaleString("en-US", {
                              minimumFractionDigits: 2,
                              maximumFractionDigits: 2,
                            })}
                          </td>
                          <td className="py-1.5 px-2.5 text-right">
                            {benchmarkSummary.batch_decimal.per_bond_avg_ms !== undefined
                              ? `${benchmarkSummary.batch_decimal.per_bond_avg_ms.toFixed(4)} ms/bond`
                              : benchmarkSummary.bond_count
                                ? `${((benchmarkSummary.batch_decimal.total_elapsed_sec * 1000) / benchmarkSummary.bond_count).toFixed(4)} ms/bond`
                                : "—"}
                          </td>
                          <td className="py-1.5 px-2.5 text-[11px] text-[#49524e]">batch total</td>
                          <td className="py-1.5 px-2.5 text-right text-[#6f7773]" colSpan={3}>
                            Full 1,000-bond batch wall time
                          </td>
                          <td className="py-1.5 px-2.5 text-right font-medium">
                            {benchmarkSummary.batch_decimal.total_elapsed_sec.toFixed(4)}s
                          </td>
                        </tr>
                      )}
                      <tr>
                        <td className="py-1.5 px-2.5">
                          <div className="font-medium text-[#171a19]">Batch NumPy Vectorized E2E</div>
                          <div className="text-[10px] text-[#6f7773]">Validate + schedule build + float64 DCF + quantize (no HTTP)</div>
                        </td>
                        <td className="py-1.5 px-2.5 text-right">{benchmarkSummary.bond_count ?? "—"}</td>
                        <td className="py-1.5 px-2.5 text-right font-medium text-[#1d5a47]">
                          {benchmarkSummary.batch_numpy_vectorized.bonds_per_sec.toLocaleString("en-US", {
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 2,
                          })}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">
                          {benchmarkSummary.batch_numpy_vectorized.per_bond_amortized_ms.toFixed(4)} ms/bond
                        </td>
                        <td className="py-1.5 px-2.5 text-[11px] text-[#49524e]">ms / batch (N)</td>
                        <td className="py-1.5 px-2.5 text-right">
                          {benchmarkSummary.batch_numpy_vectorized.batch_p50_latency_ms.toFixed(4)}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">
                          {benchmarkSummary.batch_numpy_vectorized.batch_p95_latency_ms.toFixed(4)}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">
                          {benchmarkSummary.batch_numpy_vectorized.batch_p99_latency_ms.toFixed(4)}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">
                          {benchmarkSummary.batch_numpy_vectorized.total_batch_avg_ms !== undefined
                            ? `${(benchmarkSummary.batch_numpy_vectorized.total_batch_avg_ms / 1000).toFixed(4)}s avg`
                            : `${(benchmarkSummary.batch_numpy_vectorized.batch_p50_latency_ms / 1000).toFixed(4)}s p50`}
                        </td>
                      </tr>
                      {benchmarkSummary.numpy_matrix_kernel && (
                        <tr>
                          <td className="py-1.5 px-2.5">
                            <div className="font-medium text-[#171a19]">NumPy Matrix Kernel Only</div>
                            <div className="text-[10px] text-[#865913]">Array math only; excludes validation, schedules &amp; HTTP</div>
                          </td>
                          <td className="py-1.5 px-2.5 text-right">{benchmarkSummary.bond_count ?? "—"}</td>
                          <td className="py-1.5 px-2.5 text-right font-medium text-[#1d5a47]">
                            {benchmarkSummary.numpy_matrix_kernel.bonds_per_sec.toLocaleString("en-US", {
                              minimumFractionDigits: 2,
                              maximumFractionDigits: 2,
                            })}
                          </td>
                          <td className="py-1.5 px-2.5 text-right">
                            {benchmarkSummary.numpy_matrix_kernel.per_bond_amortized_ms !== undefined
                              ? `${benchmarkSummary.numpy_matrix_kernel.per_bond_amortized_ms.toFixed(6)} ms/bond`
                              : benchmarkSummary.bond_count
                                ? `${(benchmarkSummary.numpy_matrix_kernel.batch_p50_latency_ms / benchmarkSummary.bond_count).toFixed(6)} ms/bond`
                                : "—"}
                          </td>
                          <td className="py-1.5 px-2.5 text-[11px] text-[#49524e]">ms / batch (N)</td>
                          <td className="py-1.5 px-2.5 text-right">
                            {benchmarkSummary.numpy_matrix_kernel.batch_p50_latency_ms.toFixed(4)}
                          </td>
                          <td className="py-1.5 px-2.5 text-right">
                            {benchmarkSummary.numpy_matrix_kernel.batch_p95_latency_ms.toFixed(4)}
                          </td>
                          <td className="py-1.5 px-2.5 text-right">
                            {benchmarkSummary.numpy_matrix_kernel.batch_p99_latency_ms.toFixed(4)}
                          </td>
                          <td className="py-1.5 px-2.5 text-right">
                            {benchmarkSummary.numpy_matrix_kernel.total_batch_avg_ms !== undefined
                              ? `${(benchmarkSummary.numpy_matrix_kernel.total_batch_avg_ms / 1000).toFixed(6)}s avg`
                              : `${(benchmarkSummary.numpy_matrix_kernel.batch_p50_latency_ms / 1000).toFixed(6)}s p50`}
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
                <p className="text-[11px] text-[#6f7773]">
                  Canonical pricing accuracy is governed by the pure Decimal DCF engine; NumPy batch results report both full per-batch latency and amortized per-bond averages. The Matrix Kernel timing isolates vectorized float64 discounting on pre-assembled arrays and does not represent full HTTP/API pipeline throughput.
                </p>
                {benchmarkSummary.parity_check && (
                  <div className="text-[12px] text-[#154536] bg-[#eaf2ee] border border-[#b8d3c8] rounded px-3 py-2 tabular-nums">
                    Decimal vs. NumPy Parity:{" "}
                    <strong>{benchmarkSummary.parity_check.parity_passed ? "PASSED" : "FAILED"}</strong>{" "}
                    (max clean diff: {benchmarkSummary.parity_check.max_clean_price_diff}, max dirty diff:{" "}
                    {benchmarkSummary.parity_check.max_dirty_price_diff})
                  </div>
                )}
              </div>
            ) : benchmarkSummary.workloads ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead>
                    <tr className="border-b border-[#cfc9bc] bg-[#faf9f6] text-[#49524e]">
                      <th className="py-2 px-2.5 font-medium text-right">Workload (N)</th>
                      <th className="py-2 px-2.5 font-medium text-right">Elapsed (s)</th>
                      <th className="py-2 px-2.5 font-medium text-right">Throughput (calc/s)</th>
                      <th className="py-2 px-2.5 font-medium text-right">Avg (ms)</th>
                      <th className="py-2 px-2.5 font-medium text-right">p50 (ms)</th>
                      <th className="py-2 px-2.5 font-medium text-right">p95 (ms)</th>
                      <th className="py-2 px-2.5 font-medium text-right">p99 (ms)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#e2dfd7] tabular-nums">
                    {benchmarkSummary.workloads.map((w) => (
                      <tr key={w.sample_size}>
                        <td className="py-1.5 px-2.5 text-right font-medium">
                          {w.sample_size.toLocaleString("en-US")}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">{w.total_elapsed_sec.toFixed(4)}</td>
                        <td className="py-1.5 px-2.5 text-right font-medium text-[#1d5a47]">
                          {w.throughput_calc_per_sec.toLocaleString("en-US", {
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 2,
                          })}
                        </td>
                        <td className="py-1.5 px-2.5 text-right">{w.avg_latency_ms.toFixed(4)}</td>
                        <td className="py-1.5 px-2.5 text-right">{w.p50_latency_ms.toFixed(4)}</td>
                        <td className="py-1.5 px-2.5 text-right">{w.p95_latency_ms.toFixed(4)}</td>
                        <td className="py-1.5 px-2.5 text-right">
                          {w.p99_latency_ms !== undefined ? w.p99_latency_ms.toFixed(4) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </div>
        ) : (
          <NoticeBanner
            tone="info"
            message="No benchmark summary file (benchmarks/latest.json) has been generated yet. Execute 'python scripts/benchmark.py' to measure local throughput and latency."
          />
        )}
      </Panel>

      {confirmResetOpen && (
        <ConfirmDialog
          title="Reset Local Demo Data"
          message="This will clear custom bonds, saved pricing calculations, and uploaded CSV market yields in the local SQLite database and restore the original synthetic demo seed dataset. Proceed?"
          confirmLabel="Confirm Reset Demo Data"
          tone="danger"
          busy={resetting}
          onConfirm={() => void handleResetDemo()}
          onCancel={() => setConfirmResetOpen(false)}
        />
      )}
    </div>
  );
}
