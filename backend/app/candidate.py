"""Candidate-owned facts and independent configuration snapshots."""

import hashlib
import json
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import insert

from app.candidate_schemas import DOMAINS, FACTS, PROFESSIONAL, Jobs, LanguagePolicy, Level, Strict
from app.db import audit, now, owned
from app.models import candidate_versions, cv_versions, facts, profiles
from app.platform_services import PLATFORM_DOMAINS, lock_ai, save_shared, shared
from app.security import DB, Actor

router = APIRouter()
VERIFIED = ("verified", "corrected")


def validated(schema, value):
    try:
        return schema.model_validate(value).model_dump(mode="json")
    except ValidationError as error:
        issue = error.errors(include_input=False, include_context=False)[0]
        field = ".".join(map(str, issue["loc"]))
        message = issue["msg"].removeprefix("Value error, ")
        raise HTTPException(422, f"{field}: {message}" if field else message) from None


def candidate(db, actor, lock=False, create=False):
    query = sa.select(profiles.c.id).where(owned(profiles, actor, "owner_user_id"))
    record = db.scalar(query.with_for_update() if lock else query)
    if record is None and create:
        from app.db import config

        db.execute(
            insert(profiles)
            .values(
                workspace_id=actor.workspace_id,
                owner_user_id=actor.user_id,
                display_name=actor.display_name,
                status="active",
                locale="en",
                timezone=config.default_timezone,
                country="",
                city="",
                description="",
            )
            .on_conflict_do_nothing(index_elements=["workspace_id", "owner_user_id"])
        )
        record = db.scalar(query.with_for_update() if lock else query)
    return record


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def snapshot(db, candidate_id, domain):
    if candidate_id and domain in {"ai-provider", "ai-key-revision", "ai-routing", "ai-connection"}:
        from app.personal_ai import resolve

        personal = resolve(db, candidate_id, domain)
        if personal:
            return personal
    if domain in PLATFORM_DOMAINS:
        return shared(db, "ai-provider" if domain == "ai-key-revision" else domain)
    return candidate_snapshot(db, candidate_id, domain)


