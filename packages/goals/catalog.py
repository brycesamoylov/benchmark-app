"""Deterministically parse the tracked 2026 authorizer and MICIP goal context."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict

_IGNORED_LEVEL_TWO = {
    "How to use this context",
    "Workbook summary",
    "School index",
    "Extraction notes and ambiguities",
}
_SECTION_KINDS = {
    "Authorizer goals and measures": "authorizer",
    "Supporting authorizer achievement targets": "supporting",
    "MICIP goals": "micip",
}
_SCHOOL_HEADING = re.compile(r"^## (.+?)\s*$")
_SECTION_HEADING = re.compile(r"^### (.+?)\s*$")
_ITEM_HEADING = re.compile(r"^(\d+)\. \*\*(.+?)\*\*\s*$")
_TAB = re.compile(r"^- Workbook tab: `([^`]+)`\s*$")
_CONTRACT = re.compile(r"^- Contract heading: (.+?)\s*$")


class GoalItem(BaseModel):
    """One source-ordered goal or supporting context item."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    ordinal: int
    title: str
    description: str


class GoalSchool(BaseModel):
    """Goal context attached to one workbook school tab."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    name: str
    contract_heading: str
    authorizer_goals: tuple[GoalItem, ...]
    supporting_targets: tuple[GoalItem, ...]
    micip_goals: tuple[GoalItem, ...]


class GoalCatalog(BaseModel):
    """Validated bounded representation of the tracked goal source."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_file: str
    source_checksum: str
    schools: tuple[GoalSchool, ...]

    @property
    def by_key(self) -> dict[str, GoalSchool]:
        """Return schools keyed by stable workbook tab abbreviation."""
        return {school.key: school for school in self.schools}


def load_goal_catalog(path: Path, *, expected_counts: dict[str, int] | None = None) -> GoalCatalog:
    """Parse and validate the complete goal Markdown source."""
    source = path.expanduser().resolve(strict=True)
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    schools: list[GoalSchool] = []
    current_name: str | None = None
    current_key: str | None = None
    current_contract: str | None = None
    current_section: str | None = None
    items: dict[str, list[GoalItem]] = {kind: [] for kind in _SECTION_KINDS.values()}
    item_ordinal: int | None = None
    item_title: str | None = None
    item_body: list[str] = []

    def finish_item() -> None:
        nonlocal item_ordinal, item_title, item_body
        if item_title is None or item_ordinal is None:
            return
        if current_key is None or current_section is None:
            raise ValueError("Goal item appeared before its school and section")
        kind = _SECTION_KINDS[current_section]
        expected_ordinal = len(items[kind]) + 1
        if item_ordinal != expected_ordinal:
            raise ValueError(
                f"Unexpected {kind} goal ordinal for {current_key}: "
                f"expected {expected_ordinal}, found {item_ordinal}"
            )
        items[kind].append(
            GoalItem(
                id=f"{current_key}:{kind}:{item_ordinal}",
                ordinal=item_ordinal,
                title=item_title,
                description=_plain_text(item_body),
            )
        )
        item_ordinal = None
        item_title = None
        item_body = []

    def finish_school() -> None:
        nonlocal current_name, current_key, current_contract, current_section, items
        finish_item()
        if current_name is None:
            return
        if current_key is None or current_contract is None:
            raise ValueError(f"Goal school {current_name!r} is missing tab or contract metadata")
        schools.append(
            GoalSchool(
                key=current_key,
                name=current_name,
                contract_heading=current_contract,
                authorizer_goals=tuple(items["authorizer"]),
                supporting_targets=tuple(items["supporting"]),
                micip_goals=tuple(items["micip"]),
            )
        )
        current_name = None
        current_key = None
        current_contract = None
        current_section = None
        items = {kind: [] for kind in _SECTION_KINDS.values()}

    for line in lines:
        school_match = _SCHOOL_HEADING.match(line)
        if school_match:
            heading = school_match.group(1)
            if heading in _IGNORED_LEVEL_TWO:
                finish_school()
                continue
            finish_school()
            current_name = heading
            continue
        if current_name is None:
            continue
        section_match = _SECTION_HEADING.match(line)
        if section_match:
            finish_item()
            heading = section_match.group(1)
            current_section = heading if heading in _SECTION_KINDS else None
            continue
        tab_match = _TAB.match(line)
        if tab_match:
            current_key = tab_match.group(1)
            continue
        contract_match = _CONTRACT.match(line)
        if contract_match:
            current_contract = contract_match.group(1)
            continue
        item_match = _ITEM_HEADING.match(line)
        if item_match and current_section is not None:
            finish_item()
            item_ordinal = int(item_match.group(1))
            item_title = item_match.group(2)
            continue
        if item_title is not None and line.strip():
            item_body.append(line.strip())
    finish_school()

    if expected_counts is None:
        from packages.configuration import load_organization

        expected_counts = load_organization().catalog_counts
    _validate_catalog(schools, expected_counts)
    return GoalCatalog(
        source_file=source.name,
        source_checksum=_sha256(source),
        schools=tuple(schools),
    )


def _validate_catalog(schools: list[GoalSchool], expected_counts=None) -> None:
    keys = [school.key for school in schools]
    if len(keys) != len(set(keys)):
        raise ValueError("Goal source contains duplicate workbook tab keys")
    counts = {
        "schools": len(schools),
        "authorizer": sum(len(s.authorizer_goals) for s in schools),
        "supporting": sum(len(s.supporting_targets) for s in schools),
        "micip": sum(len(s.micip_goals) for s in schools),
    }
    if expected_counts is not None and any(
        counts.get(key) != value for key, value in expected_counts.items()
    ):
        raise ValueError("Goal catalog does not match the configured count expectations")


def _plain_text(lines: list[str]) -> str:
    text = "\n".join(lines).replace("<br>", "\n").replace("\\*", "*")
    return "\n".join(part.strip() for part in text.splitlines() if part.strip())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
