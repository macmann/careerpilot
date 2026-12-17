# Deploy on Coolify

## Self-contained deployment

Use `docker-compose.coolify.yml` to deploy JobRovo and its data services together. On first start PostgreSQL 17 initializes the `careerpilot` database and user. Redis 7 requires a password and persists its append-only log. Both pass authenticated health checks before Alembic runs.

1. In Coolify, create a Docker Compose application from this repository and select the branch containing the configuration. Set **Base Directory** to `/` and **Docker Compose Location** to `/docker-compose.coolify.yml`. Use this file on its own.
2. Enter the variables from [.env.coolify.example](../.env.coolify.example) in Coolify. Set `APP_BASE_URL=https://jobrovo.online` or your exact HTTPS origin without a trailing slash. Generate independent random hex values with `openssl rand -hex 32` for `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, and `APP_SECRET_KEY`. Generate `ENCRYPTION_KEY` with `openssl rand -base64 32 | tr '+/' '-_'` and retain the trailing padding. Hex datastore passwords can go directly into the internal URLs. For the first administrator on an empty database, set `INITIAL_ADMIN_EMAIL` and a temporary `INITIAL_ADMIN_PASSWORD`.
3. Assign the HTTPS domain to **frontend**, target port **3000**, in Coolify. Leave the other services without domains. The file defines no host port mappings. PostgreSQL and Redis are on the internal `data` network at `postgres:5432` and `redis:6379`. Backend, worker and scheduler also use the default network for application traffic and outbound integrations.
4. Deploy and check the Coolify service view. PostgreSQL and Redis should become healthy, `migrate` should exit with code 0, and the backend, frontend, worker and scheduler should become healthy. Verify `https://jobrovo.online/health` and `https://jobrovo.online/api/v1/health/ready` using your deployment domain. Sign in, change the temporary password, run an administrator diagnostic, and remove the bootstrap variables from Coolify.
5. Configure provider credentials through JobRovo. This deployment fixes `APP_ENV=production` and `APPLICATION_FIXTURE_ENABLED=false`. Controlled browser fixtures are available through the separate test overlay.

For a local render check, populate an untracked `.env.coolify` from the example:

```sh
docker compose --env-file .env.coolify -f docker-compose.coolify.yml config --quiet
```

| Named volume | Container path | Contents |
| --- | --- | --- |
| `postgres` | `/var/lib/postgresql/data` | PostgreSQL database and migrations |
| `redis` | `/data` | Redis append-only data, including broker state |
| `files` | `/app/storage` | Application files shared by backend and worker |

Actual volume names are prefixed by the Coolify Compose project name. Preserve the same project and volume bindings across redeploys. PostgreSQL applies the bootstrap password only when its volume is empty. Rotate an existing password on the database role and update Coolify in the same maintenance window. Keep the existing application encryption key when restoring data. When moving from external services, back up and restore your data into the new volumes before cutover. See [backup and restore](BACKUP_AND_RESTORE.md).

## Deployment with external PostgreSQL and Redis

### Prerequisites
Use a Coolify-managed Docker host, a GitHub branch containing this repository, DNS pointing to the Coolify reverse proxy, and reachable PostgreSQL 17 and Redis 7 services with credentials. PostgreSQL hosts the durable state. Provision a dedicated database and an account permitted to migrate its schema. Use a dedicated Redis service or logical database for this deployment to isolate queue and heartbeat keys.

## Generate secrets

Generate each value on a trusted machine and enter it securely in Coolify:

```sh
openssl rand -hex 32    # APP_SECRET_KEY
openssl rand -base64 32 | tr '+/' '-_'    # ENCRYPTION_KEY (retain trailing padding)
openssl rand -hex 24    # example INITIAL_ADMIN_PASSWORD or standalone service passwords
```

Keep these values out of Git and retain encrypted backups of the encryption key.

## Configure and deploy

