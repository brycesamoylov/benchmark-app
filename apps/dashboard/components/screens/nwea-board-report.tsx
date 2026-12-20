"use client";

import { Download, FileCheck2 } from "lucide-react";
import Image from "next/image";
import { useState } from "react";

import { FilterBar, Select, Toggle } from "@/components/nwea-controls";
import { EmptyState, ErrorState, LoadingState, Panel } from "@/components/ui";
import { apiBlob, apiRequest, useApi } from "@/lib/api";
import type {
  NWEABoardReport,
  NWEASchoolOption,
  NWEASeason,
  NWEASubject,
} from "@/lib/types";

type Appearance = { logo: string | null; colors: Record<number, string> };

export function BoardReports({ schools, defaultSeason = "spring" }: { schools: NWEASchoolOption[]; defaultSeason?: NWEASeason }) {
  const [appearance, setAppearance] = useState<Appearance>({ logo: null, colors: {} });
  const [schoolId, setSchoolId] = useState("");
  const [season, setSeason] = useState<NWEASeason>(defaultSeason);
  const [subjects, setSubjects] = useState<NWEASubject[]>(["ela", "math"]);
  const [former, setFormer] = useState(false);
  const options = schools.filter((school) => former || school.current);
  const selected = options.find((school) => school.id === schoolId) ?? options[0];
  const toggleSubject = (subject: NWEASubject) => setSubjects((current) =>
    current.includes(subject)
      ? current.length > 1 ? current.filter((item) => item !== subject) : current
      : ["ela", "math"],
  );
  return <>
    <Panel title="NWEA Board Report" description="Compare one school's imported results across years for the same testing window. Reading uses the existing ELA records.">
      <FilterBar>
        <Select label="Report school" value={selected?.id ?? ""} options={options.map((school) => [school.id, `${school.name}${school.current ? "" : " (former)"}`])} onChange={setSchoolId} />
        <Select label="Report season" value={season} options={[["winter", "Winter (Fall to Winter)"], ["spring", "Spring (Fall to Spring)"], ["fall", "Fall (Fall to Fall)"]]} onChange={(value) => setSeason(value as NWEASeason)} />
        <Toggle label="Include former schools" checked={former} onChange={setFormer} />
      </FilterBar>
      <fieldset className="board-choices"><legend>Subjects (choose at least one)</legend>{(["ela", "math"] as const).map((subject) => <label key={subject}><input type="checkbox" checked={subjects.includes(subject)} disabled={subjects.length === 1 && subjects.includes(subject)} onChange={() => toggleSubject(subject)} />{subject === "ela" ? "Reading" : "Math"}</label>)}</fieldset>
    </Panel>
    {selected ? <ReportLoader appearance={appearance} onAppearance={setAppearance} schoolId={selected.id} season={season} subjects={subjects} /> : <EmptyState title="No schools available" message="Add a school before creating a report." />}
  </>;
}

function ReportLoader({ schoolId, season, subjects, appearance, onAppearance }: { schoolId: string; season: NWEASeason; subjects: NWEASubject[]; appearance: Appearance; onAppearance: (value: Appearance) => void }) {
  const params = new URLSearchParams({ school_id: schoolId, season, subjects: subjects.join(",") });
  const path = `/api/nwea/reports/board?${params}`;
  const state = useApi<NWEABoardReport>(path);
  if (state.loading) return <LoadingState label="Finding comparable NWEA years" />;
  if (state.error || !state.data) return <ErrorState message={state.error ?? "Report unavailable"} />;
  return <ReportEditor key={path} initial={state.data} appearance={appearance} onAppearance={onAppearance} />;
}

