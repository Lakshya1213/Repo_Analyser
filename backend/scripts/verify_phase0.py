"""Phase 0 verification script: checks settings, Supabase schema, and MongoDB Atlas."""

from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.config import get_settings  # noqa: E402
from core.mongo import check_mongo_health, close_mongo_client  # noqa: E402
from core.postgres import check_postgres_health, close_pg_pool  # noqa: E402

EXPECTED_TABLES = {
    "repositories",
    "indexing_jobs",
    "source_files",
    "code_symbols",
    "dependency_edges",
    "code_chunks",
    "investigation_threads",
    "review_requests",
    "audit_logs",
}


def main() -> None:
    settings = get_settings()
    settings.resolved_workspace_dir().mkdir(parents=True, exist_ok=True)
    settings.resolved_faiss_dir().mkdir(parents=True, exist_ok=True)

    pg = check_postgres_health()
    missing_tables = sorted(EXPECTED_TABLES - set(pg["tables"]))
    if missing_tables:
        raise RuntimeError(f"Missing Supabase tables: {missing_tables}")
    if "pg_trgm" not in pg["extensions"]:
        raise RuntimeError("Missing required PostgreSQL extension: pg_trgm")

    mongo = check_mongo_health()
    print("Supabase PostgreSQL OK:", pg)
    print("MongoDB Atlas OK:", mongo)

    close_pg_pool()
    close_mongo_client()


if __name__ == "__main__":
    main()
