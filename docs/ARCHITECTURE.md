# Architecture
Next.js serves the interface and forwards same-origin API requests to FastAPI. PostgreSQL owns accounts, workspaces, profile data, schedules, audit history and execution state. Redis handles throttling, heartbeats and the Celery broker. The worker and Beat share the backend image. A separate migration job serializes schema upgrades before any backend process starts.

Future integrations belong behind domain services and task entry points. Keep professional and language assessments independent, deduplicate before inference, and require verified candidate facts and authorization before any future submission. Workspace membership is the ownership boundary. Commercial onboarding, billing and tenant selection are deferred.

## Phase 02 decisions

Candidate profiles own independently versioned JSONB settings and typed candidate facts. The profile row serializes edits and active CV changes. Separate versions allow future executors to reuse scoring results after changes to thresholds, languages, documents or automation. The original source file and its extracted text are distinct from verified profile facts.

Celery uses persisted execution IDs for extraction, parsing and instruction interpretation. A database status transition claims the job and Beat can redeliver queued jobs. Parsing fingerprints include the CV and parsing configuration. The prompt service builds task-specific system messages and places CV or instruction data in a separate input message. Runs identify model and schema versions and record structured results. Preference proposals require a separate user save.

AI uses the existing vault and public HTTPS OpenAI-compatible endpoints. A per-candidate transaction lock serializes AI budget checks and usage writes. Actual application execution remains a later phase.

## Phase 03 decisions

Discovery uses candidate-private canonical vacancies, with separate sources, JD versions, duplicate proposals, imports and history events. Candidate versions hold the board, schedule and resource policies. Search queries retain their own lifecycle. A candidate row lock serializes listing reconciliation. Alembic adds discovery tables and keeps the existing ownership root.

The Celery worker claims existing execution records. A durable discovery record holds the request and a report. Feed entries commit incrementally, intermediate reports expose results, and the scheduler retries delivery of queued work. Discovery scheduling has its own schedule type and uses the existing Beat process. Public employer endpoints are fixed by their adapters, and manual link imports remain offline. Phase 4 consumes current assessment fingerprints from the vacancy API.

## Phase 04 decisions

Assessment reuses the PostgreSQL execution ledger and Celery workers. Validated professional requirements, independent language requirements and professional match artifacts commit separately. PostgreSQL stores immutable final decisions and a separate review queue. Deterministic reconstruction uses current candidate policies and evidence. The qualified vacancy API excludes stale and previously applied records.

## Phase 04.1 decisions

Candidate-private integration instances share the existing credential vault. PostgreSQL records request reservations and outcomes and enforces daily and monthly limits under the integration row lock. Celery discovery reads only currently authorized configuration and credentials. External listings use the existing canonical vacancy pipeline. JD provenance identifies partial content, which cannot replace a known complete JD. Geography versions affect search planning and eligibility independently of professional assessment.

Gmail uses Google authorization code and PKCE with a one-time browser-bound state. Mailbox polling retains a cursor and message idempotency markers without storing raw mail. Remote MCP and custom REST use fixed-purpose mappings and public DNS-pinned HTTPS destinations. Direct API and email input remain untrusted.

## Phase 05 document pipeline

The existing authenticated API and durable execution queue coordinate candidate-scoped content, renders, approvals and package records. Approved facts and typed model selections feed deterministic templates. See [Document quality](DOCUMENT_QUALITY_GATE.md).

## Application execution and controlled browser

Application execution consumes the existing Phase 05 handoff. It persists candidate-owned plans, authorizations and events before calling a fixed private fixture adapter. The optional browser service owns its isolated Chromium runtime and profiles. See [Application execution](APPLICATION_EXECUTION_ENGINE.md).

## Phase 07 candidate coordination

The existing Beat dispatcher admits candidate work on a bounded cadence. Per-candidate locking serializes stage reservations, decisions and lifecycle changes. Commit each reservation with its existing domain queue record. Existing domain workers own work claims, budget checks and submission attempts.

## Phase 08 recruitment and notifications

