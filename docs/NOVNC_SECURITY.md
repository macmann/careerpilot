# Live Browser transport

The Live Browser page connects noVNC to Chromium's Xvfb display through a same-origin WebSocket. Next.js forwards the upgrade to FastAPI. FastAPI checks the origin, signed-in session, workspace, candidate, browser session, requested mode and current lease. The browser sends a short-lived single-use ticket in the WebSocket subprotocol. Redis consumes it atomically. The backend checks authorization throughout the connection and closes it when access expires or is revoked.

The private browser service runs x11vnc on loopback. Observation starts x11vnc in server-enforced view-only mode. Clipboard sharing and VNC file transfer are disabled. The browser worker allows one graphical connection at a time. Switching modes closes the previous VNC stream. Losing interactive access pauses the browser without approving or submitting an application.

## Deployment

Keep FastAPI and the browser worker on the private Compose network. Expose the Next.js service through Coolify, with HTTPS and WebSocket upgrades enabled on the existing application domain. Set `APP_BASE_URL` to the exact public origin. If configuring a reverse proxy manually, forward the upgrade, cookie, origin and subprotocol headers for `/api/v1/browser/sessions/*/stream/*`. Keep VNC and Chromium debugging ports private. The frontend image defaults to `http://backend:8000` for the upstream WebSocket route.

Keep browser profiles on the private browser data volume with restricted permissions. Profiles contain credential-bearing cookies and browser state. The live profile directory uses filesystem permissions and volume isolation. Protect the host disk and backups with encryption and limit operator access. The application does not export profile cookies or copy live profile directories.

## Current scope

The controlled portal exercises candidate-assisted sign-in using an application-scoped Chromium profile. Returning control checks the vacancy and login state. A successful sign-in returns the application to preparation with submission approval cleared. The candidate must approve the current manifest again before queuing submission. Browser Use receives no input or screenshots from the sign-in flow.

The graphical path supports controlled preparation as well as dedicated draft review. Graphical input is confined to the controlled fixture destinations. External employer authentication and manual submission require a separately authorized integration. The current review display is 1280 × 800.

## Verification

The optional `test_graphical_fixture_signin_survives_restart` test uses a running fixture Compose stack. Run it from a backend test environment against the stack's PostgreSQL and Redis, with `CAREERPILOT_GRAPHICAL_FIXTURE=ws://frontend:3000` and the stack's public origin in `APP_BASE_URL`. It negotiates RFB through Next.js, attempts input in both access modes, and checks the exact submitted document hash after reopening the saved profile and obtaining fresh approval.

The dependencies are [noVNC 1.7.0](https://github.com/novnc/noVNC/tree/v1.7.0) and Debian Bookworm x11vnc 0.9.16-9. FastAPI provides the authenticated WebSocket-to-VNC bridge using the same transport model as [websockify](https://github.com/novnc/websockify).

Phase 06.4 also attaches the real headed preparation process to the display. The running phase remains read-only. Interactive access becomes available after the worker acknowledges release of automated control. The preparation-only Playwright network policy denies the final POST. The adaptive inspection fixture has no submission form. See [Phase 06.4 unified browser execution](PHASE_06_4_UNIFIED_EXECUTION.md).
