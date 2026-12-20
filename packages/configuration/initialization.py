"""Explicit first-run initialization; never open or replace an existing database."""

from __future__ import annotations
import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from database.base import Base
from database.models import (
    DatasetVersion,
    District,
    IntermediateSchoolDistrict,
    School,
    StudentGroup,
    GoalCatalogRevision,
    GoalRevisionStatus,
)
from packages.configuration import get_runtime_paths, load_organization, resource_path
from packages.importers.demo_snapshot import DEMO_DATASET, load_portfolio, _goals_metadata
from packages.goals import load_goal_catalog, load_goal_rules


def initialize_database(
    database: Path | None = None,
    *,
    portfolio: Path | None = None,
    catalog: Path | None = None,
    rules: Path | None = None,
) -> Path:
    destination = (database or get_runtime_paths().database).expanduser().resolve()
    memberships = load_portfolio(portfolio) if portfolio else []
    metadata = None
    if catalog is not None or rules is not None:
        if catalog is None or rules is None:
            raise ValueError("Catalog and rules must be supplied together")
        metadata = _goals_metadata(
            memberships,
            load_goal_catalog(catalog),
            load_goal_rules(rules),
            rules.name,
            hashlib.sha256(rules.read_bytes()).hexdigest(),
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive reservation prevents accidental overwrite, including a racing initializer.
    descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    engine = create_engine(f"sqlite+pysqlite:///{destination.as_posix()}")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            isd = IntermediateSchoolDistrict(
                isd_code="00000", name="Configured portfolio directory"
            )
            session.add(isd)
            districts = {}
            for item in memberships:
                if item.district_code not in districts:
                    districts[item.district_code] = District(
                        isd=isd, district_code=item.district_code, name=item.portfolio_school_name
                    )
                    session.add(districts[item.district_code])
                session.add(
                    School(
                        district=districts[item.district_code],
                        school_code=item.building_code,
                        name=f"{item.portfolio_school_name} ({item.building_code})",
                    )
                )
            session.add(StudentGroup(code="all_students", name="All Students", category="all"))
            version = DatasetVersion(
                dataset=DEMO_DATASET,
                version="initial",
                source="external portfolio configuration",
                checksum=hashlib.sha256(
                    (str(destination) + datetime.now(UTC).isoformat()).encode()
                ).hexdigest(),
                imported_at=datetime.now(UTC),
                metadata_json={
                    "portfolio_title": load_organization().portfolio_title,
                    "portfolio": [
                        {
                            "portfolio_school_id": s.portfolio_school_id,
                            "portfolio_school_name": s.portfolio_school_name,
                            "district_code": s.district_code,
                            "building_code": s.building_code,
                            "display_order": s.display_order,
                            "goal_school_key": s.goal_school_key,
                        }
                        for s in memberships
                    ],
                    "goals": metadata,
                    "validation_status": "initialized",
                },
            )
            session.add(version)
            session.flush()
            if metadata:
                session.add(
                    GoalCatalogRevision(
                        dataset_version_id=version.id,
                        revision=1,
                        status=GoalRevisionStatus.PUBLISHED,
                        metadata_json=metadata,
                        note="External first-run goal catalog",
                        actor="initializer",
                        published_at=datetime.now(UTC),
                    )
                )
            session.commit()
    finally:
        engine.dispose()
    return destination
