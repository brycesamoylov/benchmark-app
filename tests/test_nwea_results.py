"""Synthetic-only integration tests for calculator import boundaries."""

import copy
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from apps.api.main import create_app
from apps.api.nwea_results import MAX_BYTES
from database.models.nwea_results import NWEACalculatorResult
from packages.nwea_results.schema import KEY_FIELDS


@pytest.mark.parametrize('season', ['Fall', 'Winter', 'Spring'])
@pytest.mark.parametrize('metric', ['percent_meeting_nwea_2025_achievement_norm', 'percent_meeting_nwea_2025_language_usage_norm'])
def test_nwea_2025_achievement_norms_accepted_for_all_windows(season, metric):
    from packages.nwea_results.schema import Result
    row = result(season=season, metric=metric, value=50.0, numerator=10, denominator=20,
                 target_source='nwea_2025_student_norms')
    assert Result.model_validate(row).metric == metric


def result(
    district="Synthetic North",
    school=None,
    metric="average_test_percentile",
    value=48.0,
    population="3+ year district cohort",
    season="Spring",
    year="2025-2026",
    **changes,
):
    return {
        "district_name": district,
        "school_name": school,
        "level": "building" if school else "district",
        "term": f"{season} {year}",
        "school_year": year,
        "season": season,
        "subject": "Language Arts",
        "metric": metric,
        "value": value,
        "n": 20,
        "numerator": None,
        "denominator": None,
        "population": population,
        "target_source": None,
        "notes": None,
        "status": "available",
        "suppressed_below_n": None,
        **changes,
    }


def export(rows, kind="full", districts=None, season="Spring", year="2025-2026"):
    return {
        "schema_version": "1.1",
        "source": "Synthetic local calculator",
        "export_type": kind,
        "term": f"{season} {year}",
        "school_year": year,
        "season": season,
        "affected_districts": districts
        if districts is not None
        else sorted({row["district_name"] for row in rows}),
        "privacy": {
            "contains_student_level_records": False,
            "small_group_suppression_enabled": True,
            "minimum_n": 10,
        },
        "results": rows,
    }


@pytest.fixture
def environment(tmp_path):
    database = tmp_path / "aggregate.sqlite"
    create_engine(f"sqlite+pysqlite:///{database.as_posix()}").dispose()
    database.touch()
    with TestClient(
        create_app(
            dashboard_database_path=database,
            dashboard_static_path=tmp_path / "no-static",
            local_admin_enabled=True,
        )
    ) as client:
        yield client, database


def import_export(client, payload):
    response = client.post("/api/nwea-results/preview", json=payload)
    assert response.status_code == 200, response.status_code
    token = response.json()["confirmation_token"]
    response = client.post(
        "/api/nwea-results/import",
        params={"filename": "synthetic.json", "confirmation_token": token},
        json=payload,
    )
    assert response.status_code == 200, response.status_code
    return response.json()


def test_updated_calculator_populations_remain_distinct_and_compare_same_grades(environment):
    client, database = environment
    populations = ['All tested students | grades 2-8','3+ year district cohort | grades 2-8',
                   '1+ year matched district cohort | grades 2-8','2YC earlier-Fall matched district cohort',
                   'Current-year Fall matched district cohort | grades K-8']
    rows=[result(population=p,metric='percent_meeting_contract_rit_target',value=50,
                 numerator=10,denominator=20,target_source='charter_contract',
                 notes='Calculator version 2026-10-local-v2.') for p in populations]
    rows += [result(population='All tested students',value=99),result(population='3+ year district cohort',value=99)]
    import_export(client,export(rows))
    response=client.get('/api/nwea-results/dashboard',params=dict(district='Synthetic North',building='',
        school_year='2025-2026',season='Spring',population=populations[1],subject='Language Arts'))
    assert response.status_code==200
    assert [r['population'] for r in response.json()['comparison']]==populations[:2]
    assert response.json()['metrics']['percent_meeting_contract_rit_target']['value']==50
    import_export(client,export([result(district='Synthetic Other')],kind='incremental'))
    with Session(create_engine(f'sqlite:///{database.as_posix()}')) as session:
        stored=session.scalars(select(NWEACalculatorResult).where(NWEACalculatorResult.district_name=='Synthetic North')).all()
        assert len(stored)==7


def stored(database):
    engine = create_engine(f"sqlite+pysqlite:///{database.as_posix()}")
    with Session(engine) as session:
        rows = [row.data for row in session.scalars(select(NWEACalculatorResult)).all()]
    engine.dispose()
    return rows


