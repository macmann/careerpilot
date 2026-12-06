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
