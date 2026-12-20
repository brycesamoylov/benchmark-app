export type ValueMetric = {
  value: number | null;
  status: "reported" | "suppressed" | "unavailable" | "bounded";
  source_marker: string | null;
  explanation?: string;
  calculation_label?: string;
  schools_included?: number;
  schools_suppressed_or_unavailable?: number;
  buildings_included?: number;
  buildings_suppressed_or_unavailable?: number;
};

export type NWEASeason = "fall" | "winter" | "spring";
export type NWEASubject = "ela" | "math";
export type NWEAMetric =
  | "median_growth"
  | "percent_meeting_growth"
  | "average_achievement_percentile";

export type NWEASchoolOption = {
  id: string;
  name: string;
  school_code: string;
  district_id?: string;
  district_name?: string;
  current: boolean;
  active: boolean;
  abbreviation?: string | null;
  grade_levels?: string[];
};

export type NWEAValues = Record<NWEAMetric, number | null>;
export type NWEAChanges = Record<
  NWEAMetric,
  { before: number | null; after: number | null; delta: number | null }
>;

export type NWEARecord = NWEAValues & {
  id: string;
  school_id: string;
  school_name: string;
  school_code: string;
  current: boolean;
  year: number;
  season: NWEASeason;
  period_label: string;
  subject: NWEASubject;
  import_batch_id: string | null;
  updated_at: string;
};

export type NWEAContext = { can_manage: boolean; schools: NWEASchoolOption[] };

export type NWEABoardReport = {
  school: NWEASchoolOption;
  abbreviation: string;
  grades: string | null;
  grades_source: string;
  season: NWEASeason;
  season_label: string;
  years: number[];
  year_label: string;
  available_years: number[];
  complete_years: number[];
  subjects: NWEASubject[];
  metrics: Array<{ key: NWEAMetric; label: string; name: string; definition: string }>;
  charts: Array<{ subject: NWEASubject; label: string; title: string; series: Array<{ year: number; color: string; values: NWEAValues }> }>;
  warnings: string[];
  incomplete_summary: string;
  testing_note: string;
  scale_note: string;
  source_note: string;
  filename: string;
  can_export: boolean;
};

export type NWEAOverview = {
  selection: { year: number; season: NWEASeason; subject: NWEASubject; period_label: string };
  available: {
    years: number[];
    seasons: Array<{ value: NWEASeason; label: string }>;
    subjects: NWEASubject[];
  };
  kpis: Array<{
    metric: NWEAMetric;
    label: string;
    value: number | null;
    prior_value: number | null;
    change: number | null;
    schools_included: number;
    calculation_label: string;
  }>;
  schools: Array<NWEAValues & {
    school_id: string;
    school_name: string;
    school_code: string;
    current: boolean;
    previous: NWEAValues | null;
    changes: NWEAChanges;
  }>;
  scatterplot: Array<{
    school_id: string;
    school_name: string;
    x: number | null;
    y: number | null;
    percent_meeting_growth: number | null;
  }>;
  last_updated: string | null;
  methodology: Record<"source" | "aggregation" | "period" | "missing", string>;
};

export type NWEASchoolHistory = {
  school: NWEASchoolOption | null;
  school_options: NWEASchoolOption[];
  history: NWEARecord[];
  last_updated?: string | null;
};

export type NWEATrends = {
  metric: NWEAMetric;
  subject: NWEASubject;
  season: NWEASeason;
  period_label: string;
  series: Array<{
    school_id: string;
    school_name: string;
    points: Array<{ year: number; value: number | null }>;
  }>;
  change_rows: Array<{
    school_id: string;
    school_name: string;
    previous_year: number;
    previous_value: number;
    current_year: number;
    current_value: number;
    change: number | null;
  }>;
  school_options: NWEASchoolOption[];
};

export type NWEAPreview = {
  year: number;
  season: NWEASeason;
  period_label: string;
  rows: Array<{
    key: string;
    row: number;
    acronym: string;
    normalized_acronym: string;
    school_id: string;
    school_name: string;
    subject: NWEASubject;
    status: "new" | "updated" | "unchanged";
    values: NWEAValues;
    previous: NWEAValues | null;
    changes: NWEAChanges;
  }>;
  excluded_rows: Array<{
    key: string;
    row: number;
    acronym: string;
    school_id: string | null;
    school_name: string;
    subject: NWEASubject;
    values: NWEAValues;
  }>;
  errors: Array<{ row: number; subject: NWEASubject | null; field: string; message: string }>;
  unresolved: Array<{
    acronym: string;
    normalized_acronym: string;
    rows: number[];
    subjects: NWEASubject[];
    keys: string[];
  }>;
  counts: Record<"new" | "updated" | "unchanged" | "errors" | "unresolved" | "excluded", number>;
  can_apply: boolean;
  school_options: NWEASchoolOption[];
  district_options: Array<{ id: string; name: string; code: string }>;
};

