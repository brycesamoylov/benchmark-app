"""Tests for bounded dataset profiling."""

import json
from pathlib import Path

import duckdb
import pytest
from openpyxl import Workbook

from packages.importers import profiling
from packages.importers.cli import main
from packages.importers.profiling import profile_dataset


def _write_assessment_csv(path: Path) -> None:
    path.write_text(
        "StudentID,BuildingCode,Subject,PercentProficient,Notes\n"
        "10001,00123,ELA,45.5,Complete\n"
        "10002,00123,ELA,*,Suppressed\n"
        "10003,00456,Math,51.25,Complete\n"
        "10004,00456,Math,,Missing\n"
        "10005,00456,Math,51.25,Complete\n",
        encoding="utf-8",
    )


def test_profile_contains_aggregates_without_sensitive_values(tmp_path: Path) -> None:
    source = tmp_path / "assessment.csv"
    _write_assessment_csv(source)

    profile = profile_dataset(source, dataset="mstep", top_values=2)
    columns = {column.name: column for column in profile.columns}

    assert profile.row_count == 5
    assert profile.column_count == 5
    assert len(profile.sha256) == 64
    assert len(profile.schema_fingerprint) == 64
    assert columns["StudentID"].sensitive is True
    assert columns["StudentID"].top_values == []
    assert columns["BuildingCode"].suggested_type == "string_identifier"
    assert columns["PercentProficient"].suggested_type == "decimal"
    assert columns["PercentProficient"].null_count == 1
    assert columns["PercentProficient"].suppression_count == 1
    assert columns["PercentProficient"].minimum == "45.5000000000"
    assert columns["PercentProficient"].maximum == "51.2500000000"
    assert len(columns["Subject"].top_values) <= 2
    assert "10001" not in profile.model_dump_json()


def test_profile_enforces_column_and_value_bounds(tmp_path: Path) -> None:
    source = tmp_path / "wide.csv"
    source.write_text("a,b,c\n" + "x," + ("z" * 500) + ",3\n", encoding="utf-8")

    profile = profile_dataset(
        source,
        max_columns=2,
        top_values=1,
        max_value_characters=32,
    )

    assert profile.profiled_column_count == 2
    assert profile.omitted_column_count == 1
    assert len(profile.columns[1].top_values) == 1
    assert len(profile.columns[1].top_values[0].value) == 32
    assert profile.columns[1].top_values[0].value.endswith("…")


def test_profile_reads_named_xlsx_sheet(tmp_path: Path) -> None:
    source = tmp_path / "assessment.xlsx"
    escaped_path = str(source).replace("'", "''")
    connection = duckdb.connect(":memory:")
    try:
        connection.execute("INSTALL excel")
        connection.execute("LOAD excel")
        connection.execute(
            "CREATE TABLE workbook_data (BuildingCode varchar, Subject varchar, Score double)"
        )
        connection.execute("INSERT INTO workbook_data VALUES ('00123', 'ELA', 45.5)")
        connection.execute(
            f"COPY workbook_data TO '{escaped_path}' "
            "WITH (FORMAT xlsx, HEADER true, SHEET 'Results')"
        )
    finally:
        connection.close()

    profile = profile_dataset(source, dataset="mstep", sheet="Results")

    assert profile.file_type == "xlsx"
    assert profile.sheet == "Results"
    assert profile.row_count == 1
    assert [column.name for column in profile.columns] == ["BuildingCode", "Subject", "Score"]


def test_profile_streams_xlsx_when_duckdb_reader_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "fallback.xlsx"
    workbook = Workbook(write_only=True)
    worksheet = workbook.create_sheet("Export")
    worksheet.append(["BuildingCode", "Subject", "Score"])
    worksheet.append(["00123", "ELA", 45.5])
    worksheet.append([])
    worksheet.append(["Trailing workbook note"])
    workbook.save(source)
    workbook.close()

    monkeypatch.setattr(
        profiling,
        "_source_expression",
        lambda *_args, **_kwargs: "missing_xlsx_reader()",
    )

    profile = profile_dataset(source, dataset="mstep")

    assert profile.sheet == "Export"
    assert profile.row_count == 1
    assert "streaming fallback was used" in profile.warnings[0]
    assert "stopped at the first fully empty row" in profile.warnings[1]


def test_cli_writes_profile_and_prints_only_summary(tmp_path: Path, capsys: object) -> None:
    source = tmp_path / "assessment.csv"
    output = tmp_path / "assessment.profile.json"
    _write_assessment_csv(source)

    exit_code = main(
        [
            "profile",
            str(source),
            "--dataset",
            "mstep",
            "--output",
            str(output),
        ]
    )

    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert payload["row_count"] == 5
    assert "Rows: 5" in captured.out
    assert "10001" not in captured.out
    assert "Complete" not in captured.out
