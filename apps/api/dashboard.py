"""Read-only aggregate contracts for the M-STEP dashboard slice."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from statistics import median
from typing import Any, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session

from apps.api.goals import goal_evidence_response, goals_response
from database.models import (
    AssessmentResult,
    AttendanceRecord,
    DatasetVersion,
    DemographicRecord,
    District,
    EnrollmentRecord,
    School,
    StudentGroup,
)
from packages.importers.demo_snapshot import DEMO_DATASET
from packages.goals.revisions import published_goal_metadata

AVERAGE_LABEL = "Average across portfolio schools"
BUILDING_AVERAGE_LABEL = "Average across reported buildings"
BUILDING_SUM_LABEL = "Sum across portfolio buildings"
DEFAULT_YEAR = "2024-25"
DEFAULT_ASSESSMENT = "M-STEP"
DEFAULT_GROUP = "all_students"
DEFAULT_GRADE = "all"


@dataclass(frozen=True, slots=True)
class PortfolioOrganization:
    """One dashboard school identity backed by one or more official buildings."""

    id: UUID
    source_id: str
    name: str
    display_order: int
    buildings: tuple[tuple[School, District], ...]

    @property
    def building_ids(self) -> list[UUID]:
        """Return exact persisted building identifiers."""
        return [school.id for school, _ in self.buildings]

    @property
    def district(self) -> District:
        """Return the common district for this portfolio organization."""
        return self.buildings[0][1]


class DashboardStore:
    """Query the compact local snapshot without exposing source-level rows."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path.expanduser().resolve()
        self._engine: Engine | None = None

    def session(self) -> Session:
        """Return a snapshot session or an honest service-unavailable response."""
        if not self.database_path.is_file():
            raise HTTPException(
                status_code=503,
                detail=(
                    "Demo database is not built. Add portfolio configuration and build it first."
                ),
            )
        if self._engine is None:
            self._engine = create_engine(
                f"sqlite+pysqlite:///{self.database_path.as_posix()}",
                connect_args={"check_same_thread": False},
            )
        return Session(self._engine)


def create_dashboard_router(database_path: Path) -> APIRouter:
    """Create the versioned dashboard router for one snapshot path."""
    router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])
    store = DashboardStore(database_path)

    @router.get("/context")
    def context() -> dict[str, Any]:
        with store.session() as session:
            return _context(session)

    @router.get("/overview")
    def overview(
        assessment: str = DEFAULT_ASSESSMENT,
        group: str = DEFAULT_GROUP,
        grade: str = DEFAULT_GRADE,
        subject: str = "Math",
        year: str | None = None,
    ) -> dict[str, Any]:
        with store.session() as session:
            return _overview(
                session,
                assessment,
                group,
                grade,
                subject,
                year or _latest_assessment_year(session, assessment),
            )

    @router.get("/performance")
    def performance(
        assessment: str = DEFAULT_ASSESSMENT,
        subject: str = "Math",
        grade: str = DEFAULT_GRADE,
        group: str = DEFAULT_GROUP,
        year: str | None = None,
        school_ids: str | None = None,
    ) -> dict[str, Any]:
        selected = _parse_school_ids(school_ids, maximum=None)
        with store.session() as session:
            return _performance(
                session,
                assessment,
                subject,
                grade,
                group,
                year or _latest_assessment_year(session, assessment),
                selected,
            )

    @router.get("/schools/{school_id}")
    def school_detail(
        school_id: UUID,
        assessment: str = DEFAULT_ASSESSMENT,
        subject: str = "Math",
        grade: str = DEFAULT_GRADE,
        year: str = DEFAULT_YEAR,
    ) -> dict[str, Any]:
        with store.session() as session:
            return _school_detail(session, school_id, assessment, subject, grade, year)

    @router.get("/compare")
    def compare(
        school_ids: str = Query(..., min_length=1),
        assessment: str = DEFAULT_ASSESSMENT,
        subject: str = "Math",
        grade: str = DEFAULT_GRADE,
        group: str = DEFAULT_GROUP,
        year: str = DEFAULT_YEAR,
    ) -> dict[str, Any]:
        selected = _parse_school_ids(school_ids, maximum=4)
        with store.session() as session:
            return _compare(session, selected, assessment, subject, grade, group, year)

    @router.get("/goals")
    def goals(kind: Literal["authorizer", "micip"]) -> dict[str, Any]:
        with store.session() as session:
            return goals_response(session, kind)

    @router.get("/goals/{goal_id}/evidence")
    def goal_evidence(goal_id: str) -> dict[str, Any]:
        with store.session() as session:
            return goal_evidence_response(session, goal_id)

    return router


