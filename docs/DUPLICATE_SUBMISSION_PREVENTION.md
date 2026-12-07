# Duplicate submission prevention

Partial PostgreSQL unique indexes prevent more than one live execution per candidate and canonical vacancy or normalized destination. Candidate-scoped transaction locks serialize approval and submission. Historical applied markers are authoritative. Duplicate vacancy consolidation is blocked when either vacancy has a pending application that needs resolution.

The controlled portal uses the application execution ID as its idempotency key and rejects payload changes on reuse. Uncertain attempts remain reserved. A candidate can release a manual handoff only by affirming that no application was sent.
