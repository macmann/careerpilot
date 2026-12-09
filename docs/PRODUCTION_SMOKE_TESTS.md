# Production smoke tests

Before deploy, run `python3 scripts/check-production-compose.py` with the production environment exported privately. The script checks the rendered base Compose file without printing environment values.

After deploy, run these from an authorized terminal using the deployed Compose project configuration.

```sh
docker compose ps -a
docker compose exec -T backend alembic current
curl --fail --silent --show-error https://jobrovo.online/health
curl --fail --silent --show-error https://jobrovo.online/api/v1/health/ready
```

Expect migration exit code zero, Alembic head `0017_qa_runtime_diagnostics`, health `ok` and readiness `ready`. Confirm that an unauthenticated profile request returns 401. Check that the session cookie is Secure, HttpOnly and SameSite=Strict after sign-in. From Administration run a diagnostic, then wait for a scheduled diagnostic. Upload and download a disposable PDF and repeat the download after a controlled backend and worker restart. Verify the fixture service is absent from the production project.

On a separate authorized HTTPS fixture instance only, test observation, input denial, controller takeover, profile reopen, ticket reuse denial and logout revocation. Record the hostname, deployed revision and observed WebSocket result. Keep live provider credentials and production volumes out of that instance.
