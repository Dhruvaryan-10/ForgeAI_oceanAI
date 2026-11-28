"""Filter rows of a CSV that lives inside the agent's own documents folder."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from ..loader import decode_text
from .base import Tool, ToolError, require

DEFAULT_LIMIT, MAX_LIMIT = 10, 50
MAX_CELL_CHARS = 80


class CsvLookup(Tool):
    name = "csv_lookup"
    description = ("Look up rows in a CSV table from the documents, filtering by column values. "
                   "Needed when facts live in a table (catalogues, price lists, schedules).")
    when_needed = ["table lookup", "filter rows", "catalogue", "price list", "compare rows"]
    args_schema = {
        "type": "object",
        "properties": {
            "file": {"type": "string", "description": "CSV file name inside the documents folder"},
            "filters": {"type": "object", "description": (
                'column -> value. A plain string matches the whole cell (case-insensitive); '
                '{"contains": "text"} matches part of the cell.')},
            "columns": {"type": "array", "items": {"type": "string"},
                        "description": "columns to return (default: all)"},
            "limit": {"type": "integer", "description": f"max rows (default {DEFAULT_LIMIT}, max {MAX_LIMIT})"},
        },
        "required": ["file"],
    }

    def __init__(self, docs_folder: str | Path | None = None) -> None:
        self.docs_folder = Path(docs_folder).resolve() if docs_folder else None

    # ---------------------------------------------------------------- helpers

    def _safe_path(self, file: str) -> Path:
        """Resolve `file` inside the documents folder, refusing anything that escapes it."""
        if self.docs_folder is None:
            raise ToolError("no documents folder is configured for this agent.")
        raw = Path(file)
        if raw.is_absolute() or raw.drive or raw.anchor:
            raise ToolError("absolute paths are not allowed; give a file name inside the documents folder.")
        target = (self.docs_folder / raw).resolve()
        if not target.is_relative_to(self.docs_folder):  # also catches '..' and symlinks out
            raise ToolError("that path is outside the documents folder.")
        if target.suffix.lower() != ".csv":
            raise ToolError("only .csv files can be queried.")
        if not target.is_file():
            available = sorted(p.relative_to(self.docs_folder).as_posix()
                               for p in self.docs_folder.rglob("*.csv"))
            raise ToolError(f"file '{file}' not found. CSV files: {', '.join(available) or 'none'}.")
        return target

    @staticmethod
    def _match_column(name: str, header: list[str]) -> str:
        for column in header:
            if column.lower() == str(name).strip().lower():
                return column
        raise ToolError(f"unknown column '{name}'. Columns: {', '.join(header)}.")

    @staticmethod
    def _row_matches(row: dict[str, str], conditions: list[tuple[str, str, bool]]) -> bool:
        for column, wanted, partial in conditions:
            cell = (row.get(column) or "").strip().lower()
            if (wanted not in cell) if partial else (cell != wanted):
                return False
        return True

    def _conditions(self, filters: Any, header: list[str]) -> list[tuple[str, str, bool]]:
        if filters is None:
            return []
        if not isinstance(filters, dict):
            raise ToolError("'filters' must be an object of column -> value.")
        conditions = []
        for name, value in filters.items():
            column = self._match_column(name, header)
            if isinstance(value, dict):
                if "contains" not in value:
                    raise ToolError(f"filter for '{column}' must be a value or {{\"contains\": \"text\"}}.")
                conditions.append((column, str(value["contains"]).strip().lower(), True))
            else:
                conditions.append((column, str(value).strip().lower(), False))
        return conditions

    # ---------------------------------------------------------------- run

    def _run(self, args: dict[str, Any]) -> str:
        path = self._safe_path(require(args, "file", str))
        reader = csv.DictReader(io.StringIO(decode_text(path.read_bytes())))
        header = [h for h in (reader.fieldnames or []) if h]
        if not header:
            raise ToolError("the CSV has no header row.")

        conditions = self._conditions(args.get("filters"), header)
        wanted = args.get("columns") or header
        if not isinstance(wanted, list):
            raise ToolError("'columns' must be a list of column names.")
        columns = [self._match_column(c, header) for c in wanted]
        try:
            limit = max(1, min(MAX_LIMIT, int(args.get("limit", DEFAULT_LIMIT))))
        except (TypeError, ValueError):
            raise ToolError("'limit' must be a whole number.")

        matched = [row for row in reader if self._row_matches(row, conditions)]
        lines = [" | ".join(columns)]
        for row in matched[:limit]:
            lines.append(" | ".join((row.get(c) or "").strip()[:MAX_CELL_CHARS] for c in columns))
        shown = min(limit, len(matched))
        lines.append(f"{len(matched)} rows matched" + (f" (showing {shown})" if shown < len(matched) else ""))
        return "\n".join(lines)
