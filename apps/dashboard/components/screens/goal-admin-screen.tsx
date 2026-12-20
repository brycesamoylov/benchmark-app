"use client";

import { CirclePlus, Eye, History, Save, Send, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import { ErrorState, LoadingState, PageHeader } from "@/components/ui";
import { apiRequest } from "@/lib/api";
import type { GoalEvidenceResponse, GoalSourceItem } from "@/lib/types";

type GoalKind = "authorizer" | "micip";
type GoalComponent = {
  id: string;
  domain: "assessment" | "attendance" | "graduation";
  metric: string;
  operator: "gt" | "gte" | "lt" | "lte" | "eq";
  target: number;
  unit: "percent" | "count";
  assessment: string | null;
  subject: string | null;
  grade: string | null;
  group: string;
  cohort_length: number | null;
};
type GoalRule = {
  goal_id: string;
  evaluation_grain: "district" | "portfolio" | "building";
  combination: "all" | "any";
  status_label: string;
  components: GoalComponent[];
};
type AdminSchool = {
  portfolio_school_id: string;
  goal_school_key: string;
  name: string;
  contract_heading: string;
  authorizer_goals: GoalSourceItem[];
  supporting_targets: GoalSourceItem[];
  micip_goals: GoalSourceItem[];
};
type GoalMetadata = {
  schools: AdminSchool[];
  rules: GoalRule[];
  [key: string]: unknown;
};
type Revision = {
  revision: number;
  status: "draft" | "published" | "superseded";
  note: string | null;
  actor: string;
  source_revision: number | null;
  created_at: string;
  published_at: string | null;
  metadata?: GoalMetadata;
};
type AdminOptions = {
  metrics: Array<{ domain: GoalComponent["domain"]; value: string; label: string; unit: GoalComponent["unit"] }>;
  assessments: string[];
  subjects: string[];
  grades: string[];
  groups: Array<{ value: string; label: string }>;
  operators: GoalComponent["operator"][];
  grains: GoalRule["evaluation_grain"][];
};
type AdminState = {
  published: Revision | null;
  draft: Revision | null;
  history: Revision[];
  options: AdminOptions;
  local_only: boolean;
};

const operatorLabels = { gt: ">", gte: "≥", lt: "<", lte: "≤", eq: "=" };

export function GoalAdminScreen() {
  const [state, setState] = useState<AdminState | null>(null);
  const [working, setWorking] = useState<GoalMetadata | null>(null);
  const [schoolKey, setSchoolKey] = useState("");
  const [kind, setKind] = useState<GoalKind>("authorizer");
  const [goalId, setGoalId] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [preview, setPreview] = useState<GoalEvidenceResponse | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiRequest<AdminState>("/api/admin/goals")
      .then((next) => {
        if (cancelled) return;
        setState(next);
        setWorking(next.draft?.metadata ? structuredClone(next.draft.metadata) : null);
        setNote(next.draft?.note ?? "");
        const schools = next.draft?.metadata?.schools ?? next.published?.metadata?.schools ?? [];
        setSchoolKey(schools[0]?.goal_school_key || "");
      })
      .catch((reason: unknown) => {
        if (!cancelled) setError(message(reason));
      });
    return () => { cancelled = true; };
  }, []);

  const school = working?.schools.find((item) => item.goal_school_key === schoolKey) ?? null;
  const field = kind === "authorizer" ? "authorizer_goals" : "micip_goals";
  const goals = school?.[field] ?? [];
  const activeGoalId = goals.some((goal) => goal.id === goalId) ? goalId : goals[0]?.id ?? "";
  const selectedGoal = goals.find((goal) => goal.id === activeGoalId) ?? null;
  const selectedRule = working?.rules.find((rule) => rule.goal_id === activeGoalId) ?? null;

  const mutate = (action: (draft: GoalMetadata) => void) => {
    setWorking((current) => {
      if (!current) return current;
      const copy = structuredClone(current);
      action(copy);
      return copy;
    });
    setNotice(null);
    setPreview(null);
  };

  const perform = async (action: () => Promise<AdminState>, success: string) => {
    setBusy(true);
    setError(null);
    try {
      const next = await action();
      setState(next);
      setWorking(next.draft?.metadata ? structuredClone(next.draft.metadata) : null);
      setNote(next.draft?.note ?? "");
      setNotice(success);
    } catch (reason) {
      setError(message(reason));
    } finally {
      setBusy(false);
    }
  };

  if (error && !state) return <ErrorState message={error} />;
  if (!state) return <LoadingState label="Loading goal administration" />;

  const createDraft = () => perform(
    () => apiRequest<AdminState>("/api/admin/goals/draft", { method: "POST" }),
    "Draft created from the published catalog.",
  );
  const saveDraft = () => {
    if (!working) return Promise.reject(new Error("No draft exists"));
    return apiRequest<AdminState>("/api/admin/goals/draft", {
      method: "PUT",
      body: { schools: working.schools, rules: working.rules, note },
    });
  };
  const save = () => perform(saveDraft, "Draft saved and validated.");
  const saveAndPreview = async () => {
    if (!selectedRule) {
      setError("Add an evaluation rule before previewing evidence.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const next = await saveDraft();
      setState(next);
      const evidence = await apiRequest<GoalEvidenceResponse>(
        `/api/admin/goals/draft/preview/${encodeURIComponent(activeGoalId)}/evidence`,
      );
      setPreview(evidence);
      setNotice("Draft saved; preview uses current snapshot evidence.");
    } catch (reason) {
      setError(message(reason));
    } finally {
      setBusy(false);
    }
  };
  const publish = () => {
    const olderDraft = !!state?.draft && !!state.published && state.draft.revision < state.published.revision;
    if (!window.confirm(olderDraft ? "This draft predates the published revision. Publishing may replace newer goal wording and rules. Publish this older draft?" : "Publish this goal revision to the live dashboard?")) return;
    perform(
      async () => {
        await saveDraft();
        return apiRequest<AdminState>("/api/admin/goals/publish", { method: "POST" });
      },
      "Revision published. Goal dashboards now use it.",
    );
  };

  return (
    <>
      <PageHeader
        eyebrow="Local administration"
        title="Goal Administration"
        description="Draft, validate, preview, and publish versioned Authorizer goals. Published history is never overwritten."
      />
      <div className="admin-warning"><strong>Local demo only.</strong> Authentication must be added before exposing these controls beyond 127.0.0.1.</div>
      {error && <div className="admin-message admin-error" role="alert">{error}</div>}
      {notice && <div className="admin-message admin-success" role="status">{notice}</div>}
      {!state.draft || !working ? (
        <section className="panel admin-empty">
          <h2>Published revision {state.published?.revision ?? "—"}</h2>
          <p>Create a draft to change goal wording, add or retire goals, and configure verified evaluation rules.</p>
          <button className="admin-primary" type="button" disabled={busy} onClick={createDraft}>Create draft</button>
        </section>
      ) : (
        <div className="admin-layout">
          <section className="panel admin-sidebar-panel">
            <div className="admin-revision-label">Draft revision {state.draft.revision}</div>
            {state.published && state.draft.revision < state.published.revision && <p role="note">This draft predates published revision {state.published.revision}. Review newer goal wording before publishing.</p>}
            <label>School<select value={schoolKey} onChange={(event) => { setSchoolKey(event.target.value); setGoalId(""); setPreview(null); }}>{working.schools.map((item) => <option key={item.goal_school_key} value={item.goal_school_key}>{item.name}</option>)}</select></label>
            <div className="admin-kind-tabs">
              <button className={kind === "authorizer" ? "active" : ""} type="button" onClick={() => { setKind("authorizer"); setGoalId(""); setPreview(null); }}>Authorizer</button>
            </div>
            <div className="admin-goal-list">
              {goals.map((goal) => <button className={goal.id === activeGoalId ? "active" : ""} type="button" key={goal.id} onClick={() => { setGoalId(goal.id); setPreview(null); }}><span>Goal {goal.ordinal}</span>{goal.title}</button>)}
            </div>
            <button className="admin-secondary" type="button" onClick={() => addGoal(working, schoolKey, kind, mutate, setGoalId)}><CirclePlus size={16} /> Add {kind} goal</button>
          </section>
          <section className="panel admin-editor">
            {school && selectedGoal ? (
              <>
                <div className="admin-editor-heading"><div><span>{selectedGoal.id}</span><h2>Edit goal</h2></div><button className="admin-danger" type="button" onClick={() => retireGoal(activeGoalId, schoolKey, kind, mutate)}><Trash2 size={16} /> Retire</button></div>
                <label>Contract/context heading<input value={school.contract_heading} onChange={(event) => mutate((draft) => { const target = draft.schools.find((item) => item.goal_school_key === schoolKey); if (target) target.contract_heading = event.target.value; })} /></label>
                <div className="admin-field-row"><label>Order<input type="number" min="1" value={selectedGoal.ordinal} onChange={(event) => updateGoal(activeGoalId, schoolKey, kind, mutate, { ordinal: Number(event.target.value) })} /></label><label>Title<input value={selectedGoal.title} onChange={(event) => updateGoal(activeGoalId, schoolKey, kind, mutate, { title: event.target.value })} /></label></div>
                <label>Source wording<textarea rows={6} value={selectedGoal.description} onChange={(event) => updateGoal(activeGoalId, schoolKey, kind, mutate, { description: event.target.value })} /></label>
                <RuleEditor rule={selectedRule} goalId={activeGoalId} options={state.options} mutate={mutate} />
                {preview && <PreviewCard preview={preview} />}
              </>
            ) : <p>Select or add a goal.</p>}
          </section>
          <aside className="panel admin-actions-panel">
            <h2>Revision controls</h2>
            <label>Change note<textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} placeholder="Why are these goals changing?" /></label>
            <button className="admin-secondary" type="button" disabled={busy} onClick={save}><Save size={16} /> Save draft</button>
            <button className="admin-secondary" type="button" disabled={busy || !selectedGoal} onClick={saveAndPreview}><Eye size={16} /> Save & preview</button>
            <button className="admin-primary" type="button" disabled={busy} onClick={publish}><Send size={16} /> Publish revision</button>
            <RevisionHistory state={state} busy={busy} perform={perform} />
          </aside>
        </div>
      )}
    </>
  );
}

