"""Roles and permissions (Reviewer Accounts Guide ch. 3, role-based access control).

Why routes ask for a permission and never for a role: adding or changing a role then changes
this one table, not every route. The role itself comes from the database on every request
(api/deps.current_user), never from a header or the session token.

Decisions: an admin may also review and approve (D3); the read-only viewer exists (D2).
"""

from __future__ import annotations

from typing import Literal

Permission = Literal[
    "cases:read",
    "cases:create",
    "runs:start",
    "cases:decide",
    "chat:ask",
    "feedback:send",
    "packet:read",
    "evaluation:read",
    "account:self",
    "users:read",
    "users:manage",
    "audit:read",
]

VIEWER: frozenset[str] = frozenset({"cases:read", "packet:read", "evaluation:read", "account:self"})
REVIEWER: frozenset[str] = VIEWER | {
    "cases:create",
    "runs:start",
    "cases:decide",
    "chat:ask",
    "feedback:send",
}
ADMIN: frozenset[str] = REVIEWER | {"users:read", "users:manage", "audit:read"}

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "admin": ADMIN,
    "reviewer": REVIEWER,
    "viewer": VIEWER,
}

ALL_PERMISSIONS: frozenset[str] = ADMIN


def allows(role: str, permission: str) -> bool:
    """Whether the role has the permission; an unknown role has none."""
    return permission in ROLE_PERMISSIONS.get(role, frozenset())
