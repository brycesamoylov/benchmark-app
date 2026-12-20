"""Deterministic parser tests for the headerless NWEA paste contract."""

from decimal import Decimal

from database.models import NWEASubject
from packages.importers.nwea import normalize_school_alias, parse_nwea_paste


def test_parser_handles_mixed_endings_trailing_blanks_and_independent_subjects() -> None:
    result = parse_nwea_paste(
        "  CIR  \t51\t62%\t47\t\t\t\t\t\r\n" "\t\t\t\tUMB\t49.5\t\t54\r" "\n\n"
    )

    assert result.errors == ()
    assert len(result.records) == 2
    ela, math = result.records
    assert (ela.subject, ela.normalized_acronym) == (NWEASubject.ELA, "cir")
    assert ela.percent_meeting_growth == Decimal("62")
    assert math.subject is NWEASubject.MATH
    assert math.percent_meeting_growth is None


def test_parser_reports_bounded_actionable_structure_and_metric_errors() -> None:
    result = parse_nwea_paste("\t101\tbad\t30\tMATH\t-1\t40\t50\textra")

    assert result.records == ()
    assert {error.field for error in result.errors} == {
        "Structure",
        "School",
        "Median Growth",
        "Percent Meeting Growth",
    }
    assert all(error.row == 1 for error in result.errors)


def test_empty_paste_and_alias_normalization_are_explicit() -> None:
    result = parse_nwea_paste(" \r\n\t\t\t\t\t\t\t")

    assert result.errors[0].field == "Paste"
    assert normalize_school_alias("  Synthetic   CIRRUS\tElementary ") == "synthetic cirrus elementary"
