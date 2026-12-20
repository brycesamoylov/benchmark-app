"""Persist calculator snapshots atomically and select aggregates without recalculation."""

import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select, inspect
from sqlalchemy.orm import Session

from database.models.nwea_results import NWEACalculatorImport, NWEACalculatorResult
from packages.nwea_results.schema import SEASONS, Export, logical_key, metric_family


def ensure_schema(engine):
    for model in (NWEACalculatorResult, NWEACalculatorImport):
        model.__table__.create(engine, checkfirst=True)


def scope(export: Export):
    filters = [
        NWEACalculatorResult.school_year == export.school_year,
        NWEACalculatorResult.season == export.season,
    ]
    if export.export_type == "incremental":
        filters.append(NWEACalculatorResult.district_name.in_(export.affected_districts))
    return filters


def preview(session: Session, export: Export, raw: bytes):
    existing = session.scalars(select(NWEACalculatorResult).where(*scope(export))).all()
    checksum = hashlib.sha256(raw).hexdigest()
    digest = hashlib.sha256(
        json.dumps(
            sorted((row.logical_key, json.dumps(row.data, sort_keys=True)) for row in existing)
        ).encode()
    ).hexdigest()
    return {
        "schema_version": export.schema_version,
        "export_type": export.export_type,
        "school_year": export.school_year,
        "season": export.season,
        "term": export.term,
        "affected_districts": export.affected_districts,
        "record_count": len(export.results),
        "records_replaced": len(existing),
        "checksum": checksum,
        "confirmation_token": hashlib.sha256(f"{checksum}:{digest}".encode()).hexdigest(),
        "privacy_verified": True,
        "minimum_n": export.privacy.minimum_n,
        "scope_description": "Entire portfolio for this school year and testing window"
        if export.export_type == "full"
        else "Only the listed districts for this school year and testing window",
    }


def apply(session: Session, export: Export, raw: bytes, filename: str, token: str):
    summary = preview(session, export, raw)
    if token != summary["confirmation_token"]:
        raise ValueError(
            "The file or affected data changed after preview. Preview again before importing."
        )
    session.execute(delete(NWEACalculatorResult).where(*scope(export)))
    for result in export.results:
        row = result.model_dump()
        session.add(
            NWEACalculatorResult(
                logical_key=logical_key(row),
                district_name=result.district_name,
                school_year=result.school_year,
                season=result.season,
                data=row,
            )
        )
    session.add(
        NWEACalculatorImport(
            imported_at=datetime.now(UTC),
            filename=filename,
            checksum=summary["checksum"],
            schema_version=export.schema_version,
            export_type=export.export_type,
            school_year=export.school_year,
            season=export.season,
            affected_districts=export.affected_districts,
            record_count=len(export.results),
        )
    )
    session.commit()
    return summary


def get_context(session: Session, can_manage: bool):
    # Only dimension metadata is returned here, never a full results dump.
    columns = ("district_name", "school_name", "school_year", "season", "population", "subject")
    dimensions = {
        tuple(row)
        for row in session.execute(
            select(*(NWEACalculatorResult.data[key].as_string() for key in columns)).distinct()
        )
    }
    years = sorted({row[2] for row in dimensions}, reverse=True)
    history = session.scalars(
        select(NWEACalculatorImport).order_by(NWEACalculatorImport.imported_at.desc()).limit(100)
    ).all()
    district_names = sorted({row[0] for row in dimensions})
    portfolio_districts = None
    display_names = {}
    if {"schools", "districts", "dataset_versions"}.issubset(
        inspect(session.get_bind()).get_table_names()
    ):
        from packages.nwea.service import school_directory
        from packages.importers.nwea import normalize_school_alias

        directory = [s for s in school_directory(session) if s.current]
        if directory:
            aliases = {
                normalize_school_alias(name): s.name
                for s in directory
                for name in (s.name, s.district_name)
            }
            # Existing approved aggregate district aliases; stored identities remain untouched.
            from packages.configuration import load_organization

            aliases.update(
                {
                    normalize_school_alias(raw): canonical
                    for raw, canonical in load_organization().display_names.items()
                    if canonical in {s.name for s in directory}
                }
            )
            display_names = {
                raw: aliases[normalize_school_alias(raw)]
                for raw in district_names
                if normalize_school_alias(raw) in aliases
            }
            portfolio_districts = [raw for raw in district_names if raw in display_names]
    return {
        "can_manage": can_manage,
        "districts": district_names,
        "portfolio_districts": portfolio_districts,
        "district_display_names": display_names,
        "years": years,
        "dimensions": [
            dict(
                zip(
                    ("district", "building", "school_year", "season", "population", "subject"),
                    row,
                    strict=True,
                )
            )
            for row in sorted(dimensions, key=lambda item: tuple(str(value) for value in item))
        ],
        "history": [
            {
                "id": str(row.id),
                "imported_at": row.imported_at.replace(tzinfo=UTC).isoformat(),
                "filename": row.filename,
                "schema_version": row.schema_version,
                "export_type": row.export_type,
                "school_year": row.school_year,
                "season": row.season,
                "affected_districts": row.affected_districts,
                "record_count": row.record_count,
                "checksum": row.checksum,
                "can_remove": can_manage and not removal_blocker(session, row),
            }
            for row in history
        ],
    }


