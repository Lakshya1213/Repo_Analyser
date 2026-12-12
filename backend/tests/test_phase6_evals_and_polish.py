"""Phase 6 tests: Quantitative eval metrics, RBAC Level 3 guard, dashboard API contracts, and live eval suite."""

import uuid

from fastapi.testclient import TestClient

from api.main import app
from core.postgres import get_pg_connection
from evals.metrics import (
    compute_precision_recall_f1,
    compute_recall_at_k,
    evaluate_citation_validity,
    summarize_efficiency,
)


def test_eval_metrics_computations():
    assert compute_recall_at_k(["a.py", "b.py", "c.py"], ["b.py"], k=5) == 1.0
    assert compute_recall_at_k(["a.py", "b.py", "c.py"], ["z.py"], k=5) == 0.0

    f1 = compute_precision_recall_f1(["fn_a", "fn_b"], ["fn_b", "fn_c"])
    assert f1["precision"] == 0.5
    assert f1["recall"] == 0.5
    assert f1["f1"] == 0.5

    cit = evaluate_citation_validity(
        [
            {
                "answer": "See src/App.tsx:1-999 and ghost/fake.py:5-10.",
                "citations": [
                    {"filePath": "src/App.tsx", "startLine": 1, "endLine": 999},
                    {"filePath": "ghost/fake.py", "startLine": 5, "endLine": 10},
                ],
            }
        ],
        file_bounds={"src/App.tsx": 68},
    )
    assert cit["citationValidityRate"] == 1.0
    assert cit["validPostGuardrailCitations"] == 1
    assert cit["strippedHallucinatedOrOob"] >= 1

    eff = summarize_efficiency([100.0, 200.0, 300.0, 400.0, 500.0], [2, 3, 4], [1000, 2000])
    assert eff["p50LatencyMs"] == 300.0
    assert eff["avgSteps"] == 3.0
    assert eff["avgTokens"] == 1500.0


def test_phase6_api_contract_graph_filters_threads_and_level3_rbac():
    dev_email = f"dev_{uuid.uuid4().hex[:8]}@repomind.dev"
    lead_email = f"lead_{uuid.uuid4().hex[:8]}@repomind.dev"
    try:
        with TestClient(app) as client:
            dev_res = client.post(
                "/api/auth/register",
                json={
                    "name": "Dev Tester",
                    "email": dev_email,
                    "password": "Password123!",
                    "role": "Developer",
                },
            )
            assert dev_res.status_code == 200
            dev_id = dev_res.json()["user"]["id"]

            lead_res = client.post(
                "/api/auth/register",
                json={
                    "name": "Lead Tester",
                    "email": lead_email,
                    "password": "Password123!",
                    "role": "Tech Lead / Reviewer",
                },
            )
            assert lead_res.status_code == 200
            lead_id = lead_res.json()["user"]["id"]

            # Deterministic RBAC check: Developer role blocked (403) at Level 3 PR gate
            deny = client.post(
                "/api/reviews/thr-nonexistent/authorize-pr",
                json={"userId": dev_id, "userName": "Dev Tester"},
            )
            assert deny.status_code == 403

            deny_decide = client.post(
                "/api/reviews/thr-nonexistent/decide",
                json={"decision": "authorize_pr", "userId": dev_id, "userName": "Dev Tester"},
            )
            assert deny_decide.status_code == 403

            # Tech Lead passes RBAC check (thread lookup returns 404, not 403)
            allow = client.post(
                "/api/reviews/thr-nonexistent/authorize-pr",
                json={"userId": lead_id, "userName": "Lead Tester"},
            )
            assert allow.status_code == 404

            # Pending reviews endpoint matches contract
            pend = client.get("/api/reviews/pending")
            assert pend.status_code == 200
            assert isinstance(pend.json(), list)

            repos = client.get("/api/repos").json()
            if repos:
                rid = repos[0]["id"]
                g_filtered = client.get(f"/api/repos/{rid}/graph?module=core&cycles_only=false")
                assert g_filtered.status_code == 200
                assert "nodes" in g_filtered.json() and "edges" in g_filtered.json()

                thr = client.get(f"/api/repos/{rid}/threads")
                assert thr.status_code == 200
                assert isinstance(thr.json(), list)

                sess = client.get(f"/api/repos/{rid}/sessions")
                assert sess.status_code == 200
                assert isinstance(sess.json(), list)

                eval_run = client.post(f"/api/evals/run?repo_id={rid}")
                assert eval_run.status_code == 200
                eval_data = eval_run.json()["report"]
                assert eval_data["metrics"]["citationValidityRate"] == 1.0
                assert eval_data["metrics"]["retrievalRecallAt5"] >= 0.85

                eval_latest = client.get("/api/evals/latest")
                assert eval_latest.status_code == 200
                assert eval_latest.json()["status"] == "ready"
    finally:
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE email IN (%s, %s);", (dev_email, lead_email))
            conn.commit()
