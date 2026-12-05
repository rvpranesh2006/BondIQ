import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  BookmarkCheck,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  FilePlus2,
  Plus,
  RotateCcw,
  Save,
  Trash2,
  TrendingUp,
} from "lucide-react";
import { ApiClientError, bondiqApi } from "../services/api";
import type {
  BondInput,
  BondRecord,
  BusinessDayConvention,
  CompoundingConvention,
  CouponType,
  Currency,
  CurveInterpolationMethod,
  DayCountConvention,
  HolidayCalendar,
  PaymentFrequency,
  PriceType,
  PricingResponse,
  StubType,
  YTMResponse,
} from "../types/bondiq";
import {
  downloadTextFile,
  formatCurrencyValue,
  formatDayCount,
  formatFrequency,
  formatNumber,
} from "../utils/format";
import { BondFormModal, type BondModalDraft } from "../components/BondFormModal";
import { ConfirmDialog } from "../components/ConfirmDialog";
import {
  FieldError,
  LoadingBlock,
  MetricCell,
  NoticeBanner,
  Panel,
  ProvenanceBadge,
} from "../components/StatusPrimitives";

interface FormState {
  bondId: string;
  name: string;
  issuer: string;
  currency: Currency;
  faceValue: string;
  couponRatePct: string;
  marketYieldPct: string;
  issueDate: string;
  settlementDate: string;
  maturityDate: string;
  paymentFrequency: PaymentFrequency;
  dayCountConvention: DayCountConvention;
  couponType: CouponType;
  compoundingConvention: CompoundingConvention;
  businessDayConvention: BusinessDayConvention;
  calendar: HolidayCalendar;
  endOfMonth: boolean;
  stubType: StubType;
  exCouponDays: string;
  isSynthetic: boolean;
  notes: string;
}

function bondRecordToForm(bond: BondRecord): FormState {
  const couponPct = (Number(bond.coupon_rate) * 100).toFixed(4).replace(/\.?0+$/, "");
  const yieldDecimal = bond.reference_yield ?? "0.08";
  const yieldPct = (Number(yieldDecimal) * 100).toFixed(4).replace(/\.?0+$/, "");

  return {
    bondId: bond.bond_id,
    name: bond.name,
    issuer: bond.issuer,
    currency: bond.currency,
    faceValue: String(bond.face_value),
    couponRatePct: couponPct || "0",
    marketYieldPct: yieldPct || "8",
    issueDate: bond.issue_date,
    settlementDate: bond.settlement_date,
    maturityDate: bond.maturity_date,
    paymentFrequency: bond.payment_frequency,
    dayCountConvention: bond.day_count_convention,
    couponType: bond.coupon_type,
    compoundingConvention: bond.compounding_convention,
    businessDayConvention: bond.business_day_convention,
    calendar: bond.calendar,
    endOfMonth: bond.end_of_month ?? true,
    stubType: bond.stub_type ?? "AUTO_SHORT_FIRST",
    exCouponDays: String(bond.ex_coupon_days ?? 0),
    isSynthetic: bond.is_synthetic,
    notes: bond.notes ?? "",
  };
}

function toDecimalStringFromPct(pctStr: string): string {
  const val = Number(pctStr);
  if (!Number.isFinite(val)) return pctStr;
  return (val / 100).toFixed(8).replace(/\.?0+$/, "") || "0";
}

function suggestUniqueId(baseId: string, existingIds: string[]): string {
  const existing = new Set(existingIds.map((x) => x.toUpperCase()));
  let candidate = `${baseId}-COPY`;
  let counter = 2;
  while (existing.has(candidate.toUpperCase())) {
    candidate = `${baseId}-COPY-${counter}`;
    counter += 1;
  }
  return candidate.slice(0, 64);
}

function formToBondInput(form: FormState): BondInput {
  return {
    bond_id: form.bondId || "CUSTOM-BOND",
    name: form.name.trim() || "Custom Bond",
    issuer: form.issuer.trim() || "User Defined Issuer",
    currency: form.currency,
    face_value: form.faceValue,
    coupon_rate:
      form.couponType === "ZERO_COUPON" ? "0" : toDecimalStringFromPct(form.couponRatePct),
    issue_date: form.issueDate,
    settlement_date: form.settlementDate,
    maturity_date: form.maturityDate,
    payment_frequency: form.paymentFrequency,
    day_count_convention: form.dayCountConvention,
    coupon_type: form.couponType,
    compounding_convention: form.compoundingConvention,
    business_day_convention:
      form.calendar === "NONE" ? "UNADJUSTED" : form.businessDayConvention,
    calendar: form.calendar,
    end_of_month: form.endOfMonth,
    stub_type: form.stubType,
    ex_coupon_days: Math.max(0, Math.min(30, Math.trunc(Number(form.exCouponDays) || 0))),
    is_synthetic: form.isSynthetic,
    reference_yield: toDecimalStringFromPct(form.marketYieldPct),
    notes: form.notes,
  };
}

