# Architecture
Next.js serves the interface and forwards same-origin API requests to FastAPI. PostgreSQL owns accounts, workspaces, profile data, schedules, audit history and execution state. Redis handles throttling, heartbeats and the Celery broker. The worker and Beat share the backend image. A separate migration job serializes schema upgrades before any backend process starts.

Future integrations belong behind domain services and task entry points. Keep professional and language assessments independent, deduplicate before inference, and require verified candidate facts and authorization before any future submission. Workspace membership is the ownership boundary. Commercial onboarding, billing and tenant selection are deferred.
