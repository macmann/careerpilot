# Phase 11.7 production acceptance

**Decision — VALIDATION PENDING — REQUIRED EVIDENCE UNAVAILABLE.** The verified release baseline is GitHub `main` at `be71e3ec79475cd5b27b8e1055ebeb5793ff4e5f`. Its Git tree matches Phase 11.6 commit `105a8c36319dc8554a27bbe3f8761dc0baf4017b`. This is a repository revision, and the deployed revision is unknown. The repository migration head is `0020_qa_peer_workspace`. This review changes only documentation.

## Infrastructure and defect status

| ID | Actual result | Release impact |
| --- | --- | --- |
| DEP-116-01 | Open. The workspace filesystem reported 88 MiB available (100% utilization). Docker 29.9.2 uses VFS and reported 3.747 GB of images, 1.477 GB of local volumes and 3.14 GB of build cache, with 6.096 MB of reclaimable build cache. Direct filesystem inspection of the daemon's storage path was denied. Phase 11.6's backend, frontend and QA image builds failed with storage exhaustion. | Production build and runtime evidence is pending. With the previous failures and no demonstrated build headroom, builds were not retried. Use the existing runbook on the approved host. |
| DEP-116-02 | Open. The configured proxy returned HTTP 403 to CONNECT for both `/health` and `/api/v1/health/ready`. Curl received no origin response (`000`). No administrator-supplied deployment evidence or authorized target access was available. | The probe gives no evidence about JobRovo's health. Obtain sanitized host evidence and reports instead. |
| APP-116-01 | Closed in Phase 11.6. A mandatory Scrum certification attachment request previously went unrecognized. The matching fix and passing regression are present in the identical baseline tree. The isolated test checks relevant attachment selection, approved ZIP contents and manual handoff. | No open defect for that case. No new application defect was established during this review. |

## Follow-up production health evidence

**DEP-117-01 — QA runner health timeout.** The administrator observed a runner active for approximately four days, an existing Redis heartbeat, and 7,929 consecutive Docker health failures with a five-second timeout. The same probe exited 0 in 12.600 seconds when allowed 20 seconds. The recurring probe launched Playwright to print its version after importing the application database and QA modules. That probe exceeded the Docker cutoff even though the runner remained active.

Phase 11.7.1 keeps the build and startup runtime checks and replaces the periodic Playwright invocation with a bounded Redis check of the expiring startup lease. The production container must be redeployed and verified before closing DEP-117-01 on the target. All 19 targeted QA tests passed. The backend suite reported 146 passed and 15 private-fixture skips. The 20 native probe timings ranged from 0.314 to 0.617 seconds, with a 0.371-second median. The complete production acceptance evidence listed below is still pending. [Phase 11.7.1 fix and verification](PHASE_11_7_1_QA_HEALTHCHECK_FIX.md)

## Production authentication follow-up

**QA-117-02 — session QA failure.** The administrator confirmed the Phase 11.7.1 deployment and healthy QA runner with zero consecutive health failures. On December 15, 2026, Full QA run `db6778db-b7ea-477c-aaf2-db7d3c4edd0c` recorded 16 passes and one session failure, with 15 expected prerequisite blocks. The generic assertion did not identify a step, so the exact production cause remains unresolved. Phase 11.7.2 adds safe step-level reporting and retains the security assertions. The deployed revision displayed `unknown`. Obtain revision evidence and repeat the session check on the patched deployment before accepting the authentication release gate. [Investigation and production verification](PHASE_11_7_2_AUTHENTICATION_QA.md)

## Worker and scheduler health follow-up

**DEP-117-03 — worker and scheduler probe timeouts.** At revision `962913a55fe28b4ce1616cfeb5a0648f6cc8d0b3`, the administrator reported successful image builds and migration exit 0. The worker reported ready, but Coolify stopped deployment after Docker health checks timed out. The scheduler initially remained Created, then dispatched normally after being started manually. Both legacy probes exited 0 with a wider deadline and took 7.399 seconds (worker) and 8.727 seconds (scheduler), versus six seconds allowed by Docker. Phase 11.7.3 replaces both probes with the bounded Redis implementation and uses process-generation readiness. Its target redeploy is pending. The authentication scenario remains a separate production acceptance gate. [Service health fix and target verification](PHASE_11_7_3_SERVICE_HEALTHCHECK_FIX.md)

