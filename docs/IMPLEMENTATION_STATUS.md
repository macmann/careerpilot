# Implementation status

## Implemented

Phase 01 includes a Next.js interface, FastAPI APIs, Alembic/PostgreSQL migrations, workspace-scoped sessions and account management, candidate profile and settings persistence, a Fernet credential vault, private PDF storage and audit events. Celery handles manual and scheduled diagnostics. Execution and scheduling state live in PostgreSQL. The standalone Compose override adds PostgreSQL and Redis and publishes only the loopback frontend.

The uploaded Phase 01 brief is preserved in [requirements](REQUIREMENTS.md). The initial repository was empty, so a separate JobRovo Requirements V1.1 document was unavailable. The application uses native HTML controls with accessible labels and Tailwind CSS in place of a separate component library. Recharts is deferred until there are production metrics.

## Validation

- Dependencies installed with npm and uv. Both dependency lockfiles are included.
- Ruff, ESLint, TypeScript, Alembic migration and Next.js production build checks ran locally.
- Production and standalone Compose configurations validated. Both images built in Codex Cloud using the Cloud CA as a build secret. The standalone stack reported healthy frontend, backend, worker, scheduler, PostgreSQL and Redis services, with a successful one-shot migration.
- Seven backend tests passed against disposable PostgreSQL and Redis. Fresh and repeat migrations, schema drift, security, persistence, file access, and diagnostic transitions were exercised. The test runner emitted a Starlette compatibility deprecation warning.
- Two Chromium tests passed against the Compose stack. They exercised login, onboarding, protected routes, profile and settings forms, PDF download, manual and scheduled Celery results, mobile navigation, theme, loading and service error states, and logout.
- A production-mode backend probe using separately provisioned PostgreSQL and Redis URLs confirmed readiness, production cookie flags, temporary administrator onboarding, and disabled API documentation.
- A forced Compose recreation preserved the test account, profile, settings, PDF contents, execution history, and saved schedule. Readiness and component checks passed after the recreation.

## Remaining work

- Verify the repository branch, network attachment, HTTPS, environment secrets, persistence, coordinated backup restore and resource usage on the actual Coolify/Contabo deployment.
- The credential vault currently stores data for future providers. Notification delivery, AI provider calls, browser automation, email and job discovery are future work. The interface locale affects date formatting, while the application UI is English.
- Diagnostic schedules use fixed elapsed intervals and an IANA timezone for display. Calendar and active-hour schedules belong to subsequent phases.
- Automated key rotation, full content scanning, orphan cleanup and self-service privacy workflows are future operations. See [security](SECURITY.md).

## Phase 02

Candidate Profile now includes persistent onboarding, typed candidate facts, CV upload and selection, and review of AI-suggested facts. Agent Settings contains independently versioned preference, assessment, language, document, automation and source configuration. Integrations manages an OpenAI or compatible provider, per-task routing, usage and budgets. CV extraction, CV parsing and instruction interpretation use persisted Celery execution records. Mandatory language and professional threshold decisions are separate deterministic interfaces.

### Verified in Codex Cloud

- Backend Ruff checks and 18 PostgreSQL/Redis tests passed, including the seven Phase 01 regression cases. Provider responses were simulated for parsing, preference interpretation, model listing and budget tests.
- Frontend lint, TypeScript and the Next.js production build passed. Both Phase 01 Chromium checks passed. The Phase 02 Chromium check passed separately after correcting the selector and fact label.
- An upgrade from `0001` to `0002_candidate` preserved seeded users, candidate profiles, settings, file metadata and execution rows. The migration drift check passed.
- Production and standalone Compose validation passed. Both Docker images built using the Cloud CA. The migration completed and the standalone services were healthy. A PDF uploaded through the frontend proxy was extracted by Celery and downloaded byte-for-byte.

### Remaining verification and limitations

- Verify live provider behavior, supported model parameters, Coolify network access, and backups on the target deployment. The test workspace had no live provider credential.
- Only a single selected provider configuration is supported per candidate. Fallback routing selects another model on that provider. A compatible endpoint with no model list needs a working model metadata endpoint for the connectivity test.
- Monetary limits use conservative input estimates, configured per-model prices and provider-reported counts. Unknown recent costs can block budgeted requests. Interrupted workers may leave billable calls without a usage record. Provider billing remains authoritative.
- Sections support individual fact verification and overall confirmation. Bulk section approval, full account erasure, automatic retention, OCR and cancellation of candidate jobs remain open.
- Job discovery, live vacancy scoring, document generation and external application execution remain planned. Setup and policies alone do not schedule or submit real applications.

