"""Stage 2 generator: approved requirements + documents -> AgentDefinition (agent.yaml).

Three parts, each recorded in the definition's generation_log:
  * system prompt: written by the LLM, then checked by deterministic rules; a failed rule is
    fixed by appending a fixed standard block ("patched"), never by regenerating;
  * tools: conservative two-step selection (see tool_selection.py);
  * retrieval parameters: chosen by documented rules from document statistics.
"""

from __future__ import annotations

import hashlib
import json
import re
import statistics
from pathlib import Path

from .agent_def import (CONTRACT_KEYS, OUTPUT_CONTRACT, AgentDefinition, CreatedFrom,
                        DocsConfig, LogEntry, RetrievalConfig, ToolRef)
from .config import Settings, get_settings
from .groundability import DEMOTION_NOTE
from .intake import NoDocumentsError
from .llm import LLM, LLMError, render_prompt
from .loader import load_folder
from .schemas import Chunk, DocInfo, Requirements
from .tool_selection import select_tools

MAX_SYSTEM_PROMPT_CHARS = 6000
# A line naming a demoted topic is fine only if it also says not to answer it.
_REFUSAL_CUE = re.compile(r"\b(refus\w*|declin\w*|not covered|do not|don't|never|cannot|can't|"
                          r"must not|outside|no information)\b", re.IGNORECASE)


# ------------------------------------------------------------------ small helpers


# Shown to models as a concrete example: a small model given '"refused": "bool"' may copy it.
CONTRACT_EXAMPLE = {"answer": "...", "sources": [{"doc": "<document file name>", "quote": "<exact short snippet>"}],
                    "refused": False, "confidence": "high"}
assert set(CONTRACT_EXAMPLE) == set(OUTPUT_CONTRACT)  # keep the example in step with the contract


def contract_text() -> str:
    return json.dumps(CONTRACT_EXAMPLE, indent=2)


def requirements_sha256(reqs: Requirements) -> str:
    return hashlib.sha256(reqs.model_dump_json().encode("utf-8")).hexdigest()


def demoted_topics(reqs: Requirements) -> list[str]:
    """Refuse-list entries added by the groundability guard, without the note."""
    return [t[: -len(DEMOTION_NOTE)].strip() for t in reqs.must_refuse_topics if t.endswith(DEMOTION_NOTE)]


def make_refusal_message(reqs: Requirements) -> str:
    return (f"Sorry, I can't help with that. I can only answer questions that {reqs.agent_name}'s "
            "documents cover, and they don't cover this.")


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) or "- (none)"


# ------------------------------------------------------------------ retrieval rules


def choose_retrieval(docs: list[DocInfo], chunks: list[Chunk],
                     log: list[LogEntry]) -> tuple[DocsConfig, RetrievalConfig]:
    """Pick chunking and retrieval parameters from document statistics; first rule wins.

    R1 table-heavy (>= 50% of chunks from CSV): top_k 3; table facts come via csv_lookup.
    R2 many short docs (>= 8 text docs, median < 1500 chars): top_k 5, chunk_size 600.
    R3 default / long policy sections: chunk_size 800, overlap 150, top_k 4.
    """
    text_docs = [d for d in docs if d.kind != "csv"]
    csv_share = sum(c.doc.lower().endswith(".csv") for c in chunks) / len(chunks)

    if csv_share >= 0.5:
        rule, docs_cfg, top_k = (f"R1 table-heavy: {csv_share:.0%} of chunks are CSV rows; "
                                 "top_k 3, rely on csv_lookup for table facts"), DocsConfig(folder=""), 3
    elif len(text_docs) >= 8 and statistics.median(d.n_chars for d in text_docs) < 1500:
        rule = (f"R2 many short docs: {len(text_docs)} text docs, median "
                f"{statistics.median(d.n_chars for d in text_docs):.0f} chars; top_k 5, chunk_size 600")
        docs_cfg, top_k = DocsConfig(folder="", chunk_size=600, overlap=100), 5
    else:
        rule = (f"R3 policy sections: {len(text_docs)} text docs, {len(chunks)} chunks; "
                "chunk_size 800, overlap 150, top_k 4")
        docs_cfg, top_k = DocsConfig(folder=""), 4
    log.append(LogEntry(field="retrieval", method="rule", note=rule))
    return docs_cfg, RetrievalConfig(top_k=top_k, min_score=0.05)


# ------------------------------------------------------------------ system prompt


def fallback_system_prompt(reqs: Requirements, refusal: str) -> str:
    """Deterministic system prompt, used when the LLM's version is unusable."""
    return render_prompt("system_prompt_fallback", agent_name=reqs.agent_name, audience=reqs.audience,
                         tone=reqs.tone, scope=reqs.scope, must_answer=_bullets(reqs.must_answer_topics),
                         must_refuse=_bullets(reqs.must_refuse_topics), refusal_message=refusal,
                         output_contract=contract_text())


