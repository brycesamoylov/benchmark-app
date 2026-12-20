"use client";
import { useState } from "react";
import type { IndexPreview } from "@/lib/school-index";
type FileLink = { school_year: string; source_url: string; filename: string; year_imported: boolean };
type Preview = IndexPreview & { source_url: string; update_type: string };
export function SchoolIndexUpdates({ changed }: { changed: (notice: string) => void }) {
  const [files, setFiles] = useState<FileLink[] | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(""); const [error, setError] = useState("");
  async function request(action: string, payload?: object) {
    setBusy(action); setError("");
    try {
      const response = await fetch(`/api/school-index/admin/updates/${action}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: payload ? JSON.stringify(payload) : undefined });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "The update could not be checked. Manual upload is still available.");
      if (action === "check") { setFiles(data.files); setPreview(null); }
      if (action === "preview") setPreview(data);
      if (action === "apply") { changed("Official School Index update imported."); setPreview(null); }
    } catch (e) { setError(e instanceof Error ? e.message : "The update failed. Manual upload is still available."); }
    finally { setBusy(""); }
  }
  return <section className="si-goal-context"><h3>Official yearly updates</h3><p>Check MDE's public statewide results, review the file, then confirm the import. An internet connection is required; existing data stays available offline.</p>
    <button type="button" disabled={!!busy} onClick={() => void request("check")}>Check for updates</button>
    {busy && <p role="status">{busy === "check" ? "Checking MDE…" : busy === "preview" ? "Downloading and validating…" : "Importing…"}</p>}
    {error && <p role="alert">{error}</p>}
    {files && <div className="data-table-wrap"><table className="data-table"><thead><tr><th>Year</th><th>Current data</th><th>Official source</th><th>Review</th></tr></thead><tbody>{files.map(f => <tr key={f.source_url}><td>{f.school_year}</td><td>{f.year_imported ? "Year imported; review to check for revisions" : "Year not imported"}</td><td><a href={f.source_url} target="_blank" rel="noreferrer">{f.filename}</a></td><td><button disabled={!!busy} onClick={() => void request("preview", { source_url: f.source_url })}>Download and preview</button></td></tr>)}</tbody></table></div>}
    {preview && <div><h4>{preview.school_year} · {preview.update_type.replaceAll("_", " ")}</h4><p>{preview.statewide_rows.toLocaleString()} statewide records · {preview.portfolio.matched_buildings}/{preview.portfolio.expected_buildings} portfolio buildings</p><p className="si-note">{preview.source_url}<br />SHA-256: {preview.checksum}</p>
      {preview.warnings.map(w => <p key={w}>{w}</p>)}{preview.errors.map((e,i) => <p role="alert" key={i}>{e.field}: {e.message}</p>)}
      {preview.portfolio.missing.map(m => <p key={m.building_code}>Missing: {m.portfolio_school_name} ({m.building_code})</p>)}
      <p>This changes School Index data for this year. Other years and NWEA results are retained.</p>
      <button disabled={!!busy || !preview.can_apply || preview.already_imported} onClick={() => void request("apply", { source_url: preview.source_url, checksum: preview.checksum })}>Confirm import</button> <button disabled={!!busy} onClick={() => setPreview(null)}>Cancel</button>
    </div>}
  </section>;
}
