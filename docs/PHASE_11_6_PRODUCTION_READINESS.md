# Phase 11.6 production readiness

Phase 11.6 starts at GitHub `main` revision `65d27e1`, which has the same Git tree as Phase 11.5 commit `7394b3b`. This phase adds no database migration or mandatory configuration variable. Schema head remains `0020_qa_peer_workspace`.

## Certification attachment defect

The previous parser accepted “certificate” but missed “certification,” and treated a general qualification requirement as a document request. It also collapsed separate certifications into one requirement. Attachment recognition now requires submission or evidence wording, preserves explicit mandatory and optional phrasing, and distinguishes named certifications. A candidate-owned ITIL attachment cannot satisfy a PRINCE2 or PMP request. Named matching uses the document category, title and original filename. It does not create verified facts or grant qualification. The existing candidate verification and manifest approval rules continue to apply. Fixed wording previously missed can cause an older package to require an additional attachment before handoff.

The regression covers English and German wording for certification, degrees, language certificates and employment references. The end-to-end isolated test qualifies a synthetic vacancy, recognizes the mandatory Scrum certification attachment, requires the matching document, checks the exact ZIP bytes and reaches manual handoff only after approval. Natural-language recognition remains rule-based. A candidate can inspect requirements and manually select relevant supporting files for wording the parser does not recognize.

## Release acceptance across environments

| Gate | Appropriate evidence | Acceptance |
| --- | --- | --- |
| Migration, PostgreSQL, Redis and services | Fresh and upgrade rehearsal. Coolify startup and volume checks | Local evidence cannot establish target-host readiness. Require migrate exit 0 and healthy target services. |
| Playwright, runtime diagnostics and QA reports | Isolated native browser, QA reports and target image smoke | Require the built QA image to launch Chromium on the target, with revision and authenticated report access. |
| Authentication, platform authority and tenant isolation | Controlled privilege, session and two-candidate tests. Synthetic target checks | Any confirmed unauthorized cross-candidate data access blocks release. |
| Shared AI and candidate services | Controlled routing, budgets, data attribution and vault tests. Bounded live test | Live connection, usage accounting and cost controls remain pending until an administrator authorizes them. |
| Documents, fact verification and application package | Controlled extraction and OCR, evidence verification, required attachments and exact manual handoff. Target image fixtures | Require target OCR smoke and candidate review. Automated employer submissions remain disabled. |
| Discovery, assessment and mandatory eligibility | Controlled provider and decision tests. Separate authorized provider sample | Require independent language failure to block a professionally qualified synthetic vacancy. |
| Worker, scheduler and controlled browser | Isolated dispatch and recovery, private browser fixture overlay or native equivalent, target service heartbeats | Require target heartbeat and manual handoff. Controlled submission is only an isolated fixture capability. |
| Gmail, Telegram and authorized feeds | Controlled OAuth and delivery settings. Separate live credentials and authorized recipients | Keep each integration pending independently. Enable only the integrations actually accepted for personal use. |

### Full QA prerequisite inventory

The deployed suite plans these 15 prerequisites as BLOCKED. Evidence from a separate suite does not alter the deployed report's denominators. Match each row with its own evidence before release.

