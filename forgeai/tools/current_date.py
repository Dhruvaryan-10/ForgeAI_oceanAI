"""Today's date, and optionally how many days until another date."""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from .base import Tool, ToolError


class CurrentDate(Tool):
    name = "current_date"
    description = ("Today's date, weekday and ISO week, and the number of days until a given date. "
                   "Needed for deadlines, expiry dates and 'how long until' questions.")
    # Only phrases that need TODAY's date. "deadline" or "expiry" alone is a fact the documents
    # state (e.g. "use carried-over days by 31 March") and needs no clock.
    when_needed = ["today", "today's date", "current date", "days until", "days left", "days remaining",
                   "days since", "overdue", "how long ago", "how long until"]
    # Evidence must come from needs_capabilities, not must-answer topics: a topic only says
    # what the documents cover, a capability says what the agent must compute.
    capabilities_only = True
    args_schema = {
        "type": "object",
        "properties": {"days_until": {"type": "string", "description": "optional target date YYYY-MM-DD"}},
        "required": [],
    }

    def __init__(self, today: Callable[[], date] = date.today) -> None:
        self._today = today  # injectable so tests don't depend on the real calendar

    def _run(self, args: dict[str, Any]) -> str:
        today = self._today()
        iso = today.isocalendar()
        text = f"Today is {today.isoformat()} ({today.strftime('%A')}), ISO week {iso.week} of {iso.year}."
        target_raw = args.get("days_until")
        if target_raw in (None, ""):
            return text
        try:
            target = date.fromisoformat(str(target_raw).strip())
        except ValueError:
            raise ToolError("'days_until' must be a date in YYYY-MM-DD format.")
        delta = (target - today).days
        if delta > 0:
            text += f" {target.isoformat()} is in {delta} days."
        elif delta < 0:
            text += f" {target.isoformat()} was {-delta} days ago."
        else:
            text += f" {target.isoformat()} is today."
        return text