## Baseline evidence carried forward

| Environment | Phase 11.6 result |
| --- | --- |
| Isolated backend | 136 passed, 15 private-fixture skips. Fresh PostgreSQL installation, upgrade and Alembic schema check passed. The PostgreSQL backup/restore and private-file rehearsal preserved the tested records and file bytes. |
| Private native browser fixtures | All 15 skipped cases passed separately. The suite exercised controlled API and Playwright paths, Browser Use, graphical sign-in and takeover. |
| Disposable HTTPS application | 13 workspace Playwright tests passed. Full QA recorded 17 PASS and 15 prerequisite-blocked of 32 planned, with 53.1% execution coverage. Production acceptance is assessed separately. |
| Build and Compose checks | Frontend lint, TypeScript, native production build and Compose rendering passed. Rendered Coolify configuration retained private networking, named volumes, resource limits and fixtures disabled. Production image builds remained incomplete. |

Repository identity and infrastructure probes are the new Phase 11.7 observations. The tests above are carried forward from Phase 11.6 on the identical tree. The [15-scenario prerequisite inventory](PHASE_11_6_PRODUCTION_READINESS.md#full-qa-prerequisite-inventory) remains the mapping between deployed, isolated and authorized live evidence.

## Mandatory acceptance gates

| Requirement | Relevant environment and supporting evidence | Actual result and remaining prerequisite | Release impact and administrator action |
| --- | --- | --- | --- |
| Exact release revision, images and service startup | Coolify revision, build logs and running image IDs. Local Compose rendering passed. | The administrator reported revision `962913a` and successful image builds. Target image IDs and complete Coolify startup on the corrected revision are pending. | Required. Apply the existing runbook and retain revision, image IDs and service status. |
| Migration, PostgreSQL, Redis and durable files | Isolated backup/restore and upgrade passed. Target migrate status, schema, data connectivity and volume identity checks are required. | The administrator reported migrate exit 0 and PostgreSQL/Redis startup. Verify the target head `0020_qa_peer_workspace`, service connectivity and persistent mounts on the next deployment. | Required. Check the target after a verified coordinated backup and authorized deployment. |
| Health, worker, scheduler and QA runner | Disposable HTTPS services and heartbeats passed. Target needs frontend and backend readiness, worker and scheduler heartbeat, and QA runner availability. | Target pending. Public probes were blocked by the proxy. The desired configuration is `APP_BASE_URL=https://jobrovo.online`, `QA_ENABLED=true` and `APPLICATION_FIXTURE_ENABLED=false`. Target values are unverified. | Required. Capture only these three non-secret values and scoped health/heartbeat results. Preserve current keys and datastore credentials. |
| Runtime isolation and document processing | Native English/German OCR and Chromium smoke passed. Dockerfiles specify UID 10001 for backend and QA, non-root frontend, and a QA runner with dropped capabilities in Compose. | Target pending. Verify actual UID, security options, resource limits, private connectivity, Chromium startup, Playwright dependencies including libatomic, and Tesseract `eng`/`deu` inside the deployed containers. | Required. Run the existing image and runtime checks and process synthetic document samples on the target. |
| Authentication, account provisioning and candidate isolation | Isolated backend tests and synthetic two-candidate disposable QA checked sessions, permissions, workspace records and private files. | Target pending. Provision two synthetic candidates, rotate temporary passwords and prove that another candidate's synthetic documents and records are inaccessible. | Required. Any confirmed cross-candidate disclosure blocks release. |
| QA Automation and private reports | Disposable Full QA and controlled report ownership/replay tests passed within their respective scope. | Target pending. No production Smoke, Full, Authentication/Security, Multi-user Isolation, Document Processing or applicable failed-test rerun report was available. | Required. Return sanitized summaries for the deployed revision. Report each suite's pass count, planned coverage and prerequisite blocks separately. |
| Discovery, assessments, verified evidence and package approval | Controlled provider, OCR, eligibility and document tests cover relevant individual steps. The isolated manual workflow verifies qualification, mandatory attachments, exact package approval and manual handoff. | Target journey pending. Run onboarding, master CV and supporting uploads, local extraction, verification, preferences, discovery, assessment, independent language gate, generation, exact approval, download and manual handoff. Include authorized integration steps and check usage and analytics attribution to each synthetic account. | Required for supported core use. Validate shared AI and configured providers under separate authorization. Retain the manual-only boundary. |

Use the [Phase 11.6 deployment, backup and verification runbook](PHASE_11_6_PRODUCTION_READINESS.md). A deployed suite can legitimately leave isolated and authorized-live checks blocked. Release acceptance uses the applicable evidence for each mandatory gate.

## Live integrations

No live provider call was made in Phase 11.7. The target's configured providers and test authorizations are unknown. Mark an optional service outside the accepted scope if it is disabled. A pending optional integration alone does not block unrelated functionality.

| Integration | Evidence still needed if enabled |
| --- | --- |
| Shared OpenAI or compatible inference | Approved test account and spending ceiling, scoped shared-provider setup, authorized synthetic extraction and assessment, model and usage attribution, and bounded failure/budget evidence. Candidate-side AI keys remain unnecessary. |
| Gmail | Authorized synthetic mailboxes, OAuth callback and separate mailbox/cursor evidence, read-only job and recruitment synchronization, and consent/revocation results. |
| Discovery providers | Authorized accounts or public board scope, request limits, bounded search or feed retrieval, provenance, independent histories and deduplication. |
| Telegram | Authorized bot and recipients, one bounded test delivery to the expected chat, and candidate isolation evidence. |
| Remote MCP discovery | An explicitly configured and authorized endpoint, mapped discovery scope, request limit and a bounded retrieval with attributable provenance. |

Use the [Phase 11.6 authorized provider procedures](PHASE_11_6_PRODUCTION_READINESS.md#authorized-live-integration-checklist).

## Phase 12 boundary

| Existing reusable capability | Gap before any authorized real-world execution |
| --- | --- |
| Browser Use preparation and deterministic Playwright | Current execution is controlled-fixture scoped. Each production destination needs documented employer or provider authorization and an approved test account. Provider-specific form, required-answer, document and receipt behavior must be validated in an authorized test environment. Unsupported destinations use manual handoff. |
| Persistent profiles, live observation and human takeover | The private browser worker, profile storage and same-origin ticketed stream are fixture-verified. Production needs an independently validated private browser service, isolated profile credentials and storage, resource ceilings and access controls. Return of control checks the destination and requeues preparation. Direct continuation from an arbitrary in-flight browser state is unsupported. Real authentication checkpoints need authorized validation. |
| Durable execution queue, independent approval manifests and duplicate prevention | Existing policy, eligibility, current manifest and attempt controls are reusable. Validate their behavior for each permitted destination and its identity model before any production execution. Maintain separate preparation and submission authorization. |
| Controlled submission verification and uncertain outcomes | Fixture receipts bind execution, vacancy and artifact identity. No equivalent verified live receipt contract is established. A destination needs authorized confirmation and reconciliation evidence before automated execution can be accepted. Uncertain attempts remain paused for reconciliation. |

The browser worker and controlled fixtures are isolated from deployed acceptance. Phase 11.7 does not change application execution. See [unified browser execution](PHASE_06_4_UNIFIED_EXECUTION.md), [ATS capabilities](ATS_ADAPTERS.md) and [submission recovery](SUBMISSION_RECOVERY.md).

## Minimum administrator evidence

1. Confirm the approved revision. Follow the runbook on the authorized host and return a sanitized deployment summary with that Git SHA, the three image build outcomes and IDs, migration exit/head, service readiness and heartbeats, private volume/network checks, runtime dependency and UID/security results, and the three non-secret configuration values listed above.
2. Run the production QA suites and the two-candidate synthetic journey through manual handoff. Return sanitized QA report summaries with revision, suite, gate results and any failure/rerun IDs. Include the synthetic ownership and exact approved ZIP verification outcomes.
3. Identify only the enabled integrations in scope. For each, provide sanitized acceptance results or explicit permission for bounded testing, including authorized test accounts, request and spend limits and recipients as applicable. Keep tokens, keys, credentials, private records, inbox content and chat identifiers out of the evidence.