def test_performance_uses_exact_district_population_window_and_preserves_status(environment):
    client, database = environment
    import_export(client, export([
        result(value=0, population="All tested students"),
        result(value=91, school="Synthetic Building", population="All tested students"),
        result(value=48),
        result("Synthetic South", value=None, status="suppressed_small_group", n=None, suppressed_below_n=10),
    ]))
    params = dict(school_year="2025-2026", season="Spring", subject="Language Arts", population="All tested students")
    response = client.get("/api/nwea-results/performance", params=params)
    assert response.status_code == 200
    rows = {row["district"]: row["metrics"] for row in response.json()["rows"]}
    assert rows["Synthetic North"]["average_test_percentile"]["value"] == 0
    assert rows["Synthetic South"] == {}  # No cohort fallback.
    params["population"] = "3+ year district cohort"
    rows = client.get("/api/nwea-results/performance", params=params).json()["rows"]
    assert rows[1]["metrics"]["average_test_percentile"]["status"] == "suppressed_small_group"
    params["season"] = "Winter"
    assert all(not row["metrics"] for row in client.get("/api/nwea-results/performance", params=params).json()["rows"])
    assert len(stored(database)) == 4


def test_remove_full_preserves_other_windows_and_allows_corrected_import(environment):
    client, database = environment
    import_export(client, export([result(), result("Synthetic South")]))
    batch = client.get("/api/nwea-results/context").json()["history"][0]
    import_export(client, export([result(season="Fall")], season="Fall"))
    response = client.delete(f"/api/nwea-results/imports/{batch['id']}")
    assert response.status_code == 200
    assert response.json()["removed_records"] == 2
    assert [row["season"] for row in stored(database)] == ["Fall"]
    import_export(client, export([result(value=65)]))
    assert len(stored(database)) == 2
    assert any(row["value"] == 65 for row in stored(database))
    assert client.delete(f"/api/nwea-results/imports/{batch['id']}").status_code == 404


def test_remove_incremental_preserves_neighbors_and_blocks_older_overlap(environment):
    client, database = environment
    import_export(client, export([result(), result("Synthetic South")]))
    older = client.get("/api/nwea-results/context").json()["history"][0]
    import_export(client, export([result(value=60)], "incremental"))
    history = client.get("/api/nwea-results/context").json()["history"]
    assert history[0]["can_remove"] is True
    assert next(row for row in history if row["id"] == older["id"])["can_remove"] is False
    assert client.delete(f"/api/nwea-results/imports/{older['id']}").status_code == 409
    assert len(stored(database)) == 2
    assert client.delete(f"/api/nwea-results/imports/{history[0]['id']}").status_code == 200
    assert [row["district_name"] for row in stored(database)] == ["Synthetic South"]


def test_remove_requires_admin(environment, tmp_path):
    client, database = environment
    import_export(client, export([result()]))
    batch = client.get("/api/nwea-results/context").json()["history"][0]
    with TestClient(create_app(dashboard_database_path=database, dashboard_static_path=tmp_path / "none", local_admin_enabled=False)) as viewer:
        assert viewer.delete(f"/api/nwea-results/imports/{batch['id']}").status_code == 403
    assert len(stored(database)) == 1


def test_optional_legacy_instructions_cannot_override_export_type_or_identity(environment):
    client, database = environment
    import_export(client, export([result(), result("Synthetic South")]))
    payload = export([result(value=52.0)], "incremental")
    payload["import_instructions"] = {
        "mode": "replace_testing_window",
        "unique_result_key": ["metric"],
    }
    import_export(client, payload)
    assert len(stored(database)) == 2
    assert any(row["district_name"] == "Synthetic South" for row in stored(database))
    payload["export_type"] = "full"
    payload["import_instructions"] = {
        "mode": "upsert_affected_districts",
        "unique_result_key": KEY_FIELDS,
    }
    import_export(client, payload)
    assert len(stored(database)) == 1


def test_full_replaces_only_matching_window_and_persists(environment, tmp_path):
    client, database = environment
    import_export(client, export([result(), result("Synthetic South")]))
    import_export(client, export([result(season="Fall")], season="Fall"))
    import_export(client, export([result(year="2024-2025")], year="2024-2025"))
    import_export(client, export([result(value=0.0)]))
    rows = stored(database)
    assert len(rows) == 3
    assert not any(row["district_name"] == "Synthetic South" for row in rows)
    assert (
        next(
            row for row in rows if row["season"] == "Spring" and row["school_year"] == "2025-2026"
        )["value"]
        == 0.0
    )
    # A new app instance sees the same accepted data/history.
    with TestClient(
        create_app(dashboard_database_path=database, dashboard_static_path=tmp_path / "none")
    ) as fresh:
        context = fresh.get("/api/nwea-results/context").json()
        assert len(context["history"]) == 4
        assert context["history"][0]["imported_at"].endswith("+00:00")
        assert context["years"] == ["2025-2026", "2024-2025"]


