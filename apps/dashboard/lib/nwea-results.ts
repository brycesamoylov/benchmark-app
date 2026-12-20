export type AggregateMetric = {
  district_name: string; school_name: string | null; level: "district" | "building";
  term: string; school_year: string; season: string; subject: string; population: string;
  metric: string; value: number | null; n: number | null; numerator: number | null;
  denominator: number | null; target_source: string | null; notes: string | null;
  status: "available" | "no_data" | "suppressed_small_group"; suppressed_below_n: number | null;
};
export type MetricMap = Record<string, AggregateMetric>;
export type ResultDimension = { district: string; building: string | null; school_year: string; season: string; population: string; subject: string };
export type ImportHistory = { id: string; imported_at: string; filename: string; schema_version: string; export_type: string; school_year: string; season: string; affected_districts: string[]; record_count: number; checksum: string; can_remove?: boolean };
export type ResultsContext = { can_manage: boolean; districts: string[]; portfolio_districts?: string[] | null; district_display_names?: Record<string, string>; years: string[]; dimensions: ResultDimension[]; history: ImportHistory[] };
export type ResultsDashboard = {
  selection: { district: string; building: string; school_year: string; season: string; population: string; subject: string };
  metrics: MetricMap; breakdown: Array<{ building: string; metrics: MetricMap }>;
  comparison: Array<{ population: string; metrics: MetricMap }>;
  trend: Array<{ school_year: string; season: string; label: string; metrics: MetricMap }>;
  last_updated: string | null;
};
export type ImportPreview = { schema_version: string; export_type: string; school_year: string; season: string; term: string; affected_districts: string[]; record_count: number; records_replaced: number; checksum: string; confirmation_token: string; privacy_verified: boolean; minimum_n: number; scope_description: string };

export type MetricDefinition = { id: string; label: string; category: "achievement" | "growth"; format: "number" | "percent" | "cgi" | "growth_margin" | "rit_margin"; description: string; prominent?: boolean; sourceFields?: Partial<Record<string, string[]>> };
export const resultMetrics: MetricDefinition[] = [
  { id: "average_test_percentile", label: "Average Achievement Percentile", category: "achievement", format: "number", description: "Average NWEA TestPercentile for the selected population." },
  { id: "median_test_percentile", label: "Median Achievement Percentile", category: "achievement", format: "number", description: "Median NWEA TestPercentile for the selected population." },
  { id: "average_rit", label: "Average RIT Score", category: "achievement", format: "number", description: "Average RIT score reported by the local calculator." },
  { id: "median_rit", label: "Median RIT Score", category: "achievement", format: "number", description: "Median RIT score reported by the local calculator." },
  { id: "percent_at_or_above_50th_percentile", label: "Students At or Above 50th Percentile", category: "achievement", format: "percent", description: "Percentage of eligible students with an NWEA TestPercentile of at least 50. This is not state proficiency." },
  { id: "percent_meeting_contract_rit_target", label: "Students Meeting Contract RIT Target", category: "achievement", format: "percent", description: "Compares student RIT scores to the grade-level target configured from the school's charter/authorizer goal." },
  { id: "average_contract_achievement_margin", label: "Average Contract Achievement Margin", category: "achievement", format: "rit_margin", description: "Average student RIT score compared with each student’s applicable grade-level NWEA achievement target. Positive values are above target on average, 0 means the group met target on average, and negative values are below target on average." },
  { id: "percent_meeting_nwea_2025_achievement_norm", label: "Students Meeting 2025 NWEA Achievement Norms", category: "achievement", format: "percent", description: "Percentage with RIT at or above the 2025 NWEA student achievement mean for their grade and testing season. Language Arts uses Reading tests only; Mathematics uses math tests. These national norms are separate from contract schedules and college-readiness targets." },
  { id: "percent_meeting_nwea_2025_language_usage_norm", label: "Language Usage — Meeting 2025 NWEA Norms", category: "achievement", format: "percent", description: "Language Usage tests compared with the separate 2025 NWEA student Language Usage achievement mean for their grade and testing season. Additional context; not substituted for Reading." },
  { id: "median_conditional_growth_percentile", label: "Median Growth Percentile", category: "growth", format: "number", prominent: true, description: "Median NWEA conditional growth percentile for the reported growth interval." },
  { id: "percent_meeting_projected_growth", label: "Students Meeting Projected Growth", category: "growth", format: "percent", prominent: true, description: "Percentage of eligible students meeting their individual projected growth target." },
  { id: "average_conditional_growth_percentile", label: "Average Growth Percentile", category: "growth", format: "number", description: "Average NWEA conditional growth percentile for the reported growth interval." },
  { id: "average_observed_growth", label: "Average Observed RIT Growth", category: "growth", format: "number", description: "Average observed change in RIT scores over the reported growth interval." },
  { id: "average_growth_margin", label: "Average Growth Margin", category: "growth", format: "growth_margin", description: "Average observed growth minus projected growth. A value of 0 means the group met its NWEA projected growth on average. Positive values exceeded projected growth; negative values fell short.", sourceFields: { Spring: ["FallToSpringObservedGrowth", "FallToSpringProjectedGrowth"], Winter: ["FallToWinterObservedGrowth", "FallToWinterProjectedGrowth"] } },
  { id: "average_conditional_growth_index", label: "Average Conditional Growth Index", category: "growth", format: "cgi", description: "Average conditional growth index reported by the local calculator." },
];
export const trendMetrics = resultMetrics.filter(item => ["median_conditional_growth_percentile", "percent_meeting_projected_growth", "average_test_percentile", "percent_at_or_above_50th_percentile"].includes(item.id));
export const comparisonMetrics = ["median_conditional_growth_percentile", "percent_meeting_projected_growth", "average_test_percentile"].map(id => resultMetrics.find(item => item.id === id)!);

