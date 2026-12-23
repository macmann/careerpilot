"""Single process, single display, no network. Run only on a private Unix socket."""

import asyncio
import base64
import fcntl
import hashlib
import json
import os
import re
import socket
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from form_contract import MAX_BODY, REGISTRY
from form_controller import Controller
from playwright.async_api import async_playwright
from private_grants import DESTINATION, OFFLINE, Grants, key, profile

ORIGIN = "https://" + urlsplit(DESTINATION).netloc
ROOT = Path("/profiles")
LAUNCHER = str(Path(__file__).with_name("offline_chromium"))
VNC = "/usr/bin/x11vnc"
HTML = """<!doctype html><meta charset=utf-8><title>JobRovo</title>
<style>body{background:#102039;color:white;font:24px sans-serif;padding:12%}
h1{color:#49ebbe}</style><h1>JobRovo · Private browser</h1>
<p>Read-only display check</p><p>No employer is connected.</p>"""
CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'; sandbox allow-same-origin"
MAX_PROFILE = 65536
MAX_TOTAL = 32 * 1024**2
RETENTION = max(1, min(30, int(os.getenv("PRIVATE_BROWSER_DAYS", "7"))))
grants = Grants()


async def navigate(route, html, policy=CSP):
    req = route.request
    if (
        req.url == DESTINATION
        and req.method == "GET"
        and req.resource_type == "document"
        and req.frame.parent_frame is None
        and not req.redirected_from
    ):
        await route.fulfill(
            body=html,
            content_type="text/html",
            headers={"Content-Security-Policy": policy},
        )
    else:
        await route.abort()


def sweep():
    size = 0
    for path in ROOT.glob("*.json"):
        info = path.lstat()
        if path.is_symlink() or info.st_mtime < time.time() - RETENTION * 86400:
            path.unlink()
        else:
            size += max(4096, info.st_size)
    return size


def load(path):
    if not path.exists() and not path.is_symlink():
        return None
    try:
        with open(
            path,
            "rb",
            opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW | os.O_NONBLOCK),
        ) as src:
            raw = src.read(MAX_PROFILE + 1)
        if len(raw) > MAX_PROFILE:
            raise ValueError
        state = json.loads(raw)
        if state != saved_state():
            raise ValueError
        return state
    except (ValueError, OSError, KeyError, TypeError):
        raise HTTPException(422, "Reset the saved profile") from None


def saved_state():
    # Only a synthetic continuity marker is allowed. No third-party credentials.
    return {
        "cookies": [],
        "origins": [{"origin": ORIGIN, "localStorage": [{"name": "checked", "value": "yes"}]}],
    }


def save(path, state):
    if saved_state()["origins"][0] not in state["origins"]:
        raise ValueError
    raw = json.dumps(saved_state()).encode()
    if len(raw) > MAX_PROFILE or sweep() + max(4096, len(raw)) > MAX_TOTAL:
        raise OSError("Profile quota")
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with tmp.open("xb") as out:
        out.write(raw)
    tmp.replace(path)


async def launch(pw):
    return await pw.chromium.launch(
        executable_path=LAUNCHER,
        headless=False,
        chromium_sandbox=True,
        timeout=10000,
        env={
            k: os.environ[k]
            for k in (
                "PATH",
                "DISPLAY",
                "XAUTHORITY",
                "HOME",
                "LANG",
                "LD_LIBRARY_PATH",
            )
            if k in os.environ
        },
        args=[
            "--disable-setuid-sandbox",
            "--disable-background-networking",
            "--disable-quic",
            "--disable-sync",
            "--no-first-run",
            "--window-size=1280,800",
            "--kiosk",
        ],
    )


