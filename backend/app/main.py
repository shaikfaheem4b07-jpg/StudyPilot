"""FastAPI application factory."""
from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.ai.service import make_runtime
from app.config import Settings
from app.db import make_engine
from app.errors import AppError, error_body
from app.routers import (
    ai,
    auth,
    conversations,
    documents,
    exams,
    flashcards,
    formulas,
    health,
    mastery,
    mindmaps,
    profile,
    quizzes,
    search,
    subjects,
)
from app.security import (
    SAFE_METHODS,
    LoginThrottle,
    origin_allowed,
    source_from_headers,
)
from app.storage import LocalStorage

logger = logging.getLogger("studypilot")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class SecurityMiddleware:
    """Pure ASGI middleware: request id, CSRF origin check, security headers.

    Unsafe methods (anything except GET/HEAD/OPTIONS) must send an Origin or
    Referer header that is same-origin or listed in ALLOWED_ORIGINS. Combined
    with SameSite=Lax session cookies this blocks cross-site request forgery.
    """

    def __init__(self, app, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        headers = Headers(scope=scope)
        method = scope.get("method", "GET").upper()
        request_id = headers.get("x-request-id") or uuid.uuid4().hex

        if method not in SAFE_METHODS:
            source = source_from_headers(headers.get("origin"), headers.get("referer"))
            if source is None:
                response = JSONResponse(
                    error_body("csrf_origin_missing", "This request needs an Origin header."),
                    status_code=403,
                )
                response.headers["X-Request-ID"] = request_id
                return await response(scope, receive, send)
            if not origin_allowed(source, headers.get("host"), self.settings.allowed_origin_list):
                response = JSONResponse(
                    error_body("csrf_origin_invalid", "The request origin is not allowed."),
                    status_code=403,
                )
                response.headers["X-Request-ID"] = request_id
                return await response(scope, receive, send)

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                for key, value in SECURITY_HEADERS.items():
                    out[key] = value
                out["X-Request-ID"] = request_id
                if self.settings.is_production and self.settings.cookie_secure:
                    out["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            await send(message)

        await self.app(scope, receive, send_wrapper)


def create_app(settings: Settings | None = None, ai_transport=None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    engine = make_engine(settings.database_url)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)
    storage = LocalStorage(settings.upload_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(
        title="StudyPilot AI API",
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.storage = storage
    app.state.login_throttle = LoginThrottle(
        settings.login_max_failures, settings.login_failure_window_seconds
    )
    app.state.ai_runtime = make_runtime(settings, ai_transport)

    app.add_middleware(SecurityMiddleware, settings=settings)

    @app.exception_handler(AppError)
    async def _app_error(_request: Request, exc: AppError):
        return JSONResponse(
            error_body(exc.code, exc.message, exc.details),
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException):
        codes = {
            400: "bad_request",
            401: "not_authenticated",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
            413: "payload_too_large",
            415: "unsupported_media_type",
        }
        code = codes.get(exc.status_code, "http_error")
        message = "Resource not found." if exc.status_code == 404 else (
            exc.detail if isinstance(exc.detail, str) and exc.detail else "Request failed."
        )
        return JSONResponse(
            error_body(code, message), status_code=exc.status_code, headers=getattr(exc, "headers", None)
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError):
        # Never echo rejected input values: they can contain passwords or document text.
        details = [
            {"loc": [str(part) for part in err.get("loc", [])], "message": err.get("msg", "Invalid value")}
            for err in exc.errors()
        ]
        return JSONResponse(
            error_body("validation_error", "Request validation failed.", details), status_code=422
        )

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, exc: Exception):
        logger.error("Unhandled error: %s", type(exc).__name__)
        return JSONResponse(
            error_body("internal_error", "An internal error occurred."), status_code=500
        )

    api_router = APIRouter(prefix="/api/v1")
    api_router.include_router(ai.router)
    api_router.include_router(auth.router)
    api_router.include_router(profile.router)
    api_router.include_router(subjects.router)
    api_router.include_router(documents.router)
    api_router.include_router(conversations.router)
    api_router.include_router(quizzes.router)
    api_router.include_router(flashcards.router)
    api_router.include_router(mastery.router)
    api_router.include_router(exams.router)
    api_router.include_router(mindmaps.router)
    api_router.include_router(formulas.router)
    api_router.include_router(search.router)
    app.include_router(health.router)
    app.include_router(api_router)
    return app
