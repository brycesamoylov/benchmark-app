"use client";
import { SchoolIndexUpdates } from "@/components/school-index-updates";

import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel } from "@/components/ui";
import { apiRequest, useApi } from "@/lib/api";
import { AvailabilityHint } from "@/components/availability-hint";
import { filterIndexGroups, indexMetrics, indexScore, indexSupportBuildings, indexSupportLabels } from "@/lib/school-index";
import type { IndexBuilding, IndexContext, IndexDetail, IndexGroup, IndexOverview, IndexPreview } from "@/lib/school-index";

export function SchoolIndexScreen() {
  const params = useSearchParams();
  const selected = params.get("school");
  const [tab, setTab] = useState(selected ? "schools" : "overview");
  const [year, setYear] = useState(params.get("year") ?? "");
  const [query, setQuery] = useState("");
  const [support, setSupport] = useState("all");
  const [descending, setDescending] = useState(false);
  const [revision, setRevision] = useState(0);
  const [message, setMessage] = useState("");
  const context = useApi<IndexContext>(`/api/school-index/context?refresh=${revision}`);
  const overview = useApi<IndexOverview>(`/api/school-index/overview?${new URLSearchParams({ ...(year ? { school_year: year } : {}), refresh: String(revision) })}`);
  if (context.loading || overview.loading) return <LoadingState label="Loading School Index" />;
  if (context.error || overview.error || !context.data || !overview.data) return <ErrorState message={context.error ?? overview.error ?? "School Index is unavailable"} />;
  const data = overview.data;
  const groups = filterIndexGroups(data.groups, query, descending);
  return <>
    <PageHeader eyebrow="State accountability" title="School Index" description="Official building results, grouped by your portfolio schools." />
    <div className="si-controls">
      <div className="si-tabs" aria-label="School Index views">{["overview", "schools", ...(context.data.can_manage ? ["data"] : [])].map(value => <button key={value} type="button" aria-pressed={tab === value} onClick={() => setTab(value)}>{value === "data" ? "Data" : value === "schools" ? "Schools" : "Overview"}</button>)}</div>
      <label>School year <select aria-label="School year" value={year || data.selection.school_year || ""} onChange={event => setYear(event.target.value)}>{!context.data.years.length && <option value="">No imports</option>}{[...new Set([...context.data.years, ...(year ? [year] : [])])].map(value => <option key={value}>{value}</option>)}</select></label>
    </div>
    {message && <p role="status">{message}</p>}
    {tab === "data" && context.data.can_manage ? <ImportPanel context={context.data} changed={(notice) => { setMessage(notice); setYear(""); setRevision(value => value + 1); }} /> : <>
      {!data.summary ? <EmptyState title="No School Index data for this year" message="Choose another year or import a School Index workbook in Data." /> : <>
        {tab === "overview" && <>
          <section className="si-kpis" aria-label="Portfolio School Index summary">
            <article className="metric-card"><span>Median Overall Index</span><strong>{indexScore(data.summary.overall_median)}</strong><small>{data.summary.reported_buildings} official buildings · 0–100</small></article>
            <article className="metric-card"><span>Portfolio coverage</span><strong>{data.summary.matched_buildings}/{data.summary.expected_buildings}</strong><small>Buildings across {data.summary.portfolio_groups} school groups</small></article>
            {Object.entries(data.summary.support_counts).map(([key, count]) => <button type="button" className={`metric-card si-support-card si-category-${key}`} key={key} aria-pressed={support === key} aria-label={`Show ${key === "universal" ? "Universal Support" : key.toUpperCase()} buildings (${count})`} onClick={() => { setSupport(current => current === key ? "all" : key); setQuery(""); }}><span>{key === "universal" ? "Universal Support" : key.toUpperCase()}</span><strong>{count}</strong><small>{indexSupportLabels[key]}{key === "universal" ? "" : " · Official buildings"}</small><span className="si-card-action">{support === key ? "Showing buildings · click to clear" : "View buildings →"}</span></button>)}
          </section>
          {support === "all" && <Panel title="Component medians" description="Median of reported portfolio building values. Each component can cover a different set of buildings."><div className="si-components">{data.components.filter(item => item.key !== "overall_index").map(item => <div key={item.key}><span>{item.label}</span><strong>{indexScore(item.median)}</strong><small>{item.reported_buildings}/{item.total_buildings} buildings reported</small></div>)}</div></Panel>}
        </>}
        <div className="si-controls"><label className="si-search">Find portfolio school <input type="search" aria-label="Find portfolio school" placeholder="School name, building, or code" value={query} onChange={event => setQuery(event.target.value)} /></label><label>Support category<select aria-label="Support category" value={support} onChange={event => setSupport(event.target.value)}><option value="all">All categories</option>{Object.entries(indexSupportLabels).map(([key, label]) => <option key={key} value={key}>{key === "universal" ? label : `${key.toUpperCase()} · ${label}`}</option>)}</select></label><button type="button" onClick={() => setDescending(value => !value)}>School {descending ? "Z–A" : "A–Z"}</button>{support === "all" && <span>{groups.length} school groups</span>}{support !== "all" && <button onClick={() => setSupport("all")}>Clear category filter</button>}</div>
        {support !== "all" ? <SupportBuildings key={support} groups={data.groups} category={support} query={query} descending={descending} /> : <>
          {!groups.length && <EmptyState title="No schools match" message="Try a school name or building code, or clear the search." />}
          <div className="si-groups">{groups.map(group => <GroupCard key={`${group.portfolio_school_id}-${tab}`} group={group} expanded={tab === "schools" && (!selected || selected === group.portfolio_school_id)} />)}</div>
        </>}
        <p className="si-note">Scores are official building results. Multi-building ranges describe the individual results and are not official academy scores. Unavailable components are excluded from medians.</p>
      </>}
    </>}
    {data.source && <p className="si-note">{data.selection.school_year} · {data.source.filename} · Source {data.source.checksum} · {data.source.statewide_rows.toLocaleString()} statewide records retained for future comparisons.</p>}
  </>;
}

