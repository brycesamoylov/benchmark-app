import type { AggregateMetric, ResultsDashboard } from "./nwea-results";
export function populationParts(value: string) {
  const [cohort, grade = ""] = value.split(" | grades ");
  return { cohort, grade };
}
export function nweaTrendPeriods(data: ResultsDashboard, metric: string) {
  return data.trend.filter(row => !metric.includes("growth") || row.season === data.selection.season);
}
export function nweaNumeric(metric?: AggregateMetric) {
  return metric?.status === "available" ? metric.value : null;
}
