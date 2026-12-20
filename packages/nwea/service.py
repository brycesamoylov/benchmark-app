"""School resolution, import preview, persistence, and analytics for NWEA aggregates."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from database.models import (
    DatasetVersion,
    District,
    NWEAAggregate,
    NWEAImportBatch,
    NWEASeason,
    NWEASubject,
    School,
    SchoolAlias,
)
from packages.importers.demo_snapshot import DEMO_DATASET
from packages.importers.nwea import NWEAPasteRecord, normalize_school_alias, parse_nwea_paste

SEASON_ORDER = {NWEASeason.FALL: 0, NWEASeason.WINTER: 1, NWEASeason.SPRING: 2}
METRIC_FIELDS = (
    "median_growth",
    "percent_meeting_growth",
    "average_achievement_percentile",
)


@dataclass(frozen=True, slots=True)
class NWEASchool:
    """A selectable NWEA school with current-portfolio display context."""

    id: UUID
    name: str
    school_code: str
    district_id: UUID
    district_name: str
    active: bool
    current: bool
    abbreviation: str | None = None
    grade_levels: tuple[str, ...] = ()


def season_label(season: NWEASeason | str) -> str:
    """Return the full Fall-origin period label for an ending season."""
    value = NWEASeason(season)
    return {
        NWEASeason.FALL: "Fall → Fall",
        NWEASeason.WINTER: "Fall → Winter",
        NWEASeason.SPRING: "Fall → Spring",
    }[value]


def school_directory(session: Session) -> list[NWEASchool]:
    """Return canonical current portfolio schools plus preserved historical schools."""
    rows = session.execute(select(School, District).join(District)).all()
    lookup = {
        (district.district_code, school.school_code): (school, district)
        for school, district in rows
    }
    version = _latest_dataset(session)
    memberships = (version.metadata_json or {}).get("portfolio", []) if version else []
    groups: dict[str, list[tuple[School, District, dict[str, Any]]]] = defaultdict(list)
    for membership in memberships:
        pair = lookup.get(
            (str(membership.get("district_code", "")), str(membership.get("building_code", "")))
        )
        if pair is not None:
            groups[str(membership["portfolio_school_id"])].append((*pair, membership))
    current_ids: set[UUID] = set()
    directory: list[NWEASchool] = []
    for entries in groups.values():
        school, district, membership = sorted(
            entries, key=lambda item: (item[0].school_code, item[0].name.casefold())
        )[0]
        current_ids.add(school.id)
        directory.append(
            NWEASchool(
                id=school.id,
                name=str(membership.get("portfolio_school_name") or school.name),
                school_code=school.school_code,
                district_id=district.id,
                district_name=district.name,
                active=school.active,
                current=school.active,
                abbreviation=membership.get("goal_school_key"),
                grade_levels=tuple(
                    sorted(
                        {
                            str(grade)
                            for building, _, _ in entries
                            for grade in (building.grade_levels or [])
                        }
                    )
                ),
            )
        )
    for school, district in rows:
        if school.id in current_ids:
            continue
        directory.append(
            NWEASchool(
                id=school.id,
                name=school.name,
                school_code=school.school_code,
                district_id=district.id,
                district_name=district.name,
                active=school.active,
                current=False,
                grade_levels=tuple(school.grade_levels or []),
            )
        )
    return sorted(directory, key=lambda item: (not item.current, item.name.casefold()))


def preview_import(
    session: Session,
    *,
    year: int,
    season: NWEASeason,
    paste: str,
    resolutions: dict[str, UUID] | None = None,
    exclusions: set[str] | None = None,
) -> dict[str, Any]:
    """Parse, resolve, validate, and diff an NWEA paste without writing data."""
    parsed = parse_nwea_paste(paste)
    directory = school_directory(session)
    schools = {school.id: school for school in directory}
    resolution_map = {
        normalize_school_alias(alias): school_id
        for alias, school_id in (resolutions or {}).items()
        if school_id in schools
    }
    resolvers = _resolvers(session, directory)
    excluded_keys = exclusions or set()
    preview_rows: list[dict[str, Any]] = []
    excluded_rows: list[dict[str, Any]] = []
    unresolved: dict[str, dict[str, Any]] = {}
    errors = [
        {
            "row": error.row,
            "subject": error.subject.value if error.subject else None,
            "field": error.field,
            "message": error.message,
        }
        for error in parsed.errors
    ]
    seen: dict[tuple[UUID, NWEASubject], int] = {}
    for record in parsed.records:
        record_key = _record_key(record)
        school_id, match = _resolve_record(record, resolution_map, resolvers)
        if record_key in excluded_keys:
            excluded_rows.append(
                {
                    "key": record_key,
                    "row": record.row,
                    "acronym": record.acronym,
                    "school_id": str(school_id) if school_id else None,
                    "school_name": schools[school_id].name if school_id else record.acronym,
                    "subject": record.subject.value,
                    "values": _json_values(_record_values(record)),
                }
            )
            continue
        if school_id is None:
            item = unresolved.setdefault(
                record.normalized_acronym,
                {
                    "acronym": record.acronym,
                    "normalized_acronym": record.normalized_acronym,
                    "rows": [],
                    "subjects": [],
                    "keys": [],
                },
            )
            item["rows"].append(record.row)
            if record.subject.value not in item["subjects"]:
                item["subjects"].append(record.subject.value)
            item["keys"].append(record_key)
            continue
        key = (school_id, record.subject)
        if key in seen:
            errors.append(
                {
                    "row": record.row,
                    "subject": record.subject.value,
                    "field": "School",
                    "message": (
                        f"Duplicate {record.subject.value.upper()} record for "
                        f"{schools[school_id].name}; first found on row {seen[key]}."
                    ),
                }
            )
            continue
        seen[key] = record.row
        existing = session.scalar(
            select(NWEAAggregate).where(
                NWEAAggregate.school_id == school_id,
                NWEAAggregate.year == year,
                NWEAAggregate.season == season,
                NWEAAggregate.subject == record.subject,
            )
        )
        values = _record_values(record)
        previous = _aggregate_values(existing) if existing else None
        status = "new" if existing is None else "unchanged" if previous == values else "updated"
        preview_rows.append(
            {
                "row": record.row,
                "key": record_key,
                "acronym": record.acronym,
                "normalized_acronym": record.normalized_acronym,
                "match": match,
                "school_id": str(school_id),
                "school_name": schools[school_id].name,
                "current": schools[school_id].current,
                "subject": record.subject.value,
                "year": year,
                "season": season.value,
                "period_label": season_label(season),
                "status": status,
                "values": _json_values(values),
                "previous": _json_values(previous) if previous else None,
                "changes": _changes(previous, values),
            }
        )
    counts = {
        status: sum(row["status"] == status for row in preview_rows)
        for status in ("new", "updated", "unchanged")
    }
    counts.update(
        {
            "errors": len(errors),
            "unresolved": len(unresolved),
            "excluded": len(excluded_rows),
        }
    )
    return {
        "year": year,
        "season": season.value,
        "period_label": season_label(season),
        "rows": preview_rows,
        "excluded_rows": excluded_rows,
        "errors": errors[:100],
        "unresolved": list(unresolved.values()),
        "counts": counts,
        "can_apply": not errors and not unresolved and bool(preview_rows),
        "school_options": [_school_json(school) for school in directory],
        "district_options": _district_options(session),
    }


def apply_import(
    session: Session,
    *,
    year: int,
    season: NWEASeason,
    paste: str,
    resolutions: dict[str, UUID] | None = None,
    exclusions: set[str] | None = None,
    actor: str = "local-admin",
) -> dict[str, Any]:
    """Atomically save aliases and upsert a fully valid previewed NWEA paste."""
    preview = preview_import(
        session,
        year=year,
        season=season,
        paste=paste,
        resolutions=resolutions,
        exclusions=exclusions,
    )
    if not preview["can_apply"]:
        raise HTTPException(
            status_code=422,
            detail="Resolve every school and correct every validation error before applying.",
        )
    manual_aliases = {
        row["normalized_acronym"] for row in preview["rows"] if row["match"] == "manual"
    }
    for alias, school_id in (resolutions or {}).items():
        if normalize_school_alias(alias) in manual_aliases:
            _save_alias(session, alias, school_id)
    now = datetime.now(UTC)
    batch = NWEAImportBatch(
        year=year,
        season=season,
        actor=actor,
        records_new=preview["counts"]["new"],
        records_updated=preview["counts"]["updated"],
        records_unchanged=preview["counts"]["unchanged"],
        applied_at=now,
    )
    session.add(batch)
    session.flush()
    for row in preview["rows"]:
        if row["status"] == "unchanged":
            continue
        school_id = UUID(row["school_id"])
        subject = NWEASubject(row["subject"])
        aggregate = session.scalar(
            select(NWEAAggregate).where(
                NWEAAggregate.school_id == school_id,
                NWEAAggregate.year == year,
                NWEAAggregate.season == season,
                NWEAAggregate.subject == subject,
            )
        )
        if aggregate is None:
            aggregate = NWEAAggregate(
                school_id=school_id,
                year=year,
                season=season,
                subject=subject,
            )
            session.add(aggregate)
        for field in METRIC_FIELDS:
            setattr(aggregate, field, _decimal(row["values"][field]))
        aggregate.import_batch_id = batch.id
    session.commit()
    return {"batch_id": str(batch.id), "counts": preview["counts"], "applied_at": now}


def overview_response(
    session: Session,
    *,
    year: int | None,
    season: NWEASeason | None,
    subject: NWEASubject,
    include_former: bool,
) -> dict[str, Any]:
    """Return period KPIs, school comparison rows, and scatterplot points."""
    selected_year, selected_season = _selected_period(session, year, season)
    directory = {school.id: school for school in school_directory(session)}
    records = _period_records(
        session, selected_year, selected_season, subject, directory, include_former
    )
    previous_records = {
        record.school_id: record
        for record in _period_records(
            session,
            selected_year - 1,
            selected_season,
            subject,
            directory,
            include_former,
        )
    }
    school_rows = []
    for record in records:
        school = directory[record.school_id]
        previous = previous_records.get(record.school_id)
        values = _aggregate_values(record)
        previous_values = _aggregate_values(previous) if previous else None
        school_rows.append(
            {
                "school_id": str(school.id),
                "school_name": school.name,
                "school_code": school.school_code,
                "current": school.current,
                **_json_values(values),
                "previous": _json_values(previous_values) if previous_values else None,
                "changes": _changes(previous_values, values),
            }
        )
    kpis = []
    for field, label in (
        ("median_growth", "Median Growth"),
        ("percent_meeting_growth", "Percent Meeting Growth"),
        ("average_achievement_percentile", "Average Achievement Percentile"),
    ):
        current = _average(getattr(record, field) for record in records)
        prior = _average(getattr(record, field) for record in previous_records.values())
        kpis.append(
            {
                "metric": field,
                "label": label,
                "value": current,
                "prior_value": prior,
                "change": _difference(current, prior),
                "schools_included": sum(getattr(record, field) is not None for record in records),
                "calculation_label": "Average across schools",
            }
        )
    latest_update = max((record.updated_at for record in records), default=None)
    return {
        "selection": _selection(selected_year, selected_season, subject),
        "available": _available_options(session),
        "kpis": kpis,
        "schools": school_rows,
        "scatterplot": [
            {
                "school_id": row["school_id"],
                "school_name": row["school_name"],
                "x": row["average_achievement_percentile"],
                "y": row["median_growth"],
                "percent_meeting_growth": row["percent_meeting_growth"],
            }
            for row in school_rows
        ],
        "last_updated": latest_update,
        "include_former": include_former,
        "methodology": {
            "source": "NWEA MAP Growth aggregate spreadsheet",
            "aggregation": (
                "Each displayed portfolio value is an unweighted average across reported schools; "
                "it is not a student-level portfolio percentile."
            ),
            "period": "Every period begins in Fall and ends in the selected season.",
            "missing": "Blank source cells remain unavailable and are never converted to zero.",
        },
    }


def school_history_response(
    session: Session, school_id: UUID | None, include_former: bool
) -> dict[str, Any]:
    """Return ELA and Math history for one selected NWEA school."""
    directory = school_directory(session)
    allowed = [school for school in directory if include_former or school.current]
    selected = next((school for school in allowed if school.id == school_id), None)
    if selected is None and allowed:
        school_ids_with_data = set(session.scalars(select(NWEAAggregate.school_id)).all())
        selected = next(
            (school for school in allowed if school.id in school_ids_with_data), allowed[0]
        )
    if selected is None:
        return {"school": None, "school_options": [], "history": []}
    records = session.scalars(
        select(NWEAAggregate)
        .where(NWEAAggregate.school_id == selected.id)
        .order_by(NWEAAggregate.year, NWEAAggregate.season, NWEAAggregate.subject)
    ).all()
    return {
        "school": _school_json(selected),
        "school_options": [_school_json(school) for school in allowed],
        "history": [_aggregate_json(record, selected) for record in records],
        "last_updated": max((record.updated_at for record in records), default=None),
    }


def trends_response(
    session: Session,
    *,
    metric: str,
    subject: NWEASubject,
    season: NWEASeason,
    school_ids: list[UUID],
    include_former: bool,
) -> dict[str, Any]:
    """Return a bounded multi-school series and latest year-over-year change table."""
    if metric not in METRIC_FIELDS:
        raise HTTPException(status_code=422, detail="Unsupported NWEA trend metric")
    if len(school_ids) > 5:
        raise HTTPException(status_code=422, detail="Select no more than five schools")
    directory_list = school_directory(session)
    allowed = {school.id: school for school in directory_list if include_former or school.current}
    selected_ids = [school_id for school_id in school_ids if school_id in allowed]
    if not selected_ids:
        available_ids = set(
            session.scalars(
                select(NWEAAggregate.school_id).where(
                    NWEAAggregate.subject == subject,
                    NWEAAggregate.season == season,
                )
            ).all()
        )
        selected_ids = [
            school.id
            for school in directory_list
            if school.id in allowed and school.id in available_ids
        ][:3]
    records = session.scalars(
        select(NWEAAggregate)
        .where(
            NWEAAggregate.school_id.in_(selected_ids),
            NWEAAggregate.subject == subject,
            NWEAAggregate.season == season,
        )
        .order_by(NWEAAggregate.year)
    ).all()
    by_school: dict[UUID, list[NWEAAggregate]] = defaultdict(list)
    for record in records:
        by_school[record.school_id].append(record)
    series = []
    change_rows = []
    for school_id_value in selected_ids:
        school = allowed[school_id_value]
        school_records = by_school[school_id_value]
        points = [
            {"year": record.year, "value": _number(getattr(record, metric))}
            for record in school_records
        ]
        series.append({"school_id": str(school.id), "school_name": school.name, "points": points})
        reported = [point for point in points if point["value"] is not None]
        if len(reported) >= 2:
            previous, current = reported[-2:]
            change_rows.append(
                {
                    "school_id": str(school.id),
                    "school_name": school.name,
                    "previous_year": previous["year"],
                    "previous_value": previous["value"],
                    "current_year": current["year"],
                    "current_value": current["value"],
                    "change": _difference(current["value"], previous["value"]),
                }
            )
    return {
        "metric": metric,
        "subject": subject.value,
        "season": season.value,
        "period_label": season_label(season),
        "series": series,
        "change_rows": change_rows,
        "school_options": [_school_json(school) for school in allowed.values()],
    }


def admin_data_response(
    session: Session,
    *,
    year: int | None = None,
    season: NWEASeason | None = None,
    subject: NWEASubject | None = None,
) -> dict[str, Any]:
    """Return bounded stored records, aliases, history, coverage, and school options."""
    directory = {school.id: school for school in school_directory(session)}
    query = select(NWEAAggregate).order_by(
        NWEAAggregate.year.desc(), NWEAAggregate.season.desc(), NWEAAggregate.subject
    )
    if year is not None:
        query = query.where(NWEAAggregate.year == year)
    if season is not None:
        query = query.where(NWEAAggregate.season == season)
    if subject is not None:
        query = query.where(NWEAAggregate.subject == subject)
    records = session.scalars(query.limit(500)).all()
    aliases = session.execute(
        select(SchoolAlias, School).join(School).order_by(SchoolAlias.normalized_alias)
    ).all()
    batches = session.scalars(
        select(NWEAImportBatch).order_by(NWEAImportBatch.applied_at.desc()).limit(100)
    ).all()
    linked_counts: dict[UUID, int] = {
        batch_id: count
        for batch_id, count in session.execute(
            select(NWEAAggregate.import_batch_id, func.count(NWEAAggregate.id))
            .where(NWEAAggregate.import_batch_id.is_not(None))
            .group_by(NWEAAggregate.import_batch_id)
        ).all()
        if batch_id is not None
    }
    coverage_rows = session.execute(
        select(NWEAAggregate.year, NWEAAggregate.season, NWEAAggregate.school_id).distinct()
    ).all()
    coverage: dict[tuple[int, NWEASeason], set[UUID]] = defaultdict(set)
    for coverage_year, coverage_season, school_id in coverage_rows:
        coverage[(coverage_year, coverage_season)].add(school_id)
    current_ids = {school.id for school in directory.values() if school.current}
    return {
        "records": [
            _aggregate_json(record, directory.get(record.school_id))
            for record in records
            if record.school_id in directory
        ],
        "aliases": [
            {
                "id": str(alias.id),
                "alias": alias.alias,
                "normalized_alias": alias.normalized_alias,
                "school_id": str(school.id),
                "school_name": directory.get(school.id, _fallback_school(school)).name,
                "updated_at": alias.updated_at,
            }
            for alias, school in aliases
        ],
        "history": [
            {
                "id": str(batch.id),
                "year": batch.year,
                "season": batch.season.value,
                "period_label": season_label(batch.season),
                "actor": batch.actor,
                "records_new": batch.records_new,
                "records_updated": batch.records_updated,
                "records_unchanged": batch.records_unchanged,
                "records_linked": linked_counts.get(batch.id, 0),
                "can_remove": _import_removal_block_reason(batch, linked_counts.get(batch.id, 0))
                is None,
                "removal_block_reason": _import_removal_block_reason(
                    batch, linked_counts.get(batch.id, 0)
                ),
                "applied_at": batch.applied_at,
            }
            for batch in batches
        ],
        "coverage": [
            {
                "year": coverage_year,
                "season": coverage_season.value,
                "period_label": season_label(coverage_season),
                "schools_with_data": len(ids),
                "current_schools_with_data": len(ids & current_ids),
                "current_school_count": len(current_ids),
            }
            for (coverage_year, coverage_season), ids in sorted(
                coverage.items(),
                key=lambda item: (item[0][0], SEASON_ORDER[item[0][1]]),
                reverse=True,
            )
        ],
        "school_options": [_school_json(school) for school in directory.values()],
        "district_options": _district_options(session),
        "available": _available_options(session),
    }


def save_alias(session: Session, alias_id: UUID, school_id: UUID) -> SchoolAlias:
    """Correct one alias for future imports without rewriting historical aggregate links."""
    alias = session.get(SchoolAlias, alias_id)
    if alias is None:
        raise HTTPException(status_code=404, detail="School alias was not found")
    if session.get(School, school_id) is None:
        raise HTTPException(status_code=404, detail="School was not found")
    alias.school_id = school_id
    session.commit()
    return alias


def update_aggregate(
    session: Session,
    aggregate_id: UUID,
    *,
    school_id: UUID,
    year: int,
    season: NWEASeason,
    subject: NWEASubject,
    median_growth: Decimal | None,
    percent_meeting_growth: Decimal | None,
    average_achievement_percentile: Decimal | None,
) -> NWEAAggregate:
    """Manually correct one aggregate while preserving the natural-key constraint."""
    aggregate = session.get(NWEAAggregate, aggregate_id)
    if aggregate is None:
        raise HTTPException(status_code=404, detail="NWEA record was not found")
    if session.get(School, school_id) is None:
        raise HTTPException(status_code=404, detail="School was not found")
    duplicate = session.scalar(
        select(NWEAAggregate).where(
            NWEAAggregate.school_id == school_id,
            NWEAAggregate.year == year,
            NWEAAggregate.season == season,
            NWEAAggregate.subject == subject,
            NWEAAggregate.id != aggregate_id,
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=409,
            detail="A record already exists for this school, year, period, and subject",
        )
    aggregate.school_id = school_id
    aggregate.year = year
    aggregate.season = season
    aggregate.subject = subject
    aggregate.median_growth = median_growth
    aggregate.percent_meeting_growth = percent_meeting_growth
    aggregate.average_achievement_percentile = average_achievement_percentile
    session.commit()
    return aggregate


def delete_aggregate(session: Session, aggregate_id: UUID) -> None:
    """Delete one explicitly identified NWEA aggregate without affecting its import batch."""
    aggregate = session.get(NWEAAggregate, aggregate_id)
    if aggregate is None:
        raise HTTPException(status_code=404, detail="NWEA record was not found")
    session.delete(aggregate)
    session.commit()


def delete_import_batch(session: Session, batch_id: UUID) -> int:
    """Remove one intact, non-overwriting import and every record it created."""
    batch = session.get(NWEAImportBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="NWEA import was not found")
    linked_count = (
        session.scalar(
            select(func.count(NWEAAggregate.id)).where(NWEAAggregate.import_batch_id == batch_id)
        )
        or 0
    )
    block_reason = _import_removal_block_reason(batch, linked_count)
    if block_reason is not None:
        raise HTTPException(status_code=409, detail=block_reason)
    session.execute(delete(NWEAAggregate).where(NWEAAggregate.import_batch_id == batch_id))
    session.delete(batch)
    session.commit()
    return linked_count


def _import_removal_block_reason(batch: NWEAImportBatch, linked_count: int) -> str | None:
    """Explain why deleting a historical batch would not be a complete rollback."""
    if batch.records_updated:
        return (
            "This import updated existing records, so their earlier values cannot be restored "
            "as a batch. Correct or delete those records individually."
        )
    if linked_count != batch.records_new:
        return (
            "Some records from this import were changed or deleted after it was applied, so the "
            "original batch can no longer be removed safely."
        )
    return None


def create_historical_school(
    session: Session,
    *,
    district_id: UUID,
    school_code: str,
    name: str,
    alias: str,
) -> NWEASchool:
    """Register a genuinely missing former school and its first exact NWEA alias."""
    district = session.get(District, district_id)
    if district is None:
        raise HTTPException(status_code=404, detail="District was not found")
    existing = session.scalar(
        select(School).where(
            School.district_id == district_id,
            (School.school_code == school_code.strip()) | (School.name == name.strip()),
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="A school with this code or name already exists in the selected district",
        )
    school = School(
        district_id=district_id,
        school_code=school_code.strip(),
        name=name.strip(),
        active=False,
    )
    session.add(school)
    session.flush()
    _save_alias(session, alias, school.id)
    session.commit()
    return NWEASchool(
        id=school.id,
        name=school.name,
        school_code=school.school_code,
        district_id=district.id,
        district_name=district.name,
        active=False,
        current=False,
    )


def _resolvers(
    session: Session, directory: list[NWEASchool]
) -> tuple[dict[str, UUID], dict[str, UUID], dict[str, UUID]]:
    alias_map = {
        alias.normalized_alias: alias.school_id
        for alias in session.scalars(select(SchoolAlias)).all()
    }
    code_candidates: dict[str, list[UUID]] = defaultdict(list)
    for school in directory:
        code_candidates[normalize_school_alias(school.school_code)].append(school.id)
    code_map = {key: ids[0] for key, ids in code_candidates.items() if len(ids) == 1}
    portfolio_map: dict[str, UUID] = {}
    version = _latest_dataset(session)
    metadata = (version.metadata_json or {}) if version else {}
    memberships = metadata.get("portfolio", [])
    by_portfolio: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for membership in memberships:
        by_portfolio[str(membership["portfolio_school_id"])].append(membership)
    school_by_key = {(school.district_id, school.school_code): school.id for school in directory}
    district_ids = {
        district.district_code: district.id for district in session.scalars(select(District)).all()
    }
    for portfolio_id, entries in by_portfolio.items():
        entry = sorted(entries, key=lambda item: str(item["building_code"]))[0]
        district_id = district_ids.get(str(entry["district_code"]))
        if district_id is None:
            continue
        school_id = school_by_key.get((district_id, str(entry["building_code"])))
        if school_id is None:
            continue
        for identifier in (portfolio_id, entry.get("goal_school_key")):
            if identifier:
                portfolio_map[normalize_school_alias(str(identifier))] = school_id
    from packages.configuration import load_organization

    names = {school.name: school.id for school in directory}
    for alias, canonical in load_organization().school_aliases.items():
        ident = (
            names.get(canonical)
            or code_map.get(normalize_school_alias(canonical))
            or portfolio_map.get(normalize_school_alias(canonical))
        )
        if ident is not None:
            alias_map.setdefault(normalize_school_alias(alias), ident)
    return alias_map, code_map, portfolio_map


def _resolve_record(
    record: NWEAPasteRecord,
    resolutions: dict[str, UUID],
    resolvers: tuple[dict[str, UUID], dict[str, UUID], dict[str, UUID]],
) -> tuple[UUID | None, str | None]:
    if record.normalized_acronym in resolutions:
        return resolutions[record.normalized_acronym], "manual"
    for label, resolver in zip(("alias", "school_code", "portfolio_key"), resolvers, strict=True):
        if record.normalized_acronym in resolver:
            return resolver[record.normalized_acronym], label
    return None, None


def _save_alias(session: Session, alias_value: str, school_id: UUID) -> SchoolAlias:
    normalized = normalize_school_alias(alias_value)
    alias = session.scalar(select(SchoolAlias).where(SchoolAlias.normalized_alias == normalized))
    if alias is not None and alias.school_id != school_id:
        raise HTTPException(status_code=409, detail=f"Alias {alias_value} already maps elsewhere")
    if alias is None:
        alias = SchoolAlias(
            school_id=school_id,
            alias=alias_value.strip(),
            normalized_alias=normalized,
            source="nwea",
        )
        session.add(alias)
    return alias


def _latest_dataset(session: Session) -> DatasetVersion | None:
    return session.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.dataset == DEMO_DATASET)
        .order_by(DatasetVersion.imported_at.desc())
    )


def _selected_period(
    session: Session, year: int | None, season: NWEASeason | None
) -> tuple[int, NWEASeason]:
    if year is not None and season is not None:
        return year, season
    periods = session.execute(select(NWEAAggregate.year, NWEAAggregate.season).distinct()).all()
    if not periods:
        now = datetime.now(UTC)
        return year or now.year, season or NWEASeason.SPRING
    latest_year, latest_season = max(periods, key=lambda item: (item[0], SEASON_ORDER[item[1]]))
    return year or latest_year, season or latest_season


def _period_records(
    session: Session,
    year: int,
    season: NWEASeason,
    subject: NWEASubject,
    directory: dict[UUID, NWEASchool],
    include_former: bool,
) -> list[NWEAAggregate]:
    records = session.scalars(
        select(NWEAAggregate).where(
            NWEAAggregate.year == year,
            NWEAAggregate.season == season,
            NWEAAggregate.subject == subject,
        )
    ).all()
    return [
        record
        for record in records
        if record.school_id in directory and (include_former or directory[record.school_id].current)
    ]


def _available_options(session: Session) -> dict[str, Any]:
    periods = session.execute(select(NWEAAggregate.year, NWEAAggregate.season).distinct()).all()
    years = sorted({year for year, _ in periods}, reverse=True)
    seasons = [
        {"value": season.value, "label": season_label(season)}
        for season in (NWEASeason.FALL, NWEASeason.WINTER, NWEASeason.SPRING)
    ]
    return {"years": years, "seasons": seasons, "subjects": ["ela", "math"]}


def _selection(year: int, season: NWEASeason, subject: NWEASubject) -> dict[str, Any]:
    return {
        "year": year,
        "season": season.value,
        "period_label": season_label(season),
        "subject": subject.value,
        "subject_label": subject.value.upper() if subject == NWEASubject.ELA else "Math",
    }


def _record_values(record: NWEAPasteRecord) -> dict[str, Decimal | None]:
    return {field: getattr(record, field) for field in METRIC_FIELDS}


def _record_key(record: NWEAPasteRecord) -> str:
    return f"{record.row}:{record.subject.value}"


def _aggregate_values(record: NWEAAggregate | None) -> dict[str, Decimal | None]:
    if record is None:
        return {field: None for field in METRIC_FIELDS}
    return {field: getattr(record, field) for field in METRIC_FIELDS}


def _changes(
    previous: dict[str, Decimal | None] | None, current: dict[str, Decimal | None]
) -> dict[str, dict[str, float | None]]:
    return {
        field: {
            "before": _number(previous[field]) if previous else None,
            "after": _number(current[field]),
            "delta": _difference(
                _number(current[field]), _number(previous[field]) if previous else None
            ),
        }
        for field in METRIC_FIELDS
    }


def _json_values(values: dict[str, Decimal | None] | None) -> dict[str, float | None]:
    if values is None:
        return {field: None for field in METRIC_FIELDS}
    return {field: _number(value) for field, value in values.items()}


def _average(values: Any) -> float | None:
    reported = [Decimal(value) for value in values if value is not None]
    return round(float(sum(reported) / len(reported)), 2) if reported else None


def _difference(current: float | None, prior: float | None) -> float | None:
    return round(current - prior, 2) if current is not None and prior is not None else None


def _decimal(value: float | int | str | None) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None


def _number(value: Decimal | float | int | None) -> float | None:
    return float(value) if value is not None else None


def _school_json(school: NWEASchool) -> dict[str, Any]:
    return {
        "id": str(school.id),
        "name": school.name,
        "school_code": school.school_code,
        "district_id": str(school.district_id),
        "district_name": school.district_name,
        "active": school.active,
        "current": school.current,
        "abbreviation": school.abbreviation,
        "grade_levels": list(school.grade_levels),
    }


def _fallback_school(school: School) -> NWEASchool:
    return NWEASchool(
        id=school.id,
        name=school.name,
        school_code=school.school_code,
        district_id=school.district_id,
        district_name="",
        active=school.active,
        current=False,
    )


def _aggregate_json(record: NWEAAggregate, school: NWEASchool | None) -> dict[str, Any]:
    return {
        "id": str(record.id),
        "school_id": str(record.school_id),
        "school_name": school.name if school else "Unknown school",
        "school_code": school.school_code if school else "",
        "current": school.current if school else False,
        "year": record.year,
        "season": record.season.value,
        "period_label": season_label(record.season),
        "subject": record.subject.value,
        **_json_values(_aggregate_values(record)),
        "import_batch_id": str(record.import_batch_id) if record.import_batch_id else None,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


def _district_options(session: Session) -> list[dict[str, str]]:
    return [
        {"id": str(district.id), "name": district.name, "code": district.district_code}
        for district in session.scalars(select(District).order_by(District.name)).all()
    ]
