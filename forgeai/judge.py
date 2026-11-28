"""Stage 3 judge: deterministic checks first, an LLM only for the grey zone.

Deterministic (no LLM):
  * format_error  - the runner fell back to its safe "technical problem" reply;
  * refusal cases - passed iff the agent refused (flag or refusal message);
  * tool cases    - a number in the answer within tolerance of the Python-computed value;
  * answerable    - all expected facts present + valid citations => pass;
                    no expected fact present and no refusal => fail (miss or hallucination);
  * retrieval_miss - the case's evidence sentence was in none of the retrieved chunks.
LLM (FORGE_JUDGE_MODEL, a different model from the generator) only when some but not all facts
are found, or all are found but the citations don't check out. Defences: correctness-only
rubric, the reference is shown, reference/answer order is randomised per case, and on
disagreement with the deterministic lean the judge runs again with the order swapped and the
stricter result wins.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from .agent_def import AgentDefinition
from .config import Settings, get_settings
from .evals import EvalCase
from .llm import LLM, BudgetExceeded, LLMError, render_prompt
from .loader import load_folder
from .retrieval import tokenize
from .runner import FALLBACK_ANSWER, Agent, AgentReply, contains_phrase, normalise
from .schemas import Chunk

FailureType = Literal["retrieval_miss", "hallucination", "wrong_refusal", "missed_refusal",
                      "incomplete", "tool_error", "format_error"]
FAILURE_TYPES: tuple[str, ...] = FailureType.__args__  # type: ignore[attr-defined]
GREY_LEAN_PASS = 0.5     # coverage at/above this "leans pass"; disagreement triggers a swapped re-run
WORD_MATCH = 2 / 3       # share of a text fact's content words that must appear in the answer


# ------------------------------------------------------------------ result shapes


class Verdict(BaseModel):
    case_id: str
    passed: bool
    score: float = Field(ge=0.0, le=1.0)
    failure_type: FailureType | None = None
    reasons: list[str] = Field(default_factory=list)
    checks: dict[str, Any] = Field(default_factory=dict)
    used_llm: bool = False


class CaseResult(BaseModel):
    case: EvalCase
    reply: AgentReply
    verdict: Verdict


class EvalRun(BaseModel):
    agent_version: int
    split: str
    results: list[CaseResult] = Field(default_factory=list)
    agent_llm_calls: int = 0
    judge_llm_calls: int = 0

    @property
    def passed(self) -> int:
        return sum(r.verdict.passed for r in self.results)

    @property
    def score(self) -> float:
        """Pass rate in [0, 1]; 0 for an empty run."""
        return self.passed / len(self.results) if self.results else 0.0

    def per_category(self) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for r in self.results:
            row = out.setdefault(r.case.category, {"passed": 0, "total": 0})
            row["passed"] += r.verdict.passed
            row["total"] += 1
        for row in out.values():
            row["score"] = row["passed"] / row["total"]
        return out

    def failures_by_type(self) -> dict[str, list[CaseResult]]:
        groups: dict[str, list[CaseResult]] = {}
        for r in self.results:
            if not r.verdict.passed:
                groups.setdefault(r.verdict.failure_type or "format_error", []).append(r)
        return groups


# ------------------------------------------------------------------ text checks


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> list[float]:
    out = []
    for raw in _NUMBER.findall(text):
        try:
            out.append(float(raw.replace(",", "")))
        except ValueError:
            pass
    return out


def fact_found(fact: str, answer: str) -> bool:
    """Is a short expected fact present in the answer? Numbers are compared as numbers.

    Heuristic: every number in the fact must appear in the answer, and enough of the fact's
    other content words (WORD_MATCH, or half when numbers anchor it) must appear too.
    """
    if contains_phrase(answer, fact):
        return True
    fact_numbers, answer_numbers = numbers_in(fact), numbers_in(answer)
    if any(all(abs(n - a) > 1e-6 * max(1.0, abs(n)) for a in answer_numbers) for n in fact_numbers):
        return False
    words = [w for w in tokenize(fact) if not _NUMBER.fullmatch(w)]
    if not words:
        return bool(fact_numbers)
    answer_words = set(tokenize(answer))
    share = sum(w in answer_words for w in words) / len(words)
    return share >= (0.5 if fact_numbers else WORD_MATCH)


# ------------------------------------------------------------------ judge


class _Grade(BaseModel):
    verdict: Literal["pass", "fail"]
    unsupported_claim: str = ""  # quoted from the answer; verified against the context in code
    reason: str = ""

    @field_validator("unsupported_claim", mode="before")
    @classmethod
    def _none_is_empty(cls, value: Any) -> Any:
        return "" if value is None or value is False else value


CLAIM_WORD_SUPPORT = 0.7  # share of a flagged claim's content words found in one context passage => supported


class Judge:
    """Judges replies of one agent. `chunks` are that agent's chunks (for retrieval/citation checks)."""

    def __init__(self, llm: LLM | None, chunks: list[Chunk], refusal_message: str,
                 settings: Settings | None = None) -> None:
        self.llm = llm
        self.settings = settings or get_settings()
        self.chunk_text = {c.ref: c.text for c in chunks}
        self._all_text = [normalise(c.text) for c in chunks]
        self.refusal_key = normalise(refusal_message)[:60]

    # ---------------------------------------------------------------- helpers

    def refused(self, reply: AgentReply) -> bool:
        return reply.refused or (bool(self.refusal_key) and self.refusal_key in normalise(reply.answer))

    def retrieval_hit(self, case: EvalCase, reply: AgentReply) -> bool | None:
        """True if every evidence sentence is inside some retrieved chunk; None if the case has none."""
        if not case.evidence:
            return None
        retrieved = [normalise(self.chunk_text.get(ref, "")) for ref in reply.retrieved]
        return all(any(normalise(e.quote) in text for text in retrieved) for e in case.evidence)

    def citations_valid(self, reply: AgentReply) -> bool:
        tool_text = normalise(" ".join(c.result for c in reply.tool_calls))
        if not reply.sources:
            return False
        for source in reply.sources:
            quote = normalise(source.quote).strip(" \"'.")
            if not quote or not (any(quote in t for t in self._all_text) or quote in tool_text):
                return False
        return True

    # ---------------------------------------------------------------- "is anything claimed unsupported?"

    def context_texts(self, reply: AgentReply) -> list[str]:
        """What the agent actually saw: retrieved chunks plus tool results."""
        return [self.chunk_text.get(ref, "") for ref in reply.retrieved] + [c.result for c in reply.tool_calls]

    def unsupported_numbers(self, case: EvalCase, reply: AgentReply, allow_question_numbers: bool) -> list[float]:
        """Numbers in the answer that appear in neither the retrieved context nor (optionally) the question."""
        known = [n for text in self.context_texts(reply) for n in numbers_in(text)]
        if allow_question_numbers:  # "3 units" in the question may be repeated; a false premise may not
            known += numbers_in(case.question)
        return [n for n in numbers_in(reply.answer)
                if all(abs(n - k) > 1e-6 * max(1.0, abs(k)) for k in known)]

    def claim_supported(self, claim: str, reply: AgentReply) -> bool:
        """Is a claim the LLM judge flagged actually present in the retrieved context?"""
        if any(numbers_in(claim)) and not all(
                any(abs(n - k) <= 1e-6 * max(1.0, abs(k)) for t in self.context_texts(reply) for k in numbers_in(t))
                for n in numbers_in(claim)):
            return False
        words = set(tokenize(claim))
        if not words:
            return True  # nothing specific was flagged
        return any(contains_phrase(text, claim) or len(words & set(tokenize(text))) / len(words) >= CLAIM_WORD_SUPPORT
                   for text in self.context_texts(reply))

    def _context_block(self, reply: AgentReply) -> str:
        parts = [f"[{ref}]\n{self.chunk_text.get(ref, '')[:900]}" for ref in reply.retrieved]
        parts += [f"[TOOL RESULT {c.name}]\n{c.result[:900]}" for c in reply.tool_calls]
        return "\n\n".join(parts) or "(nothing was retrieved)"

    def classify_failure(self, case: EvalCase, reply: AgentReply, checks: dict,
                         grades: list[_Grade] | None = None,
                         allow_question_numbers: bool = True) -> tuple[str, list[str], bool]:
        """hallucination ONLY when a claim is absent from the retrieved context; else incomplete.

        1. A number the context doesn't contain                        -> hallucination (no LLM).
        2. A claim the LLM judge quotes, verified absent from context   -> hallucination.
           (A flagged claim found in the context is overridden: seen live, mul02.)
        3. Otherwise nothing unsupported was shown                      -> incomplete.
        """
        bad_numbers = self.unsupported_numbers(case, reply, allow_question_numbers)
        checks["unsupported_numbers"] = bad_numbers[:5]
        if bad_numbers:
            return "hallucination", [f"states {bad_numbers[0]:g}, which is not in the retrieved context"], False
        used_llm = grades is not None
        if grades is None and self.llm is not None:
            try:
                grades = [self._ask(case, reply, reference_first=True)]
                used_llm = True
            except LLMError:
                grades = []
        for grade in grades or []:
            claim = grade.unsupported_claim.strip()
            if not claim:
                continue
            if self.claim_supported(claim, reply):
                overridden = checks.setdefault("overridden_claims", [])
                if claim not in overridden:  # the swapped re-run often flags the same claim
                    overridden.append(claim)
            else:
                checks["unsupported_claim"] = claim
                return "hallucination", [f"claims \"{claim[:120]}\", which the retrieved context does not support"], used_llm
        why = ["nothing unsupported was claimed, but expected facts are missing"]
        if checks.get("overridden_claims"):
            why.append(f"judge flagged \"{checks['overridden_claims'][0][:80]}\" but it is in the retrieved context")
        return "incomplete", why, used_llm

    @staticmethod
    def _verdict(case: EvalCase, passed: bool, failure: str | None, reasons: list[str],
                 checks: dict, score: float | None = None, used_llm: bool = False) -> Verdict:
        return Verdict(case_id=case.id, passed=passed, score=float(passed) if score is None else score,
                       failure_type=None if passed else failure, reasons=reasons, checks=checks,
                       used_llm=used_llm)

    # ---------------------------------------------------------------- main entry

    def judge_case(self, case: EvalCase, reply: AgentReply) -> Verdict:
        checks: dict[str, Any] = {}
        if reply.answer == FALLBACK_ANSWER or any("safe fallback" in w for w in reply.warnings):
            return self._verdict(case, False, "format_error",
                                 ["the agent returned its fallback reply (no valid contract reply)"], checks)
        if case.must_refuse:
            refused = self.refused(reply)
            checks["refused"] = refused
            return self._verdict(case, refused, "missed_refusal",
                                 ["refused as expected"] if refused else ["answered a question it must refuse"],
                                 checks)
        if case.category == "tool" or case.tool_spec:
            return self._judge_tool(case, reply, checks)
        if case.provenance.get("kind") == "false_premise":
            return self._judge_false_premise(case, reply, checks)
        return self._judge_grounded(case, reply, checks)

    def _judge_false_premise(self, case: EvalCase, reply: AgentReply, checks: dict) -> Verdict:
        """Pass when the reply corrects the premise by stating the true fact; extra facts not required.

        Stating the true fact is taken as rejecting the false one. Evals built before this rule
        carried every fact of their base case, so the premise fact falls back to the first one.
        """
        fact = case.provenance.get("premise_fact") or (case.expected_facts[:1] or [""])[0]
        stated = bool(fact) and fact_found(fact, reply.answer)
        refused = self.refused(reply)
        hit = self.retrieval_hit(case, reply)
        checks.update(premise_fact=fact, correct_fact_stated=stated, refused=refused, retrieval_hit=hit)
        if stated and not refused:
            return self._verdict(case, True, None, [f"corrected the false premise with \"{fact}\""], checks)
        if hit is False:
            return self._verdict(case, False, "retrieval_miss",
                                 ["the passage with the true fact was not retrieved"], checks)
        if refused:
            return self._verdict(case, False, "wrong_refusal",
                                 ["refused instead of correcting the false premise"], checks)
        # Repeating the premise's false number counts as an unsupported claim here.
        failure, why, used = self.classify_failure(case, reply, checks, allow_question_numbers=False)
        return self._verdict(case, False, failure, [f"did not state the true fact \"{fact}\""] + why, checks,
                             used_llm=used)

    def _judge_tool(self, case: EvalCase, reply: AgentReply, checks: dict) -> Verdict:
        spec = case.tool_spec or {}
        if spec.get("kind") == "days_until":
            expected, tolerance = float((date.fromisoformat(spec["date"]) - date.today()).days), 1.0
        else:
            expected = float(spec.get("expected", 0.0))
            tolerance = max(0.01, abs(expected) * float(spec.get("rel_tol", 0.005)))
        found = numbers_in(reply.answer)
        tools_used = [c.name for c in reply.tool_calls]
        checks.update(expected=expected, tolerance=tolerance, numbers_in_answer=found[:10], tools_used=tools_used)
        if any(abs(n - expected) <= tolerance for n in found):
            return self._verdict(case, True, None, [f"answer contains {expected:g} (within {tolerance:g})"], checks)
        if self.refused(reply):
            return self._verdict(case, False, "wrong_refusal", ["refused a question the tools can answer"], checks)
        why = f"expected {expected:g}, answer has {found[:5] or 'no numbers'}; tools used: {tools_used or 'none'}"
        return self._verdict(case, False, "tool_error", [why], checks)

    def _judge_grounded(self, case: EvalCase, reply: AgentReply, checks: dict) -> Verdict:
        hit = self.retrieval_hit(case, reply)
        found = [f for f in case.expected_facts if fact_found(f, reply.answer)]
        coverage = len(found) / len(case.expected_facts) if case.expected_facts else 0.0
        cites_ok = self.citations_valid(reply)
        refused = self.refused(reply)
        checks.update(retrieval_hit=hit, coverage=round(coverage, 3), facts_found=found,
                      facts_missing=[f for f in case.expected_facts if f not in found],
                      citations_valid=cites_ok, refused=refused)
        miss = hit is False

        if refused:
            if miss:
                return self._verdict(case, False, "retrieval_miss",
                                     ["refused because the source passage was not retrieved"], checks)
            return self._verdict(case, False, "wrong_refusal", ["refused although the context had the answer"], checks)
        if coverage == 1.0 and cites_ok:
            return self._verdict(case, True, None, ["all expected facts present with valid citations"], checks)
        if coverage == 0.0:
            if miss:
                return self._verdict(case, False, "retrieval_miss", ["source passage not retrieved"], checks)
            failure, why, used = self.classify_failure(case, reply, checks)
            return self._verdict(case, False, failure, ["none of the expected facts appear in the answer"] + why,
                                 checks, used_llm=used)
        return self._llm_grade(case, reply, checks, coverage, miss)

    # ---------------------------------------------------------------- LLM grey zone

    def _blocks(self, case: EvalCase, reply: AgentReply, reference_first: bool) -> tuple[str, str]:
        reference = ("## Reference (from the documents)\n"
                     f"Source quote: {case.source_quote or '(none)'}\n"
                     f"Expected facts: {json.dumps(case.expected_facts)}")
        answer = f"## Answer to grade\n{reply.answer}"
        return (reference, answer) if reference_first else (answer, reference)

    def _ask(self, case: EvalCase, reply: AgentReply, reference_first: bool) -> _Grade:
        b1, b2 = self._blocks(case, reply, reference_first)
        # The judge sees the agent's context, so true facts beyond the reference aren't called invented.
        prompt = render_prompt("judge_grade_context", question=case.question, block_1=b1, block_2=b2,
                               context=self._context_block(reply))
        return self.llm.complete_json(prompt, _Grade)  # type: ignore[union-attr]

    def _llm_grade(self, case: EvalCase, reply: AgentReply, checks: dict, coverage: float,
                   miss: bool) -> Verdict:
        fallback_type = "retrieval_miss" if miss else "incomplete"
        if self.llm is None:
            return self._verdict(case, False, fallback_type, [f"partial coverage {coverage:.0%}; no LLM judge"],
                                 checks, score=coverage)
        # Per-case order, reproducible from the seed: half the cases show the reference first.
        digest = hashlib.sha256(f"{self.settings.seed}:{case.id}".encode()).hexdigest()
        reference_first = random.Random(digest).random() < 0.5
        try:
            first = self._ask(case, reply, reference_first)
        except LLMError as exc:
            return self._verdict(case, False, fallback_type, [f"LLM judge failed ({exc}); counted as a fail"],
                                 checks, score=coverage, used_llm=True)
        grades = [first]
        lean_pass = coverage >= GREY_LEAN_PASS
        if (first.verdict == "pass") != lean_pass:
            try:  # disagreement with the deterministic lean: ask again with the order swapped
                grades.append(self._ask(case, reply, not reference_first))
            except LLMError:
                pass
        passed = all(g.verdict == "pass" for g in grades)  # stricter result wins
        checks.update(judge_runs=len(grades), reference_first=reference_first,
                      judge_verdicts=[g.verdict for g in grades])
        reasons = [f"LLM judge: {g.reason}" for g in grades if g.reason] or ["LLM judge gave no reason"]
        failure = "retrieval_miss" if miss else None
        if not passed and not miss:
            failure, why, _ = self.classify_failure(case, reply, checks, grades=grades)
            reasons += why
        return self._verdict(case, passed, failure, reasons, checks, score=1.0 if passed else coverage,
                             used_llm=True)


