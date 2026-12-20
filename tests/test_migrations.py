"""Alembic migration integration tests."""

from io import StringIO
from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect

import database.session
from alembic import command

PREVIOUS_REVISION = "91db39df97ac"


def _config() -> Config:
    config = Config("alembic.ini")
    config.attributes["configure_logger"] = False
    return config


def test_k12_alignment_migration_is_reversible(tmp_path: Path, monkeypatch: object) -> None:
    database_path = tmp_path / "migration.sqlite"
    database_url = f"sqlite+pysqlite:///{database_path.as_posix()}"
    monkeypatch.setattr(database.session, "DATABASE_URL", database_url)  # type: ignore[attr-defined]
    engine = create_engine(database_url)
    try:
        command.upgrade(_config(), "head")
        upgraded = inspect(engine)
        assert "goal_catalog_revisions" in upgraded.get_table_names()
        assert "nwea_aggregates" in upgraded.get_table_names()
        assert "nwea_import_batches" in upgraded.get_table_names()
        assert "school_aliases" in upgraded.get_table_names()
        assert "proficient_count" in {
            column["name"] for column in upgraded.get_columns("assessment_results")
        }
        assert "source_value_statuses" in {
            column["name"] for column in upgraded.get_columns("attendance")
        }
        assert "reporting_scope" in {
            column["name"] for column in upgraded.get_columns("attendance")
        }
        school_constraints = {
            constraint["name"] for constraint in upgraded.get_unique_constraints("schools")
        }
        assert "uq_schools_district_school_code" in school_constraints
        assert "uq_schools_school_code" not in school_constraints

        command.downgrade(_config(), PREVIOUS_REVISION)
        downgraded = inspect(engine)
        assert "goal_catalog_revisions" not in downgraded.get_table_names()
        assert "proficient_count" not in {
            column["name"] for column in downgraded.get_columns("assessment_results")
        }
        assert "source_value_statuses" not in {
            column["name"] for column in downgraded.get_columns("attendance")
        }
        assert "reporting_scope" not in {
            column["name"] for column in downgraded.get_columns("attendance")
        }
        school_constraints = {
            constraint["name"] for constraint in downgraded.get_unique_constraints("schools")
        }
        assert "uq_schools_school_code" in school_constraints

        command.upgrade(_config(), "head")
    finally:
        engine.dispose()


def test_migration_compiles_for_postgresql(monkeypatch: object) -> None:
    output = StringIO()
    config = _config()
    config.output_buffer = output
    monkeypatch.setattr(  # type: ignore[attr-defined]
        database.session,
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost/academic_platform",
    )

    command.upgrade(config, "head", sql=True)

    ddl = output.getvalue()
    assert "ALTER TABLE assessment_results ADD COLUMN proficient_count INTEGER" in ddl
    assert "ALTER TABLE attendance ADD COLUMN source_value_statuses JSON" in ddl
    assert "ALTER TABLE attendance ADD COLUMN reporting_scope VARCHAR(20)" in ddl
    assert "uq_schools_district_school_code" in ddl
    assert "CREATE TABLE goal_catalog_revisions" in ddl
    assert "CREATE TABLE nwea_aggregates" in ddl
    assert "CREATE TABLE nwea_import_batches" in ddl
    assert "CREATE TABLE school_aliases" in ddl
