from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db.models import Base
from app.main import create_app
from app.settings import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        foundry_openai_base_url="https://example.services.ai.azure.com/openai/v1/",
        foundry_api_key="test-key",
        model_main="main-deployment",
        model_cheap="cheap-deployment",
        model_embed="embed-deployment",
        compliance_role="main",  # the product default is cheap (ADR-003); most tests script the main model
        DATABASE_URL="sqlite://",
        storage_dir=str(tmp_path / "storage"),
    )


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app = create_app(settings, processor_factory=None)
    Base.metadata.create_all(app.state.engine)
    return TestClient(app)
