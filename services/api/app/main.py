from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.api.approvals import router as approvals_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.contracts import router as contracts_router
from app.api.playbook import router as playbook_router
from app.api.redlines import router as redlines_router
from app.api.reviews import router as reviews_router
from app.api.reviews_events import router as reviews_events_router
from app.api.reviews_export import router as reviews_export_router
from app.auth import build_auth
from app.auth.deps import current_user
from app.db.session import make_engine, make_session_factory
from app.guardrails.prompt_shields import make_shields
from app.guardrails.rate_limits import build_limits
from app.observability.logging import configure_logging
from app.observability.tracing import configure_tracing
from app.settings import Settings, get_settings


class Health(BaseModel):
    status: str


def create_app(settings: Settings | None = None) -> FastAPI:
    """The API only queues work; the worker (app/jobs) runs it."""
    settings = settings or get_settings()
    configure_logging()
    app = FastAPI(
        title="Redline API",
        version="0.1.0",
        description="Vendor contract review workbench for Meridian Bank.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    engine = make_engine(settings.database_url)  # lazy: no connection until the first request
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.auth = build_auth(settings)
    app.state.limits = build_limits(settings)
    app.state.shields = make_shields(settings)  # screens chat questions

    @app.get("/health", tags=["health"], operation_id="getHealth")
    def health() -> Health:
        return Health(status="ok")

    app.include_router(auth_router)
    # Everything else needs a signed-in user; Manager-only routes add their own check (ADR-005).
    signed_in = [Depends(current_user)]
    for router in (
        contracts_router,
        reviews_router,
        reviews_events_router,
        approvals_router,
        redlines_router,
        reviews_export_router,
        chat_router,
        playbook_router,
    ):
        app.include_router(router, dependencies=signed_in)
    if configure_tracing("redline-api", settings, app):
        configure_logging()  # covers any handler the exporter added
    return app


app = create_app()
