# CareerPilot AI — Implementation Phase 01
## Application Foundation, Core Architecture and Coolify Deployment

### 1. Role and objective

Act as a senior full-stack software architect, senior Python engineer, frontend engineer, database architect, DevOps engineer and security-conscious technical lead.

Build the foundational application for CareerPilot AI, a self-hosted autonomous AI career and job application agent.

The immediate objective is to create a functional personal-use MVP for an individual candidate searching for employment in Germany. The application must be architecturally extensible into a commercial multi-tenant SaaS platform in the future, but commercial functionality must not be implemented during this phase.

The application will be developed incrementally across approximately ten implementation phases.

This is Phase 01.

Deliver actual working, maintainable, deployable software. Do not deliver a static demonstration, disconnected UI prototype or placeholder-only implementation.

---

## 2. Product context

CareerPilot AI will eventually provide the following capabilities:

- Automated job discovery across LinkedIn, Indeed, Stepstone and additional configurable job sources where permitted.
- Candidate profile and verified candidate knowledge base.
- Natural language job search preferences and dynamic prompt generation.
- Configurable professional JD matching threshold.
- Independent mandatory language eligibility gate.
- Persistent job discovery and assessment history.
- Cross-platform vacancy deduplication.
- Conservative CV personalization.
- JD-specific cover letter generation.
- Application quality and factual accuracy validation.
- Browser Use and Playwright application automation.
- ATS-specific application workflows.
- Configurable human-in-the-loop approval.
- Authorized autonomous application submission.
- Persistent browser sessions and remote browser takeover.
- Configurable daily and intraday execution schedules.
- Application tracking.
- Recruitment email monitoring.
- Interview, rejection and offer detection.
- Telegram notifications.
- AI usage and operating cost monitoring.
- Application outcome analytics.

The initial deployment will be used privately by a single candidate.

The long-term objective is to support multiple users without requiring a complete redesign.

Do not hardcode any candidate name, professional background, language proficiency, matching threshold, target location or job preference.

Germany is the initial target market, but the core architecture must remain country-independent.

---

## 3. Requirements baseline

Inspect the repository before implementing anything.

If the CareerPilot AI Requirements V1.1 document is available in the repository, read and incorporate it into the implementation plan.

The requirements document is the authoritative product baseline.

If the document cannot be parsed, use the requirements explicitly provided in this prompt and document the limitation. Do not invent missing requirements.

Create and maintain the following development reference files:

- `AGENTS.md`
- `docs/REQUIREMENTS.md`
- `docs/ARCHITECTURE.md`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `docs/ACCEPTANCE_CRITERIA.md`
- `docs/DEPLOYMENT_COOLIFY.md`
- `docs/SECURITY.md`
- `docs/DATA_MODEL.md`
- `docs/API_REFERENCE.md`
- `CHANGELOG.md`

These files must provide persistent implementation context for subsequent Codex tasks.

Update them to reflect actual implemented functionality, not aspirational claims.

---

## 4. Phase 01 scope

Implement:

1. Repository and application foundation.
2. Responsive web application.
3. Authentication and administrator onboarding.
4. Database foundation.
5. Future multi-tenant-ready data ownership.
6. Application settings infrastructure.
7. Background task infrastructure.
8. Scheduler infrastructure.
9. Persistent file storage.
10. Audit logging.
11. Application and service health checks.
12. Docker Compose deployment.
13. Coolify compatibility.
14. Development and production configuration.
15. Automated tests.
16. Documentation.

Do not implement full job discovery, AI assessment, CV generation, browser application submission or email integrations in this phase.

Prepare clean interfaces and extension points for these capabilities.

Do not claim unimplemented functionality is operational.

---

## 5. Technology stack

Use the following baseline technology stack unless a concrete compatibility issue requires an alternative.

### Frontend

- Next.js with App Router.
- React.
- TypeScript with strict mode enabled.
- Tailwind CSS.
- shadcn/ui or equivalent accessible component library.
- Lucide icons.
- TanStack Query for asynchronous server state where appropriate.
- React Hook Form and Zod for forms and validation.
- Recharts for future dashboard analytics.

### Backend

- Python 3.12.
- FastAPI.
- Pydantic.
- SQLAlchemy 2.x.
- Alembic database migrations.
- PostgreSQL.
- Redis.
- Celery background task workers.
- Celery Beat scheduling infrastructure.
- Structured application logging.

### Deployment

- Docker.
- Docker Compose.
- Coolify.
- Coolify-managed reverse proxy and HTTPS.
- GitHub repository deployment.

### Future integrations

Prepare architectural extension points for:

- OpenAI-compatible AI providers.
- Browser Use.
- Playwright.
- Chromium.
- Authenticated noVNC browser takeover.
- Gmail API.
- Microsoft Graph.
- Telegram Bot API.
- PDF and DOCX generation.

Do not install resource-intensive browser services in Phase 01 unless they are necessary for the foundation. The actual browser execution engine will be implemented in a later phase.

