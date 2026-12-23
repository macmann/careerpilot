"""Reconcile incomplete listings against explicit candidate board grants, without fetching their URLs."""

from urllib.parse import urlsplit

import sqlalchemy as sa

from app.candidate import fingerprint, scope
from app.discovery import enqueue, settings_for
from app.job_adapters import normalized_text
from app.job_models import discovery_runs, job_events, listings, vacancies
from app.job_store import event
from app.models import runs


def targets(db, owner, ids):
    boards = {
        (b.adapter, b.region, b.account.casefold()): b
        for b in settings_for(db, owner, "job-sources").boards
        if b.enabled and b.authorized
    }
    result = {}
    if not boards:
        return result
    for row in db.execute(
        sa.select(listings)
        .where(
            scope(listings, owner),
            listings.c.job_id.in_(ids),
            listings.c.source.in_(("greenhouse", "lever")),
        )
        .order_by(listings.c.created_at, listings.c.id)
    ).mappings():
        address = row.details.get("source_url")
        if not address:
            continue
        parts = urlsplit(address)
        account = parts.path.strip("/").split("/")[0].casefold()
        region = (
            "eu"
            if parts.hostname in {"jobs.eu.lever.co", "job-boards.eu.greenhouse.io"}
            else "global"
        )
        if row.details.get("board") and ":" in row.details["board"]:
            region, account = row.details["board"].split(":", 1)
        board = boards.get((row.source, region, account.casefold()))
        if board:
            result.setdefault(
                row.job_id,
                {
                    "adapter": row.source,
                    "region": region,
                    "account": account.casefold(),
                    "url": address,
                    "external_id": row.details.get("external_id"),
                    "grant": fingerprint(board.model_dump(mode="json")),
                },
            )
    for job in db.execute(
        sa.select(vacancies).where(
            scope(vacancies, owner), vacancies.c.id.in_(ids), vacancies.c.state == "details_pending"
        )
    ).mappings():
        if job.id in result:
            continue
        data = job.details
        title = data.get("title")
        employer = data.get("employer")
        location = data.get("city") or data.get("location")
        if not title or not employer or not location:
            continue
        options = [
            b
            for b in boards.values()
            if normalized_text(b.employer).casefold() == normalized_text(employer).casefold()
        ]
        if len(options) == 1:
            board = options[0]
            result[job.id] = {
                "adapter": board.adapter,
                "account": board.account.casefold(),
                "region": board.region,
                "grant": fingerprint(board.model_dump(mode="json")),
                "title": title,
                "location": location,
                "job": str(job.id),
            }
    return result


def select_postings(target, postings, complete):
    if target.get("job"):

        def key(text):
            return normalized_text(text or "").casefold()

        if not complete:
            return []
        rows = [
            p
            for p in postings
            if key(p.title) == key(target["title"])
            and key(target["location"]) in {key(p.location), key(p.city)}
        ]
    else:
        rows = [
            p
            for p in postings
            if (target.get("external_id") and target["external_id"] == p.external_id)
            or target["url"] == p.source_url
        ]
    return rows if len(rows) == 1 else []


