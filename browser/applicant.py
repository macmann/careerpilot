"""One isolated HTML form. The browser has no outbound submission channel."""

import asyncio
import base64
import hashlib

from fastapi import HTTPException


async def prepare(browser, payload):
    async with asyncio.timeout(12):
        context = await browser.new_context(
            java_script_enabled=False, service_workers="block", accept_downloads=False
        )
        page = await context.new_page()
        page.set_default_timeout(2000)
        url = payload["url"]
        seen = []

        async def route(request_route):
            request = request_route.request
            if (
                not seen
                and request.url == url
                and request.method == "GET"
                and request.resource_type == "document"
            ):
                seen.append(True)
                return await request_route.fulfill(
                    status=200,
                    body=payload["html"],
                    headers={
                        "Content-Type": "text/html; charset=utf-8",
                        "Content-Security-Policy": "default-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'",
                    },
                )
            seen.append(False)
            await request_route.abort()

        await context.route("**/*", route)
        await page.goto(url)
        # Compare actual DOM, including associated controls outside the form.
        shape = await page.evaluate("""() => {
          const f=document.forms[0];
          if(document.forms.length!==1 || !f || f.action!==location.href || f.method!=='post' ||
            f.enctype!=='multipart/form-data' || f.noValidate || f.target ||
            document.querySelector('iframe,script,object,embed,meta,base,link,img,video,audio,template,textarea,select,[contenteditable],[formaction],[formmethod],[formnovalidate]') ||
            document.querySelectorAll('button,input').length!==4) return null;
          return Array.from(f.elements,e=>[e.name,e.type,e.required||false,e.disabled,e.labels?.[0]?.innerText.trim()||'']);
        }""")
        if not shape or len(shape) != 4:
            raise HTTPException(422)
        for actual, (name, kind, labels) in zip(
            shape,
            [
                ("name", "text", ("Full name", "Vollständiger Name")),
                ("email", "email", ("Email", "E-Mail")),
                ("resume", "file", ("CV", "Lebenslauf")),
                ("", "submit", ("",)),
            ],
            strict=True,
        ):
            if (
                actual[:4] != [name, kind, kind != "submit", False]
                or actual[4] not in labels
            ):
                raise HTTPException(422)
        for name, value in payload["fields"].items():
            control = page.locator('input[name="' + name + '"]')
            await control.fill(value)
            if await control.input_value() != value:
                raise HTTPException(422)
        file = payload["upload"]
        content = base64.b64decode(file["data"], validate=True)
        if hashlib.sha256(content).hexdigest() != file["sha256"]:
            raise HTTPException(422)
        await page.locator("input[type=file]").set_input_files(
            {"name": file["filename"], "mimeType": file["mime"], "buffer": content}
        )
        if (
            page.url != url
            or seen != [True]
            or len(page.frames) != 1
            or not await page.evaluate("document.forms[0].checkValidity()")
        ):
            raise HTTPException(422)
        return {"ready": True, "shape": shape}
