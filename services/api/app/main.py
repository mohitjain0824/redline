from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.api.approvals import router as approvals_router
from app.api.chat import router as chat_router
from app.api.contracts import router as contracts_router
from app.api.redlines import router as redlines_router
from app.api.reviews import router as reviews_router
from app.api.reviews_events import router as reviews_events_router
from app.api.reviews_export import router as reviews_export_router
from app.db.session import make_engine, make_session_factory
from app.settings import Settings, get_settings


class Health(BaseModel):
    status: str


def create_app(settings: Settings | None = None) -> FastAPI:
    """The API only queues work; the worker (app/jobs) runs it."""
    settings = settings or get_settings()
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

    @app.get("/health", tags=["health"], operation_id="getHealth")
    def health() -> Health:
        return Health(status="ok")

    app.include_router(contracts_router)
    app.include_router(reviews_router)
    app.include_router(reviews_events_router)
    app.include_router(approvals_router)
    app.include_router(redlines_router)
    app.include_router(reviews_export_router)
    app.include_router(chat_router)
    return app


app = create_app()
