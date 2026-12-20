"""Tests for streaming Michigan K-12 export normalization."""

import csv
import json
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook

from packages.importers.cli import main
from packages.importers.k12_data import K12DataParser, preview_k12_import
from packages.importers.k12_facts import K12FactCoalescer

DIMENSIONS = [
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
]

MEASURES = [
    "Student Count (All Grades)",
    "% of Total Students (All Grades)",
    "Base Count Attendance (All Grades)",
    "Attendance Rate",
    "# Chronically Absent",
    "% Chronically Absent (All Grades)",
    "Attendance Rate - Chronically Absent Students (All Grades)",
    "# Not Chronically Absent (All Grades)",
    "% Not Chronically Absent (All Grades)",
    "Attendance Rate - Not Chronically Absent Students (All Grades)",
    "% Met Benchmark M-STEP - ELA (3rd Grade)",
    "# Met Benchmark M-STEP - ELA (3rd Grade)",
    "4-Year Graduation Rate",
    "4-Year Graduate Count",
]


def _source_row() -> list[object]:
    return [
        "Synthetic Academy",
        "2024-25",
        "All Students",
        "LEA School",
        "Elementary",
        "City",
        "Example",
        123,
        "Synthetic District",
        45,
        "Synthetic ISD",
        7,
        150,
        0.9298,
        140,
        ">95%",
        "*",
        0.12,
        0.80,
        123,
        0.88,
        0.97,
        0.45,
        "<10",
        "<5%",
        -1,
    ]


def _write_csv(path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as source:
        writer = csv.writer(source)
        writer.writerow([*DIMENSIONS, *MEASURES])
        writer.writerow(_source_row())


def test_parser_normalizes_values_and_preserves_source_semantics(tmp_path: Path) -> None:
    source = tmp_path / "k12.csv"
    _write_csv(source)

    parser = K12DataParser(source)
    records = list(parser.iter_measures())
    by_metric = {(record.domain, record.metric_name): record for record in records}

    assert parser.rows_read == 1
    assert len(parser.definitions) == len(MEASURES)
    assert parser.invalid_records == 1
    assert len(records) == 13
    assert by_metric[("enrollment", "student_count")].value == Decimal("150")
    assert by_metric[("demographics", "percent_of_students")].value == Decimal("92.9800")
    assert by_metric[("attendance", "attendance_rate")].qualifier == ">95%"
    assert by_metric[("attendance", "chronically_absent_count")].suppression_code == "*"
    assert by_metric[("attendance", "chronic_absenteeism_rate")].value == Decimal("12.00")
    assessment = by_metric[("assessment", "percent_met_benchmark")]
    assert assessment.value == Decimal("45.00")
    assert assessment.assessment_name == "M-STEP"
    assert assessment.subject == "ELA"
    assert assessment.grade_level == "3"
    assert assessment.school_code == "00123"
    assert assessment.district_code == "00045"
    assert assessment.isd_code == "07"
    assert by_metric[("graduation", "graduation_rate")].qualifier == "<5%"
    assert by_metric[("assessment", "met_benchmark_count")].suppression_code == "<10"
    assert parser.validation_issues[0].code == "negative_count"
    assert "-1" not in parser.validation_issues[0].model_dump_json()


def test_source_record_keys_are_deterministic(tmp_path: Path) -> None:
    source = tmp_path / "k12.csv"
    _write_csv(source)

    first = [record.source_record_key for record in K12DataParser(source).iter_measures()]
    second = [record.source_record_key for record in K12DataParser(source).iter_measures()]

    assert first == second
    assert len(set(first)) == len(first)


def test_coalescer_builds_database_shaped_payloads(tmp_path: Path) -> None:
    source = tmp_path / "k12.csv"
    _write_csv(source)

    coalescer = K12FactCoalescer(source)
    payloads = list(coalescer.iter_payloads())
    by_table = {payload.table_name: payload for payload in payloads}
    repeated = list(K12FactCoalescer(source).iter_payloads())

    assert coalescer.payloads_emitted == 5
    assert [payload.source_record_key for payload in payloads] == [
        payload.source_record_key for payload in repeated
    ]
    assert len({(payload.table_name, payload.source_record_key) for payload in payloads}) == 5
    assert set(by_table) == {
        "assessment_results",
        "attendance",
        "demographics",
        "enrollment",
        "graduation",
    }
    assessment = by_table["assessment_results"]
    assert assessment.dimensions == {
        "assessment_name": "M-STEP",
        "subject": "ELA",
        "grade_level": "3",
    }
    assert assessment.values == {
        "percent_proficient": Decimal("45.00"),
        "proficient_count": None,
    }
    assert assessment.source_value_statuses == {"proficient_count": "<10"}
    attendance = by_table["attendance"]
    assert attendance.values["students_count"] == 140
    assert attendance.values["chronic_absenteeism_rate"] == Decimal("12.00")
    assert attendance.values["not_chronically_absent_attendance_rate"] == Decimal("97.00")
    assert attendance.source_value_statuses == {
        "attendance_rate": ">95%",
        "chronically_absent_count": "*",
    }


def test_xlsx_parser_stops_before_trailing_notes(tmp_path: Path) -> None:
    source = tmp_path / "k12.xlsx"
    workbook = Workbook(write_only=True)
    worksheet = workbook.create_sheet("Export")
    worksheet.append([*DIMENSIONS, *MEASURES])
    worksheet.append(_source_row())
    worksheet.append([])
    worksheet.append(["Trailing note"])
    workbook.save(source)
    workbook.close()

    preview = preview_k12_import(source)

    assert preview.sheet == "Export"
    assert preview.rows_read == 1
    assert preview.records_emitted == 13
    assert preview.records_by_domain == {
        "assessment": 2,
        "attendance": 8,
        "demographics": 1,
        "enrollment": 1,
        "graduation": 1,
    }
    assert preview.suppressed_records == 2
    assert preview.qualified_records == 2
    assert preview.invalid_records == 1
    assert "first fully empty row" in preview.warnings[-1]


def test_preview_cli_writes_only_bounded_aggregates(tmp_path: Path, capsys: object) -> None:
    source = tmp_path / "k12.csv"
    output = tmp_path / "k12.preview.json"
    _write_csv(source)

    exit_code = main(["preview-k12", str(source), "--output", str(output)])

    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert payload["rows_read"] == 1
    assert payload["records_emitted"] == 13
    assert len(payload["validation_issues"]) == 1
    assert "Synthetic Academy" not in output.read_text(encoding="utf-8")
    assert "Synthetic Academy" not in captured.out
    assert ">95%" not in captured.out
