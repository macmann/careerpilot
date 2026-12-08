# Phase 06.4 unified browser execution

The controlled Playwright and Browser Use preparation routes reserve the existing browser worker's display. The owner-scoped browser session identifies the application while the worker is preparing it. The existing noVNC gateway observes that display with the same single-use WebSocket tickets. Headless preparation uses the same queue and has no graphical feed.

An active pause or takeover request records intent on the browser session. Playwright checks for it between navigation, field edits and uploads. The Browser Use tool checks it before changing the page. The worker grants input after preparation has stopped and any active agent call has returned. Preparation has no final submission authority. The held browser releases after the configured intervention timeout. A frontend disconnect releases interactive input and keeps the application paused.

Returning control closes the interactive stream, checks the current controlled destination, closes the retained browser and queues fresh preparation of the same execution. This discards arbitrary changes made in the browser. The candidate must save intended screening changes through the application and approve the resulting manifest before submission. Direct continuation from an arbitrary in-flight DOM or browser-agent history remains unsupported. A stopped intervention can be deferred and later recovered from its application.

The preparation-only queue path supports the controlled login fixture and resumes the same execution after sign-in. Its persistent profile holds the portal session. The adaptive route maps the unfamiliar contact fixture using Browser Use. The final Playwright executor uses the corresponding fixture field IDs and independently validates the exact approved uploaded bytes and the portal receipt. It persists the submission attempt before clicking. The multi-step fixture stops when it encounters a question requiring an answer the candidate has yet to supply.

## Settings and status

Browser Automation preferences cover enabling the browser, headed preparation, takeover, intervention timeout and the existing adaptive model, step, timeout and budget controls. Browser AI provider and model routing use the existing candidate AI settings. Application scope controls saved sign-in profiles. Cross-application profile selection and configurable browser idle timeout remain open. Concurrency is fixed at one browser worker slot.

## Deployment and validation boundaries

Apply migration `0011_browser_preparation` before restarting the app and workers. It adds a preparation-mode flag and a nullable validated manifest key to existing execution records. The same private browser worker, WebSocket upgrade route and private profile volume remain in use. Phase 06.4 covers controlled portals. Real employer authentication and authorization, live AI behavior, ATS compatibility and validation on Coolify remain future work.

## Local evidence

The Docker fixture checks exercised both active takeover paths over the same-origin RFB gateway, synthetic authentication and same-execution requeue, controlled-model Browser Use interpretation, and the final Playwright receipt and approved document hash. The existing private API and browser route regressions passed in the same fixture suite. This run used real browser processes and controlled model responses. The migration and Compose configuration were checked locally.

The backend image and Next.js production build succeeded. The full frontend Docker rebuild exhausted local disk space, so the verified frontend output was packaged on the existing runtime image. The browser fixture checks used the installed browser runtime with the updated application source. A clean browser image build and target-host deployment remain to be verified.
