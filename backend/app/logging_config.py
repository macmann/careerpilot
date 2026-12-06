import json
import logging
from datetime import UTC, datetime

from app.db import config


class JsonLog(logging.Formatter):
    def __init__(self, service):
        super().__init__()
        self.service = service

    def format(self, record):
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "service": self.service,
            "level": record.levelname,
            "event": record.getMessage(),
        }
        for field in ("correlation_id", "execution_id", "error_category", "workspace_id"):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = str(value)
        return json.dumps(payload)


def service_logger(service):
    logger = logging.getLogger(f"careerpilot.{service}")
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLog(service))
    logger.addHandler(handler)
    logger.setLevel(config.log_level.upper())
    logger.propagate = False
    return logger
