# UX-07 · Intelligent matching and vacancy experience

Branch `ux-07` starts at UX-06 on `origin/main`, `51a2d366d8e36fb73f81db3c1450e09932879e4f`. Production acceptance remains open. All data used here is synthetic. No production mailbox, real AI provider, employer or application destination was contacted.

## Investigation and evidence

| Finding | Reproduction and cause | Change and check |
|---|---|---|
| 01 · Combined alert title | The UX-06 parser retained “Product Manager – Satellite Monitoring Systems at Rheinmetall · Bremen” as the title, leaving both fields empty. The old resolver required a native board link. | Split isolated English/German headings and labelled cards. Confirm unique authorized board identity. See test_identity, test_bulk_recovery and test_mail_to_prepared_after_logout. |
| 01 · Incomplete LinkedIn vacancy | A job link or teaser did not supply a usable JD. Having an alert never establishes permission to crawl a board. | Retain excerpt separately from the selected complete revision. A cross-platform controlled Gmail alert now continues via a matching feed while the unrelated employer stays in Decisions. |
| 02 · Very low score, sparse facts | The assessment prompt receives verified structured facts and candidate instructions. The CV file, unconfirmed suggestions, unrelated personal fields, stale source links and expired qualifications are excluded. The profile could pass the former presence check with only one skill. | Expanded role and dated project representation, extraction guidance, grouped role review, coverage counts, timestamps and a provisional decision. test_history_and_coverage checks that three unverified roles stay private, the result requires review and recovery reuses cached stages. |
| 03 · Duration | UX-06 required a named skill with years even for verified, sustained employment. | Conservative interval union and explicit declarations. test_overlap checks partial dates, overlapping roles, unrelated work and a separate skill duration. |
| 04 · Fragmentation | Model categories were capped by an unweighted mean of individual requirements. Duplicates and wishes depressed the cap. | Consolidate equivalent competencies, distinguish alternatives, reduce optional influence and show missing evidence. See scoring benchmark. |
| 05 · Before assessment | The former page always rendered three assessment commands and empty gate panels. | Retrieval, inline editing, blocked profile, readiness and actual queued/running stages have distinct views. The workspace test checks for absence of empty panels. |
| 06 · Completed result still pending | The page heading used discovery state while a separate component displayed the decision. | Shared list/detail projection and a separate execution resource. Profile regression asserts both show qualified and previous decisions remain available. |
| 06 · Language, clutter and JD | The provider prompt lacked the interface locale. Evidence, actions and unformatted text competed with the outcome. | Prompt and cache keys include locale. English/German summary labels, original quotes, responsive summary and secondary controls. test_locale_and_injection_boundary checks the prompt. Real model adherence is unverified. |

The reported 8% KATHREIN and 3% Lucid Labs assessments could not be reconstructed from their scores alone. A mention of “AI enablement” in an explanation does not prove which inputs were sent. Check the original artifact, CV revision, confirmations and current profile counts before attributing a production discrepancy to extraction or reasoning.

### Before and after with fixed match labels

One synthetic, mandatory product management requirement and two identical optional consulting gaps. Same model ceiling of 95 in both runs. The sparse record contains title and “AI enablement” only. The detailed record adds January 2018 to December 2025 and continuous product management, GenAI delivery, stakeholder discovery and roadmap ownership. These are category scores in a controlled rules probe. The supplied match label in the no-duration rows is deliberately constant to isolate aggregation.

| Verified fields | Minimum | UX-06 | UX-07 |
|---|---|---:|---:|
| 2 | 5 years | 0 insufficient | 0 insufficient |
| 4 | 5 years | 0 insufficient | 89 matched |
| 2 or 4 | none | 33 | 89 |

The rich DOCX journey confirms two employment records, education, a quoted skill and German A1. Only employment, education and the skill reach professional comparison. Language follows its independent path. The protected source remains available for review. A provider can still omit material evidence. Confirming a role is a human assertion about its contents.

### AI Product Manager comparison across revisions

