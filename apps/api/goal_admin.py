"""Local goal-catalog administration with draft, publish, and rollback workflows."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session

from apps.api.goals import goal_evidence_response, goals_response
from apps.api.core.access import audit_actor, current_identity
from database.models import (
    AssessmentResult,
    DatasetVersion,
    GoalCatalogRevision,
    GoalRevisionStatus,
    StudentGroup,
)
from packages.goals.revisions import latest_goal_revision_number, published_goal_metadata
from packages.goals.rules import GoalEvaluationRule
from packages.importers.demo_snapshot import DEMO_DATASET

_ALLOWED_METRICS = {
    "assessment": {
        "tested_count": ("Students tested", "count"),
        "proficient_count": ("Students proficient", "count"),
        "participation_rate": ("Participation rate", "percent"),
        "average_scale_score": ("Average scale score", "count"),
        "percent_proficient": ("Percent proficient", "percent"),
    },
    "attendance": {
        "attendance_rate": ("Attendance rate", "percent"),
        "chronic_absenteeism_rate": ("Chronic absenteeism rate", "percent"),
        "students_count": ("Students", "count"),
        "chronically_absent_count": ("Chronically absent students", "count"),
    },
    "graduation": {
        "cohort_count": ("Cohort students", "count"),
        "graduate_count": ("Graduates", "count"),
        "graduation_rate": ("Graduation rate", "percent"),
    },
}


class GoalSourceInput(BaseModel):
    """Editable source wording for one authorizer or MICIP goal."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=3, max_length=150)
    ordinal: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=500)
    description: str = Field(min_length=1)


class GoalSchoolInput(BaseModel):
    """Editable goal collections for one fixed portfolio organization."""

    model_config = ConfigDict(extra="forbid")

    portfolio_school_id: str
    goal_school_key: str
    name: str
    contract_heading: str
    authorizer_goals: list[GoalSourceInput]
    supporting_targets: list[GoalSourceInput]
    micip_goals: list[GoalSourceInput]


class GoalDraftInput(BaseModel):
    """Complete atomic draft payload submitted by the administration screen."""

    model_config = ConfigDict(extra="forbid")

    schools: list[GoalSchoolInput]
    rules: list[GoalEvaluationRule]
    note: str = Field(default="", max_length=1000)


