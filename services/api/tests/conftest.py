import os
import uuid
from pathlib import Path

import pytest
from fakes import signed_in
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.db.models import Base
from app.db.session import make_engine, make_session_factory
from app.main import create_app
from app.rag import cache
from app.settings import Settings


@pytest.fixture(autouse=True)
def _empty_caches():
    """The retrieval caches are process-wide: no test may see another's entries."""
    cache.clear()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        foundry_openai_base_url="https://example.services.ai.azure.com/openai/v1/",
        foundry_api_key="test-key",
        model_main="main-deployment",
        model_cheap="cheap-deployment",
        model_embed="embed-deployment",
        prompt_shields="off",  # tests that screen text pass their own fake
        instruction_screen="off",
        compliance_role="main",  # the product default is cheap (ADR-003); most tests script the main model
        DATABASE_URL="sqlite://",
        storage_dir=str(tmp_path / "storage"),
        auth_key_dir=str(tmp_path / "auth"),
        demo_analyst_password="analyst-test-only",
        demo_manager_password="manager-test-only",
    )


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    return signed_in(app)


@pytest.fixture
def pg_url():
    """A throwaway schema in the TEST_DATABASE_URL Postgres; skips without one (CI requires it)."""
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        if os.environ.get("REQUIRE_PG") == "1":
            raise RuntimeError("REQUIRE_PG=1 but TEST_DATABASE_URL is not set")
        pytest.skip("TEST_DATABASE_URL not set")
    schema = f"t_{uuid.uuid4().hex[:10]}"
    admin = create_engine(url)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    separator = "&" if "?" in url else "?"
    try:
        yield f"{url}{separator}options=-csearch_path%3D{schema}"
    finally:
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def session_factory(tmp_path: Path):
    """A file-backed SQLite database: separate connections, so worker code can use several sessions."""
    engine = make_engine(f"sqlite:///{(tmp_path / 'redline.db').as_posix()}")
    Base.metadata.create_all(engine)
    yield make_session_factory(engine)
    engine.dispose()
