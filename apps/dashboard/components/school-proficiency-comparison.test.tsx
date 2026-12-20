import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SchoolProficiencyComparison, schoolComparisonTakeaway } from "./school-proficiency-comparison";
import type { SchoolDetailResponse, ValueMetric } from "@/lib/types";

const value = (numeric: number | null): ValueMetric => ({ value: numeric, status: numeric === null ? "unavailable" : "reported", source_marker: null });
function detail(school: ValueMetric = value(0), state: ValueMetric = value(36)): SchoolDetailResponse {
  return {
    school: { id: "synthetic", name: "Example Academy", code: "00001", district_name: "Example", district_code: "00002", building_count: 1, buildings: [] },
    context: { assessment: "M-STEP", subject: "Math", grade: "all", group: "all_students", year: "2024-25" },
    metrics: {}, comparison: { schools: [{ ...school, school_id: "synthetic", school_name: "Example Academy" }], portfolio: { ...value(22.3), schools_included: 11 }, michigan: state },
    heatmap: [], subgroups: [], methodology: { portfolio_calculation: "", campus_aggregation: "", michigan_comparison: "", suppression: "", history: "" },
  };
}
describe("School proficiency context", () => {
  it("labels percentages, coverage and differences and preserves a real zero", () => {
    const data = detail();
    expect(schoolComparisonTakeaway(data)).toContain("36.0 percentage points below Michigan in M-STEP Math proficiency");
    const html = renderToStaticMarkup(<SchoolProficiencyComparison data={data} totalSchools={22} />);
    expect(html).toContain("Proficient (%)");
    expect(html).toContain("Difference from Michigan");
    expect(html).toContain("11 of 22 schools included");
    expect(html).toContain("0.0%");
    expect(html).toContain("-36.0 pp");
    expect(html).not.toContain("comparison-track");
  });
  it("retains suppression and never calculates a difference from missing values", () => {
    const data = detail({ value: null, status: "suppressed", source_marker: "<5%" });
    expect(schoolComparisonTakeaway(data)).toContain("needs reported values for both");
    const html = renderToStaticMarkup(<SchoolProficiencyComparison data={data} totalSchools={22} />);
    expect(html).toContain("&lt;5%");
    expect(html).toContain("Suppressed by source");
    expect(html).toContain("No comparison");
    expect(html).not.toContain("-36.0 pp");
  });
  it("uses the selected subject and handles equality and an unavailable state result", () => {
    const data = detail(value(36)); data.context.subject = "ELA";
    expect(schoolComparisonTakeaway(data)).toContain("matches Michigan’s reported M-STEP ELA proficiency rate");
    expect(schoolComparisonTakeaway(detail(value(40), value(null)))).toContain("needs reported values for both");
  });
});
