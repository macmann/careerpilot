# Rollback

1. Pause agent scheduling and block new applications. Drain claimed tasks where safe. Record the candidate-owned execution and receipt state from application history. Identify uncertain deliveries and submissions before stopping workers.
2. Record current Compose settings, revision, image IDs, migration head and volume identifiers. Take a consistent backup as described in [backup and restore](BACKUP_AND_RESTORE.md).
3. Redeploy the previous app and Compose revision with the original project and volume bindings. Confirm compatibility with the current schema before starting writers. Phase 10 adds no migration and keeps the Phase 09 head.
4. If restoration is needed, restore database and files into an isolated replacement stack, preserve the current volumes, and reconcile confirmed or uncertain external activity since the backup before cutover.
5. Repeat smoke tests with schedules paused. Re-enable jobs only after reconciliation. Avoid deleting volumes or using `docker compose down -v`.
