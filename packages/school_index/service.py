"""Import statewide School Index workbooks and expose portfolio-only analytics."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from statistics import median
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel
from sqlalchemy import Engine, inspect, or_, select, text, tuple_
from sqlalchemy.orm import Session

from database.models import (
    DatasetVersion,
    District,
    HistoricalImport,
    ImportJob,
    IntermediateSchoolDistrict,
    School,
    SchoolIndexImport,
    SchoolIndexRecord,
)
from database.models.imports import ImportStatus
from packages.importers.demo_snapshot import DEMO_DATASET

SCHOOL_INDEX_DATASET = "school_index"
SCHOOL_INDEX_IMPORTER = "school_index_xlsx"
MAX_FILE_BYTES = 25 * 1024 * 1024

SCORE_COLUMNS: dict[str, str] = {
    "overall_index": "OverallIndex",
    "growth_index": "GrowthIndex",
    "proficiency_index": "ProficiencyIndex",
    "graduation_index": "GraduationIndex",
    "el_progress_index": "ELProgressIndex",
    "school_quality_index": "SchoolQualityIndex",
    "subject_participation_index": "SubjectParticipationIndex",
    "el_participation_index": "ELParticipationIndex",
}
SCORE_LABELS: dict[str, str] = {
    "overall_index": "Overall",
    "growth_index": "Growth",
    "proficiency_index": "Proficiency",
    "graduation_index": "Graduation",
    "el_progress_index": "English Learner Progress",
    "school_quality_index": "School Quality",
    "subject_participation_index": "Subject Participation",
    "el_participation_index": "English Learner Participation",
}
REQUIRED_COLUMNS = {
    "SchoolYear",
    "ISDCode",
    "ISDName",
    "DistrictCode",
    "DistrictName",
    "BuildingCode",
    "BuildingName",
    "CharterAuthorizer",
    "CharterManagement",
    "ActualGradeListSearchable",
    "AuthorizedEducationalSettings",
    "SchoolEmphasis",
    "SchoolStatus",
    "CloseDate",
    *SCORE_COLUMNS.values(),
    "SupportCategoryName",
    "SupportCategoryReason",
    "SupportCategorySubgroupList",
    "SupportCategoryNewOrRepeated",
}
_MISSING_TOKENS = {"", "--", "n/a", "na", "none", "null"}


@dataclass(slots=True)
class ParsedSchoolIndex:
    """Bounded normalized workbook contents used by preview and apply."""

    filename: str
    checksum: str
    school_year: str | None
    rows: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    extra_columns: list[str]
    source_sheet: str | None = None


def ensure_school_index_schema(engine: Engine) -> None:
    """Upgrade an unstamped demo snapshot that still has the empty placeholder table."""
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    if "school_index" not in table_names:
        SchoolIndexRecord.__table__.create(engine, checkfirst=True)
    else:
        columns = {column["name"] for column in inspector.get_columns("school_index")}
        if "overall_index" not in columns:
            with engine.begin() as connection:
                count = connection.execute(text("SELECT COUNT(*) FROM school_index")).scalar_one()
                if count:
                    raise RuntimeError(
                        "The legacy School Index placeholder contains data; upgrade requires review"
                    )
                connection.execute(text("DROP TABLE school_index"))
            SchoolIndexRecord.__table__.create(engine)
    SchoolIndexImport.__table__.create(engine, checkfirst=True)


def parse_school_index(content: bytes, filename: str) -> ParsedSchoolIndex:
    """Parse and validate one official School Index workbook without retaining raw rows."""
    checksum = hashlib.sha256(content).hexdigest()
    errors: list[dict[str, Any]] = []
    if not filename.lower().endswith(".xlsx"):
        return ParsedSchoolIndex(
            filename, checksum, None, [], [_error(0, "file", "Use an .xlsx workbook")], []
        )
    if not content or len(content) > MAX_FILE_BYTES:
        message = "The workbook is empty" if not content else "The workbook exceeds the 25 MB limit"
        return ParsedSchoolIndex(filename, checksum, None, [], [_error(0, "file", message)], [])
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception:
        return ParsedSchoolIndex(
            filename,
            checksum,
            None,
            [],
            [_error(0, "file", "The upload is not a readable Excel workbook")],
            [],
        )

    from packages.importers.aggregate_boundary import reject_student_fields

    try:
        for sheet in workbook.worksheets:
            reject_student_fields(next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ()))
    except ValueError:
        workbook.close()
        return ParsedSchoolIndex(
            filename,
            checksum,
            None,
            [],
            [
                _error(
                    1,
                    "headers",
                    "Student-level fields are not accepted. Supply aggregate-only data.",
                )
            ],
            [],
        )

    candidates: list[tuple[Any, list[str]]] = []
    for worksheet in workbook.worksheets:
        first = next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
        headers = [str(value).strip() if value is not None else "" for value in first]
        if REQUIRED_COLUMNS.issubset(set(headers)):
            candidates.append((worksheet, headers))
    if len(candidates) != 1:
        workbook.close()
        message = (
            "No worksheet contains the required School Index columns"
            if not candidates
            else "More than one worksheet contains a School Index table"
        )
        return ParsedSchoolIndex(filename, checksum, None, [], [_error(1, "headers", message)], [])

    worksheet, headers = candidates[0]
    source_sheet = worksheet.title
    if len(headers) != len(set(headers)):
        workbook.close()
        return ParsedSchoolIndex(
            filename, checksum, None, [], [_error(1, "headers", "Duplicate column headers")], []
        )
    extra_columns = sorted(set(headers) - REQUIRED_COLUMNS)
    rows: list[dict[str, Any]] = []
    seen: dict[tuple[str, str], int] = {}
    years: set[str] = set()
    for row_number, values in enumerate(worksheet.iter_rows(min_row=2, values_only=True), start=2):
        if row_number > 10002:
            errors.append(_error(row_number, "file", "The workbook exceeds 10,000 data rows"))
            break
        if not any(value is not None and str(value).strip() for value in values):
            continue
        source = dict(zip(headers, values, strict=False))
        row_errors: list[dict[str, Any]] = []
        try:
            school_year = _school_year(source.get("SchoolYear"))
            years.add(school_year)
        except ValueError as error:
            school_year = ""
            row_errors.append(_error(row_number, "SchoolYear", str(error)))
        try:
            district_code = _code(source.get("DistrictCode"), "DistrictCode")
            building_code = _code(source.get("BuildingCode"), "BuildingCode")
        except ValueError as error:
            district_code = building_code = ""
            row_errors.append(_error(row_number, "codes", str(error)))
        key = (district_code, building_code)
        if district_code and building_code:
            if key in seen:
                row_errors.append(
                    _error(
                        row_number,
                        "BuildingCode",
                        f"Duplicate district/building key; first appeared on row {seen[key]}",
                    )
                )
            else:
                seen[key] = row_number

        scores: dict[str, Decimal | None] = {}
        statuses: dict[str, str] = {}
        for field, column in SCORE_COLUMNS.items():
            try:
                scores[field], statuses[field] = _score(source.get(column), column)
            except ValueError as error:
                scores[field] = None
                statuses[field] = "invalid"
                row_errors.append(_error(row_number, column, str(error)))
        required_text: dict[str, str] = {}
        for column in (
            "ISDName",
            "DistrictName",
            "BuildingName",
            "SchoolStatus",
            "SupportCategoryName",
        ):
            value = _optional_text(source.get(column))
            if value is None:
                row_errors.append(_error(row_number, column, f"{column} is required"))
            else:
                required_text[column] = value
        try:
            isd_code = _code(source.get("ISDCode"), "ISDCode")
        except ValueError as error:
            isd_code = ""
            row_errors.append(_error(row_number, "ISDCode", str(error)))
        try:
            close_date = _date(source.get("CloseDate"))
        except ValueError as error:
            close_date = None
            row_errors.append(_error(row_number, "CloseDate", str(error)))

        errors.extend(row_errors[:20])
        if row_errors:
            continue
        unknown = {
            column: _json_value(source.get(column))
            for column in extra_columns
            if source.get(column) is not None
        }
        rows.append(
            {
                "school_year": school_year,
                "isd_code": isd_code,
                "isd_name": required_text["ISDName"],
                "district_code": district_code,
                "district_name": required_text["DistrictName"],
                "school_code": building_code,
                "building_name": required_text["BuildingName"],
                "charter_authorizer": _optional_text(source.get("CharterAuthorizer")),
                "charter_management": _optional_text(source.get("CharterManagement")),
                "actual_grade_list": _optional_text(source.get("ActualGradeListSearchable")),
                "educational_settings": _optional_text(source.get("AuthorizedEducationalSettings")),
                "school_emphasis": _optional_text(source.get("SchoolEmphasis")),
                "school_status": required_text["SchoolStatus"],
                "close_date": close_date,
                **scores,
                "source_value_statuses": statuses,
                "support_category_name": required_text["SupportCategoryName"],
                "support_category_reason": _optional_text(source.get("SupportCategoryReason")),
                "support_category_subgroup_list": _optional_text(
                    source.get("SupportCategorySubgroupList")
                ),
                "support_category_new_or_repeated": _optional_text(
                    source.get("SupportCategoryNewOrRepeated")
                ),
                "source_metadata": {
                    **unknown,
                    "missing_markers": {
                        field: _json_value(source.get(column))
                        for field, column in SCORE_COLUMNS.items()
                        if statuses[field] == "unavailable"
                    },
                },
                "source_row_number": row_number,
                "source_record_key": f"{school_year}|{district_code}|{building_code}",
            }
        )
        if len(rows) > 10_000:
            errors.append(_error(row_number, "file", "The workbook exceeds 10,000 data rows"))
            break
    workbook.close()
    if len(years) > 1:
        errors.append(_error(0, "SchoolYear", "A School Index import must contain one school year"))
    school_year = next(iter(years)) if len(years) == 1 else None
    if not rows and not errors:
        errors.append(_error(0, "file", "The workbook contains no School Index records"))
    return ParsedSchoolIndex(
        filename, checksum, school_year, rows, errors[:100], extra_columns, source_sheet
    )


def preview_import(session: Session, content: bytes, filename: str) -> dict[str, Any]:
    """Return validation, portfolio coverage, and warnings without writing data."""
    parsed = parse_school_index(content, filename)
    portfolio = _portfolio_config(session)
    row_by_key = {(row["district_code"], row["school_code"]): row for row in parsed.rows}
    matched = [item for item in portfolio if _portfolio_key(item) in row_by_key]
    missing = [item for item in portfolio if _portfolio_key(item) not in row_by_key]
    closed = [
        {
            **_portfolio_item(item),
            "source_building_name": row_by_key[_portfolio_key(item)]["building_name"],
        }
        for item in matched
        if row_by_key[_portfolio_key(item)]["school_status"].casefold() == "closed"
    ]
    warnings = []
    if parsed.extra_columns:
        warnings.append(
            "Additional columns will be preserved as source metadata: "
            + ", ".join(parsed.extra_columns[:10])
        )
    if missing:
        warnings.append(f"{len(missing)} configured portfolio buildings are absent from this file")
    if closed:
        warnings.append(f"{len(closed)} portfolio building is marked Closed in the source")
    existing = session.scalar(
        select(SchoolIndexImport).where(SchoolIndexImport.checksum == parsed.checksum)
    )
    if existing is not None:
        warnings.append(
            "This exact workbook was removed and can be restored"
            if existing.removed_at is not None
            else "This exact workbook has already been imported"
        )
    can_apply = bool(parsed.rows and parsed.school_year and matched) and not parsed.errors
    return {
        "filename": Path(filename).name,
        "checksum": parsed.checksum,
        "school_year": parsed.school_year,
        "statewide_rows": len(parsed.rows),
        "portfolio": {
            "matched_buildings": len(matched),
            "expected_buildings": len(portfolio),
            "groups": len({str(item["portfolio_school_id"]) for item in matched}),
            "missing": [_portfolio_item(item) for item in missing[:50]],
            "closed": closed[:50],
        },
        "errors": parsed.errors,
        "warnings": warnings,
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
    source_url: str | None = None,
) -> dict[str, Any]:
    """Atomically persist one validated statewide School Index workbook."""
    preview = preview_import(session, content, filename)
    if preview["checksum"] != expected_checksum:
        raise ValueError("The selected file changed after preview; preview it again")
    if not preview["can_apply"]:
        raise ValueError("The workbook must pass preview validation before it can be applied")
    existing = session.scalar(
        select(SchoolIndexImport).where(SchoolIndexImport.checksum == expected_checksum)
    )
    now = datetime.now(UTC)
    if existing is not None:
        if source_url:
            existing_version = session.get(DatasetVersion, existing.dataset_version_id)
            existing_version.metadata_json = {
                **(existing_version.metadata_json or {}),
                "source_url": source_url,
            }
        if existing.removed_at is None:
            if source_url:
                session.commit()
            return {"status": "unchanged", "import_id": str(existing.id), **preview}
        existing.removed_at = None
        existing.applied_at = now
        existing.updated_at = now
        existing_version = session.get(DatasetVersion, existing.dataset_version_id)
        if existing_version is not None:
            existing_version.imported_at = now
        session.commit()
        return {"status": "restored", "import_id": str(existing.id), **preview}

    parsed = parse_school_index(content, filename)
    assert parsed.school_year is not None
    archive_root.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name.replace("/", "_").replace("\\", "_")
    archive_path = archive_root / f"{parsed.checksum[:12]}-{safe_name}"
    if not archive_path.exists():
        archive_path.write_bytes(content)

    version = DatasetVersion(
        dataset=SCHOOL_INDEX_DATASET,
        version=parsed.school_year,
        school_year=parsed.school_year,
        source=safe_name,
        checksum=parsed.checksum,
        imported_at=now,
        row_count=len(parsed.rows),
        metadata_json={
            "source_url": source_url,
            "source_sheet": parsed.source_sheet,
            "extra_columns": parsed.extra_columns,
            "portfolio": preview["portfolio"],
            "validation_status": "validated",
        },
    )
    session.add(version)
    session.flush()
    batch = SchoolIndexImport(
        dataset_version_id=version.id,
        school_year=parsed.school_year,
        original_filename=safe_name,
        checksum=parsed.checksum,
        statewide_rows=len(parsed.rows),
        portfolio_matched=preview["portfolio"]["matched_buildings"],
        portfolio_expected=preview["portfolio"]["expected_buildings"],
        closed_portfolio_rows=len(preview["portfolio"]["closed"]),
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
            importer_name=SCHOOL_INDEX_IMPORTER,
            status=ImportStatus.SUCCEEDED,
            started_at=now,
            completed_at=now,
            rows_read=len(parsed.rows),
            rows_written=len(parsed.rows),
            rows_rejected=0,
            details={
                "portfolio_matched": preview["portfolio"]["matched_buildings"],
                "portfolio_expected": preview["portfolio"]["expected_buildings"],
            },
        )
    )

    linked = _portfolio_reference_lookup(session)
    facts = []
    for row in parsed.rows:
        reference = linked.get((row["district_code"], row["school_code"]))
        facts.append(
            SchoolIndexRecord(
                dataset_version_id=version.id,
                school_id=reference[0] if reference else None,
                district_id=reference[1] if reference else None,
                isd_id=reference[2] if reference else None,
                student_group_id=None,
                school_code=row["school_code"],
                district_code=row["district_code"],
                isd_code=row["isd_code"],
                reporting_scope="school",
                source_entity_type="School Index building",
                school_year=row["school_year"],
                source_record_key=row["source_record_key"],
                source_row_number=row["source_row_number"],
                suppression_code=None,
                source_value_statuses=row["source_value_statuses"],
                building_name=row["building_name"],
                district_name=row["district_name"],
                isd_name=row["isd_name"],
                charter_authorizer=row["charter_authorizer"],
                charter_management=row["charter_management"],
                actual_grade_list=row["actual_grade_list"],
                educational_settings=row["educational_settings"],
                school_emphasis=row["school_emphasis"],
                school_status=row["school_status"],
                close_date=row["close_date"],
                **{field: row[field] for field in SCORE_COLUMNS},
                support_category_name=row["support_category_name"],
                support_category_reason=row["support_category_reason"],
                support_category_subgroup_list=row["support_category_subgroup_list"],
                support_category_new_or_repeated=row["support_category_new_or_repeated"],
                source_metadata=row["source_metadata"],
            )
        )
    session.add_all(facts)
    session.commit()
    return {"status": "applied", "import_id": str(batch.id), **preview}


def context_response(session: Session, can_manage: bool) -> dict[str, Any]:
    """Return available periods, metric definitions, and bounded import history."""
    return {
        "can_manage": can_manage,
        "years": available_years(session),
        "components": [{"key": field, "label": SCORE_LABELS[field]} for field in SCORE_COLUMNS],
        "history": import_history(session) if can_manage else [],
    }


def overview_response(session: Session, school_year: str | None = None) -> dict[str, Any]:
    """Return portfolio-only School Index metrics and expandable school groups."""
    batch = active_import(session, school_year)
    if batch is None:
        return {
            "selection": {"school_year": school_year},
            "available_years": available_years(session),
            "summary": None,
            "components": [],
            "groups": [],
            "source": None,
        }
    portfolio = _portfolio_config(session)
    records = session.scalars(
        select(SchoolIndexRecord).where(
            SchoolIndexRecord.dataset_version_id == batch.dataset_version_id,
            tuple_(SchoolIndexRecord.district_code, SchoolIndexRecord.school_code).in_(
                [_portfolio_key(item) for item in portfolio]
            ),
        )
    ).all()
    by_key = {(row.district_code or "", row.school_code or ""): row for row in records}
    groups = _portfolio_groups(portfolio, by_key)
    portfolio_records = [
        by_key[_portfolio_key(item)] for item in portfolio if _portfolio_key(item) in by_key
    ]
    support_counts = Counter(row.support_category_name for row in portfolio_records)
    overall = [row.overall_index for row in portfolio_records if row.overall_index is not None]
    version = session.get(DatasetVersion, batch.dataset_version_id)
    return {
        "selection": {"school_year": batch.school_year},
        "available_years": available_years(session),
        "summary": {
            "overall_median": _number(median(overall)) if overall else None,
            "reported_buildings": len(overall),
            "matched_buildings": len(portfolio_records),
            "expected_buildings": len(portfolio),
            "portfolio_groups": len(groups),
            "support_counts": {
                "universal": support_counts.get("Universal Support", 0),
                "csi": support_counts.get("Comprehensive Support and Improvement", 0),
                "tsi": support_counts.get("Targeted Support and Improvement", 0),
                "ats": support_counts.get("Additional Targeted Support", 0),
            },
        },
        "components": [
            {
                "key": field,
                "label": SCORE_LABELS[field],
                "median": _median_metric(portfolio_records, field),
                "reported_buildings": sum(
                    getattr(record, field) is not None for record in portfolio_records
                ),
                "total_buildings": len(portfolio_records),
            }
            for field in SCORE_COLUMNS
        ],
        "groups": groups,
        "source": {
            "filename": batch.original_filename,
            "source_url": (
                session.get(DatasetVersion, batch.dataset_version_id).metadata_json or {}
            ).get("source_url"),
            "checksum": batch.checksum[:12],
            "imported_at": batch.applied_at,
            "statewide_rows": batch.statewide_rows,
            "validation_status": (
                (version.metadata_json or {}).get("validation_status", "validated")
                if version
                else "validated"
            ),
        },
    }


def school_response(
    session: Session, portfolio_school_id: str, school_year: str | None = None
) -> dict[str, Any]:
    """Return one portfolio group's exact building-level School Index results."""
    overview = overview_response(session, school_year)
    group = next(
        (item for item in overview["groups"] if item["portfolio_school_id"] == portfolio_school_id),
        None,
    )
    if group is None:
        raise LookupError("School Index data is unavailable for this portfolio school")
    return {
        "selection": overview["selection"],
        "available_years": overview["available_years"],
        "school": group,
        "source": overview["source"],
    }


