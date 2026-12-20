"""Contract tests for the aggregate-only dashboard API."""

import csv
import time
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from apps.api.main import create_app
from database.models import AssessmentResult, DatasetVersion
from packages.importers.demo_snapshot import build_demo_snapshot

DIMENSIONS = [
    "Location",
    "School Year",
    "Report Category",
    "Entity Type",
    "School Level",
    "Locale",
    "County Name",
    "Building Code",
    "District Name",
    "District Code",
    "ISD Name",
    "ISD Code",
]
MEASURES = [
    "Student Count (All Grades)",
    "% of Total Students Economically Disadvantaged (All Grades)",
    "Base Count Attendance (All Grades)",
    "Attendance Rate",
    "% Met Benchmark M-STEP - ELA (All Grades)",
    "% Met Benchmark M-STEP - Math (All Grades)",
    "% Met Benchmark M-STEP - Math (3rd Grade)",
]


@pytest.fixture
def dashboard_client(tmp_path: Path) -> Generator[TestClient]:
    source = tmp_path / "k12.csv"
    portfolio = tmp_path / "portfolio.csv"
    database = tmp_path / "dashboard.sqlite"
    _write_dashboard_source(source)
    portfolio.write_text(
        "portfolio_school_id,portfolio_school_name,district_code,building_code,display_order\n"
        "alpha,Alpha Academy,00045,00123,1\n"
        "alpha,Alpha Academy,00045,00789,1\n"
        "beta,Beta Academy,00045,00456,2\n",
        encoding="utf-8",
    )
    build_demo_snapshot(source, portfolio, database)
    with TestClient(create_app(dashboard_database_path=database)) as client:
        yield client


