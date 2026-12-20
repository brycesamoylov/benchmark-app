"""Build a compact, reproducible dashboard database from the K-12 workbook."""

from __future__ import annotations

import csv
import hashlib
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, create_engine, insert, select
from sqlalchemy.orm import Session

from database.base import Base
from database.models import (
    AssessmentResult,
    AttendanceRecord,
    DatasetVersion,
    DemographicRecord,
    DropoutRecord,
    EnrollmentRecord,
    GoalCatalogRevision,
    GoalRevisionStatus,
    GraduationRecord,
    HistoricalImport,
    ImportJob,
)
from database.models.imports import ImportStatus
from packages.goals.catalog import GoalCatalog, load_goal_catalog
from packages.goals.rules import GoalRuleFile, load_goal_rules
from packages.configuration import load_organization
from packages.importers.k12_data import RowContext
from packages.importers.k12_facts import FactTableName, K12FactCoalescer
from packages.importers.k12_references import K12ReferenceResolver

DEMO_DATASET = "k12_data_demo"
DEMO_VERSION = "2024-25"
DEMO_IMPORTER = "k12_demo_snapshot"
_BATCH_SIZE = 500
_FACT_MODELS: dict[FactTableName, type[Any]] = {
    "assessment_results": AssessmentResult,
    "attendance": AttendanceRecord,
    "demographics": DemographicRecord,
    "dropout": DropoutRecord,
    "enrollment": EnrollmentRecord,
    "graduation": GraduationRecord,
}


@dataclass(frozen=True, slots=True)
class PortfolioSchool:
    """One exact building membership under a portfolio organization."""

    portfolio_school_id: str
    portfolio_school_name: str | None
    district_code: str
    building_code: str
    display_order: int
    goal_school_key: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        """Return the source-safe composite school key."""
        return self.district_code, self.building_code


class DemoSnapshotSummary(BaseModel):
    """Bounded result of a demo snapshot build."""

    model_config = ConfigDict(extra="forbid")

    database_path: str
    source_checksum: str
    portfolio_checksum: str
    source_rows_read: int
    facts_written: int
    facts_by_table: dict[str, int]
    portfolio_schools: int
    portfolio_buildings: int
    statewide_facts: int
    district_facts: int = 0
    goal_schools: int = 0
    goals: int = 0
    invalid_records: int
    status: str