| Scenario | Blocker and isolated evidence | Production safety, resolution and release impact |
| --- | --- | --- |
| `migration` | Disposable PostgreSQL. Rehearse fresh and restore/upgrade paths | Migration runs only through authorized deploy. Required. |
| `platform-administration` | Disposable platform configuration. `test_platform.py` account creation, authority and revocation | Shared configuration and admin mutations are unsafe in deployed QA. Required. |
| `account-security` | Disposable sessions. `test_foundation.py` temporary password, expiry, logout and rate limits | Keep deliberate lockout and manipulated expiry tests out of production. Required. |
| `shared-ai` | Controlled routing and spend limits in platform, assessment and library tests | Routine QA cannot spend real budget. Validate real connection separately with approval. Required for live AI. |
| `ocr` | Poppler and Tesseract English/German test data, `test_library.py` | Synthetic target OCR is safe in a bounded window. Required on the release image. |
| `fact-verification` | Controlled AI response and private candidate document fixtures, `test_library.py` | Target review can use synthetic content. External calls require consent and a cost cap. Required. |
| `assessment` | Controlled provider and synthetic vacancies, `test_assessment.py` | Controlled rules belong in the disposable stack. Separate live sample only if authorized. Required. |
| `language-gate` | Independent professional and language decisions in `test_assessment.py` | Keep deterministic boundary tests isolated. A positive score cannot override a mandatory language failure. Required. |
| `applications` | `test_library.py`, `test_documents.py` and `test_applications.py` cover generation, exact ZIP, approvals and handoff | Target can end at manual handoff with synthetic data. Required. |
| `oauth` | Controlled OAuth state, replay and distinct users in platform, integration and recruitment tests | Authorized synthetic mailboxes only for live consent, refresh and disconnect. Required if Gmail is enabled. |
| `notifications` | Controlled pairing, candidate isolation, retry/deduplication and QA completion tests | Use authorized recipient chats for live testing. Required if Telegram is enabled. |
| `operations` | Disposable Redis/PostgreSQL and worker probes. Foundation and application regressions test scheduler/queue recovery | Avoid killing production workers to simulate interruption. Check production heartbeats. Required. |
| `browser-execution` | Phase 11.5 recovered 7 agent scenarios, 2 private API/Playwright cases, 2 adaptive cases and 4 graphical sign-in or takeover cases | Requires separate fixture project, private Chromium, Xvfb and x11vnc. No production job submissions. No live employer validation in scope. |
| `reporting` | `test_qa.py` covers ownership, retention, replay, cancellation and completion intent | Public access to reports is prohibited. Repeat synthetic authorized report download on target. Required. |
| `integrations` | Authorized accounts, scopes, quotas and recipients for each actual external service | Run separately under the gates below. Controlled responses are not live evidence. Pending by integration. |

## Existing Coolify resource and backup

1. Confirm this resource uses the self-contained `docker-compose.coolify.yml` file and record its current successful commit, migration head and volume names. For an existing external-database deployment, keep using its existing Compose file and external database. Switching to self-contained Compose is a separate data migration.
2. Schedule a short maintenance window. Pause candidate schedules, drain queued work, and let active QA finish or cancel it. Keep the existing Compose resource and volume identities.
3. Identify the running self-contained project on the VPS. Pick the exact project hosting the existing JobRovo frontend and use the same shell for the commands below.

```bash
docker ps --filter label=com.docker.compose.service=frontend \
  --format '{{.ID}} {{.Names}} {{.Label "com.docker.compose.project"}}'
export JOBROVO_PROJECT='<verified Compose project label>'
cid() {
  docker ps -aq --filter "label=com.docker.compose.project=$JOBROVO_PROJECT" \
    --filter "label=com.docker.compose.service=$1" --filter status=running
}

```

Record one container ID per service before stopping it. For the one-shot migrate container, use the listing below to select the run for the deployed revision.

4. In a protected backup directory, capture the coordinated database and volumes. The alternative to a host shell is the resource's authorized maintenance and backup facility with the same consistency guarantee.

```bash
set -euo pipefail
umask 077
backup_dir=$(mktemp -d)
db=$(cid postgres)
backend=$(cid backend)
worker=$(cid worker)
scheduler=$(cid scheduler)
qa=$(cid qa-runner)
frontend=$(cid frontend)
for container in "$db" "$backend" "$worker" "$scheduler" "$qa" "$frontend"; do
  test -n "$container"
  docker inspect --format '{{.Id}} {{.Image}} {{range .Mounts}}{{.Name}}:{{.Destination}} {{end}}' "$container"
done
docker stop "$frontend" "$qa" "$scheduler" "$worker" "$backend"
docker exec "$db" sh -ec 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$backup_dir/database.dump"
docker cp "$backend:/app/storage/." - > "$backup_dir/files.tar"
docker cp "$qa:/app/qa-artifacts/." - > "$backup_dir/qa-artifacts.tar"
(cd "$backup_dir" && sha256sum database.dump files.tar qa-artifacts.tar > SHA256SUMS)
docker exec -i "$db" pg_restore --list < "$backup_dir/database.dump" > "$backup_dir/database-contents.txt"
docker start "$backend" "$worker" "$scheduler" "$qa" "$frontend"
```

