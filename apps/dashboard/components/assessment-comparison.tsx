"use client";

import { useState } from "react";
import { AssessmentSchoolLine } from "@/components/charts";
import { Select } from "@/components/nwea-controls";
import { EmptyState, Panel } from "@/components/ui";
import { assessmentKey, assessmentPercent as percent, assessmentPoints as pp, assessmentTakeaway, sortAssessmentRows } from "@/lib/assessment-trends";
import type { AssessmentComparison, AssessmentMetric, AssessmentValue } from "@/lib/assessment-trends";
import { AvailabilityHint } from "@/components/availability-hint";

export function MeasureControls({ metrics, metric, onChange }: { metrics: AssessmentMetric[]; metric: AssessmentMetric; onChange: (metric: AssessmentMetric) => void }) {
  const assessments = [...new Set(metrics.map(item => item.assessment))];
  const subjects = [...new Set(metrics.filter(item => item.assessment === metric.assessment).map(item => item.subject))];
  const grades = [...new Set(metrics.filter(item => item.assessment === metric.assessment && item.subject === metric.subject).map(item => item.grade))];
  return <>
    <Select label="Assessment" value={metric.assessment} options={assessments.map(value => [value, value])} onChange={value => onChange(metrics.find(item => item.assessment === value && item.subject === metric.subject) ?? metrics.find(item => item.assessment === value)!)} />
    <Select label="Subject" value={metric.subject} options={subjects.map(value => [value, value])} onChange={value => onChange(metrics.find(item => item.assessment === metric.assessment && item.subject === value)!)} />
    <Select label="Grade" value={metric.grade} options={grades.map(value => [value, value])} onChange={value => onChange({ ...metric, grade: value })} />
  </>;
}