def goal_context(
    session: Session, portfolio_school_id: str, school_year: str | None = None
) -> dict[str, Any]:
    """Return supporting School Index context without changing goal evaluation."""
    try:
        detail = school_response(session, portfolio_school_id, school_year)
    except LookupError:
        return {"available": False, "school_year": school_year, "buildings": []}
    return {
        "available": True,
        "school_year": detail["selection"]["school_year"],
        "href": f"/school-index/?school={portfolio_school_id}",
        "buildings": detail["school"]["buildings"],
    }


def import_history(session: Session) -> list[dict[str, Any]]:
    """Return bounded import audit metadata without statewide school names."""
    batches = session.scalars(
        select(SchoolIndexImport).order_by(SchoolIndexImport.applied_at.desc()).limit(100)
    ).all()
    active_by_year = {
        year: active_import(session, year) for year in {row.school_year for row in batches}
    }
    return [
        {
            "id": str(batch.id),
            "school_year": batch.school_year,
            "filename": batch.original_filename,
            "checksum": batch.checksum[:12],
            "source_url": (
                session.get(DatasetVersion, batch.dataset_version_id).metadata_json or {}
            ).get("source_url"),
            "statewide_rows": batch.statewide_rows,
            "portfolio_matched": batch.portfolio_matched,
            "portfolio_expected": batch.portfolio_expected,
            "closed_portfolio_rows": batch.closed_portfolio_rows,
            "applied_at": batch.applied_at,
            "removed_at": batch.removed_at,
            "status": (
                "removed"
                if batch.removed_at is not None
                else (
                    "active"
                    if active_by_year.get(batch.school_year)
                    and active_by_year[batch.school_year].id == batch.id
                    else "superseded"
                )
            ),
            "can_remove": batch.removed_at is None,
        }
        for batch in batches
    ]


