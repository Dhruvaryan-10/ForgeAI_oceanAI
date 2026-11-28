"""The groundability guard: can the documents actually answer each must-answer topic?

Two independent signals per topic:
  (a) deterministic: the best TF-IDF retrieval score for the topic;
  (b) model-based: an LLM reads the top excerpts and says yes / partial / no.

A topic is "supported" only when both agree. Unsupported topics are moved from
must_answer to must_refuse, so a later agent is told to decline instead of inventing an
answer the documents cannot back up.
"""

from __future__ import annotations

from .config import Settings, get_settings
from .llm import LLM, LLMError, render_prompt
from .retrieval import Retriever
from .schemas import (Chunk, GroundabilityReport, Requirements, SupportCheck,
                      TopicSupport, clean_str_list)

EVIDENCE_SNIPPET_CHARS = 160
EXCERPT_CHARS = 900


def _evidence(hits: list[tuple[Chunk, float]]) -> list[str]:
    return [f"{chunk.ref} ({score:.2f}): {' '.join(chunk.text.split())[:EVIDENCE_SNIPPET_CHARS]}"
            for chunk, score in hits]


def _excerpts(hits: list[tuple[Chunk, float]]) -> str:
    return "\n\n".join(f"[{n}] ({chunk.ref})\n{chunk.text[:EXCERPT_CHARS]}"
                       for n, (chunk, _) in enumerate(hits, start=1))


def combine_signals(score: float, llm_verdict: str | None, settings: Settings) -> tuple[str, str]:
    """Merge the retrieval score and the LLM verdict into (verdict, note).

    `llm_verdict` is None when the LLM check failed, in which case the retrieval score is
    the only evidence and "supported" is impossible (it needs two agreeing signals).
    """
    strong = score >= settings.supported_score
    if llm_verdict is None:
        if strong:
            return "partial", "LLM check failed; strong retrieval match only, not confirmed."
        return "unsupported", "LLM check failed; retrieval match too weak to rely on alone."
    if llm_verdict == "no":
        return "unsupported", "Retrieved excerpts do not answer this topic (LLM: no)."
    if llm_verdict == "yes" and strong:
        return "supported", "Strong retrieval match and LLM confirms the excerpts answer it."
    if llm_verdict == "yes":
        return "partial", "LLM says yes, but the retrieval match is weak."
    return "partial", "LLM says the excerpts only partly answer this topic."


# Words that name a *kind* of document rather than its subject. "harassment policy" should
# match text about harassment even if the word "policy" never appears in it.
GENERIC_TOPIC_WORDS = {"policy", "policies", "process", "procedure", "rules", "guidelines",
                       "information", "details", "submission"}


def strip_generic(topic: str) -> str:
    """The topic without generic words; "" if nothing specific is left."""
    return " ".join(w for w in topic.split() if w.lower().strip(",.;:") not in GENERIC_TOPIC_WORDS)


def search_topic(topic: str, index: Retriever, k: int) -> list[tuple[Chunk, float]]:
    """Retrieve for the full topic and for its stripped form; keep whichever scores higher."""
    hits = index.search(topic, k=k)
    stripped = strip_generic(topic)
    if stripped and stripped != topic:
        alt = index.search(stripped, k=k)
        if alt and (not hits or alt[0][1] > hits[0][1]):
            hits = alt
    return hits


def assess_topic(topic: str, index: Retriever, llm: LLM, settings: Settings) -> TopicSupport:
    """Score one topic with both signals."""
    hits = search_topic(topic, index, settings.top_k)
    score = round(hits[0][1], 4) if hits else 0.0
    evidence = _evidence(hits)

    if score < settings.hopeless_score:
        # No meaningful word overlap at all: asking the model would only invite a guess.
        return TopicSupport(topic=topic, score=score, verdict="unsupported", evidence=evidence,
                            note=f"Best retrieval score {score:.2f} is below the hopeless "
                                 f"threshold {settings.hopeless_score:.2f}; LLM not consulted.")

    prompt = render_prompt("groundability_check", topic=topic, excerpts=_excerpts(hits))
    try:
        check = llm.complete_json(prompt, SupportCheck)
        llm_verdict, reason = check.verdict, check.reason.strip()
    except LLMError as exc:
        llm_verdict, reason = None, str(exc)[:200]

    verdict, note = combine_signals(score, llm_verdict, settings)
    if reason:
        note = f"{note} ({'reason' if llm_verdict else 'error'}: {reason})"
    return TopicSupport(topic=topic, score=score, verdict=verdict, evidence=evidence, note=note)