The archive contains a second Python probe and sanitized field inventories. The same fixture ran against the archived UX-06 backend and the UX-07 working tree. It represents two verified jobs, one skill, a dated AI project, an adoption achievement, an MSc and a separately verified German A1 record. The JD includes five years of product management, optional consulting mentioned twice, discovery, client-facing AI delivery, engineering leadership and mandatory German C1. The fixture supplies match labels and a 95 category estimate per category to isolate the effect of evidence rules.

| Input | Experience | Skills | Responsibilities | Weighted fit | Mandatory German |
|---|---:|---:|---:|---:|---|
| Only a title and AI enablement, either revision | 0 | 0 | 0 | 0 | fail |
| Detailed career, UX-06 | 0 | 95 | 95 | 59 | fail |
| Detailed career, UX-07 | 89 | 95 | 100 | 94 | fail |

Both full projections passed six records, with UX-07 additionally preserving the role's industry and project dates. The largest loss was in the duration rule. Confirming richer facts still matters. The new rules leave the sparse input at zero and the decision layer treats missing material evidence as provisional while respecting the failed gate. This probe begins at structured evidence. It does not measure live AI recall on an uploaded CV.

## Scoring and interpretation

1. Validate source excerpts, referenced requirement IDs, verified fact IDs and eligible fact categories. Ask for cross-language equivalence, outcomes and transferable work, retaining quotes in the source language. No model command can authorize an application.
2. Direct, transferable, partial, contradicted and insufficient labels contribute 100, 75, 50, 0 and 0 respectively. Unknown evidence remains in the denominator. Optional context is non-assessable. Mandatory items cannot be labelled out of scoring as context.
3. For timed requirements take the larger of named verified skill duration and the union of supported employment/project months. Require corroborating work and role alignment or explicit continuity. Use the latest possible start month and earliest end month for partial years. Count completed months only, cap at today and never add declarations to overlapping intervals. A shortfall limits a positive match to partial or insufficient. Scope matching is conservative and depends on wording. Open-ended ranges are evaluated at inference time.
4. Per category take the best alternative, and the weaker match and greater weight for a repeated normalized competency. Importance units are 8 for core, 6 for important unclear duties, 2 for preferred and 1 for optional. With core evidence the combined preference weight is capped at one quarter of core weight (20% of the resulting total). Round the evidence mean. For one core competency alone retain the lower of the model assessment and the evidence ceiling. Multi-competency scores use the validated labels to avoid a second fragmentation penalty. Categories consisting only of preferences are collectively capped at 20% when positive core weights exist. Renormalize configured weights and round the final score half up. Nested caps are separate. A model may still split synonyms across categories.
5. The default 75% threshold is unchanged. No core, no usable score, substantial exclusions, a long CV without detailed work, limited evidence across multiple core groups or at least half the material requirements unknown produces a provisional review. A narrow, single-criterion assessment can still show limited coverage. Mandatory failure takes priority over provisional review. Eligibility, uncertainty, geographic rules, candidate exclusions and duplicate safeguards remain independent. No probability of hiring is implied.

### Synthetic benchmark

Five profiles each run the ten cases below. AI product management covers client-facing AI products, product discovery, cross-functional leadership and German C1. Other profiles cover retail product, delivery governance, software engineering and physiotherapy. The harness injects match labels so every profession exercises the same invariants. It cannot measure a model's ability to infer those labels. Coverage here means known status among three core items, including known mismatches. The unverified case invokes the rules directly. Normal orchestration blocks an empty verified profile earlier.

| Case | Expected score | Actual | Known | Gates | Expected and observed |
|---|---:|---:|---:|---|---|
| Direct | 90–100 | 100 | 3 | pass | qualified |
| Strong transferable | 75–90 | 83 | 3 | pass | qualified |
| Moderate | 55–74 | 67 | 3 | pass | below threshold |
| Weak | 10–35 | 17 | 3 | pass | below threshold |
| Different profession | 0–10 | 0 | 3 | pass | below threshold |
| Incomplete | 15–45 | 33 | 1 | pass | review |
| Unverified | 0 | 0 | 0 | pass | review |
| Missing optional consulting | 80–95 | 96 | 3 | pass | qualified |
| German A1 vs C1 | 90–100 | 100 | 3 | language fail | stop |
| Work permit unknown | 90–100 | 100 | 3 | authorization review | review |