class GoalAdminStore:
    """Open writable sessions against one compact local dashboard database."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path.expanduser().resolve()
        self._engine: Engine | None = None

    def session(self) -> Session:
        """Return a writable local session or a service-unavailable response."""
        if not self.database_path.is_file():
            raise HTTPException(status_code=503, detail="Demo database is not built")
        if self._engine is None:
            self._engine = create_engine(
                f"sqlite+pysqlite:///{self.database_path.as_posix()}",
                connect_args={"check_same_thread": False},
            )
        return Session(self._engine)


def create_goal_admin_router(database_path: Path) -> APIRouter:
    """Create goal administration endpoints protected by application access checks."""
    router = APIRouter(prefix="/api/admin/goals", tags=["goal-administration"])
    store = GoalAdminStore(database_path)

    @router.get("")
    def state() -> dict[str, Any]:
        with store.session() as session:
            return _state(session)

    @router.post("/draft")
    def create_draft() -> dict[str, Any]:
        with store.session() as session:
            version = _version(session)
            existing = _draft(session, version)
            if existing is None:
                source = published_goal_metadata(session, version)
                if not source:
                    raise HTTPException(status_code=503, detail="No published goal catalog exists")
                published = _published_revision(session, version)
                existing = GoalCatalogRevision(
                    dataset_version_id=version.id,
                    revision=latest_goal_revision_number(session, version) + 1,
                    status=GoalRevisionStatus.DRAFT,
                    metadata_json=source,
                    note="",
                    actor=audit_actor(),
                    source_revision=published.revision if published is not None else None,
                )
                session.add(existing)
                session.commit()
            return _state(session)

    @router.put("/draft")
    def save_draft(payload: GoalDraftInput) -> dict[str, Any]:
        with store.session() as session:
            version = _version(session)
            draft = _draft(session, version)
            if draft is None:
                raise HTTPException(status_code=409, detail="Create a draft before saving changes")
            draft.metadata_json = _validated_metadata(session, version, payload, draft.revision)
            draft.note = payload.note.strip() or None
            draft.actor = audit_actor()
            session.commit()
            return _state(session)

    @router.get("/draft/preview")
    def preview(kind: Literal["authorizer", "micip"]) -> dict[str, Any]:
        with store.session() as session:
            version = _version(session)
            draft = _draft(session, version)
            if draft is None:
                raise HTTPException(status_code=404, detail="No draft exists")
            return goals_response(session, kind, dict(draft.metadata_json))

    @router.get("/draft/preview/{goal_id}/evidence")
    def preview_evidence(goal_id: str) -> dict[str, Any]:
        with store.session() as session:
            version = _version(session)
            draft = _draft(session, version)
            if draft is None:
                raise HTTPException(status_code=404, detail="No draft exists")
            return goal_evidence_response(session, goal_id, dict(draft.metadata_json))

    @router.post("/publish")
    def publish() -> dict[str, Any]:
        with store.session() as session:
            version = _version(session)
            draft = _draft(session, version)
            if draft is None:
                raise HTTPException(status_code=409, detail="No draft exists")
            _validate_stored_metadata(session, version, dict(draft.metadata_json))
            current = _published_revision(session, version)
            if current is not None:
                current.status = GoalRevisionStatus.SUPERSEDED
            latest_revision = latest_goal_revision_number(session, version)
            if draft.revision < latest_revision:
                draft.revision = latest_revision + 1
            metadata = dict(draft.metadata_json)
            metadata["rule_version"] = f"admin-revision-{draft.revision}"
            metadata["admin_revision"] = draft.revision
            draft.metadata_json = metadata
            draft.status = GoalRevisionStatus.PUBLISHED
            draft.actor = audit_actor()
            draft.published_at = datetime.now(UTC)
            session.commit()
            return _state(session)

    @router.post("/rollback/{revision}")
    def rollback(revision: int) -> dict[str, Any]:
        with store.session() as session:
            version = _version(session)
            target = session.scalar(
                select(GoalCatalogRevision).where(
                    GoalCatalogRevision.dataset_version_id == version.id,
                    GoalCatalogRevision.revision == revision,
                    GoalCatalogRevision.status != GoalRevisionStatus.DRAFT,
                )
            )
            if target is None:
                raise HTTPException(status_code=404, detail="Published revision was not found")
            current = _published_revision(session, version)
            if current is not None:
                current.status = GoalRevisionStatus.SUPERSEDED
            new_revision = latest_goal_revision_number(session, version) + 1
            metadata = dict(target.metadata_json)
            metadata["rule_version"] = f"admin-revision-{new_revision}"
            metadata["admin_revision"] = new_revision
            session.add(
                GoalCatalogRevision(
                    dataset_version_id=version.id,
                    revision=new_revision,
                    status=GoalRevisionStatus.PUBLISHED,
                    metadata_json=metadata,
                    note=f"Rollback to revision {revision}",
                    actor=audit_actor(),
                    source_revision=revision,
                    published_at=datetime.now(UTC),
                )
            )
            session.commit()
            return _state(session)

    return router


def _state(session: Session) -> dict[str, Any]:
    version = _version(session)
    published = _published_revision(session, version)
    draft = _draft(session, version)
    revisions = session.scalars(
        select(GoalCatalogRevision)
        .where(GoalCatalogRevision.dataset_version_id == version.id)
        .order_by(GoalCatalogRevision.revision.desc())
    ).all()
    return {
        "published": _revision_detail(published),
        "draft": _revision_detail(draft),
        "history": [_revision_summary(item) for item in revisions],
        "options": _options(session),
        "local_only": current_identity() is None or current_identity().email is None,
    }


def _revision_detail(revision: GoalCatalogRevision | None) -> dict[str, Any] | None:
    if revision is None:
        return None
    return {**_revision_summary(revision), "metadata": revision.metadata_json}


def _revision_summary(revision: GoalCatalogRevision) -> dict[str, Any]:
    return {
        "revision": revision.revision,
        "status": revision.status.value,
        "note": revision.note,
        "actor": revision.actor,
        "source_revision": revision.source_revision,
        "created_at": revision.created_at,
        "published_at": revision.published_at,
    }


def _options(session: Session) -> dict[str, Any]:
    return {
        "metrics": [
            {"domain": domain, "value": metric, "label": label, "unit": unit}
            for domain, metrics in _ALLOWED_METRICS.items()
            for metric, (label, unit) in metrics.items()
        ],
        "assessments": sorted(
            session.scalars(select(AssessmentResult.assessment_name).distinct()).all()
        ),
        "subjects": sorted(session.scalars(select(AssessmentResult.subject).distinct()).all()),
        "grades": sorted(
            value
            for value in session.scalars(select(AssessmentResult.grade_level).distinct()).all()
            if value is not None
        ),
        "groups": [
            {"value": code, "label": name}
            for code, name in session.execute(
                select(StudentGroup.code, StudentGroup.name).order_by(StudentGroup.name)
            ).all()
        ],
        "operators": ["gt", "gte", "lt", "lte", "eq"],
        "grains": ["district", "portfolio", "building"],
    }


def _validated_metadata(
    session: Session,
    version: DatasetVersion,
    payload: GoalDraftInput,
    revision: int,
) -> dict[str, Any]:
    base = published_goal_metadata(session, version)
    if not base:
        raise HTTPException(status_code=503, detail="No published goal catalog exists")
    base_schools = {str(item["goal_school_key"]): item for item in base.get("schools", [])}
    submitted = {item.goal_school_key: item for item in payload.schools}
    if set(submitted) != set(base_schools):
        raise HTTPException(
            status_code=422,
            detail="Portfolio school membership cannot change here",
        )
    for key, school in submitted.items():
        source = base_schools[key]
        if (
            school.portfolio_school_id != source["portfolio_school_id"]
            or school.name != source["name"]
        ):
            raise HTTPException(status_code=422, detail=f"School identity changed for {key}")
    metadata = {
        **base,
        "schools": [item.model_dump(mode="json") for item in payload.schools],
        "rules": [item.model_dump(mode="json") for item in payload.rules],
        "rule_version": f"admin-draft-{revision}",
        "admin_revision": revision,
    }
    _validate_stored_metadata(session, version, metadata)
    authorizer_count = sum(len(item.authorizer_goals) for item in payload.schools)
    micip_count = sum(len(item.micip_goals) for item in payload.schools)
    metadata["authorizer_goal_count"] = authorizer_count
    metadata["micip_goal_count"] = micip_count
    metadata["linked_goal_count"] = authorizer_count + micip_count
    return metadata


def _validate_stored_metadata(
    session: Session, version: DatasetVersion, metadata: dict[str, Any]
) -> None:
    del version
    goal_ids: set[str] = set()
    for school in metadata.get("schools", []):
        key = str(school["goal_school_key"])
        for kind, field in (("authorizer", "authorizer_goals"), ("micip", "micip_goals")):
            ordinals: set[int] = set()
            for goal in school.get(field, []):
                goal_id = str(goal["id"])
                if not goal_id.startswith(f"{key}:{kind}:"):
                    raise HTTPException(
                        status_code=422,
                        detail=f"Goal ID does not match {key}/{kind}",
                    )
                if goal_id in goal_ids:
                    raise HTTPException(status_code=422, detail=f"Duplicate goal ID: {goal_id}")
                ordinal = int(goal["ordinal"])
                if ordinal in ordinals:
                    raise HTTPException(status_code=422, detail=f"Duplicate goal order for {key}")
                goal_ids.add(goal_id)
                ordinals.add(ordinal)
    group_codes = set(session.scalars(select(StudentGroup.code)).all())
    parsed_rules = [GoalEvaluationRule.model_validate(item) for item in metadata.get("rules", [])]
    rule_ids: set[str] = set()
    for rule in parsed_rules:
        if rule.goal_id not in goal_ids:
            raise HTTPException(status_code=422, detail=f"Rule goal does not exist: {rule.goal_id}")
        if rule.goal_id in rule_ids:
            raise HTTPException(status_code=422, detail=f"Duplicate rule: {rule.goal_id}")
        rule_ids.add(rule.goal_id)
        for component in rule.components:
            allowed = _ALLOWED_METRICS[component.domain]
            if component.metric not in allowed:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unsupported {component.domain} metric: {component.metric}",
                )
            if component.group not in group_codes:
                raise HTTPException(status_code=422, detail=f"Unknown group: {component.group}")
            if component.domain == "assessment" and not all(
                (component.assessment, component.subject, component.grade)
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Assessment rules require assessment, subject, and grade",
                )
            if component.domain == "graduation" and component.cohort_length is None:
                raise HTTPException(
                    status_code=422, detail="Graduation rules require a cohort length"
                )


def _version(session: Session) -> DatasetVersion:
    version = session.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.dataset == DEMO_DATASET)
        .order_by(DatasetVersion.imported_at.desc())
    )
    if version is None:
        raise HTTPException(status_code=503, detail="Demo database has no completed dataset")
    return version


def _draft(session: Session, version: DatasetVersion) -> GoalCatalogRevision | None:
    return session.scalar(
        select(GoalCatalogRevision).where(
            GoalCatalogRevision.dataset_version_id == version.id,
            GoalCatalogRevision.status == GoalRevisionStatus.DRAFT,
        )
    )


def _published_revision(session: Session, version: DatasetVersion) -> GoalCatalogRevision | None:
    return session.scalar(
        select(GoalCatalogRevision)
        .where(
            GoalCatalogRevision.dataset_version_id == version.id,
            GoalCatalogRevision.status == GoalRevisionStatus.PUBLISHED,
        )
        .order_by(GoalCatalogRevision.revision.desc())
    )