def remove_import(session: Session, import_id: Any) -> dict[str, Any]:
    """Soft-remove an import so the preceding version becomes authoritative."""
    batch = session.get(SchoolIndexImport, import_id)
    if batch is None:
        raise LookupError("School Index import was not found")
    if batch.removed_at is None:
        batch.removed_at = datetime.now(UTC)
        session.commit()
    fallback = active_import(session, batch.school_year)
    return {
        "status": "removed",
        "school_year": batch.school_year,
        "fallback_import_id": str(fallback.id) if fallback else None,
    }


def active_import(session: Session, school_year: str | None = None) -> SchoolIndexImport | None:
    """Return the latest nonremoved import for a year or across all years."""
    query = select(SchoolIndexImport).where(SchoolIndexImport.removed_at.is_(None))
    if school_year:
        query = query.where(SchoolIndexImport.school_year == school_year)
    else:
        query = query.order_by(SchoolIndexImport.school_year.desc())
    return session.scalar(query.order_by(SchoolIndexImport.applied_at.desc()).limit(1))


def available_years(session: Session) -> list[str]:
    """Return years that have at least one nonremoved import."""
    return sorted(
        set(
            session.scalars(
                select(SchoolIndexImport.school_year).where(SchoolIndexImport.removed_at.is_(None))
            ).all()
        ),
        reverse=True,
    )


