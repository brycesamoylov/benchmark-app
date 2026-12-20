"""Normalize portfolio assessment workbooks and expose deterministic trends."""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from pathlib import Path
from statistics import mean
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.orm import Session

from database.models import (
    AssessmentOrganizationMapping,
    AssessmentResult,
    AssessmentSourceKind,
    AssessmentTrendImport,
    DatasetVersion,
    District,
    HistoricalImport,
    ImportJob,
    StudentGroup,
)
from database.models.imports import ImportStatus
from packages.importers.demo_snapshot import DEMO_DATASET

DATASET = "assessment_trends"
IMPORTER = "assessment_trends_xlsx"
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_ERRORS = 100
HISTORICAL_HEADERS = {
    "School",
    "School Year",
    "M-STEP Math %",
    "M-STEP ELA %",
    "SAT Math %",
    "SAT ELA %",
    "PSAT Math %",
    "PSAT ELA %",
}
HISTORICAL_METRICS = {
    "M-STEP Math %": ("M-STEP", "Math", "All Grades"),
    "M-STEP ELA %": ("M-STEP", "ELA", "All Grades"),
    "SAT Math %": ("SAT", "Math", "11th Grade"),
    "SAT ELA %": ("SAT", "ELA", "11th Grade"),
    "PSAT Math %": ("PSAT", "Math", "8th Grade"),
    "PSAT ELA %": ("PSAT", "ELA", "8th Grade"),
}
METRIC_RE = re.compile(
    r"^(?P<kind>%|#) Met Benchmark (?P<assessment>.+?) - (?P<subject>.+?) \((?P<grade>.+?)\)$"
)
DISTRICT_CODE_RE = re.compile(r"\((\d{5})\)\s*$")
MISSING = {"", "--", "n/a", "na", "none", "null"}


@dataclass(slots=True)
class ParsedFact:
    source_key: str
    source_name: str
    source_code: str | None
    portfolio_school_id: str | None
    district_id: Any | None
    school_year: str
    assessment: str
    subject: str
    grade: str
    percent: Decimal | None
    count: int | None
    display: str | None
    status: str
    row: int
    statewide: bool = False
    count_display: str | None = None
    count_status: str = "unavailable"


@dataclass(slots=True)
class ParsedImport:
    filename: str
    checksum: str
    source_kind: AssessmentSourceKind | None = None
    source_rows: int = 0
    school_years: list[str] = field(default_factory=list)
    facts: list[ParsedFact] = field(default_factory=list)
    identities: list[dict[str, Any]] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_sheet: str | None = None


def ensure_schema(engine: Engine) -> None:
    """Safely upgrade old local reviewer databases that may not be Alembic-stamped."""
    tables = set(inspect(engine).get_table_names())
    if "assessment_results" in tables:
        columns = {item["name"] for item in inspect(engine).get_columns("assessment_results")}
        if "source_display_values" not in columns:
            with engine.begin() as connection:
                connection.execute(
                    text("ALTER TABLE assessment_results ADD COLUMN source_display_values JSON")
                )
    AssessmentTrendImport.__table__.create(engine, checkfirst=True)
    AssessmentOrganizationMapping.__table__.create(engine, checkfirst=True)


def parse_import(
    session: Session, content: bytes, filename: str, resolutions: dict[str, str] | None = None
) -> ParsedImport:
    checksum = hashlib.sha256(content).hexdigest()
    result = ParsedImport(filename=Path(filename).name, checksum=checksum)
    if not filename.casefold().endswith(".xlsx"):
        result.errors.append(_error(0, "file", "Use an .xlsx workbook"))
        return result
    if not content or len(content) > MAX_FILE_BYTES:
        result.errors.append(
            _error(
                0,
                "file",
                "The workbook is empty" if not content else "The workbook exceeds the 25 MB limit",
            )
        )
        return result
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception:
        result.errors.append(_error(0, "file", "The upload is not a readable Excel workbook"))
        return result
    portfolio = _portfolio(session)
    try:
        from packages.importers.aggregate_boundary import reject_student_fields

        for sheet in workbook.worksheets:
            try:
                reject_student_fields(
                    next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
                )
            except ValueError:
                result.errors.append(
                    _error(
                        1,
                        "headers",
                        "Student-level fields are not accepted. Supply aggregate-only data.",
                    )
                )
                return result
        if "all data" in workbook.sheetnames:
            headers = _headers(workbook["all data"])
            if len(headers) != len(set(headers)):
                result.errors.append(_error(1, "headers", "Duplicate column headers"))
                return result
            if HISTORICAL_HEADERS.issubset(set(headers)):
                result.source_kind = AssessmentSourceKind.HISTORICAL_PORTFOLIO
                result.source_sheet = "all data"
                _parse_historical(
                    session, workbook["all data"], headers, result, portfolio, resolutions or {}
                )
                return result
        if "Export" in workbook.sheetnames:
            headers = _headers(workbook["Export"])
            if len(headers) != len(set(headers)):
                result.errors.append(_error(1, "headers", "Duplicate column headers"))
                return result
            if {"Location", "School Year", "Report Category"}.issubset(set(headers)) and any(
                METRIC_RE.match(item) for item in headers
            ):
                result.source_kind = AssessmentSourceKind.STATEWIDE_DISTRICT
                result.source_sheet = "Export"
                _parse_statewide(
                    session, workbook["Export"], headers, result, portfolio, resolutions or {}
                )
                return result
        result.errors.append(
            _error(
                1,
                "headers",
                "The workbook is neither a supported historical portfolio file "
                "nor a statewide district export",
            )
        )
        return result
    finally:
        workbook.close()


