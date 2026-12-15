# Phase 11.7.1 QA runner health check

## Production evidence and root cause

The administrator reported a QA runner active for approximately four days with a Docker health failure streak of 7,929. Docker reported a five-second timeout. The manual command below returned Playwright 1.65.3, exit 0 and elapsed time 12.600 seconds.

```bash
time docker exec "$QA" timeout -k 2s 20s python -m app.qa_runtime health
```

The same diagnostics showed Chromium 156.0.8078.129, a Redis QA heartbeat, 146.7 MiB memory used of 2 GiB, 0.01% idle CPU, 256 MiB shared memory and UID 10001. The recurring probe imported the full database and QA modules and launched a Playwright version subprocess. The measured wall time exceeded Docker's probe budget. The measurement did not time the individual operations.

## Correction

- `backend/app/qa_runtime.py` now reads only the two probe settings from the environment, checks a container-local startup token and verifies the matching Redis value and positive remaining TTL in one transaction. Disabled QA exits successfully without opening Redis. Connection and command socket timeouts are one second, automatic retry is disabled, and the CLI has a four-second total deadline. Probe errors omit Redis URLs and credentials.
- `backend/app/qa_runner.py` clears the previous local startup marker. It publishes only after artifact-storage, Playwright driver, Chromium page, PostgreSQL runner lease and interrupted-run recovery checks succeed. The QA Dockerfile retains its build-time Playwright version and shared-library checks. Opening a real Playwright session also requires a usable driver at runtime. The idle and active supervisor loops renew the same 15-second lease. Graceful shutdown removes readiness and the Redis key. If the runner is killed or stops responding, the lease expires.
- `backend/app/qa.py` reuses the same heartbeat key as the probe. `docker-compose.coolify.yml` defines the only supported QA runner health check. It uses a 15-second interval, a 15-second timeout, four retries and a 60-second start period. The runtime command, UID, CPU, memory, shared memory, private networks, capabilities and volume mappings retain their existing settings.
- Regression tests cover disabled QA, enabled QA, incomplete startup, missing or expired leases, Redis failure, absence of recurring subprocesses, total probe deadline, failed startup and active heartbeat renewal.

## Target verification after deployment

Select the QA runner belonging to the deployed JobRovo Compose project.

```bash
docker ps --filter label=com.docker.compose.service=qa-runner \
  --format '{{.ID}} {{.Names}} {{.Label "com.docker.compose.project"}}'
export QA='<verified running QA container ID>'
docker inspect --format '{{json .Config.Healthcheck}} {{.State.Health.Status}} {{.State.Health.FailingStreak}}' "$QA"
docker exec "$QA" sh -ec 'printf "QA_ENABLED=%s\n" "$QA_ENABLED"; id; python -m app.qa_runtime'
for run in 1 2 3 4 5; do
  time docker exec "$QA" python -m app.qa_runtime health || break
done
docker inspect --format '{{.State.Health.Status}} {{.State.Health.FailingStreak}}' "$QA"
```

The one-time manual smoke check opens Chromium. The repeated probes should complete below two seconds under normal conditions, with no Playwright version output. Record minimum, median and maximum. After several Docker intervals, confirm a healthy state and zero failing streak, run an authorized synthetic QA suite, and confirm the runner stays healthy while it runs. Use an isolated stack for forced termination or Redis failure tests. [Production deployment runbook](PHASE_11_6_PRODUCTION_READINESS.md#build-deploy-and-verify)

## Local validation

- All 19 targeted QA tests passed. The broader backend suite reported 146 passed and 15 private-fixture skips. Alembic schema comparison passed.
- Native PostgreSQL, Redis and the real Playwright 1.65.3/Chromium runner verified startup readiness, healthy and disabled probes, unreachable Redis, and lease expiration after forced runner termination. Across 20 native health probes, minimum was **0.314 s**, median **0.371 s**, and maximum **0.617 s**. A nonresponsive Redis endpoint failed in **1.476 s** even with a 50-second timeout in its connection URL.
- Base production, standalone and Coolify Compose checks passed. The rendered Coolify check retained dropped capabilities and no-new-privileges. The workspace had 86 MiB free, so production image builds were not retried. Coolify redeployment and VPS probe timings remain unverified.
