FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CODERA_HOSTED_MODE=true \
    CODERA_ALLOWED_ORIGINS=* \
    CODERA_MAX_ARCHIVE_MB=15 \
    CODERA_MAX_CONCURRENT_REVIEWS=3 \
    DEBUG=false \
    PORT=7860 \
    CHROMA_PERSIST_DIR=/tmp/chroma \
    FEEDBACK_LOG_PATH=/tmp/feedback/preferences.jsonl \
    ANONYMIZED_TELEMETRY=false \
    HF_HOME=/tmp/hf

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend backend

WORKDIR /app/backend

EXPOSE 7860

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-7860}"]
