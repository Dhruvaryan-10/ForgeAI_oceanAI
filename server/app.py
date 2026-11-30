"""FastAPI app: the ForgeAI API under /api, and the built React UI everywhere else.

    uvicorn server.app:app --port 8000          (dev; the Vite dev server proxies /api here)
    uvicorn server.app:app --host 0.0.0.0 --port 7860   (Docker / Hugging Face Spaces)

Keys come only from the environment (or a Space's secrets, which arrive as env vars) and are
never included in any response.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import requests
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from forgeai.config import get_settings, role_settings
from forgeai.llm import LLMError
from forgeai.runner import Agent

from .jobs import TERMINAL, Job, JobError, JobManager, LLMFactory, default_llm_factory, new_run_id
from .runs import DOWNLOADS, agent_file, list_runs, run_detail, run_path
from .safety import RateLimiter, UploadError, save_uploads
from .settings import ServerConfig


# ------------------------------------------------------------------ request bodies


class AnswersIn(BaseModel):
    answers: list[str] = Field(default_factory=list, max_length=10)


class RequirementsIn(BaseModel):
    must_answer_topics: list[str] = Field(max_length=30)
    must_refuse_topics: list[str] = Field(default_factory=list, max_length=30)


class ChatTurn(BaseModel):
    role: str
    content: str = Field(max_length=4000)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)


# ------------------------------------------------------------------ health


class _Health:
    """Cached LLM reachability probe: never sends or returns the key in anything shown."""

    def __init__(self) -> None:
        self._cache: tuple[float, dict[str, Any]] | None = None
        self._lock = threading.Lock()

    @staticmethod
    def _probe(s) -> tuple[bool, str]:
        """Is this role's endpoint reachable? The key is sent only to its own endpoint."""
        try:
            if s.backend == "ollama":
                r = requests.get(f"{s.ollama_url}/api/tags", timeout=3)
                return (True, "Ollama is running") if r.status_code == 200 else \
                    (False, "Ollama is running but did not list models")
            headers = {"Authorization": f"Bearer {s.api_key}"} if s.api_key else {}
            r = requests.get(f"{s.base_url}/models", headers=headers, timeout=4)
            return r.status_code == 200, {200: "LLM endpoint reachable",
                                          401: "the API key was rejected (set FORGE_API_KEY)",
                                          403: "the API key is not allowed to list models"}.get(
                r.status_code, f"LLM endpoint answered HTTP {r.status_code}")
        except requests.RequestException as exc:
            if s.backend == "ollama":
                return False, f"Ollama is not reachable at {s.ollama_url}; start it with `ollama serve`"
            return False, f"LLM endpoint unreachable ({type(exc).__name__})"

    def check(self) -> dict[str, Any]:
        with self._lock:
            if self._cache and time.monotonic() - self._cache[0] < 30:
                return self._cache[1]
            s = get_settings()
            gen, judge = role_settings(s, "gen"), role_settings(s, "judge")
            info: dict[str, Any] = {"status": "ok", "backend": gen.backend, "gen_model": s.gen_model,
                                    "judge_model": s.judge_model, "gen_backend": gen.backend,
                                    "judge_backend": judge.backend,
                                    "api_key_set": any(r.backend == "openai" and bool(r.api_key) for r in (gen, judge))}
            probes = {"gen": self._probe(gen)}
            probes["judge"] = probes["gen"] if (judge.backend, judge.base_url, judge.ollama_url) == \
                (gen.backend, gen.base_url, gen.ollama_url) else self._probe(judge)
            reachable = all(ok for ok, _ in probes.values())
            reasons = {role: why for role, (ok, why) in probes.items()}
            reason = reasons["gen"] if reasons["gen"] == reasons["judge"] else \
                f"Agent ({gen.backend}): {reasons['gen']}. Judge ({judge.backend}): {reasons['judge']}."
            info.update(llm_reachable=reachable, reason=reason)
            self._cache = (time.monotonic(), info)
            return info


# ------------------------------------------------------------------ app factory


