# Browser worker

The optional `docker-compose.application-fixture.yml` overlay runs a server-side Chromium worker using Playwright and Xvfb. It joins an internal Compose network shared only with the backend, exposes no host ports, and runs unprivileged with dropped capabilities, bounded shared memory and one browser lease. Chromium network requests are limited to the owned fixture origin and exact routes. The worker does not accept arbitrary target URLs.

Set `APPLICATION_BROWSER_HEADED=true` to exercise headed mode in Xvfb. Headless is the default. The fixture overlay requires `APP_ENV=development` or `test`. It reuses the disposable stack session secret for internal authorization and must not be added to a production deployment.
