"""Streaming normalization for the Michigan K-12 Data workbook export."""

from __future__ import annotations

import csv
import hashlib
import re
import warnings as python_warnings
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field

DIMENSION_COLUMNS = (
    "Location",
    "School Year",
    "Report Category",
    "Entity Type",
    "School Level",
    "Locale",
    "County Name",
    "Building Code",
    "District Name",
    "District Code",
    "ISD Name",
    "ISD Code",
)
SUPPRESSION_VALUES = {"*", "**", "<10", "--", "N/A", "NA"}
MAX_VALIDATION_ISSUES = 100
MAX_DIMENSION_VALUES = 100

_ASSESSMENT_PATTERN = re.compile(
    r"^(#|%) Met Benchmark (.+?) - (ELA|Math|Science|Social Studies) \((.+)\)$"
)
_COHORT_PATTERN = re.compile(r"^([456])-Year (.+)$")
_GRADE_PATTERN = re.compile(r"\(([^)]+)\)$")


@dataclass(frozen=True, slots=True)
class MeasureDefinition:
    """Normalized interpretation of one wide source measure column."""

    source_column: str
    domain: str
    metric_name: str
    unit: str
    grade_level: str | None = None
    cohort_length: int | None = None
    assessment_name: str | None = None
    subject: str | None = None


@dataclass(frozen=True, slots=True)
class RowContext:
    """Normalized reporting dimensions shared by every measure in one source row."""

    school_year: str
    location: str
    report_category: str
    entity_type: str
    school_code: str | None
    district_name: str | None
    district_code: str | None
    isd_name: str | None
    isd_code: str | None

    def identity_parts(self) -> tuple[str, ...]:
        """Return stable source dimensions used in deterministic record keys."""
        return (
            self.school_year,
            self.location,
            self.report_category,
            self.entity_type,
            self.school_code or "",
            self.district_code or "",
            self.isd_code or "",
        )


@dataclass(frozen=True, slots=True)
class NormalizedMeasure:
    """One database-ready measure emitted from a wide source cell."""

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
    domain: str
    metric_name: str
    unit: str
    value: Decimal | None
    suppression_code: str | None
    qualifier: str | None
    grade_level: str | None
    cohort_length: int | None
    assessment_name: str | None
    subject: str | None


class ValidationIssue(BaseModel):
    """Bounded structural error without a source cell value."""

    model_config = ConfigDict(extra="forbid")

    row_number: int
    column: str
    code: str
    message: str


