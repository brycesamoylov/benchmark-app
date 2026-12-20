import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { GradeResults, PerformanceResults, PerformanceSummary, sortPerformanceResults } from "./performance-results";
import { SubgroupTable } from "./data-views";
import type { PerformanceResponse } from "@/lib/types";

const reported = (value: number) => ({ value, status: "reported" as const, source_marker: null });
const rows: PerformanceResponse["comparisons"]["schools"] = [
  { school_id: "west", school_name: "West Academy", ...reported(9) },
  { school_id: "alpha", school_name: "Alpha Academy", ...reported(100) },
  { school_id: "zero", school_name: "Zero Academy", ...reported(0) },
  { school_id: "missing", school_name: "Missing Academy", value: null, status: "unavailable", source_marker: null },
  { school_id: "suppressed", school_name: "Suppressed Academy", value: null, status: "suppressed", source_marker: "<5%" },
];
const data: PerformanceResponse = {
  context: { assessment: "M-STEP", subject: "Math", grade: "all", group: "all_students", year: "2024-25" },
  comparisons: { schools: rows, portfolio: { ...reported(36.33), schools_included: 3 }, michigan: reported(40) },
  heatmap: [], subgroups: [], suppression: { reported: 3, suppressed: 1, unavailable: 1 },
  methodology: { portfolio_calculation: "", campus_aggregation: "", michigan_comparison: "", suppression: "", history: "" },
};
describe("Readable Performance results", () => {
  it("sorts numbers and differences, preserving zero and placing unavailable results last", () => {
    for (const column of ["value", "difference"] as const) {
      expect(sortPerformanceResults(rows, column, false, 40).map(row => row.school_id)).toEqual(["zero", "west", "alpha", "missing", "suppressed"]);
      expect(sortPerformanceResults(rows, column, true, 40).map(row => row.school_id)).toEqual(["alpha", "west", "zero", "missing", "suppressed"]);
    }
    expect(sortPerformanceResults(rows, "school", false, 40)[0].school_id).toBe("alpha");
    expect(sortPerformanceResults(rows, "school", true, 40)[0].school_id).toBe("zero");
    expect(sortPerformanceResults(rows, "status", false, 40)[0].status).toBe("reported");
    expect(sortPerformanceResults(rows, "status", true, 40)[0].status).toBe("unavailable");
    expect(rows[0].school_id).toBe("west");
  });
  it("shows exact values, differences and suppression without graph or decorative bars", () => {
    const html = renderToStaticMarkup(<PerformanceResults data={data} />);
    expect(html).toContain("0.0%");
    expect(html).toContain("-40.0 pts");
    expect(html).toContain("&lt;5%");
    expect(html).toContain("Unavailable");
    expect(html).toContain('aria-sort="ascending"');
    expect(html).not.toContain("canvas");
    expect(html).not.toContain("comparison-track");
  });
  it("labels selected averages honestly and makes coverage explicit", () => {
    const html = renderToStaticMarkup(<PerformanceSummary data={data} selected />);
    expect(html).toContain("Selection average");
    expect(html).toContain("1 suppressed · 1 unavailable");
    expect(html).toContain(" / 5");
  });
  it("never calculates a delta from a missing Michigan result", () => {
    const html = renderToStaticMarkup(<PerformanceResults data={{ ...data, comparisons: { ...data.comparisons, michigan: { value: null, status: "suppressed", source_marker: "*" } } }} />);
    expect(html).not.toContain("-40.0 pts");
    expect(html).toContain("No comparison");
  });
  it("keeps subject/grade choices when navigating from a student group", () => {
    const html = renderToStaticMarkup(<SubgroupTable context={data.context} rows={[{ group_code: "example", group_name: "Synthetic group", ...reported(0), michigan: reported(40), state_delta: -40 }]} />);
    expect(html).toContain("assessment=M-STEP");
    expect(html).toContain("subject=Math");
    expect(html).toContain("grade=all");
    expect(renderToStaticMarkup(<GradeResults cells={[]} />)).toContain("No grade results");
  });
});
