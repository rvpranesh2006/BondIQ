import { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  Calculator,
  Database,
  LayoutDashboard,
  Menu,
  SlidersHorizontal,
  TrendingUp,
  X,
} from "lucide-react";
import { bondiqApi } from "../services/api";
import type { HealthResponse } from "../types/bondiq";

const NAV_ITEMS = [
  { to: "/", label: "Bond Pricing Workbench", icon: Calculator, end: true },
  { to: "/overview", label: "Overview", icon: LayoutDashboard, end: false },
  { to: "/stress-testing", label: "Yield Stress Testing", icon: TrendingUp, end: false },
  { to: "/market-data", label: "Market Data", icon: Database, end: false },
  { to: "/demand", label: "Demand Analysis", icon: SlidersHorizontal, end: false },
  { to: "/system", label: "Test & System Info", icon: Activity, end: false },
];

export function LayoutShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState(false);

  useEffect(() => {
    let active = true;
    bondiqApi
      .getHealth()
      .then((res) => {
        if (active) {
          setHealth(res);
          setHealthError(false);
        }
      })
      .catch(() => {
        if (active) setHealthError(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const navContent = (
    <div className="flex flex-col h-full">
      <div className="px-4 py-4 border-b border-[#e2dfd7]">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-[16px] font-semibold tracking-[-0.02em] text-[#171a19]">
              BondIQ
            </div>
            <div className="text-[11px] text-[#6f7773]">
              Fixed-Income Pricing Engine
            </div>
          </div>
          <span className="text-[10px] font-mono-code px-1.5 py-0.5 rounded bg-[#eaf2ee] text-[#1d5a47] border border-[#b8d3c8]">
            v1.0
          </span>
        </div>
      </div>

      <nav className="flex-1 px-2.5 py-3 space-y-0.5" aria-label="Primary Navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 px-3 py-2 rounded text-[13px] transition-colors ${
                  isActive
                    ? "bg-[#eaf2ee] text-[#154536] font-medium border border-[#b8d3c8]"
                    : "text-[#49524e] hover:bg-[#e8e4da] hover:text-[#171a19] border border-transparent"
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0" strokeWidth={1.75} />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="px-4 py-3 border-t border-[#e2dfd7] text-[11px] text-[#6f7773] space-y-1">
        <div className="flex items-center justify-between">
          <span>Engine API</span>
          {health ? (
            <span className="inline-flex items-center gap-1.5 text-[#1d5a47] font-medium">
              <span className="w-1.5 h-1.5 rounded-full bg-[#1d5a47]" />
              Online
            </span>
          ) : healthError ? (
            <span className="inline-flex items-center gap-1.5 text-[#9f3524] font-medium">
              <span className="w-1.5 h-1.5 rounded-full bg-[#9f3524]" />
              Offline
            </span>
          ) : (
            <span>Checking...</span>
          )}
        </div>
        {health && (
          <div className="flex items-center justify-between tabular-nums">
            <span>Local Instruments</span>
            <span className="text-[#171a19] font-medium">{health.bonds_count}</span>
          </div>
        )}
        <div className="pt-1 text-[10px] text-[#6f7773]">
          Decimal DCF • /api/v1
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-[#f7f5f0] text-[#171a19]">
      {/* Mobile / Tablet Top Header */}
      <header className="lg:hidden flex items-center justify-between px-4 py-2.5 bg-[#f1eee6] border-b border-[#e2dfd7]">
        <div className="flex items-center gap-2">
          <span className="text-[15px] font-semibold text-[#171a19]">BondIQ</span>
          <span className="text-[11px] text-[#6f7773]">Fixed-Income Analytics</span>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(!mobileOpen)}
          className="p-1.5 rounded border border-[#cfc9bc] bg-white text-[#171a19]"
          aria-label="Toggle navigation menu"
        >
          {mobileOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
        </button>
      </header>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <aside className="lg:hidden bg-[#f1eee6] border-b border-[#e2dfd7]">
          {navContent}
        </aside>
      )}

      {/* Desktop Compact Sidebar */}
      <aside className="hidden lg:block w-60 shrink-0 bg-[#f1eee6] border-r border-[#e2dfd7] sticky top-0 h-screen">
        {navContent}
      </aside>

      {/* Main Analytical Workspace */}
      <main className="flex-1 min-w-0 px-4 py-5 md:px-6 lg:px-8 max-w-[1360px]">
        <Outlet />
      </main>
    </div>
  );
}
