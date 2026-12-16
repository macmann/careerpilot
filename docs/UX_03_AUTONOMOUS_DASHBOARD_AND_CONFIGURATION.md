# UX-03 · Autonomous dashboard and simplified configuration

Built on `bec80b23d826049b7104c63338001efd29d130ab` (PR #20). Its tree matches the UX-02 implementation. UX-01 and the Phase 11.7.3 service checks are in the base history. No new deployment settings, schema migrations, services or client dependencies.

## What candidates see

The old Overview combined three unrelated reporting periods, readiness summaries, an onboarding checklist and technical execution history. Home now leads with the candidate's search, current plan and decisions. Outcomes, recent events and the saved strategy follow. The five primary routes, profile, account menu, administration and sidebar controls remain in place.

| State | Home behavior |
| --- | --- |
| Setup incomplete | Show the saved step and Continue setup. A new candidate has no operational scorecard. An existing active or paused plan retains its controls. |
| Confirmed with blockers | Show the saved plan, specific issues, candidate links and administrator-owned requirements. Platform AI credentials stay in administration. |
| Ready and inactive | Describe the permitted mode. Starting work requires a button press and the existing server-side readiness check. |
| Active | Show running discovery, assessment or document preparation only for a started, running, agent-triggered execution owned by the signed-in workspace member with healthy services. Otherwise show waiting or a warning. A stored future discovery or feed time is a due time, subject to availability, operating days and limits. |
| Paused or stopped | Explain that running tasks can finish. Offer resume or activation when permitted. Emergency stop requires confirmation. Stopping future work does not reconcile a submission. |
| Degraded | Report service and source issues. Suppress stale agent controls, avoid false empty queues, and retain correlation references and expired-session guidance. Budget and reconnection decisions come from the existing inbox. |

Decisions uses the same bounded list as `/actions`. The number is the size of that response, subject to its per-source limits. Up to three items show the supplied title, employer, reason and destination. Uncertain submissions take precedence. An empty message requires a fresh successful response. Manual discovery, Gmail sync, processing, detailed readiness and stage history remain at `/agent`. Execution details and browser access remain under Advanced at `/executions`.

## Reporting contract

`GET /api/v1/agent/outcomes?days=7` accepts 1 through 30 days. Home offers Today, Last 7 days and Last 30 days. The window starts at local midnight on the first included calendar day in General settings and ends at the server's observation time. DST changes can make a day longer or shorter than 24 hours. Operating schedules continue to use their separate policy zone.

| Label | Recorded event |
| --- | --- |
| New vacancies | One canonical candidate vacancy by creation time. Ignore merged rows and repeated listings. Manual imports are included. |
| Qualified | One vacancy with a recorded qualified assessment decision in the window. The existing decision engine requires the professional threshold and mandatory eligibility gates. This is historical qualification. Later edits can change current eligibility. |
| Prepared | One application execution with a prepared event during the period. Generating documents or reserving work does not count. |
| Confirmed submissions | An application in submitted state with a completion time in the period. Uncertain, queued, attempted and prepared states do not count. |
| Interview invitations | One application per period with an explicitly dated, matched or manually associated interview invitation. Follow-ups, reschedules and undated messages do not count. |

Each category counts independently. A vacancy may have outcomes in several periods or categories. The query conservatively excludes vacancies linked to controlled fixture destinations from every category. It combines five date-filtered candidate queries, groups repeated events by entity, then computes totals and orders the latest six events in SQL. Only those six rows need vacancy display fields. The feed uses the first qualifying timestamp for each entity and category in the window. This bounds response size and avoids loading complete histories into Python. Query cost still depends on the candidate's stored rows. Use execution history for detailed paging. A failed report never substitutes zero.

## Configuration and authorization

- General remains the settings entry. Search strategy reuses the career goals, geography and threshold controls. Locations remains directly accessible. Automation plan reuses Find jobs for me (assessment) and Prepare applications for me (preparation), plus operating days, hours, consent and the daily document preparation limit. Existing discovery-only and supervised plans are preserved unless explicitly changed. No selectable production Autopilot was added.
- Connections retains authorized source management, Gmail and Telegram. Notifications reuses the pairing state, categories, summaries and quiet hours. A preference cannot establish delivery. Detailed settings retains agent policy, full job preferences, discovery, scoring, language gates, documents and review controls. Existing query tabs and the agent, general, locations and preferences fragments continue to work.
- The compact `GET /api/v1/profile/setup/home` uses UX-02 position and policy logic, skipping fact values, review hashes and instructions in the response. `GET /api/v1/agent` adds optional running work. A running record is a persisted execution state, not a live percentage. Browser actions and mailbox sync are not inferred from it.
- `POST /api/v1/preferences/interpret` remains opt-in. The version 2 preference prompt and schema add bounded optional match and preparation numbers. Other AI tasks keep their existing versions. Older queued interpretations can require a retry after upgrade. The existing private job and result records support processing and reuse. No proposal is applied to saved preferences by the AI call.
- Compare each proposal, dismiss it, or copy individual values into the draft. Mandatory and excluded rules are flagged for review. Only explicit exact-match restrictions for employer, employment type and work arrangement can be copied directly. City filters, radii, unsupported instructions and ambiguous constraints need manual review. Preferences alone do not reject vacancies. Manual editing remains available during AI outages.
- `PUT /api/v1/profile/setup/preferences` checks the candidate revision under lock, applies validated domain writes in one transaction and leaves onboarding progress intact. A conflict requires reload and review. Changing an active automation plan requires explicit pause first. Ordinary search edits do not change lifecycle state. No text instruction can edit verified facts, override policy, send a message or approve an application. Existing authentication, CSRF, platform limits, budgets and application safeguards still apply.
- The shell owns the 20-second agent and inbox refresh intervals and shares React Query keys with Home and detail views. These views suppress stale state after 45 seconds. Home checks component availability every 30 seconds when the agent panel is present, reports every 90 seconds and compact preferences every two minutes. Reports show their observation time. The old four-second execution polling is confined to detailed history. No AI or optional connection call is needed to render Home.

## Files

Backend changes cover `app/outcomes.py`, router registration, `agent_api.py`, `setup.py`, `candidate_jobs.py` and the candidate, setup and recruitment tests. Frontend changes cover the workspace entry page, global styles, dashboard, shell, workspace, agent, shared setup and candidate controls, preferences editor, integrations and tab navigation. Chromium tests use `tests/dashboard.ts` from the existing workspace journey. Architecture and implementation status link to this guide.

## Deployment verification

1. After an authorized combined UX-02 and UX-03 deployment, confirm the served revision on jobrovo.online. Check worker, scheduler and QA readiness, then run authentication QA.
2. With a disposable candidate, replace the temporary password, save and exit setup, and resume from Home. Check an existing candidate's confirmed state, verified facts, plan and schedule remain intact.
3. Review blockers without enabling real applications. Check activation, waiting, pause and emergency-stop confirmation only for an authorized isolated plan. Compare each reporting period against scoped records including controlled and uncertain outcomes.
4. Review a strategy draft. Dismiss it and verify unchanged preferences. Save a single field, reload and verify unrelated fields, the threshold and language gates. Check settings links, mobile navigation, dark appearance and separate administration.
5. Review the combined deployment with the owner. Live integrations still need separately authorized accounts, budgets and recipients. UX-04 owns the interactive Decision Centre. Phase 12 owns production application automation and acceptance. No production readiness or submission authority is implied.

## Local validation and evidence

- Frontend lint, TypeScript checks and the Next.js production build passed. Ruff lint and formatting checks passed for the eight changed Python files.
- Backend regression run with disposable services yielded 156 passes, 15 skips and one Starlette test client deprecation warning. The skips cover private, adaptive and graphical browser fixtures.
- All 14 Chromium workspace tests passed against the local HTTPS build. The candidate journey includes setup recovery and preference persistence. Controlled AI and dashboard responses exercise proposals, lifecycle states, populated metrics and failure paths. Backend tests independently cover scoped data and policy changes.
- Local HTTPS Full QA with PostgreSQL 17, Redis 7 and Celery reported 17 passed, 0 failed and 15 blocked. Thirteen checks require separate suites, one requires the private browser deployment and one requires authorized live integrations. Separately run tests do not clear those runner gates. Driver and Chromium smoke tests passed. Release readiness remains false.
- No Compose or deployment files changed. No live provider calls, external applications or production tests were performed. Joint UX-02 and UX-03 review on jobrovo.online remains outstanding.

### Visual review

The Chromium checks covered widths of 360, 390, 768, 1024, 1280 and 1440 pixels. These contact sheets show synthetic candidate data. The populated examples illustrate presentation only. Full-page editor captures position the sticky actions at the bottom so they do not obscure fields.

- [Setup, blockers, activation and pause](screenshots/ux-03/lifecycle.jpg)
- [Active work, scheduled waiting, dark theme and unavailable data](screenshots/ux-03/outcomes.jpg)
- [Search adjustments, proposal review, automation plan and detailed settings](screenshots/ux-03/strategy.jpg)
- [Mobile dashboard and navigation drawer](screenshots/ux-03/mobile.jpg)
- [Expanded and collapsed navigation in both themes](screenshots/ux-03/sidebar.jpg)
