"use client";

import { Database, FileCheck2, Pencil, Plus, Search, Trash2, Upload } from "lucide-react";
import { useEffect, useState } from "react";

import { NWEAScatter, NWEATrendChart } from "@/components/charts";
import { NWEAPeriodComparison } from "@/components/nwea-period-comparison";
import { FilterBar, Select, Toggle } from "@/components/nwea-controls";
import { BoardReports } from "@/components/screens/nwea-board-report";
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel } from "@/components/ui";
import { apiRequest, useApi } from "@/lib/api";
import type {
  NWEAAdminData,
  NWEAContext,
  NWEAMetric,
  NWEAOverview,
  NWEAPreview,
  NWEARecord,
  NWEASchoolOption,
  NWEASchoolHistory,
  NWEASeason,
  NWEASubject,
  NWEATrends,
} from "@/lib/types";

type Tab = "overview" | "schools" | "trends" | "reports" | "data";
const metrics: Array<[NWEAMetric, string]> = [
  ["median_growth", "Median Growth"],
  ["percent_meeting_growth", "% Meeting Growth"],
  ["average_achievement_percentile", "Achievement Percentile"],
];
const seasonLabels: Record<NWEASeason, string> = {
  fall: "Fall → Fall",
  winter: "Fall → Winter",
  spring: "Fall → Spring",
};

export function NWEAScreen() {
  const context = useApi<NWEAContext>("/api/nwea/context");
  const [tab, setTab] = useState<Tab>("overview");
  const [activeSeason, setActiveSeason] = useState<NWEASeason>("spring");
  const [importSeason, setImportSeason] = useState<NWEASeason>("spring");
  if (context.loading) return <LoadingState label="Loading NWEA Growth" />;
  if (context.error || !context.data) {
    return <ErrorState message={context.error ?? "NWEA context is unavailable."} />;
  }
  const tabs: Array<[Tab, string]> = [
    ["overview", "Overview"],
    ["schools", "Schools"],
    ["trends", "Trends"],
    ["reports", "Board Reports"],
    ...(context.data.can_manage ? ([["data", "Data"]] as Array<[Tab, string]>) : []),
  ];
  return (
    <>
      <PageHeader
        eyebrow="NWEA MAP Growth"
        title="NWEA Growth"
        description="Historical school summaries imported by copy and paste. These are separate from the local calculator JSON in NWEA Results."
      />
      <div className="nwea-tabs" role="tablist" aria-label="NWEA sections">
        {tabs.map(([value, label]) => (
          <button key={value} className={tab === value ? "active" : ""} type="button" role="tab" aria-selected={tab === value} onClick={() => setTab(value)}>{label}</button>
        ))}
      </div>
      {tab === "overview" && <OverviewTab season={activeSeason} setSeason={setActiveSeason} />}
      {tab === "schools" && <SchoolsTab season={activeSeason} setSeason={setActiveSeason} canManage={context.data.can_manage} onImport={(season) => { setImportSeason(season); setTab("data"); }} />}
      {tab === "trends" && <TrendsTab season={activeSeason} setSeason={setActiveSeason} />}
      {tab === "reports" && <BoardReports schools={context.data.schools} defaultSeason={activeSeason} />}
      {tab === "data" && context.data.can_manage && <DataTab defaultSeason={importSeason} />}
    </>
  );
}

function OverviewTab({ season, setSeason }: { season: NWEASeason; setSeason: (value: NWEASeason) => void }) {
  const [year, setYear] = useState("");

  const [subject, setSubject] = useState<NWEASubject>("ela");
  const [former, setFormer] = useState(false);
  const params = new URLSearchParams({ season, subject, include_former: String(former) });
  if (year) params.set("year", year);
  const state = useApi<NWEAOverview>(`/api/nwea/overview?${params}`);
  if (state.loading) return <LoadingState label="Loading NWEA overview" />;
  if (state.error || !state.data) return <ErrorState message={state.error ?? "NWEA overview is unavailable."} />;
  const data = state.data;
  const years = data.available.years.length ? data.available.years : [data.selection.year];
  return (
    <>
      <FilterBar>
        <Select label="Year" value={String(data.selection.year)} options={years.map((item) => [String(item), String(item)])} onChange={setYear} />
        <Select label="Period" value={season} options={Object.entries(seasonLabels)} onChange={(value) => setSeason(value as NWEASeason)} />
        <Select label="Subject" value={subject} options={[["ela", "ELA"], ["math", "Math"]]} onChange={(value) => setSubject(value as NWEASubject)} />
        <Toggle label="Include former schools" checked={former} onChange={setFormer} />
      </FilterBar>
      <div className="context-strip"><span>{data.selection.period_label} {data.selection.year}</span><span>{subject === "ela" ? "ELA" : "Math"}</span><span>{data.last_updated ? `Last updated ${new Date(data.last_updated).toLocaleDateString()}` : "No imports yet"}</span></div>
      {data.schools.length === 0 ? (
        <EmptyState title="No NWEA data for this selection" message="Use the Data tab to paste and preview an aggregate export, or choose another period." />
      ) : (
        <>
          <div className="nwea-kpis">
            {data.kpis.map((kpi) => <NWEAKpi key={kpi.metric} {...kpi} />)}
          </div>
          <div className="nwea-overview-grid">
            <Panel title="Achievement and growth" description="Each point is one reported school; dashed lines mark the 50th percentile."><NWEAScatter points={data.scatterplot} selection={data.selection} /></Panel>
            <Panel title="How this view is calculated"><dl className="nwea-method"><div><dt>Portfolio</dt><dd>{data.methodology.aggregation}</dd></div><div><dt>Period</dt><dd>{data.methodology.period}</dd></div><div><dt>Missing values</dt><dd>{data.methodology.missing}</dd></div></dl></Panel>
          </div>
          <Panel title="School results" description={`${data.selection.period_label} · ${subject === "ela" ? "ELA" : "Math"}`}>
            <NWEATable rows={data.schools} />
          </Panel>
        </>
      )}
    </>
  );
}

