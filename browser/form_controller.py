"""Finite local form controller. Neither selectors nor browser actions come from AI."""

import base64
import hashlib
from pathlib import PurePath

from form_contract import AI_ALIASES, FILES, MAX_FILE, MEDIA, digest, purpose
from form_portal import Broker

CONTROLS = "input, textarea, select, [role=listbox], [contenteditable=true]"
INSPECT = """nodes => nodes.map((e,i)=>{
 const radio=e.type==='radio';
 const labels=Array.from(e.labels||[],l=>Array.from(l.childNodes).filter(n=>n.nodeType===3).map(n=>n.textContent).join(" ").trim());
 const label=(radio?e.closest('fieldset')?.querySelector('legend')?.textContent:
    labels[0]||e.getAttribute('aria-label')||document.getElementById(e.getAttribute('aria-labelledby'))?.innerText)||'';
 const choices=radio?nodes.filter(n=>n.name===e.name && n.type==='radio'):Array.from(e.list?.options||e.options||[]);
 return {id:String(i),label:label.slice(0,160),type:e.getAttribute('role')||e.type||'unknown',
 required:e.required||e.getAttribute('aria-required')==='true',
 options:choices.map(o=>o.value).filter(Boolean).slice(0,25),instructions:(e.title||e.placeholder||'').slice(0,160),
 constraints:{min:e.min,max:e.max,maxlength:e.maxLength,accept:e.accept,pattern:e.pattern},
 visible:!!e.getClientRects().length && getComputedStyle(e).visibility!=='hidden',
 disabled:e.disabled||e.readOnly, group:radio?e.name:null,
 validation:(e.validationMessage||'').slice(0,120)};
}).filter((e,i,a)=>e.visible && (!e.group||a.findIndex(x=>x.group===e.group)===i))"""


def decode(item):
    name = item["filename"]
    data = base64.b64decode(item["data"], validate=True)
    ext = PurePath(name).suffix.lower()[1:]
    if (
        not name
        or len(name) > 200
        or any(c in name for c in ("/", "\\", "..", ":"))
        or not name.isprintable()
        or not 0 < len(data) <= MAX_FILE
        or len(data) != item["size"]
        or hashlib.sha256(data).hexdigest() != item["sha256"]
        or ext not in MEDIA
        or item["mime"] != MEDIA[ext]
        or not data.startswith(b"%PDF-" if ext == "pdf" else b"PK\x03\x04")
    ):
        raise ValueError
    return data


class Controller:
    def __init__(self, page, url):
        self.page = page
        self.broker = Broker(url)
        self.finished = False
        self.completed = set()

    async def open(self):
        await self.page.route("**/*", self.broker.route)
        self.page.set_default_timeout(2500)
        self.page.on("download", lambda _: setattr(self.broker, "blocked", True))
        return await self.load()

    async def load(self):
        self.broker.loading = True
        await self.page.goto(self.broker.url, timeout=5000)
        return await self.inspect()

    async def inspect(self):
        broker = self.broker
        result = {"step": broker.step, "steps": broker.policy.steps, "fields": []}
        if broker.blocked or self.page.url != broker.url or broker.name == "redirect":
            return dict(result, state="blocked")
        if await self.page.locator("input[type=password], [data-verification]").count():
            return dict(result, state="auth_required")
        fields = await self.page.locator(CONTROLS).evaluate_all(INSPECT)
        if not fields or len(fields) > 35:
            return dict(result, state="unsupported")
        return dict(
            result,
            state="inspected",
            fields=fields,
            revision=digest([broker.url, broker.step, fields]),
        )

    async def fill(self, payload):
        snapshot = await self.inspect()
        if (
            self.finished
            or snapshot["state"] != "inspected"
            or snapshot["revision"] != payload["revision"]
        ):
            raise ValueError
        fields = {f["id"]: f for f in snapshot["fields"]}
        controls = self.page.locator(CONTROLS)
        statuses = {}
        for key, item in payload["actions"].items():
            f = fields[key]
            kind = purpose(f["label"]) or AI_ALIASES.get(f["label"].casefold())
            if not kind or item["purpose"] != kind or f["disabled"] or kind == "terms":
                raise ValueError
            target = controls.nth(int(key))
            if kind in FILES:
                if f["type"] != "file":
                    raise ValueError
                data = decode(item)
                if f["constraints"]["accept"] and PurePath(
                    item["filename"]
                ).suffix.lower() not in f["constraints"]["accept"].split(","):
                    raise ValueError
                if self.broker.policy.synthetic_transfer:
                    self.broker.expected = data
                await target.set_input_files(
                    {"name": item["filename"], "mimeType": item["mime"], "buffer": data}
                )
                actual = await target.evaluate(
                    """async e=>{const f=e.files[0];return [f.name,Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await f.arrayBuffer())),b=>b.toString(16).padStart(2,'0')).join('')]}"""
                )
                if actual != [item["filename"], item["sha256"]]:
                    raise ValueError
                statuses[key] = "attached"
                if self.broker.policy.synthetic_transfer:
                    await self.page.evaluate("window.sent")
                    if self.broker.confirmed != item["sha256"]:
                        raise ValueError
                    statuses[key] = "synthetic_upload_confirmed"
            else:
                value = item["value"]
                if (
                    not value
                    or len(value) > 600
                    or (f["options"] and value not in f["options"])
                ):
                    raise ValueError
                if f["type"] == "radio":
                    target = self.page.get_by_role("radio", name=value, exact=True)
                    await target.check()
                    if not await target.is_checked():
                        raise ValueError
                elif f["type"] == "select-one":
                    await target.select_option(value)
                elif f["type"] in {
                    "text",
                    "email",
                    "tel",
                    "number",
                    "date",
                    "textarea",
                    "combobox",
                }:
                    await target.fill(value)
                else:
                    raise ValueError
                if await target.input_value() != value:
                    raise ValueError
                statuses[key] = "completed"
            self.completed.add(key)
        if self.broker.name == "autosave":
            await self.page.evaluate("window.saved")
        after = await self.inspect()
        result = {"statuses": statuses, "step": self.broker.step}
        if after["state"] != "inspected":
            return dict(result, state="blocked")
        if any(f["id"] not in fields for f in after["fields"]):
            return dict(result, state="conditional", next=after)
        for f in after["fields"]:
            if f["required"] and (f["validation"] or f["id"] not in self.completed):
                return dict(result, state="validation_failed", next=after)
        if not await self.page.locator("form").evaluate("e=>e.checkValidity()"):
            return dict(result, state="validation_failed", next=after)
        if self.broker.step < self.broker.policy.steps:
            button = self.page.locator("button[type=button][data-next]")
            if await button.count() != 1 or self.broker.name != "bilingual":
                return dict(result, state="blocked")
            # Move only to a registry-owned local step. Never dispatch a site click.
            self.broker.step += 1
            self.completed.clear()
            return dict(result, state="next", next=await self.load())
        if (
            await self.page.locator("button[type=button][data-review]").count() != 1
            or self.broker.blocked
        ):
            return dict(result, state="blocked")
        self.finished = True
        await self.page.locator("h2").evaluate(
            "e=>e.textContent='Ready for review · Nothing sent'"
        )
        return dict(result, state="review_ready")