def _strip_wrapping(text: str) -> str:
    """Remove a code fence or 'Here is the prompt:' line some models add."""
    text = text.strip()
    fenced = re.match(r"^```[a-zA-Z]*\n(.*?)\n?```$", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    return re.sub(r"^(here is|here's)[^\n]*:\s*\n", "", text, flags=re.IGNORECASE).strip()


def answers_demoted_topic(prompt: str, topics: list[str]) -> list[str]:
    """Demoted topics mentioned outside any refusal wording.

    A mention is fine if its own line has refusal wording, or it sits under a heading or
    lead-in line ("Topics you must refuse:") that does.
    """
    bad: set[str] = set()
    section_refuses = False
    for line in prompt.splitlines():
        stripped = line.strip()
        is_header = stripped.startswith("#") or stripped.endswith(":")
        if is_header:
            section_refuses = bool(_REFUSAL_CUE.search(stripped))
        line_ok = section_refuses or bool(_REFUSAL_CUE.search(stripped))
        for topic in topics:
            if topic.lower() in stripped.lower() and not line_ok:
                bad.add(topic)
    return [t for t in topics if t in bad]


def check_and_patch(prompt: str, reqs: Requirements, refusal: str,
                    log: list[LogEntry]) -> str:
    """Apply the deterministic checks; append a standard block for each failed rule."""
    if refusal not in prompt:
        prompt += "\n" + render_prompt("patch_refusal", refusal_message=refusal)
        log.append(LogEntry(field="system_prompt", method="patched",
                            note="refusal message missing; appended standard refusal block"))
    # Quoted form only: a bare "doc" would match inside "documents".
    missing = [k for k in CONTRACT_KEYS if f'"{k}"' not in prompt]
    if missing:
        prompt += "\n" + render_prompt("patch_contract", output_contract=contract_text())
        log.append(LogEntry(field="system_prompt", method="patched",
                            note=f"output contract keys missing ({', '.join(missing)}); appended contract block"))
    leaked = answers_demoted_topic(prompt, demoted_topics(reqs))
    if leaked:
        prompt += "\n" + render_prompt("patch_demoted", demoted_topics=_bullets(leaked))
        log.append(LogEntry(field="system_prompt", method="patched",
                            note=f"demoted topics presented as answerable ({', '.join(leaked)}); "
                                 "appended do-not-answer block"))
    return prompt


def build_system_prompt(reqs: Requirements, refusal: str, llm: LLM, log: list[LogEntry]) -> str:
    prompt_in = render_prompt(
        "agent_system_prompt", agent_name=reqs.agent_name, scope=reqs.scope, audience=reqs.audience,
        tone=reqs.tone, must_answer=json.dumps(reqs.must_answer_topics),
        must_refuse=json.dumps(reqs.must_refuse_topics), refusal_message=refusal,
        output_contract=contract_text())
    try:
        draft = _strip_wrapping(llm.complete(prompt_in, temperature=0.3))
    except LLMError as exc:
        draft = ""
        log.append(LogEntry(field="system_prompt", method="rule",
                            note=f"LLM call failed ({exc}); used the standard template"))

    if draft and len(draft) > MAX_SYSTEM_PROMPT_CHARS:
        log.append(LogEntry(field="system_prompt", method="rule",
                            note=f"LLM prompt was {len(draft)} chars (cap {MAX_SYSTEM_PROMPT_CHARS}); "
                                 "used the standard template"))
        draft = ""
    if not draft:
        if not any(e.field == "system_prompt" for e in log):
            log.append(LogEntry(field="system_prompt", method="rule",
                                note="LLM returned nothing usable; used the standard template"))
        return check_and_patch(fallback_system_prompt(reqs, refusal), reqs, refusal, log)

    log.append(LogEntry(field="system_prompt", method="llm", note=f"written by {llm.model}"))
    return check_and_patch(draft, reqs, refusal, log)


# ------------------------------------------------------------------ entry point


def generate_agent(requirements: Requirements, docs_folder: str | Path, llm: LLM,
                   settings: Settings | None = None) -> AgentDefinition:
    """Build (but do not save) the agent definition."""
    settings = settings or get_settings()
    folder = Path(docs_folder).resolve()
    docs, chunks, load_warnings = load_folder(folder)
    if not chunks:
        raise NoDocumentsError(f"No usable documents in '{docs_folder}'. {' '.join(load_warnings)}")
    log: list[LogEntry] = []
    if not requirements.approved:
        # Unattended runs generate from unreviewed requirements; make that visible, don't block.
        log.append(LogEntry(field="requirements", method="rule",
                            note="requirements.approved is false; generated without human sign-off"))
    docs_cfg, retrieval = choose_retrieval(docs, chunks, log)
    docs_cfg.folder = str(folder)
    retrieval.min_score = settings.hopeless_score
    tools: list[ToolRef] = select_tools(requirements, docs, llm, log)
    refusal = make_refusal_message(requirements)
    log.append(LogEntry(field="refusal_message", method="rule", note="standard refusal wording"))
    system_prompt = build_system_prompt(requirements, refusal, llm, log)

    return AgentDefinition(
        name=requirements.agent_name,
        created_from=CreatedFrom(brief=requirements.brief,
                                 requirements_sha256=requirements_sha256(requirements)),
        system_prompt=system_prompt,
        docs=docs_cfg,
        retrieval=retrieval,
        tools=tools,
        must_answer_topics=requirements.must_answer_topics,
        must_refuse_topics=requirements.must_refuse_topics,
        refusal_message=refusal,
        generation_log=log,
    )