Use maintained, mutually compatible dependency versions. Pin application dependencies and commit appropriate lockfiles.

Document any technology deviation and its justification.

---

## 6. Repository architecture

Create a maintainable monorepo structure similar to:

```text
CareerPilot-AI/
├── AGENTS.md
├── README.md
├── CHANGELOG.md
├── .gitignore
├── .dockerignore
├── .env.example
├── docker-compose.yml
├── frontend/
│   ├── app/
│   ├── components/
│   ├── features/
│   ├── hooks/
│   ├── lib/
│   ├── services/
│   ├── types/
│   ├── public/
│   ├── tests/
│   ├── Dockerfile
│   └── package.json
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── auth/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── repositories/
│   │   ├── services/
│   │   ├── integrations/
│   │   ├── agents/
│   │   ├── workflows/
│   │   ├── tasks/
│   │   ├── scheduler/
│   │   ├── storage/
│   │   └── main.py
│   ├── alembic/
│   ├── tests/
│   ├── Dockerfile
│   └── pyproject.toml
├── docs/
├── scripts/
└── tests/
```

The exact folder structure may be adjusted for sound engineering reasons.

Avoid unnecessary abstraction, premature microservices and duplicated business logic.

Use a modular monolith architecture with independently executable background workers.

Keep domain logic separated from API routes and frontend presentation.

---

## 7. Deployment architecture

The application must be designed for deployment on an existing Contabo VPS managed by Coolify.

Target initial infrastructure:

- 4 vCPU.
- 8 GB RAM.
- Ubuntu Linux.
- Docker.
- Coolify.
- External AI inference providers.
- No GPU infrastructure.

Use the following logical architecture:

```text
User Browser
     |
Coolify HTTPS Reverse Proxy
     |
Next.js Frontend
     |
FastAPI Backend
     |
     +-- PostgreSQL
     |
     +-- Redis
     |
     +-- Celery Worker
     |
     +-- Celery Beat Scheduler
     |
     +-- Persistent File Storage
     |
     +-- Future Browser Worker
     |
     +-- Future AI and Email Integrations
```

The public user-facing application should be accessible through a single HTTPS domain.

Prefer same-origin API routing through the frontend or an appropriate reverse proxy configuration.

Do not require the backend, PostgreSQL, Redis or worker services to have publicly accessible ports.

---

## 8. Docker Compose requirements

Create a production-ready `docker-compose.yml` at the repository root.

The deployment must include the following logical services:

### Frontend

- Next.js production build.
- Responsive web application.
- Public-facing HTTP service.
- Health check.
- Production environment configuration.

### Backend

- FastAPI production runtime.
- REST API.
- Internal network access.
- Database connectivity.
- Redis connectivity.
- Persistent storage access.
- Health and readiness checks.

### Worker

- Celery worker using the backend application image where appropriate.
- Redis-backed task queue.
- Configurable concurrency.
- Default concurrency of one for the personal MVP.
- Graceful shutdown.
- Persistent task status tracking.

### Scheduler

- Celery Beat.
- Persistent scheduling infrastructure.
- Only one active scheduler instance.
- No duplicate scheduled executions.

### Database and Redis

Support both:

1. Existing PostgreSQL and Redis instances managed by Coolify.
2. Bundled PostgreSQL and Redis for local development or standalone deployment.

Use a clearly documented Compose profile, override file or separate deployment configuration to distinguish these modes.

The default production configuration should support external database and Redis connection URLs.

Do not automatically provision unnecessary duplicate databases when external services are configured.

### General container requirements

- Use multi-stage builds where appropriate.
- Run application services as non-root users where practical.
- Add health checks.
- Configure graceful termination.
- Use appropriate restart policies.
- Use internal Docker networking.
- Preserve persistent data across redeployments.
- Avoid privileged containers.
- Avoid hardcoded secrets.
- Avoid mounting the host Docker socket.
- Avoid unnecessary public port mappings.
- Document resource consumption considerations.
- Keep production images reasonably small.

Ensure that the project can be deployed through Coolify using GitHub and Docker Compose without manually installing Python, Node.js or application dependencies on the VPS.

---

## 9. Environment variables

Create a complete `.env.example`.

Include documented configuration for the following categories.

### Application

```env
APP_NAME=CareerPilot AI
APP_ENV=production
APP_BASE_URL=
APP_SECRET_KEY=
ENCRYPTION_KEY=
DEFAULT_TIMEZONE=Europe/Berlin
LOG_LEVEL=INFO
```

### Database

```env
DATABASE_URL=
```

### Redis

```env
REDIS_URL=
CELERY_BROKER_URL=
CELERY_RESULT_BACKEND=
```

### Initial administrator

```env
INITIAL_ADMIN_EMAIL=
INITIAL_ADMIN_PASSWORD=
```

### Storage

```env
STORAGE_ROOT=/app/storage
MAX_UPLOAD_SIZE_MB=20
```

### Execution

