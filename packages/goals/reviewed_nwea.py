"""Evaluate explicitly reviewed aggregate metrics, never student records."""

from decimal import Decimal
import math
import re


LABELS = {
    "percent_meeting_contract_rit_target": "Students Meeting Contract RIT Target",
    "percent_at_or_above_50th_percentile": "Students At or Above 50th Percentile",
    "percent_meeting_nwea_2025_achievement_norm": "Students Meeting 2025 NWEA Student Achievement Norms",
    "falltospring_percent_meeting_projected_growth": "Students Meeting Projected Growth",
    "falltospring_median_conditional_growth_percentile": "Median Growth Percentile",
}


def district_key(value):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", value.casefold())).strip()


def evaluate_nwea_mapping(records, district, mapping, make_measure):
    required = {"approved", "school_year", "season", "population", "subjects", "metric", "target", "calculator_version"}
    if (not isinstance(mapping, dict) or not required.issubset(mapping)
            or mapping["approved"] is not True or mapping["metric"] not in LABELS
            or mapping["season"] != "Spring" or not mapping["population"]
            or not isinstance(mapping["subjects"], list) or not mapping["subjects"]
            or len(mapping["subjects"]) != len(set(mapping["subjects"]))
            or any(s not in {"Language Arts", "Mathematics"} for s in mapping["subjects"])):
        return {"coverage": "needs_review", "status": "not_evaluated", "component_status": "not_evaluated",
                "reason": "The reviewed NWEA mapping is incomplete. No population or statistic is substituted.", "measures": []}
    metric = mapping["metric"]
    percentage = metric.startswith("percent_") or "percent_meeting" in metric
    rows = []
    blockers = []
    for subject in mapping["subjects"]:
        matches = [r for r in records if district_key(r["district_name"]) == district_key(district)
                   and r["level"] == "district" and r["school_name"] is None
                   and r["school_year"] == mapping["school_year"] and r["season"] == mapping["season"]
                   and r["population"] == mapping["population"] and r["subject"] == subject and r["metric"] == metric]
        result = matches[0] if len(matches) == 1 else {}
        block = ""
        if not matches:
            block = ("The 2025 NWEA student-norm RIT comparison has not been imported for this exact population/grade band. Run the updated local calculator and import its aggregate JSON."
                     if metric == "percent_meeting_nwea_2025_achievement_norm" else "Exact population/grade-band metric has not been imported.")
        elif len(matches) > 1:
            block = "Multiple matching district records require review."
        elif result["status"] != "available" or result.get("value") is None:
            block = "Suppressed — small group." if result["status"] == "suppressed_small_group" else "No eligible valid source result."
        elif f"Calculator version {mapping['calculator_version']}." not in (result.get("notes") or ""):
            block = "Regenerate this result with the updated local calculator; older eligibility/duplicate/blank rules are not used."
        elif metric == "percent_meeting_contract_rit_target" and result.get("target_source") != "charter_contract":
            block = "The required configured charter RIT target source is not identified."
        elif metric == "percent_meeting_nwea_2025_achievement_norm" and result.get("target_source") != "nwea_2025_student_norms":
            block = "The required 2025 NWEA student achievement norms source is not identified."
        numerator, denominator = result.get("numerator"), result.get("denominator")
        if percentage and not block:
            if (not isinstance(numerator, int) or isinstance(numerator, bool)
                    or not isinstance(denominator, int) or isinstance(denominator, bool)
                    or denominator <= 0 or not 0 <= numerator <= denominator):
                block = "Exact aggregate numerator and denominator are required."
            elif not math.isclose(result["value"], numerator / denominator * 100, abs_tol=0.0051, rel_tol=0):
                block = "Imported percentage does not agree with its counts."
        row = make_measure(LABELS[metric], value=result.get("value"), status=result.get("status", "unavailable"),
            period=f"{mapping['season']} {mapping['school_year']}", source="Local NWEA aggregate calculator",
            subject=subject, population=mapping["population"] + " · Combined District",
            unit="percent" if percentage else "number", target=mapping["target"],
            n=result.get("n"), numerator=numerator, denominator=denominator, eligible=not block)
        if percentage and not block:
            # Counts prevent a rounded 49.9999% display from falsely passing 50%.
            row["passed"] = Decimal(numerator) * 100 >= Decimal(denominator) * Decimal(str(mapping["target"]))
        row["explanation"] = block or mapping.get("calculation", "Imported aggregate compared with the reviewed target.")
        rows.append(row)
        if block:
            blockers.append(f"{subject}: {block}")
    passed = [row["passed"] for row in rows]
    component = "not_met" if False in passed else "met" if all(p is True for p in passed) else "not_evaluated"
    complete = mapping.get("complete_goal", True)
    overall = component if complete else "not_evaluated"
    if not complete and component == "not_met" and mapping.get("failure_proves_goal", False):
        overall = "not_met"
    reason = mapping.get("calculation", "Reviewed NWEA calculation.")
    reason += " " + "; ".join(f"{row['subject']}: " + ("Met" if row['passed'] is True else "Not Met" if row['passed'] is False else "Not Evaluated") for row in rows) + "."
    if blockers:
        reason += " " + " ".join(blockers)
    if not complete:
        reason += " Only the NWEA component is evaluated. " + mapping.get("remaining_input", "Other contractual measures remain pending.")
    action = {
        "percent_meeting_nwea_2025_achievement_norm": "meet the 2025 NWEA grade-level student achievement norm",
        "percent_meeting_contract_rit_target": "meet the configured contract RIT target",
        "percent_at_or_above_50th_percentile": "reach at least the 50th achievement percentile",
        "falltospring_percent_meeting_projected_growth": "meet their projected growth target",
    }
    summary = (f"At least {mapping['target']}% of eligible test results must {action[metric]}."
               if metric in action else f"Median growth percentile must be at least {mapping['target']}.")
    summary += " Each required subject is evaluated separately." + (" Both subjects must pass." if len(rows) == 2 else "")
    summary += " " + "; ".join(f"{r['subject']}: " + ("Met" if r['passed'] is True else "Not Met" if r['passed'] is False else "Not Evaluated") for r in rows) + "."
    if blockers:
        summary += " " + " ".join(blockers)
    if not complete:
        summary += " Other required measures remain pending."
    return {"coverage": "evaluated" if overall in {"met", "not_met"} else "partial" if any(r["status"] == "reported" for r in rows) else "unavailable",
            "status": overall, "component_status": component, "complete_goal": complete,
            "reason": reason, "summary": summary, "measures": rows}
