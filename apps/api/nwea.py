"""NWEA aggregate analytics and local administration API contracts."""

from __future__ import annotations

from decimal import Decimal
from apps.api.core.access import can_manage

from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from database.models import NWEASeason, NWEASubject
from packages.nwea.board_report import board_report
from packages.nwea.service import (
    admin_data_response,
    apply_import,
    create_historical_school,
    delete_aggregate,
    delete_import_batch,
    overview_response,
    preview_import,
    save_alias,
    school_directory,
    school_history_response,
    trends_response,
    update_aggregate,
)
from packages.reports.board_pdf import board_logo, render_board_pdf, style_board_report


class BoardAppearanceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    logo: str | None = Field(default=None, max_length=2_800_050)
    year_colors: dict[int, str] = Field(default_factory=dict, max_length=6)


class ImportInput(BaseModel):
    """One previewable or applicable NWEA paste request."""

    model_config = ConfigDict(extra="forbid")

    year: int = Field(ge=2000, le=2100)
    season: NWEASeason
    paste: str = Field(min_length=1, max_length=200_000)
    resolutions: dict[str, UUID] = Field(default_factory=dict)
    exclusions: list[str] = Field(default_factory=list, max_length=1_000)


class AggregateEditInput(BaseModel):
    """Validated fields for one manual NWEA aggregate correction."""

    model_config = ConfigDict(extra="forbid")

    school_id: UUID
    year: int = Field(ge=2000, le=2100)
    season: NWEASeason
    subject: NWEASubject
    median_growth: Decimal | None = Field(default=None, ge=0, le=100)
    percent_meeting_growth: Decimal | None = Field(default=None, ge=0, le=100)
    average_achievement_percentile: Decimal | None = Field(default=None, ge=0, le=100)


class AliasEditInput(BaseModel):
    """Correct the future target of one exact school alias."""

    school_id: UUID


class HistoricalSchoolInput(BaseModel):
    """Register a truly missing former school during alias resolution."""

    model_config = ConfigDict(extra="forbid")

    district_id: UUID
    school_code: str = Field(min_length=1, max_length=10)
    name: str = Field(min_length=1, max_length=255)
    alias: str = Field(min_length=1, max_length=100)


