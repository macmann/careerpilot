FROM python:3.12-slim-bookworm AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=secret,id=dependency_ca \
    if [ -f /run/secrets/dependency_ca ]; then export SSL_CERT_FILE=/run/secrets/dependency_ca; fi; \
    uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim-bookworm AS runtime
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ARG SOURCE_COMMIT
ARG DEPLOYED_REVISION
RUN groupadd -g 10001 careerpilot && useradd --no-log-init -u 10001 -g 10001 careerpilot \
    && install -d -o 10001 -g 10001 /app/storage \
    && install -d -m 0700 -o 10001 -g 10001 /channel \
    && install -d -m 0700 -o 10001 -g 10001 /app/qa-artifacts \
    && install -m 0600 -o 10001 -g 10001 /dev/null /app/qa-artifacts/.volume \
    && printf '%s\n' "${DEPLOYED_REVISION:-${SOURCE_COMMIT:-unknown}}" > /app/.build-revision
RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=dependencies /app/.venv .venv
COPY --chown=10001:10001 backend/app app
COPY --chown=10001:10001 backend/alembic alembic
COPY --chown=10001:10001 backend/alembic.ini .
USER 10001:10001
RUN tesseract --list-langs | grep -Fx eng \
    && tesseract --list-langs | grep -Fx deu \
    && pdftoppm -v
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--timeout-graceful-shutdown", "30"]


FROM runtime AS qa
USER root
RUN --mount=type=secret,id=dependency_ca \
    set -eu; \
    if [ -f /run/secrets/dependency_ca ]; then export PIP_CERT=/run/secrets/dependency_ca; fi; \
    apt-get update \
    && apt-get install -y --no-install-recommends chromium fonts-liberation libatomic1 \
    && rm -rf /var/lib/apt/lists/* \
    && /usr/local/bin/python -m pip install --no-cache-dir --target /app/qa-python playwright==1.65.3
ENV PYTHONPATH=/app/qa-python HOME=/tmp
USER 10001:10001
RUN set -eu; \
    dependencies="$(ldd /app/qa-python/playwright/driver/node)"; \
    printf '%s\n' "$dependencies"; \
    if printf '%s\n' "$dependencies" | grep -q 'not found'; then exit 1; fi; \
    python -m playwright --version
CMD ["python", "-m", "app.qa_runner"]

FROM runtime AS production