def load_portfolio(path: Path) -> list[PortfolioSchool]:
    """Load and validate an exact portfolio CSV without coercing codes to numbers."""
    source = path.expanduser().resolve(strict=True)
    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"district_code", "building_code"}
        fields = set(reader.fieldnames or ())
        if not required.issubset(fields):
            raise ValueError("Portfolio CSV requires district_code and building_code columns")
        schools: list[PortfolioSchool] = []
        seen: set[tuple[str, str]] = set()
        groups: dict[str, tuple[str | None, str, int, str | None]] = {}
        for row_number, row in enumerate(reader, start=2):
            district_code = _code(row.get("district_code"), 5, row_number, "district_code")
            building_code = _code(row.get("building_code"), 5, row_number, "building_code")
            key = (district_code, building_code)
            if key in seen:
                raise ValueError(f"Duplicate portfolio school at CSV row {row_number}")
            portfolio_school_id = (row.get("portfolio_school_id") or "").strip()
            if not portfolio_school_id:
                portfolio_school_id = f"{district_code}-{building_code}"
            portfolio_school_name = (row.get("portfolio_school_name") or "").strip() or None
            goal_school_key = (row.get("goal_school_key") or "").strip() or None
            existing_group = groups.get(portfolio_school_id)
            order_text = (row.get("display_order") or "").strip()
            if order_text:
                display_order = int(order_text)
            elif existing_group is not None:
                display_order = existing_group[2]
            else:
                display_order = len(groups) + 1
            if display_order < 0:
                raise ValueError(f"display_order must be nonnegative at CSV row {row_number}")
            if existing_group is not None:
                existing_name, existing_district, existing_order, existing_goal_key = existing_group
                if existing_district != district_code:
                    raise ValueError(f"Portfolio school spans districts at CSV row {row_number}")
                if existing_order != display_order:
                    raise ValueError(
                        f"Portfolio school has conflicting display_order at CSV row {row_number}"
                    )
                if (
                    existing_name is not None
                    and portfolio_school_name is not None
                    and existing_name != portfolio_school_name
                ):
                    raise ValueError(
                        f"Portfolio school has conflicting names at CSV row {row_number}"
                    )
                portfolio_school_name = portfolio_school_name or existing_name
                if (
                    existing_goal_key is not None
                    and goal_school_key is not None
                    and existing_goal_key != goal_school_key
                ):
                    raise ValueError(
                        f"Portfolio school has conflicting goal_school_key at CSV row {row_number}"
                    )
                goal_school_key = goal_school_key or existing_goal_key
            groups[portfolio_school_id] = (
                portfolio_school_name,
                district_code,
                display_order,
                goal_school_key,
            )
            seen.add(key)
            schools.append(
                PortfolioSchool(
                    portfolio_school_id,
                    portfolio_school_name,
                    district_code,
                    building_code,
                    display_order,
                    goal_school_key,
                )
            )
    if not schools:
        raise ValueError("Portfolio CSV must contain at least one school")
    group_counts = Counter(school.portfolio_school_id for school in schools)
    for portfolio_school_id, count in group_counts.items():
        if count > 1 and not groups[portfolio_school_id][0]:
            raise ValueError(
                f"Multi-building portfolio school {portfolio_school_id!r} requires a name"
            )
    schools = [
        PortfolioSchool(
            school.portfolio_school_id,
            groups[school.portfolio_school_id][0],
            school.district_code,
            school.building_code,
            school.display_order,
            groups[school.portfolio_school_id][3],
        )
        for school in schools
    ]
    goal_key_owners: dict[str, str] = {}
    for school in schools:
        if not school.goal_school_key:
            continue
        owner = goal_key_owners.setdefault(school.goal_school_key, school.portfolio_school_id)
        if owner != school.portfolio_school_id:
            raise ValueError(
                f"goal_school_key {school.goal_school_key!r} is assigned to multiple schools"
            )
    return sorted(
        schools,
        key=lambda school: (school.display_order, school.portfolio_school_id, school.key),
    )


