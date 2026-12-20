import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SchoolTable } from "@/components/data-views";
import { sortSchoolPerformance, type SchoolSortColumn } from "./school-performance";
import type { SchoolPerformanceRow, ValueMetric } from "./types";

const metric = (value: number | null, suppressed = false): ValueMetric => ({ value, status: suppressed ? "suppressed" : value === null ? "unavailable" : "reported", source_marker: suppressed ? "<5%" : null });
const row = (name: string, district: string, proficiency: number | null, need: number | null, delta: number | null, suppressed = false): SchoolPerformanceRow => ({
  school_id: name, school_name: name, district_name: district,
  proficiency: metric(proficiency, suppressed), economic_disadvantage: metric(need), state_delta: delta,
});
const rows = [row("West", "District 10", 9, 80, -12), row("Academy", "District 2", 100, 20, 79), row("Zero", "District 1", 0, 0, -21), row("Missing", "District 3", null, null, null), row("Suppressed", "District 4", null, null, null, true)];
describe("School performance sorting", () => {
  it.each<[SchoolSortColumn, string[]]>([
    ["school", ["Academy", "Missing", "Suppressed", "West", "Zero"]],
    ["district", ["Zero", "Academy", "Missing", "Suppressed", "West"]],
    ["proficiency", ["Zero", "West", "Academy", "Missing", "Suppressed"]],
    ["economic_need", ["Zero", "Academy", "West", "Missing", "Suppressed"]],
    ["state_delta", ["Zero", "West", "Academy", "Missing", "Suppressed"]],
  ])("sorts %s in both directions without changing source rows", (column: SchoolSortColumn, expected: string[]) => {
    expect(sortSchoolPerformance(rows, column, "ascending").map(x => x.school_name)).toEqual(expected);
    const descending = column === "school" || column === "district" ? [...expected].reverse() : [...expected.slice(0, 3)].reverse().concat(expected.slice(3));
    expect(sortSchoolPerformance(rows, column, "descending").map(x => x.school_name)).toEqual(descending);
    expect(rows[0].school_name).toBe("West");
  });
  it("renders five keyboard-accessible headers, the default direction, and source suppression", () => {
    const html = renderToStaticMarkup(<SchoolTable rows={rows} />);
    expect(html.match(/class="table-sort"/g)).toHaveLength(5);
    expect(html).toContain('aria-sort="descending"');
    expect(html).toContain('aria-label="Sort by School, ascending"');
    expect(html).toContain('aria-label="Sort by Math proficiency, ascending"');
    expect(html).toContain("&lt;5%");
    expect(html).toContain("0.0%");
  });
});
