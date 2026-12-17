"""Small shared wire protocol. No platform dependencies or credentials."""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from uuid import UUID

SOCKET = "/channel/runtime.sock"
OFFLINE = "https://review.jobrovo.invalid/"


def destination():
    host = os.getenv("PRIVATE_BROWSER_HOST", "")
    if not host:
        return OFFLINE
    if len(host) > 253 or not re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host
    ):
        return ""
    return f"https://{host}/.well-known/jobrovo-display.html"


DESTINATION = destination()


def key():
    value = os.getenv("PRIVATE_BROWSER_KEY", "")
    if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("Invalid browser key")
    return bytes.fromhex(value)


def sign(generation, operation, **claims):
    body = json.dumps(
        dict(
            claims,
            generation=generation,
            operation=operation,
            nonce=secrets.token_hex(16),
            expires=int(time.time()) + 15,
        )
    ).encode()
    return base64.urlsafe_b64encode(hmac.digest(key(), body, "sha256") + body).decode()


class Grants:
    def __init__(self):
        self.generation = secrets.token_hex(24)
        self.used = {}

    def verify(self, token, operation):
        raw = base64.b64decode(token, altchars=b"-_", validate=True)
        if not hmac.compare_digest(raw[:32], hmac.digest(key(), raw[32:], "sha256")):
            raise ValueError
        data = json.loads(raw[32:])
        now = time.time()
        self.used = {k: v for k, v in self.used.items() if v > now}
        if (
            data["generation"] != self.generation
            or data["operation"] != operation
            or not now < data["expires"] <= now + 16
            or data["nonce"] in self.used
        ):
            raise ValueError
        self.used[data["nonce"]] = data["expires"]
        if operation != "capacity":
            for field in ("workspace", "candidate", "login", "session"):
                if str(UUID(data[field])) != data[field]:
                    raise ValueError
            if data["destination"] != DESTINATION:
                raise ValueError
        return data


def profile(data):
    return hashlib.sha256(
        f"{data['workspace']}:{data['candidate']}:{data['destination']}".encode()
    ).hexdigest()
