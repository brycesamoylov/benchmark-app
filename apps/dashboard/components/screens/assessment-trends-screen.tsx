"use client";

import { useState } from "react";
import { NWEAAssessmentTrends } from "@/components/nwea-assessment-trends";
import { AssessmentSchoolLine } from "@/components/charts";
import { AssessmentComparisonView, MeasureControls, SourceValue } from "@/components/assessment-comparison";
import { Select } from "@/components/nwea-controls";
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel } from "@/components/ui";
import { apiRequest, useApi } from "@/lib/api";
import { assessmentKey, assessmentPoints as pp } from "@/lib/assessment-trends";
import type { AssessmentComparison, AssessmentMetric, AssessmentValue } from "@/lib/assessment-trends";

type Context = { can_manage: boolean; years: string[]; schools: Array<{ id: string; name: string; district_code: string }>; metrics: AssessmentMetric[]; history: History[] };
type History = { id: string; source_kind: string; filename: string; checksum: string; school_years: string[]; source_rows: number; normalized_records: number; portfolio_matched: number; portfolio_expected: number; applied_at: string; status: string; can_remove: boolean };
type Preview = { checksum: string; source_kind: string | null; school_years: string[]; source_rows: number; normalized_records: number; portfolio: { matched: number; expected: number }; statuses: Record<string, number>; mappings: Array<{ source_key: string; source_name: string; status: string; portfolio_school_id: string | null; match_method: string }>; errors: Array<{ row: number; field: string; message: string }>; warnings: string[]; can_apply: boolean; restorable: boolean };
type Detail = { school: { id: string; name: string; district_code: string }; facts: Array<AssessmentMetric & { school_year: string; source_kind: string; source_filename: string; value: AssessmentValue }> };

export function AssessmentTrendsScreen() {
  const [tab, setTab] = useState("comparison");
  const [source, setSource] = useState("state");
  const [metric, setMetric] = useState<AssessmentMetric>({ assessment: "M-STEP", subject: "Math", grade: "All Grades" });
  const [period, setPeriod] = useState("latest");
  const [range, setRange] = useState({ start: "", end: "" });
  const [selected, setSelected] = useState<string[]>([]);
  const [school, setSchool] = useState("");
  const [revision, setRevision] = useState(0);
  const [notice, setNotice] = useState("");
  const context = useApi<Context>(`/api/assessment-trends/context?refresh=${revision}`);
  const params = new URLSearchParams({ ...metric, period, refresh: String(revision), ...(range.start ? { start_year: range.start } : {}), ...(range.end ? { end_year: range.end } : {}) });
  selected.forEach(id => params.append("schools", id));
  const comparison = useApi<AssessmentComparison>(`/api/assessment-trends/comparison?${params}`);
  if (context.loading) return <LoadingState label="Loading Assessment Trends" />;
  if (context.error || !context.data) return <ErrorState message={context.error ?? "Assessment Trends is unavailable"} />;
  const changed = (message: string) => { setNotice(message); setRevision(value => value + 1); };
  return <><PageHeader eyebrow="Portfolio assessment history" title="Assessment Trends" description="See how results are changing, which academies need a closer look, and how much comparable data is available." />
    <Select label="Assessment source" value={source} options={[["state", "State assessments (M-STEP / PSAT / SAT)"], ["nwea", "NWEA"]]} onChange={setSource} />
    {source === "nwea" && <NWEAAssessmentTrends />}
    {source === "state" && <>
    <div className="si-tabs" role="tablist" aria-label="Assessment Trends views">{["comparison", "school", ...(context.data.can_manage ? ["data"] : [])].map(value => <button key={value} type="button" role="tab" aria-selected={tab === value} onClick={() => setTab(value)}>{value === "school" ? "School Trends" : value === "comparison" ? "Portfolio Trends" : "Data"}</button>)}</div>{notice && <p role="status">{notice}</p>}
    {tab === "comparison" && (comparison.loading ? <LoadingState label="Comparing assessment results" /> : comparison.error || !comparison.data ? <ErrorState message={comparison.error ?? "Comparison unavailable"} /> : <AssessmentComparisonView data={comparison.data} metrics={context.data.metrics} schools={context.data.schools} metric={metric} onMetric={value => { setMetric(value); setRange({ start: "", end: "" }); }} period={period} onPeriod={value => { setPeriod(value); setRange({ start: "", end: "" }); }} onYears={(start, end) => setRange({ start, end })} selected={selected} onSelected={setSelected} exportUrl={`/api/assessment-trends/export.csv?${params}`} onSchool={id => { setSchool(id); setTab("school"); }} />)}
    {tab === "school" && <SchoolTrends context={context.data} initialSchool={school} initialMetric={metric} />}
    {tab === "data" && context.data.can_manage && <DataTab context={context.data} changed={changed} />}
    </>}
  </>;
}

