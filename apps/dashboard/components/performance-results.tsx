"use client";

import Link from "next/link";
import { SourceMetric } from "@/components/availability-hint";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { useState } from "react";
import { formatDelta, gradeLabel } from "@/lib/format";
import type { HeatmapCell, PerformanceResponse, ValueMetric } from "@/lib/types";

type SchoolResult = PerformanceResponse["comparisons"]["schools"][number];
export type ResultSort = "school" | "value" | "difference" | "status";
const statusLabel = (metric: ValueMetric) => metric.status === "reported" ? "Reported" : metric.status === "suppressed" ? "Suppressed" : "Unavailable";

export function sortPerformanceResults(rows: SchoolResult[], sort: ResultSort, descending: boolean, michigan: number | null): SchoolResult[] {
  const value = (row: SchoolResult) => sort === "school" ? row.school_name : sort === "status" ? statusLabel(row) : sort === "difference" ? (row.value !== null && michigan !== null ? row.value - michigan : null) : row.value;
  return [...rows].sort((a, b) => {
    const left = value(a), right = value(b);
    if (left === null && right !== null) return 1;
    if (right === null && left !== null) return -1;
    const comparison = typeof left === "string" && typeof right === "string" ? left.localeCompare(right, "en", { numeric: true, sensitivity: "base" }) : typeof left === "number" && typeof right === "number" ? left - right : 0;
    return (descending ? -comparison : comparison) || a.school_name.localeCompare(b.school_name);
  });
}

export function PerformanceSummary({ data, selected }: { data: PerformanceResponse; selected: boolean }) {
  const { portfolio, michigan, schools } = data.comparisons;
  return <section className="performance-summary" aria-label="Selected result summary">
    <article><span>{selected ? "Selection average" : "Portfolio average"}</span><strong><SourceMetric metric={portfolio} /></strong><small>Average across {portfolio.schools_included ?? 0} reported {selected ? "selected " : ""}schools</small></article>
    <article><span>Michigan</span><strong><SourceMetric metric={michigan} /></strong><small>Same assessment, subject, grade and student group</small></article>
    <article><span>Coverage</span><strong>{data.suppression.reported}<em> / {schools.length}</em></strong><small>{data.suppression.suppressed} suppressed · {data.suppression.unavailable} unavailable</small></article>
  </section>;
}

export function PerformanceResults({ data }: { data: PerformanceResponse }) {
  const [sort, setSort] = useState<{ key: ResultSort; descending: boolean }>({ key: "school", descending: false });
  const columns: Array<{ key: ResultSort; label: string; numeric?: boolean }> = [{ key: "school", label: "School" }, { key: "value", label: "Proficiency", numeric: true }, { key: "difference", label: "vs. Michigan", numeric: true }, { key: "status", label: "Availability" }];
  const rows = sortPerformanceResults(data.comparisons.schools, sort.key, sort.descending, data.comparisons.michigan.value);
  return <>
    <div className="performance-table-note"><span>Michigan benchmark: <strong><SourceMetric metric={data.comparisons.michigan} /></strong></span><span>Click a heading to sort · Differences are percentage points</span></div>
    <div className="data-table-wrap"><table className="data-table performance-results-table">
      <caption className="sr-only">School proficiency for the selected assessment, subject, grade and student group</caption>
      <thead><tr>{columns.map(column => {
        const active = sort.key === column.key;
        const descending = active ? !sort.descending : column.numeric === true;
        const Icon = active ? sort.descending ? ArrowDown : ArrowUp : ArrowUpDown;
        return <th key={column.key} scope="col" className={column.numeric ? "number-cell" : undefined} aria-sort={active ? sort.descending ? "descending" : "ascending" : undefined}><button type="button" className="table-sort" aria-label={`Sort by ${column.label}, ${descending ? "descending" : "ascending"}`} onClick={() => setSort({ key: column.key, descending })}>{column.label}<Icon size={13} aria-hidden="true" /></button></th>;
      })}</tr></thead>
      <tbody>{rows.map(row => {
        const params = new URLSearchParams({ schoolId: row.school_id });
        const difference = row.value !== null && data.comparisons.michigan.value !== null ? row.value - data.comparisons.michigan.value : null;
        return <tr key={row.school_id}><td><Link href={`/school/?${params}`}>{row.school_name}</Link>{row.buildings_included !== undefined && <small className="performance-building-note">{row.buildings_included > 0 ? `Average across ${row.buildings_included} reported buildings${row.buildings_suppressed_or_unavailable ? ` · ${row.buildings_suppressed_or_unavailable} without a reported value` : ""}` : `No reported values across ${row.buildings_suppressed_or_unavailable ?? 0} configured buildings`}</small>}</td><td className="number-cell performance-result-value"><SourceMetric metric={row} /></td><td className="number-cell">{formatDelta(difference)}</td><td><span className={`performance-availability availability-${row.status}`}>{statusLabel(row)}</span></td></tr>;
      })}</tbody>
    </table></div>
    {data.suppression.reported === 0 && <p className="future-state">No numeric school results match this selection. Suppressed values stay hidden; unavailable results are not zero.</p>}
    <p className="performance-footnote">Suppressed values retain the source marker. Unavailable means no value is provided for this selection; it does not indicate poor performance. Multi-building results are averages of reported buildings.</p>
  </>;
}

export function GradeResults({ cells }: { cells: HeatmapCell[] }) {
  const rows = [...cells].sort((a, b) => a.subject.localeCompare(b.subject) || (a.grade === b.grade ? 0 : a.grade === "all" ? -1 : b.grade === "all" ? 1 : a.grade.localeCompare(b.grade, "en", { numeric: true })));
  if (!rows.length) return <p className="future-state">No grade results are available for this assessment and student group.</p>;
  return <div className="data-table-wrap"><table className="data-table"><caption className="sr-only">Subject and grade results for the selected schools and student group</caption><thead><tr><th scope="col">Subject</th><th scope="col">Grade</th><th scope="col" className="number-cell">Proficiency</th><th scope="col" className="number-cell">Michigan</th><th scope="col" className="number-cell">Difference</th></tr></thead><tbody>{rows.map(row => <tr key={`${row.subject}:${row.grade}`}><td>{row.subject}</td><td>{gradeLabel(row.grade)}</td><td className="number-cell"><SourceMetric metric={row} /></td><td className="number-cell"><SourceMetric metric={row.michigan} /></td><td className="number-cell">{formatDelta(row.state_delta)}</td></tr>)}</tbody></table></div>;
}