If a backup step fails, keep the old revision and explicitly restart its stopped services after resolving the backup issue. Store archives encrypted off host. Keep the original `ENCRYPTION_KEY` and the session secret separately in protected storage. Record the volume identities, backup time, schema and source revision. Redis is a queue and cache, so drain work first and reconcile any uncertain jobs before re-enabling schedules. Keep its existing volume through deployment. An on-host snapshot that includes Redis should follow the host's coordinated snapshot procedure.

5. Restore only to a new isolated PostgreSQL instance and new private volumes. Compare archive checksums, use PostgreSQL 17 tools, keep all workers, schedules and external integrations disabled, and mount the restored storage at `/app/storage`. Set the original encryption key only in the isolated authorized restore. When the restore database is running with its own empty `careerpilot` database, and isolated storage volumes are available, use:

```bash
(cd "$backup_dir" && sha256sum -c SHA256SUMS)
docker exec -i "$restore_db" sh -ec 'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error --no-owner' < "$backup_dir/database.dump"
docker run --rm -i --network none --mount "type=volume,source=$restore_files,target=/app/storage" \
  --entrypoint tar "$restore_backend_image" --no-same-owner -xf - -C /app/storage < "$backup_dir/files.tar"
docker run --rm -i --network none --mount "type=volume,source=$restore_qa,target=/app/qa-artifacts" \
  --entrypoint tar "$restore_qa_image" --no-same-owner -xf - -C /app/qa-artifacts < "$backup_dir/qa-artifacts.tar"
```

Use dedicated restore volume names and the restored backend/QA image defaults to initialize mount ownership for UID 10001. Check archive paths and a representative original document checksum, candidate workspace ownership, platform administrator access, vault decryption with the preserved key, application records and QA history. Apply migration `0020_qa_peer_workspace` in the rehearsal if restoring an older supported baseline. Freeze writers and obtain approval before any production cutover. Downgrading across 0020 drops the QA peer workspace link. For Phase 11.6 → 11.5 the schema is unchanged, so redeploy the previous app revision when appropriate. For an older schema restore, use a matching database and files plus a plan to reconcile later writes.

## Build, deploy and verify

- Select `phase-11-6` once the release branch is published, or the approved merge revision on `main`. Set `DEPLOYED_REVISION` to that exact SHA if Coolify does not inject `SOURCE_COMMIT`. Deploy frontend, backend, worker, scheduler, migrate and QA from the same commit.
- Preserve `APP_BASE_URL=https://jobrovo.online`, `APP_SECRET_KEY`, `ENCRYPTION_KEY`, database and Redis credentials, and all persistent volume mappings. Bootstrap credentials are for an empty deployment. Shared provider credentials are configured in the app. No new required or optional variables were introduced here. Existing settings are documented in [.env.coolify.example](../.env.coolify.example).
- Set `QA_ENABLED=true` to accept deployed QA runs. Keep worker concurrency at one and retain existing QA memory/CPU caps for the 4-vCPU, 8-GB host. Schedule document/OCR and QA separately during initial measurements.
- Build the backend, frontend and QA targets. Coolify starts PostgreSQL and Redis, runs migrate after both are healthy, then starts the backend and dependent frontend, worker and QA services. The scheduler waits for the worker. Map only frontend port 3000 through the Coolify HTTPS proxy. Leave PostgreSQL, Redis, worker and QA unexposed. Keep `APPLICATION_FIXTURE_ENABLED=false`.
- Verify status after deployment. Use the same Docker project label helper and record safe outputs without inspecting complete environment variables.

