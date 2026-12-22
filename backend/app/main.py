from contextlib import asynccontextmanager
from uuid import uuid4

import sqlalchemy as sa
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from starlette.exceptions import HTTPException as StarletteError

from app.adaptive_model import router as adaptive_model_router
from app.agent_api import router as agent_router
from app.ai_provider import router as ai_provider_router
from app.application_api import router as application_router
from app.assessment_api import router as assessment_router
from app.auth import router as auth
from app.browser_api import router as browser_router
from app.candidate import router as candidate_router
from app.candidate_jobs import router as candidate_jobs_router
from app.db import config
from app.decision_centre import router as decision_router
from app.delegation import router as delegation_router
from app.document_api import router as document_router
from app.easy import router as easy_router
from app.form_api import router as form_router
from app.gmail import router as gmail_router
from app.integration_api import router as integrations_router
from app.job_api import router as jobs_router
from app.library_api import router as library_router
from app.logging_config import service_logger
from app.master_cv import router as master_cv_router
from app.outcomes import router as outcomes_router
from app.package_support import router as package_support_router
from app.platform_api import router as platform_router
from app.private_browser import router as private_browser_router
from app.qa import router as qa_router
from app.recruitment_api import router as recruitment_router
from app.resources import router as resources
from app.security import bootstrap
from app.setup import router as setup_router
from app.supervised import router as supervised_router

logger = service_logger("backend")


@asynccontextmanager
async def lifespan(_):
    bootstrap()
    yield


public_docs = config.app_env != "production"
app = FastAPI(
    title=config.app_name,
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/api/v1/docs" if public_docs else None,
    redoc_url=None,
    openapi_url="/api/v1/openapi.json" if public_docs else None,
)


def error(request, status, code, message, headers=None, fields=None):
    correlation = getattr(request.state, "correlation", uuid4())
    payload = {"code": code, "message": message, "correlation_id": str(correlation)}
    if fields:
        payload["fields"] = fields
    return JSONResponse({"error": payload}, status_code=status, headers=headers)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request.state.correlation = uuid4()
    try:
        response = await call_next(request)
    except (RedisError, sa.exc.OperationalError, sa.exc.TimeoutError, OSError) as exc:
        logger.warning(
            "dependency.unavailable",
            extra={
                "error_category": type(exc).__name__,
                "correlation_id": request.state.correlation,
            },
        )
        response = error(
            request, 503, "service_unavailable", "A required service is unavailable. Try again."
        )
    except Exception as exc:  # noqa: BLE001
        logger.error(
            "request.failed",
            extra={
                "error_category": type(exc).__name__,
                "correlation_id": request.state.correlation,
            },
        )
        response = error(request, 500, "internal_error", "The request could not be completed.")
    response.headers["X-Correlation-ID"] = str(request.state.correlation)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@app.exception_handler(StarletteError)
async def http_error(request, exc):
    return error(request, exc.status_code, f"http_{exc.status_code}", exc.detail, exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return error(
        request,
        422,
        "validation_error",
        "Check the highlighted values.",
        fields=[
            {"field": ".".join(map(str, item["loc"][1:])), "message": item["msg"]}
            for item in exc.errors()
            if item["type"] not in {"extra_forbidden"}
        ],
    )


class LimitBody:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        total = 0
        limit = (
            config.max_upload_size_mb * 1024**2 + 65536
            if scope.get("path")
            in {"/api/v1/files", "/api/v1/profile/cv", "/api/v1/profile/documents"}
            else 65536
        )

        async def limited_receive():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > limit:
                raise HTTPException(413, "Request exceeds the upload limit")
            return message

        await self.app(scope, limited_receive, send)


app.add_middleware(LimitBody)

app.include_router(platform_router, prefix="/api/v1")
app.include_router(auth, prefix="/api/v1")
app.include_router(qa_router, prefix="/api/v1")
app.include_router(recruitment_router, prefix="/api/v1")
app.include_router(agent_router, prefix="/api/v1")
app.include_router(decision_router, prefix="/api/v1")
app.include_router(resources, prefix="/api/v1")
app.include_router(assessment_router, prefix="/api/v1")
app.include_router(jobs_router, prefix="/api/v1")
app.include_router(gmail_router, prefix="/api/v1")
app.include_router(integrations_router, prefix="/api/v1")
app.include_router(outcomes_router, prefix="/api/v1")
app.include_router(setup_router, prefix="/api/v1")
app.include_router(candidate_router, prefix="/api/v1")
app.include_router(candidate_jobs_router, prefix="/api/v1")
app.include_router(easy_router, prefix="/api/v1")
app.include_router(ai_provider_router, prefix="/api/v1")
app.include_router(master_cv_router, prefix="/api/v1")
app.include_router(library_router, prefix="/api/v1")
app.include_router(document_router, prefix="/api/v1")
app.include_router(package_support_router, prefix="/api/v1")
app.include_router(application_router, prefix="/api/v1")
app.include_router(adaptive_model_router, prefix="/api/v1")
app.include_router(browser_router, prefix="/api/v1")
app.include_router(private_browser_router, prefix="/api/v1")

app.include_router(form_router, prefix="/api/v1")
app.include_router(delegation_router, prefix="/api/v1")
app.include_router(supervised_router, prefix="/api/v1")