def states(db, owner, jobs):
    index = {j.id: j for j in jobs if j.state == "details_pending"}
    if not index:
        return {}
    allowed = targets(db, owner, index.keys())
    previous = {}
    for row in db.execute(
        sa.select(job_events.c.job_id, job_events.c.details, runs.c.status, discovery_runs.c.report)
        .outerjoin(runs, runs.c.id == job_events.c.execution_id)
        .outerjoin(discovery_runs, discovery_runs.c.execution_id == runs.c.id)
        .where(
            scope(job_events, owner),
            job_events.c.job_id.in_(list(index)),
            job_events.c.event == "enrichment",
        )
        .distinct(job_events.c.job_id)
        .order_by(job_events.c.job_id, job_events.c.created_at.desc(), job_events.c.id.desc())
    ).mappings():
        previous[row.job_id] = row
    from app import vacancy_search
    from app.vacancy_resolution import MESSAGES

    search = vacancy_search.settings(db, owner)
    permission = vacancy_search.grant(search)
    output = {}
    for identifier, job in index.items():
        target = allowed.get(identifier)
        key = fingerprint(
            {
                "target": target,
                "jd": job.decision.get("jd_id"),
                "title": job.details.get("title"),
                "url": job.details.get("source_url"),
            }
        )
        last = previous.get(identifier)
        same = last and last.details["key"] == key
        count = last.details["attempt"] if same else 0
        if not target:
            state = "retrieval_unavailable"
            reason = (
                "No permitted source could be matched safely. Add the job description to continue."
            )
        elif last and last.status in {"running", "queued"}:
            state = "retrieving"
            reason = "Checking the authorized employer feed."
        elif count:
            state = "input_required"
            reason = "The feed returned no complete description. Check the listing or paste the full text."
            for source in (last.report or {}).get("sources", {}).values():
                if source.get("limited_listings") or source.get("malformed"):
                    reason = (
                        "The feed was incomplete. Confirm the original vacancy before continuing."
                    )
                elif source.get("target_missing"):
                    reason = "Listing absent from the authorized feed sample. Paste the full description."
                elif source.get("status") == "failed":
                    reason = "Employer feed failed. Retry or paste the full description."
            if last.status == "failed" and count < 2:
                state = "retry_pending"
                reason = "The retrieval was interrupted or failed. One retry is available."
        else:
            state = "retrieval_available"
            reason = "An authorized employer feed is available."
        if not job.details.get("title") and state in {"input_required", "retrieval_unavailable"}:
            reason += " Add the job title."
        links = []
        shared = None
        is_search = False
        if search["preferences"]["enabled"] and (
            not target or state == "input_required" or (last and last.details.get("feed") == key)
        ):
            alternative = vacancy_search.target(search, job, permission) if permission else None
            if alternative:
                is_search = True
                feed = key
                target = {**alternative, "feed": feed}
                key = fingerprint(target)
                same = last and last.details["key"] == key
                count = last.details["attempt"] if same else 0
                outcome = (
                    (last.report or {}).get("resolution", {}).get(str(identifier), {})
                    if same
                    else {}
                )
                code = outcome.get("code", "unavailable")
                links = outcome.get("links", [])
                if last and last.status in {"running", "queued"}:
                    state = "retrieving"
                    reason = outcome.get("stage", "Searching approved employer sites.")
                elif search["limited"] or code in {"budget", "configuration", "rate_limit"}:
                    shared = "budget" if search["limited"] else code
                    state = "input_required"
                    reason = MESSAGES[shared]
                elif count and (
                    code != "unavailable" or count >= search["preferences"]["attempts"]
                ):
                    state = "input_required"
                    reason = MESSAGES[code]
                elif job.created_at.isoformat() < search["since"]:
                    state = "input_required"
                    reason = "Search is available. Retry this older vacancy to start."
                else:
                    state = "retry_pending" if count else "retrieval_available"
                    reason = "Ready to search approved employer sites."
                if count >= search["preferences"]["attempts"]:
                    target = None
            elif not search["verified"] and not target:
                shared = "configuration"
                reason = search["message"]
        output[identifier] = {
            "retry": bool(target),
            "search": is_search,
            "links": links,
            "shared": shared,
            "state": state,
            "reason": reason,
            "key": key,
            "attempt": count,
            "target": target,
            "recorded": bool(same),
        }
    return output


def queue(db, actor, owner, job, correlation, info, trigger):
    execution = enqueue(db, actor, owner, correlation, trigger=trigger, target=info["target"])
    event(
        db,
        owner,
        job.id,
        "enrichment",
        {"key": info["key"], "attempt": info["attempt"] + 1, "feed": info["target"].get("feed")},
        execution,
    )
    return execution
