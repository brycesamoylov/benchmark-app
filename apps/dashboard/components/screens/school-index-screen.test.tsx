import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { BuildingResults, SchoolIndexGoalContext } from "./school-index-screen";
import { filterIndexGroups, indexMetrics, indexScore, indexSupportBuildings } from "@/lib/school-index";
import type { IndexBuilding, IndexGroup } from "@/lib/school-index";

const building: IndexBuilding = {
  id: "test", name: "Test Campus", district_code: "10001", building_code: "00101", grades: "KG,1,2",
  school_status: "Closed", closed: true, close_date: "2025-06-30", support_category: "Universal Support",
  support_reason: null, support_subgroups: null, support_cycle: "Repeated", statuses: {},
  values: Object.fromEntries(Object.keys(indexMetrics).map(key => [key, key === "overall_index" ? 0 : null])) as IndexBuilding["values"],
};
function group(name: string): IndexGroup {
  return { name, portfolio_school_id: name, buildings: [building], building_count: 1, configured_building_count: 1,
    overall_value: 0, overall_min: 0, overall_max: 0, support_counts: {}, has_closed_building: true };
}
describe("School Index portfolio display", () => {
  it("searches codes and building names and sorts school names in both directions", () => {
    const groups = [group("West"), group("Academy")];
    expect(filterIndexGroups(groups, "00101").map(row => row.name)).toEqual(["Academy", "West"]);
    expect(filterIndexGroups(groups, "campus", true).map(row => row.name)).toEqual(["West", "Academy"]);
    expect(filterIndexGroups(groups, "unknown")).toEqual([]);
  });
  it("distinguishes zero from missing values and renders closed-building evidence", () => {
    expect(indexScore(0)).toBe("0.00");
    expect(indexScore(null)).toBe("Unavailable");
    const html = renderToStaticMarkup(<BuildingResults building={building} />);
    expect(html).toContain("2025-06-30"); expect(html).toContain("Closed");
    expect(html).toContain("Unavailable"); expect(html).toContain("0.00");
  });
  it("labels goal context as supporting evidence without making a goal judgment", () => {
    const html = renderToStaticMarkup(<SchoolIndexGoalContext portfolioId="academy" />);
    expect(html).toContain("Supporting evidence only");
    expect(html).toContain("do not change goal evaluation");
  });
  it("lists matching buildings rather than treating a multi-building academy as one result", () => {
    const first = group("Academy One");
    first.buildings = [
      { ...building, id: "ats-1", support_category: "Additional Targeted Support" },
      { ...building, id: "csi", support_category: "Comprehensive Support and Improvement" },
      { ...building, id: "ats-2", name: "North Campus", building_code: "00102", support_category: "Additional Targeted Support" },
    ];
    const second = group("Academy Two");
    second.buildings = [{ ...building, id: "tsi", support_category: "Targeted Support and Improvement" }];
    expect(indexSupportBuildings([first, second], "ats").map(row => row.building.id)).toEqual(["ats-2", "ats-1"]);
    expect(indexSupportBuildings([first, second], "ats", "00102").map(row => row.building.id)).toEqual(["ats-2"]);
    expect(indexSupportBuildings([first, second], "tsi").map(row => row.academy)).toEqual(["Academy Two"]);
    expect(indexSupportBuildings([first, second], "csi", "Academy Two")).toEqual([]);
    expect(indexSupportBuildings([first, second], "ats")[0].building.values.overall_index).toBe(0);
  });
});
