"""Account email templates: guide ch. 8 wording, escaping, and nothing that must not be there."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from priorauth.email import invite_email, password_changed_email, reset_email
from priorauth.email.templates import DISCLAIMER, format_utc

EXPIRES = datetime(2026, 12, 20, 10, 15, tzinfo=UTC)
INVITE_URL = "https://app.example.org/invite#t=abc"
RESET_URL = "https://app.example.org/reset-password#t=xyz"
NASTY = "<b>x</b>"


def _invite(**kw):
    args = dict(
        display_name="Carla",
        username="cnew",
        inviter="B. Admin",
        role="reviewer",
        url=INVITE_URL,
        expires_at=EXPIRES,
    )
    return invite_email(**{**args, **kw})


def _all():
    return [
        _invite(),
        reset_email("Carla", RESET_URL, EXPIRES),
        password_changed_email("Carla", EXPIRES),
    ]


def test_invite_text_matches_the_guide_example():
    e = _invite()
    assert e.subject == "You are invited to PriorAuth Intelligence"
    assert e.text == (
        "Hello Carla,\n\n"
        "B. Admin invited you to PriorAuth Intelligence as a reviewer.\n"
        "Your username is: cnew\n\n"
        "Set your password here (the link works once, until 20 Dec 2026, 10:15 UTC):\n"
        f"{INVITE_URL}\n\n"
        "If you did not expect this email, you can ignore it.\n"
        "PriorAuth Intelligence prepares paperwork only. It does not make medical decisions.\n"
    )
    assert f'<a href="{INVITE_URL}">{INVITE_URL}</a>' in e.html


@pytest.mark.parametrize(("role", "phrase"), [("admin", "as an admin"), ("viewer", "as a viewer")])
def test_invite_role_article(role, phrase):
    e = _invite(role=role)
    assert phrase in e.text and phrase in e.html


def test_reset_email():
    e = reset_email("Carla", RESET_URL, EXPIRES)
    assert e.subject == "Reset your PriorAuth Intelligence password"
    assert RESET_URL in e.text and "until 20 Dec 2026, 10:15 UTC" in e.text
    assert "ignore this email" in e.text
    assert f'href="{RESET_URL}"' in e.html


def test_password_changed_email_has_no_link_and_says_tell_your_administrator():
    e = password_changed_email("Carla", EXPIRES)
    assert e.subject == "Your PriorAuth Intelligence password was changed"
    assert "changed on 20 Dec 2026, 10:15 UTC" in e.text
    assert "tell your administrator" in e.text and "tell your administrator" in e.html
    assert "http" not in e.text and "href" not in e.html


@pytest.mark.parametrize("email", _all(), ids=["invite", "reset", "changed"])
def test_every_email_has_product_disclaimer_and_both_parts(email):
    assert "PriorAuth Intelligence" in email.subject
    assert DISCLAIMER in email.text and DISCLAIMER in email.html
    assert email.html.startswith("<!DOCTYPE html>")
    assert "password:" not in email.text.lower()  # never a password, only a link to set one


def test_templates_escape_every_value_in_html():
    url = 'https://app.example.org/invite#t=a"onmouseover="alert(1)'
    emails = [
        _invite(display_name=NASTY, username=NASTY, inviter=NASTY, role=NASTY, url=url),
        reset_email(NASTY, url, EXPIRES),
        password_changed_email(NASTY, EXPIRES),
    ]
    for e in emails:
        assert NASTY not in e.html
        assert "&lt;b&gt;x&lt;/b&gt;" in e.html
        assert '"onmouseover="' not in e.html
        assert NASTY in e.text  # plain text stays as typed
        assert NASTY not in e.subject  # subjects carry no typed values


def test_times_shown_in_utc():
    assert format_utc(EXPIRES) == "20 Dec 2026, 10:15 UTC"
    berlin = EXPIRES.astimezone(timezone(timedelta(hours=1)))
    assert format_utc(berlin) == "20 Dec 2026, 10:15 UTC"
    assert format_utc(datetime(2026, 1, 5, 7, 3)) == "5 Jan 2026, 07:03 UTC"  # naive = UTC