def build_demo_snapshot(
    source_path: Path,
    portfolio_path: Path,
    database_path: Path,
    *,
    sheet: str | None = None,
    rebuild: bool = False,
    goals_path: Path | None = None,
    goal_rules_path: Path | None = None,
) -> DemoSnapshotSummary:
    """Stream configured organization scopes into an idempotent SQLite snapshot."""
    source = source_path.expanduser().resolve(strict=True)
    from packages.importers.k12_data import _iter_source_rows

    # A bounded first iteration validates identifiers before schema/version writes.
    rows = _iter_source_rows(source, sheet, [], [])
    try:
        next(rows, None)
    finally:
        rows.close()

    portfolio_source = portfolio_path.expanduser().resolve(strict=True)
    destination = database_path.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if rebuild and destination.exists():
        destination.unlink()

    schools = load_portfolio(portfolio_source)
    school_keys = {school.key for school in schools}
    district_codes = {school.district_code for school in schools}
    goals_metadata: dict[str, Any] | None = None
    goals_checksum: str | None = None
    if goals_path is not None or goal_rules_path is not None:
        if goals_path is None or goal_rules_path is None:
            raise ValueError("Goal source and evaluation rules must be provided together")
        goal_source = goals_path.expanduser().resolve(strict=True)
        rule_source = goal_rules_path.expanduser().resolve(strict=True)
        catalog = load_goal_catalog(goal_source)
        rules = load_goal_rules(rule_source)
        goals_metadata = _goals_metadata(
            schools,
            catalog,
            rules,
            rule_source.name,
            _sha256(rule_source),
        )
        goals_checksum = _combined_checksum(catalog.source_checksum, _sha256(rule_source))
    source_checksum = _sha256(source)
    portfolio_checksum = _sha256(portfolio_source)
    engine = create_engine(f"sqlite+pysqlite:///{destination.as_posix()}")
    Base.metadata.create_all(engine)

    existing = _existing_summary(
        engine,
        destination,
        source_checksum,
        portfolio_checksum,
        goals_checksum,
    )
    if existing is not None:
        engine.dispose()
        return existing

    version_id, job_id = _start_import(
        engine,
        source,
        schools,
        source_checksum,
        portfolio_checksum,
        goals_metadata,
        goals_checksum,
    )
    coalescer = K12FactCoalescer(
        source,
        sheet=sheet,
        row_filter=lambda row: _include_row(row, school_keys, district_codes),
    )
    counts: Counter[str] = Counter()
    statewide_facts = 0
    district_facts = 0
    found_school_keys: set[tuple[str, str]] = set()
    found_district_codes: set[str] = set()
    buffers: dict[FactTableName, list[dict[str, Any]]] = {
        table_name: [] for table_name in _FACT_MODELS
    }
    try:
        with Session(engine) as session:
            resolver = K12ReferenceResolver(session)
            for payload in coalescer.iter_payloads():
                resolved = resolver.resolve(payload)
                fact = {
                    "dataset_version_id": version_id,
                    **resolved.to_fact_values(),
                }
                buffer = buffers[payload.table_name]
                buffer.append(fact)
                counts[payload.table_name] += 1
                if resolved.reporting_scope == "statewide":
                    statewide_facts += 1
                elif resolved.reporting_scope == "district" and payload.district_code:
                    district_facts += 1
                    found_district_codes.add(payload.district_code)
                elif (
                    resolved.reporting_scope == "school"
                    and payload.district_code
                    and payload.school_code
                ):
                    found_school_keys.add((payload.district_code, payload.school_code))
                if len(buffer) >= _BATCH_SIZE:
                    _flush(session, payload.table_name, buffer)
            missing_school_keys = sorted(school_keys - found_school_keys)
            if missing_school_keys:
                missing = ", ".join(
                    f"{district_code}/{building_code}"
                    for district_code, building_code in missing_school_keys[:10]
                )
                suffix = "" if len(missing_school_keys) <= 10 else ", ..."
                raise ValueError(
                    "Configured portfolio buildings were not found in the source: "
                    f"{missing}{suffix}"
                )
            if goals_metadata is not None:
                missing_district_codes = sorted(district_codes - found_district_codes)
                if missing_district_codes:
                    missing = ", ".join(missing_district_codes[:10])
                    suffix = "" if len(missing_district_codes) <= 10 else ", ..."
                    raise ValueError(
                        "Configured portfolio districts were not found in the source: "
                        f"{missing}{suffix}"
                    )
            for table_name, buffer in buffers.items():
                _flush(session, table_name, buffer)
            session.commit()
        _finish_import(
            engine,
            version_id,
            job_id,
            coalescer.parser.rows_read,
            sum(counts.values()),
            counts,
            coalescer.parser.invalid_records,
            statewide_facts,
            district_facts,
        )
    except Exception as error:
        _fail_import(engine, job_id, str(error))
        engine.dispose()
        raise

    summary = DemoSnapshotSummary(
        database_path=str(destination),
        source_checksum=source_checksum,
        portfolio_checksum=portfolio_checksum,
        source_rows_read=coalescer.parser.rows_read,
        facts_written=sum(counts.values()),
        facts_by_table=dict(sorted(counts.items())),
        portfolio_schools=len({school.portfolio_school_id for school in schools}),
        portfolio_buildings=len(schools),
        statewide_facts=statewide_facts,
        district_facts=district_facts,
        goal_schools=(goals_metadata or {}).get("linked_school_count", 0),
        goals=(goals_metadata or {}).get("linked_goal_count", 0),
        invalid_records=coalescer.parser.invalid_records,
        status=ImportStatus.SUCCEEDED,
    )
    engine.dispose()
    return summary


