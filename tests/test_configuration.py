"""External paths, safe missing configuration, and disposable first-run behavior."""

import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from apps.api.main import create_app
from apps.api.core.config import get_settings
from packages.configuration import (
    get_runtime_paths,
    resource_path,
    load_organization,
    load_evidence_links,
    ConfigurationUnavailable,
)
from packages.configuration.initialization import initialize_database
from packages.configuration.runtime import settings_file
from packages.development.synthetic import configuration_scope


def test_explicit_resource_path_precedes_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("BENCHMARK_GOAL_CATALOG_PATH", str(tmp_path / "ignored.md"))
    explicit = tmp_path / "chosen.md"
    assert resource_path("catalog", explicit) == explicit


def test_environment_precedes_external_settings_file(monkeypatch, tmp_path):
    config = tmp_path / "configuration"
    config.mkdir()
    (config / "settings.env").write_text(
        "BENCHMARK_DATA_DIR=file-data\nDASHBOARD_DATABASE_PATH=file.sqlite\n"
    )
    monkeypatch.setenv("BENCHMARK_CONFIG_DIR", str(config))
    monkeypatch.setenv("BENCHMARK_DATA_DIR", str(tmp_path / "environment-data"))
    monkeypatch.setenv("DASHBOARD_DATABASE_PATH", str(tmp_path / "environment.sqlite"))
    get_settings.cache_clear()
    assert get_runtime_paths().data == tmp_path / "environment-data"
    assert get_settings().dashboard_database_path == tmp_path / "environment.sqlite"


def test_settings_file_and_defaults_are_launch_directory_independent(monkeypatch, tmp_path):
    config = tmp_path / "configuration"
    config.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (config / "settings.env").write_text(
        "BENCHMARK_DATA_DIR=local-data\nDASHBOARD_DATABASE_PATH=selected.sqlite\n"
    )
    monkeypatch.setenv("BENCHMARK_CONFIG_DIR", str(config))
    monkeypatch.delenv("BENCHMARK_DATA_DIR")
    monkeypatch.delenv("DASHBOARD_DATABASE_PATH", raising=False)
    monkeypatch.chdir(elsewhere)
    get_settings.cache_clear()
    assert settings_file() == config / "settings.env"
    assert get_runtime_paths().data == config / "local-data"
    assert get_settings().dashboard_database_path == config / "selected.sqlite"
    assert get_settings().dashboard_static_path.is_absolute()


def test_xdg_defaults_and_explicit_directory_precedence(monkeypatch, tmp_path):
    for key in list(__import__("os").environ):
        if key.startswith("BENCHMARK_"):
            monkeypatch.delenv(key, raising=False)
    for kind, folder in [
        ("CONFIG", "cfg"),
        ("DATA", "data"),
        ("STATE", "state"),
        ("CACHE", "cache"),
    ]:
        monkeypatch.setenv("XDG_" + kind + "_HOME", str(tmp_path / folder))
    paths = get_runtime_paths()
    assert paths.config == tmp_path / "cfg/benchmark"
    assert paths.database == tmp_path / "data/benchmark/data/benchmark.sqlite"
    assert paths.logs == tmp_path / "state/benchmark/logs"
    assert paths.cache == tmp_path / "cache/benchmark"
    assert get_runtime_paths(data=tmp_path / "explicit").data == tmp_path / "explicit"


def test_missing_and_invalid_configuration_does_not_use_source_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("BENCHMARK_CONFIG_DIR", str(tmp_path / "absent"))
    assert load_evidence_links().mappings == []
    assert load_organization().aliases == {}
    with pytest.raises(ConfigurationUnavailable):
        load_organization(required=True)
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"private": "SYNTHETIC_SECRET_MARKER"}')
    with pytest.raises(ConfigurationUnavailable) as error:
        load_organization(invalid, required=True)
    assert "SYNTHETIC_SECRET_MARKER" not in str(error.value)


def test_new_empty_database_and_unconfigured_goals_are_safe(monkeypatch, tmp_path):
    monkeypatch.setenv("BENCHMARK_CONFIG_DIR", str(tmp_path / "absent"))
    db = initialize_database(tmp_path / "empty.sqlite")
    with TestClient(
        create_app(dashboard_database_path=db, dashboard_static_path=tmp_path / "none")
    ) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/nwea-results/context").status_code == 200
        assert client.get("/api/dashboard/context").status_code == 200
        assert client.get("/api/dashboard/goals?kind=authorizer").status_code == 503
        coverage = client.get("/api/review/coverage")
        assert coverage.status_code == 200
        assert any(
            r["source"] == "Authorizer Goals" and r["status"] == "missing_import"
            for r in coverage.json()["rows"]
        )
    assert "assessment_results" in inspect(create_engine(f"sqlite:///{db}")).get_table_names()


def test_initializer_refuses_existing_database_before_any_write(tmp_path):
    db = tmp_path / "existing.sqlite"
    db.write_bytes(b"preserve these exact bytes")
    with pytest.raises(FileExistsError):
        initialize_database(db)
    assert db.read_bytes() == b"preserve these exact bytes"


def test_external_catalog_creates_stored_revision_and_keeps_goal_ids(tmp_path):
    fixture = Path(__file__).resolve().parents[1] / "examples/synthetic/config"
    db = initialize_database(
        tmp_path / "new.sqlite",
        portfolio=fixture / "portfolio.csv",
        catalog=fixture / "goals/catalog.md",
        rules=fixture / "goals/rules.json",
    )
    with TestClient(
        create_app(dashboard_database_path=db, dashboard_static_path=tmp_path / "none")
    ) as client:
        response = client.get("/api/admin/goals")
        assert response.status_code == 200
        assert response.json()["published"]["revision"] == 1
        assert any(
            r["goal_id"] == "SOL:micip:3" for r in response.json()["published"]["metadata"]["rules"]
        )


def test_synthetic_scope_overrides_operational_environment_and_restores_it(monkeypatch, tmp_path):
    monkeypatch.setenv("BENCHMARK_ORGANIZATION_PATH", str(tmp_path / "unrelated-private.json"))
    with configuration_scope(
        tmp_path / "fictional-config",
        tmp_path / "fictional-data",
        tmp_path / "fictional-state",
        tmp_path / "fictional-cache",
    ):
        assert resource_path("organization") == tmp_path / "fictional-config/organization.json"
        assert (
            get_settings().dashboard_database_path
            == tmp_path / "fictional-data/data/benchmark.sqlite"
        )
    assert __import__("os").environ["BENCHMARK_ORGANIZATION_PATH"] == str(
        tmp_path / "unrelated-private.json"
    )


def test_catalog_count_expectations_are_external_not_fixed():
    from packages.goals import load_goal_catalog

    fixture = Path(__file__).resolve().parents[1] / "examples/synthetic/config/goals/catalog.md"
    with pytest.raises(ValueError, match="count expectations"):
        load_goal_catalog(fixture, expected_counts={"schools": 999})
    assert len(load_goal_catalog(fixture, expected_counts={"schools": 4}).schools) == 4


def test_evidence_file_rejects_duplicate_ids_and_hides_payload(tmp_path):
    path = tmp_path / "bad.json"
    row = {
        "goal_id": "fictional:1",
        "kind": "missing",
        "reason": "synthetic",
        "wording_sha256": "a" * 64,
    }
    path.write_text(json.dumps({"mappings": [row, row]}))
    assert load_evidence_links(path).mappings == []
    with pytest.raises(ConfigurationUnavailable):
        load_evidence_links(path, required=True)
