"""PostgreSQL (Supabase) connection pool and helper utilities."""

from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from core.config import get_settings

_pool: ConnectionPool | None = None


def get_pg_pool() -> ConnectionPool:
    """Return a lazily initialized psycopg3 ConnectionPool."""
    global _pool
    if _pool is None:
        settings = get_settings()
        _pool = ConnectionPool(
            conninfo=settings.database_url.get_secret_value(),
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row},
            open=True,
        )
    return _pool


@contextmanager
def get_pg_connection() -> Iterator[psycopg.Connection]:
    """Yield a pooled PostgreSQL connection."""
    pool = get_pg_pool()
    with pool.connection() as conn:
        yield conn


def check_postgres_health() -> dict:
    """Verify Supabase PostgreSQL connectivity, version, and extensions."""
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT version() AS version, current_database() AS db;")
            info = cur.fetchone()
            cur.execute(
                """
                SELECT extname
                FROM pg_extension
                WHERE extname IN ('pg_trgm', 'pgcrypto')
                ORDER BY extname;
                """
            )
            extensions = [row["extname"] for row in cur.fetchall()]
            cur.execute(
                """
                SELECT tablename
                FROM pg_tables
                WHERE schemaname = 'public'
                ORDER BY tablename;
                """
            )
            tables = [row["tablename"] for row in cur.fetchall()]
    return {
        "database": info["db"],
        "version": info["version"].split(",")[0],
        "extensions": extensions,
        "tables": tables,
    }


def close_pg_pool() -> None:
    """Close the global PostgreSQL connection pool."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
