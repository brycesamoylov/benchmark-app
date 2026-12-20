"""Aggregate-only comparison and coverage for the portfolio reviewer."""

from collections import Counter
import re

from sqlalchemy import inspect, select

from apps.api.dashboard import _version, _portfolio_organizations, _compare, DEFAULT_GROUP
from apps.api.goals import goals_response
from database.models import AssessmentResult, AssessmentTrendImport, StudentGroup
from database.models.nwea_results import NWEACalculatorResult
from packages.assessment_trends.service import _resolved_facts, _value_json, assessment_explanation
from packages.school_index.service import overview_response, SCORE_LABELS
from packages.configuration import load_organization


def grades_served(text):
    """Normalize official grade tokens without inferring grades from test data."""
    grades = set()
    for token in (text or "").split(","):
        token = token.strip()
        if token in {"KG", "KG-Part", "DevK", "K"}:
            grades.add(0)
        elif token.isdigit() and 1 <= int(token) <= 12:
            grades.add(int(token))
    return sorted(grades)


def context(session):
    organizations = _portfolio_organizations(session, _version(session))
    index = overview_response(session)
    groups = {g["portfolio_school_id"]: g for g in index["groups"]}
    facts = _resolved_facts(session)
    schools = []
    for org in organizations:
        buildings = groups.get(org.source_id, {}).get("buildings", [])
        grades = sorted({g for b in buildings for g in grades_served(b["grades"])})
        schools.append(
            {
                "id": str(org.id),
                "portfolio_id": org.source_id,
                "name": org.name,
                "grades": grades,
                "grade_source_year": index["selection"]["school_year"],
                "groups": ["all"]
                + (["k8"] if any(g <= 8 for g in grades) else [])
                + (["high"] if any(g >= 9 for g in grades) else []),
            }
        )
    dimensions = sorted({(key[1], key[2], key[3], key[4]) for key in facts})
    return {
        "schools": schools,
        "dimensions": [
            dict(zip(("year", "assessment", "subject", "grade"), d)) for d in dimensions
        ],
        "index_years": index["available_years"],
        "context_year": _version(session).school_year,
    }


def comparison(
    session,
    group="all",
    year="",
    assessment="M-STEP",
    subject="ELA",
    grade="All Grades",
    index_year=None,
):
    ctx = context(session)
    schools = [s for s in ctx["schools"] if group in s["groups"]]
    dimensions = ctx["dimensions"]
    # An explicit missing period remains missing; never silently substitute a year.
    if not year:
        year = max(
            (
                d["year"]
                for d in dimensions
                if d["assessment"] == assessment and d["subject"] == subject and d["grade"] == grade
            ),
            default="",
        )
    facts = _resolved_facts(session)
    ids = [
        o.id
        for o in _portfolio_organizations(session, _version(session))
        if str(o.id) in {s["id"] for s in schools}
    ]
    base = (
        _compare(session, ids, "M-STEP", "ELA", "all", DEFAULT_GROUP, ctx["context_year"])
        if ids
        else {"schools": []}
    )
    contextual = {row["school_id"]: row for row in base["schools"]}
    rows = []
    required_grades = (
        {8} if assessment == "PSAT" else {11} if assessment == "SAT" else set(range(3, 9))
    )
    selected_grade = re.match(r"^(\d+)", grade)
    if selected_grade:
        required_grades = {int(selected_grade.group(1))}
    for school in schools:
        fact = facts.get((school["portfolio_id"], year, assessment, subject, grade))
        if fact:
            status = fact["status"]
            value = fact["numeric"] if status == "reported" else None
            display = fact.get("display")
            if status == "reported":
                display = f"{value:.1f}%" if value is not None else "Unavailable in source"
            elif status == "suppressed":
                display = "Suppressed"
            elif status == "qualified":
                display = display or "Bounded value"
            else:
                display = "Unavailable in source"
        else:
            status = (
                "not_applicable"
                if school["grades"] and not required_grades.intersection(school["grades"])
                else "missing_import"
            )
            value = None
            display = (
                "Not applicable" if status == "not_applicable" else "No matching imported result"
            )
        explanation = (
            assessment_explanation(fact)
            if fact
            else (
                f"The selected assessment requires grades not listed in this school's {school['grade_source_year']} School Index grades-served field. Verify the historical grade range before drawing conclusions about a different year."
                if status == "not_applicable"
                else _value_json(None)["explanation"]
            )
        )
        rows.append(
            {
                **school,
                "result": {
                    "value": value,
                    "status": status,
                    "display": display,
                    "explanation": explanation,
                },
                "source": fact.get("source_filename") if fact else None,
                "context": contextual.get(school["id"], {}),
            }
        )
    index = overview_response(session, index_year)
    selected = {s["portfolio_id"] for s in schools}
    return {
        "selection": {
            "group": group,
            "year": year,
            "assessment": assessment,
            "subject": subject,
            "grade": grade,
        },
        "rows": rows,
        "context_year": ctx["context_year"],
        "index_year": index["selection"]["school_year"],
        "buildings": [
            {"school": g["name"], **b}
            for g in index["groups"]
            if g["portfolio_school_id"] in selected
            for b in g["buildings"]
        ],
    }


