# JobRovo production deployment

For a single Coolify application with bundled PostgreSQL and Redis, use the [self-contained deployment instructions](DEPLOYMENT_COOLIFY.md#self-contained-deployment). The steps below cover the external-service deployment.

Use the repository root as the base directory and `/docker-compose.yml` as the Coolify Compose location. The base file builds frontend and backend images from the selected revision. Worker, scheduler and migration reuse the backend image. Use the same build revision for every service.

1. Choose an approved immutable source revision. Record the previous revision, image IDs and current migration head.
2. Provision PostgreSQL 17 and Redis 7 on a private network accessible to backend, worker, scheduler and migration. Use the existing service when upgrading. Use a dedicated Redis instance and keep the existing database and file volume names.
3. Configure the [environment](PRODUCTION_ENVIRONMENT_REFERENCE.md) in Coolify. Keep the scope of the initial administrator password limited to the first bootstrap. Follow the [backup steps](BACKUP_AND_RESTORE.md) before upgrading an existing deployment.
4. Attach the HTTPS domain `jobrovo.online` to **frontend**, target port **3000**. Set `APP_BASE_URL=https://jobrovo.online`. Verify DNS and certificate ownership through the authorized DNS and Coolify accounts. Enable HTTP redirection to HTTPS at the edge.
5. Deploy one backend, worker and scheduler. Verify that migration exited successfully before assessing backend readiness. Keep the standalone and application fixture overlays off this production deployment.
6. Run the [production smoke tests](PRODUCTION_SMOKE_TESTS.md). Change the initial administrator password and then remove its bootstrap variables during the next planned configuration update.
7. Enable the [authorized integrations](INTEGRATION_SETUP_GUIDE.md) one at a time after a controlled pilot. Record each result in the [acceptance report](PRODUCTION_ACCEPTANCE_REPORT.md).

Use the [rollback procedure](PRODUCTION_ROLLBACK.md) for a failed release. A separate disposable fixture project is required to exercise noVNC.