function SupportBuildings({ groups, category, query, descending }: { groups: IndexGroup[]; category: string; query: string; descending: boolean }) {
  const [expanded, setExpanded] = useState<string | null>(null);
  const rows = indexSupportBuildings(groups, category, query, descending);
  return <Panel title={indexSupportLabels[category]} description={`${rows.length} matching official buildings across ${new Set(rows.map(row => row.academy)).size} portfolio academies. Select a building to see its components and identification details.`}>
    {!rows.length ? <EmptyState title="No matching buildings" message="Clear the search or choose another support category." /> : <div className="data-table-wrap"><table className="data-table si-support-results"><thead><tr><th>Academy / building</th><th className="si-index-number">Overall Index</th><th>Support reason</th></tr></thead><tbody>{rows.map(({ academy, building }) => <SupportRow key={building.id} academy={academy} building={building} expanded={expanded === building.id} onToggle={() => setExpanded(current => current === building.id ? null : building.id)} />)}</tbody></table></div>}
  </Panel>;
}

function SupportRow({ academy, building, expanded, onToggle }: { academy: string; building: IndexBuilding; expanded: boolean; onToggle: () => void }) {
  return <><tr><th scope="row"><strong>{academy}</strong><button className="si-building-link" aria-expanded={expanded} onClick={onToggle}>{building.name} {expanded ? "−" : "+"}</button><small className="si-note">Building {building.building_code}</small></th><td className="si-index-number">{indexScore(building.values.overall_index)}</td><td>{building.support_reason ?? "Unavailable"}{building.support_subgroups && <small className="si-note">{building.support_subgroups}</small>}</td></tr>{expanded && <tr><td colSpan={3}><BuildingResults building={building} /></td></tr>}</>;
}