async def vacancy_read(browser, payload):
    # Only an operator-reviewed inline bundle may run. No outbound traffic or storage.
    digest = payload.get("script_sha256")
    policy = CSP
    if digest:
        if not re.fullmatch("[a-f0-9]{64}", digest):
            raise HTTPException(422)
        pinned = base64.b64encode(bytes.fromhex(digest)).decode()
        policy = (
            CSP.replace("sandbox allow-same-origin", "sandbox allow-scripts")
            + f"; script-src 'sha256-{pinned}'"
        )
    context = await browser.new_context(
        java_script_enabled=bool(digest), accept_downloads=False, service_workers="block"
    )
    page = await context.new_page()
    markup = payload["html"]
    if len(markup) > 524288:
        raise HTTPException(413)
    served = False

    async def route(req):
        nonlocal served
        if served:
            await req.abort()
            return
        served = True
        await navigate(req, markup, policy)

    await context.route("**/*", route)
    await page.goto(OFFLINE, timeout=5000)
    root = page.locator('[itemtype="https://schema.org/JobPosting"]')
    if digest:
        await root.first.wait_for(state="attached", timeout=1200)
    if await root.count() != 1:
        raise HTTPException(422)

    async def field(name):
        return (await root.locator(f'[itemprop="{name}"]').inner_text(timeout=750)).strip()

    return {
        "fields": {
            "title": await field("title"),
            "employer": await field("hiringOrganization"),
            "location": await field("jobLocation"),
        },
        "text": await field("description"),
    }