export type NWEAAdminData = {
  records: NWEARecord[];
  aliases: Array<{
    id: string;
    alias: string;
    normalized_alias: string;
    school_id: string;
    school_name: string;
    updated_at: string;
  }>;
  history: Array<{
    id: string;
    year: number;
    season: NWEASeason;
    period_label: string;
    actor: string;
    records_new: number;
    records_updated: number;
    records_unchanged: number;
    records_linked: number;
    can_remove: boolean;
    removal_block_reason: string | null;
    applied_at: string;
  }>;
  coverage: Array<{
    year: number;
    season: NWEASeason;
    period_label: string;
    schools_with_data: number;
    current_schools_with_data: number;
    current_school_count: number;
  }>;
  school_options: NWEASchoolOption[];
  district_options: Array<{ id: string; name: string; code: string }>;
  available: NWEAOverview["available"];
};

export type SchoolOption = {
  abbreviation?: string | null;
  id: string;
  name: string;
  school_code: string;
  building_codes: string[];
  building_count: number;
  district_name: string;
  district_code: string;
  display_order: number;
};

export type DashboardContext = {
  portfolio: {
    name: string;
    calculation_label: string;
    school_count: number;
    building_count: number;
  };
  year: string;
  years: string[];
  assessment_years?: Record<string, string[]>;
  defaults: { assessment: string; group: string; grade: string; year: string };
  schools: SchoolOption[];
  filters: {
    assessments: string[];
    subjects: string[];
    grades: string[];
    dimensions?: Array<{ assessment: string; subject: string; grade: string }>;
    groups: { code: string; name: string }[];
  };
  source: {
    file_name: string;
    checksum: string;
    imported_at: string | null;
    validation_status: string;
    freshness_label: string;
    historical_data_available: boolean;
  };
  goals: {
    available: boolean;
    source_file: string | null;
    checksum: string | null;
    linked_school_count: number;
    excluded_school_count: number;
    authorizer_goal_count: number;
    context_heading_count?: number;
    supporting_target_count: number;
    micip_goal_count: number;
    rule_version: string | null;
  };
};

export type Methodology = {
  portfolio_calculation: string;
  campus_aggregation: string;
  michigan_comparison: string;
  suppression: string;
  history: string;
};

export type OverviewResponse = {
  context: FilterContext;
  kpis: Array<
    ValueMetric & {
      id: string;
      label: string;
      michigan: ValueMetric;
      delta: number | null;
      unit: string;
    }
  >;
  scatterplot: {
    points: Array<{
      school_id: string;
      school_name: string;
      x: number | null;
      y: number | null;
      x_status: string;
      y_status: string;
    }>;
    state_proficiency: ValueMetric;
    portfolio_need_median: number | null;
  };
  largest_gaps: SchoolPerformanceRow[];
  positive_highlights: SchoolPerformanceRow[];
  schools: SchoolPerformanceRow[];
  methodology: Methodology;
};

export type SchoolPerformanceRow = {
  school_id: string;
  school_name: string;
  district_name: string;
  proficiency: ValueMetric;
  economic_disadvantage: ValueMetric;
  state_delta: number | null;
};

export type FilterContext = {
  assessment: string;
  subject: string;
  grade: string;
  group: string;
  year: string;
};

export type HeatmapCell = ValueMetric & {
  subject: string;
  grade: string;
  michigan: ValueMetric;
  state_delta: number | null;
};

export type SubgroupResult = ValueMetric & {
  group_code: string;
  group_name: string;
  michigan: ValueMetric;
  state_delta: number | null;
};

export type PerformanceResponse = {
  context: FilterContext;
  comparisons: {
    schools: Array<ValueMetric & { school_id: string; school_name: string }>;
    portfolio: ValueMetric;
    michigan: ValueMetric;
  };
  heatmap: HeatmapCell[];
  subgroups: SubgroupResult[];
  suppression: { reported: number; suppressed: number; unavailable: number };
  methodology: Methodology;
};

