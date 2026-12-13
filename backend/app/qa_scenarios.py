"""Fixed scenarios using normal Playwright sessions and the deployed public API."""

import re
import resource
import secrets
import time
from base64 import b64decode
from urllib.parse import urlsplit

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import expect, sync_playwright

from app.db import engine, now
from app.qa_runtime import launch, stage

BLOCKED = {
    "integrations": "Live QA credentials, spending limits and recipient authorization are unavailable.",
    "applications": "A production-safe document provider and submission fixture are unavailable.",
    "assessment": "An authorized deterministic assessment provider is unavailable on the target.",
    "operations": "Scheduler mutations and diagnostic jobs share production infrastructure.",
}


def request(context, origin, path, *, status=200, method="GET", data=None, csrf=None):
    headers = {"origin": origin}
    if csrf:
        headers["x-csrf-token"] = csrf
    response = context.request.fetch(
        origin + "/api/v1" + path,
        method=method,
        data=data,
        headers=headers,
        max_redirects=0,
        timeout=10000,
    )
    if response.status != status:
        raise AssertionError(f"Expected HTTP {status}, received HTTP {response.status}")
    return response.json() if status != 204 else None


def login(page, origin, account, *, temporary=False):
    page.goto(origin + "/login", wait_until="domcontentloaded")
    page.get_by_label("Email address").fill(account[0])
    page.get_by_label("Password", exact=True).fill(account[1])
    page.get_by_role("button", name="Sign in").click()
    if temporary:
        expect(page.get_by_role("heading", name="Secure your account")).to_be_visible()
        page.get_by_label("Current password").fill(account[1])
        page.get_by_label("New password").fill(secrets.token_urlsafe(32))
        page.get_by_role("button", name="Change password").click()
    expect(page.get_by_role("heading", name="Dashboard", exact=True)).to_be_visible()


def scenario(key, page, origin, accounts):
    context = page.context
    if key == "health":
        assert request(context, origin, "/health/ready")["status"] == "ready"
        return
    if key == "signin":
        page.goto(origin + "/profile")
        expect(page).to_have_url(origin + "/login")
        expect(page.get_by_role("button", name="Sign in")).to_be_visible()
        request(context, origin, "/profile", status=401)
        return
    if key == "session" or not any(
        cookie["name"] == "cp_session" for cookie in context.cookies(origin)
    ):
        login(
            page,
            origin,
            accounts["admin" if key == "session" else "user"],
            temporary=key == "session",
        )
    else:
        page.goto(origin + "/", wait_until="domcontentloaded")
    actor = request(context, origin, "/auth/me")
    csrf = actor["csrf"]
    if key == "session":
        assert actor["role"] == "admin" and actor["must_change_password"] is False
        assert actor["platform_admin"] is False
        request(context, origin, "/admin/qa", status=403)
        request(context, origin, "/auth/logout", status=204, method="POST", csrf=csrf)
        request(context, origin, "/auth/me", status=401)
    elif key == "roles":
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
        page.get_by_label("Theme", exact=True).click()
        page.get_by_role("button", name="Dark").click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    elif key == "discovery":
        payload = {
            "title": "Synthetic QA Analyst",
            "employer": "QA Example",
            "city": "Berlin",
            "country": "DE",
            "description": "Synthetic role for workspace-isolated QA.",
        }
        ids = [
            request(
                context,
                origin,
                "/jobs/import-description",
                status=201,
                method="POST",
                data=payload,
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
        target = origin + "/api/v1/profile/documents"
        headers = {"origin": origin, "x-csrf-token": csrf}
        image = b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAFElEQVR4nGP8//8/AwwwMSAB3BwAlm4DBfIlvvkAAAAASUVORK5CYII="
        )
        invalid = context.request.post(
            target,
            headers=headers,
            multipart={
                "file": {"name": "invalid.png", "mimeType": "image/png", "buffer": b"invalid"},
            },
        )
        assert invalid.status == 415
        upload = {"file": {"name": "synthetic-qa.png", "mimeType": "image/png", "buffer": image}}
        first = context.request.post(target, headers=headers, multipart=upload)
        duplicate = context.request.post(target, headers=headers, multipart=upload)
        assert first.status == duplicate.status == 201
        identifier = first.json()["id"]
        assert duplicate.json() == {"id": identifier, "duplicate": True}
        path = f"/profile/documents/{identifier}"
        assert request(context, origin, path)["category"] == "other"
        request(
            context,
            origin,
            path + "/process",
            method="POST",
            status=409,
            data={"use_ai": True, "consent": True},
            csrf=csrf,
        )
        request(context, origin, path + "/archive", method="POST", csrf=csrf)
        assert request(context, origin, path)["status"] == "archived"
        request(context, origin, path, method="DELETE", status=204, csrf=csrf)
        request(context, origin, path, status=404)
    elif key == "worker-status":
        assert request(context, origin, "/status")["worker"] is True
    elif key == "analytics":
        report = request(context, origin, "/recruitment/analytics?days=30")
        assert report["real"]["submitted"] == report["fixture"]["submitted"] == 0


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
            with engine.begin() as db:
                if select_run(db, row.id).status != "running":
                    break
                item.update(status="RUNNING", started_at=now().isoformat())
                update(db, row.id, results=results)
            started = time.monotonic()
            if item["id"] in BLOCKED:
                item.update(status="BLOCKED", detail=BLOCKED[item["id"]])
            else:
                context = browser.new_context(service_workers="block")
                reuse_candidate = item["id"] not in {"signin", "session", "health"}
                if reuse_candidate and candidate_cookies:
                    context.add_cookies(candidate_cookies)
                context.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if urlsplit(route.request.url)[:2] == expected[:2]
                        else route.abort()
                    ),
                )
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
                except (AssertionError, BrowserError, KeyError, ValueError, TypeError) as error:
                    item.update(
                        status="FAIL",
                        severity="major",
                        expected=item["title"],
                        detail=f"Check did not complete ({type(error).__name__}).",
                        reproduce=f"Run the {item['module']} module against the same deployment.",
                    )
                    if isinstance(error, AssertionError) and re.fullmatch(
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
