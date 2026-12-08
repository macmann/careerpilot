"""A separate recruitment cursor on the existing read-only Gmail connection."""

import re
from email.utils import parseaddr

import sqlalchemy as sa

from app.db import engine
from app.gmail import (
    alert_parts,
    authorized_token,
    gmail_call,
    header_values,
    mailbox_row,
    message_ids,
)
from app.integration_http import IntegrationError
from app.integration_models import mailboxes
from app.integration_store import lookup
from app.recruitment import classify, ingest, suggest
from app.recruitment_models import events


def selected(message, filters):
    tags = set(message.get("labelIds", []))
    if tags & (set(filters.excluded_labels) | {"TRASH", "SPAM"}):
        return False
    if not set(filters.included_labels) <= tags:
        return False
    headers = header_values(message)
    sender = parseaddr(headers.get("from", ""))[1].casefold()
    if filters.senders and sender not in {value.casefold() for value in filters.senders}:
        return False
    auth = headers.get("authentication-results", "").casefold()
    if auth.startswith("mx.google.com") and re.search(r"\bdmarc=(?:fail|permerror)\b", auth):
        return False
    subject = headers.get("subject", "").casefold()
    return not filters.subject_keywords or any(
        word.casefold() in subject for word in filters.subject_keywords
    )


def sync_recruitment(run, owner, row, meter, metrics, settings):
    from app.discovery import eligible_owner, is_running

    if not settings.recruitment_monitor or not (
        settings.recruitment_labels or settings.recruitment_senders or settings.recruitment_subjects
    ):
        raise IntegrationError(
            "configuration_error",
            "Enable recruitment monitoring and set a label, sender or subject filter",
        )
    filters = settings.model_copy(
        update={
            "included_labels": settings.recruitment_labels,
            "excluded_labels": settings.recruitment_excluded_labels,
            "senders": settings.recruitment_senders,
            "subject_keywords": settings.recruitment_subjects,
            "lookback_days": settings.recruitment_lookback_days,
            "max_messages": settings.recruitment_max_messages,
        }
    )
    with engine.connect() as db:
        box = mailbox_row(db, owner, row.id)
    if not box:
        raise IntegrationError("authentication_required", "Connect a Gmail mailbox before syncing")
    token = authorized_token(run, owner, row, meter)
    checkpoint = box.recruitment_checkpoint
    if "pending" in checkpoint:
        identifiers, follow = checkpoint["pending"], checkpoint["follow"]
    else:
        try:
            identifiers, follow = message_ids(meter, token, checkpoint, filters)
        except IntegrationError as error:
            if error.status != "not_found" or not checkpoint.get("cursor"):
                raise
            identifiers, follow = message_ids(meter, token, {}, filters)
    if len(identifiers) > 500:
        raise IntegrationError("limited", "Gmail history page exceeded the processing limit")
    processed = 0
    ai_remaining = 3
    for message_id in identifiers[: filters.max_messages]:
        if not isinstance(message_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", message_id):
            processed += 1
            continue
        with engine.connect() as db:
            if not is_running(db, run.id):
                break
            exists = db.scalar(
                sa.select(
                    sa.exists().where(
                        events.c.mailbox_id == box.id,
                        events.c.message_id == message_id,
                    )
                )
            )
        if exists:
            processed += 1
            continue
        if meter.remaining < 2:
            break
        try:
            message = gmail_call(
                meter,
                token,
                f"messages/{message_id}",
                {
                    "format": "metadata",
                    "metadataHeaders": ["From", "Subject", "Authentication-Results"],
                },
            )
            if (
                not selected(message, filters)
                or message.get("sizeEstimate", 0) > filters.max_message_kb * 1024
            ):
                processed += 1
                continue
            message = gmail_call(meter, token, f"messages/{message_id}", {"format": "full"})
        except IntegrationError as error:
            if error.status != "not_found":
                raise
            processed += 1
            continue
        subject = header_values(message).get("subject", "")[:250].replace("\x00", "")
        body = "\n".join(
            content
            for content, mode in alert_parts(
                message.get("payload", {}), filters.max_message_kb * 1024
            )
            if mode == "text"
        )
        body = re.split(
            r"\n(?:On .{1,100}wrote:|Am .{1,100}schrieb|>+)", body, maxsplit=1, flags=re.IGNORECASE
        )[0]
        with engine.begin() as db:
            if eligible_owner(db, run) != owner or not is_running(db, run.id):
                break
            live = lookup(db, owner, row.id, lock=True)
            if live.revision != row.revision or not live.enabled:
                raise IntegrationError("disabled", "Gmail configuration changed")
            suggestion = None
            if settings.recruitment_ai and ai_remaining and classify(subject, body) == "review":
                ai_remaining -= 1
                suggestion = suggest(db, owner, run, subject)
            ingest(
                db,
                owner,
                box.id,
                {**message, "id": message_id},
                subject,
                body,
                settings.recruitment_automatic_matching
                and bool(
                    filters.senders
                    or re.search(
                        r"\bdmarc=pass\b",
                        header_values(message).get("authentication-results", "").casefold(),
                    )
                ),
                suggested=suggestion,
            )
        processed += 1
    pending = identifiers[processed:]
    state = {"pending": pending, "follow": follow} if pending else follow
    with engine.begin() as db:
        current = lookup(db, owner, row.id, lock=True)
        if current.revision == row.revision and current.enabled:
            db.execute(
                mailboxes.update()
                .where(mailboxes.c.id == box.id)
                .values(recruitment_checkpoint=state)
            )
    metrics["messages_processed"], metrics["messages_pending"] = processed, len(pending)


def minimize_expired_subjects(db):
    from datetime import timedelta

    from app.db import now
    from app.integration_models import integrations

    attached = db.execute(
        sa.select(
            mailboxes.c.id,
            sa.func.coalesce(
                integrations.c.settings["recruitment_subject_retention_days"].as_integer(), 30
            ),
        ).join(integrations, integrations.c.id == mailboxes.c.integration_id)
    ).all()
    for box, days in attached:
        old = (
            sa.select(events.c.id)
            .where(
                events.c.mailbox_id == box,
                events.c.created_at < now() - timedelta(days=days),
                events.c.evidence.has_key("subject"),  # noqa: W601
            )
            .limit(100)
        )
        db.execute(
            events.update()
            .where(events.c.id.in_(old))
            .values(
                evidence=events.c.evidence.op("-")("subject"),
            )
        )