All 50 recommendations matched their expected outcomes. No false qualifications or false rejections against those fixtures. All five optional cases exceeded the original estimate by one point. The first run failed those five range assertions. One repeated preference has weight 1 against 24 core units, yielding 96%. The retest checks this arithmetic explicitly and retains the original forecast. No scoring change was made to force the benchmark. Live variability, employer compatibility and population-level accuracy are unknown.

## Retrieval capabilities

| Source | What can run | Boundary and fallback |
|---|---|---|
| Gmail, pasted EML, text and HTML | Extract isolated headings, unique labelled details, platform IDs, posting date, salary, application links, excerpts and explicitly marked full descriptions. Existing canonical matching and version selection run first. | No fuzzy cross-card inference. Extraction labels indicate provenance, not statistical confidence. Conflicting or unstructured fields may remain unknown. |
| Optional Gmail AI assistance | Opt in to alert title parsing in Gmail settings. At most one eligible, unstructured heading with spaced dashes per sync. One budgeted call, no automatic model fallback. Require non-overlapping verbatim title, company and place. | Disabled by default. No whole message, URL, sender, attachments or mailbox credentials in the inference payload. An anchor itself can include personal text. Review source trust before opting in. |
| Greenhouse and Lever | Existing enabled and authorized board. Native URL/ID or one employer board with a unique title and location match in a complete sample. Preserve user-edited identity fields. | Titles and locations must match after whitespace/case normalization. Multiple possible boards, partial samples, identity conflicts and missing grants require human review. |
| LinkedIn, Indeed and StepStone | User-supplied URL, selected job-alert content, pasted description or a separately authorized employer match. | No direct crawling, sign-in automation, inferred network permissions, CAPTCHA handling or authenticated board access. No universal integration rights established. |
| Public employer page | A separately approved exact HTTPS URL mapped to a careers account. Read one JobPosting with matching employer. Date expiry, multiple records, redirects, wrong MIME type and unsafe network addresses fail closed. | No search engine, URL guessing, query strings, credentials or scripting. Only approved operators should configure safe read-only destinations. A JSON-LD listing shorter than 180 characters stays partial. |
| Private Chromium | When authorized, enabled, offline and within time and capacity limits, read a single schema.org JobPosting microdata root in downloaded HTML if JSON-LD is absent. | Requires an approved candidate, display-check mode and browser permission. No dynamic JavaScript rendering. The signed offline reader was exercised separately from the mocked public response. |
| Manual | Open the source in a separate tab and paste the title and full JD inline. Matching can proceed without employer identity. | Confirm employer before preparation. Missing title, partial/restricted content, link-only text, low word diversity, trailing ellipses and known access prompts cannot establish readiness. These are heuristics, not a guarantee of completeness. |

Use **Jobs → Discovery sources → Employer feeds** to authorize a board. An optional deployment variable `JOBROVO_PUBLIC_LISTINGS` is a JSON object mapping a board account to a single permitted page, for example `{"example_role":"https://careers.example.org/jobs/123"}`. Use adapter `careers`, the identical account alias and the employer name on the page. Only grant access for content the operator and candidate may retrieve and store. Empty is safe. The optional mapping is infrastructure policy, never a secret or redirect service. It must not point at state-changing endpoints. Authorization of an ATS does not authorize an arbitrary corporate site. Multiple independent sources for the same employer may require operator disambiguation.

**Retry incomplete vacancies** selects up to ten targets for one authorized board from the most recent 100 incomplete vacancies, prioritizing fewer attempts. It is not scoped to the current search filter. An active discovery execution prevents duplicate scheduling. Use per-vacancy retry for a specific older item. The agent checks at most 100 incomplete records per pass with one bounded retrieval dispatch. The existing daily limits, cooldown, scheduling, stage keys and queue remain in force. It may retry an interrupted run once. A successful edit or retrieval changes the selected JD and the missing information decision disappears from the current view. An active eligible agent picks up work on its next pass. Refreshing or closing a tab does not drive the worker.

## Upgrade, rollback and owner UAT

