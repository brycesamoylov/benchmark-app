export type AssessmentMetric = { assessment: string; subject: string; grade: string };
export type AssessmentValue = { numeric: number | null; display: string; status: string; count: number | null; source_kind: string | null; source_filename: string | null; availability_kind?: string; explanation?: string };
export type AssessmentRow = { school_id: string; school_name: string; district_code: string; values: Record<string, AssessmentValue>; change: number | null; latest_year_change: number | null; full_period_change: number | null };
export type AssessmentComparison = {
  selection: AssessmentMetric & { start_year: string; end_year: string };
  available_years: string[]; years: string[]; rows: AssessmentRow[]; warnings?: string[];
  summary: null | {
    portfolio_averages: Record<string, { value: number | null; reported_schools: number; total_schools: number }>;
    improving: number; declining: number; unchanged: number; paired_schools: number; average_endpoint_change: number | null;
    comparable_trend: { schools: number; values: Record<string, number | null> };
  };
};
export const assessmentKey = (metric: AssessmentMetric) => `${metric.assessment}|${metric.subject}|${metric.grade}`;
export const assessmentPercent = (value: number | null | undefined) => value == null ? "—" : `${value.toFixed(1)}%`;
export const assessmentPoints = (value: number | null | undefined) => value == null ? "—" : `${value > 0 ? "+" : ""}${value.toFixed(1)} pp`;

export function assessmentTakeaway(data: AssessmentComparison) {
  const { selection: s, summary } = data;
  const name = `${s.assessment} ${s.subject}`;
  if (data.years.length < 2) return `${name} has one year of results (${s.end_year}). A trend comparison needs another year.`;
  if (!summary?.paired_schools || summary.average_endpoint_change == null) return `No schools have numeric ${name} results in both ${s.start_year} and ${s.end_year}.`;
  const change = summary.average_endpoint_change;
  return `${name} ${change === 0 ? "was unchanged on average" : `${change > 0 ? "increased" : "declined"} an average of ${Math.abs(change).toFixed(1)} percentage points`} from ${s.start_year} to ${s.end_year} among ${summary.paired_schools} comparable ${summary.paired_schools === 1 ? "academy" : "academies"}.`;
}

export function sortAssessmentRows(rows: AssessmentRow[], column: string, direction: "asc" | "desc") {
  return [...rows].sort((a, b) => {
    if (column === "school") return (direction === "asc" ? 1 : -1) * a.school_name.localeCompare(b.school_name);
    const value = (row: AssessmentRow) => column === "latest" ? row.latest_year_change : column === "full" ? row.full_period_change : row.values[column]?.numeric ?? null;
    const av = value(a); const bv = value(b);
    if (av == null || bv == null) return av == null && bv == null ? a.school_name.localeCompare(b.school_name) : av == null ? 1 : -1;
    return (direction === "asc" ? av - bv : bv - av) || a.school_name.localeCompare(b.school_name);
  });
}
