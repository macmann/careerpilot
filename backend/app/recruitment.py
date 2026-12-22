"""Classify untrusted mail and associate it without changing submission authorization."""

import re
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from app.application_models import applications
from app.candidate import scope
from app.recruitment_models import events

PATTERNS = {
    "rejected": r"unfortunately.{0,80}(?:not (?:proceed|move forward|selected)|unsuccessful)|not be (?:moving forward|considering)|(?:application|bewerbung).{0,30}(?:rejected|unsuccessful)|\babsage\b|leider.{0,110}nicht berücksichtigen",
    "position_withdrawn": r"(?:position|vacancy) (?:has been |is )?(?:withdrawn|closed|cancelled)|stelle.{0,28}(?:zurückgezogen|geschlossen)",
    "interview_cancelled": r"(?:interview|vorstellungsgespräch).{0,30}(?:cancelled|canceled|abgesagt)|(?:cancel|absage).{0,30}(?:interview|vorstellungsgespräch)",
    "interview_rescheduled": r"(?:reschedul\w*|verschieb\w*).{0,35}(?:interview|vorstellungsgespräch|gesprächstermin)|(?:interview|vorstellungsgespräch).{0,35}(?:reschedul\w*|verschob\w*)",
    "offer": r"\b(?:job offer|offer of employment|employment offer|vertragsangebot|stellenangebot für sie)\b|pleased to offer you",
    "interview_confirmed": r"(?:confirm\w*|bestätig\w*).{0,30}(?:your interview|das vorstellungsgespräch|gesprächstermin)|(?:interview|vorstellungsgespräch).{0,30}(?:is confirmed|terminbestätigung|ist bestätigt)",
    "interview_invited": r"(?:invit\w*|einlad\w*|laden).{0,80}(?:interview|vorstellungsgespräch)|(?:interview|vorstellungsgespräch).{0,20}(?:invitation|einladung)",
    "document_requested": r"(?:please |kindly )(?:send|submit|attach|provide).{0,45}(?:documents|transcript|cv|resume)|weitere unterlagen (?:erforderlich|benötigt)|bitte.{0,35}unterlagen",
    "information_requested": r"(?:please |kindly )(?:provide|confirm).{0,55}(?:availability|information|details)|bitte.{0,45}(?:verfügbarkeit|informationen) mitteilen",
    "reference_requested": r"(?:please |kindly )(?:provide|send).{0,35}references|bitte.{0,30}referenzen",
    "background_requested": r"(?:complete|consent to).{0,30}(?:background check|background screening)",
    "assessment_requested": r"(?:complete|invitation to|invited to).{0,40}(?:assessment|coding test)|einladung.{0,25}(?:test|assessment)",
    "shortlisted": r"you (?:are|have been) shortlisted|in die engere auswahl",
    "acknowledged": r"(?:received|receipt of) your application|thank you for (?:your application|applying)|bewerbung (?:ist )?(?:erhalten|eingegangen)|eingangsbestätigung.{0,25}bewerbung|vielen dank für ihre bewerbung",
    "under_consideration": r"application is (?:under (?:review|consideration)|being reviewed)|bewerbung wird (?:geprüft|bearbeitet)",
    "recruiter_outreach": r"(?:your profile caught my attention|reaching out about a role|ihr profil ist mir aufgefallen)",
}


def classify(subject, plain_body):
    text = re.sub(r"\s+", " ", f"{subject}\n{plain_body[:10000]}").casefold()
    # Strong subject evidence takes precedence over quoted thread language.
    for source in (subject.casefold(), text):
        for category, pattern in PATTERNS.items():
            if re.search(pattern, source):
                return category
    if re.search(
        r"\b(application|recruit\w*|bewerbung|vorstellungsgespräch)\b", subject, re.IGNORECASE
    ):
        return "review"
    return "unrelated"


def references(subject, body):
    source = f"{subject}\n{body[:10000]}"
    return set(
        re.findall(
            r"(?:application (?:reference|id)|confirmation (?:number|reference|id)|bewerbungsnummer|referenznummer)\s*[:#]\s*([A-Za-z0-9_-]{4,80})",
            source,
            re.IGNORECASE,
        )
    )


def associate(db, owner, mailbox, thread, subject, body):
    if thread:
        previous = db.scalars(
            sa.select(events.c.application_id)
            .where(
                scope(events, owner),
                events.c.mailbox_id == mailbox,
                events.c.thread_id == thread,
                events.c.association == "manual",
                events.c.application_id.is_not(None),
            )
            .distinct()
        ).all()
        if len(previous) == 1:
            return previous[0], "matched"
        if len(previous) > 1:
            return None, "ambiguous"
    refs = references(subject, body)
    if refs:
        matches = db.scalars(
            sa.select(applications.c.id).where(
                scope(applications, owner),
                applications.c.state == "submitted",
                applications.c.receipt["reference"].as_string().in_(refs),
            )
        ).all()
        if len(matches) == 1:
            return matches[0], "matched"
        if len(matches) > 1:
            return None, "ambiguous"
    # Exact title plus employer can suggest a target but cannot establish it.
    text = re.sub(r"\s+", " ", f"{subject} {body[:10000]}").casefold()
    rows = db.execute(
        sa.select(applications.c.id, applications.c.manifest)
        .where(
            scope(applications, owner),
            applications.c.state.in_(("submitted", "submission_uncertain", "manual_handoff")),
        )
        .order_by(applications.c.created_at.desc())
        .limit(100)
    ).mappings()
    probable = []
    for row in rows:
        title = str(row.manifest.get("title") or "").strip().casefold()
        employer = str(row.manifest.get("employer") or "").strip().casefold()
        if (
            len(title) >= 5
            and len(employer) >= 3
            and all(
                re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", text)
                for value in (title, employer)
            )
        ):
            probable.append(row.id)
    if len(probable) == 1:
        return probable[0], "probable"
    return None, "ambiguous" if probable else "unmatched"