def _write_dashboard_source(path: Path) -> None:
    rows = [
        _row("Alpha Academy", "LEA School", "00123", "All Students/Staff", 100, 60, 94, 48, 50, 47),
        _row(
            "Alpha Upper Academy",
            "LEA School",
            "00789",
            "All Students/Staff",
            50,
            40,
            96,
            52,
            70,
            67,
        ),
        _row("Beta Academy", "LEA School", "00456", "All Students/Staff", 200, 80, 92, 44, "*", 42),
        _row("Statewide", "Statewide", "", "All Students/Staff", 1, 52, 93, 51, 55, 53),
        _row(
            "Alpha Academy",
            "LEA School",
            "00123",
            "Economically Disadvantaged",
            60,
            99,
            91,
            33,
            35,
            32,
        ),
        _row(
            "Alpha Upper Academy",
            "LEA School",
            "00789",
            "Economically Disadvantaged",
            20,
            99,
            93,
            43,
            45,
            42,
        ),
        _row(
            "Beta Academy",
            "LEA School",
            "00456",
            "Economically Disadvantaged",
            160,
            99,
            90,
            29,
            30,
            28,
        ),
        _row("Statewide", "Statewide", "", "Economically Disadvantaged", 1, 99, 90, 38, 40, 39),
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([*DIMENSIONS, *MEASURES])
        writer.writerows(rows)


def _row(
    name: str,
    entity: str,
    building: str,
    group: str,
    enrollment: int,
    economic_disadvantage: int,
    attendance: int,
    ela: int,
    math: int | str,
    grade_three_math: int,
) -> list[object]:
    school = entity != "Statewide"
    return [
        name,
        "2024-25",
        group,
        entity,
        "Elementary",
        "City",
        "Example",
        building,
        "Synthetic District" if school else "",
        "00045" if school else "",
        "Synthetic ISD" if school else "",
        "07" if school else "",
        enrollment,
        economic_disadvantage,
        enrollment,
        attendance,
        ela,
        math,
        grade_three_math,
    ]


def test_context_is_bounded_and_identifies_synthetic_snapshot(dashboard_client: TestClient) -> None:
    response = dashboard_client.get("/api/dashboard/context")

    assert response.status_code == 200
    payload = response.json()
    assert payload["portfolio"]["name"] == "Entirely Synthetic Portfolio"
    assert payload["portfolio"]["school_count"] == 2
    assert payload["portfolio"]["building_count"] == 3
    assert payload["schools"][0]["building_count"] == 2
    assert payload["year"] == "2024-25"
    assert payload["source"]["freshness_label"] == "2024-25"
    assert payload["assessment_years"]["M-STEP"] == ["2024-25"]
    serialized = response.text
    assert "source_row_number" not in serialized
    assert "storage_path" not in serialized


def test_assessment_defaults_use_latest_imported_year_and_explicit_year_is_preserved(
    dashboard_client: TestClient, tmp_path: Path
) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{(tmp_path / 'dashboard.sqlite').as_posix()}")
    with Session(engine) as session:
        original = (
            session.query(AssessmentResult)
            .filter(AssessmentResult.assessment_name == "M-STEP")
            .first()
        )
        copied = {
            c.name: getattr(original, c.name)
            for c in AssessmentResult.__table__.columns
            if c.name not in {"id", "created_at", "updated_at"}
        }
        copied["school_year"] = "2025-26"
        import hashlib

        copied["source_record_key"] = hashlib.sha256(
            b"synthetic-latest-assessment-period"
        ).hexdigest()
        session.add(AssessmentResult(**copied))
        session.commit()
    for route in ["overview", "performance"]:
        assert (
            dashboard_client.get(f"/api/dashboard/{route}").json()["context"]["year"] == "2025-26"
        )
        assert (
            dashboard_client.get(f"/api/dashboard/{route}?year=2024-25").json()["context"]["year"]
            == "2024-25"
        )
    assert dashboard_client.get("/api/dashboard/context").json()["assessment_years"]["M-STEP"] == [
        "2025-26",
        "2024-25",
    ]


def test_context_filters_exclude_other_import_sources(
    dashboard_client: TestClient, tmp_path: Path
) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{(tmp_path / 'dashboard.sqlite').as_posix()}")
    with Session(engine) as session:
        other = DatasetVersion(
            dataset="synthetic_trends",
            version="2025-26",
            school_year="2025-26",
            source="synthetic.xlsx",
            checksum="synthetic-only",
        )
        session.add(other)
        session.flush()
        session.add(
            AssessmentResult(
                dataset_version_id=other.id,
                school_year="2025-26",
                source_record_key="synthetic-trend-row",
                assessment_name="Other Assessment",
                subject="Other Subject",
                grade_level="All Grades",
                percent_proficient=50,
            )
        )
        session.commit()
    engine.dispose()

    filters = dashboard_client.get("/api/dashboard/context").json()["filters"]
    assert filters["assessments"] == ["M-STEP"]
    assert filters["subjects"] == ["ELA", "Math"]
    assert filters["grades"] == ["3", "all"]
    assert filters["dimensions"] == [
        {"assessment": "M-STEP", "subject": "ELA", "grade": "all"},
        {"assessment": "M-STEP", "subject": "Math", "grade": "3"},
        {"assessment": "M-STEP", "subject": "Math", "grade": "all"},
    ]


def test_overview_uses_school_mean_and_exact_state_row(dashboard_client: TestClient) -> None:
    response = dashboard_client.get("/api/dashboard/overview")

    assert response.status_code == 200
    payload = response.json()
    math = next(kpi for kpi in payload["kpis"] if kpi["id"] == "math_proficiency")
    economic = next(kpi for kpi in payload["kpis"] if kpi["id"] == "economic_disadvantage")
    assert math["value"] == 60
    assert math["schools_included"] == 1
    assert math["schools_suppressed_or_unavailable"] == 1
    assert math["michigan"]["value"] == 55
    assert economic["value"] == 65
    assert payload["scatterplot"]["portfolio_need_median"] == 65
    assert [item["school_name"] for item in payload["positive_highlights"]] == ["Alpha Academy"]


def test_performance_maps_economic_group_and_preserves_suppression(
    dashboard_client: TestClient,
) -> None:
    economic_group = dashboard_client.get(
        "/api/dashboard/performance?group=economically_disadvantaged"
    ).json()
    all_students = dashboard_client.get("/api/dashboard/performance").json()

    assert economic_group["comparisons"]["portfolio"]["value"] == 35
    assert economic_group["comparisons"]["michigan"]["value"] == 40
    beta = next(
        item
        for item in all_students["comparisons"]["schools"]
        if item["school_name"] == "Beta Academy"
    )
    assert beta["value"] is None
    assert beta["status"] == "suppressed"
    assert beta["source_marker"] == "*"


def test_school_detail_uses_all_students_demographic_context(
    dashboard_client: TestClient,
) -> None:
    context = dashboard_client.get("/api/dashboard/context").json()
    alpha_id = context["schools"][0]["id"]

    response = dashboard_client.get(f"/api/dashboard/schools/{alpha_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["school"]["building_count"] == 2
    assert payload["metrics"]["economic_disadvantage"]["value"] == 50
    assert payload["metrics"]["enrollment"]["value"] == 150
    assert payload["metrics"]["enrollment"]["calculation_label"] == (
        "Sum across portfolio buildings"
    )
    assert payload["comparison"]["portfolio"]["value"] == 60


def test_compare_limits_selection_and_does_not_rank(dashboard_client: TestClient) -> None:
    context = dashboard_client.get("/api/dashboard/context").json()
    school_ids = ",".join(school["id"] for school in context["schools"])

    response = dashboard_client.get(f"/api/dashboard/compare?school_ids={school_ids}")

    assert response.status_code == 200
    assert response.json()["ranking_applied"] is False
    assert len(response.json()["schools"]) == 2


def test_normal_dashboard_responses_are_under_half_a_second(
    dashboard_client: TestClient,
) -> None:
    start = time.perf_counter()
    response = dashboard_client.get("/api/dashboard/overview")
    elapsed = time.perf_counter() - start

    assert response.status_code == 200
    assert elapsed < 0.5


def test_missing_snapshot_has_honest_error(tmp_path: Path) -> None:
    with TestClient(create_app(dashboard_database_path=tmp_path / "missing.sqlite")) as client:
        response = client.get("/api/dashboard/context")

    assert response.status_code == 503
    assert "not built" in response.json()["detail"]
