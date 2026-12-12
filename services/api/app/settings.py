from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import quote_plus

from pydantic import BeforeValidator, Field, SecretStr
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Role = Literal["main", "cheap", "embed"]


def _blank_to_none(value: object) -> object:
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _split_csv(value: object) -> object:
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return value


OptionalStr = Annotated[str | None, BeforeValidator(_blank_to_none)]
OptionalInt = Annotated[int | None, BeforeValidator(_blank_to_none)]
OptionalFloat = Annotated[float | None, BeforeValidator(_blank_to_none)]


class Settings(BaseSettings):
    """Runtime configuration. Every value comes from the environment or .env; nothing is hardcoded."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    foundry_openai_base_url: str = ""
    foundry_api_key: SecretStr = SecretStr("")

    model_main: str = ""
    model_cheap: str = ""
    model_embed: str = ""
    model_main_reasoning_effort: OptionalStr = None
    model_cheap_reasoning_effort: OptionalStr = None

    model_main_price_in_per_mtok: OptionalFloat = None
    model_main_price_out_per_mtok: OptionalFloat = None
    model_cheap_price_in_per_mtok: OptionalFloat = None
    model_cheap_price_out_per_mtok: OptionalFloat = None
    model_embed_price_in_per_mtok: OptionalFloat = None

    # A deployment's requests-per-minute quota; the wrapper paces calls under it. Blank = no pacing.
    model_main_rpm: OptionalInt = None
    model_cheap_rpm: OptionalInt = None
    model_embed_rpm: OptionalInt = None

    embed_api: Literal["openai", "cohere"] = "openai"
    embed_dimensions: OptionalInt = None

    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 3
    llm_max_invalid_retries: int = 2
    # Extra waits on 429 after the SDK's own retries (deployments here allow 20 requests a minute).
    llm_rate_limit_retries: int = 6

    postgres_user: str = "redline"
    postgres_password: SecretStr = SecretStr("")
    postgres_db: str = "redline"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    # Full SQLAlchemy URL; when blank it is built from the POSTGRES_* values above.
    database_url_override: OptionalStr = Field(default=None, validation_alias="DATABASE_URL")

    # Azure AI Document Intelligence (layout model). Free F0 tier: first 2 pages of a PDF only,
    # 500 page units a month, 4 MB per file; DOCX counts 1 page unit per 3,000 characters.
    docintel_endpoint: str = ""
    docintel_key: SecretStr = SecretStr("")
    docintel_api_version: str = "2024-11-30"
    # Files with more pages are refused instead of being silently truncated by F0.
    docintel_max_pages: int = 2
    docintel_timeout_seconds: float = 120.0

    # Azure AI Search (Free tier, mj-redline-search): playbook rules for retrieval (from M03).
    search_endpoint: str = ""
    search_api_key: SecretStr = SecretStr("")
    search_index: str = "playbook-rules"
    search_api_version: str = "2024-07-01"
    # vector | hybrid | hybrid_filter (hybrid plus a clause-type filter); ADR-002 records the choice.
    retrieval_mode: Literal["vector", "hybrid", "hybrid_filter"] = "hybrid_filter"
    retrieval_top_k: int = 3
    # Clauses assessed in parallel by the review graph's fan-out.
    review_max_concurrency: int = 4
    # Which chat model runs each step (main or cheap); M04 compares them for compliance (ADR-003).
    compliance_role: Literal["main", "cheap"] = "cheap"
    # Compliance prompt version (app/prompts); M04's tuning log records which one is the default.
    compliance_prompt_version: str = "compliance_v3"
    redline_role: Literal["main", "cheap"] = "main"
    verifier_role: Literal["main", "cheap"] = "main"
    summary_role: Literal["main", "cheap"] = "main"
    qa_role: Literal["main", "cheap"] = "cheap"
    # Redline -> verify rounds per clause (spec: at most 2).
    redline_max_rounds: int = 2

    # Uploaded contract files (a Compose volume locally; Blob Storage from M09).
    storage_dir: str = "storage"
    # 4 MB is the Document Intelligence F0 per-file limit.
    max_upload_bytes: int = 4 * 1024 * 1024

    # The worker (app/jobs): jobs run in parallel, and where parsed documents are cached.
    worker_concurrency: int = 4
    docintel_cache_dir: OptionalStr = None  # default: <storage_dir>/docintel-cache
    # Where rules.json is when it is not at data/playbook/ in a checkout (the containers).
    playbook_rules_path: OptionalStr = None

    # Development only, until Entra ID (M07): take the user and role from X-Dev-User and X-Dev-Role.
    dev_auth_enabled: bool = False

    cors_origins: Annotated[list[str], NoDecode, BeforeValidator(_split_csv)] = Field(
        default_factory=lambda: ["http://localhost:4200"]
    )

    @property
    def database_url(self) -> str:
        if self.database_url_override:
            return self.database_url_override
        password = quote_plus(self.postgres_password.get_secret_value())
        return (
            f"postgresql+psycopg://{quote_plus(self.postgres_user)}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    def deployment(self, role: Role) -> str:
        return {"main": self.model_main, "cheap": self.model_cheap, "embed": self.model_embed}[role]

    def reasoning_effort(self, role: Role) -> str | None:
        return {"main": self.model_main_reasoning_effort, "cheap": self.model_cheap_reasoning_effort}.get(
            role
        )

    def requests_per_minute(self, role: Role) -> int | None:
        return {"main": self.model_main_rpm, "cheap": self.model_cheap_rpm, "embed": self.model_embed_rpm}[
            role
        ]

    def prices(self, role: Role) -> tuple[float | None, float | None]:
        """USD per million input and output tokens, or None when not configured."""
        return {
            "main": (self.model_main_price_in_per_mtok, self.model_main_price_out_per_mtok),
            "cheap": (self.model_cheap_price_in_per_mtok, self.model_cheap_price_out_per_mtok),
            "embed": (self.model_embed_price_in_per_mtok, None),
        }[role]


@lru_cache
def get_settings() -> Settings:
    return Settings()