def _parse_historical(
    session: Session,
    sheet: Any,
    headers: list[str],
    result: ParsedImport,
    portfolio: list[dict[str, Any]],
    resolutions: dict[str, str],
) -> None:
    by_name: dict[str, list[dict[str, Any]]] = {}
    for item in portfolio:
        by_name.setdefault(_normalize(item["name"]), []).append(item)
    persisted = _persisted_mappings(session, AssessmentSourceKind.HISTORICAL_PORTFOLIO)
    seen: set[tuple[str, str]] = set()
    years: set[str] = set()
    identities: dict[str, dict[str, Any]] = {}
    for row_number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
        if not any(value is not None and str(value).strip() for value in values):
            continue
        result.source_rows += 1
        source = dict(zip(headers, values, strict=False))
        name = str(source.get("School") or "").strip()
        normalized = _normalize(name)
        try:
            year = _school_year(source.get("School Year"))
        except ValueError as error:
            result.errors.append(_error(row_number, "School Year", str(error)))
            continue
        key = (normalized, year)
        if key in seen:
            result.errors.append(_error(row_number, "School", "Duplicate school/year record"))
            continue
        seen.add(key)
        years.add(year)
        match = _resolve_identity(normalized, None, by_name, persisted, resolutions, portfolio)
        identities.setdefault(normalized, {"source_key": normalized, "source_name": name, **match})
        if match["status"] != "matched":
            continue
        for column, (assessment, subject, grade) in HISTORICAL_METRICS.items():
            percent, display, status, error = _percent(
                source.get(column), legacy_suppression=assessment == "M-STEP"
            )
            if error:
                result.errors.append(_error(row_number, column, error))
                continue
            result.facts.append(
                ParsedFact(
                    normalized,
                    name,
                    None,
                    match["portfolio_school_id"],
                    match["district_id"],
                    year,
                    assessment,
                    subject,
                    grade,
                    percent,
                    None,
                    display,
                    status,
                    row_number,
                )
            )
    result.school_years = sorted(years)
    result.identities = list(identities.values())
    _append_identity_errors(result)
    if result.source_rows == 0:
        result.errors.append(_error(0, "file", "The workbook contains no data rows"))


def _parse_statewide(
    session: Session,
    sheet: Any,
    headers: list[str],
    result: ParsedImport,
    portfolio: list[dict[str, Any]],
    resolutions: dict[str, str],
) -> None:
    percent_columns: dict[str, tuple[str, str, str]] = {}
    count_columns: dict[tuple[str, str, str], str] = {}
    for header in headers:
        match = METRIC_RE.match(header)
        if not match:
            continue
        metric = (_assessment(match["assessment"]), _subject(match["subject"]), match["grade"])
        if match["kind"] == "%" and metric in percent_columns.values():
            result.errors.append(_error(1, header, "Duplicate assessment metric key"))
        elif match["kind"] == "%":
            percent_columns[header] = metric
        elif metric in count_columns:
            result.errors.append(_error(1, header, "Duplicate assessment count key"))
        else:
            count_columns[metric] = header
    if not percent_columns:
        result.errors.append(
            _error(1, "headers", "No percent-meeting-benchmark columns were found")
        )
        return
    by_code = {item["district_code"]: item for item in portfolio}
    by_name: dict[str, list[dict[str, Any]]] = {}
    for item in portfolio:
        by_name.setdefault(_normalize(item["name"]), []).append(item)
    persisted = _persisted_mappings(session, AssessmentSourceKind.STATEWIDE_DISTRICT)
    years: set[str] = set()
    seen: set[tuple[str, str]] = set()
    identities: dict[str, dict[str, Any]] = {}
    statewide_seen = False
    for row_number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
        if not any(value is not None and str(value).strip() for value in values):
            continue
        location = str(values[headers.index("Location")] or "").strip()
        if (
            not location
            or location.casefold().startswith("filter")
            or location.casefold().startswith("applied filter")
            or location.casefold().startswith("note")
        ):
            continue
        result.source_rows += 1
        source = dict(zip(headers, values, strict=False))
        if str(source.get("Report Category") or "").strip() != "All Students/Staff":
            result.errors.append(
                _error(row_number, "Report Category", "Expected All Students/Staff")
            )
            continue
        try:
            year = _school_year(source.get("School Year"))
        except ValueError as error:
            result.errors.append(_error(row_number, "School Year", str(error)))
            continue
        years.add(year)
        statewide = location.casefold() == "statewide"
        code_match = DISTRICT_CODE_RE.search(location)
        code = code_match.group(1) if code_match else None
        name = DISTRICT_CODE_RE.sub("", location).strip()
        if statewide:
            if statewide_seen:
                result.errors.append(_error(row_number, "Location", "Duplicate statewide record"))
                continue
            statewide_seen = True
            match = {
                "status": "matched",
                "portfolio_school_id": None,
                "district_id": None,
                "match_method": "statewide",
            }
            source_key = "statewide"
        elif code not in by_code:
            continue
        else:
            source_key = code or _normalize(name)
            match = _resolve_identity(
                _normalize(name), code, by_name, persisted, resolutions, portfolio
            )
            identities[source_key] = {
                "source_key": source_key,
                "source_name": name,
                "source_code": code,
                **match,
            }
            if match["status"] != "matched":
                continue
        duplicate = (source_key, year)
        if duplicate in seen:
            result.errors.append(
                _error(row_number, "Location", "Duplicate organization/year record")
            )
            continue
        seen.add(duplicate)
        for column, (assessment, subject, grade) in percent_columns.items():
            percent, display, status, error = _percent(source.get(column))
            if error:
                result.errors.append(_error(row_number, column, error))
                continue
            count, count_display, count_status, count_error = _count(
                source.get(count_columns.get((assessment, subject, grade)))
            )
            if count_error:
                result.errors.append(
                    _error(row_number, count_columns[(assessment, subject, grade)], count_error)
                )
                continue
            fact = ParsedFact(
                source_key,
                name,
                code,
                match["portfolio_school_id"],
                match["district_id"],
                year,
                assessment,
                subject,
                grade,
                percent,
                count,
                display,
                status,
                row_number,
                statewide,
            )
            fact.count_display = count_display
            fact.count_status = count_status
            result.facts.append(fact)
    result.school_years = sorted(years)
    result.identities = list(identities.values())
    if len(years) > 1:
        result.errors.append(
            _error(0, "School Year", "A statewide export must contain exactly one school year")
        )
    _append_identity_errors(result)
    if not statewide_seen:
        result.errors.append(_error(0, "Location", "The statewide row is missing"))


