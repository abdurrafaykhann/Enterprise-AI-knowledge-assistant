# Single-container build: the API serves the built frontend. Used for free hosting (Hugging Face
# Spaces "Docker" SDK, port 7860) and anywhere you want ONE container. Build from the repo root:
#   docker build -t atlas .
# Local multi-container setup is `docker compose --profile app up` (backend/Dockerfile + nginx).

FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv
RUN useradd --create-home --uid 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/app/.venv/bin:$PATH \
    UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 \
    FASTEMBED_CACHE_PATH=/home/user/models \
    STORAGE_PATH=/home/user/data \
    SERVE_FRONTEND=true FRONTEND_DIR=/home/user/app/static \
    EMBEDDED_WORKER=true PORT=7860
WORKDIR /home/user/app
COPY --chown=user backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY --chown=user backend/ ./
RUN chmod +x docker-entrypoint.sh
COPY --from=web --chown=user /web/dist ./static
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=5 \
  CMD python -c "import urllib.request as u; u.urlopen('http://localhost:7860/api/health')"
ENTRYPOINT ["./docker-entrypoint.sh"]
