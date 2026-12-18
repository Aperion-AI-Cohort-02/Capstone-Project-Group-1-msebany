"""Log lines from the API carry case_id, run_id, trace_id and request_id, and never case
content (P-55)."""

import io
import json
import logging

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from priorauth.api.main import bind_log_context
from priorauth.logs import ContextFilter, JsonFormatter

from .support import case_001_facts, make_api

PHI = ("Dana Whitfield", "1971-04-18", "CRH")  # case_001's member name, DOB, member id prefix


@pytest.fixture
def json_logs():
    """Root-logger JSON lines, captured like the deployed handler writes them."""
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.addFilter(ContextFilter())
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield lambda: [json.loads(line) for line in out.getvalue().splitlines()]
    root.removeHandler(handler)
    root.setLevel(level)


def test_run_lines_carry_case_run_and_trace_ids(tmp_path, json_logs):
    def logging_intake(case_dir):
        # Logged inside a graph step, in the run's worker thread.
        logging.getLogger("priorauth.intake.test").info("intake read %d files", 4)
        return case_001_facts(case_dir)

    api = make_api(tmp_path, intake_fn=logging_intake)
    case_id = api.new_case()
    events = api.run(case_id)
    run_id = events[0][1]["run_id"]
    lines = json_logs()

    route = [ln for ln in lines if ln["logger"] == "priorauth.api.routes.runs"]
    assert [ln["message"] for ln in route][0] == "run run_started"
    assert route[-1]["message"] == "run awaiting_approval"
    assert any(ln["message"] == "run step_finished intake_documents" for ln in route)
    for ln in route:
        assert ln["case_id"] == case_id and ln["run_id"] == run_id == ln["trace_id"]

    [step] = [ln for ln in lines if ln["logger"] == "priorauth.intake.test"]
    assert step["case_id"] == case_id and step["run_id"] == run_id == step["trace_id"]


def test_no_case_content_in_any_log_line(api, json_logs):
    case_id = api.new_case()
    api.run(case_id)
    api.decide(case_id, "approved")
    letter = api.get(f"/cases/{case_id}").json()["packet"]["letter_text"]
    text = "\n".join(json.dumps(ln) for ln in json_logs())
    assert text  # there were log lines
    for value in (*PHI, letter[:40]):
        assert value not in text


def test_request_id_and_case_id_reach_a_sync_route(json_logs):
    # Sync routes run in a worker thread; the dependency's context must reach it.
    app = FastAPI()
    log = logging.getLogger("priorauth.test.route")

    @app.get("/cases/{case_id}/ping", dependencies=[Depends(bind_log_context)])
    def ping(case_id: str) -> dict:
        log.info("ping")
        return {}

    @app.get("/other", dependencies=[Depends(bind_log_context)])
    def other() -> dict:
        log.info("other")
        return {}

    with TestClient(app) as client:
        client.get("/cases/case_zz/ping")
        client.get("/cases/case_zz/ping")
        client.get("/other")
    first, second, third = [ln for ln in json_logs() if ln["logger"] == "priorauth.test.route"]
    assert first["case_id"] == "case_zz" and len(first["request_id"]) == 12
    assert first["request_id"] != second["request_id"]
    assert "case_id" not in third and third["request_id"]
