"""The account emails, as plain text plus a simple HTML version (Reviewer Accounts Guide ch. 8).

Rules: product name, what happened, the link, when it expires, and what to do if the email was
not expected. Never case data, patient data or a password, and never a username together with a
password. Every value is HTML-escaped in the HTML part: a display name is typed by an admin and
could hold markup. Times are shown in UTC ("20 Dec 2026, 10:15 UTC"), with a naive datetime
taken as UTC.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape

PRODUCT = "PriorAuth Intelligence"
DISCLAIMER = f"{PRODUCT} prepares paperwork only. It does not make medical decisions."
IGNORE_LINE = "If you did not expect this email, you can ignore it."


@dataclass(frozen=True)
class Email:
    subject: str
    text: str
    html: str


def format_utc(at: datetime) -> str:
    at = at.replace(tzinfo=UTC) if at.tzinfo is None else at.astimezone(UTC)
    return f"{at.day} {at:%b %Y, %H:%M} UTC"


def _with_article(role: str) -> str:
    return f"{'an' if role[:1].lower() in 'aeiou' else 'a'} {role}"


def _html(paragraphs: list[str]) -> str:
    """paragraphs are already escaped HTML fragments."""
    body = "\n".join(f"<p>{p}</p>" for p in paragraphs)
    return (
        '<!DOCTYPE html>\n<html><body style="font-family: sans-serif; line-height: 1.5;">\n'
        f"{body}\n</body></html>\n"
    )


def _link(url: str) -> str:
    u = escape(url, quote=True)
    return f'<a href="{u}">{u}</a>'


def invite_email(
    display_name: str,
    username: str,
    inviter: str,
    role: str,
    url: str,
    expires_at: datetime,
) -> Email:
    """An admin invited someone: the link sets their first password."""
    until = format_utc(expires_at)
    text = (
        f"Hello {display_name},\n\n"
        f"{inviter} invited you to {PRODUCT} as {_with_article(role)}.\n"
        f"Your username is: {username}\n\n"
        f"Set your password here (the link works once, until {until}):\n"
        f"{url}\n\n"
        f"{IGNORE_LINE}\n"
        f"{DISCLAIMER}\n"
    )
    html = _html(
        [
            f"Hello {escape(display_name)},",
            f"{escape(inviter)} invited you to {PRODUCT} as {escape(_with_article(role))}.<br>"
            f"Your username is: <strong>{escape(username)}</strong>",
            f"Set your password here (the link works once, until {escape(until)}):<br>{_link(url)}",
            escape(IGNORE_LINE),
            f"<small>{escape(DISCLAIMER)}</small>",
        ]
    )
    return Email(f"You are invited to {PRODUCT}", text, html)


def reset_email(display_name: str, url: str, expires_at: datetime) -> Email:
    """Forgot password, or an admin's "Send reset link"."""
    until = format_utc(expires_at)
    text = (
        f"Hello {display_name},\n\n"
        f"Someone asked to reset the password of your {PRODUCT} account.\n\n"
        f"Choose a new password here (the link works once, until {until}):\n"
        f"{url}\n\n"
        f"If you did not ask for this, you can ignore this email: your password stays the same.\n"
        f"{DISCLAIMER}\n"
    )
    html = _html(
        [
            f"Hello {escape(display_name)},",
            f"Someone asked to reset the password of your {PRODUCT} account.",
            f"Choose a new password here (the link works once, until {escape(until)}):<br>"
            f"{_link(url)}",
            "If you did not ask for this, you can ignore this email: your password stays the same.",
            f"<small>{escape(DISCLAIMER)}</small>",
        ]
    )
    return Email(f"Reset your {PRODUCT} password", text, html)


def password_changed_email(display_name: str, at: datetime) -> Email:
    """After a change or reset: tells the person if someone else did it."""
    when = format_utc(at)
    text = (
        f"Hello {display_name},\n\n"
        f"The password of your {PRODUCT} account was changed on {when}.\n\n"
        f"If you did not do this, tell your administrator at once.\n"
        f"{DISCLAIMER}\n"
    )
    html = _html(
        [
            f"Hello {escape(display_name)},",
            f"The password of your {PRODUCT} account was changed on {escape(when)}.",
            "If you did not do this, tell your administrator at once.",
            f"<small>{escape(DISCLAIMER)}</small>",
        ]
    )
    return Email(f"Your {PRODUCT} password was changed", text, html)