def _resolve_identity(
    normalized: str,
    code: str | None,
    by_name: dict[str, list[dict[str, Any]]],
    persisted: dict[str, dict[str, Any]],
    resolutions: dict[str, str],
    portfolio: list[dict[str, Any]],
) -> dict[str, Any]:
    if code:
        found = next((item for item in portfolio if item["district_code"] == code), None)
        if found:
            return _match(found, "exact_code")
    source_key = code or normalized
    requested = resolutions.get(source_key) or resolutions.get(normalized)
    if requested:
        found = next((item for item in portfolio if item["id"] == requested), None)
        if found:
            return _match(found, "manual")
    if source_key in persisted and persisted[source_key]["status"] == "matched":
        return persisted[source_key]
    candidates = by_name.get(normalized, [])
    if len(candidates) == 1:
        return _match(candidates[0], "exact_name")
    return {
        "status": "ambiguous" if candidates else "unmatched",
        "portfolio_school_id": None,
        "district_id": None,
        "match_method": "none",
    }


def _match(item: dict[str, Any], method: str) -> dict[str, Any]:
    return {
        "status": "matched",
        "portfolio_school_id": item["id"],
        "district_id": item["district_id"],
        "match_method": method,
    }


def _append_identity_errors(result: ParsedImport) -> None:
    for item in result.identities:
        if item["status"] != "matched":
            result.errors.append(
                _error(
                    0,
                    "organization",
                    f"{item['source_name']} is {item['status']}; "
                    "confirm a portfolio mapping before Apply",
                )
            )
    result.errors = result.errors[:MAX_ERRORS]


def preview_import(
    session: Session, content: bytes, filename: str, resolutions: dict[str, str] | None = None
) -> dict[str, Any]:
    parsed = parse_import(session, content, filename, resolutions)
    existing = session.scalar(
        select(AssessmentTrendImport).where(AssessmentTrendImport.checksum == parsed.checksum)
    )
    matched = {
        item["portfolio_school_id"] for item in parsed.identities if item["status"] == "matched"
    }
    statuses = {
        key: sum(fact.status == key for fact in parsed.facts)
        for key in ("reported", "suppressed", "qualified", "unavailable")
    }
    expected = len(_portfolio(session))
    can_apply = parsed.source_kind is not None and not parsed.errors and len(matched) == expected
    return {
        "filename": parsed.filename,
        "checksum": parsed.checksum,
        "source_kind": parsed.source_kind.value if parsed.source_kind else None,
        "source_sheet": parsed.source_sheet,
        "school_years": parsed.school_years,
        "source_rows": parsed.source_rows,
        "normalized_records": len(parsed.facts),
        "portfolio": {"matched": len(matched), "expected": expected},
        "statewide_included": any(item.statewide for item in parsed.facts),
        "statuses": statuses,
        "mappings": parsed.identities[:50],
        "errors": parsed.errors,
        "warnings": parsed.warnings,
        "already_imported": existing is not None and existing.removed_at is None,
        "restorable": existing is not None and existing.removed_at is not None,
        "can_apply": can_apply,
    }


def apply_import(
    session: Session,
    content: bytes,
    filename: str,
    expected_checksum: str,
    archive_root: Path,
    resolutions: dict[str, str] | None = None,
) -> dict[str, Any]:
    preview = preview_import(session, content, filename, resolutions)
    if preview["checksum"] != expected_checksum:
        raise ValueError("The selected file changed after Preview; preview it again")
    if not preview["can_apply"]:
        raise ValueError("Resolve every identity and validation error before Apply")
    existing = session.scalar(
        select(AssessmentTrendImport).where(AssessmentTrendImport.checksum == expected_checksum)
    )
    now = datetime.now(UTC)
    if existing:
        if existing.removed_at is None:
            raise ValueError("This exact workbook has already been imported")
        existing.removed_at = None
        existing.applied_at = now
        session.commit()
        return {"status": "restored", "import_id": str(existing.id), **preview}
    parsed = parse_import(session, content, filename, resolutions)
    assert parsed.source_kind
    archive_root.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name.replace("/", "_").replace("\\", "_")
    archive_path = archive_root / f"{parsed.checksum[:12]}-{safe_name}"
    if not archive_path.exists():
        archive_path.write_bytes(content)
    version = DatasetVersion(
        dataset=DATASET,
        version=parsed.checksum[:12],
        school_year=parsed.school_years[0] if len(parsed.school_years) == 1 else None,
        source=safe_name,
        checksum=parsed.checksum,
        imported_at=now,
        row_count=len(parsed.facts),
        metadata_json={
            "source_kind": parsed.source_kind.value,
            "school_years": parsed.school_years,
            "source_sheet": parsed.source_sheet,
            "validation_status": "validated",
        },
    )
    session.add(version)
    session.flush()
    batch = AssessmentTrendImport(
        dataset_version_id=version.id,
        source_kind=parsed.source_kind,
        original_filename=safe_name,
        checksum=parsed.checksum,
        school_years=parsed.school_years,
        source_rows=parsed.source_rows,
        normalized_records=len(parsed.facts),
        portfolio_matched=preview["portfolio"]["matched"],
        portfolio_expected=preview["portfolio"]["expected"],
        statewide_included=preview["statewide_included"],
        preview_summary={"statuses": preview["statuses"]},
        applied_at=now,
    )
    session.add(batch)
    session.add(
        HistoricalImport(
            dataset_version_id=version.id,
            storage_path=str(archive_path),
            original_filename=safe_name,
            checksum=parsed.checksum,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            byte_size=len(content),
            archived_at=now,
        )
    )
    session.add(
        ImportJob(
            dataset_version_id=version.id,
            importer_name=IMPORTER,
            status=ImportStatus.SUCCEEDED,
            started_at=now,
            completed_at=now,
            rows_read=parsed.source_rows,
            rows_written=len(parsed.facts),
            rows_rejected=0,
            details={
                "source_kind": parsed.source_kind.value,
                "portfolio_matched": batch.portfolio_matched,
            },
        )
    )
    all_students = session.scalar(select(StudentGroup).where(StudentGroup.code == "all_students"))
    if all_students is None:
        all_students = StudentGroup(
            code="all_students", name="All Students", category="all_students", active=True
        )
        session.add(all_students)
        session.flush()
    for fact in parsed.facts:
        identity = (
            f"{fact.source_key}|{fact.school_year}|{fact.assessment}|{fact.subject}|{fact.grade}"
        )
        session.add(
            AssessmentResult(
                dataset_version_id=version.id,
                school_id=None,
                district_id=fact.district_id,
                isd_id=None,
                student_group_id=all_students.id,
                school_code=None,
                district_code=fact.source_code,
                isd_code=None,
                reporting_scope="statewide" if fact.statewide else "district",
                source_entity_type="Assessment Trends academy district",
                school_year=fact.school_year,
                source_record_key=hashlib.sha256(identity.encode()).hexdigest(),
                source_row_number=fact.row,
                suppression_code=(
                    fact.display if fact.status in {"suppressed", "qualified"} else None
                ),
                source_value_statuses={
                    "percent_proficient": fact.status,
                    "proficient_count": fact.count_status,
                },
                assessment_name=fact.assessment,
                subject=fact.subject,
                grade_level=fact.grade,
                tested_count=None,
                proficient_count=fact.count,
                participation_rate=None,
                average_scale_score=None,
                percent_proficient=fact.percent,
                performance_level=None,
                source_display_values={
                    "percent_proficient": fact.display or "",
                    "proficient_count": fact.count_display or "",
                },
            )
        )
    for item in parsed.identities:
        mapping = session.scalar(
            select(AssessmentOrganizationMapping).where(
                AssessmentOrganizationMapping.source_kind == parsed.source_kind,
                AssessmentOrganizationMapping.source_key == item["source_key"],
            )
        )
        if mapping is None:
            mapping = AssessmentOrganizationMapping(
                source_kind=parsed.source_kind,
                source_key=item["source_key"],
                source_name=item["source_name"],
                source_code=item.get("source_code"),
                normalized_name=_normalize(item["source_name"]),
                district_id=item["district_id"],
                portfolio_school_id=item["portfolio_school_id"],
                match_method=item["match_method"],
                status=item["status"],
                manually_confirmed=item["match_method"] == "manual",
            )
            session.add(mapping)
    session.commit()
    return {"status": "applied", "import_id": str(batch.id), **preview}


