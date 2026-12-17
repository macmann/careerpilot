# Phase 12.1 — Private browser infrastructure

## Scope and trust boundaries

The optional runtime opens **one approved read-only display check**. Its default page is offline. There is no general URL input, authentication interaction, takeover, application execution, upload or submission API. Autopilot stays unavailable. Discovery records, manual application destinations, model output and fixture approvals confer no navigation permission.

The Phase 06.1–06.4 service combines an authenticated test portal, a loopback allowlist, Browser Use, controlled submission, persistent profile selection and a controller state machine. Its portal header and managed Chromium policy are specific to those tests. The production image copies none of that portal or adaptive code. The existing worker and fixture overlay retain their own operation, profile and approval paths. Opening a display check produces no agent event, application, receipt or dashboard outcome. The QA runner remains independent.

The new path reuses headed Playwright Chromium, Xvfb, x11vnc, the noVNC component, Next.js same-origin upgrade handling, the authenticated actor and CSRF dependencies, scoped candidate lookup, browser preferences, hashed Redis ticket keys and the shared stream relay. There is no competing agent or AI worker. The path is:

1. Applications → Check browser availability or Settings → Advanced → Live Browser.
2. Same-origin HTTPS to FastAPI via Next.js. The backend checks the deployment gate, disabled fixture mode, existing candidate record, current workspace, user allowlist, platform browser preference and exact test policy. Platform administrators receive no implicit access to a candidate.
3. Backend to the runtime via a Unix socket on a named volume. No TCP listener, Docker socket, database, Redis, file storage, provider tokens or platform signing key in that service. The browser has no network interface except loopback. The launcher additionally denies non-Unix sockets and io_uring setup using inherited seccomp rules. X uses local IPC and VNC runs only with a connected socket pair in inetd mode.
4. Only the authenticated same-origin observation route relays binary RFB. The display is 1280 × 800. The server requires RFB 3.8, discards pointer, key and clipboard frames, bounds negotiation and rejects unknown messages. x11vnc independently enforces view-only and disables clipboard transfer. A second viewer is refused.

### Authority and lifetime

A 15-second HMAC grant covers a fresh nonce, runtime generation, operation, workspace, candidate, login session, browser session, destination and limits. Capacity grants have no candidate privileges. The socket exposes a lightweight generation probe. Replays, mismatches and old generations fail. Backend access to the channel is read-only at the mount level and still permits socket connections. Protect this volume from additional mounts. Control traffic is local and is not encrypted. Never log request bodies, grant headers, cookies or WebSocket subprotocols.

Observation requires a random 20-second Redis ticket consumed with GETDEL and bound to the current session and destination. The relay checks the original HTTPS Origin, session cookie, active account, workspace membership, candidate and policy every two seconds after connection. Logout or account disablement invalidates access. A disconnected browser can remain idle until timeout. Reconnecting requires a new ticket. No input lease exists. No session is automatically resumed on a different login.

## Policy and profiles

- With a blank host the only page is a runtime-owned display check at the reserved origin `https://review.jobrovo.invalid/`. Playwright fulfills it locally. Chromium receives an allowlisted environment and an isolated fresh context. Service workers, downloads, WebSockets, non-document requests, redirects and off-target navigation are blocked. The document CSP denies scripts, forms, frames and remote resources.
- The optional external pilot is a single **operator-owned static test document**. Keep it off until network isolation, the host and the exact document have been reviewed. The backend fetches one HTTPS GET to a pinned public IPv4 address with the approved hostname as Host and TLS SNI. It does not resolve user names, use environment proxies, follow redirects, forward credentials, propagate response headers or fetch dependencies. Noncanonical addresses, non-global and special ranges, IPv6, the app hostname and internal names are denied. DNS changes cannot redirect the connection. Only an uncompressed ASCII HTML document up to 2,048 bytes matching the pinned SHA-256 can be rendered. The runtime verifies the body again. No browser-originated request reaches the broker. The operator must exclude any public VPS, NAT, management, metadata or internal route from the pin. An IP classification alone cannot determine host routing.
- The named profile volume is locked with flock. Profile names are hashes of server-resolved workspace UUID, candidate UUID and destination. No user supplies a pathname or profile ID. The store uses a 0700 directory, 0600 files, no-follow reads, exact schema checks, atomic replacement and a 64 KiB per-profile and 32 MiB aggregate admission budget. Expired records are swept. Missing state starts fresh. Corrupt state requires deletion. The API never returns storage contents.
- Only a nonsecret local-storage continuity marker is retained. The renderer reopens the saved state using Playwright storage state in a new browser process. Cookies, passwords, third-party session storage and credential-bearing Chromium directories are deliberately excluded until persistence protections and authentication boundaries can be verified. No application encryption at rest is provided. Restrict host and Docker access, encrypt the disk and backups, exclude transient sockets, and take any profile snapshot with the runtime stopped. Never reuse the fixture volume.

