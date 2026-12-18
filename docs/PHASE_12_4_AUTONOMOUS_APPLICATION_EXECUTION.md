# Phase 12.4 — Applicant-side execution and delegation

## Scope and evidence

Based on main 23ba2a6ed4aa1f598e75e80d0e7fa05e387d5f77. **The personal-use MVP is blocked.** No employer has supplied written permission, a test tenant or a confirmed applicant form and receipt contract. The direct-employer adapter implements a proposed native HTML contract. Its exact routes, markup and success response are local test assumptions. No claim is made that any existing employer implements them. No employer was contacted for an application.

| Capability | Implementation | Local test | Provider sandbox | Production | Default |
|---|---|---|---|---|---|
| Lever EU supervised API | Employer key, one reviewed job | Simulator | None | None | Off |
| Direct employer HTML | Accountless GET, isolated form validation, multipart POST | Intercepted transport and actual Chromium | None | None | Off |
| Delegation and durable authorization | Direct employer only | Disposable scheduler and worker tests | None | None | Off |
| Uncertain delivery | Committed attempts and non-sending reconciliation | Missing and mismatched evidence | None | None | No retry |
| Flexible questions, multi-step forms, challenge input | Existing controlled providers | Synthetic only | None | None | No external grant |
| Live ATS scripts, authentication, cookies and general browser access | Unavailable | Denied | None | None | Disabled |

### Selection and permission

