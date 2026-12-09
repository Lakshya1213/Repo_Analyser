"""MongoDB Atlas client and collection/index bootstrapper.

MongoDB Atlas stores heavy, variable-schema documents alongside Supabase's
relational core:
  - ast_documents: raw Tree-sitter AST payloads & full chunk text
  - graph_snapshots: serialized NetworkX dependency graphs per commit SHA
  - agent_traces: full LangGraph step-by-step reasoning and evidence_ledger logs
  - sandbox_artifacts: full unified diffs and pytest/ruff output logs
"""

from typing import Optional

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database

from core.config import get_settings

_client: Optional[MongoClient] = None

COLLECTION_INDEXES = {
    "ast_documents": [
        ([("repo_id", ASCENDING), ("commit_sha", ASCENDING), ("file_id", ASCENDING)], {"unique": True}),
    ],
    "graph_snapshots": [
        ([("repo_id", ASCENDING), ("commit_sha", ASCENDING)], {"unique": True}),
    ],
    "agent_traces": [
        ([("thread_id", ASCENDING), ("step_number", ASCENDING)], {"unique": True}),
        ([("repo_id", ASCENDING), ("created_at", DESCENDING)], {}),
    ],
    "sandbox_artifacts": [
        ([("thread_id", ASCENDING), ("gate_level", ASCENDING), ("created_at", DESCENDING)], {}),
    ],
}


def get_mongo_client() -> MongoClient:
    """Return a lazily initialized PyMongo client."""
    global _client
    if _client is None:
        settings = get_settings()
        _client = MongoClient(
            settings.mongodb_uri.get_secret_value(),
            serverSelectionTimeoutMS=8000,
        )
    return _client


def get_mongo_db() -> Database:
    """Return the configured MongoDB Atlas database."""
    settings = get_settings()
    return get_mongo_client()[settings.mongodb_db_name]


def ensure_mongo_collections_and_indexes() -> list[str]:
    """Create collections (if missing) and apply required indexes idempotently."""
    db = get_mongo_db()
    existing = set(db.list_collection_names())
    for name, index_specs in COLLECTION_INDEXES.items():
        if name not in existing:
            db.create_collection(name)
        collection = db[name]
        for keys, options in index_specs:
            collection.create_index(keys, **options)
    return sorted(db.list_collection_names())


def check_mongo_health() -> dict:
    """Ping MongoDB Atlas and return active database & collection names."""
    client = get_mongo_client()
    client.admin.command("ping")
    db = get_mongo_db()
    return {
        "database": db.name,
        "collections": sorted(db.list_collection_names()),
    }


def close_mongo_client() -> None:
    """Close the global MongoDB client."""
    global _client
    if _client is not None:
        _client.close()
        _client = None
