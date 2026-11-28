"""AgentDefinition: everything needed to run one generated agent, stored as agent.yaml.

The file is meant to be read by people (it goes in the final report) and edited one field
at a time by the Stage 3 optimizer, via `with_changes`, which bumps the version.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator

from .tools import TOOL_NAMES

# The JSON shape every agent reply must have. Kept as data so it can be shown to the
# model verbatim and checked against the generated system prompt.
OUTPUT_CONTRACT: dict[str, Any] = {
    "answer": "str",
    "sources": [{"doc": "str", "quote": "str"}],
    "refused": "bool",
    "confidence": "high | medium | low",
}
CONTRACT_KEYS = ("answer", "sources", "doc", "quote", "refused", "confidence")


class AgentDefinitionError(ValueError):
    """agent.yaml is missing, malformed or fails validation."""


class CreatedFrom(BaseModel):
    brief: str
    requirements_sha256: str


class DocsConfig(BaseModel):
    folder: str  # relative to agent.yaml on disk; absolute while loaded in memory
    chunk_size: int = Field(800, ge=100, le=4000)
    overlap: int = Field(150, ge=0, le=1000)
    heading_split: bool = True


class RetrievalConfig(BaseModel):
    method: Literal["tfidf"] = "tfidf"
    top_k: int = Field(4, ge=1, le=10)
    min_score: float = Field(0.05, ge=0.0, le=1.0)


class ToolRef(BaseModel):
    name: str
    reason: str = Field(min_length=3)  # mandatory: it is shown in the final report

    @field_validator("name")
    @classmethod
    def _known(cls, name: str) -> str:
        if name not in TOOL_NAMES:
            raise ValueError(f"unknown tool '{name}'; available: {', '.join(TOOL_NAMES)}")
        return name


class LogEntry(BaseModel):
    field: str
    method: Literal["llm", "rule", "patched"]
    note: str


class AgentDefinition(BaseModel):
    name: str = Field(min_length=1)
    version: int = Field(1, ge=1)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    created_from: CreatedFrom
    system_prompt: str
    docs: DocsConfig
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    tools: list[ToolRef] = Field(default_factory=list)
    # Ask for a tool plan in a separate call before answering (for models that won't call tools
    # mid-answer). Off by default; the optimizer can switch it on as a tool_error fix.
    tool_planning: bool = False
    must_answer_topics: list[str] = Field(default_factory=list)
    must_refuse_topics: list[str] = Field(default_factory=list)
    refusal_message: str = Field(min_length=1)
    output_contract: dict[str, Any] = Field(default_factory=lambda: dict(OUTPUT_CONTRACT))
    generation_log: list[LogEntry] = Field(default_factory=list)

    @field_validator("system_prompt")
    @classmethod
    def _not_empty(cls, text: str) -> str:
        if not text.strip():
            raise ValueError("system_prompt is empty")
        return text

    @field_validator("tools")
    @classmethod
    def _no_duplicate_tools(cls, tools: list[ToolRef]) -> list[ToolRef]:
        names = [t.name for t in tools]
        if len(names) != len(set(names)):
            raise ValueError("a tool is listed twice")
        return tools

    @property
    def tool_names(self) -> list[str]:
        return [t.name for t in self.tools]

    # ---------------------------------------------------------------- editing

    def with_changes(self, **fields: Any) -> "AgentDefinition":
        """A re-validated copy with some fields replaced and version + 1."""
        unknown = set(fields) - set(type(self).model_fields)
        if unknown:
            raise AgentDefinitionError(f"unknown field(s): {', '.join(sorted(unknown))}")
        if "version" in fields:
            raise AgentDefinitionError("version is managed automatically")
        data = self.model_dump()
        data.update({k: v.model_dump() if isinstance(v, BaseModel) else v for k, v in fields.items()})
        data["version"] = self.version + 1
        try:
            return AgentDefinition.model_validate(data)
        except ValidationError as exc:
            raise AgentDefinitionError(f"invalid change: {exc}") from exc

    # ---------------------------------------------------------------- files

    def save(self, path: str | Path) -> Path:
        """Write YAML, storing the docs folder relative to the YAML file when possible."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.model_dump()
        data["docs"]["folder"] = _relative_to(Path(self.docs.folder), path.parent.resolve())
        path.write_text(yaml.dump(data, Dumper=_LiteralDumper, sort_keys=False, allow_unicode=True,
                                  width=100), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path) -> "AgentDefinition":
        """Read and validate agent.yaml; the docs folder must exist (resolved next to the file)."""
        path = Path(path)
        if not path.is_file():
            raise AgentDefinitionError(f"agent definition not found: {path}")
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise AgentDefinitionError(f"{path} is not valid YAML: {exc}") from exc
        if not isinstance(data, dict):
            raise AgentDefinitionError(f"{path} does not contain a YAML mapping")
        try:
            definition = cls.model_validate(data)
        except ValidationError as exc:
            raise AgentDefinitionError(f"{path} failed validation:\n{exc}") from exc
        folder = (path.parent / definition.docs.folder).resolve()
        definition.docs.folder = str(folder)
        definition.check_docs_folder()
        return definition

    def check_docs_folder(self) -> None:
        if not Path(self.docs.folder).is_dir():
            raise AgentDefinitionError(f"documents folder not found: {self.docs.folder}")


def _relative_to(folder: Path, base: Path) -> str:
    try:
        return Path(os.path.relpath(folder.resolve(), base)).as_posix()
    except ValueError:  # different drive on Windows: no relative path exists
        return folder.resolve().as_posix()


class _LiteralDumper(yaml.SafeDumper):
    """Dump multi-line strings (the system prompt) as readable `|` blocks."""


def _str_presenter(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    if "\n" in value:
        # PyYAML silently refuses block style when a line ends in spaces; trim them.
        value = "\n".join(line.rstrip() for line in value.splitlines())
        return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", value)


_LiteralDumper.add_representer(str, _str_presenter)
