"""Shared shape for every agent tool.

A tool is called with arguments chosen by a (possibly confused) small model, so `run`
must never raise: any problem comes back as a string starting with "ERROR:", which the
runner feeds to the model like any other tool result.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar

log = logging.getLogger(__name__)


class ToolError(Exception):
    """Raised inside a tool to return a clean "ERROR: ..." message to the model."""


class Tool:
    name: ClassVar[str]
    description: ClassVar[str]          # one line: what it does and when an agent needs it
    when_needed: ClassVar[list[str]]    # capability keywords that justify attaching it
    args_schema: ClassVar[dict[str, Any]]

    def run(self, args: Any) -> str:
        """Run with model-supplied args. Always returns text; never raises."""
        if args is None:
            args = {}
        if not isinstance(args, dict):
            return f"ERROR: {self.name} expects a JSON object of arguments, got {type(args).__name__}."
        try:
            return self._run(args)
        except ToolError as exc:
            return f"ERROR: {exc}"
        except Exception as exc:  # last line of defence: a tool bug must not crash a chat turn
            log.exception("tool %s failed", self.name)
            return f"ERROR: {self.name} failed unexpectedly ({type(exc).__name__})."

    def _run(self, args: dict[str, Any]) -> str:
        raise NotImplementedError


def require(args: dict[str, Any], key: str, kind: type | tuple[type, ...]) -> Any:
    """Fetch a required argument and check its type, or raise ToolError."""
    if key not in args:
        raise ToolError(f"missing required argument '{key}'.")
    value = args[key]
    if not isinstance(value, kind) or isinstance(value, bool) and bool not in _as_tuple(kind):
        raise ToolError(f"argument '{key}' has the wrong type ({type(value).__name__}).")
    return value


def _as_tuple(kind: type | tuple[type, ...]) -> tuple[type, ...]:
    return kind if isinstance(kind, tuple) else (kind,)
