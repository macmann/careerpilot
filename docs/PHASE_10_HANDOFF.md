# Phase 10 handoff

Deploy JobRovo on `https://jobrovo.online` only after confirming domain ownership and edge configuration. Apply migrations `0014_browser_profile_reuse` and `0015_employer_feed_schedule` with the existing migration service. Verify readiness, a private document download, browser constraints and a coordinated restore before enabling any real provider.

The Git repository name, PostgreSQL and Redis identifiers, existing storage paths and volumes, OAuth records, fixture host and internal cache identifiers retain their original CareerPilot names. Existing deployments may set a custom `APP_NAME`. Update that configured display name to JobRovo if appropriate.

See [remaining MVP gaps](REMAINING_MVP_GAPS.md) and [production builds](PRODUCTION_BUILD_VALIDATION.md).

Use the [Coolify deployment procedure](DEPLOYMENT_COOLIFY.md) for variable names, service routing and smoke checks. Keep PostgreSQL, Redis and the private file volume persistent. Mount the browser profile volume only on the private browser service when using the controlled overlay. HTTPS routing must forward authenticated WebSocket upgrades through the frontend. Phase 09 introduces no mandatory provider-specific environment variables.

Before cutover, quiesce application starts, preserve the current image revisions, and capture consistent PostgreSQL and private-volume backups. Run the migrations, then verify HTTPS sign-in, a private document round trip, worker and scheduler readiness, and bounded controlled browser access on a separate fixture instance. For rollback, pause the queue and preserve pending and uncertain attempts, then redeploy the previous images against compatible data. If schema or storage rollback is needed, restore the coordinated backups into a separate instance and reconcile submissions made after the backup before restarting work.

Configure provider credentials through the candidate or admin settings. Follow the [live integration checklist](LIVE_INTEGRATION_READINESS.md) before enabling schedules or accepting newly authorized routes. The two-hour workload and clean image builds remain release prerequisites.
