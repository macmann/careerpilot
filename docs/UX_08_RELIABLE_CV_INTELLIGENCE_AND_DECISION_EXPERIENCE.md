# UX-08 reliable CV intelligence and Decisions

## Implementation

- Guided setup can enqueue a consented parse immediately after upload. The worker extracts missing text locally and stores it before inference. A candidate can also keep the CV, configure AI and start later. The same CV version can be retried after a recoverable failure. Setup shows persisted stages, section counts, evidence review, recovery actions and a support reference.
- Small CVs use one request. Longer documents use bounded sections and line or paragraph boundaries. Each response is validated against that section and saved in a private checkpoint. Final suggestions are consolidated and deduplicated in one transaction. Candidate verification still controls which facts enter matching. Existing verified facts remain reviewable and intact. Partially completed or failed analysis on the active CV keeps setup and unattended matching from claiming readiness. The rule flags some suspiciously sparse results. It cannot prove the model captured every role or responsibility.
- The worker serializes AI budget checks and usage accounting. A timeout can receive one retry per section subject to the same budget, remaining deadline and live authorization. Invalid credentials, invalid output and rate limits require intervention. The queue claim and cancellation checks protect final writes. A worker interruption is recovered after the existing watchdog marks it failed and the candidate retries. The request active at a hard worker stop may have been billed before usage could be persisted.
- The Decisions API groups missing descriptions and shared search faults and retains vacancy links. CV review and recovery also group related work. The inbox has priority ordering, search, filters, pagination and bounded selection for retry, using the existing discovery permission and workload gates. Document and submission approval stay individual. Group identities feed the existing count and notification paths. Resolution follows the underlying vacancy, document or profile state.

## Timeout investigation

The earlier CV task passed the model route timeout to the provider transport, defaulting to 45 seconds. The provider function's 15-second default applied to callers that omitted the argument. Celery's global 30-second default was overridden by the candidate worker's 185/195-second soft and hard limits. TCP setup, response headers, and body receipt shared an undifferentiated socket timeout. One full CV and all output schemas competed for a single completion. The previous default output cap was 2,000 tokens for models outside the GPT-6 family and 7,000 for GPT-6. Actual latency depends on model reasoning, available quota, response size and network conditions.

The new transport logs a connect, request write, response header or body read timeout where observable. The request has a monotonic budget and the worker recomputes it before calls. The default for CV analysis is 75 seconds per request, eight seconds for connection setup and 165 seconds for the whole worker invocation. Socket limits and process limits bound separate failure modes. DNS and header processing can consume time before the next deadline check. The Celery soft and hard limits remain in force. Default CV completion allowance is 4,000 tokens outside GPT-6 and 7,000 for GPT-6, on a smaller input. Routing can override these. If input is too large to finish in the deadline, use the saved checkpoint to resume.

