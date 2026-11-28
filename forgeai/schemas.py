"""Pydantic v2 data contracts shared by every stage.

Two groups live here:
  * records that are saved to runs/ (Chunk, DocInfo, Requirements, ...)
  * small "reply" shapes that raw LLM output must pass before any code trusts it.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

# ------------------------------------------------------------------ documents


class Chunk(BaseModel):
    """One retrievable piece of a document."""

    doc: str                 # file path relative to the docs folder
    idx: int                 # position of this chunk inside its document
    text: str
    page: int | None = None  # 1-based PDF page; None for other formats

    @property
    def ref(self) -> str:
        """Short citation label such as 'leave.md#2' or 'handbook.pdf#5 p.3'."""
        return f"{self.doc}#{self.idx}" + (f" p.{self.page}" if self.page else "")


class DocInfo(BaseModel):
    """What the loader learned about one file it managed to read."""

    name: str
    kind: Literal["pdf", "txt", "md", "csv"]
    n_chars: int
    n_chunks: int
    preview: str
    columns: list[str] = Field(default_factory=list)  # CSV header; empty for other kinds


# ------------------------------------------------------------------ intake


class ClarifyingQuestion(BaseModel):
    question: str = Field(min_length=3)
    why: str = Field(min_length=3)  # which decision the answer would change


class QA(BaseModel):
    question: str
    answer: str  # "" means skipped; the model then chooses a sensible default


# ------------------------------------------------------------------ groundability

Verdict = Literal["supported", "partial", "unsupported"]


class TopicSupport(BaseModel):
    topic: str
    score: float                                        # best TF-IDF cosine for the topic
    verdict: Verdict
    evidence: list[str] = Field(default_factory=list)   # "doc#idx: snippet" lines
    note: str = ""


class GroundabilityReport(BaseModel):
    topics: list[TopicSupport]
    blocking: bool
    summary: str


# ------------------------------------------------------------------ requirements


class Requirements(BaseModel):
    """The spec every later stage builds from. A human flips `approved`."""

    brief: str
    agent_name: str
    scope: str
    audience: str
    tone: str
    must_answer_topics: list[str]
    must_refuse_topics: list[str]
    clarifications: list[QA] = Field(default_factory=list)
    # Plain-language abilities, e.g. "quote the exact policy clause". Never tool names:
    # a later stage decides which concrete tools satisfy them.
    needs_capabilities: list[str] = Field(default_factory=list)
    groundability: GroundabilityReport | None = None
    approved: bool = False


# ------------------------------------------------------------------ LLM reply shapes


def clean_str_list(values: list[str]) -> list[str]:
    """Trim items and drop blanks and case-insensitive duplicates, keeping order."""
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        value = str(value).strip()
        if value and value.lower() not in seen:
            seen.add(value.lower())
            out.append(value)
    return out


class QuestionList(BaseModel):
    questions: list[ClarifyingQuestion] = Field(default_factory=list)


class RequirementsDraft(BaseModel):
    agent_name: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    audience: str = Field(min_length=1)
    tone: str = Field(min_length=1)
    must_answer_topics: list[str] = Field(min_length=1)
    must_refuse_topics: list[str] = Field(default_factory=list)
    needs_capabilities: list[str] = Field(default_factory=list)

    @field_validator("must_answer_topics", "must_refuse_topics", "needs_capabilities")
    @classmethod
    def _tidy(cls, values: list[str]) -> list[str]:
        return clean_str_list(values)


class SupportCheck(BaseModel):
    verdict: Literal["yes", "partial", "no"]
    reason: str = ""

    @field_validator("verdict", mode="before")
    @classmethod
    def _normalise(cls, value: object) -> object:
        # Small models write "Yes", "NO.", " partial " ... accept those spellings.
        return value.strip().strip(".!").lower() if isinstance(value, str) else value
