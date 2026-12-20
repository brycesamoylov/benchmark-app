"""Explicit aggregate evidence bindings; never infer a complete goal evaluation."""

import hashlib

from sqlalchemy import inspect, select

from database.models.nwea_results import NWEACalculatorResult

from packages.configuration import load_organization


def authorizer_nwea_evidence(session, source_goal):
    config = load_organization().legacy_nwea
    district = config.get("bindings", {}).get(str(source_goal["id"]))
    wording = f"{source_goal['title']}\n{source_goal['description']}"
    if district is None or hashlib.sha256(wording.encode()).hexdigest() != config.get(
        "wording_sha256"
    ):
        return None
    if not inspect(session.get_bind()).has_table(NWEACalculatorResult.__tablename__):
        return None
    rows = session.scalars(
        select(NWEACalculatorResult).where(
            NWEACalculatorResult.district_name == district,
            NWEACalculatorResult.school_year == config["school_year"],
            NWEACalculatorResult.season == config["season"],
        )
    ).all()
    selected = {
        (row.data["subject"], row.data["metric"]): row.data
        for row in rows
        if row.data["level"] == "district"
        and row.data["school_name"] is None
        and row.data["population"] == config["population"]
    }
    if not selected:
        return None
    components = [
        {
            "metric": metric,
            "label": label,
            "target": target,
            "format": format,
            "subject": subject,
            "result": selected.get((subject, metric)),
        }
        for metric, label, target, format in config["components"]
        for subject in config["subjects"]
    ]
    for component in components:
        result = component["result"]
        component["passed"] = (
            result["value"] >= component["target"]
            if result and result["status"] == "available" and result["value"] is not None
            else None
        )
    # User-confirmed policy: use this one target, requiring both subjects.
    # Missing/suppressed evidence never becomes zero or a failed subject.
    if any(item["passed"] is None for item in components):
        status = "not_evaluated"
    else:
        status = "met" if all(item["passed"] for item in components) else "not_met"
    subject_summary = "; ".join(
        f"{item['subject']}: "
        + (
            "meets target"
            if item["passed"] is True
            else "does not meet target"
            if item["passed"] is False
            else "unavailable or suppressed"
        )
        for item in components
    )
    return {
        "district": district,
        "school_year": config["school_year"],
        "season": config["season"],
        "population": config["population"],
        "status": status,
        "subject_summary": subject_summary,
        "note": config["note_template"].format(subject_summary=subject_summary),
        "components": components,
    }