def _latest_assessment_year(session: Session, assessment: str) -> str:
    version = _version(session)
    return (
        session.scalar(
            select(AssessmentResult.school_year)
            .where(
                AssessmentResult.dataset_version_id == version.id,
                AssessmentResult.assessment_name == assessment,
            )
            .order_by(AssessmentResult.school_year.desc())
            .limit(1)
        )
        or version.school_year
        or DEFAULT_YEAR
    )


def _context(session: Session) -> dict[str, Any]:
    version = _version(session)
    years = sorted(
        {
            year
            for model in (AssessmentResult, AttendanceRecord, EnrollmentRecord, DemographicRecord)
            for year in session.scalars(
                select(model.school_year).where(model.dataset_version_id == version.id).distinct()
            )
        },
        reverse=True,
    )
    organizations = _portfolio_organizations(session, version)
    schools = _schools(organizations)
    dimensions = session.execute(
        select(
            AssessmentResult.assessment_name,
            AssessmentResult.subject,
            AssessmentResult.grade_level,
        )
        .where(
            AssessmentResult.dataset_version_id == version.id,
            AssessmentResult.school_year == (version.school_year or DEFAULT_YEAR),
            AssessmentResult.grade_level.is_not(None),
        )
        .distinct()
        .order_by(
            AssessmentResult.assessment_name,
            AssessmentResult.subject,
            AssessmentResult.grade_level,
        )
    ).all()
    assessments = sorted({assessment for assessment, _, _ in dimensions})
    subjects = sorted({subject for _, subject, _ in dimensions})
    grades = sorted({grade for _, _, grade in dimensions})
    groups = session.execute(
        select(StudentGroup.code, StudentGroup.name).order_by(StudentGroup.name)
    ).all()
    metadata = version.metadata_json or {}
    abbreviations = {
        m["portfolio_school_id"]: m.get("goal_school_key") for m in metadata.get("portfolio", [])
    }
    for organization, school in zip(organizations, schools, strict=True):
        school["abbreviation"] = abbreviations.get(organization.source_id)
    goal_metadata = published_goal_metadata(session, version)
    source_goal_metadata = metadata.get("goals") or {}
    from packages.configuration import load_evidence_links

    current_goals = [
        g
        for s in goal_metadata.get("schools", [])
        if s.get("portfolio_school_id") in {o.source_id for o in organizations}
        for g in s.get("authorizer_goals", [])
    ]
    context_plans = {
        m["goal_id"]: m for m in load_evidence_links().mappings if m["kind"] == "context"
    }
    context_ids = {
        g["id"]
        for g in current_goals
        if g["id"] in context_plans
        and context_plans[g["id"]]["wording_sha256"]
        == hashlib.sha256((g["title"] + "\n" + g["description"]).encode()).hexdigest()
    }
    assessment_years = {}
    for assessment, year in session.execute(
        select(AssessmentResult.assessment_name, AssessmentResult.school_year)
        .where(AssessmentResult.dataset_version_id == version.id)
        .distinct()
    ):
        assessment_years.setdefault(assessment, []).append(year)
    assessment_years = {
        a: sorted(set(values), reverse=True) for a, values in assessment_years.items()
    }
    return {
        "portfolio": {
            "name": metadata.get("portfolio_title", "Benchmark Portfolio"),
            "calculation_label": AVERAGE_LABEL,
            "school_count": len(schools),
            "building_count": sum(len(item.buildings) for item in organizations),
        },
        "year": version.school_year or DEFAULT_YEAR,
        "years": years or [version.school_year or DEFAULT_YEAR],
        "assessment_years": assessment_years,
        "defaults": {
            "assessment": DEFAULT_ASSESSMENT,
            "group": DEFAULT_GROUP,
            "grade": DEFAULT_GRADE,
            "year": version.school_year or DEFAULT_YEAR,
        },
        "schools": schools,
        "filters": {
            "assessments": assessments,
            "subjects": subjects,
            "grades": grades,
            "groups": [{"code": code, "name": name} for code, name in groups],
            "dimensions": [
                {"assessment": assessment, "subject": subject, "grade": grade}
                for assessment, subject, grade in dimensions
            ],
        },
        "source": {
            "file_name": Path(version.source).name,
            "checksum": version.checksum[:12],
            "imported_at": version.imported_at,
            "validation_status": metadata.get("validation_status", "unknown"),
            "freshness_label": ", ".join(years) if years else version.school_year or DEFAULT_YEAR,
            "historical_data_available": len(years) > 1,
        },
        "goals": {
            "available": bool(goal_metadata),
            "source_file": goal_metadata.get("source_file")
            or source_goal_metadata.get("source_file"),
            "checksum": (str(goal_metadata.get("source_checksum", ""))[:12] or None),
            "linked_school_count": goal_metadata.get("linked_school_count", 0),
            "excluded_school_count": goal_metadata.get("excluded_school_count", 0),
            "authorizer_goal_count": sum(g["id"] not in context_ids for g in current_goals),
            "context_heading_count": sum(g["id"] in context_ids for g in current_goals),
            "supporting_target_count": goal_metadata.get("supporting_target_count", 0),
            "micip_goal_count": goal_metadata.get("micip_goal_count", 0),
            "rule_version": goal_metadata.get("rule_version"),
        },
    }


