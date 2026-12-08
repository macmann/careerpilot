# Data model

Alembic revision `0001_foundation` creates the initial PostgreSQL schema. IDs use UUIDs. Timestamps use timezone-aware PostgreSQL columns and the UI formats them with the saved timezone. Database defaults generate creation timestamps and IDs.

| Table | Ownership and purpose |
| --- | --- |
| workspaces | Workspace name and status |
| users | Unique normalized email, Argon2id hash, status and login timestamps |
| workspace_memberships | Composite workspace/user key with admin or standard role |
| candidate_profiles | One profile per member, basic identity and location |
| user_settings | One typed settings payload per member and namespace, with schema version |
| integration_credentials | One encrypted secret per provider/type and owner |
| execution_runs | Durable queue and status, trigger, correlation ID, timestamps and results |
| scheduled_tasks | Diagnostic interval and timezone, enabled flag and next/last run |
| stored_files | Generated key, original name, media type, size, SHA-256 and category |
| audit_events | Actor, scope, event, resource, sanitized details and correlation |
| sessions | Member-scoped keyed token hash and expiry |

Owned tables use a composite foreign key to membership and scope indexes. The diagnostic partial unique index admits one queued or running diagnostic per member. Scheduled occurrence uniqueness protects repeat delivery. Users, workspaces, run state, and role constraints are enforced at the database layer.

Future migrations will introduce vacancies, source listings and JD versions, independent professional and language assessments, application quality checks, generated documents, applications, browser sessions, recruitment email events and AI usage. Tenant selection, lifecycle, commercial registration and entitlements require explicit design and access checks before rollout.

## Phase 02

- `candidate_versions` holds typed JSONB snapshots and fingerprints. The candidate, domain and revision are unique.
- `master_cv_versions` references the existing private file record and stores its checksum and extracted text. A partial unique index enforces one active version per candidate.
- `candidate_facts` stores typed section values, source CV and execution references, evidence, status and verification timestamps.
- `candidate_jobs` links the existing execution record to candidate job inputs and a deduplication fingerprint.
- `candidate_ai_usage` records inference attempts, provider and model, reported tokens, duration, request success and optional estimated cost.

All five tables reference the existing candidate profile. Workspace and user ownership derive from that profile. The migration adds these tables without modifying stored Phase 01 rows.

## Phase 03

- `job_vacancies` owns the canonical details, processing state, candidate decision data and optional merge lineage.
- `job_source_listings` links platform-scoped identities and first and last sightings to a vacancy.
- `job_description_versions` holds normalized and display text, checksum, selected source provenance and extraction metadata. A canonical decision points to the selected JD.
- `job_duplicate_candidates` records evidence and review results. `job_processing_events` records lifecycle decisions independently from recruitment outcomes.
- `job_import_records` stores a checksum and sanitized import result. `job_search_queries` stores explicit terms and archive/use timestamps.
- `job_discovery_runs` references the existing execution record and carries a source configuration snapshot, cancellation marker and persisted report.

Every new table references the candidate profile. A canonical vacancy and candidate process state share a row in Phase 3 because vacancy ownership is candidate-private. The source capability catalog is code-defined. The enabled employer feeds and policies are candidate configuration revisions.

## Phase 04

- `assessment_artifacts` stores candidate-scoped structured stages with source JD, reference execution, cache fingerprint and provenance metadata.
- `assessment_decisions` stores history keyed by job and versioned inputs, with independent gates and evaluation results.
- `assessment_reviews` links audited human review state and resolution to a decision.
- `assessment_runs` adds per-item progress, cancellation and bounded input configuration to the existing execution ledger.

Qualifications read the current decision and validate its inputs without copying private candidate facts to another table.

## Phase 04.1

`external_integrations` stores candidate-owned versioned settings and lifecycle state. `external_integration_requests` stores request reservations, outcomes, estimated cost and optional execution reference. `gmail_mailboxes` holds mailbox identity and incremental discovery checkpoints. `gmail_processed_messages` stores minimal message IDs and normalized import receipts. Credentials and refresh tokens reuse the existing encrypted vault. Geography reuses candidate version history. Source listing details retain provider provenance and JD metadata records completeness.

## Phase 05

Migration `0006_documents` adds `prepared_document_contents`, `prepared_document_versions`, `prepared_document_approvals`, `application_document_packages` and `document_preparation_runs`. Prepared bytes use the existing private file store. A partial unique index allows one current package per candidate and vacancy.

## Phase 06

Migration `0007_applications` adds application executions and append-only execution events. Migration `0008_browser_sessions` adds candidate-scoped review sessions and one active browser lease per application. The existing document store preserves exact file versions.

Phase 07 adds `candidate_agents` and `candidate_workflow_stages`. The former stores one policy and scheduling cursor per candidate. The latter records an idempotent stage reservation by candidate, vacancy, stage and input fingerprint. It references the existing execution or application identity.

Phase 08 adds a separate recruitment checkpoint and schedule to Gmail mailbox rows. Candidate-owned recruitment events use unique mailbox, message and category identity. Telegram connections hold encrypted tokens and one-use pairing metadata. The outbox retains per-connection identities, delivery attempts and outcomes.
