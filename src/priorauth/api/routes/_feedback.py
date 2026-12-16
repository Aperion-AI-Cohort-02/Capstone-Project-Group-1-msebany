"""Sending LangSmith feedback from a route without ever breaking the request.

Why: feedback is a side channel. tracing.send_feedback already returns False instead of
raising, but a request must never fail because of feedback, so this guard catches anything
else as well (a thread error, a mocked or replaced sender). Only the key and the exception
type are logged, never the comment: comments are reviewer text.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

log = logging.getLogger(__name__)


async def send_feedback_safely(
    send: Callable[..., bool],
    run_id: str,
    key: str,
    score: float,
    comment: str | None = None,
) -> bool:
    """Run send(run_id, key, score, comment) in a worker thread. True when sent; False when
    not sent or when it failed (logged). The route passes its own send_feedback so tests
    can replace it on the route module."""
    try:
        return bool(await asyncio.to_thread(send, run_id, key, score, comment))
    except Exception as e:  # noqa: BLE001  feedback is never worth failing a request
        log.warning("LangSmith feedback %r not sent: %s", key, type(e).__name__)
        return False
