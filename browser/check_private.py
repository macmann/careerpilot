"""Disposable Linux smoke test. Run on a dedicated X display with PYTHONPATH=backend/app."""

import asyncio
import os
import resource
import runpy
import secrets
import socket
import struct
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx
import private_runtime as service
import uvicorn
from private_grants import DESTINATION, sign
from websockets.asyncio.client import unix_connect


def check_filter():
    pid = os.fork()
    if not pid:
        runpy.run_path(service.LAUNCHER)["restrict"]()
        for family in (socket.AF_INET, socket.AF_INET6):
            try:
                socket.socket(family)
            except PermissionError:
                continue
            os._exit(1)
        os._exit(0)
    assert os.waitpid(pid, 0)[1] == 0


def memory():
    children = {}
    usage = {}
    for root in Path("/proc").glob("[0-9]*"):
        try:
            parent = (root / "stat").read_text().rsplit(")", 1)[1].split()[1]
            children.setdefault(parent, []).append(root.name)
            usage[root.name] = int((root / "statm").read_text().split()[1]) * 4096
        except OSError:
            continue

    def rss(pid):
        return usage.get(pid, 0) + sum(rss(x) for x in children.get(pid, []))

    return round(rss(str(os.getpid())) / 1024**2, 1)


async def rfb(ws):
    buf = bytearray()

    async def read(n):
        while len(buf) < n:
            buf.extend(await asyncio.wait_for(ws.recv(), 5))
        data = bytes(buf[:n])
        del buf[:n]
        return data

    assert await read(12) == b"RFB 003.008\n"
    await ws.send(b"RFB 003.008\n")
    assert 1 in await read((await read(1))[0])
    await ws.send(b"\x01")
    assert await read(4) == bytes(4)
    await ws.send(b"\x01")
    info = await read(24)
    assert struct.unpack(">HH", info[:4]) == (1280, 800)
    await read(int.from_bytes(info[20:], "big"))
    await ws.send(struct.pack(">BBHHHH", 3, 0, 0, 0, 64, 64))
    assert (await read(4))[0] == 0
    await read(12 + 64 * 64 * 4)
    page = service.runtime.page
    await page.evaluate(
        "() => {window.inputs=0; window.onkeydown=window.onmousedown=()=>window.inputs++}"
    )
    await ws.send(
        struct.pack(">BBHH", 5, 1, 300, 300) + struct.pack(">BBHI", 4, 1, 0, 97)
    )
    await asyncio.sleep(0.2)
    count = await page.evaluate("() => window.inputs")
    assert count == 0, count