```env
WORKER_CONCURRENCY=1
SCHEDULER_ENABLED=true
```

Use these names or documented equivalents.

Never provide production default passwords or predictable encryption secrets.

Implement startup validation for required production secrets.

The application must fail with a clear, actionable error when essential production configuration is missing.

Do not expose secret environment variables through frontend bundles or public APIs.

Most user-specific configuration must eventually be managed through the web UI rather than Coolify environment variables.

Examples include:

- AI provider credentials.
- AI model selection.
- Candidate preferences.
- Matching thresholds.
- Language proficiency.
- Job search settings.
- Execution schedules.
- CV customization preferences.
- Notification preferences.

---

## 10. Authentication and user management

Implement secure authentication suitable for a private self-hosted web application.

### Initial administrator setup

- Create an initial administrator from secure environment variables or an authenticated first-run setup mechanism.
- Ensure administrator initialization is idempotent.
- Do not overwrite an existing administrator password during deployment.
- Require the initial password to be changed if temporary credentials are used.
- Disable public registration by default.

### Authentication capabilities

Implement:

- Login.
- Logout.
- Current user session retrieval.
- Password change.
- Secure session expiration.
- Protected frontend routes.
- Protected backend API endpoints.
- Administrator authorization.

Use secure password hashing such as Argon2id.

Use secure, HttpOnly cookies for browser sessions where appropriate.

Implement appropriate CSRF protection for cookie-authenticated state-changing requests.

Protect login endpoints against brute-force attempts.

Do not store plaintext passwords or authentication tokens in logs.

Do not store long-lived sensitive authentication tokens in browser localStorage.

### User roles

Prepare the following roles:

- Administrator.
- Standard user.

The initial personal deployment may contain one administrator and one candidate account.

Allow the administrator to create and manage candidate accounts without enabling public registration.

---

## 11. Future multi-tenant readiness

Although Phase 01 is intended for private use, design the data ownership model to support future commercialization.

Implement logical entities for:

- Workspace or tenant.
- User.
- Workspace membership.
- Role.
- Candidate profile ownership.

Every user-owned business record must be associated with an appropriate workspace and user or candidate profile.

Enforce ownership and authorization checks at the backend service and repository layers.

Do not trust a tenant identifier supplied by a frontend request without verifying membership.

Include database indexes and foreign keys for ownership relationships.

Do not implement:

- Public SaaS registration.
- Billing.
- Subscription plans.
- Stripe.
- Payment processing.
- Application credit purchasing.
- Commercial usage entitlements.

Document how these capabilities can be introduced later.

---

## 12. Database foundation

Use PostgreSQL and Alembic.

Implement a clean foundational schema that supports the current phase and future extension.

### Phase 01 entities

Implement the following entities or clearly justified equivalents:

#### `workspaces`

- ID.
- Name.
- Status.
- Created timestamp.
- Updated timestamp.

#### `users`

- ID.
- Email.
- Display name.
- Password hash.
- Account status.
- Created timestamp.
- Updated timestamp.
- Last login timestamp.

#### `workspace_memberships`

- Workspace ID.
- User ID.
- Role.
- Created timestamp.

#### `candidate_profiles`

- ID.
- Workspace ID.
- Owner user ID.
- Profile display name.
- Profile status.
- Preferred locale.
- Timezone.
- Created timestamp.
- Updated timestamp.

Only the basic candidate profile shell is required in Phase 01.

Detailed employment history, verified skills, language proficiency and CV parsing will be implemented in Phase 02.

#### `user_settings`

- ID.
- Workspace ID.
- User ID.
- Setting namespace.
- Versioned setting value.
- Updated timestamp.

Use typed validation for settings.

Do not create an unrestricted configuration mechanism that allows arbitrary security-sensitive values to be modified by standard users.

#### `integration_credentials`

- ID.
- Workspace ID.
- Owner user ID.
- Provider.
- Credential type.
- Encrypted credential payload.
- Status.
- Created timestamp.
- Updated timestamp.

This is a credential storage foundation only. Real provider integrations will be implemented in later phases.

#### `execution_runs`

- ID.
- Workspace ID.
- User ID.
- Run type.
- Execution status.
- Trigger type.
- Started timestamp.
- Completed timestamp.
- Error summary.
- Correlation ID.
- Created timestamp.

#### `scheduled_tasks`

- ID.
- Workspace ID.
- User ID.
- Task type.
- Schedule configuration.
- Timezone.
- Enabled status.
- Next execution timestamp.
- Last execution timestamp.
- Created timestamp.
- Updated timestamp.

#### `stored_files`

- ID.
- Workspace ID.
- Owner user ID.
- Storage key.
- Original filename.
- MIME type.
- File size.
- SHA-256 checksum.
- File category.
- Created timestamp.

#### `audit_events`

- ID.
- Workspace ID.
- Actor user ID.
- Event type.
- Resource type.
- Resource ID.
- Sanitized metadata.
- Correlation ID.
- Created timestamp.

