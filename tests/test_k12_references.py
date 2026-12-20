"""Tests for K-12 reference resolution and cross-dataset linking."""

from collections.abc import Generator
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine, and_, create_engine, func, select
from sqlalchemy.orm import Session

from database.base import Base
from database.models import (
    AssessmentResult,
    DatasetVersion,
    DemographicRecord,
    IntermediateSchoolDistrict,
    School,
    StudentGroup,
)
from packages.importers.k12_facts import K12FactPayload
from packages.importers.k12_references import K12ReferenceResolver


@pytest.fixture
def engine() -> Generator[Engine]:
    """Return an in-memory database containing the complete schema."""
    database_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(database_engine)
    yield database_engine
    database_engine.dispose()


def _payload(
    *,
    table_name: str = "assessment_results",
    report_category: str = "Economically Disadvantaged",
    entity_type: str = "LEA School",
    source_record_key: str = "assessment-key",
) -> K12FactPayload:
    dimensions: dict[str, str | int | None] = {}
    values: dict[str, int | Decimal | None] = {}
    if table_name == "assessment_results":
        dimensions = {"assessment_name": "M-STEP", "subject": "Math", "grade_level": "5"}
        values = {"proficient_count": 42, "percent_proficient": Decimal("42.0000")}
    elif table_name == "demographics":
        dimensions = {"grade_level": None}
        values = {"economically_disadvantaged_rate": Decimal("55.0000")}
    return K12FactPayload(
        table_name=table_name,  # type: ignore[arg-type]
        source_record_key=source_record_key,
        source_row_number=2,
        school_year="2024-25",
        report_category=report_category,
        entity_type=entity_type,
        location="Synthetic Academy",
        school_code="00123",
        district_name="Synthetic District",
        district_code="00045",
        isd_name="Synthetic ISD",
        isd_code="07",
        dimensions=dimensions,
        values=values,
    )


def test_resolver_creates_shared_organization_and_student_group_references(
    engine: Engine,
) -> None:
    with Session(engine) as session:
        resolver = K12ReferenceResolver(session)
        assessment = resolver.resolve(_payload())
        demographics = resolver.resolve(
            _payload(
                table_name="demographics",
                report_category="All Students/Staff",
                source_record_key="demographics-key",
            )
        )
        session.flush()

        assert assessment.reporting_scope == "school"
        assert assessment.school_id == demographics.school_id
        assert assessment.district_id == demographics.district_id
        assert assessment.isd_id == demographics.isd_id
        assert assessment.student_group_id != demographics.student_group_id
        assert session.scalar(select(func.count()).select_from(StudentGroup)) == 16
        assert session.scalar(select(func.count()).select_from(School)) == 1
        assert session.scalar(select(func.count()).select_from(IntermediateSchoolDistrict)) == 1
        fact_values = assessment.to_fact_values()
        assert fact_values["reporting_scope"] == "school"
        assert fact_values["source_entity_type"] == "LEA School"


def test_statewide_payload_has_no_organization_foreign_keys(engine: Engine) -> None:
    with Session(engine) as session:
        payload = _payload(entity_type="Statewide").model_copy(
            update={
                "location": "Statewide",
                "school_code": None,
                "district_name": None,
                "district_code": None,
                "isd_name": None,
                "isd_code": None,
            }
        )

        resolved = K12ReferenceResolver(session).resolve(payload)

        assert resolved.reporting_scope == "statewide"
        assert resolved.school_id is None
        assert resolved.district_id is None
        assert resolved.isd_id is None


def test_shared_ids_support_cross_dataset_graph_query(engine: Engine) -> None:
    with Session(engine) as session:
        resolver = K12ReferenceResolver(session)
        demographics = resolver.resolve(
            _payload(
                table_name="demographics",
                report_category="All Students/Staff",
                source_record_key="demographics-key",
            )
        )
        assessment = resolver.resolve(_payload())
        demographic_version = DatasetVersion(
            dataset="demographics",
            version="2024-25",
            school_year="2024-25",
            source="synthetic-demographics.csv",
            checksum="demographics-checksum",
        )
        assessment_version = DatasetVersion(
            dataset="assessment",
            version="2024-25",
            school_year="2024-25",
            source="synthetic-assessment.csv",
            checksum="assessment-checksum",
        )
        session.add_all([demographic_version, assessment_version])
        session.flush()
        session.add(
            DemographicRecord(
                dataset_version_id=demographic_version.id,
                **demographics.to_fact_values(),
            )
        )
        session.add(
            AssessmentResult(
                dataset_version_id=assessment_version.id,
                **assessment.to_fact_values(),
            )
        )
        session.commit()

        graph_row = session.execute(
            select(
                School.name,
                DemographicRecord.economically_disadvantaged_rate,
                AssessmentResult.percent_proficient,
            )
            .join(DemographicRecord, DemographicRecord.school_id == School.id)
            .join(
                AssessmentResult,
                and_(
                    AssessmentResult.school_id == DemographicRecord.school_id,
                    AssessmentResult.school_year == DemographicRecord.school_year,
                ),
            )
            .where(
                DemographicRecord.student_group_id == demographics.student_group_id,
                AssessmentResult.student_group_id == assessment.student_group_id,
                AssessmentResult.assessment_name == "M-STEP",
                AssessmentResult.subject == "Math",
                AssessmentResult.grade_level == "5",
            )
        ).one()

        assert graph_row == ("Synthetic Academy", Decimal("55.0000"), Decimal("42.0000"))


def test_parser_payload_retains_hierarchy_names(tmp_path: Path) -> None:
    source = tmp_path / "minimal.csv"
    source.write_text(
        "Location,School Year,Report Category,Entity Type,School Level,Locale,County Name,"
        "Building Code,District Name,District Code,ISD Name,ISD Code,Student Count (All Grades)\n"
        "Synthetic Academy,2024-25,All Students/Staff,LEA School,Elementary,City,Example,"
        "123,Synthetic District,45,Synthetic ISD,7,100\n",
        encoding="utf-8",
    )

    from packages.importers.k12_facts import K12FactCoalescer

    payload = next(K12FactCoalescer(source).iter_payloads())

    assert payload.district_name == "Synthetic District"
    assert payload.isd_name == "Synthetic ISD"