function NWEAKpi(props: NWEAOverview["kpis"][number]) {
  return <article className="metric-card nwea-kpi"><span className="metric-label">{props.label}</span><strong className="metric-value">{metricDisplay(props.metric, props.value, true)}</strong><span className={`metric-comparison ${props.change === null ? "" : props.change >= 0 ? "metric-up" : "metric-down"}`}>{props.change === null ? "No prior-year comparison" : `${signed(props.change)}${props.metric === "percent_meeting_growth" ? " pts" : ""} from prior year`}</span><small>{props.calculation_label} · {props.schools_included} schools</small></article>;
}

function NWEATable({ rows }: { rows: NWEAOverview["schools"] }) {
  const [sort, setSort] = useState<{ key: NWEAMetric | "school_name"; direction: "asc" | "desc" }>({ key: "median_growth", direction: "desc" });
  const selectSort = (key: NWEAMetric | "school_name") => setSort((current) => current.key === key ? { key, direction: current.direction === "asc" ? "desc" : "asc" } : { key, direction: key === "school_name" ? "asc" : "desc" });
  const ordered = sortNWEARows(rows, sort.key, sort.direction);
  const arrow = (key: NWEAMetric | "school_name") => sort.key === key ? sort.direction === "asc" ? " ↑" : " ↓" : "";
  return <div className="data-table-wrap"><table className="data-table nwea-table"><thead><tr><th aria-sort={sort.key === "school_name" ? sort.direction === "asc" ? "ascending" : "descending" : "none"}><button type="button" onClick={() => selectSort("school_name")}>School{arrow("school_name")}</button></th>{metrics.map(([key, label]) => <th key={key} className="number-cell" aria-sort={sort.key === key ? sort.direction === "asc" ? "ascending" : "descending" : "none"}><button type="button" onClick={() => selectSort(key)}>{label}{arrow(key)}</button></th>)}</tr></thead><tbody>{ordered.map((row) => <tr key={row.school_id}><td><strong>{row.school_name}</strong>{!row.current && <span className="former-badge">Former</span>}<small>{row.school_code}</small></td>{metrics.map(([key]) => <td key={key} className="number-cell"><strong>{metricDisplay(key, row[key])}</strong><small>{row.changes[key]?.delta == null ? "—" : `${signed(row.changes[key].delta)}${key === "percent_meeting_growth" ? " pts" : ""} YoY`}</small></td>)}</tr>)}</tbody></table></div>;
}

export function sortNWEARows(rows: NWEAOverview["schools"], key: NWEAMetric | "school_name", direction: "asc" | "desc") {
  return [...rows].sort((a, b) => {
    if (key === "school_name") {
      const comparison = a.school_name.localeCompare(b.school_name, undefined, { sensitivity: "base" });
      return direction === "asc" ? comparison : -comparison;
    }
    const first = a[key];
    const second = b[key];
    if (first === null && second === null) return a.school_name.localeCompare(b.school_name);
    if (first === null) return 1;
    if (second === null) return -1;
    const comparison = first - second;
    return (direction === "asc" ? comparison : -comparison) || a.school_name.localeCompare(b.school_name);
  });
}

