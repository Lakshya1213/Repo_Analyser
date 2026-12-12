"""Clean all stored repository, symbol, graph, user, and snapshot data for a fresh start."""

from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.config import get_settings  # noqa: E402
from core.mongo import close_mongo_client, get_mongo_db  # noqa: E402
from core.postgres import close_pg_pool, get_pg_connection  # noqa: E402
from ingestion.cloner import _safe_rmtree  # noqa: E402

PG_TABLES_TO_TRUNCATE = [
    "audit_logs",
    "review_requests",
    "investigation_threads",
    "code_chunks",
    "dependency_edges",
    "code_symbols",
    "source_files",
    "indexing_jobs",
    "repositories",
    "users",
]

MONGO_COLLECTIONS = [
    "ast_documents",
    "graph_snapshots",
    "agent_traces",
    "sandbox_artifacts",
    "eval_reports",
]

OPTIONAL_PG_CHECKPOINT_TABLES = [
    "checkpoint_writes",
    "checkpoint_blobs",
    "checkpoints",
]


def reset_all_data() -> dict:
    """Wipe all Supabase data rows, MongoDB documents, and local cloned snapshots."""
    settings = get_settings()

    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            before_pg = {}
            for tbl in PG_TABLES_TO_TRUNCATE:
                cur.execute(f"SELECT COUNT(*) AS cnt FROM {tbl};")
                before_pg[tbl] = int(cur.fetchone()["cnt"])

            tables_sql = ", ".join(PG_TABLES_TO_TRUNCATE)
            cur.execute(f"TRUNCATE TABLE {tables_sql} RESTART IDENTITY CASCADE;")

            for cp_tbl in OPTIONAL_PG_CHECKPOINT_TABLES:
                cur.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.tables
                        WHERE table_schema = 'public' AND table_name = %s
                    ) AS exists_flag;
                    """,
                    (cp_tbl,),
                )
                if cur.fetchone()["exists_flag"]:
                    cur.execute(f"SELECT COUNT(*) AS cnt FROM {cp_tbl};")
                    before_pg[cp_tbl] = int(cur.fetchone()["cnt"])
                    cur.execute(f"TRUNCATE TABLE {cp_tbl} RESTART IDENTITY CASCADE;")
                    after_pg_cp = 0
                    cur.execute(f"SELECT COUNT(*) AS cnt FROM {cp_tbl};")
                    after_pg_cp = int(cur.fetchone()["cnt"])
                else:
                    before_pg[cp_tbl] = 0
                    after_pg_cp = 0
                before_pg.setdefault(cp_tbl, 0)
                # include checkpoint tables in after_pg too

            after_pg = {}
            for tbl in PG_TABLES_TO_TRUNCATE:
                cur.execute(f"SELECT COUNT(*) AS cnt FROM {tbl};")
                after_pg[tbl] = int(cur.fetchone()["cnt"])
            for cp_tbl in OPTIONAL_PG_CHECKPOINT_TABLES:
                cur.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.tables
                        WHERE table_schema = 'public' AND table_name = %s
                    ) AS exists_flag;
                    """,
                    (cp_tbl,),
                )
                if cur.fetchone()["exists_flag"]:
                    cur.execute(f"SELECT COUNT(*) AS cnt FROM {cp_tbl};")
                    after_pg[cp_tbl] = int(cur.fetchone()["cnt"])
        conn.commit()

    before_mongo = {}
    after_mongo = {}
    try:
        db = get_mongo_db()
        for col in MONGO_COLLECTIONS:
            before_mongo[col] = db[col].count_documents({})
            db[col].delete_many({})
            after_mongo[col] = db[col].count_documents({})
    except Exception as exc:
        before_mongo = {"status": f"unavailable ({type(exc).__name__})"}
        after_mongo = {"status": "skipped (update Atlas IP whitelist to clear remotely)"}

    removed_dirs = 0
    data_parent = settings.resolved_workspace_dir().parent
    for target_dir in [
        settings.resolved_workspace_dir(),
        settings.resolved_faiss_dir(),
        data_parent / "sandboxes",
        data_parent / "evals",
    ]:
        if target_dir.exists():
            for child in list(target_dir.iterdir()):
                if child.is_dir():
                    _safe_rmtree(child)
                else:
                    child.unlink(missing_ok=True)
                removed_dirs += 1

    return {
        "postgres_before": before_pg,
        "postgres_after": after_pg,
        "mongo_before": before_mongo,
        "mongo_after": after_mongo,
        "local_items_removed": removed_dirs,
    }


def main() -> None:
    try:
        summary = reset_all_data()
        print("PostgreSQL before :", summary["postgres_before"])
        print("PostgreSQL after  :", summary["postgres_after"])
        print("MongoDB before    :", summary["mongo_before"])
        print("MongoDB after     :", summary["mongo_after"])
        print("Local items wiped :", summary["local_items_removed"])
    finally:
        close_pg_pool()
        close_mongo_client()


if __name__ == "__main__":
    main()
