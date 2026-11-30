"""Build jobs: one worker thread runs one build at a time; others wait in a bounded queue.

Auto mode runs `forgeai.pipeline.build` straight through. Interactive mode pauses twice for a
human: after the clarifying questions are proposed, and after the requirements are drafted. A
paused job leaves the worker (so the queue keeps moving) and is re-queued when the person answers.
The interactive intake uses the pipeline's own public steps, then writes requirements.json with
approved=true; build() then skips intake because that artifact exists. Pipeline behaviour is unchanged.
"""

from __future__ import annotations

import json
import queue
import secrets
import shutil
import threading
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from forgeai.config import get_settings
from forgeai.groundability import apply_groundability, build_scope
from forgeai.intake import NoDocumentsError, draft_requirements, format_previews, propose_questions
from forgeai.llm import LLM, Budget, BudgetExceeded, add_wait_listener, llm_for, remove_wait_listener
from forgeai.loader import load_folder
from forgeai.pipeline import build
from forgeai.retrieval import Index
from forgeai.schemas import QA, ClarifyingQuestion, Requirements, clean_str_list

from .settings import STOPPED_BY_PERSON, ServerConfig

LLMFactory = Callable[[str], LLM]  # role "gen" or "judge" -> a fresh client
TERMINAL = {"done", "failed", "stopped", "expired"}
STAGES = ["intake", "generate", "evals", "calibrate", "baseline", "optimize", "holdout", "report"]


def default_llm_factory(role: str) -> LLM:
    settings = get_settings()
    return llm_for("gen" if role == "gen" else "judge", get_settings())


def new_run_id() -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


class JobError(ValueError):
    """A request that doesn't fit the job's current state; safe to show."""


@dataclass
class Job:
    id: str
    run_dir: Path
    docs_dir: Path
    brief: str
    auto: bool
    max_iters: int
    max_llm_calls: int | None
    status: str = "queued"
    phase: str = "build"                      # what the worker does next
    created: float = field(default_factory=time.time)
    started: float | None = None
    finished: float | None = None
    paused_at: float | None = None
    error: str | None = None
    exit_code: int | None = None
    questions: list[ClarifyingQuestion] = field(default_factory=list)
    answers: list[str] = field(default_factory=list)
    requirements: Requirements | None = None
    intake_warnings: list[str] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    gen: LLM | None = None
    judge: LLM | None = None
    budget: Budget | None = None              # the running phase's; closing it stops the build
    stop_requested: bool = False
    _chunks: list = field(default_factory=list, repr=False)
    _previews: str = ""
    cond: threading.Condition = field(default_factory=threading.Condition, repr=False)

    # ---------------------------------------------------------------- events

    def emit(self, type_: str, **data: Any) -> None:
        with self.cond:
            self.events.append({"id": len(self.events), "type": type_, "ts": round(time.time(), 3), **data})
            self.cond.notify_all()

    def on_pipeline_event(self, event: dict[str, Any]) -> None:
        event = dict(event)
        self.emit(event.pop("type"), **event)

    def llm_calls(self) -> int:
        return (self.gen.calls if self.gen else 0) + (self.judge.calls if self.judge else 0)

    def elapsed(self) -> float:
        if not self.started:
            return 0.0
        return round((self.finished or time.time()) - self.started, 1)

    def set_status(self, status: str) -> None:
        self.status = status
        self.emit("status", status=status)

    def snapshot(self) -> dict[str, Any]:
        stages: dict[str, dict[str, Any]] = {s: {"status": "pending"} for s in STAGES}
        for e in self.events:
            if e["type"] == "stage_start" and e.get("stage") in stages:
                stages[e["stage"]] = {"status": "running", "started": e["ts"]}
            elif e["type"] == "stage_finish" and e.get("stage") in stages:
                previous = stages[e["stage"]]["status"]
                if str(e.get("status", "")).startswith("skipped") and previous.startswith("done"):
                    continue  # interactive intake finished at the checkpoint; build() then skips it
                stages[e["stage"]] = {"status": e.get("status", "done"), "seconds": e.get("seconds"),
                                      "llm_calls": e.get("llm_calls")}
        return {
            "id": self.id, "status": self.status, "auto": self.auto, "brief": self.brief,
            "max_iters": self.max_iters, "max_llm_calls": self.max_llm_calls,
            "created": self.created, "elapsed": self.elapsed(), "llm_calls": self.llm_calls(),
            "error": self.error, "exit_code": self.exit_code, "stages": stages,
            "questions": [q.model_dump() for q in self.questions] if self.status == "awaiting_answers" else [],
            "requirements": self.requirements.model_dump() if self.requirements else None,
            "intake_warnings": self.intake_warnings,
            "has_run": self.run_dir.is_dir(),  # false once a queued build is dropped (its folder is removed)
        }


