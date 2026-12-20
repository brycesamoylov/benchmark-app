"""Assessment Trends source adapters, calculations, and reversible imports."""

import csv
from datetime import UTC, datetime
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from apps.api.main import create_app
from database.base import Base
from database.models import AssessmentResult, DatasetVersion, District, IntermediateSchoolDistrict
from packages.assessment_trends import service


def _historical(first_value: object = 0.025) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "all data"
    sheet.append(list(service.HISTORICAL_HEADERS))
    headers = [cell.value for cell in sheet[1]]
    for school, value in (("Academy One", first_value), ("Academy Two", 1)):
        for year in ("2022-23", "2023-24", "2024-25"):
            row = {header: None for header in headers}
            row.update(
                {
                    "School": school,
                    "School Year": year,
                    "M-STEP Math %": value,
                    "M-STEP ELA %": "*" if school == "Academy One" else 0,
                }
            )
            sheet.append([row[header] for header in headers])
    output = BytesIO()
    book.save(output)
    return output.getvalue()


@pytest.fixture
def environment(tmp_path):
    database = tmp_path / "trends.sqlite"
    engine = create_engine(f"sqlite+pysqlite:///{database.as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        isd = IntermediateSchoolDistrict(isd_code="00001", name="ISD")
        first = District(isd=isd, district_code="10001", name="Academy One")
        second = District(isd=isd, district_code="10002", name="Academy Two")
        session.add_all([first, second])
        session.flush()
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
                            "portfolio_school_id": f"academy-{index}",
                            "portfolio_school_name": district.name,
                            "district_code": district.district_code,
                            "building_code": f"2000{index}",
                            "display_order": index,
                        }
                        for index, district in enumerate((first, second), 1)
                    ]
                },
            )
        )
        session.commit()
    with TestClient(
        create_app(
            dashboard_database_path=database,
            dashboard_static_path=tmp_path / "none",
            local_admin_enabled=True,
        )
    ) as client:
        yield client, engine
    engine.dispose()


def _apply(client: TestClient, content: bytes) -> dict:
    preview = client.post(
        "/api/assessment-trends/admin/import/preview",
        files={"file": ("historical.xlsx", content)},
    )
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    assert payload["can_apply"]
    response = client.post(
        "/api/assessment-trends/admin/import/apply",
        files={"file": ("historical.xlsx", content)},
        data={"checksum": payload["checksum"], "resolutions": "{}"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_school_latest_uses_imported_year_and_preserves_suppression(environment):
    client, engine = environment
    _apply(client, _historical())
    book = Workbook()
    sheet = book.active
    sheet.title = "Export"
    sheet.append(["Location", "School Year", "Report Category", "% Met Benchmark M-STEP - Math (All Grades)", "% Met Benchmark M-STEP - ELA (All Grades)"])
    for location, math, ela in [("Academy One (10001)", "*", "<5%"), ("Academy Two (10002)", 0, .5), ("Statewide", .4, .6)]:
        sheet.append([location, "2025-26", "All Students/Staff", math, ela])
    stream = BytesIO()
    book.save(stream)
    _apply(client, stream.getvalue())
    response = client.get("/api/assessment-trends/schools/10001/latest?subject=Math")
    assert response.status_code == 200
    data = response.json()
    assert data["year"] == "2025-26"
    assert data["values"]["Math"]["status"] == "suppressed"
    assert data["values"]["Math"]["numeric"] is None
    assert data["values"]["ELA"]["display"] == "<5%"
    assert data["portfolio_average"] == 0
    assert data["reporting_schools"] == 1
    assert data["michigan"]["numeric"] == 40
    historical = client.get("/api/assessment-trends/schools/10001/latest?subject=Math&year=2024-25").json()
    assert historical["year"] == "2024-25"
    assert historical["values"]["Math"]["status"] == "suppressed"
    missing = client.get("/api/assessment-trends/schools/10001/latest?subject=Math&year=2026-27").json()
    assert missing["year"] == "2026-27"
    assert missing["values"]["Math"]["numeric"] is None
    assert missing["values"]["Math"]["status"] == "unavailable"
    assert missing["portfolio_average"] is None
    assert missing["michigan"]["numeric"] is None
    with Session(engine) as session:
        assert "2024-25" in service.comparison_response(session)["available_years"]


def test_historical_parser_preserves_zero_100_suppression_and_blanks(environment):
    _, engine = environment
    with Session(engine) as session:
        preview = service.preview_import(session, _historical(), "historical.xlsx")
    assert preview["source_rows"] == 6
    assert preview["normalized_records"] == 36
    assert preview["portfolio"] == {"matched": 2, "expected": 2}
    assert preview["statuses"] == {
        "reported": 6,
        "suppressed": 6,
        "qualified": 0,
        "unavailable": 24,
    }
    assert preview["can_apply"]


def test_comparison_requires_numeric_endpoints_and_removal_restores(environment):
    client, engine = environment
    first = _apply(client, _historical())
    comparison = client.get("/api/assessment-trends/comparison?period=history").json()
    assert len(comparison["rows"]) == 2
    assert comparison["rows"][0]["values"]["2022-23"]["display"] == "<5%"
    assert comparison["rows"][0]["change"] is None
    assert comparison["rows"][1]["values"]["2022-23"]["numeric"] == 100
    second = _apply(client, _historical(0.5))
    assert client.get("/api/assessment-trends/comparison").json()["rows"][0]["change"] == 0
    assert (
        client.delete(f"/api/assessment-trends/admin/imports/{second['import_id']}").status_code
        == 200
    )
    assert client.get("/api/assessment-trends/comparison").json()["rows"][0]["change"] is None
    assert client.get("/api/assessment-trends/export.csv").content.startswith(b"\xef\xbb\xbf")
    assert (
        client.delete(f"/api/assessment-trends/admin/imports/{first['import_id']}").status_code
        == 200
    )
    assert client.get("/api/assessment-trends/comparison").json()["rows"] == []
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AssessmentResult)) == 72


