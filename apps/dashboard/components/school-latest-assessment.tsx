"use client";
import { useApi } from "@/lib/api";
import type { AssessmentValue } from "@/lib/assessment-trends";
import { SourceValue } from "@/components/assessment-comparison";
import { ComparisonBars } from "@/components/charts";
import { ErrorState, LoadingState, Panel } from "@/components/ui";

type Latest = { year: string | null; subject: string; values: Record<string, AssessmentValue>; portfolio_average: number | null; reporting_schools: number; michigan: AssessmentValue };
export function SchoolLatestAssessment({ schoolId, name, subject, year }: { schoolId: string; name: string; subject: string; year: string }) {
  const state = useApi<Latest>(`/api/assessment-trends/schools/${encodeURIComponent(schoolId)}/latest?${new URLSearchParams({ subject, year })}`);
  if (state.loading) return <LoadingState label={`Loading ${year} M-STEP results`} />;
  if (state.error || !state.data) return <ErrorState message={state.error ?? "Latest assessment unavailable"} />;
  const data = state.data;
  return <Panel title={`M-STEP · ${data.year ?? "No imported year"}`} description="District assessment results for the selected school year. Percentages measure proficiency; missing and suppressed values remain explicit.">
    <section className="metric-grid" aria-label="Latest M-STEP proficiency">{["ELA","Math"].map(s => <article className="metric-card" key={s}><p>{s} proficiency · {data.year}</p><div><SourceValue value={data.values[s]} /></div></article>)}</section>
    <h3>{subject} proficiency comparison · {data.year}</h3>
    <ComparisonBars schools={[{ school_name: name, value: data.values[subject].numeric }]} portfolio={{ value: data.portfolio_average, status: data.portfolio_average == null ? "unavailable" : "reported", source_marker: null }} michigan={{ value: data.michigan.numeric, status: data.michigan.numeric == null ? "unavailable" : "reported", source_marker: null }} label={`M-STEP ${subject} proficient (%) · ${data.year}`} />
    <div className="data-table-wrap"><table className="data-table"><thead><tr><th>School / comparison</th><th>Proficient (%)</th></tr></thead><tbody>
      <tr><th>{name}</th><td><SourceValue value={data.values[subject]} /></td></tr>
      <tr><th>Reporting portfolio average<small className="si-note">{data.reporting_schools} schools · unweighted school average</small></th><td>{data.portfolio_average == null ? "Unavailable" : `${data.portfolio_average.toFixed(1)}%`}</td></tr>
      <tr><th>Michigan</th><td><SourceValue value={data.michigan} /></td></tr>
    </tbody></table></div>
    <p className="si-note">All imported grades · All students · <a href="/assessment-trends/">View assessment history</a>. All sections use {year}; data not imported for this year is unavailable.</p>
  </Panel>;
}
