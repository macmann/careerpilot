# JobRovo

Private, self-hosted career workspace. Phase 01 provides secure account onboarding, candidate profiles, settings, private PDF storage, an encrypted credential vault, and manual and scheduled system diagnostics.

## Start a standalone instance

Requires Docker Engine and Docker Compose v2. Copy `.env.example` to `.env` and set:

- `APP_ENV=development` and `APP_BASE_URL=http://localhost:3000`.
- Random application and encryption keys. See [key generation](docs/DEPLOYMENT_COOLIFY.md#generate-secrets).
- Random URL-safe `POSTGRES_PASSWORD` and `REDIS_PASSWORD`.
- `INITIAL_ADMIN_EMAIL` and a temporary `INITIAL_ADMIN_PASSWORD` of 12–128 characters.

```sh
docker compose -f docker-compose.yml -f docker-compose.standalone.yml up --build -d --wait
curl -fsS http://localhost:3000/health
curl -fsS http://localhost:3000/api/v1/health/ready
```

For a generated local configuration, run `python3 scripts/init-local-env.py --admin-email you@example.com` before starting Compose.

Open `http://localhost:3000`, sign in, and change the temporary password. In Administration, run a diagnostic and view its result in Execution History. The standalone frontend port binds only to loopback. The Compose project reuses named data volumes on redeploy. Avoid deleting them during normal operation.

For production, choose [self-contained Coolify deployment](docs/DEPLOYMENT_COOLIFY.md#self-contained-deployment) or [Coolify with external PostgreSQL and Redis](docs/DEPLOYMENT_COOLIFY.md#deployment-with-external-postgresql-and-redis).

## Development and testing

- `frontend/` contains the Next.js application and browser tests. Use Node.js 22, `npm ci`, `npm run dev`, `npm run lint`, `npm run typecheck`, and `npm run build`.
- `backend/` contains the API, schema, Celery tasks, storage and migrations. Use Python 3.12 and uv, run `uv sync --locked` from `backend/`, export the settings from `.env.example` with service URLs reachable from the host, then run `uv run alembic upgrade head` and `uv run uvicorn app.main:app --port 8004 --no-access-log`. Create a writable `STORAGE_ROOT` first. The frontend defaults to this backend address. Run worker and scheduler separately from `backend/` using `uv run celery -A app.operations worker --concurrency=1` and `uv run python -m app.beat`.
- Backend tests require a **disposable** PostgreSQL database and dedicated Redis database. Set `APP_ENV=test`, a writable empty storage directory, and the required configuration. Run `uv run ruff check app alembic tests` and `uv run pytest -q`. Tests exercise a fresh Alembic upgrade and write records to the configured test services.
- Browser tests require a running disposable standalone stack with a fresh temporary administrator. Export `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD` and a distinct random `CAREERPILOT_TEST_NEW_PASSWORD`. Set `CAREERPILOT_TEST_ORIGIN` if the origin differs from `http://localhost:3000`. Use `npx playwright install chromium` or set `CHROMIUM_EXECUTABLE` to an installed compatible binary, then run `npm test` from `frontend/`. The suite rotates the temporary password and enables a diagnostic schedule in the test stack.

See [implementation status](docs/IMPLEMENTATION_STATUS.md) for verified scope and [requirements](docs/REQUIREMENTS.md) for the phase baseline.

## Candidate setup

Open **Candidate Profile → Onboarding** to set up personal information, master CV and verified facts. A provider is optional for manual entry. To use AI, open **Integrations**, save and test a provider key, then select an available model. When you choose to parse a CV, its extracted text is sent to that provider and suggested facts wait for your review. **Agent Settings** contains job, assessment, document, automation and source preferences. Live job discovery and application execution are planned.

See [deployment](docs/DEPLOYMENT_COOLIFY.md) for the Phase 02 migration and target-host checks.

## Discover jobs

Open **Discovered Jobs** to import a link, description, alert or previous application. Configure an authorized employer feed under **Discovery settings and runs**, validate the board, and run discovery manually or on a schedule. Vacancy details show the selected JD, other source listings, history and duplicate review. Professional assessment and application submission are planned.

See [source capabilities](docs/SOURCE_CAPABILITY_MATRIX.md) and [deployment](docs/DEPLOYMENT_COOLIFY.md).

## Assess vacancies

In **Assessments**, authorize AI data processing, set batch limits, and optionally enable assessment after discovery. Set the professional threshold and language policy in Agent Settings and task models and budgets in Integrations. Run assessment from a vacancy or assess a batch. Read independent gate evidence and decision history from the job detail. Qualified Vacancies lists current handoffs for future document preparation.

See [assessment architecture](docs/ASSESSMENT_ENGINE.md) and [provider usage](docs/AI_USAGE_AND_BUDGETS.md).

## API discovery and native alerts

Configure authorized job APIs, employer feeds, remote MCP, or Gmail in **Integrations**. Set countries, cities and remote eligibility in **Agent Settings → Search geography**. Manual and scheduled retrieval share the existing vacancy pipeline and only complete employer content can enter Phase 04 assessment.

See [API-first discovery](docs/API_FIRST_DISCOVERY.md), [Gmail setup](docs/GMAIL_JOB_ALERTS.md), and [MCP setup](docs/REMOTE_MCP_DISCOVERY.md).

## Application documents

Phase 05 prepares vacancy-specific CVs and cover letters for qualified vacancies. Open **Documents** to review packages, evidence, downloads, approvals and batch runs. Configure document preferences in **Agent Settings**. See [Document generation](docs/DOCUMENT_GENERATION.md).

## Application execution

Open a ready document package, select **Plan application**, and use **Applications** to review and authorize it. External sites currently use manual handoff. A separate disposable fixture overlay provides authorized test API and Chromium paths. See [Application execution](docs/APPLICATION_EXECUTION_ENGINE.md) and [Browser worker deployment](docs/BROWSER_WORKER.md).

Phase 07 adds the candidate agent dashboard and durable workflow progression. Set an operation mode, configure sources and review readiness before activating. See [Autonomous workflow](docs/AUTONOMOUS_WORKFLOW.md).

Phase 08 adds the recruitment inbox, interview history, Telegram notifications and distinct real and fixture analytics. See [Recruitment monitoring](docs/RECRUITMENT_EMAIL_MONITORING.md) and [Telegram setup](docs/TELEGRAM_SETUP.md).

Phase 09 adopts the JobRovo name and prepares the configurable production origin for `jobrovo.online`. See [MVP acceptance](docs/MVP_ACCEPTANCE_REPORT.md) and [Phase 10 handoff](docs/PHASE_10_HANDOFF.md).

## Production release candidate

Use the [Coolify runbook](docs/PRODUCTION_DEPLOYMENT_RUNBOOK.md) for deployment and the [production acceptance report](docs/PRODUCTION_ACCEPTANCE_REPORT.md) for verification status. Inspect the release topology before deployment with `python3 scripts/check-production-compose.py` using the intended production environment.
