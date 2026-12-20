"""API settings; external settings.env and existing environment overrides."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from packages.configuration.runtime import get_runtime_paths, settings_file


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    database_url: str = "sqlite+pysqlite:///:memory:"
    dashboard_database_path: Path = Field(default_factory=lambda: get_runtime_paths().database)
    dashboard_static_path: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parents[2] / "dashboard" / "out"
    )
    local_admin_enabled: bool = True
    setup_allow_operational: bool = False
    benchmark_access_mode: Literal["local", "iap"] = "local"
    benchmark_iap_audience: str = ""
    benchmark_public_origin: str = ""
    benchmark_admin_subjects: str = ""

    @model_validator(mode="after")
    def hosted_access(self):
        if self.app_env == "production" and self.benchmark_access_mode != "iap":
            raise ValueError(
                "Production requires verified IAP access; local mode is for fictional development only."
            )
        if self.benchmark_access_mode == "iap":
            if not self.benchmark_iap_audience.strip():
                raise ValueError("IAP access requires the exact signed-header audience.")
            origin = urlsplit(self.benchmark_public_origin)
            origin.port  # Validate an explicitly supplied port as well as the host.
            if (
                origin.scheme != "https"
                or not origin.hostname
                or origin.username
                or origin.password
                or origin.path
                or origin.query
                or origin.fragment
            ):
                raise ValueError("IAP access requires a public HTTPS origin without a path.")
        return self

    @field_validator("dashboard_database_path", "dashboard_static_path")
    @classmethod
    def absolute_path(cls, value):
        value = value.expanduser()
        return (
            (get_runtime_paths().config / value).resolve()
            if not value.is_absolute()
            else value.resolve()
        )


@lru_cache
def get_settings() -> Settings:
    return Settings(_env_file=settings_file())
