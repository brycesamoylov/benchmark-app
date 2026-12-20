import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { schoolPeriodComparison } from "./nwea-period";
import { NWEAPeriodComparison, periodValue } from "@/components/nwea-period-comparison";
import type { NWEARecord, NWEASeason, NWEASubject } from "./types";

function row(year: number, season: NWEASeason, subject: NWEASubject, value: number | null = 50): NWEARecord {
  return { id: `${year}-${season}-${subject}`, school_id: "synthetic", school_name: "Synthetic School", school_code: "00001", current: true, year, season, subject, period_label: season, median_growth: value, percent_meeting_growth: value, average_achievement_percentile: value, import_batch_id: null, updated_at: "2026-01-01" };
}
describe("Same-period school comparison", () => {
  it("selects three most recent years from the chosen period, retaining both subjects", () => {
    const history = [row(2022,"fall","ela"),row(2023,"fall","ela"),row(2024,"fall","math"),row(2025,"fall","ela",0),row(2025,"fall","math",null),row(2026,"winter","ela")];
    const result = schoolPeriodComparison(history,"fall");
    expect(result.years).toEqual([2023,2024,2025]);
    expect(result.records).toHaveLength(4);
    expect(result.records.every(r=>r.season==="fall")).toBe(true);
    expect(history).toHaveLength(6);
  });
  it("preserves gaps and never fabricates missing years", () => {
    expect(schoolPeriodComparison([row(2022,"winter","ela"),row(2025,"winter","math")],"winter").years).toEqual([2022,2025]);
    expect(schoolPeriodComparison([row(2025,"winter","ela")],"fall").years).toEqual([]);
  });
  it("shows exact values, missing subjects and units without deriving missing results", () => {
    expect(periodValue(0,"percent_meeting_growth")).toBe("0%");
    const html=renderToStaticMarkup(<NWEAPeriodComparison history={[row(2023,"fall","ela",40),row(2024,"fall","ela",null),row(2025,"fall","ela",60)]} season="fall" period="Fall → Fall" school="Synthetic School" />);
    expect(html).toContain("2023, 2024, 2025");
    expect(html).toContain("Unavailable");
    expect(html).toContain("+20 percentage points");
    expect(html).toContain("+20 percentile points");
    expect(html).toContain("Math: No comparison");
  });
});
