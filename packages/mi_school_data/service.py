"""Reuse K-12 normalization while publishing immutable, merged portfolio snapshots.

Only supplied columns replace values. A supplied blank explicitly means unavailable.
Neither omitted columns, omitted organizations, nor other years are deleted.
"""

from __future__ import annotations

import copy
import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import InvalidOperation
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from database.models import (
    DatasetVersion,
    District,
    HistoricalImport,
    ImportJob,
    School,
    StudentGroup,
)
from database.models.goal_admin import GoalCatalogRevision
from database.models.imports import ImportStatus
from packages.importers.demo_snapshot import _FACT_MODELS, DEMO_DATASET
from packages.importers.k12_data import (
    NormalizedMeasure,
    _classify_measure,
    _clean_code,
    _iter_source_rows,
    _parse_measure_value,
    _row_context,
)
from packages.importers.k12_facts import _bucket_key, _coalesce_bucket
from packages.importers.k12_references import K12_STUDENT_GROUPS

MAX_FILE_BYTES = 25 * 1024 * 1024
IMPORTER = "mi_school_data"
SENSITIVE = {
    "studentid",
    "stateid",
    "studentfirstname",
    "studentlastname",
    "studentname",
    "studentdateofbirth",
    "dob",
    "dateofbirth",
    "firstname",
    "lastname",
    "email",
    "emailaddress",
    "phone",
    "phonenumber",
    "address",
    "studentaddress",
    "uic",
}


class BoundedErrors(list):
    def append(self, item):
        if len(self) < 20:
            super().append(item)


def latest(session):
    version = session.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.dataset == DEMO_DATASET)
        .order_by(DatasetVersion.imported_at.desc())
        .limit(1)
    )
    if version is None:
        raise ValueError("Load the portfolio database before importing MI School Data.")
    return version


def _identity(table, values):
    dimensions = {
        "assessment_results": ("assessment_name", "subject", "grade_level"),
        "enrollment": ("grade_level",),
        "demographics": ("grade_level",),
        "graduation": ("cohort_length",),
        "dropout": ("cohort_length",),
    }.get(table, ())
    return (
        table,
        values.get("school_year"),
        values.get("reporting_scope"),
        values.get("district_code"),
        values.get("school_code"),
        str(values.get("student_group_id")),
        *(values.get(field) for field in dimensions),
    )


