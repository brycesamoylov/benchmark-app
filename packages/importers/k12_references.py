"""Resolve K-12 source labels to shared organization and student-group references."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

from pydantic import ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import District, IntermediateSchoolDistrict, School, StudentGroup
from packages.importers.k12_facts import K12FactPayload

ReportingScope = Literal["school", "district", "isd", "statewide"]


class ReferenceResolutionError(ValueError):
    """Raised when a source reference cannot be resolved without ambiguity."""


@dataclass(frozen=True, slots=True)
class StudentGroupDefinition:
    """Canonical identity for one K-12 report-category label."""

    code: str
    category: str


K12_STUDENT_GROUPS: dict[str, StudentGroupDefinition] = {
    "All Students/Staff": StudentGroupDefinition("all_students", "all"),
    "American Indian or Alaska Native": StudentGroupDefinition(
        "american_indian_alaska_native", "race_ethnicity"
    ),
    "Asian": StudentGroupDefinition("asian", "race_ethnicity"),
    "Black or African-American": StudentGroupDefinition("black_african_american", "race_ethnicity"),
    "Economically Disadvantaged": StudentGroupDefinition(
        "economically_disadvantaged", "economic_status"
    ),
    "English Learners": StudentGroupDefinition("english_learners", "english_learner_status"),
    "Female": StudentGroupDefinition("female", "gender"),
    "Hispanic or Latino": StudentGroupDefinition("hispanic_latino", "race_ethnicity"),
    "Male": StudentGroupDefinition("male", "gender"),
    "Native Hawaiian or Other Pacific Islander": StudentGroupDefinition(
        "native_hawaiian_pacific_islander", "race_ethnicity"
    ),
    "Not Economically Disadvantaged": StudentGroupDefinition(
        "not_economically_disadvantaged", "economic_status"
    ),
    "Not English Learners": StudentGroupDefinition(
        "not_english_learners", "english_learner_status"
    ),
    "Students With Disabilities": StudentGroupDefinition(
        "students_with_disabilities", "disability_status"
    ),
    "Students Without Disabilities": StudentGroupDefinition(
        "students_without_disabilities", "disability_status"
    ),
    "Two or More Races": StudentGroupDefinition("two_or_more_races", "race_ethnicity"),
    "White": StudentGroupDefinition("white", "race_ethnicity"),
}


class ResolvedK12FactPayload(K12FactPayload):
    """A fact payload linked to shared organization and student-group UUIDs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reporting_scope: ReportingScope
    school_id: UUID | None = None
    district_id: UUID | None = None
    isd_id: UUID | None = None
    student_group_id: UUID

    def to_fact_values(self) -> dict[str, object]:
        """Return columns ready for the payload's SQLAlchemy fact model.

        Returns:
            Common provenance, resolved references, dimensions, and measure values. The caller
            still supplies ``dataset_version_id``.

        Example:
            ``AssessmentResult(dataset_version_id=version_id, **payload.to_fact_values())``
        """
        statuses = self.source_value_statuses
        distinct_statuses = set(statuses.values())
        shared_status = next(iter(distinct_statuses)) if len(distinct_statuses) == 1 else None
        return {
            "school_id": self.school_id,
            "district_id": self.district_id,
            "isd_id": self.isd_id,
            "student_group_id": self.student_group_id,
            "school_code": self.school_code,
            "district_code": self.district_code,
            "isd_code": self.isd_code,
            "reporting_scope": self.reporting_scope,
            "source_entity_type": self.entity_type,
            "school_year": self.school_year,
            "source_record_key": self.source_record_key,
            "source_row_number": self.source_row_number,
            "suppression_code": shared_status,
            "source_value_statuses": statuses or None,
            **self.dimensions,
            **self.values,
        }


