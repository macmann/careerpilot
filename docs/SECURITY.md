# Security and privacy

- Argon2id protects passwords. Admin bootstrap is serialized, only runs on an empty users table, and requires a password change. Registration is disabled. Login is throttled per normalized email and gateway address via Redis. Use a dedicated Redis database to scope these counters.
- Browser sessions use HttpOnly SameSite=Strict cookies, Secure in production, with 12-hour absolute expiry. Only keyed token digests are stored. Password changes and account status updates revoke prior sessions. Mutations check the exact Origin and a session-bound CSRF token. The frontend is same-origin and the backend grants no cross-origin permissions.
- Membership is resolved from the active session and database. Owner-scope queries and membership foreign keys prevent access across workspace and account boundaries. Workspace-wide administrative actions require the administrator role.
- Fernet encrypts credential values. API responses expose a constant mask. Before rotating the encryption key, take a backup, pause writes, and re-encrypt stored values with a controlled rotation procedure. Automated rotation is deferred. Rotating the application secret invalidates sessions.
- Files use generated UUID keys inside a private volume and are served only after owner checks. Uploads are bounded and checked for PDF media type, suffix and signature. Downloads are attachments. This phase performs format checks and does not provide malware scanning or full PDF content validation. Interrupted cross-store operations can leave inaccessible orphan blobs. Reconcile them against a database backup during maintenance.
- The frontend sets content type, framing, referrer, permission and selected CSP controls. Coolify handles TLS and edge HSTS. Avoid collecting proxy access logs that include credentials or candidate files. Restrict service logs and backups to administrators. Review failed authentication patterns and manage retention for audit, diagnostic, backup and proxy logs.
- Future commercial readiness needs documented data inventory and retention policies, auditable export and deletion, consent flows, tenant lifecycle and threat modeling. This phase implements private deployment controls.

## Candidate data and AI

The candidate must consent before sending extracted CV text or instructions to a configured provider. The provider key is encrypted with the existing Fernet vault, and API responses expose a fixed mask. Changing a compatible provider endpoint requires a new key. The worker checks that the provider and key revision still match the queued job before sending data.

The provider transport accepts only public HTTPS destinations on port 443, rejects ambiguous URLs and credentials in URLs, checks all DNS answers, pins the connection to validated addresses, verifies the original TLS hostname, and follows no redirects. Response size and connection/read operations are bounded. Application-layer controls complement egress rules on the host.

Original files are private immutable attachments. DOCX extraction examines bounded archive contents and rejects active macro packages and XML declarations that can expand entities. PDF extraction is bounded by the worker time limit and document size/page limits. Image-only PDFs need a text-based replacement or manual entry. Uploaded files are not malware-scanned.

Profile export includes candidate facts and links to private originals. An earlier CV can be deleted after replacement, which removes its original, extracted text and evidence excerpts while retaining provenance metadata. Superseded facts and historical settings remain in PostgreSQL. Full account erasure, automated retention and coordinated backup deletion are not yet implemented.

## Phase 03 discovery

User-provided links and alert resources are parsed locally. Server retrieval uses only adapter-defined HTTPS hosts and validated public board identifiers. Each result of DNS resolution is checked for a public address, and the connection is pinned with TLS hostname verification. Redirects are refused. Per-request size, time, request count, cooldown, and worker duration caps apply.

The application strips HTML navigation and active elements and displays job descriptions as text. It stores a content checksum and structured alert results without keeping the raw mailbox message. Source and application links accept public HTTP or HTTPS without credentials. Job content is untrusted data and never triggers agent instructions. All Phase 3 writes are candidate-scoped, and a queue claim and candidate lock protect execution and identity. Third-party pages and feeds remain subject to employer and platform permission and retention requirements.

## Phase 04 assessment

Assessment requires candidate authorization to send relevant data to the configured provider. Vacancy text remains untrusted evidence. Language and job requirement extraction omit the candidate profile, and professional matching omits contact, language, authorization and CV data. Evidence quotes and verified fact references are checked before a decision can qualify. Workers recheck ownership, candidate state and current decision inputs. Live qualifications are hidden when data is stale, a mandatory gate fails or the candidate already applied.

## Phase 04.1

Custom remote endpoints require administrator configuration. The backend accepts public HTTPS, checks every resolved address, pins the connection while verifying the original TLS hostname and refuses redirects. Provider queries, OAuth tokens and API credential material are excluded from logs and browser responses. Google callback state expires, is consumed once and is bound to the initiating browser and active account. The granted mailbox must match the configured address. OAuth uses the Gmail read-only scope and supports explicit disconnect and token revocation. Untrusted email content enters only the vacancy parser, and partial JD content cannot enter assessment.

## Prepared document security

Document artifacts are candidate-private and SHA-256 verified before download and handoff. PDF active content, external DOCX relationships and unsafe archive entries fail validation. Provider payloads treat all inputs as untrusted evidence. Dedicated identity, contact, and screening fields are excluded from model evidence. Candidate-entered writing instructions can be sent with consent.

## Application and browser boundaries

Application plans and live review sessions are candidate-private. Submission claims are persisted before remote effects. Exact file uploads are validated and uncertain attempts retain duplicate protection. The browser worker uses fixed fixture routes on an internal network. Human control cannot initiate a mutating navigation. See [Live Browser transport](NOVNC_SECURITY.md).

## Adaptive browser isolation

The controlled Browser Use registry grants only field mapping and stop. A mapping requires the expected fixture URL, visible elements and a valid approved purpose. The agent gets fixture labels and purpose identifiers. Candidate answers, file contents and provider credentials remain outside its context. Configured inference uses a short-lived internal ticket and the existing candidate budget and usage ledger.

Active browser takeover applies only to controlled preparation. Playwright preparation blocks the fixture submission POST, and the adaptive inspection fixture has no submission form. Returning control discards arbitrary graphical edits and queues a fresh manifest-based preparation. Final submission runs behind the separate authorization and attempt-persistence gates.

Agent reservations and activity are candidate-owned. Scheduler inputs never grant permission to apply to an external site. Automatic approval is checked against current fixture-only policy, current answers and the exact manifest. Stop and pause affect future managed work. An already started irreversible attempt remains subject to confirmation or reconciliation.

Recruitment sync uses the existing Gmail read-only scope. The email classifier handles untrusted text without interactive tools. Telegram messages contain generic outcome categories or aggregate counts, and pairing requires a private chat and one-time code. Email association cannot authorize a submission or bypass provider receipt verification.
