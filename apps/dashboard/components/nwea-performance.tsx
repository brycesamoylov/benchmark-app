"use client";

import { useState } from "react";
import { useApi } from "@/lib/api";
import { visibleDistricts, districtLabel, formatResult, getSeasons, resultMetrics, resultSample } from "@/lib/nwea-results";
import type { MetricMap, ResultsContext } from "@/lib/nwea-results";
import type { NWEAMetric, NWEAOverview, NWEASeason, NWEASubject } from "@/lib/types";
import { Select, FilterBar } from "@/components/nwea-controls";
import { AvailabilityHint } from "@/components/availability-hint";
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel } from "@/components/ui";

export function NWEAPerformance() {
  const [source, setSource] = useState("results");
  return <div className="nwea-performance"><PageHeader eyebrow="Performance · NWEA" title="NWEA achievement and growth" description="Compare the same measure and testing period. NWEA percentiles describe national comparisons; they are not Michigan proficiency percentages." />
    <FilterBar><Select label="NWEA source" value={source} options={[["results", "NWEA Results — calculator aggregates"], ["growth", "NWEA Growth — imported school summaries"]]} onChange={setSource} /></FilterBar>
    {source === "results" ? <CalculatorComparison /> : <GrowthComparison />}</div>;
}

function CalculatorComparison() {
  const [includeOther, setIncludeOther] = useState(false);
  const context = useApi<ResultsContext>("/api/nwea-results/context");
  const [chosenYear, setYear] = useState(""); const [chosenSeason, setSeason] = useState("");
  const [population, setPopulation] = useState("All tested students"); const [subject, setSubject] = useState("Language Arts");
  const [metricId, setMetric] = useState("average_test_percentile"); const [district, setDistrict] = useState("");
  const year = chosenYear || context.data?.years[0] || "";
  const seasons = context.data ? getSeasons(context.data, year) : [];
  const season = chosenSeason || seasons[0] || "Spring";
  const params = new URLSearchParams({ school_year: year, season, population, subject });
  const data = useApi<{ rows: Array<{ district: string; metrics: MetricMap }> }>(`/api/nwea-results/performance?${params}`);
  const definition = resultMetrics.find(item => item.id === metricId)!;
  if (context.loading) return <LoadingState label="Loading NWEA comparison" />;
  if (context.error || !context.data) return <ErrorState message={context.error ?? "NWEA context unavailable"} />;
  if (!context.data.districts.length) return <EmptyState title="No NWEA Results imported" message="Import aggregate calculator JSON in NWEA Results. School-summary imports remain available in the other source view." />;
  const districts = visibleDistricts(context.data, includeOther);
  const populations = [...new Set(["All tested students", "3+ year district cohort", ...context.data.dimensions.map(item => item.population)])];
  return <>
    <FilterBar>
      <Select label="School Year" value={year} options={context.data.years.map(value => [value, value])} onChange={value => { setYear(value); setSeason(""); }} />
      <Select label="Testing Window" value={season} options={seasons.map(value => [value, value])} onChange={setSeason} />
      <Select label="Population" value={population} options={populations.map(value => [value, value])} onChange={setPopulation} />
      <Select label="Subject" value={subject} options={[["Language Arts", "Language Arts"], ["Mathematics", "Mathematics"]]} onChange={setSubject} />
      <Select label="Measure" value={metricId} options={resultMetrics.map(item => [item.id, `${item.category === "achievement" ? "Achievement" : "Growth"} · ${item.label}`])} onChange={setMetric} />
      <Select label="District" value={district} options={[["", "All imported districts"], ...districts.map(value => [value, districtLabel(context.data!,value)] as const)]} onChange={setDistrict} />
    </FilterBar>
    <div className="context-strip"><span>{season} {year}</span><span>{subject}</span><span>{population}</span><span>Combined district · calculator JSON</span>{definition.category === "growth" && <span>{season === "Spring" ? "Fall → Spring" : season === "Winter" ? "Fall → Winter" : "Growth may not yet be available"}</span>}</div>
    <label><input type="checkbox" checked={includeOther} onChange={e => { setIncludeOther(e.target.checked); setDistrict(""); }} /> Include other imported districts</label>
    <Panel title={definition.label} description={definition.description}>
      <p className="si-note">District results are authoritative imported aggregates. No buildings are averaged here, and no grade-specific results or population substitutions are inferred.</p>
      <p className="si-note">{context.data.districts.length} districts have calculator records. Current portfolio districts are shown by default; other imported districts can be included explicitly. <a href="/data/">Data Status lists portfolio schools without a matching calculator district.</a></p>
      {data.loading ? <LoadingState label="Loading district values" /> : data.error ? <ErrorState message={data.error} /> : <div className="data-table-wrap"><table className="data-table"><thead><tr><th>District</th><th>{definition.label}</th><th>Sample / availability</th></tr></thead><tbody>{data.data?.rows.filter(row => districts.includes(row.district)).filter(row => !district || row.district === district).map(row => {
        const metric = row.metrics[metricId];
        const explanation = metric?.status === "suppressed_small_group" ? "The local calculator suppressed this aggregate because the group was below its approved minimum reporting size. Values and counts are not reconstructed." : metric?.status === "no_data" ? "The calculator explicitly reports no data for this metric. A recalculated aggregate export is needed." : !Object.keys(row.metrics).length ? "No combined-district records exist for this exact population, subject and testing window. Import the corresponding calculator aggregate; another population is not substituted." : "The imported JSON does not contain this metric for the selected context. Request it from the local calculator; Fall growth may not yet be available.";
        return <tr key={row.district}><th scope="row">{districtLabel(context.data!,row.district)}</th><td>{metric?.status === "available" ? formatResult(metric, definition) : <AvailabilityHint label={formatResult(metric, definition)} explanation={explanation} />}</td><td>{resultSample(metric).map(line => <div key={line}>{line}</div>)}{!metric && "No matching aggregate"}</td></tr>;
      })}</tbody></table></div>}
      <a href="/nwea-results/">Open detailed NWEA Results and import history</a>
    </Panel>
  </>;
}

