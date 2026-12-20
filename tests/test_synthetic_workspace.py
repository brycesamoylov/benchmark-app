"""The opt-in fictional setup supplies useful data without operational inputs."""

import sqlite3
from fastapi.testclient import TestClient
from apps.api.main import create_app
from packages.development.synthetic import create_synthetic_workspace, configuration_scope


def test_fictional_workspace_has_assessments_enrollment_aliases_and_three_goal_statuses(tmp_path):
    home = create_synthetic_workspace(tmp_path / "fictional")
    database = home / "data/data/benchmark.sqlite"
    with sqlite3.connect(database) as connection:
        assert connection.execute("select count(*) from enrollment").fetchone()[0] > 0
    with configuration_scope(home / "config", home / "data", home / "state", home / "cache"):
        with TestClient(
            create_app(dashboard_database_path=database, dashboard_static_path=tmp_path / "none")
        ) as client:
            context = client.get("/api/dashboard/context").json()
            assert {"M-STEP", "PSAT", "SAT"}.issubset(context["assessment_years"])
            goals = client.get("/api/dashboard/goals?kind=micip").json()
            assert {g["status"] for school in goals["schools"] for g in school["goals"]} == {
                "met",
                "not_met",
                "not_evaluated",
            }
            preview = client.post(
                "/api/nwea/admin/import/preview",
                json={
                    "year": 2025,
                    "season": "spring",
                    "paste": "fictional-cirrus\t53\t64\t48\tfictional-cirrus\t57\t69\t52",
                },
            )
            assert preview.status_code == 200
            assert preview.json()["counts"]["unresolved"] == 0