function ReportEditor({ initial, appearance, onAppearance }: { initial: NWEABoardReport; appearance: Appearance; onAppearance: (value: Appearance) => void }) {
  const [years, setYears] = useState(initial.years);
  const [grades, setGrades] = useState(initial.grades ?? "");
  const [report, setReport] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const makeParams = (data: NWEABoardReport, selectedYears: number[], gradeText: string) => new URLSearchParams({
    school_id: data.school.id,
    season: data.season,
    subjects: data.subjects.join(","),
    years: selectedYears.join(","),
    ...(gradeText === initial.grades && initial.grades_source !== "report entry" ? {} : { grades: gradeText }),
  });
  const preview = async () => {
    setBusy(true); setError(null);
    try {
      const updated = await apiRequest<NWEABoardReport>(`/api/nwea/reports/board?${makeParams(initial, years, grades)}`);
      setReport(updated); setDirty(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Preview failed");
    } finally { setBusy(false); }
  };
  const uploadLogo = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    if (!["image/png", "image/jpeg"].includes(file.type) || file.size > 2_000_000) {
      setError("Choose a PNG or JPEG logo under 2 MB."); return;
    }
    try {
      const bitmap = await createImageBitmap(file);
      if (bitmap.width * bitmap.height > 16_000_000) { bitmap.close(); throw new Error("Logo must be under 16 million pixels."); }
      const scale = Math.min(1, 1200 / bitmap.width, 600 / bitmap.height);
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(bitmap.width * scale)); canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height); bitmap.close();
      const logo = canvas.toDataURL("image/png");
      if (logo.length > 2_800_000) throw new Error("Logo is too large. Please use a smaller image.");
      onAppearance({ ...appearance, logo });
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to read this image."); }
  };
  const styledReport = { ...report, charts: report.charts.map((chart) => ({ ...chart, series: chart.series.map((series) => ({ ...series, color: appearance.colors[series.year] ?? series.color })) })) };
  const download = async () => {
    setBusy(true); setError(null);
    try {
      const blob = await apiBlob(`/api/nwea/reports/board.pdf?${makeParams(report, report.years, report.grades ?? "")}`, { logo: appearance.logo, year_colors: Object.fromEntries(report.years.filter((year) => appearance.colors[year]).map((year) => [year, appearance.colors[year]])) });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url; link.download = report.filename;
      document.body.appendChild(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "PDF download failed");
    } finally { setBusy(false); }
  };
  return <>
    <div className="board-editor">
      <fieldset className="board-choices"><legend>Academic ending years (up to six)</legend>{initial.available_years.map((year) => <label key={year}><input type="checkbox" checked={years.includes(year)} disabled={!years.includes(year) && years.length >= 6} onChange={() => { setDirty(true); setYears((current) => (current.includes(year) ? current.filter((value) => value !== year) : [...current, year]).sort((a, b) => a - b)); }} />{year}{!initial.complete_years.includes(year) && <small>partial</small>}</label>)}</fieldset>
      <label className="board-grade-input">Grade label (optional, report only)<input value={grades} maxLength={60} placeholder="Enter verified grades, e.g. K-8" onChange={(event) => { setGrades(event.target.value); setDirty(true); }} /><small>Uses directory grades when available. This entry does not change stored data.</small></label>
      <fieldset className="board-appearance"><legend>Report appearance</legend>
        <div className="board-logo-controls"><label>Upload logo<input type="file" accept="image/png,image/jpeg" onChange={(event) => { void uploadLogo(event.target.files?.[0]); event.target.value = ""; }} /></label><small>The CS Partners logo is included by default. Upload a PNG or JPEG under 2 MB to replace it.</small>{appearance.logo && <button className="admin-secondary" onClick={() => onAppearance({ ...appearance, logo: null })}>Use CS Partners logo</button>}</div>
        <div className="board-color-controls">{report.years.map((year) => <YearColor key={`${year}-${appearance.colors[year] ?? "default"}`} year={year} color={appearance.colors[year] ?? report.charts[0]?.series.find((series) => series.year === year)?.color ?? "#753448"} onChange={(color) => onAppearance({ ...appearance, colors: { ...appearance.colors, [year]: color } })} />)}<button className="admin-secondary" onClick={() => onAppearance({ ...appearance, colors: {} })}>Reset colors</button></div>
        <small>Colors apply to both subjects. Appearance updates the preview and PDF immediately and stays selected when switching schools in this tab.</small>
      </fieldset>
      <div className="nwea-import-actions"><button className="admin-primary" disabled={busy || !years.length} onClick={() => void preview()}><FileCheck2 size={16} />Preview Report</button><button className="admin-secondary" disabled={busy || dirty || !report.can_export} onClick={() => void download()}><Download size={16} />Download PDF</button></div>
      {dirty && <p role="status">Selections changed. Preview the report to enable PDF download.</p>}
      {error && <div className="admin-message admin-error" role="alert">{error}</div>}
      {!dirty && report.warnings.length > 0 && <div className="board-warnings" role="status"><strong>Data notes</strong><ul>{report.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul></div>}
    </div>
    {report.years.length > 0 ? <div className={dirty ? "board-preview board-preview-stale" : "board-preview"} aria-label="Board report preview"><ReportPage report={styledReport} logo={appearance.logo} /></div> : <EmptyState title="No matching NWEA data" message="Choose another school, season, or subject." />}
  </>;
}