def search_statewide_records(
    session: Session,
    batch: SchoolIndexImport,
    *,
    query: str | None = None,
    support_category: str | None = None,
    grade: str | None = None,
    limit: int = 50,
) -> list[SchoolIndexRecord]:
    """Internal comparison-ready search; intentionally not exposed as an API route."""
    statement = select(SchoolIndexRecord).where(
        SchoolIndexRecord.dataset_version_id == batch.dataset_version_id
    )
    if query and query.strip():
        pattern = f"%{query.strip()}%"
        statement = statement.where(
            or_(
                SchoolIndexRecord.building_name.ilike(pattern),
                SchoolIndexRecord.school_code.ilike(pattern),
                SchoolIndexRecord.district_name.ilike(pattern),
                SchoolIndexRecord.district_code.ilike(pattern),
            )
        )
    if support_category:
        statement = statement.where(SchoolIndexRecord.support_category_name == support_category)
    if grade:
        statement = statement.where(
            ("," + SchoolIndexRecord.actual_grade_list + ",").like(f"%,{grade},%")
        )
    return list(
        session.scalars(statement.order_by(SchoolIndexRecord.building_name).limit(min(limit, 100)))
    )


def _portfolio_groups(
    portfolio: list[dict[str, Any]],
    by_key: dict[tuple[str, str], SchoolIndexRecord],
) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for item in portfolio:
        group_id = str(item["portfolio_school_id"])
        group = grouped.setdefault(
            group_id,
            {
                "portfolio_school_id": group_id,
                "name": str(item["portfolio_school_name"]),
                "display_order": int(item.get("display_order", 999999)),
                "buildings": [],
            },
        )
        record = by_key.get(_portfolio_key(item))
        if record is not None:
            group["buildings"].append(_building_json(record))
    results = []
    for group in grouped.values():
        buildings = sorted(
            group["buildings"], key=lambda row: (row["name"].casefold(), row["building_code"])
        )
        overall = [
            row["values"]["overall_index"]
            for row in buildings
            if row["values"]["overall_index"] is not None
        ]
        status_counts = Counter(row["support_category"] for row in buildings)
        results.append(
            {
                **group,
                "buildings": buildings,
                "building_count": len(buildings),
                "configured_building_count": sum(
                    1
                    for item in portfolio
                    if str(item["portfolio_school_id"]) == group["portfolio_school_id"]
                ),
                "overall_value": overall[0] if len(buildings) == 1 and overall else None,
                "overall_min": min(overall) if overall else None,
                "overall_max": max(overall) if overall else None,
                "support_counts": dict(status_counts),
                "has_closed_building": any(row["closed"] for row in buildings),
            }
        )
    return sorted(results, key=lambda row: (row["display_order"], row["name"].casefold()))


