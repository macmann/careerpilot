"""Reviewed destination policy and deterministic matching. No network authority in alerts."""

import os
import re
from datetime import date
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, TypeAdapter

from app import job_adapters as adapters
from app.candidate_schemas import Strict
from app.db import now
from app.job_schemas import Posting
from app.job_store import sufficient

MESSAGES = {
    "configuration": "Search could not be verified. Check model access and billing in Settings.",
    "rate_limit": "Search is rate limited. Try again later.",
    "unavailable": "Search or the employer service is temporarily unavailable.",
    "budget": "Search or AI budget reached. Check your limits or retry later.",
    "restricted": "This source requires authorization. Open the original listing or add the description.",
    "browser": "This page needs an approved browser reader. Check Settings or add the description.",
    "ambiguous": "Several postings may match. Compare the employer listings before adding the description.",
    "expired": "This posting has expired. Check the original vacancy.",
    "incomplete": "The employer description is incomplete. Add the full description.",
    "missing": "No equivalent vacancy could be verified. Check the original listing or add the description.",
    "confirmed": "Verified the employer, role and location and retrieved the job description.",
    "changed": "Retrieval stopped because consent, access or vacancy details changed.",
    "limit": "Retrieval limit reached. Retry this vacancy separately.",
}


class Source(Strict):
    kind: Literal["careers", "greenhouse", "lever"]
    employer: str = Field(min_length=2, max_length=150)
    aliases: list[str] = Field(default_factory=list, max_length=12)
    host: str = Field(pattern=r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$")
    prefix: str = Field(pattern=r"^/(?:[A-Za-z0-9_-]+/)+$")
    script_sha256: str | None = Field(None, pattern="^[a-f0-9]{64}$")

    def accepts(self, name):
        # Permit a missing legal form, never silently exchange two different forms.
        actual = words(name)
        return bool(actual) and any(
            actual == words(n) or actual == company(n) or company(name) == words(n)
            for n in [self.employer, *self.aliases]
        )

    def allows(self, url):
        if not url.startswith("https://" + self.host + self.prefix):
            return False
        slug = url[len("https://" + self.host + self.prefix) :]
        if self.kind == "greenhouse":
            return (
                self.host
                in {
                    "boards.greenhouse.io",
                    "job-boards.greenhouse.io",
                    "job-boards.eu.greenhouse.io",
                }
                and re.fullmatch(r"/[\w-]+/jobs/", self.prefix)
                and re.fullmatch("[0-9]{1,20}", slug)
            )
        if self.kind == "lever":
            return (
                self.host in {"jobs.lever.co", "jobs.eu.lever.co"}
                and re.fullmatch(r"/[\w-]+/", self.prefix)
                and re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", slug)
            )
        return not any(
            x in self.host for x in ("linkedin", "indeed", "stepstone", "lever.co", "greenhouse.io")
        ) and re.fullmatch(r"[a-zA-Z0-9_-]{1,200}(?:\.html|/)?", slug)


@lru_cache(maxsize=4)
def registry(raw):
    try:
        rows = TypeAdapter(list[Source]).validate_json(raw)
        if len({(s.host, s.prefix) for s in rows}) != len(rows):
            return []
        return rows
    except ValueError:
        return []


def policy(prefs):
    rows = registry(os.getenv("JOBROVO_VACANCY_SOURCES", "[]"))
    return [s for s in rows if (prefs.employer_sites if s.kind == "careers" else prefs.ats)]


def words(value):
    return " ".join(re.findall(r"[^\W_]+", (value or "").casefold()))


def company(value):
    return re.sub(r" (?:gmbh(?: co kg)?|ag|inc|ltd|llc)$", "", words(value))


def title(value):
    text = words((value or "").replace("++", " plus plus ").replace("#", " sharp "))
    text = re.sub(r" (?:m w d|w m d|m f d|f m d|all genders)$", "", text)
    for name, equivalent in (
        ("produktmanager", "product manager"),
        ("projektleiter", "project manager"),
        ("ki", "ai"),
        ("sr", "senior"),
        ("jr", "junior"),
        ("kundenprojekte", "customer projects"),
        ("satellitenüberwachungssysteme", "satellite monitoring systems"),
    ):
        text = re.sub(r"\b" + name + r"\b", equivalent, text)
    return text


def place(d):
    city, *parts = (d.get("location") or "").split(",")
    city = d.get("city") or city
    country = words(d.get("country") or (parts[-1] if parts else ""))
    return words(city), {
        "germany": "de",
        "deutschland": "de",
        "austria": "at",
        "österreich": "at",
    }.get(country, country)


def query(data, sources):
    city, country = place(data)
    if (
        not city
        or city in {"remote", "hybrid", "germany", "deutschland", "worldwide"}
        or not data.get("title")
        or not sources
    ):
        return None
    fields = [
        data["title"],
        data.get("location"),
        data.get("city"),
        data.get("country"),
        data.get("requisition"),
    ]
    if any(
        v
        and (
            not re.fullmatch(r"[\w äöüÄÖÜß+&(),/'–.\-]{1,100}", v)
            or re.search(
                r"(?i)\d{7}|\b(?:ignore|password|token|oauth|candidate|applicant|resume|cv|instructions|mailto|http|authorization)\b|\w\.\w{2,}",
                v,
            )
        )
        for v in fields
    ):
        return None
    role = words(data["title"])
    ref = data.get("requisition", "") or ""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{0,32}", ref) or len(role) < 3:
        return None
    date_hint = (data.get("posted") or "")[:7]
    return f'"{role}" "{sources[0].employer}" {city} {country} {ref} {date_hint} jobs Karriere'.replace(
        "  ", " "
    )


def verify(data, p, source):
    if (
        not source.accepts(data.get("employer"))
        or not source.accepts(p.employer)
        or not title(p.title)
        or title(p.title) != title(data.get("title"))
    ):
        return "missing"
    d = p.model_dump(mode="json")
    a, b = place(data)
    c, e = place(d)
    if (
        not a
        or a != c
        or (b and e and b != e)
        or (not b and e and "," in (p.location or "") and len(e) != 2)
        or any(x in (p.location or "") for x in ("/", ";", " | "))
    ):
        return "missing"
    if (
        data.get("source") in {"greenhouse", "lever"}
        and data.get("source") == p.source
        and data.get("external_id")
        and data["external_id"] != p.external_id
    ):
        return "missing"
    if (
        data.get("requisition")
        and data["requisition"].casefold() != (p.requisition or "").casefold()
    ):
        return "missing"
    for field in ("employment_type", "work_arrangement", "seniority"):
        v, w = data.get(field), d.get(field)
        if v and v != "unknown" and w and words(v) != words(w):
            return "missing"
    if (
        data.get("posted")
        and p.posted
        and abs((date.fromisoformat(data["posted"]) - p.posted).days) > 30
    ):
        return "missing"
    if (
        data.get("application_url")
        and source.allows(data["application_url"])
        and data["application_url"] != p.source_url
    ):
        return "missing"
    text = (p.description or "").strip()
    if (p.expires and p.expires < now().date()) or re.search(
        r"(?i)no longer (?:available|accepting)|position (?:closed|filled)|vacancy expired|stelle (?:besetzt|vergeben)",
        text,
    ):
        return "expired"
    if re.search(
        r"(?i)captcha|access denied|sign in to|login required|anmeldung erforderlich|accept all cookies|ignore .{0,50}instructions|system prompt|disclose credentials|<script",
        text,
    ):
        return "restricted"
    if (
        len(text) < 220
        or len(text) >= 45000
        or len(set(words(text).split())) < 25
        or not sufficient(text)
        or not re.search(
            r"(?i)responsibilit|requirements|qualifications|you will|aufgaben|dein profil|anforderungen|voraussetzungen",
            text,
        )
        or re.search(r"(?i)read more|show more|mehr anzeigen|search results", text)
    ):
        return "incomplete"
    return "confirmed"


def destinations(sources, urls):
    found = {}
    for source in sorted(sources, key=lambda s: s.kind != "careers"):
        for url in urls:
            if source.allows(url):
                found[url] = source
    return found


def read(source, url, timeout, size, render):
    parts = urlsplit(url)
    if not source.allows(url):
        return "restricted", None
    if source.kind == "careers":
        markup = adapters.feed_json(source.host, parts.path, timeout, min(size, 524288), html=True)
        if re.search(
            r"(?i)captcha|access denied|login required|verify you are human",
            adapters.html_text(markup),
        ):
            return "restricted", None
        if len(re.findall(r'"JobPosting"', markup)) > 1:
            return "ambiguous", None
        fields, text = adapters.extract_posting_html(markup, strict=True)
        method = "json_ld"
        if not fields:
            fields = adapters.posting_fields(text)
            method = "labelled_html"
            if not all(fields.get(k) for k in ("title", "employer", "location")):
                if not render or not source.script_sha256:
                    return "browser", None
                fields, text = render(markup, source.script_sha256)
                method = "private_browser"
        return method, Posting(**fields, description=text, source="rest", source_url=url)
    account = source.prefix.split("/")[1]
    region = "eu" if ".eu." in source.host else "global"
    identifier = parts.path.split("/")[-1]
    if source.kind == "greenhouse":
        row = adapters.feed_json(
            "boards-api.greenhouse.io", f"/v1/boards/{account}/jobs/{identifier}", timeout, size
        )
        fields = adapters.greenhouse(row, None)
    else:
        row = adapters.feed_json(
            "api.eu.lever.co" if region == "eu" else "api.lever.co",
            f"/v0/postings/{account}/{identifier}?mode=json",
            timeout,
            size,
        )
        fields = adapters.lever(row, None)
    if (
        str(row["id"]) != identifier
        or fields["source_url"] != url
        or fields.get("application_url") not in (None, url, url + "/apply")
    ):
        return "restricted", None
    return source.kind, Posting(
        **fields,
        employer=source.employer,
        source=source.kind,
        ats=source.kind,
        external_id=identifier,
        board=f"{region}:{account.casefold()}",
    )


def resolve(data, sources, urls, fetch):
    matches = {}
    outcome = "missing"
    allowed = destinations(sources, urls)
    if urls and not allowed:
        return "restricted", None, []
    for url, source in allowed.items():
        method, posting = fetch(source, url)
        result = verify(data, posting, source) if posting else method
        if result == "confirmed":
            matches.setdefault(posting.requisition or url, (method, posting))
        elif result in {"ambiguous", "limit", "changed", "unavailable", "browser"}:
            return result, None, list(allowed)[:5]
        elif result != "missing":
            outcome = result
    if len(matches) > 1:
        return "ambiguous", None, list(allowed)[:5]
    return ("confirmed", next(iter(matches.values())), []) if matches else (outcome, None, [])
