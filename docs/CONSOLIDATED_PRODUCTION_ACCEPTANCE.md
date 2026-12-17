# Consolidated production acceptance

The product owner plans staged deployment after UX-04. All boxes below require production evidence. For each stage record the deployed commit, operator, date, synthetic account, environment, measured results, open defects, rollback decision and owner approval. Do not copy secrets or applicant information into the evidence.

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