```bash
docker ps -a --filter "label=com.docker.compose.project=$JOBROVO_PROJECT" --format '{{.Label "com.docker.compose.service"}} {{.ID}} {{.Status}}'
docker ps -a --filter "label=com.docker.compose.project=$JOBROVO_PROJECT" --filter label=com.docker.compose.service=migrate --format '{{.ID}} {{.CreatedAt}} {{.Status}}'
docker logs --tail 80 "$(cid backend)"
docker logs --tail 80 "$(cid worker)"
docker logs --tail 80 "$(cid scheduler)"
docker logs --tail 80 "$(cid qa-runner)"
docker inspect --format '{{.Config.User}} {{json .HostConfig.CapDrop}} {{json .HostConfig.SecurityOpt}} {{.HostConfig.Memory}} {{.HostConfig.NanoCpus}} {{json .NetworkSettings.Ports}}' "$(cid qa-runner)"
docker exec "$(cid qa-runner)" sh -ec 'id; chromium --version; ldd /app/qa-python/playwright/driver/node; python -m playwright --version; python -m app.qa_runtime'
docker exec "$(cid backend)" sh -ec 'id; cat /app/.build-revision; alembic current; pdftoppm -v; tesseract --list-langs; python -c "import pypdf, docx, PIL, reportlab"'
docker exec "$(cid frontend)" sh -ec 'id; node -e "fetch(\"http://backend:8000/api/v1/health/ready\").then(r=>{if(!r.ok)process.exit(1)})"'
curl --fail --show-error https://jobrovo.online/health
curl --fail --show-error https://jobrovo.online/api/v1/health/ready
```

Check the actual migrate log and exit status using the ID from the migrate listing. Verify that QA's `ldd` output has no unresolved shared library and shows `libatomic.so.1`, that OCR lists `eng` and `deu`, and that the QA runner retains `cap_drop: ALL` and `no-new-privileges`. For an isolated build rehearsal with the required environment, run `docker compose -f docker-compose.coolify.yml build backend frontend qa-runner` then start a separate project with private synthetic volumes. Roll back to the last approved revision on migration failure, loss of candidate isolation, unavailable critical services or unusable QA readiness. Preserve evidence and keep queued submission work paused while resolving an uncertain outcome.

## Platform and candidate setup

1. Under **Administration → AI configuration**, configure the shared OpenAI or supported compatible provider, the approved endpoint and key, default model, fallback and task routes. Verify model availability, then set pricing and global budgets in **Usage and costs**. Give the two synthetic candidates separate usage allowances in **Users**. Candidate onboarding uses the shared service without a candidate key.
2. In **Discovery providers**, select a supported, authorized source and set request limits. Public employer feeds need the correct board or site identifier and confirmation of authorization. In **OAuth applications**, add the centrally shared Google web client. Configure the shared bot in **Notification infrastructure** and review **Platform policies** before enabling automation.
3. Create two candidate accounts in **Users**, share their temporary passwords privately, and have each change the password at first login. Complete onboarding, verify that provider credentials are absent from candidate settings, and upload synthetic master CVs and supporting documents in **Candidate Profile → Documents**. Use contrasting city settings and separate inbox and notification preferences.
4. Sign in as each candidate to validate independent ownership across profile, jobs, document previews and downloads, assessment, package approval, application history and usage. Use only synthetic records for foreign-ID denial checks. Browser infrastructure and persisted browser profiles are currently validated in the private fixture suite. Candidate workspace creation, authorization and shared-provider inheritance have controlled coverage. The real target remains pending.

## Authorized live integration checklist

Before any provider test, record the allowed account, operation, region or recipients, consent, request/cost limit and stop condition. Use synthetic content and enable one integration at a time. Never include API keys, OAuth tokens, email messages or chat identifiers in collected reports. Controlled fixtures exercised application behavior. The following provider checks require separate authorization.