def test_incremental_replaces_stale_building_preserves_other_districts_and_windows(environment):
    client, database = environment
    import_export(
        client,
        export([result(), result(school="Old Building"), result("Synthetic South", value=61.0)]),
    )
    import_export(client, export([result(season="Winter", value=57.0)], season="Winter"))
    import_export(
        client,
        export([result(value=49.0), result(school="New Building", value=55.0)], "incremental"),
    )
    rows = stored(database)
    assert len(rows) == 4
    assert not any(row["school_name"] == "Old Building" for row in rows)
    assert any(row["school_name"] == "New Building" for row in rows)
    assert next(row for row in rows if row["district_name"] == "Synthetic South")["value"] == 61.0
    assert next(row for row in rows if row["season"] == "Winter")["value"] == 57.0
    import_export(client, export([result("Synthetic East")], "incremental"))
    assert len(stored(database)) == 5
    # An empty affected-district snapshot removes its stale records, not neighbors.
    import_export(client, export([], "incremental", districts=["Synthetic North"]))
    assert len(stored(database)) == 3
    assert any(
        row["district_name"] == "Synthetic North" and row["season"] == "Winter"
        for row in stored(database)
    )


@pytest.mark.parametrize(
    "field",
    [
        "StudentID",
        "student_id",
        "StateID",
        "StudentFirstName",
        "StudentLastName",
        "student_name",
        "StudentDateOfBirth",
        "dob",
        "email",
        "individual_scores",
    ],
)
def test_private_fields_at_any_depth_rejected_without_echo_or_writes(environment, field):
    client, database = environment
    payload = export([result()])
    payload["unexpected"] = [{"nested": {field: "SENSITIVE_SYNTHETIC_MARKER"}}]
    for route in ("preview", "import?confirmation_token=unused"):
        response = client.post(f"/api/nwea-results/{route}", json=payload)
        assert response.status_code == 422
        assert "student-level or personal fields detected" in response.json()["detail"]
        assert "SENSITIVE_SYNTHETIC_MARKER" not in response.text
    client.get("/api/nwea-results/context")
    assert not stored(database)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda p: p.update(schema_version="1.0"),
        lambda p: p["privacy"].update(contains_student_level_records=True),
        lambda p: p["privacy"].update(contains_student_level_records=0),
        lambda p: p["privacy"].update(small_group_suppression_enabled=False),
        lambda p: p["privacy"].update(minimum_n=1),
        lambda p: p["results"].append(copy.deepcopy(p["results"][0])),
        lambda p: p["results"][0].update(season="Winter"),
        lambda p: p["results"][0].update(level="building"),
        lambda p: p["results"][0].update(status="suppressed_small_group"),
        lambda p: p["results"][0].update(n=9),
        lambda p: p["results"][0].update(status="no_data"),
        lambda p: p["results"][0].update(metric="unknown_metric"),
        lambda p: p["results"][0].update(
            metric="falltowinter_median_conditional_growth_percentile"
        ),
        lambda p: p.update(affected_districts=["Different Synthetic District"]),
    ],
)
def test_invalid_contract_rejected(environment, mutation):
    client, _ = environment
    payload = export([result()])
    mutation(payload)
    assert client.post("/api/nwea-results/preview", json=payload).status_code == 422


def test_suppression_no_data_cohorts_buildings_and_authoritative_district(environment):
    client, _ = environment
    rows = [
        result(value=48.0),
        result(school="One", value=10.0),
        result(school="Two", value=90.0),
        result(population="All tested students", value=64.0),
        result(
            metric="median_test_percentile",
            value=None,
            n=None,
            status="suppressed_small_group",
            suppressed_below_n=10,
        ),
        result(metric="average_rit", value=None, n=None, status="no_data"),
    ]
    import_export(client, export(rows))
    params = {
        "district": "Synthetic North",
        "school_year": "2025-2026",
        "season": "Spring",
        "population": "3+ year district cohort",
        "subject": "Language Arts",
    }
    data = client.get("/api/nwea-results/dashboard", params=params).json()
    assert data["metrics"]["average_test_percentile"]["value"] == 48.0
    assert len(data["breakdown"]) == 2 and len(data["comparison"]) == 2
    assert data["metrics"]["median_test_percentile"]["n"] is None
    assert data["metrics"]["average_rit"]["value"] is None
    params["population"] = "Unavailable cohort"
    assert client.get("/api/nwea-results/dashboard", params=params).json()["metrics"] == {}
    params.update(population="3+ year district cohort", building="One")
    assert (
        client.get("/api/nwea-results/dashboard", params=params).json()["metrics"][
            "average_test_percentile"
        ]["value"]
        == 10.0
    )


