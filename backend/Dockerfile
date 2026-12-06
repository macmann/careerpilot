FROM python:3.12-slim-bookworm AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=secret,id=dependency_ca \
    if [ -f /run/secrets/dependency_ca ]; then export SSL_CERT_FILE=/run/secrets/dependency_ca; fi; \
    uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim-bookworm
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN groupadd -g 10001 careerpilot && useradd --no-log-init -u 10001 -g 10001 careerpilot \
    && install -d -o 10001 -g 10001 /app/storage
WORKDIR /app
COPY --from=dependencies /app/.venv .venv
COPY --chown=10001:10001 backend/app app
COPY --chown=10001:10001 backend/alembic alembic
COPY --chown=10001:10001 backend/alembic.ini .
USER 10001:10001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--timeout-graceful-shutdown", "30"]
