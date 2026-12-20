"""FastAPI application entrypoint."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from apps.api.assessment_trends import create_assessment_trends_router
from apps.api.core.config import get_settings
from apps.api.core.access import AccessMiddleware, current_identity
from apps.api.core.logging import configure_logging
from apps.api.dashboard import create_dashboard_router
from apps.api.goal_admin import create_goal_admin_router
from apps.api.nwea import create_nwea_router
from apps.api.nwea_results import create_nwea_results_router
from apps.api.school_index import create_school_index_router
from apps.api.setup import create_setup_router, InstallationMiddleware
from packages.setup.service import SetupManager
from apps.api.review import create_review_router
from apps.api.mi_school_data import create_mi_school_data_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("starting academic-platform API (env=%s)", settings.app_env)
    yield
    logger.info("shutting down academic-platform API")


def create_app(
    *,
    dashboard_database_path: Path | None = None,
    dashboard_static_path: Path | None = None,
    local_admin_enabled: bool | None = None,
    enable_setup: bool = True,
) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    app = FastAPI(title="Michigan Education Data Platform API", lifespan=lifespan)
    settings = get_settings()
    app.include_router(create_mi_school_data_router(
        dashboard_database_path or settings.dashboard_database_path,
        admin_enabled=settings.local_admin_enabled if local_admin_enabled is None else local_admin_enabled,
    ))
    app.include_router(create_review_router(dashboard_database_path or settings.dashboard_database_path))
    app.include_router(
        create_nwea_results_router(
            dashboard_database_path or settings.dashboard_database_path,
            admin_enabled=settings.local_admin_enabled
            if local_admin_enabled is None
            else local_admin_enabled,
        )
    )
    app.include_router(
        create_assessment_trends_router(
            dashboard_database_path or settings.dashboard_database_path,
            admin_enabled=(
                settings.local_admin_enabled if local_admin_enabled is None else local_admin_enabled
            ),
        )
    )
    app.include_router(
        create_school_index_router(
            dashboard_database_path or settings.dashboard_database_path,
            admin_enabled=settings.local_admin_enabled
            if local_admin_enabled is None
            else local_admin_enabled,
        )
    )
    app.include_router(
        create_dashboard_router(dashboard_database_path or settings.dashboard_database_path)
    )
    app.include_router(
        create_goal_admin_router(dashboard_database_path or settings.dashboard_database_path)
    )
    app.include_router(
        create_nwea_router(
            dashboard_database_path or settings.dashboard_database_path,
            admin_enabled=(
                settings.local_admin_enabled if local_admin_enabled is None else local_admin_enabled
            ),
        )
    )

    if enable_setup:
        manager = SetupManager(
            dashboard_database_path or settings.dashboard_database_path,
            synthetic_only=not (settings.app_env == "production" and settings.setup_allow_operational),
        )
        admin = settings.local_admin_enabled if local_admin_enabled is None else local_admin_enabled
        app.include_router(create_setup_router(manager, admin_enabled=admin))
        app.add_middleware(
            InstallationMiddleware, manager=manager,
            factory=lambda workspace: create_app(
                dashboard_database_path=workspace / "data/data/benchmark.sqlite",
                dashboard_static_path=dashboard_static_path or settings.dashboard_static_path,
                local_admin_enabled=admin, enable_setup=False,
            ),
        )

    # Outermost: authenticate before restored-workspace selection or request-body reads.
    app.add_middleware(
        AccessMiddleware, settings=settings,
        management_enabled=settings.local_admin_enabled if local_admin_enabled is None else local_admin_enabled,
    )

    @app.get("/api/access/me")
    def access_identity():
        identity = current_identity()
        return {"mode": settings.benchmark_access_mode,
                "role": identity.role if identity else "viewer",
                "subject": identity.subject if identity else None,
                "email": identity.email if identity else None}

    @app.get("/health")
    def health() -> dict[str, str]:
        """Liveness/readiness probe used by Docker healthchecks and monitoring."""
        return {"status": "ok"}

    static_path = (dashboard_static_path or settings.dashboard_static_path).resolve()
    if static_path.is_dir():
        app.mount("/", StaticFiles(directory=static_path, html=True), name="dashboard")

    return app


app = create_app()