export function BuildingResults({ building }: { building: IndexBuilding }) {
  return <article className="si-building">
    <h3>{building.name}</h3><p className="si-note">Building {building.building_code}{building.grades ? ` · Grades ${building.grades}` : ""}</p>
    {building.closed && <p className="si-warning">Closed{building.close_date ? ` · ${building.close_date}` : ""}. Included because this building is configured in the portfolio.</p>}
    <div className="si-components">{Object.entries(indexMetrics).map(([key, label]) => <div key={key}><span>{label}</span><strong>{building.values[key as keyof typeof indexMetrics] == null ? <AvailabilityHint label="Unavailable" explanation={`The official School Index file provides no ${label} score for building ${building.building_code}. The file does not identify suppression or applicability for this absent component. Check the source year and building in Data Status.`} /> : indexScore(building.values[key as keyof typeof indexMetrics])}</strong></div>)}</div>
    <dl className="si-support"><div><dt>Support category</dt><dd>{building.support_category}</dd></div><div><dt>Reason</dt><dd>{building.support_reason ?? "Unavailable"}</dd></div><div><dt>Identified subgroups</dt><dd>{building.support_subgroups ?? "None reported"}</dd></div><div><dt>Identification</dt><dd>{building.support_cycle ?? "Unavailable"}</dd></div></dl>
  </article>;
}

function GroupCard({ group, expanded }: { group: IndexGroup; expanded: boolean }) {
  const [open, setOpen] = useState(expanded);
  return <section className="si-group"><button type="button" className="si-group-trigger" aria-expanded={open} onClick={() => setOpen(value => !value)}><span><strong>{group.name}</strong><small>{group.building_count}/{group.configured_building_count} buildings available{group.has_closed_building ? " · Closed building warning" : ""}</small></span><span>{group.configured_building_count === 1 ? indexScore(group.overall_value) : `${indexScore(group.overall_min)} – ${indexScore(group.overall_max)}`}<small>{group.configured_building_count === 1 ? "Overall Index" : "Building Overall Index range"}</small></span><span aria-hidden="true">{open ? "−" : "+"}</span></button>
    <p className="si-statuses">{Object.entries(group.support_counts).map(([name, count]) => `${name}: ${count}`).join(" · ") || "No reported results"}</p>
    {open && <div>{group.buildings.map(building => <BuildingResults key={building.id} building={building} />)}</div>}
  </section>;
}