1. Back up the database, private volumes, keys and current Compose configuration. Record the previous revision. Keep submission, transfer, delegation and destination policies unchanged. No schema migration or new volume is needed.
2. After separate approval, drain in-flight tasks and deploy matching API, worker, scheduler and frontend images. Rebuild the private runtime for the optional reader. Use either existing Coolify configuration. Leave the optional mapping empty unless approved. Verify revision, migrations, HTTPS and runtime health.
3. Review CV evidence against a disposable candidate and approved mail examples. Inspect the active CV version and profile counts. Reconfirm stale roles. Reassess individual historic vacancies to opt in to method ux07.1. A method-only difference suppresses automatic reruns. Changes to live inputs such as a new profile, changed JD, locale or time-sensitive eligibility can still schedule bounded work.
4. Verify a known employer match, unsupported source, profile recovery and interrupted workflow. Compare current and historical decisions before and after logout. Check the original-language evidence, English/German explanations, German A1/C1 denial and a missing work permit. Check the Decision Centre and notification destinations with separate permission. Record service cost, memory, false outcomes and the owner's judgement on real data. Do not exercise submission as part of this test.
5. For rollback pause scheduling, drain workers and revert all images and Compose together. Remove any careers board configuration first. New fields stored in JSON records can be incompatible with older strict validators. Rehearse restoring the pre-release database and matching private files in isolation and reconcile any intervening changes before cutover. Never drop volumes or silently discard user updates.

The [production acceptance checklist](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md) remains authoritative.

## Validation environment and measurements

The local harness used isolated PostgreSQL 17 and Redis databases, a synthetic HTTPS origin with its own trusted CA, Next standalone, FastAPI, Celery, beat, a QA runner and Chromium. The private socket service ran with the offline network filter. No public host, paid key, real OAuth mailbox, live messaging recipient or external submission was used. The production flag for application fixtures stays false. Conditional tests ran against a separate controlled portal. The harness started from the UX-06 checkout with working-tree edits. Its revision variable therefore reflects the parent, not a deployed UX-07 image.

- TypeScript, ESLint, production build and Ruff passed. Alembic upgrade and schema check found no pending operations. Docker Compose v2.40.3 rendered the base and optional browser configurations. The generator and topology check passed. No production container rollout or Coolify acceptance was performed.
- 49 early targeted tests passed. An initial backend run was stopped at 92 passes and 15 conditional skips when the profile snapshot and locale code changed. The replacement run uses all final production code. Focused UX-07 plus UX-06 UAT tests passed 81 cases. The final UX-07 test selection passed 58, including two additional profile and title-assistance tests collected separately from the main run. Counts overlap. An isolated title test first lacked a running database and was rerun with PostgreSQL and Redis.
- One two-item retry, including duplicate enqueue rejection and replay, took 0.698 s and one simulated Greenhouse request. The controlled German/English CV and Gmail journey uses a native ATS link in one variant and a LinkedIn-style source with a unique feed match plus an unrelated unsupported vacancy in the other. It verifies logout, rediscovery, assessment and preparation of two documents awaiting approval.
- Four controlled provider configurations exercised invalid JSON structure, one bounded repair and three valid stages. The test recorded four requests and 348 simulated tokens per run (18 + 3 × 110). The first budget-blocked attempt made no call. No live price or model behavior follows from this fixture. A repeat with identical input made zero new calls. The profile test blocks a second queued assessment and recalculates from cached stages after resolving unseen facts.
- Full QA passed 17 of 32 planned scenarios, with zero failed and 15 blocked. Authentication-only passed three times. The blocked groups were migration, platform administration, account security, shared AI, OCR, fact verification, assessment, language gate, applications, OAuth, notifications, operations, browser execution, reporting and integrations. Separate regressions exercise portions of these groups. The QA runner's release-ready flag remains false. Summed scenario time was 62.03 s and peak runner RSS 140,548 KiB.

| Controlled model label | End-to-end seconds | Worker-reported ms | Process high-water KiB |
|---|---:|---:|---:|
| gpt-6-luna | 0.898 | 667 | 215836 |
| gpt-6.1-terra | 0.787 | 295 | 219072 |
| gpt-6.2-sol | 0.960 | 672 | 219132 |
| gpt-6.3-astra | 2.526 | 1692 | 219360 |

