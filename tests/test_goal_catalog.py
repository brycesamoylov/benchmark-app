"""Generic catalog parser contracts using independently authored fictional configuration."""

from pathlib import Path
from packages.goals import load_goal_catalog, load_goal_rules

ROOT = Path(__file__).resolve().parents[1] / "examples/synthetic/config"


def test_goal_catalog_validates_source_counts_and_stable_ids():
    catalog = load_goal_catalog(ROOT / "goals/catalog.md")
    assert len(catalog.schools) == 4
    assert sum(len(s.authorizer_goals) for s in catalog.schools) == 12
    assert sum(len(s.supporting_targets) for s in catalog.schools) == 3
    assert sum(len(s.micip_goals) for s in catalog.schools) == 12
    assert catalog.by_key["UMB"].micip_goals[3].id == "UMB:micip:4"
    assert catalog.by_key["UMB"].micip_goals[3].title.startswith("Fictional UMB")


def test_goal_catalog_keeps_sections_independent():
    catalog = load_goal_catalog(ROOT / "goals/catalog.md")
    school = catalog.by_key["CIR"]
    assert (
        len(school.authorizer_goals)
        == len(school.supporting_targets)
        == len(school.micip_goals)
        == 2
    )
    assert catalog.by_key["SOL"].supporting_targets == ()
    assert catalog.by_key["LYR"].name == "Synthetic Lyra Secondary"


def test_goal_rules_are_explicit_and_limited_to_strict_four():
    rules = load_goal_rules(ROOT / "goals/rules.json")
    assert {r.goal_id for r in rules.rules} == {
        "CIR:micip:1",
        "UMB:micip:4",
        "SOL:micip:3",
        "LYR:micip:1",
    }
    assert all(r.evaluation_grain == "district" for r in rules.rules)
    assert len(next(r for r in rules.rules if r.goal_id == "SOL:micip:3").components) == 2