def _overview(
    session: Session,
    assessment: str,
    group_code: str,
    grade: str,
    subject: str,
    year: str,
) -> dict[str, Any]:
    version = _version(session)
    organizations = _portfolio_organizations(session, version)
    group_id = _group_id(session, group_code)
    all_group_id = _group_id(session, DEFAULT_GROUP)
    kpis = [
        _assessment_kpi(
            session, organizations, all_group_id, version.id, year, assessment, "ELA", grade
        ),
        _assessment_kpi(
            session, organizations, all_group_id, version.id, year, assessment, "Math", grade
        ),
        _fact_kpi(
            session,
            AttendanceRecord,
            "attendance_rate",
            organizations,
            all_group_id,
            version.id,
            year,
            "attendance",
            "Attendance",
        ),
        _fact_kpi(
            session,
            DemographicRecord,
            "economically_disadvantaged_rate",
            organizations,
            all_group_id,
            version.id,
            year,
            "economic_disadvantage",
            "Economic disadvantage",
            grade=DEFAULT_GRADE,
        ),
    ]
    performance = _organization_assessment_values(
        session, organizations, group_id, version.id, year, assessment, subject, grade
    )
    economic_need = _organization_fact_values(
        session,
        DemographicRecord,
        "economically_disadvantaged_rate",
        organizations,
        all_group_id,
        version.id,
        year,
        grade=DEFAULT_GRADE,
    )
    state_performance = _state_assessment(
        session, group_id, version.id, year, assessment, subject, grade
    )
    need_values = [item["value"] for item in economic_need.values() if item["value"] is not None]
    median_need = median(need_values) if need_values else None
    school_rows: list[dict[str, Any]] = []
    for organization in organizations:
        result = performance.get(organization.id, _missing_value())
        need = economic_need.get(organization.id, _missing_value())
        delta = _delta(result["value"], state_performance["value"])
        school_rows.append(
            {
                "school_id": str(organization.id),
                "school_name": organization.name,
                "district_name": organization.district.name,
                "proficiency": result,
                "economic_disadvantage": need,
                "state_delta": delta,
            }
        )
    comparable: list[dict[str, Any]] = [
        row for row in school_rows if row["state_delta"] is not None
    ]
    gaps = [row for row in comparable if row["state_delta"] < 0]
    highlights = [row for row in comparable if row["state_delta"] > 0]
    return {
        "context": _filter_context(assessment, subject, grade, group_code, year),
        "kpis": kpis,
        "scatterplot": {
            "points": [
                {
                    "school_id": row["school_id"],
                    "school_name": row["school_name"],
                    "x": row["economic_disadvantage"]["value"],
                    "y": row["proficiency"]["value"],
                    "x_status": row["economic_disadvantage"]["status"],
                    "y_status": row["proficiency"]["status"],
                }
                for row in school_rows
            ],
            "state_proficiency": state_performance,
            "portfolio_need_median": median_need,
        },
        "largest_gaps": sorted(gaps, key=lambda row: row["state_delta"])[:3],
        "positive_highlights": sorted(highlights, key=lambda row: row["state_delta"], reverse=True)[
            :3
        ],
        "schools": school_rows,
        "methodology": _methodology(),
    }


def _performance(
    session: Session,
    assessment: str,
    subject: str,
    grade: str,
    group_code: str,
    year: str,
    selected: list[UUID],
) -> dict[str, Any]:
    version = _version(session)
    organizations = _portfolio_organizations(session, version)
    valid_ids = {item.id for item in organizations}
    _validate_selected(selected, valid_ids)
    selected_organizations = (
        [item for item in organizations if item.id in selected] if selected else organizations
    )
    group_id = _group_id(session, group_code)
    values = _organization_assessment_values(
        session,
        selected_organizations,
        group_id,
        version.id,
        year,
        assessment,
        subject,
        grade,
    )
    state = _state_assessment(session, group_id, version.id, year, assessment, subject, grade)
    school_results = [
        {
            "school_id": str(item.id),
            "school_name": item.name,
            **values.get(item.id, _missing_value()),
        }
        for item in selected_organizations
    ]
    reported = [item["value"] for item in school_results if item["value"] is not None]
    return {
        "context": _filter_context(assessment, subject, grade, group_code, year),
        "comparisons": {
            "schools": school_results,
            "portfolio": _aggregate_value(reported, len(school_results) - len(reported)),
            "michigan": state,
        },
        "heatmap": _heatmap(
            session, selected_organizations, group_id, version.id, year, assessment
        ),
        "subgroups": _subgroups(
            session, selected_organizations, version.id, year, assessment, subject, grade
        ),
        "suppression": _suppression_summary(school_results),
        "methodology": _methodology(),
    }


