"""POST /cases/{id}/runs (Server-Sent Events, one run per case) and GET /cases/{id}/status."""

import asyncio
import threading

from priorauth.api.routes import runs as runs_route

from .support import assert_error, case_001_facts, make_api, parse_sse


def test_run_streams_events_until_the_approval_gate(api):
    case_id = api.new_case()
    events = api.run(case_id)
    kinds = [k for k, _ in events]
    assert kinds[0] == "run_started" and kinds[-1] == "awaiting_approval"
    assert set(kinds[1:-1]) == {"step_finished"}
    started = events[0][1]
    assert started["case_id"] == case_id and started["run_id"]
    assert "trace_url" in started
    nodes = [d["node"] for k, d in events if k == "step_finished"]
    assert "intake_documents" in nodes and "await_approval" not in nodes[:1]
    # Each step is saved, the run id kept, the status set; nothing is saved as a packet.
    assert [s["step"] for s in api.db.list_steps(case_id)] == nodes
    assert api.db.latest_run_id(case_id) == started["run_id"]
    assert api.db.get_case(case_id)["status"] == "awaiting_approval"
    assert api.db.get_packet(case_id) is None and not (api.tmp_path / "runs").exists()


def test_events_carry_ids_and_node_names_only(api):
    case_id = api.new_case()
    r = api.post(f"/cases/{case_id}/runs")
    letter = api.get(f"/cases/{case_id}").json()["packet"]["letter_text"]
    assert letter[:40] not in r.text
    for _, data in parse_sse(r.text):
        assert set(data) <= {"case_id", "run_id", "trace_url", "node", "message"}


def test_a_second_run_at_the_gate_only_reports_it(api):
    case_id = api.new_case()
    api.run(case_id)
    assert [k for k, _ in api.run(case_id)] == ["awaiting_approval"]


def test_status(api):
    case_id = api.new_case()
    r = api.get(f"/cases/{case_id}/status").json()
    assert r == {
        "case_id": case_id,
        "status": "new",
        "run_status": "not_started",
        "current_step": None,
        "steps": [],
    }
    api.run(case_id)
    r = api.get(f"/cases/{case_id}/status").json()
    assert r["status"] == "awaiting_approval" and r["run_status"] == "awaiting_approval"
    assert r["current_step"] == "await_approval" and r["steps"][-1] == "await_approval"


def test_unknown_case_is_404(api):
    assert_error(api.post("/cases/case_404/runs"), 404, "case_not_found")
    assert_error(api.get("/cases/case_404/status"), 404, "case_not_found")


def test_a_run_already_in_progress_is_409(api):
    case_id = api.new_case()
    assert api.db.claim_run(case_id) is not None  # another request holds the case
    assert_error(api.post(f"/cases/{case_id}/runs"), 409, "run_in_progress")
    assert api.db.list_steps(case_id) == []


def test_two_concurrent_runs_one_gets_409(tmp_path):
    entered, release = threading.Event(), threading.Event()

    def slow_intake(case_dir):
        entered.set()
        assert release.wait(10)
        return case_001_facts(case_dir)

    api = make_api(tmp_path, intake_fn=slow_intake)
    case_id = api.new_case()

    async def scenario():
        async with api.client() as c:
            headers = api.headers("test-api-key-0123456789", "reviewer1", api.identity())
            first = asyncio.create_task(c.post(f"/cases/{case_id}/runs", headers=headers))
            assert await asyncio.to_thread(entered.wait, 10)  # the first run is in intake
            second = await c.post(f"/cases/{case_id}/runs", headers=headers)
            release.set()
            return await first, second

    first, second = asyncio.run(scenario())
    assert_error(second, 409, "run_in_progress")
    assert first.status_code == 200
    assert parse_sse(first.text)[-1][0] == "awaiting_approval"
    assert api.db.get_case(case_id)["status"] == "awaiting_approval"  # the lock is released


def test_a_failing_run_streams_an_error_event_and_can_be_retried(tmp_path, monkeypatch):
    calls = {"n": 0}

    def flaky_intake(case_dir):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("secret detail from a document")
        return case_001_facts(case_dir)

    flushed = []
    monkeypatch.setattr(runs_route, "flush_traces", lambda: flushed.append(1))
    api = make_api(tmp_path, intake_fn=flaky_intake)
    case_id = api.new_case()
    r = api.post(f"/cases/{case_id}/runs")
    assert r.status_code == 200
    kind, data = parse_sse(r.text)[-1]
    assert kind == "error" and data == {"case_id": case_id, "message": runs_route.RUN_FAILED}
    assert "secret" not in r.text
    assert api.db.get_case(case_id)["status"] == "error"
    assert flushed == [1]
    # The retry continues from the checkpoint and reaches the gate.
    assert [k for k, _ in api.run(case_id)][-1] == "awaiting_approval"
    assert flushed == [1, 1]


def test_traces_are_flushed_after_a_successful_run(api, monkeypatch):
    flushed = []
    monkeypatch.setattr(runs_route, "flush_traces", lambda: flushed.append(1))
    api.run(api.new_case())
    assert flushed == [1]


def test_runs_are_rate_limited(api):
    # Counted once a request passes auth, validation and the case lookup (api/limits.py).
    case_id = api.new_case()
    for _ in range(10):  # limits.RUN = 10/minute; after the first, each only reports the gate
        assert api.post(f"/cases/{case_id}/runs").status_code == 200
    assert_error(api.post(f"/cases/{case_id}/runs"), 429, "rate_limited")
    assert api.db.get_case(case_id)["status"] == "awaiting_approval"  # 429 claims nothing
