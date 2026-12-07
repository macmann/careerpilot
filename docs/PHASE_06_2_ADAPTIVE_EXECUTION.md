# Phase 06.2 Browser Use preparation

CareerPilot uses Browser Use 0.13.14 with local Chromium. This release exposes an explicit action registry. The 1.x Python execution interface is outside the current action policy. The agent runs inside the existing fixture browser worker and shares its exclusive browser slot with Playwright and interactive review. Its temporary profile is distinct from candidate review profiles.

The agent receives fixture labels without candidate values. The controller checks the exact page and stage, validates the proposed field mapping, and marks the matching visible fields in Chromium. It can reveal a fixed subsequent section without network navigation. The only tools are mapping and a safe stop. There is no arbitrary script, URL, upload or submit tool. The fixture pages have a restrictive content security policy, and the worker is on an internal network. Agent completion alone does not pass preparation. The worker checks the observed number of completed stages and the expected outcome.

The English single-page fixture completes preparation. After the agent has released the browser, the existing worker revalidates approval and document integrity before sending the exact approved files through the controlled API adapter. The bilingual multi-step fixture stops on a required salary question and records an intervention reason. Its attempt timestamp remains empty. Cancellation during preparation prevents submission. An interrupted preparation is marked blocked, while interruption after an attempt requires the established receipt reconciliation path.

## Model settings

In Integrations, Adaptive browser settings offers Disabled, Controlled and Configured model modes. Controlled mode supplies synthetic model responses to the real agent. Configured mode uses the existing Browser route, encrypted provider credential, model pricing and AI usage ledger. The browser worker sends observations and action schemas over an internal, short-lived, per-run model bridge. It does not receive provider credentials or approved documents. Settings bound steps, duration, and optional per-workflow and daily adaptive spend alongside the shared AI budget. The browser agent uses text observations. Screenshots are disabled.

The configured bridge is tested with a controlled provider response. Live provider behavior, real ATS destinations, collaborative adaptive takeover, noVNC and third-party authentication remain open. The controlled adapter maps form structure and leaves exact file transmission to the existing authorized API executor.

- [Browser Use release](https://github.com/browser-use/browser-use/releases/tag/0.13.14)
- [Browser Use documentation](https://docs.browser-use.com/)

## Verification

Docker built the backend, frontend and browser worker images. The isolated Compose run passed both existing portal regressions and two adaptive round trips using the actual Redis/Celery delivery path, Browser Use and Chromium. Controlled inference supplied the model responses. The single-page case completed with an exact checksum receipt. The two-step case stopped before submission. The measured test call durations were 5.94 seconds and 3.84 seconds respectively, including fixture setup. Local denial tests blocked submission, arbitrary navigation and file upload requests, and exercised the step limit. The backend regression run passed 72 tests, and all nine Chromium UI tests passed. No external applications were sent.
