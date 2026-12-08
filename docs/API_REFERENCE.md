# API reference

Browser and API share an origin. Prefix all paths with `/api/v1`. Production disables interactive API documentation. In development it is available at `/api/v1/docs`. Use `GET /health` on the frontend and `GET /api/v1/health/live`, `GET /api/v1/health/ready` for generic backend responses.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | /auth/login | Email/password, returns identity and CSRF token with session cookie |
| GET | /auth/me | Session identity and CSRF token |
| POST | /auth/logout | Revoke session |
| POST | /auth/change-password | Change password, revoke previous sessions, return new identity |
| GET | /workspaces | Current workspace and role |
| GET, PUT | /profile | Read or replace current candidate profile |
| GET, PUT | /settings | Read or replace typed general settings |
| GET | /credentials | List masked credentials |
| PUT, DELETE | /credentials/{provider} | Replace or remove encrypted value |
| GET, POST | /files | List or upload a PDF (multipart field `file`) |
| GET, DELETE | /files/{id} | Download or delete owner file |
| GET | /executions | List owner executions |
| GET | /executions/{id} | Read owner execution |
| GET | /status | Basic authenticated system state |
| GET, POST | /users | Administrator list or create accounts |
| PATCH | /users/{id} | Administrator update another member’s role and status |
| GET, PUT | /schedules | Administrator read or update diagnostic schedule |
| GET | /audit-events | Administrator list workspace audit events |
| GET | /admin/system | Administrator detailed health |
| POST | /admin/diagnostics | Administrator queue a diagnostic (202 with run ID) |

Mutations require the matching Origin and `X-CSRF-Token` after login. List endpoints support `limit` and `offset` when results can exceed one record. Errors use `error.code`, `error.message`, and backend-generated `error.correlation_id`, also available in the `X-Correlation-ID` response header. Validation failures can include field errors.

## Phase 02

All paths below are under `/api/v1` and use the existing authenticated session and CSRF conventions.

| Path | Methods | Purpose |
| --- | --- | --- |
| `/profile/completeness` | GET | Read onboarding, policy, verification and provider readiness |
| `/profile/export` | GET | Export editable profile information and references to private documents |
| `/profile/field-schemas` | GET | Read form schemas |
| `/profile/knowledge/{section}` | GET, POST | List facts or create a candidate-verified fact |
| `/profile/knowledge/{section}/{id}` | PUT, DELETE | Edit, verify, reject or supersede a fact |
| `/profile/cv` | POST | Upload a PDF or DOCX version with multipart field `file` |
| `/profile/cv/versions` | GET | List CV versions |
| `/profile/cv/{id}` | DELETE | Remove an inactive original |
| `/profile/cv/{id}/activate` | POST | Select an active master CV |
| `/profile/cv/{id}/extract`, `/profile/cv/{id}/parse` | POST | Queue extraction or parsing. Parsing requires `consent` |
| `/preferences/{domain}` | GET, PUT | Read and save an independent configuration domain |
| `/preferences/versions` | GET | Read revision history metadata |
| `/preferences/interpret` | POST | Queue a preference proposal with explicit consent |
| `/integrations/ai/provider` | GET, PUT, DELETE | Manage the active provider and masked credential |
| `/integrations/ai/provider/test` | POST | Test model listing or validate a manually selected model using its metadata endpoint |
| `/integrations/ai/usage` | GET | Read the most recent inference attempts |
| `/executions/{id}` | GET | Read asynchronous results |

Policy domains include jobs, instructions, professional-scoring, professional-threshold, language-policy, documents, automation, sources, ai-routing, ai-budgets, and onboarding.

## Phase 03

Paths use the existing `/api/v1` prefix, authenticated session, and CSRF headers for changes.

| Path | Methods | Purpose |
| --- | --- | --- |
| `/jobs`, `/jobs/{id}` | GET | Filtered vacancy list and detailed history with current stage inputs |
| `/jobs/import-url`, `/jobs/import-description` | POST | Logical job and source import |
| `/jobs/import-alert` | POST | Paste text, HTML or decoded email source |
| `/jobs/import-previous-application` | POST | Import separately completed application history |
| `/jobs/import-history` | GET | Read paginated import receipts |
| `/jobs/{id}/edit`, `/jobs/{id}/applied` | POST | Edit a stored vacancy or add a previous application marker |
| `/jobs/{id}/skip`, `/jobs/{id}/restore`, `/jobs/{id}/request-assessment` | POST | Set candidate review state |
| `/jobs/{id}/refresh`, `/jobs/{id}/separate` | POST | Queue authorized feed refresh or separate one listing |
| `/jobs/{id}/versions/{version_id}` | GET | Read a persisted source JD revision |
| `/jobs/duplicates` | GET | List potential duplicates |
| `/jobs/duplicates/{id}/confirm`, `/jobs/duplicates/{id}/reject` | POST | Resolve a duplicate proposal |
| `/job-sources`, `/job-sources/validate` | GET, POST respectively | List capabilities and validate an authorized public board |
| `/job-search-queries`, `/job-search-queries/{id}` | GET, POST, PUT, DELETE as applicable | Create, edit and archive search queries |
| `/job-search-queries/{id}/run` | POST | Run an enabled query |
| `/discovery/configuration`, `/discovery/configuration/{domain}` | GET, PUT respectively | Configure sources, schedule and bounded resources |
| `/discovery/run`, `/discovery/runs/{id}/cancel` | POST | Queue or cancel discovery |
| `/discovery/runs`, `/discovery/runs/{id}`, `/discovery/statistics` | GET | Read run reports and readiness metrics |