def _school_detail(
    session: Session,
    school_id: UUID,
    assessment: str,
    subject: str,
    grade: str,
    year: str,
) -> dict[str, Any]:
    version = _version(session)
    organizations = _portfolio_organizations(session, version)
    organization = next((item for item in organizations if item.id == school_id), None)
    if organization is None:
        raise HTTPException(status_code=404, detail="School is not in the configured portfolio")
    all_group_id = _group_id(session, DEFAULT_GROUP)
    metrics = {
        "enrollment": _organization_fact_values(
            session,
            EnrollmentRecord,
            "enrollment_count",
            [organization],
            all_group_id,
            version.id,
            year,
            grade=DEFAULT_GRADE,
            sum_values=True,
        )[organization.id],
        "attendance": _organization_fact_values(
            session,
            AttendanceRecord,
            "attendance_rate",
            [organization],
            all_group_id,
            version.id,
            year,
        )[organization.id],
        "economic_disadvantage": _organization_fact_values(
            session,
            DemographicRecord,
            "economically_disadvantaged_rate",
            [organization],
            all_group_id,
            version.id,
            year,
            grade=DEFAULT_GRADE,
        )[organization.id],
        "ela_proficiency": _organization_assessment_values(
            session, [organization], all_group_id, version.id, year, assessment, "ELA", grade
        )[organization.id],
        "math_proficiency": _organization_assessment_values(
            session, [organization], all_group_id, version.id, year, assessment, "Math", grade
        )[organization.id],
    }
    portfolio_comparison = _performance(
        session, assessment, subject, grade, DEFAULT_GROUP, year, []
    )["comparisons"]
    comparison = {
        **portfolio_comparison,
        "schools": [
            item for item in portfolio_comparison["schools"] if item["school_id"] == str(school_id)
        ],
    }
    return {
        "school": {
            "id": str(organization.id),
            "name": organization.name,
            "code": ", ".join(school.school_code for school, _ in organization.buildings),
            "district_name": organization.district.name,
            "district_code": organization.district.district_code,
            "building_count": len(organization.buildings),
            "buildings": [
                {"name": school.name, "code": school.school_code}
                for school, _ in organization.buildings
            ],
        },
        "context": _filter_context(assessment, subject, grade, DEFAULT_GROUP, year),
        "metrics": metrics,
        "comparison": comparison,
        "heatmap": _heatmap(
            session,
            [organization],
            all_group_id,
            version.id,
            year,
            assessment,
        ),
        "subgroups": _subgroups(
            session, [organization], version.id, year, assessment, subject, grade
        ),
        "methodology": _methodology(),
    }


def _compare(
    session: Session,
    selected: list[UUID],
    assessment: str,
    subject: str,
    grade: str,
    group_code: str,
    year: str,
) -> dict[str, Any]:
    if not selected:
        raise HTTPException(status_code=422, detail="Select at least one school")
    version = _version(session)
    organizations = _portfolio_organizations(session, version)
    lookup = {item.id: item for item in organizations}
    _validate_selected(selected, set(lookup))
    all_group_id = _group_id(session, DEFAULT_GROUP)
    group_id = _group_id(session, group_code)
    selected_organizations = [lookup[school_id] for school_id in selected]
    performance = _organization_assessment_values(
        session,
        selected_organizations,
        group_id,
        version.id,
        year,
        assessment,
        subject,
        grade,
    )
    results = []
    for school_id in selected:
        organization = lookup[school_id]
        results.append(
            {
                "school_id": str(organization.id),
                "school_name": organization.name,
                "district_name": organization.district.name,
                "proficiency": performance.get(school_id, _missing_value()),
                "attendance": _organization_fact_values(
                    session,
                    AttendanceRecord,
                    "attendance_rate",
                    [organization],
                    all_group_id,
                    version.id,
                    year,
                )[organization.id],
                "economic_disadvantage": _organization_fact_values(
                    session,
                    DemographicRecord,
                    "economically_disadvantaged_rate",
                    [organization],
                    all_group_id,
                    version.id,
                    year,
                    grade=DEFAULT_GRADE,
                )[organization.id],
                "enrollment": _organization_fact_values(
                    session,
                    EnrollmentRecord,
                    "enrollment_count",
                    [organization],
                    all_group_id,
                    version.id,
                    year,
                    grade=DEFAULT_GRADE,
                    sum_values=True,
                )[organization.id],
            }
        )
    state = _state_assessment(session, group_id, version.id, year, assessment, subject, grade)
    return {
        "context": _filter_context(assessment, subject, grade, group_code, year),
        "schools": results,
        "michigan": state,
        "ranking_applied": False,
        "methodology": _methodology(),
    }


