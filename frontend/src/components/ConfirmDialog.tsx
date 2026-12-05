import { X } from "lucide-react";

export function ConfirmDialog({
  title,
  message,
  confirmLabel,
  tone = "primary",
  busy = false,
  onConfirm,
  onCancel,
}: {
  title: string;
  message: string;
  confirmLabel: string;
  tone?: "primary" | "danger";
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const btnStyle =
    tone === "danger"
      ? "bg-[#9f3524] hover:bg-[#7c2518] text-white"
      : "bg-[#1d5a47] hover:bg-[#154536] text-white";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
    >
      <div className="bg-white border border-[#cfc9bc] rounded-md w-full max-w-md">
        <div className="px-4 py-3 border-b border-[#e2dfd7] flex items-center justify-between bg-[#faf9f6] rounded-t-md">
          <h2 id="confirm-dialog-title" className="text-[15px] font-semibold text-[#171a19]">
            {title}
          </h2>
          <button
            type="button"
            onClick={onCancel}
            aria-label="Close confirmation"
            className="p-1 rounded border border-[#e2dfd7] bg-white text-[#49524e]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-4 text-[13px] text-[#49524e] leading-relaxed">{message}</div>
        <div className="px-4 py-3 border-t border-[#e2dfd7] flex items-center justify-end gap-2 bg-[#faf9f6] rounded-b-md">
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            className="px-3 py-1.5 rounded text-[12px] font-medium border border-[#cfc9bc] bg-white text-[#171a19] hover:bg-[#f1eee6]"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className={`px-3.5 py-1.5 rounded text-[12px] font-medium disabled:opacity-50 cursor-pointer ${btnStyle}`}
          >
            {busy ? "Working..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
