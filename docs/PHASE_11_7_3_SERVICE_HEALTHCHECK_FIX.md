# Phase 11.7.3 worker and scheduler health checks

## Production evidence

The administrator reported that Coolify built revision `962913a55fe28b4ce1616cfeb5a0648f6cc8d0b3`, migration exited 0, and PostgreSQL, Redis, backend, frontend and QA started. Celery 5.7.0 connected to Redis, registered the `application_execution` and `celery` queues, and reported ready at 13:22:04 with concurrency one. Docker's six-second health timeout marked it unhealthy and Coolify stopped deployment. The scheduler remained in Created status awaiting the worker. After the administrator started it manually, Beat 5.7.0 dispatched `careerpilot.dispatch` about every ten seconds.

| Original production command | Configured timeout | Measured time | Exit |
| --- | ---: | ---: | ---: |
| Worker Python import and Redis heartbeat check | 6 s | 7.399 s | 0 |
| Scheduler Python import and Redis heartbeat check | 6 s | 8.727 s | 0 |

Both old probes imported application configuration, SQLAlchemy, database and model initialization to read a Redis key. The measured wall times exceeded Docker's cutoff. The report did not time individual imports or the Redis connection separately.

## Corrective changes

- `backend/app/service_health.py` shares the Phase 11.7.1 Redis probe behavior. It loads the standard library and redis-py and reads service settings directly from the environment. It checks the current lease and positive remaining TTL in one Redis transaction. Redis connect and socket timeouts are one second, retries are disabled, and the CLI has a four-second overall deadline. Errors omit Redis URLs and credentials. `backend/app/qa_runtime.py` delegates to this implementation and retains its existing startup marker and smoke tests.
- `backend/app/operations.py` writes the worker's local readiness generation at Celery's `worker_ready` signal. The parent renews `careerpilot:worker` every ten seconds with a 35-second TTL while task processes execute. The probe checks the PID, Linux process start time and matching Redis generation. A replacement cannot become healthy using a previous worker's Redis key or readiness file.
- `backend/app/beat.py` keeps the PostgreSQL scheduler advisory lease. Its Beat scheduler publishes `careerpilot:scheduler` after successfully submitting the existing dispatch message to the broker. The 35-second heartbeat now measures Beat's publishing progress independently of how long the worker takes to consume the message. Redis or broker failure leaves the lease unrefreshed. A disabled scheduler exits the probe successfully without contacting Redis. Beat dispatch cadence, task handling and duplicate prevention remain unchanged.
- `docker-compose.yml` and `docker-compose.coolify.yml` use the new worker and scheduler commands with a 20-second interval, a 15-second Docker timeout and five retries. Startup allowances are 90 seconds for the worker and 60 seconds for the scheduler. The scheduler still depends on a healthy worker. Frontend and backend checks retain their settings. The existing UID, limits, security settings and volumes remain in use.
- Tests cover process generations, successful and failed broker publication, disabled scheduling and the shared Redis failure classifications. The topology check verifies the worker dependency and both probe commands. There is no schema change or mandatory variable. The Phase 11.7.2 authentication QA diagnostics and revision reporting remain intact.

A stale Redis lease can be visible in status views until its TTL elapses. Docker checks also require the current container's initialized live process, so they fail immediately once the previous process has exited. Deploy worker and scheduler together from the same revision. An older worker can still write the former scheduler heartbeat format during mixed-version rollout.

## Verify the Coolify deployment

Use the approved revision and [existing production runbook](PHASE_11_6_PRODUCTION_READINESS.md#build-deploy-and-verify). Identify the exact JobRovo project from the container labels. Run failure and termination tests only in an isolated stack.

```bash
docker ps --filter label=com.docker.compose.service=worker \
  --format '{{.ID}} {{.Names}} {{.Label "com.docker.compose.project"}}'
export JOBROVO_PROJECT='<verified Compose project label>'
cid() {
  docker ps -q --filter "label=com.docker.compose.project=$JOBROVO_PROJECT" \
    --filter "label=com.docker.compose.service=$1"
}
worker=$(cid worker)
scheduler=$(cid scheduler)
qa=$(cid qa-runner)
redis=$(cid redis)
docker ps -a --filter "label=com.docker.compose.project=$JOBROVO_PROJECT" \
  --format '{{.Label "com.docker.compose.service"}} {{.ID}} {{.Status}}'
docker ps -a --filter "label=com.docker.compose.project=$JOBROVO_PROJECT" \
  --filter label=com.docker.compose.service=migrate --format '{{.ID}} {{.CreatedAt}} {{.Status}}'
docker inspect --format '{{.Config.Healthcheck.Test}} {{.State.Health.Status}} {{.State.Health.FailingStreak}}' \
  "$worker" "$scheduler" "$qa"
for run in 1 2 3 4 5; do
  time docker exec "$worker" python -m app.service_health worker || break
  time docker exec "$scheduler" python -m app.service_health scheduler || break
  time docker exec "$qa" python -m app.qa_runtime health || break
done
for key in careerpilot:worker careerpilot:scheduler careerpilot:qa:runner; do
  docker exec "$redis" redis-cli PTTL "$key"
done
for service in backend worker scheduler qa-runner; do
  docker exec "$(cid "$service")" cat /app/.build-revision
done
docker exec "$(cid backend)" alembic current
```

With scheduling enabled, sample PTTL again after roughly ten seconds and confirm that the leases renew. Check that the normal probes run below two seconds and that Docker remains healthy during an authorized synthetic QA run. Confirm seven healthy running services (PostgreSQL, Redis, backend, frontend, worker, scheduler and QA) and select the migration container for the same deployment from the listing. Verify exit code 0 with `docker inspect --format '{{.State.ExitCode}}' "$MIGRATE"` after assigning its ID. Confirm Coolify shows deployment completed and the baked revisions match its source SHA. The original authentication session failure still requires the targeted production rerun described in [Phase 11.7.2](PHASE_11_7_2_AUTHENTICATION_QA.md).

## Local validation

Native disposable PostgreSQL, Redis, Celery prefork and Beat ran the actual probes. Each of the following timing distributions covers 12 process launches:

| Probe | Minimum | Median | Maximum |
| --- | ---: | ---: | ---: |
| Worker | 0.151 s | 0.238 s | 0.357 s |
| Scheduler | 0.150 s | 0.247 s | 0.359 s |

Both remained healthy when a synthetic task occupied the only worker slot for longer than the 35-second lease. Forced termination was detected within 0.087 seconds despite the old Redis leases, which later expired. Replacements established new readiness generations. Redis unavailability, invalid authentication and disabled scheduling were exercised. An unresponsive Redis socket failed in 1.210 seconds even with a 50-second timeout in the URL. No production service was interrupted.

Base production, self-contained Coolify, standalone and private fixture overlay Compose configurations rendered successfully. The worker dependency and both probe configurations were checked. With approximately 246 MiB available on the workspace filesystem and previous build exhaustion, Docker images were not rebuilt here. The VPS redeploy and post-fix timings remain unverified.

The broad backend run had 151 passed and 15 private-fixture skips. The final targeted service, scheduling and QA run had 32 passed, including the successful-broker-publication regression. Ruff and the production Compose topology check passed.
