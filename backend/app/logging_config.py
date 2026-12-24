import json
import logging
import re
from datetime import UTC, datetime
from uuid import UUID

from app.db import config


class JsonLog(logging.Formatter):
    def __init__(self, service):
        super().__init__()
        self.service = service

    def format(self, record):
        # Operational logs accept static event names and typed metadata only.
        event = record.msg
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "service": self.service,
            "level": record.levelname,
            "event": event
            if not record.args
            and isinstance(event, str)
            and re.fullmatch(r"[a-z][a-z0-9_]*(?:[.][a-z0-9_-]+)+", event)
            else "log.redacted",
        }
        for field in ("correlation_id", "execution_id", "workspace_id"):
            value = getattr(record, field, None)
            if isinstance(value, UUID):
                payload[field] = str(value)
        for field in ("error_category", "operation", "stage", "provider", "model"):
            value = getattr(record, field, None)
            if (
                isinstance(value, str)
                and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", value)
                and not value.startswith(("sk-", "ghp_", "github_pat_"))
            ):
                payload[field] = value
        for field in (
            "http_status",
            "attempt",
            "input_chars",
            "input_bound",
            "output_limit",
            "connect_timeout",
            "request_timeout",
            "duration_ms",
            "queue_ms",
            "sections",
            "completed",
            "suggestions",
            "retry",
            "estimated_usd",
            "input_tokens",
            "output_tokens",
        ):
            value = getattr(record, field, None)
            if type(value) in (int, float, bool):
                payload[field] = value
        request_id = getattr(record, "provider_request_id", None)
        if isinstance(request_id, str) and re.fullmatch(r"req_[a-zA-Z0-9]{6,80}", request_id):
            payload["provider_request_id"] = request_id
        return json.dumps(payload)


def service_logger(service):
    logger = logging.getLogger(f"careerpilot.{service}")
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLog(service))
    if not logger.handlers:
        logger.addHandler(handler)
    logger.setLevel(config.log_level.upper())
    logger.propagate = False
    return logger
