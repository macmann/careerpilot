"""One bounded resolution operation per target, under the discovery run's durable lease."""

import json
from time import monotonic
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from redis.exceptions import RedisError

from app import discovery
from app import vacancy_resolution as resolution
from app import vacancy_search as search
from app.agent_policy import get_agent
from app.candidate import fingerprint, scope
from app.candidate_jobs import BudgetError
from app.db import engine, redis
from app.job_adapters import FeedError
from app.job_models import listings, vacancies
from app.job_store import event, persist
from app.models import runs
from app.resources import read_settings
from app.vacancy_reader import offline_reader


def current(db, run, owner, item):
    if (
        discovery.eligible_owner(db, run) != owner
        or db.scalar(sa.select(runs.c.status).where(runs.c.id == run.id).with_for_update())
        != "running"
        or not discovery.is_running(db, run.id)
    ):
        return None

    if not read_settings(db, run).execution_enabled:
        return None
    agent = get_agent(db, owner)
    if agent and agent.state != "active":
        return None
    row = (
        db.execute(
            sa.select(vacancies).where(
                scope(vacancies, owner),
                vacancies.c.id == UUID(item["job"]),
                vacancies.c.state == "details_pending",
                vacancies.c.merged_into.is_(None),
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        return None
    state = search.settings(db, owner)
    target = search.target(state, row)
    if target and all(item.get(k) == v for k, v in target.items()):
        return row, search.Preferences(**state["preferences"])
    return None


def cached(key):
    try:
        value = redis.get(key)
        if value is not None:
            return json.loads(value)
    except (RedisError, ValueError):
        pass
    return None


def process(run, job, report, target, limits, deadline):
    owner = job.candidate_id
    metrics = report["metrics"]
    metrics.update(search_requests=0, pages=0, cache_hits=0, browser_ms=0, resolved=0)
    report["resolution"] = {}

    def remaining():
        if metrics["search_requests"] + metrics["pages"] >= limits.max_requests:
            return 0
        return min(limits.timeout_seconds, int(deadline - monotonic()))

    def one(item, out):
        with engine.begin() as db:
            context = current(db, run, owner, item)
            if not context:
                return "changed"
            row, prefs = context
            sources = [s for s in resolution.policy(prefs) if s.accepts(row.details["employer"])]
            domains = list(dict.fromkeys(s.host for s in sources))[:20]
            known = db.scalars(
                sa.select(listings.c.details["source_url"].as_string())
                .where(scope(listings, owner), listings.c.job_id == row.id)
                .limit(20)
            ).all()
            urls = list(resolution.destinations(sources, [url for url in known if url]))
        pages = 0

        def fetch(source, url):
            nonlocal pages
            if pages >= prefs.pages or remaining() < 1:
                return "limit", None
            with engine.begin() as db:
                if not current(db, run, owner, item):
                    return "changed", None
                out["stage"] = "Reading and verifying the employer posting."
                discovery.report_update(db, run.id, report)
            pages += 1
            metrics["pages"] += 1
            reader = offline_reader(run, owner) if prefs.browser else None

            def render(markup, digest):
                start = monotonic()
                try:
                    if deadline - start < 10:
                        raise HTTPException(408)
                    return reader(markup, digest)
                finally:
                    metrics["browser_ms"] += round((monotonic() - start) * 1000)

            try:
                timeout = max(1, min(limits.timeout_seconds, int(deadline - monotonic())))
                return resolution.read(
                    source, url, timeout, limits.max_response_kb * 1024, render if reader else None
                )
            except HTTPException:
                return "browser", None
            except FeedError as exc:
                if "HTTP 404" in str(exc) or "HTTP 410" in str(exc):
                    return "expired", None
                if "HTTP 4" in str(exc) and "429" not in str(exc):
                    return "restricted", None
                return "unavailable", None
            except (
                TypeError,
                KeyError,
                AttributeError,
                ValueError,
                RecursionError,
                OverflowError,
                OSError,
            ):
                return "incomplete", None

        provider = "existing listing"
        result = "missing"
        if urls:
            result, pair, links = resolution.resolve(row.details, sources, urls, fetch)
        if result in {"missing", "incomplete", "restricted", "expired"}:
            provider = "OpenAI"
            query = resolution.query(row.details, sources)
            key = "vacancy-search:" + fingerprint(
                [str(owner), item["grant"], item["identity"], query]
            )
            urls = cached(key)
            if urls is None:
                if remaining() < 1:
                    return "limit"
                try:
                    with engine.begin() as db:
                        if not current(db, run, owner, item):
                            return "changed"
                        reservation = search.reserve(db, owner, prefs, run.id)
                        out["stage"] = "Searching approved employer sites."
                        discovery.report_update(db, run.id, report)
                except BudgetError:
                    return "budget"
                hits, error, update = search.request(
                    reservation, prefs.model, query, domains, max(1, remaining())
                )
                metrics["search_requests"] += 1
                report["ai_calls"] += 1
                with engine.begin() as db:
                    db.execute(update)
                    if not current(db, run, owner, item):
                        return "changed"
                if error:
                    return error
                urls = [h.url for h in hits[: prefs.results] if "\x00" not in h.url]
                if urls:
                    urls = list(resolution.destinations(sources, urls)) or ["restricted"]
                try:
                    redis.setex(key, prefs.cache_hours * 3600, json.dumps(urls))
                except RedisError:
                    pass
            else:
                metrics["cache_hits"] += 1
            result, pair, links = resolution.resolve(row.details, sources, urls, fetch)
        out["links"] = links
        if result == "confirmed":
            method, posting = pair
            with engine.begin() as db:
                if not current(db, run, owner, item):
                    return "changed"
                saved = persist(
                    db, owner, posting, method, run.id, allow_new=False, enrichment_id=row.id
                )
                if saved.get("conflict"):
                    return "ambiguous"
                event(
                    db,
                    owner,
                    row.id,
                    "resolution",
                    {
                        "outcome": "confirmed",
                        "method": method,
                        "url": posting.source_url,
                        "evidence": ["employer", "title", "location"],
                        "provider": provider,
                    },
                    run.id,
                )
                metrics["resolved"] += 1
        return result

    for item in target.get("batch", [target]):
        out = report["resolution"][item["job"]] = {}
        code = one(item, out)
        out.pop("stage", None)
        out["code"] = code
        if code in {"budget", "rate_limit", "configuration", "changed"}:
            for waiting in target.get("batch", []):
                report["resolution"].setdefault(waiting["job"], {"code": code})
            break
    report["status"] = "completed"
    return report
