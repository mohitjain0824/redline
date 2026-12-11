import pytest
from app.main import create_app
from app.settings import Settings
from fastapi.testclient import TestClient


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        foundry_openai_base_url="https://example.services.ai.azure.com/openai/v1/",
        foundry_api_key="test-key",
        model_main="main-deployment",
        model_cheap="cheap-deployment",
        model_embed="embed-deployment",
    )


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))
