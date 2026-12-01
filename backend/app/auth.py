"""Login de usuário único: senha com PBKDF2 e sessão em cookie HttpOnly.

PBKDF2 em vez de scrypt porque o Python do macOS pode não ter scrypt.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import db

COOKIE = "financas_session"
SESSION_SECONDS = 12 * 60 * 60
ITERATIONS = 600_000
MAX_FAILURES, LOCK_SECONDS = 5, 60

router = APIRouter(prefix="/api/auth", tags=["autenticação"])
_lock = threading.Lock()
_attempts = {"count": 0, "locked_until": 0.0}


def hash_password(password: str, salt: bytes | None = None, iterations: int | None = None) -> str:
    salt = salt or os.urandom(16)
    iterations = iterations or ITERATIONS
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, iterations, salt, _ = stored.split("$")
    return hmac.compare_digest(hash_password(password, bytes.fromhex(salt), int(iterations)), stored)


def reset_attempts() -> None:
    _attempts.update(count=0, locked_until=0.0)


def _register_attempt() -> None:
    """Conta antes de verificar, para pedidos simultâneos não furarem o limite."""
    with _lock:
        now = time.monotonic()
        if now < _attempts["locked_until"]:
            raise HTTPException(429, "Muitas tentativas. Aguarde um minuto.")
        _attempts["count"] += 1
        if _attempts["count"] >= MAX_FAILURES:
            _attempts.update(count=0, locked_until=now + LOCK_SECONDS)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_authenticated(token: str | None) -> bool:
    if not token:
        return False
    with db.session() as con:
        return con.execute(
            "SELECT 1 FROM sessions WHERE token_hash = ? AND expires_at > ?",
            (_token_hash(token), int(time.time())),
        ).fetchone() is not None


def _start_session(con, request: Request, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    con.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
    con.execute("INSERT INTO sessions VALUES (?, ?)", (_token_hash(token), now + SESSION_SECONDS))
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
        secure=request.url.scheme == "https", path="/",
    )


class NewPassword(BaseModel):
    password: str = Field(min_length=10, max_length=128)


class Credentials(BaseModel):
    password: str = Field(min_length=1, max_length=128)


@router.get("/status")
def status(request: Request):
    with db.session() as con:
        configured = con.execute("SELECT 1 FROM auth").fetchone() is not None
    return {"configured": configured, "authenticated": is_authenticated(request.cookies.get(COOKIE))}


@router.post("/setup", status_code=204)
def setup(body: NewPassword, request: Request, response: Response):
    hashed = hash_password(body.password)
    with db.session() as con:
        # id fixo: só a primeira criação vale, mesmo com pedidos simultâneos
        if con.execute("INSERT OR IGNORE INTO auth (id, password_hash) VALUES (1, ?)", (hashed,)).rowcount != 1:
            raise HTTPException(409, "A senha já foi criada")
        _start_session(con, request, response)


@router.post("/login", status_code=204)
def login(body: Credentials, request: Request, response: Response):
    _register_attempt()
    with db.session() as con:
        row = con.execute("SELECT password_hash FROM auth").fetchone()
        if not row or not verify_password(body.password, row["password_hash"]):
            raise HTTPException(401, "Senha incorreta")
        reset_attempts()
        _start_session(con, request, response)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        with db.session() as con:
            con.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
    response.delete_cookie(COOKIE, path="/")
