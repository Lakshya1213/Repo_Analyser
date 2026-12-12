FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WORKSPACE_STORAGE_DIR=/app/data/workspaces \
    FAISS_INDEX_DIR=/app/data/faiss \
    MODEL_CACHE_DIR=/app/data/models

WORKDIR /app

# git is required for shallow cloning and isolated git worktree sandboxes
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

RUN mkdir -p /app/data/workspaces /app/data/faiss /app/data/models && \
    python -c "from pathlib import Path; from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/app/data/models', threads=1); Path('/app/data/models/.ready_BAAI__bge-small-en-v1.5').write_text('cached\n', encoding='utf-8')"

EXPOSE 8000

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