class K12ReferenceResolver:
    """Resolve or create stable references while retaining one transaction owner."""

    def __init__(self, session: Session) -> None:
        """Load existing references and seed canonical K-12 student groups.

        Args:
            session: Active SQLAlchemy session; the caller owns commit and rollback.

        Example:
            ``resolver = K12ReferenceResolver(session)``
        """
        self.session = session
        self._isds = {
            item.isd_code: item
            for item in session.scalars(select(IntermediateSchoolDistrict)).all()
        }
        self._districts = {
            item.district_code: item for item in session.scalars(select(District)).all()
        }
        self._schools = {
            (item.district_id, item.school_code): item
            for item in session.scalars(select(School)).all()
        }
        self._student_groups = _ensure_student_groups(session)

    def resolve(self, payload: K12FactPayload) -> ResolvedK12FactPayload:
        """Link one fact payload to canonical references, creating missing organizations.

        Args:
            payload: Unresolved, database-shaped K-12 fact payload.

        Returns:
            Payload with reporting scope and stable UUID references.

        Example:
            ``resolved = resolver.resolve(payload)``
        """
        try:
            student_group = self._student_groups[payload.report_category]
        except KeyError as error:
            raise ReferenceResolutionError(
                f"Unmapped K-12 report category {payload.report_category!r}"
            ) from error

        scope = _reporting_scope(payload.entity_type)
        school_id: UUID | None = None
        district_id: UUID | None = None
        isd_id: UUID | None = None
        if scope == "isd":
            isd_id = self._ensure_isd(payload.isd_code, payload.location).id
        elif scope == "district":
            isd = self._ensure_isd(payload.isd_code, payload.isd_name)
            district = self._ensure_district(payload, isd.id)
            isd_id = isd.id
            district_id = district.id
        elif scope == "school":
            isd = self._ensure_isd(payload.isd_code, payload.isd_name)
            district = self._ensure_district(payload, isd.id)
            school = self._ensure_school(payload, district.id)
            isd_id = isd.id
            district_id = district.id
            school_id = school.id

        return ResolvedK12FactPayload(
            **payload.model_dump(),
            reporting_scope=scope,
            school_id=school_id,
            district_id=district_id,
            isd_id=isd_id,
            student_group_id=student_group.id,
        )

    def _ensure_isd(self, code: str | None, name: str | None) -> IntermediateSchoolDistrict:
        required_code = _required(code, "ISD code")
        existing = self._isds.get(required_code)
        if existing is not None:
            return existing
        item = IntermediateSchoolDistrict(
            id=uuid4(),
            isd_code=required_code,
            name=_required(name, "ISD name"),
        )
        self.session.add(item)
        self._isds[required_code] = item
        return item

    def _ensure_district(self, payload: K12FactPayload, isd_id: UUID) -> District:
        code = _required(payload.district_code, "district code")
        existing = self._districts.get(code)
        if existing is not None:
            if existing.isd_id != isd_id:
                raise ReferenceResolutionError("District code maps to conflicting ISD references")
            return existing
        name = (
            payload.location
            if _reporting_scope(payload.entity_type) == "district"
            else payload.district_name
        )
        item = District(
            id=uuid4(),
            isd_id=isd_id,
            district_code=code,
            name=_required(name, "district name"),
            district_type=payload.entity_type,
        )
        self.session.add(item)
        self._districts[code] = item
        return item

    def _ensure_school(self, payload: K12FactPayload, district_id: UUID) -> School:
        code = _required(payload.school_code, "school code")
        key = (district_id, code)
        existing = self._schools.get(key)
        if existing is not None:
            return existing
        item = School(
            id=uuid4(),
            district_id=district_id,
            school_code=code,
            name=payload.location,
            school_type=payload.entity_type,
        )
        self.session.add(item)
        self._schools[key] = item
        return item


def _ensure_student_groups(session: Session) -> dict[str, StudentGroup]:
    existing_by_code = {item.code: item for item in session.scalars(select(StudentGroup)).all()}
    by_source_label: dict[str, StudentGroup] = {}
    for source_label, definition in K12_STUDENT_GROUPS.items():
        item = existing_by_code.get(definition.code)
        if item is None:
            item = StudentGroup(
                id=uuid4(),
                code=definition.code,
                name=source_label,
                category=definition.category,
                source_mappings={"k12_data": [source_label]},
            )
            session.add(item)
            existing_by_code[definition.code] = item
        elif item.category != definition.category:
            raise ReferenceResolutionError(
                f"Student group {definition.code!r} has conflicting category"
            )
        by_source_label[source_label] = item
    return by_source_label


def _reporting_scope(entity_type: str) -> ReportingScope:
    if entity_type == "Statewide":
        return "statewide"
    if entity_type == "ISD":
        return "isd"
    if entity_type.endswith("District"):
        return "district"
    if entity_type.endswith(("School", "Unique Education Provider", "Ancillary Facility")):
        return "school"
    raise ReferenceResolutionError(f"Unsupported K-12 entity type {entity_type!r}")


def _required(value: str | None, label: str) -> str:
    if value is None or not value.strip():
        raise ReferenceResolutionError(f"Missing {label} for organization resolution")
    return value