The last column is the cumulative test process peak, not incremental model memory. These timings include local contention. List and worker passes share profile data for one candidate but still load job-specific decisions, duplicate checks and JD versions per row. Prefer short pages and small batches. The browser remains single-session. Host memory, Chromium child processes, actual external latency, OCR peaks and competing workloads must be checked on the target 4-vCPU, 8-GB VPS.

### Final regression

- The replacement backend run completed in 18 min 14 s with 315 passed and 15 conditional skips. The additional two UX-07 profile tests passed in the separate 58-test selection. No backend failures. The FastAPI test client emitted a deprecation warning.
- All 15 conditional cases passed on the final local Chromium fixture run in 130.02 s, with 23 unrelated cases deselected and two warnings. The private runtime and the controlled application fixtures used isolated test infrastructure.
- Five 20-job document batches took 24.77–47.71 s per test including setup, assessment, cold and warm runs. Each checked 20 cold calls, 1,980 fixture tokens, zero new calls on a warm repeat and reuse of all 20 packages. The two controlled logout journeys took 27.24 and 17.52 s including setup.
- A two-second sampler observed up to 137,000 KiB RSS in the single Celery worker during the first HTTPS session. It excludes the separate browser and other services. This measurement is no guarantee of production capacity.
- The first Chromium run passed 17 of 19. Two tests assumed English disclosure labels after switching the workspace to German. Updated selectors exercised the German labels and scoped the profile warning. The complete rerun passed 19 of 19 in 6.3 minutes on a fresh instance. Type checking and lint passed again.

### Visual review

[Selected captures](screenshots/ux-07/) include the real local UI with a controlled worker and a broader synthetic response matrix. The archive includes all 78 matrix captures, 13 states × 1440/1280/390 px × light/dark. The test checks document width on every capture. The synthetic vacancy responses do not change unrelated workspace indicators such as global agent state. The separate end-to-end UI test uses the real API, queue and worker, with simulated model and feed responses. Visual inspection included both themes, looking at mobile summary placement, failed eligibility alongside high fit, action placement, expanded evidence and JD spacing. Native browser interaction and validation remain necessary on owner devices.

### Repeating the checks

Use disposable services and storage only. Start with `alembic upgrade head` and `alembic check` in the backend environment. Run `python -m pytest -q tests` with the isolated private socket and separately enable the controlled applicant fixtures in the test harness. Run `python -m pytest -qs tests/test_ux07.py tests/test_ux07_profile.py tests/test_uat.py` for benchmark rows and timing probes. Run `ruff check app tests` and the private runtime lint check. From the project root run `python scripts/private-compose.py --check` and `python scripts/check-private-compose.py`. In frontend run `npm ci`, `npm run typecheck`, `npm run lint` and `npm run build`. Follow the UX-06 disposable HTTPS setup and run the Chromium workspace, agent history, Easy and UAT specs together. Set UX_SCREENSHOTS to an isolated output directory. The simulated worker response example in the archive is for localhost test use only.

### Remaining boundaries

- Core vacancy outcomes and evidence are shared. Home, the application workspace and Telegram still have their own presentation and delivery rules. The controlled QA does not establish exact wording parity across these views or prove external delivery.
- Only matched authorized sources can recover a title-only alert automatically. Without an existing board identity or enough metadata for a unique match, manual entry is necessary. A careers mapping does not cascade across multiple ambiguous board grants. No historical mailbox replay occurs.
- The model is asked to use the configured locale. Some technical controls, provider errors, imported fields and diagnostic explanations can still use their source language or English. A change to the locale can invalidate assessment caches.
- High-risk profile material remains individually verified. Bulk confirmation remains restricted to unambiguous directly quoted skills. Dates and wording still need review, especially translated or intermittent responsibilities. Duplicate weighting depends on the model returning consistent competency labels within a category.
- The offline browser reader and authorized static fetch were tested independently. End-to-end public employer connectivity and production private runtime capacity require owner verification. The local tests cover duplicate dispatch, cache recovery, configuration changes and queue processing, without simulating every possible hard process interruption.
