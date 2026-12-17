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