def import_history(session: Session) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(AssessmentTrendImport).order_by(AssessmentTrendImport.applied_at.desc()).limit(100)
    ).all()
    active = {
        (row.source_kind, year): _active_import(session, row.source_kind, year)
        for row in rows
        for year in row.school_years
    }
    return [
        {
            "id": str(row.id),
            "source_kind": row.source_kind.value,
            "filename": row.original_filename,
            "checksum": row.checksum[:12],
            "school_years": row.school_years,
            "source_rows": row.source_rows,
            "normalized_records": row.normalized_records,
            "portfolio_matched": row.portfolio_matched,
            "portfolio_expected": row.portfolio_expected,
            "applied_at": row.applied_at,
            "removed_at": row.removed_at,
            "status": (
                "removed"
                if row.removed_at
                else (
                    "active"
                    if any(
                        active[(row.source_kind, year)]
                        and active[(row.source_kind, year)].id == row.id
                        for year in row.school_years
                    )
                    else "superseded"
                )
            ),
            "can_remove": row.removed_at is None,
        }
        for row in rows
    ]


def remove_import(session: Session, import_id: Any) -> dict[str, Any]:
    batch = session.get(AssessmentTrendImport, import_id)
    if batch is None:
        raise LookupError("Assessment import was not found")
    if batch.removed_at is None:
        batch.removed_at = datetime.now(UTC)
        session.commit()
    return {"status": "removed", "school_years": batch.school_years}


def source_path(session: Session, import_id: Any) -> tuple[Path, str]:
    batch = session.get(AssessmentTrendImport, import_id)
    if batch is None:
        raise LookupError("Assessment import was not found")
    archive = session.scalar(
        select(HistoricalImport).where(
            HistoricalImport.dataset_version_id == batch.dataset_version_id
        )
    )
    if archive is None or not Path(archive.storage_path).is_file():
        raise LookupError("The archived source is unavailable")
    return Path(archive.storage_path), archive.original_filename


def update_mapping(
    session: Session, source_kind: str, source_key: str, portfolio_school_id: str
) -> dict[str, Any]:
    kind = AssessmentSourceKind(source_kind)
    portfolio = _portfolio(session)
    item = next((row for row in portfolio if row["id"] == portfolio_school_id), None)
    if item is None:
        raise LookupError("Portfolio school was not found")
    mapping = session.scalar(
        select(AssessmentOrganizationMapping).where(
            AssessmentOrganizationMapping.source_kind == kind,
            AssessmentOrganizationMapping.source_key == source_key,
        )
    )
    if mapping is None:
        mapping = AssessmentOrganizationMapping(
            source_kind=kind,
            source_key=source_key,
            source_name=source_key,
            source_code=source_key if source_key.isdigit() else None,
            normalized_name=_normalize(source_key),
            match_method="manual",
            status="matched",
            manually_confirmed=True,
        )
        session.add(mapping)
    mapping.district_id = item["district_id"]
    mapping.portfolio_school_id = item["id"]
    mapping.match_method = "manual"
    mapping.status = "matched"
    mapping.manually_confirmed = True
    session.commit()
    return {"status": "saved", "source_key": source_key, "portfolio_school_id": portfolio_school_id}


