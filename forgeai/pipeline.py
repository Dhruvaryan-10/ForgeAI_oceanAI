"""The full unattended build: intake -> generate -> evals -> calibrate -> baseline -> optimize
-> hold-out -> report.

* Resumable: a stage whose artifact already exists is skipped (and its artifact loaded)
  unless `fresh=True`.
* Budget: one call budget is shared by the generator/agent and judge models. When it runs
  out, the build stops gracefully and the report is still written from what exists.
* Never crashes silently: a failing stage is recorded in build_log.json and the report.
"""

from __future__ import annotations

import json
import time
import traceback
from pathlib import Path
from typing import Callable

from .agent_def import AgentDefinition
from .config import Settings, get_settings
from .evals import EvalSet, generate_evals, split_train_holdout
from .generator import generate_agent
from .intake import AnswerFn, run_intake, unattended_answers
from .judge import EvalRun, calibrate, run_evals
from .llm import LLM, Budget, BudgetExceeded, llm_for
from .loader import load_folder
from .optimizer import optimize
from .report import write_report
from .schemas import Requirements

ARTIFACT_PATTERNS = ["requirements.json", "intake_warnings.json", "agent_v*.yaml", "agent.yaml", "evals.json",
                     "calibration.json", "eval_*.json", "optimization.json", "build_log.json",
                     "report.md", "report.json"]


class _Log:
    """build_log.json, rewritten after every stage so a stopped run still has one."""

    def __init__(self, path: Path, gen: LLM, judge: LLM, budget: Budget) -> None:
        self.path, self.gen, self.judge, self.budget = path, gen, judge, budget
        self.started = time.monotonic()
        # The judge's starting model is kept separately: a quota fallback can replace it mid-run.
        self.data: dict = {"stages": [], "stopped": None, "judge_model_initial": judge.model,
                           "judge_backend_initial": getattr(judge, "backend_name", "")}

    def calls(self) -> int:
        return self.gen.calls + self.judge.calls

    def stage(self, name: str, status: str, seconds: float, calls: int, note: str = "") -> None:
        self.data["stages"].append({"name": name, "status": status, "seconds": round(seconds, 1),
                                    "llm_calls": calls, "note": note})
        event = getattr(self.judge, "fallback_event", None)
        if event and "judge_fallback" not in self.data:
            self.data["judge_fallback"] = {**event, "noticed_after_stage": name}
        self.write()

    def write(self) -> None:
        # Exact models actually in use, re-read on every write (a fallback changes the judge).
        self.data.update(gen_model=self.gen.model, gen_backend=getattr(self.gen, "backend_name", ""),
                         judge_model=self.judge.model, judge_backend=getattr(self.judge, "backend_name", ""))
        self.data.update(gen_calls=self.gen.calls, gen_tokens=self.gen.approx_tokens,
                         judge_calls=self.judge.calls, judge_tokens=self.judge.approx_tokens,
                         wall_seconds=round(time.monotonic() - self.started, 1),
                         budget=(f"{self.budget.used} of {self.budget.max_calls} calls used"
                                 if self.budget.max_calls else None))
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")


def _clear_artifacts(out: Path) -> None:
    for pattern in ARTIFACT_PATTERNS:
        for path in out.glob(pattern):
            path.unlink()


