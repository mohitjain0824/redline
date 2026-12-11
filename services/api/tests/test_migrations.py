"""Alembic migrations against a real Postgres.

Runs when TEST_DATABASE_URL is set (CI sets it, plus REQUIRE_PG=1 so it can never silently skip).
Each run works in a throwaway schema, so it never touches data in the target database.
"""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app.db.models import Base

API_DIR = Path(__file__).resolve().parents[1]
URL = os.environ.get("TEST_DATABASE_URL", "")

if not URL:
    if os.environ.get("REQUIRE_PG") == "1":
        raise RuntimeError("REQUIRE_PG=1 but TEST_DATABASE_URL is not set")
    pytest.skip("TEST_DATABASE_URL not set", allow_module_level=True)


@pytest.fixture
def schema_url():
    schema = f"mig_{uuid.uuid4().hex[:10]}"
    admin = create_engine(URL)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    sep = "&" if "?" in URL else "?"
    try:
        yield f"{URL}{sep}options=-csearch_path%3D{schema}"
    finally:
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def _config(url: str) -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


def test_upgrade_matches_models_and_downgrades(schema_url: str) -> None:
    cfg = _config(schema_url)
    command.upgrade(cfg, "head")

    engine = create_engine(schema_url)
    try:
        with engine.connect() as conn:
            assert {"contracts", "documents", "clauses", "reviews", "findings", "redlines"} <= set(
                inspect(conn).get_table_names()
            )
            diff = compare_metadata(
                MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata
            )
            assert diff == [], f"models and migrations differ: {diff}"

        command.downgrade(cfg, "base")
        with engine.connect() as conn:
            assert set(inspect(conn).get_table_names()) <= {"alembic_version"}
    finally:
        engine.dispose()