function SchoolsTab({ canManage, onImport, season, setSeason }: { canManage: boolean; onImport: (season: NWEASeason) => void; season: NWEASeason; setSeason: (value: NWEASeason) => void }) {
  const [schoolId, setSchoolId] = useState("");
  const [schoolQuery, setSchoolQuery] = useState("");
  const [former, setFormer] = useState(false);

  const params = new URLSearchParams({ include_former: String(former) });
  if (schoolId) params.set("school_id", schoolId);
  const state = useApi<NWEASchoolHistory>(`/api/nwea/schools?${params}`);
  if (state.loading) return <LoadingState label="Loading NWEA school history" />;
  if (state.error || !state.data) return <ErrorState message={state.error ?? "School history is unavailable."} />;
  const schoolDirectory = state.data.school_options;
  const matchingSchools = filterNWEASchools(state.data.school_options, schoolQuery);
  const selectedSchool = state.data.school;
  const schoolOptions = selectedSchool && !matchingSchools.some((school) => school.id === selectedSchool.id) ? [selectedSchool, ...matchingSchools] : matchingSchools;
  return <>
    <div className="nwea-school-filters"><FilterBar><SearchField value={schoolQuery} onChange={(value) => { setSchoolQuery(value); const matches = filterNWEASchools(schoolDirectory, value); if (matches.length === 1) setSchoolId(matches[0].id); }} resultCount={matchingSchools.length} /><Select label="School" value={state.data.school?.id ?? ""} options={schoolOptions.map((school) => [school.id, school.current ? school.name : `${school.name} (former)`])} onChange={setSchoolId} /><Select label="Period" value={season} options={Object.entries(seasonLabels)} onChange={(value) => setSeason(value as NWEASeason)} /><Toggle label="Include former schools" checked={former} onChange={setFormer} /></FilterBar></div>
    <div className="nwea-school-toolbar"><p>Choose a school and a period to compare its three most recent available years.</p>{canManage && <button className="admin-secondary" type="button" onClick={() => onImport(season)}><Upload size={16} /> Paste data</button>}</div>
    {!state.data.school ? <EmptyState title="No school selected" message="Choose a school with imported NWEA aggregate records." /> : <NWEAPeriodComparison history={state.data.history} season={season} period={seasonLabels[season]} school={state.data.school.name} />}
  </>;
}

export function filterNWEASchools(schools: NWEASchoolOption[], query: string) {
  const normalized = query.trim().toLocaleLowerCase();
  if (!normalized) return schools;
  return schools.filter((school) => `${school.name} ${school.school_code}`.toLocaleLowerCase().includes(normalized));
}

function SearchField({ value, onChange, resultCount }: { value: string; onChange: (value: string) => void; resultCount: number }) {
  return <div className="filter-field nwea-school-search"><label>Find school<div><Search size={15} aria-hidden="true" /><input type="search" value={value} aria-label="Find school" placeholder="Name or school code" onChange={(event) => onChange(event.target.value)} /></div><small>{resultCount} matching {resultCount === 1 ? "school" : "schools"}</small></label></div>;
}

function TrendsTab({ season, setSeason }: { season: NWEASeason; setSeason: (value: NWEASeason) => void }) {
  const [metric, setMetric] = useState<NWEAMetric>("median_growth");
  const [subject, setSubject] = useState<NWEASubject>("ela");

  const [former, setFormer] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const params = new URLSearchParams({ metric, subject, season, include_former: String(former) });
  if (selected.length) params.set("school_ids", selected.join(","));
  const state = useApi<NWEATrends>(`/api/nwea/trends?${params}`);
  if (state.loading) return <LoadingState label="Loading NWEA trends" />;
  if (state.error || !state.data) return <ErrorState message={state.error ?? "NWEA trends are unavailable."} />;
  const data = state.data;
  const shown = selected.length ? selected : data.series.map((series) => series.school_id);
  const toggleSchool = (id: string) => setSelected((current) => current.includes(id) ? current.filter((item) => item !== id) : current.length < 5 ? [...current, id] : current);
  return <>
    <FilterBar><Select label="Metric" value={metric} options={metrics.map(([key, label]) => [key, label])} onChange={(value) => setMetric(value as NWEAMetric)} /><Select label="Subject" value={subject} options={[["ela", "ELA"], ["math", "Math"]]} onChange={(value) => setSubject(value as NWEASubject)} /><Select label="Period" value={season} options={Object.entries(seasonLabels)} onChange={(value) => setSeason(value as NWEASeason)} /><Toggle label="Include former schools" checked={former} onChange={setFormer} /></FilterBar>
    <Panel title="Select up to five schools" className="selector-panel"><div className="school-options">{data.school_options.map((school) => <label className="school-check" key={school.id}><input type="checkbox" checked={shown.includes(school.id)} disabled={!shown.includes(school.id) && shown.length >= 5} onChange={() => toggleSchool(school.id)} /><span>{school.name}</span></label>)}</div></Panel>
    {data.series.length === 0 ? <EmptyState title="No trend data yet" message="Import at least one matching period to begin a school trend." /> : <><Panel title={`${metrics.find(([key]) => key === metric)?.[1]} over time`} description={`${data.period_label} · ${subject === "ela" ? "ELA" : "Math"}`}><NWEATrendChart data={data} /></Panel>{data.change_rows.length > 0 && <TrendChangeTable data={data} />}</>}
  </>;
}

