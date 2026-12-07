# Application execution engine

Start from an application-ready document package on Documents and choose a destination. Applications stores the exact approval manifest and tracks candidate action, confirmation and history.

The normal workflow moves from prepared to approved, then manual handoff and candidate-attested submission. The controlled API and Chromium paths can also use needs input, submitting, submission uncertain and provider-confirmed submission. Drafts can be cancelled. A manual handoff can be closed after candidate confirmation that no submission occurred.

PostgreSQL stores the execution, package and vacancy references, answers, exact file versions, authorization, attempt timestamps and confirmation. A worker restart after an irreversible attempt is treated as uncertain. See [Approval](APPLICATION_APPROVAL.md) and [Recovery](SUBMISSION_RECOVERY.md).
