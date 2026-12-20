"use client";
import type { ValueMetric } from "@/lib/types";
import { metricDisplay } from "@/lib/format";

/** Native disclosure works with hover, keyboard focus, and a tap on mobile. */
export function AvailabilityHint({ label, explanation }: { label: string; explanation: string }) {
  return <details className="availability-hint"><summary title={explanation}>{label} <span aria-hidden="true">ⓘ</span></summary><p role="note">{explanation}</p></details>;
}

export function SourceMetric({ metric }: { metric: ValueMetric }) {
  return metric.status === "reported" ? <>{metricDisplay(metric)}</> : <AvailabilityHint label={metricDisplay(metric)} explanation={metric.explanation ?? (metric.status === "suppressed" ? `The source withholds this result (${metric.source_marker ?? "suppression marker"}). Exact values and counts are not inferred. Open Data Status to check the source.` : "No numeric result is available for this selection. Some configured buildings or the requested student group may lack a reported value. Open Data Status for source details; this does not establish suppression or applicability.")} />;
}
