"use client";

import Link from "next/link";
import { SourceMetric } from "@/components/availability-hint";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { useState } from "react";

import { formatDelta, formatPercent, gradeLabel } from "@/lib/format";
import type { FilterContext, HeatmapCell, SchoolPerformanceRow, SubgroupResult } from "@/lib/types";
import { sortSchoolPerformance, type SchoolSortColumn, type SortDirection } from "@/lib/school-performance";

export function Heatmap({ cells }: { cells: HeatmapCell[] }) {
  const grades = [...new Set(cells.map((cell) => cell.grade))].sort((a, b) => {
    if (a === "all") return -1;
    if (b === "all") return 1;
    return a.localeCompare(b, undefined, { numeric: true });
  });
  const subjects = [...new Set(cells.map((cell) => cell.subject))].sort();
  if (!cells.length) return <p className="future-state">No reported values match these filters.</p>;
  const lookup = new Map(cells.map((cell) => [`${cell.subject}:${cell.grade}`, cell]));
  return (
    <div className="heatmap-wrap">
      <div className="heatmap" style={{ "--heat-cols": grades.length } as React.CSSProperties}>
        <span />
        {grades.map((grade) => <span className="heat-label" key={grade}>{gradeLabel(grade)}</span>)}
        {subjects.map((subject) => (
          <span key={subject} style={{ display: "contents" }}>
            <span className="heat-label">{subject}</span>
            {grades.map((grade) => {
              const cell = lookup.get(`${subject}:${grade}`);
              const level = cell?.value === null || !cell ? "empty" : cell.value >= 60 ? "high" : cell.value >= 40 ? "mid" : "low";
              return (
                <span className={`heat-cell heat-${level}`} key={`${subject}-${grade}`}>
                  <strong>{cell ? <SourceMetric metric={cell} /> : "—"}</strong>
                  <small>{cell ? formatDelta(cell.state_delta) : "No result"}</small>
                </span>
              );
            })}
          </span>
        ))}
      </div>
    </div>
  );
}

export function SchoolTable({ rows, subject = "Math", year }: { rows: SchoolPerformanceRow[]; subject?: string; year?: string }) {
  const [sort, setSort] = useState<{ column: SchoolSortColumn; direction: SortDirection }>({ column: "proficiency", direction: "descending" });
  const columns: Array<{ key: SchoolSortColumn; label: string; numeric?: boolean }> = [
    { key: "school", label: "School" },
    { key: "district", label: "District" },
    { key: "proficiency", label: `${subject} proficiency`, numeric: true },
    { key: "economic_need", label: "Economic need", numeric: true },
    { key: "state_delta", label: "vs. Michigan", numeric: true },
  ];
  const sortedRows = sortSchoolPerformance(rows, sort.column, sort.direction);
  return (
    <div className="data-table-wrap">
      <table className="data-table">
        <caption className="sr-only">Portfolio school M-STEP performance and economic context</caption>
        <thead><tr>{columns.map((column) => {
          const active = sort.column === column.key;
          const nextDirection = active && sort.direction === "ascending" ? "descending" : "ascending";
          const Icon = active ? sort.direction === "ascending" ? ArrowUp : ArrowDown : ArrowUpDown;
          return <th key={column.key} scope="col" className={column.numeric ? "number-cell" : undefined} aria-sort={active ? sort.direction : undefined}>
            <button type="button" className="table-sort" aria-label={`Sort by ${column.label}, ${nextDirection}`} onClick={() => setSort({ column: column.key, direction: nextDirection })}>
              {column.label}<Icon size={13} aria-hidden="true" />
            </button>
          </th>;
        })}</tr></thead>
        <tbody>
          {sortedRows.map((row) => (
            <tr key={row.school_id}>
              <td><Link href={`/school/?schoolId=${row.school_id}${year ? `&year=${year}` : ""}`}>{row.school_name}</Link></td>
              <td>{row.district_name}</td>
              <td className="number-cell"><SourceMetric metric={row.proficiency} /></td>
              <td className="number-cell"><SourceMetric metric={row.economic_disadvantage} /></td>
              <td className="number-cell">{formatDelta(row.state_delta)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function SubgroupTable({ rows, schoolId, context }: { rows: SubgroupResult[]; schoolId?: string; context?: FilterContext }) {
  return (
    <div className="data-table-wrap">
      <table className="data-table">
        <caption className="sr-only">M-STEP proficiency by student group with Michigan comparison</caption>
        <thead><tr><th>Student group</th><th className="number-cell">Result</th><th className="number-cell">Michigan</th><th className="number-cell">Difference</th></tr></thead>
        <tbody>
          {rows.map((row) => {
            const params = new URLSearchParams({ group: row.group_code });
            if (schoolId) params.set("schoolIds", schoolId);
            if (context) {
              params.set("assessment", context.assessment);
              params.set("subject", context.subject);
              params.set("grade", context.grade);
            }
            const href = `/performance/?${params}`;
            return (
              <tr key={row.group_code}>
                <td><Link href={href}>{row.group_name}</Link></td>
                <td className="number-cell"><SourceMetric metric={row} /></td>
                <td className="number-cell"><SourceMetric metric={row.michigan} /></td>
                <td className="number-cell">{formatDelta(row.state_delta)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function ComparisonSummary({
  schools,
  portfolio,
  michigan,
}: {
  schools: Array<{ school_name: string; value: number | null; status: string; source_marker: string | null }>;
  portfolio: { value: number | null };
  michigan: { value: number | null };
}) {
  return (
    <div className="comparison-strips" aria-label="Exact comparison values">
      {schools.map((item) => (
        <div className="comparison-strip" key={item.school_name}>
          <span>{item.school_name}</span>
          <span className="comparison-track"><i className="comparison-fill" style={{ width: `${item.value ?? 0}%` }} /></span>
          <strong>{item.status === "suppressed" ? item.source_marker : formatPercent(item.value)}</strong>
        </div>
      ))}
      <div className="comparison-strip"><span>Portfolio average</span><span className="comparison-track"><i className="comparison-fill" style={{ width: `${portfolio.value ?? 0}%`, background: "#8A858C" }} /></span><strong>{formatPercent(portfolio.value)}</strong></div>
      <div className="comparison-strip"><span>Michigan</span><span className="comparison-track"><i className="comparison-fill" style={{ width: `${michigan.value ?? 0}%`, background: "#252329" }} /></span><strong>{formatPercent(michigan.value)}</strong></div>
    </div>
  );
}
