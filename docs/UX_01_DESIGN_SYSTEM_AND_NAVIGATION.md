# UX-01 · Design system and navigation

## Starting point

The base is main at `58d2422d318dcb06f381560aa7fd4dfab202b0fc`, including the Phase 11.7.3 service probes. The old sidebar put fifteen candidate destinations at the same level. Switching from an application to its documents or from a message to an interview meant searching another group. Home showed service connectivity, diagnostics and audit data alongside personal readiness. Several modules had their own copies of a titled panel and request feedback, with different treatment of failures.

Phase 11.2 already provided local fonts, theme tokens, aligned fields, responsive selectors and keyboard navigation. UX-01 keeps those foundations, the authenticated Next.js layout and the existing server and domain components.

## Where to go

| Previously | Current location | Direct URL |
| --- | --- | --- |
| Dashboard | Home → Overview | `/` |
| Agent | Home → Agent activity or sidebar status | `/agent` |
| Action Required | Decisions or the top bar bell | `/actions` |
| Discovered Jobs | Jobs | `/jobs`, `/jobs/[id]` |
| Assessments | Jobs → Assessments | `/assessments` |
| Applications | Applications → Overview | `/applications` |
| Prepared documents | Applications → Documents | `/documents` |
| Analytics | Applications → Insights | `/analytics` |
| Recruitment Inbox | Recruitment → Inbox | `/mailbox` |
| Interviews | Recruitment → Interviews | `/interviews` |
| Candidate Profile | My profile | `/profile` |
| Master CV and supporting files | My profile → Documents | `/profile?tab=documents` |
| Agent Settings | Settings → Preferences | `/settings` |
| Connected Accounts | Settings → Connections | `/integrations` |
| Execution History | Settings → Advanced → Activity | `/executions` |
| Live Browser | Application link or Settings → Advanced → Live Browser | `/browser` |
| Account Security | Account menu → Account security | `/account` |
| Appearance and sign-out | Account menu | Local theme preference and existing logout action |
| Platform Administration | Administrator link → Platform administration | `/administration` |

The first five areas form the main landmark. My profile and Settings have their own management landmark. The route registry includes deep destinations independently of what the rail lists. Contextual links navigate to existing pages. Local sections still use TabSections, preserving the query string, legacy fragments, history navigation, arrow keys and drafts across visited tabs. Switching routes or reloading can still discard a local draft. Existing job, document, application and browser identifiers pass through unchanged.

## Roles and status

Only a platform administrator gets the platform link. The administration view replaces the candidate rail with its own section navigation and a navy header with a return link. It retains overview, accounts, AI, discovery providers, OAuth, connectors, notifications, browser infrastructure, policies, costs, operations and Debug and QA. Operations holds service health, scheduling, diagnostic runs and audit events. The workspace role alone grants no platform privileges. The UI guard supplements existing server authorization. No impersonation or account changes occur on navigation.

The sidebar reads the existing agent and action-required queries. A reported state maps to a plain-language label. Missing, offline or failed responses cannot produce a positive status in the rail. The decision count comes from returned items. Home checks candidate service availability and surfaces interruptions with a next step. It keeps readiness, agent controls, onboarding, search metrics and recent activity. External submission restrictions and controlled browser access remain unchanged.

## Design and accessibility

- Keep local Plus Jakarta Sans headings, Inter controls, approved marks and the navy, blue, indigo, cyan and emerald palette. Use semantic surface, text, focus, selection and feedback colors for light, dark and system modes. Indigo links on light backgrounds and pale blue links on dark backgrounds give more contrast than decorative brand accents.
- Use 16 px spacing, fluid gutters, 14 px panels, 8 px controls, 44 px ordinary fields and buttons, and restrained surface shadows. Related Home metrics share a surface. Text labels accompany status colors. Shared feedback announces loading, success and errors, including safe API references and a sign-in link on expiration.
- The desktop rail collapses to named icons. At 768 px and below a native modal drawer contains the same navigation and agent status. Escape restores focus. Account options also support Escape. Keep the skip link, focus rings, reduced motion and keyboard-accessible native inputs. Long content wraps, small screens stack forms and metrics, and long tab strips scroll within their container.
- Native form controls, regional typeahead, progress, lists, pagination, status badges, compact empty states, dialog and disclosure controls share CSS. No additional framework, dependency, API, database or deployment setting is required.

## Changed files

