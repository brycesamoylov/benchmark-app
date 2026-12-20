"use client";

import {
  BarChart3,
  Database,
  GitCompareArrows,
  LayoutDashboard,
  Menu,
  School,
  Settings2,
  Target,
  TrendingUp,
  X,
} from "lucide-react";
import { usePathname } from "next/navigation";
import { useState } from "react";
import Image from "next/image";
import { useApi } from "@/lib/api";
import type { DashboardContext } from "@/lib/types";
import { visibleNavigation, type AccessIdentity } from "@/lib/access";

export const navigation = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/setup/", label: "Setup & Import", icon: Settings2 },
  { href: "/performance/", label: "Performance", icon: BarChart3 },
  { href: "/nwea/", label: "NWEA Growth", icon: TrendingUp },
  { href: "/nwea-results/", label: "NWEA Results", icon: BarChart3 },
  { href: "/assessment-trends/", label: "Assessment Trends", icon: TrendingUp },
  { href: "/school-index/", label: "School Index", icon: BarChart3 },
  { href: "/school/", label: "School", icon: School },
  { href: "/compare/", label: "Compare", icon: GitCompareArrows },
  { href: "/authorizer-goals/", label: "Authorizer Goals", icon: Target },
  { href: "/goal-admin/", label: "Manage Goals", icon: Settings2 },
  { href: "/data/", label: "Data Status", icon: Database },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const { data: context } = useApi<DashboardContext>("/api/dashboard/context");
  const { data: access } = useApi<AccessIdentity>("/api/access/me");
  return (
    <div className="app-shell">
      <button
        className="mobile-menu"
        type="button"
        aria-label={open ? "Close navigation" : "Open navigation"}
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        {open ? <X size={20} /> : <Menu size={20} />}
      </button>
      <aside className={`sidebar ${open ? "sidebar-open" : ""}`}>
        <div className="brand-lockup">
          <Image className="brand-logo" src="/branding/cs-partners.png" alt="CS Partners" width={160} height={70} unoptimized />
          <span>
            <strong>Benchmark</strong>
          </span>
        </div>
        <nav aria-label="Primary navigation">
          {visibleNavigation(navigation, access).map(({ href, label, icon: Icon }) => {
            const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
            return (
              <a
                key={href}
                href={href}
                className={active ? "nav-link nav-link-active" : "nav-link"}
                aria-current={active ? "page" : undefined}
                onClick={() => setOpen(false)}
              >
                <Icon size={19} strokeWidth={1.7} aria-hidden="true" />
                {label}
              </a>
            );
          })}
        </nav>
        <div className="sidebar-foot">
          <span className="freshness-dot" aria-hidden="true" />
          <span>
            <strong>Local portfolio data</strong>
            <small>Verified source snapshots</small>
          </span>
        </div>
      </aside>
      {open && <button className="scrim" aria-label="Close navigation" onClick={() => setOpen(false)} />}
      <div className="workspace">
        <header className="topbar">
          <div>
            <span className="eyebrow">Portfolio analytics</span>
            <strong>{context?.portfolio.name ?? "Benchmark Portfolio"}</strong>
          </div>
          <span aria-label="Your access">{access?.role === "administrator" ? "Administrator" : access ? "Viewer" : "Checking access…"}</span>
          <span className="year-pill">{pathname.startsWith("/setup/") ? "Setup guide" : pathname.startsWith("/authorizer-goals/") ? "See goal reporting periods" : pathname === "/" || pathname.startsWith("/school-index/") || pathname.startsWith("/nwea/") || pathname.startsWith("/nwea-results/") || pathname.startsWith("/performance/") || pathname.startsWith("/compare/") || pathname.startsWith("/school/") || pathname.startsWith("/assessment-trends/") ? "See selected period" : context?.year ?? "Loading year…"}</span>
        </header>
        <main id="main-content">{children}</main>
      </div>
    </div>
  );
}
