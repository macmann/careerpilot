# Phase 07 handoff

The application execution endpoint exposes durable application state, exact submitted artifact references where verified, candidate action states, and receipt evidence. A subsequent orchestrator may inspect or prioritize drafts and continuation work. Submission still requires a current, exact application authorization.

Notifications or links in Phase 08 may identify the execution and guide candidates through authenticated review. External replies may authorize only exact, scoped and expiring actions.

A controlled application may report `preparing` while the durable worker maps the portal fields. Continue to rely on the application execution record. A pre-submission model, controller or required-answer failure becomes `blocked` with an audit reason. Only the existing application gate may record an irreversible attempt.

Phase 07 can use `POST /api/v1/application-executions/{id}/prepare-browser` to queue controlled browser preparation. Read `GET /api/v1/application-executions/{id}` and `GET /api/v1/application-executions/{id}/events` for progress and intervention reasons. Browser sessions are listed at `GET /api/v1/browser/sessions`; their `pause`, `takeover`, `resume` and `stop` actions use the existing session command route. Keep `approve`, `submit`, `cancel` and `reconcile` on the application execution. Browser preparation and submission are separate intents. The execution event stream is the durable reference for later notification work. Capacity is fixed at one worker slot and there is no dedicated capacity endpoint.

The coordinator now consumes these execution boundaries through the existing scheduler. See [Autonomous workflow](AUTONOMOUS_WORKFLOW.md) for implemented modes and [Phase 08 handoff](PHASE_08_HANDOFF.md) for persisted event references.
