"""One private, lease-bound fixture browser for viewing and candidate input."""

import asyncio
import hmac
import os
import shutil
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, WebSocket, WebSocketDisconnect
from fixture import Private, chromium_environment, origin, parallel, secret
from playwright.async_api import Page, async_playwright
from pydantic import BaseModel, Field

router = APIRouter(prefix="/v1/session")
profiles = Path("/data/profiles")
mutex = asyncio.Lock()


class Destination(BaseModel):
    profile_id: UUID | None = None
    max_session_seconds: int = Field(600, ge=60, le=600)
    idle_timeout_seconds: int = Field(600, ge=30, le=600)
    vacancy: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,60}$")


class Input(BaseModel):
    x: int | None = Field(default=None, ge=0, lt=1100)
    y: int | None = Field(default=None, ge=0, lt=720)
    text: str | None = Field(default=None, min_length=1, max_length=250)
    key: (
        Literal["Tab", "Enter", "Backspace", "Escape", "ArrowDown", "ArrowUp"] | None
    ) = None


@dataclass
class Session:
    identifier: UUID
    shutdown: Callable[[], Awaitable[None]]
    page: Page | None
    state: str
    vacancy: str
    expiry: asyncio.Task | None = None
    stream: asyncio.subprocess.Process | None = None
    requested: str | None = None
    automated: bool = False
    idle_timeout_seconds: int = 600
    last_connection: float = 0.0
    destination_current: Callable[[], Awaitable[bool]] | None = None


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
        await item.shutdown()
    finally:
        parallel.release()


async def expire(item, seconds=600):
    started = monotonic()
    item.last_connection = started
    while True:
        await asyncio.sleep(min(5, seconds, item.idle_timeout_seconds))
        async with mutex:
            if active is not item:
                return
            current_time = monotonic()
            disconnected = not item.stream or item.stream.returncode is not None
            if current_time - started >= seconds or (
                disconnected
                and current_time - item.last_connection >= item.idle_timeout_seconds
            ):
                await close()
                return


def current(identifier):
    if not active or active.identifier != identifier:
        raise HTTPException(404, "Session not open")
    return active


@router.get("/capacity")
async def capacity(_: Private):
    state = active.state if active else None
    return {
        "limit": 1,
        "available": int(not parallel.locked()),
        "active": int(parallel.locked()),
        "reservations": int(state in {"paused", "takeover"}),
        "controller": "candidate"
        if state == "takeover"
        else "automation"
        if parallel.locked() and state not in {"paused", "observing"}
        else None,
    }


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
                directory = profiles / str(data.profile_id or identifier)
                if data.profile_id and not directory.is_dir():
                    raise HTTPException(404, "Saved browser profile is unavailable")
                directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                context = await playwright.chromium.launch_persistent_context(
                    str(directory),
                    executable_path="/usr/bin/chromium",
                    headless=False,
                    args=["--kiosk", "--window-size=1280,800"],
                    env=chromium_environment(),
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
                            and route.request.url
                            == f"{origin}/fixture-login/{data.vacancy}"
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

        async def shutdown():
            try:
                await context.close()
            finally:
                await playwright.stop()

        active = Session(
            identifier,
            shutdown,
            page,
            "observing",
            data.vacancy,
            idle_timeout_seconds=data.idle_timeout_seconds,
        )
        active.expiry = asyncio.create_task(expire(active, data.max_session_seconds))
    return {"state": "observing"}


class InterventionRequested(Exception):
    pass


@asynccontextmanager
async def automation(
    identifier,
    vacancy,
    shutdown,
    *,
    headed,
    intervention_timeout_seconds,
    idle_timeout_seconds=600,
    max_session_seconds=600,
):
    """Own the display through preparation, then release or acknowledge intervention."""
    global active
    started = monotonic()
    async with mutex:
        if active or parallel.locked():
            raise HTTPException(503, "The fixture browser is busy")
        await parallel.acquire()
        item = Session(
            identifier,
            shutdown,
            None,
            "running" if headed else "headless",
            vacancy,
            automated=True,
            idle_timeout_seconds=idle_timeout_seconds,
        )
        active = item
    try:
        try:
            yield item
        except InterventionRequested:
            pass
    except BaseException:
        item.requested = None
        raise
    finally:
        async with mutex:
            if item.requested and item.page is not None:
                await stop_stream(item)
                item.state = item.requested
                item.expiry = asyncio.create_task(
                    expire(
                        item,
                        min(
                            intervention_timeout_seconds,
                            max(1, max_session_seconds - int(monotonic() - started)),
                        ),
                    )
                )
            else:
                item.requested = None
                await close()


def checkpoint(item):
    if item.requested:
        raise InterventionRequested


@router.get("/{identifier}/frame")
async def frame(identifier: UUID, _: Private):
    async with mutex:
        item = current(identifier)
        if item.page is None or item.automated or item.vacancy.startswith("auth-"):
            raise HTTPException(403, "Use Live Browser for this session")
        image = await item.page.screenshot(timeout=2500)
    return Response(image, media_type="image/png")


@router.post("/{identifier}/input")
async def send_input(identifier: UUID, data: Input, _: Private):
    async with mutex:
        item = current(identifier)
        if item.page is None or item.automated or item.vacancy.startswith("auth-"):
            raise HTTPException(403, "Use Live Browser for this session")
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
    identifier: UUID,
    command: Literal["stop", "pause", "takeover", "resume"],
    _: Private,
):
    async with mutex:
        if command == "stop" and (not active or active.identifier != identifier):
            return {"state": "stopped"}
        item = current(identifier)
        if item.state in {"running", "headless"}:
            if command not in {"pause", "takeover"} or item.state == "headless":
                raise HTTPException(409, "Wait for the automation checkpoint")
            item.requested = "paused" if command == "pause" else "takeover"
            return {"state": "pause_requested"}
        if command == "stop":
            await close()
            return {"state": "stopped"}
        await stop_stream(item)
        item.last_connection = monotonic()
        destination_valid = True
        if command == "resume" and item.destination_current:
            destination_valid = await item.destination_current()
        authenticated = False
        if command == "resume" and item.page and item.vacancy.startswith("auth-"):
            authenticated = item.page.url == f"{origin}/jobs/{item.vacancy}" and bool(
                await item.page.get_by_role(
                    "heading", name="Controlled application portal"
                ).count()
            )
        item.state = {"pause": "paused", "takeover": "takeover", "resume": "observing"}[
            command
        ]
        return {
            "state": item.state,
            "authenticated": authenticated,
            "destination_valid": destination_valid,
        }


@router.delete("/{identifier}/profile")
async def delete_profile(identifier: UUID, _: Private):
    async with mutex:
        if parallel.locked():
            raise HTTPException(
                409,
                "Wait for the browser worker to become idle before clearing a profile",
            )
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
async def stream(
    identifier: UUID, mode: Literal["observe", "control"], socket: WebSocket
):
    if not hmac.compare_digest(
        socket.headers.get("authorization", ""), f"Bearer {secret}"
    ):
        await socket.close(code=1008)
        return
    async with mutex:
        item = active
        permitted = (
            {"running", "observing", "paused"} if mode == "observe" else {"takeover"}
        )
        if (
            not item
            or item.identifier != identifier
            or item.state not in permitted
            or item.stream
        ):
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
                item.last_connection = monotonic()
        try:
            await socket.close()
        except (RuntimeError, WebSocketDisconnect):
            pass
