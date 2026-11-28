"""The tool registry: exactly four tools an agent can be given."""

from __future__ import annotations

import json
from pathlib import Path

from .base import Tool, ToolError
from .calculator import Calculator
from .csv_lookup import CsvLookup
from .current_date import CurrentDate
from .weather import WeatherLookup

TOOL_CLASSES: dict[str, type[Tool]] = {
    cls.name: cls for cls in (CsvLookup, Calculator, WeatherLookup, CurrentDate)
}
TOOL_NAMES = tuple(TOOL_CLASSES)


def get_tool(name: str, docs_folder: str | Path | None = None) -> Tool:
    """A ready-to-run tool. Only csv_lookup uses the documents folder."""
    if name not in TOOL_CLASSES:
        raise ValueError(f"unknown tool '{name}'; available: {', '.join(TOOL_NAMES)}")
    return CsvLookup(docs_folder) if name == CsvLookup.name else TOOL_CLASSES[name]()


def all_tools() -> list[Tool]:
    return [get_tool(name) for name in TOOL_NAMES]


def describe_for_prompt(names: list[str]) -> str:
    """Text block listing the given tools, their purpose and argument shapes."""
    if not names:
        return "(no tools: answer from the context only)"
    lines = []
    for name in names:
        cls = TOOL_CLASSES[name]
        lines.append(f"- {cls.name}: {cls.description}\n  args: {json.dumps(cls.args_schema['properties'])}")
    return "\n".join(lines)


__all__ = ["Tool", "ToolError", "TOOL_NAMES", "get_tool", "all_tools", "describe_for_prompt"]
