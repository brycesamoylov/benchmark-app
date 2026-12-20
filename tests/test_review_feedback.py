"""Synthetic reviewer comparisons and official update flows."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from database.models import StudentGroup, SchoolIndexImport, DatasetVersion
from packages.reviewer.feedback import grades_served
from packages.school_index import updates
from tests.test_school_index import environment, workbook_bytes, apply
from tests.test_goals_api import goals_client

URL = "https://www.michigan.gov/mde/-/media/Project/Websites/mde/OEAA/Accountability/Index/202425_School_Index_Results.xlsx"
HTML = f'<a href="{URL}"><span>2024-25 School Index Results File</span></a>'.encode()


def source(monkeypatch, content=None):
    workbook = content if content is not None else workbook_bytes()
    monkeypatch.setattr(
        updates, "fetch", lambda url, limit: HTML if url == updates.SOURCE_PAGE else workbook
    )


def test_grades_normalize_kindergarten_without_guessing():
    assert grades_served("DevK,KG,KG-Part,1,8,9,12,unknown") == [0, 1, 8, 9, 12]
    assert grades_served(None) == []


def test_mixed_grade_groups_and_building_scores(environment):
    client, engine, _ = environment
    apply(
        client,
        workbook_bytes(
            {
                0: {"ActualGradeListSearchable": "KG,1,2,3,8"},
                1: {"ActualGradeListSearchable": "9,10,11,12"},
            }
        ),
    )
    with Session(engine) as s:
        s.add(StudentGroup(code="all_students", name="All Students", category="all"))
        s.commit()
    ctx = client.get("/api/review/context").json()
    assert ctx["schools"][0]["groups"] == ["all", "k8", "high"]
    assert ctx["schools"][0]["grade_source_year"] == "2024-25"
    for group in ("k8", "high"):
        r = client.get("/api/review/comparison", params={"group": group, "year": "2099-00"})
        assert r.status_code == 200
        data = r.json()
        assert len(data["rows"]) == 1
        assert len(data["buildings"]) == 2
        assert [b["values"]["overall_index"] for b in data["buildings"]] == [0, 100]
        assert data["rows"][0]["result"]["value"] is None
        assert data["rows"][0]["result"]["status"] == "missing_import"
        assert data["selection"]["year"] == "2099-00"


def test_official_updates_require_preview_and_preserve_other_years(environment, monkeypatch):
    client, engine, _ = environment
    source(monkeypatch)
    assert (
        client.post("/api/school-index/admin/updates/check").json()["files"][0]["school_year"]
        == "2024-25"
    )
    preview = client.post(
        "/api/school-index/admin/updates/preview", json={"source_url": URL}
    ).json()
    assert preview["update_type"] == "new"
    assert client.get("/api/school-index/context").json()["history"] == []
    payload = {"source_url": URL, "checksum": preview["checksum"]}
    assert client.post("/api/school-index/admin/updates/apply", json=payload).status_code == 200
    assert client.get("/api/school-index/context").json()["history"][0]["source_url"] == URL
    assert (
        client.post("/api/school-index/admin/updates/preview", json={"source_url": URL}).json()[
            "update_type"
        ]
        == "already_imported"
    )
    source(monkeypatch, workbook_bytes({0: {"OverallIndex": 25}}))
    assert client.post("/api/school-index/admin/updates/apply", json=payload).status_code == 422
    revised = client.post(
        "/api/school-index/admin/updates/preview", json={"source_url": URL}
    ).json()
    assert revised["update_type"] == "revised"
    assert (
        client.post(
            "/api/school-index/admin/updates/apply",
            json={"source_url": URL, "checksum": revised["checksum"]},
        ).status_code
        == 200
    )
    apply(client, workbook_bytes({i: {"SchoolYear": "2023-2024"} for i in range(3)}))
    assert set(client.get("/api/school-index/context").json()["years"]) == {"2023-24", "2024-25"}
    with Session(engine) as s:
        assert len(list(s.scalars(select(SchoolIndexImport)))) == 3


def test_update_failure_and_untrusted_urls_do_not_import(environment, monkeypatch):
    client, _, _ = environment
    source(monkeypatch)
    for url in ("http://localhost/index.xlsx", "https://example.org/index.xlsx", URL + "evil"):
        assert (
            client.post(
                "/api/school-index/admin/updates/preview", json={"source_url": url}
            ).status_code
            == 422
        )
    monkeypatch.setattr(
        updates,
        "fetch",
        lambda *args: (_ for _ in ()).throw(ValueError("Offline; use manual upload")),
    )
    assert client.post("/api/school-index/admin/updates/check").status_code == 422
    assert client.get("/api/school-index/context").json()["history"] == []


def test_context_headings_excluded_without_changing_other_goals(goals_client, monkeypatch):
    from packages.goals.evidence_links import AuthorizerEvidence

    before = goals_client.get("/api/dashboard/goals?kind=authorizer").json()
    original = AuthorizerEvidence.link

    def link(self, org, goal):
        if goal["id"] == "CIR:authorizer:1":
            return {
                "coverage": "context",
                "reason": "Contract context",
                "measures": [],
                "status": None,
            }
        return original(self, org, goal)

    monkeypatch.setattr(AuthorizerEvidence, "link", link)
    after = goals_client.get("/api/dashboard/goals?kind=authorizer").json()
    assert after["summary"]["goals"] == before["summary"]["goals"] - 1
    assert after["summary"]["context_headings"] == before["summary"].get("context_headings", 0) + 1
    context = [g for s in after["schools"] for g in s["context_headings"]]
    assert context[0]["description"] == next(
        g["description"]
        for s in before["schools"]
        for g in s["goals"]
        if g["id"] == "CIR:authorizer:1"
    )


def test_coverage_report_distinguishes_missing_source_and_populations(goals_client):
    response = goals_client.get("/api/review/coverage")
    assert response.status_code == 200
    data = response.json()
    assert any(r["source"] == "Authorizer Goals" for r in data["rows"])
    report = goals_client.get("/api/review/coverage/report")
    assert report.status_code == 200
    assert "Neither means zero" in report.text
    assert "explicitly selected local workspace" in report.text


def test_unsupported_legacy_links_are_skipped(monkeypatch):
    monkeypatch.setattr(
        updates,
        "fetch",
        lambda *args: (
            HTML
            + b'<a href="https://www.michigan.gov/old.xls">2018-19 School Index Results File</a>'
        ),
    )
    assert [f["school_year"] for f in updates.discover()] == ["2024-25"]


@pytest.mark.parametrize(
    "status,numeric,display,expected",
    [
        ("qualified", 5, "<5%", "<5%"),
        ("suppressed", 0, "*", "Suppressed"),
        ("unavailable", 0, "--", "Unavailable in source"),
        ("reported", 0, "0", "0.0%"),
    ],
)
def test_comparison_preserves_bounds_suppression_and_real_zero(
    environment, monkeypatch, status, numeric, display, expected
):
    from packages.reviewer import feedback

    client, engine, _ = environment
    apply(client, workbook_bytes())
    with Session(engine) as session:
        session.add(StudentGroup(code="all_students", name="All Students", category="all"))
        session.commit()
    school = client.get("/api/review/context").json()["schools"][0]
    facts = {
        (school["portfolio_id"], "2024-25", "M-STEP", "ELA", "All Grades"): {
            "status": status,
            "numeric": numeric,
            "display": display,
            "source_filename": "synthetic.xlsx",
        }
    }
    monkeypatch.setattr(feedback, "_resolved_facts", lambda session: facts)
    result = client.get("/api/review/comparison?year=2024-25").json()["rows"][0]["result"]
    assert result["display"] == expected
    assert result["value"] == (0 if status == "reported" else None)


def test_selected_grade_applicability_uses_official_grades(environment):
    client, engine, _ = environment
    apply(client, workbook_bytes({i: {"ActualGradeListSearchable": "KG,1,2,3"} for i in range(3)}))
    with Session(engine) as session:
        session.add(StudentGroup(code="all_students", name="All Students", category="all"))
        session.commit()
    result = client.get("/api/review/comparison?year=2099-00&grade=8th%20Grade").json()["rows"][0][
        "result"
    ]
    assert result["status"] == "not_applicable"
    assert result["value"] is None
