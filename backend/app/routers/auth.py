from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Request, Response
from sqlalchemy import delete, func, select

from ..config import get_settings
from ..errors import ApiError, conflict, not_found
from ..models import ApiKey, LoginSession, Role, User, Workspace, utcnow
from ..schemas import (
    ApiKeyCreated,
    ApiKeyIn,
    ApiKeyOut,
    LoginIn,
    MemberIn,
    MemberUpdate,
    MeOut,
    PasswordChange,
    ProfileUpdate,
    RegisterIn,
    UserOut,
    WorkspaceOut,
    WorkspaceUpdate,
)  # fmt: skip
from ..security import (
    COOKIE,
    Caller,
    Editor,
    Owner,
    SessionDep,
    Viewer,
    digest,
    hash_password,
    limit_rate,
    new_api_key,
    open_session,
    verify_password,
)  # fmt: skip
from ..services.common import audit
from ..services.documents import seed_policies

router = APIRouter(tags=["Accounts"])


def _me(caller: Caller) -> MeOut:
    return MeOut(
        user=UserOut.model_validate(caller.user),
        workspace=WorkspaceOut.model_validate(caller.user.workspace),
        effective_role=caller.role,
    )


def _set_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        COOKIE, token, max_age=settings.session_hours * 3600, httponly=True, samesite="lax",
        secure=settings.cookie_secure, path="/",
    )  # fmt: skip


def _limit_login(request: Request, email: str) -> None:
    limit = get_settings().login_attempts_per_minute
    limit_rate(f"login:email:{email.lower()[:254]}", limit)
    limit_rate(f"login:ip:{request.client.host if request.client else 'unknown'}", limit * 5)


def _email_taken(session: SessionDep, email: str) -> bool:
    return session.scalar(select(User.id).where(func.lower(User.email) == email.lower())) is not None


def _require_person(caller: Caller) -> None:
    if caller.api_key:
        raise ApiError(403, "forbidden", "API keys cannot manage accounts or keys. Sign in instead.")


@router.post("/auth/register", status_code=201)
def register(body: RegisterIn, request: Request, response: Response, session: SessionDep) -> MeOut:
    """Create a workspace and its first owner, and sign in."""
    if not get_settings().allow_registration:
        raise ApiError(403, "registration_closed", "Registration is closed on this server.")
    _limit_login(request, body.email)
    if _email_taken(session, body.email):
        raise conflict("An account with this e-mail address already exists.")
    workspace = Workspace(name=body.workspace)
    session.add(workspace)
    session.flush()
    user = User(
        workspace_id=workspace.id, email=body.email, name=body.name, role=Role.OWNER.value,
        password_hash=hash_password(body.password),
    )  # fmt: skip
    session.add(user)
    session.flush()
    caller = Caller(user, Role.OWNER, workspace.id)
    audit(session, caller, "workspace.created", "workspace", workspace.id, f"Created workspace '{workspace.name}'.")
    seed_policies(session, caller)
    token = open_session(session, user)
    session.commit()
    _set_cookie(response, token)
    return _me(caller)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, session: SessionDep) -> MeOut:
    _limit_login(request, body.email)
    user = session.scalar(select(User).where(func.lower(User.email) == body.email.strip().lower()))
    if not verify_password(user.password_hash if user else None, body.password) or user is None or not user.active:
        raise ApiError(401, "invalid_credentials", "The e-mail address or password is wrong.")
    session.execute(delete(LoginSession).where(LoginSession.user_id == user.id, LoginSession.expires_at <= utcnow()))
    token = open_session(session, user)
    session.commit()
    _set_cookie(response, token)
    return _me(Caller(user, Role(user.role), user.workspace_id))


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, session: SessionDep) -> None:
    if token := request.cookies.get(COOKIE):
        session.execute(delete(LoginSession).where(LoginSession.token_hash == digest(token)))
        session.commit()
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def me(caller: Viewer) -> MeOut:
    return _me(caller)


@router.patch("/me")
def update_me(body: ProfileUpdate, caller: Viewer, session: SessionDep) -> MeOut:
    _require_person(caller)
    caller.user.name = body.name
    session.commit()
    return _me(caller)


@router.post("/me/password", status_code=204)
def change_password(body: PasswordChange, request: Request, caller: Viewer, session: SessionDep) -> None:
    """Change the password and sign out every other session."""
    _require_person(caller)
    _limit_login(request, caller.user.email)
    if not verify_password(caller.user.password_hash, body.current_password):
        raise ApiError(422, "invalid_credentials", "The current password is wrong.")
    caller.user.password_hash = hash_password(body.new_password)
    session.execute(
        delete(LoginSession).where(
            LoginSession.user_id == caller.user.id, LoginSession.token_hash != digest(request.cookies.get(COOKIE, ""))
        )
    )
    audit(session, caller, "account.password", "user", caller.user.id, "Changed their password.")
    session.commit()


