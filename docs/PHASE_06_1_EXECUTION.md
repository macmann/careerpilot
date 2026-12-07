# Phase 06.1 durable execution and browser profiles

## Baseline and changes

Phase 06 stored manifests, approvals, irreversible attempts and receipts in PostgreSQL. Its controlled API and Playwright adapters ran inside the request that initiated submission. Its fixture browser provided ticket-protected frames and takeover. Chromium used a persistent private profile directory, but opening a fresh session created a new profile.

The submission endpoint now commits a queued execution and returns HTTP 202 for controlled submissions. Celery messages carry only the execution ID. The existing scheduler republishes queued rows from PostgreSQL when notification fails or Redis loses a message. The worker locks the candidate and execution, checks the still-current manifest and approval, checks workspace execution settings and browser review locks, and records the irreversible attempt before calling the adapter. A redelivery can run a queued execution once. Redelivery of an execution already submitting, confirmed, blocked, cancelled or uncertain has no submission effect.

An expired approval, missing owner or invalid package blocks before submission. Candidates can cancel queued and blocked executions. Failed receipt capture becomes uncertain. The scheduler records uncertainty when a worker disappears after the attempt was committed. Existing receipt reconciliation remains read-only. Manual handoff remains immediate and candidate-operated.

A stopped or expired fixture review can be reopened through Live Browser using the same profile directory. Reopening checks candidate ownership, application freshness and exclusivity. Existing access tickets are bound to the prior lease and cannot be reused. Clearing the profile makes that session ineligible for restart.

## Deployment and limits

Migration `0009_application_queue` adds a nullable queue timestamp and leaves historical records intact. Deploy the API, worker and scheduler together. Keep the existing scheduler enabled for durable outbox recovery. The bounded application task has its own broker queue and uses the existing Celery worker pool. The existing workspace execution setting prevents the worker from starting further attempts. A network request already sent may still complete or require reconciliation.

The fixture remains the only automated adapter. Production ATS access still requires verified authorization. The current review transport uses authenticated PNG frames and bounded input. Browser Use, noVNC, third-party login, provider-specific live adapters and a dedicated browser queue are still open.

## Verification

The full backend regression run passed 70 tests. The Redis-backed Celery delivery test separately verified that the HTTP response returns before the worker receives its controlled submission receipt. The seeded upgrade preserved a Phase 6 workspace at revision `0009_application_queue`.

Two isolated portal round trips verified exact API and Chromium uploads. The Chromium case reopened the same profile and verified rejection of the old browser ticket. The broker queue is `application_execution`. The workspace execution toggle is in Agent Settings.
