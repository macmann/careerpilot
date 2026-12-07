FROM python:3.12-slim-bookworm
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends chromium xvfb xauth fonts-liberation libatomic1 \
    && rm -rf /var/lib/apt/lists/*
RUN --mount=type=secret,id=dependency_ca \
    if [ -f /run/secrets/dependency_ca ]; then export PIP_CERT=/run/secrets/dependency_ca; fi; \
    pip install --no-cache-dir 'playwright==1.65.3' 'fastapi==0.165.2' 'uvicorn==0.55.0' 'python-multipart==0.0.34' 'email-validator==2.4.0' 'browser-use==0.13.14' 'httpx>=0.28,<1' \
    && useradd --create-home --uid 10002 portal \
    && install -d -o portal -g portal /data
COPY --chmod=0644 browser/fixture.py browser/review.py browser/adaptive.py ./
USER portal
CMD ["xvfb-run", "-a", "uvicorn", "fixture:app", "--host", "0.0.0.0", "--port", "8090", "--no-access-log", "--limit-concurrency", "8"]
