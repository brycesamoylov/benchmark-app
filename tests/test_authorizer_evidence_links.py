"""Synthetic tests for truthful, source-specific authorizer evidence coverage."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from packages.goals.evidence_links import AuthorizerEvidence, measure


def test_reviewed_mstep_history_uses_both_prior_years_and_no_psat():
    linker = object.__new__(AuthorizerEvidence)
    linker.assessments = {}
    org = SimpleNamespace(portfolio_school_id="synthetic")
    for subject in ["ELA", "Math"]:
        for year, value in [("2025-26", 43), ("2024-25", 40), ("2023-24", 40)]:
            linker.assessments[("synthetic", year, "M-STEP", subject, "All Grades")] = {
                "numeric": value,
                "status": "reported",
            }
            linker.assessments[("synthetic", year, "PSAT", subject, "All Grades")] = {
                "numeric": 0,
                "status": "reported",
            }
    config = {"school_year": "2025-26", "target": 3}
    rows, status, reason = linker._state_history_change(org, config)
    assert status == "met"
    assert [r["value"] for r in rows] == [3, 3]
    assert "M-STEP only" in reason
    linker.assessments[("synthetic", "2023-24", "M-STEP", "Math", "All Grades")]["status"] = (
        "suppressed"
    )
    rows, status, _ = linker._state_history_change(org, config)
    assert status == "not_evaluated"
    assert rows[1]["value"] is None
    linker.assessments[("synthetic", "2025-26", "M-STEP", "ELA", "All Grades")]["numeric"] = 42.9
    assert linker._state_history_change(org, config)[1] == "not_met"


def fake_linker(goal, kind, **plan):
    linker = object.__new__(AuthorizerEvidence)
    linker.plans = {
        goal["id"]: {
            "kind": kind,
            "reason": "Synthetic eligibility blocker",
            "wording_sha256": hashlib.sha256(
                (goal["title"] + "\n" + goal["description"]).encode()
            ).hexdigest(),
            **plan,
        }
    }
    linker.assessments = {}
    linker.nwea = []
    linker.legacy = []
    return linker


def test_every_reviewed_catalog_entry_has_a_unique_explicit_link():
    root = Path(__file__).resolve().parents[1]
    config = json.loads(
        (root / "examples/synthetic/config/goals/evidence-links.json").read_text(encoding="utf-8")
    )
    mappings = config["mappings"]
    assert len(mappings) == len({r["goal_id"] for r in mappings})
    assert all(r["reason"] and len(r["wording_sha256"]) == 64 for r in mappings)


def test_suppressed_and_qualified_results_are_not_numbers_or_failures():
    for status in ["suppressed_small_group", "suppressed", "qualified", "unavailable"]:
        result = measure(
            "Synthetic",
            value=75,
            status=status,
            n=20,
            numerator=15,
            denominator=20,
            target=50,
            eligible=True,
        )
        assert result["value"] is None
        assert result["n"] is None
        assert result["numerator"] is None
        assert result["denominator"] is None
        assert result["passed"] is None
    assert (
        measure("Synthetic", value=0, status="reported", target=50, eligible=True)["passed"]
        is False
    )


def test_psat_eight_is_never_substituted_for_missing_nine_or_ten():
    goal = {"id": "Synthetic:authorizer:1", "title": "Synthetic", "description": "Synthetic"}
    linker = fake_linker(
        goal, "college_readiness", assessments=["PSAT", "SAT"], targets={"ELA": 61, "Math": 43}
    )
    org = SimpleNamespace(portfolio_school_id="synthetic", name="Synthetic")
    for assessment, grade in [("PSAT", "8th Grade"), ("SAT", "11th Grade")]:
        for subject in ["ELA", "Math"]:
            linker.assessments[("synthetic", "2024-25", assessment, subject, grade)] = {
                "numeric": 70,
                "status": "reported",
                "source_filename": "synthetic.xlsx",
            }
    link = linker.link(org, goal)
    assert link["status"] is None
    assert link["coverage"] == "partial"
    assert len(link["measures"]) == 6
    assert all(row["value"] is None for row in link["measures"][:4])
    assert all(row["passed"] is True for row in link["measures"][4:])


def test_missing_cohort_does_not_use_all_tested_results():
    goal = {"id": "Synthetic:authorizer:1", "title": "Synthetic", "description": "Synthetic"}
    linker = fake_linker(goal, "nwea_achievement", population="3+ year district cohort")
    org = SimpleNamespace(name="Synthetic", buildings=[])
    linker.nwea = [
        {
            "district_name": "Synthetic",
            "level": "district",
            "school_name": None,
            "population": "All tested students",
            "value": 99,
        }
    ]
    link = linker.link(org, goal)
    assert link["status"] is None
    assert link["coverage"] == "unavailable"
    assert link["measures"][0]["value"] is None


def test_overall_index_uses_buildings_without_averaging():
    goal = {"id": "Synthetic:authorizer:1", "title": "Synthetic", "description": "Synthetic"}
    linker = fake_linker(goal, "confirmed_index", target=50)
    org = SimpleNamespace()
    linker._index_rows = lambda organization, target: [
        measure("Synthetic building A", value=60, status="reported", target=target, eligible=True),
        measure("Synthetic building B", value=70, status="reported", target=target, eligible=True),
    ]
    link = linker.link(org, goal)
    assert link["status"] == "met"
    assert [r["value"] for r in link["measures"]] == [60, 70]
    linker._index_rows = lambda organization, target: [
        measure("Synthetic building A", value=60, status="reported", target=target, eligible=True),
        measure("Synthetic building B", status="suppressed", target=target, eligible=True),
    ]
    assert linker.link(org, goal)["status"] is None


def test_edited_contract_disables_the_old_link():
    goal = {"id": "Synthetic:authorizer:1", "title": "Synthetic", "description": "Synthetic"}
    linker = fake_linker(goal, "missing")
    link = linker.link(SimpleNamespace(), {**goal, "description": "Different contract"})
    assert link["status"] is None
    assert link["coverage"] == "needs_review"


@pytest.mark.parametrize(
    "season,prefix", [("Spring", "falltospring_"), ("Winter", "falltowinter_")]
)
def test_growth_margin_is_context_until_explicitly_approved(season, prefix):
    goal = {"id": "Synthetic:authorizer:1", "title": "Synthetic", "description": "Synthetic"}
    linker = fake_linker(goal, "nwea_growth", population="All tested students")
    org = SimpleNamespace(name="Synthetic", buildings=[])
    linker.nwea = [
        {
            "district_name": "Synthetic",
            "level": "district",
            "school_name": None,
            "population": "All tested students",
            "school_year": "2025-2026",
            "season": season,
            "subject": subject,
            "metric": prefix + "average_growth_margin",
            "status": "available",
            "value": 1.24,
            "n": 20,
        }
        for subject in ["Language Arts", "Mathematics"]
    ]
    link = linker.link(org, goal)
    assert link["status"] is None
    assert all(row["passed"] is None for row in link["measures"])
    linker.plans[goal["id"]]["growth_margin_mapping"] = {
        "approved": True,
        "eligibility_confirmed": True,
        "school_year": "2025-2026",
        "season": season,
        "population": "All tested students",
        "subjects": ["Language Arts", "Mathematics"],
    }
    assert linker.link(org, goal)["status"] == "met"
    linker.nwea[1]["value"] = 0
    assert linker.link(org, goal)["status"] == "met"
    linker.nwea[1]["value"] = -0.72
    assert linker.link(org, goal)["status"] == "not_met"
    linker.nwea[1].update(status="suppressed_small_group", value=None, n=None)
    assert linker.link(org, goal)["status"] == "not_evaluated"
    linker.plans[goal["id"]]["growth_margin_mapping"]["population"] = "3+ year district cohort"
    assert linker.link(org, goal)["status"] == "not_evaluated"


@pytest.mark.parametrize("season", ["Fall", "Winter", "Spring"])
def test_achievement_margin_requires_explicit_exact_population_mapping(season):
    goal = {"id": "Synthetic:authorizer:1", "title": "Synthetic", "description": "Synthetic"}
    linker = fake_linker(goal, "nwea_achievement", population="3+ year district cohort")
    org = SimpleNamespace(name="Synthetic", buildings=[])
    linker.nwea = [
        {
            "district_name": "Synthetic",
            "level": "district",
            "school_name": None,
            "population": "3+ year district cohort",
            "school_year": "2025-2026",
            "season": season,
            "subject": subject,
            "metric": "average_contract_achievement_margin",
            "status": "available",
            "value": 2.14,
            "n": 20,
        }
        for subject in ["Language Arts", "Mathematics"]
    ]
    link = linker.link(org, goal)
    assert link["status"] is None
    assert len(link["measures"]) == 2
    assert all(row["passed"] is None for row in link["measures"])
    mapping = {
        "approved": True,
        "eligibility_confirmed": True,
        "school_year": "2025-2026",
        "season": season,
        "population": "3+ year district cohort",
        "subjects": ["Language Arts", "Mathematics"],
    }
    linker.plans[goal["id"]]["achievement_margin_mapping"] = mapping
    assert linker.link(org, goal)["status"] == "met"
    linker.nwea[1]["value"] = 0
    assert linker.link(org, goal)["status"] == "met"
    linker.nwea[1]["value"] = -1.37
    assert linker.link(org, goal)["status"] == "not_met"
    for status in ["no_data", "suppressed_small_group"]:
        linker.nwea[1].update(status=status, value=None, n=None)
        link = linker.link(org, goal)
        assert link["status"] == "not_evaluated"
        assert link["measures"][1]["value"] is None
        assert link["measures"][1]["n"] is None
    linker.nwea[1].update(status="available", value=2.14, n=20)
    mapping["population"] = "All tested students"
    assert linker.link(org, goal)["status"] == "not_evaluated"
    mapping["population"] = "3+ year district cohort"
    mapping["eligibility_confirmed"] = False
    assert linker.link(org, goal)["status"] == "not_evaluated"
