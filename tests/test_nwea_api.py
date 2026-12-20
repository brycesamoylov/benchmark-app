"""End-to-end NWEA preview, upsert, analytics, and capability tests."""

from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from apps.api.main import create_app
from database.base import Base
from database.models import DatasetVersion, District, IntermediateSchoolDistrict, School


@pytest.fixture
def nwea_environment(tmp_path: Path) -> Generator[tuple[TestClient, Path, dict[str, str]]]:
    database = tmp_path / "nwea.sqlite"
    engine = create_engine(f"sqlite+pysqlite:///{database.as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        isd = IntermediateSchoolDistrict(isd_code="07", name="Synthetic ISD")
        district = District(isd=isd, district_code="10001", name="Synthetic District")
        first = School(district=district, school_code="00101", name="Academy Building")
        second = School(district=district, school_code="00102", name="Montessori Building")
        former = School(
            district=district,
            school_code="00999",
            name="Legacy Academy",
            active=False,
        )
        session.add_all([first, second, former])
        session.flush()
        session.add(
            DatasetVersion(
                dataset="k12_data_demo",
                version="synthetic",
                school_year="2024-25",
                source="synthetic-test.csv",
                checksum="nwea-test",
                imported_at=datetime.now(UTC),
                metadata_json={
                    "portfolio": [
                        {
                            "portfolio_school_id": "academy",
                            "portfolio_school_name": "Synthetic Cirrus Elementary",
                            "goal_school_key": "CIR",
                            "district_code": "10001",
                            "building_code": "00101",
                        },
                        {
                            "portfolio_school_id": "montessori",
                            "portfolio_school_name": "Synthetic Umber Learning",
                            "goal_school_key": "UMB",
                            "district_code": "10001",
                            "building_code": "00102",
                        },
                    ]
                },
            )
        )
        session.commit()
        ids = {"first": str(first.id), "second": str(second.id), "former": str(former.id)}
    engine.dispose()
    app = create_app(
        dashboard_database_path=database,
        dashboard_static_path=tmp_path / "missing-static",
        local_admin_enabled=True,
    )
    with TestClient(app) as client:
        yield client, database, ids


def test_preview_resolves_exact_keys_then_apply_is_idempotent(
    nwea_environment: tuple[TestClient, Path, dict[str, str]],
) -> None:
    client, _, _ = nwea_environment
    payload = {
        "year": 2025,
        "season": "spring",
        "paste": "CIR\t51\t62%\t47\tCIR\t49\t58\t45",
        "resolutions": {},
    }

    preview = client.post("/api/nwea/admin/import/preview", json=payload)
    assert preview.status_code == 200
    assert preview.json()["counts"] == {
        "new": 2,
        "updated": 0,
        "unchanged": 0,
        "errors": 0,
        "unresolved": 0,
        "excluded": 0,
    }
    assert {row["match"] for row in preview.json()["rows"]} == {"portfolio_key"}

    applied = client.post("/api/nwea/admin/import/apply", json=payload)
    assert applied.status_code == 200
    repeated = client.post("/api/nwea/admin/import/apply", json=payload)
    assert repeated.json()["counts"]["unchanged"] == 2

    payload["paste"] = "CIR\t55\t62\t47\tCIR\t49\t58\t45"
    changed = client.post("/api/nwea/admin/import/preview", json=payload).json()
    assert changed["counts"]["updated"] == 1
    assert changed["counts"]["unchanged"] == 1


def test_manual_resolution_saves_case_insensitive_exact_alias_and_former_filter(
    nwea_environment: tuple[TestClient, Path, dict[str, str]],
) -> None:
    client, _, ids = nwea_environment
    payload = {
        "year": 2024,
        "season": "winter",
        "paste": "  Legacy Key  \t40\t50\t60\t\t\t\t",
        "resolutions": {},
    }
    unresolved = client.post("/api/nwea/admin/import/preview", json=payload).json()
    assert unresolved["unresolved"][0]["normalized_acronym"] == "legacy key"

    payload["resolutions"] = {"legacy key": ids["former"]}
    assert client.post("/api/nwea/admin/import/apply", json=payload).status_code == 200
    default_overview = client.get("/api/nwea/overview?year=2024&season=winter&subject=ela").json()
    assert default_overview["schools"] == []
    included = client.get(
        "/api/nwea/overview?year=2024&season=winter&subject=ela&include_former=true"
    ).json()
    assert included["schools"][0]["school_name"] == "Legacy Academy"

    next_preview = client.post(
        "/api/nwea/admin/import/preview",
        json={**payload, "year": 2025, "paste": "LEGACY   KEY\t41\t51\t61", "resolutions": {}},
    ).json()
    assert next_preview["rows"][0]["match"] == "alias"


def test_official_code_and_multiple_aliases_can_resolve_one_school(
    nwea_environment: tuple[TestClient, Path, dict[str, str]],
) -> None:
    client, _, ids = nwea_environment
    official = client.post(
        "/api/nwea/admin/import/preview",
        json={"year": 2023, "season": "fall", "paste": "00101\t10\t20\t30"},
    ).json()
    assert official["rows"][0]["match"] == "school_code"

    for year, alias in ((2023, "CIR-LAB"), (2024, "Cloud-Cirrus")):
        response = client.post(
            "/api/nwea/admin/import/apply",
            json={
                "year": year,
                "season": "winter",
                "paste": f"{alias}\t40\t50\t60",
                "resolutions": {alias: ids["first"]},
            },
        )
        assert response.status_code == 200

    aliases = client.get("/api/nwea/admin/data").json()["aliases"]
    mapped = [alias for alias in aliases if alias["school_id"] == ids["first"]]
    assert {alias["normalized_alias"] for alias in mapped} == {"cir-lab", "cloud-cirrus"}


def test_preview_can_exclude_and_restore_records_before_apply(
    nwea_environment: tuple[TestClient, Path, dict[str, str]],
) -> None:
    client, _, _ = nwea_environment
    payload = {
        "year": 2025,
        "season": "spring",
        "paste": "CIR\t51\t62\t47\tCIR\t49\t58\t45\nOLD\t40\t50\t30",
        "resolutions": {},
    }
    initial = client.post("/api/nwea/admin/import/preview", json=payload).json()
    assert initial["can_apply"] is False
    assert initial["unresolved"][0]["keys"] == ["2:ela"]

    payload["exclusions"] = ["2:ela", "1:math"]
    reduced = client.post("/api/nwea/admin/import/preview", json=payload).json()
    assert reduced["can_apply"] is True
    assert reduced["counts"] == {
        "new": 1,
        "updated": 0,
        "unchanged": 0,
        "errors": 0,
        "unresolved": 0,
        "excluded": 2,
    }
    assert {row["key"] for row in reduced["excluded_rows"]} == {"1:math", "2:ela"}

    applied = client.post("/api/nwea/admin/import/apply", json=payload)
    assert applied.status_code == 200
    stored = client.get("/api/nwea/admin/data").json()["records"]
    assert [(row["school_name"], row["subject"]) for row in stored] == [
        ("Synthetic Cirrus Elementary", "ela")
    ]


def test_analytics_remain_readable_when_management_is_disabled(
    nwea_environment: tuple[TestClient, Path, dict[str, str]], tmp_path: Path
) -> None:
    _, database, _ = nwea_environment
    app = create_app(
        dashboard_database_path=database,
        dashboard_static_path=tmp_path / "missing-static-2",
        local_admin_enabled=False,
    )
    with TestClient(app) as client:
        assert client.get("/api/nwea/context").json()["can_manage"] is False
        assert client.get("/api/nwea/overview").status_code == 200
        denied = client.post(
            "/api/nwea/admin/import/preview",
            json={"year": 2025, "season": "spring", "paste": "CIR\t1\t2\t3"},
        )
        assert denied.status_code == 403


def test_record_edit_delete_and_historical_school_registration(
    nwea_environment: tuple[TestClient, Path, dict[str, str]],
) -> None:
    client, _, ids = nwea_environment
    payload = {"year": 2025, "season": "fall", "paste": "CIR\t10\t20\t30", "resolutions": {}}
    client.post("/api/nwea/admin/import/apply", json=payload)
    admin = client.get("/api/nwea/admin/data").json()
    record = admin["records"][0]
    edited = client.put(
        f"/api/nwea/admin/records/{record['id']}",
        json={
            "school_id": ids["first"],
            "year": 2025,
            "season": "fall",
            "subject": "ela",
            "median_growth": 11,
            "percent_meeting_growth": None,
            "average_achievement_percentile": 31,
        },
    )
    assert edited.status_code == 200
    assert client.delete(f"/api/nwea/admin/records/{record['id']}").status_code == 204

    district = admin["district_options"][0]
    historical = client.post(
        "/api/nwea/admin/historical-schools",
        json={
            "district_id": district["id"],
            "school_code": "00888",
            "name": "Closed Charter",
            "alias": "CLOSED",
        },
    )
    assert historical.status_code == 200
    assert historical.json()["current"] is False


def test_intact_new_only_import_can_be_removed_as_one_batch(
    nwea_environment: tuple[TestClient, Path, dict[str, str]],
) -> None:
    client, _, _ = nwea_environment
    applied = client.post(
        "/api/nwea/admin/import/apply",
        json={
            "year": 2025,
            "season": "winter",
            "paste": "CIR\t10\t20\t30\tCIR\t11\t21\t31",
        },
    ).json()

    admin = client.get("/api/nwea/admin/data").json()
    batch = admin["history"][0]
    assert batch["id"] == applied["batch_id"]
    assert batch["records_linked"] == 2
    assert batch["can_remove"] is True
    assert batch["removal_block_reason"] is None

    removed = client.delete(f"/api/nwea/admin/imports/{batch['id']}")
    assert removed.status_code == 200
    assert removed.json() == {"status": "removed", "records_removed": 2}
    after = client.get("/api/nwea/admin/data").json()
    assert after["records"] == []
    assert after["history"] == []


def test_import_removal_is_blocked_after_overwrite_or_later_change(
    nwea_environment: tuple[TestClient, Path, dict[str, str]],
) -> None:
    client, _, _ = nwea_environment
    original = client.post(
        "/api/nwea/admin/import/apply",
        json={"year": 2025, "season": "spring", "paste": "CIR\t10\t20\t30"},
    ).json()
    updated = client.post(
        "/api/nwea/admin/import/apply",
        json={"year": 2025, "season": "spring", "paste": "CIR\t40\t50\t60"},
    ).json()

    admin = client.get("/api/nwea/admin/data").json()
    batches = {batch["id"]: batch for batch in admin["history"]}
    assert batches[updated["batch_id"]]["can_remove"] is False
    assert "updated existing records" in batches[updated["batch_id"]]["removal_block_reason"]
    assert batches[original["batch_id"]]["can_remove"] is False
    assert "changed or deleted" in batches[original["batch_id"]]["removal_block_reason"]

    blocked = client.delete(f"/api/nwea/admin/imports/{updated['batch_id']}")
    assert blocked.status_code == 409
    assert client.get("/api/nwea/admin/data").json()["records"][0]["median_growth"] == 40.0


def test_board_report_reuses_three_year_school_history_and_exports_pdf(
    nwea_environment: tuple[TestClient, Path, dict[str, str]],
) -> None:
    client, _, ids = nwea_environment
    for year, growth in ((2023, 30), (2024, 35), (2025, 44)):
        applied = client.post(
            "/api/nwea/admin/import/apply",
            json={
                "year": year,
                "season": "winter",
                "paste": f"CIR\t{growth}\t50\t40\tCIR\t{growth + 1}\t51\t41",
            },
        )
        assert applied.status_code == 200

    query = f"school_id={ids['first']}&season=winter&subjects=ela,math&grades=K-8"
    preview = client.get(f"/api/nwea/reports/board?{query}")
    assert preview.status_code == 200
    report = preview.json()
    assert report["years"] == [2023, 2024, 2025]
    assert report["charts"][0]["series"][2]["values"]["median_growth"] == 44.0
    assert report["charts"][1]["series"][2]["values"]["median_growth"] == 45.0
    assert report["testing_note"] == "Growth based on Fall to Winter testing"
    assert report["grades"] == "K-8"
    assert report["can_export"] is True

    pdf = client.get(f"/api/nwea/reports/board.pdf?{query}")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert "Board_Report.pdf" in pdf.headers["content-disposition"]
    assert pdf.content.startswith(b"%PDF")
    assert len(pdf.content) > 2_000

    from base64 import b64encode
    from io import BytesIO

    from PIL import Image

    from packages.reports.board_pdf import style_board_report

    image = BytesIO()
    Image.new("RGB", (100, 25), "navy").save(image, format="PNG")
    appearance = {
        "logo": "data:image/png;base64," + b64encode(image.getvalue()).decode(),
        "year_colors": {"2023": "#123456", "2024": "#abcdef"},
    }
    styled_pdf = client.post(f"/api/nwea/reports/board.pdf?{query}", json=appearance)
    assert styled_pdf.status_code == 200
    assert styled_pdf.content.startswith(b"%PDF")
    assert b"/Subtype /Image" in styled_pdf.content
    styled = style_board_report(report, {2023: "#123456"})
    assert all(chart["series"][0]["color"] == "#123456" for chart in styled["charts"])
    for before, after in zip(report["charts"], styled["charts"], strict=True):
        assert [item["values"] for item in before["series"]] == [
            item["values"] for item in after["series"]
        ]
    assert client.get(f"/api/nwea/reports/board?{query}").json() == report
    for invalid in (
        {"year_colors": {"2023": "red"}},
        {"logo": "data:image/svg+xml;base64,AAAA"},
        {"logo": "data:image/png;base64,AAAA"},
    ):
        rejected = client.post(f"/api/nwea/reports/board.pdf?{query}", json=invalid)
        assert rejected.status_code == 422


def test_board_report_marks_missing_values_unavailable_instead_of_zero(
    nwea_environment: tuple[TestClient, Path, dict[str, str]],
) -> None:
    client, _, ids = nwea_environment
    client.post(
        "/api/nwea/admin/import/apply",
        json={"year": 2025, "season": "spring", "paste": "CIR\t44\t\t37"},
    )
    report = client.get(
        f"/api/nwea/reports/board?school_id={ids['first']}&season=spring&subjects=ela"
    ).json()
    assert report["charts"][0]["series"][0]["values"]["percent_meeting_growth"] is None
    assert "unavailable" in report["warnings"][-1]
    assert report["warnings"][0].startswith("School grade range is unavailable")
