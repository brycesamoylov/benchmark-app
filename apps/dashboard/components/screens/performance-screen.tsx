"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useMemo } from "react";

import { SubgroupTable } from "@/components/data-views";
import { GradeResults, PerformanceResults, PerformanceSummary } from "@/components/performance-results";
import { ErrorState, LoadingState, MethodologyButton, PageHeader, Panel } from "@/components/ui";
import { useApi } from "@/lib/api";
import { gradeLabel } from "@/lib/format";
import type { DashboardContext, PerformanceResponse } from "@/lib/types";
import { NWEAPerformance } from "@/components/nwea-performance";

export function PerformanceScreen() {
  const router = useRouter();
  const search = useSearchParams();
  const assessment = search.get("assessment") === "NWEA" ? "NWEA" : "M-STEP";
  return <><div className="filter-bar"><Filter label="Assessment" value={assessment} options={[["M-STEP", "M-STEP"], ["NWEA", "NWEA"]]} onChange={value => router.replace(`/performance/?assessment=${encodeURIComponent(value)}`)} /></div>{assessment === "NWEA" ? <NWEAPerformance /> : <StatePerformanceScreen />}</>;
}

function StatePerformanceScreen() {
  const router = useRouter();
  const search = useSearchParams();
  const assessment = "M-STEP";
  const subject = search.get("subject") ?? "Math";
  const grade = search.get("grade") ?? "all";
  const group = search.get("group") ?? "all_students";
  const schoolIds = search.get("schoolIds") ?? "";
  const context = useApi<DashboardContext>("/api/dashboard/context");
  const years = context.data?.assessment_years?.[assessment] ?? context.data?.years ?? [];
  const year = search.get("year") || years[0] || "";
  const query = useMemo(() => {
    const params = new URLSearchParams({ assessment, subject, grade, group, ...(year ? { year } : {}) });
    if (schoolIds) params.set("school_ids", schoolIds);
    return params.toString();
  }, [assessment, subject, grade, group, schoolIds, year]);
  const result = useApi<PerformanceResponse>(`/api/dashboard/performance?${query}`);

  function setFilter(key: string, value: string) {
    const params = new URLSearchParams(search.toString());
    if (value) params.set(key, value); else params.delete(key);
    if (key === "assessment" || key === "subject") {
      const dimensions = context.data?.filters.dimensions ?? [];
      const choices = dimensions.filter(item => item.assessment === (params.get("assessment") ?? "M-STEP"));
      if (choices.length) {
        const nextSubject = choices.some(item => item.subject === (params.get("subject") ?? "Math")) ? (params.get("subject") ?? "Math") : choices[0].subject;
        params.set("subject", nextSubject);
        const grades = choices.filter(item => item.subject === nextSubject).map(item => item.grade);
        if (!grades.includes(params.get("grade") ?? "all")) params.set("grade", grades.includes("all") ? "all" : grades[0]);
      }
    }
    router.replace(`/performance/?${params.toString()}`);
  }

  if (context.loading || result.loading) return <LoadingState label="Loading performance explorer" />;
  if (context.error || result.error || !context.data || !result.data) return <ErrorState message={context.error ?? result.error ?? "Performance data is unavailable."} />;
  const data = result.data;
  const dimensions = context.data.filters.dimensions;
  const subjects = dimensions ? [...new Set(dimensions.filter(item => item.assessment === assessment).map(item => item.subject))] : context.data.filters.subjects;
  const grades = (dimensions ? [...new Set(dimensions.filter(item => item.assessment === assessment && item.subject === subject).map(item => item.grade))] : context.data.filters.grades).sort((a, b) => a === b ? 0 : a === "all" ? -1 : b === "all" ? 1 : a.localeCompare(b, "en", { numeric: true }));
  return (
    <>
      <PageHeader eyebrow="Performance" title="Compare school performance" description="Read each school's proficiency alongside the matching Michigan result. Choose an assessment, subject and grade below." actions={<MethodologyButton methodology={data.methodology} />} />
      <div className="filter-bar performance-filters" aria-label="Performance filters">
        <Filter label="School year" value={data.context.year} options={years.map(value => [value, value])} onChange={value => setFilter("year", value)} />
        <Filter label="Subject" value={subject} options={subjects.map((value) => [value, value])} onChange={(value) => setFilter("subject", value)} />
        <Filter label="Grade" value={grade} options={grades.map((value) => [value, gradeLabel(value)])} onChange={(value) => setFilter("grade", value)} />
        <Filter label="Student group" value={group} options={context.data.filters.groups.map((value) => [value.code, value.name])} onChange={(value) => setFilter("group", value)} />
        <Filter label="School" value={schoolIds} options={[["", "All portfolio schools"], ...context.data.schools.map((school) => [school.id, school.name] as [string, string])]} onChange={(value) => setFilter("schoolIds", value)} />
      </div>
      <div className="context-strip"><span>{data.context.year}</span><span>{assessment}</span><span>{subject}</span><span>{gradeLabel(grade)}</span><span>{context.data.filters.groups.find((item) => item.code === group)?.name ?? group}</span></div>
      <PerformanceSummary data={data} selected={!!schoolIds} />
      <div className="performance-sections">
      <Panel title={`${subject} proficiency by school`} description={`${gradeLabel(grade)} · ${context.data.filters.groups.find(item => item.code === group)?.name ?? group}`}>
        <PerformanceResults data={data} />
      </Panel>
      <Panel title="Student-group breakdown" description={`All student groups for ${assessment} ${subject}, ${gradeLabel(grade)}, and the selected schools`}>
        <SubgroupTable rows={data.subgroups} schoolId={schoolIds || undefined} context={data.context} />
      </Panel>
      <details className="panel performance-grade-details"><summary>View results across subjects and grades<span>For the selected assessment, student group and schools</span></summary><GradeResults cells={data.heatmap} /></details>
      </div>
    </>
  );
}

function Filter({ label, value, options, onChange }: { label: string; value: string; options: Array<[string, string]>; onChange: (value: string) => void }) {
  const id = `performance-${label.toLowerCase().replaceAll(" ", "-")}`;
  return <div className="filter-field"><label htmlFor={id}>{label}</label><select id={id} value={value} onChange={(event) => onChange(event.target.value)}>{options.map(([option, name]) => <option key={option || "all"} value={option}>{name}</option>)}</select></div>;
}