### Lifecycle and API

A nonblocking volume lock and one process-wide session lock enforce one browser globally. Concurrent opens for the same login return the existing session. Other candidates receive busy. Startup launches a sandbox probe once, with an 18-second bound. Normal opens have a 20-second deadline including an eight-second navigation bound. The UI shows preparation while waiting. The monitor checks browser, page, destination, display, idle and absolute deadlines. A hanging close fails the service closed. Container restart clears all control grants. A durable owner-hash marker reports an interrupted run without restoring authority. A backend restart can rediscover a live session under the same login. There is no Celery reservation, automatic retry or irreversible operation.

All paths below are under `/api/v1`.

| Path | Behavior |
| --- | --- |
| GET /platform/private-browser | Platform-only enablement, policy, capacity, limits, retention, disk usage and bounded failure information |
| GET /private-browser | Candidate state, own live session if present and saved-state availability |
| POST /private-browser/sessions | Explicit opening or reopening with only `{"destination":"display-check"}` |
| DELETE /private-browser/sessions/{id} | Stop the owned session |
| DELETE /private-browser/profile | Delete the caller's inactive profile for the configured destination |
| POST /private-browser/sessions/{id}/stream-ticket | Only `{"mode":"observe"}` |
| WSS /private-browser/sessions/{id}/stream/observe | Same-origin, one-time ticket, no control route |

Opening, closing and deletion are audited. Application browser rows require an application foreign key and reference fixture state. The independent namespace and volume keep those rows unchanged. No migration, backfill, reclassification or approval change is required.

## Coolify operator runbook

1. Preserve the current project, Compose location, revision, environment, database backup and volume identifiers. Check base UX-02 and UX-03 together on the actual site. The original `docker-compose.coolify.yml` requires no private browser settings. Leave it selected when the runtime is unnecessary.
2. On a staging copy verify Docker can run Chromium's **unprivileged user-namespace sandbox** with all capabilities dropped and no-new-privileges. The launcher disables the setuid helper and explicitly requires Chromium sandboxing. Ubuntu AppArmor or Docker seccomp may prevent namespace creation. If startup fails, leave the base deployment in place. Do not grant SYS_ADMIN, run privileged, unconfine seccomp or add a no-sandbox fallback.
3. Generate an independent signing key with `openssl rand -hex 32`. Put it in Coolify's secret environment as PRIVATE_BROWSER_KEY. Keep existing application secrets unchanged. Only the backend and private runtime should receive this key. Keep PRIVATE_BROWSER_ENABLED=false, PRIVATE_BROWSER_EGRESS_VERIFIED=false and the host, address, digest, users and destination empty for initial checks.
4. In the **same** Coolify Compose resource select base directory `/` and Compose location `/docker-compose.coolify-browser.yml`. This is a complete generated file, requiring no profiles or overlay support. Verify the rendered configuration retains network_mode none and the existing files, postgres, redis and qa-artifacts mounts. Add no domain or network to private-browser. Preserve only frontend port 3000 behind HTTPS. If Coolify injects a network the runtime refuses startup. There is no reverse dependency from core services. A failed optional build or deployment health policy can still require reverting the selected file.
5. The two new named volumes are browser-profiles and browser-channel. Use one replica, stop before replacing and avoid rolling overlap. Default limits are 1,536 MiB memory, 1.25 CPU, 192 PIDs, 256 MiB shared memory and a 256 MiB temporary filesystem. PRIVATE_BROWSER_MEMORY and PRIVATE_BROWSER_CPU can change the first two. PRIVATE_BROWSER_DAYS defaults to seven and is bounded to 1–30 days. Keep worker and QA limits unchanged.
6. Deploy only with operator approval. Check labels and runtime health with the following commands. Set PROJECT to the actual Coolify Compose project label, checking for a single running instance per service.

