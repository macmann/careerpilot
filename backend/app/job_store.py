"""Transactional vacancy identity, source sightings and independent assessment inputs."""

import re
from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from app.candidate import configuration, fingerprint, scope, snapshot
from app.db import now
from app.job_adapters import (
    extract_posting_html,
    normalize_url,
    normalized_text,
    posting_fields,
    source_identity,
    source_key,
)
from app.job_models import descriptions, duplicates, job_events, listings, vacancies
from app.job_schemas import Posting

FINAL_STATES = {"applied", "skipped_manual", "requires_review"}
JD_MINIMUM = 40


def event(db, owner, job, name, details=None, execution=None):
    db.execute(
        job_events.insert().values(
            candidate_id=owner,
            job_id=job,
            event=name,
            details=details or {},
            execution_id=execution,
        )
    )


def record(db, owner, job, include_merged=False):
    terms = [scope(vacancies, owner), vacancies.c.id == job]
    if not include_merged:
        terms.append(vacancies.c.merged_into.is_(None))
    existing = db.execute(sa.select(vacancies).where(*terms)).mappings().one_or_none()
    if not existing:
        raise HTTPException(404, "Vacancy not found")
    return existing


def saved_description(db, owner, row):
    selected = row.decision.get("jd_id")
    if not selected:
        return None
    return (
        db.execute(
            sa.select(descriptions).where(
                scope(descriptions, owner),
                descriptions.c.id == UUID(selected),
            )
        )
        .mappings()
        .one_or_none()
    )


def effective_availability(row):
    expires = row.details.get("expires")
    if expires and expires < now().date().isoformat():
        return "expired"
    return row.details.get("availability") or "unknown"


def stage_inputs(db, owner, row, jd=None):
    routing = configuration(db, owner, "ai-routing")["routes"]
    provider = configuration(db, owner, "ai-provider")

    def revision(domain):
        result = snapshot(db, owner, domain)
        return result.version if result else 0

    def model(task):
        configured = routing.get(task, {})
        return configured.get("primary") or provider["default_model"]

    checksum = jd.checksum if jd else None
    professional = fingerprint(
        {
            "jd": checksum,
            "profile": revision("professional-profile"),
            "weights": revision("professional-scoring"),
            "instructions": revision("instructions"),
            "schema": 1,
            "prompt": 1,
            "model": model("professional-assessment"),
        }
    )
    requirements = fingerprint(
        {
            "jd": checksum,
            "schema": 1,
            "prompt": 1,
            "model": model("language-requirements"),
        }
    )
    return {
        "professional": professional,
        "threshold": fingerprint(
            {"score": professional, "threshold": revision("professional-threshold")}
        ),
        "language_requirements": requirements,
        "language_eligibility": fingerprint(
            {
                "requirements": requirements,
                "proficiency": revision("languages"),
                "policy": revision("language-policy"),
            }
        ),
        "documents": fingerprint(
            {
                "jd": checksum,
                "profile": revision("professional-profile"),
                "cv": revision("active-master-cv"),
                "documents": revision("documents"),
                "prompt": 1,
                "template": 1,
                "model": model("cv-personalization"),
            }
        ),
        "jd_id": str(jd.id) if jd else None,
        "state": assessment_plan(
            row.state, effective_availability(row), bool(jd and jd.metadata["complete"])
        ),
    }


def assessment_plan(state, availability, has_description):
    if state in FINAL_STATES or state in {"skipped_preference", "preference_review"}:
        return state
    if availability in {"expired", "closed", "removed"}:
        return "unavailable"
    return "pending_assessment" if has_description else state


def changed_stages(previous, current):
    """Compare persisted stage fingerprints supplied by future assessment workers."""
    return [
        stage
        for stage in (
            "professional",
            "threshold",
            "language_requirements",
            "language_eligibility",
            "documents",
        )
        if previous.get(stage) != current.get(stage)
    ]