def _parse(session, content, filename):
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".xlsx"} or not content or len(content) > MAX_FILE_BYTES:
        raise ValueError("Select an aggregate CSV or XLSX file no larger than 25 MB.")
    from packages.importers.aggregate_boundary import reject_payload_student_fields

    reject_payload_student_fields(content, filename)
    base = latest(session)
    portfolio = (base.metadata_json or {}).get("portfolio", [])
    codes = {str(item["district_code"]).zfill(5) for item in portfolio}
    buildings = {
        (str(item["district_code"]).zfill(5), str(item["building_code"]).zfill(5))
        for item in portfolio
    }
    districts = {d.district_code: d for d in session.scalars(select(District))}
    schools = {
        (districts_by_id.district_code, s.school_code): s
        for s, districts_by_id in session.execute(
            select(School, District).join(District, School.district_id == District.id)
        )
    }
    groups = {g.code: g.id for g in session.scalars(select(StudentGroup))}
    records, years, matched, measures, warnings = {}, set(), set(), set(), []
    errors = BoundedErrors()
    skipped, row_count = 0, 0
    definitions = None
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / ("source" + suffix)
        path.write_bytes(content)
        for row_number, row in _iter_source_rows(path, None, warnings, []):
            row_count += 1
            if row_count > 100000:
                raise ValueError("The report exceeds the 100,000 aggregate-row limit.")
            if definitions is None:
                if any(
                    re.sub(r"[^a-z0-9]", "", column.lower()) in SENSITIVE
                    or re.sub(r"[^a-z0-9]", "", column.lower())
                    in {
                        "studentemail",
                        "studentphone",
                        "studentbirthdate",
                        "studentbirthdateofbirth",
                        "studenttestscore",
                        "testritscore",
                        "testpercentile",
                    }
                    for column in row
                ):
                    raise ValueError(
                        "Student-level or personal-information columns detected. "
                        "Import a public aggregate report instead."
                    )
                if any(
                    field not in row for field in ("Location", "School Year", "Report Category")
                ):
                    raise ValueError(
                        "Required headers: Location, School Year, Report Category. "
                        "Include official District Code / Building Code, or a Location "
                        "ending in an official five-digit district code."
                    )
                definitions = [
                    definition
                    for column in row
                    if (definition := _classify_measure(column)) is not None
                ]
                if not definitions:
                    raise ValueError("No supported K-12 measure columns found.")
            normalized = dict(row)
            year_match = re.fullmatch(
                r"(\d{4})\s*[-–]\s*(\d{2}|\d{4})", str(row.get("School Year", "")).strip()
            )
            if not year_match or int(year_match[2][-2:]) != (int(year_match[1]) + 1) % 100:
                errors.append(
                    {
                        "row": row_number,
                        "message": "School Year must identify consecutive years, such as 2025-26.",
                    }
                )
                continue
            normalized["School Year"] = f"{year_match[1]}-{year_match[2][-2:]}"
            code = _clean_code(row.get("District Code"), 5)
            location = str(row.get("Location", ""))
            if not code:
                code_match = re.search(r"(?:\(|\b)(\d{5})\)?\s*$", location)
                code = code_match[1] if code_match else None
            state = str(
                row.get("Entity Type", "")
            ).lower() == "statewide" or location.strip().lower() in {
                "statewide",
                "michigan",
                "state of michigan",
            }
            building = _clean_code(row.get("Building Code"), 5)
            if building == "00000":
                building = None
            if not state and code not in codes:
                skipped += 1
                continue
            if not state and building and (code, building) not in buildings:
                skipped += 1
                continue
            district = districts.get(code)
            school = schools.get((code, building)) if building else None
            if not state and (district is None or building and school is None):
                errors.append(
                    {
                        "row": row_number,
                        "message": (
                            "Official portfolio code has no matching stored organization. "
                            "Review portfolio setup first."
                        ),
                    }
                )
                continue
            category = str(row.get("Report Category", "")).strip()
            group = K12_STUDENT_GROUPS.get(category)
            if group is None or group.code not in groups:
                errors.append(
                    {
                        "row": row_number,
                        "message": "Report Category is not a recognized public aggregate group.",
                    }
                )
                continue
            normalized.update(
                {
                    "Entity Type": "Statewide" if state else "School" if building else "District",
                    "District Code": code,
                    "Building Code": building,
                }
            )
            context = _row_context(normalized)
            if context is None:
                errors.append(
                    {"row": row_number, "message": "Required report dimensions are missing."}
                )
                continue
            buckets = defaultdict(list)
            for definition in definitions:
                raw = row.get(definition.source_column)
                try:
                    parsed = _parse_measure_value(raw, definition.unit)
                except InvalidOperation:
                    parsed = (None, None, None, "invalid_numeric")
                value, marker, qualifier, error = (
                    parsed if parsed is not None else (None, None, None, None)
                )
                if error or value is not None and not value.is_finite():
                    errors.append(
                        {
                            "row": row_number,
                            "message": "A measure is not a valid count or percentage.",
                            "field": definition.source_column,
                        }
                    )
                    continue
                if marker and marker.upper() in {"--", "N/A", "NA"}:
                    marker = None
                measure = NormalizedMeasure(
                    source_record_key="",
                    source_row_number=row_number,
                    **asdict(context),
                    **{
                        key: val
                        for key, val in asdict(definition).items()
                        if key != "source_column"
                    },
                    value=value,
                    suppression_code=marker,
                    qualifier=qualifier,
                )
                buckets[_bucket_key(measure)].append(measure)
                measures.add(definition.source_column)
            for bucket in buckets.values():
                payload = _coalesce_bucket(bucket)
                statuses = payload.source_value_statuses
                values = {
                    "school_year": context.school_year,
                    "reporting_scope": "statewide"
                    if state
                    else "school"
                    if building
                    else "district",
                    "source_entity_type": context.entity_type,
                    "source_record_key": payload.source_record_key,
                    "source_row_number": row_number,
                    "school_code": building,
                    "district_code": None if state else code,
                    "isd_code": None,
                    "school_id": school.id if school else None,
                    "district_id": district.id if district else None,
                    "isd_id": district.isd_id if district else None,
                    "student_group_id": groups[group.code],
                    **payload.dimensions,
                    **payload.values,
                }
                values["source_value_statuses"] = statuses
                values["suppression_code"] = None
                key = _identity(payload.table_name, values)
                entry = (payload.table_name, values, set(payload.values))
                if key in records and (
                    records[key][1].get("source_value_statuses") != statuses
                    or any(
                        records[key][1].get(field) != values.get(field) for field in payload.values
                    )
                ):
                    errors.append(
                        {
                            "row": row_number,
                            "message": (
                                "Conflicting duplicate aggregate record. "
                                "Correct the source report before importing."
                            ),
                        }
                    )
                else:
                    records[key] = entry
            years.add(context.school_year)
            if not state:
                matched.add(code)
    if not definitions or not records:
        errors.append(
            {
                "row": 0,
                "message": "No matching portfolio or statewide aggregate records were found.",
            }
        )
    if errors:
        return base, {}, {"errors": errors[:20], "can_apply": False, "warnings": warnings[:5]}
    checksum = hashlib.sha256(content).hexdigest()
    token = hashlib.sha256(f"{base.id}:{checksum}".encode()).hexdigest()
    existing = {}
    for table, model in _FACT_MODELS.items():
        for fact in session.scalars(select(model).where(model.dataset_version_id == base.id)):
            existing[
                _identity(
                    table,
                    {column.key: getattr(fact, column.key) for column in model.__table__.columns},
                )
            ] = fact
    counts = Counter(table for table, _, _ in records.values())
    statuses = Counter()
    changed, preserved = 0, 0
    for key, (_, values, fields) in records.items():
        old = existing.get(key)
        for field in fields:
            marker = values["source_value_statuses"].get(field)
            statuses[
                "reported"
                if values.get(field) is not None
                else "bounded"
                if marker and marker.endswith("%")
                else "suppressed"
                if marker
                else "unavailable"
            ] += 1
            if (
                old is None
                or getattr(old, field) != values.get(field)
                or (old.source_value_statuses or {}).get(field) != marker
            ):
                changed += 1
        if old:
            preserved += len(set(_measure_fields(type(old))) - fields)
    prior = any(
        (job.details or {}).get("checksum") == checksum
        for job in session.scalars(select(ImportJob).where(ImportJob.importer_name == IMPORTER))
    )
    preview = {
        "filename": Path(filename).name,
        "checksum": checksum,
        "token": token,
        "school_years": sorted(years, reverse=True),
        "rows_read": row_count,
        "records": len(records),
        "domains": dict(counts),
        "measure_columns": sorted(measures),
        "matched_districts": len(matched),
        "expected_districts": len(codes),
        "schools": [
            {
                "name": str(item.get("portfolio_school_name", "")),
                "district_code": str(item["district_code"]),
            }
            for item in portfolio
            if str(item["district_code"]).zfill(5) in matched
        ],
        "skipped_rows": skipped,
        "statuses": dict(statuses),
        "changed_fields": changed,
        "preserved_fields": preserved,
        "already_imported": prior,
        "can_apply": not prior,
        "errors": [],
        "warnings": warnings[:5],
    }
    preview["schools"] = list({item["district_code"]: item for item in preview["schools"]}.values())
    return base, records, preview