def _include_row(
    row: RowContext,
    school_keys: set[tuple[str, str]],
    district_codes: set[str],
) -> bool:
    return (
        row.entity_type == "Statewide"
        or (row.district_code, row.school_code) in school_keys
        or (
            row.school_code is None
            and row.district_code in district_codes
            and row.entity_type.endswith("District")
        )
    )


def _flush(session: Session, table_name: FactTableName, buffer: list[dict[str, Any]]) -> None:
    if not buffer:
        return
    session.execute(insert(_FACT_MODELS[table_name]), buffer)
    buffer.clear()


def _start_import(
    engine: Engine,
    source: Path,
    schools: list[PortfolioSchool],
    source_checksum: str,
    portfolio_checksum: str,
    goals_metadata: dict[str, Any] | None,
    goals_checksum: str | None,
) -> tuple[Any, Any]:
    now = datetime.now(UTC)
    portfolio = [
        {
            "portfolio_school_id": school.portfolio_school_id,
            "portfolio_school_name": school.portfolio_school_name,
            "district_code": school.district_code,
            "building_code": school.building_code,
            "display_order": school.display_order,
            "goal_school_key": school.goal_school_key,
        }
        for school in schools
    ]
    with Session(engine) as session:
        existing_version = session.scalar(
            select(DatasetVersion).where(
                DatasetVersion.dataset == DEMO_DATASET,
                DatasetVersion.version == DEMO_VERSION,
                DatasetVersion.checksum == source_checksum,
            )
        )
        if existing_version is not None:
            raise ValueError(
                "Snapshot source already exists with different portfolio; use --rebuild"
            )
        version = DatasetVersion(
            dataset=DEMO_DATASET,
            version=DEMO_VERSION,
            school_year=DEMO_VERSION,
            source=source.name,
            checksum=source_checksum,
            metadata_json={
                "portfolio_title": load_organization().portfolio_title,
                "portfolio_checksum": portfolio_checksum,
                "portfolio": portfolio,
                "goals_checksum": goals_checksum,
                "goals": goals_metadata,
                "validation_status": "running",
            },
        )
        session.add(version)
        session.flush()
        if goals_metadata:
            session.add(
                GoalCatalogRevision(
                    dataset_version_id=version.id,
                    revision=1,
                    status=GoalRevisionStatus.PUBLISHED,
                    metadata_json=goals_metadata,
                    note="Initial imported goal catalog",
                    actor="snapshot-importer",
                    published_at=now,
                )
            )
        session.add(
            HistoricalImport(
                dataset_version_id=version.id,
                storage_path=str(source),
                original_filename=source.name,
                checksum=source_checksum,
                content_type=(
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    if source.suffix.lower() == ".xlsx"
                    else "text/csv"
                ),
                byte_size=source.stat().st_size,
                archived_at=now,
            )
        )
        job = ImportJob(
            dataset_version_id=version.id,
            importer_name=DEMO_IMPORTER,
            status=ImportStatus.RUNNING,
            started_at=now,
            details={
                "portfolio_checksum": portfolio_checksum,
                "goals_checksum": goals_checksum,
            },
        )
        session.add(job)
        session.commit()
        return version.id, job.id


