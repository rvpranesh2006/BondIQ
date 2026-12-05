import React, { useMemo, useState } from "react";
import { X } from "lucide-react";
import { ApiClientError, bondiqApi } from "../services/api";
import type {
  BondInput,
  BondRecord,
  BusinessDayConvention,
  CompoundingConvention,
  CouponType,
  Currency,
  DayCountConvention,
  HolidayCalendar,
  PaymentFrequency,
  StubType,
} from "../types/bondiq";
import { FieldError, NoticeBanner } from "./StatusPrimitives";

export interface BondModalDraft {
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
  calendar: HolidayCalendar;
  businessDayConvention: BusinessDayConvention;
  endOfMonth: boolean;
  stubType: StubType;
  exCouponDays: string;
  notes: string;
}

const BOND_ID_REGEX = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

function pctToDecimalString(pctStr: string): string {
  const num = Number(pctStr);
  if (!Number.isFinite(num)) return pctStr;
  return (num / 100).toFixed(8).replace(/\.?0+$/, "") || "0";
}

export function BondFormModal({
  mode,
  initialDraft,
  existingBondIds,
  onClose,
  onCreated,
}: {
  mode: "create" | "duplicate" | "saveAsNew";
  initialDraft: BondModalDraft;
  existingBondIds: string[];
  onClose: () => void;
  onCreated: (created: BondRecord, yieldPct: string) => void;
}) {
  const [draft, setDraft] = useState<BondModalDraft>(initialDraft);
  const [submitting, setSubmitting] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [touchedSubmit, setTouchedSubmit] = useState(false);

  const existingSet = useMemo(
    () => new Set(existingBondIds.map((id) => id.trim().toUpperCase())),
    [existingBondIds]
  );

  const errors = useMemo(() => {
    const errs: Record<string, string> = {};
    const trimmedId = draft.bondId.trim();
    if (!trimmedId) {
      errs.bondId = "Instrument / Bond ID is required.";
    } else if (!BOND_ID_REGEX.test(trimmedId)) {
      errs.bondId =
        "Use 1-64 characters starting with alphanumeric (letters, digits, '.', '_', '-').";
    } else if (existingSet.has(trimmedId.toUpperCase())) {
      errs.bondId = `Bond ID '${trimmedId}' already exists. Choose a unique identifier.`;
    }

    if (!draft.name.trim()) {
      errs.name = "Bond Name is required.";
    }
    if (!draft.issuer.trim()) {
      errs.issuer = "Issuer name is required.";
    }

    const face = Number(draft.faceValue);
    if (!draft.faceValue.trim() || !Number.isFinite(face) || face <= 0) {
      errs.faceValue = "Face Value must be a positive number (> 0).";
    }

    const coupon = Number(draft.couponRatePct);
    if (
      draft.couponType !== "ZERO_COUPON" &&
      (!draft.couponRatePct.trim() || !Number.isFinite(coupon) || coupon < 0 || coupon > 100)
    ) {
      errs.couponRatePct = "Coupon Rate must be between 0.00% and 100.00%.";
    }

    const mktYield = Number(draft.marketYieldPct);
    if (
      !draft.marketYieldPct.trim() ||
      !Number.isFinite(mktYield) ||
      mktYield < 0 ||
      mktYield > 100
    ) {
      errs.marketYieldPct = "Market Yield must be within supported bounds (0.00% to 100.00%).";
    }

    if (!draft.issueDate) errs.issueDate = "Issue Date is required.";
    if (!draft.settlementDate) errs.settlementDate = "Settlement Date is required.";
    if (!draft.maturityDate) errs.maturityDate = "Maturity Date is required.";

    if (draft.issueDate && draft.maturityDate && draft.issueDate >= draft.maturityDate) {
      errs.maturityDate = "Maturity Date must be strictly after Issue Date.";
    } else if (draft.issueDate && draft.maturityDate) {
      const [iy, im, id] = draft.issueDate.split("-").map(Number);
      const maxMat = new Date(Date.UTC(iy + 100, im - 1, id)).toISOString().slice(0, 10);
      if (draft.maturityDate > maxMat) {
        errs.maturityDate = "Maturity Date cannot exceed 100 years after Issue Date.";
      }
    }
    if (draft.issueDate && draft.settlementDate && draft.settlementDate < draft.issueDate) {
      errs.settlementDate = "Settlement Date cannot precede Issue Date.";
    }
    if (draft.maturityDate && draft.settlementDate && draft.settlementDate >= draft.maturityDate) {
      errs.settlementDate = "Settlement Date must be strictly before Maturity Date.";
    }
    const exDays = Number(draft.exCouponDays);
    if (
      draft.exCouponDays.trim() === "" ||
      !Number.isInteger(exDays) ||
      exDays < 0 ||
      exDays > 30
    ) {
      errs.exCouponDays = "Ex-Coupon Days must be an integer between 0 and 30.";
    }

    return errs;
  }, [draft, existingSet]);

  const hasErrors = Object.keys(errors).length > 0;

  const title =
    mode === "duplicate"
      ? "Duplicate Bond Instrument"
      : mode === "saveAsNew"
        ? "Save As New Bond"
        : "Create New Bond Instrument";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouchedSubmit(true);
    if (hasErrors) return;

    setSubmitting(true);
    setServerError(null);
    try {
      const payload: BondInput = {
        bond_id: draft.bondId.trim(),
        name: draft.name.trim(),
        issuer: draft.issuer.trim(),
        currency: draft.currency,
        face_value: draft.faceValue.trim(),
        coupon_rate:
          draft.couponType === "ZERO_COUPON"
            ? "0"
            : pctToDecimalString(draft.couponRatePct),
        issue_date: draft.issueDate,
        settlement_date: draft.settlementDate,
        maturity_date: draft.maturityDate,
        payment_frequency: draft.paymentFrequency,
        day_count_convention: draft.dayCountConvention,
        coupon_type: draft.couponType,
        compounding_convention: draft.compoundingConvention,
        business_day_convention:
          draft.calendar === "NONE" ? "UNADJUSTED" : draft.businessDayConvention,
        calendar: draft.calendar,
        end_of_month: draft.endOfMonth,
        stub_type: draft.stubType,
        ex_coupon_days: Math.max(0, Math.min(30, Math.trunc(Number(draft.exCouponDays) || 0))),
        is_synthetic: false,
        reference_yield: pctToDecimalString(draft.marketYieldPct),
        notes: draft.notes.trim(),
      };
      const created = await bondiqApi.createBond(payload);
      onCreated(created, draft.marketYieldPct.trim());
    } catch (err) {
      if (err instanceof ApiClientError) {
        setServerError(`${err.message} (${err.errorCode})`);
      } else {
        setServerError("Unable to save bond to backend database.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 overflow-y-auto"
      role="dialog"
      aria-modal="true"
      aria-labelledby="bond-modal-title"
    >
      <div className="bg-white border border-[#cfc9bc] rounded-md w-full max-w-2xl my-auto">
        <div className="px-5 py-3.5 border-b border-[#e2dfd7] flex items-center justify-between bg-[#faf9f6] rounded-t-md">
          <div>
            <h2 id="bond-modal-title" className="text-[16px] font-semibold text-[#171a19]">
              {title}
            </h2>
            <p className="text-[12px] text-[#6f7773]">
              Validates financial domain rules and persists directly to SQLite via /api/v1/bonds.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="p-1.5 rounded border border-[#e2dfd7] bg-white text-[#49524e] hover:text-[#171a19]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="p-5 space-y-4">
          {serverError && <NoticeBanner tone="error" title="Save Failed" message={serverError} />}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div>
              <label htmlFor="modal-bond-id" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Bond ID / Instrument ID *
              </label>
              <input
                id="modal-bond-id"
                type="text"
                value={draft.bondId}
                onChange={(e) => setDraft({ ...draft, bondId: e.target.value })}
                placeholder="e.g. CORP-2032-850"
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] font-mono-code"
              />
              <FieldError error={touchedSubmit || draft.bondId ? errors.bondId : undefined} />
            </div>

            <div>
              <label htmlFor="modal-bond-name" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Bond Name *
              </label>
              <input
                id="modal-bond-name"
                type="text"
                value={draft.name}
                onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                placeholder="e.g. Example Corp 8.50% 2032"
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc]"
              />
              <FieldError error={touchedSubmit ? errors.name : undefined} />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
            <div>
              <label htmlFor="modal-issuer" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Issuer *
              </label>
              <input
                id="modal-issuer"
                type="text"
                value={draft.issuer}
                onChange={(e) => setDraft({ ...draft, issuer: e.target.value })}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc]"
              />
              <FieldError error={touchedSubmit ? errors.issuer : undefined} />
            </div>

            <div>
              <label htmlFor="modal-currency" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Currency *
              </label>
              <select
                id="modal-currency"
                value={draft.currency}
                onChange={(e) => setDraft({ ...draft, currency: e.target.value as Currency })}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
              >
                {(["INR", "USD", "EUR", "GBP", "JPY", "SGD"] as Currency[]).map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="modal-face-value" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Face Value *
              </label>
              <input
                id="modal-face-value"
                type="number"
                step="any"
                value={draft.faceValue}
                onChange={(e) => setDraft({ ...draft, faceValue: e.target.value })}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] tabular-nums"
              />
              <FieldError error={errors.faceValue} />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div>
              <label htmlFor="modal-coupon-rate" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Coupon Rate (%) *
              </label>
              <input
                id="modal-coupon-rate"
                type="number"
                step="0.0001"
                disabled={draft.couponType === "ZERO_COUPON"}
                value={draft.couponType === "ZERO_COUPON" ? "0" : draft.couponRatePct}
                onChange={(e) => setDraft({ ...draft, couponRatePct: e.target.value })}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] tabular-nums disabled:bg-[#f1eee6]"
              />
              <FieldError error={errors.couponRatePct} />
            </div>

            <div>
              <label htmlFor="modal-market-yield" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Market Yield (%) *
              </label>
              <input
                id="modal-market-yield"
                type="number"
                step="0.0001"
                value={draft.marketYieldPct}
                onChange={(e) => setDraft({ ...draft, marketYieldPct: e.target.value })}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] tabular-nums"
              />
              <FieldError error={errors.marketYieldPct} />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
            <div>
              <label htmlFor="modal-issue-date" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Issue Date *
              </label>
              <input
                id="modal-issue-date"
                type="date"
                value={draft.issueDate}
                onChange={(e) => setDraft({ ...draft, issueDate: e.target.value })}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] tabular-nums"
              />
              <FieldError error={errors.issueDate} />
            </div>

            <div>
              <label htmlFor="modal-settlement-date" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Settlement Date *
              </label>
              <input
                id="modal-settlement-date"
                type="date"
                value={draft.settlementDate}
                onChange={(e) => setDraft({ ...draft, settlementDate: e.target.value })}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] tabular-nums"
              />
              <FieldError error={errors.settlementDate} />
            </div>

            <div>
              <label htmlFor="modal-maturity-date" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Maturity Date *
              </label>
              <input
                id="modal-maturity-date"
                type="date"
                value={draft.maturityDate}
                onChange={(e) => setDraft({ ...draft, maturityDate: e.target.value })}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] tabular-nums"
              />
              <FieldError error={errors.maturityDate} />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div>
              <label htmlFor="modal-frequency" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Coupon Frequency
              </label>
              <select
                id="modal-frequency"
                value={draft.paymentFrequency}
                onChange={(e) =>
                  setDraft({ ...draft, paymentFrequency: e.target.value as PaymentFrequency })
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
              <label htmlFor="modal-day-count" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Day-Count Convention
              </label>
              <select
                id="modal-day-count"
                value={draft.dayCountConvention}
                onChange={(e) =>
                  setDraft({ ...draft, dayCountConvention: e.target.value as DayCountConvention })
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

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
            <div>
              <label htmlFor="modal-coupon-structure" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Coupon Structure
              </label>
              <select
                id="modal-coupon-structure"
                value={draft.couponType}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    couponType: e.target.value as CouponType,
                    couponRatePct: e.target.value === "ZERO_COUPON" ? "0" : draft.couponRatePct,
                  })
                }
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
              >
                <option value="FIXED">Fixed Coupon</option>
                <option value="ZERO_COUPON">Zero Coupon</option>
              </select>
            </div>

            <div>
              <label htmlFor="modal-discounting" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Discounting Method
              </label>
              <select
                id="modal-discounting"
                value={draft.compoundingConvention}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    compoundingConvention: e.target.value as CompoundingConvention,
                  })
                }
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
              >
                <option value="PERIODIC">Periodic (Street)</option>
                <option value="DATE_EXACT">Date-Exact YF</option>
              </select>
            </div>

            <div>
              <label htmlFor="modal-calendar" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Business Calendar
              </label>
              <select
                id="modal-calendar"
                value={draft.calendar}
                onChange={(e) => {
                  const nextCal = e.target.value as HolidayCalendar;
                  setDraft({
                    ...draft,
                    calendar: nextCal,
                    businessDayConvention:
                      nextCal === "NONE"
                        ? "UNADJUSTED"
                        : draft.businessDayConvention === "UNADJUSTED"
                          ? "MODIFIED_FOLLOWING"
                          : draft.businessDayConvention,
                  });
                }}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
              >
                <option value="NONE">None (Unadjusted)</option>
                <option value="WEEKENDS_ONLY">Weekends Only (Sat/Sun)</option>
                <option value="INDIA">India Calendar</option>
                <option value="US">US Calendar</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
            <div>
              <label htmlFor="modal-stub-type" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Stub Period Policy
              </label>
              <select
                id="modal-stub-type"
                value={draft.stubType}
                onChange={(e) => setDraft({ ...draft, stubType: e.target.value as StubType })}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
              >
                <option value="AUTO_SHORT_FIRST">Auto (Short First)</option>
                <option value="SHORT_FIRST">Short First Stub</option>
                <option value="LONG_FIRST">Long First Stub</option>
                <option value="SHORT_LAST">Short Last Stub</option>
                <option value="LONG_LAST">Long Last Stub</option>
              </select>
            </div>

            <div>
              <label htmlFor="modal-ex-coupon" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Ex-Coupon Days (0–30)
              </label>
              <input
                id="modal-ex-coupon"
                type="number"
                min="0"
                max="30"
                step="1"
                value={draft.exCouponDays}
                onChange={(e) => setDraft({ ...draft, exCouponDays: e.target.value })}
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] tabular-nums"
              />
              <FieldError error={errors.exCouponDays} />
            </div>

            <div className="flex items-end pb-1.5">
              <label className="flex items-center gap-2 text-[12px] text-[#49524e] cursor-pointer">
                <input
                  type="checkbox"
                  checked={draft.endOfMonth}
                  onChange={(e) => setDraft({ ...draft, endOfMonth: e.target.checked })}
                  className="accent-[#1d5a47]"
                />
                <span>End-of-Month (EOM) rule</span>
              </label>
            </div>
          </div>

          {draft.calendar !== "NONE" && (
            <div>
              <label htmlFor="modal-bdc" className="block text-[12px] font-medium text-[#49524e] mb-1">
                Business-Day Adjustment
              </label>
              <select
                id="modal-bdc"
                value={draft.businessDayConvention}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    businessDayConvention: e.target.value as BusinessDayConvention,
                  })
                }
                className="w-full px-2.5 py-1.5 text-[13px] rounded border border-[#cfc9bc] bg-white"
              >
                <option value="MODIFIED_FOLLOWING">Modified Following</option>
                <option value="FOLLOWING">Following</option>
                <option value="PRECEDING">Preceding</option>
                {draft.businessDayConvention === "WEEKEND_MODIFIED_FOLLOWING" && (
                  <option value="WEEKEND_MODIFIED_FOLLOWING">Weekend Modified Following (Legacy)</option>
                )}
                {draft.businessDayConvention === "WEEKEND_FOLLOWING" && (
                  <option value="WEEKEND_FOLLOWING">Weekend Following (Legacy)</option>
                )}
              </select>
            </div>
          )}

          <div className="pt-2 border-t border-[#e2dfd7] flex items-center justify-end gap-2.5">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-1.5 rounded text-[13px] font-medium border border-[#cfc9bc] bg-white text-[#171a19] hover:bg-[#f1eee6]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || (touchedSubmit && hasErrors)}
              className="px-4 py-1.5 rounded text-[13px] font-medium bg-[#1d5a47] text-white hover:bg-[#154536] disabled:opacity-50 cursor-pointer"
            >
              {submitting ? "Saving Instrument..." : "Create & Persist Bond"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
