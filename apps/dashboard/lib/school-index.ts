export const indexMetrics = {
  overall_index: "Overall", growth_index: "Growth", proficiency_index: "Proficiency",
  graduation_index: "Graduation", el_progress_index: "English Learner Progress",
  school_quality_index: "School Quality", subject_participation_index: "Subject Participation",
  el_participation_index: "English Learner Participation",
};
export type IndexMetric = keyof typeof indexMetrics;
export type IndexBuilding = {
  id: string; name: string; district_code: string; building_code: string; grades: string | null;
  school_status: string; closed: boolean; close_date: string | null;
  values: Record<IndexMetric, number | null>; statuses: Record<string, string>;
  support_category: string; support_reason: string | null; support_subgroups: string | null;
  support_cycle: string | null;
};
export type IndexGroup = {
  portfolio_school_id: string; name: string; buildings: IndexBuilding[];
  building_count: number; configured_building_count: number; overall_value: number | null;
  overall_min: number | null; overall_max: number | null; support_counts: Record<string, number>;
  has_closed_building: boolean;
};
export type IndexImport = {
  id: string; school_year: string; filename: string; source_url?: string | null; checksum: string; statewide_rows: number;
  portfolio_matched: number; portfolio_expected: number; closed_portfolio_rows: number;
  applied_at: string; removed_at: string | null; status: string; can_remove: boolean;
};
export type IndexContext = { can_manage: boolean; years: string[]; history: IndexImport[] };
export type IndexOverview = {
  selection: { school_year: string | null }; available_years: string[];
  summary: null | { overall_median: number | null; reported_buildings: number; matched_buildings: number;
    expected_buildings: number; portfolio_groups: number; support_counts: Record<string, number> };
  components: Array<{ key: IndexMetric; label: string; median: number | null; reported_buildings: number; total_buildings: number }>;
  groups: IndexGroup[];
  source: null | { filename: string; checksum: string; imported_at: string; statewide_rows: number; validation_status: string };
};
export type IndexDetail = { selection: IndexOverview["selection"]; school: IndexGroup; source: IndexOverview["source"] };
export type IndexPreview = {
  filename: string; checksum: string; school_year: string | null; statewide_rows: number;
  portfolio: { matched_buildings: number; expected_buildings: number; groups: number;
    missing: Array<{ portfolio_school_name: string; building_code: string }>;
    closed: Array<{ portfolio_school_name: string; source_building_name: string; building_code: string }> };
  errors: Array<{ row: number; field: string; message: string }>; warnings: string[];
  already_imported: boolean; restorable: boolean; can_apply: boolean;
};
export function indexScore(value: number | null | undefined) {
  return value == null ? "Unavailable" : value.toFixed(2);
}
export function filterIndexGroups(groups: IndexGroup[], query: string, descending = false) {
  const text = query.trim().toLocaleLowerCase();
  return groups.filter(group => `${group.name} ${group.buildings.map(b => `${b.name} ${b.building_code}`).join(" ")}`.toLocaleLowerCase().includes(text))
    .sort((a, b) => a.name.localeCompare(b.name) * (descending ? -1 : 1));
}

export const indexSupportLabels: Record<string, string> = {
  ats: "Additional Targeted Support", tsi: "Targeted Support and Improvement",
  csi: "Comprehensive Support and Improvement", universal: "Universal Support",
};
export function indexSupportBuildings(groups: IndexGroup[], category: string, query = "", descending = false) {
  const text = query.trim().toLocaleLowerCase();
  return groups.flatMap(group => group.buildings
    .filter(building => building.support_category === indexSupportLabels[category]
      && `${group.name} ${building.name} ${building.building_code}`.toLocaleLowerCase().includes(text))
    .map(building => ({ academy: group.name, building })))
    .sort((a, b) => (a.academy.localeCompare(b.academy) || a.building.name.localeCompare(b.building.name)) * (descending ? -1 : 1));
}
