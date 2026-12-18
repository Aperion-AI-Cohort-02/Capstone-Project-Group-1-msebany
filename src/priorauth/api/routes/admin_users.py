"""The admin users API (Reviewer Accounts Guide ch. 4 and 5, ACC-09).

HTTP only: the rules live in service/admin_users.py. GET routes need users:read, POST routes
users:manage; only GET and POST (the proxy and CORS allow nothing else). POST routes are
rate limited per admin (limits.ADMIN). A response that carries a one-time invite or reset
link is sent with Cache-Control: no-store; nothing here logs or traces it.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status

from priorauth.api import limits
from priorauth.api.deps import CurrentUser, accounts_db, require, settings_dep
from priorauth.api.errors import ApiError
from priorauth.api.limits import limiter
from priorauth.api.models import (
    AdminUser,
    AdminUserLink,
    AdminUserList,
    DeleteUserRequest,
    InviteRequest,
    Role,
    RoleRequest,
    UserStatus,
)
from priorauth.config import Settings
from priorauth.service import admin_users as service
from priorauth.service.admin_users import AdminError
from priorauth.storage.db import Database

router = APIRouter(prefix="/admin/users", tags=["admin-users"])

DEFAULT_LIMIT = 25
MAX_LIMIT = 100
NO_STORE = "private, no-store"
ERRORS = {404: {}, 409: {}, 422: {}, 429: {}, 503: {}}

Reader = Annotated[CurrentUser, Depends(require("users:read"))]
Manager = Annotated[CurrentUser, Depends(require("users:manage"))]


def _db(request: Request) -> Database:
    db = accounts_db(request)
    if db is None:
        raise ApiError(503, "database_not_configured", "DATABASE_URL is not set.")
    return db


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except AdminError as e:
        raise ApiError(e.status, e.code, e.message) from None


def _link(response: Response, result: service.LinkResult, field: str) -> AdminUserLink:
    response.headers["Cache-Control"] = NO_STORE
    return AdminUserLink(
        user=AdminUser.model_validate(result.user),
        email_sent=result.email_sent,
        **{field: result.url},
    )


@router.get("", response_model=AdminUserList, responses={503: {}})
def list_admin_users(
    request: Request,
    _user: Reader,
    q: Annotated[str | None, Query(max_length=100, description="Part of name or email")] = None,
    role: Role | None = None,
    status_: Annotated[
        list[UserStatus] | None,
        Query(alias="status", description="Repeat for several; deleted only when asked"),
    ] = None,
    sort: Literal["username", "name", "role", "status", "created", "last_login"] = "username",
    order: Literal["asc", "desc"] = "asc",
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> AdminUserList:
    items, total = service.list_page(
        _db(request),
        q=(q or "").strip() or None,
        role=role,
        statuses=list(dict.fromkeys(status_)) if status_ else None,
        sort=sort,
        descending=order == "desc",
        offset=offset,
        limit=limit,
    )
    return AdminUserList(
        items=[AdminUser.model_validate(i) for i in items], total=total, offset=offset, limit=limit
    )


@router.get("/{user_id}", response_model=AdminUser, responses={404: {}, 503: {}})
def get_admin_user(request: Request, user_id: str, _user: Reader) -> AdminUser:
    return AdminUser.model_validate(_call(service.get_view, _db(request), user_id))


@router.post(
    "", response_model=AdminUserLink, status_code=status.HTTP_201_CREATED, responses=ERRORS
)
@limiter.limit(limits.ADMIN)
def invite_user(
    request: Request,
    response: Response,
    body: InviteRequest,
    user: Manager,
    settings: Annotated[Settings, Depends(settings_dep)],
) -> AdminUserLink:
    result = _call(
        service.invite,
        _db(request),
        settings,
        user,
        username=body.username,
        display_name=body.display_name,
        email=body.email,
        role=body.role,
        request=request,
    )
    return _link(response, result, "invite_url")


@router.post("/{user_id}/invite", response_model=AdminUserLink, responses=ERRORS)
@limiter.limit(limits.ADMIN)
def resend_invite(
    request: Request,
    response: Response,
    user_id: str,
    user: Manager,
    settings: Annotated[Settings, Depends(settings_dep)],
) -> AdminUserLink:
    result = _call(service.resend_invite, _db(request), settings, user, user_id, request)
    return _link(response, result, "invite_url")


@router.post("/{user_id}/role", response_model=AdminUser, responses=ERRORS)
@limiter.limit(limits.ADMIN)
def change_role(request: Request, user_id: str, body: RoleRequest, user: Manager) -> AdminUser:
    view = _call(service.change_role, _db(request), user, user_id, body.role, request)
    return AdminUser.model_validate(view)


@router.post("/{user_id}/disable", response_model=AdminUser, responses=ERRORS)
@limiter.limit(limits.ADMIN)
def disable_user(request: Request, user_id: str, user: Manager) -> AdminUser:
    return AdminUser.model_validate(_call(service.disable, _db(request), user, user_id, request))


@router.post("/{user_id}/enable", response_model=AdminUser, responses=ERRORS)
@limiter.limit(limits.ADMIN)
def enable_user(request: Request, user_id: str, user: Manager) -> AdminUser:
    return AdminUser.model_validate(_call(service.enable, _db(request), user, user_id, request))


@router.post("/{user_id}/unlock", response_model=AdminUser, responses=ERRORS)
@limiter.limit(limits.ADMIN)
def unlock_user(request: Request, user_id: str, user: Manager) -> AdminUser:
    return AdminUser.model_validate(_call(service.unlock, _db(request), user, user_id, request))


@router.post("/{user_id}/password-reset", response_model=AdminUserLink, responses=ERRORS)
@limiter.limit(limits.ADMIN)
def password_reset(
    request: Request,
    response: Response,
    user_id: str,
    user: Manager,
    settings: Annotated[Settings, Depends(settings_dep)],
) -> AdminUserLink:
    result = _call(service.password_reset, _db(request), settings, user, user_id, request)
    return _link(response, result, "reset_url")


@router.post("/{user_id}/sign-out", response_model=AdminUser, responses=ERRORS)
@limiter.limit(limits.ADMIN)
def sign_out_user(request: Request, user_id: str, user: Manager) -> AdminUser:
    return AdminUser.model_validate(_call(service.sign_out, _db(request), user, user_id, request))


@router.post("/{user_id}/delete", response_model=AdminUser, responses=ERRORS)
@limiter.limit(limits.ADMIN)
def delete_user(
    request: Request, user_id: str, body: DeleteUserRequest, user: Manager
) -> AdminUser:
    view = _call(service.delete, _db(request), user, user_id, body.confirm_username, request)
    return AdminUser.model_validate(view)
