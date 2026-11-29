# syntax=docker/dockerfile:1
# Build context: repository root.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# RAG: the embedding model (Hugging Face cache) and the ChromaDB index both live under .../backend/data,
# which docker-compose mounts as the "rag_data" volume so they survive rebuilds.
ENV HF_HOME=/app/medical-assistant/backend/data/hf \
    RAG_CHROMA_PATH=/app/medical-assistant/backend/data/chroma
WORKDIR /app

# CPU-only PyTorch first, so sentence-transformers does not pull ~2.5 GB of CUDA libraries.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --default-timeout=120 --retries 10 torch --index-url https://download.pytorch.org/whl/cpu

COPY backend/requirements.txt /tmp/requirements-project.txt
COPY medical-assistant/backend/requirements.txt /tmp/requirements-assistant.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --default-timeout=120 --retries 10 \
    -r /tmp/requirements-project.txt -r /tmp/requirements-assistant.txt

# Layout matters: the Medical Assistant locates its settings relative to /app.
COPY backend /app/backend
COPY medical-assistant/backend /app/medical-assistant/backend
COPY docker/api/ensure_databases.py docker/api/entrypoint.sh /app/docker/
RUN chmod +x /app/docker/entrypoint.sh

EXPOSE 8000 8010
CMD ["/app/docker/entrypoint.sh"]