@pytest.mark.parametrize("bad_value", [101, -1, "not a percent"])
def test_invalid_percent_blocks_apply(environment, bad_value):
    _, engine = environment
    with Session(engine) as session:
        preview = service.preview_import(session, _historical(bad_value), "historical.xlsx")
    assert not preview["can_apply"]
    assert preview["errors"]


def test_latest_comparison_and_fixed_cohort_do_not_mix_school_coverage(environment):
    client, _ = environment
    book = load_workbook(BytesIO(_historical(0.5)))
    sheet = book.active
    headers = [cell.value for cell in sheet[1]]
    # Both schools report at endpoints, but only one reports in the middle year.
    for row in sheet.iter_rows(min_row=2):
        school, year = row[headers.index("School")].value, row[headers.index("School Year")].value
        values = {"2022-23": 0.1, "2023-24": 0.3, "2024-25": 0.5}
        row[headers.index("M-STEP Math %")].value = (
            values[year]
            if school == "Academy One"
            else (None if year == "2023-24" else values[year] + 0.1)
        )
    output = BytesIO()
    book.save(output)
    _apply(client, output.getvalue())
    latest = client.get("/api/assessment-trends/comparison").json()
    assert latest["years"] == ["2023-24", "2024-25"]
    assert latest["summary"]["paired_schools"] == 1
    assert latest["summary"]["average_endpoint_change"] == 20
    full = client.get("/api/assessment-trends/comparison?period=history").json()
    assert full["summary"]["paired_schools"] == 2
    assert full["summary"]["average_endpoint_change"] == 40
    assert full["summary"]["comparable_trend"] == {
        "schools": 1,
        "values": {"2022-23": 10, "2023-24": 30, "2024-25": 50},
    }
    assert full["rows"][1]["latest_year_change"] is None
    assert full["rows"][1]["full_period_change"] == 40
    exported = list(
        csv.reader(
            client.get("/api/assessment-trends/export.csv").text.lstrip("\ufeff").splitlines()
        )
    )
    assert "Latest available change" in exported[1][-2]
    assert "Full-period change" in exported[1][-1]
    assert exported[3][-2] == ""
    assert float(exported[3][-1]) == 40
    single = client.get(
        "/api/assessment-trends/comparison?start_year=2024-25&end_year=2024-25"
    ).json()
    assert single["summary"]["average_endpoint_change"] is None
    assert single["summary"]["paired_schools"] == 0
    assert all(row["change"] is None for row in single["rows"])
    unavailable = client.get("/api/assessment-trends/comparison?end_year=2025-26").json()
    assert unavailable["warnings"] == ["End year 2025-26 is unavailable for this measure."]
    reverse = client.get(
        "/api/assessment-trends/comparison?start_year=2024-25&end_year=2022-23"
    ).json()
    assert reverse["selection"]["start_year"] == "2022-23"
    assert reverse["summary"]["average_endpoint_change"] == 40
