# Workflow recovery

The existing execution outboxes publish queued records after commit and can redeliver work. A stage reservation binds candidate, vacancy, stage and input fingerprint to a domain run or application. Reconciliation can continue after scheduler restart. Material assessment, model and document input changes can create new eligible stage keys.

Repeated identical failures stay visible in domain history and are not automatically retried by creating duplicate work. Manual domain controls can retry work where that domain permits. Submission approval and attempt records are separate. A stuck irreversible attempt remains uncertain and requires reconciliation. Pausing an agent does not claim that a request already sent to a portal was cancelled.