def context_response(session: Session, can_manage: bool) -> dict[str, Any]:
    portfolio = _portfolio(session)
    facts = _resolved_facts(session)
    combinations = sorted(
        {(row["assessment"], row["subject"], row["grade"]) for row in facts.values()}
    )
    return {
        "can_manage": can_manage,
        "years": sorted({key[1] for key in facts}, reverse=True),
        "schools": [
            {"id": item["id"], "name": item["name"], "district_code": item["district_code"]}
            for item in portfolio
        ],
        "metrics": [{"assessment": a, "subject": s, "grade": g} for a, s, g in combinations],
        "history": import_history(session) if can_manage else [],
    }


def comparison_response(
    session: Session,
    assessment: str = "M-STEP",
    subject: str = "Math",
    grade: str = "All Grades",
    start_year: str | None = None,
    end_year: str | None = None,
    school_ids: list[str] | None = None,
    period: str = "latest",
) -> dict[str, Any]:
    portfolio = _portfolio(session)
    selected = [item for item in portfolio if not school_ids or item["id"] in school_ids]
    resolved = _resolved_facts(session)
    years = sorted(
        {
            key[1]
            for key, row in resolved.items()
            if row["assessment"] == assessment
            and row["subject"] == subject
            and row["grade"] == grade
        }
    )
    if not years:
        return {
            "selection": {
                "assessment": assessment,
                "subject": subject,
                "grade": grade,
                "start_year": start_year,
                "end_year": end_year,
            },
            "available_years": [],
            "years": [],
            "rows": [],
            "summary": None,
            "charts": {"year_bars": [], "ranking": [], "change": []},
        }
    warnings = []
    default_start = years[-2] if period == "latest" and len(years) > 1 else years[0]
    start = start_year if start_year in years else default_start
    end = end_year if end_year in years else years[-1]
    for label, requested in (("Start", start_year), ("End", end_year)):
        if requested and requested not in years:
            warnings.append(f"{label} year {requested} is unavailable for this measure.")
    first, last = sorted((years.index(start), years.index(end)))
    chosen = years[first : last + 1]
    start, end = chosen[0], chosen[-1]
    latest_imported_year = max(key[1] for key in resolved)
    if years[-1] != latest_imported_year:
        warnings.append(
            f"Latest available results for this measure are {years[-1]}; "
            f"no {latest_imported_year} results are imported."
        )
    rows = []
    for school in selected:
        values = {}
        for year in chosen:
            item = resolved.get((school["id"], year, assessment, subject, grade))
            values[year] = _value_json(item)
        a, b = values[start]["numeric"], values[end]["numeric"]
        change = round(b - a, 2) if start != end and a is not None and b is not None else None

        def history_change(first_year: str, last_year: str, school_id: str) -> float | None:
            before = resolved.get((school_id, first_year, assessment, subject, grade))
            after = resolved.get((school_id, last_year, assessment, subject, grade))
            if (
                first_year == last_year
                or not before
                or not after
                or before["numeric"] is None
                or after["numeric"] is None
            ):
                return None
            return round(after["numeric"] - before["numeric"], 2)

        rows.append(
            {
                "school_id": school["id"],
                "school_name": school["name"],
                "district_code": school["district_code"],
                "values": values,
                "change": change,
                "latest_year_change": history_change(years[-2], years[-1], school["id"])
                if len(years) > 1
                else None,
                "full_period_change": history_change(years[0], years[-1], school["id"]),
            }
        )
    averages = {
        year: {
            "value": round(mean(nums), 2) if nums else None,
            "reported_schools": len(nums),
            "total_schools": len(rows),
        }
        for year in chosen
        for nums in [
            [
                row["values"][year]["numeric"]
                for row in rows
                if row["values"][year]["numeric"] is not None
            ]
        ]
    }
    changes = [row for row in rows if row["change"] is not None]
    fixed_cohort = [
        row for row in rows if all(row["values"][year]["numeric"] is not None for year in chosen)
    ]
    ordered = sorted(changes, key=lambda row: row["change"])
    summary = {
        "portfolio_averages": averages,
        "improving": sum(row["change"] > 0 for row in changes),
        "declining": sum(row["change"] < 0 for row in changes),
        "unchanged": sum(row["change"] == 0 for row in changes),
        "paired_schools": len(changes),
        "average_endpoint_change": (
            round(mean(row["change"] for row in changes), 2) if changes else None
        ),
        "comparable_trend": {
            "schools": len(fixed_cohort),
            "values": {
                year: round(mean(row["values"][year]["numeric"] for row in fixed_cohort), 2)
                if fixed_cohort
                else None
                for year in chosen
            },
        },
        "largest_improvement": ordered[-1] if ordered else None,
        "largest_decline": ordered[0] if ordered else None,
    }
    return {
        "selection": {
            "assessment": assessment,
            "subject": subject,
            "grade": grade,
            "start_year": start,
            "end_year": end,
        },
        "available_years": years,
        "warnings": warnings,
        "years": chosen,
        "rows": rows,
        "summary": summary,
        "charts": {
            "year_bars": [
                {
                    "school": row["school_name"],
                    "values": [row["values"][year]["numeric"] for year in chosen],
                }
                for row in rows
            ],
            "ranking": sorted(
                [
                    {"school": row["school_name"], "value": row["values"][end]["numeric"]}
                    for row in rows
                    if row["values"][end]["numeric"] is not None
                ],
                key=lambda item: item["value"],
                reverse=True,
            ),
            "change": sorted(
                [{"school": row["school_name"], "value": row["change"]} for row in changes],
                key=lambda item: item["value"],
                reverse=True,
            ),
        },
    }


def school_response(session: Session, school_id: str) -> dict[str, Any]:
    school = next((item for item in _portfolio(session) if item["id"] == school_id), None)
    if school is None:
        raise LookupError("Portfolio school was not found")
    facts = [row for key, row in _resolved_facts(session).items() if key[0] == school_id]
    facts.sort(
        key=lambda row: (row["assessment"], row["subject"], row["grade"], row["school_year"])
    )
    return {
        "school": {
            "id": school["id"],
            "name": school["name"],
            "district_code": school["district_code"],
        },
        "facts": [
            {
                **{
                    key: row[key]
                    for key in (
                        "school_year",
                        "assessment",
                        "subject",
                        "grade",
                        "source_kind",
                        "source_filename",
                    )
                },
                "value": _value_json(row),
            }
            for row in facts
        ],
    }