## Phase 03

The Discovered Jobs workspace imports direct vacancy URLs, pasted text or structured HTML, native alerts and previous applications. Authorized public Greenhouse and Lever boards run through Celery. Discovery records per-source failures, new and reused listings, JD changes, and pending work. Scheduled discovery has its own enable switch, execution limits and local active hours. Search terms are explicit or derived deterministically from the candidate's existing target roles.

Vacancy details show source links, JD versions, availability, manual decisions and processing history. Users can review ambiguous duplicates, merge or separate listings, and preserve previous applications. Current professional, threshold, language and document fingerprints let Phase 4 identify which inputs changed. Discovery uses zero AI calls.

### Verified in Codex Cloud

- 28 backend tests passed with PostgreSQL and Redis. Ruff lint and formatting, frontend ESLint and TypeScript checks passed. The frontend production build passed in Docker.
- All four Chromium checks passed against the standalone stack, including the Phase 1 and 2 flows and the Phase 3 import, deduplication, skip/restore and mobile check.
- Both Docker images built using the Cloud CA. Production and standalone Compose configurations validated. The standalone migration and backend, frontend, worker, scheduler, PostgreSQL and Redis health checks passed.
- A seeded upgrade from `0002_candidate` to `0003_discovery` preserved account, candidate, settings, file metadata, execution and configuration history rows. Alembic reported no schema drift.
- A real Redis/Celery fixture run persisted one successful source despite a second source failing. A repeat run reused the vacancy and JD version. Backend checks also covered unauthorized or cross-owner access, unsafe URLs, redirects, oversized responses, schedule isolation and cancellation.

### Remaining limitations

- Greenhouse and Lever conversion and worker behavior are fixture-verified. Cloud egress blocked live provider probes. Verify authorized public boards on the target Coolify deployment. LinkedIn, Indeed and Stepstone use candidate-provided URL, alert and JD imports while authorized automated access remains unavailable.
- The employer adapters retrieve one bounded feed response per attempt, with local filtering and fixed serial requests. Rich structured query translation, feed pagination, source-specific schedules and automatic detection of closed listings remain open. A missing listing never closes a vacancy. Explicit expiry dates support expired history.
- Alert parsing supports direct supported links and titles where anchor text is present. Redirect-only links, attached mailbox automation and comprehensive employer extraction from arbitrary alert formats remain open.
- No live professional or language assessments, generated documents, or external application submissions run. Assessment result storage is Phase 4. Full candidate vacancy export/erasure and automated retention remain open.

## Phase 04

Assessments now use separate validated AI artifacts for JD requirements, language requirements and professional matching. The backend computes the weighted score and combines independent professional, mandatory language and other eligibility gates. Assessment history, review, batch progress and qualified vacancy handoffs are candidate-scoped. Valid cached artifacts survive unchanged discovery and configuration changes that do not alter inference inputs. Manual assessment is the default.

### Verified in Codex Cloud

- 36 backend tests passed against PostgreSQL and Redis. Relevant cases include mandatory versus optional language, threshold boundaries, reuse after language and threshold changes, changed JDs, application history, human interpretation correction, fabricated quotes or fact IDs, budget blocking and candidate isolation. The test runner still reports the existing Starlette compatibility deprecation warning.
- Frontend ESLint and TypeScript passed. Five Chromium checks passed against the standalone stack, including the Phase 1–3 workflows and the new assessment settings, blocked readiness and asynchronous progress path.
- Both Docker images built using the Cloud CA, including the production frontend build. Production and standalone Compose configurations validated. The migration and all standalone health checks passed.
- A seeded upgrade from `0003_discovery` to `0004_assessment` preserved accounts, candidate configuration, file metadata, execution rows and existing vacancies. Alembic reported no schema drift.
- A real Redis/Celery fixture run produced a 95% professional match blocked by the mandatory language gate. The cached threshold recalculation completed with zero new AI calls. Actual provider requests were simulated by deterministic responses, including the returned usage fields.

### Remaining verification and limitations

