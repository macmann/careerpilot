# Backup and restore

Pause writers at a coordinated point and back up PostgreSQL with `pg_dump -Fc`. Capture private files and browser profiles at the same consistency point. Keep the encryption key separately in protected storage and record the application revision and migration head. Restore into an isolated PostgreSQL database using `pg_restore --exit-on-error`. Restore private files with their permissions and check a known document checksum, then test access using a disposable account.

The local rehearsal uses an empty copy of the migrated schema and a synthetic database row and private file. A target-host rehearsal must also check encrypted credentials, real storage ownership, browser profile recovery and cutover time.

The synthetic rehearsal restored the new schema and recovered the expected database sentinel and byte-identical private test file. It used temporary databases and files.

## Coordinated production backup

Use a protected directory and PostgreSQL client credentials configured through a permission-restricted libpq service file. Use the same Compose project and environment as the deployment. Pause the candidate agent and scheduled work, drain active tasks or preserve their uncertain state, and stop application writers for the consistency window.

```sh
umask 077
backup_dir=$(mktemp -d)
docker compose stop scheduler worker backend
pg_dump --dbname=service=jobrovo_source --format=custom --file="$backup_dir/database.dump"
docker compose run --rm --no-deps -T --entrypoint tar backend -C /app/storage -cf - . > "$backup_dir/files.tar"
(cd "$backup_dir" && sha256sum database.dump files.tar > SHA256SUMS)
docker compose up -d backend worker scheduler
```

Check each command before continuing and restart writers after the consistency window. Record the source revision, migration head, time and volume identifiers. If backing up a controlled fixture instance, stop Chromium before capturing its profile volume and keep that archive separately protected. Store the database and volume archives encrypted off host, with the original encryption key stored separately. Start with a daily backup plus an on-demand pre-release backup. Set retention and deletion according to the host owner's policy and verify that off-host copies complete.

Restore only into a new isolated database and private volume. Verify archive checksums, restore PostgreSQL with `pg_restore --exit-on-error --no-owner --dbname=service=jobrovo_restore database.dump`, then extract the file archive to the isolated volume and verify ownership for UID 10001. Set the original encryption key privately and keep the scheduler, workers and integrations disabled until validation. Compare a document downloaded through the app to its expected checksum. Check application history, vault decryption and relevant browser profile recovery. Measure elapsed restore time and data age before setting recovery objectives.
