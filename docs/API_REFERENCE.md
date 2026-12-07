# API reference

Browser and API share an origin. Prefix all paths with `/api/v1`. Production disables interactive API documentation. In development it is available at `/api/v1/docs`. Use `GET /health` on the frontend and `GET /api/v1/health/live`, `GET /api/v1/health/ready` for generic backend responses.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | /auth/login | Email/password, returns identity and CSRF token with session cookie |
| GET | /auth/me | Session identity and CSRF token |
| POST | /auth/logout | Revoke session |
| POST | /auth/change-password | Change password, revoke previous sessions, return new identity |
| GET | /workspaces | Current workspace and role |
| GET, PUT | /profile | Read or replace current candidate profile |
| GET, PUT | /settings | Read or replace typed general settings |
| GET | /credentials | List masked credentials |
| PUT, DELETE | /credentials/{provider} | Replace or remove encrypted value |
| GET, POST | /files | List or upload a PDF (multipart field `file`) |
| GET, DELETE | /files/{id} | Download or delete owner file |
| GET | /executions | List owner executions |
| GET | /executions/{id} | Read owner execution |
| GET | /status | Basic authenticated system state |
| GET, POST | /users | Administrator list or create accounts |
| PATCH | /users/{id} | Administrator update another member’s role and status |
| GET, PUT | /schedules | Administrator read or update diagnostic schedule |
| GET | /audit-events | Administrator list workspace audit events |
| GET | /admin/system | Administrator detailed health |
| POST | /admin/diagnostics | Administrator queue a diagnostic (202 with run ID) |

Mutations require the matching Origin and `X-CSRF-Token` after login. List endpoints support `limit` and `offset` when results can exceed one record. Errors use `error.code`, `error.message`, and backend-generated `error.correlation_id`, also available in the `X-Correlation-ID` response header. Validation failures can include field errors.

## Phase 02

All paths below are under `/api/v1` and use the existing authenticated session and CSRF conventions.

| Path | Methods | Purpose |
| --- | --- | --- |
| `/profile/completeness` | GET | Read onboarding, policy, verification and provider readiness |
| `/profile/export` | GET | Export editable profile information and references to private documents |
| `/profile/field-schemas` | GET | Read form schemas |
| `/profile/knowledge/{section}` | GET, POST | List facts or create a candidate-verified fact |
| `/profile/knowledge/{section}/{id}` | PUT, DELETE | Edit, verify, reject or supersede a fact |
| `/profile/cv` | POST | Upload a PDF or DOCX version with multipart field `file` |
| `/profile/cv/versions` | GET | List CV versions |
| `/profile/cv/{id}` | DELETE | Remove an inactive original |
| `/profile/cv/{id}/activate` | POST | Select an active master CV |
| `/profile/cv/{id}/extract`, `/profile/cv/{id}/parse` | POST | Queue extraction or parsing. Parsing requires `consent` |
| `/preferences/{domain}` | GET, PUT | Read and save an independent configuration domain |
| `/preferences/versions` | GET | Read revision history metadata |
| `/preferences/interpret` | POST | Queue a preference proposal with explicit consent |
| `/integrations/ai/provider` | GET, PUT, DELETE | Manage the active provider and masked credential |
| `/integrations/ai/provider/test` | POST | Test model listing or validate a manually selected model using its metadata endpoint |
| `/integrations/ai/usage` | GET | Read the most recent inference attempts |
| `/executions/{id}` | GET | Read asynchronous results |

Policy domains include jobs, instructions, professional-scoring, professional-threshold, language-policy, documents, automation, sources, ai-routing, ai-budgets, and onboarding.