def _assessment_kpi(
    session: Session,
    organizations: list[PortfolioOrganization],
    group_id: UUID,
    version_id: UUID,
    year: str,
    assessment: str,
    subject: str,
    grade: str,
) -> dict[str, Any]:
    values = _organization_assessment_values(
        session, organizations, group_id, version_id, year, assessment, subject, grade
    )
    state = _state_assessment(session, group_id, version_id, year, assessment, subject, grade)
    reported = [item["value"] for item in values.values() if item["value"] is not None]
    result = _aggregate_value(reported, len(organizations) - len(reported))
    return {
        "id": f"{subject.casefold()}_proficiency",
        "label": f"{subject} proficiency",
        **result,
        "michigan": state,
        "delta": _delta(result["value"], state["value"]),
        "unit": "percent",
    }


def _fact_kpi(
    session: Session,
    model: type[Any],
    field: str,
    organizations: list[PortfolioOrganization],
    group_id: UUID,
    version_id: UUID,
    year: str,
    key: str,
    label: str,
    *,
    grade: str | None = None,
) -> dict[str, Any]:
    values = _organization_fact_values(
        session, model, field, organizations, group_id, version_id, year, grade=grade
    )
    state = _state_fact(session, model, field, group_id, version_id, year, grade=grade)
    reported = [item["value"] for item in values.values() if item["value"] is not None]
    result = _aggregate_value(reported, len(organizations) - len(reported))
    return {
        "id": key,
        "label": label,
        **result,
        "michigan": state,
        "delta": _delta(result["value"], state["value"]),
        "unit": "percent",
    }


def _assessment_by_school(
    session: Session,
    school_ids: list[UUID],
    group_id: UUID,
    version_id: UUID,
    year: str,
    assessment: str,
    subject: str,
    grade: str,
) -> dict[UUID, dict[str, Any]]:
    if not school_ids:
        return {}
    rows = session.scalars(
        select(AssessmentResult).where(
            AssessmentResult.dataset_version_id == version_id,
            AssessmentResult.school_id.in_(school_ids),
            AssessmentResult.student_group_id == group_id,
            AssessmentResult.school_year == year,
            AssessmentResult.assessment_name == assessment,
            AssessmentResult.subject == subject,
            AssessmentResult.grade_level == grade,
        )
    ).all()
    return {
        row.school_id: _source_value(row, "percent_proficient")
        for row in rows
        if row.school_id is not None
    }


def _fact_by_school(
    session: Session,
    model: type[Any],
    field: str,
    school_ids: list[UUID],
    group_id: UUID,
    version_id: UUID,
    year: str,
    *,
    grade: str | None = None,
) -> dict[UUID, dict[str, Any]]:
    if not school_ids:
        return {}
    query = select(model).where(
        model.dataset_version_id == version_id,
        model.school_id.in_(school_ids),
        model.student_group_id == group_id,
        model.school_year == year,
    )
    if grade is not None:
        query = query.where(model.grade_level == grade)
    rows = session.scalars(query).all()
    return {row.school_id: _source_value(row, field) for row in rows if row.school_id is not None}


def _organization_assessment_values(
    session: Session,
    organizations: list[PortfolioOrganization],
    group_id: UUID,
    version_id: UUID,
    year: str,
    assessment: str,
    subject: str,
    grade: str,
) -> dict[UUID, dict[str, Any]]:
    building_ids = [building_id for item in organizations for building_id in item.building_ids]
    values = _assessment_by_school(
        session, building_ids, group_id, version_id, year, assessment, subject, grade
    )
    result = {item.id: _organization_value(item, values) for item in organizations}
    return _imported_district_values(
        session,
        AssessmentResult,
        "percent_proficient",
        organizations,
        group_id,
        version_id,
        year,
        result,
        grade=grade,
        assessment=assessment,
        subject=subject,
    )


