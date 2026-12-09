"""Authentication helpers backed by Supabase PostgreSQL `users` table."""

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Optional

from core.config import get_settings
from core.postgres import get_pg_connection

VALID_ROLES = {"Developer", "Tech Lead / Reviewer", "Admin"}


def _initials_from(name: str) -> str:
    parts = [p for p in name.strip().split() if p]
    initials = "".join(p[0].upper() for p in parts[:2])
    return initials or "RM"


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a random 16-byte salt."""
    salt = os.urandom(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return f"{base64.b64encode(salt).decode('ascii')}${base64.b64encode(derived).decode('ascii')}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt salt$hash string."""
    try:
        salt_b64, hash_b64 = stored_hash.split("$", 1)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
    except Exception:
        return False
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return hmac.compare_digest(actual, expected)


def _signing_key() -> bytes:
    settings = get_settings()
    raw = settings.database_url.get_secret_value()
    return hashlib.sha256(f"repomind-auth:{raw}".encode("utf-8")).digest()


def issue_access_token(user_id: str, email: str, role: str) -> str:
    """Create a compact HMAC-SHA256 signed bearer token."""
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=")
    payload_bytes = json.dumps(
        {"sub": user_id, "email": email, "role": role, "iat": int(time.time())},
        separators=(",", ":"),
    ).encode("utf-8")
    payload = base64.urlsafe_b64encode(payload_bytes).rstrip(b"=")
    signing_input = header + b"." + payload
    sig = hmac.new(_signing_key(), signing_input, hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=")
    return f"{signing_input.decode('ascii')}.{sig_b64.decode('ascii')}"


def _format_user_row(row: dict) -> dict:
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "email": row["email"],
        "githubHandle": row.get("github_handle") or undefined_to_none(None),
        "role": row["role"],
        "avatarInitials": row["avatar_initials"],
        "provider": row["provider"],
    }


def undefined_to_none(val: Optional[str]) -> Optional[str]:
    return val if val else None


def ensure_demo_user() -> None:
    """Seed the demo reviewer account idempotently in Supabase."""
    demo_email = "alex@repomind.dev"
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE LOWER(email) = LOWER(%s);", (demo_email,))
            if cur.fetchone():
                return
            cur.execute(
                """
                INSERT INTO users (name, email, github_handle, role, avatar_initials, provider, password_hash)
                VALUES (%s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    "Alex Rivera",
                    demo_email,
                    "arivera-dev",
                    "Tech Lead / Reviewer",
                    "AR",
                    "email",
                    hash_password("Password123!"),
                ),
            )
        conn.commit()


def register_user(
    name: str,
    email: str,
    password: str,
    role: str = "Developer",
    github_handle: Optional[str] = None,
) -> dict:
    """Create a new user in Supabase PostgreSQL and return an AuthSession payload."""
    clean_name = name.strip()
    clean_email = email.strip().lower()
    if not clean_name or not clean_email or len(password) < 6:
        raise ValueError("Name, valid email, and password (min 6 chars) are required.")
    clean_role = role if role in VALID_ROLES else "Developer"
    clean_handle = github_handle.strip() if github_handle and github_handle.strip() else None

    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE LOWER(email) = LOWER(%s);", (clean_email,))
            if cur.fetchone():
                raise FileExistsError("An account with this email already exists.")
            cur.execute(
                """
                INSERT INTO users (name, email, github_handle, role, avatar_initials, provider, password_hash)
                VALUES (%s, %s, %s, %s, %s, 'email', %s)
                RETURNING id, name, email, github_handle, role, avatar_initials, provider;
                """,
                (
                    clean_name,
                    clean_email,
                    clean_handle,
                    clean_role,
                    _initials_from(clean_name),
                    hash_password(password),
                ),
            )
            row = cur.fetchone()
        conn.commit()

    user = {
        "id": str(row["id"]),
        "name": row["name"],
        "email": row["email"],
        "githubHandle": row["github_handle"],
        "role": row["role"],
        "avatarInitials": row["avatar_initials"],
        "provider": row["provider"],
    }
    return {
        "user": user,
        "accessToken": issue_access_token(user["id"], user["email"], user["role"]),
    }


def authenticate_user(email: str, password: str) -> dict:
    """Verify email/password against Supabase `users` and return AuthSession payload."""
    clean_email = email.strip().lower()
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, email, github_handle, role, avatar_initials, provider, password_hash
                FROM users
                WHERE LOWER(email) = LOWER(%s);
                """,
                (clean_email,),
            )
            row = cur.fetchone()

    if not row or not verify_password(password, row["password_hash"]):
        raise PermissionError("Invalid email or password.")

    user = {
        "id": str(row["id"]),
        "name": row["name"],
        "email": row["email"],
        "githubHandle": row["github_handle"],
        "role": row["role"],
        "avatarInitials": row["avatar_initials"],
        "provider": row["provider"],
    }
    return {
        "user": user,
        "accessToken": issue_access_token(user["id"], user["email"], user["role"]),
    }
