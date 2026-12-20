"""Strict aggregate-only schema. Validation errors never echo uploaded values."""

import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

KEY_FIELDS = [
    "district_name",
    "school_name",
    "school_year",
    "season",
    "subject",
    "population",
    "metric",
]
ACHIEVEMENT = {
    "average_test_percentile",
    "median_test_percentile",
    "average_rit",
    "median_rit",
    "percent_at_or_above_50th_percentile",
    "percent_meeting_contract_rit_target",
    "average_contract_achievement_margin",
    "percent_meeting_nwea_2025_achievement_norm",
    "percent_meeting_nwea_2025_language_usage_norm",
}
GROWTH = {
    "median_conditional_growth_percentile",
    "average_conditional_growth_percentile",
    "percent_meeting_projected_growth",
    "average_observed_growth",
    "average_conditional_growth_index",
    "average_growth_margin",
}
SEASONS = {"Fall": 0, "Winter": 1, "Spring": 2}


def metric_family(metric: str) -> str:
    for prefix in ("falltospring_", "falltowinter_"):
        if metric.startswith(prefix):
            return metric[len(prefix) :]
    return metric


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Privacy(StrictModel):
    contains_student_level_records: Literal[False]
    small_group_suppression_enabled: Literal[True]
    minimum_n: int = Field(ge=10, le=10000)


class Instructions(StrictModel):
    mode: Literal["replace_testing_window", "upsert_affected_districts"]
    unique_result_key: list[str]


class Result(StrictModel):
    district_name: str = Field(min_length=1, max_length=255)
    school_name: str | None = Field(max_length=255)
    level: Literal["district", "building"]
    term: str = Field(min_length=1, max_length=100)
    school_year: str = Field(pattern=r"^20\d{2}-20\d{2}$")
    season: Literal["Fall", "Winter", "Spring"]
    subject: Literal["Language Arts", "Mathematics"]
    metric: str = Field(max_length=100)
    value: float | None
    n: int | None = Field(ge=0)
    numerator: int | None = Field(ge=0)
    denominator: int | None = Field(ge=0)
    population: str = Field(min_length=1, max_length=100)
    target_source: str | None = Field(max_length=100)
    notes: str | None = Field(max_length=2000)
    status: Literal["available", "no_data", "suppressed_small_group"]
    suppressed_below_n: int | None = Field(ge=10)

    @model_validator(mode="after")
    def aggregate_contract(self):
        if any(v != v.strip() for v in (self.district_name, self.population)):
            raise ValueError("Use trimmed district and population names")
        if self.school_name is not None and (
            not self.school_name.strip() or self.school_name != self.school_name.strip()
        ):
            raise ValueError("Building names must be nonempty and trimmed")
        if (self.level == "district") != (self.school_name is None):
            raise ValueError("District results require null school_name; buildings require a name")
        family = metric_family(self.metric)
        if self.metric not in ACHIEVEMENT:
            prefix = {"Winter": "falltowinter_", "Spring": "falltospring_"}.get(self.season)
            if family not in GROWTH or prefix is None or self.metric != prefix + family:
                raise ValueError("Unsupported metric or growth/testing-window mismatch")
        if self.status == "available":
            if self.value is None or self.suppressed_below_n is not None:
                raise ValueError("Available results need a value and no suppression marker")
            if (
                "percentile" in family or family.startswith("percent_")
            ) and not 0 <= self.value <= 100:
                raise ValueError("Percent and percentile values must be 0–100")
            if family in {"average_rit", "median_rit"} and self.value < 0:
                raise ValueError("RIT scores must be nonnegative")
            if (self.numerator is None) != (self.denominator is None):
                raise ValueError("Numerator and denominator must be provided together")
            if self.denominator is not None and (
                self.denominator == 0 or self.numerator > self.denominator
            ):
                raise ValueError("Invalid aggregate numerator/denominator")
        elif self.value is not None or self.numerator is not None or self.denominator is not None:
            raise ValueError("Unavailable results must not contain values or counts")
        if self.status == "suppressed_small_group" and self.n is not None:
            raise ValueError("Suppressed results must not disclose sample size")
        return self