def export_csv(data: dict[str, Any]) -> bytes:
    output = StringIO()
    writer = csv.writer(output)
    years = data["years"]
    selection = data["selection"]
    writer.writerow(
        [
            "Benchmark Assessment Trends",
            f"{selection['assessment']} {selection['subject']} {selection['grade']}",
        ]
    )
    writer.writerow(
        [
            "School",
            "District Code",
            *[f"{year} Display" for year in years],
            *[f"{year} Numeric Percent" for year in years],
            f"{selection['start_year']} to {selection['end_year']} change (percentage points)",
            f"Latest available change ({' to '.join(data['available_years'][-2:])}, "
            "percentage points)",
            f"Full-period change ({data['available_years'][0] if data['available_years'] else ''} "
            f"to {data['available_years'][-1] if data['available_years'] else ''}, "
            "percentage points)",
        ]
    )
    for row in data["rows"]:
        writer.writerow(
            [
                row["school_name"],
                row["district_code"],
                *[
                    (
                        row["values"][year]["display"]
                        if row["values"][year]["status"] != "unavailable"
                        else ""
                    )
                    for year in years
                ],
                *[
                    (
                        row["values"][year]["numeric"]
                        if row["values"][year]["numeric"] is not None
                        else ""
                    )
                    for year in years
                ],
                row["change"] if row["change"] is not None else "",
                row["latest_year_change"] if row["latest_year_change"] is not None else "",
                row["full_period_change"] if row["full_period_change"] is not None else "",
            ]
        )
    return ("\ufeff" + output.getvalue()).encode("utf-8")


def _resolved_facts(session: Session) -> dict[tuple[str, str, str, str, str], dict[str, Any]]:
    portfolio = _portfolio(session)
    active_core_id = session.scalar(
        select(DatasetVersion.id)
        .where(DatasetVersion.dataset == DEMO_DATASET)
        .order_by(DatasetVersion.imported_at.desc())
        .limit(1)
    )
    district_to_school = {item["district_id"]: item["id"] for item in portfolio}
    versions = {row.id: row for row in session.scalars(select(DatasetVersion)).all()}
    batches = session.scalars(
        select(AssessmentTrendImport)
        .where(AssessmentTrendImport.removed_at.is_(None))
        .order_by(AssessmentTrendImport.applied_at.desc())
    ).all()
    allowed_versions: dict[tuple[AssessmentSourceKind, str], Any] = {}
    import_by_version = {row.dataset_version_id: row for row in batches}
    for batch in batches:
        for year in batch.school_years:
            allowed_versions.setdefault((batch.source_kind, year), batch.dataset_version_id)
    rows = session.scalars(
        select(AssessmentResult)
        .join(StudentGroup, AssessmentResult.student_group_id == StudentGroup.id)
        .where(
            AssessmentResult.reporting_scope.in_(["district", "statewide"]),
            StudentGroup.code == "all_students",
        )
    ).all()
    resolved: dict[tuple[str, str, str, str, str], tuple[int, datetime, dict[str, Any]]] = {}
    for fact in rows:
        if fact.district_id not in district_to_school:
            continue
        version = versions.get(fact.dataset_version_id)
        batch = import_by_version.get(fact.dataset_version_id)
        priority = 0
        applied = (
            version.imported_at
            if version and version.imported_at
            else datetime.min.replace(tzinfo=UTC)
        )
        source_kind = "official_k12"
        filename = version.source if version else "Official state source"
        if batch:
            if (
                allowed_versions.get((batch.source_kind, fact.school_year))
                != fact.dataset_version_id
            ):
                continue
            priority = 3 if batch.source_kind == AssessmentSourceKind.STATEWIDE_DISTRICT else 1
            source_kind = batch.source_kind.value
            filename = batch.original_filename
            applied = batch.applied_at
        elif version and version.dataset == DEMO_DATASET:
            if version.id != active_core_id:
                continue
            priority = 2
            if (version.metadata_json or {}).get("mi_school_data_fields"):
                import hashlib
                from packages.mi_school_data.service import _identity

                key_fields = {
                    column.key: getattr(fact, column.key)
                    for column in AssessmentResult.__table__.columns
                }
                source = version.metadata_json["mi_school_data_fields"].get(
                    hashlib.sha256(
                        repr(_identity("assessment_results", key_fields)).encode()
                    ).hexdigest()
                    + ":percent_proficient"
                )
                if source:
                    priority = 4
                    filename = source["filename"]
                    applied = datetime.fromisoformat(source["imported_at"])
        else:
            continue
        metric = (
            _assessment(fact.assessment_name),
            _subject(fact.subject),
            {"all": "All Grades", "8": "8th Grade", "11": "11th Grade"}.get(
                fact.grade_level, fact.grade_level or "All Grades"
            ),
        )
        if metric not in {
            ("M-STEP", "ELA", "All Grades"),
            ("M-STEP", "Math", "All Grades"),
            ("M-STEP", "Science", "All Grades"),
            ("M-STEP", "Social Studies", "All Grades"),
            ("PSAT", "ELA", "8th Grade"),
            ("PSAT", "Math", "8th Grade"),
            ("SAT", "ELA", "11th Grade"),
            ("SAT", "Math", "11th Grade"),
        }:
            continue
        key = (district_to_school[fact.district_id], fact.school_year, *metric)
        row = {
            "district_code": fact.district_code,
            "source_row_number": fact.source_row_number,
            "school_year": fact.school_year,
            "assessment": key[2],
            "subject": key[3],
            "grade": key[4],
            "numeric": (
                float(fact.percent_proficient) if fact.percent_proficient is not None else None
            ),
            "status": (fact.source_value_statuses or {}).get(
                "percent_proficient",
                "reported" if fact.percent_proficient is not None else "unavailable",
            ),
            "display": (fact.source_display_values or {}).get("percent_proficient")
            or fact.suppression_code,
            "count": fact.proficient_count,
            "source_kind": source_kind,
            "source_filename": filename,
        }
        current = resolved.get(key)
        marker = (fact.source_value_statuses or {}).get("percent_proficient")
        if source_kind == "official_k12" and marker:
            row["status"] = "qualified" if marker.endswith("%") else "suppressed"
            row["display"] = marker
        if current is None or (priority, applied) > (current[0], current[1]):
            resolved[key] = (priority, applied, row)
    return {key: value[2] for key, value in resolved.items()}


