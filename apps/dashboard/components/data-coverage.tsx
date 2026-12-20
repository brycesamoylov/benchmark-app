"use client";
import { useState } from "react";
import { useApi } from "@/lib/api";
import { Panel } from "@/components/ui";
type Row = { source: string; school: string; source_school?: string; building: string | null; year: string; metric: string; population: string; status: string; next_input: string };
type Coverage = { counts: Array<{ source: string; status: string; count: number; unit: string }>; rows: Row[]; context_headings: number; assessment_imports?: Array<{ filename: string; years: string[]; matched: number; expected: number; source_rows: number }> };
export const coverageLabels: Record<string,string> = { reported: "Reported", suppressed: "Suppressed", source_unavailable: "Unavailable in source", not_applicable: "Not applicable", missing_import: "Missing required input", population_definition_mismatch: "Population or definition mismatch", bounded: "Bounded value" };
export function DataCoverage() {
  const state = useApi<Coverage>("/api/review/coverage");
  const [source, setSource] = useState(""); const [school, setSchool] = useState(""); const [year, setYear] = useState(""); const [status, setStatus] = useState("attention"); const [page, setPage] = useState(0);
  const data = state.data;
  const rows = (data?.rows ?? []).filter(r => (!source || r.source === source) && (!school || r.school === school) && (!year || r.year === year) && (status === "attention" ? r.status !== "reported" : !status || r.status === status));
  const sources = [...new Set(data?.rows.map(r => r.source))]; const schools = [...new Set(data?.rows.map(r => r.school))].sort(); const years = [...new Set(data?.rows.map(r => r.year))].sort().reverse();
  return <Panel title="Why a result is unavailable" description="Suppressed results, missing inputs, and unmatched populations have different meanings. Counts are metric records or component values—not students.">
    <p>Suppressed results are withheld by the source. Unavailable components have no supplied score; we do not assume why. Bounded percentages such as &lt;5% remain ranges. Missing data never becomes zero.</p>
    <a className="button" href="/api/review/coverage/report" download>Download reviewer explanation</a>
    {state.loading && <p role="status">Checking data coverage…</p>}{state.error && <p role="alert">{state.error}</p>}
    {data && <>
      <div className="review-coverage-summary">{data.counts.map(c => <div key={c.source+c.status}><strong>{c.count.toLocaleString()}</strong><span>{c.source} · {coverageLabels[c.status]}</span><small>{c.unit}</small></div>)}</div>
      <p>{data.context_headings} contract headings are displayed as context and excluded from evaluable-goal totals.</p>
      <details><summary>Check assessment import matching</summary>{data.assessment_imports?.map(b => <p key={b.filename+b.years.join()}><strong>{b.filename}</strong> · {b.years.join(", ")} · {b.matched}/{b.expected} portfolio schools matched · {b.source_rows} source rows. Matching coverage does not mean every source cell contains a score.</p>)}<p>Missing-result rows below identify absent assessment contexts. They do not establish whether a school serves the tested grade. Blank matched cells are listed separately as unavailable in the source.</p></details>
      <div className="review-filters">{[["Source", source, sources, setSource], ["School", school, schools, setSchool], ["Year / window", year, years, setYear]] .map(([label, value, options, setter]) => <label key={label as string}>{label as string}<select value={value as string} onChange={e => { (setter as (value:string)=>void)(e.target.value); setPage(0); }}><option value="">All</option>{(options as string[]).map(v => <option key={v}>{v}</option>)}</select></label>)}<label>Status<select value={status} onChange={e => { setStatus(e.target.value); setPage(0); }}><option value="attention">Needs attention</option><option value="">All statuses</option>{Object.entries(coverageLabels).map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select></label></div>
      <div className="data-table-wrap"><table className="data-table"><thead><tr><th>Source / school</th><th>Year / metric</th><th>Status</th><th>Explanation / next input</th></tr></thead><tbody>{rows.slice(page*50,(page+1)*50).map((r,i) => <tr key={i}><td>{r.source}<strong className="si-note">{r.school}</strong>{r.source_school && <small>Source name: {r.source_school}</small>}{r.building && <small>{r.building}</small>}</td><td>{r.year}<small className="si-note">{r.metric} · {r.population}</small></td><td>{coverageLabels[r.status]}</td><td>{r.next_input}</td></tr>)}</tbody></table></div>
      <div className="si-controls"><button disabled={!page} onClick={() => setPage(p=>p-1)}>Previous</button><span>{rows.length} matching items · Page {page+1}</span><button disabled={(page+1)*50 >= rows.length} onClick={() => setPage(p=>p+1)}>Next</button></div>
    </>}
  </Panel>;
}
