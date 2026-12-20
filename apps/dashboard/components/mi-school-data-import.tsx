"use client";

import { useState } from "react";
import { useApi } from "@/lib/api";
import { ErrorState, Panel } from "@/components/ui";

type Preview = {
  filename: string; token: string; school_years: string[]; records: number;
  matched_districts: number; expected_districts: number; changed_fields: number;
  preserved_fields: number; skipped_rows: number; already_imported: boolean;
  domains: Record<string, number>; statuses: Record<string, number>;
  measure_columns: string[]; schools: Array<{ name: string; district_code: string }>;
  errors: Array<{ row: number; message: string; field?: string }>; warnings: string[]; can_apply: boolean;
};
type History = { id: string; imported_at: string; filename: string; school_years: string[]; records: number; changed_fields: number };

export function MISchoolDataImport() {
  const [refresh, setRefresh] = useState(0);
  const context = useApi<{ can_manage: boolean; history: History[] }>(`/api/mi-school-data/context?refresh=${refresh}`);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  async function submit(apply: boolean) {
    if (!file || busy) return;
    setBusy(true); setError(null); setSuccess(null);
    try {
      const form = new FormData(); form.append("file", file);
      if (apply && preview) form.append("token", preview.token);
      const response = await fetch(`/api/mi-school-data/admin/import/${apply ? "apply" : "preview"}`, { method: "POST", body: form });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail ?? "The report could not be imported.");
      if (apply) {
        setSuccess(`Imported ${result.records} aggregate records for ${result.school_years.join(", ")}. Reload other open pages to see the update.`);
        setPreview(null); setRefresh(value => value + 1);
      } else setPreview(result);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Import failed."); }
    finally { setBusy(false); }
  }
  return <section id="mi-school-data-import"><Panel title="Import MI School Data" description="One upload for school context and assessment results. Previous years and measures absent from the file are retained.">
    <p>Upload the full K–12 export or a smaller statewide district export. Columns are matched by header name, in any order. A blank in a supplied measure column replaces that result with unavailable; suppression and bounded percentages remain protected.</p>
    {context.error && <ErrorState message={context.error} />}
    {context.data?.can_manage && <>
      <label className="filter-field">MI School Data CSV or Excel file (up to 25 MB)<input type="file" accept=".csv,.xlsx" disabled={busy} onChange={event => { setFile(event.target.files?.[0] ?? null); setPreview(null); setSuccess(null); setError(null); }} /></label>
      <button className="primary-button" type="button" disabled={!file || busy} onClick={() => void submit(false)}>{busy ? "Processing…" : "Preview import"}</button>
    </>}
    {error && <p role="alert">{error}</p>}{success && <p role="status">{success}</p>}
    {preview && <div aria-label="MI School Data import preview">
      {preview.school_years && <><h3>{preview.school_years.join(", ")} · {preview.filename}</h3><p>{preview.matched_districts} of {preview.expected_districts} portfolio districts matched by official codes · {preview.records} aggregate records · {preview.skipped_rows} rows outside the portfolio skipped.</p>
        <p>{preview.changed_fields} supplied measure values or statuses will change. {preview.preserved_fields} omitted measure fields on matching records will be retained. Omitted schools and other years remain unchanged.</p>
        <div className="data-table-wrap"><table className="data-table"><thead><tr><th>Data included</th><th>Aggregate records</th></tr></thead><tbody>{Object.entries(preview.domains).map(([domain, count]) => <tr key={domain}><td>{domain.replaceAll("_", " ")}</td><td>{count}</td></tr>)}</tbody></table></div>
        <p>{Object.entries(preview.statuses).map(([status, count]) => `${count} ${status} measure cells`).join(" · ")}</p>
        <details><summary>Matched schools and recognized columns</summary><p>{preview.schools.map(school => `${school.name} (${school.district_code})`).join("; ")}</p><ul>{preview.measure_columns.map(column => <li key={column}>{column}</li>)}</ul></details>
      </>}
      {preview.already_imported && <p>This file has already been imported.</p>}
      {preview.warnings.map((warning, index) => <p key={index}>{warning}</p>)}
      {preview.errors.map((issue, index) => <p role="alert" key={index}>Row {issue.row}: {issue.message}{issue.field ? ` (${issue.field})` : ""}</p>)}
      <div className="page-actions"><button className="secondary-button" type="button" disabled={busy} onClick={() => setPreview(null)}>Cancel</button><button className="primary-button" type="button" disabled={!preview.can_apply || busy} onClick={() => void submit(true)}>Confirm import</button></div>
    </div>}
    {!!context.data?.history.length && <details><summary>MI School Data import history ({context.data.history.length})</summary><div className="data-table-wrap"><table className="data-table"><thead><tr><th>File</th><th>School years</th><th>Imported</th><th>Records</th></tr></thead><tbody>{context.data.history.map(item => <tr key={item.id}><td>{item.filename}</td><td>{item.school_years.join(", ")}</td><td>{new Date(item.imported_at).toLocaleString()}</td><td>{item.records}</td></tr>)}</tbody></table></div></details>}
    <p>NWEA aggregate JSON and School Index use their existing separate import tools. Historical assessment workbooks with a School column still use Assessment Trends → Data.</p>
  </Panel></section>;
}