def candidate_snapshot(db, candidate_id, domain):
    return (
        db.execute(
            sa.select(candidate_versions)
            .where(
                candidate_versions.c.candidate_id == candidate_id,
                candidate_versions.c.domain == domain,
            )
            .order_by(candidate_versions.c.version.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )


def configuration(db, candidate_id, domain):
    row = snapshot(db, candidate_id, domain)
    values = row.value if row else DOMAINS[domain]().model_dump(mode="json")
    if domain == "adaptive-browser":
        personal = candidate_snapshot(db, candidate_id, "browser-profile-selection")
        if personal is None:
            personal = candidate_snapshot(db, candidate_id, "adaptive-browser")
        values = {
            **values,
            "default_profile_id": personal.value.get("default_profile_id") if personal else None,
        }
    return values


def version(db, candidate_id, domain, value):
    """Call while holding the candidate row lock."""
    previous = candidate_snapshot(db, candidate_id, domain)
    if previous and previous.value == value:
        return previous.version
    number = previous.version + 1 if previous else 1
    db.execute(
        candidate_versions.insert().values(
            candidate_id=candidate_id,
            domain=domain,
            version=number,
            value=value,
        )
    )
    return number


def scope(table, candidate_id):
    return table.c.candidate_id == candidate_id


def bump_facts(db, candidate_id, section):
    sections = PROFESSIONAL if section in PROFESSIONAL else {section}
    rows = db.execute(
        sa.select(facts.c.id, facts.c.section, facts.c.value)
        .where(
            scope(facts, candidate_id),
            facts.c.section.in_(sections),
            facts.c.status.in_(VERIFIED),
        )
        .order_by(facts.c.id)
    ).mappings()
    values = [{"id": str(row.id), "section": row.section, "value": row.value} for row in rows]
    domain = "professional-profile" if section in PROFESSIONAL else section
    version(db, candidate_id, domain, {"fingerprint": fingerprint(values)})


def reconfirmation(candidate_id, active):
    from app.library_store import evidence_reconfirmation

    stale_cv = sa.false()
    if active and active.value["id"]:
        stale_cv = sa.and_(
            facts.c.cv_id.is_not(None),
            facts.c.cv_id != UUID(active.value["id"]),
            facts.c.verified_at < active.created_at,
        )
    return sa.and_(
        scope(facts, candidate_id),
        facts.c.status.in_(VERIFIED),
        sa.or_(stale_cv, evidence_reconfirmation()),
    )


def cv_analysis(db, owner, active=None):
    """One current interpretation for the active CV, including legacy failed attempts."""
    from app.models import ai_jobs, runs

    query = (
        sa.select(runs.c.id, runs.c.status, runs.c.result)
        .join_from(runs, ai_jobs, ai_jobs.c.execution_id == runs.c.id)
        .where(scope(ai_jobs, owner), runs.c.run_type == "cv-parsing")
    )
    if active:
        query = query.where(ai_jobs.c.cv_id == active)
    else:
        query = query.join(cv_versions, cv_versions.c.id == ai_jobs.c.cv_id).where(
            scope(cv_versions, owner), cv_versions.c.active
        )
    row = db.execute(
        query.order_by(runs.c.created_at.desc(), runs.c.id.desc()).limit(1)
    ).one_or_none()
    if not row:
        return None
    return {"id": row.id, "status": "partial" if (row.result or {}).get("partial") else row.status}


def summary(db, candidate_id):
    rows = db.execute(
        sa.select(
            facts.c.section,
            facts.c.status,
            sa.func.count().label("count"),
        )
        .where(scope(facts, candidate_id))
        .group_by(facts.c.section, facts.c.status)
    ).all()
    verified = {row.section for row in rows if row.status in VERIFIED}
    pending = sum(row.count for row in rows if row.status == "pending")
    active = db.scalar(
        sa.select(cv_versions.c.id).where(
            scope(cv_versions, candidate_id),
            cv_versions.c.active,
        )
    )
    analysis = cv_analysis(db, candidate_id, active) if active else None
    active_revision = snapshot(db, candidate_id, "active-master-cv")
    needs_reconfirmation = db.scalar(
        sa.select(sa.func.count())
        .select_from(facts)
        .where(
            reconfirmation(candidate_id, active_revision),
        )
    )
    jobs = configuration(db, candidate_id, "jobs")
    provider = configuration(db, candidate_id, "ai-provider")
    connection = snapshot(db, candidate_id, "ai-connection")
    checks = {
        "personal_details": "personal" in verified,
        "professional_history": bool(verified & (PROFESSIONAL - {"personal"})),
        "languages": "languages" in verified,
        "target_roles": bool(jobs["roles"]),
        "professional_threshold": configuration(db, candidate_id, "professional-threshold")[
            "minimum"
        ]
        is not None,
    }
    return {
        "checks": checks,
        "completeness": round(100 * sum(checks.values()) / len(checks)),
        "verified_count": sum(row.count for row in rows if row.status in VERIFIED),
        "pending_count": pending,
        "reconfirmation_count": needs_reconfirmation,
        "active_cv": active,
        "cv_analysis": analysis,
        "onboarding": configuration(db, candidate_id, "onboarding"),
        "ready_for_assessment": all(checks.values())
        and not pending
        and not needs_reconfirmation
        and (not analysis or analysis["status"] == "succeeded"),
        "personal_ai": bool(connection and connection.version < 0),
        "provider_status": connection.value["status"]
        if provider["enabled"] and connection
        else "disabled"
        if not provider["enabled"]
        else "untested",
        "model": provider["default_model"],
        "mode": configuration(db, candidate_id, "automation")["mode"],
        "threshold": configuration(db, candidate_id, "professional-threshold")["minimum"],
        "application_execution": "planned",
    }


@router.get("/profile/field-schemas")
def field_schemas(actor: Actor):
    settings = {
        name: schema.model_json_schema()
        for name, schema in DOMAINS.items()
        if actor.platform_admin or name not in PLATFORM_DOMAINS
    }
    if "adaptive-browser" in settings:
        settings["adaptive-browser"]["properties"].pop("default_profile_id", None)
    return {
        "facts": {name: schema.model_json_schema() for name, schema in FACTS.items()},
        "settings": settings,
    }


@router.get("/profile/completeness")
def readiness(actor: Actor, db: DB):
    return summary(db, candidate(db, actor))


@router.get("/profile/export")
def export_profile(actor: Actor, db: DB):
    owner = candidate(db, actor)
    from app.library_models import fact_evidence, library_documents
    from app.library_store import view as library_view

    return {
        "profile": dict(
            db.execute(sa.select(profiles).where(profiles.c.id == owner)).mappings().one()
        )
        if owner
        else None,
        "facts": [
            dict(row) for row in db.execute(sa.select(facts).where(scope(facts, owner))).mappings()
        ],
        "supporting_documents": [
            {
                **library_view(db, actor, row),
                "extracted_pages": (row.extracted or {}).get("pages", []),
            }
            for row in db.execute(
                sa.select(library_documents).where(scope(library_documents, owner))
            ).mappings()
        ],
        "supporting_fact_evidence": [
            dict(row)
            for row in db.execute(
                sa.select(fact_evidence).where(scope(fact_evidence, owner))
            ).mappings()
        ],
        "preferences": {
            domain: configuration(db, owner, domain)
            for domain in DOMAINS
            if domain not in PLATFORM_DOMAINS
        },
        "documents": [
            dict(row)
            for row in db.execute(
                sa.select(
                    cv_versions.c.id,
                    cv_versions.c.filename,
                    cv_versions.c.file_id,
                    cv_versions.c.active,
                ).where(scope(cv_versions, owner), cv_versions.c.deleted_at.is_(None))
            ).mappings()
        ],
    }


def threshold_gate(score: int | None, minimum: int | None):
    if score is None or minimum is None:
        return "review"
    if not 0 <= score <= 100 or not 0 <= minimum <= 100:
        raise ValueError("Professional scores and thresholds must be between 0 and 100")
    return "pass" if score >= minimum else "fail"


@router.get("/profile/knowledge/{section}")
def list_facts(
    section: str,
    actor: Actor,
    db: DB,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    if section not in FACTS:
        raise HTTPException(404, "Unknown profile section")
    owner = candidate(db, actor)
    active = snapshot(db, owner, "active-master-cv")
    return [
        dict(row)
        for row in db.execute(
            sa.select(
                facts,
                sa.func.coalesce(
                    reconfirmation(owner, active),
                    False,
                ).label("reconfirmation_required"),
            )
            .where(
                scope(facts, owner),
                facts.c.section == section,
            )
            .order_by(facts.c.created_at.desc(), facts.c.id)
            .limit(limit)
            .offset(offset)
        ).mappings()
    ]


class FactChange(Strict):
    value: dict | None = None
    reject: bool = False


@router.post("/profile/knowledge/{section}", status_code=201)
@router.put("/profile/knowledge/{section}/{record_id}")
def change_fact(
    section: str,
    data: FactChange,
    request: Request,
    actor: Actor,
    db: DB,
    record_id: UUID | None = None,
):
    if section not in FACTS:
        raise HTTPException(404, "Unknown profile section")
    owner = candidate(db, actor, lock=True, create=True)
    identity = (scope(facts, owner), facts.c.section == section, facts.c.id == record_id)
    existing = db.execute(sa.select(facts).where(*identity)).mappings().one_or_none()
    if record_id and not existing:
        raise HTTPException(404, "Candidate fact not found")
    if existing and existing.status in {"rejected", "superseded"}:
        raise HTTPException(409, "Candidate fact is no longer editable")
    if data.reject and (not existing or existing.status != "pending"):
        raise HTTPException(422, "Only pending suggestions can be rejected")
    if data.value is None and not existing:
        raise HTTPException(422, "A fact value is required")
    value = validated(FACTS[section], data.value) if data.value is not None else existing.value
    status = (
        "rejected"
        if data.reject
        else ("corrected" if existing and value != existing.value else "verified")
    )
    if section == "personal" and status in VERIFIED:
        db.execute(
            facts.update()
            .where(
                scope(facts, owner),
                facts.c.section == section,
                facts.c.status.in_(VERIFIED),
                facts.c.id.is_distinct_from(record_id),
            )
            .values(status="superseded", updated_at=now())
        )
    values = {
        "value": value,
        "status": status,
        "updated_at": now(),
        "verified_at": now() if status in VERIFIED else None,
    }
    if existing:
        from app.library_models import fact_evidence, library_documents

        if existing.status in VERIFIED and status in VERIFIED:
            affected = scope(fact_evidence, owner), fact_evidence.c.fact_id == record_id
            if value != existing.value:
                db.execute(
                    fact_evidence.update()
                    .where(*affected, fact_evidence.c.status == "verified")
                    .values(status="reconfirm")
                )
            elif db.scalar(
                sa.select(reconfirmation(owner, snapshot(db, owner, "active-master-cv")))
                .select_from(facts)
                .where(*identity)
            ):
                db.execute(
                    fact_evidence.update()
                    .where(
                        *affected,
                        sa.or_(
                            fact_evidence.c.status == "reconfirm",
                            fact_evidence.c.document_id.in_(
                                sa.select(library_documents.c.id).where(
                                    library_documents.c.archived_at.is_not(None)
                                )
                            ),
                        ),
                    )
                    .values(status="historical")
                )
        db.execute(facts.update().where(*identity).values(**values))
    else:
        record_id = db.scalar(
            facts.insert()
            .values(
                candidate_id=owner,
                section=section,
                **values,
            )
            .returning(facts.c.id)
        )
    bump_facts(db, owner, section)
    if section in {"languages", "work-authorization"}:
        from app.assessment_store import recalculate_recent

        recalculate_recent(db, owner)
    audit(db, request.state.correlation, f"fact.{status}", "candidate_fact", actor, record_id)
    return {"id": record_id, "status": status}


@router.delete("/profile/knowledge/{section}/{record_id}", status_code=204)
def remove_fact(section: str, record_id: UUID, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    changed = db.scalar(
        facts.update()
        .where(
            scope(facts, owner),
            facts.c.section == section,
            facts.c.id == record_id,
            facts.c.status.in_(VERIFIED),
        )
        .values(status="superseded", updated_at=now())
        .returning(facts.c.id)
    )
    if not changed:
        raise HTTPException(404, "Verified fact not found")
    bump_facts(db, owner, section)
    if section in {"languages", "work-authorization"}:
        from app.assessment_store import recalculate_recent

        recalculate_recent(db, owner)
    audit(db, request.state.correlation, "fact.superseded", "candidate_fact", actor, record_id)


@router.get("/preferences/versions")
def versions(
    actor: Actor, db: DB, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)
):
    owner = candidate(db, actor)
    return [
        dict(row)
        for row in db.execute(
            sa.select(
                candidate_versions.c.domain,
                candidate_versions.c.version,
                candidate_versions.c.created_at,
            )
            .where(scope(candidate_versions, owner))
            .order_by(
                candidate_versions.c.created_at.desc(),
                candidate_versions.c.id,
            )
            .limit(limit)
            .offset(offset)
        ).mappings()
    ]


EDITABLE = set(DOMAINS) - {"ai-provider"}


@router.get("/preferences/{domain}")
def get_config(domain: str, actor: Actor, db: DB):
    if domain not in EDITABLE:
        raise HTTPException(404, "Unknown configuration domain")
    if domain in PLATFORM_DOMAINS and not actor.platform_admin:
        raise HTTPException(403, "Managed by the platform administrator")
    values = configuration(db, None if domain.startswith("ai-") else candidate(db, actor), domain)
    if domain == "onboarding":
        # Legacy clients PUT this response back through the strict ten-step schema.
        return {key: values[key] for key in DOMAINS[domain].model_fields}
    return values


@router.put("/preferences/{domain}")
def set_config(domain: str, value: dict, request: Request, actor: Actor, db: DB):
    if domain not in EDITABLE:
        raise HTTPException(404, "Unknown configuration domain")
    clean = validated(DOMAINS[domain], value)
    if domain in PLATFORM_DOMAINS:
        if not actor.platform_admin:
            raise HTTPException(403, "Managed by the platform administrator")
        if domain == "adaptive-browser":
            clean["default_profile_id"] = None
        lock_ai(db)
        save_shared(db, domain, clean)
        audit(
            db,
            request.state.correlation,
            "platform.configuration_saved",
            "platform",
            actor,
            details={"domain": domain},
        )
        return clean
    owner = candidate(db, actor, lock=True, create=True)
    if domain == "onboarding" and clean["confirmed"]:
        state = summary(db, owner)
        if not state["ready_for_assessment"]:
            raise HTTPException(409, "Complete the required fields and review pending facts first")
    number = version(db, owner, domain, clean)
    if domain in {"professional-threshold", "professional-scoring", "language-policy", "jobs"}:
        from app.assessment_store import recalculate_recent

        recalculate_recent(db, owner)
    audit(
        db,
        request.state.correlation,
        "configuration.saved",
        "candidate",
        actor,
        owner,
        {"domain": domain, "version": number},
    )
    return clean


LEVELS = ("none", "A1", "A2", "B1", "B2", "C1", "C2")


def language_gate(
    candidate_level: Level | None,
    requirement: Level | None,
    mandatory: bool,
    policy: LanguagePolicy,
):
    if not mandatory:
        return "pass"
    if requirement in (None, "unknown"):
        return policy.ambiguous
    if candidate_level in (None, "unknown"):
        return policy.missing_evidence
    if candidate_level == requirement:
        return "pass"
    if candidate_level in LEVELS and requirement in LEVELS:
        return "pass" if LEVELS.index(candidate_level) >= LEVELS.index(requirement) else "fail"
    if candidate_level in ("none", "A1", "A2") and requirement in (
        "professional",
        "fluent",
        "native",
    ):
        return "fail"
    return policy.ambiguous


def language_interpretation(description: str, policy: LanguagePolicy):
    """Preserve employer wording and only apply candidate-configured exact interpretations."""
    for entry in policy.descriptions:
        if entry.description.casefold() == description.strip().casefold():
            return {**entry.model_dump(), "description": description}
    return {"description": description, "level": "unknown", "mandatory": None, "uncertain": True}


def hard_filter_gate(attributes: dict[str, set[str]], preferences: Jobs):
    """Evaluate validated vacancy attributes without letting preferences weaken mandatory gates."""
    missing = False
    for rule in preferences.rules:
        if rule.policy not in {"mandatory", "excluded"}:
            continue
        values = attributes.get(rule.field)
        if values is None:
            missing = True
            continue
        matches = rule.value.casefold() in {value.casefold() for value in values}
        if (rule.policy == "mandatory" and not matches) or (rule.policy == "excluded" and matches):
            return "fail"
    return preferences.unknown_filter if missing else "pass"


def cv_suggestions(db, owner):
    active = db.execute(
        sa.select(cv_versions.c.id, cv_versions.c.extracted_text).where(
            scope(cv_versions, owner), cv_versions.c.active
        )
    ).first()
    if not active or not active.extracted_text:
        return []
    source_skills = set()
    for line in active.extracted_text.splitlines():
        label, separator, content = line.partition(":")
        if separator and label.strip().casefold() in {
            "skills",
            "kenntnisse",
            "kompetenzen",
            "fähigkeiten",
        }:
            source_skills.update(item.strip().casefold() for item in content.split(","))
        else:
            source_skills.add(line.strip().casefold())
    groups = {}
    for row in db.execute(
        sa.select(facts)
        .where(scope(facts, owner), facts.c.status.in_((*VERIFIED, "pending")))
        .order_by(facts.c.section, facts.c.id)
    ).mappings():
        value = row.value
        key = (
            "personal"
            if row.section == "personal"
            else str(
                value.get("name")
                or value.get("company")
                or value.get("institution")
                or value.get("country")
                or ""
            ).casefold()
        )
        groups.setdefault((row.section, key), []).append(row)
    suggestions = []
    for (_, key), rows in groups.items():
        for row in rows:
            if row.cv_id != active.id or row.status != "pending":
                continue
            related = [other for other in rows if other.id != row.id]
            simple = (
                row.section == "skills"
                and not related
                and key in source_skills
                and row.value["name"].casefold() == (row.evidence or "").strip().casefold()
                and all(v is None or v == [] for k, v in row.value.items() if k != "name")
            )
            suggestions.append(
                {
                    **dict(row),
                    "existing": [o.value for o in related if o.status in VERIFIED][:5],
                    "bulk": simple,
                }
            )
    return suggestions


@router.get("/profile/cv-review")
def review_cv(db: DB, actor: Actor):
    return cv_suggestions(db, candidate(db, actor))


@router.post("/profile/cv-review")
def confirm_supported(ids: list[UUID], request: Request, db: DB, actor: Actor):
    owner = candidate(db, actor, lock=True)
    eligible = {row["id"] for row in cv_suggestions(db, owner) if row["bulk"]}
    if not ids or len(ids) > 100 or not set(ids) <= eligible:
        raise HTTPException(409, "Refresh the profile to review new or conflicting evidence")
    for identifier in set(ids):
        change_fact("skills", FactChange(), request, actor, db, identifier)
    return {"confirmed": len(set(ids))}
