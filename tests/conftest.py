"""Shared test setup."""

import os

import pytest


@pytest.fixture(autouse=True)
def default_settings(monkeypatch):
    """Ignore any FORGE_* values from a developer's .env so tests always see the defaults."""
    for name in [n for n in os.environ if n.startswith("FORGE_")]:
        monkeypatch.delenv(name)
    # Each test starts with empty token budgets, so no test can sleep on another's spending.
    from forgeai import llm
    monkeypatch.setattr(llm, "_THROTTLES", {})
