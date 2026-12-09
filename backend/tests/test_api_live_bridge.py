"""API integration tests for live Auth, Repositories, and Files bridge."""

import uuid

from fastapi.testclient import TestClient

from api.main import app
from core.postgres import get_pg_connection


def test_api_health_auth_and_repos():
    unique_email = f"tester_{uuid.uuid4().hex[:8]}@repomind.dev"
    try:
        with TestClient(app) as client:
            health = client.get("/api/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"

            # Register unique user and verify login against Supabase
            reg_res = client.post(
                "/api/auth/register",
                json={
                    "name": "Test Engineer",
                    "email": unique_email,
                    "password": "TestPassword123!",
                    "role": "Developer",
                    "githubHandle": "test-eng",
                },
            )
            assert reg_res.status_code == 200
            assert reg_res.json()["user"]["email"] == unique_email

            login_res = client.post(
                "/api/auth/login",
                json={"email": unique_email, "password": "TestPassword123!"},
            )
            assert login_res.status_code == 200
            login_data = login_res.json()
            assert login_data["user"]["email"] == unique_email
            assert login_data["accessToken"]

            # List repositories endpoint works even when empty
            repos_res = client.get("/api/repos")
            assert repos_res.status_code == 200
            repos = repos_res.json()
            assert isinstance(repos, list)

            if repos:
                first_repo = repos[0]
                files_res = client.get(f"/api/repos/{first_repo['id']}/files?limit=10")
                assert files_res.status_code == 200
                assert isinstance(files_res.json(), list)
    finally:
        # Leave Supabase clean of test user
        with get_pg_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE email = %s;", (unique_email,))
            conn.commit()
