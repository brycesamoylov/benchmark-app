import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { nweaNumeric, nweaTrendPeriods, populationParts } from "./nwea-trends";
import { NWEATrendValue } from "@/components/nwea-assessment-trends";
import { resultMetrics } from "./nwea-results";
import type { AggregateMetric, ResultsDashboard } from "./nwea-results";
describe("NWEA assessment trends", () => {
  it("preserves the exact cohort and grade context", () => {
    expect(populationParts("3+ year district cohort | grades 2-8")).toEqual({ cohort: "3+ year district cohort", grade: "2-8" });
  });
  it("keeps growth intervals separate but allows achievement across windows", () => {
    const data = { selection: { season: "Spring" }, trend: [{ season: "Spring" }, { season: "Winter" }, { season: "Fall" }] } as ResultsDashboard;
    expect(nweaTrendPeriods(data, "median_conditional_growth_percentile")).toHaveLength(1);
    expect(nweaTrendPeriods(data, "average_test_percentile")).toHaveLength(3);
  });
  it("preserves zero and excludes suppressed and no-data values", () => {
    expect(nweaNumeric({ status: "available", value: 0 } as AggregateMetric)).toBe(0);
    expect(nweaNumeric({ status: "suppressed_small_group", value: 50 } as AggregateMetric)).toBeNull();
    expect(nweaNumeric({ status: "no_data", value: 0 } as AggregateMetric)).toBeNull();
  });
  it("never exposes suppressed sample sizes and explains missing metrics", () => {
    const definition = resultMetrics.find(m => m.id === "average_growth_margin")!;
    const suppressed = renderToStaticMarkup(<NWEATrendValue definition={definition} metric={{ status: "suppressed_small_group", value: null, n: 9 } as AggregateMetric} />);
    expect(suppressed).toContain("Suppressed"); expect(suppressed).not.toContain("n = 9");
    expect(renderToStaticMarkup(<NWEATrendValue definition={definition} />)).toContain("Another population is not substituted");
  });
});
