"""Proteções aplicadas a todas as requisições. Tudo em /api exige login, salvo a lista pública."""
from __future__ import annotations

import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import auth

PUBLIC = {"/api/health", "/api/auth/status", "/api/auth/setup", "/api/auth/login", "/api/auth/logout"}
DOCS = ("/docs", "/redoc", "/openapi.json")
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; img-src 'self' data:; object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


def allowed_hosts() -> list[str]:
    return [h.strip() for h in os.getenv("FINANCAS_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]


def _cross_origin(request: Request) -> bool:
    # outra porta em localhost é "mesmo site" para o cookie, então a origem precisa ser conferida
    origin = request.headers.get("origin")
    if origin:
        return origin != f"{request.url.scheme}://{request.headers.get('host')}"
    return request.headers.get("sec-fetch-site") in ("cross-site", "same-site")


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        private = path.startswith(DOCS) or (path.startswith("/api") and path not in PUBLIC)
        if request.method not in ("GET", "HEAD", "OPTIONS") and _cross_origin(request):
            response = JSONResponse({"detail": "Origem não permitida"}, status_code=403)
        elif private and not await run_in_threadpool(auth.is_authenticated, request.cookies.get(auth.COOKIE)):
            response = JSONResponse({"detail": "Faça login"}, status_code=401)
        else:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not path.startswith(DOCS):  # o Swagger usa scripts externos
            response.headers["Content-Security-Policy"] = CSP
        if path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # adicionado por último = executa primeiro; barra DNS rebinding
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts())