The existing Gmail worker runs recruitment with a separate cursor. Bounded message evidence commits before cursor advancement. Recruitment events and notification reservations share the candidate ownership root. A separate Celery task delivers the notification and persists ambiguity independently of application state.

Phase 09 shares one candidate-level budget admission lock across inference callers. API discovery and employer-feed discovery use independent schedule cursors. Browser profile ownership remains with the candidate and the browser service arbitrates the single active runtime.

## Phase 11.3 platform authority

A user-level platform grant protects shared service configuration and administration independently of workspace membership. Candidate ownership remains the boundary for private data and execution. Shared encrypted configuration, a serialized AI budget boundary, and metered discovery subscriptions reuse the existing Celery and integration paths. The [ownership inventory](PHASE_11_3_PLATFORM_ADMINISTRATION.md) documents migration and operational boundaries.

## Phase 11.4 candidate document processing

The candidate document library adds metadata and immutable evidence references to the existing owner-scoped file store. Celery runs local parsing and OCR in a bounded subprocess and invokes shared, budgeted AI tasks only with consent. Evidence review updates candidate fact revisions for downstream assessment and document generation. Manual package approvals bind the destination and selected files by version and checksum. [Phase 11.4 candidate documents](PHASE_11_4_CANDIDATE_DOCUMENTS.md)

## Phase 11.5 QA execution boundaries

The PostgreSQL QA queue stores each planned scenario, its execution layer, and current result. The application runner executes only deployed synthetic checks. Fixture and authorized live prerequisites remain visible in reports. The runner provisions independent synthetic workspaces for ownership checks and revokes both sessions on termination. Release reporting counts planned and executed checks separately and evaluates the mandatory catalog even when a run selects a subset.

## UX-01 navigation

Route registration stays independent of sidebar visibility. The shell selects a parent area from the pathname and leaves each module in charge of its query and fragment state. Candidate status reuses the authenticated agent and inbox queries. Platform administration retains its existing server permission checks and its own section navigation. See the [UX-01 guide](UX_01_DESIGN_SYSTEM_AND_NAVIGATION.md).

## UX-02 guided setup

The focused Next.js route at `/setup` reads a candidate-scoped projection of profile, geography, policies and readiness. FastAPI serializes writes on the existing candidate row. It reuses domain validation, versioning and invalidation inside the request transaction. The onboarding JSON carries both guided progress and a ten-step position. Legacy preference reads return only the legacy fields. No backfill runs when a candidate opens the page.

A settings revision detects competing saves. A second fingerprint covers the verified fact groups, current CV and readiness issues alongside that revision. Final confirmation and activation each recheck the review fingerprint. Only a separate activation request can start the agent, through the existing policy and readiness checks. CV and preference processing continue to use candidate-scoped jobs and the shared AI budget. See [UX-02](UX_02_GUIDED_CANDIDATE_ONBOARDING.md).

## UX-03 · Candidate dashboard

Home subscribes to the shell's agent and decision queries. A compact setup projection supplies the strategy and continuation step without sending private fact values. The separate reporting endpoint combines dated business events into a single candidate-scoped PostgreSQL statement. Its counts and six recent outcomes share a statement snapshot. The report never triggers work. Live activity requires an owner-scoped running execution triggered by the agent.

Ongoing configuration reuses the guided editor and the same locked domain writes. The preferences endpoint checks the saved revision without advancing onboarding. Interpreting an instruction can only return a suggestion. Candidate-approved changes are submitted separately. See [dashboard definitions and validation](UX_03_AUTONOMOUS_DASHBOARD_AND_CONFIGURATION.md).

## Phase 12.1 private observation

The optional [private runtime](PHASE_12_1_PRODUCTION_BROWSER_INFRASTRUCTURE.md) uses a signed Unix socket, one locked display, an offline Chromium process and candidate-scoped continuity markers. The backend can broker only a deployment-pinned static test page after explicit verification. Existing fixture approvals, application execution and agent outcomes are independent. Streaming reuses the authenticated relay with a separate observation-only ticket namespace.

## Phase 12.2 controlled forms

