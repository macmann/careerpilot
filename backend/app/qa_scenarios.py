"""Fixed scenarios using normal Playwright sessions and the deployed public API."""

import re
import resource
import secrets
import time
from base64 import b64decode
from contextlib import closing
from urllib.parse import urlsplit

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import expect, sync_playwright

from app.db import engine, now
from app.qa_runtime import launch, stage

PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAFElEQVR4nGP8//8/AwwwMSAB3BwAlm4DBfIlvvkAAAAASUVORK5CYII="
)
JOB = {
    "title": "Synthetic QA Analyst",
    "employer": "QA Example",
    "city": "Berlin",
    "country": "DE",
    "description": "Synthetic role for workspace-isolated QA.",
}


class PrerequisiteUnavailable(Exception):
    """Fixed diagnostic for a missing scenario prerequisite."""


def restrict(context, origin):
    expected = urlsplit(origin)
    context.route(
        "**/*",
        lambda route: (
            route.continue_() if urlsplit(route.request.url)[:2] == expected[:2] else route.abort()
        ),
    )


def upload(context, origin, csrf, name, mime, content, status=201):
    response = context.request.post(
        origin + "/api/v1/profile/documents",
        headers={"origin": origin, "x-csrf-token": csrf},
        multipart={"file": {"name": name, "mimeType": mime, "buffer": content}},
        max_redirects=0,
        timeout=10000,
    )
    if response.status != status:
        raise AssertionError(f"Expected HTTP {status}, received HTTP {response.status}")
    return response.json()


def synthetic_pdf():
    from io import BytesIO

    from reportlab.pdfgen.canvas import Canvas

    output = BytesIO()
    canvas = Canvas(output, invariant=True)
    canvas.drawString(40, 740, "Synthetic QA certificate for document processing")
    canvas.save()
    return output.getvalue()


def isolation(page, origin, accounts, csrf):
    owner = page.context
    identifier = upload(owner, origin, csrf, "isolation.png", "image/png", PNG)["id"]
    document = f"/profile/documents/{identifier}"
    try:
        job = request(
            owner,
            origin,
            "/jobs/import-description",
            status=201,
            method="POST",
            data={**JOB, "title": "Synthetic Private Vacancy"},
            csrf=csrf,
        )["job_id"]
        with closing(page.context.browser.new_context(service_workers="block")) as peer:
            restrict(peer, origin)
            peer_page = peer.new_page()
            peer_page.set_default_timeout(10000)
            peer_page.set_default_navigation_timeout(15000)
            login(peer_page, origin, accounts["peer"])
            peer_page.goto(origin + "/profile?tab=documents", wait_until="domcontentloaded")
            expect(
                peer_page.get_by_role("heading", name="Supporting document library")
            ).to_be_visible()
            expect(peer_page.get_by_text("isolation.png", exact=True)).to_have_count(0)
            identity = request(peer, origin, "/auth/me")
            assert identity["workspace_id"] != request(owner, origin, "/auth/me")["workspace_id"]
            for path in (
                document,
                document + "/text",
                document + "/download",
                document + "/download?preview=true",
                f"/jobs/{job}",
            ):
                request(peer, origin, path, status=404)
            request(
                peer,
                origin,
                document + "/archive",
                method="POST",
                status=404,
                csrf=identity["csrf"],
            )
            request(peer, origin, document, method="DELETE", status=404, csrf=identity["csrf"])
            assert request(peer, origin, "/jobs")["total"] == 0
            assert (request(peer, origin, "/profile") or {}).get("city") != "Berlin"
            assert request(owner, origin, document)["id"] == identifier
    finally:
        request(owner, origin, document, method="DELETE", status=204, csrf=csrf)


def extract_document(context, origin, csrf):
    if not request(context, origin, "/status")["worker"]:
        raise PrerequisiteUnavailable("The candidate worker is unavailable. Check its heartbeat.")
    content = synthetic_pdf()
    identifier = upload(
        context, origin, csrf, "synthetic-extraction.pdf", "application/pdf", content
    )["id"]
    path = f"/profile/documents/{identifier}"
    try:
        request(context, origin, path + "/process", status=202, method="POST", data={}, csrf=csrf)
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            document = request(context, origin, path)
            if document["status"] in {"extracted", "failed", "unreadable"}:
                break
            time.sleep(1)
        assert document["status"] == "extracted", (
            "The synthetic PDF did not reach extracted status."
        )
        text = request(context, origin, path + "/text")
        assert "Synthetic QA certificate" in text["pages"][0]["text"]
        original = context.request.get(
            origin + "/api/v1" + path + "/download", max_redirects=0, timeout=10000
        )
        assert original.ok and original.body() == content
    finally:
        # A queued or running task can retain the original. Never force-delete it.
        context.request.delete(
            origin + "/api/v1" + path,
            headers={"origin": origin, "x-csrf-token": csrf},
            max_redirects=0,
            timeout=10000,
        )