def _finish_import(
    engine: Engine,
    version_id: Any,
    job_id: Any,
    rows_read: int,
    rows_written: int,
    counts: Counter[str],
    invalid_records: int,
    statewide_facts: int,
    district_facts: int,
) -> None:
    with Session(engine) as session:
        version = session.get(DatasetVersion, version_id)
        job = session.get(ImportJob, job_id)
        if version is None or job is None:
            raise RuntimeError("Demo import provenance disappeared")
        metadata = dict(version.metadata_json or {})
        metadata.update(
            {
                "validation_status": "valid" if invalid_records == 0 else "warnings",
                "invalid_records": invalid_records,
                "facts_by_table": dict(sorted(counts.items())),
                "statewide_facts": statewide_facts,
                "district_facts": district_facts,
            }
        )
        version.metadata_json = metadata
        version.row_count = rows_read
        version.imported_at = datetime.now(UTC)
        job.status = ImportStatus.SUCCEEDED
        job.completed_at = datetime.now(UTC)
        job.rows_read = rows_read
        job.rows_written = rows_written
        job.rows_rejected = invalid_records
        job.details = {
            **(job.details or {}),
            "facts_by_table": dict(sorted(counts.items())),
            "statewide_facts": statewide_facts,
            "district_facts": district_facts,
        }
        session.commit()


def _fail_import(engine: Engine, job_id: Any, message: str) -> None:
    with Session(engine) as session:
        job = session.get(ImportJob, job_id)
        if job is not None:
            job.status = ImportStatus.FAILED
            job.completed_at = datetime.now(UTC)
            job.error_message = message[:2000]
            session.commit()


def _existing_summary(
    engine: Engine,
    destination: Path,
    source_checksum: str,
    portfolio_checksum: str,
    goals_checksum: str | None,
) -> DemoSnapshotSummary | None:
    with Session(engine) as session:
        version = session.scalar(
            select(DatasetVersion).where(
                DatasetVersion.dataset == DEMO_DATASET,
                DatasetVersion.version == DEMO_VERSION,
                DatasetVersion.checksum == source_checksum,
            )
        )
        if version is None:
            return None
        metadata = version.metadata_json or {}
        if metadata.get("portfolio_checksum") != portfolio_checksum:
            raise ValueError("Snapshot portfolio changed; rerun with --rebuild")
        if metadata.get("goals_checksum") != goals_checksum:
            raise ValueError("Snapshot goal source changed; rerun with --rebuild")
        latest = session.scalar(
            select(ImportJob)
            .where(
                ImportJob.dataset_version_id == version.id,
                ImportJob.status == ImportStatus.SUCCEEDED,
            )
            .order_by(ImportJob.created_at.desc())
        )
        if latest is None:
            raise ValueError("Snapshot has an incomplete import; rerun with --rebuild")
        skipped = ImportJob(
            dataset_version_id=version.id,
            importer_name=DEMO_IMPORTER,
            status=ImportStatus.SKIPPED,
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            rows_read=0,
            rows_written=0,
            rows_rejected=0,
            details={"reason": "matching source and portfolio already imported"},
        )
        session.add(skipped)
        session.commit()
        facts = {str(key): int(value) for key, value in metadata.get("facts_by_table", {}).items()}
        return DemoSnapshotSummary(
            database_path=str(destination),
            source_checksum=source_checksum,
            portfolio_checksum=portfolio_checksum,
            source_rows_read=version.row_count or 0,
            facts_written=sum(facts.values()),
            facts_by_table=facts,
            portfolio_schools=len(
                {
                    item.get("portfolio_school_id")
                    or f"{item['district_code']}-{item['building_code']}"
                    for item in metadata.get("portfolio", [])
                }
            ),
            portfolio_buildings=len(metadata.get("portfolio", [])),
            statewide_facts=int(metadata.get("statewide_facts", 0)),
            district_facts=int(metadata.get("district_facts", 0)),
            goal_schools=int((metadata.get("goals") or {}).get("linked_school_count", 0)),
            goals=int((metadata.get("goals") or {}).get("linked_goal_count", 0)),
            invalid_records=int(metadata.get("invalid_records", 0)),
            status=ImportStatus.SKIPPED,
        )


