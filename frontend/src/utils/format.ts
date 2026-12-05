import type { Currency, DayCountConvention, PaymentFrequency } from "../types/bondiq";

const CURRENCY_SYMBOLS: Record<Currency, string> = {
  INR: "₹",
  USD: "$",
  EUR: "€",
  GBP: "£",
  JPY: "¥",
  SGD: "S$",
};

export function currencySymbol(currency: string): string {
  return CURRENCY_SYMBOLS[currency as Currency] ?? `${currency} `;
}

export function formatCurrencyValue(
  value: string | number | null | undefined,
  currency: string,
  decimals?: number
): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = Number(value);
  if (Number.isNaN(num)) return "—";
  const dp = decimals ?? (currency === "JPY" ? 0 : 2);
  const formatted = num.toLocaleString("en-US", {
    minimumFractionDigits: dp,
    maximumFractionDigits: dp,
  });
  return `${currencySymbol(currency)}${formatted}`;
}

export function formatNumber(
  value: string | number | null | undefined,
  decimals = 4
): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = Number(value);
  if (Number.isNaN(num)) return "—";
  return num.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function formatPctFromDecimal(
  value: string | number | null | undefined,
  decimals = 2
): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = Number(value);
  if (Number.isNaN(num)) return "—";
  return `${(num * 100).toFixed(decimals)}%`;
}

export function formatFrequency(freq: PaymentFrequency | string): string {
  switch (freq) {
    case "ANNUAL":
      return "Annual (1/yr)";
    case "SEMI_ANNUAL":
      return "Semi-Annual (2/yr)";
    case "QUARTERLY":
      return "Quarterly (4/yr)";
    case "MONTHLY":
      return "Monthly (12/yr)";
    default:
      return freq;
  }
}

export function formatDayCount(dcc: DayCountConvention | string): string {
  switch (dcc) {
    case "ACT/ACT_ISDA":
      return "Actual/Actual (ISDA)";
    case "ACT/360":
      return "Actual/360";
    case "ACT/365_FIXED":
      return "Actual/365 Fixed";
    case "30/360_US":
      return "30/360 US";
    case "30E/360":
      return "30E/360 (Eurobond Basis)";
    default:
      return dcc;
  }
}

export function formatTimestampShort(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-US", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function downloadTextFile(filename: string, content: string, mimeType = "text/csv;charset=utf-8"): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
