# Workflow quotas and budgets

Agent settings cap newly persisted vacancies, assessment reservations, document reservations, application drafts, submission reservations and concurrent pending applications. Daily agent counters use the candidate's scheduling time zone. Reservation limits count work accepted into the existing queue, including runs that subsequently fail. The profile lock serializes reservations and lifecycle transitions. Duplicate listings do not count as new vacancies.

Discovery still enforces the existing per-run source, request and listing bounds and provider-specific quotas. AI uses the existing daily and monthly budget checks and records estimated costs. External integration costs and per-application budget coordination are not aggregated into one agent budget. A separate cap on actual discoveries read and confirmed submissions remains open.