def cleaned(posting):
    values = posting.model_dump(mode="json", exclude={"description", "description_format"})
    content = posting.description
    if posting.description_format == "html" and content:
        extracted, content = extract_posting_html(content)
        values.update({key: value for key, value in extracted.items() if values.get(key) is None})
        if not content:
            content = None
    if content:
        for field, value in posting_fields(content).items():
            if values.get(field) is None:
                values[field] = value
    if not values.get("source_url") and not values.get("title"):
        raise ValueError("Provide the URL or job title for this description")
    if "\x00" in (content or "") or any(
        "\x00" in value for value in values.values() if isinstance(value, str)
    ):
        raise ValueError("Remove embedded null characters from this job data")
    for field in ("source_url", "application_url"):
        if values[field]:
            values[field] = normalize_url(values[field])
    if values["source_url"]:
        detected, identifier = source_identity(values["source_url"])
        if detected != "manual" and values["source"] == "manual":
            values["source"] = detected
        if values["source"] == detected and not values["external_id"]:
            values["external_id"] = identifier
    return Posting.model_validate({**values, "description": content}), values


def exact_listing(db, owner, posting, identity):
    matches = [listings.c.identity == identity]
    if posting.source_url:
        matches.append(listings.c.details["source_url"].as_string() == posting.source_url)
    return (
        db.execute(
            sa.select(listings)
            .where(
                scope(listings, owner),
                listings.c.source == posting.source,
                sa.or_(*matches),
            )
            .order_by((listings.c.identity == identity).desc(), listings.c.created_at)
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )


def requisition_matches(details, other):
    if not details["requisition"] or not other.get("requisition"):
        return False
    if (
        normalized_text(details["requisition"]).casefold()
        != normalized_text(other["requisition"]).casefold()
    ):
        return False
    for field in ("ats", "board"):
        if (
            details.get(field)
            and other.get(field)
            and details[field].casefold() != other[field].casefold()
        ):
            return False
    return True


def application_identity(url):
    if not url:
        return None
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    # Employer homepages and generic application landing pages do not identify vacancies.
    if not parts.query and (
        parts.path.rstrip("/").count("/") < 1
        or parts.path.rstrip("/").split("/")[-1].lower() in {"apply", "careers", "jobs", ""}
    ):
        return None
    return url


def matching_jobs(db, owner, details, employer_key):
    active = (scope(vacancies, owner), vacancies.c.merged_into.is_(None))
    conditions = []
    url = application_identity(details["application_url"])
    if url:
        conditions.append(vacancies.c.details["application_url"].as_string() == url)
    if employer_key:
        conditions.append(vacancies.c.employer_key == employer_key)
    if not conditions:
        return [], []
    rows = db.execute(
        sa.select(vacancies)
        .where(*active, sa.or_(*conditions))
        .order_by(vacancies.c.created_at)
        .limit(250)
    ).mappings()
    confirmed = {}
    possible = {}
    for row in rows:
        other = row.details
        distinct_requisition = bool(
            details.get("requisition")
            and other.get("requisition")
            and not requisition_matches(details, other)
        )
        if not distinct_requisition and (
            (
                employer_key
                and row.employer_key == employer_key
                and requisition_matches(details, other)
            )
            or (
                url
                and url == other.get("application_url")
                and (not employer_key or not row.employer_key or employer_key == row.employer_key)
            )
        ):
            confirmed[row.id] = row
            continue
        if distinct_requisition or not details["title"] or not other.get("title"):
            continue
        similarity = SequenceMatcher(
            None,
            normalized_text(details["title"]).casefold(),
            normalized_text(other["title"]).casefold(),
        ).ratio()
        location = details["location"] or details["city"]
        other_location = other.get("location") or other.get("city")
        if similarity >= 0.88 and (
            not location
            or not other_location
            or normalized_text(location).casefold() == normalized_text(other_location).casefold()
        ):
            possible[row.id] = {"title_similarity": round(similarity, 3), "employer": True}
    return list(confirmed.values()), list(possible.items())


def suggest(db, owner, job, other, evidence):
    left, right = sorted((job, other))
    result = db.scalar(
        insert(duplicates)
        .values(
            candidate_id=owner,
            left_id=left,
            right_id=right,
            evidence=evidence,
            status="pending",
        )
        .on_conflict_do_nothing(index_elements=["candidate_id", "left_id", "right_id"])
        .returning(duplicates.c.id)
    )
    return bool(result)


def sufficient(text):
    return (
        len(text) >= JD_MINIMUM
        and len(set(text.casefold().split())) >= 5
        and not text.endswith(("...", "…"))
        and not re.search(
            r"(?i)(sign in to (?:view|see)|click here to (?:read|view)|verify you are human|anmelden, um|full description (?:here|at)|enable javascript|access denied)",
            text,
        )
        and not re.fullmatch(r"https?://\S+", text)
    )


def track_jd(db, owner, job, listing, posting, method):
    if not posting.description:
        return None, "missing"
    text = normalized_text(posting.description)
    checksum = fingerprint(text)
    last = (
        db.execute(
            sa.select(descriptions)
            .where(
                descriptions.c.listing_id == listing,
            )
            .order_by(descriptions.c.created_at.desc(), descriptions.c.id.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    complete = (
        posting.description_status not in {"partial", "restricted"}
        and sufficient(text)
        and bool(posting.title or job.details.get("title"))
    )
    if last and last.checksum == checksum and last.metadata["complete"] == complete:
        return last, "unchanged"
    existing = saved_description(db, owner, job)
    if (
        not last
        and existing
        and existing.checksum == checksum
        and existing.metadata["complete"] == complete
    ):
        return existing, "unchanged"
    metadata = {
        "method": method,
        "version": 1,
        "language": posting.description_language,
        "complete": complete,
        "status": "complete" if complete else (posting.description_status or "partial"),
    }
    version = (
        db.execute(
            descriptions.insert()
            .values(
                candidate_id=owner,
                job_id=job.id,
                listing_id=listing,
                checksum=checksum,
                original=posting.description,
                normalized=text,
                metadata=metadata,
            )
            .returning(descriptions)
        )
        .mappings()
        .one()
    )
    return version, "changed" if last or existing else "new"


def persist(
    db,
    owner,
    posting,
    method,
    execution=None,
    allow_new=True,
    listing_override=None,
    enrichment_id=None,
):
    """Caller holds the candidate lock for all identity and association writes."""
    structured_html = posting.description_format == "html"
    posting, details = cleaned(posting)
    key = source_key(posting) or fingerprint(
        {
            "employer": details["employer"],
            **({"description": posting.description} if not details["employer"] else {}),
            "title": details["title"],
            "location": details["location"] or details["city"],
            "requisition": details["requisition"],
        }
    )
    identity = fingerprint(key)
    source = listing_override or exact_listing(db, owner, posting, identity)
    employer = normalized_text(posting.employer).casefold() if posting.employer else ""
    matches, potentials = matching_jobs(db, owner, details, employer)
    new = False
    if not source and posting.source_url and source_identity(posting.source_url)[1]:
        direct = (
            db.execute(
                sa.select(vacancies)
                .join(
                    listings,
                    listings.c.job_id == vacancies.c.id,
                )
                .where(
                    scope(listings, owner),
                    vacancies.c.merged_into.is_(None),
                    listings.c.details["source_url"].as_string() == posting.source_url,
                )
                .limit(3)
            )
            .mappings()
            .all()
        )
        matches = list({row.id: row for row in [*matches, *direct]}.values())
    if enrichment_id:
        job = record(db, owner, enrichment_id)
        if (
            job.state != "details_pending"
            or (source and source.job_id != job.id)
            or any(row.id != job.id for row in matches)
        ):
            return {"conflict": 1}
    elif source:
        job = record(db, owner, source.job_id)
    elif len(matches) == 1:
        job = matches[0]
    else:
        if not allow_new:
            return {"limited": 1}
        job = (
            db.execute(
                vacancies.insert()
                .values(
                    candidate_id=owner,
                    employer_key=employer,
                    details=details,
                    state="details_pending",
                    decision={},
                )
                .returning(vacancies)
            )
            .mappings()
            .one()
        )
        new = True
        event(db, owner, job.id, "discovered", {"source": posting.source}, execution)
    listed = {key: value for key, value in details.items() if value is not None}
    if source:
        db.execute(
            listings.update()
            .where(listings.c.id == source.id)
            .values(
                details={**source.details, **listed},
                last_seen_at=now(),
            )
        )
        listing = source.id
    else:
        listing = db.scalar(
            listings.insert()
            .values(
                candidate_id=owner,
                job_id=job.id,
                source=posting.source,
                identity=identity,
                details=listed,
            )
            .returning(listings.c.id)
        )
    existing = saved_description(db, owner, job)
    jd, revision = track_jd(
        db,
        owner,
        job,
        listing,
        posting,
        "pasted_html" if structured_html else method,
    )
    decision = dict(job.decision)
    # Explicit corrections win. Secondary copies never replace a complete selected JD.
    select_jd = jd and (
        not existing
        or (existing.listing_id == listing and jd.metadata["complete"])
        or method == "manual"
        or not existing.metadata["complete"]
    )
    if select_jd:
        decision["jd_id"] = str(jd.id)
    if revision in {"new", "changed"}:
        event(
            db,
            owner,
            job.id,
            "description_versioned",
            {
                "jd_id": str(jd.id),
                "selected_for_assessment": bool(select_jd),
            },
            execution,
        )
    state = job.state
    if state not in FINAL_STATES:
        selected = jd if select_jd else existing
        state = (
            "pending_assessment"
            if selected and selected.metadata["complete"]
            else "details_pending"
        )
    merged = dict(job.details)
    protected = set(decision.get("manual_fields", []))
    if method == "manual":
        protected.update(
            k
            for k in (
                "employer",
                "title",
                "city",
                "country",
                "employment_type",
                "work_arrangement",
                "location",
                "application_url",
            )
            if listed.get(k)
        )
        decision["manual_fields"] = sorted(protected)
    for field, value in listed.items():
        if field in {"source", "external_id", "source_url"}:
            continue
        if value != "unknown" and (
            method == "manual"
            or (source and field not in protected)
            or merged.get(field) in {None, "unknown"}
        ):
            merged[field] = value
    db.execute(
        vacancies.update()
        .where(vacancies.c.id == job.id)
        .values(
            details=merged,
            state=state,
            decision=decision,
            last_seen_at=now(),
            employer_key=normalized_text(merged.get("employer") or "").casefold(),
        )
    )
    reviews = 0
    for other in matches:
        if other.id != job.id:
            reviews += suggest(db, owner, job.id, other.id, {"conflicting_identity": True})
    for other, evidence in potentials:
        if other != job.id:
            reviews += suggest(db, owner, job.id, other, evidence)
    if not source or revision in {"new", "changed"}:
        event(
            db,
            owner,
            job.id,
            "source_added" if not source else "source_updated",
            {"source": posting.source, "listing_id": str(listing)},
            execution,
        )
    return {
        "job_id": str(job.id),
        "new_vacancies": int(new),
        "new_listings": int(not source),
        "reused_listings": int(bool(source)),
        "consolidated": int(not new and not source),
        "pending_assessment": int(
            state == "pending_assessment"
            and (new or bool(select_jd and revision in {"new", "changed"}))
        ),
        "jd_unchanged": int(revision == "unchanged"),
        "jd_changed": int(revision == "changed"),
        "missing_details": int(not posting.description),
        "previously_processed": int(job.state in FINAL_STATES),
        "potential_duplicates": reviews,
    }


def query_matches(posting, queries, preference):
    details = posting.model_dump()
    if posting.posted and preference["max_posting_age_hours"]:
        elapsed = now() - datetime.combine(posting.posted, datetime.min.time(), UTC)
        # Posting dates have day precision, so use the latest possible instant.
        if elapsed > timedelta(hours=preference["max_posting_age_hours"] + 24):
            return False
    if not queries:
        return True
    for query in queries:
        if query.adapter and query.adapter != posting.source:
            continue
        if query.keywords.casefold() not in (posting.title or "").casefold():
            continue
        for field in ("location", "country", "employment_type", "work_arrangement"):
            expected = getattr(query, field)
            if expected and details[field] and expected.casefold() not in details[field].casefold():
                break
        else:
            if (
                not query.max_age_hours
                or not posting.posted
                or (
                    now() - datetime.combine(posting.posted, datetime.min.time(), UTC)
                    <= timedelta(hours=query.max_age_hours + 24)
                )
            ):
                return True
    return False
