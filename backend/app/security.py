"""Passwords, tokens, who is calling, and how often they may."""

from __future__ import annotations

import hashlib
import secrets
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from threading import Lock
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import Depends, Request
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection

from .config import get_settings
from .db import get_session, session_factory
from .errors import ApiError
from .models import ApiKey, LoginSession, Role, User, utcnow
from .queue import get_redis

COOKIE = "ds_session"
CLIENT_HEADER = "x-datasentinel-client"
_hasher = PasswordHasher()
#: Verified when an e-mail is unknown, so both cases take the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

SessionDep = Annotated[Session, Depends(get_session)]


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    try:
        return _hasher.verify(stored or _DUMMY_HASH, password) and stored is not None
    except (Argon2Error, InvalidHashError):
        return False


def digest(token: str) -> str:
    """Tokens carry 256 random bits, so one SHA-256 is enough to store them."""
    return hashlib.sha256(token.encode()).hexdigest()


def new_api_key() -> tuple[str, str]:
    """Return the full key (shown once) and its visible prefix."""
    prefix = "dsk_" + secrets.token_hex(4)
    return f"{prefix}_{secrets.token_urlsafe(32)}", prefix


def open_session(session: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    session.add(
        LoginSession(
            user_id=user.id,
            token_hash=digest(token),
            expires_at=utcnow() + timedelta(hours=get_settings().session_hours),
        )
    )
    return token


@dataclass(frozen=True)
class Caller:
    user: User
    role: Role
    workspace_id: uuid.UUID
    #: Set when the request was made with an API key.
    api_key: ApiKey | None = None

    @property
    def label(self) -> str:
        return f"{self.user.email} (key {self.api_key.name})" if self.api_key else self.user.email


def _unauthorised() -> ApiError:
    return ApiError(
        401, "unauthorized", "Sign in or send a valid API key.", {"WWW-Authenticate": 'Bearer realm="datasentinel"'}
    )


def _find_key(session: Session, header: str) -> ApiKey | None:
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    key = session.scalar(select(ApiKey).where(ApiKey.key_hash == digest(token.strip())))
    if key is None or key.revoked_at or (key.expires_at and key.expires_at <= utcnow()) or not key.user.active:
        return None
    return key


def _find_login(session: Session, token: str) -> LoginSession | None:
    login = session.scalar(select(LoginSession).where(LoginSession.token_hash == digest(token))) if token else None
    return login if login and login.expires_at > utcnow() and login.user.active else None


def has_valid_credentials(connection: HTTPConnection) -> bool:
    """Checked before an upload body is read, because the framework stores the
    whole body on disk before it looks at who is calling."""
    header = connection.headers.get("authorization", "")
    with session_factory()() as session:
        if header:
            return _find_key(session, header) is not None
        return _find_login(session, connection.cookies.get(COOKIE, "")) is not None


def current_caller(request: Request, session: SessionDep) -> Caller:
    header = request.headers.get("authorization", "")
    now = utcnow()
    if header:
        key = _find_key(session, header)
        if key is None:
            raise _unauthorised()
        if key.last_used_at is None or now - key.last_used_at > timedelta(minutes=1):
            key.last_used_at = now
            session.commit()
        # A key never outranks its owner, even after the owner is demoted.
        role = min(Role(key.role), Role(key.user.role), key=lambda r: r.rank)
        caller = Caller(key.user, role, key.workspace_id, key)
    else:
        login = _find_login(session, request.cookies.get(COOKIE, ""))
        if login is None:
            raise _unauthorised()
        # Browsers cannot add this header to a cross-site form post.
        if request.method not in ("GET", "HEAD", "OPTIONS") and CLIENT_HEADER not in request.headers:
            raise ApiError(403, "csrf", f"Requests with a session cookie need the {CLIENT_HEADER} header.")
        caller = Caller(login.user, Role(login.user.role), login.user.workspace_id)
    limit_rate(
        f"caller:{caller.api_key.id if caller.api_key else caller.user.id}", get_settings().rate_limit_per_minute
    )
    return caller


def require(role: Role) -> Callable[[Caller], Caller]:
    def check(caller: Annotated[Caller, Depends(current_caller)]) -> Caller:
        if caller.role.rank < role.rank:
            raise ApiError(403, "forbidden", f"This needs the {role.value} role; you have {caller.role.value}.")
        return caller

    return check


Viewer = Annotated[Caller, Depends(current_caller)]
Editor = Annotated[Caller, Depends(require(Role.EDITOR))]
Owner = Annotated[Caller, Depends(require(Role.OWNER))]

# -------------------------------------------------------------- rate limits

_local: dict[str, int] = {}
_lock = Lock()


def limit_rate(key: str, per_minute: int) -> None:
    """Fixed one-minute window in Redis, or in this process if Redis is down."""
    window = int(time.time() // 60)
    name = f"ds:rate:{key}:{window}"
    try:
        pipe = get_redis().pipeline()
        pipe.incr(name)
        pipe.expire(name, 120)
        count = int(pipe.execute()[0])
    except RedisError:
        with _lock:
            if len(_local) > 10_000:
                _local.clear()
            _local[name] = count = _local.get(name, 0) + 1
    if count > per_minute:
        raise ApiError(
            429, "rate_limited", "Too many requests. Wait a minute.", {"Retry-After": str(60 - int(time.time()) % 60)}
        )
