"""Writing a case event to the audit log from a route without ever breaking the request.

Why: case events (Reviewer Accounts Guide ch. 9) record who created, ran, decided, asked
about or downloaded a case. They are written AFTER the route's work succeeded, and the
audit is a side record: if writing it fails, the reviewer's action still stands and the
response is unchanged. The failure is logged by exception type only (like
send_feedback_safely and access.denied in api/deps.py).

Only allow-listed details reach the row (accounts/audit.DETAIL_KEYS): never a note, a chat
question or answer, document text or a patient name.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Request

from priorauth.accounts import audit
from priorauth.api.deps import CurrentUser, accounts_db

log = logging.getLogger(__name__)


def record_case_event(
    request: Request, user: CurrentUser, action: str, case_id: str, **details: Any
) -> None:
    """One audit row: actor = the caller (in demo mode the X-Reviewer name, or anonymous
    when there is none), target = the case. Never raises."""
    try:
        db = accounts_db(request)
        if db is None:
            return
        actor = user if user.id else (user.username or None)
        audit.record(db, actor, action, "case", case_id, case_id, "success", request, **details)
    except Exception as e:  # noqa: BLE001  the audit never breaks a request
        log.warning("audit %s not written: %s", action, type(e).__name__)