def latest_school_assessment(
    session: Session, school_id: str, subject: str = "Math", school_year: str | None = None
) -> dict[str, Any]:
    """Exact selected year, defaulting to latest; never substitute an older result."""
    school = next(
        (s for s in _portfolio(session) if s["id"] == school_id or s["district_code"] == school_id),
        None,
    )
    if school is None:
        raise LookupError("Portfolio school not found")
    school_id = school["id"]
    facts = _resolved_facts(session)
    years = sorted({k[1] for k in facts if k[2] == "M-STEP" and k[4] == "All Grades"})
    year = school_year if school_year is not None else years[-1] if years else None
    values = {
        s: _value_json(facts.get((school_id, year, "M-STEP", s, "All Grades")))
        for s in ("ELA", "Math")
    }
    nums = [
        r["numeric"]
        for k, r in facts.items()
        if k[1:] == (year, "M-STEP", subject, "All Grades") and r["numeric"] is not None
    ]
    batch = _active_import(session, AssessmentSourceKind.STATEWIDE_DISTRICT, year) if year else None
    state = None
    if batch:
        source = session.scalar(
            select(AssessmentResult).where(
                AssessmentResult.dataset_version_id == batch.dataset_version_id,
                AssessmentResult.reporting_scope == "statewide",
                AssessmentResult.assessment_name == "M-STEP",
                AssessmentResult.subject == subject,
                AssessmentResult.grade_level == "All Grades",
            )
        )
        if source:
            state = {
                "numeric": float(source.percent_proficient)
                if source.percent_proficient is not None
                else None,
                "status": (source.source_value_statuses or {}).get(
                    "percent_proficient", "unavailable"
                ),
                "display": (source.source_display_values or {}).get("percent_proficient"),
                "count": source.proficient_count,
                "source_kind": "statewide_district",
                "source_filename": batch.original_filename,
                "assessment": "M-STEP",
                "subject": subject,
                "grade": "All Grades",
                "school_year": year,
            }
    if year:
        # A core statewide result is usable only for this exact year and group.
        pair = session.execute(
            select(AssessmentResult, DatasetVersion)
            .join(DatasetVersion, AssessmentResult.dataset_version_id == DatasetVersion.id)
            .join(StudentGroup, AssessmentResult.student_group_id == StudentGroup.id)
            .where(
                DatasetVersion.dataset == DEMO_DATASET,
                AssessmentResult.school_year == year,
                AssessmentResult.reporting_scope == "statewide",
                AssessmentResult.assessment_name == "M-STEP",
                AssessmentResult.subject == subject,
                AssessmentResult.grade_level.in_(["all", "All Grades"]),
                StudentGroup.code == "all_students",
            )
            .order_by(DatasetVersion.imported_at.desc())
            .limit(1)
        ).first()
        if pair:
            source, version = pair
            import hashlib
            from packages.mi_school_data.service import _identity

            key_fields = {
                column.key: getattr(source, column.key)
                for column in AssessmentResult.__table__.columns
            }
            field_source = (
                (version.metadata_json or {})
                .get("mi_school_data_fields", {})
                .get(
                    hashlib.sha256(
                        repr(_identity("assessment_results", key_fields)).encode()
                    ).hexdigest()
                    + ":percent_proficient"
                )
            )
            marker = source.suppression_code or (source.source_value_statuses or {}).get(
                "percent_proficient"
            )
            status = (
                "reported"
                if source.percent_proficient is not None
                else "qualified"
                if marker and marker.endswith("%")
                else "suppressed"
                if marker in {"*", "**", "<10", "suppressed"}
                else "unavailable"
            )
            if state is None or field_source:
                state = {
                    "numeric": float(source.percent_proficient)
                    if source.percent_proficient is not None
                    else None,
                    "status": status,
                    "display": marker if status in {"suppressed", "qualified"} else None,
                    "count": source.proficient_count,
                    "source_kind": "core_snapshot",
                    "source_filename": field_source["filename"] if field_source else version.source,
                    "assessment": "M-STEP",
                    "subject": subject,
                    "grade": "All Grades",
                    "school_year": year,
                }
    return {
        "year": year,
        "subject": subject,
        "values": values,
        "portfolio_average": round(mean(nums), 2) if nums else None,
        "reporting_schools": len(nums),
        "michigan": _value_json(state),
    }


def _active_import(
    session: Session, kind: AssessmentSourceKind, year: str
) -> AssessmentTrendImport | None:
    rows = session.scalars(
        select(AssessmentTrendImport)
        .where(
            AssessmentTrendImport.source_kind == kind, AssessmentTrendImport.removed_at.is_(None)
        )
        .order_by(AssessmentTrendImport.applied_at.desc())
    ).all()
    return next((row for row in rows if year in row.school_years), None)


def _portfolio(session: Session) -> list[dict[str, Any]]:
    version = session.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.dataset == DEMO_DATASET)
        .order_by(DatasetVersion.imported_at.desc())
        .limit(1)
    )
    if version is None:
        raise RuntimeError("The portfolio snapshot is not available")
    configured = list((version.metadata_json or {}).get("portfolio", []))
    district_rows = {row.district_code: row for row in session.scalars(select(District)).all()}
    grouped: dict[str, dict[str, Any]] = {}
    for item in configured:
        source_id = str(item["portfolio_school_id"])
        code = str(item["district_code"]).zfill(5)
        district = district_rows.get(code)
        if district is None:
            continue
        current = grouped.get(source_id)
        candidate = {
            "id": source_id,
            "name": str(item.get("portfolio_school_name") or district.name),
            "district_code": code,
            "district_id": district.id,
            "district_name": district.name,
            "display_order": int(item.get("display_order", 999999)),
        }
        if current and current["district_code"] != code:
            raise RuntimeError(f"Portfolio academy {source_id} spans multiple districts")
        grouped[source_id] = candidate
    return sorted(grouped.values(), key=lambda item: (item["display_order"], item["name"]))


