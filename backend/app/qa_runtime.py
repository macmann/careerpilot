"""Local QA runtime checks and allowlisted diagnostics."""

import re
import subprocess
import sys
from pathlib import Path

CHROMIUM = "/usr/bin/chromium"
REVISION_FILE = Path("/app/.build-revision")
STAGES = (
    "child-startup",
    "account-provisioning",
    "playwright-driver",
    "chromium-launch",
    "browser-scenarios",
    "ai-analysis",
)
MARKERS = {f"JOBROVO_QA_STAGE:{name}".encode(): name for name in STAGES}


def stage(name):
    print(f"JOBROVO_QA_STAGE:{name}", flush=True)


def safe_error(output):
    lowered = output.lower()
    if b"libatomic.so.1" in lowered and (b"not found" in lowered or b"cannot open" in lowered):
        return "Playwright driver requires libatomic.so.1. Rebuild the QA image with libatomic1."
    if b"error while loading shared libraries" in lowered:
        return "A runtime library is missing. Run ldd on the bundled Playwright driver."
    if b"no module named" in lowered and b"playwright" in lowered:
        return "Playwright is unavailable. Rebuild the QA image and check PYTHONPATH."
    if b"eacces" in lowered or b"permission denied" in lowered:
        return "Runtime access was denied. Check the runner UID and artifact volume permissions."
    if b"no space left on device" in lowered:
        return "The container ran out of storage. Check its filesystem and shared memory."
    return None


class ChildDiagnostics:
    """Keep only fixed categories and a short overlap for split messages."""

    failure_stage = "child-startup"
    detail = None
    overlap = b""

    def observe(self, chunk):
        window = self.overlap + chunk
        last_marker = None
        for match in re.finditer(rb"^JOBROVO_QA_STAGE:[a-z-]+\r?$", window, re.MULTILINE):
            name = MARKERS.get(match.group().rstrip(b"\r"))
            if name:
                last_marker = name
        if last_marker:
            self.failure_stage = last_marker
        self.detail = safe_error(window) or self.detail
        self.overlap = window[-512:]


def deployment_revision(explicit, revision_file=REVISION_FILE):
    try:
        baked = revision_file.read_text().strip()
    except OSError:
        baked = ""
    for value in (explicit, baked):
        if re.fullmatch(r"[a-fA-F0-9]{7,64}", value.strip()):
            return value.strip().lower()
    return "unknown"


def launch(playwright):
    return playwright.chromium.launch(executable_path=CHROMIUM, args=["--no-sandbox"])


def smoke():
    stage("playwright-driver")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        stage("chromium-launch")
        browser = launch(playwright)
        try:
            page = browser.new_page()
            page.goto("data:text/html,<title>JobRovo QA</title>", timeout=5000)
            if page.title() != "JobRovo QA":
                raise RuntimeError("The Chromium smoke page did not return the expected title.")
        finally:
            browser.close()


def health():
    from app.db import config, redis
    from app.qa import HEARTBEAT

    if not config.qa_enabled:
        return
    if not redis.exists(HEARTBEAT):
        sys.exit("QA runner heartbeat is missing.")
    subprocess.run([sys.executable, "-m", "playwright", "--version"], check=True, timeout=4)


if __name__ == "__main__":
    if sys.argv[1:] == ["health"]:
        health()
        sys.exit(0)
    try:
        smoke()
    except Exception as error:  # noqa: BLE001 -- never send raw Playwright output to logs.
        sys.exit(
            safe_error(str(error).encode()) or "QA runtime smoke failed. Check the reported stage."
        )
    print("Playwright driver and Chromium smoke passed.")