Use appropriate:

- UUID identifiers.
- UTC timestamps.
- Unique constraints.
- Foreign key constraints.
- Indexes.
- Database-level integrity checks.

Store timestamps in UTC and display them using the user's configured timezone.

Document future entities for:

- Job vacancies.
- Job source listings.
- JD versions.
- Professional assessments.
- Language assessments.
- Application quality assessments.
- Generated documents.
- Applications.
- Browser sessions.
- Recruitment email events.
- AI usage records.

Do not create speculative production tables for every future feature unless their schema is sufficiently defined.

Preserve a clean migration path for subsequent implementation phases.

---

## 13. Database migration strategy

Implement Alembic migration scripts.

Ensure:

- A fresh database can be initialized successfully.
- Existing data is not deleted during deployment.
- Migrations are repeatable and version-controlled.
- Migrations run before application services become ready.
- Only one migration process performs schema updates during startup.
- Migration failures prevent the application from starting incorrectly.

Do not use destructive database reset commands during production startup.

Do not use ORM automatic table creation as the production migration strategy.

Document manual migration and rollback procedures.

---

## 14. Frontend UI and UX requirements

Build a professional, modern, responsive web application.

The application must be designed for practical daily use, not as a generic AI chatbot interface.

### Design principles

- Clean and minimal.
- Professional SaaS dashboard appearance.
- Accessible typography.
- Consistent spacing.
- Clear information hierarchy.
- Responsive layouts.
- Desktop, tablet and mobile support.
- Light and dark themes.
- Accessible forms and controls.
- Clear loading, empty and error states.
- No unnecessary decorative elements.

Avoid:

- Excessive cards without meaningful information.
- Excessive gradients.
- Oversized headings.
- Unnecessary animations.
- Placeholder lorem ipsum.
- Fake application statistics.
- Non-functional buttons.
- Clipped text.
- Truncated important content.
- Horizontal page overflow.
- Overlapping UI components.

### Application shell

Implement:

- Collapsible desktop sidebar.
- Mobile navigation.
- Top navigation bar.
- Current user menu.
- Workspace identification.
- Theme selector.
- Application version display.
- Notification entry point.
- Breadcrumbs where appropriate.

### Navigation structure

Prepare the following navigation modules:

1. Dashboard.
2. Discovered Jobs.
3. Applications.
4. Approval Queue.
5. Live Browser.
6. Documents.
7. Mailbox.
8. Analytics.
9. Candidate Profile.
10. Agent Settings.
11. Integrations.
12. Execution History.
13. Administration.

Only the modules implemented in Phase 01 should be represented as operational.

Future modules may appear as clearly labeled planned features.

Do not create misleading buttons or fabricated demonstration data for future modules.

---

## 15. Dashboard

Create a functional dashboard connected to the backend.

For Phase 01, display real operational information including:

- Candidate profile setup status.
- Application configuration status.
- System health.
- Background worker status.
- Scheduler status.
- Recent execution history.
- Recent audit events.
- Available application modules.
- Onboarding progress.

Prepare the dashboard layout for future business metrics:

- Total discovered vacancies.
- Qualified vacancies.
- Skipped vacancies.
- Applications submitted.
- Pending approvals.
- Interview invitations.
- Rejections.
- Offers.
- Interview conversion.
- AI usage.
- Estimated operating cost.

Display empty states until actual data is available.

Never populate business metrics using fabricated production data.

Development fixtures must be clearly separated from production data.

---

## 16. Candidate profile foundation

Implement a basic candidate profile page.

Allow the authenticated user to configure:

- Display name.
- Preferred application locale.
- Preferred timezone.
- Country.
- City.
- Basic profile description.

Prepare UI sections for future implementation of:

- Master CV.
- Professional experience.
- Education.
- Certifications.
- Skills.
- Language proficiency.
- Work authorization.
- Salary expectations.
- Job preferences.
- Professional JD matching threshold.
- Document personalization settings.

Do not assume or hardcode the candidate's qualifications.

The detailed candidate profile and verified knowledge base will be implemented in Phase 02.

---

## 17. Agent settings foundation

Create a working, persisted settings page.

Organize the settings into:

- General.
- Job Discovery.
- Assessment.
- Documents.
- Automation.
- Notifications.
- AI Providers.
- Browser.
- Security.

For Phase 01, implement settings that are supported by the actual foundation:

- Application timezone.
- Preferred interface locale.
- Execution infrastructure enabled or disabled.
- General notification preferences.
- Basic execution configuration.

Prepare typed configuration models and extension points for later settings.

Future settings must support:

- Configurable professional JD match threshold from 0 to 100 percent.
- Independent language eligibility gate.
- Multiple candidate languages and CEFR proficiency.
- Configurable natural language instructions.
- Hard and soft preferences.
- CV customization intensity.
- Cover letter generation policy.
- Human-in-the-loop ON/OFF.
- Maximum daily applications.
- Configurable execution intervals.
- Active execution hours.
- AI provider and model selection.
- Daily and monthly AI budgets.
- Browser execution limits.

