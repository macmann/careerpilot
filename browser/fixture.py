"""Private, controlled application portal and deterministic Chromium executor."""

import asyncio
import hashlib
import hmac
import json
import os
import re
import sqlite3
from contextlib import closing
from html import escape
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from playwright.async_api import async_playwright
from pydantic import EmailStr

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
origin = "http://127.0.0.1:8090"
parallel = asyncio.Semaphore(1)
secret = os.environ["APP_SECRET_KEY"]
database = Path(os.getenv("FIXTURE_RECEIPTS", "/data/receipts.sqlite3"))
headed = os.getenv("APPLICATION_BROWSER_HEADED", "false").lower() == "true"
max_file = 20 * 1024**2
media = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def authenticate(request: Request):
    if not hmac.compare_digest(request.headers.get("authorization", ""), f"Bearer {secret}"):
        raise HTTPException(403, "Private fixture service")


Private = Annotated[None, Depends(authenticate)]
Vacancy = Annotated[str, Form(pattern=r"^[a-zA-Z0-9_-]{1,60}$")]
CV = Annotated[UploadFile, File()]
Letter = Annotated[UploadFile | None, File()]
FullName = Annotated[str, Form(min_length=1, max_length=250)]
Email = Annotated[EmailStr, Form()]
Available = Annotated[bool, Form()]


def connect():
    database.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS receipts "
        "(execution TEXT PRIMARY KEY, vacancy TEXT NOT NULL, payload TEXT NOT NULL, receipt TEXT NOT NULL)"
    )
    return conn


async def file_data(upload):
    payload = await upload.read(max_file + 1)
    if not payload or len(payload) > max_file or upload.content_type not in media:
        raise HTTPException(422, "A supported document within the size limit is required")
    return payload


def save_receipt(execution, vacancy, fingerprints):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT vacancy, payload, receipt FROM receipts WHERE execution = ?", (str(execution),)
        ).fetchone()
        payload = ":".join(fingerprints)
        if row and row[:2] != (vacancy, payload):
            raise HTTPException(409, "Execution ID was used for different content")
        confirmation = row[2] if row else str(uuid4())
        if not row:
            db.execute(
                "INSERT INTO receipts VALUES (?, ?, ?, ?)",
                (str(execution), vacancy, payload, confirmation),
            )
    return receipt_view(execution, vacancy, fingerprints[:-1], confirmation)


def receipt_view(execution, vacancy, hashes, confirmation):
    return {
        "confirmation": confirmation,
        "execution_id": str(execution),
        "vacancy": vacancy,
        "artifact_sha256": hashes,
    }


