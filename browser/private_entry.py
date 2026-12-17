"""Private service supervisor and cheap readiness client."""

import os
import socket
import sys
import time
from pathlib import Path


def probe():
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(2)
        sock.connect("/channel/runtime.sock")
        sock.sendall(b"GET /health HTTP/1.0\r\nHost: runtime\r\n\r\n")
        if not sock.recv(256).startswith(b"HTTP/1.1 200 "):
            raise SystemExit(1)


def serve():
    import subprocess

    import uvicorn

    if set(os.listdir("/sys/class/net")) != {"lo"}:
        raise SystemExit("Private browser requires network_mode none")
    os.umask(0o077)
    with subprocess.Popen(
        ["Xvfb", ":97", "-nolisten", "tcp", "-screen", "0", "1280x800x24", "-noreset"],
        env={"PATH": os.environ["PATH"], "HOME": "/tmp"},
    ) as display:
        try:
            for _ in range(50):
                if Path("/tmp/.X11-unix/X97").exists():
                    break
                time.sleep(0.1)
            else:
                raise SystemExit("Display unavailable")
            from private_runtime import app

            app.state.display = display
            uvicorn.run(
                app,
                uds="/channel/runtime.sock",
                access_log=False,
                log_level="warning",
                ws_max_size=65536,
                limit_concurrency=12,
                timeout_graceful_shutdown=6,
            )
        finally:
            display.terminate()


if __name__ == "__main__":
    if sys.argv[1:] == ["health"]:
        probe()
    else:
        serve()
