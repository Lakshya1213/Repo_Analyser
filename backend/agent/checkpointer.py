"""Supabase PostgreSQL LangGraph checkpointer (`PostgresSaver`) helper."""

from contextlib import contextmanager
import threading
from typing import Iterator

from langgraph.checkpoint.postgres import PostgresSaver
import psycopg
from psycopg.rows import dict_row

from core.config import get_settings

_SETUP_LOCK = threading.Lock()
_SETUP_DONE = False


def ensure_checkpointer_tables() -> None:
    """Idempotently initialize LangGraph checkpoint tables in Supabase PostgreSQL."""
    global _SETUP_DONE
    if _SETUP_DONE:
        return
    with _SETUP_LOCK:
        if _SETUP_DONE:
            return
        settings = get_settings()
        dsn = settings.database_url.get_secret_value()
        with psycopg.Connection.connect(
            dsn,
            autocommit=True,
            prepare_threshold=0,
            row_factory=dict_row,
        ) as conn:
            saver = PostgresSaver(conn)
            saver.setup()
        _SETUP_DONE = True


@contextmanager
def get_postgres_checkpointer() -> Iterator[PostgresSaver]:
    """Yield a PostgresSaver bound to a fresh Supabase connection (prepare_threshold=0)."""
    ensure_checkpointer_tables()
    settings = get_settings()
    dsn = settings.database_url.get_secret_value()
    with psycopg.Connection.connect(
        dsn,
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
    ) as conn:
        yield PostgresSaver(conn)
