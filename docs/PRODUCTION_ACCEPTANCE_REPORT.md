# Phase 10 production acceptance

The Phase 10 branch starts from `16a790a` on remote `main`. Its source matched the Phase 09 submission `8ee2ffe` exactly before release changes. The migration head is `0015_employer_feed_schedule`. The candidate release label is `v1.0.0-rc.1`.

| Acceptance area | Status | Evidence and gates |
| --- | --- | --- |
| Release candidate | Conditional | Frontend and backend images built and passed isolated smoke checks. Clean browser image packaging remains blocked by local Docker storage. |
| Infrastructure | Pending | Requires the authorized Contabo and Coolify project, live DNS and HTTPS, private service networking, persistence, runtime measurements and authenticated HTTPS staging browser tests. |
| Live integration | Conditional | Requires authorized AI, discovery, Gmail and Telegram tests on the deployed origin. |
| Real application execution | Limited | Existing manual handoff and confirmed receipt tracking are available. No authorized real employer submission was executed. |
| Candidate operational | Pending | Requires candidate-led onboarding and operation on the deployment. |

Local checks confirmed production Compose topology, fixture overlay rendering, fresh migration and upgrade from `0013_recruitment_lifecycle` with a retained sentinel. Synthetic backup and restore recovered the database sentinel and byte-identical file. The packaged backend rejected insecure production origin and fixture settings. The packaged frontend ran without a writable root filesystem and served the branded login page.

See [build validation](PRODUCTION_BUILD_VALIDATION.md), [Coolify deployment](PRODUCTION_DEPLOYMENT_RUNBOOK.md), [live integration setup](INTEGRATION_SETUP_GUIDE.md), [rollback](PRODUCTION_ROLLBACK.md) and [candidate quick start](CANDIDATE_QUICK_START.md). Phase 10 introduces no mandatory provider-specific environment variables.

A single 1,000-listing ingestion replay finished in 13.59 seconds and consolidated into 500 vacancies. It did not exercise the requested sustained application and notification workload. See [measurements](PERFORMANCE_BENCHMARKS.md).

The existing isolated stack returned HTTP 200 on the frontend health and backend readiness routes, and HTTP 401 on a signed-out profile request. This is separate from target-host networking and a fresh full-stack deployment. The short benchmark did not collect dependable per-service CPU, memory, queue latency or browser footprint measurements.

The backend regression run passed 94 tests with 15 optional cases skipped. A separate private-stack run passed nine tests covering approved fixture submissions, Browser Use, graphical takeover, authentication persistence and Celery delivery. Frontend lint, TypeScript, backend lint and the Compose checks passed. The browser build failure is recorded separately from these runtime tests.

All 11 Chromium workspace tests passed, including scheduled diagnostics, mobile document preparation and manual handoff. No Coolify deployment, live provider call, external notification or real employer submission was performed during release validation.
