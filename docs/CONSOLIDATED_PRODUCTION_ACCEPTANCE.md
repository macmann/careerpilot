# Consolidated production acceptance

The product owner plans staged deployment after acceptance. All boxes below require production evidence. For each stage record the deployed commit, operator, date, synthetic account, environment, measured results, open defects, rollback decision and owner approval. Do not copy secrets or applicant information into the evidence.

## Before rollout

- [ ] Verify backups by restore, including PostgreSQL, private files and profile volumes. Rehearse migration and rollback without resetting users. Confirm the VPS has space for both release images.
- [ ] Check Coolify uses the intended Compose file, only routes the frontend over HTTPS, and keeps fixtures disabled. Verify the served revision, health, scheduler, worker, queue, permissions, CSRF, password rotation and logout. Run authentication QA and Full QA. Resolve blocked modules with separate recorded evidence.
- [ ] Review cross-user isolation, platform roles, secrets, audit retention, recovery and emergency stop. Obtain explicit test accounts, destinations, budgets and recipient permission before running integrations. Validate live AI, discovery, email and messaging separately.

## UX-02 and UX-03

- [ ] Onboard a new candidate with a synthetic CV, verify extracted evidence, correct and resume across sign-out. Measure human completion time. Check mandatory versus flexible preferences and a missing prerequisite that keeps the agent stopped.
- [ ] Verify existing candidates retain active CV, verified facts, plan, threshold, schedule and activation state. Confirm language and eligibility gates after editing a single setting. Dismiss an AI strategy draft without changing preferences.
- [ ] Reconcile dashboard periods with scoped events, including duplicates, test portals and uncertain outcomes. Exercise start, waiting, pause and emergency stop with a permitted isolated plan. Review mobile navigation, both themes, sidebar and separate admin access with the owner.

## Phase 12.1 and 12.2

- [ ] Build and run the private image on the target kernel as the non-root UID with dropped capabilities, no new privileges, Chromium sandbox and inherited network filter. Test namespace restrictions, direct IPv4/IPv6 denial, local services, metadata, DNS, redirects, frames, downloads and socket permissions. Keep connectivity disabled on failure.
- [ ] Through Coolify test authenticated WSS, replay, logout, revocation, session expiry, owner mismatch, clipboard and input blocking. Verify restart, single capacity, stale lease recovery, deletion, retention, private volumes and encrypted host backups. Measure concurrent OCR, browser, worker and QA resource usage on the 4-vCPU, 8-GB host.
- [ ] Review the optional pinned static pilot host, TLS, routing and IP independently. No static test grants dynamic portal access. Require per-provider permission, permitted resource graphs and independently tested request policies before admitting any external portal.
- [ ] Use disposable data only. Reproduce the controlled English, German and bilingual flows, document integrity, scoped decisions, changed evidence, interrupted review, budget and unauthorized-write tests. Compare outcome counts before and after. Disable the test switch and confirm manual ZIP and manual handoff still work.

## Later milestones

- [ ] Phase 12.3 requires sensitive authentication isolation, consent and protected credential storage, supervised control transfer, fresh page and package validation, approved transfer and submission boundaries, duplicate prevention, reliable receipts and uncertain-outcome reconciliation. No real submission before authorization.
- [ ] Phase 12.4 requires explicit autonomy policy, safe restart and retry tests, limits, monitoring and emergency stop.
- [ ] UX-04 requires a scoped Decision Centre, deduplication, reusable-answer consent and revocation, contextual links, accessibility and end-to-end owner review. Record final go/no-go separately.

## Phase 12.3 supervised pilot after UX-04

Current status is **closed to live traffic**. A local simulator provides no employer authorization. Follow this sequence for a single authorized accountless Lever EU posting. Stop if a step cannot be verified.

