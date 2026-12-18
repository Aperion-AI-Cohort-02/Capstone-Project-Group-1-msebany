"""priorauth.logs (P-55): JSON lines with the context ids, text locally, configure_logging."""

import contextvars
import io
import json
import logging
import threading

import pytest

from priorauth.config import Settings
from priorauth.gemini import _error_summary
from priorauth.logs import (
    ContextFilter,
    JsonFormatter,
    TextFormatter,
    configure_logging,
    current_context,
    log_context,
    use_json,
)


def _capture(formatter: logging.Formatter) -> tuple[logging.Logger, io.StringIO]:
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.addFilter(ContextFilter())
    handler.setFormatter(formatter)
    logger = logging.getLogger(f"test.logs.{id(out)}")
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.INFO)
    return logger, out


def _lines(out: io.StringIO) -> list[dict]:
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_json_line_has_fields_and_context_ids():
    logger, out = _capture(JsonFormatter())
    with log_context(case_id="case_abc", run_id="r1", trace_id="r1"):
        logger.warning("step %s done", "intake")
    logger.info("outside")
    first, second = _lines(out)
    assert first["level"] == "WARNING" and first["message"] == "step intake done"
    assert first["logger"].startswith("test.logs.") and first["time"].endswith("+00:00")
    assert (first["case_id"], first["run_id"], first["trace_id"]) == ("case_abc", "r1", "r1")
    assert "request_id" not in first  # ids that are not set are left out
    assert set(second) == {"time", "level", "logger", "message"}


def test_ids_passed_per_line_win_over_the_context():
    logger, out = _capture(JsonFormatter())
    with log_context(case_id="from_context"):
        logger.info("x", extra={"case_id": "from_extra", "run_id": "r9"})
    [line] = _lines(out)
    assert line["case_id"] == "from_extra" and line["run_id"] == "r9"


def test_exception_gives_type_and_traceback():
    logger, out = _capture(JsonFormatter())
    try:
        raise KeyError("x")
    except KeyError:
        logger.exception("failed")
    [line] = _lines(out)
    assert line["error"] == "KeyError" and "Traceback" in line["traceback"]


def test_context_nests_resets_and_skips_none():
    with log_context(case_id="a", run_id=None):
        assert current_context() == {"case_id": "a"}
        with log_context(case_id="b", request_id="q"):
            assert current_context() == {"case_id": "b", "request_id": "q"}
        assert current_context() == {"case_id": "a"}
    assert current_context() == {}


def test_unknown_context_field_is_refused():
    with pytest.raises(ValueError, match="unknown log context field"), log_context(name="x"):
        pass


def test_context_follows_into_a_thread_started_with_a_copy():
    logger, out = _capture(JsonFormatter())
    with log_context(case_id="case_t", run_id="r2"):
        ctx = contextvars.copy_context()
    t = threading.Thread(target=ctx.run, args=(logger.info, "in thread"))
    t.start()
    t.join()
    [line] = _lines(out)
    assert line["case_id"] == "case_t" and line["run_id"] == "r2"


def test_text_format_shows_ids_in_brackets():
    logger, out = _capture(TextFormatter())
    with log_context(case_id="case_x"):
        logger.info("hello")
    assert out.getvalue().rstrip().endswith("[case_id=case_x]: hello")


@pytest.mark.parametrize(
    ("log_format", "env", "expected"),
    [
        ("auto", "production", True),
        ("auto", "preview", True),
        ("auto", "local", False),
        ("auto", "ci", False),
        ("json", "local", True),
        ("text", "production", False),
    ],
)
def test_auto_is_json_only_when_deployed(log_format, env, expected):
    assert use_json(log_format, env) is expected


def test_log_format_setting_reads_the_environment(monkeypatch):
    monkeypatch.setenv("PRIORAUTH_LOG_FORMAT", "json")
    assert Settings(_env_file=None).log_format == "json"
    monkeypatch.delenv("PRIORAUTH_LOG_FORMAT")
    assert Settings(_env_file=None).log_format == "auto"


@pytest.fixture
def restore_logging():
    root = logging.getLogger()
    saved = (root.handlers[:], root.level)
    uv = {
        n: (logging.getLogger(n).handlers[:], logging.getLogger(n).propagate)
        for n in ("uvicorn", "uvicorn.error", "uvicorn.access")
    }
    yield
    root.handlers, root.level = saved
    for n, (handlers, propagate) in uv.items():
        logging.getLogger(n).handlers, logging.getLogger(n).propagate = handlers, propagate


def test_configure_logging_is_idempotent_and_routes_uvicorn(restore_logging):
    s = Settings(_env_file=None, env="production")
    first = configure_logging(s)
    second = configure_logging(s)
    root = logging.getLogger()
    assert first not in root.handlers and root.handlers.count(second) == 1
    assert isinstance(second.formatter, JsonFormatter)
    assert root.level <= logging.INFO
    access = logging.getLogger("uvicorn.access")
    assert access.handlers == [] and access.propagate
    local = configure_logging(Settings(_env_file=None, env="local"))
    assert isinstance(local.formatter, TextFormatter)


class _ClientError(Exception):
    code = 429


def test_gemini_errors_are_logged_without_their_message():
    # A validation error's message quotes the model's answer, which is built from case data.
    assert _error_summary(_ClientError("quota for Dana Whitfield")) == "_ClientError 429"
    assert _error_summary(ValueError("Dana Whitfield 1971-04-18")) == "ValueError"