def _organization_fact_values(
    session: Session,
    model: type[Any],
    field: str,
    organizations: list[PortfolioOrganization],
    group_id: UUID,
    version_id: UUID,
    year: str,
    *,
    grade: str | None = None,
    sum_values: bool = False,
) -> dict[UUID, dict[str, Any]]:
    building_ids = [building_id for item in organizations for building_id in item.building_ids]
    values = _fact_by_school(
        session, model, field, building_ids, group_id, version_id, year, grade=grade
    )
    result = {
        item.id: _organization_value(item, values, sum_values=sum_values) for item in organizations
    }
    return _imported_district_values(
        session, model, field, organizations, group_id, version_id, year, result, grade=grade
    )


def _imported_district_values(
    session,
    model,
    field,
    organizations,
    group_id,
    version_id,
    year,
    result,
    *,
    grade=None,
    assessment=None,
    subject=None,
):
    """Use newly imported official district results without summing district and buildings."""
    import hashlib
    from packages.mi_school_data.service import _identity

    version = session.get(DatasetVersion, version_id)
    provenance = (version.metadata_json or {}).get("mi_school_data_fields", {}) if version else {}
    if not provenance:
        return result
    query = select(model).where(
        model.dataset_version_id == version_id,
        model.school_year == year,
        model.reporting_scope == "district",
        model.student_group_id == group_id,
    )
    if grade is not None:
        query = query.where(model.grade_level == grade)
    if assessment is not None:
        query = query.where(model.assessment_name == assessment, model.subject == subject)
    by_district = {item.district.id: item.id for item in organizations}
    for row in session.scalars(query):
        key = _identity(
            model.__tablename__,
            {column.key: getattr(row, column.key) for column in model.__table__.columns},
        )
        source = provenance.get(hashlib.sha256(repr(key).encode()).hexdigest() + ":" + field)
        if source and row.district_id in by_district:
            result[by_district[row.district_id]] = {
                **_source_value(row, field),
                "calculation_label": "Official district result",
                "source_filename": source["filename"],
                "source_year": year,
            }
    return result


def _single_assessment(
    session: Session,
    school_id: UUID,
    group_id: UUID,
    version_id: UUID,
    year: str,
    assessment: str,
    subject: str,
    grade: str,
) -> dict[str, Any]:
    return _assessment_by_school(
        session, [school_id], group_id, version_id, year, assessment, subject, grade
    ).get(school_id, _missing_value())


def _single_fact(
    session: Session,
    model: type[Any],
    field: str,
    school_id: UUID,
    group_id: UUID,
    version_id: UUID,
    year: str,
    *,
    grade: str | None = None,
) -> dict[str, Any]:
    return _fact_by_school(
        session, model, field, [school_id], group_id, version_id, year, grade=grade
    ).get(school_id, _missing_value())


def _state_assessment(
    session: Session,
    group_id: UUID,
    version_id: UUID,
    year: str,
    assessment: str,
    subject: str,
    grade: str,
) -> dict[str, Any]:
    row = session.scalar(
        select(AssessmentResult).where(
            AssessmentResult.dataset_version_id == version_id,
            AssessmentResult.reporting_scope == "statewide",
            AssessmentResult.student_group_id == group_id,
            AssessmentResult.school_year == year,
            AssessmentResult.assessment_name == assessment,
            AssessmentResult.subject == subject,
            AssessmentResult.grade_level == grade,
        )
    )
    return _source_value(row, "percent_proficient") if row else _missing_value()


def _state_fact(
    session: Session,
    model: type[Any],
    field: str,
    group_id: UUID,
    version_id: UUID,
    year: str,
    *,
    grade: str | None = None,
) -> dict[str, Any]:
    query = select(model).where(
        model.dataset_version_id == version_id,
        model.reporting_scope == "statewide",
        model.student_group_id == group_id,
        model.school_year == year,
    )
    if grade is not None:
        query = query.where(model.grade_level == grade)
    row = session.scalar(query)
    return _source_value(row, field) if row else _missing_value()


def _heatmap(
    session: Session,
    organizations: list[PortfolioOrganization],
    group_id: UUID,
    version_id: UUID,
    year: str,
    assessment: str,
) -> list[dict[str, Any]]:
    district_ids = [item.district.id for item in organizations]
    building_ids = [building_id for item in organizations for building_id in item.building_ids]
    dimensions = session.execute(
        select(AssessmentResult.subject, AssessmentResult.grade_level)
        .where(
            AssessmentResult.dataset_version_id == version_id,
            AssessmentResult.school_year == year,
            AssessmentResult.student_group_id == group_id,
            AssessmentResult.assessment_name == assessment,
            (
                AssessmentResult.school_id.in_(building_ids)
                | AssessmentResult.district_id.in_(district_ids)
            ),
            AssessmentResult.grade_level.is_not(None),
        )
        .distinct()
    ).all()
    cells = []
    for subject, grade in sorted(dimensions):
        values = _organization_assessment_values(
            session, organizations, group_id, version_id, year, assessment, subject, grade
        )
        cell_values = list(values.values())
        reported = [value["value"] for value in cell_values if value["value"] is not None]
        result = (
            cell_values[0]
            if len(organizations) == 1
            else _aggregate_value(reported, len(organizations) - len(reported))
        )
        state = _state_assessment(session, group_id, version_id, year, assessment, subject, grade)
        cells.append(
            {
                "subject": subject,
                "grade": grade,
                **result,
                "michigan": state,
                "state_delta": _delta(result["value"], state["value"]),
            }
        )
    return cells


