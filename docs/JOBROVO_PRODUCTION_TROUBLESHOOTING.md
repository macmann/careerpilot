# JobRovo production troubleshooting

## Find an operation in Coolify

Open the JobRovo resource, then **Logs** for the relevant Compose service. `backend` handles requests and dispatch. `worker` reads CVs, calls AI providers, resolves vacancies, scores assessments and prepares documents. `scheduler` publishes periodic work. The queue dispatcher runs on the worker, so a structured record with service `scheduler` may appear in the worker log. `frontend` serves the workspace and proxies API requests.

Copy the **Support reference** from the CV failure, then match it to `correlation_id`. The queue event, provider attempts and terminal outcome carry the same reference for that run. Each manual retry has its own reference. Platform administration → Processing failures shows up to 100 failed runs, with operation and category filters and a copyable report.

From the VPS, within the project’s Compose context, use:

```bash
docker compose ps backend worker scheduler
docker compose logs --since 15m --tail 500 backend worker scheduler
docker compose logs --since 30m --tail 2000 backend worker scheduler | rg -F '<support-reference>'
```

Outside the project directory, find the actual Coolify container names with `docker ps --format 'table {{.Names}}\t{{.Status}}'`, then use `docker logs --since 15m --tail 300 <container-name>`. Coolify appends deployment-specific suffixes to names. Check the backend health endpoint and the **Operations** panel for the current worker and scheduler heartbeat before retrying. Avoid printing container environments or copying whole unreviewed logs into a support thread.

Compose defaults to `LOG_LEVEL=INFO`. Static event names and allowlisted metadata are encoded as JSON. Change the environment setting and recreate the affected containers through Coolify to change verbosity. INFO includes request timing and processed-stage records. Provider payloads, response bodies, extracted text and credentials should stay out of support material.

## Identify the blocking stage

| Observation | Action |
|---|---|
| Queued, with no `cv.parse.started` | Check worker heartbeat, Redis health and the scheduler. Once the service is back, queued work can be republished. |
| Reading state or `extraction` / `empty` | Check file type and the standard local extraction limits. Scan-only pages depend on local OCR and its configured budget. |
| `connection_timeout` | Look at worker connectivity to the configured provider and DNS health. The category covers connection setup, including TLS. DNS failures may surface as general transport errors. |
| `response_timeout` or `read_timeout` | Compare the effective request limit and elapsed time. The former occurred while waiting for response headers, the latter during the bounded body read. A timeout may already have incurred charges. |
| `deadline` | Resume the saved CV. Already validated sections can be reused with the same input and compatible settings. |
| `interrupted` or missing terminal event | Check for OOM, worker restart or a broker failure. The scheduler marks stale running work failed after the watchdog window. Retry after the worker is healthy. |
| `access`, `model_unavailable`, `unsupported_parameters`, `billing` | Check the selected model and project access, connection, supported parameters and provider billing. Change the CV model explicitly if needed. |
| `rate_limit` or `budget` | Check AI usage, administrator pricing, daily request and token limits. Wait for the rate-limit window or adjust an authorized allowance. A failed request may have unknown cost. |
| `structured`, `evidence` or partial review | Check the supported model and completion limit, then retry or review the saved facts and document. Check evidence before confirming employment dates, language levels or work eligibility. |

For shared routing, open **Platform administration → AI configuration → Per-task model routing** and inspect the `cv-parsing` route. The configured request limit supports 5–90 seconds. Candidates with a personal OpenAI project can choose a model under **Settings → CV analysis**. The default request ceiling is 75 seconds, subject to the 165-second CV task deadline. The connect ceiling is eight seconds, bounded by the request budget. Celery still applies the existing 185-second soft and 195-second hard candidate-processing limits. `TASK_TIMEOUT_SECONDS` controls the default for other tasks. It does not configure this override.

Use **Retry CV analysis** on the saved file after checking the relevant issue. A retry already in flight can finish its current provider request after cancellation, which may be billed. Stopping analysis prevents further requests and prevents late suggestions from being saved. Preserve the reference, timestamp, category, duration, attempt, model, stage and reviewed log lines when escalating. Share those only with authorized support.