def coverage(session):
    rows = []
    tables = set(inspect(session.get_bind()).get_table_names())
    if "nwea_calculator_results" in tables:
        nwea_districts = set()
        nwea_windows = set()
        for record in session.scalars(select(NWEACalculatorResult)):
            r = record.data
            nwea_districts.add((r["district_name"].casefold(), r["school_year"], r["season"]))
            nwea_windows.add((r["school_year"], r["season"]))
            status = {
                "available": "reported",
                "no_data": "source_unavailable",
                "suppressed_small_group": "suppressed",
            }[r["status"]]
            metric = (
                r["metric"]
                .removeprefix("falltospring_")
                .removeprefix("falltowinter_")
                .replace("_", " ")
                .capitalize()
            )
            rows.append(
                {
                    "source": "NWEA Results",
                    "school": r["district_name"],
                    "building": r["school_name"],
                    "year": r["school_year"] + " " + r["season"],
                    "metric": metric + " · " + r["subject"],
                    "population": r["population"],
                    "status": status,
                    "next_input": "Results below the reporting minimum cannot be displayed."
                    if status == "suppressed"
                    else "The calculator did not report this metric."
                    if status == "source_unavailable"
                    else "Available in the imported aggregate JSON.",
                }
            )
        for school in context(session)["schools"]:
            expected = load_organization().aliases.get(school["name"], school["name"])
            for year, season in sorted(nwea_windows):
                if (expected.casefold(), year, season) in nwea_districts:
                    continue
                rows.append(
                    {
                        "source": "NWEA Results",
                        "school": school["name"],
                        "building": None,
                        "year": year + " " + season,
                        "metric": "District aggregate coverage",
                        "population": "Not supplied",
                        "status": "missing_import",
                        "next_input": f"No calculator district records are imported under '{expected}' or its reviewed portfolio name. Check whether the calculator export includes this district and verify its district name before importing. No fuzzy name match or alternative population is inferred.",
                    }
                )
    index = overview_response(session)
    for group in index["groups"]:
        for b in group["buildings"]:
            for key, label in SCORE_LABELS.items():
                status = "reported" if b["values"][key] is not None else "source_unavailable"
                rows.append(
                    {
                        "source": "School Index",
                        "school": group["name"],
                        "building": b["name"],
                        "year": index["selection"]["school_year"],
                        "metric": label,
                        "population": "Official building",
                        "status": status,
                        "next_input": "Official score available."
                        if status == "reported"
                        else "The official source provides no score. It does not specify suppression or applicability here.",
                    }
                )
    names = {s["portfolio_id"]: s["name"] for s in context(session)["schools"]}
    resolved = _resolved_facts(session)
    for key, r in resolved.items():
        school = names.get(key[0], key[0])
        status = {"reported": "reported", "suppressed": "suppressed", "qualified": "bounded"}.get(
            r["status"], "source_unavailable"
        )
        rows.append(
            {
                "source": "State Assessments",
                "school": school,
                "building": None,
                "year": r["school_year"],
                "metric": f"{r['assessment']} {r['subject']} · {r['grade']}",
                "population": "All tested students",
                "status": status,
                "next_input": assessment_explanation(r),
            }
        )
    # An absent row is distinct from a matched row whose source cell is blank.
    dimensions = sorted(
        {
            (year, *metric)
            for year in {key[1] for key in resolved}
            for metric in {key[2:] for key in resolved}
        }
    )
    for school_id, school in names.items():
        for year, assessment, subject, grade in dimensions:
            if (school_id, year, assessment, subject, grade) in resolved:
                continue
            rows.append(
                {
                    "source": "State Assessments",
                    "school": school,
                    "building": None,
                    "year": year,
                    "metric": f"{assessment} {subject} · {grade}",
                    "population": "All tested students",
                    "status": "missing_import",
                    "next_input": _value_json(None)["explanation"],
                }
            )
    # Include source count suppression separately from the resolved percentage view.
    version = _version(session)
    organizations = _portfolio_organizations(session, version)
    building_names = {b.id: (o.name, b.name) for o in organizations for b, _ in o.buildings}
    populations = {g.id: g.name for g in session.scalars(select(StudentGroup))}
    for r in session.scalars(
        select(AssessmentResult).where(
            AssessmentResult.dataset_version_id == version.id,
            AssessmentResult.school_id.in_(building_names),
        )
    ):
        for field in ("tested_count", "proficient_count"):
            marker = (r.source_value_statuses or {}).get(field)
            if marker not in {"*", "<10", "suppressed"}:
                continue
            school, building = building_names[r.school_id]
            rows.append(
                {
                    "source": "State Assessment Counts",
                    "school": school,
                    "building": building,
                    "year": r.school_year,
                    "metric": f"{r.assessment_name} {r.subject} · {r.grade_level} · {field.replace('_', ' ')}",
                    "population": populations.get(r.student_group_id, "Source-defined group"),
                    "status": "suppressed",
                    "next_input": "The source withholds the count for a small group. Exact counts cannot be recovered from the reported marker.",
                }
            )
    try:
        goals = goals_response(session, "authorizer")
    except Exception as error:
        from fastapi import HTTPException

        if not isinstance(error, HTTPException) or error.status_code != 503:
            raise
        goals = {"schools": [], "summary": {"context_headings": 0}}
        rows.append(
            {
                "source": "Authorizer Goals",
                "school": "Goal configuration",
                "building": None,
                "year": "Not configured",
                "metric": "Goal catalog",
                "population": "Not supplied",
                "status": "missing_import",
                "next_input": "External goal configuration is unavailable. Configure and import a catalog to enable evaluations.",
            }
        )
    for school in goals["schools"]:
        for goal in school["goals"]:
            if goal["status"] == "not_evaluated":
                reason = goal["status_reason"]
                status = (
                    "missing_import"
                    if goal.get("linked_evidence", {}).get("coverage") == "unavailable"
                    else "population_definition_mismatch"
                )
                rows.append(
                    {
                        "source": "Authorizer Goals",
                        "school": school["name"],
                        "building": None,
                        "year": "Required goal period",
                        "metric": goal["title"],
                        "population": "Contract-defined population",
                        "status": status,
                        "next_input": reason,
                    }
                )
    from packages.nwea_results.service import get_context

    display_names = (
        get_context(session, False).get("district_display_names", {})
        if "nwea_calculator_results" in tables
        else {}
    )
    for row in rows:
        raw = row["school"]
        if raw in display_names and display_names[raw] != raw:
            row["source_school"] = raw
            row["school"] = display_names[raw]
    counts = Counter((r["source"], r["status"]) for r in rows)
    return {
        "counts": [
            {
                "source": source,
                "status": status,
                "count": count,
                "unit": "goal requirements"
                if source == "Authorizer Goals"
                else "district/window gaps"
                if source == "NWEA Results" and status == "missing_import"
                else "aggregate metric records"
                if source == "NWEA Results"
                else "component values"
                if source == "School Index"
                else "suppressed count fields"
                if source == "State Assessment Counts"
                else "assessment percentages",
            }
            for (source, status), count in sorted(counts.items())
        ],
        "rows": rows,
        "context_headings": goals["summary"].get("context_headings", 0),
        "assessment_imports": [
            {
                "filename": batch.original_filename,
                "years": batch.school_years,
                "source_kind": batch.source_kind.value,
                "matched": batch.portfolio_matched,
                "expected": batch.portfolio_expected,
                "source_rows": batch.source_rows,
            }
            for batch in session.scalars(
                select(AssessmentTrendImport).where(AssessmentTrendImport.removed_at.is_(None))
            )
        ]
        if "assessment_trend_imports" in tables
        else [],
    }


