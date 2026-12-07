# Live Browser transport

The controlled test environment streams current PNG frames through authenticated same-origin HTTP and accepts bounded input only during takeover. Both frame and input calls require short-lived tickets bound to the current authenticated session. Logging out, losing ownership, stopping the browser, or lease expiration prevents further frame and input access. The browser worker exposes no host ports or debugging endpoints.

noVNC and its WebSocket transport are pending. Phase 06 verifies the current authenticated frame and input controls independently of VNC.
