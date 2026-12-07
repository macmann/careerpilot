# Phase 07 handoff

The application execution endpoint exposes durable application state, exact submitted artifact references where verified, candidate action states, and receipt evidence. A subsequent orchestrator may inspect or prioritize drafts and continuation work. Submission still requires a current, exact application authorization.

Notifications or links in Phase 08 may identify the execution and guide candidates through authenticated review. External replies may authorize only exact, scoped and expiring actions.

A controlled application may report `preparing` while the durable worker maps the portal fields. Continue to rely on the application execution record. A pre-submission model, controller or required-answer failure becomes `blocked` with an audit reason. Only the existing application gate may record an irreversible attempt.
