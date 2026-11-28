"""Stage 1 intake: brief + documents -> clarifying questions -> draft requirements -> guard.

The flow:
  1. load the documents and build short previews of them;
  2. the model proposes up to MAX_CLARIFYING_QUESTIONS questions (cap enforced here);
  3. `answer_fn` answers each one (a human at the CLI, or "" in unattended mode);
  4. the model drafts the requirements;
  5. the groundability guard checks every must-answer topic against the documents.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from .config import MAX_CLARIFYING_QUESTIONS, Settings, get_settings
from .groundability import apply_groundability
from .llm import LLM, LLMError, render_prompt
from .loader import load_folder
from .retrieval import Index
from .schemas import (QA, ClarifyingQuestion, DocInfo, QuestionList, Requirements,
                      RequirementsDraft, clean_str_list)

# Receives a question, returns the answer. "" means "no answer, pick a sensible default".
AnswerFn = Callable[[ClarifyingQuestion], str]

MIN_TOPICS, MAX_TOPICS = 4, 10
# Looks like a function or tool identifier (search_docs, lookup(), getPolicy) rather than prose.
_TOOLISH = re.compile(r"^\w+\(\)$|^[a-z]+(?:_[a-z0-9]+)+$|^[a-z]+(?:[A-Z][a-z0-9]+)+$")


class NoDocumentsError(ValueError):
    """The documents folder exists but nothing in it could be used."""


def unattended_answers(_: ClarifyingQuestion) -> str:
    """answer_fn for --auto mode: never answers, so the model chooses defaults."""
    return ""


# ------------------------------------------------------------------ helpers


def format_previews(docs: list[DocInfo]) -> str:
    lines = []
    for d in docs:
        cols = f" columns: {', '.join(d.columns)};" if d.columns else ""
        lines.append(f"- {d.name} ({d.kind}, {d.n_chars} chars;{cols}) preview: {d.preview}")
    return "\n".join(lines)


def format_clarifications(clarifications: list[QA]) -> str:
    if not clarifications:
        return "(no clarifying questions were asked)"
    return "\n".join(
        f"Q: {qa.question}\nA: {qa.answer or '(no answer given: choose a sensible default)'}"
        for qa in clarifications)


# Topics must be subjects the documents describe. An action ("compare supplier prices",
# "catalog search") is a capability: the groundability guard checks topics against document
# text, and no document "discusses" searching, so action topics get wrongly demoted.
_LEADING_ACTION = re.compile(
    r"^(?:look(?:ing)?[ -]up|lookup|search(?:ing)?|find(?:ing)?|compar(?:e|ing)|check(?:ing)?|"
    r"calculat(?:e|ing))\b\s*(?:(?:for|up|the|a|an|of)\b\s*)*", re.IGNORECASE)
_TRAILING_ACTION = re.compile(r"\s+(?:search(?:es)?|look-?ups?|comparisons?|calculations?|checks?|finder)$",
                              re.IGNORECASE)


def subjectify_topics(topics: list[str], capabilities: list[str],
                      warnings: list[str]) -> tuple[list[str], list[str]]:
    """Rewrite action-style topics into their subject; move the action to capabilities.

    "compare supplier prices" -> topic "supplier prices", capability "compare supplier prices".
    "catalog search"          -> topic "catalog",         capability "catalog search".
    A topic with nothing left after removing the action is dropped from the topics.
    """
    out_topics: list[str] = []
    caps = list(capabilities)
    for topic in topics:
        subject = _TRAILING_ACTION.sub("", _LEADING_ACTION.sub("", topic)).strip(" ,.-")
        if subject == topic:
            out_topics.append(topic)
            continue
        if topic.lower() not in (c.lower() for c in caps):
            caps.append(topic)
        if subject:
            out_topics.append(subject)
            warnings.append(f"Topic '{topic}' is an action, not a subject; rewritten as '{subject}' "
                            "(the action was added to capabilities).")
        else:
            warnings.append(f"Topic '{topic}' is an action with no subject; moved to capabilities.")
    return clean_str_list(out_topics), caps


def _tidy_capabilities(capabilities: list[str], warnings: list[str]) -> list[str]:
    """Capabilities must be plain language, never tool names. Rewrite any that slip through."""
    out = []
    for cap in capabilities:
        if _TOOLISH.match(cap):
            words = re.sub(r"([a-z])([A-Z])", r"\1 \2", cap.replace("()", "")).replace("_", " ").lower()
            warnings.append(f"Capability '{cap}' looked like a tool name; rewritten as '{words}'.")
            cap = words
        out.append(cap)
    return out


# ------------------------------------------------------------------ steps


def propose_questions(brief: str, previews: str, llm: LLM,
                      warnings: list[str]) -> list[ClarifyingQuestion]:
    """Ask the model for clarifying questions; enforce the hard cap in code."""
    prompt = render_prompt("clarify_questions", brief=brief, doc_previews=previews,
                           max_questions=MAX_CLARIFYING_QUESTIONS)
    try:
        proposed = llm.complete_json(prompt, QuestionList).questions
    except LLMError as exc:
        # Questions are a nice-to-have; drafting can still proceed from the brief alone.
        warnings.append(f"Could not get clarifying questions from the model; continuing without them ({exc}).")
        return []

    unique: list[ClarifyingQuestion] = []
    seen: set[str] = set()
    for q in proposed:
        key = q.question.strip().lower()
        if key not in seen:
            seen.add(key)
            unique.append(q)
    if len(unique) > MAX_CLARIFYING_QUESTIONS:
        warnings.append(f"Model proposed {len(unique)} clarifying questions; "
                        f"kept the first {MAX_CLARIFYING_QUESTIONS}.")
    return unique[:MAX_CLARIFYING_QUESTIONS]


def draft_requirements(brief: str, previews: str, clarifications: list[QA], llm: LLM,
                       warnings: list[str]) -> Requirements:
    """Ask the model for the requirements draft and normalise it."""
    prompt = render_prompt("draft_requirements", brief=brief, doc_previews=previews,
                           clarifications=format_clarifications(clarifications),
                           min_topics=MIN_TOPICS, max_topics=MAX_TOPICS)
    draft = llm.complete_json(prompt, RequirementsDraft)  # no fallback: nothing to build without it

    topics, capabilities = subjectify_topics(draft.must_answer_topics, draft.needs_capabilities, warnings)
    if len(topics) > MAX_TOPICS:
        warnings.append(f"Model listed {len(topics)} must-answer topics; kept the first {MAX_TOPICS}.")
        topics = topics[:MAX_TOPICS]
    elif len(topics) < MIN_TOPICS:
        warnings.append(f"Only {len(topics)} must-answer topics were drafted (expected {MIN_TOPICS}-{MAX_TOPICS}).")
    answer_keys = {t.lower() for t in topics}
    refuse = [t for t in draft.must_refuse_topics if t.lower() not in answer_keys]

    return Requirements(
        brief=brief,
        agent_name=draft.agent_name.strip(),
        scope=draft.scope.strip(),
        audience=draft.audience.strip(),
        tone=draft.tone.strip(),
        must_answer_topics=topics,
        must_refuse_topics=refuse,
        clarifications=clarifications,
        needs_capabilities=_tidy_capabilities(capabilities, warnings),
    )


def run_intake(brief: str, folder: str | Path, llm: LLM, answer_fn: AnswerFn = unattended_answers,
               settings: Settings | None = None) -> tuple[Requirements, list[str]]:
    """Run the whole of Stage 1. Returns (requirements, warnings); requirements.approved is False."""
    settings = settings or get_settings()
    brief = brief.strip()
    if not brief:
        raise ValueError("The brief is empty; describe the agent you want in a paragraph.")

    docs, chunks, warnings = load_folder(folder)
    if not chunks:
        details = " ".join(warnings) or "no files found."
        raise NoDocumentsError(f"No usable documents in '{folder}'. {details}")
    previews = format_previews(docs)

    questions = propose_questions(brief, previews, llm, warnings)
    clarifications = [QA(question=q.question, answer=(answer_fn(q) or "").strip()) for q in questions]

    reqs = draft_requirements(brief, previews, clarifications, llm, warnings)
    reqs, guard_warnings = apply_groundability(reqs, Index(chunks), llm, settings)
    return reqs, warnings + guard_warnings