def create_app(config: ServerConfig | None = None, llm_factory: LLMFactory = default_llm_factory) -> FastAPI:
    config = config or ServerConfig()
    config.runs_dir.mkdir(parents=True, exist_ok=True)
    manager = JobManager(config, llm_factory)
    build_limit = RateLimiter(config.builds_per_hour, 3600)
    chat_limit = RateLimiter(config.chats_per_minute, 60)
    health = _Health()
    agents: dict[tuple[str, float], Agent] = {}
    agents_lock = threading.Lock()

    app = FastAPI(title="ForgeAI", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.manager, app.state.config = manager, config
    # Compress the UI bundle and JSON; Starlette leaves text/event-stream (build progress) unbuffered.
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    if config.dev_cors:  # only for running Vite on another port without its proxy
        app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                           allow_methods=["*"], allow_headers=["*"])

    def client(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    def job_or_404(job_id: str) -> Job:
        job = manager.get(job_id)
        if not job:
            raise HTTPException(404, "No build with that id.")
        return job

    def live_statuses() -> dict[str, str]:
        return {j.id: j.status for j in manager.jobs.values() if j.status not in TERMINAL}

    @app.exception_handler(JobError)
    async def _job_error(_: Request, exc: JobError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    # ---------------------------------------------------------------- health

    @app.get("/api/health")
    def get_health() -> dict[str, Any]:
        info = dict(health.check())
        info.update(queue_waiting=manager.waiting(), running=bool(manager._current),
                    limits={"max_upload_mb": config.max_upload_bytes // (1024 * 1024), "max_files": config.max_files,
                            "default_max_llm_calls": config.default_max_llm_calls,
                            "default_max_iters": config.default_max_iters})
        return info

    # ---------------------------------------------------------------- builds

    @app.post("/api/builds", status_code=201)
    def create_build(request: Request, brief: str = Form(...), auto: bool = Form(True),
                     max_iters: int = Form(3), max_llm_calls: int | None = Form(None),
                     files: list[UploadFile] = File(...)) -> dict[str, Any]:
        brief = brief.strip()
        if not 20 <= len(brief) <= 4000:
            raise HTTPException(422, "Describe the agent in 20 to 4000 characters.")
        if not 0 <= max_iters <= 6:
            raise HTTPException(422, "max_iters must be between 0 and 6.")
        if max_llm_calls is not None and not 20 <= max_llm_calls <= 2000:
            raise HTTPException(422, "max_llm_calls must be between 20 and 2000.")
        if not build_limit.allow(client(request)):
            raise HTTPException(429, "Too many builds from this address; try again later.")
        if manager.waiting() >= config.max_queue:
            raise HTTPException(503, f"The build queue is full ({config.max_queue} waiting). Try again later.")
        run_id = new_run_id()
        run_dir = config.runs_dir / run_id
        try:
            save_uploads(((f.filename or "", f.file) for f in files), run_dir / "docs", config)
        except UploadError as exc:
            shutil.rmtree(run_dir, ignore_errors=True)
            raise HTTPException(413 if "larger" in str(exc) else 422, str(exc))
        job = Job(id=run_id, run_dir=run_dir, docs_dir=run_dir / "docs", brief=brief, auto=auto,
                  max_iters=max_iters, max_llm_calls=max_llm_calls or config.default_max_llm_calls)
        try:
            manager.submit(job)
        except JobError as exc:
            raise HTTPException(503, str(exc))
        return {"run_id": run_id, "status": job.status, "queue_position": manager.waiting()}

    @app.get("/api/builds/{job_id}")
    def get_build(job_id: str) -> dict[str, Any]:
        return job_or_404(job_id).snapshot()

    @app.get("/api/builds/{job_id}/events")
    async def build_events(job_id: str, request: Request) -> StreamingResponse:
        job = job_or_404(job_id)
        last_seen = request.headers.get("last-event-id", "")
        start = int(last_seen) + 1 if last_seen.isdigit() else 0  # resume after a reconnect

        async def stream():
            index, last_tick = start, 0.0
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    return
                while index < len(job.events):
                    event = job.events[index]
                    yield f"id: {event['id']}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"
                    index += 1
                now = time.monotonic()
                if now - last_tick >= 1.0:  # live counters, not stored
                    last_tick = now
                    tick = {"status": job.status, "llm_calls": job.llm_calls(), "elapsed": job.elapsed(),
                            "queue_waiting": manager.waiting()}
                    yield f"event: tick\ndata: {json.dumps(tick)}\n\n"
                if job.status in TERMINAL and index >= len(job.events):
                    final = {"status": job.status, "llm_calls": job.llm_calls(), "elapsed": job.elapsed(),
                             "queue_waiting": manager.waiting()}
                    yield f"event: tick\ndata: {json.dumps(final)}\n\n"  # counters end on their true values
                    yield "event: end\ndata: {}\n\n"
                    return
                await asyncio.sleep(0.25)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/builds/{job_id}/questions")
    def get_questions(job_id: str) -> dict[str, Any]:
        job = job_or_404(job_id)
        return {"status": job.status, "questions": [q.model_dump() for q in job.questions]}

    @app.post("/api/builds/{job_id}/answers")
    def post_answers(job_id: str, body: AnswersIn) -> dict[str, Any]:
        job = job_or_404(job_id)
        manager.answer(job, body.answers)
        return {"status": job.status}

    @app.get("/api/builds/{job_id}/requirements")
    def get_requirements(job_id: str) -> dict[str, Any]:
        job = job_or_404(job_id)
        return {"status": job.status, "requirements": job.requirements.model_dump() if job.requirements else None,
                "warnings": job.intake_warnings}

    @app.put("/api/builds/{job_id}/requirements")
    def put_requirements(job_id: str, body: RequirementsIn) -> dict[str, Any]:
        job = job_or_404(job_id)
        reqs = manager.edit_requirements(job, body.must_answer_topics, body.must_refuse_topics)
        return {"status": job.status, "requirements": reqs.model_dump()}

    @app.post("/api/builds/{job_id}/stop")
    def post_stop(job_id: str) -> dict[str, Any]:
        job = job_or_404(job_id)
        manager.stop(job)
        return {"status": job.status}

    @app.post("/api/builds/{job_id}/approve")
    def post_approve(job_id: str) -> dict[str, Any]:
        job = job_or_404(job_id)
        manager.approve(job)
        return {"status": job.status}

    # ---------------------------------------------------------------- runs

    @app.get("/api/runs")
    def get_runs() -> list[dict[str, Any]]:
        return list_runs(config, live_statuses())

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        run = run_path(config, run_id)
        if not run:
            raise HTTPException(404, "No run with that id.")
        return run_detail(config, run, live_statuses().get(run_id))

    @app.delete("/api/runs/{run_id}", status_code=204)
    def delete_run(run_id: str) -> None:
        run = run_path(config, run_id)
        if not run:
            raise HTTPException(404, "No run with that id.")
        if run_id in config.showcase:
            raise HTTPException(403, "The showcase runs can't be deleted.")
        if run_id in live_statuses():
            raise HTTPException(409, "This build is still in progress; stop it first.")
        try:
            shutil.rmtree(run)
        except OSError:  # Windows: a file is still open (a download, or an editor)
            raise HTTPException(409, "Some of this run's files are in use; try again in a moment.")
        manager.jobs.pop(run_id, None)
        with agents_lock:
            for key in [k for k in agents if k[0] == run_id]:
                del agents[key]

    @app.get("/api/runs/{run_id}/files/{name}")
    def get_file(run_id: str, name: str) -> FileResponse:
        run = run_path(config, run_id)
        if not run or name not in DOWNLOADS or not (run / name).is_file():
            raise HTTPException(404, "File not found.")
        return FileResponse(run / name, media_type=DOWNLOADS[name], filename=f"{run_id}-{name}")

    @app.post("/api/runs/{run_id}/chat")
    def chat(run_id: str, body: ChatIn, request: Request) -> dict[str, Any]:
        run = run_path(config, run_id)
        path = agent_file(run) if run else None
        if not path:
            raise HTTPException(404, "This run has no agent to chat with yet.")
        if not chat_limit.allow(client(request)):
            raise HTTPException(429, "Too many messages; wait a minute and try again.")
        key = (run_id, path.stat().st_mtime)
        with agents_lock:
            agent = agents.get(key)
            if agent is None:
                try:
                    agent = Agent.load(path, llm=llm_factory("gen"))
                except (ValueError, OSError) as exc:
                    raise HTTPException(422, f"The agent could not be loaded: {exc}")
                agents[key] = agent
        pairs, pending = [], None
        for turn in body.history:  # [{"role": "user"}, {"role": "assistant"}, ...] -> (q, a) pairs
            if turn.role == "user":
                pending = turn.content
            elif turn.role == "assistant" and pending is not None:
                pairs.append((pending, turn.content))
                pending = None
        try:
            reply = agent.ask(body.message, pairs)
        except LLMError as exc:
            raise HTTPException(502, f"The language model did not answer: {str(exc)[:200]}")
        return {**reply.model_dump(), "agent": agent.definition.name, "version": agent.definition.version}

    # ---------------------------------------------------------------- the built UI

    dist = config.frontend_dir
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path == "api" or path.startswith("api/"):  # "/api/runs/.." normalises to "/api"
            raise HTTPException(404, "Unknown API route.")
        index = dist / "index.html"
        if not index.exists():
            return JSONResponse({"detail": "The UI is not built. Run `npm run build` in frontend/, "
                                           "or use the Vite dev server on :5173."}, status_code=503)
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(dist.resolve()):
            return FileResponse(candidate)
        return FileResponse(index)

    return app


app = create_app()
