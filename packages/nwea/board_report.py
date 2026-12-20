"""Format existing school history for board reports without recalculating metrics."""

import re
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, inspect
from sqlalchemy.orm import Session

from database.models import NWEAAggregate, NWEASeason, NWEASubject, School, District
from packages.nwea.service import METRIC_FIELDS, school_history_response, _latest_dataset

YEAR_COLORS = ("#753448", "#287C78", "#BB8228", "#4C6BA0", "#795A91", "#546653")
REPORT_METRICS = [
    {
        "key": "median_growth",
        "label": "Median Growth",
        "name": "Median Growth Percentile",
        "definition": "middle student's growth ranking",
    },
    {
        "key": "percent_meeting_growth",
        "label": "Percent Meeting",
        "name": "Percent Meeting Target",
        "definition": "percentage of students meeting their projected growth target for the period",
    },
    {
        "key": "average_achievement_percentile",
        "label": "Average Achievement",
        "name": "Average Achievement Percentile",
        "definition": "average national rank of all students tested",
    },
]


def grade_label(levels: list[str]) -> str | None:
    """Format known directory grades only, never infer a school's grade span from test records."""
    order = {"PK": -1, "K": 0, **{str(n): n for n in range(1, 13)}}
    normalized = {str(level).strip().upper() for level in levels}
    normalized = {'K' if g in {'KG', 'KG-PART', 'DEVK', '0', '00'} else str(int(g)) if g.isdigit() else g for g in normalized}
    if not normalized:
        return None
    if not normalized <= order.keys():
        return ", ".join(sorted(normalized))
    grades = sorted(normalized, key=lambda value: order[value])
    if len(grades) > 1 and order[grades[-1]] - order[grades[0]] == len(grades) - 1:
        return f"{grades[0]}-{grades[-1]}"
    return ", ".join(grades)


def index_grades(session, school_id):
    """Reuse official code-matched grades served; these do not filter test results."""
    if not inspect(session.get_bind()).has_table('school_index_imports'):
        return None, None
    school = session.get(School, school_id)
    version = _latest_dataset(session)
    if school is None or version is None:
        return None, None
    district = session.get(District, school.district_id)
    members = (version.metadata_json or {}).get('portfolio', [])
    member = next((m for m in members if str(m.get('district_code')) == district.district_code
                   and str(m.get('building_code')) == school.school_code), None)
    if not member:
        return None, None
    from packages.school_index.service import overview_response
    index = overview_response(session)
    group = next((g for g in index['groups'] if g['portfolio_school_id'] == member['portfolio_school_id']), {})
    levels = [v.strip() for b in group.get('buildings', []) if not b.get('closed') for v in (b.get('grades') or '').split(',') if v.strip()]
    return grade_label(levels), index['selection']['school_year']