def report_text(data):
    lines = [
        "BENCHMARK — DATA AVAILABILITY",
        "",
        "Suppressed means withheld by the source. Missing means the required input is not available. Neither means zero.",
        "A bounded value is a range such as <5%, not an exact percentage.",
        "School Index unavailable components are not automatically classified as suppressed.",
        "",
    ]
    lines.extend(
        f"{c['source']}: {c['count']} {c['unit']} — {c['status'].replace('_', ' ')}"
        for c in data["counts"]
    )
    lines.extend(["", "ASSESSMENT IMPORT MATCHING"])
    lines.extend(
        f"{b['filename']} | {', '.join(b['years'])} | {b['matched']}/{b['expected']} portfolio schools matched | {b['source_rows']} source rows"
        for b in data.get("assessment_imports", [])
    )
    lines.extend(
        [
            "",
            f"{data['context_headings']} contract headings are context, excluded from evaluable-goal totals.",
            "",
            "ITEMS NEEDING ATTENTION",
        ]
    )
    lines.extend(
        f"{r['source']} | {r['school']} | {r['building'] or 'Combined / school'} | {r['year']} | {r['metric']} | {r['population']} | {r['status'].replace('_', ' ')}\n{r['next_input']}\n"
        for r in data["rows"]
        if r["status"] != "reported"
    )
    lines.extend(
        [
            "LOCAL RUNTIME",
            "Data and configuration remain in the explicitly selected local workspace. Reports do not synchronize with other installations.",
        ]
    )
    return "\n".join(lines)
