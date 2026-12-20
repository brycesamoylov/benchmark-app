"""Deterministically parse the small eight-column NWEA aggregate paste format."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from database.models import NWEASubject

_WHITESPACE = re.compile(r"\s+")
_METRIC_NAMES = (
    "Median Growth",
    "Percent Meeting Growth",
    "Average Achievement Percentile",
)


@dataclass(frozen=True, slots=True)
class NWEAPasteError:
    """One bounded, user-actionable paste validation error."""

    row: int
    subject: NWEASubject | None
    field: str
    message: str


@dataclass(frozen=True, slots=True)
class NWEAPasteRecord:
    """One independently parsed ELA or Math aggregate block."""

    row: int
    acronym: str
    normalized_acronym: str
    subject: NWEASubject
    median_growth: Decimal | None
    percent_meeting_growth: Decimal | None
    average_achievement_percentile: Decimal | None


@dataclass(frozen=True, slots=True)
class NWEAPasteResult:
    """Parsed subject records plus every bounded validation error."""

    records: tuple[NWEAPasteRecord, ...]
    errors: tuple[NWEAPasteError, ...]


def normalize_school_alias(value: str) -> str:
    """Normalize an exact school alias without fuzzy or lossy matching."""
    return _WHITESPACE.sub(" ", value.strip()).casefold()


def parse_nwea_paste(text: str) -> NWEAPasteResult:
    """Parse headerless Excel/Sheets TSV into independent ELA and Math records."""
    records: list[NWEAPasteRecord] = []
    errors: list[NWEAPasteError] = []
    for row_number, raw_line in enumerate(text.splitlines(), start=1):
        if not raw_line.strip():
            continue
        cells = [cell.strip() for cell in raw_line.split("\t")]
        if len(cells) > 8 and any(cells[8:]):
            errors.append(
                NWEAPasteError(
                    row=row_number,
                    subject=None,
                    field="Structure",
                    message=(
                        "Expected eight tab-separated columns; extra non-empty columns "
                        "were found."
                    ),
                )
            )
        cells = (cells + [""] * 8)[:8]
        for subject, offset in ((NWEASubject.ELA, 0), (NWEASubject.MATH, 4)):
            block = cells[offset : offset + 4]
            if not any(block):
                continue
            acronym = block[0]
            block_errors: list[NWEAPasteError] = []
            if not acronym:
                block_errors.append(
                    NWEAPasteError(
                        row=row_number,
                        subject=subject,
                        field="School",
                        message=(
                            "A school acronym is required when a subject block contains " "values."
                        ),
                    )
                )
            metrics: list[Decimal | None] = []
            for field, raw_value in zip(_METRIC_NAMES, block[1:], strict=True):
                value, error = _parse_metric(raw_value, row_number, subject, field)
                metrics.append(value)
                if error is not None:
                    block_errors.append(error)
            errors.extend(block_errors)
            if block_errors:
                continue
            records.append(
                NWEAPasteRecord(
                    row=row_number,
                    acronym=acronym,
                    normalized_acronym=normalize_school_alias(acronym),
                    subject=subject,
                    median_growth=metrics[0],
                    percent_meeting_growth=metrics[1],
                    average_achievement_percentile=metrics[2],
                )
            )
    if not records and not errors:
        errors.append(
            NWEAPasteError(
                row=0,
                subject=None,
                field="Paste",
                message="Paste at least one ELA or Math four-column subject block.",
            )
        )
    return NWEAPasteResult(records=tuple(records), errors=tuple(errors[:100]))


def _parse_metric(
    raw_value: str,
    row: int,
    subject: NWEASubject,
    field: str,
) -> tuple[Decimal | None, NWEAPasteError | None]:
    if not raw_value:
        return None, None
    cleaned = raw_value[:-1].strip() if raw_value.endswith("%") else raw_value
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None, NWEAPasteError(
            row=row,
            subject=subject,
            field=field,
            message=f'Expected a number from 0 to 100 or a blank cell, but found "{raw_value}".',
        )
    if value < 0 or value > 100:
        return None, NWEAPasteError(
            row=row,
            subject=subject,
            field=field,
            message=f'Expected a number from 0 to 100, but found "{raw_value}".',
        )
    return value, None