def check_groundability(topics: list[str], index: Retriever, llm: LLM,
                        settings: Settings | None = None) -> GroundabilityReport:
    """Assess every topic and decide whether the run should be blocked."""
    settings = settings or get_settings()
    results = [assess_topic(t, index, llm, settings) for t in topics]
    n_unsupported = sum(r.verdict == "unsupported" for r in results)
    n_partial = sum(r.verdict == "partial" for r in results)
    n_supported = len(results) - n_unsupported - n_partial
    # Zero topics also blocks: there is nothing grounded to build an agent around.
    blocking = not results or 2 * n_unsupported >= len(results)
    summary = (f"{n_supported} supported, {n_partial} partial, {n_unsupported} unsupported "
               f"out of {len(results)} topics.")
    if blocking:
        summary += " BLOCKING: the documents do not cover enough of the brief."
    return GroundabilityReport(topics=results, blocking=blocking, summary=summary)


def apply_groundability(reqs: Requirements, index: Retriever, llm: LLM,
                        settings: Settings | None = None) -> tuple[Requirements, list[str]]:
    """Run the guard, demote unsupported topics, and return (updated requirements, warnings)."""
    report = check_groundability(reqs.must_answer_topics, index, llm, settings)
    unsupported = [r.topic for r in report.topics if r.verdict == "unsupported"]

    warnings: list[str] = []
    for r in report.topics:
        if r.verdict == "unsupported":
            warnings.append(f"Topic '{r.topic}' is not supported by the documents "
                            f"(score {r.score:.2f}); moved to must-refuse. {r.note}")
        elif r.verdict == "partial":
            warnings.append(f"Topic '{r.topic}' is only partially supported "
                            f"(score {r.score:.2f}). {r.note}")
        if "LLM check failed" in r.note:
            warnings.append(f"Groundability LLM check failed for '{r.topic}'; used retrieval score only.")
    if report.blocking:
        warnings.append(f"BLOCKING: {len(unsupported)} of {len(report.topics)} must-answer topics "
                        "are unsupported. Add documents or narrow the brief before continuing.")

    answer = [t for t in reqs.must_answer_topics if t not in unsupported]
    demoted = {t.lower() for t in unsupported}
    # Drop any plain copy the model already listed, then add the annotated entry once.
    refuse = [t for t in reqs.must_refuse_topics if t.lower() not in demoted]
    refuse += [f"{t} {DEMOTION_NOTE}" for t in unsupported]

    updated = reqs.model_copy(update={
        "scope": build_scope(answer),
        "must_answer_topics": answer,
        "must_refuse_topics": clean_str_list(refuse),
        "groundability": report,
    })
    return updated, warnings


DEMOTION_NOTE = "(not covered by the provided documents)"


def build_scope(answer_topics: list[str]) -> str:
    """Deterministic scope built only from topics that survived the guard.

    The model's draft scope is free text that can still name demoted topics, and asking a
    small model to rewrite it could reintroduce them, so we rebuild it from the list.
    """
    if not answer_topics:
        return "No topics are covered by the provided documents; the assistant should decline all questions."
    if len(answer_topics) == 1:
        listed = answer_topics[0]
    elif any(" and " in t for t in answer_topics):
        # "conduct and expenses and leave policy" is ambiguous; semicolons keep topics apart.
        listed = "; ".join(answer_topics)
    else:
        listed = ", ".join(answer_topics[:-1]) + " and " + answer_topics[-1]
    return (f"Answers questions about {listed}, using only the provided documents. "
            "Anything the documents do not cover is out of scope.")