export type SchoolDetailResponse = {
  school: {
    id: string;
    name: string;
    code: string;
    district_name: string;
    district_code: string;
    building_count: number;
    buildings: Array<{ name: string; code: string }>;
  };
  context: FilterContext;
  metrics: Record<string, ValueMetric>;
  comparison: PerformanceResponse["comparisons"];
  heatmap: HeatmapCell[];
  subgroups: SubgroupResult[];
  methodology: Methodology;
};

export type CompareResponse = {
  context: FilterContext;
  schools: Array<{
    school_id: string;
    school_name: string;
    district_name: string;
    proficiency: ValueMetric;
    attendance: ValueMetric;
    economic_disadvantage: ValueMetric;
    enrollment: ValueMetric;
  }>;
  michigan: ValueMetric;
  ranking_applied: false;
  methodology: Methodology;
};

export type GoalStatus = "met" | "not_met" | "not_evaluated";

export type GoalSourceItem = {
  id: string;
  ordinal: number;
  title: string;
  description: string;
};

export type GoalEvaluationSummary = {
  grain: "district" | "portfolio" | "building";
  combination: "all" | "any";
  status_label: string;
  components: Array<{
    id: string;
    operator: string;
    operator_label: string;
    target: number;
    unit: "percent" | "count";
  }>;
};

export type GoalListItem = GoalSourceItem & {
  display_ordinal?: number;
  status: GoalStatus;
  status_label: string;
  status_reason: string;
  evaluation: GoalEvaluationSummary | null;
  evidence_available: boolean;
  linked_evidence?: {
    coverage: "evaluated" | "partial" | "unavailable" | "context" | "needs_review";
    reason: string; summary?: string; status: GoalStatus | null;
    component_status?: GoalStatus;
    complete_goal?: boolean;
    measures: Array<{ label: string; value: number | null; status: string; period: string;
      source: string; subject: string; population: string; unit: string; target: number | null;
      passed: boolean | null; n: number | null; numerator: number | null; denominator: number | null; explanation?: string }>;
  };
  nwea_evidence?: {
    district: string; school_year: string; season: string; population: string; note: string;
    status: GoalStatus; subject_summary: string;
    components: Array<{ metric: string; label: string; target: number; format: "number" | "percent";
      subject: string; passed: boolean | null; result: import("./nwea-results").AggregateMetric | null }>;
  } | null;
};

export type GoalSchool = {
  id: string;
  portfolio_school_id: string;
  goal_school_key: string;
  name: string;
  contract_heading: string;
  goals: GoalListItem[];
  context_headings?: GoalSourceItem[];
  supporting_targets: GoalSourceItem[];
  status_counts: Record<GoalStatus, number>;
};

export type GoalMethodology = {
  status: string;
  not_evaluated: string;
  grain: string;
  suppression: string;
};

export type GoalsResponse = {
  kind: "authorizer" | "micip";
  year: string;
  schools: GoalSchool[];
  summary: {
    schools: number;
    goals: number;
    context_headings?: number;
    statuses: Record<GoalStatus, number>;
  };
  source: {
    file_name: string;
    checksum: string;
    linked_school_count: number;
    excluded_school_count: number;
    rule_version: string;
  };
  methodology: GoalMethodology;
  data_inventory?: Array<{ source: string; periods: string[] }>;
  evidence_coverage?: Record<string, number> | null;
};

export type GoalEvidenceComponent = {
  id: string;
  label: string;
  domain: string;
  metric: string;
  operator: string;
  operator_label: string;
  target: number;
  unit: "percent" | "count";
  passed: boolean | null;
  official_result: ValueMetric;
  dimensions: {
    assessment: string | null;
    subject: string | null;
    grade: string | null;
    group: string;
    cohort_length: number | null;
    year: string;
  };
  comparisons: {
    district: ValueMetric;
    portfolio: ValueMetric;
    buildings: Array<{
      id: string;
      name: string;
      code: string;
      result: ValueMetric;
    }>;
    michigan: ValueMetric;
  };
};

export type GoalEvidenceResponse = {
  goal: GoalSourceItem & {
    school_id: string;
    school_name: string;
    contract_heading: string;
  };
  status: GoalStatus;
  status_label: string;
  status_reason: string;
  evaluation_grain: string;
  calculation_label: string;
  combination: "all" | "any";
  components: GoalEvidenceComponent[];
  methodology: GoalMethodology;
};