class SessionCheckFailed(AssertionError):
    def __init__(self, step, expected, actual, *, classification="application assertion"):
        super().__init__(step)
        self.diagnostic = {
            "step": step,
            "expected": expected,
            "detail": actual,
            "classification": classification,
        }


def browser_step(step, expected, operation):
    try:
        operation()
    except SessionCheckFailed:
        raise
    except (AssertionError, BrowserError):
        raise SessionCheckFailed(
            step,
            expected,
            "Browser did not reach the expected interaction or page state.",
            classification="browser expectation failure",
        ) from None


def assert_session_state(step, actor, field, expected):
    value = actor.get(field) if isinstance(actor, dict) else None
    if value is not True and value is not False and value not in ("admin", "user"):
        value = "missing or unexpected"
    if type(value) is not type(expected) or value != expected:
        raise SessionCheckFailed(step, f"{field}: {expected}", f"{field}: {value}")


def session_cookie(context, origin, step):
    cookies = [cookie for cookie in context.cookies(origin) if cookie["name"] == "cp_session"]
    if len(cookies) != 1:
        raise SessionCheckFailed(
            step, "Exactly one session cookie.", f"Session cookies found: {len(cookies)}."
        )
    return cookies


def session_check(page, origin, account):
    context = page.context

    def sign_in():
        page.goto(origin + "/login", wait_until="domcontentloaded")
        page.get_by_label("Email address").fill(account[0])
        page.get_by_label("Password", exact=True).fill(account[1])
        with page.expect_response(
            lambda response: (
                response.url == origin + "/api/v1/auth/login" and response.request.method == "POST"
            )
        ) as submitted:
            page.get_by_role("button", name="Sign in").click()
        status = submitted.value.status
        if status != 200:
            raise SessionCheckFailed("temporary-login", "HTTP 200", f"HTTP {status}")

    def check_form():
        expect(page.get_by_role("heading", name="Secure your account")).to_be_visible()

    browser_step("temporary-login", "Temporary credentials can be entered and submitted.", sign_in)
    browser_step("password-change-required", "Mandatory password change form visible.", check_form)
    initial = request(context, origin, "/auth/me", step="temporary-session")
    assert_session_state("password-change-required", initial, "must_change_password", True)
    previous = session_cookie(context, origin, "temporary-session-cookie")

    def change_password():
        page.get_by_label("Current password").fill(account[1])
        page.get_by_label("New password").fill(secrets.token_urlsafe(32))
        with page.expect_response(
            lambda response: (
                response.url == origin + "/api/v1/auth/change-password"
                and response.request.method == "POST"
            )
        ) as submitted:
            page.get_by_role("button", name="Change password").click()
        status = submitted.value.status
        if status != 200:
            raise SessionCheckFailed("password-change-submit", "HTTP 200", f"HTTP {status}")

    browser_step("password-change-submit", "Password change response completes.", change_password)
    browser_step(
        "dashboard-ready",
        "Guided setup visible after password replacement.",
        lambda: expect(
            page.get_by_role("heading", name="Your profile", exact=True)
        ).to_be_visible(),
    )
    actor = request(context, origin, "/auth/me", step="new-session")
    assert_session_state("workspace-role", actor, "role", "admin")
    assert_session_state("password-change-state", actor, "must_change_password", False)
    assert_session_state("platform-role", actor, "platform_admin", False)
    request(context, origin, "/admin/qa", status=403, step="admin-access-denied")
    csrf = actor.get("csrf")
    if not isinstance(csrf, str) or not csrf:
        raise SessionCheckFailed(
            "session-csrf", "New session CSRF token available.", "Token absent or malformed."
        )
    with closing(context.browser.new_context(service_workers="block")) as previous_session:
        previous_session.add_cookies(previous)
        request(previous_session, origin, "/auth/me", status=401, step="previous-session-revoked")
        previous_session.clear_cookies()
        previous_session.add_cookies(session_cookie(context, origin, "new-session-cookie"))
        request(
            context,
            origin,
            "/auth/logout",
            status=204,
            method="POST",
            csrf=csrf,
            step="logout",
        )
        request(context, origin, "/auth/me", status=401, step="session-revoked")
        request(previous_session, origin, "/auth/me", status=401, step="server-session-revoked")


