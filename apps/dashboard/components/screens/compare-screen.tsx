"use client";
import { useState } from "react";
import { AvailabilityHint, SourceMetric } from "@/components/availability-hint";
import { ComparisonBars } from "@/components/charts";
import { ErrorState, LoadingState, PageHeader, Panel } from "@/components/ui";
import { useApi } from "@/lib/api";
import { compactGrades, sortComparison } from "@/lib/compare-view";
import { formatCount } from "@/lib/format";
import type { ValueMetric } from "@/lib/types";
import type { IndexBuilding } from "@/lib/school-index";

type Dimension = { year: string; assessment: string; subject: string; grade: string };
type School = { id: string; name: string; grades: number[]; groups: string[]; grade_source_year: string | null };
type Context = { schools: School[]; dimensions: Dimension[]; index_years: string[]; context_year: string };
type Row = School & { result: { value: number | null; status: string; display: string; explanation?: string }; source: string | null; context: { attendance?: ValueMetric; enrollment?: ValueMetric; economic_disadvantage?: ValueMetric } };
type Data = { rows: Row[]; context_year: string; index_year: string; buildings: Array<IndexBuilding & { school: string }> };
export function gradeLabel(grades: number[]) { return compactGrades(grades); }
const PAGE_SIZE = 8;
type Sort = {column:string;descending:boolean};

