# Vacancy deduplication

The canonical vacancy and each source listing have separate identifiers. All Phase 3 data is private to the candidate through the existing profile and workspace membership. A PostgreSQL candidate row lock serializes ingestion, association, manual review and version creation.

1. Match the same platform and external identifier, or the same normalized source URL. ATS IDs include the board scope when available.
2. Match an employer-scoped requisition with compatible ATS and board references.
3. Match a job-specific application URL. Canonicalization removes known tracking fields and keeps identity-bearing query values and fragments.
4. Send similar title and location evidence at the same employer to potential duplicate review. Separate explicit requisitions block automatic consolidation.

Repeated sightings update the source without creating another vacancy. A changed JD creates a revision. The selected description stays stable across equivalent or secondary copies. The candidate can select a correction by saving edited vacancy details.

A confirmed merge reassigns listing links, retains canonical and historical records, and carries the stronger applied or manual exclusion state forward. Separation keeps the source listing and conservative protection when the combined record had application history. Rejected suggestions retain their decision and are not recreated for the same pair.
