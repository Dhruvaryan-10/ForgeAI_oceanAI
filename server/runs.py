"""Read-only views of run folders for the UI. Never writes; tolerant of half-finished runs."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from .settings import RUN_ID, STOPPED_BY_PERSON, ServerConfig

DOWNLOADS = {"agent.yaml": "application/x-yaml", "evals.json": "application/json",
             "report.md": "text/markdown", "report.json": "application/json",
             "requirements.json": "application/json"}


def run_path(config: ServerConfig, run_id: str) -> Path | None:
    """The run folder for an id, or None. Ids are a strict pattern, so no path tricks get through."""
    if not RUN_ID.match(run_id):
        return None
    path = (config.runs_dir / run_id).resolve()
    if path.parent != config.runs_dir.resolve() or not path.is_dir():
        return None
    return path


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except (OSError, ValueError):
        return None


def _yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None
    except (OSError, yaml.YAMLError):
        return None


def agent_file(run: Path) -> Path | None:
    for name in ("agent.yaml", "agent_v1.yaml"):
        if (run / name).exists():
            return run / name
    return None


def _status_from_log(log: dict | None, report: dict | None) -> str:
    if not log:
        return "incomplete"
    if log.get("stopped"):
        return "stopped" if any(w in str(log["stopped"]) for w in ("budget", STOPPED_BY_PERSON)) else "failed"
    return "done" if report and report.get("final_total") else "incomplete"


def _created(run: Path, log: dict | None) -> str:
    stamp = re.match(r"^(\d{8})-(\d{6})", run.name)
    if stamp:
        return datetime.strptime("".join(stamp.groups()), "%Y%m%d%H%M%S").isoformat()
    target = next((run / n for n in ("report.json", "requirements.json", "build_log.json") if (run / n).exists()), run)
    return datetime.fromtimestamp(target.stat().st_mtime).isoformat(timespec="seconds")


def summarize(config: ServerConfig, run: Path, live_status: str | None = None) -> dict[str, Any] | None:
    report = _json(run / "report.json")
    reqs = _json(run / "requirements.json")
    log = _json(run / "build_log.json")
    agent_path = agent_file(run)
    agent = _yaml(agent_path) if agent_path else None
    if not any((report, reqs, log, agent)) and not live_status:
        return None
    passed, total = (report or {}).get("final_passed"), (report or {}).get("final_total")
    return {
        "id": run.name,
        "name": (report or {}).get("agent") or (reqs or {}).get("agent_name") or (agent or {}).get("name") or run.name,
        "brief": (reqs or {}).get("brief", ""),
        "status": live_status or _status_from_log(log, report),
        "passed": passed, "total": total,
        "score": (passed / total) if passed is not None and total else None,
        "tools": [t.get("name") for t in (agent or {}).get("tools", []) if isinstance(t, dict)],
        "created": _created(run, log),
        "showcase": run.name in config.showcase,
        "has_agent": agent_path is not None,
    }


def list_runs(config: ServerConfig, live: dict[str, str]) -> list[dict[str, Any]]:
    if not config.runs_dir.is_dir():
        return []
    rows = []
    for run in config.runs_dir.iterdir():
        if run.is_dir() and RUN_ID.match(run.name):
            row = summarize(config, run, live.get(run.name))
            if row:
                rows.append(row)
    rows.sort(key=lambda r: r["created"], reverse=True)
    rows.sort(key=lambda r: not r["showcase"])  # stable: showcase pinned first, newest first within
    return rows


def _results(run: Path) -> dict[str, dict[str, Any]]:
    """case id -> final verdict + reply (final runs preferred, baseline as fallback)."""
    out: dict[str, dict[str, Any]] = {}
    for name in ("eval_baseline_train.json", "eval_baseline_holdout.json",
                 "eval_final_train.json", "eval_final_holdout.json"):
        data = _json(run / name)
        if not data:
            continue
        stage = "final" if "final" in name else "baseline"
        for r in data.get("results", []):
            verdict, reply = r.get("verdict", {}), r.get("reply", {})
            entry = out.setdefault(r["case"]["id"], {})
            entry[stage] = {
                "split": data.get("split"), "agent_version": data.get("agent_version"),
                "passed": verdict.get("passed"), "failure_type": verdict.get("failure_type"),
                "reasons": verdict.get("reasons", []), "judged_by": "llm" if verdict.get("used_llm") else "rule",
                "checks": verdict.get("checks", {}), "answer": reply.get("answer", ""),
                "refused": reply.get("refused"), "confidence": reply.get("confidence"),
                "sources": reply.get("sources", []), "tool_calls": reply.get("tool_calls", []),
                "retrieved": reply.get("retrieved", []), "warnings": reply.get("warnings", []),
            }
    return out


def _version_number(path: Path) -> int:
    match = re.search(r"agent_v(\d+)\.yaml$", path.name)
    return int(match.group(1)) if match else 0


def run_detail(config: ServerConfig, run: Path, live_status: str | None = None) -> dict[str, Any]:
    agent_path = agent_file(run)
    evals = _json(run / "evals.json")
    versions = []
    for path in sorted(run.glob("agent_v*.yaml"), key=_version_number):
        data = _yaml(path) or {}
        versions.append({"version": data.get("version", _version_number(path)), "file": path.name,
                         "system_prompt": data.get("system_prompt", ""), "retrieval": data.get("retrieval", {}),
                         "docs": {k: v for k, v in (data.get("docs") or {}).items() if k != "folder"},
                         "tools": data.get("tools", []), "tool_planning": bool(data.get("tool_planning"))})
    agent = _yaml(agent_path) if agent_path else None
    if agent and isinstance(agent.get("docs"), dict):
        agent["docs"] = {k: v for k, v in agent["docs"].items() if k != "folder"}  # no server paths in responses
    reqs = _json(run / "requirements.json")
    return {
        "summary": summarize(config, run, live_status),
        "report": _json(run / "report.json"),
        "requirements": reqs,
        "groundability": (reqs or {}).get("groundability"),
        "agent": agent,
        "versions": versions,
        "evals": evals,
        "results": _results(run),
        "optimization": _json(run / "optimization.json"),
        "calibration": _json(run / "calibration.json"),
        "build_log": {k: v for k, v in (_json(run / "build_log.json") or {}).items() if k != "errors"},
        "files": [name for name in DOWNLOADS if (run / name).exists()],
    }
