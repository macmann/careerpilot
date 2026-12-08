# Browser worker

The optional `docker-compose.application-fixture.yml` overlay runs a server-side Chromium worker using Playwright and Xvfb. It joins an internal Compose network shared only with the backend, exposes no host ports, and runs unprivileged with dropped capabilities, bounded shared memory and one browser lease. Chromium network requests are limited to the owned fixture origin and exact routes. The worker does not accept arbitrary target URLs.

Set `APPLICATION_BROWSER_HEADED=true` to exercise headed mode in Xvfb. Headless is the default. The fixture overlay requires `APP_ENV=development` or `test`. It reuses the disposable stack session secret for internal authorization and must not be added to a production deployment.

## Phase 06.2

The image also includes pinned Browser Use 0.13.14. Adaptive preparation acquires the same exclusive browser slot as deterministic Chromium and saved browser review. It launches a local temporary Chromium profile and releases it before the authorized API executor can run.

Phase 06.3 adds a headed review runtime with an on-demand loopback x11vnc bridge. Review and application execution share the worker's single browser slot. Closing or timing out the review runtime releases the slot and keeps the saved profile. Sign-in recovery on the controlled portal persists the profile reference through the execution record. See [Live Browser transport](NOVNC_SECURITY.md).

In the controlled Docker stack, an idle headed Chromium profile used about 393–398 MiB of proportional set size (PSS). Xvfb used about 73–74 MiB of PSS and remains running for the life of this worker container. During the graphical test, one sample measured 402 MiB PSS for Chromium, 78 MiB for Xvfb and 10 MiB for x11vnc. Chromium and x11vnc shut down when the review ends. These figures are local samples and do not establish peak resource use on Contabo.

In Phase 06.4, the shared display belongs to the current controlled preparation process. Playwright checks intervention intent between actions. Browser Use drains its current bounded call before opening interactive access. At handoff the worker retains the browser only until the configured intervention timeout. Returning control queues re-preparation of the same application from verified inputs.
