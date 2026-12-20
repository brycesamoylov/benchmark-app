"""Reviewed links from contractual goals to stored aggregate evidence.

An evidence link is not permission to substitute populations or statistics.
Only explicitly confirmed, complete measures produce an overall goal status.
"""

import hashlib
import json
from decimal import Decimal
from pathlib import Path

from sqlalchemy import inspect, select

from database.models import DatasetVersion, GraduationRecord, StudentGroup
from database.models.nwea import NWEAAggregate
from database.models.nwea_results import NWEACalculatorResult
from packages.assessment_trends.service import _resolved_facts
from packages.goals.nwea_evidence import authorizer_nwea_evidence
from packages.goals.reviewed_nwea import evaluate_nwea_mapping
from packages.school_index.service import goal_context

from packages.configuration import load_evidence_links, load_organization

ACHIEVEMENT = {
    "average_rit": ("Average RIT Score", "number"),
    "percent_at_or_above_50th_percentile": ("Students At or Above 50th Percentile", "percent"),
    "percent_meeting_contract_rit_target": ("Students Meeting Contract RIT Target", "percent"),
    "average_contract_achievement_margin": ("Average Contract Achievement Margin", "rit_margin"),
}
GROWTH = {
    "falltospring_median_conditional_growth_percentile": ("Median Growth Percentile", "number"),
    "falltospring_percent_meeting_projected_growth": (
        "Students Meeting Projected Growth",
        "percent",
    ),
    "falltospring_average_conditional_growth_index": ("Average Conditional Growth Index", "cgi"),
    "falltospring_average_observed_growth": ("Average Observed RIT Growth", "number"),
    "falltospring_average_growth_margin": ("Average Growth Margin", "growth_margin"),
}


def measure(
    label,
    *,
    value=None,
    status="unavailable",
    period="",
    source="",
    subject="",
    population="",
    unit="percent",
    target=None,
    n=None,
    numerator=None,
    denominator=None,
    eligible=False,
):
    # A qualified/suppressed value is never treated as a reported result.
    reported = status in {"reported", "available"} and value is not None
    return {
        "label": label,
        "value": float(value) if reported else None,
        "status": "reported" if reported else status,
        "period": period,
        "source": source,
        "subject": subject,
        "population": population,
        "unit": unit,
        "target": target,
        "n": n if reported else None,
        "numerator": numerator if reported else None,
        "denominator": denominator if reported else None,
        "passed": value >= target if reported and target is not None and eligible else None,
    }


