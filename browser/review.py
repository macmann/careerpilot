"""One private, lease-bound fixture browser for viewing and candidate input."""

import asyncio
import hmac
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, WebSocket, WebSocketDisconnect
from fixture import Private, origin, parallel, secret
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
    vacancy: str
    expiry: asyncio.Task | None = None
    stream: asyncio.subprocess.Process | None = None


active: Session | None = None


async def close():
    global active
    item, active = active, None
    if not item:
        return
    if item.expiry and item.expiry != asyncio.current_task():
        item.expiry.cancel()
    try:
        await stop_stream(item)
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
                    headless=False,
                    args=["--kiosk", "--window-size=1280,800"],
                    env={
                        key: os.environ[key]
                        for key in ("HOME", "PATH", "DISPLAY", "XAUTHORITY", "LANG")
                        if key in os.environ
                    },
                    viewport={"width": 1280, "height": 800},
                    accept_downloads=False,
                    service_workers="block",
                    extra_http_headers={"Authorization": f"Bearer {secret}"},
                )
                url = f"{origin}/jobs/{data.vacancy}"
                page = context.pages[0]

                async def policy(route):
                    method = route.request.method
                    login = (
                        data.vacancy.startswith("auth-")
                        and active is not None
                        and (
                            active.identifier == identifier
                            and active.state == "takeover"
                            and method == "POST"
                            and route.request.url == f"{origin}/fixture-login/{data.vacancy}"
                        )
                    )
                    if (method == "GET" and route.request.url == url) or login:
                        await route.continue_()
                    else:
                        await route.abort()

                await context.route("**/*", policy)
                await page.goto(url, wait_until="domcontentloaded")
                await page.get_by_role("heading").first.wait_for()
        except BaseException:
            try:
                if context:
                    await context.close()
                if playwright:
                    await playwright.stop()
            finally:
                parallel.release()
            raise
        active = Session(identifier, playwright, context, page, "observing", data.vacancy)
        active.expiry = asyncio.create_task(expire(identifier))
    return {"state": "observing"}


@router.get("/{identifier}/frame")
async def frame(identifier: UUID, _: Private):
    async with mutex:
        item = current(identifier)
        if item.vacancy.startswith("auth-"):
            raise HTTPException(403, "Use Live Browser for fixture sign-in")
        image = await item.page.screenshot(timeout=2500)
    return Response(image, media_type="image/png")


@router.post("/{identifier}/input")
async def send_input(identifier: UUID, data: Input, _: Private):
    async with mutex:
        item = current(identifier)
        if item.vacancy.startswith("auth-"):
            raise HTTPException(403, "Use Live Browser for fixture sign-in")
        if item.state != "takeover" or item.stream is not None:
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
        await stop_stream(item)
        authenticated = False
        if command == "resume" and item.vacancy.startswith("auth-"):
            authenticated = item.page.url == f"{origin}/jobs/{item.vacancy}" and bool(
                await item.page.get_by_role("heading", name="Controlled application portal").count()
            )
        item.state = {"pause": "paused", "takeover": "takeover", "resume": "observing"}[command]
        return {"state": item.state, "authenticated": authenticated}


@router.delete("/{identifier}/profile")
async def delete_profile(identifier: UUID, _: Private):
    async with mutex:
        if parallel.locked():
            raise HTTPException(409, "Wait for the browser worker to become idle before clearing a profile")
        async with parallel:
            directory = profiles / str(identifier)
            if directory.exists():
                shutil.rmtree(directory)
    return {"deleted": True}


async def stop_stream(item):
    process, item.stream = item.stream, None
    if process and process.returncode is None:
        try:
            process.terminate()
            await asyncio.wait_for(process.wait(), timeout=2)
        except TimeoutError:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
        except ProcessLookupError:
            await process.wait()


async def open_vnc(process):
    for _ in range(40):
        if process.returncode is not None:
            break
        try:
            return await asyncio.open_connection("127.0.0.1", 5900)
        except OSError:
            await asyncio.sleep(0.1)
    raise OSError("Private VNC listener unavailable")


@router.websocket("/{identifier}/stream/{mode}")
async def stream(identifier: UUID, mode: Literal["observe", "control"], socket: WebSocket):
    if not hmac.compare_digest(socket.headers.get("authorization", ""), f"Bearer {secret}"):
        await socket.close(code=1008)
        return
    async with mutex:
        item = active
        permitted = {"observing", "paused"} if mode == "observe" else {"takeover"}
        if not item or item.identifier != identifier or item.state not in permitted or item.stream:
            await socket.close(code=1008)
            return
        flags = ["-viewonly"] if mode == "observe" else []
        process = await asyncio.create_subprocess_exec(
            "/usr/bin/x11vnc",
            "-display",
            os.environ["DISPLAY"],
            "-localhost",
            "-no6",
            "-rfbport",
            "5900",
            "-once",
            "-nopw",
            "-nosel",
            "-noprimary",
            "-noclipboard",
            "-input",
            "KMB",
            *flags,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        item.stream = process
    output = None
    try:
        reader, output = await open_vnc(process)
        await socket.accept()

        async def transmit():
            while data := await reader.read(65536):
                await socket.send_bytes(data)

        async def receive():
            while True:
                data = await socket.receive_bytes()
                if len(data) > 65536:
                    return
                output.write(data)
                await output.drain()

        tasks = [asyncio.create_task(transmit()), asyncio.create_task(receive())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    except (OSError, WebSocketDisconnect):
        pass
    finally:
        if output:
            output.close()
        async with mutex:
            if active is item and item.stream is process:
                await stop_stream(item)
        try:
            await socket.close()
        except (RuntimeError, WebSocketDisconnect):
            pass