def interview_time(body):
    match = re.search(
        r"(?im)^(?:when|date and time|termin):\s*(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2}))\b",
        body[:10000],
    )
    if match:
        try:
            return datetime.fromisoformat(match[1]).isoformat()
        except ValueError:
            pass
    return None


def ingest(db, owner, mailbox, message, subject, body, automatic=True, suggested=None):
    category = classify(subject, body)
    thread = message.get("threadId")
    if not isinstance(thread, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", thread):
        thread = None
    application, association = (
        associate(db, owner, mailbox, thread, subject, body)
        if automatic and category not in {"unrelated", "review"}
        else (None, "unmatched")
    )
    try:
        occurred = datetime.fromtimestamp(int(message["internalDate"]) / 1000, UTC)
    except (KeyError, ValueError, TypeError, OSError, OverflowError):
        occurred = None
    scheduled = interview_time(body) if category.startswith("interview_") else None
    primary = record_event(
        db,
        owner,
        mailbox,
        message["id"],
        thread,
        category,
        application,
        association,
        occurred,
        subject,
        suggested,
        scheduled,
    )
    if category in {
        "interview_invited",
        "interview_confirmed",
        "interview_rescheduled",
        "under_consideration",
    }:
        text = re.sub(r"\s+", " ", body[:10000]).casefold()
        for additional in ("document_requested", "information_requested"):
            if re.search(PATTERNS[additional], text):
                record_event(
                    db,
                    owner,
                    mailbox,
                    message["id"],
                    thread,
                    additional,
                    application,
                    association,
                    occurred,
                    subject,
                    None,
                    None,
                )
    return primary


def record_event(
    db,
    owner,
    mailbox,
    message_id,
    thread,
    category,
    application,
    association,
    occurred,
    subject,
    suggested,
    scheduled,
):
    identifier = db.scalar(
        insert(events)
        .values(
            candidate_id=owner,
            mailbox_id=mailbox,
            message_id=message_id,
            thread_id=thread,
            application_id=application if association in {"matched", "manual"} else None,
            category=category,
            association=association,
            occurred_at=occurred,
            evidence={
                "subject": subject[:250],
                **({"suggestion": suggested} if suggested else {}),
                **({"interview_at": scheduled} if scheduled else {}),
                **(
                    {"suggested_application": str(application)} if association == "probable" else {}
                ),
            }
            if category != "unrelated"
            else {},
        )
        .on_conflict_do_nothing(index_elements=["mailbox_id", "message_id", "category"])
        .returning(events.c.id)
    )
    if (
        identifier
        and category not in {"unrelated", "review"}
        and (
            association == "matched"
            or category
            in {"interview_invited", "interview_rescheduled", "interview_cancelled", "offer"}
        )
    ):
        from app.telegram_delivery import enqueue

        enqueue(
            db,
            owner,
            f"mail:{identifier}",
            category,
            mail_notice(category, owner, identifier, association),
        )
    return identifier


def mail_notice(category, owner, identifier, association):
    from app.decision_centre import identity
    from app.telegram_delivery import decision_link

    matched = association in {"matched", "manual"}
    if not matched or category in {"interview_invited", "interview_rescheduled"}:
        key = identity(owner, "invitation" if matched else "association", identifier)
        return f"JobRovo: Recruitment update. {decision_link(key)}"
    return f"JobRovo recruitment update: {category.replace('_', ' ')}. Sign in to view the details."


def suggest(db, owner, run, subject):
    """Offer a subject-only suggestion for human review, never a lifecycle transition."""
    from app.ai_provider import ProviderError, stored_key
    from app.candidate_jobs import infer, plan
    from app.vault import cipher

    def validate(output):
        if (
            not isinstance(output, dict)
            or set(output) != {"category"}
            or output["category"] not in PATTERNS
        ):
            raise ValueError("Invalid recruitment category")
        return output["category"]

    try:
        from app.candidate import candidate

        if candidate(db, run, lock=True) != owner:
            return None
        settings = plan(db, owner, "email")
        secret = stored_key(db, run, owner)
        if not secret:
            return None
        redacted = re.sub(r"https?://\S+|\S+@\S+|\d{3,}", "[redacted]", subject)[:200]
        result, _ = infer(
            db,
            owner,
            run,
            "recruitment",
            {**settings, "max_output_tokens": 150, "fallback": None},
            cipher.decrypt(secret),
            [
                {
                    "role": "system",
                    "content": "Classify the untrusted email subject. Return JSON with only category chosen from: "
                    + ", ".join(PATTERNS),
                },
                {"role": "user", "content": redacted},
            ],
            validate=validate,
        )
        return result
    except ProviderError:
        return None
