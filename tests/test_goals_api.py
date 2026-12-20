"""Contract tests for goal status and multi-grain evidence APIs."""

import csv
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.importers.demo_snapshot import build_demo_snapshot

ROOT = Path(__file__).resolve().parents[1]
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
    "Base Count Attendance (All Grades)",
    "Attendance Rate",
    "% Chronically Absent (All Grades)",
    "% Met Benchmark M-STEP - Math (All Grades)",
]


@pytest.fixture
def goals_client(tmp_path: Path) -> Generator[TestClient]:
    source = tmp_path / "goals.csv"
    portfolio = tmp_path / "portfolio.csv"
    database = tmp_path / "goals.sqlite"
    rows = [
        _row("Synthetic Cirrus Elementary", "LEA School", "00101", "10001", 93, 12, 57),
        _row("Synthetic Umber Learning", "LEA School", "00201", "10002", 90, 24, 48),
        _row("Synthetic Solstice Elementary", "LEA School", "00301", "10003", 71, 15, 62),
        _row("Synthetic Solstice Secondary", "LEA School", "00302", "10003", 95, 17, 28),
        _row("Synthetic Lyra Secondary", "LEA School", "00401", "10004", 89, 19, 35),
        _row("Synthetic Cirrus District", "LEA District", "", "10001", 94, 13, 53),
        _row("Synthetic Umber District", "LEA District", "", "10002", 88, 28, 41),
        _row("Synthetic Solstice District", "LEA District", "", "10003", 88, 20, 46),
        _row("Synthetic Lyra District", "LEA District", "", "10004", 91, 16, "*"),
        _row("Statewide", "Statewide", "", "", 95, 21, 58),
    ]
    with source.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([*DIMENSIONS, *MEASURES])
        writer.writerows(rows)
    portfolio.write_text(
        "portfolio_school_id,portfolio_school_name,district_code,building_code,"
        "display_order,goal_school_key\n"
        "cir,Synthetic Cirrus Elementary,10001,00101,1,CIR\n"
        "umb,Synthetic Umber Learning,10002,00201,2,UMB\n"
        "sol,Synthetic Solstice Academy,10003,00301,3,SOL\n"
        "sol,Synthetic Solstice Academy,10003,00302,3,SOL\n"
        "lyr,Synthetic Lyra Secondary,10004,00401,4,LYR\n",
        encoding="utf-8",
    )
    build_demo_snapshot(
        source,
        portfolio,
        database,
        goals_path=ROOT / "examples/synthetic/config/goals/catalog.md",
        goal_rules_path=ROOT / "examples/synthetic/config/goals/rules.json",
    )
    with TestClient(create_app(dashboard_database_path=database)) as client:
        yield client


def _row(
    name: str,
    entity: str,
    building: str,
    district: str,
    attendance: int,
    chronic_absence: int,
    math: int | str,
) -> list[object]:
    configured = entity != "Statewide"
    return [
        name,
        "2024-25",
        "All Students/Staff",
        entity,
        "District" if entity.endswith("District") else "Elementary",
        "City",
        "Example",
        building,
        f"District {district}" if configured else "",
        district,
        "Synthetic ISD" if configured else "",
        "07" if configured else "",
        100,
        attendance,
        chronic_absence,
        math,
    ]


def test_goal_list_is_alphabetical_and_uses_three_statuses(goals_client: TestClient) -> None:
    response = goals_client.get("/api/dashboard/goals?kind=micip")

    assert response.status_code == 200
    payload = response.json()
    assert [school["name"] for school in payload["schools"]] == sorted(
        school["name"] for school in payload["schools"]
    )
    assert payload["summary"] == {
        "schools": 4,
        "goals": 12,
        "statuses": {"met": 2, "not_met": 1, "not_evaluated": 9},
    }
    statuses = {
        goal["id"]: goal["status"] for school in payload["schools"] for goal in school["goals"]
    }
    assert statuses["CIR:micip:1"] == "met"
    assert statuses["UMB:micip:4"] == "not_met"
    assert statuses["SOL:micip:3"] == "met"
    assert statuses["LYR:micip:1"] == "not_evaluated"


def test_authorizer_goals_start_not_evaluated(goals_client: TestClient) -> None:
    payload = goals_client.get("/api/dashboard/goals?kind=authorizer").json()

    assert payload["summary"]["goals"] == 12
    assert payload["summary"]["statuses"] == {
        "met": 0,
        "not_met": 0,
        "not_evaluated": 12,
    }
    academy = next(school for school in payload["schools"] if school["goal_school_key"] == "CIR")
    assert len(academy["supporting_targets"]) == 2