1. Connect the GitHub repository to Coolify. Create a project and select a Docker Compose application for the desired branch. Use `/` as the base directory and `/docker-compose.yml` as the Compose file.
2. Connect PostgreSQL and Redis to an internal Docker network reachable from the application. In Coolify, use its existing/predefined-network option where available and verify DNS aliases from the backend terminal. If needed, use a deployment-specific Compose override that joins the already-existing network. Preserve the Compose default network for frontend-to-backend connectivity. Keep the database and Redis ports private.
3. Set `DATABASE_URL=postgresql+psycopg://careerpilot:URL_ENCODED_PASSWORD@POSTGRES_ALIAS:5432/careerpilot` and `REDIS_URL=redis://:URL_ENCODED_PASSWORD@REDIS_ALIAS:6379/0`. Use `rediss://` when Redis is configured for TLS. For PostgreSQL across hosts use a trusted CA and connection options such as `sslmode=verify-full`. `CELERY_BROKER_URL` defaults to Redis and execution results live in PostgreSQL.
4. Set `APP_ENV=production`, `APP_BASE_URL=https://jobrovo.online` without a trailing slash, and the generated `APP_SECRET_KEY` and `ENCRYPTION_KEY`. Pin `STORAGE_ROOT=/app/storage` to the named `files` volume. Adjust upload limits, log level and the default IANA timezone as needed. Leave `WORKER_CONCURRENCY=1` and run one scheduler service.
5. Set `INITIAL_ADMIN_EMAIL` and the temporary password before first deployment. Assign the HTTPS domain to **frontend**, target port **3000**, and enable certificate issuance and HTTP-to-HTTPS redirection in Coolify. Arrange for HSTS at the edge according to your domain policy. Only the frontend receives traffic from the reverse proxy.
6. Deploy. Confirm the `migrate` container exited successfully and backend readiness succeeds before testing login. The worker and scheduler should become healthy. Use `docker compose ps -a` or Coolify’s service view. Check migration state using `docker compose exec backend alembic current`.
7. Sign in, change the temporary password, and remove the bootstrap values on the next configuration update. Run an Administrator diagnostic and check the successful result in Execution History. Enable a one-minute diagnostic schedule, verify a scheduled result, then set the desired interval or disable it. Upload and download a test PDF. Redeploy and confirm the same profile, file and execution history remain accessible.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Migration exits early | Check database DNS, TLS, credentials and schema permissions from the deployment network. Review `migrate` logs, then retry deployment. |
| Readiness is unavailable | Check that the migration reached head, Redis is reachable and the mounted volume is writable by UID/GID 10001. |
| Invalid request origin | Compare the browser origin to `APP_BASE_URL` exactly, including HTTPS and any non-default port. Check domain routing to port 3000. |
| Diagnostic stays queued | Check worker heartbeat and broker credentials. When enabled, Beat replays durable queued records. Check scheduler logs if the poller stops. |
| Scheduler restarts | Confirm only one intended scheduler and verify the database advisory lock connection. Look for an existing Beat process on the same database. |
| Image package fetch fails on an enterprise CA | Mount the appropriate trusted PEM bundle as the Docker build secret `dependency_ca` for both builds. Keep TLS verification enabled. |
| Upload rejected by the proxy | Check the edge body limit and backend `MAX_UPLOAD_SIZE_MB`. The candidate library accepts PDF, DOCX, PNG and JPEG files. |

## Backups, recovery and rollback

- Back up PostgreSQL with `pg_dump -Fc` using authorized database tooling. Back up the `files` volume at the same consistency point. Pause writes, including worker and scheduler, for a coordinated backup.
- Separately back up the encryption key, application secret and deployment settings in a password manager or secret store. The encryption key is required to recover credentials. Redis persistence helps retain queued messages, while the database retains the execution history and queued records.
- To restore, stop writers, restore PostgreSQL with `pg_restore` into an empty database, restore the file volume with UID/GID 10001 ownership, restore matching keys, then start with the corresponding app version. Validate migration state, login, file access and diagnostics.
- Take a verified backup before deploying migrations. To retry a failed migration, correct the underlying problem and rerun `docker compose run --rm migrate`. Use a previous application image only when it supports the current schema. Otherwise restore a matched snapshot and app version. Alembic supports downgrade commands, but downgrading the initial revision drops its tables and is for disposable databases only.

## Sizing and validation

The intended initial size is 4 vCPU and 8 GB RAM with a single worker, one Beat instance, and a small PostgreSQL connection pool. A planning estimate is 1–3 GB steady-state app and service memory combined, with additional headroom for Coolify and image builds. This is an estimate, and target host load and data growth will determine actual usage.

See [implementation status](IMPLEMENTATION_STATUS.md) for local evidence. Coolify network attachment, domain setup, TLS interception rules, backup restoration and the actual Contabo resource budget require target-host verification.

## Phase 02 rollout

The existing Compose migration job applies `0002_candidate` before the backend and worker become ready. Back up PostgreSQL and the private file volume together. No new environment variables, ports or services are required. The backend image adds pypdf and the existing file volume can hold DOCX and PDF originals. PostgreSQL stores extracted text, fact history, configuration and usage. Document extraction can increase worker memory transiently, and provider calls occupy a worker slot until completion. Begin with the existing concurrency of one.

On the target host, check the migration job, readiness, worker and scheduler, and a private download. In Integrations, add the provider key, test connectivity, select a model, and verify a consented test CV using a disposable account. The host needs outbound HTTPS access to the configured provider and valid CA trust. AI charges are managed by the provider and estimated in JobRovo from configured pricing and reported usage.

## Phase 03 rollout

Deploy with the existing Compose topology and apply `0003_discovery` through the one-shot migration job. Back up PostgreSQL and the private volume together. No new dependencies, mandatory environment variables, ports or services are required. PostgreSQL will grow with normalized descriptions, source sightings and historical revisions.

The existing Celery worker and Beat process handle discovery. Default limits include one active run per candidate, serial outbound requests and a bounded response/sample per feed. Provision approved outbound HTTPS access for the configured official feeds and verify the backend and worker health, a manual import, and at least one authorized manual discovery run before enabling production scheduling.

