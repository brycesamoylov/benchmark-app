"use client";

import { useState } from "react";
import { ArrowRight, Check, CheckCircle2, Download, FileArchive, FileText, Folder, ShieldCheck, Upload } from "lucide-react";
import { PageHeader, Panel, LoadingState, ErrorState } from "@/components/ui";
import { API_BASE, useApi } from "@/lib/api";
import { setupFiles, workbookFolders, setupStep, validateSetupFile, type SetupPreview, type SetupStatus } from "@/lib/setup";

export function SetupScreen() {
  const { data: status, loading, error: statusError } = useApi<SetupStatus>("/api/setup/status");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<SetupPreview | null>(null);
  const [complete, setComplete] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState<"preview" | "install" | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (loading) return <LoadingState label="Checking setup" />;
  if (!status || statusError) return <ErrorState message={statusError ?? "Setup status is unavailable."} />;
  const installed = complete || status.installed;
  const step = setupStep(preview, installed);

  async function submit(apply: boolean) {
    if (!file || busy) return;
    setBusy(apply ? "install" : "preview"); setError(null);
    try {
      const response = await fetch(`${API_BASE}/api/setup/${apply ? "install" : "preview"}`, {
        method: "POST", headers: {
          "Content-Type": "application/zip",
          ...(apply ? { "X-Benchmark-Preview": preview?.confirmation_token ?? "", "X-Benchmark-Aggregate-Confirmed": confirmed ? "yes" : "no" } : {}),
        }, body: file,
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "The package could not be processed.");
      if (apply) { setComplete(true); setFile(null); }
      else { setPreview(payload); setConfirmed(false); }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Setup failed. Please try again.");
    } finally { setBusy(null); }
  }

  return <>
    <PageHeader eyebrow="Setup & import" title="Your portfolio, ready in three steps" description="Download the shared folder as a ZIP, review the package, and open Benchmark with your saved results and goals." />
    <ol className="setup-progress" aria-label="Setup progress">{["Prepare your ZIP", "Review & install", "Open Benchmark"].map((label, index) => <li key={label} aria-current={step === index + 1 ? "step" : undefined} className={step >= index + 1 ? "is-current" : ""}><span>{step > index + 1 ? <Check size={17} /> : index + 1}</span>{label}</li>)}</ol>
    {status.synthetic_only && <div className="setup-notice"><ShieldCheck size={20} /><div><strong>Fictional demo environment</strong><p>This wizard accepts fictional packages only. Try the fictional example ZIP; company data belongs in your private hosted installation.</p></div></div>}
    {error && <div role="alert"><ErrorState message={error} /></div>}
    {installed ? <>
      <Panel title="Setup is complete" className="setup-complete"><CheckCircle2 size={40} aria-hidden="true" /><p>Your saved database, goals and source archives are connected. Published goal revisions and NWEA results are preserved.</p><div className="setup-actions"><a className="primary-button setup-action" href="/">Open overview <ArrowRight size={17} /></a><a className="secondary-button setup-action" href="/authorizer-goals/">Review authorizer goals</a></div><p>Use the import destinations below for future updates. Setup will not overwrite this installation.</p></Panel>
      <ImportDestinations />
    </> : <div className="setup-columns">
      <div className="setup-main">
        <Panel title="1. Download the shared folder" description="Keep the six files and seven folders together.">
          <p>In Google Drive, download the folder containing the files listed here. Drive prepares a ZIP. You can also zip that folder on your computer.</p>
          <div className="setup-actions">{status.drive_url ? <a className="primary-button setup-action" href={status.drive_url} target="_blank" rel="noopener noreferrer">Open shared Drive folder <ArrowRight size={16} /></a> : <p className="setup-muted">Ask your administrator for the shared Drive folder link.</p>}</div>
          <p><strong>Upload the ZIP directly.</strong> You do not need to unzip it or choose thirteen files individually. One enclosing folder is supported.</p>
          <a className="setup-download" href={`${API_BASE}/api/setup/example.zip`}><Download size={17} /> Download fictional example ZIP</a>
        </Panel>
        <Panel title="2. Choose and review your package" description="Checks run before anything is installed. The current database is preserved.">
          {!status.can_setup ? <p>Setup is disabled for this installation. Contact your administrator.</p> : <>
            <label className="setup-upload"><FileArchive size={32} /><strong>{file?.name ?? "Choose setup ZIP"}</strong><span>ZIP · up to {status.maximum_upload_mb} MB</span><input aria-label="Choose setup ZIP" type="file" accept=".zip,application/zip" disabled={!!busy} onChange={event => {
              const selected = event.target.files?.[0] ?? null;
              setPreview(null); setConfirmed(false); setError(selected ? validateSetupFile(selected) : null);
              setFile(selected && !validateSetupFile(selected) ? selected : null);
            }} /></label>
            <button className="primary-button setup-action" disabled={!file || !!busy} onClick={() => void submit(false)}><Upload size={17} />{busy === "preview" ? "Checking package…" : "Preview package"}</button>
          </>}
        </Panel>
        {preview && <Panel title="3. Confirm installation" description="Restore the saved state; existing results are not recalculated or imported twice.">
          <SetupSummary preview={preview} />
          <p>Workbook archives will be reconnected by checksum. Your previous workspace stays intact. The selected installation persists after a restart.</p>
          <label className="setup-confirm"><input type="checkbox" checked={confirmed} disabled={!!busy} onChange={event => setConfirmed(event.target.checked)} /><span>I confirm this is an approved aggregate-only package with no individual student records, and I want to activate this restored installation.</span></label>
          <button className="primary-button setup-action" disabled={!confirmed || !!busy} onClick={() => void submit(true)}>{busy === "install" ? "Installing…" : "Install & open portfolio"}<ArrowRight size={17} /></button>
        </Panel>}
      </div>
      <Panel title="Your package checklist" description="Use these exact filenames and folder names." className="setup-checklist">
        <h3>Configuration and saved data</h3><ul>{setupFiles.map(item => <li key={item.name}><FileText size={17} /><div><code>{item.name}</code><small>{item.purpose}</small></div></li>)}</ul>
        <h3>Workbook folders</h3><ul>{workbookFolders.map(item => <li key={item.name}><Folder size={17} /><div><code>{item.name}</code><small>{item.purpose}</small></div></li>)}</ul>
        <p className="setup-muted">Each workbook folder needs its original Excel or CSV file(s). Include a consistent <code>benchmark.sqlite</code> backup; it preserves NWEA aggregates even when the original calculator JSON is unavailable.</p>
      </Panel>
    </div>}
  </>;
}

export function SetupSummary({ preview }: { preview: SetupPreview }) {
  return <><dl className="setup-summary">{[
    ["Portfolio schools", preview.schools], ["Workbooks", preview.workbooks],
    ["Archive references matched", preview.archive_references], ["NWEA calculator aggregates", preview.nwea_results],
    ["Legacy NWEA summaries", preview.legacy_nwea], ["Saved goal revisions", preview.goal_revisions],
  ].map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl><ul className="setup-folder-results">{preview.folders.map(folder => <li key={folder.name}><CheckCircle2 size={16} /><code>{folder.name}</code><span>{folder.files} {folder.files === 1 ? "file" : "files"}</span></li>)}</ul></>;
}

export function ImportDestinations() {
  return <Panel title="Where to import future updates" description="Keep using your shared Drive files. Preview each update on its import screen before applying it."><div className="setup-destinations">{workbookFolders.map(item => <a key={item.name} href={item.href}><Folder size={19} /><span><strong>{item.name}</strong><small>{item.purpose}</small></span><ArrowRight size={17} /></a>)}<a href="/nwea-results/"><FileText size={19} /><span><strong>NWEA aggregate JSON</strong><small>Use NWEA Results for a new calculator export. Saved results are already in the restored database.</small></span><ArrowRight size={17} /></a></div></Panel>;
}