def _measure_fields(model):
    return set(model.__table__.columns.keys()) - {
        "id",
        "created_at",
        "updated_at",
        "dataset_version_id",
        "school_id",
        "district_id",
        "isd_id",
        "student_group_id",
        "school_code",
        "district_code",
        "isd_code",
        "reporting_scope",
        "source_entity_type",
        "school_year",
        "source_record_key",
        "source_row_number",
        "source_value_statuses",
        "source_display_values",
        "suppression_code",
        "assessment_name",
        "subject",
        "grade_level",
        "cohort_length",
        "performance_level",
    }


def preview_import(session, content, filename):
    return _parse(session, content, filename)[2]


def apply_import(session: Session, content: bytes, filename: str, token: str, archive: Path):
    # Serialize publication and verify that preview still refers to the active snapshot.
    session.execute(text("BEGIN IMMEDIATE"))
    try:
        base, incoming, preview = _parse(session, content, filename)
        if not preview["can_apply"] or preview.get("token") != token:
            raise ValueError(
                "The file or active data changed, or this file was already imported. "
                "Preview it again."
            )
        now = datetime.now(UTC)
        metadata = copy.deepcopy(base.metadata_json or {})
        metadata["validation_status"] = "validated"
        provenance = metadata.setdefault("mi_school_data_fields", {})
        version = DatasetVersion(
            dataset=DEMO_DATASET,
            version=f"mi-{uuid4().hex[:12]}",
            school_year=max([base.school_year or "", *preview["school_years"]]),
            source=Path(filename).name,
            checksum=preview["checksum"],
            imported_at=now,
            metadata_json=metadata,
        )
        session.add(version)
        session.flush()
        count = 0
        for table, model in _FACT_MODELS.items():
            current = {}
            for fact in session.scalars(select(model).where(model.dataset_version_id == base.id)):
                values = {
                    column.key: getattr(fact, column.key)
                    for column in model.__table__.columns
                    if column.key not in {"id", "created_at", "updated_at", "dataset_version_id"}
                }
                key = _identity(table, values)
                if key in current:
                    raise ValueError(
                        "Existing snapshot contains ambiguous aggregate records; "
                        "no changes were applied."
                    )
                current[key] = values
            for key, (incoming_table, values, fields) in incoming.items():
                if incoming_table != table:
                    continue
                row = current.get(key, dict(values))
                statuses = dict(row.get("source_value_statuses") or {})
                displays = dict(row.get("source_display_values") or {})
                for field in fields:
                    row[field] = values.get(field)
                    statuses.pop(field, None)
                    displays.pop(field, None)
                    marker = values["source_value_statuses"].get(field)
                    if marker:
                        statuses[field] = marker
                    provenance[hashlib.sha256(repr(key).encode()).hexdigest() + ":" + field] = {
                        "filename": preview["filename"],
                        "checksum": preview["checksum"],
                        "row": values["source_row_number"],
                        "imported_at": now.isoformat(),
                    }
                row.update(source_value_statuses=statuses or None, suppression_code=None)
                if table == "assessment_results":
                    row["source_display_values"] = displays or None
                current[key] = row
            for row in current.values():
                session.add(model(dataset_version_id=version.id, **row))
                count += 1
            session.flush()
            session.expunge_all()
        # Goal catalogs are independent of source-data updates. Preserve every revision.
        for revision in session.scalars(
            select(GoalCatalogRevision).where(GoalCatalogRevision.dataset_version_id == base.id)
        ):
            values = {
                column.key: getattr(revision, column.key)
                for column in GoalCatalogRevision.__table__.columns
                if column.key
                not in {"id", "created_at", "updated_at", "dataset_version_id", "metadata"}
            }
            session.add(
                GoalCatalogRevision(
                    dataset_version_id=version.id,
                    metadata_json=copy.deepcopy(revision.metadata_json),
                    **values,
                )
            )
        version.metadata_json = metadata
        flag_modified(version, "metadata_json")
        version.row_count = count
        session.add(version)
        archive.mkdir(parents=True, exist_ok=True)
        destination = archive / f"{preview['checksum']}{Path(filename).suffix.lower()}"
        if not destination.exists():
            destination.write_bytes(content)
        session.add(
            HistoricalImport(
                dataset_version_id=version.id,
                storage_path=str(destination.resolve()),
                original_filename=preview["filename"],
                checksum=preview["checksum"],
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
                rows_read=preview["rows_read"],
                rows_written=preview["records"],
                rows_rejected=0,
                details={**preview, "previous_version_id": str(base.id)},
            )
        )
        session.commit()
        return {
            "imported": True,
            "school_years": preview["school_years"],
            "records": preview["records"],
        }
    except Exception:
        session.rollback()
        raise


def history(session):
    return [
        {
            "id": str(job.id),
            "imported_at": job.completed_at,
            **{
                key: (job.details or {}).get(key)
                for key in (
                    "filename",
                    "checksum",
                    "school_years",
                    "records",
                    "matched_districts",
                    "changed_fields",
                )
            },
        }
        for job in session.scalars(
            select(ImportJob)
            .where(ImportJob.importer_name == IMPORTER)
            .order_by(ImportJob.completed_at.desc())
            .limit(50)
        )
    ]