```sh
docker ps --format '{{.Label "com.docker.compose.project"}} {{.Label "com.docker.compose.service"}} {{.Status}}'
PROJECT='replace-with-project-label'
service_id() {
  docker ps -q --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=$1"
}
BROWSER=$(service_id private-browser)
docker inspect --format '{{.State.Health.Status}} {{.HostConfig.NetworkMode}} {{json .NetworkSettings.Ports}}' "$BROWSER"
docker exec "$BROWSER" python private_entry.py health
docker exec "$BROWSER" ls /sys/class/net
docker exec "$BROWSER" du -sk /profiles
docker exec "$BROWSER" df -h /profiles /dev/shm
docker stats --no-stream "$BROWSER" "$(service_id worker)" "$(service_id qa-runner)"
docker inspect --format '{{range .Mounts}}{{.Name}} {{.Destination}} {{end}}' "$(service_id backend)"
curl -fsS https://jobrovo.online/health
curl -fsS https://jobrovo.online/api/v1/health/ready
```

7. Expect healthy, network mode none, no ports and only lo. Recurring probes use a short local HTTP request every 30 seconds with four-second timeout and 60-second startup grace. Set PRIVATE_BROWSER_ENABLED=true, PRIVATE_BROWSER_DESTINATION=display-check and PRIVATE_BROWSER_USERS to comma-separated approved user UUIDs with no spaces. Use only a disposable candidate with a profile for acceptance. Redeploy. In Platform Administration → Browser infrastructure confirm the browser preference, session limit (60–600 seconds), idle limit (30–600 seconds) and available capacity.
8. Verify HTTPS and WSS via Live Browser. Preserve Origin, Cookie, Upgrade, Connection and Sec-WebSocket-Protocol through the proxy. Use a proxy idle timeout above the chosen session limit. Expect HTTP 101, visible pixels and no input or clipboard. Check busy from a second approved account and healthy at capacity, then close, reopen, confirm the saved marker and delete. Verify logout revokes viewing, restart requires explicit reopening and idle expiration releases the slot. Check no dashboard submission or application status changes. Monitor memory, disk, CPU and OOM events between each step. Stagger OCR, Full QA and browser work. Do not assume safe overlap on 4 vCPU and 8 GB.
9. Only after independent operator verification, an authorized test host can serve a reviewed static page at `/.well-known/jobrovo-display.html`. Set PRIVATE_BROWSER_HOST to its lowercase DNS name, PRIVATE_BROWSER_IPV4 to its dedicated approved public IPv4 and PRIVATE_BROWSER_SHA256 to the lowercase output digest from `sha256sum` on those exact bytes. Set PRIVATE_BROWSER_EGRESS_VERIFIED=true only after checking routing and isolation. No employer forms, sign-in or submissions are permitted. Leave these settings blank and false for ordinary offline validation.
10. To disable, close active sessions, set PRIVATE_BROWSER_ENABLED=false and PRIVATE_BROWSER_EGRESS_VERIFIED=false and redeploy. For urgent stop use `docker stop --time 25 "$BROWSER"`. To roll back, restore the original Compose location and last accepted revision in the same project, verify the recorded mounts and service health, and stop any orphan private service. Retain the volumes. Never use down -v. Rotate the dedicated signing key on both services together if exposed.

## Files and validation

- Backend changes include private_browser.py, private_destination.py, private_grants.py, main.py, the shared relay in browser_api.py, the channel mount point in backend/Dockerfile and test_private_browser.py.
- Browser changes include Dockerfile.private, offline_chromium, private_entry.py, private_runtime.py and check_private.py. Frontend changes cover the browser, applications and workspace components, Next rewrites and the private browser Playwright test.
- Regenerate the optional Compose file after base changes with `python scripts/private-compose.py`. Validate with `python scripts/check-private-compose.py` and the existing production topology checker. The optional variables are in .env.coolify.example.

