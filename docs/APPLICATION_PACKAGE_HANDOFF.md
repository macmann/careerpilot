# Application package handoff

The private `GET /api/v1/application-packages/{id}/handoff` endpoint returns a ready package ID, candidate and workspace, vacancy and source destinations, current JD and qualified assessment IDs, both current mandatory gate results, document version IDs, approvals, and exact file download URLs, formats and SHA-256 hashes. The endpoint rechecks all current inputs and the stored bytes. It returns HTTP 409 for stale, blocked or unapproved packages.

Phase 06 must independently secure explicit submission authorization and preserve the exact artifacts used. A handoff is a read operation and makes no application or third-party transmission.

## Phase 06 consumer

Application planning now consumes this handoff. The last submission check revalidates the manifest against current qualification, approval, destination, screening and document integrity before permitting the selected method.
