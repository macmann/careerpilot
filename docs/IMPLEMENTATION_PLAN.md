# Implementation plan
1. Establish configuration, persistence, migrations and membership-scoped authentication.
2. Implement profile, settings, credential, storage and audit operations.
3. Persist diagnostic executions and run them through Celery and a durable schedule.
4. Connect the responsive Next.js dashboard and forms through same-origin routing.
5. Exercise the stack with PostgreSQL and Redis and document Coolify deployment.

## Phase 02 implementation

1. Apply the additive candidate migration and preserve Phase 01 APIs and deployment topology.
2. Use Candidate Profile to enter verified facts, upload and process an immutable master CV, and persist onboarding progress.
3. Manage candidate policies under Agent Settings and configure provider credentials, routes and budgets under Integrations.
4. Use the existing Redis and Celery services to execute candidate processing and publish status through Execution History.
5. Verify the migration against Phase 01 data and exercise both the API and frontend on the standalone stack.

## Phase 03 rollout

1. Apply the additive vacancy migration with the existing migration service.
2. Import candidate history and authorized job alerts, then review possible duplicates.
3. Add authorized employer feeds and local search queries in Discovered Jobs. Check each feed and run discovery manually before enabling a schedule.
4. Use discovery reports to check source readiness and resource limits. Phase 4 consumes unique complete JD versions and candidate decision state.

## Phase 04 rollout

Apply the additive assessment migration. Set a verified professional and language profile, professional threshold, and relevant hard filters. Configure a provider and task models. Enable AI assessment consent and run a manual vacancy assessment before opting in to automatic assessment after discovery. Review ambiguous cases and verify qualified results before planning Phase 5.

## Phase 04.1 roadmap adjustment

The API-first discovery and Gmail job-alert work precedes Phase 05. Phase 08 extends the same Gmail authorization, filtering and cursor services for recruitment outcomes. Phase 06 owns application destination execution and permissions. Existing direct-board access restrictions remain in effect.

## Phase 05 application documents

The implementation extends the existing assessment and Celery workflow with evidence selection, fixed-format rendering, validation, exact approvals and an independent read-only delivery contract for Phase 06.

## Phase 06 delivery

The current delivery adds the application domain, manual handoff, controlled adapters, confirmation recovery, and a private fixture browser. Remaining provider and browser capabilities are tracked in [Implementation status](IMPLEMENTATION_STATUS.md).

## Phase 06.1 durable execution

Phase 06.1 sits between the application execution foundation and Phase 07 orchestration. The first operational changes move controlled submissions into Celery with a PostgreSQL outbox and add safe reopening of controlled browser profiles. Adaptive execution, secure noVNC, and authorized third-party authentication remain separate completion items. See [Phase 06.1 implementation](PHASE_06_1_EXECUTION.md).

## Phase 06.2 controlled Browser Use

Phase 06.2 adds bounded adaptive form preparation to the existing durable workflow. Phase 06.3 covers noVNC and third-party login. See [Browser Use integration](PHASE_06_2_ADAPTIVE_EXECUTION.md).

Phase 06.4 connects controlled browser preparation to the same graphical display and execution queue. Phase 07 can queue preparation and consume execution state through the existing application service endpoints. Live employer authorization, live model validation and target-host deployment belong to later phases.

Phase 07 connects the existing discovery, assessment, document and application stages through a durable candidate coordinator. Remaining capacity, profile and live-provider work is tracked in [Autonomous workflow](AUTONOMOUS_WORKFLOW.md).

Phase 08 links recruitment messages, candidate outcomes and application events to a separate notification outbox. See [Phase 09 handoff](PHASE_09_HANDOFF.md) for controlled validation boundaries.

Phase 10 begins with authorized integration checks and the target-host release gates documented in [Phase 10 handoff](PHASE_10_HANDOFF.md).