def _subgroups(
    session: Session,
    organizations: list[PortfolioOrganization],
    version_id: UUID,
    year: str,
    assessment: str,
    subject: str,
    grade: str,
) -> list[dict[str, Any]]:
    building_ids = [building_id for item in organizations for building_id in item.building_ids]
    district_ids = [item.district.id for item in organizations]
    groups = session.execute(
        select(StudentGroup.id, StudentGroup.code, StudentGroup.name)
        .join(AssessmentResult, AssessmentResult.student_group_id == StudentGroup.id)
        .where(
            AssessmentResult.dataset_version_id == version_id,
            AssessmentResult.school_year == year,
            AssessmentResult.assessment_name == assessment,
            AssessmentResult.subject == subject,
            AssessmentResult.grade_level == grade,
            (
                AssessmentResult.school_id.in_(building_ids)
                | AssessmentResult.district_id.in_(district_ids)
            ),
        )
        .distinct()
        .order_by(StudentGroup.name)
    ).all()
    output = []
    for group_id, code, name in groups:
        values = list(
            _organization_assessment_values(
                session, organizations, group_id, version_id, year, assessment, subject, grade
            ).values()
        )
        reported = [value["value"] for value in values if value["value"] is not None]
        result = (
            values[0]
            if len(organizations) == 1 and values
            else _aggregate_value(reported, len(organizations) - len(reported))
        )
        state = _state_assessment(session, group_id, version_id, year, assessment, subject, grade)
        output.append(
            {
                "group_code": code,
                "group_name": name,
                **result,
                "michigan": state,
                "state_delta": _delta(result["value"], state["value"]),
            }
        )
    return output


def _source_value(row: Any, field: str) -> dict[str, Any]:
    value = getattr(row, field)
    statuses = row.source_value_statuses or {}
    marker = statuses.get(field)
    if value is None:
        return {
            "value": None,
            "status": "bounded"
            if marker and marker.endswith("%")
            else "suppressed"
            if marker
            else "unavailable",
            "source_marker": marker,
            "explanation": f"The imported source record withholds {field.replace('_', ' ')} ({marker}). No exact value or student count is inferred."
            if marker
            else f"A matching imported source record exists, but {field.replace('_', ' ')} is not supplied. The source does not establish suppression or applicability. Check the corresponding source workbook in Data Status.",
        }
    return {"value": _number(value), "status": "reported", "source_marker": None}


def _aggregate_value(values: Iterable[float], suppressed_count: int) -> dict[str, Any]:
    reported = list(values)
    return {
        "value": round(sum(reported) / len(reported), 2) if reported else None,
        "status": "reported" if reported else "unavailable",
        "source_marker": None,
        "calculation_label": AVERAGE_LABEL,
        "schools_included": len(reported),
        "schools_suppressed_or_unavailable": suppressed_count,
    }


def _organization_value(
    organization: PortfolioOrganization,
    building_values: dict[UUID, dict[str, Any]],
    *,
    sum_values: bool = False,
) -> dict[str, Any]:
    values = [
        building_values.get(building_id, _missing_value())
        for building_id in organization.building_ids
    ]
    if len(values) == 1:
        return values[0]
    reported = [value["value"] for value in values if value["value"] is not None]
    suppressed = [value for value in values if value["status"] == "suppressed"]
    if reported:
        value = sum(reported) if sum_values else round(sum(reported) / len(reported), 2)
        status = "reported"
        marker = None
    else:
        value = None
        status = "suppressed" if suppressed else "unavailable"
        markers = {item["source_marker"] for item in suppressed if item["source_marker"]}
        marker = next(iter(markers)) if len(markers) == 1 else ("Multiple" if markers else None)
    return {
        "value": value,
        "status": status,
        "source_marker": marker,
        "calculation_label": BUILDING_SUM_LABEL if sum_values else BUILDING_AVERAGE_LABEL,
        "buildings_included": len(reported),
        "buildings_suppressed_or_unavailable": len(values) - len(reported),
    }