## Phase 04

Paths retain candidate authorization and the `/api/v1` prefix.

| Path | Methods | Purpose |
| --- | --- | --- |
| `/assessments/settings` | GET, PUT | Consent, automatic assessment, and run limits |
| `/assessments/run`, `/assessments/batch` | POST | Queue selected or filtered pending work |
| `/assessments/runs`, `/assessments/runs/{id}` | GET | Read progress and partial failures |
| `/assessments/runs/{id}/cancel` | POST | Cancel queued or cooperatively stop running work |
| `/jobs/{id}/assessment`, `/jobs/{id}/assessment-history` | GET | Read current and historical decisions |
| `/jobs/{id}/requirements`, `/jobs/{id}/language-eligibility`, `/jobs/{id}/eligibility-gates` | GET | Read stage evidence |
| `/jobs/{id}/assess`, `/jobs/{id}/reassess`, `/jobs/{id}/recalculate-eligibility` | POST | Reuse or refresh AI evidence, or evaluate cached inputs without AI |
| `/assessment-reviews`, `/assessment-reviews/{id}` | GET | Read review items |
| `/assessment-reviews/{id}/resolve` | POST | Record a review, skip, or correct unresolved language interpretation |
| `/qualified-jobs` | GET | Read current qualified vacancy handoffs |
| `/assessments/statistics`, `/assessments/cache-statistics` | GET | Read observed attempts, cache reuse and cost estimates |

## Phase 04.1

- `/integrations` lists and creates provider instances. `/integrations/{id}` reads, updates and archives. Instance operations include `/test`, `/enable`, `/disable`, `/usage`, and `/credentials` deletion.
- `/integrations/mcp/{id}/tools` inspects schemas using the configured connection. The instance test calls a configured search mapping.
- `/integrations/gmail` reports the trusted callback and connection overview. Instance routes include `/connect`, `/disconnect`, `/labels`, `/sync`, and `/sync-history`. `/integrations/gmail/callback` consumes the single-use browser-bound state.
- `/geography/countries`, `/geography/cities`, `/preferences/locations`, and `/discovery/location-plan` expose search geography and deterministic query expansion.
- `/discovery/providers`, `/discovery/providers/{id}/run`, `/discovery/usage`, and `/discovery/provider-statistics` expose the authorization and usage ledger.

## Prepared documents

Authenticated routes under `/api/v1` include `POST /jobs/{id}/documents/prepare`, `POST /documents/batch-prepare`, `GET /documents/runs`, run detail and cancellation, `GET /documents/statistics`, `GET /documents/templates` and `GET|PUT /documents/writing-style`. Document versions expose detail, comparison, download, edit, approval and rejection under `/documents/versions`. Package list, detail and handoff live under `/application-packages`. Mutations use the usual CSRF header.

## Applications and controlled browser

Authenticated endpoints include provider capabilities, package destinations, and `POST /jobs/{id}/applications/prepare`. The `/application-executions` collection provides list, detail, screening response, validation, approval, cancellation, submission, confirmation recovery and event history. `/browser/settings` and `/browser/sessions` expose the fixture review lifecycle, ticket issuance, frame, input and profile deletion. Existing authorization and CSRF requirements apply. Frames and input additionally require a short-lived access ticket.

## Phase 06.1

`POST /application-executions/{id}/submit` returns HTTP 202 and the execution ID for controlled submissions. Poll the existing execution endpoint for progress. The cancel endpoint can cancel queued work before an attempt. `POST /browser/sessions/{id}/restart` reopens a stopped or expired fixture profile for its owner. Clients must request a new access ticket.

Phase 07 adds `GET /api/v1/agent`, `PUT /api/v1/agent/settings` and `POST /api/v1/agent/control/{action}`. Controls include `activate`, `pause`, `resume`, `stop`, `emergency-stop`, `discover`, `gmail` and `process`. Read `/api/v1/agent/action-required`, `/api/v1/agent/events` and `/api/v1/agent/browser-capacity` for current interventions, recent application events and aggregate browser availability.

Phase 08 adds `/api/v1/recruitment/events`, event association and provider reconciliation routes, per-application timelines and outcomes, `/sync/{integration_id}`, and `/analytics` under the recruitment prefix. The same prefix exposes Telegram settings, pairing, test notification and notification history.
