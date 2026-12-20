"""Local-admin imports and aggregate-only NWEA Results read endpoints."""

from apps.api.core.access import can_manage

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from packages.nwea_results.schema import validate_export
from packages.nwea_results.service import apply, ensure_schema, get_context, get_dashboard, get_performance, preview, remove_import

MAX_BYTES = 50 * 1024 * 1024


def create_nwea_results_router(database_path: Path, *, admin_enabled: bool):
    router = APIRouter(prefix="/api/nwea-results", tags=["nwea-results"])
    engine = None

    def session():
        nonlocal engine
        if not database_path.is_file():
            raise HTTPException(503, "Demo database is not built")
        if engine is None:
            engine = create_engine(
                f"sqlite+pysqlite:///{database_path.resolve().as_posix()}",
                connect_args={"check_same_thread": False},
            )
            ensure_schema(engine)
        return Session(engine)

    async def validated(request: Request):
        if not can_manage(admin_enabled):
            raise HTTPException(403, "NWEA Results data management is not enabled")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > MAX_BYTES:
                raise HTTPException(413, "Aggregate JSON must be no larger than 50 MB")
        try:
            return bytes(raw), validate_export(bytes(raw))
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @router.get("/context")
    def context():
        with session() as store:
            return get_context(store, can_manage(admin_enabled))

    @router.get("/dashboard")
    def dashboard(
        district: str = Query("", max_length=255),
        building: str = Query("", max_length=255),
        school_year: str = Query("", max_length=9),
        season: str = Query("Spring", pattern="^(Fall|Winter|Spring)$"),
        population: str = Query("3+ year district cohort", max_length=100),
        subject: str = Query("Language Arts", pattern="^(Language Arts|Mathematics)$"),
    ):
        with session() as store:
            return get_dashboard(
                store, district, building, school_year, season, population, subject
            )

    @router.get("/performance")
    def performance(
        school_year: str = Query("", max_length=9),
        season: str = Query("Spring", pattern="^(Fall|Winter|Spring)$"),
        population: str = Query("All tested students", max_length=100),
        subject: str = Query("Language Arts", pattern="^(Language Arts|Mathematics)$"),
    ):
        with session() as store:
            return get_performance(store, school_year, season, population, subject)

    @router.post("/preview")
    async def preview_file(request: Request):
        raw, export = await validated(request)
        with session() as store:
            return preview(store, export, raw)

    @router.post("/import")
    async def import_file(
        request: Request,
        confirmation_token: str = Query(..., max_length=64),
        filename: str = Query("aggregate.json", max_length=255),
    ):
        raw, export = await validated(request)
        safe_filename = filename.replace("\\", "/").split("/")[-1]
        with session() as store:
            # Serialize scope check + replacement. No partial writes on validation/conflict.
            store.connection().exec_driver_sql("BEGIN IMMEDIATE")
            try:
                return apply(store, export, raw, safe_filename, confirmation_token)
            except ValueError as error:
                raise HTTPException(409, str(error)) from None

    @router.delete("/imports/{import_id}")
    def delete_import(import_id: UUID):
        if not can_manage(admin_enabled):
            raise HTTPException(403, "NWEA Results data management is not enabled")
        with session() as store:
            store.connection().exec_driver_sql("BEGIN IMMEDIATE")
            try:
                return remove_import(store, import_id)
            except LookupError as error:
                raise HTTPException(404, str(error)) from None
            except ValueError as error:
                raise HTTPException(409, str(error)) from None

    return router