1. [ ] Complete the earlier host, backup, isolation, credential handling, network and regression checks. Record site owner, vacancy, candidate, integration agreement, lawful processing basis, transfer destination, allowed application, retention and deletion owner. Obtain a Lever Super Admin key specifically authorized for that site. Verify employer settings independently. Only full name, email and a CV may be required. No extra questions, login, signed declarations, policy IDs, consent fields or previous application may exist.
2. [ ] Rehearse on an employer-authorized nonproduction posting with a disposable candidate and permitted confirmation mailbox. Verify the posting UUID, site slug, title, exact application URL and employer with the operator. Inspect the current [Lever contract](https://github.com/lever/postings-api#apply-to-a-job-posting) and any processing or rate-limit changes. Verify access logs, APM and crash tooling do not retain query strings, cookies, keys, request bodies or documents. Rehearse key rotation and revocation.
3. [ ] Confirm the release SHA and worker image. Check clocks, queue routing, Redis, worker concurrency one, the scheduler, duplicate indexes and emergency stop. With transfer and submission disabled, pin the authorized user and JobRovo vacancy UUIDs using LEVER_USER and LEVER_JOB. Independently validate a current public IPv4 for api.eu.lever.co and set LEVER_IPV4. Check the actual route, egress firewall, TLS hostname verification, DNS changes, redirects, timeouts and blocked service networks on API and worker hosts. Keep all private browser switches off for this API pilot.
4. [ ] In platform browser administration enter the exact employer, application URL and issued key. Confirm the standard form restriction and save. With owner sign-off set LEVER_VERIFIED and LEVER_CONNECT true on the API and worker only through the shared deployment settings. Restart both with matching configuration. Verify availability only for the authorized account and vacancy. Inspect a qualified application with an approved CV. Confirm no data is posted. Compare the rendered review, identity, CV download and SHA-256 with the authorized materials.
5. [ ] In the isolated rehearsal, verify stale CV, changed posting, policy rotation, revocation, expired approval, duplicate delivery, pause and emergency stop. Verify uncertainty handling without creating duplicate external applications. Require separately recorded owner approval for one transmission. Enable LEVER_TRANSFER and LEVER_SUBMIT together only for this window. Reload and review again. The candidate must check both permissions and choose **Approve and submit**. Observe one durable attempt. Never manually repeat a pending or ambiguous request.
6. [ ] Compare the returned application ID with the employer record and confirmation email. Verify exactly one correct document, recruitment association and candidate-scoped outcome. If uncertain, stop, preserve evidence and request independent verification. Record only a verified reference. No retry on ambiguous or rate-limited responses. If unresolved, retain the duplicate block.
7. [ ] Disable the policy and clear the key, revoke the provider key, disable all gates and remove pins. Confirm queue and attempt status before rollback. Record resource usage and clean up disposable data with the employer. A production run requires separate explicit consent and repetition of this procedure. Do not equate browser verification, sandbox results or a successful rehearsal with production acceptance.

External ATS login, general dynamic employer HTML and persistent authentication remain unavailable. Before any such expansion require isolated origin-scoped storage, separate key management, backup exclusion, revocation, deletion, rotation, expiry, interruption and cross-user tests. The offline challenge does not approve any of those capabilities.

## Phase 12.4 release order after UX-04

Stop at any unmet gate. Retain revision, operator, date, responsible employer, permission reference, sanitized evidence and rollback outcome for every pilot. Never retain credentials or candidate documents in QA evidence.

1. Back up PostgreSQL, Redis and private files, restore into isolation and test rollback. Record deployed image and source revisions. Render both Compose files and deploy with every external control off. Verify migrations, auth, TLS, CSRF, workspace isolation, workers, Beat, storage, quotas and independent QA.
2. Repeat UX-02 onboarding, evidence corrections, document approval and UX-03 scheduling, proposed change confirmation, pause and restart. Check real metrics against controlled metrics and confirm legacy settings grant no submission rights.
3. Run the existing 12.1 and 12.2 gates. Prove non-root sandbox startup, no IPv4 or IPv6 egress, read-only socket mounts, no public browser port, bounded CPU, RAM, pids and disk under Coolify. Test simultaneous requests, stale grants, restart, sign-out, private display and no surviving profile or temporary CV. Validate the worker's new signing-key access. If that trust is unacceptable use the base deployment.
4. Obtain written destination permission covering automated GET, form completion, file transfer, POST, rate limits and receipt semantics. Verify provider terms, legal basis, vacancy, employment conditions, exact UTF-8 bytes and SHA-256, hostname, public IP, TLS certificate and accountless form against a sanctioned test endpoint. Record expiration and a revocation owner. No permission means manual handoff only.
5. Verify authorized discovery and live provider accounts with approved spending, recipient and data boundaries. Exercise model budgets, notification preferences and read-only recruitment intake. Follow the separate Lever procedure above only with employer-issued credentials.
6. In the optional topology, configure one consenting user, the offline display check, the direct host and IP. Register the permission and allowlisted sites. Enable inspection and host verification only after step 3. Inspect with synthetic data. Reject changes, extra legal fields, alternate origins, cookies, redirects and challenges. Then enable supervised approval, transfer and submission separately. For one explicitly approved pilot, verify one committed attempt, exact CV, independent employer receipt and recruitment entry. Never use an uninvolved employer as a test target.
7. Only after supervised acceptance, authorize one candidate and one agreed test vacancy for Autopilot. Set the platform and candidate daily limits to one, confirm the delegation and inspect the schedule and budget. Observe one scheduler reservation, one request, a matching receipt, no redelivery and correct workload accounting. Require separate owner approval before raising limits.
8. Exercise pause, registry revocation, expired review, emergency stop and loss of response on a sanctioned simulator. Verify no retransmission after worker or Redis restart and no API fallback. Reconcile independently and record provenance. Disable candidate delegation, registry and infrastructure gates, drain workers and inspect attempts before rollback. Never roll back a database over a possible delivery.
9. Complete UX-04 acceptance with scoped, deduplicated Decisions, exact application links, manual resolution, quiet periods, accessible mobile and dark views, supported notification delivery and cross-candidate isolation. Require release sign-off including all blocked checks before general availability.

## Combined release evidence after UX-04

Use one evidence sheet per release candidate. Keep the synthetic results in [the UX-04 report](UX_04_INTELLIGENT_DECISION_CENTRE.md) separate from live sign-off. Leave each box open until the target deployment has independent evidence.

- [ ] **Fresh installation.** Build all production images from the recorded SHA. Render both Coolify variants. Use an empty disposable environment, generate independent secrets, confirm PostgreSQL 17 and Redis 7 health before migrations, then check every service and verify only the frontend is routed. Test QA driver readiness and browser launch as the actual restricted users.
- [ ] **Upgrade.** Restore a protected pre-release copy on an isolated host, upgrade without deleting volumes and compare accounts, permissions, private documents, queue state, applications, prior approvals, profile locks and recovery markers. Restart containers twice. Check the decision counts after each restart. No previous policy may acquire new authority.
- [ ] **Rollback.** Pause scheduling and permissioned execution, preserve evidence and identify any in-flight sends. Reconcile those independently before enabling work. Rehearse restoring matching images, database, Redis, file and browser snapshots and encryption keys. Preserve new submission evidence across rollback. Never replay a possibly sent request.
- [ ] **UX-01 through UX-04.** Verify navigation and contrast on a phone and desktop in both themes, keyboard focus, screen-reader announcements, zoom, sign-out and stale tabs. Complete onboarding, change strategy and check Home, sidebar, header and Decisions agree. Compare queued work with real candidate decisions. Verify fact review, one-time answers, scope changes, expiry, revocation, exact contextual return links, paged history and pinned uncertainty with two isolated users. Test candidate and platform roles.
- [ ] **Connections.** With approved test credentials verify AI connectivity, pricing, spend accounting and hard stops. Confirm permitted discovery sources, duplicates and rate limits. Verify Gmail OAuth, refresh, scoped mailbox association, invitation review and revocation. Pair a controlled Telegram recipient, verify quiet hours, summaries, muted categories, redaction, link authentication, deduplication and unpairing.
- [ ] **Phase 12.1–12.4.** Complete all browser, HTTPS/WSS, kernel isolation, employer permission and pilot checks above. First test approved preparation and manual handoff without sending. Run supervised and delegated pilots separately, only for written scope with verifiable receipts, one-attempt protection and an emergency stop. Unsupported destinations stay manual. Measure p95 latency, CPU, peak RSS, swap, disk and queue backlog on the 4-vCPU, 8-GB host with and without the private browser.
- [ ] **Release decision.** Record evidence or an explicit block for every Full QA module below, actual owner sign-off and rollback readiness. A synthetic suite passing does not clear an integrated block or permit external automation.

### Integrated Full QA blockers on the local UX-04 run

The local HTTPS run planned 32 checks. It passed 17, failed zero, skipped zero and blocked 15. All 15 below are still open, even where an independent test ran. Repeat against the selected deployment revision and retain the original report with the owner’s decision.

| Open item | Additional evidence needed |
| --- | --- |
| Migration | Empty and populated disposable database runs, schema comparison and rollback rehearsal |
| Platform administration | Role separation and restricted operations with two accounts |
| Account security | Password change, CSRF, session revocation and isolation tests |
| Shared AI | Scoped usage, credentials, quotas and provider failure tests |
| OCR | Isolated extraction, malformed input, resource limits and evidence |
| Fact verification | Reject, correct, confirm, supersede and reconfirm evidence |
| Assessment | Controlled qualification and stale job or candidate inputs |
| Language gate | Mandatory, ambiguous and changed requirements |
| Applications | Manifest integrity, independent approvals, no duplicate attempt and receipt handling |
| OAuth | Account binding, invalid callback and revoked authorization |
| Notifications | Pairing, summaries, muted categories, quiet hours and delivery ambiguity |
| Operations | Queue recovery, concurrency, scheduler and service restarts |
| Browser execution | Private fixture overlay on a separate Docker deployment |
| Reporting | Tenant isolation, history, exports and consistency with application evidence |
| Integrations | Approved accounts, recipients and spend limits in a separate run |

Use the matching disposable PostgreSQL and Redis suites for the first twelve rows and reporting. Record live evidence separately. The production scope excludes unsupported dynamic sites, challenge bypass and unrestricted form execution. No current evidence authorizes unattended employer applications.

## UX-05 Easy Configuration

- [ ] With disposable users, verify new-account defaults, existing plans, Easy and Advanced navigation, direct prerequisite links and accurate Home counts on mobile and desktop. Confirm no change to approvals or delegation on navigation.
- [ ] With owner-approved spending, verify the live project model list, a metered JSON check, reasoning-token usage, pricing, quota exhaustion, rotation, revocation and explicit return to platform AI. Check tenant boundaries and inspect sanitized logs.
- [ ] Configure the Google client once with the exact HTTPS callback. Confirm read-only consent, expected mailbox, rejected mismatches, consent-specific recruitment filters, revocation and incremental reconnect. Measure alert and interview coverage with permitted accounts.
- [ ] Sign out after activation. Check scheduler and worker progress, alert deduplication, an authorized description source, incomplete-description intervention, eligibility failure, reviewed documents and manual handoff. Confirm a pause and an uncertain result cannot trigger a new attempt.
- [ ] Resolve outstanding integrated QA blockers separately. Retain the existing external execution gates pending owner acceptance of each destination, delegated scope, infrastructure and recovery procedure.

## UX-06 candidate acceptance

- [ ] Use a disposable account on the deployed revision. Verify CV upload, local extraction, opt-in and interruption recovery. Compare a replacement against verified facts, reject a conflict and check that an unsupported language level remains unknown.
- [ ] Test a permitted multi-job alert. Confirm distinct source fields, one targeted grant-bound retrieval, no unauthorized board traffic, deduplication and a specific unresolved decision. Confirm editing a partial JD removes the blocker.
- [ ] Follow the [bounded live model procedure](UX_06_UAT_REMEDIATION.md#live-verification-after-separate-deployment-approval). Record actual ID, spending and outcome for each authorized model. Do not waive evidence or language failures.
- [ ] Confirm the Jobs view and inline result after reload, logout, a worker restart and a stale profile change. Check that failed runs expose a safe reference, missing employer prevents handoff and a recovered run clears the decision.
- [ ] Review the deployment's own QA coverage and resource use. Approval requires separate live evidence and resolution of open mandatory checks.

## UX-07 owner acceptance — pending

- [ ] Record the deployed SHA, previous image digests, backup restore test, browser mode, enabled sources and permitted costs. Check the existing data and OAuth grants survived. Verify no application execution was enabled.
- [ ] Reprocess an approved test CV. Compare each role, responsibility, project, date, skill and language with the source. Check exclusions, conflicting suggestions, replacement CV handling and cross-user isolation.
- [ ] Use a permitted multi-job alert. Verify title, employer and location separation. Confirm the right board listing, retained source and description, a rejected ambiguous match and a manual fallback. Test a retry batch and edits during retrieval.
- [ ] Check an approved static JobPosting fixture, denied destination, redirects, expired listing and the optional offline browser when both free and occupied. No employer contact without separate permission.
- [ ] Compare an explicitly reassessed historical vacancy with its prior evidence. Confirm the upgrade alone did not start bulk inference. Check language, work permission, exclusions, budget stops, consent withdrawal, deduplication and recovery across worker restart.
- [ ] Verify a strong match with German A1 against mandatory C1 stops. Confirm an unknown permit stays on hold and an incomplete profile is actionable. Review false negatives and false positives on permitted real examples with the owner.
- [ ] Check English and German explanations, source quotes, current and historical decisions, Home, Jobs, Decisions, application workspace and permitted notifications. Check desktop, laptop and mobile in both themes. Confirm logout, refresh and inline description recovery.
- [ ] Run authentication and Full QA, resolve blocked modules and measure deployed resource use, service time, cache reuse, actual tokens and cost. Record owner sign-off before closing acceptance.

## UX-07.01 • Owner acceptance remains open

Follow [the controlled and live procedure](UX_07_01_AUTONOMOUS_CROSS_SOURCE_VACANCY_RESOLUTION.md).

- [ ] Verify reviewed public source rights, identity bindings, retention rights, tool pricing, model support, provider hard cap and manual spend approval.
- [ ] Use a disposable candidate, approved public postings and synthetic documents. Verify the paid search check, Gmail scope, post-logout discovery, correct JD source, automatic assessment, failed mandatory language gate and approval boundary.
- [ ] Compare unique posting identities independently, review all failures, calculate the live resolution and false association rates and reconcile charges against provider billing.
- [ ] Check browser isolation, retries, revocation, paused and interrupted jobs, cache TTL, resource use on the target VPS and backup and rollback. Ensure no external submissions.
- [ ] Resolve Full QA blockers, inspect responsive UI in both themes and record owner sign-off before closing.

## UX-08 owner acceptance

- [ ] Verify consented upload and profile review against representative PDF and DOCX facts, including employment dates, responsibilities and languages.
- [ ] Match a recoverable failure reference across API, worker and Platform administration. Confirm stage, elapsed time, authorization and safe retry.
- [ ] Compare live assessment outcomes after confirming richer evidence. Verify missing evidence and mandatory language gates.
- [ ] Review scoped retry, action counts, notifications and individual approvals in a populated workspace.
- [ ] Capture actual provider cost and latency, VPS worker memory and owner sign-off.