def test_repeated_import_no_duplicates_and_preview_conflict(environment):
    client, database = environment
    payload = export([result()])
    import_export(client, payload)
    import_export(client, payload)
    assert len(stored(database)) == 1
    old = client.post("/api/nwea-results/preview", json=payload).json()
    import_export(client, export([result(value=65.0)], "incremental"))
    response = client.post(
        "/api/nwea-results/import",
        params={"confirmation_token": old["confirmation_token"]},
        json=payload,
    )
    assert response.status_code == 409
    assert stored(database)[0]["value"] == 65.0


def test_growth_aliases_historical_order_and_missing_gaps(environment):
    client, _ = environment
    import_export(client, export([result(season="Fall")], season="Fall"))
    import_export(
        client,
        export(
            [
                result(
                    metric="falltowinter_median_conditional_growth_percentile",
                    season="Winter",
                    value=47.5,
                )
            ],
            season="Winter",
        ),
    )
    import_export(
        client,
        export([result(metric="falltospring_median_conditional_growth_percentile", value=48.0)]),
    )
    data = client.get(
        "/api/nwea-results/dashboard",
        params={"district": "Synthetic North", "school_year": "2025-2026"},
    ).json()
    assert [row["label"] for row in data["trend"]] == ["Fall 2025", "Winter 2026", "Spring 2026"]
    assert "median_conditional_growth_percentile" not in data["trend"][0]["metrics"]
    assert data["metrics"]["median_conditional_growth_percentile"]["value"] == 48.0


@pytest.mark.parametrize("season,prefix", [("Spring", "falltospring_"), ("Winter", "falltowinter_")])
def test_growth_margin_imports_signed_values_and_preserves_existing_metrics(environment, season, prefix):
    client, database = environment
    rows = [result(season=season, value=48),
            result(season=season, metric=prefix + "average_growth_margin", value=1.24),
            result(season=season, metric=prefix + "average_growth_margin", value=-0.72, subject="Mathematics"),
            result(season=season, metric=prefix + "average_growth_margin", value=0.0, population="All tested students"),
            result(season=season, metric=prefix + "average_growth_margin", value=2.5, school="Synthetic Building")]
    import_export(client, export(rows, season=season))
    query = {"district": "Synthetic North", "school_year": "2025-2026", "season": season}
    data = client.get('/api/nwea-results/dashboard', params=query).json()
    assert data['metrics']['average_growth_margin']['value'] == 1.24
    assert data['metrics']['average_growth_margin']['n'] == 20
    assert data['metrics']['average_test_percentile']['value'] == 48
    assert client.get('/api/nwea-results/dashboard', params={**query, 'subject': 'Mathematics'}).json()['metrics']['average_growth_margin']['value'] == -0.72
    assert client.get('/api/nwea-results/dashboard', params={**query, 'population': 'All tested students'}).json()['metrics']['average_growth_margin']['value'] == 0
    assert client.get('/api/nwea-results/dashboard', params={**query, 'building': 'Synthetic Building'}).json()['metrics']['average_growth_margin']['value'] == 2.5
    assert len(stored(database)) == 5


@pytest.mark.parametrize("season", ["Fall", "Winter", "Spring"])
def test_contract_achievement_margin_imports_in_every_window(environment, season):
    client, database = environment
    metric = "average_contract_achievement_margin"
    rows = [result(season=season, value=48),
            result(season=season, metric=metric, value=2.14),
            result(season=season, metric=metric, value=-1.37, subject="Mathematics"),
            result(season=season, metric=metric, value=0, population="All tested students"),
            result(season=season, metric=metric, value=1.5, school="Synthetic Building")]
    import_export(client, export(rows, season=season))
    query = {"district": "Synthetic North", "school_year": "2025-2026", "season": season}
    data = client.get('/api/nwea-results/dashboard', params=query).json()
    assert data['metrics'][metric]['value'] == 2.14
    assert data['metrics'][metric]['n'] == 20
    assert data['metrics']['average_test_percentile']['value'] == 48
    for extra, expected in [({'subject': 'Mathematics'}, -1.37),
                            ({'population': 'All tested students'}, 0),
                            ({'building': 'Synthetic Building'}, 1.5)]:
        assert client.get('/api/nwea-results/dashboard', params={**query, **extra}).json()['metrics'][metric]['value'] == expected
    assert len(stored(database)) == 5


