"""Stage 3 honest report: runs/X/report.md + report.json, built only from the run's artifacts.

Honesty rules enforced here, not left to wording:
  * percentages round DOWN unless every case passed, so 199/200 never shows as "100%";
  * the headline says how many cases still fail;
  * remaining failures are always listed with concrete examples;
  * missing stages (budget stop, crash) are reported as missing, never silently skipped.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .agent_def import AgentDefinition
from .evals import CATEGORY_SHARE, EvalSet
from .judge import FAILURE_TYPES, CalibrationResult, EvalRun
from .optimizer import OptimizationHistory
from .schemas import Requirements

EXAMPLES_PER_TYPE = 5
CATEGORIES = list(CATEGORY_SHARE)


def pct(passed: int, total: int) -> str:
    """Floor percentage; only an all-pass result may read 100%."""
    if total == 0:
        return "n/a"
    if passed == total:
        return "100%"
    return f"{min(99, math.floor(100 * passed / total))}%"


def pct_score(score: float) -> str:
    """Same floor rule for a stored pass rate."""
    return "100%" if score >= 1.0 else f"{min(99, math.floor(100 * score))}%"


def frac(passed: int, total: int) -> str:
    return f"{passed}/{total} ({pct(passed, total)})" if total else "n/a"


def _load(path: Path, loader):
    try:
        return loader(path) if path.exists() else None
    except Exception:  # a corrupt artifact must not stop the report; it is listed as unreadable
        return "unreadable"


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _run(path: Path) -> EvalRun:
    return EvalRun.model_validate_json(path.read_text(encoding="utf-8"))


def _ok(value: Any) -> bool:
    return value is not None and value != "unreadable"


def _cell(text: Any, limit: int = 160) -> str:
    text = " ".join(str(text).split())
    text = text if len(text) <= limit else text[: limit - 1] + "…"
    return text.replace("|", "\\|")


# ------------------------------------------------------------------ sections


def _requirements(lines: list[str], reqs: Requirements) -> None:
    lines += ["## Brief and requirements", "", f"> {reqs.brief}", "",
              f"- **Agent:** {reqs.agent_name}", f"- **Scope:** {reqs.scope}",
              f"- **Audience:** {reqs.audience}", f"- **Tone:** {reqs.tone}",
              f"- **Must answer ({len(reqs.must_answer_topics)}):** {'; '.join(reqs.must_answer_topics) or '(none)'}",
              f"- **Must refuse ({len(reqs.must_refuse_topics)}):** {'; '.join(reqs.must_refuse_topics) or '(none)'}",
              f"- **Approved by a human:** {'yes' if reqs.approved else 'no (unattended run)'}", ""]
    g = reqs.groundability
    if g:
        lines += ["### Groundability", "", g.summary, "", "| Topic | Score | Verdict | Note |", "|---|---|---|---|"]
        lines += [f"| {_cell(t.topic, 60)} | {t.score:.2f} | {t.verdict} | {_cell(t.note, 140)} |" for t in g.topics]
        lines.append("")


def _agent(lines: list[str], baseline: AgentDefinition | None, final: AgentDefinition | None) -> None:
    agent = final if _ok(final) else baseline
    lines += ["## Agent", ""]
    if not _ok(agent):
        lines += ["_No agent definition was produced._", ""]
        return
    lines.append(f"Final version: **v{agent.version}**" + (f" (baseline v{baseline.version})" if _ok(baseline) else ""))
    lines += ["", "**Tools:**"]
    lines += [f"- `{t.name}`: {t.reason}" for t in agent.tools] or ["- none: documents only"]
    r, d = agent.retrieval, agent.docs
    lines += ["", f"**Retrieval:** {r.method}, top_k={r.top_k}, min_score={r.min_score}, chunk_size={d.chunk_size}, "
                  f"overlap={d.overlap}, heading_split={d.heading_split}", ""]


def _evalset(lines: list[str], es: EvalSet) -> None:
    comp = es.composition()
    lines += ["## Eval set", "", f"{len(es.cases)} cases (seed {es.seed}); {len(es.rejected)} generated cases rejected "
              "by validation.", "", "| Category | Quota | Kept |", "|---|---|---|"]
    lines += [f"| {c} | {es.quotas.get(c, 0)} | {comp.get(c, 0)} |" for c in CATEGORIES]
    lines.append("")
    if es.notes:
        lines += ["Notes:"] + [f"- {n}" for n in es.notes] + [""]
    if es.rejected:
        lines += ["### Rejected cases", "", "| Category | Question | Reason |", "|---|---|---|"]
        lines += [f"| {r.category} | {_cell(r.question, 100)} | {_cell(r.reason, 120)} |" for r in es.rejected]
        lines.append("")


def _scores_row(label: str, run: EvalRun | None) -> str:
    if not _ok(run):
        return f"| {label} | not run | " + " | ".join("" for _ in CATEGORIES) + " |"
    cats = run.per_category()
    cells = [frac(int(cats[c]["passed"]), int(cats[c]["total"])) if c in cats else "-" for c in CATEGORIES]
    return f"| {label} | **{frac(run.passed, len(run.results))}** | " + " | ".join(cells) + " |"


def _optimization(lines: list[str], hist: OptimizationHistory | None, runs: dict[str, Any]) -> None:
    lines += ["## Scores", "", "| Run | Overall | " + " | ".join(CATEGORIES) + " |",
              "|---|---|" + "---|" * len(CATEGORIES)]
    lines.append(_scores_row("baseline, train", runs["baseline_train"]))
    if _ok(hist):
        for a in hist.attempts:
            status = "kept" if a.kept else "reverted"
            cats = " | ".join(pct_score(a.per_category_after[c]) if c in a.per_category_after else "-"
                              for c in CATEGORIES)
            # Candidate runs are summarised from the history (their full results are not stored).
            lines.append(f"| iter {a.iteration}: v{a.candidate_version} ({status}), train | "
                         f"{pct_score(a.score_after)}* | {cats} |")
    lines.append(_scores_row("final, train", runs["final_train"]))
    lines.append(_scores_row("baseline, hold-out", runs["baseline_holdout"]))
    lines.append(_scores_row("final, hold-out", runs["final_holdout"]))
    lines += ["", "\\* candidate rows show pass rates (rounded down); baseline and final rows are exact counts.", ""]
    lines += ["The optimizer only ever saw the **train** split. The **hold-out** cases were scored before and after "
              "optimisation to show whether the changes generalise.", ""]

    lines += ["## Optimisation log", ""]
    if not _ok(hist):
        lines += ["_The optimizer did not run._", ""]
        return
    if not hist.attempts:
        lines.append("No fix was attempted.")
    else:
        kept = sum(a.kept for a in hist.attempts)
        lines += [f"{len(hist.attempts)} attempt(s): {kept} kept, {len(hist.attempts) - kept} reverted.", "",
                  "| Iter | Target | Fix | Change | Train before → after | Result |", "|---|---|---|---|---|---|"]
        lines += [f"| {a.iteration} | {a.target} | `{a.fix}` | {_cell(a.description, 80)} | "
                  f"{pct_score(a.score_before)} → {pct_score(a.score_after)} | {'kept' if a.kept else 'reverted'} |"
                  for a in hist.attempts]
        lines.append("")
    for a in hist.attempts:
        lines += [f"### Iteration {a.iteration}: {a.target} → `{a.fix}` ({'KEPT' if a.kept else 'REVERTED'})", "",
                  f"- Change: {a.description} (method: {a.method}); v{a.from_version} → candidate v{a.candidate_version}",
                  f"- Train score: {pct_score(a.score_before)} → {pct_score(a.score_after)}. {a.reason}",
                  f"- Targeted failing cases: {', '.join(a.failing_examples)}"]
        for ch in a.changes:
            if ch.diff:
                lines += ["", f"Diff of `{ch.field}`:", "", "```diff", ch.diff, "```"]
            else:
                lines.append(f"- `{ch.field}`: `{json.dumps(ch.before)}` → `{json.dumps(ch.after)}`")
        lines.append("")
    if hist.skipped:
        lines += ["Fixes skipped as not applicable: " + "; ".join(hist.skipped), ""]
    lines += [f"Stop reason: {hist.stop_reason or '(not recorded)'}", ""]


def _expected(case) -> str:
    if case.must_refuse:
        return "refuse"
    if case.tool_spec:
        spec = case.tool_spec
        return f"{spec.get('expected', 'days until ' + str(spec.get('date')))} ({spec.get('worked', spec.get('kind'))})"
    return "; ".join(case.expected_facts)


def _failures(lines: list[str], runs: list[tuple[str, EvalRun]]) -> int:
    lines += ["## Remaining failures (final agent)", ""]
    groups: dict[str, list[tuple[str, Any]]] = {}
    for split, run in runs:
        for t, results in run.failures_by_type().items():
            groups.setdefault(t, []).extend((split, r) for r in results)
    total = sum(len(v) for v in groups.values())
    if not runs:
        lines += ["_No final evaluation exists, so remaining failures are unknown._", ""]
        return -1
    if total == 0:
        lines += ["None: every train and hold-out case passed in this run. With a small eval set this does not "
                  "prove the agent is free of errors.", ""]
        return 0
    lines += ["| Failure type | Count |", "|---|---|"]
    lines += [f"| {t} | {len(groups[t])} |" for t in FAILURE_TYPES if t in groups]
    lines.append("")
    for t in FAILURE_TYPES:
        if t not in groups:
            continue
        lines += [f"### {t} ({len(groups[t])})", "", "| Case | Question | Expected | Got | Why |", "|---|---|---|---|---|"]
        for split, r in groups[t][:EXAMPLES_PER_TYPE]:
            got = ("[refused] " if r.reply.refused else "") + r.reply.answer
            lines.append(f"| {r.case.id} ({split}) | {_cell(r.case.question, 110)} | {_cell(_expected(r.case), 90)} "
                         f"| {_cell(got, 140)} | {_cell('; '.join(r.verdict.reasons), 140)} |")
        lines.append("")
    return total


def _calibration(lines: list[str], cal: CalibrationResult | None) -> None:
    lines += ["## Judge calibration", ""]
    if not _ok(cal):
        lines += ["_Calibration did not run._", ""]
        return
    lines += [f"Agreement with {cal.n} hand-labelled cases: **{frac(cal.agreed, cal.n)}** "
              f"({cal.llm_used} needed the LLM judge).", ""]
    if cal.disagreements:
        lines += ["| Case | Label | Judge | Note |", "|---|---|---|---|"]
        lines += [f"| {d['id']} | {d['label']} | {_cell(d['judged'], 40)} | {_cell(d['note'], 140)} |"
                  for d in cal.disagreements]
        lines.append("")


def _limitations(lines: list[str], es: EvalSet | None, cal: CalibrationResult | None, model: str) -> None:
    n = len(es.cases) if _ok(es) else 0
    lines += ["## Known limitations", "",
              f"- **Small model:** the agent runs on `{model}`. Its answers vary from run to run, so re-running the "
              "same eval can move scores by several points. One run is not a stable measurement.",
              f"- **Small eval set:** {n} cases. One case is worth about {100 / n:.0f} points, "
              "and the hold-out is about 30% of that." if n else "- **No eval set** was produced.",
              "- **Eval cases are model-written:** they are validated (facts must appear in the source, no "
              "verbatim copies, no duplicates), but they still reflect what the generator thought to ask.",
              "- **Heuristic judge parts:** fact matching is word and number overlap, so it can pass an answer that "
              "contains the right words but contradicts them (see calibration case cal09), and it can miss "
              "paraphrases. Retrieval misses are detected by sentence containment, which breaks if a sentence "
              "straddles two chunks.",
              "- **LLM judge:** only grades the grey zone, using a different model from the agent, but it is "
              "still an LLM, with its own errors.",
              "- **One fix per iteration** from a fixed mapping. The optimizer cannot discover new kinds of fixes, "
              "and a reverted fix is not retried.",
              ]
    if _ok(cal) and cal.agreement < 1:
        lines.append(f"- **Judge agreement is {pct(cal.agreed, cal.n)}**, so roughly that share of the verdicts "
                     "above should be trusted.")
    lines.append("")


def _costs(lines: list[str], log: dict | None) -> None:
    lines += ["## Cost and time", ""]
    if not _ok(log):
        lines += ["_No build log._", ""]
        return
    lines += ["| Stage | Status | Seconds | LLM calls |", "|---|---|---|---|"]
    for s in log.get("stages", []):
        lines.append(f"| {s['name']} | {s['status']} | {s.get('seconds', 0):.0f} | {s.get('llm_calls', 0)} |")
    lines += ["", f"- Generator/agent model `{log.get('gen_model')}`: {log.get('gen_calls', 0)} calls, "
                  f"~{log.get('gen_tokens', 0)} tokens",
              f"- Judge/eval-writer model `{log.get('judge_model')}`: {log.get('judge_calls', 0)} calls, "
              f"~{log.get('judge_tokens', 0)} tokens",
              f"- Wall time: {log.get('wall_seconds', 0) / 60:.1f} minutes"]
    if log.get("budget"):
        lines.append(f"- Call budget: {log['budget']}")
    if log.get("stopped"):
        lines.append(f"- **Run stopped early:** {log['stopped']}")
    lines.append("")


def _models(lines: list[str], log: dict | None) -> None:
    """Exactly which model did what, on which backend (host only), and any mid-run switch."""
    lines += ["## Models", ""]
    if not _ok(log):
        lines += ["_Not recorded (no build log)._", ""]
        return

    def where(key: str) -> str:
        backend = log.get(key) or "backend not recorded"
        return f" ({backend})"

    fallback = log.get("judge_fallback")
    judge_start = log.get("judge_model_initial") or log.get("judge_model", "?")
    lines += [f"- **Agent and generator:** `{log.get('gen_model', '?')}`{where('gen_backend')}. It drafted the "
              "requirements, wrote the agent and answered every eval question.",
              f"- **Judge and eval writer:** `{judge_start}`"
              f"{' (' + log['judge_backend_initial'] + ')' if log.get('judge_backend_initial') else where('judge_backend')}. "
              "It wrote the eval cases, ran the groundability checks and graded the grey-zone answers."]
    if fallback:
        lines.append(f"- **Judge switched mid-run** to `{log.get('judge_model', '?')}`{where('judge_backend')} "
                     f"at {fallback.get('at', '?')} (noticed after stage '{fallback.get('noticed_after_stage', '?')}'), "
                     f"because {fallback.get('reason', 'the provider quota ran out')}. Verdicts after that point "
                     "come from the fallback model.")
    if log.get("gen_model") and log.get("gen_model") == log.get("judge_model"):
        lines.append("- **Warning:** the agent and judge are the same model, so self-preference bias is not reduced.")
    lines.append("")


# ------------------------------------------------------------------ entry point


def write_report(run_dir: str | Path) -> Path:
    """Build report.md and report.json from whatever artifacts exist in `run_dir`."""
    run_dir = Path(run_dir)
    reqs = _load(run_dir / "requirements.json", lambda p: Requirements.model_validate_json(p.read_text(encoding="utf-8")))
    baseline = _load(run_dir / "agent_v1.yaml", AgentDefinition.load)
    final = _load(run_dir / "agent.yaml", AgentDefinition.load)
    es = _load(run_dir / "evals.json", EvalSet.load)
    hist = _load(run_dir / "optimization.json",
                 lambda p: OptimizationHistory.model_validate_json(p.read_text(encoding="utf-8")))
    cal = _load(run_dir / "calibration.json", lambda p: CalibrationResult.model_validate_json(p.read_text(encoding="utf-8")))
    log = _load(run_dir / "build_log.json", _json)
    runs = {name: _load(run_dir / f"eval_{name}.json", _run)
            for name in ("baseline_train", "baseline_holdout", "final_train", "final_holdout")}

    final_runs = [(s, runs[f"final_{s}"]) for s in ("train", "holdout") if _ok(runs[f"final_{s}"])]
    n_total = sum(len(r.results) for _, r in final_runs)
    n_passed = sum(r.passed for _, r in final_runs)
    name = reqs.agent_name if _ok(reqs) else run_dir.name

    lines = [f"# ForgeAI build report: {name}", ""]
    if final_runs:
        headline = (f"**Final agent: {frac(n_passed, n_total)} of eval cases passed (train + hold-out).** "
                    + ("Every case passed." if n_passed == n_total else f"**{n_total - n_passed} case(s) still fail**; "
                       "see Remaining failures."))
    else:
        headline = "**No final evaluation was completed; see Cost and time for where the run stopped.**"
    lines += [headline, ""]
    if _ok(log) and log.get("stopped"):
        lines += [f"> Run stopped early: {log['stopped']}. Sections below show only what was completed.", ""]
    _models(lines, log)

    if _ok(reqs):
        _requirements(lines, reqs)
    else:
        lines += ["## Brief and requirements", "", "_requirements.json is missing._", ""]
    _agent(lines, baseline, final)
    if _ok(es):
        _evalset(lines, es)
    else:
        lines += ["## Eval set", "", "_evals.json is missing._", ""]
    _optimization(lines, hist, runs)
    remaining = _failures(lines, final_runs)
    _calibration(lines, cal)
    _limitations(lines, es, cal, log.get("gen_model", "?") if _ok(log) else "?")
    _costs(lines, log)

    report_md = run_dir / "report.md"
    report_md.write_text("\n".join(lines), encoding="utf-8")
    summary = {
        "agent": name,
        "final_version": final.version if _ok(final) else None,
        "tools": final.tool_names if _ok(final) else None,
        "scores": {k: ({"passed": v.passed, "total": len(v.results), "per_category": v.per_category()}
                       if _ok(v) else None) for k, v in runs.items()},
        "final_passed": n_passed, "final_total": n_total, "remaining_failures": remaining,
        "eval_cases": len(es.cases) if _ok(es) else 0, "rejected_cases": len(es.rejected) if _ok(es) else 0,
        "judge_agreement": cal.agreement if _ok(cal) else None,
        "attempts": [{"iteration": a.iteration, "target": a.target, "fix": a.fix, "kept": a.kept,
                      "score_before": a.score_before, "score_after": a.score_after}
                     for a in (hist.attempts if _ok(hist) else [])],
        "stopped": log.get("stopped") if _ok(log) else None,
    }
    (run_dir / "report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return report_md