export function formatResult(metric: AggregateMetric | undefined, definition: MetricDefinition): string {
  if (metric?.status === "suppressed_small_group") return "Suppressed — small group";
  if (!metric || metric.status !== "available" || metric.value === null) return "No data available";
  if ((definition.format === "growth_margin" || definition.format === "rit_margin")) return `${metric.value > 0 ? "+" : ""}${metric.value.toFixed(2)} RIT`;
  const value = metric.value.toLocaleString("en-US", { minimumFractionDigits: definition.format === "percent" ? 1 : definition.format === "cgi" ? 2 : 0, maximumFractionDigits: definition.format === "cgi" ? 2 : 1 });
  return value + (definition.format === "percent" ? "%" : "");
}
export function resultSample(metric?: AggregateMetric): string[] {
  if (!metric || metric.status === "suppressed_small_group") return [];
  const lines: string[] = [];
  if (metric.status === "available" && metric.numerator !== null && metric.denominator !== null) lines.push(`${metric.numerator.toLocaleString()} of ${metric.denominator.toLocaleString()} eligible test records`);
  if (metric.n !== null) lines.push(`n = ${metric.n.toLocaleString()}`);
  return lines;
}

export function visibleDistricts(context: ResultsContext, includeOther = false): string[] {
  return includeOther ? context.districts : context.portfolio_districts ?? context.districts;
}
export function districtLabel(context: ResultsContext, district: string): string {
  return context.district_display_names?.[district] ?? district;
}

export function getBuildings(context: ResultsContext, district: string): string[] {
  return [...new Set(context.dimensions.filter(item => item.district === district && item.building !== null).map(item => item.building as string))].sort();
}
export function getSeasons(context: ResultsContext, year: string): string[] {
  return ["Spring", "Winter", "Fall"].filter(season => context.dimensions.some(item => item.school_year === year && item.season === season));
}
export function getPopulations(context: ResultsContext, district: string): string[] {
  return [...new Set(["3+ year district cohort", "All tested students", ...context.dimensions.filter(item => item.district === district).map(item => item.population)])];
}

export async function uploadResults(path: string, raw: string): Promise<ImportPreview> {
  const base = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";
  const response = await fetch(`${base}/api/nwea-results/${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: raw });
  const payload = await response.json();
  if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "The aggregate JSON could not be imported.");
  return payload;
}

export async function removeResultsImport(id: string): Promise<void> {
  const base = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";
  const response = await fetch(`${base}/api/nwea-results/imports/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (!response.ok) {
    const payload = await response.json();
    throw new Error(typeof payload.detail === "string" ? payload.detail : "The import could not be removed.");
  }
}
