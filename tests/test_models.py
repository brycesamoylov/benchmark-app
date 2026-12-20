"""Schema-level tests for the Milestone 2 database models."""

from collections.abc import Generator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import Engine, Uuid, create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.base import Base
from database.models import (
    AssessmentResult,
    Contract,
    ContractGoal,
    DatasetVersion,
    District,
    GoalFormula,
    IntermediateSchoolDistrict,
    MetricDefinition,
    School,
)
from database.models.contracts import ComparisonOperator, ContractStatus

EXPECTED_TABLES = {
    "assessment_organization_mappings",
    "assessment_results",
    "assessment_trend_imports",
    "attendance",
    "college_readiness",
    "contract_goals",
    "contracts",
    "coursework",
    "cte",
    "dataset_versions",
    "demographics",
    "discipline",
    "districts",
    "dropout",
    "dual_enrollment",
    "enrollment",
    "finance",
    "goal_formulas",
    "goal_catalog_revisions",
    "graduation",
    "historical_imports",
    "import_jobs",
    "intermediate_school_districts",
    "metric_definitions",
    "nwea_aggregates",
    "nwea_calculator_imports",
    "nwea_calculator_results",
    "nwea_import_batches",
    "school_contracts",
    "school_index",
    "school_index_imports",
    "school_aliases",
    "schools",
    "staff",
    "student_groups",
    "teacher_counts",
}


@pytest.fixture
def engine() -> Generator[Engine]:
    """Return an in-memory database with the complete schema installed."""
    database_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(database_engine)
    yield database_engine
    database_engine.dispose()


def test_model_registry_contains_complete_milestone_schema() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_k12_fact_extensions_are_registered() -> None:
    expected_columns = {
        "assessment_results": {"proficient_count", "source_value_statuses"},
        "attendance": {
            "chronically_absent_attendance_rate",
            "not_chronically_absent_count",
            "not_chronically_absent_rate",
            "not_chronically_absent_attendance_rate",
            "source_value_statuses",
        },
        "graduation": {
            "off_track_continuing_count",
            "other_completer_count",
            "source_value_statuses",
        },
        "demographics": {"economically_disadvantaged_rate", "source_value_statuses"},
    }
    for table_name, columns in expected_columns.items():
        assert columns <= set(Base.metadata.tables[table_name].columns.keys())

    for table_name in EXPECTED_TABLES - {
        "assessment_organization_mappings",
        "assessment_trend_imports",
        "school_index_imports",
        "contracts",
        "contract_goals",
        "dataset_versions",
        "districts",
        "goal_formulas",
        "goal_catalog_revisions",
        "historical_imports",
        "import_jobs",
        "intermediate_school_districts",
        "metric_definitions",
        "nwea_aggregates",
        "nwea_calculator_imports",
        "nwea_calculator_results",
        "nwea_import_batches",
        "school_contracts",
        "school_aliases",
        "schools",
        "student_groups",
    }:
        assert "source_value_statuses" in Base.metadata.tables[table_name].columns
        assert "reporting_scope" in Base.metadata.tables[table_name].columns
        assert "source_entity_type" in Base.metadata.tables[table_name].columns


def test_every_table_uses_uuid_primary_key() -> None:
    for table in Base.metadata.sorted_tables:
        primary_key_columns = list(table.primary_key.columns)
        assert [column.name for column in primary_key_columns] == ["id"]
        assert isinstance(primary_key_columns[0].type, Uuid)


def test_school_identity_is_district_scoped(engine: Engine) -> None:
    with Session(engine) as session:
        first_isd = IntermediateSchoolDistrict(isd_code="01", name="First ISD")
        second_isd = IntermediateSchoolDistrict(isd_code="02", name="Second ISD")
        first_district = District(
            isd=first_isd,
            district_code="01001",
            name="First District",
        )
        second_district = District(
            isd=second_isd,
            district_code="02001",
            name="Second District",
        )
        session.add_all(
            [
                School(district=first_district, school_code="00123", name="First School"),
                School(district=second_district, school_code="00123", name="Second School"),
            ]
        )
        session.commit()

        session.add(School(district=first_district, school_code="00123", name="Duplicate School"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_source_record_key_makes_dataset_import_idempotent(engine: Engine) -> None:
    with Session(engine) as session:
        isd = IntermediateSchoolDistrict(isd_code="99", name="Test ISD")
        district = District(isd=isd, district_code="99999", name="Test District")
        school = School(district=district, school_code="99998", name="Test School")
        dataset = DatasetVersion(
            dataset="assessment",
            version="2025-final",
            school_year="2024-25",
            source="https://example.test/assessment.xlsx",
            checksum="abc123",
        )
        session.add_all([school, dataset])
        session.flush()

        result_fields = {
            "dataset_version_id": dataset.id,
            "school_id": school.id,
            "school_code": school.school_code,
            "district_id": district.id,
            "district_code": district.district_code,
            "isd_id": isd.id,
            "isd_code": isd.isd_code,
            "school_year": "2024-25",
            "source_record_key": "99998|2024-25|MSTEP|ELA|5|ALL",
            "assessment_name": "M-STEP",
            "subject": "ELA",
            "grade_level": "5",
            "percent_proficient": Decimal("45.5000"),
        }
        session.add(AssessmentResult(**result_fields))
        session.commit()

        session.add(AssessmentResult(**result_fields))
        with pytest.raises(IntegrityError):
            session.commit()


def test_contract_enums_store_stable_values(engine: Engine) -> None:
    with Session(engine) as session:
        metric = MetricDefinition(
            metric_name="reading_proficiency",
            display_name="Reading Proficiency",
            description="Share proficient or above",
            source_dataset="assessment",
        )
        contract = Contract(
            contract_number="TEST-001",
            name="Test Contract",
            authorizer="Test Authorizer",
            effective_on=date(2025, 7, 1),
            status=ContractStatus.ACTIVE,
        )
        formula = GoalFormula(
            metric_definition_id=metric.id,
            name="Reading proficiency threshold",
            expression="metric_value",
            comparison_operator=ComparisonOperator.GREATER_THAN_OR_EQUAL,
            target_value=Decimal("45"),
            effective_on=date(2025, 7, 1),
        )
        session.add_all([metric, contract])
        session.flush()
        formula.metric_definition_id = metric.id
        session.add(formula)
        session.flush()
        session.add(
            ContractGoal(
                contract_id=contract.id,
                formula_id=formula.id,
                title="Reading proficiency",
            )
        )
        session.commit()

        stored_status = session.execute(select(Contract.status)).scalar_one()
        stored_operator = session.execute(select(GoalFormula.comparison_operator)).scalar_one()
        assert stored_status is ContractStatus.ACTIVE
        assert stored_operator is ComparisonOperator.GREATER_THAN_OR_EQUAL