function GrowthComparison() {
  const [year, setYear] = useState(""); const [season, setSeason] = useState<NWEASeason>("spring");
  const [subject, setSubject] = useState<NWEASubject>("ela"); const [metric, setMetric] = useState<NWEAMetric>("average_achievement_percentile");
  const params = new URLSearchParams({ season, subject }); if (year) params.set("year", year);
  const data = useApi<NWEAOverview>(`/api/nwea/overview?${params}`);
  const measures: Array<[NWEAMetric, string]> = [["average_achievement_percentile", "Average Achievement Percentile"], ["median_growth", "Median Growth Percentile"], ["percent_meeting_growth", "Students Meeting Projected Growth"]];
  if (data.loading) return <LoadingState label="Loading imported school summaries" />;
  if (data.error || !data.data) return <ErrorState message={data.error ?? "School summaries unavailable"} />;
  const d = data.data;
  return <><FilterBar>
    <Select label="Year" value={year || String(d.selection.year)} options={d.available.years.map(value => [String(value), String(value)])} onChange={setYear} />
    <Select label="Growth period" value={season} options={[["fall", "Fall → Fall"], ["winter", "Fall → Winter"], ["spring", "Fall → Spring"]]} onChange={value => setSeason(value as NWEASeason)} />
    <Select label="Subject" value={subject} options={[["ela", "Language Arts"], ["math", "Mathematics"]]} onChange={value => setSubject(value as NWEASubject)} />
    <Select label="Measure" value={metric} options={measures} onChange={value => setMetric(value as NWEAMetric)} />
  </FilterBar><Panel title={measures.find(item => item[0] === metric)![1]} description={`${d.selection.year} · ${d.selection.period_label} · ${subject === "ela" ? "Language Arts" : "Mathematics"}`}>
    <p className="si-note">Eight-column school-summary imports. These do not identify a three-year cohort or sample size and are kept separate from calculator district results.</p>
    <div className="data-table-wrap"><table className="data-table"><thead><tr><th>School</th><th>Imported value</th></tr></thead><tbody>{[...d.schools].sort((a,b) => a.school_name.localeCompare(b.school_name)).map(row => <tr key={row.school_id}><th scope="row">{row.school_name}</th><td>{row[metric] == null ? <AvailabilityHint label="Unavailable" explanation="No numeric value is imported for this school, measure, subject and period in NWEA Growth. Check its eight-column Google Sheet summary import. These summaries do not distinguish suppression from an unreported value." /> : `${row[metric]!.toLocaleString("en-US", { maximumFractionDigits: 1 })}${metric === "percent_meeting_growth" ? "%" : ""}`}</td></tr>)}</tbody></table></div>
    <a href="/nwea/">Open NWEA Growth history and imports</a>
  </Panel></>;
}
