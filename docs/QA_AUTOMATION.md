# QA Automation Center

In the self-contained Coolify application, deploy `docker-compose.coolify.yml` and let Alembic reach `0020_qa_peer_workspace`. Set `QA_ENABLED=true` to accept runs and set `DEPLOYED_REVISION` to the deployed commit if Coolify does not provide `SOURCE_COMMIT`. `APP_BASE_URL` must be the exact public HTTPS origin and the runner must be able to reach it with valid TLS. The usual API, scheduler and application worker retain their existing queues. The QA runner polls its own PostgreSQL queue and publishes an expiring health lease in Redis.

The runner has no published port, drops Linux capabilities, runs as UID 10001, and uses one Chromium session at a time. It shares the application database trust boundary because it must provision normal accounts and revoke sessions. Keep that container and its environment private. The default limits are 2 GiB and two CPUs, configurable through `QA_MEMORY_LIMIT` and `QA_CPU_LIMIT`. The process is killed as a group when cancelled or timed out. A returning runner marks abandoned executions interrupted and revokes their sessions. The default run timeout is 900 seconds, configurable through `QA_TIMEOUT_SECONDS` up to 3,600 seconds.

1. Sign in as an administrator and open **Administration → Debug → QA Automation**.
2. Run Full QA, Smoke Tests, or a selection of modules. Select a retention period of 1–90 days before starting.
3. Review progress, cancel if necessary, and select the run in execution history. Reports are available as HTML, JSON and Markdown. Failed browser checks can include masked screenshots. Terminal runs show an in-app notification. Telegram is opt-in per run and uses the requesting administrator's existing paired chat and notification settings.
4. Preserve the private `qa-artifacts` volume across redeployments. The API mounts it read-only and requires administrator access to the run's workspace. Expiry removes the report and its screenshot directory. Disable the runner by setting `QA_ENABLED=false` and redeploying. Allow active runs to finish or cancel them first.

The runner generates random credentials in the child process, writes only password hashes to PostgreSQL, uses normal browser login and never logs browser storage state or exception bodies. The automation restricts browser requests to the configured origin. On termination it revokes sessions and disables the synthetic workspace and its accounts. Synthetic database rows remain quarantined for audit and future cleanup. No QA action contacts an employer, recruits a user, resets the database, or enables the controlled submission fixture.

For the current catalog, release gates, isolated suites, replay and validation, see [Phase 11.5 functional QA](PHASE_11_5_FUNCTIONAL_QA.md).

## Phase 11 baseline requirements traceability

| Area | QA coverage |
| --- | --- |
| Authentication, temporary password, revocation | Signed-out navigation, browser login, password change, logout, and revoked-session denial |
| Authorization and API validation | Standard user denied QA access, synthetic admin recursion denied, missing CSRF rejected, and workspace-scoped QA report access tested by API regression |
| Candidate profile and CV validation | Verify synthetic profile persistence and missing file rejection. Verified facts, valid uploads, version activation, and document workflows remain covered by development suites only |
| Discovery and deduplication | Import synthetic descriptions twice, check canonical identity, and verify city and search filtering |
| Assessment and mandatory language | Consent and batch size boundaries. Provider-backed assessment and language gate end-to-end testing blocked |
| Analytics, UI and worker | Empty real and fixture cohorts, mobile drawer keyboard controls and dark mode, public readiness and authenticated worker heartbeat |
| Document generation, approval and application execution | Blocked in deployed QA pending an isolated provider and allowed fixture. Existing development tests remain separate |
| Scheduler, operations, data persistence and audit | Health and persisted synthetic profile/jobs checked. Real scheduled execution, crash injection and shared audit mutations are outside the deployed suite |
| Gmail, Telegram, model routing, AI usage and budgets | Live scenarios blocked until dedicated credentials, limits and recipient authorization exist. Optional Telegram QA completion uses the existing configured delivery mechanism |
| AI-assisted exploratory testing and defect analysis | Opt-in defect suggestions use the requesting administrator’s configured provider and monetary budget. Exploratory live testing remains unavailable.|

Reports contain controlled messages, pass counts, per-scenario elapsed time and Python runner peak RSS. The RSS value excludes browser processes. Console and network diagnostics are captured as counts, and raw traces and request details are omitted. Run the existing private fixture and API regression suites separately for coverage outside the deployed catalog.

Opt-in AI analysis runs only when a deterministic scenario fails. It sends fixed scenario identifiers and expectations to the requesting administrator's configured provider, uses one request with a 500-token output ceiling and 15-second deadline, and records usage through the existing budget accounting. It requires a priced model and a monetary budget. Review its output as a suggestion. The original assertions remain authoritative.

## Phase 11 verification

Four QA backend tests passed against an isolated fresh database. They exercised Alembic upgrade and schema consistency, role and workspace access, the single-run guard, cancellation, temporary account revocation, retention and mocked bounded AI analysis. Ruff, frontend lint, TypeScript, the Next.js production build and Coolify Compose rendering passed. The local Docker filesystem lacked capacity for a clean Chromium runner image build. Runner startup, browser orchestration against the deployed URL, and live Telegram delivery still require deployment verification.

## Phase 11.1 runtime verification

The QA image installs Debian's `libatomic1` alongside Chromium and Liberation fonts. Its build checks the bundled Node driver with `ldd` and runs `python -m playwright --version` as UID 10001. With QA enabled, the runner opens a local Chromium smoke page before publishing its readiness lease. Phase 11.7.1 keeps the driver check at build and startup. The recurring Compose health check verifies the current startup lease in Redis.

To run the same browser smoke check on a built image through the QA service's user and security configuration, use the existing Compose project and environment:

```sh
docker compose -f docker-compose.coolify.yml run --rm --no-deps qa-runner python -m app.qa_runtime
```

Migration `0017_qa_runtime_diagnostics` adds structured diagnostics. Reports may include the child exit code, the last known failure stage, and a fixed diagnostic message. Raw subprocess output is never written to reports. Failures before the runner accepts work appear in the runner's startup log.

Revision tracking uses the explicit `DEPLOYED_REVISION` commit when supplied and falls back to the commit baked into the backend image at build time. Coolify's `SOURCE_COMMIT` and an explicit `DEPLOYED_REVISION` are both forwarded as build inputs. If the deployment does not expose a source commit, provide its Git SHA explicitly. Existing reports retain their original revision strings.
