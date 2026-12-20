"""Synthetic public aggregates exercise immutable partial-import behavior."""

from datetime import UTC, datetime
from io import BytesIO

import pytest
from openpyxl import Workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from database.base import Base
from database.models import (
    AssessmentResult,
    AttendanceRecord,
    DatasetVersion,
    District,
    EnrollmentRecord,
    IntermediateSchoolDistrict,
    School,
    StudentGroup,
)
from database.models.goal_admin import GoalCatalogRevision, GoalRevisionStatus
from packages.mi_school_data import service


@pytest.fixture
def environment(tmp_path):
    engine = create_engine(f"sqlite+pysqlite:///{(tmp_path / 'synthetic.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        isd = IntermediateSchoolDistrict(isd_code="01", name="Synthetic ISD")
        district = District(isd=isd, district_code="10001", name="Synthetic Academy")
        school = School(district=district, school_code="20001", name="Synthetic Building")
        group = StudentGroup(code="all_students", name="All Students/Staff", category="all")
        session.add_all([school, group])
        session.flush()
        version = DatasetVersion(
            dataset="k12_data_demo",
            version="initial",
            school_year="2024-25",
            source="synthetic.csv",
            checksum="initial",
            imported_at=datetime.now(UTC),
            metadata_json={
                "portfolio": [
                    {
                        "portfolio_school_id": "synthetic",
                        "portfolio_school_name": district.name,
                        "district_code": "10001",
                        "building_code": "20001",
                        "display_order": 1,
                    }
                ],
                "goals": {"untouched": True},
            },
        )
        session.add(version)
        session.flush()
        common = dict(
            dataset_version_id=version.id,
            district_id=district.id,
            district_code="10001",
            student_group_id=group.id,
            reporting_scope="district",
            school_year="2024-25",
        )
        session.add(
            AttendanceRecord(
                **common, source_record_key="attendance", attendance_rate=80, students_count=120
            )
        )
        session.add(
            EnrollmentRecord(
                **common, source_record_key="enrollment", grade_level="all", enrollment_count=120
            )
        )
        session.add(
            GoalCatalogRevision(
                dataset_version_id=version.id,
                revision=1,
                status=GoalRevisionStatus.PUBLISHED,
                metadata_json={"unchanged": "goal"},
                actor="local-admin",
            )
        )
        session.commit()
    yield engine, tmp_path
    engine.dispose()


def workbook(columns, row, *, full=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "Export"
    base = {
        "Location": "Changed display name (10001)",
        "School Year": "2025-2026",
        "Report Category": "All Students/Staff",
    }
    if full:
        base.update(
            {
                "Entity Type": "School",
                "School Level": "Elementary",
                "Locale": "",
                "County Name": "",
                "Building Code": "20001",
                "District Name": "Changed display name",
                "District Code": "10001",
                "ISD Name": "Synthetic ISD",
                "ISD Code": "01",
            }
        )
    base.update(row)
    headers = list(base) + [column for column in columns if column not in base]
    sheet.append(headers)
    sheet.append([base.get(column) for column in headers])
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def apply(engine, tmp, content):
    with Session(engine) as session:
        preview = service.preview_import(session, content, "synthetic.xlsx")
        assert preview["can_apply"], preview.get("errors")
    with Session(engine) as session:
        service.apply_import(session, content, "synthetic.xlsx", preview["token"], tmp / "sources")
    return preview


def test_partial_preserves_fields_years_and_goal_catalog(environment):
    engine, tmp = environment
    first = workbook([], {"School Year": "2024-25", "Attendance Rate (All Grades)": "90%"})
    preview = apply(engine, tmp, first)
    assert preview["changed_fields"] == 1
    with Session(engine) as session:
        version = service.latest(session)
        assert version.metadata_json["mi_school_data_fields"]
        row = session.scalar(
            select(AttendanceRecord).where(AttendanceRecord.dataset_version_id == version.id)
        )
        assert float(row.attendance_rate) == 90 and row.students_count == 120
        revision = session.scalar(
            select(GoalCatalogRevision).where(GoalCatalogRevision.dataset_version_id == version.id)
        )
        assert revision.metadata_json == {"unchanged": "goal"}
        assert version.metadata_json["goals"] == {"untouched": True}
        assert service.preview_import(session, first, "synthetic.xlsx")["already_imported"]
    apply(
        engine,
        tmp,
        workbook(
            [],
            {
                "Student Count (All Grades)": 130,
                "Attendance Rate (All Grades)": 0.85,
                "% Met Benchmark M-STEP - Math (All Grades)": "<5%",
            },
        ),
    )
    with Session(engine) as session:
        version = service.latest(session)
        assert {
            row.school_year
            for row in session.scalars(
                select(AttendanceRecord).where(AttendanceRecord.dataset_version_id == version.id)
            )
        } == {"2024-25", "2025-26"}
        facts = list(
            session.scalars(select(AttendanceRecord).order_by(AttendanceRecord.created_at))
        )
        assert any(float(row.attendance_rate) == 80 for row in facts)
        metric = session.scalar(
            select(AssessmentResult).where(AssessmentResult.dataset_version_id == version.id)
        )
        assert (
            metric.percent_proficient is None
            and metric.source_value_statuses["percent_proficient"] == "<5%"
        )


def test_dashboard_and_trends_share_new_year(environment):
    from apps.api.dashboard import _context, _organization_fact_values, _portfolio_organizations
    from packages.assessment_trends.service import _resolved_facts

    engine, tmp = environment
    apply(
        engine,
        tmp,
        workbook(
            [],
            {
                "Student Count (All Grades)": 130,
                "Attendance Rate (All Grades)": "87%",
                "% Met Benchmark M-STEP - Math (All Grades)": "40%",
            },
        ),
    )
    with Session(engine) as session:
        context = _context(session)
        assert context["years"] == ["2025-26", "2024-25"]
        version = service.latest(session)
        organizations = _portfolio_organizations(session, version)
        group = session.scalar(select(StudentGroup.id).where(StudentGroup.code == "all_students"))
        result = _organization_fact_values(
            session,
            AttendanceRecord,
            "attendance_rate",
            organizations,
            group,
            version.id,
            "2025-26",
        )
        assert list(result.values())[0]["value"] == 87
        facts = _resolved_facts(session)
        assert facts[("synthetic", "2025-26", "M-STEP", "Math", "All Grades")]["numeric"] == 40


@pytest.mark.parametrize(
    "value,expected",
    [("*", "suppressed"), (None, "unavailable"), ("--", "unavailable"), (0, "reported")],
)
def test_full_building_statuses(environment, value, expected):
    engine, tmp = environment
    content = workbook(
        ["% Met Benchmark M-STEP - Math (All Grades)"],
        {"% Met Benchmark M-STEP - Math (All Grades)": value},
        full=True,
    )
    preview = apply(engine, tmp, content)
    assert preview["statuses"] == {expected: 1}
    with Session(engine) as session:
        row = session.scalar(
            select(AssessmentResult).where(
                AssessmentResult.dataset_version_id == service.latest(session).id
            )
        )
        assert row.reporting_scope == "school" and row.school_code == "20001"


def test_sensitive_headers_and_invalid_values_rejected(environment):
    engine, _ = environment
    with Session(engine) as session:
        with pytest.raises(ValueError, match="Student-level"):
            service.preview_import(
                session,
                workbook([], {"StudentID": "synthetic", "Student Count (All Grades)": 10}),
                "synthetic.xlsx",
            )
        for invalid in ("not a percentage", "NaN", "101%"):
            preview = service.preview_import(
                session, workbook([], {"Attendance Rate (All Grades)": invalid}), "synthetic.xlsx"
            )
            assert not preview["can_apply"]


def test_changed_preview_rejected_without_publication(environment):
    engine, tmp = environment
    content = workbook([], {"Student Count (All Grades)": 130})
    with Session(engine) as session:
        token = service.preview_import(session, content, "synthetic.xlsx")["token"]
    apply(engine, tmp, workbook([], {"Student Count (All Grades)": 131}))
    with Session(engine) as session:
        with pytest.raises(ValueError, match="Preview"):
            service.apply_import(session, content, "synthetic.xlsx", token, tmp / "sources")
        assert len(list(session.scalars(select(DatasetVersion)))) == 2


def test_http_confirmation_and_admin_access(environment):
    from fastapi.testclient import TestClient

    from apps.api.main import create_app

    engine, tmp = environment
    content = workbook([], {"Student Count (All Grades)": 140})
    with TestClient(
        create_app(
            dashboard_database_path=tmp / "synthetic.sqlite",
            dashboard_static_path=tmp / "none",
            local_admin_enabled=True,
        )
    ) as client:
        response = client.post(
            "/api/mi-school-data/admin/import/preview", files={"file": ("synthetic.xlsx", content)}
        )
        assert response.status_code == 200
        preview = response.json()
        assert preview["can_apply"]
        with Session(engine) as session:
            assert len(list(session.scalars(select(DatasetVersion)))) == 1
        response = client.post(
            "/api/mi-school-data/admin/import/apply",
            files={"file": ("synthetic.xlsx", content)},
            data={"token": preview["token"]},
        )
        assert response.status_code == 200, response.text
        assert (
            client.get("/api/mi-school-data/context").json()["history"][0]["filename"]
            == "synthetic.xlsx"
        )
    with TestClient(
        create_app(
            dashboard_database_path=tmp / "synthetic.sqlite",
            dashboard_static_path=tmp / "none",
            local_admin_enabled=False,
        )
    ) as client:
        assert (
            client.post(
                "/api/mi-school-data/admin/import/preview",
                files={"file": ("synthetic.xlsx", content)},
            ).status_code
            == 403
        )