class K12ImportPreview(BaseModel):
    """Bounded summary of a complete K-12 workbook normalization pass."""

    model_config = ConfigDict(extra="forbid")

    file_name: str
    sheet: str | None
    sha256: str
    rows_read: int
    measure_columns: int
    records_emitted: int
    records_by_domain: dict[str, int]
    suppressed_records: int
    qualified_records: int
    invalid_records: int
    report_categories: list[str]
    entity_types: list[str]
    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class K12DataParser:
    """Stream a K-12 CSV/XLSX export into normalized long-form measures."""

    def __init__(
        self,
        path: Path,
        *,
        sheet: str | None = None,
        row_filter: Callable[[RowContext], bool] | None = None,
    ) -> None:
        """Configure a parser without reading the source artifact.

        Args:
            path: CSV or XLSX source artifact.
            sheet: Optional XLSX sheet; defaults to the first worksheet.
        """
        self.path = path.expanduser().resolve(strict=True)
        self.sheet = sheet
        self.row_filter = row_filter
        self.selected_sheet: str | None = None
        self.rows_read = 0
        self.definitions: tuple[MeasureDefinition, ...] = ()
        self.invalid_records = 0
        self.validation_issues: list[ValidationIssue] = []
        self.report_categories: set[str] = set()
        self.entity_types: set[str] = set()
        self.warnings: list[str] = []
        self._dimension_values_truncated = False

    def iter_measures(self) -> Iterator[NormalizedMeasure]:
        """Yield normalized non-empty measures while retaining bounded parser statistics."""
        definitions: tuple[MeasureDefinition, ...] | None = None
        selected_sheet: list[str] = []
        for row_number, row in _iter_source_rows(
            self.path, self.sheet, self.warnings, selected_sheet
        ):
            if selected_sheet:
                self.selected_sheet = selected_sheet[0]
            self.rows_read += 1
            if definitions is None:
                _validate_dimensions(row.keys())
                definitions = tuple(
                    definition
                    for column in row
                    if column not in DIMENSION_COLUMNS
                    if (definition := _classify_measure(column)) is not None
                )
                self.definitions = definitions

            context = _row_context(row)
            if context is None:
                self._issue(
                    row_number,
                    "Location",
                    "missing_context",
                    "Required dimensions missing",
                )
                continue
            self._remember_dimension(self.report_categories, context.report_category)
            self._remember_dimension(self.entity_types, context.entity_type)
            if self.row_filter is not None and not self.row_filter(context):
                continue

            for definition in definitions:
                raw_value = row.get(definition.source_column)
                parsed = _parse_measure_value(raw_value, definition.unit)
                if parsed is None:
                    continue
                value, suppression_code, qualifier, error_code = parsed
                if error_code:
                    self._issue(
                        row_number,
                        definition.source_column,
                        error_code,
                        "Value does not match the expected count or percentage format",
                    )
                    continue
                base_key = "|".join(context.identity_parts())
                measure_key = "|".join(
                    [
                        definition.domain,
                        definition.metric_name,
                        definition.unit,
                        definition.grade_level or "",
                        str(definition.cohort_length or ""),
                        definition.assessment_name or "",
                        definition.subject or "",
                    ]
                )
                yield NormalizedMeasure(
                    source_record_key=hashlib.sha256(
                        f"{base_key}|{measure_key}".encode()
                    ).hexdigest(),
                    source_row_number=row_number,
                    school_year=context.school_year,
                    location=context.location,
                    report_category=context.report_category,
                    entity_type=context.entity_type,
                    school_code=context.school_code,
                    district_name=context.district_name,
                    district_code=context.district_code,
                    isd_name=context.isd_name,
                    isd_code=context.isd_code,
                    domain=definition.domain,
                    metric_name=definition.metric_name,
                    unit=definition.unit,
                    value=value,
                    suppression_code=suppression_code,
                    qualifier=qualifier,
                    grade_level=definition.grade_level,
                    cohort_length=definition.cohort_length,
                    assessment_name=definition.assessment_name,
                    subject=definition.subject,
                )
        if selected_sheet:
            self.selected_sheet = selected_sheet[0]
        if self._dimension_values_truncated:
            self.warnings.append(
                f"Dimension value lists were limited to {MAX_DIMENSION_VALUES} entries."
            )

    def _issue(self, row_number: int, column: str, code: str, message: str) -> None:
        self.invalid_records += 1
        if len(self.validation_issues) < MAX_VALIDATION_ISSUES:
            self.validation_issues.append(
                ValidationIssue(
                    row_number=row_number,
                    column=column,
                    code=code,
                    message=message,
                )
            )

    def _remember_dimension(self, values: set[str], value: str) -> None:
        if value in values:
            return
        if len(values) < MAX_DIMENSION_VALUES:
            values.add(value)
        else:
            self._dimension_values_truncated = True


def preview_k12_import(path: Path, *, sheet: str | None = None) -> K12ImportPreview:
    """Normalize a complete source and return only bounded aggregate results.

    Args:
        path: CSV/XLSX K-12 export.
        sheet: Optional XLSX sheet name.

    Returns:
        Counts, categories, warnings, and at most 100 value-free validation issues.
    """
    parser = K12DataParser(path, sheet=sheet)
    domain_counts: Counter[str] = Counter()
    emitted = suppressed = qualified = 0
    for measure in parser.iter_measures():
        emitted += 1
        domain_counts[measure.domain] += 1
        suppressed += int(measure.suppression_code is not None)
        qualified += int(measure.qualifier is not None)

    return K12ImportPreview(
        file_name=parser.path.name,
        sheet=parser.selected_sheet,
        sha256=_sha256(parser.path),
        rows_read=parser.rows_read,
        measure_columns=len(parser.definitions),
        records_emitted=emitted,
        records_by_domain=dict(sorted(domain_counts.items())),
        suppressed_records=suppressed,
        qualified_records=qualified,
        invalid_records=parser.invalid_records,
        report_categories=sorted(parser.report_categories),
        entity_types=sorted(parser.entity_types),
        validation_issues=parser.validation_issues,
        warnings=parser.warnings,
    )