def request(
    context,
    origin,
    path,
    *,
    status=200,
    method="GET",
    data=None,
    csrf=None,
    request_origin=None,
    step=None,
):
    headers = {"origin": request_origin or origin}
    if csrf:
        headers["x-csrf-token"] = csrf
    try:
        response = context.request.fetch(
            origin + "/api/v1" + path,
            method=method,
            data=data,
            headers=headers,
            max_redirects=0,
            timeout=10000,
        )
        if response.status != status:
            if step:
                raise SessionCheckFailed(step, f"HTTP {status}", f"HTTP {response.status}")
            raise AssertionError(f"Expected HTTP {status}, received HTTP {response.status}")
        return response.json() if status != 204 else None
    except (BrowserError, ValueError):
        if not step:
            raise
        raise SessionCheckFailed(
            step,
            f"HTTP {status} with the expected response",
            "The API response was unavailable or unreadable.",
            classification="browser or environment failure",
        ) from None


def login(page, origin, account):
    page.goto(origin + "/login", wait_until="domcontentloaded")
    page.get_by_label("Email address").fill(account[0])
    page.get_by_label("Password", exact=True).fill(account[1])
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="Home", exact=True)).to_be_visible()


def scenario(key, page, origin, accounts):
    context = page.context
    if key == "runtime":
        page.set_content("<title>JobRovo QA</title>", timeout=5000)
        assert page.title() == "JobRovo QA"
        return
    if key == "invalid-login":
        response = request(
            context,
            origin,
            "/auth/login",
            status=401,
            method="POST",
            data={"email": accounts["user"][0], "password": "incorrect-synthetic-password"},
        )
        assert response["error"]["code"] == "invalid_credentials"
        request(context, origin, "/auth/me", status=401)
        return
    if key == "health":
        assert request(context, origin, "/health/ready")["status"] == "ready"
        return
    if key == "signin":
        page.goto(origin + "/profile")
        expect(page).to_have_url(origin + "/login")
        expect(page.get_by_role("button", name="Sign in")).to_be_visible()
        request(context, origin, "/profile", status=401)
        return
    if key == "session":
        session_check(page, origin, accounts["admin"])
        return
    if not any(cookie["name"] == "cp_session" for cookie in context.cookies(origin)):
        login(page, origin, accounts["user"])
    else:
        page.goto(origin + "/", wait_until="domcontentloaded")
    actor = request(context, origin, "/auth/me")
    csrf = actor["csrf"]
    if key == "roles":
        assert actor["role"] == "user" and actor["platform_admin"] is False
        for path in (
            "/admin/qa",
            "/platform/users",
            "/platform/providers",
            "/integrations/ai/provider",
        ):
            request(context, origin, path, status=403)
    elif key == "csrf":
        request(context, origin, "/profile", method="PUT", status=403, data={})
        request(context, origin, "/profile", method="PUT", status=403, data={}, csrf="invalid")
        request(
            context,
            origin,
            "/profile",
            method="PUT",
            status=403,
            data={},
            csrf=csrf,
            request_origin="https://qa-untrusted.example",
        )
    elif key == "isolation":
        isolation(page, origin, accounts, csrf)
    elif key == "document-extraction":
        extract_document(context, origin, csrf)
    elif key == "profile":
        payload = {
            "display_name": "QA Candidate",
            "city": "Berlin",
            "country": "DE",
            "locale": "en",
            "timezone": "Europe/Berlin",
            "description": "Synthetic QA candidate",
        }
        request(context, origin, "/profile", method="PUT", data=payload, csrf=csrf)
        assert request(context, origin, "/profile")["city"] == "Berlin"
    elif key == "mobile":
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="Open navigation").click()
        expect(page.get_by_role("dialog", name="Workspace navigation")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("button", name="Open navigation")).to_be_focused()
        page.get_by_label("Account menu", exact=True).click()
        page.get_by_role("button", name="Dark").click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    elif key == "discovery":
        ids = [
            request(
                context,
                origin,
                "/jobs/import-description",
                status=201,
                method="POST",
                data=JOB,
                csrf=csrf,
            )["job_id"]
            for _ in range(2)
        ]
        assert ids[0] == ids[1]
        assert request(context, origin, "/jobs?q=Synthetic%20QA&city=Berlin")["total"] == 1
    elif key == "assessment-policy":
        request(
            context,
            origin,
            "/assessments/settings",
            method="PUT",
            status=422,
            data={"automatic": True, "consent": False},
            csrf=csrf,
        )
        request(
            context,
            origin,
            "/assessments/settings",
            method="PUT",
            status=422,
            data={"batch_size": 21},
            csrf=csrf,
        )
        request(
            context,
            origin,
            "/assessments/settings",
            method="PUT",
            data={"batch_size": 20},
            csrf=csrf,
        )
        assert request(context, origin, "/assessments/settings")["batch_size"] == 20
    elif key == "cv-validation":
        request(context, origin, "/profile/cv", method="POST", status=422, csrf=csrf)
        assert request(context, origin, "/profile/cv/versions") == []
    elif key == "candidate-documents":
        upload(context, origin, csrf, "invalid.png", "image/png", b"invalid", status=415)
        first = upload(context, origin, csrf, "synthetic-qa.png", "image/png", PNG)
        repeat = upload(context, origin, csrf, "synthetic-qa.png", "image/png", PNG)
        identifier = first["id"]
        assert repeat == {"id": identifier, "duplicate": True}
        path = f"/profile/documents/{identifier}"
        assert request(context, origin, path)["category"] == "other"
        request(
            context,
            origin,
            path + "/process",
            method="POST",
            status=422,
            data={"use_ai": True, "consent": False},
            csrf=csrf,
        )
        request(context, origin, path + "/archive", method="POST", csrf=csrf)
        assert request(context, origin, path)["status"] == "archived"
        request(context, origin, path, method="DELETE", status=204, csrf=csrf)
        request(context, origin, path, status=404)
    elif key == "worker-status":
        status = request(context, origin, "/status")
        if status["scheduler"] is None:
            raise PrerequisiteUnavailable("The scheduler is disabled for this deployment.")
        assert status["worker"] is True and status["scheduler"] is True
    elif key == "analytics":
        report = request(context, origin, "/recruitment/analytics?days=30")
        assert report["real"]["submitted"] == report["fixture"]["submitted"] == 0
    else:
        raise ValueError("No implementation for planned scenario")


