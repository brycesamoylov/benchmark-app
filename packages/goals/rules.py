"""Load explicit, data-driven goal evaluation rules."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GoalRuleComponent(BaseModel):
    """One required metric threshold within a goal rule."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    domain: Literal["assessment", "attendance", "graduation"]
    metric: str
    operator: Literal["gt", "gte", "lt", "lte", "eq"]
    target: float
    unit: Literal["percent", "count"] = "percent"
    assessment: str | None = None
    subject: str | None = None
    grade: str | None = None
    group: str = "all_students"
    cohort_length: int | None = None


class GoalEvaluationRule(BaseModel):
    """Explicit evaluation mapping for one source goal."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    goal_id: str
    evaluation_grain: Literal["district", "portfolio", "building"]
    combination: Literal["all", "any"] = "all"
    status_label: str
    components: tuple[GoalRuleComponent, ...] = Field(min_length=1)


class GoalRuleFile(BaseModel):
    """Versioned root document for tracked evaluation rules."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    rules: tuple[GoalEvaluationRule, ...]


def load_goal_rules(path: Path) -> GoalRuleFile:
    """Load explicit rules and reject duplicate goal mappings."""
    source = path.expanduser().resolve(strict=True)
    parsed = GoalRuleFile.model_validate(json.loads(source.read_text(encoding="utf-8-sig")))
    goal_ids = [rule.goal_id for rule in parsed.rules]
    if len(goal_ids) != len(set(goal_ids)):
        raise ValueError("Goal evaluation rules contain duplicate goal IDs")
    component_ids = [
        f"{rule.goal_id}:{component.id}" for rule in parsed.rules for component in rule.components
    ]
    if len(component_ids) != len(set(component_ids)):
        raise ValueError("Goal evaluation rules contain duplicate component IDs")
    return parsed