Do not implement fake AI execution or fake validation results.

Security-critical policies must remain enforced by the backend regardless of user prompt instructions.

---

## 18. Core architectural invariants

Document and preserve the following invariants for every subsequent implementation phase.

### Independent eligibility pillars

Professional JD matching and language eligibility are separate assessments.

Professional JD scoring must not include language proficiency.

The professional matching threshold must be dynamically configurable by the user.

A high professional match score must never compensate for an unmet mandatory language requirement.

### Persistent assessment history

Every discovered vacancy must eventually be persisted, including vacancies that are not suitable.

Previously assessed, unchanged vacancies must not trigger repeated AI inference.

Duplicate detection must occur before AI assessment.

Previously submitted applications must not be submitted again automatically.

### Candidate authenticity

The master CV and verified candidate facts must remain protected.

CV personalization must emphasize and rephrase genuine experience rather than fabricate qualifications.

Professional eligibility must be evaluated using the original verified candidate profile before generating a tailored CV.

### Quality and compliance

Application submission must be gated by:

- Professional eligibility.
- Mandatory language eligibility.
- Document quality.
- Candidate factual consistency.
- Application authorization.
- Employer and platform permissions.

The system must not bypass CAPTCHA, MFA or access restrictions.

### Configuration-driven execution

Candidate preferences, thresholds, schedules and automation policies must not be hardcoded.

Natural language instructions must never override deterministic security or eligibility constraints.

### Resource optimization

Prefer deterministic backend logic over AI inference where possible.

Use caching, versioning and idempotency.

The future browser engine will use Playwright for tested workflows and Browser Use for adaptive workflows where appropriate and permitted.

---

## 19. Background task infrastructure

Implement Celery and Redis integration.

Provide functional background task capabilities, including:

- Task submission.
- Task execution.
- Persistent execution records.
- Execution status retrieval.
- Error handling.
- Configurable retry policies.
- Correlation IDs.
- Task timeouts.
- Graceful shutdown.
- Execution locking where necessary.

Implement at least one safe, functional system diagnostic task that verifies:

- Database connectivity.
- Redis connectivity.
- Storage connectivity.
- Worker execution.

Expose the diagnostic task through an authenticated administrator action.

The frontend must display its actual execution status and result.

Do not implement dummy job applications or synthetic recruitment activities.

Prepare interfaces for future tasks such as:

- Job discovery.
- Job assessment.
- Document generation.
- Browser execution.
- Email monitoring.
- Notifications.

---

## 20. Scheduling infrastructure

Implement Celery Beat or an equivalent reliable scheduler consistent with the chosen architecture.

Requirements:

- Store schedule configuration persistently.
- Support timezone-aware execution.
- Support enabling and disabling scheduled tasks.
- Prevent overlapping executions where appropriate.
- Avoid duplicate scheduling across service restarts.
- Record scheduled execution results.
- Support manual execution of the diagnostic workflow.

Provide a working scheduled diagnostic task to demonstrate actual scheduler operation.

Future job automation must support:

- Every hour.
- Every two hours.
- Every four hours.
- Every six hours.
- Every twelve hours.
- Daily execution.
- Configurable custom intervals.
- Manual Run Now.
- Pause and resume.
- Daily application limits.
- Independent email monitoring schedules.

Only the scheduler foundation and diagnostic functionality are required in Phase 01.

---

## 21. Persistent file storage

Implement a storage abstraction with a local persistent-volume implementation.

The storage system must support future:

- Master CV files.
- Generated CVs.
- Cover letters.
- Application screenshots.
- Submission evidence.
- Browser-related artifacts.

Implement secure foundational capabilities:

- File metadata persistence.
- Configurable maximum upload size.
- File extension and MIME validation.
- Content checksum.
- Safe generated storage keys.
- Protection against path traversal.
- Authenticated file access.
- Ownership validation.
- File deletion with audit records.
- No public directory listing.

Files must survive container restarts and Coolify redeployments.

Do not expose uploaded files directly through publicly accessible filesystem paths.

Design the storage interface so that S3-compatible storage can be introduced later without modifying business logic.

---

## 22. Integration credential security

Implement a reusable encrypted credential storage service.

It will eventually store credentials for:

- OpenAI-compatible APIs.
- Gmail OAuth.
- Microsoft Graph OAuth.
- Telegram.
- Other authorized integrations.

Requirements:

- Encrypt sensitive credentials at rest using authenticated encryption.
- Store encryption keys separately from encrypted database values.
- Never return full credentials through normal API responses.
- Display masked values where appropriate.
- Support credential replacement and deletion.
- Prevent credential leakage through logs.
- Restrict credential access to authorized services.
- Document encryption key backup and rotation considerations.

Do not implement live provider connections during Phase 01.

Do not include real API keys, OAuth tokens or passwords in source control.

---

## 23. REST API requirements