def execute(row, accounts, root, select_run, update):
    origin = row.origin
    expected = urlsplit(origin)
    results = row.results
    candidate_cookies = []
    with sync_playwright() as playwright:
        stage("chromium-launch")
        browser = launch(playwright)
        stage("browser-scenarios")
        for item in results:
            if item["status"] == "BLOCKED":
                continue
            with engine.begin() as db:
                if select_run(db, row.id).status != "running":
                    break
                item.update(status="RUNNING", started_at=now().isoformat())
                update(db, row.id, results=results)
            started = time.monotonic()
            context = browser.new_context(service_workers="block")
            reuse_candidate = item["id"] not in {
                "signin",
                "session",
                "health",
                "runtime",
                "invalid-login",
            }
            if reuse_candidate and candidate_cookies:
                context.add_cookies(candidate_cookies)
            restrict(context, origin)
            page = context.new_page()
            page.set_default_timeout(10000)
            page.set_default_navigation_timeout(15000)
            console_errors = []
            failed_requests = []
            page.on(
                "console",
                lambda message, entries=console_errors: (
                    entries.append(1) if message.type == "error" else None
                ),
            )
            page.on("requestfailed", lambda _, entries=failed_requests: entries.append(1))
            try:
                scenario(item["id"], page, origin, accounts)
                item["status"] = "PASS"
            except PrerequisiteUnavailable as error:
                item.update(
                    status="BLOCKED", detail=str(error), classification="environment failure"
                )
            except (AssertionError, BrowserError, KeyError, ValueError, TypeError) as error:
                classification = (
                    "application assertion"
                    if isinstance(error, AssertionError)
                    else "browser or environment failure"
                    if isinstance(error, BrowserError)
                    else "test implementation defect"
                )
                item.update(
                    status="FAIL",
                    classification=classification,
                    severity="critical"
                    if item["id"] == "isolation" and isinstance(error, AssertionError)
                    else "major",
                    expected=item["title"],
                    detail=f"Check did not complete ({type(error).__name__}).",
                    reproduce=f"Run the {item['module']} module against the same deployment.",
                )
                if isinstance(error, SessionCheckFailed):
                    item.update(error.diagnostic)
                elif isinstance(error, AssertionError) and re.fullmatch(
                    r"Expected HTTP \d{3}, received HTTP \d{3}", str(error)
                ):
                    item["detail"] = str(error)
                if urlsplit(page.url)[:2] == expected[:2]:
                    try:
                        path = root / str(row.id)
                        path.mkdir(mode=0o700, exist_ok=True)
                        page.screenshot(
                            path=path / f"{item['id']}.png",
                            mask=[page.locator("input, textarea, [contenteditable]")],
                            timeout=3000,
                        )
                        item["screenshot"] = True
                    except (BrowserError, OSError):
                        item["screenshot"] = False
            finally:
                item.update(
                    console_errors=len(console_errors), failed_requests=len(failed_requests)
                )
                if reuse_candidate:
                    candidate_cookies = context.cookies(origin)
                context.close()
            item.update(
                duration_ms=round((time.monotonic() - started) * 1000),
                finished_at=now().isoformat(),
                runner_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            )
            with engine.begin() as db:
                if select_run(db, row.id).status == "running":
                    update(db, row.id, results=results)