| Integration | Exact test sequence | Status |
| --- | --- | --- |
| Shared AI | Test provider connection and model list. Set a priced model and explicit caps before inference. As candidate A, consent to synthetic master CV and supporting-document extraction, review proposed facts, interpret a preference, run JD extraction and professional scoring, then generate a tailored CV and cover letter. Repeat one bounded operation as candidate B. Verify task routes, candidate attribution and one approved budget denial without sending a paid request after the cap. Record provider-reported input/output tokens, estimated per-run cost and any fallback or retry as separate fields. | Pending authorized account and cost ceiling. No live token consumption or provider-estimated charges recorded. |
| Gmail | Enable Gmail API in Google Cloud, add the authorized test accounts to the project's consent screen where required, and register exactly `https://jobrovo.online/api/v1/integrations/gmail/callback` for the shared web OAuth client. As each synthetic candidate, use **Integrations → Email → Connect Gmail**, confirm the intended account and `gmail.readonly` scope, then sync independent job-alert and recruitment filters against test messages already present in the authorized mailboxes. Confirm independent labels/cursors, token refresh, expired-consent reauthorization, and disconnect/revocation. Check encrypted storage on an authorized isolated restore without reading token plaintext into a report. | Pending two authorized test mailboxes, provider configuration, consent and Google policy requirements. No email was sent or read. |
| Telegram | Configure one authorized shared test bot. Pair two approved test chats from independent candidate workspaces. Record separate preferences and a quiet-hours window. Trigger one allowed test recruitment event or summary, check exact recipient and duplication behavior, then opt in to one platform QA completion. Exercise uncertain failure/recovery with controlled transport. Check candidate API responses for absence of the bot token. | Pending approved bot and recipients. No live messages were sent. |
| Discovery APIs and employer feeds | For each enabled provider, verify permission and market coverage, then use a single bounded manual search for candidate A and candidate B with distinct title and geography. Compare returned source IDs, employer, title, geography, URL and full/partial JD, limits, cost and independent histories. Rerun one query to check duplicates. For a public feed, authorize the board and use its documented listing endpoint. | Pending configured credentials/board authorization. No remote discovery validation completed. |

For a public-board or commercial provider, record the following starting capabilities before comparing actual results. Exact quotas, market availability and costs depend on the authorized plan, endpoint and board.

| Provider | Documented JobRovo route | Live connection, quota and cost |
| --- | --- | --- |
| Adzuna | API credential, country-specific endpoint and search | Pending, obtain current account limits and per-request pricing. |
| Jooble | API credential and geography-dependent search | Pending, verify authorized region and quota. |
| Arbeitnow | Public feed with available vacancy fields and full or partial description | Pending, verify allowed retrieval and actual fields. |
| Greenhouse and Lever | Authorized public employer boards, with Lever global/EU region as applicable | Pending per board. Feed access grants no application-submission authorization. |
| Personio | Employer-provided authorized public feed where enabled | Pending per employer and tenant. |
| LinkedIn, Indeed and Stepstone | Candidate-provided link/description or authorized native job alerts | Public scraping and ordinary OAuth application submission are outside supported automated access. |
| Remote MCP | Explicitly authorized HTTPS connector limited to its mapped discovery tools | Pending per connector, verify bounded results and actual quota/cost. |

For each checked provider, retain a sanitized receipt with date, region, account alias, HTTP or connection outcome, observed fields, duplicate behavior, request count, any explicit provider price and current limitation. See the [source capability matrix](SOURCE_CAPABILITY_MATRIX.md).

## Candidate acceptance and operations

- Complete workflow with candidate A while candidate B verifies isolation. Save regional preferences. Upload a digital PDF, DOCX, scanned English and German PDF, PNG, JPEG and multi-page sample. Include a duplicate and malformed file. Check local extraction first. Image-only DOCX needs conversion for OCR. Exercise a small multi-file upload in sequence and record per-file timing and status.
- After authorized shared AI extraction, review each proposed fact and evidence link. Connect the authorized Gmail test mailbox and configure notifications. Import or discover a synthetic vacancy, verify professional scoring and a mandatory language failure, then run a second eligible vacancy through generation and application review. Include a mandatory certification attachment, verify the expected original in the ZIP and use manual handoff only. Check usage and analytics for both candidates. Repeat key checks after refresh, logout/login and an approved service restart.
- Open **Administration → Debug → QA Automation**. Run Smoke QA, Full QA, the authentication/security and multi-user presets, then Document Processing. Check deployed revision, timings, private evidence and executed/planned result counts. Re-run a failed scenario if there is one. Run controlled integrations and browser tests in the isolated environment. Full QA is expected to report blocked prerequisites for those checks on the live stack.
- On the VPS capture `docker stats --no-stream` for the identified containers before and during controlled QA and OCR, `df -h` and `docker system df` before and after the run. From the Redis container use `redis-cli LLEN celery` and `redis-cli LLEN application_execution` with its existing environment. Observe Python worker RSS and Chromium processes during one representative workload, and compare private artifact sizes and free disk after the run. Report timing, peak sampled RSS and CPU separately. The one-worker and one-QA-browser configuration is the current personal-use baseline. Commercial capacity is unmeasured.

