"""The four ways an email can leave the backend, chosen by Settings.email_mode (EMAIL_MODE).

Why FastAPI sends email at all: it creates the invite and reset tokens, and a token must
never travel anywhere except inside the link. So the link goes straight from the token code
into an email body, and nowhere else.

Why no logging of addresses, links or bodies: logs are shared (Vercel, LangSmith, CI) and a
link is a one-time password. Failures are logged by exception type or HTTP status only. The
one exception is console mode, whose whole point is to show the email to a developer; it
prints to stdout (not logging) and is refused unless PRIORAUTH_ENV=local.

send() never raises: an invite or reset already exists when we try to send, and the admin
can always copy its link from the screen (the response says email_sent: false).
"""

from __future__ import annotations

import json
import logging
import secrets
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TextIO

from pydantic import SecretStr

if TYPE_CHECKING:
    import httpx

    from priorauth.config import Settings

logger = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"
RESEND_TIMEOUT_SECONDS = 10.0
# Resend answers 403 to a request without a User-Agent; generic on purpose.
USER_AGENT = "priorauth-email"


class EmailConfigError(RuntimeError):
    """The chosen EMAIL_MODE cannot work with these settings (raised at construction)."""


class EmailSender(Protocol):
    def send(self, to: str, subject: str, text: str, html: str) -> bool:
        """Send one email. True when it was handed over, False otherwise; never raises."""
        ...


class OffSender:
    """Sends nothing. The admin copies the link from the screen."""

    def send(self, to: str, subject: str, text: str, html: str) -> bool:
        return False


class ConsoleSender:
    """Prints the whole email, link included, to the terminal. Local development only."""

    def __init__(self, env: str, stream: TextIO | None = None):
        if env != "local":
            raise EmailConfigError(
                "EMAIL_MODE=console is allowed only with PRIORAUTH_ENV=local: "
                "elsewhere the links would end up in shared logs"
            )
        self._stream = stream

    def send(self, to: str, subject: str, text: str, html: str) -> bool:
        out = self._stream or sys.stdout
        try:
            print(
                f"----- email (console mode) -----\nTo: {to}\nSubject: {subject}\n\n{text}\n"
                "--------------------------------",
                file=out,
                flush=True,
            )
        except Exception as e:  # a closed stream must not break an invite
            logger.warning("console email failed: %s", type(e).__name__)
            return False
        return True


class OutboxSender:
    """Writes each email as a JSON file under <cache_dir>/outbox/, for e2e tests and QA."""

    def __init__(self, cache_dir: Path):
        self.folder = Path(cache_dir) / "outbox"

    def send(self, to: str, subject: str, text: str, html: str) -> bool:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")  # sorts by time
        path = self.folder / f"{stamp}-{secrets.token_hex(4)}.json"
        body = {"to": to, "subject": subject, "text": text, "html": html}
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as e:
            logger.warning("outbox email failed: %s", type(e).__name__)
            return False
        return True


class ResendSender:
    """Calls the Resend REST API with httpx (no SDK, the same approach as storage/blob.py).

    POST https://api.resend.com/emails with a Bearer key, JSON {from, to, subject, text, html};
    200 = accepted. Checked against resend.com/docs/api-reference on 2026-12-17."""

    def __init__(
        self,
        api_key: SecretStr | str | None,
        sender: str | None,
        *,
        client: httpx.Client | None = None,
        url: str = RESEND_URL,
    ):
        key = api_key if isinstance(api_key, SecretStr) or api_key is None else SecretStr(api_key)
        if key is None or not key.get_secret_value().strip():
            raise EmailConfigError("EMAIL_MODE=resend needs RESEND_API_KEY")
        if not sender or not sender.strip():
            raise EmailConfigError("EMAIL_MODE=resend needs EMAIL_FROM")
        self._key = key
        self._from = sender.strip()
        self._client = client
        self._url = url

    def send(self, to: str, subject: str, text: str, html: str) -> bool:
        import httpx

        headers = {
            "Authorization": f"Bearer {self._key.get_secret_value()}",
            "User-Agent": USER_AGENT,
            # A retried request within 24 h never sends the email twice.
            "Idempotency-Key": str(uuid.uuid4()),
        }
        body = {"from": self._from, "to": [to], "subject": subject, "text": text, "html": html}
        http = self._client or httpx.Client(timeout=RESEND_TIMEOUT_SECONDS)
        try:
            response = http.post(self._url, json=body, headers=headers)
        except Exception as e:  # type only: a message could echo the request
            logger.warning("resend email failed: %s", type(e).__name__)
            return False
        finally:
            if self._client is None:
                http.close()
        if not 200 <= response.status_code < 300:
            logger.warning("resend email failed: HTTP %d", response.status_code)
            return False
        return True


def get_email_sender(settings: Settings) -> EmailSender:
    """The sender for settings.email_mode. Raises EmailConfigError for a setting that cannot
    work (console outside local, resend without a key or sender), so a bad deploy fails at
    start-up instead of silently dropping emails. PRIORAUTH_OFFLINE turns resend off, so tests
    can never reach the network."""
    mode = settings.email_mode or "off"
    if mode == "console":
        return ConsoleSender(settings.env)
    if mode == "outbox":
        return OutboxSender(settings.cache_dir)
    if mode == "resend":
        sender = ResendSender(settings.resend_api_key, settings.email_from)  # check config
        return OffSender() if settings.offline else sender
    return OffSender()
