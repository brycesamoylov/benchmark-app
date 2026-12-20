"use client";

import { ComparisonBars } from "@/components/charts";
import { EmptyState } from "@/components/ui";
import { gradeLabel, metricDisplay } from "@/lib/format";
import type { SchoolDetailResponse, ValueMetric } from "@/lib/types";

function reported(metric: ValueMetric) {
  return metric.status === "reported" && metric.value !== null;
}

export function schoolComparisonTakeaway(data: SchoolDetailResponse) {
  const school = data.comparison.schools[0];
  const state = data.comparison.michigan;
  if (!school || !reported(school) || !reported(state)) return "A school-to-Michigan comparison needs reported values for both. Suppressed and unavailable results are shown below.";
  const difference = school.value! - state.value!;
  const subject = `${data.context.assessment} ${data.context.subject} proficiency`;
  return difference === 0
    ? `${data.school.name} matches Michigan’s reported ${subject} rate.`
    : `${data.school.name} is ${Math.abs(difference).toFixed(1)} percentage points ${difference > 0 ? "above" : "below"} Michigan in ${subject}.`;
}

export function SchoolProficiencyComparison({ data, totalSchools }: { data: SchoolDetailResponse; totalSchools: number }) {
  const { schools, portfolio, michigan } = data.comparison;
  const rows = [...schools.map(school => ({ name: school.school_name, metric: school, note: school.buildings_included !== undefined ? `${school.buildings_included} reporting ${school.buildings_included === 1 ? "building" : "buildings"}` : "Selected school" })),
    { name: "Average across reporting portfolio schools", metric: portfolio, note: `${portfolio.schools_included ?? 0} of ${totalSchools} schools included · unweighted school average` },
    { name: "Michigan", metric: michigan, note: "Official statewide result for the same measure" }];
  return <>
    <p className="school-comparison-context">{data.context.year} · {data.context.assessment} · {data.context.subject} · {gradeLabel(data.context.grade)} · All students</p>
    <p className="school-comparison-takeaway">{schoolComparisonTakeaway(data)}</p>
    {rows.some(row => reported(row.metric)) ? <ComparisonBars schools={schools} portfolio={portfolio} michigan={michigan} label={`${data.context.assessment} ${data.context.subject} proficient (%)`} /> : <EmptyState title="No reported comparison values" message="Choose another subject or school. The source statuses are preserved below." />}
    <div className="data-table-wrap"><table className="data-table school-comparison-values"><caption className="sr-only">{data.context.assessment} {data.context.subject} proficiency comparison, {data.context.year}</caption><thead><tr><th scope="col">School / comparison</th><th scope="col" className="number-cell">Proficient (%)</th><th scope="col" className="number-cell">Difference from Michigan</th></tr></thead><tbody>{rows.map(row => <tr key={row.name}><th scope="row">{row.name}<small className="si-note">{row.note}</small></th><td className="number-cell">{reported(row.metric) ? metricDisplay(row.metric) : <><span>{row.metric.status === "suppressed" ? row.metric.source_marker ?? "Suppressed" : "Unavailable"}</span>{row.metric.status === "suppressed" && row.metric.source_marker && <small className="si-note">Suppressed by source</small>}</>}</td><td className="number-cell">{row.name === "Michigan" ? "Reference" : reported(row.metric) && reported(michigan) ? `${row.metric.value! - michigan.value! > 0 ? "+" : ""}${(row.metric.value! - michigan.value!).toFixed(1)} pp` : "No comparison"}</td></tr>)}</tbody></table></div>
    <p className="si-note">Proficient (%) is the percentage meeting the assessment’s proficiency standard. Differences are percentage points. Missing and suppressed results are excluded from the portfolio average.</p>
  </>;
}
