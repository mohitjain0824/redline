"""The LangGraph checkpointer: Postgres in the worker, with an explicit list of types it may load.

Checkpoints are data from a database, so deserialisation is restricted to the dataclasses the graph
actually keeps in state (anything else is refused, not imported).
"""

from collections.abc import Iterator
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from sqlalchemy.engine import make_url

from app.agents.compliance import ClauseInput, Finding
from app.agents.redline import RedlineResult
from app.llm.client import CallStats
from app.rag.retriever import RetrievedRule

STATE_TYPES = (ClauseInput, Finding, RedlineResult, RetrievedRule, CallStats)


def make_serde() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=STATE_TYPES)


def connection_url(database_url: str) -> str:
    """The SQLAlchemy URL as a libpq one (psycopg does not know the +psycopg suffix)."""
    url = make_url(database_url).set(drivername="postgresql")
    return url.render_as_string(hide_password=False)


@contextmanager
def postgres_checkpointer(database_url: str, *, max_size: int = 10) -> Iterator[PostgresSaver]:
    with ConnectionPool(
        connection_url(database_url),
        min_size=1,
        max_size=max_size,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
    ) as pool:
        saver = PostgresSaver(pool, serde=make_serde())
        saver.setup()  # creates or upgrades LangGraph's own checkpoint tables
        yield saver
