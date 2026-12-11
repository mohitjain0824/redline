from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.api.contracts import ContractProcessor
from app.api.contracts import router as contracts_router
from app.db.session import make_engine, make_session_factory
from app.settings import Settings, get_settings


class Health(BaseModel):
    status: str


def create_app(
    settings: Settings | None = None, contract_processor: ContractProcessor | None = None
) -> FastAPI:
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
    app.state.contract_processor = contract_processor

    @app.get("/health", tags=["health"], operation_id="getHealth")
    def health() -> Health:
        return Health(status="ok")

    app.include_router(contracts_router)
    return app


app = create_app()
