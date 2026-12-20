"""Resolve local resources independently of the launch directory.

Precedence: function/CLI path, environment, external settings.env, XDG defaults.
No loader searches the source checkout for operational configuration.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class ConfigurationUnavailable(ValueError):
    """A local configuration resource is missing or invalid (no payload in errors)."""


_request_environment: ContextVar[dict[str, str]] = ContextVar("benchmark_runtime", default={})


@contextmanager
def runtime_environment(values: dict[str, str]):
    """Select an installation per request without changing process-wide settings."""
    token = _request_environment.set(values)
    try:
        yield
    finally:
        _request_environment.reset(token)


def settings_file() -> Path:
    selected = {**os.environ, **_request_environment.get()}
    explicit = selected.get("BENCHMARK_SETTINGS_FILE")
    if explicit:
        return Path(explicit).expanduser().resolve()
    directory = selected.get("BENCHMARK_CONFIG_DIR")
    base = (
        Path(directory).expanduser()
        if directory
        else Path(selected.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "benchmark"
    )
    return base.resolve() / "settings.env"


def environment() -> dict[str, str]:
    values = (
        {k: v for k, v in dotenv_values(settings_file()).items() if v is not None}
        if settings_file().is_file()
        else {}
    )
    return {**values, **os.environ, **_request_environment.get()}


def _absolute(value: str | Path, base: Path | None = None) -> Path:
    path = Path(value).expanduser()
    return ((base / path) if base is not None and not path.is_absolute() else path).resolve()


@dataclass(frozen=True)
class RuntimePaths:
    config: Path
    data: Path
    state: Path
    cache: Path

    @property
    def database(self) -> Path:
        return self.data / "data" / "benchmark.sqlite"

    @property
    def sources(self) -> Path:
        return self.data / "sources"

    @property
    def reports(self) -> Path:
        return self.data / "reports"

    @property
    def exports(self) -> Path:
        return self.data / "exports"

    @property
    def backups(self) -> Path:
        return self.data / "backups"

    @property
    def logs(self) -> Path:
        return self.state / "logs"


def get_runtime_paths(*, config=None, data=None, state=None, cache=None) -> RuntimePaths:
    env = environment()
    home = Path.home()
    config_root = _absolute(
        config
        or env.get("BENCHMARK_CONFIG_DIR")
        or Path(env.get("XDG_CONFIG_HOME", home / ".config")) / "benchmark"
    )

    def resolve(explicit, key, xdg, default):
        return _absolute(
            explicit or env.get(key) or Path(env.get(xdg, home / default)) / "benchmark",
            config_root,
        )

    return RuntimePaths(
        config_root,
        resolve(data, "BENCHMARK_DATA_DIR", "XDG_DATA_HOME", ".local/share"),
        resolve(state, "BENCHMARK_STATE_DIR", "XDG_STATE_HOME", ".local/state"),
        resolve(cache, "BENCHMARK_CACHE_DIR", "XDG_CACHE_HOME", ".cache"),
    )


_RESOURCES = {
    "portfolio": ("BENCHMARK_PORTFOLIO_PATH", "portfolio.csv"),
    "organization": ("BENCHMARK_ORGANIZATION_PATH", "organization.json"),
    "catalog": ("BENCHMARK_GOAL_CATALOG_PATH", "goals/catalog.md"),
    "rules": ("BENCHMARK_GOAL_RULES_PATH", "goals/rules.json"),
    "evidence": ("BENCHMARK_EVIDENCE_LINKS_PATH", "goals/evidence-links.json"),
}


def resource_path(kind: str, explicit: Path | None = None) -> Path:
    if explicit is not None:
        return _absolute(explicit)
    variable, relative = _RESOURCES[kind]
    paths = get_runtime_paths()
    return _absolute(environment().get(variable) or relative, paths.config)


class LegacyNWEA(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    bindings: dict[str, str]
    wording_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    school_year: str = Field(pattern=r"^20\d{2}-20\d{2}$")
    season: Literal["Fall", "Winter", "Spring"]
    population: str = Field(min_length=1)
    subjects: list[Literal["Language Arts", "Mathematics"]] = Field(min_length=1)
    components: list[tuple[str, str, float, str]] = Field(min_length=1)
    note_template: str


class Organization(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = "1"
    portfolio_title: str = "Benchmark Portfolio"
    aliases: dict[str, str] = Field(default_factory=dict)
    display_names: dict[str, str] = Field(default_factory=dict)
    school_aliases: dict[str, str] = Field(default_factory=dict)
    catalog_counts: dict[Literal["schools", "authorizer", "supporting", "micip"], int] | None = None
    legacy_nwea: dict[str, Any] = Field(default_factory=dict)
    policies: dict[str, Any] = Field(default_factory=dict)

    @field_validator("legacy_nwea")
    @classmethod
    def valid_legacy_settings(cls, value):
        if value:
            LegacyNWEA.model_validate(value)
        return value  # Preserve exact external numeric representations.

    @field_validator("catalog_counts")
    @classmethod
    def nonnegative_counts(cls, value):
        if value is not None and any(isinstance(n, bool) or n < 0 for n in value.values()):
            raise ValueError("Catalog counts must be nonnegative integers")
        return value


class EvidencePlan(BaseModel):
    """Common reviewed mapping fields; metric-specific fields remain extensible."""

    model_config = ConfigDict(extra="allow")
    goal_id: str = Field(min_length=1)
    kind: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    wording_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class EvidenceLinks(BaseModel):
    model_config = ConfigDict(extra="allow")
    version: str = "1"
    mappings: list[dict[str, Any]] = Field(default_factory=list)


def _read_json(path: Path) -> dict:
    if not path.is_file():
        raise ConfigurationUnavailable("External configuration is not available.")
    if path.stat().st_size > 4 * 1024 * 1024:
        raise ConfigurationUnavailable("External configuration exceeds the supported size.")
    try:
        result = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (OSError, ValueError):
        raise ConfigurationUnavailable(
            "External configuration is invalid; review the local file."
        ) from None


def load_organization(path: Path | None = None, *, required=False) -> Organization:
    try:
        return Organization.model_validate(_read_json(resource_path("organization", path)))
    except (ConfigurationUnavailable, ValidationError):
        if required:
            raise ConfigurationUnavailable(
                "Organization configuration is unavailable or invalid."
            ) from None
        return Organization()


def load_evidence_links(path: Path | None = None, *, required=False) -> EvidenceLinks:
    try:
        config = EvidenceLinks.model_validate(_read_json(resource_path("evidence", path)))
        for plan in config.mappings:
            EvidencePlan.model_validate(plan)
        ids = [p["goal_id"] for p in config.mappings]
        if len(ids) != len(set(ids)) or any(
            not all(k in p for k in ("goal_id", "kind", "reason", "wording_sha256"))
            or len(p["wording_sha256"]) != 64
            for p in config.mappings
        ):
            raise ValueError
        return config
    except (ConfigurationUnavailable, ValidationError, ValueError, KeyError, TypeError):
        if required:
            raise ConfigurationUnavailable(
                "Evidence configuration is unavailable or invalid."
            ) from None
        return EvidenceLinks()
