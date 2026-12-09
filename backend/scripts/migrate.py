"""Idempotent Phase 0 migration runner for Supabase (PostgreSQL) and MongoDB Atlas."""

from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.mongo import close_mongo_client, ensure_mongo_collections_and_indexes  # noqa: E402
from core.postgres import close_pg_pool, get_pg_connection  # noqa: E402

MIGRATIONS_DIR = BACKEND_DIR / "migrations"


def apply_postgres_migrations() -> list[str]:
    """Apply all unapplied .sql files in backend/migrations/ in sorted order."""
    applied_now: list[str] = []
    sql_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute("SELECT version FROM schema_migrations;")
            already_applied = {row["version"] for row in cur.fetchall()}

            for sql_file in sql_files:
                version = sql_file.stem
                if version in already_applied:
                    continue
                sql_text = sql_file.read_text(encoding="utf-8")
                cur.execute(sql_text)
                cur.execute(
                    "INSERT INTO schema_migrations (version) VALUES (%s);",
                    (version,),
                )
                applied_now.append(version)
        conn.commit()
    return applied_now


def main() -> None:
    try:
        applied = apply_postgres_migrations()
        print(f"PostgreSQL migrations applied: {applied or 'up to date'}")
        collections = ensure_mongo_collections_and_indexes()
        print(f"MongoDB collections ready: {collections}")
    finally:
        close_pg_pool()
        close_mongo_client()


if __name__ == "__main__":
    main()
