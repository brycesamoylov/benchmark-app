"use client";



import { useState } from "react";

import { NWEAResultsLine } from "@/components/charts";
import { AvailabilityHint } from "@/components/availability-hint";

import { FilterBar, Select, Toggle } from "@/components/nwea-controls";

import { EmptyState, ErrorState, LoadingState, PageHeader, Panel } from "@/components/ui";

import { useApi } from "@/lib/api";

import { visibleDistricts, districtLabel, comparisonMetrics, formatResult, getBuildings, getPopulations, getSeasons, resultMetrics, resultSample, trendMetrics, uploadResults, removeResultsImport } from "@/lib/nwea-results";

import type { AggregateMetric, ImportHistory, ImportPreview, MetricDefinition, ResultsContext, ResultsDashboard } from "@/lib/nwea-results";



export function NWEAResultsScreen() {

  const [revision, setRevision] = useState(0);

  const [tab, setTab] = useState("performance");

  const [includeOther, setIncludeOther] = useState(false);

  const [districtChoice, setDistrict] = useState("");

  const [building, setBuilding] = useState("");

  const [yearChoice, setYear] = useState("");

  const [seasonChoice, setSeason] = useState("");

  const [population, setPopulation] = useState("3+ year district cohort");

  const [subject, setSubject] = useState("Language Arts");

  const [notice, setNotice] = useState("");

  const context = useApi<ResultsContext>(`/api/nwea-results/context?refresh=${revision}`);

  const districts = context.data ? visibleDistricts(context.data, includeOther) : [];
  const district = districts.includes(districtChoice) ? districtChoice : districts[0] || "";

  const year = yearChoice || context.data?.years[0] || "";

  const seasons = context.data ? getSeasons(context.data, year) : [];

  const season = seasonChoice || seasons[0] || "Spring";

  const params = new URLSearchParams({ district, building, school_year: year, season, population, subject, refresh: String(revision) });

  const dashboard = useApi<ResultsDashboard>(`/api/nwea-results/dashboard?${params}`);

  if (context.loading) return <LoadingState label="Loading NWEA Results" />;

  if (context.error || !context.data) return <ErrorState message={context.error ?? "NWEA Results could not load."} />;

  return <div className="nwea-results-screen">

    <PageHeader eyebrow="NWEA Results" title="NWEA Performance" description="Achievement and growth for the exact population and testing window you select. Combined district results come directly from the local calculator." />

    <div className="si-tabs" role="tablist" aria-label="NWEA Results views"><button type="button" role="tab" aria-selected={tab === "performance"} onClick={() => setTab("performance")}>Performance</button>{context.data.can_manage && <button type="button" role="tab" aria-selected={tab === "data"} onClick={() => setTab("data")}>Data & imports</button>}</div>

    {notice && <p role="status">{notice}</p>}

    {tab === "data" && context.data.can_manage ? <ResultsImport context={context.data} changed={(message) => { setNotice(message); setRevision(value => value + 1); }} /> : !context.data.districts.length ? <EmptyState title="No NWEA aggregate results imported" message="A data manager can open Data & imports to preview a schema 1.1 JSON export from the local NWEA calculator. Your existing NWEA Growth data is separate." /> : <>

      <FilterBar>

        <Select label="District" value={district} options={districts.map(value => [value, districtLabel(context.data!, value)])} onChange={value => { setDistrict(value); setBuilding(""); }} />

        <Select label="Building / Combined District" value={building} options={[["", "Combined District"], ...getBuildings(context.data, district).map(value => [value, value] as const)]} onChange={setBuilding} />

        <Select label="School Year" value={year} options={context.data.years.map(value => [value, value])} onChange={value => { setYear(value); setSeason(""); }} />

        <Select label="Testing Window" value={season} options={seasons.map(value => [value, value])} onChange={setSeason} />

        <Select label="Population" value={population} options={getPopulations(context.data, district).map(value => [value, value])} onChange={setPopulation} />

        <Toggle label="Include other imported districts" checked={includeOther} onChange={value => { setIncludeOther(value); setBuilding(""); }} />
      </FilterBar>

      <div className="si-tabs" role="tablist" aria-label="NWEA subject">{["Language Arts", "Mathematics"].map(value => <button type="button" role="tab" aria-selected={subject === value} key={value} onClick={() => setSubject(value)}>{value}</button>)}</div>

      <div className="nwea-results-context" aria-label="Active NWEA context"><strong>{districtLabel(context.data, district)}</strong><span>{building || "Combined District"}</span><span>{season} {year}</span><span>{population}</span><span>{subject}</span></div>

      {dashboard.loading ? <LoadingState label="Loading the selected NWEA results" /> : dashboard.error || !dashboard.data ? <ErrorState message={dashboard.error ?? "Results unavailable"} /> : <ResultsView data={dashboard.data} />}

    </>}

  </div>;

}



