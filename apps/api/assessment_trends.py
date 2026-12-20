"""Assessment Trends comparison and local workbook administration API."""

import json
from apps.api.core.access import can_manage

from pathlib import Path
from packages.configuration import get_runtime_paths
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from packages.assessment_trends import service


def create_assessment_trends_router(database_path: Path, *, admin_enabled: bool) -> APIRouter:
    router = APIRouter(prefix="/api/assessment-trends", tags=["assessment-trends"])
    database = database_path.resolve()
    engine = create_engine(
        f"sqlite+pysqlite:///{database.as_posix()}", connect_args={"check_same_thread": False}
    )
    if database.is_file():
        service.ensure_schema(engine)

    def require_database() -> None:
        if not database.is_file():
            raise HTTPException(503, "The portfolio database is not available")

    def require_admin() -> None:
        require_database()
        if not can_manage(admin_enabled):
            raise HTTPException(403, "Assessment data management is not enabled")

    async def read_upload(file: UploadFile) -> bytes:
        try:
            content = await file.read(service.MAX_FILE_BYTES + 1)
        finally:
            await file.close()
        if len(content) > service.MAX_FILE_BYTES:
            raise HTTPException(413, "The workbook exceeds the 25 MB limit")
        return content

    @router.get("/context")
    def context() -> dict[str, Any]:
        require_database()
        with Session(engine) as session:
            return service.context_response(session, can_manage(admin_enabled))

    @router.get("/comparison")
    def comparison(
        assessment: str = "M-STEP",
        subject: str = "Math",
        grade: str = "All Grades",
        start_year: str | None = None,
        end_year: str | None = None,
        schools: Annotated[list[str] | None, Query()] = None,
        period: str = Query(default="latest", pattern="^(latest|history|custom)$"),
    ) -> dict[str, Any]:
        require_database()
        with Session(engine) as session:
            return service.comparison_response(
                session, assessment, subject, grade, start_year, end_year, schools or [], period
            )

    @router.get("/schools/{portfolio_school_id}/latest")
    def latest_school(
        portfolio_school_id: str,
        subject: str = Query("Math", pattern="^(Math|ELA)$"),
        year: str | None = Query(None, pattern="^\\d{4}-\\d{2}$"),
    ):
        require_database()
        with Session(engine) as session:
            try:
                return service.latest_school_assessment(session, portfolio_school_id, subject, year)
            except LookupError as error:
                raise HTTPException(404, str(error)) from error

    @router.get("/schools/{portfolio_school_id}")
    def school(portfolio_school_id: str) -> dict[str, Any]:
        require_database()
        with Session(engine) as session:
            try:
                return service.school_response(session, portfolio_school_id)
            except LookupError as error:
                raise HTTPException(404, str(error)) from error

    @router.get("/export.csv")
    def export(
        assessment: str = "M-STEP",
        subject: str = "Math",
        grade: str = "All Grades",
        start_year: str | None = None,
        end_year: str | None = None,
        schools: Annotated[list[str] | None, Query()] = None,
        period: str = Query(default="latest", pattern="^(latest|history|custom)$"),
    ) -> Response:
        require_database()
        with Session(engine) as session:
            payload = service.comparison_response(
                session, assessment, subject, grade, start_year, end_year, schools or [], period
            )
        return Response(
            service.export_csv(payload),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=assessment-trends.csv"},
        )

    @router.post("/admin/import/preview")
    async def preview(
        file: Annotated[UploadFile, File()], resolutions: Annotated[str, Form()] = "{}"
    ) -> dict[str, Any]:
        require_admin()
        content = await read_upload(file)
        try:
            choices = json.loads(resolutions)
        except json.JSONDecodeError as error:
            raise HTTPException(422, "Mappings must be valid JSON") from error
        with Session(engine) as session:
            return service.preview_import(session, content, file.filename or "upload.xlsx", choices)

    @router.post("/admin/import/apply")
    async def apply(
        file: Annotated[UploadFile, File()],
        checksum: Annotated[str, Form()],
        resolutions: Annotated[str, Form()] = "{}",
    ) -> dict[str, Any]:
        require_admin()
        content = await read_upload(file)
        try:
            choices = json.loads(resolutions)
        except json.JSONDecodeError as error:
            raise HTTPException(422, "Mappings must be valid JSON") from error
        with Session(engine) as session:
            try:
                return service.apply_import(
                    session,
                    content,
                    file.filename or "upload.xlsx",
                    checksum,
                    get_runtime_paths().sources / "assessment-trend-sources",
                    choices,
                )
            except ValueError as error:
                raise HTTPException(422, str(error)) from error

    @router.get("/admin/history")
    def history() -> list[dict[str, Any]]:
        require_admin()
        with Session(engine) as session:
            return service.import_history(session)

    @router.delete("/admin/imports/{import_id}")
    def remove(import_id: UUID) -> dict[str, Any]:
        require_admin()
        with Session(engine) as session:
            try:
                return service.remove_import(session, import_id)
            except LookupError as error:
                raise HTTPException(404, str(error)) from error

    @router.get("/admin/imports/{import_id}/source")
    def download_source(import_id: UUID) -> FileResponse:
        require_admin()
        with Session(engine) as session:
            try:
                path, filename = service.source_path(session, import_id)
            except LookupError as error:
                raise HTTPException(404, str(error)) from error
        return FileResponse(
            path,
            filename=filename,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @router.put("/admin/mappings/{source_kind}/{source_key}")
    def mapping(source_kind: str, source_key: str, portfolio_school_id: str) -> dict[str, Any]:
        require_admin()
        with Session(engine) as session:
            try:
                return service.update_mapping(session, source_kind, source_key, portfolio_school_id)
            except (LookupError, ValueError) as error:
                raise HTTPException(422, str(error)) from error

    return router