def _missing_value() -> dict[str, Any]:
    return {
        "value": None,
        "status": "unavailable",
        "source_marker": None,
        "explanation": "No matching building or statewide record is loaded for the selected year, assessment, subject, grade and student group. Check the K–12 source workbook and official building codes in Data Status. This is not proof of suppression.",
    }


def _number(value: Decimal | int | float) -> float:
    return float(value)


def _delta(value: float | None, comparison: float | None) -> float | None:
    if value is None or comparison is None:
        return None
    return round(value - comparison, 2)


def _group_id(session: Session, code: str) -> UUID:
    group_id = session.scalar(select(StudentGroup.id).where(StudentGroup.code == code))
    if group_id is None:
        raise HTTPException(status_code=422, detail=f"Unknown student group: {code}")
    return group_id


def _version(session: Session) -> DatasetVersion:
    version = session.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.dataset == DEMO_DATASET)
        .order_by(DatasetVersion.imported_at.desc())
    )
    if version is None:
        raise HTTPException(status_code=503, detail="Demo database has no completed dataset")
    return version


def _portfolio_organizations(
    session: Session, version: DatasetVersion
) -> list[PortfolioOrganization]:
    rows = session.execute(
        select(School, District)
        .join(District, School.district_id == District.id)
        .order_by(School.name)
    ).all()
    building_lookup = {
        (district.district_code, school.school_code): (school, district)
        for school, district in rows
    }
    configured = (version.metadata_json or {}).get("portfolio", [])
    grouped: dict[str, dict[str, Any]] = {}
    for item in configured:
        district_code = str(item["district_code"])
        building_code = str(item["building_code"])
        source_id = str(item.get("portfolio_school_id") or f"{district_code}-{building_code}")
        building = building_lookup.get((district_code, building_code))
        if building is None:
            continue
        group = grouped.setdefault(
            source_id,
            {
                "name": item.get("portfolio_school_name"),
                "display_order": int(item.get("display_order", 999999)),
                "buildings": [],
            },
        )
        if item.get("portfolio_school_name"):
            group["name"] = item["portfolio_school_name"]
        group["buildings"].append(building)
    organizations = []
    for source_id, group in grouped.items():
        buildings = tuple(
            sorted(group["buildings"], key=lambda item: (item[0].name, item[0].school_code))
        )
        name = str(group["name"] or buildings[0][0].name)
        organizations.append(
            PortfolioOrganization(
                id=uuid5(NAMESPACE_URL, f"benchmark-portfolio:{source_id}"),
                source_id=source_id,
                name=name,
                display_order=group["display_order"],
                buildings=buildings,
            )
        )
    return sorted(organizations, key=lambda item: (item.display_order, item.name))


def _schools(organizations: list[PortfolioOrganization]) -> list[dict[str, Any]]:
    return [
        {
            "id": str(item.id),
            "name": item.name,
            "school_code": ", ".join(school.school_code for school, _ in item.buildings),
            "building_codes": [school.school_code for school, _ in item.buildings],
            "building_count": len(item.buildings),
            "district_name": item.district.name,
            "district_code": item.district.district_code,
            "display_order": item.display_order,
        }
        for item in organizations
    ]


def _parse_school_ids(value: str | None, maximum: int | None) -> list[UUID]:
    if value is None or not value.strip():
        return []
    try:
        selected = list(
            dict.fromkeys(UUID(item.strip()) for item in value.split(",") if item.strip())
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail="school_ids must contain UUIDs") from error
    if maximum is not None and len(selected) > maximum:
        raise HTTPException(status_code=422, detail=f"Select no more than {maximum} schools")
    return selected


def _validate_selected(selected: list[UUID], valid_ids: set[UUID]) -> None:
    if any(school_id not in valid_ids for school_id in selected):
        raise HTTPException(status_code=404, detail="A school is not in the configured portfolio")


def _filter_context(
    assessment: str, subject: str, grade: str, group: str, year: str
) -> dict[str, str]:
    return {
        "assessment": assessment,
        "subject": subject,
        "grade": grade,
        "group": group,
        "year": year,
    }


def _suppression_summary(results: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "reported": sum(result["status"] == "reported" for result in results),
        "suppressed": sum(result["status"] == "suppressed" for result in results),
        "unavailable": sum(result["status"] == "unavailable" for result in results),
    }


def _methodology() -> dict[str, Any]:
    return {
        "portfolio_calculation": AVERAGE_LABEL,
        "campus_aggregation": (
            "Multi-building schools use arithmetic averages across reported buildings; "
            "enrollment is summed. No tested-student weighting is inferred."
        ),
        "michigan_comparison": "Exact statewide source row",
        "suppression": "Suppressed and qualified values remain null; no estimate is inferred.",
        "history": "2024-25 only; trends are not yet available.",
    }
