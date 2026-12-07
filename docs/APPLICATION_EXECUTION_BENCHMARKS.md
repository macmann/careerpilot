# Application execution benchmarks

`browser/smoke.py` exercises the fixed fixture over loopback with a synthetic PDF. It verifies authenticated review, takeover, pause, return to observation, stop and profile deletion. It also measures API and real Playwright completion separately, looks up each receipt and checks rejection of changed bytes under an existing idempotency key.

These are isolated fixture timings. Production throughput and real third-party portal verification remain pending.

## Cloud fixture result

One isolated headless worker returned 100 verified receipts with a synthetic PDF. The 80 API calls had an 11 ms median and 42 ms p95. The 20 deterministic Chromium calls had a 2.825 s median and 5.660 s p95. Opening a review session and retrieving its first frame took 3.425 s. A separate headed Xvfb smoke test returned its first frame in 1.802 s and completed a Chromium submission in 1.583 s.

The workload used one browser session at a time, made zero external AI or job application requests, and measured the loopback portal. Separate backend integration tests exercised the approval gate, exact artifact upload, receipt verification, duplicate blocking, and uncertain-receipt recovery through CareerPilot. Candidate actions and blocked attempts were covered as directed scenarios.

One headless review sample showed 62.2 MiB idle worker RSS with Chromium stopped. During review, the worker used 62.3 MiB and the sum of Chromium process RSS values was 1,070.3 MiB. Summed process RSS can count shared pages more than once. Sampling five PNG frames used 0.53 CPU seconds over 0.34 seconds of wall time.
