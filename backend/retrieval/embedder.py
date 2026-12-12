"""Persistent offline-cached BGE embedder.

Downloads the embedding model weights ONCE into `MODEL_CACHE_DIR` (`backend/data/models/`),
then loads strictly with `local_files_only=True` on every subsequent run or server restart
so no HuggingFace network checks or re-downloads occur.
"""

import os
from pathlib import Path
import threading
from typing import Iterable, Optional

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from fastembed import TextEmbedding
import numpy as np

from core.config import get_settings

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

_LOCK = threading.Lock()
_CACHED_MODEL: Optional[TextEmbedding] = None
_CACHED_KEY: Optional[tuple[str, str]] = None


def _model_slug(model_name: str) -> str:
    return model_name.replace("/", "__").replace(":", "_")


def _marker_path(cache_dir: Path, model_name: str) -> Path:
    return cache_dir / f".ready_{_model_slug(model_name)}"


def is_model_cached_locally(
    model_name: Optional[str] = None,
    cache_dir: Optional[Path] = None,
) -> bool:
    """Return True when the model weights and completion marker already exist on disk."""
    settings = get_settings()
    name = model_name or settings.embedding_model_name
    cdir = cache_dir or settings.resolved_model_cache_dir()
    if not _marker_path(cdir, name).is_file():
        return False
    return any(cdir.rglob("*.onnx"))


def get_embedder(
    model_name: Optional[str] = None,
    cache_dir: Optional[Path] = None,
) -> TextEmbedding:
    """Return a singleton TextEmbedding loaded from disk cache once downloaded."""
    global _CACHED_MODEL, _CACHED_KEY

    settings = get_settings()
    name = model_name or settings.embedding_model_name
    cdir = cache_dir or settings.resolved_model_cache_dir()
    key = (name, str(cdir))

    with _LOCK:
        if _CACHED_MODEL is not None and _CACHED_KEY == key:
            return _CACHED_MODEL

        cdir.mkdir(parents=True, exist_ok=True)
        marker = _marker_path(cdir, name)

        # If already cached on disk, enforce HF_HUB_OFFLINE so zero network checks happen
        if marker.is_file() and any(cdir.rglob("*.onnx")):
            os.environ["HF_HUB_OFFLINE"] = "1"

        # Always try pure offline load first so restarts never hit HuggingFace
        try:
            model = TextEmbedding(
                model_name=name,
                cache_dir=str(cdir),
                threads=1,
                local_files_only=True,
            )
            if not marker.exists() and any(cdir.rglob("*.onnx")):
                marker.write_text("cached\n", encoding="utf-8")
        except Exception:
            os.environ.pop("HF_HUB_OFFLINE", None)
            # First-time download into persistent local cache_dir
            model = TextEmbedding(
                model_name=name,
                cache_dir=str(cdir),
                threads=1,
                local_files_only=False,
            )
            marker.write_text("cached\n", encoding="utf-8")
            os.environ["HF_HUB_OFFLINE"] = "1"

        _CACHED_MODEL = model
        _CACHED_KEY = key
        return model


def _l2_normalize(vectors: np.ndarray) -> np.ndarray:
    if vectors.size == 0:
        return vectors.astype(np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    return (vectors / norms).astype(np.float32)


def embed_documents(texts: Iterable[str]) -> np.ndarray:
    """Embed code chunks into L2-normalized float32 vectors."""
    items = list(texts)
    if not items:
        return np.empty((0, 0), dtype=np.float32)
    model = get_embedder()
    raw = np.array(list(model.embed(items, batch_size=16)), dtype=np.float32)
    return _l2_normalize(raw)


def embed_query(query: str) -> np.ndarray:
    """Embed a user search query using the BGE retrieval instruction prefix."""
    model = get_embedder()
    prefixed = f"{BGE_QUERY_PREFIX}{query.strip()}"
    raw = np.array(list(model.embed([prefixed])), dtype=np.float32)
    return _l2_normalize(raw)