function RuleEditor({ rule, goalId, options, mutate }: { rule: GoalRule | null; goalId: string; options: AdminOptions; mutate: (action: (draft: GoalMetadata) => void) => void }) {
  const setRule = (next: GoalRule | null) => mutate((draft) => { draft.rules = draft.rules.filter((item) => item.goal_id !== goalId); if (next) draft.rules.push(next); });
  if (!rule) return <section className="admin-rule"><div className="admin-section-heading"><div><span>Evaluation</span><h2>Draft rule not configured</h2></div><button className="admin-secondary" type="button" onClick={() => setRule(defaultRule(goalId, options))}>Add rule</button></div><p>This draft has no editor rule. Published aggregate mappings may still evaluate the goal. <a href="/authorizer-goals/">View current Authorizer Goals results</a>.</p></section>;
  const update = (patch: Partial<GoalRule>) => setRule({ ...rule, ...patch });
  return <section className="admin-rule"><div className="admin-section-heading"><div><span>Evaluation</span><h2>Verified rule</h2></div><button className="admin-danger" type="button" onClick={() => setRule(null)}>Remove rule</button></div>
    <div className="admin-field-row"><label>Official grain<select value={rule.evaluation_grain} onChange={(event) => update({ evaluation_grain: event.target.value as GoalRule["evaluation_grain"] })}>{options.grains.map((value) => <option key={value}>{value}</option>)}</select></label><label>Combination<select value={rule.combination} onChange={(event) => update({ combination: event.target.value as GoalRule["combination"] })}><option value="all">All conditions</option><option value="any">Any condition</option></select></label></div>
    <label>Status label<input value={rule.status_label} onChange={(event) => update({ status_label: event.target.value })} /></label>
    <div className="admin-components">{rule.components.map((component, index) => <ComponentEditor key={`${component.id}-${index}`} component={component} options={options} onChange={(next) => update({ components: rule.components.map((item, itemIndex) => itemIndex === index ? next : item) })} onRemove={rule.components.length > 1 ? () => update({ components: rule.components.filter((_, itemIndex) => itemIndex !== index) }) : undefined} />)}</div>
    <button className="admin-secondary" type="button" onClick={() => update({ components: [...rule.components, defaultComponent(options, rule.components.length + 1)] })}><CirclePlus size={16} /> Add condition</button>
  </section>;
}

