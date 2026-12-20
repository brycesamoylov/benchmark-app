"""Read-only goal catalog, status, and multi-grain evidence queries."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import (
    AssessmentResult,
    AttendanceRecord,
    DatasetVersion,
    District,
    GraduationRecord,
    School,
    StudentGroup,
)
from packages.goals.revisions import published_goal_metadata
from packages.goals.nwea_evidence import authorizer_nwea_evidence
from packages.goals.evidence_links import AuthorizerEvidence
from packages.goals.rules import GoalEvaluationRule, GoalRuleComponent
from packages.importers.demo_snapshot import DEMO_DATASET

GoalKind = Literal["authorizer", "micip"]
GoalStatus = Literal["met", "not_met", "not_evaluated"]
_OPERATORS = {
    "gt": lambda value, target: value > target,
    "gte": lambda value, target: value >= target,
    "lt": lambda value, target: value < target,
    "lte": lambda value, target: value <= target,
    "eq": lambda value, target: value == target,
}
_OPERATOR_LABELS = {"gt": ">", "gte": "≥", "lt": "<", "lte": "≤", "eq": "="}


@dataclass(frozen=True, slots=True)
class GoalOrganization:
    """One goal-linked portfolio organization and its exact source entities."""

    id: UUID
    portfolio_school_id: str
    goal_school_key: str
    name: str
    contract_heading: str
    district: District
    buildings: tuple[School, ...]
    goal_record: dict[str, Any]


def goals_response(
    session: Session,
    kind: GoalKind,
    metadata_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the alphabetized goal catalog with current evaluation statuses."""
    version = _version(session)
    metadata = metadata_override or _goal_metadata(session, version)
    rules = _rules(metadata)
    organizations = _organizations(session, version, metadata)
    linked_sources = AuthorizerEvidence(session, version) if kind == "authorizer" else None
    schools = []
    all_goals: list[dict[str, Any]] = []
    goal_field = "authorizer_goals" if kind == "authorizer" else "micip_goals"
    for organization in sorted(organizations, key=lambda item: item.name.casefold()):
        goals = []
        context_headings = []
        for source_goal in organization.goal_record.get(goal_field, []):
            goal_id = str(source_goal["id"])
            status, reason = _evaluate_status(session, version, organization, rules.get(goal_id))
            goal = {
                **source_goal,
                "status": status,
                "status_label": _status_label(status),
                "status_reason": reason,
                "evaluation": _rule_summary(rules.get(goal_id)),
                "evidence_available": goal_id in rules,
                "nwea_evidence": authorizer_nwea_evidence(session, source_goal) if kind == "authorizer" else None,
            }
            if goal["nwea_evidence"] and goal_id not in rules:
                goal["status"] = goal["nwea_evidence"]["status"]
                goal["status_label"] = _status_label(goal["status"])
                goal["status_reason"] = goal["nwea_evidence"]["note"]
            if linked_sources:
                goal["linked_evidence"] = linked_sources.link(organization, source_goal)
                if goal_id not in rules:
                    linked_status = goal["linked_evidence"]["status"]
                    if linked_status is not None:
                        goal["status"] = linked_status
                        goal["status_label"] = _status_label(linked_status)
                    goal["status_reason"] = goal["linked_evidence"]["reason"]
            if goal.get("linked_evidence", {}).get("coverage") == "context":
                context_headings.append(goal)
                continue
            goals.append(goal)
            all_goals.append(goal)
        schools.append(
            {
                "id": str(organization.id),
                "portfolio_school_id": organization.portfolio_school_id,
                "goal_school_key": organization.goal_school_key,
                "name": organization.name,
                "contract_heading": organization.contract_heading,
                "goals": goals,
                "context_headings": context_headings,
                "supporting_targets": (
                    organization.goal_record.get("supporting_targets", [])
                    if kind == "authorizer"
                    else []
                ),
                "status_counts": _status_counts(goals),
            }
        )
    return {
        "kind": kind,
        "year": version.school_year,
        "schools": schools,
        "summary": {
            "schools": len(schools),
            "goals": len(all_goals),
            "statuses": _status_counts(all_goals),
            **({"context_headings": sum(len(s["context_headings"]) for s in schools)} if kind == "authorizer" else {}),
        },
        "source": {
            "file_name": metadata["source_file"],
            "checksum": str(metadata["source_checksum"])[:12],
            "linked_school_count": metadata["linked_school_count"],
            "excluded_school_count": metadata["excluded_school_count"],
            "rule_version": metadata["rule_version"],
        },
        "methodology": _methodology(),
        "data_inventory": linked_sources.inventory() if linked_sources else [],
        "evidence_coverage": {
            category: (sum(len(s["context_headings"]) for s in schools) if category == "context" else sum(g.get("linked_evidence", {}).get("coverage") == category for g in all_goals))
            for category in ("evaluated", "partial", "unavailable", "context", "needs_review")
        } if linked_sources else None,
    }


