import os
from pathlib import Path

# Set synthetic paths before API modules are imported; no user config fallback.
SYNTHETIC_CONFIG = Path(__file__).resolve().parents[1] / "examples/synthetic/config"
os.environ["BENCHMARK_CONFIG_DIR"] = str(SYNTHETIC_CONFIG)
# A test process must explicitly select a disposable DB via DASHBOARD_DATABASE_PATH.
if "DASHBOARD_DATABASE_PATH" not in os.environ:
    os.environ["DASHBOARD_DATABASE_PATH"] = str(
        Path(os.environ.get("TMPDIR", "/tmp")) / "benchmark-pytest-no-database.sqlite"
    )
import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture(autouse=True)
def isolate_configuration(monkeypatch, tmp_path):
    for key in (
        "BENCHMARK_SETTINGS_FILE",
        "BENCHMARK_ORGANIZATION_PATH",
        "BENCHMARK_EVIDENCE_LINKS_PATH",
        "BENCHMARK_GOAL_CATALOG_PATH",
        "BENCHMARK_GOAL_RULES_PATH",
        "BENCHMARK_PORTFOLIO_PATH",
        "BENCHMARK_ACCESS_MODE",
        "BENCHMARK_IAP_AUDIENCE",
        "BENCHMARK_PUBLIC_ORIGIN",
        "BENCHMARK_ADMIN_SUBJECTS",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("BENCHMARK_CONFIG_DIR", str(SYNTHETIC_CONFIG))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SETUP_ALLOW_OPERATIONAL", "false")
    for suffix in ("DATA", "STATE", "CACHE"):
        monkeypatch.setenv("BENCHMARK_" + suffix + "_DIR", str(tmp_path / suffix.lower()))
    from apps.api.core.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
