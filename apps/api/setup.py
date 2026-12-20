"""ZIP setup API and request-scoped selection of a restored installation."""

import shutil
import tempfile
from apps.api.core.config import get_settings
from apps.api.core.access import can_manage

from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask

from packages.configuration.runtime import environment, runtime_environment
from packages.setup.service import (
    CONFIG_FILES, FOLDERS, MAX_UPLOAD, SetupError, SetupManager, installation_environment,
)


class InstallationMiddleware:
    """Refresh the atomic selection per worker; isolate configuration per request/thread."""

    def __init__(self, app, *, manager, factory):
        self.app = app
        self.manager = manager
        self.factory = factory
        self.child = None
        self.workspace = None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/api/setup"):
            return await self.app(scope, receive, send)
        try:
            selected = self.manager.selected()
        except SetupError as error:
            return await JSONResponse({"detail": str(error)}, status_code=503)(scope, receive, send)
        if selected is None:
            return await self.app(scope, receive, send)
        with runtime_environment(installation_environment(selected)):
            if self.workspace != selected:
                self.child = self.factory(selected)
                self.workspace = selected
            await self.child(scope, receive, send)


def create_setup_router(manager: SetupManager, *, admin_enabled: bool):
    router = APIRouter(prefix="/api/setup", tags=["setup"])

    def require_admin(request: Request):
        if not can_manage(admin_enabled):
            raise HTTPException(403, "Setup is not enabled for this installation.")
        origin = request.headers.get("origin")
        if origin and origin != (get_settings().benchmark_public_origin or str(request.base_url).rstrip("/")):
            raise HTTPException(403, "Use setup from this Benchmark window.")

    @router.get("/status")
    def status():
        try:
            installed = manager.selected() is not None
        except SetupError as error:
            raise HTTPException(503, str(error)) from None
        link = environment().get("BENCHMARK_SHARED_DRIVE_URL", "") if can_manage(admin_enabled) else ""
        try:
            parsed = urlparse(link)
            valid = (parsed.scheme == "https" and parsed.hostname in {"drive.google.com", "docs.google.com"}
                     and not parsed.username and not parsed.password and parsed.port in (None, 443))
        except ValueError:
            valid = False
        if not valid:
            link = ""
        return {"installed": installed, "can_setup": can_manage(admin_enabled),
                "synthetic_only": manager.synthetic_only, "drive_url": link or None,
                "files": [*CONFIG_FILES, "benchmark.sqlite"], "folders": list(FOLDERS),
                "maximum_upload_mb": MAX_UPLOAD // (1024 * 1024)}

    async def process(request: Request, *, apply: bool):
        require_admin(request)
        if apply and request.headers.get("x-benchmark-aggregate-confirmed") != "yes":
            raise HTTPException(422, "Confirm that the package contains approved aggregate data only.")
        if request.headers.get("content-type", "").split(";")[0] not in {"application/zip", "application/octet-stream"}:
            raise HTTPException(415, "Upload the ZIP directly; unzipping is unnecessary.")
        try:
            length = int(request.headers.get("content-length", "0"))
        except ValueError:
            raise HTTPException(400, "Invalid upload length.") from None
        if length > MAX_UPLOAD:
            raise HTTPException(413, "The ZIP exceeds the 512 MB upload limit.")
        manager.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            with tempfile.TemporaryDirectory(prefix="upload-", dir=manager.root) as temp:
                package = Path(temp) / "package.zip"
                total = 0
                with package.open("xb") as output:
                    async for chunk in request.stream():
                        total += len(chunk)
                        if total > MAX_UPLOAD:
                            raise HTTPException(413, "The ZIP exceeds the 512 MB upload limit.")
                        output.write(chunk)
                if not total:
                    raise HTTPException(422, "Choose a nonempty ZIP file.")
                # SQLite/Excel validation must not block the ASGI event loop.
                from starlette.concurrency import run_in_threadpool
                if apply:
                    return await run_in_threadpool(manager.install, package, request.headers.get("x-benchmark-preview", ""))
                return await run_in_threadpool(manager.preview, package)
        except SetupError as error:
            raise HTTPException(409 if (manager.root / "active.json").exists() else 422, str(error)) from None

    @router.post("/preview")
    async def preview(request: Request):
        return await process(request, apply=False)

    @router.post("/install")
    async def install(request: Request):
        return await process(request, apply=True)

    @router.get("/example.zip")
    def example(request: Request):
        require_admin(request)
        manager.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        folder = Path(tempfile.mkdtemp(prefix="fictional-example-", dir=manager.root))
        try:
            from packages.setup.example import build_example
            package = build_example(folder)
            return FileResponse(package, media_type="application/zip", filename="Benchmark-fictional-setup.zip",
                                background=BackgroundTask(shutil.rmtree, folder))
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(500, "The fictional example could not be prepared. Try again or ask your administrator.") from None

    return router
