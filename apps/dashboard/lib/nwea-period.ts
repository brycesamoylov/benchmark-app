import type { NWEARecord, NWEASeason } from "./types";

export function schoolPeriodComparison(history: NWEARecord[], season: NWEASeason) {
  const matching = history.filter(row => row.season === season);
  const years = [...new Set(matching.map(row => row.year))].sort((a, b) => b - a).slice(0, 3).reverse();
  return { years, records: matching.filter(row => years.includes(row.year)) };
}