Applications can request a [controlled preparation checkpoint](PHASE_12_2_INTELLIGENT_APPLICATION_PREPARATION.md) on the existing single private display. Only exact synthetic destinations can receive the signed, application-bound operations. A local resource broker and network-isolated Chromium enforce the boundary. The platform model can classify a contact label with consent. It receives no browser tool. Application events persist the evidence and exact review fingerprint. This path has no transition to submission. See the [production checklist](CONSOLIDATED_PRODUCTION_ACCEPTANCE.md).

## Phase 12.3 supervised execution

The [supervised pilot](PHASE_12_3_SUPERVISED_APPLICATION_EXECUTION.md) reads one Lever EU posting through a numeric TLS pin and hardcoded API host. The approved multipart write runs only from a claimed application outbox row. A separate restricted verification stream can relay digits and backspace into an isolated synthetic field. It cannot grant provider privileges. Private Chromium remains offline. Both routes default off.

## Phase 12.4

[Applicant execution](PHASE_12_4_AUTONOMOUS_APPLICATION_EXECUTION.md) keeps Chromium offline. An in-process broker reads a pinned HTML form and the isolated runtime validates and fills the DOM under an exclusive lock. Only the application outbox worker can commit a direct employer attempt and transmit its allowlisted fields. Candidate delegation uses a separate version history, registry revision and two affirmative permissions. The optional worker now shares the private runtime trust boundary with the backend. No live employer authorization has been established.

## UX-04 decision projection

The authenticated candidate's workspace and user select the profile. The agent inbox projects current records into attention and waiting lanes. No scheduler materializes pending cards. The client shares one React Query cache across navigation, Home, Agent and Decisions. The projection preserves the original list shape and adds a stable opaque identity, a state revision, guidance and a priority. The key is a locator, never a credential. Terminal applications, reviews, authorizations and explicit decision outcomes are read separately with candidate predicates, stable ordering and a 25-row page size.

A decision write is a CSRF-protected request. It locks the candidate, repeats the projection, compares the revision and dispatches a narrow command to the owning domain. The transaction records the outcome without duplicating answers or message content. Document approval, application authorization, supervised transfer and delegation remain separate workflows. Uncertainty survives navigation, refresh and Telegram delivery.

The existing version store retains a candidate's optional availability rule and a tombstone on revocation. Resolution checks the fixture question, employer, active CV revision and verified fact revisions. A saved answer contributes its revision to the application manifest. Execution re-evaluates that manifest. Private form values and sensitive questions have no general-purpose reuse path.

The Telegram collector uses active paired accounts, a unique connection/identity constraint, existing category preferences and quiet-hour scheduling. It sends fixed copy and an authenticated deep link. Opening a link performs no write. See [UX-04](UX_04_INTELLIGENT_DECISION_CENTRE.md) for limitations.

### UX-04.1 historical reads

The agent inbox reads the newest candidate-scoped assessment and document report independently. Each query orders by descending creation time and descending row ID and returns at most one row. The UUID breaks timestamp ties deterministically. Older budget failures disappear when a newer report has no blocker. Current actionable records, particularly uncertain submissions, remain outside this history limit.

The authenticated agent capacity endpoint delegates to the existing fixture capacity check and adds only the candidate's queued Playwright and adaptive fixture count. Disabled execution never probes the runtime. The events endpoint scopes both the event and its joined application to the candidate and returns up to 100 newest events. These read paths confer no browser or submission authority.

## UX-05 configuration and AI ownership

Settings uses URL presentation state. The compact API reads the existing profile, candidate versions, agent, shared policy and mailbox. A candidate row lock serializes changes. Missing preferences can be initialized with consent, while a saved policy goes directly through the existing lifecycle controls. Discovery, decisions, supervised handoff, delegation and attempt reconciliation retain their current workers and authority checks.

An absent candidate AI choice resolves through platform configuration. A personal choice selects the official endpoint, one tested model and a credential looked up through the profile's workspace and user. A disconnected choice blocks inference. Only an explicit switch restores platform routing. The reserved vault record holds Fernet ciphertext. Candidate versions hold selection and status, never the key. Negative personal revision numbers separate queued plans from shared provider versions. The common inference path checks the current plan and key under the platform AI lock before sending data. The existing usage table meters the model check and candidate calls. Shared monetary, token, task, account and global request limits remain effective.