def build(brief: str, docs: str | Path, out: str | Path, *, max_iters: int = 3, max_llm_calls: int | None = None,
          fresh: bool = False, n_evals: int = 24, answer_fn: AnswerFn = unattended_answers,
          gen_llm: LLM | None = None, judge_llm: LLM | None = None, settings: Settings | None = None,
          progress: Callable[[str], None] = print,
          on_event: Callable[[dict], None] | None = None, budget: Budget | None = None) -> tuple[Path, int]:
    """Run every stage. Returns (report path, exit code: 0 complete, 1 a stage failed, 2 budget stop).

    `on_event`, if given, receives structured stage events for live views, e.g.
    {"type": "stage_start", "stage": "evals"} and
    {"type": "stage_finish", "stage": "evals", "status": "done", "seconds": 12.3, "llm_calls": 9}.
    """
    def emit(event: dict) -> None:
        if on_event:
            try:
                on_event(event)
            except Exception:  # an observer must never break a build
                pass
    settings = settings or get_settings()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if fresh:
        _clear_artifacts(out)
    budget = budget or Budget(max_llm_calls)
    gen = gen_llm or llm_for("gen", settings)
    judge = judge_llm or llm_for("judge", settings)
    gen.budget = judge.budget = budget
    if gen.model == judge.model:
        progress("warning: judge model equals generator model; self-preference bias is not reduced")
    log = _Log(out / "build_log.json", gen, judge, budget)
    state: dict = {}

    def path(name: str) -> Path:
        return out / name

    # ---------------------------------------------------------------- stage bodies

    def stage_intake() -> None:
        reqs, warnings = run_intake(brief, docs, gen, answer_fn, settings)
        path("requirements.json").write_text(reqs.model_dump_json(indent=2), encoding="utf-8")
        path("intake_warnings.json").write_text(json.dumps(warnings, indent=2), encoding="utf-8")
        if reqs.groundability and reqs.groundability.blocking:
            progress("warning: groundability guard says BLOCKING; continuing because the run is unattended")

    def stage_generate() -> None:
        generate_agent(state["reqs"], docs, gen, settings).save(path("agent_v1.yaml"))

    def stage_evals() -> None:
        d = state["baseline"]
        _, chunks, _ = load_folder(d.docs.folder, chunk_size=d.docs.chunk_size, overlap=d.docs.overlap,
                                   heading_split=d.docs.heading_split)
        # Written by the judge model: stronger, and its own token budget runs in parallel.
        generate_evals(state["reqs"], d, chunks, judge, n=n_evals, settings=settings).save(path("evals.json"))

    def stage_calibrate() -> None:
        path("calibration.json").write_text(calibrate(judge, settings=settings).model_dump_json(indent=2),
                                            encoding="utf-8")

    def stage_baseline() -> None:
        for split in ("train", "holdout"):
            run = run_evals(state["baseline"], state[split], gen, judge, split=split, settings=settings,
                            progress=progress)
            path(f"eval_baseline_{split}.json").write_text(run.model_dump_json(indent=2), encoding="utf-8")

    def stage_optimize() -> None:
        baseline_run = EvalRun.model_validate_json(path("eval_baseline_train.json").read_text(encoding="utf-8"))
        final, _, final_run = optimize(state["baseline"], state["train"], gen, max_iters=max_iters, judge_llm=judge,
                                       run_dir=out, baseline_run=baseline_run, progress=progress)
        final.save(path("agent.yaml"))
        path("eval_final_train.json").write_text(final_run.model_dump_json(indent=2), encoding="utf-8")

    def stage_holdout() -> None:
        final = AgentDefinition.load(path("agent.yaml"))
        if final.version == state["baseline"].version:
            # Nothing changed: reuse the baseline hold-out run instead of spending calls on an identical config.
            path("eval_final_holdout.json").write_text(path("eval_baseline_holdout.json").read_text(encoding="utf-8"),
                                                       encoding="utf-8")
            return
        run = run_evals(final, state["holdout"], gen, judge, split="holdout", settings=settings, progress=progress)
        path("eval_final_holdout.json").write_text(run.model_dump_json(indent=2), encoding="utf-8")

    # ---------------------------------------------------------------- loaders between stages

    def load_reqs() -> None:
        state["reqs"] = Requirements.model_validate_json(path("requirements.json").read_text(encoding="utf-8"))

    def load_baseline() -> None:
        state["baseline"] = AgentDefinition.load(path("agent_v1.yaml"))

    def load_evals() -> None:
        es = EvalSet.load(path("evals.json"))
        state["train"], state["holdout"] = split_train_holdout(es.cases, settings.seed)

    stages = [
        ("intake", ["requirements.json"], stage_intake, load_reqs),
        ("generate", ["agent_v1.yaml"], stage_generate, load_baseline),
        ("evals", ["evals.json"], stage_evals, load_evals),
        ("calibrate", ["calibration.json"], stage_calibrate, None),
        ("baseline", ["eval_baseline_train.json", "eval_baseline_holdout.json"], stage_baseline, None),
        ("optimize", ["agent.yaml", "eval_final_train.json", "optimization.json"], stage_optimize, None),
        ("holdout", ["eval_final_holdout.json"], stage_holdout, None),
    ]

    code = 0
    for name, artifacts, body, after in stages:
        started, calls_before = time.monotonic(), log.calls()
        if all(path(a).exists() for a in artifacts):
            status = "skipped (artifact exists)"
        else:
            progress(f"== {name}")
            emit({"type": "stage_start", "stage": name})
            try:
                body()
                status = "done"
            except BudgetExceeded as exc:
                log.data["stopped"] = f"{exc} during stage '{name}'"
                log.stage(name, "stopped: budget", time.monotonic() - started, log.calls() - calls_before)
                emit({"type": "stage_finish", "stage": name, "status": "stopped: budget",
                      "seconds": round(time.monotonic() - started, 1), "llm_calls": log.calls() - calls_before,
                      "error": log.data["stopped"]})
                code = 2
                break
            except Exception as exc:  # recorded, reported, and the build ends with exit code 1
                log.data["stopped"] = f"stage '{name}' failed: {type(exc).__name__}: {exc}"
                log.data.setdefault("errors", []).append(traceback.format_exc(limit=6))
                log.stage(name, "failed", time.monotonic() - started, log.calls() - calls_before, str(exc)[:300])
                emit({"type": "stage_finish", "stage": name, "status": "failed",
                      "seconds": round(time.monotonic() - started, 1), "llm_calls": log.calls() - calls_before,
                      "error": log.data["stopped"]})
                code = 1
                break
        if after:
            after()
        log.stage(name, status, time.monotonic() - started, log.calls() - calls_before)
        emit({"type": "stage_finish", "stage": name, "status": status,
              "seconds": round(time.monotonic() - started, 1), "llm_calls": log.calls() - calls_before})

    started = time.monotonic()
    emit({"type": "stage_start", "stage": "report"})
    report = write_report(out)
    log.stage("report", "done", time.monotonic() - started, 0)
    write_report(out)  # once more so the report's cost table includes the final log
    emit({"type": "stage_finish", "stage": "report", "status": "done",
          "seconds": round(time.monotonic() - started, 1), "llm_calls": 0})
    return report, code