The [Lever Postings API](https://github.com/lever/postings-api#apply-to-a-job-posting) documents employer-authorized writes. Its public apply link provides no automation grant. [Greenhouse](https://developers.greenhouse.io/job-board.html) and [Personio](https://developer.personio.de/docs/recruiting-api) have hosted applicant journeys and separate recruiting integration interfaces. Requests for both documentation sites returned HTTP 403 here. Current terms, employer customizations, permitted browser operations and acknowledgement semantics could not be established. There is no assumed permission to replay their private endpoints. Provider-specific authentication, custom fields, consent or challenges require manual completion. Keep all three hosted families on manual handoff. Lever API authorization remains independent.

A direct employer can explicitly approve a normal form without distributing an employer key. The operator must independently verify ordinary applicant access, terms, the precise vacancy, city, job conditions, language requirements, non-mutating reads, permitted fields, no automatic uploads, allowed frequency, permission expiry and a reliable receipt. A registry reference records the operator's finding. JobRovo cannot authenticate that evidence or monitor its expiration. The operator must disable the destination when it lapses. The registry uses exact pages and hashes, so extending to a new vacancy currently requires administrator review and fresh candidate confirmation. This is a material scaling limitation for ordinary applicants.

## Connectivity and action boundary

Only the optional private deployment supplies the socket and applicant flags. The FastAPI process and existing worker use an in-process broker. No new daemon or proxy port. A connection uses HTTPS port 443, one ASCII host, an operator-pinned public IPv4 literal and the original hostname for SNI, certificate verification and Host. No DNS resolution of untrusted names, proxy environment, redirect following, cookies, forwarded headers or credential inheritance. The only path is /jobs/{slug}/apply. Queries, encoded segments, alternate hosts, userinfo, fragment and alternate ports fail validation. Reject non-200, cookie-setting, refresh, location, compression, mismatched MIME or oversized responses. The whole operation is limited to seven seconds with three-second component timeouts, 128 KiB UTF-8 HTML and a multipart body below 4 MiB. Redis limits reads to one per second and writes to one per 15 seconds across this deployment. Require stricter provider limits before onboarding any destination which needs them.

The broker verifies the complete GET body SHA-256 against the registry before handing it to the private runtime. The signed, expiring, single-use Unix-socket command binds the entire payload hash. Only verified name, email and one re-read, checksum-verified approved CV enter the ephemeral context. The runtime has no document store mount. A single runtime lock excludes live display sessions. The browser retains network_mode none, the launcher socket filter, Chromium sandbox, non-root user and dropped capabilities. Playwright fulfills one main document from memory. Scripts, frames, dependencies, service workers, downloads and actual form navigation are denied. A fresh context fills the form, stages an in-memory file and checks native validity. The browser closes before release. At no point can a click send data. Only the worker reconstructs the approved native multipart fields after attempt commit.

The controlled contract requires exactly one same-page multipart POST form, the required name text field, email input and resume file input in order, and one unnamed submit control. Labels are Full name or Vollständiger Name, Email or E-Mail, CV or Lebenslauf. See backend/tests/test_applicant.py for the test HTML. Extra questions including legal declarations, an altered hash, script-dependent behavior, hidden inputs, unknown actions, password or verification prompts fail closed. Browser Use retains its existing bounded controlled tools. No model interprets live forms in this pilot. There is no external JavaScript, dependency graph, multi-step navigation, live takeover, login, CAPTCHA handling or credential persistence. The Phase 12.3 digit-only intervention has no external capability. Use manual handoff for unsupported workflows. Never infer salary, relocation, work rights or screening answers.

## Delegation and orchestration

Discovery, canonical merging, assessment and document preparation retain their original scheduler and budgets. The application stage ranks known authorized Lever API links first, then registered direct links, then manual handoff. API approval remains individual. The underlying application manifest remains manual-compatible. The approval source distinguishes applicant-supervised, applicant-autopilot, lever-supervised and controlled fixtures. Submitted or possibly sent applications cannot switch methods. Existing unique active vacancy and destination indexes still apply.

Settings → Agent policy retains all legacy modes. For the pilot save supervised mode, schedule and limits, leave fixture authorization off, and review the separate Autopilot delegation. No AI proposal or search preference can authorize delivery. The review binds the candidate, current version, platform registry revision, exact matching destinations, address, role, German city, employment type, minimum score, daily and pending caps, operating days and hours. Both transfer and submission require affirmative consent. Registry edits invalidate the basis. Changing agent settings, stopping or explicit revocation withdraws delegation. Pausing blocks future work. One selected role and city, DE only, unrestricted verified German work rights, mandatory language pass, approved CV only, no reusable screening answers, no additional model spending and in-app Decisions are fixed pilot constraints. Existing budgets and notification settings remain separate. The suggested five daily slots are adjustable within candidate and platform ceilings.

The scheduler advances only agent-managed prepared jobs. A busy browser waits for another tick. Unexpected preflight failures create a durable intervention. A stage reservation and per-application approval record are written with queued state. The existing outbox dispatches Celery work. Approval binds the policy revision, canonical job, manifest and eligibility, evidence fingerprint, full field set, page digest and shape, file identity, destination, operation flags and 30-minute expiry. The worker reopens the form, revalidates the candidate, execution settings, schedule, work rights, language, professional threshold, budget, destination, policy version and exact artifact. Candidate locking serializes the final attempt decision with configuration changes. Pending work, queued reservations and attempted transmissions count toward limits. A spent reservation is conservative even after revocation. A stopped agent cannot recall a committed transmission.

The sole accepted direct receipt is an exact main element containing Application received, the requested data-job slug and a bounded data-receipt identifier as shown in the test. No click, status code, redirect or model assertion proves success. Store the reference, timestamp, destination and submitted artifact metadata. A missing or malformed receipt, timeout or lost worker after commit requires reconciliation. The shared stale-attempt sweep moves abandoned attempts to uncertain. Duplicate delivery finds no queued authority. Reconcile only through independent evidence, retaining candidate attestation provenance. Simulator outcomes exist only in disposable databases. Never connect these databases to production reporting.

## Operations and UX-04

- GET and PUT /api/v1/platform/applicant manage the registry for platform administrators. In Browser infrastructure, enter a permission reference and up to 20 site records. Each includes url, title, employer, city, country DE, employment full-time or part-time and sha256. Inspection, supervised delivery and delegation are distinct.
- GET and DELETE /api/v1/agent/delegation read or revoke scope. POST /review under that path returns the exact basis. PUT confirms the matching version with both permissions. Existing configuration versions, events, stages, applications and audit records require no schema change.
- GET /api/v1/application-executions/{id}/method resolves current authority. GET /applicant under the execution reports availability. POST /applicant/review and /applicant/submit support supervised review and one transfer. An unavailable route never makes a credentialed API fallback.
- GET /api/v1/agent/action-required keeps existing scoped items and adds code, required_action, deduplication_key and continue_elsewhere. Application entries include application_id, job_id, employer, title, destination, state and href. UX-04 should refresh authoritative state on open, group related items, distinguish capacity waits from candidate actions and never derive a grant from a notification.
- Use docker-compose.coolify-browser.yml generated by scripts/private-compose.py. The optional worker now receives the same browser signing key and read-only socket mount as the backend. Treat both as privileged application principals. The runtime receives no broker network configuration. No new volume, public route, dependency or service. The base file remains unchanged. Keep APPLICANT_CONNECT, APPLICANT_VERIFIED, APPLICANT_TRANSFER, APPLICANT_SUBMIT and APPLICANT_AUTOPILOT false. APPLICANT_HOST and APPLICANT_IPV4 default empty. The private service must be enabled with the user allowlist, display-check and empty PRIVATE_BROWSER_HOST. Existing fixture mode disables this path.
- Before rollback revoke delegation and registry, stop new dispatches, reconcile all attempts and drain the queue. Disable gates and roll back backend and worker together. Never run old workers on pending direct applications. Follow [staged acceptance](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md).

## Local validation

These results overlap. The test stores used synthetic identities, disposable PostgreSQL 17 and Redis 7, and freshly migrated schemas. Alembic reported no drift. The 42 conditional skips in the broad run were exercised with the additional runtime dependencies in separate processes.

| Check | Observation |
|---|---|
| Backend regression including supervised provider, authorization and isolation | 184 passed, 42 skipped in 657.57 s |
| Existing controlled application and agent fixture selection | 15 passed, 23 deselected in 206.86 s |
| Applicant contract plus private form suite with actual isolated Chromium | 39 passed in 353.87 s |
| HTTPS Chromium suite | 24 passed, one conditional Lever uncertainty case skipped in 7.9 min |
| Direct employer scheduler UI, isolated success case | Passed in 1.5 min |
| Direct employer scheduler UI, isolated ambiguous response case | Passed in 1.1 min |
| Full QA over trusted local HTTPS | 17 passed, zero failures, 15 blocked of 32. Release gate remains closed |
| Private runtime smoke | Passed startup, concurrent access, kernel IPv4 and IPv6 socket denial, graphical stream, restricted challenge, return, profile reopen and cleanup |
| Final HTTPS UI rerun | Scheduled delivery with revised method labels passed in 57.1 s. The unavailable Autopilot check passed in 4.3 s |
| Fresh focused rerun | 20 applicant tests passed. Success took 10.78 s, missing confirmation 13.63 s and the busy case 2.64 s, including test setup within each call |
| Code and frontend | Ruff and formatting passed on 15 Python files. TypeScript, ESLint and Next.js production build passed |
| Rendered Compose and optional file regeneration | Passed. The worker's new channel is read-only and the browser remains isolated |

The controlled agent suite covers upstream discovery through qualified assessment, document generation and the original fixture submission. The new HTTPS tests begin with an already qualified disposable applicant, an active seeded agent, registry and prepared execution. They do not prove that the entire onboarding-to-employer journey works on a live account. Agent readiness warnings visible in the seeded account are expected because it has no live discovery or paid provider configuration. The user reviewed the form in the test before delegating. The scheduler ran independently of the page and created application-specific authorization without individual submission consent. The backend tests also exercise automatic authorization without prior manual form review.

The contract tests intercept HTTPX at the transport boundary and verify the host, numeric address, TLS server name, path, multipart contents, original CV bytes and committed state. Duplicate delivery produced one observed POST in the simulated success and uncertain cases. Missing evidence produced one uncertain result and blocked method switching. Stale consent, a changed registry or HTML, extra legal checkbox, budget exhaustion, expiration, insufficient professional score, stop and revocation prevented sending. Busy and rate-limited paths waited safely. Tests also rejected redirect, cookie, wrong vacancy, compression, oversize and timeout. Existing suites cover language, candidate isolation, document changes, duplicate sources and controlled multistep questions. No live MFA or login was attempted. Redis interruption during the last transmission, simultaneous live policy change during a real POST, live employer acceptance and a sustained multi-vacancy workload have not been independently demonstrated.

To repeat, run the backend suite against disposable services with the repository's test settings. For the private tests start browser/private_runtime.py using the dedicated X display, offline launcher and signed Unix socket described in Phase 12.1. Set FORM_TEST_SOCKET to that socket and supply matching PRIVATE_BROWSER_KEY, then run pytest tests/test_applicant.py tests/test_forms.py. The optional HTTPS test frontend/tests/delegation.spec.ts needs a separate isolated harness for each outcome. Use the contract constants in test_applicant.py and an empty disposable deployment. Create an eligible test applicant with rights(), ready_package(), a supervised all-day agent and one draft via agent_service.draft. Allowlist only that user and the disposable display account. Point APPLICANT_HOST at careers.example.invalid and intercept applicant_transport.transport in both API and worker before enabling any test gates. Serve HTML from the test, then return the documented test receipt or an ambiguous body. Use the Chromium test account variables, FORM_CASES with direct mapped to the disposable email and application ID, APPLICANT_SIMULATOR=local-only and CASE set to approved or uncertain. The frontend flag alone does not install a simulator. Never run these tests against a connected employer.

### Performance and release limits

Private display process tree RSS measured 155.7 MiB idle, 702.4 MiB active and 740.3 MiB streaming. Display start took 2.56 s, stop 0.28 s and reopen 4.03 s. Health probes averaged 9.69 ms. The broker shares API and worker processes and its isolated memory was not measured. Full QA recorded 140880 KiB runner peak RSS and 78951 ms summed scenario time. Thirteen checks require other suites, one requires Docker fixtures and one requires approved live credentials. No Docker image or container security acceptance is claimed. The workspace had approximately 4.6 GB free after previous VFS exhaustion. Local process tests do not establish Coolify routing, container confinement or VPS capacity.

In the uncertain HTTPS run, screenshot timestamps were 4.13 s apart from method display to prepared review, 28.15 s from visible delegation to queued authorization and 20.07 s from queued authorization to visible uncertainty. This includes polling, an intentional 12 s delivery countdown and a six-second simulated response delay. One application was observed queued. No reliable broker-wide queue or contention latency was collected. The busy test attempted no transfer. Direct execution made zero model calls and used zero model tokens. Discovery and assessment have separate budgets. None of these measurements predicts live employer performance.

### Visual evidence

All screenshots use disposable identities and simulated destinations. Confirmation and uncertainty are controlled test outcomes. The submitted status in these captures is not evidence of an external application.

- [Autopilot unavailable](screenshots/phase-12-4/unavailable.png)
- [Policy configuration](screenshots/phase-12-4/policy.png)
- [Delegation review](screenshots/phase-12-4/review-policy.png)
- [Active delegation](screenshots/phase-12-4/active.png)
- [Employer form and manual option](screenshots/phase-12-4/method.png)
- [Prepared application](screenshots/phase-12-4/prepared.png)
- [Application-specific authorization](screenshots/phase-12-4/authorized.png)
- [Simulated confirmation](screenshots/phase-12-4/confirmed.png)
- [Uncertain delivery, mobile dark](screenshots/phase-12-4/uncertain.png)
- [Daily limit](screenshots/phase-12-4/limit.png)
- [Paused agent](screenshots/phase-12-4/pause.png)
- [Emergency stop](screenshots/phase-12-4/stop.png)
- [Unsupported portal handoff](screenshots/phase-12-4/manual-handoff.png)
- [Missing salary decision](screenshots/phase-12-4/salary-mobile-dark.png)
