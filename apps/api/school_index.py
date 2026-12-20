"""Portfolio School Index analytics and local workbook administration."""

from apps.api.core.access import can_manage

from pathlib import Path
from packages.configuration import get_runtime_paths
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from packages.school_index import service
from packages.school_index import updates
from pydantic import BaseModel, Field


class UpdateRequest(BaseModel):
    source_url: str = Field(max_length=2048)
    checksum: str = Field(default="", max_length=64)


def create_school_index_router(database_path: Path, *, admin_enabled: bool) -> APIRouter:
    router = APIRouter(prefix="/api/school-index", tags=["school-index"])
    database = database_path.resolve()
    engine = create_engine(
        f"sqlite+pysqlite:///{database.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    if database.is_file():
        service.ensure_school_index_schema(engine)

    def require_database() -> None:
        if not database.is_file():
            raise HTTPException(503, "The portfolio database is not available")

    def require_admin() -> None:
        if not can_manage(admin_enabled):
            raise HTTPException(403, "School Index data management is not enabled")
        require_database()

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

    @router.post("/admin/updates/check")
    def check_updates():
        require_admin()
        try:
            files = updates.discover()
            with Session(engine) as session:
                years = set(service.available_years(session))
            return {"files": [{**f, "year_imported": f["school_year"] in years} for f in files]}
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @router.post("/admin/updates/preview")
    def preview_update(payload: UpdateRequest):
        require_admin()
        try:
            with Session(engine) as session:
                return updates.preview_update(session, payload.source_url)[0]
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @router.post("/admin/updates/apply")
    def apply_update(payload: UpdateRequest):
        require_admin()
        try:
            with Session(engine) as session:
                return updates.apply_update(
                    session,
                    payload.source_url,
                    payload.checksum,
                    get_runtime_paths().sources / "school-index-sources",
                )
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @router.get("/overview")
    def overview(school_year: str | None = None) -> dict[str, Any]:
        require_database()
        with Session(engine) as session:
            return service.overview_response(session, school_year)

    @router.get("/schools/{portfolio_school_id}")
    def school(portfolio_school_id: str, school_year: str | None = None) -> dict[str, Any]:
        require_database()
        with Session(engine) as session:
            try:
                return service.school_response(session, portfolio_school_id, school_year)
            except LookupError as error:
                raise HTTPException(404, str(error)) from error

    @router.post("/admin/import/preview")
    async def preview(file: Annotated[UploadFile, File()]) -> dict[str, Any]:
        require_admin()
        content = await read_upload(file)
        with Session(engine) as session:
            return service.preview_import(session, content, file.filename or "upload.xlsx")

    @router.post("/admin/import/apply")
    async def apply(
        file: Annotated[UploadFile, File()], checksum: Annotated[str, Form()]
    ) -> dict[str, Any]:
        require_admin()
        content = await read_upload(file)
        with Session(engine) as session:
            try:
                return service.apply_import(
                    session,
                    content,
                    file.filename or "upload.xlsx",
                    checksum,
                    get_runtime_paths().sources / "school-index-sources",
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

    return router
