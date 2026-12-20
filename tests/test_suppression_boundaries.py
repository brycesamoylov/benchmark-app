"""Schema 1.1 boundaries and exclusion of suppressed metrics from output paths."""

import json
import pytest
from fastapi.testclient import TestClient
from apps.api.main import create_app
from packages.configuration.initialization import initialize_database
from packages.development.synthetic import nwea_result, nwea_export
from packages.nwea_results.schema import validate_export


@pytest.mark.parametrize("n", [9, 10, 11])
def test_available_nine_ten_eleven_contract_boundary(n):
    payload = nwea_export([nwea_result("Synthetic Boundary", n=n)])
    if n == 9:
        with pytest.raises(ValueError, match="minimum reporting size"):
            validate_export(json.dumps(payload).encode())
    else:
        assert validate_export(json.dumps(payload).encode()).results[0].n == n


@pytest.mark.parametrize("n", [9, 10, 11])
def test_suppressed_values_and_counts_stay_null_in_api_outputs(tmp_path, n):
    db = initialize_database(tmp_path / "synthetic.sqlite")
    # The local input group may be 9/10/11; exported suppression never discloses n.
    row = nwea_result("Synthetic Boundary", n=n, status="suppressed_small_group")
    with TestClient(
        create_app(dashboard_database_path=db, dashboard_static_path=tmp_path / "none")
    ) as client:
        payload = nwea_export([row])
        preview = client.post("/api/nwea-results/preview", json=payload)
        assert preview.status_code == 200
        response = client.post(
            "/api/nwea-results/import",
            params={"confirmation_token": preview.json()["confirmation_token"]},
            json=payload,
        )
        assert response.status_code == 200
        selection = {
            "district": "Synthetic Boundary",
            "school_year": "2025-2026",
            "season": "Spring",
            "population": "All tested students",
            "subject": "Language Arts",
        }
        dashboard = client.get("/api/nwea-results/dashboard", params=selection)
        assert dashboard.status_code == 200
        metric = dashboard.json()["metrics"]["average_test_percentile"]
        assert all(metric[key] is None for key in ["value", "n", "numerator", "denominator"])
        performance = client.get(
            "/api/nwea-results/performance",
            params={k: v for k, v in selection.items() if k != "district"},
        ).json()
        metric = performance["rows"][0]["metrics"]["average_test_percentile"]
        assert all(metric[key] is None for key in ["value", "n", "numerator", "denominator"])
        coverage = client.get("/api/review/coverage")
        assert coverage.status_code == 200
        assert any(
            r["source"] == "NWEA Results" and r["status"] == "suppressed"
            for r in coverage.json()["rows"]
        )
        assert "47.25" not in coverage.text
