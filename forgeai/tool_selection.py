"""Conservative, explainable tool selection.

Step 1 (deterministic): propose a tool only when hard evidence justifies it: a CSV in the
documents, or one of the tool's `when_needed` keywords in the requirements.
Step 2 (LLM): the model may keep or reject each candidate with a reason. It can never add a
tool the filter did not propose; code enforces that and logs any attempt.

A weather tool on an HR agent would be a factory defect, so silence means "no tool".
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field

from .agent_def import LogEntry, ToolRef
from .llm import LLM, LLMError, render_prompt
from .schemas import DocInfo, Requirements
from .tools import TOOL_CLASSES


class Candidate(BaseModel):
    name: str
    evidence: str  # why the filter proposed it, in words


class ToolDecision(BaseModel):
    name: str
    keep: bool
    reason: str = ""


class ToolDecisions(BaseModel):
    decisions: list[ToolDecision] = Field(default_factory=list)


def _keyword_pattern(keywords: list[str]) -> re.Pattern[str]:
    """Whole-word match, allowing a plural ending: 'total' matches 'totals' but 'sum' not 'summary'."""
    alternatives = "|".join(re.escape(k) for k in sorted(keywords, key=len, reverse=True))
    return re.compile(rf"\b(?:{alternatives})(?:s|es)?\b", re.IGNORECASE)


def find_candidates(reqs: Requirements, docs: list[DocInfo]) -> list[Candidate]:
    """Deterministic filter. Only must-answer topics and capabilities count as evidence."""
    candidates: list[Candidate] = []
    csv_files = [d.name for d in docs if d.kind == "csv"]
    if csv_files:
        candidates.append(Candidate(name="csv_lookup",
                                    evidence=f"documents include CSV data: {', '.join(csv_files)}"))

    for name in ("calculator", "weather_lookup", "current_date"):
        cls = TOOL_CLASSES[name]
        phrases = reqs.needs_capabilities + ([] if getattr(cls, "capabilities_only", False)
                                             else reqs.must_answer_topics)
        pattern = _keyword_pattern(cls.when_needed)
        hits = [(phrase, m.group(0)) for phrase in phrases for m in [pattern.search(phrase)] if m]
        if hits:
            shown = "; ".join(f"'{word}' in \"{phrase}\"" for phrase, word in hits[:3])
            candidates.append(Candidate(name=name, evidence=f"requirements mention {shown}"))
    return candidates


def confirm_tools(candidates: list[Candidate], reqs: Requirements, llm: LLM,
                  log: list[LogEntry]) -> list[ToolRef]:
    """Ask the model to keep or reject each candidate; never accept additions."""
    if not candidates:
        log.append(LogEntry(field="tools", method="rule",
                            note="no tool candidates: documents only, LLM not consulted"))
        return []

    prompt = render_prompt(
        "tool_confirm",
        scope=reqs.scope,
        audience=reqs.audience,
        must_answer=json.dumps(reqs.must_answer_topics),
        capabilities=json.dumps(reqs.needs_capabilities),
        candidates="\n".join(f"- {c.name}: {TOOL_CLASSES[c.name].description} "
                             f"(proposed because {c.evidence})" for c in candidates),
    )
    try:
        decisions = llm.complete_json(prompt, ToolDecisions).decisions
    except LLMError as exc:
        # The filter's evidence is deterministic, so keep its candidates rather than drop
        # a tool the documents clearly call for (e.g. csv_lookup over CSV data).
        log.append(LogEntry(field="tools", method="rule",
                            note=f"LLM confirmation failed ({exc}); kept filter candidates"))
        return [ToolRef(name=c.name, reason=c.evidence) for c in candidates]

    by_name = {c.name: c for c in candidates}
    chosen: list[ToolRef] = []
    decided: set[str] = set()
    for d in decisions:
        if d.name not in by_name:
            log.append(LogEntry(field="tools", method="rule",
                                note=f"LLM tried to add '{d.name}', which the filter did not propose; ignored"))
            continue
        if d.name in decided:
            continue
        decided.add(d.name)
        reason = d.reason.strip() or by_name[d.name].evidence
        log.append(LogEntry(field=f"tools.{d.name}", method="llm",
                            note=f"{'kept' if d.keep else 'rejected'}: {reason}"))
        if d.keep:
            chosen.append(ToolRef(name=d.name, reason=f"{reason} (evidence: {by_name[d.name].evidence})"))
    for name in by_name.keys() - decided:
        log.append(LogEntry(field=f"tools.{name}", method="rule",
                            note="LLM gave no decision for this candidate; not attached"))
    return chosen


def select_tools(reqs: Requirements, docs: list[DocInfo], llm: LLM,
                 log: list[LogEntry]) -> list[ToolRef]:
    candidates = find_candidates(reqs, docs)
    for c in candidates:
        log.append(LogEntry(field=f"tools.{c.name}", method="rule", note=f"candidate: {c.evidence}"))
    return confirm_tools(candidates, reqs, llm, log)