function SchoolTrends({ context, initialSchool, initialMetric }: { context: Context; initialSchool: string; initialMetric: AssessmentMetric }) {
  const [school, setSchool] = useState(initialSchool || context.schools[0]?.id || "");
  const [query, setQuery] = useState("");
  const [metric, setMetric] = useState(initialMetric);
  const choices = context.schools.filter(item => item.id === school || item.name.toLowerCase().includes(query.toLowerCase()) || item.district_code.includes(query));
  const detail = useApi<Detail>(`/api/assessment-trends/schools/${encodeURIComponent(school)}`);
  const facts = (detail.data?.facts ?? []).filter(item => assessmentKey(item) === assessmentKey(metric)).sort((a, b) => a.school_year.localeCompare(b.school_year));
  const previous = facts.at(-2); const latest = facts.at(-1);
  const chartYears = context.years.filter(year => facts.length && year >= facts[0].school_year && year <= facts.at(-1)!.school_year).sort();
  const delta = previous?.value.numeric != null && latest?.value.numeric != null ? latest.value.numeric - previous.value.numeric : null;
  return <><div className="assessment-controls"><div className="filter-field"><label htmlFor="assessment-school-search">Find academy</label><input id="assessment-school-search" type="search" placeholder="Name or district code" value={query} onChange={event => setQuery(event.target.value)} /></div><Select label="Portfolio academy" value={school} options={choices.map(item => [item.id, item.name])} onChange={setSchool} /><MeasureControls metrics={context.metrics} metric={metric} onChange={setMetric} /></div>
    {detail.loading ? <LoadingState label="Loading school trends" /> : detail.error || !detail.data ? <ErrorState message={detail.error ?? "School trends unavailable"} /> : !facts.length ? <EmptyState title="No results for this academy and measure" message="Choose a different assessment or import more history in Data." /> : <>
      <section className="assessment-takeaway"><span>{metric.assessment} · {metric.subject} · {metric.grade}</span><h2>{detail.data.school.name}</h2><p>Latest stored year: {latest?.school_year} · {latest?.value.display ?? "—"}{previous ? ` · ${pp(delta)} since ${previous.school_year}` : " · One year available"}.</p>{latest?.school_year !== context.years[0] && <p>No {context.years[0]} results are imported for this academy and measure.</p>}</section>
      <Panel title="One measure across years" description="Exact academy results. Missing and suppressed values leave a gap; different assessments are never combined on this chart.">{facts.length > 1 ? <AssessmentSchoolLine labels={chartYears} datasets={[{ label: `${metric.assessment} ${metric.subject} ${metric.grade}`, data: chartYears.map(year => facts.find(item => item.school_year === year)?.value.numeric ?? null) }]} /> : <EmptyState title="More history needed" message="Another year is needed to show a trend." />}</Panel>
      <Panel title="Values and provenance" description="Inspect the original display and source for each year."><div className="data-table-wrap"><table className="data-table"><thead><tr><th>Year</th><th>Measure</th><th>Value and source</th></tr></thead><tbody>{facts.map(item => <tr key={item.school_year}><td>{item.school_year}</td><td>{item.assessment} · {item.subject} · {item.grade}</td><td><SourceValue value={item.value} /></td></tr>)}</tbody></table></div></Panel>
    </>}
  </>;
}

