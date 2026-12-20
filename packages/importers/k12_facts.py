"""Coalesce normalized K-12 measures into database-shaped fact payloads."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from decimal import Decimal
from itertools import groupby
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from packages.importers.k12_data import K12DataParser, NormalizedMeasure, RowContext

FactTableName = Literal[
    "assessment_results",
    "attendance",
    "demographics",
    "dropout",
    "enrollment",
    "graduation",
]
FactValue = int | Decimal | None

_TABLE_BY_DOMAIN: dict[str, FactTableName] = {
    "assessment": "assessment_results",
    "attendance": "attendance",
    "demographics": "demographics",
    "dropout": "dropout",
    "enrollment": "enrollment",
    "graduation": "graduation",
}
_FIELD_BY_METRIC = {
    ("assessment", "met_benchmark_count"): "proficient_count",
    ("assessment", "percent_met_benchmark"): "percent_proficient",
    ("attendance", "students_count"): "students_count",
    ("attendance", "attendance_rate"): "attendance_rate",
    ("attendance", "chronically_absent_count"): "chronically_absent_count",
    ("attendance", "chronic_absenteeism_rate"): "chronic_absenteeism_rate",
    (
        "attendance",
        "chronically_absent_attendance_rate",
    ): "chronically_absent_attendance_rate",
    (
        "attendance",
        "not_chronically_absent_count",
    ): "not_chronically_absent_count",
    ("attendance", "not_chronically_absent_rate"): "not_chronically_absent_rate",
    (
        "attendance",
        "not_chronically_absent_attendance_rate",
    ): "not_chronically_absent_attendance_rate",
    ("demographics", "percent_of_students"): "percent_of_students",
    (
        "demographics",
        "percent_economically_disadvantaged",
    ): "economically_disadvantaged_rate",
    ("dropout", "dropout_rate"): "dropout_rate",
    ("dropout", "dropouts"): "dropout_count",
    ("enrollment", "student_count"): "enrollment_count",
    ("graduation", "graduation_rate"): "graduation_rate",
    ("graduation", "graduates"): "graduate_count",
    ("graduation", "off_track_continuing"): "off_track_continuing_count",
    ("graduation", "other_completers"): "other_completer_count",
}


class K12FactPayload(BaseModel):
    """An unresolved fact row ready for reference resolution and batch persistence."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    table_name: FactTableName
    source_record_key: str
    source_row_number: int
    school_year: str
    report_category: str
    entity_type: str
    location: str
    school_code: str | None
    district_name: str | None
    district_code: str | None
    isd_name: str | None
    isd_code: str | None
    dimensions: dict[str, str | int | None] = Field(default_factory=dict)
    values: dict[str, FactValue] = Field(default_factory=dict)
    source_value_statuses: dict[str, str] = Field(default_factory=dict)


class K12FactCoalescer:
    """Stream K-12 measures into bounded, database-shaped fact payloads."""

    def __init__(
        self,
        path: Path,
        *,
        sheet: str | None = None,
        row_filter: Callable[[RowContext], bool] | None = None,
    ) -> None:
        """Configure a coalescer around the source-specific parser.

        Args:
            path: CSV or XLSX K-12 source artifact.
            sheet: Optional XLSX worksheet name.

        Example:
            ``K12FactCoalescer(Path("raw_data/k12.xlsx")).iter_payloads()``
        """
        self.parser = K12DataParser(path, sheet=sheet, row_filter=row_filter)
        self.payloads_emitted = 0

    def iter_payloads(self) -> Iterator[K12FactPayload]:
        """Yield coalesced facts while holding at most one source row in memory.

        Returns:
            Iterator of unresolved payloads whose dimensions and values match fact-table columns.

        Example:
            ``for payload in coalescer.iter_payloads(): persist(payload)``
        """
        measures = self.parser.iter_measures()
        for _, row_measures in groupby(measures, key=lambda measure: measure.source_row_number):
            buckets: dict[tuple[str, ...], list[NormalizedMeasure]] = {}
            for measure in row_measures:
                buckets.setdefault(_bucket_key(measure), []).append(measure)
            for bucket in buckets.values():
                self.payloads_emitted += 1
                yield _coalesce_bucket(bucket)


def _bucket_key(measure: NormalizedMeasure) -> tuple[str, ...]:
    if measure.domain == "assessment":
        return (
            measure.domain,
            measure.assessment_name or "",
            measure.subject or "",
            measure.grade_level or "",
        )
    if measure.domain in {"graduation", "dropout"}:
        return (measure.domain, str(measure.cohort_length or ""))
    if measure.domain == "enrollment":
        return (measure.domain, measure.grade_level or "")
    return (measure.domain,)


def _coalesce_bucket(measures: list[NormalizedMeasure]) -> K12FactPayload:
    first = measures[0]
    table_name = _TABLE_BY_DOMAIN[first.domain]
    dimensions = _dimensions(first)
    values: dict[str, FactValue] = {}
    statuses: dict[str, str] = {}
    for measure in measures:
        field = _target_field(measure)
        if field in values:
            raise ValueError(
                f"Source row {measure.source_row_number} maps multiple columns to {field!r}"
            )
        values[field] = _fact_value(measure)
        status = measure.suppression_code or measure.qualifier
        if status is not None:
            statuses[field] = status

    identity = [
        first.school_year,
        first.location,
        first.report_category,
        first.entity_type,
        first.school_code or "",
        first.district_code or "",
        first.isd_code or "",
        table_name,
        *(f"{key}={value or ''}" for key, value in sorted(dimensions.items())),
    ]
    return K12FactPayload(
        table_name=table_name,
        source_record_key=hashlib.sha256("|".join(identity).encode()).hexdigest(),
        source_row_number=first.source_row_number,
        school_year=first.school_year,
        report_category=first.report_category,
        entity_type=first.entity_type,
        location=first.location,
        school_code=first.school_code,
        district_name=first.district_name,
        district_code=first.district_code,
        isd_name=first.isd_name,
        isd_code=first.isd_code,
        dimensions=dimensions,
        values=values,
        source_value_statuses=statuses,
    )


def _dimensions(measure: NormalizedMeasure) -> dict[str, str | int | None]:
    if measure.domain == "assessment":
        return {
            "assessment_name": measure.assessment_name,
            "subject": measure.subject,
            "grade_level": measure.grade_level,
        }
    if measure.domain in {"graduation", "dropout"}:
        return {"cohort_length": measure.cohort_length}
    if measure.domain in {"enrollment", "demographics"}:
        return {"grade_level": measure.grade_level}
    return {}


def _target_field(measure: NormalizedMeasure) -> str:
    try:
        return _FIELD_BY_METRIC[(measure.domain, measure.metric_name)]
    except KeyError as error:
        raise ValueError(
            f"No fact-field mapping for {measure.domain}.{measure.metric_name}"
        ) from error


def _fact_value(measure: NormalizedMeasure) -> FactValue:
    if measure.value is None:
        return None
    if measure.unit == "count":
        return int(measure.value)
    return measure.value