- Verify live provider behavior, supported model parameters, extraction quality, token usage, actual billing and the Coolify target environment. The workspace validation used test credentials and controlled output.
- Matching validates evidence excerpts, record ownership and applicable fact sections. Semantic matching and inferred language wording still require validation on real examples.
- Synchronous policy updates recalculate up to ten recently assessed vacancies with reusable artifacts. Older stale results remain in history and require batch recalculation before qualification. The review correction form directly supports language interpretation. Other corrections use verified facts or edited JD inputs.
- Running assessments stop between stages on cancellation. A request already in flight can finish and incur a provider charge. Budget bounds and estimated costs depend on configured limits, price data and reported usage.
- Phase 5 has current qualification inputs and evidence references. Document generation and submission remain planned. Phase 3 employer feed restrictions remain in effect.

## Phase 04.1

External integration settings now configure Adzuna, Jooble, Arbeitnow, Greenhouse, Lever, Personio, administrator-approved REST and remote MCP, and Gmail. Instances use the existing encrypted vault and discovery worker. Quota reservations, observed requests, configurable cost estimates and stored vacancy coverage are visible. Geographic search supports country lists, nationwide and custom city targets, radii, work arrangement and conservative remote eligibility checks.

Google OAuth binds authorization to the expected mailbox, active session and one-time browser state. Scheduled Gmail synchronization uses history cursors and durable message IDs and parses recognized vacancy links without following redirects or retaining raw email. All sources use the canonical vacancy pipeline. Partial descriptions remain ineligible for assessment and cannot replace a known complete JD. Default geography preserves existing Phase 04 decision fingerprints.

### Validation

- 42 backend tests passed against PostgreSQL and Redis. Controlled results include a ten-listing paginated Adzuna import with six new and four reused vacancies, cross-provider consolidation, quota blocking, a partial JD kept out of assessment, MCP tool allowlisting, one-time Gmail authorization, and five native links imported once across two mailbox polls.
- Frontend ESLint and TypeScript passed. Both production Docker images built. The existing Compose services started and reported healthy. All six Chromium checks passed against the healthy standalone stack, including integration configuration and multiple geographic targets.
- Seeded migration from `0004_assessment` to `0005_integrations` preserved accounts, settings, candidate files, vacancies, execution history and assessment artifacts. Alembic reported no drift.

### Remaining limitations

- Cloud egress blocked documentation and provider probes. Provider auth, pagination contracts, compliance terms, Google refresh and revocation, provider billing and target-host deployment require live verification.
- Indeed MCP and direct board discovery remain restricted. Optional JSearch was left disabled pending permission verification. The configured MCP client uses a constrained Streamable HTTP implementation with bearer authentication. General-purpose MCP OAuth enrollment and SDK-based protocol coverage remain open.
- Gmail parses supported direct links. Redirect-only alerts, complete metadata extraction for arbitrary email layouts and provider-specific data-retention automation remain open. No unrestricted URL enrichment is enabled.
- Geography uses ISO country labels and a starter city list with custom entry. Ambiguous distance or remote eligibility requires review. Coverage reflects stored results and observed requests rather than total market coverage.

## Phase 05 application documents

Implemented protected-fact selection, PDF and DOCX outputs, persistent review, private storage, bounded batch processing and a dynamic exact-file handoff. The default generation strategy is extractive. Remaining work includes richer prose, additional language coverage, target-host throughput validation and Phase 06 submission authorization.

Validation in the disposable Cloud environment covered clean installation and upgrade from `0005_integrations` with a seeded workspace. ReportLab PDF and python-docx outputs retained the expected searchable text, including German accents and multi-page PDF content. The synthetic German CV and English cover letter PDFs were inspected visually. Individual fixture renders took 5–29 ms.

The load fixture prepared 100 qualified vacancies in five batches of 20 using simulated AI and real renders. Cold processing took 32.8 seconds and 100 document-provider calls in total. The same 100 packages were reused in 7.4 seconds with zero calls. The backend regression suite and inline worker subprocess used 223 MiB peak RSS and 61.7 CPU seconds. These timings exclude live-provider latency and do not measure throughput on the production VPS. The production Coolify deployment and word-processor rendering remain unverified.

## Phase 06 application execution

Implemented candidate-scoped plans, destination classification, exact manifest approval, manual external handoff, fixture API and Playwright submission, confirmed and uncertain outcomes, and private controlled browser review and takeover. Production adapters, adaptive Browser Use, live ATS login, noVNC, and durable asynchronous application queuing remain open. No live external application submissions are used in verification.

