# Workflow scheduling

CareerPilot uses the existing Celery Beat dispatcher. A managed candidate has an independent configurable discovery interval and an operating window for assessment, preparation and application advancement. Gmail retains its existing connected-mailbox schedule and can run outside the application window. Manual discovery and Gmail controls move the next eligible action forward through the same scheduler.

The scheduling time zone uses IANA identifiers, initially Europe/Berlin. Local midnight determines agent quota days. An overnight window belongs to the weekday on which it starts. Equal start and end times enable the whole selected day. Durable stage reconciliation runs on a bounded cadence while the agent is active. Separate per-provider and per-stage overrides beyond source and mailbox settings remain open.
