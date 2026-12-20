import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { SourceValue } from "@/components/assessment-comparison";
import { assessmentTakeaway, sortAssessmentRows } from "@/lib/assessment-trends";
import type { AssessmentComparison, AssessmentRow } from "@/lib/assessment-trends";

const row = (name: string, numeric: number | null): AssessmentRow => ({
  school_id: name, school_name: name, district_code: "synthetic", change: numeric,
  latest_year_change: numeric, full_period_change: numeric,
  values: { "2025-26": { numeric, display: numeric == null ? "—" : `${numeric}%`, status: numeric == null ? "unavailable" : "reported", count: null, source_kind: null, source_filename: null } },
});
const data: AssessmentComparison = {
  selection: { assessment: "M-STEP", subject: "Math", grade: "All Grades", start_year: "2024-25", end_year: "2025-26" },
  available_years: ["2024-25", "2025-26"], years: ["2024-25", "2025-26"], rows: [],
  summary: { portfolio_averages: {}, improving: 0, declining: 2, unchanged: 1, paired_schools: 3, average_endpoint_change: -1.43, comparable_trend: { schools: 3, values: {} } },
};
describe("assessment comparisons", () => {
  it("explains direction, units, dates and the comparison group", () => {
    expect(assessmentTakeaway(data)).toBe("M-STEP Math declined an average of 1.4 percentage points from 2024-25 to 2025-26 among 3 comparable academies.");
  });
  it("does not call a single year unchanged", () => {
    expect(assessmentTakeaway({ ...data, years: ["2025-26"] })).toContain("A trend comparison needs another year");
  });
  it("does not invent a change without comparable schools", () => {
    expect(assessmentTakeaway({ ...data, summary: { ...data.summary!, paired_schools: 0, average_endpoint_change: null } })).toContain("No schools have numeric");
  });
  it("keeps missing values last in both directions and preserves zero", () => {
    const rows = [row("Missing", null), row("Zero", 0), row("High", 10)];
    expect(sortAssessmentRows(rows, "2025-26", "asc").map(item => item.school_name)).toEqual(["Zero", "High", "Missing"]);
    expect(sortAssessmentRows(rows, "latest", "desc").map(item => item.school_name)).toEqual(["High", "Zero", "Missing"]);
  });
  it("preserves source qualifiers and labels the supplied count correctly", () => {
    const html = renderToStaticMarkup(<SourceValue value={{ numeric: null, display: "<5%", status: "qualified", count: 4, source_kind: "statewide_district", source_filename: "synthetic.xlsx" }} />);
    expect(html).toContain("&lt;5%");
    expect(html).toContain("Qualified result");
    expect(html).toContain("synthetic.xlsx");
    expect(html).toContain("Students meeting the standard: 4");
    expect(html).not.toContain("0%");
  });
});