### Local results

The branch starts at main `87bf462` with UX-03, UX-02, UX-01 and the Phase 11.7.3 health changes. Tests used disposable accounts, PostgreSQL 17, Redis 7 and synthetic content.

| Check | Result |
| --- | --- |
| Ruff lint and formatting | Passed for all 12 changed Python sources and scripts |
| Alembic upgrade and schema check | Passed on the disposable database |
| Backend regression | 159 passed, 15 fixture skips, one Starlette test client deprecation warning |
| Separate controlled fixture run | 15 passed, 23 deselected, two pytest import warnings. Local processes and temporary paths substituted for Docker service addresses and binaries. Includes adaptive execution, graphical sign-in and takeover. |
| Frontend | TypeScript, lint and Next production build passed |
| Chromium over trusted local HTTPS | 15 passed in 3.3 minutes including live pixels through the Next.js WebSocket rewrite, close, reopen and delete |
| Full QA | 17 passed, 0 failed, 15 blocked. Thirteen require separate suites, one requires the Docker browser overlay and one requires authorized live integrations. Three further authentication checks passed. The runner's release gate remains false. |
| Production and optional Compose | Rendered topology checks passed. No host port publication or new dependency on browser health. |
| Runtime | The sandboxed Linux smoke passed using temporary Xvfb and x11vnc paths, Playwright, a real Unix socket and a fresh profile directory. It checked failed launch recovery, interrupted lease recognition, concurrent open, busy state, owner boundaries, RFB input suppression, profile reopening, corruption, symlinks, expiry, browser disconnection and IPv4/IPv6 socket denial. |

[Desktop observation](screenshots/phase-12-1/private-desktop.png) and [mobile dark-mode reopening](screenshots/phase-12-1/private-mobile.png) show the offline page through noVNC. A first input check failed and a subsequent noVNC test exposed clipboard negotiation. The final protocol filter consumes bounded clipboard announcements without forwarding them. The real client and raw RFB tests subsequently passed. The HTTPS run used a temporary upgrade proxy and an instrumented runtime recording packet sizes and types. The standalone smoke was repeated after startup and teardown hardening.

To repeat the smoke, use a dedicated Linux display, Chromium, libseccomp, x11vnc and the private image's Python dependencies plus httpx. Run `PYTHONPATH=backend/app python browser/check_private.py` from the repository root with no pilot variables set. It starts a disposable runtime. For the browser test set CAREERPILOT_TEST_ORIGIN to a trusted local HTTPS origin on localhost with a port. Set PRIVATE_TEST_EMAIL and PRIVATE_TEST_PASSWORD to the credentials of a disposable approved candidate with an existing profile and no saved display state. Run `npx playwright test tests/private-browser.spec.ts` in frontend. The test deletes that candidate's temporary display profile.

### Measurements and unresolved acceptance

One local smoke sample measured 153.9 MiB idle, 704.7 MiB active and 738.7 MiB with a stream (34 MiB incremental). These are sums of process-tree RSS including the harness and excluding the separately launched Xvfb. Shared pages may be counted multiple times. Startup took 3.42 s, close 0.22 s and reopen 2.01 s. Ten local socket probes averaged 6.16 ms each excluding CLI startup. The profile payload was 129 bytes. The smoke consumed 1.07 CPU seconds in the parent and 5.09 in children. These are development observations, not container limits or target-host capacity evidence.

Docker's VFS store exhausted local space while creating a cached image container. Removing old unused layers restored workspace writes. No successful private image build, container sandbox, namespace, volume recreation, Coolify routing, target-host resource or combined OCR/QA capacity validation is claimed. The external transport tests used a mock HTTP transport, including redirects, header isolation, address policy, size and digest failures. No live pilot, account sign-in, external application or production deployment occurred. Keep external navigation and credential persistence disabled. Combined UX-02 and UX-03 production review remains open.

Phase 12.2 must independently authorize portal resources, form interpretation and document handling. Phase 12.3 must isolate sensitive authentication, revalidate supervised takeover, reconcile uncertain outcomes and enforce exact approval before any submission. Autonomous policy and recovery belong to Phase 12.4. UX-04 remains separate.
