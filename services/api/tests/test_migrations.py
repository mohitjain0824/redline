"""Alembic migrations against a real Postgres.

Runs when TEST_DATABASE_URL is set (CI sets it, plus REQUIRE_PG=1 so it can never silently skip).
Each run works in a throwaway schema (the pg_url fixture), so it never touches data in the database.
"""

import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app import audit
from app.db.models import Base

API_DIR = Path(__file__).resolve().parents[1]


def _config(url: str) -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


def test_upgrade_matches_models_and_downgrades(pg_url: str) -> None:
    cfg = _config(pg_url)
    command.upgrade(cfg, "head")

    engine = create_engine(pg_url)
    try:
        with engine.connect() as conn:
            assert {
                "contracts",
                "documents",
                "clauses",
                "reviews",
                "findings",
                "redlines",
                "jobs",
                "events",
            } <= set(inspect(conn).get_table_names())
            diff = compare_metadata(
                MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata
            )
            assert diff == [], f"models and migrations differ: {diff}"

        command.downgrade(cfg, "base")
        with engine.connect() as conn:
            assert set(inspect(conn).get_table_names()) <= {"alembic_version"}
    finally:
        engine.dispose()


def test_the_audit_log_refuses_updates_and_deletes(pg_url: str) -> None:
    command.upgrade(_config(pg_url), "head")
    engine = create_engine(pg_url)
    try:
        with sessionmaker(engine)() as session:
            audit.record(
                session,
                "review.requested",
                actor="a",
                role="analyst",
                target_type="review",
                target_id=uuid.uuid4(),
            )
            session.commit()
        for statement in ("UPDATE audit_log SET actor = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
            with pytest.raises(DBAPIError, match="append-only"), engine.begin() as conn:
                conn.execute(text(statement))
    finally:
        engine.dispose()
