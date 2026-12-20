"use client";
import { useState } from "react";
import { NWEAResultsLine } from "@/components/charts";
import { AvailabilityHint } from "@/components/availability-hint";
import { FilterBar, Select } from "@/components/nwea-controls";
import { EmptyState, ErrorState, LoadingState, Panel } from "@/components/ui";
import { useApi } from "@/lib/api";
import { formatResult, getBuildings, visibleDistricts, districtLabel, getSeasons, resultMetrics } from "@/lib/nwea-results";
import type { AggregateMetric, MetricDefinition, MetricMap, ResultsContext, ResultsDashboard } from "@/lib/nwea-results";
import { nweaNumeric, nweaTrendPeriods, populationParts } from "@/lib/nwea-trends";

export function NWEATrendValue({ metric, definition }: { metric?: AggregateMetric; definition: MetricDefinition }) {
  const reason = metric?.status === "suppressed_small_group" ? "The calculator suppressed this group below the approved reporting size. Values and sample sizes are not reconstructed." : metric?.status === "no_data" ? "The calculator reports no eligible data for this exact population, metric and testing window." : "No matching aggregate is imported for this population, grade band and testing window. Another population is not substituted.";
  return <><strong>{formatResult(metric, definition)}</strong>{metric?.status === "available" ? <small className="si-note">{metric.n != null && `n = ${metric.n.toLocaleString()}`}{metric.numerator != null && metric.denominator != null && ` · ${metric.numerator.toLocaleString()} of ${metric.denominator.toLocaleString()} eligible records`}</small> : <AvailabilityHint label={metric?.status === "suppressed_small_group" ? "Suppressed" : "Unavailable"} explanation={reason} />}</>;
}
export function NWEAAssessmentTrends() {
  const context = useApi<ResultsContext>("/api/nwea-results/context");
  if (context.loading) return <LoadingState label="Loading NWEA contexts" />;
  if (context.error || !context.data) return <ErrorState message={context.error ?? "NWEA data unavailable"} />;
  if (!context.data.districts.length) return <EmptyState title="No NWEA Results imported" message="Import an aggregate calculator JSON in NWEA Results." />;
  return <NWEAView context={context.data} />;
}
function NWEAView({ context }: { context: ResultsContext }) {
  const [includeOther, setIncludeOther] = useState(false);
  const districts = visibleDistricts(context, includeOther);
  const [category, setCategory] = useState("achievement"); const [metricId, setMetric] = useState("average_test_percentile");
  const [district, setDistrict] = useState(""); const [building, setBuilding] = useState("");
  const [year, setYear] = useState(context.years[0]); const [window, setWindow] = useState("");
  const [cohort, setCohort] = useState("All tested students"); const [grade, setGrade] = useState("");
  const [subject, setSubject] = useState("Language Arts"); const [query, setQuery] = useState(""); const [compare, setCompare] = useState(false);
  const seasons = getSeasons(context, year); const season = window || seasons[0];
  const dimensions = context.dimensions.filter(d => (!district || d.district === district) && d.school_year === year && d.season === season && d.subject === subject);
  const grades = [...new Set(dimensions.filter(d => populationParts(d.population).cohort === cohort).map(d => populationParts(d.population).grade))].sort();
  const cohorts = [...new Set([cohort, ...context.dimensions.map(d => populationParts(d.population).cohort)])];
  const population = cohort + (grade ? ` | grades ${grade}` : ""); const definition = resultMetrics.find(m => m.id === metricId)!;
  const params = new URLSearchParams({ school_year: year, season, population, subject });
  const performance = useApi<{ rows: Array<{ district: string; metrics: MetricMap }> }>(`/api/nwea-results/performance?${params}`);
  const detail = useApi<ResultsDashboard>(`/api/nwea-results/dashboard?${params}&${new URLSearchParams({ district, building })}`);
  const rows = building && district ? [{ district: `${district} · ${building}`, metrics: detail.data?.metrics ?? {} }] : (performance.data?.rows ?? []).filter(row => districts.includes(row.district)).filter(row => (!district || row.district === district) && row.district.toLowerCase().includes(query.toLowerCase()));
  const periods = detail.data ? nweaTrendPeriods(detail.data, metricId) : []; const available = periods.filter(p => nweaNumeric(p.metrics[metricId]) != null);
  const bounded = !["growth_margin", "rit_margin", "cgi"].includes(definition.format) && !["average_rit", "median_rit", "average_observed_growth"].includes(metricId);
  return <>
    <div className="si-tabs" role="tablist" aria-label="NWEA measure category">{["achievement", "growth"].map(c => <button key={c} role="tab" aria-selected={category === c} onClick={() => { setCategory(c); setMetric(c === "achievement" ? "average_test_percentile" : "median_conditional_growth_percentile"); }}>{c === "achievement" ? "Achievement" : "Growth"}</button>)}</div>
    <FilterBar>
      <Select label="Measure" value={metricId} options={resultMetrics.filter(m => m.category === category).map(m => [m.id, m.label])} onChange={setMetric} />
      <Select label="Subject" value={subject} options={[["Language Arts", "Language Arts"], ["Mathematics", "Mathematics"]]} onChange={setSubject} />
      <Select label="School Year" value={year} options={context.years.map(y => [y,y])} onChange={y => { setYear(y); setWindow(""); }} />
      <Select label="Testing Window" value={season} options={seasons.map(s => [s,s])} onChange={setWindow} />
      <Select label="Population" value={cohort} options={cohorts.map(p => [p,p])} onChange={setCohort} />
      <Select label="Imported grade band" value={grade} options={[...new Set(["",grade,...grades])].map(g => [g,g || "All imported grades"])} onChange={setGrade} />
      <Select label="District" value={district} options={[["","All districts"],...districts.map(d => [d,districtLabel(context,d)] as [string,string])]} onChange={d => { setDistrict(d); setBuilding(""); }} />
      <Select label="Building" value={building} options={[["","Combined District"],...(district ? getBuildings(context,district).map(b => [b,b] as [string,string]) : [])]} onChange={setBuilding} />
    </FilterBar>
    <label><input type="checkbox" checked={includeOther} onChange={e => { setIncludeOther(e.target.checked); setDistrict(""); setBuilding(""); }} /> Include other imported districts</label>
    <section className="assessment-takeaway"><span>{season} {year} · {population} · {subject}</span><h2>{definition.label}</h2><p>{definition.description}</p><p>{performance.loading || (building && detail.loading) ? "Checking available results…" : `${rows.filter(r => nweaNumeric(r.metrics[metricId]) != null).length} of ${rows.length} displayed district/building results available.`}</p></section>
    <p className="si-note">NWEA percentiles are not state proficiency. Existing ELA summary metrics combine Reading and Language Usage; the 2025 norm metrics compare each course separately. Sample sizes and percentage denominators count eligible test records, not unique students. Imported grade bands are used exactly as exported. Combined district values come directly from the calculator.</p>
    <Panel title="Current testing-window results" description="Compare the same metric, population, subject and imported grade band.">
      <div className="filter-field"><label htmlFor="nwea-trend-search">Find district</label><input id="nwea-trend-search" type="search" value={query} onChange={e => setQuery(e.target.value)} /></div>
      {performance.loading || (building && detail.loading) ? <LoadingState label="Loading NWEA results" /> : performance.error || (building && detail.error) ? <ErrorState message={performance.error || detail.error || "Results unavailable"} /> : <div className="data-table-wrap"><table className="data-table"><thead><tr><th>District / building</th><th>{definition.label}</th><th>History and source</th></tr></thead><tbody>{rows.map(row => <tr key={row.district}><th>{districtLabel(context,row.district)}</th><td><NWEATrendValue metric={row.metrics[metricId]} definition={definition} /></td><td><button onClick={() => { if (!building) setDistrict(row.district); }}>View school history</button> · <a href="/nwea-results/">NWEA Results</a></td></tr>)}</tbody></table></div>}
    </Panel>
    {district && <>
      <Panel title={`${district} · ${building || "Combined District"} history`} description="Only imported aggregate periods are shown. Growth uses the same testing-window interval across years.">
        {detail.loading ? <LoadingState label="Loading history" /> : detail.error ? <ErrorState message={detail.error} /> : <>
          {available.length >= 2 ? <NWEAResultsLine labels={periods.map(p => p.label)} values={periods.map(p => nweaNumeric(p.metrics[metricId]))} label={definition.label} percent={definition.format === "percent"} bounded={bounded} /> : <EmptyState title="Another comparable period is needed" message="The current snapshot is available below. Cohort reference files do not create historical dashboard scores." />}
          <table className="data-table"><thead><tr><th>Testing period</th><th>{definition.label}</th></tr></thead><tbody>{periods.map(p => <tr key={`${p.school_year}-${p.season}`}><th>{p.season} {p.school_year}</th><td><NWEATrendValue metric={p.metrics[metricId]} definition={definition} /></td></tr>)}</tbody></table>
        </>}
      </Panel>
      <label><input type="checkbox" checked={compare} onChange={e => setCompare(e.target.checked)} /> Compare all tested records with the 3+ year cohort</label>
      {compare && <Panel title="Population comparison" description="Same district/building, subject, grade band and testing window. Populations overlap; differences do not establish a causal effect.">{detail.data?.comparison.length ? <table className="data-table"><thead><tr><th>Population</th><th>{definition.label}</th></tr></thead><tbody>{detail.data.comparison.map(p => <tr key={p.population}><th>{p.population}</th><td><NWEATrendValue metric={p.metrics[metricId]} definition={definition} /></td></tr>)}</tbody></table> : <p>Both population aggregates are needed for this comparison.</p>}</Panel>}
    </>}
    <p className="si-note">Older manually imported history remains in <a href="/nwea/">NWEA Growth</a>. Its population and grade definitions must be verified before joining calculator history. <a href="/nwea-results/">Open detailed NWEA Results and methodology</a>.</p>
  </>;
}
