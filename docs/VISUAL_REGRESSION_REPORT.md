# Phase 10.1 visual regression

The before and after evidence uses a disposable candidate and a synthetic Product Operations Analyst vacancy. The screenshots cover sign-in, dashboard, discovery, vacancy details, applications, documents, Live Browser, recruitment, interviews, analytics, settings and mobile navigation. Agent and Action Required were previously surfaced in the dashboard and now have dedicated views. The browser test uses a separate synthetic portal.

- [Before contact sheet](screenshots/phase-10-1/before.jpg)
- [After contact sheet](screenshots/phase-10-1/after.jpg)

The refresh replaces the legacy purple navigation and generic compass with the guide's orbital artwork, a light sidebar, solid cobalt actions, and a distinct dark sign-in panel. The dark theme uses the same component structure. Pending and unavailable states retain text, and workflow controls retain their existing server checks.

Spot contrast checks measured 5.17:1 for white on Electric Cobalt, 7.05:1 for Slate Graphite on Cloud Mist, and 14.68:1 for primary dark-mode text on the dark surface. The warning, success and error text and background pairs tested above 4.5:1. These checks cover sampled pairs and keyboard navigation. A formal accessibility audit remains open.

The refresh reuses existing data and workflow endpoints. The dashboard adds discovery, real confirmed-application and pending-action counts. Detailed qualification, usage costs, and recruitment outcomes remain accessible in their existing views. No new outcome or budget data source was introduced. The screenshots include empty states for the synthetic account.

Chromium found overflow at 320 px on some pages in the first pass. The compact header now allows the current-page label to shrink, and long OAuth strings wrap inside a bounded panel. A rerun covered fourteen signed-in routes at 320 px with no horizontal page overflow. The screenshot set also includes 1440 px desktop and 390 px mobile views.

The first two Docker attempts exhausted local VFS storage. The final build mounted the source for one build step and copied the packaged server, static files and public artwork in one runtime layer. The resulting 272,255,530-byte image was built from the Phase 10.1 source. See [production build validation](PRODUCTION_BUILD_VALIDATION.md) for the separate browser image limitation.

Validation passed with 94 backend tests, nine private browser and Celery fixture tests, and 12 Chromium workspace tests. The backend run skipped 15 optional cases and the focused run exercised the private fixture subset. The Chromium suite covered icon assets, mobile drawer Escape and focus restoration, onboarding, manual approval and confirmation, document controls, agent settings and recruitment analytics. Frontend lint, TypeScript, Next.js production build, Compose rendering, isolated readiness and the freshly packaged image smoke checks passed.