export function AssessmentComparisonView({ data, metrics, schools, metric, onMetric, period, onPeriod, onYears, selected, onSelected, exportUrl, onSchool }: {
  data: AssessmentComparison; metrics: AssessmentMetric[]; schools: Array<{ id: string; name: string }>;
  metric: AssessmentMetric; onMetric: (value: AssessmentMetric) => void; period: string; onPeriod: (value: string) => void;
  onYears: (start: string, end: string) => void; selected: string[]; onSelected: (value: string[]) => void;
  exportUrl: string; onSchool: (id: string) => void;
}) {
  const [sort, setSort] = useState<{ column: string; direction: "asc" | "desc" }>({ column: "school", direction: "asc" });
  const [changeSort, setChangeSort] = useState("decline");
  const [query, setQuery] = useState("");
  const s = data.selection; const summary = data.summary;
  const rows = sortAssessmentRows(data.rows, sort.column, sort.direction);
  const changes = data.rows.filter(row => row.change != null).sort((a, b) => changeSort === "alpha" ? a.school_name.localeCompare(b.school_name) : changeSort === "improvement" ? b.change! - a.change! : a.change! - b.change!);
  const maxChange = Math.max(1, ...changes.map(row => Math.abs(row.change!)));
  const latest = summary?.portfolio_averages[s.end_year];
  const twoYears = data.years.length > 1;
  const sourceNames = [...new Set(data.rows.flatMap(row => Object.values(row.values).map(value => value.source_filename).filter((value): value is string => !!value)))];
  const header = (column: string, label: string) => <th key={column} scope="col" aria-sort={sort.column === column ? sort.direction === "asc" ? "ascending" : "descending" : "none"}><button className="table-sort" onClick={() => setSort({ column, direction: sort.column === column && sort.direction === "asc" ? "desc" : "asc" })}>{label}{sort.column === column ? sort.direction === "asc" ? " ↑" : " ↓" : " ↕"}</button></th>;
  return <>
    <div className="assessment-controls"><MeasureControls metrics={metrics} metric={metric} onChange={onMetric} /><Select label="Comparison period" value={period} options={[["latest", "Latest year-over-year"], ["history", "Full history"], ["custom", "Choose years"]]} onChange={onPeriod} />
      {period === "custom" && <><Select label="Start year" value={s.start_year} options={data.available_years.map(year => [year, year])} onChange={value => onYears(value, value > s.end_year ? value : s.end_year)} /><Select label="End year" value={s.end_year} options={data.available_years.filter(year => year >= s.start_year).map(year => [year, year])} onChange={value => onYears(s.start_year, value)} /></>}
    </div>
    <details className="trend-school-picker"><summary>{selected.length ? `${selected.length} academies selected` : `All ${schools.length} portfolio academies`}</summary><label className="assessment-search">Find academy<input type="search" value={query} placeholder="Search school names" onChange={event => setQuery(event.target.value)} /></label><div>{schools.filter(school => school.name.toLowerCase().includes(query.toLowerCase())).map(school => <label key={school.id}><input type="checkbox" checked={selected.includes(school.id)} onChange={event => onSelected(event.target.checked ? [...selected, school.id] : selected.filter(id => id !== school.id))} />{school.name}</label>)}</div><button onClick={() => onSelected([])}>Use all schools</button></details>
    {!data.years.length ? <EmptyState title="No results for this measure" message="Choose another measure or import its workbook in Data." /> : <>
      <section className="assessment-takeaway" aria-label="Assessment takeaway"><span>{s.assessment} · {s.subject} · {s.grade} · {s.start_year === s.end_year ? s.end_year : `${s.start_year} → ${s.end_year}`}</span><h2>{assessmentTakeaway(data)}</h2><p>{twoYears && summary?.paired_schools ? `${summary.improving} improved · ${summary.declining} declined · ${summary.unchanged} unchanged. ` : ""}Annual results describe different student groups; these are not individual student growth measures.</p></section>
      {data.warnings?.map(warning => <p key={warning} className="assessment-note" role="status">{warning}</p>)}
      <div className="assessment-kpis">
        <article className="metric-card"><span>{s.end_year} reported average</span><strong>{percent(latest?.value)}</strong><small>Unweighted school average · {latest?.reported_schools ?? 0}/{data.rows.length} reported</small></article>
        <article className="metric-card"><span>Change among comparable schools</span><strong>{twoYears ? pp(summary?.average_endpoint_change) : "One year"}</strong><small>{twoYears ? `${summary?.paired_schools ?? 0} schools with both years` : "Another year is needed"}</small></article>
        <article className="metric-card"><span>Improved / declined / unchanged</span><strong>{twoYears ? `${summary?.improving ?? 0} / ${summary?.declining ?? 0} / ${summary?.unchanged ?? 0}` : "—"}</strong><small>Direction of reported change</small></article>
        <article className="metric-card"><span>Comparison coverage</span><strong>{twoYears ? `${summary?.paired_schools ?? 0}/${data.rows.length}` : "—"}</strong><small>{twoYears ? `${data.rows.length - (summary?.paired_schools ?? 0)} without a numeric result in both years` : "No year-to-year comparison"}</small></article>
      </div>
      <Panel title={twoYears ? "How results changed over time" : "Results available for one year"} description={twoYears ? `The same ${summary?.comparable_trend.schools ?? 0} academies are used at every point. Each academy has equal weight.` : "One observation cannot show a trend."}>
        {twoYears && summary?.comparable_trend.schools ? <AssessmentSchoolLine labels={data.years} datasets={[{ label: `${s.assessment} ${s.subject} · comparable-school average`, data: data.years.map(year => summary.comparable_trend.values[year]) }]} /> : <EmptyState title={twoYears ? "No complete comparison group" : "More history needed"} message={twoYears ? "No academies have numeric results in every selected year. Choose a shorter period; the school changes below still use both endpoint years." : `Reported ${s.end_year} results are listed below. Import another year to compare change.`} />}
        <div className="assessment-year-coverage">{data.years.map(year => <div key={year}><strong>{year}</strong>{twoYears && <span>Comparison-group average: {percent(summary?.comparable_trend.values[year])}</span>}<small>All reported average: {percent(summary?.portfolio_averages[year]?.value)} · {summary?.portfolio_averages[year]?.reported_schools ?? 0}/{data.rows.length} reported</small></div>)}</div>
        <p className="si-note">Annual reported averages may include different academies. The line uses only academies reporting in every selected year. Its vertical scale follows the displayed values.</p>
      </Panel>
      <Panel title={twoYears ? "Which academies changed most?" : "Academy results"} description={twoYears ? `${s.start_year} → ${s.end_year} · percentage-point change. Select an academy to explore its history.` : "Open an academy’s history from the table below."}>
        {twoYears && changes.length ? <><div className="assessment-controls"><Select label="Order school changes" value={changeSort} options={[["decline", "Largest decline first"], ["improvement", "Largest improvement first"], ["alpha", "Alphabetical"]]} onChange={setChangeSort} /></div><div className="assessment-change-legend"><span>← Decline</span><span>Improvement →</span></div><div className="assessment-change-list">{changes.map(row => <div className="assessment-change-row" key={row.school_id}><button onClick={() => onSchool(row.school_id)}>{row.school_name}</button><div className="assessment-change-track" aria-hidden="true"><i style={{ left: row.change! < 0 ? `${50 - Math.abs(row.change!) / maxChange * 48}%` : "50%", width: `${Math.abs(row.change!) / maxChange * 48}%`, backgroundColor: row.change! < 0 ? "var(--coral)" : "var(--teal)" }} /></div><strong>{pp(row.change)}</strong></div>)}</div><p className="si-note">{data.rows.length - changes.length} academies lack numeric results in both years and are omitted from these bars.</p></> : <p className="si-note">{twoYears ? "No comparable school changes are available." : "Change bars will appear when a second year is available."}</p>}
      </Panel>
      <Panel title="Exact values and sources" description="Every imported value remains available. Click a column header to sort; missing values stay last.">
        <div className="data-table-wrap"><table className="data-table assessment-values"><thead><tr>{header("school", "Academy")}{data.years.map(year => header(year, year))}{header("latest", `Latest change (${data.available_years.slice(-2).join(" → ")})`)}{header("full", `Full-period change (${data.available_years[0]} → ${data.available_years.at(-1)})`)}</tr></thead><tbody>{rows.map(row => <tr key={row.school_id}><th scope="row"><button className="assessment-school-link" onClick={() => onSchool(row.school_id)}>{row.school_name}</button><small className="si-note">{row.district_code}</small></th>{data.years.map(year => <td key={year}><SourceValue value={row.values[year]} /></td>)}<td>{pp(row.latest_year_change)}</td><td>{pp(row.full_period_change)}</td></tr>)}</tbody></table></div>
        <p className="si-note">Changes are percentage points. Latest and full-period changes use the years in their column labels, even when a custom range is selected.</p><a className="trend-export" href={exportUrl}>Export current comparison CSV</a>
      </Panel>
      <details className="assessment-method"><summary>How to read these results</summary><p>M-STEP results report proficiency; PSAT and SAT results report the applicable benchmark. Compare the same assessment, subject, and grade across years.</p><p>Each school has equal weight in an average. Counts supplied by these imports represent students meeting the standard, not the total tested; they cannot support a student-weighted portfolio percentage.</p><p>Suppressed and qualified values retain their source display, but are excluded from averages and change calculations. Unavailable results are never treated as zero. Small comparison groups describe only the included academies. Coverage counts selected academies; eligibility for the tested grades is not available here.</p><p>Sources in this comparison: {sourceNames.join("; ") || "None"}.</p></details>
    </>}
  </>;
}

export function SourceValue({ value }: { value: AssessmentValue }) {
  const label = value.status === "reported" ? "Reported" : value.status === "qualified" ? "Qualified result" : value.status === "suppressed" ? "Suppressed" : "Unavailable";
  return <><span>{value.display}</span>{value.status !== "reported" && <small className="assessment-value-status"><AvailabilityHint label={label} explanation={value.explanation ?? `Source: ${value.source_filename ?? "No matching result loaded"}. No exact value is inferred.`} /></small>}<details className="assessment-source"><summary>Source</summary><span>{value.source_filename ?? "No source result"}</span><small>{label}{value.source_kind ? ` · ${value.source_kind.replaceAll("_", " ")}` : ""}</small><p>{value.explanation}</p>{value.count != null && <small>Students meeting the standard: {value.count}</small>}</details></>;
}

export { assessmentKey };
