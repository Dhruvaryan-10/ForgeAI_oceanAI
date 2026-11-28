"""Stage 3 critic-optimizer loop.

Each iteration: evaluate the training cases -> group failures by failure_type -> take the most
common type -> apply ONE fix from a fixed mapping -> re-evaluate. The fix is kept only if the
overall score goes up and no category drops by more than 10 points; otherwise it is reverted
and the next fix in that type's list is tried later. Every attempt is logged with the exact
field diff and the scores before/after, and every version tried is saved as agent_v{N}.yaml.

The optimizer only ever sees the training split; the hold-out split is scored by the
pipeline before and after, so overfitting shows up in the report.
"""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field

from .agent_def import AgentDefinition
from .evals import EvalCase
from .judge import CaseResult, EvalRun, run_evals
from .llm import LLM, LLMError, render_prompt
from .retrieval import tokenize

MAX_TOP_K = 8
CATEGORY_DROP_LIMIT = 0.10
# Stop after this many reverted fixes in a row: in the procurement showcase, iterations 2-6 were
# all reverted, spending ~40 model calls for nothing.
PATIENCE = 3
# Tie-break between equally common failure types: format problems hide everything else,
# and retrieval comes before prompt wording because no prompt can fix missing context.
PRIORITY = ["format_error", "retrieval_miss", "missed_refusal", "hallucination", "wrong_refusal",
            "tool_error", "incomplete"]
EXAMPLES_IN_FIX = 3


# ------------------------------------------------------------------ records


class FieldChange(BaseModel):
    field: str
    before: Any
    after: Any
    diff: str = ""  # unified diff for text fields


class Attempt(BaseModel):
    iteration: int
    target: str                       # failure type the fix addresses
    fix: str                          # fix name from the mapping
    description: str
    method: str                       # "rule" or "llm"
    from_version: int
    candidate_version: int
    changes: list[FieldChange]
    score_before: float
    score_after: float
    per_category_before: dict[str, float]
    per_category_after: dict[str, float]
    kept: bool
    reason: str
    failing_examples: list[str] = Field(default_factory=list)


class OptimizationHistory(BaseModel):
    baseline_version: int
    final_version: int
    attempts: list[Attempt] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)  # fixes that did not apply (e.g. top_k already 8)
    stop_reason: str = ""

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2), encoding="utf-8")


# ------------------------------------------------------------------ system-prompt blocks


def _block_pattern(name: str) -> re.Pattern[str]:
    return re.compile(rf"\n*### \[optimizer:{name}\]\n.*?(?=\n### \[optimizer:|\Z)", re.DOTALL)


def get_block(prompt: str, name: str) -> str | None:
    match = _block_pattern(name).search(prompt)
    return match.group(0).split("]\n", 1)[1].strip() if match else None


def set_block(prompt: str, name: str, body: str) -> str:
    """Insert or replace one optimizer-managed section, leaving the rest of the prompt untouched."""
    block = f"\n\n### [optimizer:{name}]\n{body.strip()}\n"
    pattern = _block_pattern(name)
    if pattern.search(prompt):
        return pattern.sub(lambda _: block, prompt, count=1)
    return prompt.rstrip() + block


# ------------------------------------------------------------------ the fix mapping
# A fix returns (fields to change, description, method), or None when it does not apply.

FixResult = tuple[dict[str, Any], str, str] | None


def _examples(failures: list[CaseResult]) -> str:
    return "\n".join(f'- "{f.case.question}"' for f in failures[:EXAMPLES_IN_FIX])