The OpenAI SDK describes `max_completion_tokens` and JSON response formats. The developer documentation site returned HTTP 403 here. Availability, model-specific request behavior and latency remain unverified against a live project. No model is silently substituted. The production timeout phase remains unknown until a failing production run can be correlated with instrumented logs. [OpenAI Chat Completions SDK request types](https://github.com/openai/openai-python/blob/main/src/openai/types/chat/completion_create_params.py)

## Validation and measured results

The controlled long DOCX fixture contains 13,727 extracted characters spanning 2010–2026. Its four sections yielded two expected employment records with exact company, role, dates and responsibilities. For those two records the controlled comparison found zero omissions, duplicates or unsupported fields. The fixture injects structured responses and does not measure live model accuracy. The first run saved one section, then recorded two matching response timeouts at section two. The next run reused the completed section and finished in 698 ms. Local extraction and first stage preparation took 65 ms. The resumed extraction check took 28 ms. Across both attempts there were six requests, including two simulated timeout attempts. The four successful replies each reported 70 input and 40 completion tokens. Unknown costs were retained as unknown. These measurements do not estimate provider response times or real charges.

In a focused run, the operation `73de2e1a-45c2-408e-8085-cf43a58f9f65` appears in the queue, provider timeout and failed-run logs. Section 2 logged a 75-second request limit and attempt 1 followed by attempt 2. Simulated failures were injected immediately, so that log's duration does not measure 75 seconds. The evidence ZIP includes selected structured records generated by the tests. The 110-vacancy fixture groups the backlog into one missing-description action and keeps all 110 vacancy references private to the candidate.

## Deployment and rollback

Deploy the application services together through the existing Coolify topology. Preserve database, Redis, file volumes, keys and credentials. UX-08 adds no database migration or mandatory configuration variable. Use **Platform administration → Processing failures** for diagnostics and **Settings → CV analysis** for a personal model override. Older software ignores the extra run results and private checkpoint fields. For rollback, pause new CV processing and wait for or stop affected runs before restoring the preceding release.

## Owner acceptance

Use an authorized sandbox workspace and representative CVs with known employment, project and qualification facts. Measure omitted and unsupported information before verification. Test upload with consent, resume after logout, stop or retry after a genuine failure, inspect the matching inputs, and date the verified records. Check the action count for grouped blockers, scoped retry and notifications. Use the same support reference to confirm the API, worker and operator view agree. Measure provider latency, usage, worker memory and queue times on the target VPS. Production acceptance requires separate evidence from these local fixtures.

See the [production troubleshooting runbook](JOBROVO_PRODUCTION_TROUBLESHOOTING.md).

The final focused check measured the same 110-vacancy inbox at 726 ms through the local HTTP test client. It also checked that a scoped retry queues exactly one selected vacancy and refuses a different candidate’s vacancy. A separate local sample read the long CV in 30 ms and resumed in 193 ms. Both samples used controlled responses and shared local test resources.

### Browser and operational evidence

Local HTTPS Full QA passed 17 scenarios with 15 environment-dependent scenarios blocked. Three separate authentication runs passed. The first local browser attempt rejected the disposable certificate. The successful harness pinned the temporary server key for Chromium and supplied the temporary CA to the HTTP test client. No production trust or security configuration was changed.

The local browser exercised the guided PDF upload, injected a response timeout, resumed the same CV, confirmed suggestions and recovered an authorized vacancy description. A separate scenario exercised search and preparation after logout. Screenshots include light and dark states at 390, 1280 and 1440 pixels for onboarding and operator diagnostics, plus expanded vacancy groups. The operator view was checked using a newly seeded disposable platform administrator.

Full QA timed scenarios totaled 50,028 ms and recorded a runner peak of 139,848 KiB RSS. A solo worker process sampled during local QA used 134,568 KiB RSS. These are local process measurements, not VPS capacity estimates. The full benchmark and request ledger summaries are in the evidence archive.

### Regression runs

The full backend run passed 335 tests with 15 conditional skips. The isolated private-browser suite passed all 15 conditional cases. The overlapping focused run passed 101 with two private-runtime skips. The final UX-08 test file passed all seven tests, including malformed output and credential/content redaction. The matching benchmark retains 50 cases. All five high-professional-match language controls remained blocked by the mandatory language gate. The cross-source benchmark retained 42 expected results.

TypeScript, ESLint, Ruff, production build, Alembic upgrade and schema check, and both Coolify Compose topology checks passed. The test suites ran against disposable PostgreSQL and Redis. External provider calls and job submissions were simulated or excluded.

Chromium passed all 14 workspace checks on the final rerun. The earlier workspace run exhausted repeated fixture sign-ins. The rerun reused an authenticated test session while leaving production rate limits in place. The three end-to-end and visual scenarios passed on the updated build. Historical decision counts, both Easy settings checks, the post-logout search journey and the separately seeded administrator diagnostics check also passed. The administrator test initially attempted to use credentials created later in the suite. It now takes explicit disposable administrator credentials.