def _goals_metadata(
    schools: list[PortfolioSchool],
    catalog: GoalCatalog,
    rules: GoalRuleFile,
    rule_file: str,
    rule_checksum: str,
) -> dict[str, Any]:
    organizations: dict[str, PortfolioSchool] = {}
    for school in schools:
        organizations.setdefault(school.portfolio_school_id, school)
    missing_keys = sorted(
        school.portfolio_school_id
        for school in organizations.values()
        if not school.goal_school_key
    )
    if missing_keys:
        raise ValueError(
            "Portfolio schools require goal_school_key when goals are enabled: "
            + ", ".join(missing_keys[:10])
        )
    catalog_by_key = catalog.by_key
    unknown_keys = sorted(
        {
            school.goal_school_key
            for school in organizations.values()
            if school.goal_school_key is not None and school.goal_school_key not in catalog_by_key
        }
    )
    if unknown_keys:
        raise ValueError("Unknown goal_school_key values: " + ", ".join(unknown_keys[:10]))

    linked_schools = []
    linked_goal_ids: set[str] = set()
    linked_keys: set[str] = set()
    for portfolio_school_id, school in organizations.items():
        assert school.goal_school_key is not None
        goal_school = catalog_by_key[school.goal_school_key]
        linked_keys.add(goal_school.key)
        linked_goal_ids.update(goal.id for goal in goal_school.authorizer_goals)
        linked_goal_ids.update(goal.id for goal in goal_school.micip_goals)
        linked_schools.append(
            {
                "portfolio_school_id": portfolio_school_id,
                "goal_school_key": goal_school.key,
                "name": goal_school.name,
                "contract_heading": goal_school.contract_heading,
                "authorizer_goals": [
                    goal.model_dump(mode="json") for goal in goal_school.authorizer_goals
                ],
                "supporting_targets": [
                    target.model_dump(mode="json") for target in goal_school.supporting_targets
                ],
                "micip_goals": [goal.model_dump(mode="json") for goal in goal_school.micip_goals],
            }
        )
    catalog_goal_ids = {
        goal.id
        for goal_school in catalog.schools
        for goals in (goal_school.authorizer_goals, goal_school.micip_goals)
        for goal in goals
    }
    unknown_rule_ids = sorted(
        rule.goal_id for rule in rules.rules if rule.goal_id not in catalog_goal_ids
    )
    if unknown_rule_ids:
        raise ValueError(
            "Goal evaluation rules do not match source goals: " + ", ".join(unknown_rule_ids)
        )
    authorizer_count = sum(len(item["authorizer_goals"]) for item in linked_schools)
    supporting_count = sum(len(item["supporting_targets"]) for item in linked_schools)
    micip_count = sum(len(item["micip_goals"]) for item in linked_schools)
    return {
        "source_file": catalog.source_file,
        "source_checksum": catalog.source_checksum,
        "rule_file": rule_file,
        "rule_checksum": rule_checksum,
        "rule_version": rules.version,
        "linked_school_count": len(linked_schools),
        "excluded_school_count": len(catalog.schools) - len(linked_schools),
        "excluded_school_keys": sorted(set(catalog_by_key) - linked_keys),
        "authorizer_goal_count": authorizer_count,
        "supporting_target_count": supporting_count,
        "micip_goal_count": micip_count,
        "linked_goal_count": authorizer_count + micip_count,
        "schools": sorted(linked_schools, key=lambda item: item["name"]),
        "rules": [
            rule.model_dump(mode="json") for rule in rules.rules if rule.goal_id in linked_goal_ids
        ],
    }


def _combined_checksum(*values: str) -> str:
    return hashlib.sha256("\n".join(values).encode()).hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _code(value: str | None, width: int, row_number: int, label: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned or not cleaned.isdigit() or len(cleaned) > width:
        raise ValueError(f"Invalid {label} at CSV row {row_number}")
    return cleaned.zfill(width)
