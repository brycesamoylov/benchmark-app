export function compactGrades(grades: number[]): string {
  const values = [...new Set(grades)].sort((a,b) => a-b);
  if (!values.length) return "Grades unavailable";
  const label = (n: number) => n === 0 ? "K" : String(n);
  const ranges: string[] = [];
  for (let i = 0; i < values.length; i++) {
    const start = values[i]; let end = start;
    while (i+1 < values.length && values[i+1] === end+1) end = values[++i];
    ranges.push(start === end ? label(start) : `${label(start)}–${label(end)}`);
  }
  return ranges.join(", ");
}

export function sortComparison<T>(rows: T[], name: (row:T)=>string, value?: (row:T)=>number|null|undefined, descending=false): T[] {
  return [...rows].sort((a,b) => {
    if (!value) return (descending ? -1 : 1) * name(a).localeCompare(name(b));
    const av=value(a), bv=value(b);
    if (av == null || bv == null) return av == null && bv == null ? name(a).localeCompare(name(b)) : av == null ? 1 : -1;
    return (descending ? -1 : 1)*(av-bv) || name(a).localeCompare(name(b));
  });
}
