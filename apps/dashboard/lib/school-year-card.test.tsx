import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MetricCard } from "@/components/ui";
it("shows the selected year rather than the fixed snapshot year on missing school metrics", () => {
  const html = renderToStaticMarkup(<MetricCard label="Enrollment" year="2025-26" kind="count" metric={{ status: "unavailable", value: null, source_marker: null }} />);
  expect(html).toContain("No data available for 2025-26");
  expect(html).not.toContain("2024");
});