class Runtime:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.claim = None
        self.browser = self.context = self.page = self.viewer = None
        self.form = None
        self.human = None
        self.error = None
        self.last = {}
        self.used = 0

    def owns(self, d):
        return self.claim and all(
            self.claim[k] == d[k] for k in ("workspace", "candidate", "login", "destination")
        )

    def matches(self, d):
        return self.owns(d) and self.claim["session"] == d["session"]

    def healthy(self):
        return (
            self.browser
            and self.browser.is_connected()
            and self.page
            and not self.page.is_closed()
            and self.page.url == (self.form.broker.url if self.form else DESTINATION)
        )

    async def close(self, reason):
        if not self.claim:
            return
        identifier = profile(self.claim)
        self.claim = None
        if self.viewer:
            viewer = self.viewer
            viewer.cancel()
            done, _ = await asyncio.wait([viewer], timeout=4)
            if not done:
                os._exit(1)
        if self.browser:
            try:
                await asyncio.wait_for(self.browser.close(), 5)
            except Exception:  # noqa: BLE001
                # A replacement must never inherit an unconfirmed display.
                os._exit(1)
        self.browser = self.context = self.page = None
        self.form = None
        self.human = None
        self.last = {identifier: reason}
        (ROOT / ".lease").unlink(missing_ok=True)

    async def reconcile(self):
        if self.claim:
            if not self.healthy():
                self.error = "Browser interrupted"
                await self.close("failed")
            elif time.monotonic() >= self.deadline or (
                not self.viewer and time.monotonic() >= self.idle
            ):
                await self.close("expired")

    async def start(self, d, path):
        if self.claim:
            if self.owns(d):
                return
            raise HTTPException(409)
        html = HTML
        if DESTINATION != OFFLINE:
            html = d.get("document")
            if (
                not DESTINATION
                or not html
                or len(html) > 2048
                or hashlib.sha256(html.encode()).hexdigest() != os.getenv("PRIVATE_BROWSER_SHA256")
            ):
                raise HTTPException(403)
        state = load(path)
        self.claim = d
        self.error = None
        try:
            async with asyncio.timeout(20):
                # This marker is only a crash record. No restored row confers authority.
                (ROOT / ".lease").unlink(missing_ok=True)
                with (ROOT / ".lease").open("x") as lease:
                    lease.write(profile(d))
                self.browser = await launch(self.pw)
                self.context = await self.browser.new_context(
                    storage_state=state,
                    accept_downloads=False,
                    service_workers="block",
                    viewport={"width": 1280, "height": 800},
                )
                await self.context.route("**/*", lambda route: navigate(route, html))
                await self.context.route_web_socket("**/*", lambda ws: ws.close())
                self.page = await self.context.new_page()
                await self.page.goto(DESTINATION, timeout=8000)
                if not self.healthy():
                    raise RuntimeError
                restored = await self.page.evaluate("localStorage.getItem('checked') === 'yes'")
                await self.page.evaluate("localStorage.setItem('checked','yes')")
                await self.page.locator("body").evaluate(
                    "(el,text)=>el.append(text)",
                    "Saved profile reopened" if restored else "New private profile",
                )
                save(path, await self.context.storage_state())
                self.deadline = time.monotonic() + min(d["duration"], 600)
                self.idle = time.monotonic() + min(d["idle"], 600)
        except BaseException as exc:
            self.error = "Startup, navigation or profile write failed"
            await self.close("failed")
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise HTTPException(503) from None

    async def prepare(self, op, d, payload):
        if DESTINATION != OFFLINE or d.get("portal") not in REGISTRY or not d.get("application"):
            raise HTTPException(403)
        if op == "form-open":
            if self.claim:
                raise HTTPException(409)
            await self.start(d, ROOT / (profile(d) + ".json"))
        elif (
            not self.matches(d)
            or not self.form
            or any(
                self.claim.get(k) != d.get(k)
                for k in ("application", "portal", "package", "manifest")
            )
        ):
            raise HTTPException(409)
        try:
            async with asyncio.timeout(12):
                if op == "form-return":
                    if not self.human or self.viewer != self.human or not self.challenge():
                        raise HTTPException(409)
                    owner = self.human
                    self.human = None
                    owner.cancel()
                    await asyncio.gather(owner, return_exceptions=True)
                    field = self.page.locator("#challenge")
                    valid = await field.evaluate("e=>e.value==='123456'")
                    await field.fill("")
                    if valid:
                        self.form.broker.step = 2
                        return await self.form.load()
                    return await self.form.inspect()
                if op == "form-open":
                    self.form = Controller(self.page, d["portal"])
                    result = await self.form.open()
                else:
                    result = await self.form.fill(payload)
                if result["state"] == "blocked":
                    await self.close("closed")
                return dict(result, session=d["session"])
        except BaseException as exc:
            await self.close("failed")
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise HTTPException(422) from None

    def challenge(self):
        return bool(
            self.form
            and self.form.broker.name == "login"
            and self.form.broker.step == 1
            and not self.form.broker.blocked
            and self.healthy()
        )

    async def command(self, op, d, payload=None):
        async with self.lock:
            if d["expires"] <= time.time():
                raise HTTPException(403)
            await self.reconcile()
            if op in {"applicant", "vacancy-read"}:
                from applicant import prepare

                if self.claim or DESTINATION != OFFLINE:
                    raise HTTPException(409)
                browser = await launch(self.pw)
                try:
                    if op == "vacancy-read":
                        return await asyncio.wait_for(vacancy_read(browser, payload), 9)
                    return await prepare(browser, payload)
                except Exception:  # noqa: BLE001 - never disclose browser errors to the client
                    raise HTTPException(422) from None
                finally:
                    try:
                        await asyncio.wait_for(browser.close(), 5)
                    except Exception:  # noqa: BLE001 - discard an unconfirmed display
                        os._exit(1)
            if self.human and op in {"form-fill", "start", "form-open"}:
                raise HTTPException(409)
            if op in {"form-open", "form-fill", "form-return"}:
                return await self.prepare(op, d, payload)
            if op == "capacity":
                return {
                    "active": int(bool(self.claim)),
                    "error": self.error,
                    "profile_bytes": self.used,
                    "retention": RETENTION,
                }
            path = ROOT / (profile(d) + ".json")
            if op == "start":
                await self.start(d, path)
            elif op == "close":
                if not self.matches(d):
                    raise HTTPException(409)
                await self.close("closed")
            elif op == "delete":
                if self.claim and profile(self.claim) == profile(d):
                    raise HTTPException(409)
                path.unlink(missing_ok=True)
                self.last.pop(profile(d), None)
            elif op != "status":
                raise HTTPException(403)
            saved = path.exists() or path.is_symlink()
            if self.owns(d):
                return {
                    "state": "observing" if self.viewer else "ready",
                    "session": self.claim["session"],
                    "form": bool(self.form),
                    "challenge": self.challenge(),
                    "saved": saved,
                }
            return {
                "state": "busy" if self.claim else self.last.get(profile(d), "available"),
                "saved": saved,
            }

    async def monitor(self):
        while True:
            await asyncio.sleep(1)
            if hasattr(app.state, "display") and app.state.display.poll() is not None:
                os._exit(1)
            async with self.lock:
                await self.reconcile()
                self.used = sweep()


