"""Local-admin preview and confirmation for unified MI School Data imports."""

from apps.api.core.access import can_manage

from pathlib import Path
from packages.configuration import get_runtime_paths
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from packages.mi_school_data import service


def create_mi_school_data_router(database_path: Path, *, admin_enabled: bool):
    router = APIRouter(prefix="/api/mi-school-data", tags=["mi-school-data"])
    database = database_path.resolve()
    engine = create_engine(
        f"sqlite+pysqlite:///{database.as_posix()}", connect_args={"check_same_thread": False}
    )

    def require_admin():
        if not database.is_file():
            raise HTTPException(503, "The portfolio database is not available.")
        if not can_manage(admin_enabled):
            raise HTTPException(403, "Local data management is not enabled.")

    async def read(file):
        try:
            content = await file.read(service.MAX_FILE_BYTES + 1)
        finally:
            await file.close()
        if len(content) > service.MAX_FILE_BYTES:
            raise HTTPException(413, "The file exceeds the 25 MB limit.")
        return content

    @router.get("/context")
    def context():
        if not database.is_file():
            raise HTTPException(503, "The portfolio database is not available.")
        with Session(engine) as session:
            return {
                "can_manage": can_manage(admin_enabled),
                "history": service.history(session) if can_manage(admin_enabled) else [],
            }

    @router.post("/admin/import/preview")
    async def preview(file: Annotated[UploadFile, File()]):
        require_admin()
        content = await read(file)
        with Session(engine) as session:
            try:
                return service.preview_import(session, content, file.filename or "upload.xlsx")
            except ValueError as error:
                raise HTTPException(422, str(error)) from error
            except Exception as error:
                raise HTTPException(
                    422, "The report could not be read. Use an unencrypted CSV or XLSX export."
                ) from error

    @router.post("/admin/import/apply")
    async def apply(file: Annotated[UploadFile, File()], token: Annotated[str, Form()]):
        require_admin()
        content = await read(file)
        with Session(engine) as session:
            try:
                return service.apply_import(
                    session,
                    content,
                    file.filename or "upload.xlsx",
                    token,
                    get_runtime_paths().sources / "mi-school-data-sources",
                )
            except ValueError as error:
                raise HTTPException(422, str(error)) from error

    return router
