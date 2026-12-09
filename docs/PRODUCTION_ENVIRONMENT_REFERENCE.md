# Production environment

| Variable | Production value or purpose |
| --- | --- |
| `APP_ENV` | `production` |
| `APP_BASE_URL` | `https://jobrovo.online`, with no path or trailing slash |
| `APP_SECRET_KEY` | Persistent random session and application secret of at least 32 characters |
| `ENCRYPTION_KEY` | Persistent Fernet key. Preserve the existing key during upgrades and restores |
| `DATABASE_URL` | Private `postgresql+psycopg://` endpoint with a role that can run migrations |
| `REDIS_URL` | Private authenticated `redis://` or `rediss://` endpoint |
| `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Optional existing Celery overrides. The broker defaults to Redis and execution records are in PostgreSQL |
| `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD` | Bootstrap only. Clear after successful first login and password change |
| `APP_NAME`, `DEFAULT_TIMEZONE`, `LOG_LEVEL` | Default to JobRovo, Europe/Berlin and INFO |
| `STORAGE_ROOT` | `/app/storage` with the supplied Compose file |
| `WORKER_CONCURRENCY`, `SCHEDULER_ENABLED` | Start at `1` and `true` |
| `APPLICATION_FIXTURE_ENABLED` | `false`. Production configuration rejects fixture enablement |

Additional existing upload and task limits are in [.env.example](../.env.example). The frontend receives `BACKEND_URL=http://backend:8000` from Compose. PostgreSQL and Redis credentials, application secrets and bootstrap credentials belong in Coolify's secret configuration. Provider credentials are configured inside JobRovo.
