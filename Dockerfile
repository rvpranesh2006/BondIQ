# Stage 1: Build pinned React + TypeScript frontend
FROM node:24-slim AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: Pinned Python 3.12 runtime serving FastAPI + compiled SPA
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BONDIQ_ENV=production \
    BONDIQ_DATABASE_PATH=/app/data_store/bondiq.db \
    BONDIQ_SEED_DEMO_ON_STARTUP=true \
    BONDIQ_FRONTEND_DIST_DIR=/app/frontend/dist

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml ./
COPY backend/ ./backend/
COPY src/ ./src/
COPY data/ ./data/
COPY benchmarks/ ./benchmarks/
COPY scripts/ ./scripts/
COPY tests/ ./tests/
COPY docs/ ./docs/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN mkdir -p /app/data_store

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')" || exit 1

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
