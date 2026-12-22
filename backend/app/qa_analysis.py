"""Opt-in QA analysis using the requesting admin's metered provider."""

import json
from types import SimpleNamespace

from cryptography.fernet import InvalidToken
from pydantic import Field

from app.ai_provider import ProviderError, stored_key
from app.candidate import candidate, configuration
from app.candidate_jobs import infer, plan
from app.candidate_schemas import Strict
from app.db import engine, now
from app.models import runs
from app.qa_runner import select_run, update
from app.vault import cipher

TASK = "qa-analysis"


class Analysis(Strict):
    root_cause: str = Field(max_length=1000)
    severity: str = Field(pattern="^(minor|major|critical)$")
    remediation: str = Field(max_length=1500)


def analyze(identifier):
    with engine.begin() as db:
        row = select_run(db, identifier)
        if not row.ai_requested or row.status != "running":
            return
        failures = [
            {"scenario": result["id"], "module": result["module"], "expected": result["title"]}
            for result in row.results
            if result["status"] == "FAIL"
        ]
        if not failures:
            update(
                db,
                identifier,
                analysis={"status": "NOT RUN", "detail": "No failed checks to analyze."},
            )
            return
    with engine.begin() as db:
        owner = candidate(db, row)
        usage_id = None
        try:
            if owner is None:
                raise ProviderError("Candidate configuration is unavailable")
            settings = plan(db, owner, TASK)
            budget = configuration(db, owner, "ai-budgets")
            if (
                settings["model"] not in budget["pricing"]
                or not any(budget[key] is not None for key in ("daily_usd", "monthly_usd"))
                and budget.get("task_daily_usd", {}).get(TASK) is None
            ):
                raise ProviderError(
                    "QA analysis requires configured model pricing and a monetary budget"
                )
            key = stored_key(db, row, owner)
            if not key:
                raise ProviderError("Provider credential unavailable")
            key = cipher.decrypt(key)
            settings.update(
                fallback=None,
                timeout_seconds=min(settings["timeout_seconds"], 15),
                max_output_tokens=min(settings["max_output_tokens"], 500),
            )
            usage_id = db.scalar(
                runs.insert()
                .values(
                    workspace_id=row.workspace_id,
                    user_id=row.user_id,
                    run_type=TASK,
                    status="failed",
                    trigger_type="manual",
                    correlation_id=row.id,
                    started_at=now(),
                    completed_at=now(),
                )
                .returning(runs.c.id)
            )
            output, model = infer(
                db,
                owner,
                SimpleNamespace(id=usage_id),
                TASK,
                settings,
                key,
                [
                    {
                        "role": "system",
                        "content": "Review only the listed synthetic QA failure IDs. "
                        "Group related failures, distinguish tentative causes from facts, and give "
                        "remediation instructions for a human reviewer. Return JSON matching: "
                        + json.dumps(Analysis.model_json_schema()),
                    },
                    {"role": "user", "content": json.dumps(failures)},
                ],
                validate=lambda value: Analysis.model_validate(value).model_dump(),
                allowance={"calls": 1, "tokens": 0},
            )
            db.execute(
                runs.update()
                .where(runs.c.id == usage_id)
                .values(status="succeeded", completed_at=now())
            )
            result = {"status": "PASS", "model": model, **output}
        except (ProviderError, InvalidToken):
            result = {
                "status": "BLOCKED",
                "detail": "QA analysis requires an available provider, priced model and sufficient budget.",
            }
        current = select_run(db, identifier)
        if current.status == "running":
            update(db, identifier, analysis=result)