class Export(StrictModel):
    schema_version: Literal["1.1"]
    source: str = Field(min_length=1, max_length=255)
    export_type: Literal["full", "incremental"]
    term: str = Field(min_length=1, max_length=100)
    school_year: str = Field(pattern=r"^20\d{2}-20\d{2}$")
    season: Literal["Fall", "Winter", "Spring"]
    affected_districts: list[str] = Field(max_length=1000)
    # Older exports may carry this metadata. It never controls scope or identity.
    import_instructions: Instructions | None = None
    privacy: Privacy
    results: list[Result] = Field(max_length=50000)

    @model_validator(mode="after")
    def snapshot_contract(self):
        start, end = map(int, self.school_year.split("-"))
        if end != start + 1 or self.term != f"{self.season} {self.school_year}":
            raise ValueError(
                "School year/term must describe the selected consecutive academic year"
            )
        districts = self.affected_districts
        if len(districts) != len(set(districts)) or any(
            not d.strip() or d != d.strip() or len(d) > 255 for d in districts
        ):
            raise ValueError("Affected districts must be unique, nonempty, trimmed names")
        if self.export_type == "incremental" and not districts:
            raise ValueError("Incremental exports must name the affected districts")
        keys = set()
        for row in self.results:
            if (row.school_year, row.season, row.term) != (
                self.school_year,
                self.season,
                self.term,
            ):
                raise ValueError("Every result must match the export year, season, and term")
            if row.district_name not in districts:
                raise ValueError("Every result district must appear in affected_districts")
            if row.status == "available" and (
                row.n is not None
                and row.n < self.privacy.minimum_n
                or row.denominator is not None
                and row.denominator < self.privacy.minimum_n
            ):
                raise ValueError("Available results violate minimum reporting size")
            if (
                row.suppressed_below_n is not None
                and row.suppressed_below_n != self.privacy.minimum_n
            ):
                raise ValueError("Suppression threshold must match privacy.minimum_n")
            key = logical_key(row.model_dump())
            if key in keys:
                raise ValueError("Duplicate logical result key in export")
            keys.add(key)
        return self


def logical_key(row: dict) -> str:
    parts = [row[field] for field in KEY_FIELDS]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def reject_private_fields(value, depth=0):
    if depth > 30:
        raise ValueError("JSON nesting is too deep")
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = re.sub(r"[^a-z0-9]", "", key.casefold())
            if normalized.startswith("student") or normalized in {
                "stateid",
                "dob",
                "dateofbirth",
                "birthdate",
                "firstname",
                "lastname",
                "fullname",
                "email",
                "emailaddress",
                "phone",
                "phonenumber",
                "address",
                "ssn",
                "individualrecords",
                "individualscores",
                "demographics",
            }:
                raise ValueError(
                    "Import rejected: student-level or personal fields detected. "
                    "Export aggregate-only JSON from the local calculator."
                )
            reject_private_fields(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            reject_private_fields(child, depth + 1)


def validate_export(raw: bytes) -> Export:
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("JSON contains duplicate object keys")
            result[key] = value
        return result

    try:
        parsed = json.loads(raw, object_pairs_hook=unique_object)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        raise ValueError("Select a valid UTF-8 aggregate JSON file") from None
    reject_private_fields(parsed)
    if isinstance(parsed, dict) and isinstance(parsed.get("privacy"), dict):
        privacy = parsed["privacy"]
        if (
            privacy.get("contains_student_level_records") is not False
            or privacy.get("small_group_suppression_enabled") is not True
        ):
            raise ValueError(
                "Privacy declaration must confirm aggregate-only records "
                "and enabled small-group suppression"
            )
    try:
        return Export.model_validate(parsed)
    except ValidationError as error:
        # Only known schema field names and row positions may enter error messages.
        known = set().union(
            *(model.model_fields for model in (Export, Result, Privacy, Instructions))
        )
        messages = []
        for item in error.errors(include_input=False)[:3]:
            location = (
                ".".join(
                    str(part) if isinstance(part, int) or part in known else "unexpected_field"
                    for part in item["loc"]
                )
                or "export"
            )
            generic = {
                "missing": "Required field is missing",
                "extra_forbidden": "Unexpected field is not permitted",
                "literal_error": "Unsupported option; review the schema reference",
            }.get(item["type"], "Invalid field type or value; review the schema reference")
            description = str(item.get("ctx", {}).get("error", generic))
            messages.append(f"{location}: {description}")
        raise ValueError(
            "Schema 1.1 validation failed: " + "; ".join(dict.fromkeys(messages))
        ) from None
