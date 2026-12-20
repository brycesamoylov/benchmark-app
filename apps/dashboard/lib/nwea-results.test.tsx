import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ResultValue, ResultsView } from "@/components/screens/nwea-results-screen";
import { formatResult, getBuildings, getPopulations, resultMetrics, resultSample } from "./nwea-results";
import type { AggregateMetric, ResultsContext, ResultsDashboard } from "./nwea-results";

const metric: AggregateMetric = { district_name: "Synthetic North", school_name: null, level: "district", term: "Spring 2025-2026", school_year: "2025-2026", season: "Spring", subject: "Language Arts", population: "3+ year district cohort", metric: "average_test_percentile", value: 48, n: 213, numerator: null, denominator: null, target_source: null, notes: null, status: "available", suppressed_below_n: null };
const definition = resultMetrics[0];
const dashboard: ResultsDashboard = { selection: { district: "Synthetic North", building: "", school_year: "2025-2026", season: "Spring", subject: "Language Arts", population: "3+ year district cohort" }, metrics: { average_test_percentile: metric }, breakdown: [], comparison: [], trend: [], last_updated: null };

describe("NWEA calculator result presentation", () => {
  it.each(["Fall", "Winter", "Spring"])("shows optional contract achievement margins in %s", (season: string) => {
    const definition = resultMetrics.find(item => item.id === "average_contract_achievement_margin")!;
    const margin = { ...metric, season, metric: definition.id, value: 2.14 };
    expect(definition.category).toBe("achievement");
    expect(formatResult(margin, definition)).toBe("+2.14 RIT");
    expect(formatResult({ ...margin, value: 0 }, definition)).toBe("0.00 RIT");
    expect(formatResult({ ...margin, value: -1.37 }, definition)).toBe("-1.37 RIT");
    expect(formatResult({ ...margin, status: "no_data", value: null }, definition)).toBe("No data available");
    expect(formatResult(undefined, definition)).toBe("No data available");
    expect(renderToStaticMarkup(<ResultsView data={dashboard} />)).not.toContain(definition.label);
    const html = renderToStaticMarkup(<ResultsView data={{ ...dashboard, selection: { ...dashboard.selection, season }, metrics: { ...dashboard.metrics, [definition.id]: margin } }} />);
    expect(html).toContain(definition.label);
    expect(html).toContain("+2.14 RIT");
    expect(html).toContain("n = 213");
    const suppressed = renderToStaticMarkup(<ResultValue definition={definition} metric={{ ...margin, status: "suppressed_small_group", value: null, n: null }} />);
    expect(suppressed).toContain("Suppressed — small group");
    expect(suppressed).not.toContain("n =");
    expect(suppressed).not.toContain("2.14");
  });
  it("shows optional growth margins with signed RIT units and keeps unavailable states", () => {
    const marginDefinition = resultMetrics.find(item => item.id === "average_growth_margin")!;
    const margin = { ...metric, metric: "falltospring_average_growth_margin", value: 1.24 };
    expect(formatResult(margin, marginDefinition)).toBe("+1.24 RIT");
    expect(formatResult({ ...margin, value: 0 }, marginDefinition)).toBe("0.00 RIT");
    expect(formatResult({ ...margin, value: -0.72 }, marginDefinition)).toBe("-0.72 RIT");
    expect(formatResult(undefined, marginDefinition)).toBe("No data available");
    expect(formatResult({ ...margin, value: null, status: "no_data" }, marginDefinition)).toBe("No data available");
    expect(renderToStaticMarkup(<ResultsView data={dashboard} />)).not.toContain("Average Growth Margin");
    const html = renderToStaticMarkup(<ResultsView data={{ ...dashboard, metrics: { ...dashboard.metrics, average_growth_margin: margin } }} />);
    expect(html).toContain("Average Growth Margin");
    expect(html).toContain("+1.24 RIT");
    expect(html).toContain("n = 213");
    const suppressedHtml = renderToStaticMarkup(<ResultValue definition={marginDefinition} metric={{ ...margin, status: "suppressed_small_group", n: 5 }} />);
    expect(suppressedHtml).toContain("Suppressed — small group");
    expect(suppressedHtml).not.toContain("1.24");
    expect(suppressedHtml).not.toContain("n =");
  });
  it("distinguishes actual zero, missing data, and suppression", () => {
    expect(formatResult({ ...metric, value: 0 }, definition)).toBe("0");
    expect(formatResult({ ...metric, status: "no_data", value: null }, definition)).toBe("No data available");
    expect(formatResult(undefined, definition)).toBe("No data available");
    const suppressed = { ...metric, status: "suppressed_small_group" as const, value: 99, n: 5, numerator: 2, denominator: 5 };
    const html = renderToStaticMarkup(<ResultValue metric={suppressed} definition={definition} />);
    expect(html).toContain("Suppressed — small group");
    expect(html).not.toContain("99");
    expect(resultSample(suppressed)).toEqual([]);
  });
  it("formats percentages, CGI, counts, and sample sizes with useful precision", () => {
    const percentage = resultMetrics.find(item => item.id === "percent_meeting_projected_growth")!;
    expect(formatResult({ ...metric, value: 22.535 }, percentage)).toBe("22.5%");
    expect(resultSample({ ...metric, numerator: 48, denominator: 213 })).toEqual(["48 of 213 eligible test records", "n = 213"]);
    expect(formatResult({ ...metric, value: -0.3245 }, resultMetrics.find(item => item.format === "cgi")!)).toBe("-0.32");
  });
  it("hides unconfigured contract cards and makes Fall growth absence explicit", () => {
    const html = renderToStaticMarkup(<ResultsView data={{ ...dashboard, selection: { ...dashboard.selection, season: "Fall" } }} />);
    expect(html).not.toContain("Students Meeting Contract RIT Target");
    expect(html).toContain("Current-year growth data is not yet available for the Fall testing window.");
    expect(html).toContain("n = 213");
    expect(html).not.toContain("<h3>Students Meeting Projected Growth</h3>");
  });
  it("labels contract targets without calling them national norms or proficiency", () => {
    const html = renderToStaticMarkup(<ResultsView data={{ ...dashboard, metrics: { ...dashboard.metrics, percent_meeting_contract_rit_target: { ...metric, metric: "percent_meeting_contract_rit_target", target_source: "charter_contract" } } }} />);
    expect(html).toContain("Charter contract target");
    expect(html).not.toContain("current NWEA national norm");
  });
  it("never substitutes another population and scopes buildings to the district", () => {
    const context: ResultsContext = { can_manage: true, districts: [], years: [], history: [], dimensions: [{ district: "Synthetic North", building: "North Building", school_year: "2025-2026", season: "Spring", population: "All tested students", subject: "Language Arts" }, { district: "Synthetic South", building: "South Building", school_year: "2025-2026", season: "Spring", population: "All tested students", subject: "Language Arts" }] };
    expect(getBuildings(context, "Synthetic North")).toEqual(["North Building"]);
    expect(getPopulations(context, "Synthetic North")).toContain("3+ year district cohort");
    const html = renderToStaticMarkup(<ResultsView data={{ ...dashboard, metrics: {} }} />);
    expect(html).toContain("No data available for this population and testing window.");
    expect(html).not.toContain("48");
  });
});