function ComponentEditor({ component, options, onChange, onRemove }: { component: GoalComponent; options: AdminOptions; onChange: (value: GoalComponent) => void; onRemove?: () => void }) {
  const metrics = options.metrics.filter((item) => item.domain === component.domain);
  const patch = (value: Partial<GoalComponent>) => onChange({ ...component, ...value });
  return <div className="admin-component"><div className="admin-component-heading"><strong>{component.id.replaceAll("_", " ")}</strong>{onRemove && <button type="button" onClick={onRemove} aria-label="Remove condition"><Trash2 size={15} /></button>}</div>
    <div className="admin-field-row"><label>Domain<select value={component.domain} onChange={(event) => { const domain = event.target.value as GoalComponent["domain"]; const first = options.metrics.find((item) => item.domain === domain)!; patch({ domain, metric: first.value, unit: first.unit, assessment: domain === "assessment" ? options.assessments[0] ?? null : null, subject: domain === "assessment" ? options.subjects[0] ?? null : null, grade: domain === "assessment" ? "all" : null, cohort_length: domain === "graduation" ? 4 : null }); }}><option value="assessment">Assessment</option><option value="attendance">Attendance</option><option value="graduation">Graduation</option></select></label><label>Metric<select value={component.metric} onChange={(event) => { const metric = metrics.find((item) => item.value === event.target.value)!; patch({ metric: metric.value, unit: metric.unit }); }}>{metrics.map((item) => <option value={item.value} key={item.value}>{item.label}</option>)}</select></label></div>
    <div className="admin-target-row"><label>Operator<select value={component.operator} onChange={(event) => patch({ operator: event.target.value as GoalComponent["operator"] })}>{options.operators.map((value) => <option value={value} key={value}>{operatorLabels[value]}</option>)}</select></label><label>Target<input type="number" step="0.01" value={component.target} onChange={(event) => patch({ target: Number(event.target.value) })} /></label><label>Unit<select value={component.unit} onChange={(event) => patch({ unit: event.target.value as GoalComponent["unit"] })}><option value="percent">Percent</option><option value="count">Count</option></select></label></div>
    {component.domain === "assessment" && <div className="admin-field-row admin-three"><label>Assessment<select value={component.assessment ?? ""} onChange={(event) => patch({ assessment: event.target.value })}>{options.assessments.map((value) => <option key={value}>{value}</option>)}</select></label><label>Subject<select value={component.subject ?? ""} onChange={(event) => patch({ subject: event.target.value })}>{options.subjects.map((value) => <option key={value}>{value}</option>)}</select></label><label>Grade<select value={component.grade ?? ""} onChange={(event) => patch({ grade: event.target.value })}>{options.grades.map((value) => <option key={value}>{value}</option>)}</select></label></div>}
    {component.domain === "graduation" && <label>Cohort length<input type="number" min="4" max="6" value={component.cohort_length ?? 4} onChange={(event) => patch({ cohort_length: Number(event.target.value) })} /></label>}
    <label>Student group<select value={component.group} onChange={(event) => patch({ group: event.target.value })}>{options.groups.map((item) => <option value={item.value} key={item.value}>{item.label}</option>)}</select></label>
  </div>;
}

