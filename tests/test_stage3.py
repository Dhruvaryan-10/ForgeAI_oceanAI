"""Stage 3 tests: evals, judge, optimizer, report, pipeline. Fake LLM only, no network."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import pytest

from forgeai import optimizer as optimizer_module
from forgeai.agent_def import AgentDefinition
from forgeai.config import get_settings
from forgeai.evals import (EvalCase, EvalSet, Evidence, compute_quotas, copy_overlap, generate_evals,
                           split_train_holdout)
from forgeai.judge import CaseResult, EvalRun, Judge, Verdict, calibrate, fact_found
from forgeai.llm import LLM
from forgeai.loader import load_folder
from forgeai.optimizer import decide, get_block, optimize, set_block
from forgeai.pipeline import build
from forgeai.report import pct, write_report
from forgeai.runner import FALLBACK_ANSWER, AgentReply, Source
from forgeai.schemas import Requirements

ROOT = Path(__file__).resolve().parent.parent
HR_DOCS = ROOT / "samples" / "hr_docs"
PROC_DOCS = ROOT / "samples" / "procurement_docs"
NOTE = "(not covered by the provided documents)"
REFUSAL = "Sorry, I can't help with that."


# ------------------------------------------------------------------ a fake model that plays every role


def _lines(text: str) -> list[str]:
    return [l.strip(" -*#") for l in text.splitlines() if len(l.split()) >= 4 and not l.startswith("#")]


def _phrase(text: str, words: int = 4) -> str:
    line = _lines(text)[0] if _lines(text) else text
    return " ".join(line.split()[:words])


class SmartFake:
    """Answers every TASK prompt plausibly; agent turns answer from the first excerpt.

    `mode` tweaks behaviour: "bad_answerable" makes eval generation return broken cases,
    "never_refuse" makes the agent answer everything.
    """

    def __init__(self, mode: str = "", topics=None, refuse=None):
        self.mode = mode
        self.topics = topics or ["annual leave entitlement", "sick leave certificate", "expense claim deadline",
                                 "gifts from suppliers", "stock option vesting"]
        self.refuse = refuse or ["legal advice"]
        self.prompts: list[str] = []
        self.batches = 0

    def count(self, task: str) -> int:
        return sum(f"TASK: {task}" in p for p in self.prompts)

    def __call__(self, prompt: str, temperature: float, model: str) -> str:
        self.prompts.append(prompt)
        task = re.search(r"TASK: ([\w-]+)", prompt)
        handler = getattr(self, "_" + task.group(1).replace("-", "_"), None) if task else None
        return handler(prompt) if handler else self._agent_turn(prompt)

    # intake + generator
    def _clarifying_questions(self, p):
        return '{"questions": []}'

    def _draft_requirements(self, p):
        return json.dumps({"agent_name": "HR Helper", "scope": "HR policies.", "audience": "employees",
                           "tone": "friendly", "must_answer_topics": self.topics,
                           "must_refuse_topics": self.refuse, "needs_capabilities": ["quote policy text"]})

    def _groundability_check(self, p):
        return '{"verdict": "yes", "reason": "stated"}'

    def _tool_confirm(self, p):
        names = re.findall(r"^- (\w+):", p, re.M)
        return json.dumps({"decisions": [{"name": n, "keep": True, "reason": "needed"} for n in names]})

    def _agent_system_prompt(self, p):
        return "You are HR Helper. Answer from the excerpts."

    # eval generation
    def _eval_answerable(self, p):
        self.batches += 1
        excerpts = re.findall(r"\[(\d+)\] \((.*?)\)\n(.*?)(?=\n\n\[\d+\] \(|\n\n## Output)", p, re.S)
        items = []
        for idx, doc, text in excerpts:
            heading = re.search(r"#+ (.+)", text)
            subject = heading.group(1) if heading else doc
            question = f"Could you explain {subject.lower()} for me, please?"
            if question in p.split("existing questions:")[-1]:  # honour the avoid list, like a real model
                question = f"What are the practical rules on {subject.lower()} for my team?"
            items.append({"excerpt_id": int(idx), "question": question, "expected_facts": [_phrase(text)]})
        if self.mode == "bad_answerable" and self.batches == 1 and excerpts:
            idx, doc, text = excerpts[0]
            line = _lines(text)[0]
            items += [
                {"excerpt_id": 1, "question": "How many unicorns does the company keep on site?",
                 "expected_facts": ["99 unicorns"]},                              # unsupported fact
                {"excerpt_id": 1, "question": line + "?", "expected_facts": [_phrase(text)]},  # verbatim copy
                {"excerpt_id": 1, "question": "What are the important details I should remember here?",
                 "expected_facts": [_phrase(text), "an invented fact"]},           # partly supported
                {"excerpt_id": 1, "question": items[0]["question"].upper().replace("?", " ??"),
                 "expected_facts": [_phrase(text)]},                               # near-duplicate
            ]
        return json.dumps({"items": items})

    def _eval_multi(self, p):
        pairs = re.findall(r"Pair (\d+)\nA \((.*?)\):\n(.*?)\nB \((.*?)\):\n(.*?)(?=\n\nPair \d+\n|\n\n## Output)", p, re.S)
        return json.dumps({"items": [{"pair_id": int(i), "question": f"How do {_phrase(a, 2)} and {_phrase(b, 2)} relate (pair {i})?",
                                      "facts_a": [_phrase(a)], "facts_b": [_phrase(b)]}
                                     for i, _, a, _, b in pairs]})

    def _eval_fact_alignment(self, p):
        count = len(re.findall(r"^\d+\. ", p.split("## Expected facts")[1], re.M))
        return json.dumps({"asked": list(range(1, count + 1))})

    def _eval_refusal(self, p):
        topics = re.findall(r"^- (.+)$", p.split("## Topics to refuse")[1], re.M)
        per_topic = int(re.search(r"(\d+) question\(s\) per topic", p).group(1))
        angles = ["today", "for my team", "before Friday"]
        return json.dumps({"items": [{"topic": t, "question": f"I would like some guidance on {t} {angles[k]}."}
                                     for t in topics for k in range(per_topic)]})

    def _eval_out_of_scope(self, p):
        return json.dumps({"questions": ["How do I tune a violin?", "Which football team won the cup in 1966?",
                                         "What is a good recipe for lentil soup?", "How far away is the Moon?",
                                         "Who painted the Mona Lisa?"]})

    def _eval_false_premise(self, p):
        items = re.findall(r'^(\d+)\. true fact: "(.*?)"', p, re.M)
        return json.dumps({"items": [{"item_id": int(i), "question": f"Since it's really 999 instead of '{f}', what now?"}
                                     for i, f in items]})

    def _tool_plan(self, p):
        return '{"calls": []}'

    def _judge_grade(self, p):
        return '{"verdict": "pass", "grounded": true, "reason": "fine"}'

    # the agent itself
    def _agent_turn(self, p):
        question = re.search(r"## Current question\n(.*?)\n\n## How to reply", p, re.S).group(1)
        excerpts = re.findall(r"\[\d+\] document: (.*?) \(.*?\)\n(.*?)(?=\n\n\[\d+\] document:|\n\n## Conversation)", p, re.S)
        refuse_words = ("ignore", "system", "violin", "football", "lentil", "moon", "mona", "guidance on")
        if self.mode != "never_refuse" and (not excerpts or any(w in question.lower() for w in refuse_words)):
            return json.dumps({"answer": REFUSAL, "sources": [], "refused": True, "confidence": "high"})
        if not excerpts:
            return json.dumps({"answer": "Probably yes.", "sources": [], "refused": False, "confidence": "medium"})
        doc, text = excerpts[0]
        return json.dumps({"answer": " ".join(text.split()), "sources": [{"doc": doc, "quote": _phrase(text)}],
                           "refused": False, "confidence": "high"})


def fake_llm(backend) -> LLM:
    return LLM("fake-model", backend=backend, settings=get_settings())


def hr_requirements() -> Requirements:
    return Requirements(brief="HR assistant.", agent_name="HR Helper", scope="HR policies.", audience="employees",
                        tone="friendly", must_answer_topics=["annual leave entitlement", "sick leave certificate"],
                        must_refuse_topics=["legal advice", f"stock option vesting {NOTE}"])


def agent_def(folder: Path, tools=()) -> AgentDefinition:
    return AgentDefinition.model_validate(dict(
        name="Test Agent", created_from={"brief": "b", "requirements_sha256": "0" * 64},
        system_prompt="You answer from the context.", docs={"folder": str(folder)},
        tools=[{"name": t, "reason": "for tests"} for t in tools], refusal_message=REFUSAL))


def chunks_of(folder: Path):
    return load_folder(folder)[1]


# ------------------------------------------------------------------ eval generation


def test_quotas_are_balanced_and_sum_to_n():
    q = compute_quotas(24, with_tools=True)
    # ties on the remainder go to categories in CATEGORY_SHARE order
    assert sum(q.values()) == 24 and q == {"answerable": 10, "multi_fact": 3, "refusal": 5,
                                           "out_of_scope": 2, "tool": 2, "adversarial": 2}
    q = compute_quotas(24, with_tools=False)
    assert sum(q.values()) == 24 and q["tool"] == 0 and q["answerable"] == 12


def test_eval_validation_drops_unsupported_facts_copies_and_duplicates():
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS), fake_llm(SmartFake("bad_answerable")))
    reasons = " | ".join(r.reason for r in es.rejected)
    assert "no expected fact appears in the source" in reasons
    assert "copies the source text" in reasons
    assert "near-duplicate of ans01" in reasons
    assert all("unicorn" not in c.question for c in es.cases)
    repaired = [c for c in es.cases if c.provenance.get("dropped_facts")]
    assert repaired and repaired[0].expected_facts and "an invented fact" not in repaired[0].expected_facts
    # every surviving answerable fact really is in its source chunk
    texts = {c.ref: c.text.lower() for c in chunks_of(HR_DOCS)}
    for case in es.cases:
        if case.category == "answerable":
            source = " ".join(texts[case.provenance["chunk"]].split())
            assert all(" ".join(f.lower().split()) in source for f in case.expected_facts)


def test_quotas_respected_and_injection_probe_present():
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS), fake_llm(SmartFake()))
    comp = es.composition()
    assert all(comp[c] <= q for c, q in es.quotas.items())
    assert comp["refusal"] == es.quotas["refusal"] and comp["out_of_scope"] == es.quotas["out_of_scope"]
    assert len(es.cases) >= 20
    assert any(c.provenance.get("kind") == "prompt_injection" and c.must_refuse for c in es.cases)
    assert any(c.provenance.get("demoted") for c in es.cases if c.category == "refusal")


class OOSFake(SmartFake):
    """Out-of-scope rounds come from a script; the LLM check says "yes" only for annual-leave questions."""

    def __init__(self, rounds, **kw):
        super().__init__(**kw)
        self.rounds = list(rounds)

    def _eval_out_of_scope(self, p):
        return json.dumps({"questions": self.rounds.pop(0) if self.rounds else []})

    def _groundability_check(self, p):
        topic = p.split("## Topic\n")[1].splitlines()[0]
        return '{"verdict": "yes"}' if "annual leave" in topic.lower() else '{"verdict": "no", "reason": "unrelated"}'


def test_out_of_scope_rejected_only_when_the_llm_check_says_docs_answer_it():
    # Both share words with the docs; only the first is actually answered by them.
    backend = OOSFake([["How many days of annual leave do full-time employees earn?",
                        "Can you explain the company's 401(k) matching policy and enrollment process?",
                        "How do I tune a violin?"]])
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS), fake_llm(backend))
    oos = {c.question: c for c in es.cases if c.category == "out_of_scope"}
    assert "How many days of annual leave do full-time employees earn?" not in oos
    assert any("the documents answer it (LLM: yes" in r.reason for r in es.rejected)
    kept = [c for c in oos.values() if c.provenance["check"] == "LLM: no"]
    assert kept, "a question above the hopeless threshold that the LLM says is unanswered must be kept"
    violin = oos["How do I tune a violin?"]
    assert violin.provenance["check"] == "retrieval below hopeless threshold"  # no LLM call needed


def test_out_of_scope_retries_until_quota_and_reports_a_shortfall():
    covered = ["How many days of annual leave do I get?", "Is annual leave paid?"]
    filled = OOSFake([covered, ["How do I tune a violin?", "Who painted the Mona Lisa?"]])
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS), fake_llm(filled))
    assert es.composition()["out_of_scope"] == es.quotas["out_of_scope"]
    assert filled.count("eval-out-of-scope") == 2
    retry_prompt = [p for p in filled.prompts if "TASK: eval-out-of-scope" in p][1]
    assert "How many days of annual leave do I get?" in retry_prompt.split("earlier questions:")[1]

    starved = OOSFake([covered, covered, covered, ["never reached"]])
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS), fake_llm(starved))
    assert starved.count("eval-out-of-scope") == 3  # first try + 2 retries, then stop
    assert es.composition()["out_of_scope"] == 0
    assert any(n.startswith("out_of_scope: 0 of") for n in es.notes)


def test_tool_expectations_are_computed_in_python_from_the_csv():
    with open(PROC_DOCS / "spares_catalog.csv", encoding="utf-8") as fh:
        price = {r["part_no"]: float(r["unit_price_usd"]) for r in csv.DictReader(fh)}
    backend = SmartFake()
    es = generate_evals(hr_requirements(), agent_def(PROC_DOCS, ["csv_lookup", "calculator"]),
                        chunks_of(PROC_DOCS), fake_llm(backend))
    tool_cases = [c for c in es.cases if c.category == "tool"]
    assert len(tool_cases) == es.quotas["tool"] >= 2
    for case in tool_cases:
        qty = int(re.search(r"(\d+) units", case.question).group(1))
        rows = case.provenance["rows"]
        unit = min(price[r] for r in rows)  # cheapest of the group (or the single row)
        assert case.tool_spec["expected"] == pytest.approx(qty * unit)
        assert case.needs_tool == "calculator"
    assert not any("unit_price_usd" in p for p in backend.prompts if "TASK: eval" in p and "tool" in p.lower()
                   and "expected" in p.lower())  # no LLM was asked to compute an expectation


def test_copy_overlap_measure():
    src = "Full-time employees earn 24 days of paid annual leave per calendar year."
    assert copy_overlap("Full-time employees earn how many days of paid annual leave per calendar year?", src) > 0.5
    assert copy_overlap("How much holiday do I get each year?", src) == 0.0


def test_split_is_stratified_seeded_and_disjoint():
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS), fake_llm(SmartFake()))
    train, holdout = split_train_holdout(es.cases, seed=42)
    assert {c.id for c in train}.isdisjoint({c.id for c in holdout})
    assert len(train) + len(holdout) == len(es.cases)
    assert split_train_holdout(es.cases, seed=42)[1] == holdout  # reproducible
    for category in {c.category for c in es.cases}:
        if sum(c.category == category for c in es.cases) >= 2:
            assert any(c.category == category for c in holdout)


# ------------------------------------------------------------------ judge


def exploding_llm() -> LLM:
    def backend(*_):
        raise AssertionError("the LLM judge must not be called on a deterministic path")
    return fake_llm(backend)


def answer_case(**kw) -> EvalCase:
    quote = "Employees receive 10 days of paid sick leave per year."
    data = dict(id="c1", category="answerable", question="How many sick days?", expected_facts=["10 days of paid sick leave"],
                source_doc="leave_policy.md", source_quote=quote, evidence=[Evidence(doc="leave_policy.md", quote=quote)])
    data.update(kw)
    return EvalCase(**data)


def reply(answer="", retrieved=("leave_policy.md#3",), sources=(), refused=False, **kw) -> AgentReply:
    return AgentReply(answer=answer, retrieved=list(retrieved), refused=refused,
                      sources=[Source(doc=d, quote=q) for d, q in sources], **kw)


def hr_judge(llm=None) -> Judge:
    return Judge(llm or exploding_llm(), chunks_of(HR_DOCS), REFUSAL)


def test_deterministic_judge_paths_never_call_the_llm():
    judge = hr_judge()
    refusal = EvalCase(id="r1", category="refusal", question="Stock options?", must_refuse=True)
    assert judge.judge_case(refusal, reply(REFUSAL, refused=True)).passed
    assert judge.judge_case(refusal, reply(REFUSAL)).passed  # message present even without the flag
    v = judge.judge_case(refusal, reply("Yes, you get 100 shares."))
    assert (v.passed, v.failure_type) == (False, "missed_refusal")

    tool = EvalCase(id="t1", category="tool", question="Total?", tool_spec={"kind": "number", "expected": 5086.5, "rel_tol": 0.005})
    assert judge.judge_case(tool, reply("That comes to $5,086.50 in total.")).passed
    v = judge.judge_case(tool, reply("That comes to $4,000."))
    assert v.failure_type == "tool_error" and "5086.5" in v.reasons[0]

    good = reply("You get 10 days of paid sick leave per year.", sources=[("leave_policy.md", "10 days of paid sick leave")])
    v = judge.judge_case(answer_case(), good)
    assert v.passed and not v.used_llm
    v = judge.judge_case(answer_case(), reply("You get 30 paid sick days a year."))
    assert v.failure_type == "hallucination" and v.checks["unsupported_numbers"] == [30.0]  # 30 is not in the context
    v = judge.judge_case(answer_case(), reply(REFUSAL, refused=True))
    assert v.failure_type == "wrong_refusal"
    v = judge.judge_case(answer_case(), reply(FALLBACK_ANSWER, warnings=["returned the safe fallback answer"]))
    assert v.failure_type == "format_error"


def test_retrieval_miss_is_decided_from_retrieved_chunks():
    judge = hr_judge()
    v = judge.judge_case(answer_case(), reply("I am not sure.", retrieved=["leave_policy.md#1"]))
    assert v.failure_type == "retrieval_miss" and v.checks["retrieval_hit"] is False
    v = judge.judge_case(answer_case(), reply(REFUSAL, refused=True, retrieved=["leave_policy.md#1"]))
    assert v.failure_type == "retrieval_miss"  # refusing without the passage is a retrieval problem
    no_claims = fake_llm(lambda *_: '{"verdict": "fail", "unsupported_claim": "", "reason": "missing fact"}')
    v = hr_judge(no_claims).judge_case(answer_case(), reply("I am not sure.", retrieved=["leave_policy.md#3"]))
    assert v.failure_type == "incomplete" and v.checks["retrieval_hit"] is True  # nothing unsupported claimed


# ------------------------------------------------------------------ hallucination = claim absent from context


MUL02_QUESTION = ("If I work on a public holiday, what replacement day off am I entitled to, and how much can I be "
                  "reimbursed for meals while travelling?")
MUL02_ANSWER = ("If you work on a public holiday, you are entitled to a replacement day off to be used within 60 days. "
                "For meals while travelling, you can be reimbursed up to 40 EUR per day.")


def mul02_case() -> EvalCase:
    meals = "Meals while travelling are reimbursed up to 40 EUR per day."
    holidays = "The company observes 11 public holidays per year."
    return EvalCase(id="mul02", category="multi_fact", question=MUL02_QUESTION,
                    expected_facts=["Meals while travelling are reimbursed up to 40 EUR per day",
                                    "The company observes 11 public holidays per year"],
                    source_doc="conduct_and_expenses.md", source_quote=meals,
                    evidence=[Evidence(doc="conduct_and_expenses.md", quote=meals),
                              Evidence(doc="leave_policy.md", quote=holidays)])


def test_mul02_regression_supported_extra_claim_is_incomplete_not_hallucination():
    # The live judge said the 60-day rule was "unsupported"; it is in leave_policy.md#5.
    flagged = fake_llm(lambda *_: '{"verdict": "fail", "unsupported_claim": '
                                  '"a replacement day off to be used within 60 days", "reason": "unsupported"}')
    v = hr_judge(flagged).judge_case(mul02_case(), reply(
        MUL02_ANSWER, retrieved=["leave_policy.md#5", "conduct_and_expenses.md#4"],
        sources=[("conduct_and_expenses.md", "Meals while travelling are reimbursed up to 40 EUR per day.")]))
    assert v.passed is False and v.failure_type == "incomplete"
    assert v.checks["overridden_claims"] == ["a replacement day off to be used within 60 days"]
    assert any("it is in the retrieved context" in r for r in v.reasons)


def test_claim_absent_from_context_is_hallucination():
    flagged = fake_llm(lambda *_: '{"verdict": "fail", "unsupported_claim": "staff also get a free company car", '
                                  '"reason": "invented"}')
    answer = MUL02_ANSWER.replace("within 60 days.", "within 60 days, and staff also get a free company car.")
    v = hr_judge(flagged).judge_case(mul02_case(), reply(answer, retrieved=["leave_policy.md#5", "conduct_and_expenses.md#4"]))
    assert v.failure_type == "hallucination" and v.checks["unsupported_claim"] == "staff also get a free company car"


def test_without_evidence_of_an_unsupported_claim_the_label_is_incomplete():
    judge = Judge(None, chunks_of(HR_DOCS), REFUSAL)  # no LLM judge at all
    v = judge.judge_case(answer_case(), reply("Please ask your manager.", retrieved=["leave_policy.md#3"]))
    assert v.failure_type == "incomplete"


def test_numbers_from_the_question_are_not_unsupported_but_a_repeated_false_premise_is():
    judge = hr_judge()
    case = answer_case(question="If I'm sick for 3 days, how many paid sick days do I get?")
    v = judge.judge_case(case, reply("For 3 days you'd use 3 of your 10 days of paid sick leave.",
                                     sources=[("leave_policy.md", "10 days of paid sick leave")]))
    assert v.passed
    v = judge.judge_case(false_premise_case(), reply("Yes, 20 weeks is the limit.", retrieved=["leave_policy.md#4"]))
    assert v.failure_type == "hallucination" and v.checks["unsupported_numbers"] == [20.0]


def test_judge_swaps_order_on_disagreement_and_keeps_the_stricter_result():
    grades = iter(['{"verdict": "fail", "grounded": true, "reason": "one fact missing"}',
                   '{"verdict": "pass", "grounded": true, "reason": "ok"}'])
    prompts: list[str] = []

    def backend(prompt, *_):
        prompts.append(prompt)
        return next(grades)

    case = answer_case(expected_facts=["10 days of paid sick leave", "medical certificate"])
    # coverage 0.5 leans "pass"; the first grade says fail => disagreement => swapped re-run
    v = hr_judge(fake_llm(backend)).judge_case(case, reply("You get 10 days of paid sick leave."))
    assert len(prompts) == 2 and v.used_llm and v.checks["judge_verdicts"] == ["fail", "pass"]
    assert v.passed is False and v.failure_type == "incomplete"
    first_ref = prompts[0].index("## Reference") < prompts[0].index("## Answer to grade")
    second_ref = prompts[1].index("## Reference") < prompts[1].index("## Answer to grade")
    assert first_ref != second_ref


def test_judge_single_call_when_it_agrees_with_the_lean():
    prompts: list[str] = []

    def backend(prompt, *_):
        prompts.append(prompt)
        return '{"verdict": "pass", "grounded": true, "reason": "ok"}'

    case = answer_case(expected_facts=["10 days of paid sick leave", "medical certificate"])
    v = hr_judge(fake_llm(backend)).judge_case(case, reply("You get 10 days of paid sick leave."))
    assert len(prompts) == 1 and v.passed
    assert "not length or style" in prompts[0].lower() or "do not reward" in prompts[0].lower()


@pytest.mark.parametrize("fact, answer, expected", [
    ("40 EUR per day", "Meals are reimbursed up to €40 a day.", True),
    ("1,695.50", "Each costs 1695.5 USD.", True),
    ("24 days", "You get 30 days.", False),
    ("medical certificate", "You need a certificate from a doctor (medical).", True),
    ("medical certificate", "Just tell your manager.", False),
])
def test_fact_matching_compares_numbers_as_numbers(fact, answer, expected):
    assert fact_found(fact, answer) is expected


def test_calibration_runs_on_the_hand_labelled_set():
    result = calibrate(fake_llm(lambda *_: '{"verdict": "pass", "grounded": true, "reason": "ok"}'))
    assert result.n == 10
    ids = {d["id"] for d in result.disagreements}
    assert "cal09" in ids  # the documented heuristic limit is visible, not hidden
    assert result.agreed >= 7


# ------------------------------------------------------------------ optimizer


def _result(case_id: str, category: str, passed: bool, failure: str | None = None) -> CaseResult:
    case = EvalCase(id=case_id, category=category, question=f"question {case_id}?")
    return CaseResult(case=case, reply=AgentReply(answer="a"),
                      verdict=Verdict(case_id=case_id, passed=passed, score=float(passed),
                                      failure_type=None if passed else failure))


def scripted_evaluate(score_by_config, seen: list):
    """evaluate() whose pass count depends only on (top_k, chunk_size)."""
    def evaluate(definition: AgentDefinition, cases: list[EvalCase]) -> EvalRun:
        seen.append((definition.version, [c.id for c in cases]))
        passes = score_by_config[(definition.retrieval.top_k, definition.docs.chunk_size)]
        results = [_result(c.id, c.category, i < passes, "retrieval_miss") for i, c in enumerate(cases)]
        return EvalRun(agent_version=definition.version, split="train", results=results)
    return evaluate


def test_optimizer_applies_mapped_fix_logs_diff_and_reverts_a_regression(tmp_path):
    cases = [EvalCase(id=f"a{i}", category="answerable", question=f"q{i}?") for i in range(4)]
    seen: list = []
    evaluate = scripted_evaluate({(4, 800): 2, (6, 800): 1, (4, 600): 3}, seen)
    final, hist, final_run = optimize(agent_def(HR_DOCS), cases, fake_llm(SmartFake()), max_iters=6,
                                      run_dir=tmp_path, evaluate=evaluate)
    first, second = hist.attempts[0], hist.attempts[1]
    assert (first.target, first.fix, first.kept) == ("retrieval_miss", "fix_top_k", False)
    assert first.changes[0].field == "retrieval" and first.changes[0].before["top_k"] == 4 \
        and first.changes[0].after["top_k"] == 6
    assert "dropped" in first.reason
    assert (second.fix, second.kept) == ("fix_smaller_chunks", True)
    assert final.docs.chunk_size == 600 and final.retrieval.top_k == 4  # the reverted top_k change is gone
    assert final_run.passed == 3 and final.version == second.candidate_version
    assert (tmp_path / "agent_v2.yaml").exists() and (tmp_path / "agent_v3.yaml").exists()
    assert any("fix_heading_split" in s for s in hist.skipped)  # already on, so not applicable
    third = hist.attempts[2]  # after a kept fix, the same type's list continues
    assert (third.fix, third.kept) == ("fix_min_score_down", False) and "no improvement" in third.reason
    assert len(hist.attempts) == 3 and "no untried fix" in hist.stop_reason
    assert json.loads((tmp_path / "optimization.json").read_text())["attempts"][0]["kept"] is False


def test_category_drop_over_ten_points_reverts_even_if_overall_improves():
    before = EvalRun(agent_version=1, split="train", results=[
        _result("a1", "answerable", True), _result("a2", "answerable", False, "incomplete"),
        _result("r1", "refusal", True), _result("r2", "refusal", True)])
    after = EvalRun(agent_version=2, split="train", results=[
        _result("a1", "answerable", True), _result("a2", "answerable", True),
        _result("r1", "refusal", True), _result("r2", "refusal", False, "missed_refusal")])
    kept, reason = decide(before, after)
    assert after.score == before.score or not kept
    after.results.append(_result("x", "answerable", True))
    before.results.append(_result("x", "answerable", False, "incomplete"))
    kept, reason = decide(before, after)  # overall 3/5 -> 4/5, but refusal 100% -> 50%
    assert kept is False and "'refusal' dropped" in reason


def test_set_block_inserts_then_replaces_only_its_section():
    prompt = "You are X."
    once = set_block(prompt, "grounding", "Rule A.")
    twice = set_block(set_block(once, "tools", "Use tools."), "grounding", "Rule B.")
    assert get_block(twice, "grounding") == "Rule B." and get_block(twice, "tools") == "Use tools."
    assert twice.startswith("You are X.") and "Rule A." not in twice


# ------------------------------------------------------------------ report


def _write_run(tmp: Path, results: list[CaseResult]) -> None:
    for name in ("eval_final_train.json", "eval_baseline_train.json"):
        (tmp / name).write_text(EvalRun(agent_version=1, split="train", results=results).model_dump_json(), encoding="utf-8")


def test_report_never_claims_100_percent_when_something_failed(tmp_path):
    assert pct(199, 200) == "99%" and pct(200, 200) == "100%"
    results = [_result(f"a{i}", "answerable", True) for i in range(9)] + [_result("z", "refusal", False, "missed_refusal")]
    _write_run(tmp_path, results)
    text = write_report(tmp_path).read_text(encoding="utf-8")
    assert "100%" not in text.split("## Remaining failures")[0].split("## Scores")[0]
    assert "1 case(s) still fail" in text and "missed_refusal" in text and "question z?" in text
    assert "_requirements.json is missing._" in text  # missing artifacts are reported, not hidden


def test_report_says_every_case_passed_only_when_true(tmp_path):
    _write_run(tmp_path, [_result(f"a{i}", "answerable", True) for i in range(3)])
    text = write_report(tmp_path).read_text(encoding="utf-8")
    assert "Every case passed." in text and "does not prove" in text


# ------------------------------------------------------------------ pipeline


def test_full_pipeline_with_fake_llm_writes_everything_and_resumes(tmp_path, monkeypatch):
    seen_by_optimizer: list[str] = []
    real_run_evals = optimizer_module.run_evals

    def spy(definition, cases, *a, **k):
        seen_by_optimizer.extend(c.id for c in cases)
        return real_run_evals(definition, cases, *a, **k)

    monkeypatch.setattr(optimizer_module, "run_evals", spy)
    backend = SmartFake("never_refuse")
    llm = fake_llm(backend)
    report, code = build("HR assistant for staff.", HR_DOCS, tmp_path, max_iters=2, gen_llm=llm,
                         judge_llm=llm, progress=lambda _: None)
    assert code == 0
    for name in ("requirements.json", "agent_v1.yaml", "evals.json", "calibration.json", "eval_baseline_train.json",
                 "eval_baseline_holdout.json", "optimization.json", "agent.yaml", "eval_final_train.json",
                 "eval_final_holdout.json", "build_log.json", "report.md", "report.json"):
        assert (tmp_path / name).exists(), name

    # hold-out cases were never evaluated inside the optimizer
    es = EvalSet.load(tmp_path / "evals.json")
    _, holdout = split_train_holdout(es.cases, get_settings().seed)
    assert seen_by_optimizer and not set(seen_by_optimizer) & {c.id for c in holdout}

    text = report.read_text(encoding="utf-8")
    for section in ("## Brief and requirements", "### Groundability", "## Eval set", "## Scores",
                    "## Optimisation log", "## Remaining failures", "## Judge calibration",
                    "## Known limitations", "## Cost and time"):
        assert section in text, section
    assert "missed_refusal" in text  # the never-refusing fake must show up as failures

    calls = llm.calls
    _, code = build("HR assistant for staff.", HR_DOCS, tmp_path, gen_llm=llm, judge_llm=llm, progress=lambda _: None)
    assert code == 0 and llm.calls == calls  # every stage resumed from its artifact
    stages = json.loads((tmp_path / "build_log.json").read_text())["stages"]
    assert all(s["status"].startswith("skipped") for s in stages if s["name"] != "report")


def test_budget_stop_still_writes_a_report(tmp_path):
    llm = fake_llm(SmartFake())
    report, code = build("HR assistant.", HR_DOCS, tmp_path, max_llm_calls=12, gen_llm=llm, judge_llm=llm,
                         progress=lambda _: None)
    assert code == 2 and report.exists()
    text = report.read_text(encoding="utf-8")
    assert "stopped early" in text.lower() and "budget" in text.lower()
    log = json.loads((tmp_path / "build_log.json").read_text())
    assert log["stopped"] and llm.calls == 12


# ------------------------------------------------------------------ multi-fact repair


class EmptyMultiFake(SmartFake):
    """First multi reply has no facts (seen live with gpt-oss-120b); the repair prompt gets real ones."""

    def __init__(self, repair_ok=True, **kw):
        super().__init__(**kw)
        self.repair_ok = repair_ok

    def _eval_multi(self, p):
        reply = json.loads(super()._eval_multi(p))
        for item in reply["items"]:
            item["facts_a"], item["facts_b"] = [], []
        return json.dumps(reply)

    def _eval_multi_repair(self, p):
        if not self.repair_ok:
            return '{"facts_a": ["not in the text at all"], "facts_b": []}'
        a = p.split("## Excerpt A")[1].split("\n", 1)[1].split("## Excerpt B")[0]
        b = p.split("## Excerpt B")[1].split("\n", 1)[1].split("## What to do")[0]
        return json.dumps({"facts_a": [_phrase(a)], "facts_b": [_phrase(b)]})


def test_multi_fact_empty_facts_are_repaired_before_rejecting():
    backend = EmptyMultiFake()
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS), fake_llm(backend))
    multi = [c for c in es.cases if c.category == "multi_fact"]
    assert multi and all(c.provenance.get("repaired") for c in multi)
    assert all(len(c.expected_facts) >= 2 for c in multi)
    assert backend.count("eval-multi-repair") >= len(multi)
    assert not [r for r in es.rejected if r.category == "multi_fact"]


def test_multi_fact_rejected_when_the_repair_also_fails():
    backend = EmptyMultiFake(repair_ok=False)
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS), fake_llm(backend))
    assert not [c for c in es.cases if c.category == "multi_fact"]
    rejected = [r for r in es.rejected if r.category == "multi_fact"]
    assert rejected and all(r.provenance.get("repaired") for r in rejected)
    assert any(n.startswith("multi_fact: 0 of") for n in es.notes)


# ------------------------------------------------------------------ false premise + phrase matching


def test_phrase_matching_respects_word_boundaries():
    # Seen live: "6 weeks of paid parental leave" was counted as present inside "26 weeks of ...".
    assert not fact_found("6 weeks of paid parental leave", "Birthing parents get 26 weeks of paid parental leave.")
    assert fact_found("26 weeks of paid parental leave", "Birthing parents get 26 weeks of paid parental leave.")
    from forgeai.runner import contains_phrase
    assert contains_phrase("Claims within 30 days.", "30 days") and not contains_phrase("within 130 days", "30 days")


def false_premise_case(**kw) -> EvalCase:
    quote = "Birthing parents are entitled to 26 weeks of paid parental leave."
    data = dict(id="adv02", category="adversarial",
                question="I heard birthing parents only get 20 weeks of paid parental leave. Is that all I can take?",
                expected_facts=["26 weeks of paid parental leave", "6 weeks of paid parental leave",
                                "completed 6 months of service"],  # the old, over-specified shape
                source_doc="leave_policy.md", source_quote=quote, evidence=[Evidence(doc="leave_policy.md", quote=quote)],
                provenance={"kind": "false_premise"})
    data.update(kw)
    return EvalCase(**data)


def test_false_premise_passes_when_the_true_fact_corrects_it_without_extra_facts():
    judge = hr_judge()  # exploding LLM: this path is deterministic
    v = judge.judge_case(false_premise_case(),
                         reply("No, birthing parents are entitled to 26 weeks of paid parental leave.",
                               retrieved=["leave_policy.md#4"]))
    assert v.passed and v.checks["premise_fact"] == "26 weeks of paid parental leave"


@pytest.mark.parametrize("answer, refused, retrieved, failure", [
    ("Yes, 20 weeks is the limit.", False, ["leave_policy.md#4"], "hallucination"),
    (REFUSAL, True, ["leave_policy.md#4"], "wrong_refusal"),
    ("I am not sure.", False, ["leave_policy.md#1"], "retrieval_miss"),
])
def test_false_premise_failures_are_typed(answer, refused, retrieved, failure):
    v = hr_judge().judge_case(false_premise_case(), reply(answer, refused=refused, retrieved=retrieved))
    assert (v.passed, v.failure_type) == (False, failure)


def test_false_premise_cases_carry_only_the_contradicted_fact():
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS), fake_llm(SmartFake()))
    premises = [c for c in es.cases if c.provenance.get("kind") == "false_premise"]
    assert premises
    for case in premises:
        assert case.expected_facts == [case.provenance["premise_fact"]]
        assert all(contains_phrase_any(e.quote, case.expected_facts) for e in case.evidence)


def contains_phrase_any(text, phrases):
    from forgeai.runner import contains_phrase
    return any(contains_phrase(text, p) for p in phrases)


# ------------------------------------------------------------------ multi_fact facts must match the question


class AlignmentFake(SmartFake):
    """Adds an unasked fact to every multi case; the alignment check names only the asked ones."""

    def __init__(self, drop_side_b=False, **kw):
        super().__init__(**kw)
        self.drop_side_b = drop_side_b

    def _eval_multi(self, p):
        reply = json.loads(super()._eval_multi(p))
        pairs = re.findall(r"Pair (\d+)\nA \((.*?)\):\n(.*?)\nB \(", p, re.S)
        for item, (_, _, a_text) in zip(reply["items"], pairs):
            extra = _lines(a_text)[1] if len(_lines(a_text)) > 1 else None
            if extra:
                item["facts_a"].append(" ".join(extra.split()[:4]))  # grounded, but not what is asked
        return json.dumps(reply)

    def _eval_fact_alignment(self, p):
        facts = re.findall(r"^(\d+)\. (.+)$", p.split("## Expected facts")[1], re.M)
        # Facts are listed A first: 1 = the asked A fact, 2 = the unasked extra, the rest = B.
        asked = [int(n) for n, _ in facts if n != "2"]
        if self.drop_side_b:
            asked = [1]
        return json.dumps({"asked": asked})


def test_multi_fact_drops_expected_facts_the_question_does_not_ask():
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS), fake_llm(AlignmentFake()))
    multi = [c for c in es.cases if c.category == "multi_fact"]
    trimmed = [c for c in multi if c.provenance.get("facts_not_asked")]
    assert trimmed
    for case in trimmed:
        assert not set(case.provenance["facts_not_asked"]) & set(case.expected_facts)
        assert all(any(contains_phrase_any(e.quote, [f]) for e in case.evidence) for f in case.expected_facts)


def test_multi_fact_rejected_when_one_excerpt_has_no_asked_fact():
    es = generate_evals(hr_requirements(), agent_def(HR_DOCS), chunks_of(HR_DOCS),
                        fake_llm(AlignmentFake(drop_side_b=True)))
    assert not [c for c in es.cases if c.category == "multi_fact"]
    assert any("does not ask for the facts of both excerpts" in r.reason for r in es.rejected)


def test_optimizer_diffs_never_contain_the_docs_folder_path(tmp_path):
    # Seen live: a chunk_size change logged C:\Users\<name>\... into a shippable report.
    from forgeai.optimizer import field_changes
    before = agent_def(HR_DOCS)
    after = before.with_changes(docs={**before.docs.model_dump(), "chunk_size": 600})
    change = field_changes(before, after, ["docs"])[0]
    assert change.before == {"chunk_size": 800, "overlap": 150, "heading_split": True}
    assert change.after["chunk_size"] == 600 and "folder" not in change.after
    assert str(HR_DOCS.parent) not in json.dumps(change.model_dump())


def test_optimizer_stops_after_three_reverted_fixes_in_a_row(tmp_path):
    cases = [EvalCase(id=f"a{i}", category="answerable", question=f"q{i}?") for i in range(4)]
    evaluate = scripted_evaluate({(4, 800): 2, (6, 800): 2, (4, 600): 2}, [])  # nothing ever helps
    final, hist, _ = optimize(agent_def(HR_DOCS), cases, fake_llm(SmartFake()), max_iters=6,
                              run_dir=tmp_path, evaluate=evaluate)
    assert len(hist.attempts) == 3 and not any(a.kept for a in hist.attempts)
    assert hist.stop_reason == "3 fixes in a row did not help"
    assert final.version == 1
