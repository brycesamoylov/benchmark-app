import { describe, expect, it } from "vitest";

import { formatCount, formatDelta, formatPercent, gradeLabel } from "./format";

describe("dashboard formatting", () => {
  it("formats values without inventing missing data", () => {
    expect(formatPercent(52.35)).toBe("52.4%");
    expect(formatPercent(null)).toBe("—");
    expect(formatCount(1234)).toBe("1,234");
  });

  it("makes comparison direction explicit", () => {
    expect(formatDelta(2.4)).toBe("+2.4 pts");
    expect(formatDelta(-1.2)).toBe("-1.2 pts");
    expect(formatDelta(null)).toBe("No comparison");
  });

  it("uses reader-friendly grade labels", () => {
    expect(gradeLabel("all")).toBe("All grades");
    expect(gradeLabel("3")).toBe("Grade 3");
  });
});
