FROM python:3.12-slim AS api
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends build-essential curl git && rm -rf /var/lib/apt/lists/*
# Docker CLI only (no daemon): proof-of-done starts sandbox containers through the host's Docker socket.
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker
COPY apps/api/requirements.txt /app/apps/api/requirements.txt
RUN pip install --no-cache-dir -r /app/apps/api/requirements.txt
# A browser for look_at_page: Saker Code looks at public pages and at the app it runs on the cloud computer.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN python -m playwright install --with-deps chromium
COPY apps/api /app/apps/api
COPY apps/worker /app/apps/worker
COPY apps/cli /app/apps/cli
COPY data /app/data
ENV PYTHONPATH=/app/apps/api
ENV PORT=8000
EXPOSE 8000
# Default: API. Override on Railway worker service: python apps/worker/worker.py
CMD ["sh", "-c", "alembic -c apps/api/alembic.ini upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]

# Optional static web stage (build elsewhere or multi-service):
# FROM node:20-slim AS web
# WORKDIR /web
# COPY apps/web/package*.json ./
# RUN npm ci
# COPY apps/web ./
# RUN npm run build