def _building_json(record: SchoolIndexRecord) -> dict[str, Any]:
    return {
        "id": str(record.id),
        "name": record.building_name,
        "district_code": record.district_code,
        "building_code": record.school_code,
        "grades": record.actual_grade_list,
        "school_status": record.school_status,
        "closed": record.school_status.casefold() == "closed",
        "close_date": record.close_date.isoformat() if record.close_date else None,
        "values": {field: _number(getattr(record, field)) for field in SCORE_COLUMNS},
        "statuses": record.source_value_statuses or {},
        "support_category": record.support_category_name,
        "support_reason": record.support_category_reason,
        "support_subgroups": record.support_category_subgroup_list,
        "support_cycle": record.support_category_new_or_repeated,
    }


def _portfolio_config(session: Session) -> list[dict[str, Any]]:
    version = session.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.dataset == DEMO_DATASET)
        .order_by(DatasetVersion.imported_at.desc())
        .limit(1)
    )
    if version is None:
        raise RuntimeError("The portfolio snapshot is not available")
    return list((version.metadata_json or {}).get("portfolio", []))


def _portfolio_reference_lookup(
    session: Session,
) -> dict[tuple[str, str], tuple[Any, Any, Any]]:
    rows = session.execute(
        select(
            School.id,
            District.id,
            IntermediateSchoolDistrict.id,
            District.district_code,
            School.school_code,
        )
        .join(District, School.district_id == District.id)
        .join(IntermediateSchoolDistrict, District.isd_id == IntermediateSchoolDistrict.id)
    ).all()
    configured = {_portfolio_key(item) for item in _portfolio_config(session)}
    return {
        (district_code, school_code): (school_id, district_id, isd_id)
        for school_id, district_id, isd_id, district_code, school_code in rows
        if (district_code, school_code) in configured
    }