def fix_top_k(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    if d.retrieval.top_k >= MAX_TOP_K:
        return None
    new = min(MAX_TOP_K, d.retrieval.top_k + 2)
    return {"retrieval": d.retrieval.model_copy(update={"top_k": new})}, f"top_k {d.retrieval.top_k} -> {new}", "rule"


def fix_smaller_chunks(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    new = max(200, int(d.docs.chunk_size * 0.75))
    if new >= d.docs.chunk_size:
        return None
    overlap = min(d.docs.overlap, new // 4)
    return ({"docs": d.docs.model_copy(update={"chunk_size": new, "overlap": overlap})},
            f"chunk_size {d.docs.chunk_size} -> {new} (overlap {overlap})", "rule")


def fix_heading_split(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    if d.docs.heading_split:
        return None
    return {"docs": d.docs.model_copy(update={"heading_split": True})}, "heading_split off -> on", "rule"


def fix_grounding(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    examples = "\n".join(
        f'- Q: "{f.case.question}"\n  Assistant said: "{f.reply.answer[:300]}"\n'
        f'  Documents support: {json.dumps(f.case.expected_facts) if f.case.expected_facts else "nothing (should refuse)"}'
        for f in failures[:EXAMPLES_IN_FIX])
    current = get_block(d.system_prompt, "grounding") or "(the grounding rule inside the main prompt)"
    method, body = "llm", ""
    try:
        body = llm.complete(render_prompt("fix_grounding", current=current, examples=examples), temperature=0.2)
        body = body.strip().strip("`").strip()
    except LLMError:
        body = ""
    if not body or len(body) > 1200:
        method, body = "rule", render_prompt("fix_grounding_default")
    return ({"system_prompt": set_block(d.system_prompt, "grounding", body)},
            "stricter grounding section (rewritten from failing examples)", method)


def _closest_topic(question: str, topics: list[str]) -> str | None:
    words = set(tokenize(question))
    scored = [(len(words & set(tokenize(t))), t) for t in topics]
    best = max(scored, default=(0, None))
    return best[1] if best[0] > 0 else None


def fix_loosen_scope(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    topics = sorted({t for f in failures if (t := _closest_topic(f.case.question, d.must_answer_topics))})
    topics = topics or d.must_answer_topics
    body = render_prompt("fix_scope", topics="; ".join(topics), examples=_examples(failures))
    return ({"system_prompt": set_block(d.system_prompt, "scope", body)},
            f"loosened scope wording for: {', '.join(topics)}", "rule")


def fix_refusal_examples(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    topics = sorted({str(f.case.provenance.get("topic")) for f in failures if f.case.provenance.get("topic")})
    listed = "\n".join(f"- {t}" for t in topics) or "- anything the documents do not cover"
    body = render_prompt("fix_refusals", topics=listed, examples=_examples(failures),
                         refusal_message=d.refusal_message)
    return ({"system_prompt": set_block(d.system_prompt, "refusals", body)},
            f"added {len(failures)} missed-refusal example(s) to the refusal section", "rule")


def fix_completeness(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    return ({"system_prompt": set_block(d.system_prompt, "completeness", render_prompt("fix_completeness"))},
            "list-all-facts instruction", "rule")


def _retrieval_change(d: AgentDefinition, **update: Any) -> FixResult:
    old = d.retrieval.model_dump()
    new = d.retrieval.model_copy(update=update)
    if new.model_dump() == old:
        return None
    note = ", ".join(f"{k} {old[k]} -> {v}" for k, v in update.items())
    return {"retrieval": new}, note, "rule"


def fix_top_k_plus_one(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    return _retrieval_change(d, top_k=min(MAX_TOP_K, d.retrieval.top_k + 1))


def fix_top_k_minus_one(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    # A shorter prompt leaves more of the output budget for a well-formed reply.
    return _retrieval_change(d, top_k=max(2, d.retrieval.top_k - 1))


def fix_min_score_up(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    # Drop weakly related excerpts, which invite the model to stretch them into an answer.
    return _retrieval_change(d, min_score=round(min(0.3, d.retrieval.min_score + 0.05), 3))


def fix_min_score_down(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    # Keep excerpts that were filtered out as weak but held the answer.
    return _retrieval_change(d, min_score=round(max(0.0, d.retrieval.min_score / 2), 3))


def _prompt_block(d: AgentDefinition, name: str, template: str, note: str) -> FixResult:
    new = set_block(d.system_prompt, name, render_prompt(template))
    return ({"system_prompt": new}, note, "rule") if new != d.system_prompt else None


def fix_quote_first(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    return _prompt_block(d, "quote_first", "fix_quote_first", "quote-before-answer rule")


def fix_refuse_when_unsure(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    return _prompt_block(d, "refuse_when_unsure", "fix_refuse_when_unsure", "answer-only-on-direct-support rule")


def fix_tool_planning(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    """Turn on the separate tool-plan call. Seen live: qwen2.5:7b never called a tool mid-answer,
    and prompt wording (fix_tool_usage, fix_tool_first) didn't change that."""
    if not d.tools or d.tool_planning:
        return None
    return {"tool_planning": True}, "separate tool-planning call before answering", "rule"


def fix_tool_first(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    if not d.tools:
        return None
    return _prompt_block(d, "tool_first", "fix_tool_first", "tool-call-before-answer rule")


def fix_tool_usage(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    if not d.tools:
        return None
    # The example question is from a failing case, but never its expected number: that would leak the answer.
    case = failures[0].case
    if "csv_lookup" in d.tool_names:
        calc = ('3. Call calculator with the expression, for example "<quantity> * <unit price>".'
                if "calculator" in d.tool_names else "3. Do the arithmetic step by step and show it.")
        body = render_prompt("fix_tools", example_question=case.question, lookup_tool="csv_lookup", calc_step=calc)
    else:
        tool = case.needs_tool if case.needs_tool in d.tool_names else d.tool_names[0]
        body = render_prompt("fix_tools_generic", example_question=case.question, tool=tool)
    return ({"system_prompt": set_block(d.system_prompt, "tools", body)},
            "tool-usage instructions with a worked pattern", "rule")


def fix_contract(d: AgentDefinition, failures: list[CaseResult], llm: LLM) -> FixResult:
    return ({"system_prompt": set_block(d.system_prompt, "format", render_prompt("fix_contract"))},
            "stricter output-contract block", "rule")


# Ordered per failure type: cheapest / most targeted first. After a revert, the next fix for the
# same type is tried; a type is exhausted only when its whole list has been tried.
FIXES: dict[str, list[Callable[[AgentDefinition, list[CaseResult], LLM], FixResult]]] = {
    "retrieval_miss": [fix_top_k, fix_smaller_chunks, fix_min_score_down, fix_heading_split],
    "hallucination": [fix_grounding, fix_quote_first, fix_min_score_up],
    "wrong_refusal": [fix_loosen_scope, fix_top_k_plus_one, fix_min_score_down],
    "missed_refusal": [fix_refusal_examples, fix_refuse_when_unsure, fix_min_score_up],
    "incomplete": [fix_completeness, fix_top_k_plus_one, fix_smaller_chunks],
    "tool_error": [fix_tool_planning, fix_tool_usage, fix_tool_first],
    "format_error": [fix_contract, fix_top_k_minus_one],
}


# ------------------------------------------------------------------ diff + decision


def field_changes(before: AgentDefinition, after: AgentDefinition, fields: list[str]) -> list[FieldChange]:
    out = []
    for name in fields:
        old, new = getattr(before, name), getattr(after, name)
        # The docs folder is an absolute server path (user name, machine layout): never log it.
        old_v = old.model_dump(exclude={"folder"}) if hasattr(old, "model_dump") else old
        new_v = new.model_dump(exclude={"folder"}) if hasattr(new, "model_dump") else new
        diff = ""
        if isinstance(old_v, str) and isinstance(new_v, str):
            diff = "\n".join(difflib.unified_diff(old_v.splitlines(), new_v.splitlines(),
                                                  "before", "after", lineterm="", n=1))
            old_v, new_v = f"({len(old_v)} chars)", f"({len(new_v)} chars)"  # full text lives in agent_v{N}.yaml
        out.append(FieldChange(field=name, before=old_v, after=new_v, diff=diff))
    return out


def _category_scores(run: EvalRun) -> dict[str, float]:
    return {c: round(v["score"], 4) for c, v in run.per_category().items()}


def decide(before: EvalRun, after: EvalRun) -> tuple[bool, str]:
    """Keep only a strict overall improvement with no category falling more than 10 points."""
    cat_before, cat_after = _category_scores(before), _category_scores(after)
    drops = {c: cat_before[c] - cat_after.get(c, 0.0) for c in cat_before}
    worst = max(drops, key=drops.get) if drops else None
    b, a = f"{before.passed}/{len(before.results)}", f"{after.passed}/{len(after.results)}"
    if after.score < before.score:
        return False, f"overall score dropped {b} -> {a}; reverted"
    if worst and drops[worst] > CATEGORY_DROP_LIMIT:
        return False, (f"'{worst}' dropped {cat_before[worst]:.2f} -> {cat_after.get(worst, 0):.2f} "
                       f"(more than {CATEGORY_DROP_LIMIT:.2f}); reverted")
    if after.score == before.score:
        return False, f"no improvement ({a}); reverted to keep the simpler agent"
    return True, f"overall {b} -> {a}; kept"


# ------------------------------------------------------------------ the loop


Evaluate = Callable[[AgentDefinition, list[EvalCase]], EvalRun]


def optimize(agent_def: AgentDefinition, evals: list[EvalCase], llm: LLM, max_iters: int = 3,
             judge_llm: LLM | None = None, run_dir: str | Path | None = None,
             evaluate: Evaluate | None = None, baseline_run: EvalRun | None = None,
             progress: Callable[[str], None] | None = None
             ) -> tuple[AgentDefinition, OptimizationHistory, EvalRun]:
    """Optimise on `evals` (the TRAINING split only). Returns (best definition, history, its run)."""
    say = progress or (lambda _: None)
    evaluate = evaluate or (lambda d, cases: run_evals(d, cases, llm, judge_llm, split="train", progress=progress))
    run_dir = Path(run_dir) if run_dir else None
    current = agent_def
    current_run = baseline_run or evaluate(current, evals)
    history = OptimizationHistory(baseline_version=current.version, final_version=current.version)
    next_fix = {t: 0 for t in FIXES}
    next_version = current.version + 1

    def save() -> None:
        history.final_version = current.version
        if run_dir:
            history.save(run_dir / "optimization.json")

    save()
    reverts_in_a_row = 0
    for iteration in range(1, max_iters + 1):
        if current_run.passed == len(current_run.results):
            history.stop_reason = "every training case passes"
            break
        groups = current_run.failures_by_type()
        ordered = sorted(groups, key=lambda t: (-len(groups[t]), PRIORITY.index(t)))
        chosen = None
        for target in ordered:
            while next_fix[target] < len(FIXES[target]):
                fix = FIXES[target][next_fix[target]]
                next_fix[target] += 1
                result = fix(current, groups[target], llm)
                if result is None:
                    history.skipped.append(f"{fix.__name__} for {target}: not applicable")
                    continue
                chosen = (target, fix.__name__, *result)
                break
            if chosen:
                break
        if chosen is None:
            history.stop_reason = "no untried fix left for the remaining failure types"
            break

        target, fix_name, fields, description, method = chosen
        candidate = current.with_changes(**fields).model_copy(update={"version": next_version})
        next_version += 1
        if run_dir:
            candidate.save(run_dir / f"agent_v{candidate.version}.yaml")
        say(f"iteration {iteration}: {target} x{len(groups[target])} -> {fix_name}: {description}")
        candidate_run = evaluate(candidate, evals)
        kept, reason = decide(current_run, candidate_run)
        history.attempts.append(Attempt(
            iteration=iteration, target=target, fix=fix_name, description=description, method=method,
            from_version=current.version, candidate_version=candidate.version,
            changes=field_changes(current, candidate, list(fields)),
            score_before=current_run.score, score_after=candidate_run.score,
            per_category_before=_category_scores(current_run), per_category_after=_category_scores(candidate_run),
            kept=kept, reason=reason, failing_examples=[f.case.id for f in groups[target]]))
        say(f"  {reason}")
        if kept:
            current, current_run = candidate, candidate_run
        reverts_in_a_row = 0 if kept else reverts_in_a_row + 1
        save()
        if reverts_in_a_row >= PATIENCE:
            history.stop_reason = f"{PATIENCE} fixes in a row did not help"
            break
    else:
        history.stop_reason = f"reached max_iters={max_iters}"
    save()
    return current, history, current_run
