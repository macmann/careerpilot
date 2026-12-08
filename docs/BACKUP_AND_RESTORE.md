# Backup and restore

Pause writers at a coordinated point and back up PostgreSQL with `pg_dump -Fc`. Capture private files and browser profiles at the same consistency point. Keep the encryption key separately in protected storage and record the application revision and migration head. Restore into an isolated PostgreSQL database using `pg_restore --exit-on-error`. Restore private files with their permissions and check a known document checksum, then test access using a disposable account.

The local rehearsal uses an empty copy of the migrated schema and a synthetic database row and private file. A target-host rehearsal must also check encrypted credentials, real storage ownership, browser profile recovery and cutover time.

The synthetic rehearsal restored the new schema and recovered the expected database sentinel and byte-identical private test file. It used temporary databases and files.
