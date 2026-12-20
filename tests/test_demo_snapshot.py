"""Tests for the compact, idempotent dashboard snapshot."""

import csv
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from database.models import AssessmentResult, ImportJob, School
from database.models.imports import ImportStatus
from packages.importers.demo_snapshot import build_demo_snapshot, load_portfolio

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
    "% Met Benchmark M-STEP - ELA (3rd Grade)",
    "# Met Benchmark M-STEP - ELA (3rd Grade)",
    "4-Year Graduation Rate",
    "4-Year Graduates",
    "4-Year Dropout Rate",
    "4-Year Dropouts",
]


def _write_source(path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([*DIMENSIONS, *MEASURES])
        for name, entity, building, district in (
            ("Portfolio Academy", "LEA School", "00123", "00045"),
            ("Not Configured", "LEA School", "00999", "00045"),
            ("Statewide", "Statewide", "", ""),
        ):
            writer.writerow(
                [
                    name,
                    "2024-25",
                    "All Students/Staff",
                    entity,
                    "Elementary",
                    "City",
                    "Example",
                    building,
                    "Synthetic District" if district else "",
                    district,
                    "Synthetic ISD" if district else "",
                    "07" if district else "",
                    150,
                    62,
                    140,
                    94,
                    45,
                    63,
                    88,
                    80,
                    12,
                    11,
                ]
            )


def _write_portfolio(path: Path, building_code: str = "123") -> None:
    path.write_text(
        "district_code,building_code,display_order\n45," + building_code + ",2\n",
        encoding="utf-8",
    )


def test_portfolio_codes_remain_zero_padded(tmp_path: Path) -> None:
    portfolio = tmp_path / "portfolio.csv"
    _write_portfolio(portfolio)

    school = load_portfolio(portfolio)[0]

    assert school.district_code == "00045"
    assert school.building_code == "00123"
    assert school.display_order == 2


def test_snapshot_filters_portfolio_keeps_state_and_is_idempotent(tmp_path: Path) -> None:
    source = tmp_path / "k12.csv"
    portfolio = tmp_path / "portfolio.csv"
    database = tmp_path / "demo.sqlite"
    _write_source(source)
    _write_portfolio(portfolio)

    first = build_demo_snapshot(source, portfolio, database)
    repeated = build_demo_snapshot(source, portfolio, database)

    assert first.status == ImportStatus.SUCCEEDED
    assert repeated.status == ImportStatus.SKIPPED
    assert first.source_rows_read == 3
    assert first.portfolio_schools == 1
    assert first.portfolio_buildings == 1
    assert first.facts_by_table == {
        "assessment_results": 2,
        "attendance": 2,
        "demographics": 2,
        "dropout": 2,
        "enrollment": 2,
        "graduation": 2,
    }
    assert first.statewide_facts == 6

    engine = create_engine(f"sqlite+pysqlite:///{database.as_posix()}")
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(School)) == 1
        assert session.scalar(select(func.count()).select_from(AssessmentResult)) == 2
        assert session.scalar(select(func.count()).select_from(ImportJob)) == 2
    engine.dispose()


def test_snapshot_rebuild_replaces_previous_database(tmp_path: Path) -> None:
    source = tmp_path / "k12.csv"
    portfolio = tmp_path / "portfolio.csv"
    database = tmp_path / "demo.sqlite"
    _write_source(source)
    _write_portfolio(portfolio)
    build_demo_snapshot(source, portfolio, database)

    rebuilt = build_demo_snapshot(source, portfolio, database, rebuild=True)

    engine = create_engine(f"sqlite+pysqlite:///{database.as_posix()}")
    with Session(engine) as session:
        assert rebuilt.status == ImportStatus.SUCCEEDED
        assert session.scalar(select(func.count()).select_from(ImportJob)) == 1
    engine.dispose()


def test_grouped_portfolio_preserves_one_organization_with_multiple_buildings(
    tmp_path: Path,
) -> None:
    source = tmp_path / "k12.csv"
    portfolio = tmp_path / "portfolio.csv"
    database = tmp_path / "demo.sqlite"
    _write_source(source)
    with source.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "Portfolio Academy Upper",
                "2024-25",
                "All Students/Staff",
                "LEA School",
                "Middle",
                "City",
                "Example",
                "00456",
                "Synthetic District",
                "00045",
                "Synthetic ISD",
                "07",
                50,
                58,
                48,
                93,
                55,
                27,
                89,
                40,
                11,
                5,
            ]
        )
    portfolio.write_text(
        "portfolio_school_id,portfolio_school_name,district_code,building_code,display_order\n"
        "portfolio_academy,Portfolio Academy,00045,00123,1\n"
        "portfolio_academy,Portfolio Academy,00045,00456,1\n",
        encoding="utf-8",
    )

    summary = build_demo_snapshot(source, portfolio, database)

    assert summary.portfolio_schools == 1
    assert summary.portfolio_buildings == 2


def test_snapshot_rejects_configured_building_missing_from_source(tmp_path: Path) -> None:
    source = tmp_path / "k12.csv"
    portfolio = tmp_path / "portfolio.csv"
    database = tmp_path / "demo.sqlite"
    _write_source(source)
    _write_portfolio(portfolio, building_code="888")

    with pytest.raises(ValueError, match="00045/00888"):
        build_demo_snapshot(source, portfolio, database)


def test_portfolio_rejects_conflicting_goal_keys_within_group(tmp_path: Path) -> None:
    portfolio = tmp_path / "portfolio.csv"
    portfolio.write_text(
        "portfolio_school_id,portfolio_school_name,district_code,building_code,"
        "display_order,goal_school_key\n"
        "academy,Portfolio Academy,00045,00123,1,CIR\n"
        "academy,Portfolio Academy,00045,00456,1,UMB\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="conflicting goal_school_key"):
        load_portfolio(portfolio)


def test_portfolio_rejects_goal_key_shared_by_different_groups(tmp_path: Path) -> None:
    portfolio = tmp_path / "portfolio.csv"
    portfolio.write_text(
        "portfolio_school_id,portfolio_school_name,district_code,building_code,"
        "display_order,goal_school_key\n"
        "academy_one,,00045,00123,1,CIR\n"
        "academy_two,,00046,00456,2,CIR\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="assigned to multiple schools"):
        load_portfolio(portfolio)