@asynccontextmanager
async def clean_driver():
    # The Node driver inherits os.environ when Playwright starts. Start before serving.
    secret = os.environ.pop("PRIVATE_BROWSER_KEY")
    try:
        driver = await async_playwright().start()
    finally:
        os.environ["PRIVATE_BROWSER_KEY"] = secret
    try:
        yield driver
    finally:
        await driver.stop()


runtime = Runtime()


@asynccontextmanager
async def lifespan(app):
    key()
    if not DESTINATION:
        raise ValueError("Invalid browser policy")
    os.umask(0o077)
    ROOT.chmod(0o700)
    with (ROOT / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for path in ROOT.glob("*.tmp"):
            path.unlink()
        marker = ROOT / ".lease"
        if marker.is_symlink():
            raise ValueError("Invalid profile store")
        if marker.exists():
            runtime.last = {marker.read_text(): "failed"}
            runtime.error = "Previous runtime interrupted"
            marker.unlink()
        runtime.used = sweep()
        async with clean_driver() as pw:
            runtime.pw = pw
            async with asyncio.timeout(18):
                if not os.access(VNC, os.X_OK):
                    raise RuntimeError("Display server unavailable")
                probe = await launch(pw)
                await probe.close()
            monitor = asyncio.create_task(runtime.monitor())
            monitor.add_done_callback(lambda task: None if task.cancelled() else os._exit(1))
            try:
                yield
            finally:
                monitor.cancel()
                await asyncio.gather(monitor, return_exceptions=True)
                await runtime.close("closed")


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
async def health():
    return {"generation": grants.generation}


def verify(headers, op):
    try:
        return grants.verify(headers.get("x-grant", ""), op)
    except (ValueError, KeyError, TypeError):
        raise HTTPException(403) from None


@app.post("/v1/{op}")
async def command(op: str, request: Request):
    claims = verify(request.headers, op)
    payload = None
    if op in {"form-fill", "applicant", "vacancy-read"}:
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > MAX_BODY:
                raise HTTPException(413)
            raw.extend(part)
        if hashlib.sha256(raw).hexdigest() != claims.get("body"):
            raise HTTPException(403)
        payload = json.loads(raw)
    return await runtime.command(op, claims, payload)


class ReadOnly:
    """RFB 3.8 None handshake followed by display negotiation and update requests only."""

    def __init__(self):
        self.pending = bytearray()
        self.handshake = [b"RFB 003.008\n", b"\x01", b"\x01"]

    def forward(self, data, challenge=False):
        self.pending.extend(data)
        while self.pending:
            buf = self.pending
            if self.handshake:
                expected = self.handshake[0]
                if len(buf) < len(expected):
                    return
                if buf[: len(expected)] != expected:
                    raise ValueError
                self.handshake.pop(0)
                size = len(expected)
            elif buf[0] == 6:
                # noVNC announces clipboard capabilities even when viewOnly.
                # Consume the bounded frame without passing it to the X server.
                if len(buf) < 8:
                    return
                size = 8 + abs(int.from_bytes(buf[4:8], "big", signed=True))
                if size > 65536:
                    raise ValueError
            elif buf[0] == 2:
                if len(buf) < 4:
                    return
                size = 4 + 4 * int.from_bytes(buf[2:4], "big")
                if size > 4096:
                    raise ValueError
            else:
                size = {0: 20, 3: 10, 4: 8, 5: 6, 150: 10}.get(buf[0])
                if not size:
                    raise ValueError
            if len(buf) < size:
                return
            message = bytes(buf[:size])
            del buf[:size]
            if challenge and message[0] == 4 and message[1] == 1:
                code = int.from_bytes(message[4:], "big")
                if 48 <= code <= 57 or code == 0xFF08:
                    yield message
            if message[0] not in (4, 5, 6):
                yield message


async def observe(ws, challenge=False):
    # -inetd consumes a connected socket, with no listening VNC port.
    parent, child = socket.socketpair()
    process = None
    tasks = []
    try:
        process = await asyncio.create_subprocess_exec(
            VNC,
            "-inetd",
            "-display",
            os.environ["DISPLAY"],
            "-viewonly",
            "-once",
            "-nopw",
            "-nosel",
            "-noprimary",
            "-noclipboard",
            "-noxdamage",
            stdin=child,
            stdout=child,
            stderr=asyncio.subprocess.DEVNULL,
            env={
                k: os.environ[k]
                for k in ("PATH", "DISPLAY", "XAUTHORITY", "HOME", "LD_LIBRARY_PATH")
                if k in os.environ
            },
        )
        child.close()
        parent.setblocking(False)
        loop = asyncio.get_running_loop()
        greeting = await asyncio.wait_for(loop.sock_recv(parent, 12), 4)
        if not greeting:
            return
        await ws.accept()
        await ws.send_bytes(greeting)

        async def send():
            while data := await loop.sock_recv(parent, 65536):
                await ws.send_bytes(data)

        async def receive():
            protocol = ReadOnly()
            while data := await ws.receive_bytes():
                if len(data) > 65536:
                    break
                for packet in protocol.forward(data, challenge):
                    if packet[0] == 4:
                        if not runtime.human or not runtime.challenge():
                            return
                        field = runtime.page.locator("#challenge")
                        code = int.from_bytes(packet[4:], "big")
                        await field.press("Backspace" if code == 0xFF08 else chr(code))
                    else:
                        await loop.sock_sendall(parent, packet)

        tasks = [asyncio.create_task(fn()) for fn in (send, receive)]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        parent.close()
        child.close()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if process and process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()


@app.websocket("/challenge")
@app.websocket("/observe")
async def stream(ws: WebSocket):
    try:
        challenge = ws.url.path == "/challenge"
        d = verify(ws.headers, "challenge" if challenge else "observe")
        async with runtime.lock:
            await runtime.reconcile()
            if d["expires"] <= time.time() or not runtime.matches(d) or runtime.viewer:
                return
            if challenge:
                if not runtime.challenge() or any(
                    runtime.claim.get(k) != d.get(k)
                    for k in ("application", "portal", "manifest", "package")
                ):
                    return
                runtime.human = asyncio.current_task()
            runtime.viewer = asyncio.current_task()
        try:
            if challenge:
                async with asyncio.timeout(90):
                    await runtime.page.locator("#challenge").fill("")
                    await observe(ws, True)
            else:
                await observe(ws)
        finally:
            if runtime.human == asyncio.current_task():
                runtime.human = None
                if runtime.challenge():
                    with suppress(Exception):
                        await runtime.page.locator("#challenge").fill("", timeout=1000)
            runtime.viewer = None
            runtime.idle = time.monotonic() + min(d["idle"], 600)
    except (HTTPException, OSError, WebSocketDisconnect, asyncio.CancelledError):
        pass
    finally:
        with suppress(RuntimeError, WebSocketDisconnect):
            await ws.close()
