# Phase 01 acceptance criteria

- Verify clean deployment and idempotent Alembic upgrade. Run readiness and confirm database, Redis, schema and storage checks.
- Verify temporary administrator provisioning, forced credential change, login/logout, session expiry, disabled registration, mutation protection and role permissions.
- Save and reload a profile and settings. Verify records, uploaded documents, and credentials remain isolated by both workspace and owner.
- Confirm dashboard health is based on actual probes and shows real execution and audit history. Confirm future modules are labeled planned. Check desktop and mobile layouts, navigation, validation, loading and error states.
- Submit a manual diagnostic and wait for its persisted result. Enable a schedule, wait for a scheduled result, and confirm the run does not overlap another diagnostic.
- Verify the production Compose config and the standalone build/start. Restart services and check persistence. On Coolify, verify the HTTPS domain, trusted proxy routing, internal service networking and restoration procedures.
- Verify documentation covers current functions, limitations, security, database migration and backup. See [results](IMPLEMENTATION_STATUS.md).

## Phase 02 checks

- Candidate and workspace ownership apply to facts, CVs, and AI jobs. Verified facts and pending source-backed suggestions have distinct states.
- Master CV originals are downloadable privately and replacements create new versions. Extraction handles supported PDFs and DOCX documents, with a manual path for documents that lack text.
- Onboarding progress persists and confirmation checks stored profile completeness. Professional scoring excludes language, and the language gate handles structured mandatory and ambiguous requirements separately.
- Provider saves, masked credentials, model listing, consent, structured parsing, unconfirmed preference proposals, and token budgets are covered through the API. Provider behavior is exercised with test doubles.
- The standalone stack and target Coolify deployment should verify additive migration, worker registration, configured provider connectivity, and private storage access.

## Phase 03 checks

- Import manual vacancies, previously applied jobs and native alerts. Keep all data candidate-private.
- Consolidate a cross-source requisition, reuse an unchanged JD and persist a changed JD. Ambiguous matches can be reviewed and split. Previously applied history remains protected.
- Persist partial source results, enforce limits and keep diagnostic and discovery schedules independent.
- Display vacancy filters, source and revision history, duplicate review and discovery reports using real data.
- Verify the live employer feeds in the deployment environment. Test fixtures cover parsing and failure recovery while Cloud feed access is restricted.

## Phase 04 checks

| Scenario | Verification |
| --- | --- |
| Strong professional match with failed mandatory language | Provider fixture produces 95% while German B2 blocks A1 |
| Optional language and boundary thresholds | Optional language permits qualification, equal score and threshold pass |
| Stale JD, policy and verified language inputs | JD edit requires new extraction, threshold or language updates reuse saved stages |
| Evidence and usage | Fabricated quotes and candidate IDs block qualification, blocked budgets send no request |
| Previous application and tenant scope | Previous application stays excluded, another candidate cannot access the assessment |
| Human review | Ambiguous wording enters a recorded review and cannot silently qualify |
| Delivery | Existing Compose migration applies Phase 4 before serving traffic |

## Phase 04.1 checks

- A provider fixture imports a partial description into the canonical vacancy store. A second provider attaches a source to the same vacancy. A complete existing JD survives a secondary snippet.
- Provider quotas block outbound calls and secret values remain encrypted and omitted from responses.
- MCP correlates requests and rejects non-allowlisted tools. Gmail OAuth consumes state once and binds the expected mailbox.
- Five direct job links from a controlled alert persist once. Gmail history polling reuses the message marker. Country and city plan expansion preserves remote review behavior.
- Validate live employer feeds, provider contracts and Google token refresh separately on the target deployment.

## Phase 05 application documents

Acceptance requires qualification freshness, evidence rejection and bounded repair, valid extractable PDF and DOCX output, exact-copy original mode, immutable revisions, selective cache hits, and refusal of stale or unapproved handoff. See [quality gate](DOCUMENT_QUALITY_GATE.md).

## Phase 06 application execution

Tests cover stale and expired approval, ownership, irreversible-attempt claims, exact file evidence, review controls, duplicate prevention, and uncertain receipt recovery. Automated submissions use only the isolated fixture.

Phase 07 controlled tests cover activation, deduplicated discovery, independent language eligibility, document preparation, supervised approval and authorized fixture confirmation. Cross-application browser profiles, sustained capacity benchmarks and real employer validation remain open. See [Autonomous workflow](AUTONOMOUS_WORKFLOW.md).

Phase 08 controlled acceptance covers paused-agent Gmail intake, bilingual classification and interview evidence, replay deduplication, private Telegram pairing and delivery recovery, provider-gated reconciliation, and distinct fixture and real cohorts. See [Phase 09 handoff](PHASE_09_HANDOFF.md) for outstanding acceptance and live checks.

Use the [Phase 09 acceptance report](MVP_ACCEPTANCE_REPORT.md) to track controlled verification, authorized live integration checks and production operational acceptance separately.