function PreviewCard({ preview }: { preview: GoalEvidenceResponse }) {
  return <section className="admin-preview"><div><span>Draft preview</span><strong className={`preview-${preview.status}`}>{preview.status_label}</strong></div><p>{preview.status_reason}</p>{preview.components.map((component) => <div className="admin-preview-row" key={component.id}><span>{component.label}</span><strong>{component.official_result.value ?? "Unavailable"}</strong><small>{component.operator_label} {component.target} {component.unit}</small></div>)}</section>;
}

function RevisionHistory({ state, busy, perform }: { state: AdminState; busy: boolean; perform: (action: () => Promise<AdminState>, success: string) => Promise<void> }) {
  return <div className="admin-history"><h3><History size={16} /> Revision history</h3>{state.history.filter((item) => item.status !== "draft").map((item) => <div key={item.revision}><span><strong>Revision {item.revision}</strong><small>{item.status}{item.note ? ` · ${item.note}` : ""}</small></span>{item.status !== "published" && <button type="button" disabled={busy} onClick={() => { if (window.confirm(`Restore revision ${item.revision} as a new published revision?`)) perform(() => apiRequest<AdminState>(`/api/admin/goals/rollback/${item.revision}`, { method: "POST" }), `Revision ${item.revision} restored.`); }}>Restore</button>}</div>)}</div>;
}

