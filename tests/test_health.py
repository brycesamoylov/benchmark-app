from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.main import create_app


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_built_dashboard_can_be_served_by_fastapi(tmp_path: Path) -> None:
    static = tmp_path / "out"
    static.mkdir()
    (static / "index.html").write_text("<h1>Benchmark dashboard</h1>", encoding="utf-8")

    with TestClient(
        create_app(
            dashboard_database_path=tmp_path / "missing.sqlite",
            dashboard_static_path=static,
        )
    ) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "Benchmark dashboard" in response.text
