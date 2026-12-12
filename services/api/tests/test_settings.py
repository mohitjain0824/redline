import pytest

from app.settings import Settings


def make(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def test_reads_models_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    s = make(monkeypatch, MODEL_MAIN="m", MODEL_CHEAP="c", MODEL_EMBED="e", EMBED_API="cohere")
    assert (s.deployment("main"), s.deployment("cheap"), s.deployment("embed")) == ("m", "c", "e")
    assert s.embed_api == "cohere"


def test_blank_values_become_none(monkeypatch: pytest.MonkeyPatch) -> None:
    s = make(
        monkeypatch,
        MODEL_MAIN_REASONING_EFFORT="",
        MODEL_CHEAP_REASONING_EFFORT="low",
        EMBED_DIMENSIONS="",
        MODEL_MAIN_PRICE_IN_PER_MTOK=" ",
    )
    assert s.reasoning_effort("main") is None
    assert s.reasoning_effort("cheap") == "low"
    assert s.reasoning_effort("embed") is None
    assert s.embed_dimensions is None
    assert s.prices("main") == (None, None)


def test_prices_and_dimensions_parse(monkeypatch: pytest.MonkeyPatch) -> None:
    s = make(
        monkeypatch,
        MODEL_CHEAP_PRICE_IN_PER_MTOK="0.15",
        MODEL_CHEAP_PRICE_OUT_PER_MTOK="0.6",
        EMBED_DIMENSIONS="2048",
    )
    assert s.prices("cheap") == (0.15, 0.6)
    assert s.embed_dimensions == 2048


def test_cors_origins_from_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    s = make(monkeypatch, CORS_ORIGINS="http://a:1, http://b:2")
    assert s.cors_origins == ["http://a:1", "http://b:2"]


def test_database_url_built_from_postgres_values(monkeypatch: pytest.MonkeyPatch) -> None:
    s = make(monkeypatch, POSTGRES_PASSWORD="p@ss word", POSTGRES_HOST="db", POSTGRES_PORT="5433")
    assert s.database_url == "postgresql+psycopg://redline:p%40ss+word@db:5433/redline"


def test_database_url_override(monkeypatch: pytest.MonkeyPatch) -> None:
    s = make(monkeypatch, DATABASE_URL="sqlite:///x.db")
    assert s.database_url == "sqlite:///x.db"


def test_docintel_defaults_fit_free_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    s = make(monkeypatch)
    assert s.docintel_endpoint == ""
    assert s.docintel_api_version == "2024-11-30"
    assert s.docintel_max_pages == 2
    assert s.max_upload_bytes == 4 * 1024 * 1024


def test_docintel_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    s = make(
        monkeypatch,
        DOCINTEL_ENDPOINT="https://di.cognitiveservices.azure.com/",
        DOCINTEL_KEY="di-secret",
        DOCINTEL_MAX_PAGES="4",
    )
    assert s.docintel_endpoint == "https://di.cognitiveservices.azure.com/"
    assert s.docintel_key.get_secret_value() == "di-secret"
    assert s.docintel_max_pages == 4


def test_secrets_not_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    s = make(
        monkeypatch,
        FOUNDRY_API_KEY="super-secret-value",
        POSTGRES_PASSWORD="pg-secret",
        DOCINTEL_KEY="di-secret",
    )
    assert "super-secret-value" not in repr(s)
    assert "pg-secret" not in repr(s)
    assert "di-secret" not in repr(s)
    assert s.foundry_api_key.get_secret_value() == "super-secret-value"


def test_model_per_step_defaults_follow_adr_003() -> None:
    s = Settings(_env_file=None)
    # The verifier moved to the cheap model in M07 (ADR-003 addendum).
    assert (s.compliance_role, s.redline_role, s.verifier_role) == ("cheap", "main", "cheap")
    assert s.compliance_prompt_version == "compliance_v4" and s.redline_max_rounds == 2
