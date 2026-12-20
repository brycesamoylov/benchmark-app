"use client";

import { CheckCircle2, Clock3, Database, ShieldCheck } from "lucide-react";

import { ErrorState, LoadingState, PageHeader, Panel, StatusBadge } from "@/components/ui";
import { useApi } from "@/lib/api";
import type { DashboardContext } from "@/lib/types";
import { SchoolIndexDataStatus } from "@/components/screens/school-index-screen";
import { AssessmentTrendsDataStatus } from "@/components/screens/assessment-trends-screen";
import { DataCoverage } from "@/components/data-coverage";
import { ImportReference } from "@/components/import-reference";
import { MISchoolDataImport } from "@/components/mi-school-data-import";

export function DataStatusScreen() {
  const { data, error, loading } = useApi<DashboardContext>("/api/dashboard/context");
  if (loading) return <LoadingState label="Checking dashboard data" />;
  if (error || !data) return <><PageHeader eyebrow="Data status" title="Know exactly what is available" description="Import instructions and source availability." actions={<a className="primary-button setup-action" href="/setup/">Open setup wizard</a>} /><ImportReference /><ErrorState message={error ?? "No source context was returned."} /></>;
  return (
    <>
      <PageHeader eyebrow="Data status" title="Data sources and import formats" description="Find the right import screen, prepare the expected columns, and check which source is currently active." actions={<a className="primary-button setup-action" href="/setup/">Setup & import guide</a>} />
      <MISchoolDataImport />
      <DataCoverage />
      <ImportReference />
      <div className="data-status-grid">
        <AssessmentTrendsDataStatus />
        <SchoolIndexDataStatus />
        <Panel title="Active portfolio data" description="Latest merged snapshot; earlier imports remain archived">
          <dl className="definition-list">
            <div><dt>Status</dt><dd><StatusBadge status={data.source.validation_status} /></dd></div>
            <div><dt>School year</dt><dd>{data.source.freshness_label}</dd></div>
            <div><dt>Source artifact</dt><dd>{data.source.file_name}</dd></div>
            <div><dt>Source checksum</dt><dd>{data.source.checksum}…</dd></div>
            <div><dt>Portfolio schools</dt><dd>{data.portfolio.school_count}</dd></div>
            <div><dt>Official buildings</dt><dd>{data.portfolio.building_count}</dd></div>
            <div><dt>Portfolio calculation</dt><dd>{data.portfolio.calculation_label}</dd></div>
            <div><dt>Goal source</dt><dd>{data.goals.available ? data.goals.source_file : "Not loaded"}</dd></div>
            <div><dt>Goal source checksum</dt><dd>{data.goals.checksum ? `${data.goals.checksum}…` : "Unavailable"}</dd></div>
            <div><dt>Linked goal schools</dt><dd>{data.goals.linked_school_count}</dd></div>
            <div><dt>Current evaluable authorizer goals</dt><dd>{data.goals.authorizer_goal_count}</dd></div>
            <div><dt>Contract headings (not evaluated)</dt><dd>{data.goals.context_heading_count ?? 0}</dd></div>
            <div><dt>Supporting schedules</dt><dd>{data.goals.supporting_target_count}</dd></div>
            <div><dt>Excluded source schools</dt><dd>{data.goals.excluded_school_count}</dd></div>
          </dl>
        </Panel>
        <Panel title="Demo guarantees" description="What leadership can safely assume">
          <ul className="guarantee-list">
            <li><CheckCircle2 aria-hidden="true" /> Reported source values and labeled calculations</li>
            <li><Database aria-hidden="true" /> Aggregate APIs; no raw workbook rows</li>
            <li><ShieldCheck aria-hidden="true" /> Suppressed values remain null</li>
            <li><Clock3 aria-hidden="true" /> Trends use available imported years and periods</li>
          </ul>
          <div className="future-state"><strong>Source years remain explicit</strong>Import MI School Data updates core school context and assessment results together. NWEA and School Index retain their separate imports and timelines. Missing measures never fall back to a different school year.</div>
        </Panel>
      </div>
    </>
  );
}