def removal_blocker(session: Session, batch: NWEACalculatorImport):
    newer = session.scalars(
        select(NWEACalculatorImport).where(
            NWEACalculatorImport.school_year == batch.school_year,
            NWEACalculatorImport.season == batch.season,
            NWEACalculatorImport.imported_at > batch.imported_at,
        )
    ).all()
    return any(
        batch.export_type == "full"
        or row.export_type == "full"
        or set(batch.affected_districts).intersection(row.affected_districts)
        for row in newer
    )


def remove_import(session: Session, import_id: UUID):
    batch = session.get(NWEACalculatorImport, import_id)
    if batch is None:
        raise LookupError("NWEA import not found")
    if removal_blocker(session, batch):
        raise ValueError(
            "A newer import overlaps this import. Remove the newer import first, or import a corrected snapshot."
        )
    filters = [
        NWEACalculatorResult.school_year == batch.school_year,
        NWEACalculatorResult.season == batch.season,
    ]
    if batch.export_type == "incremental":
        filters.append(NWEACalculatorResult.district_name.in_(batch.affected_districts))
    removed = session.execute(delete(NWEACalculatorResult).where(*filters)).rowcount
    session.delete(batch)
    session.commit()
    return {"removed_records": removed}


def metric_map(rows):
    return {metric_family(row["metric"]): row for row in rows}


def get_performance(session: Session, year: str, season: str, population: str, subject: str):
    """Compare authoritative combined districts; never aggregate building results."""
    context = get_context(session, False)
    return {
        "selection": dict(school_year=year, season=season, population=population, subject=subject),
        "rows": [
            {
                "district": district,
                "metrics": get_dashboard(session, district, "", year, season, population, subject)[
                    "metrics"
                ],
            }
            for district in context["districts"]
        ],
    }


def get_dashboard(
    session: Session,
    district: str,
    building: str,
    year: str,
    season: str,
    population: str,
    subject: str,
):
    # All history for one district; the service is the sole filtering layer.
    records = [
        row.data
        for row in session.scalars(
            select(NWEACalculatorResult).where(NWEACalculatorResult.district_name == district)
        ).all()
    ]
    selected_building = building or None
    same_window = [
        row
        for row in records
        if (row["school_year"], row["season"], row["subject"]) == (year, season, subject)
    ]
    metrics = metric_map(
        [
            row
            for row in same_window
            if row["school_name"] == selected_building and row["population"] == population
        ]
    )
    building_names = sorted(
        {row["school_name"] for row in same_window if row["school_name"] is not None}
    )
    breakdown = (
        [
            {
                "building": name,
                "metrics": metric_map(
                    [
                        row
                        for row in same_window
                        if row["school_name"] == name and row["population"] == population
                    ]
                ),
            }
            for name in building_names
        ]
        if not building and len(building_names) > 1
        else []
    )
    # Compare the same grade context; never mix a band with an unbanded cohort.
    _, separator, grade_context = population.partition(" | grades ")
    suffix = " | grades " + grade_context if separator else ""
    populations = ("All tested students" + suffix, "3+ year district cohort" + suffix)
    comparison = [
        {
            "population": name,
            "metrics": metric_map(
                [
                    row
                    for row in same_window
                    if row["school_name"] == selected_building and row["population"] == name
                ]
            ),
        }
        for name in populations
    ]
    if not all(row["metrics"] for row in comparison):
        comparison = []
    historical = [
        row
        for row in records
        if (row["school_name"], row["population"], row["subject"])
        == (selected_building, population, subject)
    ]
    periods = sorted(
        {(row["school_year"], row["season"]) for row in historical},
        key=lambda key: (key[0], SEASONS[key[1]]),
    )
    trend = [
        {
            "school_year": y,
            "season": s,
            "label": f"{s} {y.split('-')[0] if s == 'Fall' else y.split('-')[1]}",
            "metrics": metric_map(
                [row for row in historical if (row["school_year"], row["season"]) == (y, s)]
            ),
        }
        for y, s in periods
    ]
    # Find this district's latest applicable update, including full removals.
    imports = session.scalars(
        select(NWEACalculatorImport)
        .where(NWEACalculatorImport.school_year == year, NWEACalculatorImport.season == season)
        .order_by(NWEACalculatorImport.imported_at.desc())
    ).all()
    latest = next(
        (
            item
            for item in imports
            if item.export_type == "full" or district in item.affected_districts
        ),
        None,
    )
    return {
        "selection": {
            "district": district,
            "building": building,
            "school_year": year,
            "season": season,
            "population": population,
            "subject": subject,
        },
        "metrics": metrics,
        "breakdown": breakdown,
        "comparison": comparison,
        "trend": trend,
        "last_updated": latest.imported_at.replace(tzinfo=UTC).isoformat() if latest else None,
    }
