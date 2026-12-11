# Phase 11.3 platform administration

Platform authority lives on the user record. Workspace membership still determines which private workspace and candidate records a session can use. Platform account management returns account status and service allowances. Private candidate records continue to require candidate ownership.

## Configuration ownership inventory

| Owner | Settings, credentials and operations | Primary entry points |
| --- | --- | --- |
| Platform | Account creation, activation status, access reset, disablement, AI spending and request allowances, and allowed discovery providers | Platform Administration → Users |
| Platform | OpenAI or compatible endpoint, encrypted API key, connection status, default and fallback models, task routing, pricing, global and default candidate budgets | AI configuration and Usage and costs |
| Platform | Shared discovery and MCP registrations, approved URLs and tools, markets, credentials, rate and request limits, provider enablement and connection tests | Discovery providers and MCP connectors |
| Platform | Google OAuth client ID and encrypted client secret, fixed Google endpoints, read-only scope and exact redirect URL | OAuth applications |
| Platform | Shared Telegram bot and delivery infrastructure. Host credentials and deployment keys remain infrastructure-managed. | Notification infrastructure and Coolify |
| Platform | Adaptive browser limits and availability, global coordinator mode and daily ceilings, diagnostics, diagnostic scheduling, account audit, QA runs and reports | Browser infrastructure, Platform policies, Operations and Debug |
| Candidate | Personal and regional details, verified facts, languages, work authorization, screening answers, CV versions, related files, and onboarding | Candidate Profile and Documents |
| Candidate | Target roles, geographies, filters, discovery schedules, enabled available providers, public employer feed selections, assessment policy, language eligibility and document consent | Agent Settings, Discovered Jobs and Assessments |
| Candidate | Gmail mailbox identity, encrypted OAuth tokens, consent, filters, cursors and authorized synchronization history | Connected Accounts → Email |
| Candidate | Telegram private chat pairing, timezone, quiet hours, digest and category preferences, and delivery history | Connected Accounts → Notifications |
| Candidate | Job history, review decisions, applications, approval manifests, browser sessions, reusable profile selections, credentials held by Chromium, and execution history | Existing workspace sections |
| Candidate | Authentication, password changes, locale, service allowance and attributable usage | Account Security, Agent Settings and Connected Accounts → Usage |

The platform AI registry is encrypted separately from the owner-scoped credential vault. The same resolver serves CV parsing, preference interpretation, assessments, documents, adaptive browser inference, recruitment classification and optional QA analysis. The global advisory lock serializes budget evaluation and metered inference through the provider call. Global budgets cover the existing platform usage ledger. Candidate defaults apply unless an administrator assigns an override. Unknown prices or recent unpriced usage block spending under an applicable monetary cap. Costs are estimates.

The discovery registry uses a candidate subscription for each available shared provider. Credentials stay in the platform registry. Quotas count requests across candidate subscriptions to the same provider, including retries. Changes to a shared registration invalidate older subscriptions and queued outbound requests check the current registration. Existing legacy personal Gmail authorizations and Telegram pairings remain private. Configuring a shared Gmail application leaves existing authorizations in place, and the candidate authorizes a new shared mailbox connection themselves. Telegram pairing consumes each eligible one-use code and binds a private chat to one candidate per bot configuration.

Platform ceilings limit the existing automatic coordinator. Existing durable jobs, ownership checks, approval gates, browser limits and service configuration still apply. In-flight network requests authorized before a disablement may finish. Later requests and session checks use the updated account state.

## Migration and Coolify

1. Confirm the current release and the audited bootstrap administrator, and take a verified PostgreSQL dump and a matching backup of the private file volume and encryption key. Stop schedulers and workers before capturing the final deployment backup so in-flight work cannot advance during the backup.
2. Deploy the branch using the current Coolify Compose file. Keep the existing volumes and secrets, one scheduler and conservative worker concurrency. Confirm the migration service exits successfully at 0018_platform_services and check frontend and API readiness before resuming job processing.
3. Sign in as the legitimate original bootstrap administrator. The migration grants platform authority to the unique account recorded by the trusted bootstrap audit event. It leaves all workspace roles intact. Fresh installs assign the explicit permission during bootstrap. If the event is missing or ambiguous, verify the intended account against the deployment records and have a database administrator assign the permission to that exact user ID in a controlled transaction. Candidate and workspace management cannot disable or demote platform administrators.
4. Open **Platform Administration → AI configuration**. Configure a new provider or select **Import my legacy configuration**. The import copies only that administrator's existing AI provider, encrypted AI key, routing and budget. It rejects a preexisting platform provider and leaves all personal tokens, files, browser profiles and private configuration intact. Review any imported limits before enabling usage. Other shared registrations are configured separately by the operator.
5. Register the exact Google callback displayed in **OAuth applications**. Start with one disposable candidate, explicit service allowances, one enabled discovery provider, and a dedicated Telegram bot if needed. Verify basic sign-in, independent onboarding and private file access with two candidates. Follow the [Coolify deployment instructions](DEPLOYMENT_COOLIFY.md).
6. If rollback is necessary, stop writers and restore the matching pre-upgrade PostgreSQL and file-volume snapshots, keys and application revision. Keep a separate post-upgrade backup before restoration for reconciliation. Alembic downgrade is unsuitable once shared credentials or bot pairings are in use. Keep the persistent volumes during a redeploy.

## Outstanding limits

- Each shared provider type has one registration. Existing multiple public employer feeds remain candidate-owned. Production licensing and authorization must be verified before an operator enables a provider.
- The coordinator uses platform ceilings and the existing queue. Fair-share scheduling, cross-provider workload allocation, and a global daily cap on user-initiated external manual handoffs remain outside this implementation. Global browser concurrency remains an infrastructure limit.
- Administrative platform-role changes outside first bootstrap use an operator-controlled database procedure.
- Live provider access, a deployed Coolify QA runner, real mailbox consent, Telegram delivery and a production rollback require authorized host validation.

## Validation

- PostgreSQL 17 and Redis 7 ran locally in disposable directories. Fresh Alembic installation and schema drift checks passed. A separate upgrade from the previous schema preserved two existing profiles and promoted only the audited bootstrap administrator. Repeating the upgrade succeeded.
- The backend suite passed 104 tests. Fifteen tests that require private portal, adaptive or graphical fixtures were skipped. Mocked tests covered separate candidate accounts, shared AI and usage limits, provider testing and request quotas, OAuth replay and ownership, and shared Telegram pairing.
- Frontend ESLint and the Next.js production build, including TypeScript validation, passed. A Chromium smoke test exercised platform account creation, the temporary password change, candidate denial at the direct Administration URL, and the mobile Connected Accounts page.
