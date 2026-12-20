"use client";

import { useRouter, useSearchParams } from "next/navigation";

import { Heatmap, SubgroupTable } from "@/components/data-views";
import { Select } from "@/components/nwea-controls";
import { SchoolLatestAssessment } from "@/components/school-latest-assessment";
import { EmptyState, ErrorState, LoadingState, MethodologyButton, MetricCard, PageHeader, Panel } from "@/components/ui";
import { useApi } from "@/lib/api";
import { schoolYears, selectedSchoolYear } from "@/lib/school-years";
import type { DashboardContext, SchoolDetailResponse } from "@/lib/types";

export function SchoolScreen() {
  const router = useRouter();
  const search = useSearchParams();
  const context = useApi<DashboardContext>("/api/dashboard/context");
  const assessments = useApi<{ years: string[] }>("/api/assessment-trends/context");
  const years = schoolYears(context.data?.years ?? [], assessments.data?.years ?? []);
  const year = selectedSchoolYear(search.get("year"), years);
  const requested = search.get("schoolId");
  const subject = search.get("subject") === "ELA" ? "ELA" : "Math";
  const selectedId = requested ?? context.data?.schools[0]?.id ?? "";
  const detailParams = new URLSearchParams({ subject, assessment: context.data?.defaults.assessment ?? "M-STEP", year, grade: context.data?.defaults.grade ?? "all" });
  const detail = useApi<SchoolDetailResponse>(selectedId ? `/api/dashboard/schools/${selectedId}?${detailParams}` : "/api/dashboard/schools/unselected");
  if (context.loading || assessments.loading || (selectedId && detail.loading)) return <LoadingState label="Loading school detail" />;
  if (assessments.error) return <ErrorState message={assessments.error} />;
  if (context.error || !context.data) return <ErrorState message={context.error ?? "School context is unavailable."} />;
  if (!selectedId) return <EmptyState title="No portfolio school is configured" message="Add the local portfolio membership file and rebuild the demo snapshot." />;
  if (detail.error || !detail.data) return <ErrorState message={detail.error ?? "School detail is unavailable."} />;
  const data = detail.data;
  const initials = context.data.schools.find(school => school.id === data.school.id)?.abbreviation || data.school.name.split(/\s+/).filter(word => !/^(of|the|and)$/i.test(word)).slice(0, 4).map((word) => word[0]).join("").toUpperCase();
  const cleanBuildingName = (name: string, code: string) => name.replace(new RegExp(`\\s*\\(${code}\\)`, "g"), "").replace(/\s*\([^)]*\)\s*/g, " ").trim();
  const buildingLabel = data.school.building_count === 1
    ? `Building ${data.school.code}`
    : `${data.school.building_count} buildings`;
  return (
    <>
      <PageHeader eyebrow="School detail" title={data.school.name} description={`${data.school.district_name} · ${buildingLabel}`} actions={<><Select label="Choose school" value={selectedId} options={context.data.schools.map(school => [school.id, school.name])} onChange={value => router.replace(`/school/?${new URLSearchParams({ schoolId: value, subject, year })}`)} /><Select label="Comparison subject" value={subject} options={[["Math", "Math"], ["ELA", "ELA"]]} onChange={value => router.replace(`/school/?${new URLSearchParams({ schoolId: selectedId, subject: value, year })}`)} /><Select label="School year" value={year} options={years.map(value => [value, value])} onChange={value => router.replace(`/school/?${new URLSearchParams({ schoolId: selectedId, subject, year: value })}`)} /><MethodologyButton methodology={data.methodology} /></>} />
      <div className="school-identity context-strip"><span className="school-monogram" aria-hidden="true">{initials}</span><span>School context: {data.context.year}</span><span>All students</span>{data.school.buildings.map((building) => <span key={building.code}>{cleanBuildingName(building.name,building.code)} ({building.code})</span>)}</div>
      <SchoolLatestAssessment schoolId={data.school.district_code} name={data.school.name} subject={subject} year={year} />
      <section className="metric-grid" aria-label="School key metrics">
        <MetricCard label={`Enrollment · ${data.context.year}`} metric={data.metrics.enrollment} kind="count" year={year} />
        <MetricCard label={`Attendance · ${data.context.year}`} metric={data.metrics.attendance} year={year} />
      </section>
      <div className="performance-grid">
        <Panel title={`Grade and subject pattern · ${data.context.year}`} description="Results for the selected year. A district-level assessment export does not supply grade-specific results.">{data.heatmap.some(cell => cell.status !== "unavailable") ? <Heatmap cells={data.heatmap} /> : <EmptyState title={`No grade-specific data imported for ${year}`} message="Select an earlier year or import the corresponding grade-level dataset." />}</Panel>
      </div>
      <Panel title={`${data.context.subject} student-group detail · ${data.context.year}`} description="Results for the selected year. A district-level assessment export does not supply subgroup results.">{data.subgroups.length ? <SubgroupTable rows={data.subgroups} schoolId={data.school.id} context={data.context} /> : <EmptyState title={`No subgroup data imported for ${year}`} message="Select an earlier year or import the corresponding student-group dataset." />}</Panel>
    </>
  );
}
