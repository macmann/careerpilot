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
