"""Synthetic aggregate evidence never replaces an unverified complete goal rule."""

import hashlib
import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from database.models.nwea_results import NWEACalculatorResult
from packages.goals import nwea_evidence
from packages.nwea_results.schema import logical_key
from packages.nwea_results.service import ensure_schema


def test_exact_binding_scope_and_wording_guard(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'goals.sqlite').as_posix()}")
    ensure_schema(engine)
    goal = {
        "id": "CIR:authorizer:1",
        "title": "Synthetic growth goal",
        "description": "Synthetic reviewed wording",
    }
    digest = hashlib.sha256(f"{goal['title']}\n{goal['description']}".encode()).hexdigest()
    configure_legacy(monkeypatch, digest)
    with Session(engine) as session:
        for building, population, year, value in [
            (None, "All tested students", "2025-2026", 60),
            ("Synthetic building", "All tested students", "2025-2026", 99),
            (None, "3+ year district cohort", "2025-2026", 99),
            (None, "All tested students", "2024-2025", 99),
        ]:
            data = {
                "district_name": "Synthetic Cirrus Elementary",
                "school_name": building,
                "level": "building" if building else "district",
                "population": population,
                "school_year": year,
                "season": "Spring",
                "subject": "Language Arts",
                "metric": "falltospring_percent_meeting_projected_growth",
                "status": "available",
                "value": value,
                "n": 20,
            }
            session.add(
                NWEACalculatorResult(
                    logical_key=logical_key(data),
                    district_name=data["district_name"],
                    school_year=year,
                    season="Spring",
                    data=data,
                )
            )
        session.commit()
        evidence = nwea_evidence.authorizer_nwea_evidence(session, goal)
        assert evidence["school_year"] == "2025-2026"
        assert evidence["components"][0]["result"]["value"] == 60
        assert evidence["components"][1]["result"] is None
        assert evidence["status"] == "not_evaluated"
        assert evidence["components"][0]["passed"] is True
        assert evidence["components"][1]["passed"] is None
        assert "Synthetic selected" in evidence["note"]
        assert (
            nwea_evidence.authorizer_nwea_evidence(
                session, {**goal, "description": "Changed target"}
            )
            is None
        )
        assert (
            nwea_evidence.authorizer_nwea_evidence(session, {**goal, "id": "OTHER:authorizer:5"})
            is None
        )
    engine.dispose()


@pytest.mark.parametrize(
    "ela,math,math_status,expected",
    [
        (50, 50, "available", "met"),
        (60, 40, "available", "not_met"),
        (40, 60, "available", "not_met"),
        (0, 0, "available", "not_met"),
        (60, None, "suppressed_small_group", "not_evaluated"),
        (60, None, "no_data", "not_evaluated"),
    ],
)
def test_both_subjects_required_without_inventing_missing_values(
    tmp_path, monkeypatch, ela, math, math_status, expected
):
    engine = create_engine(f"sqlite:///{(tmp_path / 'evaluation.sqlite').as_posix()}")
    ensure_schema(engine)
    goal = {"id": "CIR:authorizer:1", "title": "Synthetic", "description": "Synthetic"}
    configure_legacy(monkeypatch, hashlib.sha256(b"Synthetic\nSynthetic").hexdigest())
    with Session(engine) as session:
        for subject, value, status in [
            ("Language Arts", ela, "available"),
            ("Mathematics", math, math_status),
        ]:
            data = {
                "district_name": "Synthetic Cirrus Elementary",
                "school_name": None,
                "level": "district",
                "population": "All tested students",
                "school_year": "2025-2026",
                "season": "Spring",
                "subject": subject,
                "metric": "falltospring_percent_meeting_projected_growth",
                "status": status,
                "value": value,
                "n": 20 if status == "available" else None,
            }
            session.add(
                NWEACalculatorResult(
                    logical_key=logical_key(data),
                    district_name=data["district_name"],
                    school_year="2025-2026",
                    season="Spring",
                    data=data,
                )
            )
        session.commit()
        evidence = nwea_evidence.authorizer_nwea_evidence(session, goal)
        assert evidence["status"] == expected
        if ela == 60 and math == 40:
            assert "Language Arts: meets target" in evidence["subject_summary"]
            assert "Mathematics: does not meet target" in evidence["subject_summary"]
        if math is None:
            assert evidence["components"][1]["passed"] is None
    engine.dispose()


def test_existing_goal_database_without_nwea_table_is_unchanged(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'empty.sqlite').as_posix()}")
    goal = {"id": "CIR:authorizer:1", "title": "Synthetic", "description": "Synthetic"}
    configure_legacy(monkeypatch, hashlib.sha256(b"Synthetic\nSynthetic").hexdigest())
    with Session(engine) as session:
        assert nwea_evidence.authorizer_nwea_evidence(session, goal) is None
    engine.dispose()


def configure_legacy(monkeypatch, digest):
    from packages.configuration import load_organization

    config = load_organization().model_copy(deep=True)
    config.legacy_nwea["wording_sha256"] = digest
    monkeypatch.setattr(nwea_evidence, "load_organization", lambda: config)
