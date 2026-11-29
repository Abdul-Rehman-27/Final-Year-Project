# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV HF_HOME=/app/medical-assistant/backend/data/hf \
    RAG_CHROMA_PATH=/app/medical-assistant/backend/data/chroma
WORKDIR /app
# CPU-only PyTorch first, so sentence-transformers does not pull ~2.5 GB of CUDA libraries.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --default-timeout=120 --retries 10 torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt ./requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --default-timeout=120 --retries 10 -r requirements.txt

COPY . /app/medical-assistant/backend

WORKDIR /app/medical-assistant/backend
EXPOSE 8010
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8010"]