def lookup(execution):
    with closing(connect()) as db:
        row = db.execute(
            "SELECT vacancy, payload, receipt FROM receipts WHERE execution = ?", (str(execution),)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Confirmation not found")
    return receipt_view(execution, row[0], row[1].split(":")[:-1], row[2])


@app.get("/v1/receipts/{execution_id}")
def find_receipt(execution_id: UUID, _: Private):
    return lookup(execution_id)


async def receive(execution, vacancy, cv, letter, fields):
    payloads = [await file_data(cv)]
    if letter:
        payloads.append(await file_data(letter))
    fingerprints = [hashlib.sha256(data).hexdigest() for data in payloads]
    fingerprints.append(hashlib.sha256(json.dumps(fields).encode()).hexdigest())
    return save_receipt(execution, vacancy, fingerprints)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/v1/apply")
async def api_apply(
    execution_id: Annotated[UUID, Form()],
    vacancy: Vacancy,
    full_name: FullName,
    email: Email,
    interview_available: Available,
    cv: CV,
    _: Private,
    letter: Letter = None,
):
    if vacancy.startswith("auth-"):
        raise HTTPException(403, "This fixture requires a browser sign-in")
    return await receive(execution_id, vacancy, cv, letter, [full_name, email, interview_available])


def fixture_auth_cookie(vacancy):
    return hmac.new(
        secret.encode(), f"fixture-login:{vacancy}".encode(), hashlib.sha256
    ).hexdigest()


def fixture_authenticated(request, vacancy):
    return hmac.compare_digest(
        request.cookies.get("fixture_login", ""), fixture_auth_cookie(vacancy)
    )


@app.post("/fixture-login/{vacancy}")
def fixture_login(vacancy: str, password: Annotated[str, Form(max_length=100)], _: Private):
    if not re.fullmatch(r"auth-[A-Za-z0-9_-]{1,55}", vacancy) or password != "fixture-demo":
        raise HTTPException(403, "Use the supplied synthetic fixture password")
    response = RedirectResponse(f"/jobs/{vacancy}", status_code=303)
    response.set_cookie(
        "fixture_login",
        fixture_auth_cookie(vacancy),
        max_age=3600,
        httponly=True,
        samesite="strict",
    )
    return response


@app.get("/jobs/{vacancy}", response_class=HTMLResponse)
def form(vacancy: str, request: Request, _: Private):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", vacancy):
        raise HTTPException(404)
    if vacancy.startswith("auth-") and not fixture_authenticated(request, vacancy):
        return f"""<!doctype html><title>Fixture sign-in</title><h1>Fixture sign-in</h1>
<p>Use the synthetic password fixture-demo.</p>
<form action="/fixture-login/{escape(vacancy)}" method="post">
<label>Fixture password <input type="password" name="password" autofocus required></label>
<button>Sign in</button></form>"""
    return f"""<!doctype html><html lang="en"><title>Controlled application portal</title>
<h1>Controlled application portal</h1>
<form action="/received" method="post" enctype="multipart/form-data">
<input name="vacancy" type="hidden" value="{escape(vacancy)}">
<label>Execution reference <input name="execution_id" required></label>
<label>Full name <input name="full_name" required></label>
<label>Email <input name="email" type="email" required></label>
<label>Are you available for a follow-up interview?
<select name="interview_available" required><option value="">Choose one</option><option value="true">Yes</option>
<option value="false">No</option></select></label>
<label>CV <input name="cv" type="file" required></label>
<label>Cover letter <input name="letter" type="file"></label>
<button type="submit">Submit fixture application</button>
</form></html>"""


@app.post("/received", response_class=HTMLResponse)
async def browser_receive(
    execution_id: Annotated[UUID, Form()],
    vacancy: Vacancy,
    full_name: FullName,
    email: Email,
    interview_available: Available,
    cv: CV,
    request: Request,
    _: Private,
    letter: Letter = None,
):
    if vacancy.startswith("auth-") and not fixture_authenticated(request, vacancy):
        raise HTTPException(403, "Fixture authentication is required")
    receipt = await receive(
        execution_id,
        vacancy,
        cv,
        letter if letter and letter.filename else None,
        [full_name, email, interview_available],
    )
    return (
        "<!doctype html><html lang='en'><title>Fixture confirmation</title>"
        "<h1>Fixture application received</h1><output aria-label='Confirmation'>"
        f"{receipt['confirmation']}</output></html>"
    )


@app.post("/v1/browser-apply")
async def browser_apply(
    execution_id: Annotated[UUID, Form()],
    vacancy: Vacancy,
    full_name: FullName,
    email: Email,
    interview_available: Available,
    cv: CV,
    _: Private,
    letter: Letter = None,
    profile_id: Annotated[UUID | None, Form()] = None,
):
    async def upload(field):
        return {
            "name": Path(field.filename or "document").name,
            "mimeType": field.content_type,
            "buffer": await file_data(field),
        }

    cv_data = await upload(cv)
    letter_data = await upload(letter) if letter else None
    if parallel.locked():
        raise HTTPException(503, "The fixture browser is busy")
    async with parallel, asyncio.timeout(22), async_playwright() as playwright:
        launch = {"headless": not headed, "executable_path": "/usr/bin/chromium"}
        context_options = {
            "service_workers": "block",
            "accept_downloads": False,
            "extra_http_headers": {"Authorization": f"Bearer {secret}"},
        }
        browser = None
        if vacancy.startswith("auth-"):
            directory = Path("/data/profiles") / str(profile_id)
            if profile_id is None or not directory.is_dir():
                raise HTTPException(409, "fixture_authentication_required")
            context = await playwright.chromium.launch_persistent_context(
                str(directory),
                **launch,
                **context_options,
            )
        else:
            browser = await playwright.chromium.launch(**launch)
            context = await browser.new_context(**context_options)
        try:
            page = await context.new_page()
            page.set_default_timeout(5000)

            async def restrict(route):
                request = route.request
                allowed = {("GET", f"{origin}/jobs/{vacancy}"), ("POST", f"{origin}/received")}
                if (request.method, request.url) in allowed:
                    await route.continue_()
                else:
                    await route.abort()

            await context.route("**/*", restrict)
            await page.goto(f"{origin}/jobs/{vacancy}", wait_until="domcontentloaded")
            if (
                vacancy.startswith("auth-")
                and not await page.get_by_role(
                    "heading",
                    name="Controlled application portal",
                ).count()
            ):
                raise HTTPException(409, "fixture_authentication_required")
            await page.get_by_label("Execution reference").fill(str(execution_id))
            await page.get_by_label("Full name").fill(full_name)
            await page.get_by_label("Email").fill(email)
            await page.get_by_label("Are you available for a follow-up interview?").select_option(
                "true" if interview_available else "false",
            )
            await page.get_by_label("CV", exact=True).set_input_files(cv_data)
            if letter_data:
                await page.get_by_label("Cover letter").set_input_files(letter_data)
            await page.get_by_role("button", name="Submit fixture application", exact=True).click()
            await page.get_by_role("heading", name="Fixture application received").wait_for()
            reference = await page.get_by_label("Confirmation").inner_text()
            receipt = lookup(execution_id)
            if receipt["confirmation"] != str(UUID(reference)) or receipt["vacancy"] != vacancy:
                raise HTTPException(502, "Inconsistent fixture confirmation")
            return receipt
        finally:
            await context.close()
            if browser:
                await browser.close()


def register_review_routes():
    from adaptive import router as adaptive_router
    from review import router

    app.include_router(adaptive_router)

    app.include_router(router)


register_review_routes()
