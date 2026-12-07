# Architecture
Next.js serves the interface and forwards same-origin API requests to FastAPI. PostgreSQL owns accounts, workspaces, profile data, schedules, audit history and execution state. Redis handles throttling, heartbeats and the Celery broker. The worker and Beat share the backend image. A separate migration job serializes schema upgrades before any backend process starts.

Future integrations belong behind domain services and task entry points. Keep professional and language assessments independent, deduplicate before inference, and require verified candidate facts and authorization before any future submission. Workspace membership is the ownership boundary. Commercial onboarding, billing and tenant selection are deferred.

## Phase 02 decisions

Candidate profiles own independently versioned JSONB settings and typed candidate facts. The profile row serializes edits and active CV changes. Separate versions allow future executors to reuse scoring results after changes to thresholds, languages, documents or automation. The original source file and its extracted text are distinct from verified profile facts.

Celery uses persisted execution IDs for extraction, parsing and instruction interpretation. A database status transition claims the job and Beat can redeliver queued jobs. Parsing fingerprints include the CV and parsing configuration. The prompt service builds task-specific system messages and places CV or instruction data in a separate input message. Runs identify model and schema versions and record structured results. Preference proposals require a separate user save.

AI uses the existing vault and public HTTPS OpenAI-compatible endpoints. A per-candidate transaction lock serializes AI budget checks and usage writes. Actual application execution remains a later phase.

## Phase 03 decisions

Discovery uses candidate-private canonical vacancies, with separate sources, JD versions, duplicate proposals, imports and history events. Candidate versions hold the board, schedule and resource policies. Search queries retain their own lifecycle. A candidate row lock serializes listing reconciliation. Alembic adds discovery tables and keeps the existing ownership root.

The Celery worker claims existing execution records. A durable discovery record holds the request and a report. Feed entries commit incrementally, intermediate reports expose results, and the scheduler retries delivery of queued work. Discovery scheduling has its own schedule type and uses the existing Beat process. Public employer endpoints are fixed by their adapters, and manual link imports remain offline. Phase 4 consumes current assessment fingerprints from the vacancy API.

## Phase 04 decisions

Assessment reuses the PostgreSQL execution ledger and Celery workers. Validated professional requirements, independent language requirements and professional match artifacts commit separately. PostgreSQL stores immutable final decisions and a separate review queue. Deterministic reconstruction uses current candidate policies and evidence. The qualified vacancy API excludes stale and previously applied records.
