import React from "react";

export function Panel({
  title,
  subtitle,
  actions,
  children,
  className = "",
}: {
  title?: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`bg-white border border-[#e2dfd7] rounded-md ${className}`}
    >
      {(title || actions) && (
        <header className="px-4 py-3 border-b border-[#e2dfd7] flex flex-wrap items-center justify-between gap-2">
          <div>
            {title && (
              <h2 className="text-[14px] font-semibold text-[#171a19] tracking-[-0.01em]">
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="text-[12px] text-[#6f7773] mt-0.5">{subtitle}</p>
            )}
          </div>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function MetricCell({
  label,
  value,
  subtext,
  accent = "default",
}: {
  label: string;
  value: string;
  subtext?: string;
  accent?: "default" | "primary" | "danger" | "amber";
}) {
  const valueColor =
    accent === "primary"
      ? "text-[#1d5a47]"
      : accent === "danger"
        ? "text-[#9f3524]"
        : accent === "amber"
          ? "text-[#865913]"
          : "text-[#171a19]";

  return (
    <div className="border border-[#e2dfd7] rounded bg-[#faf9f6] px-3.5 py-2.5">
      <div className="text-[11px] font-medium text-[#6f7773]">{label}</div>
      <div
        className={`text-[18px] font-semibold tabular-nums tracking-[-0.015em] mt-0.5 ${valueColor}`}
      >
        {value}
      </div>
      {subtext && (
        <div className="text-[11px] text-[#6f7773] mt-0.5 tabular-nums">
          {subtext}
        </div>
      )}
    </div>
  );
}

export function ProvenanceBadge({ sourceType }: { sourceType: string }) {
  const normalized = sourceType.toLowerCase();
  if (normalized === "external_imported") {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium bg-[#eaf2ee] text-[#1d5a47] border border-[#b8d3c8]">
        External / Imported
      </span>
    );
  }
  if (normalized === "synthetic_demo") {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium bg-[#fbf4e4] text-[#865913] border border-[#e3cfa0]">
        Synthetic Demo Data
      </span>
    );
  }
  return (
    <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium bg-[#f1eee6] text-[#49524e] border border-[#cfc9bc]">
      Manual Demo
    </span>
  );
}

export function NoticeBanner({
  tone,
  title,
  message,
  action,
}: {
  tone: "info" | "error" | "warning" | "success";
  title?: string;
  message: string;
  action?: React.ReactNode;
}) {
  const styles =
    tone === "error"
      ? "bg-[#faedea] border-[#e5bfb8] text-[#7c2518]"
      : tone === "warning"
        ? "bg-[#fbf4e4] border-[#e3cfa0] text-[#70490d]"
        : tone === "success"
          ? "bg-[#eaf2ee] border-[#b8d3c8] text-[#154536]"
          : "bg-[#f1eee6] border-[#d4d0c7] text-[#353c39]";

  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`border rounded px-3.5 py-2.5 text-[13px] flex flex-wrap items-start justify-between gap-3 ${styles}`}
    >
      <div>
        {title && <div className="font-semibold text-[13px]">{title}</div>}
        <div className={title ? "mt-0.5" : ""}>{message}</div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

export function FieldError({ error }: { error?: string }) {
  if (!error) return null;
  return (
    <p className="text-[11px] text-[#9f3524] mt-1 font-medium">{error}</p>
  );
}

export function LoadingBlock({ label = "Calculating..." }: { label?: string }) {
  return (
    <div className="border border-[#e2dfd7] bg-white rounded-md p-6 text-center text-[13px] text-[#6f7773]">
      {label}
    </div>
  );
}