Use versioned REST API endpoints.

Example structure:

```text
/api/v1/auth/login
/api/v1/auth/logout
/api/v1/auth/me
/api/v1/auth/change-password

/api/v1/users
/api/v1/workspaces

/api/v1/profile
/api/v1/settings

/api/v1/files
/api/v1/executions
/api/v1/schedules
/api/v1/audit-events

/api/v1/admin/system
/api/v1/admin/diagnostics
```

Implement endpoints as appropriate for actual Phase 01 functionality.

Provide:

- Request validation.
- Response schemas.
- Consistent error responses.
- Correct HTTP status codes.
- Authentication.
- Authorization.
- Pagination for list endpoints.
- Structured error codes.
- OpenAPI documentation.

Do not expose administrative diagnostics or sensitive operational details publicly.

Disable or protect interactive API documentation in production if necessary.

---

## 24. Application state and error handling

Implement a consistent error-handling strategy across frontend and backend.

The application must gracefully handle:

- Database unavailable.
- Redis unavailable.
- Expired authentication session.
- Unauthorized resource access.
- Invalid input.
- Failed background tasks.
- Storage unavailable.
- Missing environment configuration.
- Migration failures.
- Unexpected server errors.

Provide actionable user-facing messages.

Do not expose raw stack traces, database credentials or internal security details to users.

Use correlation IDs to associate UI errors with backend logs.

---

## 25. Logging and audit requirements

Implement structured application logs.

Include relevant fields:

- Timestamp.
- Log level.
- Service name.
- Correlation ID.
- Execution ID where applicable.
- User or workspace identifier where appropriate.
- Event type.
- Error category.
- Sanitized error details.

Audit the following events:

- Login and logout.
- Failed authentication attempts.
- Password changes.
- User creation.
- Role changes.
- Profile updates.
- Settings updates.
- Credential changes.
- File uploads and deletions.
- Diagnostic execution.
- Schedule changes.
- Administrative actions.

Do not log:

- Passwords.
- API keys.
- OAuth tokens.
- Session cookies.
- Full CV content.
- Unnecessary candidate personal information.

Document log retention and data privacy considerations.

---

## 26. Security and privacy requirements

Treat CareerPilot AI as an application that processes sensitive personal information.

Apply security-by-design principles.

Implement:

- Backend authorization checks.
- Tenant and user ownership validation.
- Password hashing.
- Secure sessions.
- CSRF protection where applicable.
- Restricted CORS.
- Input validation.
- Safe database queries.
- Secret management.
- Credential encryption.
- Secure file handling.
- Rate limiting on sensitive endpoints.
- Production security headers.
- Restricted internal service networking.

Prepare the application for future GDPR-aligned operations, including:

- Data access.
- Data export.
- Data deletion.
- Data minimization.
- Configurable retention.
- User consent.
- Auditability.

Do not claim legal or regulatory certification.

Document outstanding privacy and security requirements for the future commercial SaaS.

Public registration must remain disabled by default.

---

## 27. Health checks and system administration

Implement separate liveness and readiness endpoints.

### Liveness

Indicates whether the application process is functioning.

### Readiness

Indicates whether required services are available for application operation.

Check relevant dependencies:

- Database.
- Redis.
- Persistent storage.
- Migration state.

Provide authenticated detailed diagnostics for:

- Backend.
- Frontend.
- PostgreSQL.
- Redis.
- Worker.
- Scheduler.
- Storage.

Expose component health in the administration dashboard.

The system must not report a service as healthy merely because its configuration exists.

---

## 28. Coolify deployment documentation

Create `docs/DEPLOYMENT_COOLIFY.md` containing explicit, step-by-step deployment instructions.

Cover:

### Prerequisites

- Existing Coolify installation.
- Target VPS.
- GitHub repository.
- PostgreSQL and Redis services.
- Domain or subdomain.
- Required environment variables.

### Deployment procedure

1. Connect the GitHub repository to Coolify.
2. Create a new project or application.
3. Select Docker Compose as the build and deployment method.
4. Configure the repository branch.
5. Configure the Compose file location.
6. Configure database connectivity.
7. Configure Redis connectivity.
8. Configure secure application secrets.
9. Configure initial administrator credentials.
10. Assign a public domain to the frontend service.
11. Configure HTTPS through Coolify.
12. Deploy the application.
13. Verify container health.
14. Verify database migrations.
15. Verify authentication.
16. Execute the diagnostic workflow.
17. Verify background worker and scheduler functionality.
18. Confirm persistent storage.

Include documented examples for existing Coolify-managed PostgreSQL and Redis connection URLs without real credentials.

Explain how to ensure internal services are reachable from the Compose application using the appropriate Coolify networking configuration.

Document:

- Environment variable generation.
- Deployment troubleshooting.
- Database migration troubleshooting.
- Persistent volume troubleshooting.
- Reverse proxy issues.
- Worker connectivity.
- Service logs.
- Redeployment.
- Backup and restore.
- Rollback procedures.