def test_evidence_uses_official_district_not_building_average(goals_client: TestClient) -> None:
    response = goals_client.get("/api/dashboard/goals/SOL:micip:3/evidence")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "met"
    attendance = next(item for item in payload["components"] if item["id"] == "attendance")
    assert attendance["official_result"]["value"] == 88
    assert attendance["comparisons"]["portfolio"]["value"] == 83
    assert len(attendance["comparisons"]["buildings"]) == 2


def test_reported_building_does_not_replace_suppressed_district(
    goals_client: TestClient,
) -> None:
    response = goals_client.get("/api/dashboard/goals/LYR:micip:1/evidence")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "not_evaluated"
    assert payload["components"][0]["official_result"]["source_marker"] == "*"
    assert payload["components"][0]["comparisons"]["portfolio"]["value"] == 35


def test_goal_admin_draft_preview_publish_and_rollback(goals_client: TestClient) -> None:
    initial = goals_client.get("/api/admin/goals")

    assert initial.status_code == 200
    assert initial.json()["published"]["revision"] == 1
    assert initial.json()["draft"] is None

    draft_response = goals_client.post("/api/admin/goals/draft")
    assert draft_response.status_code == 200
    draft = draft_response.json()["draft"]
    metadata = draft["metadata"]
    school = next(item for item in metadata["schools"] if item["goal_school_key"] == "CIR")
    goal = school["authorizer_goals"][0]
    goal["title"] = "Updated authorizer goal"
    metadata["rules"].append(
        {
            "goal_id": goal["id"],
            "evaluation_grain": "district",
            "combination": "all",
            "status_label": "Demo authorizer target · 2024–25",
            "components": [
                {
                    "id": "attendance_target",
                    "domain": "attendance",
                    "metric": "attendance_rate",
                    "operator": "gte",
                    "target": 90,
                    "unit": "percent",
                    "assessment": None,
                    "subject": None,
                    "grade": None,
                    "group": "all_students",
                    "cohort_length": None,
                }
            ],
        }
    )

    saved = goals_client.put(
        "/api/admin/goals/draft",
        json={"schools": metadata["schools"], "rules": metadata["rules"], "note": "Demo edit"},
    )
    assert saved.status_code == 200
    evidence = goals_client.get(f"/api/admin/goals/draft/preview/{goal['id']}/evidence")
    assert evidence.status_code == 200
    assert evidence.json()["status"] == "met"

    published = goals_client.post("/api/admin/goals/publish")
    assert published.status_code == 200
    assert published.json()["published"]["revision"] == 2
    live = goals_client.get("/api/dashboard/goals?kind=authorizer").json()
    live_goal = next(
        item
        for live_school in live["schools"]
        for item in live_school["goals"]
        if item["id"] == goal["id"]
    )
    assert live_goal["title"] == "Updated authorizer goal"
    assert live_goal["status"] == "met"

    restored = goals_client.post("/api/admin/goals/rollback/1")
    assert restored.status_code == 200
    assert restored.json()["published"]["revision"] == 3
    original = goals_client.get("/api/dashboard/goals?kind=authorizer").json()
    original_goal = next(
        item
        for original_school in original["schools"]
        for item in original_school["goals"]
        if item["id"] == goal["id"]
    )
    assert original_goal["title"] != "Updated authorizer goal"


def test_goal_admin_rejects_identity_changes(goals_client: TestClient) -> None:
    draft = goals_client.post("/api/admin/goals/draft").json()["draft"]
    metadata = draft["metadata"]
    metadata["schools"][0]["name"] = "Different organization"

    response = goals_client.put(
        "/api/admin/goals/draft",
        json={"schools": metadata["schools"], "rules": metadata["rules"], "note": ""},
    )

    assert response.status_code == 422
    assert "School identity changed" in response.json()["detail"]


def test_goal_admin_preview_honors_selected_official_grain(goals_client: TestClient) -> None:
    draft = goals_client.post("/api/admin/goals/draft").json()["draft"]
    metadata = draft["metadata"]
    rule = next(item for item in metadata["rules"] if item["goal_id"] == "SOL:micip:3")
    rule["evaluation_grain"] = "portfolio"

    saved = goals_client.put(
        "/api/admin/goals/draft",
        json={"schools": metadata["schools"], "rules": metadata["rules"], "note": "Grain test"},
    )
    preview = goals_client.get("/api/admin/goals/draft/preview/SOL:micip:3/evidence")

    assert saved.status_code == 200
    assert preview.status_code == 200
    payload = preview.json()
    assert payload["status"] == "not_met"
    attendance = next(item for item in payload["components"] if item["id"] == "attendance")
    assert attendance["official_result"]["value"] == 83
    assert attendance["comparisons"]["district"]["value"] == 88
