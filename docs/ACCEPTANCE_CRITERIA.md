# Phase 01 acceptance criteria

- Verify clean deployment and idempotent Alembic upgrade. Run readiness and confirm database, Redis, schema and storage checks.
- Verify temporary administrator provisioning, forced credential change, login/logout, session expiry, disabled registration, mutation protection and role permissions.
- Save and reload a profile and settings. Verify records, uploaded documents, and credentials remain isolated by both workspace and owner.
- Confirm dashboard health is based on actual probes and shows real execution and audit history. Confirm future modules are labeled planned. Check desktop and mobile layouts, navigation, validation, loading and error states.
- Submit a manual diagnostic and wait for its persisted result. Enable a schedule, wait for a scheduled result, and confirm the run does not overlap another diagnostic.
- Verify the production Compose config and the standalone build/start. Restart services and check persistence. On Coolify, verify the HTTPS domain, trusted proxy routing, internal service networking and restoration procedures.
- Verify documentation covers current functions, limitations, security, database migration and backup. See [results](IMPLEMENTATION_STATUS.md).