def _portfolio_key(item: dict[str, Any]) -> tuple[str, str]:
    return str(item["district_code"]).zfill(5), str(item["building_code"]).zfill(5)


def _portfolio_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "portfolio_school_id": str(item["portfolio_school_id"]),
        "portfolio_school_name": str(item["portfolio_school_name"]),
        "district_code": str(item["district_code"]).zfill(5),
        "building_code": str(item["building_code"]).zfill(5),
    }


def _school_year(value: Any) -> str:
    text_value = str(value or "").strip()
    match = re.fullmatch(r"(20\d{2})\s*[-–]\s*(20)?(\d{2})", text_value)
    if not match:
        raise ValueError("SchoolYear must look like 2024-2025 or 2024-25")
    start = int(match.group(1))
    end = int(match.group(3))
    if end != (start + 1) % 100:
        raise ValueError("SchoolYear must span consecutive years")
    return f"{start}-{end:02d}"


def _code(value: Any, field: str) -> str:
    if value is None or str(value).strip() == "":
        raise ValueError(f"{field} is required")
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise ValueError(f"{field} must be a whole-number identifier")
    text_value = str(int(value)) if isinstance(value, (int, float)) else str(value).strip()
    if not text_value.isdigit() or len(text_value) > 10:
        raise ValueError(f"{field} must contain digits only")
    return text_value.zfill(5)


