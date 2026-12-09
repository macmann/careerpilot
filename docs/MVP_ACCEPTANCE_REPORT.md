# MVP acceptance

Phase 09 advances a controlled functional MVP. Branding, lifecycle features and controlled automation are exercised locally. The public domain is a deployment example and the application origin remains configurable.

Live integration acceptance depends on authorized provider checks. Production operational acceptance depends on target-host deployment, clean image builds, backup and restore, and a sustained workload. These are separate release gates. See [Phase 10 handoff](PHASE_10_HANDOFF.md).

| Acceptance level | Status | Evidence and remaining gates |
| --- | --- | --- |
| Controlled functional | Conditional | The implemented changes passed the controlled regressions. Broader scheduling, analytics, extraction and sustained failure testing remain incomplete. |
| Live integration | Conditional | Authorized discovery, model, Gmail, Telegram and ATS checks require real account access and explicit destination permission. |
| Production operational | Pending Phase 10 | Target-host deployment, clean image builds, coordinated private-storage restore and a sustained workload remain open. |

Validation covered the 93 passing baseline and Phase 09 backend regression cases, with 15 optional cases skipped in that run. It also covered four focused Phase 09 checks, including the new duplicate email-authentication header regression. The private-stack tests exercised fixture API and browser submission, adaptive preparation with an unresolved answer, graphical sign-in persistence, Playwright and Browser Use takeover, Celery delivery and controlled agent execution. The initial storage-related browser failures passed on rerun.

All 11 Chromium workspace tests passed, including mobile document preparation and manual handoff, scheduled diagnostics, and recruitment analytics. Compose validation, migration head verification and standalone health checks passed. See the [benchmark results](PERFORMANCE_BENCHMARKS.md), [restore rehearsal](BACKUP_AND_RESTORE.md) and [image build results](PRODUCTION_BUILD_VALIDATION.md).

Phase 10 deployment and release gates are tracked independently in the [production acceptance report](PRODUCTION_ACCEPTANCE_REPORT.md).