export function ResultValue({ metric, definition }: { metric?: AggregateMetric; definition: MetricDefinition }) {

  const explanation = metric?.status === "suppressed_small_group" ? "The local calculator suppressed this group below its approved minimum reporting size. No value, numerator, denominator or sample size is reconstructed." : metric?.status === "no_data" ? "The imported calculator JSON explicitly reports no data for this metric and context. Request a new aggregate export if more source data is available." : "The imported aggregate JSON contains no matching metric for this district/building, population, subject and testing window. Another population is not substituted. Request the corresponding calculator export; Fall growth may not yet be available.";
  return <><strong className={metric?.status === "available" ? "nwea-result-number" : "nwea-result-unavailable"}>{metric?.status === "available" ? formatResult(metric, definition) : <AvailabilityHint label={formatResult(metric, definition)} explanation={explanation} />}</strong>{resultSample(metric).map(line => <small key={line}>{line}</small>)}</>;

}



export function ResultsView({ data }: { data: ResultsDashboard }) {

  const [trendMetric, setTrendMetric] = useState("average_test_percentile");

  const selectedTrend = trendMetrics.find(item => item.id === trendMetric)!;

  const availablePeriods = data.trend.filter(period => period.metrics[trendMetric]?.status === "available");

  if (!Object.keys(data.metrics).length) return <>

    <EmptyState title="No data available for this population and testing window." message="Choose another population explicitly or import the missing aggregate results. Benchmark does not substitute another cohort or combine building rows." />

    {!!data.breakdown.length && <BuildingBreakdown data={data} />}

  </>;

  return <>

    {data.last_updated && <p className="nwea-results-updated">District/window last imported {new Date(data.last_updated).toLocaleString()}</p>}

    {(["achievement", "growth"] as const).map(category => <Panel key={category} title={category === "achievement" ? "Achievement" : "Growth"} description={category === "achievement" ? "NWEA achievement measures; percentile thresholds are not state proficiency." : data.selection.season === "Winter" ? "Fall-to-Winter growth for the selected population." : data.selection.season === "Spring" ? "Fall-to-Spring growth for the selected population." : "Current-year growth is not yet available."}>

      {category === "growth" && data.selection.season === "Fall" ? <EmptyState title="Current-year growth data is not yet available for the Fall testing window." message="Achievement results remain available above." /> : <div className="nwea-results-cards">{resultMetrics.filter(item => item.category === category && (!["percent_meeting_contract_rit_target", "average_growth_margin", "average_contract_achievement_margin", "percent_meeting_nwea_2025_achievement_norm", "percent_meeting_nwea_2025_language_usage_norm"].includes(item.id) || data.metrics[item.id])).map(definition => {
        const metric = data.metrics[definition.id];

        return <article key={definition.id} className={`metric-card nwea-results-card ${definition.prominent ? "nwea-results-card-prominent" : ""}`}>

          <h3>{definition.label}</h3><ResultValue metric={metric} definition={definition} />

          {metric?.target_source === "charter_contract" && <span className="nwea-contract-label">Charter contract target</span>}

          <details className="nwea-metric-help"><summary>About this measure</summary><p>{definition.description}</p>{definition.sourceFields?.[data.selection.season] && <p>Local calculator source fields: {definition.sourceFields[data.selection.season]!.join(" minus ")}. Benchmark displays the exported aggregate without recalculating it.</p>}{metric?.status === "suppressed_small_group" && <p>Results below the approved minimum reporting size are not displayed.</p>}{metric?.notes && <p>{metric.notes}</p>}</details>
        </article>;

      })}</div>}

    </Panel>)}

    {!!data.breakdown.length && <BuildingBreakdown data={data} />}

    {!!data.comparison.length && <Panel title="Population Comparison" description="Different populations provide context. This comparison does not rank cohorts."><div className="data-table-wrap"><table className="data-table nwea-results-table"><thead><tr><th scope="col">Measure</th>{data.comparison.map(row => <th scope="col" key={row.population}>{row.population}</th>)}</tr></thead><tbody>{comparisonMetrics.map(definition => <tr key={definition.id}><th scope="row">{definition.label}</th>{data.comparison.map(row => <td key={row.population}><ResultValue metric={row.metrics[definition.id]} definition={definition} /></td>)}</tr>)}</tbody></table></div></Panel>}

    <Panel title="Historical results" description="Only imported periods are shown. Sample sizes are specific to each measure; populations are never substituted.">

      <Select label="Historical measure" value={trendMetric} options={trendMetrics.map(item => [item.id, item.label])} onChange={setTrendMetric} />

      {availablePeriods.length >= 2 ? <><NWEAResultsLine labels={data.trend.map(item => item.label)} values={data.trend.map(item => item.metrics[trendMetric]?.status === "available" ? item.metrics[trendMetric].value : null)} label={selectedTrend.label} percent={selectedTrend.format === "percent"} /><p className="nwea-results-updated">{selectedTrend.category === "growth" ? "Winter growth covers Fall-to-Winter; Spring growth covers Fall-to-Spring. These are different growth intervals. " : "Each point is the calculator's result for that testing window. "}Missing and suppressed periods are gaps.</p></> : <p>A trend chart will appear when this measure has at least two available testing periods.</p>}

      <div className="data-table-wrap"><table className="data-table nwea-results-table"><thead><tr><th scope="col">Testing period</th><th scope="col">{selectedTrend.label}</th></tr></thead><tbody>{data.trend.map(item => <tr key={`${item.school_year}-${item.season}`}><th scope="row">{item.season} {item.school_year}</th><td><ResultValue metric={item.metrics[trendMetric]} definition={selectedTrend} /></td></tr>)}</tbody></table></div>

    </Panel>

  </>;

}



