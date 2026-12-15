# Phase 11.7.2 authentication QA investigation

## Production evidence

The administrator reported that Phase 11.7.1 was deployed successfully. Seven running services were healthy, Alembic reported `0020_qa_peer_workspace`, and the QA runner was healthy with zero consecutive failures.

On December 15, 2026, run `db6778db-b7ea-477c-aaf2-db7d3c4edd0c` planned 32 scenarios. It executed 17, with 16 passed, one failed and 15 prerequisite-blocked. Executed-test pass rate was 94.1% and execution coverage was 53.1%. Release readiness was false. The subprocess exited 0, which describes the runner process rather than the result of its assertions.

Only `session` failed. It took 17,439 ms and reported an application assertion with severity major and the generic text “Check did not complete (AssertionError).” The report contained zero console errors, zero failed requests and no private screenshot. Other authentication, CSRF, authorization and two-workspace isolation checks passed. The 15 prerequisite blocks are expected.

## Root cause and correction

The exact production assertion remains unresolved. The old scenario represented browser expectations and application assertions with the same generic failure. Neither the duration nor the console/request counters identify the step. The 11.7.1 health result is independent of the session QA failure.

Source review confirms that temporary workspace administrators have a workspace role with no platform authority. The browser's temporary-password screen is driven by the authenticated identity. The password endpoint updates the stored hash and mandatory-change flag, revokes prior sessions, and issues a new cookie and CSRF token. The frontend replaces its identity after a successful password response. The logout endpoint deletes the active session server-side and expires the browser cookie.

The scenario now starts observing the exact login and password-change POST responses before clicking. It verifies HTTP success, waits for the mandatory form and the dashboard as separate steps, then reads the current identity and CSRF token. It checks workspace role, mandatory-change state and absence of platform authority independently. Platform QA requires HTTP 403. The old session cookie is tested in a separate synthetic browser context after password replacement. The current cookie is checked independently after logout, so client-side cookie removal alone cannot satisfy server-side revocation.

Failures include a step ID, fixed expected text and a bounded actual value. HTTP failures include numeric statuses. State failures include only the permitted role, boolean or a fixed missing/unexpected label. Browser interaction and readiness failures have their own classification, with suppressed raw exception text. The existing private screenshot capture remains best effort on the application origin and masks input surfaces. Requests, passwords, cookies and CSRF values remain outside output. The QA report displays the step in Markdown, HTML and JSON. No timeout or product authentication policy changed.

| File | Change |
| --- | --- |
| `backend/app/qa_scenarios.py` | Explicit session checkpoints, sanitized evidence, response synchronization and independent server-side revocation assertions. |
| `backend/app/qa.py` | Failed step in human-readable reports. |
| `backend/tests/test_foundation.py` | Assert persisted mandatory-change state, rejection of the old password, and rejection of the old and logged-out session cookies. |
| `backend/tests/test_qa.py` | Cover failed-step metadata and report rendering. |

## Deployed revision traceability

The production report and backend image both show `unknown`. The QA report resolver accepts a Git SHA from runtime `DEPLOYED_REVISION` and falls back to the baked `/app/.build-revision`. The Coolify Compose file forwards `SOURCE_COMMIT` and `DEPLOYED_REVISION` as build arguments, and uses the latter with a `SOURCE_COMMIT` fallback at runtime. The Dockerfile writes the resolved argument at build time. An unknown baked value indicates the build did not receive a usable revision. The historic output alone does not establish why Coolify omitted it.

In Coolify, select the exact commit from the deployment record. Verify that `SOURCE_COMMIT` resolves to that SHA in the Compose build. If the deployment does not inject it, set `DEPLOYED_REVISION` to that exact SHA in the resource's build and runtime environment, rebuild backend and QA, and redeploy from that same revision. Refresh an explicit override on subsequent deployments. Check both images' `/app/.build-revision` and the next QA report. Leave the revision unknown if the actual deployed source cannot be established.

Use the Compose project label for the deployed resource to identify the two container IDs. Compare these outputs to the full Git SHA in Coolify's deployment record before running QA:

```bash
docker exec "$BACKEND" cat /app/.build-revision
docker exec "$QA" cat /app/.build-revision
```

## Verify on production

1. Deploy the approved revision using the existing Coolify runbook. Preserve QA limits, fixtures disabled, and the canonical HTTPS origin. Confirm runner health, schema head and revision.
2. In **Administration → Debug → QA Automation**, use **Re-run this check** on the failed `session` result or run the Authentication and Security preset if the report expired. On success, run Full QA and record executed versus prerequisite-blocked scenarios.
3. If the check fails, retain the sanitized run ID, deployed SHA, failing step, expected/actual, classification and whether private evidence was available. Keep screenshots within the authorized QA report viewer. Production acceptance remains pending until the session check passes on the target.

[Existing production deployment runbook](PHASE_11_6_PRODUCTION_READINESS.md#build-deploy-and-verify)

## Local validation

The investigation started from GitHub `main` at `8d1d7b9edfe952ddecf33fb6127706a7c27e4ffd`. Tests ran on disposable PostgreSQL and Redis and a local HTTPS reverse proxy with the production authentication settings. Chromium started, and Full QA passed all 17 executable scenarios with the expected 15 prerequisite blocks. The session scenario completed in 2.046 seconds in that run. The local run did not reproduce the VPS failure. These tests did not simulate VPS load or WAN conditions.

- Three additional Authentication-only QA runs passed the session scenario with fresh synthetic identities. Controlled HTTP and browser expectation failures emitted separate classifications and did not reveal the synthetic diagnostic sentinel.
- All 27 targeted authentication, report and QA runtime tests passed, including explicit server-side revocation, stale CSRF, password replacement and old password rejection. Ruff passed.
- Docker images and the patched production target were not validated in this workspace. Production acceptance is still pending.
- The broad backend regression reported 146 passed and 15 private-fixture skips. The added report test was included in the targeted run. Frontend lint, TypeScript, the production build and all 13 workspace Playwright tests passed.
