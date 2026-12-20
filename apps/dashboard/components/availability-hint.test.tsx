import { renderToStaticMarkup } from "react-dom/server";
import { describe, it, expect } from "vitest";
import { SourceValue } from "./assessment-comparison";
import { SourceMetric } from "./availability-hint";

describe("source availability disclosure", () => {
  it("exposes the source reason through a focusable disclosure without replacing a bound", () => {
    const html = renderToStaticMarkup(<SourceValue value={{ numeric: null, display: "<5%", status: "qualified", count: null, source_kind: "statewide_district", source_filename: "synthetic.xlsx", explanation: "Source reports a bound; no exact percentage." }} />);
    expect(html).toContain("&lt;5%");
    expect(html).toContain("<summary title=");
    expect(html).toContain("Source reports a bound");
  });
  it("keeps actual zero numeric and explains missing source values", () => {
    const zero = renderToStaticMarkup(<SourceMetric metric={{ value: 0, status: "reported", source_marker: null }} />);
    expect(zero).toContain("0.0%");
    const missing = renderToStaticMarkup(<SourceMetric metric={{ value: null, status: "unavailable", source_marker: null, explanation: "No matching source record." }} />);
    expect(missing).toContain("No matching source record.");
    expect(missing).not.toContain("0.0%");
  });
});