function BuildingBreakdown({ data }: { data: ResultsDashboard }) {

  return <Panel title="Building Breakdown" description="The same year, window, population, and subject as the district view. Building rows are not averaged into a district result."><div className="data-table-wrap"><table className="data-table nwea-results-table"><thead><tr><th scope="col">Building</th>{comparisonMetrics.map(item => <th scope="col" key={item.id}>{item.label}</th>)}</tr></thead><tbody>{data.breakdown.map(row => <tr key={row.building}><th scope="row">{row.building}</th>{comparisonMetrics.map(definition => <td key={definition.id}><ResultValue metric={row.metrics[definition.id]} definition={definition} /></td>)}</tr>)}</tbody></table></div></Panel>;

}



function ResultsImport({ context, changed }: { context: ResultsContext; changed: (message: string) => void }) {

  const [file, setFile] = useState<File | null>(null);

  const [inputRevision, resetInput] = useState(0);

  const [raw, setRaw] = useState("");

  const [preview, setPreview] = useState<ImportPreview | null>(null);

  const [busy, setBusy] = useState(false);

  const [error, setError] = useState("");

  const [removing, setRemoving] = useState<ImportHistory | null>(null);

  async function confirmRemoval() {

    if (!removing) return;

    setBusy(true); setError("");

    try {

      await removeResultsImport(removing.id);

      setRemoving(null); setPreview(null); setRaw("");

      changed("NWEA import removed. You can now import the corrected aggregate JSON.");

    } catch (cause) { setError(cause instanceof Error ? cause.message : "Removal failed."); }

    finally { setBusy(false); }

  }

  async function previewFile() {

    if (!file) return;

    setBusy(true); setError(""); setPreview(null);

    try {

      if (file.size > 50 * 1024 * 1024 || !file.name.toLowerCase().endsWith(".json")) throw new Error("Select an aggregate .json file no larger than 50 MB.");

      const text = await file.text();

      const result = await uploadResults("preview", text);

      setRaw(text); setPreview(result);

    } catch (cause) { setRaw(""); setError(cause instanceof Error ? cause.message : "Preview failed."); }

    finally { setBusy(false); }

  }

  async function importFile() {

    if (!preview || !file) return;

    setBusy(true); setError("");

    try {

      const query = new URLSearchParams({ filename: file.name, confirmation_token: preview.confirmation_token });

      await uploadResults(`import?${query}`, raw);

      setPreview(null); setRaw(""); setFile(null); resetInput(value => value + 1); changed("NWEA aggregate results imported. Review the performance view or import history.");

    } catch (cause) { setError(cause instanceof Error ? cause.message : "Import failed."); setPreview(null); setRaw(""); }

    finally { setBusy(false); }

  }

  return <>

    <Panel title="Import NWEA aggregate JSON" description="Schema 1.1 from the local calculator. Benchmark imports only aggregate results and rejects student-level fields.">

      <p><a className="import-reference-link" href="/data/#import-nwea-results">JSON schema and import reference →</a></p>

      <input key={inputRevision} type="file" accept=".json,application/json" aria-label="NWEA aggregate JSON" disabled={busy} onChange={event => { setFile(event.target.files?.[0] ?? null); setPreview(null); setRaw(""); setError(""); }} />

      <div className="si-controls"><button type="button" disabled={!file || busy} onClick={() => void previewFile()}>{busy ? "Working…" : "Preview JSON"}</button></div>

      {error && <p role="alert">{error}</p>}

      {preview && <div className="nwea-import-confirmation"><h3>NWEA Import</h3><dl className="definition-list"><div><dt>Testing window</dt><dd>{preview.term}</dd></div><div><dt>Import type</dt><dd>{preview.export_type === "full" ? "Full snapshot" : "Incremental update"}</dd></div><div><dt>Affected districts</dt><dd>{preview.affected_districts.join(", ") || "None"}</dd></div><div><dt>Results</dt><dd>{preview.record_count.toLocaleString()} aggregate records</dd></div><div><dt>Existing records replaced</dt><dd>{preview.records_replaced.toLocaleString()}</dd></div><div><dt>Minimum reporting size</dt><dd>{preview.minimum_n}</dd></div></dl>

        <p><strong>{preview.scope_description}.</strong> Records in this scope that are absent from the new file will be removed. Other years and testing windows remain unchanged.</p>

        <p>No student-level fields detected. Aggregate schema and privacy declarations validated.</p>

        <div className="si-controls"><button type="button" disabled={busy} onClick={() => { setPreview(null); setRaw(""); }}>Cancel</button><button type="button" disabled={busy} onClick={() => void importFile()}>Import aggregate results</button></div>

      </div>}

    </Panel>

    {removing && <Panel title="Remove NWEA import" description="Review the scope before removing the faulty results.">

      <p><strong>{removing.filename}</strong> — {removing.season} {removing.school_year}</p>

      <p>{removing.export_type === "full" ? "This removes all NWEA Results for this year and testing window." : `This removes NWEA Results for these districts in this window: ${removing.affected_districts.join(", ")}.`}</p>

      <p>The import history entry will also be removed. Earlier replaced results will not be restored. Your original JSON file is kept.</p>

      <div className="si-controls"><button type="button" disabled={busy} onClick={() => setRemoving(null)}>Cancel</button><button type="button" disabled={busy} onClick={() => void confirmRemoval()}>Confirm removal</button></div>

    </Panel>}

    <Panel title="Import history" description="The latest 100 imports. Accepted aggregate rows and audit summaries are stored locally; uploaded JSON files are not archived.">{!context.history.length ? <p>No imports yet.</p> : <div className="data-table-wrap"><table className="data-table nwea-results-history"><thead><tr><th>Imported</th><th>File / schema</th><th>Type</th><th>Testing window</th><th>Affected districts</th><th>Records</th><th>Manage</th></tr></thead><tbody>{context.history.map(row => <tr key={row.id}><td>{new Date(row.imported_at).toLocaleString()}</td><td>{row.filename}<small>Schema {row.schema_version}</small></td><td>{row.export_type}</td><td>{row.season} {row.school_year}</td><td>{row.affected_districts.join(", ")}</td><td>{row.record_count.toLocaleString()}</td><td>{row.can_remove ? <button type="button" disabled={busy} onClick={() => { setRemoving(row); setError(""); }}>Remove import</button> : <small>Newer import overlaps this scope</small>}</td></tr>)}</tbody></table></div>}</Panel>

  </>;

}
