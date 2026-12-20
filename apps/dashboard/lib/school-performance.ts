import type { SchoolPerformanceRow } from "@/lib/types";

export type SchoolSortColumn = "school" | "district" | "proficiency" | "economic_need" | "state_delta";
export type SortDirection = "ascending" | "descending";

export function sortSchoolPerformance(
  rows: SchoolPerformanceRow[], column: SchoolSortColumn, direction: SortDirection,
): SchoolPerformanceRow[] {
  const value = (row: SchoolPerformanceRow): string | number | null => {
    switch (column) {
      case "school": return row.school_name;
      case "district": return row.district_name;
      case "proficiency": return row.proficiency.value;
      case "economic_need": return row.economic_disadvantage.value;
      case "state_delta": return row.state_delta;
    }
  };
  return [...rows].sort((a, b) => {
    const left = value(a), right = value(b);
    // Missing and suppressed metrics stay last in either direction; zero is a result.
    if (left === null && right !== null) return 1;
    if (right === null && left !== null) return -1;
    const comparison = typeof left === "string" && typeof right === "string"
      ? left.localeCompare(right, "en", { numeric: true, sensitivity: "base" })
      : typeof left === "number" && typeof right === "number" ? left - right : 0;
    return (direction === "ascending" ? comparison : -comparison)
      || a.school_name.localeCompare(b.school_name, "en", { numeric: true, sensitivity: "base" });
  });
}
