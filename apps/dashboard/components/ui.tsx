"use client";

import {
  AlertCircle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  CircleMinus,
  Info,
  X,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { formatDelta, metricDisplay } from "@/lib/format";
import type { GoalStatus, Methodology, ValueMetric } from "@/lib/types";
import { AvailabilityHint } from "@/components/availability-hint";

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow: string;
  title: string;
  description: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="page-header">
      <div>
        <span className="eyebrow">{eyebrow}</span>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}

export function MetricCard({
  label,
  metric,
  michigan,
  delta,
  kind = "percent",
  year = "2024–25",
}: {
  label: string;
  metric: ValueMetric;
  michigan?: ValueMetric;
  delta?: number | null;
  kind?: "percent" | "count";
  year?: string;
}) {
  const direction = delta === null || delta === undefined ? "neutral" : delta >= 0 ? "up" : "down";
  return (
    <article className="metric-card">
      <span className="metric-label">{label}</span>
      <strong className="metric-value">{metric.status === "reported" ? metricDisplay(metric, kind) : <AvailabilityHint label={metricDisplay(metric, kind)} explanation={metric.explanation ?? "No numeric value is supplied for this context. Open Data Status to check the source and matching records. Missing values are never zero."} />}</strong>
      {metric.status === "suppressed" ? (
        <span className="metric-note">Suppressed by source ({metric.source_marker})</span>
      ) : metric.status === "bounded" ? (
        <span className="metric-note">Source reports a range; no exact value is inferred</span>
      ) : michigan ? (
        <span className={`metric-comparison metric-${direction}`}>
          {direction === "up" ? (
            <ArrowUpRight size={15} aria-hidden="true" />
          ) : direction === "down" ? (
            <ArrowDownRight size={15} aria-hidden="true" />
          ) : null}
          {formatDelta(delta ?? null)} vs. Michigan
        </span>
      ) : (
        <span className="metric-note">{metric.status === "reported" ? `${year} reported value` : `No data available for ${year}`}</span>
      )}
      {metric.schools_included !== undefined && (
        <small>{metric.schools_included} {metric.schools_included === 1 ? "school" : "schools"} included</small>
      )}
    </article>
  );
}

export function Panel({
  title,
  description,
  children,
  className = "",
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-heading">
        <div>
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
      </div>
      {children}
    </section>
  );
}

export function MethodologyButton({ methodology }: { methodology: Methodology }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="secondary-button" type="button" onClick={() => setOpen(true)}>
        <Info size={17} aria-hidden="true" /> Methodology
      </button>
      {open && (
        <div className="drawer-layer" role="presentation">
          <button className="drawer-scrim" aria-label="Close methodology" onClick={() => setOpen(false)} />
          <aside className="methodology-drawer" role="dialog" aria-modal="true" aria-labelledby="method-title">
            <button className="icon-button drawer-close" aria-label="Close methodology" onClick={() => setOpen(false)}>
              <X size={20} />
            </button>
            <span className="eyebrow">How to read this</span>
            <h2 id="method-title">Methodology</h2>
            <dl>
              <div><dt>Portfolio</dt><dd>{methodology.portfolio_calculation}</dd></div>
              <div><dt>Multi-building schools</dt><dd>{methodology.campus_aggregation}</dd></div>
              <div><dt>Michigan</dt><dd>{methodology.michigan_comparison}</dd></div>
              <div><dt>Suppression</dt><dd>{methodology.suppression}</dd></div>
              <div><dt>History</dt><dd>{methodology.history}</dd></div>
            </dl>
          </aside>
        </div>
      )}
    </>
  );
}

export function DetailMethodologyButton({
  entries,
}: {
  entries: Array<{ label: string; text: string }>;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="secondary-button" type="button" onClick={() => setOpen(true)}>
        <Info size={17} aria-hidden="true" /> Methodology
      </button>
      {open && (
        <div className="drawer-layer" role="presentation">
          <button
            className="drawer-scrim"
            aria-label="Close methodology"
            onClick={() => setOpen(false)}
          />
          <aside
            className="methodology-drawer"
            role="dialog"
            aria-modal="true"
            aria-labelledby="goal-method-title"
          >
            <button
              className="icon-button drawer-close"
              aria-label="Close methodology"
              onClick={() => setOpen(false)}
            >
              <X size={20} />
            </button>
            <span className="eyebrow">How to read this</span>
            <h2 id="goal-method-title">Goal methodology</h2>
            <dl>
              {entries.map((entry) => (
                <div key={entry.label}>
                  <dt>{entry.label}</dt>
                  <dd>{entry.text}</dd>
                </div>
              ))}
            </dl>
          </aside>
        </div>
      )}
    </>
  );
}

export function LoadingState({ label = "Loading dashboard data" }: { label?: string }) {
  return (
    <div className="loading-state" role="status" aria-live="polite">
      <span className="loading-bar" />
      <span className="loading-bar loading-bar-short" />
      <span className="loading-grid">
        <i /><i /><i />
      </span>
      <span className="sr-only">{label}</span>
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return (
    <div className="error-state" role="alert">
      <AlertCircle size={24} aria-hidden="true" />
      <div>
        <strong>Dashboard data is not ready</strong>
        <p>{message}</p>
        <Link href="/data/">Review Data Status</Link>
      </div>
    </div>
  );
}

export function EmptyState({ title, message }: { title: string; message: string }) {
  return (
    <div className="empty-state">
      <strong>{title}</strong>
      <p>{message}</p>
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const valid = status === "valid" || status === "reported";
  return <span className={`status-badge ${valid ? "status-valid" : "status-muted"}`}>{status}</span>;
}

export function GoalStatusBadge({ status }: { status: GoalStatus }) {
  const labels: Record<GoalStatus, string> = {
    met: "Met",
    not_met: "Not Met",
    not_evaluated: "Not Evaluated",
  };
  const Icon = status === "met" ? CheckCircle2 : status === "not_met" ? XCircle : CircleMinus;
  return (
    <span className={`goal-status goal-status-${status}`}>
      <Icon size={14} aria-hidden="true" /> {labels[status]}
    </span>
  );
}
