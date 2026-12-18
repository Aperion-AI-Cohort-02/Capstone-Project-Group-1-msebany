"""Rate limits on the POST routes (slowapi): they protect the Gemini quota and the LangSmith
trace budget (guide ch. 13).

The key is the reviewer (X-Reviewer, set by the Next.js proxy from the login) when there is
one, else the client address, so one busy reviewer cannot use up everyone's budget. Behind a
proxy, run uvicorn with --proxy-headers so the address is the browser's, not the proxy's.
A request counts once it passes the API key, body validation and the case lookup (slowapi
checks inside the endpoint), so only key holders' real attempts use up a limit.
Counts are in memory per instance: good enough for a demo; a shared store (Redis) would make
them exact across instances.
"""

from __future__ import annotations

from pathlib import Path

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

CREATE_CASE = "10/minute"
RUN = "10/minute"
APPROVAL = "30/minute"
CHAT = "20/minute"
FEEDBACK = "30/minute"
ADMIN = "30/minute"  # per admin (X-Reviewer): admin users POST routes (ACC-09)
LOGIN = "10/minute"  # per address (Reviewer Accounts guide ch. 7); lockout is per account
INVITE = "10/minute"  # per address, each of invite check and accept (guide ch. 7, ACC-11)
FORGOT = "5/hour"  # per address: forgot password (guide ch. 7, ACC-12)
RESET = "10/minute"  # per address, each of reset check and reset (guide ch. 7, ACC-12)
ME = "10/minute"  # per person (X-Reviewer): each My account POST route (guide ch. 10, ACC-13)
# Per account, forgot password: reset emails one account may get in an hour. Counted from the
# audit log (auth.password_reset_requested), so it is exact across instances, unlike slowapi.
FORGOT_PER_ACCOUNT_PER_HOUR = 3


def client_key(request: Request) -> str:
    reviewer = (request.headers.get("x-reviewer") or "").strip()
    return f"reviewer:{reviewer}" if reviewer else f"ip:{get_remote_address(request)}"


def client_ip_key(request: Request) -> str:
    """The browser's address for the sign-in routes: X-Client-IP, which only the Next.js
    server sets (from Vercel's x-forwarded-for; the API key proves the caller), else the
    connection's address. Nobody is signed in yet, so there is no reviewer to key on."""
    ip = (request.headers.get("x-client-ip") or "").strip()[:45]
    return f"ip:{ip or get_remote_address(request)}"


# config_filename: never let slowapi read ./.env (see limits.env).
limiter = Limiter(key_func=client_key, config_filename=str(Path(__file__).with_name("limits.env")))
