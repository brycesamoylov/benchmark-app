"""School Index parsing, portfolio boundaries, and version rollback."""

from datetime import UTC, datetime
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from apps.api.main import create_app
from database.base import Base
from database.models import (
    DatasetVersion,
    District,
    IntermediateSchoolDistrict,
    School,
    SchoolIndexRecord,
)
from packages.school_index import service


def workbook_bytes(changes=None, extra=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "Official results"
    headers = sorted(service.REQUIRED_COLUMNS) + (["FutureField"] if extra else [])
    sheet.append(headers)
    for i, value in enumerate((0, 100, 90)):
        row = dict.fromkeys(headers, "--")
        row.update(
            SchoolYear="2024-2025",
            ISDCode="00007",
            ISDName="Synthetic ISD",
            DistrictCode="10001",
            DistrictName="Synthetic District",
            BuildingCode=f"{101+i:05d}",
            BuildingName=f"Synthetic Building {i}",
            SchoolStatus="Closed" if i == 1 else "Open Active",
            CloseDate=45838 if i == 1 else None,
            SupportCategoryName="Universal Support",
            SupportCategoryReason="None",
            SupportCategoryNewOrRepeated="Repeated",
            ActualGradeListSearchable="KG,1,2",
            OverallIndex=value,
            GrowthIndex=0 if i == 0 else "--",
            FutureField="kept",
        )
        if changes:
            row.update(changes.get(i, {}))
        sheet.append([row.get(header) for header in headers])
    output = BytesIO()
    book.save(output)
    return output.getvalue()


@pytest.fixture
def environment(tmp_path):
    database = tmp_path / "index.sqlite"
    engine = create_engine(f"sqlite+pysqlite:///{database.as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        isd = IntermediateSchoolDistrict(isd_code="00007", name="Synthetic ISD")
        district = District(isd=isd, district_code="10001", name="Synthetic District")
        session.add_all(
            [School(district=district, school_code=code, name=code) for code in ("00101", "00102")]
        )
        session.add(
            DatasetVersion(
                dataset="k12_data_demo",
                version="test",
                school_year="2024-25",
                source="synthetic",
                checksum="synthetic",
                imported_at=datetime.now(UTC),
                metadata_json={
                    "portfolio": [
                        {
                            "portfolio_school_id": "academy",
                            "portfolio_school_name": "Synthetic Academy",
                            "district_code": "10001",
                            "building_code": code,
                        }
                        for code in ("00101", "00102")
                    ]
                },
            )
        )
        session.commit()
    with TestClient(
        create_app(dashboard_database_path=database, dashboard_static_path=tmp_path / "none")
    ) as client:
        yield client, engine, database
    engine.dispose()


def apply(client, content):
    preview = client.post(
        "/api/school-index/admin/import/preview", files={"file": ("index.xlsx", content)}
    )
    assert preview.status_code == 200
    response = client.post(
        "/api/school-index/admin/import/apply",
        files={"file": ("index.xlsx", content)},
        data={"checksum": preview.json()["checksum"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_parser_preserves_identifiers_missing_values_and_extra_metadata():
    parsed = service.parse_school_index(workbook_bytes(extra=True), "index.xlsx")
    assert not parsed.errors
    assert parsed.source_sheet == "Official results"
    assert parsed.school_year == "2024-25"
    assert parsed.rows[0]["school_code"] == "00101"
    assert parsed.rows[0]["overall_index"] == 0
    assert parsed.rows[1]["overall_index"] == 100
    assert parsed.rows[1]["growth_index"] is None
    assert parsed.rows[1]["close_date"].isoformat() == "2025-06-30"
    assert parsed.rows[0]["source_metadata"]["FutureField"] == "kept"
    assert parsed.rows[1]["source_metadata"]["missing_markers"]["growth_index"] == "--"


@pytest.mark.parametrize(
    "changes",
    [
        {1: {"SchoolYear": "2023-2024"}},
        {1: {"BuildingCode": "00101"}},
        {0: {"GrowthIndex": 101}},
        {0: {"GrowthIndex": "NaN"}},
        {0: {"GrowthIndex": "Infinity"}},
        {0: {"SchoolYear": "2024-2027"}},
    ],
)
def test_parser_rejects_invalid_workbooks(changes):
    assert service.parse_school_index(workbook_bytes(changes), "index.xlsx").errors


def test_portfolio_boundary_medians_and_idempotency(environment):
    client, engine, _ = environment
    content = workbook_bytes()
    result = apply(client, content)
    assert result["portfolio"]["matched_buildings"] == 2
    assert len(result["portfolio"]["closed"]) == 1
    assert apply(client, content)["status"] == "unchanged"
    data = client.get("/api/school-index/overview").json()
    assert data["summary"]["overall_median"] == 50
    assert data["summary"]["support_counts"]["universal"] == 2
    assert data["groups"][0]["overall_value"] is None
    assert data["groups"][0]["overall_min"] == 0
    assert data["components"][1]["median"] == 0
    assert data["components"][1]["reported_buildings"] == 1
    assert "Synthetic Building 2" not in str(data)
    assert client.get("/api/school-index/schools/nonportfolio").status_code == 404
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(SchoolIndexRecord)) == 3
        assert session.scalar(select(func.count()).select_from(School)) == 2
        assert (
            session.scalar(
                select(func.count())
                .select_from(SchoolIndexRecord)
                .where(SchoolIndexRecord.school_id.is_(None))
            )
            == 1
        )
        records = service.search_statewide_records(
            session, service.active_import(session), query="Building 2", grade="KG"
        )
        assert len(records) == 1


def test_corrected_import_removal_restores_previous_version(environment):
    client, _, _ = environment
    first_content = workbook_bytes()
    first = apply(client, first_content)
    second = apply(client, workbook_bytes({0: {"OverallIndex": 80}}))
    assert client.get("/api/school-index/overview").json()["summary"]["overall_median"] == 90
    assert (
        client.delete(f"/api/school-index/admin/imports/{second['import_id']}").json()[
            "fallback_import_id"
        ]
        == first["import_id"]
    )
    assert client.get("/api/school-index/overview").json()["summary"]["overall_median"] == 50
    client.delete(f"/api/school-index/admin/imports/{first['import_id']}")
    assert client.get("/api/school-index/overview").json()["summary"] is None
    assert apply(client, first_content)["status"] == "restored"


def test_preview_checksum_and_admin_guards(environment, tmp_path):
    client, _, database = environment
    content = workbook_bytes()
    assert (
        client.post(
            "/api/school-index/admin/import/apply",
            files={"file": ("index.xlsx", content)},
            data={"checksum": "wrong"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/school-index/admin/import/preview", files={"file": ("bad.xlsx", b"not excel")}
        ).json()["can_apply"]
        is False
    )
    with TestClient(
        create_app(
            dashboard_database_path=database,
            dashboard_static_path=tmp_path / "none",
            local_admin_enabled=False,
        )
    ) as readonly:
        assert readonly.get("/api/school-index/context").json()["can_manage"] is False
        assert (
            readonly.post(
                "/api/school-index/admin/import/preview", files={"file": ("index.xlsx", content)}
            ).status_code
            == 403
        )


def test_reviewer_seed_preserves_local_data_and_does_not_restore_removed_import(
    environment, tmp_path
):
    from packages.school_index.bootstrap import seed_workbook

    client, engine, database = environment
    source = tmp_path / "202425_School_Index_Results.xlsx"
    source.write_bytes(workbook_bytes())
    newer = apply(client, workbook_bytes({0: {"OverallIndex": 80}}))
    with Session(engine) as session:
        school = session.scalar(select(School).where(School.school_code == "00101"))
        school.name = "Reviewer changed this name"
        session.commit()
    assert seed_workbook(database, source)["status"] == "applied"
    assert client.get("/api/school-index/overview").json()["summary"]["overall_median"] == 90
    assert seed_workbook(database, source)["status"] == "present"
    with Session(engine) as session:
        assert (
            session.scalar(select(School.name).where(School.school_code == "00101"))
            == "Reviewer changed this name"
        )
    client.delete(f"/api/school-index/admin/imports/{newer['import_id']}")
    active = client.get("/api/school-index/context").json()["history"]
    for item in active:
        if item["status"] == "active":
            client.delete(f"/api/school-index/admin/imports/{item['id']}")
    assert seed_workbook(database, source)["status"] == "present"
    assert client.get("/api/school-index/overview").json()["summary"] is None