@pytest.mark.parametrize("status", ['no_data', 'suppressed_small_group'])
def test_contract_achievement_margin_unavailable_is_not_zero(environment, status):
    client, _ = environment
    metric = 'average_contract_achievement_margin'
    row = result(metric=metric, value=None, n=None, status=status,
                 suppressed_below_n=10 if status == 'suppressed_small_group' else None)
    import_export(client, export([row]))
    data = client.get('/api/nwea-results/dashboard', params={'district': 'Synthetic North', 'school_year': '2025-2026'}).json()
    assert data['metrics'][metric]['value'] is None
    assert data['metrics'][metric]['n'] is None
    assert data['metrics'][metric]['status'] == status


@pytest.mark.parametrize("season,metric", [
    ("Spring", "falltowinter_average_growth_margin"),
    ("Winter", "falltospring_average_growth_margin"),
    ("Fall", "falltospring_average_growth_margin"),
    ("Fall", "falltowinter_average_growth_margin"),
    ("Spring", "average_growth_margin"),
])
def test_growth_margin_rejects_wrong_window_and_unprefixed_metric(environment, season, metric):
    client, database = environment
    import_export(client, export([result(value=65)]))
    response = client.post('/api/nwea-results/preview', json=export([result(season=season, metric=metric)], season=season))
    assert response.status_code == 422
    assert len(stored(database)) == 1
    assert stored(database)[0]['value'] == 65


@pytest.mark.parametrize("status", ['no_data', 'suppressed_small_group'])
def test_growth_margin_unavailable_values_stay_null(environment, status):
    client, _ = environment
    row = result(metric='falltospring_average_growth_margin', value=None, n=None, status=status,
                 suppressed_below_n=10 if status == 'suppressed_small_group' else None)
    import_export(client, export([row]))
    data = client.get('/api/nwea-results/dashboard', params={'district': 'Synthetic North', 'school_year': '2025-2026'}).json()
    assert data['metrics']['average_growth_margin']['value'] is None
    assert data['metrics']['average_growth_margin']['status'] == status


def test_large_aggregate_json_preview_keeps_privacy_and_confirmation(environment):
    client, database = environment
    assert MAX_BYTES == 50 * 1024 * 1024
    # Valid JSON padding exercises the previous 5 MB boundary with a tiny synthetic dataset.
    padding = b' ' * (6 * 1024 * 1024)
    response = client.post('/api/nwea-results/preview', content=json.dumps(export([result()])).encode() + padding)
    assert response.status_code == 200
    assert response.json()['confirmation_token']
    assert stored(database) == []  # Preview never imports automatically.
    payload = export([result()])
    payload['results'][0]['StudentID'] = 'SYNTHETIC_PRIVATE_ID'
    rejected = client.post('/api/nwea-results/preview', content=json.dumps(payload).encode() + padding)
    assert rejected.status_code == 422
    assert 'SYNTHETIC_PRIVATE_ID' not in rejected.text
    assert stored(database) == []


def test_admin_gate_and_raw_json_limits(environment, tmp_path):
    client, database = environment
    with TestClient(
        create_app(
            dashboard_database_path=database,
            dashboard_static_path=tmp_path / "none",
            local_admin_enabled=False,
        )
    ) as viewer:
        assert viewer.get("/api/nwea-results/context").json()["can_manage"] is False
        assert viewer.post("/api/nwea-results/preview", json=export([result()])).status_code == 403
        assert (
            viewer.post(
                "/api/nwea-results/import?confirmation_token=x", json=export([result()])
            ).status_code
            == 403
        )
    assert (
        client.post("/api/nwea-results/preview", content=b"x" * (MAX_BYTES + 1)).status_code
        == 413
    )
    assert (
        client.post(
            "/api/nwea-results/preview", content='{"schema_version":"1.1","schema_version":"1.1"}'
        ).status_code
        == 422
    )
    assert client.post("/api/nwea-results/preview", content="not json").status_code == 422
    payload = export([result(value=float("nan"))])
    assert client.post("/api/nwea-results/preview", content=json.dumps(payload)).status_code == 422
