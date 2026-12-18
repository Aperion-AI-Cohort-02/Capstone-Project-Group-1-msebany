"""Settings: the one place the backend reads its configuration.

Why one class: the same code runs locally, in Docker, in CI and on Vercel, and each sets
config differently (a .env file, env_file in compose, real environment variables). Every
setting is read here, from real environment variables first, then from .env in the working
directory.

.env is read, never loaded: pydantic-settings parses it with python-dotenv's dotenv_values
and only fills this model, so .env's other entries (a Gemini key, for example) never reach
os.environ. gemini.py follows the same rule for the key. The one exception is
export_langsmith_env(): LangSmith reads os.environ itself, so an entry point (the CLI, later
the API) copies the LANGSMITH_* keys, and only those, before it starts a run.

An empty variable counts as unset (KEY= in .env does not hide a key set elsewhere).

Secrets are SecretStr, so they show as '**********' in repr, logs and traces.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from dotenv import dotenv_values
from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_EMBED_MODEL = "gemini-embedding-001"
MODEL_ENV = "PRIORAUTH_GEMINI_MODEL"
EMBED_MODEL_ENV = "PRIORAUTH_GEMINI_EMBED_MODEL"
INTAKE_MODEL_ENV = "PRIORAUTH_INTAKE_MODEL"  # intake-only override of the Gemini model
TESSERACT_ENV = "TESSERACT_CMD"
KEY_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY")  # first one set wins
OFFLINE_ENV = "PRIORAUTH_OFFLINE"  # any non-empty value: act as if no key exists (tests)
CHECKPOINTER_ENV = "PRIORAUTH_CHECKPOINTER"  # auto | postgres | sqlite | memory

ENV_FILE = Path(".env")
LOCAL_CACHE_DIR = Path(".cache")
# Containers (Docker, Vercel) may only write under /tmp.
CONTAINER_CACHE_DIR = Path("/tmp/priorauth-cache")
LANGSMITH_PREFIX = "LANGSMITH_"


def in_container() -> bool:
    """True inside Docker (/.dockerenv) or on Vercel (VERCEL is set)."""
    return Path("/.dockerenv").exists() or bool(os.environ.get("VERCEL"))


def _default_cache_dir() -> Path:
    return CONTAINER_CACHE_DIR if in_container() else LOCAL_CACHE_DIR


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",  # .env may hold keys no setting uses
        env_ignore_empty=True,
        validate_by_name=True,  # Settings(env="ci") in tests, env names otherwise
    )

    env: str = Field("local", validation_alias="PRIORAUTH_ENV")
    # API log lines (priorauth.logs): auto = JSON when env is production or preview, else text.
    log_format: Literal["auto", "json", "text"] = Field(
        "auto", validation_alias="PRIORAUTH_LOG_FORMAT"
    )
    database_url: SecretStr | None = Field(None, validation_alias="DATABASE_URL")
    blob_read_write_token: SecretStr | None = Field(None, validation_alias="BLOB_READ_WRITE_TOKEN")
    # Where documents and approved packets live (priorauth.storage.get_storage):
    # auto = Vercel Blob when BLOB_READ_WRITE_TOKEN is set, else local folders.
    storage: Literal["auto", "local", "blob"] = Field("auto", validation_alias="PRIORAUTH_STORAGE")
    # Where graph checkpoints live (agents.graph.make_checkpointer): auto = Postgres when
    # DATABASE_URL is set, else a SQLite file under cache_dir. memory = lost on exit (tests).
    checkpointer: Literal["auto", "postgres", "sqlite", "memory"] = Field(
        "auto", validation_alias=CHECKPOINTER_ENV
    )
    backend_api_key: SecretStr | None = Field(None, validation_alias="BACKEND_API_KEY")
    # Comma-separated in the environment: ALLOWED_ORIGINS=https://a.app,http://localhost:3000
    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"],
        validation_alias="ALLOWED_ORIGINS",
    )
    langsmith_project: str = Field("priorauth-dev", validation_alias="LANGSMITH_PROJECT")
    # The LangSmith experiment comparison page the Evaluation screen links to (optional, http(s)
    # only; anything else is dropped so the page never renders a javascript: or data: link).
    langsmith_compare_url: str | None = Field(None, validation_alias="LANGSMITH_COMPARE_URL")
    cache_dir: Path = Field(
        default_factory=_default_cache_dir, validation_alias="PRIORAUTH_CACHE_DIR"
    )
    # GEMINI_API_KEY, else GOOGLE_API_KEY; the real environment beats .env for each.
    gemini_api_key: SecretStr | None = Field(None, validation_alias=AliasChoices(*KEY_NAMES))
    offline: bool = Field(False, validation_alias=OFFLINE_ENV)
    gemini_model: str = Field(DEFAULT_MODEL, validation_alias=MODEL_ENV)
    gemini_embed_model: str = Field(DEFAULT_EMBED_MODEL, validation_alias=EMBED_MODEL_ENV)
    # Unset: intake's gap-filling uses gemini_model like every other Gemini call.
    gemini_intake_model: str | None = Field(None, validation_alias=INTAKE_MODEL_ENV)
    # The tesseract executable; unset = look on PATH, then the default Windows folder.
    tesseract_cmd: Path | None = Field(None, validation_alias=TESSERACT_ENV)
    # Same default as schemas.RunGuards.max_tokens; a new run's guards use this value.
    token_budget: int = Field(200_000, gt=0, validation_alias="PRIORAUTH_TOKEN_BUDGET")
    # Reviewer accounts (accounts/passwords.py). 15 = NIST SP 800-63B-4 minimum when the
    # password is the only factor (decision D1); 8 is the floor even with MFA.
    password_min_length: int = Field(15, ge=8, le=128, validation_alias="PASSWORD_MIN_LENGTH")
    # Have I Been Pwned range check (accounts/pwned.py); always off with PRIORAUTH_OFFLINE.
    pwned_passwords: Literal["on", "off"] = Field("on", validation_alias="PWNED_PASSWORDS")
    # Start of invite and reset links. Never taken from a request header: a forged Host would
    # send links to someone else's site. http(s) only, no trailing slash.
    app_base_url: str = Field("http://localhost:3000", validation_alias="APP_BASE_URL")
    invite_ttl_hours: int = Field(72, gt=0, validation_alias="INVITE_TTL_HOURS")
    reset_ttl_minutes: int = Field(30, gt=0, validation_alias="RESET_TTL_MINUTES")
    # Account lockout (api/routes/internal_auth.py): after this many wrong passwords in a row
    # the account is locked for lockout_minutes. Short locks limit deliberate lock-outs.
    lockout_threshold: int = Field(10, gt=0, validation_alias="LOCKOUT_THRESHOLD")
    lockout_minutes: int = Field(15, gt=0, validation_alias="LOCKOUT_MINUTES")
    # The old demo logins (username:bcrypt-hash,...), read only by
    # `python -m priorauth.accounts import-demo-users`. Removed with the demo path (ACC-17).
    demo_users: SecretStr | None = Field(None, validation_alias="DEMO_USERS")
    # Who the API caller is (api/deps.current_user). demo = trust X-Reviewer as a reviewer, as
    # before accounts (admin-only permissions refused); backend = the users table, checked on
    # every request. Switched together with the Next.js AUTH_SOURCE; "demo" goes in ACC-17.
    auth_source: Literal["demo", "backend"] = Field("demo", validation_alias="AUTH_SOURCE")
    # How invite, reset and "password changed" emails go out (priorauth.email): off = nothing
    # is sent (the admin copies the link), console = printed in the terminal (local only),
    # outbox = JSON files under cache_dir/outbox (e2e tests), resend = the Resend REST API.
    # Unset: console when env is "local", else off.
    email_mode: Literal["off", "console", "outbox", "resend"] | None = Field(
        None, validation_alias="EMAIL_MODE"
    )
    resend_api_key: SecretStr | None = Field(None, validation_alias="RESEND_API_KEY")
    # Sender for resend mode, on a verified domain:
    # "PriorAuth Intelligence <no-reply@example.org>".
    email_from: str | None = Field(None, validation_alias="EMAIL_FROM")

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def _blank_key_is_none(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip() or None
        return v

    @field_validator("langsmith_compare_url", mode="before")
    @classmethod
    def _http_url_only(cls, v: object) -> object:
        if isinstance(v, str):
            v = v.strip()
            return v if v.lower().startswith(("https://", "http://")) else None
        return v

    @field_validator("app_base_url", mode="before")
    @classmethod
    def _http_base_url(cls, v: object) -> object:
        if isinstance(v, str):
            v = v.strip().rstrip("/")
            if not v.lower().startswith(("https://", "http://")):
                raise ValueError("APP_BASE_URL must start with http:// or https://")
        return v

    @field_validator("offline", mode="before")
    @classmethod
    def _any_value_means_offline(cls, v: object) -> object:
        # As before Settings: PRIORAUTH_OFFLINE=0 or =false also means offline. Failing
        # towards "no key" is the safe side, and a typo can never raise here.
        if isinstance(v, str):
            return bool(v.strip())
        return v

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @model_validator(mode="after")
    def _default_email_mode(self) -> Settings:
        # Printing links is fine on your own computer; anywhere else they would end up in
        # shared logs, so the default there is to send nothing.
        if self.email_mode is None:
            self.email_mode = "console" if self.env == "local" else "off"
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """The process's settings, read once. Tests build Settings(...) directly instead."""
    return Settings()


def export_langsmith_env(env_file: Path = ENV_FILE) -> list[str]:
    """Copy the LANGSMITH_* entries of .env into os.environ for LangSmith to read.

    Only keys starting with LANGSMITH_ are copied, and a variable already set in the real
    environment wins. Returns the names that were set (never the values)."""
    exported = []
    for name, value in dotenv_values(env_file).items():
        if name.startswith(LANGSMITH_PREFIX) and value is not None and name not in os.environ:
            os.environ[name] = value
            exported.append(name)
    return exported