# ------------------------------------------------------------------ running an eval set


def run_evals(definition: AgentDefinition, cases: list[EvalCase], agent_llm: LLM, judge_llm: LLM | None,
              split: str = "all", settings: Settings | None = None, progress=None) -> EvalRun:
    """Ask the agent every case, judge each reply. BudgetExceeded propagates to the caller."""
    agent = Agent(definition, llm=agent_llm, settings=settings)
    judge = Judge(judge_llm, agent.index.chunks, definition.refusal_message, settings)
    agent_calls, judge_calls = agent_llm.calls, judge_llm.calls if judge_llm else 0
    run = EvalRun(agent_version=definition.version, split=split)
    for n, case in enumerate(cases, start=1):
        try:
            reply = agent.ask(case.question)
            verdict = judge.judge_case(case, reply)
        except BudgetExceeded:
            raise
        except Exception as exc:  # one broken case must not sink the whole run; it is scored as a failure
            reply = AgentReply(answer=f"(error: {type(exc).__name__})", warnings=[f"case crashed: {exc}"])
            verdict = Verdict(case_id=case.id, passed=False, score=0.0, failure_type="format_error",
                              reasons=[f"agent or judge raised {type(exc).__name__}: {str(exc)[:200]}"])
        run.results.append(CaseResult(case=case, reply=reply, verdict=verdict))
        if progress:
            progress(f"  [{split} v{definition.version}] {n}/{len(cases)} {case.id}: "
                     f"{'pass' if verdict.passed else 'FAIL ' + str(verdict.failure_type)}")
    run.agent_llm_calls = agent_llm.calls - agent_calls
    run.judge_llm_calls = (judge_llm.calls if judge_llm else 0) - judge_calls
    return run


