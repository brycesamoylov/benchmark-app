import type { ValueMetric } from "@/lib/types";

export function formatPercent(value: number | null, digits = 1): string {
  return value === null ? "—" : `${value.toFixed(digits)}%`;
}

export function formatCount(value: number | null): string {
  return value === null ? "—" : Math.round(value).toLocaleString("en-US");
}

export function formatDelta(value: number | null): string {
  if (value === null) return "No comparison";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(1)} pts`;
}

export function metricDisplay(metric: ValueMetric, kind: "percent" | "count" = "percent"): string {
  if (metric.status === "suppressed" || metric.status === "bounded") return metric.source_marker ?? "Suppressed";
  return kind === "count" ? formatCount(metric.value) : formatPercent(metric.value);
}

export function gradeLabel(grade: string): string {
  if (grade === "all") return "All grades";
  if (grade === "k12") return "K–12";
  if (grade === "k") return "Kindergarten";
  return `Grade ${grade}`;
}
