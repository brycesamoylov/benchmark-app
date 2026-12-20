import { describe, expect, it } from "vitest";

import { filterNWEASchools, sortNWEARows } from "@/components/screens/nwea-screen";
import type { NWEAOverview, NWEASchoolOption } from "@/lib/types";

const changes = {
  median_growth: { before: null, after: null, delta: null },
  percent_meeting_growth: { before: null, after: null, delta: null },
  average_achievement_percentile: { before: null, after: null, delta: null },
};

function row(name: string, growth: number | null): NWEAOverview["schools"][number] {
  return {
    school_id: name,
    school_name: name,
    school_code: name.slice(0, 3),
    current: true,
    median_growth: growth,
    percent_meeting_growth: null,
    average_achievement_percentile: null,
    previous: null,
    changes,
  };
}

describe("NWEA school finding and sorting", () => {
  it("sorts school names alphabetically in either direction", () => {
    const rows = [row("Synthetic Zircon", 63), row("synthetic Amber", 37), row("Synthetic Quartz", null)];
    expect(sortNWEARows(rows, "school_name", "asc").map((item) => item.school_name)).toEqual([
      "synthetic Amber",
      "Synthetic Quartz",
      "Synthetic Zircon",
    ]);
    expect(sortNWEARows(rows, "school_name", "desc").map((item) => item.school_name)).toEqual([
      "Synthetic Zircon",
      "Synthetic Quartz",
      "synthetic Amber",
    ]);
  });

  it("keeps missing metrics last and searches by name or code", () => {
    const rows = [row("Synthetic Zircon", 63), row("Synthetic Amber", 37), row("Synthetic Quartz", null)];
    expect(sortNWEARows(rows, "median_growth", "desc").map((item) => item.school_name)).toEqual([
      "Synthetic Zircon",
      "Synthetic Amber",
      "Synthetic Quartz",
    ]);

    const schools: NWEASchoolOption[] = [
      { id: "1", name: "Synthetic Zircon", school_code: "59001", current: true, active: true },
      { id: "2", name: "Synthetic Quartz", school_code: "59002", current: true, active: true },
    ];
    expect(filterNWEASchools(schools, "zircon").map((school) => school.id)).toEqual(["1"]);
    expect(filterNWEASchools(schools, "59002").map((school) => school.id)).toEqual(["2"]);
  });
});