def write_k12_preview(preview: K12ImportPreview, output_path: Path) -> Path:
    """Atomically write a bounded K-12 normalization preview.

    Args:
        preview: Preview returned by :func:`preview_k12_import`.
        output_path: Destination JSON path.

    Returns:
        Resolved path of the completed preview.

    Example:
        ``write_k12_preview(preview, Path("processed_data/previews/k12.json"))``
    """
    destination = output_path.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = destination.with_suffix(f"{destination.suffix}.tmp")
    temporary_path.write_text(preview.model_dump_json(indent=2), encoding="utf-8")
    temporary_path.replace(destination)
    return destination


def default_k12_preview_path(preview: K12ImportPreview, root: Path | None = None) -> Path:
    """Return a stable path for a K-12 normalization preview.

    Args:
        preview: Preview whose filename and checksum identify the output.
        root: Root directory for ignored preview artifacts.

    Returns:
        Collision-resistant preview path.

    Example:
        ``default_k12_preview_path(preview)``
    """
    from packages.configuration import get_runtime_paths

    root = root if root is not None else get_runtime_paths().cache / "previews/k12-data"
    source_stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(preview.file_name).stem).strip("-._")
    return root / f"{source_stem or 'source'}.{preview.sha256[:12]}.preview.json"


def _iter_source_rows(
    path: Path,
    sheet: str | None,
    warnings: list[str],
    selected_sheet: list[str],
) -> Iterator[tuple[int, dict[str, Any]]]:
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            if reader.fieldnames is None:
                return
            _validate_header_names(tuple(reader.fieldnames))
            for row_number, row in enumerate(reader, start=2):
                yield row_number, dict(row)
        return
    if path.suffix.lower() != ".xlsx":
        raise ValueError("K-12 parser supports only .csv and .xlsx artifacts")

    workbook = None
    try:
        with python_warnings.catch_warnings(record=True) as caught:
            python_warnings.simplefilter("always")
            workbook = load_workbook(path, read_only=True, data_only=True)
        selected = sheet or workbook.sheetnames[0]
        if selected not in workbook.sheetnames:
            raise ValueError(f"Worksheet {selected!r} was not found")
        selected_sheet.append(selected)
        if caught:
            warnings.append("Workbook style metadata was ignored while streaming cell values.")
        rows = workbook[selected].iter_rows(values_only=True)
        header: tuple[str, ...] | None = None
        for row_number, values in enumerate(rows, start=1):
            if header is None:
                if not any(value not in (None, "") for value in values):
                    continue
                header = tuple(str(value).strip() if value is not None else "" for value in values)
                _validate_header_names(header)
                continue
            if not any(value not in (None, "") for value in values):
                warnings.append(
                    "Stopped at the first fully empty row before trailing worksheet notes."
                )
                break
            padded = tuple(values[: len(header)]) + (None,) * max(len(header) - len(values), 0)
            yield row_number, dict(zip(header, padded, strict=True))
    finally:
        if workbook is not None:
            workbook.close()


def _classify_measure(column: str) -> MeasureDefinition | None:
    assessment = _ASSESSMENT_PATTERN.match(column)
    if assessment:
        marker, assessment_name, subject, grade = assessment.groups()
        return MeasureDefinition(
            column,
            "assessment",
            "met_benchmark_count" if marker == "#" else "percent_met_benchmark",
            "count" if marker == "#" else "percent",
            grade_level=_normalize_grade(grade),
            assessment_name=assessment_name,
            subject=subject,
        )
    cohort = _COHORT_PATTERN.match(column)
    if cohort:
        years, metric = cohort.groups()
        domain = "dropout" if "Dropout" in metric else "graduation"
        unit = "percent" if "Rate" in metric else "count"
        return MeasureDefinition(column, domain, _slug(metric), unit, cohort_length=int(years))
    grade_match = _GRADE_PATTERN.search(column)
    grade = _normalize_grade(grade_match.group(1)) if grade_match else None
    if column.startswith("Student Count"):
        return MeasureDefinition(column, "enrollment", "student_count", "count", grade)
    if column.startswith("% of Total Students"):
        metric = (
            "percent_economically_disadvantaged"
            if "Economically Disadvantaged" in column
            else "percent_of_students"
        )
        return MeasureDefinition(column, "demographics", metric, "percent", grade)
    if "Attendance" in column or "Chronically Absent" in column:
        unit = "percent" if "Rate" in column or "%" in column else "count"
        metric = _attendance_metric(column)
        return MeasureDefinition(column, "attendance", metric, unit, grade)
    return None