## Administrator sign-off

- [ ] Approve the exact release revision and maintenance window. Back up, verify and rehearse restore into private resources.
- [ ] Build all three images and verify migration, private networking, volumes, OCR languages, Chromium, and backend/worker/scheduler/QA health on the Coolify host.
- [ ] Run deployed QA with synthetic accounts. Review prerequisite coverage from isolated tests and investigate any authentication or isolation failure before enabling integrations.
- [ ] Authorize only the desired provider accounts, costs and recipients. Test each enabled integration, then validate the candidate workflow through approved manual handoff.
- [ ] Record measurements, remaining blockers, rollback revision and safe restart/reconciliation notes.

## Observed validation and blockers

- Backend regression reported 136 passed and 15 private-fixture skips. The certification regression passed with its expected-failure marker removed. The skipped cases ran in the separate private suite below.
- The fresh PostgreSQL 17 migration reached `0020_qa_peer_workspace` and passed Alembic's schema check. For the upgrade rehearsal, the Phase 11.4 code seeded controlled records at revision 0019. PostgreSQL dump/restore into a second database, file archive/extraction into separate storage, upgrade to 0020 and schema check succeeded. Byte comparisons verified private files and row fingerprints verified platform administrators, memberships, candidate profiles, shared settings, integration credentials, documents, application executions and QA history. This was an isolated rehearsal with synthetic data.
- The private native fixture run passed all 15 private cases. It used temporary loopback endpoints, Xvfb/x11vnc and controlled provider responses. It covered scheduler/agent decisions, deterministic and adaptive browser execution, graphical sign-in and takeover. No external employer was involved.
- The native Next.js production build, frontend lint and TypeScript check passed. All 13 workspace Playwright tests passed on a disposable HTTPS deployment. Full QA on that stack reported 17 PASS and 15 BLOCKED out of 32 planned, for 53.1% execution coverage. Playwright driver and Chromium startup, worker and scheduler heartbeats and synthetic ownership checks passed there.
- Base production, Coolify, standalone and private-overlay Compose rendering passed. Rendered Coolify checks confirmed the service topology, health checks, private data network, fixtures disabled, named volumes, resource settings and migration dependencies.
- **DEP-116-01 — production images unverified.** Docker 29.9.2 was reachable. Backend failed preparing its base layer, frontend failed registering the Node base layer, and QA failed preparing its Python/dependency layer. Each attempt returned “no space left on device.” Image build completion, runtime UID/capability enforcement, private in-container connectivity, PostgreSQL/Redis persistence across container recreation, image OCR language data, Chromium driver linking and container startup/health remain pending. Repeat the runbook on a host with sufficient build storage. Existing containers and volumes were preserved.
- **DEP-116-02 — public origin unverified.** The workspace proxy rejected CONNECT with HTTP 403 before reaching `jobrovo.online`. The real application, migration, production candidate acceptance, live providers and VPS measurements remain pending. Use the authorized host and test accounts in the checklist. The blocked proxy request is no evidence about the application's status.
- **APP-116-01 — closed.** Mandatory explicit “Scrum certification” requests previously returned no attachment recommendation. The corrected parser recognizes the requested documentary evidence, and the original strict regression now expects and tests a normal pass. Candidate verification still controls which claims count as established.

Local measurements used one-page synthetic inputs and Tesseract 5.5.0. CPU is child-process CPU time and RSS is peak child-process memory. This excludes the API, worker and Chromium baselines and was measured while other local checks were running.

| Workload | Wall time | Child CPU | Peak child RSS |
| --- | ---: | ---: | ---: |
| Digital PDF | 0.361 s | 0.213 s | 35.6 MiB |
| English scanned PDF | 1.450 s | 0.662 s | 40.7 MiB |
| German scanned PDF | 0.839 s | 0.453 s | 41.2 MiB |

The 17 disposable HTTPS QA scenarios accumulated 29.0 seconds of scenario time. The Python runner peaked at 142,892 KiB RSS, excluding Chromium. Production memory, CPU, queues, disk growth and provider costs remain unmeasured.
