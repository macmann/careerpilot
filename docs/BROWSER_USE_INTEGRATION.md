# Browser Use integration

Browser Use 0.13.14 runs against local Chromium for controlled application fixtures. It maps fields through a constrained tool registry and reuses the candidate's configured Browser route and budget when selected. The browser worker never receives provider credentials. The application worker controls approval, exact file transmission and receipt reconciliation.

See [Phase 06.2 adaptive execution](PHASE_06_2_ADAPTIVE_EXECUTION.md) and the [Browser Use documentation](https://docs.browser-use.com/).

The controlled adaptive agent can run in the same display exposed by Live Browser. Its mapping tool stops issuing changes when intervention is requested. The supported contact layout now proceeds to a deterministic Playwright submission after the backend validates authorization and stores the attempt. The model still receives no approved document bytes or submission tool.