# ---- workspace


@router.patch("/workspace")
def update_workspace(body: WorkspaceUpdate, caller: Owner, session: SessionDep) -> WorkspaceOut:
    workspace = caller.user.workspace
    audit(session, caller, "workspace.renamed", "workspace", workspace.id, f"Renamed the workspace to '{body.name}'.")
    workspace.name = body.name
    session.commit()
    return WorkspaceOut.model_validate(workspace)


@router.get("/workspace/members")
def members(caller: Viewer, session: SessionDep) -> list[UserOut]:
    users = session.scalars(select(User).where(User.workspace_id == caller.workspace_id).order_by(User.created_at))
    return [UserOut.model_validate(u) for u in users]


@router.post("/workspace/members", status_code=201)
def add_member(body: MemberIn, caller: Owner, session: SessionDep) -> UserOut:
    """Add a colleague with a first password that they should change."""
    _require_person(caller)
    if _email_taken(session, body.email):
        raise conflict("An account with this e-mail address already exists.")
    user = User(
        workspace_id=caller.workspace_id, email=body.email, name=body.name, role=body.role.value,
        password_hash=hash_password(body.password),
    )  # fmt: skip
    session.add(user)
    session.flush()
    audit(session, caller, "member.added", "user", user.id, f"Added {body.email} as {body.role.value}.")
    session.commit()
    return UserOut.model_validate(user)


@router.patch("/workspace/members/{user_id}")
def update_member(user_id: uuid.UUID, body: MemberUpdate, caller: Owner, session: SessionDep) -> UserOut:
    _require_person(caller)
    # Lock all owners, so two owners cannot demote each other at once.
    owners = session.scalars(
        select(User)
        .where(User.workspace_id == caller.workspace_id, User.role == Role.OWNER, User.active)
        .with_for_update()
    ).all()
    user = session.scalar(select(User).where(User.id == user_id, User.workspace_id == caller.workspace_id))
    if user is None:
        raise not_found("Member")
    loses_owner = (body.role is not None and body.role is not Role.OWNER) or body.active is False
    if loses_owner and [o.id for o in owners] == [user.id]:
        raise conflict("The workspace needs at least one active owner.")
    if body.role is not None:
        user.role = body.role.value
    if body.active is not None:
        user.active = body.active
        if not body.active:
            session.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    state = "active" if user.active else "inactive"
    audit(session, caller, "member.updated", "user", user.id, f"{user.email} is now {user.role} and {state}.")
    session.commit()
    return UserOut.model_validate(user)


# ---- API keys


@router.get("/api-keys")
def api_keys(caller: Viewer, session: SessionDep) -> list[ApiKeyOut]:
    """Your own keys. Owners see every key of the workspace."""
    query = select(ApiKey).where(ApiKey.workspace_id == caller.workspace_id).order_by(ApiKey.created_at.desc())
    if caller.role is not Role.OWNER:
        query = query.where(ApiKey.user_id == caller.user.id)
    return [ApiKeyOut.model_validate(k) for k in session.scalars(query)]


@router.post("/api-keys", status_code=201)
def create_api_key(body: ApiKeyIn, caller: Editor, session: SessionDep) -> ApiKeyCreated:
    _require_person(caller)
    if body.role.rank > caller.role.rank:
        raise ApiError(403, "forbidden", "A key cannot have a higher role than you.")
    secret, prefix = new_api_key()
    key = ApiKey(
        user_id=caller.user.id, workspace_id=caller.workspace_id, name=body.name, prefix=prefix,
        key_hash=digest(secret), role=body.role.value,
        expires_at=utcnow() + timedelta(days=body.expires_in_days) if body.expires_in_days else None,
    )  # fmt: skip
    session.add(key)
    session.flush()
    audit(session, caller, "api_key.created", "api_key", key.id, f"Created API key '{body.name}' ({prefix}).")
    session.commit()
    return ApiKeyCreated(**ApiKeyOut.model_validate(key).model_dump(), key=secret)


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_api_key(key_id: uuid.UUID, caller: Viewer, session: SessionDep) -> None:
    _require_person(caller)
    key = session.scalar(select(ApiKey).where(ApiKey.id == key_id, ApiKey.workspace_id == caller.workspace_id))
    if key is None or (key.user_id != caller.user.id and caller.role is not Role.OWNER):
        raise not_found("API key")
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        audit(session, caller, "api_key.revoked", "api_key", key.id, f"Revoked API key '{key.name}' ({key.prefix}).")
        session.commit()