## Phase 04 rollout

The existing migration service applies `0004_assessment`. No new dependencies, environment variables or services are required. The assessment worker uses existing Celery slots and can occupy one during provider requests. PostgreSQL grows with structured requirements, assessments, decisions and review history. Verify migration completion, provider Chat Completions compatibility for each task model, an owner-authorized disposable assessment, and the target host's billing and egress behavior before enabling automatic assessment.

## Phase 04.1 rollout

Apply `0005_integrations` through the existing migration service. Provider credentials and settings are configured in the app. No provider-specific environment variables, paid geocoding service or new containers are required. The existing Beat and worker processes handle discovery and Gmail polling. Allow only the outbound domains required by enabled integrations. Verify OAuth with the exact public callback URL, current access permissions, provider pagination, rate limits and data-retention terms on the target host.

## Phase 05 rollout

Back up PostgreSQL and private storage, then deploy the existing Compose services together. The migrate service upgrades to `0006_documents` before the application starts. Keep backend and worker on the shared persistent file volume. ReportLab, python-docx and the embedded PDF font are included in the backend image. No new environment variables are required. Validate migrate, backend, worker, scheduler and frontend health before accepting document workloads.

## Phase 06 rollout

Use the existing Compose production services and run the additive application and browser migrations before serving traffic. Production provides the manual handoff and requires no provider-specific environment variables. Use the fixture overlay on a separate development or test stack only. Do not publish the fixture worker, service ports, or profiles. See [Browser worker](BROWSER_WORKER.md).

The Phase 06.2 browser image installs pinned Browser Use and local Chromium. The controlled fixture override enables the submitting worker and API together on an isolated test stack. The stock production stack keeps the controlled fixture disabled. Browser Use Cloud and additional provider environment variables are unnecessary.

When deploying the controlled graphical browser service, expose only the frontend and enable HTTPS WebSocket upgrades on the application domain. Keep the fixture service on its private Compose network. See [the Live Browser proxy requirements](NOVNC_SECURITY.md#deployment).

Phase 06.4 requires applying migration `0011_browser_preparation` before restarting the updated services. Keep the existing private fixture network and single browser worker slot. The production Coolify deployment and target-host WebSocket behavior still require validation.

Phase 07 requires migration `0012_candidate_agent` before restarting backend, worker and scheduler. Keep a single scheduler and the existing private browser network. No production deployment was performed during Phase 07 validation.

Phase 08 requires migration `0013_recruitment_lifecycle` before restarting the backend, worker and scheduler. Telegram is optional and uses the existing runtime's outbound HTTPS and the application-managed token.

## Phase 10 release

Use the [production deployment runbook](PRODUCTION_DEPLOYMENT_RUNBOOK.md) with the base `docker-compose.yml`. Run the [production smoke tests](PRODUCTION_SMOKE_TESTS.md) and record actual results before enabling provider schedules. See [rollback](PRODUCTION_ROLLBACK.md) for a failed release.

## Optional QA Automation Center

The self-contained configuration includes an opt-in runner. Use the [QA Automation Center guide](QA_AUTOMATION.md) to enable it, retain its private volume and verify coverage.

## Phase 11.3 platform services

Apply migration 0018_platform_services through the existing one-shot migrate service. Back up PostgreSQL, private files and the existing encryption key together and review the [platform cutover and rollback steps](PHASE_11_3_PLATFORM_ADMINISTRATION.md#migration-and-coolify) before enabling shared providers or provisioning candidates.

## Phase 11.4 candidate documents

Back up PostgreSQL and private application storage together before redeploying. Rebuild and deploy the backend, worker, scheduler and migration services from the same revision as the frontend. The migration service applies `0019_candidate_documents` before the application starts. Keep the shared private file mount on both backend and worker. The backend image provides the local OCR binaries and language data. Existing deployments need no new environment values. Optional resource bounds are documented in [.env.coolify.example](../.env.coolify.example).

After migration, sign in as a candidate and upload a synthetic scanned PDF under Candidate Profile → Documents. Queue local extraction, check the text preview, download the original, then verify that another candidate cannot fetch it. For AI-assisted extraction, configure the shared provider and document tasks in Platform Administration, then consent from a candidate account. Review the [Phase 11.4 recovery and validation guide](PHASE_11_4_CANDIDATE_DOCUMENTS.md) before restoring an earlier database or release.

## Phase 11.6 production acceptance

Use the [Phase 11.6 production readiness runbook](PHASE_11_6_PRODUCTION_READINESS.md) for coordinated backups, target image and health checks, and consented verification of shared services. The existing migration head and volume mappings remain in use.

## Optional private display check

Keep the standard file for deployments without private observation. For the opt-in single-file variant `docker-compose.coolify-browser.yml`, follow the [Phase 12.1 deployment and rollback runbook](PHASE_12_1_PRODUCTION_BROWSER_INFRASTRUCTURE.md#coolify-operator-runbook). It requires a dedicated signing key and two additional named volumes. Leave external access off pending target-host verification.