def _persisted_mappings(session: Session, kind: AssessmentSourceKind) -> dict[str, dict[str, Any]]:
    return {
        row.source_key: {
            "status": row.status,
            "portfolio_school_id": row.portfolio_school_id,
            "district_id": row.district_id,
            "match_method": row.match_method,
        }
        for row in session.scalars(
            select(AssessmentOrganizationMapping).where(
                AssessmentOrganizationMapping.source_kind == kind
            )
        ).all()
    }


def _headers(sheet: Any) -> list[str]:
    return [
        str(value).strip() if value is not None else ""
        for value in next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
    ]


def _school_year(value: Any) -> str:
    text_value = str(value or "").strip()
    match = re.fullmatch(r"(20\d{2})\s*[-–]\s*(20)?(\d{2})", text_value)
    if not match or int(match.group(3)) != (int(match.group(1)) + 1) % 100:
        raise ValueError("School year must look like 2024-25 or 2024-2025")
    return f"{match.group(1)}-{int(match.group(3)):02d}"


def _percent(
    value: Any, legacy_suppression: bool = False
) -> tuple[Decimal | None, str | None, str, str | None]:
    raw = "" if value is None else str(value).strip()
    folded = raw.casefold()
    if folded in MISSING:
        return None, None, "unavailable", None
    if raw.startswith("<") or raw.startswith(">") or raw in {"*", "**"}:
        return None, raw, "qualified" if raw[0] in "<>" else "suppressed", None
    try:
        number = Decimal(raw.rstrip("%").replace(",", ""))
    except InvalidOperation:
        return None, raw, "invalid", f"Malformed percentage {raw!r}"
    if "%" not in raw and number <= 1:
        number *= 100
    if number < 0 or number > 100:
        return None, raw, "invalid", "Percentage must be between 0 and 100"
    display = f"{number.normalize()}%"
    if legacy_suppression and number == Decimal("2.5"):
        return None, display, "suppressed", None
    return number, display, "reported", None


def _count(value: Any) -> tuple[int | None, str | None, str, str | None]:
    raw = "" if value is None else str(value).strip()
    if raw.casefold() in MISSING or raw.startswith("<") or raw in {"*", "**"}:
        return None, raw or None, "unavailable" if not raw else "suppressed", None
    try:
        number = Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None, raw, "invalid", f"Malformed count {raw!r}"
    if number < 0 or number != number.to_integral_value():
        return None, raw, "invalid", "Count must be a nonnegative whole number"
    return int(number), raw, "reported", None


def _normalize(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _assessment(value: str) -> str:
    compact = value.upper().replace("MSTEP", "M-STEP").replace("PSAT 8", "PSAT")
    return (
        "M-STEP"
        if "M-STEP" in compact
        else "PSAT"
        if "PSAT" in compact
        else "SAT"
        if "SAT" in compact
        else value.strip()
    )


def _subject(value: str) -> str:
    folded = value.casefold().strip()
    return (
        "ELA"
        if folded in {"ela", "english language arts"}
        else (
            "Math"
            if folded in {"math", "mathematics"}
            else (
                "Social Studies"
                if folded in {"social studies", "social science"}
                else "Science"
                if folded == "science"
                else value.strip()
            )
        )
    )


def _value_json(row: dict[str, Any] | None) -> dict[str, Any]:
    if row is None:
        return {
            "numeric": None,
            "display": "—",
            "status": "unavailable",
            "count": None,
            "source_kind": None,
            "source_filename": None,
            "availability_kind": "missing_result",
            "explanation": "No matching district result is loaded for this assessment, subject, grade and school year. Import the corresponding MI School Data district export or historical portfolio workbook. This does not establish suppression or grade applicability.",
        }
    numeric = row["numeric"]
    status = row["status"]
    display = row["display"] or (f"{numeric:g}%" if numeric is not None else "—")
    if status == "suppressed" and row["display"] in {"2.5%", "0.025"}:
        display = "<5%"
    return {
        "numeric": numeric,
        "display": display,
        "status": status,
        "count": row["count"],
        "source_kind": row["source_kind"],
        "source_filename": row["source_filename"],
        "availability_kind": "source_unavailable" if status == "unavailable" else status,
        "explanation": assessment_explanation(row),
    }


def assessment_explanation(row: dict[str, Any]) -> str:
    """Explain source evidence without guessing a reason for an absent score."""
    context = f"{row.get('assessment', 'Assessment')} {row.get('subject', '')} · {row.get('grade', '')} · {row.get('school_year', '')}"
    source = row.get("source_filename") or "Imported assessment source"
    identity = f" District code {row['district_code']}." if row.get("district_code") else ""
    status = row["status"]
    if status == "suppressed":
        detail = f"The source withholds this result ({row.get('display') or 'suppression marker'}). It may protect a small group or prevent disclosure; this record does not establish the exact reason or student count. No exact value is inferred."
    elif status == "qualified":
        detail = f"The source reports a bounded result ({row.get('display') or 'range'}), not an exact percentage. It is excluded from averages and changes."
    elif status == "unavailable":
        detail = "A matching source record exists, but its percentage cell is blank or an unavailable placeholder. This is not classified as suppression. A corrected or more complete source export is needed; the file does not explain why it lacks a score."
    else:
        detail = "Reported percentage from the matching source record."
    return f"{context}. Source: {source}.{identity} {detail}"


def _error(row: int, field: str, message: str) -> dict[str, Any]:
    return {"row": row, "field": field, "message": message}
