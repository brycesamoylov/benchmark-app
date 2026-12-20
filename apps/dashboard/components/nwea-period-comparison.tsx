"use client";

import { Bar } from "react-chartjs-2";
import { BarElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, Tooltip } from "chart.js";
import { schoolPeriodComparison } from "@/lib/nwea-period";
import type { NWEAMetric, NWEARecord, NWEASeason, NWEASubject } from "@/lib/types";

ChartJS.register(BarElement, CategoryScale, Legend, LinearScale, Tooltip);
const metrics: Array<{ key: NWEAMetric; label: string; unit: string }> = [
  { key: "median_growth", label: "Median growth", unit: "Growth percentile" },
  { key: "percent_meeting_growth", label: "Meeting growth", unit: "Percent meeting growth" },
  { key: "average_achievement_percentile", label: "Achievement", unit: "Achievement percentile" },
];
const subjects: Array<{ key: NWEASubject; label: string; color: string }> = [{ key: "ela", label: "ELA", color: "#6E2438" }, { key: "math", label: "Math", color: "#2F7D78" }];
export function periodValue(value: number | null, metric: NWEAMetric) {
  return value === null ? "Unavailable" : `${Number.isInteger(value) ? value : value.toFixed(1)}${metric === "percent_meeting_growth" ? "%" : ""}`;
}

export function NWEAPeriodComparison({ history, season, period, school }: { history: NWEARecord[]; season: NWEASeason; period: string; school: string }) {
  const { years, records } = schoolPeriodComparison(history, season);
  const value = (year: number, subject: NWEASubject, metric: NWEAMetric) => records.find(row => row.year === year && row.subject === subject)?.[metric] ?? null;
  if (!years.length) return <div className="future-state">No {period} results have been imported for this school. Choose another period or use Paste data to add the missing results.</div>;
  return <>
    <div className="context-strip"><span>{school}</span><span>{period}</span><span>{years.length} most recent available {years.length === 1 ? "year" : "years"}: {years.join(", ")}</span></div>
    <p className="nwea-comparison-note">Compare the same testing period across years. Years are academic year endings; ELA and Math appear together. Missing values remain unavailable.</p>
    <div className="nwea-period-grid">{metrics.map(metric => <section className="panel" key={metric.key}>
      <div className="panel-heading"><div><h2>{metric.label}</h2><p>{metric.unit} · {period}</p></div></div>
      <div className="nwea-period-chart"><Bar data={{ labels: years.map(String), datasets: subjects.map(subject => ({ label: subject.label, backgroundColor: subject.color, borderRadius: 3, maxBarThickness: 30, data: years.map(year => value(year, subject.key, metric.key)) })) }} options={{ responsive: true, maintainAspectRatio: false, animation: false, plugins: { legend: { position: "bottom" } }, scales: { y: { min: 0, max: 100, title: { display: true, text: metric.unit } }, x: { grid: { display: false } } } }} role="img" aria-label={`${school}: ${metric.label}, ${period}, academic years ending ${years.join(", ")}`} /></div>
      <div className="data-table-wrap"><table className="data-table"><caption className="sr-only">{metric.label} for {period}</caption><thead><tr><th scope="col">Subject</th>{years.map(year => <th scope="col" className="number-cell" key={year}>{year}</th>)}</tr></thead><tbody>{subjects.map(subject => <tr key={subject.key}><td>{subject.label}</td>{years.map(year => <td key={year} className="number-cell">{periodValue(value(year, subject.key, metric.key), metric.key)}</td>)}</tr>)}</tbody></table></div>
      {years.length > 1 && <div className="nwea-period-change"><strong>{years[0]} → {years.at(-1)} change</strong>{subjects.map(subject => {
        const before = value(years[0], subject.key, metric.key), after = value(years[years.length - 1], subject.key, metric.key);
        const delta = before !== null && after !== null ? after - before : null;
        return <span key={subject.key}>{subject.label}: {delta === null ? "No comparison" : `${delta > 0 ? "+" : ""}${Number.isInteger(delta) ? delta : delta.toFixed(1)} ${metric.key === "percent_meeting_growth" ? "percentage points" : "percentile points"}`}</span>;
      })}</div>}
    </section>)}</div>
  </>;
}
