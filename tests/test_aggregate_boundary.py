"""Aggregate-only schema guards; rejected identifiers are never echoed or archived."""

from io import BytesIO
import pytest
from openpyxl import load_workbook
from packages.importers.aggregate_boundary import reject_student_fields
from packages.development.synthetic import school_index_workbook
from packages.school_index.service import parse_school_index


@pytest.mark.parametrize(
    "column",
    [
        "Student ID",
        "State Educational Identifier",
        "UIC",
        "Date Of Birth",
        "EmailAddress",
        "Student First Name",
    ],
)
def test_direct_student_fields_are_rejected_without_values(column):
    with pytest.raises(ValueError, match="aggregate-only") as error:
        reject_student_fields(["DistrictCode", column])
    assert column not in str(error.value)


def test_school_index_rejects_student_fields_on_an_unselected_worksheet():
    book = load_workbook(BytesIO(school_index_workbook()))
    extra = book.create_sheet("unexpected")
    extra.append(["StudentID"])
    extra.append(["SYNTHETIC_PRIVATE_MARKER"])
    output = BytesIO()
    book.save(output)
    book.close()
    result = parse_school_index(output.getvalue(), "synthetic.xlsx")
    assert result.errors and not result.rows
    assert "SYNTHETIC_PRIVATE_MARKER" not in str(result.errors)


def test_public_aggregate_identifiers_and_counts_remain_valid():
    reject_student_fields(
        ["SchoolCode", "DistrictCode", "Students Tested", "StudentGroup", "PercentProficient"]
    )


def test_mi_import_rejects_identifiers_before_spooling(monkeypatch):
    from packages.mi_school_data import service

    def forbid_temporary_file(*args, **kwargs):
        raise AssertionError("Raw student payload must not be spooled")

    monkeypatch.setattr(service, "TemporaryDirectory", forbid_temporary_file)
    with pytest.raises(ValueError, match="aggregate-only"):
        service._parse(None, b"StudentID,Score\nSYNTHETIC_PRIVATE_MARKER,42\n", "synthetic.csv")


def test_snapshot_rejects_identifiers_before_creating_a_database(tmp_path):
    from packages.importers.demo_snapshot import build_demo_snapshot

    source = tmp_path / "synthetic.csv"
    source.write_text("StudentID,Score\nSYNTHETIC_PRIVATE_MARKER,42\n")
    portfolio = (
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "examples/synthetic/config/portfolio.csv"
    )
    destination = tmp_path / "must-not-exist.sqlite"
    with pytest.raises(ValueError, match="aggregate-only"):
        build_demo_snapshot(source, portfolio, destination)
    assert not destination.exists()