async def test(root):
    address = str(root / "test.sock")
    service.ROOT = root
    (root / ".lease").write_text("ab" * 32)
    os.environ["PRIVATE_BROWSER_KEY"] = secrets.token_hex(32)
    server = uvicorn.Server(
        uvicorn.Config(service.app, uds=address, log_level="warning")
    )
    task = asyncio.create_task(server.serve())
    while not server.started:
        assert not task.done()
        await asyncio.sleep(0.05)
    try:
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=address),
            base_url="http://local",
            timeout=30,
        ) as client:
            start = time.monotonic()
            for _ in range(10):
                generation = (await client.get("/health")).json()["generation"]
            print(
                "probe ms", (time.monotonic() - start) * 100, "idle RSS MiB", memory()
            )
            claims = {
                k: str(uuid4()) for k in ("workspace", "candidate", "login", "session")
            }
            claims.update(destination=DESTINATION, duration=120, idle=60)

            def headers(op, **kw):
                return {"x-grant": sign(generation, op, **(claims | kw))}

            async def call(op, **kw):
                return await client.post("/v1/" + op, headers=headers(op, **kw))

            assert (await client.post("/v1/start")).status_code == 403
            assert (await client.post("/v1/apply")).status_code == 403
            assert (await client.get("/jobs/test")).status_code == 404
            assert (await call("capacity")).json()[
                "error"
            ] == "Previous runtime interrupted"
            original = service.LAUNCHER
            service.LAUNCHER = str(root / "absent")
            assert (await call("start")).status_code == 503
            assert (await call("capacity")).json()["active"] == 0
            service.LAUNCHER = original
            start = time.monotonic()
            a, b = await asyncio.gather(
                call("start"), call("start", session=str(uuid4()))
            )
            assert a.json() == b.json() and a.status_code == 200, (a.text, b.text)
            claims["session"] = a.json()["session"]
            print("start s", time.monotonic() - start, "active MiB", memory())
            assert (await call("capacity")).json()["active"] == 1
            other = str(uuid4())
            assert (await call("start", candidate=other)).status_code == 409
            assert (await call("close", candidate=other)).status_code == 409
            assert (await call("close", login=other)).status_code == 409
            assert (await call("delete", candidate=other)).is_success
            assert (await call("status")).json()["saved"]
            async with unix_connect(
                address,
                uri="ws://runtime/observe",
                additional_headers=headers("observe"),
            ) as ws:
                await rfb(ws)
                print("stream MiB", memory())
            start = time.monotonic()
            assert (await call("close")).is_success
            print(
                "stop s",
                time.monotonic() - start,
                "profile bytes",
                next(root.glob("*.json")).stat().st_size,
            )
            start = time.monotonic()
            claims["session"] = str(uuid4())
            assert (await call("start")).is_success
            assert "Saved profile reopened" in await service.runtime.page.inner_text(
                "body"
            )
            print("reopen s", time.monotonic() - start)
            service.runtime.deadline = 0
            assert (await call("status")).json()["state"] == "expired"
            assert (await call("capacity")).json()["active"] == 0
            assert not (await call("delete")).json()["saved"]
            path = root / (service.profile(claims) + ".json")
            path.symlink_to(root / ".lock")
            assert (await call("start")).status_code == 422
            await call("delete")
            path.write_text("invalid")
            assert (await call("start")).status_code == 422
            os.utime(path, (1, 1))
            service.sweep()
            assert not path.exists()
            assert (
                await call("start", candidate=other, session=str(uuid4()))
            ).is_success
            assert "New private profile" in await service.runtime.page.inner_text(
                "body"
            )
            await service.runtime.browser.close()
            assert (await call("capacity")).json()["active"] == 0
            from form_contract import ORIGIN

            claims.update(
                application=str(uuid4()),
                manifest="approved",
                package=str(uuid4()),
                portal=ORIGIN + "/apply/login",
                session=str(uuid4()),
            )
            assert (await call("form-open")).json()["state"] == "auth_required"
            assert (await call("form-return", application=other)).status_code == 409
            async with unix_connect(
                address,
                uri="ws://runtime/challenge",
                additional_headers=headers("challenge"),
            ) as ws:
                await rfb(ws)
                assert service.runtime.human
                assert (await call("form-open")).status_code == 409
                assert (await call("start")).status_code == 409
                assert (
                    await call("form-return", manifest="changed")
                ).status_code == 409
                await ws.send(
                    b"".join(struct.pack(">BBHI", 4, 1, 0, ord(k)) for k in "123456")
                )
                async with asyncio.timeout(5):
                    while not await service.runtime.page.locator("#challenge").evaluate(
                        "e => e.value.length===6"
                    ):
                        await asyncio.sleep(0.05)
                result = await call("form-return")
                assert result.is_success and result.json()["state"] == "inspected", (
                    result.text
                )
                assert not service.runtime.human and not service.runtime.viewer
                assert not await service.runtime.page.locator("#challenge").count()
            assert (await call("close")).is_success
            assert not any(b"123456" in f.read_bytes() for f in root.glob("*.json"))
            print("Private runtime smoke passed")
    finally:
        server.should_exit = True
        await task


if __name__ == "__main__":
    check_filter()
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(test(Path(tmp)))
    for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN):
        usage = resource.getrusage(who)
        print("CPU seconds", usage.ru_utime + usage.ru_stime)
