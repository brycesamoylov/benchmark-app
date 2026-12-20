export const setupFiles = [
  { name: "2026_MICIP_Charter_Goal_Context.md", purpose: "Authorizer and MICIP goal definitions" },
  { name: "2026_goal_evaluations.json", purpose: "Goal targets and evaluation rules" },
  { name: "authorizer_evidence_links.json", purpose: "Links goals to their evidence" },
  { name: "demo_portfolio.local.csv", purpose: "Portfolio schools and buildings" },
  { name: "organization.json", purpose: "Organization settings and aliases" },
  { name: "benchmark.sqlite", purpose: "Saved results, NWEA aggregates and goal revisions" },
] as const;

export const workbookFolders = [
  { name: "01-core-k12", purpose: "Core assessment, enrollment and attendance sources", href: "/data/#mi-school-data-import" },
  { name: "02-school-index", purpose: "School Index source workbooks", href: "/school-index/" },
  { name: "03-assessment-trends-mstep", purpose: "Historical M-STEP workbook", href: "/assessment-trends/" },
  { name: "04-assessment-trends", purpose: "Assessment comparison source", href: "/assessment-trends/" },
  { name: "05-assessment-trends", purpose: "Assessment comparison source", href: "/assessment-trends/" },
  { name: "06-assessment-trends", purpose: "Assessment comparison source", href: "/assessment-trends/" },
  { name: "07-mi-school-data", purpose: "MI School Data updates", href: "/data/#mi-school-data-import" },
] as const;

export type SetupStatus = {
  installed: boolean; can_setup: boolean; synthetic_only: boolean;
  drive_url: string | null; maximum_upload_mb: number;
};
export type SetupPreview = {
  config: string[]; folders: { name: string; files: number }[];
  workbooks: number; archive_references: number; schools: number;
  nwea_results: number; legacy_nwea: number; goal_revisions: number;
  confirmation_token: string; synthetic_only: boolean;
};

export function setupStep(preview: SetupPreview | null, installed: boolean) {
  return installed ? 3 : preview ? 2 : 1;
}

export function validateSetupFile(file: Pick<File, "name" | "size">) {
  if (!file.name.toLowerCase().endsWith(".zip")) return "Choose the ZIP downloaded from the shared folder. There is no need to unzip it.";
  if (!file.size) return "The selected ZIP is empty.";
  if (file.size > 512 * 1024 * 1024) return "The ZIP exceeds the 512 MB upload limit.";
  return null;
}