function addGoal(metadata: GoalMetadata, schoolKey: string, kind: GoalKind, mutate: (action: (draft: GoalMetadata) => void) => void, select: (id: string) => void) {
  const school = metadata.schools.find((item) => item.goal_school_key === schoolKey);
  if (!school) return;
  const field = kind === "authorizer" ? "authorizer_goals" : "micip_goals";
  const ordinal = Math.max(0, ...school[field].map((goal) => goal.ordinal)) + 1;
  const id = `${schoolKey}:${kind}:custom-${crypto.randomUUID().slice(0, 8)}`;
  mutate((draft) => { draft.schools.find((item) => item.goal_school_key === schoolKey)![field].push({ id, ordinal, title: "New goal", description: "Enter the official source wording." }); });
  select(id);
}

function updateGoal(id: string, schoolKey: string, kind: GoalKind, mutate: (action: (draft: GoalMetadata) => void) => void, patch: Partial<GoalSourceItem>) {
  mutate((draft) => { const school = draft.schools.find((item) => item.goal_school_key === schoolKey); const goals = school?.[kind === "authorizer" ? "authorizer_goals" : "micip_goals"]; const goal = goals?.find((item) => item.id === id); if (goal) Object.assign(goal, patch); });
}

function retireGoal(id: string, schoolKey: string, kind: GoalKind, mutate: (action: (draft: GoalMetadata) => void) => void) {
  if (!window.confirm("Retire this goal from the new revision? Published history will retain it.")) return;
  mutate((draft) => { const school = draft.schools.find((item) => item.goal_school_key === schoolKey); const field = kind === "authorizer" ? "authorizer_goals" : "micip_goals"; if (school) school[field] = school[field].filter((item) => item.id !== id); draft.rules = draft.rules.filter((rule) => rule.goal_id !== id); });
}

function defaultRule(goalId: string, options: AdminOptions): GoalRule {
  return { goal_id: goalId, evaluation_grain: "district", combination: "all", status_label: "Current result vs final target · selected reporting year", components: [defaultComponent(options, 1)] };
}

function defaultComponent(options: AdminOptions, number: number): GoalComponent {
  return { id: `condition_${number}`, domain: "assessment", metric: "percent_proficient", operator: "gte", target: 0, unit: "percent", assessment: options.assessments[0] ?? "M-STEP", subject: options.subjects[0] ?? "Math", grade: options.grades.includes("all") ? "all" : options.grades[0] ?? "all", group: options.groups.find((item) => item.value === "all_students")?.value ?? options.groups[0]?.value ?? "all_students", cohort_length: null };
}

function message(reason: unknown): string {
  return reason instanceof Error ? reason.message : "Goal administration request failed.";
}
