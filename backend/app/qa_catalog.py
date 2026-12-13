"""Stable scenario IDs and prerequisites for the QA run planner."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Check:
    module: str
    title: str
    layer: str = "deployed"
    gate: str | None = None
    prerequisite: str | None = None


ISOLATED = "Run the matching test suite against disposable PostgreSQL and Redis."
BROWSER = "Run the private browser fixture overlay on a separate Docker deployment."
LIVE = (
    "Provide approved test accounts, a spending limit and authorized recipients in a separate run."
)

CHECKS = {
    "health": Check("operations", "Deployed application readiness", gate="services"),
    "runtime": Check("operations", "Playwright driver and Chromium launch", gate="playwright"),
    "signin": Check(
        "authentication", "Sign-in form and signed-out route protection", gate="authentication"
    ),
    "invalid-login": Check(
        "authentication",
        "Reject incorrect credentials for a synthetic account",
        gate="authentication",
    ),
    "session": Check(
        "authentication",
        "Temporary password change, sign-out and session revocation",
        gate="authentication",
    ),
    "roles": Check(
        "authorization",
        "Candidate denied access to platform administration and QA",
        gate="isolation",
    ),
    "csrf": Check(
        "authorization",
        "Reject missing or invalid CSRF and untrusted request origins",
        gate="authentication",
    ),
    "isolation": Check(
        "isolation",
        "Two workspaces isolate profile, documents and imported vacancies",
        gate="isolation",
    ),
    "profile": Check("candidate", "Profile and regional preferences persist across requests"),
    "mobile": Check("interface", "Mobile navigation and dark theme"),
    "cv-validation": Check("candidate", "Master CV upload rejects missing file"),
    "candidate-documents": Check(
        "documents",
        "Supporting uploads validate type, consent, duplicates and archival",
        gate="documents",
    ),
    "document-extraction": Check(
        "documents",
        "A synthetic PDF is extracted by Celery and downloaded byte-for-byte",
        gate="documents",
    ),
    "discovery": Check(
        "jobs", "Synthetic vacancy import, deduplication and search", gate="discovery-assessment"
    ),
    "assessment-policy": Check(
        "assessment", "Assessment consent and batch-size boundaries", gate="discovery-assessment"
    ),
    "analytics": Check("analytics", "Real and fixture analytics cohorts"),
    "worker-status": Check(
        "operations",
        "Worker and scheduler heartbeats through authenticated status",
        gate="queue-scheduler",
    ),
    "migration": Check(
        "operations",
        "Fresh and upgrade migration with data preservation",
        "isolated",
        "migration",
        ISOLATED,
    ),
    "platform-administration": Check(
        "platform",
        "Account lifecycle, admin safeguards and shared settings",
        "isolated",
        "isolation",
        ISOLATED,
    ),
    "account-security": Check(
        "authorization",
        "Expiry, password reset, disabled accounts and login limits",
        "isolated",
        "authentication",
        ISOLATED,
    ),
    "shared-ai": Check(
        "platform",
        "Shared model routing, usage attribution and budget enforcement",
        "isolated",
        "shared-ai",
        ISOLATED,
    ),
    "ocr": Check(
        "documents",
        "English and German OCR and interrupted document recovery",
        "isolated",
        "documents",
        ISOLATED,
    ),
    "fact-verification": Check(
        "documents",
        "Controlled AI evidence, conflicts and candidate verification",
        "isolated",
        "fact-verification",
        ISOLATED,
    ),
    "assessment": Check(
        "assessment",
        "Provider-backed assessment, evidence matching and usage",
        "isolated",
        "discovery-assessment",
        ISOLATED,
    ),
    "language-gate": Check(
        "assessment",
        "Professional pass with mandatory language failure remains ineligible",
        "isolated",
        "language",
        ISOLATED,
    ),
    "applications": Check(
        "applications",
        "Verified claims and exact-version package approval and download",
        "isolated",
        "package-approval",
        ISOLATED,
    ),
    "oauth": Check(
        "integrations",
        "Controlled Gmail OAuth, token and mailbox isolation",
        "isolated",
        prerequisite=ISOLATED,
    ),
    "notifications": Check(
        "integrations",
        "Controlled Telegram pairing and notification delivery",
        "isolated",
        prerequisite=ISOLATED,
    ),
    "operations": Check(
        "agent",
        "Scheduler, duplicate dispatch, disabled-account and worker recovery",
        "isolated",
        "queue-scheduler",
        ISOLATED,
    ),
    "browser-execution": Check(
        "browser",
        "Controlled browser sessions, takeover and submission reconciliation",
        "isolated",
        prerequisite=BROWSER,
    ),
    "reporting": Check(
        "operations",
        "Private report access, cancellation and retention",
        "isolated",
        "qa-reporting",
        ISOLATED,
    ),
    "integrations": Check(
        "integrations",
        "Authorized live providers and notifications",
        "authorized-live",
        prerequisite=LIVE,
    ),
}

SMOKE = ("health", "runtime", "signin", "roles")


def plan_checks(mode, *, modules=(), ids=()):
    return [
        {
            "id": key,
            "module": check.module,
            "title": check.title,
            "layer": check.layer,
            "gate": check.gate,
            "status": "BLOCKED" if check.prerequisite else "PENDING",
            **(
                {"detail": check.prerequisite, "classification": "missing prerequisite"}
                if check.prerequisite
                else {}
            ),
        }
        for key, check in CHECKS.items()
        if mode == "full"
        or (mode == "smoke" and key in SMOKE)
        or (mode == "selected" and check.module in modules)
        or (mode == "regression" and key in ids)
    ]


def summarize(results):
    counts = {
        status: sum(item["status"] == status for item in results)
        for status in ("PASS", "FAIL", "BLOCKED", "SKIPPED", "NOT RUN", "PENDING", "RUNNING")
    }
    executed = counts["PASS"] + counts["FAIL"]
    by_id = {item["id"]: item["status"] for item in results}
    gates = {}
    for key, check in CHECKS.items():
        if check.gate:
            gates.setdefault(check.gate, []).append(by_id.get(key, "NOT RUN"))
    return {
        "planned": len(results),
        "executed": executed,
        "counts": counts,
        "executed_pass_rate": counts["PASS"] / executed if executed else None,
        "execution_coverage": executed / len(results) if results else None,
        "gates": {
            name: "FAIL"
            if "FAIL" in statuses
            else "PASS"
            if set(statuses) == {"PASS"}
            else "INCOMPLETE"
            for name, statuses in gates.items()
        },
        "release_ready": bool(gates)
        and all(set(statuses) == {"PASS"} for statuses in gates.values())
        and counts["FAIL"] == 0,
    }