export function CompareScreen() {
  const ctx = useApi<Context>("/api/review/context");
  const [view,setView] = useState("assessment");
  const [group,setGroup] = useState("all");
  const [assessment,setAssessment] = useState("M-STEP");
  const [metricKey,setMetricKey] = useState("");
  const [yearChoice,setYear] = useState("");
  const [indexYear,setIndexYear] = useState("");
  const [chartIds,setChartIds] = useState<string[]|null>(null);
  const [query,setQuery] = useState("");
  const [sort,setSort] = useState<Sort>({column:"school",descending:false});
  const [indexSort,setIndexSort] = useState<Sort>({column:"school",descending:false});
  const [pageChoice,setPage] = useState({key:"",page:0});
  const dimensions=(ctx.data?.dimensions??[]).filter(d=>d.assessment===assessment);
  const metrics=[...new Map(dimensions.map(d=>[d.subject+"|"+d.grade,d])).values()];
  const metric=metrics.find(d=>d.subject+"|"+d.grade===metricKey)??metrics.find(d=>d.subject==="ELA")??metrics[0];
  const years=dimensions.filter(d=>d.subject===metric?.subject&&d.grade===metric?.grade).map(d=>d.year).sort().reverse();
  const year=years.includes(yearChoice)?yearChoice:years[0]??"";
  const params=new URLSearchParams({group,assessment,year,subject:metric?.subject??"ELA",grade:metric?.grade??"All Grades"});
  if(indexYear)params.set("index_year",indexYear);
  const result=useApi<Data>(`/api/review/comparison?${params}`);
  if(ctx.loading||result.loading)return <LoadingState label="Loading comparable school results"/>;
  if(ctx.error||result.error||!ctx.data||!result.data)return <ErrorState message={ctx.error??result.error??"Comparison unavailable"}/>;
  const data=result.data;
  const matches=(name:string)=>name.toLowerCase().includes(query.trim().toLowerCase());
  const buildings=data.buildings.filter(b=>matches(b.school)||matches(b.name)||matches(b.building_code));
  const matchedSchools=new Set(buildings.map(b=>b.school));
  const rows=data.rows.filter(r=>matches(r.name)||matchedSchools.has(r.name));
  const ordered=sortComparison(rows,r=>r.name,sort.column==="value"?r=>r.result.value:undefined,sort.descending);
  const indexOrdered=sortComparison(buildings,b=>`${b.school} ${b.name}`,indexSort.column==="school"?undefined:b=>b.values[indexSort.column as keyof typeof b.values],indexSort.descending);
  const pageKey=[view,group,assessment,year,metricKey,indexYear,query,sort.column,sort.descending,indexSort.column,indexSort.descending].join("|");
  const total=view==="index"?buildings.length:rows.length;
  const page=pageChoice.key===pageKey?Math.min(pageChoice.page,Math.max(0,Math.ceil(total/PAGE_SIZE)-1)):0;
  const shown=ordered.slice(page*PAGE_SIZE,(page+1)*PAGE_SIZE);
  const shownBuildings=indexOrdered.slice(page*PAGE_SIZE,(page+1)*PAGE_SIZE);
  const plotted=(chartIds??rows.slice(0,4).map(r=>r.id)).filter(id=>rows.some(r=>r.id===id));
  function toggle(id:string){setChartIds(plotted.includes(id)?plotted.filter(i=>i!==id):plotted.length<4?[...plotted,id]:plotted);}
  const pager=<ComparisonPager total={total} page={page} onChange={value=>setPage({key:pageKey,page:value})}/>;
  const measureLabel=assessment==="M-STEP"?"Proficient (%)":"Meeting benchmark (%)";
  return <div className="compare-workspace">
    <PageHeader eyebrow="Portfolio comparison" title="Compare schools" description="Choose a group, then explore assessments, official building scores, or school context. Open Details for grades and sources."/>
    <div className="compare-view-tabs" role="tablist" aria-label="Comparison views">{[["assessment","Assessments"],["index","School Index"],["context","School Context"]].map(([id,label])=><button key={id} role="tab" aria-selected={view===id} aria-controls={`compare-${id}`} id={`compare-tab-${id}`} onClick={()=>setView(id)}>{label}</button>)}</div>
    <div className="compare-settings">
      <label>School group<select value={group} onChange={e=>{setGroup(e.target.value);setAssessment(e.target.value==="high"?"SAT":"M-STEP");setMetricKey("");setYear("");setChartIds(null);}}><option value="all">All Schools</option><option value="k8">Serving K–8</option><option value="high">Serving Grades 9–12</option></select></label>
      {view==="assessment"&&<><label>Assessment<select value={assessment} onChange={e=>{setAssessment(e.target.value);setMetricKey("");setYear("");}}>{["M-STEP","PSAT","SAT"].map(a=><option key={a}>{a}</option>)}</select></label><label>Subject / assessed grades<select value={metric?metric.subject+"|"+metric.grade:""} onChange={e=>setMetricKey(e.target.value)}>{metrics.map(m=><option key={m.subject+m.grade} value={m.subject+"|"+m.grade}>{m.subject} · {m.grade}</option>)}</select></label><label>Assessment year<select value={year} onChange={e=>setYear(e.target.value)}>{years.map(y=><option key={y}>{y}</option>)}</select></label></>}
      {view==="index"&&<label>School Index year<select value={indexYear||ctx.data.index_years[0]||""} onChange={e=>setIndexYear(e.target.value)}>{ctx.data.index_years.map(y=><option key={y}>{y}</option>)}</select></label>}
      <label className="compare-search">Find a school or building<input type="search" value={query} placeholder="Name or building code" onChange={e=>setQuery(e.target.value)}/></label>
    </div>
    <p className="si-note">Mixed-grade schools can belong to both groups. Membership uses grades served in School Index {ctx.data.schools.find(s=>s.grade_source_year)?.grade_source_year??"(not imported)"}; results keep their actual assessed grades.</p>
    <section role="tabpanel" id={`compare-${view}`} aria-labelledby={`compare-tab-${view}`}>
    {view==="assessment"&&<>
      <Panel title="Assessment comparison" description={`${rows.length} schools · ${year} · ${assessment} · ${metric?.subject??""} · ${metric?.grade??""}`}>
        <div className="compare-coverage"><strong>{rows.filter(r=>r.result.status==="reported").length} reported</strong><span>{rows.filter(r=>r.result.status==="suppressed").length} suppressed</span><span>{rows.filter(r=>r.result.status==="qualified").length} bounded</span><span>{rows.filter(r=>!["reported","suppressed","qualified"].includes(r.result.status)).length} unavailable / not applicable</span></div>
        <div className="data-table-wrap"><table className="data-table compare-compact"><thead><tr><th>Chart</th><SortHeading label="School" column="school" sort={sort} onChange={setSort}/><SortHeading label={measureLabel} column="value" sort={sort} onChange={setSort}/><th>Details</th></tr></thead><tbody>{shown.map(r=><tr key={r.id}><td><input type="checkbox" aria-label={`Chart ${r.name}`} checked={plotted.includes(r.id)} disabled={!plotted.includes(r.id)&&plotted.length>=4} onChange={()=>toggle(r.id)}/></td><th scope="row">{r.name}</th><td className="number-cell">{r.result.status==="reported"?r.result.display:<AvailabilityHint label={r.result.display} explanation={r.result.explanation??"Check Data Status for the source."}/>}</td><td><details className="compare-row-details"><summary>Details</summary><p>Grades served: {gradeLabel(r.grades)} · {r.grade_source_year}</p><p>Source: {r.source??"No matching imported source"}</p><p>{r.result.explanation}</p></details></td></tr>)}</tbody></table></div>{pager}
      </Panel>
      <Panel title="Selected schools" description="Choose up to four schools across any table page. Only exact reported percentages are plotted.">
        <div className="compare-selection">{plotted.map(id=><button key={id} onClick={()=>toggle(id)} aria-label={`Remove ${rows.find(r=>r.id===id)?.name} from chart`}>{rows.find(r=>r.id===id)?.name} <span aria-hidden="true">×</span></button>)}{plotted.length>0&&<button className="compare-clear" onClick={()=>setChartIds([])}>Clear selection</button>}</div>
        {plotted.length?<ComparisonBars label={measureLabel} schools={rows.filter(r=>plotted.includes(r.id)).map(r=>({school_name:r.name,value:r.result.value}))}/>:<p>Select schools in the table to compare them here.</p>}
        <p className="si-note">Suppressed, bounded and unavailable results remain visible in the table and are never plotted as zero.</p>
      </Panel>
    </>}
    {view==="index"&&<Panel title="School Index building comparison" description={`${data.index_year} · ${buildings.length} official buildings · each building retains its own score`}>
      <p className="si-note">Buildings are not averaged into an official district score. Open Details for grades, codes, and support identification.</p>
      <div className="data-table-wrap"><table className="data-table compare-compact"><thead><tr><SortHeading label="School / building" column="school" sort={indexSort} onChange={setIndexSort}/>{[["overall_index","Overall"],["growth_index","Growth"],["proficiency_index","Proficiency"]].map(([column,label])=><SortHeading key={column} label={label} column={column} sort={indexSort} onChange={setIndexSort}/>)}<th>Details</th></tr></thead><tbody>{shownBuildings.map(b=><tr key={b.id}><th scope="row">{b.school}<small className="compare-building-name">{b.name}</small></th>{["overall_index","growth_index","proficiency_index"].map(k=><td className="number-cell" key={k}>{b.values[k as keyof typeof b.values]==null?<AvailabilityHint label="Unavailable" explanation={`The official ${data.index_year} file provides no ${k.replaceAll("_"," ")} score for building ${b.building_code}. It does not establish suppression or applicability.`}/>:b.values[k as keyof typeof b.values]!.toFixed(2)}</td>)}<td><details className="compare-row-details"><summary>Details</summary><p>Building {b.building_code} · Grades: {b.grades}</p><p>{b.support_category}</p>{b.support_reason&&<p>{b.support_reason}</p>}{b.support_subgroups&&<p>{b.support_subgroups}</p>}</details></td></tr>)}</tbody></table></div>{pager}
    </Panel>}
    {view==="context"&&<Panel title="School context" description={`Enrollment, attendance, and economic disadvantage · ${data.context_year}`}>
      <div className="data-table-wrap"><table className="data-table compare-compact"><thead><tr><th>School</th><th>Enrollment</th><th>Attendance</th><th>Economic disadvantage</th></tr></thead><tbody>{shown.map(r=><tr key={r.id}><th scope="row">{r.name}</th><td>{r.context.enrollment?.value==null?<AvailabilityHint label="Unavailable" explanation={r.context.enrollment?.explanation??"No matching enrollment value in the K–12 snapshot."}/>:formatCount(r.context.enrollment.value)}</td><td>{r.context.attendance?<SourceMetric metric={r.context.attendance}/>:"Unavailable"}</td><td>{r.context.economic_disadvantage?<SourceMetric metric={r.context.economic_disadvantage}/>:"Unavailable"}</td></tr>)}</tbody></table></div>{pager}
    </Panel>}
    </section>
  </div>;
}

function SortHeading({label,column,sort,onChange}:{label:string;column:string;sort:Sort;onChange:(value:Sort)=>void}) {
  const active=sort.column===column;
  return <th scope="col" className={column==="school"?undefined:"number-cell"} aria-sort={active?sort.descending?"descending":"ascending":"none"}><button className="table-sort" onClick={()=>onChange({column,descending:active?!sort.descending:column!=="school"})}>{label} <span aria-hidden="true">{active?sort.descending?"↓":"↑":"↕"}</span></button></th>;
}

export function ComparisonPager({total,page,onChange}:{total:number;page:number;onChange:(page:number)=>void}) {
  const pages=Math.max(1,Math.ceil(total/PAGE_SIZE));
  return <div className="compare-pager"><span role="status">{total?`${page*PAGE_SIZE+1}–${Math.min((page+1)*PAGE_SIZE,total)} of ${total}`:"No matching results"}</span><div><button disabled={page===0} onClick={()=>onChange(page-1)}>Previous</button><span>Page {page+1} of {pages}</span><button disabled={page+1>=pages} onClick={()=>onChange(page+1)}>Next</button></div></div>;
}
