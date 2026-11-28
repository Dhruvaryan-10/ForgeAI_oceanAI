"""Tool planning (separate plan call before answering), its optimizer fix, and the eval-writer
fixes for multi-fact truncation and the 20-case minimum. Fake LLMs only."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from forgeai.agent_def import AgentDefinition
from forgeai.config import get_settings
from forgeai.evals import EvalCase, PAIR_BATCH, generate_evals
from forgeai.judge import CaseResult, EvalRun, Verdict
from forgeai.llm import LLM
from forgeai.loader import load_folder
from forgeai.optimizer import optimize
from forgeai.runner import Agent, AgentReply, MAX_TOOL_CALLS
from forgeai.schemas import Requirements
from test_stage3 import SmartFake

ROOT = Path(__file__).resolve().parent.parent
HR_DOCS, PROC_DOCS = ROOT / "samples" / "hr_docs", ROOT / "samples" / "procurement_docs"
ANSWER = {"answer": "3 units cost 5086.5 USD.", "sources": [], "refused": False, "confidence": "medium"}


def definition(folder: Path, tools=(), planning=True) -> AgentDefinition:
    return AgentDefinition.model_validate(dict(
        name="Spares", created_from={"brief": "b", "requirements_sha256": "0" * 64},
        system_prompt="You answer from the context.", docs={"folder": str(folder)},
        tools=[{"name": t, "reason": "for tests"} for t in tools], refusal_message="Sorry.",
        tool_planning=planning))


class PlanFake:
    """Scripted plan replies for TASK: tool-plan; every agent turn answers at once."""

    def __init__(self, *plans):
        self.plans = list(plans)
        self.prompts: list[str] = []

    def __call__(self, prompt, temperature, model):
        self.prompts.append(prompt)
        if "TASK: tool-plan" in prompt:
            plan = self.plans.pop(0) if self.plans else {"calls": []}
            return plan if isinstance(plan, str) else json.dumps(plan)
        return json.dumps(ANSWER)

    def count(self, task):
        return sum(f"TASK: {task}" in p for p in self.prompts)


def agent(backend, tools=("csv_lookup", "calculator"), planning=True, folder=PROC_DOCS) -> Agent:
    return Agent(definition(folder, tools, planning), llm=LLM("fake", backend=backend, settings=get_settings()))


LOOKUP = {"tool": "csv_lookup", "args": {"file": "spares_catalog.csv",
                                         "filters": {"vessel_class": "Panamax", "description": {"contains": "fuel injector"}}}}


# ------------------------------------------------------------------ the planner


def test_planner_runs_planned_calls_and_feeds_results_to_the_answer():
    backend = PlanFake({"calls": [LOOKUP, {"tool": "calculator", "args": {"expression": "3 * 1695.50"}}]})
    reply = agent(backend).ask("What would 3 units of the cheapest Panamax fuel injector cost?")
    plan_prompt = backend.prompts[0]
    assert "TASK: tool-plan" in plan_prompt
    assert "spares_catalog.csv: part_no, description, vessel_class, supplier, unit_price_usd" in plan_prompt
    assert [c.name for c in reply.tool_calls] == ["csv_lookup", "calculator"]
    assert "3 rows matched" in reply.tool_calls[0].result and reply.tool_calls[1].result.endswith("= 5086.5")
    answer_prompt = backend.prompts[1]
    assert "TOOL RESULT 1 (csv_lookup" in answer_prompt and "TOOL RESULT 2 (calculator" in answer_prompt
    assert reply.llm_calls == 2  # one plan call + one answer call


def test_planner_rejects_unattached_and_unknown_tools_and_caps_the_count():
    plan = {"calls": [{"tool": "weather_lookup", "args": {"latitude": 1, "longitude": 1}},
                      {"tool": "web_search", "args": {"q": "x"}}, LOOKUP, LOOKUP, LOOKUP, LOOKUP]}
    reply = agent(PlanFake(plan)).ask("Cheapest Panamax fuel injector?")
    warnings = " | ".join(reply.warnings)
    assert "'weather_lookup', which is not attached" in warnings and "'web_search', which is not attached" in warnings
    assert f"ran the first {MAX_TOOL_CALLS}" in warnings
    assert [c.name for c in reply.tool_calls] == ["csv_lookup"]  # the 2 skipped count toward the cap of 3


def test_planner_with_invalid_args_fails_softly_and_the_agent_still_answers():
    bad = '{"calls": [{"tool": "csv_lookup", "args": "spares_catalog.csv"}]}'  # args must be an object
    reply = agent(PlanFake(bad, bad, bad)).ask("Cheapest Panamax fuel injector?")
    assert any("tool planner failed" in w for w in reply.warnings)
    assert reply.tool_calls == [] and reply.answer == ANSWER["answer"]


def test_agent_without_tools_never_runs_the_planner():
    backend = PlanFake({"calls": [LOOKUP]})
    reply = agent(backend, tools=(), planning=True, folder=HR_DOCS).ask("How much annual leave do I get?")
    assert backend.count("tool-plan") == 0 and reply.tool_calls == []


def test_planning_off_means_no_plan_call():
    backend = PlanFake({"calls": [LOOKUP]})
    agent(backend, planning=False).ask("Cheapest Panamax fuel injector?")
    assert backend.count("tool-plan") == 0


# ------------------------------------------------------------------ the optimizer fix


def _run(definition: AgentDefinition, cases: list[EvalCase], passes: int) -> EvalRun:
    results = []
    for i, c in enumerate(cases):
        passed = i < passes
        results.append(CaseResult(case=c, reply=AgentReply(answer="a"), verdict=Verdict(
            case_id=c.id, passed=passed, score=float(passed), failure_type=None if passed else "tool_error")))
    return EvalRun(agent_version=definition.version, split="train", results=results)


CASES = [EvalCase(id=f"tool{i}", category="tool", question=f"total {i}?") for i in range(4)]


@pytest.mark.parametrize("helps", [True, False])
def test_tool_planning_is_the_first_tool_error_fix_and_obeys_keep_revert(tmp_path, helps):
    def evaluate(d: AgentDefinition, cases):
        return _run(d, cases, 3 if (d.tool_planning and helps) else 1)

    final, hist, _ = optimize(definition(PROC_DOCS, ("csv_lookup", "calculator"), planning=False), CASES,
                              LLM("fake", backend=SmartFake(), settings=get_settings()), max_iters=2,
                              run_dir=tmp_path, evaluate=evaluate)
    first = hist.attempts[0]
    assert (first.target, first.fix) == ("tool_error", "fix_tool_planning")
    assert first.changes[0].field == "tool_planning" and (first.changes[0].before, first.changes[0].after) == (False, True)
    assert first.kept is helps and final.tool_planning is helps
    if not helps:
        assert "no improvement" in first.reason
        assert hist.attempts[1].fix == "fix_tool_usage"  # the next fix in the list is tried after a revert


def test_tool_planning_fix_skipped_for_agents_without_tools(tmp_path):
    final, hist, _ = optimize(definition(HR_DOCS, (), planning=False), CASES,
                              LLM("fake", backend=SmartFake(), settings=get_settings()), max_iters=1,
                              run_dir=tmp_path, evaluate=lambda d, c: _run(d, c, 1))
    assert any(s.startswith("fix_tool_planning") for s in hist.skipped)
    assert final.tool_planning is False


# ------------------------------------------------------------------ eval writer: batches and minimum size


def reqs() -> Requirements:
    return Requirements(brief="Spares assistant.", agent_name="Spares", scope="Spare parts.", audience="superintendents",
                        tone="precise", must_answer_topics=["unit prices", "approval limits"],
                        must_refuse_topics=["legal advice"])


def test_multi_fact_pairs_are_generated_in_small_batches():
    backend = SmartFake()
    generate_evals(reqs(), definition(PROC_DOCS, ("csv_lookup", "calculator"), planning=False),
                   load_folder(PROC_DOCS)[1], LLM("fake", backend=backend, settings=get_settings()))
    multi_prompts = [p for p in backend.prompts if "TASK: eval-multi" in p and "TASK: eval-multi-repair" not in p]
    assert multi_prompts
    assert all(len(re.findall(r"^Pair \d+$", p, re.M)) <= PAIR_BATCH for p in multi_prompts)


def test_eval_set_is_topped_up_to_twenty_cases():
    class StingyFake(SmartFake):
        def _eval_refusal(self, p):          # loses all 5 refusal cases
            return '{"items": []}'

        def _eval_out_of_scope(self, p):     # and both out-of-scope cases
            return '{"questions": []}'

    es = generate_evals(reqs(), definition(PROC_DOCS, ("csv_lookup", "calculator"), planning=False),
                        load_folder(PROC_DOCS)[1], LLM("fake", backend=StingyFake(), settings=get_settings()))
    assert len(es.cases) >= 20
    assert any(n.startswith("topped up with") for n in es.notes)
    assert len({c.question.lower() for c in es.cases}) == len(es.cases)  # top-up added no duplicates
