"""Validated environment configuration for RepoMind.

Loads settings from the repository root `.env` file and enforces secret
hygiene via Pydantic SecretStr so raw credentials are never leaked in logs.
"""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent if BACKEND_ROOT.parent != Path("/") else BACKEND_ROOT
ENV_FILE_PATH = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Application settings validated at startup."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Supabase / PostgreSQL 16
    database_url: SecretStr = Field(..., alias="DATABASE_URL")
    supabase_url: Optional[str] = Field(default=None, alias="SUPABASE_URL")
    supabase_anon_key: Optional[SecretStr] = Field(default=None, alias="SUPABASE_ANON_KEY")
    supabase_service_role_key: Optional[SecretStr] = Field(
        default=None, alias="SUPABASE_SERVICE_ROLE_KEY"
    )

    # MongoDB Atlas
    mongodb_uri: SecretStr = Field(..., alias="MONGODB_URI")
    mongodb_db_name: str = Field(default="repomind", alias="MONGODB_DB_NAME")

    # Local storage paths (relative to repo root unless absolute)
    workspace_storage_dir: Path = Field(
        default=Path("backend/data/repos"), alias="WORKSPACE_STORAGE_DIR"
    )
    faiss_index_dir: Path = Field(
        default=Path("backend/data/faiss"), alias="FAISS_INDEX_DIR"
    )
    model_cache_dir: Path = Field(
        default=Path("backend/data/models"), alias="MODEL_CACHE_DIR"
    )
    embedding_model_name: str = Field(
        default="BAAI/bge-small-en-v1.5", alias="EMBEDDING_MODEL_NAME"
    )

    # Phase 1+ / Phase 4+ optional secrets
    github_token: Optional[SecretStr] = Field(default=None, alias="GITHUB_TOKEN")
    llm_provider: str = Field(default="groq", alias="LLM_PROVIDER")
    llm_api_key: Optional[SecretStr] = Field(default=None, alias="LLM_API_KEY")
    llm_model: str = Field(default="openai/gpt-oss-120b", alias="LLM_MODEL")
    llm_base_url: str = Field(default="https://api.groq.com/openai/v1", alias="LLM_BASE_URL")
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
        alias="CORS_ORIGINS",
    )

    @field_validator("database_url")
    @classmethod
    def validate_postgres_uri(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not (raw.startswith("postgresql://") or raw.startswith("postgres://")):
            raise ValueError("DATABASE_URL must start with postgresql:// or postgres://")
        if ":6543/" in raw:
            raise ValueError(
                "DATABASE_URL uses port 6543 (Transaction pooler). "
                "Use Session pooler or Direct connection on port 5432 for LangGraph PostgresSaver."
            )
        return value

    @field_validator("mongodb_uri")
    @classmethod
    def validate_mongodb_uri(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not (raw.startswith("mongodb://") or raw.startswith("mongodb+srv://")):
            raise ValueError("MONGODB_URI must start with mongodb:// or mongodb+srv://")
        return value

    def resolved_workspace_dir(self) -> Path:
        """Return absolute path for cloned repository snapshots."""
        path = self.workspace_storage_dir
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()

    def resolved_faiss_dir(self) -> Path:
        """Return absolute path for persisted FAISS indexes."""
        path = self.faiss_index_dir
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()

    def resolved_model_cache_dir(self) -> Path:
        """Return absolute path for persistent offline embedding model cache."""
        path = self.model_cache_dir
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()

    def resolved_cors_origins(self) -> list[str]:
        """Return normalized allowed CORS origins from CORS_ORIGINS env var."""
        origins = [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated Settings instance."""
    return Settings()