def goal_evidence_response(
    session: Session,
    goal_id: str,
    metadata_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return exact and derived evidence for one explicitly mapped goal."""
    version = _version(session)
    metadata = metadata_override or _goal_metadata(session, version)
    rules = _rules(metadata)
    rule = rules.get(goal_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="This goal has no verified evaluation rule")
    organizations = _organizations(session, version, metadata)
    organization = next(
        (
            item
            for item in organizations
            if any(
                goal["id"] == goal_id
                for field in ("authorizer_goals", "micip_goals")
                for goal in item.goal_record.get(field, [])
            )
        ),
        None,
    )
    if organization is None:
        raise HTTPException(status_code=404, detail="Goal is not in the configured portfolio")
    source_goal = next(
        goal
        for field in ("authorizer_goals", "micip_goals")
        for goal in organization.goal_record.get(field, [])
        if goal["id"] == goal_id
    )
    components = [
        _component_evidence(
            session,
            version,
            organization,
            component,
            official_grain=rule.evaluation_grain,
        )
        for component in rule.components
    ]
    status, reason = _status_from_components(rule, components)
    return {
        "goal": {
            **source_goal,
            "school_id": str(organization.id),
            "school_name": organization.name,
            "contract_heading": organization.contract_heading,
        },
        "status": status,
        "status_label": _status_label(status),
        "status_reason": reason,
        "evaluation_grain": rule.evaluation_grain,
        "calculation_label": rule.status_label,
        "combination": rule.combination,
        "components": components,
        "methodology": _methodology(),
    }


def _evaluate_status(
    session: Session,
    version: DatasetVersion,
    organization: GoalOrganization,
    rule: GoalEvaluationRule | None,
) -> tuple[GoalStatus, str]:
    if rule is None:
        return (
            "not_evaluated",
            "No verified evaluation rule and compatible data source are available yet.",
        )
    components = [
        _component_evidence(
            session,
            version,
            organization,
            component,
            official_grain=rule.evaluation_grain,
            comparisons=False,
        )
        for component in rule.components
    ]
    return _status_from_components(rule, components)


def _status_from_components(
    rule: GoalEvaluationRule, components: list[dict[str, Any]]
) -> tuple[GoalStatus, str]:
    if any(component["official_result"]["value"] is None for component in components):
        return (
            "not_evaluated",
            "The exact official result is unavailable, suppressed, or qualified.",
        )
    passed = [bool(component["passed"]) for component in components]
    is_met = all(passed) if rule.combination == "all" else any(passed)
    if is_met:
        return "met", "The latest verified official result satisfies the final target."
    return "not_met", "The latest verified official result does not satisfy the final target."


def _component_evidence(
    session: Session,
    version: DatasetVersion,
    organization: GoalOrganization,
    component: GoalRuleComponent,
    *,
    official_grain: str = "district",
    comparisons: bool = True,
) -> dict[str, Any]:
    group_id = _group_id(session, component.group)
    district = _metric_value(
        session,
        version,
        component,
        group_id,
        reporting_scope="district",
        district_id=organization.district.id,
    )
    building_results: list[dict[str, Any]] = [
        {
            "id": str(building.id),
            "name": _building_evidence_name(building.name, organization.name),
            "code": building.school_code,
            "result": _metric_value(
                session,
                version,
                component,
                group_id,
                reporting_scope="school",
                school_id=building.id,
            ),
        }
        for building in organization.buildings
    ]
    building_values = [
        item["result"]["value"] for item in building_results if item["result"]["value"] is not None
    ]
    portfolio = _aggregate_value(
        building_values,
        len(building_results) - len(building_values),
        "Average across reported portfolio buildings",
    )
    if official_grain == "portfolio":
        official = portfolio
    elif official_grain == "building" and len(building_results) == 1:
        official = building_results[0]["result"]
    elif official_grain == "building":
        official = {
            **_missing_value(),
            "calculation_label": "Building rules require a single-building portfolio school",
        }
    else:
        official = district
    value = official["value"]
    passed = _OPERATORS[component.operator](value, component.target) if value is not None else None
    output = {
        "id": component.id,
        "label": component.id.replace("_", " ").title(),
        "domain": component.domain,
        "metric": component.metric,
        "operator": component.operator,
        "operator_label": _OPERATOR_LABELS[component.operator],
        "target": component.target,
        "unit": component.unit,
        "passed": passed,
        "official_result": official,
        "dimensions": {
            "assessment": component.assessment,
            "subject": component.subject,
            "grade": component.grade,
            "group": component.group,
            "cohort_length": component.cohort_length,
            "year": version.school_year,
        },
    }
    if not comparisons:
        return output
    michigan = _metric_value(
        session,
        version,
        component,
        group_id,
        reporting_scope="statewide",
    )
    output["comparisons"] = {
        "district": district,
        "portfolio": portfolio,
        "buildings": building_results,
        "michigan": michigan,
    }
    return output


def _building_evidence_name(building_name: str, portfolio_name: str) -> str:
    """Remove the snapshot's portfolio suffix from an individual building label."""

    suffix = f" ({portfolio_name})"
    return building_name[: -len(suffix)] if building_name.endswith(suffix) else building_name


def _metric_value(
    session: Session,
    version: DatasetVersion,
    component: GoalRuleComponent,
    group_id: UUID,
    *,
    reporting_scope: str,
    district_id: UUID | None = None,
    school_id: UUID | None = None,
) -> dict[str, Any]:
    if component.domain == "assessment":
        model: Any = AssessmentResult
        conditions = [
            AssessmentResult.dataset_version_id == version.id,
            AssessmentResult.reporting_scope == reporting_scope,
            AssessmentResult.student_group_id == group_id,
            AssessmentResult.school_year == version.school_year,
            AssessmentResult.assessment_name == component.assessment,
            AssessmentResult.subject == component.subject,
            AssessmentResult.grade_level == component.grade,
        ]
        model_field = component.metric
    elif component.domain == "attendance":
        model = AttendanceRecord
        conditions = [
            AttendanceRecord.dataset_version_id == version.id,
            AttendanceRecord.reporting_scope == reporting_scope,
            AttendanceRecord.student_group_id == group_id,
            AttendanceRecord.school_year == version.school_year,
        ]
        model_field = component.metric
    else:
        model = GraduationRecord
        conditions = [
            GraduationRecord.dataset_version_id == version.id,
            GraduationRecord.reporting_scope == reporting_scope,
            GraduationRecord.student_group_id == group_id,
            GraduationRecord.school_year == version.school_year,
            GraduationRecord.cohort_length == component.cohort_length,
        ]
        model_field = component.metric
    if district_id is not None:
        conditions.append(model.district_id == district_id)
    if school_id is not None:
        conditions.append(model.school_id == school_id)
    row = session.scalars(select(model).where(*conditions)).first()
    return _source_value(row, model_field) if row is not None else _missing_value()


def _organizations(
    session: Session, version: DatasetVersion, goal_metadata: dict[str, Any]
) -> list[GoalOrganization]:
    rows = session.execute(select(School, District).join(District)).all()
    building_lookup = {
        (district.district_code, school.school_code): (school, district)
        for school, district in rows
    }
    portfolio_groups: dict[str, list[tuple[School, District]]] = {}
    for membership in (version.metadata_json or {}).get("portfolio", []):
        building = building_lookup.get(
            (str(membership["district_code"]), str(membership["building_code"]))
        )
        if building is not None:
            portfolio_groups.setdefault(str(membership["portfolio_school_id"]), []).append(building)
    organizations = []
    for goal_school in goal_metadata.get("schools", []):
        portfolio_school_id = str(goal_school["portfolio_school_id"])
        buildings = portfolio_groups.get(portfolio_school_id, [])
        if not buildings:
            continue
        district_ids = {district.id for _, district in buildings}
        if len(district_ids) != 1:
            raise HTTPException(
                status_code=503,
                detail="A goal-linked portfolio school spans multiple districts",
            )
        organizations.append(
            GoalOrganization(
                id=uuid5(NAMESPACE_URL, f"benchmark-portfolio:{portfolio_school_id}"),
                portfolio_school_id=portfolio_school_id,
                goal_school_key=str(goal_school["goal_school_key"]),
                name=str(goal_school["name"]),
                contract_heading=str(goal_school["contract_heading"]),
                district=buildings[0][1],
                buildings=tuple(sorted((school for school, _ in buildings), key=lambda x: x.name)),
                goal_record=goal_school,
            )
        )
    return organizations


def _rules(metadata: dict[str, Any]) -> dict[str, GoalEvaluationRule]:
    return {
        rule.goal_id: rule
        for rule in (GoalEvaluationRule.model_validate(item) for item in metadata.get("rules", []))
    }


def _goal_metadata(session: Session, version: DatasetVersion) -> dict[str, Any]:
    metadata = published_goal_metadata(session, version)
    if not isinstance(metadata, dict) or not metadata:
        raise HTTPException(
            status_code=503,
            detail="Goal catalog is not built into the demo snapshot",
        )
    return dict(metadata)


def _version(session: Session) -> DatasetVersion:
    version = session.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.dataset == DEMO_DATASET)
        .order_by(DatasetVersion.imported_at.desc())
    )
    if version is None:
        raise HTTPException(status_code=503, detail="Demo database has no completed dataset")
    return version


