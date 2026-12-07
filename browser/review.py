"""One private, lease-bound fixture browser for viewing and candidate input."""

import asyncio
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from fixture import Private, headed, origin, parallel, secret
from playwright.async_api import BrowserContext, Page, Playwright, async_playwright
from pydantic import BaseModel, Field

router = APIRouter(prefix="/v1/session")
profiles = Path("/data/profiles")
mutex = asyncio.Lock()


class Destination(BaseModel):
    vacancy: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,60}$")


class Input(BaseModel):
    x: int | None = Field(default=None, ge=0, lt=1100)
    y: int | None = Field(default=None, ge=0, lt=720)
    text: str | None = Field(default=None, min_length=1, max_length=250)
    key: Literal["Tab", "Enter", "Backspace", "Escape", "ArrowDown", "ArrowUp"] | None = None


@dataclass
class Session:
    identifier: UUID
    playwright: Playwright
    context: BrowserContext
    page: Page
    state: str
    expiry: asyncio.Task | None = None


active: Session | None = None


async def close():
    global active
    item, active = active, None
    if not item:
        return
    if item.expiry and item.expiry != asyncio.current_task():
        item.expiry.cancel()
    try:
        try:
            await item.context.close()
        finally:
            await item.playwright.stop()
    finally:
        parallel.release()


async def expire(identifier):
    await asyncio.sleep(600)
    async with mutex:
        if active and active.identifier == identifier:
            await close()


def current(identifier):
    if not active or active.identifier != identifier:
        raise HTTPException(404, "Session not open")
    return active


@router.post("/{identifier}/start")
async def start(identifier: UUID, data: Destination, _: Private):
    global active
    async with mutex:
        if active or parallel.locked():
            raise HTTPException(409, "Browser worker is busy")
        await parallel.acquire()
        playwright = None
        context = None
        try:
            async with asyncio.timeout(9):
                playwright = await async_playwright().start()
                directory = profiles / str(identifier)
                directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                context = await playwright.chromium.launch_persistent_context(
                    str(directory),
                    executable_path="/usr/bin/chromium",
                    headless=not headed,
                    viewport={"width": 1100, "height": 720},
                    accept_downloads=False,
                    service_workers="block",
                    extra_http_headers={"Authorization": f"Bearer {secret}"},
                )
                url = f"{origin}/jobs/{data.vacancy}"
                page = context.pages[0]

                async def policy(route):
                    if route.request.method == "GET" and route.request.url == url:
                        await route.continue_()
                    else:
                        await route.abort()

                await context.route("**/*", policy)
                await page.goto(url, wait_until="domcontentloaded")
                await page.get_by_role("heading", name="Controlled application portal").wait_for()
        except BaseException:
            try:
                if context:
                    await context.close()
                if playwright:
                    await playwright.stop()
            finally:
                parallel.release()
            raise
        active = Session(identifier, playwright, context, page, "observing")
        active.expiry = asyncio.create_task(expire(identifier))
    return {"state": "observing"}


@router.get("/{identifier}/frame")
async def frame(identifier: UUID, _: Private):
    async with mutex:
        item = current(identifier)
        image = await item.page.screenshot(timeout=2500)
    return Response(image, media_type="image/png")


@router.post("/{identifier}/input")
async def send_input(identifier: UUID, data: Input, _: Private):
    async with mutex:
        item = current(identifier)
        if item.state != "takeover":
            raise HTTPException(409, "Human control is not active")
        if data.x is not None and data.y is not None:
            await item.page.mouse.click(data.x, data.y)
        elif data.text is not None:
            await item.page.keyboard.insert_text(data.text)
        elif data.key:
            await item.page.keyboard.press(data.key)
        else:
            raise HTTPException(422, "A click, text or key is required")
    return {"accepted": True}


@router.post("/{identifier}/{command}")
async def control(
    identifier: UUID, command: Literal["stop", "pause", "takeover", "resume"], _: Private
):
    async with mutex:
        if command == "stop" and (not active or active.identifier != identifier):
            return {"state": "stopped"}
        item = current(identifier)
        if command == "stop":
            await close()
            return {"state": "stopped"}
        item.state = {"pause": "paused", "takeover": "takeover", "resume": "observing"}[command]
        return {"state": item.state}


@router.delete("/{identifier}/profile")
async def delete_profile(identifier: UUID, _: Private):
    async with mutex:
        if active and active.identifier == identifier:
            raise HTTPException(409, "Stop the browser before clearing its profile")
        directory = profiles / str(identifier)
        if directory.exists():
            shutil.rmtree(directory)
    return {"deleted": True}
