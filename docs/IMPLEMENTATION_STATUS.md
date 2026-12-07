# Implementation status

## Implemented

Phase 01 includes a Next.js interface, FastAPI APIs, Alembic/PostgreSQL migrations, workspace-scoped sessions and account management, candidate profile and settings persistence, a Fernet credential vault, private PDF storage and audit events. Celery handles manual and scheduled diagnostics. Execution and scheduling state live in PostgreSQL. The standalone Compose override adds PostgreSQL and Redis and publishes only the loopback frontend.

The uploaded Phase 01 brief is preserved in [requirements](REQUIREMENTS.md). The initial repository was empty, so a separate CareerPilot AI Requirements V1.1 document was unavailable. The application uses native HTML controls with accessible labels and Tailwind CSS in place of a separate component library. Recharts is deferred until there are production metrics.

## Validation

- Dependencies installed with npm and uv. Both dependency lockfiles are included.
- Ruff, ESLint, TypeScript, Alembic migration and Next.js production build checks ran locally.
- Production and standalone Compose configurations validated. Both images built in Codex Cloud using the Cloud CA as a build secret. The standalone stack reported healthy frontend, backend, worker, scheduler, PostgreSQL and Redis services, with a successful one-shot migration.
- Seven backend tests passed against disposable PostgreSQL and Redis. Fresh and repeat migrations, schema drift, security, persistence, file access, and diagnostic transitions were exercised. The test runner emitted a Starlette compatibility deprecation warning.
- Two Chromium tests passed against the Compose stack. They exercised login, onboarding, protected routes, profile and settings forms, PDF download, manual and scheduled Celery results, mobile navigation, theme, loading and service error states, and logout.
- A production-mode backend probe using separately provisioned PostgreSQL and Redis URLs confirmed readiness, production cookie flags, temporary administrator onboarding, and disabled API documentation.
- A forced Compose recreation preserved the test account, profile, settings, PDF contents, execution history, and saved schedule. Readiness and component checks passed after the recreation.

## Remaining work

- Verify the repository branch, network attachment, HTTPS, environment secrets, persistence, coordinated backup restore and resource usage on the actual Coolify/Contabo deployment.
- The credential vault currently stores data for future providers. Notification delivery, AI provider calls, browser automation, email and job discovery are future work. The interface locale affects date formatting, while the application UI is English.
- Diagnostic schedules use fixed elapsed intervals and an IANA timezone for display. Calendar and active-hour schedules belong to subsequent phases.
- Automated key rotation, full content scanning, orphan cleanup and self-service privacy workflows are future operations. See [security](SECURITY.md).

## Phase 02

Candidate Profile now includes persistent onboarding, typed candidate facts, CV upload and selection, and review of AI-suggested facts. Agent Settings contains independently versioned preference, assessment, language, document, automation and source configuration. Integrations manages an OpenAI or compatible provider, per-task routing, usage and budgets. CV extraction, CV parsing and instruction interpretation use persisted Celery execution records. Mandatory language and professional threshold decisions are separate deterministic interfaces.

### Verified in Codex Cloud

- Backend Ruff checks and 18 PostgreSQL/Redis tests passed, including the seven Phase 01 regression cases. Provider responses were simulated for parsing, preference interpretation, model listing and budget tests.
- Frontend lint, TypeScript and the Next.js production build passed. Both Phase 01 Chromium checks passed. The Phase 02 Chromium check passed separately after correcting the selector and fact label.
- An upgrade from `0001` to `0002_candidate` preserved seeded users, candidate profiles, settings, file metadata and execution rows. The migration drift check passed.
- Production and standalone Compose validation passed. Both Docker images built using the Cloud CA. The migration completed and the standalone services were healthy. A PDF uploaded through the frontend proxy was extracted by Celery and downloaded byte-for-byte.

### Remaining verification and limitations

- Verify live provider behavior, supported model parameters, Coolify network access, and backups on the target deployment. The test workspace had no live provider credential.
- Only a single selected provider configuration is supported per candidate. Fallback routing selects another model on that provider. A compatible endpoint with no model list needs a working model metadata endpoint for the connectivity test.
- Monetary limits use conservative input estimates, configured per-model prices and provider-reported counts. Unknown recent costs can block budgeted requests. Interrupted workers may leave billable calls without a usage record. Provider billing remains authoritative.
- Sections support individual fact verification and overall confirmation. Bulk section approval, full account erasure, automatic retention, OCR and cancellation of candidate jobs remain open.
- Job discovery, live vacancy scoring, document generation and external application execution remain planned. Setup and policies alone do not schedule or submit real applications.

## Phase 03

The Discovered Jobs workspace imports direct vacancy URLs, pasted text or structured HTML, native alerts and previous applications. Authorized public Greenhouse and Lever boards run through Celery. Discovery records per-source failures, new and reused listings, JD changes, and pending work. Scheduled discovery has its own enable switch, execution limits and local active hours. Search terms are explicit or derived deterministically from the candidate's existing target roles.

Vacancy details show source links, JD versions, availability, manual decisions and processing history. Users can review ambiguous duplicates, merge or separate listings, and preserve previous applications. Current professional, threshold, language and document fingerprints let Phase 4 identify which inputs changed. Discovery uses zero AI calls.

### Verified in Codex Cloud

- 28 backend tests passed with PostgreSQL and Redis. Ruff lint and formatting, frontend ESLint and TypeScript checks passed. The frontend production build passed in Docker.
- All four Chromium checks passed against the standalone stack, including the Phase 1 and 2 flows and the Phase 3 import, deduplication, skip/restore and mobile check.
- Both Docker images built using the Cloud CA. Production and standalone Compose configurations validated. The standalone migration and backend, frontend, worker, scheduler, PostgreSQL and Redis health checks passed.
- A seeded upgrade from `0002_candidate` to `0003_discovery` preserved account, candidate, settings, file metadata, execution and configuration history rows. Alembic reported no schema drift.
- A real Redis/Celery fixture run persisted one successful source despite a second source failing. A repeat run reused the vacancy and JD version. Backend checks also covered unauthorized or cross-owner access, unsafe URLs, redirects, oversized responses, schedule isolation and cancellation.

### Remaining limitations

- Greenhouse and Lever conversion and worker behavior are fixture-verified. Cloud egress blocked live provider probes. Verify authorized public boards on the target Coolify deployment. LinkedIn, Indeed and Stepstone use candidate-provided URL, alert and JD imports while authorized automated access remains unavailable.
- The employer adapters retrieve one bounded feed response per attempt, with local filtering and fixed serial requests. Rich structured query translation, feed pagination, source-specific schedules and automatic detection of closed listings remain open. A missing listing never closes a vacancy. Explicit expiry dates support expired history.
- Alert parsing supports direct supported links and titles where anchor text is present. Redirect-only links, attached mailbox automation and comprehensive employer extraction from arbitrary alert formats remain open.
- No live professional or language assessments, generated documents, or external application submissions run. Assessment result storage is Phase 4. Full candidate vacancy export/erasure and automated retention remain open.
