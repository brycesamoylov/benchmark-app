import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { compactGrades, sortComparison } from "./compare-view";
import { ComparisonPager } from "@/components/screens/compare-screen";

describe("compact comparison views", () => {
  it("compresses only continuous grade ranges", () => {
    expect(compactGrades([8,0,1,2,3,4,5,6,7,8])).toBe("K–8");
    expect(compactGrades([0,3,4,5,9,10])).toBe("K, 3–5, 9–10");
    expect(compactGrades([])).toBe("Grades unavailable");
  });
  it("sorts full-group results with actual zero ahead of missing values in either direction", () => {
    const rows=[{name:"Blank",value:null},{name:"Zero",value:0},{name:"High",value:70}];
    expect(sortComparison(rows,r=>r.name,r=>r.value).map(r=>r.name)).toEqual(["Zero","High","Blank"]);
    expect(sortComparison(rows,r=>r.name,r=>r.value,true).map(r=>r.name)).toEqual(["High","Zero","Blank"]);
    expect(rows[0].name).toBe("Blank");
  });
  it("shows bounded page coverage for school and building groups", () => {
    expect(renderToStaticMarkup(<ComparisonPager total={31} page={3} onChange={()=>{}}/>)).toContain("25–31 of 31");
    expect(renderToStaticMarkup(<ComparisonPager total={22} page={0} onChange={()=>{}}/>)).toContain("1–8 of 22");
    expect(renderToStaticMarkup(<ComparisonPager total={0} page={0} onChange={()=>{}}/>)).toContain("No matching results");
  });
});
