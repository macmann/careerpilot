# UX-04.1 regression report

Branch `ux-04-1` starts at merged UX-04 `6ed624d4e4059f87a70f9f5e259456e8b3d69429`. All testing used disposable local data. No employer contact, live credentials, deployment or merge.

## Findings and correction

Five targeted tests failed against the unmodified baseline. Both workflow types produced HTTP 500 with SQLAlchemy `MultipleResultsFound` after a second run. The two missing agent routes returned HTTP 404. The corrected queries select one report per candidate per workflow by descending creation time with descending ID as the tie-breaker. Tests cover no reports, a single report, both multiple-run orders, tied timestamps, recovered and current budget failures, and two candidates in one workspace.

Restored authenticated `GET /api/v1/agent/browser-capacity` and `GET /api/v1/agent/events` from `4b1470c32b5e646426c0eee56cccca314e80167f`. The latter also scopes the joined application. A source comparison found all 266 previous route declarations by module, method and path. The only other signature change was the optional recruitment event filter. Review of the changed queries found no additional unbounded single-row lookup on a multi-run table. Live decision lists remain uncapped to preserve safety-critical items.

## Controlled scenario

The backend test in `backend/tests/test_agent_history.py` starts with a qualified vacancy and prepared application, then ingests 100 distinct postings through the discovery persistence service. It adds three reports of each type, a historical cancellation, a current uncertain attempt and 105 ordered events. It checks Home data, one urgent decision, one budget wait, stable identities, bounded event order, resolved history, same-workspace isolation and deduplicated Telegram outbox entries using controlled pairing. The capacity tests cover unauthenticated access, disabled service without a probe, available, busy, unavailable and candidate-specific queued methods.

The Chromium test in `frontend/tests/agent-history.spec.ts` uses that scenario on trusted localhost HTTPS. For reproduction set `AGENT_HISTORY_TEST_EMAIL` and `PRIVATE_TEST_PASSWORD` for the synthetic account with default supervised settings. The test checks the badge, sidebar, Home, waiting and pinned uncertainty across refresh. It also checks the disabled capacity response for supervised and authorized fixture modes while the agent is stopped. Browser fixtures run separately from production configuration.

## Performance method

The evidence archive includes the benchmark source. It uses FastAPI TestClient with PostgreSQL 17 and Redis 7. Each case takes 20 sequential authenticated samples after two warm-ups. Median and nearest-rank p95 include authentication, SQL, projection and response serialization. They exclude network and rendering. SQL statement counts use SQLAlchemy cursor events. The first run overlapped other suites. A separate run followed once the test workload finished.

The controlled scenario has a single current package. Adding 2,000 older reports tests history growth with the active decisions unchanged. Marking 100 vacancies as needing descriptions tests response growth. These checks do not model hundreds of simultaneous applications or document packages. Current package validation and per-application checks can multiply database reads, and Telegram repeats projection for paired candidates. Profile representative large portfolios before increasing concurrency. No schema or indexing change was made.

## Release boundary

Both trusted local HTTPS Full QA runs reported 17 passes, zero failures, 15 blocked and zero skipped of 32. Each was followed by three passing authentication-only runs. The integration gate remains closed for migration, platform administration, account security, shared AI, OCR, fact verification, assessment, language, applications, OAuth, notifications, operations, private browser execution, reporting and integrations. See the [combined checklist](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md). Separate synthetic suites cannot clear these integrated requirements.

The first Chromium run seeded a test candidate before administrator bootstrap. The empty-database guard then skipped initial administrator creation. Three tests passed and two failed before the run was stopped, with one interrupted and nine unrun. The clean rerun initialized the administrator before seeding. No product authentication change was required.

## Measured results

| Scenario | Cards | SQL statements | Median | p95 | Median under concurrent testing |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single vacancy | 1 | 45 | 53 ms | 180 ms | 116 ms |
| 101 vacancies, both histories | 2 | 46 | 71 ms | 182 ms | 110 ms |
| Same plus 2,000 older reports | 2 | 46 | 80 ms | 136 ms | 119 ms |
| Same plus 100 open job descriptions | 102 | 46 | 93 ms | 154 ms | 235 ms |

The last three cases had the same query count. Payload grew from 1,835 to 75,915 bytes with 100 additional decisions. Latency varied under concurrent load. These small samples are local observations, not production targets. The ID tie-breaker ensures stable results when timestamps match, without inferring insertion order from random UUIDs.

| Validation | Result |
| --- | --- |
| Full backend, disposable PostgreSQL and Redis | 228 passed, 15 skipped, zero failures |
| Conditional browser fixtures, separate local processes | 15 passed, 23 deselected |
| Agent history and UX-04 tests, also in full suite | 11 passed |
| Clean Chromium workspace and historical scenario | 15 passed, zero failures |
| TypeScript, ESLint, production build, Ruff lint and format | Passed |
| Base and private Coolify Compose rendering and overlay consistency | Passed |

All evidence is synthetic. No live integrations or deployed images were validated.
