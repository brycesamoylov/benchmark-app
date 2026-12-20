"use client";

import Link from "next/link";
import { useState } from "react";
import { Select } from "@/components/nwea-controls";

import { ContextScatter } from "@/components/charts";
import { SchoolTable } from "@/components/data-views";
import { ErrorState, LoadingState, MethodologyButton, MetricCard, PageHeader, Panel } from "@/components/ui";
import { useApi } from "@/lib/api";
import { formatDelta } from "@/lib/format";
import type { DashboardContext, OverviewResponse } from "@/lib/types";

export function OverviewScreen() {
  const context = useApi<DashboardContext>("/api/dashboard/context");
  const [yearChoice, setYear] = useState("");
  const years = context.data?.assessment_years?.["M-STEP"] ?? context.data?.years ?? [];
  const year = yearChoice || years[0] || "";
  const { data, error, loading } = useApi<OverviewResponse>(`/api/dashboard/overview${year ? `?year=${encodeURIComponent(year)}` : ""}`);
  if (context.loading || loading) return <LoadingState />;
  if (error || !data) return <><PageHeader eyebrow="Portfolio overview" title="See the whole portfolio clearly" description="M-STEP performance for the selected year with the economic context leaders need to ask better questions." /><ErrorState message={error ?? "No overview data was returned."} /></>;
  return (
    <>
      <PageHeader
        eyebrow="Portfolio overview"
        title="See the whole portfolio clearly"
        description="M-STEP performance for the selected year with the economic context leaders need to ask better questions."
        actions={<MethodologyButton methodology={data.methodology} />}
      />
      <div className="filter-bar"><Select label="School year" value={data.context.year} options={years.map(y => [y, y])} onChange={setYear} /></div>
      <div className="context-strip"><span>{data.context.year}</span><span>M-STEP</span><span>All students</span><span>Portfolio values are school averages</span></div>
      <section className="metric-grid" aria-label="Portfolio key metrics">
        {data.kpis.map((kpi) => <MetricCard key={kpi.id} label={kpi.label} metric={kpi} michigan={kpi.michigan} delta={kpi.delta} />)}
      </section>
      <div className="overview-grid">
        <Panel title="Context vs. performance" description={`${data.context.subject} proficiency compared with economic-disadvantage share`}>
          <ContextScatter data={data.scatterplot} />
          <p className="sr-only">Each available portfolio school is plotted by economic disadvantage and M-STEP proficiency. Michigan proficiency is {data.scatterplot.state_proficiency.value ?? "unavailable"} percent and the portfolio economic-need median is {data.scatterplot.portfolio_need_median ?? "unavailable"} percent.</p>
        </Panel>
        <div className="insight-stack">
          <Panel title="Largest gaps to review" description="Difference from the exact Michigan result" className="attention-panel">
            {data.largest_gaps.length ? <ul className="insight-list">{data.largest_gaps.map((row) => <li className="insight-item" key={row.school_id}><Link href={`/school/?schoolId=${row.school_id}&year=${data.context.year}`}>{row.school_name}</Link><span>{formatDelta(row.state_delta)}</span></li>)}</ul> : <p className="future-state">No reported school result is below Michigan for this view.</p>}
          </Panel>
          <Panel title="Positive highlights" description="Strongest current comparisons" className="positive-panel">
            {data.positive_highlights.length ? <ul className="insight-list">{data.positive_highlights.map((row) => <li className="insight-item" key={row.school_id}><Link href={`/school/?schoolId=${row.school_id}&year=${data.context.year}`}>{row.school_name}</Link><span>{formatDelta(row.state_delta)}</span></li>)}</ul> : <p className="future-state">No reported school result is above Michigan for this view.</p>}
          </Panel>
        </div>
      </div>
      <Panel title="School performance" description={`${data.context.subject} proficiency · Click a column heading to sort; select a school for grade and subgroup detail`}>
        <SchoolTable rows={data.schools} subject={data.context.subject} year={data.context.year} />
      </Panel>
    </>
  );
}
