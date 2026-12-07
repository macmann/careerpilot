# Browser worker

The optional `docker-compose.application-fixture.yml` overlay runs a server-side Chromium worker using Playwright and Xvfb. It joins an internal Compose network shared only with the backend, exposes no host ports, and runs unprivileged with dropped capabilities, bounded shared memory and one browser lease. Chromium network requests are limited to the owned fixture origin and exact routes. The worker does not accept arbitrary target URLs.

Set `APPLICATION_BROWSER_HEADED=true` to exercise headed mode in Xvfb. Headless is the default. The fixture overlay requires `APP_ENV=development` or `test`. It reuses the disposable stack session secret for internal authorization and must not be added to a production deployment.

## Phase 06.2

The image also includes pinned Browser Use 0.13.14. Adaptive preparation acquires the same exclusive browser slot as deterministic Chromium and saved browser review. It launches a local temporary Chromium profile and releases it before the authorized API executor can run.
