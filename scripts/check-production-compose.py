#!/usr/bin/env python3
"""Check the rendered release topology without printing credentials."""

import json
import subprocess
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ["docker", "compose", "-f", "docker-compose.yml", "config", "--format", "json"],
        cwd=root,
        stdout=subprocess.PIPE,
        check=True,
    )
    config = json.loads(result.stdout)
    services = config["services"]
    if set(services) != {"frontend", "migrate", "backend", "worker", "scheduler"}:
        raise SystemExit("Expected the five production services with external PostgreSQL and Redis.")
    for name, service in services.items():
        if service.get("ports") or any(
            mount["type"] == "bind" for mount in service.get("volumes", [])
        ):
            raise SystemExit(f"{name} publishes a port or has a host bind mount.")
        if name == "frontend":
            continue
        env = service["environment"]
        if env["APP_ENV"] != "production" or env["APPLICATION_FIXTURE_ENABLED"] != "false":
            raise SystemExit(f"{name} must use production mode with fixtures disabled.")
        if not env["APP_BASE_URL"].startswith("https://"):
            raise SystemExit(f"{name} must use an HTTPS public origin.")
        if not env["DATABASE_URL"] or not env["REDIS_URL"]:
            raise SystemExit(f"{name} is missing its external database or Redis connection.")
        if name in {"backend", "worker"} and not any(
            mount.get("source") == "files" and mount["target"] == env["STORAGE_ROOT"]
            for mount in service.get("volumes", [])
        ):
            raise SystemExit(f"{name} must mount the persistent files volume at STORAGE_ROOT.")
    if services["scheduler"]["depends_on"]["worker"]["condition"] != "service_healthy":
        raise SystemExit("The scheduler must wait for a healthy worker.")
    for name in ("worker", "scheduler"):
        health = services[name]["healthcheck"]
        if health["test"] != ["CMD", "python", "-m", "app.service_health", name]:
            raise SystemExit(f"{name} must use the lightweight health probe.")
    print("Production Compose topology passed.")


if __name__ == "__main__":
    main()
