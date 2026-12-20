export function schoolYears(core: string[], assessments: string[]) {
  return [...new Set([...core, ...assessments])].sort().reverse();
}
export function selectedSchoolYear(requested: string | null, years: string[]) {
  return requested && years.includes(requested) ? requested : years[0] ?? "";
}
