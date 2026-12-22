# UX-05 · Easy Configuration and one-click activation

Branch `ux-05` starts at merged UX-04.1 `fc3c79df3de630fb3548104d64e0fbfcd05d9483`. This is a local implementation and validation record. No merge, deployment, paid external requests or employer contact occurred.

## Candidate flow

1. Open Settings. New candidates start in Easy Configuration. Administrators and existing configured accounts can also select it. Advanced Configuration retains the original tabs and deep links. Navigation makes no configuration writes.
2. Keep connected platform AI or check a personal OpenAI key. Review the model, then approve one billable compatibility check. When Luna is absent, choose an alternative explicitly. The candidate must check provider prices before authorizing use.
3. Enter the expected mailbox and optionally enable recruitment monitoring. Complete Google's read-only authorization. Connecting permits mailbox monitoring independently of submission rights. Use Connected accounts for existing filters, multiple mailboxes or a changed shared client. Easy shows the first enabled Gmail integration, then the oldest by creation time.
4. Save to retain settings while completing missing profile items, or start directly with the requested consent. Both actions initialize only missing settings. Existing modes, document choices and thresholds remain in force. An explicit prior refusal of assessment consent requires review in Advanced. Existing discovery-only or preparation-only plans keep that narrower scope. Controlled fixture authorization cannot be activated from Easy.
5. Starting returns to Home. The existing agent and Celery workers operate after logout. Home shows mailbox scheduling and existing authoritative job, application, decision and recruitment metrics. A scheduled time is not a guarantee of worker availability. Pause stops future agent work. In-flight work may finish and separately consented recruitment monitoring can continue.

## Automatic settings

| Area | Value for new configuration | Reason or constraint |
| --- | --- | --- |
| AI | Retain verified shared service or explicitly select personal OpenAI | No mandatory personal key when a platform service works |
| Gmail | Read-only Inbox alerts every 30 minutes, 7-day initial lookback, up to 20 messages per page under platform limits | Bound initial work, retain incremental history and message markers |
| Recruitment | Off without consent. With consent, Inbox every 30 minutes, 14-day lookback, up to 20 messages, automatic matching and no AI classification by default | Subject filters cover application, interview, recruitment, offer, Bewerbung, Vorstellungsgespräch and Einladung. Other wording can be missed |
| Other discovery | No new subscriptions. Already authorized API and employer feeds use the existing 240-minute defaults | Never derive permission from a link |
| Location and professional profile | Reuse saved targets, verified facts, active master CV and preferences | No invented salary, language, authorization or work history |
| Professional score | 75% when unset | Retain any saved threshold |
| Mandatory eligibility | Independent language, evidence, work eligibility and hard filters. Missing or ambiguous language evidence defaults to review | Professional score cannot waive a mandatory condition |
| Deduplication | Existing canonical vacancy, package, application and attempt safeguards | Incomplete descriptions need evidence, uncertain attempts require reconciliation |
| Documents | Conservative CV, summary and ordering including skills. Letter when accepted or required. Classic PDF and DOCX. Both require review | Verified claims only. Unknown letter requirements can require a decision |
| Schedule | Daily, equal midnight endpoints mean all day. Application timezone, then profile timezone, then deployment default | No dependence on an open browser |
| Agent | Supervised, bounded by platform maximum. Up to 30 unique vacancies, 6 assessments, 3 document preparations and 3 application preparations per day, 5 pending | Limits preparation backlog on a small VPS. The scheduler uses existing daily counters |
| AI workload | 30 metered requests per UTC day for a newly initialized Easy plan. Default assessment batch 5 and up to 15 calls per assessment run | Allows roughly three calls per assessment plus drafting and retries. Lower shared limits prevail. This is a request limit, not a currency guarantee |
| AI costs | Existing model prices, per-user, global and per-task budgets, token and timeout caps. Default route 2,000 completion tokens and 45 seconds unless overridden | No invented prices. Cost is unknown without pricing. Monetary budgets block unpriced usage |
| Submission | One daily reservation ceiling, zero newly granted submission permissions. Fixture authorization off | Existing approvals, independent transfer and final submission checks and current Autopilot delegation remain necessary |
| Browser and notifications | Existing platform limits and feature gates. Decision Centre, optional Telegram | No browser prerequisite for search. No new scheduler or automatic external access |

The Easy request cap is recorded only when initializing a missing agent. An existing agent retains its budget and schedule. The primary scheduler handles assessments. No independent automatic assessment trigger is enabled by Easy.

## AI ownership and compatibility

The default provider remains platform-managed. Personal keys are encrypted with the existing Fernet vault, scoped by workspace and owner, excluded from credential listings and never echoed. The password field is transient. Replacement rechecks access and swaps the ciphertext only on success. Disconnect removes that ciphertext and leaves AI disabled until explicit selection. Provider denials and insufficient quota stop personal inference and direct the candidate to review access. A transient failure does not select another provider. Secure the existing encryption key separately from database backups.