Do not require manual installation of application runtime dependencies on the VPS.

Do not assume that Codex Cloud can access the actual Coolify server.

Clearly distinguish locally validated deployment behaviour from deployment steps requiring verification on the real server.

---

## 29. Backup and persistence requirements

Ensure the following data survives container restart and redeployment:

- User accounts.
- Workspaces.
- Candidate profiles.
- Application settings.
- Encrypted integration credentials.
- Execution history.
- Scheduled tasks.
- Stored files.
- Audit records.

Document backup and restore procedures for:

- PostgreSQL.
- Persistent file storage.
- Encryption keys.
- Application configuration.

Do not store important application data only inside ephemeral container filesystems.

Database migration and application deployment must not silently erase existing data.

---

## 30. Testing requirements

Create meaningful automated tests.

### Backend tests

Cover:

- Application startup.
- Authentication.
- Password hashing.
- Authorization.
- Workspace ownership.
- Profile persistence.
- Settings persistence.
- Credential encryption and masking.
- File access restrictions.
- Database migrations.
- Background task execution.
- Execution status transitions.
- Scheduling configuration.
- Health checks.
- Audit logging.

### Frontend tests

Cover:

- Login page.
- Protected routes.
- Dashboard rendering.
- Profile settings.
- Error states.
- Loading states.
- Navigation.
- Responsive layout.
- System diagnostic execution.

### Integration tests

Verify:

- Frontend to backend communication.
- Backend to PostgreSQL communication.
- Backend to Redis communication.
- Worker execution.
- Scheduler execution.
- File persistence.
- Database persistence.
- Session security.

### Deployment validation

Where the execution environment supports it, run:

- Dependency installation.
- Backend linting.
- Backend tests.
- Frontend linting.
- TypeScript type checking.
- Frontend tests.
- Frontend production build.
- Docker Compose configuration validation.
- Docker image builds.
- Container startup tests.
- HTTP health checks.

If Docker or another required runtime is unavailable in Codex Cloud, document the exact blocker and provide reproducible commands for validation on the target environment.

Never claim tests passed unless they were actually executed successfully.

---

## 31. Resource optimization

The initial deployment must be practical on a 4-vCPU, 8 GB RAM VPS.

Use conservative defaults:

- One background worker execution slot.
- One active scheduler.
- Reasonable database connection pool sizes.
- No GPU dependency.
- No locally hosted LLM.
- No Kubernetes.
- No unnecessary monitoring stack.
- No unnecessary microservices.
- No resource-intensive browser runtime during Phase 01.

Future browser automation will initially support one concurrent browser session.

Document estimated resource consumption and clearly distinguish estimates from measured results.

---

## 32. Phase 01 acceptance criteria

Phase 01 is considered complete only when the following conditions are satisfied.

### Application

- The application has a functional web interface.
- The administrator can log in and log out.
- Public registration is disabled by default.
- Protected routes and APIs reject unauthorized access.
- The user can create or update a basic candidate profile.
- Implemented settings persist in PostgreSQL.
- The dashboard displays actual system information.
- Future modules are clearly identified as not implemented.
- No fabricated job statistics are displayed.

### Infrastructure

- Dockerfiles are available.
- Docker Compose configuration is available.
- Required environment variables are documented.
- External PostgreSQL and Redis are supported.
- Local development deployment is documented.
- Database migrations are functional.
- Background worker execution is functional.
- Scheduler infrastructure is functional.
- Persistent file storage is functional.
- Health checks are functional.

### Security

- Passwords are securely hashed.
- Sensitive credentials are encrypted.
- User-owned data is protected by authorization checks.
- Internal services are not publicly exposed.
- No production secrets are committed.
- Uploaded files are protected.
- Audit records are generated for relevant operations.

### UI

- Desktop layout works.
- Mobile layout works.
- Important text is not clipped or truncated.
- Forms have validation.
- Loading and error states are present.
- Navigation is consistent.
- Implemented controls are functional.

### Documentation

- README is complete.
- Coolify deployment instructions are complete.
- Architecture is documented.
- Data model is documented.
- Acceptance criteria are documented.
- Implementation status is documented.
- Outstanding limitations are documented.

---

## 33. Explicitly out of scope

Do not implement the following in Phase 01:

- Live LinkedIn automation.
- Live Indeed automation.
- Live Stepstone automation.
- Job board scraping.
- Actual AI JD assessment.
- Actual language eligibility inference.
- AI CV rewriting.
- Cover letter generation.
- Browser Use execution.
- Playwright recruitment workflows.
- Workday application submission.
- SAP SuccessFactors application submission.
- BambooHR application submission.
- Gmail OAuth integration.
- Microsoft Graph integration.
- Telegram delivery.
- Automated recruitment email classification.
- Autonomous job applications.
- Subscription management.
- Stripe.
- Credit purchasing.
- Public SaaS onboarding.
- Commercial marketing websites.

These will be addressed in subsequent phases.