def _score(value: Any, field: str) -> tuple[Decimal | None, str]:
    text_value = "" if value is None else str(value).strip()
    if text_value.casefold() in _MISSING_TOKENS:
        return None, "unavailable"
    try:
        number = Decimal(text_value)
    except InvalidOperation as error:
        raise ValueError(f"{field} must be a number from 0 to 100 or --") from error
    if not number.is_finite() or number < 0 or number > 100:
        raise ValueError(f"{field} must be between 0 and 100")
    return number.quantize(Decimal("0.01")), "reported"


def _date(value: Any) -> date | None:
    if value is None or str(value).strip().casefold() in _MISSING_TOKENS:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        try:
            converted = from_excel(value)
            if isinstance(converted, datetime):
                return converted.date()
        except (OverflowError, ValueError):
            pass
        raise ValueError("CloseDate must be a valid Excel date")
    text_value = str(value).strip()
    for pattern in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text_value, pattern).date()
        except ValueError:
            continue
    raise ValueError("CloseDate must be blank or a valid Excel date")


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text_value = str(value).strip()
    if text_value.casefold() in _MISSING_TOKENS:
        return None
    return text_value


def _json_value(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _error(row: int, field: str, message: str) -> dict[str, Any]:
    return {"row": row, "field": field, "message": message}


def _number(value: Decimal | int | float | None) -> float | None:
    return float(value) if value is not None else None


def _median_metric(records: list[SchoolIndexRecord], field: str) -> float | None:
    values = [getattr(record, field) for record in records if getattr(record, field) is not None]
    return _number(median(values)) if values else None
