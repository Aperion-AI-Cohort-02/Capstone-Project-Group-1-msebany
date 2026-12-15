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

Secrets are SecretStr, so they show as '**********' in repr, logs and traces.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from dotenv import dotenv_values
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from priorauth.gemini import DEFAULT_EMBED_MODEL, DEFAULT_MODEL, EMBED_MODEL_ENV, MODEL_ENV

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
        extra="ignore",  # .env also holds keys other parts read (GEMINI_API_KEY, ...)
        validate_by_name=True,  # Settings(env="ci") in tests, env names otherwise
    )

    env: str = Field("local", validation_alias="PRIORAUTH_ENV")
    database_url: SecretStr | None = Field(None, validation_alias="DATABASE_URL")
    blob_read_write_token: SecretStr | None = Field(None, validation_alias="BLOB_READ_WRITE_TOKEN")
    backend_api_key: SecretStr | None = Field(None, validation_alias="BACKEND_API_KEY")
    # Comma-separated in the environment: ALLOWED_ORIGINS=https://a.app,http://localhost:3000
    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"],
        validation_alias="ALLOWED_ORIGINS",
    )
    langsmith_project: str = Field("priorauth-dev", validation_alias="LANGSMITH_PROJECT")
    cache_dir: Path = Field(
        default_factory=_default_cache_dir, validation_alias="PRIORAUTH_CACHE_DIR"
    )
    gemini_model: str = Field(DEFAULT_MODEL, validation_alias=MODEL_ENV)
    gemini_embed_model: str = Field(DEFAULT_EMBED_MODEL, validation_alias=EMBED_MODEL_ENV)
    # Same default as schemas.RunGuards.max_tokens; a new run's guards use this value.
    token_budget: int = Field(200_000, gt=0, validation_alias="PRIORAUTH_TOKEN_BUDGET")

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v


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