Verification in Cloud passed 69 backend regression tests, nine Chromium UI tests and both fixture-backed JobRovo round trips. The browser image completed the 100-submission fixture workload in headless mode and a separate headed Xvfb smoke test. Both application migrations preserved a seeded Phase 05 workspace on upgrade. See [Fixture benchmarks](APPLICATION_EXECUTION_BENCHMARKS.md).

## Phase 06.1 progress

Implemented asynchronous controlled submission and same-profile fixture browser reopening. Adaptive Browser Use, secure noVNC, third-party authentication, and live ATS routes remain open. See [Phase 06.1 implementation](PHASE_06_1_EXECUTION.md).

## Phase 06.2 controlled adaptation

Browser Use now participates in the existing application worker for controlled fixtures. The agent validates unfamiliar field mappings and advances a bilingual fixture to an unknown question without submission. The single-page case reuses the controlled API for exact approved file submission. See [Browser Use integration](PHASE_06_2_ADAPTIVE_EXECUTION.md).

## Phase 06.3 graphical browser

The controlled browser service supports same-origin noVNC streaming, server-enforced view-only mode, single-use stream tickets, exclusive graphical control, and persisted Chromium sign-in for the fixture portal. The durable workflow pauses for fixture authentication and requires fresh submission approval after revalidation. Live agent observation, in-flight takeover and real employer sign-in remain open. See [Live Browser transport](NOVNC_SECURITY.md).

## Phase 06.4 unified execution

The controlled worker publishes its active preparation browser to Live Browser. Pause and takeover use a preparation checkpoint, then return to the same application through durable re-preparation. Browser preparation can be queued separately from submission approval. The adaptive controlled final submission uses Playwright. See [Phase 06.4 unified browser execution](PHASE_06_4_UNIFIED_EXECUTION.md).

## Phase 07 candidate agent

Agent policy, lifecycle, pipeline reservations and exception handling are integrated with the existing scheduler. Controlled modes range from discovery-only to explicitly authorized fixture submission. Current limits and remaining acceptance gaps are documented in [Autonomous workflow](AUTONOMOUS_WORKFLOW.md) and [Agent capacity validation](AGENT_CAPACITY_BENCHMARKS.md).

## Phase 08 recruitment lifecycle

Independent, read-only Gmail recruitment sync feeds the inbox and interview history. Telegram notifications use private pairing, durable delivery records and generic payloads. Application cohorts distinguish real and fixture activity. See [Phase 09 handoff](PHASE_09_HANDOFF.md) for live validation and remaining scope.

## Phase 09 JobRovo readiness

JobRovo branding, owned reusable browser profiles, independent discovery scheduling, shared AI cost controls and period attribution are implemented. The [MVP acceptance report](MVP_ACCEPTANCE_REPORT.md) separates controlled implementation, live provider validation and production operations.

## Phase 10 production release candidate

The production Compose definition uses external PostgreSQL and Redis, bounded application containers and one scheduler. Release checks cover the Compose topology and packaged application. See [production acceptance](PRODUCTION_ACCEPTANCE_REPORT.md) for verified evidence and pending target-host work.

## Phase 10.1 JobRovo design system

The existing workspace uses the approved orbital artwork, local Inter and Plus Jakarta Sans, shared theme tokens and grouped responsive navigation. Agent and Action Required are available through dedicated routes backed by the existing APIs. See [visual regression](VISUAL_REGRESSION_REPORT.md).

## Self-contained Coolify configuration