def _parse_measure_value(
    raw_value: Any, unit: str
) -> tuple[Decimal | None, str | None, str | None, str | None] | None:
    if raw_value is None or str(raw_value).strip() == "":
        return None
    text = str(raw_value).strip()
    if text.upper() in SUPPRESSION_VALUES:
        return None, text, None, None
    if (text.startswith("<") or text.startswith(">")) and text.endswith("%"):
        return None, None, text, None
    try:
        numeric = Decimal(text.removesuffix("%").replace(",", ""))
    except InvalidOperation:
        return None, None, None, "invalid_numeric"
    if unit == "count":
        if numeric != numeric.to_integral_value():
            return None, None, None, "non_integral_count"
        if numeric < 0:
            return None, None, None, "negative_count"
        return numeric, None, None, None
    if unit == "percent":
        if not text.endswith("%") and Decimal("-1") <= numeric <= Decimal("1"):
            numeric *= 100
        if numeric < 0 or numeric > 100:
            return None, None, None, "percent_out_of_range"
        return numeric, None, None, None
    return numeric, None, None, None


def _attendance_metric(column: str) -> str:
    normalized = _slug(column.split(" (")[0])
    mappings = {
        "base_count_attendance": "students_count",
        "attendance_rate": "attendance_rate",
        "chronically_absent": (
            "chronic_absenteeism_rate"
            if column.lstrip().startswith("%")
            else "chronically_absent_count"
        ),
        "attendance_rate_chronically_absent_students": "chronically_absent_attendance_rate",
        "not_chronically_absent": (
            "not_chronically_absent_rate"
            if column.lstrip().startswith("%")
            else "not_chronically_absent_count"
        ),
        "attendance_rate_not_chronically_absent_students": (
            "not_chronically_absent_attendance_rate"
        ),
    }
    return mappings.get(normalized, normalized)


def _row_context(row: dict[str, Any]) -> RowContext | None:
    required = tuple(_clean(row.get(column)) for column in DIMENSION_COLUMNS[:4])
    if any(value is None for value in required):
        return None
    return RowContext(
        school_year=required[1] or "",
        location=required[0] or "",
        report_category=required[2] or "",
        entity_type=required[3] or "",
        school_code=_clean_code(row.get("Building Code"), 5),
        district_name=_clean(row.get("District Name")),
        district_code=_clean_code(row.get("District Code"), 5),
        isd_name=_clean(row.get("ISD Name")),
        isd_code=_clean_code(row.get("ISD Code"), 2),
    )


def _validate_dimensions(columns: Any) -> None:
    missing = [column for column in DIMENSION_COLUMNS if column not in columns]
    if missing:
        raise ValueError(f"Missing required K-12 columns: {', '.join(missing)}")


def _validate_header_names(columns: tuple[str, ...]) -> None:
    from packages.importers.aggregate_boundary import reject_student_fields

    reject_student_fields(columns)
    if any(not column for column in columns):
        raise ValueError("K-12 source contains a blank column name")
    duplicates = sorted(column for column, count in Counter(columns).items() if count > 1)
    if duplicates:
        raise ValueError(f"K-12 source contains duplicate columns: {', '.join(duplicates)}")


def _normalize_grade(value: str) -> str:
    mapping = {
        "All Grades": "all",
        "All Grades K-12": "k12",
        "Pre-K": "pk",
        "Kindergarten": "k",
    }
    if value in mapping:
        return mapping[value]
    return re.sub(r"(st|nd|rd|th) Grade$", "", value)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")


def _clean(value: Any) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    return str(value).strip()


def _clean_code(value: Any, width: int) -> str | None:
    cleaned = _clean(value)
    if cleaned is None:
        return None
    if re.fullmatch(r"[0-9]+(?:\.0+)?", cleaned):
        return cleaned.split(".", maxsplit=1)[0].zfill(width)
    return cleaned


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()
