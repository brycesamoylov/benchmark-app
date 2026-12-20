"use client";

import { ChevronRight, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  DetailMethodologyButton,
  EmptyState,
  ErrorState,
  GoalStatusBadge,
  LoadingState,
  PageHeader,
} from "@/components/ui";
import { useApi } from "@/lib/api";
import { SchoolIndexGoalContext } from "@/components/screens/school-index-screen";
import { ResultValue } from "@/components/screens/nwea-results-screen";
import { resultMetrics } from "@/lib/nwea-results";
import { formatCount, formatPercent } from "@/lib/format";
import type {
  GoalEvidenceComponent,
  GoalEvidenceResponse,
  GoalListItem,
  GoalStatus,
  GoalSchool,
  GoalsResponse,
} from "@/lib/types";

type GoalKind = "authorizer" | "micip";
type StatusFilter = "all" | GoalStatus;

const statusOptions: Array<{ value: StatusFilter; label: string }> = [
  { value: "all", label: "All" },
  { value: "met", label: "Met" },
  { value: "not_met", label: "Not Met" },
  { value: "not_evaluated", label: "Not Evaluated" },
];

export function GoalsScreen({ kind }: { kind: GoalKind }) {
  const { data, error, loading } = useApi<GoalsResponse>(`/api/dashboard/goals?kind=${kind}`);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [openSchool, setOpenSchool] = useState<string | null>(null);
  const openSchoolTrigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!openSchool) return;
    // Measure after the previous school's content has collapsed and layout has settled.
    const frame = window.requestAnimationFrame(() => {
      const trigger = openSchoolTrigger.current;
      if (!trigger) return;
      const bounds = trigger.getBoundingClientRect();
      const top = (document.querySelector(".topbar")?.getBoundingClientRect().bottom ?? 0) + 12;
      if (bounds.top < top || bounds.bottom > window.innerHeight - 16) {
        window.scrollTo({
          top: Math.max(0, window.scrollY + bounds.top - top),
          behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
        });
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [openSchool]);
  const filteredSchools = useMemo(
    () => filterGoalSchools(data?.schools ?? [], query, status),
    [data, query, status],
  );

  if (loading) return <LoadingState label="Loading school goals" />;
  if (error || !data) return <ErrorState message={error ?? "Goal context is unavailable."} />;

  const authorizer = kind === "authorizer";
  const stateYears = [...new Set(data.schools.flatMap(school => school.goals.flatMap(goal =>
    (goal.linked_evidence?.measures ?? []).filter(row => row.label.startsWith("M-STEP ")).map(row => row.period)
  )))].sort().reverse();
  const nweaPeriods = data.data_inventory?.find(source => source.source === "NWEA Results")?.periods ?? [];
  const latestNwea = [...nweaPeriods].sort((a, b) => {
    const key = (period: string) => `${period.match(/\d{4}-\d{4}/)?.[0] ?? ""}-${period.startsWith("Spring") ? 3 : period.startsWith("Winter") ? 2 : 1}`;
    return key(b).localeCompare(key(a));
  })[0];
  const title = authorizer ? "Authorizer Goals" : "MICIP Goals";
  const description = authorizer
    ? "Review each academy’s charter goals and the verified evidence currently available."
    : "Review each academy’s MICIP priorities and current target attainment without inferring missing data.";
  const methodologyEntries = [
    { label: "Status", text: data.methodology.status },
    { label: "Not Evaluated", text: data.methodology.not_evaluated },
    { label: "Official grain", text: data.methodology.grain },
    { label: "Suppression", text: data.methodology.suppression },
  ];

  return (
    <>
      <PageHeader
        eyebrow="Goals"
        title={title}
        description={description}
        actions={<>{authorizer && <a className="button" href="/api/review/goals/worksheet" download>Download metric review worksheet</a>}<DetailMethodologyButton entries={methodologyEntries} /></>}
      />
      {authorizer && <section className="goal-reporting-periods" aria-label="Goal reporting periods">
        <div><strong>Latest uploaded M-STEP year</strong><span>{stateYears[0] ?? "None imported"}</span></div>
        <div><strong>Latest uploaded NWEA Results window</strong><span>{latestNwea ?? "None imported"}</span></div>
        <p>Each goal shows the exact years and testing window used in its calculation. Historical goals require earlier years; a newer import does not change a goal’s configured window automatically.</p>
      </section>}
      <div className="goal-summary" aria-label={`${title} summary`}>
        <div><strong>{data.summary.schools}</strong><span>Schools</span></div>
        <div><strong>{data.summary.goals}</strong><span>Goals</span></div>
        <div><strong>{data.summary.statuses.met}</strong><span>Met</span></div>
        <div><strong>{data.summary.statuses.not_met}</strong><span>Not Met</span></div>
        <div><strong>{data.summary.statuses.not_evaluated}</strong><span>Not Evaluated</span></div>
      </div>
      {authorizer && data.evidence_coverage && <div className="goal-status-explanation">
        <strong>Linked evidence: {data.evidence_coverage.evaluated ?? 0} evaluated · {data.evidence_coverage.partial ?? 0} with supporting data · {data.evidence_coverage.unavailable ?? 0} without usable matching results · {data.evidence_coverage.context ?? 0} contract headings</strong>
        <span>Supporting data does not establish the full goal when its population, comparison, or calculation is missing. Reporting years are shown on each measure.</span>
        <details><summary>Available data sources and periods</summary>{data.data_inventory?.map(source => <p key={source.source}><strong>{source.source}:</strong> {source.periods.join(", ") || "None imported"}</p>)}</details>
      </div>}
      <section className="goal-controls" aria-label="Filter goals">
        <label className="goal-search">
          <span className="sr-only">Search schools</span>
          <Search size={17} aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search schools"
          />
        </label>
        <div className="goal-filter-chips" aria-label="Filter by status">
          {statusOptions.map((option) => {
            const count = option.value === "all"
              ? data.summary.goals
              : data.summary.statuses[option.value];
            return (
              <button
                key={option.value}
                type="button"
                className={status === option.value ? "goal-filter-active" : ""}
                aria-pressed={status === option.value}
                onClick={() => setStatus(option.value)}
              >
                {option.label} <span>{count}</span>
              </button>
            );
          })}
        </div>
      </section>
      {filteredSchools.length === 0 ? (
        <EmptyState
          title="No schools match these filters"
          message="Clear the school search or choose a different evaluation status."
        />
      ) : (
        <div className="goal-school-list">
          {filteredSchools.map((school) => {
            const expanded = openSchool === school.id;
            const contentId = `${kind}-${school.goal_school_key}-goals`;
            return (
              <section className="goal-school" key={school.id}>
                <button
                  type="button"
                  className="goal-school-trigger"
                  ref={expanded ? openSchoolTrigger : undefined}
                  aria-expanded={expanded}
                  aria-controls={contentId}
                  onClick={() => setOpenSchool(expanded ? null : school.id)}
                >
                  <span className="goal-chevron" aria-hidden="true">
                    <ChevronRight size={18} />
                  </span>
                  <span>
                    <strong>{school.name}</strong>
                    <small>{authorizer ? school.contract_heading : "2026 MICIP context"}</small>
                  </span>
                  <span className="goal-school-count">
                    {school.goals.length} {school.goals.length === 1 ? "goal" : "goals"}
                  </span>
                </button>
                {expanded && (
                  <div id={contentId} className="goal-school-content">
                    {school.goals.length === 0 ? (
                      <EmptyState
                        title="No MICIP goals recorded"
                        message="The source workbook contains no MICIP goals for this school."
                      />
                    ) : (
                      <div className="goal-card-list">
                        {school.goals.map((goal) => (
                          <GoalCard
                            key={goal.id}
                            goal={goal}
                            portfolioId={school.portfolio_school_id}
                          />
                        ))}
                      </div>
                    )}
                    {!!school.context_headings?.length && <details className="supporting-targets"><summary>Contract context ({school.context_headings.length})</summary>{school.context_headings.map(item => <article key={item.id}><strong>{item.title}</strong><p>{item.description}</p></article>)}</details>}
                    {authorizer && school.supporting_targets.length > 0 && (
                      <details className="supporting-targets">
                        <summary>
                          Supporting achievement-target schedules ({school.supporting_targets.length})
                        </summary>
                        <div>
                          {school.supporting_targets.map((target) => (
                            <article key={target.id}>
                              <strong>{target.title}</strong>
                              <p>{target.description}</p>
                            </article>
                          ))}
                        </div>
                      </details>
                    )}
                  </div>
                )}
              </section>
            );
          })}
        </div>
      )}
      <details className="goal-source-note"><summary>Charter contract source details</summary><p>
        Source: {data.source.file_name} · {data.source.checksum}… · {data.source.linked_school_count}
        {" "}current portfolio schools · {data.source.excluded_school_count} former/non-portfolio school excluded
      </p></details>
    </>
  );
}

export function GoalCard({
  goal,
  portfolioId,
}: {
  goal: GoalListItem;
  portfolioId?: string;
}) {
  const [showEvidence, setShowEvidence] = useState(false);
  const showSchoolIndex = portfolioId && goalUsesSchoolIndex(goal);
  return (
    <article className="goal-card">
      <div className="goal-card-heading">
        <div>
          <span className="goal-number">Goal {goal.display_ordinal ?? goal.ordinal}</span>
          <h3>{goal.title}</h3>
        </div>
        <GoalStatusBadge status={goal.status} />
      </div>
      <p className="goal-description">{goal.description}</p>
      <div className="goal-status-explanation">
        <strong>{goal.linked_evidence?.summary ?? goal.status_reason}</strong>
        {goal.evaluation && <span>{goal.evaluation.status_label}</span>}
      </div>
      {goal.evaluation && (
        <div className="goal-targets" aria-label="Goal targets">
          {goal.evaluation.components.map((component) => (
            <span key={component.id}>
              {component.id.replaceAll("_", " ")} {component.operator_label}{" "}
              {formatTarget(component.target, component.unit)}
            </span>
          ))}
        </div>
      )}
      {goal.evidence_available && (
        <>
          <button
            className="goal-evidence-toggle"
            type="button"
            aria-expanded={showEvidence}
            onClick={() => setShowEvidence((value) => !value)}
          >
            {showEvidence ? "Hide evidence" : "View evidence"}
          </button>
          {showEvidence && <GoalEvidence goalId={goal.id} />}
        </>
      )}
      {showSchoolIndex && <SchoolIndexGoalContext portfolioId={portfolioId} />}
      {goal.linked_evidence && <LinkedGoalEvidence evidence={goal.linked_evidence} />}
      {!goal.linked_evidence && goal.nwea_evidence && <details className="goal-evidence">
        <summary>NWEA — {goal.nwea_evidence.season} {goal.nwea_evidence.school_year}: {goal.nwea_evidence.subject_summary}</summary>
        <p>{goal.nwea_evidence.district} · Combined District · {goal.nwea_evidence.population}</p>
        <p>{goal.nwea_evidence.note}</p>
        <div className="data-table-wrap"><table className="data-table"><thead><tr><th>Measure</th><th>Subject</th><th>Imported result</th><th>Contract target</th><th>Subject status</th></tr></thead><tbody>
          {goal.nwea_evidence.components.map(component => <tr key={`${component.metric}-${component.subject}`}>
            <th scope="row">{component.label}</th><td>{component.subject}</td>
            <td><ResultValue metric={component.result ?? undefined} definition={resultMetrics.find(definition => component.metric.endsWith(definition.id))!} /></td>
            <td>≥ {component.target}{component.format === "percent" ? "%" : ""}</td>
            <td>{component.passed === null ? "Not evaluated" : component.passed ? "Meets target" : "Does not meet target"}</td>
          </tr>)}
        </tbody></table></div>
      </details>}
    </article>
  );
}

function LinkedGoalEvidence({ evidence }: { evidence: NonNullable<GoalListItem["linked_evidence"]> }) {
  const available = evidence.measures.filter(row => row.status === "reported").length;
  return <details className="goal-evidence goal-linked-evidence" open={evidence.coverage === "evaluated"}>
    <summary>{evidence.coverage === "context" ? "Contract context" : evidence.coverage === "evaluated" ? `Measured target — ${available} results reported` : available ? `Supporting data — ${available} reported results; full goal not evaluated` : "Required data unavailable"}</summary>
    <details><summary>Calculation methodology</summary><p>{evidence.reason}</p>{!evidence.summary && [...new Set(evidence.measures.filter(row => row.passed !== null).map(row => row.explanation).filter(text => text && text !== evidence.reason))].map(text => <p key={text}>{text}</p>)}</details>
    {evidence.component_status && evidence.complete_goal === false && <p><strong>NWEA component:</strong>{" "}<GoalStatusBadge status={evidence.component_status} />
      {evidence.complete_goal === false && <span> · Additional contractual measures remain pending.</span>}</p>}
    {!evidence.measures.length ? evidence.coverage !== "context" && <p>No compatible result can be measured from the currently imported data.</p> : <div className="data-table-wrap"><table className="data-table">
      <thead><tr><th>Measure / population</th><th>Subject</th><th>Period / source</th><th>Result</th><th>Goal target / attainment</th></tr></thead>
      <tbody>{evidence.measures.map((row, index) => <tr key={`${row.label}-${row.subject}-${row.period}-${index}`}>
        <th scope="row">{row.label}<small>{row.population}</small></th>
        <td>{row.subject || "—"}</td><td>{row.period || "Not imported"}<small>{row.source}</small></td>
        <td>{row.value === null ? (/suppress/i.test(row.status) ? "Suppressed" : row.status === "unavailable" || row.status === "no_data" ? "No data available" : "Qualified / unavailable") : (row.unit === "growth_margin" || row.unit === "rit_margin") ? `${row.value > 0 ? "+" : ""}${row.value.toFixed(2)} RIT` : row.unit === "percent" ? formatPercent(row.value) : row.unit === "cgi" ? row.value.toFixed(2) : Number(row.value.toFixed(2)).toString()}
          {row.n !== null && <small>n = {formatCount(row.n)}</small>}
          {row.numerator !== null && row.denominator !== null && <small>{formatCount(row.numerator)} of {formatCount(row.denominator)}</small>}
        </td><td>{row.target === null ? "Supporting context" : <>≥ {row.target}{row.unit === "percent" ? "%" : row.unit === "percentage_points" ? " percentage points" : ""}<small>{row.passed === null ? "Not evaluated" : row.passed ? "Met" : "Not Met"}</small></>}
          {row.passed === null && row.explanation && <small>{row.explanation}</small>}</td>
      </tr>)}</tbody>
    </table></div>}
  </details>;
}

export function goalUsesSchoolIndex(goal: Pick<GoalListItem, "title" | "description">): boolean {
  return /\bschool[\s-]+index\b/i.test(`${goal.title} ${goal.description}`);
}

export function filterGoalSchools(
  schools: GoalSchool[],
  query: string,
  status: StatusFilter,
): GoalSchool[] {
  const normalizedQuery = query.trim().toLocaleLowerCase();
  return schools
    .filter((school) => school.name.toLocaleLowerCase().includes(normalizedQuery))
    .map((school) => {
      // Contract headings are separate; number the actual goals before status filtering.
      const numberedGoals = school.goals.map((goal, index) => ({ ...goal, display_ordinal: index + 1 }));
      return { ...school, goals: status === "all" ? numberedGoals : numberedGoals.filter((goal) => goal.status === status) };
    })
    .filter((school) => status === "all" || school.goals.length > 0);
}

function GoalEvidence({ goalId }: { goalId: string }) {
  const { data, error, loading } = useApi<GoalEvidenceResponse>(
    `/api/dashboard/goals/${encodeURIComponent(goalId)}/evidence`,
  );
  if (loading) return <div className="goal-evidence-loading" role="status">Loading evidence…</div>;
  if (error || !data) return <div className="goal-evidence-error" role="alert">{error ?? "Evidence is unavailable."}</div>;
  return (
    <div className="goal-evidence">
      <div className="goal-evidence-intro">
        <span>Evaluation grain: <strong>{data.evaluation_grain}</strong></span>
        <span>{data.calculation_label}</span>
      </div>
      {data.components.map((component) => (
        <EvidenceComponent key={component.id} component={component} />
      ))}
    </div>
  );
}

function EvidenceComponent({ component }: { component: GoalEvidenceComponent }) {
  const rows = [
    { label: "Official district", metric: component.comparisons.district },
    { label: "Portfolio buildings", metric: component.comparisons.portfolio },
    ...component.comparisons.buildings.map((building) => ({
      label: building.name.endsWith(`(${building.code})`)
        ? building.name
        : `${building.name} (${building.code})`,
      metric: building.result,
    })),
    { label: "Michigan", metric: component.comparisons.michigan },
  ];
  return (
    <section className="goal-evidence-component">
      <div className="goal-evidence-heading">
        <div><strong>{component.label}</strong><span>{evidenceContext(component)}</span></div>
        <div className="goal-official-result">
          <span>Official result</span>
          <strong>{displayMetric(component.official_result.value, component.unit)}</strong>
          <small>Target {component.operator_label} {formatTarget(component.target, component.unit)}</small>
        </div>
      </div>
      <div className="data-table-wrap">
        <table className="data-table goal-evidence-table">
          <thead><tr><th>Evidence grain</th><th className="number-cell">Result</th><th>Status</th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label}>
                <td>{row.label}</td>
                <td className="number-cell">{displayMetric(row.metric.value, component.unit)}</td>
                <td>{row.metric.status === "reported" ? "Reported" : row.metric.status === "suppressed" ? `Suppressed (${row.metric.source_marker})` : "Unavailable"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function evidenceContext(component: GoalEvidenceComponent): string {
  return [
    component.dimensions.year,
    component.dimensions.assessment,
    component.dimensions.subject,
    component.dimensions.grade === "all" ? "All grades" : component.dimensions.grade,
    component.dimensions.group.replaceAll("_", " "),
  ].filter(Boolean).join(" · ");
}

function formatTarget(value: number, unit: "percent" | "count"): string {
  return unit === "percent" ? formatPercent(value) : formatCount(value);
}

function displayMetric(value: number | null, unit: "percent" | "count"): string {
  return unit === "percent" ? formatPercent(value) : formatCount(value);
}
