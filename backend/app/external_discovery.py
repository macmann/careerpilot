"""Bridge external providers to the canonical vacancy and discovery ledger."""

from time import monotonic
from uuid import UUID

from fastapi import HTTPException

from app.db import engine, now
from app.external_adapters import enrich_mcp, pages
from app.geography import Geography, search_plan
from app.integration_http import IntegrationError
from app.integration_schemas import IntegrationSettings
from app.integration_store import Meter, change_health, get_secret, lookup
from app.job_adapters import normalized_text
from app.job_store import persist, record, saved_description


def local_matches(posting, query):
    keywords = normalized_text(query["keywords"]).casefold().split()
    search = " ".join(
        (posting.title or "", posting.employer or "", posting.description or "")
    ).casefold()
    if posting.source in {"arbeitnow", "personio", "greenhouse", "lever"} and any(
        word not in search for word in keywords
    ):
        return False
    if query["country"] and posting.country and posting.country.upper() != query["country"]:
        return False
    if (
        query["city"]
        and posting.location
        and posting.source in {"arbeitnow", "personio", "greenhouse", "lever"}
        and query["city"].casefold() not in posting.location.casefold()
        and not query["radius_km"]
    ):
        return False
    if (
        query.get("work_arrangement")
        and posting.work_arrangement
        and query["work_arrangement"].casefold() != posting.work_arrangement.casefold()
    ):
        return False
    if (
        query.get("employment_type")
        and posting.employment_type
        and query["employment_type"].casefold() != posting.employment_type.casefold()
    ):
        return False
    return not (
        query.get("max_age_hours")
        and posting.posted
        and (now().date() - posting.posted).days * 24 > query["max_age_hours"] + 24
    )


def run_external(run, job, report, deadline, limits, request_count):
    from app.candidate_schemas import Jobs
    from app.discovery import eligible_owner, is_running, report_update, store_filter_decision

    settings = Geography.model_validate(job.configuration.get("geography", {}))
    queries = search_plan(job.configuration["queries"], settings, limits.max_queries)
    preferences = Jobs.model_validate(job.configuration["preferences"])
    successes = 0
    for target in job.configuration.get("external", []):
        identifier = UUID(target["id"])
        metrics = {"requests": 0, "encountered": 0}
        report["sources"][f"{target['provider']}:{identifier}"] = metrics
        meter = None
        try:
            with engine.begin() as db:
                if not is_running(db, run.id):
                    break
                row = lookup(db, job.candidate_id, identifier)
                if not row.enabled or row.revision != target["revision"]:
                    raise IntegrationError("disabled", "Provider configuration changed")
                if not eligible_owner(db, run):
                    raise IntegrationError("disabled", "Candidate account is unavailable")
                secret = get_secret(db, run, identifier)
            meter = Meter(
                job.candidate_id,
                row,
                execution=run.id,
                remaining=limits.max_requests - request_count,
                deadline=deadline,
                maximum=limits.max_response_kb * 1024,
            )
            if row.provider == "gmail":
                from app.gmail import sync_mailbox

                sync_mailbox(run, job.candidate_id, row, meter, metrics, report, limits.max_new)
            else:
                seen = set()
                provider_options = IntegrationSettings.model_validate(row.settings)
                detail_attempts = 0
                selected = [q for q in queries if q.get("adapter") in {None, row.provider}]
                if row.provider in {"personio", "arbeitnow"}:
                    # These APIs return the same feed for every local query.
                    iterations = selected[:1]
                else:
                    iterations = selected
                for query in iterations:
                    with engine.connect() as db:
                        if not is_running(db, run.id):
                            break
                    for postings, malformed in pages(meter, row, secret, query):
                        metrics["malformed"] = metrics.get("malformed", 0) + malformed
                        for posting in postings:
                            if (
                                metrics["encountered"] >= limits.max_listings_per_source
                                or monotonic() >= deadline
                            ):
                                break
                            identity = (posting.external_id, posting.source_url)
                            if identity in seen:
                                continue
                            seen.add(identity)
                            metrics["encountered"] += 1
                            if not any(
                                local_matches(posting, item)
                                for item in (
                                    selected
                                    if row.provider in {"personio", "arbeitnow"}
                                    else [query]
                                )
                            ):
                                metrics["filtered"] = metrics.get("filtered", 0) + 1
                                continue
                            with engine.begin() as db:
                                if not is_running(db, run.id):
                                    break
                                owner = eligible_owner(db, run)
                                if owner != job.candidate_id:
                                    raise IntegrationError(
                                        "disabled", "Candidate account is unavailable"
                                    )
                                result = persist(
                                    db,
                                    owner,
                                    posting,
                                    "external",
                                    run.id,
                                    allow_new=report["metrics"].get("new_vacancies", 0)
                                    < limits.max_new,
                                )
                                if "job_id" in result:
                                    store_filter_decision(
                                        db, owner, posting, result, preferences, run.id
                                    )
                                for key, amount in result.items():
                                    if type(amount) is int:
                                        metrics[key] = metrics.get(key, 0) + amount
                                        report["metrics"][key] = (
                                            report["metrics"].get(key, 0) + amount
                                        )
                                report_update(db, run.id, report)
                                selected_jd = (
                                    saved_description(
                                        db, owner, record(db, owner, UUID(result["job_id"]))
                                    )
                                    if (
                                        row.provider == "mcp"
                                        and "job_id" in result
                                        and provider_options.detail_tool
                                        and detail_attempts < provider_options.max_detail_requests
                                    )
                                    else None
                                )
                            if (
                                selected_jd
                                and not selected_jd.metadata["complete"]
                                and meter.remaining
                            ):
                                detail_attempts += 1
                                try:
                                    enriched = enrich_mcp(meter, posting, provider_options)
                                except IntegrationError as error:
                                    metrics["enrichment_error"] = error.status
                                    enriched = None
                                if enriched:
                                    with engine.begin() as db:
                                        if (
                                            is_running(db, run.id)
                                            and eligible_owner(db, run) == owner
                                        ):
                                            current = lookup(db, owner, row.id)
                                            if current.enabled and current.revision == row.revision:
                                                persist(
                                                    db,
                                                    owner,
                                                    enriched,
                                                    "mcp_detail",
                                                    run.id,
                                                    allow_new=False,
                                                )
                                                metrics["enriched"] = metrics.get("enriched", 0) + 1
                        if metrics["encountered"] >= limits.max_listings_per_source:
                            break
                    if metrics["encountered"] >= limits.max_listings_per_source:
                        break
            metrics["status"] = "completed" if meter.count else "skipped"
            if meter.count:
                successes += 1
                with engine.begin() as db:
                    change_health(db, row, "operational", last_success_at=now().isoformat())
        except IntegrationError as error:
            metrics.update(
                status="limited"
                if error.status in {"limited", "quota_exhausted", "rate_limited"}
                else "failed",
                error=str(error),
                reason=error.status,
            )
            if meter:
                with engine.begin() as db:
                    change_health(db, meter.row, error.status, last_error=str(error))
        except HTTPException:
            metrics.update(status="failed", error="Integration configuration is unavailable")
        except (ValueError, KeyError, TypeError):
            metrics.update(status="failed", error="Invalid provider configuration or response")
        if meter:
            metrics["requests"] = meter.count
            request_count += meter.count
        with engine.begin() as db:
            report_update(db, run.id, report)
    return request_count, successes