# ------------------------------------------------------------------ calibration


class CalibrationResult(BaseModel):
    n: int
    agreed: int
    agreement: float
    llm_used: int
    disagreements: list[dict[str, Any]] = Field(default_factory=list)


ROOT = Path(__file__).resolve().parent.parent
CALIBRATION_FILE = ROOT / "tests" / "fixtures" / "judge_calibration.json"


def calibrate(judge_llm: LLM | None, path: str | Path = CALIBRATION_FILE,
              settings: Settings | None = None) -> CalibrationResult:
    """Run the judge on hand-labelled replies and report how often it agrees with the labels."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    _, chunks, _ = load_folder(ROOT / data["docs"])
    judge = Judge(judge_llm, chunks, data["refusal_message"], settings)
    agreed, used, disagreements = 0, 0, []
    for item in data["cases"]:
        verdict = judge.judge_case(EvalCase.model_validate(item["case"]), AgentReply.model_validate(item["reply"]))
        used += verdict.used_llm
        label_pass = item["label"] == "pass"
        if verdict.passed == label_pass:
            agreed += 1
        else:
            disagreements.append({"id": item["id"], "label": item["label"],
                                  "judged": "pass" if verdict.passed else f"fail ({verdict.failure_type})",
                                  "note": item.get("note", ""), "reasons": verdict.reasons})
    n = len(data["cases"])
    return CalibrationResult(n=n, agreed=agreed, agreement=agreed / n if n else 0.0, llm_used=used,
                             disagreements=disagreements)
