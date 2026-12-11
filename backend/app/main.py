"""FastAPI application factory."""

import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.crypto import SecretBox, load_key
from app.core.db import build_engine, build_sessionmaker
from app.core.logging import configure_logging, request_id_var
from app.core.ratelimit import Limit, RateLimiter, client_ip
from app.services.ai.router import AIRouter
from app.services.authentication.practice_site import PracticePortals
from app.services.credentials.vault import CredentialVault
from app.services.documents.storage import LocalFileStorage

logger = logging.getLogger("app.http")

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    app = FastAPI(
        title="JobApplier API",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.engine = build_engine(settings.database_url)
    app.state.sessionmaker = build_sessionmaker(app.state.engine)
    app.state.storage = LocalFileStorage(settings.storage_dir)
    # Fails fast in production when SECRETS_KEY is missing.
    app.state.practice_portals = PracticePortals()
    app.state.vault = CredentialVault(settings)
    app.state.secret_box = SecretBox(load_key(settings))
    app.state.ai_router = AIRouter(settings, app.state.secret_box)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        return JSONResponse({"detail": errors}, status_code=422)

    limiter = RateLimiter()
    app.state.rate_limiter = limiter
    ip_limits = {
        "/api/auth/login": Limit("login", settings.login_ip_limit, 600),
        "/api/auth/register": Limit("register", settings.register_ip_limit, 3600),
    }

    @app.middleware("http")
    async def rate_limit(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        limit = ip_limits.get(request.url.path) if request.method == "POST" else None
        if limit is not None:
            wait = limiter.hit(limit, client_ip(request))
            if wait is not None:
                return JSONResponse(
                    {"detail": "Too many attempts from this network. Try again later."},
                    status_code=429,
                    headers={"Retry-After": str(wait)},
                )
        return await call_next(request)

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "no-referrer")
        headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.path.startswith("/api/") and not request.url.path.startswith("/api/docs"):
            # Private data: browsers and proxies must not keep copies.
            headers.setdefault("Cache-Control", "no-store")
        return response

    @app.middleware("http")
    async def csrf_origin_check(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Cookie auth needs CSRF protection. SameSite=Lax already blocks most
        # cross-site POSTs; additionally reject state-changing requests whose
        # Origin header names a site we don't trust.
        if request.method not in SAFE_METHODS:
            origin = request.headers.get("origin")
            if origin is not None and origin not in settings.cors_origins:
                return JSONResponse({"detail": "Cross-site request blocked."}, status_code=403)
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Accept only short, safe client-supplied IDs; otherwise mint our own.
        incoming = request.headers.get("x-request-id", "")
        rid = incoming if incoming.isalnum() and len(incoming) <= 64 else uuid.uuid4().hex
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
        # Log path only, never the query string, which may carry tokens.
        logger.info(
            "%s %s -> %s (%sms) rid=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            rid,
        )
        response.headers["X-Request-ID"] = rid
        return response

    app.include_router(api_router, prefix="/api")
    return app


app = create_app()
