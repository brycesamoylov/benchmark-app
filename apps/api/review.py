"""Read-only aggregate review endpoints."""
from fastapi import APIRouter, Query, Response
from apps.api.dashboard import DashboardStore
from packages.reviewer import feedback
from packages.reviewer.goal_worksheet import goal_worksheet


def create_review_router(database_path):
    router = APIRouter(prefix="/api/review", tags=["review"])
    store = DashboardStore(database_path)

    @router.get("/context")
    def context():
        with store.session() as session:
            return feedback.context(session)

    @router.get("/comparison")
    def comparison(group: str = Query("all", pattern="^(all|k8|high)$"), year: str = "",
                   assessment: str = Query("M-STEP", pattern="^(M-STEP|PSAT|SAT)$"),
                   subject: str = "ELA", grade: str = "All Grades", index_year: str | None = None):
        with store.session() as session:
            return feedback.comparison(session, group, year, assessment, subject, grade, index_year)

    @router.get("/coverage")
    def coverage():
        with store.session() as session:
            return feedback.coverage(session)

    @router.get("/goals/worksheet")
    def worksheet():
        with store.session() as session:
            return Response(goal_worksheet(session), media_type="text/html; charset=utf-8",
                            headers={"Content-Disposition": 'attachment; filename="Benchmark-authorizer-metric-review.html"',
                                     "Cache-Control": "no-store"})

    @router.get("/coverage/report")
    def report():
        with store.session() as session:
            return Response(feedback.report_text(feedback.coverage(session)), media_type="text/plain; charset=utf-8",
                            headers={"Content-Disposition": 'attachment; filename="Benchmark-data-availability.txt"'})

    return router