The Gmail OAuth initiation reuses the configured Google client, encrypted state, PKCE, session and mailbox identity checks. A fixed state flag selects the Easy return page. Same-address reconnects retain both synchronization cursors. Authorized feeds and Gmail use the same vacancy persistence path. An alert link alone never grants feed or employer access. See [UX-05 defaults and boundaries](UX_05_EASY_CONFIGURATION.md).

### UX-06 retrieval and assessment

A candidate-scoped job event associates an incomplete vacancy and source fingerprint with the existing discovery queue. Only a configured authorized board can be targeted. Scheduler reconciliation and the manual refresh action share this logic. The selected JD remains authoritative. Employer identity gates application preparation separately from professional matching. Assessment reports hold transient stage progress and final per-job business outcomes. No parallel queue, external scraping service or schema migration was introduced. See [UX-06](UX_06_UAT_REMEDIATION.md) for boundaries and verification.

## UX-07 vacancy enrichment and assessment snapshots

The existing candidate-scoped discovery outbox also handles individual and bounded batch retries. An alert is evidence, never authority to access a network destination. A native ATS identity takes precedence over an inferred association. Other alerts need a unique enabled, authorized employer board, title and location. A partial sample cannot establish uniqueness. Before associating a feed listing the worker re-reads the target under the candidate lock. Changed targets, conflicting canonical identities and completed jobs are left alone. Source records, original description revisions, manual corrections and execution events retain separate lifecycles.

The optional careers adapter accepts a deployment-approved account alias. It reads one static HTTPS document using public address checks and pinned TLS, without following redirects. The optional signed vacancy-read operation only receives that document. It shares the private runtime lock and uses a disposable, offline, script-disabled context. It has no applicant commands, candidate profile, cookies, navigation grant or upload facility. It reads schema.org microdata when JSON-LD is absent. Live browser navigation and login are outside this capability.

A profile snapshot may be shared across a single owner's vacancy list or agent pass. Recheck inputs inside the worker at stage boundaries. A decision stores evidence coverage and the policy fingerprint alongside immutable artifact references. Prompt, schema and locale affect extraction keys. The methodology revision also affects decision identity. A prior policy that differs only by the upgrade is historical and excluded from unattended selection. Profile and description changes still enter the existing bounded queue. No table or volume changes are involved.

The job API projects execution and outcome separately. List and detail share candidate_status, including effective application state. The assessment resource retains detailed gates and stage-specific progress. A missing description, unresolved gate and incomplete shared profile require different recovery actions. The Decision Centre suppresses active processing and obsolete reviews, while the existing notification and approval services keep their existing permissions. See [the UX-07 report](UX_07_INTELLIGENT_MATCHING_AND_VACANCY_EXPERIENCE.md) for limitations.

### UX-07.01 • Cross-source vacancy resolution

A discovery target may carry a candidate-specific search grant bound to the personal key revision, tested model, pricing, preferences, consent time, source policy and vacancy snapshot. The discovery outbox and run claim remain the only execution path. Search is a lead generator. A separate destination policy binds official hosts and ATS accounts to employers. The HTTP client pins validated public addresses. Optional private rendering receives pre-fetched markup and a reviewed inline script digest over the signed socket. The browser remains offline. Confirmed results enter the existing listing and description store under the candidate lock. AI reservations use the shared budget ledger. Redis stores expiring leads. The durable decision and assessment pipeline remains unchanged. See [policy and operational details](UX_07_01_AUTONOMOUS_CROSS_SOURCE_VACANCY_RESOLUTION.md).

### UX-08 CV checkpoints and intervention groups

CV processing snapshots the selected route and stores validated section output with the candidate job. A retry can reuse a matching section checkpoint after a worker interruption or recoverable failure. Cancellation and authorization are checked before requests and final review writes. The execution API projects stage and count metadata. Platform operations can query sanitized failures and correlate provider attempts by run reference. Decisions projects shared blockers from current domain state and the scoped vacancy retry uses the existing discovery queue.