class AuthorizerEvidence:
    """Resolve source precedence once per response, rather than once per goal."""

    def __init__(self, session, version):
        self.session = session
        self.version = version
        self.plans = {row["goal_id"]: row for row in load_evidence_links().mappings}
        self.tables = set(inspect(session.get_bind()).get_table_names())
        self.assessments = (
            _resolved_facts(session) if "assessment_trend_imports" in self.tables else {}
        )
        self.nwea = (
            [row.data for row in session.scalars(select(NWEACalculatorResult)).all()]
            if "nwea_calculator_results" in self.tables
            else []
        )
        self.legacy = (
            session.scalars(select(NWEAAggregate)).all() if "nwea_aggregates" in self.tables else []
        )
        self.versions = {row.id: row for row in session.scalars(select(DatasetVersion)).all()}
        self.index_cache = {}

    def link(self, organization, goal):
        plan = self.plans.get(goal["id"])
        fingerprint = hashlib.sha256(
            (goal["title"] + "\n" + goal["description"]).encode()
        ).hexdigest()
        if not plan or plan["wording_sha256"] != fingerprint:
            return {
                "coverage": "needs_review",
                "reason": "Goal wording has changed or has no reviewed evidence mapping. Review its definition before evaluating.",
                "measures": [],
                "status": None,
            }
        if "nwea_metric_mapping" in plan:
            return evaluate_nwea_mapping(
                self.nwea,
                load_organization().aliases.get(organization.name, organization.name),
                plan["nwea_metric_mapping"],
                measure,
            )
        kind = plan["kind"]
        rows = []
        status = None
        reason = plan["reason"]
        if kind.startswith("nwea_") or kind == "confirmed_nwea":
            rows = self._nwea_rows(organization, plan)
            if kind in {"nwea_history", "nwea_history_growth", "nwea_growth", "nwea_median"}:
                rows += self._legacy_rows(organization)
            if kind == "confirmed_nwea":
                confirmed = authorizer_nwea_evidence(self.session, goal)
                if confirmed:
                    status = confirmed["status"]
                    reason = confirmed["note"]
                    rows = [
                        measure(
                            item["label"],
                            value=(item["result"] or {}).get("value"),
                            status=(item["result"] or {}).get("status", "unavailable"),
                            period=f"{confirmed['season']} {confirmed['school_year']}",
                            source="NWEA aggregate calculator",
                            subject=item["subject"],
                            population=confirmed["population"] + " · Combined District",
                            unit="percent",
                            target=item["target"],
                            eligible=True,
                            n=(item["result"] or {}).get("n"),
                            numerator=(item["result"] or {}).get("numerator"),
                            denominator=(item["result"] or {}).get("denominator"),
                        )
                        for item in confirmed["components"]
                    ]
        elif kind == "confirmed_index":
            rows = self._index_rows(organization, plan["target"])
            if rows and all(row["passed"] is True for row in rows):
                status = "met"
                reason = "Both goals use the overall School Index. Every linked building has a reported overall score at or above this goal's target. Scores are evaluated separately, not averaged."
            elif len(rows) == 1 and rows[0]["passed"] is False:
                status = "not_met"
            else:
                reason += " A missing score or mixed building outcomes requires further review; no building average is substituted."
        elif kind.startswith("state_") or kind == "college_readiness":
            rows = self._assessment_rows(organization, plan)
            if kind == "state_history" and plan.get("history_mapping", {}).get("approved") is True:
                rows, status, reason = self._state_history_change(
                    organization, plan["history_mapping"]
                )
            if (
                kind == "college_readiness"
                and rows
                and all(row["passed"] is not None for row in rows)
            ):
                status = "met" if all(row["passed"] for row in rows) else "not_met"
                reason = "All six grade/subject college-readiness measures are reported for the same year and compared with the contractual targets."
            if kind == "state_alternative":
                population = plan.get(
                    "alternative_nwea_population"
                ) or load_organization().policies.get("state_alternative_population")
                if population:
                    rows += self._nwea_rows(
                        organization, {"kind": "nwea_achievement", "population": population}
                    )
        elif kind == "graduation":
            rows = self._graduation_rows(organization)
        # Optional reviewed mapping; no existing goal opts in automatically.
        margin_mapping = plan.get("growth_margin_mapping")
        if margin_mapping is not None:
            rows = self._approved_growth_margin_rows(organization, margin_mapping)
            if rows and all(row["passed"] is not None for row in rows):
                status = "met" if all(row["passed"] for row in rows) else "not_met"
                reason = "Average Growth Margin: compare the imported group margin with 0 RIT for every required subject. This measures average growth relative to projection, not the percentage of students meeting growth."
            else:
                status = "not_evaluated"
                reason = "The growth-margin mapping is incomplete, or its exact population/window/subject result is missing, suppressed or qualified."
        achievement_mapping = plan.get("achievement_margin_mapping")
        if achievement_mapping is not None:
            rows = self._approved_margin_rows(organization, achievement_mapping, achievement=True)
            if rows and all(row["passed"] is not None for row in rows):
                status = "met" if all(row["passed"] for row in rows) else "not_met"
                reason = "Average Contract Achievement Margin: compare the imported group margin with 0 RIT for every required subject. This measures average achievement relative to grade-level contract targets, not the percentage of students meeting targets."
            else:
                status = "not_evaluated"
                reason = "The achievement-margin mapping is incomplete, or its exact population/window/subject result is missing, suppressed or qualified."
        coverage = (
            "evaluated"
            if status in {"met", "not_met"}
            else "context"
            if kind == "context"
            else "partial"
            if any(row["status"] == "reported" for row in rows)
            else "unavailable"
        )
        return {"coverage": coverage, "reason": reason, "measures": rows, "status": status}

    def _approved_growth_margin_rows(self, organization, mapping):
        return self._approved_margin_rows(organization, mapping, achievement=False)

    def _approved_margin_rows(self, organization, mapping, *, achievement):
        required = {
            "approved",
            "eligibility_confirmed",
            "school_year",
            "season",
            "population",
            "subjects",
        }
        if not isinstance(mapping, dict) or not required.issubset(mapping):
            return []
        subjects = mapping["subjects"]
        if (
            mapping["approved"] is not True
            or mapping["eligibility_confirmed"] is not True
            or mapping["season"]
            not in ({"Fall", "Winter", "Spring"} if achievement else {"Spring", "Winter"})
            or not isinstance(subjects, list)
            or not subjects
            or len(subjects) != len(set(subjects))
            or any(subject not in {"Language Arts", "Mathematics"} for subject in subjects)
        ):
            return []
        prefix = "falltospring_" if mapping["season"] == "Spring" else "falltowinter_"
        metric = (
            "average_contract_achievement_margin"
            if achievement
            else prefix + "average_growth_margin"
        )
        label = "Average Contract Achievement Margin" if achievement else "Average Growth Margin"
        district = load_organization().aliases.get(organization.name, organization.name)
        selected = {
            r["subject"]: r
            for r in self.nwea
            if r["district_name"].casefold() == district.casefold()
            and r["level"] == "district"
            and r["school_name"] is None
            and r["school_year"] == mapping["school_year"]
            and r["season"] == mapping["season"]
            and r["population"] == mapping["population"]
            and r["metric"] == metric
        }
        return [
            measure(
                label,
                value=selected.get(subject, {}).get("value"),
                status=selected.get(subject, {}).get("status", "unavailable"),
                period=f"{mapping['season']} {mapping['school_year']}",
                source="NWEA aggregate calculator",
                subject=subject,
                population=mapping["population"] + " · Combined District",
                unit="rit_margin" if achievement else "growth_margin",
                target=0,
                eligible=True,
                n=selected.get(subject, {}).get("n"),
            )
            for subject in subjects
        ]

    def _nwea_rows(self, organization, plan):
        district = load_organization().aliases.get(organization.name, organization.name)
        records = [
            r
            for r in self.nwea
            if r["district_name"].casefold() == district.casefold()
            and r["level"] == "district"
            and r["school_name"] is None
        ]
        population = plan["population"]
        selected = [r for r in records if r["population"] == population]
        kind = plan["kind"]
        definitions = ACHIEVEMENT if kind in {"nwea_achievement", "nwea_history"} else GROWTH
        if kind == "nwea_median":
            definitions = {k: v for k, v in GROWTH.items() if "median" in k}
        if not selected:
            return [
                measure(
                    "Required NWEA population",
                    source="NWEA aggregate calculator",
                    population=population + " · Combined District",
                    unit="number",
                )
            ]
        latest = max(
            (r["school_year"], {"Fall": 0, "Winter": 1, "Spring": 2}[r["season"]]) for r in selected
        )
        selected = [
            r
            for r in selected
            if (r["school_year"], {"Fall": 0, "Winter": 1, "Spring": 2}[r["season"]]) == latest
        ]
        output = []
        for r in sorted(selected, key=lambda row: (row["metric"], row["subject"])):
            metric = r["metric"].replace("falltowinter_", "falltospring_")
            if metric not in definitions:
                continue
            label, unit = definitions[metric]
            output.append(
                measure(
                    label,
                    value=r["value"],
                    status=r["status"],
                    period=f"{r['season']} {r['school_year']}",
                    source="NWEA aggregate calculator",
                    subject=r["subject"],
                    population=population + " · Combined District",
                    unit=unit,
                    n=r.get("n"),
                    numerator=r.get("numerator"),
                    denominator=r.get("denominator"),
                )
            )
        return output

    def _legacy_rows(self, organization):
        buildings = {b.id: b.name for b in organization.buildings}
        records = [r for r in self.legacy if r.school_id in buildings]
        periods = sorted({(r.year, str(r.season)) for r in records}, reverse=True)[:3]
        return [
            measure(
                label,
                value=getattr(r, field),
                status="reported" if getattr(r, field) is not None else "unavailable",
                period=f"Stored year {r.year} · {r.season}",
                source="NWEA Growth paste import",
                subject=str(r.subject),
                population=f"{buildings[r.school_id]} · Enrollment/grade eligibility unspecified",
                unit=unit,
            )
            for r in records
            if (r.year, str(r.season)) in periods
            for field, label, unit in [
                ("median_growth", "Historical Median Growth Percentile", "number"),
                ("percent_meeting_growth", "Historical Students Meeting Growth", "percent"),
            ]
        ]

    def _state_history_change(self, organization, mapping):
        """An explicit M-STEP-only rule; never substitute grades, years or PSAT."""
        year = mapping["school_year"]
        start = int(year[:4])
        years = [f"{y}-{str(y + 1)[-2:]}" for y in [start, start - 1, start - 2]]
        rows = []
        for subject in ["ELA", "Math"]:
            values = [
                self.assessments.get(
                    (organization.portfolio_school_id, y, "M-STEP", subject, "All Grades"), {}
                )
                for y in years
            ]
            eligible = all(
                v.get("status") == "reported" and v.get("numeric") is not None for v in values
            )
            change = (
                float(
                    Decimal(str(values[0]["numeric"]))
                    - (Decimal(str(values[1]["numeric"])) + Decimal(str(values[2]["numeric"]))) / 2
                )
                if eligible
                else None
            )
            row = measure(
                "M-STEP proficiency change from prior two-year average",
                value=change,
                status="reported" if eligible else "unavailable",
                period=year,
                source="M-STEP · imported district All Grades results",
                subject=subject,
                population="All students · District",
                unit="percentage_points",
                target=mapping["target"],
                eligible=eligible,
            )
            row["explanation"] = (
                f"{years[0]} minus the average of {years[1]} and {years[2]}. M-STEP only; PSAT is not used."
                if eligible
                else "Requires reported M-STEP district All Grades proficiency for the current and both preceding years. Suppressed or bounded results are not calculated."
            )
            rows.append(row)
        status = (
            "met"
            if all(r["passed"] is True for r in rows)
            else "not_met"
            if any(r["passed"] is False for r in rows)
            else "not_evaluated"
        )
        return (
            rows,
            status,
            f"M-STEP only: current-year proficiency minus the average of the preceding two years, evaluated separately for ELA and Math. Both subjects must gain at least {mapping['target']:g} percentage points. PSAT is not used.",
        )

    def _assessment_rows(self, organization, plan):
        available = [
            (key, row)
            for key, row in self.assessments.items()
            if key[0] == organization.portfolio_school_id
            and key[2] in plan.get("assessments", [])
            and key[3] in {"ELA", "Math"}
        ]
        kind = plan["kind"]
        if kind == "college_readiness":
            if not (
                plan.get("targets") or load_organization().policies.get("college_readiness_targets")
            ):
                return []
            # A PSAT 8 percentage is never used as a PSAT 9/10 result.
            years = sorted({key[1] for key, row in available if key[2] == "SAT"}, reverse=True)
            year = years[0] if years else "No SAT period imported"
            output = []
            for assessment, grade in [
                ("PSAT", "9th Grade"),
                ("PSAT", "10th Grade"),
                ("SAT", "11th Grade"),
            ]:
                for subject, target in (
                    plan.get("targets")
                    or load_organization().policies.get("college_readiness_targets", {})
                ).items():
                    found = next(
                        (
                            row
                            for key, row in available
                            if key[1:] == (year, assessment, subject, grade)
                        ),
                        {},
                    )
                    output.append(
                        measure(
                            f"{assessment} {grade} · Meeting College Readiness Benchmark",
                            value=found.get("numeric"),
                            status=found.get("status", "unavailable"),
                            period=year,
                            source=found.get(
                                "source_filename", "Required grade-specific assessment"
                            ),
                            subject=subject,
                            population="All tested students · District",
                            target=target,
                            eligible=True,
                        )
                    )
            return output
        years = sorted({key[1] for key, row in available}, reverse=True)
        keep = years[:4] if kind == "state_history" else years[:1]
        return [
            measure(
                f"{key[2]} {key[4]} · {'Meeting College Readiness Benchmark' if key[2] in {'SAT', 'PSAT'} else 'Percent Proficient'}",
                value=row.get("numeric"),
                status=row.get("status", "unavailable"),
                period=key[1],
                source=row.get("source_filename", "Assessment import"),
                subject=key[3],
                population="All students · District",
            )
            for key, row in sorted(available, key=lambda item: item[0][1:], reverse=True)
            if key[1] in keep
        ]

    def _index_rows(self, organization, target):
        if "school_index_imports" not in self.tables:
            return []
        if organization.portfolio_school_id not in self.index_cache:
            self.index_cache[organization.portfolio_school_id] = goal_context(
                self.session, organization.portfolio_school_id
            )
        context = self.index_cache[organization.portfolio_school_id]
        return [
            measure(
                "Overall School Index",
                value=b["values"].get("overall_index"),
                status=b["statuses"].get("overall_index", "unavailable"),
                period=context["school_year"] or "",
                source="School Index import",
                population=b["name"] + " · Building",
                unit="number",
                target=target,
                eligible=True,
            )
            for b in context.get("buildings", [])
            if not b.get("closed")
        ]

    def _graduation_rows(self, organization):
        group = self.session.scalar(
            select(StudentGroup.id).where(StudentGroup.code == "all_students")
        )
        records = self.session.scalars(
            select(GraduationRecord).where(
                GraduationRecord.district_id == organization.district.id,
                GraduationRecord.reporting_scope == "district",
                GraduationRecord.student_group_id == group,
                GraduationRecord.cohort_length == 4,
                GraduationRecord.dataset_version_id == self.version.id,
            )
        ).all()
        return [
            measure(
                "Four-year Graduation Rate",
                value=r.graduation_rate,
                status=(r.source_value_statuses or {}).get(
                    "graduation_rate",
                    "reported" if r.graduation_rate is not None else "unavailable",
                ),
                period=r.school_year,
                source=self.versions[r.dataset_version_id].source,
                population="Four-year cohort · District",
            )
            for r in records
        ]

    def inventory(self):
        return [
            {
                "source": "State assessments",
                "periods": sorted({key[1] for key in self.assessments}, reverse=True),
            },
            {
                "source": "NWEA Results",
                "periods": sorted({f"{r['season']} {r['school_year']}" for r in self.nwea}),
            },
            {
                "source": "NWEA Growth",
                "periods": sorted({f"{r.season} {r.year}" for r in self.legacy}),
            },
            {"source": "Attendance and graduation", "periods": [self.version.school_year]},
            {
                "source": "School Index",
                "periods": sorted(
                    {
                        v.school_year
                        for v in self.versions.values()
                        if v.dataset == "school_index" and v.school_year
                    },
                    reverse=True,
                ),
            },
        ]
