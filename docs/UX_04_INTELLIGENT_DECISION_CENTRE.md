# UX-04 · Intelligent Decision Centre

Branch `ux-04` starts at merged Phase 12.4 main `4b1470c32b5e646426c0eee56cccca314e80167f`. Local implementation only. No production rollout, credential setup or real application. The combined release gate remains closed.

## Candidate journey

Home, the navigation badges and Decisions use the same scoped projection. Opening a decision refreshes the inbox. Attention is sorted by urgency, waiting work stays outside the badge, and an uncertain submission stays visible across all three views. The candidate can follow a contextual link and return to the same decision. If the source has changed, the page reflects the new state. History shows 25 entries at a time, including completed applications, assessment reviews, document decisions, individual authorization events and inline resolutions.

## Coverage and action matrix

| Source condition | Candidate experience | Authority and outcome |
| --- | --- | --- |
| Missing prerequisites for configured assessment or preparation | Complete profile, languages, preferences or upload the active CV | Existing profile checks determine readiness |
| Pending CV fact or supporting-document extraction | See the proposed values, verify or reject, open the supporting document for conflicts | Existing knowledge validation and evidence review. One proposal per independently required action |
| Incomplete vacancy | Open the exact vacancy and supply missing description | Discovery and completeness checks |
| Assessment ambiguity, mandatory language or eligibility | Inspect the job, evidence and interpretation | Existing assessment review and independent gates |
| Document validation and approval | Open the exact job's document workspace | Exact version review. Document approval grants no transfer or submission authority |
| Controlled availability question | Answer once or explicitly save for the same employer | Rebuild current manifest and clear previous approval |
| Private form answer, sign-in or interrupted preparation | Open the exact preparation checkpoint and review or restart | Form-specific validation and human control only where supported |
| Browser pause or authentication | Open the associated Live Browser | Session ownership and controller rules remain enforced |
| Manual, supervised or delegated application | Open the application, inspect method, documents and destination | Existing review, authorization, delegation and external gates. Unsupported portals stay manual |
| Manual handoff | Record an independently checked submission or open the application for the no-send option | Candidate-attributed evidence. No automated receipt inferred |
| Queued, running, preparing, sending, capacity or allowance limit | Follow progress under waiting | No human count. Administrative restrictions remain with the operator |
| Expired personal integration | Open its connection tab with the affected record first | Existing reconnection. Shared credential failures require administrator action |
| Invalidated delegation | Review policy in Settings | Revoke or reconfirm through the existing scope review. No automatic expansion |
| Unmatched or ambiguous recruitment message | Select a scoped application or reject the match | Existing association endpoint. Matching never confirms delivery |
| Invitation or reschedule | Open the specific event and mark it reviewed | Does not contact an employer or schedule a meeting |
| Uncertain transmission | Review attempt time, available reference or linked acknowledgement, verify independently, explicitly confirm with evidence | No dismiss, retry or negative attestation here. Existing provider verification is available only on supported applications |
| Submission confirmed or cancelled | Open the historical application | Existing terminal record |

## Scope and safeguards

- The existing agent inbox remains an array. A derived key identifies candidate, issue kind and entity. A separate revision binds each action to the observed state. One application card represents its current execution step. Form fields stay together in the authoritative form. Distinct document and message decisions remain separately actionable.
- The API locks the candidate and checks state again before inline mutations. Domain validation remains responsible for changed documents, manifests, evidence conflicts and ownership. The UI refreshes cached data after writes. No approval or execution endpoint was added to Decisions.
- Reuse is deliberately narrow. One replaceable, candidate-confirmed Boolean rule covers the exact controlled follow-up interview question for the named employer for 30 days. It records source application, confirmation time, revision and expiry. No units apply. Changes to the active CV or verified facts invalidate it. Existing verified screening facts take precedence. Edit renews the term and revocation removes future eligibility for reuse. A one-time answer stays application-specific. This rule cannot answer salary, legal, consent, credential, signature or private portal questions.
- Telegram uses the existing paired outbox, mute preferences, summaries and quiet hours. Generic links require sign-in and matching ownership. Notification identifiers suppress unchanged alerts. Telegram never receives the proposed values, CV, subject or confirmation reference. A message may already have been delivered when its decision changes.
- No migration, new service, new secret, volume change or relaxation of browser, authentication or submission controls. A large live inbox costs more than a cached count because the projection reads source state. The history is an operational record of supported resolutions, not a reconstruction of every past source edit. Test large portfolios, accessibility with assistive technology and notification throughput on the target host.

## Repeatable checks

Use disposable services and synthetic data only. Keep all external execution switches off on deployed infrastructure.

