import { describe, expect, it } from "vitest";
import { schoolYears, selectedSchoolYear } from "./school-years";
describe("School year context", () => {
  it("defaults to the latest across core and assessment imports", () => {
    const years = schoolYears(["2024-25"], ["2022-23", "2025-26", "2024-25"]);
    expect(years).toEqual(["2025-26", "2024-25", "2022-23"]);
    expect(selectedSchoolYear(null, years)).toBe("2025-26");
  });
  it("preserves an explicitly selected historical year", () => {
    expect(selectedSchoolYear("2024-25", ["2025-26", "2024-25"])).toBe("2024-25");
    expect(selectedSchoolYear("invalid", ["2025-26", "2024-25"])).toBe("2025-26");
  });
});
