# Dashboard build
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# API server
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /srv/server
COPY server/pyproject.toml server/uv.lock ./
COPY sdk /srv/sdk
RUN uv sync --frozen --no-dev
COPY server/app ./app
COPY --from=web /web/dist /srv/web/dist
ENV LENS_WEB_DIR=/srv/web/dist PATH="/srv/server/.venv/bin:$PATH"
USER nobody
EXPOSE 8100
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100", "--proxy-headers"]