function TrendChangeTable({ data }: { data: NWEATrends }) {
  const [descending, setDescending] = useState(true);
  const rows = [...data.change_rows].sort((a, b) => (descending ? 1 : -1) * ((b.change ?? 0) - (a.change ?? 0)));
  return <Panel title="Latest year-over-year change" className="nwea-spaced"><div className="data-table-wrap"><table className="data-table"><thead><tr><th>School</th><th>Years</th><th className="number-cell">Prior</th><th className="number-cell">Current</th><th className="number-cell"><button className="nwea-sort" type="button" onClick={() => setDescending((value) => !value)}>Change {descending ? "↓" : "↑"}</button></th></tr></thead><tbody>{rows.map((row) => <tr key={row.school_id}><td>{row.school_name}</td><td>{row.previous_year} → {row.current_year}</td><td className="number-cell">{metricDisplay(data.metric, row.previous_value)}</td><td className="number-cell">{metricDisplay(data.metric, row.current_value)}</td><td className={`number-cell ${row.change === null ? "" : row.change >= 0 ? "metric-up" : "metric-down"}`}>{signed(row.change)}{data.metric === "percent_meeting_growth" ? " pts" : ""}</td></tr>)}</tbody></table></div></Panel>;
}

function DataTab({ defaultSeason }: { defaultSeason: NWEASeason }) {
  const [section, setSection] = useState<"import" | "stored" | "history" | "coverage" | "aliases">("import");
  const [admin, setAdmin] = useState<NWEAAdminData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const load = () => apiRequest<NWEAAdminData>("/api/nwea/admin/data").then(setAdmin).catch((reason) => setError(message(reason)));
  useEffect(() => { void load(); }, []);
  if (!admin && !error) return <LoadingState label="Loading NWEA data administration" />;
  if (!admin) return <ErrorState message={error ?? "NWEA data administration is unavailable."} />;
  const sections = [["import", "Import"], ["stored", "Stored Data"], ["history", "Import History"], ["coverage", "Coverage"], ["aliases", "Aliases"]] as const;
  return <>
    <div className="admin-warning"><strong>Local administration only.</strong> Add authenticated data-manager authorization before exposing these controls beyond 127.0.0.1.</div>
    {error && <div className="admin-message admin-error" role="alert">{error}</div>}{notice && <div className="admin-message admin-success" role="status">{notice}</div>}
    <div className="nwea-subtabs">{sections.map(([key, label]) => <button key={key} type="button" className={section === key ? "active" : ""} onClick={() => setSection(key)}>{label}</button>)}</div>
    {section === "import" && <ImportPanel admin={admin} defaultSeason={defaultSeason} onChanged={() => { void load(); setNotice("NWEA import applied successfully."); }} onError={setError} />}
    {section === "stored" && <StoredData data={admin} onChanged={() => void load()} onNotice={setNotice} onError={setError} />}
    {section === "history" && <ImportHistory data={admin} onChanged={() => void load()} onNotice={setNotice} onError={setError} />}
    {section === "coverage" && <Coverage data={admin} />}
    {section === "aliases" && <Aliases data={admin} onChanged={() => void load()} onNotice={setNotice} onError={setError} />}
  </>;
}