function YearColor({ year, color, onChange }: { year: number; color: string; onChange: (color: string) => void }) {
  const [hex, setHex] = useState(color);
  return <div className="board-year-color"><label>Bar color for {year}<input type="color" value={color} onChange={(event) => onChange(event.target.value)} /></label><label className="board-hex-label">Hex color for {year}<input type="text" value={hex} maxLength={7} spellCheck={false} onChange={(event) => { setHex(event.target.value); if (/^#[0-9a-fA-F]{6}$/.test(event.target.value)) onChange(event.target.value); }} onBlur={() => setHex(color)} /></label></div>;
}

export function ReportPage({ report, logo }: { report: NWEABoardReport; logo?: string | null }) {
  return <article className="board-page">
    <header><Image className="board-logo" src={logo ?? "/branding/cs-partners.png"} alt={logo ? "Report logo" : "CS Partners logo"} width={200} height={87} unoptimized /><div><h2>{report.school.name}</h2><p>{report.grades ? `Grades ${report.grades}` : "Grade range unavailable"}</p><small>Grades served · {report.grades_source}; results retain their imported grade coverage.</small></div></header>
    {report.charts.map((chart) => <GroupedBarChart key={chart.subject} chart={chart} metrics={report.metrics} />)}
    <section className="board-key"><h3>Key</h3><ul>{[...report.metrics].reverse().map((metric) => <li key={metric.key}><strong>{metric.name}</strong> - {metric.definition}</li>)}</ul><p>{report.scale_note}</p><p>N/A = unavailable; omitted bars are not zero.</p>{report.incomplete_summary && <p>Incomplete data: {report.incomplete_summary}</p>}</section>
    <footer><em>{report.testing_note}</em><small>{report.source_note}</small></footer>
  </article>;
}

export function GroupedBarChart({ chart, metrics }: { chart: NWEABoardReport["charts"][number]; metrics: NWEABoardReport["metrics"] }) {
  const count = chart.series.length;
  const barWidth = Math.min(30, 120 / Math.max(count, 1) - 4);
  return <figure className="board-chart"><figcaption>{chart.title}</figcaption>
    <div className="board-legend">{chart.series.map((series) => <span key={series.year}><i style={{ backgroundColor: series.color }} />{series.year}</span>)}</div>
    <svg viewBox="0 0 540 195" role="img" aria-label={`${chart.title}. Grouped bars, scale 0 to 100. Missing values marked N/A.`}>
      {[0, 25, 50, 75, 100].map((tick) => <g key={tick}><line x1="52" x2="535" y1={159 - tick * 1.3} y2={159 - tick * 1.3} stroke="#dddde2" /><text x="44" y={163 - tick * 1.3} textAnchor="end" fontSize="10" fill="#60606b">{tick}</text></g>)}
      <text transform="translate(15 104) rotate(-90)" textAnchor="middle" fontSize="10">0–100 scale</text>
      {metrics.map((metric, metricIndex) => { const center = 52 + 161 * (metricIndex + 0.5); const total = count * (barWidth + 4) - 4; return <g key={metric.key}>{chart.series.map((series, index) => { const value = series.values[metric.key]; const x = center - total / 2 + index * (barWidth + 4); const height = value === null ? 0 : value * 1.3; return <g key={series.year}><title>{`${series.year} ${metric.name}: ${value === null ? "unavailable" : value}`}</title>{value !== null && <rect x={x} y={159 - height} width={barWidth} height={height} fill={series.color} />}<text x={x + barWidth / 2} y={154 - height} textAnchor="middle" fontSize={count > 3 ? "8" : "10"} fontWeight="600">{value === null ? "N/A" : value}</text></g>; })}<text x={center} y="181" textAnchor="middle" fontSize="11">{metric.label}</text></g>; })}
    </svg>
    <details className="board-data-table"><summary>View chart values</summary><table><thead><tr><th>Metric</th>{chart.series.map((series) => <th key={series.year}>{series.year}</th>)}</tr></thead><tbody>{metrics.map((metric) => <tr key={metric.key}><th>{metric.name}</th>{chart.series.map((series) => <td key={series.year}>{series.values[metric.key] ?? "N/A"}</td>)}</tr>)}</tbody></table></details>
  </figure>;
}