function DataTab({ context, changed }: { context: Context; changed: (message: string) => void }) {
  const [file, setFile] = useState<File | null>(null); const [preview, setPreview] = useState<Preview | null>(null); const [mappings, setMappings] = useState<Record<string, string>>({}); const [busy, setBusy] = useState(""); const [error, setError] = useState("");
  async function upload(apply: boolean) { if (!file) return; setBusy(apply ? "Applying" : "Previewing"); setError(""); const body = new FormData(); body.append("file", file); body.append("resolutions", JSON.stringify(mappings)); if (apply && preview) body.append("checksum", preview.checksum); try { const response = await fetch(`/api/assessment-trends/admin/import/${apply ? "apply" : "preview"}`, { method: "POST", body }); const payload = await response.json(); if (!response.ok) throw new Error(payload.detail ?? "Import failed"); if (apply) { setPreview(null); changed(`Assessment import ${payload.status}.`); } else setPreview(payload); } catch (reason) { setError(reason instanceof Error ? reason.message : "Import failed"); } finally { setBusy(""); } }
  async function remove(item: History) { if (!window.confirm(`Remove ${item.filename} from active Assessment Trends results? A prior source version will become active when available.`)) return; setBusy("Removing"); try { await apiRequest(`/api/assessment-trends/admin/imports/${item.id}`, { method: "DELETE" }); changed("Assessment import removed."); } catch (reason) { setError(reason instanceof Error ? reason.message : "Removal failed"); } finally { setBusy(""); } }
  return <><Panel title="MI School Data reports"><p>For full K–12 or statewide district exports, use <a href="/data/#mi-school-data-import">Data Status → Import MI School Data</a>. That tool also imports enrollment, attendance, demographics, and other recognized measures.</p></Panel><Panel title="Import historical assessment workbook" description="For legacy portfolio workbooks with a School column. Existing assessment imports and their history remain available."><p><a className="import-reference-link" href="/data/#import-assessment-history">Required headers for both workbook formats →</a></p><input aria-label="Assessment workbook" type="file" accept=".xlsx" disabled={!!busy} onChange={event => { setFile(event.target.files?.[0] ?? null); setPreview(null); }} /><div className="si-controls"><button disabled={!file || !!busy} type="button" onClick={() => void upload(false)}>Preview</button><button disabled={!preview?.can_apply || preview.source_kind === "statewide_district" || !!busy} type="button" onClick={() => void upload(true)}>{preview?.restorable ? "Restore import" : "Apply import"}</button>{busy && <span role="status">{busy}…</span>}</div>{error && <p role="alert">{error}</p>}{preview && <div>{preview.source_kind === "statewide_district" && <p role="alert">This is a MI School Data report. Import it through <a href="/data/#mi-school-data-import">Data Status → Import MI School Data</a> so enrollment, attendance, and other recognized measures are saved too. Nothing has been imported from this preview.</p>}<h3>{preview.source_kind?.replaceAll("_", " ")} · {preview.school_years.join(", ")}</h3><p>{preview.source_rows.toLocaleString()} source rows · {preview.normalized_records.toLocaleString()} facts · {preview.portfolio.matched}/{preview.portfolio.expected} portfolio academies</p><p className="si-note">SHA-256: {preview.checksum}</p>{preview.mappings.filter(item => item.status !== "matched").map(item => <label key={item.source_key}>{item.source_name}<select value={mappings[item.source_key] ?? ""} onChange={event => setMappings({ ...mappings, [item.source_key]: event.target.value })}><option value="">Choose academy</option>{context.schools.map(school => <option key={school.id} value={school.id}>{school.name}</option>)}</select></label>)}{preview.errors.map((item, index) => <p role="alert" key={index}>Row {item.row} · {item.field}: {item.message}</p>)}</div>}</Panel>
    <Panel title="Import history" description="Sources remain archived after soft removal and can be downloaded locally."><div className="data-table-wrap"><table className="data-table"><thead><tr><th>Source</th><th>Years</th><th>Status</th><th>Rows / facts</th><th>Portfolio</th><th>Actions</th></tr></thead><tbody>{context.history.map(item => <tr key={item.id}><td>{item.filename}<small className="si-note">{item.source_kind.replaceAll("_", " ")} · {item.checksum}</small></td><td>{item.school_years.join(", ")}</td><td>{item.status}</td><td>{item.source_rows} / {item.normalized_records}</td><td>{item.portfolio_matched}/{item.portfolio_expected}</td><td><a href={`/api/assessment-trends/admin/imports/${item.id}/source`}>Source</a> <button type="button" disabled={!item.can_remove || !!busy} onClick={() => void remove(item)}>Remove</button></td></tr>)}</tbody></table></div></Panel></>;
}

export function AssessmentTrendsDataStatus() { const state = useApi<Context>("/api/assessment-trends/context"); return <Panel title="Assessment Trends sources"><p>{state.loading ? "Checking assessment history…" : state.error ? state.error : `${state.data?.years.length ?? 0} school years · ${state.data?.schools.length ?? 0} portfolio academies · ${state.data?.history.filter(item => item.status === "active").length ?? 0} active source imports`}</p><a href="/assessment-trends/">Open Assessment Trends</a></Panel>; }