The official [OpenAI Python SDK ChatModel definition](https://github.com/openai/openai-python/blob/main/src/openai/types/shared/chat_model.py) listed the four requested identifiers during implementation. The documentation site and live API were inaccessible from this environment. No live entitlement or paid inference was tested.

| Display | API ID | Selection and verification |
| --- | --- | --- |
| GPT-6 Luna | `gpt-6-luna` | Recommended only when returned by the account. Synthetic selection and completion tested |
| GPT-6.1 Terra | `gpt-6.1-terra` | Conditional, requires account listing and successful probe |
| GPT-6.2 Sol | `gpt-6.2-sol` | Conditional, same checks |
| GPT-6.3 Astra | `gpt-6.3-astra` | Conditional, same checks |
| Additional chat models | `gpt-5-mini`, `gpt-4.1-mini`, `gpt-4.1`, `gpt-4o-mini` | Explicit selection only. Synthetic alternative tested with GPT-4.1 mini |

Only curated IDs from authenticated `GET https://api.openai.com/v1/models` are offered. Saving repeats discovery and sends a fixed, non-personal JSON request to `POST /v1/chat/completions` with a 512 completion-token ceiling. Personal calls use JSON object mode and the existing task validators. No strict Structured Outputs schema support is assumed. The client omits temperature and reasoning-effort overrides. Reasoning counts within completion tokens. A model can still exhaust the cap or fail a task-specific validator. Usage tracks prompt, completion, total and available cached input counts with candidate and model attribution. Responses-only models are unsupported.

## Discovery and authorization boundaries

The administrator configures the existing shared Google application and registers `https://<host>/api/v1/integrations/gmail/callback`. Existing encryption, scheduler, broker and HTTPS requirements apply. No new deployment variables, migrations, infrastructure services or volume bindings are needed. Reauthorization checks the same address and preserves cursors. An expired Google history cursor can require a bounded rescan.

The existing alert parser recognizes supported LinkedIn, Indeed, StepStone, Greenhouse and Lever links. Sender and mailbox filters still apply. It cannot retrieve every job description from an alert. Approved discovery feeds can supply a matching full description. Otherwise the Decision Centre asks for the missing details. No arbitrary linked page is fetched. Coverage depends on sender, language, URL structure and authorized feeds.

The agent uses the Phase 12.4 resolver, reviewed documents and existing supervised or manual routes. Only separately verified destinations and current delegated scope can enable autonomous execution. Starting grants no new data-transfer or submission permission. Prepared, attempted and uncertain states never count as confirmed. Production external execution remains gated.

## Evidence

All services used synthetic data. Validation used disposable PostgreSQL 17 and Redis 7, a local trusted HTTPS origin, production Next.js output, FastAPI, Celery, scheduler and native Chromium. Conditional tests used an isolated local fixture service outside Docker. No live Coolify deployment was tested.

| Check | Result |
| --- | --- |
| Backend regression | 228 passed, 15 conditional skips. This run began before the new test file and later refinements |
| Separate conditional browser suite | 15 passed, 23 unrelated cases deselected |
| Focused backend | 38 passed including all five UX-05 tests plus candidate, platform, integration and recruitment tests. Counts overlap the regression suite |
| Integrated HTTPS Full QA | 17 passed, 0 failed, 15 blocked, 0 skipped out of 32. Release readiness false |
| Authentication | Three additional authentication-only runs passed. Sanitized assertion diagnostics checked |
| Chromium workspace and UX-05 | 16 passed in the combined run. The new candidate case failed on an exact label locator, then passed separately after targeting the combobox by role and accessible name. All 17 cases passed across these runs |
| Build and static checks | TypeScript, ESLint, production build, Ruff lint and changed-file formatting passed |
| Deployment checks | Both self-contained Coolify variants rendered and passed topology checks. Alembic upgrade and schema drift checks passed |

The first concurrent run had three conditional browser failures (Playwright worker availability and two adaptive cases), an eight-second workspace diagnostic confirmation timeout, and three integrated failures (session, roles and isolation). The separate fixture and HTTPS runs cleared those failures without changing product timeouts. Resource contention is plausible but unproven.

The integrated blockers remain migration, platform administration, account security, shared AI, OCR, fact verification, assessment, language, applications, OAuth, notifications, operations, private browser execution, reporting and integrations. Separate suites cannot clear these acceptance requirements.

The controlled test in `backend/tests/test_easy.py` rejects a wrong mailbox, authorizes the expected one, saves missing settings and starts the scheduler. After sign-out a synthetic Gmail alert produces one vacancy and a missing-description decision. A permitted Greenhouse fixture supplies the complete listing. Scheduled assessment and preparation produce a tailored CV and letter. Explicit document approvals allow one prepared manual application. The test captures broker delivery and runs actual tasks, without a real submission. Other tests cover encrypted ownership, model choice, quota and denial, daily limits, plan preservation, Gmail expiration and consent filters.

### Screenshots

| Configuration | Desktop | Mobile |
| --- | --- | --- |
| Easy | [Light](screenshots/ux-05/easy-Easy-light-1440.png) · [Dark](screenshots/ux-05/easy-Easy-dark-1440.png) | [Light](screenshots/ux-05/easy-Easy-light-390.png) · [Dark](screenshots/ux-05/easy-Easy-dark-390.png) |
| Advanced | [Light](screenshots/ux-05/easy-Advanced-light-1440.png) · [Dark](screenshots/ux-05/easy-Advanced-dark-1440.png) | [Light](screenshots/ux-05/easy-Advanced-light-390.png) · [Dark](screenshots/ux-05/easy-Advanced-dark-390.png) |

These captures show a synthetic existing account with Google sign-in unavailable. For browser reproduction use the disposable history account described in [UX-04.1](UX_04_1_REGRESSION.md) and an additional fresh non-platform candidate with `EASY_TEST_EMAIL` and the same disposable `PRIVATE_TEST_PASSWORD` on trusted localhost HTTPS. The model-list test intercepts its own requests. Never supply production credentials.