def _group_id(session: Session, code: str) -> UUID:
    group_id = session.scalar(select(StudentGroup.id).where(StudentGroup.code == code))
    if group_id is None:
        raise HTTPException(status_code=422, detail=f"Unknown student group: {code}")
    return group_id


def _source_value(row: Any, field: str) -> dict[str, Any]:
    value = getattr(row, field)
    marker = (row.source_value_statuses or {}).get(field)
    if value is None:
        return {
            "value": None,
            "status": "suppressed" if marker else "unavailable",
            "source_marker": marker,
        }
    return {"value": _number(value), "status": "reported", "source_marker": None}


def _aggregate_value(
    values: list[float], unavailable: int, calculation_label: str
) -> dict[str, Any]:
    return {
        "value": round(sum(values) / len(values), 2) if values else None,
        "status": "reported" if values else "unavailable",
        "source_marker": None,
        "calculation_label": calculation_label,
        "buildings_included": len(values),
        "buildings_suppressed_or_unavailable": unavailable,
    }


def _missing_value() -> dict[str, Any]:
    return {"value": None, "status": "unavailable", "source_marker": None}


def _number(value: Decimal | int | float) -> float:
    return float(value)


def _status_counts(goals: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "met": sum(goal["status"] == "met" for goal in goals),
        "not_met": sum(goal["status"] == "not_met" for goal in goals),
        "not_evaluated": sum(goal["status"] == "not_evaluated" for goal in goals),
    }


def _status_label(status: GoalStatus) -> str:
    return {"met": "Met", "not_met": "Not Met", "not_evaluated": "Not Evaluated"}[status]


def _rule_summary(rule: GoalEvaluationRule | None) -> dict[str, Any] | None:
    if rule is None:
        return None
    return {
        "grain": rule.evaluation_grain,
        "combination": rule.combination,
        "status_label": rule.status_label,
        "components": [
            {
                "id": component.id,
                "operator": component.operator,
                "operator_label": _OPERATOR_LABELS[component.operator],
                "target": component.target,
                "unit": component.unit,
            }
            for component in rule.components
        ],
    }


def _methodology() -> dict[str, str]:
    return {
        "status": (
            "Met or Not Met compares the latest verified official result with the final target. "
            "It does not estimate whether a future goal is on track."
        ),
        "not_evaluated": (
            "Goals without an explicit verified rule, compatible grain, and reported value remain "
            "Not Evaluated."
        ),
        "grain": (
            "The rule-specific official grain determines status. Building, portfolio-building, "
            "and Michigan values are comparison evidence only."
        ),
        "suppression": "Suppressed and qualified results remain null and are never estimated.",
    }