The standalone production file bundles PostgreSQL 17 and Redis 7 with JobRovo. Existing external-service and local Compose files remain available. See the [Coolify deployment instructions](DEPLOYMENT_COOLIFY.md#self-contained-deployment) for setup, persistent volumes and target-host smoke checks.

## Phase 11 QA Automation Center

The self-contained Coolify configuration includes an opt-in QA runner. Administration can queue and cancel the implemented deterministic scenarios, review sanitized evidence and export reports. See [QA setup and traceability](QA_AUTOMATION.md) for coverage and unresolved live-integration and exploratory QA work.

## Phase 11.2 UI polish

The dashboard, agent activity, discovery, recruitment analytics and regional forms use consistent metric, status and filter components. Backend contracts, storage and QA configuration are unchanged by this frontend commit. Browser checks use the isolated test environment rather than the deployed workspace.

## Phase 11.2 section navigation

Settings, Profile, Integrations and Administration now organize their existing workflows into URL-addressable sections. Shared form sizing aligns native and searchable controls beside helper text. [Phase 11.2 navigation and alignment](PHASE_11_2_TAB_NAVIGATION.md) records the affected pages, observed defects and validation.

## Phase 11.3 platform administration

Explicit platform authority separates shared service settings and operations from candidate workspaces. Independent candidate accounts use shared AI, available discovery providers and centrally registered Gmail and Telegram services while retaining private files and personal authorizations. See [platform administration and migration](PHASE_11_3_PLATFORM_ADMINISTRATION.md) for the ownership inventory, validation and remaining limits.

## Phase 11.4 candidate documents

Candidate Profile and onboarding support private document uploads, local PDF and DOCX extraction, and English and German OCR for scanned PDFs and images. Shared AI can propose professional evidence with candidate consent. Reviewed evidence links feed assessment and document generation. Manual application packages support exact-version attachment approval and a verified ZIP download. See [Phase 11.4 candidate documents](PHASE_11_4_CANDIDATE_DOCUMENTS.md) for deployment, limitations and validation.

## Phase 11.5 functional QA

QA Automation supports layered test planning, isolated synthetic candidate peers, scenario deadlines, failed-scenario replay and explicit release-gate reporting. Routine deployed checks use local extraction and never consent to a provider call. The [Phase 11.5 traceability and execution guide](PHASE_11_5_FUNCTIONAL_QA.md) records validation and remaining prerequisites.

## Phase 11.6 production readiness

Attachment recommendations recognize explicit certification evidence requests in English and German and distinguish mandatory attachments, optional evidence and separately requested credentials. See the [production readiness runbook](PHASE_11_6_PRODUCTION_READINESS.md) for cross-environment acceptance, tested backup and restore, and pending deployment and authorized-provider checks.

## UX-01

Five candidate destinations, two management links, a separate administrator view and shared presentation components are implemented on the Phase 11.7.3 baseline. See [design system, route map and local validation](UX_01_DESIGN_SYSTEM_AND_NAVIGATION.md). Production UX review, live integration acceptance and authorization for real automatic submission remain outstanding.

## UX-02

[Guided candidate onboarding](UX_02_GUIDED_CANDIDATE_ONBOARDING.md) replaces the ten-screen wizard with four steps. The candidate sidebar control is now in the header. Completion and agent activation are separate operations. Local results include 154 backend passes with 15 fixture skips, 14 Chromium passes, and 17 local HTTPS Full QA passes with 15 blocked checks. Production review, live services, private browser fixtures and human usability timing remain open.

## UX-03 — Autonomous dashboard and simplified configuration

Home now prioritizes setup recovery, agent status, decisions and candidate-scoped outcomes. Settings reuses the setup editor for reviewed changes to strategy and automation. Existing detailed routes remain available. See the [implementation guide and visual evidence](UX_03_AUTONOMOUS_DASHBOARD_AND_CONFIGURATION.md).

Local validation passed frontend checks, 14 Chromium tests and 156 backend tests with 15 fixture skips. HTTPS Full QA recorded 17 passes, zero failures and 15 blocked checks. Release readiness remains false pending additional evidence. UX-02 and UX-03 still require combined production review.

## Phase 12.1 — Private browser infrastructure

[Runtime, deployment and acceptance evidence](PHASE_12_1_PRODUCTION_BROWSER_INFRASTRUCTURE.md) covers the optional, disabled-by-default display check. Local regression passed 159 backend tests, 15 separate fixture tests and 15 HTTPS Chromium tests. Full QA recorded 17 passes and 15 blocked checks. Docker startup, Coolify and VPS isolation remain unverified. External browsing and credential persistence remain off. No application execution authority changed.

## Phase 12.2

[Controlled application preparation](PHASE_12_2_INTELLIGENT_APPLICATION_PREPARATION.md) adds opt-in synthetic forms to Applications, document verification, scoped questions and read-only observation. External applications stay manual. The [consolidated production checklist](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md) remains open through UX-04.

## Phase 12.3

[Supervised execution](PHASE_12_3_SUPERVISED_APPLICATION_EXECUTION.md) adds a gated Lever EU Postings adapter, one-vacancy review and approval, durable attempt tracking and offline verification takeover. Employer authorization, provider sandbox validation and live acceptance remain outstanding. No stored candidate credentials, generic external browser or production Autopilot. Follow the [combined checklist](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md) after UX-04.

## Phase 12.4

[Applicant-side preparation and delegation](PHASE_12_4_AUTONOMOUS_APPLICATION_EXECUTION.md) adds a constrained direct employer contract, scheduler integration, scoped approval and manual fallback. Controlled tests use disposable accounts and intercepted HTTPS transport. No ordinary applicant portal has granted permission or verified this contract. Real Autopilot remains disabled and the personal-use MVP remains blocked. [Staged acceptance](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md) follows UX-04.

## UX-04 · Intelligent Decision Centre

[Implementation and coverage](UX_04_INTELLIGENT_DECISION_CENTRE.md) describes the candidate inbox, waiting lane, paged history, contextual actions, reusable fixture availability, notification links and uncertainty handling. Existing approval and provider boundaries remain in force. No schema, volume or deployment setting change is required. This is a local implementation milestone. The [combined acceptance checklist](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md) remains open, including all blocked Full QA scenarios, private browser deployment and separately authorized pilots.

## UX-04.1 · Pre-deployment regression fixes

[Regression report](UX_04_1_REGRESSION.md) covers the multiple-report failure and the restored agent capacity and event routes. The fix changes read queries only. No schema, volume, deployment configuration or external execution gate changed. The [production acceptance checklist](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md) remains open.

## UX-05

[Easy Configuration](UX_05_EASY_CONFIGURATION.md) adds a compact Settings view, candidate-owned OpenAI selection and a Gmail connection using the platform Google client. It initializes missing settings, reuses existing agent controls and exposes synchronization on Home. Advanced settings and approvals are retained. The controlled Gmail-to-application journey requires a complete description and document approval. Real model entitlement, Google authorization, employer compatibility and production readiness require separate acceptance. No schema, volume or deployment variable changes.

### UX-06 · Candidate UAT remediation

[Implementation, evidence and open acceptance checks](UX_06_UAT_REMEDIATION.md) cover consented CV suggestions, English and German dates, authorized employer feed reconciliation, same-page assessment and structured output recovery. Production acceptance is open. Owner model behavior, unstructured alert templates and actual destination authorization require separate evidence.

### UX-07 · Intelligent matching and vacancy experience

[Implementation, controlled comparisons and validation](UX_07_INTELLIGENT_MATCHING_AND_VACANCY_EXPERIENCE.md) cover employer-feed recovery for job alerts, bounded batch retries, opt-in heading interpretation, approved public listing retrieval, offline Chromium extraction, evidence coverage, duration and weighting changes, historical assessment handling and responsive vacancy decisions. The default threshold and authorization gates are unchanged. Existing volumes and schemas are compatible. Public page access is optional and disabled without an explicit operator mapping.

Local checks passed for the core backend (315 cases), conditional browser fixtures (15), the focused UX-07 selection (58, overlapping), Chromium workspace (19), authentication (three runs), production build and both Coolify configurations. Full QA executed 17 of 32 scenarios with 15 blocked. Live provider accuracy, source permissions, notification behavior, production load and owner UAT remain open. No merge or deployment.

## UX-07.01 · Autonomous cross-source vacancy resolution

Implemented optional candidate-owned OpenAI Responses search with a billable capability check, deployment-reviewed employer paths and ATS accounts, bounded private rendering, candidate-scoped caching and costs, durable discovery recovery and attribution in the existing vacancy view. See [the implementation report](UX_07_01_AUTONOMOUS_CROSS_SOURCE_VACANCY_RESOLUTION.md) for the source matrix, exact prerequisites, validation scope and rollback.

Local validation recorded 325 backend passes and 15 conditional skips, 97 overlapping focused passes, 20 Chromium workspace passes, a separate successful search journey, three authentication passes and 17 Full QA passes with 15 blocked. All 42 controlled outcomes matched expectations, with 12 verified associations and no incorrect ones. A conditional graphical restart initially returned 503 and passed on targeted rerun. The full conditional rerun passed all 15 cases. No external submission, merge or deployment. Live pricing, model support, authorized vacancy retrieval, owner acceptance and target host performance remain open. No schema or volume changes.

## UX-08 reliable CV intelligence and Decisions

UX-08 adds consented processing at onboarding upload, checkpointed analysis and recovery, readiness checks, sanitized operator diagnostics and grouped vacancy actions. See the [UX-08 implementation report](UX_08_RELIABLE_CV_INTELLIGENCE_AND_DECISION_EXPERIENCE.md) and [Coolify troubleshooting runbook](JOBROVO_PRODUCTION_TROUBLESHOOTING.md). Live model behavior and production owner acceptance remain open.