- `frontend/lib/navigation.ts` defines destinations and parent selection. `frontend/components/shell.tsx` renders the two experiences and account controls.
- `frontend/app/globals.css` and `frontend/components/ui.tsx` hold shared styles, headings, panels, feedback, loading and status components.
- Under `frontend/components/`, workspace, agent, applications, assessments, candidate, document-library, integrations, jobs and recruitment use the revised hierarchy, copy and shared components.
- `frontend/tests/workspace.spec.ts` exercises both roles. `backend/app/qa_scenarios.py` follows the renamed Home heading and account menu. The authentication stage identifier, expected session properties, CSRF, revocation and denial checks remain in place.
- This guide, the architecture notes and the implementation status record the decision and outstanding validation.

## Verification

Use disposable synthetic workspaces only. The browser suite changes the initial password, creates a candidate, runs diagnostics and writes fixture data. Install locked frontend dependencies with `npm ci`, then run `npm run typecheck`, `npm run lint` and `npm run build`. Start the standalone build with its static and public assets, a migrated disposable backend, Redis, worker and scheduler. Set `CAREERPILOT_TEST_ORIGIN`, `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD`, `CAREERPILOT_TEST_NEW_PASSWORD` and optionally `CHROMIUM_EXECUTABLE`. Run the full suite in order with `UX_SCREENSHOTS=/tmp/jobrovo-ux npm test`. The output directory is optional. Do not retain screenshots from accounts holding private candidate data.

### Local results

| Check | Result |
| --- | --- |
| Frontend | TypeScript, ESLint and standalone Next.js production build passed |
| Chromium workspace suite | 14 of 14 passed against local HTTPS. Includes all seven candidate pages, platform denial and return, keyboard focus, draft retention, application review, offline-service errors, expired sessions and server-side logout revocation |
| Additional Chromium checks | Passed system light and dark changes, a positive decision count, long German strings, keyboard tabs, back and forward, drawer resize and account navigation |
| Disposable PostgreSQL 17 and Redis 7 | Alembic upgrade and schema check passed. Backend pytest passed 152 tests with 15 skips and one upstream deprecation warning |
| Local HTTPS QA runner | Chromium launch passed. Full QA planned 32, executed 17, passed 17, failed 0 and blocked 15 on prerequisites. Release readiness remained false |
| Local HTTPS authentication | Three additional authentication-only runs passed. Controlled HTTP and browser expectation failures retained safe diagnostics |

The first HTTPS report reader timed out while two builds and browser checks shared the host. A fresh run used the completed standalone build and a longer local report polling client timeout. The application, QA checks and TLS verification were unchanged. Native disposable processes and memory-backed build storage were used due to low disk space. Compose and container definitions did not change.

### Visual review

The capture set includes Login, Home, Decisions, Jobs, Applications, Recruitment, My profile, Settings and Platform administration. Home, Jobs and Settings include 360 px views. Dark mode covers Home and the open drawer at 390 px. The layout test measures document width on all seven candidate pages at 360, 390, 768, 1024, 1280 and 1440 px. The initial review identified duplicated links, redundant empty pagination and excessive setup detail. The revised pages use contextual links, omit pagination when there is only one page and place assessment configuration in a disclosure.

Reviewed synthetic Chromium captures are available as [Home in both themes](screenshots/ux-01/home.jpg), [desktop pages, administration and sign-in](screenshots/ux-01/pages.jpg) and [mobile layouts and drawer](screenshots/ux-01/mobile.jpg). These are reduced contact sheets. The mobile Home image shows the first viewport.

### After an authorized deployment

1. Confirm the Coolify revision matches the approved commit and the frontend and QA runner were rebuilt together. Retain the current production variables, volumes, disabled fixtures and private services.
2. Check all seven running containers and the existing schema revision. Verify worker, scheduler and QA readiness and compare probe timings with the confirmed Phase 11.7.3 baseline.
3. On jobrovo.online verify a controlled candidate can change the temporary password, see the five primary links and two management links, open an existing job and document link, navigate profile tabs and return through browser history. Verify administration and QA denial. Check the drawer, focus, decision count and both themes at a narrow width.
4. With a separate authorized platform administrator, check the candidate return link, Operations and Debug and QA. Run Full QA on the deployed SHA. Inspect authentication stages and distinguish executed results from prerequisite blocks. Sign out and confirm the old session no longer works.

The local checks do not certify WCAG conformance, real mobile devices or other browser engines. Production review and live provider acceptance remain open. UX-02 owns four-step assisted onboarding. UX-03 owns the autonomous Home experience and simplified policy controls. Real automatic submission remains outside this phase.
