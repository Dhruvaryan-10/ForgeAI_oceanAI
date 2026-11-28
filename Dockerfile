# ForgeAI: one container, one URL. Stage 1 builds the React UI; stage 2 runs FastAPI, which serves
# both the API (/api) and the built UI. It listens on $PORT (7860 by default; hosts like Render set it).

# ---- 1. build the frontend ------------------------------------------------------------
FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. python runtime --------------------------------------------------------------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=7860

# Run as an unprivileged user (uid 1000) that owns the app dir, so runs/ is writable.
RUN useradd --create-home --uid 1000 forge
WORKDIR /home/forge/app

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY --chown=forge:forge forgeai/ forgeai/
COPY --chown=forge:forge server/ server/
COPY --chown=forge:forge prompts/ prompts/
COPY --chown=forge:forge samples/ samples/
COPY --chown=forge:forge runs/ runs/
COPY --chown=forge:forge tests/fixtures/ tests/fixtures/
COPY --from=frontend --chown=forge:forge /app/frontend/dist/ frontend/dist/

USER forge
EXPOSE 7860
# Keys come from the environment (Space secrets / `docker run -e`), never from the image.
CMD ["sh", "-c", "uvicorn server.app:app --host 0.0.0.0 --port ${PORT}"]
