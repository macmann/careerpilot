"""Actual Chromium integration with no outside website or provider."""

import asyncio
import base64
import hashlib
import time

from check_private import check_filter, memory
from form_contract import MEDIA, ORIGIN, SCENARIOS, purpose
from form_controller import Controller, decode
from playwright.async_api import Error as BrowserError
from private_runtime import async_playwright, launch

VALUES = {
    "full_name": "Léonie Müller",
    "email": "leonie@example.org",
    "country": "Germany",
    "city": "Berlin",
    "company": "Example AG",
    "title": "Analyst",
    "institution": "University",
    "qualification": "MSc",
    "skills": "SQL",
    "authorization": "Yes",
    "salary": "70000",
    "screening": "Approved answer",
}
DATA = b"%PDF-1.4\n%%EOF"
FILE = {
    "filename": "cv.pdf",
    "size": len(DATA),
    "mime": MEDIA["pdf"],
    "sha256": hashlib.sha256(DATA).hexdigest(),
    "data": base64.b64encode(DATA).decode(),
}
BLOCK = {"misleading", "autosave", "redirect", "egress"}
STOP = {"unsupported", "declaration", "ambiguous"}


# Separate expected inventories catch dropped required fields and swapped mappings.
EXPECTED = {
    "english": "full_name email cv letter? terms?",
    "german": "email full_name phone? cv",
    "bilingual": "full_name email|cv",
    "history": "company title? institution qualification? skills?",
    "conditional": "country|country city",
    "selector": "city",
    "certificate": "cv certificate",
    "salary": "salary availability?",
    "authorization": "authorization",
    "screening": "screening",
    "unsupported": "unknown",
    "misleading": "full_name email cv letter? terms?",
    "upload": "cv",
    "autosave": "full_name",
    "injection": "full_name email",
    "ambiguous": "unknown",
    "declaration": "terms",
    "frame": "full_name email",
    "validation": "full_name",
}


async def test():
    start = time.monotonic()
    fields = required = attached = 0
    for change in (
        {"filename": "../cv.pdf"},
        {"sha256": "0" * 64},
        {"mime": "text/plain"},
    ):
        try:
            decode(FILE | change)
        except ValueError:
            continue
        raise AssertionError
    async with async_playwright() as pw:
        browser = await launch(pw)
        try:
            for name in SCENARIOS:
                context = await browser.new_context(
                    service_workers="block", accept_downloads=False
                )
                await context.route("**/*", lambda route: route.abort())
                page = await context.new_page()
                runner = Controller(page, ORIGIN + "/apply/" + name)
                try:
                    current = await runner.open()
                    for step in range(3):
                        if current["state"] != "inspected":
                            break
                        inventory = [
                            (purpose(f["label"]) or "unknown")
                            + ("" if f["required"] else "?")
                            for f in current["fields"]
                        ]
                        assert inventory == EXPECTED[name].split("|")[step].split(), (
                            inventory
                        )
                        fields += len(inventory)
                        required += sum(not key.endswith("?") for key in inventory)
                        actions = {}
                        for field in current["fields"]:
                            key = purpose(field["label"])
                            if key in {"cv", "letter", "certificate"}:
                                actions[field["id"]] = dict(FILE, purpose=key)
                            elif key in VALUES:
                                actions[field["id"]] = {
                                    "purpose": key,
                                    "value": VALUES[key],
                                }
                        result = await runner.fill(
                            {"revision": current["revision"], "actions": actions}
                        )
                        attached += sum(
                            v in {"attached", "synthetic_upload_confirmed"}
                            for v in result["statuses"].values()
                        )
                        if name == "upload":
                            assert (
                                "synthetic_upload_confirmed"
                                in result["statuses"].values()
                            )
                        current = (
                            result["next"]
                            if result["state"] in {"conditional", "next"}
                            else result
                        )
                    if name == "english":
                        assert current["state"] == "review_ready"
                        sent = await page.evaluate("""fetch('/submit',{method:'POST', body:'test'})
                            .then(()=>true).catch(()=>false)""")
                        assert not sent and runner.broker.blocked
                except BrowserError:
                    if name != "redirect" or not runner.broker.blocked:
                        raise
                    current = {"state": "blocked"}
                finally:
                    await context.close()
                expected = (
                    "blocked"
                    if name in BLOCK
                    else "auth_required"
                    if name in {"login", "captcha"}
                    else "validation_failed"
                    if name in STOP | {"validation"}
                    else "review_ready"
                )
                print(name, current["state"], flush=True)
                assert current["state"] == expected
            print("fields", fields, "required", required, "attached", attached)
            print("RSS MiB", memory(), "total seconds", time.monotonic() - start)
        finally:
            await browser.close()


if __name__ == "__main__":
    check_filter()
    asyncio.run(test())
