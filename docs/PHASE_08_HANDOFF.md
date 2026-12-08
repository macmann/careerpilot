# Phase 08 handoff

The candidate-owned application event history includes the application identifier, vacancy identifier, event identifier, event type, time and structured detail. Read recent application events through `GET /api/v1/agent/events` and the current application and document exception list through `GET /api/v1/agent/action-required`. The stage ledger and existing execution records retain durable application, document and assessment references. Lifecycle controls write to the existing audit log.

A future notification consumer can deduplicate by event identifier and resolve the current owner and exact authorization context before offering an action. Cross-domain notification cursoring, delivery, Gmail outcome classification and Telegram integration remain Phase 08 work.
