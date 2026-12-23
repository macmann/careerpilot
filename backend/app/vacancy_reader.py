"""One operator-approved public listing per account. No URL from an email is fetched."""

import json
import os
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from fastapi import HTTPException

from app.job_adapters import FeedError, extract_posting_html, feed_json, normalized_text
from app.job_schemas import Posting


def read(board, timeout, size, render=None):
    if not board.authorized or not board.enabled:
        raise FeedError("Listing access disabled")
    try:
        url = json.loads(os.getenv("JOBROVO_PUBLIC_LISTINGS") or "{}")[board.account]
        if not re.fullmatch(r"https://[a-z0-9.-]+/[a-zA-Z0-9_./%-]+", url):
            raise ValueError
        parts = urlsplit(url)
        if any(site in parts.hostname for site in ("linkedin", "indeed", "stepstone")):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise FeedError("An approved public employer page is required") from None
    markup = feed_json(parts.hostname, parts.path, timeout, min(size, 512 * 1024), html=True)
    try:
        if len(re.findall(r'"JobPosting"', markup)) > 1:
            raise FeedError("Ambiguous vacancy page")
        fields, text = extract_posting_html(markup)
        if not fields and render:
            fields, text = render(markup)
        if (
            not fields.get("title")
            or normalized_text(fields.get("employer", "")).casefold()
            != normalized_text(board.employer).casefold()
        ):
            raise FeedError("Employer or role could not be verified")
        posting = Posting(
            **fields,
            description=text,
            source_url=url,
            description_status="partial" if len(text) < 180 else None,
        )
        if posting.expires and posting.expires < datetime.now(UTC).date():
            raise FeedError("Vacancy expired")
        return [posting], 0, 1
    except (ValueError, TypeError, RecursionError, HTTPException):
        raise FeedError("The listing could not be read safely") from None


def offline_reader(run, owner):
    from app.private_browser import call, enabled
    from app.private_grants import DESTINATION, OFFLINE

    if (
        not enabled()
        or DESTINATION != OFFLINE
        or str(run.user_id) not in os.getenv("PRIVATE_BROWSER_USERS", "").split(",")
        or os.getenv("PRIVATE_BROWSER_DESTINATION") != "display-check"
    ):
        return None

    def render(markup, digest=None):
        claims = {
            "workspace": str(run.workspace_id),
            "candidate": str(owner),
            "login": str(run.id),
            "destination": OFFLINE,
        }
        data = call("vacancy-read", claims, payload={"html": markup, "script_sha256": digest})
        return data["fields"], data["text"]

    return render
