# Production network

Internet traffic enters through the Coolify HTTPS proxy and reaches Next.js on internal port 3000. Next.js forwards same-origin API requests to FastAPI on internal port 8000. Only the frontend receives a public hostname. Keep PostgreSQL, Redis and every backend service off the public edge.

The separate controlled project puts Chromium and VNC on its internal fixture network. On an authorized HTTPS staging host the proxy must forward WebSocket upgrades to Next.js, which rewrites `/api/v1/browser/sessions/:id/stream/:mode` to FastAPI. Preserve Origin, Cookie and WebSocket subprotocols. FastAPI authenticates the session and enforces the mode and ticket lifetime. See [noVNC security](NOVNC_SECURITY.md). Do not publish port 8090, VNC or Chromium debugging ports.

Allow outbound HTTPS for only the approved integration endpoints. Do not log query strings from OAuth callbacks or secrets in request headers.