def board_report(
    session: Session,
    *,
    school_id: UUID,
    season: NWEASeason,
    years: list[int] | None = None,
    subjects: list[NWEASubject] | None = None,
    grades: str | None = None,
) -> dict[str, Any]:
    """Use the same canonical school identity and scalar values as the Schools tab."""
    selected_subjects = list(dict.fromkeys(subjects or [NWEASubject.ELA, NWEASubject.MATH]))
    if not selected_subjects:
        raise HTTPException(status_code=422, detail="Select Reading, Math, or both")
    history = school_history_response(session, school_id, include_former=True)
    school = history["school"]
    if school is None or school["id"] != str(school_id):
        raise HTTPException(status_code=404, detail="Report school was not found")
    records = {
        (row["year"], row["subject"]): row
        for row in history["history"]
        if row["season"] == season.value
    }
    school_available = sorted({year for year, subject in records if subject in selected_subjects})
    available = sorted(set(session.scalars(select(NWEAAggregate.year)).all()))
    complete = [
        year
        for year in school_available
        if all(
            all(records.get((year, subject), {}).get(key) is not None for key in METRIC_FIELDS)
            for subject in selected_subjects
        )
    ]
    # Prefer complete comparisons, then fill remaining slots with recent partial years.
    defaults = complete[-3:]
    defaults = sorted(
        defaults
        + [year for year in reversed(school_available) if year not in defaults][
            : max(0, 3 - len(defaults))
        ]
    )
    selected_years = sorted(set(years)) if years is not None else defaults
    if years is not None and (not selected_years or len(selected_years) > 6):
        raise HTTPException(status_code=422, detail="Select between one and six years")
    if any(year < 2000 or year > 2100 for year in selected_years):
        raise HTTPException(status_code=422, detail="Report years must be between 2000 and 2100")
    year_label = (
        f"{selected_years[0]}-{selected_years[-1]}"
        if len(selected_years) > 1
        and selected_years[-1] - selected_years[0] == len(selected_years) - 1
        else ", ".join(str(year) for year in selected_years)
    ) or "No data"
    abbreviation = school.get("abbreviation") or school["school_code"]
    season_name = season.value.title()
    warnings = []
    charts = []
    incomplete: dict[str, list[int]] = {}
    for subject in selected_subjects:
        label = "Reading" if subject == NWEASubject.ELA else "Math"
        series = []
        for year in selected_years:
            row = records.get((year, subject), {})
            values = {key: row.get(key) for key in METRIC_FIELDS}
            missing = [
                metric["label"] for metric in REPORT_METRICS if values[metric["key"]] is None
            ]
            if missing:
                incomplete.setdefault(label, []).append(year)
                warnings.append(f"{year} {label}: unavailable - {', '.join(missing)}.")
            series.append(
                {"year": year, "color": YEAR_COLORS[year % len(YEAR_COLORS)], "values": values}
            )
        charts.append(
            {
                "subject": subject.value,
                "label": label,
                "title": f"{abbreviation} NWEA {label} Comparison {season_name} {year_label}",
                "series": series,
            }
        )
    served_grades, grade_year = index_grades(session, school_id)
    directory_grades = served_grades or grade_label(school.get("grade_levels", []))
    display_grades = (grades or "").strip() or directory_grades
    if not display_grades:
        warnings.insert(
            0, "School grade range is unavailable. Enter a verified grade label if needed."
        )
    if not selected_years:
        warnings.append("No NWEA data is available for this school, season, and subject selection.")
    filename_years = "-".join(str(year) for year in selected_years)
    if len(selected_years) > 1 and "," not in year_label:
        filename_years = year_label
    safe_abbreviation = re.sub(r"[^A-Za-z0-9_-]", "", abbreviation) or school["school_code"]
    can_export = bool(selected_years) and any(
        records.get((year, subject), {}).get(key) is not None
        for year in selected_years
        for subject in selected_subjects
        for key in METRIC_FIELDS
    )
    return {
        "school": school,
        "abbreviation": abbreviation,
        "grades": display_grades,
        "grades_source": "report entry" if (grades or "").strip() else f"School Index {grade_year}" if served_grades else "school directory",
        "season": season.value,
        "season_label": season_name,
        "years": selected_years,
        "year_label": year_label,
        "available_years": available,
        "complete_years": complete,
        "subjects": [subject.value for subject in selected_subjects],
        "metrics": REPORT_METRICS,
        "charts": charts,
        "warnings": warnings,
        "incomplete_summary": "; ".join(
            f"{label} ({', '.join(str(year) for year in missing_years)})"
            for label, missing_years in incomplete.items()
        ),
        "testing_note": f"Growth based on Fall to {season_name} testing",
        "scale_note": "Percentile metrics are ranks; only Percent Meeting Target is a percentage.",
        "source_note": "Source: imported NWEA school aggregates. Years are academic ending years." + (f" Grades served: School Index {grade_year}; results retain imported grade coverage." if served_grades and not (grades or "").strip() else ""),
        "filename": f"{safe_abbreviation}_NWEA_{season_name}_{filename_years}_Board_Report.pdf",
        "can_export": can_export,
    }