function ImportPanel({ admin, defaultSeason, onChanged, onError }: { admin: NWEAAdminData; defaultSeason: NWEASeason; onChanged: () => void; onError: (value: string | null) => void }) {
  const [year, setYear] = useState(String(admin.available.years[0] ?? new Date().getFullYear()));
  const [season, setSeason] = useState<NWEASeason>(defaultSeason);
  const [paste, setPaste] = useState("");
  const [preview, setPreview] = useState<NWEAPreview | null>(null);
  const [resolutions, setResolutions] = useState<Record<string, string>>({});
  const [exclusions, setExclusions] = useState<string[]>([]);
  const [resolutionNotice, setResolutionNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const request = async (apply: boolean, selectedExclusions = exclusions) => {
    setBusy(true); onError(null);
    try {
      const body = { year: Number(year), season, paste, resolutions, exclusions: selectedExclusions };
      if (apply) { await apiRequest("/api/nwea/admin/import/apply", { method: "POST", body }); setPreview(null); setPaste(""); setExclusions([]); setResolutions({}); onChanged(); }
      else setPreview(await apiRequest<NWEAPreview>("/api/nwea/admin/import/preview", { method: "POST", body }));
    } catch (reason) { onError(message(reason)); } finally { setBusy(false); }
  };
  const canApply = preview?.can_apply ?? false;
  const toggleExclusions = (keys: string[], exclude: boolean) => {
    const next = exclude
      ? Array.from(new Set([...exclusions, ...keys]))
      : exclusions.filter((key) => !keys.includes(key));
    setExclusions(next);
    void request(false, next);
  };
  const registerHistorical = async (
    alias: string,
    input: { district_id: string; school_code: string; name: string },
  ) => {
    setBusy(true); onError(null);
    try {
      const school = await apiRequest<{ id: string; name: string }>(
        "/api/nwea/admin/historical-schools",
        { method: "POST", body: { ...input, alias } },
      );
      setResolutions((current) => ({ ...current, [alias]: school.id }));
      setResolutionNotice(`${school.name} was registered as a former school. Preview again to verify the match.`);
      setPreview(null);
    } catch (reason) { onError(message(reason)); } finally { setBusy(false); }
  };
  return <Panel title="Import from Google Sheets" description="Paste every school's rows for one academic year and testing period. Both ELA and Math are imported together.">
    <p><a className="import-reference-link" href="/data/#import-nwea">View the data import reference →</a></p>
    <ol className="nwea-import-steps"><li><strong>Choose the year and period.</strong> For 2024–25, choose academic year ending 2025.</li><li><strong>Copy all school rows from Google Sheets.</strong> Select the eight data columns below, without the header row. You can paste the entire school list at once.</li><li><strong>Preview, check, then apply.</strong> Match unfamiliar school acronyms once. The match is remembered for future pastes.</li></ol>
    <div className="data-table-wrap nwea-paste-schema"><table className="data-table"><caption>Expected column order in your Google Sheet</caption><thead><tr><th colSpan={4} scope="colgroup">ELA</th><th colSpan={4} scope="colgroup">Math</th></tr></thead><tbody><tr>{["School", "Median growth", "% meeting growth", "Achievement percentile", "School", "Median growth", "% meeting growth", "Achievement percentile"].map((label, index) => <td key={index}>{index + 1}. {label}</td>)}</tr></tbody></table></div>
    <div className="nwea-import-controls"><label>Academic year ending<input type="number" min="2000" max="2100" value={year} onChange={(event) => { setYear(event.target.value); setPreview(null); }} /></label><Select label="Period" value={season} options={Object.entries(seasonLabels)} onChange={(value) => { setSeason(value as NWEASeason); setPreview(null); }} /></div>
    <div className="context-strip nwea-import-context"><span>You are adding: {seasonLabels[season]} {year}</span></div>
    <label className="nwea-paste-label">Paste all school rows here<textarea rows={10} value={paste} placeholder={"ELA School\tMedian Growth\t% Meeting Growth\tAchievement\tMath School\tMedian Growth\t% Meeting Growth\tAchievement"} onChange={(event) => { setPaste(event.target.value); setPreview(null); setExclusions([]); setResolutions({}); }} /></label>
    <div className="nwea-import-actions"><button className="admin-primary" type="button" disabled={busy || !paste.trim()} onClick={() => void request(false)}><FileCheck2 size={16} /> Preview import</button>{preview && <button className="admin-secondary" type="button" disabled={busy || !canApply} onClick={() => void request(true)}><Upload size={16} /> Apply {preview.rows.length} records</button>}</div>
    {preview && !canApply && <p className="nwea-apply-help" role="status">{applyBlockReason(preview)}</p>}
    {resolutionNotice && <div className="admin-message admin-success" role="status">{resolutionNotice}</div>}
    {preview && <PreviewResult preview={preview} resolutions={resolutions} setResolutions={(alias, id) => { setResolutions((current) => { const next = { ...current }; if (id) next[alias] = id; else delete next[alias]; return next; }); setPreview(null); }} registerHistorical={registerHistorical} toggleExclusions={toggleExclusions} />}
  </Panel>;
}

function PreviewResult({ preview, resolutions, setResolutions, registerHistorical, toggleExclusions }: { preview: NWEAPreview; resolutions: Record<string, string>; setResolutions: (alias: string, id: string) => void; registerHistorical: (alias: string, input: { district_id: string; school_code: string; name: string }) => Promise<void>; toggleExclusions: (keys: string[], exclude: boolean) => void }) {
  const [historicalAlias, setHistoricalAlias] = useState<string | null>(null);
  return <div className="nwea-preview"><div className="nwea-preview-counts"><span>{preview.counts.new} new</span><span>{preview.counts.updated} updated</span><span>{preview.counts.unchanged} unchanged</span><span>{preview.counts.excluded} excluded</span><span className={preview.counts.errors ? "bad" : ""}>{preview.counts.errors} errors</span><span className={preview.counts.unresolved ? "bad" : ""}>{preview.counts.unresolved} unresolved</span></div>
    {preview.errors.map((error, index) => <div className="nwea-validation" key={`${error.row}-${index}`}>Row {error.row} · {error.subject?.toUpperCase() ?? error.field}: {error.message}</div>)}
    {preview.unresolved.map((item) => <div className="nwea-resolution-wrap" key={item.normalized_acronym}><label className="nwea-resolution"><span><strong>{item.acronym}</strong><small>Rows {item.rows.join(", ")} · {item.subjects.join(" + ").toUpperCase()}</small></span><select value={resolutions[item.normalized_acronym] ?? ""} onChange={(event) => setResolutions(item.normalized_acronym, event.target.value)}><option value="">Match to a school…</option>{preview.school_options.map((school) => <option key={school.id} value={school.id}>{school.name}{school.current ? "" : " (former)"}</option>)}</select></label><div className="nwea-resolution-actions"><button className="nwea-register-button" type="button" onClick={() => setHistoricalAlias(historicalAlias === item.normalized_acronym ? null : item.normalized_acronym)}><Plus size={14} /> Register a genuinely missing former school</button><button className="nwea-exclude-button" type="button" onClick={() => toggleExclusions(item.keys, true)}>Exclude {item.keys.length === 1 ? "this record" : `these ${item.keys.length} records`}</button></div>{historicalAlias === item.normalized_acronym && <HistoricalSchoolForm alias={item.normalized_acronym} districts={preview.district_options} onSubmit={registerHistorical} />}</div>)}
    {preview.rows.length > 0 && <div className="data-table-wrap"><table className="data-table"><thead><tr><th>Row</th><th>School</th><th>Subject</th><th>Period</th><th>Year</th><th>Status</th><th className="number-cell">Growth</th><th className="number-cell">Meeting</th><th className="number-cell">Achievement</th><th>Import</th></tr></thead><tbody>{preview.rows.map((row) => <tr key={`${row.row}-${row.subject}`}><td>{row.row}</td><td>{row.school_name}</td><td>{row.subject.toUpperCase()}</td><td>{preview.period_label}</td><td>{preview.year}</td><td><span className={`nwea-change nwea-${row.status}`}>{row.status}</span></td>{metrics.map(([key]) => <td key={key} className="number-cell">{previewMetric(row, key)}</td>)}<td><button className="nwea-exclude-button" type="button" onClick={() => toggleExclusions([row.key], true)}>Exclude</button></td></tr>)}</tbody></table></div>}
    {preview.excluded_rows.length > 0 && <div className="nwea-excluded"><strong>Excluded from this import</strong><p>These records will not be written. Restore any record added by mistake.</p>{preview.excluded_rows.map((row) => <div key={row.key}><span>{row.school_name} · {row.subject.toUpperCase()} · row {row.row}</span><button className="nwea-exclude-button" type="button" onClick={() => toggleExclusions([row.key], false)}>Restore</button></div>)}</div>}
  </div>;
}

function HistoricalSchoolForm({ alias, districts, onSubmit }: { alias: string; districts: NWEAPreview["district_options"]; onSubmit: (alias: string, input: { district_id: string; school_code: string; name: string }) => Promise<void> }) {
  const [districtId, setDistrictId] = useState(districts[0]?.id ?? "");
  const [schoolCode, setSchoolCode] = useState("");
  const [name, setName] = useState("");
  return <div className="nwea-historical-form"><Select label="District" value={districtId} options={districts.map((district) => [district.id, `${district.name} (${district.code})`])} onChange={setDistrictId} /><label>Official school code<input value={schoolCode} maxLength={10} onChange={(event) => setSchoolCode(event.target.value)} /></label><label>Historical school name<input value={name} maxLength={255} onChange={(event) => setName(event.target.value)} /></label><button className="admin-secondary" type="button" disabled={!districtId || !schoolCode.trim() || !name.trim()} onClick={() => void onSubmit(alias, { district_id: districtId, school_code: schoolCode, name })}>Create former school</button></div>;
}

function StoredData({ data, onChanged, onNotice, onError }: { data: NWEAAdminData; onChanged: () => void; onNotice: (value: string) => void; onError: (value: string) => void }) {
  const [editing, setEditing] = useState<NWEARecord | null>(null);
  const [year, setYear] = useState("");
  const [season, setSeason] = useState("");
  const [subject, setSubject] = useState("");
  const [school, setSchool] = useState("");
  const [status, setStatus] = useState("");
  const records = data.records.filter((record) => (!year || record.year === Number(year)) && (!season || record.season === season) && (!subject || record.subject === subject) && (!school || record.school_id === school) && (!status || (status === "current") === record.current));
  const remove = async (record: NWEARecord) => { if (!window.confirm(`Delete ${record.school_name} ${record.year} ${record.period_label} ${record.subject.toUpperCase()}?`)) return; try { await apiRequest(`/api/nwea/admin/records/${record.id}`, { method: "DELETE" }); onChanged(); onNotice("Record deleted."); } catch (reason) { onError(message(reason)); } };
  return <Panel title="Stored NWEA records" description="Up to 500 records. Edit or delete only the selected aggregate row."><FilterBar><Select label="Year" value={year} options={[["", "All years"], ...data.available.years.map((item) => [String(item), String(item)] as [string, string])]} onChange={setYear} /><Select label="Period" value={season} options={[["", "All periods"], ...Object.entries(seasonLabels)]} onChange={setSeason} /><Select label="Subject" value={subject} options={[["", "All subjects"], ["ela", "ELA"], ["math", "Math"]]} onChange={setSubject} /><Select label="School" value={school} options={[["", "All schools"], ...data.school_options.map((item) => [item.id, item.name] as [string, string])]} onChange={setSchool} /><Select label="Status" value={status} options={[["", "Current and former"], ["current", "Current"], ["former", "Former"]]} onChange={setStatus} /></FilterBar>{data.records.length === 0 ? <EmptyState title="No stored records" message="Apply a validated import to add NWEA data." /> : records.length === 0 ? <EmptyState title="No matching records" message="Change or clear one of the stored-data filters." /> : <div className="data-table-wrap"><table className="data-table"><thead><tr><th>School</th><th>Period</th><th>Subject</th><th className="number-cell">Growth</th><th className="number-cell">Meeting</th><th className="number-cell">Achievement</th><th>Updated</th><th>Actions</th></tr></thead><tbody>{records.map((record) => <tr key={record.id}><td>{record.school_name}{!record.current && <span className="former-badge">Former</span>}</td><td>{record.year} · {record.period_label}</td><td>{record.subject.toUpperCase()}</td><td className="number-cell">{metricDisplay("median_growth", record.median_growth)}</td><td className="number-cell">{metricDisplay("percent_meeting_growth", record.percent_meeting_growth)}</td><td className="number-cell">{metricDisplay("average_achievement_percentile", record.average_achievement_percentile)}</td><td>{new Date(record.updated_at).toLocaleDateString()}</td><td className="nwea-actions"><button aria-label={`Edit ${record.school_name}`} onClick={() => setEditing(record)}><Pencil size={15} /></button><button aria-label={`Delete ${record.school_name}`} onClick={() => void remove(record)}><Trash2 size={15} /></button></td></tr>)}</tbody></table></div>}{editing && <EditRecord record={editing} schools={data.school_options} close={() => setEditing(null)} saved={() => { setEditing(null); onChanged(); onNotice("Record updated."); }} onError={onError} />}</Panel>;
}

function EditRecord({ record, schools, close, saved, onError }: { record: NWEARecord; schools: NWEAAdminData["school_options"]; close: () => void; saved: () => void; onError: (value: string) => void }) {
  const [draft, setDraft] = useState(record);
  const update = (key: keyof NWEARecord, value: string | number | null) => setDraft((current) => ({ ...current, [key]: value }));
  const submit = async () => { try { await apiRequest(`/api/nwea/admin/records/${record.id}`, { method: "PUT", body: { school_id: draft.school_id, year: Number(draft.year), season: draft.season, subject: draft.subject, median_growth: draft.median_growth, percent_meeting_growth: draft.percent_meeting_growth, average_achievement_percentile: draft.average_achievement_percentile } }); saved(); } catch (reason) { onError(message(reason)); } };
  return <div className="drawer-layer"><button className="drawer-scrim" aria-label="Close editor" onClick={close} /><aside className="methodology-drawer nwea-editor" role="dialog" aria-modal="true"><span className="eyebrow">Manual correction</span><h2>Edit NWEA record</h2><Select label="School" value={draft.school_id} options={schools.map((school) => [school.id, school.name])} onChange={(value) => update("school_id", value)} /><label>Year<input type="number" value={draft.year} onChange={(event) => update("year", Number(event.target.value))} /></label><Select label="Period" value={draft.season} options={Object.entries(seasonLabels)} onChange={(value) => update("season", value as NWEASeason)} /><Select label="Subject" value={draft.subject} options={[["ela", "ELA"], ["math", "Math"]]} onChange={(value) => update("subject", value as NWEASubject)} />{metrics.map(([key, label]) => <label key={key}>{label}<input type="number" min="0" max="100" step="0.01" value={draft[key] ?? ""} onChange={(event) => update(key, event.target.value === "" ? null : Number(event.target.value))} /></label>)}<div className="nwea-import-actions"><button className="admin-primary" type="button" onClick={() => void submit()}>Save correction</button><button className="admin-secondary" type="button" onClick={close}>Cancel</button></div></aside></div>;
}

function ImportHistory({ data, onChanged, onNotice, onError }: { data: NWEAAdminData; onChanged: () => void; onNotice: (value: string) => void; onError: (value: string) => void }) {
  const [removing, setRemoving] = useState<string | null>(null);
  const remove = async (batch: NWEAAdminData["history"][number]) => {
    if (!batch.can_remove || !window.confirm(`Remove the ${batch.year} ${batch.period_label} import? This will permanently delete ${batch.records_linked} stored ${batch.records_linked === 1 ? "record" : "records"}.`)) return;
    setRemoving(batch.id);
    try {
      const result = await apiRequest<{ records_removed: number }>(`/api/nwea/admin/imports/${batch.id}`, { method: "DELETE" });
      onNotice(`Import removed. ${result.records_removed} ${result.records_removed === 1 ? "record was" : "records were"} deleted.`);
      onChanged();
    } catch (reason) {
      onError(message(reason));
    } finally {
      setRemoving(null);
    }
  };
  return <Panel title="Import history" description="Remove an intact import that only created records. Imports that overwrote earlier values remain protected.">{data.history.length === 0 ? <EmptyState title="No imports yet" message="Applied NWEA batches will appear here." /> : <div className="data-table-wrap"><table className="data-table"><thead><tr><th>Applied</th><th>Period</th><th>Actor</th><th className="number-cell">New</th><th className="number-cell">Updated</th><th className="number-cell">Unchanged</th><th>Remove</th></tr></thead><tbody>{data.history.map((batch) => <tr key={batch.id}><td>{new Date(batch.applied_at).toLocaleString()}</td><td>{batch.year} · {batch.period_label}</td><td>{batch.actor}</td><td className="number-cell">{batch.records_new}</td><td className="number-cell">{batch.records_updated}</td><td className="number-cell">{batch.records_unchanged}</td><td className="nwea-import-remove"><button className="admin-danger" type="button" disabled={!batch.can_remove || removing !== null} title={batch.removal_block_reason ?? undefined} onClick={() => void remove(batch)}><Trash2 size={14} />{removing === batch.id ? "Removing…" : "Remove import"}</button>{batch.removal_block_reason && <small>{batch.removal_block_reason}</small>}</td></tr>)}</tbody></table></div>}</Panel>;
}

function Coverage({ data }: { data: NWEAAdminData }) { return <Panel title="Portfolio coverage" description="Current-school coverage is reported separately from former schools.">{data.coverage.length === 0 ? <EmptyState title="No coverage yet" message="Coverage appears after the first import." /> : <div className="coverage-grid">{data.coverage.map((row) => <article key={`${row.year}-${row.season}`}><Database size={18} /><span>{row.year} · {row.period_label}</span><strong>{row.current_schools_with_data} / {row.current_school_count}</strong><small>current schools · {row.schools_with_data} total</small></article>)}</div>}</Panel>; }

function Aliases({ data, onChanged, onNotice, onError }: { data: NWEAAdminData; onChanged: () => void; onNotice: (value: string) => void; onError: (value: string) => void }) {
  const save = async (id: string, schoolId: string) => { try { await apiRequest(`/api/nwea/admin/aliases/${id}`, { method: "PUT", body: { school_id: schoolId } }); onChanged(); onNotice("Alias corrected for future imports."); } catch (reason) { onError(message(reason)); } };
  return <Panel title="Saved school aliases" description="Matching is exact after trimming, collapsing spaces, and ignoring case. Alias corrections affect future imports only.">{data.aliases.length === 0 ? <EmptyState title="No saved aliases" message="Resolving an unfamiliar acronym during import creates an alias." /> : <div className="nwea-alias-list">{data.aliases.map((alias) => <label key={alias.id}><span><strong>{alias.alias}</strong><small>Normalized: {alias.normalized_alias}</small></span><select value={alias.school_id} onChange={(event) => void save(alias.id, event.target.value)}>{data.school_options.map((school) => <option key={school.id} value={school.id}>{school.name}</option>)}</select></label>)}</div>}</Panel>;
}

function previewMetric(row: NWEAPreview["rows"][number], metric: NWEAMetric) {
  const change = row.changes[metric];
  if (row.status === "updated" && change.before !== change.after) {
    return <span className="nwea-diff"><s>{metricDisplay(metric, change.before)}</s><span>→</span><strong>{metricDisplay(metric, change.after)}</strong></span>;
  }
  return metricDisplay(metric, row.values[metric]);
}
function metricDisplay(metric: NWEAMetric, value: number | null, long = false) {
  if (value === null) return "—";
  if (metric === "percent_meeting_growth") return `${compact(value)}%`;
  if (metric === "average_achievement_percentile") return `${ordinal(value)}${long ? " percentile" : ""}`;
  return compact(value);
}
function compact(value: number) { return Number.isInteger(value) ? value.toFixed(0) : value.toFixed(1); }
function ordinal(value: number) {
  if (!Number.isInteger(value)) return compact(value);
  const remainder = value % 100;
  const suffix = remainder >= 11 && remainder <= 13 ? "th" : value % 10 === 1 ? "st" : value % 10 === 2 ? "nd" : value % 10 === 3 ? "rd" : "th";
  return `${value}${suffix}`;
}
function signed(value: number | null) { return value === null ? "—" : `${value >= 0 ? "+" : ""}${compact(value)}`; }
function applyBlockReason(preview: NWEAPreview) {
  if (preview.counts.errors) return "Apply is unavailable until every validation error is corrected.";
  if (preview.counts.unresolved) return "Resolve or exclude every unresolved school before applying.";
  return "Restore or include at least one record before applying.";
}
function message(reason: unknown) { return reason instanceof Error ? reason.message : "The request could not be completed."; }