class NWEAStore:
    """Open local sessions for NWEA analytics and small atomic writes."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path.expanduser().resolve()
        self._engine: Engine | None = None

    def session(self) -> Session:
        """Return a snapshot session or an actionable unavailable response."""
        if not self.database_path.is_file():
            raise HTTPException(status_code=503, detail="Demo database is not built")
        if self._engine is None:
            self._engine = create_engine(
                f"sqlite+pysqlite:///{self.database_path.as_posix()}",
                connect_args={"check_same_thread": False},
            )
        return Session(self._engine)


def create_nwea_router(database_path: Path, *, admin_enabled: bool) -> APIRouter:
    """Create NWEA analytical and optionally enabled local-management routes."""
    router = APIRouter(prefix="/api/nwea", tags=["nwea"])
    store = NWEAStore(database_path)

    def require_admin() -> None:
        if not can_manage(admin_enabled):
            raise HTTPException(status_code=403, detail="NWEA data management is not enabled")

    @router.get("/context")
    def context() -> dict[str, Any]:
        with store.session() as session:
            return {
                "can_manage": can_manage(admin_enabled),
                "schools": [
                    {
                        "id": str(school.id),
                        "name": school.name,
                        "school_code": school.school_code,
                        "current": school.current,
                        "active": school.active,
                    }
                    for school in school_directory(session)
                ],
            }

    @router.get("/overview")
    def overview(
        year: int | None = None,
        season: NWEASeason | None = None,
        subject: NWEASubject = NWEASubject.ELA,
        include_former: bool = False,
    ) -> dict[str, Any]:
        with store.session() as session:
            return overview_response(
                session,
                year=year,
                season=season,
                subject=subject,
                include_former=include_former,
            )

    @router.get("/schools")
    def schools(school_id: UUID | None = None, include_former: bool = False) -> dict[str, Any]:
        with store.session() as session:
            return school_history_response(session, school_id, include_former)

    @router.get("/trends")
    def trends(
        metric: str = "median_growth",
        subject: NWEASubject = NWEASubject.ELA,
        season: NWEASeason = NWEASeason.SPRING,
        school_ids: str | None = None,
        include_former: bool = False,
    ) -> dict[str, Any]:
        selected = _school_ids(school_ids)
        with store.session() as session:
            return trends_response(
                session,
                metric=metric,
                subject=subject,
                season=season,
                school_ids=selected,
                include_former=include_former,
            )

    def report_payload(
        school_id: UUID, season: NWEASeason, years: str | None, subjects: str, grades: str | None
    ) -> dict[str, Any]:
        try:
            selected_years = (
                [int(value.strip()) for value in years.split(",")] if years is not None else None
            )
            selected_subjects = [NWEASubject(value.strip()) for value in subjects.split(",")]
        except ValueError as error:
            raise HTTPException(
                status_code=422, detail="Use numeric years and subjects ela,math"
            ) from error
        with store.session() as session:
            return board_report(
                session,
                school_id=school_id,
                season=season,
                years=selected_years,
                subjects=selected_subjects,
                grades=grades,
            )

    @router.get("/reports/board")
    def report_preview(
        school_id: UUID,
        season: NWEASeason = NWEASeason.WINTER,
        years: str | None = Query(default=None, max_length=100),
        subjects: str = Query(default="ela,math", max_length=30),
        grades: str | None = Query(default=None, max_length=60),
    ) -> dict[str, Any]:
        return report_payload(school_id, season, years, subjects, grades)

    @router.post("/reports/board.pdf")
    def styled_report_pdf(
        appearance: BoardAppearanceInput,
        school_id: UUID,
        season: NWEASeason = NWEASeason.WINTER,
        years: str | None = Query(default=None, max_length=100),
        subjects: str = Query(default="ela,math", max_length=30),
        grades: str | None = Query(default=None, max_length=60),
    ) -> Response:
        report = report_payload(school_id, season, years, subjects, grades)
        if not report["can_export"]:
            raise HTTPException(
                status_code=422, detail="No reported values are available to export"
            )
        try:
            styled = style_board_report(report, appearance.year_colors)
            logo = board_logo(appearance.logo)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return Response(
            render_board_pdf(styled, logo),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{report["filename"]}"',
                "Cache-Control": "no-store",
            },
        )

    @router.get("/reports/board.pdf")
    def report_pdf(
        school_id: UUID,
        season: NWEASeason = NWEASeason.WINTER,
        years: str | None = Query(default=None, max_length=100),
        subjects: str = Query(default="ela,math", max_length=30),
        grades: str | None = Query(default=None, max_length=60),
    ) -> Response:
        report = report_payload(school_id, season, years, subjects, grades)
        if not report["can_export"]:
            raise HTTPException(
                status_code=422, detail="No reported values are available to export"
            )
        return Response(
            render_board_pdf(report),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{report["filename"]}"',
                "Cache-Control": "no-store",
            },
        )

    @router.post("/admin/import/preview")
    def preview(payload: ImportInput) -> dict[str, Any]:
        require_admin()
        with store.session() as session:
            return preview_import(
                session,
                year=payload.year,
                season=payload.season,
                paste=payload.paste,
                resolutions=payload.resolutions,
                exclusions=set(payload.exclusions),
            )

    @router.post("/admin/import/apply")
    def apply(payload: ImportInput) -> dict[str, Any]:
        require_admin()
        with store.session() as session:
            return apply_import(
                session,
                year=payload.year,
                season=payload.season,
                paste=payload.paste,
                resolutions=payload.resolutions,
                exclusions=set(payload.exclusions),
            )

    @router.get("/admin/data")
    def admin_data(
        year: int | None = None,
        season: NWEASeason | None = None,
        subject: NWEASubject | None = None,
    ) -> dict[str, Any]:
        require_admin()
        with store.session() as session:
            return admin_data_response(session, year=year, season=season, subject=subject)

    @router.put("/admin/records/{aggregate_id}")
    def edit_record(aggregate_id: UUID, payload: AggregateEditInput) -> dict[str, str]:
        require_admin()
        with store.session() as session:
            update_aggregate(
                session,
                aggregate_id,
                school_id=payload.school_id,
                year=payload.year,
                season=payload.season,
                subject=payload.subject,
                median_growth=payload.median_growth,
                percent_meeting_growth=payload.percent_meeting_growth,
                average_achievement_percentile=payload.average_achievement_percentile,
            )
        return {"status": "updated"}

    @router.delete("/admin/records/{aggregate_id}", status_code=204)
    def remove_record(aggregate_id: UUID) -> Response:
        require_admin()
        with store.session() as session:
            delete_aggregate(session, aggregate_id)
        return Response(status_code=204)

    @router.delete("/admin/imports/{batch_id}")
    def remove_import(batch_id: UUID) -> dict[str, int | str]:
        require_admin()
        with store.session() as session:
            removed = delete_import_batch(session, batch_id)
        return {"status": "removed", "records_removed": removed}

    @router.put("/admin/aliases/{alias_id}")
    def edit_alias(alias_id: UUID, payload: AliasEditInput) -> dict[str, str]:
        require_admin()
        with store.session() as session:
            save_alias(session, alias_id, payload.school_id)
        return {"status": "updated"}

    @router.post("/admin/historical-schools")
    def register_historical_school(payload: HistoricalSchoolInput) -> dict[str, Any]:
        require_admin()
        with store.session() as session:
            school = create_historical_school(
                session,
                district_id=payload.district_id,
                school_code=payload.school_code,
                name=payload.name,
                alias=payload.alias,
            )
            return {
                "id": str(school.id),
                "name": school.name,
                "school_code": school.school_code,
                "current": False,
            }

    return router


def _school_ids(value: str | None) -> list[UUID]:
    if not value:
        return []
    try:
        return list(dict.fromkeys(UUID(item.strip()) for item in value.split(",") if item.strip()))
    except ValueError as error:
        raise HTTPException(
            status_code=422, detail="school_ids must contain UUID values"
        ) from error