async function upload(path: string, file: File, checksum?: string) {
  const body = new FormData(); body.append("file", file); if (checksum) body.append("checksum", checksum);
  const response = await fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL ?? ""}${path}`, { method: "POST", body });
  const result = await response.json(); if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "The upload failed");
  return result as IndexPreview & { status: string };
}

function ImportPanel({ context, changed }: { context: IndexContext; changed: (notice: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<IndexPreview | null>(null);
  const [busy, setBusy] = useState(""); const [notice, setNotice] = useState(""); const [error, setError] = useState("");
  async function process(apply: boolean) {
    if (!file || (apply && !preview?.can_apply)) return;
    setBusy(apply ? "Applying" : "Previewing"); setError(""); setNotice("");
    try {
      const result = await upload(`/api/school-index/admin/import/${apply ? "apply" : "preview"}`, file, apply ? preview?.checksum : undefined);
      if (apply) { setPreview(null); changed(`Import ${result.status}. ${result.statewide_rows.toLocaleString()} statewide records retained.`); } else setPreview(result);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Import failed"); } finally { setBusy(""); }
  }
  async function remove(id: string, year: string) {
    if (!window.confirm(`Remove the ${year} import from active results? The previous import for that year will become active, if available. The source is retained and can be restored by uploading it again.`)) return;
    setBusy("Removing"); setError("");
    try { await apiRequest(`/api/school-index/admin/imports/${id}`, { method: "DELETE" }); changed("Import removed from active results."); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Removal failed"); } finally { setBusy(""); }
  }
  return <>
    <Panel title="Import School Index workbook" description="Upload the full statewide XLSX. The school year comes from the file. Normal screens show your configured portfolio schools.">
      <p><a className="import-reference-link" href="/data/#import-school-index">Required headers and import instructions →</a></p>
      <input type="file" accept=".xlsx" aria-label="School Index workbook" disabled={!!busy} onChange={event => { setFile(event.target.files?.[0] ?? null); setPreview(null); setError(""); setNotice(""); }} />
      <div className="si-controls"><button type="button" disabled={!file || !!busy} onClick={() => void process(false)}>Preview</button><button type="button" disabled={!preview?.can_apply || !!busy} onClick={() => void process(true)}>{preview?.restorable ? "Restore import" : "Apply import"}</button>{busy && <span role="status">{busy}…</span>}</div>
      {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
      {preview && <p className="si-note" style={{ overflowWrap: "anywhere" }}>Source SHA-256: {preview.checksum}</p>}
      {preview && <div><h3>{preview.school_year ?? "Invalid year"} import preview</h3><p>{preview.statewide_rows.toLocaleString()} statewide records · {preview.portfolio.matched_buildings}/{preview.portfolio.expected_buildings} portfolio buildings · {preview.portfolio.groups} school groups</p>{preview.warnings.map(item => <p className="si-warning" key={item}>{item}</p>)}{preview.portfolio.closed.map(item => <p key={item.building_code}>Closed: {item.source_building_name} ({item.building_code})</p>)}{preview.portfolio.missing.map(item => <p key={item.building_code}>Missing: {item.portfolio_school_name} ({item.building_code})</p>)}{preview.errors.map((item, i) => <p role="alert" key={i}>Row {item.row} · {item.field}: {item.message}</p>)}{!preview.can_apply && <p role="alert">Apply requires a valid workbook with at least one matched portfolio building.</p>}</div>}
    </Panel>
    <SchoolIndexUpdates changed={changed} />
    <Panel title="Import history" description="Removing an active import restores the previous version for that year. Archived sources remain available."><div className="data-table-wrap"><table className="data-table"><thead><tr><th>Year / source</th><th>Status</th><th>Statewide</th><th>Portfolio buildings</th><th>Applied</th><th>Action</th></tr></thead><tbody>{context.history.map(item => <tr key={item.id}><td>{item.school_year}<br />{item.filename}{item.source_url && <a className="si-note" href={item.source_url} target="_blank" rel="noreferrer">Official source</a>}<small className="si-note">{item.checksum}</small></td><td>{item.status}</td><td>{item.statewide_rows.toLocaleString()}</td><td>{item.portfolio_matched}/{item.portfolio_expected}</td><td>{new Date(item.applied_at).toLocaleString()}</td><td><button type="button" disabled={!item.can_remove || !!busy} onClick={() => void remove(item.id, item.school_year)}>Remove import</button></td></tr>)}</tbody></table></div>{!context.history.length && <p>No School Index imports yet.</p>}</Panel>
  </>;
}

export function SchoolIndexGoalContext({ portfolioId }: { portfolioId: string }) {
  const [show, setShow] = useState(false);
  return <section className="si-goal-context"><h3>School Index context</h3><p>Supporting evidence only. These results do not change goal evaluation.</p><button type="button" aria-expanded={show} onClick={() => setShow(value => !value)}>{show ? "Hide School Index context" : "Show School Index context"}</button>{show && <GoalIndexDetails portfolioId={portfolioId} />}</section>;
}

function GoalIndexDetails({ portfolioId }: { portfolioId: string }) {
  const state = useApi<IndexDetail>(`/api/school-index/schools/${encodeURIComponent(portfolioId)}`);
  if (state.loading) return <p role="status">Loading School Index…</p>;
  if (!state.data || state.error) return <p>No School Index results are available for this school.</p>;
  return <><p>{state.data.selection.school_year} · <a href={`/school-index/?school=${encodeURIComponent(portfolioId)}`}>Open School Index detail</a></p>{state.data.school.buildings.map(building => <BuildingResults key={building.id} building={building} />)}</>;
}

export function SchoolIndexDataStatus() {
  const state = useApi<IndexOverview>("/api/school-index/overview");
  return <Panel title="School Index source"><p>{state.loading ? "Checking School Index…" : state.error ? state.error : !state.data?.source ? "No School Index import is active." : `${state.data.selection.school_year} · ${state.data.source.validation_status} · ${state.data.source.statewide_rows.toLocaleString()} statewide records retained · ${state.data.summary?.matched_buildings}/${state.data.summary?.expected_buildings} portfolio buildings`}</p>{state.data?.source && <p>{state.data.source.filename} · {state.data.source.checksum}</p>}<a href="/school-index/">Open School Index</a></Panel>;
}