Create extension points without introducing fake implementations.

---

## 34. Instructions for future development phases

Create `AGENTS.md` containing persistent engineering instructions.

Require subsequent Codex tasks to:

1. Read the requirements and architecture documentation.
2. Review existing implementation before modifying it.
3. Preserve existing functionality.
4. Maintain Coolify deployment compatibility.
5. Maintain database migration compatibility.
6. Avoid destructive schema changes.
7. Avoid hardcoded candidate preferences.
8. Maintain independent professional and language assessments.
9. Preserve candidate factual integrity.
10. Prevent duplicate applications and repeated unnecessary inference.
11. Protect sensitive user data.
12. Implement actual functionality rather than mock demonstrations.
13. Add or update automated tests.
14. Execute relevant tests and builds.
15. Update implementation status.
16. Document architectural decisions.
17. Document unresolved blockers.
18. Keep the application deployable after each phase.

Subsequent implementation phases must extend the existing foundation rather than rebuilding the application from scratch.

---

## 35. Implementation procedure

Execute the work in the following order:

1. Inspect the repository and existing documentation.
2. Identify existing functionality and technical constraints.
3. Establish the implementation plan.
4. Create or update the architecture documentation.
5. Implement the backend foundation.
6. Implement database models and migrations.
7. Implement authentication and authorization.
8. Implement settings and storage services.
9. Implement background task and scheduler infrastructure.
10. Implement the frontend and application shell.
11. Integrate frontend and backend functionality.
12. Implement operational diagnostics.
13. Implement Dockerfiles and Docker Compose.
14. Add automated tests.
15. Execute available tests and production builds.
16. Resolve identified implementation defects.
17. Complete Coolify deployment documentation.
18. Update the implementation status and changelog.
19. Review the Phase 01 acceptance criteria.

Do not stop after generating an implementation plan.

Complete the implementation within the current task to the extent supported by the execution environment.

If an essential dependency or runtime is unavailable, complete the remaining work and explicitly document the limitation.

---

## 36. Final delivery report

At the end of implementation, provide a structured report containing:

### Implementation summary

- Implemented features.
- Architecture decisions.
- Repository structure.
- Database migrations.
- Security controls.

### Validation results

- Tests executed.
- Tests passed.
- Tests failed.
- Production build results.
- Docker validation results.
- Known limitations.

### Deployment information

- Required Coolify configuration.
- Required environment variables.
- Public-facing service.
- Internal services.
- Persistent volumes.
- Initial administrator setup.
- Deployment verification procedure.

### Phase readiness

- Completed Phase 01 acceptance criteria.
- Incomplete acceptance criteria.
- Outstanding technical risks.
- Recommended corrective actions.
- Readiness for Phase 02.

Do not claim production readiness if mandatory acceptance criteria remain unverified.

Deliver a coherent, working application foundation suitable for incremental deployment and further development.

The final goal of Phase 01 is a secure, functional, responsive CareerPilot AI web application that can be deployed on Coolify and extended through subsequent Codex implementation phases.

## Phase 02 baseline

The Phase 02 implementation brief extends the baseline with persistent onboarding, verified candidate facts, private versioned PDF and DOCX master CVs, and independently versioned candidate policies. Candidates can enter information manually or review source-backed AI suggestions. Candidate confirmation is required before facts are verified or an AI proposal changes preferences.

Professional score thresholds and weights, language eligibility, work authorization, document policies, automation, and job sources are configured independently. AI providers are configured in the application, with encrypted credentials, model routing, usage accounting and budget limits. Discovery, live JD assessment, document generation, recruitment integrations and browser submission are later phases.

## Phase 03 baseline

Discover jobs from authorized public employer feeds and import direct links, descriptions, native alerts and previous applications. Persist canonical vacancies, source listings, description versions and candidate decisions. Use deterministic duplicate detection and require review for ambiguous matches. Discovery, scheduling and reporting operate independently of future assessment and application workflows.

## Phase 04 baseline

Assess complete canonical vacancies using verified candidate facts. Keep professional matching independent from language and additional mandatory eligibility. Apply weighted scoring and the candidate's threshold deterministically. Keep source and candidate evidence, cache valid reusable stages, and expose current qualified vacancies with provenance for future document preparation.

## Phase 04.1 baseline

Configure external discovery APIs, authorized remote MCP and read-only job-alert email processing in the application. Persist quotas, privacy settings and geographic search configuration without provider-specific environment variables. Reuse canonical vacancies and protect assessment from partial descriptions and stale eligibility.

## Phase 05 application documents

Document preparation uses current qualification and verified evidence, records factual and file validation, and enforces review policies at handoff. See [Document generation](DOCUMENT_GENERATION.md).

## Phase 06 application execution

Keep document approval, application authorization and outcome confirmation independent. Validate the package and provider capability before use. Store the exact reviewed manifest, durable attempt, and confirmation evidence. See [Submission safety](SUBMISSION_SAFETY_GATE.md).
