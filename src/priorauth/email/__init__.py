"""Email for reviewer accounts: invites, password reset links, "password changed" notices.

senders.py has the EmailSender protocol and its four modes (off, console, outbox, resend);
templates.py builds the plain-text and HTML bodies. Callers build an Email from a template
and pass its parts to get_email_sender(settings).send(...).
"""

from priorauth.email.senders import (
    ConsoleSender,
    EmailConfigError,
    EmailSender,
    OffSender,
    OutboxSender,
    ResendSender,
    get_email_sender,
)
from priorauth.email.templates import (
    Email,
    invite_email,
    password_changed_email,
    reset_email,
)

__all__ = [
    "ConsoleSender",
    "Email",
    "EmailConfigError",
    "EmailSender",
    "OffSender",
    "OutboxSender",
    "ResendSender",
    "get_email_sender",
    "invite_email",
    "password_changed_email",
    "reset_email",
]