1. With the backend test environment pointed at disposable PostgreSQL 17 and Redis 7, run Alembic upgrade and schema check. Run `pytest -q tests` and `pytest -q tests/test_decisions.py` from the backend. The decision tests prepare real packages using the repository’s controlled provider and check candidate isolation, stale revisions, bounded history, optional reuse, interview association, notification deduplication and outcome protection. The private form and applicant tests need the isolated browser test socket. Run the separate conditional browser fixtures with a disposable portal.
2. Run `ruff check app tests` and `ruff format --check app tests` in the backend. In the frontend run `npm run typecheck`, `npm run lint` and `npm run build`. From the repository root run `python scripts/private-compose.py --check` and `python scripts/check-private-compose.py`.
3. Exercise the production frontend over trusted local HTTPS using a disposable backend, worker, scheduler and controlled simulators. Run the workspace, forms, private-browser and supervised Playwright specs. Run the approved and uncertain employer response variants separately.
4. For `frontend/tests/decisions.spec.ts`, reuse the supervised test credentials and case map. In the manual case seed one pending skill and one unmatched interview invitation. In the uncertain case run the existing supervised uncertainty test first, leaving its execution unreconciled. Set `DECISION_SIMULATOR=local-only`, use the trusted localhost origin and set `UX_SCREENSHOTS` to an empty evidence directory. Run the decisions spec on that database before cleanup. It checks Home, sidebar, header, decision count, keyboard review, linked navigation, history, invitation and persistent uncertainty.
5. Run the integrated Full QA plan via a disposable platform test owner. Keep its blockers separate from standalone test results. Consult [combined acceptance](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md) before considering any production change.

For the second Decisions spec use a separate test-only deployment with a controlled `fixture_playwright` execution in `needs_input` and one queued agent discovery run for the same synthetic user. Set `DECISION_FIXTURE_EMAIL` to that test login, keep `DECISION_SIMULATOR=local-only` and run the test matching `optional reuse`. Never enable application fixtures in production.

## Visual evidence

All screenshots use disposable data from the authenticated local web application. The original PNGs are in [screenshots/ux-04](screenshots/ux-04).

| Journey | Captures |
| --- | --- |
| Manual review, suggested skill and unlinked message | [Light desktop](screenshots/ux-04/decisions-desktop.png) · [Dark desktop](screenshots/ux-04/decisions-desktop-dark.png) · [Light mobile](screenshots/ux-04/decisions-review-mobile-light.png) · [Dark mobile](screenshots/ux-04/decisions-review-mobile-dark.png) |
| Agent waiting beside one genuine decision | [Queued discovery](screenshots/ux-04/decisions-waiting.png) |
| Application-specific screening | [Opt-in](screenshots/ux-04/decisions-screening.png) · [Saved scope, edit and revoke](screenshots/ux-04/decisions-saved.png) |
| Recruitment | [Linked interview](screenshots/ux-04/decisions-interview.png) · [Resolution history](screenshots/ux-04/decisions-history.png) |
| Uncertain transmission | [Light desktop](screenshots/ux-04/decisions-urgent-light.png) · [Dark desktop](screenshots/ux-04/decisions-urgent-dark.png) · [Light mobile](screenshots/ux-04/decisions-mobile-light.png) · [Dark mobile](screenshots/ux-04/decisions-mobile-dark.png) |

## Local validation

| Check | Result |
| --- | --- |
| Disposable services | PostgreSQL 17 and Redis 7, Alembic upgrade to head and schema check passed |
| Full backend regression with the isolated private Chromium runtime | 221 passed, 15 conditional skips, 0 failures. One Starlette TestClient deprecation warning |
| Focused UX-04 and applicant contract rerun | 24 passed, 0 failures. Includes the four decision tests and additional assertions on delegated waiting, revocation and uncertainty. This overlaps the full suite |
| Conditional browser and agent fixtures | 15 passed, 23 deselected in the targeted run. Local processes and controlled portal, outside Docker |
| HTTPS Chromium workspace, forms, private browser and supervised suite | 24 passed, 1 skipped for the alternate uncertain simulator configuration. The separate uncertain configuration passed 1 test |
| Decisions over HTTPS | 2 passed across separate disposable setups. Keyboard, linked navigation, history, mobile overflow, both themes, tab changes, refresh, inline fact, interview association, screening reuse and waiting count |
| Integrated HTTPS Full QA | 32 planned, 17 passed, 0 failed, 15 blocked, 0 skipped. The runner reported release readiness false. Three additional authentication-only runs passed |
| Static and build | TypeScript, ESLint, Next.js production build, Ruff lint and formatting passed |
| Compose | Both rendered Coolify variants, private overlay consistency and the separate production topology passed using disposable settings |

The evidence covers multiple controlled journeys. The integrated run used the local HTTPS stack and the implementation under development. It was not a deployment of a final image. The blocked modules, required independent checks and rollout order are recorded in [the acceptance checklist](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md). No Docker image acceptance, VPS load test, live AI spend, authorized discovery account, Gmail mailbox, Telegram recipient or employer endpoint was validated. The direct-employer adapter is a controlled contract. Real supervised and autonomous employer applications remain unverified and disabled by default.
