"""Small Chat Completions boundary. Never echo provider output or validation inputs."""

import json

from pydantic import ValidationError

from app.ai_provider import ProviderError
from app.assessment_rules import EvidenceError


class OutputError(ProviderError):
    def __init__(self, category, message):
        super().__init__(message)
        self.category = category


def strict_schema(value):
    if isinstance(value, list):
        return [strict_schema(v) for v in value]
    if not isinstance(value, dict):
        return value
    clean = {
        k: strict_schema(v)
        for k, v in value.items()
        if k
        not in {
            "default",
            "title",
            "format",
            "pattern",
            "minLength",
            "maxLength",
            "minimum",
            "maximum",
            "maxItems",
            "minItems",
        }
    }
    if value.get("type") == "object":
        clean["required"] = list(clean["properties"])
        clean["additionalProperties"] = False
    return clean


def decode(result, validate):
    try:
        choice = result["choices"][0]
        if choice.get("finish_reason") == "length":
            raise OutputError(
                "truncated", "Provider output was truncated. Check the completion token limit"
            )
        if choice.get("finish_reason") == "content_filter" or choice["message"].get("refusal"):
            raise OutputError("refused", "The provider declined this task")
        content = choice["message"]["content"]
        if not isinstance(content, str):
            raise TypeError
        output = json.loads(content)
    except json.JSONDecodeError:
        raise OutputError("invalid_json", "The response was not valid JSON") from None
    except (TypeError, KeyError, IndexError, AttributeError):
        raise OutputError("envelope", "Missing Chat Completions message content") from None
    try:
        return validate(output) if validate else output
    except EvidenceError as error:
        raise OutputError("evidence", str(error)) from None
    except ValidationError as error:
        issue = error.errors(include_input=False, include_context=False)[0]
        fields = {
            "professional",
            "additional",
            "requirements",
            "categories",
            "matches",
            "language",
            "category",
            "necessity",
            "level",
            "candidate_ids",
            "requirement_id",
            "description",
            "interpretation",
            "score",
            "evidence",
            "status",
            "code",
            "explanation",
        }
        location = ".".join(str(v) for v in issue["loc"] if isinstance(v, int) or v in fields)
        raise OutputError(
            "schema", f"Check response field {location or 'object'} ({issue['type']})"
        ) from None
    except (TypeError, KeyError, IndexError, AttributeError, ValueError):
        raise OutputError("schema", "Response did not match the requested schema") from None


def category(error):
    from app.ai_provider import TransportTimeout

    if isinstance(error, (OutputError, TransportTimeout)):
        return error.category
    for part, name in (
        ("unavailable. Check access", "model_unavailable"),
        ("rate limit", "rate_limit"),
        ("timed out", "timeout"),
        ("rejected this request", "unsupported_parameters"),
        ("rejected the API", "access"),
        ("billing", "billing"),
        ("connection", "connection"),
    ):
        if part in str(error):
            return name
    return "provider"
