"""Settings read env and .env without loading .env into os.environ (except LANGSMITH_*)."""

import os
from pathlib import Path

import pytest

pytest.importorskip("pydantic_settings")

from priorauth import config
from priorauth.config import Settings, export_langsmith_env

NAMES = [
    "PRIORAUTH_ENV",
    "DATABASE_URL",
    "BLOB_READ_WRITE_TOKEN",
    "PRIORAUTH_STORAGE",
    "PRIORAUTH_CHECKPOINTER",
    "BACKEND_API_KEY",
    "ALLOWED_ORIGINS",
    "LANGSMITH_PROJECT",
    "PRIORAUTH_CACHE_DIR",
    "PRIORAUTH_GEMINI_MODEL",
    "PRIORAUTH_GEMINI_EMBED_MODEL",
    "PRIORAUTH_INTAKE_MODEL",
    "TESSERACT_CMD",
    "PRIORAUTH_TOKEN_BUDGET",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "PRIORAUTH_OFFLINE",
    "LANGSMITH_API_KEY",
    "VERCEL",
    "EMAIL_MODE",
    "RESEND_API_KEY",
    "EMAIL_FROM",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """The developer's own environment must not change what these tests see."""
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


def write_env(tmp_path: Path, text: str) -> Path:
    path = tmp_path / ".env"
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_without_env_file(monkeypatch):
    monkeypatch.setattr(config, "in_container", lambda: False)
    s = Settings(_env_file=None)
    assert s.env == "local"
    assert s.database_url is None and s.backend_api_key is None
    assert s.allowed_origins == ["http://localhost:3000"]
    assert s.langsmith_project == "priorauth-dev"
    assert s.cache_dir == Path(".cache")
    assert s.gemini_model == "gemini-3.8-flash"
    assert s.token_budget == 200_000
    assert s.storage == "auto"
    assert s.checkpointer == "auto"


def test_reads_env_file_without_loading_it_into_os_environ(tmp_path):
    env_file = write_env(
        tmp_path,
        "PRIORAUTH_ENV=preview\nDATABASE_URL=postgresql://u:p@h/db\n"
        "GEMINI_API_KEY=not-for-environ\nPRIORAUTH_TOKEN_BUDGET=5000\n",
    )
    s = Settings(_env_file=env_file)
    assert s.env == "preview"
    assert s.database_url.get_secret_value() == "postgresql://u:p@h/db"
    assert s.token_budget == 5000
    assert "PRIORAUTH_ENV" not in os.environ
    assert "DATABASE_URL" not in os.environ
    assert "GEMINI_API_KEY" not in os.environ


def test_real_environment_wins_over_env_file(tmp_path, monkeypatch):
    env_file = write_env(tmp_path, "PRIORAUTH_ENV=preview\n")
    monkeypatch.setenv("PRIORAUTH_ENV", "prod")
    assert Settings(_env_file=env_file).env == "prod"


def test_allowed_origins_comma_separated(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example, http://localhost:3000,")
    assert Settings(_env_file=None).allowed_origins == [
        "https://a.example",
        "http://localhost:3000",
    ]


def test_gemini_model_names_use_gemini_env_names(monkeypatch):
    monkeypatch.setenv("PRIORAUTH_GEMINI_MODEL", "m1")
    monkeypatch.setenv("PRIORAUTH_GEMINI_EMBED_MODEL", "e1")
    s = Settings(_env_file=None)
    assert (s.gemini_model, s.gemini_embed_model) == ("m1", "e1")


def test_cache_dir_in_container(monkeypatch):
    monkeypatch.setattr(config, "in_container", lambda: True)
    assert Settings(_env_file=None).cache_dir == Path("/tmp/priorauth-cache")


def test_cache_dir_explicit_setting_wins(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "in_container", lambda: True)
    monkeypatch.setenv("PRIORAUTH_CACHE_DIR", str(tmp_path))
    assert Settings(_env_file=None).cache_dir == tmp_path


def test_in_container_detects_vercel(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    assert config.in_container()


def test_secrets_hidden_in_repr(monkeypatch):
    monkeypatch.setenv("BACKEND_API_KEY", "s3cret-key")
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "s3cret-blob")
    text = repr(Settings(_env_file=None))
    assert "s3cret" not in text


def test_token_budget_must_be_positive(monkeypatch):
    monkeypatch.setenv("PRIORAUTH_TOKEN_BUDGET", "0")
    with pytest.raises(ValueError):
        Settings(_env_file=None)


def test_export_langsmith_env_copies_only_langsmith_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")  # the real environment wins
    env_file = write_env(
        tmp_path,
        "LANGSMITH_API_KEY=lsv2_x\nLANGSMITH_PROJECT=priorauth-ci\nLANGSMITH_TRACING=true\n"
        "GEMINI_API_KEY=not-for-environ\nDATABASE_URL=postgresql://x\n",
    )
    exported = export_langsmith_env(env_file)
    try:
        assert sorted(exported) == ["LANGSMITH_API_KEY", "LANGSMITH_PROJECT"]
        assert os.environ["LANGSMITH_API_KEY"] == "lsv2_x"
        assert os.environ["LANGSMITH_TRACING"] == "false"
        assert "GEMINI_API_KEY" not in os.environ
        assert "DATABASE_URL" not in os.environ
    finally:  # monkeypatch does not know these were set: remove them here
        for name in exported:
            os.environ.pop(name, None)


def test_export_langsmith_env_without_file(tmp_path):
    assert export_langsmith_env(tmp_path / "missing.env") == []


# --- Gemini key, offline switch and model names (read by priorauth.gemini) ---------------


def test_gemini_key_order_environment_then_env_file(tmp_path, monkeypatch):
    env_file = write_env(tmp_path, "GEMINI_API_KEY=from-dotenv\nGOOGLE_API_KEY=g-dotenv\n")
    assert Settings(_env_file=env_file).gemini_api_key.get_secret_value() == "from-dotenv"
    monkeypatch.setenv("GOOGLE_API_KEY", "g-env")
    assert Settings(_env_file=env_file).gemini_api_key.get_secret_value() == "g-env"
    monkeypatch.setenv("GEMINI_API_KEY", "  k-env  ")
    assert Settings(_env_file=env_file).gemini_api_key.get_secret_value() == "k-env"
    assert "GEMINI_API_KEY" in os.environ and os.environ["GEMINI_API_KEY"] == "  k-env  "


def test_blank_gemini_key_counts_as_unset(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "g")
    assert Settings(_env_file=None).gemini_api_key.get_secret_value() == "g"
    env_file = write_env(tmp_path, "GEMINI_API_KEY=   \n")
    monkeypatch.delenv("GOOGLE_API_KEY")
    assert Settings(_env_file=env_file).gemini_api_key is None


def test_gemini_key_hidden_in_repr(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "s3cret-gemini")
    assert "s3cret" not in repr(Settings(_env_file=None))


@pytest.mark.parametrize(
    ("value", "offline"),
    [(None, False), ("", False), ("1", True), ("true", True), ("0", True), ("false", True)],
)
def test_offline_any_value_means_offline(monkeypatch, value, offline):
    if value is not None:
        monkeypatch.setenv("PRIORAUTH_OFFLINE", value)
    assert Settings(_env_file=None).offline is offline


def test_offline_from_env_file(tmp_path):
    assert Settings(_env_file=write_env(tmp_path, "PRIORAUTH_OFFLINE=1\n")).offline


def test_gemini_reads_key_and_models_from_settings(tmp_path, monkeypatch):
    from priorauth import gemini

    monkeypatch.chdir(tmp_path)  # Settings reads ./.env
    write_env(
        tmp_path,
        "GEMINI_API_KEY=k-dotenv\nPRIORAUTH_GEMINI_MODEL=m-dotenv\n"
        "PRIORAUTH_GEMINI_EMBED_MODEL=e-dotenv\n",
    )
    assert gemini.api_key() == "k-dotenv"
    assert gemini._model(None) == "m-dotenv"
    assert gemini._model(None, embedding=True) == "e-dotenv"
    assert gemini._model("explicit") == "explicit"
    assert "GEMINI_API_KEY" not in os.environ  # read, never loaded


def test_gemini_offline_hides_a_key_found_earlier(tmp_path, monkeypatch):
    from priorauth import gemini

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert gemini.api_key() == "k"
    monkeypatch.setenv("PRIORAUTH_OFFLINE", "1")
    assert gemini.api_key() is None  # nothing cached from the first lookup


# --- Intake settings (read by intake/llm.py and intake/text.py) -----------------------------


def test_intake_model_and_tesseract_default_unset():
    s = Settings(_env_file=None)
    assert s.gemini_intake_model is None and s.tesseract_cmd is None


def test_intake_model_and_tesseract_from_env_file_and_environment(tmp_path, monkeypatch):
    env_file = write_env(
        tmp_path, "PRIORAUTH_INTAKE_MODEL=m-dotenv\nTESSERACT_CMD=C:/tools/tesseract.exe\n"
    )
    s = Settings(_env_file=env_file)
    assert s.gemini_intake_model == "m-dotenv"
    assert s.tesseract_cmd == Path("C:/tools/tesseract.exe")
    assert "TESSERACT_CMD" not in os.environ  # read, never loaded
    monkeypatch.setenv("PRIORAUTH_INTAKE_MODEL", "m-env")
    monkeypatch.setenv("TESSERACT_CMD", "")  # empty counts as unset: .env value stays
    s = Settings(_env_file=env_file)
    assert s.gemini_intake_model == "m-env"
    assert s.tesseract_cmd == Path("C:/tools/tesseract.exe")


def test_storage_choice_from_env(monkeypatch):
    monkeypatch.setenv("PRIORAUTH_STORAGE", "blob")
    assert Settings(_env_file=None).storage == "blob"


def test_unknown_storage_is_rejected(monkeypatch):
    from pydantic import ValidationError

    monkeypatch.setenv("PRIORAUTH_STORAGE", "s3")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_checkpointer_choice_from_env(monkeypatch):
    monkeypatch.setenv("PRIORAUTH_CHECKPOINTER", "sqlite")
    assert Settings(_env_file=None).checkpointer == "sqlite"


def test_unknown_checkpointer_is_rejected(monkeypatch):
    from pydantic import ValidationError

    monkeypatch.setenv("PRIORAUTH_CHECKPOINTER", "redis")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("env", "mode"), [("local", "console"), ("production", "off"), ("ci", "off")]
)
def test_email_mode_default_depends_on_env(env, mode):
    assert Settings(_env_file=None, env=env).email_mode == mode


def test_email_mode_explicit_value_wins(monkeypatch):
    monkeypatch.setenv("PRIORAUTH_ENV", "production")
    monkeypatch.setenv("EMAIL_MODE", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "re_secret_key")
    monkeypatch.setenv("EMAIL_FROM", "PriorAuth <no-reply@example.org>")
    s = Settings(_env_file=None)
    assert s.email_mode == "resend"
    assert s.email_from == "PriorAuth <no-reply@example.org>"
    assert "re_secret_key" not in repr(s)


def test_unknown_email_mode_is_rejected(monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    with pytest.raises(ValueError):
        Settings(_env_file=None)