export function PricingWorkbenchPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [bonds, setBonds] = useState<BondRecord[]>([]);
  const [selectedBondId, setSelectedBondId] = useState<string>("");
  const [form, setForm] = useState<FormState | null>(null);
  const [pricing, setPricing] = useState<PricingResponse | null>(null);
  const [ytmResult, setYtmResult] = useState<YTMResponse | null>(null);

  const [loadingInit, setLoadingInit] = useState(true);
  const [calculating, setCalculating] = useState(false);
  const [savingCalc, setSavingCalc] = useState(false);
  const [solvingYtm, setSolvingYtm] = useState(false);
  const [mutatingBond, setMutatingBond] = useState(false);

  const [modalState, setModalState] = useState<{
    mode: "create" | "duplicate" | "saveAsNew";
    draft: BondModalDraft;
  } | null>(null);
  const [confirmSaveEditOpen, setConfirmSaveEditOpen] = useState(false);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);

  const [explainExpanded, setExplainExpanded] = useState(true);
  const [targetPrice, setTargetPrice] = useState("");
  const [targetPriceType, setTargetPriceType] = useState<PriceType>("CLEAN");
  const [priceOffCurve, setPriceOffCurve] = useState(false);
  const [curveMethod, setCurveMethod] = useState<CurveInterpolationMethod>("LINEAR_ZERO");
  const [curveSpreadBps, setCurveSpreadBps] = useState("0");

  const [apiError, setApiError] = useState<string | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);
  const [ytmError, setYtmError] = useState<string | null>(null);

  const selectedRecord = useMemo(
    () => bonds.find((b) => b.bond_id === selectedBondId) ?? null,
    [bonds, selectedBondId]
  );

  const hasUnsavedInstrumentChanges = useMemo(() => {
    if (!form || !selectedRecord) return false;
    const baseline = bondRecordToForm(selectedRecord);
    return (
      form.name !== baseline.name ||
      form.issuer !== baseline.issuer ||
      form.currency !== baseline.currency ||
      Number(form.faceValue) !== Number(baseline.faceValue) ||
      Number(form.couponRatePct) !== Number(baseline.couponRatePct) ||
      Number(form.marketYieldPct) !== Number(baseline.marketYieldPct) ||
      form.issueDate !== baseline.issueDate ||
      form.settlementDate !== baseline.settlementDate ||
      form.maturityDate !== baseline.maturityDate ||
      form.paymentFrequency !== baseline.paymentFrequency ||
      form.dayCountConvention !== baseline.dayCountConvention ||
      form.couponType !== baseline.couponType ||
      form.compoundingConvention !== baseline.compoundingConvention ||
      form.calendar !== baseline.calendar ||
      form.businessDayConvention !== baseline.businessDayConvention ||
      form.endOfMonth !== baseline.endOfMonth ||
      form.stubType !== baseline.stubType ||
      form.exCouponDays !== baseline.exCouponDays
    );
  }, [form, selectedRecord]);

  const runCalculation = useCallback(
    async (nextForm: FormState, persistLog: boolean, successMsg?: string) => {
      if (persistLog) {
        setSavingCalc(true);
      } else {
        setCalculating(true);
      }
      setApiError(null);
      if (successMsg) setStatusNotice(null);
      try {
        const res = await bondiqApi.calculatePricing({
          bond: formToBondInput(nextForm),
          ...(priceOffCurve
            ? {
                price_off_curve: true,
                curve_interpolation_method: curveMethod,
                curve_spread_bps: curveSpreadBps || "0",
              }
            : { market_yield: toDecimalStringFromPct(nextForm.marketYieldPct) }),
          persist_log: persistLog,
        });
        setPricing(res);
        setTargetPrice(res.clean_price);
        if (priceOffCurve) {
          setForm((prev) => (prev ? { ...prev, marketYieldPct: res.market_yield_pct } : prev));
        }
        if (successMsg) {
          setStatusNotice(successMsg);
        }
      } catch (err) {
        if (err instanceof ApiClientError) {
          setApiError(`${err.message} (${err.errorCode})`);
        } else {
          setApiError("Unable to reach BondIQ calculation service.");
        }
      } finally {
        setCalculating(false);
        setSavingCalc(false);
      }
    },
    [priceOffCurve, curveMethod, curveSpreadBps]
  );

  useEffect(() => {
    let active = true;
    bondiqApi
      .listBonds()
      .then(async (res) => {
        if (!active) return;
        setBonds(res.items);
        const paramBondId = searchParams.get("bondId");
        const initial =
          res.items.find((b) => b.bond_id === paramBondId) ??
          res.items.find((b) => b.bond_id === "BIQ-WORKED-2031") ??
          res.items[0];
        if (initial) {
          setSelectedBondId(initial.bond_id);
          const initialForm = bondRecordToForm(initial);
          setForm(initialForm);
          const priced = await bondiqApi.calculatePricing({
            bond_id: initial.bond_id,
            market_yield: toDecimalStringFromPct(initialForm.marketYieldPct),
            persist_log: false,
          });
          if (active) {
            setPricing(priced);
            setTargetPrice(priced.clean_price);
          }
        }
      })
      .catch(() => {
        if (active) setApiError("Failed to load sample bonds from backend API.");
      })
      .finally(() => {
        if (active) setLoadingInit(false);
      });
    return () => {
      active = false;
    };
  }, [searchParams]);

  const fieldErrors = useMemo(() => {
    const errors: Record<string, string> = {};
    if (!form) return errors;
    if (!form.name.trim()) {
      errors.name = "Bond name cannot be empty.";
    }
    if (!form.issuer.trim()) {
      errors.issuer = "Issuer cannot be empty.";
    }
    const face = Number(form.faceValue);
    if (!Number.isFinite(face) || face <= 0) {
      errors.faceValue = "Face value must be greater than zero.";
    }
    const coupon = Number(form.couponRatePct);
    if (
      form.couponType !== "ZERO_COUPON" &&
      (!Number.isFinite(coupon) || coupon < 0 || coupon > 100)
    ) {
      errors.couponRatePct = "Coupon rate must be between 0% and 100%.";
    }
    const yld = Number(form.marketYieldPct);
    if (!Number.isFinite(yld) || yld < 0 || yld > 100) {
      errors.marketYieldPct = "Market yield must be between 0% and 100%.";
    }
    if (form.issueDate && form.maturityDate && form.maturityDate <= form.issueDate) {
      errors.maturityDate = "Maturity date must be strictly after issue date.";
    }
    if (form.issueDate && form.settlementDate && form.settlementDate < form.issueDate) {
      errors.settlementDate = "Settlement date cannot be before issue date.";
    }
    if (form.maturityDate && form.settlementDate && form.settlementDate >= form.maturityDate) {
      errors.settlementDate = "Settlement date must be strictly before maturity date.";
    }
    if (form.issueDate && form.maturityDate && form.maturityDate > form.issueDate) {
      const [iy, im, id] = form.issueDate.split("-").map(Number);
      const maxMat = new Date(Date.UTC(iy + 100, im - 1, id)).toISOString().slice(0, 10);
      if (form.maturityDate > maxMat) {
        errors.maturityDate = "Maturity date cannot exceed 100 years after issue date.";
      }
    }
    const exDays = Number(form.exCouponDays);
    if (form.exCouponDays.trim() === "" || !Number.isInteger(exDays) || exDays < 0 || exDays > 30) {
      errors.exCouponDays = "Ex-coupon days must be an integer between 0 and 30.";
    }
    return errors;
  }, [form]);

  const hasClientErrors = Object.keys(fieldErrors).length > 0;

  const handleSelectBond = (bondId: string) => {
    setSelectedBondId(bondId);
    setYtmResult(null);
    setYtmError(null);
    setStatusNotice(null);
    const found = bonds.find((b) => b.bond_id === bondId);
    if (found) {
      const nextForm = bondRecordToForm(found);
      setForm(nextForm);
      void runCalculation(nextForm, false);
    }
  };

  const handleReset = () => {
    if (!selectedRecord) return;
    const resetForm = bondRecordToForm(selectedRecord);
    setForm(resetForm);
    setYtmResult(null);
    setYtmError(null);
    setStatusNotice("Reset inputs to saved instrument values.");
    void runCalculation(resetForm, false);
  };

  const handleCalculateSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!form || hasClientErrors) return;
    setYtmResult(null);
    setStatusNotice(null);
    void runCalculation(form, false);
  };

  const handleSaveCalculationOnly = () => {
    if (!form || hasClientErrors) return;
    void runCalculation(
      form,
      true,
      `Saved pricing calculation for '${form.bondId}' to Overview valuation history.`
    );
  };

  const handleSolveYtm = async () => {
    if (!form || hasClientErrors) return;
    setSolvingYtm(true);
    setYtmError(null);
    try {
      const res = await bondiqApi.solveYtm({
        bond: formToBondInput(form),
        target_price: targetPrice,
        price_type: targetPriceType,
      });
      setYtmResult(res);
    } catch (err) {
      setYtmResult(null);
      if (err instanceof ApiClientError) {
        setYtmError(err.message);
      } else {
        setYtmError("Failed to solve YTM.");
      }
    } finally {
      setSolvingYtm(false);
    }
  };

  const openNewBondModal = () => {
    const today = "2026-12-04";
    const fiveYears = "2031-12-04";
    setModalState({
      mode: "create",
      draft: {
        bondId: "",
        name: "",
        issuer: "User Defined Issuer",
        currency: "INR",
        faceValue: "10000",
        couponRatePct: "8.00",
        marketYieldPct: "7.75",
        issueDate: today,
        settlementDate: today,
        maturityDate: fiveYears,
        paymentFrequency: "SEMI_ANNUAL",
        dayCountConvention: "ACT/365_FIXED",
        couponType: "FIXED",
        compoundingConvention: "PERIODIC",
        calendar: "NONE",
        businessDayConvention: "UNADJUSTED",
        endOfMonth: true,
        stubType: "AUTO_SHORT_FIRST",
        exCouponDays: "0",
        notes: "",
      },
    });
  };

  const openDuplicateOrSaveAsModal = (mode: "duplicate" | "saveAsNew") => {
    const sourceForm =
      mode === "duplicate" && selectedRecord
        ? bondRecordToForm(selectedRecord)
        : form;
    if (!sourceForm) return;
    const suggestedId = suggestUniqueId(
      sourceForm.bondId,
      bonds.map((b) => b.bond_id)
    );
    setModalState({
      mode,
      draft: {
        bondId: suggestedId,
        name: `${sourceForm.name} (Copy)`,
        issuer: sourceForm.issuer,
        currency: sourceForm.currency,
        faceValue: sourceForm.faceValue,
        couponRatePct: sourceForm.couponRatePct,
        marketYieldPct: sourceForm.marketYieldPct,
        issueDate: sourceForm.issueDate,
        settlementDate: sourceForm.settlementDate,
        maturityDate: sourceForm.maturityDate,
        paymentFrequency: sourceForm.paymentFrequency,
        dayCountConvention: sourceForm.dayCountConvention,
        couponType: sourceForm.couponType,
        compoundingConvention: sourceForm.compoundingConvention,
        calendar: sourceForm.calendar,
        businessDayConvention: sourceForm.businessDayConvention,
        endOfMonth: sourceForm.endOfMonth,
        stubType: sourceForm.stubType,
        exCouponDays: sourceForm.exCouponDays,
        notes: sourceForm.notes,
      },
    });
  };

  const handleCreatedBond = async (created: BondRecord, yieldPct: string) => {
    setModalState(null);
    const updated = await bondiqApi.listBonds();
    setBonds(updated.items);
    setSelectedBondId(created.bond_id);
    const createdForm = bondRecordToForm(created);
    createdForm.marketYieldPct = yieldPct;
    setForm(createdForm);
    setYtmResult(null);
    await runCalculation(
      createdForm,
      false,
      `Created and persisted instrument '${created.bond_id}' to SQLite. Initial valuation calculated.`
    );
  };

  const handleConfirmSaveChanges = async () => {
    if (!form || !selectedRecord || hasClientErrors) return;
    setMutatingBond(true);
    setApiError(null);
    setStatusNotice(null);
    try {
      const updatedBond = await bondiqApi.updateBond(
        selectedRecord.bond_id,
        formToBondInput({ ...form, bondId: selectedRecord.bond_id })
      );
      const listRes = await bondiqApi.listBonds();
      setBonds(listRes.items);
      const updatedForm = bondRecordToForm(updatedBond);
      setForm(updatedForm);
      setConfirmSaveEditOpen(false);
      await runCalculation(
        updatedForm,
        true,
        `Saved changes to existing instrument '${updatedBond.bond_id}' in SQLite.`
      );
    } catch (err) {
      setConfirmSaveEditOpen(false);
      if (err instanceof ApiClientError) {
        setApiError(`${err.message} (${err.errorCode})`);
      } else {
        setApiError("Unable to update instrument.");
      }
    } finally {
      setMutatingBond(false);
    }
  };

  const handleConfirmDeleteBond = async () => {
    if (!selectedRecord) return;
    setMutatingBond(true);
    setApiError(null);
    setStatusNotice(null);
    try {
      const deleted = await bondiqApi.deleteBond(selectedRecord.bond_id);
      const listRes = await bondiqApi.listBonds();
      setBonds(listRes.items);
      setConfirmDeleteOpen(false);
      setYtmResult(null);

      const nextBond = listRes.items[0] ?? null;
      if (nextBond) {
        setSelectedBondId(nextBond.bond_id);
        const nextForm = bondRecordToForm(nextBond);
        setForm(nextForm);
        await runCalculation(
          nextForm,
          false,
          `Deleted instrument '${deleted.bond_id}' from SQLite without affecting other records.`
        );
      } else {
        setSelectedBondId("");
        setForm(null);
        setPricing(null);
        setStatusNotice(`Deleted instrument '${deleted.bond_id}'. Click + New Bond to create one.`);
      }
    } catch (err) {
      setConfirmDeleteOpen(false);
      if (err instanceof ApiClientError) {
        setApiError(`${err.message} (${err.errorCode})`);
      } else {
        setApiError("Unable to delete instrument.");
      }
    } finally {
      setMutatingBond(false);
    }
  };

  const handleExportCsv = () => {
    if (!pricing) return;
    const lines: string[] = [
      "BondIQ Calculation Export",
      `Bond ID,${pricing.bond.bond_id}`,
      `Bond Name,"${pricing.bond.name}"`,
      `Currency,${pricing.bond.currency}`,
      `Face Value,${pricing.bond.face_value}`,
      `Coupon Rate (%),${pricing.bond.coupon_rate_pct}`,
      `Market Yield (%),${pricing.market_yield_pct}`,
      `Settlement Date,${pricing.bond.settlement_date}`,
      `Maturity Date,${pricing.bond.maturity_date}`,
      `Frequency,${pricing.bond.payment_frequency}`,
      `Day Count,${pricing.bond.day_count_convention}`,
      `Clean Price,${pricing.clean_price}`,
      `Dirty Price,${pricing.dirty_price}`,
      `Accrued Interest,${pricing.accrued_interest}`,
      `Price Per 100,${pricing.price_per_100}`,
      `Macaulay Duration,${pricing.macaulay_duration}`,
      `Modified Duration,${pricing.modified_duration}`,
      `Convexity,${pricing.convexity}`,
      `DV01,${pricing.dv01}`,
      `Yield Elasticity Analytic (-ModDur*y),${pricing.price_elasticity_of_yield_analytic}`,
      `Yield Elasticity Numerical,${pricing.price_elasticity_of_yield_numerical ?? ""}`,
      `Total Coupon PV,${pricing.total_coupon_pv}`,
      `Principal PV,${pricing.principal_pv}`,
      `Classification,${pricing.explanation.price_classification}`,
      "",
      "Period,Payment Date,Accrual Start,Accrual End,Year Fraction,Coupon,Principal,Total Cash Flow,Discount Factor,Present Value",
      ...pricing.cash_flows.map((cf) =>
        [
          cf.period_index,
          cf.payment_date,
          cf.accrual_start_date,
          cf.accrual_end_date,
          cf.accrual_year_fraction,
          cf.coupon_amount,
          cf.principal_amount,
          cf.total_cash_flow,
          cf.discount_factor ?? "",
          cf.present_value ?? "",
        ].join(",")
      ),
    ];
    downloadTextFile(`${pricing.bond.bond_id}_pricing_breakdown.csv`, lines.join("\n"));
  };

  if (loadingInit) {
    return <LoadingBlock label="Loading BondIQ Pricing Workbench..." />;
  }

  return (
    <div className="space-y-5">
      {/* Page Header */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#e2dfd7] pb-3.5">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[#171a19]">
            Bond Pricing Workbench
          </h1>
          <p className="text-[13px] text-[#49524e] mt-0.5">
            Deterministic Decimal DCF pricing, accrued interest, risk metrics, YTM inversion, and cash-flow explainability.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {form?.isSynthetic && <ProvenanceBadge sourceType="synthetic_demo" />}
          <button
            type="button"
            onClick={openNewBondModal}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[12px] font-medium rounded bg-[#1d5a47] text-white hover:bg-[#154536] cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            New Bond
          </button>
          {selectedBondId && form && (
            <button
              type="button"
              onClick={() =>
                navigate(
                  `/stress-testing?bondId=${encodeURIComponent(selectedBondId)}&yieldPct=${encodeURIComponent(form.marketYieldPct)}`
                )
              }
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[12px] font-medium rounded border border-[#cfc9bc] bg-white text-[#171a19] hover:bg-[#f1eee6]"
            >
              <TrendingUp className="w-3.5 h-3.5 text-[#1d5a47]" />
              Stress Test Yield
            </button>
          )}
        </div>
      </div>

      {apiError && <NoticeBanner tone="error" title="Operation Error" message={apiError} />}
      {statusNotice && <NoticeBanner tone="success" message={statusNotice} />}

      {!form ? (
        <Panel title="No Instruments in Database">
          <div className="py-8 text-center space-y-3">
            <p className="text-[13px] text-[#49524e]">
              No bonds are currently saved in the local SQLite database.
            </p>
            <button
              type="button"
              onClick={openNewBondModal}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded text-[13px] font-medium bg-[#1d5a47] text-white hover:bg-[#154536]"
            >
              <Plus className="w-4 h-4" />
              New Bond
            </button>
          </div>
        </Panel>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
          {/* Left Column: Instrument Management, Inputs & YTM Solver */}
          <div className="xl:col-span-4 space-y-4">
            <Panel
              title="Instrument & Market Inputs"
              subtitle="Select, create, edit, duplicate, or price an instrument"
              actions={
                <button
                  type="button"
                  onClick={handleReset}
                  className="inline-flex items-center gap-1 text-[12px] text-[#49524e] hover:text-[#171a19] px-2 py-1 rounded border border-[#e2dfd7] bg-[#faf9f6] cursor-pointer"
                >
                  <RotateCcw className="w-3 h-3" />
                  Reset
                </button>
              }
            >
              <form onSubmit={handleCalculateSubmit} className="space-y-3.5">
                {/* Bond Selection + Prominent + New Bond */}
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label htmlFor="bond-select" className="text-[12px] font-medium text-[#49524e]">
                      Bond Selection ({bonds.length})
                    </label>
                    <button
                      type="button"
                      onClick={openNewBondModal}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#1d5a47] hover:text-[#154536] cursor-pointer"
                    >
                      <Plus className="w-3 h-3" />
                      New Bond
                    </button>
                  </div>
                  <select
                    id="bond-select"
                    value={selectedBondId}
                    onChange={(e) => handleSelectBond(e.target.value)}
                    className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white text-[#171a19] focus:outline-none focus:border-[#1d5a47]"
                  >
                    {bonds.map((b) => (
                      <option key={b.bond_id} value={b.bond_id}>
                        {b.bond_id} — {b.name} ({formatNumber(b.coupon_rate_pct, 2)}%, mat {b.maturity_date})
                      </option>
                    ))}
                  </select>

                  {/* Explicit Instrument Persistence Actions */}
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      disabled={!hasUnsavedInstrumentChanges || hasClientErrors || mutatingBond}
                      onClick={() => setConfirmSaveEditOpen(true)}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium border border-[#b8d3c8] bg-[#eaf2ee] text-[#154536] hover:bg-[#dceae3] disabled:opacity-45 cursor-pointer"
                    >
                      <Save className="w-3 h-3" />
                      Save Changes
                    </button>
                    <button
                      type="button"
                      disabled={hasClientErrors}
                      onClick={() => openDuplicateOrSaveAsModal("saveAsNew")}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium border border-[#cfc9bc] bg-white text-[#171a19] hover:bg-[#f1eee6] disabled:opacity-45 cursor-pointer"
                    >
                      <FilePlus2 className="w-3 h-3" />
                      Save As New
                    </button>
                    <button
                      type="button"
                      onClick={() => openDuplicateOrSaveAsModal("duplicate")}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium border border-[#cfc9bc] bg-white text-[#171a19] hover:bg-[#f1eee6] cursor-pointer"
                    >
                      <Copy className="w-3 h-3" />
                      Duplicate
                    </button>
                    <button
                      type="button"
                      disabled={!selectedRecord || mutatingBond}
                      onClick={() => setConfirmDeleteOpen(true)}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium border border-[#e5bfb8] bg-[#faedea] text-[#9f3524] hover:bg-[#f5dcd7] disabled:opacity-45 cursor-pointer"
                    >
                      <Trash2 className="w-3 h-3" />
                      Delete
                    </button>
                  </div>

                  {hasUnsavedInstrumentChanges && (
                    <div className="mt-1.5 text-[11px] text-[#865913] bg-[#fbf4e4] border border-[#e3cfa0] rounded px-2 py-1">
                      Modified terms in workbench. Pricing works immediately, or click <strong>Save Changes</strong> / <strong>Save As New</strong> to persist to SQLite.
                    </div>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="bond-name-input" className="block text-[12px] font-medium text-[#49524e] mb-1">
                      Bond Name
                    </label>
                    <input
                      id="bond-name-input"
                      type="text"
                      value={form.name}
                      onChange={(e) => setForm({ ...form, name: e.target.value })}
                      className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
                    />
                    <FieldError error={fieldErrors.name} />
                  </div>
                  <div>
                    <label htmlFor="issuer-input" className="block text-[12px] font-medium text-[#49524e] mb-1">
                      Issuer
                    </label>
                    <input
                      id="issuer-input"
                      type="text"
                      value={form.issuer}
                      onChange={(e) => setForm({ ...form, issuer: e.target.value })}
                      className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
                    />
                    <FieldError error={fieldErrors.issuer} />
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="currency-input" className="block text-[12px] font-medium text-[#49524e] mb-1">
                      Currency
                    </label>
                    <select
                      id="currency-input"
                      value={form.currency}
                      onChange={(e) => setForm({ ...form, currency: e.target.value as Currency })}
                      className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
                    >
                      {(["INR", "USD", "EUR", "GBP", "JPY", "SGD"] as Currency[]).map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label htmlFor="face-value" className="block text-[12px] font-medium text-[#49524e] mb-1">
                      Face Value
                    </label>
                    <input
                      id="face-value"
                      type="number"
                      step="any"
                      value={form.faceValue}
                      onChange={(e) => setForm({ ...form, faceValue: e.target.value })}
                      className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                    />
                    <FieldError error={fieldErrors.faceValue} />
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="coupon-rate" className="block text-[12px] font-medium text-[#49524e] mb-1">
                      Coupon Rate (%)
                    </label>
                    <input
                      id="coupon-rate"
                      type="number"
                      step="0.0001"
                      disabled={form.couponType === "ZERO_COUPON"}
                      value={form.couponType === "ZERO_COUPON" ? "0" : form.couponRatePct}
                      onChange={(e) => setForm({ ...form, couponRatePct: e.target.value })}
                      className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white tabular-nums disabled:bg-[#f1eee6]"
                    />
                    <FieldError error={fieldErrors.couponRatePct} />
                  </div>

                  <div>
                    <label htmlFor="market-yield" className="block text-[12px] font-medium text-[#49524e] mb-1">
                      Market Yield (%)
                    </label>
                    <input
                      id="market-yield"
                      type="number"
                      step="0.0001"
                      disabled={priceOffCurve}
                      value={form.marketYieldPct}
                      onChange={(e) => setForm({ ...form, marketYieldPct: e.target.value })}
                      className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white tabular-nums disabled:bg-[#f1eee6]"
                    />
                    <FieldError error={fieldErrors.marketYieldPct} />
                  </div>
                </div>

                {/* Price off Curve Controls */}
                <div className="border border-[#e2dfd7] rounded bg-[#faf9f6] p-2.5 space-y-2">
                  <label className="flex items-center gap-2 text-[12px] font-medium text-[#171a19] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={priceOffCurve}
                      onChange={(e) => setPriceOffCurve(e.target.checked)}
                      className="accent-[#1d5a47]"
                    />
                    <span>Price off {form.currency} yield curve (+ spread)</span>
                  </label>
                  {priceOffCurve && (
                    <div className="grid grid-cols-2 gap-2 pt-1">
                      <div>
                        <label htmlFor="curve-method" className="block text-[11px] text-[#49524e] mb-0.5">
                          Interpolation
                        </label>
                        <select
                          id="curve-method"
                          value={curveMethod}
                          onChange={(e) =>
                            setCurveMethod(e.target.value as CurveInterpolationMethod)
                          }
                          className="w-full px-2 py-1 text-[12px] rounded border border-[#cfc9bc] bg-white"
                        >
                          <option value="LINEAR_ZERO">Linear Zero</option>
                          <option value="LOG_LINEAR_DF">Log-Linear DF</option>
                        </select>
                      </div>
                      <div>
                        <label htmlFor="curve-spread" className="block text-[11px] text-[#49524e] mb-0.5">
                          Spread (bps)
                        </label>
                        <input
                          id="curve-spread"
                          type="number"
                          step="1"
                          value={curveSpreadBps}
                          onChange={(e) => setCurveSpreadBps(e.target.value)}
                          className="w-full px-2 py-1 text-[12px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                        />
                      </div>
                    </div>
                  )}
                </div>

                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label htmlFor="issue-date" className="block text-[11px] font-medium text-[#49524e] mb-1">
                      Issue Date
                    </label>
                    <input
                      id="issue-date"
                      type="date"
                      value={form.issueDate}
                      onChange={(e) => setForm({ ...form, issueDate: e.target.value })}
                      className="w-full px-2 py-1.5 text-[12px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                    />
                  </div>
                  <div>
                    <label htmlFor="settlement-date" className="block text-[11px] font-medium text-[#49524e] mb-1">
                      Settlement
                    </label>
                    <input
                      id="settlement-date"
                      type="date"
                      value={form.settlementDate}
                      onChange={(e) => setForm({ ...form, settlementDate: e.target.value })}
                      className="w-full px-2 py-1.5 text-[12px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                    />
                  </div>
                  <div>
                    <label htmlFor="maturity-date" className="block text-[11px] font-medium text-[#49524e] mb-1">
                      Maturity
                    </label>
                    <input
                      id="maturity-date"
                      type="date"
                      value={form.maturityDate}
                      onChange={(e) => setForm({ ...form, maturityDate: e.target.value })}
                      className="w-full px-2 py-1.5 text-[12px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                    />
                  </div>
                </div>
                {(fieldErrors.settlementDate || fieldErrors.maturityDate) && (
                  <FieldError error={fieldErrors.settlementDate || fieldErrors.maturityDate} />
                )}

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="frequency" className="block text-[12px] font-medium text-[#49524e] mb-1">
                      Coupon Frequency
                    </label>
                    <select
                      id="frequency"
                      value={form.paymentFrequency}
                      onChange={(e) =>
                        setForm({ ...form, paymentFrequency: e.target.value as PaymentFrequency })
                      }
                      className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
                    >
                      <option value="ANNUAL">Annual (1/yr)</option>
                      <option value="SEMI_ANNUAL">Semi-Annual (2/yr)</option>
                      <option value="QUARTERLY">Quarterly (4/yr)</option>
                      <option value="MONTHLY">Monthly (12/yr)</option>
                    </select>
                  </div>

                  <div>
                    <label htmlFor="day-count" className="block text-[12px] font-medium text-[#49524e] mb-1">
                      Day-Count Convention
                    </label>
                    <select
                      id="day-count"
                      value={form.dayCountConvention}
                      onChange={(e) =>
                        setForm({
                          ...form,
                          dayCountConvention: e.target.value as DayCountConvention,
                        })
                      }
                      className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
                    >
                      <option value="ACT/ACT_ISDA">Actual/Actual (ISDA)</option>
                      <option value="ACT/365_FIXED">Actual/365 Fixed</option>
                      <option value="ACT/360">Actual/360</option>
                      <option value="30/360_US">30/360 US</option>
                      <option value="30E/360">30E/360 (Eurobond Basis)</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label htmlFor="coupon-type" className="block text-[11px] font-medium text-[#49524e] mb-1">
                      Structure
                    </label>
                    <select
                      id="coupon-type"
                      value={form.couponType}
                      onChange={(e) =>
                        setForm({
                          ...form,
                          couponType: e.target.value as CouponType,
                          couponRatePct: e.target.value === "ZERO_COUPON" ? "0" : form.couponRatePct,
                        })
                      }
                      className="w-full px-2 py-1.5 text-[12px] rounded border border-[#cfc9bc] bg-white"
                    >
                      <option value="FIXED">Fixed</option>
                      <option value="ZERO_COUPON">Zero</option>
                    </select>
                  </div>

                  <div>
                    <label htmlFor="compounding" className="block text-[11px] font-medium text-[#49524e] mb-1">
                      Discounting
                    </label>
                    <select
                      id="compounding"
                      value={form.compoundingConvention}
                      onChange={(e) =>
                        setForm({
                          ...form,
                          compoundingConvention: e.target.value as CompoundingConvention,
                        })
                      }
                      className="w-full px-2 py-1.5 text-[12px] rounded border border-[#cfc9bc] bg-white"
                    >
                      <option value="PERIODIC">Periodic</option>
                      <option value="DATE_EXACT">Date-Exact</option>
                    </select>
                  </div>

                  <div>
                    <label htmlFor="calendar" className="block text-[11px] font-medium text-[#49524e] mb-1">
                      Calendar
                    </label>
                    <select
                      id="calendar"
                      value={form.calendar}
                      onChange={(e) => {
                        const nextCal = e.target.value as HolidayCalendar;
                        setForm({
                          ...form,
                          calendar: nextCal,
                          businessDayConvention:
                            nextCal === "NONE"
                              ? "UNADJUSTED"
                              : form.businessDayConvention === "UNADJUSTED"
                                ? "MODIFIED_FOLLOWING"
                                : form.businessDayConvention,
                        });
                      }}
                      className="w-full px-2 py-1.5 text-[12px] rounded border border-[#cfc9bc] bg-white"
                    >
                      <option value="NONE">None</option>
                      <option value="WEEKENDS_ONLY">Weekends</option>
                      <option value="INDIA">India</option>
                      <option value="US">US</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-2 items-end">
                  <div>
                    <label htmlFor="stub-type" className="block text-[11px] font-medium text-[#49524e] mb-1">
                      Stub Policy
                    </label>
                    <select
                      id="stub-type"
                      value={form.stubType}
                      onChange={(e) => setForm({ ...form, stubType: e.target.value as StubType })}
                      className="w-full px-2 py-1.5 text-[12px] rounded border border-[#cfc9bc] bg-white"
                    >
                      <option value="AUTO_SHORT_FIRST">Auto Short 1st</option>
                      <option value="SHORT_FIRST">Short 1st</option>
                      <option value="LONG_FIRST">Long 1st</option>
                      <option value="SHORT_LAST">Short Last</option>
                      <option value="LONG_LAST">Long Last</option>
                    </select>
                  </div>

                  <div>
                    <label htmlFor="ex-coupon-days" className="block text-[11px] font-medium text-[#49524e] mb-1">
                      Ex-Coupon Days
                    </label>
                    <input
                      id="ex-coupon-days"
                      type="number"
                      min="0"
                      max="30"
                      step="1"
                      value={form.exCouponDays}
                      onChange={(e) => setForm({ ...form, exCouponDays: e.target.value })}
                      className="w-full px-2 py-1.5 text-[12px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                    />
                    <FieldError error={fieldErrors.exCouponDays} />
                  </div>

                  <div className="pb-1">
                    <label className="flex items-center gap-1.5 text-[11px] text-[#49524e] cursor-pointer">
                      <input
                        type="checkbox"
                        checked={form.endOfMonth}
                        onChange={(e) => setForm({ ...form, endOfMonth: e.target.checked })}
                        className="accent-[#1d5a47]"
                      />
                      <span>EOM Rule</span>
                    </label>
                  </div>
                </div>

                {form.calendar !== "NONE" && (
                  <div>
                    <label htmlFor="bdc-input" className="block text-[11px] font-medium text-[#49524e] mb-1">
                      Business-Day Adjustment
                    </label>
                    <select
                      id="bdc-input"
                      value={form.businessDayConvention}
                      onChange={(e) =>
                        setForm({
                          ...form,
                          businessDayConvention: e.target.value as BusinessDayConvention,
                        })
                      }
                      className="w-full px-2 py-1.5 text-[12px] rounded border border-[#cfc9bc] bg-white"
                    >
                      <option value="MODIFIED_FOLLOWING">Modified Following</option>
                      <option value="FOLLOWING">Following</option>
                      <option value="PRECEDING">Preceding</option>
                      {form.businessDayConvention === "WEEKEND_MODIFIED_FOLLOWING" && (
                        <option value="WEEKEND_MODIFIED_FOLLOWING">Weekend Modified Following</option>
                      )}
                      {form.businessDayConvention === "WEEKEND_FOLLOWING" && (
                        <option value="WEEKEND_FOLLOWING">Weekend Following</option>
                      )}
                    </select>
                  </div>
                )}

                {/* Pricing Action Buttons (explicitly separate from instrument CRUD) */}
                <div className="pt-2 border-t border-[#e2dfd7] flex items-center gap-2">
                  <button
                    type="submit"
                    disabled={calculating || hasClientErrors}
                    className="flex-1 py-2 px-4 rounded text-[13px] font-medium bg-[#1d5a47] text-white hover:bg-[#154536] disabled:opacity-50 cursor-pointer"
                  >
                    {calculating ? "Calculating..." : "Calculate Price"}
                  </button>
                  <button
                    type="button"
                    disabled={savingCalc || hasClientErrors}
                    onClick={handleSaveCalculationOnly}
                    title="Persist current pricing calculation snapshot to Overview history"
                    className="inline-flex items-center gap-1.5 py-2 px-3 rounded text-[12px] font-medium border border-[#cfc9bc] bg-white text-[#171a19] hover:bg-[#f1eee6] disabled:opacity-50 cursor-pointer"
                  >
                    <BookmarkCheck className="w-3.5 h-3.5 text-[#1d5a47]" />
                    {savingCalc ? "Saving..." : "Save Calc"}
                  </button>
                </div>
              </form>
            </Panel>

            {/* YTM Solver Panel */}
            <Panel
              title="Yield to Maturity Solver"
              subtitle="Bracketed safeguarded Newton-Bisection inversion"
            >
              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label htmlFor="ytm-target-price" className="block text-[12px] font-medium text-[#49524e] mb-1">
                      Target Price ({form.currency})
                    </label>
                    <input
                      id="ytm-target-price"
                      type="number"
                      step="0.0001"
                      value={targetPrice}
                      onChange={(e) => setTargetPrice(e.target.value)}
                      className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white tabular-nums"
                    />
                  </div>
                  <div>
                    <label htmlFor="ytm-price-type" className="block text-[12px] font-medium text-[#49524e] mb-1">
                      Price Basis
                    </label>
                    <select
                      id="ytm-price-type"
                      value={targetPriceType}
                      onChange={(e) => setTargetPriceType(e.target.value as PriceType)}
                      className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
                    >
                      <option value="CLEAN">Clean Price</option>
                      <option value="DIRTY">Dirty Price</option>
                    </select>
                  </div>
                </div>

                <button
                  type="button"
                  disabled={solvingYtm || hasClientErrors || !targetPrice}
                  onClick={() => void handleSolveYtm()}
                  className="w-full py-1.5 px-3 rounded text-[12px] font-medium border border-[#1d5a47] text-[#1d5a47] bg-[#eaf2ee] hover:bg-[#dceae3] disabled:opacity-50 cursor-pointer"
                >
                  {solvingYtm ? "Solving YTM..." : "Solve Yield to Maturity"}
                </button>

                {ytmError && <NoticeBanner tone="error" message={ytmError} />}

                {ytmResult && (
                  <div className="border border-[#e2dfd7] rounded bg-[#faf9f6] p-3 space-y-2 text-[12px]">
                    <div className="flex items-center justify-between">
                      <span className="text-[#6f7773]">Solved YTM</span>
                      <span className="text-[16px] font-semibold text-[#1d5a47] tabular-nums">
                        {formatNumber(ytmResult.ytm_pct, 4)}%
                      </span>
                    </div>
                    <div className="flex items-center justify-between tabular-nums">
                      <span className="text-[#6f7773]">Iterations / Residual</span>
                      <span>
                        {ytmResult.iterations} iters ({ytmResult.price_residual})
                      </span>
                    </div>
                    <div className="flex items-center justify-between tabular-nums">
                      <span className="text-[#6f7773]">Recalculated Clean</span>
                      <span>{formatCurrencyValue(ytmResult.recalculated_clean_price, form.currency)}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        const nextPct = Number(ytmResult.ytm_pct).toFixed(4);
                        const updatedForm = { ...form, marketYieldPct: nextPct };
                        setForm(updatedForm);
                        void runCalculation(updatedForm, false);
                      }}
                      className="w-full mt-1 py-1 px-2.5 rounded text-[11px] font-medium bg-white border border-[#cfc9bc] hover:bg-[#f1eee6]"
                    >
                      Apply Solved YTM to Workbench
                    </button>
                  </div>
                )}
              </div>
            </Panel>
          </div>

          {/* Right Column: Valuation Outputs, Duration/Convexity, Explainability & Cash Flows */}
          <div className="xl:col-span-8 space-y-4">
            {pricing ? (
              <>
                <Panel
                  title={`${pricing.bond.name} (${pricing.bond.bond_id})`}
                  subtitle={`${pricing.bond.issuer} • ${formatFrequency(pricing.bond.payment_frequency)} • ${formatDayCount(pricing.bond.day_count_convention)}`}
                  actions={
                    <span
                      className={`px-2.5 py-0.5 rounded text-[12px] font-medium border ${
                        pricing.explanation.price_classification.includes("Premium")
                          ? "bg-[#eaf2ee] text-[#154536] border-[#b8d3c8]"
                          : pricing.explanation.price_classification.includes("Discount")
                            ? "bg-[#fbf4e4] text-[#865913] border-[#e3cfa0]"
                            : "bg-[#f1eee6] text-[#171a19] border-[#cfc9bc]"
                      }`}
                    >
                      {pricing.explanation.price_classification}
                    </span>
                  }
                >
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                    <MetricCell
                      label="Clean Price"
                      value={formatCurrencyValue(pricing.clean_price, pricing.bond.currency)}
                      subtext={`PV Sum − Accrued Interest`}
                      accent="primary"
                    />
                    <MetricCell
                      label="Dirty Price"
                      value={formatCurrencyValue(pricing.dirty_price, pricing.bond.currency)}
                      subtext={`Coupon PV ${formatCurrencyValue(pricing.total_coupon_pv, pricing.bond.currency)} + Principal PV ${formatCurrencyValue(pricing.principal_pv, pricing.bond.currency)}`}
                    />
                    <MetricCell
                      label="Accrued Interest"
                      value={formatCurrencyValue(pricing.accrued_interest, pricing.bond.currency)}
                      subtext={
                        pricing.accrued_details.is_ex_coupon
                          ? `Ex-coupon window (${pricing.accrued_details.accrued_days} days)`
                          : pricing.accrued_details.is_on_coupon_date
                            ? "Settles on coupon date (0 days)"
                            : `${pricing.accrued_details.accrued_days} / ${pricing.accrued_details.period_days} days`
                      }
                    />
                    <MetricCell
                      label="Price per 100 Face"
                      value={formatNumber(pricing.price_per_100, 4)}
                      subtext={`Dirty per 100: ${formatNumber(pricing.dirty_price_per_100, 4)}`}
                    />
                    <MetricCell
                      label="Yield to Maturity (Applied)"
                      value={`${formatNumber(pricing.market_yield_pct, 4)}%`}
                      subtext={`Coupon Rate: ${formatNumber(pricing.bond.coupon_rate_pct, 4)}%`}
                    />
                    <MetricCell
                      label="Macaulay Duration"
                      value={`${formatNumber(pricing.macaulay_duration, 4)} yrs`}
                      subtext="PV-weighted cash-flow time"
                    />
                    <MetricCell
                      label="Modified Duration"
                      value={`${formatNumber(pricing.modified_duration, 4)} yrs`}
                      subtext="First-order yield sensitivity"
                    />
                    <MetricCell
                      label="Convexity"
                      value={formatNumber(pricing.convexity, 4)}
                      subtext="Second-order curvature"
                    />
                    <MetricCell
                      label="DV01 (1 bp value)"
                      value={formatCurrencyValue(pricing.dv01, pricing.bond.currency, 4)}
                      subtext="Dirty price move per 1 bp"
                    />
                  </div>
                  <div className="mt-3 rounded border border-[#e2dfd7] bg-[#faf9f6] px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-[12px]">
                    <div>
                      <span className="font-semibold text-[#171a19]">Price Elasticity of Yield (ε_y):</span>{" "}
                      <span className="font-mono-code text-[#49524e]">(dP/P)/(dy/y) = −ModDur × y</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-4 tabular-nums">
                      <span>
                        Analytic:{" "}
                        <strong className="font-mono-code text-[#1d5a47]">
                          {formatNumber(pricing.price_elasticity_of_yield_analytic, 6)}
                        </strong>
                      </span>
                      <span>
                        Numerical Repricing:{" "}
                        <strong className="font-mono-code text-[#171a19]">
                          {pricing.price_elasticity_of_yield_numerical != null
                            ? formatNumber(pricing.price_elasticity_of_yield_numerical, 6)
                            : "N/A (y = 0)"}
                        </strong>
                      </span>
                      {pricing.price_elasticity_of_yield_diff != null && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-[#eaf2ee] text-[#154536] border border-[#cde0d7]">
                          |Δ| = {formatNumber(pricing.price_elasticity_of_yield_diff, 8)}
                        </span>
                      )}
                    </div>
                  </div>
                </Panel>

                {/* Signature Feature: Explainable Pricing */}
                <Panel
                  title="How this price was calculated"
                  subtitle="Deterministic rule-based pricing audit and reconciliation"
                  actions={
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={handleExportCsv}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 text-[12px] font-medium rounded border border-[#cfc9bc] bg-white hover:bg-[#f1eee6] cursor-pointer"
                      >
                        <Download className="w-3.5 h-3.5" />
                        Export CSV
                      </button>
                      <button
                        type="button"
                        onClick={() => setExplainExpanded(!explainExpanded)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 text-[12px] font-medium rounded border border-[#e2dfd7] bg-[#faf9f6] hover:bg-[#f1eee6] cursor-pointer"
                      >
                        {explainExpanded ? (
                          <>
                            <ChevronDown className="w-3.5 h-3.5" /> Hide
                          </>
                        ) : (
                          <>
                            <ChevronRight className="w-3.5 h-3.5" /> Expand
                          </>
                        )}
                      </button>
                    </div>
                  }
                >
                  <p className="text-[13px] text-[#171a19] leading-relaxed bg-[#faf9f6] border border-[#e2dfd7] rounded p-3">
                    {pricing.explanation.summary_text}
                  </p>

                  {explainExpanded && (
                    <div className="mt-4 space-y-4">
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div>
                          <h3 className="text-[12px] font-semibold text-[#49524e] mb-2">
                            Calculation Steps
                          </h3>
                          <ul className="space-y-1.5 text-[12px] text-[#171a19]">
                            {pricing.explanation.steps.map((step, i) => (
                              <li
                                key={i}
                                className="border-l-2 border-[#1d5a47] pl-2.5 py-0.5 tabular-nums"
                              >
                                {step}
                              </li>
                            ))}
                          </ul>
                        </div>

                        <div className="space-y-3">
                          <h3 className="text-[12px] font-semibold text-[#49524e]">
                            Accrued Interest &amp; Price Identity
                          </h3>
                          <div className="border border-[#e2dfd7] rounded bg-[#faf9f6] p-3 text-[12px] space-y-1.5 tabular-nums">
                            <div className="flex justify-between">
                              <span className="text-[#6f7773]">Previous Coupon Date</span>
                              <span>{pricing.accrued_details.previous_coupon_date}</span>
                            </div>
                            <div className="flex justify-between">
                              <span className="text-[#6f7773]">Next Coupon Date</span>
                              <span>{pricing.accrued_details.next_coupon_date}</span>
                            </div>
                            <div className="flex justify-between">
                              <span className="text-[#6f7773]">Accrued Year Fraction</span>
                              <span>{formatNumber(pricing.accrued_details.accrued_year_fraction, 6)}</span>
                            </div>
                            <div className="flex justify-between">
                              <span className="text-[#6f7773]">Dirty = Clean + Accrued</span>
                              <span className="font-medium">
                                {formatCurrencyValue(pricing.dirty_price, pricing.bond.currency)} ={" "}
                                {formatCurrencyValue(pricing.clean_price, pricing.bond.currency)} +{" "}
                                {formatCurrencyValue(pricing.accrued_interest, pricing.bond.currency)}
                              </span>
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                  )}
                </Panel>

                {/* Cash-Flow Schedule & Discounting Table */}
                <Panel
                  title="Cash-Flow Schedule & Discounting Breakdown"
                  subtitle={`${pricing.cash_flows.length} future cash flows ordered chronologically`}
                >
                  <div className="overflow-x-auto">
                    <table className="w-full text-left border-collapse text-[12px]">
                      <thead>
                        <tr className="border-b border-[#cfc9bc] text-[#49524e] bg-[#faf9f6]">
                          <th className="py-2 px-2.5 font-medium" title="Payment Number">Payment #</th>
                          <th className="py-2 px-2.5 font-medium">Payment Date</th>
                          <th className="py-2 px-2.5 font-medium">Accrual Period</th>
                          <th className="py-2 px-2.5 font-medium text-right">Year Frac</th>
                          <th className="py-2 px-2.5 font-medium text-right">Coupon</th>
                          <th className="py-2 px-2.5 font-medium text-right">Principal</th>
                          <th className="py-2 px-2.5 font-medium text-right">Total CF</th>
                          <th className="py-2 px-2.5 font-medium text-right">Discount Factor</th>
                          <th className="py-2 px-2.5 font-medium text-right">Present Value</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#e2dfd7] tabular-nums">
                        {pricing.cash_flows.map((cf) => (
                          <tr key={cf.period_index} className="hover:bg-[#faf9f6]">
                            <td className="py-1.5 px-2.5 text-[#6f7773]">
                              {cf.period_index}
                              {cf.is_stub && (
                                <span className="ml-1 text-[10px] px-1 py-0.2 bg-[#fbf4e4] text-[#865913] rounded">
                                  stub
                                </span>
                              )}
                            </td>
                            <td className="py-1.5 px-2.5 font-medium">{cf.payment_date}</td>
                            <td className="py-1.5 px-2.5 text-[#6f7773]">
                              {cf.accrual_start_date} → {cf.accrual_end_date}
                            </td>
                            <td className="py-1.5 px-2.5 text-right">
                              {formatNumber(cf.accrual_year_fraction, 6)}
                            </td>
                            <td className="py-1.5 px-2.5 text-right">
                              {formatNumber(cf.coupon_amount, 2)}
                            </td>
                            <td className="py-1.5 px-2.5 text-right">
                              {formatNumber(cf.principal_amount, 2)}
                            </td>
                            <td className="py-1.5 px-2.5 text-right font-medium">
                              {formatNumber(cf.total_cash_flow, 2)}
                            </td>
                            <td className="py-1.5 px-2.5 text-right text-[#49524e]">
                              {formatNumber(cf.discount_factor, 6)}
                            </td>
                            <td className="py-1.5 px-2.5 text-right font-medium text-[#1d5a47]">
                              {formatNumber(cf.present_value, 2)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                      <tfoot>
                        <tr className="border-t-2 border-[#cfc9bc] bg-[#f1eee6] font-semibold tabular-nums">
                          <td className="py-2 px-2.5" colSpan={4}>
                            Totals (Dirty PV Reconciliation)
                          </td>
                          <td className="py-2 px-2.5 text-right" colSpan={3}>
                            Coupon PV: {formatCurrencyValue(pricing.total_coupon_pv, pricing.bond.currency)}
                          </td>
                          <td className="py-2 px-2.5 text-right">
                            Principal PV: {formatCurrencyValue(pricing.principal_pv, pricing.bond.currency)}
                          </td>
                          <td className="py-2 px-2.5 text-right text-[#1d5a47]">
                            {formatCurrencyValue(pricing.dirty_price, pricing.bond.currency)}
                          </td>
                        </tr>
                      </tfoot>
                    </table>
                  </div>
                </Panel>
              </>
            ) : (
              <LoadingBlock label="Run Calculate Price to inspect valuation and cash flows." />
            )}
          </div>
        </div>
      )}

      {/* + New Bond / Duplicate / Save As New Modal */}
      {modalState && (
        <BondFormModal
          mode={modalState.mode}
          initialDraft={modalState.draft}
          existingBondIds={bonds.map((b) => b.bond_id)}
          onClose={() => setModalState(null)}
          onCreated={(created, yieldPct) => void handleCreatedBond(created, yieldPct)}
        />
      )}

      {/* Confirm Save Changes Dialog */}
      {confirmSaveEditOpen && selectedRecord && (
        <ConfirmDialog
          title="Save Changes to Existing Bond"
          message={`Overwrite saved terms for '${selectedRecord.bond_id}' (${selectedRecord.name}) in SQLite? If you want to keep the original instrument untouched, choose Cancel and click Save As New instead.`}
          confirmLabel="Confirm Save Changes"
          tone="primary"
          busy={mutatingBond}
          onConfirm={() => void handleConfirmSaveChanges()}
          onCancel={() => setConfirmSaveEditOpen(false)}
        />
      )}

      {/* Confirm Delete Bond Dialog */}
      {confirmDeleteOpen && selectedRecord && (
        <ConfirmDialog
          title="Delete Bond Instrument"
          message={`Permanently delete instrument '${selectedRecord.bond_id}' (${selectedRecord.name}) from the local SQLite database? Unrelated instruments, market yields, and audit logs will remain intact.`}
          confirmLabel="Delete Instrument"
          tone="danger"
          busy={mutatingBond}
          onConfirm={() => void handleConfirmDeleteBond()}
          onCancel={() => setConfirmDeleteOpen(false)}
        />
      )}
    </div>
  );
}
