"""Web API tests: build lifecycle (auto + human checkpoint), SSE, runs, chat, upload safety, secrets.

Every LLM call goes to the scripted SmartFake from test_stage3; nothing touches the network.
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from forgeai.config import get_settings
from forgeai.llm import LLM
from server import app as app_module
from server.app import create_app
from server.settings import STOPPED_BY_PERSON, ServerConfig
from test_stage3 import HR_DOCS, SmartFake

SECRET = "sk-test-SECRET-do-not-leak-1234"
ROOT = Path(__file__).resolve().parent.parent


class AskingFake(SmartFake):
    """Proposes two clarifying questions so the checkpoint has something to show."""

    def _clarifying_questions(self, p):
        return json.dumps({"questions": [
            {"question": "Who will use the assistant?", "why": "sets the audience"},
            {"question": "How formal should it sound?", "why": "sets the tone"}]})


def make_client(tmp_path: Path, fake_cls=SmartFake, **limits) -> TestClient:
    config = replace(ServerConfig(runs_dir=tmp_path / "runs", frontend_dir=tmp_path / "no-ui"), **limits)

    def factory(role: str) -> LLM:
        return LLM(f"fake-{role}", backend=fake_cls(), settings=get_settings())

    return TestClient(create_app(config, factory))


def hr_files():
    return [("files", (p.name, p.read_bytes(), "text/markdown")) for p in sorted(HR_DOCS.glob("*.md"))]


def start_build(client: TestClient, auto: bool = True, **form) -> str:
    data = {"brief": "An assistant that answers Northwind staff questions about leave and expenses.",
            "auto": str(auto).lower(), "max_iters": "1", **form}
    response = client.post("/api/builds", data=data, files=hr_files())
    assert response.status_code == 201, response.text
    return response.json()["run_id"]


def wait_for(client: TestClient, run_id: str, statuses: set[str], timeout: float = 60) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = client.get(f"/api/builds/{run_id}").json()
        if snap["status"] in statuses:
            return snap
        if snap["status"] in {"failed", "stopped", "expired"} - statuses:
            pytest.fail(f"build ended as {snap['status']}: {snap['error']}")
        time.sleep(0.05)
    pytest.fail(f"build did not reach {statuses} in time")


def sse_events(client: TestClient, run_id: str) -> list[tuple[str, dict]]:
    events, name = [], None
    with client.stream("GET", f"/api/builds/{run_id}/events") as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                events.append((name, json.loads(line[6:])))
                if name == "end":
                    break
    return events


# ------------------------------------------------------------------ build lifecycle


def test_auto_build_runs_end_to_end_and_streams_events(tmp_path):
    client = make_client(tmp_path)
    run_id = start_build(client)
    snap = wait_for(client, run_id, {"done"})
    assert all(s["status"] != "pending" for s in snap["stages"].values())
    assert snap["llm_calls"] > 0

    events = sse_events(client, run_id)
    names = [n for n, _ in events]
    assert "stage_start" in names and "stage_finish" in names and names[-1] == "end"
    started = {e["stage"] for n, e in events if n == "stage_start"}
    assert {"intake", "generate", "evals", "baseline", "optimize", "report"} <= started
    assert any(n == "finished" and e["exit_code"] == 0 for n, e in events)

    runs = client.get("/api/runs").json()
    row = next(r for r in runs if r["id"] == run_id)
    assert row["status"] == "done" and row["total"] and row["showcase"] is False

    detail = client.get(f"/api/runs/{run_id}").json()
    assert detail["report"]["final_total"] == row["total"]
    assert detail["evals"]["cases"] and detail["results"]
    assert detail["versions"] and "folder" not in detail["agent"]["docs"]  # no server paths leak
    assert client.get(f"/api/runs/{run_id}/files/agent.yaml").status_code == 200
    assert client.get(f"/api/runs/{run_id}/files/build_log.json").status_code == 404  # not a download


def test_sse_resumes_after_last_event_id(tmp_path):
    client = make_client(tmp_path)
    run_id = start_build(client)
    wait_for(client, run_id, {"done"})
    total = len(client.app.state.manager.jobs[run_id].events)
    with client.stream("GET", f"/api/builds/{run_id}/events", headers={"Last-Event-ID": str(total - 2)}) as r:
        ids = [json.loads(line[6:]).get("id") for line in r.iter_lines() if line.startswith("data: ")]
    assert [i for i in ids if i is not None] == [total - 1]


def test_human_checkpoint_questions_edit_and_approve(tmp_path):
    client = make_client(tmp_path, fake_cls=AskingFake)
    run_id = start_build(client, auto=False)
    wait_for(client, run_id, {"awaiting_answers"})
    questions = client.get(f"/api/builds/{run_id}/questions").json()["questions"]
    assert [q["why"] for q in questions] == ["sets the audience", "sets the tone"]
    assert client.post(f"/api/builds/{run_id}/approve").status_code == 409  # not at that step yet

    assert client.post(f"/api/builds/{run_id}/answers", json={"answers": ["Office staff", ""]}).status_code == 200
    wait_for(client, run_id, {"awaiting_approval"})
    reqs = client.get(f"/api/builds/{run_id}/requirements").json()["requirements"]
    assert reqs["clarifications"][0]["answer"] == "Office staff" and reqs["approved"] is False

    edited = client.put(f"/api/builds/{run_id}/requirements", json={
        "must_answer_topics": ["annual leave entitlement", "sick leave certificate"],
        "must_refuse_topics": ["legal advice", "salary negotiation"]}).json()["requirements"]
    assert "annual leave entitlement; sick leave certificate" in edited["scope"] or "and" in edited["scope"]
    assert client.put(f"/api/builds/{run_id}/requirements",
                      json={"must_answer_topics": [], "must_refuse_topics": []}).status_code == 409

    assert client.post(f"/api/builds/{run_id}/approve").status_code == 200
    wait_for(client, run_id, {"done"})
    saved = json.loads((tmp_path / "runs" / run_id / "requirements.json").read_text(encoding="utf-8"))
    assert saved["approved"] is True and saved["must_refuse_topics"] == ["legal advice", "salary negotiation"]
    log = json.loads((tmp_path / "runs" / run_id / "build_log.json").read_text(encoding="utf-8"))
    assert log["stages"][0]["name"] == "intake" and log["stages"][0]["status"].startswith("skipped")


def test_queue_full_is_rejected(tmp_path):
    client = make_client(tmp_path, max_queue=0)
    response = client.post("/api/builds", data={"brief": "An assistant for Northwind HR policies, please."},
                           files=hr_files())
    assert response.status_code == 503 and "queue is full" in response.json()["detail"]


# ------------------------------------------------------------------ uploads


@pytest.mark.parametrize("files, code, message", [
    ([("files", ("malware.exe", b"MZ...", "application/octet-stream"))], 422, "not allowed"),
    ([("files", (f"doc{i}.md", b"# Leave\n\nText.", "text/markdown")) for i in range(16)], 422, "Too many files"),
    ([("files", ("big.txt", b"x" * 2048, "text/plain"))], 413, "larger than"),
])
def test_bad_uploads_are_rejected_and_leave_nothing_behind(tmp_path, files, code, message):
    client = make_client(tmp_path, max_upload_bytes=1024)
    response = client.post("/api/builds", data={"brief": "An assistant for Northwind HR policies, please."},
                           files=files)
    assert response.status_code == code and message in response.json()["detail"]
    assert not [p for p in (tmp_path / "runs").iterdir() if p.is_dir()]


def test_filenames_are_sanitised(tmp_path):
    client = make_client(tmp_path)
    files = [("files", ("../../etc/leave policy (v2).md", (HR_DOCS / "leave_policy.md").read_bytes(), "text/markdown"))]
    run_id = client.post("/api/builds", data={"brief": "An assistant for Northwind HR policies, please."},
                         files=files).json()["run_id"]
    docs = [p.name for p in (tmp_path / "runs" / run_id / "docs").iterdir()]
    assert docs == ["leave_policy_v2.md"]
    wait_for(client, run_id, {"done", "failed", "stopped"})


def test_brief_and_settings_are_validated(tmp_path):
    client = make_client(tmp_path)
    assert client.post("/api/builds", data={"brief": "too short"}, files=hr_files()).status_code == 422
    assert client.post("/api/builds", data={"brief": "An assistant for Northwind HR policies, please.",
                                            "max_iters": "99"}, files=hr_files()).status_code == 422


# ------------------------------------------------------------------ runs + chat


def test_chat_with_a_finished_run(tmp_path):
    client = make_client(tmp_path)
    run_id = start_build(client)
    wait_for(client, run_id, {"done"})
    reply = client.post(f"/api/runs/{run_id}/chat", json={
        "message": "How many days of annual leave do full-time employees earn?",
        "history": [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}]}).json()
    for key in ("answer", "sources", "tool_calls", "confidence", "refused", "warnings", "retrieved"):
        assert key in reply
    assert client.post(f"/api/runs/{run_id}/chat", json={"message": ""}).status_code == 422
    assert client.post("/api/runs/nope/chat", json={"message": "hi"}).status_code == 404


def test_chat_is_rate_limited(tmp_path):
    client = make_client(tmp_path, chats_per_minute=1)
    run_id = start_build(client)
    wait_for(client, run_id, {"done"})
    assert client.post(f"/api/runs/{run_id}/chat", json={"message": "Annual leave?"}).status_code == 200
    assert client.post(f"/api/runs/{run_id}/chat", json={"message": "Sick leave?"}).status_code == 429


@pytest.mark.parametrize("path", ["/api/runs/..", "/api/runs/..%2F..%2Fetc", "/api/runs/x/files/..%2Fsecrets",
                                  "/api/runs/does-not-exist", "/api/builds/unknown"])
def test_unknown_or_unsafe_paths_are_404(tmp_path, path):
    assert make_client(tmp_path).get(path).status_code == 404


def test_api_key_never_appears_in_any_response(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGE_BACKEND", "openai")
    monkeypatch.setenv("FORGE_API_KEY", SECRET)
    seen_headers = []

    class FakeModels:
        status_code = 401

    def fake_get(url, headers=None, timeout=None):
        seen_headers.append(headers or {})
        return FakeModels()

    monkeypatch.setattr(app_module.requests, "get", fake_get)
    client = make_client(tmp_path)
    health = client.get("/api/health")
    assert health.json()["api_key_set"] is True and health.json()["llm_reachable"] is False
    assert "rejected" in health.json()["reason"]
    run_id = start_build(client)
    wait_for(client, run_id, {"done"})
    bodies = [health.text, client.get("/api/runs").text, client.get(f"/api/runs/{run_id}").text,
              client.get(f"/api/builds/{run_id}").text, client.get("/api/openapi.json").text,
              client.post(f"/api/runs/{run_id}/chat", json={"message": "Annual leave?"}).text]
    with client.stream("GET", f"/api/builds/{run_id}/events") as r:
        bodies.append("".join(r.iter_lines()))
    assert all(SECRET not in body for body in bodies)
    assert seen_headers and seen_headers[0]["Authorization"].endswith(SECRET)  # used, but only outbound


def test_health_reports_unreachable_ollama(tmp_path, monkeypatch):
    import requests
    monkeypatch.setenv("FORGE_BACKEND", "ollama")

    def refuse(*a, **k):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(app_module.requests, "get", refuse)
    info = make_client(tmp_path).get("/api/health").json()
    assert info["backend"] == "ollama" and info["llm_reachable"] is False and "ollama serve" in info["reason"]


def test_ui_route_explains_when_frontend_is_not_built(tmp_path):
    response = make_client(tmp_path).get("/runs/anything")
    assert response.status_code == 503 and "npm run build" in response.json()["detail"]


# ------------------------------------------------------------------ showcase runs


@pytest.mark.parametrize("name", sorted(ServerConfig().showcase))
def test_showcase_runs_load_and_answer_with_the_fake_llm(name):
    run = ROOT / "runs" / name
    if not (run / "agent.yaml").exists():
        pytest.skip(f"showcase run runs/{name} has not been generated yet")
    config = ServerConfig()
    client = TestClient(create_app(config, lambda role: LLM("fake", backend=SmartFake(), settings=get_settings())))
    detail = client.get(f"/api/runs/{name}").json()
    assert detail["summary"]["showcase"] is True and detail["report"]["final_total"]
    reply = client.post(f"/api/runs/{name}/chat", json={"message": "What does the documentation cover?"})
    assert reply.status_code == 200 and reply.json()["answer"]


def test_health_checks_each_role_and_names_the_failing_one(tmp_path, monkeypatch):
    import requests
    monkeypatch.setenv("FORGE_GEN_BACKEND", "ollama")
    monkeypatch.setenv("FORGE_JUDGE_BACKEND", "openai")
    monkeypatch.setenv("FORGE_JUDGE_API_KEY", SECRET)

    class Ok:
        status_code = 200

    def fake_get(url, headers=None, timeout=None):
        if "11434" in url:
            raise requests.ConnectionError("ollama down")
        return Ok()

    monkeypatch.setattr(app_module.requests, "get", fake_get)
    response = make_client(tmp_path).get("/api/health")
    info = response.json()
    assert (info["gen_backend"], info["judge_backend"]) == ("ollama", "openai")
    assert info["llm_reachable"] is False and "Agent (ollama)" in info["reason"] and "Judge (openai)" in info["reason"]
    assert SECRET not in response.text


def test_ui_and_json_are_gzipped_but_the_build_stream_is_not(tmp_path):
    ui = tmp_path / "ui"
    (ui / "assets").mkdir(parents=True)
    (ui / "index.html").write_text("<!doctype html>" + "<p>ForgeAI</p>" * 500, encoding="utf-8")
    (ui / "assets" / "app.js").write_text("console.log('forge');" * 500, encoding="utf-8")
    config = ServerConfig(runs_dir=tmp_path / "runs", frontend_dir=ui)
    client = TestClient(create_app(config, lambda role: LLM(f"fake-{role}", backend=SmartFake(), settings=get_settings())))
    for path in ("/", "/app", "/assets/app.js"):
        response = client.get(path, headers={"Accept-Encoding": "gzip"})
        assert response.status_code == 200 and response.headers.get("content-encoding") == "gzip", path

    run_id = start_build(client)
    wait_for(client, run_id, {"done"})
    with client.stream("GET", f"/api/builds/{run_id}/events", headers={"Accept-Encoding": "gzip"}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        assert "content-encoding" not in r.headers  # progress must arrive event by event, not buffered


# ------------------------------------------------------------------ stop and delete


class SlowFake(SmartFake):
    """Takes a moment per call, so a test can act while a build is running."""

    def __call__(self, prompt: str, temperature: float, model: str) -> str:
        time.sleep(0.05)
        return super().__call__(prompt, temperature, model)


def test_a_running_build_stops_cleanly_and_keeps_its_report(tmp_path):
    client = make_client(tmp_path, SlowFake)
    run_id = start_build(client)
    wait_for(client, run_id, {"running"})
    assert client.post(f"/api/builds/{run_id}/stop").status_code == 200
    snap = wait_for(client, run_id, {"stopped"})
    assert STOPPED_BY_PERSON in snap["error"]
    assert (tmp_path / "runs" / run_id / "report.md").exists()
    assert next(r for r in client.get("/api/runs").json() if r["id"] == run_id)["status"] == "stopped"
    assert client.post(f"/api/builds/{run_id}/stop").status_code == 409  # already ended


def test_a_queued_build_is_dropped_and_its_uploads_removed(tmp_path):
    client = make_client(tmp_path, SlowFake)
    first, second = start_build(client), start_build(client)
    assert client.get(f"/api/builds/{second}").json()["status"] == "queued"
    assert client.post(f"/api/builds/{second}/stop").json()["status"] == "stopped"
    assert not (tmp_path / "runs" / second).exists()
    assert client.get("/api/health").json()["queue_waiting"] == 0
    client.post(f"/api/builds/{first}/stop")
    wait_for(client, first, {"stopped"})
    assert client.get(f"/api/builds/{second}").json()["status"] == "stopped"  # the worker skipped it


def test_a_build_paused_at_the_checkpoint_can_be_stopped(tmp_path):
    client = make_client(tmp_path, AskingFake)
    run_id = start_build(client, auto=False)
    wait_for(client, run_id, {"awaiting_answers"})
    assert client.post(f"/api/builds/{run_id}/stop").json()["status"] == "stopped"
    assert client.post(f"/api/builds/{run_id}/answers", json={"answers": ["staff"]}).status_code == 409


def test_finished_runs_can_be_deleted_but_live_and_showcase_runs_cannot(tmp_path):
    client = make_client(tmp_path, SlowFake)
    run_id = start_build(client)
    wait_for(client, run_id, {"running"})
    assert client.delete(f"/api/runs/{run_id}").status_code == 409
    client.post(f"/api/builds/{run_id}/stop")
    wait_for(client, run_id, {"stopped"})
    assert client.delete(f"/api/runs/{run_id}").status_code == 204
    assert not (tmp_path / "runs" / run_id).exists()
    assert client.get(f"/api/runs/{run_id}").status_code == 404
    assert client.delete(f"/api/runs/{run_id}").status_code == 404
    (tmp_path / "runs" / "hr_build").mkdir()
    assert client.delete("/api/runs/hr_build").status_code == 403
    assert client.delete("/api/runs/..").status_code in (404, 405)  # never reaches a folder
    assert client.delete("/api/runs/bad.name").status_code == 404