class JobManager:
    def __init__(self, config: ServerConfig, llm_factory: LLMFactory = default_llm_factory) -> None:
        self.config = config
        self.llm_factory = llm_factory
        self.jobs: dict[str, Job] = {}
        self._queue: "queue.Queue[Job]" = queue.Queue()
        self._lock = threading.Lock()
        self._current: Job | None = None
        self._worker = threading.Thread(target=self._loop, name="forgeai-build-worker", daemon=True)
        self._worker.start()

    # ---------------------------------------------------------------- public

    def waiting(self) -> int:
        return sum(j.status == "queued" for j in list(self.jobs.values()))  # stopped jobs may still sit in the queue

    def submit(self, job: Job) -> Job:
        with self._lock:
            if self.waiting() >= self.config.max_queue:
                raise JobError(f"The build queue is full ({self.config.max_queue} waiting). Try again later.")
            job.phase = "build" if job.auto else "intake_questions"
            self.jobs[job.id] = job
            self._enqueue(job)
        return job

    def get(self, job_id: str) -> Job | None:
        job = self.jobs.get(job_id)
        if job and job.status.startswith("awaiting") and job.paused_at and \
                time.time() - job.paused_at > self.config.checkpoint_timeout_s:
            job.error = "The human checkpoint was not answered in time; start a new build."
            job.finished = time.time()
            job.set_status("expired")
        return job

    def answer(self, job: Job, answers: list[str]) -> None:
        if job.status != "awaiting_answers":
            raise JobError(f"This build is not waiting for answers (status: {job.status}).")
        job.answers = [str(a or "").strip()[:1000] for a in answers][: len(job.questions)]
        job.answers += [""] * (len(job.questions) - len(job.answers))  # unanswered: the model picks a default
        job.emit("answers_received", count=len(job.questions))
        job.phase = "intake_draft"
        self._enqueue(job)

    def edit_requirements(self, job: Job, must_answer: list[str], must_refuse: list[str]) -> Requirements:
        if job.status != "awaiting_approval" or job.requirements is None:
            raise JobError(f"This build has no requirements to edit (status: {job.status}).")
        answer = clean_str_list([t[:120] for t in must_answer])[:15]
        refuse = clean_str_list([t[:160] for t in must_refuse])[:20]
        if not answer:
            raise JobError("Keep at least one must-answer topic.")
        job.requirements = job.requirements.model_copy(update={
            "must_answer_topics": answer, "must_refuse_topics": refuse, "scope": build_scope(answer)})
        job.emit("requirements_edited", must_answer=len(answer), must_refuse=len(refuse))
        return job.requirements

    def approve(self, job: Job) -> None:
        if job.status != "awaiting_approval" or job.requirements is None:
            raise JobError(f"This build is not waiting for approval (status: {job.status}).")
        reqs = job.requirements.model_copy(update={"approved": True})
        job.run_dir.mkdir(parents=True, exist_ok=True)
        (job.run_dir / "requirements.json").write_text(reqs.model_dump_json(indent=2), encoding="utf-8")
        (job.run_dir / "intake_warnings.json").write_text(json.dumps(job.intake_warnings, indent=2), encoding="utf-8")
        job.requirements = reqs
        job.emit("stage_finish", stage="intake", status="done (approved by a human)", seconds=None,
                 llm_calls=job.llm_calls())
        job.phase = "build"
        self._enqueue(job)

    def stop(self, job: Job) -> None:
        """Take a waiting build off the queue, or end a running one at its next model call."""
        with self._lock:
            if job.status in TERMINAL:
                raise JobError(f"This build has already ended (status: {job.status}).")
            job.stop_requested = True
            if job.status == "queued" or job.status.startswith("awaiting"):
                job.error = f"Build {STOPPED_BY_PERSON} before it finished."
                job.finished = time.time()
                job.emit("error", message=job.error)
                job.set_status("stopped")
                if job.started is None:  # never ran: only the uploads are on disk
                    shutil.rmtree(job.run_dir, ignore_errors=True)
            else:
                if job.budget:
                    job.budget.stop(STOPPED_BY_PERSON)
                job.emit("message", text="Stopping after the current model call...")

    # ---------------------------------------------------------------- worker

    def _enqueue(self, job: Job) -> None:
        job.paused_at = None
        job.set_status("queued")
        self._queue.put(job)

    def _loop(self) -> None:
        while True:
            job = self._queue.get()
            if job.status != "queued":  # stopped while it waited
                continue
            self._current = job
            try:
                self._run_phase(job)
            except BudgetExceeded as exc:  # a person stopped the interactive intake
                job.error = str(exc)
                job.emit("error", message=job.error)
                job.finished = time.time()
                job.set_status("stopped")
            except Exception as exc:  # never let one build kill the worker
                job.error = f"{type(exc).__name__}: {exc}"
                job.emit("error", message=job.error, trace=traceback.format_exc(limit=4))
                job.finished = time.time()
                job.set_status("failed")
            finally:
                self._current = None

    def _run_phase(self, job: Job) -> None:
        job.started = job.started or time.time()
        job.gen = job.gen or self.llm_factory("gen")
        job.judge = job.judge or self.llm_factory("judge")
        job.budget = Budget(job.max_llm_calls if job.phase == "build" else None)
        job.gen.budget = job.judge.budget = job.budget
        if job.stop_requested:
            job.budget.stop(STOPPED_BY_PERSON)
        worker = threading.current_thread()

        def on_wait(kind: str, seconds: float, detail: str) -> None:
            if threading.current_thread() is worker:  # chat requests share models; only report ours
                job.emit("wait", kind=kind, seconds=round(seconds, 1), detail=detail)

        add_wait_listener(on_wait)
        try:
            {"intake_questions": self._phase_questions, "intake_draft": self._phase_draft,
             "build": self._phase_build}[job.phase](job)
        finally:
            remove_wait_listener(on_wait)

    def _pause(self, job: Job, status: str) -> None:
        if job.stop_requested:
            raise BudgetExceeded(STOPPED_BY_PERSON)
        job.paused_at = time.time()
        job.set_status(status)

    def _phase_questions(self, job: Job) -> None:
        job.set_status("intake")
        job.emit("stage_start", stage="intake")
        docs, chunks, warnings = load_folder(job.docs_dir)
        if not chunks:
            raise NoDocumentsError("None of the uploaded documents could be read. " + " ".join(warnings))
        job._chunks, job._previews, job.intake_warnings = chunks, format_previews(docs), warnings
        for w in warnings:
            job.emit("warning", message=w)
        job.questions = propose_questions(job.brief, job._previews, job.gen, job.intake_warnings)
        if not job.questions:  # nothing to ask: go straight to drafting
            job.answers = []
            job.emit("message", text="No clarifying questions needed.")
            self._phase_draft(job)
            return
        job.emit("questions", count=len(job.questions))
        self._pause(job, "awaiting_answers")

    def _phase_draft(self, job: Job) -> None:
        job.set_status("drafting")
        clarifications = [QA(question=q.question, answer=a) for q, a in zip(job.questions, job.answers)]
        reqs = draft_requirements(job.brief, job._previews, clarifications, job.gen, job.intake_warnings)
        reqs, guard_warnings = apply_groundability(reqs, Index(job._chunks), job.gen, get_settings())
        job.intake_warnings += guard_warnings
        job.requirements = reqs
        for w in guard_warnings:
            job.emit("warning", message=w)
        job.emit("requirements", must_answer=len(reqs.must_answer_topics), must_refuse=len(reqs.must_refuse_topics))
        self._pause(job, "awaiting_approval")

    def _phase_build(self, job: Job) -> None:
        job.set_status("running")
        _, code = build(job.brief, job.docs_dir, job.run_dir, max_iters=job.max_iters,
                        max_llm_calls=job.max_llm_calls, gen_llm=job.gen, judge_llm=job.judge,
                        progress=lambda text: job.emit("message", text=text), on_event=job.on_pipeline_event,
                        budget=job.budget)
        job.exit_code = code
        job.finished = time.time()
        log = _read_json(job.run_dir / "build_log.json") or {}
        report = _read_json(job.run_dir / "report.json")  # before the final status: after it, the run may be deleted
        if code == 0:
            job.set_status("done")
        else:
            job.error = log.get("stopped") or "the build stopped early"
            job.emit("error", message=job.error)
            job.set_status("stopped" if code == 2 else "failed")
        job.emit("finished", exit_code=code, report=report)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except (OSError, ValueError):
        return None
