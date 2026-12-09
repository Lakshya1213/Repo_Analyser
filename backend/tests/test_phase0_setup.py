"""Phase 0 verification tests: package layout, secret hygiene, Supabase 9-table schema, and MongoDB Atlas."""

import pytest

from core.config import get_settings
from core.mongo import COLLECTION_INDEXES, check_mongo_health, close_mongo_client
from core.postgres import check_postgres_health, close_pg_pool


@pytest.fixture(scope="session", autouse=True)
def cleanup_db_clients():
    yield
    close_pg_pool()
    close_mongo_client()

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


def test_package_imports():
    import agent
    import api
    import core
    import evals
    import hitl_sandbox
    import ingestion
    import parser_graph
    import retrieval
    import workers

    assert all(
        m is not None
        for m in [agent, api, core, evals, hitl_sandbox, ingestion, parser_graph, retrieval, workers]
    )


def test_settings_secret_hygiene():
    settings = get_settings()
    rendered = repr(settings)
    assert settings.database_url.get_secret_value() not in rendered
    assert settings.mongodb_uri.get_secret_value() not in rendered
    assert settings.mongodb_db_name == "repomind"


def test_supabase_schema_and_extensions():
    pg = check_postgres_health()
    assert "pg_trgm" in pg["extensions"]
    assert "pgcrypto" in pg["extensions"]
    assert EXPECTED_TABLES.issubset(set(pg["tables"]))


def test_mongodb_atlas_collections():
    mongo = check_mongo_health()
    assert mongo["database"] == "repomind"
    assert set(COLLECTION_INDEXES.keys()).issubset(set(mongo["collections"]))
