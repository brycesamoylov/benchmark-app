import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ImportDestinations, SetupSummary } from "@/components/screens/setup-screen";
import { setupFiles, workbookFolders, setupStep, validateSetupFile, type SetupPreview } from "@/lib/setup";

describe("Guided ZIP setup", () => {
  it("uses the exact screenshot filenames and seven folder names", () => {
    expect(setupFiles.map(f => f.name)).toEqual([
      "2026_MICIP_Charter_Goal_Context.md", "2026_goal_evaluations.json", "authorizer_evidence_links.json",
      "demo_portfolio.local.csv", "organization.json", "benchmark.sqlite",
    ]);
    expect(workbookFolders.map(f => f.name)).toEqual([
      "01-core-k12", "02-school-index", "03-assessment-trends-mstep", "04-assessment-trends",
      "05-assessment-trends", "06-assessment-trends", "07-mi-school-data",
    ]);
  });
  it("requires a nonempty ZIP within the upload limit", () => {
    expect(validateSetupFile({ name: "fictional.zip", size: 1024 })).toBeNull();
    expect(validateSetupFile({ name: "data.xlsx", size: 100 })).toContain("ZIP");
    expect(validateSetupFile({ name: "empty.zip", size: 0 })).toContain("empty");
    expect(validateSetupFile({ name: "large.zip", size: 513 * 1024 * 1024 })).toContain("512 MB");
  });
  it("advances only after a preview and then installation", () => {
    expect(setupStep(null, false)).toBe(1);
    expect(setupStep({} as SetupPreview, false)).toBe(2);
    expect(setupStep(null, true)).toBe(3);
  });
  it("shows aggregate preservation counts and matching folder checks", () => {
    const html = renderToStaticMarkup(<SetupSummary preview={{
      config: [], folders: [{ name: "02-school-index", files: 2 }], workbooks: 8,
      archive_references: 3, schools: 4, nwea_results: 41, legacy_nwea: 4, goal_revisions: 1,
      confirmation_token: "fictional", synthetic_only: true,
    }} />);
    expect(html).toContain("NWEA calculator aggregates");
    expect(html).toContain("Saved goal revisions");
    expect(html).toContain("02-school-index");
    expect(html).toContain("41");
  });
  it("links future imports to existing screens", () => {
    const html = renderToStaticMarkup(<ImportDestinations />);
    for (const path of ["/data/#mi-school-data-import", "/school-index/", "/assessment-trends/", "/nwea-results/"]) {
      expect(html).toContain(`href="${path}"`);
    }
  });
});
